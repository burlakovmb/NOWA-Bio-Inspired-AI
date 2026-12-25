# QA — issue #114, variant A: reuse the affect snapshot unless regulation ran

Russian: [issue-114-snapshot-reuse.ru.md](issue-114-snapshot-reuse.ru.md). Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/114. Decision: variant A in the [issue comment of 2026-12-25](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/114#issuecomment-8073492593). PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/155. Branch: `team/issue-114-snapshot-reuse`. HEAD at run time: `84b0f04` (`84b0f041a479e64a7ee8e764e3d5e14b65e4d833`). Baseline: `d66c046` (`d66c046158ab35414aed6d78386eca19279a4654`, `main`).

Product code and developer tests were not changed in this pass. No new PR was opened and nothing was merged. CI was not awaited. The full pytest suite was not run locally.

Machine: Python 3.12.3, pytest 9.2.0. Core probes used `PYTHONPATH=src`. Colony runs used a worktree of `main` at `/tmp/nowa-main-114` and the branch tree, frozen `time.time()` starting at `1700000000.0` and advancing by `SimulationRunner.SIM_DT`.

## Verdict

**PASS.**

`organism_step` takes the second `_read_affect()` only when `regulate_affect` returns `regulation_active`. On a quiet body step without an internal cycle, `snapshot()` runs once instead of twice. Forced regulation, an impulse that mutates and then raises, a custom core, speech, the internal cycle, low energy and `NOWA_STRICT_ERRORS=1` stay bit-identical to `d66c046`. Colony digests for seeds 1–3 match `main`.

## Coverage

- scenarios: 21 passed / 0 failed / 3 not run. CI was looked up once and was still running.

| # | Check | Result |
| --- | --- | --- |
| 1 | Diff `main..HEAD` | Pass. Two files: `src/autonomous_organism.py` (+5/−1) and `tests/test_issue_114_snapshot_reuse.py`. Variant B was not done. `InternalSimulationLoop._read_affect_snapshot` is unchanged |
| 2 | Re-read criterion | Pass. The guard is `if bool(regulation.get("regulation_active"))`. `regulate_affect` stores a Python `bool`. The criterion is that the branch ran, not `affect_applied` |
| 3 | Snapshot consumers do not mutate `affect` / `affect["axes"]` | Pass. `_read_affect` copies `axes`. `regulate_affect`, `DriveSystem.update`, `_estimate_uncertainty` and `_estimate_prediction_error` copy or only read. Probe: the first snapshot object stayed equal to a deepcopy after a quiet step and after a forced step with speech and an internal cycle |
| 4 | Quiet step, no internal cycle: `snapshot()` count | Pass. `main`: 2 `snapshot()`, 2 `_read_affect()`. HEAD: 1 and 1. `regulation_active=False` |
| 5 | Forced regulation: second read | Pass. Axes `0.9`, `dt=0.25`: 2 reads, `regulation_active=True`, `affect_applied=True` |
| 6 | Impulse mutates then raises | Pass. 2 reads, `regulation_active=True`, `affect_applied=False` |
| 7 | Impulse raises before mutation | Pass. Developer test `test_snapshot_called_twice_when_impulse_raises_before_mutation`; independent differential vs the pinned step matched |
| 8 | Internal cycle still snapshots on its own | Pass. Quiet regulation, cycle triggered: `_read_affect` once, `snapshot()` twice (organism read + `_read_affect_snapshot`). Out of scope for #114, same as `main` |
| 9 | Low energy, internal cycles suppressed | Pass. `energy=0`, quiet step: 1 `snapshot()`, `suppress_internal_cycles=True` |
| 10 | `NOWA_STRICT_ERRORS=1`, `snapshot()` raises | Pass. `organism_step` raises `RuntimeError:snapshot-boom` on the first read, as on the previous double-read path |
| 11 | Custom core | Pass. A core that returns live `axes` from `snapshot()`: `_read_affect` still copies; forced differential vs `d66c046` matched. A core that is not an `AffectiveSpace` subclass: quiet `snapshot()` count 1; quiet and forced steps match the pinned step |
| 12 | Speech path | Pass. Forced axes, `relevance=0.9`, `social_drive=0.9`: speech fired, first snapshot unmutated, 24-step differential vs the pinned step matched |
| 13 | `dt=0` | Pass. `_sanitize_dt` lifts non-positive `dt` to `_dt_min`. Quiet and forced 8-step runs match the pinned step |
| 14 | Pinned reference is `main` | Pass. `d66c046:src/autonomous_organism.py` blob `581e9b57fb27bccd5448135f90a215ed68ba5b6c`, sha256 `206bd667fa30b21fa1cf1842012f58b483f14ea4998b4ead42f461ff5de65e7d`. Extracted `organism_step` still contains two `affect = self._read_affect()` and no `regulation_active` guard |
| 15 | Developer differential tests | Pass. `tests/test_issue_114_snapshot_reuse.py`: 27 passed, 0 skipped, 0.83 s. Quiet and forced regulation, fail-before, fail-after, non-numeric axis, core `Agent`, colony animal, harness control |
| 16 | Neighbour regression | Pass. `tests/test_issue_114_snapshot_reuse.py` + `tests/test_issue_78_affect_time.py` + `tests/test_autonomous_organism.py` + `tests/test_issue_14_core_determinism.py`: 61 passed, 3.15 s |
| 17 | Import contract | Pass. `python tools/depmap.py check`: `import contract: ok` |
| 18 | Negative control, never re-read | Pass as a harness check. Independent mutant that keeps the first snapshot always diverged from the pinned step at forced step 1, and at mutate-then-raise step 1. The committed tests do not include this mutant |
| 19 | Negative control, re-read only on `affect_applied` | Pass as a harness check. Forced successful impulse: mutant matched the pinned step (`entered=12`, `applied=12`). Mutate-then-raise: diverged at step 1. The committed tests do not include this mutant |
| 20 | Colony trajectory vs `main` | Pass. 12 founders with `GenomeVector.default()`, `physiology_as_policy=True`, sim clock. Digest covers zone, action, sleep, stress, energy, axes, drives, neuromodulators. Seeds 1–3, 60 s: match, regulation hits 0. Seed 1, 120 s: match, 1201 ticks, regulation hits 0. Seed 1, 30 s, every axis set to `1.0` each second: match, regulation hits 684 on both trees |
| 21 | Public contract and biology of the core | Pass. `organism_step` signature and tick keys unchanged. Regulation still writes the same impulse when the branch runs. Genes, `AffectiveSpace.snapshot` and neuromodulator updates are outside the diff |
| 22 | CI on PR #155, one look, no watch | Recorded. Check `pytest` on `84b0f04` was `in_progress` ([run 51830371699](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51830371699)). Combined status `pending` |
| 23 | Full local pytest | Not run. Left to CI, as instructed |
| 24 | 45-minute colony, seed 3, PyPy | Not run. Outside this pass; issue #114 measured that on the patched process, not on this commit |
| 25 | Wall-clock GUI colony | Not run. Tick cost changes the run by design (#14) |

Targeted tests, exit 0:

```
SDL_VIDEODRIVER=dummy python3 -m pytest -q --no-header tests/test_issue_114_snapshot_reuse.py tests/test_issue_78_affect_time.py tests/test_autonomous_organism.py tests/test_issue_14_core_determinism.py
```

`61 passed in 3.15s`

```
python3 tools/depmap.py check
```

`import contract: ok`

Colony digest, seed 1, 60 s, both trees: `ffbad1617c3c7b005a6cf982f5f281dd36356bdadc37859317a20ecce165c0b2`.

## Defects

None in the product change.

### [MINOR] Developer tests have no negative control
- **Steps**: 1) Read `tests/test_issue_114_snapshot_reuse.py`. 2) Look for a mutant that always keeps the first snapshot, or that re-reads only when `affect_applied`.
- **Expected**: Issue #114 acceptance used those two controls so a stale snapshot is visible. QA was asked to confirm the tests catch `affect_applied` and a missing second read.
- **Fact**: The file compares HEAD with the pinned `d66c046` step and counts `snapshot()`. It does not run the two mutants. Independent QA mutants did diverge: never re-read at forced step 1; `affect_applied` at mutate-then-raise step 1.
- **Where**: `tests/test_issue_114_snapshot_reuse.py`
- **Severity**: minor

## Recommendations

- Add the two negative controls from issue #114 to the committed tests: always keep the first snapshot; re-read only when `affect_applied`. The mutate-then-raise core is already in the file.
- A short colony digest against `main` (frozen clock, seeds 1–3) is still only in this QA pass, not in CI.
- Keep the full suite on CI. Do not treat the in-progress `pytest` check as a pass.

## Release readiness

Ready with caveats. The variant A checklist passed on targeted tests and on the independent colony comparison. CI on `84b0f04` had not finished at the one look, and the full suite was not run locally. Merge is out of scope for this pass.
