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
