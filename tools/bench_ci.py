#!/usr/bin/env python3
"""Benches on GitHub-hosted runners: the helper of ``.github/workflows/benches.yml`` (issue #124).

    python tools/bench_ci.py plan            form fields (environment) -> job matrix, written to $GITHUB_OUTPUT
    python tools/bench_ci.py run             run the runs of one job side by side (job JSON in $BENCH_JOB)
    python tools/bench_ci.py collect DIR     join the rows of every job, print one table per bench

Suites and what one run calls (``<tree>`` is the checkout of a compared commit):

- ``contingency``: benches A and B of #85, ``tools/bench_issue_112.py --root <tree> contingency``; arms are the
  ``ARMS`` of that bench (``sleep200`` by default), seeds 0-29.
- ``mem``: the owner's bench as QA of #112 ran it, ``DRIFT=400 tools/bench_mem.py <tree> <arm> <seeds> 16000 x
  15400``; arms ``sleep`` (default) and ``nosleep``, seeds 0-5.
- ``colony``: ``tools/bench_issue_112_colony.py --root <tree> --seed N --minutes M``; arms ``genome`` (default) and
  ``no-genome``, seeds 1-8, 180 simulated minutes.
- ``short``: ``contingency`` and ``mem`` with their defaults. This is the set of the ``bench`` label on a PR.

Every run gets ``PYTHONHASHSEED=0``, ``BENCH_FAST=1`` and ``PYTHONDONTWRITEBYTECODE=1``. The plan resolves each ref
to a commit once, so every job of a run measures the same two commits. Every result row gets ``ci``: the
interpreter and its exact version, the OS and runner image, the processor, the ref as given and its commit, the
suite, the arm and how many runs shared the runner.
"""

from __future__ import annotations

import json
import math
import os
import platform
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
MAX_MATRIX_JOBS = 256  # GitHub's limit of jobs in one matrix
# collect gets the matrix, and each run step its job, in one environment variable; Linux caps one at 128 KiB.
MAX_MATRIX_BYTES = 100_000
SUITES = {
    "contingency": {"benches": ("A", "B"), "arms": "sleep200", "seeds": "0-29"},
    "mem": {"arms": "sleep", "seeds": "0-5"},
    "colony": {"arms": "genome", "seeds": "1-8"},
}
SHORT = ("contingency", "mem")
CONTINGENCY_ARMS = ("nosleep", "sleep200", "sleep512", "nosleep3x", "sleep3x")  # ARMS of tools/bench_issue_112.py
MEM_ARMS = ("sleep", "nosleep")
COLONY_ARMS = ("genome", "no-genome")
INTERPRETERS = {"cpython": "3.12.16", "pypy": "pypy3.12-v8.1.1"}
RUN_ENV = {"PYTHONHASHSEED": "0", "BENCH_FAST": "1", "PYTHONDONTWRITEBYTECODE": "1"}
TREE = "{tree}"  # stands for the checkout of the compared commit in a run's arguments
SHA_RE = re.compile(r"[0-9a-f]{40}")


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
    if len(set(seeds)) != len(seeds):
        raise ValueError(f"a seed is given twice in {text!r}")
    return seeds


def seeds_text(seeds: list) -> str:
    """Compact text of a seed list: ``0-14``, ``1,3,5``, ``7``."""
    parts, start = [], 0
    for i in range(1, len(seeds) + 1):
        if i == len(seeds) or seeds[i] != seeds[i - 1] + 1:
            lo, hi = seeds[start], seeds[i - 1]
            parts.append(str(lo) if lo == hi else f"{lo}-{hi}")
            start = i
    return ",".join(parts)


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
    if not arms:
        raise ValueError(f"no {suite} arms in {text!r}")
    bad = [a for a in arms if a not in allowed]
    if bad:
        raise ValueError(f"unknown {suite} arms {bad}; allowed: {', '.join(allowed)}")
    if len(set(arms)) != len(arms):
        raise ValueError(f"an arm is given twice in {text!r}")
    return arms


