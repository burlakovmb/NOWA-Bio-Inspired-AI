"""Issue #115: memory rollout follows (trajectory_id, episode_step).

Planning must walk stored episode order without writing next_experience
and without mutating Experience or hippocampus memory.
"""

from __future__ import annotations

import pytest

from agent import Agent
from cortex import CortexMemory
from experience import Event, EventType, Experience, Path
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from selector import ActionSelector
from sleep import SleepManager
from storage import AgentStorage


ACTIONS = ("eat", "rest", "wait")


def _build_agent(actions=ACTIONS, seed=0, max_experiences=2000):
    hip = NOWAHippocampus(max_experiences=max_experiences)
    cortex = CortexMemory()
    intent = IntentMemory()
    sleep = SleepManager(hip, cortex, intent)
    selector = ActionSelector(actions=list(actions))
    agent = Agent(hip, cortex, selector, sleep, intent, rng_seed=seed)
    for action in actions:
        agent.register_action_channel(action, go_weight=0.4, nogo_weight=0.4, habit_strength=0.1)
    sleep._rng.seed(0)
    agent.imagination_enabled = False
    agent.planning_uncertainty_depth_gain = 0.0
    agent.planning_min_confidence = 0.0
    return agent


def _record(agent: Agent, context: str, action: str, reward: float, terminal: bool = False) -> Experience:
    decided = agent.step(
        context_events=[context],
        reward=None,
        decision_only=True,
        dt=1.0,
    )
    agent.commit_executed_transition(
        action=action,
        reward=reward,
        context_events=[context],
        decided_action=decided or None,
        terminal=terminal,
        dt=1.0,
    )
    stored = agent.hippocampus.experiences[-1]
    return stored


def _append_marked(
    agent: Agent,
    context: str,
    action: str,
    reward: float,
    ts: float,
    trajectory_id: str,
    episode_step: int,
) -> Experience:
    path = Path().add_event(Event(context, event_type=EventType.CONTEXT))
    path = path.add_event(Event(f"action:{action}", event_type=EventType.ACTION))
    exp = Experience(path=path, consequence=None, intensity=1.0, reward=reward)
    snapshot = agent._build_value_state_snapshot(
        context_events=[context],
        action=action,
        consequence=None,
        intensity=1.0,
        novelty=0.0,
        conflict=0.0,
    )
    exp.value_state_snapshot = dict(snapshot)
    exp.value_state_key = agent.value_layer.encoder.encode(snapshot)
    exp.replay_action_id = str(action)
    exp.timestamp = float(ts)
    exp.trajectory_id = str(trajectory_id)
    exp.episode_step = int(episode_step)
    exp.expectation_confidence_score = 0.9
    agent.hippocampus.experiences.append(exp)
    return exp


def _fill_delayed_rest_memory(agent: Agent, repeats: int = 8) -> None:
    for _ in range(repeats):
        _record(agent, "ctx_food", "eat", 0.2, terminal=True)
        _record(agent, "ctx_food", "rest", 0.0)
        _record(agent, "ctx_after", "wait", 0.8, terminal=True)


def _force_deliberative(**_kwargs):
    return {
        "decision_mode": "DELIBERATIVE",
        "global_uncertainty": 0.0,
        "global_uncertainty_raw": 0.0,
        "uncertainty_ema": 0.0,
        "policy_temperature": 0.35,
        "policy_reliability": 0.9,
    }


def _plan(agent: Agent, depth: int):
    agent.planning_rollout_depth = int(depth)
    return agent._apply_deliberative_planning(
        pressure_vector={"eat": 0.5, "rest": 0.5, "wait": 0.5},
        context_events=["ctx_food"],
        intensity=1.0,
        novelty=0.0,
        conflict=0.0,
        decision_state={"global_uncertainty": 0.0},
    )


def _plan_eat_rest(agent: Agent, depth: int):
    agent.planning_rollout_depth = int(depth)
    return agent._apply_deliberative_planning(
        pressure_vector={"eat": 0.5, "rest": 0.5},
        context_events=["ctx_food"],
        intensity=1.0,
        novelty=0.0,
        conflict=0.0,
        decision_state={"global_uncertainty": 0.0},
    )


def test_recorded_episodes_keep_next_experience_unset_and_rollout_depends_on_depth_and_discount():
    agent = _build_agent()
    _fill_delayed_rest_memory(agent, repeats=6)

    stored = list(agent.hippocampus.experiences)
    assert stored
    assert all(getattr(exp, "next_experience", None) is None for exp in stored)
    assert all(isinstance(getattr(exp, "trajectory_id", None), str) and exp.trajectory_id for exp in stored)
    assert all(isinstance(getattr(exp, "episode_step", None), int) for exp in stored)

    rest_starts = [
        exp
        for exp in stored
        if str(getattr(exp, "replay_action_id", "")) == "rest"
    ]
    eat_starts = [
        exp
        for exp in stored
        if str(getattr(exp, "replay_action_id", "")) == "eat"
    ]
    rest_depth_1 = agent._estimate_rollout_value("rest", rest_starts, depth=1, gamma=0.95)
    rest_depth_3 = agent._estimate_rollout_value("rest", rest_starts, depth=3, gamma=0.95)
    rest_gamma_0 = agent._estimate_rollout_value("rest", rest_starts, depth=3, gamma=0.0)
    eat_depth_3 = agent._estimate_rollout_value("eat", eat_starts, depth=3, gamma=0.95)

    assert rest_depth_1 == pytest.approx(0.0, abs=1e-9)
    assert rest_gamma_0 == pytest.approx(0.0, abs=1e-9)
    assert rest_depth_3 == pytest.approx(0.95 * 0.8, abs=1e-9)
    assert rest_depth_3 > rest_depth_1
    assert eat_depth_3 == pytest.approx(0.2, abs=1e-9)

    planned_shallow, meta_shallow = _plan(agent, depth=1)
    planned_deep, meta_deep = _plan(agent, depth=3)
    assert meta_shallow["planning_bias_applied"] is True
    assert meta_deep["planning_bias_applied"] is True
    assert planned_shallow != planned_deep
    assert planned_shallow["eat"] > planned_shallow["rest"]
    assert planned_deep["rest"] > planned_deep["eat"]


