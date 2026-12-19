"""Issue #124: the plan, the job runner and the summary of the benches workflow (tools/bench_ci.py)."""

from __future__ import annotations

import importlib.util
import json
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bench_ci = _load("bench_ci", ROOT / "tools" / "bench_ci.py")
SHA_A = "a" * 40
SHA_B = "b" * 40


def _runs(plan):
    return [run for job in plan["jobs"] for run in job["runs"]]


def test_short_suite_on_two_trees_is_one_job_per_bench_arm_and_tree():
    plan = bench_ci.build_plan({"suite": "short", "ref_a": SHA_A, "ref_b": SHA_B})
    firsts = [(j["runs"][0]["suite"], j["runs"][0]["bench"], j["runs"][0]["arm"], j["runs"][0]["tree"])
              for j in plan["jobs"]]
    assert firsts == [
        ("contingency", "A", "sleep200", "a"), ("contingency", "A", "sleep200", "b"),
        ("contingency", "B", "sleep200", "a"), ("contingency", "B", "sleep200", "b"),
        ("mem", "", "sleep", "a"), ("mem", "", "sleep", "b"),
    ]
    first = plan["jobs"][0]["runs"]
    assert [r["seeds"] for r in first] == [list(range(0, 15)), list(range(15, 30))]
    assert first[0]["argv"] == ["tools/bench_issue_112.py", "--root", bench_ci.TREE, "contingency", "--bench", "A",
                                "--arm", "sleep200", "--seeds", ",".join(map(str, range(15)))]
    mem = plan["jobs"][4]["runs"]
    assert [r["seeds"] for r in mem] == [[0, 1, 2], [3, 4, 5]]
    assert mem[0]["argv"] == ["tools/bench_mem.py", bench_ci.TREE, "sleep", "0,1,2", "16000", "x", "15400"]
    assert mem[0]["env"] == {"DRIFT": "400"}
    assert plan["jobs"][0]["name"] == "000 contingency A sleep200 a seeds 0-29"
    assert plan["python"] == "3.12.16" and plan["max_jobs"] == 20
    assert plan["commits"] == {"a": SHA_A, "b": SHA_B}


def test_seeds_split_over_runs_of_a_job():
    plan = bench_ci.build_plan({"suite": "contingency", "ref_a": SHA_A, "runs_per_job": "4", "arms": "sleep3x"})
    assert [len(r["seeds"]) for r in plan["jobs"][0]["runs"]] == [8, 8, 7, 7]
    assert plan["jobs"][0]["runs"][0]["argv"][6:8] == ["--arm", "sleep3x"]
    one = bench_ci.build_plan({"suite": "mem", "ref_a": SHA_A, "seeds": "4"})
    assert [r["seeds"] for r in _runs(one)] == [[4]]


def test_colony_runs_one_seed_per_process_and_packs_runs_into_jobs():
    plan = bench_ci.build_plan({"suite": "colony", "ref_a": SHA_A, "seeds": "1-5", "arms": "genome,no-genome",
                                "minutes": "60", "runs_per_job": "2", "interpreter": "pypy"})
    assert plan["python"] == "pypy3.12-v8.1.1"
    assert [len(job["runs"]) for job in plan["jobs"]] == [2, 2, 1, 2, 2, 1]
    runs = _runs(plan)
    assert [r["seeds"] for r in runs] == [[s] for s in range(1, 6)] * 2
    assert runs[0]["argv"] == ["tools/bench_issue_112_colony.py", "--root", bench_ci.TREE, "--seed", "1",
                               "--minutes", "60"]
    assert runs[5]["argv"][-1] == "--no-genome"
    assert len({job["id"] for job in plan["jobs"]}) == len(plan["jobs"])
    assert plan["jobs"][2]["name"] == "002 colony genome a seeds 5"


def test_a_plan_too_large_for_the_collect_step_is_refused():
    # 256 jobs (under the job limit) whose matrix would not fit in one environment variable.
    with pytest.raises(ValueError, match="bytes"):
        bench_ci.build_plan({"suite": "colony", "ref_a": "main", "ref_b": "dev", "seeds": "1-256",
                             "arms": "genome,no-genome", "runs_per_job": "4"})


def test_a_job_too_large_for_its_step_is_refused():
    # One mem job with 10 000 seeds: the matrix fits, the job as the run step gets it does not.
    with pytest.raises(ValueError, match="one job takes"):
        bench_ci.build_plan({"suite": "mem", "ref_a": "main", "seeds": "0-9999", "runs_per_job": "1"})


