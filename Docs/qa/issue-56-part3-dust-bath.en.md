# QA issue #56 part 3 — `dust_bath` on the exclusive `dustbath`

Russian: [issue-56-part3-dust-bath.ru.md](issue-56-part3-dust-bath.ru.md)

Branch: `team/issue-56-part3-dust-bath`. HEAD under test: `9f0c1a7` (`9f0c1a7c953b1fb33c3a8bd0bba51e18aab30b9b`). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/141. Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/56. Product code and tests were not changed in this pass. No merge. CI was not waited on.

Machine: Linux, CPython 3.12.3, pytest 9.2.0.

Part 3 DoD used here: colony `dust_bath` lasts 30–90 sim s from the Colony datasets with no Python hardcode; the animal walks to `dustbath` without spending the bout; travel timeout is 15 s; `dustbath_lock` is acquired on arrival and released on bout end, interrupt, leave, sleep, and death; a busy lock follows the wheel frustration/fallback path; `env:dustbath_available` is emitted only while the lock is free; calming is a named rate and matches at `dt=0.25`, `1.25`, and `2.5`; old saves load; Tamagotchi play length stays on `ActionMetadata`; Parts 1–2 tests stay green; mortality is no worse than `origin/main` on the same seeds; `src/` stays untouched.

## Verdict

**PASS**

HEAD `9f0c1a7` adds `dust_bath` as a held colony action on the exclusive tray. The loader union is `(30.0, 90.0)`. Isolated natural samples stay inside `[30, 90]`. Travel does not spend `_hold_bout_elapsed_s`. A blocked walk from `bars` ends at `15.25 s`. Two isolated agents cannot share the lock: the second records `dustbath_blocked` and later takes the tray after the first bout ends. `urgent_drink`, `urgent_feed`, `panic_hide`, wake-to-drink, forced sleep, need-sleep, leave, and death all clear the lock. Save/load keeps the bout and the lock. An old save without `action_hold` loads. Completed colony bouts on seed 42 last `32.5–83.0 s` at the tray and match the sampled duration within one `0.25 s` tick. `dust_bath` is used in ordinary colonies: seed 42 / 4 founders records `3320` dust-bath ticks in `1200 s`.

The 160→200 s courtship window is a trajectory change, not a hidden birth failure. On `origin/main` seed 11 mounts at step `101` and births at step `102`. On this branch the same pair has no mount and no birth in 160 steps; first mount is step `172` and first birth is step `173`, with `32` `dust_bath` agent-steps. Full pytest is **2719 passed**, 12 skipped. Mortality is `0` on every compared seed. `git diff origin/main...HEAD -- src/` is empty.

Minor notes below do not fail the part 3 DoD. The official tests pin the bout at `12 s`, which is outside the dataset range, so the `[30, 90]` colony lengths come from the independent probes.

## Coverage

Scenarios: 12 passed / 0 failed / 0 not run.

| # | Check | Result |
| --- | --- | --- |
| 1 | `src/` untouched versus the PR base | Pass. `git diff origin/main -- src/` and `git diff origin/main...HEAD -- src/` are empty. Merge-base with `origin/main` is `a4a6130`. |
| 2 | Dataset range, loader, no Python hardcode | Pass. Colony basic/extended `dust_bath` durations are `[30, 90]`. Advanced has no `dust_bath` row. `ACTION_REALIZATIONS["dust_bath"] = ("dust_bath",)`. Union `(30.0, 90.0)`. 200 samples: min `30.126`, max `89.553`. |
| 3 | Natural bout at the tray; travel separate | Pass. Isolated seeds 3/7/11/21/42 from `dustbath`/`floor`/`bars`/`house`/`wheel`: sampled `31.25–79.68 s`, travel `0–3.5 s`, bout elapsed stays `0` until arrival, lock acquired on arrival, hold `completed`. |
| 4 | Travel timeout 15 s | Pass. Seed 23 from `bars` with moves blocked: travel stays open through `15.0 s` and clears at `15.25 s` with hold `interrupted`. A later tick may start a new walk. |
| 5 | Two agents, exclusive lock, no deadlock | Pass. Isolated pair: first owns `bath-a`; second stays `dust_bath` with frustration `dustbath_blocked` and bout elapsed `0`; after the first bout the second acquires `bath-b`. Seed 42 / 1200 s: lock mismatch `0` on every tick. |
| 6 | Interrupts and lock release | Pass. Thirst `0.95`, hunger `0.95`, `panic_hide`, wake-to-drink (`thirst=0.70`), forced sleep `0.95`, need-sleep `0.75`, `_set_position("floor")`, and exhaustion death all leave `dustbath_lock is None`. |
| 7 | Save/load and old save | Pass. Mid-bout save keeps action `dust_bath`, remaining hold `85.618 s`, lock `bath-save`. Old save with `action_hold` and `dustbath_lock` removed loads and steps. |
| 8 | `env:dustbath_available` | Pass. Official test: cue present only when the lock is free, including when this agent owns it. |
| 9 | dt-invariant calming | Pass. Independent probe, seed 41, affect advance frozen: stress drop `0.137022 / 0.137061 / 0.137061` and valence rise `0.012061 / 0.012155 / 0.012155` at `dt=0.25 / 1.25 / 2.5`. Constants `-0.08 / +0.06 / 0.35`. Spec states they are not a biological measurement. |
| 10 | Part 1/2 and neighbour regressions | Pass. Targeted run **152 passed** in 24.13 s, including `test_issue_56_sleep_duration.py`, `test_issue_56_rate_relief.py`, `test_action_hold.py`, `test_issue_80_*`, `test_colony_dt_invariance.py`, k01, k02, `test_qa_pr36_colony_core.py`, and Tamagotchi tests. |
| 11 | Mortality and births, main vs branch, identical ids | Pass for mortality. Deaths `0` vs `0` on seed 42 (4 founders) and seeds 1–5 (16 mature founders), `1200 s`, `dt=0.25`. Births differ by seed; totals on seeds 1–5 are main `6`, branch `11`. |
| 12 | Courtship window 160→200 | Pass as a justified adaptation. See the k01 table. |

