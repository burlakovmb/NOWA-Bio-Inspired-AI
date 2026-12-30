"""Issue #148: sleep semantic expectation memory, salience, and the four bug fixes."""

from __future__ import annotations

from collections import OrderedDict

import pytest

from agent import Agent
from cortex import CortexMemory
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from learning_guard import WakingLearningError, learning_allowed, stable_fingerprint
from selector import ActionSelector
from sleep import SleepManager
from storage import AgentStorage
from value_layer import ValueLayer


def _agent(seed: int = 1, actions=("eat", "drink", "rest", "explore")) -> Agent:
    hippocampus = NOWAHippocampus(max_experiences=512)
    cortex = CortexMemory()
    memory = IntentMemory()
    sleep_manager = SleepManager(hippocampus, cortex, memory)
    selector = ActionSelector(actions=list(actions))
    return Agent(hippocampus, cortex, selector, sleep_manager, memory, rng_seed=seed)


def test_imagination_genes_survive_first_deliberative_step():
    agent = _agent(seed=3)
    agent.imagination_engine.goal_bias = 0.81
    agent.imagination_engine.confidence_decay = 0.22
    agent.imagination_engine.state_novelty_weight = 0.67
    agent.step(["hungry"], reward=0.8, novelty=0.1, conflict=0.0, dt=1.0)
    assert agent._last_decision_arbitration_output.get("decision_mode") == "DELIBERATIVE"
    assert agent.imagination_engine.goal_bias == pytest.approx(0.81)
    assert agent.imagination_engine.confidence_decay == pytest.approx(0.22)
    assert agent.imagination_engine.state_novelty_weight == pytest.approx(0.67)
    agent._generate_action_tree_imagination(
        start_state={"context_events": ["hungry"]},
        candidate_actions=["eat", "rest"],
        experiences=list(agent.hippocampus.experiences),
        depth=2,
    )
    assert agent.imagination_engine.goal_bias == pytest.approx(0.81)
    assert agent.imagination_engine.confidence_decay == pytest.approx(0.22)
    assert agent.imagination_engine.state_novelty_weight == pytest.approx(0.67)


def test_reliability_lost_keeps_habitual_hysteresis(monkeypatch):
    monkeypatch.setenv("NOWA_STRICT_ERRORS", "0")
    agent = _agent(seed=4)
    agent.decision_arbitrator._last_decision_mode = "HABITUAL"
    agent.decision_arbitrator._ema_initialized = True
    agent.decision_arbitrator._uncertainty_ema = 0.52
    agent._last_decision_arbitration_output = {
        "decision_mode": "HABITUAL",
        "policy_reliability": 0.80,
        "global_uncertainty": 0.52,
        "global_uncertainty_raw": 0.52,
        "uncertainty_ema": 0.52,
    }
    agent.value_layer.last_error_likelihood = 0.52
    agent.value_layer.last_surprise = 0.52

    def _boom(_action_id):
        raise RuntimeError("stability unread")

    agent.selector.get_action_metadata = _boom
    agent.step(["hungry"], reward=0.4, novelty=0.0, conflict=0.0, dt=1.0, decision_only=True)
    assert agent._last_decision_arbitration_output.get("decision_mode") == "HABITUAL"
    assert agent.decision_arbitrator._last_decision_mode == "HABITUAL"


def test_first_lost_reliability_is_not_scored_as_one(monkeypatch):
    monkeypatch.setenv("NOWA_STRICT_ERRORS", "0")
    agent = _agent(seed=4)
    assert agent._last_decision_arbitration_output == {}

    def _boom(_action_id):
        raise RuntimeError("stability unread")

    agent.selector.get_action_metadata = _boom
    agent.step(["hungry"], reward=0.4, novelty=0.0, conflict=0.0, dt=1.0, decision_only=True)
    assert agent._last_decision_arbitration_output.get("policy_reliability") == 0.0
    assert agent._last_decision_arbitration_output.get("decision_mode") == "DELIBERATIVE"


def test_rescore_propagates_devaluation_after_high_episode_scores():
    agent = _agent(seed=5)
    for _ in range(12):
        agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
    agent.sleep(cycles=1)
    episode = agent.hippocampus.experiences[-1]
    episode.expectation_confidence_score = 0.95
    episode.expectation_stability_score = 0.95
    episode.prediction_shock_flag = False
    episode.reward = -0.8
    episode.td_committed_reward = -0.8
    agent.sleep_manager.value_layer = agent.value_layer
    agent.sleep_manager.selector = agent.selector
    with learning_allowed():
        agent.sleep_manager._rescore_replay_expectations([episode])
    assert float(episode.expectation_confidence_score) < 0.95 or bool(episode.prediction_shock_flag)
    assert float(episode.expectation_stability_score) < 0.95