def test_terminal_closes_trajectory_and_rollout_does_not_enter_next_trajectory():
    agent = _build_agent()
    first = _record(agent, "ctx_food", "rest", 0.0, terminal=True)
    second = _record(agent, "ctx_food", "wait", 0.8, terminal=True)

    assert first.trajectory_id != second.trajectory_id
    assert first.episode_step == 0
    assert second.episode_step == 0
    assert getattr(first, "next_experience", None) is None

    value = agent._estimate_rollout_value("rest", [first], depth=3, gamma=0.95)
    assert value == pytest.approx(0.0, abs=1e-9)


def test_missing_episode_step_breaks_rollout_instead_of_skipping_the_hole():
    agent = _build_agent()
    start = _append_marked(
        agent, "ctx_food", "rest", 0.0, ts=1.0, trajectory_id="traj-hole", episode_step=0
    )
    _append_marked(
        agent, "ctx_food", "wait", 0.8, ts=2.0, trajectory_id="traj-hole", episode_step=2
    )

    value = agent._estimate_rollout_value("rest", [start], depth=3, gamma=0.95)
    assert value == pytest.approx(0.0, abs=1e-9)


def test_independent_vc_lessons_with_unique_trajectory_ids_are_not_chained():
    agent = _build_agent()
    first = _append_marked(
        agent, "ctx_food", "rest", 0.0, ts=1.0, trajectory_id="vc-lesson:1", episode_step=0
    )
    second = _append_marked(
        agent, "ctx_food", "wait", 0.8, ts=2.0, trajectory_id="vc-lesson:2", episode_step=0
    )

    assert first.trajectory_id != second.trajectory_id
    value = agent._estimate_rollout_value("rest", [first], depth=3, gamma=0.95)
    assert value == pytest.approx(0.0, abs=1e-9)


def test_save_and_load_keeps_multi_step_rollout_without_next_experience(tmp_path):
    agent = _build_agent(seed=3)
    _fill_delayed_rest_memory(agent, repeats=6)
    rest_before = [
        exp
        for exp in agent.hippocampus.experiences
        if str(getattr(exp, "replay_action_id", "")) == "rest"
    ]
    value_before = agent._estimate_rollout_value("rest", rest_before, depth=3, gamma=0.95)
    assert value_before == pytest.approx(0.95 * 0.8, abs=1e-9)

    storage = AgentStorage(save_dir=str(tmp_path))
    path = storage.save_agent(
        agent.hippocampus,
        agent.cortex,
        agent.selector,
        filename="issue115.nowa",
        agent=agent,
    )

    restored = _build_agent(seed=3)
    storage.load_agent(
        restored.hippocampus,
        restored.cortex,
        restored.selector,
        path,
        agent=restored,
    )
    restored.imagination_enabled = False

    loaded = list(restored.hippocampus.experiences)
    assert loaded
    assert all(getattr(exp, "next_experience", None) is None for exp in loaded)
    rest_after = [
        exp
        for exp in loaded
        if str(getattr(exp, "replay_action_id", "")) == "rest"
    ]
    value_after = restored._estimate_rollout_value("rest", rest_after, depth=3, gamma=0.95)
    assert value_after == pytest.approx(value_before, abs=1e-9)

    rest_depth_1 = restored._estimate_rollout_value("rest", rest_after, depth=1, gamma=0.95)
    assert rest_depth_1 == pytest.approx(0.0, abs=1e-9)
    planned_shallow, meta_shallow = _plan(restored, depth=1)
    planned_deep, meta_deep = _plan(restored, depth=3)
    assert meta_shallow["planning_bias_applied"] is True
    assert meta_deep["planning_bias_applied"] is True
    assert planned_shallow != planned_deep


def test_forced_deliberative_run_without_imagination_changes_with_base_depth():
    shallow = _build_agent(actions=("eat", "rest"), seed=11)
    deep = _build_agent(actions=("eat", "rest"), seed=11)
    _fill_delayed_rest_memory(shallow, repeats=8)
    _fill_delayed_rest_memory(deep, repeats=8)

    planned_shallow, _ = _plan_eat_rest(shallow, depth=1)
    planned_deep, _ = _plan_eat_rest(deep, depth=6)
    assert planned_shallow != planned_deep
    assert planned_shallow["eat"] > planned_shallow["rest"]
    assert planned_deep["rest"] > planned_deep["eat"]

    decisions = {"shallow": [], "deep": []}
    for label, agent, depth in (("shallow", shallow, 1), ("deep", deep, 6)):
        agent.imagination_enabled = False
        agent.planning_rollout_depth = int(depth)
        agent.planning_uncertainty_depth_gain = 0.0
        agent.decision_arbitrator.arbitrate = _force_deliberative
        for _ in range(24):
            action = agent.step(
                context_events=["ctx_food"],
                reward=None,
                decision_only=True,
                dt=1.0,
            )
            decisions[label].append(str(action))
            snap = dict(getattr(agent, "_last_decision_arbitration_output", {}) or {})
            assert snap.get("decision_mode") == "DELIBERATIVE"
            assert snap.get("planning_bias_applied") is True

    assert decisions["shallow"] != decisions["deep"]
