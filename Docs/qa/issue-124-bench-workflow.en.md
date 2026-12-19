# QA: issue #124 — benches on GitHub-hosted runners

Russian: [issue-124-bench-workflow.ru.md](issue-124-bench-workflow.ru.md)

Spec: [Docs/specs/issue-124-bench-workflow.en.md](../specs/issue-124-bench-workflow.en.md). Date: 2026-12-19.

---

## 1. Summary

- **The workflow runs end to end in the fork** (`AleChief/NOWA-Bio-Inspired-AI`), from the plan to the joined table: the short suite on two trees, the colony under each interpreter, the `bench` label on a pull request, a cancel, a step timeout and "Re-run failed jobs".
- **The short benches reproduce the numbers of QA #112 on CPython 3.12.16.** Bench A 1× on `main` before #112 (`7a3b030`): mean `0.9891`, minimum `0.9588`, as in QA #112. On `main` at the time of the trial (`a3f1db1`): mean `0.9844` in seven runs out of eight and `0.9845` in one, minimum `0.9449` in all eight; QA #112 has `0.9845 / 0.9449` for round 2. `bench_mem.py` on `a3f1db1`: `256` cortex patterns on every seed, as in QA #112, against `4 616.8` on average (`4 278` to `4 864`) on `7a3b030`, where QA #112 has `4 686` (max `4 864`): the old `main` is not bit-stable on this bench.
- **The colony gives the same trajectory under CPython and PyPy.** Seeds 1 and 2, 60 simulated minutes, with and without a genome: the same `digest`, deaths and births on all four runs. With genome founders on the same processor (EPYC 9V74) PyPy took 200–210 s against 544–546 s under CPython.
- **Refs are pinned to commits once.** A branch name and a short SHA resolved to full commits in the plan, and every job checked out those.
- **The label compares the PR with its base.** Tree `a` was the first parent of the PR merge commit (`a3f1db1`), tree `b` the merge commit.
- **A stopped job leaves a trace.** A cancel and a step timeout each kept the rows printed so far (4 to 8 of 30 seeds per job) and added an `error` row for each run that had not ended; `collect` listed the missing seeds and failed. "Re-run failed jobs" after the cancel computed the two jobs again, and `collect` passed with all 30 seeds.
- **A short suite on two trees takes 7 min 41 s to 9 min 56 s** from the start of the plan to the table; `bench_mem.py` is the longest job (6 to 9.5 minutes).

---

## 2. Runs

All runs were on `ubuntu-latest` in the fork. The jobs, artifacts and tables are on the run pages. "Workflow" is the commit of `benches.yml` and `tools/bench_ci.py` the run used.

| Run | Workflow | Started by | Fields | Result |
|---|---|---|---|---|
| [50475534727](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50475534727) | `be99380` | push, fields fixed in a trial commit | `suite=short`, `ref_a`, `ref_b` = full SHAs of `7a3b030` and `a3f1db1`, CPython | 6 jobs, 7 min 43 s |
| [50475682771](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50475682771) | `be99380` | the same | `suite=colony`, `ref_a` = full SHA of `a3f1db1`, `seeds=1-2`, `arms=genome,no-genome`, `minutes=60`, PyPy | 2 jobs, 4 min 14 s |
| [50475687367](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50475687367) | `be99380` | the same | the same, CPython | 2 jobs, 9 min 42 s |
| [50476193235](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50476193235) | `be99380` | the `bench` label on PR 2 of the fork | label defaults (then base SHA and PR head) | 6 jobs, 7 min 41 s |
| [50478786468](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50478786468) | `7f59283` | push, fields fixed | `suite=colony`, `ref_a=feat/issue-124-bench-workflow`, `ref_b=7a3b030`, `seeds=1-2`, `arms=no-genome`, `minutes=60`, `runs_per_job=1`, PyPy | cancelled after about a minute of benches, then "Re-run failed jobs" |
| [50479387417](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50479387417) | `2e082fe` | push, fields fixed | `suite=colony`, `ref_a=a3f1db1`, `seeds=1-2`, `minutes=60`, PyPy | cancelled during the benches |
| [50479425538](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50479425538) | `2e082fe` | the `bench` label on PR 3 of the fork | label defaults | 6 jobs, 9 min 56 s |
| [50482364507](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50482364507) | `9257e68` | push, fields fixed | `suite=contingency`, `ref_a=a3f1db1`, `arms=sleep200`, `runs_per_job=1`, CPython | cancelled after about a minute of benches, then "Re-run failed jobs" |
| [50483539680](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50483539680) | `20d9779` | push, fields fixed, the step limit set to 1 minute | the same | the step timed out |
| [50485014485](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/50485014485) | `e6b8b5c` | the `bench` label on PR 3 of the fork | label defaults | 6 jobs, 8 min 46 s |

