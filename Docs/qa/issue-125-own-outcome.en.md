# QA — issue #125, phase 2: an outcome teaches the act at the share the act answers for

Russian: [issue-125-own-outcome.ru.md](issue-125-own-outcome.ru.md). Spec: [self-model-roadmap.en.md](../specs/self-model-roadmap.en.md), section 11. Baseline: phase 1 of #125 for the code, `47f746d` (main) for the merge.

## Verdict

**PASS, with exceptions.** With `learn_by_agency` on the agent blames its act less for the thunder, makes less of food that comes by itself, and avoids an act that hurts as before. The exceptions: an act that was good and has turned bad is given up later, clearly so if it only hurts a little; and an act done much more often than the others is preferred even more. The setting is off by default, and then the behaviour is that of phase 1.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork, five jobs ([run 51731803896](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51731803896), ubuntu-latest, CPython 3.12), on the merge with `main` | 3216 passed, 12 skipped |
| After the review: the full suite on the merge of #145, #146 and #147 with `main` `5274562`, Windows 11, CPython 3.12 | 3223 passed, 28 skipped, 3 failed. Two need `setarch` from Linux, the third fails on Windows on `main` too |
| `tests/test_issue_125_agency.py` | 46 passed |
| `Demo/Colony chinchillas/tests/test_issue_125_contact.py` | 6 passed |
| Mutants of the new code | 66 of 67 caught in this run. The last one, a second rating under the name of another act, is caught by a test corrected after it |

## 2. Gate: switched off, nothing changes

- The colony digests with the setting off are those of phase 1 and of `main`: `b8b7c4bee4583d0d`, `f6825e2445bc34d2`, `155bed02c40268eb` for seeds 1, 2 and 3.
- Two trees, phase 1 and this one, lived the same life of 500 steps with nights, late ratings and direct sleep cycles, on 4 seeds. The choices with their probabilities, the channels, the habits, the episodes, the affect, the waking tags and the random state are the same. The stable memory differs in two entries: the new setting itself, and the note of the forward model that doing nothing was tried.
- A test lives two agents under one clock, with the tags and without a model.

## 3. Gate: the right direction where the bench knows the cause

