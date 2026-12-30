# Issue #148 — deliberative mode, sleep semantic expectation, and salience

Russian: [issue-148-deliberative.ru.md](issue-148-deliberative.ru.md). Issue: [#148](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/148). PR: [#163](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/163).

The core in `src/` stays host-agnostic. Waking never writes `expectation_memory`, `semantic_expectation_memory`, stable Q/V, habits, Go/NoGo, or `action_metadata`. Arbitration thresholds stay `base_threshold = 0.55`, `hysteresis_margin = 0.05`, `reliability_threshold = 0.35`. SAC gates stay `sac_theta_conf = 0.6` and `sac_theta_stab = 0.5`. Unknown stability is not reliability `1`.

## Complementary learning systems

Hippocampal pattern separation stores a fine `value_state_key` in episodic `ValueLayer.expectation_memory`. Daytime EDPC, novelty, surprise, and replay priority keep reading that table. Sleep writes a second table, `semantic_expectation_memory`, keyed only by normalized `action_id`. Neocortex and dorsolateral striatum extract the action–outcome regularity across episodes whose micro-context differs (McClelland, McNaughton and O'Reilly, 1995; Kumaran, Hassabis and McClelland, 2016).

`novelty` and `consequence` stay out of the sleep habit key. Novelty is a plasticity modulator, and it changes while the agent learns. Consequence is the outcome being predicted; putting it in the key would hide outcome variance.

The semantic key is only `action_id`. An action that yields `+0.8` in one context and `-0.5` in another raises variance, decays confirmations, and stays `DELIBERATIVE`. Situational tags are not part of this change.

## Sleep update of the semantic profile

`SleepManager.use_semantic_sleep_expectation` defaults to `True`. Each `sleep()` resets a per-`action_id` counter. At most `semantic_updates_per_sleep_cap = 2` ordinary semantic updates run for one action across the whole night, including `cycles=3`. The episodic replay write still runs for every replayed episode.

A negative prediction shock is not dropped by that cap. After the cap is exhausted, a new dangerous outcome still applies the shock penalty once. The same episode replayed again in the same night does not apply the penalty a second time. The penalty does not raise stability.

Shock penalty, once per outcome:

- `confirmation_count *= 0.5`
- confidence is recomputed from the halved count and the current variance
- stability falls by `semantic_shock_stability_penalty = 0.40` and is also capped at half of the previous stability
- `action_metadata[action_id]["stability_score"]` is written immediately
- later positive updates in the same night cannot raise that stability

Threat learning is asymmetric. A rare severe loss can reverse approach after one pairing, while an appetitive habit needs repeated confirmation (LeDoux; McGaugh, 2004). `0.40`, together with the half-stability cap, puts a fully consolidated habit on the SAC gate `0.5`, and the strict `> 0.5` check then fails. One ordinary growth step is `0.03`, so the penalty is larger than several nights of habit growth and still leaves the expectation mean in place.

When a semantic profile exists, SAC and the consolidated-stability refresh read confidence and stability from that profile. Episode fields remain the fallback only when the agent has no `value_layer`. An agent with `value_layer` does not pass the SAC gates on episode stamps that bypass semantic memory.

## Salience

Salience modulates only the semantic growth term:

`stability_new = clamp(stability_prev + (0.03 * salience_factor * confidence_new) - (0.08 * surprise), 0, 1)`

Defaults: `use_salience_stability_modulation = True`, `salience_stability_min_mult = 0.5`, `salience_stability_max_mult = 2.0`.

- `reward > 0`: `salience_signal = clamp(max(reward, intensity_or_0), 0, 1)`, then `salience_factor = min_mult + (max_mult - min_mult) * salience_signal`
- `reward <= 0`: `salience_factor = min_mult`
- flag off: multiplier `1.0`

Stronger positive reinforcement and motivational intensity speed synaptic tagging and capture (Schultz, 1998; McGaugh, 2004; Frey and Morris, 1997). The multiplier stays bounded, and one update cannot lock a habit. A strong negative outcome keeps the avoidance / NoGo path and does not accelerate positive habit growth. Episodic `expectation_memory` does not use `salience_factor`.

## Bug fixes kept with this change

1. Imagination genes on `imagination_engine` are the source of truth once the engine exists. The first `DELIBERATIVE` step does not copy constructor defaults `0.35 / 0.9 / 0.4` over expressed `goal_bias`, `confidence_decay`, and `state_novelty_weight`. Assigning `agent.imagination_goal_bias`, `agent.imagination_confidence_decay`, or `agent.imagination_state_novelty_weight` writes through to the engine and does not keep a second copy on the living `Agent`. Factory application and checkpoint restore also copy those genes onto `agent.imagination_*`. Checkpoint save stores the imagination RNG state so a loaded deliberative life continues the same rollouts.
2. When a reliability reading is lost, hysteresis uses the decision mode from before `arbitrate(...)`. If there is no previous `policy_reliability`, the lost reading is scored as `0.0` and the choice stays `DELIBERATIVE`. A previous value such as `0.80` or `0.10` is kept.
3. Sleep rescoring no longer skips an episode just because its stamped confidence and stability already clear the SAC gates. Pre-stamped fields stay only when the episodic key had no stable entry. Decreases and `prediction_shock_flag=True` are written once the key exists. The Q variance gate of a night uses the expectation variance present at sleep onset, so the variance that rescoring writes in an earlier cycle does not shrink later Q updates of the same night. Direct `sleep_cycle` calls that open the night take that snapshot, and a later `deep_sleep` (including after `save_agent` / `load_agent`) keeps it, so the night continues with the same Q updates as an uninterrupted `deep_sleep`. The snapshot stays until the episodes of that night close, including a night that could not read them and left them waiting. Checkpoint save stores `SleepManager._rng` as `sleep_rng`, so `save_agent` / `load_agent` of an open night continues the same replay draws. An older checkpoint without `sleep_rng` keeps the live generator.
4. The first stable write of a key reads `_get_expectation_profile`, not the daytime `_waking_expectation_profiles` cache.
5. In `DELIBERATIVE`, `Agent` keeps `thalamic_gate.base_temperature` at the gate's own value (constructor default `0.35`, or a host-set or restored value). Arbitration still computes `policy_temperature` and stores it in `_last_decision_arbitration_output`. Prefrontal planning adds to the basal-ganglia choice and does not flatten learned striatal preferences by writing the arbitration temperature onto the gate.

Load also restores decision-arbitration EMA and mode, and emotional-regulation `last_inputs`, so a saved deliberative life continues from the same uncertainty state.

## Invariants

- Stable writes stay inside `assert_learning_allowed`.
- `src/decision_arbitrator.py` is unchanged.
- Demo logic is unchanged. Virtual company golden fixtures are recaptured after the core behavior settles.
