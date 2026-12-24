#!/usr/bin/env python3
"""Dependency map of the code, generated from a static scan (issue #113). Standard library only.

    python tools/depmap.py check                 import contract; exit code 1 on a violation
    python tools/depmap.py show NAME [NAME ...]  who writes and who reads a module, a class or an attribute
    python tools/depmap.py report [SECTION]      summary | contract | links | unread | unwritten | hosts | blind
    python tools/depmap.py build [--out DIR]     depmap.html, depmap.txt and depmap.json (default build/depmap/)

NAME is ``src/storage.py`` or ``storage``, ``Experience``, ``Experience.reward``, or a bare attribute ``reward``.
Nothing is imported or executed. What a save loses is a run, not a scan: ``tools/depmap_saveload.py``.

Every attribute access carries how its owner was found:

- ``typed``: the class of the receiver follows from the code (``self``, a constructor call, an annotation, an
  argument at a call site, an element of a typed container).
- ``name``: the receiver is unknown, and one class family outside tests declares the name.
- ``ambiguous``: several classes declare the name, or a builtin type has it too. Counted, never drawn as a link.

Names passed to ``getattr``, ``setattr`` and ``hasattr`` are followed through constants, loops over literal tuples and
arguments. The rest is listed by ``report blind``. See ``Docs/specs/issue-113-dependency-map.en.md``.
"""

from __future__ import annotations

import argparse
import collections
import errno
import gc
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from depmap_scan import CORE, READS, TESTS, WRITES, Project, list_python_files  # noqa: E402

ROOT = HERE.parent
TEMPLATE = HERE / "depmap_page.html"


# --------------------------------------------------------------------------------------------------------------------
# The map: plain data, the same in the cache and in depmap.json

# Copying an object field by field is not a use of the fields.
COPYING = {
    "__getstate__", "__setstate__", "__reduce__", "__reduce_ex__", "__copy__", "__deepcopy__", "__post_init__"}


def make_map(project):
    """Scan result as JSON data."""
    declared = {attr for cls in project.classes if not cls.unit.is_test for attr in cls.declares}
    return {
        "files": {
            unit.rel: {
                "scope": unit.scope,
                "host": unit.host,
                "lines": len(unit.source.splitlines()),
                "imports": {rel: [min(line for line, _ in at), all(lazy for _, lazy in at)]
                            for rel, at in sorted(unit.imports.items())},
                "external": {name: min(lines) for name, lines in sorted(unit.external.items())},
                "private": sorted(unit.private_imports),
            }
            for unit in project.units.values()
        },
        "classes": {
            cls.id: {
                "name": cls.name,
                "file": cls.unit.rel,
                "line": cls.node.lineno,
                "mro": [c.id for c in cls.mro()],
                "enum": cls.is_enum,
                "declares": dict(sorted(cls.declares.items())),
                "bulk": sorted({(rel, line, name) for rel, line, name in cls.bulk}),
            }
            for cls in sorted(project.classes, key=lambda c: c.id)
        },
        "accesses": [list(a) for a in project.accesses],
        "strings": {name: sorted(at) for name, at in sorted(project.mentions.items()) if name in declared},
        "blind": [list(b) for b in project.blind],
        "dynamic_imports": sorted(project.dynamic_imports),
        "broken": project.broken,
    }


def make_imports(project):
    """The part of the map that needs no type inference."""
    project.accesses, project.mentions = [], {}
    return make_map(project)


def fingerprint(root):
    digest = hashlib.sha256()
    for name in ("depmap.py", "depmap_scan.py"):
        digest.update((HERE / name).read_bytes())
    for rel in list_python_files(root):
        digest.update(rel.encode("utf-8") + b"\0" + hashlib.sha256((root / rel).read_bytes()).digest())
    return digest.hexdigest()


def load_map(root, cache=True):
    """The map of the working tree. A scan takes seconds, so the result is kept until a file changes."""
    root = Path(root).resolve()
    store = root / "build" / "depmap" / "cache.json"
    key = fingerprint(root)
    if cache:
        try:
            kept = json.loads(store.read_text(encoding="utf-8"))
            if kept.get("key") == key:
                return Map(kept["map"])
        except (OSError, ValueError, AttributeError):
            pass
    running = gc.isenabled()
    gc.disable()  # millions of short-lived sets, no cycles worth collecting
    try:
        data = json.loads(json.dumps(make_map(Project(root).scan())))
    finally:
        if running:
            gc.enable()
    if cache:
        try:
            store.parent.mkdir(parents=True, exist_ok=True)
            write_text(store, json.dumps({"key": key, "map": data}, ensure_ascii=False, separators=(",", ":")))
        except OSError:
            pass  # a read-only checkout still gets its answer
    return Map(data)


