#!/usr/bin/env python3
"""Issue #112 benches: cortical memory over many nights, and the #85 contingency benches as the regression gate.

Two commands, each printing one JSON line per seed:

    python tools/bench_issue_112.py contingency --bench A --arm sleep200 --seeds 0-29
    python tools/bench_issue_112.py nights --world drift --nights 80 --seeds 0-5

``--root`` points at another checkout (default: this repository), so two trees run the same harness.

**contingency** is benches A and B of issue #85. Seven actions; the context is threat, food, energy and light
(threat near with p 0.4). In danger an evasive action gives +0.5 and anything else -0.5; otherwise ``forage`` gives
+0.25. Bench A runs on a counter clock with blocks of 200 decisions, bench B on the real clock with blocks of 150.
Arms: ``nosleep``, ``sleep200`` (sleep every 200 decisions), ``sleep512`` (hippocampus 512), ``nosleep3x`` and
``sleep3x`` (4 800 decisions). The score is the evasive share in danger over the last three blocks.

**nights** runs bench A with a sleep every 200 decisions for ``--nights`` nights and samples the cortex after every
sleep. Worlds:

- ``standard``: bench A as it is.
- ``drift``: each context also carries ``place:k``. The places in use move every ``--drift-every`` decisions (400):
  epoch ``e`` uses places ``e*P .. e*P+P-1`` (``--places``, P = 8), one drawn per decision. The reward ignores the
  place. Old places never return, so their patterns stop matching the waking context.
- ``reversal``: bench A until night ``--reverse-at`` (24); from then on, in danger ``forage`` gives +0.5 and an
  evasive action -0.5.

A NO_ACTION decision is executed as the last executed action (the host default), as in the #85 benches.

``--cortex KEY=VALUE`` (repeatable) runs a variant of the #112 forgetting for the Phase 6 sweep; see
``apply_cortex_settings``. A ``nights`` sample carries ``removals``: the ``close_night`` statistics summed so far.
The row also carries ``removed`` (what pruning and capacity removed, by action, valence, idle nights and waking use)
and ``night_runs`` (how many nights in a row passed between two waking uses of the cortex).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import weakref
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ACTIONS = ["evade_1", "evade_2", "forage", "idle_1", "idle_2", "idle_3", "idle_4"]
EVASIVE = frozenset({"evade_1", "evade_2"})
ARMS = {
    # name: (decisions, sleep_every, hippocampus capacity, replay budget)
    "nosleep": (1600, None, 128, 96),
    "sleep200": (1600, 200, 128, 96),
    "sleep512": (1600, 200, 512, 256),
    "nosleep3x": (4800, None, 128, 96),
    "sleep3x": (4800, 200, 128, 96),
}
TAIL_BLOCKS = 3
CORTEX_TOTALS: Counter = Counter()
# What close_night removed: "kind|action|valence class|idle nights class|used or never matched awake" -> count.
CORTEX_REMOVED: Counter = Counter()
# Nights in a row without a waking match in between -> how often; 12 means 12+. A run still open at the end is not counted.
CORTEX_NIGHT_RUNS: Counter = Counter()
SLEEP_SECONDS = 300.0
STEP_SECONDS = 1.5


def _import_core(root: Path):
    sys.path.insert(0, str(root / "src"))
    global AgentConfig, AgentFactory, NO_ACTION, GenomeVector
    from agent_factory import AgentConfig, AgentFactory  # noqa: E402
    from basal_ganglia import NO_ACTION  # noqa: E402
    from genome import GenomeVector  # noqa: E402


def _parse_seeds(text: str) -> list:
    seeds = []
    for part in text.split(","):
        if "-" in part:
            lo, hi = part.split("-")
            seeds.extend(range(int(lo), int(hi) + 1))
        elif part:
            seeds.append(int(part))
    return seeds


def base_context(rng: random.Random) -> list:
    threat = "threat:near" if rng.random() < 0.4 else "threat:none"
    food = "food:near" if rng.random() < 0.5 else "food:far"
    energy = "energy:mid" if rng.random() < 0.5 else "energy:high"
    return [threat, food, energy, "light:day"]


def context_stream(seed: int, n_steps: int, world: str = "standard", places: int = 4, drift_every: int = 400) -> list:
    rng = random.Random(seed * 10007 + 4242)
    place_rng = random.Random(seed * 10007 + 777)
    out = []
    for idx in range(n_steps):
        ctx = base_context(rng)
        if world == "drift":
            ctx.append(f"place:{(idx // drift_every) * places + place_rng.randrange(places)}")
        out.append(ctx)
    return out


def reward(ctx: list, executed: str, reversed_: bool = False) -> float:
    if "threat:near" in ctx:
        good = executed == "forage" if reversed_ else executed in EVASIVE
        return 0.5 if good else -0.5
    return 0.25 if executed == "forage" else 0.0


def spawn(seed: int, hip: int, replay: int):
    random.seed(seed)
    genome = GenomeVector.random(random.Random(seed))
    factory = AgentFactory(AgentConfig(actions=list(ACTIONS), hippocampus_capacity=hip))
    agent = factory.spawn(genome=genome, rng=random.Random(seed + 999))
    agent._rng = random.Random(seed + 12345)
    agent.sleep_manager._rng = random.Random(seed + 54321)
    agent.plasticity.expected_wake_interval_s = 300.0
    agent.sleep_manager.replay_budget_per_sleep = replay
    agent.sleep_manager.edpc_sac_energy_budget = replay
    if os.environ.get("BENCH_FAST", "1") == "1":
        agent.deliberative_planning_enabled = False
        agent.imagination_enabled = False
    return agent


def cortex_sample(agent) -> dict:
    """Cortex size and the values #112 bounds. Fields absent on a tree read as their pre-#112 meaning."""
    patterns = list(getattr(agent.cortex, "patterns", []) or [])
    pos = [float(getattr(p, "positive_mass", 0.0)) for p in patterns]
    neg = [float(getattr(p, "negative_mass", 0.0)) for p in patterns]
    totals = [a + b for a, b in zip(pos, neg)]
    return {
        "patterns": len(patterns),
        "negative": sum(1 for p in patterns if float(getattr(p, "valence", 1.0)) < 0.0),
        "never_activated": sum(1 for p in patterns if int(getattr(p, "activation_count", 0)) == 0),
        "max_strength": round(max((float(p.strength) for p in patterns), default=0.0), 4),
        "pos_sum": round(sum(pos), 3),
        "neg_sum": round(sum(neg), 3),
        "max_evidence": round(max(totals, default=0.0), 3),
        "hippocampus": len(getattr(agent.hippocampus, "experiences", []) or []),
    }


