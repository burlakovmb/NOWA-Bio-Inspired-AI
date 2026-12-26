# Issue #125: a functional self-model. Terms, signals, gates, and phase 1

Русская версия: [self-model-roadmap.ru.md](self-model-roadmap.ru.md)

This is the specification that phase 0 of #125 asks for, together with phase 1, the learning part of phase 2 (section 11) and the bench of phase 4 (section 12). The rest is described in the issue; only its inputs are fixed here.

Code: `src/forward_model.py`, `src/agent.py`, `src/sleep.py`, `src/experience.py`, `src/storage.py`, `src/learning_guard.py`. Tests: `tests/test_issue_125_forward_model.py`, `tests/test_issue_125_agency.py`. Bench: `tools/bench_issue_125.py`. Results: [phases 0 and 1](../qa/issue-125-forward-model.en.md), [phase 2](../qa/issue-125-own-outcome.en.md), [phase 4](../qa/issue-125-mirror-analog.en.md).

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

Phase 1 records only. No choice, value, replay or random stream reads the model. Phase 2 lets the lessons read it, behind a setting (section 11). `agent.forward_model = None` switches it off.

`value_next_context_events`, which the values learn from, stays as it was: equal to the context of the episode. Replacing it would change healthy agents and is not part of this phase.

## 6. Saves