## Diff and scope

HEAD `9f0c1a7c953b1fb33c3a8bd0bba51e18aab30b9b`. One commit on top of `origin/main` `a4a6130`. Three-dot scope: 14 files, `+711/−28`.

- Colony datasets basic/extended: `dust_bath` duration `[30, 90]`
- `colony_agent_profile.json`: `dust_bath` in `base_abilities`, group `self_care`
- `colony_behavior_profile.py`, `colony_action_durations.py`
- `colony_agent.py`: hold at the lock, calming, context cue, leisure filter, release on sleep/death/leave
- GUI `config.py`, `app.py`, `i18n.py`: `dustbath_loop`, `rustling`, zone hint, labels
- New `Demo/Colony chinchillas/tests/test_issue_56_dust_bath.py`
- Spec `Docs/specs/issue-56-colony-action-durations.{en,ru}.md`
- `tests/test_k01_colony_ablation.py`, `tests/test_qa_pr36_colony_core.py`: courtship window 160→200

`sprites/dustbath_loop.png` and `sfx/rustling.wav` already exist. Tamagotchi dataset copies are unchanged: basic `[10, 30]` and `[12, 30]`, extended `[12, 30]`. Colony `_dataset_dirs` searches `Demo/Colony chinchillas/Datasets`, sibling `datasets`, and `repo_root/datasets`. It does not read `Demo/Tamagochi Chinchilla/Datasets`. Tamagotchi play length comes from `ActionMetadata` (`duration_min=10`, `duration_max=40`) with `TIME_SCALE=1.0`. Tamagotchi tests collected: 30. Habits in `colony_agent_profile.json` still do not seed `drive: grooming` → `dust_bath`.

## Isolated hold, travel, calming

No duration monkeypatch. `physiology_as_policy=False`, `replaced_policy_action="dust_bath"`, metabolism frozen, `dt=0.25`.

| Seed | Start | Sampled s | Travel s | Arrive s | Lock on arrive | End | Bout wall s |
| ---: | --- | ---: | ---: | ---: | --- | --- | ---: |
| 3 | `dustbath` | 67.285 | 0.00 | 0.25 | `n-3` | `completed` | 67.50 |
| 7 | `floor` | 31.247 | 1.00 | 1.25 | `n-7` | `completed` | 31.50 |
| 11 | `bars` | 79.678 | 3.50 | 3.75 | `n-11` | `completed` | 80.00 |
| 21 | `house` | 49.437 | 1.00 | 1.25 | `n-21` | `completed` | 49.75 |
| 42 | `wheel` | 61.090 | 2.25 | 2.50 | `n-42` | `completed` | 61.50 |

Blocked walk, seed 23, start `bars`, `_move_towards_any` and `_maybe_move_position` return false:

| Elapsed s | Travel | Hold end |
| ---: | --- | --- |
| 14.50 | `dust_bath` | open |
| 15.00 | `dust_bath` | open |
| 15.25 | cleared | `interrupted` |

## Lock, interrupts, save/load

Isolated contest, separate colonies, both start on `dustbath`:

| Tick | First lock | Second action | Second pos | Second frustration | Second bout elapsed |
| --- | --- | --- | --- | --- | ---: |
| first start | `bath-a` | — | — | — | 0.25 |
| second first tick | `bath-a` | `dust_bath` | `dustbath` | `dustbath_blocked` | 0.00 |
| later retry | `bath-a` | `dust_bath` | `floor` | `dustbath_blocked` | 0.00 |
| after first bout | `None` | — | — | — | — |
| second on tray | `bath-b` | `dust_bath` | `dustbath` | previous event kept | 0.25 |

Interrupts after one held tick on the tray, seed 52 unless noted:

| Case | Lock after interrupt tick | Next action |
| --- | --- | --- |
| thirst `0.95` | `None`, hold `interrupted` | `drink` |
| hunger `0.95` | `None`, hold `interrupted` | `eat` |
| stress `0.95` + alarm | `None`, hold `interrupted` | `hide` in `house` |
| wake-to-drink, thirst `0.70` | `None`, hold `interrupted` | `drink` |
| wakefulness `0.95` | `None`, sleeping | `sleep` |
| wakefulness `0.75` | `None` on the onset tick; hold still `dust_bath` for that tick | `sleep` on the next tick |
| leave to `floor` | `None` | — |
| energy `0`, seed 56 | `None`, action `dead`, cause `exhaustion` | — |

