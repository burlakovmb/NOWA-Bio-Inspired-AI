# QA — задача #117: `load_agent` сохраняет фенотип генома

English: [issue-117-load-agent-genome.en.md](issue-117-load-agent-genome.en.md)

Задача: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/117. PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/132 (черновик). Ветка: `team/issue-117-load-agent-genome`. Head: `4de2b82a79ef7ae2b4ba2c1685700ca325f86701`. База: `main` `a45e5ce147b6029f1cb8811de85e3ae85fadfe4f`.

Машина: Linux, CPython 3.12.3, pytest 9.2.0. `NOWA_STRICT_LEARNING=1`, как в `tests/conftest.py`. Код продукта не менялся. Полный набор тестов и `gh pr checks --watch` не запускались.

## Вердикт

**PASS**

`load_agent` сохраняет четыре веса нейромодуляторов, `ACC_K_NE`, `ACC_K_CORT`, `ACC_K_HT_INHIBITION`, `DECAY_HALF_LIFE` и четыре параметра влечений (`dr_curiosity_threshold`, `dr_social_threshold`, `dr_energy_recovery_rate`, `dr_cognitive_cost`) для случайного генома, загруженного в агента с тем же seed и в агента с другим seed. `AGENT_STATE_SCHEMA_VERSION` остаётся `1`. Классовая `NeuromodulatorField.INTERACTION_MATRIX` не мутирует. Старый файл без новых ключей не затирает instance-матрицу и конфиг уже существующего автономного контура. Sandbox `restore_agent` в агента seed + 1 применяет `checkpoint.genome` и сохраняет концентрации, энергию, влечения, аффект, гиппокамп, кору и двухуровневую пластичность, привязанную к `sleep_manager`. Employee `load_mind` сохраняет `spawn_default()`: `DA → NE = -0.2`, `NE → DA = 0.2`, `energy_recovery_rate = 0.05`.

## Покрытие

- сценарии: **13 пройдено / 0 провалено / 2 не запускалось**

| # | Сценарий | Результат |
| --- | --- | --- |
| 1 | Diff `a45e5ce...4de2b82` | Пройден. Шесть файлов, те же, что в PR. `AGENT_STATE_SCHEMA_VERSION` по-прежнему `1` в `src/state_codec.py` и в записанном документе. Присваивания классовой матрице нет. Золотой тест #96 в diff не входит |
| 2 | Тот же seed, `save_agent` → `load_agent`, геном `random(101)` | Пройден. Все 12 перечисленных генов совпадают. Дофамин `0.77`, энергия `0.41`, влечение curiosity `0.66`. Восстановленный `extract_genome` совпадает |
| 3 | Другой seed `202` | Пройден. Те же 12 генов совпадают. Instance-матрица не является объектом класса. Прямой `extract_genome()` по-прежнему возвращает `GenomeVector` агента-приёмника (см. рекомендации) |
| 4 | `NeuromodulatorField.update` после загрузки | Пройден. Пять шагов плюс `_apply_interaction_dynamics` на агенте с тем же seed, с другим seed, без генома и на восстановленном агенте песочницы. Уровни остаются в `[0, 1]`. Instance-матрица и классовая матрица не меняются |
| 5 | Старый файл: нет `interaction_matrix`, нет `ACC_K_*` / `DECAY_HALF_LIFE`, нет конфига автономного контура | Пройден. Живые матрица, пороги, `recovery_rate`, `cognitive_cost` и четыре значения `ACC` / half-life остаются. Уровни из файла возвращаются: дофамин `0.81`, энергия `0.41`, curiosity `0.66`. `sleep_manager.neuromodulators is agent.neuromodulators` |
| 6 | Битая `interaction_matrix` | Пройден. Исключений нет. Лишний ключ игнорируется. Нет строки, нет ячейки или ячейка `None`: эта ячейка берётся из классовой матрицы (`DA → NE` `0.2`). `None` или список: как старый файл, живая матрица остаётся. Пустой dict: значения класса на новой instance-матрице, объект класса не алиасится. Нечисловая ячейка: `0.0`. Битые `ACC_K_*`, `DECAY_HALF_LIFE`, `recovery_rate`, `cognitive_cost`: остаются живые значения |
| 7 | Агент с `genome is None` | Пройден. Сохранение и загрузка, фенотип и дофамин `0.58` совпадают |
| 8 | Повторный `save_agent` → `load_agent`, в том числе в тот же объект | Пройден. Фенотип не плывёт |
| 9 | Sandbox `save_checkpoint` → `restore_agent` в seed + 1 (`40` → `41`) | Пройден. 37 выраженных генов совпадают с `checkpoint.genome`. Дофамин `0.64`, серотонин `0.33`, энергия `0.41`, усталость `0.37`, влечение curiosity `0.66`, ось valence `-0.25`, ось arousal `0.35` (legacy arousal `0.7` после уже существующей проекции), ось stress `0.42`, `capture_kappa` `0.31`, визиты labile `3`, подпись гиппокампа `('qa-marker-117',)`, подпись коры `('qa-issue-117',)`. `sleep_manager.labile` и `sleep_manager.plasticity` — объекты агента. `extract_genome` совпадает, потому что записывается `checkpoint.genome` |
| 10 | `checkpoint.genome = None` | Пройден. `restore_agent` не падает. Загруженный дофамин `0.64` остаётся |
| 11 | Employee `spawn_employee_agent` → `save_mind` → `load_mind`, новый файл | Пройден. `DA → NE -0.2`, `NE → DA 0.2`, `recovery_rate 0.05` |
| 12 | Тот же путь сотрудника, новые ключи вырезаны из `mind.nowa` | Пройден. Те же три значения. Instance-матрица не является классовой |
| 13 | Целевой pytest | Пройден. `69 passed in 11.33s` |