def write_text(path, text):
    """Replace a file in one step."""
    draft = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    draft.write_text(text, encoding="utf-8", newline="\n")
    os.replace(draft, path)


class Map:
    """Questions to the scan result."""

    def __init__(self, data):
        self.data = data
        self.files, self.classes = data["files"], data["classes"]
        self.tests = {rel for rel, info in self.files.items() if info["scope"] == TESTS}
        self.by_attr = collections.defaultdict(list)
        for row in data["accesses"]:
            self.by_attr[row[0]].append(row)

    def core(self):
        return [rel for rel, info in self.files.items() if info["scope"] == CORE]

    def top(self, owner, attr):
        """The base that declares ``attr`` first: a field and its redefinition in a subclass are one field."""
        mro = [c for c in self.classes[owner]["mro"] if attr in self.classes[c]["declares"]]
        return mro[-1] if mro else owner

    def declared(self, owner, attr):
        return any(attr in self.classes[c]["declares"] for c in self.classes[owner]["mro"])

    # -- imports

    def layers(self):
        """{core module: layer}. Layer 1 imports nothing of the core; members of a cycle share a layer."""
        core = set(self.core())
        graph = {rel: [t for t in self.files[rel]["imports"] if t in core] for rel in sorted(core)}
        groups = components(graph)
        of = {rel: i for i, group in enumerate(groups) for rel in group}
        depth = {}
        for i, group in enumerate(groups):  # components() yields a group after everything it imports
            depth[i] = 1 + max((depth[of[t]] for rel in group for t in graph[rel] if of[t] != i), default=0)
        return {rel: depth[of[rel]] for rel in sorted(core)}

    def cycles(self):
        core = set(self.core())
        graph = {rel: [t for t in self.files[rel]["imports"] if t in core] for rel in sorted(core)}
        return [sorted(group) for group in components(graph) if len(group) > 1]

    def contract(self):
        """[(rule, file, line, text)] of every broken rule."""
        out = [("file-does-not-parse", rel, line, text) for rel, line, text in self.data["broken"]]
        for rel, info in self.files.items():
            scope = info["scope"]
            for target, (line, _lazy) in info["imports"].items():
                other = self.files[target]
                if scope == CORE and other["scope"] != CORE:
                    out.append(("core-imports-core-only", rel, line, f"imports {target}"))
                elif info["host"] and scope != TESTS and other["host"] not in (None, info["host"]):
                    out.append(("hosts-are-separate", rel, line, f"imports {target}"))
                elif info["host"] and scope != TESTS and other["scope"] == TESTS:
                    out.append(("code-does-not-import-tests", rel, line, f"imports {target}"))
            if scope == CORE:
                for name, line in info["external"].items():
                    if name not in sys.stdlib_module_names:
                        out.append(("core-is-stdlib-only", rel, line, f"imports {name}"))
        for group in self.cycles():
            path = shortest_cycle({rel: [t for t in self.files[rel]["imports"] if t in group] for rel in group})
            lines = [self.files[rel]["imports"][target][0] for rel, target in zip(path, path[1:] + path[:1])]
            text = " -> ".join([f"{rel}:{line}" for rel, line in zip(path, lines)] + path[:1])
            if len(group) > len(path):
                text += f" ({len(group)} modules in this knot, the shortest cycle is shown)"
            out.append(("core-has-no-import-cycles", path[0], lines[0], text))
        return sorted(out)

    # -- attributes

    def links(self):
        """{(file, file of the owner): rows} where the first touches fields of the second without importing it."""
        out = collections.defaultdict(list)
        core = set(self.core())
        sites = collections.defaultdict(list)  # one place may have several possible owners
        for row in self.data["accesses"]:
            if row[1] is not None and row[4] in core:
                sites[(row[0], row[3], row[4], row[5])].append(row)
        for (_attr, _kind, rel, _line), rows in sites.items():
            homes = {self.classes[row[1]]["file"] for row in rows}
            if rel in homes or homes & set(self.files[rel]["imports"]):
                continue  # an owner this file knows explains the place
            for row in rows:
                if self.classes[row[1]]["file"] in core:
                    out[(rel, self.classes[row[1]]["file"])].append(row)
        return dict(sorted(out.items()))

    def _fields(self):
        """{(top owner, attribute): rows} and the attribute names touched on objects of unknown class."""
        rows, vague = collections.defaultdict(list), collections.defaultdict(set)
        for row in self.data["accesses"]:
            if row[1] is None:
                if row[4] not in self.tests:
                    vague[row[0]].add(row[3])
            else:
                rows[(self.top(row[1], row[0]), row[0])].append(row)
        return rows, vague

    def _finding(self, owner, attr, rows):
        info = self.classes[owner]
        enumerated = sorted({tuple(b) for c in info["mro"] for b in self.classes[c]["bulk"]
                             if b[2].rpartition(".")[2] not in COPYING})
        return {
            "class": owner,
            "attr": attr,
            "sites": [r for r in rows if r[4] not in self.tests],
            "tests": [r for r in rows if r[4] in self.tests],
            "strings": self.data["strings"].get(attr, []),
            "enumerated": enumerated,
        }

    def unread(self):
        """Fields that code writes and only tests, or nobody, read by name."""
        rows, vague = self._fields()
        out = []
        for (owner, attr), found in sorted(rows.items()):
            info = self.classes[owner]
            if info["file"] in self.tests or info["enum"] or info["declares"].get(attr) in ("method", "property"):
                continue
            here = [r for r in found if r[4] not in self.tests]
            if not here or not any(r[3] in WRITES for r in here) or any(r[3] in READS for r in here):
                continue
            if vague.get(attr, set()) & READS:
                continue
            item = self._finding(owner, attr, found)
            item["tests"] = [r for r in item["tests"] if r[3] in READS]
            out.append(item)
        return out

    def unwritten(self):
        """Fields that code reads and only tests, or nobody, write."""
        rows, vague = self._fields()
        filled = set()  # places where another possible owner does have the field
        for (owner, attr), found in rows.items():
            if self.classes[owner]["declares"].get(attr) not in (None, "slot", "class") or any(
                    r[3] in WRITES and r[4] not in self.tests for r in found):
                filled.update((attr, r[4], r[5]) for r in found)
        out, same = [], {}
        for (owner, attr), found in sorted(rows.items()):
            info = self.classes[owner]
            kind = info["declares"].get(attr)
            if info["file"] in self.tests or info["enum"] or kind not in (None, "slot", "class"):
                continue
            here = [r for r in found if r[4] not in self.tests]
            if any(r[3] in WRITES for r in here):
                continue
            here = [r for r in here if (attr, r[4], r[5]) not in filled]
            if not any(r[3] in "rgc" for r in here):
                continue
            if vague.get(attr, set()) & WRITES or (kind is None and not all(r[2] == "typed" for r in here)):
                continue
            item = self._finding(owner, attr, found)
            item["tests"] = [r for r in item["tests"] if r[3] in WRITES]
            asked = {r[6] for r in here if r[3] == "h"}
            item["direct"] = kind is None and any(r[3] in "rc" and r[6] not in asked for r in here)
            item["also"] = []
            places = (attr, *sorted((r[4], r[5]) for r in here))
            if places in same:  # the same place seen through several possible classes is one finding
                same[places]["also"].append(owner)
                continue
            same[places] = item
            out.append(item)
        return out

    def hosts(self):
        """{host: {core class: {member: {"private", "added", "rows"}}}}: what a host relies on in the core."""
        out = {}
        for row in self.data["accesses"]:
            attr, owner, _conf, _kind, rel = row[:5]
            info = self.files[rel]
            if owner is None or not info["host"] or info["scope"] == TESTS:
                continue
            if self.files[self.classes[owner]["file"]]["scope"] != CORE:
                continue
            members = out.setdefault(info["host"], {}).setdefault(owner, {})
            item = members.setdefault(attr, {
                "private": attr.startswith("_"), "added": not self.declared(owner, attr), "rows": []})
            item["rows"].append(row)
        return {host: {c: dict(sorted(m.items())) for c, m in sorted(of.items())} for host, of in sorted(out.items())}

    def overrides(self):
        """[(host, class, core class, private method)]: a host subclass replaces a private method of the core."""
        out = []
        for ident, info in self.classes.items():
            host = self.files[info["file"]]["host"]
            if not host or info["file"] in self.tests:
                continue
            for attr, kind in info["declares"].items():
                if kind != "method" or not attr.startswith("_") or attr.startswith("__"):
                    continue
                for base in info["mro"][1:]:
                    if (self.files[self.classes[base]["file"]]["scope"] == CORE
                            and self.classes[base]["declares"].get(attr) == "method"):
                        out.append((host, ident, base, attr))
                        break
        return sorted(out)


