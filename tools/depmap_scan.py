"""Static scan behind ``tools/depmap.py``: imports, classes, inferred types and attribute accesses. Nothing is executed.

``Project(root).scan()`` parses every Python file, then works out which class an expression may be an instance of:

1. ``Unit``, ``ClassInfo`` and ``FuncInfo`` hold the files, the classes and the bodies; imports are resolved the way the
   demos put folders on ``sys.path``, own tree first, then ``src/``.
2. ``infer`` passes types through assignments, arguments, returns and containers until nothing changes. Tests use the
   types of the code, the code never uses theirs: a stub in a test says nothing about what runs.
3. ``_scan_body`` records every attribute access with its owner and with how the owner was found.

A type is a tuple: ``("i", cls)`` an instance, ``("c", cls)`` a class, ``("f", func)``, ``("m", file)``, ``("s", text)``
a string that may be a name; ``("of", t)``, ``("at", key, t)`` and ``("k", t)`` say what a container holds.
"""

from __future__ import annotations

import ast
import collections
import contextlib
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".venv", ".venv312", "node_modules", "__pycache__", "build", "build_nuitka", ".pytest_cache"}
# The map does not describe itself: the save comparison walks every field of an agent, and that would pass for a reader.
OWN_FILES = {"tools/depmap.py", "tools/depmap_scan.py", "tools/depmap_saveload.py"}
HOST_NAMES = {
    "Colony chinchillas": "colony",
    "Tamagochi Chinchilla": "tamagotchi",
    "Virtual company": "company",
    "Warriner Validation": "warriner",
}
CORE, TESTS, TOOLS, OTHER = "core", "tests", "tools", "other"

EXT = ("x",)  # a builtin or third-party object: its attributes are not ours
UNK = ("?",)  # nothing is known about the object
ALL = ("*",)  # any name from ``__slots__``: an enumeration of the fields, not an access to one of them
SEQ = ("seq",)  # a list, tuple or set made by this code
READS, WRITES = set("rgch"), set("wum")  # read, getattr, call, hasattr; write, update (+=), in place
CONTAINER = {"seq", "of", "k", "at"}  # and what it holds: any element, a dict key, the element at a constant key
MAX_DEPTH = 3  # containers inside containers
MUTATORS = {
    "append", "appendleft", "extend", "insert", "add", "update", "setdefault", "pop", "popleft", "popitem", "remove",
    "discard", "clear", "sort", "reverse",
}
BUILTIN_ATTRS = {
    name
    for kind in (dict, list, set, tuple, str, bytes, int, float, frozenset, collections.deque, BaseException, Path)
    for name in dir(kind)
}
PLAIN_BASES = {"object", "ABC", "Protocol", "Generic"}
MAX_TYPES = 600  # a set of possible types larger than this carries no information
FIXPOINT_ROUNDS = 8


# --------------------------------------------------------------------------------------------------------------------
# Files and imports


class Unit:
    """One Python file."""

    def __init__(self, root, rel):
        self.rel = rel
        self.source = (root / rel).read_bytes()
        self.tree = ast.parse(self.source, filename=rel)
        parts = rel.split("/")
        self.host = None
        if parts[0] == "Demo" and len(parts) > 2:
            self.host = HOST_NAMES.get(parts[1], parts[1])
        if "tests" in parts[:-1] or parts[-1] == "conftest.py":
            self.scope = TESTS
        elif parts[0] == "src":
            self.scope = CORE
        elif self.host:
            self.scope = self.host
        elif parts[0] == "tools":
            self.scope = TOOLS
        else:
            self.scope = OTHER
        self.is_test = self.scope == TESTS
        self.symbols = {}
        self.star = []
        self.imports = {}  # target rel -> [(line, lazy)]
        self.external = {}  # top-level name -> [line]
        self.private_imports = []  # (target rel, name, line)

    def __repr__(self):
        return f"<{self.rel}>"


class ClassInfo:
    def __init__(self, unit, node, qual):
        self.unit, self.node, self.qual, self.name = unit, node, qual, node.name
        self.id = f"{unit.rel}:{qual}"
        self.bases = []
        self.subs = []
        self.linearized = None
        self.open = False  # a base from outside, or __getattr__: members may exist that this code does not declare
        self.methods = {}
        self.declares = {}  # attribute -> "slot" | "class" | "self" | "method" | "property"
        self.fields = []  # dataclass fields in order
        self.is_enum = any("Enum" in ast.dump(b) or "Flag" in ast.dump(b) for b in node.bases)
        self.is_dataclass = any("dataclass" in ast.dump(d) for d in node.decorator_list)
        self.types = collections.defaultdict(set)
        self.bulk = set()  # places that enumerate the fields without naming them

    def __repr__(self):
        return f"<class {self.id}>"

    def mro(self):
        """Own class first, then the bases. Cached once the bases are linked."""
        if self.linearized is not None:
            return self.linearized
        out, stack = [], [self]
        while stack:
            cls = stack.pop(0)
            if cls not in out:
                out.append(cls)
                stack = cls.bases + stack
        return out

    def descendants(self):
        out, stack = [], list(self.subs)
        while stack:
            cls = stack.pop()
            if cls not in out:
                out.append(cls)
                stack.extend(cls.subs)
        return out

    def declaring(self, attr):
        for cls in self.mro():
            if attr in cls.declares:
                return cls
        below = [cls for cls in self.descendants() if attr in cls.declares and not cls.unit.is_test]
        return below[0] if len(below) == 1 else None

    def family(self):
        roots = [cls for cls in self.mro() if not cls.bases]
        return roots[-1] if roots else self


class FuncInfo:
    """A function, or the body of a module or a class."""

    def __init__(self, unit, node, qual, cls=None, parent=None):
        self.unit, self.node, self.qual, self.cls, self.parent = unit, node, qual, cls, parent
        self.env = collections.defaultdict(set)
        self.params = []
        self.keys = {}  # Name node -> key of the one assignment it refers to, see Reaching
        self.ret = set()
        self.nodes = []
        self.is_function = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        decorators = {getattr(d, "id", getattr(d, "attr", "")) for d in getattr(node, "decorator_list", [])}
        self.is_static = "staticmethod" in decorators
        self.is_classmethod = "classmethod" in decorators
        self.is_property = bool(decorators & {"property", "cached_property"})
        self.name_param = None  # the parameter this function passes to getattr as a name

    def __repr__(self):
        return f"<func {self.unit.rel}:{self.qual}>"


