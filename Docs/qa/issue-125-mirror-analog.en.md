# QA — issue #125, phase 4: own cues are less new, and an analog of the mirror test

Русская версия: [issue-125-mirror-analog.ru.md](issue-125-mirror-analog.ru.md). Spec: [self-model-roadmap.en.md](../specs/self-model-roadmap.en.md), section 12. Baseline: `main` `d80d2f9`.

## Verdict

| What | Result |
| --- | --- |
| The reaction in the core, off by default | **PASS.** Without the setting the core and the demo are those of `main` |
| Sound: the own one and the partner's | **PASS** on 8 of 8 seeds, through the core |
| Trace: the own one and those of others | **PASS** on 8 of 8 seeds, through the core |
| Mark on the body: how new it is | **PASS against the changed scent:** it is newer than the own one on 8 of 8 seeds, though met as often; with shuffled acts the difference is gone (a reservation is in section 4). **Not shown for the partner's scent:** it is newer on 6 of 8 seeds, `p` 0.14 |
| Mark on the body: how often the animal grooms itself | **FAIL.** Equally often with every mark and without one |

Of two scents met equally often, the one that came from the acts of the animal is less new to it. It does not treat the mark otherwise for that. No rule was added to make it do so.

**This does not close phase 4.** A way from "something strange on me" to an act is a separate task.

## 1. How it was measured

`python tools/bench_issue_125_mirror.py --seeds 1-8 --condition on --mark sham --marked after`, for all conditions and marks, and `--condition on --marked before` for all marks: 160 runs. Six adult animals, 40 simulated minutes, 5–6 nights, no births and no deaths. The bench was settled on seeds 101 and 102 and fixed before seeds 1–8 were run. One error was corrected later, and all 160 runs were made again (see below). The review repeated these runs and the 32 with a held novelty (section 4) on GitHub runners: every row is the same.

- The novelty of a stranger is `0.4`. The smaller the number, the more the animal takes the cue for its own.
- `on`: the reaction with phases 1 and 2. `off`: the same without the reaction. `shuffled`: the model gets a random earlier act instead of the executed one. `swapped`: every animal leaves the signature of its partner.
- The numbers in brackets are the smallest and the largest difference of a seed.
- The unit of the statistics is the seed: first the mean of an animal, then of the colony. `p` is an exact two-sided sign-flip test; with 8 seeds it cannot be below `0.0078`.
- Before the first night the model is empty, and every cue is at `0.400` in every condition.

**What changed since the last version of this report.** The changed scent is another one now. Before, the animal had never met it, and it was new for that alone. Now it has been met as often as the own one by the time of the mark (section 4). It lies in the zones like any trace and changes the life of the colony, so all runs were made again. These numbers cannot be compared with those of the last version.

**One series was rejected.** In the first series with the new scent the bench went on to even out the meetings after the mark. A scent that sits on the body is not met anew, so with the changed mark the bench laid it without end: on seed 101 46 times after the mark, against 10–20 times with the other marks. The surroundings in these runs were different, and the animals groomed themselves 3.0 points more often than with their own mark (`p` 0.0078). Now the scent keeps its pace after the mark, whatever the mark is. The series was made again, and the difference is gone (section 4). Up to the first mark both series are the same.

## 2. Contingency: the sound

The novelty of a sound that came by itself, after the first night:

| Condition | Own | The partner's | Difference | Seeds with the own one less new | `p` |
| --- | --- | --- | --- | --- | --- |
| On | 0.157 | 0.264 | −0.107 (−0.140 to −0.080) | 8 of 8, animals 45 of 48 | 0.0078 |
| Off | 0.400 | 0.400 | 0 | 0 of 8 | 1 |
| Shuffled acts | 0.372 | 0.341 | +0.030 | 0 of 8 | 0.0078, the other way round |

"Off" cannot give anything else by construction. The sound comes at the start of a bout, when the animal sets out for the bowl, not when it begins to eat. So it is tied to the act the animal has begun.

**The own sound without the own act.** If the animal has not just eaten, drunk, run or bathed, its sound stays entirely new: `0.400`, and the partner's `0.303`. So the reaction rests on the link with the act, not on a familiar name of the sound. It also shows the error of the model: about a quarter of the partner's sound is claimed without a reason.

## 3. The trace

How new each scent signature would be if it came at the end of a bout, after the first night. The animals have learned from the traces they met; for the comparison no trace is laid, so the place and the moment are the same for all signatures:

| Condition | Own | Others | The most familiar other | Difference from the others | Seeds | `p` |
| --- | --- | --- | --- | --- | --- | --- |
| On | 0.149 | 0.198 | 0.184 | −0.049 (−0.072 to −0.027) | 8 of 8, animals 43 of 48 | 0.0078 |
| Off | 0.400 | 0.400 | 0.400 | 0 | 0 of 8 | 1 |
| Shuffled acts | 0.226 | 0.235 | 0.218 | −0.008 | 5 of 8, animals 31 of 48 | 0.27 |
| Signatures exchanged | 0.150 | 0.198 | 0.186 | −0.048 | 8 of 8, animals 43 of 48 | 0.0078 |

