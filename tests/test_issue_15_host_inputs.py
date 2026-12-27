"""Issue #15: a number of the host that is not finite is no signal, not the strongest one.

``max(0.0, min(1.0, nan))`` is ``1.0``, so a sensor that sent NaN gave the agent the largest novelty, conflict or
joy, and nothing raised. With ``NOWA_STRICT_ERRORS=1`` such an input raises. Without it the agent lives on as if the
signal had not come: NaN equals the neutral value of the input, an infinite number equals the end of its range.
"""

from __future__ import annotations

import asyncio
import logging
import math
import numbers
import random
import time
from types import SimpleNamespace

import pytest

import error_guard
from affective_space import EmotionalImpulse, EmotionalTrace
from agent import Agent
from basal_ganglia import ActionChannel, BasalGangliaGate
from cortex import CortexMemory
from experience import Event, EventType, Path
from external_interaction_layer import AsyncInteractionScheduler, ExternalInteractionLayer, Feedback, Hypothesis, Observation
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from learning_guard import learning_allowed
from neuromodulators import NeuromodulatorState
from prediction_layer import PredictionLayer
from selector import ActionSelector
from sleep import SleepManager
from wakefulness import WakefulnessState

NAN, INF = math.nan, math.inf
USUAL_NIGHT = 1800.0  # one cycle


@pytest.fixture
def production(monkeypatch):
    """The mode of a live host: the input is logged and the agent goes on."""
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())


@pytest.fixture
def clock(monkeypatch):
    """The wall clock stands, so two agents with the same inputs have the same state."""
    monkeypatch.setattr(time, "time", lambda: 1000.0)


def _lived():
    hippocampus, cortex, intents = NOWAHippocampus(max_experiences=64), CortexMemory(), IntentMemory()
    sleep = SleepManager(hippocampus, cortex, intents)
    agent = Agent(
        hippocampus, cortex, ActionSelector(actions=["a", "b"]), sleep, intents,
        prediction_layer=PredictionLayer(), rng_seed=1,
    )
    for reward in (1.0, -1.0, 1.0, 1.0):
        agent.step(["ctx"], reward=reward, dt=1.0)
    agent.init_autonomous_runtime()
    agent.autonomous_runtime.internal_loop.affective_core.rng.seed(1)
    agent.set_wakefulness(0.3)
    return agent


# Ids of episodes are random, and dataclasses take these time stamps from the wall clock.
_NOT_COMPARED = ("episode_id", "last_episode_id", "timestamp", "last_update_ts")


def _state(agent):
    """Every value the agent holds, by its path."""
    values, seen, stack = {}, set(), [(agent, "agent")]
    while stack:
        item, path = stack.pop()
        if item is None or isinstance(item, (int, float, str, bytes)):
            values[path] = repr(item)
            continue
        if isinstance(item, random.Random):
            values[path] = str(hash(item.getstate()))
            continue
        if id(item) in seen or callable(item) and not hasattr(item, "__dict__"):
            continue
        seen.add(id(item))
        if isinstance(item, dict):
            stack += [(value, f"{path}[{key}]") for key, value in item.items()]
        elif isinstance(item, (set, frozenset)):
            values[path] = repr(sorted(map(str, item)))
        elif hasattr(item, "__iter__") and hasattr(item, "__len__"):
            stack += [(value, f"{path}[{index}]") for index, value in enumerate(item)]
        else:
            slots = [name for cls in type(item).__mro__ for name in getattr(cls, "__slots__", ())]
            fields = {**{name: getattr(item, name, None) for name in slots}, **getattr(item, "__dict__", {})}
            stack += [
                (value, f"{path}.{name}") for name, value in fields.items()
                if name not in _NOT_COMPARED and not isinstance(value, type)
            ]
    return {path: value for path, value in values.items() if "episode" not in path.rsplit("[", 1)[-1]}


def _not_finite(agent):
    return sorted(path for path, value in _state(agent).items() if value in ("nan", "inf", "-inf"))


def _warnings(caplog):
    return [record.getMessage() for record in caplog.records if record.name == "nowa.errors"]


