# QA issue #23 PR-C1 — colony wakefulness and memory genes

Branch: `team/issue-23-pr-c1-colony-genes`. Product head: `4279c77`. Base: `main` `e101498`. Pull request: [#126](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/126) (draft). Spec: [issue #23, comment 7521420610](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/23#issuecomment-7521420610), points 6 and 7, with the owner decision of 16.12 that the colony consolidation gate stays 0.5 until the separate C2 comparison. Russian: [issue-23-c1.ru.md](issue-23-c1.ru.md).

Reviewed product commit `4279c77` only. This report is a later docs commit on the same branch.

## Verdict

**PASS**

Creation, birth, and load copy `wk_circadian_amplitude`, `wk_circadian_phase`, `wk_accumulation_factor`, `wk_recovery_factor`, and `lr_similarity_threshold` onto the animal's own components, with the same formulas as `AgentFactory._build_wakefulness` and `_build_hippocampus`. `lr_consolidation_threshold` stays in the genome and stays off the colony `SleepManager`. The colony gate is the explicit constant `COLONY_STABILITY_INDEX_THRESHOLD` (0.5), set at construction and again after every colony apply. The deferral is written in `colony_agent.py`, `src/agent_factory.py`, and both [issue-13-demo-colony.en.md](../specs/issue-13-demo-colony.en.md) and [issue-13-demo-colony.ru.md](../specs/issue-13-demo-colony.ru.md). `dr_perception_radius_factor` is outside this diff (C3). Point 7 of the spec, the selection counter, is outside PR-C1: `src/agent.py` is unchanged.

## Coverage

Machine for the local runs: Python 3.12.3, pytest 9.2.0. Colony imports follow `Demo/Colony chinchillas/src/colony_agent.py`, which inserts the core `src/`.

| Gate | Result |
| --- | --- |
| No genome: hippocampus 0.6, consolidation 0.5, default `WakefulnessState` | Pass. Same on a save whose `genome` key was removed before load (energy 0.58 restored). |
| Default genome: those component values match, colony consolidation stays 0.5 while the stored gene stays the registry default 0.3 | Pass. |
| One genome gives the same phenotype at creation, birth, and load | Pass (`test_creation_birth_and_load_match_for_one_genome`). |
| Save and load, including a save with no genome | Pass. New tests plus `test_storage.py` (round-trip, old save without new fields, old save with the genome key removed). |
| A second `AgentFactory._apply_genome_to_agent` leaves a factory agent unchanged; its consolidation gate stays the gene (0.22 custom, registry 0.3 on a default spawn) | Pass. Hippocampus, sleep manager, and wakefulness keep their object identity. Wakefulness level 0.4 stays. |
| `WAKEFULNESS_ACCUMULATION_FACTOR` 30 and `SLEEP_RECOVERY_DURATION_FACTOR` 22 stay the colony clocks | Pass. A factor 1.5 sets `accumulation_rate` to `1.5 * WakefulnessState.ACCUMULATION_RATE` (`2.6041666666666665e-05`), and one simulated second of waking pressure is 1.5 times the unscaled pressure (`0.00078125` vs `0.0005208333333333333`). |
| `initializing()` around apply, stable tier quiet while awake, stable tier moves in `Agent.sleep` | Pass. Strict mode `NOWA_STRICT_LEARNING=1`. |

Targeted tests, the set the developer counted as 40:

```
python3 -m pytest -q --no-header -p no:warnings \
  tests/test_agent_factory.py \
  "Demo/Colony chinchillas/tests/test_issue23_colony_genes.py" \
  "Demo/Colony chinchillas/tests/test_storage.py" \
  "Demo/Colony chinchillas/tests/test_two_tier_host.py" \
  "Demo/Colony chinchillas/tests/test_issue27_inheritance.py"
```

`40 passed in 1.38s` (21 factory, 7 new colony gene tests, 7 storage, 1 two-tier host, 4 inheritance).

Short colony, seed `23`, four animals `c1-23-0` … `c1-23-3`, `rng_seed = 23 * 100 + index`, `dt = 0.25`. Digest of `(agent_id, position, current_action, energy, hunger, thirst, wakefulness, stress, hippocampal episode count)` per tick. `time.time` was frozen at `1700000000` because an unfrozen repeat of the same commit changes wakefulness at about `1e-8` and the digest moves. With the clock frozen, each digest repeated, and the PR matched `main` at `e101498`:

| Run | Ticks | sha256 |
| --- | --- | --- |
| Default genome, 4.0 s | 16 | `79347bf21869c2562b5e60da1fc71697af858f96a8b9da07c334158f82d028f5` |
| No genome, 4.0 s | 16 | `01a7d1c396d2615ebe152646d8bc0ba6ae79d95ff264cb435cf1ed89dd4c24a6` |
| Default genome, 20.0 s | 80 | `6b641099171ca8a1087c912b3640ddb6dd7c6cbffd5018a51009a952072ba081` |
| No genome, 20.0 s | 80 | `cfc72b91c6767bc8a59bdb9d722f6327b5a7e7321449ada92bff2a93709f7e58` |

Last 4.0 s tick, default genome, both trees: `corner/socialize`, `wheel/explore`, `shelf_lower/rest`, `house/groom_self`.

A default genome and a missing genome already take different trajectories on `main` `e101498`, because `_apply_genome_to_agent` already copies the other gene groups. This PR leaves that pair of digests unchanged. The C1 fields themselves match between a default genome and no genome (consolidation 0.5, similarity 0.6, class wakefulness rates, `colony_expected_wake_interval_s()` = 403.2 s).

On this PR a custom genome (amplitude 0.42, phase 0.8, accumulation 1.5, recovery 0.5, similarity 0.45, consolidation gene 0.22) reaches those component values and keeps consolidation at 0.5. The same custom genome on `e101498` leaves the constructor rates and similarity 0.6. That is the C1 behavior change.

`colony_expected_wake_interval_s()` is 403.2 s on both commits (`0.7 * 0.3 * 16 * 3600 / 30`). The core edit in `src/agent_factory.py` shares the wakefulness and similarity formulas and leaves `stability_index_threshold` on the manager built by `_build_sleep_manager`. A host that pins its own gate keeps that gate.

## Defects

None.

## Recommendations

Two questions from the developer. Both stay outside the defect list.

1. Portrait versus registry. `genome_portrait.py` still shows `lr_consolidation_threshold` as default 0.5, range 0.2–0.9 (lines 281–282). `GENE_REGISTRY` is default 0.3, range 0.1–0.6 (`src/genome.py`). This commit does not edit the portrait. The original spec asked to align that row in the same subsection as switching the colony gate to the gene. The 16.12 decision keeps the live colony gate at 0.5 until C2, and the portrait still describes that 0.5 gate. Align the portrait in C2 together with the 0.3-versus-0.5 colony comparison the spec asked to publish. The portrait was already a separate table from the registry (for example `wk_recovery_factor` and the similarity range). That is context for C2, and it is pre-existing.

2. `colony_expected_wake_interval_s()` and `wk_accumulation_factor`. The C1 gates hold. The function stays on `WakefulnessState.ACCUMULATION_RATE` times the colony clock 30, so the default factor 1.0 still matches 403.2 s, and the constructor stores that value on `plasticity.expected_wake_interval_s` before the genome rates are applied. Factor 1.5 scales measured waking pressure by 1.5 and leaves the interval at 403.2 s. Real Process S and the labile time window then diverge for a factor other than 1.0. Spec point 6 asks to report the sleep-timing change and to leave issues #85 and #56 untuned. Record this split on its own. It is a limitation of C1, and the gates on clocks 30 and 22 stay satisfied.

For C2: publish the 0.3-versus-0.5 comparison before any colony gate change, and remember that `AgentFactory.extract_genome` reads `stability_index_threshold` back into `lr_consolidation_threshold`. Colony save writes the stored `GenomeVector`, so today's save keeps 0.3. An extract of a colony animal would report the pinned 0.5.

## Release readiness

Ready for this C1 slice. The owner can take draft #126 out of draft. The 0.3 colony gate, the portrait row, the perception radius, and the selection counter stay later work. QA did not merge.

## CI

Head `4279c77`. Check run `pytest` `153543719799`, workflow run [49832429342](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/49832429342/job/153543719799). Status completed, conclusion **success**. Python 3.12.16. `2555 passed, 12 skipped, 25 warnings in 501.40s (0:08:21)`. Started `2026-12-16T15:25:32Z`, finished `2026-12-16T15:34:07Z`. The legacy combined status has an empty status list (`pending`); the check run is the result. The log ends with the existing warning set (return-not-none, role-config, swarm tick) and a Node.js 20 deprecation notice from the runner. No failure.
