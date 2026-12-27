# QA — issue #15, part 7: the window tells what it could not show

Русский: [issue-15-window-errors.ru.md](issue-15-window-errors.ru.md). Specification: [issue-15-window-errors.en.md](../specs/issue-15-window-errors.en.md). Base: part 6 on `main` `70721c5` with #158 and #159.

## Verdict

**PASS.** No broad handler in `src/` is silent any more. The window names a lost part in the log and tells the user the truth about the rating. The real window goes through the whole scenario in the strict mode without errors.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite, `python -m pytest -q` in one process, Linux, Python 3.12 without a screen, as on GitHub | 4074 passed, 26 skipped |
| Full suite, Python 3.12 and 3.13 without `tkinter` | 3954 passed, 13 skipped each |
| `tests/test_issue_15_window_errors.py` with a screen | 134 passed |
| The same file without a screen | 120 passed, 14 skipped |
| The same file on the base, with a screen | 115 failed, 19 passed: these 19 pin what part 7 keeps |
| Mutants of the new code | 77 of 77 caught, 9 of them only by the source check |
| `python tools/depmap.py check` | ok |
| `python tools/check_markdown_links.py` | 204 broken links, the same as on `main` |

The source check of part 5 now reads all of `src/` without exceptions.

## 2. How it was checked

- **Without a screen.** Stand-ins take the place of the widgets, the agent is real. 42 parts that the window reads break one at a time: the layers of the affect, the values, the memory, the levels of time, the autonomous life. In the strict mode the error comes out, in production the log has the name of the place. These tests run on GitHub too.
- **With a screen**, on the virtual display Xvfb, Tk 9.0. In the strict mode: a message, a rating, the inspector, the windows of the sleep, the datasets and the failures, a change of the language, saving and loading, the clipboard, closed windows. Where there is no display, these tests are skipped.

## 3. The three parts together, after the review

Sections 1 and 2 are about each part as it was written. Two reviews then found what the last two commits correct: the context of a step, the result of an external action, a `NaN` in a field or a list of a save, the context function of a swarm, a rating the agent could not write, the number fields of the window. The specs describe the corrected behaviour. This is the corrected code on `main` `70721c5` with #158:

| Check | Result |
| --- | --- |
| Full suite, Windows, CPython 3.12.10, real window included | 4135 passed, 6 skipped, 3 failed. One of the skipped is a test of the real window, for which Tk did not start; it passed when repeated. The same 3 fail on `main` there: two need `setarch` of Linux, the third is `test_variance_gate_follows_real_reward_history_per_state` |
| Full suite, Linux | The CI of the pull request |
| The four test files of parts 4–7 | `host_inputs` 267, `silent_handlers` 201, `host_side_errors` 229, `window_errors` 140 passed. On Windows Tk sometimes does not start and one or two tests of the real window are skipped, other ones each time; every one of the 140 passed within three runs |
| Deliberate defects in the code of the three parts and in the corrections | 64 of 64 caught |
| `tools/bench_issue_125.py` against `main`: the colony, `room`, `pain`, `life`, also with `--learn-by-agency`, `forage` | The same output, the colony with the digest `ce7fb3dcf75e1744` and the same log of transitions |
| The save of a healthy agent against #158, 180 steps and 3 nights, and once more after loading | The same but for the memory addresses that a save contains |

## 4. Not checked

- macOS.
- How the window looks: it was checked that it works, not how it looks. The texts and the layout did not change.
- Nine places, mostly at the start of the window and in the dialogs that choose a file: only the source check sees their call of `report_error`.
