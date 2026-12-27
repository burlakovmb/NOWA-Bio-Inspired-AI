# Issue #15, part 3: an error in a decision is visible, and the lost input is not replaced with a made-up signal

Русская версия: [issue-15-decision-errors.ru.md](issue-15-decision-errors.ru.md)

Part of #15. Baseline: [part 2](issue-15-learning-errors.en.md), which brought `src/error_guard.py` and `NOWA_STRICT_ERRORS`.

Code: `src/agent.py`, `src/autonomous_organism.py`, `src/hippocampal_imagine_engine.py`, `src/prediction_layer.py`, `src/selector.py`; for section 5 also `src/sleep.py`, `src/experience.py`, `src/swarm.py`. Tests: `tests/test_issue_15_decision_errors.py`, for section 5 also `tests/test_issue_15_learning_errors.py`. Results: [QA report](../qa/issue-15-decision-errors.en.md).

---

## 1. The problem

The choice in `Agent.step`, planning, imagination and the autonomous life have the same broad handlers as the learning path had. The agent went on without an input of the decision and said nothing. In some places it went on with a signal that nobody had sent:

| What failed | What the code went on with |
| --- | --- |
| The affective weights of a choice | Caution `0`: a fearless agent. At rest the caution is `0.65` |
| The same for organs that write or cannot be undone | The full pressure, nothing holds the action back |
| Conflict monitoring, before it read the stress | Stress `0` in the choice between habit and deliberation |
| The arbitration between habit and deliberation | Uncertainty `0`, reliability `1`: sure of a choice it had not weighed |
| The selector, when it also has a working `choose` | The answer of `choose` with the full pressure `1` |
| The pressures or the basal ganglia in an imagined choice | The next way to an action (`propose`, `choose`, the hypothesis itself), past the gate |
| The stability of the learned actions or the causality of the last sleep | Reliability `1` |
| The certainty of an episode in planning | Full certainty: the plan changed the choice |
| The expected effect of an imagined action | Relief of the active drive by `0.10` |
| A tick of the autonomous life, a broken invariant included | An empty answer |

## 2. The rule

The rule of part 2, for a decision: **a lost input has no influence on the choice, and the agent does not act as if a signal had come.** If a value is needed, it is the resting state, the last known state, or "no action".

The errors are reported by `report_error`, as in part 2: `NOWA_STRICT_ERRORS=1` raises them, otherwise there is one warning in `nowa.errors` per place and exception type. Part 3 adds 56 places. Their names start with `Choice`, `Planning`, `Imagined`, `Prediction`, `Autonomy` and `Organism`.

## 3. What changes

- **Affect.** If the affective weights cannot be read, the caution (`0.65`) and the novelty seeking (`0.5`) of an affect at rest are used, in a choice and for organs.
- **Stress** is read before the conflict monitoring, so an error there does not hide it.
- **Arbitration.** After an error the habits decide, as before. The uncertainty and the reliability in the state of the agent keep their last values (`0` and `1` if there are none yet). The reliability also keeps its last value if the stability of the learned actions or the causality of the last sleep is lost, and the mode of the choice follows it. The next arbitration goes on from this mode. An arbitration that is switched off leaves the habits. After a failed arbitration the next one goes on from the last mode it chose itself.
- **Selector.** If `compute_pressures` fails, no action gets a cortical pressure, and no optimistic prior of a new context either. Habits, learned values and the gate decide, and the gate can stay closed. `choose` is asked only when a selector has no `compute_pressures` or its answer is not a mapping. The predictions and the strategy weights are added for all actions or for none. With `ActionSelector` such an error used to end the step.
- **Planning.** An episode whose state cannot be compared takes no part. Before, it had the similarity `0` and passed a threshold of `0`. In imagination an episode whose action cannot be read no longer opens the path of an action: it counted for every one. Later in a path, where the action does not matter, it still takes part. An episode or a learned value whose certainty cannot be read is uncertain.
- **Recalled affect.** After an error the impulses of an earlier step do not reach the commit of this one.
- **Temporal levels** get the affect of a step as a whole or not at all.
- **Imagined choice.** If the pressures, the proposal, the choice or the gate fail, the answer is `NO_ACTION`. If the effect of an action is unknown because of an error, no relief is expected.
- **Short signatures.** The signatures of `recall`, `evaluate_internal`, `compute_pressures` and, in an imagined choice, `choose` are read before the call, as in part 1, and the call is made once. A selector whose `compute_pressures` takes fewer arguments is asked with those it takes. Before, its pressures were never used. A `TypeError` of `evaluate_internal` is now in the failure log with its text, not as `signature_mismatch`.
- **Fewer handlers.** Two handlers around the affect axes in `Agent.step` are gone. They could not run: an axis that is not a number ends the step earlier.

