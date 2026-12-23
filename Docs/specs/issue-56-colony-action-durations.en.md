# Issue #56 — colony action durations

Russian: [issue-56-colony-action-durations.ru.md](issue-56-colony-action-durations.ru.md)

Issue: [ #56 ](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/56). Demo code only. **PR commits do not edit `src/`.** Related QA: [part 1](../qa/issue-56-part1-sleep-duration.en.md), [part 2](../qa/issue-56-part2-rate-relief.en.md). Travel hold to the bowl and waterer is [issue-80-colony-food-economy.en.md](issue-80-colony-food-economy.en.md).

This spec covers the three sequential parts that landed for issue #56:

| Part | PR | Branch |
| --- | --- | --- |
| 1. Sleep episode length | [#134](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/134) | `team/issue-56-part1-sleep-duration` |
| 2. Rate-based relief and calming | [#140](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/140) | `team/issue-56-part2-rate-relief` |
| 3. `dust_bath` on `dustbath` | this PR | `team/issue-56-part3-dust-bath` |

---

## 1. Problem

In `Demo/Colony chinchillas/`, non-social actions used to last one tick. Eat and drink dumped almost the whole need in that tick. Dataset `duration` fields were unused by Colony. There was no separate dust-bath action. Sleep used `SLEEP_RECOVERY_DURATION_FACTOR = 22`. Groom and rest calming was a per-tick impulse, so 1x and 10x did not match.

Biology named in the issue: chinchillas dust-bathe on the order of 10 min ([doi:10.3758/bf03332734](https://doi.org/10.3758/bf03332734)). Demo time is compressed about 130×, so the colony target is **30–90 sim s**.

---

## 2. Part 1 — sleep episode length (PR #134)

`SLEEP_RECOVERY_DURATION_FACTOR` is **9.0** (was 22.0). Recovery on a sleep tick is `dt * 9.0`.

Merged behaviour on current `main`:

- The onset tick applies sleep recovery only. Waking pressure is not added on that tick, so Process S `0.95` at `dt=0.1` stays alive.
- A tick that crosses `0.70` from below keeps the onset threshold instead of rolling back under `0.70`.
- Need-sleep stays open from onset until Process S `< 0.49`, unless penalty-band hunger/thirst, `panic_hide`, or death interrupts it.
- With `ACTION_HOLD=True`, `panic_hide` clears sleep and executes `hide`.
- Eat and drink holds finish their sampled bout before sleep can cut them. A walk to the bowl still yields to sleep.

QA round 2 on `f365a6f` recorded **FAIL** for realized colony episode length: founder bouts on seeds 1–4 still ended near 120–129 s through the hunger/thirst penalty band, and no founder bout reached 300 s. Mortality on those seeds stayed 0. Later part 2 changed meal relief and the penalty wake; this spec records the merged sleep constants and the QA numbers, and does not re-measure part 1.

Code: `Demo/Colony chinchillas/src/colony_agent.py`. Tests: `Demo/Colony chinchillas/tests/test_issue_56_sleep_duration.py`.

---

## 3. Part 2 — rate relief, calming, hold at the resource (PR #140)

Held `eat` and `drink` apply `EAT_RELIEF` / `DRINK_RELIEF` and the bowl bite as `amount * dt / bout_duration`. A full bout integrates to one relief and one bite at `dt=0.25`, `1.25`, and `2.5`.

`groom_self` spreads `stress=-0.05`, `valence=+0.05` the same way. `rest` spreads `stress=-0.03`. `ACTION_HOLD=False` keeps the historical one-shot bite and impulse.

The sampled meal clock starts only on the bowl or the waterer. Travel does not spend the bout. After arrival, `_action_hold_s` is at least the uneaten remainder. A walk that misses `TRAVEL_GOAL_TIMEOUT_S = 15` ends. QA round 2 on `bd2f3d0` recorded **FAIL** because travel still spent the hold timer; later commits on the same PR (`4728edb`, merge `325b654`) start the hold at the resource. `tests/test_k02_decide_act_learn.py` pins the colony eat seed at `3`.

A penalty-band wake stays open until hunger and thirst fall under availability. `_must_wake_to_drink_or_eat` still wakes a starving sleeper. 300 s starvation stress onset is checked at 1x and 5x in `test_issue_56_rate_relief.py`.

Code: `colony_agent.py`, `colony_action_durations.py`. Tests: `test_issue_56_rate_relief.py`, `test_action_hold.py`.

---

## 4. Part 3 — `dust_bath` (this PR)

### 4.1 Action, duration, GUI

`dust_bath` is a colony `base_abilities` entry, group `self_care`, same group as `groom_self`. It enters `COLONY_ACTIONS`.

`ACTION_REALIZATIONS["dust_bath"] = ("dust_bath",)`. The loader unions dataset ranges. Colony files now store:

| File | Previous `dust_bath` durations | Now |
| --- | --- | --- |
| `chinchilla_realizations_basic.json` | `[10, 30]`, `[12, 30]` | `[30, 90]`, `[30, 90]` |
| `chinchilla_realizations_extended.json` | `[12, 30]` | `[30, 90]` |

Union is exactly `(30, 90)`. The hold samples that range. There is no hardcoded 30–90 in Python.

GUI: `ACTION_ANIMATIONS["dust_bath"] = "dustbath_loop"`, `ACTION_SFX["dust_bath"] = "rustling"`, `ACTION_VISUAL_ZONE_HINTS["dust_bath"] = ["dustbath"]`.

No new habit or reflex chooses `dust_bath`. Dataset rows already use context `env:dustbath_available` and parameter `drive: grooming`. Colony habits in `colony_agent_profile.json` do not seed a grooming → `dust_bath` rule. `_build_context_events` emits `env:dustbath_available` only when `dustbath_lock` is free, so the policy can learn that cue.

### 4.2 Hold, travel, calming

Same resource-hold pattern as eat/drink after PR #140:

1. Sample the bout once (`_ensure_hold_bout_duration`).
2. Walk to `dustbath`. Travel does not increment `_hold_bout_elapsed_s`. `TRAVEL_GOAL_TIMEOUT_S = 15`.
3. On arrival, `acquire_exclusive("dustbath")`. The hold clock and calming run only while this agent owns the lock.
4. Full-bout calming uses named constants `DUST_BATH_CALMING_STRESS = -0.08`, `DUST_BATH_CALMING_VALENCE = 0.06`, `DUST_BATH_CALMING_INTENSITY = 0.35`. `groom_self` is `-0.05` / `+0.05` / `0.3`. The dust-bath numbers sit on that same affect scale and are larger because the bout is a dedicated comfort action, not a casual groom. They are **not** a biological measurement. `_apply_affect_impulse` still multiplies by intensity, as for groom and rest. The integrated drop is dt-invariant.

`ACTION_HOLD=False` applies the one-shot impulse at the tray and does not keep a hold timer.

### 4.3 Exclusive lock

`dustbath_lock` already existed on `SharedResources`. This part acquires it on arrival and releases it when:

- the bout ends or is interrupted (`urgent_drink` / thirst or hunger drive, `panic_hide`, wake);
- the animal leaves `dustbath` (`_set_position`);
- the executed action is no longer `dust_bath`;
- need-sleep or voluntary sleep starts;
- the animal dies;
- save/load restores `dustbath_lock` with the rest of `SharedResources`. An old save without a `dust_bath` hold still loads (`restore_action_hold(None)`).

If the lock is held by another agent, `_try_acquire_resource` applies the same frustration path as the wheel. The animal then drops `dust_bath`, interrupts or never starts the hold, and steps away to `floor`, `house`, or `corner`. No second owner. A waiter does not keep a non-owning `dust_bath` hold.

`groom_self`, `play`, and `rest` may still wander into `dustbath` when the lock is free. While another agent holds the lock, those casual targets drop `dustbath`. `_maybe_move_position` and other random neighbour steps also exclude `dustbath` until the lock is free. Directed walks through `_move_towards_any` use the same filter, including `mount_display` toward a partner on the tray: the courting animal stays off a busy `dustbath` and may step to another neighbour or wait. The adjacent snap onto `mate.position` is refused in that case. The `dust_bath` owner, and a claimant walking to a free tray, still enter. On acquire, other animals already on the tray step away, so a later tick does not leave a visitor without the lock. Need-sleep at onset releases the lock and clears a `dust_bath` hold on that same tick. `panic_hide` teleports to `house` and does not land on the tray.

### 4.4 Tamagotchi

Tamagotchi keeps **its own** copies under `Demo/Tamagochi Chinchilla/Datasets/`. Those files still have `dust_bath` durations `[10, 30]` and `[12, 30]`. This PR does not edit them.

Colony `colony_action_durations._dataset_dirs` searches `Demo/Colony chinchillas/Datasets`, the lowercase `datasets` sibling, and `repo_root/datasets`. It does **not** read the Tamagotchi folder.

Tamagotchi `DatasetLoader` reads its own `Datasets/chinchilla_realizations_{basic,extended,advanced}.json`. `demo_action_realizer._build_pygame_command` sets play duration from `ActionMetadata` in `Demo/Tamagochi Chinchilla/src/config.py` (`dust_bath`: `duration_min=10`, `duration_max=40`), scaled by `TIME_SCALE`, not from the JSON `duration` field. Changing the Colony JSON therefore does not change Tamagotchi play length. Tamagotchi tests were run after the Colony dataset edit and stayed green.

### 4.5 Tests

`Demo/Colony chinchillas/tests/test_issue_56_dust_bath.py`: loader range, natural dataset bout in `[30, 90]`, hold at the tray, travel clock, travel timeout, dt-invariant calming, exclusive lock and busy-tray fallback, random steps off a busy tray, `mount_display` off a busy tray, `mount_display` still reaching a partner outside the tray, interrupt/leave/sleep/death/`urgent_feed` release, save/load, old save, `env:dustbath_available`, `action_hold=False`, seed 42 / 1200 s survival and the visitor-tick invariant.

`tests/test_k01_colony_ablation.py` and `tests/test_qa_pr36_colony_core.py` lengthen the core courtship window from 160 s to 200 s. Seed 11 still births; dust-bath holds pushed the first mount to step 173.

---

## 5. Follow-up

- Colony habits still do not map `drive: grooming` onto `dust_bath`. Learning can use `env:dustbath_available`.
- Part 1 QA episode-length numbers were not re-measured here.
- Issue #56 stays open until the owner closes it.
