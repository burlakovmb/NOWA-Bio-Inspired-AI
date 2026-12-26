# QA — issue #29, раунд 2: липкий kin после sniff_greet

English: [issue-29-estrus-kinship.en.md](issue-29-estrus-kinship.en.md). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/29. Спека: [issue-29-estrus-kinship.ru.md](../specs/issue-29-estrus-kinship.ru.md). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/157. Ветка: `team/issue-29-estrus-kinship`. HEAD на момент прогона: `81aded1` (`81aded124231f56c7fa625ca47d0d8afbd81d3ca`). База раунда 1: `c2d70d3`. База PR: `b7411f3` (`origin/main`). Лицензия: PolyForm Strict 1.0.0.

Код продукта и тесты разработчика в этом проходе не менялись. Новый PR не создавался, мержа не было. CI не ждали. Полный pytest локально не запускался.

Машина: Python 3.12.3, pytest 9.2.0. Пробы колонии с `PYTHONPATH="Demo/Colony chinchillas/src:src"` и `SDL_VIDEODRIVER=dummy`. Независимые пробы лежали в `/tmp` и не коммитились.

## Вердикт

**PASS.**

Коммит `81aded1` закрывает замечание раунда 1 по живому пути. После рождения явный `sniff_greet` через `send_social_offer` и `receive_social_offer` сохраняет двусторонний `relationship_type == "kin"` у сиблингов, полусиблингов, бабушек/дедушек и пары родитель–потомок. При эструсе и `affinity = 0.8` `mount_display` по-прежнему отклоняется с `reason == "kin"`. `_mark_kin_pair` поднимает `familiarity` минимум до `0.45` и `affinity` минимум до `0.20` и не снижает более высокие существующие значения. Прогон `SimulationRunner.tick(1.0)` на 90 и 100 тиков с сиблингами в одной зоне сохраняет `kin` у обоих и по-прежнему блокирует `mount_display`. Когда после рождения связи сиблингов снижали так, что живой выбор снова брал `sniff_greet`, `kin` сохранялся и спаривание оставалось закрытым. Ядро `src/` и `REFILL_DAY_S` относительно `origin/main` не менялись.

## Покрытие

- сценарии: 18 пройдено / 0 провалено / 3 не запускалось. CI смотрели один раз, прогон ещё шёл.

| # | Проверка | Результат |
| --- | --- | --- |
| 1 | Diff `c2d70d3..HEAD` и `origin/main...HEAD` | Pass. Файлы раунда 2: `colony_agent.py`, `test_issue_29_estrus_kinship.py`, обе спеки. Ветка против `origin/main`: 5 файлов, все под `Demo/Colony chinchillas/` и `Docs/specs/`. `git diff --stat origin/main...HEAD -- src/` пуст. `REFILL_DAY_S` остаётся `600.0` в `config_colony.py` |
| 2 | Рождение сиблингов, явный `sniff_greet` в обе стороны, затем `mount_display` | Pass. `send_social_offer` и `receive_social_offer` приняты. `kin` сохранился с обеих сторон. Эструс + `affinity = 0.8`: `accepted is False`, `reason == "kin"`, `is_pregnant is False` |
| 3 | `sniff_greet` с бабушкой/дедушкой и gate спаривания | Pass. Пары ребёнок–дедушка и ребёнок–бабушка сохранили двусторонний `kin` после sniff в обе стороны и `receive_social_offer`. Mount с дедушкой остался `reason == "kin"` |
| 4 | `sniff_greet` родитель–потомок и gate спаривания | Pass. Пары ребёнок–мать и ребёнок–отец сохранили `kin` после sniff в обе стороны. Mount противоположного пола отклонён с `reason == "kin"`. Значения при рождении остались высокими: ребёнок→мать `familiarity = 0.9`, `affinity = 0.9` |
| 5 | Полусиблинги с общей матерью | Pass. Явный sniff сохранил `kin`; mount блокирован с `reason == "kin"` |
| 6 | Пороги `_mark_kin_pair` | Pass. Пустое знание стало `0.45` / `0.20`. Точные пороги сохранились. Значения `0.10` / `0.05` и `0.44` / `0.19` поднялись до порогов. Существующие `0.91` / `0.77` и `0.88` / `0.66` не снизились. Записи сиблингов при рождении: `familiarity >= 0.45`, `affinity >= 0.20` |
| 7 | Живой `SimulationRunner.tick(1.0)`, 90 и 100 тиков, сиблинги на `floor` | Pass. Сиды 29, 39 и 111 сохранили двусторонний `kin` сиблингов и `kin` родитель–потомок. После прогона `mount_display` по-прежнему `reason == "kin"`. Сид 29 записал живой `share_knowledge` между сиблингами и `allogroom` с матерью |
| 8 | Живой `sniff_greet` после слабых связей | Pass. При `familiarity = 0.10` и `affinity = 0.05` после метки kin сиды 29, 39 и 7 записали живой `sniff_greet` (первый раз на тиках 7, 45 и 1). `kin` сохранился с обеих сторон, mount остался блокирован |
| 9 | Другие социальные эффекты сохраняют `kin` | Pass. `allogroom`, `play_invite`, `_initiate_meeting` и `KnownAgent._recompute_relationship()` при `is_mate = True` оставили `kin`. Неродственные незнакомцы после sniff по-прежнему становились `acquaintance` |
| 10 | Фаза эструса и хранилище из раунда 1 | Pass. Покрыто `test_issue_29_estrus_kinship.py`: ручной `HeatCycle()` остаётся `0.0`, основательницы с разными сидами расходятся, созревание рассинхронизирует фазы, round-trip хранилища сохраняет поля цикла / `parents` / `kin`, старое сохранение без `elapsed` загружается |
| 11 | Целевые тесты колонии | Pass. 91 passed за 29.53 s: `test_issue_29_estrus_kinship.py` (12), `test_issue_14_colony_determinism.py`, `test_reproduction.py`, `test_issue27_inheritance.py`, `test_issue23_mating_compatibility.py`, `test_issue_25_social_offers.py`, `test_issue24_silent_failures.py`, `test_storage.py`, `test_colony_dt_invariance.py` |
| 12 | Контракт импортов | Pass. `python3 tools/depmap.py check`: `import contract: ok` |
| 13 | Спеки против кода | Pass. Спеки EN/RU описывают липкий `kin` через `sniff_greet`, `_initiate_meeting`, `mount_display` и `_start_pregnancy`, пороги `0.45` / `0.20` и новые тесты sniff / живых тиков. В обоих файлах нет формулировки «open source» |
| 14 | Критичное замечание раунда 1: живой `sniff_greet` снимал `kin` | Pass. `_apply_social_effects("sniff_greet")` пишет `acquaintance` только если запись не `kin`. Независимый живой sniff после слабых связей сохранил `kin` |
| 15 | Детерминизм, размножение, наследование, совместимость спаривания, социальные офферы, тихие отказы, хранилище, инвариантность `dt` | Pass. Входят в 91 целевой тест. `test_issue_25_social_offers.py` теперь фиксирует `HeatCycle()`, чтобы сценарий занятой самки в эструсе не зависел от сидированной фазы основательницы |
| 16 | Независимые пробы | Pass. Явный sniff, пороги, живые 90/100 тиков и принудительный живой sniff удержались |
| 17 | Липкие защиты в исходниках | Pass. `sniff_greet`, `_initiate_meeting`, принятый `mount_display` и `_start_pregnancy` не перезаписывают запись при `relationship_type == "kin"`. `_recompute_relationship` сразу выходит для `kin` |
| 18 | Изоляция области демо | Pass. В коде продукта изменился только `Demo/Colony chinchillas/src/colony_agent.py`. Граф зон, расход от голода/жажды и пополнение оставлены как на `main` |
| 19 | CI на PR #157, один взгляд, без ожидания | Зафиксировано. Проверка `pytest` на `81aded1` была `in_progress` ([run 51917784167](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51917784167)) |
| 20 | Полный локальный pytest | Не запускался. Оставлен CI, как указано |
| 21 | Интерактивный GUI колонии | Не запускался. Изменение касается родства и эструса и покрыто headless-тестами и пробами |

