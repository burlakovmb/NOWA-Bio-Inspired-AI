# QA issue #56 part 1 — colony sleep episode length

Russian: [issue-56-part1-sleep-duration.ru.md](issue-56-part1-sleep-duration.ru.md)

Branch: `team/issue-56-part1-sleep-duration`. HEAD under test: `f365a6f` (`f365a6f7e32b1320794e91d4a2540cb431740a33`). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/134. Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/56. Round 2. Product code and tests were not changed in this pass. No merge. CI was not waited on.

Machine: Linux, CPython 3.12.3, pytest 9.2.0.

Part 1 DoD used here: lower `SLEEP_RECOVERY_DURATION_FACTOR` from `22.0` to about `8–10` (nominal episode ~10–12 min sim, sleep ≥ wake), keep `src/` untouched, restore the Round 1 defects, and keep mortality no higher than `22.0` on equal seeds.

## Verdict

**FAIL**

Round 1 defects that are closed: `src/` is untouched; `tests/test_qa_pr36_colony_core.py` is back on Process S `0.95`; onset at `0.95` no longer dies of `sleep_deprivation` at `dt=0.1`, `0.25`, and `2.5`; a well-fed lone agent holds one need-sleep bout from `0.71` through below `0.49` in `704 s`; foreign `ACTION_HOLD` on `eat` / `drink` / `rest` no longer cuts that bout at `0.70`; EN/RU issue-39 notes match; the issue-56 test file ends with a newline. pytest is **426 passed**.

The living colony still does not realize a ~10–12 min episode. At factor `9.0`, `dt=0.25`, seeds 1–4, founder median bout is `39.9–72.3 s`, max `126.5–128.8 s`, and **0** founder bouts reach `300 s` or `540 s`. Founder sleep share is ≥ `0.5` on seed 3 only (`0.502`); seeds 1, 2, and 4 are `0.250`, `0.436`, and `0.339`. A 3600 s seed-1 colony at `9.0` recorded `184` bout ends: `174` penalty-band hunger/thirst, `10` `hide`, **0** recoveries below `0.49`. Median end Process S was `0.692`.

Two Option A holes remain. A well-fed agent whose Process S approaches `0.70` from below can stall just under onset, because the crossing tick restores the pre-tick value and then fails the `≥ 0.70` bout test. Under colony default `ACTION_HOLD=True`, `panic_hide` marks the hold interrupted and leaves the animal asleep.

## Coverage

- scenarios: 6 passed / 4 failed / 0 not run

| # | Check | Result |
| --- | --- | --- |
| 1 | `git diff origin/main..HEAD -- src/` empty; Round 1 fixtures and notes | Pass. `src/` is 0 bytes. Three-dot PR scope is 9 files. `qa_pr36` stays at `0.95`. Issue-39 EN/RU notes match. Issue-56 test file has a trailing newline. `test_issue_95_*` still checks that a real bout clears a drink walk |
| 2 | Bug #1: onset at `0.95` and just crossing `0.70` at `dt=0.1/0.25/2.5` | **Fail** on natural crossing. Onset at `0.95` passes. Well-fed no-genome climb stalls at `0.69989` and never sleeps |
| 3 | Bug #2: foreign hold, lone bout `540–780 s`, interrupts, voluntary sleep | **Fail** on `panic_hide` with `ACTION_HOLD=True`. Lone bout, foreign holds, hunger/thirst wake, death, and voluntary sleep pass |
| 4 | Independent surviving colony, 16 genome founders, refill on, 5400 s, seeds 1–4 `dt=0.25` plus seed 1 `dt=2.5`, `22.0` vs `9.0` | **Fail** on realized episode length and sleep ≥ wake. Mortality pass: 0 vs 0. Median bout is no longer ~0.5 s |
| 5 | pytest: `Demo/Colony chinchillas/tests/`, `tests/test_k01_*`, `tests/test_k02_*`, `tests/test_qa_pr36_*`, `tests/test_chinchilla_integration.py` | Pass. **426 passed**, 1 pygame warning, 88.04 s |
| 6 | `1x` vs `10x` seed 1, 5400 s | Pass for deaths (0). Sleep share stays in the same band. Max bout at `dt=2.5` is `302.5 s` at `9.0` |
| 7 | Round 1 fixture / docs defects | Pass. `0.95` restored. EN/RU notes synchronized. Trailing newline present |
| 8 | Dedicated `Docs/specs/issue-56-*.{en,ru}.md` | Out of this PR. Issue comment of 2026-12-19 places the EN/RU spec in part 3 |

## Diff and scope

