# Issue #25 (K08) — resolve pending social offers when free; gate and cool down blocked offers

Russian: [issue-25-social-offers.ru.md](issue-25-social-offers.ru.md)

Branch `fix/issue-25-social-offers`. Baseline: `a28feb6` (`main`). Closes [issue #25](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/25). Results: [QA report](../qa/issue-25-social-offers.en.md).

Code (Colony demo only, `src/` untouched): `Demo/Colony chinchillas/src/colony_agent.py`. Tests: `Demo/Colony chinchillas/tests/test_issue_25_social_offers.py` (new), `Demo/Colony chinchillas/tests/test_social.py`, `Demo/Colony chinchillas/tests/test_reproduction.py`.

---

## 1. Problem

Two defects in the social-offer flow of `Demo/Colony chinchillas/src/colony_agent.py`:

1. **Pending offers were never answered.** When `target_agent.receive_social_offer(offer)` met an active exclusive action (`_current_action_is_exclusive()`), it returned `None` (except `"mount_display"`, which returned `"busy"` and penalized affinity as a rejection). `send_social_offer` stored `PendingOffer(offer_type, target_agent.agent_id, self.sim_time)`, but no code ever delivered the queued offer once the target became free. Every `PendingOffer` inevitably expired after `OFFER_TIMEOUT_S` (`10.0` s) in `_check_offer_timeout`, adding `"offer_timeout"` frustration and recording a negative `"timeout"` episode (`-0.1`).
2. **Blocked courtship skipped the cooldown and counted self-blocking as rejection.** `_choose_social_offer` selected `"mount_display"` without checking `_can_initiate_offer("mount_display", candidate)` (missing the male's energy and stress gates, `resource_blocks_reproduction`, and `candidate._is_receptive()`, which is `False` while the female is in an exclusive action such as `allogroom` or has `stress >= 0.82`). Inside `send_social_offer`, failing `_can_initiate_offer` returned `SocialResponse(False, self.agent_id, "blocked")` *before* `_activate_cooldown(offer_type)` and passed that response to `_handle_social_outcome`, which applied `"social_reject"` frustration, subtracted `0.02` from `known.affinity`, and recorded a `"rejected"` episode (`-0.05`). With no cooldown set, the male retried on every tick (`19` ticks reduced `affinity` from `0.50` to `0.12`).

---

## 2. Solution

### 2.1 Answering `pending_offer` when the target becomes free

- `ChinchillaAgent._resolve_pending_offer(self) -> bool` runs at the start of `_social_step()` (after `_interpret_action` so an accepted exclusive offer sets `current_action` cleanly, and before the waking-action filter so an already-queued offer is still answered if the sender's current action switched to `"explore"` or `"rest"`):
  - if `self.pending_offer` is `None`, returns `False`;
  - if the sender or target is dead (or missing), clears `self.pending_offer = None` and returns `True` (`_apply_mortality` also clears `self.pending_offer = None` on death);
  - while either animal is in an exclusive action (`_current_action_is_exclusive()`), the sender is sleeping (for offers other than `"sleep_together"`), or the two animals are not in the same or an adjacent zone, keeps `self.pending_offer` waiting and returns `True` (if `OFFER_TIMEOUT_S` elapses first, `_check_offer_timeout` times it out as before);
  - once both animals are free, awake, and in the same or an adjacent zone, clears `self.pending_offer`; if `self._can_initiate_offer(pending.offer_type, target)` still holds, delivers `SocialOffer` to `target.receive_social_offer` and processes the returned `SocialResponse` via `_handle_social_outcome`.
- `receive_social_offer` returns `None` uniformly for all offer types (including `"mount_display"`) while `self._current_action_is_exclusive()` is `True`, queuing a `PendingOffer` instead of immediately penalizing `"mount_display"` as a rejection.

### 2.2 Precondition gating, cooldown on every attempt, and non-rejection on `"blocked"`

- **`_choose_social_offer`:** every offer branch (`sniff_greet`, `mount_display`, `allogroom`, `play_invite`, `share_knowledge`) checks `self._can_initiate_offer(offer_type, candidate)` (and `self._is_offer_available(offer_type)`) before returning a candidate. When a female in estrus is busy in an exclusive action (`_is_receptive() == False`) or the male lacks energy, `_choose_social_offer` skips `"mount_display"` instead of spamming blocked attempts.
- **`send_social_offer`:** calls `self._activate_cooldown(offer_type)` at entry on every attempt (including `"blocked"`). When `not self._can_initiate_offer(offer_type, target_agent)`, clears `_current_mate_id` for `"mount_display"` and returns `SocialResponse(False, self.agent_id, "blocked")` without calling `_handle_social_outcome`.
- **`_handle_social_outcome`:** defensively ignores `response.reason == "blocked"` so self-blocking never triggers `"social_reject"` frustration, affinity loss, or a `"rejected"` episode.

---

## 3. What stays unchanged

- Core `src/` is untouched (`0` diff).
- `PendingOffer` serialization in `ColonyStorage`, `OFFER_TIMEOUT_S` (`10.0` s), and `OFFER_COOLDOWNS` values are unchanged.
- Real rejections returned by `target_agent.receive_social_offer` (`"sleeping"`, `"low_affinity"`, `"too_stressed"`, `"kin"`, `"not_in_heat"`, `"insufficient_affinity"`, `"pregnant"`, `"resource_stress"`, etc.) still run `_handle_social_outcome` as before.
- Targets that remain busy for at least `OFFER_TIMEOUT_S` (`10.0` s) still trigger `"offer_timeout"` frustration and a `"timeout"` episode (`test_tc11`).

---

## 4. Tests

`Demo/Colony chinchillas/tests/test_issue_25_social_offers.py` (`9` test cases):

- `test_pending_offer_resolves_when_busy_target_becomes_free[False/True]` — pending `allogroom` resolves as `"accepted"` once a `2.5` s exclusive bout ends (`< 10` s), raising affinity without `"offer_timeout"`;
- `test_female_busy_in_allogroom_keeps_male_affinity_and_mates_when_free[False/True]` — across `18` s while an estrus female is busy in `allogroom`, the male skips blocked courtship, preserves `affinity` (`>= 0.49` vs `0.12` before), and mates as soon as she finishes;
- `test_pending_offer_times_out_when_target_stays_busy_past_timeout` — exclusive bout longer than `OFFER_TIMEOUT_S` still produces `"offer_timeout"` and a `"timeout"` episode;
- `test_pending_offer_drops_cleanly_on_death_or_lost_sender_precondition` — lost sender precondition or target death clears `pending_offer` without false rejection or timeout;
- `test_choose_social_offer_checks_preconditions_and_preserves_affinity_over_19_ticks` — `19`-tick audit reproduction (`affinity = 0.50` stays `0.50`, `0` rejected episodes) plus high-stress female and low-food guards;
- `test_direct_blocked_offer_starts_cooldown_without_rejection_penalty` — direct `send_social_offer` when blocked starts the `45.0` s cooldown and leaves `affinity`, `frustration_events`, and `interaction_history` untouched (both low-energy adult male and juvenile);
- `test_extended_1800s_adult_colony_resolves_pending_offers_without_blocked_rejections` — `1800` s (`30` min) seeded adult colony window (`6` mature founders, `action_hold=True`) confirming `0` blocked rejection outcomes, `0` deaths, births `>= 1`, and resolved pending offers `>= 1`.
