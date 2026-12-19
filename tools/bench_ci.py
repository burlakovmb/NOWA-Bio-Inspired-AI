#!/usr/bin/env python3
"""Benches on GitHub-hosted runners: the helper of ``.github/workflows/benches.yml`` (issue #124).

    python tools/bench_ci.py plan            form fields (environment) -> job matrix, written to $GITHUB_OUTPUT
    python tools/bench_ci.py run             run the runs of one job side by side (job JSON in $BENCH_JOB)
    python tools/bench_ci.py collect DIR     join the rows of every job, print one table per bench

Suites and what one run calls (``<tree>`` is a checkout of a compared ref):

- ``contingency``: benches A and B of #85, ``tools/bench_issue_112.py --root <tree> contingency``; arms are the
  ``ARMS`` of that bench (``sleep200`` by default), seeds 0-29.
- ``mem``: the owner's bench as QA of #112 ran it, ``DRIFT=400 tools/bench_mem.py <tree> <arm> <seeds> 16000 x
  15400``; arms ``sleep`` (default) and ``nosleep``, seeds 0-5.
- ``colony``: ``tools/bench_issue_112_colony.py --root <tree> --seed N --minutes M``; arms ``genome`` (default) and
  ``no-genome``, seeds 1-8, 180 simulated minutes.
- ``short``: ``contingency`` and ``mem`` with their defaults. This is the set of the ``bench`` label on a PR.

The bench scripts come from the checkout the workflow runs on; ``--root`` (or the tree argument of ``bench_mem.py``)
points them at each compared tree. Every result row gets ``ci``: the interpreter and its exact version, the OS,
the processor, the compared ref and its commit, the suite, the arm and how many runs shared the runner.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_MATRIX_JOBS = 256  # GitHub's limit of jobs in one matrix
SUITES = {
    "contingency": {"benches": ("A", "B"), "arms": "sleep200", "seeds": "0-29"},
    "mem": {"arms": "sleep", "seeds": "0-5"},
    "colony": {"arms": "genome", "seeds": "1-8"},
}
SHORT = ("contingency", "mem")
CONTINGENCY_ARMS = ("nosleep", "sleep200", "sleep512", "nosleep3x", "sleep3x")
MEM_ARMS = ("sleep", "nosleep")
COLONY_ARMS = ("genome", "no-genome")
INTERPRETERS = {"cpython": "3.12.16", "pypy": "pypy3.12-v8.1.1"}
TREE = "{tree}"  # stands for the checkout of the compared ref in a run's arguments


def parse_seeds(text: str) -> list:
    seeds = []
    for part in str(text).replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            if int(hi) < int(lo):
                raise ValueError(f"empty seed range {part!r}")
            seeds.extend(range(int(lo), int(hi) + 1))
        else:
            seeds.append(int(part))
    if not seeds:
        raise ValueError(f"no seeds in {text!r}")
    return seeds


def split_list(items: list, parts: int) -> list:
    """Split ``items`` into at most ``parts`` consecutive chunks of near-equal size, none empty."""
    parts = max(1, min(int(parts), len(items)))
    size, extra = divmod(len(items), parts)
    out, start = [], 0
    for i in range(parts):
        end = start + size + (1 if i < extra else 0)
        out.append(items[start:end])
        start = end
    return out


def _arms(suite: str, text: str) -> list:
    arms = [a for a in str(text or SUITES[suite]["arms"]).replace(" ", "").split(",") if a]
    allowed = {"contingency": CONTINGENCY_ARMS, "mem": MEM_ARMS, "colony": COLONY_ARMS}[suite]
    bad = [a for a in arms if a not in allowed]
    if bad:
        raise ValueError(f"unknown {suite} arms {bad}; allowed: {', '.join(allowed)}")
    return arms


def _run_spec(suite: str, tree: str, arm: str, seeds: list, minutes: float, bench: str = "") -> dict:
    seed_text = ",".join(str(s) for s in seeds)
    if suite == "contingency":
        argv = ["tools/bench_issue_112.py", "--root", TREE, "contingency", "--bench", bench, "--arm", arm,
                "--seeds", seed_text]
        env = {}
    elif suite == "mem":
        argv = ["tools/bench_mem.py", TREE, arm, seed_text, "16000", "x", "15400"]
        env = {"DRIFT": "400"}
    else:
        argv = ["tools/bench_issue_112_colony.py", "--root", TREE, "--seed", seed_text, "--minutes", f"{minutes:g}"]
        if arm == "no-genome":
            argv.append("--no-genome")
        env = {}
    label = f"{suite}:{bench + ':' if bench else ''}{arm}:{tree}:{seeds[0]}" + (f"-{seeds[-1]}" if len(seeds) > 1 else "")
    return {"tag": label, "suite": suite, "bench": bench, "arm": arm, "tree": tree, "seeds": seeds,
            "argv": argv, "env": env}


def build_plan(fields: dict) -> dict:
    """Turn the form fields into jobs. ``fields`` holds strings as the workflow passes them."""
    suite = (fields.get("suite") or "short").strip()
    suites = SHORT if suite == "short" else (suite,)
    for name in suites:
        if name not in SUITES:
            raise ValueError(f"unknown suite {name!r}; allowed: short, {', '.join(SUITES)}")
    refs = {"a": (fields.get("ref_a") or "").strip(), "b": (fields.get("ref_b") or "").strip()}
    trees = ["a"] + (["b"] if refs["b"] else [])
    if not refs["a"]:
        raise ValueError("ref_a is empty")
    per_job = int(fields.get("runs_per_job") or 2)
    if not 1 <= per_job <= 4:
        raise ValueError("runs_per_job must be 1 to 4 (a runner has 4 vCPU)")
    max_jobs = int(fields.get("max_jobs") or 20)
    if not 1 <= max_jobs <= 20:
        raise ValueError("max_jobs must be 1 to 20 (jobs at once on the free plan)")
    interpreter = (fields.get("interpreter") or "cpython").strip()
    if interpreter not in INTERPRETERS:
        raise ValueError(f"unknown interpreter {interpreter!r}; allowed: {', '.join(INTERPRETERS)}")
    minutes = float(fields.get("minutes") or 180)
    if minutes <= 0:
        raise ValueError("minutes must be positive")
    seeds_field = (fields.get("seeds") or "").strip()
    arms_field = (fields.get("arms") or "").strip()
    if len(suites) > 1 and (seeds_field or arms_field):
        raise ValueError("seeds and arms apply to one suite; leave them empty for 'short'")

    jobs = []
    for name in suites:
        seeds = parse_seeds(seeds_field or SUITES[name]["seeds"])
        for arm in _arms(name, arms_field):
            for bench in SUITES[name].get("benches", ("",)):
                for tree in trees:
                    if name == "colony":
                        runs = [_run_spec(name, tree, arm, [s], minutes) for s in seeds]
                        groups = [runs[i:i + per_job] for i in range(0, len(runs), per_job)]
                    else:
                        groups = [[_run_spec(name, tree, arm, chunk, minutes, bench)
                                   for chunk in split_list(seeds, per_job)]]
                    for group in groups:
                        jobs.append({"runs": group})
    if len(jobs) > MAX_MATRIX_JOBS:
        raise ValueError(f"{len(jobs)} jobs; one run holds at most {MAX_MATRIX_JOBS}. Split the seeds over two runs.")
    for i, job in enumerate(jobs):
        first = job["runs"][0]
        job["name"] = f"{i:03d} {first['suite']} {first['bench'] + ' ' if first['bench'] else ''}{first['arm']} " \
                      f"{first['tree']} seeds {first['seeds'][0]}-{job['runs'][-1]['seeds'][-1]}"
        job["id"] = f"{i:03d}"
    return {"jobs": jobs, "refs": refs, "python": INTERPRETERS[interpreter], "max_jobs": max_jobs}


def cmd_plan() -> int:
    keys = ("suite", "ref_a", "ref_b", "seeds", "arms", "minutes", "runs_per_job", "max_jobs", "interpreter")
    fields = {k: os.environ.get("BENCH_" + k.upper(), "") for k in keys}
    try:
        plan = build_plan(fields)
    except ValueError as exc:
        print(f"::error::{exc}")
        return 1
    lines = [
        "matrix=" + json.dumps({"include": [{"job": job} for job in plan["jobs"]]}, separators=(",", ":")),
        "ref_a=" + plan["refs"]["a"],
        "ref_b=" + plan["refs"]["b"],
        "python=" + plan["python"],
        "max_jobs=" + str(plan["max_jobs"]),
    ]
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    runs = sum(len(j["runs"]) for j in plan["jobs"])
    print(f"{len(plan['jobs'])} jobs, {runs} runs, interpreter {plan['python']}, refs {plan['refs']}")
    for job in plan["jobs"]:
        print(" ", job["name"])
    return 0


def _runner_info() -> dict:
    cpu = ""
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as fh:
            cpu = next(ln.split(":", 1)[1].strip() for ln in fh if ln.startswith("model name"))
    except (OSError, StopIteration):
        cpu = platform.processor()
    pypy = ".".join(map(str, sys.pypy_version_info[:3])) if hasattr(sys, "pypy_version_info") else None
    return {"python": f"{platform.python_implementation()} {platform.python_version()}", "pypy": pypy,
            "os": f"{platform.system()} {platform.release()}", "cpu": cpu, "nproc": os.cpu_count()}


def _tree_commit(tree: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def cmd_run() -> int:
    job = json.loads(os.environ["BENCH_JOB"])
    refs = {"a": os.environ.get("BENCH_REF_A", ""), "b": os.environ.get("BENCH_REF_B", "")}
    info = _runner_info()
    info["side_by_side"] = len(job["runs"])
    print("runner", json.dumps(info), flush=True)
    commits = {t: _tree_commit(ROOT / "trees" / t) for t in {r["tree"] for r in job["runs"]}}
    base_env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", BENCH_FAST="1", PYTHONHASHSEED="0")
    started = time.time()
    live = {}
    for n, run in enumerate(job["runs"]):
        argv = [str(ROOT / "trees" / run["tree"]) if a == TREE else a for a in run["argv"]]
        out = open(f"out{n}.txt", "w+", encoding="utf-8")
        err = open(f"err{n}.txt", "w+", encoding="utf-8")
        proc = subprocess.Popen([sys.executable, *argv], stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                env=dict(base_env, **run["env"]), cwd=str(ROOT))
        live[n] = (run, proc, out, err)
        print("started", run["tag"], flush=True)
    failed = 0
    beat = time.time()
    with open("rows.jsonl", "a", encoding="utf-8") as rows:
        while live:
            time.sleep(2)
            if time.time() - beat >= 600:
                beat = time.time()
                print(f"running {len(live)} for {int(beat - started)} s", flush=True)
            for n in list(live):
                run, proc, out, err = live[n]
                if proc.poll() is None:
                    continue
                del live[n]
                wall = round(time.time() - started, 1)
                out.seek(0)
                err.seek(0)
                lines = [ln for ln in out.read().splitlines() if ln.startswith("{")]
                ci = dict(info, suite=run["suite"], bench=run["bench"], arm=run["arm"], tree=run["tree"],
                          ref=refs.get(run["tree"], ""), commit=commits.get(run["tree"], ""), tag=run["tag"],
                          wall_s=wall)
                got = set()
                for ln in lines:
                    row = json.loads(ln)
                    got.add(row.get("seed"))
                    row["ci"] = ci
                    rows.write(json.dumps(row) + "\n")
                missing = [s for s in run["seeds"] if s not in got]
                if proc.returncode != 0 or missing:
                    failed += 1
                    rows.write(json.dumps({"error": err.read()[-1500:], "rc": proc.returncode,
                                           "missing_seeds": missing, "ci": ci}) + "\n")
                rows.flush()
                print("done", run["tag"], f"rc={proc.returncode}", f"rows={len(lines)}", f"wall={wall}s", flush=True)
    return 1 if failed else 0


def _mean(values: list):
    values = [float(v) for v in values if v is not None]
    return round(sum(values) / len(values), 4) if values else None


def summarize(rows: list) -> str:
    """One markdown table per suite: a line per (bench, arm, tree) with its interpreter and OS."""
    groups = {}
    for row in rows:
        ci = row.get("ci") or {}
        key = (ci.get("suite", "?"), ci.get("bench", ""), ci.get("arm", ""), ci.get("tree", ""))
        groups.setdefault(key, []).append(row)
    out = []
    headers = {
        "contingency": ("evade mean", "evade min", "no-action mean"),
        "mem": ("evade mean", "cortex patterns at the end, mean", "max strength at the end, max"),
        "colony": ("collapses", "min population, mean", "deaths, mean", "births, mean"),
    }
    for suite in ("contingency", "mem", "colony"):
        keys = sorted(k for k in groups if k[0] == suite)
        if not keys:
            continue
        out.append(f"### {suite}\n")
        out.append("| bench | arm | tree | ref | commit | runs | errors | " + " | ".join(headers[suite])
                   + " | interpreter | OS |")
        out.append("|" + "---|" * (9 + len(headers[suite])))
        for key in keys:
            good = [r for r in groups[key] if "error" not in r]
            errors = len(groups[key]) - len(good)
            ci = (groups[key][0].get("ci") or {})
            if suite == "contingency":
                evade = [r.get("evade") for r in good]
                stats = (_mean(evade), min(evade) if evade else None, _mean([r.get("na") for r in good]))
            elif suite == "mem":
                ends = [(r.get("traj") or [{}])[-1] for r in good]
                stats = (_mean([r.get("evade") for r in good]), _mean([e.get("pat") for e in ends]),
                         max((e.get("str_max", 0) for e in ends), default=None))
            else:
                stats = (sum(1 for r in good if r.get("collapse")), _mean([r.get("min_population") for r in good]),
                         _mean([r.get("deaths") for r in good]), _mean([r.get("births") for r in good]))
            interp = sorted({(r.get("ci") or {}).get("python", "") for r in groups[key]})
            osys = sorted({(r.get("ci") or {}).get("os", "").split(" ")[0] for r in groups[key]})
            out.append(f"| {key[1] or '-'} | {key[2]} | {key[3]} | {ci.get('ref', '')} | {ci.get('commit', '')[:8]} | "
                       f"{len(good)} | {errors} | " + " | ".join("" if s is None else str(s) for s in stats)
                       + f" | {', '.join(interp)} | {', '.join(osys)} |")
        out.append("")
    return "\n".join(out) if out else "No rows.\n"


def cmd_collect(folder: str) -> int:
    rows = []
    for path in sorted(Path(folder).rglob("rows.jsonl")):
        rows.extend(json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip())
    Path("all-rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    table = summarize(rows)
    print(table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(table + "\n")
    return 1 if any("error" in r for r in rows) else 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["plan"]:
        return cmd_plan()
    if argv[:1] == ["run"]:
        return cmd_run()
    if argv[:1] == ["collect"] and len(argv) == 2:
        return cmd_collect(argv[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
