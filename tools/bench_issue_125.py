#!/usr/bin/env python3
"""Issue #125 bench: does the agent tell what it did from what the world did? One JSON line per call.

    python tools/bench_issue_125.py room --seeds 0-9 [--shuffled]
    python tools/bench_issue_125.py pain --seeds 0-9 [--shuffled]
    python tools/bench_issue_125.py colony --seed 1 [--animals 12] [--minutes 60] [--shuffled] [--log PATH]

The bench knows the true cause of every change. The agent does not: it gets the context, the executed act and the
outcome, as from any host. Acts of ``room`` and ``pain`` are forced and come in a shuffled, balanced order.

- **room**: ``go_a`` and ``go_b`` change the place, ``eat`` takes the hunger away, ``rest`` does nothing. Hunger comes
  back by itself, a visitor comes and goes, a bell rings. The row has the attribution of the changes the act brought
  and of the others, over the second half of the run.
- **pain**: foraging is followed by food (0.5), another act by almost nothing (0.05). In ``thunder`` every act hurts
  while it thunders (-0.8), in ``trap`` foraging itself hurts every second time. The row has the attribution of the
  pain after foraging.
- **colony**: the colony of ``tools/bench_issue_112_colony.py`` (founders with a genome, a seeded run). Own changes:
  another zone; hunger, thirst or tiredness that fell. Not own: needs that grew, an alarm call, a neighbour or a
  stranger that came or went while the animal stayed in its zone. An animal counts from its first night on. ``log_sha256`` covers one line per transition:
  the animal, the context, the act, who chose it, the uncertainty of the choice, the next context, the attribution.
  Two calls with one seed give one hash. ``--root`` runs another checkout, also one without a forward model.

``--shuffled`` is the control: the model gets a random earlier act of the same agent instead of the executed one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import random
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

NIGHT = 40
NEEDS = ("hunger_bin", "thirst_bin", "wake_bin")
OTHERS = ("social_contact", "stranger_nearby")


def shuffle_efference_copy(seed: int) -> None:
    from forward_model import ForwardModel

    rng = random.Random(seed * 31 + 7)

    def shuffled(original):
        def call(self, context, act, felt):
            acts = self.__dict__.setdefault("_bench_acts", [])
            acts.append(act)
            return original(self, context, rng.choice(acts), felt)

        return call

    for name in ("learn_change", "learn_outcome", "attribution"):
        setattr(ForwardModel, name, shuffled(getattr(ForwardModel, name)))


def build_agent(actions, seed: int):
    from agent_factory import AgentConfig, AgentFactory
    from genome import GenomeVector

    genome = GenomeVector.random(random.Random(seed))
    factory = AgentFactory(AgentConfig(actions=list(actions), hippocampus_capacity=512))
    return factory.spawn(genome, rng=random.Random(seed), rng_seed=seed)


def balanced(rng, items, count: int) -> list:
    order = []
    while len(order) < count:
        block = list(items)
        rng.shuffle(block)
        order += block
    return order[:count]


def mean(values):
    return round(sum(values) / len(values), 4) if values else None


def room(seed: int, steps: int = 240) -> dict:
    rng = random.Random(seed * 31 + 1)
    acts = ("go_a", "go_b", "eat", "rest")
    agent = build_agent(acts, seed)
    place, hungry, visitor, bell = "a", True, False, False
    shares = {"own": [], "other": []}
    truth: dict = {}
    for step, act in enumerate(balanced(rng, acts, steps)):
        context = [f"place:{place}"] + ["hungry"] * hungry + ["visitor"] * visitor + ["bell"] * bell
        agent.commit_executed_transition(act, 0.0, context_events=context, dt=1.0)
        if step >= steps // 2:
            for event, share in agent.last_self_attribution.items():
                shares[truth[event]].append(share)
        if step % NIGHT == NIGHT - 1:
            agent.sleep(cycles=2)
        truth = {"place:a": "own", "place:b": "own", "visitor": "other", "bell": "other", "hungry": "other"}
        if act.startswith("go_"):
            place = act[3:]
        if act == "eat" and hungry:
            hungry, truth["hungry"] = False, "own"
        elif not hungry:
            hungry = rng.random() < 0.3
        visitor = visitor != (rng.random() < 0.2)
        bell = rng.random() < 0.15
    ordered = [(own > other) + 0.5 * (own == other) for own in shares["own"] for other in shares["other"]]
    return {"own": mean(shares["own"]), "other": mean(shares["other"]), "own_above_other": mean(ordered)}


def pain(seed: int, steps: int = 160) -> dict:
    from forward_model import OUTCOME

    acts = ("forage", "groom", "rest", "explore")
    row = {}
    for world in ("thunder", "trap"):
        rng = random.Random(seed * 31 + 2)
        agent = build_agent(acts, seed)
        for step, (bad, act) in enumerate(balanced(rng, [(bad, act) for bad in (True, False) for act in acts], steps)):
            context = [f"bg{i}:{rng.randrange(2)}" for i in range(3)] + ["thunder"] * (bad and world == "thunder")
            hurts = bad and (world == "thunder" or act == "forage")
            outcome = -0.8 if hurts else 0.5 if act == "forage" else 0.05
            agent.commit_executed_transition(act, outcome, context_events=context, dt=1.0)
            if step % NIGHT == NIGHT - 1:
                agent.sleep(cycles=2)
        shares = []
        for _ in range(8):
            context = [f"bg{i}:{rng.randrange(2)}" for i in range(3)] + ["thunder"] * (world == "thunder")
            shares.append(agent.forward_model.attribution(context, "forage", {OUTCOME: -0.8})[OUTCOME])
        row[world] = mean(shares)
    return row


def cause(before: list, after: list, event: str):
    """The true cause of a change in the colony, or None if the bench does not know it."""
    name, _, level = event.partition(":")
    if name == "zone":
        return "own"
    if name in NEEDS:
        old = next((e for e in before if e.startswith(name + ":")), None)
        new = next((e for e in after if e.startswith(name + ":")), None)
        return None if old is None or new is None else "own" if new < old else "grew"
    if name == "alarm_call":
        return "alarm"
    zones = [next((e for e in context if e.startswith("zone:")), None) for context in (before, after)]
    return "neighbour" if name in OTHERS and zones[0] == zones[1] else None


def colony(args) -> dict:
    sys.path.insert(0, str(Path(args.root).resolve() / "tools"))
    import bench_issue_28_colony as bench
    from bench_issue_112_colony import _make_deterministic
    from genome import GenomeVector

    _make_deterministic(args.seed)
    if args.shuffled:
        shuffle_efference_copy(args.seed)
    animal_class = bench.ChinchillaAgent
    commit = animal_class.commit_executed_transition
    lines, last, models = [], {}, {}
    shares, acts, sources, uncertainty, taught = defaultdict(list), Counter(), Counter(), [], Counter()

    def logged(self, action, reward=None, **kwargs):
        result = commit(self, action, reward, **kwargs)
        context = [str(event) for event in kwargs.get("context_events") or []]
        choice = getattr(self, "_last_decision_arbitration_output", None) or {}
        row = {"animal": self.agent_id, "context": context, "act": str(action), "decided": kwargs.get("decided_action"),
               "source": kwargs.get("override_source"), "uncertainty": choice.get("global_uncertainty")}
        acts[row["act"]] += 1
        sources[str(row["source"])] += 1
        if row["uncertainty"] is not None:
            uncertainty.append(float(row["uncertainty"]))
        previous = last.get(self.agent_id)
        last[self.agent_id] = row
        if previous is not None:
            share = dict(getattr(self, "last_self_attribution", {}))
            lines.append(json.dumps([previous, context, share], sort_keys=True))
            model = models[self.agent_id] = getattr(self, "forward_model", None)
            nights = getattr(model, "night", 0)
            taught[nights > 0] += 1
            for event, value in share.items():
                truth = cause(previous["context"], context, event)
                if truth and nights:
                    shares[truth].append(value)
        return result

    animal_class.commit_executed_transition = logged

    def founder(*a, **kw):
        kw.setdefault("genome", GenomeVector.random(random.Random(int(kw.get("rng_seed", 0)) + 500_000)))
        return animal_class(*a, **kw)

    bench.ChinchillaAgent = founder
    with tempfile.TemporaryDirectory() as folder:
        row = bench.run(args.seed, args.animals, args.minutes, folder, sim_clock=True)
    if args.log:
        Path(args.log).write_text("\n".join(lines) + "\n", encoding="utf-8")
    uncertainty.sort()
    total = max(1, sum(acts.values()))
    return {
        "seed": args.seed, "animals": args.animals, "minutes": args.minutes,
        **{key: row.get(key) for key in ("digest", "births", "deaths", "mean_stress")},
        "transitions": len(lines), "after_first_night": taught[True],
        "log_sha256": hashlib.sha256("\n".join(lines).encode()).hexdigest(),
        "largest_model": max((model.size() for model in models.values() if model is not None), default=0),
        "attribution": {name: [mean(values), len(values)] for name, values in sorted(shares.items())},
        "acts": {name: round(count / total, 4) for name, count in acts.most_common()},
        "chosen_by": {name: round(count / total, 4) for name, count in sources.most_common()},
        "uncertainty_quartiles": [round(uncertainty[len(uncertainty) * k // 4], 4) for k in (1, 2, 3)]
        if uncertainty else None,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bench", choices=("room", "pain", "colony"))
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="tree to measure")
    parser.add_argument("--seeds", default="0-9", help="room and pain: first-last")
    parser.add_argument("--seed", type=int, default=1, help="colony")
    parser.add_argument("--animals", type=int, default=12)
    parser.add_argument("--minutes", type=float, default=60.0)
    parser.add_argument("--shuffled", action="store_true")
    parser.add_argument("--log", help="colony: write the transitions there")
    args = parser.parse_args(argv)
    if os.environ.get("PYTHONHASHSEED") != "0":
        return subprocess.call([sys.executable, *sys.argv], env=dict(os.environ, PYTHONHASHSEED="0"))
    sys.path.insert(0, str(Path(args.root).resolve() / "src"))
    logging.getLogger("nowa.plasticity").setLevel(logging.ERROR)  # the bench sets no wake interval
    if args.bench == "colony":
        row = colony(args)
    else:
        first, _, final = args.seeds.partition("-")
        if args.shuffled:
            shuffle_efference_copy(int(first))
        seeds = range(int(first), int(final or first) + 1)
        rows = [{"room": room, "pain": pain}[args.bench](seed) for seed in seeds]
        row = {"seeds": args.seeds, **{key: mean([r[key] for r in rows if r[key] is not None]) for key in rows[0]},
               "by_seed": rows}
    print(json.dumps({"bench": args.bench, "shuffled": args.shuffled, **row}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
