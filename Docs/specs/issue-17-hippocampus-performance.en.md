# Issue #17 — hippocampus per-step cost: exact constant-factor optimization

Russian: [issue-17-hippocampus-performance.ru.md](issue-17-hippocampus-performance.ru.md)

Part of #17. Does not close it.

`src/hippocampus.py` gets faster loops with the same results. Nothing else in `src/` changes. Biological rules, thresholds, learning parameters and the saved format are untouched. Each activation and each store at capacity still costs time linear in the number of stored episodes. This change lowers the constant. It does not remove the linear term. Measured numbers are in [issue-17-hippocampus-performance-2026-11-28.en.md](../qa/issue-17-hippocampus-performance-2026-11-28.en.md).

---

## 1. Starting point

The issue was written against `3c70385`. At `0e486e1` (the base of this change) the module already has:

- feature and context-token bitmasks, so set Jaccard is a popcount;
- an aligned fast path in `_ensure_signature_store`, so recall no longer rebuilds the trace list;
- one decay factor per distinct anchor stamp;
- per-trace novelty maxima that are updated incrementally as the window slides;
- a linear victim search instead of a full sort when one store overflows by one;
- a cached activation drive similarity and an upper-bound skip in `activate`.

Profiling at `0e486e1` (n = 5000, about half the store matching each query) puts the time in:

1. the `activate` loop, with two `_mask_jaccard` calls per trace;
2. eager decay;
3. the novelty update on each store at capacity, where `_novelty_recompute_one` dominates: traces whose best match left the window are rescanned, often hundreds per store;
4. the eviction scan, which builds a 5-tuple key per trace;
5. smaller passes: the alignment walk, `_ensure_masks`, and the id count in `_assign_episode_id`.

## 2. Changes (all in `src/hippocampus.py`)

| Path | Change | Why the result is identical |
| --- | --- | --- |
| `activate` main loop | `_mask_jaccard` for features and context tokens is inlined | Same branches (both masks 0 → 1.0, no common bit → 0.0) and the same division `common / float(left_count + right_count - common)` with the stored counts. The per-trace `_fs_key`/`_fs_val` cache is still read and written exactly as before. |
| `activate` fallback (nothing matched) | Only traces sharing a feature bit are collected and sorted | Only those can have similarity > 0, and the old loop stopped at the first 0. A stable descending sort keeps the relative order the sort of every trace gave them. Every mask is already stamped by `_ensure_masks`, so the removed per-trace stamp check could not fire. |
| `_novelty_recompute_one` | Jaccard inlined. A zero similarity is skipped. Window masks, counts and ids are read once per sync (`_novelty_members`) | The running maxima start at 0.0 and only grow, so a zero never changes them. The masks cannot change during one sync. Which traces are recomputed, promoted or updated is unchanged, so every `_nov_*` cache field stays the same. |
| `_sync_novelty_cache` slide loop | Jaccard against the added trace inlined. The zero case still runs the old comparisons | Same values, same decisions per trace. |
| `_sync_novelty_cache(masks_ready=...)` | The second sync inside `_enforce_capacity` skips `_ensure_masks` | The first sync of the same call stamped every mask, and only deletions happen in between. A direct call (tests) still stamps first. |
| `_enforce_capacity`, overflow 1 | A trace whose blend is strictly above the current worst blend does not build or compare its key | A tuple comparison is decided by its first unequal field, so such a key cannot be smaller. NaN compares False and takes the full path. `reinforcement_count`, `last_activated` and `episode_id` are still read for every resident in the old order, so a resident without `episode_id` still raises `AttributeError` at the same point. |
| `_apply_decay` | A trace whose anchor equals the first trace's anchor reuses that anchor's factor | Equal stamps (including `0.0` and `-0.0`) are the same factor-table key with the same positive gap. A non-elapsed, future or NaN anchor takes the old path. Writes, clamps, the minimum weight and pruning are unchanged. |
| `_ensure_masks`, `_assign_episode_id` | `getattr(x, name, default)` replaced by a direct read in `try`/`except AttributeError` | Same truth test, same exceptions. |

## 3. What is deliberately not changed

