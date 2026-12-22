# QA issue #56 part 2 — rate-based eat/drink relief and groom/rest calming

Russian: [issue-56-part2-rate-relief.ru.md](issue-56-part2-rate-relief.ru.md)

Branch: `team/issue-56-part2-rate-relief`. HEAD under test: `1fec64d` (`1fec64daae7bca6f74dba13bfae80fec9fd05d1c`). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/140. Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/56. Product code and tests were not changed in this pass. No merge. CI was not waited on.

Machine: Linux, CPython 3.12.3, pytest 9.2.0.

Part 2 DoD used here: held `eat` / `drink` deliver `EAT_RELIEF` / `DRINK_RELIEF` and one bite as a rate over the bout at `dt=0.25`, `1.25`, and `2.5`; `groom_self` / `rest` calming is the same kind of rate; `ACTION_HOLD=False` keeps the one-shot effect; `_must_wake_to_drink_or_eat` still wakes starving animals; 300 s starvation stress onset matches at 1x and 5x; `src/` stays untouched; mortality on the 16-founder colony is no worse than `main`.

## Verdict

**FAIL**

Pinned 10 s bouts at the bowl integrate to one relief and one bite. `ACTION_HOLD=False` still applies the historical one-shot. Groom/rest calming on a 10 s fixture is dt-invariant and does not stack on tick 1. Interrupted holds clear `_hold_bout_duration_s`, `_hold_bout_action`, `_hold_bout_elapsed_s`, and `_hold_rate_fraction`. `_wake_for_meal` clears at availability or at Process S `>= 0.9`. Starvation stress crosses `0.3` at `5.0 s` for `dt=0.25` and `dt=1.25`. The k02 reward floor `> 0.0` matches a real bout reward of `0.0199`, while `ACTION_HOLD=False` still scores `0.379`. pytest is **440 passed**. The surviving-colony table in the PR reproduces on this HEAD, deaths `0`.

A full dataset eat bout is not dt-invariant. `_begin_hold_rate_tick` advances the bout clock on every eat/drink tick, including travel and `_unstick_position` walks, while `_try_acquire_resource` pays relief only on a bowl or the waterer. Seed `101`, animal already on `bowl_pellets`, metabolism frozen, sampled eat duration `56.8166 s`: `dt=0.25` delivers hunger relief `0.446207` and food `0.005578`; `dt=1.25` and `dt=2.5` deliver `0.48` and `0.006`. The official tests pin `sample_action_duration` to `10.0 s`, which ends before `STUCK_MOVE_TIMEOUT_S=10.0` walks the eater off the bowl.

## Coverage

- scenarios: 5 passed / 1 failed / 0 not run

| # | Check | Result |
| --- | --- | --- |
| 1 | `src/` untouched versus the PR base | Pass for the PR three-dot scope. `git diff origin/main...HEAD -- src/` is empty. Two-dot `git diff origin/main..HEAD -- src/` is 5677 bytes because this branch starts at `d157022` and `origin/main` is `7a8a79d` (issue-116). The PR itself does not edit `src/`. |
| 2 | Rate `eat`/`drink` relief and consumption, `ACTION_HOLD` True and False; interrupted holds | **Fail** on a real eat duration at `dt=0.25`. The 10 s pinned fixture, drink at the waterer under `10 s`, `ACTION_HOLD=False`, and interrupt cleanup pass. |
| 3 | Rate `groom_self` / `rest` calming | Pass on the 10 s fixture. Tick 1 is a `dt/duration` slice. `ACTION_HOLD=False` applies the one-shot impulse once. |
| 4 | Wake-for-meal, critical sleep, 300 s starvation, k02 reward floor | Pass. Empty bowl keeps `_wake_for_meal` until Process S `0.9` (`1292 s` in the probe), then the flag clears. |
| 5 | Surviving colony, seeds 1–4 at `dt=0.25` and seed 1 at `dt=2.5` | Pass on mortality and on reproducing the PR table. Sleep share is lower than `main`. |
| 6 | pytest: colony tests plus `test_k01_*`, `test_k02_*`, `test_qa_pr36_*`, `test_chinchilla_integration.py` | Pass. **440 passed**, 0 failed, 0 skipped, 1 pygame warning, 151.27 s. |

