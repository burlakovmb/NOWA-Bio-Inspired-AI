# QA — issue #148: deliberative mode, sleep semantic expectation, and salience

Russian: [issue-148-deliberative.ru.md](issue-148-deliberative.ru.md). Spec: [issue-148-deliberative.en.md](../specs/issue-148-deliberative.en.md). Issue: [#148](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/148). PR: [#163](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163).

Current round-2 HEAD: `2948adeb940a94cda6f46a40a2c6a2e6f1b55afc`. Round 1 below is kept without content edits.

## Round 2

HEAD: `2948adeb940a94cda6f46a40a2c6a2e6f1b55afc`. The commit closes the two round-1 MAJOR defects: the first lost-reliability fallback, and persistence of `SleepManager._rng` as `sleep_rng`.

### Verdict

**PASS**

A first lost or unknown reliability reading scores `0.0` and stays `DELIBERATIVE`. `HABITUAL` hysteresis with a previous reliability of `0.80` still holds. After the reading is restored, habit is reachable again. Save/load of an open night continues the same Q, night snapshot, and `sleep_rng`. An old checkpoint without `sleep_rng` loads and keeps the live generator. Repeated save/load is idempotent. `2948ade` does not write stable parameters while awake. Golden fixtures did not change in `2948ade`.

### Coverage

- scenarios: 38 passed / 0 failed / 0 not run
- targeted pytest on HEAD: `tests/test_issue_148_semantic_sleep.py`, `tests/test_issue_148_deliberative.py`, `tests/test_issue_117_load_agent_genome.py`, `tests/test_issue_125_agency.py`, `tests/test_semantic_action_consolidation.py`, `tests/test_sleep_replay_storage.py`, `tests/test_agent_lifetime_save_load.py`, `tests/test_issue_87_save_agent_components.py`, `tests/test_save_load_affect.py`, `tests/test_value_layer_storage.py`, `tests/test_chains_save_load.py` — **108 passed** in 783.44 s
- remaining core storage tests: `tests/test_semantic_emotions_storage.py`, `tests/test_stability_monitoring_storage.py`, `tests/test_emotional_expectations_storage.py`, `tests/test_emotional_memory_narratives_storage.py`, `tests/test_emotional_regulation_storage.py`, `tests/test_affective_space_storage.py`, `tests/test_conflict_arbitration_storage.py` — **8 passed** in 0.28 s
- full suite: CI pytest on `2948ade` is green, [job 163568815727](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/52839327404/job/163568815727). The full local suite was not repeated.

Independent round-2 scenarios (beyond pytest):

| Area | Result |
| --- | --- |
| First lost `get_action_metadata` reading → `policy_reliability = 0.0`, `DELIBERATIVE` | pass |
| Lost reading with previous `0.80` / `HABITUAL` keeps hysteresis | pass |
| Lost reading with previous `0.10` stays `DELIBERATIVE` | pass |
| Second lost reading keeps `0.0` / `DELIBERATIVE` | pass |
| After the first lost reading, a restored unread value is again `0.0` / `DELIBERATIVE` | pass |
| First lost sleep-causality reading → `0.0` / `DELIBERATIVE` | pass |
| After sleep, habit reaches `HABITUAL` again; a lost reading keeps previous reliability `0.4383`; after metadata restore, 12 steps stay `HABITUAL` | pass |
| Thresholds `0.55 / 0.05 / 0.35`, SAC `0.6 / 0.5`, gate temperature `0.35` | pass |
| Open night: save/load then `deep_sleep(cycles=3)` gives bitwise equal Q, semantic memory, and `sleep_rng` | pass |
| Same continuation through `Agent.sleep(cycles=3)` | pass |
| Save/load before any sleep, then `Agent.sleep(cycles=3)`, Q match | pass |
| Night-2 snapshot (4 keys) survives save/load; continuation Q matches | pass |
| Old checkpoint without `sleep_rng` loads; the live generator is unchanged | pass |
| Two save/load cycles: `sleep_rng` and Q stay stable; night continuation matches | pass |
| `save_agent(..., agent=)` writes `sleep_rng` | pass |
| Corrupt `sleep_rng` does not crash load with `NOWA_STRICT_ERRORS=0` | pass |
| Closed `Agent.sleep()` releases `_sleep_expectation_variance` | pass |
| A waking step and the first lost reading do not change `stable_fingerprint` | pass |
| Imagination genes `0.81 / 0.22 / 0.67`, gate temperature, semantic-table round-trip, unknown stability `0.0`, waking semantic-write prohibition | pass |

`git show --stat 2948ade`: `Docs/specs/issue-148-deliberative.{en,ru}.md`, `src/agent.py`, `src/sleep.py` (comment only), `src/storage.py`, `tests/test_issue_148_semantic_sleep.py`. Virtual company golden fixtures did not change in this commit; the last golden change on the branch is `1c30ff6`. `src/decision_arbitrator.py` is unchanged since `8867c78`.

### Defects

Round 2 has no defects. Both round-1 MAJOR defects are closed on `2948ade`.

Defect 1 closure (round-1 scenario): new agent, empty `_last_decision_arbitration_output`, `selector.get_action_metadata` raises, `step(..., decision_only=True)` with `NOWA_STRICT_ERRORS=0`. Actual: `policy_reliability = 0.0`, `decision_mode = DELIBERATIVE`, `global_uncertainty = 0.0`. Fallback in `src/agent.py`: `_last_decision_arbitration_output.get("policy_reliability", 0.0)`.

Defect 2 closure (round-1 scenario): 16 steps, `sleep_cycle()`, `save_agent` / `load_agent`, `deep_sleep(cycles=3)`. Actual: `sleep_rng` matches after load; continued Q matches bitwise, for example `0.012097375118804416 / 0.0021591747404072666 / 0.024304200238736525` on both paths.

### Observations outside the two closed defects

These places predate `2948ade` and are not the lost-reliability reading path. They are not scored as round-2 defects.

1. An exception inside `arbitrate(...)` on the first step with an empty `_last_decision_arbitration_output` and `NOWA_STRICT_ERRORS=0`: `policy_reliability = 1.0`, `decision_mode = HABITUAL`. The handler copies only keys from the previous output; then `decision_output.get("policy_reliability", 1.0)` and default `decision_mode` `HABITUAL` apply (`src/agent.py`). The handler comment says the habits decide. With `NOWA_STRICT_ERRORS=1` the exception is raised. The `reliability_lost` path no longer uses this `1.0` fallback.
2. After a `DELIBERATIVE` life with reliability `0.0`, the same `arbitrate` exception keeps reliability `0.0`, but the mode becomes `HABITUAL` because the handler does not copy `decision_mode`.
3. A disabled `DecisionArbitrator` still returns `policy_reliability = 1.0`. The arbitrator file was not changed.
4. `ActionSelector.get_action_metadata` scores missing stability as `0.0`. The `1.0` fallback in `apply_decision_modulation` is score modulation in `DELIBERATIVE`, not `policy_reliability`.

Bench world `second`, seed 0, day 8 from round 1 was not re-run: `2948ade` does not change the uninterrupted life path without a lost reading and without save/load. There is no basis to call forage notably worse.

### Recommendations

- Keep the new unit tests `test_first_lost_reliability_is_not_scored_as_one` and `test_save_load_open_night_continues_the_same_q`.
- If the owner wants to close the residual `1.0` fallback on an arbitration exception, that is a separate decision: the path predates this PR and is not the lost-reading defect.

### Questions / blockers

- Whether this PR should align the `arbitrate` exception fallback with the invariant “unknown reliability is not 1”, or keep the older “habits decide” rule on an arbitration error. Measured behaviour is recorded above.

### Release readiness

**Yes.** The two round-1 MAJOR defects are closed, targeted tests and CI on `2948ade` are green, and save/load plus hysteresis regressions are not visible. The residual `1.0` fallback on an arbitration exception is older error-path behaviour, not a `2948ade` regression.

---

## Round 1

HEAD: `4ad63878674a0eb2ef41471c40510b25ff42736b`.

## Verdict

**FAIL**

The four bug fixes, sleep `semantic_expectation_memory`, salience on the semantic growth term, waking-write prohibition, `AgentStorage` round-trip of the new table, unchanged arbitration / SAC thresholds, and the owner-approved thalamic-gate temperature change hold on HEAD `4ad6387`. Direct `sleep_cycle` followed by `deep_sleep` matches uninterrupted `Agent.sleep()` Q. After `save_agent` / `load_agent` the night-onset Q snapshot is restored, but the continued night does **not** reproduce the same Q updates, because `SleepManager._rng` is not in the checkpoint. The spec requires that continuation, including after save/load, to keep the same Q updates.

## Coverage

- scenarios: 36 passed / 2 failed / 0 not run
- targeted pytest on HEAD: `tests/test_issue_148_semantic_sleep.py`, `tests/test_issue_148_deliberative.py`, `tests/test_issue_117_load_agent_genome.py`, `tests/test_issue_125_agency.py`, `tests/test_semantic_action_consolidation.py` — **89 passed** in 705.42 s
- full suite: CI pytest on `4ad6387` is green, [job 163430458668](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/52798745402/job/163430458668), **4227 passed, 27 skipped**, 45 min 34 s. The full local suite was not repeated.

## What was checked

Requirements: [implementation spec](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163#issuecomment-8184633100), [addendum](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163#issuecomment-8185440555), [decision record](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163#issuecomment-8118340333), and the branch spec pair.

| Area | Result |
| --- | --- |
| Imagination genes survive the first `DELIBERATIVE` step; `agent.imagination_*` read and write `imagination_engine`; save/load keeps `0.81 / 0.22 / 0.67` | pass |
| `reliability_lost` keeps the pre-`arbitrate` mode when a previous `HABITUAL` output exists | pass |
| `_rescore_replay_expectations` writes decreases and shock after a high episode stamp | pass |
| First stable write reads `_get_expectation_profile`, not `_waking_expectation_profiles` | pass |
| Semantic table keyed by `action_id`; cap `2` across `sleep(cycles=3)`; shock penalty `0.40` with half-stability cap; later positive replay does not lift the hold | pass |
| Salience `0.5–2.0` only on semantic growth; `reward <= 0` uses `0.5`; episodic memory ignores salience | pass |
| Waking does not write semantic memory; `stable_fingerprint` includes the table; waking semantic write raises `WakingLearningError` | pass |
| `AgentStorage` whitelist restores `semantic_expectation_memory` and salience / shock parameters; old checkpoint without the table loads as empty | pass |
| Three strong repeats plus `sleep(cycles=3)` do not consolidate; one semantic update leaves stability `0.0` | pass |
| Direct `sleep_cycle` then `deep_sleep(cycles=3)` Q equals uninterrupted `Agent.sleep(cycles=3)` | pass |
| Closed `Agent.sleep()` releases `_sleep_expectation_variance`; night 2 snapshots the variance present at that onset | pass |
| Non-empty night-2 snapshot survives `save_agent` / `load_agent` | pass |
| `DELIBERATIVE` keeps `thalamic_gate.base_temperature` `0.35` while `policy_temperature` is `0.6`; a host-set `0.77` stays | pass |
| Old checkpoint with live gate `1.85` loads as constructor `0.35` (`thalamic_gate` is not in `AgentStorage`) | pass, not a checkpoint defect |
| Thresholds `0.55 / 0.05 / 0.35` and SAC `0.6 / 0.5`; `src/decision_arbitrator.py` unchanged since `8867c78`; unknown stability gives reliability `0.0` | pass |
| Context-inconsistent `+0.8 / -0.5` stays unconsolidated and `DELIBERATIVE`; devaluation returns `DELIBERATIVE` | pass |
| `life(..., daily=False)` keeps the old keys; `daily=True` fills six `calm_days`; `calm_days[1]` is the second day; CLI `life --seeds 0` still runs | pass |
| Approved test change in `test_an_act_that_turned_bad_is_given_up_by_an_agent_that_chooses`: frozen clock, strict day-2 win, per-seed calm tolerance `-0.005`, positive mean delta | pass, not scored as a product defect |
| Spec / API `.en.md` + `.ru.md` pairs mention semantic memory, salience, and gate temperature | pass |

## Defects

### [MAJOR] Save/load of an open night does not continue with the same Q updates

- **Steps**: 1) Build a seeded agent, 16 waking steps, `sleep_cycle()`. 2) Record Q. 3) `save_agent` / `load_agent`. 4) `deep_sleep(cycles=3)` or `Agent.sleep(cycles=3)`. 5) Compare Q with the same continuation and no save.
- **Expected**: the spec says a later `deep_sleep`, including after `save_agent` / `load_agent`, keeps the night-onset snapshot so the night continues with the same Q updates as uninterrupted sleep.
- **Actual**: Q after the cycle matches. The snapshot is restored (`{}` on night 1, four keys on night 2). After resume, Q differs, for example `0.01736 / 0.00333 / 0.01310` uninterrupted versus `0.02490 / 0.00653 / 0.00189` after load. `SleepManager._rng` after load is a fresh generator (`2147483648, ...` versus `3759464555, ...`). Restoring `_rng` by hand makes the resumed Q match exactly. `src/storage.py` does not save sleep `_rng`. A save/load before any sleep, then `Agent.sleep(cycles=3)`, also diverges from uninterrupted sleep.
- **Where**: `src/storage.py` (`save_agent` / `load_agent` sleep block); `src/sleep.py` (`_rng` replay sampling); spec bug fix 3.
- **Severity**: major