def components(graph):
    """Strongly connected components, imports first."""
    index, low, stack, out = {}, {}, [], []

    def visit(start):
        todo = [(start, iter(graph[start]))]
        index[start] = low[start] = len(index)
        stack.append(start)
        while todo:
            node, rest = todo[-1]
            for target in rest:
                if target not in index:
                    index[target] = low[target] = len(index)
                    stack.append(target)
                    todo.append((target, iter(graph[target])))
                    break
                if target in stack:
                    low[node] = min(low[node], index[target])
            else:
                todo.pop()
                if todo:
                    low[todo[-1][0]] = min(low[todo[-1][0]], low[node])
                if low[node] == index[node]:
                    cut = stack.index(node)
                    out.append(sorted(stack[cut:]))
                    del stack[cut:]

    for node in graph:
        if node not in index:
            visit(node)
    return out


def shortest_cycle(graph):
    """The shortest closed path of a strongly connected graph, as a list of its nodes."""
    best = None
    for start in sorted(graph):
        came, todo = {start: None}, collections.deque([start])
        while todo:
            node = todo.popleft()
            if start in graph[node]:
                path = []
                while node is not None:
                    path.append(node)
                    node = came[node]
                if best is None or len(path) < len(best):
                    best = path[::-1]
                break
            for target in graph[node]:
                if target not in came:
                    came[target] = node
                    todo.append(target)
    return best