## Diff and scope

HEAD `1fec64daae7bca6f74dba13bfae80fec9fd05d1c`. Merge-base with `origin/main` is `d1570226ac687c0835bdd7afaa5a52b4aa2cfc31`. Three-dot scope:

- `Demo/Colony chinchillas/src/colony_agent.py`
- `Demo/Colony chinchillas/tests/test_issue_56_rate_relief.py`
- `Demo/Colony chinchillas/tests/test_issue_80_food_economy.py`
- `Demo/Colony chinchillas/tests/test_issue_80_travel_goal.py`
- `tests/test_k02_decide_act_learn.py`

## Rate relief — pinned 10 s bout

Independent probe, animal already at the resource, metabolism and unmet-need cost frozen, `sample_action_duration` forced to `10.0`. `EAT_RELIEF=0.48`, `DRINK_RELIEF=0.62`, bite `0.003 * RESOURCE_CONSUMPTION_MULTIPLIER = 0.006`.

| Action | dt | Tick-1 relief | Full-bout relief | Food or water taken |
| --- | ---: | ---: | ---: | ---: |
| eat | 0.25 | 0.012 | 0.480000 | 0.006000 |
| eat | 1.25 | 0.060 | 0.480000 | 0.006000 |
| eat | 2.5 | 0.120 | 0.480000 | 0.006000 |
| drink | 0.25 | 0.0155 | 0.620000 | 0.006000 |
| drink | 1.25 | 0.0775 | 0.620000 | 0.006000 |
| drink | 2.5 | 0.155 | 0.620000 | 0.006000 |

Tick 1 is the `dt/10` slice, not a stacked full relief. After the bout the hold-rate fields are clear. `ACTION_HOLD=False` on one `dt=0.25` tick: eat relief `0.48`, drink relief `0.62`, bite `0.006`. Direct `_interpret_action("eat")` outside `sim_step` still applies the one-shot bite, which is what `tests/test_k01_need_consumption.py` calls.

Natural drink samples in this tree are `4.64–9.79 s`, under the 10 s unstick timeout. A drinker that stays on the waterer integrates to `DRINK_RELIEF` at all three dt values.

## Defect — eat bout clock runs while the animal is off the bowl

`_interpret_action("eat")` calls `_begin_hold_rate_tick("eat")` at `colony_agent.py:2500` before the animal is required to be on a bowl. `_try_acquire_resource` then pays `EAT_RELIEF * dt/duration` only when `_food_source_here()` is a stocked bowl. `_unstick_position` at `colony_agent.py:4161–4170` force-moves any non-sleep action after `STUCK_MOVE_TIMEOUT_S=10.0`. Eat is not in the unstick exemption list. The same clock runs on drink travel (`colony_agent.py:2507–2509`).

Repro, branch HEAD, no monkeypatch of duration:

```text
ChinchillaAgent(sex="F", rng_seed=101, physiology_as_policy=False,
                action_hold=True, position="bowl_pellets")
hunger=0.95, thirst=0.1, replaced_policy_action="eat"
resources food_pellets=hay=water=1.0
freeze _resource_metabolism_step and _apply_unmet_need_cost
sim_step(dt) until the eat hold ends
```

| dt | Duration s | Hunger relief | Food taken | Expected |
| ---: | ---: | ---: | ---: | --- |
| 0.25 | 56.8166 | **0.446207** | **0.005578** | 0.48 and 0.006 |
| 1.25 | 56.8166 | 0.480000 | 0.006000 | 0.48 and 0.006 |
| 2.5 | 56.8166 | 0.480000 | 0.006000 | 0.48 and 0.006 |

