import json
import os
import warnings
from datetime import datetime

from affect import AffectiveState
from error_guard import report_error
from forward_model import ForwardModel
from genome import GENE_REGISTRY
from state_codec import (
    AGENT_STATE_FORMAT,
    AGENT_STATE_SCHEMA_VERSION,
    StateFormatError,
    dump_state,
    load_state,
)


# Containers load_agent assigns onto the live objects. cortex.patterns is a list
# of cortical traces, the same shape as hippocampus.experiences.
_WHOLESALE_CONTAINERS = (
    ("hippocampus_experiences", list, True),
    ("cortex_patterns", list, True),
    ("selector_actions", list, False),
    ("hippocampus_decision", dict, False),
)


def _validate_agent_containers(agent_state):
    """Reject a document that would replace a live container with the wrong type."""
    if not isinstance(agent_state, dict):
        raise StateFormatError("agent state must be an object")
    for key, expected, required in _WHOLESALE_CONTAINERS:
        if key not in agent_state:
            if required:
                raise StateFormatError(f"agent state is missing {key}")
            continue
        value = agent_state[key]
        if not isinstance(value, expected):
            kind = "a list" if expected is list else "an object"
            raise StateFormatError(f"agent state field {key} must be {kind}")
    try:
        ForwardModel.from_dict(agent_state.get("forward_model"))
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError) as error:
        raise StateFormatError("agent state field forward_model is malformed") from error


def read_agent_state(path):
    """Return the saved agent mapping. Rejects pickle and unknown schemas."""
    return load_state(
        path,
        expected_format=AGENT_STATE_FORMAT,
        supported_versions=(AGENT_STATE_SCHEMA_VERSION,),
    )


def write_agent_state(path, state) -> None:
    """Write an agent mapping in the current safe schema."""
    dump_state(
        path,
        state,
        format_id=AGENT_STATE_FORMAT,
        schema_version=AGENT_STATE_SCHEMA_VERSION,
    )


def _is_unknown_number(value) -> bool:
    """NaN, or a list with a NaN in it: a pair of a name and its number, the weights, a window of samples."""
    if isinstance(value, (list, tuple)):
        return any(isinstance(item, float) and item != item for item in value)
    return isinstance(value, float) and value != value


def _drop_unknown_numbers(state) -> None:
    """Take every field that is NaN out of a loaded state, as if an older save did not have it yet.

    The right value is unknown, and the clamps of the core make the largest one of a NaN. A list of numbers goes as
    a whole: a weight means nothing without its place, and a window of samples fills again. Only dictionaries and
    lists are changed: an episode or a pattern keeps its NaN, and the sleep reads that as unknown.
    """
    if isinstance(state, dict):
        for key in [key for key, value in state.items() if _is_unknown_number(value)]:
            del state[key]
        for value in state.values():
            _drop_unknown_numbers(value)
    elif isinstance(state, (list, tuple)):
        if isinstance(state, list):
            state[:] = [value for value in state if not _is_unknown_number(value)]
        for value in state:
            _drop_unknown_numbers(value)


def _bind_restored_two_tier(agent, sleep_manager) -> None:
    """Point sleep managers at the labile layer and plasticity now on ``agent``.

    ``load_agent`` replaces those objects. Consolidation reads the manager's
    own references first, so a stale empty layer would drop the restored
    tags. ``_host_agent`` is set only when it is missing or already this
    agent: ``Agent.__init__`` binds the manager to the cognitive host, and a
    cage that shares the manager must keep a different host it already has.
    Reference assignment only; learned weights are not written here.
    """
    if agent is None:
        return
    managers = []
    for manager in (sleep_manager, getattr(agent, "sleep_manager", None)):
        if manager is None or any(manager is seen for seen in managers):
            continue
        managers.append(manager)
    labile = getattr(agent, "labile", None)
    plasticity = getattr(agent, "plasticity", None)
    for manager in managers:
        try:
            if labile is not None:
                setattr(manager, "labile", labile)
            if plasticity is not None:
                setattr(manager, "plasticity", plasticity)
            if getattr(manager, "_host_agent", None) in (None, agent):
                setattr(manager, "_host_agent", agent)
        except Exception:
            report_error("Load sleep binding", "the restored waking tags in the next sleep")

def _nm_payload_has_interaction_matrix(nm_data) -> bool:
    """True when the save carries an instance interaction matrix."""
    if not isinstance(nm_data, dict):
        return False
    field = nm_data.get("interaction_field")
    if not isinstance(field, dict):
        return False
    return isinstance(field.get("interaction_matrix"), dict)


def _copy_instance_interaction_matrix(matrix):
    """Deep copy of a live instance matrix. Never aliases the class object."""
    if isinstance(matrix, dict):
        copied = {}
        for row_key, row in matrix.items():
            if not isinstance(row, dict):
                continue
            copied_row = {}
            for col_key, value in row.items():
                try:
                    copied_row[str(col_key)] = float(value)
                except (TypeError, ValueError):
                    continue
            copied[str(row_key)] = copied_row
        return copied
    return tuple(tuple(float(cell) for cell in row) for row in matrix)


def _live_instance_interaction_matrix(neuromodulators, nm_data):
    """Instance matrix to keep when a legacy save has no ``interaction_matrix``.

    A new save carries the matrix and wins. An old save must not replace a
    matrix already installed on the live field (for example ``spawn_default``)
    with the class default.
    """
    if _nm_payload_has_interaction_matrix(nm_data):
        return None
    field = getattr(neuromodulators, "interaction_field", None)
    if field is None or "INTERACTION_MATRIX" not in getattr(field, "__dict__", {}):
        return None
    try:
        return _copy_instance_interaction_matrix(field.__dict__["INTERACTION_MATRIX"])
    except (TypeError, ValueError):
        return None


def _imagination_persistence_state(agent):
    """Genome-facing imagination parameters. Empty when the agent has none."""
    if agent is None:
        return {}
    state = {}
    engine = getattr(agent, "imagination_engine", None)
    if engine is not None:
        for key, attr in (
            ("goal_bias", "goal_bias"),
            ("confidence_decay", "confidence_decay"),
            ("state_novelty_weight", "state_novelty_weight"),
        ):
            if not hasattr(engine, attr):
                continue
            try:
                state[key] = float(getattr(engine, attr))
            except (TypeError, ValueError):
                continue
    if hasattr(agent, "imagination_value_blend"):
        try:
            state["value_blend"] = float(agent.imagination_value_blend)
        except (TypeError, ValueError):
            pass
    rng = getattr(engine, "rng", None) if engine is not None else None
    if rng is not None and hasattr(rng, "getstate"):
        try:
            state["rng_state"] = rng.getstate()
        except Exception:
            report_error("Save imagination RNG", "the imagination generator state in this save")
    return state


def _restore_imagination_persistence_state(agent, state):
    """Apply saved imagination parameters. Missing keys keep the live values."""
    if agent is None or not isinstance(state, dict):
        return
    engine = getattr(agent, "imagination_engine", None)
    if engine is not None:
        for key, attr in (
            ("goal_bias", "goal_bias"),
            ("confidence_decay", "confidence_decay"),
            ("state_novelty_weight", "state_novelty_weight"),
        ):
            if key not in state:
                continue
            try:
                restored = float(state[key])
                setattr(engine, attr, restored)
            except (TypeError, ValueError, AttributeError):
                continue
            agent_attr = {
                "goal_bias": "imagination_goal_bias",
                "confidence_decay": "imagination_confidence_decay",
                "state_novelty_weight": "imagination_state_novelty_weight",
            }.get(attr)
            if agent_attr and hasattr(agent, agent_attr):
                try:
                    setattr(agent, agent_attr, restored)
                except (TypeError, ValueError, AttributeError):
                    pass
    if "value_blend" in state and hasattr(agent, "imagination_value_blend"):
        try:
            agent.imagination_value_blend = float(state["value_blend"])
        except (TypeError, ValueError):
            pass
    rng = getattr(engine, "rng", None) if engine is not None else None
    if rng is not None and "rng_state" in state and hasattr(rng, "setstate"):
        try:
            rng.setstate(state["rng_state"])
        except Exception:
            report_error("Load imagination RNG", "the imagination generator state in this load")


def _agent_component(agent, explicit, attribute):
    """Component for ``save_agent`` / ``load_agent``: the explicit argument, else ``agent``'s own.

    Callers that pass only ``agent=`` get every component the agent holds.
    The emotional stability argument maps to ``Agent.stability_monitor``.
    """
    if explicit is not None or agent is None:
        return explicit
    return getattr(agent, attribute, None)


