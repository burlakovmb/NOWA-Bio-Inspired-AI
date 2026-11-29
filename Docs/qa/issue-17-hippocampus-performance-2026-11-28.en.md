# Issue #17 — hippocampus performance: implementation checks, 2026-11-28

Russian: [issue-17-hippocampus-performance-2026-11-28.ru.md](issue-17-hippocampus-performance-2026-11-28.ru.md)
Design: [issue-17-hippocampus-performance.en.md](../specs/issue-17-hippocampus-performance.en.md)

Checks run by the implementation owner. This is not the independent review. The base is `0e486e1384e872d1d8914e1664abedf0bd268cfb`, and the reference module is the git blob `a7600722d9e80a82f713c4e4846db2555e20032f` (`src/hippocampus.py`, SHA-256 of LF bytes `7fe07f06212f44153666c1ea752f86fd56a76be06c8efbe459fb77b1766b912c`). Environment: Windows 11, CPython 3.14.10, Intel Core i7-1165G7 (4 cores, 8 threads). Tests ran with `NOWA_STRICT_LEARNING=1` from `tests/conftest.py`.

## 1. Results

| Check | What ran | Outcome |
| --- | --- | --- |
| New tests, final bytes | `python -B -m pytest -q tests/test_issue17_hippocampus_differential.py tests/test_issue17_hippocampus_exactness.py` | 64 passed: 23 differential, among them the Agent/JSON subprocess run; 41 history-free |
| History-free tests on the reference | the same exactness file in a tree whose `src/hippocampus.py` is the pinned 0e486e1 module | 41 passed, so these tests describe the reference behaviour |
| Core suite | `python -B -m pytest -q tests` with the five colony files left out (`test_k01_colony_ablation.py`, `test_k01_need_consumption.py`, `test_k02_decide_act_learn.py`, `test_k03_habit_signature.py`, `test_qa_pr36_colony_core.py`) | 1006 passed, 4 skipped, 1 warning, exit 0, 210 s. The warning is the `RuntimeWarning` that `test_swarm_environment.py` provokes on purpose. That run covered every new test except the two legacy-state cases added afterwards (row 1 covers those). |
| Long differential | 6 configurations × 20 seeds × 400 operations | 120 streams and 48000 operations, all identical, including 549 exceptions (raised alike on both sides), 9082 evictions and 2861 save/reload or handoff operations |
| Large populations | n = 1000 and n = 5000, filled identically, then 400 mixed operations each with no mass pruning | All identical. Population stayed 999–1000 and 4998–5000. Clock calls 9889 = 9889 and 42571 = 42571. |
| Mutation check | 14 one-site mutants; streams of 1 seed × 120 operations plus targeted cases | in-process differential: 14 of 14 caught; history-free tests: 14 of 14 (both layers on the final test files); Agent/JSON run: 5 of 14. No layer fails on the unmodified candidate. |

Paired benchmark: CPython 3.14.10, Windows 11, i7-1165G7, 5 rounds × 20 steps, no competing workload. The ratio is reference median / candidate median. All rows had equal clock-call counts and equal output sizes.

