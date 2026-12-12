# Issue #112 — use-dependent forgetting of cortical patterns

Russian: [issue-112-cortical-forgetting.ru.md](issue-112-cortical-forgetting.ru.md)

Branch `fix/issue-112-cortical-forgetting`. Baseline: `44000ab` (main after PR #106).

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

### 2.2 One count per episode and one strength step per night

`deep_sleep` runs several cycles, and each cycle clusters the same candidates, so the masses grew by about the number of cycles per episode. Inside `deep_sleep` the sleep manager now keeps two per-night sets, cleared in `_close_night`:

- episodes already counted (by `episode_id`): `_consolidate_cluster` adds the evidence only of episodes not counted yet this night, and skips the store when none is left;
- patterns already reinforced: the `+0.1` strength step is applied once per night per pattern (`store_pattern(..., reinforce_strength=False)` after the first).

Outside `deep_sleep` (a direct `sleep_cycle` call) every call counts, as before, and no night is closed: a host that only calls `sleep_cycle` gets no forgetting. `Agent.sleep` goes through `deep_sleep`; Tamagochi calls `sleep_cycle` for its light sleep and `deep_sleep` for its deep sleep, so its cortex is bounded at the deep sleep. The hippocampal stability update of the cluster is unchanged.

### 2.3 Bounded strength, weaker fresh traces

- `strength_cap = 1.0`: the `+0.1` step and the dopamine boost are capped (`CortexMemory.cap_strength`). It equals the selector's clamp and the epigenome's `PATTERN_STRENGTH_RANGE`.
- `initial_strength = 0.8`: a new pattern starts below the cap, so reinforcement stays visible. The issue proposed 0.5. The selector reads `min(strength, 1.0)`, so at 0.5 a new pattern acted at half weight, and bench A 1× fell below #106 (mean 0.9844, 11/30 genomes worse with sleep): stop criterion S2. Of 0.7, 0.8 and 0.9, only 0.8 keeps benches A 1×, A 3× and B at the #106 level; the QA report gives the numbers. The value was chosen on the benches that check it, so the margin is small.

### 2.4 Bounded evidence that keeps the sign

At the end of the night, if `positive_mass + negative_mass > evidence_cap` (20), both masses are multiplied by `evidence_cap / total`. The valence is unchanged, old evidence is never reset by a later outcome, and new evidence keeps at least 1/20 of the weight, so the sign can follow a change of outcome. Inside a night nothing is rescaled. An unconditional leak of both masses is not used: near zero total the valence falls back to +1 and an old bad memory would turn into an endorsement.

### 2.5 Disuse decay and pruning

If `night − last_reactivated_night > idle_grace_nights` (3), the strength is multiplied by `1 − idle_decay_per_night · (1 − 0.5·|valence|)` with `idle_decay_per_night = 0.15`: 15 % a night for an ambivalent pattern, 7.5 % for a strongly good or bad one. The masses, and so the valence, are not touched. A pattern below `prune_strength` (0.1) is removed. A pattern stored at 0.8 and never used again is removed on the 17th closed night if ambivalent and on the 31st if strongly signed. These lifetimes hold without the sleep dopamine boost of `main` (section 7): at dopamine `0.4` and 3 cycles a night they are 26 and 125 nights.

### 2.6 Capacity eviction

If more than `cortex.capacity` patterns remain, the lowest by `strength · (0.5 + 0.5·|valence|) · eviction_recency^idle_nights` (`eviction_recency = 0.8`, the `ChainMemory.close_night` scheme of #86) are removed. Patterns reactivated this night go last, and the signature breaks ties, so a run repeats. Without a positive `capacity` attribute the step is skipped.

### 2.7 Order inside `close_night()`

Cap every strength (a save from before the cap can hold hundreds) and stamp the waking reactivations → evidence rescale → disuse decay → prune → capacity eviction → `night += 1`. The returned counts (`cortex_reactivated`, `cortex_rescaled`, `cortex_decayed`, `cortex_pruned`, `cortex_evicted`) join the sleep statistics; `CortexMemory.removal_counts` keeps the totals of removals by pruning and by capacity.

### 2.8 Persistence and older data

- `AgentStorage` saves `cortex_night` and the waking reactivations not yet stamped by a night (`cortex_awake_reactivated`, a transient layer like the labile one); the stamp is a pattern attribute and is saved with the pattern. A save without `cortex_night` keeps the live counter.
- A pattern restored without masses (`state_codec`) gets `positive_mass = max(1, source_experiences)` instead of 1.0, so a legacy pattern built from 5 episodes does not flip to negative after 2 punished episodes. The same default (`max(1, reinforcement_count)`) applies to rows without masses in `AgentFactory._extract_cortex_patterns` / `_apply_cortex_patterns` and in `EpigenomeSnapshot.extract` / `from_dict`. Valence stays +1, as decided in #85.
- `AgentFactory` carries the stamp through its own cortex round trip (`_extract_cortex_patterns` → `_apply_cortex_patterns`). An inherited epigenome trace has no stamp, because the parent's night counter means nothing to the child; it reads as reactivated on the child's next night. The night counter is not inherited either: the child has its own sleep history. This is a deliberate departure from the letter of acceptance criterion 8 ("transfer and inheritance carry the stamp and the night counter"): a transfer within one agent carries them, inheritance does not.

---

## 3. Parameters

All values are engineering choices; none is a biological constant. Each mechanism has an inert value that reproduces the cortex before #112, for bisection.

| Parameter | Default | Inert | Where |
|---|---|---|---|
| `strength_cap` | 1.0 | `None` | `CortexMemory` |
| `initial_strength` | 0.8 | 1.0 | `CortexMemory` |
| `strength_step` | 0.1 | 0.1 | `CortexMemory` |
| `evidence_cap` | 20 | `None` | `CortexMemory` |
| `idle_grace_nights` | 3 | — | `CortexMemory` |
| `idle_decay_per_night` | 0.15 | 0.0 | `CortexMemory` |
| `prune_strength` | 0.1 | 0.0 | `CortexMemory` |
| `capacity` | set by the host (factory 256, colony 128) | unset or ≤ 0 (not reachable through `AgentConfig.cortex_capacity`: the factory and the colony take `max(1, …)`, so 0 becomes 1; inert is `cortex.capacity = 0` after spawning) | existing attribute |
| `eviction_recency` | 0.8 per idle night | — | `CortexMemory` |

The parameters are class attributes of `CortexMemory`, so an instance can override any of them. The plan of the issue names `strength_cap = 1.0` as inert; before #112 strength grew above 1.0 without a bound, so only `None` reproduces it.

---

## 4. Biological basis

Section 5 of the issue gives the counterpart of each mechanism and the references; this table only names what the code does.

| Mechanism | Counterpart | Engineering part |
|---|---|---|
| Stamp of the last reactivation, counted in nights | traces are maintained by use: retrieval and reconsolidation | the integer night; the two-tier write |
| Strength cap 1.0, fresh trace at 0.8 | bounded synaptic efficacy, scaling; a new trace is labile and weaker | 1.0 is a normalisation unit, 0.8 has no biological number and was tuned on the benches |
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

The settings of the shifting-place world, the genome founders and the seeding were confirmed by the owner in the issue thread.

---

## 6. Tests

`tests/test_cortical_forgetting.py`:

- stamp on store and on waking reactivation, written only at the end of the night; an unstamped pattern reads as reactivated on the next night;
- legacy masses from the episode count (codec, factory, epigenome); masses, stamp and night counter through an `AgentStorage` save and load; a save without masses loads as an endorsement; the stamp through the factory round trip, an inherited trace without a stamp;
- one count per episode and one strength step per night, in a unit test and in a real three-cycle night;
- strength cap after many stores and dopamine boosts; a fresh pattern below the cap; the inert strength settings;
- evidence rescale keeps the valence and bounds the total; a bad memory never turns positive through the rescale; a reversal changes the sign in 2 nights with the cap and in 41 without it;
- disuse decay and pruning after the expected number of idle nights; a reactivated pattern does not decay; decay keeps the valence; a significant pattern in use survives 300 nights;
- capacity: the bound holds, the eviction order, tonight's patterns last even when weaker, among idle patterns the ambivalent and the longer idle go first, pruning before eviction and a pattern at the floor kept, repeatable order, no bound without a capacity, the factory capacity reaches the cortex;
- a strength from an older save capped at the end of the night; a failed sleep cycle clears the night sets;
- the waking reactivations survive a save before the night; pattern rows and snapshots without masses take the episode count; a cluster whose episodes were already counted this night is not counted as consolidated.

`tests/test_issue85_sleep_choice_and_freeze.py`: a record without masses now has the positive mass of its episode count (3.0, not 1.0); a punished pattern is not weakened below the strength of a fresh trace (instead of 1.0).

---

## 7. Found along the way, not changed

- `AgentFactory._extract_cortex_patterns` joins the context tokens of a signature into one string (`"a|b|c"`), and `_apply_cortex_patterns` rebuilds the signature as `("a|b|c", "action:x")`. A transferred pattern then rarely matches a waking context of several tokens. This is older than #112 and applies to every epigenome transfer and injection.
- `CorticalPattern.decay_strength` is never called and decays by wall-clock time since creation, which section 5 of the issue forbids for forgetting.
- The sleep dopamine boost (`_apply_neuromodulators_during_sleep`) multiplies the strength of every pattern by `1 + 0.05·dopamine` in each cycle, used or not. #112 only caps it. It cancels most of the disuse decay, so in the shifting world pruning removes nothing and capacity does all the removing. Limiting it to the patterns reactivated tonight would change a mechanism of `main` and is left to the owner.
- The colony calls `deep_sleep` every 900 s of sleep, so its cortical and chain nights (#86) are consolidation slices, not sleep bouts. Animals wake to drink or eat, so 1–3 slices come in a row (a 60-minute probe: mean 1.55, at most 3), and a pattern matched in every waking spell stays inside the 3-night grace. One sleep bout still spans about 6–7 slices with these short wakes in between, so a pattern that the short wakes do not match (say, an avoidance pattern while the animal only drinks) ages by up to 6–7 nights per bout. Counting a night only after `Agent.lived_steps` moves was tried and dropped: Tamagochi and the Virtual company onboarding record experience without `Agent.step`, and their night froze.
