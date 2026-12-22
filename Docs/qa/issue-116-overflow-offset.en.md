# QA — issue #116, fix 1: the colony bridge keeps the overflow offsets

Russian: [issue-116-overflow-offset.ru.md](issue-116-overflow-offset.ru.md). Spec: [issue-116-overflow-offset.en.md](../specs/issue-116-overflow-offset.en.md). Baseline: `c23bb87` (main).

## Verdict

**PASS.** The colony trajectories are the same on every seed. Under PyPy `sync_positions` goes from 27 % of a 60-minute run (33–35 % on the current `main`) to 2–3 %; under CPython it was not hot and its share hardly changes.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork (ubuntu-latest, CPython 3.12) on `d157022` with both fixes of #116 and part 1 of #15 | 2724 passed, 12 skipped; `main` has 2663 passed, 12 skipped |
| New tests in `test_colony_swarm_bridge.py` | 2 passed |
| Mutants of the new code | 6 of 6 caught |

The first test compares the kept offsets with a fresh generator for two animals, two zones and two indices. The second one places 3 animals more than a zone has fixed places: a repeated sync builds no generator and moves nobody, and removing an animal drops its offsets and only its own.

## 2. Speed and trajectory, 60 simulated minutes

The runs are in the fork, [run 51087078350](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51087078350), on GitHub-hosted runners. The bench is `tools/bench_issue_112_colony.py` of `main` with `--no-offset-cache` and `PYTHONHASHSEED=0`: 12 founders with a genome, the simulated clock, one run per job. A launcher outside the tree wraps the functions in wall timers. The runners have different processors, so whole-run times are not comparable; the tables give the seconds of the function and its share of its own run.

`sync_positions` over the run:

| Interpreter | Seed | `main` | This change | Trajectory digest, both |
| --- | --- | --- | --- | --- |
| CPython 3.12.16 | 1 | 17.3 s (3.8 %) | 23.8 s (3.5 %) | `dea352488de193d9` |
| CPython 3.12.16 | 2 | 16.5 s (3.8 %) | 12.3 s (3.3 %) | `ba6337a1f626918a` |
| PyPy 3.12 v8.1.1 | 1 | 78.9 s (27.0 %) | 3.9 s (2.1 %) | `dea352488de193d9` |
| PyPy 3.12 v8.1.1 | 2 | 85.7 s (27.3 %) | 2.6 s (2.1 %) | `ba6337a1f626918a` |

## 3. On the current `main` (`d157022`)

#134 was merged after this work started; it makes the colony sleep longer. The same 60-minute runs were repeated on `d157022`: `main` against a tree with both fixes of #116 and part 1 of #15 merged together ([run 51102989376](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51102989376)).

| Interpreter | Seed | `main` | Changes together | Trajectory digest, both |
| --- | --- | --- | --- | --- |
| CPython 3.12.16 | 1 | 16.3 s (4.0 %) | 15.1 s (3.9 %) | `f6a0b8d402c6b8ca` |
| CPython 3.12.16 | 2 | 31.1 s (4.1 %) | 15.6 s (3.7 %) | `b9012e828c12107e` |
| PyPy 3.12 v8.1.1 | 1 | 67.9 s (32.9 %) | 3.8 s (2.4 %) | `f6a0b8d402c6b8ca` |
| PyPy 3.12 v8.1.1 | 2 | 83.7 s (35.1 %) | 3.5 s (2.5 %) | `b9012e828c12107e` |

## 4. Not covered

- Runs longer than 60 simulated minutes.
- The colony window: it has its own offsets, which this change does not touch.