# --------------------------------------------------------------------------------------------------------------------
# Text


def short(ident):
    return ident.split(":", 1)[1]


def grouped(rows, limit=0):
    """``src/agent.py:12,40 Agent.step`` per file and function, then a count of what was left out."""
    places = collections.OrderedDict()
    for row in rows:
        places.setdefault((row[4], row[6]), []).append(row)
    lines = []
    for (rel, func), at in places.items():
        numbers = ",".join(str(n) for n in sorted({r[5] for r in at}))
        guess = "" if all(r[2] == "typed" for r in at) else "  (by name)"
        lines.append(f"{rel}:{numbers} {func}{guess}")
    if limit and len(lines) > limit:
        lines = lines[:limit] + [f"... {len(lines) - limit} more places, add --all"]
    return lines


def show_attr(m, attr, owner=None, full=False):
    rows = m.by_attr.get(attr, [])
    if owner is not None:
        family = {c for c, info in m.classes.items() if owner in info["mro"]} | set(m.classes[owner]["mro"])
        rows = [r for r in rows if r[1] in family]
    owners = sorted({r[1] for r in rows if r[1]})
    owners += [c for c, info in m.classes.items() if attr in info["declares"] and c not in owners
               and (owner is None or c in family) and info["file"] not in m.tests]
    out = []
    for ident in owners:
        info = m.classes[ident]
        kind = info["declares"].get(attr, "not declared by the class")
        out.append(f"{short(ident)}.{attr}  [{kind}]  {info['file']}:{info['line']}")
        mine = [r for r in rows if r[1] == ident]
        for title, kinds in (("written", WRITES | {"d"}), ("read", READS)):
            code = [r for r in mine if r[3] in kinds and r[4] not in m.tests]
            tests = {r[4] for r in mine if r[3] in kinds and r[4] in m.tests}
            tail = f"  (+ {len(tests)} test files)" if tests else ""
            out.append(f"  {title}:{tail}" if code or tests else f"  {title}: nowhere")
            out += ["    " + line for line in grouped(code, 0 if full else 12)]
            if full:
                out += ["    " + line for line in grouped([r for r in mine if r[3] in kinds and r[4] in m.tests])]
        bulk = sorted({(b[0], b[2]) for c in info["mro"] for b in m.classes[c]["bulk"]})
        if bulk:
            out.append("  enumerated with all fields: " + ", ".join(f"{rel} {func}" for rel, func in bulk))
    vague = [r for r in rows if r[1] is None and r[4] not in m.tests]
    if vague and owner is None:
        out.append(f"{attr} on an object of unknown class:")
        out += ["  " + line.replace("  (by name)", "") for line in grouped(vague, 0 if full else 12)]
    return out


