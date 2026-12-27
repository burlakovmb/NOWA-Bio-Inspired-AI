# Issue #15, part 2: an error in learning is visible, and no made-up number replaces the lost signal

Russian: [issue-15-learning-errors.ru.md](issue-15-learning-errors.ru.md)

Part of #15. Does not close it. Baseline: `main` `96e9c89`, with [part 1](issue-15-type-error-retries.en.md) (#138) in it.

Code: `src/error_guard.py` (new), `src/agent.py`, `src/sleep.py`, `src/experience.py`, `src/labile_layer.py`, `src/swarm.py`, `tests/conftest.py`. Tests: `tests/test_issue_15_learning_errors.py`. Results: [QA report](../qa/issue-15-learning-errors.en.md).

---

## 1. Problem

The outcome record, the rating, the slow affect and the sleep sit inside broad `except Exception` handlers. They kept a live agent running, and they hid that a part of learning was gone. Some put a number of their own in place of the lost signal, and learning ran on it:

| What failed | What the code went on with |
| --- | --- |
| Reading the value of the state, in a waking step | `Q = 0` under an empty state key: a full labile change of the wrong place |
| Reading the values, in sleep | `Q = 0`, `V(s') = 0`: the bare reward became the prediction error |
| The value of one successor action | The best of the others |
| Reading the emotion of a step | A step without emotion, replayed in sleep as such |
| The state change of a replayed episode | "No change": full causal credit |
| The stability of the replayed action | "Stable": the full causal credit |
| The certainty of a value | "Certain": the gate fully open |
| The stability of the agent, in sleep | "Fully stable": the fastest value learning |
| `reward_fn` of the swarm, or its answer is not a number | A known outcome of `0`, counted for the action |

## 2. The rule

**No signal, no plastic change.** Synaptic plasticity needs its signal: a dopamine prediction error, a tag, a replayed trace. When the signal is missing, the synapse stays as it is. So the part that depends on a failed calculation does not run, and the rest of the step goes on.

`src/error_guard.py`:

- `NOWA_STRICT_ERRORS=1`: the error is raised. `tests/conftest.py` sets it.
- Not set (production): a warning in the log `nowa.errors` that names the place and what was lost, with the traceback, once per place and exception type. The step goes on.
- `WakingLearningError` is always raised. It exists only under `NOWA_STRICT_LEARNING`, which promises to raise it; the broad handlers used to swallow it.

## 3. What changes

- **Outcome of a step.** The labile Q, the Go/NoGo tag and the outcome in the episode are written together or not at all. If they cannot be written, the rest of the step goes on as a step with an unknown outcome: no labile Q, no Go/NoGo tag, and no reward on the episode, so the sleep does not carry it into the cortex. A rating can still record the outcome later. The count of outcomes and the exploration change that follow are separate: if one of them fails, only that one is lost. What the step did before the record stays: the neuromodulators and the hippocampal signature have met the reward.
- **Rating.** If it cannot be recorded, `apply_feedback_to_last_experience` returns `updated=False`, the episode keeps the outcome and the waking tag it had, and the same rating can be given again. If only the replay metadata fails, the rating is learned, and the metadata comes from the recorded outcome.
- **A host that calls `Agent._record_known_outcome`,** as the demos do, gets `None` when the outcome was not recorded.
- **Slow affect.** A step that cannot be read is not queued for the sleep. Before, it was queued without emotion, awake at `1.0` and at age `0`.
- **Sleep.** An episode whose prediction error cannot be computed is left out of the whole sleep: no value, no Go/NoGo, no habit, no cortex. The forgetting of this sleep passes it by; the decay with time and the capacity of the hippocampus still apply. It stays open with its tag, and a later sleep learns it. The wait is a mark on the episode (`waits_for_deep_sleep`), it is saved with the agent, and the next `deep_sleep` that can read the episode ends it. A direct `sleep_cycle` in between, as in the light sleep of the Tamagotchi, leaves the episode alone and does not forget it: such a cycle learns only the values and the patterns and closes nothing, so the next night would learn them again. Before, the sleep broke off with the error. All episodes wait in the same way while the stability of the agent cannot be read. If an error comes up only later in the same sleep, the episode is closed without the value and the pattern of the replays that failed: its Go/NoGo and habit are already learned, and a later sleep would learn them twice.
- **Dopamine in sleep.** The strength of a pattern is capped before it is written. A failed cap used to leave the pattern above the cap.
- **External strategies.** An action with unreadable drives counts as one that names none. Before, it took away the drives of all the others.
- **`Agent.effective_action_value`** raises when the value cannot be read. Before, it returned the waking offset alone.
- **Swarm.** The signature of `reward_fn` is read before the call, as in part 1, and it is called once. If it fails or its answer is not a number, the agent gets no reward: the outcome is unknown. `None`, `NaN` and infinity are read as in `Agent.step`: `None` and `NaN` are unknown and no error, an infinite reward is `1` or `-1`.

Without errors nothing else changes. Only `None`, `NaN` and infinity from a `reward_fn` are read in a new way; all three were a known `0`. Nothing in this repository sets a `reward_fn`.

## 4. The values that stay, and what they stand for

| Place | Value after an error | Counterpart |
| --- | --- | --- |
| Prediction error of a replay | `0.0` | No phasic dopamine: the synapse does not change |
| Tag at capture | `0, 0` | A tag that is not captured is lost. The sleep step still learns from the known outcome |
| Affective gain at encoding | `1.0` | No modulatory signal: the unmodulated rate |
| Acetylcholine of the step | The current level | A concentration stays when nothing changes it |
| Causal credit in replay | None (distance `1.0`, stability of the action `0.0`) | What is not known links nothing |
| Gate of the value certainty | Closed (variance `inf`) | An estimate of unknown certainty is not consolidated |
| Stability of the agent, lost in the middle of a sleep | `0.0`: the slowest value learning | An agent of unknown stability learns as an unstable one |
| State in the replay limit | None: the limit counts by the action alone | Traces that nothing tells apart share one limit |
| Drives of a strategy | None named | An action without a predicted effect on the drives |
| Value of an action in a choice or a plan | `0.0`, changed in [part 3](issue-15-decision-errors.en.md) | An action without a learned value, as one never tried |
| Exploration change after a replay | `0.0` | No signal, exploration at its baseline |
| Chains formed in the cycle | `0` | A count for the statistics, not a parameter |

## 5. Not in this part

- The handlers of decision and affect outside learning: the choice pipeline in `Agent.step`, planning, the autonomous runtime, `evaluate_internal` in `src/autonomous_organism.py`. That is part 3. The value of an action in a choice and in planning is here only because it is read by the same function. The handler around the whole planning still swallows its error, in the strict mode too.
- The tick of the swarm. It isolates a failing agent and names it in a `RuntimeWarning`, in the strict mode too.
- Handlers that read optional data: done in [part 5](issue-15-silent-handlers.en.md). Those of `storage.py`: in [part 6](issue-15-host-side-errors.en.md). Those of the window `src/gui.py`: in [part 7](issue-15-window-errors.en.md).
- Other numbers that are not finite. They raise no exception, so no handler sees them. Done in [part 4](issue-15-host-inputs.en.md).
- `Agent._remember_bg_outcome` and `Agent._apply_outcome_to_habits` have such handlers, but nothing calls them. [Part 5](issue-15-silent-handlers.en.md) made them report.
- In this part a swarm without `reward_fn` still gave every agent a known outcome of `0` on each tick. [Part 3](issue-15-decision-errors.en.md) makes it unknown.
