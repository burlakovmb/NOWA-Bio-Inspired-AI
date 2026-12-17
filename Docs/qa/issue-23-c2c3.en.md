# QA issue #23 PR-C2 and PR-C3 — consolidation threshold and perception horizon

Branch: `team/issue-23-pr-c2c3-threshold-perception`. Product head: `ac8fa74`. Base: `main` `9e3310d`. Pull request: [#127](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/127) (draft). Russian: [issue-23-c2c3.ru.md](issue-23-c2c3.ru.md).

Reviewed product commit `ac8fa74` only (`git diff 9e3310d..ac8fa74`). This report is a later docs commit on the same branch. Historical [issue-23-c1.en.md](issue-23-c1.en.md) / [issue-23-c1.ru.md](issue-23-c1.ru.md) are unchanged.

## Verdict

**PASS**

## Coverage

15 passed / 0 failed / 1 not run.

Machine for the local runs: Python 3.12.3, pytest 9.2.0. Colony imports follow `Demo/Colony chinchillas/src/colony_agent.py`, which inserts the core `src/`.

| Gate | Result |
| --- | --- |
| `COLONY_STABILITY_INDEX_THRESHOLD` and `pin_colony_consolidation_threshold` are gone from product code (create, birth, load) | Pass. No remaining symbol outside the historical C1 QA notes. |
| `AgentFactory._apply_genome_to_agent` writes `sleep.consolidation_threshold` onto `stability_index_threshold`, clamp `0..1`, same helper as `_build_sleep_manager` | Pass. Values `0`, `1`, `-0.2` → `0`, `1.4` → `1`, `0.3`. `nan` and `None` fall back to the registry default `0.3`. A second apply keeps the same `SleepManager` object. |
| No genome stays on the `SleepManager` default `0.5`. Default genome applies `0.3`. Custom `0.22` matches at creation, birth, and load | Pass. Other C1 fields still match a bare animal when the genome is the registry default. Colony clocks `30` and `22` stay put. |
| An old save that has a genome reapplies the gene. A save with no genome reloads `0.5` | Pass. A live threshold edited to `0.9` after spawn reloads as the stored gene `0.22`, and the perception factor `2.0` reloads as horizon `2`. |
| Portrait row `lr_consolidation_threshold` is default `0.3`, low `0.1`, high `0.6`, labels unchanged | Pass (`test_consolidation_portrait_matches_registry`). |
| `dr_perception_radius_factor`: `<= 0.75` → `0`, `> 1.25` → `2`, otherwise `1` | Pass for `0.75`, `0.7499`, `0.7501`, `1.25`, `1.2501`, registry edges `0.5` and `2.0`, default `1.0`, `-1`. No genome, a deleted gene, `None`, `nan`, `inf`, `-inf`, and a non-numeric value stay on `1`. Registry max `2.0` does not become 3 steps. |
| Horizon is used by `ZoneSnapshot.near(zone, horizon)` (cache key `(zone, horizon)`), by the scan without a snapshot, and by `_audible_alarm_calls` | Pass on both paths. For every zone plus `nowhere`, and horizons `0`, `1`, `2`, and `99`, `near` returns the same animals as `within_zone_horizon`. Horizon `1` matches `is_same_or_adjacent`. `floor` → `door` is 4 steps and is outside horizon `2`. `floor` → `shelf_upper` is 3 and is outside horizon `2`. |
| `contact` is a known animal in this zone. `nearby` is inside the horizon and not this zone. Unknown animals past the horizon are absent. Known animals past the horizon stay `distant` | Pass on both paths. |
| Fear contagion still requires category `contact`. `_animals_near` stays one step | Pass with and without a snapshot, including horizon `2`. An unknown animal in the same zone is still `unknown_nearby` and does not spread fear. |
| Neighbor suites | Pass. Zone matrix `10`, alarm `10`, contagion `7`, factory `22` (includes the new clamp test), swarm `test_tc_11_genomic_perception_radius` (`2.0` → radius `20`, `0.5` → radius `5`). |
| Docs and scope | Pass. EN/RU pairs [issue-13-demo-colony.en.md](../specs/issue-13-demo-colony.en.md) / [issue-13-demo-colony.ru.md](../specs/issue-13-demo-colony.ru.md) and [issue-54-affect-simulated-time.en.md](../specs/issue-54-affect-simulated-time.en.md) / [issue-54-affect-simulated-time.ru.md](../specs/issue-54-affect-simulated-time.ru.md) describe the new gate and the alarm horizon. The diff is 14 files. No D1/D2 files. No "open source" wording in the added spec text. `src/sleep.py` and `src/swarm.py` are untouched. The discrete horizon lives in the colony demo. |
| Empty perceive (alone in a zone, with and without a snapshot) | Pass. |
| Long colony comparison of thresholds `0.3` and `0.5` | Not run this session. |

Targeted tests:

```
python3 -m pytest -q --no-header -p no:warnings \
  tests/test_agent_factory.py \
  "Demo/Colony chinchillas/tests/test_issue23_colony_genes.py" \
  "Demo/Colony chinchillas/tests/test_issue23_perception_horizon.py" \
  "Demo/Colony chinchillas/tests/test_gene_labels.py" \
  "Demo/Colony chinchillas/tests/test_issue_28_zone_matrix.py" \
  "Demo/Colony chinchillas/tests/test_issue_54_alarm.py" \
  "Demo/Colony chinchillas/tests/test_issue_79_contagion.py" \
  tests/test_swarm_environment.py::test_tc_11_genomic_perception_radius
```

`69 passed in 2.67s` (factory 22, colony genes 7, perception horizon 7, gene labels 5, zone matrix 10, alarm 10, contagion 7, swarm radius 1).

A separate probe (69 checks, 0 failures) covered the literal cuts `0.75` / `0.7501` / `1.25` / `1.2501`, non-finite factors, the full zone matrix, save/load with a drifted threshold, and an empty perceive. The unit test `test_factor_boundaries_and_missing_gene` locks the cuts as the named constants plus `1e-9`, which is the same boundary.

`src/` change is the shared clamp in `AgentFactory` (`_consolidation_threshold_from_params`). It is host-agnostic and matches `_build_sleep_manager`. The colony no longer pins `0.5` after apply. `SleepManager` still starts at `0.5` when nothing applies a genome (`src/sleep.py` unchanged).

Checked and left as they are, because the DoD does not move them: social offers still use `is_same_or_adjacent`; turn order still calls `snapshot.near(zone)` at the default horizon 1 and then keeps only the same zone; `ColonySwarmBridge.update_signals` is not called from `SimulationRunner.tick`. The continuous swarm radius in `src/swarm.py` is unchanged.

## Defects

None.

## Questions / blockers

None.

`AgentFactory.extract_genome` returns the stored `GenomeVector` when the animal already has one. It does not copy the live `stability_index_threshold` back into the gene. A threshold edited to `0.9` on an animal whose gene is `0.22` extracts as `0.22`, and load applies `0.22`. That matches "old saves with a genome apply the gene". `extract_genome` is not in this diff. The C1 note that an extract would report the pinned `0.5` does not match this method when a genome is present.

## Recommendations

1. The literal cuts `0.7501` and `1.2501` passed in the QA probe. The committed test uses `PERCEPTION_RADIUS_OWN_ZONE_MAX + 1e-9` and `PERCEPTION_RADIUS_TWO_STEP_ABOVE + 1e-9`. Adding the four literals (`0.75`, `0.7501`, `1.25`, `1.2501`) to `test_factor_boundaries_and_missing_gene` would lock the DoD numbers in CI.
2. Birth already stores the recombined genome and applies consolidation. Horizon is read from that genome at perceive time. A newborn assertion on `dr_perception_radius_factor` would lock the same path the load probe already checked.
3. Do not fold the colony zone horizon into `src/swarm.py`. The tick does not send swarm social signals.

The long `0.3` versus `0.5` colony run was not repeated here. This slice checks that the gene is applied. It does not re-measure cortex or hippocampus drift.

## Release readiness

Ready for this C2+C3 slice. Draft #127 stays a draft until the owner marks it. QA did not merge and did not leave draft. D1 and D2 are not in this diff.

## CI

Head `ac8fa74`. Workflow run [50087058772](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/50087058772), workflow `tests`, event `pull_request`, attempt 1. Status completed, conclusion **success**. Head SHA `ac8fa74ccef0dceb7ffd7cee5ec62f052fb0c6dd`, base `main` `9e3310d21978c873594ec8e7c459fa5fef8cf44f`. Started `2026-12-17T15:20:49Z`, updated `2026-12-17T15:28:31Z`. The full suite was not re-run locally.
