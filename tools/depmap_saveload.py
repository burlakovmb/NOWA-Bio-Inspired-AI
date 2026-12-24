#!/usr/bin/env python3
"""What a saved agent loses: compare it before the save and after the load (issue #113). Standard library only.

    python tools/depmap_saveload.py [--decisions 400] [--seed 11] [--all] [--json FILE]

One agent lives ``--decisions`` decisions with a night every 150, is written by ``AgentStorage.save_agent(agent=...)``
and read into a new agent built the same way. Every field is then compared across three agents: the one that lived, the
loaded one, and a new one that neither lived nor loaded.

- ``restored``: life changed the field and the load brought the value back.
- ``lost``: life changed it, and after the load it is what a new agent has.
- ``altered``: after the load it is neither the lived value nor that of a new agent.
- ``not exercised``: life left the field as it was built. The run proves nothing about it.

The third agent is what makes ``restored`` mean something: without it an untouched field looks restored.

A lost field is a fact, not a verdict. Many are diagnostics of the last decision, and a labile or pending state may be
meant to die with the process. The number of places that read the field, taken from ``tools/depmap.py``, is there to
sort them. The clock is simulated and every generator but ``AffectiveSpace.rng`` is seeded, so two runs with the same
arguments give the same verdicts.
"""

from __future__ import annotations

