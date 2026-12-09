# QA issue #85 — periodic sleep context-contingent choice margin and waking `NO_ACTION` freeze

Russian: [issue-85-sleep-choice-and-freeze.ru.md](issue-85-sleep-choice-and-freeze.ru.md)

Branch: `fix/issue-85-sleep-choice-and-freeze`. Base: `origin/main` `a28feb6`. Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/85. Spec: [issue-85-sleep-choice-and-freeze.en.md](../specs/issue-85-sleep-choice-and-freeze.en.md).

Machine: Python 3.12.10, pytest 9.2.0.

## Verdict

**PASS** across all checklist items:
- Periodic sleep no longer cuts learned danger evasion by `0.20..0.32` (Bench A `sleep_200` mean `0.738 → 0.963`, paired median difference `-0.232 → -0.010`; Bench B `sleep_200` mean `0.721 → 0.956`, `>= 0.94`: `0/12 → 8/12`).
- Extended 3× lifetime horizon (`4800` decisions = `24` sleep cycles across 30 genomes) holds `0.973` mean (`0.978` median, `0/30` freezes), exceeding the no-sleep 3× mean (`0.966`).
- Waking `NO_ACTION` gate freezes in high-`af_decay_stress` genomes (`seeds 10, 20, 26`) drop from `83%..100%` to `0.0%` (`evade = 0.906, 0.987, 0.977`), raising the 30-genome no-sleep mean from `0.862` to `0.971` while preserving `NOWA_STRICT_LEARNING=1` (zero waking stable-tier writes).
- All 5 exact-byte procurement golden fixtures (`Demo/Virtual company/tests/test_issue_96_golden.py`) match byte-for-byte with zero `Demo/` edits, as confirmed by the Ubuntu `tests` workflow of this pull request, and line-level diff overlap with [issue #23](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/23) is empty.

---

## 1. Benchmark Comparison (`origin/main` `a28feb6` vs Branch)

### 1.1 Bench A — 30 random genomes, 1× horizon (1600 decisions, blocks 6–8, counter clock)

| Arm | Pre-fix mean | Post-fix mean | Pre-fix median | Post-fix median | Pre-fix `>= 0.90` | Post-fix `>= 0.90` | Pre-fix median diff vs no-sleep | Post-fix median diff vs no-sleep | Pre-fix freezes (`NA > 0.25`) | Post-fix freezes (`NA > 0.25`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `No sleep` | 0.862 | 0.971 | 0.988 | 0.998 | 23/30 | 29/30 | — | — | 4/30 | 1/30 |
| `Sleep every 200` (`cycles=3`, `300` s) | 0.738 | 0.963 | 0.736 | 0.980 | 0/30 | 29/30 | -0.232 (-0.249 strong) | -0.010 (-0.012 strong) | 0/30 | 0/30 |
| `Sleep 512 / 256` (`hip=512`, `replay=256`) | 0.728 | 0.959 | 0.731 | 0.975 | 0/30 | 29/30 | -0.245 (-0.260 strong) | -0.010 (-0.012 strong) | 0/30 | 0/30 |

Former freezing genomes (`seeds 6, 10, 20, 26`) in blocks 6–8:

| Genome | `af_decay_stress` | Pre-fix `No sleep` evade (`NA`) | Post-fix `No sleep` evade (`NA`) | Pre-fix `Sleep 200` evade (`NA`) | Post-fix `Sleep 200` evade (`NA`) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `seed 6` | 0.815 | 0.289 (0.697) | 0.512 (0.452) | 0.749 (0.000) | 0.912 (0.000) |
| `seed 10` | 0.864 | 0.080 (0.906) | 0.906 (0.000) | 0.720 (0.000) | 0.933 (0.000) |
| `seed 20` | 0.878 | 0.000 (1.000) | 0.987 (0.000) | 0.737 (0.000) | 0.950 (0.000) |
| `seed 26` | 0.865 | 0.060 (0.939) | 0.977 (0.000) | 0.728 (0.000) | 0.939 (0.000) |

*(Note on `seed 6` without sleep: in addition to `af_decay_stress = 0.815`, `seed 6` draws a high `lr_similarity_threshold` on a 128-slot FIFO hippocampus, starving waking recall when sleep never consolidates patterns; with periodic sleep it reaches `0.912` at 1× and `0.964` at 3× with `0.000` `NO_ACTION`.)*

### 1.2 Bench A — 3× extended horizon (30 genomes, 4800 decisions = 24 sleeps, blocks 22–24)

| Arm | Pre-fix mean | Post-fix mean | Pre-fix median | Post-fix median | Post-fix median diff vs no-sleep | Pre-fix freezes (`NA > 0.25`) | Post-fix freezes (`NA > 0.25`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `No sleep (3×)` | 0.858 | 0.966 | 0.992 | 0.996 | — | 4/30 | 1/30 |
| `Sleep every 200 (3×)` | 0.745 | 0.973 | 0.746 | 0.978 | -0.002 | 0/30 | 0/30 |

### 1.3 Bench B — 12 seeds, 1500 decisions, wall clock (`sleep_duration_seconds=0`, blocks 8–10)

| Arm | Pre-fix mean | Post-fix mean | Pre-fix `>= 0.94` | Post-fix `>= 0.94` | Pre-fix range | Post-fix range | Strong-learner median diff | Freezes (`NA > 0.25`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `No sleep` | 0.894 | 0.971 | 9/12 | 10/12 | 0.289..1.000 | 0.754..1.000 | — | 0/12 |
| `Sleep every 200` | 0.721 | 0.956 | 0/12 | 8/12 | 0.661..0.761 | 0.893..1.000 | -0.030 (was -0.262) | 0/12 |

---

## 2. Step-by-Step Sleep Ablation Record (Stage-1 Baseline `a28feb6`)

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

---

## 3. Regression & Suite Coverage

Local re-verification on the final tree (Windows 11, Python 3.12.10, pytest 9.2.0, `SDL_VIDEODRIVER=dummy`). The `a28feb6` baseline was measured in a separate `git worktree` of the same commit.

| Check / Suite | Result |
| --- | --- |
| `tests/test_issue85_sleep_choice_and_freeze.py` | `4 passed` (`5.88` s; `6.48` s on Python 3.14.7) |
| Core two-tier / sleep / BG contract pack (`test_qa_pr40_sleep_consolidation.py`, `test_issue13_two_tier.py`, `test_basal_ganglia_integration_spec.py`, `test_emotional_regulation_integration.py`, `test_sleep_consolidation.py`, `test_issue85_sleep_choice_and_freeze.py`) | `71 passed` (`13.67` s) |
| Core `tests/` (`test_mcp_http.py` + `test_external_interaction_layer.py` included) | Branch `1045 passed, 4 skipped, 1 failed` (`148.39` s); baseline `a28feb6` `1041 passed, 4 skipped, 1 failed` (`141.42` s) — the four extra passes are the new issue-85 tests, and the single failure is identical on both: `test_qa_pr35_sleep_learning.py::test_variance_gate_follows_real_reward_history_per_state` needs the sub-millisecond `time.time()` of Ubuntu CI and cannot pass on the 15.6 ms Windows clock |
| `Demo/Colony chinchillas/tests` | `332 passed` (`44.22` s) |
| `Demo/Tamagochi Chinchilla/tests` | `27 passed` (`1.02` s) |
| `Demo/Virtual company/tests` | `1043 passed, 1 skipped, 2 failed` (`152.99` s); both failures are `setarch is required to freeze object-id order` (`test_issue_96_golden.py::test_issue_96_golden_matches_fixtures` and `test_logistics_scenario.py::TestLogisticsTrainer::test_two_periods_with_a_real_agent_repeat_on_the_same_seed`), a Linux-only helper that is absent on Windows |
| `Demo/Virtual company/tools/golden_issue_96.py --check --include-long` (all 5 frozen worker captures) | Requires `setarch`, so it cannot run on Windows; the Ubuntu `tests` workflow of pull request #106 ran `test_issue_96_golden.py` green, which is the exact byte-for-byte comparison |
| GitHub Actions `tests` (Ubuntu, Python 3.12) | `passed` (`9m10s`), run [48332978380](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/48332978380) — the full suite, `Demo/` trees and the `setarch`-gated golden and logistics-repeat tests included |
| `git diff origin/main -- Demo/ src/agent_factory.py` | Empty (`0` bytes; zero conflict with issue #23) |

### 3.1 Bench A re-measurement on the final tree

An independent re-run of the Bench A harness (30 genomes, 1600 decisions, blocks 6–8, `cycles=3` / `300` s every 200 decisions) reproduced the tables of section 1.1 exactly:

| Arm | Mean | Median | `>= 0.90` | Freezes (`NA > 0.25`) |
| --- | ---: | ---: | ---: | ---: |
| `No sleep` (1600 decisions) | 0.971 | 0.998 | 29/30 | 1/30 |
| `Sleep every 200` (1600 decisions) | 0.963 | 0.980 | 29/30 | 0/30 |
| `No sleep` (4800 decisions, 3×) | 0.966 | 0.996 | 29/30 | 1/30 |
| `Sleep every 200` (4800 decisions, 3×) | 0.973 | 0.979 | 30/30 | 0/30 |

Per-genome values match as well, for example `seed 6`: `0.512` (`NA 0.452`) without sleep and `0.912` (`NA 0.000`) with sleep, against `0.289 (0.697)` / `0.749 (0.000)` on `a28feb6`; on the 3× horizon the same genome holds `0.320` (`NA 0.672`) without sleep and `0.964` (`NA 0.000`) with sleep, matching the `0.964` quoted in the note to section 1.1. The only difference from section 1.2 is the 3× sleep median, `0.979` here against `0.978` there: the median falls between two neighbouring genomes.
