# QA — issue #110: смертность от голода и жажды

English: [issue-110-hunger-thirst-mortality.en.md](issue-110-hunger-thirst-mortality.en.md). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/110. PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/160. Ветка: `team/issue-110-hunger-thirst-mortality`. HEAD на момент прогона: `b82eec3` (`b82eec39f60a32f8d9bd02774342ef116d760a86`). База: `origin/main` `70721c5` (`70721c58d3d7c64086ca5947b18ebbb14a712944`).

Код продукта и тесты разработчика в этом проходе не менялись. Новый PR не создавался, мержа не было. CI смотрели один раз, без ожидания. Полный pytest локально не запускался.

Этот проход проверяет правило владельца раунда 3: смертельный слив начинается на `HUNGER_CRITICAL_THRESHOLD` (`0.85`) и `THIRST_CRITICAL_THRESHOLD` (`0.82`). Полоса нужды `[0.60, 0.85)` / `[0.58, 0.82)` по-прежнему мотивирует есть и пить и по-прежнему списывает обычный unmet-need cost и стресс полосы штрафа.

Машина: Python 3.12.3, pytest 9.2.0. Пробы колонии с `PYTHONPATH="Demo/Colony chinchillas/src:src"` и `SDL_VIDEODRIVER=dummy`. Независимые пробы лежали в `/tmp` и не коммитились.

## Вердикт

**PASS.**

На `b82eec3` пороги раунда 3 выполняются. В полосе нужды бодрствующий `rest_time` остаётся выше нуля, и пустые миски на порогах крошек/капель не списывают `RESOURCE_MISSING_ENERGY_PENALTY_PER_S` / `WATER_MISSING_ENERGY_PENALTY_PER_S`. При `hunger >= 0.85` / `thirst >= 0.82` в бодрствующий `EnergySystem.update` уходит `rest_time = 0.0`, нарезка 1/12 с из `#39` и `_body_step_carry` сохраняются, штрафы пустых ресурсов срабатывают на `0.046` / `0.016`. Животное с `water = 0.016` теряет энергию сквозь прежнее плато `0.6–0.9` и умирает от `exhaustion`. Сухая поилка или пустые миски снимают открытый hold `drink`/`eat`. Зачатие следует голоду/жажде самого животного, а не запасу миски. `healthy-8` и `healthy-12` дали 0 смертей. `overcrowd-50` дал 50/50 смертей от истощения и 0 смертей во сне. `src/` относительно `origin/main` не менялся.

Остаётся дыра сохранения/загрузки: `ColonyStorage` по-прежнему не пишет `hunger`, `thirst` и Process S. Этот пробел старше данного PR (`colony_storage.py` относительно `origin/main` не менялся) и записан ниже. Он не отменяет DoD живого прогона.

## Покрытие

- сценарии: 24 пройдено / 1 провалено / 2 не запускалось

