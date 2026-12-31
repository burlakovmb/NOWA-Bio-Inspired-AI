"""Issue #15: an error inside a choice, planning, affect or the autonomous life is reported, not hidden.

The learning steps are in ``test_issue_15_learning_errors.py``. Here the lost part is an input of a decision. With
``NOWA_STRICT_ERRORS=1`` the error comes through. Without it the agent decides without the lost input, and the input
is not replaced with a signal nobody sent: no fearless choice, no certainty, no expected relief.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import agent as agent_module
import error_guard
import hippocampal_imagine_engine
from affective_space import AffectiveSpace
from agent import Agent
from autonomous_organism import AXES
from basal_ganglia import NO_ACTION
from cortex import CortexMemory
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from prediction_layer import PredictionLayer
from selector import ActionSelector
from sleep import SleepManager


@pytest.fixture
def production(monkeypatch):
    """The mode of a live host: errors are logged and the agent goes on."""
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())


def _lived():
    hippocampus, cortex, intents = NOWAHippocampus(max_experiences=64), CortexMemory(), IntentMemory()
    selector = ActionSelector(actions=["a", "b"])
    sleep = SleepManager(hippocampus, cortex, intents)
    agent = Agent(
        hippocampus, cortex, selector, sleep, intents, prediction_layer=PredictionLayer(), rng_seed=1
    )
    for reward in (1.0, -1.0, 1.0, 1.0):
        agent.step(["ctx"], reward=reward, dt=1.0)
    agent.init_autonomous_runtime()
    agent.sleep(cycles=1)
    agent.step(["ctx"], reward=1.0, dt=1.0)
    return agent


def _broken(*args, **kwargs):
    raise RuntimeError("inside")


class Unreadable:
    __float__ = _broken


def _break(monkeypatch, agent, path):
    owner = agent
    *owners, name = path.split(".")
    for step in owners:
        owner = getattr(owner, step)
    monkeypatch.setattr(owner, name, _broken)


def _reported_places(caplog):
    return [record.getMessage().split(" failed")[0] for record in caplog.records if record.name == "nowa.errors"]


def _decide(agent):
    return agent.step(["ctx"], dt=1.0, decision_only=True)


def _plan(agent):
    return agent._apply_deliberative_planning(
        pressure_vector={"a": 0.1, "b": 0.1}, context_events=["ctx"], intensity=1.0, novelty=0.0, conflict=0.0
    )


def _deliberate(agent):
    agent.decision_arbitrator.arbitrate = lambda **kwargs: {"decision_mode": "DELIBERATIVE"}
    return _decide(agent)


def _organs(agent):
    agent.organ_risks = {"a": "irreversible"}
    return agent._modulate_pressures_for_organs({"a": 1.0})


def _without_affective_space(agent):
    agent.affective_space = None
    return agent._compute_affective_space_modifier()


def _stress(monkeypatch, agent):
    agent.affective_space.axes["stress"] = Unreadable()


def _similarity(module):
    return lambda monkeypatch, agent: monkeypatch.setattr(module, "state_similarity", _broken)


def _module_class(name):
    return lambda monkeypatch, agent: monkeypatch.setattr(agent_module, name, _broken)


def _uncertain_episodes(monkeypatch, agent):
    for episode in agent.hippocampus.experiences:
        episode.expectation_confidence_score, episode.expected_reward_var = 0.0, Unreadable()


def _uncertain_value(monkeypatch, agent):
    for episode in agent.hippocampus.experiences:
        episode.expectation_confidence_score, episode.expected_reward_var = 0.0, 1.0
    agent.value_layer.last_confidence_score, agent.value_layer.last_expected_reward_var = 0.0, Unreadable()


def _strategy_weight(monkeypatch, agent):
    agent.selector.action_metadata["b"]["strategy_weight"] = Unreadable()


def _replay_causality(monkeypatch, agent):
    agent.sleep_manager.last_sleep_replay_stats = {"replay_causality_mean": Unreadable()}


def _threat(monkeypatch, agent):
    agent.affective_space.axes["stress"] = 0.0
    agent.affect_state = SimpleNamespace(threat=Unreadable())


UNREADABLE_EPISODE = SimpleNamespace(path=SimpleNamespace(signature=_broken))
IMAGINED = {"active_drive": "curiosity"}


def _loop(agent):
    return agent.autonomous_runtime.internal_loop


def _cognitive_core(**methods):
    return lambda monkeypatch, agent: setattr(_loop(agent), "cognitive_core", SimpleNamespace(**methods))


def _organism(part, **methods):
    return lambda monkeypatch, agent: setattr(agent.autonomous_runtime, part, SimpleNamespace(**methods))


# place: what breaks (a path from the agent, or a function), and the call that meets it
PARTS = {
    "Choice recalled affect": ("affective_space.constrained_recall_from_experiences", _decide),
    "Choice regulation": ("emotional_regulation.snapshot", _decide),
    "Choice novelty sensitivity": ("hippocampus.set_novelty_sensitivity_scale", _decide),
    "Choice sequence bias": ("sleep_manager.chain_memory.match_bias", _decide),
    "Choice prediction": ("prediction_layer.predict", _decide),
    "Prediction neuromodulators": ("neuromodulators.snapshot", _decide),
    "Choice last prediction error": ("value_layer.snapshot", _decide),
    "Choice stress": (_stress, lambda agent: agent.choose_action_via_basal_ganglia(["a", "b"])),
    "Choice threat": (_threat, lambda agent: agent._compute_bg_aversive_signal()),
    "Choice exploration coupling": ("value_layer.compute_exploration_coupling", _decide),
    "Choice conflict monitoring": ("conflict_arbitration.arbitrate", _decide),
    "Choice expected reward": ("value_layer.snapshot", _decide),
    "Choice action stability": ("selector.get_action_metadata", _decide),
    "Choice replay causality": (_replay_causality, _decide),
    "Choice arbitration": ("decision_arbitrator.arbitrate", _decide),
    "Choice planning": ("_apply_deliberative_planning", _deliberate),
    "Choice pattern completion": (
        "hippocampus.recall_signature",
        lambda agent: agent._estimate_pattern_completion_confidence(["new"], []),
    ),
    "Choice selector pressures": ("selector.compute_pressures", _decide),
    "Choice predicted pressure": (
        None,
        lambda agent: agent.selector.compute_pressures([], [], prediction_pressure={"a": Unreadable()}),
    ),
    "Choice strategy weights": (_strategy_weight, _decide),
    "Choice affective weights": ("affective_space.rank_weights", _decide),
    "Choice recalled emotion": (
        "affective_space.recall_trace",
        lambda agent: agent._recall_impulses_from_experiences(agent.hippocampus.experiences),
    ),
    "Choice organ weights": ("affective_space.rank_weights", _organs),
    "Choice direct regulation": (
        "emotional_regulation.snapshot",
        lambda agent: agent.choose_action_via_basal_ganglia(["a", "b"]),
    ),
    "Choice affect modifier": ("affective_space.decision_bias", _decide),
    "Choice legacy affect modifier": ("affect_state.get_action_pressure_modifier", _without_affective_space),
    "Planning episode action": (None, lambda agent: agent._extract_action_id_from_experience(UNREADABLE_EPISODE)),
    "Planning remembered reward": (
        _similarity(agent_module),
        lambda agent: agent._estimate_action_reward_from_memory("a", {}, agent.hippocampus.experiences),
    ),
    "Planning similar episodes": (_similarity(agent_module), _plan),
    "Planning episode certainty": (_uncertain_episodes, _plan),
    "Planning certainty": (_uncertain_value, _plan),
    "Planning cost": ("affective_space.rank_weights", _plan),
    "Imagined state value": ("value_layer.get_value", _plan),
    "Imagined state similarity": (_similarity(hippocampal_imagine_engine), _plan),
    "Imagined episode action": (
        None,
        lambda agent: hippocampal_imagine_engine.HippocampalImagineEngine()._extract_action_id(UNREADABLE_EPISODE),
    ),
    "Imagined state key": ("value_layer.encoder.encode", _plan),
    "Autonomy internal loop": (
        _module_class("_InternalSimulationLoop"),
        lambda agent: agent.init_autonomous_runtime(force_recreate=True),
    ),
    "Autonomy wiring": (
        "external_scheduler.set_simulation_callback",
        lambda agent: agent.init_autonomous_runtime(force_recreate=True),
    ),
    "Autonomy runtime": (
        _module_class("_AutonomousOrganismAgent"),
        lambda agent: agent.init_autonomous_runtime(force_recreate=True),
    ),
    "Autonomy wakefulness": ("wakefulness.update_waking", lambda agent: agent.autonomous_tick(1.0)),
    "Autonomy tick": ("autonomous_runtime.organism_step", lambda agent: agent.autonomous_tick(1.0)),
    "Organism recall": ("hippocampus.recall_by_drive", lambda agent: _loop(agent)._recall("curiosity")),
    "Organism imagined affect": ("affective_space.snapshot", lambda agent: _loop(agent)._read_affect_snapshot()),
    "Organism hypotheses": (
        _cognitive_core(generate_hypotheses=_broken),
        lambda agent: _loop(agent)._generate_hypotheses("curiosity", []),
    ),
    "Organism habits": (
        "autonomous_runtime.internal_loop.habit_strength_provider",
        lambda agent: _loop(agent)._read_habit_strengths(["a"]),
    ),
    "Organism gate": ("basal_ganglia.process", lambda agent: _loop(agent)._propose_action(IMAGINED)),
    "Organism imagined pressures": (
        "selector.compute_pressures",
        lambda agent: _loop(agent)._propose_action(IMAGINED),
    ),
    "Organism proposal": (_cognitive_core(propose=_broken), lambda agent: _loop(agent)._propose_action(IMAGINED)),
    "Organism imagined choice": (
        _cognitive_core(choose=_broken),
        lambda agent: _loop(agent)._propose_action(IMAGINED),
    ),
    "Organism expected effect": (
        "selector.get_action_effect",
        lambda agent: _loop(agent)._get_action_effect("a", "curiosity"),
    ),
    "Organism affect": ("affective_space.snapshot", lambda agent: agent.autonomous_tick(1.0)),
    "Organism affect step": (
        "affective_space.step",
        lambda agent: agent.autonomous_runtime.update_affect(1e6),
    ),
    "Organism memory decay": (
        _organism("memory_system", decay=_broken),
        lambda agent: agent.autonomous_runtime.update_memory_decay(1.0),
    ),
    "Organism baseline": (
        _organism("cognitive_core", update_baseline=_broken),
        lambda agent: agent.autonomous_runtime.update_baseline(1.0),
    ),
    "Organism speech relevance": (
        _organism("decision_engine", speech_relevance=_broken),
        lambda agent: agent.autonomous_runtime._speech_relevance("curiosity", {}),
    ),
    "Organism speech": (
        _organism("decision_engine", speak=_broken),
        lambda agent: agent.autonomous_runtime._speak("curiosity", {}),
    ),
}


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place", PARTS)
def test_a_lost_part_of_a_decision(monkeypatch, caplog, place, strict):
    breaks, call = PARTS[place]
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    agent = _lived()
    if callable(breaks):
        breaks(monkeypatch, agent)
    elif breaks:
        _break(monkeypatch, agent, breaks)
    if strict:
        with pytest.raises(RuntimeError, match="inside"):
            call(agent)
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    call(agent)
    assert place in _reported_places(caplog)


# --- what the agent goes on with


def _spy(monkeypatch, owner, name):
    """Keep the arguments of every call and pass it on."""
    calls, original = [], getattr(owner, name)

    def spy(*args, **kwargs):
        calls.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, name, spy)
    return calls


REST = AffectiveSpace().rank_weights()

# place: what breaks, and the answer that has the same meaning: at rest, or no signal
SAME_AS = {
    "Choice regulation": {"emotional_regulation.snapshot": {}},
    "Choice sequence bias": {"sleep_manager.chain_memory.match_bias": {}},
    "Choice prediction": {"prediction_layer.predict": {}},
    "Prediction neuromodulators": {"neuromodulators.snapshot": {}},
    "Choice last prediction error": {"value_layer.snapshot": {}},
    "Choice exploration coupling": {"value_layer.compute_exploration_coupling": 0.0},
    "Choice affective weights": {"affective_space.rank_weights": REST, "affective_space.decision_bias": {}},
    "Choice recalled emotion": {"affective_space.recall_trace": None},
    "Imagined state value": {"value_layer.get_value": 0.0},
    "Planning cost": {"affective_space.rank_weights": {"cost_aversion": 0.0}},
}


@pytest.mark.parametrize("place", SAME_AS)
def test_a_lost_input_is_the_same_as_no_signal(production, monkeypatch, place):
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    broken, silent = _lived(), _lived()
    heard = []
    for agent in (broken, silent):
        for path, answer in SAME_AS[place].items():
            *owners, name = path.split(".")
            owner = agent
            for step in owners:
                owner = getattr(owner, step)
            monkeypatch.setattr(owner, name, _broken if agent is broken else lambda *a, answer=answer, **k: answer)
        if place.startswith("Choice") or place.startswith("Prediction"):
            gate = _spy(monkeypatch, agent.basal_ganglia, "process")
            arbitration = _spy(monkeypatch, agent.decision_arbitrator, "arbitrate")
            _decide(agent)
            assert gate and arbitration
            heard.append((gate, arbitration))
        else:
            heard.append(_plan(agent))
    assert heard[0] == heard[1]


# place: what the call of PARTS gives back
GIVES = {
    "Choice threat": 0.0,
    "Choice pattern completion": 0.0,
    "Choice recalled emotion": [],
    "Planning remembered reward": (0.0, 0.0),
    "Organism recall": [],
    "Organism hypotheses": [],
    "Organism habits": {},
    "Organism imagined affect": {"axes": dict.fromkeys(AXES, 0.0)},
    "Organism speech": "[speech:curiosity]",
}


@pytest.mark.parametrize("place", GIVES)
def test_a_lost_part_gives_nothing(production, monkeypatch, place):
    breaks, call = PARTS[place]
    agent = _lived()
    if callable(breaks):
        breaks(monkeypatch, agent)
    else:
        _break(monkeypatch, agent, breaks)
    assert call(agent) == GIVES[place]


def test_a_lost_part_leaves_what_is_known(production, monkeypatch):
    agent = _lived()
    agent.affect_state.threat = 0.4
    agent.affective_space.axes["stress"] = Unreadable()
    assert agent._compute_bg_aversive_signal() == 0.4

    organism = agent.autonomous_runtime
    organism.decision_engine = SimpleNamespace(speech_relevance=_broken)
    assert organism._speech_relevance("curiosity", {"relevance_score": 0.3}) == 0.3

    _break(monkeypatch, agent, "value_layer.encoder.encode")
    state = {"context_signature": "ctx", "action": "a", "consequence": "won"}
    engine = hippocampal_imagine_engine.HippocampalImagineEngine()
    assert engine._state_signature(state, agent.value_layer) == "ctx|a|won"

    legacy = agent.affect_state.get_action_pressure_modifier()
    _break(monkeypatch, agent, "affective_space.decision_bias")
    assert agent._compute_affective_space_modifier() == legacy != 1.0
    _break(monkeypatch, agent, "affect_state.get_action_pressure_modifier")
    assert agent._compute_affective_space_modifier() == 1.0


def test_an_unreadable_affect_leaves_the_caution_of_an_affect_at_rest(production, monkeypatch):
    """The caution was 0: an agent that lost its affect was fearless."""
    rest = AffectiveSpace().rank_weights()
    agent = _lived()
    agent.organ_risks = {"a": "irreversible"}
    _break(monkeypatch, agent, "affective_space.rank_weights")
    calls = _spy(monkeypatch, agent.basal_ganglia, "process")
    agent.choose_action_via_basal_ganglia(["a", "b"], pfc_pressure={"a": 1.0})
    assert calls[0]["caution"] == rest["caution"] > 0.0
    organ = agent._modulate_pressures_for_organs({"a": 1.0})["a"]
    assert organ == pytest.approx((1.0 - 0.5 * rest["caution"]) * (1.0 + 0.2 * rest["novelty_seek"] * 0.0))
    assert agent._organ_novelty("a") == 0.0
    monkeypatch.setattr(agent, "_organ_novelty", lambda action: 1.0)
    organ = agent._modulate_pressures_for_organs({"a": 1.0})["a"]
    assert organ == pytest.approx((1.0 - 0.5 * rest["caution"]) * (1.0 + 0.2 * rest["novelty_seek"]))
    assert agent_module._RESTING_RANK_WEIGHTS == {name: rest[name] for name in ("caution", "novelty_seek")}


def test_a_failed_conflict_monitor_does_not_hide_the_stress(production, monkeypatch):
    """The stress was read in the middle of the same block. An earlier error made the agent look calm."""
    agent = _lived()
    agent.affective_space.axes["stress"] = 0.8
    _break(monkeypatch, agent, "_compute_policy_metrics_from_pressure")
    calls = _spy(monkeypatch, agent.decision_arbitrator, "arbitrate")
    _decide(agent)
    assert calls[0]["stress_level"] == agent._compute_bg_aversive_signal() > 0.5
    assert agent._last_conflict_arbitration_output == {}


def test_a_conflict_signal_that_was_read_in_part_is_not_used(production, monkeypatch):
    agent = _lived()
    answer = {"conflict_level": 0.9, "threshold_delta": Unreadable()}
    monkeypatch.setattr(agent.conflict_arbitration, "arbitrate", lambda **kwargs: answer)
    _decide(agent)
    assert agent._last_conflict_arbitration_output == {}


def test_a_failed_arbitration_leaves_the_habits_and_the_last_uncertainty(production, monkeypatch):
    """The uncertainty was 0 and the reliability 1: an agent sure of a choice it had not weighed."""
    agent = _lived()
    agent._last_decision_arbitration_output.update(
        global_uncertainty=0.4, global_uncertainty_raw=0.5, uncertainty_ema=0.3, policy_reliability=0.2
    )
    _break(monkeypatch, agent, "decision_arbitrator.arbitrate")
    _decide(agent)
    output = agent._last_decision_arbitration_output
    assert output["decision_mode"] == "HABITUAL"
    assert output["global_uncertainty"] == 0.4
    assert output["global_uncertainty_raw"] == 0.5
    assert output["uncertainty_ema"] == 0.3
    assert output["policy_reliability"] == 0.2


def test_action_stability_that_was_read_in_part_is_not_used(production, monkeypatch):
    agent = _lived()
    known = {"consolidated": True, "stability_score": 0.9}
    monkeypatch.setattr(agent.selector, "get_action_metadata", lambda action: known if action == "a" else _broken())
    calls = _spy(monkeypatch, agent.decision_arbitrator, "arbitrate")
    _decide(agent)
    assert calls[0]["action_stability_mean"] is None


@pytest.mark.parametrize("lost", ["Choice action stability", "Choice replay causality"])
def test_a_policy_of_unknown_reliability_is_not_fully_reliable(production, monkeypatch, lost):
    """The arbitration took the lost number for "nothing learned yet" and answered 1."""
    agent = _lived()
    agent._last_decision_arbitration_output["policy_reliability"] = 0.1
    breaks, call = PARTS[lost]
    if callable(breaks):
        breaks(monkeypatch, agent)
    else:
        _break(monkeypatch, agent, breaks)
    call(agent)
    assert agent._last_decision_arbitration_output["policy_reliability"] == 0.1
    assert agent._last_decision_arbitration_output["decision_mode"] == "DELIBERATIVE"
    assert agent.decision_arbitrator._last_decision_mode == "DELIBERATIVE"
    agent._last_decision_arbitration_output["policy_reliability"] = 0.9
    call(agent)
    assert agent._last_decision_arbitration_output["decision_mode"] == "HABITUAL"
    assert agent.decision_arbitrator._last_decision_mode == "HABITUAL"


def test_an_arbitration_that_is_off_leaves_the_habits_when_the_reliability_is_lost(production, monkeypatch):
    agent = _lived()
    agent.decision_arbitrator.enabled = False
    agent._last_decision_arbitration_output["policy_reliability"] = 0.1
    _break(monkeypatch, agent, "selector.get_action_metadata")
    _decide(agent)
    assert agent._last_decision_arbitration_output["decision_mode"] == "HABITUAL"
    assert agent._last_decision_arbitration_output["policy_reliability"] == 1.0


def _habitual(agent):
    """Keep a selector-error check on the habitual path.

    An untested policy now deliberates, and deliberation changes the pressures
    after the lost selector signal. These checks are about that lost signal.
    """
    agent.decision_arbitrator.arbitrate = lambda **kwargs: {
        "decision_mode": "HABITUAL",
        "global_uncertainty": 0.0,
        "global_uncertainty_raw": 0.0,
        "uncertainty_ema": 0.0,
        "policy_temperature": 0.6,
        "policy_reliability": 1.0,
        "effective_threshold": 0.55,
        "normalized_td_variance": 0.0,
    }
    return agent


def test_a_failed_selector_gives_no_action_a_pressure(production, monkeypatch):
    """``choose`` was asked instead, and its answer got the full pressure of 1.

    The optimistic prior of a new context is not for a lost signal either.
    """
    agent = _habitual(_lived())
    monkeypatch.setattr(agent.selector, "compute_pressures", _broken)
    monkeypatch.setattr(agent.selector, "choose", lambda *args, **kwargs: "a")
    calls = _spy(monkeypatch, agent.basal_ganglia, "process")
    _decide(agent)
    # What is left is the learned value of each action. The prior is above 0.1.
    assert set(calls[0]["pressure_vector"]) == {"a", "b"}
    assert max(map(abs, calls[0]["pressure_vector"].values())) < 0.01


def test_a_new_context_still_gets_its_prior(monkeypatch):
    agent = _habitual(_lived())
    monkeypatch.setattr(agent.selector, "compute_pressures", lambda *args, **kwargs: {"a": 0.0, "b": 0.0})
    calls = _spy(monkeypatch, agent.basal_ganglia, "process")
    _decide(agent)
    assert min(calls[0]["pressure_vector"].values()) > 0.1


@pytest.mark.parametrize("breaks", ["predictions", "strategies"])
def test_a_bias_of_the_selector_is_added_for_every_action_or_for_none(production, breaks):
    """The actions before the unreadable number got it, the ones after it did not."""
    selector = ActionSelector(actions=["a", "b"])
    plain = selector.compute_pressures([], [], intent_pressure={"a": 0.3})
    healthy = selector.compute_pressures([], [], intent_pressure={"a": 0.3}, prediction_pressure={"a": 0.5, "b": 0.2})
    assert healthy["a"] > plain["a"] and healthy["b"] > plain["b"]
    predictions = {"a": 0.5, "b": Unreadable()} if breaks == "predictions" else None
    if breaks == "strategies":
        selector.action_metadata["a"]["strategy_weight"] = 0.9
        selector.action_metadata["b"]["strategy_weight"] = Unreadable()
    assert selector.compute_pressures([], [], intent_pressure={"a": 0.3}, prediction_pressure=predictions) == plain


def _values(monkeypatch, agent, known):
    """The learned value of each action in ``known``. The value of any other action cannot be read."""
    monkeypatch.setattr(agent, "effective_action_value", lambda snapshot, action=None: known[action])


@pytest.mark.parametrize(
    "known, stands_for", [({"b": -0.5, "c": -0.2}, -0.5), ({"b": 0.5, "c": 0.2}, 0.0), ({"b": 0.5, "c": -0.2}, -0.2)]
)
def test_an_unread_value_is_not_better_than_a_known_one(production, monkeypatch, known, stands_for):
    """It was 0, which beats every action that is known to be bad."""
    agent = _lived()
    pressures = dict.fromkeys("abc", 0.1)
    _values(monkeypatch, agent, known)
    lost = agent._blend_learned_action_values(pressures, ["ctx"], 1.0, 0.0, 0.0)
    _values(monkeypatch, agent, dict(known, a=stands_for))
    assert lost == agent._blend_learned_action_values(pressures, ["ctx"], 1.0, 0.0, 0.0) != pressures


@pytest.mark.parametrize("known", [{}, {"b": 0.0}])
def test_without_a_known_value_the_pressures_decide(production, monkeypatch, known):
    agent = _lived()
    _values(monkeypatch, agent, known)
    assert agent._blend_learned_action_values({"a": 0.1, "b": 0.2}, ["ctx"], 1.0, 0.0, 0.0) == {"a": 0.1, "b": 0.2}


def test_a_plan_without_the_learned_value_counts_on_what_it_remembers(production, monkeypatch):
    """The value was 0, and a plan takes the better of the two: a bad memory did not count."""
    agent = _lived()
    # Sleep rescoring can lower confidence on this short alternating life.
    # The unread-value check needs the episodes planning is willing to use.
    for episode in agent.hippocampus.experiences:
        episode.expectation_confidence_score = max(
            0.42, float(getattr(episode, "expectation_confidence_score", 0.0) or 0.0)
        )
    monkeypatch.setattr(agent, "_estimate_action_reward_from_memory", lambda **memory: (0.0, 1.0))
    monkeypatch.setattr(agent, "_estimate_rollout_value", lambda **path: -0.4)
    agent.imagination_enabled = False
    plans = []
    for known in ({"b": -0.9}, {"a": -0.9, "b": -0.9}, {"a": 0.0, "b": -0.9}):
        _values(monkeypatch, agent, known)
        plans.append(_plan(agent)[0])
    assert plans[0] == plans[1] != plans[2]


def test_a_failed_recall_leaves_no_older_emotion_for_the_commit(production, monkeypatch):
    agent = _lived()
    agent._pending_recall_impulses = ["of an earlier step"]
    _break(monkeypatch, agent, "affective_space.constrained_recall_from_experiences")
    _decide(agent)
    assert agent._pending_recall_impulses == []


def test_failed_planning_leaves_the_pressures_of_the_habits(production, monkeypatch):
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    agent, habitual = _lived(), _lived()
    _break(monkeypatch, agent, "_apply_deliberative_planning")
    seen, expected = (_spy(monkeypatch, one.basal_ganglia, "process") for one in (agent, habitual))
    _deliberate(agent)
    habitual.deliberative_planning_enabled = False
    _deliberate(habitual)
    assert seen[0]["pressure_vector"] == expected[0]["pressure_vector"]
    assert agent._last_decision_arbitration_output["planning_bias_applied"] is False


def test_the_cost_in_planning_is_read_once_for_all_actions(monkeypatch):
    """It was read for every action, so an error in the middle made one of them cheaper."""
    agent = _lived()
    reads = _spy(monkeypatch, agent.affective_space, "rank_weights")
    assert _plan(agent)[1]["supported_actions"] == 2
    assert len(reads) == 1


def test_an_episode_that_cannot_be_compared_takes_no_part_in_planning(production, monkeypatch):
    """It counted as an episode of similarity 0, which passes a threshold of 0."""
    agent = _lived()
    agent.planning_similarity_threshold = 0.0
    episodes = agent.hippocampus.experiences
    assert agent._filter_similar_action_experiences({}, episodes) == episodes
    monkeypatch.setattr(agent_module, "state_similarity", _broken)
    assert agent._filter_similar_action_experiences({}, episodes) == []


@pytest.mark.parametrize("breaks", [_uncertain_episodes, _uncertain_value])
def test_an_unknown_certainty_is_not_certainty(production, monkeypatch, breaks):
    """The certainty was 1, and the plan changed the pressures."""
    agent = _lived()
    assert _plan(agent)[0] != {"a": 0.1, "b": 0.1}
    breaks(monkeypatch, agent)
    assert _plan(agent)[0] == {"a": 0.1, "b": 0.1}


def test_an_episode_that_cannot_be_read_takes_no_part_in_imagination(production, monkeypatch):
    """It counted for every action, and an episode that was not compared passed a threshold of 0."""
    agent = _lived()
    engine = hippocampal_imagine_engine.HippocampalImagineEngine(similarity_threshold=0.0)
    episode = agent.hippocampus.experiences[0]

    def candidates(one):
        return engine._select_candidates(
            current_state=episode.value_state_snapshot, experiences=[one], value_layer=None, action_id="a"
        )

    unread = SimpleNamespace(path=UNREADABLE_EPISODE.path, value_state_snapshot=episode.value_state_snapshot)
    known = SimpleNamespace(replay_action_id="a", reward=1.0, value_state_snapshot=episode.value_state_snapshot)
    unread.reward = 5.0
    for one, value in ((known, 1.0), (unread, 0.0)):
        assert agent._estimate_rollout_value("a", [one], depth=1, gamma=0.9, trajectory_step_index={}) == value
    assert candidates(known) == [known]
    assert candidates(unread) == []
    monkeypatch.setattr(hippocampal_imagine_engine, "state_similarity", _broken)
    assert candidates(known) == []


@pytest.mark.parametrize(
    "scores_of_a, reward_of_b, order",
    [([1.0, None], 0.0, ["a", "b"]), ([None, None], -6.0, ["b", "a"])],
    ids=["one lost", "both lost"],
)
def test_an_episode_lost_while_the_actions_are_ranked(production, monkeypatch, scores_of_a, reward_of_b, order):
    """One of two leaves the action where it was. With both lost it is an action without episodes."""
    episodes = [
        SimpleNamespace(replay_action_id=name, reward=reward, value_state_snapshot={"action": name})
        for name, reward in (("a", 0.0), ("a", 0.0), ("b", reward_of_b))
    ]
    answers = iter([1.0, 1.0, *scores_of_a, 0.7, 0.7])  # two for "a" in the selection, two in its score, then "b"

    def similarity(*args, **kwargs):
        answer = next(answers)
        return _broken() if answer is None else answer

    monkeypatch.setattr(hippocampal_imagine_engine, "state_similarity", similarity)
    ranked = hippocampal_imagine_engine.HippocampalImagineEngine()._top_k_actions(
        start_state={}, candidate_actions=["a", "b"], experiences=episodes, k=2, temperature=0.0, value_layer=None
    )
    assert ranked == order


@pytest.mark.parametrize("owner", ["affective_space", "affect_state"])
def test_the_temporal_levels_take_a_whole_step_or_nothing(production, monkeypatch, caplog, owner):
    agent = _lived()
    logged = []
    monkeypatch.setattr(agent.temporal, "log", logged.append)
    _break(monkeypatch, agent, f"{owner}.snapshot")
    agent.step(["ctx"], reward=1.0, dt=1.0)
    assert logged == []
    assert "Agent temporal levels" in _reported_places(caplog)


def test_an_unknown_effect_after_an_error_relieves_no_drive(production, monkeypatch):
    """The imagined action counted as one that relieves the active drive."""
    agent = _lived()
    _break(monkeypatch, agent, "selector.get_action_effect")
    effect = _loop(agent)._get_action_effect("a", "curiosity")
    assert effect == {"axes": {}, "drives": {"curiosity": 0.0}, "active_drive_delta": 0.0}


def test_a_failed_gate_opens_for_no_imagined_action(production, monkeypatch):
    """The imagined choice went around the basal ganglia to the strongest pressure."""
    agent = _lived()
    _break(monkeypatch, agent, "basal_ganglia.process")
    assert _loop(agent)._propose_action(IMAGINED) == NO_ACTION


@pytest.mark.parametrize("breaks", ["compute_pressures", "propose", "choose"])
def test_a_failed_imagined_choice_is_no_action(production, breaks):
    """The next way to an action was tried, down to the hypothesis itself, and it went past the gate."""
    loop = _loop(_lived())
    core = {"propose": lambda state: "a", "choose": lambda *args, **kwargs: "a"}
    if breaks == "choose":
        del core["propose"]
    loop.cognitive_core = SimpleNamespace(**{**core, breaks: _broken})
    assert loop._propose_action(IMAGINED, hypothesis="b") == NO_ACTION


# --- the call is made once, as in test_issue_15_no_typeerror_retry.py


def test_a_selector_with_shorter_signatures_is_asked(caplog):
    """The keywords it does not take ended in a TypeError, and its pressures were never used."""
    asked = []

    class Short:
        actions = ["a", "b"]

        def compute_pressures(self, experiences, patterns, intent_pressure=None):
            asked.append("compute_pressures")
            return {"a": 0.9, "b": 0.0}

    class Oldest:
        actions = ["a", "b"]

        def choose(self, experiences, patterns):
            asked.append("choose")
            return "a"

    for selector, question in ((Short(), "compute_pressures"), (Oldest(), "choose")):
        agent = _lived()
        agent.selector = _loop(agent).cognitive_core = selector
        asked.clear()
        _decide(agent)
        _loop(agent)._propose_action(IMAGINED)
        assert asked == [question, question]
    assert _reported_places(caplog) == []


def test_a_type_error_inside_the_recall_is_not_a_short_signature(production, caplog):
    calls = []

    class Memory:
        def recall(self, active_drive, limit=6):
            calls.append((active_drive, limit))
            raise TypeError("inside")

    loop = _loop(_lived())
    loop.memory_system = Memory()
    assert loop._recall("curiosity") == []
    assert calls == [("curiosity", loop.max_active_memory_recalls)]
    assert _reported_places(caplog) == ["Organism recall"]

    loop.memory_system = SimpleNamespace(recall=lambda limit: ["memory"] * limit)
    assert loop._recall("curiosity") == ["memory"] * loop.max_active_memory_recalls


def test_a_type_error_inside_the_evaluator_is_not_a_short_signature():
    calls, failures = [], []

    class Engine:
        def evaluate_internal(self, hypothetical_state, active_drive=None, hypotheses=(), recalls=()):
            calls.append(active_drive)
            raise TypeError("inside")

    loop = _loop(_lived())
    loop.failure_logger = lambda mode, details: failures.append((mode, details))
    loop.decision_engine = Engine()
    loop._evaluate_hypothetical_state(dict(IMAGINED), "a", None, [])
    assert calls == [None]
    assert failures == [("internal_decision_eval_failed", {"reason": "exception", "error": "inside"})]

    loop.decision_engine = SimpleNamespace(
        evaluate_internal=lambda active_drive, hypotheses, recalls, hypothetical_state: {"best_action": active_drive}
    )
    assert loop._evaluate_hypothetical_state(dict(IMAGINED), "a", None, [])[1]["best_action"] == "curiosity"


def test_a_life_without_errors_reports_nothing(production, caplog):
    agent = _lived()
    for _ in range(3):
        _decide(agent)
        agent.autonomous_tick(1.0)
        _deliberate(agent)
        agent.step(["ctx"], reward=1.0, dt=1.0)
    agent.choose_action_via_basal_ganglia(["a", "b"])
    agent.sleep(cycles=1)
    assert _reported_places(caplog) == []
