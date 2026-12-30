# QA — issue #148: deliberative mode, sleep semantic expectation, and salience

Russian: [issue-148-deliberative.ru.md](issue-148-deliberative.ru.md). Spec: [issue-148-deliberative.en.md](../specs/issue-148-deliberative.en.md). Issue: [#148](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/148). PR: [#163](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163). HEAD: `4ad63878674a0eb2ef41471c40510b25ff42736b`.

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