Need-sleep at `0.75` releases the lock on the onset tick. The dust-bath hold is still recorded for that one tick, then sleep owns the body. The lock is free, so this is not a stuck tray.

Save seed 8 after one tick: remaining hold `85.618 s`, duration `85.868 s`, loaded action `dust_bath`, loaded lock `bath-save`. After one loaded tick the lock stays with the same agent.

## Colony use, bout length, lock invariant

`SimulationRunner(seed=42)`, 4 founders, `1200 s`, `dt=0.25`, identical ids `founder-42-*`.

| Tree | Deaths | Births | Dust-bath ticks | Lock mismatch |
| --- | ---: | ---: | ---: | ---: |
| main `a4a6130` | 0 | 0 | 0 | 0 |
| branch `9f0c1a7` | 0 | 0 | 3320 | 0 |

Independent seed-42 audit with ids `dust-42-*`: 7 completed bouts, resource time `32.5–83.0 s`, each within `0.3 s` of the sampled duration. 10 interrupted bouts end as `interrupted` with resource time `2.0–81.5 s`. Sampled values stay in `[30, 90]`. Short resource times are interrupts, mostly drink/eat, not a loader miss.

A waiter can keep `current_action == "dust_bath"` while another agent owns the lock, stand on the tray with bout elapsed `0`, then step away and retry. One seed-42 waiter stayed in that non-owning `dust_bath` state for `64 s` while `dust-42-2` held the lock. The owner finished, the lock cleared, and no second owner appeared. That is contention, not a deadlock.

Leisure probe: owner holds the lock; groom visitor stays in `house` for 40 ticks and never enters `dustbath`. In the seed-42 colony, visitors without the lock still occur: `dust_bath` waiters `257` ticks, `explore` `29`, `hide` `12`, `rest` `1`. `_leisure_zones` filters groom/play/rest targets. `_maybe_move_position` still picks any neighbour, including `dustbath`.

## Courtship window 160→200

Pair seed 11, `dt=1.0`, same setup as k01 / qa_pr36. Gestation shortened only after pregnancy, as in the tests.

| Tree | Limit | First mount | First birth | `dust_bath` agent-steps | Births in window |
| --- | ---: | ---: | ---: | ---: | ---: |
| main | 160 | 101 | 102 | 0 | 3 |
| main | 200 | 101 | 102 | 0 | 3 |
| branch | 160 | none | none | 32 | 0 |
| branch | 200 | 172 | 173 | 32 | 2 |

On main the old 160 s window already sees a birth. On the branch the new action occupies early steps, so 160 s ends before the first mount. Birth still happens at step 173. The window change matches that trajectory. It does not hide a missing birth: the 200-step run records offspring.

## Tamagotchi

Tamagotchi datasets were not edited. Colony loader does not read that folder. Play duration is `ActionMetadata` 10–40. Targeted pytest included the Tamagotchi tree and passed. Dev claim of 30 Tamagotchi tests matches collection.

## Mortality and births

Harness: `SimulationRunner(seed=seed)`, refill on, `ACTION_HOLD=True`, `1200 s`, `dt=0.25`. Seed 42 uses 4 founders and default maturity, matching the official survival test. Seeds 1–5 use 16 mature founders. Agent ids are `founder-{seed}-{index}` on both trees.

| Tree | Seed | n | Deaths | Founder deaths | Births | Min founder energy | Dust ticks | Lock mismatch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main | 42 | 4 | 0 | 0 | 0 | 0.774 | 0 | 0 |
| branch | 42 | 4 | 0 | 0 | 0 | 0.775 | 3320 | 0 |
| main | 1 | 16 | 0 | 0 | 0 | 0.737 | 0 | 0 |
| branch | 1 | 16 | 0 | 0 | 5 | 0.690 | 10849 | 0 |
| main | 2 | 16 | 0 | 0 | 2 | 0.675 | 0 | 0 |
| branch | 2 | 16 | 0 | 0 | 0 | 0.767 | 7721 | 0 |
| main | 3 | 16 | 0 | 0 | 4 | 0.606 | 0 | 0 |
| branch | 3 | 16 | 0 | 0 | 3 | 0.712 | 9152 | 0 |
| main | 4 | 16 | 0 | 0 | 0 | 0.715 | 0 | 0 |
| branch | 4 | 16 | 0 | 0 | 0 | 0.738 | 8278 | 0 |
| main | 5 | 16 | 0 | 0 | 0 | 0.748 | 0 | 0 |
| branch | 5 | 16 | 0 | 0 | 3 | 0.722 | 8770 | 0 |

Deaths stay `0`. Branch dust-bath use is large on every 16-founder seed. Birth counts move with the new action space; they do not collapse.

## pytest

Targeted command, colony part 1/2/3 tests, hold, issue 80, dt invariance, k01, k02, qa_pr36, Tamagotchi: **152 passed**, 15 warnings, 24.13 s.

Full suite, `SDL_VIDEODRIVER=dummy python3 -m pytest -q`: **2719 passed**, 12 skipped, 26 warnings, 237.78 s. Matches the developer count.

## Defects

No blocker, critical, or major defect.

