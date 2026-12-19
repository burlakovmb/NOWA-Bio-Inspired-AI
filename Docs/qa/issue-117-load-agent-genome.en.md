# QA — issue #117: `load_agent` keeps the genome phenotype

Russian: [issue-117-load-agent-genome.ru.md](issue-117-load-agent-genome.ru.md)

Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/117. PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/132 (draft). Branch: `team/issue-117-load-agent-genome`. Head: `4de2b82a79ef7ae2b4ba2c1685700ca325f86701`. Base: `main` `a45e5ce147b6029f1cb8811de85e3ae85fadfe4f`.

Machine: Linux, CPython 3.12.3, pytest 9.2.0. `NOWA_STRICT_LEARNING=1` as in `tests/conftest.py`. Product code was not changed. The full suite and `gh pr checks --watch` were not run.

## Verdict

**PASS**

`load_agent` keeps the four neuromodulator weights, `ACC_K_NE`, `ACC_K_CORT`, `ACC_K_HT_INHIBITION`, `DECAY_HALF_LIFE`, and the four drive parameters (`dr_curiosity_threshold`, `dr_social_threshold`, `dr_energy_recovery_rate`, `dr_cognitive_cost`) for a random genome loaded into the same seed and into another seed. `AGENT_STATE_SCHEMA_VERSION` stays `1`. The class `NeuromodulatorField.INTERACTION_MATRIX` is not mutated. An old file without the new keys does not replace a live instance matrix or a live autonomous configuration. Sandbox `restore_agent` into seed + 1 applies `checkpoint.genome` and keeps concentrations, energy, drives, affect, hippocampus, cortex, and two-tier plasticity bound to `sleep_manager`. Employee `load_mind` keeps `spawn_default()`: `DA → NE = -0.2`, `NE → DA = 0.2`, `energy_recovery_rate = 0.05`.

## Coverage

- scenarios: **13 passed / 0 failed / 2 not run**

| # | Scenario | Result |
| --- | --- | --- |
| 1 | Diff `a45e5ce...4de2b82` | Pass. Six files, the ones named in the PR. `AGENT_STATE_SCHEMA_VERSION` is still `1` in `src/state_codec.py` and in a saved document. No assignment to the class matrix. Issue #96 golden test is not in the diff |
| 2 | Same seed, `save_agent` → `load_agent`, genome `random(101)` | Pass. All 12 listed genes match. Dopamine `0.77`, energy `0.41`, curiosity drive `0.66`. Reconstructed `extract_genome` matches |
| 3 | Other seed `202` | Pass. The same 12 genes match. The instance matrix is not the class object. Direct `extract_genome()` still returns the destination `GenomeVector` (see recommendations) |
| 4 | `NeuromodulatorField.update` after load | Pass. Five steps plus `_apply_interaction_dynamics` on the same-seed agent, the other-seed agent, the agent with no genome, and the restored sandbox agent. Levels stay in `[0, 1]`. The instance matrix and the class matrix are unchanged |
| 5 | Legacy file: no `interaction_matrix`, no `ACC_K_*` / `DECAY_HALF_LIFE`, no autonomous config | Pass. Live matrix, thresholds, `recovery_rate`, `cognitive_cost`, and the four `ACC` / half-life values stay. File levels come back: dopamine `0.81`, energy `0.41`, curiosity `0.66`. `sleep_manager.neuromodulators is agent.neuromodulators` |
| 6 | Broken `interaction_matrix` | Pass. No exception. Extra key ignored. Missing row, missing cell, or `None` cell: that cell falls back to the class value (`DA → NE` `0.2`). `None` or a list: treated as a legacy file, live matrix kept. Empty dict: class values on a new instance matrix, class object not aliased. Non-numeric cell: `0.0`. Bad `ACC_K_*`, `DECAY_HALF_LIFE`, `recovery_rate`, `cognitive_cost`: live values kept |
| 7 | Agent with `genome is None` | Pass. Save and load, phenotype and dopamine `0.58` match |
| 8 | Second `save_agent` → `load_agent`, including load into the same object | Pass. Phenotype does not drift |
| 9 | Sandbox `save_checkpoint` → `restore_agent` into seed + 1 (`40` → `41`) | Pass. 37 expressed genes match `checkpoint.genome`. Dopamine `0.64`, serotonin `0.33`, energy `0.41`, fatigue `0.37`, curiosity drive `0.66`, valence axis `-0.25`, arousal axis `0.35` (legacy arousal `0.7` after the existing projection), stress axis `0.42`, `capture_kappa` `0.31`, labile visits `3`, hippocampus signature `('qa-marker-117',)`, cortex signature `('qa-issue-117',)`. `sleep_manager.labile` and `sleep_manager.plasticity` are the agent objects. `extract_genome` matches because `checkpoint.genome` is assigned |
| 10 | `checkpoint.genome = None` | Pass. `restore_agent` does not raise. Loaded dopamine `0.64` stays |
| 11 | Employee `spawn_employee_agent` → `save_mind` → `load_mind`, new file | Pass. `DA → NE -0.2`, `NE → DA 0.2`, `recovery_rate 0.05` |
| 12 | Same employee path, new keys stripped from `mind.nowa` | Pass. Same three values. Instance matrix is not the class matrix |
| 13 | Targeted pytest | Pass. `69 passed in 11.33s` |