Without errors nothing else changes in this section. Section 5 has two changes that do not need an error.

## 4. The values that stay, and what they stand for

| Place | Value after an error | Counterpart |
| --- | --- | --- |
| Affective weights in a choice | Caution `0.65`, novelty seeking `0.5`, speed `0` | Affect at rest |
| Affect in the pressure of the actions | The modifier of the older affect state, then `1.0` | An estimate from the last known affect; no modulation |
| Affect in an internal cycle and in a tick | Every axis `0` | Affect at rest |
| Stress | The last projected threat, then `0` | A state stays when nothing changes it; no aversive signal |
| Emotional regulation | Neutral factors | No modulation |
| Novelty sensitivity | The current one | A state stays when nothing changes it |
| Last prediction error in the conflict monitoring and the exploration change | `0` | No phasic dopamine |
| Recalled emotions, sequences, prediction, pattern completion, reward predictions | None | Nothing recalled |
| Neuromodulators in the prediction | `0`: its small default bias is left | No modulatory signal |
| Predictions and strategy weights in the pressures | None for all actions | No such signal |
| Learned value of one action in a choice | The worst value that was read, at most `0` | An option of unknown value promises nothing: choice under ambiguity is cautious |
| Learned value of an action in a plan | None, the remembered outcomes decide | Only what is recalled |
| Pressures of the selector | `0` for every action | No cortical input, the striatal habit is left |
| Stability of the actions, causality of the last sleep | None, the last reliability | Unknown: no part in the arbitration |
| Conflict monitoring | No control, the regulation alone | No conflict signal |
| Mode of the choice | Habitual | Without the prefrontal arbitration the habit controls |
| Uncertainty and reliability | The last ones | An estimate stays when nothing updates it |
| Exploration change | `0` | No signal, exploration at its baseline |
| Planning | The pressures as they were | The choice without deliberation |
| Certainty in planning | `0` | Unknown is not certain |
| Cost in planning | None for all actions | The same for every action, so their order does not change |
| Value of the last imagined state | `0` | A state without a learned value |
| Key of an imagined state | Context, action and consequence as text | The state itself, without the learned generalization |
| Habits in an imagined choice | None | No habit |
| Imagined action after a failed pressure, proposal, choice or gate | `NO_ACTION` | The gate stays closed |
| Expected effect | No change of affect and drives | No prediction, no expected relief |
| Hypotheses, memories of a cycle | None | Nothing recalled |

An affect step, a memory decay or a sleep pressure that fails is lost for that tick: the state stays as it was. Without its evaluator a speech gets the relevance of the internal cycle, and without its words a placeholder text. If the autonomous life cannot start, the agent lives by its steps alone.

## 5. From the review of part 2

**The value of an action that could not be read.** It was `0` in a choice and in a plan. When every other action is known to be bad, `0` is the best value, so the error made the agent take an action that could be worse.

- In a choice it now counts as the worst value that was read, and never as more than `0`. The pressures decide between it and that action. If no value can be read, the pressures decide alone, as before. Leaving the learned values out for all actions, as is done with the predictions, would also drop the known bad ones.
- In a plan the value is one of two estimates, and the better one is taken. The lost one takes no part, the remembered outcomes are left.