def test_first_sleep_does_not_copy_waking_cache_into_stable_memory():
    layer = ValueLayer()
    key = "episode-key"
    with learning_allowed():
        layer.observe_outcome(key, reward=0.9, delta_raw=0.9)
        layer.observe_outcome(key, reward=0.1, delta_raw=-0.8)
    waking = dict(layer._waking_expectation_profiles[key])
    assert key not in layer.expectation_memory
    with learning_allowed():
        profile = layer.consolidate_replay_expectation(key, 0.4)
    assert key in layer.expectation_memory
    stored = layer.expectation_memory[key]
    # First stable write starts from the default profile, not from the later
    # waking cache that already mixed 0.9 and 0.1.
    assert stored["expected_reward_mean"] != pytest.approx(waking["expected_reward_mean"])
    assert profile["expected_reward_mean"] == pytest.approx(stored["expected_reward_mean"])


def test_semantic_memory_consolidates_across_microcontexts():
    agent = _agent(seed=1)
    consolidated = []
    for night in range(18):
        for index in range(40):
            context = ["hungry"] if index % 3 else ["thirsty", "novel"]
            novelty = 0.8 if index % 7 == 0 else 0.1
            conflict = 0.6 if index % 11 == 0 else 0.05
            agent.step(context, reward=0.8, novelty=novelty, conflict=conflict, intensity=1.0, dt=1.0)
        agent.sleep(cycles=3)
        consolidated = [
            action
            for action, meta in agent.selector.action_metadata.items()
            if isinstance(meta, dict) and bool(meta.get("consolidated", False))
        ]
        if consolidated:
            break
    assert agent.sleep_manager.sac_theta_conf == 0.6
    assert agent.sleep_manager.sac_theta_stab == 0.5
    assert agent.decision_arbitrator.base_threshold == 0.55
    assert consolidated
    action = consolidated[0]
    profile = agent.value_layer.semantic_expectation_memory[action]
    assert float(profile["confidence_score"]) > 0.6
    assert float(profile["stability_score"]) > 0.5
    assert len(agent.value_layer.expectation_memory) > len(agent.value_layer.semantic_expectation_memory)


def test_context_inconsistent_rewards_stay_deliberative():
    agent = _agent(seed=7, actions=("eat",))
    for night in range(10):
        for index in range(20):
            context = ["safe"] if index % 2 == 0 else ["trap"]
            reward = 0.8 if index % 2 == 0 else -0.5
            agent.step(context, reward=reward, novelty=0.1, conflict=0.0, dt=1.0)
        agent.sleep(cycles=3)
    meta = agent.selector.action_metadata.get("eat", {})
    assert not bool(meta.get("consolidated", False))
    modes = []
    for _ in range(8):
        agent.step(["safe"], reward=0.8, novelty=0.1, conflict=0.0, dt=1.0)
        modes.append(agent._last_decision_arbitration_output.get("decision_mode"))
    assert "DELIBERATIVE" in modes


def test_semantic_update_cap_holds_across_three_cycles():
    agent = _agent(seed=8, actions=("eat",))
    for _ in range(30):
        agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
    agent.sleep_manager.replay_budget_per_sleep = 64
    agent.sleep(cycles=3)
    used = int(agent.sleep_manager._semantic_updates_this_sleep.get("eat", 0))
    assert used <= 2
    assert agent.sleep_manager.semantic_updates_per_sleep_cap == 2


def _seed_semantic_habit(layer: ValueLayer, action: str = "eat") -> None:
    with learning_allowed():
        for _ in range(24):
            layer.consolidate_semantic_replay_expectation(action, 0.7, intensity=1.0)


def test_rare_negative_shock_penalty_survives_later_positive_replay():
    layer = ValueLayer()
    _seed_semantic_habit(layer)
    before = dict(layer.semantic_expectation_memory["eat"])
    assert float(before["confidence_score"]) >= 0.75
    with learning_allowed():
        shocked = layer.consolidate_semantic_replay_expectation("eat", -0.8, intensity=1.0)
    assert bool(shocked.get("semantic_shock_penalty_applied", False))
    assert float(shocked["confirmation_count"]) == pytest.approx(float(before["confirmation_count"]) * 0.5, rel=0.2)
    assert float(shocked["stability_score"]) <= 0.5
    held = float(shocked["stability_score"])
    with learning_allowed():
        later = layer.consolidate_semantic_replay_expectation(
            "eat",
            0.7,
            intensity=1.0,
            stability_ceiling=held,
        )
    assert float(later["stability_score"]) <= held + 1e-12


