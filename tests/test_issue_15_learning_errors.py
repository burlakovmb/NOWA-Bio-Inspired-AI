"""Issue #15: an error inside a learning step is reported, and no made-up number takes the place of the lost signal.

The broad handlers of the outcome record, the rating, the slow affect and the sleep swallowed every error. Some went
on with a number of their own: a value of 0, no emotion, a prediction error equal to the reward. Learning then ran on
it. Now ``NOWA_STRICT_ERRORS=1`` lets the error through; without it the step goes on, the lost part is logged, and
what depends on the lost signal does not change.
"""

from __future__ import annotations

import logging

import pytest

import error_guard
from agent import Agent
from cortex import CortexMemory
from error_guard import report_error
from external_interaction_layer import Feedback
from fitness import FitnessEvaluator
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from learning_guard import WakingLearningError, learning_allowed, stable_fingerprint
from selector import ActionSelector
from sleep import SleepManager
from storage import read_agent_state, write_agent_state
from swarm import SwarmConfig, SwarmEnvironment


@pytest.fixture
def production(monkeypatch):
    """The mode of a live host: errors are logged and the step goes on."""
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())


def _agent():
    hippocampus, cortex, intents = NOWAHippocampus(max_experiences=64), CortexMemory(), IntentMemory()
    selector = ActionSelector(actions=["a", "b"])
    return Agent(hippocampus, cortex, selector, SleepManager(hippocampus, cortex, intents), intents, rng_seed=1)


def _lived(rewards=(1.0, -1.0, 1.0, 1.0)):
    agent = _agent()
    for reward in rewards:
        agent.step(["ctx"], reward=reward, dt=1.0)
    return agent


def _break(monkeypatch, owner, name):
    def broken(*args, **kwargs):
        raise RuntimeError("inside")

    monkeypatch.setattr(owner, name, broken)


def _reported_places(caplog):
    return [record.getMessage().split(" failed")[0] for record in caplog.records if record.name == "nowa.errors"]


# --- the helper


def _fail(error=RuntimeError):
    try:
        raise error("inside")
    except Exception:
        report_error("Place", "the thing")


def test_strict_mode_lets_the_error_through():
    with pytest.raises(RuntimeError, match="inside"):
        _fail()


def test_production_logs_a_place_and_an_exception_type_once_with_the_traceback(production, caplog):
    for error in (RuntimeError, RuntimeError, ValueError):
        _fail(error)
    records = [record for record in caplog.records if record.name == "nowa.errors"]
    assert [record.exc_info[0] for record in records] == [RuntimeError, ValueError]
    assert all(record.levelno == logging.WARNING for record in records)
    assert "Place failed; lost: the thing" in records[0].getMessage()


def test_a_waking_write_error_is_never_swallowed(production):
    with pytest.raises(WakingLearningError):
        _fail(WakingLearningError)


# --- every part of a step: strict stops at the first broken part, production goes on and names what is lost

STEP_PARTS = {
    "Agent neuromodulator update": ("neuromodulators", "update_from_signals"),
    "Agent emotional trace": ("affective_space", "create_trace"),
    "Agent outcome record": ("labile", "apply_outcome"),
    "Agent outcome undo": ("labile", "pop_contribution"),
    "Agent replay metadata": ("stability_monitor", "snapshot"),
    "Agent neuromodulator impulses": ("neuromodulators", "apply_impulses"),
    "Agent temporal levels": ("temporal", "log"),
    "Agent affective persistence": ("affective_persistence", "update"),
    "Agent affective space": ("affective_space", "step"),
    "Agent regulation sync": ("emotional_regulation", "sync_from_canonical"),
    "Agent regulation sync after update": ("emotional_regulation", "sync_from_canonical"),
    "Agent emotional regulation": ("emotional_regulation", "update"),
    "Agent novelty sensitivity": ("hippocampus", "set_novelty_sensitivity_scale"),
    "Agent neuromodulator guidance": ("emotional_regulation", "apply_neuromodulator_guidance"),
    "Agent stability monitor": ("stability_monitor", "update"),
    "Agent slow affect queue": ("affective_persistence", "get_traces"),
    "Agent last prediction error": ("value_layer", "compute_dopamine_delta"),
    "Agent affect gain": ("affect_state", "get_habit_reinforcement_modifier"),
    "Agent learned action value": ("value_layer", "get_value"),
}


@pytest.mark.parametrize("place", STEP_PARTS)
def test_a_lost_part_of_a_step(monkeypatch, caplog, place):
    owner, name = STEP_PARTS[place]
    agent = _agent()
    _break(monkeypatch, getattr(agent, owner), name)
    with pytest.raises(RuntimeError, match="inside"):
        agent.step(["ctx"], reward=1.0, dt=1.0)

    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    agent = _agent()
    _break(monkeypatch, getattr(agent, owner), name)
    assert agent.step(["ctx"], reward=1.0, dt=1.0) in {"a", "b"}
    assert place in _reported_places(caplog)