def _step(name):
    return lambda agent, value: agent.step(["ctx"], **{"reward": 0.5, "dt": 1.0, name: value})


def _commit(name):
    return lambda agent, value: agent.commit_executed_transition(
        "a", context_events=["ctx"], **{"reward": 0.5, "dt": 1.0, name: value}
    )


def _decide(name):
    return lambda agent, value: agent.step(["ctx"], **{"dt": 1.0, "decision_only": True, name: value})


def _signals(name):
    def send(agent, value):
        agent.neuromodulators.update_from_signals(**{"reward": 0.5, "novelty": 0.5, "conflict": 0.2, name: value})
    return send


def _channel(name):
    return lambda agent, value: agent.register_action_channel("new", **{name: value})


# Entry: how it is called, what NaN, inf and -inf mean there, and the place the warning names.
INPUTS = {
    "step intensity": (_step("intensity"), 1.0, 2.0, 0.0, "Step intensity"),
    "step novelty": (_step("novelty"), 0.0, 1.0, 0.0, "Step novelty"),
    "step conflict": (_step("conflict"), 0.0, 1.0, 0.0, "Step conflict"),
    "step time": (_step("dt"), 0.0, 0.0, 0.0, "Host time"),
    "commit intensity": (_commit("intensity"), 1.0, 2.0, 0.0, "Step intensity"),
    "commit novelty": (_commit("novelty"), 0.0, 1.0, 0.0, "Step novelty"),
    "commit conflict": (_commit("conflict"), 0.0, 1.0, 0.0, "Step conflict"),
    "commit time": (_commit("dt"), 0.0, 0.0, 0.0, "Host time"),
    "decision novelty": (_decide("novelty"), 0.0, 1.0, 0.0, "Step novelty"),
    "step affect": (
        lambda agent, value: agent.step(["ctx"], reward=0.5, dt=1.0, affective_inputs={"valence": value}),
        0.0, 1.0, -1.0, "Affect impulse valence",
    ),
    "step bias": (
        lambda agent, value: agent.step(["ctx"], reward=0.5, dt=1.0, physiological_bias={"a": value}),
        0.0, 0.0, 0.0, "Step bias",
    ),
    "choice pressure": (
        lambda agent, value: agent.choose_action_via_basal_ganglia(["a", "b"], pfc_pressure={"a": value}),
        0.0, 0.0, 0.0, "Choice pressure",
    ),
    "channel go": (_channel("go_weight"), 0.5, 1.0, 0.0, "Channel go_weight"),
    "channel nogo": (_channel("nogo_weight"), 0.5, 1.0, 0.0, "Channel nogo_weight"),
    "channel habit": (_channel("habit_strength"), 0.0, 1.0, 0.0, "Channel habit_strength"),
    "sleep duration": (
        lambda agent, value: agent.sleep(cycles=1, sleep_duration_seconds=value),
        USUAL_NIGHT, USUAL_NIGHT, USUAL_NIGHT, "Sleep duration",
    ),
    "wakefulness": (lambda agent, value: agent.set_wakefulness(value), 0.3, 1.0, 0.0, "Wakefulness"),
    "time": (lambda agent, value: agent.advance_time(value), 0.0, 0.0, 0.0, "Host time"),
    "tick time": (
        lambda agent, value: agent.autonomous_tick(value),
        0.0, 0.0, 0.0, "Autonomy tick time",
    ),
    "signal reward": (_signals("reward"), 0.0, 1.0, -1.0, "Neuromodulator reward"),
    "signal novelty": (_signals("novelty"), 0.0, 1.0, 0.0, "Neuromodulator novelty"),
    "signal conflict": (_signals("conflict"), 0.0, 1.0, 0.0, "Neuromodulator conflict"),
    "signal cognitive conflict": (_signals("cognitive_conflict"), 0.0, 1.0, 0.0, "Neuromodulator conflict"),
    "signal affective conflict": (_signals("affective_conflict"), 0.0, 1.0, 0.0, "Neuromodulator conflict"),
    "signal time": (_signals("dt"), 0.0, 0.0, 0.0, "Neuromodulator time"),
    "episode reward": (
        lambda agent, value: agent.hippocampus.store(
            Path().add_event(Event("ctx", event_type=EventType.CONTEXT)), reward=value
        ),
        0.0, 1.0, -1.0, "Episode reward",
    ),
}
CASES = [
    pytest.param(send, value, meaning, place, id=f"{name}-{value}")
    for name, (send, unknown, high, low, place) in INPUTS.items()
    for value, meaning in ((NAN, unknown), (INF, high), (-INF, low))
]