def test_matrix_limit_is_256_jobs():
    fields = {"suite": "colony", "ref_a": SHA_A, "seeds": "0-255", "runs_per_job": "1"}
    assert len(bench_ci.build_plan(fields)["jobs"]) == 256
    with pytest.raises(ValueError, match="at most 256"):
        bench_ci.build_plan(dict(fields, seeds="0-256"))


def test_refs_are_resolved_once_to_commits():
    asked = []

    def resolve(ref):
        asked.append(ref)
        return {"main": SHA_A, "feature/x": SHA_B}[ref]

    plan = bench_ci.build_plan({"suite": "mem", "ref_a": "main", "ref_b": "feature/x"}, resolve=resolve)
    assert plan["commits"] == {"a": SHA_A, "b": SHA_B}
    assert plan["names"] == {"a": "main", "b": "feature/x"}
    assert asked == ["main", "feature/x"]
    asked.clear()
    with pytest.raises(KeyError):  # a full SHA is checked too: a commit that does not exist stops the plan
        bench_ci.build_plan({"suite": "mem", "ref_a": "f" * 40}, resolve=resolve)
    assert asked == ["f" * 40]


def test_refs_are_resolved_through_the_api(monkeypatch):
    calls = []

    def fake_run(argv, **_kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=answer + "\n", stderr="")

    monkeypatch.setattr(bench_ci.subprocess, "run", fake_run)
    monkeypatch.setenv("BENCH_REPO", "owner/repo")
    answer = SHA_A
    assert bench_ci.resolve_ref_with_api("feature/x") == SHA_A
    assert calls[-1][2:] == ["repos/owner/repo/commits/feature%2Fx", "--jq", ".sha"]
    assert bench_ci.resolve_ref_with_api(SHA_B + "^1") == SHA_A
    assert calls[-1][2:] == [f"repos/owner/repo/commits/{SHA_B}", "--jq", ".parents[0].sha"]
    answer = "null"
    with pytest.raises(ValueError, match="did not resolve to a commit"):
        bench_ci.resolve_ref_with_api("main")

    def failing_run(argv, **_kw):
        raise subprocess.CalledProcessError(1, argv, stderr="gh: No commit found for SHA: nope (HTTP 422)")

    monkeypatch.setattr(bench_ci.subprocess, "run", failing_run)
    with pytest.raises(ValueError, match="did not resolve to a commit .*HTTP 422"):
        bench_ci.resolve_ref_with_api("nope")


def test_refs_may_hold_characters_git_allows():
    for ref in ("fix+x=1#2,3", "feat!x", "фича", SHA_B + "^1"):
        plan = bench_ci.build_plan({"suite": "mem", "ref_a": ref}, resolve=lambda r: SHA_A)
        assert plan["commits"] == {"a": SHA_A}
    for ref in ("a b", "a~1", "a:b", "a^2", "a^1^1"):
        with pytest.raises(ValueError, match="characters"):
            bench_ci.build_plan({"suite": "mem", "ref_a": ref})


def test_seed_parsing():
    assert bench_ci.parse_seeds("0-3,7, 9") == [0, 1, 2, 3, 7, 9]
    assert bench_ci.parse_seeds("3-3") == [3]
    assert bench_ci.seeds_text([0, 1, 2, 5, 7, 8]) == "0-2,5,7-8"
    for bad in ("5-2", " ", "1,1", "1-3,2"):
        with pytest.raises(ValueError):
            bench_ci.parse_seeds(bad)


@pytest.mark.parametrize("fields, message", [
    ({"suite": "colony", "arms": "sleep200"}, "unknown colony arms"),
    ({"suite": "colony", "arms": ","}, "no colony arms"),
    ({"suite": "colony", "arms": "genome,genome"}, "twice"),
    ({"suite": "short", "seeds": "1-3"}, "leave them empty"),
    ({"suite": "mem", "ref_a": ""}, "ref_a is empty"),
    ({"suite": "mem", "ref_b": "main\nx=1"}, "characters"),
    ({"suite": "mem", "runs_per_job": "5"}, "runs_per_job"),
    ({"suite": "mem", "max_jobs": "21"}, "max_jobs"),
    ({"suite": "mem", "max_jobs": "0"}, "max_jobs"),
    ({"suite": "mem", "max_jobs": "two"}, "not a number"),
    ({"suite": "colony", "minutes": "0"}, "minutes"),
    ({"suite": "colony", "minutes": "nan"}, "minutes"),
    ({"suite": "colony", "minutes": "inf"}, "minutes"),
    ({"suite": "mem", "interpreter": "cpython3.13"}, "unknown interpreter"),
    ({"suite": "fast"}, "unknown suite"),
])
def test_bad_fields_are_refused_before_any_job_starts(fields, message):
    with pytest.raises(ValueError, match=message):
        bench_ci.build_plan(dict({"ref_a": SHA_A}, **fields))


