"""Issue #148: a seeded life fills the uncertainty inputs and can deliberate.

On main the waking outcome left last_surprise, last_error_likelihood and the
TD spread at 0, and sleep never marked an action consolidated because episode
confidence stayed 0. Arbitration then stayed HABITUAL with reliability 1.
"""

from __future__ import annotations

from unittest.mock import Mock

from agent import Agent
from cortex import CortexMemory
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from learning_guard import stable_fingerprint
from selector import ActionSelector
from sleep import SleepManager
from storage import AgentStorage


def _agent(seed: int = 1) -> Agent:
    hippocampus = NOWAHippocampus(max_experiences=256)
    cortex = CortexMemory()
    memory = IntentMemory()
    sleep_manager = SleepManager(hippocampus, cortex, memory)
    selector = ActionSelector(actions=["eat", "drink", "rest", "explore"])
    return Agent(hippocampus, cortex, selector, sleep_manager, memory, rng_seed=seed)


def _live(agent: Agent, steps: int = 160) -> list:
    modes = []
    for index in range(steps):
        context = ["hungry"] if index % 3 else ["thirsty", "novel"]
        # Alternate large rewards so the TD error is not a flat line.
        reward = 0.85 if index % 4 else -0.75
        novelty = 0.8 if index % 7 == 0 else 0.1
        conflict = 0.6 if index % 11 == 0 else 0.05
        agent.step(context, reward=reward, novelty=novelty, conflict=conflict, dt=1.0)
        modes.append(str(agent._last_decision_arbitration_output.get("decision_mode", "HABITUAL")))
    return modes


def test_waking_outcome_fills_uncertainty_inputs_without_stable_writes():
    agent = _agent(seed=1)
    before = stable_fingerprint(agent)
    agent.step(["hungry"], reward=0.9, novelty=0.2, conflict=0.1, dt=1.0)
    agent.step(["hungry"], reward=-0.8, novelty=0.7, conflict=0.5, dt=1.0)

    assert agent.value_layer.last_surprise > 0.0
    assert agent.value_layer.last_error_likelihood > 0.0
    assert agent.value_layer.expectation_memory == {}
    assert stable_fingerprint(agent) == before

    td_values = [
        float(meta.get("td_variance", 0.0) or 0.0)
        for meta in agent.selector.action_metadata.values()
        if isinstance(meta, dict)
    ]
    assert td_values and max(td_values) > 0.0
    assert all(not bool(meta.get("consolidated", False)) for meta in agent.selector.action_metadata.values())

    episode = agent.hippocampus.experiences[-1]
    assert float(getattr(episode, "expectation_confidence_score", 0.0) or 0.0) > 0.0
    assert float(getattr(episode, "error_likelihood", 0.0) or 0.0) > 0.0


def test_seeded_life_reaches_deliberative_at_least_once():
    agent = _agent(seed=1)
    modes = _live(agent, steps=160)
    assert "DELIBERATIVE" in modes
    assert agent.decision_arbitrator.base_threshold == 0.55
    assert agent.decision_arbitrator.hysteresis_margin == 0.05
    assert agent.decision_arbitrator.reliability_threshold == 0.35
    deliberative = modes.count("DELIBERATIVE")
    assert deliberative >= 1
    # The mode follows filled inputs, not a forced threshold.
    assert float(agent.value_layer.last_surprise) > 0.0 or float(
        agent.value_layer.last_error_likelihood
    ) > 0.0


def test_unknown_stability_is_not_a_reliable_habit():
    """No consolidated action means the policy is untested, not fully reliable."""
    from decision_arbitrator import DecisionArbitrator

    arbitrator = DecisionArbitrator()
    unknown = arbitrator.arbitrate(
        pressure_vector={"A": 1.0},
        action_metadata={"A": {"td_variance": 0.05}},
        error_likelihood=0.1,
        surprise=0.05,
        stress_level=0.0,
        action_stability_mean=None,
        causality_mean=None,
    )
    assert unknown["policy_reliability"] == 0.0
    assert unknown["decision_mode"] == "DELIBERATIVE"
    assert arbitrator.reliability_threshold == 0.35
    assert arbitrator.base_threshold == 0.55

    agent = _agent(seed=2)
    for _ in range(40):
        agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
    assert all(
        not bool(meta.get("consolidated", False))
        for meta in agent.selector.action_metadata.values()
        if isinstance(meta, dict)
    )
    out = agent._last_decision_arbitration_output
    assert out.get("policy_reliability") == 0.0
    assert out.get("decision_mode") == "DELIBERATIVE"
    assert agent.value_layer.expectation_memory == {}


def test_sleep_rescores_expectation_before_sac_without_lowering_confidence_gate():
    """Replay updates the expectation, then SAC reads confidence. The 0.6 gate stays."""
    agent = _agent(seed=2)
    for _ in range(40):
        agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
    waking_confidence = max(
        float(getattr(exp, "expectation_confidence_score", 0.0) or 0.0)
        for exp in agent.hippocampus.experiences
    )
    assert waking_confidence < 0.6
    agent.sleep()
    assert agent.sleep_manager.sac_theta_conf == 0.6
    assert agent.value_layer.expectation_memory
    # The first night writes stable memory from replay. Waking confidence is
    # not copied in as the previous profile, so one night need not beat the
    # waking score. Later nights raise the sleep score once the mean tracks.
    for _ in range(8):
        for _step in range(20):
            agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
        agent.sleep()
    sleep_confidence = max(
        float(getattr(exp, "expectation_confidence_score", 0.0) or 0.0)
        for exp in agent.hippocampus.experiences
    )
    assert sleep_confidence > waking_confidence
    # One identical-context night can raise confidence and still leave
    # stability or consolidation probability below the SAC gates.
    assert all(
        not bool(meta.get("consolidated", False))
        for meta in agent.selector.action_metadata.values()
        if isinstance(meta, dict)
    )