@pytest.mark.parametrize("send, value, meaning, place", CASES)
def test_a_number_that_is_not_finite_raises_in_strict_mode(send, value, meaning, place):
    with pytest.raises(ValueError, match=f"{place} is -?(nan|inf), not a finite number"):
        send(_lived(), value)


@pytest.mark.parametrize("send, value, meaning, place", CASES)
def test_the_agent_lives_on_as_if_the_signal_had_not_come(production, clock, caplog, send, value, meaning, place):
    told, untold = _lived(), _lived()
    send(told, value)
    warnings = _warnings(caplog)
    assert [message.split(" is ")[0] for message in warnings] == [place]
    send(untold, meaning)
    assert _warnings(caplog) == warnings  # the usual value is not reported
    for agent in (told, untold):
        agent.step(["ctx"], reward=0.5, dt=1.0)
        agent.sleep(cycles=1)
    assert _state(told) == _state(untold)
    assert _not_finite(told) == _not_finite(_lived())


@pytest.mark.parametrize("name", INPUTS)
def test_the_warning_comes_once(production, caplog, name):
    send, *_ = INPUTS[name]
    agent = _lived()
    for _ in range(3):
        send(agent, NAN)
    assert len(_warnings(caplog)) == 1


@pytest.mark.parametrize("name", ["step novelty", "step intensity", "step conflict", "commit novelty"])
def test_a_finite_number_outside_the_range_is_passed_on(clock, monkeypatch, name):
    """The range is only for infinite numbers. What a host already sends keeps its meaning."""
    seen = []
    agent = _lived()
    commit = agent._commit_waking_transition
    monkeypatch.setattr(agent, "_commit_waking_transition", lambda **kw: seen.append(kw) or commit(**kw))
    send, *_ = INPUTS[name]
    send(agent, 5.0)
    assert seen[0][name.split()[1]] == 5.0


def test_the_time_of_the_host_does_not_run_back():
    agent = _lived()
    now = agent.advance_time(0.0)
    assert agent.advance_time(-5.0) == now


def test_a_pressure_on_an_action_that_is_not_there_changes_nothing(clock):
    told, untold = _lived(), _lived()
    _step("physiological_bias")(told, {"fly": 5.0})
    _step("physiological_bias")(untold, None)
    assert _state(told) == _state(untold)


# ---------------------------------------------------------------- the error comes before anything changes


@pytest.mark.parametrize("name", ["intensity", "novelty", "conflict"])
@pytest.mark.parametrize("make", [_step, _commit], ids=["step", "commit"])
def test_an_input_that_is_no_number_changes_nothing(production, clock, make, name):
    agent, untouched = _lived(), _lived()
    with pytest.raises((TypeError, ValueError)):
        make(name)(agent, "much")
    assert _state(agent) == _state(untouched)
    # A rating that follows belongs to the failed step, not to the last good one.
    assert agent.last_episode_id is None


@pytest.mark.parametrize("cycles", [NAN, INF, 1.5, "2"])
def test_a_night_with_a_wrong_number_of_cycles_does_not_begin(production, clock, cycles):
    agent, untouched = _lived(), _lived()
    with pytest.raises(TypeError):
        agent.sleep(cycles=cycles)
    assert _state(agent) == _state(untouched)


def test_a_night_of_unknown_length_leaves_no_trace_in_the_clocks(production):
    agent = _lived()
    before = agent._simulated_sleep_seconds
    agent.sleep(cycles=2, sleep_duration_seconds=NAN)
    assert agent._simulated_sleep_seconds == before + 3600.0
    assert math.isfinite(agent.wakefulness.total_sleep_time)