def show_class(m, ident, full=False):
    info = m.classes[ident]
    out = [f"{short(ident)}  {info['file']}:{info['line']}"]
    if len(info["mro"]) > 1:
        out.append("  bases: " + ", ".join(info["mro"][1:]))
    subs = sorted(c for c, other in m.classes.items() if ident in other["mro"][1:] and other["file"] not in m.tests)
    if subs:
        out.append("  subclasses: " + ", ".join(subs))
    bulk = sorted({(b[0], b[2]) for b in info["bulk"]})
    if bulk:
        out.append("  enumerated with all fields: " + ", ".join(f"{rel} {func}" for rel, func in bulk))
    names = set(info["declares"])
    touched = collections.defaultdict(list)
    for row in m.data["accesses"]:
        if row[1] == ident and row[4] not in m.tests:
            touched[row[0]].append(row)
    fields = sorted(n for n in names | set(touched) if info["declares"].get(n) not in ("method", "property"))
    methods = sorted(n for n in names if info["declares"][n] in ("method", "property"))

    def files(rows):
        count = collections.Counter(r[4] for r in rows)
        parts = [f"{'here' if rel == info['file'] else rel}({n})" for rel, n in count.most_common()]
        return ", ".join(parts if full or len(parts) <= 6 else parts[:6] + [f"+{len(parts) - 6} files"]) or "-"

    out.append("  fields: name | written in | read in      (count of places; `show Class.field` lists them)")
    for name in fields:
        rows = touched.get(name, [])
        note = "" if name in names else "  [set from outside, not declared]"
        vague = sum(1 for r in m.by_attr[name] if r[1] is None and r[4] not in m.tests)
        note += f"  [+{vague} places on an unknown class]" if vague else ""
        out.append(f"    {name} | {files([r for r in rows if r[3] in WRITES])}"
                   f" | {files([r for r in rows if r[3] in READS])}{note}")
    out.append("  methods used outside the file: name | used in")
    for name in methods:
        rows = [r for r in touched.get(name, []) if r[4] != info["file"]]
        if rows:
            out.append(f"    {name} | {files(rows)}")
    return out


def show_module(m, rel, full=False):
    info = m.files[rel]
    layer = m.layers().get(rel)
    out = [f"{rel}  [{info['scope']}{f', layer {layer}' if layer else ''}]  {info['lines']} lines"]
    imports = [target + (" (lazy)" if at[1] else "") for target, at in info["imports"].items()]
    out.append("  imports: " + (", ".join(imports) or "-"))
    users = collections.defaultdict(list)
    for other, data in m.files.items():
        if rel in data["imports"]:
            users[data["scope"]].append(other)
    for scope, names in sorted(users.items()):
        text = f"{len(names)} files" if scope == TESTS and not full else ", ".join(names)
        out.append(f"  imported by {scope}: {text}")
    out.append("  classes: " + (", ".join(short(c) for c, i in m.classes.items() if i["file"] == rel) or "-"))
    reach, reached = collections.defaultdict(set), collections.defaultdict(set)
    for attr, owner, _conf, kind, where, _line, _func in m.data["accesses"]:
        if owner is None or where in m.tests:
            continue
        home = m.classes[owner]["file"]
        if where == rel and home != rel and home not in info["imports"]:
            reach[owner].add(attr)
        elif home == rel and where != rel and kind in WRITES:
            reached[(owner, where)].add(attr)
    if reach:
        out.append("  touches fields and methods without importing the module:")
        # A host passes its own subclass into the core; for the core that is still the core class.
        near = {o: a for o, a in reach.items() if full or info["scope"] != CORE or
                m.files[m.classes[o]["file"]]["scope"] == CORE}
        out += [f"    {owner}: {listed(attrs, full)}" for owner, attrs in sorted(near.items())]
        if len(near) < len(reach):
            out.append(f"    and {len(reach) - len(near)} host classes passed in, add --all")
    if reached:
        out.append("  its fields are written from outside:")
        for (owner, where), attrs in sorted(reached.items()):
            out.append(f"    {short(owner)} <- {where}: {listed(attrs, full)}")
    return out


def listed(items, full=False, limit=14):
    items = sorted(items)
    if full or len(items) <= limit:
        return ", ".join(items)
    return ", ".join(items[:limit]) + f", +{len(items) - limit}"


