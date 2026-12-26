# QA — issue #125, phase 4: an animal tells its own sound and its own trace from those of others

Русская версия: [issue-125-mirror-analog.ru.md](issue-125-mirror-analog.ru.md). Spec: [self-model-roadmap.en.md](../specs/self-model-roadmap.en.md), section 12. Baseline: `main` `b7411f3`.

## Verdict

**PASS for the gate of the phase.** An own cue is less new to the animal than a cue of another animal, on all 8 seeds and in both tests. The difference appears after the first night. It is gone without phases 1 and 2, there by construction, and with shuffled acts it is gone for the sound and falls to a quarter for the scent, within the noise of the seeds. What was measured is the novelty reaction, not the choice of acts. The weakening rule lives in the test animal only: the normal colony does not react to its own cues.

The phase was started without decision 8 of the owner, so this is a bench to decide on, not a change of the demo.

## 1. How it was measured

`python tools/bench_issue_125_mirror.py --seeds 1-8 --condition on`, and the same with `off`, `shuffled` and `swapped`. Six adult animals, 40 simulated minutes, 5–6 nights, no births and no deaths. The bench and the number of minutes were settled on seeds 101 and 102 and fixed before seeds 1–8 were run. One thing was changed after that: a trace was smelled from the zones of the perception horizon, and since #156 the scent of the colony is smelled in its own zone only. The bench follows that rule now, and everything was run again. The difference for the scent was −0.065 before and is −0.036 now.

- The novelty of a stranger is `0.4`. The smaller the number, the more the animal takes the cue for its own.
- The numbers in brackets are the smallest and the largest difference of a seed.
- The unit of the statistics is the seed: first the mean of an animal, then of the colony. `p` is an exact two-sided sign-flip test; with 8 seeds it cannot be below `0.0078`.

## 2. Contingency: the sound

The novelty of a sound that came by itself, after the first night:

| Condition | Own | The partner's | Difference | Seeds with the own one less new | `p` |
| --- | --- | --- | --- | --- | --- |
| Phases 1 and 2 on | 0.154 | 0.262 | −0.108 (−0.120 to −0.091) | 8 of 8, animals 46 of 48 | 0.0078 |
| Off | 0.400 | 0.400 | 0 | 0 of 8 | 1 |
| Shuffled acts | 0.363 | 0.343 | +0.020 | 0 of 8 | 0.0078, the other way round |

Before the first night it is `0.400` and `0.400` in every condition. "Off" cannot give anything else: without the forward model there is nothing to weaken a cue by.

The sound comes at the start of a bout, when the animal sets out for the bowl, not when it begins to eat. So it is tied to the act the animal has begun.

**The own sound without the own act.** If the animal has not just eaten, drunk, run or bathed, its sound stays entirely new: `0.400`, and the partner's `0.301`. So the reaction rests on the link with the act, not on a familiar name of the sound. It also shows the error of the model: about a quarter of the partner's sound is claimed without a reason.

## 3. The trace

How new each scent signature would be if it came at the end of a bout, after the first night. The animals have learned from the traces they met; for the comparison no trace is laid, so the place and the moment are the same for all signatures:

| Condition | Own | Others | The most familiar other | Difference from the others | Seeds | `p` |
| --- | --- | --- | --- | --- | --- | --- |
| Phases 1 and 2 on | 0.163 | 0.199 | 0.189 | −0.036 (−0.074 to −0.009) | 8 of 8, animals 38 of 48 | 0.0078 |
| Off | 0.400 | 0.400 | 0.400 | 0 | 0 of 8 | 1 |
| Shuffled acts | 0.221 | 0.230 | 0.219 | −0.009 | 5 of 8, animals 28 of 48 | 0.10 |
| Signatures exchanged | 0.163 | 0.199 | 0.193 | −0.036 | 8 of 8, animals 38 of 48 | 0.0078 |

- **It is not that the scent is familiar.** The animals met the most familiar scent of another more often than their own, 806 times against 367, and still it is newer to them than their own.
- **There is no hidden mark "this is mine".** In the last row every animal leaves the signature of its partner. It takes for its own the one it leaves, not the one written in its `scent_signature`.
- **Shuffled acts** leave about a quarter of the real difference, which is within the noise of the seeds. A random earlier act is sometimes the real one.

## 4. Noradrenaline

Noradrenaline at the end of a bout that began with the own sound alone or with the partner's alone, after the first night:

| Sound | Phases off | On | Difference |
| --- | --- | --- | --- |
| Own | 0.253 | 0.185 | −0.068 |
| The partner's | 0.199 | 0.183 | −0.015 |

The weaker novelty reaches the body: noradrenaline falls for both sounds, and more for the own one on all 8 seeds (`p` 0.0078). It does not tell the two sounds apart: with the phases on it is nearly the same after both, `0.185` and `0.183`. They come in different circumstances, and without the model it is higher after the own one.

## 5. Tests

| Check | Result |
| --- | --- |
| `Demo/Colony chinchillas/tests/test_issue_125_mirror.py` | 16 passed |
| Full suite, Windows, CPython 3.12.10 | 3303 passed, 5 skipped, 3 failed. The same 3 fail on `main` there: two need `setarch` of Linux, the third is `test_variance_gate_follows_real_reward_history_per_state` |
| Full suite, Linux | The CI of the pull request |
| `on`, seeds 1–8, again on `main` `70721c5`, with #157 | The own cue is less new on 8 of 8 seeds in both tests: sound 0.151 and 0.282, scent 0.143 and 0.198 |
| A run repeated on one seed | The same output |
| `src/` and `Demo/Colony chinchillas/src` | Not changed |

The tests check the cues as well: a sound is heard from the next tick on, a trace in its zone and for 60 s, and two traces of one animal are one cue. Another test reads the code of the test animal and fails if its reaction turns to its own signature or name.

## 6. Not checked

- The choice of acts after an own and a foreign cue, habituation to them, and an act of inspecting: the colony has no such act.
- More than six animals, other genes of perception, the young.
- The mark test on a body. The issue calls it optional, if the owner wants it.
- Phases 3 and 5 of #125 are not started.
