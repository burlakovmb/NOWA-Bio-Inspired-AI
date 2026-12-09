# QA issue #85 — periodic sleep context-contingent choice margin and waking `NO_ACTION` freeze

Russian: [issue-85-sleep-choice-and-freeze.ru.md](issue-85-sleep-choice-and-freeze.ru.md)

Branch: `fix/issue-85-sleep-choice-and-freeze`. Base: `origin/main` `a28feb6`. Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/85. Spec: [issue-85-sleep-choice-and-freeze.en.md](../specs/issue-85-sleep-choice-and-freeze.en.md).

Machine: Windows 11, Python 3.12.10, pytest 9.2.0.

This report covers the revision after review: punished episodes are stored in cortex with a negative sign instead of being kept out of it ([author's decision](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/106#issuecomment-7557786162), spec section 3.2). Every bench was re-measured on three trees: the base `a28feb6`, the first revision of this pull request `091c723`, and the final tree.

## Verdict

**PASS** across all checklist items:
- After sleep a punished episode is in cortex with negative valence and stays there after later sleeps; its hippocampal episodes get the same consolidation stability as comparable rewarded ones (`tests/test_issue85_sleep_choice_and_freeze.py`).
- Periodic sleep no longer costs learned danger evasion; with the signed cortex it adds to it. Bench A `sleep_200` mean `0.738` (base) → `0.963` (first revision) → `0.989` (final), paired median difference against no sleep `-0.234` → `-0.010` → `+0.000`, genomes worse with sleep than without `26/30` → `20/30` → `10/30`. Bench B `sleep_200` `>= 0.94`: `0/12` → `9/12` → `12/12`.
- Extended 3× horizon (`4800` decisions, `24` sleeps): mean `0.742` → `0.973` → `0.997`, `30/30` genomes at `>= 0.90`, `1/30` worse than without sleep.
- Waking `NO_ACTION` freezes without sleep stay fixed (`4/30` → `1/30`) with zero waking stable-tier writes under `NOWA_STRICT_LEARNING=1`; the no-sleep arms do not depend on cortex, and their numbers are the same on the first revision and the final tree.
- Colony (`Demo/Colony chinchillas` of `origin/main`, 12 animals, 60 simulated minutes, 6 seeds): deaths `22` → `17`, births `108` → `107`, stress, feeding and alarm behaviour unchanged within the run-to-run spread; about half of each animal's cortical patterns are now negative (section 4).
- Exact-byte procurement golden fixtures (`Demo/Virtual company/tests/test_issue_96_golden.py`) need `setarch` and run in the Ubuntu `tests` workflow of this pull request; zero `Demo/` edits.

---

## 1. Benchmark comparison

### 1.0 Harness

The original bench scripts were not kept with the first revision. They were rebuilt from the task in issue #85 and from the helpers of `tests/test_issue85_sleep_choice_and_freeze.py`: context stream `Random(seed * 10007 + 4242)`, `AgentFactory.spawn` with `rng=Random(seed + 999)`, agent and sleep RNGs `seed + 12345` / `seed + 54321`, `expected_wake_interval_s = 300`, deliberative planning and imagination off, `time.time` replaced by a counter (`+1.5` s per decision, `+300` s and `advance_time(300)` before each sleep) on Bench A and the real clock with `sleep_duration_seconds=0` on Bench B.

The rebuilt harness reproduces the published numbers of the first revision: Bench A `0.971` / `0.963` / `0.958` (published `0.959`) at 1× and `0.966` / `0.973` at 3×. On the base tree the aggregates agree (`0.863`, `0.738`, `0.728` against `0.862`, `0.738`, `0.728`), while single genomes differ (for example `seed 10` without sleep `0.267` against `0.080`), so the per-genome base values below come from this harness, not from the first report. The sleep arms are not bit-stable between runs: two consecutive runs of `seed 10` on the first revision gave `0.933` and `0.929`. Means move by less than `0.002`.

### 1.1 Bench A — 30 random genomes, 1× horizon (1600 decisions, blocks 6–8, counter clock)

| Arm | `a28feb6` mean | `091c723` mean | Final mean | Final median | Final `>= 0.90` | Paired median diff vs no sleep (`a28feb6` → `091c723` → final) | Worse than no sleep (`a28feb6` → `091c723` → final) | Final freezes (`NA > 0.25`) | Final `forage` share in danger |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `No sleep` | 0.863 | 0.971 | 0.971 | 0.998 | 29/30 | — | — | 1/30 | 0.021 |
| `Sleep every 200` (`cycles=3`, `300` s) | 0.738 | 0.963 | 0.989 | 0.996 | 30/30 | -0.234 → -0.010 → +0.000 | 26/30 → 20/30 → 10/30 | 0/30 | 0.011 |
| `Sleep 512 / 256` (`hip=512`, `replay=256`) | 0.728 | 0.958 | 0.987 | 0.992 | 30/30 | -0.245 → -0.010 → +0.000 | 26/30 → 21/30 → 9/30 | 0/30 | 0.013 |

On the 23 genomes that reach `>= 0.90` without sleep on the base, the paired median difference of `Sleep every 200` is `-0.247` → `-0.008` → `0.000`. Sign test on the final tree: `10` worse, the rest equal or better, `p = 0.63` (base `p = 0.00006`). A final-tree agent keeps on average `21` negative cortical patterns at the end of the run.

Former freezing genomes (`seeds 6, 10, 20, 26`), evade rate in blocks 6–8 (`NA` share in brackets):

| Genome | `af_decay_stress` | `No sleep`: `a28feb6` / `091c723` / final | `Sleep 200`: `a28feb6` / `091c723` / final | `Sleep 200 (3×)`: `a28feb6` / `091c723` / final |
| --- | ---: | --- | --- | --- |
| `seed 6` | 0.815 | 0.271 (0.697) / 0.510 (0.454) / 0.510 (0.454) | 0.669 / 0.912 / 0.980 | 0.759 / 0.964 / 0.992 |
| `seed 10` | 0.864 | 0.267 (0.813) / 0.911 (0.000) / 0.911 (0.000) | 0.773 / 0.929 / 0.978 | 0.788 / 0.947 / 0.996 |
| `seed 20` | 0.878 | 0.092 (0.944) / 0.988 (0.000) / 0.988 (0.000) | 0.819 / 0.952 / 1.000 | 0.728 / 0.933 / 1.000 |
| `seed 26` | 0.865 | 0.000 (1.000) / 0.977 (0.000) / 0.977 (0.000) | 0.835 / 0.950 / 0.992 | 0.788 / 0.937 / 0.986 |

All sleep arms have `NA = 0.000` on these genomes. *(`seed 6` without sleep: besides `af_decay_stress = 0.815`, it draws a high `lr_similarity_threshold` on a 128-slot FIFO hippocampus, which starves waking recall when sleep never consolidates patterns.)*

### 1.2 Bench A — 3× extended horizon (30 genomes, 4800 decisions = 24 sleeps, blocks 22–24)

| Arm | `a28feb6` mean | `091c723` mean | Final mean | Final median | Final `>= 0.90` | Paired median diff vs no sleep (`a28feb6` → `091c723` → final) | Worse than no sleep (`a28feb6` → `091c723` → final) | Final freezes (`NA > 0.25`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `No sleep (3×)` | 0.877 | 0.966 | 0.966 | 0.996 | 29/30 | — | — | 1/30 |
| `Sleep every 200 (3×)` | 0.742 | 0.973 | 0.997 | 1.000 | 30/30 | -0.245 → -0.002 → +0.000 | 26/30 → 15/30 → 1/30 | 0/30 |

### 1.3 Bench B — 12 seeds, 1500 decisions, wall clock (`sleep_duration_seconds=0`, blocks 8–10)

| Arm | `a28feb6` mean | `091c723` mean | Final mean | `>= 0.94` (`a28feb6` → `091c723` → final) | Paired median diff vs no sleep (`a28feb6` → `091c723` → final) | Worse than no sleep (`a28feb6` → `091c723` → final) | Freezes (`NA > 0.25`) (`a28feb6` → final) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `No sleep` | 0.853 | 0.963 | 0.969 | 7/12 → 10/12 → 10/12 | — | — | 2/12 → 0/12 |
| `Sleep every 200` | 0.746 | 0.963 | 0.989 | 0/12 → 9/12 → 12/12 | -0.215 → -0.014 → +0.000 | 10/12 → 9/12 → 4/12 | 0/12 → 0/12 |

Bench B runs on the wall clock, so it is not repeatable to the last digit; the three trees were run together, six processes at a time. The first report gave `0.971` / `0.956` (`10/12` / `8/12` at `>= 0.94`) for the first revision; this run gave `0.963` / `0.963` (`10/12` / `9/12`).

---

## 2. Step-by-Step Sleep Ablation Record (Stage-1 Baseline `a28feb6`)

Recorded for the first revision; it located the loss and is kept as the diagnosis record.

| Ablation on `Sleep every 200` | Genomes | Mean (all) | Mean (23 strong) | Worse vs no-sleep | Sign-test `p` | Strong median diff | `forage` share in danger |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline `Sleep every 200` | 30 | 0.738 | 0.736 | 26/30 | 0.00006 | -0.249 | 0.262 |
| Disable `_apply_bg_decay` + `_normalize_bg_weights` | 30 | 0.737 | 0.735 | 26/30 | 0.00006 | -0.249 | 0.263 |
| Disable `_apply_replay_td_bg` (Q replay) | 30 | 0.737 | 0.736 | 26/30 | 0.00006 | -0.241 | 0.263 |
| Disable SAC + EDPC sync | 12 | 0.729 | 0.736 | 10/12 | 0.03857 | -0.233 | 0.271 |
| Disable temporal chains + `IntentMemory.degrade_unused` | 12 | 0.740 | 0.747 | 10/12 | 0.03857 | -0.221 | 0.260 |
| Disable hippocampal `_forget_unstable` | 12 | 0.730 | 0.737 | 10/12 | 0.03857 | -0.237 | 0.270 |
| Disable channel `go_weight` / `nogo_weight` sleep step | 12 | 0.706 | 0.708 | 10/12 | 0.03857 | -0.259 | 0.294 |
| Disable `ActionChannel.habit_strength` only | 30 | 0.881 | 0.882 | 24/30 | 0.00143 | -0.101 | 0.116 |
| Excitatory cortex clustering for `reward >= 0` only | 30 | 0.766 | 0.766 | 26/30 | 0.00006 | -0.216 | 0.234 |
| Both (`no_channel_habit` + `positive_cortex_only`) | 30 | 0.966 | 0.973 | 8/30 | 0.81453 | +0.000 | 0.034 |

The last two rows show the cortical share of the loss. The final tree removes it with the sign instead of the exclusion, and goes further: a stored negative pattern now inhibits `forage` in danger (`forage` share `0.011` against `0.037` on the first revision).

---

## 3. Regression & Suite Coverage

Local run on the final tree (Windows 11, Python 3.12.10, pytest 9.2.0, `SDL_VIDEODRIVER=dummy`). The suites ran while the benches loaded the machine, which matters for one timing test below.

| Check / Suite | Result |
| --- | --- |
| `tests/test_issue85_sleep_choice_and_freeze.py` | `7 passed` (`6.05` s). On the first revision `091c723` the rewritten storage test fails with `Punished forage episodes must consolidate into cortex, not be dropped`; the three new tests fail there for lack of `positive_mass` / `valence` |
| Two-tier / sleep / BG contract pack plus epigenome and factory (`test_qa_pr40_sleep_consolidation.py`, `test_issue13_two_tier.py`, `test_basal_ganglia_integration_spec.py`, `test_emotional_regulation_integration.py`, `test_sleep_consolidation.py`, `test_issue85_sleep_choice_and_freeze.py`, `test_epigenome_snapshot.py`, `test_agent_factory.py`, `test_emergent_evolution_v2.py`) | `130 passed` (`33.89` s) |
| Core `tests/` | `1048 passed, 4 skipped, 1 failed` — three more passes than the first revision (`1045`), the new tests; the single failure is the same as on the base: `test_qa_pr35_sleep_learning.py::test_variance_gate_follows_real_reward_history_per_state` needs the sub-millisecond `time.time()` of Ubuntu CI and cannot pass on the 15.6 ms Windows clock |
| `Demo/Colony chinchillas/tests` | `331 passed, 1 failed` under load; the failure, `test_issue53_trajectory_and_gui.py::test_capped_pygame_loop_advances_simulation`, paces a pygame loop by the wall clock, and the file passes alone (`3 passed`) |
| `Demo/Tamagochi Chinchilla/tests` | `27 passed`; the tracked `saves/*.json` that the tests overwrite were restored |
| `Demo/Virtual company/tests` | `1043 passed, 1 skipped, 2 failed`; both failures are `setarch is required to freeze object-id order` (`test_issue_96_golden.py::test_issue_96_golden_matches_fixtures` and `test_logistics_scenario.py::TestLogisticsTrainer::test_two_periods_with_a_real_agent_repeat_on_the_same_seed`), a Linux-only helper that is absent on Windows, as in the first report |
| Exact-byte procurement golden fixtures | Need `setarch`; the Ubuntu `tests` workflow of this pull request runs them on every push |
| `git diff a28feb6 -- Demo/` (the base of this branch) | Empty |

---

## 4. Colony comparison

`Demo/` is not changed, but the colony uses the same sleep and the same `step`. Bench: `tools/bench_issue_28_colony.py` (`run(..., sim_clock=True)`), 12 animals, 60 simulated minutes, seeds 1–6, on the `Demo/Colony chinchillas` tree of current `origin/main` (with #104 and #105) and three `src/` trees: `a28feb6` (the same as `origin/main`), the first revision `091c723`, and the final tree. A colony run is not bit-stable even with the simulated clock, so the table compares means over the six seeds, not trajectories. The first sleep comes after about 22 simulated minutes, so each animal sleeps about 9 consolidation cycles in a run. Cortex counts are taken over the animals alive at the end.

| Mean over 6 seeds | `a28feb6` | `091c723` | Final |
| --- | ---: | ---: | ---: |
| Deaths (total over 6 seeds) | 22 | 19 | 17 |
| Births (total over 6 seeds) | 108 | 96 | 107 |
| Animals alive at the end | 26.3 | 24.8 | 27.0 |
| Mean stress | 0.046 | 0.043 | 0.042 |
| Food intake | 2.70 | 2.57 | 2.62 |
| Energy at the end | 0.678 | 0.668 | 0.677 |
| Alarm heard share / cascade mean | 0.97 / 3.85 | 0.97 / 3.32 | 0.96 / 3.55 |
| Consolidation cycles per animal | 8.8 | 9.4 | 8.8 |
| Cortical patterns per animal | 89.0 | 41.4 | 83.8 |
| Negative patterns per animal | — | — | 45.4 |

The first revision kept about half of the colony's cortical patterns out of cortex: they came from punished episodes. The final tree stores them again, now with a negative sign, so the count is back near the base and a little over half of the patterns are negative. Colony survival, breeding, stress, feeding and alarm behaviour stay within the run-to-run spread of the base.
