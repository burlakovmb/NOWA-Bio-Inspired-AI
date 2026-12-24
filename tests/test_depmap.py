"""Issue #113: the dependency map (tools/depmap.py) and the save and load comparison (tools/depmap_saveload.py)."""

from __future__ import annotations

import collections
import json
import random
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import depmap  # noqa: E402
import depmap_saveload  # noqa: E402
from depmap_scan import WRITES, Project  # noqa: E402


def tree(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    return depmap.load_map(root, cache=False)


def owners(m, attr, kinds="rgchwumd"):
    """{(class, confidence, file, line)} of the accesses to ``attr``."""
    return {(depmap.short(r[1]) if r[1] else None, r[2], r[4], r[5]) for r in m.by_attr[attr] if r[3] in kinds}


def names(findings):
    return {(depmap.short(f["class"]), f["attr"]) for f in findings}


# -- the repository itself


def test_the_repository_keeps_the_import_contract():
    """The CI check of #113. ``python tools/depmap.py check`` prints the same list."""
    broken = depmap.Map(depmap.make_imports(Project(ROOT))).contract()
    assert broken == [], "\n" + "\n".join(f"{rel}:{line} {rule}: {text}" for rule, rel, line, text in broken)


@pytest.fixture(scope="module")
def repo():
    return depmap.load_map(ROOT, cache=False)


@pytest.fixture
def same_random():
    """An agent seeds the shared generator. Other tests must not notice."""
    state = random.getstate()
    yield
    random.setstate(state)


def class_in_map(m, value):
    """Id of the class of ``value``, or None for a class the scan cannot know, such as one built at run time."""
    cls = type(value)
    rel = Path(sys.modules[cls.__module__].__file__).resolve().relative_to(ROOT).as_posix()
    ident = f"{rel}:{cls.__qualname__.replace('<locals>.', '')}"
    return ident if ident in m.classes else None


def fields_without_a_writer(m, start):
    """({(class, field)} that ``start`` or an object it holds has and nobody writes by the map, number of fields seen).

    A class whose fields the core sets under a computed name is left out: ``report blind`` lists that place, and the
    field is not an error of the map.
    """
    written = {(m.top(r[1], r[0]), r[0]) for r in m.data["accesses"] if r[1] and r[3] in WRITES and r[4] not in m.tests}
    computed = {owner for rel, _line, _where, call, owners in m.data["blind"]
                if m.files[rel]["scope"] == "core" and "setattr" in call for owner in owners}
    seen, todo, missing, checked = {}, [start], set(), 0
    while todo:
        item = todo.pop()
        if id(item) in seen:
            continue
        seen[id(item)] = item
        if isinstance(item, dict):
            todo += item.values()
        elif isinstance(item, (list, tuple, set, collections.deque)):
            todo += item
        elif depmap_saveload.is_ours(item):
            held = depmap_saveload.fields(item)
            todo += held.values()
            ident = class_in_map(m, item)
            if ident is None or computed & set(m.classes[ident]["mro"]):
                continue
            checked += len(held)
            missing |= {(ident, name) for name in held if (m.top(ident, name), name) not in written
                        and not any(m.classes[c]["declares"].get(name) == "property" for c in m.classes[ident]["mro"])}
    return missing, checked


def test_every_field_of_a_living_agent_has_a_writer_in_the_map(repo, same_random):
    """The map against the objects it describes: a field nobody writes, by the map, cannot exist."""
    agent = depmap_saveload.build(seed=11)
    depmap_saveload.live(agent, 40, 11, [0.0])
    agent.sleep(cycles=2)
    missing, checked = fields_without_a_writer(repo, agent)
    assert checked > 1000
    assert missing == set()


def test_fields_in_use_are_not_reported(repo):
    """Real accesses that a search by name or a simple type rule gets wrong."""
    unread, unwritten = names(repo.unread()), names(repo.unwritten())
    assert ("Experience", "reward") not in unread
    assert ("Experience", "td_abs_snapshot") not in unread  # read through an untyped argument
    assert ("Experience", "reward") not in unwritten
    # Set from Agent on its sleep manager; Agent has a field of the same name.
    assert ("SleepManager", "bg_sleep_memories") not in unwritten


def test_the_map_does_not_count_itself_as_a_reader(repo):
    """depmap_saveload.py walks every field of an agent. Taken for a reader, it would hide unread fields."""
    assert not [rel for rel in repo.files if rel.startswith("tools/depmap")]


def test_most_owners_follow_from_the_code(repo):
    code = [r for r in repo.data["accesses"] if r[4] in set(repo.core())]
    assert sum(r[2] == "typed" for r in code) > 0.8 * len(code)


# -- imports


def test_each_rule_of_the_contract_reports_a_violation(tmp_path):
    m = tree(tmp_path, {
        "src/a.py": "import b\nimport json\n",
        "src/b.py": "def f():\n    import a\n",
        "src/c.py": "import numpy\n",
        "src/d.py": "import host_only\n",
        "Demo/One/src/host_only.py": "import a\nimport pygame\n",
        "Demo/Two/src/other.py": "import host_only\nimport helper_of_tests\n",
        "Demo/Two/tests/helper_of_tests.py": "",
        "Demo/Two/tests/test_other.py": "import host_only\nimport numpy\n",
    })
    assert m.contract() == [
        ("code-does-not-import-tests", "Demo/Two/src/other.py", 2, "imports Demo/Two/tests/helper_of_tests.py"),
        ("core-has-no-import-cycles", "src/a.py", 1, "src/a.py:1 -> src/b.py:2 -> src/a.py"),
        ("core-imports-core-only", "src/d.py", 1, "imports Demo/One/src/host_only.py"),
        ("core-is-stdlib-only", "src/c.py", 1, "imports numpy"),
        ("hosts-are-separate", "Demo/Two/src/other.py", 1, "imports Demo/One/src/host_only.py"),
    ]


def test_a_file_that_does_not_parse_is_a_violation(tmp_path, capsys):
    tree(tmp_path, {"src/a.py": "x = 1\n", "src/b.py": "\ndef (:\n"})
    assert depmap.main(["--root", str(tmp_path), "check"]) == 1
    assert "src/b.py:2 file-does-not-parse: " in capsys.readouterr().out
    depmap.main(["--root", str(tmp_path), "show", "b"])
    assert "not parsed, so the answer is incomplete: src/b.py" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        depmap.main(["--root", str(tmp_path / "nowhere"), "check"])


def test_check_fails_on_a_violation_and_names_the_shortest_cycle(tmp_path, capsys):
    tree(tmp_path, {
        "src/a.py": "import b\n", "src/b.py": "import c\n", "src/c.py": "import a\nimport d\n",
        "src/d.py": "\nimport c\n", "src/e.py": "",
    })
    assert depmap.main(["--root", str(tmp_path), "check"]) == 1
    assert "src/c.py:2 -> src/d.py:2 -> src/c.py (4 modules in this knot" in capsys.readouterr().out
    (tmp_path / "src/c.py").write_text("", encoding="utf-8")
    assert depmap.main(["--root", str(tmp_path), "check"]) == 0


def test_a_host_module_hides_the_core_module_of_the_same_name(tmp_path):
    m = tree(tmp_path, {
        "src/gui.py": "", "src/core.py": "import gui\n",
        "Demo/One/src/gui.py": "", "Demo/One/src/main.py": "import gui\nimport core\n",
    })
    assert set(m.files["Demo/One/src/main.py"]["imports"]) == {"Demo/One/src/gui.py", "src/core.py"}
    assert set(m.files["src/core.py"]["imports"]) == {"src/gui.py"}


def test_layers_and_relative_imports(tmp_path):
    m = tree(tmp_path, {
        "src/pack/__init__.py": "from .one import f\n",
        "src/pack/one.py": "from . import two\ndef f(): ...\n",
        "src/pack/two.py": "",
        "src/top.py": "from pack import f\n",
    })
    assert m.layers() == {"src/pack/two.py": 1, "src/pack/one.py": 2, "src/pack/__init__.py": 3, "src/top.py": 4}


# -- owners of attributes


EPISODE = """
    class Episode:
        __slots__ = ("reward", "note", "ghost", "step")
        def __init__(self, reward):
            self.reward = reward
        def __getstate__(self):
            return {name: getattr(self, name) for name in self.__slots__}
"""


def test_the_type_of_the_receiver_beats_the_name(tmp_path):
    m = tree(tmp_path, {
        "src/episode.py": EPISODE,
        "src/other.py": "class Other:\n    def __init__(self):\n        self.reward = 1\n",
        "src/store.py": """
            from episode import Episode
            class Store:
                def __init__(self):
                    self.items = []
                def add(self, value):
                    self.items.append((value, Episode(value)))
                def total(self):
                    return sum(item.reward for _, item in sorted(self.items, key=lambda pair: pair[0]))
            """,
        "src/use.py": "def show(store):\n    for _, item in store.items:\n        print(item.reward)\n",
        "src/main.py": "from store import Store\nfrom use import show\nshow(Store())\n",
    })
    assert owners(m, "reward", "r") >= {
        ("Episode", "typed", "src/store.py", 9), ("Episode", "typed", "src/use.py", 3)}
    assert not [o for o in owners(m, "reward", "r") if o[0] == "Other"]
    assert ("src/use.py", "src/episode.py") in m.links()
    assert ("src/store.py", "src/episode.py") not in m.links()


def test_a_field_set_from_outside_belongs_to_the_known_class(tmp_path):
    """Agent.sleep does setattr(self.sleep_manager, "memories", self.memories)."""
    m = tree(tmp_path, {
        "src/night.py": "class Night:\n    def run(self):\n        return getattr(self, 'memories', None)\n",
        "src/mind.py": """
            class Mind:
                def __init__(self, night=None):
                    self.night = night
                    self.memories = {}
                def sleep(self):
                    setattr(self.night, "memories", self.memories)
            """,
        "src/make.py": """
            from mind import Mind
            from night import Night
            def build(anything):
                Mind(anything)
                return Mind(Night())
            """,
    })
    assert ("Night", "name", "src/mind.py", 7) in owners(m, "memories", "w")
    assert ("Night", "memories") not in names(m.unwritten())


def test_names_from_a_loop_belong_to_that_loop(tmp_path):
    """load_agent reuses ``name`` in one loop after another."""
    m = tree(tmp_path, {
        "src/parts.py": """
            class One:
                def __init__(self):
                    self.a = 1
            class Two:
                def __init__(self):
                    self.b = 2
            """,
        "src/load.py": """
            from parts import One, Two
            def load(data):
                one, two = One(), Two()
                for name in ("a",):
                    setattr(one, name, data[name])
                for name in ("b",):
                    setattr(two, name, data[name])
                return one, two
            """,
    })
    assert {o[0] for o in owners(m, "a", "w")} == {"One"}
    assert {o[0] for o in owners(m, "b", "w")} == {"Two"}


def test_a_name_that_cannot_be_followed_is_reported(tmp_path):
    m = tree(tmp_path, {
        "src/episode.py": EPISODE,
        "src/use.py": "from episode import Episode\ndef get(key):\n    return getattr(Episode(1), 'x' + key)\n",
    })
    assert [(b[0], b[1], b[3], b[4]) for b in m.data["blind"]] == [
        ("src/use.py", 3, "getattr", ["src/episode.py:Episode"])]


def test_unread_and_unwritten_fields(tmp_path):
    m = tree(tmp_path, {
        "src/episode.py": EPISODE,
        "src/use.py": """
            from episode import Episode
            def record():
                item = Episode(1.0)
                item.note = "kept"
                return item.reward, getattr(item, "ghost", None)
            """,
        "tests/test_use.py": """
            from use import record
            from episode import Episode
            def test_record():
                item = Episode(1.0)
                item.ghost = 1
                assert item.note
            """,
    })
    unread, unwritten = m.unread(), m.unwritten()
    # __getstate__ copies every slot; that is not a reader of ``note``.
    assert names(unread) == {("Episode", "note")} and names(unwritten) == {("Episode", "ghost")}
    assert [r[4] for r in unread[0]["tests"]] == [r[4] for r in unwritten[0]["tests"]] == ["tests/test_use.py"]


def test_less_common_ways_to_read_and_write_a_field(tmp_path):
    m = tree(tmp_path, {
        "src/row.py": """
            from dataclasses import dataclass
            class Part:
                def update(self): ...
            @dataclass
            class Row:
                one: int
                two: int
            class Host:
                def __init__(self):
                    self.part = Part()
                def step(self, values):
                    self.part.update()
                    match Row(*values):
                        case Row(one=1, two=other):
                            return other
            """,
    })
    assert owners(m, "two", "w") == {("Row", "typed", "src/row.py", 14)}
    assert owners(m, "two", "r") == {("Row", "typed", "src/row.py", 15)}
    assert owners(m, "part", "r") == {("Host", "typed", "src/row.py", 13)} and not owners(m, "part", "m")
    assert m.unread() == [] and m.unwritten() == []


def test_a_stub_in_a_test_does_not_change_the_types_of_the_code(tmp_path):
    m = tree(tmp_path, {
        "src/episode.py": EPISODE,
        "src/use.py": "def show(item):\n    return item.reward\n",
        "src/main.py": "from episode import Episode\nfrom use import show\nshow(Episode(1))\n",
        "tests/test_use.py": """
            from use import show
            class Stub:
                reward = 2
            def test_show():
                assert show(Stub()) == 2
            """,
    })
    assert owners(m, "reward", "r") >= {("Episode", "typed", "src/use.py", 2)}
    assert not [o for o in owners(m, "reward") if o[0] == "Stub"]


def test_what_a_host_uses_in_the_core(tmp_path):
    m = tree(tmp_path, {
        "src/mind.py": """
            class Mind:
                def __init__(self):
                    self._clock = 0
                def step(self): ...
                def _tick(self): ...
            """,
        "Demo/Colony chinchillas/src/pet.py": """
            from mind import Mind
            class Pet(Mind):
                def _tick(self): ...
                def run(self):
                    self.step()
                    return self._clock
            """,
    })
    members = m.hosts()["colony"]["src/mind.py:Mind"]
    assert {name: item["private"] for name, item in members.items()} == {"_clock": True, "step": False}
    assert [(o[0], o[3]) for o in m.overrides()] == [("colony", "_tick")]


# -- output


def test_show_build_and_cache(tmp_path):
    files = {
        "src/episode.py": EPISODE.replace('"note"', '"note", "tag"') + "        # </script><b>\n",
        "src/use.py": "from episode import Episode\ndef f(e: Episode):\n    e.tag = '</script>'\n    return e.reward\n",
    }
    tree(tmp_path, files)
    first = depmap.load_map(tmp_path)
    assert (tmp_path / "build/depmap/cache.json").exists()
    assert depmap.load_map(tmp_path).data == first.data
    (tmp_path / "src/use.py").write_text("", encoding="utf-8")
    m = depmap.load_map(tmp_path)
    assert owners(m, "tag") == set(), "a changed file must be scanned again"

    text = "\n".join(depmap.show(first, "Episode.reward"))
    assert "src/episode.py:5 Episode.__init__" in text and "src/use.py:4 f" in text
    assert "Episode" in "\n".join(depmap.show(first, "episode"))
    assert depmap.show(first, "src/episode.py") == depmap.show(first, "episode")
    assert "reward | here(1) | src/use.py(1)" in "\n".join(depmap.show(first, "Episode"))
    assert depmap.show(first, "nothing_like_it") is None

    page, text, data = depmap.build(first, tmp_path, tmp_path / "out")
    html = page.read_text(encoding="utf-8")
    raw = html.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    assert json.loads(raw)["summary"]["core"] == 2
    assert "src/episode.py" in text.read_text(encoding="utf-8")
    assert json.loads(data.read_text(encoding="utf-8")) == first.data


def test_a_reader_that_stops_early_is_not_an_error():
    """``python tools/depmap.py check | head -0``"""
    code = "import sys; sys.path.insert(0, 'tools'); import depmap; sys.exit(depmap.run(lambda: print('x' * 10**6)))"
    process = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    process.stdout.close()
    assert process.stderr.read() == b"" and process.wait(timeout=60) == 0
    process.stderr.close()


# -- save and load


def test_comparison_tells_restored_lost_altered_and_untouched_apart():
    from affect import AffectiveState

    lived, loaded, new = AffectiveState(), AffectiveState(), AffectiveState()
    lived.timestamp = loaded.timestamp = new.timestamp = 0.0
    lived.valence = loaded.valence = 0.7
    lived.arousal = 0.9
    lived.threat, loaded.threat = 0.6, 0.4
    lived.extra = 1
    rows = depmap_saveload.Comparison(lived, loaded, new).rows
    verdicts = {field: depmap_saveload.verdict_of(counter) for (_owner, field), counter in rows.items()}
    assert verdicts["valence"] == "restored"
    assert verdicts["arousal"] == verdicts["extra"] == "lost"
    assert verdicts["threat"] == "altered"
    assert verdicts["curiosity"] == "not exercised"


def test_a_save_brings_back_what_the_agent_learned(same_random):
    rows = depmap_saveload.run(decisions=160, seed=11)
    verdicts = {(depmap.short(row["class"]), row["field"]): row["verdict"] for row in rows}
    for key in (("Experience", "reward"), ("Experience", "episode_id"), ("CorticalPattern", "strength"),
                ("NOWAHippocampus", "experiences"), ("CortexMemory", "patterns"), ("Agent", "_action_visit_counts")):
        assert verdicts[key] == "restored", key
