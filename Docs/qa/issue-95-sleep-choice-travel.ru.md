# QA — issue #95: поход к поилке или миске в колонии не сбрасывается отменённым выбором сна

English: [issue-95-sleep-choice-travel.en.md](issue-95-sleep-choice-travel.en.md)

Спека: [issue-95-sleep-choice-travel.ru.md](../specs/issue-95-sleep-choice-travel.ru.md). Обновлённая спека: [issue-80-colony-food-economy.ru.md](../specs/issue-80-colony-food-economy.ru.md). Ветка: `fix/issue-95-sleep-choice-travel`. База: `a28feb6` (`main`). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/95.

Окружение: Windows, Python 3.12.10, pytest 9.2.0 (`SDL_VIDEODRIVER=dummy`, `SDL_AUDIODRIVER=dummy`, `NOWA_STRICT_LEARNING=1` в тестах ядра).

---

## Вердикт

**PASS.**

Все четыре критерия приёмки issue #95 выполнены:

1. Выбор `"sleep"`, отменённый в том же тике — из-за жажды или голода в штрафной зоне (`_must_wake_to_drink_or_eat()`) либо из-за выбора сна до порога процесса S (`wakefulness < 0.70` при `_sleep_entered_by_need == False`) — больше не сбрасывает `_travel_action` ни в `_resolve_executed_action`, ни в `_interpret_action`. Животное продолжает поход (`drink` / `eat`, `homeostatic:travel_...`) вместо перехода в `rest`.
2. Настоящий сон (включая критический процесс S `>= 0.95`), `alarm_call` и защитные рефлексы (`hide`, `flee`) по-прежнему сбрасывают `_travel_action`.
3. На стенде #94 (`12 сидов × 10 животных × 15 мин`, `--sim-clock`) при обоих значениях `FEAR_CONTAGION_CONFLICT` (`0.1` и `0.0`) зафиксировано `0` смертей. При `action_hold = False` на исходном сиде 6 (`FEAR_CONTAGION_CONFLICT = 0.0`, `15` мин) число смертей от истощения снизилось с `1` на `a28feb6` до `0` на ветке.
4. Ядро `src/` не изменено (`git diff main -- src/` пуст).

---

## 1. Тестовые наборы

| Набор | Результат | Примечание |
| --- | --- | --- |
| `Demo/Colony chinchillas/tests` | `343 passed` | `332` на `a28feb6` + `1` выделенный тест в `test_issue_80_travel_goal.py` + `10` новых тестов в `test_issue_95_sleep_choice_travel.py` |
| `Demo/Tamagochi Chinchilla` + `Demo/Warriner Validation` | `53 passed` | Отслеживаемые `Demo/Tamagochi Chinchilla/saves/*.json` восстановлены после прогона |
| `tests` (ядро, `NOWA_STRICT_LEARNING=1`) | `1023 passed, 4 skipped` | `test_k01_colony_ablation.py`, `test_k02_decide_act_learn.py`, `test_qa_pr36_colony_core.py` и `test_issue17_hippocampus_*` проходят; diff по `src/` равен `0` |

*(Примечание по локальной песочнице Windows: тесты, открывающие локальные сокеты — `tests/test_mcp_http.py`, `tests/test_external_interaction_layer.py` и mock-MCP тесты Virtual Company — упираются в запрет сокетов песочницы `[WinError 10013]`; `tests/test_qa_pr35_sleep_learning.py::test_variance_gate_follows_real_reward_history_per_state` чувствителен к `PYTHONHASHSEED` на неизменённом `a28feb6`.)*

Новые тесты в `Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py`:

