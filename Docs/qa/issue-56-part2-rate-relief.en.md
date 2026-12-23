# QA issue #56 part 2 — rate-based eat/drink relief and groom/rest calming

Russian: [issue-56-part2-rate-relief.ru.md](issue-56-part2-rate-relief.ru.md)

Branch: `team/issue-56-part2-rate-relief`. Round 2 HEAD under test: `bd2f3d0` (`bd2f3d0fc7f456df5bd74743e38561bf20b596c2`). Round 1 HEAD was `1fec64d` (`1fec64daae7bca6f74dba13bfae80fec9fd05d1c`). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/140. Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/56. Product code and tests were not changed in this pass. No merge. CI was not waited on.

Machine: Linux, CPython 3.12.3, pytest 9.2.0.

Part 2 DoD used here: held `eat` / `drink` deliver `EAT_RELIEF` / `DRINK_RELIEF` and one bite as a rate over the bout at `dt=0.25`, `1.25`, and `2.5`; `groom_self` / `rest` calming is the same kind of rate; `ACTION_HOLD=False` keeps the one-shot effect; `_must_wake_to_drink_or_eat` still wakes starving animals; 300 s starvation stress onset matches at 1x and 5x; `src/` stays untouched; mortality on the 16-founder colony is no worse than `main`.

## Verdict

**FAIL**

Round 2 closes both Round 1 HIGH repros. Seed `101` already on `bowl_pellets`, eat duration `56.8166 s`, stays on the bowl and delivers hunger relief `0.48` and food `0.006` at `dt=0.25`, `1.25`, and `2.5`. Seed `77` from `floor`, eat duration `18.9845 s`, walks to `bowl_pellets` and delivers the same full meal at all three dt values. A held eat or a forced `14 s` drink stays on the resource past `STUCK_MOVE_TIMEOUT_S=10.0`. A blocked explore still unsticks at `10.0 s`, and a blocked eat walk still takes a forced `_maybe_move_position` at `10.0 s`.

The hold timer still spends travel time. `_maintain_action_hold` restores the uneaten remainder only after the animal is already on the bowl or the waterer. If the walk lasts longer than the sampled bout, the hold ends as `completed` with relief `0` and bite `0`. Drink samples are `4–10 s`, and `MIN_ACTION_MOVE_INTERVAL_S=1.25` spaces the hops, so this already happens at colony `dt=0.25`.

Surviving-colony deaths stay `0`, and the post-fix PR table reproduces. `git diff origin/main...HEAD -- src/` is empty. The full pytest run is green. One colony-plus-k02 run failed the unseeded reward floor in `tests/test_k02_decide_act_learn.py`; a rerun of that command passed.

## Coverage

Round 2 scenarios: 5 passed / 1 failed / 0 not run. The failed scenario is rate relief on a natural travel bout.

| # | Check | Result |
| --- | --- | --- |
| 1 | `src/` untouched versus the PR base | Pass for the PR three-dot scope. `git diff origin/main...HEAD -- src/` is empty. Two-dot `git diff origin/main..HEAD -- src/` is 5677 bytes because this branch starts at `d157022` and `origin/main` is `7a8a79d`. The PR itself does not edit `src/`. |
| 2 | Round 1 HIGH #1 and HIGH #2, plus travel remainder edges | **Fail**. The two named repros pass. A natural drink whose walk outlasts the sampled bout delivers `0` relief. |
| 3 | Unstick still moves a stuck animal and leaves a stationary meal alone | Pass. |
| 4 | Surviving colony, seeds 1–4 at `dt=0.25` and seed 1 at `dt=2.5` | Pass. Deaths `0`. Rows match the post-fix PR table. |
| 5 | pytest | Full suite: **2672 passed**, 12 skipped, 0 failed, 721.90 s. Colony subset plus `test_k01_*`, `test_k02_*`, `test_qa_pr36_*`, `test_chinchilla_integration.py`: first run **441 passed, 1 failed**; rerun **442 passed**. The failed test is the unseeded k02 reward floor. |

## Diff and scope

