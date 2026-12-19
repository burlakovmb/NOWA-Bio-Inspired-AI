# Issue #124 — benches on GitHub-hosted runners

Russian: [issue-124-bench-workflow.ru.md](issue-124-bench-workflow.ru.md)

Branch `feat/issue-124-bench-workflow`. Baseline: `a3f1db1` (main).

Workflow: `.github/workflows/benches.yml`. Helper: `tools/bench_ci.py`. Test: `tests/test_bench_ci.py`. Trial numbers: [Docs/qa/issue-124-bench-workflow.en.md](../qa/issue-124-bench-workflow.en.md).

---

## 1. Problem

The benches of a PR ran only on the machine of whoever did the task, and their cost decided how much of a plan was run. The `tests` workflow runs `pytest` only. Phase 6 of #112 was cut from 104 colony runs to 48 for this reason.

The owner's decisions in #124: the workflow goes into the repository; it starts by hand and by a label on a PR that only the owner or a maintainer can set; it runs the short benches (A and B of #85 on 30 genomes, `bench_mem.py`) besides the colony bench, so the numbers of a PR can be reproduced in CI; PyPy is an option of the form as long as `src/` does not change for it; CPython 3.12 is the default, both interpreters are pinned to exact versions, and every result row records the interpreter version and the OS.

---

## 2. Solution

Nothing in `src/` changes. The `tests` workflow stays as it is. The bench scripts are called as they are.

### 2.1 How it starts

- **By hand:** Actions → `benches` → Run workflow, or `gh workflow run benches.yml -f suite=colony -f ref_a=main -f ref_b=my-branch`. GitHub allows a manual start to anyone with write access, and only for a workflow file that is on the default branch.
- **By the `bench` label on a pull request:** the short benches run on the PR base commit and on the PR head (`refs/pull/<n>/head`), CPython, two runs per runner. Only people with triage or write access can label a PR. To run again, remove the label and set it again. The label must exist in the repository (Issues → Labels → New label, name `bench`).

The run of a label has the rights of any `pull_request` run: a read-only token and no secrets. The workflow does not use `pull_request_target`.

A fork gets the workflow when it syncs `main`. A contributor can start it in the fork, on the fork's own runners, and link the run in the PR.

### 2.2 Form fields

| Field | Default | Meaning |
|---|---|---|
| `suite` | `short` | `short` (= `contingency` and `mem`), `contingency`, `mem` or `colony` |
| `ref_a` | `main` | first tree: a branch, tag or commit of the repository the workflow runs in |
| `ref_b` | empty | second tree; empty runs only the first |
| `seeds` | suite default | `0-29`, `1,3,5`, `1-4,9` |
| `arms` | suite default | comma separated, see 2.3 |
| `minutes` | `180` | colony only: simulated minutes of one run |
| `runs_per_job` | `2` | runs side by side on one runner, 1 to 4 |
| `max_jobs` | `20` | jobs at once, 1 to 20 |
| `interpreter` | `cpython` | `cpython` = CPython 3.12.16, `pypy` = PyPy `pypy3.12-v8.1.1` |

`seeds` and `arms` apply to one suite, so they must be empty for `short`. Wrong fields stop the run in the first job, before any bench starts.

### 2.3 Suites