# ---------------------------------------------------------------- an outcome


@pytest.mark.parametrize("reward", [NAN, None])
@pytest.mark.parametrize("make", [_step, _commit], ids=["step", "commit"])
def test_an_unknown_outcome_is_part_of_the_contract(caplog, make, reward):
    agent = _lived()
    make("reward")(agent, reward)
    assert agent.hippocampus.experiences[-1].td_outcome_committed is False
    assert _warnings(caplog) == []


@pytest.mark.parametrize("make", [_step, _commit], ids=["step", "commit"])
def test_a_reward_that_is_no_number_is_unknown_and_logged(caplog, monkeypatch, make):
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    agent = _lived()
    make("reward")(agent, "nope")
    assert agent.hippocampus.experiences[-1].td_outcome_committed is False
    assert _warnings(caplog) == ["Step reward is 'nope', not a finite number; used: an unknown outcome (reported once)"]


@pytest.mark.parametrize(
    "outcome, counts", [(NAN, (0, 0)), (1.0, (1, 0)), (True, (1, 0)), (0.0, (0, 1)), (-INF, (0, 1))]
)
def test_an_unknown_outcome_of_an_action_is_not_a_failure(outcome, counts):
    agent = _lived()
    agent.register_action_channel("new")
    agent.record_action_outcome("new", outcome)
    channel = agent.bg_action_channels["new"]
    assert (channel.success_count, channel.failure_count) == counts
    assert channel.last_outcome is None or math.isfinite(channel.last_outcome)


def test_an_outcome_of_an_unknown_action_is_not_read():
    _lived().record_action_outcome("no such action", None)


# ---------------------------------------------------------------- parts that are used without an agent


@pytest.mark.parametrize("value, level", [(NAN, 0.4), (INF, 1.0), (-INF, 0.0)])
def test_wakefulness_keeps_its_level_when_the_new_one_is_unknown(production, value, level):
    state = WakefulnessState(initial_wakefulness=0.4)
    state.wakefulness = value
    assert state.wakefulness == level


@pytest.mark.parametrize("value", [NAN, INF])
def test_unknown_time_does_not_pass(production, value):
    state = WakefulnessState(initial_wakefulness=0.4)
    state.update_waking(value)
    state.update_sleeping(value)
    assert (state.wakefulness, state.accumulated_waking_time, state.total_sleep_time) == (0.4, 0.0, 0.0)


def test_a_saved_wakefulness_that_is_unknown_is_not_exhaustion(production):
    agent = _lived()
    saved = agent.get_wakefulness_persistence_state()
    assert agent.restore_wakefulness_persistence_state({**saved, "wakefulness": NAN})
    assert agent.wakefulness.wakefulness == 0.3


def test_wakefulness_begins_rested_when_it_is_unknown(production):
    assert WakefulnessState(initial_wakefulness=NAN).wakefulness == 0.0


def test_an_axis_that_is_no_number_moves_nothing(production, caplog):
    moved = EmotionalImpulse(vector={"valence": "good", "threat": 0.5}, source="host")
    assert moved.to_core_vector() == EmotionalImpulse(vector={"threat": 0.5}, source="host").to_core_vector()
    assert _warnings(caplog)[0].startswith("Affect impulse valence failed; lost: this axis of the impulse")


@pytest.mark.parametrize("make", [EmotionalImpulse, EmotionalTrace])
def test_a_push_of_unknown_strength_is_no_push(make):
    assert make({"valence": 0.5}, intensity=NAN).intensity == 0.0


@pytest.mark.parametrize(
    "value, uncertainty", [(NAN, 1.0), (INF, 1.0), (-INF, 0.0), (0.4, 0.4), (None, 1.0), ("much", 1.0)]
)
def test_an_observation_of_unknown_certainty_is_not_certain(production, value, uncertainty):
    assert Observation(timestamp=1.0, source="host", payload={}, uncertainty=value).uncertainty == uncertainty


