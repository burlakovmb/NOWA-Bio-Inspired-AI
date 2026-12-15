# QA report — Issue #23 PR-A (docs and cleanup)

Russian version: [QA_ISSUE23_PR_A.ru.md](QA_ISSUE23_PR_A.ru.md)

Scope: issue #23 points 1, 3, and 5 only.

## Changes verified

| Item | Result |
|------|--------|
| README epigenome wording (Lamarckian option; colony birth passes genome only) | Docs updated per owner spec |
| Colony docs: swarm signals dormant (external observations; alarm/fear contagion for social influence) | `SPEC_ColonySwarmBridge`, `IMPLEMENTATION_DESCRIPTION`, `COLONY_SPEC` |
| Removed `SimulationRunner` call to `swarm.update_ecology` | Code change in `simulation_runner.py`; bridge method kept |

## Commands and results

From repository root:

```bash
# Trajectory parity (simulated clock), seeds 3 and 6, 12 min, 12 animals
for s in 3 6; do
  python3 tools/bench_issue_28_colony.py --first-seed "$s" --seeds 1 --animals 12 --minutes 12 --sim-clock
done
```

Before and after removing `update_ecology` from the runner (same branch comparison on `team/issue-23-pr-a-docs`):

| seed | deaths | births | digest |
|------|--------|--------|--------|
| 3 | 0 | 0 | `53190f050d85a4b6` |
| 6 | 0 | 0 | `35344ab9a61b904e` |

Digests and demographics match.

```bash
pip install -r requirements-dev.txt
python3 -m pytest -q --no-header -p no:warnings "Demo/Colony chinchillas/tests"
```

Result: **353 passed**.

```bash
python3 tools/check_markdown_links.py 2>&1 | tail -n 1
```

Result: **204 broken relative link(s)** (unchanged from `main`; no new broken links introduced by this PR).

## Notes

- `swarm.update_signals()` remains in `SimulationRunner.tick`; removal is an open question to the owner (AleChief).
- Paper not modified (point 1).