`[MINOR]` Official `test_issue_56_dust_bath.py` monkeypatches `sample_action_duration` to `12.0 s`, outside the dataset range `[30, 90]`. Repro: read `BOUT_S = 12.0` in that file. Expected: at least one official test that keeps a natural sample inside `[30, 90]`. Independent probes already measured natural lengths; this is a coverage gap.

`[MINOR]` A blocked `dust_bath` waiter can remain on `dustbath` without the lock, then retry for tens of seconds while another agent owns the tray. Repro: seed 42, 4 founders, `1200 s`; one waiter stays in non-owning `dust_bath` for `64 s`. Expected by the wheel rule: frustration plus fallback, no second owner, no stuck lock. Observed lock mismatch `0`. The tray is exclusive; the waiter is slow to give up.

`[MINOR]` `_leisure_zones` drops `dustbath` for groom/play/rest while the lock is busy, but `_maybe_move_position` still walks to any neighbour. Repro: seed 42 colony, visitors without the lock include `explore` 29 ticks, `hide` 12, `rest` 1. Expected from requirement 7: casual groom/rest/play should not conflict with the exclusive lock. Isolated groom stayed out of the tray. Random neighbour steps can still enter it. The lock owner stays unique.

`[TRIVIAL]` Need-sleep onset at wakefulness `0.75` releases the lock and sets `is_sleeping`, while the hold commit remains `dust_bath` for that one tick. Next tick action is `sleep`. Repro: isolated bather, one tick on the tray, then `wakefulness=0.75`. Expected: lock free when sleep starts. Observed: lock `None`.

## Recommendations

- Add an official test that samples a natural `dust_bath` duration and asserts the resource bout stays in `[30, 90]`.
- Add official coverage for death, `urgent_feed`, and need-sleep at `0.75`, not only forced sleep at `0.95`.
- If casual visits to a busy tray should be impossible, filter `dustbath` in `_maybe_move_position` the same way `_leisure_zones` already does.

## Readiness

Ready to merge as part 3, with the minor notes above. The action is live, the lock stays exclusive, Parts 1–2 tests passed, full pytest passed, and mortality is `0` versus `main` on the compared seeds.

## Round 2

HEAD under test: `584ac91` (`584ac91cf95a8929420d6c532e93f5735382e787`), developer fix on top of `9f0c1a7` and the round 1 QA commit `b47a9d6`. `origin/main` is `a4a6130`. Product code and tests were not changed in this pass. No merge. CI was not waited on.

Machine: Linux, CPython 3.12.3, pytest 9.2.0.

### Verdict

**PASS**

Round 2 closes the five round 1 notes. Official tests now keep a natural dataset bout in `[30, 90]` and pin mechanic tests at `40 s`. A busy tray records `dustbath_blocked`, drops `dust_bath`, and leaves no second owner. Random neighbour steps skip a busy `dustbath`. Need-sleep at `0.75` clears the `dust_bath` hold on the onset tick. Death, `urgent_feed`, and need-sleep are in the official lock-release test.

Independent long runs on seeds `42`, `7`, and `11` (`4` founders, `1200 s`, `dt=0.25`) recorded visitor ticks `0`, lock mismatch `0`, and `dust_bath` without own lock while another animal held the tray `0`. Seed `42` dust-bath ticks are `1771`, matching the developer count. Full pytest is **2722 passed**, 12 skipped. Mortality is `0` versus `main` `a4a6130` on seed `42` and seeds `1–5`. `git diff origin/main...HEAD -- src/` is empty.

One remaining minor hole: `mount_display` can still walk onto a tray another animal holds. Ordinary 1200 s colonies on the measured seeds did not hit that path.

### Coverage

Scenarios: 14 passed / 0 failed / 0 not run.

| # | Check | Result |
| --- | --- | --- |
| 1 | `src/` untouched versus `origin/main` `a4a6130` | Pass. Three-dot `src/` diff is empty. |
| 2 | Round 1 defect 1: natural duration | Closed. `BOUT_S = 40.0`. `test_dust_bath_natural_duration_from_dataset_is_held_at_the_tray` samples without a monkeypatch. Isolated seed 3 sample `67.285 s`. |
| 3 | Round 1 defect 2: busy tray fallback | Closed. Separate-colony waiter: `dustbath_blocked`, action `explore`, hold not `dust_bath`, lock stays with the owner. Seed 42 / 1200 s: `dust_bath` without own lock while the tray is busy = `0`. |
| 4 | Round 1 defect 3: casual visits | Closed for random steps. 80 forced `_maybe_move_position` calls from `floor` never landed on a busy tray; with a free lock `dustbath` appeared. Long-run visitor ticks `0` on seeds 42/7/11. |
| 5 | Round 1 defect 4: need-sleep hold | Closed. Onset tick: lock `None`, sleeping, hold `None`, end `interrupted`. Next tick action `sleep`. |
| 6 | Round 1 recommendation 5 | Closed. Official test covers death, `urgent_feed`, and need-sleep `0.75`. Independent probes: death lock `None` / `dead`; hungry lock `None` and hold cleared. |
| 7 | Exclusive lock, seeds 42/7/11, 1200 s | Pass. Visitor ticks `0`, lock mismatch `0`, occupied flag matches the lock, multi-on-tray while locked `0`. |
| 8 | Guest eviction | Pass with a note. Shared `SimulationRunner`: groom guest on the free tray is moved to `floor` on acquire; `groom_self` hold stays. Later ticks can return after the lock frees. |
| 9 | Natural bouts in `[30, 90]` | Pass. 200 samples min `30.047`, max `89.556`. Isolated seeds 3/7/11/21/42 sampled `31.247–79.678 s`. Colony completed resource times stayed inside one `0.25 s` tick of the sample. |
| 10 | Save mid-bout and old save | Pass. Remaining hold `85.618 s`, loaded lock `bath-save`. Old save without `action_hold` loads and steps. |
| 11 | dt-invariant calming | Pass. Stress drop `0.137022 / 0.137061 / 0.137061` and valence rise `0.012061 / 0.012155 / 0.012155` at `dt=0.25 / 1.25 / 2.5`. |
| 12 | Part 1/2 and neighbour regressions | Pass. Targeted run **201 passed** in 47.41 s, including sleep duration, rate relief, action hold, issue 80, dt invariance, k01, k02, qa_pr36, colony GUI, Tamagotchi, and `test_issue_56_dust_bath.py` (15 collected). |
| 13 | Full pytest | Pass. `SDL_VIDEODRIVER=dummy python3 -m pytest -q`: **2722 passed**, 12 skipped, 26 warnings, 215.07 s. Matches the developer count. |
| 14 | Mortality and births, same script | Pass for mortality. Deaths `0` vs `0`. Births seeds 1–5: main `6`, branch `17`. |

