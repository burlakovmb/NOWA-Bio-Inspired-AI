# Issue #124 — benches on GitHub-hosted runners

Russian: [issue-124-bench-workflow.ru.md](issue-124-bench-workflow.ru.md)

Branch `feat/issue-124-bench-workflow`. Baseline: `a3f1db1` (`main` at the time of the trial).

Workflow: `.github/workflows/benches.yml`. Helper: `tools/bench_ci.py`. Test: `tests/test_bench_ci.py`. Trial runs: [Docs/qa/issue-124-bench-workflow.en.md](../qa/issue-124-bench-workflow.en.md).

---

## 1. Problem

The benches of a PR ran only on the machine of whoever did the task, and their cost decided how much of a plan was run. The `tests` workflow runs `pytest` only. Phase 6 of #112 was cut from 104 colony runs to 48 for this reason.

The owner's decisions in #124: the workflow goes into the repository; it starts by hand and by a label on a PR that only the owner or a maintainer can set; it runs the short benches (A and B of #85 on 30 genomes, `bench_mem.py`) besides the colony bench, so the numbers of a PR can be reproduced in CI; PyPy is an option of the form as long as `src/` does not change for it; CPython 3.12 is the default, both interpreters are pinned to exact versions, and every result row records the interpreter version and the OS.

---

## 2. Solution

Nothing in `src/` changes. The `tests` workflow stays as it is. The bench scripts are called with their own command lines (2.3).

### 2.1 How it starts

- **By hand:** Actions → `benches` → Run workflow, or `gh workflow run benches.yml -f suite=colony -f ref_a=main -f ref_b=my-branch -f interpreter=pypy`. GitHub allows a manual start to anyone with write access, and only for a workflow file that is on the default branch.
- **By the `bench` label on a pull request:** the short benches run on the PR merged into its base (the merge commit GitHub makes for the PR, which the `tests` workflow also tests) and on the base it was merged into (the first parent of that commit). CPython, two runs per runner. So the difference between the two trees is the PR itself, even when the PR branch is behind `main`. To run again, remove the label and set it again. The label must exist in the repository (Issues → Labels → New label, name `bench`).

