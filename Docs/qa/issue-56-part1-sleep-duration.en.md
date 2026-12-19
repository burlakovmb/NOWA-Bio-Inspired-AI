# QA issue #56 part 1 — colony sleep episode length

Russian: [issue-56-part1-sleep-duration.ru.md](issue-56-part1-sleep-duration.ru.md)

Branch: `team/issue-56-part1-sleep-duration`. HEAD under test: `9a67b8e` (`9a67b8ea1aa9546ffda5603cfd7d5d419000e13b`). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/134. Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/56. Base: `main` `4188705` (`41887058af981e6910e2a74a6dc507bdff419338`). Product code and tests were not changed in this pass. No merge. CI was not waited on.

Machine: Linux, CPython 3.12.3, pytest 9.2.0.

Part 1 DoD used here: lower `SLEEP_RECOVERY_DURATION_FACTOR` from `22.0` to about `8–10` (nominal episode ~10–12 min sim, sleep ≥ wake), update affected tests, keep `src/` untouched, and keep mortality no higher than `main` on equal seeds.

## Verdict

**FAIL**

`9.0` does not raise founder mortality versus `22.0` on a surviving 16-founder colony (0 deaths on seeds 1–4, 5400 s, refill on). The analytical nominal episode is `672 s` (`11.2 min`) and is ≥ the wake interval `403.2 s`.

The living colony does not realize that episode. Median sleep bout is `0.50 s`, mean about `2.1 s`, maximum about `129 s`, and **0** bouts reach `300 s`. Sleep ends while Process S is still about `0.70`, not after recovery to `0.49`. Sleep share ≥ `0.5` on only 2 of 4 seeds. `tests/test_qa_pr36_colony_core.py` lowers the onset wake from `0.95` to `0.92`; at `0.95` and factor `9.0` the animal dies of `sleep_deprivation` on the onset tick, while factor `22.0` still survives. EN/RU notes in `Docs/specs/issue-39-dt-robustness.{en,ru}.md` are not equivalent.

The middle-dev table in the PR (all 16 founders dead of `exhaustion`, mean bout `1.1–2.1 s`) matches a colony whose founders have `genome is None`. That setup is not the standard demo. Founders without a genome lose energy much faster (16 agents, 1800 s: mean energy `0.597` versus `0.965` with `GenomeVector.random`).

## Coverage

- scenarios: 6 passed / 3 failed / 0 not run

| # | Check | Result |
| --- | --- | --- |
| 1 | `git diff main...HEAD`: `src/` empty; diff limited to the factor, touched tests, and issue-39 notes | Pass. `src/` is 0 bytes. 8 files, `+46/−11` |
| 2 | `test_k01_colony_ablation.py` and `test_qa_pr36_colony_core.py`: asserts updated, not weakened | **Fail** on `test_qa_pr36_colony_core.py` (`0.95` → `0.92`). `test_k01_colony_ablation.py` still checks recovery, on the tick after onset |
| 3 | pytest: `Demo/Colony chinchillas/tests/`, `tests/test_k01_*`, `tests/test_k02_*`, `tests/test_qa_pr36_*`, `tests/test_chinchilla_integration.py` | Pass. **428 passed**, 1 pygame warning, 127.86 s |
| 4 | Independent `22.0` vs `9.0` on a surviving colony: 16 founders with genomes, refill on, seeds 1–4, 5400 s, `dt=0.25` | **Fail** on realized episode length and on sleep ≥ wake (2/4 seeds). Mortality pass: 0 vs 0 |
| 5 | `1x` (`dt=0.25`) vs `10x` (`dt=2.5`) on seed 1, 5400 s, plus a 3600 s frozen-clock check | Pass for deaths (0). Sleep share stays close. Births and min energy are not identical |
| 6 | `test_tc30` at `0.95` with factor `9.0` | Pass when the animal is already in a need-sleep bout |
| 7 | EN/RU notes in `Docs/specs/issue-39-dt-robustness.{en,ru}.md` | **Fail.** EN “through issue-39”; RU “до issue-39” |
| 8 | Read-only probe of factor `10.0` after the mortality comparison | Not required for colony deaths (`9.0` deaths = `22.0` deaths = 0). Onset at `0.95` still dies at `10.0` and `8.0` |
| 9 | Dedicated `Docs/specs/issue-56-*.{en,ru}.md` | Out of this PR. Issue comment of 2026-12-19 places the EN/RU spec in part 3 |

## Independent measurement