SLEEP_PARTS = {
    "Sleep chains": ("sleep_manager", "_form_chains_from_recent"),
    "Sleep neuromodulators": ("sleep_manager", "_apply_neuromodulators_during_sleep"),
    "Sleep emotional recall": ("affective_space", "recall_trace"),
    "Sleep affective space": ("affective_space", "step"),
    "Sleep consolidation order": ("value_layer", "get_value"),
    "Sleep stability index": ("stability_monitor", "snapshot"),
    "Sleep exploration coupling": ("value_layer", "compute_exploration_coupling"),
    "Sleep replay dopamine": ("neuromodulators", "apply_dopamine_delta"),
    "Sleep tag capture": ("labile", "remaining_channel"),
    "Sleep tag removal": ("labile", "pop_contribution"),
    "Sleep affective background": ("affective_background", "update_from_traces"),
    "Sleep semantic emotions": ("semantic_emotions", "update_from_space"),
    "Sleep emotional memory": ("emotional_memory", "update_from_layers"),
    "Sleep emotional expectations": ("emotional_expectations", "update"),
    "Sleep conflict arbitration": ("conflict_arbitration", "register_outcome"),
}


@pytest.mark.parametrize("place", SLEEP_PARTS)
def test_a_lost_part_of_a_sleep(monkeypatch, caplog, place):
    owner, name = SLEEP_PARTS[place]
    agent = _lived()
    _break(monkeypatch, getattr(agent, owner), name)
    with pytest.raises(RuntimeError, match="inside"):
        agent.sleep(cycles=1)

    monkeypatch.undo()
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    agent = _lived()
    _break(monkeypatch, getattr(agent, owner), name)
    assert "two_tier_consolidated" in agent.sleep(cycles=1)  # the last count of a sleep that went to its end
    assert place in _reported_places(caplog)


def _sleep_modulators(agent, **levels):
    for name in ("dopamine", "serotonin", "cortisol", "norepinephrine"):
        setattr(agent.neuromodulators, name, levels.get(name, 0.0))
    with learning_allowed():
        agent.sleep_manager._apply_neuromodulators_during_sleep()


def _planned(agent):
    agent._apply_deliberative_planning(
        pressure_vector={"a": 0.1, "b": 0.1}, context_events=["ctx"], intensity=1.0, novelty=0.0, conflict=0.0
    )


def _evict(agent):
    agent.hippocampus.last_evicted = [agent.hippocampus.experiences[-1]]
    agent._note_evicted_episodes()


def _shock(agent):
    agent._apply_feedback_value_update = lambda **kwargs: {"prediction_shock": True, "confidence_score": 1.0}
    agent.apply_feedback_to_last_experience(0.5)


def _forget_keys(agent):
    for episode in agent.hippocampus.experiences:
        episode.value_state_key = ""
    return agent.hippocampus.experiences[-1]


def _sync(agent):
    agent.sleep_manager.edpc_sac_sync_enabled = True
    episode = _forget_keys(agent)
    agent.sleep_manager._sync_edpc_sac([episode], sleep_phase="SWS", sleep_state=True, sleep_timestamp=1e12)


def _learn_strategy(agent):
    class Metadata(dict):
        def __contains__(self, key):
            raise RuntimeError("inside")

    agent.selector.action_metadata = Metadata(a={})
    agent.external_interaction_layer.apply_learning_hooks = lambda **kwargs: {"strategy_updates": {"a": 1.0}}
    agent._apply_external_feedback_learning_now(Feedback(reward=1.0))


# place: what breaks (a path from the agent), and the call that meets it
OTHER_PARTS = {
    "Sleep dopamine boost": ("cortex.cap_strength", lambda agent: _sleep_modulators(agent, dopamine=1.0)),
    "Sleep norepinephrine": (
        "sleep_manager._form_chains_from_recent",
        lambda agent: _sleep_modulators(agent, norepinephrine=1.0),
    ),
    "Sleep tag decay": ("labile.decay_to", lambda agent: agent.sleep_manager._consolidate_two_tier_once()),
    "Sleep prediction error": (
        "value_layer.get_value",
        lambda agent: agent.sleep_manager._replay_signed_td(agent.hippocampus.experiences[-1]),
    ),
    "Sleep replay priority": (
        "sleep_manager.spec_replay_priority",
        lambda agent: agent.sleep_manager._compute_replay_priority(agent.hippocampus.experiences[-1]),
    ),
    "Sleep replay key": (
        "value_layer.encoder.encode",
        lambda agent: agent.sleep_manager._replay_state_key(_forget_keys(agent)),
    ),
    "Sleep action stability": (
        "selector.get_action_metadata",
        lambda agent: agent.sleep_manager._compute_causality_score(agent.hippocampus.experiences[-1]),
    ),
    "Sleep expectation sync": ("value_layer.encoder.encode", _sync),
    "Sleep energy recovery": ("autonomous_runtime.energy_system.recover", lambda agent: agent.sleep(cycles=1)),
    "Sleep strategy weights": (None, _learn_strategy),
    "Agent planned action value": ("value_layer.get_value", _planned),
    "Agent outcome count": ("bg_action_channels.a.record_outcome", lambda agent: agent._count_evaluated_outcome("new", "a", 1.0)),
    "Agent episode lookup": ("hippocampus.get_experience", lambda agent: agent.apply_feedback_to_last_experience(2)),
    "Agent stability index": ("stability_monitor.snapshot", lambda agent: agent.apply_feedback_to_last_experience(0.5)),
    "Agent rating replay metadata": (
        "_update_experience_td_statistics",
        lambda agent: agent.apply_feedback_to_last_experience(0.5),
    ),
    "Agent shock cortisol": ("neuromodulators._clamp", _shock),
    "Agent evicted episode": ("labile.pop_contribution", _evict),
}


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place", OTHER_PARTS)
def test_the_other_lost_parts(monkeypatch, caplog, place, strict):
    path, call = OTHER_PARTS[place]
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    agent = _lived()
    agent.init_autonomous_runtime()
    agent.sleep(cycles=1)
    agent.step(["ctx"], reward=1.0, dt=1.0)
    if path:
        owner = agent
        *owners, name = path.split(".")
        for step in owners:
            owner = owner[step] if isinstance(owner, dict) else getattr(owner, step)
        _break(monkeypatch, owner, name)
    if strict:
        with learning_allowed(), pytest.raises(RuntimeError, match="inside"):
            call(agent)
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    with learning_allowed():
        call(agent)
    assert place in _reported_places(caplog)