def list_python_files(root):
    """Tracked and new files when ``root`` is a checkout, every file otherwise. Without the files of the map itself."""
    names = None
    if (root / ".git").exists():
        try:
            out = subprocess.run(
                ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.py"],
                cwd=root, capture_output=True, check=True,
            ).stdout
            names = [name for name in out.decode("utf-8").split("\0") if name and (root / name).is_file()]
        except (OSError, subprocess.CalledProcessError):
            names = None
    if names is None:
        names = [p.relative_to(root).as_posix() for p in root.rglob("*.py")]
    return sorted({n for n in names
                   if n not in OWN_FILES and not any(part in SKIP_DIRS for part in n.split("/")[:-1])})


def walk_own(node):
    """Nodes of a body without the bodies of nested functions and classes. Lambdas and comprehensions belong to it."""
    todo = collections.deque([node] if not isinstance(node, list) else node)
    while todo:
        cur = todo.popleft()
        yield cur
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        todo.extend(ast.iter_child_nodes(cur))


class Project:
    def __init__(self, root):
        self.root = Path(root)
        self.units = {}
        self.broken = []
        for rel in list_python_files(self.root):
            try:
                self.units[rel] = Unit(self.root, rel)
            except (SyntaxError, ValueError) as exc:
                self.broken.append((rel, getattr(exc, "lineno", None) or 1, getattr(exc, "msg", None) or str(exc)))
        self.hosts = sorted({u.host for u in self.units.values() if u.host})
        self.classes = []
        self.functions = []
        self.by_node = {}
        self._index_roots()
        for unit in self.units.values():
            self._collect(unit)
        self._link_bases()
        self.accesses = []
        self.blind = []
        self.dynamic_imports = []

    # -- import resolution

    def _index_roots(self):
        dirs = {"src", "tools", "tests", ""}
        self.host_dirs = collections.defaultdict(list)
        for unit in self.units.values():
            if unit.host:
                base = "/".join(unit.rel.split("/")[:3])
                if base not in self.host_dirs[unit.host] and not base.endswith(".py"):
                    self.host_dirs[unit.host].append(base)
        for host in self.host_dirs:
            self.host_dirs[host].sort(key=lambda d: (not d.endswith("/src"), d))
            dirs.update(self.host_dirs[host])
        self.roots = {}
        for base in dirs:
            table = {}
            prefix = base + "/" if base else ""
            for rel in self.units:
                if rel.startswith(prefix):
                    parts = rel[len(prefix):-3].split("/")
                    table[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = rel
            table.pop("", None)
            self.roots[base] = table

    def search_order(self, unit):
        """Where the names of this file are looked for, own tree first."""
        own = [d for d in self.host_dirs.get(unit.host, [])]
        others = [d for h in self.hosts if h != unit.host for d in self.host_dirs[h] if d.endswith("/src")]
        here = unit.rel.rpartition("/")[0]
        if unit.scope == CORE:
            return ["src"], others
        if unit.host:
            first = [d for d in own if here == d or here.startswith(d + "/")]
            return first + [d for d in own if d not in first] + ["src", "tools"], others
        if unit.scope == TESTS:
            return ["tests", "src", "tools", ""], others
        return ["tools", "src", ""], others

    def find_module(self, unit, dotted):
        """(rel of the module, True when it sits in a tree this file should not reach) or None."""
        near, far = self.search_order(unit)
        for bases, foreign in ((near, False), (far, True)):
            for base in bases:
                rel = self.roots.get(base, {}).get(dotted)
                if rel and rel != unit.rel:
                    if foreign and dotted.split(".")[0] in sys.stdlib_module_names:
                        continue
                    return rel
        return None

    def absolute(self, unit, node):
        """Dotted name behind ``from X import`` and, for a relative import, the directory it starts from."""
        if not node.level:
            return node.module or "", None
        here = unit.rel.split("/")[:-1]
        here = here[: len(here) - (node.level - 1)]
        return node.module or "", "/".join(here)

    def module_in(self, folder, dotted):
        base = "/".join(p for p in [folder, *dotted.split(".")] if p)
        for rel in (base + ".py", base + "/__init__.py"):
            if rel in self.units:
                return rel
        return None

    def _import(self, unit, node, table, lazy):
        """Bind the names of one import statement and record the link between the files."""
        def link(rel):
            if rel != unit.rel:
                unit.imports.setdefault(rel, []).append((node.lineno, lazy))

        def outside(dotted):
            unit.external.setdefault(dotted.split(".")[0], []).append(node.lineno)

        if isinstance(node, ast.Import):
            for alias in node.names:
                rel, dotted = self.find_module(unit, alias.name), alias.name
                while rel is None and "." in dotted:
                    dotted = dotted.rpartition(".")[0]
                    rel = self.find_module(unit, dotted)
                if rel is None:
                    outside(alias.name)
                    table[alias.asname or alias.name.split(".")[0]] = ("ext",)
                    continue
                link(rel)
                if alias.asname or "." not in alias.name:
                    table[alias.asname or alias.name] = ("module", rel)
                else:
                    top = self.find_module(unit, alias.name.split(".")[0])
                    table[alias.name.split(".")[0]] = ("module", top) if top else ("package", alias.name, unit.rel)
            return
        dotted, folder = self.absolute(unit, node)
        for alias in node.names:
            if folder is not None:
                full = f"{dotted}.{alias.name}" if dotted else alias.name
                sub = self.module_in(folder, full)
                rel = self.module_in(folder, dotted) if dotted else self.module_in(folder, "__init__")
            else:
                sub = self.find_module(unit, f"{dotted}.{alias.name}")
                rel = self.find_module(unit, dotted)
            name = alias.asname or alias.name
            if sub:
                link(sub)
                table[name] = ("module", sub)
            elif rel:
                link(rel)
                if alias.name == "*":
                    unit.star.append(rel)
                else:
                    table[name] = ("from", rel, alias.name)
                    if alias.name.startswith("_") and not alias.name.startswith("__"):
                        unit.private_imports.append((rel, alias.name, node.lineno))
            else:
                if folder is None:
                    outside(dotted)
                table[name] = ("ext",)

    # -- declarations

    def _collect(self, unit):
        module = FuncInfo(unit, unit.tree, "<module>")
        unit.module = module
        self.functions.append(module)
        self._body(unit, unit.tree.body, module, None, "", module)

    def _body(self, unit, body, owner, cls, prefix, scope):
        """Collect one scope: ``owner`` is the FuncInfo whose nodes these are."""
        owner.nodes = list(walk_own(body))
        lazy = scope.is_function
        for node in owner.nodes:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                table = unit.symbols if owner is unit.module else owner.env_symbols
                self._import(unit, node, table, lazy)
            elif isinstance(node, ast.ClassDef):
                info = ClassInfo(unit, node, prefix + node.name)
                info.scope = owner
                self.classes.append(info)
                self.by_node[node] = info
                if owner is unit.module:
                    unit.symbols[node.name] = ("class", info)
                elif owner.is_function:
                    owner.env_symbols[node.name] = ("class", info)
                inner = FuncInfo(unit, node, info.qual, cls=info, parent=owner)
                inner.env_symbols = {}
                info.body = inner
                self.functions.append(inner)
                self._body(unit, node.body, inner, info, info.qual + ".", scope)
                self._declare(info)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                method_of = cls if owner.node is getattr(cls, "node", None) else None
                func = FuncInfo(unit, node, prefix + node.name, cls=method_of, parent=owner)
                func.env_symbols = {}
                func.self_cls = method_of or getattr(owner, "self_cls", None)
                self.functions.append(func)
                self.by_node[node] = func
                args = node.args
                func.params = [a.arg for a in args.posonlyargs + args.args]
                func.arg_nodes = args.posonlyargs + args.args + args.kwonlyargs
                if method_of is not None:
                    method_of.methods[node.name] = func
                elif owner is unit.module:
                    unit.symbols[node.name] = ("func", func)
                elif owner.is_function:
                    owner.env_symbols[node.name] = ("func", func)
                self._body(unit, node.body, func, cls if method_of else None, func.qual + ".", func)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and owner is unit.module:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        unit.symbols.setdefault(target.id, ("var",))

    def _declare(self, info):
        for name, func in info.methods.items():
            info.declares[name] = "property" if func.is_property else "method"
        for stmt in info.node.body:
            targets = []
            if isinstance(stmt, ast.Assign):
                targets = [t for t in stmt.targets if isinstance(t, ast.Name)]
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                targets = [stmt.target]
                if info.is_dataclass and "ClassVar" not in ast.dump(stmt.annotation):
                    info.fields.append(stmt.target.id)
            for target in targets:
                if target.id == "__slots__":
                    for const in ast.walk(stmt.value):
                        if isinstance(const, ast.Constant) and isinstance(const.value, str):
                            info.declares.setdefault(const.value, "slot")
                else:
                    info.declares.setdefault(target.id, "class")
        for func in info.methods.values():
            me = func.params[0] if func.params and not func.is_static else None
            for node in func.nodes:
                if (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
                        and isinstance(node.value, ast.Name) and node.value.id == me):
                    info.declares.setdefault(node.attr, "self")
                elif isinstance(node, ast.Call) and me:
                    name = _setattr_name(node)
                    slot = node.func.value if isinstance(node.func, ast.Attribute) else None
                    if (getattr(node.func, "attr", "") == "setdefault" and getattr(slot, "attr", "") == "__dict__"
                            and getattr(slot.value, "id", "") == me and isinstance(node.args[0], ast.Constant)):
                        info.declares.setdefault(node.args[0].value, "self")
                    elif name and isinstance(_setattr_target(node), ast.Name) and _setattr_target(node).id == me:
                        info.declares.setdefault(name, "self")

    def _link_bases(self):
        """Resolve base classes, then note what every class inherits."""
        for info in self.classes:
            for base in info.node.bases:
                for kind in self.eval(base, info.scope):
                    if kind[0] == "c" and kind[1] is not info and info not in kind[1].mro():
                        info.bases.append(kind[1])
                        kind[1].subs.append(info)
        for info in self.classes:
            info.linearized = info.mro()
        for info in self.classes:
            for cls in info.linearized:
                known = {getattr(b, "id", getattr(b, "attr", "")) for b in cls.node.bases} <= PLAIN_BASES | {
                    c.name for c in cls.bases}
                info.open = info.open or not known or "__getattr__" in cls.methods

    # -- names and types

    def symbol(self, entry, depth=0):
        kind = entry[0]
        if kind == "class":
            return {("c", entry[1])}
        if kind == "func":
            return {("f", entry[1])}
        if kind == "module":
            return {("m", entry[1])}
        if kind == "from" and depth < 8:
            return self.member(entry[1], entry[2], depth + 1)
        if kind == "ext":
            return {EXT}
        return set()

    def member(self, rel, name, depth=0):
        """What ``name`` is inside the module ``rel``, through re-exports."""
        unit = self.units[rel]
        entry = unit.symbols.get(name)
        if entry is None:
            for star in unit.star:
                found = self.member(star, name, depth + 1) if depth < 8 else set()
                if found:
                    return found
            sub = self.module_in(rel.rpartition("/")[0], name) if rel.endswith("__init__.py") else None
            return {("m", sub)} if sub else set()
        return self.symbol(entry, depth) | unit.module.env.get(name, set())

    def lookup(self, name, func):
        cur = func
        while cur is not None:
            # A class body is not an enclosing scope of its methods.
            if cur is func or not isinstance(cur.node, ast.ClassDef):
                entry = getattr(cur, "env_symbols", {}).get(name)
                if entry is not None:
                    return self.symbol(entry) | cur.env.get(name, set())
                if name in cur.env:
                    return cur.env[name]
                if name in getattr(cur, "bound", ()):
                    return {UNK}
            cur = cur.parent
        unit = func.unit
        if name in unit.symbols:
            return self.member(unit.rel, name) or {UNK}
        for star in unit.star:
            found = self.member(star, name)
            if found:
                return found
        return {EXT}

    def attr_types(self, cls, attr):
        out = set()
        for item in cls.mro():
            if attr in item.methods:
                func = item.methods[attr]
                out |= (func.ret or {UNK}) if func.is_property else {("f", func)}
                break
            if attr in item.types:
                out |= item.types[attr]
        if not out:
            found = cls.declaring(attr)
            if found is not None and attr in found.types:
                out |= found.types[attr]
        return out or {UNK}

    def eval(self, node, func):
        """Set of possible types of an expression."""
        if node is None:
            return set()
        if isinstance(node, ast.Constant):
            if node.value is None:
                return set()
            # Only a string that can be an attribute name or a dict key is worth following.
            return {("s", node.value)} if isinstance(node.value, str) and node.value.isidentifier() else {EXT}
        if isinstance(node, ast.Name):
            key = func.keys.get(node)
            if key is not None:
                return set(func.env.get(key) or {UNK})
            return set(self.lookup(node.id, func))
        if isinstance(node, ast.Attribute):
            if node.attr == "__slots__":
                return {("of", ALL)}
            out = set()
            for kind in self.eval(node.value, func):
                if kind[0] in ("i", "c"):
                    out |= self.attr_types(kind[1], node.attr)
                elif kind[0] == "m":
                    out |= self.member(kind[1], node.attr) or {UNK}
                else:
                    out.add(UNK if kind == UNK or kind[0] == "f" else EXT)
            return out
        if isinstance(node, ast.Call):
            return self.call(node, func)
        if isinstance(node, ast.Subscript):
            base = self.eval(node.value, func)
            if isinstance(node.slice, ast.Slice):
                return base
            return pick(base, values=True, key=getattr(node.slice, "value", None))
        if isinstance(node, ast.BoolOp):
            return set().union(*(self.eval(v, func) for v in node.values))
        if isinstance(node, ast.IfExp):
            return self.eval(node.body, func) | self.eval(node.orelse, func)
        if isinstance(node, (ast.NamedExpr, ast.Await, ast.Starred)):
            return self.eval(node.value, func)
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            out = {SEQ}
            for index, item in enumerate(node.elts):
                # A long literal is a table of alike rows, a short tuple is a record.
                record = isinstance(node, ast.Tuple) and len(node.elts) <= 8
                out |= held(self.eval(item, func), index if record else None)
            return out
        if isinstance(node, ast.Dict):
            out = {("k", EXT)}
            for key, value in zip(node.keys, node.values):
                if key is None:
                    out |= self.eval(value, func)
                    continue
                out |= {("k", t) for t in self.eval(key, func) if t[0] == "s"}
                out |= held(self.eval(value, func), getattr(key, "value", None))
            return out
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            return {SEQ} | held(self.eval(node.elt, func))
        if isinstance(node, ast.DictComp):
            return {("k", EXT)} | held(self.eval(node.value, func))
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.BitOr)):
            both = self.eval(node.left, func) | self.eval(node.right, func)
            return {t for t in both if t[0] in CONTAINER} or {EXT}
        return {EXT}

    def call(self, node, func):
        target, args = node.func, node.args
        if isinstance(target, ast.Name) and target.id not in func.unit.symbols:
            name = target.id
            if name == "getattr" and len(args) >= 2:
                out = set()
                base = self.eval(args[0], func)
                for text in strings(self.eval(args[1], func)):
                    for kind in base:
                        if kind[0] in ("i", "c"):
                            out |= self.attr_types(kind[1], text)
                if len(args) > 2:
                    out |= self.eval(args[2], func)
                if UNK in base or not out:
                    out.add(EXT if base == {EXT} else UNK)
                return out
            if name in ("list", "tuple", "set", "frozenset", "sorted", "reversed", "iter", "deque") and args:
                return {SEQ} | held(elements(self.eval(args[0], func)))
            if name == "dict" and args:
                return self.eval(args[0], func) | {("k", EXT)}
            if name in ("next", "min", "max"):
                return pick(self.eval(args[0], func)) if args else {EXT}
            if name == "super":
                cls = self.enclosing_class(func)
                return {("i", base) for base in cls.bases} or {EXT} if cls else {EXT}
            if name == "type" and len(args) == 1:
                return {("c", t[1]) for t in self.eval(args[0], func) if t[0] == "i"} or {EXT}
            if name == "cast" and len(args) == 2:
                return self.annotation(args[0], func) or self.eval(args[1], func)
        if isinstance(target, ast.Attribute):
            base = self.eval(target.value, func)
            if any(t[0] in CONTAINER for t in base):
                if target.attr in ("get", "pop", "popleft", "setdefault"):
                    more = self.eval(args[1], func) if len(args) > 1 else set()
                    key = args[0].value if args and isinstance(args[0], ast.Constant) else None
                    return (elements(base, values=True, key=key) | more) or pick(base, values=True, key=key)
                if target.attr == "values":
                    return {SEQ} | held(elements(base, values=True))
                if target.attr == "keys":
                    return {SEQ} | {("of", t[1]) for t in base if t[0] == "k"}
                if target.attr == "items":
                    return {SEQ} | held(held({t[1] for t in base if t[0] == "k"}, 0) | held(elements(base, True), 1))
                if target.attr == "copy":
                    return base
            if target.attr in ("copy", "deepcopy", "replace", "choice", "cast") and EXT in base and args:
                got = self.eval(args[-1] if target.attr == "cast" else args[0], func)
                return pick(got) if target.attr == "choice" else got
        elif isinstance(target, ast.Name) and target.id in ("copy", "deepcopy", "replace") and args:
            if self.eval(target, func) == {EXT}:
                return self.eval(args[0], func)
        out = set()
        for kind in self.eval(target, func):
            if kind[0] == "c":
                out.add(("i", kind[1]))
            elif kind[0] == "f":
                out |= self.returned(node, kind[1], func) or {UNK}
            else:
                out.add(UNK if kind == UNK else EXT)
        return out or {UNK}

    def returned(self, node, callee, func):
        """Return types of a call. A ``getattr(obj, name)`` helper is evaluated for the name this call passes."""
        slot = callee.name_param
        if slot is None:
            return callee.ret
        given = dict(zip(callee.params[1 if callee.cls and not callee.is_static else 0:], node.args))
        given.update({w.arg: w.value for w in node.keywords if w.arg in callee.params})
        if not isinstance(given.get(slot), ast.Constant):
            return callee.ret
        now = {name: self.eval(value, func) for name, value in given.items()}
        now.update({name + "@0": types for name, types in now.items()})
        kept = {name: callee.env[name] for name in now}
        callee.env.update(now)
        out = set()
        for item in callee.nodes:
            if isinstance(item, ast.Return):
                out |= self.eval(item.value, callee)
        callee.env.update(kept)
        return out

    def enclosing_class(self, func):
        while func is not None:
            if getattr(func, "self_cls", None) is not None:
                return func.self_cls
            func = func.parent
        return None

    def annotation(self, node, func):
        if node is None:
            return set()
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                try:
                    return self.annotation(ast.parse(node.value, mode="eval").body, func)
                except SyntaxError:
                    return set()
            return set()
        if isinstance(node, ast.BinOp):
            return self.annotation(node.left, func) | self.annotation(node.right, func)
        if isinstance(node, ast.Subscript):
            head = getattr(node.value, "id", getattr(node.value, "attr", ""))
            inner = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            if head in ("Optional", "Union", "Final", "ClassVar", "Annotated"):
                return set().union(*(self.annotation(i, func) for i in inner))
            if head == "Type" or head == "type":
                return {("c", t[1]) for t in self.annotation(inner[0], func) if t[0] == "i"}
            if head in ("Dict", "dict", "Mapping", "MutableMapping", "DefaultDict", "OrderedDict"):
                return {("k", EXT)} | held(self.annotation(inner[-1], func))
            if head in ("Tuple", "tuple") and not isinstance(getattr(inner[-1], "value", None), type(...)):
                return {SEQ}.union(*(held(self.annotation(item, func), i) for i, item in enumerate(inner)))
            return {SEQ}.union(*(held(self.annotation(item, func)) for item in inner))
        name = getattr(node, "id", getattr(node, "attr", ""))
        if name in ("Any", "object", "T"):
            return set()
        return {("i", t[1]) if t[0] == "c" else EXT for t in self.eval(node, func) if t[0] in ("c", "x")}

    # -- inference

    def infer(self):
        work = [f for f in self.functions if not f.unit.is_test]
        for func in self.functions:
            func.bound = bound_names(func)
            func.name_param = helper_param(func)
            func.keys = Reaching(func).keys if func.is_function else {}
            self._seed(func)
        self.marking = False
        for _ in range(FIXPOINT_ROUNDS):
            self.changed = False
            for func in work:
                self._flow(func)
            self.rounds = _ + 1
            if not self.changed:
                break
        self.marking = True  # one more round, now letting "unknown" through
        for func in work:
            self._flow(func)
        self.marking = False
        for _ in range(2):  # tests use the types of the code, the code never uses theirs
            for func in self.functions:
                if func.unit.is_test:
                    self._flow(func)

    def put(self, table, key, types):
        if not self.marking:
            types = {t for t in types if t != UNK and t[-1] != UNK}
        have = table[key]
        if len(have) < MAX_TYPES and not types <= have:
            have |= types
            self.changed = True

    def _seed(self, func):
        if not func.is_function:
            return
        self.changed = self.marking = False
        for index, arg in enumerate(func.arg_nodes):
            if index == 0 and func.cls is not None and not func.is_static:
                self.give(func, arg.arg, {("c" if func.is_classmethod else "i", func.cls)})
                continue
            self.give(func, arg.arg, self.annotation(arg.annotation, func))
        args = func.node.args
        positional = args.posonlyargs + args.args
        pairs = list(zip(positional[len(positional) - len(args.defaults):], args.defaults))
        pairs += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None]
        for arg, default in pairs:
            self.give(func, arg.arg, self.eval(default, func))
        if func.node.returns is not None:
            func.ret |= self.annotation(func.node.returns, func)

    def give(self, func, name, types):
        """Types of a parameter: under its name, and under the key of the value it has on entry."""
        self.put(func.env, name, types)
        self.put(func.env, name + "@0", types)

    def bind(self, target, types, func, value=None):
        if isinstance(target, ast.Name):
            self.put(func.env, target.id, types)
            if target in func.keys:
                self.put(func.env, func.keys[target], types)
        elif isinstance(target, ast.Attribute):
            self.store(self.eval(target.value, func), target.attr, types, func)
        elif isinstance(target, ast.Starred):
            self.bind(target.value, types, func)
        elif isinstance(target, (ast.Tuple, ast.List)):
            parts = value.elts if isinstance(value, (ast.Tuple, ast.List)) else []
            if len(parts) == len(target.elts):
                for item, part in zip(target.elts, parts):
                    self.bind(item, self.eval(part, func), func, part)
            else:
                for index, item in enumerate(target.elts):
                    self.bind(item, pick(types, values=True, key=index), func)
        elif isinstance(target, ast.Subscript):
            base, key = target.value, getattr(target.slice, "value", None)
            inner = held(types - {EXT}, key if isinstance(key, str) else None)
            if inner and isinstance(base, (ast.Name, ast.Attribute)):
                self.bind(base, inner, func)

    def store(self, owners, attr, types, func):
        if func.unit.is_test:
            return
        for kind in owners:
            if kind[0] in ("i", "c"):
                cls = kind[1].declaring(attr) or kind[1]
                self.put(cls.types, attr, types)

    def iterate(self, target, source, func):
        """Bind the targets of ``for target in source``."""
        if isinstance(target, (ast.Tuple, ast.List)):
            call = source if isinstance(source, ast.Call) else None
            name = getattr(call.func, "id", getattr(call.func, "attr", "")) if call else ""
            if name == "enumerate" and call.args and len(target.elts) == 2:
                self.bind(target.elts[0], {EXT}, func)
                self.iterate(target.elts[1], call.args[0], func)
                return
            if name == "zip" and len(call.args) == len(target.elts):
                for item, arg in zip(target.elts, call.args):
                    self.iterate(item, arg, func)
                return
            rows = self.literal(source, func)
            if rows is not None and all(isinstance(r, (ast.Tuple, ast.List)) for r in rows):
                for row in rows:
                    if len(row.elts) == len(target.elts):
                        for item, part in zip(target.elts, row.elts):
                            self.bind(item, self.eval(part, func), func, part)
                return
        self.bind(target, pick(self.eval(source, func)), func)

    def literal(self, node, func):
        """Rows of a literal tuple or list, also behind a module or class constant."""
        if isinstance(node, (ast.Tuple, ast.List)):
            return node.elts
        units, name = [func.unit], getattr(node, "id", getattr(node, "attr", None))
        if isinstance(node, ast.Name):
            entry = func.unit.symbols.get(name)
            if entry and entry[0] == "from":
                units, name = [self.units[entry[1]]], entry[2]
        elif not isinstance(node, ast.Attribute):
            return None
        bodies = [u.tree.body for u in units]
        cls = self.enclosing_class(func)
        if cls is not None:
            bodies.append(cls.node.body)
        for body in bodies:
            for stmt in body:
                if isinstance(stmt, (ast.Assign, ast.AnnAssign)) and isinstance(stmt.value, (ast.Tuple, ast.List)):
                    targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                    if any(isinstance(t, ast.Name) and t.id == name for t in targets):
                        return stmt.value.elts
        return None

    def _flow(self, func):
        """One pass over the statements of a body: propagate types into names, attributes, arguments and returns."""
        for node in func.nodes:
            if isinstance(node, ast.Assign):
                types = self.eval(node.value, func)
                for target in node.targets:
                    self.bind(target, types, func, node.value)
            elif isinstance(node, ast.AnnAssign):
                types = self.annotation(node.annotation, func) | self.eval(node.value, func)
                self.bind(node.target, types, func)
                if isinstance(func.node, ast.ClassDef) and isinstance(node.target, ast.Name):
                    self.store({("c", func.cls)}, node.target.id, types, func)
            elif isinstance(node, ast.NamedExpr):
                self.bind(node.target, self.eval(node.value, func), func)
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                self.iterate(node.target, node.iter, func)
            elif isinstance(node, ast.comprehension):
                self.iterate(node.target, node.iter, func)
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                for item in node.items:
                    if item.optional_vars is not None:
                        self.bind(item.optional_vars, self.eval(item.context_expr, func), func)
            elif isinstance(node, ast.ExceptHandler) and node.name:
                kinds = node.type.elts if isinstance(node.type, ast.Tuple) else [node.type]
                caught = set().union(*(self.eval(kind, func) for kind in kinds))
                self.put(func.env, node.name, {("i", t[1]) if t[0] == "c" else EXT for t in caught})
            elif isinstance(node, ast.Return) and func.is_function:
                holder = {"r": func.ret}
                self.put(holder, "r", self.eval(node.value, func))
            elif isinstance(node, ast.Call):
                self._flow_call(node, func)
            if isinstance(func.node, ast.ClassDef) and isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id != "__slots__":
                        self.store({("c", func.cls)}, target.id, self.eval(node.value, func), func)

    def _flow_call(self, node, func):
        name = getattr(node.func, "id", getattr(node.func, "attr", ""))
        if name == "isinstance" and len(node.args) == 2 and isinstance(node.args[0], ast.Name):
            choices = node.args[1].elts if isinstance(node.args[1], ast.Tuple) else [node.args[1]]
            found = {("i", t[1]) for c in choices for t in self.eval(c, func) if t[0] == "c"}
            if found:
                self.bind(node.args[0], found, func)
            return
        target = _setattr_target(node)
        if target is not None:
            name_arg, value = node.args[-2:]
            owners = self.eval(target, func)
            for text in strings(self.eval(name_arg, func)):
                # ``setattr(a, name, getattr(b, name))`` in a loop copies like to like.
                with only(func.env, func.keys.get(name_arg, getattr(name_arg, "id", None)), {("s", text)}):
                    types = self.eval(value, func)
                self.store(owners, text, types, func)
            return
        if name in ("append", "appendleft", "add", "insert") and isinstance(node.func, ast.Attribute) and node.args:
            self.fill(node.func.value, held(self.eval(node.args[-1], func) - {EXT}), func)
        elif name in ("extend", "extendleft") and isinstance(node.func, ast.Attribute) and node.args:
            self.fill(node.func.value, held(elements(self.eval(node.args[0], func)) - {EXT}), func)
        elif name == "heappush" and len(node.args) == 2:
            self.fill(node.args[0], held(self.eval(node.args[1], func) - {EXT}), func)
        if name in ("sorted", "min", "max", "sort"):
            source = node.func.value if name == "sort" and isinstance(node.func, ast.Attribute) else node.args[:1]
            for word in node.keywords:
                if word.arg == "key" and isinstance(word.value, ast.Lambda) and source and word.value.args.args:
                    holder = source[0] if isinstance(source, list) else source
                    self.put(func.env, word.value.args.args[0].arg, pick(self.eval(holder, func)))
        if func.unit.is_test:
            return
        for kind in self.eval(node.func, func):
            if kind[0] == "f":
                callee = kind[1]
                bound = callee.cls is not None and not callee.is_static and isinstance(node.func, ast.Attribute)
                if bound and not callee.is_classmethod:
                    # ``Class.method(obj, ...)`` passes self explicitly.
                    bound = not any(t[0] == "c" for t in self.eval(node.func.value, func))
                self._pass_args(node, callee, 1 if bound else 0, func)
            elif kind[0] == "c":
                init = next((c.methods["__init__"] for c in kind[1].mro() if "__init__" in c.methods), None)
                if init is not None:
                    self._pass_args(node, init, 1, func)
                elif kind[1].is_dataclass:
                    fields = [f for c in reversed(kind[1].mro()) for f in c.fields]
                    for field, value in zip(fields, node.args):
                        self.store({kind}, field, self.eval(value, func), func)
                    for word in node.keywords:
                        if word.arg in fields:
                            self.store({kind}, word.arg, self.eval(word.value, func), func)

    def fill(self, holder, inner, func):
        """``holder.append(x)``: the container behind a name or an attribute now holds ``x``."""
        if inner and isinstance(holder, (ast.Name, ast.Attribute)):
            if not any(t[0] == "i" for t in self.eval(holder, func)):
                self.bind(holder, inner, func)

    def _pass_args(self, node, callee, offset, func):
        if callee.unit.is_test:
            return
        names = callee.params[offset:]
        for name, value in zip(names, node.args):
            if isinstance(value, ast.Starred):
                break
            self.give(callee, name, self.eval(value, func))
        known = {a.arg for a in callee.arg_nodes}
        for word in node.keywords:
            if word.arg in known:
                self.give(callee, word.arg, self.eval(word.value, func))

    # -- accesses

    def scan(self):
        self.infer()
        self.declared_by = collections.defaultdict(set)
        for cls in self.classes:
            if not cls.unit.is_test:
                for attr in cls.declares:
                    self.declared_by[attr].add(cls)
        self.mentions = collections.defaultdict(set)  # string constants outside __slots__ and __all__
        for func in self.functions:
            self._scan_body(func)
        self.accesses = sorted(set(self.accesses), key=lambda a: (a[4], a[5], a[0], str(a[1]), a[3]))
        self.blind = sorted(set(self.blind))
        return self

    def owners(self, types, attr, writing=False):
        """[(class or None, confidence)] of an attribute access on a receiver of these types."""
        known = [t[1] for t in types if t[0] in ("i", "c")]
        typed = {cls.declaring(attr) for cls in known} - {None}
        if typed:
            return [(cls, "typed") for cls in typed if not cls.unit.is_test]
        unknown = UNK in types or not types
        if known and not unknown and EXT not in types:
            if attr in BUILTIN_ATTRS or any(cls.open or cls.unit.is_test for cls in known):
                return []  # ``if isinstance(x, dict): x.get(...)`` next to a branch for our class
            return [(cls, "typed") for cls in set(known)]
        if not unknown and not known:
            return []
        # A caller nobody can see may pass something else, but a field set on ``self.sleep_manager`` belongs to
        # SleepManager even when only Agent declares a field of that name.
        set_here = [cls for cls in set(known) if not cls.open and not cls.unit.is_test
                    and (writing or any(attr in c.types for c in cls.mro()))]
        if set_here and attr not in BUILTIN_ATTRS:
            return [(cls, "name") for cls in set_here]
        declared = self.declared_by.get(attr, ())
        families = {cls.family() for cls in declared}
        if len(families) == 1 and attr not in BUILTIN_ATTRS:
            top = [c for c in declared if not any(b in declared for b in c.mro()[1:])]
            return [(sorted(top, key=lambda c: c.id)[0], "name")]
        return [(None, "ambiguous" if families else "orphan")]

    def record(self, types, attr, kind, line, func):
        if attr.startswith("__") and attr.endswith("__"):
            return
        if types and all(t[0] in ("m",) for t in types):
            return
        for cls, conf in self.owners(types, attr, kind in WRITES):
            self.accesses.append((attr, cls.id if cls else None, conf, kind, func.unit.rel, line, func.qual))

    def bulk(self, types, line, func):
        if func.unit.is_test:
            return
        for kind in types:
            if kind[0] in ("i", "c"):
                kind[1].bulk.add((func.unit.rel, line, func.qual))

    def _scan_body(self, func):
        parents = {}
        for node in func.nodes:
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        silent = set()
        for node in func.nodes:
            if isinstance(node, ast.Assign):
                if any(getattr(target, "id", "") in ("__slots__", "__all__") for target in node.targets):
                    silent.update(ast.walk(node.value))
        for node in func.nodes:
            if isinstance(node, ast.Attribute):
                self._scan_attribute(node, parents, func)
            elif isinstance(node, ast.Call):
                self._scan_call(node, parents, func)
            elif isinstance(node, ast.MatchClass):  # ``case Episode(reward=0)`` reads the field
                matched = {("i", t[1]) if t[0] == "c" else t for t in self.eval(node.cls, func)}
                for attr in node.kwd_attrs:
                    self.record(matched, attr, "r", node.lineno, func)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in silent:
                if node.value.isidentifier() and not func.unit.is_test:
                    self.mentions[node.value].add((func.unit.rel, node.lineno))
            elif isinstance(func.node, ast.ClassDef) and isinstance(node, (ast.Assign, ast.AnnAssign)):
                if node.value is not None:
                    for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                        if isinstance(target, ast.Name):
                            self.record({("c", func.cls)}, target.id, "w", node.lineno, func)

    def _scan_attribute(self, node, parents, func):
        types = self.eval(node.value, func)
        up = parents.get(node)
        if node.attr == "__dict__":
            self._scan_dict(node, types, up, parents, func)
            return
        kinds = ["r"]
        if isinstance(node.ctx, ast.Store):
            kinds = ["u"] if isinstance(up, ast.AugAssign) else ["w"]
        elif isinstance(node.ctx, ast.Del):
            kinds = ["d"]
        elif isinstance(up, ast.Call) and up.func is node:
            kinds = ["c"]
        elif isinstance(up, ast.Attribute) and up.attr in MUTATORS:
            call = parents.get(up)
            if isinstance(call, ast.Call) and call.func is up:
                kinds = ["m"] if isinstance(parents.get(call), ast.Expr) else ["m", "r"]
                if any(t[0] == "i" for t in self.eval(node, func)):
                    kinds = ["r"]  # ``self.field.update()`` of our own class is a call, not a change of a container
        else:
            cur, top = node, up
            while isinstance(top, ast.Subscript) and top.value is cur:
                if isinstance(top.ctx, (ast.Store, ast.Del)):
                    kinds = ["m"]
                cur, top = top, parents.get(top)
        for kind in kinds:
            self.record(types, node.attr, kind, node.lineno, func)

    def _scan_dict(self, node, types, up, parents, func):
        """``x.__dict__``: one field when the key is a constant, all of them otherwise."""
        call = parents.get(up)
        key, kind = None, "g"
        if isinstance(up, ast.Subscript):
            key, kind = up.slice, "r" if isinstance(up.ctx, ast.Load) else "w"
        elif isinstance(up, ast.Attribute) and isinstance(call, ast.Call) and call.func is up and call.args:
            if up.attr in ("get", "setdefault", "pop"):
                key, kind = call.args[0], {"get": "g", "setdefault": "u", "pop": "d"}[up.attr]
        name = getattr(key, "value", None)
        if not isinstance(name, str):
            self.bulk(types, node.lineno, func)
            return
        self.record(types, name, kind, node.lineno, func)
        if kind == "u" and not isinstance(parents.get(call), ast.Expr):
            self.record(types, name, "g", node.lineno, func)

    def _scan_call(self, node, parents, func):
        name = getattr(node.func, "id", getattr(node.func, "attr", ""))
        args = node.args
        if name in ("getattr", "hasattr", "setattr", "delattr", "__setattr__"):
            if name == "__setattr__" or name == "setattr":
                target = _setattr_target(node)
                if target is None:
                    return
                name_arg, kind = args[-2], "w"
            elif len(args) >= 2 and isinstance(node.func, ast.Name):
                target, name_arg = args[0], args[1]
                kind = {"getattr": "g", "hasattr": "h", "delattr": "d"}[name]
            else:
                return
            types, texts = self.eval(target, func), self.eval(name_arg, func)
            found = strings(texts)
            for text in found:
                self.record(types, text, kind, node.lineno, func)
            if ALL in texts:
                self.bulk(types, node.lineno, func)
                return
            if (not found or any(t[0] != "s" for t in texts)) and not isinstance(name_arg, ast.Constant):
                if not func.unit.is_test and types != {EXT}:
                    owners = sorted({t[1].id for t in types if t[0] in ("i", "c")})
                    self.blind.append((func.unit.rel, node.lineno, func.qual, name, tuple(owners)))
            return
        if name in ("vars", "asdict", "astuple", "fields") and args and not isinstance(parents.get(node), ast.Expr):
            self.bulk(self.eval(args[0], func), node.lineno, func)
        if name == "import_module" and args:
            found = strings(self.eval(args[0], func))
            for text in found:
                rel = self.find_module(func.unit, text)
                if rel:
                    func.unit.imports.setdefault(rel, []).append((node.lineno, True))
            if not found:
                self.dynamic_imports.append((func.unit.rel, node.lineno))
        targets = self.eval(node.func, func)
        built = [t[1] for t in targets if t[0] == "c" and t[1].is_dataclass]
        if name == "replace" and args and node.keywords:
            built = [t[1] for t in self.eval(args[0], func) if t[0] == "i"]
        for cls in built:
            fields = [f for c in reversed(cls.mro()) for f in c.fields]
            given = fields[: len(args)] if name != "replace" else []
            given += [w.arg for w in node.keywords if w.arg in fields]
            if any(w.arg is None for w in node.keywords) or any(isinstance(a, ast.Starred) for a in args):
                given = fields
            for field in given:
                self.record({("i", cls)}, field, "w", node.lineno, func)


