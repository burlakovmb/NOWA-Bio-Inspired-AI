# QA — issue #95: colony walk to water or food survives a cancelled sleep choice

Russian: [issue-95-sleep-choice-travel.ru.md](issue-95-sleep-choice-travel.ru.md)

Spec: [issue-95-sleep-choice-travel.en.md](../specs/issue-95-sleep-choice-travel.en.md). Updated spec: [issue-80-colony-food-economy.en.md](../specs/issue-80-colony-food-economy.en.md). Branch: `fix/issue-95-sleep-choice-travel`. Baseline: `a28feb6` (`main`). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/95.

Machine: Windows, Python 3.12.10, pytest 9.2.0 (`SDL_VIDEODRIVER=dummy`, `SDL_AUDIODRIVER=dummy`, `NOWA_STRICT_LEARNING=1` in core tests).

---

## Verdict

**PASS.**

All four acceptance criteria of issue #95 hold:

1. A `"sleep"` choice cancelled on the same tick — either by penalty-band thirst/hunger (`_must_wake_to_drink_or_eat()`) or because Process S has not reached onset (`wakefulness < 0.70` with `_sleep_entered_by_need == False`) — no longer clears `_travel_action` in `_resolve_executed_action` or `_interpret_action`. The animal continues its walk (`drink` / `eat`, `homeostatic:travel_...`) instead of dropping into `rest`.
2. Real sleep bouts (including critical Process S `>= 0.9`), `alarm_call`, and shelter reflexes (`hide`, `flee`) still clear `_travel_action`.
3. The #94 bench (`12 seeds × 10 animals × 15 min`, `--sim-clock`) has `0` deaths at both `FEAR_CONTAGION_CONFLICT = 0.1` and `0.0`. With `action_hold = False` on the original repro seed 6 (`FEAR_CONTAGION_CONFLICT = 0.0`, `15` min), exhaustion deaths drop from `1` on `a28feb6` to `0` on the branch.
4. Core `src/` is untouched (`git diff main -- src/` is empty).

---

## 1. Test suites

| Suite | Result | Notes |
| --- | --- | --- |
| `Demo/Colony chinchillas/tests` | `343 passed` | `332` on `a28feb6` + `1` split test in `test_issue_80_travel_goal.py` + `10` new tests in `test_issue_95_sleep_choice_travel.py` |
| `Demo/Tamagochi Chinchilla` + `Demo/Warriner Validation` | `53 passed` | Tracked `Demo/Tamagochi Chinchilla/saves/*.json` restored after run |
| `tests` (core, `NOWA_STRICT_LEARNING=1`) | `1023 passed, 4 skipped` | `test_k01_colony_ablation.py`, `test_k02_decide_act_learn.py`, `test_qa_pr36_colony_core.py`, and `test_issue17_hippocampus_*` all pass; `src/` has `0` diff |

*(Local Windows sandbox note: tests opening localhost sockets — `tests/test_mcp_http.py`, `tests/test_external_interaction_layer.py`, and Virtual Company mock-MCP tests — hit Windows sandbox socket restrictions `[WinError 10013]`; `tests/test_qa_pr35_sleep_learning.py::test_variance_gate_follows_real_reward_history_per_state` is `PYTHONHASHSEED`-sensitive on unmodified `a28feb6`.)*

New tests in `Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py`:

| Test | Checks |
| --- | --- |
| `test_micro_repro_without_hold_does_not_drop_walk_into_rest` | `0.2` s steps with `action_hold=False`: `"sleep"` after `"drink"` keeps `_travel_action == "drink"` and `current_action == "drink"` |
| `test_thirst_penalty_cancelled_sleep_reaches_waterer[False/True]` | `house` → `floor` → `bowl_hay` → `waterer` completes and drinks despite penalty-cancelled `"sleep"` choices |
| `test_pre_onset_cancelled_sleep_keeps_walk_and_reaches_waterer[False/True]` | `thirst = 0.52`, `wakefulness = 0.25` (< `0.70`): pre-onset `"sleep"` choices keep the walk until `waterer` |
| `test_interpret_action_clears_walk_only_when_sleep_bout_starts` | Direct check on `_interpret_action("sleep")` across penalty-band, pre-onset, real onset (`>= 0.70`), and critical Process S (`>= 0.9`) |
| `test_real_sleep_alarm_and_flee_reflex_still_clear_walk[False/True]` | Real sleep bout, `alarm_call`, and `flee` reflex still clear `_travel_action` |
| `test_extended_2400s_colony_survives_at_zero_fear_contagion` | `2400` s (`40` min, 4 refill days, past maturity) at `FEAR_CONTAGION_CONFLICT = 0.0`, `action_hold=True`: `0` deaths, `0` dropped walks |
| `test_extended_no_hold_210s_seed6_survives_past_105s_repro` | `210` s (`2×` the original `105` s death time) on seed 6 at `FEAR_CONTAGION_CONFLICT = 0.0`, `action_hold=False`: `0` deaths, `0` dropped walks |

---

## 2. Issue #94 bench (`12 seeds × 10 animals × 15 min`, `--sim-clock`) and walk-clear trace

Harness: `tools/bench_issue_28_colony.py --sim-clock` (`seeds 1..12`, `10` animals, `15` simulated minutes, one `0.8` stress scare every `60` s), plus seed 6 with `action_hold = False` (`15` simulated minutes) at both `FEAR_CONTAGION_CONFLICT` values.

### 2.1 Colony metrics (before `a28feb6` vs branch)

| Configuration | Tree | Deaths | Births | Mean stress | Food intake |
| --- | --- | ---: | ---: | ---: | ---: |
| `action_hold=True`, `FEAR_CONTAGION_CONFLICT=0.1` (`12` seeds) | `a28feb6` | `0` | `0` | `0.0163 ± 0.0025` | `0.3670 ± 0.0076` |
| `action_hold=True`, `FEAR_CONTAGION_CONFLICT=0.1` (`12` seeds) | branch | `0` | `0` | `0.0160 ± 0.0022` | `0.3665 ± 0.0065` |
| `action_hold=True`, `FEAR_CONTAGION_CONFLICT=0.0` (`12` seeds) | `a28feb6` | `0` | `0` | `0.0163 ± 0.0025` | `0.3670 ± 0.0076` |
| `action_hold=True`, `FEAR_CONTAGION_CONFLICT=0.0` (`12` seeds) | branch | `0` | `0` | `0.0160 ± 0.0022` | `0.3665 ± 0.0065` |
| `action_hold=False`, `FEAR_CONTAGION_CONFLICT=0.1` (seed `6`, `15` min) | `a28feb6` | `0` | `0` | `0.2646` | `0.3900` |
| `action_hold=False`, `FEAR_CONTAGION_CONFLICT=0.1` (seed `6`, `15` min) | branch | `0` | `0` | `0.1935` | `0.3900` |
| `action_hold=False`, `FEAR_CONTAGION_CONFLICT=0.0` (seed `6`, `15` min) | `a28feb6` | **`1`** | `0` | `0.2276` | `0.3480` |
| `action_hold=False`, `FEAR_CONTAGION_CONFLICT=0.0` (seed `6`, `15` min) | branch | **`0`** | `0` | `0.1823` | `0.3900` |

### 2.2 Walk-clear and walk-keep trace (`drink` / `eat`)

