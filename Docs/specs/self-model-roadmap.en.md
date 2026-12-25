# Issue #125: a functional self-model. Terms, signals, gates, and phase 1

Русская версия: [self-model-roadmap.ru.md](self-model-roadmap.ru.md)

This is the specification that phase 0 of #125 asks for, together with phase 1. Phases 2–5 are described in the issue; only their inputs are fixed here.

Code: `src/forward_model.py`, `src/agent.py`, `src/sleep.py`, `src/experience.py`, `src/storage.py`, `src/learning_guard.py`. Tests: `tests/test_issue_125_forward_model.py`. Bench: `tools/bench_issue_125.py`. Results: [QA report](../qa/issue-125-forward-model.en.md).

---

## 1. The problem

The agent remembers what it did and what it got. It does not know what would have come anyway. An outcome is credited to the act that was running, so after thunder that hurts whatever the animal does, foraging looks bad.

Two things were missing:

- **What followed.** An episode had the context before the act. The context after it was stored equal to the one before, because no host passes a `consequence`. In the colony the two differ in 94–96 % of the episodes.
- **What was expected.** Nothing predicted the next context, so there was nothing to compare it with.

## 2. Terms

| Term | Meaning |
| --- | --- |
| Change | The events that came and went between the context of an episode and the context of the next one |
| Efference copy | The act the body executed. If the body replaced the decision, the copy is of the executed act |
| World part | What the model expects in this situation whatever the agent does |
| Own part | What the executed act adds to that |
| Attribution | How much of a change the act brought, from 0 to 1. It is a graded, learned number, not a label |

## 3. The forward model

A row is one input: a cue of the context (world part), or a cue together with the executed act (own part). It holds weights to the events it predicts.

**Prediction.** The sum of the active rows. An event that comes is `+1`, one that goes is `−1`, no change is `0`. The outcome of the act is predicted by the same rows, next to the events.

**Learning.** One error for all active rows: `step = 0.3 · (what came − what was expected) / number of active rows`. The cues and the act compete for it, so a cue that already explains the change leaves nothing for the act. An error below `0.02` makes no new connection, but still corrects those that exist.

**Own and world.** For each cue the own part is the weight of this act minus the average over the acts tried with the same cue and doing nothing. The world part is the rest, so the two add up to the prediction. Acts that never met the cue say nothing about it. An act never tried with a cue has no own part there. `NO_ACTION` has no efference copy, so nothing that follows it is the agent's own.

**Attribution** of one change: `own / (0.05 + own + world)`. Only the parts that point in the direction of the change count, and `own` counts at most as much as the whole prediction. The two can cancel: where another act switches the light off, waiting looks as if it kept the light on. A change that nothing predicted has the attribution `0`: the act did not predict it. For the same reason a newborn agent claims nothing.

Nothing in the code says which event belongs to whom. There is no table, no `self` token, and no access to the true cause.

## 4. When it learns