def elements(types, values=False, key=None):
    """What iterating (or, with ``values``, indexing by ``key``) a container of these types gives."""
    keys = {t[1] for t in types if t[0] == "k"}
    if keys and not values:
        return keys
    exact = isinstance(key, (str, int)) and not (isinstance(key, int) and key < 0)
    return {t[1] for t in types if t[0] == "of"} | {
        t[2] for t in types if t[0] == "at" and (not exact or t[1] == key)}


def pick(types, values=False, key=None):
    """``elements``, or what is known about them when none was seen."""
    got = elements(types, values, key)
    if got:
        return got
    return {UNK} if not types or UNK in types or any(t[0] in CONTAINER for t in types) else {EXT}


def held(types, key=None):
    """What a container knows after receiving an object of these types, under a constant ``key`` if it has one."""
    out = set()
    for kind in types:
        depth, inner = 1, kind
        while inner[0] in ("of", "at"):
            depth, inner = depth + 1, inner[-1]
        if depth <= MAX_DEPTH:
            out.add(("of", kind) if key is None else ("at", key, kind))
    return out


def strings(types):
    return sorted({t[1] for t in types if t[0] == "s"})


@contextlib.contextmanager
def only(env, name, types):
    """Narrow one variable for the time of an evaluation."""
    if name is None or name not in env:
        yield
        return
    kept, env[name] = env[name], types
    try:
        yield
    finally:
        env[name] = kept