| Тест | Проверяет |
| --- | --- |
| `test_micro_repro_without_hold_does_not_drop_walk_into_rest` | Шаги `0.2` с при `action_hold=False`: выбор `"sleep"` сразу после `"drink"` сохраняет `_travel_action == "drink"` и `current_action == "drink"` |
| `test_thirst_penalty_cancelled_sleep_reaches_waterer[False/True]` | Маршрут `house` → `floor` → `bowl_hay` → `waterer` доходит до воды несмотря на отменённые жаждой выборы `"sleep"` |
| `test_pre_onset_cancelled_sleep_keeps_walk_and_reaches_waterer[False/True]` | `thirst = 0.52`, `wakefulness = 0.25` (< `0.70`): выборы `"sleep"` до порога процесса S не сбрасывают поход до `waterer` |
| `test_interpret_action_clears_walk_only_when_sleep_bout_starts` | Прямая проверка `_interpret_action("sleep")` при штрафной жажде, до порога процесса S, при настоящем сне (`>= 0.70`) и критическом процессе S (`>= 0.95`) |
| `test_real_sleep_alarm_and_flee_reflex_still_clear_walk[False/True]` | Настоящий сон, `alarm_call` и рефлекс `flee` по-прежнему сбрасывают `_travel_action` |
| `test_extended_2400s_colony_survives_at_zero_fear_contagion` | `2400` с (`40` мин, 4 цикла пополнения ресурсов, переход через зрелость) при `FEAR_CONTAGION_CONFLICT = 0.0`, `action_hold=True`: `0` смертей, `0` оборванных походов |
| `test_extended_no_hold_210s_seed6_survives_past_105s_repro` | `210` с (`2×` исходного времени гибели `105` с) на сиде 6 при `FEAR_CONTAGION_CONFLICT = 0.0`, `action_hold=False`: `0` смертей, `0` оборванных походов |

---

## 2. Стенд из #94 (`12 сидов × 10 животных × 15 мин`, `--sim-clock`) и трасса сбросов пути

Стенд: `tools/bench_issue_28_colony.py --sim-clock` (`seeds 1..12`, `10` животных, `15` минут симуляции, каждые `60` с импульс стресса `0.8` одному бодрствующему животному), плюс сид 6 при `action_hold = False` (`15` минут симуляции) для обоих значений `FEAR_CONTAGION_CONFLICT`.

### 2.1 Метрики колонии (`a28feb6` против ветки)

| Конфигурация | Дерево | Смерти | Рождения | Средний стресс | Потребление корма |
| --- | --- | ---: | ---: | ---: | ---: |
| `action_hold=True`, `FEAR_CONTAGION_CONFLICT=0.1` (`12` сидов) | `a28feb6` | `0` | `0` | `0.0163 ± 0.0025` | `0.3670 ± 0.0076` |
| `action_hold=True`, `FEAR_CONTAGION_CONFLICT=0.1` (`12` сидов) | ветка | `0` | `0` | `0.0160 ± 0.0022` | `0.3665 ± 0.0065` |
| `action_hold=True`, `FEAR_CONTAGION_CONFLICT=0.0` (`12` сидов) | `a28feb6` | `0` | `0` | `0.0163 ± 0.0025` | `0.3670 ± 0.0076` |
| `action_hold=True`, `FEAR_CONTAGION_CONFLICT=0.0` (`12` сидов) | ветка | `0` | `0` | `0.0160 ± 0.0022` | `0.3665 ± 0.0065` |
| `action_hold=False`, `FEAR_CONTAGION_CONFLICT=0.1` (сид `6`, `15` мин) | `a28feb6` | `0` | `0` | `0.2646` | `0.3900` |
| `action_hold=False`, `FEAR_CONTAGION_CONFLICT=0.1` (сид `6`, `15` мин) | ветка | `0` | `0` | `0.1935` | `0.3900` |
| `action_hold=False`, `FEAR_CONTAGION_CONFLICT=0.0` (сид `6`, `15` мин) | `a28feb6` | **`1`** | `0` | `0.2276` | `0.3480` |
| `action_hold=False`, `FEAR_CONTAGION_CONFLICT=0.0` (сид `6`, `15` мин) | ветка | **`0`** | `0` | `0.1823` | `0.3900` |

### 2.2 Трасса завершения и сохранения походов (`drink` / `eat`)

| Событие (`drink / eat`) | `hold=True` (`12` сидов, `a28feb6`) | `hold=True` (`12` сидов, ветка) | `hold=False` (сид `6`, `fear=0.0`, `a28feb6`) | `hold=False` (сид `6`, `fear=0.0`, ветка) |
| --- | ---: | ---: | ---: | ---: |
| Сброшен отменённым `sleep` (штрафная зона) | `12 / 1` | **`0 / 0`** | `173 / 32` | **`0 / 0`** |
| Сброшен отменённым `sleep` (до порога процесса S) | `0 / 0` | **`0 / 0`** | `284 / 162` | **`0 / 0`** |
| Сброшен `alarm_call` или защитным рефлексом | `5 / 1` | `2 / 1` | `11 / 3` | `4 / 0` |
| Сброшен смертью во время активного похода | `0 / 0` | `0 / 0` | `1 / 0` | **`0 / 0`** |
| Завершён у цели (взята порция + `_travel_bite_impossible`) | `1119 / 934` | `1123 / 933` (`806/653` порция + `317/280` порог) | `4558 / 3250` | `4714 / 3697` (`80/64` порция + `4634/3633` порог) |
| **Походов сохранено при отменённом выборе `sleep`** | `0 / 0` | **`5 / 1`** | `0 / 0` | **`92 / 112`** |