def test_shock_penalty_applies_after_sleep_cap():
    agent = _agent(seed=9, actions=("eat",))
    for _ in range(20):
        agent.step(["hungry"], reward=0.7, novelty=0.05, conflict=0.0, intensity=1.0, dt=1.0)
    with learning_allowed():
        for _ in range(24):
            agent.value_layer.consolidate_semantic_replay_expectation("eat", 0.7, intensity=1.0)
        agent.selector.set_action_metadata(
            "eat",
            {
                "consolidated": True,
                "consolidation_flag": True,
                "stability_score": float(agent.value_layer.semantic_expectation_memory["eat"]["stability_score"]),
                "stability": float(agent.value_layer.semantic_expectation_memory["eat"]["stability_score"]),
            },
        )
    before = float(agent.value_layer.semantic_expectation_memory["eat"]["stability_score"])
    assert before > 0.5
    episode = agent.hippocampus.experiences[-1]
    episode.reward = -0.8
    episode.td_committed_reward = -0.8
    agent.sleep_manager.semantic_updates_per_sleep_cap = 0
    agent.sleep_manager.value_layer = agent.value_layer
    agent.sleep_manager.selector = agent.selector
    agent.sleep_manager._reset_semantic_sleep_budget()
    with learning_allowed():
        agent.sleep_manager._rescore_replay_expectations([episode])
    after = float(agent.value_layer.semantic_expectation_memory["eat"]["stability_score"])
    assert after < before
    assert after <= 0.5
    meta = agent.selector.get_action_metadata("eat")
    assert float(meta.get("stability_score", 1.0)) <= 0.5


def test_waking_does_not_write_semantic_expectation_memory():
    agent = _agent(seed=10)
    before = stable_fingerprint(agent)
    agent.step(["hungry"], reward=0.9, novelty=0.2, conflict=0.1, dt=1.0)
    assert agent.value_layer.semantic_expectation_memory == {}
    assert stable_fingerprint(agent) == before
    with pytest.raises(WakingLearningError):
        agent.value_layer.consolidate_semantic_replay_expectation("eat", 0.8)


def test_save_load_keeps_semantic_memory_and_old_checkpoint_defaults(tmp_path):
    agent = _agent(seed=11, actions=("eat",))
    for night in range(4):
        for _ in range(12):
            agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
        agent.sleep(cycles=1)
    assert agent.value_layer.semantic_expectation_memory
    saved = {
        key: dict(profile)
        for key, profile in agent.value_layer.semantic_expectation_memory.items()
    }
    storage = AgentStorage(save_dir=str(tmp_path))
    path = storage.save_agent(
        agent.hippocampus,
        agent.cortex,
        agent.selector,
        sleep_manager=agent.sleep_manager,
        value_layer=agent.value_layer,
        agent=agent,
        filename="semantic.pkl",
    )
    loaded = _agent(seed=11, actions=("eat",))
    storage.load_agent(
        loaded.hippocampus,
        loaded.cortex,
        loaded.selector,
        path,
        sleep_manager=loaded.sleep_manager,
        value_layer=loaded.value_layer,
        agent=loaded,
    )
    assert set(loaded.value_layer.semantic_expectation_memory) == set(saved)
    for key, profile in saved.items():
        assert float(loaded.value_layer.semantic_expectation_memory[key]["stability_score"]) == pytest.approx(
            float(profile["stability_score"])
        )
    assert loaded.value_layer.use_salience_stability_modulation is True

    legacy = ValueLayer.from_dict({"max_states": 16})
    assert legacy.semantic_expectation_memory == OrderedDict()
    assert legacy.use_salience_stability_modulation is True


def _stable_q_values(agent) -> dict:
    return {str(key): float(value) for key, value in agent.value_layer.values.items()}


