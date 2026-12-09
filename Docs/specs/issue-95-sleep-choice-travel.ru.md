# Issue #95 — поход к поилке или миске в колонии не сбрасывается отменённым выбором сна

English: [issue-95-sleep-choice-travel.en.md](issue-95-sleep-choice-travel.en.md)

Ветка `fix/issue-95-sleep-choice-travel`. База: `a28feb6` (`main`). Закрывает [issue #95](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/95). Обновляет [issue-80-colony-food-economy.ru.md](issue-80-colony-food-economy.ru.md). Результаты: [отчёт QA](../qa/issue-95-sleep-choice-travel.ru.md).

Код (только демо Colony, `src/` не тронут): `Demo/Colony chinchillas/src/colony_agent.py`. Тесты: `Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py` (новый), `Demo/Colony chinchillas/tests/test_issue_80_travel_goal.py`.

---

## 1. Проблема

Пока животное идёт к кормушке или поилке (`_travel_action` равен `"eat"` или `"drink"`), `Demo/Colony chinchillas/src/colony_agent.py` сбрасывал путь при любом `action == "sleep"` в двух местах:

- `_resolve_executed_action` (`if action == "sleep" or "alarm_call" in events or reflex_breaks_travel`);
- `_interpret_action` (`if action == "sleep": self._clear_travel_goal()`).

Позже в том же тике `_apply_sleep_recovery` отменяет выбранный `"sleep"` и переводит животное в `"rest"` в двух случаях:

1. **Жажда или голод в штрафной зоне** (`_must_wake_to_drink_or_eat()`): `thirst >= THIRST_NEED_THRESHOLD` (`0.58`) или `hunger >= HUNGER_NEED_THRESHOLD` (`0.60`), пока процесс S ниже `SLEEP_CRITICAL_THRESHOLD` (`0.95`).
2. **Сон выбран до порога процесса S**: `wakefulness < SLEEP_WAKEFULNESS_THRESHOLD` (`0.70`) при `_sleep_entered_by_need == False` (добровольный выбор сна до порога наступления сна трактуется как тихий отдых, а не эпизод сна).

В обоих случаях сон так и не начинался, но путь к воде или корму уже был сброшен, а `_interpret_action("sleep")` уводил животное в сторону укрытия (`house` / `shelf_lower` / `shelf_mid`). При `action_hold = False` (и до PR #101) повторяющиеся отменённые выборы сна не давали жаждущему животному пройти три перехода до `waterer` (`house` → `floor` → `bowl_hay` → `waterer`), пока `_apply_unmet_need_cost` списывал `UNMET_THIRST_ENERGY_PER_S` (`0.025`/с) вплоть до смерти от истощения (`exhaustion`). После PR #101 (`action_hold = True`) удержание `drink` (`4–10` с) скрыло гибель на 15-минутном стенде, но между удержаниями отменённый выбор сна по-прежнему обрывал активный путь.

---

## 2. Решение (вариант A)

### 2.1 `_sleep_choice_becomes_bout()`

Метод `ChinchillaAgent._sleep_choice_becomes_bout(self) -> bool` повторяет входные условия `_apply_sleep_recovery`:

- возвращает `False`, если `self._must_wake_to_drink_or_eat()` истинно (при `wakefulness >= SLEEP_CRITICAL_THRESHOLD` критическое недосыпание по-прежнему имеет приоритет, и `_must_wake_to_drink_or_eat()` возвращает `False`);
- иначе ограничивает `wakefulness` диапазоном `[0.0, 1.0]` и возвращает `bool(self._sleep_entered_by_need or wake >= SLEEP_WAKEFULNESS_THRESHOLD)`.

### 2.2 Условие сброса пути в обеих точках

- В `_resolve_executed_action`: в проверке сброса `action == "sleep"` заменено на `sleep_starts_bout = action == "sleep" and self._sleep_choice_becomes_bout()`. Если выбранный `"sleep"` отменяется в том же тике и есть активный непросроченный `_travel_action`, управление переходит к ветке активного похода и возвращает `(self._travel_action, True, f"homeostatic:travel_{self._travel_action}")` — животное продолжает идти к поилке или миске вместо ухода в `rest`.
- В `_interpret_action`: условие `if action == "sleep" and self._sleep_choice_becomes_bout(): self._clear_travel_goal()` защищает прямые вызовы моторики и при этом по-прежнему сбрасывает остаточный путь при продолжении обязательного сна (`_should_continue_sleeping()`).

### 2.3 Что остаётся без изменений

- Ядро `src/` не затронуто (`0` изменённых строк).
- Новых констант и изменений порогов или длительностей по умолчанию нет.
- Настоящий сон (включая критический процесс S `>= SLEEP_CRITICAL_THRESHOLD`), `alarm_call`, рефлексы `hide`/`flee`, `TRAVEL_GOAL_TIMEOUT_S` (`15.0` с), `_travel_bite_impossible` и смерть по-прежнему сбрасывают `_travel_action` согласно [issue-80-colony-food-economy.ru.md](issue-80-colony-food-economy.ru.md).
- Если активного похода нет (`_travel_action is None`), отменённый выбор `"sleep"` по-прежнему переходит в `"rest"` через `_apply_sleep_recovery`.

---

## 3. Тесты

- `Demo/Colony chinchillas/tests/test_issue_80_travel_goal.py`:
  - `test_sleep_clears_the_walk_and_a_sleeper_does_not_bite` — настоящий сон (`wakefulness = 0.8`, `hunger = 0.55` ниже штрафной зоны) сбрасывает путь, спящий агент не расходует корм и воду;
  - `test_cancelled_sleep_choice_does_not_clear_the_walk` — выделенный тест обеих причин отмены сна: голод в штрафной зоне (`0.9`) и процесс S ниже порога (`0.2`) сохраняют `_travel_action == "eat"`.
- `Demo/Colony chinchillas/tests/test_issue_95_sleep_choice_travel.py` (10 тестовых прогонов):
  - микротест с шагом `0.2` с без удержания (`action_hold=False`);
  - маршрут из трёх переходов `house` → `floor` → `bowl_hay` → `waterer` при отменённых выборах сна из-за штрафной жажды (`action_hold=False` и `True`);
  - маршрут из трёх переходов при выборе сна до порога процесса S (`action_hold=False` и `True`);
  - прямая проверка `_interpret_action("sleep")` (штрафная жажда, до порога процесса S, настоящий старт сна и критический `SLEEP_CRITICAL_THRESHOLD`);
  - сохранение сброса пути при настоящем сне, `alarm_call` и рефлексе `flee` (`action_hold=False` и `True`);
  - удлинённые окна выживаемости колонии при `FEAR_CONTAGION_CONFLICT = 0.0` (`2400` с при `action_hold=True` через 4 цикла пополнения ресурсов и взросление, а также `210` с при `action_hold=False` на сиде 6 — вдвое дольше исходной точки гибели `105` с).
