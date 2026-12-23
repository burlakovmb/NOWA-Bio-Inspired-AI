# QA — issue #15, part 3: errors in a decision are visible, no made-up signal

Русская версия: [issue-15-decision-errors.ru.md](issue-15-decision-errors.ru.md). Spec: [issue-15-decision-errors.en.md](../specs/issue-15-decision-errors.en.md). Baseline: part 2.

## Verdict

**PASS.** An error in the choice, planning, imagination or the autonomous life fails a test, and in production it is in the log. The agent does not act on a signal that nobody sent. Without errors the behaviour is the same.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork, `NOWA_STRICT_ERRORS=1` in the core tests, five jobs ([run 51414442397](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51414442397), ubuntu-latest, CPython 3.12) | 3031 passed, 12 skipped |
| `tests/test_issue_15_decision_errors.py` | 163 passed |
| The same file on the code of part 2 | 136 failed, 27 passed: the run without errors, three places where the error came through in another way, and 23 that check a value part 3 only keeps |
| Mutants of the new code: every new report removed, and 49 changes of the logic | 105 of 105 caught |

One existing test file changed: in `tests/test_affect_integration.py` the stand-in for the memory answered every method with a `Mock`, also `recall_signature`, which the test had not set up. The strict mode shows this error now. The stand-in has only the three methods it answers.

## 2. An injected error, before and after

Production mode, one small agent.

| Injected error | Before | After |
| --- | --- | --- |
| `rank_weights` fails in a choice | The gate gets caution `0.0` | Caution `0.65`, as at rest |
| The same for an organ marked `irreversible`, pressure `1.0` | `1.0`. With a working affect it is `0.811` | `0.675` |
| The arbitration fails; the last uncertainty was `0.4`, the reliability `0.2` | `0.0` and `1.0` | `0.4` and `0.2` |
| `compute_pressures` of `ActionSelector` fails | The step ends with the error | The step goes on without a cortical pressure, the habits and the learned values decide |
| The basal ganglia fail in an imagined choice | Action `a` | `NO_ACTION` |
| `get_action_effect` fails | The active drive is relieved by `0.1` | No relief expected |
| The energy leaves its bounds, a broken invariant | An empty answer, no message | An empty answer and a warning |

## 3. The same behaviour without errors

- Eight seeded agents of part 2 (420 steps, sleep, save and load): the same digests for 8 of 8.
- Six seeded agents of `AgentFactory` with the autonomous life and sleep, some with a prediction layer or with organs. Three live 260 steps and ticks by habit, three 120 with planning switched on in every step. The same digests before and after: the actions, the arbitration, the ticks, the affect and the stable memory for 6 of 6.
- The colony, 60 simulated minutes, seeds 1 and 2: the same digests as `main` `96e9c89` (`a2ff6a4871627937`, `f6825e2445bc34d2`).

## 4. Not covered

- The windows of the demos were not opened.
- Planning in a life without help. The uncertainty of an agent stays `0` on `main` (two seeded agents, 400 steps with outcomes, ratings and sleep), so the deliberative mode did not switch on in these runs. In two colony runs of 60 simulated minutes on `main` it did not either, in 9708 choices. The other way into this mode, a reliability below `0.35`, did not come up. This was so before part 3 and is not changed here.
