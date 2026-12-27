# QA — issue #148: untested reliability and sleep expectation scoring

Russian: [issue-148-deliberative.ru.md](issue-148-deliberative.ru.md). Issue: [#148](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/148). PR: [#163](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163). Decision record: [PR comment](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163#issuecomment-8118340333).

## What changed

Missing `action_stability_mean` or `causality_mean` is no longer read as `policy_reliability = 1.0`. An unread input is scored as `0`, so an untested policy can enter `DELIBERATIVE`. Thresholds stay `base_threshold` `0.55`, hysteresis `0.05`, `reliability_threshold` `0.35`.

Sleep still updates Q by replay first. Before SAC, replay then writes `expectation_memory` from the replayed reward and scores episode confidence from the expectation error `|reward - expected_reward_mean|`. Waking surprise still uses the Q TD error. `sac_theta_conf` stays `0.6`. Confirmation still needs an error below `0.15`, now against the expectation mean during this sleep scoring.

A later sleep can raise the stability of an action that was already consolidated, when replayed episodes of that action are again confident and stable. REM does not use that raise.

## Measurements

Ordinary seeded life, 160 steps, constant reward `0.8`, no sleep: `DELIBERATIVE` 160, uncertainty max `0.146`, reliability `0.0`, consolidated actions `0`. The mode follows the untested policy. Uncertainty stayed below `0.55`.

Seeded life with varied contexts, constant reward `0.8`, sleep every 40 steps, seed 1: no action consolidated through night 7. Night 8 consolidated `rest`. Night 10 returned to `HABITUAL` with reliability about `0.44`.

Colony, `tools/bench_issue_28_colony.py --seeds 2 --minutes 60 --sim-clock`, `DecisionArbitrator.arbitrate` wrapped:

| Seed | Calls | DELIBERATIVE | Uncertainty max | Reliability min | Consolidated actions | Digest |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 5350 | 5350 | 0.215 | 0.0 | 0 | `504b62f6da19a218` |
| 2 | 5577 | 5577 | 0.200 | 0.0 | 0 | `243c3e3cf75d069e` |

Colony uncertainty stayed below `0.55`. Every call had `action_stability_mean` `None`. A 20-minute seed-1 probe recorded 19 sleeps and `sac_actions_updated` 0: SAC still rejected on confidence and then on stability. The colony hour did not consolidate an action, so reliability stayed `0` and the mode stayed `DELIBERATIVE`.

## Limits

Zero `DELIBERATIVE` is not required. The colony count rose because the policy was untested, not because uncertainty crossed `0.55`. Habit returned in the seeded life after consolidation. It did not return in the measured colony hour.