New optional sections of the agent state: `forward_model` and `awaited_episode_id`; new optional fields of an episode: `sensed_next_events`, `forward_learned`, and since phase 2 `self_attribution`, `contact_at_change`, `agency`. The format version stays `1`. A save without them loads with an empty model. A broken `forward_model` section is refused with `StateFormatError` before anything is loaded. The model is in `stable_fingerprint`.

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
| An act learns less from an outcome that comes without it | Contingency degradation: animals give up an act when its reward also comes for free. Lesions of the posterior dorsomedial striatum abolish it ([Yin et al. 2005](https://doi.org/10.1111/j.1460-9568.2005.04218.x)) |
| The world answers for what comes whatever the agent does | Controllability: animals learn whether an outcome depends on anything they do ([Maier, Seligman 2016](https://pmc.ncbi.nlm.nih.gov/articles/PMC4920136)) |
| An outcome is judged when it is felt, and only once | Dopamine neurons learn from the prediction error at the time of the reward ([Waelti, Dickinson, Schultz 2001](https://doi.org/10.1038/35083500)). In rats it is hard to take the blame back afterwards ([Urushihara, Miller 2010](https://doi.org/10.1037/a0016773)) |

One point is a rule of this project and not a finding about the cerebellum: the model learns only in sleep, because stable memory does (#13). The cerebellum also learns awake, and how much sleep adds to that is [still debated](https://pure.knaw.nl/ws/files/6165416/Canto2017TINS.pdf). On the recorded colony streams, learning at once and learning at night gave nearly the same prediction error.

That a scene with something new is judged at night, after the model has learned the day, is an engineering choice too: awake there is nothing to compare with yet. People revalue the past this way. In animals the evidence for it is mixed ([Miller, Witnauer 2016](https://pmc.ncbi.nlm.nih.gov/articles/PMC4729633)).

The numbers `0.3`, `0.05`, `0.02`, `0.0005` and `4096` are engineering choices. The forgetting after 3 nights by 15 % is taken from #112.

## 8. Gates

| Phase | Gate | State |
| --- | --- | --- |
| 0 | The bench writes the same log twice on one seed | See the QA report |
| 1 | Own changes get a higher attribution than changes from outside, clearly above a control with shuffled acts, on several seeds | See the QA report |
| 1 | The behaviour is that of `main` | See the QA report |
| 2 | Episodes are attributed in the right direction where the bench knows the cause | See the QA report of phase 2 |
| 2 | With the setting off the behaviour is that of phase 1 | See the QA report of phase 2 |
| 2 | With the setting on: less blame for the thunder, a dangerous act is avoided no worse, the colony is no worse. The exceptions are in section 10 | See the QA report of phase 2 |
| 4 | An own cue gets another reaction than a cue of another animal with the same statistics, on several seeds, with phases 1 and 2 on; with them off there is no difference | See the QA report of phase 4 |
| 4 | No code path reads a hidden mark "this is mine" | See the QA report of phase 4 |

## 9. Decisions of the owner

The issue leaves ten decisions open. This phase follows the answers proposed in the issue comment: a new module, record only, the copy of the executed act, no new genes, the model is saved. If one of them is decided otherwise, this phase changes with it.

## 10. Known limits

- **A cue known with one act only** does not show what comes without the act. If no cue of the scene does, the act takes the whole outcome, also when the world brings it. This is what happens without the setting.
- **An act that has turned bad** is given up later with the setting. For a strong pain the difference is small, for a weak one it is clear. One reason is that the act was preferred more before. The numbers are in the QA report of phase 2.
- **The same food for every act.** If one act is much more frequent than the others, it is preferred more for it, and the setting adds to this.
- **Little experience.** An animal of the colony commits about three episodes a minute. In half an hour it learns its own movement and its needs, but hardly anything about rare events.
- **One step back only.** A result that comes two acts later is credited to the wrong act or to the world. A fading trace of the last acts was tried and made other cases worse.
- **Habits without contrast.** An agent that always does the same in a situation cannot tell its act from the situation. The attribution then stays low, about 0.24, whether the act brings the change or not.
- **Direct cycles before the night.** A direct `sleep_cycle` forgets weak episodes (#151). The model learns at the start of the night, so it does not see them. A change of #151 has to keep this in mind.
- **Faint outcomes in rich contexts.** A lesson that comes once a night is kept if `0.3 · error / (2 · cues)` is at least `0.0005`. With the 13 cues of the richest colony context that is an error of about `0.045`.
- **A full model.** An animal reaches 4096 weights within an hour of colony life, and then the smallest go first. On recorded colony streams a limit twice as high gives the same attribution. If every weight in use is larger than a new one, the new one does not stay.
- **A night between two acts** is part of what followed the first one, if the host puts no act on the sleep.

## 11. Phase 2: what the act answers for

**The tags** are written with the setting on or off. They change nothing by themselves. The last episode of a day has no `self_attribution` yet, and an episode without a known outcome has no `agency`.

| Field of an episode | What it holds |
| --- | --- |
| `self_attribution` | The attribution of each change that followed the act |
| `contact_at_change` | The id of another agent perceived in contact when the change was sensed, if there was one. The host passes it as `contact_id`; the colony does. It needs no model |
| `agency` | How much of the known outcome the act answers for, from 0 to 1. It is judged once for each rating: when the outcome is felt, or in the night if the scene cannot be judged before |

**Agency** is `1 − anyway / max(|outcome|, 0.05 + max(expected, anyway))`, where only what goes in the direction of the outcome counts:

- `anyway` is what comes whatever the agent does. For each cue it is the world part plus the least of what everything else tried there brings: other acts, or doing nothing. So an act known to hurt does not excuse another one, as long as something else shows that the pain can be avoided.
- `expected` is what this act brings with these cues: the world part plus the weight of the act. It is less than `anyway` where everything else tried brings more than this act. Then `anyway` stands in for it, so the agency stays above `0`.
- An outcome larger than expected is the world's only as far as it was expected anyway. The rest is the act's. So a rare strong pain is learned almost whole, also where everything is a little unpleasant.

A cue met with this act only says nothing about the outcome without it and does not count. If no cue does, the agency is `1`: the act takes the outcome whole, as without the model. For this the model remembers doing nothing as tried, by the same rule as an act that changed nothing (section 4).

**When.** The outcome is judged when it is felt, by what was known then, and the night takes this over. If the scene has a cue the model has not met, or nothing to compare the act with, the tag stays open, and the night judges after the model has learned the day. Until then the known cues weigh the waking lesson: a known cause leaves little for a new one, and if nothing is known the lesson counts whole.

The act is the executed one, in the context of its episode, also when the rating comes later, from another place or under another name.

**The setting** `PlasticityConfig.learn_by_agency` is off by default. When it is on, three lessons are scaled by the agency: the waking Go/NoGo tag, the night step of Go/NoGo, and the rate of the habits. The outcome on the episode stays what it was.

- A habit keeps the sign of the real outcome. Learning it from "the outcome minus the world" was tried and spoiled the avoidance of a dangerous act: small differences around zero turned the sign over.
- An `intent_memory` of the host whose `apply_outcome` takes no `agency` is called without it and learns the outcome whole. The log says so once.
- The value `Q` is not scaled. It already learns from a prediction error.
- Recall and the cortex are not scaled either. Scaling the recall gave nothing in five small worlds and made one worse.
- Judging every outcome again at night was tried. The shared error of the night puts half of a new pain on the place. An act that had turned bad was then kept for days.
- The average of the other acts instead of the least was tried. It gains more where food also comes by itself. But acts already given up for their pain then speak for the next one that turns bad, and the runs of the colony scatter more.

## 12. Phase 4: an analog of the mirror test

A mirror test asks whether an animal takes what it perceives for itself. Chinchillas live by sound and smell, so here it is asked with sounds and traces. There is no mirror and no rule "this is you".

**State.** A bench and tests: `tools/bench_issue_125_mirror.py`, `Demo/Colony chinchillas/tests/test_issue_125_mirror.py`. Nothing changes in `src/` or in the demo, and the test cues exist only in the bench. Decision 8 of the owner, which tests there are and whether the cues may stay in the demo, is still open.

**Two tests**, in a free colony of six animals:

| Test | Own cue | The cue it is compared with |
| --- | --- | --- |
| Contingency | A sound that comes when the animal sets out to eat, to drink, to run in the wheel or to take a dust bath | A sound that comes when its partner does. Both are heard equally well, and the names are drawn anew for every animal |
| Trace | The scent signature the animal leaves where it begins to rest, to groom itself or to take a dust bath | The signature of each other animal. The animals learn from the traces they meet. For the comparison no trace is laid: the bench reads how new each signature would be at that place and moment |

A cue is sensed from the next tick on, by the animal that made it too. A trace lasts for 60 s and is smelled in its own zone only, as the scent marks of the colony are (#121). The bench has traces of its own: the marks of #121 are no cues of a context, so the forward model does not learn them, and no animal smells its own.

**The reaction.** Phase 1 records the attribution, but no reaction reads it. That is the gap this phase met, and it is filled in the test animal only (`Listener`): a cue that has just come is as new as a stranger, novelty `0.4`, less the share the animal takes for its own.

- For a sound the share is the attribution for the act just done.
- A trace may be older than this act. For it the share is the largest attribution over the acts the animal knows: could any act of mine have left it?

The weakening is given. What is learned is which cue is weakened. The animal gets the names of the cues and never compares them with its own signature.

**Biology.** A cricket does not hear its own song as loudly as another's: a copy of the command inhibits its hearing ([Poulet, Hedwig 2006](https://doi.org/10.1126/science.1120847)). One's own touch tickles less than another's ([Blakemore, Wolpert, Frith 1998](https://doi.org/10.1038/2870)). Dogs investigate their own scent otherwise than a changed or a foreign one ([Horowitz 2017](https://doi.org/10.1016/j.beproc.2017.08.001)).

**Limits.**

- It is a test of telling own from other, not of consciousness, and not of the mark test on a body.
- The difference shows in the novelty signal. Noradrenaline falls for both sounds, more for the own one, but ends up nearly equal for them. Whether the animal then chooses another act was not measured.
- Without the forward model there is nothing to weaken a cue by, so "off" gives equal novelty by construction. The controls that could have failed are the shuffled acts, the exchanged signatures and the own sound without the own act. The attribution does not read the setting of phase 2, so the share of phase 2 in the result is not separated.
- The partner's sound is claimed too, by about a quarter to a third.
- A cue is told apart only if it depends on the act. A sound of every change of the zone was tried first. The animals change the zone in almost every bout, so the sound came after every act, and the partner's sound was weakened more than the own one.
- A strange scent is weakened too, by a half. For a trace the largest of many small attributions is taken, and it is seldom zero.