def test_sleep_can_consolidate_and_habit_can_become_reliable():
    """Varied constant-reward life: sleep consolidates, later reliability can hold habit."""
    agent = _agent(seed=1)
    consolidated = []
    habitual_after = 0
    for _night in range(18):
        for index in range(40):
            context = ["hungry"] if index % 3 else ["thirsty", "novel"]
            novelty = 0.8 if index % 7 == 0 else 0.1
            conflict = 0.6 if index % 11 == 0 else 0.05
            agent.step(context, reward=0.8, novelty=novelty, conflict=conflict, dt=1.0)
            if consolidated and agent._last_decision_arbitration_output.get("decision_mode") == "HABITUAL":
                habitual_after += 1
        agent.sleep()
        consolidated = [
            action
            for action, meta in agent.selector.action_metadata.items()
            if isinstance(meta, dict) and bool(meta.get("consolidated", False))
        ]
        if consolidated and habitual_after:
            break
    assert consolidated
    assert habitual_after >= 1
    assert float(agent._last_decision_arbitration_output.get("policy_reliability", 0.0)) >= 0.35
    assert agent.decision_arbitrator.reliability_threshold == 0.35
    assert agent.sleep_manager.sac_theta_conf == 0.6


def test_mock_selector_known_reward_does_not_raise():
    """A mock selector has _default_action_metadata; a known reward must not call dict() on it."""
    hippocampus = Mock(spec=["activate", "store", "get_statistics"])
    hippocampus.activate.return_value = []
    hippocampus.store.return_value = None
    hippocampus.get_statistics.return_value = {"active": 0}
    cortex = Mock()
    cortex.activate.return_value = []
    cortex.get_statistics.return_value = {"patterns": 0}
    selector = Mock()
    selector.choose.return_value = "test_action"
    intent_memory = Mock()
    intent_memory.activate_by_context.return_value = {}
    intent_memory.record_trace.return_value = None
    intent_memory.strengthen_trace.return_value = None
    agent = Agent(hippocampus, cortex, selector, intent_memory=intent_memory)
    action = agent.step(context_events=["context1"], reward=0.7, novelty=0.3, intensity=1.5, dt=1.0)
    assert action == "test_action"


def test_save_load_keeps_error_likelihood_and_waking_cache(tmp_path):
    agent = _agent(seed=1)
    for index in range(8):
        context = ["hungry"] if index % 2 == 0 else ["thirsty"]
        reward = 0.7 if index % 2 == 0 else -0.2
        agent.step(context, reward=reward, novelty=0.2, conflict=0.1, dt=1.0)
    saved_error = float(agent.value_layer.last_error_likelihood)
    saved_surprise = float(agent.value_layer.last_surprise)
    saved_cache = len(agent.value_layer._waking_expectation_profiles)
    saved_history = {action: list(values) for action, values in agent._waking_action_td.items()}
    assert saved_error > 0.0
    assert saved_cache > 0
    assert saved_history

    storage = AgentStorage(save_dir=str(tmp_path))
    path = storage.save_agent(
        agent.hippocampus,
        agent.cortex,
        agent.selector,
        sleep_manager=agent.sleep_manager,
        value_layer=agent.value_layer,
        agent=agent,
        filename="issue148.pkl",
    )
    loaded = _agent(seed=1)
    storage.load_agent(
        loaded.hippocampus,
        loaded.cortex,
        loaded.selector,
        path,
        sleep_manager=loaded.sleep_manager,
        value_layer=loaded.value_layer,
        agent=loaded,
    )
    assert abs(float(loaded.value_layer.last_surprise) - saved_surprise) < 1e-12
    assert abs(float(loaded.value_layer.last_error_likelihood) - saved_error) < 1e-12
    assert len(loaded.value_layer._waking_expectation_profiles) == saved_cache
    assert {action: list(values) for action, values in loaded._waking_action_td.items()} == saved_history


def test_waking_outcome_keeps_sleep_td_variance_on_consolidated_action():
    agent = _agent(seed=1)
    for _ in range(8):
        agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
    agent.sleep()
    for action, meta in list(agent.selector.action_metadata.items()):
        stamped = dict(meta)
        stamped["td_variance"] = 0.123456
        stamped["td_mean"] = 0.654321
        stamped["consolidated"] = True
        stamped["consolidation_flag"] = True
        stamped["stability_score"] = 0.77
        agent.selector.set_action_metadata(action, stamped)
    agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
    for meta in agent.selector.action_metadata.values():
        assert abs(float(meta.get("td_variance", 0.0)) - 0.123456) < 1e-12
        assert abs(float(meta.get("td_mean", 0.0)) - 0.654321) < 1e-12
        assert bool(meta.get("consolidated", False))
        assert abs(float(meta.get("stability_score", 0.0)) - 0.77) < 1e-12
