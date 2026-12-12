# QA задача #23 PR-C4 — имена генов в интерфейсе колонии

Ветка: `team/issue-23-pr-c4-gene-labels`. Родитель: `13a367a`. English: [QA_ISSUE23_PR_C4.en.md](QA_ISSUE23_PR_C4.en.md).

Объём — интерфейс демо колонии и его тесты. `src/` не менялся. Оценки портрета, значения генов и симуляция не перенастраивались. Порог консолидации, восприятие, совместимость при спаривании и вкладка Fitness не затрагивались.

Машина: Python 3.12.3. Тесты колонии идут через `Demo/Colony chinchillas/tests/conftest.py` (в пути демо-`src`, он затем добавляет ядро `src/`).

## Вердикт

**PASS** на рабочем дереве поверх `13a367a`.

Реестр ядра `GENE_KEYS` содержит 39 генов. В `lineage_gene` раньше было 29 имён, включая `lr_alpha`, которого в реестре нет. Аналитика роя по-прежнему отслеживает `lr_alpha` и читает `lr_alpha_online` через этот алиас. Теперь в таблице оба: 39 ключей реестра плюс `lr_alpha`.

## Добавленные подписи

| Ключ | English | Русский | Что делает ядро |
| --- | --- | --- | --- |
| `af_baseline_adapt_rate` | Affective baseline adaptation | Адаптация аффективной базы | Скорость в секунду, с которой аффективная база следует за прожитой осью и возвращается к уставке (`affective_space`) |
| `dr_exploration_baseline` | Exploration baseline | Базовое исследование | База драйва исследования |
| `dr_energy_recovery_rate` | Energy recovery | Восстановление энергии | Экспоненциальное восполнение дефицита энергии во время отдыха |
| `dr_cognitive_cost` | Cognitive energy cost | Когнитивная затрата энергии | Расход энергии на единицу когнитивной нагрузки |
| `dr_curiosity_threshold` | Curiosity threshold | Порог любопытства | Любопытство выбирается как драйв только после этого порога |
| `dr_social_threshold` | Social threshold | Порог социальности | Социальный драйв выбирается только после этого порога |
| `lr_alpha_online` | Learning rate | Темп обучения | Бодрствующий `alpha_online_default`. Та же пара, что у `lr_alpha`, как в спеке |
| `im_goal_bias` | Imagination goal bias | Целевой уклон воображения | Вес ценности конечного состояния в оценке воображаемой траектории |
| `im_confidence_decay` | Imagination confidence decay | Затухание уверенности воображения | Уверенность — среднее сходство, умноженное на этот коэффициент в степени глубины |
| `im_novelty_weight` | Imagination novelty weight | Вес новизны воображения | Вес оценки новизны в воображаемой оценке |
| `im_value_blend` | Memory–imagination blend | Смешение памяти и воображения | Смесь роллаута памяти и ценности воображения |

Эти 11 генов не добавлялись в портретный `GENE_REGISTRY`: он кормит оценки черт. Мутация такого гена называется локализованной подписью (`↑ shift: {name}` / `↑ сдвиг: {name}`), а не техническим ключом. Уже существующие абзацы последствий и фразы low/high лежат в `i18n_genome.py` и проходят через `tr()`, когда портрет пересобирается.

## Места показа

Запасной показ технического ключа убран:

- `agent_inspector.py` — заголовок мутации, тренд линии, раскрытый список «все гены» (`format_gene_row`)
- `swarm_analytics.py` — имена адаптирующихся генов в итоге прогноза
- `swarm_analytics_overlay.py` — заголовки треков, строки стабильных генов, списки адаптирующихся и без отбора
- `genome_portrait.py` — текст мутации, если в портретном реестре нет этого ключа

`gene_label` берёт активный язык, затем английский, затем «unknown gene» / «неизвестный ген». Ключ не возвращает. Смена языка пересобирает портрет инспектора и помечает аналитику роя грязной (`_apply_language_chrome`).

## Тесты

```
python3 -m pytest -q --no-header -p no:warnings \
  "Demo/Colony chinchillas/tests/test_gene_labels.py" \
  "Demo/Colony chinchillas/tests/test_i18n.py" \
  "Demo/Colony chinchillas/tests/test_genome_portrait_inspector_tab.py" \
  "Demo/Colony chinchillas/tests/test_swarm_analytics_overlay.py"
```

`39 passed in 0.71s` (pytest 9.2.0). Прогон после удаления из каталога неиспользуемых фраз с `{key}`.

## Ворота симуляции

Короткая колония, фиксированный сид, только симулированное время. Снято до правки на `13a367a` и ещё раз после.

- сид `23`, `random.seed(23)`, четыре животных `c4-23-0` … `c4-23-3`
- `GenomeVector.random(random.Random(23))`, `rng_seed = 23 * 100 + index`
- `dt = 0.25`, длительность `4.0` симулированных секунд, 16 тиков, `sim_time = 4.0`
- каждый тик: `(agent_id, position, current_action)` каждого живого животного

**PASS.** Все 16 тиков совпали, включая последний: `corner/socialize`, `wheel/explore`, `shelf_lower/rest`, `house/groom_self`.

## Дефекты

Нет.

## Вне объёма

Подключение этих генов к компонентам колонии (PR-C1, ждёт #118). `src/sleep.py`, `src/epigenome.py`, `src/state_codec.py` не редактировались.
