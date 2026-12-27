# QA — issue #15, part 6: saves, swarm, factory, tool body

Русский: [issue-15-host-side-errors.ru.md](issue-15-host-side-errors.ru.md). Specification: [issue-15-host-side-errors.en.md](../specs/issue-15-host-side-errors.en.md). Base: part 5 on `main` `70721c5` with #158 and #159.

## Verdict

**PASS.** A lost part of a save, of a birth or of the work with a tool fails a test in the strict mode and is named in the log in production. A tool with an unread risk waits for a person. Healthy work did not change.

## 1. Tests

| Check | Result |
| --- | --- |
| Full suite, `python -m pytest -q` in one process, Linux, Python 3.12 and 3.13 | 3952 passed, 12 skipped each |
| `tests/test_issue_15_host_side_errors.py` | 199 passed |
| The same file on the base | 155 failed, 44 passed: these 44 pin what part 6 keeps |
| Mutants of the new code: reports, checks and the choice of the call form removed | 116 of 116 caught |
| `python tools/depmap.py check` | ok |
| `python tools/check_markdown_links.py` | 204 broken links, the same as on `main` |

These modules had 163 silent broad handlers, 8 are left. Seven of them already warn by themselves, the eighth gives the agent the outcome `error` of the tool. The source check of part 5 counts them: now it covers all of `src/` except the window.

## 2. What was broken on purpose

- 19 places in the tick of a swarm: the resources, the readiness, the death, every step of a birth. The number of children born after the error is checked too.
- 17 parts of a save, one at a time: all the others stay.
- 18 damaged fields when loading: the rest is loaded, the agent makes a step and sleeps. 22 missing fields of an older save: no record in the log.
- The tool registry, the notice to a person, the encoder, the classifier, the affect, the choice of parameters.
- A repeated call after a `TypeError` inside a function of the host: the function is called once.

## 3. Healthy work

With a fixed clock, identifiers and `PYTHONHASHSEED`, an agent lived 180 steps and 3 nights:

| Compared with the base | Result |
| --- | --- |
| Save file, 1.4 MB | The same to the byte |
| 60 steps after loading | The same actions |
| Save file after one more night, 1.9 MB | The same to the byte |

## 4. Changed old tests

`tests/test_issue_15_type_error_retries.py`: the test about an error inside the store of a rejection now runs in the production mode. The strict mode raises this error.

## 5. Not checked

- Windows in this part alone. All three parts together ran there: [section 3 of part 7](issue-15-window-errors.en.md#3-the-three-parts-together-after-the-review).
- Real tool servers. Stand-ins took their place.