def test_save_load_open_night_continues_the_same_q(tmp_path):
    def _open_night(seed: int):
        agent = _agent(seed=seed)
        for _ in range(16):
            agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
        agent.sleep_manager.sleep_cycle()
        return agent

    continuous = _open_night(7)
    storage = AgentStorage(save_dir=str(tmp_path))
    path = storage.save_agent(
        continuous.hippocampus,
        continuous.cortex,
        continuous.selector,
        sleep_manager=continuous.sleep_manager,
        value_layer=continuous.value_layer,
        agent=continuous,
        filename="open-night.nowa",
    )
    loaded = _agent(seed=7)
    storage.load_agent(
        loaded.hippocampus,
        loaded.cortex,
        loaded.selector,
        path,
        sleep_manager=loaded.sleep_manager,
        value_layer=loaded.value_layer,
        agent=loaded,
    )
    assert loaded.sleep_manager._rng.getstate() == continuous.sleep_manager._rng.getstate()
    continuous.sleep_manager.deep_sleep(cycles=3)
    loaded.sleep_manager.deep_sleep(cycles=3)
    continued = _stable_q_values(continuous)
    restored = _stable_q_values(loaded)
    assert continued
    assert restored == continued

    from storage import read_agent_state, write_agent_state

    payload = read_agent_state(path)
    payload["sleep_manager"].pop("sleep_rng", None)
    legacy_path = tmp_path / "legacy-open-night.nowa"
    write_agent_state(legacy_path, payload)
    legacy = _agent(seed=7)
    live_rng = legacy.sleep_manager._rng.getstate()
    storage.load_agent(
        legacy.hippocampus,
        legacy.cortex,
        legacy.selector,
        str(legacy_path),
        sleep_manager=legacy.sleep_manager,
        value_layer=legacy.value_layer,
        agent=legacy,
    )
    assert legacy.sleep_manager._rng.getstate() == live_rng


def _seed_matched_semantic_profile(layer: ValueLayer, reward: float) -> None:
    profile = dict(layer._default_expectation_profile())
    profile.update(
        {
            "expected_reward_mean": float(reward),
            "expected_reward_var": 0.0,
            "confirmation_count": 12.0,
            "confidence_score": 0.9,
            "stability_score": 0.2,
            "predicted_value": float(reward),
        }
    )
    layer.semantic_expectation_memory["eat"] = profile


def test_salience_speeds_strong_positive_reward_only_on_semantic_memory():
    weak = ValueLayer()
    strong = ValueLayer()
    _seed_matched_semantic_profile(weak, 0.05)
    _seed_matched_semantic_profile(strong, 0.95)
    with learning_allowed():
        weak_first = weak.consolidate_semantic_replay_expectation("eat", 0.05, intensity=0.05)
        strong_first = strong.consolidate_semantic_replay_expectation("eat", 0.95, intensity=0.95)
    assert float(weak_first["stability_score"]) < 0.5
    assert float(strong_first["stability_score"]) < 0.5
    assert float(strong_first["stability_score"]) > float(weak_first["stability_score"])
    assert strong._semantic_salience_factor(0.95, 0.95) > weak._semantic_salience_factor(0.05, 0.05)

    negative = ValueLayer()
    assert negative._semantic_salience_factor(-0.9, 1.0) == pytest.approx(0.5)
    disabled = ValueLayer()
    disabled.use_salience_stability_modulation = False
    assert disabled._semantic_salience_factor(0.95, 1.0) == pytest.approx(1.0)

    episodic = ValueLayer()
    other = ValueLayer()
    other.use_salience_stability_modulation = False
    with learning_allowed():
        left = episodic.consolidate_replay_expectation("k", 0.95)
        right = other.consolidate_replay_expectation("k", 0.95)
    assert float(left["stability_score"]) == pytest.approx(float(right["stability_score"]))
    assert episodic.expectation_memory["k"]["stability_score"] == pytest.approx(
        other.expectation_memory["k"]["stability_score"]
    )


def test_devaluation_returns_arbitration_to_deliberative():
    agent = _agent(seed=1)
    consolidated = []
    for night in range(18):
        for index in range(40):
            context = ["hungry"] if index % 3 else ["thirsty", "novel"]
            novelty = 0.8 if index % 7 == 0 else 0.1
            conflict = 0.6 if index % 11 == 0 else 0.05
            agent.step(context, reward=0.8, novelty=novelty, conflict=conflict, dt=1.0)
        agent.sleep(cycles=3)
        consolidated = [
            action
            for action, meta in agent.selector.action_metadata.items()
            if isinstance(meta, dict) and bool(meta.get("consolidated", False))
        ]
        if consolidated:
            break
    assert consolidated
    action = consolidated[0]
    before = float(agent.value_layer.semantic_expectation_memory[action]["stability_score"])
    for night in range(8):
        for index in range(40):
            context = ["hungry"] if index % 3 else ["thirsty", "novel"]
            novelty = 0.8 if index % 7 == 0 else 0.1
            agent.step(context, reward=-0.4, novelty=novelty, conflict=0.1, dt=1.0)
        agent.sleep(cycles=3)
    after = float(agent.value_layer.semantic_expectation_memory[action]["stability_score"])
    assert after < before
    agent.step(["hungry"], reward=-0.4, novelty=0.2, conflict=0.1, dt=1.0)
    assert agent._last_decision_arbitration_output.get("decision_mode") == "DELIBERATIVE"