`git diff origin/main..HEAD -- src/` is empty. Current `origin/main` is `c23bb87`, ahead of merge-base `4188705`, so the two-dot diff also shows issue-124 files that landed on `main` after the branch point. The PR three-dot scope (`origin/main...HEAD`) is:

- `Demo/Colony chinchillas/src/colony_agent.py`
- `Demo/Colony chinchillas/tests/test_issue23_colony_genes.py`
- `Demo/Colony chinchillas/tests/test_issue_56_sleep_duration.py`
- `Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py`
- `Demo/Colony chinchillas/tests/test_nowa_agent.py`
- `Docs/qa/issue-56-part1-sleep-duration.{en,ru}.md`
- `Docs/specs/issue-39-dt-robustness.{en,ru}.md`

`tests/test_qa_pr36_colony_core.py` is unchanged versus `main` and still starts the sleepy fixture at `0.95`. `test_real_sleep_alarm_and_flee_reflex_still_clear_walk` now starts at wake `0.25`, builds the drink walk, then raises Process S to `0.80`. The official test still asserts that the real bout clears `_travel_action`. Starting at `0.80` now opens need-sleep on the first tick, so the rewrite keeps the walk-cancel check.

## Bug #1 — onset waking pressure

Independent lone-agent probe, factor `9.0`, `physiology_as_policy=False`, start Process S `0.95`:

| dt | Dead | Cause | Process S after | Sleeping | Expected after recovery only |
| ---: | --- | --- | ---: | --- | ---: |
| 0.1 | no | — | 0.949969 | yes | 0.949969 |
| 0.25 | no | — | 0.949922 | yes | 0.949922 |
| 2.5 | no | — | 0.949219 | yes | 0.949219 |
| runner `tick(2.5)` | no | — | 0.949219 | yes | — |

The onset tick applies recovery only. Waking pressure is not added. The animal stays alive.

Waking ticks below `0.70` still accumulate the nominal increment. Start `0.40`: `dt=0.1` → `0.400052`, `dt=0.25` → `0.400130`, `dt=2.5` → `0.401302`.

Just crossing `0.70` fails for a well-fed agent with default accumulation. Start `0.69997`, `dt=0.1`: after the tick Process S is `0.69997`, `is_sleeping=False`. A climb from `0.20` with hunger/thirst clamped at `0.10` reaches `0.69989` and stays there for the rest of 2500 s. The same stall appears with `physiology_as_policy=False`. Cause: the tick applies waking, sees `≥ 0.70`, restores the pre-tick value below `0.70`, then `_need_sleep_requires_bout()` is false, so sleep never starts. A genome founder can jump onto `0.700001` and sleep; a free-needs no-genome agent slept at `967.75 s` after thirst rose. Natural onset is therefore not reliable.

## Bug #2 — bout hold, foreign `ACTION_HOLD`, interrupts

Well-fed lone agent, start `0.71`, factor `9.0`: continuous need-sleep until Process S `< 0.49`. Elapsed `704.0 s` at `dt=0.25` and at `dt=0.1`. That sits inside `540–780 s`.

Foreign hold before onset, then Process S `0.72`, hunger/thirst clamped at `0.10`:

| Hold at onset | Hold remaining s | Bout s | Premature exit | Wake at end |
| --- | ---: | ---: | --- | ---: |
| `eat` | 50.8 | 736.0 | no | 0.490000 |
| `drink` | 8.7 | 736.0 | no | 0.490000 |
| `rest` | 52.9 | 736.0 | no | 0.490000 |

The bout stays open through `0.70` and ends only after Process S `< 0.49`.

Hunger `0.60` and thirst `0.58` wake a need bout whose Process S is still `~0.748`. Energy `0.0` ends sleep with `exhaustion` / `current_action=dead`. Voluntary `sleep` at Process S `0.40` does not set `_sleep_entered_by_need`; the next `explore` tick leaves sleep.

`panic_hide` depends on `ACTION_HOLD`. With `action_hold=False`, high stress after perceive executes `hide` and clears the need bout. With colony default `action_hold=True`, the same stimulus sets `_hold_end_reason=interrupted` and the animal remains `is_sleeping=True`, `current_action=sleep`. A two-agent runner tick where the sleeper heard `alarm_call` also stayed asleep.

## Independent colony measurement

Harness: `SimulationRunner(seed=seed)`, refill on, `ACTION_HOLD=True`, default `PHYSIOLOGY_AS_POLICY=True`, 16 founders alternating F/M, `rng_seed=seed*1000+index`, `genome=GenomeVector.random(Random(seed))`. Factor `22.0` patches `colony_agent.SLEEP_RECOVERY_DURATION_FACTOR` in process only. Duration `5400 s`. `dt=0.25` is `tick(0.25)`; `dt=2.5` is `tick(2.5)`, split by `MAX_TICK_DT=0.25`. Founder sleep share counts living founder samples with `is_sleeping`. Colony clocks still depend on `time.time`.

