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