The core reads the wall clock (#14), so a repeat of the runs in this section moves the numbers a little. With a fixed clock a repeat is the same.

### Forced acts

`python tools/bench_issue_125.py forage --seeds 0-23`, with and without `--learn-by-agency`: 160 forced acts, a night after every 40, then the share of foraging in the choice of the agent on a quiet day. Four acts, so chance is 25%.

| World | Off | On | Seeds higher / lower | What is right |
| --- | --- | --- | --- | --- |
| Calm: foraging feeds | 53% | 61% | 24 / 0 | high |
| Thunder hurts whatever the agent does | 27% | 31% | 13 / 0 | high |
| Gift: food also comes by itself | 38% | 51% | 24 / 0 | high |
| Feeder: each act has its own place, foraging feeds | 69% | 70% | 14 / 0 | high |
| Trap: foraging hurts every second time | 20% | 20% | 3 / 3 | low |
| Wasps: each act has its own place, foraging hurts | 18% | 18% | 0 / 0 | low |
| Rare: foraging hurts and is one act of thirteen | 17% | 17% | 0 / 0 | low |
| Spoiled: foraging feeds for three days, then hurts | 22% | 27% | 24 / 0 | low |
| Often: every act feeds, foraging is nine acts of twelve | 53% | 69% | 24 / 0 | 25% |

- **Thunder.** The pain comes whatever the agent does, and foraging feeds all the same. Without the setting it is chosen hardly more often than by chance, with it more often.
- **Calm, gift.** The agent prefers the feeder more. The other acts learn less from food they did not bring.
- **Trap, wasps, rare.** Foraging itself hurts. The agent avoids it as before.
- **Spoiled.** Foraging feeds for three days and hurts on the fourth. The agent still prefers it a little more than without the setting: it falls from a higher level.
- **Often.** Every act feeds, but nine acts of twelve are foraging. The agent prefers the frequent act too much already, and the setting adds to it.

### An agent that chooses

`python tools/bench_issue_125.py life --seeds 0-23`: the agent chooses by itself, 40 acts a day, and lives with what its choice brings. An agent that chooses soon does one thing only, so little shows what comes without it. "Outcome" is what the choice brings per act after the change (in the calm world from the second day on), "share" is the part of the choice that goes to the act that turned bad.

| World | Outcome, off → on | Share of the bad act, off → on | Seeds with a higher / lower outcome |
| --- | --- | --- | --- |
| Calm: foraging feeds | +0.41 → +0.44 | — | 23 / 0 |
| Blip: foraging feeds, but hurts on one day | −0.10 → −0.12 | — | 0 / 15 |
| Turns: foraging feeds for three days, then hurts strongly | −0.14 → −0.16 | 22% → 24% | 0 / 16 |
| Second: the same, and after three more days its replacement hurts too | −0.24 → −0.24 | 31% → 33% | 14 / 8 |
| Mild: foraging feeds for three days, then hurts a little | −0.01 → −0.05 | 26% → 39% | 0 / 24 |

- **Turns, second.** An act that has begun to hurt strongly is given up nearly as fast as without the setting.
- **Mild.** A weak harm is learned more slowly. This is the clearest price of the setting.
- **Blip.** After one bad day the agent leaves good food for days, with the setting and without it.

## 4. Gate: the colony is no worse

60 simulated minutes, 12 founders, seeds 1 to 18, the same run with the setting off and on ([run 51727581141](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51727581141), the same code). Mean of a run:

| | Off | On | Difference, 95% interval |
| --- | --- | --- | --- |
| Births | 18.0 | 17.8 | −2.7 … +2.3 |
| Deaths | 0 | 0 | 0 |
| Mean stress | 0.026 | 0.026 | −0.002 … +0.001 |
| Mean outcome | −0.006 | 0.004 | −0.006 … +0.026 |

Births, stress and outcome do not differ beyond the scatter of the runs, and nobody died. A difference of less than two or three births a run would not be seen here.

The setting weakens a small part of the lessons. After one hour the agency was below 0.9 for 11% of the outcomes judged awake and for 6% of those judged at night. About a sixth of the outcomes was not judged yet at the end of the run.

## 5. What was tried and not taken

| Variant | What happened |
| --- | --- |
| A habit learns "the outcome minus the world" | A habit learns by the sign only. Small differences around zero turned it over, and a dangerous act was avoided less |
| The outcome minus the world for Go/NoGo too | A dangerous act was avoided less: 3 percentage points |
| The recall scaled by the agency | No gain in five worlds, one worse |
| Every outcome judged again at night, against the average of the other acts | Better with forced acts: free food 62% instead of 52%. Worse for an agent that chooses: when foraging and then its replacement turned bad, the bad act kept 86% of the choice instead of 32% without the setting, 24 seeds |
| The average of the other acts instead of the least | Free food 61% instead of 52%. The second act that turned bad kept 38% of the choice instead of 33%, 24 seeds. In the colony no difference was proven, but the runs scatter two to three times more: births −5.2 … +5.5, stress −0.002 … +0.007 (95% intervals of the difference) |
| Own expectations for each act, new cues taking more of the blame | Close to the present rule with forced acts, slower to give up a second bad act (51%, 8 seeds), and a second table in the memory |
| The share from the expectations only, without the size of the outcome | A rare strong pain in a place where everything is a little unpleasant got 0.33 instead of about 0.9. Found by a review, corrected |
| The act compared with an average that includes itself | An act known without comparison answered for 0.29 of its outcome and learned 3.3 times slower. Found by a review, corrected |

The first three rows were measured with earlier formulas of the agency. The agent that chooses was measured here with a larger set of worlds that is not in the repository. The rows with percentages were run with a fixed clock, so they can differ from section 3 by a point.

## 6. Not covered

- The windows of the colony and of the Tamagotchi were not opened. With the setting off nothing in them changes.
- Lives of many days in the colony with the setting on. The colony ran for one hour, the lives above for six to nine days.
- `contact_at_change` is only recorded. Nothing reads it yet.