@pytest.mark.parametrize("value, uncertainty", [(None, 1.0), (NAN, 1.0), (0.4, 0.4)])
def test_an_environment_of_unknown_certainty_is_not_certain(production, value, uncertainty):
    environment = SimpleNamespace(observe=lambda: {"payload": {"x": 1}, "uncertainty": value})
    layer = ExternalInteractionLayer()
    seen = []
    layer.ingest_observation = seen.append
    asyncio.run(AsyncInteractionScheduler(layer, environment)._observe_once())
    assert seen[0].uncertainty == uncertainty


@pytest.mark.parametrize("name", ["evidence_likelihood", "evidence_likelihood_not_h", "evidence_base_rate"])
def test_unknown_evidence_changes_no_belief(production, caplog, name):
    hypothesis = Hypothesis(name="h", prior=0.3, posterior=0.6)
    evidence = {"evidence_likelihood": 0.9, "evidence_likelihood_not_h": 0.2, name: NAN}
    assert hypothesis.recalibrate(**evidence) == 0.6
    assert (hypothesis.prior, hypothesis.posterior) == (0.3, 0.6)
    assert _warnings(caplog)[0].startswith("Hypothesis evidence is nan")


def test_a_rating_that_is_unknown_teaches_no_strategy(production, caplog):
    agent = _lived()
    result = agent._apply_external_feedback_learning(SimpleNamespace(reward=NAN))
    assert result == {"queued_for_sleep": False, "reward_signal": 0.0, "strategy_updates": {}}
    assert _warnings(caplog)[0].startswith("External feedback reward is nan")


# ---------------------------------------------------------------- handlers that used to be silent


class Broken:
    """Any read of it fails, as a broken organ does."""

    def __getattr__(self, name):
        raise RuntimeError("inside")


def _gate(affect=None, wakefulness=None):
    channels = [ActionChannel(action_id=name) for name in ("a", "b")]
    return BasalGangliaGate().choose(channels, affect, NeuromodulatorState(), wakefulness, {"a": 0.9, "b": 0.0})


@pytest.mark.parametrize("organ", ["affect", "wakefulness"])
def test_the_gate_raises_when_an_organ_fails(organ):
    with pytest.raises(RuntimeError):
        _gate(**{organ: Broken()})


def test_the_gate_reports_the_organ_it_lost(production, caplog):
    _gate(affect=Broken(), wakefulness=Broken())
    places = {message.split(" failed")[0] for message in _warnings(caplog)}
    assert places == {"Gate wakefulness", "Gate threat"}


def test_a_gate_that_cannot_read_wakefulness_does_not_trust_the_cortex(production):
    gate = BasalGangliaGate()
    assert gate._compute_wakefulness_modifier(Broken()) == 0.0
    assert gate._compute_wakefulness_modifier(SimpleNamespace(wakefulness=0.0)) == 1.0


class Sealed(SleepManager):
    """A sleep of the host that does not take one of the organs."""

    sealed = "bg_learning"

    def __setattr__(self, name, value):
        if name == self.sealed and value is not None:
            raise RuntimeError("inside")
        super().__setattr__(name, value)


def _with_sealed_sleep():
    hippocampus, cortex = NOWAHippocampus(max_experiences=64), CortexMemory()
    return Agent(hippocampus, cortex, ActionSelector(actions=["a", "b"]), Sealed(hippocampus, cortex), rng_seed=1)


def _broken_background(agent):
    def fails():
        raise RuntimeError("inside")

    agent.sleep_manager.affective_background = SimpleNamespace(snapshot=fails)
    agent.sleep_manager.sleep_cycle()


SILENT = {
    "Agent sleep organs": lambda agent: _with_sealed_sleep(),
    "Sleep organs": lambda agent: setattr(agent, "sleep_manager", Sealed(agent.hippocampus, agent.cortex))
    or agent.sleep(cycles=1),
    "Sleep background": _broken_background,
    "Prediction discount": lambda agent: agent.prediction_layer.predict(
        {}, ["a"], None, None, {"T1_discount": "soon"}
    ),
    "Selector affect": lambda agent: agent.selector.choose([], [], affect_bias={"stress": "much"}),
}