- **Awake** the previous episode of the trajectory gets the context that really followed it (`sensed_next_events`). The model is only read: `Agent.last_self_attribution` holds the attribution of each change. After a terminal step nothing follows. If the previous episode is already forgotten, the link is dropped. The same happens if the host has stored another episode in between without `commit_executed_transition`, for example with `hippocampus.store`.
- **In sleep**, before the cycles, every episode still in the hippocampus teaches two things once: what followed the act the body did, and the outcome. `forward_learned` on the episode says what it has taught, so a night that broke off does not teach it again. The last act of the day has no next context yet and teaches it in the next night. A rating that changed later is a new lesson about the outcome.
- **At the end of a night** the model forgets by the rule of the cortex (#112): a row not met for more than 3 nights loses 15 % a night, and a weight below `0.0005` is dropped. An act that changed nothing here is remembered as tried for the same 3 nights. Above 4096 weights the smallest go first. This also happens inside a night after every 4096 new weights, so contexts that never repeat cannot fill the memory. Until the night ends, a full model can hold about twice as many.

A host that calls only `sleep_cycle()` never closes a night, and its model does not learn, as with the rest of the once-per-night pass.

## 5. What it does not do

Phase 1 records only. No choice, value, replay or random stream reads the model. `agent.forward_model = None` switches it off.

`value_next_context_events`, which the values learn from, stays as it was: equal to the context of the episode. Replacing it would change healthy agents and is not part of this phase.

## 6. Saves

New optional sections of the agent state: `forward_model` and `awaited_episode_id`; new optional fields of an episode: `sensed_next_events`, `forward_learned`. The format version stays `1`. A save without them loads with an empty model. A broken `forward_model` section is refused with `StateFormatError` before anything is loaded. The model is in `stable_fingerprint`.

The colony does not save the memory of its animals, so it does not save the model either.

## 7. Biological basis

| Mechanism | Analogue |
| --- | --- |
| Predicting what follows an act from a copy of the command | Forward models of the cerebellum ([Wolpert, Miall, Kawato 1998](https://wolpertlab.neuroscience.columbia.edu/sites/default/files/content/papers/WolMiaKaw98.pdf)) |
| A row for "this cue with this act" | Cerebellar granule cells that get both a sensory input and a copy of the motor command ([Huang et al. 2013](https://elifesciences.org/articles/00400)) |
| One error for all active rows | The climbing fibre, one teaching signal for the active synapses (Marr, Albus, Ito) |
| A known cue leaves nothing for a new one | Blocking (Kamin 1969) |
| Own part against the acts tried in the same place and doing nothing | Sensitivity to contingency: the difference between acting and not acting |
| Attribution as a ratio with a constant | Divisive normalization ([Carandini, Heeger 2012](https://pmc.ncbi.nlm.nih.gov/articles/PMC3273486)) |
| Unused rows fade | Disuse, as in the cortex (#112) |

One point is a rule of this project and not a finding about the cerebellum: the model learns only in sleep, because stable memory does (#13). The cerebellum also learns awake, and how much sleep adds to that is [still debated](https://pure.knaw.nl/ws/files/6165416/Canto2017TINS.pdf). On the recorded colony streams, learning at once and learning at night gave nearly the same prediction error.

The numbers `0.3`, `0.05`, `0.02`, `0.0005` and `4096` are engineering choices. The forgetting after 3 nights by 15 % is taken from #112.

## 8. Gates

| Phase | Gate | State |
| --- | --- | --- |
| 0 | The bench writes the same log twice on one seed | See the QA report |
| 1 | Own changes get a higher attribution than changes from outside, clearly above a control with shuffled acts, on several seeds | See the QA report |
| 1 | The behaviour is that of `main` | See the QA report |
| 2 | Episodes are attributed in the right direction where the bench knows the cause | Next |

## 9. Decisions of the owner

The issue leaves ten decisions open. This phase follows the answers proposed in the issue comment: a new module, record only, the copy of the executed act, no new genes, the model is saved. If one of them is decided otherwise, this phase changes with it.

## 10. Known limits

- **Little experience.** An animal of the colony commits about three episodes a minute. In half an hour it learns its own movement and its needs, but hardly anything about rare events.
- **One step back only.** A result that comes two acts later is credited to the wrong act or to the world. A fading trace of the last acts was tried and made other cases worse.
- **Habits without contrast.** An agent that always does the same in a situation cannot tell its act from the situation. The attribution then stays low, about 0.24, whether the act brings the change or not.
- **Direct cycles before the night.** A direct `sleep_cycle` forgets weak episodes (#151). The model learns at the start of the night, so it does not see them. A change of #151 has to keep this in mind.
- **Faint outcomes in rich contexts.** A lesson that comes once a night is kept if `0.3 · error / (2 · cues)` is at least `0.0005`. With the 13 cues of the richest colony context that is an error of about `0.045`.
- **A full model.** An animal reaches 4096 weights within an hour of colony life, and then the smallest go first. On recorded colony streams a limit twice as high gives the same attribution. If every weight in use is larger than a new one, the new one does not stay.
- **A night between two acts** is part of what followed the first one, if the host puts no act on the sleep.
