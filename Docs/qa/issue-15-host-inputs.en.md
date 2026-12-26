# QA — issue #15, part 4: `NaN` as an input is no signal

Русская версия: [issue-15-host-inputs.ru.md](issue-15-host-inputs.ru.md). Spec: [issue-15-host-inputs.en.md](../specs/issue-15-host-inputs.en.md). Baseline: `main` `b7411f3`.

## Verdict

**PASS.** An input of the host that is `NaN` acts exactly like the neutral value. In production the log says so, and in the strict mode it fails a test; section 2 of the spec names the two inputs that are not reported. With finite numbers the behaviour is the same.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite, Windows, CPython 3.12.10, `NOWA_STRICT_ERRORS=1` in the core tests | 3531 passed, 5 skipped, 3 failed. The same 3 fail on `main` there: two need `setarch` of Linux, the third is `test_variance_gate_follows_real_reward_history_per_state` |
| Full suite, Linux | The CI of the pull request |
| `tests/test_issue_15_host_inputs.py` | 244 passed |
| The same file on `main` | 224 failed, 20 passed: these 20 pin what part 4 keeps |
| Deliberate defects in the new code: a check, a report, the order or a fallback value changed | 20 of 20 caught |
| `python tools/depmap.py check` | ok |

In one process the new tests failed at first after those of #125. `test_shuffled_acts_give_no_attribution` put three of the four patched functions of the forward model back, and `agency` stayed shuffled for the rest of the process. The test is corrected in a commit of its own.

The main test takes 26 inputs, each with `NaN`, `inf` and `-inf`. Two agents with one seed live the same life; one gets the bad number, the other the value from section 3 of the spec. Then both take one more step and sleep. Every value the agent holds is compared: memory, weights, affect, clocks, random generators. They are equal.

## 2. A bad input, before and after

Production mode, the agent of the tests: two actions, four steps lived. For the direct choice an agent without training is shown too.

| Input | Before | After |
| --- | --- | --- |
| `step(novelty=nan)`, noradrenaline after the step. With novelty `0` it is `0.1100`, with `1` it is `0.4102` | `1.0` | `0.1100` |
| `step(affective_inputs={"valence": nan})`, valence. With `0` it is `0.7270`, with `1` it is `0.8697` | `0.8697` | `0.7270` |
| `step(intensity=nan)`, the strength of the episode | `2.0`, the largest | `1.0` |
| Wakefulness `0.3`, then `set_wakefulness(nan)` | `1.0` | `0.3` |
| A channel with the weights `nan`: Go, NoGo, habit | `1.0`, `1.0`, `1.0` | `0.5`, `0.5`, `0.0` |
| A direct choice of `a` and `b`, the pressure on `a` is `nan`, 200 times | `a` 74, `b` 126 | `a` 96, `b` 104, as with a pressure of `0` |
| The same, an agent without training | `b` 200 | `a` 101, `b` 99, as with a pressure of `0` |
| `record_action_outcome("n", nan)`: successes, failures | `0`, `1` | `0`, `0` |
| `sleep(sleep_duration_seconds=nan)`, the time lived asleep | `nan` for good | `1800` s |
| `autonomous_tick(inf)`, the accumulated waking time | `inf` for good | `0.01` s, the shortest tick |
| A saved wakefulness of `nan` is loaded into an agent with `0.3` | `1.0` | `0.3` |
| `sleep(cycles=nan)` | `TypeError`, the sleep time is already `nan` | `TypeError`, the agent has not changed |
| `step(novelty="x")` | `ValueError`, the step is already counted as lived | `ValueError`, the agent has not changed |

## 3. Finite numbers

`tools/bench_issue_125.py` on `main` and on the branch:

| Run | Result |
| --- | --- |
| Colony, 12 animals, 30 simulated minutes, seed 1 | The same digest `21ead154abb1213c` and the same log of transitions |
| `room` and `pain`, seeds 0–3 | The same output |
| `life`, seeds 0–3, also with `--learn-by-agency`; `forage`, seeds 0–1 | The same output with a clock that does not depend on the computer. With the real clock `life` differs a little from run to run, on `main` too |

## 4. Not checked

- The windows of the demos were not opened.
- Whether a demo sends `NaN` by itself. It did not happen in the suite and in the run of the colony.
