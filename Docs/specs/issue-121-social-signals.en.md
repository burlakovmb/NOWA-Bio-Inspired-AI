# Issue #121 — social signals through the animal's own perception

Russian: [issue-121-social-signals.ru.md](issue-121-social-signals.ru.md)

Branch `team/issue-121-social-signals`. Closes [issue #121](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/121). Builds on the zone horizon ([issue #23](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/23) PR-C3) and alarm calls ([issue-54-affect-simulated-time.en.md](issue-54-affect-simulated-time.en.md)).

Code (Colony demo only): `Demo/Colony chinchillas/src/colony_agent.py`, `zone_snapshot.py`, `simulation_runner.py`, `colony_storage.py`. Tests: `Demo/Colony chinchillas/tests/test_issue_121_social_signals.py`. **`src/` is unchanged.**

---

## 1. Omniscient known animals (#23)

`_perception_candidates` no longer adds a known animal that stands outside `_perception_horizon()`. The fallback scan without a snapshot uses the same horizon. A known animal past the horizon stays in `self.knowledge` (`last_seen_position`, hearsay) and is updated only when the animal sees it again inside the horizon or receives a physical signal inside that signal's range.

The perception category `"distant"` is no longer produced by `_perceive`.

---

## 2. Contact / greeting call

**Biology.** Chinchillas use short contact calls to keep group contact and recognise companions.

**Emission.** An awake animal that is not giving an alarm and whose stress is at most `CONTACT_CALL_STRESS_MAX` (0.60) opens a bout with a new `event_id`. The bout stays audible for `CONTACT_CALL_AUDIBLE_S` (2 s) and then waits `CONTACT_CALL_REFRACTORY_S` (8 s). All clocks are `sim_time`. `ZoneSnapshot.contact_call_event` records the bout at the start of the tick, the same way as `alarm_event`.

**Range.** Own zone plus the neighbour horizon of `_perception_horizon()`, including `dr_perception_radius_factor` (PR-C3). A call past that horizon is not heard.

**Perception.** `_perceive_contact_calls` / `_audible_contact_calls`, keyed by `event_id`. Sleep attenuates the impulse by `CONTACT_CALL_SLEEP_HEARING_GAIN` (0.35). A known caller is stronger than a stranger; familiarity scales the impulse; a bonded neighbour other than the caller applies the same social buffer as an alarm (`_alarm_social_buffer`).

**No double count.** One contact-call bout (`event_id`) applies the soothing affect impulse exactly once per listener (`_contact_heard[sender_id] == event_id`), regardless of how many ticks the bout stays audible. Direct sight (`perceived_others`) does not apply a soothing impulse. Scent marks apply a zero direct affect impulse, so a scent mark + chirp + sight never stack several soothing impulses. If `sender_id` is already among this tick's direct `perceived_others`, do not overwrite the fresher knowledge from direct sight and do not duplicate the `perceived_others` entry, but do apply the one-time mild soothing chirp impulse (scaled by familiarity, social buffer, and `CONTACT_CALL_SLEEP_HEARING_GAIN` while asleep). If this tick the listener already received a soothing impulse from this same `sender_id` or this `event_id`, do not apply it a second time. Knowledge of a known sender (`last_seen_position`, `last_seen_time = sim_time`) is updated from the chirp only when direct sight this tick did not already refresh it.

**Effect.** A mild soothing impulse: small negative stress and a small positive valence. Saved as optional `runtime.contact_call`.

---

## 3. Zone scent marks

**Biology.** Chinchillas leave olfactory marks in visited zones. The mark fades, so a companion can sense recent presence without seeing the sender.

**Storage.** `SimulationRunner.scent_marks`, copied into `ZoneSnapshot` at the start of the tick. Without a snapshot the listener reads the shared list or each animal's `_last_scent_mark`. An awake animal refreshes its mark in `self.position` on a `sim_time` cooldown (`SCENT_MARK_REFRACTORY_S`).

**Decay.** Current strength is `strength * 0.5 ** ((sim_time - created_at) / SCENT_HALF_LIFE_S)` with half-life 60 s. Marks below `SCENT_MIN_STRENGTH` (0.10) are dropped.

**Range.** Own zone only (radius 0). `dr_perception_radius_factor` does not carry a mark into a neighbour zone.

**Perception.** Other animals' marks in the current zone, above the floor. Sleeping animals do not smell. **No affect impulse.** A mark updates knowledge of recent presence when it is newer than `last_seen_time` and does not overwrite a fresher direct sighting. Heard marks are listed on `perceived_scent_marks` and add a small `_social_policy_bias`.

Saved as optional colony-level `scent_marks`. Missing or malformed entries, including `strength <= 0`, are dropped on load. `schema_version` stays 1.

---

## 4. Compatibility

Old saves without `runtime.contact_call` or `scent_marks` load with defaults. New fields are type-checked on load the same way as `alarm`. Determinism stays on the colony seed and each animal's `rng_seed`; iteration order is colony order, not a hash `set`.
