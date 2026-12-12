# QA issue #23 PR-C4 — gene names in the colony interface

Branch: `team/issue-23-pr-c4-gene-labels`. Parent: `13a367a`. Russian: [QA_ISSUE23_PR_C4.ru.md](QA_ISSUE23_PR_C4.ru.md).

Scope is the colony demo interface and its tests. `src/` was not edited. Portrait scores, gene values, and the simulation were not retuned. Consolidation threshold, perception, mating compatibility, and the Fitness tab were not touched.

Machine: Python 3.12.3. Colony tests use `Demo/Colony chinchillas/tests/conftest.py` (`PYTHONPATH` is the demo `src`, which then inserts the core `src/`).

## Verdict

**PASS** on the working tree above `13a367a`.

The core registry `GENE_KEYS` has 39 genes. `lineage_gene` previously had 29 names, including `lr_alpha`, which is not a registry key. Swarm analytics still tracks `lr_alpha` and reads `lr_alpha_online` through that alias. The table now has both: 39 registry keys plus `lr_alpha`.

## Labels added

| Key | English | Russian | What the core does |
| --- | --- | --- | --- |
| `af_baseline_adapt_rate` | Affective baseline adaptation | Адаптация аффективной базы | Per-second rate at which the affective baseline follows the lived axis and relaxes toward the setpoint (`affective_space`) |
| `dr_exploration_baseline` | Exploration baseline | Базовое исследование | Baseline of the exploration drive |
| `dr_energy_recovery_rate` | Energy recovery | Восстановление энергии | Exponential recovery of the energy deficit during rest |
| `dr_cognitive_cost` | Cognitive energy cost | Когнитивная затрата энергии | Energy spent per unit of cognitive load |
| `dr_curiosity_threshold` | Curiosity threshold | Порог любопытства | Curiosity must pass this score before that drive is selected |
| `dr_social_threshold` | Social threshold | Порог социальности | The social drive must pass this score before it is selected |
| `lr_alpha_online` | Learning rate | Темп обучения | Waking `alpha_online_default`. Same pair as `lr_alpha`, per the spec |
| `im_goal_bias` | Imagination goal bias | Целевой уклон воображения | Weight of the terminal-state value in an imagined estimate |
| `im_confidence_decay` | Imagination confidence decay | Затухание уверенности воображения | Confidence is mean similarity times this factor to the power of depth |
| `im_novelty_weight` | Imagination novelty weight | Вес новизны воображения | Weight of the novelty score in an imagined estimate |
| `im_value_blend` | Memory–imagination blend | Смешение памяти и воображения | Mix of the memory rollout and the imagined value |

The 11 genes were not added to the portrait `GENE_REGISTRY`. That registry feeds trait scores. A mutation of one of these genes is named with the localized label (`↑ shift: {name}` / `↑ сдвиг: {name}`) instead of the technical key. Existing mutation paragraphs and low/high phrases were already in `i18n_genome.py` and follow `tr()` when the portrait is rebuilt.

## Display sites

Technical-key fallbacks removed:

- `agent_inspector.py` — mutation header, lineage trend, expanded "all genes" list (`format_gene_row`)
- `swarm_analytics.py` — adapting-gene names inside the forecast summary
- `swarm_analytics_overlay.py` — gene-track headlines, stable-gene rows, adapting and stagnant forecast lists
- `genome_portrait.py` — mutation text when the portrait registry has no entry for the key

`gene_label` returns the active language, then English, then "unknown gene" / "неизвестный ген". It does not return the key. A language switch rebuilds the inspector portrait and marks swarm analytics dirty (`_apply_language_chrome`).

## Tests

```
python3 -m pytest -q --no-header -p no:warnings \
  "Demo/Colony chinchillas/tests/test_gene_labels.py" \
  "Demo/Colony chinchillas/tests/test_i18n.py" \
  "Demo/Colony chinchillas/tests/test_genome_portrait_inspector_tab.py" \
  "Demo/Colony chinchillas/tests/test_swarm_analytics_overlay.py"
```

`39 passed in 0.71s` (pytest 9.2.0). This run is after the unused `{key}` phrases were removed from the catalog.

## Simulation gate

Short colony, fixed seed, simulated time only. Recorded before the edit on `13a367a`, then again after.

- seed `23`, `random.seed(23)`, four animals `c4-23-0` … `c4-23-3`
- `GenomeVector.random(random.Random(23))`, `rng_seed = 23 * 100 + index`
- `dt = 0.25`, duration `4.0` simulated seconds, 16 ticks, `sim_time = 4.0`
- each tick: `(agent_id, position, current_action)` for every living animal

**PASS.** All 16 ticks match, including the last: `corner/socialize`, `wheel/explore`, `shelf_lower/rest`, `house/groom_self`.

## Defects

None.

## Out of scope

Wiring these genes into colony components (PR-C1, waiting on #118). `src/sleep.py`, `src/epigenome.py`, `src/state_codec.py` were not edited.