**A swarm without `reward_fn`.** Every agent got a known outcome of `0` on each tick and learned that its action led to nothing. Nobody had measured it. The outcome is now unknown, as after a failed `reward_fn`. A host that rates the agent later is not affected by the ticks in between. A swarm with a `reward_fn` works as before. The colony does not use this tick.

**A night after direct cycles.** A direct `SleepManager.sleep_cycle` learns values and patterns and closes nothing, so the next `deep_sleep` learned them again. The Tamagotchi calls it in light sleep.

- Now the sleep goes on where it stopped: an episode that has been through `n` direct cycles joins the night after its first `n` cycles. It is replayed in as many cycles as in the night alone. Go/NoGo and the habits are learned by the night, as before.
- An episode adds its evidence to the cortex once, also over several direct cycles and after a night that broke off. After such a night the next one does not repeat the step of Go/NoGo and of the habits either.
- The count is on the episode (`learned_cycles`), with the revision of its outcome, and it is saved with the agent. An episode that the filter of a cycle rejected is not counted.
- A new rating starts from `0`. The variance gate lets it through, as it does after a whole night: the history holds both ratings, and that is a correction, not noise. The evidence of the earlier outcome stays in the cortex, also as after a whole night.
- A new episode after a direct cycle counts once, like the others. The night does not cluster it with those that the cycle has learned, so it forms or strengthens a pattern in the same way as on the next night.
- A whole night ends the count. A lesson that a host stored with a `reward` but without a committed outcome is not closed by any night, and every night learns it from the start, as before. The starting lessons of the Virtual company are of this kind.
- In biology this is one consolidation of one trace. Light sleep begins it and the night continues it. It does not start over.
- A direct cycle is still a slept cycle. The decay of Go/NoGo and of the habits, the effects of the neuromodulators, the temporal chains and the forgetting work in it as before. So after a nap a pattern is stronger by one dopamine step (`0.5148` against `0.5098` in the example of the QA report), and Go/NoGo of the earlier days are weaker by one decay. The cycles of a night that broke off were slept too: after two of them and the next night the strength is `0.5199`, as after two direct cycles and a night.
- Direct cycles without a night still replay an episode in each of them, and the learned values are the same as before: such a host has no other learning. The cortex counts the episode once here too. So the patterns of such a host are weaker than before: after four cycles `0.5222` for both, against `0.728` and `0.8295`.

## 6. Not in this part

- `internal_affect_apply_failed`, `internal_decision_eval_failed` and `affect_regulation_failed`. These three errors are already in the failure log of the organism, and an existing test expects the tick to go on. They stay so in the strict mode too.
- Small handlers around one number: of an episode, the caller or a part of the agent (the uncertainty in planning, one intent or one sequence bias of an action), and the statistics: the history for the fitness, the counts of imagined paths. Done in [part 5](issue-15-silent-handlers.en.md).
- Handlers around a number of a save, and those of optional parts, of snapshots for the windows, of `storage.py` and of the asynchronous environment. Done in [part 5](issue-15-silent-handlers.en.md), [part 6](issue-15-host-side-errors.en.md) and [part 7](issue-15-window-errors.en.md).
- The life cycle of the swarm (births, deaths, signals, context): `src/swarm.py`, near #24. Done in part 6.
- Inputs that are not finite numbers. They raise no exception. Done in [part 4](issue-15-host-inputs.en.md).
- `NO_ACTION` in imagination. Its effect is asked for like that of any action, and a healthy agent expects a relief of the drive from it. If a selector raises for an action it does not know, this is an error of the expected effect.
- The names of the neuromodulators in the prediction layer. It reads `DA` and `5-HT`, the snapshot gives `dopamine` and `serotonin`, so a healthy prediction does not see them either.