@pytest.mark.parametrize("place, level", [("Sleep serotonin effect", "serotonin"), ("Sleep cortisol", "cortisol")])
def test_an_unreadable_episode_under_a_neuromodulator(production, caplog, place, level):
    agent = _lived()
    agent.hippocampus.experiences[0].stability = None
    _sleep_modulators(agent, **{level: 1.0})
    assert _reported_places(caplog) == [place]


# --- no signal, no plastic change


def test_an_outcome_without_a_prediction_is_not_learned(production, monkeypatch):
    """It was learned against a made-up value of 0, under an empty state key."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, unknown = _agent(), _agent_after_unknown_outcome()
    with monkeypatch.context() as broken:
        _break(broken, agent.value_layer.encoder, "encode")
        agent.step(["ctx"], reward=1.0, dt=1.0)
    assert agent.hippocampus.experiences[-1].td_outcome_committed is False
    assert agent.labile.snapshot(1.0) == unknown.labile.snapshot(1.0)
    for one in (agent, unknown):
        for _ in range(3):
            one.sleep(cycles=1)
    assert agent.cortex.patterns == unknown.cortex.patterns == []
    assert stable_fingerprint(agent) == stable_fingerprint(unknown)


def _agent_after_unknown_outcome():
    agent = _agent()
    agent.step(["ctx"], reward=None, dt=1.0)
    return agent


def test_a_rating_that_was_not_learned_can_be_given_again(production, monkeypatch, caplog):
    agent = _agent_after_unknown_outcome()
    episode = agent.hippocampus.experiences[-1]
    with monkeypatch.context() as broken:
        _break(broken, agent.value_layer, "get_value")
        assert agent.apply_feedback_to_last_experience(2)["updated"] is False
    assert _reported_places(caplog) == ["Agent outcome record"]
    assert (episode.reward, episode.td_outcome_committed) == (0.0, False)
    assert agent.apply_feedback_to_last_experience(2)["updated"] is True
    assert (episode.reward, episode.td_outcome_committed) == (1.0, True)


def test_a_rating_keeps_its_own_prediction_error_when_the_replay_metadata_fails(production, monkeypatch, caplog):
    """The reward itself was reported and stored as the prediction error."""
    agent = _lived()
    agent.step(["ctx"], dt=1.0)
    _break(monkeypatch, agent, "_apply_feedback_value_update")
    result = agent.apply_feedback_to_last_experience(2)
    episode = agent.hippocampus.get_experience(agent.last_episode_id)
    assert _reported_places(caplog) == ["Agent rating value update"]
    assert result["updated"] is True
    assert result["td_error"] == episode.td_error_snapshot != 1.0


def test_sleep_learns_a_rating_whose_replay_metadata_failed(production, monkeypatch):
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, healthy = _agent_after_unknown_outcome(), _agent_after_unknown_outcome()
    _break(monkeypatch, agent, "_apply_feedback_value_update")
    for one in (agent, healthy):
        one.apply_feedback_to_last_experience(2)
        one.sleep(cycles=1)
    assert dict(agent.value_layer.values) == dict(healthy.value_layer.values) != {}


def test_a_step_that_could_not_be_read_is_not_replayed_as_a_step_without_emotion(production, monkeypatch):
    agent = _agent()
    agent.step(["ctx"], reward=1.0, dt=1.0)
    _break(monkeypatch, agent.affective_persistence, "get_traces")
    agent.step(["ctx"], reward=1.0, dt=1.0)
    assert len(agent._pending_slow_affect) == 1


@pytest.mark.parametrize("name", ["get_value", "_get_value"])
def test_an_episode_without_a_prediction_error_waits_for_a_later_sleep(production, monkeypatch, name):
    """The prediction error was the bare reward when the values could not be read."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, healthy = _lived(), _lived()
    with monkeypatch.context() as broken:
        _break(broken, agent.value_layer, name)
        assert agent.sleep(cycles=2)["two_tier_consolidated"] == 0
    assert (dict(agent.value_layer.values), agent.cortex.patterns) == ({}, [])
    assert [channel.habit_strength for channel in agent.bg_action_channels.values()] == [0.0, 0.0]
    for one in (agent, healthy):
        assert one.sleep(cycles=2)["two_tier_consolidated"] == 4
    assert dict(agent.value_layer.values) == dict(healthy.value_layer.values) != {}
    assert [pattern.strength for pattern in agent.cortex.patterns] == [
        pattern.strength for pattern in healthy.cortex.patterns
    ]


