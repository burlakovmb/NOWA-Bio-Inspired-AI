# QA — issue #29, round 2: sticky kin after sniff_greet

Russian: [issue-29-estrus-kinship.ru.md](issue-29-estrus-kinship.ru.md). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/29. Spec: [issue-29-estrus-kinship.en.md](../specs/issue-29-estrus-kinship.en.md). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/157. Branch: `team/issue-29-estrus-kinship`. HEAD at run time: `81aded1` (`81aded124231f56c7fa625ca47d0d8afbd81d3ca`). Round-1 baseline: `c2d70d3`. Base: `b7411f3` (`origin/main`). License: PolyForm Strict 1.0.0.

Product code and developer tests were not changed in this pass. No new PR was opened and nothing was merged. CI was not awaited. The full pytest suite was not run locally.

Machine: Python 3.12.3, pytest 9.2.0. Colony probes used `PYTHONPATH="Demo/Colony chinchillas/src:src"` and `SDL_VIDEODRIVER=dummy`. Independent probes lived under `/tmp` and were not committed.

## Verdict

**PASS.**

Commit `81aded1` closes the round-1 live-path finding. After birth, explicit `sniff_greet` through `send_social_offer` and `receive_social_offer` keeps bidirectional `relationship_type == "kin"` for siblings, half-siblings, grandparents, and parent–offspring. With estrus and `affinity = 0.8`, `mount_display` is still rejected with `reason == "kin"`. `_mark_kin_pair` raises `familiarity` to at least `0.45` and `affinity` to at least `0.20` and leaves higher existing values unchanged. A `SimulationRunner.tick(1.0)` run of 90 and 100 ticks with siblings in one zone keeps `kin` on both sides and still blocks `mount_display`. When sibling ties were lowered after birth so the live chooser again selected `sniff_greet`, `kin` stayed and mating stayed blocked. Core `src/` and `REFILL_DAY_S` are unchanged versus `origin/main`.

## Coverage

- scenarios: 18 passed / 0 failed / 3 not run. CI was looked up once and was still running.

| # | Check | Result |
| --- | --- | --- |
| 1 | Diff `c2d70d3..HEAD` and `origin/main...HEAD` | Pass. Round-2 files: `colony_agent.py`, `test_issue_29_estrus_kinship.py`, both specs. Branch vs `origin/main`: 5 files, all under `Demo/Colony chinchillas/` and `Docs/specs/`. `git diff --stat origin/main...HEAD -- src/` is empty. `REFILL_DAY_S` stays `600.0` in `config_colony.py` |
| 2 | Sibling birth, explicit `sniff_greet` both ways, then `mount_display` | Pass. `send_social_offer` and `receive_social_offer` both accepted. `kin` stayed on both sides. Estrus + `affinity = 0.8`: `accepted is False`, `reason == "kin"`, `is_pregnant is False` |
| 3 | Grandparent `sniff_greet` and mount gate | Pass. Child–grandpa and child–grandma kept bidirectional `kin` after sniff both ways and `receive_social_offer`. Mount against the grandfather remained `reason == "kin"` |
| 4 | Parent–offspring `sniff_greet` and mount gate | Pass. Child–mother and child–father kept `kin` after sniff both ways. Opposite-sex mount rejected with `reason == "kin"`. Birth values stayed high: child→mother `familiarity = 0.9`, `affinity = 0.9` |
| 5 | Half-siblings sharing a mother | Pass. Explicit sniff kept `kin`; mount blocked with `reason == "kin"` |
| 6 | `_mark_kin_pair` floors | Pass. Empty knowledge became `0.45` / `0.20`. Exact floors stayed. Values `0.10` / `0.05` and `0.44` / `0.19` rose to the floors. Existing `0.91` / `0.77` and `0.88` / `0.66` were not lowered. Sibling birth records were `familiarity >= 0.45`, `affinity >= 0.20` |
| 7 | Live `SimulationRunner.tick(1.0)`, 90 and 100 ticks, siblings on `floor` | Pass. Seeds 29, 39, and 111 kept bidirectional sibling `kin` and parent–offspring `kin`. After the run, `mount_display` was still `reason == "kin"`. Seed 29 recorded live `share_knowledge` between siblings and `allogroom` with the mother |
| 8 | Live `sniff_greet` after weak ties | Pass. With sibling `familiarity = 0.10` and `affinity = 0.05` after the kin mark, seeds 29, 39, and 7 recorded live `sniff_greet` (first hit at ticks 7, 45, and 1). `kin` stayed on both sides and mount stayed blocked |
| 9 | Other social effects keep `kin` | Pass. `allogroom`, `play_invite`, `_initiate_meeting`, and `KnownAgent._recompute_relationship()` with `is_mate = True` left `kin` in place. Non-kin strangers still became `acquaintance` after sniff |
| 10 | Round-1 estrus phase and storage | Pass. Covered by `test_issue_29_estrus_kinship.py`: default `HeatCycle()` stays `0.0`, seeded founders diverge, maturation desynchronizes, storage round-trip keeps heat-cycle fields / `parents` / `kin`, legacy save without `elapsed` loads |
| 11 | Targeted colony tests | Pass. 91 passed in 29.53 s: `test_issue_29_estrus_kinship.py` (12), `test_issue_14_colony_determinism.py`, `test_reproduction.py`, `test_issue27_inheritance.py`, `test_issue23_mating_compatibility.py`, `test_issue_25_social_offers.py`, `test_issue24_silent_failures.py`, `test_storage.py`, `test_colony_dt_invariance.py` |
| 12 | Import contract | Pass. `python3 tools/depmap.py check`: `import contract: ok` |
| 13 | Specs vs code | Pass. EN/RU specs describe sticky `kin` through `sniff_greet`, `_initiate_meeting`, `mount_display`, and `_start_pregnancy`, the `0.45` / `0.20` floors, and the new sniff / live-tick tests. Neither file uses the wording “open source” |
| 14 | Round-1 critical: live `sniff_greet` stripped `kin` | Pass. `_apply_social_effects("sniff_greet")` writes `acquaintance` only when the record is not `kin`. Independent live sniff after weak ties kept `kin` |
| 15 | Neighbour determinism, reproduction, inheritance, mating compatibility, social offers, silent failures, storage, `dt` invariance | Pass. Included in the 91 targeted tests. `test_issue_25_social_offers.py` now pins `HeatCycle()` so the busy-female estrus case stays independent of the seeded founder phase |
| 16 | Independent probes | Pass. Explicit sniff, floors, live 90/100 ticks, and forced live sniff all held |
| 17 | Sticky guards in source | Pass. `sniff_greet`, `_initiate_meeting`, accepted `mount_display`, and `_start_pregnancy` skip the overwrite when `relationship_type == "kin"`. `_recompute_relationship` returns immediately for `kin` |
| 18 | Isolation of demo scope | Pass. Only `Demo/Colony chinchillas/src/colony_agent.py` changed in product code. Zone graph, hunger/thirst drain, and refill were left as on `main` |
| 19 | CI on PR #157, one look, no watch | Recorded. Check `pytest` on `81aded1` was `in_progress` ([run 51917784167](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51917784167)) |
| 20 | Full local pytest | Not run. Left to CI, as instructed |
| 21 | Interactive colony GUI | Not run. The change is kinship and estrus logic, covered by headless tests and probes |

