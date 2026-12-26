# QA — issue #121, round 2: live contact-call soothing and scent-mark load

Russian: [issue-121-social-signals.ru.md](issue-121-social-signals.ru.md). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/121. Spec: [issue-121-social-signals.en.md](../specs/issue-121-social-signals.en.md). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/156. Branch: `team/issue-121-social-signals`. HEAD at run time: `a0b0c7c` (`a0b0c7c65535df9b951d791ca3d015f2bd4d0b6c`). Round-1 baseline: `4e9195e`. Base: `cec409d` (`origin/main`).

Product code and developer tests were not changed in this pass. No new PR was opened and nothing was merged. CI was not awaited. The full pytest suite was not run locally.

Machine: Python 3.12.3, pytest 9.2.0. Colony probes used `PYTHONPATH="Demo/Colony chinchillas/src:src"`. Independent probes lived under `/tmp` and were not committed.

## Verdict

**PASS.**

Commit `a0b0c7c` closes the three round-1 findings. On the live path `listener._perceive()` (with and without `ZoneSnapshot`) and on `SimulationRunner.tick(0.1)`, a contact call still soothes when the sender is already in `perceived_others` (`d_stress < 0`, `d_valence > 0` against a silent control). The same `event_id` does not apply a second impulse. Sleep gain `0.35`, familiarity and the social buffer work on that live path. Direct sight keeps the fresher knowledge record. A scent mark adds a zero affect impulse; scent + chirp equals one chirp impulse. Load drops `strength: -0.5` and `strength: 0.0`. Core `src/` is unchanged versus `origin/main`.

## Coverage

- scenarios: 18 passed / 0 failed / 3 not run. CI was looked up once and was still running.

| # | Check | Result |
| --- | --- | --- |
| 1 | Diff `4e9195e..HEAD` and `origin/main...HEAD` | Pass. Round-2 files: `colony_agent.py`, `colony_storage.py`, `test_issue_121_social_signals.py`, both specs. Branch vs `origin/main`: 9 files, all under `Demo/Colony chinchillas/` and `Docs/specs/`. `git diff --stat origin/main...HEAD -- src/` is empty |
| 2 | Live `_perceive()` without snapshot, sender visible | Pass. Silent control: `caller` in `perceived_others`, `d_stress = 0`, `d_valence = 0`. Chirp: `d_stress = -0.0105`, `d_valence = +0.007` |
| 3 | Live `_perceive()` with `ZoneSnapshot`, sender visible | Pass. Same deltas as the fallback path |
| 4 | `SimulationRunner.tick(0.1)` against a silent control | Pass. After one tick the chirp listener sees `caller`. Stress `0.08636` vs silent `0.09650`; valence `0.00690` vs silent `0.0` |
| 5 | Same `event_id` on a second live `_perceive()` | Pass. Second `d_stress = 0`, `d_valence = 0` on both paths |
| 6 | Same `event_id` after a runner tick | Pass. `_contact_heard['caller'] == 1`, bout still open; a further `_perceive_contact_calls()` left stress and valence unchanged |
| 7 | Sleep attenuation on live `_perceive()` | Pass. With neighbours silenced, asleep/awake ratio is `0.35` for stress and valence, matching `CONTACT_CALL_SLEEP_HEARING_GAIN`. Sender stays visible to both |
| 8 | Familiarity and social buffer on live `_perceive()` | Pass. Isolated caller: known `d_stress = -0.020475` stronger than stranger `-0.0105`; bonded buffer `-0.012285` weaker than known, still soothing. Both snapshot and fallback |
| 9 | Fresher direct sight is not overwritten | Pass. After sight wrote `floor` / `4.0`, a planted fresher record `house` / `9.0` stayed after `_perceive_contact_calls()` while `caller` remained in `perceived_others` |
| 10 | Scent mark affect | Pass. Live `_perceive()`: scent only `d_stress = 0`, `d_valence = 0`; scent + chirp equals chirp-only (`-0.0105`, `+0.007`) |
| 11 | Developer tests use the live path | Pass. `_live_perceive()` calls `listener._perceive()`. `test_runner_tick_applies_contact_impulse_against_silent_control` calls `SimulationRunner.tick`. No `perceived_others = []` remains in the file |
| 12 | Load drops non-positive scent strength | Pass. `_deserialize_scent_marks` and `load_colony` drop `strength: -0.5` and `strength: 0.0`, keep `0.8`. Developer test `test_load_drops_scent_marks_with_non_positive_strength` passed |
| 13 | Targeted colony tests | Pass. 68 passed in 12.34 s: `test_issue_121_social_signals.py` (14), `test_issue23_perception_horizon.py`, `test_issue_28_zone_matrix.py`, `test_issue_54_alarm.py`, `test_issue_79_contagion.py`, `test_social.py`, `test_knowledge.py`, `test_storage.py`, `test_issue_14_colony_determinism.py` |
| 14 | Import contract | Pass. `python3 tools/depmap.py check`: `import contract: ok` |
| 15 | Specs vs code | Pass. EN/RU specs describe one chirp impulse even when the sender is in view, knowledge update from the chirp only when sight did not refresh it, and drop of `strength <= 0` on load. Neither file uses the wording “open source” |
| 16 | Round-1 critical: live chirp skipped because the sender was seen | Pass. The `if sender_id in seen_ids: continue` skip is gone. Sight still does not apply a soothing impulse of its own |
| 17 | Neighbour perception horizon, alarm, contagion, social, knowledge, storage, colony determinism | Pass. Included in the 68 targeted tests |
| 18 | Independent live-path probes | Pass. Isolated sleep / familiarity / buffer / runner `event_id` probes all held |
| 19 | CI on PR #156, one look, no watch | Recorded. Check `pytest` on `a0b0c7c` was `in_progress` ([run 51910978627](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51910978627)) |
| 20 | Full local pytest | Not run. Left to CI, as instructed |
| 21 | 720 s colony comparison | Not re-run in this QA pass. The PR body records seeds 1–2 |