| Event (`drink / eat`) | `hold=True` (`12` seeds, `a28feb6`) | `hold=True` (`12` seeds, branch) | `hold=False` (seed `6`, `fear=0.0`, `a28feb6`) | `hold=False` (seed `6`, `fear=0.0`, branch) |
| --- | ---: | ---: | ---: | ---: |
| Cleared by cancelled `sleep` (penalty band) | `12 / 1` | **`0 / 0`** | `173 / 32` | **`0 / 0`** |
| Cleared by cancelled `sleep` (before Process S onset) | `0 / 0` | **`0 / 0`** | `284 / 162` | **`0 / 0`** |
| Cleared by `alarm_call` or shelter reflex | `5 / 1` | `2 / 1` | `11 / 3` | `4 / 0` |
| Cleared by death during active walk | `0 / 0` | `0 / 0` | `1 / 0` | **`0 / 0`** |
| Ended at goal (portion taken + `_travel_bite_impossible`) | `1119 / 934` | `1123 / 933` (`806/653` portion + `317/280` gate) | `4558 / 3250` | `4714 / 3697` (`80/64` portion + `4634/3633` gate) |
| **Walks preserved across a cancelled `sleep` choice** | `0 / 0` | **`5 / 1`** | `0 / 0` | **`92 / 112`** |

Under `action_hold=True`, the `7` seeds that had zero cancelled-sleep walk drops on `a28feb6` (seeds `2, 5, 6, 7, 8, 10, 11`) produce **bit-for-bit identical** trajectory digests on the branch (`dec2b5d7b712579c`, `f5db2b7cd3d22565`, `4fc7130465acdbd5`, `eb262d9c62f53eec`, `6aa968fcc900f03c`, `5680446c4f1f0a38`, `6e0624ac20435529`), confirming zero unintended side effects outside ticks where a cancelled `"sleep"` choice previously dropped an active walk.

---

## 3. Extended-lifetime endurance runs (`3×` = `45` min and `5×` = `75` min)

To check whether longer lifetimes expose latent walk or survival instabilities once animals cross maturity (`MATURITY_AGE_S = 900` s), multiple `REFILL_DAY_S = 600` s resource cycles, reproduction, and repeated alarm scares (`SCARE_EVERY_S = 60` s), the #94 harness (`10` founders, `action_hold=True`, `--sim-clock`) was run at `3×` (`45` min = `2700` s) and `5×` (`75` min = `4500` s):

| Horizon | `FEAR_CONTAGION_CONFLICT` | Seeds | Deaths | Total births | Min living energy | Max thirst / hunger / wake | Stuck walks | Walks kept on cancelled `sleep` |
| --- | ---: | --- | ---: | ---: | ---: | --- | ---: | ---: |
| `45` min (`3×`) | `0.1` | `1..6` | **`0`** | `46` (`3–15`/seed) | `0.1694 – 0.3370` | `0.6120 / 0.6294 / 0.7055` | `0` | `45` (`33` drink, `12` eat) |
| `45` min (`3×`) | `0.0` | `1..6` | **`0`** | `32` (`2–10`/seed) | `0.2300 – 0.3440` | `0.6120 / 0.6212 / 0.7040` | `0` | `64` (`43` drink, `21` eat) |
| `75` min (`5×`) | `0.0` | `3, 6` | `6, 8` | `10, 10` | `0.0800` | `0.6075 / 0.6215 / 0.7048` | `0` | `34` (`24` drink, `10` eat) |

