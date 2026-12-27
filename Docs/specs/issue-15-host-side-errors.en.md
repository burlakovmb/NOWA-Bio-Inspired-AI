# Issue #15, part 6: errors around the agent — saves, swarm, factory, tool body

Русский: [issue-15-host-side-errors.ru.md](issue-15-host-side-errors.ru.md)

Base: [part 5](issue-15-silent-handlers.en.md). It made the errors inside the mind visible. This part does the same for the code around it: the code that saves the agent, raises a population, evaluates the fitness and connects the agent to tools.

Code: `src/storage.py`, `src/state_codec.py`, `src/swarm.py`, `src/agent_factory.py`, `src/fitness.py`, `src/population_observer.py`, `src/hippocampus_seeder.py`, `src/mcp_body/`. Tests: `tests/test_issue_15_host_side_errors.py`. Results: [QA report](../qa/issue-15-host-side-errors.en.md).

---

## 1. Problem

13 modules had 155 silent handlers. The host of the agent saw the consequences, and nobody saw the cause:

- a layer that was not saved looked like a layer the agent never had;
- a failed birth looked like a pair that did not fit;
- a tool whose risk could not be read looked harmless.

## 2. Rule

The same as in part 5: `report_error` comes first in the handler. `NOWA_STRICT_ERRORS=1` raises the error. Otherwise `nowa.errors` gets one record per place and exception type, and the work goes on without the lost part.

A repeated call with other arguments after a `TypeError` is replaced by reading the signature, as in [part 1](issue-15-type-error-retries.en.md). A function of the host is called once.

## 3. What changed in the behavior

Healthy work does not change: the save file is the same to the byte (section 3 of the QA report).

**Saving and loading**

- Every part is saved on its own. Before, nine parts (the basal ganglia, the waking tags, the age, the model of its own acts, the trajectory, the counters, the sleep pressure, the autonomous life and the imagination) shared one `try`: an error in one silently took all the following ones out of the save.
- A damaged part does not stop the others when loading, as before. Now the log names it. An older save that does not have the part yet is no error and leaves no record.
- A save whose episodes, patterns, list of actions or model of the own acts are malformed is still refused as a whole, before anything is loaded.
- A `NaN` in a save is visible now: one record when saving and one when loading. The strict mode does not refuse the save: the agent of the user is in the file.
- A field of the agent that is `NaN` counts as not saved, as in an older save that does not have the field. Before, the clamps made the largest value of it: a cortisol that was `NaN` came back as `1`. A list with a `NaN` in it counts as not saved as a whole: a weight means nothing without its place, and a window of samples fills again. A learned value that is `NaN` is lost alone, and the others stay. An episode and a cortical pattern keep their `NaN`; the sleep reads it as unknown.

**Swarm**

- An error in the resources leaves the share of the last tick. Before, the share became `1.0`: a broken ecology fed everyone in full.
- The own inheritance of a child is called once. Before, it was called again without the father after an error, and whatever the first call had done was inherited twice.
- Every step of a birth reports its own error.
- `context_events_fn` is called once, in the form it takes. A function of one parameter gets the agent, and one whose parameter is named `agent_id` gets its name. Before, the second form was found by a repeated call after a `TypeError`.
- A single string in `context_override` is one event and not its letters.
- An agent that fails in its tick is still skipped with `warnings.warn`. The others live on.

**Tool body**

- `ApprovalGate`: if the risk of a tool cannot be read from the registry, the action waits for a person. Before, the risk named by the proposer was taken, and the action could run at once. A tool that is simply not in the registry passes as before.
- `apply_impulses` applies an impulse once. Before, a `TypeError` inside the affect sent the same impulse up to two more times. An affect that takes no impulse at all is named in the log.
- The encoder of the host and the sleep scheduler are called once, in the form they take.

## 4. Fallback values worth knowing

They are the same as before. Now each leaves a record in the log.

| Lost | Taken instead |
| --- | --- |
| A criterion of the fitness | `0` |
| The genes of an organ read back from an agent | The defaults |
| The chosen crossover | The arithmetic one |
| The epigenome of the parents | Empty: the child inherits no experience |
| An agent in the mean of the population | Left out of the mean |

## 5. Not included

- The window `src/gui.py`: [part 7](issue-15-window-errors.en.md).
- Repairing a `NaN` inside an episode or a cortical pattern of an old save. The right value is unknown, so loading only warns.
- The handlers that already warn: `warnings.warn` in `src/agent_factory.py` and `src/swarm.py`, a log record with the traceback in `src/hippocampus_seeder.py`.
- The own handlers of the projects in `Demo/`.