Targeted tests, exit 0:

```
SDL_VIDEODRIVER=dummy python3 -m pytest -q --no-header "Demo/Colony chinchillas/tests/test_issue_29_estrus_kinship.py" "Demo/Colony chinchillas/tests/test_issue_14_colony_determinism.py" "Demo/Colony chinchillas/tests/test_reproduction.py" "Demo/Colony chinchillas/tests/test_issue27_inheritance.py" "Demo/Colony chinchillas/tests/test_issue23_mating_compatibility.py" "Demo/Colony chinchillas/tests/test_issue_25_social_offers.py" "Demo/Colony chinchillas/tests/test_issue24_silent_failures.py" "Demo/Colony chinchillas/tests/test_storage.py" "Demo/Colony chinchillas/tests/test_colony_dt_invariance.py"
```

`91 passed in 29.53s`

```
python3 tools/depmap.py check
```

`import contract: ok`

## Defects

None in the product change for the round-2 checklist.

### [MINOR] Default live-tick test does not observe `sniff_greet`

- **Steps**: 1) Run `test_live_runner_ticks_keep_sibling_kin_and_block_mount` or an independent 90–100 tick colony with the birth floors in place. 2) Read sibling `interaction_history`.
- **Expected**: The live test would show the social offer that failed in round 1, or the spec would say that default floors make later sibling sniff optional.
- **Fact**: `_choose_social_offer` reacquaints a known contact only when `familiarity < 0.35` or `affinity < 0.12`. Birth floors `0.45` / `0.20` sit above those gates, so 40 independent seeds of 100 ticks never recorded sibling `sniff_greet`. Seed 29 recorded `share_knowledge` instead. `kin` still held and `mount_display` stayed blocked. Independent QA lowered the ties after birth and then saw live `sniff_greet` keep `kin`. Explicit `send_social_offer` / `receive_social_offer` tests already cover the sticky write.
- **Where**: `Demo/Colony chinchillas/tests/test_issue_29_estrus_kinship.py` (`test_live_runner_ticks_keep_sibling_kin_and_block_mount`); chooser in `Demo/Colony chinchillas/src/colony_agent.py` (`_choose_social_offer`)
- **Severity**: minor

## Recommendations

- In the live-tick test, either lower sibling `familiarity` / `affinity` after birth or assert that a later explicit `sniff_greet` still keeps `kin`, so the round-1 offer is visible on the runner path.
- Keep the full suite on CI. Do not treat the in-progress `pytest` check as a pass.

## Release readiness

Ready with caveats. The round-1 `sniff_greet` finding is closed on targeted tests and independent live-path probes. CI on `81aded1` had not finished at the one look, and the full suite was not run locally. Merge is out of scope for this pass.