Targeted tests, exit 0:

```
SDL_VIDEODRIVER=dummy python3 -m pytest -q --no-header "Demo/Colony chinchillas/tests/test_issue_121_social_signals.py" "Demo/Colony chinchillas/tests/test_issue23_perception_horizon.py" "Demo/Colony chinchillas/tests/test_issue_28_zone_matrix.py" "Demo/Colony chinchillas/tests/test_issue_54_alarm.py" "Demo/Colony chinchillas/tests/test_issue_79_contagion.py" "Demo/Colony chinchillas/tests/test_social.py" "Demo/Colony chinchillas/tests/test_knowledge.py" "Demo/Colony chinchillas/tests/test_storage.py" "Demo/Colony chinchillas/tests/test_issue_14_colony_determinism.py"
```

`68 passed in 12.34s`

```
python3 tools/depmap.py check
```

`import contract: ok`

## Defects

None in the product change for the round-2 checklist.

### [MINOR] Sleep and familiarity tests do not silence neighbour bouts
- **Steps**: 1) Build the colony from `test_sleep_gates_contact_call_and_scent` or `test_contact_call_scales_with_familiarity_and_social_buffer`. 2) Call live `_perceive()` without setting `_contact_refractory_until` on the other awake animals. 3) Read `listener._contact_heard`.
- **Expected**: The named caller is the only source of the measured impulse, so the sleep ratio can be compared with `CONTACT_CALL_SLEEP_HEARING_GAIN`.
- **Fact**: `_audible_contact_calls` asks `other._is_emitting_contact_call()`, which calls `_ensure_contact_call()` and can open a neighbour bout. In the unsilenced sleep colony the sleeper heard `caller` and `awake` (`d_stress = -0.00735` instead of `-0.003675`). The committed inequalities still hold. Isolated QA with neighbours silenced measured ratio `0.35`.
- **Where**: `Demo/Colony chinchillas/tests/test_issue_121_social_signals.py`; emission query in `Demo/Colony chinchillas/src/colony_agent.py` (`_is_emitting_contact_call`, same pattern as `_is_emitting_alarm`)
- **Severity**: minor

### [MINOR] Double-count test does not plant a knowledge record that differs from the chirp write
- **Steps**: 1) Read `test_contact_call_does_not_double_count_sight_or_event_id`. 2) Note that after `_perceive()` it expects `last_seen_position == "floor"`, which both sight and a chirp write would store.
- **Expected**: A case where a fresher sight record would be visibly overwritten if the chirp still wrote knowledge.
- **Fact**: The committed test checks that sight refreshed `floor` / `4.0` and that a second tick adds no impulse. Independent QA planted `house` / `9.0` after sight and confirmed the chirp left that record. Product code skips the knowledge write when `sender_id in seen_ids`.
- **Where**: `Demo/Colony chinchillas/tests/test_issue_121_social_signals.py`
- **Severity**: minor

## Recommendations

- Silence neighbour contact bouts in the sleep and familiarity tests, or assert `_contact_heard` keys, so the measured impulse is the named caller only.
- In the double-count test, plant a knowledge record that differs from the chirp write and assert it survives when the sender is in `perceived_others`.
- Keep the full suite on CI. Do not treat the in-progress `pytest` check as a pass.

## Release readiness

Ready with caveats. The three round-1 findings are closed on targeted tests and independent live-path probes. CI on `a0b0c7c` had not finished at the one look, and the full suite was not run locally. Merge is out of scope for this pass.
