# QA — issue #116: repeated work in the colony's pair loops

Russian: [issue-116-pair-loops.ru.md](issue-116-pair-loops.ru.md). Spec: [issue-116-pair-loops.en.md](../specs/issue-116-pair-loops.en.md). Baseline: `0a64000` (main).

## Verdict

**PASS.** The colony trajectories are the same on every seed and under both interpreters. The four functions take 6–8 % of a 60-minute run less under CPython and 6–11 % less under PyPy.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork (ubuntu-latest, CPython 3.12) | 2918 passed, 12 skipped |
| New tests | 10 passed |
| Mutants of the new code | 19 of 19 caught |

What the new tests check:

- **Position sync** (`test_colony_swarm_bridge.py`): a settled colony is not moved again, and who sleeps is still read; the pass runs again after a change of zone, a death, a birth, a move from outside and a refused attempt; an animal that left and came back is listed in its zone.
- **Decay** (`test_knowledge.py`): 4000 steps of different length give the same bits as the rule written out.
- **Loading** (`test_storage.py`): hearsay is loaded oldest first, an item whose time is NaN is dropped.
- **Perception and turn order** (`test_issue_28_zone_matrix.py`): 40 random colonies against the rules written out, with horizons of 0, 1 and 2 steps, a zone off the map and known animals past the horizon.

## 2. Speed and trajectory, 60 simulated minutes

The runs are in the fork, [run 51742453318](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51742453318), on GitHub-hosted runners. The bench is `tools/bench_issue_112_colony.py` with `PYTHONHASHSEED=0`: 12 founders with a genome, the simulated clock. `main` and this change ran one after the other on the same runner; a launcher outside the tree wraps the functions in wall timers. The digest covers the zone and the action of every animal on every tick.

Four functions together:

| Interpreter | Seed | Animals at the end | Run on `main` | `main` → this change | Gain, share of the run | Digest, both |
| --- | --- | --- | --- | --- | --- | --- |
| CPython 3.12.16 | 1 | 30 | 306.8 s | 56.6 → 37.8 s | 6.1 % | `a2ff6a4871627937` |
| CPython 3.12.16 | 2 | 40 | 415.5 s | 84.8 → 57.5 s | 6.6 % | `f6825e2445bc34d2` |
| CPython 3.12.16 | 5 | 41 | 591.0 s | 129.7 → 83.6 s | 7.8 % | `857867143b8ba181` |
| PyPy 3.12 v8.1.1 | 1 | 30 | 75.0 s | 13.6 → 8.9 s | 6.2 % | `a2ff6a4871627937` |
| PyPy 3.12 v8.1.1 | 2 | 40 | 102.1 s | 22.9 → 11.5 s | 11.2 % | `f6825e2445bc34d2` |
| PyPy 3.12 v8.1.1 | 5 | 41 | 126.7 s | 29.0 → 17.3 s | 9.2 % | `857867143b8ba181` |

By function, seconds (`_age_step` contains `KnownAgent.decay`, `_perceive` contains `_perception_candidates`):

| Function | CPython, seed 1 | seed 2 | seed 5 | PyPy, seed 1 | seed 2 | seed 5 |
| --- | --- | --- | --- | --- | --- | --- |
| `sync_positions` | 11.0 → 3.3 | 15.5 → 5.9 | 22.8 → 9.4 | 1.6 → 1.0 | 2.3 → 1.4 | 2.8 → 1.9 |
| `_age_step` | 27.0 → 18.6 | 41.1 → 27.8 | 64.3 → 38.7 | 5.4 → 2.4 | 10.8 → 2.9 | 13.7 → 4.6 |
| `_perceive` | 16.2 → 14.7 | 24.9 → 22.2 | 38.1 → 33.1 | 5.2 → 4.9 | 7.8 → 6.2 | 10.2 → 9.4 |
| `_turn_order` | 2.4 → 1.2 | 3.3 → 1.7 | 4.5 → 2.3 | 1.4 → 0.7 | 1.9 → 1.0 | 2.4 → 1.4 |

A first version kept the two decay factors in `functools.lru_cache`. Under PyPy that is slower than working them out again (about 250 ns against 50–200 ns per call), so they are passed in.

## 3. Not covered

- Runs longer than 60 simulated minutes. Hearsay expires after 3600 s, so these runs do not reach that branch; the decay test does.
- The colony window.
- A save whose clock was lost while its hearsay kept later times: hearsay may stay longer than before (spec, section 3).
