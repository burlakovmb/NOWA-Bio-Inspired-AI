"""Paired timing of two hippocampus versions (issue #17).

    python tools/bench_hippocampus.py --reference OLD_hippocampus.py --out result.json

The reference (for example ``src/hippocampus.py`` from 0e486e1) and the
candidate (default: the current ``src/hippocampus.py``) are loaded into one
process. Each side gets its own copy of ``experience.py`` and its own scripted
clock, so the two never share objects. Both sides receive the same
operations. Every step times one activation and one store at capacity on each
side, and the side that goes first alternates. Machine drift (turbo,
throttling, other load) then lands on both sides alike.

Filling the store is not timed. The clock advances 1e-4 s per ``time.time()``
call and 0.25 s per step, so decay runs on every call, as with a wall clock.
The JSON records the clock calls each side made in the timed region; equal
counts mean equal decay work. Numbers depend on the machine. Nothing here is
a test.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import statistics
import sys
import time as _time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"

WORKLOADS = {
    "overlap": "3 tokens from a 14-token vocabulary; about half the store matches",
    "low_overlap": "6 tokens from a 1620-token vocabulary; about 1% matches",
    "all_match": "every path and query share one token; activation returns all n",
    "zero_overlap": "queries share no feature; fallback returns nothing; recall_signature also timed",
    "zero_exact_drive": "zero overlap and every episode stored with drive (1, 0, 1); the bound skips nothing",
    "repeat_query": "the identical query every step (recurrent context, per-trace feature cache hits)",
    "decayed_protected": "every episode reinforced and decayed below the prune threshold",
}


class ScriptedClock:
    def __init__(self) -> None:
        self.now = 1_700_000_000.0
        self.calls = 0

    def time(self) -> float:
        self.calls += 1
        self.now += 1e-4
        return self.now


_COUNTER = [0]


def _module(name: str, source: bytes, filename: str) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__file__ = filename
    sys.modules[name] = module  # dataclasses resolves annotations through sys.modules
    exec(compile(source, filename, "exec"), module.__dict__)
    return module


class Side:
    """One hippocampus version with a private experience module and clock."""

    def __init__(self, label: str, path: Path):
        _COUNTER[0] += 1
        tag = f"_bench_{label}_{_COUNTER[0]}"
        source = path.read_bytes()
        self.label = label
        self.path = str(path)
        self.sha256 = hashlib.sha256(source.replace(b"\r\n", b"\n")).hexdigest()
        self.clock = ScriptedClock()
        self.exp = _module(tag + "_experience", (SRC / "experience.py").read_bytes(), str(SRC / "experience.py"))
        previous = sys.modules.get("experience")
        sys.modules["experience"] = self.exp
        try:
            self.hip_module = _module(tag + "_hippocampus", source, str(path))
        finally:
            if previous is None:
                sys.modules.pop("experience", None)
            else:
                sys.modules["experience"] = previous
        self.exp.time = self.clock
        self.hip_module.time = self.clock
        self.hip = None

    def path_of(self, tokens, action):
        path = self.exp.Path()
        for token in tokens:
            path = path.add_event(self.exp.Event(token, self.exp.EventType.CONTEXT))
        return path.add_event(self.exp.Event(action, self.exp.EventType.ACTION))

    def store(self, item):
        tokens, action, consequence, intensity, reward, enc = item
        event = self.exp.Event(consequence, self.exp.EventType.CONSEQUENCE)
        return self.hip.store(self.path_of(tokens, action), consequence=event, intensity=intensity,
                              reward=reward, encoding_strength=enc)


class Plan:
    """The operations both sides receive, generated once per workload."""

    def __init__(self, workload: str, seed: str):
        self.workload = workload
        self.rng = random.Random(seed)
        self.locs = [f"loc:{i}" for i in range(6)]
        self.needs = [f"need:{i}" for i in range(8)]
        self.vocab = [f"item:{i}" for i in range(1500)] + [f"sup:{i}" for i in range(120)]
        self.unseen = 0

    def tokens(self):
        rng = self.rng
        if self.workload in ("overlap", "repeat_query", "decayed_protected"):
            return [rng.choice(self.locs), rng.choice(self.needs), rng.choice(self.needs)]
        if self.workload == "all_match":
            return ["shared", rng.choice(self.locs), rng.choice(self.needs)]
        return rng.sample(self.vocab, 6)

    def query(self):
        if self.workload == "repeat_query":
            return ["loc:1", "need:2", "need:5"]
        if self.workload in ("zero_overlap", "zero_exact_drive"):
            self.unseen += 1
            return [f"unseen:{self.unseen}", f"unseen:{self.unseen}:b"]
        if self.workload == "all_match":
            return ["shared", self.rng.choice(self.locs)]
        return self.tokens()

    def item(self):
        rng = self.rng
        tokens = self.tokens()
        action = rng.choice(("action:go", "action:stop", "action:eat", "action:rest"))
        consequence = rng.choice(("good", "bad", "neutral"))
        if self.workload == "zero_exact_drive":
            return tokens, action, consequence, 1.0, 0.0, None
        return tokens, action, consequence, 1.0, rng.choice((-0.5, 0.0, 0.0, 0.3, 1.0)), 1.0 + 0.15 * rng.random()


def _stats(samples):
    ordered = sorted(samples)
    return {
        "median_ms": 1e3 * statistics.median(ordered),
        "p90_ms": 1e3 * ordered[min(len(ordered) - 1, int(0.9 * len(ordered)))],
        "min_ms": 1e3 * ordered[0],
        "samples": len(ordered),
    }


def _timed(fn, *args):
    start = _time.perf_counter()
    result = fn(*args)
    return _time.perf_counter() - start, result


def run_pair(sides, workload: str, size: int, rounds: int, steps: int, seed: int) -> dict:
    plan = Plan(workload, f"{workload}:{size}:{seed}")
    for side in sides:
        side.hip = side.hip_module.NOWAHippocampus(max_experiences=size)
    fill_start = _time.perf_counter()
    count = 0
    while count < size:
        query = plan.query() if count % 10 == 0 else None
        item = plan.item()
        for side in sides:
            if query is not None:
                side.hip.activate(list(query))
            side.store(item)
            side.clock.now += 0.25
        count += 1
    if workload == "decayed_protected":
        for side in sides:
            for exp in side.hip.experiences:
                exp.reinforcement_count = 2
            side.clock.now += 40_000.0  # below activation_threshold; pruning is blocked
            side.hip.activate(["loc:0"])
    fill_s = _time.perf_counter() - fill_start
    times = {side.label: {"activate": [], "store_at_capacity": [], "recall_signature": []} for side in sides}
    matched = {side.label: [] for side in sides}
    calls = {side.label: side.clock.calls for side in sides}
    step = 0
    for _ in range(rounds):
        for _ in range(steps):
            query = plan.query()
            item = plan.item()
            order = sides if step % 2 == 0 else sides[::-1]
            for side in order:
                spent, result = _timed(side.hip.activate, list(query))
                times[side.label]["activate"].append(spent)
                matched[side.label].append(len(result))
                if workload in ("zero_overlap", "zero_exact_drive"):
                    spent, _ = _timed(side.hip.recall_signature, {"features": set(query)})
                    times[side.label]["recall_signature"].append(spent)
                spent, _ = _timed(side.store, item)
                times[side.label]["store_at_capacity"].append(spent)
                side.clock.now += 0.25
            step += 1
    reference, candidate = (side.label for side in sides)
    row = {
        "workload": workload,
        "n": size,
        "fill_s": fill_s,
        "resident": {side.label: len(side.hip.experiences) for side in sides},
        "timed_clock_calls": {side.label: side.clock.calls - calls[side.label] for side in sides},
        "matched_median": statistics.median(matched[candidate]),
        "matched_max": max(matched[candidate]),
        "same_output_sizes": matched[reference] == matched[candidate],
        "ops": {},
    }
    for op in ("activate", "store_at_capacity", "recall_signature"):
        ref_samples = times[reference][op]
        cand_samples = times[candidate][op]
        if not ref_samples:
            continue
        ratios = [r / c for r, c in zip(ref_samples, cand_samples) if c > 0]
        row["ops"][op] = {
            reference: _stats(ref_samples),
            candidate: _stats(cand_samples),
            "speedup_of_medians": statistics.median(ref_samples) / statistics.median(cand_samples),
            "median_paired_ratio": statistics.median(ratios),
        }
    return row


def environment() -> dict:
    return {
        "python": sys.version,
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference", type=Path, required=True, help="hippocampus.py to compare against")
    parser.add_argument("--candidate", type=Path, default=SRC / "hippocampus.py")
    parser.add_argument("--sizes", default="100,1000,5000")
    parser.add_argument("--workloads", default=",".join(WORKLOADS))
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    sides = (Side("reference", args.reference.resolve()), Side("candidate", args.candidate.resolve()))
    rows = []
    print(f"{'workload':18s} {'n':>5s} {'matched':>7s} {'op':18s} {'ref ms':>9s} {'cand ms':>9s} {'speedup':>8s} clock")
    for workload in args.workloads.split(","):
        for size in (int(item) for item in args.sizes.split(",")):
            row = run_pair(sides, workload, size, args.rounds, args.steps, args.seed)
            rows.append(row)
            same = len(set(row["timed_clock_calls"].values())) == 1 and row["same_output_sizes"]
            for op, data in row["ops"].items():
                print(f"{workload:18s} {size:5d} {row['matched_median']:7.0f} {op:18s} "
                      f"{data['reference']['median_ms']:9.3f} {data['candidate']['median_ms']:9.3f} "
                      f"{data['speedup_of_medians']:7.2f}x {'same' if same else 'DIFFERENT'}", flush=True)
    report = {
        "reference": {"path": sides[0].path, "sha256": sides[0].sha256},
        "candidate": {"path": sides[1].path, "sha256": sides[1].sha256},
        "environment": environment(),
        "workloads": {name: WORKLOADS[name] for name in args.workloads.split(",")},
        "rounds": args.rounds,
        "steps": args.steps,
        "seed": args.seed,
        "rows": rows,
    }
    if args.out:
        args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    mismatched = [row for row in rows if len(set(row["timed_clock_calls"].values())) != 1 or not row["same_output_sizes"]]
    return 1 if mismatched else 0


if __name__ == "__main__":
    raise SystemExit(main())
