# QA — issue #116, fix 2: temporal chains with the same arithmetic

Russian: [issue-116-sleep-chains.ru.md](issue-116-sleep-chains.ru.md). Spec: [issue-116-sleep-chains.en.md](../specs/issue-116-sleep-chains.en.md). Baseline: `c23bb87` (main).

## Verdict

**PASS.** The chains are the same bit for bit, the colony trajectories are the same on every seed, and the function goes from 9–19 % of a 60-minute colony run on `c23bb87`, and from 4–11 % on the current `main`, to 0.5 % or less.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork (ubuntu-latest, CPython 3.12) on `d157022` with both fixes of #116 and part 1 of #15 | 2724 passed, 12 skipped; `main` has 2663 passed, 12 skipped |
| `tests/test_issue_116_sleep_chains.py` | 28 passed |
| Mutants of the new code | 23 of 23 caught |

The test keeps the function of `c23bb87` as the reference. Both versions get the same generated episodes and the same scripted clock over three nights (default, `max_len=9`, `max_recent=7`). After every call it compares the chains, their order, every bit of `net_affect` and `stability`, usage counts, `last_seen_sleep` and the time stamps. The episodes reach every branch: `feedback:` with a number, with text and with `nan`, another consequence, a committed reward, also not finite, a raw reward, also not a number, not finite or missing, the fallback to intensity, and empty signatures. Separate tests cover repeated episode objects, other window lengths and limits, an episode that raises, and that the signature of an episode is built once.

## 2. Speed and trajectory, 60 simulated minutes

The runs are in the fork, [run 51087078350](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51087078350), on GitHub-hosted runners. The bench is `tools/bench_issue_112_colony.py` of `main` with `--no-offset-cache` and `PYTHONHASHSEED=0`: 12 founders with a genome, the simulated clock, one run per job. A launcher outside the tree wraps the functions in wall timers. The runners have different processors, so whole-run times are not comparable; the tables give the seconds of the function and its share of its own run.

`_form_chains_from_recent` over the run:

| Interpreter | Seed | `main` | This change | Trajectory digest, both |
| --- | --- | --- | --- | --- |
| CPython 3.12.16 | 1 | 80.1 s (17.8 %) | 1.7 s (0.4 %) | `dea352488de193d9` |
| CPython 3.12.16 | 2 | 82.4 s (19.1 %) | 2.1 s (0.4 %) | `ba6337a1f626918a` |
| PyPy 3.12 v8.1.1 | 1 | 26.4 s (9.0 %) | 0.5 s (0.3 %) | `dea352488de193d9` |
| PyPy 3.12 v8.1.1 | 2 | 42.3 s (13.5 %) | 0.6 s (0.3 %) | `ba6337a1f626918a` |

388 calls on seed 1 and 407 on seed 2. CPython and PyPy give the same digest as well.

## 3. On the current `main` (`d157022`)

#134 was merged after this work started; it makes the colony sleep longer. The same 60-minute runs were repeated on `d157022`: `main` against a tree with both fixes of #116 and part 1 of #15 merged together ([run 51102989376](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51102989376)).

| Interpreter | Seed | `main` | Changes together | Trajectory digest, both |
| --- | --- | --- | --- | --- |
| CPython 3.12.16 | 1 | 44.2 s (10.8 %) | 1.4 s (0.4 %) | `f6a0b8d402c6b8ca` |
| CPython 3.12.16 | 2 | 82.0 s (10.7 %) | 1.3 s (0.3 %) | `b9012e828c12107e` |
| PyPy 3.12 v8.1.1 | 1 | 8.4 s (4.1 %) | 0.4 s (0.3 %) | `f6a0b8d402c6b8ca` |
| PyPy 3.12 v8.1.1 | 2 | 17.5 s (7.3 %) | 0.4 s (0.3 %) | `b9012e828c12107e` |

## 4. Not covered

- Runs longer than 60 simulated minutes.
- The extra pass with `max_len=9` did not run in these colonies; only the test covers it.