def helper_param(func):
    """``attribute`` in ``def part(agent, attribute): return getattr(agent, attribute, None)``."""
    if not func.is_function or len(func.nodes) > 60:
        return None
    for node in func.nodes:
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "getattr" and len(node.args) > 1:
            name = getattr(node.args[1], "id", None)
            if name in func.params:
                return name
    return None


class Reaching:
    """Which assignment a variable read refers to, where exactly one is possible.

    ``keys`` maps a ``Name`` node to ``name@line`` of that assignment (``name@0`` for a parameter). A name that several
    assignments may reach has no entry, and then all of them count.
    """

    def __init__(self, func):
        self.keys = {}
        free = {n for node in func.nodes if isinstance(node, (ast.Global, ast.Nonlocal)) for n in node.names}
        self.free = free
        args = func.node.args
        names = [a.arg for a in func.arg_nodes]
        now = {name: name + "@0" for name in names if name not in free}
        now.update({a.arg: None for a in (args.vararg, args.kwarg) if a is not None})
        self.block(func.node.body, now)

    def bound_in(self, *parts):
        nodes = [n for part in parts for n in walk_own(part)]
        return {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {
            n.name for n in nodes if isinstance(n, ast.ExceptHandler) and n.name}

    def read(self, node, now):
        """Visit an expression."""
        if node is None:
            return
        if isinstance(node, ast.Name):
            if now.get(node.id) is not None:
                self.keys[node] = now[node.id]
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            inner = dict(now)
            for part in node.generators:
                self.read(part.iter, inner)
                self.write(part.target, inner)
                for test in part.ifs:
                    self.read(test, inner)
            for part in ([node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]):
                self.read(part, inner)
        elif isinstance(node, ast.Lambda):
            hidden = {a.arg for a in ast.walk(node.args) if isinstance(a, ast.arg)}
            self.read(node.body, {k: v for k, v in now.items() if k not in hidden})
        elif isinstance(node, ast.NamedExpr):
            self.read(node.value, now)
            now[node.target.id] = None
        else:
            for child in ast.iter_child_nodes(node):
                self.read(child, now)

    def write(self, target, now):
        """Visit an assignment target. Every bound name gets a key of its own."""
        if isinstance(target, ast.Name):
            if target.id not in self.free:
                now[target.id] = self.keys[target] = f"{target.id}@{target.lineno}:{target.col_offset}"
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                self.write(item, now)
        elif isinstance(target, ast.Starred):
            self.write(target.value, now)
        else:
            self.read(target, now)

    @staticmethod
    def merge(now, *ends):
        for name in set().union(*ends):
            values = {end.get(name) for end in ends}
            now[name] = values.pop() if len(values) == 1 else None

    def block(self, body, now):
        """Visit statements in order. ``now`` maps a name to its key, or to None after a merge of different ones."""
        for stmt in body:
            if isinstance(stmt, ast.If):
                self.read(stmt.test, now)
                one, two = dict(now), dict(now)
                self.block(stmt.body, one)
                self.block(stmt.orelse, two)
                ends = [end for end, part in ((one, stmt.body), (two, stmt.orelse)) if not leaves(part)]
                self.merge(now, *(ends or [one, two]))
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                if not isinstance(stmt, ast.While):
                    self.read(stmt.iter, now)
                changed = self.bound_in(stmt.body)
                before = dict(now)
                now.update(dict.fromkeys(changed))
                if isinstance(stmt, ast.While):
                    self.read(stmt.test, now)
                else:
                    self.write(stmt.target, now)
                self.block(stmt.body, now)
                self.merge(now, before, dict(now))
                self.block(stmt.orelse, now)
            elif isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
                before = dict(now)
                self.block(stmt.body, now)
                broken = dict(before)
                broken.update(dict.fromkeys(self.bound_in(stmt.body)))
                self.block(stmt.orelse, now)
                ends = [dict(now)] if not leaves(stmt.body + stmt.orelse) else []
                for handler in stmt.handlers:
                    one = dict(broken)
                    if handler.name:
                        one[handler.name] = None
                    self.block(handler.body, one)
                    if not leaves(handler.body):
                        ends.append(one)
                if stmt.finalbody:
                    now.update(dict.fromkeys(self.bound_in(stmt.body, stmt.orelse, *(h.body for h in stmt.handlers))))
                elif ends:
                    self.merge(now, *ends)
                self.block(stmt.finalbody, now)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    self.read(item.context_expr, now)
                    if item.optional_vars is not None:
                        self.write(item.optional_vars, now)
                self.block(stmt.body, now)
            elif isinstance(stmt, ast.Match):
                now.update(dict.fromkeys(self.bound_in(stmt)))
                for case in stmt.cases:
                    self.block(case.body, dict(now))
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                self.read(stmt.value, now)
                if stmt.value is not None:
                    for target in stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]:
                        self.write(target, now)
            elif isinstance(stmt, ast.AugAssign):
                self.read(stmt.value, now)
                self.read(stmt.target, now)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                now[stmt.name] = None
            elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
                now.update({(a.asname or a.name).split(".")[0]: None for a in stmt.names})
            else:
                self.read(stmt, now)


def leaves(body):
    """The block never reaches the statement after it."""
    return bool(body) and isinstance(body[-1], (ast.Return, ast.Raise, ast.Continue, ast.Break))


def bound_names(func):
    names = {a.arg for a in getattr(func, "arg_nodes", [])}
    if func.is_function:
        args = func.node.args
        names.update(a.arg for a in (args.vararg, args.kwarg) if a is not None)
    for node in func.nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)  # lambda parameters
    return names


def _setattr_target(node):
    """Object of ``setattr(obj, name, value)`` or ``object.__setattr__(obj, name, value)``."""
    name = getattr(node.func, "id", getattr(node.func, "attr", ""))
    if len(node.args) == 3 and (name == "__setattr__" or (name == "setattr" and isinstance(node.func, ast.Name))):
        return node.args[0]
    return None


def _setattr_name(node):
    if _setattr_target(node) is None:
        return None
    name = node.args[1]
    return name.value if isinstance(name, ast.Constant) and isinstance(name.value, str) else None
