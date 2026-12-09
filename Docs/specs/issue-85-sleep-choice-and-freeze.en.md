# Issue #85 — periodic sleep context-contingent choice margin and waking `NO_ACTION` freeze

Russian: [issue-85-sleep-choice-and-freeze.ru.md](issue-85-sleep-choice-and-freeze.ru.md)

Branch `fix/issue-85-sleep-choice-and-freeze`, base `origin/main` `a28feb6`. Closes [issue #85](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/85). Non-overlapping sibling: [issue #23](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/23). QA report: [issue-85-sleep-choice-and-freeze.en.md](../qa/issue-85-sleep-choice-and-freeze.en.md).

Code (core): `src/basal_ganglia.py`, `src/sleep.py`, `src/agent.py`, `src/selector.py`, `src/agent_factory.py`, `src/epigenome.py`. Tests: `tests/test_issue85_sleep_choice_and_freeze.py`. No `Demo/` files modified.

Revision after review: the first revision of this pull request (`091c723`) kept punished episodes out of cortex. Following the [author's decision](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/106#issuecomment-7557786162) the cortical part now stores them with a negative sign instead (section 3.2). Sections 3.1 and 3.3 are unchanged.

---

## 1. Problem

On a 7-action contextual contingency task (`evade_1`, `evade_2`, `forage`, `idle_1..4`; 40% danger `threat:near` where evasive actions yield `+0.5` and others `-0.5`, 60% calm `threat:none` where `forage` yields `+0.25` and others `0.0`), `origin/main` (`a28feb6`) exhibited two interacting regressions:

1. **Periodic sleep cut the learned danger evasion rate by `0.20` to `0.32` across strong learners:**
   - **Bench A (30 random genomes, 8 blocks × 200 = 1600 decisions, counter clock):** without sleep, 23 of 30 genomes reached `>= 0.90` in blocks 6–8 (mean `0.862` overall, `0.985` on the 23 strong learners). With `sleep(cycles=3, sleep_duration_seconds=300)` every 200 decisions, 26 of 30 scored lower than without sleep (two-sided sign test `p = 0.00006`, overall mean `0.738`, strong-learner median paired difference `-0.249`, overall median `-0.232`). Raising `hippocampus_capacity=512` and `replay_budget_per_sleep=256` gave `0.728` (median `-0.245`).
   - **Bench B (12 seeds, 10 blocks × 150 = 1500 decisions, wall clock, `sleep_duration_seconds=0`):** without sleep, 9 of 12 reached `>= 0.94` (mean `0.894`); with sleep every 200 decisions, **0 of 12** reached `>= 0.94` (mean `0.721`, range `0.661..0.761`, strong-learner median paired difference `-0.262`).
2. **Without sleep, 4 of 30 genomes (`seeds 6, 10, 20, 26`) collapsed into a `NO_ACTION` gate freeze:**
   - On `70%` to `100%` of danger decisions in blocks 6–8 (persisting at `68.8%`, `90.6%`, `100.0%`, `93.0%` on a 3× extended horizon of 4800 decisions), `BasalGangliaGate.process` vetoed all 7 actions simultaneously (`max(Net) < 0` → `NO_ACTION`), locking the host fallback (`last_executed = "forage"`) into repeated `-0.5` punishment.

---

## 2. Root-Cause Diagnosis

### 2.1 Why periodic sleep lowered context-contingent choice

Step-by-step sleep ablations across all 30 Bench A genomes ruled out BG prior-pull and weight normalization (`_apply_bg_decay` + `_normalize_bg_weights`: `0.737` vs `0.738`), Q replay (`_apply_replay_td_bg`: `0.737`), SAC/EDPC (`0.729`), temporal chain / `IntentMemory.degrade_unused` (`0.740`), and hippocampal `_forget_unstable` (`0.730`). In `sleep_200`, `100%` of post-sleep danger errors were `forage` (`evade = 0.738`, `forage_in_danger = 0.262`), driven by two sign- or context-blind mechanisms:

1. **Context-free `ActionChannel.habit_strength` overriding negative context pressure (~60% of the loss):**
   - During sleep, `SleepManager._apply_episode_channel_and_habit` (`src/sleep.py`) accumulates `ActionChannel("forage").habit_strength` toward `1.0` (`0.92..0.98`) from calm `+0.25` foraging episodes (60% of all steps), while context-conditioned habits live in `IntentMemory`.
   - Upon waking, `BasalGangliaGate.process` (`src/basal_ganglia.py`) added an unconditional `habit_term = habit_gain_beta * cer_habit_scale * habit` (`≈ +0.55`) to `forage` even inside `threat:near` where top-down pressure was negative and `IntentMemory` had zero support for `forage`. That un-vetoed `forage` (`gated_score ≈ 0.29..0.49` vs `≈ 0.68` for `evade_1`/`evade_2`), letting `ThalamicGate._softmax` sample `forage` on ~25% of danger steps.
2. **Excitatory cortical pattern and chain consolidation of punished episodes (~40% of the loss):**
   - `SleepManager._filter_candidates_for_consolidation` filters on unsigned `abs(td_mean) >= 0.12` and `salience >= 0.10`, passing punished `-0.5` danger episodes (`("threat:near", ..., "action:forage")`).
   - `_sleep_cycle_impl` clustered all `filtered_candidates` into unsigned `CorticalPattern` objects in `CortexMemory`, which `ActionSelector.compute_pressures` (`src/selector.py:185-192`) scores as unconditional `+0.3 * pattern.strength`. Similarly, `_form_chains_from_recent` fell back to `+0.1 * exp.intensity` whenever `exp.consequence` was `None`, turning punished `reward = -0.5` transitions into positive `ChainMemory` bias.

### 2.2 Why 4 of 30 sleep-deprived genomes froze in `NO_ACTION`

Telemetry and single-signal ablations ruled out `WakefulnessState` (first `NO_ACTION` fired at steps `55..72`, `82..108` s, when `wakefulness = 0.001`; pinning `wakefulness = 0.0` left freezes unchanged at `69.7%..100.0%`):

1. **Genomic stress retention (`z = +3.02`):** All 4 freezing genomes (`seeds 6, 10, 20, 26`) drew high `af_decay_stress` (`[0.815, 0.864, 0.878, 0.865]`, mean `0.855` vs `0.674` across the other 26 genomes) and high `nm_acc_k_cort` (`0.952` vs `0.739`), keeping `stress ≈ 0.81..0.89` and `caution = 1.000` after early exploratory `-0.5` outcomes.
2. **Discontinuous `5×` cortical pressure crush at `|Q| > 1e-8` (`Agent._blend_learned_action_values`):** As soon as the first tiny waking `Q_labile` update (`≈ 0.0015 > 1e-8`, with `Q_stable = 0.0`) appeared, `_blend_learned_action_values` jumped discontinuously from `1.0 * pressure` to `0.8 * Q + 0.2 * pressure`, cutting `evade` top-down pressure `5×` (`max(Go)` dropped from `0.310` to `0.061..0.077`).
3. **Simultaneous `NoGo > Go` across all channels:** Once every action in a danger sub-context reached `n_visits >= 1` (~step `55..72`), stress- and caution-amplified `NoGo` (`0.098..0.112`) exceeded `max(Go)` (`0.077`) on all 7 channels (`NO_ACTION`), locking the host fallback into repeating calm `forage` in danger.

---

## 3. Solution

### 3.1 Context- and inhibition-gated habit readiness (`src/basal_ganglia.py`, `src/agent.py`)

- **`BasalGangliaGate.process` (`src/basal_ganglia.py:399-401`):** When top-down `pressure < 0.0`, `habit_term` is gated to `0.0` (`habit_term = 0.0 if pressure < 0.0 else (self.habit_gain_beta * cer_habit_scale * habit)`). Motor habits still dominate under weak non-negative pressure (`pressure >= 0.0`), preserving basal ganglia habit takeover tests, while actively inhibited actions cannot be flipped positive by a context-free habit.
- **`Agent._effective_habit_strengths` (`src/agent.py:918-920, 2806, 2881-2907, 3049`):** `ActionChannel.habit_strength` continues to consolidate in sleep unchanged (preserving all two-tier plasticity invariants under `NOWA_STRICT_LEARNING=1`). When `IntentMemory` holds consolidated context traces (`strength >= min_strength_for_trace`) and recognizes the current context (`max_intent > 0`), effective BG habit readiness on `Agent.step` is scaled by relative positive `intent_pressure` support (`min(1.0, max(0.0, intent_p[aid]) / max_intent)`), while unfamiliar contexts (`max_intent == 0`) and direct channel-only calls (`choose_action_via_basal_ganglia`) pass raw channel `habit_strength` unchanged (relying on `pressure < 0.0` inhibition gating in `BasalGangliaGate.process`).

### 3.2 Signed cortical patterns and signed temporal chains (`src/sleep.py`, `src/selector.py`, `src/agent_factory.py`, `src/epigenome.py`)

The defect was the missing sign, not the storage of punished episodes: a bad outcome is experience too, and the agent has to remember it to avoid it.

- **Two evidence masses on `CorticalPattern` (`src/sleep.py`):** `strength` keeps its meaning, how firmly the pattern is stored, and stays non-negative. The sign is stored separately as `positive_mass` and `negative_mass`; `valence = (positive_mass - negative_mass) / (positive_mass + negative_mass)`, in `[-1, 1]`. `CorticalPattern.add_evidence` only adds to the masses, so a later good outcome shifts the balance without erasing the negative evidence already stored, and a later bad outcome does not erase the positive evidence.
- **Punished episodes are clustered again (`SleepManager._sleep_cycle_impl`, `_consolidate_cluster`):** every `filtered_candidates` episode, `reward < 0` included, goes into `_cluster_experiences`, as before this pull request. `_consolidate_cluster` counts the punished episodes of a cluster (`_episode_has_negative_outcome`) as negative evidence and the rest as positive evidence through `CortexMemory.store_pattern(..., positive_evidence=, negative_evidence=)`. A neutral outcome (reward near zero) counts as positive evidence, the endorsement every pattern carried before. Offline replay into Q and Go/NoGo is unchanged: punished episodes still train `Q_stable` and `nogo_weight`.
- **No weakening or deletion because of punishment:** the `strength = max(0.0, strength - 0.25)` step and the pruning at `<= 1e-6` of the first revision are removed. A negative pattern stays in cortex.
- **The same hippocampal stability for punished episodes:** every episode of a consolidated cluster, punished or not, gets `stability += 0.2` in `_consolidate_cluster`, so `_forget_unstable` does not drop a bad trace earlier than a comparable good one.
- **Signed cortical pressure (`ActionSelector.compute_pressures`, `src/selector.py`):** a pattern adds `+0.3 * clamp(strength, 0, 1) * valence` to each action it names. A negative pattern inhibits its action, in the same direction as signed hippocampal recall in `_signed_recall_means`. The rule of section 3.1 stays: a context-free channel habit does not override negative top-down pressure.
- **Old saves:** a pattern restored without the masses reads `positive_mass = 1`, `negative_mass = 0` from class defaults, so `valence = +1`: every previously stored pattern acted as an endorsement, and loading an old state does not change its behaviour. The same default applies to genome and epigenome records without masses.
- **Genome transfer and inheritance (`AgentFactory._extract_cortex_patterns`, `_apply_cortex_patterns`, `InheritedPattern`, `EpigenomeSnapshot.extract`, `inject`, `blend`, `to_dict`, `from_dict`, `validate`):** the masses travel with the signature, strength and reinforcement count, so an inherited negative pattern stays an inhibition of the bad action. Strength clamping to `[0, 1]` and the choice of one pattern per context by strength are unchanged.
- **`SleepManager._form_chains_from_recent`:** uses the known signed episode reward (`_offline_reward(exp)` or finite non-zero `exp.reward` clamped to `[-1.0, 1.0]`) before falling back to `+0.1 * exp.intensity` for unlabelled sequences. Unchanged from the first revision.

### 3.3 Smooth `Q`-weight ramp in `Agent._blend_learned_action_values` (`src/agent.py`)

- **`Agent._blend_learned_action_values` (`src/agent.py:4094-4114`):** Replaces the step jump from `w_q = 0.0` to `w_q = 0.8` at `max_abs_q > 1e-8` with a continuous ramp anchored to the labile Q amplitude scale (`q_scale = abs(plasticity.labile_amp_clamp_q)`, default `0.20`):

$$w_q = 0.8 \cdot \min\left(1.0,\ \frac{\max_a |Q(s, a)|}{q_{\text{scale}}}\right), \qquad w_p = 1.0 - w_q$$

- When `|Q|` is tiny (`~0.0015` early in waking exploration), hippocampal/cortical pressure retains `~99%` of its weight instead of being crushed `5×` below stress-driven `NoGo`; once `|Q|` matures (`>= 0.20`), the blend reaches the exact previous `0.8 * Q + 0.2 * pressure` regime.

---

## 4. Non-Overlap with Issue #23

| Area | Issue #23 scope | Issue #85 edits | Overlap |
| --- | --- | --- | --- |
| Factory genome wiring | `src/agent_factory.py` (`_apply_genome_to_agent`) | `_extract_cortex_patterns`, `_apply_cortex_patterns` only (the cortical sign) | None |
| Epigenome | Listed among the inert subsystems | `src/epigenome.py`: `InheritedPattern` and its record carry the cortical sign | None at line level |
| Waking channel outcome counter | `src/agent.py:3055` / `_record_known_outcome` (`:3039`) | `src/agent.py:918, 2806, 2881-2907, 3049, 4097-4114` | None |
| Sleep consolidation | Not modified | `src/sleep.py:546-577, 1599-1616, 3477-3492` | None |
| Basal ganglia habit gating | Not modified | `src/basal_ganglia.py:399-402` | None |

---

## 5. Observable Effect (`a28feb6` → first revision `091c723` → final)

Re-measured with the rebuilt harness on all three trees (QA report, section 1).

| Benchmark / Condition | Mean | Paired median diff vs no sleep | Worse than no sleep | `NO_ACTION` freezes |
| --- | ---: | ---: | ---: | ---: |
| Bench A (30 genomes, 1× = 1600) — `No sleep` | 0.863 → 0.971 → 0.971 | — | — | 4/30 → 1/30 → 1/30 |
| Bench A (30 genomes, 1× = 1600) — `Sleep every 200` | 0.738 → 0.963 → 0.989 | -0.234 → -0.010 → +0.000 | 26/30 → 20/30 → 10/30 | 0/30 → 0/30 → 0/30 |
| Bench A (30 genomes, 1× = 1600) — `Sleep 512 / 256` | 0.728 → 0.958 → 0.987 | -0.245 → -0.010 → +0.000 | 26/30 → 21/30 → 9/30 | 0/30 → 0/30 → 0/30 |
| Bench A (30 genomes, 3× = 4800) — `No sleep` | 0.877 → 0.966 → 0.966 | — | — | 4/30 → 1/30 → 1/30 |
| Bench A (30 genomes, 3× = 4800) — `Sleep every 200` (24 sleeps) | 0.742 → 0.973 → 0.997 | -0.245 → -0.002 → +0.000 | 26/30 → 15/30 → 1/30 | 0/30 → 0/30 → 0/30 |
| Bench B (12 seeds, 1500, real clock) — `No sleep` | 0.853 → 0.963 → 0.969 (`>= 0.94`: 7/12 → 10/12 → 10/12) | — | — | 2/12 → 0/12 → 0/12 |
| Bench B (12 seeds, 1500, real clock) — `Sleep every 200` | 0.746 → 0.963 → 0.989 (`>= 0.94`: 0/12 → 9/12 → 12/12) | -0.215 → -0.014 → +0.000 | 10/12 → 9/12 → 4/12 | 0/12 → 0/12 → 0/12 |

---

## 6. Tests

| File | Coverage |
| --- | --- |
| `tests/test_issue85_sleep_choice_and_freeze.py` | Periodic sleep preserves context-contingent evasion (`>= 0.90`) while still consolidating `ActionChannel.habit_strength`; after sleep a punished episode is in cortex with negative valence, stays there after two later sleeps with its negative evidence intact, and its hippocampal episodes get the same stability as comparable rewarded ones and are not forgotten earlier; signed cortical pressure inhibits the action of a negative pattern, and later good evidence shifts the balance without erasing the negative mass; a pattern, epigenome record or genome row without masses reads as valence `+1`; a negative pattern keeps its sign through `extract_epigenome`, `to_dict` / `from_dict`, `blend` and `spawn`; negative top-down pressure suppresses context-free BG `habit_term` while weak positive pressure keeps habit dominance; high-`af_decay_stress` genome (`seed 26`) learns without `NO_ACTION` freeze and zero stable-tier waking writes |