def test_contingency_arms_match_the_bench():
    bench = _load("bench_issue_112_for_test", ROOT / "tools" / "bench_issue_112.py")
    assert sorted(bench_ci.CONTINGENCY_ARMS) == sorted(bench.ARMS)


def test_plan_command_writes_commits_and_names_for_the_workflow(tmp_path, monkeypatch):
    out = tmp_path / "out.txt"
    for key in ("SEEDS", "ARMS", "MINUTES", "RUNS_PER_JOB", "MAX_JOBS", "INTERPRETER"):
        monkeypatch.delenv("BENCH_" + key, raising=False)
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("BENCH_SUITE", "mem")
    monkeypatch.setenv("BENCH_REF_A", "main")
    monkeypatch.setenv("BENCH_REF_B", "dev")
    monkeypatch.setenv("BENCH_MAX_JOBS", "5")
    monkeypatch.setattr(bench_ci, "resolve_ref_with_api", lambda ref: {"main": SHA_A, "dev": SHA_B}[ref])
    assert bench_ci.main(["plan"]) == 0
    lines = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
    matrix = json.loads(lines["matrix"])
    assert [entry["job"]["runs"][0]["tree"] for entry in matrix["include"]] == ["a", "b"]
    assert (lines["commit_a"], lines["commit_b"], lines["ref_a"], lines["ref_b"]) == (SHA_A, SHA_B, "main", "dev")
    assert lines["python"] == "3.12.16" and lines["max_jobs"] == "5"
    monkeypatch.setenv("BENCH_SUITE", "fast")
    assert bench_ci.main(["plan"]) == 1


def _job(tmp_path, body: str, seeds: list, env: dict = None) -> dict:
    script = tmp_path / "fake_bench.py"
    script.write_text(body, encoding="utf-8")
    return {"id": "000", "name": "000 colony genome a", "runs": [
        {"tag": "t", "suite": "colony", "bench": "", "arm": "genome", "tree": "a", "seeds": seeds,
         "argv": [str(script), bench_ci.TREE], "env": env or {}}]}


def _run_job(tmp_path, monkeypatch, job):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bench_ci, "ROOT", tmp_path)
    monkeypatch.setenv("BENCH_JOB", json.dumps(job))
    monkeypatch.setenv("BENCH_REF_A", "main")
    rc = bench_ci.main(["run"])
    rows = [json.loads(ln) for ln in (tmp_path / "rows.jsonl").read_text(encoding="utf-8").splitlines()]
    return rc, rows


def test_run_keeps_finished_rows_and_marks_a_seed_without_a_row(tmp_path, monkeypatch):
    body = "import json\nprint(json.dumps({'seed': 1, 'deaths': 2}))\nprint('{not json')\n"
    rc, rows = _run_job(tmp_path, monkeypatch, _job(tmp_path, body, [1, 2]))
    assert rc == 1
    assert rows[0]["seed"] == 1 and rows[0]["deaths"] == 2
    ci = rows[0]["ci"]
    assert ci["python"].split()[0] in ("CPython", "PyPy") and ci["os"] and "image" in ci
    assert (ci["ref"], ci["suite"], ci["arm"], ci["tree"], ci["side_by_side"]) == ("main", "colony", "genome", "a", 1)
    assert ci["env"]["PYTHONHASHSEED"] == "0" and ci["wall_s"] >= 0
    assert rows[1]["missing_seeds"] == [2] and "1 bad lines" in rows[1]["error"]


@pytest.mark.parametrize("body, reason", [
    ("print(json.dumps({'seed': 1}))\n", "rc 0, 1 seeds without a row, 0 bad lines"),
    ("print(json.dumps({'seed': 1}))\nprint(json.dumps({'seed': 2}))\nsys.exit(3)\n",
     "rc 3, 0 seeds without a row, 0 bad lines"),
    ("print(json.dumps({'seed': 1}))\nprint(json.dumps({'seed': 2}))\nprint('{x')\n",
     "rc 0, 0 seeds without a row, 1 bad lines"),
])
def test_each_failure_of_a_run_alone_fails_the_job(tmp_path, monkeypatch, body, reason):
    rc, rows = _run_job(tmp_path, monkeypatch, _job(tmp_path, "import json, sys\n" + body, [1, 2]))
    assert rc == 1
    assert rows[-1]["error"].startswith(reason)


