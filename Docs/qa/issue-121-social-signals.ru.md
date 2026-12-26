# QA — issue #121, раунд 2: живое успокоение контактным писком и загрузка запаховых меток

English: [issue-121-social-signals.en.md](issue-121-social-signals.en.md). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/121. Спека: [issue-121-social-signals.ru.md](../specs/issue-121-social-signals.ru.md). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/156. Ветка: `team/issue-121-social-signals`. HEAD на момент прогона: `a0b0c7c` (`a0b0c7c65535df9b951d791ca3d015f2bd4d0b6c`). База раунда 1: `4e9195e`. База PR: `cec409d` (`origin/main`).

Код продукта и тесты разработчика в этом проходе не менялись. Новый PR не создавался, мержа не было. CI не ждали. Полный pytest локально не запускался.

Машина: Python 3.12.3, pytest 9.2.0. Пробы колонии с `PYTHONPATH="Demo/Colony chinchillas/src:src"`. Независимые пробы лежали в `/tmp` и не коммитились.

## Вердикт

**PASS.**

Коммит `a0b0c7c` закрывает три замечания раунда 1. На живом пути `listener._perceive()` (со `ZoneSnapshot` и без него) и на `SimulationRunner.tick(0.1)` контактный писк по-прежнему успокаивает, когда отправитель уже есть в `perceived_others` (`d_stress < 0`, `d_valence > 0` против контроля без писка). Тот же `event_id` не даёт второго импульса. Приглушение сном `0.35`, знакомство и социальный буфер работают на этом живом пути. Прямой взгляд сохраняет более свежую запись знания. Запаховая метка даёт нулевой импульс аффекта; запах + писк равны одному импульсу писка. Загрузка отбрасывает `strength: -0.5` и `strength: 0.0`. Ядро `src/` относительно `origin/main` не менялось.

## Покрытие

- сценарии: 18 пройдено / 0 провалено / 3 не запускалось. CI смотрели один раз, прогон ещё шёл.

| # | Проверка | Результат |
| --- | --- | --- |
| 1 | Diff `4e9195e..HEAD` и `origin/main...HEAD` | Pass. Файлы раунда 2: `colony_agent.py`, `colony_storage.py`, `test_issue_121_social_signals.py`, обе спеки. Ветка против `origin/main`: 9 файлов, все в `Demo/Colony chinchillas/` и `Docs/specs/`. `git diff --stat origin/main...HEAD -- src/` пустой |
| 2 | Живой `_perceive()` без снимка, отправитель виден | Pass. Контроль без писка: `caller` в `perceived_others`, `d_stress = 0`, `d_valence = 0`. Писк: `d_stress = -0.0105`, `d_valence = +0.007` |
| 3 | Живой `_perceive()` со `ZoneSnapshot`, отправитель виден | Pass. Те же дельты, что на запасном пути |
| 4 | `SimulationRunner.tick(0.1)` против контроля без писка | Pass. После одного тика слушатель писка видит `caller`. Стресс `0.08636` против `0.09650` без писка; valence `0.00690` против `0.0` |
| 5 | Тот же `event_id` на втором живом `_perceive()` | Pass. Второй `d_stress = 0`, `d_valence = 0` на обоих путях |
| 6 | Тот же `event_id` после тика runner | Pass. `_contact_heard['caller'] == 1`, bout ещё открыт; повторный `_perceive_contact_calls()` не изменил стресс и valence |
| 7 | Приглушение во сне на живом `_perceive()` | Pass. При заглушённых соседях отношение сон/бодрствование равно `0.35` по стрессу и valence, как `CONTACT_CALL_SLEEP_HEARING_GAIN`. Отправитель виден обоим |
| 8 | Знакомство и социальный буфер на живом `_perceive()` | Pass. Изолированный отправитель: знакомый `d_stress = -0.020475` сильнее чужака `-0.0105`; буфер связи `-0.012285` слабее знакомого и всё ещё успокаивает. Снимок и запасной путь |
| 9 | Более свежий прямой взгляд не затирается | Pass. После того как взгляд записал `floor` / `4.0`, подставленная более свежая запись `house` / `9.0` сохранилась после `_perceive_contact_calls()`, пока `caller` оставался в `perceived_others` |
| 10 | Аффект запаховой метки | Pass. Живой `_perceive()`: только запах `d_stress = 0`, `d_valence = 0`; запах + писк равны одному писку (`-0.0105`, `+0.007`) |
| 11 | Тесты разработчика идут по живому пути | Pass. `_live_perceive()` вызывает `listener._perceive()`. `test_runner_tick_applies_contact_impulse_against_silent_control` вызывает `SimulationRunner.tick`. В файле больше нет `perceived_others = []` |
| 12 | Загрузка отбрасывает неположительную силу метки | Pass. `_deserialize_scent_marks` и `load_colony` отбрасывают `strength: -0.5` и `strength: 0.0`, оставляют `0.8`. Тест разработчика `test_load_drops_scent_marks_with_non_positive_strength` прошёл |
| 13 | Целевые тесты колонии | Pass. 68 passed за 12.34 s: `test_issue_121_social_signals.py` (14), `test_issue23_perception_horizon.py`, `test_issue_28_zone_matrix.py`, `test_issue_54_alarm.py`, `test_issue_79_contagion.py`, `test_social.py`, `test_knowledge.py`, `test_storage.py`, `test_issue_14_colony_determinism.py` |
| 14 | Контракт импортов | Pass. `python3 tools/depmap.py check`: `import contract: ok` |
| 15 | Спеки против кода | Pass. Спеки EN/RU описывают один импульс писка даже когда отправитель в поле зрения, обновление знания по писку только если взгляд его ещё не обновил, и отброс `strength <= 0` при загрузке. В обоих файлах нет формулировки «open source» |
| 16 | Critical раунда 1: живой писк пропускался, потому что отправителя видели | Pass. Пропуск `if sender_id in seen_ids: continue` снят. Сам взгляд по-прежнему не даёт успокаивающего импульса |
| 17 | Соседний горизонт восприятия, тревога, заражение, social, knowledge, storage, детерминизм колонии | Pass. Входят в 68 целевых тестов |
| 18 | Независимые пробы живого пути | Pass. Изолированные пробы сна / знакомства / буфера / `event_id` runner держатся |
| 19 | CI на PR #156, один взгляд, без watch | Зафиксировано. Check `pytest` на `a0b0c7c` был `in_progress` ([прогон 51910978627](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51910978627)) |
| 20 | Полный локальный pytest | Не запускался. Оставлен CI, как велено |
| 21 | Сравнение колонии 720 с | В этом QA-проходе не повторялось. В теле PR записаны сиды 1–2 |