def test_an_episode_that_waits_is_left_out_of_the_whole_sleep(production, monkeypatch):
    """Else its value would be learned twice: in the cycles of this sleep and in the next one."""
    agent = _lived()
    select, get_value = agent.sleep_manager._select_two_tier_batch, agent.value_layer.get_value

    def select_without_values():
        _break(monkeypatch, agent.value_layer, "get_value")
        batch = select()
        monkeypatch.setattr(agent.value_layer, "get_value", get_value)
        return batch

    monkeypatch.setattr(agent.sleep_manager, "_select_two_tier_batch", select_without_values)
    agent.sleep(cycles=2)
    assert dict(agent.value_layer.values) == {}
    monkeypatch.setattr(agent.sleep_manager, "_select_two_tier_batch", select)
    assert agent.sleep(cycles=2)["two_tier_consolidated"] == 4
    assert dict(agent.value_layer.values) != {}


@pytest.mark.parametrize("saved", [False, True], ids=["live", "saved and loaded"])
def test_a_direct_cycle_before_the_next_night_leaves_an_episode_that_waits(production, monkeypatch, tmp_path, saved):
    """The Tamagotchi runs ``sleep_cycle`` in light sleep. It learned the values, and the next night learned them
    again."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, healthy = _lived(), _lived()
    with monkeypatch.context() as broken:
        _break(broken, agent.value_layer, "get_value")
        agent.sleep(cycles=2)
    if saved:
        path = str(tmp_path / "agent.json")
        write_agent_state(path, {"episodes": agent.hippocampus.experiences})
        agent.hippocampus.experiences = read_agent_state(path)["episodes"]
    assert agent.sleep_manager.sleep_cycle()["candidates"] == 0
    assert (dict(agent.value_layer.values), agent.cortex.patterns) == ({}, [])
    for one in (agent, healthy):
        assert one.sleep(cycles=2)["two_tier_consolidated"] == 4
    assert dict(agent.value_layer.values) == dict(healthy.value_layer.values) != {}
    assert _cortex(agent) == _cortex(healthy)
    agent.hippocampus.experiences[-1].outcome_revision += 1
    assert agent.sleep_manager.sleep_cycle()["candidates"] == 1, "a night that read the episode ends the wait"


@pytest.mark.parametrize("age, cortisol", [(3600.0, 0.0), (0.0, 0.6)], ids=["an hour later", "under cortisol"])
def test_an_episode_that_waits_is_not_forgotten_first(production, monkeypatch, age, cortisol):
    """Both kinds of forgetting take weak episodes. The sleep used to break off before it came to them."""
    clock = [1_000_000.0]
    monkeypatch.setattr("time.time", lambda: clock[0])
    agent, healthy = _lived(), _lived()
    clock[0] += age
    agent.neuromodulators.cortisol = cortisol
    with monkeypatch.context() as broken:
        _break(broken, agent.value_layer, "get_value")
        agent.sleep(cycles=2)
    agent.sleep_manager.sleep_cycle()
    assert len(agent.hippocampus.experiences) == 4
    agent.neuromodulators.cortisol = 0.0
    for one in (agent, healthy):
        assert one.sleep(cycles=2)["two_tier_consolidated"] == 4
    assert dict(agent.value_layer.values) == dict(healthy.value_layer.values) != {}


def test_only_the_episode_that_could_not_be_read_waits(production, monkeypatch):
    agent = _lived()
    manager, unread = agent.sleep_manager, agent.hippocampus.experiences[0]
    priority = manager.spec_replay_priority
    monkeypatch.setattr(manager, "spec_replay_priority", lambda exp: 1 / 0 if exp is unread else priority(exp))
    assert agent.sleep(cycles=1)["two_tier_consolidated"] == 3
    assert [exp for exp in agent.hippocampus.experiences if manager._waits_for_later_sleep(exp)] == [unread]


@pytest.mark.parametrize("read, left, evidence", [(True, 4, [1, 3]), (False, 0, [])], ids=["read", "unread"])
def test_a_night_that_broke_off_holds_back_only_what_it_could_not_read(monkeypatch, read, left, evidence):
    """A direct ``sleep_cycle``, as in the demos, replays the others. The night has counted them already."""
    agent = _lived()
    with monkeypatch.context() as broken:
        broken.delenv("NOWA_STRICT_ERRORS")
        if not read:
            broken.setattr(agent.sleep_manager, "consolidation_order", lambda episodes: [])
        _break(broken, agent.sleep_manager, "_forget_unstable")
        with pytest.raises(RuntimeError, match="inside"):
            agent.sleep(cycles=1)
    assert agent.sleep_manager.sleep_cycle()["candidates"] == left
    assert [count for count, _strength in _cortex(agent)] == evidence


def _memory(agent):
    """What the agent learned: values, evidence in the cortex, Go/NoGo and habits."""
    return (
        dict(agent.value_layer.values),
        sorted((p.source_experiences, p.positive_mass, p.negative_mass) for p in agent.cortex.patterns),
        {name: (ch.go_weight, ch.nogo_weight, ch.habit_strength) for name, ch in agent.bg_action_channels.items()},
    )


@pytest.mark.parametrize("saved", [False, True], ids=["live", "saved and loaded"])
@pytest.mark.parametrize("direct, night", [(1, 2), (2, 2), (1, 1), (1, 3)])
def test_a_night_goes_on_where_direct_cycles_stopped(monkeypatch, tmp_path, direct, night, saved):
    """A nap in light sleep is a direct cycle. The night learned the values and the patterns of the day again."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    napped, slept = _lived(), _lived()
    for _ in range(direct):
        assert napped.sleep_manager.sleep_cycle()["candidates"] == 4
    if saved:
        path = str(tmp_path / "agent.json")
        write_agent_state(path, {"episodes": napped.hippocampus.experiences})
        napped.hippocampus.experiences = read_agent_state(path)["episodes"]
    for one in (napped, slept):
        assert one.sleep(cycles=night)["two_tier_consolidated"] == 4
    assert _memory(napped) == _memory(slept)