| # | Проверка | Результат |
| --- | --- | --- |
| 1 | `git diff origin/main -- src/` пуст | Pass. 0 байт. Трёхточечный `origin/main...HEAD -- src/` тоже пуст. Изменены `colony_agent.py` и четыре теста колонии |
| 2 | Полоса нужды `[0.60, 0.85)` / `[0.58, 0.82)`: бодрствующий отдых сохраняется | Pass. При голоде `0.60` / жажде `0.58` и при `0.849` / `0.819` записанный `rest_time` был `1.0`. `_penalty_band_open()` истинно, `_critical_need_open()` ложно |
| 3 | Полоса нужды: штрафы энергии пустых ресурсов на крошках/каплях не списываются | Pass. Середина полосы, голод `0.72` / жажда `0.70`, запас `0.046` / `0.016`, метаболизм 1 с: энергия осталась `0.80`. Тесты разработчика `test_need_band_skips_empty_resource_penalties_at_the_floors` и `test_need_band_does_not_charge_empty_bowl_penalty` совпадают |
| 4 | Полоса нужды по-прежнему списывает обычный unmet-need cost | Pass. Голод `0.70`, действие `explore`, 1 с: энергия `0.80 → 0.78` |
| 5 | Критическая жажда `0.82`: бодрствующий `rest_time = 0.0` и штраф воды на `0.016` | Pass. Все `rest_time` равны `0.0`. Энергия `0.80 → 0.77` (`0.015 * RESOURCE_CONSUMPTION_MULTIPLIER 2.0`) |
| 6 | Критический голод `0.85`: бодрствующий `rest_time = 0.0` и штраф корма на `0.046` | Pass. Все `rest_time` равны `0.0`. Энергия `0.80 → 0.76` (`0.02 * 2.0`) |
| 7 | Запас чуть выше порогов укуса/глотка не списывает штраф пустого ресурса | Pass. Пеллеты/сено `0.051`, вода `0.021`, голод/жажда `0.90`: энергия осталась `0.80` |
| 8 | Нарезка `#39` 1/12 с и сохранение `_body_step_carry` | Pass. `COLONY_BODY_STEP_S = 1/12`. После критического шага тела `0.05` с save/load сохранил `_body_step_carry = 0.05`. Тиковые флаги `_food_acquired_this_tick` / `_water_acquired_this_tick` не сериализуются |
| 9 | Нет питьевой воды: энергия уходит из `0.6–0.9`, животное умирает от истощения | Pass. Изолированный самец, жажда `0.90`, вода удерживается на `0.016`, долив выключен: минимум энергии `0.070`, смерть `exhaustion` на `16.0` с |
| 10 | Жажда полосы нужды без воды не убивает в прежнем смертельном окне | Pass. Жажда удерживалась `<= 0.70` 15 с: живо, энергия `0.575` |
| 11 | Сухая поилка + корм: критическая жажда/голод переключают `drink` на `eat`; неудачный глоток всё равно стоит жажды | Pass. Открытый hold `drink` у сухой поилки: появился `eat`, тиков `drink` `0/30`. Прямой `_apply_unmet_need_cost`: жажда `0.90`, действие `drink`, вода `0.016`: энергия `0.80 → 0.775` |
| 12 | Пустые миски + вода: открытый hold `eat` переключается на `drink` | Pass. Появился `drink`, тиков `eat` `0/28` |
| 13 | Пустые миски/поилка не блокируют зачатие сытой пары; `resource_share` следует физиологии | Pass. Запасы `0`, голод/жажда `0.15`: `mount_display` принят, беременность началась. Доля `0.90` у сытого животного на пустых мисках, `0.30` при голоде `0.70` |
| 14 | `hunger >= 0.60` или `thirst >= 0.58` блокируют зачатие; `0.599` / `0.579` не блокируют; стресс `>= 0.82` и энергия `<= 0.30` по-прежнему блокируют | Pass. Голод `0.60` закрыл инициацию. Жажда `0.58` сделала самку невосприимчивой. Стресс `0.82` закрыл receptivity. Энергия `0.30` отклонена с `low_energy` |
| 15 | Критическая жажда/голод будят, если Process S не на линии смерти от недосыпа | Pass. `_must_wake_to_drink_or_eat()` истинно при жажде `0.82` и голоде `0.85` и Process S `0.75`; ложно на `SLEEP_CRITICAL_THRESHOLD` `0.9` |
| 16 | `healthy-8` / `healthy-12`, сид 1, обычный долив, 720 с, рождения включены: 0 смертей | Pass. Оба закончились стартовой численностью, 0 смертей, 0 рождений (зрелость 900 с). Средняя энергия около `0.98`. В выборке никто не достиг жажды `0.82` |
| 17 | Окрестность ёмкости 38 / 40 / 42, сид 1, 720 с, рождения выключены: прореживание после пересечения жажды `0.82` | Pass как наблюдение. 38 → 26 (12 смертей от истощения с 552 с). 40 → 19 (21 смерть с 539 с). 42 → 8 (34 смерти с 510 с). После долива на 600 с выжившие восстановили энергию, жажда упала ниже `0.82`. Смертей во сне `0` |
| 18 | `overcrowd-50`, сид 1, 720 с: вымирание после `0.82` известно; смертей во сне нет | Pass. 50/50 `exhaustion`, первая смерть `431.5` с, последняя к `558` с, до долива 600 с. Смертей во сне `0`. Совпадает с пометкой PR, что само это вымирание не баг |
| 19 | `scarce-12`, долив воды `0.25`, 1200 с, сид 1 | Pass. 12/12 `exhaustion` между `1037` с и `1144` с |
| 20 | Целевой pytest из DoD | Pass. `141 passed`, `132.66` с, код выхода 0. Файлы: `test_issue_110_hunger_thirst_mortality.py` (15), `test_issue_80_food_economy.py` (24), `test_colony_dt_invariance.py` (22), `test_fix_colony_no_rest.py` (4), `test_issue_25_social_offers.py` (9), `test_reproduction.py` (9), `test_issue_56_rate_relief.py` (10), `test_issue_80_travel_goal.py` (14), `test_issue_95_sleep_choice_travel.py` (11), `test_issue23_mating_compatibility.py` (12), `test_issue24_silent_failures.py` (11) |
| 21 | `_run_open_hold_body` / `_advance_autonomous_body` / обслуживание штрафа / перенаправление похода | Pass. Тело hold по-прежнему идёт через `_advance_autonomous_body`. Критический отдых подменяется только на этот вызов и восстанавливается в `finally`. Сухая поилка / пустые миски прерывают удерживаемый `drink`/`eat`. `_penalty_service_action` навязывает `drink` только пока воду можно глотнуть и `eat` только пока корм можно откусить |
| 22 | `resource_blocks_reproduction` снят с гейтов спаривания/зачатия | Pass. `colony_agent.py` больше его не импортирует. `_can_initiate_offer`, `_is_receptive` и путь самки `mount_display` используют `_physiology_blocks_mating()`. Репродуктивный `resource_share` — `_physiological_resource_share()` |
| 23 | Save/load сохраняет голод, жажду и Process S | **Fail.** См. дефект ниже. Давний пробел: `colony_storage.py` относительно `origin/main` не менялся |
| 24 | Независимые unit-пробы | Pass. 21/21 после живых проверок выше |
| 25 | CI на PR #160, один взгляд, без ожидания | Зафиксировано. Проверка `tests / pytest` на `b82eec3` была `SUCCESS` ([run 51929064882](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51929064882)) |
| 26 | Полный локальный pytest | Не запускался. Оставлен CI, как велено |
| 27 | Интерактивный GUI колонии | Не запускался. Изменение — физиология, hold и гейты зачатия, покрыто headless-тестами и пробами |