Целевые тесты, код выхода 0:

```
SDL_VIDEODRIVER=dummy python3 -m pytest -q --no-header "Demo/Colony chinchillas/tests/test_issue_121_social_signals.py" "Demo/Colony chinchillas/tests/test_issue23_perception_horizon.py" "Demo/Colony chinchillas/tests/test_issue_28_zone_matrix.py" "Demo/Colony chinchillas/tests/test_issue_54_alarm.py" "Demo/Colony chinchillas/tests/test_issue_79_contagion.py" "Demo/Colony chinchillas/tests/test_social.py" "Demo/Colony chinchillas/tests/test_knowledge.py" "Demo/Colony chinchillas/tests/test_storage.py" "Demo/Colony chinchillas/tests/test_issue_14_colony_determinism.py"
```

`68 passed in 12.34s`

```
python3 tools/depmap.py check
```

`import contract: ok`

## Дефекты

В изменении продукта по чеклисту раунда 2 нет.

### [MINOR] Тесты сна и знакомства не глушат bout соседей
- **Шаги**: 1) Собрать колонию из `test_sleep_gates_contact_call_and_scent` или `test_contact_call_scales_with_familiarity_and_social_buffer`. 2) Вызвать живой `_perceive()` без `_contact_refractory_until` у остальных бодрствующих животных. 3) Прочитать `listener._contact_heard`.
- **Ожидалось**: Измеряемый импульс даёт только названный отправитель, чтобы отношение сна можно было сравнить с `CONTACT_CALL_SLEEP_HEARING_GAIN`.
- **Факт**: `_audible_contact_calls` спрашивает `other._is_emitting_contact_call()`, а тот вызывает `_ensure_contact_call()` и может открыть bout соседа. В незаглушённой колонии сна спящий услышал `caller` и `awake` (`d_stress = -0.00735` вместо `-0.003675`). Закоммиченные неравенства всё равно держатся. Изолированная QA с заглушёнными соседями измерила отношение `0.35`.
- **Где**: `Demo/Colony chinchillas/tests/test_issue_121_social_signals.py`; запрос испускания в `Demo/Colony chinchillas/src/colony_agent.py` (`_is_emitting_contact_call`, тот же приём, что у `_is_emitting_alarm`)
- **Severity**: minor

### [MINOR] Тест двойного счёта не подставляет запись знания, отличную от записи писка
- **Шаги**: 1) Прочитать `test_contact_call_does_not_double_count_sight_or_event_id`. 2) Увидеть, что после `_perceive()` ожидается `last_seen_position == "floor"`, которое записали бы и взгляд, и писк.
- **Ожидалось**: Случай, где более свежая запись взгляда была бы заметно затёрта, если бы писк всё ещё писал знание.
- **Факт**: Закоммиченный тест проверяет, что взгляд обновил `floor` / `4.0` и что второй тик не добавляет импульс. Независимая QA после взгляда подставила `house` / `9.0` и подтвердила, что писк эту запись оставил. Код продукта пропускает запись знания, когда `sender_id in seen_ids`.
- **Где**: `Demo/Colony chinchillas/tests/test_issue_121_social_signals.py`
- **Severity**: minor

## Рекомендации

- Глушить контактные bout соседей в тестах сна и знакомства либо проверять ключи `_contact_heard`, чтобы измеряемый импульс шёл только от названного отправителя.
- В тесте двойного счёта подставить запись знания, отличную от записи писка, и проверить, что она сохраняется, когда отправитель есть в `perceived_others`.
- Полный набор оставить CI. Незавершённый check `pytest` не считать проходом.

## Готовность к релизу

С оговорками. Три замечания раунда 1 закрыты на целевых тестах и независимых пробах живого пути. CI на `a0b0c7c` к одному взгляду не завершился, полный набор локально не гонялся. Мерж в этот проход не входит.
