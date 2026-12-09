# Issue #95 — colony walk to water or food survives a cancelled sleep choice

Russian: [issue-95-sleep-choice-travel.ru.md](issue-95-sleep-choice-travel.ru.md)

Branch `fix/issue-95-sleep-choice-travel`. Baseline: `a28feb6` (`main`). Closes [issue #95](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/95). Updates [issue-80-colony-food-economy.en.md](issue-80-colony-food-economy.en.md). Results: [QA report](../qa/issue-95-sleep-choice-travel.en.md).

Code (Colony demo only, `src/` untouched): `Demo/Colony chinchillas/src/colony_agent.py`. Tests: `Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py` (new), `Demo/Colony chinchillas/tests/test_issue_80_travel_goal.py`.

---

## 1. Problem

While an animal walks toward a food bowl or the waterer (`_travel_action` set to `"eat"` or `"drink"`), `Demo/Colony chinchillas/src/colony_agent.py` cleared the walk whenever `action == "sleep"` in two places:

- `_resolve_executed_action` (`if action == "sleep" or "alarm_call" in events or reflex_breaks_travel`);
- `_interpret_action` (`if action == "sleep": self._clear_travel_goal()`).

Later in the same tick, `_apply_sleep_recovery` cancels a `"sleep"` choice and wakes the animal into `"rest"` in two cases:

1. **Penalty-band thirst or hunger** (`_must_wake_to_drink_or_eat()`): `thirst >= THIRST_NEED_THRESHOLD` (`0.58`) or `hunger >= HUNGER_NEED_THRESHOLD` (`0.60`) while Process S is below `SLEEP_CRITICAL_THRESHOLD` (`0.9`).
2. **Pre-onset sleep choice**: `wakefulness < SLEEP_WAKEFULNESS_THRESHOLD` (`0.70`) while `_sleep_entered_by_need` is `False` (voluntary sleep before Process S onset is treated as quiet rest, not a sleep bout).

In both cases the animal never fell asleep, yet its walk to food or water was already dropped and `_interpret_action("sleep")` had stepped toward shelter (`house` / `shelf_lower` / `shelf_mid`). With `action_hold = False` (or before PR #101), repeated cancelled sleep choices prevented thirsty animals from reaching `waterer` across three hops (`house` → `floor` → `bowl_hay` → `waterer`) while `_apply_unmet_need_cost` drained `UNMET_THIRST_ENERGY_PER_S` (`0.025`/s) until exhaustion death. After PR #101 (`action_hold = True`), dataset hold durations on `drink` (`4–10` s) masked deaths on the 15-minute bench, but cancelled sleep choices between holds still cleared active walks.

---

## 2. Solution (Option A)

### 2.1 `_sleep_choice_becomes_bout()`

`ChinchillaAgent._sleep_choice_becomes_bout(self) -> bool` mirrors the entry conditions of `_apply_sleep_recovery`:

- returns `False` if `self._must_wake_to_drink_or_eat()` is `True` (note that `_must_wake_to_drink_or_eat()` already yields to critical sleep deprivation when `wakefulness >= SLEEP_CRITICAL_THRESHOLD`);
- otherwise clamps `wakefulness` to `[0.0, 1.0]` and returns `bool(self._sleep_entered_by_need or wake >= SLEEP_WAKEFULNESS_THRESHOLD)`.

### 2.2 Gating travel clear in both sites

- In `_resolve_executed_action`: `sleep_starts_bout = action == "sleep" and self._sleep_choice_becomes_bout()` replaces `action == "sleep"` in the clear guard. When `action == "sleep"` is cancelled on the same tick and `_travel_action` is active (and not timed out), execution falls through to the active-walk branch and returns `(self._travel_action, True, f"homeostatic:travel_{self._travel_action}")`, keeping the animal moving toward the waterer or bowl instead of diverting into `rest`.
- In `_interpret_action`: `if action == "sleep" and self._sleep_choice_becomes_bout(): self._clear_travel_goal()` guards direct motor calls the same way while still clearing any residual walk when mandatory need-sleep continues (`_should_continue_sleeping()`).

### 2.3 What stays unchanged

- Core `src/` is untouched (`0` lines changed).
- No new constants and no changes to default thresholds or durations.
- Real sleep bouts (including critical Process S `>= SLEEP_CRITICAL_THRESHOLD`), `alarm_call`, `hide`/`flee` reflexes, `TRAVEL_GOAL_TIMEOUT_S` (`15.0` s), `_travel_bite_impossible`, and death still clear `_travel_action` as specified in [issue-80-colony-food-economy.en.md](issue-80-colony-food-economy.en.md).
- When `_travel_action` is `None`, a cancelled `"sleep"` choice still executes as `"sleep"` → `"rest"` via `_apply_sleep_recovery`.

---

## 3. Tests

- `Demo/Colony chinchillas/tests/test_issue_80_travel_goal.py`:
  - `test_sleep_clears_the_walk_and_a_sleeper_does_not_bite` — real sleep bout (`wakefulness = 0.8`, `hunger = 0.55` below penalty band) clears the walk, and sleeping agents do not consume food or water;
  - `test_cancelled_sleep_choice_does_not_clear_the_walk` — split case verifying that both penalty-band hunger (`0.9`) and pre-onset wakefulness (`0.2`) keep `_travel_action == "eat"`.
- `Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py` (11 test cases):
  - 0.2 s micro-reproduction without hold (`action_hold=False`);
  - three-hop walk `house` → `floor` → `bowl_hay` → `waterer` under penalty-band cancelled sleep choices (`action_hold=False` and `True`);
  - three-hop walk under pre-onset cancelled sleep choices (`action_hold=False` and `True`);
  - direct unit guard on `_interpret_action("sleep")` across penalty-band, pre-onset, real-onset, and critical Process S (`SLEEP_CRITICAL_THRESHOLD`) states;
  - real sleep bout, `alarm_call`, and `flee` reflex clearing the walk (`action_hold=False` and `True`);
  - extended-lifetime colony survival windows at `FEAR_CONTAGION_CONFLICT = 0.0` (`2400` s with `action_hold=True` across 4 refill cycles and maturity, and `210` s with `action_hold=False` on seed 6 — twice the original `105` s failure point);
  - a sleep the penalty band cancels during a walk to the other bowl (section 4).

---

## 4. Follow-up: a cancelled sleep during a walk to the other bowl

Branch `fix/issue-95-penalty-cancelled-sleep`. Baseline: `0b4ad2e` (`main` after PR #104 and PR #105 were merged). Results: [QA report, section 4](../qa/issue-95-sleep-choice-travel.en.md).

### 4.1 Problem

`_resolve_executed_action` has a third walk clear that section 2 did not touch. With `action_hold = True` the penalty band (`_penalty_service_action()`) serves one need, `served`: `"drink"` when thirst is in the band, otherwise `"eat"`. If the animal is walking to the other bowl (`_travel_action not in {None, served}`), that walk is cleared and the brain's choice is replaced by `served`. A `"sleep"` choice is exempt from the replacement so that a real sleep bout is left alone. A sleep the band cancels on the same tick was exempt too. On that one tick the animal:

- lost its walk to food;
- did not start a walk to water, because `"sleep"` was not replaced by `"drink"`;
- took a hop towards shelter: `_interpret_action("sleep")` calls `_move_towards_any(["house", "shelf_lower", "shelf_mid"], force=True)`.

The QA report (section 3, observation 3) recorded this case as `1` tick in `270,000` and left the code unchanged. PR #105 changed the colony's social dynamics, and on seed 6 in the `2400` s window the case now appears in about half of the runs. The test `test_extended_2400s_colony_survives_at_zero_fear_contagion` counts these drops (`cancelled_sleep_clears`) and failed on `0b4ad2e` with `1` instead of `0`: [CI run 48333965654](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/48333965654).

### 4.2 Fix

A sleep cancelled during a walk to the other bowl is replaced by `served`, like any other choice:

```python
cancelled_sleep_drops_walk = (
    action == "sleep"
    and self._travel_action not in {None, served}
    and not self._sleep_choice_becomes_bout()
)
```

In the replacement condition, `action not in {"hide", "flee", "sleep"}` becomes `(action not in {"hide", "flee", "sleep"} or cancelled_sleep_drops_walk)`. The rest of the code is unchanged: the walk to the other bowl is cleared, `_begin_travel(served)` starts the new walk, and the tick returns `(served, True, f"homeostatic:travel_{served}")`.

### 4.3 What stays unchanged

- A real sleep bout (`_sleep_choice_becomes_bout() == True`, including critical Process S) is not replaced and still clears the walk.
- With no active walk (`_travel_action is None`), a cancelled `"sleep"` still becomes `"rest"` (section 2.3).
- A walk to the same bowl (`_travel_action == served`) is kept, as in section 2.2.
- A walk that timed out on this tick is not restarted on the same tick (`served != timed_out`).
- With `action_hold = False` the penalty band is off, and behaviour does not change.
- The `cancelled_sleep_clears` counter in the window tests is unchanged.
- Core `src/` is untouched, and there are no new constants.

### 4.4 Test

`test_penalty_band_turns_cancelled_sleep_on_a_food_walk_into_drink` calls `_resolve_executed_action("sleep", [])` in three states at `hunger = 0.62` and `thirst = 0.58`:

- walk to food, `wakefulness = 0.25`: `"drink"` is executed, the source is `homeostatic:travel_drink`, `_travel_action == "drink"`;
- walk to food, `wakefulness = SLEEP_CRITICAL_THRESHOLD + 0.01`: `"sleep"` is executed and the walk is cleared;
- no walk, `wakefulness = 0.25`: `"sleep"` is executed, with no replacement.

On `0b4ad2e` the first case fails (`'sleep' == 'drink'`).
