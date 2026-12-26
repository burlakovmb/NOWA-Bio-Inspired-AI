# Issue #15, часть 1: вызов обучения или решения не повторяется при TypeError

English: [issue-15-type-error-retries.en.md](issue-15-type-error-retries.en.md)

Часть #15, не закрывает его. База: `c23bb87` (main).

Код: `src/call_compat.py` (новый), `src/agent.py`, `src/hippocampus_seeder.py`, `src/mcp_body/feedback.py`, `src/swarm.py`; в демо — `nowa_validation` (Warriner Validation) и `nowa_body` (Virtual company). Тесты: `tests/test_issue_15_type_error_retries.py` и тесты обоих демо. Результаты: [отчёт QA](../qa/issue-15-type-error-retries.ru.md).

---

## 1. Проблема

Хост или тест может заменить компонент ядра объектом, метод которого принимает меньше аргументов. Ядро узнавало об этом так: вызывало метод и при `TypeError` вызывало его ещё раз с меньшим числом аргументов. `TypeError`, возникший *внутри* метода, выглядит так же, поэтому вызов повторялся уже без нужных аргументов.

К чему это приводило на `c23bb87`:

| Вызов | При внутреннем `TypeError` |
| --- | --- |
| `Agent.step` → `hippocampus.store` | Эпизод сохраняется с `reward=0.0`. Если ошибка возникла после добавления эпизода, шаг оставляет 2 или 3 его копии |
| `Agent` → `basal_ganglia.process` | Второй выбор без `exploration_bias`, `decision_threshold_shift`, `habit_gain_scale`, `response_speed`, `caution`, `visit_counts` |
| `Agent` → `selector.choose` (селектор без `compute_pressures`) | До двух повторных вызовов: без `prediction_pressure`, затем без `temporal_chains_bias` |
| `HippocampusSeeder` → `store`, `reinforce` | Эпизод засева сохраняется без награды |
| `mcp_body.feedback` → `store` | Отказ сохраняется без награды |
| `SwarmEnvironment` → `agent.step`, `agent.sleep` | Весь шаг выполняется ещё раз, без награды |
| Warriner Validation → `agent.step`, `store`, `reinforce` | То же: шаг или эпизод без награды |
| Virtual company → `agent.step` (`GuidedAgent`), `store` (уроки) | Шаг с `decision_only` выполняется ещё раз как полный и пишет эпизод; урок сохраняется без награды |

Второго примера из issue, когда `reward=None` молча отключает обновление нейромодуляторов и эмоциональный след, больше нет: с #36 `Agent._coerce_step_reward` превращает его в «исход неизвестен».

## 2. Решение

`src/call_compat.py` читает сигнатуру до вызова:

- `accepted_kwargs(func, kwargs)` возвращает те аргументы, которые `func` принимает. Имена запоминаются для каждой функции, потому что агент спрашивает на каждом шаге. Каждый набор отброшенных имён один раз пишется в лог как предупреждение (`nowa.call_compat`).
- `accepts_call(func, *args, **kwargs)` отвечает, подходит ли вызов под сигнатуру. Рой выбирает с его помощью между `step(context, reward=...)`, `step(context)` и `step()`, и так же для `sleep`.

Если сигнатуру прочитать нельзя, передаётся всё. Вызов происходит один раз, и ошибка изнутри здесь не перехватывается.

Демо Warriner работает и без ядра, на собственных заглушках. Они принимают все аргументы, поэтому там `accepted_kwargs` — простая копия; собственному агенту с более коротким `step` нужно ядро.

`Agent.step` (кроме вызова с `decision_only`) и `commit_executed_transition` забывают `last_episode_id` в самом начале. Если шаг завершился ошибкой или `store` ничего не вернул, последующая оценка без идентификатора эпизода не находит эпизода (`updated=False`). Раньше она попадала в эпизод одного из прошлых шагов.

## 3. Что меняется для хоста

- `TypeError`, возникший внутри `store`, `process` или `choose`, выходит из `Agent.step`, как уже выходили `ValueError` и `RuntimeError` из того же места. В рое такт сообщает о нём обычным предупреждением и переходит к следующему агенту.
- Засев и запись одобрений по-прежнему пропускают эпизод, который не удалось сохранить, но теперь пишут об этом в лог. Раньше `TypeError` оставлял эпизод без награды, а любая другая ошибка не оставляла ничего, и оба случая проходили без сообщения.
- `commit_executed_transition` сохраняет эпизод тем же кодом, поэтому ошибка выходит и из него. Оценка этого шага (аффект, нейромодуляторы) к этому моменту уже применена, как и раньше при `ValueError`.
- Объект с более короткой сигнатурой работает как раньше и получает все аргументы, которые принимает. Имена, которых он не принимает, один раз пишутся в лог; рой выбирает более короткий вызов без сообщения, как и раньше. Раньше `process`, которому не хватало одного из шести необязательных аргументов, терял все шесть.
- Сигнатура должна быть честной. Обёртка вида `lambda *a, **kw: short(*a, **kw)` или `MagicMock(side_effect=short)` обещает принять всё, поэтому получает всё, и `TypeError` из `short` теперь доходит до вызывающего. Такой обёртке нужны `functools.wraps(short)` или собственная сигнатура.
- С собственными компонентами ядра ничего не меняется.

## 4. Не входит в эту часть

- Широкие обработчики `except Exception` в `src/agent.py` и `src/sleep.py` и строгий режим, предложенный в issue. Сделано в [части 2](issue-15-learning-errors.ru.md), [части 3](issue-15-decision-errors.ru.md) и [части 5](issue-15-silent-handlers.ru.md).
- `SwarmEnvironment._resolve_reward` по-прежнему пробует `reward_fn` со всё меньшим числом аргументов; если не удалась ни одна попытка, награда равна `0.0`. Он скрывает и все остальные ошибки, поэтому относится к обработчикам из пункта выше. То же с `evaluate_internal` в `src/autonomous_organism.py`. И то и другое сделано в части 3.
- Остальные повторы при `except TypeError` не вызывают `Agent.step`, `store`, `reinforce`, `process` и `choose`. Они стоят вокруг кодировщиков, фабрик, обратных вызовов, `mark_slept`, входа аффекта (`apply_impulses`, `AffectiveSpace.step`), `recall` в `src/autonomous_organism.py`, `get_age_fraction` в наблюдателе колонии и `PressureKnob.update_waking` в лаборатории Virtual company. В `src/` их больше нет после [части 6](issue-15-host-side-errors.ru.md).
- В `Agent._apply_outcome_to_habits` такой же повтор, но этот метод никто не вызывает. Убран в [части 5](issue-15-silent-handlers.ru.md).