def show(m, name, full=False):
    """Answer for one NAME, or None when the map does not know it."""
    text = name.strip().replace("\\", "/")
    text = text[2:] if text.startswith("./") else text
    files = [rel for rel in m.files if rel == text or rel.endswith("/" + text)]
    stem = [rel for rel in m.files if rel.rpartition("/")[2] == text + ".py" and rel not in m.tests]
    if files or (stem and "." not in text):
        found = files or stem
        out = []
        for rel in found:
            out += show_module(m, rel, full)
        return out
    known = [c for c, info in m.classes.items() if info["file"] not in m.tests]
    exact = [c for c in known if c == text or short(c) == text]
    if exact:
        return [line for ident in exact for line in show_class(m, ident, full)]
    head, _, attr = text.rpartition(".")
    owners = [c for c in known if head and (c == head or short(c) == head)]
    if owners:
        out = []
        for ident in owners:
            got = show_attr(m, attr, ident, full)
            out += [line for line in got if line not in out] if len(owners) > 1 else got
        return out or None
    return show_attr(m, text, None, full) or None


def report_summary(m):
    data = m.data
    code = [r for r in data["accesses"] if r[4] not in m.tests]
    conf = collections.Counter(r[2] for r in code)
    core = m.core()
    layers = m.layers()
    inside = sum(1 for rel in core for t in m.files[rel]["imports"] if t in layers)
    links = m.links()
    back = sum(1 for a, b in links if a in m.files[b]["imports"])
    unread = m.unread()
    clean = [f for f in unread if not f["strings"] and not f["enumerated"]]
    lines = [
        f"files: {len(m.files)} ({len(core)} core, {len(m.tests)} tests)",
        f"core imports: {inside} links, {max(layers.values(), default=0)} layers, {len(m.cycles())} cycles",
        f"import contract: {len(m.contract())} violations",
        f"attribute accesses outside tests: {len(code)}; owner typed {conf['typed']}, by name {conf['name']}, "
        f"unknown {conf['ambiguous'] + conf['orphan']}",
        f"core pairs coupled through attributes without an import: {len(links)}, "
        f"in {back} the import goes the other way",
        f"fields written and never read by name: {len(clean)} (+ {len(unread) - len(clean)} that may be read through a "
        f"string or an enumeration)",
        f"fields read and never written outside tests: {len(m.unwritten())}",
        f"places the scan cannot follow: {len(data['blind'])} computed names, "
        f"{len(data['dynamic_imports'])} computed imports",
    ]
    if data["broken"]:
        lines.append("not parsed: " + ", ".join(rel for rel, *_ in data["broken"]))
    return lines


def report_contract(m):
    found = m.contract()
    if not found:
        return ["import contract: ok (core imports only the core and the standard library, hosts do not import each "
                "other, code does not import tests, no import cycles in the core)"]
    return [f"{rel}:{line} {rule}: {text}" for rule, rel, line, text in found]


def report_links(m):
    out = []
    for (rel, home), rows in m.links().items():
        back = "  [imported the other way]" if rel in m.files[home]["imports"] else ""
        kinds = {r[0] for r in rows if r[3] in WRITES}
        out.append(f"{rel} -> {home}  {len(rows)} places{back}")
        out.append(f"  reads or calls: {listed({r[0] for r in rows if r[3] in READS}) or '-'}")
        if kinds:
            out.append(f"  WRITES: {listed(kinds)}")
    return out


def finding_lines(items, verb):
    out = []
    for item in items:
        notes = []
        if item.get("direct"):
            notes.append("read without a default")
        if item["tests"]:
            notes.append(f"{verb} only by tests: " + ", ".join(sorted({r[4] for r in item["tests"]})[:3]))
        if item["strings"]:
            notes.append("the name is also a string at " + ", ".join(f"{r}:{n}" for r, n in item["strings"][:2]))
        if item["enumerated"]:
            notes.append("enumerated with all fields at " + ", ".join(f"{b[0]}:{b[1]}" for b in item["enumerated"][:2]))
        if item.get("also"):
            notes.insert(0, "or " + ", ".join(short(c) for c in item["also"]))
        out.append(f"{short(item['class'])}.{item['attr']}" + (f"  [{'; '.join(notes)}]" if notes else ""))
        out += ["    " + line for line in grouped(item["sites"], 3)]
    return out


def by_scope(m, items):
    return sorted(items, key=lambda i: (m.files[m.classes[i["class"]]["file"]]["scope"] != CORE,
                                        bool(i["strings"] or i["enumerated"]), i["class"], i["attr"]))