def test_run_of_a_complete_job_passes(tmp_path, monkeypatch):
    tree = tmp_path / "trees" / "a"
    tree.mkdir(parents=True)
    git = ["git", "-C", str(tree), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(git + ["init", "-q"], check=True)
    subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "x"], check=True)
    head = subprocess.run(git + ["rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    body = ("import json, os, sys\nfor s in (3, 4):\n    print(json.dumps({'seed': s, 'arg': sys.argv[1], "
            "'env': [os.environ.get(k) for k in ('PYTHONHASHSEED', 'BENCH_FAST', 'DRIFT')]}))\n")
    rc, rows = _run_job(tmp_path, monkeypatch, _job(tmp_path, body, [3, 4], env={"DRIFT": "400"}))
    assert rc == 0
    assert [r["seed"] for r in rows] == [3, 4]
    assert rows[0]["arg"] == str(tree)
    assert rows[0]["env"] == ["0", "1", "400"]
    assert rows[0]["ci"]["commit"] == head


def test_rows_are_copied_only_when_their_line_is_complete(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run = bench_ci._Run(0, {"seeds": [1, 2]}, {})
    copied = tmp_path / "copied.jsonl"
    with open(copied, "w", encoding="utf-8") as rows:
        run.out_path.write_text('{"seed": 1}\n{"seed"', encoding="utf-8")
        assert run.copy_new_rows(rows, time.time()) == 1
        with open(run.out_path, "a", encoding="utf-8") as out:
            out.write(': 2}\n')
        assert run.copy_new_rows(rows, time.time()) == 1
    assert [json.loads(ln)["seed"] for ln in copied.read_text(encoding="utf-8").splitlines()] == [1, 2]
    assert run.bad_lines == 0


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_a_stop_signal_keeps_printed_rows_and_marks_the_unfinished_run(tmp_path, monkeypatch, sig):
    body = "import json, time\nprint(json.dumps({'seed': 1}), flush=True)\ntime.sleep(60)\n"
    timer = threading.Timer(3.0, signal.raise_signal, args=(sig,))
    timer.start()
    try:
        started = time.time()
        rc, rows = _run_job(tmp_path, monkeypatch, _job(tmp_path, body, [1, 2]))
    finally:
        timer.cancel()
    assert time.time() - started < 30
    assert rc == 1
    # The row is printed at once and copied by the first pass of the loop, two seconds in.
    assert rows[0]["seed"] == 1 and 1 <= rows[0]["ci"]["wall_s"] < 30
    assert rows[1]["missing_seeds"] == [2] and rows[1]["error"].startswith(f"stopped by signal {int(sig)} ")
    assert "wall_s" in rows[1]["ci"]
    assert bench_ci.request_stop not in (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT))


def test_a_stop_copies_late_rows_and_marks_only_the_run_that_did_not_end(tmp_path, monkeypatch):
    quick = tmp_path / "quick.py"
    quick.write_text("import json\nprint(json.dumps({'seed': 1}))\n", encoding="utf-8")
    slow = tmp_path / "slow.py"
    slow.write_text("import json, time\nprint(json.dumps({'seed': 2}), flush=True)\ntime.sleep(60)\n", encoding="utf-8")
    spec = {"suite": "colony", "bench": "", "arm": "genome", "tree": "a", "env": {}}
    job = {"id": "000", "name": "000", "runs": [dict(spec, tag="q", seeds=[1], argv=[str(quick)]),
                                                dict(spec, tag="s", seeds=[2, 3], argv=[str(slow)])]}
    real_sleep = time.sleep

    def sleep_until_both_printed(_seconds):
        # Before the first copy: the quick run has ended, the slow one has printed its row; then stop.
        for _ in range(200):
            if all(Path(f"out{n}.txt").exists() and b"\n" in Path(f"out{n}.txt").read_bytes() for n in (0, 1)):
                break
            real_sleep(0.05)
        real_sleep(0.5)
        bench_ci.request_stop(signal.SIGTERM)

    monkeypatch.setattr(bench_ci.time, "sleep", sleep_until_both_printed)
    rc, rows = _run_job(tmp_path, monkeypatch, job)
    assert rc == 1
    assert sorted(r["seed"] for r in rows if "seed" in r) == [1, 2]
    errors = [r for r in rows if "error" in r]
    assert len(errors) == 1 and errors[0]["missing_seeds"] == [3]


def test_a_run_that_ended_just_before_the_kill_is_not_marked_stopped(tmp_path, monkeypatch):
    class EndedProc:  # looked alive at the check, had exited by the kill
        returncode = None

        def poll(self):
            return self.returncode

        def kill(self):
            pass

        def wait(self):
            self.returncode = 0
            return 0

    def start(run, _argv, _env):
        run.out_path.write_text("".join(json.dumps({"seed": s}) + "\n" for s in run.spec["seeds"]), encoding="utf-8")
        run.proc = EndedProc()

    monkeypatch.setattr(bench_ci._Run, "start", start)
    monkeypatch.setattr(bench_ci.time, "sleep", lambda _s: bench_ci.request_stop(signal.SIGTERM))
    rc, rows = _run_job(tmp_path, monkeypatch, _job(tmp_path, "", [1, 2]))
    assert rc == 0
    assert [r.get("seed") for r in rows] == [1, 2]


def _ci(**kw):
    return dict({"suite": "contingency", "bench": "A", "arm": "sleep200", "tree": "a", "ref": "main",
                 "commit": "a3f1db10efad", "python": "CPython 3.12.16", "os": "Linux 6.8"}, **kw)


def test_summary_counts_errors_missing_seeds_and_every_commit():
    rows = [{"seed": 0, "evade": 1.0, "na": 0.0, "ci": _ci()},
            {"seed": 1, "evade": 0.9, "na": 0.1, "ci": _ci(commit="ffffffff0000")},
            {"error": "boom", "rc": 1, "missing_seeds": [2], "ci": _ci()}]
    expected = {("contingency", "A", "sleep200", "a"): {0, 1, 2, 3}}
    table, missing = bench_ci.summarize(rows, expected)
    line = next(ln for ln in table.splitlines() if ln.startswith("| A |"))
    assert line == ("| A | sleep200 | a | main | a3f1db10, ffffffff | 2 | 1 | 2-3 | 0.95 | 0.9 | 0.05 "
                    "| CPython 3.12.16 | Linux |")
    assert missing == 2


def test_summary_of_mem_and_colony():
    mem = [{"seed": s, "evade": e, "traj": [{"pat": 9}, {"pat": p, "str_max": m}], "ci": _ci(suite="mem", bench="",
            arm="sleep")} for s, e, p, m in ((0, 0.5, 256, 0.7), (1, 0.7, 250, 0.9))]
    colony = [{"seed": s, "collapse": c, "min_population": n, "deaths": d, "births": b,
               "ci": _ci(suite="colony", bench="", arm="genome")} for s, c, n, d, b in ((1, True, 2, 4, 10), (2, False, 6, 2, 20), (3, True, 1, 3, 15))]
    table, _ = bench_ci.summarize(mem + colony)
    lines = [ln for ln in table.splitlines() if ln.startswith("| - |")]
    assert lines[0].split(" | ")[8:11] == ["0.6", "253.0", "0.9"]
    assert lines[1].split(" | ")[8:12] == ["2", "3.0", "3.0", "15.0"]


def test_collect_fails_when_rows_are_missing_or_wrong(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    matrix = {"include": [{"job": {"runs": [{"suite": "contingency", "bench": "A", "arm": "sleep200",
                                             "tree": "a", "seeds": [0, 1]}]}}]}
    monkeypatch.setenv("BENCH_MATRIX", json.dumps(matrix))
    folder = tmp_path / "rows" / "rows-000"
    folder.mkdir(parents=True)
    good = [{"seed": 0, "evade": 1.0, "na": 0.0, "ci": _ci()}, {"seed": 1, "evade": 1.0, "na": 0.0, "ci": _ci()}]
    cases = [(good, 0), (good[:1], 1), (good + [{"error": "x", "ci": _ci()}], 1), ([], 1)]
    for rows, rc in cases:
        (folder / "rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        assert bench_ci.main(["collect", str(tmp_path / "rows")]) == rc
    assert (tmp_path / "all-rows.jsonl").exists()
    # A job killed in the middle of a write leaves a broken last line: the other rows still make the table.
    (folder / "rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in good) + '{"seed": 2, "eva',
                                       encoding="utf-8")
    assert bench_ci.main(["collect", str(tmp_path / "rows")]) == 1
    assert len((tmp_path / "all-rows.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    # A tree of the plan without a single row (every job of it lost) fails as well.
    matrix["include"][0]["job"]["runs"].append(dict(matrix["include"][0]["job"]["runs"][0], tree="b"))
    monkeypatch.setenv("BENCH_MATRIX", json.dumps(matrix))
    (folder / "rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in good), encoding="utf-8")
    assert bench_ci.main(["collect", str(tmp_path / "rows")]) == 1