Целевые тесты, код выхода 0:

```
SDL_VIDEODRIVER=dummy python3 -m pytest -q --no-header "Demo/Colony chinchillas/tests/test_issue_29_estrus_kinship.py" "Demo/Colony chinchillas/tests/test_issue_14_colony_determinism.py" "Demo/Colony chinchillas/tests/test_reproduction.py" "Demo/Colony chinchillas/tests/test_issue27_inheritance.py" "Demo/Colony chinchillas/tests/test_issue23_mating_compatibility.py" "Demo/Colony chinchillas/tests/test_issue_25_social_offers.py" "Demo/Colony chinchillas/tests/test_issue24_silent_failures.py" "Demo/Colony chinchillas/tests/test_storage.py" "Demo/Colony chinchillas/tests/test_colony_dt_invariance.py"
```

`91 passed in 29.53s`

```
python3 tools/depmap.py check
```

`import contract: ok`

## Дефекты

В изменении продукта по чеклисту раунда 2 нет.

### [MINOR] Тест живых тиков по умолчанию не наблюдает `sniff_greet`

- **Шаги**: 1) Запустить `test_live_runner_ticks_keep_sibling_kin_and_block_mount` или независимую колонию на 90–100 тиков с порогами рождения. 2) Прочитать `interaction_history` сиблингов.
- **Ожидание**: Живой тест покажет социальный оффер, который провалился в раунде 1, либо спека скажет, что после порогов повторный sniff сиблингов необязателен.
- **Факт**: `_choose_social_offer` повторно знакомит известный контакт только при `familiarity < 0.35` или `affinity < 0.12`. Пороги рождения `0.45` / `0.20` выше этих ворот, поэтому 40 независимых сидов по 100 тиков ни разу не записали сиблинговый `sniff_greet`. Сид 29 записал `share_knowledge`. `kin` всё равно сохранился, `mount_display` остался блокирован. Независимый QA снизил связи после рождения и затем увидел, что живой `sniff_greet` сохраняет `kin`. Явные тесты `send_social_offer` / `receive_social_offer` уже покрывают липкую запись.
- **Где**: `Demo/Colony chinchillas/tests/test_issue_29_estrus_kinship.py` (`test_live_runner_ticks_keep_sibling_kin_and_block_mount`); выбор в `Demo/Colony chinchillas/src/colony_agent.py` (`_choose_social_offer`)
- **Серьёзность**: minor

## Рекомендации

- В тесте живых тиков либо снизить `familiarity` / `affinity` сиблингов после рождения, либо проверить, что последующий явный `sniff_greet` сохраняет `kin`, чтобы оффер раунда 1 был виден на пути runner.
- Полный набор оставить на CI. Не считать незавершённую проверку `pytest` проходом.

## Готовность к релизу

Готово с оговорками. Замечание раунда 1 по `sniff_greet` закрыто целевыми тестами и независимыми пробами живого пути. CI на `81aded1` на момент одного взгляда ещё не завершился, полный набор локально не гонялся. Мерж в этот проход не входит.
