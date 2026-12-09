# Issue #25 (K08) — разрешение pending-предложений при освобождении цели; проверка предусловий и кулдаун для blocked

English: [issue-25-social-offers.en.md](issue-25-social-offers.en.md)

Ветка `fix/issue-25-social-offers`. База: `a28feb6` (`main`). Закрывает [issue #25](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/25). Результаты: [отчёт QA](../qa/issue-25-social-offers.ru.md).

Код (только демо Colony, `src/` не тронут): `Demo/Colony chinchillas/src/colony_agent.py`. Тесты: `Demo/Colony chinchillas/tests/test_issue_25_social_offers.py` (новый), `Demo/Colony chinchillas/tests/test_social.py`, `Demo/Colony chinchillas/tests/test_reproduction.py`.

---

## 1. Проблема

Два дефекта в обработке социальных предложений в `Demo/Colony chinchillas/src/colony_agent.py`:

1. **На `pending_offer` никто никогда не отвечал.** Если `target_agent.receive_social_offer(offer)` заставал цель в эксклюзивном действии (`_current_action_is_exclusive()`), метод возвращал `None` (кроме `"mount_display"`, возвращавшего `"busy"` со штрафом отказа к `affinity`). `send_social_offer` сохранял `PendingOffer(offer_type, target_agent.agent_id, self.sim_time)`, но ни один участок кода не доставлял отложенное предложение после освобождения цели. Любой `PendingOffer` неизбежно истекал через `OFFER_TIMEOUT_S` (`10.0` с) в `_check_offer_timeout`, добавляя фрустрацию `"offer_timeout"` и негативный эпизод `"timeout"` (`-0.1`).
2. **Заблокированное ухаживание пропускало кулдаун и засчитывало самоблокировку как отказ.** `_choose_social_offer` выбирал `"mount_display"` без проверки `_can_initiate_offer("mount_display", candidate)` (не проверялись пороги энергии и стресса самца, `resource_blocks_reproduction` и `candidate._is_receptive()`, который равен `False`, пока самка занята эксклюзивным действием вроде `allogroom` или имеет `stress >= 0.82`). В `send_social_offer` провал `_can_initiate_offer` возвращал `SocialResponse(False, self.agent_id, "blocked")` *до* вызова `_activate_cooldown(offer_type)` и передавал ответ в `_handle_social_outcome`, который начислял фрустрацию `"social_reject"`, вычитал `0.02` из `known.affinity` и записывал эпизод `"rejected"` (`-0.05`). Без кулдауна самец повторял попытку каждый тик (`19` тиков снижали `affinity` с `0.50` до `0.12`).

---

## 2. Решение

### 2.1 Ответ на `pending_offer` при освобождении цели

- Метод `ChinchillaAgent._resolve_pending_offer(self) -> bool` вызывается в начале `_social_step()` (после `_interpret_action`, чтобы принятое эксклюзивное предложение корректно выставляло `current_action`, и до фильтра по текущему действию бодрствования, чтобы уже отправленное предложение получало ответ, даже если отправитель переключился на `"explore"` или `"rest"`):
  - если `self.pending_offer` равен `None`, возвращает `False`;
  - если отправитель или цель мертвы (или цель отсутствует), очищает `self.pending_offer = None` и возвращает `True` (`_apply_mortality` также очищает `self.pending_offer = None` при смерти);
  - пока любой из участников занят эксклюзивным действием (`_current_action_is_exclusive()`), отправитель спит (для предложений кроме `"sleep_together"`) или животные не находятся в одной либо соседней зоне, оставляет `self.pending_offer` ожидать и возвращает `True` (если раньше истечёт `OFFER_TIMEOUT_S`, `_check_offer_timeout` зафиксирует таймаут как прежде);
  - как только оба участника свободны, бодрствуют и находятся в одной или соседней зоне, очищает `self.pending_offer`; если `self._can_initiate_offer(pending.offer_type, target)` по-прежнему выполняется, повторно доставляет `SocialOffer` в `target.receive_social_offer` и передаёт полученный `SocialResponse` в `_handle_social_outcome`.
- `receive_social_offer` при `self._current_action_is_exclusive()` единообразно возвращает `None` для всех типов предложений (включая `"mount_display"`), ставя предложение в очередь `PendingOffer` вместо немедленного штрафа отказа.

### 2.2 Проверка предусловий до выбора, кулдаун на каждую попытку и отсутствие штрафа за `"blocked"`

- **`_choose_social_offer`:** каждая ветка выбора (`sniff_greet`, `mount_display`, `allogroom`, `play_invite`, `share_knowledge`) проверяет `self._can_initiate_offer(offer_type, candidate)` (и `self._is_offer_available(offer_type)`) перед возвратом кандидата. Пока самка в эструсе занята эксклюзивным действием (`_is_receptive() == False`) или у самца недостаточно энергии, `_choose_social_offer` пропускает `"mount_display"` вместо спама заблокированными попытками.
- **`send_social_offer`:** запускает `self._activate_cooldown(offer_type)` при каждой попытке (включая `"blocked"`). При `not self._can_initiate_offer(offer_type, target_agent)` сбрасывает `_current_mate_id` для `"mount_display"` и возвращает `SocialResponse(False, self.agent_id, "blocked")` без вызова `_handle_social_outcome`.
- **`_handle_social_outcome`:** дополнительно игнорирует `response.reason == "blocked"`, чтобы самоблокировка никогда не вызывала фрустрацию `"social_reject"`, падение `affinity` или запись эпизода `"rejected"`.

---

## 3. Что остаётся без изменений

- Ядро `src/` не затронуто (diff `0`).
- Сериализация `PendingOffer` в `ColonyStorage`, `OFFER_TIMEOUT_S` (`10.0` с) и значения `OFFER_COOLDOWNS` не меняются.
- Реальные отказы цели из `target_agent.receive_social_offer` (`"sleeping"`, `"low_affinity"`, `"too_stressed"`, `"kin"`, `"not_in_heat"`, `"insufficient_affinity"`, `"pregnant"`, `"resource_stress"` и др.) по-прежнему обрабатываются через `_handle_social_outcome`.
- Если цель остаётся занятой дольше `OFFER_TIMEOUT_S` (`10.0` с), по-прежнему фиксируются фрустрация `"offer_timeout"` и эпизод `"timeout"` (`test_tc11`).

---

## 4. Тесты

`Demo/Colony chinchillas/tests/test_issue_25_social_offers.py` (`9` тестовых прогонов):

- `test_pending_offer_resolves_when_busy_target_becomes_free[False/True]` — отложенный `allogroom` принимается после завершения `2.5` с эксклюзивного действия цели (`< 10` с), повышая `affinity` без `"offer_timeout"`;
- `test_female_busy_in_allogroom_keeps_male_affinity_and_mates_when_free[False/True]` — за `18` с занятости самки в эструсе (`allogroom`) самец не спамит заблокированным ухаживанием, сохраняет `affinity` (`>= 0.49` против `0.12` ранее) и успешно спаривается сразу после её освобождения;
- `test_pending_offer_times_out_when_target_stays_busy_past_timeout` — при занятости цели дольше `OFFER_TIMEOUT_S` сохраняются `"offer_timeout"` и эпизод `"timeout"`;
- `test_pending_offer_drops_cleanly_on_death_or_lost_sender_precondition` — потеря предусловия отправителя или смерть цели снимает `pending_offer` без ложного отказа и таймаута;
- `test_choose_social_offer_checks_preconditions_and_preserves_affinity_over_19_ticks` — воспроизведение кейса аудита на `19` тиках (`affinity = 0.50` остаётся `0.50`, `0` эпизодов `rejected`), плюс проверки высокого стресса самки и нехватки корма;
- `test_direct_blocked_offer_starts_cooldown_without_rejection_penalty` — прямой вызов `send_social_offer` при блокировке включает кулдаун `45.0` с и не меняет `affinity`, `frustration_events` и `interaction_history` (у взрослого самца с низкой энергией и у подростка);
- `test_extended_1800s_adult_colony_resolves_pending_offers_without_blocked_rejections` — `1800` с (`30` мин) взрослой колонии (`6` половозрелых основателей, `action_hold=True`) с `0` отказов по `blocked`, `0` смертей, рождениями `>= 1` и разрешёнными `pending_offer >= 1`.