Harness: `SimulationRunner(seed=seed)`, refill on (`REFILL_DAY_S=600`), `ACTION_HOLD=True`, default `FEAR_CONTAGION_CONFLICT=0.1`, 16 founders alternating F/M, `rng_seed=seed*1000+index`, `genome=GenomeVector.random(Random(seed))`, `action_hold=True`. Factor `22.0` is applied by patching `colony_agent.SLEEP_RECOVERY_DURATION_FACTOR` in the process only. Duration `5400 s`. `1x` uses `tick(0.25)`; `10x` uses `tick(2.5)`, which `SimulationRunner` splits at `MAX_TICK_DT=0.25`.

Death causes in `src/mortality.py` are `exhaustion` and `sleep_deprivation` (plus old age / senescence). Hunger and thirst kill through energy, as `exhaustion`. No founder died in the genome runs, so those cause counters are empty.

### 5400 s, `dt=0.25`, 16 founders with genomes

| Factor | Seed | Founder deaths | Causes | Sleep share | Mean bout s | Median bout s | Max bout s | Bouts ≥ 300 s | Min founder energy | Max Process S |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22.0 | 1 | 0 | — | 0.347 | 1.27 | 0.25 | 124.25 | 0 | 0.345 | 0.900 |
| 22.0 | 2 | 0 | — | 0.244 | 1.43 | 0.25 | 128.75 | 0 | 0.570 | 0.900 |
| 22.0 | 3 | 0 | — | 0.288 | 1.43 | 0.25 | 129.00 | 0 | 0.290 | 0.900 |
| 22.0 | 4 | 0 | — | 0.369 | 1.55 | 0.25 | 128.75 | 0 | 0.267 | 0.900 |
| **9.0** | 1 | 0 | — | **0.554** | 2.32 | 0.50 | 127.25 | 0 | 0.904 | 0.706 |
| **9.0** | 2 | 0 | — | **0.387** | 2.16 | 0.50 | 129.00 | 0 | 0.261 | 0.900 |
| **9.0** | 3 | 0 | — | **0.468** | 1.79 | 0.50 | 128.75 | 0 | 0.272 | 0.900 |
| **9.0** | 4 | 0 | — | **0.560** | 2.13 | 0.50 | 128.25 | 0 | 0.913 | 0.705 |

Aggregates over seeds 1–4: deaths `0` vs `0`; mean sleep share `0.312` → `0.492`; mean bout `1.42 s` → `2.10 s`; worst min founder energy `0.267` → `0.261`.

Nominal clock: wake interval `403.2 s`. Continuous episode `6048/22 = 274.9 s` (`4.58 min`, sleep < wake) and `6048/9 = 672 s` (`11.2 min`, sleep ≥ wake). Realized bouts stay far below both numbers.

On seed 1, `90%` of `9.0` bouts last ≤ `0.75 s`; `19715/20594` last ≤ `1 s`. Bouts ≥ `60 s` carry `60%` of sleep time, but none reach `300 s`.

### Why bouts stay short

A 1800 s seed-1 colony at factor `9.0` recorded `3873` sleep-end events. At every end Process S was still ≥ `0.49` (median `0.700`). Only `161/3873` ends had hunger ≥ `0.60` or thirst ≥ `0.58`. After the flag dropped, `current_action` was `eat` (`1407`), `rest` (`851`), `hide` (`293`), `play` (`273`), and other waking actions. `is_sleeping` was also seen together with `eat`, `drink`, `run_wheel`, and other non-sleep actions. The bout is cut by a new action while Process S is still at onset, not by finishing the `0.70 → 0.49` recovery and not mainly by the hunger/thirst penalty wake.

### `1x` vs `10x`, seed 1, 5400 s, wall clock free

| Factor | dt | Founder deaths | Sleep share | Mean bout s | Min founder energy | Births | Max Process S |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22.0 | 0.25 | 0 | 0.347 | 1.27 | 0.345 | 51 | 0.900 |
| 22.0 | 2.5 | 0 | 0.355 | 1.28 | 0.334 | 44 | 0.900 |
| 9.0 | 0.25 | 0 | 0.554 | 2.32 | 0.904 | 29 | 0.706 |
| 9.0 | 2.5 | 0 | 0.538 | 2.31 | 0.372 | 30 | 0.887 |

Sleep share and mean bout stay close. Births and min energy do not match. The colony also depends on `time.time`.

### Frozen `time.time`, seed 1, 3600 s