| Workload | n | Output (median / max) | Operation | Reference median ms | Candidate median ms | Ratio of medians | Median paired ratio | Candidate p90 ms |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| overlap | 100 | 51 / 61 | activate | 0.211 | 0.192 | 1.10x | 1.10x | 0.211 |
| overlap | 100 | 51 / 61 | store_at_capacity | 0.240 | 0.195 | 1.23x | 1.22x | 0.658 |
| overlap | 1000 | 528 / 560 | activate | 2.573 | 2.372 | 1.08x | 1.10x | 2.510 |
| overlap | 1000 | 528 / 560 | store_at_capacity | 2.078 | 1.540 | 1.35x | 1.36x | 1.700 |
| overlap | 5000 | 2638 / 2744 | activate | 23.388 | 21.963 | 1.06x | 1.08x | 26.521 |
| overlap | 5000 | 2638 / 2744 | store_at_capacity | 20.576 | 15.655 | 1.31x | 1.30x | 20.006 |
| low_overlap | 100 | 1 / 4 | activate | 0.183 | 0.153 | 1.20x | 1.21x | 0.186 |
| low_overlap | 100 | 1 / 4 | store_at_capacity | 0.421 | 0.350 | 1.20x | 1.19x | 0.478 |
| low_overlap | 1000 | 11 / 19 | activate | 1.710 | 1.439 | 1.19x | 1.21x | 1.658 |
| low_overlap | 1000 | 11 / 19 | store_at_capacity | 3.239 | 2.554 | 1.27x | 1.31x | 3.115 |
| low_overlap | 5000 | 60 / 84 | activate | 8.299 | 6.987 | 1.19x | 1.15x | 7.954 |
| low_overlap | 5000 | 60 / 84 | store_at_capacity | 14.224 | 10.945 | 1.30x | 1.33x | 13.700 |
| all_match | 100 | 100 / 100 | activate | 0.395 | 0.368 | 1.07x | 1.07x | 0.379 |
| all_match | 100 | 100 / 100 | store_at_capacity | 0.309 | 0.255 | 1.21x | 1.21x | 0.280 |
| all_match | 1000 | 1000 / 1000 | activate | 4.578 | 4.269 | 1.07x | 1.07x | 4.591 |
| all_match | 1000 | 1000 / 1000 | store_at_capacity | 2.534 | 1.895 | 1.34x | 1.33x | 2.144 |
| all_match | 5000 | 5000 / 5000 | activate | 33.710 | 32.447 | 1.04x | 1.05x | 34.327 |
| all_match | 5000 | 5000 / 5000 | store_at_capacity | 19.419 | 15.474 | 1.25x | 1.26x | 16.564 |
| zero_overlap | 100 | 0 / 0 | activate | 0.223 | 0.146 | 1.53x | 1.58x | 0.158 |
| zero_overlap | 100 | 0 / 0 | store_at_capacity | 0.412 | 0.343 | 1.20x | 1.21x | 0.400 |
| zero_overlap | 100 | 0 / 0 | recall_signature | 0.632 | 0.617 | 1.02x | 1.03x | 0.656 |
| zero_overlap | 1000 | 0 / 0 | activate | 1.849 | 1.151 | 1.61x | 1.58x | 1.437 |
| zero_overlap | 1000 | 0 / 0 | store_at_capacity | 2.414 | 1.876 | 1.29x | 1.33x | 2.365 |
| zero_overlap | 1000 | 0 / 0 | recall_signature | 5.487 | 5.409 | 1.01x | 1.02x | 5.963 |
| zero_overlap | 5000 | 0 / 0 | activate | 11.380 | 7.435 | 1.53x | 1.56x | 8.222 |
| zero_overlap | 5000 | 0 / 0 | store_at_capacity | 13.778 | 10.812 | 1.27x | 1.29x | 13.161 |
| zero_overlap | 5000 | 0 / 0 | recall_signature | 28.176 | 27.749 | 1.02x | 1.02x | 29.430 |
| zero_exact_drive | 100 | 0 / 0 | activate | 0.428 | 0.350 | 1.22x | 1.23x | 0.367 |
| zero_exact_drive | 100 | 0 / 0 | store_at_capacity | 0.337 | 0.281 | 1.20x | 1.21x | 0.322 |
| zero_exact_drive | 100 | 0 / 0 | recall_signature | 0.510 | 0.506 | 1.01x | 1.01x | 0.532 |
| zero_exact_drive | 1000 | 0 / 0 | activate | 4.236 | 3.445 | 1.23x | 1.22x | 3.834 |
| zero_exact_drive | 1000 | 0 / 0 | store_at_capacity | 2.208 | 1.678 | 1.32x | 1.32x | 2.159 |
| zero_exact_drive | 1000 | 0 / 0 | recall_signature | 4.801 | 4.767 | 1.01x | 1.01x | 5.081 |
| zero_exact_drive | 5000 | 0 / 0 | activate | 25.243 | 20.408 | 1.24x | 1.22x | 30.088 |
| zero_exact_drive | 5000 | 0 / 0 | store_at_capacity | 14.461 | 11.749 | 1.23x | 1.28x | 19.034 |
| zero_exact_drive | 5000 | 0 / 0 | recall_signature | 27.798 | 27.481 | 1.01x | 1.01x | 39.854 |
| repeat_query | 100 | 57 / 63 | activate | 0.314 | 0.297 | 1.06x | 1.06x | 0.324 |
| repeat_query | 100 | 57 / 63 | store_at_capacity | 0.374 | 0.310 | 1.21x | 1.22x | 0.393 |
| repeat_query | 1000 | 525 / 528 | activate | 2.840 | 2.707 | 1.05x | 1.06x | 2.986 |
| repeat_query | 1000 | 525 / 528 | store_at_capacity | 2.696 | 2.059 | 1.31x | 1.30x | 2.367 |
| repeat_query | 5000 | 2673 / 2674 | activate | 14.613 | 13.986 | 1.04x | 1.06x | 16.767 |
| repeat_query | 5000 | 2673 / 2674 | store_at_capacity | 13.232 | 9.867 | 1.34x | 1.32x | 12.221 |
| decayed_protected | 100 | 53 / 67 | activate | 0.256 | 0.233 | 1.10x | 1.09x | 0.257 |
| decayed_protected | 100 | 53 / 67 | store_at_capacity | 0.284 | 0.234 | 1.22x | 1.21x | 0.266 |
| decayed_protected | 1000 | 530 / 573 | activate | 2.719 | 2.516 | 1.08x | 1.08x | 2.778 |
| decayed_protected | 1000 | 530 / 573 | store_at_capacity | 2.186 | 1.648 | 1.33x | 1.34x | 1.827 |
| decayed_protected | 5000 | 2642 / 2707 | activate | 15.078 | 14.020 | 1.08x | 1.07x | 15.053 |
| decayed_protected | 5000 | 2642 / 2707 | store_at_capacity | 12.254 | 9.090 | 1.35x | 1.33x | 10.077 |