### 5400 s, `dt=0.25`, founder metrics

| Factor | Seed | Founder deaths | Founder sleep share | Median bout s | Max bout s | Bouts ≥ 300 s | Bouts ≥ 540 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22.0 | 1 | 0 | 0.177 | 28.6 | 122.8 | 0 | 0 |
| 22.0 | 2 | 0 | 0.338 | 59.3 | 127.5 | 0 | 0 |
| 22.0 | 3 | 0 | 0.334 | 33.0 | 128.5 | 0 | 0 |
| 22.0 | 4 | 0 | 0.223 | 31.8 | 128.8 | 0 | 0 |
| **9.0** | 1 | 0 | **0.250** | 39.9 | 127.5 | 0 | 0 |
| **9.0** | 2 | 0 | **0.436** | 59.0 | 126.5 | 0 | 0 |
| **9.0** | 3 | 0 | **0.502** | 44.0 | 128.8 | 0 | 0 |
| **9.0** | 4 | 0 | **0.339** | 72.3 | 128.0 | 0 | 0 |

All-living sleep share at `9.0`, same seeds: `0.133`, `0.346`, `0.421`, `0.228`. Max Process S reached `0.900` in every 5400 s row. Founder deaths `0` vs `0`.

The Round 1 median of `0.50 s` is gone. Median founder bouts are tens of seconds. Max founder bout stays near `129 s` at `dt=0.25`. No founder bout reaches the nominal `672 s`.

### `dt=2.5`, seed 1, 5400 s

| Factor | Founder deaths | All-living sleep share | Median bout s | Max bout s | Bouts ≥ 300 s | Bouts ≥ 540 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 22.0 | 0 | 0.094 | 50.0 | 277.5 | 0 | 0 |
| 9.0 | 0 | 0.149 | 75.0 | 302.5 | 11 | 0 |

Deaths stay 0. Sleep share stays close to the `dt=0.25` all-living seed-1 values (`0.090` and `0.133`).

### Why colony bouts still end near onset

Seed 1, factor `9.0`, 3600 s, all living animals: `184` sleep-end events. `174` ended in the hunger/thirst penalty band (`current_action=rest`). `10` ended in `hide`. `0` ended with Process S `< 0.49`. Median end Process S `0.692`. Every end still had Process S `≥ 0.49`.

A well-fed isolated agent can finish `0.70 → 0.49`. The living colony still leaves sleep near onset, now mainly through the penalty band and `hide`, and still never holds a founder bout for `540 s` at `dt=0.25`.

## Defects

`[HIGH]` Living-colony sleep episodes at factor `9.0` are not ~10–12 min. Founder median `39.9–72.3 s`, max `126.5–128.8 s`, `0` bouts ≥ `300 s` or `540 s` on seeds 1–4 at `dt=0.25`. Founder sleep share ≥ `0.5` on seed 3 only.

`[HIGH]` Natural crossing of Process S `0.70` can stall. A well-fed default-rate agent climbs to `0.69989` and never enters need-sleep. The crossing tick restores the pre-tick value and then skips the bout.

`[HIGH]` `panic_hide` does not wake a need-sleep bout when `ACTION_HOLD=True`, the colony default. The hold ends as `interrupted`; `is_sleeping` stays true.

`[MEDIUM]` Colony bout ends in the 3600 s sample are hunger/thirst (`174`) or `hide` (`10`), with median end Process S `0.692` and `0` recoveries to `< 0.49`. Penalty wake is allowed, but the realized colony episode is still far below the part 1 target.

## Closed Round 1 items

- Onset at `0.95`, `dt=0.1`, factor `9.0`: alive, Process S falls.
- `test_qa_pr36_colony_core.py` fixture is `0.95` again.
- Issue-39 EN/RU notes both keep historical `22.0` and the `#56` update to `9.0`.
- `test_issue_56_sleep_duration.py` has a trailing newline.
- Foreign `eat` / `drink` / `rest` hold no longer cuts a well-fed need bout at `0.70`.
- pytest **426 passed**.

## Readiness

Not ready to merge as part 1. Mortality on the surviving 16-founder colony is not worse than `22.0` on seeds 1–4. The `0.95` death cliff is closed, and the `0.50 s` median abort is gone. Realized colony episodes, sleep ≥ wake, natural `0.70` onset, and `panic_hide` under `ACTION_HOLD` still fail.
