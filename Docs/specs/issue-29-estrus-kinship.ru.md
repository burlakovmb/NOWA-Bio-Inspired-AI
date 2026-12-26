# Issue #29 — Случайная фаза эструса и родство сиблингов/бабушек-дедушек

Закрывает #29. English: [issue-29-estrus-kinship.en.md](issue-29-estrus-kinship.en.md)

Область: только демо **Colony chinchillas** (`Demo/Colony chinchillas/`). Ядро `src/` не менялось.

Граф зон (`sensor_system.py`) и расход энергии от голода/жажды (`config_colony.py`) уже исправлены на `main`. Ступенчатое пополнение ресурсов (`REFILL_DAY_S = 600.0`, `_maybe_refill_resources`) оставлено осознанно как эмуляция кормления хозяином.

---

## 1. Случайная детерминированная фаза эструса

`HeatCycle()` по-прежнему стартует с `_elapsed = 0.0` для ручных юнит-тестов.

Зрелая самка `ChinchillaAgent` создаёт цикл через `_make_initial_heat_cycle()` **после** появления `self._rng`:

- `_elapsed = self._rng.uniform(0.0, cycle.cycle_length_s)`
- `cycle.update(0.0)`, чтобы `phase` и `value` соответствовали `_elapsed`

Тот же helper вызывается при созревании самки в `_age_step` (`heat_cycle is None`). Основательницы с `age=0` в `build_demo_runner` больше не входят в эструс одновременно после `MATURITY_AGE_S`.

Бросок идёт из RNG агента, поэтому фиксированный сид сохраняет детерминизм (#14). `ColonyStorage` уже пишет и восстанавливает `heat_cycle.elapsed`, `phase` и `value`. Сохранения без `elapsed` по-прежнему загружаются (`schema_version=1`).

## 2. Родство шире пары родитель–потомок

При рождении `_create_offspring` двусторонне ставит `relationship_type = "kin"`:

- **Сиблинги / полусиблинги:** живые агенты в `colony` и детёныши, уже лежащие в `pending_offspring_list`, у которых `parents` пересекается по непустому id матери или отца. Существующий `KnownAgent.affinity` сохраняется.
- **Бабушки и дедушки:** непустые id из `mother.parents` и `father.parents`, если агент жив и есть в колонии.

Обход идёт по спискам, без hash-`set`. Существующие kin-gates для `mount_display` (`_choose_social_offer`, `receive_social_offer`, `_can_initiate_offer`) блокируют спаривание с сиблингами, полусиблингами и бабушками/дедушками. `allogroom`, `play` и `sniff_greet` остаются доступны.

## 3. Тесты

`Demo/Colony chinchillas/tests/test_issue_29_estrus_kinship.py`

- Две зрелые основательницы с разными сидами получают разный `_elapsed` в `[0, HEAT_CYCLE_LENGTH_S)` и согласованные `phase`/`value`; один сид повторяет `_elapsed`.
- Две самки при созревании в `_age_step` тоже расходятся по фазе.
- `HeatCycle()` по умолчанию остаётся на `_elapsed == 0.0`.
- Round-trip хранилища сохраняет поля цикла, `parents` и `kin`.
- Полные сиблинги (один помёт и следующий) и полусиблинги двусторонне `kin`; `mount_display` блокируется, `allogroom` — нет.
- Живые бабушки/дедушки двусторонне `kin` и блокируют `mount_display`; мёртвые родственники пропускаются.