import argparse
import collections
import collections.abc
import enum
import json
import logging
import random
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for folder in (str(ROOT / "tools"), str(SRC)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

import depmap  # noqa: E402

DECISION_S = 1.5
NIGHT_EVERY = 150
START = 1_700_000_000.0  # any fixed moment: the agents must not see the wall clock
ACTIONS = ("forage", "flee", "groom", "explore")
ABSENT = type("Absent", (), {"__repr__": lambda self: "<absent>"})()
SCALARS = (bool, int, float, str, bytes, type(None), enum.Enum)
LISTS = (list, tuple, collections.deque)


def build(seed):
    from agent import Agent
    from cortex import CortexMemory
    from hippocampus import NOWAHippocampus
    from intent_memory import IntentMemory
    from labile_layer import PlasticityConfig
    from selector import ActionSelector
    from sleep import SleepManager

    random.seed(seed)
    hippocampus, cortex, memory = NOWAHippocampus(max_experiences=256), CortexMemory(), IntentMemory()
    return Agent(
        hippocampus, cortex, ActionSelector(actions=list(ACTIONS)), SleepManager(hippocampus, cortex, memory), memory,
        rng_seed=seed, plasticity_config=PlasticityConfig(expected_wake_interval_s=NIGHT_EVERY * DECISION_S))


def live(agent, decisions, seed, clock):
    """Danger half of the time: fleeing pays then, foraging pays otherwise."""
    rng = random.Random(seed + 1)
    for index in range(decisions):
        clock[0] += DECISION_S
        danger = rng.random() < 0.5
        context = ["danger" if danger else "calm", rng.choice(("food", "no_food")), rng.choice(("light", "dark"))]
        action = agent.step(context_events=context, reward=None, decision_only=True, dt=DECISION_S)
        action = action if action in ACTIONS else ACTIONS[0]
        reward = 0.5 if action == ("flee" if danger else "forage") else -0.3
        agent.commit_executed_transition(action=action, reward=reward, context_events=context)
        if (index + 1) % NIGHT_EVERY == 0:
            agent.sleep(cycles=3)


def is_ours(value):
    """An instance of a class of the core."""
    module = sys.modules.get(type(value).__module__)
    path = getattr(module, "__file__", None)
    return bool(path) and SRC in Path(path).resolve().parents and not isinstance(value, SCALARS)


def fields(value):
    out = {}
    for cls in type(value).__mro__:
        slots = cls.__dict__.get("__slots__", ())
        for name in (slots,) if isinstance(slots, str) else slots:
            if name not in ("__dict__", "__weakref__") and hasattr(value, name):
                out[name] = getattr(value, name)
    out.update(getattr(value, "__dict__", {}))
    return out


def canon(value, seen=()):
    """Text that is equal for equal values and does not depend on object addresses or on the order of a set."""
    if value is ABSENT or isinstance(value, SCALARS):
        return repr(value)
    if id(value) in seen or len(seen) > 40:
        return "<cycle>"
    seen += (id(value),)
    name = type(value).__name__
    if isinstance(value, random.Random):
        return f"Random({value.getstate()!r})"
    if isinstance(value, collections.abc.Mapping):
        return f"{name}{{{', '.join(sorted(f'{canon(k, seen)}: {canon(v, seen)}' for k, v in value.items()))}}}"
    if isinstance(value, LISTS):
        return f"{name}[{', '.join(canon(v, seen) for v in value)}]"
    if isinstance(value, (set, frozenset)):
        return f"{name}[{', '.join(sorted(canon(v, seen) for v in value))}]"
    if callable(value) and not is_ours(value):
        return f"<callable {getattr(value, '__qualname__', name)}>"
    return f"{name}({canon(fields(value), seen)})"


def sample(value):
    # The state of a generator says nothing to a reader, and one built without a seed differs in every run.
    return "Random(...)" if isinstance(value, random.Random) else canon(value)[:80]


class Comparison:
    def __init__(self, lived, loaded, new):
        self.rows = {}  # (class id, field) -> Counter of verdicts
        self.sample = {}
        self.paths = {}
        self.first = {}  # id of a lived object -> the loaded object at the same place
        self.walk("agent", lived, loaded, new)

    def note(self, owner, field, path, verdict, before, after):
        key = (owner, field)
        self.rows.setdefault(key, collections.Counter())[verdict] += 1
        self.paths.setdefault(key, path)
        if verdict in ("lost", "altered"):
            self.sample.setdefault(key, (sample(before), sample(after)))

    def walk(self, path, lived, loaded, new):
        """Compare the fields of one core object."""
        self.first[id(lived)] = loaded
        mine, theirs = fields(lived), fields(loaded)
        blank = fields(new) if type(new) is type(lived) else {}
        owner = f"src/{type(lived).__module__.replace('.', '/')}.py:{type(lived).__qualname__}"
        for name in sorted(set(mine) | set(theirs)):
            # A constant of the class that a load copies into the object is the same constant.
            shared = getattr(type(lived), name, ABSENT)
            shared = ABSENT if hasattr(shared, "__get__") else shared  # a slot or a property, not a value
            self.field(owner, name, f"{path}.{name}", mine.get(name, shared), theirs.get(name, shared),
                       blank.get(name, shared))

    def field(self, owner, name, path, lived, loaded, new):
        if is_ours(lived):
            if id(lived) in self.first:  # a second reference, for example sleep_manager.value_layer
                if self.first[id(lived)] is loaded:
                    verdict = "restored" if new is ABSENT or not is_ours(new) else "not exercised"
                else:
                    verdict = "lost" if loaded is ABSENT or loaded is None else "altered"
                self.note(owner, name, path, verdict, f"the same {type(lived).__name__} as elsewhere", loaded)
            elif type(loaded) is type(lived):
                self.walk(path, lived, loaded, new)
            else:
                self.note(owner, name, path, "lost" if canon(loaded) == canon(new) else "altered", lived, loaded)
            return
        pairs = self.pairs(lived, loaded)
        if pairs is not None:
            for one, two in pairs:
                if id(one) not in self.first:
                    self.walk(path + "[]", one, two, ABSENT)
            self.note(owner, name, path, "restored", None, None)
            return
        before, after, blank = canon(lived), canon(loaded), canon(new)
        if before == blank:
            verdict = "not exercised" if after == before else "altered"
        else:
            verdict = "restored" if after == before else "lost" if after == blank else "altered"
            if verdict == "lost" and after == repr(ABSENT) and not lived and lived is not False:
                verdict = "not exercised"  # created empty on first use, still empty
        self.note(owner, name, path, verdict, lived, loaded)

    @staticmethod
    def pairs(lived, loaded):
        """Matching objects of two containers of core objects, so that a lost field is named, not the container."""
        if type(lived) is not type(loaded) or not isinstance(lived, (*LISTS, dict)):
            return None
        if not lived or len(lived) != len(loaded):
            return None
        if isinstance(lived, LISTS):
            pairs = list(zip(lived, loaded))
        elif isinstance(lived, dict) and lived.keys() == loaded.keys():
            pairs = [(lived[k], loaded[k]) for k in lived]
        else:
            return None
        return pairs if all(is_ours(a) and type(a) is type(b) for a, b in pairs) else None


def verdict_of(counter):
    for verdict in ("altered", "lost", "restored"):
        if counter[verdict]:
            return verdict
    return "not exercised"


def run(decisions, seed):
    """[{class, field, verdict, ...}] for every field the run saw."""
    logging.disable(logging.WARNING)
    clock, real = [START], time.time
    time.time = lambda: clock[0]
    try:
        from storage import AgentStorage

        lived = build(seed)
        live(lived, decisions, seed, clock)
        with tempfile.TemporaryDirectory() as folder:
            storage = AgentStorage(save_dir=folder)
            path = storage.save_agent(lived.hippocampus, lived.cortex, lived.selector, filename="run.nowa", agent=lived)
            clock[0] = START  # the new and the loaded agent are built at the same moment as the first
            loaded = build(seed)
            storage.load_agent(loaded.hippocampus, loaded.cortex, loaded.selector, path, agent=loaded)
            clock[0] = START
            new = build(seed)
        result = Comparison(lived, loaded, new)
    finally:
        time.time = real
        logging.disable(logging.NOTSET)
    rows = []
    for (owner, field), counter in sorted(result.rows.items()):
        verdict = verdict_of(counter)
        before, after = result.sample.get((owner, field), ("", ""))
        rows.append({"class": owner, "field": field, "path": result.paths[(owner, field)], "verdict": verdict,
                     "objects": sum(counter.values()), "hit": counter[verdict], "before": before, "after": after})
    return rows


def add_readers(rows, m):
    """How many places outside tests read each field, and how many of them are in the core."""
    for row in rows:
        family = set(m.classes[row["class"]]["mro"]) if row["class"] in m.classes else {row["class"]}
        reads = [r for r in m.by_attr.get(row["field"], ())
                 if r[1] in family and r[3] in "rgc" and r[4] not in m.tests]
        places = {(r[4], r[5]) for r in reads if r[4] != "src/storage.py"}
        row["readers"] = len(places)
        row["core_readers"] = sum(1 for rel, _ in places if m.files[rel]["scope"] == depmap.CORE)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--decisions", type=int, default=400)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--all", action="store_true", help="list the restored and the not exercised fields too")
    parser.add_argument("--json", type=Path, help="also write the rows here, for `depmap.py build --saveload`")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    rows = run(args.decisions, args.seed)
    add_readers(rows, depmap.load_map(ROOT))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        data = {"decisions": args.decisions, "seed": args.seed, "rows": rows}
        depmap.write_text(args.json, json.dumps(data, ensure_ascii=False, indent=1))
    count = collections.Counter(row["verdict"] for row in rows)
    print(f"{args.decisions} decisions, seed {args.seed}: " + ", ".join(
        f"{count[v]} {v}" for v in ("restored", "lost", "altered", "not exercised")))
    for verdict in ("altered", "lost") + (("restored", "not exercised") if args.all else ()):
        chosen = sorted((r for r in rows if r["verdict"] == verdict),
                        key=lambda r: (-r["core_readers"], -r["readers"], r["class"], r["field"]))
        print(f"\n{verdict}: field | read in core / anywhere | before -> after")
        for row in chosen:
            some = f" ({row['hit']} of {row['objects']} objects)" if row["objects"] > 1 else ""
            tail = f" | {row['before']} -> {row['after']}" if row["before"] else ""
            print(f"  {depmap.short(row['class'])}.{row['field']}{some} | "
                  f"{row['core_readers']} / {row['readers']}{tail}")
    return 0


if __name__ == "__main__":
    sys.exit(depmap.run(main))
