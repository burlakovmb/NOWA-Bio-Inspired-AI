# QA — issue #148: waking uncertainty inputs and deliberative mode

Russian: [issue-148-deliberative.ru.md](issue-148-deliberative.ru.md). Issue: [#148](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/148). PR: [#163](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163). Head `618dbb3`, base `main` `d80d2f9`.

## Verdict

**FAIL.** Waking outcomes now fill `last_surprise`, `last_error_likelihood` and selector `td_variance`, and they leave stable Q and `expectation_memory` unchanged. Thresholds are unchanged. The colony path that the issue measured still never enters `DELIBERATIVE`, reliability stays `1.0` because no action is consolidated, and an ordinary seeded life without the constructed reward alternation also never deliberates. CI on this head failed.

The QA exception does not apply: the deliberative path is alive only on a constructed alternation of large rewards (`0.85` / `-0.75`), not in ordinary seeded life.

## Coverage

- scenarios: 16 passed / 8 failed / 0 not run
- targeted local tests on the branch: `tests/test_issue_148_deliberative.py` plus arbitration, value-layer, two-tier, sleep and save/load files, **106 passed**
- the three new tests on `main` `d80d2f9`: **3 failed**
- CI [run 52089835915](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/52089835915): **1 failed, 4141 passed, 27 skipped**. `main` CI on `d80d2f9` ([run 52077557138](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/52077557138)) passed

| # | Scenario | Result |
| --- | --- | --- |
| 1 | New tests fail on `main` and pass on the branch | pass |
| 2 | Thresholds stay `0.55` / `0.05` / `0.35` | pass |
| 3 | A waking step leaves stable Q, `expectation_memory` and `stable_fingerprint` unchanged | pass |
| 4 | `observe_outcome` writes neither `values` nor `expectation_memory` | pass |
| 5 | Known-outcome path fills surprise, error likelihood, episode confidence | pass |
| 6 | Waking TD history writes `td_variance` and does not set `consolidated` | pass |
| 7 | PR seeded life with alternating `0.85` / `-0.75` reaches `DELIBERATIVE` | pass, constructed |
| 8 | Same alternation through `decision_only` + `commit_executed_transition` | pass, constructed |
| 9 | Ordinary seeded life, constant reward, no alternation | **fail**: `DELIBERATIVE` 0 |
| 10 | Delayed colony-like rewards, 400 steps, three seeds | **fail**: `DELIBERATIVE` 0 |
| 11 | Colony `--seeds 2 --minutes 60 --sim-clock` | **fail**: `DELIBERATIVE` 0 |
| 12 | Reliability leaves `1.0` after sleep consolidation | **fail**: still `1.0`, `action_stability_mean` is `None` |
| 13 | Sleep still writes Q; targeted two-tier tests | pass |
| 14 | Save/load keeps `last_surprise` and selector `td_variance` | pass |
| 15 | Save/load keeps `last_error_likelihood` and the daytime cache | **fail** |
| 16 | Waking write does not overwrite sleep-written `td_variance` | **fail** |
| 17 | Neighbouring targeted tests (arbitration, value layer, two-tier, sleep, save/load) | pass |
| 18 | Full CI suite | **fail**: mock selector + known reward |

## What the issue asked

When the agent is unsure or its policy is unreliable, it should deliberate. Uncertainty inputs should be filled in a normal life. `action_stability_mean` should stop being `None` if that is why reliability stays `1.0`. Fix the source, do not lower thresholds. Add a test in which a seeded life reaches `DELIBERATIVE` at least once, and record how often it happens in the colony. Stable parameters change only in sleep. Do not mark actions consolidated by hand.

## Checks for this review

### 1. New tests on `main` and on the branch

On `main` `d80d2f9`, with `tests/test_issue_148_deliberative.py` copied onto that tree:

- `test_waking_outcome_fills_uncertainty_inputs_without_stable_writes` failed: `last_surprise` stayed `0.0`
- `test_seeded_life_reaches_deliberative_at_least_once` failed: every recorded mode was `HABITUAL`
- `test_action_stability_stays_unread_until_sleep_consolidates` failed: episode confidence stayed `0.0`

On the branch the same three tests passed, and the 106-test targeted set passed.

### 2. Waking step and stable tables

Two waking steps, seed 1, rewards `0.9` then `-0.8`:

- `values` unchanged, length `0`
- `expectation_memory` stayed `{}`
- `stable_fingerprint` unchanged
- `last_surprise` `0.359`, `last_error_likelihood` `0.018`
- daytime cache size `2`
- no action `consolidated`

Direct `ValueLayer.observe_outcome` also left `values` and `expectation_memory` empty.

### 3. The seeded-life test is a constructed alternation

`_live` in `tests/test_issue_148_deliberative.py` alternates rewards `0.85` and `-0.75` on every step, and also pulses novelty and conflict. That is not an ordinary life.

Wrapped `DecisionArbitrator.arbitrate` on that life, seed 1, 160 steps:

- `DELIBERATIVE` 131 times, first at step 29
- uncertainty max `0.507`
- first switch: uncertainty `0.412`, raw `0.468`, normalized TD variance `0.966`, stress `0.758`, effective threshold `0.361` (base `0.55` minus the stress term). Reliability `1.0`, `action_stability_mean` is `None`
- surprise and error likelihood were filled, but the switch came from TD spread of the sign-changing reward plus the stress-lowered threshold

Same agent, constant reward `0.8`, same contexts, novelty and conflict:

- `DELIBERATIVE` 0 / 160
- uncertainty max `0.147`
- normalized TD variance max `3.7e-05`
- surprise max `0.368`, error likelihood max `0.241`
- stress max `0.784`, effective threshold min `0.354`

Surprise and error likelihood are filled, but without a large TD spread the uncertainty stays below even the stress-lowered threshold.

Other ordinary lives, all `DELIBERATIVE` 0:

| Life | Steps | Uncertainty max | Surprise max |
| --- | --- | --- | --- |
| constant `0.5` | 400 | 0.132 | 0.257 |
| mild `0.4`/`0.6` | 160 | 0.096 | 0.286 |
| constant `0.6`, sleep every 80, seeds 1, 2, 3, 7, 11 | 400 | 0.171–0.174 | 0.306–0.314 |
| delayed commit, constant `0.3`, sleep every 80 | 400 | 0.079 | 0.154 |
| delayed commit, rewards `-0.15`/`0.25` | 400 | 0.091 | 0.258 |
| delayed commit, rewards `-0.12`/`0.18`, seeds 1–3 | 400 | 0.087–0.089 | 0.185 |
| `reward=None`, no commit | 160 | 0.0 | 0.0 |

A seeded agent without the constructed alternation does not reach `DELIBERATIVE`.

### 4. Colony measurement

`tools/bench_issue_28_colony.py --seeds 2 --minutes 60 --sim-clock`, `DecisionArbitrator.arbitrate` wrapped. Numbers match the implementer report.

| Seed | Calls | DELIBERATIVE | Uncertainty max | Reliability min | Surprise > 0 | Error > 0 | TD variance > 0 | Stability mean `None` | Digest |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 4809 | 0 | 0.196 | 1.0 | 4770 | 4770 | 4701 | 4809 | `9262e5aadd482790` |
| 2 | 6915 | 0 | 0.251 | 1.0 | 6823 | 6823 | 6685 | 6915 | `6fc5fb254fa33653` |

On the issue measurement of `main`, uncertainty was `0.0` and surprise/error were `0` or missing. After this change the inputs are filled, but colony uncertainty stayed below `0.55` on every call (`uncertainty_ge_055` = 0). All 11724 recorded choices were `HABITUAL`.

Colony `_compute_reward` is a physiological score, not an alternation of `0.85` / `-0.75`. The host calls `step(..., reward=None, decision_only=True)` and then `commit_executed_transition` with that reward. The waking readout runs on that commit: surprise was > 0 on 4770 / 4809 and 6823 / 6915 calls.

### 5. Reliability is still always 1

`Agent.step` collects `action_stability_mean` only from actions whose metadata has `consolidated`. While that list is empty, reliability is `1.0`.

On the branch, after 40 waking steps with reward `0.8` and one `sleep()`:

- episode confidence min `0.360`, max `0.448`, mean `0.383` (SAC gate `sac_theta_conf = 0.6`)
- mean `|TD|` `0.804`
- `sac_rejected_confidence` = 12, `sac_episodes_gated` = 0
- no action `consolidated`
- `policy_reliability` = `1.0`

The same SAC rejection and empty consolidation held after five nights of a 400-step constant-reward life (`sac_rejected_confidence` = 24). Colony: `action_stability_mean` was `None` on every call.

This is still the second half of the issue. Confidence is no longer `0`, but it stays near `0.4`, SAC still rejects every episode, nothing consolidates, and the reliability door into deliberation stays shut. The implementer recorded this and marked the work not ready.

`consolidated` is still set in sleep. The new waking writer does not set that flag.

### 6. Sleep, save/load, two-level learning

- Targeted two-tier, sleep and value-layer tests passed (106).
- After waking, Q was unchanged; after `sleep()`, `values` length became 3. `expectation_memory` stayed empty in that short run; SAC rejected the episodes, and this review does not treat empty expectation memory after a rejected SAC night as a new sleep regression.
- `NOWA_STRICT_LEARNING=1` did not raise on the waking lives above.

Save/load of an agent after eight waking steps:

- `last_surprise` restored (`0.261`)
- selector `td_variance` restored
- `last_error_likelihood` after load was `0.0` (saved value `0.046`). `ValueLayer.to_dict` writes the field; `AgentStorage.load_agent` copies `last_surprise` and does not copy `last_error_likelihood`
- `_waking_expectation_profiles` is absent from `to_dict`; cache size went from 4 to 0
- `_waking_action_td` is not saved; history lengths went from `{eat: 2, explore: 3, rest: 1, drink: 2}` to `{}`

The next arbitration after load still sees surprise and TD variance, but error likelihood is `0` until the next known outcome. The daytime profile of a revisited state starts from a blank expectation if `expectation_memory` is still empty.

### 7. Waking `td_variance` and sleep-written `td_variance`

`_note_waking_action_td` copies the action metadata and overwrites `td_mean` and `td_variance`. In the current lives SAC writes nothing after sleep, so the metadata keeps the waking variance.

Reproduction of the overwrite: after a night, stamp every action with `td_variance=0.123456`, `td_mean=0.654321`, `consolidated=True`, `stability_score=0.77`, then take one waking step. The executed action `explore` became `td_variance=0.229`, `td_mean=0.373`. The other actions kept the stamp. `consolidated` and `stability_score` stayed. The next waking outcome replaces that action's sleep-written TD spread.

## Defects

### D1 — Critical. Colony still never deliberates; ordinary seeded life does not either

The issue measured the colony and seeded agents. After the change the colony still has `DELIBERATIVE` 0 / 4809 and 0 / 6915. Ordinary seeded lives without large alternating rewards also have `DELIBERATIVE` 0, even when surprise and error likelihood are filled and stress lowers the threshold. The required test reaches deliberation only with constructed rewards `0.85` / `-0.75`.

Reproduction, colony:

1. Check out `618dbb3`.
2. Wrap `DecisionArbitrator.arbitrate` and record `decision_mode`, `global_uncertainty`, `policy_reliability`.
3. Run `python tools/bench_issue_28_colony.py --seeds 2 --minutes 60 --sim-clock`.
4. Every choice is `HABITUAL`; uncertainty max `0.196` and `0.251`; reliability min `1.0`.

Reproduction, ordinary life:

1. Build the same agent as `tests/test_issue_148_deliberative.py`.
2. 160 steps, same contexts, novelty and conflict as `_live`, reward constantly `0.8`.
3. `DELIBERATIVE` count is 0; uncertainty max `0.147`.

### D2 — Critical. Reliability stays 1 because nothing consolidates

`action_stability_mean` is still `None` on every colony call and on the seeded lives. Sleep SAC rejects episodes on confidence (`0.36`–`0.45` < `0.6`). The second door into `DELIBERATIVE` stays closed. The issue asked to find this source and fix it.

Reproduction:

1. Seed-2 agent, 40 steps with `reward=0.8`.
2. `policy_reliability` is `1.0`, no action is consolidated.
3. `agent.sleep()`.
4. `last_sac_stats["sac_rejected_confidence"] >= 1`, still no action consolidated.

### D3 — High. CI regression: known reward on a mock selector raises

`_note_waking_action_td` treats any selector with `_default_action_metadata` as real. `unittest.mock.Mock` has that attribute. `dict(mock)` then raises `TypeError: Mock.keys() returned a non-iterable`. `tests/conftest.py` sets `NOWA_STRICT_ERRORS=1`, so the step fails.

CI: `tests/test_affect_integration.py::TestAgentAffectiveIntegration::test_agent_step_updates_affect_state` — `agent.step(..., reward=0.7)`. Locally on the branch the same test failed; on `main` it passed. The threat test in the same class does not pass a reward and passed.

Reproduction on `618dbb3`:

```
python -m pytest -q tests/test_affect_integration.py::TestAgentAffectiveIntegration::test_agent_step_updates_affect_state
```

### D4 — Medium. Save/load drops a live uncertainty input and the daytime cache

After load, `last_error_likelihood` is `0.0` while `last_surprise` is restored. The daytime expectation cache and `_waking_action_td` are not saved. Until the next known outcome, arbitration under-reads error likelihood.

Reproduction: eight waking steps, `AgentStorage.save_agent` / `load_agent`, compare `last_error_likelihood` and cache size.

### D5 — Medium. The first waking outcome after sleep overwrites sleep `td_variance`

When SAC starts writing `td_variance`, the next daytime outcome of that action replaces it with the waking-history variance. `consolidated` stays as sleep left it. Arbitration then no longer reads the sleep TD spread.

Reproduction: stamp metadata as in check 7, one waking step, read `td_variance` of the executed action.

## What passed

- New tests fail on `main` and pass on the branch.
- Thresholds unchanged.
- Waking outcomes do not write stable Q or `expectation_memory`.
- Surprise, error likelihood and waking `td_variance` are filled after known outcomes, including the colony commit path.
- Actions are not marked consolidated while awake.
- Sleep still writes Q; targeted two-tier tests passed.
- Implementer colony counts, uncertainty maxima, reliability minima and digests matched this rerun.

## Recommendations

- Treat D1 and D2 as remaining work of issue #148: ordinary life and the colony still do not deliberate, and reliability still sits at `1.0`.
- Make the seeded-life test use an ordinary reward schedule, or add a second test that does not alternate large rewards.
- Fix `_note_waking_action_td` so a mock or incomplete selector does not raise, then rerun CI.
- Persist `last_error_likelihood`, the daytime cache and the waking TD history if a loaded agent should keep the same uncertainty inputs.
- Keep sleep-written `td_variance` from being overwritten by waking outcomes, or document that arbitration now reads only the waking spread.

## Ready for release

**No.** The colony path from the issue still never deliberates, ordinary seeded life does not deliberate, reliability stays `1.0`, and CI on this head failed.