HEAD `bd2f3d0fc7f456df5bd74743e38561bf20b596c2`. Merge-base with `origin/main` is `d1570226ac687c0835bdd7afaa5a52b4aa2cfc31`. Round 2 commit `bd2f3d0` changes only:

- `Demo/Colony chinchillas/src/colony_agent.py`
- `Demo/Colony chinchillas/tests/test_issue_56_rate_relief.py`

Three-dot scope versus `origin/main` also still contains the Round 1 product files, the k02 reward assert, and the Round 1 QA reports.

The fix samples the meal before the walk, starts the rate clock only at the bowl or the waterer, skips `_unstick_position` while a held meal is on that resource, and on the first resource tick sets `_action_hold_s` to at least the uneaten remainder.

## Round 1 HIGH repros

Independent probe, metabolism and unmet-need cost frozen, real sampled duration, hold run until it ends. `EAT_RELIEF=0.48`, bite `0.006`.

Seed `101`, start `bowl_pellets`, duration `56.8166 s`:

| dt | Hunger relief | Food taken | End position |
| ---: | ---: | ---: | --- |
| 0.25 | 0.480000 | 0.006000 | `bowl_pellets` |
| 1.25 | 0.480000 | 0.006000 | `bowl_pellets` |
| 2.5 | 0.480000 | 0.006000 | `bowl_pellets` |

The eater stays on `bowl_pellets` through the bout, including past `10 s`.

Seed `77`, start `floor`, duration `18.9845 s`:

| dt | Hunger relief | Food taken | Path |
| ---: | ---: | ---: | --- |
| 0.25 | 0.480000 | 0.006000 | `floor` → `bowl_pellets` |
| 1.25 | 0.480000 | 0.006000 | `floor` → `bowl_pellets` |
| 2.5 | 0.480000 | 0.006000 | `floor` → `bowl_pellets` |

Drink from `floor`, seeds `3`, `11`, `21`, `42`, `77`, and `101`, delivers `DRINK_RELIEF=0.62` and water `0.006` at all three dt values. Seed `77` drink duration is `5.2674 s`. At `dt=2.5` the second tick lands on `waterer` and the remainder restore keeps the hold open.

A forced `14 s` drink that starts on `waterer` stays there and delivers `0.62` and `0.006` at all three dt values.

## Remainder restore and travel edges

Seed `77`, `dt=0.25`, start `floor`. Travel ticks leave `_hold_bout_elapsed_s=0` and spend `_action_hold_s`. The first bowl tick at `t=1.25` sets elapsed to `0.25` and restores `_action_hold_s` to `18.7345`, which is duration minus the first meal slice. After arrival, `_action_hold_s` stays at least the uneaten remainder.

| Edge | Result |
| --- | --- |
| Interrupt during travel | Seed `77` from `floor`, `alarm_call` on the next tick while still on `floor`. Hold ends `interrupted`. Duration, bout action, elapsed, and fraction clear. Hunger stays `0.95`. |
| Empty bowl on arrival | Both bowls `0`, seed `77` from `floor`. Animal reaches `bowl_pellets`, hunger relief `0`, food `0`, rate fields clear when the bout ends. `_at_meal_resource` is true from the zone alone, so the meal clock still runs on an empty bowl. |
| Empty pellets, hay stocked | Seed `77` from `floor` walks to `bowl_hay` and delivers `0.48` and `0.006` at all three dt values. |
| `dt > bout_duration` on the bowl | Forced eat `2.0 s`, `dt=2.5`, start `bowl_pellets`: one tick delivers `0.48` and `0.006`, hold ends `completed`. |
| `dt > bout_duration` with travel | Forced eat `2.0 s` from `floor` still arrives in one hop and delivers the full meal. From `house`, `shelf_top`, or `wheel` the hold ends on the first `2.5 s` tick before the bowl, relief `0`. Forced drink `2.0 s` from `floor` ends on `bowl_hay` with thirst relief `0`. Dataset eat starts at `8 s` and drink at `4 s`, so the forced `2 s` bout is shorter than a natural sample. The natural far-zone drinks below are the same hold-timer hole. |