def threat_forage_valence(agent):
    """Mean valence of the patterns whose signature holds both ``threat:near`` and ``action:forage`` (reversal lag)."""
    vals = [
        float(getattr(p, "valence", 1.0))
        for p in getattr(agent.cortex, "patterns", []) or []
        if "threat:near" in p.signature and "action:forage" in p.signature
    ]
    return round(sum(vals) / len(vals), 4) if vals else None


class Driver:
    """Bench A/B host loop: decide, execute (NO_ACTION -> last executed action), commit the outcome next step."""

    def __init__(self, agent, fake_now):
        self.agent = agent
        self.fake_now = fake_now
        self.prev = None
        self.last_executed = "forage"
        self.step_seconds_total = 0.0

    def step(self, ctx: list, reversed_: bool = False):
        agent = self.agent
        if self.prev is not None:
            p_ctx, p_exec, p_rew, p_dec, p_ovr, p_src = self.prev
            agent.commit_executed_transition(
                p_exec, reward=p_rew, context_events=p_ctx, decided_action=p_dec,
                overridden=p_ovr, override_source=p_src, novelty=0.0, conflict=0.0, intensity=1.0,
            )
            self.prev = None
        if self.fake_now is not None:
            self.fake_now[0] += STEP_SECONDS
        t0 = time.perf_counter()
        decided = agent.step(context_events=ctx, dt=STEP_SECONDS, novelty=0.0, conflict=0.0, intensity=1.0,
                             decision_only=True)
        self.step_seconds_total += time.perf_counter() - t0
        if decided == NO_ACTION:
            executed, ovr, src = self.last_executed, True, "host:default"
        else:
            executed, ovr, src = decided, False, None
            self.last_executed = executed
        self.prev = (ctx, executed, reward(ctx, executed, reversed_), decided, ovr, src)
        return decided, executed

    def sleep(self):
        if self.fake_now is not None:
            self.fake_now[0] += SLEEP_SECONDS
            self.agent.advance_time(SLEEP_SECONDS)
        self.agent.sleep(cycles=3, sleep_duration_seconds=SLEEP_SECONDS if self.fake_now is not None else 0.0)


