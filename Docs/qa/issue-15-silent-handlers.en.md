# QA — issue #15, part 5: the handlers inside the mind are no longer silent

Русский: [issue-15-silent-handlers.ru.md](issue-15-silent-handlers.ru.md). Spec: [issue-15-silent-handlers.en.md](../specs/issue-15-silent-handlers.en.md). Base: `main` `70721c5` with #158 (part 4) and #159.

## Verdict

**PASS.** An error inside the modules of the mind fails a test in the strict mode, and production has a record of it in the log. A healthy agent lives exactly as before.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite, `python -m pytest -q` in one process, Linux | CPython 3.12 and 3.13: 3740 passed, 12 skipped each |
| `tests/test_issue_15_silent_handlers.py` | 185 passed |
| The same file on the base | 101 failed, 84 passed: these 84 pin what part 5 keeps |
| Mutants of the new code: changed checks, fallback values, order of the calls | 32 of 32 caught |
| `python tools/depmap.py check` | ok |
| `python tools/check_markdown_links.py` | 204 broken links, the same as on `main` |

The modules of the mind had 175 silent broad handlers, 4 are left: one writes to the failure journal of the organism, three in `src/data_loader.py` print the error to the console. The first test of the file counts them in the source code.

## 2. What was broken on purpose

- 25 places where a part of a living agent breaks: the age, the neuromodulators, the values, the memory, the energy, the numbers of an episode in sleep. In the strict mode the error comes out. In production the log has the name of the place, and the agent goes on.
- The functions that read one number, in 15 modules: `None` is the default without a record, text gives a record.
- `NaN` and infinity in an episode, in `hippocampus.store`, in `TemporalLevels.log`, in a dopamine impulse.

## 3. A healthy agent

`tools/bench_issue_125.py` on the base and on the branch:

| Run | Result |
| --- | --- |
| Colony, 12 animals, 30 simulated minutes, seed 1 | The same digest `ce7fb3dcf75e1744` and the same log of transitions |
| `room` and `pain`, seeds 0–3 | The same output |
| `life`, seeds 0–1, with a fixed clock and fixed ids | The same output, also the same as `main` |

`life` depends on the wall clock: 12 runs on `main` gave two different results. So it has to be compared with a clock that stands.

500 steps and a night of 4 cycles: `1.20` and `0.82` s on the base, `1.21` and `0.83` s on the branch. The difference is noise.

## 4. Older tests that changed

- `tests/test_issue17_hippocampus_differential.py` compares the hippocampus with the old implementation and sometimes sent `NaN` as `intensity`. Now this is an input error. It sends `2.5` instead of `NaN`: the clamp makes the same largest strength `2.0` out of both.
- `tests/test_affective_regulators.py`: the affect double got a snapshot. Without it the self report lost the affect, and nobody saw it.

## 5. Not checked

- Windows in this part alone. All three parts together ran there: [section 3 of part 7](issue-15-window-errors.en.md#3-the-three-parts-together-after-the-review).
- Each of the 171 places by itself. The report of an error is the same everywhere and is tested, and a test on the source code checks that the call is there.
