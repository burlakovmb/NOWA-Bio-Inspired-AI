# Issue #116, fix 1: the colony bridge keeps the overflow offsets

Russian: [issue-116-overflow-offset.ru.md](issue-116-overflow-offset.ru.md)

Baseline: `c23bb87` (main). Colony demo only, `src/` is not touched.

Code: `Demo/Colony chinchillas/src/colony_swarm_bridge.py`, `tools/bench_issue_112_colony.py`. Test: `Demo/Colony chinchillas/tests/test_colony_swarm_bridge.py`. Results: [QA report](../qa/issue-116-overflow-offset.en.md).

---

## 1. Problem

A zone has 8 fixed places. For every animal beyond the eighth `_overflow_offset` built `random.Random(str)`, and `sync_positions` runs twice per tick. Seeding from a string hashes it with SHA-512, which in the `random` of PyPy is pure Python. In a 60-minute colony run `sync_positions` took 27 % of the time under PyPy and 4 % under CPython.

## 2. Solution

The offset depends only on the animal, the zone and the index, so `ColonySwarmBridge` keeps it: `_overflow_offsets` maps an animal to its offsets by zone and index. An offset is worked out once, with the same seed string as before. `remove_agent` drops the offsets of the animal, so the store does not outlive the colony's animals. The colony window already keeps its own offsets the same way (`colony_gui/cage_view.py`).

`tools/bench_issue_112_colony.py` had a cache of these offsets, marked as temporary until #116 is closed. It is removed together with `--no-offset-cache` and the `offset_cache` field. Digests do not change. A PyPy run of a tree older than this change is slower with the bench from now on; `Docs/specs/issue-124-bench-workflow.en.md` says so in its limits.

## 3. Not in this change

- The other pair loops named in the issue.
- `_unknown_zone_offset`: it is called only for a zone the bridge does not know.