def test_a_night_replays_no_episode_that_had_more_direct_cycles(monkeypatch):
    """It still learns Go/NoGo and the habits, which a direct cycle does not learn, and closes the episodes."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent = _lived()
    for _ in range(3):
        agent.sleep_manager.sleep_cycle()
    values, evidence, channels = _memory(agent)
    assert [count for count, _good, _bad in evidence] == [1, 3], "each episode counts once"
    night = agent.sleep(cycles=2)
    assert (night["total_candidates"], night["two_tier_consolidated"]) == (0, 4)
    assert _memory(agent)[:2] == (values, evidence)
    assert _memory(agent)[2] != channels
    assert agent.sleep_manager.sleep_cycle()["candidates"] == 0


@pytest.mark.parametrize("naps", [0, 1])
def test_every_night_learns_a_lesson_that_no_step_committed(monkeypatch, naps):
    """The starting lessons of the Virtual company: the host stores them with a ``reward``, and no night closes them."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent = _lived(rewards=(None,))
    agent.hippocampus.experiences[0].reward = 0.8
    monkeypatch.setattr(agent.sleep_manager, "_episode_salience", lambda exp: 1.0)
    for _ in range(naps):
        agent.sleep_manager.sleep_cycle()
    evidence = []
    for _ in range(2):
        assert agent.sleep(cycles=2)["total_candidates"] == 2 - (naps and not evidence)
        evidence.append([count for count, _strength in _cortex(agent)])
    assert evidence == [[1], [2]]


def test_an_episode_that_waits_keeps_its_direct_cycles(production, monkeypatch):
    """A direct cycle, a night that could not read the episodes, and the next night: one consolidation."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, healthy = _lived(), _lived()
    agent.sleep_manager.sleep_cycle()
    with monkeypatch.context() as broken:
        _break(broken, agent.value_layer, "get_value")
        agent.sleep(cycles=2)
    for one in (agent, healthy):
        assert one.sleep(cycles=2)["two_tier_consolidated"] == 4
    assert _memory(agent) == _memory(healthy)


def test_a_night_learns_in_full_what_a_direct_cycle_rejected(monkeypatch):
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent = _lived()
    manager, dull = agent.sleep_manager, agent.hippocampus.experiences[0]
    with monkeypatch.context() as at_nap:
        at_nap.setattr(manager, "_episode_salience", lambda exp: 0.0 if exp is dull else 1.0)
        assert manager.sleep_cycle()["rejected_due_to_salience"] == 1
    assert [count for count, _strength in _cortex(agent)] == [1, 2], "no evidence from a rejected episode"
    assert agent.sleep(cycles=2)["total_candidates"] == 1 + 4, "one is new for the first cycle, all for the second"


@pytest.mark.parametrize("sleeps", [{"direct": 1}, {"direct": 2}, {"night": 2}], ids=["nap", "two naps", "night"])
def test_a_night_learns_a_rating_that_changed_after_a_sleep(monkeypatch, sleeps):
    """The history of the episode holds both ratings, and after a direct cycle the night rejected it as noise."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent = _lived()
    for _ in range(sleeps.get("direct", 0)):
        agent.sleep_manager.sleep_cycle()
    if "night" in sleeps:
        agent.sleep(cycles=2)
    rated, value = agent.hippocampus.experiences[-1], dict(agent.value_layer.values)
    before = rated.replay_count_sleep
    assert agent.apply_feedback_to_last_experience(-1.0)["updated"]
    night = agent.sleep(cycles=2)
    assert (night["rejected_due_to_td_variance"], night["two_tier_consolidated"]) == (0, 1 if "night" in sleeps else 4)
    assert rated.replay_count_sleep > before + 1, "in both cycles"
    assert dict(agent.value_layer.values) != value
    assert sum(pattern.negative_mass for pattern in agent.cortex.patterns) == 2.0, "the first bad one and this one"


def test_a_new_episode_after_a_direct_cycle_counts_once_like_the_others(monkeypatch):
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    napped, slept = _lived(), _lived()
    napped.sleep_manager.sleep_cycle()
    for one in (napped, slept):
        episode = one.hippocampus.store(["ctx", "action:b"], reward=1.0)
        one._record_known_outcome(["ctx"], "b", 1.0, episode=episode)
        one.sleep(cycles=2)
        patterns = one.cortex.patterns
        assert (sum(p.positive_mass for p in patterns), sum(p.negative_mass for p in patterns)) == (4.0, 1.0)