Not run, on purpose:

- The full repository suite. CI on PR #132 runs it.
- `gh pr checks --watch`.

Targeted pytest (`python3 -m pytest -q --no-header -p no:warnings`):

- `tests/test_issue_117_load_agent_genome.py`
- `tests/test_neuromodulator_interaction_layer.py`
- `tests/test_agent_factory.py`
- `tests/test_agent_lifetime_save_load.py`
- `tests/test_issue_87_save_agent_components.py`
- `Demo/Virtual company/tests/test_issue_117_vc_checkpoint_genome.py`
- `Demo/Virtual company/tests/test_sandbox_checkpoint.py`
- `Demo/Virtual company/tests/test_employee_checkpoint_plasticity.py`

Independent probe (not committed): 58 checks passed, 0 failed, 4 notes. The notes are the rows below and do not fail a scenario.

## Defects

No blocking defects.

Non-blocking, corrupt files only. They do not fail the issue's definition of done. Valid genomes cannot produce these values (`nm_decay_half_life` is `45..180`).

- An `drive_thresholds` object whose every value is unparseable is stored as an empty dict. Restore then uses the constructor thresholds `curiosity 0.45` and `social_drive 0.50` instead of the live genome. A bad `recovery_rate` or `cognitive_cost` on the same file keeps the live value. A legacy file that omits the keys keeps the live thresholds.
- `DECAY_HALF_LIFE: 0` loads as `0.0`. The next `decay_over_time(10)` raises `ZeroDivisionError`.

## Recommendations

- Core `load_agent` does not write `agent.genome`. `extract_genome` returns that stored object when it is a `GenomeVector`, so on a cross-seed load it still describes the destination genome. The live phenotype of the 12 genes matches the file; the PR test measures it by setting `genome` aside and reconstructing. Sandbox `restore_agent` assigns `checkpoint.genome`, and there `extract_genome` matches without that step. `src/storage.py` still has no genome field. This matches issue #117: the colony already keeps the genome object (#65), and the core file never did.
- On a core cross-seed load, these expressed genes stay at the destination, because the agent file does not carry them: `wk_accumulation_factor`, `wk_recovery_factor`, `lr_similarity_threshold`, `im_goal_bias`, `im_confidence_decay`, `im_novelty_weight`, `im_value_blend`. Sandbox apply of `checkpoint.genome` does set them (scenario 9, 37 expressed genes). Out of scope for the 12 genes named in #117.
- A present but incomplete `interaction_matrix` is not a legacy file. Missing cells are filled from the class matrix, including `DA → NE = 0.2`, which no genome can have. A missing key keeps the live instance matrix. Worth a sentence in the spec if one is added later.
- `drive_thresholds` with only unparseable values could fall back to the live config the way a bad `recovery_rate` already does. `decay_over_time` could reject a non-positive half-life instead of dividing by it.
- The contingency bench in the issue (`tools/bench_issue_86.py`) was not repeated. The issue already reported that the task score did not move once the four matrix cells were put back.

## Release readiness

- Yes, with the corrupt-file caveats above. The definition of done for #117 holds. PR #132 was left as a draft and was not merged.

## Follow-up review (`3b52a91`)

Head: `3b52a91b456af1c294f65e599aed985e0356c607`. Diff: `f8e1b0c..3b52a91`. Product code was not changed. The two corrupt-file edge cases from the first review (`DECAY_HALF_LIFE: 0`, all-invalid `drive_thresholds`) were not reopened.

### Verdict

**PASS**