Целевой pytest, код выхода 0:

```
SDL_VIDEODRIVER=dummy PYTHONPATH="Demo/Colony chinchillas/src:src" python3 -m pytest \
  "Demo/Colony chinchillas/tests/test_issue_110_hunger_thirst_mortality.py" \
  "Demo/Colony chinchillas/tests/test_issue_80_food_economy.py" \
  "Demo/Colony chinchillas/tests/test_colony_dt_invariance.py" \
  "Demo/Colony chinchillas/tests/test_fix_colony_no_rest.py" \
  "Demo/Colony chinchillas/tests/test_issue_25_social_offers.py" \
  "Demo/Colony chinchillas/tests/test_reproduction.py" \
  "Demo/Colony chinchillas/tests/test_issue_56_rate_relief.py" \
  "Demo/Colony chinchillas/tests/test_issue_80_travel_goal.py" \
  "Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py" \
  "Demo/Colony chinchillas/tests/test_issue23_mating_compatibility.py" \
  "Demo/Colony chinchillas/tests/test_issue24_silent_failures.py" \
  -q --tb=line
```

`141 passed, 1 warning in 132.66s`

Предупреждение — устаревание pygame `pkg_resources`, не падение.

## Дефекты

### [MAJOR] Save/load теряет голод, жажду и Process S