def _run_spec(suite: str, tree: str, arm: str, seeds: list, minutes: float, bench: str = "") -> dict:
    seed_list = ",".join(str(s) for s in seeds)
    if suite == "contingency":
        argv = ["tools/bench_issue_112.py", "--root", TREE, "contingency", "--bench", bench, "--arm", arm,
                "--seeds", seed_list]
        env = {}
    elif suite == "mem":
        argv = ["tools/bench_mem.py", TREE, arm, seed_list, "16000", "x", "15400"]
        env = {"DRIFT": "400"}
    else:
        argv = ["tools/bench_issue_112_colony.py", "--root", TREE, "--seed", seed_list, "--minutes", f"{minutes:g}"]
        if arm == "no-genome":
            argv.append("--no-genome")
        env = {}
    tag = f"{suite}:{bench + ':' if bench else ''}{arm}:{tree}:{seeds_text(seeds)}"
    return {"tag": tag, "suite": suite, "bench": bench, "arm": arm, "tree": tree, "seeds": seeds,
            "argv": argv, "env": env}


def resolve_ref_with_api(ref: str) -> str:
    """Commit of ``ref`` in $BENCH_REPO through the GitHub API (branch, tag, short or full SHA).

    ``<ref>^1`` is the first parent of ``<ref>``: for a PR merge commit, the base it was merged into.
    The API also finds a commit of a fork of the repository by its SHA.
    """
    repo = os.environ.get("BENCH_REPO", "")
    parent = ref.endswith("^1")
    name = ref[:-2] if parent else ref
    try:
        out = subprocess.run(["gh", "api", f"repos/{repo}/commits/{quote(name, safe='')}", "--jq",
                              ".parents[0].sha" if parent else ".sha"],
                             capture_output=True, text=True, check=True, timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        detail = (getattr(exc, "stderr", "") or str(exc)).strip()[-300:]
        raise ValueError(f"ref {ref!r} did not resolve to a commit of {repo}" + (f" ({detail})" if detail else "")) from exc
    if not SHA_RE.fullmatch(out):
        raise ValueError(f"ref {ref!r} did not resolve to a commit of {repo}")
    return out


def matrix_json(jobs: list) -> str:
    return json.dumps({"include": [{"job": job} for job in jobs]}, separators=(",", ":"))


def build_plan(fields: dict, resolve=None) -> dict:
    """Turn the form fields into jobs. ``fields`` holds strings as the workflow passes them.

    ``resolve`` maps a ref to its commit (a full SHA too, so a commit that does not exist stops the plan);
    without it a ref is kept as given.
    """
    suite = (fields.get("suite") or "short").strip()
    suites = SHORT if suite == "short" else (suite,)
    for name in suites:
        if name not in SUITES:
            raise ValueError(f"unknown suite {name!r}; allowed: short, {', '.join(SUITES)}")
    names = {"a": (fields.get("ref_a") or "").strip(), "b": (fields.get("ref_b") or "").strip()}
    if not names["a"]:
        raise ValueError("ref_a is empty")
    for key, ref in names.items():
        if ref and not re.fullmatch(r"[^\s~^:?*\[\\]+(\^1)?", ref):
            raise ValueError(f"ref_{key} {ref!r} has characters the workflow does not take in a ref "
                             "(spaces, ~ ^ : ? * [ \\)")
    trees = ["a"] + (["b"] if names["b"] else [])
    commits = {t: (names[t] if resolve is None else resolve(names[t])) for t in trees}
    try:
        per_job = int(fields.get("runs_per_job") or 2)
        max_jobs = int(fields.get("max_jobs") or 20)
        minutes = float(fields.get("minutes") or 180)
    except ValueError as exc:
        raise ValueError(f"not a number: {exc}") from exc
    if not 1 <= per_job <= 4:
        raise ValueError("runs_per_job must be 1 to 4 (a runner has 4 vCPU)")
    if not 1 <= max_jobs <= 20:
        raise ValueError("max_jobs must be 1 to 20 (jobs at once on the free plan)")
    if not (math.isfinite(minutes) and minutes > 0):
        raise ValueError("minutes must be a positive number")
    interpreter = (fields.get("interpreter") or "cpython").strip()
    if interpreter not in INTERPRETERS:
        raise ValueError(f"unknown interpreter {interpreter!r}; allowed: {', '.join(INTERPRETERS)}")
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
                    jobs.extend({"runs": group} for group in groups)
    if len(jobs) > MAX_MATRIX_JOBS:
        raise ValueError(f"{len(jobs)} jobs; one run holds at most {MAX_MATRIX_JOBS}. Split the seeds over two runs.")
    for i, job in enumerate(jobs):
        first = job["runs"][0]
        seeds = [s for run in job["runs"] for s in run["seeds"]]
        job["id"] = f"{i:03d}"
        job["name"] = f"{job['id']} {first['suite']} {first['bench'] + ' ' if first['bench'] else ''}{first['arm']} " \
                      f"{first['tree']} seeds {seeds_text(seeds)}"
    size = len(matrix_json(jobs))
    if size > MAX_MATRIX_BYTES:
        raise ValueError(f"the plan takes {size} bytes; one run holds at most {MAX_MATRIX_BYTES}. "
                         "Split the seeds over two runs.")
    # The run step gets one job as toJSON prints it, indented.
    size = max(len(json.dumps(job, indent=2)) for job in jobs)
    if size > MAX_MATRIX_BYTES:
        raise ValueError(f"one job takes {size} bytes; a job holds at most {MAX_MATRIX_BYTES}. "
                         "Split the seeds over two runs.")
    return {"jobs": jobs, "names": names, "commits": commits, "python": INTERPRETERS[interpreter],
            "max_jobs": max_jobs}


def cmd_plan() -> int:
    keys = ("suite", "ref_a", "ref_b", "seeds", "arms", "minutes", "runs_per_job", "max_jobs", "interpreter")
    fields = {k: os.environ.get("BENCH_" + k.upper(), "") for k in keys}
    try:
        plan = build_plan(fields, resolve=resolve_ref_with_api)
    except ValueError as exc:
        print(f"::error::{exc}")
        return 1
    lines = [
        "matrix=" + matrix_json(plan["jobs"]),
        "commit_a=" + plan["commits"]["a"],
        "commit_b=" + plan["commits"].get("b", ""),
        "ref_a=" + plan["names"]["a"],
        "ref_b=" + plan["names"]["b"],
        "python=" + plan["python"],
        "max_jobs=" + str(plan["max_jobs"]),
    ]
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    runs = sum(len(j["runs"]) for j in plan["jobs"])
    print(f"{len(plan['jobs'])} jobs, {runs} runs, interpreter {plan['python']}")
    for tree, commit in plan["commits"].items():
        print(f"  tree {tree}: {plan['names'][tree]} = {commit}")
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
    image = " ".join(v for v in (os.environ.get("ImageOS", ""), os.environ.get("ImageVersion", "")) if v)
    return {"python": f"{platform.python_implementation()} {platform.python_version()}", "pypy": pypy,
            "os": f"{platform.system()} {platform.release()}", "image": image, "cpu": cpu,
            "nproc": os.cpu_count(), "env": dict(RUN_ENV)}


def _tree_commit(tree: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


class _Run:
    """One bench process; its finished rows are copied to rows.jsonl as soon as they appear."""

    def __init__(self, n: int, spec: dict, ci: dict):
        self.spec, self.ci = spec, ci
        self.out_path, self.err_path = Path(f"out{n}.txt"), Path(f"err{n}.txt")
        self.pos = 0
        self.got = set()
        self.bad_lines = 0
        self.proc = None

    def start(self, argv: list, env: dict) -> None:
        # The child writes through its own handles; the reader opens the file again, so offsets stay apart.
        with open(self.out_path, "wb") as out, open(self.err_path, "wb") as err:
            self.proc = subprocess.Popen([sys.executable, *argv], stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                         env=env, cwd=str(ROOT))

    def copy_new_rows(self, rows, started: float) -> int:
        with open(self.out_path, "rb") as fh:
            fh.seek(self.pos)
            data = fh.read()
        complete = data[: data.rfind(b"\n") + 1]
        self.pos += len(complete)
        count = 0
        for ln in complete.decode("utf-8", errors="replace").splitlines():
            if not ln.startswith("{"):
                continue
            try:
                row = json.loads(ln)
            except json.JSONDecodeError:
                self.bad_lines += 1
                continue
            self.got.add(row.get("seed"))
            row["ci"] = dict(self.ci, wall_s=round(time.time() - started, 1))
            rows.write(json.dumps(row) + "\n")
            count += 1
        rows.flush()
        return count

    def error_row(self, reason: str, started: float) -> dict:
        tail = self.err_path.read_text(encoding="utf-8", errors="replace")[-1500:] if self.err_path.exists() else ""
        return {"error": reason + "\n" + tail, "rc": self.proc.returncode if self.proc else None,
                "missing_seeds": [s for s in self.spec["seeds"] if s not in self.got],
                "ci": dict(self.ci, wall_s=round(time.time() - started, 1))}


_stop = []


def request_stop(signum, _frame=None) -> None:
    """Signal handler: only note the request; the job loop stops the runs between two copies of rows."""
    _stop.append(signum)


def cmd_run() -> int:
    job = json.loads(os.environ["BENCH_JOB"])
    names = {"a": os.environ.get("BENCH_REF_A", ""), "b": os.environ.get("BENCH_REF_B", "")}
    info = _runner_info()
    info["side_by_side"] = len(job["runs"])
    print("runner", json.dumps(info), flush=True)
    commits = {t: _tree_commit(ROOT / "trees" / t) for t in {r["tree"] for r in job["runs"]}}
    base_env = dict(os.environ, **RUN_ENV)
    # A step timeout or a cancel: keep what is finished and mark the runs that did not end.
    _stop.clear()
    previous = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        return _run_job(job, names, info, commits, base_env)
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _run_job(job: dict, names: dict, info: dict, commits: dict, base_env: dict) -> int:
    started = time.time()
    runs = []
    for n, spec in enumerate(job["runs"]):
        ci = dict(info, suite=spec["suite"], bench=spec["bench"], arm=spec["arm"], tree=spec["tree"],
                  ref=names.get(spec["tree"], ""), commit=commits.get(spec["tree"], ""), tag=spec["tag"])
        run = _Run(n, spec, ci)
        run.start([str(ROOT / "trees" / spec["tree"]) if a == TREE else a for a in spec["argv"]],
                  dict(base_env, **spec["env"]))
        runs.append(run)
        print("started", spec["tag"], flush=True)

    live = list(runs)
    failed = 0
    beat = started
    with open("rows.jsonl", "a", encoding="utf-8") as rows:
        while live:
            for _ in range(10):  # 2 s, in steps short enough to answer a stop request at once
                if _stop:
                    break
                time.sleep(0.2)
            if time.time() - beat >= 600:
                beat = time.time()
                print(f"running {len(live)} for {int(beat - started)} s", flush=True)
            for run in list(live):
                done = run.proc.poll() is not None
                if not done and _stop:
                    run.proc.kill()
                    run.proc.wait()
                    run.copy_new_rows(rows, started)
                    live.remove(run)
                    if run.proc.returncode == 0 and run.got >= set(run.spec["seeds"]) and not run.bad_lines:
                        print("done", run.spec["tag"], "rc=0", f"rows={len(run.got)}", flush=True)
                        continue  # it ended by itself between the check and the kill
                    failed += 1
                    rows.write(json.dumps(run.error_row(f"stopped by signal {_stop[0]} while running", started)) + "\n")
                    rows.flush()
                    print("stopped", run.spec["tag"], f"rows={len(run.got)}", flush=True)
                    continue
                run.copy_new_rows(rows, started)
                if not done:
                    continue
                live.remove(run)
                missing = [s for s in run.spec["seeds"] if s not in run.got]
                if run.proc.returncode != 0 or missing or run.bad_lines:
                    failed += 1
                    reason = f"rc {run.proc.returncode}, {len(missing)} seeds without a row, {run.bad_lines} bad lines"
                    rows.write(json.dumps(run.error_row(reason, started)) + "\n")
                    rows.flush()
                print("done", run.spec["tag"], f"rc={run.proc.returncode}", f"rows={len(run.got)}",
                      f"wall={round(time.time() - started, 1)}s", flush=True)
    return 1 if failed else 0


def _mean(values: list):
    values = [float(v) for v in values if v is not None]
    return round(sum(values) / len(values), 4) if values else None


def _group_key(ci: dict) -> tuple:
    return (ci.get("suite", "?"), ci.get("bench", ""), ci.get("arm", ""), ci.get("tree", ""))


def expected_seeds(matrix: dict) -> dict:
    """(suite, bench, arm, tree) -> the seeds the plan asked for."""
    out = {}
    for entry in matrix.get("include", []):
        for run in entry["job"]["runs"]:
            out.setdefault(_group_key(run), set()).update(run["seeds"])
    return out


def summarize(rows: list, expected: dict = None) -> tuple:
    """One markdown table per suite, a line per (bench, arm, tree). Returns (text, seeds missing in all)."""
    groups = {key: [] for key in (expected or {})}
    for row in rows:
        groups.setdefault(_group_key(row.get("ci") or {}), []).append(row)
    out = []
    headers = {
        "contingency": ("evade mean", "evade min", "no-action mean"),
        "mem": ("evade mean", "cortex patterns at the end, mean", "max strength at the end, max"),
        "colony": ("collapses", "min population, mean", "deaths, mean", "births, mean"),
    }
    missing_total = 0
    for suite in ("contingency", "mem", "colony"):
        keys = sorted(k for k in groups if k[0] == suite)
        if not keys:
            continue
        out.append(f"### {suite}\n")
        out.append("| bench | arm | tree | ref | commit | rows | errors | seeds missing | "
                   + " | ".join(headers[suite]) + " | interpreter | OS |")
        out.append("|" + "---|" * (10 + len(headers[suite])))
        for key in keys:
            good = [r for r in groups[key] if "error" not in r]
            errors = len(groups[key]) - len(good)
            seeds = {r.get("seed") for r in good}
            missing = sorted((expected or {}).get(key, set()) - seeds)
            missing_total += len(missing)
            cis = [r.get("ci") or {} for r in groups[key]]
            refs = sorted({c.get("ref", "") for c in cis})
            commits = sorted({c.get("commit", "")[:8] for c in cis})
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
            interp = sorted({c.get("python", "") for c in cis})
            osys = sorted({c.get("os", "").split(" ")[0] for c in cis})
            out.append(f"| {key[1] or '-'} | {key[2]} | {key[3]} | {', '.join(refs)} | {', '.join(commits)} | "
                       f"{len(good)} | {errors} | {seeds_text(missing) if missing else 0} | "
                       + " | ".join("" if s is None else str(s) for s in stats)
                       + f" | {', '.join(interp)} | {', '.join(osys)} |")
        out.append("")
    return ("\n".join(out) if out else "No rows.\n"), missing_total


def cmd_collect(folder: str) -> int:
    rows = []
    broken = 0
    for path in sorted(Path(folder).rglob("rows.jsonl")):
        for ln in path.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            try:
                rows.append(json.loads(ln))
            except json.JSONDecodeError:  # a job killed in the middle of a write
                broken += 1
                print(f"::error::broken line in {path}")
    Path("all-rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    matrix = json.loads(os.environ.get("BENCH_MATRIX") or '{"include": []}')
    table, missing = summarize(rows, expected_seeds(matrix))
    print(table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(table + "\n")
    return 1 if missing or broken or not rows or any("error" in r for r in rows) else 0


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