| Suite | One run calls | Arms (default first) | Default seeds |
|---|---|---|---|
| `contingency` | `tools/bench_issue_112.py --root <tree> contingency --bench A\|B --arm <arm> --seeds <seeds>`; benches A and B both | `sleep200`, `nosleep`, `sleep512`, `nosleep3x`, `sleep3x` | `0-29` |
| `mem` | `DRIFT=400 tools/bench_mem.py <tree> <arm> <seeds> 16000 x 15400` (the owner's bench as QA of #112 ran it) | `sleep`, `nosleep` | `0-5` |
| `colony` | `tools/bench_issue_112_colony.py --root <tree> --seed <seed> --minutes <minutes>` | `genome`, `no-genome` (adds `--no-genome`) | `1-8` |

The bench scripts come from the commit the workflow runs on, `--root` (the first argument of `bench_mem.py`) points them at the checkout of `ref_a` or `ref_b`. A tree older than a bench script can lack what the script reads; compare trees on which the script works.

### 2.4 Jobs

1. **`plan`** turns the fields into jobs (`python tools/bench_ci.py plan`). A short bench gives one job per bench, arm and tree, and its seeds are split over the `runs_per_job` runs of that job. A colony run has one seed, and `runs_per_job` runs share a job. One run of the workflow holds at most 256 jobs (the matrix limit); more is refused with a message to split the seeds.
2. **`run`** (the matrix): checks out the trees, installs the interpreter (`actions/setup-python`), starts the runs of the job side by side and writes one row per seed to `rows.jsonl`. The artifact `rows-<job>` is uploaded even if the job fails or times out, with the rows that are finished. The step stops at 345 minutes, the job at 358: GitHub's limit for one job is 6 hours. A run that fails, or ends without a row for one of its seeds, adds an `error` row and fails the job.
3. **`collect`** joins the rows of all jobs into the artifact `bench-rows` (`all-rows.jsonl`) and writes one table per suite to the run summary: per bench, arm and tree the number of rows and errors, the main numbers, the interpreter and the OS. `contingency`: mean and minimum `evade`, mean `na`. `mem`: mean `evade`, mean cortex patterns at the end, the highest maximum strength. `colony`: collapses (a sample with 3 animals or fewer), mean minimum population, mean deaths and births.

A failed or cancelled job is rerun alone with "Re-run failed jobs"; `collect` then runs again on the rows of all jobs.

### 2.5 What a row carries

Every row is the bench's own JSON line plus `ci`: `python` (implementation and exact version), `pypy` (the PyPy version or `null`), `os`, `cpu`, `nproc`, `side_by_side`, `suite`, `bench`, `arm`, `tree` (`a` or `b`), `ref` as given, `commit` of the checked-out tree, `tag` and `wall_s`.

---

## 3. How to read the numbers

- **One interpreter version per comparison.** The trajectory of a run can depend on the interpreter version: PyPy 8.0.0 and 8.1.1 sum floats differently in the built-in `sum()`, and seed 8 of the colony on `main` went another way (#124). That is why both interpreters are pinned and every row records the version.
- **Runner numbers and local numbers are not mixed in one table.** The outcome of a simulation does not depend on the machine, but a comparison should run all its arms in one place.
- **Wall-clock times are not compared.** Runners have different processors (AMD EPYC 7763, 9V45, 9V74, Intel Xeon in the trial), so `wall_s` and the milliseconds of a bench are only rough.
- **The short benches with sleep are not bit-stable between two runs of one tree** (QA of #112); compare their means over the seeds.

---

## 4. Limits

- A job runs for at most 6 hours, and the bench has no save in the middle of a run: a colony run must fit by itself. A run with genome founders and 180 simulated minutes took 43 to 215 minutes under PyPy in the trial of #124; under CPython it is about three times slower, so the slower seeds do not fit. Such a sweep needs `interpreter: pypy`.
- The free plan runs 20 jobs at once; a runner has 4 vCPU, and two runs side by side give the best throughput.
- PyPy has no `pygame` and `numpy` builds; the benches do not need them, so the workflow installs nothing. The colony window and the Tamagochi demo stay on CPython.

---

## 5. Tests

`tests/test_bench_ci.py`: the plan of the short suite on two trees (jobs, seed split, commands), the colony plan (one seed per run, packing into jobs, `--no-genome`, PyPy), seed parsing, refused fields (unknown arm, `seeds` with `short`, empty `ref_a`, `runs_per_job` and `max_jobs` out of range, unknown interpreter, more than 256 jobs), the `plan` command's output for the workflow, and the summary line with interpreter and OS.