### Round 1 defect status

1. **Closed.** Official natural bout test; mechanic pin is `40 s` inside `[30, 90]`.
2. **Closed.** Busy lock follows the wheel: frustration, fallback, hold dropped. Seed 42 no longer keeps a non-owning `dust_bath` for tens of seconds.
3. **Closed** for `_maybe_move_position` and random neighbour steps. Long runs show no visitor on a locked tray.
4. **Closed.** Hold is cleared on the need-sleep onset tick. The action label can stay `dust_bath` for that one tick; the next tick is `sleep`.
5. **Closed.** Death, `urgent_feed`, and need-sleep `0.75` are covered.

### Developer claims rechecked

| Claim | Recheck |
| --- | --- |
| Busy tray → frustration + fallback, no second owner | Confirmed on the isolated pair and on seeds 42/7/11. |
| Random steps skip a busy tray; guests leave on acquire | Confirmed. Eviction teleports a non-`dust_bath` guest to `floor` with `_set_position`. GUI smoothing still walks the sprite. Hold of `groom_self` / `play` / `rest` / `explore` stays. |
| Need-sleep clears the `dust_bath` hold on the onset tick | Confirmed. Eat/drink/groom/rest onset behaviour matches `origin/main` on the same isolated setup. |
| Natural duration test; mechanic pin `40 s` | Confirmed. |
| Full pytest 2722 passed, 12 skipped; dust_bath 15 passed | Confirmed. Targeted neighbour run here is 201 passed because it also collected colony GUI, k01 need consumption, and Tamagotchi. |
| Seed 42, 1200 s: visitor ticks `0`; dust ticks `1771` | Confirmed with ids `founder-42-*`. |
| Frequency drop 3320 → 1771 | Confirmed. Round 1 counted non-owning `dust_bath` waiters (`257` ticks) and casual tray visits. Round 2 drops those holds, so the tick count falls. Completed bouts remain (`4` on seed 42, resource time `34.25–56.0 s`). The action is still used. |
| Mortality `0` vs `0`; births seeds 1–5 main `10`, branch `17` | Mortality confirmed. Births on this script: main `6`, branch `17`. |

Birth-count gap: round 1 QA measured main `6` / branch `11` on `9f0c1a7` with ids `founder-{seed}-{index}`, 16 mature founders, `1200 s`, `dt=0.25`. This round used that same script on `a4a6130` and `584ac91`. Main is still `6`. Branch is now `17`, which matches the developer branch total and is a trajectory change after the fallback/eviction fix. The developer main total `10` was not reproduced.

### Isolated probes

No duration monkeypatch unless noted. `physiology_as_policy=False`, `replaced_policy_action="dust_bath"`, metabolism frozen, `dt=0.25`.

| Seed | Start | Sampled s | Arrive s | Lock on arrive | End | Bout wall s |
| ---: | --- | ---: | ---: | --- | --- | ---: |
| 3 | `dustbath` | 67.285 | 0.25 | `n-3` | `completed` | 67.50 |
| 7 | `floor` | 31.247 | 1.25 | `n-7` | `completed` | 32.50 |
| 11 | `bars` | 79.678 | 3.75 | `n-11` | `completed` | 83.50 |
| 21 | `house` | 49.437 | 1.25 | `n-21` | `completed` | 50.75 |
| 42 | `wheel` | 61.090 | 2.50 | `n-42` | `completed` | 63.75 |

Travel timeout, seed 23, start `bars`, moves blocked: travel stays open through `15.0 s` and clears at `15.25 s` with hold `interrupted`.

Need-sleep onset at `0.75` on groom/rest/eat/drink matched main: hold interrupted, `is_sleeping` true. Dust-bath onset now also clears the hold.

