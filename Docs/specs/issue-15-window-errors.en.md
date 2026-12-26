# Issue #15, part 7: the window tells what it could not show

Русский: [issue-15-window-errors.ru.md](issue-15-window-errors.ru.md)

Base: [part 6](issue-15-host-side-errors.en.md). These are the last silent handlers in `src/`: 138 in the window `src/gui.py` and one in `src/gui_i18n.py`.

Tests: `tests/test_issue_15_window_errors.py`. Results: [QA report](../qa/issue-15-window-errors.en.md).

---

## 1. Problem

A broken part of the agent looked like a calm agent in the window: an empty label, `(none)`, the previous number. Some errors were printed to the console, and an error of the autonomous life was printed every second.

These handlers hid two real losses:

- **The habits of a new agent.** The window loads them from the dataset. The guard of the waking learning refused every one, and the window printed that the habits were loaded. The agent started without them.
- **The rating of the user.** If it was not written, the chat still answered that the rating was saved.

## 2. Rule

| What breaks | What happens now |
| --- | --- |
| The widget itself: the window is closed, there is nothing to copy, the widget has no text | `except tk.TclError`, no record. This is normal work of a window |
| Reading the agent for the screen | `report_error`, as in parts 5 and 6. The other lines of the screen are updated |
| A command of the user: save, load, sleep | A message to the user, as before, and a log record with the traceback |
| A typo of the user in an input field | Only a message to the user |
| `try` around code that catches its own errors | The `try` is gone |

`NOWA_STRICT_ERRORS=1` raises the error, as in the rest of the core.

## 3. What changed in the behavior

- A new agent in the window starts with the habits of `datasets/habits.json`. They are written inside `initializing()`, as in the projects of `Demo/`.
- After a rating that was not saved the chat says so. That is also so when the agent caught the error itself or the episode is already gone.
- **The reward of an external action.** Text in place of a number cancels the action, and the chat says why. Before, it was a reward of `0`, and the agent learned from it. `NaN` means that the reward is unknown, and the agent learns nothing; before, it became the largest reward, `1`. The chat shows an unknown reward as `?`. A typed belief of `NaN` is `0.5` and no longer certain.
- Copy, cut and select all work in the number fields too, such as the cycles of a sleep.
- An error of the autonomous life goes to the log once and is not printed every second.
- The buttons of the external actions come back after any error in a background thread.

## 4. Not included

- The background threads of the window still update the widgets themselves. It was so before and has nothing to do with the error handlers.
- The windows of the projects in `Demo/`.
