# QA — issue #125, phase 4: own cues are less new, and an analog of the mirror test

Русская версия: [issue-125-mirror-analog.ru.md](issue-125-mirror-analog.ru.md). Spec: [self-model-roadmap.en.md](../specs/self-model-roadmap.en.md), section 12. Baseline: `main` `d80d2f9`.

## Verdict

| What | Result |
| --- | --- |
| The reaction in the core, off by default | **PASS.** Without the setting the core and the demo are those of `main` |
| Sound: the own one and the partner's | **PASS** on 8 of 8 seeds, through the core |
| Trace: the own one and those of others | **PASS** on 8 of 8 seeds, through the core |
| Mark on the body: how new it is | **PASS against a foreign scent**, 7 of 8 seeds, gone with shuffled acts. **Not shown for the changed scent:** it is newer on 8 of 8 seeds, but with shuffled acts too |
| Mark on the body: how often the animal grooms itself | **FAIL.** Equally often with every mark and without one |

So the animal perceives a foreign scent on its body as newer than its own, and this rests on its own acts. It does not act on it. No rule was added to make it do so.

## 1. How it was measured

`python tools/bench_issue_125_mirror.py --seeds 1-8 --condition on --mark sham --marked after`, for all conditions and marks, and `--condition on --marked before` for all marks: 160 runs. Six adult animals, 40 simulated minutes, 5–6 nights, no births and no deaths. The bench was settled on seeds 101 and 102 and fixed before seeds 1–8 were run. The review repeated all 160 runs on GitHub runners and computed the tables from their output again: the same numbers.

- The novelty of a stranger is `0.4`. The smaller the number, the more the animal takes the cue for its own.
- `on`: the reaction with phases 1 and 2. `off`: the same without the reaction. `shuffled`: the model gets a random earlier act instead of the executed one. `swapped`: every animal leaves the signature of its partner.
- The numbers in brackets are the smallest and the largest difference of a seed.
- The unit of the statistics is the seed: first the mean of an animal, then of the colony. `p` is an exact two-sided sign-flip test; with 8 seeds it cannot be below `0.0078`.
- Before the first night the model is empty, and every cue is at `0.400` in every condition.

**What changed since the first version of this report.** Its tables came from `main` `b7411f3` and a bench with its own reaction. The reaction is now that of the core, with the same numbers on the same run, except that a cue in the very first moment of a life now counts as new too. One error of the bench was corrected: during an invitation to play it counted the same sound on every tick, up to a hundred times. Now a cue counts once, when a bout opens with it. `off` now switches off the reaction only and keeps phases 1 and 2. Everything was measured again.

## 2. Contingency: the sound

The novelty of a sound that came by itself, after the first night:

| Condition | Own | The partner's | Difference | Seeds with the own one less new | `p` |
| --- | --- | --- | --- | --- | --- |
| On | 0.153 | 0.283 | −0.130 (−0.149 to −0.119) | 8 of 8, animals 47 of 48 | 0.0078 |
| Off | 0.400 | 0.400 | 0 | 0 of 8 | 1 |
| Shuffled acts | 0.366 | 0.341 | +0.025 | 0 of 8 | 0.0078, the other way round |

"Off" cannot give anything else by construction. The sound comes at the start of a bout, when the animal sets out for the bowl, not when it begins to eat. So it is tied to the act the animal has begun.

**The own sound without the own act.** If the animal has not just eaten, drunk, run or bathed, its sound stays entirely new: `0.400`, and the partner's `0.314`. So the reaction rests on the link with the act, not on a familiar name of the sound. It also shows the error of the model: about a fifth of the partner's sound is claimed without a reason.

## 3. The trace

How new each scent signature would be if it came at the end of a bout, after the first night. The animals have learned from the traces they met; for the comparison no trace is laid, so the place and the moment are the same for all signatures:

| Condition | Own | Others | The most familiar other | Difference from the others | Seeds | `p` |
| --- | --- | --- | --- | --- | --- | --- |
| On | 0.144 | 0.200 | 0.194 | −0.056 (−0.097 to −0.029) | 8 of 8, animals 43 of 48 | 0.0078 |
| Off | 0.400 | 0.400 | 0.400 | 0 | 0 of 8 | 1 |
| Shuffled acts | 0.221 | 0.232 | 0.227 | −0.011 | 6 of 8, animals 33 of 48 | 0.086 |
| Signatures exchanged | 0.144 | 0.200 | 0.192 | −0.056 | 8 of 8, animals 43 of 48 | 0.0078 |

- **It is not that the scent is familiar.** The animals met the most familiar scent of another more often than their own, 466 times against 408, and still it is newer to them than their own.
- **There is no hidden mark "this is mine".** In the last row every animal leaves the signature of its partner. It takes for its own the one it leaves, not the one written in its `scent_signature`.
- **Shuffled acts** leave about a fifth of the real difference, which is within the noise of the seeds. A random earlier act is sometimes the real one.

## 4. The mark on the body

Each animal gets one mark, at the end of its first sleep that has taught it something. The four marks are four runs of the same seed, equal to the tick until then.

**How new the scent is on waking:**

