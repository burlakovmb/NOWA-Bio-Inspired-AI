# QA — issue #110: hunger and thirst mortality

Russian: [issue-110-hunger-thirst-mortality.ru.md](issue-110-hunger-thirst-mortality.ru.md). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/110. PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/160. Branch: `team/issue-110-hunger-thirst-mortality`. HEAD at run time: `b82eec3` (`b82eec39f60a32f8d9bd02774342ef116d760a86`). Base: `origin/main` `70721c5` (`70721c58d3d7c64086ca5947b18ebbb14a712944`).

Product code and developer tests were not changed in this pass. No new PR was opened and nothing was merged. CI was looked up once and was not watched. The full pytest suite was not run locally.

This pass checks the round-3 owner rule: lethal drain starts at `HUNGER_CRITICAL_THRESHOLD` (`0.85`) and `THIRST_CRITICAL_THRESHOLD` (`0.82`). The need band `[0.60, 0.85)` / `[0.58, 0.82)` still motivates eating and drinking and still charges ordinary unmet-need cost and penalty-band stress.

Machine: Python 3.12.3, pytest 9.2.0. Colony probes used `PYTHONPATH="Demo/Colony chinchillas/src:src"` and `SDL_VIDEODRIVER=dummy`. Independent probes lived under `/tmp` and were not committed.

## Verdict

**PASS.**

On `b82eec3` the round-3 thresholds hold. In the need band, awake `rest_time` stays above zero and empty bowls at the crumb/drop floors do not charge `RESOURCE_MISSING_ENERGY_PENALTY_PER_S` / `WATER_MISSING_ENERGY_PENALTY_PER_S`. At `hunger >= 0.85` / `thirst >= 0.82`, awake `EnergySystem.update` receives `rest_time = 0.0`, the 1/12 s `#39` slice and `_body_step_carry` stay in place, and the empty-resource penalties fire at `0.046` / `0.016`. An animal with `water = 0.016` loses energy through the old `0.6–0.9` plateau and dies of `exhaustion`. A dry waterer or empty bowls release an open `drink`/`eat` hold. Conception follows the animal's own hunger/thirst, not bowl stock. `healthy-8` and `healthy-12` recorded 0 deaths. `overcrowd-50` recorded 50/50 exhaustion deaths and 0 sleeping deaths. `src/` is unchanged versus `origin/main`.

One save/load hole remains: `ColonyStorage` still does not persist `hunger`, `thirst`, or Process S. That gap is older than this PR (`colony_storage.py` is unchanged versus `origin/main`) and is recorded below. It does not undo the live-run DoD.

## Coverage

- scenarios: 24 passed / 1 failed / 2 not run