@pytest.mark.parametrize("place", SILENT)
def test_a_handler_that_hid_an_error_reports_it(production, caplog, monkeypatch, place):
    SILENT[place](_lived())
    assert [message.split(" failed")[0] for message in _warnings(caplog)].count(place) == 1
    monkeypatch.setenv("NOWA_STRICT_ERRORS", "1")
    with pytest.raises((RuntimeError, ValueError)):
        SILENT[place](_lived())


def test_the_warning_names_the_input_and_what_is_used_instead(production, caplog):
    caplog.set_level(logging.WARNING, logger="nowa.errors")
    _step("novelty")(_lived(), NAN)
    assert _warnings(caplog) == [
        "Step novelty is nan, not a finite number; used: 0.0 (reported once)"
    ]


# --- the context -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "given, sensed",
    [(lambda: None, []), (lambda: "", []), (lambda: "food", ["food"]), (lambda: iter(["x", "y"]), ["x", "y"])],
    ids=["None is nothing sensed", "an empty string is nothing sensed", "a string is one event",
         "an iterator is read once"],
)
def test_a_context_means_the_same_in_every_call(clock, given, sensed):
    left, right = _lived(), _lived()
    for agent, context in ((left, given), (right, lambda: list(sensed))):
        agent.step(context(), reward=1.0, dt=1.0)
        action = agent.step(context(), decision_only=True, dt=1.0)
        agent.commit_executed_transition(action, context_events=context(), dt=1.0)
        assert agent.apply_feedback_to_last_experience(1, context_events=context(), action_id=action)["updated"]
    assert left.hippocampus.experiences[-2].path.signature()[:-1] == tuple(sensed)
    assert _state(left) == _state(right)


@pytest.mark.parametrize(
    "call",
    [
        lambda agent: agent.step(5, reward=1.0, dt=1.0),
        lambda agent: agent.step(5, decision_only=True, dt=1.0),
        lambda agent: agent.commit_executed_transition("a", reward=1.0, context_events=5, dt=1.0),
        lambda agent: agent.apply_feedback_to_last_experience(1, context_events=5, action_id="a"),
    ],
    ids=["step", "decision", "commit", "feedback"],
)
def test_what_is_no_context_raises_before_anything_changes(clock, call):
    agent = _lived()
    before = _state(agent)
    with pytest.raises(TypeError):
        call(agent)
    assert _state(agent) == before


def test_a_rating_after_a_context_that_raised_finds_no_earlier_episode(clock):
    agent = _lived()
    with pytest.raises(TypeError):
        agent.step(5, reward=1.0, dt=1.0)
    assert agent.last_episode_id is None


# --- an external action ----------------------------------------------------------------------------------------------

class _World:
    def __init__(self, **answer):
        self.answer, self.done = {"reward": 0.5, "success_probability": 0.5, **answer}, 0

    def execute(self, action):
        self.done += 1
        return self.answer


def _act(answer, **kwargs):
    agent, belief = _lived(), Hypothesis(name="h", prior=0.4, posterior=0.4)
    agent.set_environment_interface(_World(**answer))
    asyncio.run(agent.execute_external_action("a", expected_outcome=belief, **kwargs))
    agent.sleep(cycles=1)
    return bool(agent.external_interaction_layer.strategy_logits), belief.posterior


@pytest.mark.parametrize("unread", [None, "x", NAN])
def test_an_unread_answer_of_the_world_is_no_lesson(production, unread):
    """An unread reward was a lesson that the action brings 0, an unread success a sure failure."""
    assert _act({"reward": unread}) == (False, 0.4)
    assert _act({"success_probability": unread}) == (True, 0.4)
    assert _act({})[0] is True