def report_unread(m):
    return ["Fields that code writes and no code reads by name. A candidate list, not a verdict: check the notes."] + \
        finding_lines(by_scope(m, m.unread()), "read")


def report_unwritten(m):
    return ["Fields that code reads and no code outside tests writes: the default is all a run ever sees."] + \
        finding_lines(by_scope(m, m.unwritten()), "written")


def report_hosts(m):
    out = []
    for host, classes in m.hosts().items():
        private = {(c, a) for c, members in classes.items() for a, i in members.items() if i["private"]}
        total = sum(len(members) for members in classes.values())
        out.append(f"{host}: {total} members of {len(classes)} core classes, {len(private)} private")
        for ident, members in classes.items():
            public = [a for a, i in members.items() if not i["private"] and not i["added"]]
            hidden = [a for a, i in members.items() if i["private"] and not i["added"]]
            added = [a for a, i in members.items() if i["added"]]
            out.append(f"  {short(ident)} ({m.classes[ident]['file']}): {listed(public) or '-'}")
            if hidden:
                out.append(f"    PRIVATE: {listed(hidden, True)}")
            if added:
                out.append(f"    not declared by the core class: {listed(added, True)}")
        for _host, ident, base, attr in [o for o in m.overrides() if o[0] == host]:
            out.append(f"  {short(ident)} overrides private {short(base)}.{attr}")
        for rel, info in m.files.items():
            if info["host"] == host and rel not in m.tests:
                for target, name, line in info["private"]:
                    if m.files[target]["scope"] == CORE:
                        out.append(f"  {rel}:{line} imports private {name} from {target}")
    return out


def report_blind(m):
    out = ["Attribute names computed at run time. Fields of the classes named here may have more readers and writers."]
    out += [f"{rel}:{line} {func}: {call}()" + (f" on {', '.join(short(o) for o in owners)}" if owners else "")
            for rel, line, func, call, owners in m.data["blind"]]
    out += [f"{rel}:{line} import_module() with a computed name" for rel, line in m.data["dynamic_imports"]]
    return out


REPORTS = collections.OrderedDict([
    ("summary", report_summary), ("contract", report_contract), ("links", report_links), ("unread", report_unread),
    ("unwritten", report_unwritten), ("hosts", report_hosts), ("blind", report_blind)])


def whole_text(m):
    """One text file with everything a reader without the tool needs."""
    out = ["# Dependency map. Generated by tools/depmap.py from the working tree; do not edit.", ""]
    out += ["## Summary", ""] + report_summary(m) + ["", "## Core modules, bottom layer first", ""]
    layers = m.layers()
    for rel in sorted(layers, key=lambda r: (layers[r], r)):
        out += show_module(m, rel) + [""]
    for title, name in (("Hosts and the core", "hosts"), ("Written, never read by name", "unread"),
                        ("Read, never written outside tests", "unwritten"), ("What the scan cannot follow", "blind")):
        out += [f"## {title}", ""] + REPORTS[name](m) + [""]
    return "\n".join(out)


def page_data(m, commit, repo, saved):
    """What the page needs, without tests and with places folded per file."""
    layers = m.layers()

    def places(rows):
        at = collections.defaultdict(set)
        for row in rows:
            at[row[4]].add(row[5])
        return {rel: sorted(lines) for rel, lines in sorted(at.items())}

    fields = collections.defaultdict(lambda: ([], [], []))
    for row in m.data["accesses"]:
        if row[1] is None or m.classes[row[1]]["file"] in m.tests:
            continue
        slot = 2 if row[4] in m.tests else 0 if row[3] in WRITES else 1 if row[3] in READS else None
        if slot is not None:
            fields[(row[1], row[0])][slot].append(row)
    table = []
    for (owner, attr), (write, read, tests) in sorted(fields.items()):
        if not write and not read:
            continue
        kind = m.classes[owner]["declares"].get(attr, "outside")
        table.append([owner, attr, kind, places(write), places(read), len({r[4] for r in tests})])

    def finding(item):
        return [item["class"], item["attr"], places(item["sites"]), sorted({r[4] for r in item["tests"]}),
                item["strings"][:3], [f"{b[0]}:{b[1]}" for b in item["enumerated"][:3]]]

    return {
        "commit": commit,
        "repo": repo,
        "summary": {
            "files": len(m.files), "core": len(layers), "layers": max(layers.values(), default=0),
            "cycles": len(m.cycles()),
            "accesses": dict(collections.Counter(r[2] for r in m.data["accesses"] if r[4] not in m.tests)),
            "blind": len(m.data["blind"]) + len(m.data["dynamic_imports"]),
        },
        "modules": [[rel, layers[rel], m.files[rel]["lines"], [t for t in m.files[rel]["imports"] if t in layers]]
                    for rel in sorted(layers)],
        "links": [[a, b, sorted({r[0] for r in rows if r[3] in READS}), sorted({r[0] for r in rows if r[3] in WRITES}),
                   a in m.files[b]["imports"]] for (a, b), rows in m.links().items()],
        "contract": m.contract(),
        "fields": table,
        "unread": [finding(i) for i in by_scope(m, m.unread())],
        "unwritten": [finding(i) for i in by_scope(m, m.unwritten())],
        "hosts": {host: [[c, [[a, i["private"], i["added"], places(i["rows"])] for a, i in members.items()]]
                         for c, members in classes.items()] for host, classes in m.hosts().items()},
        "overrides": m.overrides(),
        "saveload": saved,
    }


