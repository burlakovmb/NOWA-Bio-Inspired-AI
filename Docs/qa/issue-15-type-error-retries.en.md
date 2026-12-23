# QA — issue #15, part 1: no repeated learning or decision call on TypeError

Russian: [issue-15-type-error-retries.ru.md](issue-15-type-error-retries.ru.md). Spec: [issue-15-type-error-retries.en.md](../specs/issue-15-type-error-retries.en.md). Baseline: `c23bb87` (main).

## Verdict

**PASS.** An error raised inside a learning or decision call no longer stores an episode without its reward, copies an episode, or runs a step twice. With the core's own components the behaviour is the same.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork, split into five jobs ([run 51102040094](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51102040094), ubuntu-latest, CPython 3.12) | 2688 passed, 12 skipped; `main` has 2657 passed, 12 skipped |
| `tests/test_issue_15_type_error_retries.py`; new tests of the two demos | 24 passed; 7 passed |
| The same file on the code of `main` (with `call_compat.py` added, so it imports) | 17 failed, 7 passed: the helper, the arguments of the core components and the serving of shorter swarm agents. All 7 demo tests fail |
| Mutants of the new code | 43 of 43 caught |

## 2. An injected TypeError, before and after

One step with `reward=-1.0`.

| Injected error | `main` | This change |
| --- | --- | --- |
| In `store`, when the reward is not zero | The step returns; one episode with reward `0.0` | `TypeError` from `step`; no episode |
| In `store`, after the episode was added, once | The step returns; 2 episodes, both `-1.0` | `TypeError` from `step`; 1 episode, `-1.0` |
| The same, twice | The step returns; 3 episodes: `-1.0`, `-1.0`, `0.0` | `TypeError` from `step`; 1 episode, `-1.0` |
| In `process`, once | The step returns after a second call with fewer arguments | `TypeError` from `step` |
| In the agent of the Virtual company lab, `decision_only` step | The step runs again as a full step | `TypeError` from `GuidedAgent.step`, one call |

A `ValueError` or a `RuntimeError` raised in `store` or `process` leaves `step` on both trees.

## 3. The same behaviour without errors

Eight seeded agents, four plain and four from `AgentFactory`: 420 steps each, a sleep every 100 steps, a save and a load after step 300. The digest covers the actions, dopamine and cortisol of every step and the stable memory of the agent before and after the load. It is the same on `main` and on this change for 8 of 8.

`accepted_kwargs` takes about 1.5 µs per call with the signature cached. A step of the small agent used here takes about 2 ms and makes two such calls. `accepts_call` does not cache and takes about 27 µs; the swarm calls it once per agent and tick.

## 4. A test that fails now and then, also on `main`

The first full run ([run 51088925304](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51088925304)) had one failure: `Demo/Colony chinchillas/tests/test_social.py::test_tc03_allogroom_increases_affinity_and_can_create_bond` (`assert 0 >= 1`, no grooming in 300 seconds). The test has no seed. Its body on 100 fixed seeds gives the same trajectory on `main` and on this change for 100 of 100, and fails on the same 4 seeds. The test is not changed here.

## 5. Not covered

- The colony window and the Tamagochi window were not opened.
- Hosts outside this repository with their own components.