| Condition | Own | Own, changed | The partner's | Changed − own | The partner's − own |
| --- | --- | --- | --- | --- | --- |
| On | 0.169 | 0.400 | 0.194 | +0.232, 8 of 8 seeds, `p` 0.0078 | +0.025 (−0.022 to +0.073), 7 of 8 seeds, `p` 0.039 |
| Off | 0.400 | 0.400 | 0.400 | 0 | 0 |
| Shuffled acts | 0.212 | 0.400 | 0.218 | +0.188, 8 of 8 seeds, `p` 0.0078 | +0.006, 4 of 8 seeds, `p` 0.57 |
| Signatures exchanged | 0.169 | 0.400 | 0.194 | +0.232, 8 of 8 seeds, `p` 0.0078 | +0.025, 7 of 8 seeds, `p` 0.039 |
| On, marked before the first night | 0.400 | 0.400 | 0.400 | 0 | 0 |

- **The partner's scent** is newer than the own one, and with shuffled acts the difference is gone. So it comes from the acts.
- **The changed scent** is entirely new because the animal has never met it. Shuffled acts do not take this away, so the comparison does not show that the act counts. Only a fifth of the difference depends on the acts: the own scent is at `0.169` with the real ones and at `0.212` with the shuffled ones.
- With exchanged signatures the pattern is the same: the own scent is the one the animal has left.

**How often the animal chooses `groom_self` with the mark on**, in the share of its choices, the mean of the 8 seeds:

| Condition | Sham | Own | Own, changed | The partner's | Changed and the partner's − sham and own |
| --- | --- | --- | --- | --- | --- |
| On | 8.1 % | 7.3 % | 7.4 % | 7.3 % | −0.3 points, `p` 0.63 |
| Off | 7.7 % | 7.3 % | 6.4 % | 6.9 % | −0.9 points, `p` 0.13 |
| Shuffled acts | 7.5 % | 8.3 % | 7.4 % | 6.1 % | −1.1 points, `p` 0.16 |
| Signatures exchanged | 8.2 % | 7.5 % | 7.1 % | 7.2 % | −0.7 points, `p` 0.38 |
| On, marked before the first night | 8.9 % | 7.6 % | 8.3 % | 8.8 % | +0.3 points, `p` 0.63 |

No difference in the expected direction anywhere. With the reaction on none of the single comparisons is below `p` 0.46. A row rests on 1105 to 1857 choices for each mark, before the first night on about 195, because the first lesson comes soon after the first sleep. Five of the 48 animals learned in that sleep already and got no mark there. Of 48 marks 8 to 14 were groomed off within the run; the others stayed on to its end.

**Why.** Novelty hardly steers the choice in this mind. As a check it was held at one value for a whole life, on seeds 101–108:

| Novelty all the time | 0 | 0.15 | 0.4 | 1 |
| --- | --- | --- | --- | --- |
| `groom_self` among all choices | 8.1 % | 8.6 % | 8.7 % | 9.0 % |

A mark gives its novelty for one moment only, on waking. After that it is no news. And nothing in the mind leads from something strange on the body to an act that removes it. Such a way would be a new mechanism, for example relief when a strange cue goes away. It is not part of this change.

**An oddity of the colony.** In 5 of the 160 runs one animal chose anew every 0.2 s for some minutes. It was hungry, stood at the bowl and was stressed. The stress calls the reflex to hide, and that breaks off the meal. The reflex itself is then dropped, because the hunger comes first, and the meal begins again. This happens on `main` without the bench too: such an animal opens 50 bouts in 10 s instead of one. It is an error of the colony of its own and is not corrected here. These choices weigh on seeds 3 and 5. Without them the result is the same.

## 5. Noradrenaline

Noradrenaline at the end of a bout that began with the own sound alone or with the partner's alone, after the first night:

| Sound | Off | On | Difference |
| --- | --- | --- | --- |
| Own | 0.253 | 0.184 | −0.069 |
| The partner's | 0.206 | 0.186 | −0.020 |

The weaker novelty reaches the body: noradrenaline falls for both sounds, and more for the own one, on all 8 seeds (`p` 0.0078). It does not tell the two sounds apart: with the reaction on it is the same after both. They come in different circumstances, and without the reaction it is higher after the own one.

## 6. Tests

| Check | Result |
| --- | --- |
| `tests/test_issue_125_own_cues.py`, the reaction in the core | 23 passed |
| `Demo/Colony chinchillas/tests/test_issue_125_mirror.py`, the cues and the bench | 36 passed |
| Full suite in one process, Linux, CPython 3.12 with tkinter, before the review | 4195 passed, 27 skipped |
| Full suite in one process, Linux, CPython 3.13, before the review | 4070 passed, 13 skipped |
| Full suite, Windows, CPython 3.12, after the review | 4217 passed, 5 skipped, and 3 failed that fail on `main` there too |
| The tests of #125 with `NOWA_STRICT_ERRORS=1 NOWA_STRICT_LEARNING=1` | 148 passed |
| Deliberate defects in the reaction, the setting and the bench | 39 of 39 caught, and 31 of 31 others in the review |
| The normal colony against `main`: seed 2, 12 animals at the start, 40 minutes | 3780 transitions, the same to the byte |
| Life and a save of a core agent against `main` | The same, but for the new field of the setting |
| A run repeated on one seed | The same output |
| `python tools/depmap.py check` | ok |

Tests read the code as well. They fail if the core names a signature or an "is self", if it calls the reaction by itself, or if the reaction reads anything but the model, the setting and the last episode. The same holds for the test animal and for the demo, which must not use the reaction or the cues.

## 7. Not checked

- Habituation to a cue, and an act of inspecting: the colony has no such act.
- More than six animals, other genes of perception, the young.
- Another solution than the bench with the reaction on.
- Phases 3 and 5 of #125 are not started.