Activation is 1.04–1.61x faster. The gain is smallest when the output is all n episodes or the same query repeats (1.04–1.06x) and largest with zero overlap. Store at capacity is 1.20–1.35x. `recall_signature`, whose code did not change, serves as a control at 1.01–1.02x. No row is slower. Per-call cost still grows linearly with n.

## 2. How equivalence was checked

- **In-process differential** (`tests/test_issue17_hippocampus_differential.py`).
  - The reference and the candidate each run in a private copy of `experience.py` with a private scripted clock.
  - Seeded streams use six configurations: capacity 6 to 40, novelty window 1 to 25, `max_features` 4 to 12, `cycle_length` 1, all-shared tokens, and exact drive `(1, 0, 1)`.
  - The streams mix the following operations:
    - store as `Path`, list, dict or str, including empty paths, long tokens, more than `max_features` features and a NaN intensity;
    - activate on a resident's tokens, a repeated query, an empty query, an unseen query and a random query;
    - reinforce, recall in four forms, `get_experience`, sleep candidates and statistics;
    - direct writes to energy, `reinforcement_count`, stability, `last_activated`, `episode_id`, trace weight and anchor;
    - restamp with and without a direct `_sync_novelty_cache()`, and a trace marked not stamped;
    - sleep-style filtering, appending an episode without an id, deletion, reversal, `clear()` and `signatures = []`;
    - parameter changes: novelty scale, similarity threshold (including 0.0, 0.19999999999999998, 0.2 and 1.0), capacity (overflow larger than 1), bias, prune threshold, half-life, decay rate and `top_k`;
    - save/reload (fresh or in place, decision state or legacy path) and saves handed between the versions;
    - frozen, ticking, jumping and reversed clocks.
  - After each operation the test compares, bit for bit: the result, every Experience and SignatureTrace slot including every cache, every hippocampus attribute, the evicted episodes and the clock-call count.
  - `id()` caches are compared as the position of the resident they point to.
