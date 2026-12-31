#!/usr/bin/env python3
"""Issue #125 bench: does the agent tell what it did from what the world did? One JSON line per call.

    python tools/bench_issue_125.py room --seeds 0-9 [--shuffled]
    python tools/bench_issue_125.py pain --seeds 0-9 [--shuffled]
    python tools/bench_issue_125.py forage --seeds 0-7 [--learn-by-agency] [--shuffled]
    python tools/bench_issue_125.py life --seeds 0-7 [--learn-by-agency] [--shuffled]
    python tools/bench_issue_125.py colony --seed 1 [--animals 12] [--minutes 60] [--learn-by-agency] [--shuffled] [--log PATH]

The bench knows the true cause of every change. The agent does not: it gets the context, the executed act and the
outcome, as from any host. Acts of ``room``, ``pain`` and ``forage`` are forced and come in a shuffled, balanced order.

- **room**: ``go_a`` and ``go_b`` change the place, ``eat`` takes the hunger away, ``rest`` does nothing. Hunger comes
  back by itself, a visitor comes and goes, a bell rings. The row has the attribution of the changes the act brought
  and of the others, over the second half of the run.
- **pain**: foraging is followed by food (0.5), another act by almost nothing (0.05). In ``thunder`` every act hurts
  while it thunders (-0.8), in ``trap`` foraging itself hurts every second time. The row has the attribution of the
  pain after foraging.
- **forage**: 160 forced acts, then the share of foraging in the choice of the agent on a quiet day; four acts, so
  chance is 0.25. ``calm``: foraging feeds. ``thunder`` and ``trap`` as in ``pain``. ``gift``: every second time food
  (0.8) falls from the sky whatever the agent does. ``feeder``: each act has its own place, foraging feeds (0.5).
  ``wasps``: the same, foraging hurts (-0.5). ``rare``: foraging always hurts (-0.5) and is one act of thirteen.
  ``spoiled``: foraging feeds for three days and hurts (-0.8) on the fourth. ``often``: every act feeds (0.5), and nine
  acts of twelve are foraging.
- **life**: the agent chooses by itself, 40 acts a day, and lives with what its choice brings; acts not named bring
  0.05. ``calm``: foraging feeds (0.5). ``blip``: it hurts (-0.8) on the fourth day only. ``turns``: it hurts from the
  fourth day on. ``mild``: the same with 0.3 and -0.2. ``second``: ``turns``, and grooming, the next best (0.3), hurts
  (-0.8) from the seventh day on. The row has the outcome the choice brings per act, from the change on, and for the
  last three worlds the share of the act that turned bad last.
- **colony**: the colony of ``tools/bench_issue_112_colony.py`` (founders with a genome, a seeded run). Own changes:
  another zone; hunger, thirst or tiredness that fell. Not own: needs that grew, an alarm call, a neighbour or a
  stranger that came or went while the animal stayed in its zone. An animal counts from its first night on. ``log_sha256`` covers one line per transition:
  the animal, the context, the act, who chose it, the uncertainty of the choice, the next context, the attribution.
  ``agency`` is read at the end of the run: the share of the outcomes judged awake, judged at night and not judged,
  and for both kinds the mean agency and the share of outcomes with an agency below 0.9.
  Two calls with one seed give one hash. ``--root`` runs another checkout, also one without a forward model.

``--learn-by-agency`` switches on ``PlasticityConfig.learn_by_agency`` (phase 2).
``--shuffled`` is the control: the model gets a random earlier act of the same agent instead of the executed one.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import logging
import os
import random
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from functools import partial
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

    for name in ("learn_change", "learn_outcome", "attribution", "agency"):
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


FORAGE_WORLDS = ("calm", "thunder", "trap", "gift", "feeder", "wasps", "rare", "spoiled", "often")


def forage(seed: int, learn_by_agency: bool = False, steps: int = 160, worlds=FORAGE_WORLDS) -> dict:
    acts = ("forage", "groom", "rest", "explore")
    row = {}
    for world in worlds:
        rng = random.Random(seed * 31)
        agent = build_agent(acts, seed)
        agent.plasticity.learn_by_agency = learn_by_agency
        apart = world in ("feeder", "wasps")
        others = [(True, act) for act in acts[1:]]
        order = {"rare": [(True, "forage")] + others * 4, "often": [(True, "forage")] * 9 + others}.get(
            world, [(event, act) for event in (True, False) for act in acts])
        for step, (event, act) in enumerate(balanced(rng, order, steps)):
            context = [f"bg{i}:{rng.randrange(2)}" for i in range(3)]
            outcome = 0.05 if act != "forage" and world != "often" else -0.5 if world in ("wasps", "rare") else 0.5
            if event and world in ("thunder", "gift"):
                context, outcome = context + [world], -0.8 if world == "thunder" else 0.8
            if act == "forage" and (world == "trap" and event or world == "spoiled" and step >= steps - NIGHT):
                outcome = -0.8
            agent.commit_executed_transition(act, outcome, context_events=context + [f"at:{act}"] * apart, dt=1.0)
            if step % NIGHT == NIGHT - 1:
                agent.sleep(cycles=2)
        shares = []
        for _ in range(4):
            quiet = copy.deepcopy(agent)
            quiet.step([f"bg{i}:{rng.randrange(2)}" for i in range(3)] + ["at:forage"] * apart, decision_only=True, dt=1.0)
            chances = quiet.thalamic_gate.last_probabilities or {}
            shares.append(chances.get("forage", 0.0) / (sum(chances.values()) or 1.0))
        row[world] = mean(shares)
    return row


LIVES = {  # days, the first day that counts, the act to give up, what the acts bring on a day
    "calm": (6, 1, None, lambda day: {"forage": 0.5}),
    "blip": (8, 3, None, lambda day: {"forage": -0.8 if day == 3 else 0.5}),
    "turns": (7, 3, "forage", lambda day: {"forage": 0.5 if day < 3 else -0.8}),
    "mild": (7, 3, "forage", lambda day: {"forage": 0.3 if day < 3 else -0.2}),
    "second": (9, 6, "groom", lambda day: {"forage": 0.5 if day < 3 else -0.8, "groom": 0.3 if day < 6 else -0.8}),
}


def life(seed: int, learn_by_agency: bool = False, worlds=tuple(LIVES), daily: bool = False) -> dict:
    row = {}
    for world in worlds:
        days, first, bad, brings = LIVES[world]
        rng = random.Random(seed * 31 + 3)
        agent = build_agent(("forage", "groom", "rest", "explore"), seed)
        agent.plasticity.learn_by_agency = learn_by_agency
        gains, shares = [], []
        calm_days = [] if daily and world == "calm" else None
        for day in range(days):
            outcomes = brings(day)
            day_gains = []
            for _ in range(NIGHT):
                context = [f"bg{i}:{rng.randrange(2)}" for i in range(3)]
                act = agent.step(context, decision_only=True, dt=1.0)
                if day >= first:
                    chances = agent.thalamic_gate.last_probabilities or {act: 1.0}
                    total = sum(chances.values()) or 1.0
                    step_gain = sum(p * outcomes.get(name, 0.05) for name, p in chances.items()) / total
                    gains.append(step_gain)
                    if calm_days is not None:
                        day_gains.append(step_gain)
                    shares.append(chances.get(bad, 0.0) / total)
                agent.commit_executed_transition(act, outcomes.get(act, 0.05), context_events=context, dt=1.0)
            agent.sleep(cycles=2)
            if calm_days is not None:
                calm_days.append(mean(day_gains) if day_gains else 0.0)
        row[world] = mean(gains)
        if calm_days is not None:
            row["calm_days"] = calm_days
        if bad:
            row[f"{world}_{bad}"] = mean(shares)
    return row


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
    lines, last, models, rewards, rated = [], {}, {}, [], []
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
        if reward is not None:
            rewards.append(float(reward))
            episode = self.hippocampus.experiences[-1]
            rated.append((episode, hasattr(episode, "agency")))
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
    if args.learn_by_agency:  # the colony builds its newborns itself, so the class is patched
        born = animal_class.__init__

        def init(self, *a, **kw):
            born(self, *a, **kw)
            self.plasticity.learn_by_agency = True

        animal_class.__init__ = init

    def founder(*a, **kw):
        kw.setdefault("genome", GenomeVector.random(random.Random(int(kw.get("rng_seed", 0)) + 500_000)))
        return animal_class(*a, **kw)

    bench.ChinchillaAgent = founder
    with tempfile.TemporaryDirectory() as folder:
        row = bench.run(args.seed, args.animals, args.minutes, folder, sim_clock=True)
    if args.log:
        Path(args.log).write_text("\n".join(lines) + "\n", encoding="utf-8")
    uncertainty.sort()
    judged = {name: [e.agency for e, awake in rated if hasattr(e, "agency") and awake == when]
              for name, when in (("awake", True), ("night", False))}
    total = max(1, sum(acts.values()))
    return {
        "seed": args.seed, "animals": args.animals, "minutes": args.minutes,
        **{key: row.get(key) for key in ("digest", "births", "deaths", "mean_stress")},
        "transitions": len(lines), "after_first_night": taught[True],
        "log_sha256": hashlib.sha256("\n".join(lines).encode()).hexdigest(),
        "largest_model": max((model.size() for model in models.values() if model is not None), default=0),
        "attribution": {name: [mean(values), len(values)] for name, values in sorted(shares.items())},
        "mean_outcome": mean(rewards),
        "agency": {**{name: [round(len(values) / max(1, len(rated)), 4), mean(values), mean([v < 0.9 for v in values])]
                      for name, values in judged.items()},
                   "open": round(1.0 - sum(map(len, judged.values())) / max(1, len(rated)), 4)},
        "acts": {name: round(count / total, 4) for name, count in acts.most_common()},
        "chosen_by": {name: round(count / total, 4) for name, count in sources.most_common()},
        "uncertainty_quartiles": [round(uncertainty[len(uncertainty) * k // 4], 4) for k in (1, 2, 3)]
        if uncertainty else None,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bench", choices=("room", "pain", "forage", "life", "colony"))
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="tree to measure")
    parser.add_argument("--seeds", default="0-9", help="all but colony: first-last")
    parser.add_argument("--seed", type=int, default=1, help="colony")
    parser.add_argument("--animals", type=int, default=12)
    parser.add_argument("--minutes", type=float, default=60.0)
    parser.add_argument("--learn-by-agency", action="store_true", help="forage, life and colony")
    parser.add_argument("--shuffled", action="store_true")
    parser.add_argument("--log", help="colony: write the transitions there")
    args = parser.parse_args(argv)
    if args.learn_by_agency and args.bench in ("room", "pain"):
        parser.error("--learn-by-agency is for forage, life and colony")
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
        run = {"room": room, "pain": pain, "forage": partial(forage, learn_by_agency=args.learn_by_agency),
               "life": partial(life, learn_by_agency=args.learn_by_agency)}[args.bench]
        rows = [run(seed) for seed in seeds]
        row = {"seeds": args.seeds, **{key: mean([r[key] for r in rows if r[key] is not None]) for key in rows[0]},
               "by_seed": rows}
    print(json.dumps({"bench": args.bench, "shuffled": args.shuffled, "learn_by_agency": args.learn_by_agency, **row}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