def test_a_direct_cycle_does_not_excuse_noise(monkeypatch):
    """Only a changed rating passes the variance gate."""
    agent = _lived()
    manager = agent.sleep_manager
    assert manager.sleep_cycle()["rejected_due_to_td_variance"] == 0
    monkeypatch.setattr(manager, "_episode_td_variance", lambda exp: 1.0)
    assert manager.sleep_cycle()["rejected_due_to_td_variance"] == 4


@pytest.mark.parametrize("breaks", ["_forget_unstable", "_transfer_labile_visits"])
@pytest.mark.parametrize("rated", [False, True], ids=["the same rating", "a new rating"])
def test_a_night_that_broke_off_takes_the_go_nogo_step_once(monkeypatch, breaks, rated):
    """It closed nothing, and the next night took the step of Go/NoGo and of the habits again."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, healthy = _lived(), _lived()
    with monkeypatch.context() as broken:
        _break(broken, agent.sleep_manager, breaks)
        with pytest.raises(RuntimeError, match="inside"):
            agent.sleep(cycles=2)
    steps, step = [], agent.sleep_manager._apply_episode_channel_and_habit
    monkeypatch.setattr(agent.sleep_manager, "_apply_episode_channel_and_habit", lambda exp: steps.append(exp) or step(exp))
    last = agent.hippocampus.experiences[-1]
    if rated:
        assert agent.apply_feedback_to_last_experience(-1.0)["updated"]
    for one in (agent, healthy):
        assert one.sleep(cycles=2)["two_tier_consolidated"] == 4
    assert not any(hasattr(exp, "channel_step_revision") for exp in agent.hippocampus.experiences)
    if rated:
        assert steps == [last], "a new rating is a new step"
        return
    assert steps == []
    habits = [[ch.habit_strength for ch in one.bg_action_channels.values()] for one in (agent, healthy)]
    assert habits[0] == pytest.approx(habits[1], rel=0.03), "the cycle that broke off has its own small decay"


def test_the_episodes_wait_while_the_stability_of_the_agent_is_unknown(production, monkeypatch):
    """The agent counted as a fully stable one, with the fastest rate."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, healthy = _lived(), _lived()
    with monkeypatch.context() as broken:
        _break(broken, agent.stability_monitor, "snapshot")
        assert agent.sleep_manager._get_global_stability_index() == 0.0
        assert agent.sleep(cycles=2)["two_tier_consolidated"] == 0
    assert dict(agent.value_layer.values) == {}
    for one in (agent, healthy):
        assert one.sleep(cycles=2)["two_tier_consolidated"] == 4
    assert dict(agent.value_layer.values) == dict(healthy.value_layer.values) != {}


def test_one_unreadable_successor_does_not_count_as_a_worse_one(production, monkeypatch):
    agent = _lived()
    agent.sleep(cycles=1)
    get_value = agent.value_layer.get_value

    def partly(snapshot):
        if snapshot.get("action") == "b":
            raise RuntimeError("inside")
        return get_value(snapshot)

    monkeypatch.setattr(agent.value_layer, "get_value", partly)
    episode = next(exp for exp in agent.hippocampus.experiences if exp.replay_action_id == "a")
    assert agent.sleep_manager._replay_signed_td(episode) == 0.0


def test_an_unreadable_level_of_a_neuromodulator_has_no_effect(production, caplog):
    agent = _lived()
    before = [episode.stability for episode in agent.hippocampus.experiences]
    _sleep_modulators(agent, serotonin="high")
    assert [episode.stability for episode in agent.hippocampus.experiences] == before
    assert _reported_places(caplog) == ["Sleep serotonin"]


def test_an_episode_with_unknown_certainty_is_not_learned(production, monkeypatch, caplog):
    agent = _lived()
    episode = agent.hippocampus.experiences[-1]
    assert agent.sleep_manager._per_state_variance_gate(episode) > 0.0
    episode.value_state_key = ""
    _break(monkeypatch, agent.value_layer.encoder, "encode")
    _break(monkeypatch, agent.value_layer.encoder, "normalize")
    assert agent.sleep_manager._per_state_variance_gate(episode) == 0.0
    assert agent.sleep_manager._compute_causality_score(episode) == 0.0
    assert _reported_places(caplog) == ["Sleep value variance", "Sleep state distance"]


def test_an_action_of_unknown_stability_gives_a_replay_no_causal_credit(production, monkeypatch):
    """It gave the full credit, as a stable action does."""
    agent = _lived()
    episode = agent.hippocampus.experiences[-1]
    assert agent.sleep_manager._compute_causality_score(episode) > 0.0
    _break(monkeypatch, agent.selector, "get_action_metadata")
    assert agent.sleep_manager._compute_causality_score(episode) == 0.0


def test_a_failed_cap_leaves_the_pattern_as_it_was(production, monkeypatch):
    agent = _lived()
    agent.sleep(cycles=1)
    strengths = [pattern.strength for pattern in agent.cortex.patterns]
    assert strengths
    agent.neuromodulators.dopamine = 1.0
    _break(monkeypatch, agent.cortex, "cap_strength")
    monkeypatch.setattr(agent.cortex, "dopamine_boost_reactivated_only", False, raising=False)
    with learning_allowed():
        agent.sleep_manager._apply_neuromodulators_during_sleep()
    assert [pattern.strength for pattern in agent.cortex.patterns] == strengths


