# Демо колонии на двухуровневой пластичности

Этап: адаптация `Demo/Colony chinchillas` к слитому ядру (PR #37, #40, #41).
Ядро в `src/` не перенастраивается под колонию. Правила хоста: [Docs/architecture/two-tier-plasticity.ru.md](../architecture/two-tier-plasticity.ru.md).
Нормативная спека ядра: [issue-13-two-tier-plasticity.ru.md](issue-13-two-tier-plasticity.ru.md) (решения владельца после PR A и PR B включены).

---

## 1. Цель

`ChinchillaAgent` — хост универсального ядра.

- Каждый тик симуляции передаёт игровой `dt` (секунды) по контракту часов хоста.
- Дневные исходы остаются в лабильном слое.
- Стабильные параметры меняются только внутри `Agent.sleep()` (guard обучения открывает этот путь). `SleepManager.sleep_cycle` открывает тот же guard, когда ядро вызывает его оттуда.
- Конструирование, восстановление из сохранения, применение генома и регистрация каналов идут под `initializing()`.

## 2. Время хоста

`sim_step(dt)` сдвигает часы ядра на этот игровой `dt` один раз:

- Если тик вызывает `step(..., decision_only=True)`, в вызов передаётся `dt=dt`. Следующий `commit_executed_transition` не получает `dt`, чтобы тик не посчитался дважды.
- Если тик не вызывает `step` (продолжение сна или `replaced_policy_action`), перед `commit_executed_transition` вызывается `advance_time(dt)`.

Настенный fallback в `Agent._advance_host_clock` колония не использует и не меняет. Нечисловой или отрицательный `dt` передаётся как `0` — это всё ещё явный `dt`.

`step` сохраняет тот же `dt` как `time_elapsed` для последующего commit. На тиках, где `step` вызывается, быстрый аффект интегрируется по игровым секундам. Тики без `step` двигают только часы хоста через `advance_time` и оставляют прежний `time_elapsed` контекста commit, как ядро делало и раньше.

`expected_wake_interval_s` равен `colony_expected_wake_interval_s()`:

- засыпание при `SLEEP_WAKEFULNESS_THRESHOLD` (0.7);
- пробуждение при `0.7 * SLEEP_HYSTERESIS` (0.49);
- промежуток `0.21`;
- каждая секунда симуляции добавляет `WAKEFULNESS_ACCUMULATION_FACTOR` (30) физиологических секунд;
- давление сна растёт со скоростью `WakefulnessState.ACCUMULATION_RATE` (`1 / (16 * 3600)`).

Это `0.21 * 16 * 3600 / 30 = 403.2` секунды симуляции: устойчивый промежуток между эпизодами сна, в тех же единицах, что и `dt`. `tau_labile_s` остаётся дефолтом ядра (`1.0 *` этот интервал). Первый выход из полного отдыха длиннее; в конфигурации — повторяющееся бодрствование, не fallback ядра 3600 с.

Геном масштабирует скорости экземпляра поверх этих часов. `wk_accumulation_factor` умножает `WakefulnessState.ACCUMULATION_RATE`, `wk_recovery_factor` умножает `WakefulnessState.RECOVERY_RATE`. Ни один множитель не подменяет `WAKEFULNESS_ACCUMULATION_FACTOR` (30) и `SLEEP_RECOVERY_DURATION_FACTOR` (22). `colony_expected_wake_interval_s()` по-прежнему считается от классовой скорости накопления, поэтому множитель по умолчанию 1.0 совпадает с промежутком 403.2 с.

Консолидация сна колонии не меняется: `_apply_sleep_recovery` по-прежнему вызывает `Agent.sleep(cycles, sleep_duration_seconds=0.0)` после `SLEEP_CONSOLIDATION_INTERVAL_S` сжатого сна. Этот вызов — писатель стабильного слоя.

## 3. Что можно писать днём

Дневной `commit_executed_transition(reward=...)` ставит только метки `L_Q` и канальные `L_go` / `L_nogo`. Силу привычек, стабильные Q/V, Go/NoGo, медленную аффективную статистику и временные цепочки код колонии на дневном тике не пишет.

Быстрый аффект (положение осей `affective_space`) остаётся состоянием и может меняться днём. Приоры привычек из датасета копируются в `_seed_habit_bootstrap` внутри `initializing()`, один раз, при создании. Исходами днём они не обновляются.

## 4. Инициализация и загрузка

- `register_action_channel` сам входит в `initializing()` (ядро, решение владельца после PR B). Колония не присваивает `go_weight` / `nogo_weight` / `habit_strength` напрямую.
- Геном конструктора и рекомбинированный геном новорождённого применяются внутри `initializing()`. То же применение идёт при загрузке. Оно записывает амплитуду, фазу и оба множителя скорости бодрствования, `hippocampus.activation_similarity_threshold` и `sleep_manager.stability_index_threshold` из `lr_consolidation_threshold`, с тем же ограничением 0..1, что у `AgentFactory._build_sleep_manager`. Без генома остаётся конструктор: порог гиппокампа 0.6, консолидация 0.5 (умолчание `SleepManager`) и `WakefulnessState` по умолчанию. Геном по умолчанию совпадает с этими значениями, кроме консолидации: она берёт реестровый дефолт 0.3.
- `ColonyStorage` создаёт нового агента (посев привычек и каналы уже внутри) и восстанавливает сохранённую физиологию, быстрый аффект и социальные поля внутри `initializing()`. JSON колонии не хранит таблицы Q/V и привычек; они остаются у нового агента до следующего `Agent.sleep()`.

## 5. Проверка

`Demo/Colony chinchillas/tests/test_two_tier_host.py`: четыре дневных `sim_step(1)` не меняют `stable_fingerprint`, часы хоста равны `4`, `_dt_warning_sent` остаётся ложным. Один `Agent.sleep(cycles=1)` меняет отпечаток. Тест ставит `NOWA_STRICT_LEARNING=1`.

Набор тестов колонии с этой переменной не должен поднимать `WakingLearningError`.

## 6. Вне объёма

- Issue #39 (истощение / штраф неудовлетворённой нужды не инвариантен при ×10). Существующий `xfail` остаётся.
- Хвост issues #14–#31. Здесь не чинится.
- Tamagochi Chinchilla, Virtual company, Warriner Validation.
- Fallback ядра, потолки replay и коэффициенты пластичности.

## 7. Приёмка

1. Тики колонии передают игровой `dt` и не зависят от настенного fallback.
2. `expected_wake_interval_s` — выведенный выше промежуток бодрствования, не 3600.
3. Дневное обучение колонии не меняет `stable_fingerprint`. Сон через `Agent.sleep` меняет.
4. Посев привычек, применение генома и загрузка колонии идут под `initializing()`.
5. `pytest` по `Demo/` проходит с `NOWA_STRICT_LEARNING=1` и без него, без `WakingLearningError` из колонии.

