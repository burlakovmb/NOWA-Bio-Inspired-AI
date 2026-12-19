# QA: issue #124 — benches on GitHub-hosted runners

Russian: [issue-124-bench-workflow.ru.md](issue-124-bench-workflow.ru.md)

Spec: [Docs/specs/issue-124-bench-workflow.en.md](../specs/issue-124-bench-workflow.en.md). Workflow commit: `be99380`. Date: 2026-12-19.

---

## 1. Summary

- **The workflow runs end to end in the fork** (`AleChief/NOWA-Bio-Inspired-AI`), from the plan to the joined table, for the short suite on two trees, for the colony under each interpreter, and by the `bench` label on a pull request.
- **The short benches reproduce the numbers of QA #112 on CPython 3.12.16.** Bench A 1× on `main` before #112 (`7a3b030`): mean `0.9891`, minimum `0.9588`, as in QA #112. On `main` now (`a3f1db1`): `0.9844 / 0.9449`; QA #112 has `0.9845 / 0.9449` for round 2, the difference being genome 26, which is not bit-stable. `bench_mem.py`: `256` cortex patterns on every seed and a maximum strength of `0.72`, as in QA #112, against `4 617` patterns on average (`4 278` to `4 864`) on `7a3b030`.
- **The colony gives the same trajectory under CPython and PyPy.** Seeds 1 and 2, 60 simulated minutes, with and without a genome: the same `digest`, deaths and births on all four runs. PyPy is 2.6 to 2.7 times faster on the same processor.
- **The label start compares the PR base with the PR head.** The rows record `ref` `a3f1db1…` for tree `a` and `refs/pull/2/head` (commit `be99380`) for tree `b`.
- **A short suite on two trees takes about 8 minutes** from the start to the table: 6 jobs at once, the longest 7.3 minutes (`bench_mem.py`).

---

## 2. Runs

All runs were on `ubuntu-latest` in the fork. The jobs, artifacts and tables are on the run pages.

| Run | Started by | Fields | Jobs | From start to table |
|---|---|---|---|---|
| [50475534727](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50475534727) | push, fields fixed in a trial commit | `suite=short`, `ref_a=7a3b030`, `ref_b=a3f1db1`, CPython | 6 + plan + collect | 7 min 43 s |
| [50475682771](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50475682771) | the same | `suite=colony`, `ref_a=a3f1db1`, `seeds=1-2`, `arms=genome,no-genome`, `minutes=60`, PyPy | 2 + plan + collect | 4 min 14 s |
| [50475687367](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50475687367) | the same | the same, CPython | 2 + plan + collect | 9 min 42 s |
| [50476193235](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50476193235) | the `bench` label on PR 2 of the fork | none (label defaults) | 6 + plan + collect | 7 min 41 s |

**How the fields were set.** A manual start (`workflow_dispatch`) is possible only for a workflow file on the default branch, so a fork branch cannot use the form. The first three runs used a trial copy of `benches.yml` in which a push to the trial branch starts the workflow and the `BENCH_*` values of the `plan` step are fixed strings instead of `inputs.*`. The rest of the file and `tools/bench_ci.py` are those of `be99380`. The label run used the workflow file of the PR as it is.

**The label run.** PR 2 of the fork goes from a branch with `be99380` into a branch equal to `a3f1db1`; it was opened only for this run and closed afterwards. Opening the PR did not start the workflow (it listens to `labeled` only); setting the `bench` label did.

---

## 3. Short benches against QA #112

CPython 3.12.16, Linux, two runs per runner, defaults of the suite.

| Bench | Tree | Runs | Mean | Minimum | QA #112 |
|---|---|---:|---:|---:|---|
| A 1× (`sleep200`), `evade` | `7a3b030` (`main` before #112) | 30 | 0.9891 | 0.9588 | `main`: 0.9891 / 0.9588 |
| A 1× (`sleep200`), `evade` | `a3f1db1` (`main` now) | 30 | 0.9844 | 0.9449 | round 2: 0.9845 / 0.9449 |
| B (`sleep200`), `evade` | `7a3b030` | 30 | 0.9898 | 0.9613 | 12 genomes only, not comparable |
| B (`sleep200`), `evade` | `a3f1db1` | 30 | 0.9845 | 0.9392 | 12 genomes only, not comparable |
| `bench_mem.py`, cortex patterns at the end | `7a3b030` | 6 | 4 616.8 | 4 278 | `main`: 4 686 (max 4 864) |
| `bench_mem.py`, cortex patterns at the end | `a3f1db1` | 6 | 256 | 256 | 256 on every seed |
| `bench_mem.py`, highest maximum strength | `7a3b030` / `a3f1db1` | 6 | 224.84 / 0.72 | — | 194.6 / 0.72 |

QA #112 ran bench B on 12 genomes; the suite runs it on 30, as bench A.

---

## 4. Colony: CPython against PyPy

Tree `a3f1db1`, 60 simulated minutes, two runs per runner.

| Founders | Seed | `digest` | Deaths | Births | Wall seconds, PyPy 3.12.15 (8.1.1) | Wall seconds, CPython 3.12.16 |
|---|---:|---|---:|---:|---:|---:|
| genome | 1 | `dea352488de193d9` | 0 | 40 | 210 (EPYC 9V74) | 546 (EPYC 9V74) |
| genome | 2 | `ba6337a1f626918a` | 0 | 32 | 200 (EPYC 9V74) | 544 (EPYC 9V74) |
| no genome | 1 | `a92899e1d415b356` | 4 | 17 | 110 (Xeon Platinum) | 218 (Xeon 6975P) |
| no genome | 2 | `a007379b1d1463ca` | 2 | 17 | 92 (Xeon Platinum) | 184 (Xeon 6975P) |

The `digest`, deaths and births are the same under both interpreters on all four runs. Every row carries the interpreter, its exact version, the PyPy version, the OS and the processor.

---

## 5. Repeatability between runs

The same tree ran three times: as tree `b` of the first run, and as trees `a` and `b` of the label run (`be99380` has the same `src/` as `a3f1db1`). Rows were compared per seed with the timing fields left out.

| Bench | Identical rows, label run `a` vs `b` | Identical rows, first run vs label run | Mean over the seeds in the three runs |
|---|---|---|---|
| A 1× | 28 of 30 (seeds 9 and 26 differ) | 30 of 30 | 0.9844, 0.9844, 0.9844 |
| B | 25 of 30 | 24 of 30 | 0.9845, 0.9854, 0.9850 |
| `bench_mem.py` | 0 of 6 | 0 of 6 | `evade` 0.5908, 0.5889, 0.5915; 256 patterns on every seed |

Bench B runs on the real clock, and the sleep of these benches is not bit-stable (QA #112), so single rows differ between runs of one tree. The means and the bounds hold. Compare the means over the seeds, as the spec says.

---

## 6. Not checked

- **The manual form itself.** It needs the workflow on the default branch; it was replaced by fixed values (section 2). The plan reads the form through the same `BENCH_*` variables, and `tests/test_bench_ci.py` covers the plan from those variables.
- **A label on a PR from another repository.** The trial PR had its head in the same repository. A PR from a fork has `refs/pull/<n>/head` in the base repository as well.
- **"Re-run failed jobs"** after a failed job: no job failed.
- **A colony sweep of 180 minutes through this workflow.** Its cost was measured in the earlier trial of #124 (72 runs with genome founders, PyPy, two per runner: 43 to 215 minutes each).
- **Refusals of the plan on GitHub.** Covered by the unit test only.