### [MAJOR] First lost reliability reading is scored as `1.0` and `HABITUAL`

- **Steps**: 1) New agent, empty `_last_decision_arbitration_output`. 2) Make `selector.get_action_metadata` raise. 3) `step(..., decision_only=True)` with `NOWA_STRICT_ERRORS=0`.
- **Expected**: a lost reading keeps the last reliability and is not scored as reliability `1`. Unknown / unread stability is not a fully reliable habit. The comment next to the fallback says the same.
- **Actual**: `policy_reliability = 1.0`, `decision_mode = HABITUAL`, `global_uncertainty = 0.0`. The fallback is `_last_decision_arbitration_output.get("policy_reliability", 1.0)`. When a previous output with reliability `0.80` and mode `HABITUAL` exists, hysteresis keeps `HABITUAL` and reliability `0.80`.
- **Where**: `src/agent.py`, `reliability_lost` branch. The `1.0` default predates `5c7181a`; the hysteresis restore in that commit does not cover the empty first output.
- **Severity**: major

## Side observation: bench world `second`, seed 0, day 8

`tools/bench_issue_125.py` `life`, world `second`, seed 0, `learn_by_agency=False`. Mean forage share by day, 0-based days 0–8:

`0.435, 0.627, 0.625, 0.488, 0.080, 0.040, 0.002, 0.310, 0.000`

