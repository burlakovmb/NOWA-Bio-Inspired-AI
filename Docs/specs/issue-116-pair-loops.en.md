# Issue #116: repeated work in the colony's pair loops

Russian: [issue-116-pair-loops.ru.md](issue-116-pair-loops.ru.md)

Baseline: `0a64000` (main). Colony demo only, `src/` is not touched. The first two fixes of #116 are described in [issue-116-overflow-offset.en.md](issue-116-overflow-offset.en.md) and [issue-116-sleep-chains.en.md](issue-116-sleep-chains.en.md).

Code: `colony_swarm_bridge.py`, `agent_knowledge.py`, `colony_storage.py`, `colony_agent.py`, `zone_snapshot.py`, `simulation_runner.py` in `Demo/Colony chinchillas/src/`. Results: [QA report](../qa/issue-116-pair-loops.en.md).

---

## 1. Problem

Some functions of the colony go through pairs of animals on every tick, so their cost grows with the square of the population. Part of that work repeats what the tick before has already worked out. This change removes the repeats. The behaviour of the colony stays the same, bit for bit.

## 2. Changes

| Function | Repeated work | Now |
| --- | --- | --- |
| `ColonySwarmBridge.sync_positions` | Twice per tick every animal is moved to its place and checked against all the others, although most ticks nobody changes zone | The pass is skipped while everybody stands where the last pass put them |
| `KnownAgent.decay` | For every known animal on every tick: two powers that depend only on `dt`, and a rebuilt list of hearsay | The powers are worked out once per animal and tick and passed in; the list is rebuilt when its oldest item expires |
| `ChinchillaAgent._perception_candidates` | A dictionary of places in the colony, sorted for every animal | One pass over the tick snapshot, which is already in colony order |
| `SimulationRunner._turn_order` | The animals of the zone are filtered out of the zone and all its neighbours | They are read from the snapshot's zone group |

## 3. Why the result is the same

**Position sync.** A place depends on the zone, the animal and its number among the animals of the zone. If a pass placed everybody at the first attempt, every pair has been checked for a collision at its final places, so the next pass would send everybody to the same places and refuse nobody. The bridge remembers who stood where after such a pass (`_settled`) and compares it with who stands where now: a birth, a death, a change of zone or a move from outside makes the lists differ, and the full pass runs. After a pass with a refused attempt nothing is remembered. Who is asleep is still read on every call.

**Hearsay.** The list is ordered by the time it was heard, because `add_hearsay` appends, so nothing has expired while the first item is fresh. A saved file could hold another order, so `ColonyStorage` sorts the list when it loads it. It also drops an item whose time is NaN; `decay` dropped such an item on the first tick before.

The one exception is a damaged save that lost the colony's clock but kept later hearsay times: such an item holds back the expiry of the ones after it. Hearsay is read only by the inspector's counters and the next save, so no decision depends on it.

**Perception and turn order.** The snapshot lists the animals in colony order, the order the old code restored by sorting. A known animal past the horizon is still perceived as `distant`. The number of draws from the colony's generator does not change.

## 4. Not in this change

- `_compute_conflict`, about 3 % of a run under CPython. Its table of past fear contagion is never cleared; clearing it would change the low bits.
- The body step `organism_step`, the largest cost of the colony. It does not depend on the population; #114 is about it.
- The signal pass of the swarm: #23 has already removed it from the tick.
- PyPy for the benches: the manual bench workflow already offers it ([issue-124-bench-workflow.en.md](issue-124-bench-workflow.en.md)).
