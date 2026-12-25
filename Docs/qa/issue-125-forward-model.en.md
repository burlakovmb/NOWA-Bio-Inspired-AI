# QA — issue #125, phases 0 and 1: the forward model

Russian: [issue-125-forward-model.ru.md](issue-125-forward-model.ru.md). Spec: [self-model-roadmap.en.md](../specs/self-model-roadmap.en.md). Baseline: `eb6385e` (PR #145) for the code, `47f746d` (main) for the runs.

## Verdict

**PASS.** The agent tells the changes its own act brings from the changes that come by themselves. It does not act on it yet: the choices, the learning and the colony are those of `main`.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite in the fork, five jobs ([run 51705652799](https://github.com/AleChief/NOWA-Bio-Inspired-AI/actions/runs/51705652799), ubuntu-latest, CPython 3.12), on the merge with `main` | 3165 passed, 12 skipped |
| After the review: the full suite on the merge of #145, #146 and #147 with `main` `5274562`, Windows 11, CPython 3.12 | 3223 passed, 28 skipped, 3 failed. Two need `setarch` from Linux, the third fails on Windows on `main` too |
| `tests/test_issue_125_forward_model.py` | 79 passed |
| Mutants of the new code | 81 of 81 caught |

## 2. Gate of phase 0: one seed, one log

`python tools/bench_issue_125.py colony --seed 1` ran on two machines. Both logs have the same `log_sha256`: `5bbfcb495180ae37…`. A line of the log has the animal, the context before and after, the executed act, who chose it, the uncertainty of the choice and the attribution.

The baseline of `main`: 60 simulated minutes, 12 founders.

| Seed | Births | Deaths | Mean stress | Transitions | Most frequent acts | Chosen by |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 15 | 0 | 0.0305 | 12014 | `rest` 33%, `drink` 28%, `sleep` 11%, `eat` 9% | `homeostatic:sleep_recovery` 36%, `homeostatic:travel_drink` 27%, the brain 12%, `body` 8% |
| 2 | 28 | 0 | 0.0315 | 7402 | `sleep` 23%, `eat` 19%, `drink` 14%, `hide` 12% | `homeostatic:sleep_recovery` 23%, the brain 22%, `homeostatic:travel_eat` 14%, `homeostatic:travel_drink` 13% |
| 3 | 12 | 0 | 0.0196 | 5113 | `eat` 26%, `sleep` 20%, `drink` 15%, `rest` 10% | the brain 22%, `homeostatic:sleep_recovery` 20%, `homeostatic:travel_eat` 19%, `homeostatic:travel_drink` 14% |

The uncertainty of the choice was `0` at every quartile, on every seed.

**Seen on the way, on `main` too.** On seed 1 one animal alone made 5989 of the 12014 transitions; no other made more than 820. Its tiredness stands at the border between `wakefulness_high` and `wakefulness_critical`. Below it the body sends the animal to the water (`homeostatic:travel_drink`), above it to rest (`homeostatic:sleep_recovery`), and one step is enough to cross. It never gets to the water, and hunger and thirst grow to critical. This change does not touch it.

## 3. Gate of phase 1: own above external, well above the control

The control is the same model with the acts shuffled: it gets a random earlier act of the same agent. The bench knows the true cause, the agent does not.

**Small worlds**, 10 seeds, 240 and 160 steps:

| World | Change | Attribution | Shuffled acts |
| --- | --- | --- | --- |
| `room` | Brought by the act | 0.69 | 0.09 |
| `room` | Came by itself | 0.12 | 0.11 |
| `room` | Own change above an external one, share of pairs | 99% | 49% |
| `pain` | Pain after foraging when the thunder hurts whatever the agent does | 0.00 | 0.05 |
| `pain` | Pain after foraging when foraging itself hurts | 0.53 | 0.14 |

**Colony**, 60 simulated minutes, every animal from its first night on (9334, 3976, 2986 transitions):

| Change | Seed 1 | Seed 2 | Seed 3 | Shuffled acts, seeds 1–3 |
| --- | --- | --- | --- | --- |
| Own: another zone, a need that fell | 0.40 | 0.41 | 0.42 | 0.10, 0.09, 0.10 |
| Not own: a neighbour came or went | 0.13 | 0.14 | 0.14 | 0.10, 0.12, 0.12 |
| Not own: an alarm call | 0.21 | 0.31 | 0.22 | 0.13, 0.12, 0.10 |
| Not own: a need that grew | 0.25 | 0.26 | 0.27 | 0.11, 0.11, 0.12 |

On every seed the own changes are above each external group: 0.40 is the lowest own value, 0.31 the highest external one. With shuffled acts the own changes get at most 0.10. Without the looping animal of section 2, seed 1 gives 0.40 for the own changes and at most 0.25 for the external ones.

Two external groups stay well above the control, and there is a reason for each. A need grows faster or slower with the act and its length, so a part of it is the animal's own. An alarm ends while the animal hides, and it hides almost only during an alarm. The model cannot tell hiding from the alarm then (section 10 of the spec).

## 4. Gate of phase 1: the behaviour is that of `main`

- The colony digests are the same with the model, with shuffled acts and on `main`: `b8b7c4bee4583d0d`, `f6825e2445bc34d2`, `155bed02c40268eb` for seeds 1, 2 and 3.
- The colony bench of #112 gives the same digests as on `main` for seeds 1 and 2: `a2ff6a4871627937`, `f6825e2445bc34d2`.
- A test lives two agents under one clock, with and without the model. The choices, the stable memory and the random state are the same.

## 5. How much the act explains

Recorded colony streams: 4 seeds, 27–29 minutes, 10 animals, 3204 transitions, a night after every 20 episodes. The number is the change of the prediction error when the executed act is known. Negative is better.

| What changes | One model per animal, about 80 transitions | Shuffled | One model for all animals of a seed | Shuffled |
| --- | --- | --- | --- | --- |
| Hunger, thirst, tiredness | −12% | +10% | −27% | −4% |
| Place | −5% | +15% | −32% | 0% |
| Food, water, dust bath | +2% | +3% | −12% | −11% |
| Neighbours in contact | +9% | +12% | −11% | −7% |
| Alarm, stranger | −2% | −3% | −16% | −13% |

**A correction to the comment in the issue.** It gave −31% for the place and −24% for the needs and did not say that the transitions of all animals were taken together. One animal with 80 transitions gets −5% and −12%. For the other three groups the act explains almost nothing in either column.

## 6. Cost

A stream of 1200 colony transitions, 60 nights, one machine, three runs each:

| | Without the model | With the model |
| --- | --- | --- |
| One step (`commit_executed_transition`) | 1.6–1.9 ms | 1.6–1.8 ms |
| One night of 20 episodes, one cycle | 40–46 ms | 42–51 ms |
| Save file, memory of 128 episodes | 2.05 MB | 2.25 MB |

The step and the night differ by less than the runs do among themselves. The model is at its limit of 4096 weights here. Animals of the colony runs reach it too: the largest model had 4096 weights. On the recorded streams a limit of 8192 or none gives the same attribution to within 0.01.

## 7. Not covered

- The windows of the colony and of the Tamagotchi were not opened. Nothing in them changed.
- Nights of thousands of new contexts were tested on the model alone, not in the colony.
- Whether the numbers `0.3`, `0.05`, `0.02` and `0.0005` are the best ones. Three other pairs of the two lower thresholds gave the same first two columns of section 5.
