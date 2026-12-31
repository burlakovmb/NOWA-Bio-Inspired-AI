# Sleep consolidation (NOWA core)

Russian: [SLEEP.ru.md](SLEEP.ru.md)

Overview of tiers and the host contract: [Docs/architecture/two-tier-plasticity.en.md](../Docs/architecture/two-tier-plasticity.en.md).

`Agent.sleep(cycles=...)` is the **only** entry that opens `learning_allowed()` for stable-tier writers. Implementation: `src/agent.py` (`sleep`), `src/sleep.py` (`SleepManager.deep_sleep`, `_consolidate_two_tier_once`).

## One sleep, one pass per episode

At the start of `deep_sleep`, **before** the usual `sleep_cycle` loop:

1. Decay labile tags to the host clock at sleep onset.
2. Teach the forward model ([#125](specs/self-model-roadmap.en.md)): each episode once with the context that followed it, and once with its outcome.
3. Select pending episodes: known outcome and not yet closed (`consolidated` false, or `outcome_revision` changed after consolidation).
4. Order them by **spec replay priority** (see below) — this orders **only** the two-tier batch, not the capped EDPC score inside replay selection.
5. For each episode in that order, in one batch:
   - **Capture** κ of the remaining (decayed) labile Go/NoGo tag into stable weights (`κ = capture_kappa`, default **0.5**).
   - **Compensated channel step:** `η_eff = eta_channel_sleep − κ·η_labile_channel` (defaults **0.08 − 0.5×0.02 = 0.07**). Apply D1/D2-like updates on stable Go/NoGo with `g_DA = 1` (no encoding neuromodulator scale). An undecayed `+1` with empty tag still adds **+0.07** on Go; with a full waking tag, capture adds **+0.01** and the step **+0.07** → **+0.08** total (e.g. Go **0.5 → 0.58**).
   - **Habit EMA** on the channel: `habit_delta = 0.20 × affect_gain × (target − strength)` with `target ∈ {0,1}` from reward sign and `affect_gain = clamp(affect_gain_at_encoding, 0.25, 1.5)`; `intent_memory.apply_outcome` for context habits with the same gain.
   - With `PlasticityConfig.learn_by_agency` the channel step and the rate of both habits are multiplied by `agency`: how much of the outcome the act answers for by the forward model (#125, off by default).
   - Pop labile Q/channel contribution for the episode (Q is **not** captured into stable table).
6. Flush queued external learning hooks and replay **slow affective** statistics from waking buffers.
7. Transfer labile visit counters into stable visit counts and reset labile visits.

Then `cycles` iterations of `sleep_cycle()` run (replay TD on **stable Q only**, cortex clustering, SHY BG decay/normalize, temporal chains, forget unstable, `degrade_unused`, neuromodulator sleep dynamics, SAC, etc.). Replay budgets and variance gates from PR #35 still apply.

Each `sleep_cycle` advances canonical affect by one slice of simulated sleep time (`SleepManager._affective_cycle_dt()`): default **1800 s** per cycle, or an even share of `sleep_duration_seconds` across `deep_sleep` cycles. Calls use `AffectiveSpace.step(..., asleep=True)` so axis clearance and return of `baseline` toward `baseline_setpoint` run **4×** faster than wake (`SLEEP_RECOVERY_SCALE`). Details: [specs/issue-54-affect-simulated-time.en.md](specs/issue-54-affect-simulated-time.en.md).

After all cycles, episodes in the batch are marked `consolidated = True` with `consolidated_reward` and `consolidated_revision`. A **second** sleep with no new episodes must not change stable fingerprint fields (`value_layer`, `slow_affect`, `visit_counts`, `strategies`) except SHY/down-scale side effects when cycles &gt; 0.

Every `deep_sleep`, `cycles=0` included, ends with `SleepManager._close_night()`: weak temporal chains are forgotten (#86), the cortex closes its night (`CortexMemory.close_night()`, next section), and the forward model forgets what it does not use (#125).

## Cortical forgetting (#112)

The cortex counts time in nights (`CortexMemory.night`), one per `deep_sleep` call. A host that only calls `sleep_cycle()` never closes a night and gets no forgetting. In the colony one sleep bout holds several `deep_sleep` calls, so several cortical nights.

- **Use.** A pattern is reactivated in a night when sleep stores or reinforces it, or when a non-empty waking context matched it (`CortexMemory.activate`). The waking match is only noted in a transient set; the stamp `last_reactivated_night` is written at the end of the night.
- **Strength.** A new pattern starts at `0.5`, a store adds `0.1` once per night, and the cap is `1.0`. The sleep dopamine boost (`× (1 + 0.05 · dopamine)` per cycle) reaches only the patterns reactivated that night.
- **Evidence.** When the two masses of a pattern total more than `20`, both shrink by one factor, so the valence is kept.
- **Disuse.** A pattern not reactivated for more than 3 nights loses 15 % of its strength a night, or 7.5 % when its outcomes agree. Below `0.1` it is pruned: 14 or 25 nights after its last use.
- **Capacity.** Above `cortex.capacity` the least retained patterns are evicted. This is a safety net for finite resources.

Parameters, inert values and the biological basis: [specs/issue-112-cortical-forgetting.en.md](specs/issue-112-cortical-forgetting.en.md).

`sleep(cycles=0)` runs the two-tier pass and marking **without** `sleep_cycle` (no SHY, no cortex multiply from cycles).

## Semantic action–outcome memory (#148)

Episodic EDPC stays in `ValueLayer.expectation_memory` (fine `value_state_key`). Sleep adds `ValueLayer.semantic_expectation_memory`, keyed only by normalized `action_id`, so the same action consolidated across differing micro-contexts shares one habit profile. Waking reads both tables; **stable writes** to either table happen only in sleep (see [two-tier-plasticity.en.md](architecture/two-tier-plasticity.en.md)).

Per `sleep()` night on `SleepManager`:

- `semantic_updates_per_sleep_cap` (default **2**) limits ordinary semantic updates per `action_id` across all cycles.
- Negative prediction shocks can still apply after the cap (once per distinct dangerous outcome per night); penalty uses `ValueLayer.semantic_shock_stability_penalty` (default **0.40**).
- Semantic stability growth may multiply by `salience_factor` in **[0.5, 2.0]** (`salience_stability_min_mult` / `max_mult` on `ValueLayer`); episodic expectation memory does not use salience.

When a night opens (first `sleep_cycle` of a bout, or an explicit `sleep_cycle` before `deep_sleep`), `SleepManager` snapshots per-key Q variance at sleep onset. Later cycles of the **same** night use that snapshot for variance gating so rescoring in an early cycle does not shrink later stable Q updates. Save/load restores the snapshot and, when present, `sleep_rng` so replay draws and continued Q updates match an uninterrupted night. Spec: [issue-148-deliberative.en.md](specs/issue-148-deliberative.en.md).

SAC during replay reads confidence/stability from the semantic profile when `use_semantic_sleep_expectation` is on and a profile exists (`sac_theta_conf = 0.6`, `sac_theta_stab = 0.5`).

## Replay priority (ordering only)

`SleepManager.spec_replay_priority(exp)` with weights from `PlasticityConfig.replay_priority_weights` (default **1.0 |δ| + 0.5|r| + 0.25·novelty + 0.25·emotional_salience**), δ recomputed on **current stable** values. Ties break by `episode_id`. This does **not** add those terms inside `_compute_replay_priority` for EDPC-filtered replay.

## Q vs Go/NoGo vs habits

| Mechanism | What moves |
|-----------|------------|
| Labile waking tags | Fast bias; decay if not consolidated |
| Sleep replay (`_apply_replay_td_bg`) | **Stable Q** only (under guard opened by `deep_sleep`, not by replay itself) |
| Capture + `η_eff` step | **Stable Go/NoGo** |
| Habit EMA + `apply_outcome` | **Stable** habit traces and channel habit strength |

## Revisions and loss

- Rating changed **before** first consolidation: only the final labile contribution matters; one stable write on sleep.
- Rating changed **after** consolidation: treated as a **new** observation; previous stable write is **not** rolled back; next sleep applies the new reward again.
- Episode evicted from hippocampus before sleep: `lost_unconsolidated` increments; labile contribution dropped; no stable effect.

## Related parameters (`PlasticityConfig`)

| Field | Default | Role |
|-------|---------|------|
| `expected_wake_interval_s` | host should set; else 3600 s + warning | Sets τ_L via `tau_labile_ratio` |
| `capture_kappa` | 0.5 | Fraction of labile channel tag moved to stable |
| `eta_channel_sleep` | 0.08 | Stable Go step before κ compensation |
| `learn_by_agency` | False | Go/NoGo and habits learn an outcome at the share the act answers for (#125) |
| `eta_labile_channel` | 0.02 | Waking tag size; enters `η_eff` |
| `replay_priority_weights` | (1.0, 0.5, 0.25, 0.25) | Batch ordering |

Full table: issue #13 spec §6.
