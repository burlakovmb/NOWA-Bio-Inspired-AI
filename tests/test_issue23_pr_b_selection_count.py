"""Issue #23 point 7: selection_count is one evaluated outcome per episode."""

from __future__ import annotations

import pytest

from agent import Agent
from basal_ganglia import NO_ACTION
from cortex import CortexMemory
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from selector import ActionSelector
from sleep import SleepManager
from storage import AgentStorage, read_agent_state, write_agent_state


def _agent(actions=("eat", "rest"), seed=0) -> Agent:
    hip = NOWAHippocampus(max_experiences=40)
    cortex = CortexMemory()
    intent = IntentMemory()
    sleep = SleepManager(hip, cortex, intent)
    selector = ActionSelector(actions=list(actions))
    agent = Agent(hip, cortex, selector, sleep, intent, rng_seed=seed)
    for name in actions:
        agent.register_action_channel(name, go_weight=0.5, nogo_weight=0.5, habit_strength=0.0)
    return agent


def _weights(agent: Agent, action: str):
    channel = agent.bg_action_channels[action]
    return (
        float(channel.go_weight),
        float(channel.nogo_weight),
        float(channel.habit_strength),
    )


def _save(agent: Agent, tmp_path, filename: str) -> str:
    storage = AgentStorage(save_dir=str(tmp_path))
    return storage.save_agent(
        agent.hippocampus,
        agent.cortex,
        agent.selector,
        sleep_manager=agent.sleep_manager,
        neuromodulators=agent.neuromodulators,
        value_layer=agent.value_layer,
        agent=agent,
        filename=filename,
    )


def _load(agent: Agent, tmp_path, path: str) -> None:
    storage = AgentStorage(save_dir=str(tmp_path))
    storage.load_agent(
        agent.hippocampus,
        agent.cortex,
        agent.selector,
        path,
        sleep_manager=agent.sleep_manager,
        neuromodulators=agent.neuromodulators,
        value_layer=agent.value_layer,
        agent=agent,
    )


def test_one_outcome_counts_once_and_a_revision_does_not():
    agent = _agent()
    before = _weights(agent, "eat")
    episode_id = agent.commit_executed_transition(
        action="eat",
        reward=1.0,
        context_events=["bin"],
        dt=1.0,
    )
    channel = agent.bg_action_channels["eat"]
    assert channel.selection_count == 1
    assert channel.success_count == 1
    assert channel.failure_count == 0
    assert agent.bg_sleep_memories == {}
    assert agent._bg_outcome_slots[str(episode_id)] == ("eat", -1)
    assert _weights(agent, "eat") == before

    same = agent.apply_feedback_to_last_experience(2.0, context_events=["bin"], action_id="eat")
    assert same["updated"] is True
    assert channel.selection_count == 1
    assert channel.success_count == 1

    revised = agent.apply_feedback_to_last_experience(-2.0, context_events=["bin"], action_id="eat")
    assert revised["updated"] is True
    assert channel.selection_count == 1
    assert channel.success_count == 1
    assert channel.failure_count == 0
    assert agent.bg_sleep_memories == {}
    assert _weights(agent, "eat") == before


def test_action_change_counts_the_new_channel_only():
    agent = _agent()
    episode_id = agent.commit_executed_transition(
        action="eat",
        reward=1.0,
        context_events=["bin"],
        dt=1.0,
    )
    episode = agent.hippocampus.get_experience(episode_id)
    agent._record_known_outcome(
        context_events=["bin"],
        action_id="rest",
        outcome=-1.0,
        episode=episode,
    )
    assert agent.bg_action_channels["eat"].selection_count == 1
    assert agent.bg_action_channels["eat"].success_count == 1
    assert agent.bg_action_channels["rest"].selection_count == 1
    assert agent.bg_action_channels["rest"].failure_count == 1
    assert agent._bg_outcome_slots[str(episode_id)] == ("rest", -1)
    assert agent.bg_sleep_memories == {}

    agent._record_known_outcome(
        context_events=["bin"],
        action_id="rest",
        outcome=1.0,
        episode=episode,
    )
    assert agent.bg_action_channels["rest"].selection_count == 1
    assert agent.bg_action_channels["eat"].selection_count == 1


