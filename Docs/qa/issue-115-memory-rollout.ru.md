# QA — задача #115: откат по памяти идёт по сохранённому порядку эпизодов

English: [issue-115-memory-rollout.en.md](issue-115-memory-rollout.en.md)

Задача: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/115. PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/133 (черновик). Ветка: `team/issue-115-memory-rollout`. Head: `30c7e513044eaf233b4620a5cd6d3817bb1179b1`. База: `main` `a3f1db10efadea0470bfa8000d43593c13d41c23`.

Машина: Linux, CPython 3.12.3, pytest 9.2.0. `NOWA_STRICT_LEARNING=1`, как в `tests/conftest.py`. Код продукта не менялся. Полный набор тестов и `gh pr checks --watch` не запускались.

Согласованное исправление: вариант A. Эфемерный индекс `(trajectory_id, episode_step) -> Experience` строится по последним `planning_memory_scan` эпизодам. `_estimate_rollout_value` берёт явный `next_experience`, если он задан, иначе `(trajectory_id, episode_step + 1)`. Планирование не пишет `next_experience` и не меняет `Experience` и память гиппокампа (`Docs/spec_deliberative_planning_v2`, раздел 2).

## Вердикт

**PASS**

У записанных эпизодов `next_experience` остаётся `None`. Откат по памяти тогда идёт по сохранённому порядку `(trajectory_id, episode_step)`. Глубина `1` / `3` / `6` и дисконт `0.0` / `0.5` / `0.95` меняют `_estimate_rollout_value`. При выключенном воображении `_apply_deliberative_planning` меняется с глубиной и дисконтом. `terminal=True` закрывает траекторию. Пропуск `episode_step + 1` обрывает цепочку. Независимые эпизоды `vc-lesson:*` с `episode_step=0` не склеиваются. `save_agent` → `load_agent` сохраняет многошаговое значение, загруженный `next_experience` остаётся `None`. `AGENT_STATE_SCHEMA_VERSION` остаётся `1`. Золотые фикстуры #96 в diff нет, `test_issue_96_golden` прошёл.

## Покрытие

- сценарии: **12 пройдено / 0 провалено / 2 не запускалось**

| # | Сценарий | Результат |
| --- | --- | --- |
| 1 | Diff `a3f1db1..30c7e51` | Pass. Три файла, `+361/-10`: `src/agent.py`, `tests/test_deliberative_planning_spec_011.py`, `tests/test_issue_115_memory_rollout.py`. В `src/` только эфемерный индекс и проход `step + 1`. Записи в `next_experience` нет. Мутации гиппокампа нет. `AGENT_STATE_SCHEMA_VERSION` и золотые фикстуры #96 не тронуты |
| 2 | Целевой pytest | Pass. `236 passed in 19.86s` |
| 3 | Реальный цикл `Agent.step(decision_only=True)` + `commit_executed_transition`, отложенная награда | Pass. 18 записанных эпизодов, у всех `next_experience is None`, строковый `trajectory_id` и целый `episode_step`. Значения rest: глубина 1 = `0.0`; глубина 3 / gamma `0.0` = `0.0`; gamma `0.5` = `0.4`; gamma `0.95` = `0.76`. На этой двухшаговой цепочке глубина 6 совпадает с глубиной 3. Четырёхшаговая цепочка достигает `0.8` только на глубине 6 (`0.6859`) |
| 4 | `_apply_deliberative_planning`, воображение выключено | Pass. Глубина 1 предпочитает `eat` (`0.400` против `0.300`). Глубины 3 и 6 предпочитают `rest` (`0.414` против `0.300`). Gamma `0.0` предпочитает `eat`; gamma `0.95` предпочитает `rest`. После планирования сохраняются идентичности эпизодов, награды, поля траектории и пустой `next_experience`. Индекс на агенте не хранится |
| 5 | `terminal=True` закрывает траекторию | Pass. Два терминальных шага получают `traj-1` и `traj-2`, оба с `episode_step=0`. Откат с первого остаётся `0.0`. Нетерминальный шаг сохраняет тот же id и шаги `0`, затем `1`, значение `0.76` |
| 6 | Пропуск шага / eviction | Pass. Шаги `0` и `2` без `1`: значение `0.0`. Ручное удаление шага 1: значение `0.0`. Когда средний эпизод исчез из гиппокампа, а шаги `0` и `2` остались, значение `0.0`. Наивное заполнение ёмкости цепочку сохранило: eviction ранжирует по salience, это не FIFO |
| 7 | Независимые уроки VC `vc-lesson:1`, `vc-lesson:2`, `episode_step=0` | Pass. Откат с первого урока остаётся `0.0`. Контроль: тот же id урока с шагами `0`, затем `1` даёт `0.76` |
| 8 | `save_agent` → `load_agent` | Pass. 18 загруженных эпизодов, `next_experience is None`, поля траектории восстановлены. Значение rest на глубине 3 равно `0.76` до и после. Загруженное планирование по-прежнему предпочитает `eat` на глубине 1 и `rest` на глубине 3. В сохранённом документе `schema_version` равен `1` |
| 9 | Границы | Pass. `episode_step=True` / `False`, `episode_step=None`, пустой или `None` `trajectory_id`: цепочки нет. `planning_memory_scan=0` использует прежний пол 16 и не падает. Цикл по `next_experience` останавливается и считает каждый узел один раз (`0.29`). Дубликат `(trajectory_id, episode_step)` оставляет более поздний эпизод (`0.76`). Явный `next_experience` важнее траектории (`0.095` против `0.76`). Прямой `_estimate_rollout_value` без индекса совпадает с явным индексом (`0.76`) |
| 10 | Тест 1 проверяет цепочку | Pass. Со связью траектории одношаговый `eat` `0.2` выше одношагового `rest` `0.0`, многошаговый `rest` `0.76` выше `eat`, планировщик предпочитает `rest` (`0.567` против `0.433`). Без связи многошаговый `rest` остаётся `0.0`, планировщик предпочитает `eat` (`0.567` против `0.433`). Старая постановка без связи и с хвостом `rest` `0.8` по-прежнему даёт одношаговый максимум `0.8` |
| 11 | Ограничения спеки | Pass. Индекс живёт только на время вызова планирования. Используются только существующие объекты `Experience`. В `src/` нет присваивания `next_experience` |
| 12 | Биологическое чтение `src/` | Pass. Проход использует порядок, уже записанный на эпизоде (`trajectory_id`, `episode_step`). Планирование память не переписывает |