def commit_of(root):
    try:
        out = subprocess.run(["git", "describe", "--always", "--dirty", "--abbrev=12", "--exclude=*"], cwd=root,
                             capture_output=True, text=True, check=True)
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def repo_of(root):
    """Address of the repository on GitHub, for links from the page to the lines. Empty for any other remote."""
    try:
        url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True,
                             check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""
    match = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    return f"https://github.com/{match.group(1)}" if match else ""


def build(m, root, out, saved=None):
    out.mkdir(parents=True, exist_ok=True)
    write_text(out / "depmap.txt", whole_text(m))
    write_text(out / "depmap.json", json.dumps(m.data, ensure_ascii=False, separators=(",", ":")))
    data = json.dumps(page_data(m, commit_of(root), repo_of(root), saved), ensure_ascii=False, separators=(",", ":"))
    page = TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", data.replace("<", "\\u003c"))
    write_text(out / "depmap.html", page)
    return [out / name for name in ("depmap.html", "depmap.txt", "depmap.json")]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog="See the head of this file.")
    parser.add_argument("--root", type=Path, default=ROOT, help="tree to scan (default: this repository)")
    parser.add_argument("--no-cache", action="store_true", help="scan again and keep nothing")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="import contract; exit code 1 on a violation")
    ask = commands.add_parser("show", help="who writes and who reads a module, a class or an attribute")
    ask.add_argument("name", nargs="+")
    ask.add_argument("--all", action="store_true", help="every place, tests included")
    tell = commands.add_parser("report", help=" | ".join(REPORTS))
    tell.add_argument("section", nargs="?", choices=list(REPORTS), default="summary")
    make = commands.add_parser("build", help="depmap.html, depmap.txt, depmap.json")
    make.add_argument("--out", type=Path, default=None, help="folder (default: build/depmap)")
    make.add_argument("--saveload", type=Path, default=None, help="JSON written by tools/depmap_saveload.py --json")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    root = args.root.resolve()
    if not root.is_dir():
        parser.error(f"no such folder: {root}")
    if args.command == "check":  # imports only, no inference
        m = Map(make_imports(Project(root)))
        print("\n".join(report_contract(m)))
        return 1 if m.contract() else 0
    m = load_map(root, cache=not args.no_cache)
    if m.data["broken"]:
        print("not parsed, so the answer is incomplete: " + ", ".join(rel for rel, *_ in m.data["broken"]),
              file=sys.stderr)
    if args.command == "report":
        print("\n".join(REPORTS[args.section](m)))
        return 0
    if args.command == "build":
        saved = json.loads(args.saveload.read_text(encoding="utf-8")) if args.saveload else None
        for path in build(m, root, args.out or root / "build" / "depmap", saved):
            print(path)
        return 0
    missing = 0
    for index, name in enumerate(args.name):
        answer = show(m, name, args.all)
        if index:
            print()
        if answer is None:
            missing += 1
            answer = [f"{name}: not found. Try a file (storage), a class (Experience), Class.field or a bare field."]
        print("\n".join(answer))
    return 1 if missing else 0


def run(command):
    """Run a command line whose reader may stop early, as ``| head`` does."""
    try:
        code = command()
        sys.stdout.flush()
    except OSError as error:
        if error.errno not in (errno.EPIPE, errno.EINVAL):  # Windows reports a closed pipe as EINVAL
            raise
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    return code


if __name__ == "__main__":
    sys.exit(run(main))