def test_empty_action_and_no_action_do_not_count():
    agent = _agent()
    agent.commit_executed_transition(action="", reward=1.0, context_events=["bin"], dt=1.0)
    agent.commit_executed_transition(
        action=NO_ACTION,
        reward=1.0,
        context_events=["bin"],
        dt=1.0,
    )
    assert agent.bg_action_channels["eat"].selection_count == 0
    assert agent.bg_action_channels["rest"].selection_count == 0
    assert agent._bg_outcome_slots == {}
    assert agent.bg_sleep_memories == {}


def test_missing_episode_id_counts_every_call_and_stores_no_slot():
    agent = _agent()
    agent.last_episode_id = None
    for _ in range(2):
        agent._record_known_outcome(
            context_events=["bin"],
            action_id="eat",
            outcome=1.0,
            episode=None,
        )
    assert agent.bg_action_channels["eat"].selection_count == 2
    assert agent._bg_outcome_slots == {}


def test_old_save_without_counter_fields_loads(tmp_path):
    agent = _agent(seed=3)
    agent.commit_executed_transition(action="eat", reward=1.0, context_events=["bin"], dt=1.0)
    path = _save(agent, tmp_path, "legacy.pkl")
    payload = read_agent_state(path)
    payload.pop("bg_outcome_slots", None)
    blob = payload["bg_action_channels"]["eat"]
    for key in ("selection_count", "success_count", "failure_count", "last_outcome"):
        blob.pop(key, None)
    write_agent_state(path, payload)

    restored = _agent(seed=4)
    _load(restored, tmp_path, path)
    assert restored.bg_action_channels["eat"].selection_count == 0
    assert restored._bg_outcome_slots == {}
    restored.commit_executed_transition(action="eat", reward=-0.5, context_events=["bin"], dt=1.0)
    assert restored.bg_action_channels["eat"].selection_count == 1
    assert restored.bg_sleep_memories == {}


def test_old_slot_index_dedups_without_a_sleep_log_row(tmp_path):
    agent = _agent(seed=5)
    episode_id = agent.commit_executed_transition(
        action="eat",
        reward=1.0,
        context_events=["bin"],
        dt=1.0,
    )
    agent._bg_outcome_slots[str(episode_id)] = ("eat", 4)
    agent.bg_sleep_memories.clear()
    path = _save(agent, tmp_path, "slots.pkl")
    payload = read_agent_state(path)
    assert payload["bg_outcome_slots"][str(episode_id)] == ["eat", 4]

    restored = _agent(seed=6)
    _load(restored, tmp_path, path)
    assert restored._bg_outcome_slots[str(episode_id)] == ("eat", 4)
    assert restored.bg_sleep_memories.get("eat", []) == []
    eaten = restored.bg_action_channels["eat"].selection_count
    episode = restored.hippocampus.get_experience(episode_id)
    restored._record_known_outcome(
        context_events=["bin"],
        action_id="eat",
        outcome=-1.0,
        episode=episode,
    )
    assert restored.bg_action_channels["eat"].selection_count == eaten
    assert restored.bg_sleep_memories.get("eat", []) == []
    restored._record_known_outcome(
        context_events=["bin"],
        action_id="rest",
        outcome=1.0,
        episode=episode,
    )
    assert restored.bg_action_channels["rest"].selection_count == 1
    assert restored.bg_action_channels["eat"].selection_count == eaten
    assert restored._bg_outcome_slots[str(episode_id)] == ("rest", -1)


@pytest.mark.parametrize("seed", [1, 2, 7])
def test_counted_outcome_does_not_change_stable_weights(seed):
    agent = _agent(seed=seed)
    before = {name: _weights(agent, name) for name in ("eat", "rest")}
    agent.commit_executed_transition(action="eat", reward=1.0, context_events=["bin"], dt=1.0)
    agent.commit_executed_transition(action="rest", reward=-1.0, context_events=["bin"], dt=1.0, terminal=True)
    assert {name: _weights(agent, name) for name in ("eat", "rest")} == before
