# QA — issue #112: cortical memory forgets what is unused

Russian: [issue-112-cortical-forgetting.ru.md](issue-112-cortical-forgetting.ru.md)

Branch: `fix/issue-112-cortical-forgetting`. Base: `origin/main` `44000ab` (#106 merged); from the review of PR #118 on, `7a3b030`. Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/112. Spec: [issue-112-cortical-forgetting.en.md](../specs/issue-112-cortical-forgetting.en.md).

Machine: Windows 11, Python 3.12.10, pytest 9.2.0. Benches ran at most 6 at a time at below-normal priority. Round 2 (after the review of PR #118) ran on the 6 efficiency cores of the same machine, round 1 without pinning, so times compare only inside a round.

## Verdict

**Round 2: the head after the review of PR #118, on `main` `7a3b030`.**

- **Colony, 180 minutes, 8 seeds (criteria 2 and 5, gate G6).** No run collapses on either tree: the minimum is 12 animals on every seed, and every death is of old age. No difference from `main` in deaths, births, stress, food or the final population is detected at 8 seeds (section 7). No animal holds more than `128` cortical patterns (`main`: up to `1 290`).
- **Bench A 1× does not meet criterion 4 with the start of 0.5 (stop criterion S2).** Mean `0.9845` against `0.9891` on `main`, `11/30` genomes worse with sleep against `10/30`. With `initial_strength = 1.0` the head equals `main` on each of the 30 genomes. Bench A 3× (`0.9970` against `0.9972`) and bench B (`12/12`) hold (section 3).
- **Capacity still does most of the removing after the dopamine change:** `98.8 %` of removals in the shifting world and `100 %` in a repeat (sections 5 and 7) and `94.5–96.2 %` in the colony (section 7). In the colony it evicts idle patterns: `97.6 %` of the evicted had passed the grace of 3 nights, and `82.2 %` were never matched by a waking context. The two local variants of the review do not change this in the shifting world (`98.9 %` and `100.0 %`, section 7).
- **Without a genome the colony declines on `main` as well, and the head eats more there** (section 7): the prototype collapses of the issue do not point at the forgetting rules.
- **Bounded cortex and values (criteria 1 and 3)** hold as in round 1: `256` patterns on every seed of `bench_mem.py` against `4 686` (max `4 864`) on `main`, and the maximum strength `0.72` against `194.6` (section 4).
- **Reversal (gate G3)**: the forage share in danger at night 26 is `0.701` against `0.546` on `main`, and both trees are at `0.94` by night 28 (section 6).
- **A colony night is a consolidation slice** (known limitation, accepted in the review): `4.3 %` of the runs of nights between two waking matches of a cortex are 5 nights or longer, long enough for a pattern matched before the run to pass the grace (section 7).
- **The start of 0.5 also changes the issue 96 golden slice of the Virtual company demo:** 3 choices of the buyer of 110 in two of the five fixtures, with the same totals. The two fixtures are recaptured by the owner's decision (section 2).
- **Not run:** the two local variants in the colony, each mechanism alone, the colony capacities 192 and 256 (section 8).

**Round 1 (`0149d1b`, base `44000ab`, start 0.8, 6 seeds), kept for the record.**

- **Colony, 180 minutes, 6 seeds (criteria 2 and 5).** No run collapses on either tree: the minimum is 12 animals on every seed. Deaths, births, stress, food and the final population are not distinguishable from `main` at 6 seeds (section 7). No animal holds more than `128` cortical patterns (`main`: up to `1 224`), and the never-activated share at 180 minutes is `0.49–0.54` against `0.67–0.69`. Without a genome, `main` itself falls to 3 animals on one seed of 6.

- **Bounded cortex in the shifting world (criterion 1).** On the owner's bench `tools/bench_mem.py` (10 places, places move every 400 steps, 6 seeds, night 80) the cortex holds `256` patterns on every seed, against `4 689` (max `4 869`) on `main`. Never-activated patterns: `120` against `2 353`.
- **Bounded values (criterion 3).** After every sampled night `strength <= 1.0` and `pos + neg <= 20` on every bench and seed of `bench_issue_112.py` (on `main` the strength reaches `2 684` and the evidence `2 619` in its standard world). `bench_mem.py` records only the maximum strength: `1.0` against `242.4` on `main`.
- **Benches not worse than #106 (criterion 4)** with `initial_strength = 0.8`: bench A 1× mean `0.9901` (`main` `0.9891`), `9/30` genomes worse with sleep (`10/30`); bench A 3× `0.9979` (`0.9972`), `0/30` worse (`1/30`); bench B `12/12` at `>= 0.94`. The value 0.5 of the issue failed this criterion (section 3). Bench A 1× with a sleep every 512 decisions, which the criterion does not name, is slightly worse than on `main`: `0.9847` against `0.9867`, `11/30` genomes worse against `9/30`.
- **Reversal (gate G3)** is faster than on `main`: forage share in danger at nights 26 / 28 `0.681 / 0.965` against `0.546 / 0.943`.
- **A colony night is a consolidation slice.** The colony calls `deep_sleep` every 900 s of sleep, and animals wake to drink or eat, so 1–3 calls come in a row without a waking step (a 60-minute probe with 4 founders: mean 1.55, at most 3). A pattern used every waking period stays inside the 3-night grace. A rule "one night per sleep bout" (`6959c45`) was dropped in `0149d1b`: Tamagochi and the Virtual company onboarding record experience without `Agent.step`, and their night froze after the first sleep.
- **Capacity does all the removing in the shifting world**: `100 %` of removals there are evictions (section 5). One cause is the sleep dopamine boost of `main`, which multiplies every pattern, used or not, and cancels most of the disuse decay. This is the input for Phase 6, which has not been run (section 8).

---

## 1. Trees and harness

| Tree | Commit | What it adds |
| --- | --- | --- |
| `main` | `44000ab` | base, with the bench scripts of `9642a0a` |
| Phase 1 | `41df8ee` | night stamp, each episode counted once per night |
| Phase 2 | `87e64ef` | strength cap 1.0, new pattern at 0.5 |
| Phase 3 | `bf46a1c` | evidence cap 20 with rescale |
| Phase 4 | `113e87a` | disuse decay and pruning |
| Phase 5 | `ef6115c` | capacity eviction |
| Final | `0149d1b` | all phases, the reactivation record saved, `initial_strength = 0.8` (`2e42436`), strengths from older saves capped |
| `main`, round 2 | `7a3b030` | the base after the review of PR #118, with the bench scripts of the branch |
| Round 2 | `3650fa4` | the review of PR #118: `initial_strength = 0.5`, the sleep dopamine boost only for the patterns reactivated that night, an empty waking context marks nothing, an epigenome blend keeps the stamp |

In the tables below, `main` and "Final" are round 1 (base `44000ab`, start 0.8). The rows "`main`, round 2" and "Round 2" are the current head on the current base.

The commits between Phase 5 and the final tree (`9d4e58f`, `f07282f`, `0bf245a`) change the waking guard of `close_night`, save and load, and the `patterns_consolidated` count. The 0.8 row of the tuning below ran on `c3fdaef` with `--cortex initial_strength=0.8` and reads `0.9902`, the final tree `0.9901`. They differ in genome 26 only, and that genome is not bit-stable between runs of one tree: three runs of `2e42436` ended with 36, 39 and 40 patterns. After `2e42436` the code changes only by the cap of strengths from older saves at the end of the night and the cleanup of a failed sleep (`6959c45`–`0149d1b`, with the dropped rule above); `8337fc3` passes the arguments through the bench's `close_night` wrapper. A probe on the reversal world found no strength above the cap and no night held back by the dropped rule. The short benches were rerun on `8337fc3`: A 1× `0.9901`, A 3× `0.9979`, `sleep512` `0.9849`, B `12/12`, `bench_mem.py` `256` patterns and `120` never activated, reversal `0.681 / 0.961`. Single traces differ from the `2e42436` run the way two runs of one tree do: these benches are not bit-stable. The tables below are from `2e42436`.

Benches (all under `tools/`):

- `bench_issue_112.py contingency` — benches A and B of #85, unchanged: 30 genomes (A) and 12 seeds (B), arms `nosleep`, `sleep200`, `sleep512`, `nosleep3x`, `sleep3x`. Score: evasive share in danger over the last three blocks.
- `bench_mem.py` — the owner's prototype bench as it was run, extracted byte for byte from the issue thread: `DRIFT=400 python tools/bench_mem.py <tree> sleep <seed> 16000 x 15400`, seeds 0–5, 10 current places, planning and imagination off.
- `bench_issue_112.py nights` — bench A over many nights with the cortex sampled after each sleep and the removals of `close_night` counted: `--world drift --places 10` (80 nights), `--world standard` (80 nights), `--world reversal` (32 nights, the reward of `forage` in danger flips at night 24).
- `bench_issue_112_colony.py` — the colony of `bench_issue_28_colony.py` with founders that carry a genome, 12 animals, 180 simulated minutes, a sample every 10 minutes. **It relies on a temporary seeding patch** in the bench (counter-seeded `random.Random()`, seeded `uuid4`, `PYTHONHASHSEED=0`) until #14 seeds the newborns and `SleepManager` in the model. Even so a colony run is not bit-stable, so runs are compared as distributions. The remaining source is the unseeded generator of `AffectiveBackgroundField` (`src/affective_background.py:47`), described in a comment to #14. `--no-genome` restores the #28 founders.

An earlier 8-place drift world of `bench_issue_112.py` was used during development; its numbers are not comparable with the issue's section 2 and are not reported. Only the `bench_mem.py` numbers are.

## 2. Test suites

The full suite on `0149d1b`, run as in CI (`python -m pytest -q`): `2526 passed, 5 skipped, 3 failed` in 9.2 minutes (on `2e42436`: `2524 passed`, the same 3 failed). A first run on `0149d1b` stopped at 27 % with a Windows fatal exception: the garbage collector of a worker thread of `Demo/Virtual company/tests/test_gui_controller.py::test_resume_continues_from_checkpoint` freed a Tk object; the rerun passed it. The three failures do not touch the cortex and fail on `main` on this machine too: two `Demo/Virtual company` tests need `setarch` (Linux) to freeze the object-id order, and `tests/test_qa_pr35_sleep_learning.py::test_variance_gate_follows_real_reward_history_per_state` depends on wall-clock timing: three runs each on `main` and on `0149d1b` gave `0.081` and `0.171` in mixed order against `>= 0.5` (`0.356` in the run on `2e42436`). The core folder `tests/` with `NOWA_STRICT_LEARNING=1` on `0149d1b`: `1077 passed, 4 skipped`, and the same wall-clock test fails.

Round 2, the head merged with `main` `7a3b030`: the full suite gives `2550 passed, 5 skipped, 3 failed` in 14.1 minutes on the efficiency cores, with the same three failures. The core folder `tests/` with `NOWA_STRICT_LEARNING=1`: `1093 passed, 4 skipped`, and the same wall-clock test fails. On Linux, in the `tests` workflow of the PR, the head `2343c56` failed one more test, which Windows cannot run: `Demo/Virtual company/tests/test_issue_96_golden.py::test_issue_96_golden_matches_fixtures` (`2545 passed, 12 skipped, 1 failed`). The start of 0.5 changes two of the five fixtures of the issue 96 golden slice: one choice of the buyer of 20 in `seed3_price_on` and two of 90 in `seed42_q1_d90_price_on`. The accepted orders (`5` in each quarter and `34`), `cost_efficiency` and `cost_vs_chance` are the same to the last digit. The slice equals the old fixtures on `main`, on the round 1 head (start 0.8) and on the head with a start of 0.8 or 1.0; the dopamine rule does not change it. The owner decided to recapture: the two fixtures are written again on Linux with `tools/golden_issue_96.py --write --include-long`, the other three come out byte-identical, and the check passes twice after that.

`tests/test_cortical_forgetting.py` covers every step of `close_night` with its order, the eviction key (reactivated tonight last, then the score `strength · (0.5 + 0.5·|valence|) · 0.8^idle`, then the signature), the cap of strengths from older saves, a failed night, the save and load of the night and of the waking reactivations, old saves and inherited patterns without the new fields, and the strength and evidence bounds. Mutation check: of the mutants of the forgetting rules made during the two QA rounds, all but one are killed. The survivor, `M33`, changes a codec row that has only `negative_mass`, and no writer produces such a row.

Round 2 adds seven tests (36 in the file): the dopamine boost reaches only the patterns reactivated tonight; a real night of `deep_sleep` boosts what was reactivated before it closes and passes an idle pattern by; dopamine does not keep an unused pattern alive; an empty waking context reactivates nothing; an epigenome blend keeps the stamp of the row it replaces and adds none to a row without one; the capacity is declared on the class and unset by default; and all inert values together give the cortex of before #112 over 40 nights, compared with its formula. The first six fail without the round 2 changes of `src/`. One expectation of an existing test changes with the dopamine rule: `tests/test_qa_pr40_sleep_consolidation.py::test_second_sleep_does_not_repeat_capture_and_states_shy_decay` expected the boost on a pattern that the second sleep did not touch. Mutation check on the head: the 14 mutants of round 1 that were kept as scripts and 10 new ones for the round 2 changes (boost of every pattern, no boost in a real night, a waking match or a pattern without a stamp not counted for the boost, an old stamp counted as tonight, an empty context marking every pattern, the blend dropping the stamp or writing one to a row without it, start 0.8, a class capacity) are all killed.

## 3. Benches A and B per phase (criterion 4)

| Tree | A 1× `sleep200` mean / min | A 1× worse than no sleep | A 3× mean | A 3× worse | A `sleep512` mean / worse | B `>= 0.94` / mean |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `main` | 0.9891 / 0.9588 | 10/30 | 0.9972 | 1/30 | 0.9867 / 9/30 | 12/12 / 0.9885 |
| Phase 1 | 0.9891 / 0.9588 | 10/30 | 0.9972 | 1/30 | — | 12/12 / 0.9872 |
| Phase 2 | **0.9844** / 0.9449 | **11/30** | 0.9969 | 1/30 | — | 12/12 / 0.9821 |
| Phase 3 | 0.9844 / 0.9449 | 11/30 | 0.9969 | 1/30 | — | 12/12 / 0.9848 |
| Phase 4 | 0.9844 / 0.9449 | 11/30 | 0.9973 | 0/30 | — | 12/12 / 0.9853 |
| Phase 5 | 0.9844 / 0.9449 | 11/30 | 0.9969 | 1/30 | 0.9805 / 11/30 | 12/12 / 0.9853 |
| **Final** | **0.9901** / 0.9615 | **9/30** | **0.9979** | **0/30** | 0.9847 / 11/30 | **12/12** / 0.9872 |
| `main`, round 2 | 0.9891 / 0.9588 | 10/30 | 0.9972 | 1/30 | 0.9869 / 9/30 | 12/12 / 0.9858 |
| **Round 2** | **0.9845** / 0.9449 | **11/30** | 0.9970 | 1/30 | 0.9805 / 12/30 | 12/12 / 0.9863 |
| Round 2, `initial_strength=1.0` | 0.9891 / 0.9588 | 10/30 | 0.9970 | 1/30 | — | 12/12 / 0.9858 |
| Round 2, boost of every pattern | 0.9845 / 0.9449 | 11/30 | — | — | — | — |

The no-sleep arms do not touch the cortex and are identical on every tree (A 1× `0.9715`).

**Phase 2 failed criterion 4, and the cause is the start strength (stop criterion S2).** Bisection on the Phase 2 tree, A 1× `sleep200`, 30 genomes, the bench variants of `--cortex`:

| Variant | Mean | Worse than no sleep | Genomes identical to `main` |
| --- | ---: | ---: | ---: |
| Phase 2 (cap 1.0, start 0.5) | 0.9844 | 11/30 | 17/30 |
| cap removed, start 0.5 | 0.9844 | 11/30 | 17/30 |
| cap 1.0, start 1.0 | 0.9891 | 10/30 | 30/30 |
| both inert | 0.9891 | 10/30 | 30/30 |

The cap changes nothing; the start of 0.5 does. The selector reads `min(strength, 1.0)`, so a new pattern at 0.5 acts at half weight until it has been reinforced five times. A start of 1.0 cannot be kept: a new pattern would stand at the cap, reinforcement would no longer show, and the two core tests named in the issue's section 6 fail again (`test_cortex_reinforce_existing`, `test_second_sleep_does_not_repeat_capture_and_states_shy_decay`). Starts tried on the final rules:

| `initial_strength` | A 1× mean / worse | A 3× mean / worse | B `>= 0.94` |
| ---: | --- | --- | ---: |
| 0.7 | 0.9885 / 10/30 | — | — |
| **0.8** | **0.9902 / 9/30** | **0.9979 / 0/30** | **12/12** |
| 0.9 | 0.9890 / 10/30 | 0.9969 / 1/30 | 12/12 |

Only 0.8 passes every part of criterion 4 (0.9 misses A 1× by `0.00002` and A 3× by `0.0001`). The value was chosen on the benches that check it, and its neighbours fail, so the margin is small. A pattern stored at 0.8 and never used again is pruned on the 17th closed night if ambivalent and on the 31st if strongly signed (0.5: the 14th and the 25th). These lifetimes hold without the sleep dopamine boost (dopamine `<= 0.05`). The boost of `main` multiplies every pattern by `1 + 0.05·dopamine` in each cycle; at dopamine `0.4` and 3 cycles a night, an ambivalent pattern lives 26 nights and a strongly signed one 125.

**Round 2: the start strength is 0.5 again, and bench A 1× does not meet criterion 4 (stop criterion S2).** The owner rejected 0.8 in the review of PR #118 as a value tuned on the benches that check it, so the head uses the 0.5 of the issue. Against `main` `7a3b030`:

- Bench A 1×: mean `0.9845` against `0.9891`, and `11/30` genomes worse with sleep than without against `10/30`. The criterion asks for `0.989` and `10/30`. Per genome, 17 of 30 are identical to `main`, 12 are worse and 1 is better; the lowest is `0.9449`.
- Bench A 3×: `0.9970` against `0.9972`, `1/30` worse on both trees. Bench B: `12/12` at `>= 0.94` on both.
- The whole difference on A 1× is the start strength. With `initial_strength=1.0` the head equals `main` on each of the 30 genomes. With the dopamine boost given to every pattern again (`dopamine_boost_reactivated_only=0`) it equals the head on each of the 30, so the dopamine change does not touch this bench.

Nothing is done to hide the cost: a selector that reads the strength relative to the cap would be a new mechanism and needs the owner's decision. A pattern stored at 0.5 and never used again is pruned on the 14th closed night if ambivalent and on the 25th if strongly signed. With the new dopamine rule these are the 15th and the 27th at dopamine `0.9`; with the rule of `main` they were the 75th and never.

## 4. The owner's bench `bench_mem.py` (criterion 1)

Six seeds, 16 000 steps, night 80 unless named:

| Tree | Patterns, night 24 | Patterns, night 80 (max) | Negative | Never activated | Max strength | Positive mass | Evade | Waking step, ms (nights 1 / 24 / 80) |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `main` | 1 408 | 4 689 (4 869) | 1 871 | 2 353 | 242.4 | 11 216 | 0.602 | 3.6 / 8.7 / 10.7 |
| Phase 1 | 1 408 | 4 693 (4 867) | 1 871 | 2 356 | 211.5 | 3 744 | 0.605 | 3.4 / 7.7 / 10.7 |
| Phase 2 | 1 412 | 4 702 (4 870) | 1 894 | 2 377 | 1.0 | 3 669 | 0.594 | 4.3 / 9.3 / 11.4 |
| Phase 3 | 1 413 | 4 703 (4 875) | 1 893 | 2 378 | 1.0 | 3 668 | 0.593 | 3.4 / 7.8 / 10.9 |
| Phase 4 | 1 413 | 3 660 (4 680) | 1 444 | 1 823 | 0.89 | 2 928 | 0.595 | 3.7 / 7.9 / 10.1 |
| Phase 5 | 256 | 256 (256) | 99 | 116 | 0.86 | 218 | 0.592 | 3.3 / 6.9 / 8.3 |
| **Final** | **256** | **256 (256)** | 100 | **120** | 1.0 | 214 | 0.600 | 3.3 / 6.7 / **6.5** |
| `main`, round 2 | 1 407 | 4 686 (4 864) | 1 869 | 2 354 | 194.6 | 11 198 | 0.603 | 6.3 / 16.9 / 17.2 |
| **Round 2** | **256** | **256 (256)** | 99 | **115** | 0.72 | 218 | 0.593 | 3.4 / 7.6 / 8.9 |

`main` here is the tree after #106, so it matches the #106 column of the issue's section 2 (`4 728` patterns, `1 929` negative, `2 393` never activated, on 3 seeds). Decay and pruning alone (Phase 4) lower the count by a fifth but do not bound it; capacity does. With the cortex bounded at 256 the waking step at night 80 is `22–39 %` faster than on `main` (`8.3`, `6.5` and `8.2` ms in three runs at different machine load; the rerun on `8337fc3` ran under four times the load).

Round 2 gives the same picture on the new base: 256 patterns on every seed against `4 686`. No strength is above `0.72`, because a pattern starts at 0.5 and is evicted before it is reinforced to the cap. The waking step at night 80 takes about half the time of `main` (`8.9` against `17.2` ms); both rows ran on efficiency cores, so their times do not compare with the rows above.

## 5. Removals by kind (criterion 11)

`bench_issue_112.py nights`, 80 nights, sums over seeds (6 seeds, the standard world 4):

| World, tree | Patterns, night 80 (max) | Never activated | Max strength / evidence | Weakened by decay | Pruned | Evicted | Evicted share |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| drift, 10 places, Phase 4 | 3 236 (4 671) | 1 588 | 0.85 / 3 | 839 128 | 6 009 | — | — |
| drift, 10 places, Phase 5 | 213 (256) | 101 | 0.85 / 3 | 31 306 | 256 | 22 475 | 98.9 % |
| drift, 10 places, final | 256 (256) | 122 | 1.0 / 3 | 39 018 | 0 | 21 480 | **100 %** |
| standard, final | 43 (44) | 0 | 1.0 / 20 | 0 | 0 | 0 | — |
| drift, 10 places, round 2 | 213 (256) | 97 | 0.81 / 3 | 30 339 | 256 | 21 407 | 98.8 % |
| drift, 10 places, round 2, boost of every pattern | 256 (256) | 115 | 0.94 / 3 | 27 669 | 0 | 25 249 | 100 % |
| standard, round 2 | 43 (44) | 0 | 1.0 / 20 | 0 | 0 | 0 | — |

In the shifting world about 50–60 new patterns appear per night. For pruning to do the removing at a capacity of 256, an unused pattern would have to go within 4–5 nights, which after the 3-night grace takes a decay of about 65–90 % a night. The sleep dopamine boost of `main` lengthens the lifetimes further (section 3: 26 nights for an ambivalent pattern and 125 for a strongly signed one at dopamine `0.4`), so without a cap the count keeps growing (Phase 4: `3 236` at night 80). The cap binds every night and removes the weakest idle pattern. With the start of 0.8 no pattern reaches the prune floor before it is evicted. The issue's section 5 calls capacity a safety net and asks for this share to be reported; in the standard world nothing is removed at all.

**Round 2: the dopamine change does not move the share.** The review asked to give the sleep dopamine boost only to the patterns in use and to measure the share again. On 5 seeds of 6 nothing is pruned and capacity removes `3 057–4 440` patterns per run, as with the boost of every pattern. The arithmetic above does not depend on dopamine: about 55 new patterns a night against a capacity of 256 leave a pattern 4–5 nights, and the prune floor is 14 nights away.

The 256 pruned patterns all come from seed 2. There the consolidation filter of `main` rejected every episode for 60 nights in a row (the global stability index stayed under `stability_index_threshold`), so no new pattern arrived, the capacity stopped binding, and the whole cortex decayed to the floor by night 44. This seed is not bit-stable in the bench: two runs with the same settings and the same hash seed differ. Of 5 runs of the head for 80 nights, 3 lose the cortex this way (`0`, `0` and `44` patterns at night 80), and 2 keep `256` patterns with nothing pruned, which makes the share of capacity `100 %` on the 6 seeds. On `main` the same filter closes single nights on this seed too (9 of the first 30), and there the patterns stay. The Phase 5 row above has the same 256 pruned patterns.

This is the case "capacity still does most of the removing" of the review, so the two local variants were measured next (section 7).

## 6. Reversal (gate G3)

`--world reversal`, 6 seeds (12 on `main`): from night 24 `forage` in danger gives `+0.5` and evasion `-0.5`.

| Tree | Forage share in danger, night 26 / 28 | Valence of `threat` + `forage`, nights 24 / 26 / 28 / 32 |
| --- | --- | --- |
| `main` | 0.546 / 0.943 | -1.00 / -0.28 / -0.26 / 0.02 |
| Phase 3 | 0.701 / 0.947 | -1.00 / -0.35 / -0.33 / 0.00 |
| Phase 5 | 0.696 / 0.943 | -1.00 / -0.34 / -0.32 / 0.00 |
| **Final** | **0.681 / 0.965** | -1.00 / **-0.26 / -0.20 / 0.02** |
| `main`, round 2 | 0.546 / 0.945 | -1.00 / -0.28 / -0.25 / 0.02 |
| **Round 2** | **0.701** / 0.941 | -1.00 / -0.35 / -0.28 / -0.03 |

The evidence cap lets a new outcome weigh at least `1/20`, so behaviour turns faster than on `main`, and old negative evidence is never reset (the valence stays negative until the new outcomes outweigh it).

Round 2, 6 seeds on each tree: the turn at night 26 is faster than on `main` (`0.701` against `0.546`), and by night 28 both trees are at `0.94`.

## 7. Colony, 180 simulated minutes (criteria 2 and 5)

The tables of round 1 come first; round 2 (8 seeds, the current head and base) follows them.

Each arm: 12 founders, seeds 1–6, 180 simulated minutes, a sample every 10 minutes. The tree of this PR is `0149d1b`. "Pruned / evicted" counts the removals of `close_night` over all animals of the run, alive or dead.

Baseline (`main`, founders with a genome, seeds 1–6):

| Seed | Deaths | Births | Population at 180 min | Minimum | Mean stress | Patterns per animal, max | Never activated at the end | Max strength |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 66 | 77 | 12 | 0.061 | 1 088 | 0.674 | 6.72 |
| 2 | 1 | 57 | 68 | 12 | 0.069 | 1 020 | 0.674 | 6.06 |
| 3 | 6 | 71 | 77 | 12 | 0.051 | 1 054 | 0.676 | 6.19 |
| 4 | 1 | 65 | 76 | 12 | 0.046 | 1 166 | 0.685 | 6.68 |
| 5 | 2 | 73 | 83 | 12 | 0.065 | 1 224 | 0.670 | 6.67 |
| 6 | 6 | 75 | 81 | 12 | 0.085 | 1 076 | 0.669 | 5.39 |

No baseline run collapses (gate G0); every death is of old age. A colony animal on `main` holds up to `1 224` cortical patterns, far above the colony capacity of 128.

This PR (`0149d1b`, founders with a genome, seeds 1–6):

| Seed | Deaths | Births | Population at 180 min | Minimum | Mean stress | Patterns per animal, max | Never activated at the end | Max strength | Pruned / evicted |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 75 | 86 | 12 | 0.076 | 128 | 0.518 | 1.00 | 214 / 39 087 |
| 2 | 1 | 70 | 81 | 12 | 0.074 | 128 | 0.514 | 1.00 | 151 / 36 596 |
| 3 | 10 | 55 | 57 | 12 | 0.042 | 128 | 0.495 | 1.00 | 16 / 35 428 |
| 4 | 1 | 78 | 89 | 12 | 0.053 | 128 | 0.539 | 1.00 | 292 / 32 021 |
| 5 | 2 | 72 | 82 | 12 | 0.079 | 128 | 0.515 | 1.00 | 686 / 39 266 |
| 6 | 7 | 75 | 80 | 12 | 0.106 | 128 | 0.527 | 1.00 | 345 / 41 231 |

- **No collapse (criterion 5).** The minimum population is 12 on every seed of both trees, and every death is of old age. The means of this PR against `main`: deaths `3.7` / `2.8`, births `70.8` / `67.8`, mean stress `0.072` / `0.063`, food intake `18.69` / `18.48`, population at 180 minutes `79.2` / `77.0`. A permutation test over the 12 runs gives `p >= 0.42` for each of the five, and `p >= 0.125` with the runs paired by seed. Six seeds cannot show that nothing changed, only that no change is detected. Single values fall outside the `main` range of 6 seeds in both directions: deaths 10 (seed 3) and 7 (seed 6) against `1–6`, births 55 (seed 3) and 78 (seed 4) against `57–75`, stress `0.106` (seed 6) against `0.046–0.085`, food `17.57` (seed 4) against `17.65–19.37`, and the population at 180 minutes 57 (seed 3), 86 (seed 1) and 89 (seed 4) against `68–83`.
- **Bounded cortex (criterion 2).** No animal holds more than `128` patterns in any sample (`main`: up to `1 224`), and the maximum strength is `1.0` (`main`: `5.39–6.72`). The never-activated share is highest on both trees at 30 minutes, the first sample with patterns (`0.94–0.98`), and then falls with small rises between samples: at 180 minutes `0.49–0.54` here against `0.67–0.69` on `main`.
- **Capacity does almost all the removing, as in the drift world (section 5).** Capacity evicted `32 021–41 231` patterns per run, the prune floor `16–686`, at most `1.7 %` of removals. What bounds the colony cortex is the capacity of 128, not disuse. Whether useful but rarely matched patterns are lost this way is a question for Phase 6 (section 8).

Founders without a genome (`main`, `--no-genome`, the #28 founders, seeds 1–6), the arm the owner asked for to link the baseline with the prototype runs of the issue:

| Seed | Deaths | Births | Population at 180 min | Minimum | Mean stress | Patterns per animal, max | Never activated at the end | Food intake |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 42 | 40 | 10 | 10 | 0.049 | 291 | 0.883 | 8.3 |
| 2 | 46 | 49 | 15 | 12 | 0.053 | 328 | 0.849 | 9.6 |
| 3 | 42 | 41 | 11 | 11 | 0.050 | 292 | 0.803 | 8.8 |
| 4 | 44 | 40 | 8 | 8 | 0.052 | 345 | 0.782 | 8.6 |
| 5 | 38 | 29 | 3 | 3 | 0.048 | 304 | 0.771 | 7.4 |
| 6 | 45 | 59 | 26 | 12 | 0.058 | 316 | 0.858 | 10.1 |

Without a genome the colony on `main` declines with no forgetting at all: `38–46` deaths, every one of exhaustion, against `1–6` with a genome, and food intake `7.4–10.1` against `17.7–19.4`. On 5 seeds of 6 the population peaks at `27–32` between 50 and 90 minutes and then falls; seed 5 ends at 3 animals, the collapse level of criterion 5. Patterns per animal reach `291–345`, as the "up to 342" of the issue's section 2. The collapses of the issue's prototype runs (2 of 4 fell to 3 animals) were on these founders, so by themselves they do not point at the forgetting rules. The tree of this PR was not run without a genome.

This arm ran under PyPy 3.12 to save time. A control run (seed 1, 60 minutes, `--no-genome`) gave the same digest `38f14fe5f1a66be6`, 19 births and 1 death under CPython 3.12.10 and under PyPy.

### Round 2: 8 seeds, the head against `main` `7a3b030`

After the review of PR #118 both trees ran again on seeds 1–8: `main` `7a3b030` and the round 2 head (start 0.5, the dopamine boost only for the patterns reactivated that night). All runs used PyPy 3.12 on the efficiency cores. All but seeds 1–6 of the head used the offset cache of the bench; a 75-minute run of seed 1 gives the digest `ee1cb3c7a3fbfe0e` with the cache and without it. The bench also records every removed pattern and the number of nights between two waking matches.

`main` `7a3b030`, founders with a genome:

| Seed | Deaths | Births | Population at 180 min | Minimum | Mean stress | Food intake | Patterns per animal, max | Never activated at the end | Max strength |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 66 | 77 | 12 | 0.061 | 18.77 | 1 075 | 0.672 | 6.81 |
| 2 | 1 | 57 | 68 | 12 | 0.069 | 17.83 | 1 020 | 0.674 | 6.06 |
| 3 | 6 | 69 | 75 | 12 | 0.052 | 19.16 | 1 129 | 0.677 | 6.05 |
| 4 | 1 | 65 | 76 | 12 | 0.046 | 17.65 | 1 166 | 0.685 | 6.68 |
| 5 | 2 | 73 | 83 | 12 | 0.065 | 19.37 | 1 224 | 0.670 | 6.67 |
| 6 | 6 | 71 | 77 | 12 | 0.084 | 18.17 | 1 198 | 0.661 | 5.01 |
| 7 | 4 | 72 | 80 | 12 | 0.067 | 18.64 | 1 290 | 0.684 | 7.70 |
| 8 | 4 | 68 | 76 | 12 | 0.046 | 18.34 | 1 133 | 0.680 | 6.56 |

The head, founders with a genome:

| Seed | Deaths | Births | Population at 180 min | Minimum | Mean stress | Food intake | Patterns per animal, max | Never activated at the end | Max strength | Pruned / evicted | Share of capacity |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 79 | 90 | 12 | 0.087 | 18.92 | 128 | 0.492 | 1.00 | 1 970 / 37 671 | 95.0 % |
| 2 | 1 | 68 | 79 | 12 | 0.080 | 17.87 | 128 | 0.519 | 1.00 | 1 446 / 34 058 | 95.9 % |
| 3 | 6 | 75 | 81 | 12 | 0.049 | 18.77 | 128 | 0.568 | 1.00 | 1 772 / 34 153 | 95.1 % |
| 4 | 1 | 59 | 70 | 12 | 0.034 | 17.04 | 128 | 0.575 | 1.00 | 1 517 / 26 304 | 94.5 % |
| 5 | 3 | 71 | 80 | 12 | 0.062 | 19.19 | 128 | 0.587 | 1.00 | 1 809 / 36 892 | 95.3 % |
| 6 | 6 | 69 | 75 | 12 | 0.097 | 17.76 | 128 | 0.542 | 1.00 | 1 512 / 34 385 | 95.8 % |
| 7 | 3 | 62 | 71 | 12 | 0.049 | 18.57 | 128 | 0.587 | 1.00 | 1 218 / 30 997 | 96.2 % |
| 8 | 4 | 69 | 77 | 12 | 0.045 | 18.28 | 128 | 0.558 | 1.00 | 1 394 / 33 224 | 96.0 % |

- **No collapse (criterion 5, gate G6).** The minimum population is 12 on each of the 8 seeds of both trees, and every death is of old age. Means of the head against `main`: deaths `3.1` / `3.1`, births `69.0` / `67.6`, mean stress `0.063` / `0.061`, food intake `18.30` / `18.49`, population at 180 minutes `77.9` / `76.5`. A permutation test over the 16 runs gives `p >= 0.57` for each of the five, and `p >= 0.086` with the runs paired by seed. Eight seeds do not show that nothing changed, only that no change is detected. Values of the head outside the `main` range of 8 seeds: births 79 (seed 1), 75 (seed 3) against `57–73`; stress 0.087 (seed 1), 0.034 (seed 4), 0.097 (seed 6), 0.045 (seed 8) against `0.046–0.084`; food 17.04 (seed 4) against `17.65–19.37`; the population at 180 minutes 90 (seed 1) against `68–83`.
- **Bounded cortex (criterion 2).** No animal holds more than `128` patterns in any sample (`main`: up to `1 290`), the maximum strength is `1.0` (`main`: `5.01–7.70`), and the never-activated share at 180 minutes is `0.49–0.59` against `0.66–0.69`.
- **Capacity still does most of the removing.** Per run the prune floor removes `1 218–1 970` patterns and capacity `26 304–37 671`: `94.5–96.2 %` of removals are evictions. In round 1, with the boost of every pattern, the floor removed `16–686` per run and the share was `98.3–100.0 %`. The dopamine change made pruning work and did not change what bounds the colony cortex: the capacity of 128.
- **What is removed (hypothesis (a) of the plan).** The 8 runs of the head removed `280 322` patterns. Capacity evicted `267 684` of them: `83.4 %` with a valence of `-1/3` or lower, `16.1 %` with `1/3` or higher, `0.5 %` in between; `71.7 %` idle for 8 nights or more, `25.9 %` for 4–7 and `2.4 %` for 1–3; `82.2 %` never matched by a waking context. By action: `drink` 31.4 %, `rest` 19.3 %, no action 16.7 %, `hide` 12.5 %, `sleep` 8.6 %, `eat` 5.1 %. No pattern reactivated that night was evicted, and `97.6 %` of the evicted had passed the grace of 3 nights. Patterns with a negative valence are `83.4–83.9 %` of the evicted over the run and `0.86–0.90` of the cortex at 180 minutes (on `main` `0.83–0.86`), so eviction does not take negative patterns more often than the cortex holds them. The prune floor removed `12 638`: `81.7 %` negative, `85.6 %` idle for 8 nights or more, `51.4 %` never matched awake.
- **Nights between two waking matches (question 5 of the review).** The bench counts the nights a cortex closes in a row between two waking matches of its patterns (23 524 such runs in the 8 runs; a waking spell in which no pattern matches does not end a run, so this is not the length of a sleep bout). The mean run is `1.76` nights: `70.0 %` of the runs are one night, `18.6 %` two or three, and `11.4 %` more than three; those long runs hold `32.2 %` of all nights. The first night of a run is the one that stamps the waking match, so a pattern matched before the run is idle for more than 3 nights only from the fifth night of the run: `4.3 %` of the runs are 5 nights or longer, and they hold about `16 %` of all nights. Whether patterns in regular use lose strength in such runs was not measured directly.

Founders without a genome (`--no-genome`, the #28 founders), both trees on seeds 1–8, hypothesis (d) of the plan:

`main` `7a3b030`:

| Seed | Deaths | Births | Population at 180 min | Minimum | Mean stress | Food intake | Patterns per animal, max | Never activated at the end | Max strength |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 42 | 40 | 10 | 10 | 0.049 | 8.26 | 291 | 0.883 | 1.60 |
| 2 | 46 | 49 | 15 | 12 | 0.053 | 9.65 | 328 | 0.849 | 2.22 |
| 3 | 42 | 41 | 11 | 11 | 0.050 | 8.82 | 292 | 0.803 | 2.42 |
| 4 | 44 | 40 | 8 | 8 | 0.052 | 8.61 | 345 | 0.782 | 2.28 |
| 5 | 38 | 29 | 3 | 3 | 0.048 | 7.37 | 304 | 0.771 | 1.93 |
| 6 | 45 | 59 | 26 | 12 | 0.058 | 10.10 | 316 | 0.858 | 2.13 |
| 7 | 55 | 61 | 18 | 12 | 0.061 | 11.53 | 369 | 0.833 | 2.70 |
| 8 | 48 | 56 | 20 | 12 | 0.057 | 10.40 | 363 | 0.861 | 2.28 |

The head:

| Seed | Deaths | Births | Population at 180 min | Minimum | Mean stress | Food intake | Patterns per animal, max | Never activated at the end | Max strength | Pruned / evicted | Share of capacity |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 54 | 52 | 10 | 10 | 0.060 | 10.51 | 128 | 0.838 | 0.63 | 87 / 6 189 | 98.6 % |
| 2 | 62 | 76 | 26 | 12 | 0.067 | 12.73 | 128 | 0.836 | 0.80 | 87 / 6 344 | 98.6 % |
| 3 | 61 | 69 | 20 | 12 | 0.068 | 12.10 | 128 | 0.780 | 0.66 | 58 / 6 155 | 99.1 % |
| 4 | 53 | 59 | 18 | 12 | 0.058 | 10.82 | 128 | 0.858 | 0.64 | 83 / 5 432 | 98.5 % |
| 5 | 47 | 54 | 19 | 12 | 0.057 | 10.03 | 128 | 0.824 | 0.74 | 121 / 5 701 | 97.9 % |
| 6 | 44 | 53 | 21 | 12 | 0.056 | 10.24 | 128 | 0.813 | 0.76 | 62 / 4 853 | 98.7 % |
| 7 | 47 | 47 | 12 | 12 | 0.053 | 9.84 | 128 | 0.833 | 0.68 | 80 / 5 608 | 98.6 % |
| 8 | 58 | 68 | 22 | 12 | 0.061 | 11.45 | 128 | 0.806 | 0.66 | 90 / 5 645 | 98.4 % |

- **The decline without a genome is on `main` too, and the head does not add to it.** Every death on both trees is of exhaustion. On `main` the minimum population falls below the 12 founders on 4 seeds of 8: 10 (seed 1), 11 (seed 3), 8 (seed 4), 3 (seed 5); 1 of the 8 runs is at the collapse level of criterion 5. On the head: 10 (seed 1), and no run at the collapse level.
- **With forgetting the genome-less colony eats more.** Means of the head against `main`: food intake `10.96` / `9.34`, births `59.8` / `46.9`, deaths `53.2` / `45.0`, mean stress `0.060` / `0.053`, population at 180 minutes `18.5` / `13.9`. The permutation test over the 16 runs gives `p` from `0.017` to `0.181` for the five, and from `0.039` to `0.172` paired by seed. This is a difference between the trees, in the direction of more food and more turnover, and it appears only on founders that cannot recover energy (#109). Which mechanism causes it was not measured.
- **The prototype collapses of the issue do not point at the forgetting rules.** They ran on these founders, and on them `main` without any forgetting declines at least as much as the head.

### Round 2: the two local variants of the review

The two local variants were measured in the shifting world (rules of the bench only: `--cortex never_activated_decay=0.3` and `--cortex salience=evidence`; 6 seeds, 80 nights). Neither moves the removing from capacity to decay: the share of capacity is `98.9 %` with the faster decay of never-activated traces and `100.0 %` with the salience from evidence, against `100.0 %` for the head in the same batch. Pruned: `256` (all from seed 2, whose cortex ends empty) and `0`, against `0`. The same arithmetic explains it (about 55 new patterns a night against a capacity of 256): `99.3 %` of the evicted patterns of the head had been idle for 7 nights or fewer, so capacity takes a pattern before any decay rate of this order reaches the floor of `0.1`. Seed 2 of this world is not bit-stable in the bench: its cortex ended empty in the first run of the head and did not in the repeat.

| Shifting world, 10 places, 80 nights, 6 seeds | Pruned | Evicted | Share of capacity | Evicted after 7 idle nights or fewer | Evicted, never matched awake |
| --- | ---: | ---: | ---: | ---: | ---: |
| The head (a repeat with the removal counters) | 0 | 26 272 | 100.0 % | 99.3 % | 50.6 % |
| `never_activated_decay=0.3` | 256 | 23 541 | 98.9 % | 98.2 % | 50.3 % |
| `salience=evidence` | 0 | 25 884 | 100.0 % | 99.5 % | 50.3 % |

In the colony the two variants were not run (section 8).

## 8. Not done, and why

- **Phase 6 is reduced by its cost.** The list of the review of PR #118 is 88 colony runs of 180 minutes, 104 with the capacity variants. One run with genome founders takes 2.5 to 5 hours on one efficiency core under PyPy 3.12 and a genome-less one 20 to 40 minutes; the machine gives the benches six cores, so the full list is two to three days. Run: `main` and the head on 8 seeds, both trees genome-less on 8 seeds, and the two local variants in the shifting world (section 7). Not run:
  - **The two local variants in the colony** (16 runs).
  - **Each mechanism alone** (40 runs). These arms say which mechanism makes the colony differ from `main`, and with genome founders no difference is detected on 8 seeds. The short benches isolate two mechanisms: the start of 1.0 gives `main` on each of the 30 genomes of bench A 1×, and the dopamine rule changes that bench on no genome (section 3). The others are covered only by the unit test of all inert values against the formula of the cortex before #112 (`test_all_inert_settings_reproduce_the_cortex_before_issue_112_over_many_nights`). Opposite effects of two mechanisms could cancel in the colony, and these arms would show that. The difference on founders without a genome (section 7) is not attributed to a mechanism.
  - **Colony capacity 192 and 256** (16 runs). The condition of the review holds: capacity still removes most patterns.
- **The per-phase colony gates of 60 minutes (G1–G3) are replaced** by the 180-minute comparison of the final tree: the start value changed after them. Phase 1 alone was checked at 60 minutes on 6 seeds and matches `main` (births `17–48` on both).
- Not run on Python 3.10.

## 9. Biological checklist (section 5 of the issue)

Forbidden operations of the issue's section 5, checked against the diff of `src/` and the tests:

| # | Forbidden | Present? | Evidence |
| --- | --- | --- | --- |
| 1 | Deleting or weakening a pattern because of a single punishment | No | A punished episode adds `negative_evidence` to its pattern (`_consolidate_cluster`); strength falls only by idle decay in `close_night`, which does not read rewards. |
| 2 | Flipping or erasing the sign on reversal | No | The rescale multiplies both masses by one factor; `test_a_bad_memory_never_turns_positive_through_the_rescale`, and in the reversal world (section 6) the valence moves step by step. |
| 3 | A uniform leak of both masses towards zero | No | Decay acts on `strength` only; `test_decay_keeps_the_valence_and_a_reactivated_pattern_does_not_decay`. Masses shrink only above `evidence_cap` and never below it. |
| 4 | Forgetting driven by wall-clock time | No | Time is the `night` counter that `close_night` advances; no clock is read in the forgetting rules. The wall-clock `CorticalPattern.decay_strength` of `main` has no caller and is left as it is. |
| 5 | Forgetting by capacity alone, or a waking write to the stable tier | No | The eviction key puts patterns reactivated tonight last, then orders by `strength · (0.5 + 0.5·\|valence\|) · 0.8^idle`, then by signature. A waking reactivation only enters the transient set `_awake_reactivated`; the stamp is written in `close_night` inside `learning_allowed()`. The core suite runs with `NOWA_STRICT_LEARNING=1`. |

Engineering choices, each listed as such in the spec: the cap `1.0`, the start `0.5` (the value of the issue, by the owner's decision in the review of PR #118; `0.8` of round 1 was tuned on the benches, section 3), the evidence cap `20`, the grace `3` nights, the decay `15 %` and the salience factor `0.5`, the prune floor `0.1`, the eviction weights `0.5` and `0.8`, the capacities `256` and `128`. The share of removals by capacity is reported in section 5 and, for the colony, in section 7.