The label decides when the benches run; it does not limit what a PR can run. As for any `pull_request` workflow, the file comes from the PR, and a PR from a fork waits for the approval of its runs that the repository settings ask for. The workflow uses no repository secrets, only its own token, which is read-only (`permissions: contents: read`) and is not kept in any checkout (`persist-credentials: false`); it does not use `pull_request_target`. GitHub starts no `pull_request` run for a PR with a merge conflict ([events that trigger workflows](https://docs.github.com/actions/reference/events-that-trigger-workflows#pull_request)), so the label does nothing until the conflict is resolved.

Any other label also starts the workflow; its jobs are skipped, because the label is checked in the first job.

A fork gets the workflow when it syncs `main`. A contributor can start it in the fork, on the fork's own runners, and link the run in the PR.

### 2.2 Form fields

| Field | Default | Meaning |
|---|---|---|
| `suite` | `short` | `short` (= `contingency` and `mem`), `contingency`, `mem` or `colony` |
| `ref_a` | `main` | first tree: a branch, a tag, a short or full commit SHA of the repository the workflow runs in |
| `ref_b` | empty | second tree; empty runs only the first |
| `seeds` | suite default | `0-29`, `1,3,5`, `1-4,9`; a seed given twice is refused |
| `arms` | suite default | comma separated, see 2.3 |
| `minutes` | `180` | colony only: simulated minutes of one run |
| `runs_per_job` | `2` | runs side by side on one runner, 1 to 4 |
| `max_jobs` | `20` | jobs at once, 1 to 20 |
| `interpreter` | `cpython` | `cpython` = CPython 3.12.16, `pypy` = PyPy `pypy3.12-v8.1.1` |

The first job resolves each ref to its commit once, through the GitHub API (a full SHA too), and every job checks out that commit. A run that lasts hours therefore measures the same two commits even if `main` moves meanwhile, and so does a rerun of failed jobs. A ref that GitHub does not resolve to a commit stops the run there. The API also finds a commit of a fork of the repository by its SHA, and such a commit can be measured too.

`seeds` and `arms` apply to one suite, so they must be empty for `short`. The first job also refuses an unknown suite, arm or interpreter, an arm given twice, a number out of range or not finite, more than 256 jobs, and a plan or a job of more than 100 000 bytes (`collect` gets the plan and the `run` step its job in one environment variable), before any bench starts.

### 2.3 Suites

| Suite | One run calls | Arms (default first) | Default seeds |
|---|---|---|---|
| `contingency` | `tools/bench_issue_112.py --root <tree> contingency --bench A\|B --arm <arm> --seeds <seeds>`; benches A and B both | `sleep200`, `nosleep`, `sleep512`, `nosleep3x`, `sleep3x` | `0-29` |
| `mem` | `DRIFT=400 tools/bench_mem.py <tree> <arm> <seeds> 16000 x 15400` (the owner's bench as QA of #112 ran it) | `sleep`, `nosleep` | `0-5` |
| `colony` | `tools/bench_issue_112_colony.py --root <tree> --seed <seed> --minutes <minutes>` | `genome`, `no-genome` (adds `--no-genome`) | `1-8` |

Every run gets `PYTHONHASHSEED=0`, `BENCH_FAST=1` and `PYTHONDONTWRITEBYTECODE=1`; a local repeat of a row needs the same.

The bench scripts come from the commit the workflow runs on (for a label, the merge commit), and `--root` (the first argument of `bench_mem.py`) points them at the checkout of each tree. The colony bench imports `tools/bench_issue_28_colony.py` from the measured tree. A tree older than a bench script can lack what the script reads; compare trees on which the script works.

### 2.4 Jobs

1. **`plan`** turns the fields into jobs (`python tools/bench_ci.py plan`) and resolves the refs. A short bench gives one job per bench, arm and tree, and its seeds are split over the `runs_per_job` runs of that job. A colony run has one seed, and `runs_per_job` runs share a job. One run of the workflow holds at most 256 jobs (the matrix limit).
2. **`run`** (the matrix): checks out the two commits, installs the interpreter (`actions/setup-python`), starts the runs of the job side by side and copies every finished row to `rows.jsonl` within about 2 s after the bench prints it. A run that fails, ends without a row for one of its seeds or prints a broken row adds an `error` row and fails the job. A cancel or a step timeout stops the helper with a signal: it stops the runs that have not ended, keeps the rows they had printed and adds an `error` row for each. The artifact `rows-<job>` is uploaded even when the job fails; a job that fails before the helper starts leaves none, and `collect` reports its seeds as missing. The step stops at 345 minutes, the job at 358: GitHub's limit for one job is 6 hours.
3. **`collect`** joins the rows of all jobs into the artifact `bench-rows` (`all-rows.jsonl`) and writes one table per suite to the run summary: per bench, arm and tree the ref, every commit seen, the rows, the `error` rows, the seeds of the plan that have no row, the main numbers, the interpreter and the OS. `contingency`: mean and minimum `evade`, mean `na`. `mem`: mean `evade`, mean cortex patterns at the end, the highest maximum strength. `colony`: collapses (a sample with 3 animals or fewer), mean minimum population, mean deaths and births. `collect` fails when a seed of the plan has no row, when there is an `error` row or a broken line, or when there are no rows.

"Re-run failed jobs" reruns the failed and cancelled jobs; their new artifacts replace the old ones, and `collect` runs again on the rows of all jobs.

### 2.5 What a row carries

Every row is the bench's own JSON line plus `ci`: `python` (implementation and exact version), `pypy` (the PyPy version or `null`), `os` (system and kernel), `image` (the runner image and its version), `cpu`, `nproc`, `env` (the three variables of 2.3), `side_by_side`, `suite`, `bench`, `arm`, `tree` (`a` or `b`), `ref` as given, `commit` of the checked-out tree, `tag` and `wall_s`: seconds from the start of the job to the copy of the row, about 2 s after the bench printed it.

---

## 3. How to read the numbers

- **One interpreter version per comparison.** The trajectory of a run can depend on the interpreter version: PyPy 8.0.0 and 8.1.1 sum floats differently in the built-in `sum()`, and seed 8 of the colony on `main` went another way (#124). That is why both interpreters are pinned and every row records the version.
- **Runner numbers and local numbers are not mixed in one table.** A colony run with the simulated clock gave the same trajectory on a laptop and on a runner (#124), but bench B runs on the real clock and the sleep of the short benches is not bit-stable (QA of #112), so a comparison should run all its arms in one place.
- **Wall-clock times are not compared.** Runners have different processors (AMD EPYC 7763, 9V45, 9V74, Intel Xeon in the trial), so `wall_s` and the milliseconds of a bench are only rough.
- **The short benches are compared by their means over the seeds.** Single rows of one tree differ between two runs (QA of this issue, section 5).
- **A difference must exceed the spread of one tree.** Eight runs of one `src/` gave means of bench A from 0.9844 to 0.9845 and of bench B from 0.9845 to 0.9856, and seven runs a mean `evade` of `bench_mem.py` from 0.5889 to 0.5943 (QA, section 5). A smaller difference between two trees is not an effect of the change.

---

## 4. Limits

- A job runs for at most 6 hours, and the bench has no save in the middle of a run: a colony run must fit by itself. A run with genome founders and 180 simulated minutes took 43 to 215 minutes under PyPy, two per runner, in the trial of #124; the bench kept the overflow offsets itself then. Since #116 the bridge does it, so under PyPy a tree without that change is slower than these times (`sync_positions` is about 30 % of a 60-minute run): give it fewer minutes. Under CPython a run is about three times slower, so the slower seeds would not fit. Such a sweep needs `interpreter: pypy`. With `suite=colony` the other defaults (180 minutes, CPython) give such a sweep: choose `pypy` or fewer minutes.
- The free plan runs 20 jobs at once; a runner of a public repository has 4 vCPU. Two runs per runner is the default because it leaves room under the 6-hour limit: in the trial of #124 (founders without a genome) a runner finished 0.16 runs a minute with one or two runs and 0.20 with four, and four runs with a genome were not measured.
- The benches need no third-party packages: they import the standard library and the code of the repository (`src/`, and the colony demo for the colony bench), so the workflow installs nothing, under either interpreter. The colony window and the Tamagochi demo use `pygame` and are not part of the benches.

---

## 5. Tests

`tests/test_bench_ci.py`: the plan of the short suite on two trees (jobs, seed split, commands, names), the split of seeds over four runs and a single seed, the colony plan (one seed per run, packing into jobs, `--no-genome`, PyPy), the limit of exactly 256 jobs, refs resolved once (a full SHA too) and the API calls for a branch, a first parent, an answer that is not a commit and a failed call, characters git allows in a ref, the refusal of a plan too large for `collect`, seed parsing, refused fields (unknown suite, arm or interpreter, an empty or repeated arm, a repeated seed, `seeds` with `short`, an empty `ref_a`, a ref with a line break, numbers out of range, not numbers, not finite), the arms against `ARMS` of `tools/bench_issue_112.py`, the `plan` output for the workflow, the job runner on a stand-in bench (rows with `ci`, each failure of a run alone: a seed without a row, a non-zero exit, a broken line; the environment of the run and the commit in a complete job; a line copied only when complete; SIGINT and SIGTERM, each of which keeps the printed row, marks the unfinished run and restores the handlers; a stop that copies a row printed after the last copy and marks only the run that did not end), the summary (errors, missing seeds, every commit; the mem and colony numbers) and the exit code of `collect`, including a tree of the plan without rows and a broken last line.