Day index 7 (the 8th day) is `0.310`; day index 8 is `0.000`. Gate temperature stayed `0.35` on every day. All 40 choices of every day were `DELIBERATIVE`. With `learn_by_agency=True` the same day-8 share is `0.025`.

This is a one-seed, one-day return toward harmful foraging after the owner-approved removal of the arbitration temperature write, then recovery on the next day. The core stays in deliberation and keeps the gate's own temperature. It is acceptable behaviour for this change, not a release blocker.

## Old checkpoints and gate temperature

Before `1c30ff6`, `DELIBERATIVE` wrote arbitration `policy_temperature` onto `thalamic_gate.base_temperature`. `AgentStorage` does not persist the gate. A load builds a new gate at `0.35`. An in-memory process that already received the old write would keep the raised temperature until restart; a checkpoint does not carry it. That is not a load defect.

## Approved test-only commits

`e119d50` and `4ad6387` change only the issue #125 life test and add optional `daily=False` to `tools/bench_issue_125.py::life`. Default `daily=False` leaves previous callers unchanged. `calm_days[0]` is `0.0` because calm counting starts on day index 1; `calm_days[1]` is the second day. These commits are treated as approved and were checked for correctness and backward compatibility only.

## Documentation

The previous QA pair described HEAD `8867c78` and is replaced by this report. Spec and API pairs are aligned on semantic memory, salience, and gate temperature.

## Recommendations

- Persist `SleepManager._rng` (and any other sleep sampler state required for replay) in `AgentStorage`, then add a save/load continuation test that asserts equal Q without a manual RNG restore.
- On `reliability_lost` with no previous `policy_reliability`, do not default to `1.0`. Score unread reliability as `0` or keep `DELIBERATIVE`.
- Add a unit test for the first-step lost reading, and a test that `save_agent` / `load_agent` mid-night continues Q when the sleep RNG is part of the contract.
- Keep the existing semantic-sleep tests; they already cover the four bug fixes, the cap, shock, salience, waking prohibition, and `AgentStorage` semantic round-trip.

## Questions / blockers

- Whether unsaved sleep RNG is accepted as a pre-existing persistence limit, or whether the spec sentence “same Q updates” after save/load is binding for this PR. Measured behaviour: snapshot restore works; Q continuation after the official load path does not, unless `_rng` is restored outside `AgentStorage`.

## Release readiness

**No.** Targeted tests and CI are green, and the core deliberative / semantic-sleep behaviour matches the spec except the two major defects above. Merge should wait for a decision on sleep-RNG persistence and the first-step reliability fallback.
