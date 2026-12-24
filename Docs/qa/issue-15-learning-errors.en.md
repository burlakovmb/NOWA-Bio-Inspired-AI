# QA — issue #15, part 2: errors in learning are visible, no made-up signal

Russian: [issue-15-learning-errors.ru.md](issue-15-learning-errors.ru.md). Spec: [issue-15-learning-errors.en.md](../specs/issue-15-learning-errors.en.md). Baseline: `main` `96e9c89`, with part 1 (#138) in it.

## Verdict

**PASS.** An error in the outcome record, the rating, the slow affect or the sleep fails a test and is logged in production. An outcome is not learned against a made-up value in place of the lost one. Without errors the behaviour is the same.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork, on top of `main` `78948d6`, `NOWA_STRICT_ERRORS=1` in the core tests, five jobs ([run 51617681950](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51617681950), ubuntu-latest, CPython 3.12) | 2899 passed, 12 skipped |
| `tests/test_issue_15_learning_errors.py` | 122 passed |
| The same file on the code of `main` (with `error_guard.py` added, so it imports) | 111 failed, 11 passed: the helper, the shorter reward functions, the run without errors, and two properties `main` has too: the sleep learns a rating whose metadata failed, and a direct `sleep_cycle` after a night that broke off takes the episodes it had read into the cortex |
| Mutants of the new code: every report removed, and 68 changes of the logic | 128 of 128 caught |

No existing test had to be changed: none of them met a hidden error on the learning path.

## 2. An injected error, before and after

Production mode, one small agent.

| Injected error | Before | After |
| --- | --- | --- |
| The state encoder fails in a step with `reward=1.0` | Labile Q `+0.003` under the state key `""`, Go tag `0.02`, prediction error `1.0` | No labile Q, no tag; the outcome is unknown |
| `get_value` fails for one of two actions in sleep | One value changed (0.0056), then `Agent.sleep` ends with the error | No value changed; the sleep ends normally |
| `get_value` fails for all actions in sleep | `Agent.sleep` ends with the error | No value changed; the sleep ends normally |
| The affect traces cannot be read in the second of two steps | 2 steps queued, the second without emotion | 1 step queued |
| `get_value` fails for one whole sleep, then comes a healthy one | The first sleep ends with the error, and the Go/NoGo step of the episodes is made twice | The episodes wait, also when they are an hour old; the next sleep learns the same values and patterns as a healthy agent |
| The same, with a direct `sleep_cycle` between the two sleeps, on a live agent and after a save and a load | The first sleep ends with the error | The cycle leaves the episodes alone; the values after the next sleep are −0.016371 and 0.02751, as in a healthy agent. An earlier version of this change learned them twice: −0.024186 and 0.047044 |
| The stability of the agent cannot be read for one whole sleep | Learned at the fastest rate, no message | The episodes wait in the same way |
| `get_value` fails while a rating is changed | The rating is learned against `Q = 0` | The episode keeps the earlier outcome and its waking tag; the rating can be given again |
| A rating of `-2` over an outcome of `1` fails after the episode is written | The error comes out of the rating, and the rating stays learned | The episode and its waking tag keep the outcome `1`, and the next step does not see the prediction error of the failed rating; the same rating can be given again and is learned |
| Only the replay metadata of a rating fails | Prediction error `1.0`, the reward itself | `0.9996`, as without the error |
| `reward_fn` of the swarm fails | Known outcome `0.0`, counted for the action | Unknown outcome, not counted |

## 3. The same behaviour without errors

- Eight seeded agents, four plain and four from `AgentFactory`: 420 steps each, a sleep every 100 steps, a save and a load after step 300. The digest of the actions, dopamine, cortisol and stable memory is the same before and after for 8 of 8. None of the reported handlers fires.
- The colony, 60 simulated minutes, seeds 1 and 2, against `main` `96e9c89` (`78948d6` has the same `src/` and `Demo/`): the same digests (`a2ff6a4871627937`, `f6825e2445bc34d2`), births and deaths.
- The guard runs only inside an `except` block, so a step without errors does not pay for it.

## 4. Not covered

- The windows of the demos were not opened.
- Hosts outside this repository. An error that was hidden there shows up now as a warning in `nowa.errors`.