Не запускалось намеренно:

- Полный набор тестов репозитория. Его гоняет CI на PR #133.
- `gh pr checks --watch`.

Целевой pytest (`python3 -m pytest -q --no-header -p no:warnings`):

- `tests/test_deliberative_planning_spec_011.py`
- `tests/test_issue_115_memory_rollout.py`
- гиппокамп: `tests/test_hippocampus.py`, `tests/test_hippocampus_2_0.py`, `tests/test_issue17_hippocampus_differential.py`, `tests/test_issue17_hippocampus_exactness.py`
- сон: `tests/test_sleep_consolidation.py`, `tests/test_sleep_replay_storage.py`, `tests/test_sleep_replay_td_bg.py`, `tests/test_issue85_sleep_choice_and_freeze.py`, `tests/test_issue9_sleep_value_replay.py`, `tests/test_qa_pr35_sleep_learning.py`, `tests/test_qa_pr40_sleep_consolidation.py`, `tests/test_issue10_bg_sleep_learning.py`
- storage / save-load: `tests/test_agent_lifetime_save_load.py`, `tests/test_issue_87_save_agent_components.py`, `tests/test_save_load_affect.py`, `tests/test_value_layer_storage.py`, `tests/test_stability_monitoring_storage.py`, `tests/test_semantic_emotions_storage.py`, `tests/test_affective_space_storage.py`, `tests/test_conflict_arbitration_storage.py`, `tests/test_emotional_expectations_storage.py`, `tests/test_emotional_memory_narratives_storage.py`, `tests/test_emotional_regulation_storage.py`, `tests/test_chains_save_load.py`, `tests/test_check_save.py`
- VC: `Demo/Virtual company/tests/test_lesson_trajectories.py`, `Demo/Virtual company/tests/test_body_lessons.py`, `Demo/Virtual company/tests/test_issue_96_golden.py`

Независимая проверка (не коммитилась): 70 проверок пройдено, 0 провалено, 1 замечание. Дополнительный прогон затем убрал средний эпизод из гиппокампа и подтвердил обрыв цепочки. Замечание сценарий не валит.

## Дефекты

Блокирующих дефектов нет.

## Рекомендации

- `planning_memory_scan=0` по-прежнему сканирует 16 эпизодов. Этот пол уже был в `_apply_deliberative_planning`; новый помощник его повторяет. Имеет смысл описать это, если позже спека захочет, чтобы `0` значило «ничего не сканировать».
- Eviction ёмкости гиппокампа ранжирует по salience. Короткое заполнение маленькой памяти сохранило цепочку с отложенной наградой. Правило обрыва по-прежнему действует, когда нет `episode_step + 1`.
- При gamma `0.5` откат rest равен `0.4`, но в этой постановке с отложенной наградой планировщик всё ещё ставил `eat` выше `rest`. Q использует `gamma * rollout`, поэтому средний дисконт не обязан менять действие. Глубина 1 против 3 при gamma `0.95` действие меняет.
- Дубликат ключа в окне сканирования оставляет более поздний эпизод, как сказано в PR. Хосту, который кладёт два эпизода с одним `(trajectory_id, episode_step)`, стоит считать это коллизией.
- Эпизоды вне окна сканирования планирования ленивый индекс не связывает. Это совпадает с окном, которое планирование уже читает.

## Готовность к выпуску

- Да. Вариант A выполняется на `30c7e51`. PR #133 оставлен черновиком и не мержился.