class AgentStorage:
    """Сохранение и загрузка состояния агента"""
    
    def __init__(self, save_dir="saves"):
        self.save_dir = save_dir
        if not os.path.exists(save_dir):
            os.makedirs(save_dir)
    
    def save_agent(self, hippocampus, cortex, selector, affect_state=None, temporal=None, sleep_manager=None, neuromodulators=None, affective_persistence=None, affective_background=None, affective_space=None, semantic_emotions=None, emotional_memory=None, emotional_expectations=None, emotional_regulation=None, emotional_stability=None, value_layer=None, filename=None, agent=None, conflict_arbitration=None, intent_memory=None):
        """Сохранить состояние агента в файл"""
        if filename is None:
            filename = f"agent_save_{datetime.now().strftime('%Y%m%d_%H%M%S')}.nowa"
        affect_state = _agent_component(agent, affect_state, "affect_state")
        temporal = _agent_component(agent, temporal, "temporal")
        sleep_manager = _agent_component(agent, sleep_manager, "sleep_manager")
        neuromodulators = _agent_component(agent, neuromodulators, "neuromodulators")
        affective_persistence = _agent_component(agent, affective_persistence, "affective_persistence")
        affective_background = _agent_component(agent, affective_background, "affective_background")
        affective_space = _agent_component(agent, affective_space, "affective_space")
        semantic_emotions = _agent_component(agent, semantic_emotions, "semantic_emotions")
        emotional_memory = _agent_component(agent, emotional_memory, "emotional_memory")
        emotional_expectations = _agent_component(agent, emotional_expectations, "emotional_expectations")
        emotional_regulation = _agent_component(agent, emotional_regulation, "emotional_regulation")
        emotional_stability = _agent_component(agent, emotional_stability, "stability_monitor")
        value_layer = _agent_component(agent, value_layer, "value_layer")
        conflict_arbitration = _agent_component(agent, conflict_arbitration, "conflict_arbitration")
        intent_memory = _agent_component(agent, intent_memory, "intent_memory")

        filepath = os.path.join(self.save_dir, filename)
        
        # Сохранить состояние в JSON с версией схемы.
        agent_state = {
            "hippocampus_experiences": hippocampus.experiences,
            "hippocampus_episode_seq": int(getattr(hippocampus, "_episode_seq", 0)),
            "cortex_patterns": cortex.patterns,
            "cortex_night": int(getattr(cortex, "night", 0) or 0),
            # Waking reactivations not yet stamped by a night (transient, like the labile layer).
            "cortex_awake_reactivated": sorted(
                (list(sig) for sig in (getattr(cortex, "_awake_reactivated", None) or ())), key=repr),
            "selector_actions": selector.actions,
            "selector_confidence_threshold": selector.confidence_threshold,
            "selector_action_metadata": dict(getattr(selector, "action_metadata", {}) or {}),
            "timestamp": datetime.now().isoformat()
        }
        # Optional phenotype. Older files omit the key and the live threshold stays.
        if hasattr(hippocampus, "activation_similarity_threshold"):
            try:
                agent_state["hippocampus_activation_similarity_threshold"] = float(
                    hippocampus.activation_similarity_threshold
                )
            except (TypeError, ValueError):
                pass
        export_decision = getattr(hippocampus, "export_persistent_state", None)
        if callable(export_decision):
            agent_state["hippocampus_decision"] = export_decision()
        
        # Сохранить аффективное состояние если оно есть (полная сериализация)
        if affect_state is not None:
            try:
                agent_state["affect_state"] = affect_state.to_dict()
            except Exception:
                report_error("Save affect", "the affect in this save, except its four main fields")
                # Fallback to minimal fields
                agent_state["affect_state"] = {
                    "valence": affect_state.valence,
                    "arousal": affect_state.arousal,
                    "threat": affect_state.threat,
                    "curiosity": affect_state.curiosity
                }

        # Сохранить temporal levels если доступны (включая полное содержимое T1)
        if temporal is not None:
            try:
                tl = temporal.get_levels()
                # Save full T1 contents (deque -> list) for exact restoration
                try:
                    tl["t1_full"] = [dict(item) for item in list(getattr(temporal, "t1", []))]
                except Exception:
                    report_error("Save temporal window", "the recent window of the temporal levels in this save")
                    tl["t1_full"] = []
                tl["window_size"] = getattr(temporal, "window_size", None)
                agent_state["temporal_levels"] = tl
            except Exception:
                report_error("Save temporal levels", "the temporal levels in this save")

        # Сохранить состояние sleep_manager если доступно
        if sleep_manager is not None:
            try:
                sleep_data = {
                    "consolidation_cycles": getattr(sleep_manager, "consolidation_cycles", 0)
                }
                for attr_name in (
                    "replay_priority_weights",
                    "replay_budget_per_sleep",
                    "max_replay_per_episode",
                    "replay_priority_min",
                    "replay_priority_cap",
                    "replay_temperature_decay",
                    "ach_replay_gain",
                    "edpc_priority_enabled",
                    "edpc_consolidation_blend",
                    "shock_priority_gain",
                    "edpc_sac_ema_alpha",
                    "edpc_sac_stability_k1",
                    "edpc_sac_td_stability_gain",
                    "edpc_sac_energy_budget",
                    "edpc_sac_conflict_threshold",
                    "instability_variance_threshold",
                    "td_threshold",
                    "td_variance_cap",
                    "salience_threshold",
                    "min_reinforcement_for_consolidation",
                    "variance_gate_threshold",
                    "state_estimate_variance_threshold",
                    "ach_min_for_consolidation",
                    "stability_index_threshold",
                    "consolidation_cap",
                    "w_td",
                    "w_salience",
                    "w_importance",
                    "w_ach",
                    "w_encoding",
                    "sleep_alpha_cap",
                    "per_update_cap",
                    "max_l2_update_per_cycle",
                    "global_sleep_update_budget",
                    "td_clip_sleep",
                    "delta_value_max_per_sleep",
                    "value_total_cap",
                    "value_cap",
                    "alpha_sleep_ratio",
                    "dopamine_sleep_scale",
                    "beta_sleep",
                    "delta_weight_max_per_sleep",
                    "weight_total_cap",
                    "decay_rate_sleep",
                    "weight_norm_cap",
                    "last_sleep_replay_stats",
                    "last_sac_stats",
                    "sac_theta_conf",
                    "sac_theta_stab",
                    "sac_theta_shock",
                    "sac_theta_cons",
                    "sac_theta_min_weight",
                    "sac_alpha_slow",
                    "sac_epsilon_divergence",
                    "sac_epsilon_var",
                    "sac_sigma_floor",
                    "sac_replay_min_count",
                    "sac_shock_block_threshold",
                    "sac_shock_variance_threshold",
                    "sac_high_stability_threshold",
                    "sac_stability_variance_discount",
                    "sac_success_threshold",
                    "local_phase_mode",
                    "sac_theta_arousal_low",
                    "sac_theta_arousal_high",
                    "sac_theta_shock_low",
                    "sac_theta_shock_high",
                    "sac_theta_conf_high",
                    "sac_theta_cons_high",
                    "sac_theta_stability_high",
                    "sac_alpha_base",
                    "sac_alpha_sigma",
                    "sac_sigma_decay_sws",
                    "sac_epsilon_var_rem",
                    "sac_beta_stability_sws",
                    "sac_delta_rem",
                    "sac_stability_floor_rem",
                    "sac_lambda_sws",
                    "sac_lambda_rem",
                    "sac_semantic_confidence_step_cap",
                    "sac_theta_structural",
                    "sac_structural_alert_reset_cycles",
                ):
                    if hasattr(sleep_manager, attr_name):
                        sleep_data[attr_name] = getattr(sleep_manager, attr_name)
                held = getattr(sleep_manager, "_sleep_expectation_variance", None)
                if isinstance(held, dict):
                    saved_variance = {}
                    for key, value in held.items():
                        try:
                            saved_variance[str(key)] = max(0.0, float(value))
                        except (TypeError, ValueError):
                            saved_variance[str(key)] = 0.0
                    sleep_data["_sleep_expectation_variance"] = saved_variance
                else:
                    sleep_data["_sleep_expectation_variance"] = None
                # Сохранить цепочки (Plan B - Temporal Chains)
                if hasattr(sleep_manager, 'chain_memory') and sleep_manager.chain_memory:
                    sleep_data["chain_memory"] = sleep_manager.chain_memory.to_dict()
                agent_state["sleep_manager"] = sleep_data
            except Exception:
                report_error("Save sleep manager", "the parameters and the chains of the sleep in this save")
            if isinstance(agent_state.get("sleep_manager"), dict):
                rng = getattr(sleep_manager, "_rng", None)
                if rng is not None and hasattr(rng, "getstate"):
                    try:
                        agent_state["sleep_manager"]["sleep_rng"] = rng.getstate()
                    except Exception:
                        report_error("Save sleep RNG", "the sleep replay generator state in this save")

        for key, component in (
            ("neuromodulators", neuromodulators),
            ("affective_persistence", affective_persistence),
            ("affective_background", affective_background),
            ("affective_space", affective_space),
            ("semantic_emotions", semantic_emotions),
            ("emotional_memory", emotional_memory),
            ("emotional_expectations", emotional_expectations),
            ("emotional_regulation", emotional_regulation),
            ("conflict_arbitration", conflict_arbitration),
            ("emotional_stability", emotional_stability),
            ("value_layer", value_layer),
        ):
            if component is None:
                continue
            try:
                agent_state[key] = component.to_dict() if hasattr(component, "to_dict") else component
            except Exception:
                name = key.replace("_", " ")
                report_error(f"Save {name}", f"the {name} in this save")

        # Сохранить веса селектора, если они есть (совместимость)
        if hasattr(selector, "weights"):
            try:
                agent_state["selector_weights"] = dict(getattr(selector, "weights", {}))
            except Exception:
                report_error("Save selector weights", "the weights of the selector in this save")

        # Save agent lifetime data if provided
        if agent is not None:
            try:
                channels_data = {}
                for action_id, channel in getattr(agent, "bg_action_channels", {}).items():
                    channels_data[str(action_id)] = {
                        "go_weight": float(getattr(channel, "go_weight", 0.5)),
                        "nogo_weight": float(getattr(channel, "nogo_weight", 0.5)),
                        "habit_strength": float(getattr(channel, "habit_strength", 0.0)),
                        "selection_count": int(getattr(channel, "selection_count", 0)),
                        "success_count": int(getattr(channel, "success_count", 0)),
                        "failure_count": int(getattr(channel, "failure_count", 0)),
                        "last_outcome": getattr(channel, "last_outcome", None),
                        "prior_go": float(getattr(channel, "prior_go", getattr(channel, "go_weight", 0.5))),
                        "prior_nogo": float(getattr(channel, "prior_nogo", getattr(channel, "nogo_weight", 0.5))),
                        "prior_habit": float(getattr(channel, "prior_habit", getattr(channel, "habit_strength", 0.0))),
                    }
                agent_state["bg_action_channels"] = channels_data
                agent_state["bg_sleep_memories"] = dict(getattr(agent, "bg_sleep_memories", {}))
            except Exception:
                report_error("Save action channels", "the basal ganglia of the agent in this save")
            try:
                labile = getattr(agent, "labile", None)
                if labile is not None and hasattr(labile, "to_dict"):
                    agent_state["labile_layer"] = labile.to_dict()
                plasticity = getattr(agent, "plasticity", None)
                if plasticity is not None and hasattr(plasticity, "to_dict"):
                    agent_state["plasticity_config"] = plasticity.to_dict()
                try:
                    agent_state["host_clock_s"] = float(getattr(agent, "_host_clock_s", 0.0))
                except (TypeError, ValueError):
                    agent_state["host_clock_s"] = 0.0
                slots = getattr(agent, "_bg_outcome_slots", None)
                if isinstance(slots, dict):
                    agent_state["bg_outcome_slots"] = {
                        str(episode_id): [str(slot[0]), int(slot[1])]
                        for episode_id, slot in slots.items()
                        if isinstance(slot, tuple) and len(slot) == 2
                    }
                raw_history = getattr(agent, "_waking_action_td", None)
                if isinstance(raw_history, dict):
                    agent_state["waking_action_td"] = {
                        str(action_id): [float(value) for value in values]
                        for action_id, values in raw_history.items()
                        if isinstance(values, list)
                    }
            except Exception:
                report_error("Save waking tags", "the waking tags, which the next sleep consolidates, in this save")
            try:
                agent_state["agent_lifetime"] = {
                    "created_ts": getattr(agent, "created_ts", None),
                    "simulated_sleep_seconds": getattr(agent, "_simulated_sleep_seconds", 0.0),
                    "lived_steps": getattr(agent, "lived_steps", 0),
                    "expected_lifetime_steps": getattr(agent, "expected_lifetime_steps", None),
                }
                agent_state["last_episode_id"] = getattr(agent, "last_episode_id", None)
                agent_state["awaited_episode_id"] = getattr(agent, "_awaited_episode_id", None)
            except Exception:
                report_error("Save lifetime", "the age of the agent in this save")
            try:
                forward_model = getattr(agent, "forward_model", None)
                if forward_model is not None:
                    agent_state["forward_model"] = forward_model.to_dict()
            except Exception:
                report_error("Save forward model", "what the agent learned about its own acts in this save")
            try:
                agent_state["trajectory_seq"] = int(getattr(agent, "_trajectory_seq", 0))
                agent_state["trajectory_step"] = int(getattr(agent, "_trajectory_step", 0))
                agent_state["trajectory_id"] = getattr(agent, "_trajectory_id", None)
                agent_state["trajectory_closed"] = bool(getattr(agent, "_trajectory_closed", True))
                visit_counts = getattr(agent, "_action_visit_counts", None)
                if isinstance(visit_counts, dict):
                    portable_visits = {}
                    for key, count in visit_counts.items():
                        if not isinstance(key, tuple) or len(key) != 2:
                            continue
                        try:
                            portable_visits[(str(key[0]), str(key[1]))] = int(count)
                        except (TypeError, ValueError):
                            continue
                    agent_state["action_visit_counts"] = portable_visits
            except Exception:
                report_error("Save trajectory", "the current trajectory and the visit counts in this save")
            try:
                arbitrator = getattr(agent, "decision_arbitrator", None)
                if arbitrator is not None:
                    agent_state["decision_arbitration"] = {
                        "uncertainty_ema": float(getattr(arbitrator, "_uncertainty_ema", 0.0)),
                        "ema_initialized": bool(getattr(arbitrator, "_ema_initialized", False)),
                        "last_decision_mode": str(getattr(arbitrator, "_last_decision_mode", "HABITUAL")),
                    }
                last_output = getattr(agent, "_last_decision_arbitration_output", None)
                if isinstance(last_output, dict):
                    agent_state["last_decision_arbitration_output"] = dict(last_output)
            except Exception:
                report_error("Save decision arbitration", "the arbitration state of this save")
            try:
                # Save runtime counters for demo persistence
                agent_state["agent_runtime"] = {
                    "total_sim_time": float(getattr(agent, "total_sim_time", 0.0)),
                    "tick_count": int(getattr(agent, "tick_count", 0)),
                    "action_remaining_s": float(getattr(agent, "action_remaining_s", 0.0)),
                    "chain_cooldown_s": float(getattr(agent, "chain_cooldown_s", 0.0)),
                    "last_chain_name": getattr(agent, "last_chain_name", None),
                    "current_action": getattr(agent, "current_action", None),
                }
            except Exception:
                report_error("Save runtime counters", "the counters of the host in this save")
            try:
                # Save wakefulness state used by GUI fatigue panel and physiology logic.
                wakefulness_data = {}
                if hasattr(agent, "get_wakefulness_persistence_state"):
                    wakefulness_data = agent.get_wakefulness_persistence_state() or {}
                elif hasattr(agent, "wakefulness"):
                    wake = getattr(agent, "wakefulness")
                    wakefulness_data = {
                        "wakefulness": float(getattr(wake, "wakefulness", 0.0)),
                        "last_update_ts": float(getattr(wake, "last_update_ts", 0.0)),
                        "accumulated_waking_time": float(getattr(wake, "accumulated_waking_time", 0.0)),
                        "total_sleep_time": float(getattr(wake, "total_sleep_time", 0.0)),
                        "circadian_time_hours": float(getattr(wake, "circadian_time_hours", 0.0)),
                        "circadian_period_hours": float(getattr(wake, "circadian_period_hours", 24.0)),
                        "circadian_amplitude": float(getattr(wake, "circadian_amplitude", 0.3)),
                        "circadian_phase": float(getattr(wake, "circadian_phase", 0.0)),
                        "accumulation_rate": float(
                            getattr(wake, "accumulation_rate", 0.0)
                        ),
                        "recovery_rate": float(getattr(wake, "recovery_rate", 0.0)),
                    }
                if isinstance(wakefulness_data, dict) and wakefulness_data:
                    agent_state["wakefulness"] = dict(wakefulness_data)
            except Exception:
                report_error("Save wakefulness", "the sleep pressure in this save")
            try:
                # Save autonomous-organism runtime snapshot if it was initialized.
                auto_state = {}
                if hasattr(agent, "get_autonomous_state"):
                    auto_state = agent.get_autonomous_state() or {}
                if isinstance(auto_state, dict) and auto_state:
                    agent_state["autonomous_runtime"] = dict(auto_state)
            except Exception:
                report_error("Save autonomy", "the autonomous life in this save")
            try:
                imagination = _imagination_persistence_state(agent)
                if imagination:
                    agent_state["imagination"] = imagination
            except Exception:
                report_error("Save imagination", "the imagination in this save")
        
        if intent_memory is not None and callable(getattr(intent_memory, "to_dict", None)):
            try:
                agent_state["intent_memory"] = intent_memory.to_dict()
            except Exception:
                report_error("Save habits", "the habits in this save")

        dump_state(
            filepath,
            agent_state,
            format_id=AGENT_STATE_FORMAT,
            schema_version=AGENT_STATE_SCHEMA_VERSION,
        )
        
        return filepath
    
    def load_agent(self, hippocampus, cortex, selector, filepath, affect_state=None, temporal=None, sleep_manager=None, neuromodulators=None, affective_persistence=None, affective_background=None, affective_space=None, semantic_emotions=None, emotional_memory=None, emotional_expectations=None, emotional_regulation=None, emotional_stability=None, value_layer=None, agent=None, conflict_arbitration=None, intent_memory=None):
        """Загрузить состояние агента из файла"""
        agent_state = load_state(
            filepath,
            expected_format=AGENT_STATE_FORMAT,
            supported_versions=(AGENT_STATE_SCHEMA_VERSION,),
        )
        _validate_agent_containers(agent_state)
        affect_state = _agent_component(agent, affect_state, "affect_state")
        temporal = _agent_component(agent, temporal, "temporal")
        sleep_manager = _agent_component(agent, sleep_manager, "sleep_manager")
        neuromodulators = _agent_component(agent, neuromodulators, "neuromodulators")
        affective_persistence = _agent_component(agent, affective_persistence, "affective_persistence")
        affective_background = _agent_component(agent, affective_background, "affective_background")
        affective_space = _agent_component(agent, affective_space, "affective_space")
        semantic_emotions = _agent_component(agent, semantic_emotions, "semantic_emotions")
        emotional_memory = _agent_component(agent, emotional_memory, "emotional_memory")
        emotional_expectations = _agent_component(agent, emotional_expectations, "emotional_expectations")
        emotional_regulation = _agent_component(agent, emotional_regulation, "emotional_regulation")
        emotional_stability = _agent_component(agent, emotional_stability, "stability_monitor")
        value_layer = _agent_component(agent, value_layer, "value_layer")
        conflict_arbitration = _agent_component(agent, conflict_arbitration, "conflict_arbitration")
        intent_memory = _agent_component(agent, intent_memory, "intent_memory")

        _drop_unknown_numbers(agent_state)

        # Восстановить данные
        hippocampus.experiences = agent_state["hippocampus_experiences"]
        decision = agent_state.get("hippocampus_decision")
        import_decision = getattr(hippocampus, "import_persistent_state", None)
        if isinstance(decision, dict) and callable(import_decision):
            import_decision(decision)
        elif hasattr(hippocampus, "signatures"):
            hippocampus.signatures = []
            if hasattr(hippocampus, "_nov_valid"):
                hippocampus._nov_valid = False
        if hasattr(hippocampus, "_sync_episode_index"):
            try:
                hippocampus._sync_episode_index()
            except Exception:
                report_error("Load episode index", "the search of the restored episodes by their number")
        saved_seq = agent_state.get("hippocampus_episode_seq", 0)
        try:
            saved_seq = int(saved_seq)
        except (TypeError, ValueError):
            saved_seq = 0
        highest = 0
        if hasattr(hippocampus, "_highest_episode_seq"):
            try:
                highest = int(hippocampus._highest_episode_seq())
            except Exception:
                report_error("Load episode counter", "the last episode number: a new episode may repeat one")
                highest = 0
        if hasattr(hippocampus, "_episode_seq"):
            hippocampus._episode_seq = max(saved_seq, highest, int(getattr(hippocampus, "_episode_seq", 0)))
        if (
            "hippocampus_activation_similarity_threshold" in agent_state
            and hasattr(hippocampus, "activation_similarity_threshold")
        ):
            try:
                hippocampus.activation_similarity_threshold = max(
                    0.0,
                    min(1.0, float(agent_state["hippocampus_activation_similarity_threshold"])),
                )
            except (TypeError, ValueError):
                pass
        cortex.patterns = agent_state["cortex_patterns"]
        # An older save has no night counter: the live one stays, and its unstamped patterns read as
        # reactivated on the next night.
        try:
            cortex.night = max(0, int(agent_state.get("cortex_night", getattr(cortex, "night", 0)) or 0))
        except (TypeError, ValueError):
            pass
        awake = agent_state.get("cortex_awake_reactivated")
        if isinstance(awake, list):
            cortex._awake_reactivated = {
                tuple(sig) for sig in awake
                if isinstance(sig, (list, tuple)) and all(isinstance(token, str) for token in sig)
            }
        # Селектор действий не имеет весов - это non-learnable компонент
        # Восстанавливаем только конфигурацию
        if "selector_actions" in agent_state:
            selector.actions = agent_state["selector_actions"]
        if "selector_confidence_threshold" in agent_state:
            selector.confidence_threshold = agent_state["selector_confidence_threshold"]
        if hasattr(selector, "action_metadata"):
            selector.action_metadata = {}
            if hasattr(selector, "_default_action_metadata"):
                for action in list(getattr(selector, "actions", [])):
                    try:
                        selector.action_metadata[str(action)] = selector._default_action_metadata(str(action))
                    except Exception:
                        report_error("Load default action metadata", "the default metadata of an action")
            saved_metadata = agent_state.get("selector_action_metadata") or {}
            try:
                saved_metadata = dict(saved_metadata)
            except (TypeError, ValueError):
                report_error("Load action metadata", "the saved metadata of the actions")
                saved_metadata = {}
            for action_name, metadata in saved_metadata.items():
                try:
                    if hasattr(selector, "set_action_metadata"):
                        selector.set_action_metadata(str(action_name), dict(metadata or {}))
                    else:
                        selector.action_metadata[str(action_name)] = dict(metadata or {})
                except Exception:
                    report_error("Load action metadata", "the saved metadata of an action")
        
        # Восстановить аффективное состояние если оно сохранено
        if affect_state is not None and "affect_state" in agent_state:
            affect_data = agent_state["affect_state"]
            try:
                # If dict was produced by AffectiveState.to_dict()
                reconstructed = AffectiveState.from_dict(affect_data)
                affect_state.valence = reconstructed.valence
                affect_state.arousal = reconstructed.arousal
                affect_state.threat = reconstructed.threat
                affect_state.curiosity = reconstructed.curiosity
                affect_state.attachment = reconstructed.attachment
                affect_state.affinity = reconstructed.affinity
                affect_state.aversion = reconstructed.aversion
                affect_state.timestamp = reconstructed.timestamp
            except Exception:
                report_error("Load affect", "the saved affect, except its four main fields")
                # Fallback to minimal fields. Affect data that is no dictionary leaves the live affect as it is.
                if isinstance(affect_data, dict):
                    affect_state.valence = affect_data.get("valence", 0.0)
                    affect_state.arousal = affect_data.get("arousal", 0.0)
                    affect_state.threat = affect_data.get("threat", 0.0)
                    affect_state.curiosity = affect_data.get("curiosity", 0.0)
        
        # Restore selector weights if available
        if hasattr(selector, "weights") and "selector_weights" in agent_state:
            try:
                selector.weights = dict(agent_state["selector_weights"])
            except Exception:
                report_error("Load selector weights", "the saved weights of the selector")

        # Restore temporal levels if provided
        if temporal is not None and "temporal_levels" in agent_state:
            try:
                tl = agent_state["temporal_levels"]
                # restore t0, t2, t3
                temporal.t0 = dict(tl.get("T0", {}))
                temporal.t2 = dict(tl.get("T2_baseline", {}))
                temporal.t3 = dict(tl.get("T3_attractor", {}))
                # restore full T1 if present
                from collections import deque
                t1_full = tl.get("t1_full")
                window_size = int(tl.get("window_size") or getattr(temporal, "window_size", 1))
                if t1_full and isinstance(t1_full, list):
                    temporal.t1 = deque([dict(item) for item in t1_full], maxlen=window_size)
                else:
                    # fallback: reconstruct from T1_mean
                    t1_mean = tl.get("T1_mean")
                    if t1_mean:
                        temporal.t1 = deque([dict(t1_mean) for _ in range(window_size)], maxlen=window_size)
            except Exception:
                report_error("Load temporal levels", "a part of the saved temporal levels")

        # Restore sleep_manager state if provided
        if sleep_manager is not None and "sleep_manager" in agent_state:
            try:
                sleep_data = agent_state["sleep_manager"]
                sleep_manager.consolidation_cycles = sleep_data.get("consolidation_cycles", getattr(sleep_manager, "consolidation_cycles", 0))
                for attr_name in (
                    "replay_priority_weights",
                    "replay_budget_per_sleep",
                    "max_replay_per_episode",
                    "replay_priority_min",
                    "replay_priority_cap",
                    "replay_temperature_decay",
                    "ach_replay_gain",
                    "edpc_priority_enabled",
                    "edpc_consolidation_blend",
                    "shock_priority_gain",
                    "edpc_sac_ema_alpha",
                    "edpc_sac_stability_k1",
                    "edpc_sac_td_stability_gain",
                    "edpc_sac_energy_budget",
                    "edpc_sac_conflict_threshold",
                    "instability_variance_threshold",
                    "td_threshold",
                    "td_variance_cap",
                    "salience_threshold",
                    "min_reinforcement_for_consolidation",
                    "variance_gate_threshold",
                    "state_estimate_variance_threshold",
                    "ach_min_for_consolidation",
                    "stability_index_threshold",
                    "consolidation_cap",
                    "w_td",
                    "w_salience",
                    "w_importance",
                    "w_ach",
                    "w_encoding",
                    "sleep_alpha_cap",
                    "per_update_cap",
                    "max_l2_update_per_cycle",
                    "global_sleep_update_budget",
                    "td_clip_sleep",
                    "delta_value_max_per_sleep",
                    "value_total_cap",
                    "value_cap",
                    "alpha_sleep_ratio",
                    "dopamine_sleep_scale",
                    "beta_sleep",
                    "delta_weight_max_per_sleep",
                    "weight_total_cap",
                    "decay_rate_sleep",
                    "weight_norm_cap",
                    "last_sleep_replay_stats",
                    "last_sac_stats",
                    "sac_theta_conf",
                    "sac_theta_stab",
                    "sac_theta_shock",
                    "sac_theta_cons",
                    "sac_theta_min_weight",
                    "sac_alpha_slow",
                    "sac_epsilon_divergence",
                    "sac_epsilon_var",
                    "sac_sigma_floor",
                    "sac_replay_min_count",
                    "sac_shock_block_threshold",
                    "sac_shock_variance_threshold",
                    "sac_high_stability_threshold",
                    "sac_stability_variance_discount",
                    "sac_success_threshold",
                    "local_phase_mode",
                    "sac_theta_arousal_low",
                    "sac_theta_arousal_high",
                    "sac_theta_shock_low",
                    "sac_theta_shock_high",
                    "sac_theta_conf_high",
                    "sac_theta_cons_high",
                    "sac_theta_stability_high",
                    "sac_alpha_base",
                    "sac_alpha_sigma",
                    "sac_sigma_decay_sws",
                    "sac_epsilon_var_rem",
                    "sac_beta_stability_sws",
                    "sac_delta_rem",
                    "sac_stability_floor_rem",
                    "sac_lambda_sws",
                    "sac_lambda_rem",
                    "sac_semantic_confidence_step_cap",
                    "sac_theta_structural",
                    "sac_structural_alert_reset_cycles",
                ):
                    if attr_name in sleep_data:
                        setattr(sleep_manager, attr_name, sleep_data.get(attr_name))
                held = sleep_data.get("_sleep_expectation_variance", None)
                if isinstance(held, dict):
                    restored_variance = {}
                    for key, value in held.items():
                        try:
                            restored_variance[str(key)] = max(0.0, float(value))
                        except (TypeError, ValueError):
                            restored_variance[str(key)] = 0.0
                    sleep_manager._sleep_expectation_variance = restored_variance
                else:
                    sleep_manager._sleep_expectation_variance = None
                # Восстановить цепочки (Plan B - Temporal Chains)
                if hasattr(sleep_manager, 'chain_memory') and "chain_memory" in sleep_data:
                    sleep_manager.chain_memory.from_dict(sleep_data["chain_memory"])
            except Exception:
                report_error("Load sleep manager", "a part of the saved parameters and chains of the sleep")
            sleep_data = agent_state.get("sleep_manager")
            rng = getattr(sleep_manager, "_rng", None)
            if (
                rng is not None
                and isinstance(sleep_data, dict)
                and "sleep_rng" in sleep_data
                and hasattr(rng, "setstate")
            ):
                try:
                    rng.setstate(sleep_data["sleep_rng"])
                except Exception:
                    report_error("Load sleep RNG", "the sleep replay generator state in this load")

        # Restore neuromodulators if provided
        if "neuromodulators" in agent_state:
            nm_data = agent_state["neuromodulators"]
            if neuromodulators is not None:
                try:
                    if hasattr(neuromodulators, "from_dict"):
                        preserved_matrix = _live_instance_interaction_matrix(neuromodulators, nm_data)
                        restored = type(neuromodulators).from_dict(nm_data)
                        restored_field = getattr(restored, "interaction_field", None)
                        if preserved_matrix is not None and restored_field is not None:
                            restored_field.INTERACTION_MATRIX = preserved_matrix
                        nm_values = vars(restored)
                    else:
                        nm_values = dict(nm_data)
                    for attr_name, attr_value in nm_values.items():
                        setattr(neuromodulators, attr_name, attr_value)
                except Exception:
                    report_error("Load neuromodulators", "a part of the saved neuromodulators")
            # If caller provided sleep_manager or other place to attach, try to set.
            # Agent.__init__ shares one object between the agent and its sleep
            # manager; that object is already restored above and is kept.
            if (
                sleep_manager is not None
                and hasattr(sleep_manager, 'neuromodulators')
                and sleep_manager.neuromodulators is not neuromodulators
            ):
                try:
                    if hasattr(sleep_manager.neuromodulators, "from_dict"):
                        sleep_manager.neuromodulators = type(sleep_manager.neuromodulators).from_dict(nm_data)
                    else:
                        sleep_manager.neuromodulators = nm_data
                except Exception:
                    report_error("Load sleep neuromodulators", "the saved neuromodulators in the sleep manager")

        # Restore affective persistence if provided
        if affective_persistence is not None and "affective_persistence" in agent_state:
            try:
                ap_data = agent_state["affective_persistence"]
                # Prefer from_dict if available
                if hasattr(affective_persistence, "from_dict"):
                    restored = type(affective_persistence).from_dict(ap_data)
                    affective_persistence._traces = restored._traces
                    affective_persistence.default_decay_rate = restored.default_decay_rate
                    affective_persistence.decay_rate_range = restored.decay_rate_range
                    affective_persistence.accumulation_gain = restored.accumulation_gain
                    affective_persistence.min_intensity = restored.min_intensity
                else:
                    affective_persistence.update(ap_data)
            except Exception:
                report_error("Load affective persistence", "the saved affective traces")

        # Restore affective background if provided
        if affective_background is not None and "affective_background" in agent_state:
            try:
                ab_data = agent_state["affective_background"]
                if hasattr(affective_background, "from_dict"):
                    restored = type(affective_background).from_dict(ab_data)
                    affective_background.background = dict(restored.background)
                    affective_background.base_inertia = restored.base_inertia
                    affective_background.k_life = restored.k_life
                    affective_background.base_decay = restored.base_decay
                    affective_background.k_decay = restored.k_decay
                    affective_background.base_sharpness = restored.base_sharpness
                    affective_background.k_comp = restored.k_comp
                    affective_background.noise_scale = restored.noise_scale
                else:
                    affective_background.update(ab_data)
            except Exception:
                report_error("Load affective background", "the saved affective background")

        # Restore affective space if provided
        if affective_space is not None and "affective_space" in agent_state:
            try:
                as_data = agent_state["affective_space"]
                if hasattr(affective_space, "from_dict"):
                    restored = type(affective_space).from_dict(as_data)
                    affective_space.axes = dict(restored.axes)
                    affective_space.baseline = dict(getattr(restored, "baseline", {}))
                    affective_space.baseline_setpoint = dict(
                        getattr(restored, "baseline_setpoint", affective_space.baseline)
                    )
                    affective_space.alpha = float(getattr(restored, "alpha", getattr(affective_space, "alpha", 0.85)))
                    axis_decay_source = getattr(restored, "axis_decay", getattr(restored, "affective_decay", {}))
                    if hasattr(affective_space, "_fill_axis_decay"):
                        affective_space.axis_decay = affective_space._fill_axis_decay(
                            axis_decay_source,
                            fallback=affective_space.alpha,
                        )
                    elif isinstance(axis_decay_source, dict):
                        affective_space.axis_decay = dict(axis_decay_source)
                    else:
                        affective_space.axis_decay = {}
                    affective_space.affective_decay = dict(getattr(affective_space, "axis_decay", {}))
                    affective_space.lambda_reg = float(
                        getattr(restored, "lambda_reg", getattr(affective_space, "lambda_reg", 0.05))
                    )
                    rate_gene = GENE_REGISTRY["af_baseline_adapt_rate"]
                    raw_rate = float(
                        getattr(
                            restored,
                            "baseline_adapt_rate",
                            getattr(affective_space, "baseline_adapt_rate", rate_gene.default),
                        )
                    )
                    clamped_rate = max(rate_gene.min_val, min(rate_gene.max_val, raw_rate))
                    affective_space.baseline_adapt_rate = clamped_rate
                    if raw_rate != clamped_rate:
                        warnings.warn(
                            (
                                "affective_space.baseline_adapt_rate value "
                                f"{raw_rate} is out of range "
                                f"[{rate_gene.min_val}, {rate_gene.max_val}] and was clamped."
                            ),
                            RuntimeWarning,
                            stacklevel=2,
                        )
                    affective_space.norm_cap_base = float(
                        getattr(restored, "norm_cap_base", getattr(affective_space, "norm_cap_base", 1.5))
                    )
                    affective_space.norm_cap_max = float(
                        getattr(restored, "norm_cap_max", getattr(affective_space, "norm_cap_max", 2.2))
                    )
                    affective_space.norm_cap_adapt_rate = float(
                        getattr(restored, "norm_cap_adapt_rate", getattr(affective_space, "norm_cap_adapt_rate", 0.06))
                    )
                    affective_space.norm_cap_release_rate = float(
                        getattr(restored, "norm_cap_release_rate", getattr(affective_space, "norm_cap_release_rate", 0.02))
                    )
                    affective_space.norm_cap_global_release_rate = float(
                        getattr(
                            restored,
                            "norm_cap_global_release_rate",
                            getattr(affective_space, "norm_cap_global_release_rate", 0.005),
                        )
                    )
                    affective_space.dynamic_norm_cap = float(
                        getattr(restored, "dynamic_norm_cap", getattr(affective_space, "dynamic_norm_cap", affective_space.norm_cap_base))
                    )
                    affective_space.legacy_compat_weight = float(
                        getattr(restored, "legacy_compat_weight", getattr(affective_space, "legacy_compat_weight", 0.0))
                    )
                    affective_space.decay = dict(restored.decay)
                    affective_space.inertia = dict(restored.inertia)
                    affective_space.noise_sigma = dict(restored.noise_sigma)
                    affective_space.fall_rate = dict(restored.fall_rate)
                    affective_space.decision_matrix = dict(getattr(restored, "decision_matrix", {}))
                    affective_space.last_external_mean_impulse = float(
                        getattr(restored, "last_external_mean_impulse", getattr(affective_space, "last_external_mean_impulse", 0.0))
                    )
                    affective_space.timestamp = restored.timestamp
                else:
                    affective_space.update(as_data)
            except Exception:
                report_error("Load affective space", "a part of the saved affective space")

        # Canon wins: loaded affect_state is a projection of A(t), never the reverse.
        if affective_space is not None and affect_state is not None and "affective_space" in agent_state:
            try:
                axes = dict(getattr(affective_space, "axes", {}) or {})
                if hasattr(affect_state, "valence"):
                    affect_state.valence = float(axes.get("valence", getattr(affect_state, "valence", 0.0)))
                if hasattr(affect_state, "arousal"):
                    affect_state.arousal = max(0.0, (float(axes.get("arousal", 0.0)) + 1.0))
                if hasattr(affect_state, "threat"):
                    affect_state.threat = max(0.0, min(1.0, float(axes.get("stress", getattr(affect_state, "threat", 0.0)))))
                if hasattr(affect_state, "curiosity"):
                    affect_state.curiosity = max(0.0, min(1.0, float(axes.get("curiosity", getattr(affect_state, "curiosity", 0.0)))))
            except Exception:
                report_error("Load older affect fields", "the restored affect in the older affect fields")
        if agent is not None and hasattr(agent, "_project_legacy_affect_from_affective_space"):
            try:
                agent._project_legacy_affect_from_affective_space(blend=1.0)
            except Exception:
                report_error("Load affect projection", "the restored affect in the older affect fields")

        # Restore semantic emotions if provided
        if semantic_emotions is not None and "semantic_emotions" in agent_state:
            try:
                se_data = agent_state["semantic_emotions"]
                if hasattr(semantic_emotions, "from_dict"):
                    restored = type(semantic_emotions).from_dict(se_data)
                    semantic_emotions.active_emotions = list(getattr(restored, "active_emotions", []))
                    semantic_emotions.activation_threshold = getattr(restored, "activation_threshold", getattr(semantic_emotions, "activation_threshold", 0.0))
                    semantic_emotions.inertia_high_threshold = getattr(restored, "inertia_high_threshold", getattr(semantic_emotions, "inertia_high_threshold", 0.6))
                    semantic_emotions.fall_rate_low_threshold = getattr(restored, "fall_rate_low_threshold", getattr(semantic_emotions, "fall_rate_low_threshold", 0.3))
                    semantic_emotions.focus_high_threshold = getattr(restored, "focus_high_threshold", getattr(semantic_emotions, "focus_high_threshold", 0.6))
                    semantic_emotions.last_update_ts = getattr(restored, "last_update_ts", getattr(semantic_emotions, "last_update_ts", None))
                else:
                    semantic_emotions.active_emotions = list(se_data)
            except Exception:
                report_error("Load semantic emotions", "the saved semantic emotions")

        # Restore emotional memory narratives if provided
        if emotional_memory is not None and "emotional_memory" in agent_state:
            try:
                em_data = agent_state["emotional_memory"]
                if hasattr(emotional_memory, "from_dict"):
                    restored = type(emotional_memory).from_dict(em_data)
                    emotional_memory.episodes = list(getattr(restored, "episodes", []))
                    emotional_memory.patterns = list(getattr(restored, "patterns", []))
                    emotional_memory.narrative_fragments = list(getattr(restored, "narrative_fragments", []))
                    emotional_memory.character_traits = list(getattr(restored, "character_traits", []))
                    emotional_memory.last_update_ts = getattr(restored, "last_update_ts", getattr(emotional_memory, "last_update_ts", None))
                else:
                    emotional_memory.update(em_data)
            except Exception:
                report_error("Load emotional memory", "the saved emotional memory")

        # Restore emotional expectations if provided
        if emotional_expectations is not None and "emotional_expectations" in agent_state:
            try:
                ee_data = agent_state["emotional_expectations"]
                if hasattr(emotional_expectations, "from_dict"):
                    restored = type(emotional_expectations).from_dict(ee_data)
                    emotional_expectations.expectations = list(getattr(restored, "expectations", []))
                    emotional_expectations.dominant_forecast = getattr(restored, "dominant_forecast", "")
                    emotional_expectations.global_outlook = getattr(restored, "global_outlook", "stabilizing")
                    emotional_expectations.last_update_ts = getattr(restored, "last_update_ts", getattr(emotional_expectations, "last_update_ts", None))
                else:
                    emotional_expectations.update(ee_data)
            except Exception:
                report_error("Load emotional expectations", "the saved emotional expectations")

        # Restore emotional regulation if provided
        if emotional_regulation is not None and "emotional_regulation" in agent_state:
            try:
                er_data = agent_state["emotional_regulation"]
                if hasattr(emotional_regulation, "from_dict"):
                    restored = type(emotional_regulation).from_dict(er_data)
                    for attr_name in (
                        # CER core state
                        "decay_v",
                        "decay_a",
                        "decay_u",
                        "ema_alpha",
                        "sustained_prediction_error",
                        "valence",
                        "arousal",
                        "uncertainty_tension",
                        "chronic_negative_valence",
                        "depressive_bias",
                        "recovery_mode",
                        "negative_valence_steps",
                        "high_arousal_steps",
                        "step_count",
                        "runaway_activations",
                        "saturation_guard_activations",
                        "last_update_ts",
                        "last_time_delta",
                        "modulation_factors",
                        "neuromodulator_guidance",
                        "_last_reward_signal",
                        "_last_prediction_error",
                        "_last_policy_entropy",
                        # Backward compatibility fields
                        "regulation_active",
                        "regulation_mode",
                        "applied_adjustments",
                        "last_target_emotion",
                        "last_global_outlook",
                    ):
                        if hasattr(restored, attr_name):
                            setattr(emotional_regulation, attr_name, getattr(restored, attr_name))
                else:
                    emotional_regulation.update(er_data)
            except Exception:
                report_error("Load emotional regulation", "the saved emotional regulation")

        # Restore conflict arbitration layer (ACC-like) if provided
        if conflict_arbitration is not None and "conflict_arbitration" in agent_state:
            try:
                ca_data = agent_state["conflict_arbitration"]
                if hasattr(conflict_arbitration, "from_dict"):
                    restored = type(conflict_arbitration).from_dict(ca_data)
                    for attr_name, attr_value in vars(restored).items():
                        setattr(conflict_arbitration, attr_name, attr_value)
                else:
                    conflict_arbitration.update(ca_data)
            except Exception:
                report_error("Load conflict arbitration", "the saved conflict arbitration")

        if isinstance(agent_state.get("intent_memory"), dict) and intent_memory is not None:
            try:
                from learning_guard import initializing

                restored_memory = type(intent_memory).from_dict(agent_state.get("intent_memory"))
                with initializing():
                    intent_memory.traces = restored_memory.traces
                    intent_memory.context_signature_window = restored_memory.context_signature_window
                    intent_memory.recency_half_life = restored_memory.recency_half_life
                    intent_memory.min_strength_for_trace = restored_memory.min_strength_for_trace
                    if agent is not None:
                        agent.intent_memory = intent_memory
                    if sleep_manager is not None:
                        sleep_manager.intent_memory = intent_memory
            except Exception:
                report_error("Load habits", "the saved habits")

        # Restore emotional stability monitoring (Phase 4.5) if provided
        if emotional_stability is not None and "emotional_stability" in agent_state:
            try:
                es_data = agent_state["emotional_stability"]
                if hasattr(emotional_stability, "from_dict"):
                    restored = type(emotional_stability).from_dict(es_data)
                    for attr_name in (
                        "window_size",
                        "hysteresis_windows",
                        "baseline_warmup_samples",
                        "baseline_background",
                        "baseline_neuromodulators",
                        "weights",
                        "stability_index",
                        "drift_flags",
                        "recommendation",
                        "metrics",
                        "last_update_ts",
                        "_regulation_active_history",
                        "_background_anxiety_history",
                        "_neuromodulator_histories",
                        "_outlook_history",
                        "_dominant_emotion_history",
                        "_dominant_intensity_history",
                        "_trigger_history",
                        "_background_baseline_buffer",
                        "_hysteresis_counts",
                    ):
                        if hasattr(restored, attr_name):
                            setattr(emotional_stability, attr_name, getattr(restored, attr_name))
                else:
                    emotional_stability.update(es_data)
            except Exception:
                report_error("Load emotional stability", "the saved stability index")

        # Restore value layer (Phase 5.0) if provided
        if value_layer is not None and "value_layer" in agent_state:
            try:
                vl_data = agent_state["value_layer"]
                if hasattr(value_layer, "from_dict"):
                    restored = type(value_layer).from_dict(vl_data)
                    for attr_name in (
                        "max_states",
                        "alpha_default",
                        "alpha_online_default",
                        "alpha_sleep_default",
                        "alpha_sleep_ratio",
                        "ach_alpha_gain",
                        "alpha_online_soft_cap",
                        "gamma_default",
                        "dopamine_scale",
                        "reward_scale",
                        "max_update_l2",
                        "td_clip_online",
                        "adaptive_td_clip_enabled",
                        "td_clip_target_rate",
                        "td_clip_adapt_rate",
                        "td_clip_ema_beta",
                        "td_clip_min_online",
                        "td_clip_max_online",
                        "expectation_ema_beta",
                        "expectation_var_ema_beta",
                        "confirmation_threshold",
                        "confirmation_decay",
                        "confidence_k1",
                        "confidence_k2",
                        "stability_growth_rate",
                        "stability_decay_rate",
                        "stability_damping",
                        "shock_confidence_threshold",
                        "shock_delta_threshold",
                        "shock_plasticity_boost",
                        "shock_replay_gain",
                        "shock_frequency_beta",
                        "alpha_trajectory_window",
                        "td_layer",
                        "encoder",
                        "values",
                        "expectation_memory",
                        "semantic_expectation_memory",
                        "use_salience_stability_modulation",
                        "salience_stability_min_mult",
                        "salience_stability_max_mult",
                        "semantic_shock_stability_penalty",
                        "_waking_expectation_profiles",
                        "last_update_ts",
                        "last_state_key",
                        "last_next_state_key",
                        "last_td_error",
                        "last_value",
                        "last_dopamine_delta",
                        "last_reward_raw",
                        "last_reward_scaled",
                        "last_delta_raw",
                        "last_delta_modulated",
                        "last_delta_clipped",
                        "last_td_was_clipped",
                        "last_td_clip_value_used",
                        "last_abs_delta",
                        "last_delta_sign",
                        "last_tonic_level",
                        "last_exploration_delta",
                        "online_td_clip_count",
                        "online_td_clip_updates",
                        "online_td_clip_frequency",
                        "online_td_clip_frequency_ema",
                        "last_alpha_effective",
                        "last_acetylcholine",
                        "last_expected_reward_mean",
                        "last_expected_reward_var",
                        "last_confirmation_count",
                        "last_confidence_score",
                        "last_stability_score",
                        "last_surprise",
                        "last_prediction_shock",
                        "last_error_likelihood",
                        "last_replay_priority",
                        "last_consolidation_weight",
                        "shock_count_total",
                        "shock_frequency_ema",
                        "alpha_effective_trajectory",
                        "update_count",
                        "online_update_count",
                        "sleep_update_count",
                    ):
                        if hasattr(restored, attr_name):
                            setattr(value_layer, attr_name, getattr(restored, attr_name))
                else:
                    value_layer.update(vl_data)
            except Exception:
                report_error("Load value layer", "the saved values: the agent does not know what it learned")

        # Restore BG channels and pending sleep memories if provided
        if agent is not None and "bg_action_channels" in agent_state:
            try:
                from basal_ganglia import ActionChannel

                restored_channels = {}
                for action_id, channel_data in dict(agent_state.get("bg_action_channels", {})).items():
                    ch = ActionChannel(
                        action_id=str(action_id),
                        go_weight=float(channel_data.get("go_weight", 0.5)),
                        nogo_weight=float(channel_data.get("nogo_weight", 0.5)),
                        habit_strength=float(channel_data.get("habit_strength", 0.0)),
                        prior_go=channel_data.get("prior_go"),
                        prior_nogo=channel_data.get("prior_nogo"),
                        prior_habit=channel_data.get("prior_habit"),
                    )
                    ch.selection_count = int(channel_data.get("selection_count", 0))
                    ch.success_count = int(channel_data.get("success_count", 0))
                    ch.failure_count = int(channel_data.get("failure_count", 0))
                    ch.last_outcome = channel_data.get("last_outcome")
                    restored_channels[ch.action_id] = ch
                agent.bg_action_channels = restored_channels
                if sleep_manager is not None:
                    sleep_manager.bg_action_channels = agent.bg_action_channels
            except Exception:
                report_error("Load action channels", "the saved basal ganglia")

        if agent is not None and "bg_sleep_memories" in agent_state:
            try:
                agent.bg_sleep_memories = dict(agent_state.get("bg_sleep_memories", {}))
            except Exception:
                report_error("Load sleep memories", "the saved outcomes for the next sleep")

        if agent is not None:
            try:
                from labile_layer import LabileLayer, PlasticityConfig

                loaded_plasticity = isinstance(agent_state.get("plasticity_config"), dict)
                loaded_labile = isinstance(agent_state.get("labile_layer"), dict)
                if loaded_plasticity:
                    agent.plasticity = PlasticityConfig.from_dict(agent_state.get("plasticity_config"))
                if loaded_labile:
                    agent.labile = LabileLayer.from_dict(agent_state.get("labile_layer"))
                if (loaded_plasticity or loaded_labile) and getattr(agent, "labile", None) is not None:
                    if getattr(agent, "plasticity", None) is not None:
                        agent.labile.config = agent.plasticity
                if "host_clock_s" in agent_state:
                    agent._host_clock_s = float(agent_state.get("host_clock_s", 0.0))
                raw_slots = agent_state.get("bg_outcome_slots")
                if isinstance(raw_slots, dict):
                    agent._bg_outcome_slots = {
                        str(episode_id): (str(slot[0]), int(slot[1]))
                        for episode_id, slot in raw_slots.items()
                        if isinstance(slot, (list, tuple)) and len(slot) == 2
                    }
                raw_history = agent_state.get("waking_action_td")
                if isinstance(raw_history, dict):
                    restored_history = {}
                    for action_id, values in raw_history.items():
                        if not isinstance(values, list):
                            continue
                        restored_history[str(action_id)] = [float(value) for value in values]
                    agent._waking_action_td = restored_history
            except Exception:
                report_error("Load waking tags", "a part of the saved waking tags, which the next sleep consolidates")
            _bind_restored_two_tier(agent, sleep_manager)

        # Restore agent lifetime if provided
        if agent is not None and "agent_lifetime" in agent_state:
            try:
                life = agent_state.get("agent_lifetime", {})
                created_ts = life.get("created_ts")
                if created_ts is not None:
                    agent.created_ts = created_ts
                agent._simulated_sleep_seconds = float(life.get("simulated_sleep_seconds", 0.0))
                if "lived_steps" in life:
                    agent.lived_steps = int(life.get("lived_steps", 0))
                if "expected_lifetime_steps" in life and life.get("expected_lifetime_steps") is not None:
                    agent.expected_lifetime_steps = int(life.get("expected_lifetime_steps"))
            except Exception:
                report_error("Load lifetime", "a part of the saved age of the agent")

        if agent is not None and "last_episode_id" in agent_state:
            agent.last_episode_id = agent_state.get("last_episode_id")
        if getattr(agent, "forward_model", None) is not None:
            # An older save has no model. The agent starts with an empty one, not with the one of its earlier life.
            agent.forward_model = ForwardModel.from_dict(agent_state.get("forward_model"))
            agent.forward_model._stable_owner = agent
            agent._awaited_episode_id = agent_state.get("awaited_episode_id")
            agent.last_self_attribution = {}
        if agent is not None and "trajectory_seq" in agent_state:
            try:
                agent._trajectory_seq = int(agent_state.get("trajectory_seq", 0))
                agent._trajectory_step = int(agent_state.get("trajectory_step", 0))
                raw_trajectory = agent_state.get("trajectory_id")
                agent._trajectory_id = None if raw_trajectory in (None, "") else str(raw_trajectory)
                agent._trajectory_closed = bool(agent_state.get("trajectory_closed", True))
            except (TypeError, ValueError):
                pass
        if agent is not None and isinstance(agent_state.get("action_visit_counts"), dict):
            restored_visits = {}
            for key, count in agent_state.get("action_visit_counts", {}).items():
                if isinstance(key, tuple) and len(key) == 2:
                    try:
                        restored_visits[(str(key[0]), str(key[1]))] = int(count)
                    except (TypeError, ValueError):
                        report_error("Load visit counts", "how often the agent took an action in a state")
            agent._action_visit_counts = restored_visits

        # Restore runtime counters if provided
        if agent is not None and "agent_runtime" in agent_state:
            try:
                runtime = agent_state.get("agent_runtime", {}) or {}
                if hasattr(agent, "total_sim_time"):
                    agent.total_sim_time = float(runtime.get("total_sim_time", agent.total_sim_time))
                if hasattr(agent, "tick_count"):
                    agent.tick_count = int(runtime.get("tick_count", agent.tick_count))
                if hasattr(agent, "action_remaining_s"):
                    agent.action_remaining_s = float(runtime.get("action_remaining_s", agent.action_remaining_s))
                if hasattr(agent, "chain_cooldown_s"):
                    agent.chain_cooldown_s = float(runtime.get("chain_cooldown_s", agent.chain_cooldown_s))
                if hasattr(agent, "last_chain_name"):
                    agent.last_chain_name = runtime.get("last_chain_name", agent.last_chain_name)
                if hasattr(agent, "current_action"):
                    agent.current_action = runtime.get("current_action", agent.current_action)
            except Exception:
                report_error("Load runtime counters", "a part of the saved counters of the host")

        # Restore wakefulness runtime state if provided
        if agent is not None and "wakefulness" in agent_state:
            try:
                wake_data = agent_state.get("wakefulness", {}) or {}
                restored = False
                if hasattr(agent, "restore_wakefulness_persistence_state"):
                    restored = bool(agent.restore_wakefulness_persistence_state(wake_data))
                if not restored and hasattr(agent, "wakefulness"):
                    wake = getattr(agent, "wakefulness")
                    wake.wakefulness = float(wake_data.get("wakefulness", wake_data.get("current", 0.0)))
                    wake.last_update_ts = float(wake_data.get("last_update_ts", getattr(wake, "last_update_ts", 0.0)))
                    wake.accumulated_waking_time = float(
                        wake_data.get(
                            "accumulated_waking_time",
                            float(wake_data.get("accumulated_waking_hours", 0.0)) * 3600.0,
                        )
                    )
                    wake.total_sleep_time = float(
                        wake_data.get(
                            "total_sleep_time",
                            float(wake_data.get("total_sleep_hours", 0.0)) * 3600.0,
                        )
                    )
                    if hasattr(wake, "circadian_time_hours"):
                        wake.circadian_time_hours = float(
                            wake_data.get("circadian_time_hours", getattr(wake, "circadian_time_hours", 0.0))
                        )
                    if hasattr(wake, "circadian_period_hours"):
                        wake.circadian_period_hours = max(
                            1e-6,
                            float(wake_data.get("circadian_period_hours", getattr(wake, "circadian_period_hours", 24.0))),
                        )
                    if hasattr(wake, "circadian_amplitude"):
                        wake.circadian_amplitude = max(
                            0.0,
                            float(wake_data.get("circadian_amplitude", getattr(wake, "circadian_amplitude", 0.3))),
                        )
                    if hasattr(wake, "circadian_phase"):
                        wake.circadian_phase = float(
                            wake_data.get("circadian_phase", getattr(wake, "circadian_phase", 0.0))
                        )
                    if "accumulation_rate" in wake_data and hasattr(wake, "accumulation_rate"):
                        wake.accumulation_rate = max(0.0, float(wake_data["accumulation_rate"]))
                    if "recovery_rate" in wake_data and hasattr(wake, "recovery_rate"):
                        wake.recovery_rate = max(0.0, float(wake_data["recovery_rate"]))
            except Exception:
                report_error("Load wakefulness", "a part of the saved sleep pressure")

        if agent is not None and isinstance(agent_state.get("imagination"), dict):
            try:
                _restore_imagination_persistence_state(agent, agent_state.get("imagination"))
            except Exception:
                report_error("Load imagination", "the saved imagination")

        if agent is not None and isinstance(agent_state.get("decision_arbitration"), dict):
            try:
                saved = agent_state.get("decision_arbitration") or {}
                arbitrator = getattr(agent, "decision_arbitrator", None)
                if arbitrator is not None:
                    arbitrator._uncertainty_ema = float(saved.get("uncertainty_ema", 0.0))
                    arbitrator._ema_initialized = bool(saved.get("ema_initialized", False))
                    arbitrator._last_decision_mode = str(saved.get("last_decision_mode", "HABITUAL"))
            except Exception:
                report_error("Load decision arbitration", "the saved arbitration state")
        if agent is not None and isinstance(agent_state.get("last_decision_arbitration_output"), dict):
            agent._last_decision_arbitration_output = dict(agent_state.get("last_decision_arbitration_output") or {})

        # Restore autonomous runtime state if provided
        if agent is not None and "autonomous_runtime" in agent_state:
            try:
                auto_data = agent_state.get("autonomous_runtime", {}) or {}
                if hasattr(agent, "restore_autonomous_state"):
                    agent.restore_autonomous_state(auto_data, force_recreate=True)
            except Exception:
                report_error("Load autonomy", "the saved autonomous life")

        return agent_state.get("timestamp")
    
    def get_save_files(self):
        """Получить список сохраненных файлов"""
        if not os.path.exists(self.save_dir):
            return []
        
        files = []
        for f in os.listdir(self.save_dir):
            if f.endswith('.nowa') or f.endswith('.pkl'):
                filepath = os.path.join(self.save_dir, f)
                files.append({
                    'name': f,
                    'path': filepath,
                    'modified': datetime.fromtimestamp(os.path.getmtime(filepath)).strftime('%Y-%m-%d %H:%M:%S')
                })
        
        return sorted(files, key=lambda x: x['modified'], reverse=True)
    
    def delete_save(self, filepath):
        """Удалить файл сохранения"""
        if os.path.exists(filepath):
            os.remove(filepath)
            return True
        return False
    
    def save_chat_history(self, history, filename=None):
        """Сохранить историю диалога"""
        if filename is None:
            filename = f"chat_history_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        
        filepath = os.path.join(self.save_dir, filename)
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump({
                "messages": history,
                "timestamp": datetime.now().isoformat()
            }, f, ensure_ascii=False, indent=2)
        
        return filepath
    
    def load_chat_history(self, filepath):
        """Загрузить историю диалога"""
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        return data.get("messages", [])