| Factor | dt | Deaths | Sleep share | Min energy | Births | Max Process S |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 9.0 | 0.25 | 0 | 0.508 | 0.897 | 8 | 0.708 |
| 9.0 | 2.5 | 0 | 0.508 | 0.856 | 15 | 0.709 |
| 22.0 | 0.25 | 0 | 0.354 | 0.927 | 11 | 0.706 |
| 22.0 | 2.5 | 0 | 0.355 | 0.897 | 31 | 0.724 |

Sleep share matches within `0.002`. Births still differ at both factors, so this is not a new `9.0`-only split.

### Diagnostic: founders without a genome, 5400 s

Same 16 ids and seeds, `genome` left at the default `None`. All 16 founders died of `exhaustion` at both factors (seed 1: first death `2638 s` at `22.0`, `2835 s` at `9.0`). Mean bout `1.07–1.93 s`. This is the shape of the PR table, and it is not a surviving demo colony.

## Boundary checks

`test_tc30` starts already in need-sleep, `dt=0.1`, wake `0.95 + drop*0.5`. At factor `9.0` the animal stays alive and Process S falls below `0.95`. Exact `0.95` also survives if the bout is already open. `0.9501` dies of `sleep_deprivation` at `22.0`, `10.0`, and `9.0`.

Onset tick, `physiology_as_policy=False`, start wake `0.95`, `dt=0.1`:

| Factor | Dead | Cause | Process S after |
| --- | --- | --- | --- |
| 22.0 | no | — | 0.949976 |
| 10.0 | yes | `sleep_deprivation` | 0.950017 |
| 9.0 | yes | `sleep_deprivation` | 0.950021 |
| 8.0 | yes | `sleep_deprivation` | 0.950024 |

On the onset tick, waking pressure is applied before recovery. At `9.0` and `dt=0.1`, Process S still rises slightly (`0.92 → 0.920021`). The next `1.0 s` of sleep then lowers it. Colony max Process S in the genome runs stayed ≤ `0.900`, so this cliff did not add founder deaths in the 5400 s matrix. It is still a behaviour change versus `main`, and the `0.95` fixture in `test_qa_pr36_colony_core.py` now dies (`current_action=dead`).

`test_k01_colony_ablation.py::test_policy_flag_off_keeps_historical_context_and_forces_sleep` still asserts that Process S falls, on the following `1.0 s` tick. That matches the onset-tick order.

Analytical unit test `test_nominal_sleep_episode_length_meets_issue_56_targets` checks the formula, not a colony bout. The file has no trailing newline.

## Defects

`[HIGH]` Realized colony sleep episodes at factor `9.0` are not ~10–12 min. Median `0.50 s`, mean `1.79–2.32 s`, max `129 s`, `0` bouts ≥ `300 s` on seeds 1–4. Sleep ends at Process S ≈ `0.70`. Sleep share ≥ `0.5` on seeds 1 and 4 only (`0.554`, `0.560`); seeds 2 and 3 are `0.387` and `0.468`.

`[HIGH]` Onset at Process S `0.95`, `dt=0.1`, dies of `sleep_deprivation` at factor `9.0`. Factor `22.0` survives the same tick. `10.0` does not remove the cliff.

`[MEDIUM]` `tests/test_qa_pr36_colony_core.py::test_flag_off_keeps_body_gate_and_flag_on_leaves_choice` changes start wake from `0.95` to `0.92`. The original `0.95` case now fails because the animal is dead, not because the sleep gate changed.

`[MEDIUM]` `Docs/specs/issue-39-dt-robustness.en.md` says the colony value was `22.0` **through** issue-39. The Russian sibling says **до** issue-39. Those are different claims. The constant table is aligned (`22.0` issue-39; `9.0` since #56 part 1).

`[LOW]` `Demo/Colony chinchillas/tests/test_issue_56_sleep_duration.py` has no trailing newline.

## Recommendations

Keep the mortality result: on a genome demo colony, `9.0` did not kill founders that `22.0` kept alive. Do not treat the PR table of 16/16 `exhaustion` deaths as the surviving-colony check.

Restore the `0.95` onset fixture or record the new death as an expected change. Align the EN/RU issue-39 sentences. If part 1 must deliver 10–12 min bouts in the living colony, the recovery constant alone is not enough: bouts currently abort at onset with another action.

Factor `10.0` is not needed to repair colony deaths in this matrix. It also does not keep an onset animal alive at `0.95`.

## Readiness

Not ready to merge as part 1 against the episode-length and sleep ≥ wake targets, the `0.95` onset regression, the weakened `qa_pr36` fixture, and the EN/RU note mismatch. Founder mortality on the surviving 16-animal colony is not worse than `22.0` on seeds 1–4.