@pytest.mark.parametrize("world", [
    None, _World(reward=None, success_probability=None), SimpleNamespace(execute=lambda action: None),
    SimpleNamespace(execute=lambda action: {"signal": {"seen": 1}}),
], ids=["no environment", "says None", "says nothing", "names no reward"])
def test_an_action_without_a_known_result_is_no_lesson_and_no_error(caplog, world):
    """The lesson was that the action brings 0 and surely fails, also where no environment could do it."""
    agent, belief = _lived(), Hypothesis(name="h", prior=0.4, posterior=0.4)
    agent.set_environment_interface(world)
    result = asyncio.run(agent.execute_external_action("a", expected_outcome=belief))
    assert result["learning_updates"][0]["queued_for_sleep"] is False
    agent.sleep(cycles=1)
    assert (agent.external_interaction_layer.strategy_logits, belief.posterior) == ({}, 0.4)
    assert _warnings(caplog) == []


def test_a_known_success_revises_the_belief_without_a_known_reward(caplog):
    drives, strategies = {"hunger": 0.7}, {"a": 0.6, "b": 0.4}
    layer, belief = ExternalInteractionLayer(), Hypothesis(name="h", prior=0.4, posterior=0.4)
    with learning_allowed():
        updates = layer.apply_learning_hooks(
            {"success_probability": 0.9}, drives=drives, strategies=strategies, hypothesis=belief)
    assert (updates["reward_signal"], updates["drive_updates"], updates["strategy_updates"]) == (0.0, {}, {})
    assert (drives, strategies) == ({"hunger": 0.7}, {"a": 0.6, "b": 0.4})
    assert updates["hypothesis_posterior"] == belief.posterior > 0.4
    assert _act({"reward": None, "success_probability": 0.9}) == (False, belief.posterior)
    assert _warnings(caplog) == []


@pytest.mark.parametrize("unread", [None, "x", NAN])
def test_a_number_that_was_not_read_is_no_extreme(production, unread):
    feedback = Feedback(reward=unread, success_probability=unread)
    assert (feedback.reward, feedback.success_probability) == (None, None)  # was -1 and 0
    assert Observation(timestamp=unread, source="s", payload={}, uncertainty=0.0).timestamp > 0.0

    belief = Hypothesis(name="h", prior=unread, posterior=unread)
    assert (belief.prior, belief.posterior) == (0.5, 0.5)
    assert belief.recalibrate(unread) == 0.5
    belief.metadata["likelihood_not_h"] = unread
    assert belief.recalibrate(0.9) == Hypothesis(name="h").recalibrate(0.9)


def test_an_unknown_prediction_is_no_prediction(production):
    """One NaN made every strategy NaN, for good."""
    learned = []
    for expected in (NAN, None):
        layer = ExternalInteractionLayer()
        with learning_allowed():
            for predicted in ({"a": expected}, {"a": 0.2}):
                layer.apply_learning_hooks(
                    {"reward": 0.5}, strategies={"a": 0.6, "b": 0.4}, predicted_reward=predicted)
        learned.append(layer.strategy_logits)
    assert learned[0] == learned[1] and all(map(math.isfinite, learned[0].values()))


def test_a_delay_that_is_no_number_raises_before_the_action_is_done():
    agent, world = _lived(), _World()
    agent.set_environment_interface(world)
    with pytest.raises(ValueError):
        asyncio.run(agent.execute_external_action("a", delay_feedback_steps=NAN))
    assert world.done == 0


# --- numbers of another library --------------------------------------------------------------------------------------

@numbers.Real.register
class _Single:
    """A real number that is no ``float``, like ``float32`` of numpy."""

    def __init__(self, value):
        self.value = value

    def __float__(self):
        return self.value


def test_nan_of_another_number_type_is_no_signal_too(production):
    memory = NOWAHippocampus()
    assert memory.store(Path([Event("ctx")]), reward=_Single(NAN)).reward == 0.0

    belief = Hypothesis(name="h", prior=0.4, posterior=0.4)
    assert belief.recalibrate(_Single(NAN)) == 0.4

    agent = _lived()
    feedback = SimpleNamespace(reward=_Single(NAN))
    assert agent._apply_external_feedback_learning(feedback)["queued_for_sleep"] is False