def test_an_action_with_unreadable_drives_does_not_take_those_of_the_others(production, monkeypatch, caplog):
    agent = _agent()
    agent.selector.set_action_metadata("a", {"predicted_effect": {"drives": {"hunger": "?"}}})
    agent.selector.set_action_metadata("b", {"predicted_effect": {"drives": {"hunger": -0.5}}})
    seen = {}
    monkeypatch.setattr(
        agent.external_interaction_layer, "apply_learning_hooks", lambda **kwargs: seen.update(kwargs) or {}
    )
    agent._apply_external_feedback_learning_now(Feedback(reward=1.0))
    assert _reported_places(caplog) == ["Sleep strategy coupling"]
    assert seen["strategy_drive_coupling"] == {"b": {"hunger": 0.5}}


def _cortex(agent):
    return sorted((pattern.source_experiences, pattern.strength) for pattern in agent.cortex.patterns)


@pytest.mark.parametrize("answer", [{"q_delta": "?"}, {"q_delta": 0.0, "go_delta": "?"}, {"nogo_delta": "?"}])
@pytest.mark.parametrize("reward", [None, 1.0])
def test_an_outcome_is_recorded_as_a_whole_or_not_at_all(production, monkeypatch, reward, answer):
    """The waking tag is written first, then the episode. The tag stayed when the rest failed."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, healthy = _agent(), _agent()
    for one in (agent, healthy):
        one.step(["ctx"], reward=1.0, dt=1.0)
        one.step(["ctx"], reward=reward, dt=1.0)
    apply_outcome = agent.labile.apply_outcome
    with monkeypatch.context() as broken:
        broken.setattr(agent.labile, "apply_outcome", lambda **kwargs: apply_outcome(**kwargs) and answer)
        assert agent.apply_feedback_to_last_experience(-2)["updated"] is False
    assert _numbers(agent.labile.snapshot(2.0)) == pytest.approx(_numbers(healthy.labile.snapshot(2.0)), abs=1e-15)
    episodes = [one.hippocampus.experiences[-1] for one in (agent, healthy)]
    for name in ("reward", "outcome_revision", "td_committed_reward", "td_outcome_committed", "labile_contribution"):
        assert getattr(episodes[0], name, None) == getattr(episodes[1], name, None), name
    counts = [[channel.selection_count for channel in one.bg_action_channels.values()] for one in (agent, healthy)]
    assert counts[0] == counts[1]
    for one in (agent, healthy):
        assert one.apply_feedback_to_last_experience(-2)["updated"] is True
        one.sleep(cycles=1)
    assert _numbers(agent.value_layer.values) == pytest.approx(_numbers(healthy.value_layer.values))


@pytest.mark.parametrize("strict", [False, True], ids=["production", "strict"])
@pytest.mark.parametrize("reward", [None, 1.0])
def test_an_outcome_that_fails_after_the_episode_is_written_leaves_the_episode_too(monkeypatch, reward, strict):
    """The tag was undone and the episode kept the new outcome: the same rating again was "already learned"."""
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    if not strict:
        monkeypatch.delenv("NOWA_STRICT_ERRORS")
    agent, healthy = _agent(), _agent()
    for one in (agent, healthy):
        one.step(["ctx"], reward=1.0, dt=1.0)
        one.step(["ctx"], reward=reward, dt=1.0)
    episode, layer = agent.hippocampus.experiences[-1], agent.value_layer
    before = episode.__getstate__()
    last = (layer.last_td_error, layer.last_reward_raw, layer.last_dopamine_delta)
    with monkeypatch.context() as broken:
        _break(broken, agent, "_count_evaluated_outcome")
        if strict:
            with pytest.raises(RuntimeError, match="inside"):
                agent.apply_feedback_to_last_experience(-2)
        else:
            assert agent.apply_feedback_to_last_experience(-2)["updated"] is False
    assert episode.__getstate__() == before
    assert (layer.last_td_error, layer.last_reward_raw, layer.last_dopamine_delta) == last
    assert _numbers(agent.labile.snapshot(2.0)) == pytest.approx(_numbers(healthy.labile.snapshot(2.0)), abs=1e-15)
    for one in (agent, healthy):
        assert one.apply_feedback_to_last_experience(-2)["updated"] is True
    assert layer.last_td_error == pytest.approx(healthy.value_layer.last_td_error) != last[0]
    for one in (agent, healthy):
        one.sleep(cycles=1)
    assert _numbers(agent.value_layer.values) == pytest.approx(_numbers(healthy.value_layer.values))


def test_an_episode_of_the_host_keeps_nothing_of_an_outcome_that_failed(production, monkeypatch):
    agent = _agent()
    episode = agent.hippocampus.store(["ctx", "action:a"], reward=0.0)
    before = episode.__getstate__()
    _break(monkeypatch, agent, "_count_evaluated_outcome")
    assert agent._record_known_outcome(["ctx"], "a", -1.0, episode=episode, next_state_snapshot={"novelty": 1.0}) is None
    assert episode.__getstate__() == before


def test_an_error_inside_the_waking_write_leaves_no_value_without_a_tag(production, monkeypatch):
    agent, unknown = _lived(), _lived()
    unknown.step(["ctx"], reward=None, dt=1.0)
    _break(monkeypatch, agent.labile, "_channel_raw")
    agent.step(["ctx"], reward=1.0, dt=1.0)
    assert agent.labile.snapshot(5.0) == unknown.labile.snapshot(5.0)


def test_the_strict_mode_leaves_the_waking_tag_too(monkeypatch):
    agent = _lived()
    before = _numbers(agent.labile.snapshot(4.0))
    _break(monkeypatch, agent.value_layer, "get_value")
    with pytest.raises(RuntimeError, match="inside"):
        agent.apply_feedback_to_last_experience(-2)
    assert _numbers(agent.labile.snapshot(4.0)) == pytest.approx(before, abs=1e-15)
    assert agent.hippocampus.experiences[-1].reward == 1.0


def test_a_rating_that_was_not_learned_keeps_the_reward_of_the_host(monkeypatch):
    agent = _agent()
    episode = agent.hippocampus.store(["ctx", "action:a"], reward=-1.0)
    _break(monkeypatch, agent.value_layer, "get_value")
    with pytest.raises(RuntimeError, match="inside"):
        agent.apply_feedback_to_last_experience(2, episode_id=episode.episode_id)
    assert episode.reward == -1.0
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    assert agent.apply_feedback_to_last_experience(2, episode_id=episode.episode_id)["updated"] is False
    assert episode.reward == -1.0


def _numbers(data):
    if isinstance(data, dict):
        data = [data[key] for key in sorted(data)]
    if isinstance(data, (list, tuple)):
        return [number for item in data for number in _numbers(item)]
    return [data] if isinstance(data, float) else []


def test_a_host_that_records_an_outcome_itself_is_not_stopped(production, monkeypatch, caplog):
    """The demos store an episode and call ``_record_known_outcome`` for it."""
    agent = _agent()
    episode = agent.hippocampus.store(["ctx", "action:a"], reward=-1.0)
    _break(monkeypatch, agent.value_layer, "get_value")
    assert agent._record_known_outcome(["ctx"], "a", -1.0, episode=episode) is None
    assert _reported_places(caplog) == ["Agent outcome record"]
    assert episode.reward == 0.0

    recorded = _lived().hippocampus.experiences[0]
    assert agent._record_known_outcome(["ctx"], "a", -1.0, episode=recorded) is None
    assert recorded.reward == recorded.td_committed_reward == 1.0


# --- the reward of a swarm tick


class _Body:
    agent_id = "one"

    def __init__(self):
        self.received = []

    def step(self, context_events, reward="not given"):
        self.received.append(reward)


class _BodyThatNeedsAReward(_Body):
    def step(self, context_events, reward):
        self.received.append(reward)


def _tick(reward_fn, body=_Body):
    agent = body()
    swarm = SwarmEnvironment(config=SwarmConfig(reward_fn=reward_fn), fitness_evaluator=FitnessEvaluator())
    swarm.add_agent(agent)
    swarm.tick(1.0)
    return agent.received


def test_a_failed_reward_function_gives_an_unknown_outcome(production, caplog):
    """It was a known outcome of 0."""

    def reward(agent, context_events):
        return len(None)

    assert _tick(reward) == ["not given"]
    assert _tick(reward, body=_BodyThatNeedsAReward) == [None]
    assert _reported_places(caplog) == ["Swarm reward"]


def test_a_swarm_without_a_reward_function_gives_an_unknown_outcome(caplog):
    """It was a known outcome of 0: the agent learned that its action led to nothing."""
    assert _tick(None) == ["not given"]
    assert _tick(None, body=_BodyThatNeedsAReward) == [None]
    assert _reported_places(caplog) == []


def test_a_reward_that_is_not_a_number_is_a_failed_one(production, caplog):
    assert _tick(lambda: "much") == ["not given"]
    assert _reported_places(caplog) == ["Swarm reward"]


@pytest.mark.parametrize("answer, outcome", [(None, "not given"), (float("nan"), "not given"), (float("-inf"), -1.0)])
def test_a_reward_function_is_read_like_the_reward_of_a_step(caplog, answer, outcome):
    """All three were a known outcome of 0. None of them is an error."""
    assert _tick(lambda: answer) == [outcome]
    assert _reported_places(caplog) == []


def test_in_strict_mode_the_swarm_skips_the_agent_and_says_so():
    """A tick isolates a failing agent in every mode. The agent makes no step, with no made-up outcome either."""
    with pytest.warns(RuntimeWarning, match="skipped failing agent 'one': division by zero"):
        assert _tick(lambda: 1 / 0) == []


@pytest.mark.parametrize(
    "reward", [lambda: 0.5, lambda a: 0.5, lambda a, c: 0.5, lambda a, c, s: 0.5, lambda a, c, s, env: 0.5]
)
def test_a_shorter_reward_function_is_served(reward):
    assert _tick(reward) == [0.5]


# --- without errors


def test_production_and_strict_mode_learn_the_same(monkeypatch, caplog):
    def life():
        agent = _lived(rewards=(1.0, -1.0, None, 1.0) * 10)
        agent.sleep(cycles=2)
        return stable_fingerprint(agent)

    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    strict = life()
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    assert life() == strict
    assert _reported_places(caplog) == []