`urgent_feed` releases the lock and clears the hold on the interrupt tick. The action label can stay `dust_bath` for that tick; the next tick is `eat`.

### Colony invariant, bouts, eviction

`SimulationRunner(seed=seed)`, 4 founders, ids `founder-{seed}-*`, `1200 s`, `dt=0.25`.

| Seed | Deaths | Births | Dust ticks | Visitor ticks | Lock mismatch | Completed bouts | Completed resource s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 42 | 0 | 0 | 1771 | 0 | 0 | 4 | `34.25–56.0` |
| 7 | 0 | 0 | 1267 | 0 | 0 | 2 | `33.75–37.25` |
| 11 | 0 | 0 | 1695 | 0 | 0 | 4 | `34.5–67.0` |

While the lock is free, several animals can still stand on `dustbath` (`max_on_tray` `3`). Spec allows casual visits to a free tray. GUI `EXCLUSIVE_VISUAL_ZONE_CAPACITY["dustbath"] = 1` already draws extras off the tray.

Evictions on those runs: seed 42 `2` (`explore`, `play`), seed 7 `5`, seed 11 `3`. Holds of the evicted casual actions stayed. Returns to the tray happened after the lock was free.

`panic_hide` on the owner releases the lock on the interrupt tick; the next tick the animal is `hide` in `house`.

### Mount path onto a busy tray

Isolated pair, seed 11, bather holds the lock on `dustbath`, mate starts in `house` with `replaced_policy_action="mount_display"`. Over 40 ticks the mate stood on the locked tray for `26` ticks. `_move_towards_any([mate.position])` is a directed walk, so `_random_move_zones` does not filter `dustbath`. Eviction runs when the owner acquires, then the mate can step on later in the same tick because contested-zone turn order steps the bather first.

Ordinary 1200 s colonies on seeds 42/7/11 and 16-founder seeds 1–5 recorded visitor ticks `0`, so this path did not fire there.

### Mortality and births

Same script on both trees. Seed 42: 4 founders, default maturity. Seeds 1–5: 16 mature founders, age `900`. Ids `founder-{seed}-{index}`. `1200 s`, `dt=0.25`.

| Tree | Seed | n | Deaths | Births | Min founder energy | Dust ticks | Visitor ticks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main `a4a6130` | 42 | 4 | 0 | 0 | 0.774 | 0 | 0 |
| branch `584ac91` | 42 | 4 | 0 | 0 | 0.810 | 1771 | 0 |
| main | 1 | 16 | 0 | 0 | 0.737 | 0 | 0 |
| branch | 1 | 16 | 0 | 4 | 0.675 | 3704 | 0 |
| main | 2 | 16 | 0 | 2 | 0.675 | 0 | 0 |
| branch | 2 | 16 | 0 | 0 | 0.693 | 3571 | 0 |
| main | 3 | 16 | 0 | 4 | 0.606 | 0 | 0 |
| branch | 3 | 16 | 0 | 5 | 0.665 | 3598 | 0 |
| main | 4 | 16 | 0 | 0 | 0.715 | 0 | 0 |
| branch | 4 | 16 | 0 | 3 | 0.675 | 3687 | 0 |
| main | 5 | 16 | 0 | 0 | 0.778 | 0 | 0 |
| branch | 5 | 16 | 0 | 5 | 0.690 | 3347 | 0 |

Deaths stay `0`. Branch dust-bath ticks on 16-founder seeds are about half the round 1 branch counts, matching the seed 42 drop.

### Defects

No blocker, critical, or major defect.

`[MINOR]` `mount_display` can stand on `dustbath` while another animal holds `dustbath_lock`. Repro: `SimulationRunner(seed=11)`; bather on `dustbath` with policy `dust_bath`; mate in `house` with policy `mount_display` and `_current_mate_id` set to the bather; 40 ticks at `dt=0.25`. Expected: no tick with a non-owner on a locked tray. Observed: `26` visitor ticks, lock still unique. Ordinary 1200 s colonies on seeds 42/7/11 did not hit this path. Where: `colony_agent.py` `mount_display` walk to `mate.position`.

### Recommendations

- Filter a busy `dustbath` on directed walks that are not the owner's `dust_bath` approach, including `mount_display` to a mate on the tray.
- Keep the official seed 42 visitor-tick assert; add a mount-on-busy-tray case if zone exclusivity should cover courtship.

### Readiness

Ready to merge as part 3, with the minor mount-path note. Round 1 defects are closed, the lock stays exclusive on the measured long runs, Parts 1–2 tests passed, full pytest passed, and mortality is `0` versus `main`.

## Round 3

HEAD under test: `c34b5a6` (`c34b5a66a4c503b782a31f4904bb926e7d287854`), developer fix on top of round 2 QA commit `a7c0035`. `origin/main` is `a4a6130`. Product code and tests were not changed in this pass. No merge. CI was not waited on.

Machine: Linux, CPython 3.12.3, pytest 9.2.0.

### Verdict

**PASS**

Round 3 closes the round 2 minor defect. The QA seed 11 repro now records visitor ticks `0` instead of `26`. `_move_towards_any` filters a busy `dustbath` with the same `_random_move_zones` rule as random steps, and `mount_display` refuses the adjacent snap onto a partner who stands on a tray another animal holds. The courting animal does not hang: over 40 busy ticks it never stayed in one zone for two ticks in a row, and after the lock freed it reached the partner on the tray in `2` ticks. A partner on `floor` is reached on tick `1`.