При `action_hold=True` на всех `7` сидах, где на `a28feb6` не было обрывов пути отменённым сном (сиды `2, 5, 6, 7, 8, 10, 11`), отпечатки траекторий совпали с базой **бит в бит** (`dec2b5d7b712579c`, `f5db2b7cd3d22565`, `4fc7130465acdbd5`, `eb262d9c62f53eec`, `6aa968fcc900f03c`, `5680446c4f1f0a38`, `6e0624ac20435529`) — вне тиков с отменённым выбором сна поведение не затронуто.

---

## 3. Удлинённые прогоны выносливости (`3×` = `45` мин и `5×` = `75` мин)

Чтобы проверить, не проявляются ли скрытые сбои походов или выживаемости на больших горизонтах жизни после взросления (`MATURITY_AGE_S = 900` с), нескольких циклов пополнения ресурсов (`REFILL_DAY_S = 600` с), размножения и регулярных испугов (`SCARE_EVERY_S = 60` с), стенд #94 (`10` основателей, `action_hold=True`, `--sim-clock`) был прогнан на горизонтах `3×` (`45` мин = `2700` с) и `5×` (`75` мин = `4500` с):

| Горизонт | `FEAR_CONTAGION_CONFLICT` | Сиды | Смерти | Всего рождений | Мин. энергия живых | Макс. жажда / голод / процесс S | Зависших походов | Походов сохранено при отменённом `sleep` |
| --- | ---: | --- | ---: | ---: | ---: | --- | ---: | ---: |
| `45` мин (`3×`) | `0.1` | `1..6` | **`0`** | `46` (`3–15`/сид) | `0.1694 – 0.3370` | `0.6120 / 0.6294 / 0.7055` | `0` | `45` (`33` drink, `12` eat) |
| `45` мин (`3×`) | `0.0` | `1..6` | **`0`** | `32` (`2–10`/сид) | `0.2300 – 0.3440` | `0.6120 / 0.6212 / 0.7040` | `0` | `64` (`43` drink, `21` eat) |
| `75` мин (`5×`) | `0.0` | `3, 6` | `6, 8` | `10, 10` | `0.0800` | `0.6075 / 0.6215 / 0.7048` | `0` | `34` (`24` drink, `10` eat) |

Наблюдения на горизонтах `3×` и `5×` (вне рамок issue #95, зафиксировано для последующей балансировки):

1. **На горизонте `45` минут симуляции (`3×` стенда) во всех `12` прогонах (`6` сидов × `2` режима страха) смертей `0`**, несмотря на рост колонии с `10` до `12–25` животных.
2. **На горизонте `75` минут симуляции (`5×` стенда, популяция `20` животных)** походы к воде и корму остаются полностью исправными (`0` зависших походов; `max_thirst <= 0.6075` и `max_hunger <= 0.6215` ни разу не приближаются к критическим `0.85` / `0.90`). Поздние смерти от `exhaustion` (`energy <= 0.08`) вызваны тем, что суммарный расход энергии при бодрствовании и повторных беременностях обгоняет редкое достижение порога процесса S (`0.70`), поскольку энергия восстанавливается только во сне, а не при еде.
3. **Редкий граничный случай PR #101 (`1` тик на `270 000` человеко-тиков на сиде 1, `45` мин, `fear=0.0`):** в `_resolve_executed_action` механизм `_penalty_service_action` сбрасывает поход `"eat"` при `served == "drink"` (`thirst >= 0.58`), но не подменяет `action == "sleep"`, поэтому при одновременном выборе штрафно-отменённого `"sleep"` этот одиночный тик возвращает `"sleep"` → `"rest"` перед переходом к `"drink"` на следующем решении. Оставлено без изменений, чтобы не затрагивать логику `_penalty_service_action` из PR #101.