The same for the changed scent, which is laid as a trace too:

| Condition | Own | Changed | Difference | Seeds | `p` |
| --- | --- | --- | --- | --- | --- |
| On | 0.149 | 0.202 | −0.053 (−0.083 to −0.021) | 8 of 8 | 0.0078 |
| Shuffled acts | 0.226 | 0.226 | 0.000 | 4 of 8 | 0.98 |
| Signatures exchanged | 0.150 | 0.202 | −0.052 | 8 of 8 | 0.0078 |

- **It is not that the scent is familiar.** In their whole lives the animals met their own signature 382 times, the changed scent 420 times and the most familiar signature of another 477 times. Still their own is the least new to them.
- **There is no hidden mark "this is mine".** In the last row every animal leaves the signature of its partner. It takes for its own the one it leaves, not the one written in its `scent_signature`.
- **Shuffled acts** leave about a sixth of the difference from the others, which is within the noise of the seeds. A random earlier act is sometimes the real one.

## 4. The mark on the body

Each animal gets one mark, at the end of its first sleep that has taught it something. The four marks are four runs of the same seed, equal to the tick until the first mark.

**The changed scent** has a name of its own, the signature the animal leaves with a `+`. The core sees the name of a scent only, so "like my own" does not exist for it. The bench lays this scent as a trace, in the zone where the animal is and for 60 s. The moment is drawn by lot from a random generator of its own, at the end of every bout, whatever the animal did in it. A lot counts only while this scent has been met less often than the own one. The moment is not drawn by the clock: the scent would then come more often in long acts, and eating takes 30 s, drinking 9 s. The rule was settled on seeds 101 and 102 by the number of meetings, not by the novelty.

**How often an animal had met each scent by the time of its mark.** A scent is met when it has come anew as a bout opens:

| Scent | Mean | From and to | All 48 animals | Of these right after rest, grooming or a dust bath |
| --- | --- | --- | --- | --- |
| Own | 5.7 | 3–11 | 273 | 77 % |
| Changed | 5.6 | 2–11 | 268 | 22 % |
| The partner's | 5.5 | 2–11 | 262 | 29 % |
| All bouts, to compare | | | 3268 | 24 % |

- 37 of the 48 animals had met the changed scent just as often as their own, 8 once less and 3 once more.
- Rest, grooming and a dust bath are the acts after which an animal leaves its own trace. The own scent follows them, the changed one does not. The review looked at every act by itself, on seeds 1–6 before the first night: the changed scent comes after each of them about as often as the act occurs, within 3 points, while 53 % of the meetings with the own scent come after `rest`.
- The meetings with the partner's scent are not evened out: single animals have from 6 less to 5 more of them than of their own.
- The table is the same for all conditions and marks: before the first night the model is empty, and the conditions do not differ yet.

**How new the scent is on waking:**

| Condition | Own | Changed | The partner's | Changed − own | The partner's − own |
| --- | --- | --- | --- | --- | --- |
| On | 0.171 | 0.211 | 0.187 | +0.040 (+0.012 to +0.083), 8 of 8 seeds, `p` 0.0078 | +0.017 (−0.028 to +0.052), 6 of 8 seeds, `p` 0.14 |
| Off | 0.400 | 0.400 | 0.400 | 0 | 0 |
| Shuffled acts | 0.236 | 0.241 | 0.224 | +0.005 (−0.106 to +0.074), 5 of 8 seeds, `p` 0.82 | −0.012, 3 of 8 seeds, `p` 0.50 |
| Signatures exchanged | 0.171 | 0.211 | 0.187 | +0.040, 8 of 8 seeds, `p` 0.0078 | +0.017, 6 of 8 seeds, `p` 0.14 |
| On, marked before the first night | 0.400 | 0.400 | 0.400 | 0 | 0 |

- **The changed scent** is newer than the own one on every seed, though met as often. With shuffled acts the mean difference is almost gone.
- **One reading for each animal is a noisy measure.** With shuffled acts the difference of a seed goes from −0.106 to +0.074, and "on" against "shuffled" directly is not significant here: 6 of 8 seeds, `p` 0.11. Section 3 shows it more reliably, where the same difference is read at the end of every bout: −0.053 against 0.000, 8 of 8 seeds, `p` 0.0078.
- **The partner's scent** is newer than the own one on average too, but the other way round on two seeds. In the last version of this report the difference was significant (7 of 8 seeds), in the new series it is not. In section 3 the signatures of others are newer than the own one on 8 of 8 seeds.
- With exchanged signatures the pattern is the same: the own scent is the one the animal has left. These are nearly the same runs under other names, not a second independent proof.