- **Agent and JSON, in subprocesses.**
  - The setup is `PYTHONHASHSEED=0`, a scripted global clock and a fixed save timestamp.
  - A real `Agent` runs 100 steps with four `Agent.sleep()` calls and capacity 18, and saves through `AgentStorage` (JSON).
  - The two versions are compared on continue, on a double reload (save and reload at steps 50 and 75), and on loading each version's save in the other: actions and every decoded save must match.
  - The scenario seeds the noise generators of `affective_background` and `affective_space`. See §4.
- **History-free tests** (`tests/test_issue17_hippocampus_exactness.py`).
  - They need no history, so they run in CI.
  - They also pass on a tree whose `src/hippocampus.py` is the pinned reference, so they assert the reference behaviour rather than mirroring the new code.
- **Mutation check.**
  - One-site mutants of the candidate cover the inlined Jaccard, cache maintenance, the eviction skip, the anchor path, the clock-call count, both-empty Jaccard, mask stamping and the id count.
  - Each mutant is run against all three layers. A mutant counts as detected when a layer fails.
  - Two mutants were missed by short random streams (1 seed × 120 operations). Each now has a direct counterexample, in both layers:
    - `first_sync_skips_masks` is caught through a supported legacy state. Traces restored from main-era payloads (no scan caches, no bit tables) load unstamped. A store at capacity that follows with no recall must stamp them in its first sync. With the mutant, a different episode is evicted.
    - `feature_both_empty_not_one` changes the both-masks-zero branch of the inlined feature Jaccard in `activate`. Under the supported contract that branch cannot run:
      - `activate` reaches the loop only with a non-empty sanitized context;
      - `_bits_for` gives every new value the bit `1 << len(table)`, which is never 0;
      - saved tables are written and restored as those integers, and a load without tables starts empty and assigns fresh bits.

      The query mask is therefore never 0 and the mutant is equivalent for every state the module or its saves can produce. Two tests import a deliberately malformed table (every bit 0) and still catch it. They are outside the contract and show only that the inlined branch returns the 1.0 of `_mask_jaccard`.

## 3. Benchmark protocol

`tools/bench_hippocampus.py --reference <hippocampus_0e486e1.py>`.

- Both versions run in one process with private modules and clocks, and receive identical operations.
- Each step times one activation and one store at capacity on each side, alternating which side goes first, so turbo, throttling and background load fall on both alike.
- Filling the store is not timed.
- The clock advances 1e-4 s per call and 0.25 s per step, so decay runs on every call.
- Equal clock-call counts and equal output sizes are checked for every row.
- An earlier trial that ran the versions in separate processes, one after the other, measured a 20–35% gap even on unchanged code (`recall_signature`). That drift is why the final numbers are paired.

## 4. Findings outside the scope of #17

- **D-BASE-1, kept unchanged.** A resident `Experience` without `episode_id` (appended directly) makes a store at capacity raise `AttributeError` after the new episode has been appended. The next store then evicts two episodes. The candidate keeps this exactly, and tests pin it. Any fix would be a separate, approved behaviour change.
- **Unseeded noise.** `src/affective_background.py:47` and `src/affective_space.py:558` create `random.Random()` from the OS when no generator is passed. Two runs of the unmodified base with identical seeds and clock therefore differ in the affective background and the stability history. The Agent-level check seeds both generators. Nothing in `src/` was changed for this.
- **Process addresses in saves.** `nov_ids`, `_nov_arg` and `_nov_arg2` are saved as `id()` values in both versions. Saves of the same history are therefore not byte-identical across processes. They are identical after mapping those values to trace positions.

## 5. Remaining linear work and risks

- Decay, the alignment walk, `_ensure_masks`, the id count, the slide loop and the eviction scan still visit every trace on each call. A full novelty recompute after invalidation is O(25·n).
- All-match activation returns n episodes.
- `recall_signature`, `reinforce`, `get_candidates_for_sleep`, `get_statistics` and `_feature_frequency` are unchanged. Agent calls `recall_signature` whenever activation is empty.
- Speedups depend on CPython. On 3.14 a `zip` positional loop was slower than indexing and was not kept. Python 3.12, as used in CI, was not timed.
- The differential tests skip where the reference blob is missing (shallow CI clones). The oracle-free tests still run there.
