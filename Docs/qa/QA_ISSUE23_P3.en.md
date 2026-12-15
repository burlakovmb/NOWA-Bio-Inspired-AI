# QA report — Issue #23 point 3 (drop the swarm signal pass from the colony tick)

Russian version: [QA_ISSUE23_P3.ru.md](QA_ISSUE23_P3.ru.md)

Scope: issue #23 point 3 only. Owner decision: [comment on 2026-12-12](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/23#issuecomment-7652764164). #121 is not in this change.

## Changes verified

| Item | Result |
|------|--------|
| `SimulationRunner._tick_once` no longer calls `swarm.update_signals()` | Removed from `Demo/Colony chinchillas/src/simulation_runner.py` |
| `ColonySwarmBridge.update_signals` and `test_bridge_update_signals_delivers_payload` | Unchanged |
| Core `src/` (`swarm.py`, `Agent.observe_external_input`, external interaction layer) | Untouched |
| Docs: the colony does not run the pass; the bridge method remains; social perception is zones and the alarm call (`ChinchillaAgent._perceive`, `_perceive_alarm_calls`); extension is #121 | `SPEC_ColonySwarmBridge`, `IMPLEMENTATION_DESCRIPTION`, `COLONY_SPEC`, both languages. The PR #119 wording that the runner still keeps the call is replaced, not repeated |
| Colony README | No README in `Demo/Colony chinchillas/` |
| Runner test | No test asserted that the runner calls `update_signals`. Added `test_runner_tick_does_not_call_update_signals` |

## Commands and results

From repository root. The digest is every animal's zone and action on every tick (`tools/bench_issue_28_colony.py`).

```bash
python3 tools/bench_issue_28_colony.py --first-seed 1 --seeds 1 --animals 12 --minutes 2 --sim-clock
```

Before and after removing the call (same tree, simulated clock):

| seed | animals | minutes | deaths | births | digest |
|------|---------|---------|--------|--------|--------|
| 1 | 12 | 2 | 0 | 0 | `d9627659243639c8` |

The two rows are the same, including the other bench fields (`mean_stress` 0.0057, `food_intake` 0.072, `scares` 1, `reaction_s_median` 0.1, `heard_share` 1.0, `cascade_mean` 0, `flee_s_median` 0.2, `fled` 1).

```bash
python3 -m pytest -q --no-header -p no:warnings "Demo/Colony chinchillas/tests"
```

Result: **354 passed** in 108.46s.

## Notes

- A test that the runner does not call `update_ecology` does not exist; the new test follows that request and found no analog to copy.
- Longer seeds, deaths, and runs past 45 minutes stay with the later #23 QA, as the owner left them.
