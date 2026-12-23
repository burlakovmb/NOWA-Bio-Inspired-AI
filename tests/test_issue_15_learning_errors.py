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


# --- every part of a step: strict raises, production goes on and names what is lost

STEP_PARTS = {
    "Agent neuromodulator update": ("neuromodulators", "update_from_signals"),
    "Agent emotional trace": ("affective_space", "create_trace"),
    "Agent outcome record": ("labile", "apply_outcome"),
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
    "Sleep prediction error": ("value_layer", "get_value"),
    "Sleep consolidation order": ("sleep_manager", "spec_replay_priority"),
    "Sleep replay priority": ("sleep_manager", "spec_replay_priority"),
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
    assert "error" not in agent.sleep(cycles=1)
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
    agent.step(["ctx"], dt=1.0)
    agent.apply_feedback_to_last_experience(2)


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
    "Sleep dopamine": ("cortex.cap_strength", lambda agent: _sleep_modulators(agent, dopamine=1.0)),
    "Sleep norepinephrine": (
        "sleep_manager._form_chains_from_recent",
        lambda agent: _sleep_modulators(agent, norepinephrine=1.0),
    ),
    "Sleep tag decay": ("labile.decay_to", lambda agent: agent.sleep_manager._consolidate_two_tier_once()),
    "Sleep replay key": (
        "value_layer.encoder.encode",
        lambda agent: agent.sleep_manager._replay_state_key(_forget_keys(agent)),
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


@pytest.mark.parametrize("place, level", [("Sleep serotonin", "serotonin"), ("Sleep cortisol", "cortisol")])
def test_an_unreadable_episode_under_a_neuromodulator(production, caplog, place, level):
    agent = _lived()
    agent.hippocampus.experiences[0].stability = None
    _sleep_modulators(agent, **{level: 1.0})
    assert _reported_places(caplog) == [place]


# --- no signal, no plastic change


def test_an_outcome_without_a_prediction_leaves_no_trace(production, monkeypatch):
    """It was learned against a made-up value of 0, under an empty state key."""
    agent = _agent()
    _break(monkeypatch, agent.value_layer.encoder, "encode")
    agent.step(["ctx"], reward=1.0, dt=1.0)
    episode = agent.hippocampus.experiences[-1]
    assert episode.reward == 1.0
    assert episode.td_outcome_committed is False
    assert agent.labile.snapshot(1.0) == _agent_after_unknown_outcome().labile.snapshot(1.0)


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
    assert _reported_places(caplog) == ["Agent rating record"]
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


def test_a_step_that_could_not_be_read_is_not_replayed_as_a_step_without_emotion(production, monkeypatch):
    agent = _agent()
    agent.step(["ctx"], reward=1.0, dt=1.0)
    _break(monkeypatch, agent.affective_persistence, "get_traces")
    agent.step(["ctx"], reward=1.0, dt=1.0)
    assert len(agent._pending_slow_affect) == 1


@pytest.mark.parametrize("name", ["get_value", "_get_value"])
def test_sleep_does_not_learn_a_value_without_a_prediction_error(production, monkeypatch, name):
    """The prediction error was the bare reward when the values could not be read."""
    agent = _lived()
    before = dict(agent.value_layer.values)
    _break(monkeypatch, agent.value_layer, name)
    agent.sleep(cycles=1)
    assert dict(agent.value_layer.values) == before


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


def test_a_strategy_with_unreadable_drives_is_not_given_guessed_ones(production, monkeypatch, caplog):
    agent = _agent()
    agent.selector.set_action_metadata("a", {"predicted_effect": {"drives": {"hunger": "?"}}})
    agent.selector.set_action_metadata("b", {"predicted_effect": {"drives": {"hunger": -0.5}}})
    seen = {}
    monkeypatch.setattr(
        agent.external_interaction_layer, "apply_learning_hooks", lambda **kwargs: seen.update(kwargs) or {}
    )
    agent._apply_external_feedback_learning_now(Feedback(reward=1.0))
    assert _reported_places(caplog) == ["Sleep strategy coupling"]
    assert seen["strategy_drive_coupling"] == {"a": {}, "b": {"hunger": 0.5}}


def test_an_outcome_that_was_stored_in_part_stays_open(production, monkeypatch):
    """The episode counted as learned, so the same rating later was a no-op."""
    agent = _agent_after_unknown_outcome()
    episode = agent.hippocampus.experiences[-1]
    with monkeypatch.context() as broken:
        broken.setattr(agent.labile, "apply_outcome", lambda **kwargs: {"q_delta": "?"})
        assert agent.apply_feedback_to_last_experience(2)["updated"] is False
    assert episode.td_outcome_committed is False
    assert agent.apply_feedback_to_last_experience(2)["td_error"] != 0.0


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


def test_a_reward_that_is_not_a_number_is_a_failed_one(production, caplog):
    assert _tick(lambda: "much") == ["not given"]
    assert _reported_places(caplog) == ["Swarm reward"]


def test_a_reward_function_can_say_that_the_outcome_is_unknown(caplog):
    """``None`` was turned into a known outcome of 0. It is no error."""
    assert _tick(lambda: None) == ["not given"]
    assert _reported_places(caplog) == []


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