Не запускалось намеренно:

- Полный набор тестов репозитория. Его гоняет CI на PR #132.
- `gh pr checks --watch`.

Целевой pytest (`python3 -m pytest -q --no-header -p no:warnings`):

- `tests/test_issue_117_load_agent_genome.py`
- `tests/test_neuromodulator_interaction_layer.py`
- `tests/test_agent_factory.py`
- `tests/test_agent_lifetime_save_load.py`
- `tests/test_issue_87_save_agent_components.py`
- `Demo/Virtual company/tests/test_issue_117_vc_checkpoint_genome.py`
- `Demo/Virtual company/tests/test_sandbox_checkpoint.py`
- `Demo/Virtual company/tests/test_employee_checkpoint_plasticity.py`

Независимый пробник (не коммитился): 58 проверок пройдено, 0 провалено, 4 заметки. Заметки — это пункты ниже, они не проваливают сценарий.

## Дефекты

Блокирующих дефектов нет.

Неблокирующие, только битый файл. Они не ломают определение готовности #117. У валидного генома таких значений не бывает (`nm_decay_half_life` — `45..180`).

- Объект `drive_thresholds`, в котором каждое значение не разбирается как число, превращается в пустой dict. Восстановление тогда берёт пороги конструктора `curiosity 0.45` и `social_drive 0.50`, а не живой геном. Битые `recovery_rate` или `cognitive_cost` в том же файле оставляют живое значение. Старый файл без этих ключей оставляет живые пороги.
- `DECAY_HALF_LIFE: 0` загружается как `0.0`. Следующий `decay_over_time(10)` бросает `ZeroDivisionError`.

## Рекомендации

- Ядровый `load_agent` не записывает `agent.genome`. `extract_genome` возвращает этот объект, если он `GenomeVector`, поэтому при загрузке в другой seed он по-прежнему описывает геном приёмника. Живой фенотип 12 генов совпадает с файлом; тест PR мерит его, откладывая `genome` и восстанавливая фенотип. Sandbox `restore_agent` присваивает `checkpoint.genome`, и там `extract_genome` совпадает без этого шага. В `src/storage.py` поля генома по-прежнему нет. Это совпадает с #117: объект генома уже хранит колония (#65), а файл ядра его не хранил.
- При ядровой загрузке в другой seed эти выраженные гены остаются от приёмника, потому что файл агента их не несёт: `wk_accumulation_factor`, `wk_recovery_factor`, `lr_similarity_threshold`, `im_goal_bias`, `im_confidence_decay`, `im_novelty_weight`, `im_value_blend`. Применение `checkpoint.genome` в песочнице их выставляет (сценарий 9, 37 выраженных генов). Это вне 12 генов, названных в #117.
- Присутствующая, но неполная `interaction_matrix` — не старый файл. Пропущенные ячейки заполняются из классовой матрицы, включая `DA → NE = 0.2`, которого не может быть ни у одного генома. Отсутствующий ключ оставляет живую instance-матрицу. Если позже появится спецификация, это стоит записать одним предложением.
- `drive_thresholds` из одних неразбираемых значений мог бы отступать к живому конфигу так же, как уже делает битый `recovery_rate`. `decay_over_time` мог бы отвергать неположительный half-life, а не делить на него.
- Стенд контингентности из задачи (`tools/bench_issue_86.py`) не повторялся. В задаче уже сказано, что счёт задачи не сдвинулся, когда четыре ячейки матрицы вернули на место.

## Готовность к релизу

- Да, с оговорками по битому файлу выше. Определение готовности #117 выполнено. PR #132 оставлен черновиком и не мержился.

## Follow-up review (`3b52a91`)

Head: `3b52a91b456af1c294f65e599aed985e0356c607`. Diff: `f8e1b0c..3b52a91`. Код продукта не менялся. Два краевых случая битого файла из первого обзора (`DECAY_HALF_LIFE: 0`, `drive_thresholds` из одних недопустимых значений) повторно не открывались.

### Вердикт

**PASS**

