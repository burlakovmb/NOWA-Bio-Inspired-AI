# QA — issue #25 (K08): resolve pending social offers when free; gate and cool down blocked offers

Russian: [issue-25-social-offers.ru.md](issue-25-social-offers.ru.md)

Spec: [issue-25-social-offers.en.md](../specs/issue-25-social-offers.en.md). Branch: `fix/issue-25-social-offers`. Baseline: `a28feb6` (`main`). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/25.

Machine: Windows, Python 3.12.10, pytest 9.2.0 (`SDL_VIDEODRIVER=dummy`, `SDL_AUDIODRIVER=dummy`, `NOWA_STRICT_LEARNING=1` in core tests).

---

## Verdict

**PASS.**

- Pending offers sent to an animal in an exclusive action (`_current_action_is_exclusive()`) are now delivered in `_resolve_pending_offer()` as soon as the target finishes its exclusive bout (before `OFFER_TIMEOUT_S = 10.0` s expires), while targets remaining busy past `10.0` s still trigger `"offer_timeout"`.
- `_choose_social_offer` checks `_can_initiate_offer` (and `_is_offer_available`) before selecting an offer, preventing the per-tick blocked courtship loop (`19` retries that previously dropped `affinity` from `0.50` to `0.12` now make `0` blocked attempts and keep `affinity` at `0.50`).
- Direct calls to `send_social_offer` that fail `_can_initiate_offer` activate the offer cooldown (`OFFER_COOLDOWNS`) and return `SocialResponse(False, self.agent_id, "blocked")` without applying `"social_reject"` frustration, affinity loss, or a `"rejected"` interaction episode.
- Core `src/` is untouched (`git diff main -- src/` is empty).

---

## 1. Test suites

| Suite | Result | Notes |
| --- | --- | --- |
| `Demo/Colony chinchillas/tests` | `341 passed` | `332` on `a28feb6` + `9` new tests in `test_issue_25_social_offers.py` |
| `tests/test_qa_pr36_colony_core.py` + `tests/test_k01_colony_ablation.py` | `25 passed` | Includes `test_social_layer_follows_the_flag` and `test_core_births_keep_generated_names_and_rest_does_not` |

New tests in `Demo/Colony chinchillas/tests/test_issue_25_social_offers.py`:

| Test | Checks |
| --- | --- |
| `test_pending_offer_resolves_when_busy_target_becomes_free[False/True]` | Pending `allogroom` to a target busy for `2.5` s resolves as `"accepted"`, raises affinity, and avoids `"offer_timeout"` |
| `test_female_busy_in_allogroom_keeps_male_affinity_and_mates_when_free[False/True]` | Across `18` s while an estrus female is busy in `allogroom`, male skips blocked courtship, preserves `affinity >= 0.49`, and mates once she frees up |
| `test_pending_offer_times_out_when_target_stays_busy_past_timeout` | Target busy past `OFFER_TIMEOUT_S` (`10.0` s) still produces `"offer_timeout"` and a `"timeout"` episode |
| `test_pending_offer_drops_cleanly_on_death_or_lost_sender_precondition` | Lost sender precondition or target death clears `pending_offer` without false rejection or timeout |
| `test_choose_social_offer_checks_preconditions_and_preserves_affinity_over_19_ticks` | `19`-tick audit reproduction (`0.50` stays `0.50`, `0` rejected episodes) plus high-stress female and low-food guards |
| `test_direct_blocked_offer_starts_cooldown_without_rejection_penalty` | Direct blocked `send_social_offer` starts `45.0` s cooldown without `"social_reject"`, affinity loss, or history entry |
| `test_extended_1800s_adult_colony_resolves_pending_offers_without_blocked_rejections` | `1800` s (`30` min) seeded adult colony (`6` mature founders, `action_hold=True`): `0` blocked rejections, `0` deaths, births `>= 1`, resolved pending offers `>= 1` |

---

## 2. Micro-probes: audit reproduction (`a28feb6` vs branch)

| Probe | Metric | `a28feb6` (`main`) | Branch `fix/issue-25-social-offers` |
| --- | --- | --- | --- |
| Courting male (`affinity = 0.50`, `energy = 0.24`), `19` social steps | `mount_display` attempts / rejected episodes / final `affinity` | `19` / `19` / **`0.12`** | **`0`** / **`0`** / **`0.50`** |
| Direct `male.send_social_offer("mount_display", female)` while blocked | `reason` / cooldown set / frustrations / final `affinity` | `"blocked"` / `False` / `["social_reject"]` / `0.48` | `"blocked"` / **`True`** / **`[]`** / **`0.50`** |
| Pending `allogroom` to target busy for `3.0` s (`< 10.0` s timeout) | Episode outcomes / `"offer_timeout"` count / final `affinity` | `["timeout"]` / `1` / `0.40` | **`["accepted"]`** / **`0`** / **`0.45`** |

---

## 3. Colony dynamics across adulthood (`8 seeds × 10 animals × 30 min`, `--sim-clock`)

Harness: `tools/bench_issue_28_colony.py --sim-clock` (`seeds 1..8`, `10` founders maturing at `900` s followed by `900` s of adult social and reproductive life, one `0.8` stress scare every `60` s, `action_hold=True`).

| Metric (`8` seeds summed or mean ± sd) | `a28feb6` (`main`) | Branch `fix/issue-25-social-offers` |
| --- | ---: | ---: |
| Deaths, total | `0` | `0` |
| Births, total (seeds with births) | `8` (`2` of `8` seeds) | **`19` (`5` of `8` seeds)** |
| Mean stress | `0.0183 ± 0.0031` | `0.0178 ± 0.0029` |
| Food intake | `0.7853 ± 0.0109` | `0.7845 ± 0.0070` |
| `blocked` self-rejections (`outcome:blocked`) | `3` | **`0`** |
| `pending_offer` opened | `117` | `219` |
| `pending_offer` answered when target freed | **`0` (`0.0 %`)** | **`101` (`46.1 %`; `92` accepted, `9` sleeping)** |
| `pending_offer` timed out at `10.0` s | `111` (`+6` open at `1800` s) | `118` (`0` open at `1800` s) |

With `action_hold=True`, exclusive `allogroom` bouts last `10–36` s (median ~`23` s) while `play_invite` / `mount_display` bouts last `3–20` s: pending offers opened within `10` s of the target's bout end now resolve (`46.1 %`), whereas bouts still running more than `10` s later expire via `OFFER_TIMEOUT_S` as designed. Preserving courtship affinity while females finish exclusive social bouts lifts successful reproduction from `2/8` seeds (`8` kits) to `5/8` seeds (`19` kits) with `0` deaths and unchanged colony stress and food economy.