**How often the animal chooses `groom_self` with the mark on**, in the share of its choices, the mean of the 8 seeds:

| Condition | Sham | Own | Changed | The partner's | Changed and the partner's − sham and own |
| --- | --- | --- | --- | --- | --- |
| On | 7.7 % | 8.3 % | 8.0 % | 7.7 % | −0.1 points, `p` 0.80 |
| Off | 7.7 % | 8.4 % | 8.3 % | 7.3 % | −0.3 points, `p` 0.72 |
| Shuffled acts | 8.2 % | 8.5 % | 8.7 % | 7.5 % | −0.3 points, `p` 0.62 |
| Signatures exchanged | 7.6 % | 8.7 % | 7.6 % | 7.7 % | −0.5 points, `p` 0.45 |
| On, marked before the first night | 10.1 % | 9.5 % | 9.3 % | 8.9 % | −0.7 points, `p` 0.75 |

No difference anywhere. With the reaction on none of the single comparisons is below `p` 0.36. A row rests on 1117 to 1247 choices for each mark, before the first night on about 174, because the first lesson comes soon after the first sleep. Two of the 48 animals learned in that sleep already and got no mark there. Of 48 marks 8 to 16 were groomed off within the run; the others stayed on to its end.

**Why.** Novelty hardly steers the choice in this mind. As a check it was held at one value for a whole life, on seeds 101–108:

| Novelty all the time | 0 | 0.15 | 0.4 | 1 |
| --- | --- | --- | --- | --- |
| `groom_self` among all choices | 9.4 % | 9.1 % | 8.3 % | 8.3 % |

So not even the largest novelty makes them groom themselves more often. Rather less, by 1.1 points (`p` 0.047); but in the last version of this report the same check gave a rise of 0.9 points, so this looks like noise too.

A mark gives its novelty for one moment only, on waking. After that it is no news. And nothing in the mind leads from something strange on the body to an act that removes it. Such a way would be a new mechanism, for example relief when a strange cue goes away. It is not part of this change.

**An error of the colony, issue #164.** A hungry animal under stress can get stuck at the bowl and begin its meal anew every 0.2 s. In this series it happened in none of the 160 runs, in the rejected one in 2. In the last version of this report, before the new scent, it happened in 5 of the 160 runs, with 1–2 animals each time and for 12 to 130 s. The error is on `main` without the bench too and is not corrected here.

## 5. Noradrenaline

Noradrenaline at the end of a bout that began with the own sound alone or with the partner's alone, after the first night:

| Sound | Off | On | Difference |
| --- | --- | --- | --- |
| Own | 0.254 | 0.192 | −0.062 |
| The partner's | 0.211 | 0.190 | −0.021 |

The weaker novelty reaches the body: noradrenaline falls for both sounds, and more for the own one, on all 8 seeds (`p` 0.0078). It does not tell the two sounds apart: with the reaction on it is the same after both. They come in different circumstances, and without the reaction it is higher after the own one.

## 6. Tests

| Check | Result |
| --- | --- |
| `tests/test_issue_125_own_cues.py`, the reaction in the core | 23 passed |
| `Demo/Colony chinchillas/tests/test_issue_125_mirror.py`, the cues and the bench | 44 passed |
| Full suite in one process, Linux, CPython 3.12 with tkinter | 4205 passed, 27 skipped |
| Full suite in one process, Linux, CPython 3.13 | 4080 passed, 13 skipped |
| Full suite, Windows, CPython 3.12 | 4225 passed, 5 skipped, and 3 failed that fail on `main` there too |
| The tests of #125 with `NOWA_STRICT_ERRORS=1 NOWA_STRICT_LEARNING=1` | 148 passed |
| Deliberate defects: the reaction, the setting and the bench; the new scent | 39 of 39 and 23 of 23 caught, and in the review 31 of 31 and 19 of 19 others |
| The bench without the new scent against the last version of the bench | 4 runs, and 5 others in the review: all former fields are the same. With shuffled acts only if the new scent is not read either, because every reading takes a random act there |
| The normal colony against `main`: seed 2, 12 animals at the start, 40 minutes | 3780 transitions, the same to the byte |
| Life and a save of a core agent against `main` | The same, but for the new field of the setting |
| A run repeated on one seed | The same output, 4 of 4 runs |
| `python tools/depmap.py check` | ok |

Tests read the code as well. They fail if the core names a signature or an "is self", if it calls the reaction by itself, or if the reaction reads anything but the model, the setting and the last episode. The same holds for the test animal and for the demo, which must not use the reaction or the cues.

## 7. Not checked

- Habituation to a cue, and an act of inspecting: the colony has no such act.
- More than six animals, other genes of perception, the young.
- Another solution than the bench with the reaction on.
- Phases 3 and 5 of #125 are not started.
