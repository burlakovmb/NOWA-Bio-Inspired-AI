"""Issue #124: the job plan of the benches workflow (tools/bench_ci.py)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("bench_ci", ROOT / "tools" / "bench_ci.py")
bench_ci = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench_ci)


def _runs(plan):
    return [run for job in plan["jobs"] for run in job["runs"]]


def test_short_suite_on_two_trees_is_one_job_per_bench_arm_and_tree():
    plan = bench_ci.build_plan({"suite": "short", "ref_a": "main", "ref_b": "refs/pull/7/head"})
    names = [(r["suite"], r["bench"], r["arm"], r["tree"]) for job in plan["jobs"] for r in job["runs"][:1]]
    assert names == [
        ("contingency", "A", "sleep200", "a"), ("contingency", "A", "sleep200", "b"),
        ("contingency", "B", "sleep200", "a"), ("contingency", "B", "sleep200", "b"),
        ("mem", "", "sleep", "a"), ("mem", "", "sleep", "b"),
    ]
    # Two runs side by side by default; together they cover every default seed once.
    first = plan["jobs"][0]["runs"]
    assert [r["seeds"] for r in first] == [list(range(0, 15)), list(range(15, 30))]
    mem = plan["jobs"][4]["runs"]
    assert [r["seeds"] for r in mem] == [[0, 1, 2], [3, 4, 5]]
    assert mem[0]["argv"] == ["tools/bench_mem.py", bench_ci.TREE, "sleep", "0,1,2", "16000", "x", "15400"]
    assert mem[0]["env"] == {"DRIFT": "400"}
    assert plan["python"] == "3.12.16"
    assert plan["max_jobs"] == 20


def test_colony_runs_one_seed_per_process_and_packs_runs_into_jobs():
    plan = bench_ci.build_plan({"suite": "colony", "ref_a": "main", "seeds": "1-5", "arms": "genome,no-genome",
                                "minutes": "60", "runs_per_job": "2", "interpreter": "pypy"})
    assert plan["python"] == "pypy3.12-v8.1.1"
    assert [len(job["runs"]) for job in plan["jobs"]] == [2, 2, 1, 2, 2, 1]
    runs = _runs(plan)
    assert [r["seeds"] for r in runs] == [[s] for s in range(1, 6)] * 2
    assert runs[0]["argv"] == ["tools/bench_issue_112_colony.py", "--root", bench_ci.TREE, "--seed", "1",
                               "--minutes", "60"]
    assert runs[5]["argv"][-1] == "--no-genome"
    assert len({job["id"] for job in plan["jobs"]}) == len(plan["jobs"])


def test_seed_parsing():
    assert bench_ci.parse_seeds("0-3,7, 9") == [0, 1, 2, 3, 7, 9]
    with pytest.raises(ValueError):
        bench_ci.parse_seeds("5-2")
    with pytest.raises(ValueError):
        bench_ci.parse_seeds(" ")


@pytest.mark.parametrize("fields, message", [
    ({"suite": "colony", "ref_a": "main", "arms": "sleep200"}, "unknown colony arms"),
    ({"suite": "short", "ref_a": "main", "seeds": "1-3"}, "leave them empty"),
    ({"suite": "mem", "ref_a": ""}, "ref_a is empty"),
    ({"suite": "mem", "ref_a": "main", "runs_per_job": "5"}, "runs_per_job"),
    ({"suite": "mem", "ref_a": "main", "max_jobs": "21"}, "max_jobs"),
    ({"suite": "mem", "ref_a": "main", "interpreter": "cpython3.13"}, "unknown interpreter"),
    ({"suite": "colony", "ref_a": "main", "ref_b": "x", "seeds": "0-299", "runs_per_job": "1"}, "at most 256"),
])
def test_bad_fields_are_refused_before_any_job_starts(fields, message):
    with pytest.raises(ValueError, match=message):
        bench_ci.build_plan(fields)


def test_plan_command_writes_the_matrix_for_the_workflow(tmp_path, monkeypatch):
    out = tmp_path / "out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("BENCH_SUITE", "mem")
    monkeypatch.setenv("BENCH_REF_A", "main")
    monkeypatch.setenv("BENCH_REF_B", "")
    assert bench_ci.main(["plan"]) == 0
    lines = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
    matrix = json.loads(lines["matrix"])
    assert [entry["job"]["runs"][0]["suite"] for entry in matrix["include"]] == ["mem"]
    assert lines["ref_b"] == "" and lines["python"] == "3.12.16" and lines["max_jobs"] == "20"


def test_summary_has_a_line_per_bench_arm_and_tree_with_interpreter_and_os():
    ci = {"suite": "contingency", "bench": "A", "arm": "sleep200", "tree": "a", "ref": "main",
          "commit": "a3f1db10efad", "python": "CPython 3.12.16", "os": "Linux 6.8"}
    rows = [{"seed": 0, "evade": 1.0, "na": 0.0, "ci": ci}, {"seed": 1, "evade": 0.9, "na": 0.1, "ci": ci},
            {"error": "boom", "rc": 1, "missing_seeds": [2], "ci": ci}]
    table = bench_ci.summarize(rows)
    line = next(ln for ln in table.splitlines() if ln.startswith("| A |"))
    assert line == "| A | sleep200 | a | main | a3f1db10 | 2 | 1 | 0.95 | 0.9 | 0.05 | CPython 3.12.16 | Linux |"
