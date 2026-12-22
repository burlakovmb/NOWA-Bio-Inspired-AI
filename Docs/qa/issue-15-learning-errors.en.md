# QA — issue #15, part 2: errors in learning are visible, no made-up signal

Russian: [issue-15-learning-errors.ru.md](issue-15-learning-errors.ru.md). Spec: [issue-15-learning-errors.en.md](../specs/issue-15-learning-errors.en.md). Baseline: `main` `7a8a79d` with part 1 (#138).

## Verdict

**PASS.** An error in the outcome record, the rating, the slow affect or the sleep fails a test and is logged in production. Learning does not run on a number that stands in for the lost signal. Without errors the behaviour is the same.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork, merged with `main` `7a8a79d`, `NOWA_STRICT_ERRORS=1` in the core tests, five jobs ([run 51151434426](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51151434426), ubuntu-latest, CPython 3.12) | 2810 passed, 12 skipped |
| `tests/test_issue_15_learning_errors.py` | 86 passed |
| The same file on the code of part 1 (with `error_guard.py` added, so it imports) | 77 failed, 9 passed: the helper, the shorter reward functions, the run without errors |
| Mutants of the new code: every report removed, and 18 changes of the logic | 76 of 76 caught |

No existing test had to be changed: none of them met a hidden error on the learning path.

## 2. An injected error, before and after

Production mode, one small agent.

| Injected error | Before | After |
| --- | --- | --- |
| The state encoder fails in a step with `reward=1.0` | Labile Q `+0.003` under the state key `""`, Go tag `0.02`, prediction error `1.0` | No labile Q, no tag; the outcome is unknown |
| `get_value` fails for one of two actions in sleep | One value changed (0.0056), then `Agent.sleep` ends with the error | No value changed; the sleep ends normally |
| `get_value` fails for all actions in sleep | `Agent.sleep` ends with the error | No value changed; the sleep ends normally |
| The affect traces cannot be read in the second of two steps | 2 steps queued, the second without emotion | 1 step queued |
| Only the replay metadata of a rating fails | Prediction error `1.0`, the reward itself | `0.9996`, as without the error |
| `reward_fn` of the swarm fails | Known outcome `0.0`, counted for the action | Unknown outcome, not counted |

## 3. The same behaviour without errors

- Eight seeded agents, four plain and four from `AgentFactory`: 420 steps each, a sleep every 100 steps, a save and a load after step 300. The digest of the actions, dopamine, cortisol and stable memory is the same before and after for 8 of 8. None of the reported handlers fires.
- The colony, 60 simulated minutes, seeds 1 and 2, against `main` `7a8a79d`: the same digests (`f6a0b8d402c6b8ca`, `b9012e828c12107e`), births and deaths.
- The guard runs only inside an `except` block, so a step without errors does not pay for it.

## 4. Not covered

- The windows of the demos were not opened.
- Hosts outside this repository. An error that was hidden there shows up now as a warning in `nowa.errors`.