At `dt=0.25` the eater leaves `bowl_pellets` at sim time `10.0` (`floor`, later `bowl_hay` / `waterer`). Missed slices include `10.25–11.0`. Hunger ends at `0.5038`, still above availability `0.50`. The same seed at `dt=1.25` and `2.5` still wanders, but lands back on a bowl often enough for the integral to reach `0.48`. That is a 1x versus 5x/10x split.

Travel start, seed `77`, `position="floor"`, real sampled eat duration `18.9845 s`:

| dt | Hunger relief | Food taken |
| ---: | ---: | ---: |
| 0.25 | **0.429433** | **0.005368** |
| 1.25 | 0.480000 | 0.006000 |
| 2.5 | 0.480000 | 0.006000 |

A forced 14 s drink from the waterer also walks off at `10.25 s` and finishes at relief `0.5757` instead of `0.62`. Natural drinks in this dataset stay under 10 s, so the drink hole shows up mainly on the walk to the waterer.

The official file `test_issue_56_rate_relief.py` forces every bout to `10.0 s` and starts the eater on `bowl_pellets`. Those 7 tests pass and do not see the unstick walk.

## Interrupted holds

Eat hold, duration forced to `10.0`, `dt=0.25`:

- After 4 ticks, relief is `0.048` (`4 * 0.25/10 * 0.48`). `alarm_call` then ends the hold as `interrupted` and clears the four rate fields. The next tick executes `hide` via `reflex:panic_hide`. A later eat bout starts at elapsed `0.25` of a new `20.0 s` sample, first-slice relief `0.012`. No stale duration leaks into the next bout.
- Empty bowl mid-bout: hunger stops falling, hold stays until the sampled end, then rate fields clear.
- Thirst raised to `0.90` during eat: hold ends `interrupted`, rate fields clear. Next eat bout again starts at a fresh `0.25/10` slice.

`_wake_for_meal` stays true across those interrupts while hunger or thirst is still above availability. That is the meal latch, not leftover bout-rate state.

## Calming impulses

10 s fixture, affect advance frozen, start stress `0.6`.

| Action | dt | Tick-1 stress drop | Bout stress drop |
| --- | ---: | ---: | ---: |
| groom_self hold | 0.25 | 0.000375 | 0.189738 |
| groom_self hold | 1.25 | 0.001875 | 0.189816 |
| groom_self hold | 2.5 | 0.003750 | 0.189914 |
| groom_self `ACTION_HOLD=False` | 0.25 | 0.190500 | 0.190500 |
| rest hold | 0.25 | 0.000150 | 0.183438 |
| rest `ACTION_HOLD=False` | 0.25 | 0.184200 | 0.184200 |

Tick-1 held groom is `0.05 * 0.3 * 0.025`, not the one-shot `0.1905`. Bout totals match across dt within `2e-3` and sit next to the one-shot impulse. `allogroom` is still an event impulse in the social offer path.

## Wake-for-meal, critical sleep, starvation, reward

`_must_wake_to_drink_or_eat` wakes at thirst `0.58` or hunger `0.60` while Process S `< 0.9`, and stays true at hunger `0.59` until availability. Hunger `0.2` / thirst `0.1` clears `_wake_for_meal`. Process S `0.95` with thirst `0.9` returns false, clears the flag, and `sim_step(0.25)` leaves `is_sleeping=True`.

Empty bowl, hunger `0.70`, start Process S `0.75`: the animal stays awake on `eat`/`drink` with `_wake_for_meal=True` until sim time `1292.0`, Process S `0.900000`, then the flag clears. The latch is long on an empty bowl, and it does end at critical sleep.

300 s starvation, empty bowls, energy pinned at `1.0`: stress `> 0.3` at `5.0 s` for `dt=0.25`, `1.25`, and `2.5`. Empty-bowl stress at 30 s is `0.208`, fed stress is about `0`.