## Defect — travel can finish the hold before the first sip

`_record_executed_action` and `_maintain_action_hold` still subtract `dt` from `_action_hold_s` while the animal walks. `_begin_hold_rate_tick` correctly leaves `_hold_bout_elapsed_s` at `0` off the resource. The restore in `_maintain_action_hold` runs only when `_at_meal_resource` is already true. A walk longer than the sampled duration therefore closes the bout with no bite.

Repro, HEAD `bd2f3d0`, no duration monkeypatch:

```text
ChinchillaAgent(sex="F", rng_seed=7, physiology_as_policy=False,
                action_hold=True, position="bars")
thirst=0.95, hunger=0.1, replaced_policy_action="drink"
resources food_pellets=hay=water=1.0
freeze _resource_metabolism_step and _apply_unmet_need_cost
sim_step(0.25) until the drink hold ends
```

| t | Position | `_action_hold_s` | Elapsed | Thirst |
| ---: | --- | ---: | ---: | ---: |
| 0.25 | `bars` | 3.875 | 0 | 0.95 |
| 1.25 | `litter` | 2.875 | 0 | 0.95 |
| 2.50 | `corner` | 1.625 | 0 | 0.95 |
| 3.75 | `floor` | 0.375 | 0 | 0.95 |
| 4.25 | `floor` | 0 | 0 | 0.95 |

Sampled drink duration `4.1247 s`. Hold ends `completed` on `floor`. Thirst relief `0`, water taken `0`. The first hop waits for `MIN_ACTION_MOVE_INTERVAL_S=1.25`.

Same seed from `house` at `dt=2.5`: path `house` → `floor` → `bowl_hay`, hold ends at `5.0 s`, thirst relief `0`, water `0`.

Natural matrix, seeds `1–12`, every zone in `ZONES`, eat and drink, `dt=0.25`, `1.25`, and `2.5`: **1073 / 1152** full meals. **79** bouts deliver neither full relief nor a bite. **78** of those are drinks. **12** fail at `dt=0.25`, including drink from `bars`, `door`, `litter`, `shelf_mid`, and `shelf_upper`. One eat fails: seed `7`, start `door`, `dt=2.5`, duration `9.081 s`, path `door` → `bars` → `litter` → `corner` → `floor`, relief `0`.

The new official tests cover seed `101` on the bowl and seed `77` from the floor. Those starts are short walks, so the tests pass and miss the far-zone drink.

## Unstick

Explore with ordinary moves blocked: position stays `floor` until `t=10.0`, then `_maybe_move_position(force=True)` moves the animal to `corner`.

Eat travel with `_move_towards_any` blocked: the animal stays on `floor` with meal elapsed `0` until `t=10.0`, then one forced `_maybe_move_position` changes the zone. The stuck-walk timer still runs off the resource.

Held eat seed `101` stays on `bowl_pellets` through `12 s`. Forced `14 s` drink stays on `waterer` through `12 s`.

## Surviving colony

Harness unchanged from Round 1: `SimulationRunner(seed=seed)`, refill on, `ACTION_HOLD=True`, 16 mature founders, `5400 s`, `time.time` advanced by `dt` from `1700000000`. `dt=2.5` is `tick(2.5)`, split by `MAX_TICK_DT=0.25`.

| Tree | Seed | dt | Deaths | Sleep share | Median bout s | Max bout s | Min energy | Eat tick share | `_wake_for_meal` share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main `d157022` | 1 | 0.25 | 0 | 0.501 | 17.875 | 127.5 | 0.316 | 0.103 | 0 |
| Round 2 branch | 1 | 0.25 | 0 | 0.457 | 38.25 | 128.75 | 0.614 | 0.241 | 0.180 |
| Round 2 branch | 2 | 0.25 | 0 | 0.225 | 15.5 | 128.75 | 0.512 | 0.194 | 0.392 |
| Round 2 branch | 3 | 0.25 | 0 | 0.282 | 24.5 | 125.0 | 0.464 | 0.188 | 0.381 |
| Round 2 branch | 4 | 0.25 | 0 | 0.492 | 48.125 | 128.75 | 0.710 | 0.255 | 0.119 |
| main `d157022` | 1 | 2.5 | 0 | 0.473 | 32.5 | 302.5 | 0.267 | 0.085 | 0 |
| Round 2 branch | 1 | 2.5 | 0 | 0.415 | 37.5 | 130.0 | 0.586 | 0.221 | 0.229 |

