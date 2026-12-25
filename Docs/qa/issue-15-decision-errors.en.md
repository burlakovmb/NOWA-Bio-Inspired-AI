# QA — issue #15, part 3: errors in a decision are visible, no made-up signal

Русская версия: [issue-15-decision-errors.ru.md](issue-15-decision-errors.ru.md). Spec: [issue-15-decision-errors.en.md](../specs/issue-15-decision-errors.en.md). Baseline: part 2.

## Verdict

**PASS.** An error in the choice, planning, imagination or the autonomous life fails a test, and in production it is in the log. The agent does not act on a signal that nobody sent. Without errors the behaviour is the same, except for the two changes of section 3: a swarm without `reward_fn`, and direct sleep cycles, with a night after them or without one.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork, `NOWA_STRICT_ERRORS=1` in the core tests, five jobs ([run 51664897279](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51664897279), on `main` `47f746d`, ubuntu-latest, CPython 3.12) | 3091 passed, 12 skipped |
| After the review: the full suite on the merge of #145, #146 and #147 with `main` `5274562`, Windows 11, CPython 3.12 | 3223 passed, 28 skipped, 3 failed. Two need `setarch` from Linux, the third fails on Windows on `main` too |
| `tests/test_issue_15_decision_errors.py` | 170 passed |
| The same file on the code of part 2 | 139 failed, 31 passed: the run without errors, three places where the error came through in another way, and 27 that check a value part 3 only keeps |
| `tests/test_issue_15_learning_errors.py`, with the tests of the swarm and of the sleep from section 3 | 145 passed. On the code of part 2 21 of them fail |
| Mutants of the new code: every new report removed, and 78 changes of the logic | 134 of 134 caught |

One existing test file changed: in `tests/test_affect_integration.py` the stand-in for the memory answered every method with a `Mock`, also `recall_signature`, which the test had not set up. The strict mode shows this error now. The stand-in has only the three methods it answers.

## 2. An injected error, before and after

Production mode, one small agent.

| Injected error | Before | After |
| --- | --- | --- |
| `rank_weights` fails in a choice | The gate gets caution `0.0` | Caution `0.65`, as at rest |
| The same for an organ marked `irreversible`, pressure `1.0` | `1.0`. With a working affect it is `0.811` | `0.675` |
| The arbitration fails; the last uncertainty was `0.4`, the reliability `0.2` | `0.0` and `1.0` | `0.4` and `0.2` |
| The stability of the learned actions cannot be read; the last reliability was `0.2` | The habitual mode, reliability `1.0` | The deliberative mode, `0.2`. The next arbitration goes on from this mode |
| `compute_pressures` of `ActionSelector` fails | The step ends with the error | The step goes on without a cortical pressure, the habits and the learned values decide |
| The basal ganglia fail in an imagined choice | Action `a` | `NO_ACTION` |
| `get_action_effect` fails | The active drive is relieved by `0.1` | No relief expected |
| The energy leaves its bounds, a broken invariant | An empty answer, no message | An empty answer and a warning |

## 3. The points from the review of part 2

**The value of an action that could not be read.** Three actions with the pressure `0.1`; the value of `a` is lost.

| Case | Before | After |
| --- | --- | --- |
| A choice, `b` is known as `−0.5` and `c` as `−0.2` | `a` `0.02`, `b` `−0.38`, `c` `−0.14`: the unknown one wins | `a` `−0.38`, `b` `−0.38`, `c` `−0.14` |
| A choice, `b` is known as `0.5` and `c` as `0.2` | `0.02`, `0.42`, `0.18` | The same |
| A plan of `a` and `b`, both remembered as `−0.4`, `b` is known as `−0.9` | `a` `0.3`, `b` `0.0` | `0.1` and `0.1`: the memories are equal, so the plan prefers none |

**A swarm without `reward_fn`.** `SwarmEnvironment.tick` with three agents of `AgentFactory`, 160 ticks, a sleep every 40 ticks, seeds 1, 2 and 3.