The `dust_bath` owner and a claimant walking to a free tray still arrive and take the lock from `dustbath` / `floor` / `bars` / `house` / `wheel`. Independent 1200 s colonies on seeds `42`, `7`, and `11` match round 2 tick-for-tick: dust ticks `1771` / `1267` / `1695`, visitor ticks `0`, completed resource times unchanged. Directed walks toward `dustbath` while another animal held the lock: `0` attempts on those seeds, which is why the trajectories stayed identical. Full pytest is **2724 passed**, 12 skipped. Mortality is `0` versus `main` `a4a6130`. Births on seeds 1–5: main `6`, branch `17`. `git diff origin/main...HEAD -- src/` is empty.

### Coverage

Scenarios: 14 passed / 0 failed / 0 not run.

| # | Check | Result |
| --- | --- | --- |
| 1 | `src/` untouched versus `origin/main` `a4a6130` | Pass. Three-dot `src/` diff is empty. HEAD is `c34b5a6`. |
| 2 | Round 2 defect: `mount_display` on a busy tray | Closed. Seed 11, bather on `dustbath` with lock, mate in `house` with `mount_display`, 40 ticks `dt=0.25`: visitor ticks `0` (round 2: `26`). Official test asserts the same. |
| 3 | Courtship to a partner outside the tray | Pass. Male in `house`, female on `floor`: positions match on tick `1`. Official test covers the same path. |
| 4 | Busy tray: no hang; mount after release | Pass. Mate unique zones over 40 busy ticks: `bowl_hay`, `bowl_pellets`, `corner`, `floor`, `house`, `litter`, `mineral`, `shelf_lower`, `toy`. Max consecutive stay in one zone: `1`. After lock release with the partner kept on `dustbath`, mate arrived in `2` ticks. Adjacent start on `floor`: visitor ticks `0`. |
| 5 | Exclusive lock, seeds 42/7/11, 1200 s | Pass. Visitor ticks `0`, lock mismatch `0`, several animals on a locked tray `0`. `dustbath_occupied` is derived from `dustbath_lock`; owner stayed on the tray with action `dust_bath`. |
| 6 | Round 2 closed behaviour | Pass. Busy waiter: `dustbath_blocked`, action `explore`, hold not `dust_bath`. Guest `groom_self` moved to `floor` on acquire, hold kept. Need-sleep `0.75`: lock `None`, hold `None`, sleeping; next tick `sleep`. Isolated natural bouts completed; elapsed `32.5–83.5 s`. 200 samples min `30.280`, max `89.911`. |
| 7 | Owner and free-tray claimant still enter | Pass. Isolated claimant acquired the lock from every listed start. Forced hop `floor` → `dustbath` succeeded for a free tray and for the lock owner. Frequency on seeds 42/7/11 matches round 2 (`1771` / `1267` / `1695`). Seed 42 entries `12`. |
| 8 | Directed walks to food/water/wheel/house while the tray is busy | Pass. Graph: `dustbath` neighbours are only `floor` and `house`; removing `dustbath` leaves the rest connected. Eat from `house` reached `bowl_pellets` on tick `19`. Drink with thirst `0.9` reached `waterer` on tick `14`. Wheel reached on tick `1`. Same ticks on round 2 HEAD `584ac91`. No busy-tray entry. |
| 9 | Other directed motion | Pass. `_move_towards_any` call sites: eat, drink, wheel fallback, sleep, `dust_bath`, groom/play/rest, socialize, `mount_display`, abandon. `hide` / `panic_hide` set `house`. `allogroom` / `nurse` do not chase. `panic_hide` on the owner released the lock; next tick `hide` in `house`. |
| 10 | Part 1/2 and neighbour regressions | Pass. Targeted run **203 passed** in 52.91 s, including sleep duration, rate relief, action hold, issue 80, dt invariance, k01, k02, qa_pr36, colony GUI, Tamagotchi, and `test_issue_56_dust_bath.py` (17 collected). |
| 11 | Full pytest | Pass. `SDL_VIDEODRIVER=dummy python3 -m pytest -q`: **2724 passed**, 12 skipped, 26 warnings, 243.46 s. Matches the developer count. |
| 12 | Mortality and births, same script as round 2 | Pass for mortality. Deaths `0` vs `0`. Births seeds 1–5: main `6`, branch `17`. Visitor ticks `0` on every branch seed. |
| 13 | Developer tick identity with round 2 | Confirmed. Seeds 42/7/11 dust ticks, completed bouts, evictions, and min founder energy match `584ac91`. Directed `_move_towards_any(["dustbath"])` while another animal held the lock: `0` calls. |
| 14 | 16-founder visitor invariant | Pass. Seeds 1–5 / 1200 s: visitor ticks `0`, lock mismatch `0`. Dust ticks `3704` / `3571` / `3598` / `3687` / `3347`, same as round 2. |

### Round 2 defect status

**Closed.** Repro: `SimulationRunner(seed=11)`; bather on `dustbath` with policy `dust_bath` and lock; mate in `house` with `mount_display` and `_current_mate_id` set to the bather; 40 ticks at `dt=0.25`. Expected: `0` visitor ticks. Observed: `0`. Round 2 observed `26`.