`tests/test_k02_decide_act_learn.py` now asserts `reward > 0.0` and `hunger < 0.9`. Independent replay of that fixture: `ACTION_HOLD=True` commits one eat episode after `43.3 s`, hunger `0.9 → 0.604`, reward `0.019878`. `ACTION_HOLD=False` still scores `0.379` and hunger `0.42`. The old `> 0.35` floor fails because the bout is long, thirst rises during the meal, and the close reward is the net opening-to-close outcome. The remaining reward is small and positive. The relaxed assert matches that outcome.

## Surviving colony

Harness: `SimulationRunner(seed=seed)`, refill on, `ACTION_HOLD=True`, 16 mature founders (`is_mature=True`, `age=MATURITY_AGE_S+20`), alternating F/M, `agent_id=s{seed}-a{index:02d}`, `rng_seed=seed*1000+index`, `genome=GenomeVector.random(Random(seed))` drawn in order, `time.time` advanced by `dt` from `1700000000`. Duration `5400 s`. Sleep share is living founder samples with `is_sleeping`. `dt=2.5` is `tick(2.5)`, split by `MAX_TICK_DT=0.25`.

| Tree | Seed | dt | Deaths | Sleep share | Median bout s | Max bout s | Min energy | Eat tick share | `_wake_for_meal` share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main `d157022` | 1 | 0.25 | 0 | 0.501 | 17.875 | 127.5 | 0.316 | 0.103 | 0 |
| branch | 1 | 0.25 | 0 | 0.364 | 22.625 | 128.5 | 0.359 | 0.207 | 0.313 |
| branch | 2 | 0.25 | 0 | 0.197 | 13.0 | 117.5 | 0.323 | 0.182 | 0.455 |
| branch | 3 | 0.25 | 0 | 0.289 | 24.75 | 128.5 | 0.446 | 0.194 | 0.380 |
| branch | 4 | 0.25 | 0 | 0.430 | 35.25 | 119.25 | 0.250 | 0.236 | 0.215 |
| main `d157022` | 1 | 2.5 | 0 | 0.473 | 32.5 | 302.5 | 0.267 | 0.085 | 0 |
| branch | 1 | 2.5 | 0 | 0.430 | 30.0 | 112.5 | 0.489 | 0.229 | 0.224 |

These branch rows match the PR table after rounding. Deaths stay `0`. Founder eat time roughly doubles because a meal now occupies the sampled bout. `_wake_for_meal` is set on 21–45% of founder samples, which keeps sleep closed until availability. That is why sleep share falls (`0.501 → 0.364` on seed 1) even though median sleep bout is similar or longer. The `dt=2.5` max bout `302.5 → 112.5` is the same pressure: a long night is cut by meal wake and by eat/drink holds that now outlast sleep onset. Min energy does not collapse, and nobody dies. The sleep-share drop is the expected direction of rate meals plus the new meal latch. The incomplete `dt=0.25` eat integral is a separate correctness bug.

## Defects

`[HIGH]` A held eat longer than `10 s` does not deliver `EAT_RELIEF` at `dt=0.25`. Repro: seed `101`, start on `bowl_pellets`, hunger `0.95`, metabolism frozen, run until the hold ends. Relief `0.446207`, food `0.005578`. Same animal at `dt=1.25` gets `0.48` and `0.006`. Cause: `_begin_hold_rate_tick` at `colony_agent.py:2500` plus `_unstick_position` at `colony_agent.py:4161` / `STUCK_MOVE_TIMEOUT_S=10.0`.

`[HIGH]` Eat/drink travel consumes bout time before the first bite. Repro: seed `77`, start on `floor`, `dt=0.25`, real eat duration `18.9845 s`. Relief `0.429433`, food `0.005368`. `dt=1.25` on the same start reaches `0.48`.

`[MEDIUM]` Official part 2 tests hide both holes by forcing bout length `10.0 s` and starting on the resource.

## Readiness

Not ready to merge as part 2. Mortality on the surviving colony matches `main` (`0` vs `0`) and the published table reproduces. Rate relief is correct only while the animal remains on the bowl or waterer for the whole sampled bout. At colony 1x (`dt=0.25`) a normal eat duration walks off the bowl and finishes short of one meal.