Observations from the `3×` and `5×` horizons (outside issue #95 scope, recorded for future balancing):

1. **Up to `45` simulated minutes (`3×` bench), `0` animals die** across all `12` runs (`6` seeds × `2` fear values), even as colonies grow from `10` to `12–25` animals.
2. **At `75` simulated minutes (`5×` bench, population `20` animals)**, walks to water and food remain completely healthy (`0` stuck walks; `max_thirst <= 0.6075` and `max_hunger <= 0.6215` never approach critical `0.85` / `0.90`). The late `exhaustion` deaths (`energy <= 0.08`) are caused by cumulative waking/gestation energy drain outpacing infrequent Process S onset (`0.70`), since energy recovery is tied to sleep bouts rather than food intake.
3. **Minor PR #101 corner case (1 tick in 270,000 animal-ticks on seed 1, `45` min, `fear=0.0`):** in `_resolve_executed_action`, `_penalty_service_action` clears an `"eat"` walk when `served == "drink"` (`thirst >= 0.58`), but its action override exempts `action == "sleep"`, so a simultaneous penalty-cancelled `"sleep"` choice returns `"sleep"` → `"rest"` for that single tick before `"drink"` starts on the next decision. Left untouched to keep PR #101's `_penalty_service_action` logic strictly unchanged in this fix. After PR #105 was merged the case became frequent, and the follow-up fixes it, see section 4.

---

## 4. Follow-up: a cancelled sleep during a walk to the other bowl

Spec: [section 4](../specs/issue-95-sleep-choice-travel.en.md). Branch: `fix/issue-95-penalty-cancelled-sleep`. Baseline: `0b4ad2e` (`main` after PR #104 and PR #105 were merged).

Machine: Windows 11, Python 3.12.10, pytest 9.2.0, pygame 2.6.1 (`SDL_VIDEODRIVER=dummy`, `SDL_AUDIODRIVER=dummy`).

**Verdict: PASS.** A sleep the penalty band cancels during a walk to the other bowl is replaced by the served action, and the `2400` s window no longer drops walks. A real sleep bout, and a cancelled sleep with no active walk, behave as before.

### 4.1 Tests

| Check | `0b4ad2e` | Branch |
| --- | --- | --- |
| `test_penalty_band_turns_cancelled_sleep_on_a_food_walk_into_drink` | `1 failed` (`'sleep' == 'drink'`) | `1 passed` |
| `test_extended_2400s_colony_survives_at_zero_fear_contagion`, one run at a time | `4` failures in `6` runs, all with `cancelled_sleep_clears == 1` | `20` passes in `20` runs |
| CI `tests` on `main` (Ubuntu, Python 3.12) | `1 failed, 2484 passed, 12 skipped`, the same test: [run 48333965654](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/48333965654) | — |
| `Demo/Colony chinchillas/tests` | — | `353 passed` |

### 4.2 The test window over repeated runs

The harness repeats `_run_colony_window` from the test: `4` animals, `2400` s, `dt = 0.25`, `FEAR_CONTAGION_CONFLICT = 0.0`, `action_hold = True`, and `time.time()` follows simulated time. Runs of one seed are not bit-stable, even with `PYTHONHASHSEED=0`, so series of runs are compared, not trajectory digests. Each run is a separate process.

| Seeds | Tree | Runs | Runs with a dropped walk | Cancelled sleep during a walk to the other bowl: stayed `sleep` / became `drink` | Deaths | Mean energy | Min energy: lowest / mean over runs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `6` | `0b4ad2e` | `12` | **`6`** | `6 / 0` | `2` | `0.7741` | `0.0800 / 0.2140` |
| `6` | branch | `12` | **`0`** | `0 / 10` | `0` | `0.7755` | `0.1137 / 0.2436` |
| `1–5, 7, 8` (`3` runs each) | `0b4ad2e` | `21` | `0` | `0 / 0` | `0` | `0.7458` | `0.1625 / 0.2760` |
| `1–5, 7, 8` (`3` runs each) | branch | `21` | `0` | `0 / 0` | `0` | `0.7463` | `0.1750 / 0.2743` |

Observations:

1. On seed 6, `0b4ad2e` drops the walk in `6` of `12` runs. In those six runs minimum energy was `0.08–0.26`, and in two of them one animal died. On the branch the same situation came up in `10` of `12` runs, and in all ten the choice became `drink`. There are no deaths, and minimum energy in those runs was `0.11–0.37`. Twelve runs per tree are too few to call the dropped walk the cause of the deaths.
2. On the other seven seeds the case did not come up on either tree, and the figures match within run-to-run spread.
3. Outside this fix: a sleep the penalty band cancels with no active walk comes up `12–26` times per run on both trees. It still becomes `rest` (spec section 2.3), and `_interpret_action("sleep")` takes a hop towards shelter while doing so. Left unchanged.
