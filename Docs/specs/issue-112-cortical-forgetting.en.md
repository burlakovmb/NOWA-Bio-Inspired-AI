# Issue #112 — use-dependent forgetting of cortical patterns

Russian: [issue-112-cortical-forgetting.ru.md](issue-112-cortical-forgetting.ru.md)

Branch `fix/issue-112-cortical-forgetting`. Baseline: `44000ab` (main after PR #106). After the review of PR #118 the branch contains `main` `7a3b030`, and the measurements of that round use it as the baseline.

Code: `src/sleep.py` (`CorticalPattern`, `CortexMemory`, `SleepManager`), `src/storage.py`, `src/state_codec.py`, `src/agent_factory.py`, `src/epigenome.py`. Test: `tests/test_cortical_forgetting.py`. Benches: `tools/bench_mem.py`, `tools/bench_issue_112.py`, `tools/bench_issue_112_colony.py`. Measurements: [QA report](../qa/issue-112-cortical-forgetting.en.md).

---

## 1. Problem

`CortexMemory` forgot nothing. `CorticalPattern.strength` only grew (`+0.1` per store, and the sleep dopamine boost multiplied every pattern every night), nothing removed a pattern, and the configured `cortex.capacity` (AgentFactory 256, colony 128) was never read. With the signed cortex of #85 punished episodes are stored again, so every good, bad and trivial trace was kept forever.

On `44000ab`, in a world where places move every 400 decisions, the cortex grows by about 58 patterns a night (about 4 700 after 80 nights, about half of them never matched while awake), and the waking step gets about three times slower. In the standard bench the evidence of one pattern reaches about 2 500 episodes, so after a reward reversal the valence of the reversed patterns stays near 0 for many nights.

The owner's requirement: remember good and bad experience, forget what was or became insignificant, keep the rule biologically plausible.

---

## 2. Solution

Everything that changes stable memory runs once per night at the end of `SleepManager.deep_sleep`, in `SleepManager._close_night` (the issue #86 hook, inside `learning_allowed()`), through the new `CortexMemory.close_night()`.

### 2.1 Night counter and reactivation stamp

- `CortexMemory.night` counts closed nights. Time is counted in sleeps, not in wall-clock seconds (the colony runs on a simulated clock, and a wall-clock rule would depend on the speed of the machine).
- `CorticalPattern.last_reactivated_night` is the night in which the pattern was last stored, reinforced or matched by the waking context.
- **Two tiers.** `store_pattern` runs during sleep and writes the stamp directly. While awake, `CortexMemory.activate` only adds the signature to a transient set (`_awake_reactivated`); `close_night()` copies it to the stamp and clears the set. Like `ChainMemory.close_night`, it relies on its caller to run inside `learning_allowed()`. `CorticalPattern.activate` (activation count, wall-clock `last_activated`) is unchanged.
- A pattern without a stamp (a save, a transferred row or an inherited trace from before #112) reads as reactivated on the next closed night, so old memory does not turn stale on loading.
- An empty waking context still returns every pattern, as before #112, but marks none as used: it matches none of them.
- `CortexMemory.reactivated_tonight(pattern)` tells whether the pattern was stored, reinforced or matched since the last closed night; a pattern without a stamp counts as reactivated. Section 2.9 uses it.

### 2.2 One count per episode and one strength step per night

`deep_sleep` runs several cycles, and each cycle clusters the same candidates, so the masses grew by about the number of cycles per episode. Inside `deep_sleep` the sleep manager now keeps two per-night sets, cleared in `_close_night`:

- episodes already counted (by `episode_id`): `_consolidate_cluster` adds the evidence only of episodes not counted yet this night, and skips the store when none is left;
- patterns already reinforced: the `+0.1` strength step is applied once per night per pattern (`store_pattern(..., reinforce_strength=False)` after the first).

Outside `deep_sleep` (a direct `sleep_cycle` call) no night is closed, and an episode adds its evidence once as well (since [issue #15, part 3](issue-15-decision-errors.en.md); before, every call counted): a host that only calls `sleep_cycle` gets no forgetting. `Agent.sleep` goes through `deep_sleep`; Tamagochi calls `sleep_cycle` for its light sleep and `deep_sleep` for its deep sleep, so its cortex is bounded at the deep sleep. The hippocampal stability update of the cluster is unchanged.

### 2.3 Bounded strength, weaker fresh traces

- `strength_cap = 1.0`: the `+0.1` step and the dopamine boost are capped (`CortexMemory.cap_strength`). It equals the selector's clamp and the epigenome's `PATTERN_STRENGTH_RANGE`.
- `initial_strength = 0.5`, the value of the issue: a new pattern starts below the cap, so reinforcement stays visible. The selector reads `min(strength, 1.0)` as a weight, so a fresh pattern also acts at half weight, and bench A 1× is below `main`: mean 0.9845 against 0.9891, 11/30 genomes worse with sleep against 10/30. This is stop criterion S2 of the issue; it is recorded and not worked around. The first version of the PR used 0.8, chosen on the benches that check it, and the owner rejected that in the review of PR #118 as tuning to the gate. With the inert value 1.0 bench A 1× equals `main` on every genome. A selector that reads the strength relative to the cap would remove the cost, but it is a new mechanism and is not added here. The QA report gives the numbers. The start of 0.5 also moves the issue 96 golden slice of the Virtual company demo: one choice of the buyer of 20 in `seed3_price_on` and two of 90 in `seed42_q1_d90_price_on`, with the same accepted orders, `cost_efficiency` and `cost_vs_chance`. With a start of 0.8 or 1.0 the slice equals the old fixtures. The two fixtures are recaptured with the start of 0.5, as the owner decided.

### 2.4 Bounded evidence that keeps the sign

At the end of the night, if `positive_mass + negative_mass > evidence_cap` (20), both masses are multiplied by `evidence_cap / total`. The valence is unchanged, old evidence is never reset by a later outcome, and new evidence keeps at least 1/20 of the weight, so the sign can follow a change of outcome. Inside a night nothing is rescaled. An unconditional leak of both masses is not used: near zero total the valence falls back to +1 and an old bad memory would turn into an endorsement.

### 2.5 Disuse decay and pruning

If `night − last_reactivated_night > idle_grace_nights` (3), the strength is multiplied by `1 − idle_decay_per_night · (1 − 0.5·|valence|)` with `idle_decay_per_night = 0.15`: 15 % a night for an ambivalent pattern, 7.5 % for a strongly good or bad one. The masses, and so the valence, are not touched. A pattern below `prune_strength` (0.1) is removed. A pattern stored at 0.5 and never used again is removed on the 14th closed night if ambivalent and on the 25th if strongly signed. Dopamine no longer stretches these lifetimes (section 2.9): only the night that stores the pattern boosts it, which adds at most one night to the 14 and two to the 25 (dopamine `0.9`, 3 cycles a night).

### 2.6 Capacity eviction

If more than `cortex.capacity` patterns remain, the lowest by `strength · (0.5 + 0.5·|valence|) · eviction_recency^idle_nights` (`eviction_recency = 0.8`, the `ChainMemory.close_night` scheme of #86) are removed. Patterns reactivated this night go last, and the signature breaks ties, so a run repeats. Without a positive `capacity` attribute the step is skipped.

### 2.7 Order inside `close_night()`

Cap every strength (a save from before the cap can hold hundreds) and stamp the waking reactivations → evidence rescale → disuse decay → prune → capacity eviction → `night += 1`. The returned counts (`cortex_reactivated`, `cortex_rescaled`, `cortex_decayed`, `cortex_pruned`, `cortex_evicted`) join the sleep statistics; `CortexMemory.removal_counts` keeps the totals of removals by pruning and by capacity.

### 2.8 Persistence and older data

- `AgentStorage` saves `cortex_night` and the waking reactivations not yet stamped by a night (`cortex_awake_reactivated`, a transient layer like the labile one); the stamp is a pattern attribute and is saved with the pattern. A save without `cortex_night` keeps the live counter.
- A pattern restored without masses (`state_codec`) gets `positive_mass = max(1, source_experiences)` instead of 1.0, so a legacy pattern built from 5 episodes does not flip to negative after 2 punished episodes. The same default (`max(1, reinforcement_count)`) applies to rows without masses in `AgentFactory._extract_cortex_patterns` / `_apply_cortex_patterns` and in `EpigenomeSnapshot.extract` / `from_dict`. Valence stays +1, as decided in #85.
- `AgentFactory` carries the stamp through its own cortex round trip (`_extract_cortex_patterns` → `_apply_cortex_patterns`). An inherited epigenome trace has no stamp, because the parent's night counter means nothing to the child; it reads as reactivated on the child's next night. The night counter is not inherited either: the child has its own sleep history. This is a deliberate departure from the letter of acceptance criterion 8 ("transfer and inheritance carry the stamp and the night counter"): a transfer within one agent carries them, inheritance does not. The owner accepted it in the review of PR #118.
- When an epigenome blend replaces a pattern the agent already had with a stronger inherited one (`EpigenomeSnapshot.inject`), the row keeps the stamp of the agent's own pattern: a blend is not a use of it.

### 2.9 Sleep dopamine boost only for the patterns reactivated that night

This changes a mechanism of `main`, as the owner decided in the review of PR #118. `_apply_neuromodulators_during_sleep` multiplied the strength of every pattern by `1 + 0.05·dopamine` in each cycle, used or not. At dopamine `0.9` and 3 cycles that is ×1.141 a night: a strongly signed unused pattern (decay ×0.925) was never pruned, and an ambivalent one (×0.85) lived 75 nights instead of 14. Now the boost reaches only the patterns for which `CortexMemory.reactivated_tonight` is true. `dopamine_boost_reactivated_only = False` restores the boost of every pattern. A pattern without a stamp (an inherited trace, an older save) reads as reactivated and gets the boost on its first night. A host that only calls `sleep_cycle` never closes a night, so every pattern keeps the stamp of the current night and the boost reaches all of them, as before #112.

One expectation of an existing test changes with it: `tests/test_qa_pr40_sleep_consolidation.py::test_second_sleep_does_not_repeat_capture_and_states_shy_decay` expected the strength of a pattern to grow in a second sleep that does not reactivate it, and now expects it unchanged.

---

## 3. Parameters

All values are engineering choices; none is a biological constant. Each forgetting parameter has an inert value that reproduces the cortex before #112, for bisection. The counting of 2.2 (one count per episode and one strength step per night) is a correction and has no switch: in a night of 3 cycles it differs from the cortex before #112 under every setting.

| Parameter | Default | Inert | Where |
|---|---|---|---|
| `strength_cap` | 1.0 | `None` | `CortexMemory` |
| `initial_strength` | 0.5 | 1.0 | `CortexMemory` |
| `strength_step` | 0.1 | 0.1 | `CortexMemory` |
| `evidence_cap` | 20 | `None` | `CortexMemory` |
| `idle_grace_nights` | 3 | — | `CortexMemory` |
| `idle_decay_per_night` | 0.15 | 0.0 | `CortexMemory` |
| `prune_strength` | 0.1 | 0.0 | `CortexMemory` |
| `capacity` | `None` on the class; set by the host (factory 256, colony 128) | `None` or ≤ 0 (not reachable through `AgentConfig.cortex_capacity`: the factory and the colony take `max(1, …)`, so 0 becomes 1; inert is `cortex.capacity = 0` after spawning) | `CortexMemory` |
| `eviction_recency` | 0.8 per idle night | — | `CortexMemory` |
| `dopamine_boost_reactivated_only` | `True` | `False` | `CortexMemory` |

The parameters are class attributes of `CortexMemory`, so an instance can override any of them. The plan of the issue names `strength_cap = 1.0` as inert; before #112 strength grew above 1.0 without a bound, so only `None` reproduces it. `tests/test_cortical_forgetting.py` checks that all inert values together reproduce the cortex before #112 over many nights; it compares with the formula of that cortex, with one store per pattern a night, and does not run the code of `main`.

---

## 4. Biological basis

Section 5 of the issue gives the counterpart of each mechanism and the references; this table only names what the code does.

| Mechanism | Counterpart | Engineering part |
|---|---|---|
| Stamp of the last reactivation, counted in nights | traces are maintained by use: retrieval and reconsolidation | the integer night; the two-tier write |
| Strength cap 1.0, fresh trace at 0.5 | bounded synaptic efficacy, scaling; a new trace is labile and weaker | 1.0 is a normalisation unit; 0.5 is the value of the issue and has no biological number |
| Sleep dopamine boost only for the patterns reactivated that night | dopamine strengthens the traces that are active during consolidation, not every stored trace | "reactivated that night" is the stamp of section 2.1; the factor `0.05` is unchanged from `main` |
| Evidence cap with one factor for both masses | bounded synapses forget old memories gradually; multiplicative scaling keeps ratios; extinction is new learning, not erasure | the value 20 |
| Disuse decay after a grace period, slower for strongly signed patterns | forgetting of unused traces; sleep downscaling; salient memories last longer | 15 %, 3 nights, 0.5; exponential instead of a power law; `\|valence\|` is a proxy for salience, not arousal |
| Pruning below 0.1 | elimination of weak, unused synapses | 0.1; pruning is permanent here, a pattern that matters again is re-formed from new episodes |
| Capacity eviction | finite resources and competition for allocation | the least plausible part, a safety net; QA reports removals by capacity against removals by pruning |

**Not done, because it is not biological** (QA checks each): no deletion or weakening because of one punishment; no flip or reset of a sign on reversal; no leak of both masses towards zero; no forgetting by wall-clock time; no forgetting by capacity alone (FIFO); no waking write to the stable tier.

---

## 5. Benches

- `tools/bench_mem.py` is the owner's prototype harness for the shifting-place world, committed unchanged so the baseline is comparable with section 2 of the issue: 10 places in use, 10 new ones every 400 decisions (`DRIFT=400`), a night every 200 decisions, 16 000 decisions, planning and imagination off. Command: `DRIFT=400 python tools/bench_mem.py <tree> sleep <seed> 16000 x 15400`.
- `tools/bench_issue_112.py contingency` reproduces benches A and B of #85 (the regression gate).
- `tools/bench_issue_112.py nights` runs bench A with a sleep every 200 decisions and samples the cortex after every night. Worlds: `standard`; `drift` (each context also carries `place:k`, the places in use, `--places`, move every 400 decisions; QA runs it with 10 places, as `bench_mem.py`, for the removal counts); `reversal` (from night 24, in danger `forage` is rewarded and evading is punished).
- `tools/bench_issue_112_colony.py` runs the #28 colony bench on the simulated clock with founders that have a genome (issue #109), samples population and cortex every 10 simulated minutes, and makes one seed give one run (issue #14: newborns and `SleepManager` have unseeded generators; the bench seeds them from a counter, draws `uuid4` from a seeded generator and runs with `PYTHONHASHSEED=0`, without changes to `src/` or `Demo/`). The seeding patch lives in `tools/` only and is temporary until #14 is closed; matched colony runs rely on it. `--no-genome` gives the #28 founders, the arm the owner asked for to link the baseline with the prototype runs of the issue.
- Both benches take `--cortex KEY=VALUE` for the Phase 6 variants (a `CortexMemory` class attribute, or a bench-only rule: `capacity=off`, `never_activated_decay=R`, `salience=evidence`), and the colony bench takes `--colony-capacity N`. The `close_night` statistics are summed over every animal, the dead included.
- Both benches also report what is removed and how the nights fall. `removed` / `cortex_removed` counts the removals by kind (pruned or evicted), action, valence class, idle class and whether the pattern was ever activated while awake. `night_runs` / `cortex_night_runs` counts the runs of nights closed in a row without a waking match in between, that is, how many nights a cortex passes between two waking matches. A waking spell in which no pattern matches does not end a run, and a run that is still open at the end is not counted, so this is not the length of a sleep bout.
- For the runs of this issue the colony bench cached `ColonySwarmBridge._overflow_offset`; a 75-minute run with and without the cache gave the same digest. Since #116 the bridge keeps the offsets itself, and the bench no longer has the cache, `--no-offset-cache` and the `offset_cache` field.

The settings of the shifting-place world, the genome founders and the seeding were confirmed by the owner in the issue thread.

---

## 6. Tests

`tests/test_cortical_forgetting.py`:

- stamp on store and on waking reactivation, written only at the end of the night; an unstamped pattern reads as reactivated on the next night;
- legacy masses from the episode count (codec, factory, epigenome); masses, stamp and night counter through an `AgentStorage` save and load; a save without masses loads as an endorsement; the stamp through the factory round trip, an inherited trace without a stamp;
- one count per episode and one strength step per night, in a unit test and in a real three-cycle night;
- strength cap after many stores and dopamine boosts; a fresh pattern below the cap; the inert strength settings; all inert values together reproduce the cortex before #112 over many nights;
- the dopamine boost reaches only the patterns reactivated that night; an unused pattern is pruned at dopamine 0.9 as at 0 (one or two nights later);
- an empty waking context marks nothing as used; an epigenome blend keeps the stamp of the pattern the agent already had; the capacity is declared on the class and unset by default;
- evidence rescale keeps the valence and bounds the total; a bad memory never turns positive through the rescale; a reversal changes the sign in 2 nights with the cap and in 41 without it;
- disuse decay and pruning after the expected number of idle nights; a reactivated pattern does not decay; decay keeps the valence; a significant pattern in use survives 300 nights;
- capacity: the bound holds, the eviction order, tonight's patterns last even when weaker, among idle patterns the ambivalent and the longer idle go first, pruning before eviction and a pattern at the floor kept, repeatable order, no bound without a capacity, the factory capacity reaches the cortex;
- a strength from an older save capped at the end of the night; a failed sleep cycle clears the night sets;
- the waking reactivations survive a save before the night; pattern rows and snapshots without masses take the episode count; a cluster whose episodes were already counted this night is not counted as consolidated.

`tests/test_issue85_sleep_choice_and_freeze.py`: a record without masses now has the positive mass of its episode count (3.0, not 1.0); a punished pattern is not weakened below the strength of a fresh trace (instead of 1.0).

`tests/test_qa_pr40_sleep_consolidation.py`: the changed expectation of section 2.9.

---

## 7. Found along the way, not changed

- `AgentFactory._extract_cortex_patterns` joins the context tokens of a signature into one string (`"a|b|c"`), and `_apply_cortex_patterns` rebuilds the signature as `("a|b|c", "action:x")`. A transferred pattern then rarely matches a waking context of several tokens. This is older than #112 and applies to every epigenome transfer and injection.
- `CorticalPattern.decay_strength` is never called and decays by wall-clock time since creation, which section 5 of the issue forbids for forgetting.
- **Known limitation, accepted by the owner in the review of PR #118.** The colony calls `deep_sleep` every 900 s of sleep, so its cortical and chain nights (#86) are consolidation slices, not sleep bouts. Animals wake to drink or eat, so 1–3 slices come in a row (a 60-minute probe: mean 1.55, at most 3), and a pattern matched in every waking spell stays inside the 3-night grace. The 180-minute runs of round 2 have longer runs of nights between two waking matches of a cortex: the mean is 1.76, and 4.3 % of them are 5 nights or longer, where a pattern matched before the run passes the grace. One sleep bout still spans about 6–7 slices with these short wakes in between, so a pattern that the short wakes do not match (say, an avoidance pattern while the animal only drinks) ages by up to 6–7 nights per bout. Counting a night only after `Agent.lived_steps` moves was tried and dropped: Tamagochi and the Virtual company onboarding record experience without `Agent.step`, and their night froze.
- The consolidation filter of `main` rejects every episode of a night when the global stability index is below `stability_index_threshold` (`SleepManager._episode_stability_flag`). On seed 2 of the shifting world it closes 9 nights of the first 30 on `main` as well. With forgetting, a long closed stretch empties the cortex: in one run of 12 (6 seeds, two settings of the dopamine rule) the sleep stored nothing for 60 nights in a row, and every pattern was pruned by night 44. The nights bench is not bit-stable on that seed: two runs with the same settings and the same hash seed differ. Of its 8 runs of 80 nights with forgetting (the head, the old dopamine rule and the two local variants of the bench), the cortex fell far below the capacity in 4, to `0` patterns in three and to `44` in one, and stayed at `256` in the other 4. #112 does not change the filter.
