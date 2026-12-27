# Issue #15, part 1: a learning or decision call is not repeated on TypeError

Russian: [issue-15-type-error-retries.ru.md](issue-15-type-error-retries.ru.md)

Part of #15. Does not close it. Baseline: `c23bb87` (main).

Code: `src/call_compat.py` (new), `src/agent.py`, `src/hippocampus_seeder.py`, `src/mcp_body/feedback.py`, `src/swarm.py`; in the demos `nowa_validation` (Warriner Validation) and `nowa_body` (Virtual company). Tests: `tests/test_issue_15_type_error_retries.py` and the tests of both demos. Results: [QA report](../qa/issue-15-type-error-retries.en.md).

---

## 1. Problem

A host or a test may replace a core component with an object whose method takes fewer arguments. The core found that out by calling the method and, on `TypeError`, calling it again with fewer arguments. A `TypeError` raised *inside* the method looks the same, so the call ran again without the arguments that matter.

What that did on `c23bb87`:

| Call | On an inner `TypeError` |
| --- | --- |
| `Agent.step` → `hippocampus.store` | The episode is stored with `reward=0.0`. If the error comes after the episode was added, the step leaves 2 or 3 copies of it |
| `Agent` → `basal_ganglia.process` | A second selection without `exploration_bias`, `decision_threshold_shift`, `habit_gain_scale`, `response_speed`, `caution`, `visit_counts` |
| `Agent` → `selector.choose` (a selector without `compute_pressures`) | Up to two more calls, without `prediction_pressure`, then without `temporal_chains_bias` |
| `HippocampusSeeder` → `store`, `reinforce` | The seed episode is stored without its reward |
| `mcp_body.feedback` → `store` | A rejection is stored without its reward |
| `SwarmEnvironment` → `agent.step`, `agent.sleep` | The whole step runs again, without the reward |
| Warriner Validation → `agent.step`, `store`, `reinforce` | The same: the step or the episode without the reward |
| Virtual company → `agent.step` (`GuidedAgent`), `store` (lessons) | A `decision_only` step runs again as a full step and writes an episode; a lesson is stored without its reward |

The other example of the issue, `reward=None` that silently disables the neuromodulator update and the emotional trace, no longer happens: since #36 `Agent._coerce_step_reward` turns it into "outcome unknown".

## 2. Solution

`src/call_compat.py` reads the signature before the call:

- `accepted_kwargs(func, kwargs)` returns the arguments that `func` takes. The names are cached per function, because the agent asks on every step. Each set of dropped names is logged once as a warning (`nowa.call_compat`).
- `accepts_call(func, *args, **kwargs)` tells whether a call fits the signature. The swarm uses it to choose between `step(context, reward=...)`, `step(context)` and `step()`, and in the same way for `sleep`.

If the signature cannot be read, everything is passed. The call happens once, and an error raised inside it is not caught here.

The Warriner demo also runs without the core, on its own stand-ins. They take every argument, so there `accepted_kwargs` is a plain copy; an agent of your own with a shorter `step` needs the core.

`Agent.step` (except with `decision_only`) and `commit_executed_transition` forget `last_episode_id` when they start. If the step fails, or `store` returns nothing, a later rating without an episode id finds no episode (`updated=False`). Before, it went to the episode of an earlier step.

## 3. What changes for a host

- A `TypeError` raised inside `store`, `process` or `choose` leaves `Agent.step`, as a `ValueError` or a `RuntimeError` from the same place already did. In the swarm the tick reports it with its usual warning and goes on to the next agent.
- The seeder and the approval feedback still skip an episode that could not be stored, but now they log it. Before, a `TypeError` left an episode without its reward, and any other error left nothing, both without a message.
- `commit_executed_transition` stores through the same code, so the error leaves it as well. The appraisal of that step (affect, neuromodulators) has already been applied by then, as with a `ValueError` before.
- An object with a shorter signature works as before and gets every argument it takes. The names it does not take are logged once; the swarm picks a shorter call without a message, as before. A `process` that lacked one of the six optional arguments used to lose all six.
- The signature must tell the truth. A wrapper such as `lambda *a, **kw: short(*a, **kw)` or a `MagicMock(side_effect=short)` promises to take everything, so it gets everything, and the `TypeError` of `short` now reaches the caller. Such a wrapper should use `functools.wraps(short)` or a signature of its own.
- With the core's own components nothing changes.

## 4. Not in this part

- The broad `except Exception` handlers in `src/agent.py` and `src/sleep.py`, and the strict mode proposed in the issue. Done in [part 2](issue-15-learning-errors.en.md), [part 3](issue-15-decision-errors.en.md) and [part 5](issue-15-silent-handlers.en.md).
- `SwarmEnvironment._resolve_reward` still tries `reward_fn` with fewer and fewer arguments; if every try fails, the reward is `0.0`. It hides every other error too, so it belongs with the handlers above. The same goes for `evaluate_internal` in `src/autonomous_organism.py`. Both done in part 3.
- The remaining `except TypeError` retries do not call `Agent.step`, `store`, `reinforce`, `process` or `choose`. They are around encoders, factories, callbacks, `mark_slept`, affect input (`apply_impulses`, `AffectiveSpace.step`), `recall` in `src/autonomous_organism.py`, `get_age_fraction` in the colony observer and `PressureKnob.update_waking` in the Virtual company lab. None are left in `src/` after [part 6](issue-15-host-side-errors.en.md).
- `Agent._apply_outcome_to_habits` has the same retry, but nothing calls it. Gone in [part 5](issue-15-silent-handlers.en.md).
