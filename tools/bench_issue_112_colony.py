#!/usr/bin/env python3
"""Issue #112 colony bench: cortical memory and population of the colony over a long run, one seed per call.

    python tools/bench_issue_112_colony.py --seed 1 [--animals 12] [--minutes 180] [--sample-every 10] [--root PATH]

The run is ``tools/bench_issue_28_colony.py`` with ``--sim-clock`` (a scare every 60 s, the same seeding), plus:

- **Founders with a genome** drawn from the run seed (``GenomeVector.random``). Without a genome an animal never
  recovers energy (issue #109), so deaths would come from the bench, not from the model. ``--no-genome`` restores
  the #28 founders.
- **One seed, one run.** Newborns are created without a seed and ``SleepManager`` uses an unseeded generator
  (issue #14), so the #28 bench is not repeatable after the first birth. Here every ``random.Random()`` created
  without a seed takes the next value of a counter, ``uuid.uuid4`` is drawn from a seeded generator, and the process
  runs with ``PYTHONHASHSEED=0``. Nothing in ``src/`` or ``Demo/`` changes. ``--no-determinism`` turns this off.
  This patch is temporary: remove it once issue #14 seeds the newborns and ``SleepManager`` in the model.
- **Samples** every ``--sample-every`` simulated minutes: population, deaths and births so far, mean stress now,
  and per animal the cortical patterns (mean and maximum), the negative ones, the share never activated while
  awake, the evidence masses, the maximum strength and the hippocampal episodes. A tree that counts cortical
  removals (``CortexMemory.removal_counts``) has them summed over the living animals.
- **Variants** for the Phase 6 sweep: ``--cortex KEY=VALUE`` as in ``tools/bench_issue_112.py`` and
  ``--colony-capacity N`` (the colony's cortex capacity, 128 by default). ``cortex_totals`` sums the
  ``close_night`` statistics of every animal, the dead included; ``cortex_removed`` and ``cortex_night_runs``
  say what was removed and how many cortical nights pass in a row between two waking matches of a cortex.

- **Speed.** ``ColonySwarmBridge._overflow_offset`` builds ``random.Random(str)`` for every animal above the eighth
  in a zone, twice per tick; the offset is a pure function of (animal, zone, index), so the bench keeps the values
  in a dictionary. The trajectory digest is the same with and without it; ``--no-offset-cache`` turns it off. This
  is temporary as well: remove it once issue #116 is closed.

**Collapse** is a sample with 3 animals or fewer. One JSON line per call: the #28 row, ``samples``, ``collapse``,
``min_population`` and the causes of death from the death journal.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path

from bench_issue_112 import CORTEX_NIGHT_RUNS, CORTEX_REMOVED, CORTEX_TOTALS, apply_cortex_settings


def _parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="tree to measure")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--animals", type=int, default=12)
    parser.add_argument("--minutes", type=float, default=180.0)
    parser.add_argument("--sample-every", type=float, default=10.0, help="simulated minutes")
    parser.add_argument("--no-genome", action="store_true")
    parser.add_argument("--no-determinism", action="store_true")
    parser.add_argument("--no-offset-cache", action="store_true")
    parser.add_argument("--cortex", action="append", default=[], metavar="KEY=VALUE", help="Phase 6 variant")
    parser.add_argument("--colony-capacity", type=int, default=None)
    return parser.parse_args(argv)


def _make_deterministic(seed: int) -> None:
    counter = itertools.count(seed * 1_000_003 + 1)
    original_init = random.Random.__init__

    def seeded_init(self, x=None):
        original_init(self, next(counter) if x is None else x)

    random.Random.__init__ = seeded_init
    id_rng = random.Random(seed * 7919 + 13)
    uuid.uuid4 = lambda: uuid.UUID(int=id_rng.getrandbits(128), version=4)


def _cache_overflow_offsets() -> None:
    bridge = getattr(sys.modules.get("colony_swarm_bridge"), "ColonySwarmBridge", None)
    original = getattr(bridge, "_overflow_offset", None)
    if original is None:
        return
    cache = {}

    def cached(self, agent_id, zone, index):
        key = (agent_id, zone, index)
        if key not in cache:
            cache[key] = original(self, agent_id=agent_id, zone=zone, index=index)
        return cache[key]

    bridge._overflow_offset = cached


def cortex_row(animals: list) -> dict:
    n = max(1, len(animals))
    sizes, negative, never, pos, neg, strength, hip = [], 0, 0, 0.0, 0.0, 0.0, 0
    removals = Counter()
    for animal in animals:
        cortex = getattr(animal, "cortex", None)
        patterns = list(getattr(cortex, "patterns", []) or [])
        sizes.append(len(patterns))
        negative += sum(1 for p in patterns if float(getattr(p, "valence", 1.0)) < 0.0)
        never += sum(1 for p in patterns if int(getattr(p, "activation_count", 0)) == 0)
        pos += sum(float(getattr(p, "positive_mass", 0.0)) for p in patterns)
        neg += sum(float(getattr(p, "negative_mass", 0.0)) for p in patterns)
        strength = max([strength] + [float(p.strength) for p in patterns])
        hip += len(getattr(getattr(animal, "hippocampus", None), "experiences", []) or [])
        removals.update(dict(getattr(cortex, "removal_counts", {}) or {}))
    total = sum(sizes)
    return {
        "patterns_mean": round(total / n, 2),
        "patterns_max": max(sizes, default=0),
        "negative_mean": round(negative / n, 2),
        "never_activated_share": round(never / total, 4) if total else None,
        "pos_mean": round(pos / n, 2),
        "neg_mean": round(neg / n, 2),
        "max_strength": round(strength, 4),
        "hippocampus_mean": round(hip / n, 1),
        "removals": dict(removals),
    }


def main(argv=None) -> int:
    args = _parse(argv)
    if not args.no_determinism and os.environ.get("PYTHONHASHSEED") != "0":
        env = dict(os.environ, PYTHONHASHSEED="0")
        return subprocess.call([sys.executable, *sys.argv], env=env)
    if not args.no_determinism:
        _make_deterministic(args.seed)

    root = Path(args.root).resolve()
    sys.path.insert(0, str(root / "tools"))
    import bench_issue_28_colony as bench  # noqa: E402
    from genome import GenomeVector  # noqa: E402

    if not args.no_offset_cache:
        _cache_overflow_offsets()
    samples = []
    step = args.sample_every * 60.0
    runners = []

    class SampledRunner(bench.SimulationRunner):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._next_sample = step
            runners.append(self)

        def tick(self, dt):
            result = super().tick(dt)
            if self.sim_time + 1e-9 >= self._next_sample:
                self._next_sample += step
                row = {"minute": round(self.sim_time / 60.0, 2), "population": len(self.agents),
                       "deaths": self.total_deaths, "births": self.total_births,
                       "stress_mean": round(sum(float(a.stress) for a in self.agents) / max(1, len(self.agents)), 4)}
                row.update(cortex_row(self.agents))
                samples.append(row)
            return result

    founder_class = bench.ChinchillaAgent
    apply_cortex_settings(args.cortex)
    if args.colony_capacity is not None:  # newborns are built by the colony itself, so patch the class
        original_init = founder_class.__init__

        def init_with_capacity(self, *a, **kw):
            kw["cortex_capacity"] = args.colony_capacity
            original_init(self, *a, **kw)

        founder_class.__init__ = init_with_capacity

    def founder(*a, **kw):
        if not args.no_genome and "genome" not in kw:
            kw["genome"] = GenomeVector.random(random.Random(int(kw.get("rng_seed", 0)) + 500_000))
        return founder_class(*a, **kw)

    bench.SimulationRunner = SampledRunner
    bench.ChinchillaAgent = founder
    with tempfile.TemporaryDirectory() as folder:
        row = bench.run(args.seed, args.animals, args.minutes, folder, sim_clock=True)
        journal = Path(folder) / f"deaths-{args.seed}.jsonl"
        causes = Counter()
        if journal.exists():
            for line in journal.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    causes[json.loads(line).get("cause_of_death", "unknown")] += 1
    populations = [s["population"] for s in samples] or [args.animals]
    row.update({
        "animals": args.animals, "minutes": args.minutes, "genome": not args.no_genome,
        "deterministic": not args.no_determinism, "offset_cache": not args.no_offset_cache,
        "min_population": min(populations),
        "collapse": min(populations) <= 3, "death_causes": dict(causes), "samples": samples,
        "end": cortex_row(runners[-1].agents) if runners else None,
        "cortex_settings": args.cortex, "colony_capacity": args.colony_capacity, "cortex_totals": dict(CORTEX_TOTALS),
        "cortex_removed": dict(CORTEX_REMOVED),
        "cortex_night_runs": {str(k): v for k, v in CORTEX_NIGHT_RUNS.items()},
    })
    print(json.dumps(row), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