Times are from the start of the `plan` job to the end of `collect`; the run page also counts the queue before `plan`.

**How the fields were set.** A manual start (`workflow_dispatch`) needs the workflow file on the default branch, and the fork's default branch was not changed for the trial. The push runs used a trial copy of `benches.yml` in which a push to the trial branch starts the workflow and the `BENCH_*` values of the `plan` step are fixed strings instead of `inputs.*`; the rest of the file and `tools/bench_ci.py` are those of the named commit. The label runs used the workflow file of the PR as it is.

**The label runs.** PR 2 and PR 3 of the fork go from a branch with the workflow into a branch equal to `a3f1db1`; each was opened only for its run and closed afterwards. Opening a PR did not start the workflow (it listens to `labeled` only); setting the `bench` label did. Sections 3 and 4 and the row comparison of section 5 are from the runs on `be99380`; the later commits change how refs are resolved and how rows are kept, not the bench commands.

---

## 3. Short benches against QA #112

CPython 3.12.16, Linux, two runs per runner, defaults of the suite. Run 50475534727.

| Bench | Tree | Runs | Mean | Minimum | QA #112 |
|---|---|---:|---:|---:|---|
| A 1× (`sleep200`), `evade` | `7a3b030` (`main` before #112) | 30 | 0.9891 | 0.9588 | `main`: 0.9891 / 0.9588 |
| A 1× (`sleep200`), `evade` | `a3f1db1` (`main` at the time of the trial) | 30 | 0.9844 | 0.9449 | round 2: 0.9845 / 0.9449 |
| B (`sleep200`), `evade` | `7a3b030` | 30 | 0.9898 | 0.9613 | 12 genomes only, not comparable |
| B (`sleep200`), `evade` | `a3f1db1` | 30 | 0.9845 | 0.9392 | 12 genomes only, not comparable |
| `bench_mem.py`, cortex patterns at the end | `7a3b030` | 6 | 4 616.8 | 4 278 | `main`: 4 686 (max 4 864) |
| `bench_mem.py`, cortex patterns at the end | `a3f1db1` | 6 | 256 | 256 | 256 on every seed |
| `bench_mem.py`, highest maximum strength | `7a3b030` / `a3f1db1` | 6 | 224.84 / 0.72 | — | 194.6 / 0.72 |

QA #112 ran bench B on 12 genomes; the suite runs it on 30, as bench A.

---

## 4. Colony: CPython against PyPy

Tree `a3f1db1`, 60 simulated minutes, two runs per runner. Runs 50475682771 and 50475687367.

| Founders | Seed | `digest` | Deaths | Births | Wall seconds, PyPy 3.12.15 (8.1.1) | Wall seconds, CPython 3.12.16 |
|---|---:|---|---:|---:|---:|---:|
| genome | 1 | `dea352488de193d9` | 0 | 40 | 210 (EPYC 9V74) | 546 (EPYC 9V74) |
| genome | 2 | `ba6337a1f626918a` | 0 | 32 | 200 (EPYC 9V74) | 544 (EPYC 9V74) |
| no genome | 1 | `a92899e1d415b356` | 4 | 17 | 110 (Xeon Platinum) | 218 (Xeon 6975P) |
| no genome | 2 | `a007379b1d1463ca` | 2 | 17 | 92 (Xeon Platinum) | 184 (Xeon 6975P) |

The `digest`, deaths and births are the same under both interpreters on all four runs. The genome-less pairs ran on different processors, so their times are not a speed ratio. Every row carries the interpreter, its exact version, the PyPy version, the OS and the processor.

---

## 5. Repeatability between runs

The `src/` of `a3f1db1` ran seven times with the short suite: tree `b` of 50475534727, trees `a` and `b` of 50476193235 (`be99380` has the same `src/`), of 50479425538 and of 50485014485; benches A and B ran an eighth time in attempt 2 of 50482364507. Rows of the first three were compared per seed with the timing fields left out.

| Bench | Identical rows, 50476193235 `a` vs `b` | Identical rows, 50475534727 vs 50476193235 `a` | Mean over the seeds, every run |
|---|---|---|---|
| A 1× | 28 of 30 (seeds 9 and 26 differ) | 30 of 30 | 0.9844 in seven, 0.9845 in tree `b` of 50485014485 |
| B | 25 of 30 | 24 of 30 | 0.9845, 0.9854, 0.9850, 0.9856, 0.9847, 0.9854, 0.9850, 0.9847 |
| `bench_mem.py` | 0 of 6 | 0 of 6 | `evade` 0.5889 to 0.5943; 256 patterns on every seed; highest strength 0.70 to 0.74 |

Bench B runs on the real clock, and the sleep of these benches is not bit-stable (QA #112), so single rows differ between runs of one tree. The means vary much less: by 0.0001 for bench A, by 0.0011 for bench B, by 0.0054 for the `evade` of `bench_mem.py`. The spec takes this spread as the least difference worth reading.

---

## 6. Refs, a stopped job and a rerun

**Refs.** In 50478786468 the plan printed `feat/issue-124-bench-workflow = 7f59283d…` and `7a3b030 = 7a3b03048a2f…`, and the rows carry these commits. In 50479425538 the plan printed `dd849d70…^1 = a3f1db10…` for tree `a` and the merge commit `dd849d70…` for tree `b`; in 50485014485 (workflow `e6b8b5c`, where a full SHA also goes through the API) `c00402f3…^1 = a3f1db10…` and `c00402f3… = c00402f3…`.

**A cancel without the signal reaching the helper** (50478786468, attempt 1, workflow `7f59283`). The run was cancelled after about a minute of benches. One run had printed its row; the other three printed nothing and wrote no `error` row, because the step started the helper through the shell and the stop signal stopped only the shell. `collect` still showed it: tree `a` 1 row, seed 1 missing; tree `b` 0 rows, seeds 1–2 missing; `collect` failed. The workflow now starts the helper with `exec` (`2e082fe`).

**A cancel with `exec`** (50479387417, workflow `2e082fe`). Cancelled during the two benches of the job: the artifact has an `error` row for each of the two runs ("stopped by signal"), and `collect` showed 0 rows, 2 errors, seeds 1–2 missing, and failed.

**A cancel on the final job runner** (50482364507, attempt 1, workflow `9257e68`, where a signal only asks the job loop to stop the runs). Cancelled about a minute into the benches: bench A had printed 4 rows and bench B 5; both were kept, each job added an `error` row ("stopped by signal"), and `collect` showed seeds 4–29 and 5–29 missing and failed. Attempt 2 ("Re-run failed jobs") computed both jobs again: 30 rows each, every row with `wall_s`, no seed missing, `collect` passed; bench A gave 0.9844 / 0.9449 again.

**A step timeout** (50483539680, workflow `20d9779`, the step limit cut to 1 minute in the trial copy). GitHub stopped the step after 1 minute; the helper kept 5 and 8 rows and added an `error` row per job, as after a cancel, and `collect` failed with seeds 5–29 and 8–29 missing.

**"Re-run failed jobs"** (50478786468, attempt 2). All four jobs of attempt 1 had ended as cancelled (the one with a row too), so all four ran again. Their artifacts replaced those of attempt 1 (one row per seed, no duplicates), and `collect` passed: tree `a` 2 rows (deaths 3.0 and births 17.0 on average, as in section 4), tree `b` 2 rows, no seed missing.

---

## 7. Not checked

- **The manual form itself.** It needs the workflow on the default branch; it was replaced by fixed values (section 2). The plan reads the form through the same `BENCH_*` variables, and `tests/test_bench_ci.py` covers the plan from those variables.
- **A label on a PR from another repository.** The trial PRs had their head in the same repository. The label run checks out the merge commit and its first parent, which are in the base repository for a PR from a fork as well.
- **A rerun that keeps a finished job.** In the trial every job of the attempt had been cancelled.
- **Refusals of the plan on GitHub.** Covered by the unit tests of the plan and of the `plan` command only.