| # | Check | Result |
| --- | --- | --- |
| 1 | `git diff origin/main -- src/` is empty | Pass. 0 bytes. Three-dot `origin/main...HEAD -- src/` is also empty. Changed files: `colony_agent.py` and four colony tests |
| 2 | Need band `[0.60, 0.85)` / `[0.58, 0.82)`: awake rest stays on | Pass. At hunger `0.60` / thirst `0.58`, and at `0.849` / `0.819`, recorded `rest_time` was `1.0`. `_penalty_band_open()` true, `_critical_need_open()` false |
| 3 | Need band: empty-resource energy penalties stay off at crumbs/drops | Pass. Mid-band hunger `0.72` / thirst `0.70`, stock `0.046` / `0.016`, 1 s metabolism: energy stayed `0.80`. Developer tests `test_need_band_skips_empty_resource_penalties_at_the_floors` and `test_need_band_does_not_charge_empty_bowl_penalty` agree |
| 4 | Need band still charges ordinary unmet-need cost | Pass. Hunger `0.70`, action `explore`, 1 s: energy `0.80 → 0.78` |
| 5 | Critical thirst `0.82`: awake `rest_time = 0.0` and water penalty at `0.016` | Pass. Rest times all `0.0`. Energy `0.80 → 0.77` (`0.015 * RESOURCE_CONSUMPTION_MULTIPLIER 2.0`) |
| 6 | Critical hunger `0.85`: awake `rest_time = 0.0` and food penalty at `0.046` | Pass. Rest times all `0.0`. Energy `0.80 → 0.76` (`0.02 * 2.0`) |
| 7 | Stock just above the floors does not charge the missing-resource penalty | Pass. Pellets/hay `0.051`, water `0.021`, hunger/thirst `0.90`: energy stayed `0.80` |
| 8 | `#39` 1/12 s slice and `_body_step_carry` persist | Pass. `COLONY_BODY_STEP_S = 1/12`. After a `0.05` s critical body step, save/load kept `_body_step_carry = 0.05`. Tick flags `_food_acquired_this_tick` / `_water_acquired_this_tick` are not serialized |
| 9 | No drinkable water: energy leaves `0.6–0.9` and the animal dies of exhaustion | Pass. Isolated male, thirst `0.90`, water held at `0.016`, refill off: lowest energy `0.070`, death `exhaustion` at `16.0` s |
| 10 | Need-band thirst without water does not die in the old lethal window | Pass. Thirst held `<= 0.70` for 15 s: alive, energy `0.575` |
| 11 | Dry waterer + food: critical thirst/hunger switches from `drink` to `eat`; failed drink still costs thirst | Pass. Open `drink` hold at the dry waterer: `eat` appeared, `drink` ticks `0/30`. Direct `_apply_unmet_need_cost`: thirst `0.90`, action `drink`, water `0.016`: energy `0.80 → 0.775` |
| 12 | Empty bowls + water: open `eat` hold switches to `drink` | Pass. `drink` appeared, `eat` ticks `0/28` |
| 13 | Empty bowls/waterer do not block sated conception; `resource_share` follows physiology | Pass. Stocks `0`, hunger/thirst `0.15`: `mount_display` accepted, pregnancy started. Share `0.90` when sated on empty bowls, `0.30` at hunger `0.70` |
| 14 | `hunger >= 0.60` or `thirst >= 0.58` blocks conception; `0.599` / `0.579` do not; stress `>= 0.82` and energy `<= 0.30` still block | Pass. Hunger `0.60` blocked initiation. Thirst `0.58` made the female unreceptive. Stress `0.82` blocked receptivity. Energy `0.30` rejected with `low_energy` |
| 15 | Critical thirst/hunger wakes unless Process S is at the sleep-death line | Pass. `_must_wake_to_drink_or_eat()` true at thirst `0.82` and hunger `0.85` with Process S `0.75`; false at `SLEEP_CRITICAL_THRESHOLD` `0.9` |
| 16 | `healthy-8` / `healthy-12`, seed 1, normal refill, 720 s, births on: 0 deaths | Pass. Both ended with the starting count, 0 deaths, 0 births (maturity is 900 s). Mean energy stayed about `0.98`. No animal reached thirst `0.82` in the sampled window |
| 17 | Capacity neighbourhood 38 / 40 / 42, seed 1, 720 s, births off: thinning after thirst crosses `0.82` | Pass as observation. 38 → 26 (12 exhaustion deaths from 552 s). 40 → 19 (21 deaths from 539 s). 42 → 8 (34 deaths from 510 s). After the 600 s refill, survivors recovered energy and thirst fell below `0.82`. Sleeping deaths `0` |
| 18 | `overcrowd-50`, seed 1, 720 s: extinction after `0.82` is known; no deaths while sleeping | Pass. 50/50 `exhaustion`, first death `431.5` s, last by `558` s, before the 600 s refill. Sleeping deaths `0`. Matches the PR note that this extinction is not itself a bug |
| 19 | `scarce-12`, water refill `0.25`, 1200 s, seed 1 | Pass. 12/12 `exhaustion` between `1037` s and `1144` s |
| 20 | Targeted pytest listed in the DoD | Pass. `141 passed`, `132.66` s, exit 0. Files: `test_issue_110_hunger_thirst_mortality.py` (15), `test_issue_80_food_economy.py` (24), `test_colony_dt_invariance.py` (22), `test_fix_colony_no_rest.py` (4), `test_issue_25_social_offers.py` (9), `test_reproduction.py` (9), `test_issue_56_rate_relief.py` (10), `test_issue_80_travel_goal.py` (14), `test_issue_95_sleep_choice_travel.py` (11), `test_issue23_mating_compatibility.py` (12), `test_issue24_silent_failures.py` (11) |
| 21 | `_run_open_hold_body` / `_advance_autonomous_body` / penalty service / travel redirect | Pass. Hold body still slices through `_advance_autonomous_body`. Critical rest is patched only for that call and restored in `finally`. Dry waterer / empty bowls interrupt a held `drink`/`eat`. `_penalty_service_action` forces `drink` only while water is drinkable and `eat` only while food is edible |
| 22 | `resource_blocks_reproduction` is off the mating/conception gates | Pass. `colony_agent.py` no longer imports it. `_can_initiate_offer`, `_is_receptive`, and the female `mount_display` path use `_physiology_blocks_mating()`. Reproductive `resource_share` is `_physiological_resource_share()` |
| 23 | Save/load keeps hunger, thirst, and Process S | **Fail.** See defect below. Pre-existing: `colony_storage.py` is unchanged versus `origin/main` |
| 24 | Independent unit probes | Pass. 21/21 after the live checks above |
| 25 | CI on PR #160, one look, no watch | Recorded. Check `tests / pytest` on `b82eec3` was `SUCCESS` ([run 51929064882](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51929064882)) |
| 26 | Full local pytest | Not run. Left to CI, as instructed |
| 27 | Interactive colony GUI | Not run. The change is physiology, holds, and conception gates, covered by headless tests and probes |