Core `save_agent` / `load_agent` now persist and restore the seven remaining phenotype genes: `wk_accumulation_factor` → `wakefulness.accumulation_rate`, `wk_recovery_factor` → `wakefulness.recovery_rate`, `lr_similarity_threshold` → `hippocampus.activation_similarity_threshold`, `im_goal_bias`, `im_confidence_decay`, `im_novelty_weight`, `im_value_blend` → `agent.imagination_value_blend`. `AGENT_STATE_SCHEMA_VERSION` stays `1`. A legacy file without the new keys keeps the destination live values. Cross-genome core `load_agent` and cross-seed sandbox `restore_agent` match the uninterrupted agent across decisions and a sleep cycle.

### Diff

Four files, `387` insertions, `1` deletion: `src/agent.py`, `src/storage.py`, `tests/test_issue_117_load_agent_genome.py`, `Demo/Virtual company/tests/test_issue_117_vc_checkpoint_genome.py`. Golden #96 fixtures are not in the diff. `src/` only stores and restores the live phenotype rates and thresholds that the genome already applies. Missing keys keep the live destination values. Similarity is clamped to `[0, 1]`; wakefulness rates are floored at `0`.

### Tests

Targeted pytest: **261 passed / 0 failed** in `14.15s` (`python3 -m pytest -q --no-header -p no:warnings`).

- `tests/test_issue_117_load_agent_genome.py` (7)
- `Demo/Virtual company/tests/test_issue_117_vc_checkpoint_genome.py` (4)
- storage / save-load: `tests/test_issue_87_save_agent_components.py`, `tests/test_agent_lifetime_save_load.py`, `tests/test_sleep_replay_storage.py`, `tests/test_value_layer_storage.py`, `tests/test_stability_monitoring_storage.py`, `tests/test_semantic_emotions_storage.py`, `tests/test_affective_space_storage.py`, `tests/test_conflict_arbitration_storage.py`, `tests/test_emotional_expectations_storage.py`, `tests/test_emotional_memory_narratives_storage.py`, `tests/test_emotional_regulation_storage.py`, `tests/test_save_load_affect.py`
- genome / factory / neuromodulators: `tests/test_genome_vector.py`, `tests/test_agent_factory.py`, `tests/test_neuromodulator_interaction_layer.py`
- wakefulness / hippocampus / imagination: `tests/test_wakefulness.py`, `tests/test_hippocampus.py`, `tests/test_hippocampus_2_0.py`, `tests/test_issue17_hippocampus_differential.py`, `tests/test_issue17_hippocampus_exactness.py`, `tests/test_imagination_engine_spec_001.py`
- sandbox: `Demo/Virtual company/tests/test_sandbox_checkpoint.py`, `Demo/Virtual company/tests/test_sandbox_checkpoint_intent_memory.py`, `Demo/Virtual company/tests/test_employee_checkpoint_plasticity.py`, `Demo/Virtual company/tests/test_issue_96_golden.py`

The full repository suite and `gh pr checks --watch` were not run.

### Independent check

Probe seeds differ from the PR tests. **55 passed / 0 failed**.

- Cross-genome core `load_agent` (`901` → `902`): all 7 new genes match the source; **0 expressed core genes off**. `extract_genome` still returns the destination `GenomeVector`.
- Legacy file with `accumulation_rate`, `recovery_rate`, `hippocampus_activation_similarity_threshold`, and `imagination` removed: destination live values of the 7 genes stay.
- Core `load_agent` into another genome, 18 decisions, sleep every 6 steps (3 sleeps): actions and rewards match the uninterrupted agent. Dopamine delta `-9.4e-08`, norepinephrine delta `7.2e-08`. Energy and wakefulness match.
- Sandbox `restore_agent` into another seed (`931` → `932`), 15 decisions, sleep every 5 steps (3 sleeps): actions and rewards match. Dopamine delta `1.8e-15`, norepinephrine delta `0`. 0 expressed genes off.
- Contrast on `f8e1b0c` with the same core seeds: the 7 genes stayed at the destination and 6 of 18 later decisions differed.

### Notes

- Core `load_agent` still does not write `agent.genome`. The file restores phenotype, not the genome object.
- After a core load, neuromodulator levels can differ from the uninterrupted agent by about `1e-7` on this independent trace. Decisions, rewards, energy, and wakefulness still match. On `f8e1b0c` the same trace diverged by `0.08` dopamine and 6 decisions.

## Follow-up release readiness

- Yes. The two non-blocking follow-up items from the review of `f8e1b0c` hold on `3b52a91`. PR #132 was not merged.
