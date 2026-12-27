# Issue #15, part 4: a number of the host that is not finite is no signal, not the strongest one

Русская версия: [issue-15-host-inputs.ru.md](issue-15-host-inputs.ru.md)

Part 4 of #15: "validate inputs at the API boundary". [Part 7](issue-15-window-errors.en.md) added the context of a step and the answer of the world to an external action. Baseline: [part 3](issue-15-decision-errors.en.md).

Code: `src/error_guard.py`, `src/agent.py`, `src/wakefulness.py`, `src/affective_space.py`, `src/neuromodulators.py`, `src/basal_ganglia.py`, `src/hippocampus.py`, `src/external_interaction_layer.py`; for section 5 also `src/selector.py`, `src/prediction_layer.py`, `src/sleep.py`. Tests: `tests/test_issue_15_host_inputs.py`. Results: [QA report](../qa/issue-15-host-inputs.en.md).

---

## 1. The problem

Parts 1–3 show the errors that raise. `NaN` does not raise, so the handlers never see it. Worse, the clamps of the core make the strongest signal of it: in Python `max(0.0, min(1.0, nan))` is `1.0`.

A sensor that sent `NaN` once gave the agent:

| Input `NaN` | What the agent got |
| --- | --- |
| Novelty of a step | The largest novelty |
| Conflict of a step | The largest conflict |
| An axis of affect | The largest joy, fear or pain |
| The level of wakefulness | The most severe sleep deprivation |
| The weights of a new action channel | The strongest Go, NoGo and habit |
| The pressure on an action in a direct choice | An action that is chosen less often, and by an agent without training never |
| The outcome in `record_action_outcome` | A failure |
| The duration of a sleep | `NaN` in the sleep clocks and the circadian time for the rest of its life |

The second problem is the order. An input that is no number at all (`novelty="x"`) broke the step off after a part of the state had changed: the agent was older and time had passed.

## 2. The rule

The rule of parts 2 and 3, for the inputs of the host: **no signal, no influence.**

| Input | What the agent does |
| --- | --- |
| `NaN` | Not measured. The neutral value of this input is used (section 3) |
| `inf`, `-inf` | There was a signal, the largest one. The end of the range on its side is used. If the input has no range, the neutral value here too |
| Not a number | An error of the host. The intensity, novelty and conflict of a step and the numbers of a sleep raise it before anything has changed. The time, an axis of affect and what the body adds to an action are reported by `report_error`, as in part 2, and have no influence |
| A finite number | Passed on as before, also outside the range |

`report_input` reports `NaN` and infinite numbers: `NOWA_STRICT_ERRORS=1` raises a `ValueError` with the name of the input, otherwise `nowa.errors` gets one warning per input. `finite_input` in `src/error_guard.py` checks the number. The strict mode is for tests: for the time and the affect it raises inside the step, not before it.

Two inputs are not reported. The strength of an impulse or a trace that is `NaN` is `0` without a word. The outcome, of a step and in `record_action_outcome`, is the other one. `NaN` and `None` have long meant "the outcome is unknown". That is part of the contract, and nothing is reported. An outcome that is no number stays unknown too, but now it is in the log. The strict mode does not raise it: two existing tests pin that the step goes on.

## 3. What is used instead of `NaN`, and what it means

| Input | Value | Biological counterpart |
| --- | --- | --- |
| Novelty and conflict of a step and of the neuromodulator signals | `0` | No novelty signal, no conflict signal |
| Intensity of a step | `1.0` | The usual strength of an event, nothing is amplified |
| An axis of an affective impulse; the strength of an impulse or a trace | `0` | No push, the affect goes its own way |
| What the body adds to an action, the pressure on an action in a direct choice | `0` | No input from the cortex or the body: habit and gate decide |
| The weights of an action channel | Go `0.5`, NoGo `0.5`, habit `0` | A channel without training |
| Reward in the neuromodulator signals | `0` | No phasic dopamine |
| Reward of an episode in a direct `hippocampus.store` | `0` | An event without an outcome |
| The outcome in `record_action_outcome` | Not counted | An unknown outcome is no success and no failure |
| The reward of an external action, also text, `None` or not named | No change of the strategies and the drives | The same |
| Time (`dt`) | `0` | No time has passed |
| The duration of a sleep | The usual one: 30 minutes per cycle | A night of the usual length |
| The level of wakefulness | The one before | A state stays until something changes it |
| The uncertainty of an observation, also when it is no number | `1.0` | Unknown is not certain |
| Evidence for a hypothesis, the success of an external action; also text, `None` or not named | The belief stays | No evidence, no revision |
| The prior of a hypothesis, also `None` or text | `0.5` | As likely as not |
| The predicted reward of an external action, also `None` or text | `0` | Nothing was expected |
| The context of a step that is `None` or an empty string | Empty | Nothing was sensed |

## 4. The order

- `step` and `commit_executed_transition` read the context, the intensity, the novelty and the conflict first. If the context is no list of events or the others are no numbers, the age, the clocks and the memory stay as they were.
- A rating that comes after such a step does not reach the episode of an earlier one: `last_episode_id` is cleared before the inputs are read.
- `sleep` reads the number of cycles and the duration before the night begins. The number of cycles is a whole number. With `NaN` or a fraction the night does not begin, as before, but now the agent does not age from it.
- A context that is a single string is one event, as in the swarm, and not its letters.
- `execute_external_action` reads the delay of the feedback before the action is done.

## 5. Handlers that were still silent

Seven handlers in the same functions report their errors now:

| Place | What is lost |
| --- | --- |
| `Agent sleep organs`, `Sleep organs` | An organ the sleep reads |
| `Sleep background` | The affective background in a cycle of sleep |
| `Gate wakefulness` | The reliability of the prefrontal pressure. It was `1`, full trust in the cortex; now it is `0` |
| `Gate threat` | The threat in the gate |
| `Selector affect` | The affect in a direct `choose` of the selector |
| `Prediction discount` | The temporal discount in the prediction |

`Gate wakefulness` and `Gate threat` belong to a direct `BasalGangliaGate.choose`. The choice in `Agent.step` goes another way.

## 6. Not in this part

- `NaN` as the `intensity` or `encoding_strength` of a direct `hippocampus.store`. `tests/test_issue17_hippocampus_differential.py` compares this case with the old implementation. `step` and `commit_executed_transition` do not let a `NaN` through to it. Done in [part 5](issue-15-silent-handlers.en.md).
- A direct write to `TemporalLevels.log`. Done there too.
- Finite numbers outside the range. A novelty of `5` acts as before, so an infinite novelty is weaker than that. Limiting it would change the hosts that send such numbers.
- `sleep(cycles=0)`. The tests of #40 use it as a night without cycles, so it stays as it is.
- Agents that were saved with a `NaN` inside. Since [part 6](issue-15-host-side-errors.en.md) the log names it, and a field that is `NaN` counts as not saved. An episode and a cortical pattern keep theirs.
- The small handlers of [section 6 of part 3](issue-15-decision-errors.en.md#6-not-in-this-part). Done in part 5.
- The side findings of part 3: #148, #149, #150, #151, #152.