Targeted pytest, exit 0:

```
SDL_VIDEODRIVER=dummy PYTHONPATH="Demo/Colony chinchillas/src:src" python3 -m pytest \
  "Demo/Colony chinchillas/tests/test_issue_110_hunger_thirst_mortality.py" \
  "Demo/Colony chinchillas/tests/test_issue_80_food_economy.py" \
  "Demo/Colony chinchillas/tests/test_colony_dt_invariance.py" \
  "Demo/Colony chinchillas/tests/test_fix_colony_no_rest.py" \
  "Demo/Colony chinchillas/tests/test_issue_25_social_offers.py" \
  "Demo/Colony chinchillas/tests/test_reproduction.py" \
  "Demo/Colony chinchillas/tests/test_issue_56_rate_relief.py" \
  "Demo/Colony chinchillas/tests/test_issue_80_travel_goal.py" \
  "Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py" \
  "Demo/Colony chinchillas/tests/test_issue23_mating_compatibility.py" \
  "Demo/Colony chinchillas/tests/test_issue24_silent_failures.py" \
  -q --tb=line
```

`141 passed, 1 warning in 132.66s`

The warning is the pygame `pkg_resources` deprecation, not a failure.

## Defects

### [MAJOR] Save/load drops hunger, thirst, and Process S

- **Steps**: 1) Create a colony animal. 2) Set `hunger = 0.91`, `thirst = 0.88`, `energy = 0.44`, Process S `0.33`. 3) `ColonyStorage.save` / `load_colony`. 4) Read the loaded animal.
- **Expected**: Loaded hunger, thirst, and wakefulness match the save, so a critically thirsty animal stays critical after load and the new lethal drain can continue.
- **Fact**: Runtime JSON has no `hunger` or `thirst` keys. After load: hunger `0.2758`, thirst `0.1952`, energy `0.44` (energy is kept), Process S `0.0`. Constructor defaults refill hunger/thirst from the animal RNG (`0.2 + U(0, 0.12)` and `0.18 + U(0, 0.12)`).
- **Where**: `Demo/Colony chinchillas/src/colony_storage.py` (`_serialize_agent` / `_restore_saved_agent`); defaults in `Demo/Colony chinchillas/src/colony_agent.py`
- **Severity**: major

This gap is older than PR #160: `git diff origin/main -- Demo/Colony chinchillas/src/colony_storage.py` is empty. It now matters more, because hunger and thirst can kill. `_body_step_carry` itself round-trips.

### [TRIVIAL] Unused `resource_blocks_reproduction` helper

- **Steps**: 1) Search the colony tree for `resource_blocks_reproduction`. 2) Read mating gates in `colony_agent.py`.
- **Expected**: Dead bowl-stock gate is gone, or the leftover helper is unused on purpose and noted.
- **Fact**: The helper still lives in `colony_reproduction_helpers.py`. Nothing in the colony demo calls it. Mating uses `_physiology_blocks_mating()`.
- **Where**: `Demo/Colony chinchillas/src/colony_reproduction_helpers.py`
- **Severity**: trivial

### [TRIVIAL] `_physiology_blocks_mating` docstring says "critical"

- **Steps**: 1) Read `_physiology_blocks_mating`. 2) Compare with conception checks at `0.60` / `0.58`.
- **Expected**: The comment matches the gate. DoD blocks conception at the need thresholds, not only at `0.85` / `0.82`.
- **Fact**: The method returns `_penalty_band_open()` (`hunger >= 0.60` or `thirst >= 0.58`). Behavior matches the DoD. The docstring says "Critical hunger or thirst".
- **Where**: `Demo/Colony chinchillas/src/colony_agent.py` (`_physiology_blocks_mating`)
- **Severity**: trivial

## Recommendations

- Persist `hunger`, `thirst`, and Process S in `ColonyStorage`, and add a round-trip test that a critically thirsty animal stays critical after load. That is the first save/load fix; it is outside the files this PR already changed.
- Add a developer test that an open `action_hold` on `drink` at `water <= 0.02` yields, and the symmetric empty-bowl `eat` hold. Independent probes covered both paths; `test_issue_110_hunger_thirst_mortality.py` covers the dry-waterer switch without asserting an already-open hold commit.
- Drop or stop exporting unused `resource_blocks_reproduction` once mating no longer needs it.
- Keep `overcrowd-50` extinction as a known balance result, not a release blocker. Capacity runs 38/40/42 show thinning rather than growth through the dry spell.
- Leave the full suite to CI.

## Release readiness

Ready with caveats. Live hunger/thirst mortality, dry-resource unpinning, physiology-only conception, sleep wake, healthy colonies, and the targeted tests match the round-3 DoD on `b82eec3`. Save/load still forgets hunger and thirst; that hole is older than this PR and should be closed before a save file is treated as a continuation of a starving colony. Merge is out of scope for this pass.
