"""Issue #148: a seeded life fills the uncertainty inputs and can deliberate.

On main the waking outcome left last_surprise, last_error_likelihood and the
TD spread at 0, and sleep never marked an action consolidated because episode
confidence stayed 0. Arbitration then stayed HABITUAL with reliability 1.
"""

from __future__ import annotations

from agent import Agent
from cortex import CortexMemory
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from learning_guard import stable_fingerprint
from selector import ActionSelector
from sleep import SleepManager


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


def test_action_stability_stays_unread_until_sleep_consolidates():
    """Reliability stays 1.0 while no action is consolidated. Sleep still owns that flag."""
    agent = _agent(seed=2)
    for _ in range(40):
        agent.step(["hungry"], reward=0.8, novelty=0.05, conflict=0.0, dt=1.0)
    confidences = [
        float(getattr(exp, "expectation_confidence_score", 0.0) or 0.0)
        for exp in agent.hippocampus.experiences
    ]
    assert confidences and max(confidences) > 0.0
    assert all(
        not bool(meta.get("consolidated", False))
        for meta in agent.selector.action_metadata.values()
        if isinstance(meta, dict)
    )
    out = agent._last_decision_arbitration_output
    assert out.get("policy_reliability") == 1.0
    agent.sleep()
    sac = getattr(agent.sleep_manager, "last_sac_stats", {}) or {}
    # Confidence is now written, but a frozen waking Q keeps |TD| large, so
    # confirmation does not lift confidence through the SAC gate of 0.6.
    assert int(sac.get("sac_rejected_confidence", 0) or 0) >= 1
    assert all(
        not bool(meta.get("consolidated", False))
        for meta in agent.selector.action_metadata.values()
        if isinstance(meta, dict)
    )
