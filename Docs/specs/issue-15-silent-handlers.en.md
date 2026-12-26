# Issue #15, part 5: the handlers inside the mind are no longer silent

Русский: [issue-15-silent-handlers.ru.md](issue-15-silent-handlers.ru.md)

Base: [part 4](issue-15-host-inputs.en.md). Parts 2 and 3 made the errors visible that changed learning and decisions as a whole, and left the "small" handlers around one number for later. This part does them.

Code: `src/agent.py`, `src/sleep.py`, `src/autonomous_organism.py`, `src/learning_guard.py`, `src/hippocampus.py`, `src/temporal.py`, `src/neuromodulators.py`, `src/external_interaction_layer.py`, `src/selector.py`, `src/value_layer.py`, `src/basal_ganglia.py`, the modules of affect, imagination and arbitration. Tests: `tests/test_issue_15_silent_handlers.py`. Results: [QA report](../qa/issue-15-silent-handlers.en.md).

---

## 1. The problem

The modules of the mind still had 171 handlers of the form `except Exception: pass` or `except Exception: value = 0.0`. Each turned an error into a value nobody had measured: an agent without an age, an episode without causality, a choice without uncertainty. The error reached neither the log nor the tests.

## 2. The rule

The rule is the one of parts 2–4: **no signal, no influence**, and the loss is reported.

| What the handler did | What it does now |
| --- | --- |
| Replaced or skipped the lost value | Calls `report_error` first: `NOWA_STRICT_ERRORS=1` raises the error, otherwise one record in `nowa.errors` per place and exception type. The fallback value is the same |
| A `try` around code that does not raise | The `try` is gone |
| `except Exception` for one known case | A narrow type and a comment that says what it means |
| A second call with fewer arguments after a `TypeError` | The signature is read before the call and the call happens once, as in [part 1](issue-15-type-error-retries.en.md) |

`None` where a number is simply not given is no error: the default is used without a record. Text that cannot be read as a number is an error.

The first test reads the source code and fails on any new broad handler that is silent.

## 3. What changed in the behaviour

None of this concerns a healthy agent (section 3 of the QA report).

- **Numbers of an episode in sleep.** One function reads them, `SleepManager._episode_number`. `NaN` and infinity mean "unknown". Before, `NaN` in `replay_salience` became the largest salience, because `max(0.0, min(1.0, nan))` is `1.0`.
- **The salience of an episode with an unknown reward** is no longer lost. Before, `reward = None` made it `0` even when `replay_salience` was written.
- **The fingerprint of the stable tier** (`learning_guard.stable_fingerprint`) raises if a layer cannot be read. Before, the layer was replaced with an empty one, and the fingerprint said "nothing changed" about something it had not seen.
- **A direct `hippocampus.store`.** `NaN` in `intensity` is the usual strength `1.0`, not the largest one `2.0`. `NaN` in `encoding_strength` is the strength of the episode itself. Infinity is the end of the range.
- **`TemporalLevels.log`.** A level that is `NaN` was not measured, the last known one stays. Before, it stayed in the baseline forever.
- **The simulation of the external layer** is called once. Before, a `TypeError` inside it started it again with another form of the argument.

## 4. Fallback values worth knowing

They are the same as before. Now each has a record in the log.

| Lost | What is used | What it means for the agent |
| --- | --- | --- |
| The entropy of a choice | `0` | The choice counts as certain |
| The age of an emotional episode | `0` | The episode counts as new |
| The level of acetylcholine in sleep | `0` | As in deep sleep |
| A number in the modules of affect | `0` | No contribution of this axis |
| Imagined paths that were read in part | The other paths | The unread path takes no part |

To change the first two to "unknown" means to change the formulas that read them. That is not in this part.

## 5. Not in this part

- `src/storage.py`, the swarm, the agent factory, the fitness and the tool body (`src/mcp_body/`), the window `src/gui.py`. The window is done in [part 7](issue-15-window-errors.en.md), the rest in [part 6](issue-15-host-side-errors.en.md).
- `affect_regulation_failed` in the autonomous life: the error is already in the failure journal of the organism. The two next to it, `internal_affect_apply_failed` and `internal_decision_eval_failed`, go to the same place, and without a journal to `nowa.errors`.
- `src/data_loader.py`: the name of the file and the error are printed to the console.
- Narrow handlers `except (TypeError, ValueError)` around one conversion.