def run_contingency(seed: int, bench: str, arm: str) -> dict:
    n, sleep_every, hip, replay = ARMS[arm]
    block = 200 if bench == "A" else 150
    if bench == "B":
        n = 1500 if n == 1600 else n
    stream = context_stream(seed, n)
    clock = [1_000_000.0]
    ctx_manager = patch("time.time", side_effect=lambda: clock[0]) if bench == "A" else _null()
    with ctx_manager:
        agent = spawn(seed, hip, replay)
        driver = Driver(agent, clock if bench == "A" else None)
        per_block = [[0, 0, 0] for _ in range(len(stream) // block)]  # danger, evasive, no_action
        for idx, ctx in enumerate(stream):
            decided, executed = driver.step(ctx)
            if "threat:near" in ctx:
                b = per_block[idx // block]
                b[0] += 1
                b[1] += executed in EVASIVE
                b[2] += decided == NO_ACTION
            if sleep_every and (idx + 1) % sleep_every == 0:
                driver.sleep()
    tail = per_block[-TAIL_BLOCKS:]
    danger = max(1, sum(b[0] for b in tail))
    out = {"seed": seed, "bench": bench, "arm": arm,
           "evade": round(sum(b[1] for b in tail) / danger, 4),
           "na": round(sum(b[2] for b in tail) / danger, 4),
           "blocks": [round(b[1] / max(1, b[0]), 4) for b in per_block]}
    out.update(cortex_sample(agent))
    return out


def run_nights(seed: int, world: str, nights: int, places: int, drift_every: int, reverse_at: int,
               sample_every: int) -> dict:
    per_night = 200
    stream = context_stream(seed, nights * per_night, world, places, drift_every)
    clock = [1_000_000.0]
    samples = []
    CORTEX_TOTALS.clear()
    CORTEX_REMOVED.clear()
    CORTEX_NIGHT_RUNS.clear()
    with patch("time.time", side_effect=lambda: clock[0]):
        agent = spawn(seed, 128, 96)
        driver = Driver(agent, clock)
        for night in range(1, nights + 1):
            reversed_ = world == "reversal" and night > reverse_at
            danger = evasive = forage = no_action = 0
            driver.step_seconds_total = 0.0
            for ctx in stream[(night - 1) * per_night: night * per_night]:
                decided, executed = driver.step(ctx, reversed_)
                no_action += decided == NO_ACTION
                if "threat:near" in ctx:
                    danger += 1
                    evasive += executed in EVASIVE
                    forage += executed == "forage"
            wake_ms = 1000.0 * driver.step_seconds_total / per_night
            t0 = time.perf_counter()
            driver.sleep()
            sleep_s = time.perf_counter() - t0
            if night % sample_every == 0 or night == nights or (world == "reversal" and night >= reverse_at - 1
                                                               and night <= reverse_at + 6):
                row = {"night": night, "evade": round(evasive / max(1, danger), 4),
                       "forage_in_danger": round(forage / max(1, danger), 4),
                       "no_action": round(no_action / per_night, 4), "wake_ms": round(wake_ms, 3),
                       "sleep_s": round(sleep_s, 3)}
                row.update(cortex_sample(agent))
                row["removals"] = dict(CORTEX_TOTALS)
                if world == "reversal":
                    row["threat_forage_valence"] = threat_forage_valence(agent)
                samples.append(row)
    return {"seed": seed, "world": world, "nights": nights, "samples": samples,
            "removed": dict(CORTEX_REMOVED), "night_runs": {str(k): v for k, v in CORTEX_NIGHT_RUNS.items()}}


def apply_cortex_settings(settings: list) -> None:
    """Set a Phase 6 variant on the ``CortexMemory`` class before any agent exists; nothing in ``src/`` changes.

    ``KEY=VALUE`` sets a class attribute (``none`` for None), for example ``idle_decay_per_night=0``. Three keys
    change the rule itself, in the bench only:

    - ``capacity=off``: no eviction (a host capacity of 0 would read as 1);
    - ``never_activated_decay=R``: an idle pattern never activated while awake loses R per night instead of
      ``idle_decay_per_night``;
    - ``salience=evidence``: the decay factor uses ``min(1, (pos + neg) / evidence_cap)`` instead of ``|valence|``.

    The statistics of every ``close_night`` are summed into ``CORTEX_TOTALS``, so a colony counts the animals that
    died as well. ``CORTEX_REMOVED`` records every pattern removed by pruning or by capacity, and
    ``CORTEX_NIGHT_RUNS`` the number of nights that passed in a row with no waking match in between.
    """
    import sleep  # noqa: E402

    cls = sleep.CortexMemory
    rule = {}
    for item in settings:
        key, _, raw = item.partition("=")
        if key in ("capacity", "never_activated_decay", "salience"):
            rule[key] = raw
        elif hasattr(cls, key):
            setattr(cls, key, None if raw.lower() == "none" else float(raw))
        else:
            raise SystemExit(f"unknown CortexMemory setting: {key}")
    if not hasattr(cls, "close_night"):
        return
    original_close = cls.close_night
    nights_in_a_row = weakref.WeakKeyDictionary()

    def close_night(self, *args, **kwargs):
        run = nights_in_a_row.get(self, 0)
        if run and getattr(self, "_awake_reactivated", None):
            CORTEX_NIGHT_RUNS[min(run, 12)] += 1
            run = 0
        nights_in_a_row[self] = run + 1
        stats = original_close(self, *args, **kwargs)
        CORTEX_TOTALS.update(stats)
        return stats

    cls.close_night = close_night
    if rule.get("capacity") == "off":
        cls._evict_over_capacity = lambda self, night: 0
    if "never_activated_decay" in rule or rule.get("salience") == "evidence":
        never_rate = float(rule["never_activated_decay"]) if "never_activated_decay" in rule else None
        by_evidence = rule.get("salience") == "evidence"

        def decay_idle(self, night):
            rate = float(getattr(self, "idle_decay_per_night", 0.0) or 0.0)
            grace = int(getattr(self, "idle_grace_nights", 0) or 0)
            cap = getattr(self, "evidence_cap", None)
            decayed = 0
            for p in self.patterns:
                if self._idle_nights(p, night) <= grace:
                    continue
                r = never_rate if never_rate is not None and int(getattr(p, "activation_count", 0)) == 0 else rate
                if r <= 0.0:
                    continue
                if by_evidence and cap:
                    salience = min(1.0, (float(p.positive_mass) + float(p.negative_mass)) / float(cap))
                else:
                    salience = abs(p.valence)
                p.strength *= max(0.0, 1.0 - r * (1.0 - 0.5 * salience))
                decayed += 1
            return decayed

        cls._decay_idle = decay_idle
    cls._prune = _tracked_removal("pruned", cls._prune)
    cls._evict_over_capacity = _tracked_removal("evicted", cls._evict_over_capacity)


def _tracked_removal(kind: str, original):
    """Wrap a removal step of ``CortexMemory`` so that every removed pattern is counted in ``CORTEX_REMOVED``."""

    def step(self, *args):
        before = list(self.patterns)
        count = original(self, *args)
        if count:
            kept = {id(p) for p in self.patterns}
            night = int(getattr(self, "night", 0) or 0)
            for p in before:
                if id(p) not in kept:
                    CORTEX_REMOVED[_removed_key(kind, p, self._idle_nights(p, night))] += 1
        return count

    return step


def _removed_key(kind: str, pattern, idle: int) -> str:
    action = next((str(t)[7:] for t in pattern.signature if str(t).startswith("action:")), "-")
    valence = float(pattern.valence)
    sign = "neg" if valence <= -1.0 / 3.0 else "pos" if valence >= 1.0 / 3.0 else "mixed"
    idle_class = "0" if idle <= 0 else "1-3" if idle <= 3 else "4-7" if idle <= 7 else "8+"
    used = "used" if int(getattr(pattern, "activation_count", 0)) > 0 else "never"
    return "|".join((kind, action, sign, idle_class, used))


class _null:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="tree to measure")
    parser.add_argument("--cortex", action="append", default=[], metavar="KEY=VALUE", help="Phase 6 variant")
    sub = parser.add_subparsers(dest="command", required=True)
    cont = sub.add_parser("contingency")
    cont.add_argument("--bench", choices=["A", "B"], default="A")
    cont.add_argument("--arm", choices=sorted(ARMS), default="sleep200")
    cont.add_argument("--seeds", default="0-29")
    nights = sub.add_parser("nights")
    nights.add_argument("--world", choices=["standard", "drift", "reversal"], default="drift")
    nights.add_argument("--nights", type=int, default=80)
    nights.add_argument("--seeds", default="0-5")
    nights.add_argument("--places", type=int, default=8)
    nights.add_argument("--drift-every", type=int, default=400)
    nights.add_argument("--reverse-at", type=int, default=24)
    nights.add_argument("--sample-every", type=int, default=8)
    args = parser.parse_args(argv)
    _import_core(Path(args.root).resolve())
    apply_cortex_settings(args.cortex)
    for seed in _parse_seeds(args.seeds):
        if args.command == "contingency":
            row = run_contingency(seed, args.bench, args.arm)
        else:
            row = run_nights(seed, args.world, args.nights, args.places, args.drift_every, args.reverse_at,
                             args.sample_every)
        print(json.dumps(row), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