Deaths stay `0`. Founder deaths stay `0`. The branch rows match the post-fix PR table after rounding. Sleep share stays at or below the Round 1 `main` rows. Min energy is higher than the Round 1 branch rows, which matches meals that now finish on the bowl. No mortality regression.

The colony tick is `0.25`, so the `dt=2.5` colony row does not exercise a single `2.5 s` agent step. The far-zone drink hole is already visible at `dt=0.25` in the isolated probe. The colony still survives.

## pytest

Full suite, `SDL_VIDEODRIVER=dummy python3 -m pytest -q`: **2672 passed**, 12 skipped, 0 failed, 26 warnings, 721.90 s.

Round 1 command, colony tests plus `tests/test_k01_colony_ablation.py`, `tests/test_k01_need_consumption.py`, `tests/test_k02_decide_act_learn.py`, `tests/test_qa_pr36_colony_core.py`, `tests/test_chinchilla_integration.py`: first run **441 passed**, **1 failed**, 238.07 s. Failure:

`tests/test_k02_decide_act_learn.py::test_colony_episode_follows_executed_outcome_not_pre_action_choice` — `assert float(exp.reward) > 0.0`, reward `-0.043709`.

A rerun of the same command: **442 passed**, 0 failed, 174.31 s. Round 1 on this command was 440 passed; Round 2 adds two tests.

That fixture builds `ChinchillaAgent` with no `rng_seed`. An isolated rerun of the same test passed. The same fixture on Round 1 commit `1fec64d` also produces non-positive rewards: 14 of 60 seeded runs, minimum `-0.111701`. On `bd2f3d0`, 13 of 60 seeded runs are non-positive, minimum `-0.071197`. The full-suite run and the subset rerun happened to draw a positive reward. The `> 0.0` floor is not stable on either commit. Round 1 recorded one green suite and one positive replay `0.019878`.

## Round 1 record

Round 1 on `1fec64d` was **FAIL**. Pinned `10 s` meals integrated, but seed `101` at `dt=0.25` delivered relief `0.446207` after `_unstick_position` left the bowl at `10.0 s`, and seed `77` from `floor` delivered `0.429433` because travel spent the rate clock. Those two repros now deliver `0.48` and `0.006`.

## Defects

`[HIGH]` A held drink or eat can end before the animal reaches the resource, with relief `0` and bite `0`. Repro: seed `7`, start `bars`, `replaced_policy_action="drink"`, `dt=0.25`, sampled duration `4.1247 s`. Path `bars` → `litter` → `corner` → `floor`. Thirst stays `0.95`. Cause: travel still spends `_action_hold_s` in `_maintain_action_hold` (`colony_agent.py` remainder restore only after `_at_meal_resource`), while drink samples start at `4 s` and hops are spaced by `MIN_ACTION_MOVE_INTERVAL_S=1.25`.

`[MEDIUM]` `test_colony_episode_follows_executed_outcome_not_pre_action_choice` asserts `reward > 0.0` on an unseeded agent. One Round 2 suite run failed with reward `-0.043709`; a rerun passed. The same fixture is non-positive on a minority of seeds on both `1fec64d` and `bd2f3d0`.

`[MEDIUM]` The Round 2 tests pin the two Round 1 repros and do not start a short natural drink from a far zone.

## Readiness

Not ready to merge as part 2. The Round 1 bowl-unstick and floor-travel clock bugs are fixed, colony mortality stays `0`, and the full pytest suite passed on this run. A natural held drink can still finish on the way to the waterer with no relief, including at colony `dt=0.25`.