- **Шаги**: 1) Создать животное колонии. 2) Выставить `hunger = 0.91`, `thirst = 0.88`, `energy = 0.44`, Process S `0.33`. 3) `ColonyStorage.save` / `load_colony`. 4) Прочитать загруженное животное.
- **Ожидалось**: Загруженные голод, жажда и бодрствование совпадают с сохранением, чтобы критически жаждущее животное осталось критическим после загрузки и новый смертельный слив мог продолжиться.
- **Факт**: В runtime JSON нет ключей `hunger` и `thirst`. После загрузки: голод `0.2758`, жажда `0.1952`, энергия `0.44` (энергия сохраняется), Process S `0.0`. Конструктор заново заполняет голод/жажду из RNG животного (`0.2 + U(0, 0.12)` и `0.18 + U(0, 0.12)`).
- **Где**: `Demo/Colony chinchillas/src/colony_storage.py` (`_serialize_agent` / `_restore_saved_agent`); значения по умолчанию в `Demo/Colony chinchillas/src/colony_agent.py`
- **Severity**: major

Этот пробел старше PR #160: `git diff origin/main -- Demo/Colony chinchillas/src/colony_storage.py` пуст. Теперь он важнее, потому что голод и жажда могут убивать. Сам `_body_step_carry` переживает round-trip.

### [TRIVIAL] Неиспользуемый хелпер `resource_blocks_reproduction`

- **Шаги**: 1) Найти `resource_blocks_reproduction` в дереве колонии. 2) Прочитать гейты спаривания в `colony_agent.py`.
- **Ожидалось**: Мёртвый гейт запаса миски снят, либо оставшийся хелпер сознательно не вызывается и это отмечено.
- **Факт**: Хелпер по-прежнему лежит в `colony_reproduction_helpers.py`. В демо колонии его никто не вызывает. Спаривание использует `_physiology_blocks_mating()`.
- **Где**: `Demo/Colony chinchillas/src/colony_reproduction_helpers.py`
- **Severity**: trivial

### [TRIVIAL] Докстринг `_physiology_blocks_mating` говорит «critical»

- **Шаги**: 1) Прочитать `_physiology_blocks_mating`. 2) Сверить с проверками зачатия на `0.60` / `0.58`.
- **Ожидалось**: Комментарий совпадает с гейтом. DoD блокирует зачатие на порогах нужды, не только на `0.85` / `0.82`.
- **Факт**: Метод возвращает `_penalty_band_open()` (`hunger >= 0.60` или `thirst >= 0.58`). Поведение совпадает с DoD. Докстринг говорит «Critical hunger or thirst».
- **Где**: `Demo/Colony chinchillas/src/colony_agent.py` (`_physiology_blocks_mating`)
- **Severity**: trivial

## Рекомендации

- Сохранять `hunger`, `thirst` и Process S в `ColonyStorage` и добавить round-trip тест, что критически жаждущее животное остаётся критическим после загрузки. Это первый фикс сохранения; он вне файлов, которые этот PR уже менял.
- Добавить тест разработчика, что открытый `action_hold` на `drink` при `water <= 0.02` уступает, и симметричный hold `eat` на пустых мисках. Независимые пробы покрыли оба пути; `test_issue_110_hunger_thirst_mortality.py` проверяет переключение у сухой поилки без утверждения уже открытого hold commit.
- Убрать или перестать экспортировать неиспользуемый `resource_blocks_reproduction`, раз спариванию он больше не нужен.
- Вымирание `overcrowd-50` оставлять известным балансовым результатом, не блокером релиза. Прогоны ёмкости 38/40/42 показывают прореживание, а не рост сквозь сухой период.
- Полный набор оставить CI.

## Готовность к релизу

Готово с оговорками. Живая смертность от голода/жажды, разблокировка пустых ресурсов, зачатие только по физиологии, пробуждение, здоровые колонии и целевые тесты совпадают с DoD раунда 3 на `b82eec3`. Save/load по-прежнему забывает голод и жажду; эта дыра старше данного PR, и её стоит закрыть до того, как файл сохранения считать продолжением голодающей колонии. Мерж вне этого прохода.