- **Decay stays eager.** Every public call multiplies every elapsed trace and its `Experience.activation_energy`. Sleep, storage, the agent and tests read those energies between hippocampus calls. The decay blend `0.9·0.5^s + 0.1·(1−r)^s` is not multiplicative over split intervals, and float rounding depends on the call sequence. Lazy or closed-form decay from timestamps would therefore change observable values.
- **No new index.** An inverted feature index would only save the cheap per-trace mask test, because decay and the alignment walk keep a linear pass anyway. It would add invalidation duties on every store, reinforce, eviction, pruning, list replacement, load and direct `_stamp_signature`.
- **No new state.** `NOWAHippocampus.__init__`, the `SignatureTrace` fields and slots, `export_persistent_state`/`import_persistent_state` and the JSON save are unchanged. Saves of the same history are identical in every field. The persisted `id()` values (`nov_ids`, `_nov_arg`, `_nov_arg2`) are process addresses in both versions.
- **Unchanged paths:** `reinforce`, `recall_signature`, `recall_by_drive`, `get_candidates_for_sleep`, `get_statistics`, `_feature_frequency`.

## 4. Complexity after the change

Per call, with n stored episodes:

| Operation | Cost |
| --- | --- |
| `activate` | O(n). Decay, alignment, `_ensure_masks` and the per-trace bound test cover every trace. Full similarity runs for every trace that passes the bound. Sorting the m matches is O(m log m). All-match activation returns n episodes. With zero overlap and drive `(1, 0, 1)` the bound at threshold 0.2 cannot skip a trace, so the old work remains. |
| `store` at capacity | O(n). Decay, alignment, the id count, the slide loop and the eviction scan cover every trace. Traces whose novelty argmax left the window take 25 comparisons each (novelty window 25). After `_nov_valid = False` (reinforce, pruning, load, or eviction inside the window) the full recompute is O(25·n). |
| `recall_signature` | O(n log n), unchanged. `Agent` calls it every decision when activation returns nothing. |
| `reinforce`, `get_candidates_for_sleep`, `get_statistics`, `_feature_frequency` (paths with more than `max_features` features) | Unchanged. |

## 5. Equivalence checks

- `tests/test_issue17_hippocampus_differential.py` loads the unmodified module from git blob `a7600722` (commit `0e486e1`, SHA-256 of LF bytes `7fe07f06…b912c`), or from `NOWA_HIPPOCAMPUS_BASE`.
  - Each version runs with its own copy of `experience.py` and its own scripted clock.
  - Both versions receive the same seeded operations, including list replacement, direct field writes, parameter changes, NaN values, reversed clocks, save/reload and a handoff between versions.
  - After every operation, returns, all Experience and SignatureTrace slots, hippocampus state and clock-call counts are compared bit for bit.
  - A subprocess test runs real `Agent.step`/`Agent.sleep` with JSON saves: continue, reload, and loading each version's save in the other.
  - Only a missing reference skips these tests (no git, not a checkout, or the blob absent).
- Two targeted cases cover branches the random streams reach rarely. One is an unstamped trace at a capacity store: the first sync must stamp it. This also covers main-era traces restored without scan caches, a supported legacy state. The other is both masks zero (Jaccard 1.0), which only a malformed imported bit table can produce. Each case has a reference-comparison test and a history-free test.
- `tests/test_issue17_hippocampus_exactness.py` needs no history. It compares the shortcut paths with unshortcut computations: activation at several thresholds, novelty against a fresh scan, the victim against a full key sort, and decay anchors against the closed form. It also checks the id and capacity edge cases.

## 6. Reproduce

```bash
python -m pytest -q tests/test_issue17_hippocampus_differential.py tests/test_issue17_hippocampus_exactness.py
git show 0e486e1:src/hippocampus.py > /tmp/hippocampus_0e486e1.py
python tools/bench_hippocampus.py --reference /tmp/hippocampus_0e486e1.py --out bench.json
```

`NOWA_ISSUE17_DIFF_SEEDS` and `NOWA_ISSUE17_DIFF_LENGTH` lengthen the differential streams. The benchmark times both versions in one process, alternating which one runs first, and checks that both made the same clock calls.