| Swarm | Known outcomes in memory, before → after | Outcomes counted for the actions | Actions | Stable memory |
| --- | --- | --- | --- | --- |
| With `reward_fn` | 384, 384, 381 → the same | 470, 475, 477 → the same | The same, 3 of 3 | The same, 3 of 3 |
| Without it | 384, 384, 384 → 0, 0, 0 | 480, 480, 480 → 0, 0, 0 | The same, 3 of 3 | The same, 3 of 3 |
| Without it, the host rates every fifth tick | 384, 384, 384 → 77, 78, 74 | 475, 473, 475 → 95, 93, 94 | The same for seed 1, other for seeds 2 and 3 | Other, 3 of 3 |

In the last row only the outcomes that the host gave are left. The evidence in the cortex is the same before and after.

**A night after direct cycles.** One agent, four steps with the rewards `1`, `−1`, `1`, `1`. A night has two cycles.

| Sleep | Values, before | Values, after | Evidence of the two patterns, before → after | Strength, before → after |
| --- | --- | --- | --- | --- |
| A night | `0.02751`, `−0.016371` | The same | 1 and 3 → the same | `0.5098` → the same |
| A direct cycle, a night | `0.047044`, `−0.024186` | `0.02751`, `−0.016371` | 2 and 6 → 1 and 3 | `0.6168` → `0.5148` |
| Two direct cycles, a night | `0.063637`, `−0.024186` | `0.02751`, `−0.016371` | 3 and 9 → 1 and 3 | `0.728` → `0.5199` |
| Three direct cycles, a night | `0.086057`, `−0.024186` | `0.047044`, `−0.024186` | 3 and 12 → 1 and 3 | `0.7417`, `0.845` → `0.525` |
| A night that broke off after its two cycles, a night | `0.063637`, `−0.024186` | `0.02751`, `−0.016371` | 2 and 6 → 1 and 3 | `0.6246` → `0.5199` |
| Four direct cycles, no night | `0.063637`, `−0.024186` | The same | 3 and 12 → 1 and 3 | `0.728`, `0.8295` → `0.5222` |

Go/NoGo is the same in the first four rows, before and after.

The first version of this change also counted the cycles of whole nights. The starting lessons of the Virtual company, which no night closes, were then left out from the second night on: 77 times in 90 days. `test_issue_96_golden.py` showed it. A whole night now ends the count, the fixture is matched, and there is a test for such a lesson.

A review of that version by another model found two more cases. They are corrected and have tests:

- A rating changed after the direct cycle was rejected by the night as noise. Now it is learned in both cycles.
- After a night that broke off, the next one took the step of Go/NoGo and of the habits again (a habit of `0.689` instead of `0.454`). This was so before part 3. Now it is `0.445`: the cycle that broke off has its own decay.

When the day goes on after the direct cycle, the total evidence is the same as after the night alone in 178 of 178 random lives; before, in 1 of 178. The patterns can still split it differently. A cluster of one episode names its pattern in the order of the path, a cluster of several in the sorted order, so the same events can have two patterns. Whole nights do this too. Clustering the new episode with the learned ones was tried and left out: 39 patterns too many over these lives, against 0 without it.

## 4. The same behaviour without errors

- Eight seeded agents of part 2 (420 steps, sleep, save and load): the same digests for 8 of 8.
- Eight seeded agents with half of the outcomes unknown, late ratings and eight nights of one to three cycles: the same digests for 8 of 8.
- 400 random lives of up to four nights (steps with and without an outcome, lessons stored by a host, ratings, saves): the same digests for 400 of 400.
- Six seeded agents of `AgentFactory` with the autonomous life and sleep, some with a prediction layer or with organs. Three live 260 steps and ticks by habit, three 120 with planning switched on in every step. The same digests before and after: the actions, the arbitration, the ticks, the affect and the stable memory for 6 of 6.
- The colony, 60 simulated minutes, seeds 1 and 2: the same digests as `main` `47f746d` (`a2ff6a4871627937`, `f6825e2445bc34d2`).

## 5. Not covered

- The windows of the demos were not opened.
- Planning in a life without help. The uncertainty of an agent stays `0` on `main` (two seeded agents, 400 steps with outcomes, ratings and sleep), so the deliberative mode did not switch on in these runs. In two colony runs of 60 simulated minutes on `main` it did not either, in 9708 choices. The other way into this mode, a reliability below `0.35`, did not come up. This was so before part 3 and is not changed here.