Ядровые `save_agent` / `load_agent` теперь сохраняют и восстанавливают семь оставшихся генов фенотипа: `wk_accumulation_factor` → `wakefulness.accumulation_rate`, `wk_recovery_factor` → `wakefulness.recovery_rate`, `lr_similarity_threshold` → `hippocampus.activation_similarity_threshold`, `im_goal_bias`, `im_confidence_decay`, `im_novelty_weight`, `im_value_blend` → `agent.imagination_value_blend`. `AGENT_STATE_SCHEMA_VERSION` остаётся `1`. Старый файл без новых ключей оставляет живые значения приёмника. Ядровый `load_agent` в другой геном и sandbox `restore_agent` в другой seed совпадают с непрерванным агентом по решениям и циклу сна.

### Diff

Четыре файла, `387` вставок, `1` удаление: `src/agent.py`, `src/storage.py`, `tests/test_issue_117_load_agent_genome.py`, `Demo/Virtual company/tests/test_issue_117_vc_checkpoint_genome.py`. Золотые фикстуры #96 в diff не входят. В `src/` сохраняются и восстанавливаются только живые скорости и пороги фенотипа, которые геном уже выставляет. Отсутствующий ключ оставляет живое значение приёмника. Similarity ограничивается `[0, 1]`; скорости бодрствования снизу ограничены `0`.

### Тесты

Целевой pytest: **261 passed / 0 failed** за `14.15s` (`python3 -m pytest -q --no-header -p no:warnings`).

- `tests/test_issue_117_load_agent_genome.py` (7)
- `Demo/Virtual company/tests/test_issue_117_vc_checkpoint_genome.py` (4)
- storage / save-load: `tests/test_issue_87_save_agent_components.py`, `tests/test_agent_lifetime_save_load.py`, `tests/test_sleep_replay_storage.py`, `tests/test_value_layer_storage.py`, `tests/test_stability_monitoring_storage.py`, `tests/test_semantic_emotions_storage.py`, `tests/test_affective_space_storage.py`, `tests/test_conflict_arbitration_storage.py`, `tests/test_emotional_expectations_storage.py`, `tests/test_emotional_memory_narratives_storage.py`, `tests/test_emotional_regulation_storage.py`, `tests/test_save_load_affect.py`
- genome / factory / neuromodulators: `tests/test_genome_vector.py`, `tests/test_agent_factory.py`, `tests/test_neuromodulator_interaction_layer.py`
- wakefulness / hippocampus / imagination: `tests/test_wakefulness.py`, `tests/test_hippocampus.py`, `tests/test_hippocampus_2_0.py`, `tests/test_issue17_hippocampus_differential.py`, `tests/test_issue17_hippocampus_exactness.py`, `tests/test_imagination_engine_spec_001.py`
- sandbox: `Demo/Virtual company/tests/test_sandbox_checkpoint.py`, `Demo/Virtual company/tests/test_sandbox_checkpoint_intent_memory.py`, `Demo/Virtual company/tests/test_employee_checkpoint_plasticity.py`, `Demo/Virtual company/tests/test_issue_96_golden.py`

Полный набор тестов репозитория и `gh pr checks --watch` не запускались.

### Независимая проверка

Seed пробника отличаются от тестов PR. **55 passed / 0 failed**.

- Ядровый `load_agent` в другой геном (`901` → `902`): все 7 новых генов совпадают с источником; **0 выраженных генов ядра не на месте**. `extract_genome` по-прежнему возвращает `GenomeVector` приёмника.
- Старый файл без `accumulation_rate`, `recovery_rate`, `hippocampus_activation_similarity_threshold` и `imagination`: живые значения 7 генов приёмника остаются.
- Ядровый `load_agent` в другой геном, 18 решений, сон каждые 6 шагов (3 сна): действия и награды совпадают с непрерванным агентом. Дельта dopamine `-9.4e-08`, дельта norepinephrine `7.2e-08`. Энергия и wakefulness совпадают.
- Sandbox `restore_agent` в другой seed (`931` → `932`), 15 решений, сон каждые 5 шагов (3 сна): действия и награды совпадают. Дельта dopamine `1.8e-15`, дельта norepinephrine `0`. 0 выраженных генов не на месте.
- Контраст на `f8e1b0c` с теми же ядровыми seed: 7 генов остались от приёмника, и 6 из 18 последующих решений разошлись.

### Заметки

- Ядровый `load_agent` по-прежнему не записывает `agent.genome`. Файл восстанавливает фенотип, а не объект генома.
- После ядровой загрузки уровни нейромодуляторов на этом независимом следе могут отличаться от непрерванного агента примерно на `1e-7`. Решения, награды, энергия и wakefulness совпадают. На `f8e1b0c` тот же след разошёлся на `0.08` dopamine и 6 решений.

## Готовность follow-up к релизу

- Да. Два неблокирующих пункта follow-up из обзора `f8e1b0c` на `3b52a91` выполнены. PR #132 не мержился.