### Developer claims rechecked

| Claim | Recheck |
| --- | --- |
| Directed hops through `_move_towards_any` filter a busy `dustbath`; `mount_display` does not snap onto a partner on a tray with a foreign lock | Confirmed in code and on the seed 11 repro. Mate stayed off the tray and wandered to allowed neighbours. |
| Owner and free-tray claimant still enter because `_dustbath_lock_blocks_visit` is false | Confirmed. Isolated starts reached the tray and took the lock. Seed 42 still records `1771` dust ticks and `12` entries. |
| No other chase to another agent's zone; `allogroom` / `nurse` do not pursue; `panic_hide` teleports to `house` | Confirmed by listing `_move_towards_any` and `_set_position` sites. Food/water/wheel/house walks still complete while the tray is busy. |
| QA seed 11: visitor ticks `0`; `mount_display` still reaches a partner on `floor` | Confirmed. |
| Full pytest 2724 passed, 12 skipped; targeted 161 passed | Full suite confirmed. Dust-bath file collected `17`. Neighbour targeted run here is `203` because it also collected colony GUI, k01 need consumption, and Tamagotchi. |
| Mortality `0` vs `0`; births seeds 1–5 main `6` / branch `17`; seed 42 `1771` ticks / `12` entries; visitor `0` on seeds 42/7/11 | Confirmed. Tick identity with round 2 is explained: those seeds never issued a directed walk onto a busy tray. |

### Isolated probes

QA seed 11, bout pinned at `40 s` and again with a natural sample: visitor ticks `0`, lock stayed with `bath-11`, mate never on `dustbath`.

Mount after release: 40 busy ticks visitor `0`; lock freed; mate on `dustbath` after `2` ticks.

Claimant lock acquire, `dt=0.25`:

| Start | Arrive s | Lock |
| --- | ---: | --- |
| `dustbath` | 0.25 | owner |
| `floor` | 1.25 | owner |
| `house` | 1.25 | owner |
| `wheel` | 2.50 | owner |
| `bars` | 3.75 | owner |

Need-sleep onset at `0.75`: lock `None`, hold `None`, `is_sleeping` true, action label still `dust_bath` for that tick; next tick `sleep`. Same as round 2.

### Colony invariant and round 2 identity

`SimulationRunner(seed=seed)`, 4 founders, ids `founder-{seed}-*`, `1200 s`, `dt=0.25`. Branch `c34b5a6` and round 2 `584ac91` produced the same table.

| Seed | Deaths | Births | Dust ticks | Entries (seed 42) | Visitor ticks | Lock mismatch | Completed bouts | Completed resource s | Directed busy tray attempts |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 42 | 0 | 0 | 1771 | 12 | 0 | 0 | 4 | `34.25–56.0` | 0 |
| 7 | 0 | 0 | 1267 | — | 0 | 0 | 2 | `33.75–37.25` | 0 |
| 11 | 0 | 0 | 1695 | — | 0 | 0 | 4 | `34.5–67.0` | 0 |

While the lock is free, several animals can still stand on `dustbath` (`max_on_tray` `3`). Spec allows casual visits to a free tray.

### Mortality and births

Same script on both trees. Seed 42: 4 founders, default maturity. Seeds 1–5: 16 mature founders, age `900`. Ids `founder-{seed}-{index}`. `1200 s`, `dt=0.25`.

| Tree | Seed | n | Deaths | Births | Min founder energy | Dust ticks | Visitor ticks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main `a4a6130` | 42 | 4 | 0 | 0 | 0.774 | 0 | 0 |
| branch `c34b5a6` | 42 | 4 | 0 | 0 | 0.810 | 1771 | 0 |
| main | 1 | 16 | 0 | 0 | 0.737 | 0 | 0 |
| branch | 1 | 16 | 0 | 4 | 0.675 | 3704 | 0 |
| main | 2 | 16 | 0 | 2 | 0.675 | 0 | 0 |
| branch | 2 | 16 | 0 | 0 | 0.693 | 3571 | 0 |
| main | 3 | 16 | 0 | 4 | 0.619 | 0 | 0 |
| branch | 3 | 16 | 0 | 5 | 0.665 | 3598 | 0 |
| main | 4 | 16 | 0 | 0 | 0.715 | 0 | 0 |
| branch | 4 | 16 | 0 | 3 | 0.675 | 3687 | 0 |
| main | 5 | 16 | 0 | 0 | 0.748 | 0 | 0 |
| branch | 5 | 16 | 0 | 5 | 0.690 | 3347 | 0 |

Deaths stay `0`. Births and dust ticks on the branch match round 2.

### Defects

No blocker, critical, major, or minor defect in this round.

The round 2 `[MINOR]` mount path is closed.

### Recommendations

- Keep the official seed 11 busy-tray mount test and the floor-partner reach test.
- Optional: add an official case that frees the lock and asserts `mount_display` can then stand with the partner on `dustbath`.

### Readiness

Ready to merge as part 3. The round 2 mount defect is closed, the lock stays exclusive on the measured long runs, Parts 1–2 tests passed, full pytest passed, and mortality is `0` versus `main`.
