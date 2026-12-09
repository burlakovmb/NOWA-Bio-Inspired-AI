# QA — issue #25 (K08): разрешение pending-предложений при освобождении цели; проверка предусловий и кулдаун для blocked

English: [issue-25-social-offers.en.md](issue-25-social-offers.en.md)

Спека: [issue-25-social-offers.ru.md](../specs/issue-25-social-offers.ru.md). Ветка: `fix/issue-25-social-offers`. База: `a28feb6` (`main`). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/25.

Окружение: Windows, Python 3.12.10, pytest 9.2.0 (`SDL_VIDEODRIVER=dummy`, `SDL_AUDIODRIVER=dummy`, `NOWA_STRICT_LEARNING=1` в тестах ядра).

---

## Вердикт

**PASS.**

- Отложенные предложения (`pending_offer`), отправленные занятому эксклюзивным действием животному (`_current_action_is_exclusive()`), теперь доставляются в `_resolve_pending_offer()` сразу после освобождения цели (до истечения `OFFER_TIMEOUT_S = 10.0` с); если цель остаётся занятой дольше `10.0` с, по-прежнему срабатывает `"offer_timeout"`.
- `_choose_social_offer` проверяет `_can_initiate_offer` (и `_is_offer_available`) до выбора предложения, устраняя ежетиковый цикл заблокированного ухаживания (`19` повторов, ранее снижавших `affinity` с `0.50` до `0.12`, теперь дают `0` заблокированных попыток и сохраняют `affinity = 0.50`).
- Прямые вызовы `send_social_offer`, не прошедшие `_can_initiate_offer`, запускают кулдаун (`OFFER_COOLDOWNS`) и возвращают `SocialResponse(False, self.agent_id, "blocked")` без фрустрации `"social_reject"`, потери `affinity` и записи эпизода `"rejected"`.
- Ядро `src/` не затронуто (`git diff main -- src/` пуст).

---

## 1. Тестовые наборы

| Набор | Результат | Примечание |
| --- | --- | --- |
| `Demo/Colony chinchillas/tests` | `341 passed` | `332` на `a28feb6` + `9` новых тестов в `test_issue_25_social_offers.py` |
| `tests/test_qa_pr36_colony_core.py` + `tests/test_k01_colony_ablation.py` | `25 passed` | Включая `test_social_layer_follows_the_flag` и `test_core_births_keep_generated_names_and_rest_does_not` |

Новые тесты в `Demo/Colony chinchillas/tests/test_issue_25_social_offers.py`:

| Тест | Проверяет |
| --- | --- |
| `test_pending_offer_resolves_when_busy_target_becomes_free[False/True]` | Отложенный `allogroom` цели, занятой `2.5` с, разрешается как `"accepted"`, повышает `affinity` и не вызывает `"offer_timeout"` |
| `test_female_busy_in_allogroom_keeps_male_affinity_and_mates_when_free[False/True]` | За `18` с занятости самки в эструсе (`allogroom`) самец пропускает заблокированное ухаживание, сохраняет `affinity >= 0.49` и спаривается после её освобождения |
| `test_pending_offer_times_out_when_target_stays_busy_past_timeout` | Занятость цели дольше `OFFER_TIMEOUT_S` (`10.0` с) по-прежнему даёт `"offer_timeout"` и эпизод `"timeout"` |
| `test_pending_offer_drops_cleanly_on_death_or_lost_sender_precondition` | Потеря предусловия отправителя или смерть цели снимает `pending_offer` без ложного отказа и таймаута |
| `test_choose_social_offer_checks_preconditions_and_preserves_affinity_over_19_ticks` | Воспроизведение кейса аудита на `19` тиках (`0.50` остаётся `0.50`, `0` эпизодов `rejected`), плюс проверки высокого стресса самки и нехватки корма |
| `test_direct_blocked_offer_starts_cooldown_without_rejection_penalty` | Прямой заблокированный `send_social_offer` включает кулдаун `45.0` с без `"social_reject"`, потери `affinity` и записи в историю |
| `test_extended_1800s_adult_colony_resolves_pending_offers_without_blocked_rejections` | `1800` с (`30` мин) взрослой колонии (`6` половозрелых основателей, `action_hold=True`): `0` отказов по `blocked`, `0` смертей, рождения `>= 1`, разрешённые `pending_offer >= 1` |

---

## 2. Микрозамеры: проверка кейсов аудита (`a28feb6` против ветки)

| Проверка | Метрика | `a28feb6` (`main`) | Ветка `fix/issue-25-social-offers` |
| --- | --- | --- | --- |
| Ухаживающий самец (`affinity = 0.50`, `energy = 0.24`), `19` социальных шагов | Попыток `mount_display` / эпизодов `rejected` / итоговый `affinity` | `19` / `19` / **`0.12`** | **`0`** / **`0`** / **`0.50`** |
| Прямой вызов `male.send_social_offer("mount_display", female)` при блокировке | `reason` / кулдаун включён / фрустрации / итоговый `affinity` | `"blocked"` / `False` / `["social_reject"]` / `0.48` | `"blocked"` / **`True`** / **`[]`** / **`0.50`** |
| Отложенный `allogroom` цели, занятой `3.0` с (`< 10.0` с таймаута) | Исходы эпизодов / число `"offer_timeout"` / итоговый `affinity` | `["timeout"]` / `1` / `0.40` | **`["accepted"]`** / **`0`** / **`0.45`** |

---

## 3. Динамика колонии с выходом во взрослую фазу (`8 сидов × 10 животных × 30 мин`, `--sim-clock`)

Стенд: `tools/bench_issue_28_colony.py --sim-clock` (`seeds 1..8`, `10` основателей взрослеют на `900` с, затем `900` с взрослой социальной жизни и размножения, каждые `60` с импульс стресса `0.8`, `action_hold=True`).

| Метрика (сумма по `8` сидам или среднее ± sd) | `a28feb6` (`main`) | Ветка `fix/issue-25-social-offers` |
| --- | ---: | ---: |
| Смерти, всего | `0` | `0` |
| Рождения, всего (сидов с потомством) | `8` (`2` из `8` сидов) | **`19` (`5` из `8` сидов)** |
| Средний стресс | `0.0183 ± 0.0031` | `0.0178 ± 0.0029` |
| Потребление корма | `0.7853 ± 0.0109` | `0.7845 ± 0.0070` |
| Ложные отказы при самоблокировке (`outcome:blocked`) | `3` | **`0`** |
| Открыто `pending_offer` | `117` | `219` |
| Разрешено `pending_offer` при освобождении цели | **`0` (`0.0 %`)** | **`101` (`46.1 %`; `92` принято, `9` sleeping)** |
| Истекло `pending_offer` по таймауту `10.0` с | `111` (`+6` открыто на `1800` с) | `118` (`0` открыто на `1800` с) |

При `action_hold=True` эксклюзивные эпизоды `allogroom` длятся `10–36` с (медиана ~`23` с), а `play_invite` / `mount_display` — `3–20` с: предложения, попавшие в последние `10` с чужого эпизода, теперь успешно разрешаются (`46.1 %`), а более долгие ожидания штатно закрываются по `OFFER_TIMEOUT_S`. Сохранение `affinity` у пар, пока самка завершает эксклюзивное социальное действие, повышает долю успешно размножающихся колоний с `2/8` сидов (`8` детёнышей) до `5/8` сидов (`19` детёнышей) при `0` смертей и неизменном уровне стресса и потребления корма.
