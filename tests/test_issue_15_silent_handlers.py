"""Issue #15: no broad handler of the core hides an error.

``except Exception: pass`` and ``except Exception: value = 0.0`` turned an error inside the mind into a value nobody
measured. Now the handler calls ``report_error``: under ``NOWA_STRICT_ERRORS=1`` the error comes through, a live host
gets a warning and the agent goes on without the lost part. The first test reads the source, so a new silent handler
fails it. The others check what the agent goes on with.
"""

from __future__ import annotations

import ast
import logging
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

import affective_background
import affective_space
import autonomous_organism
import conflict_arbitration
import decision_arbitrator
import emotional_expectations
import emotional_memory_narratives
import emotional_regulation
import error_guard
import external_interaction_layer
import hippocampal_imagine_engine
import selector
import semantic_emotions
import simulation_utility
import stability_monitoring
import value_layer
from affective_persistence import AffectivePersistenceLayer
from agent import Agent
from cortex import CortexMemory
from experience import Event, EventType, Path as EventPath
from external_interaction_layer import AsyncInteractionScheduler
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from learning_guard import stable_fingerprint
from neuromodulators import NeuromodulatorState
from prediction_layer import PredictionLayer
from selector import ActionSelector
from sleep import SleepManager
from temporal import TemporalLevels

SRC = Path(__file__).resolve().parents[1] / "src"
NAN, INF = math.nan, math.inf

# Broad handlers that do not call report_error, and where the error goes instead.
SEEN_ELSEWHERE = {
    "autonomous_organism.py": 1,  # the failure journal of the autonomous life
    "data_loader.py": 3,  # printed with the name of the file
    "agent_factory.py": 3,  # warnings.warn
    "mcp_body/approval_gate.py": 1,  # the outcome "error" of the tool, which the agent learns from
}
# Outside of this change: storage, factory, swarm, fitness, tool body and the desktop window.
LATER = {
    "storage.py", "agent_factory.py", "swarm.py", "fitness.py", "population_observer.py", "hippocampus_seeder.py",
    "mcp_body/_compat.py", "mcp_body/approval_gate.py", "mcp_body/feedback.py", "mcp_body/mcp_http.py",
    "mcp_body/runtime.py", "mcp_body/schema_binder.py", "mcp_body/world_state.py", "gui.py", "gui_i18n.py",
}


def _is_broad(handler):
    kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(kind is None or getattr(kind, "id", "") in ("Exception", "BaseException") for kind in kinds)


def _tells(handler):
    nodes = [node for statement in handler.body for node in ast.walk(statement)]
    calls = {getattr(node.func, "id", "") for node in nodes if isinstance(node, ast.Call)}
    return "report_error" in calls or any(isinstance(node, ast.Raise) for node in nodes)


def _silent_handlers(source):
    return [
        node.lineno for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.ExceptHandler) and _is_broad(node) and not _tells(node)
    ]


MODULES = sorted(path.relative_to(SRC).as_posix() for path in SRC.rglob("*.py"))


@pytest.mark.parametrize("module", [module for module in MODULES if module not in LATER])
def test_no_broad_handler_is_silent(module):
    silent = _silent_handlers((SRC / module).read_text(encoding="utf-8"))
    assert len(silent) == SEEN_ELSEWHERE.get(module, 0), f"{module}: silent broad handlers at lines {silent}"


@pytest.mark.parametrize("body, silent", [("pass", [3]), ("x = 0", [3]), ("raise", []), ("report_error('p', 'l')", [])])
@pytest.mark.parametrize("kind", ["", " Exception", " (ValueError, Exception)", " BaseException as error"])
def test_the_check_sees_a_silent_handler(kind, body, silent):
    assert _silent_handlers(f"try:\n    f()\nexcept{kind}:\n    {body}\n") == silent


def test_a_narrow_handler_may_be_silent():
    assert _silent_handlers("try:\n    f()\nexcept (KeyError, ValueError):\n    pass\n") == []


@pytest.fixture
def production(monkeypatch):
    """The mode of a live host: errors are logged and the agent goes on."""
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())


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
    agent.sleep(cycles=1)
    agent.step(["ctx"], reward=1.0, dt=1.0)
    return agent


def _broken(*args, **kwargs):
    raise RuntimeError("inside")


class Unreadable:
    """A number, a list or a mapping that fails when it is read."""

    __float__ = __int__ = __iter__ = __len__ = __getitem__ = _broken
    get = items = keys = values = _broken


class ReadOnly:
    """An object that takes no new value of ``name``."""

    def __init__(self, inner, name):
        self.__dict__.update(_inner=inner, _name=name)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        if name == self._name:
            _broken()
        setattr(self._inner, name, value)


def _reported_places(caplog):
    return [record.getMessage().split(" failed")[0] for record in caplog.records if record.name == "nowa.errors"]


def _decide(agent):
    return agent.step(["ctx"], dt=1.0, decision_only=True)


def _live(agent):
    return agent.step(["ctx"], reward=0.5, dt=1.0)


def _commit(agent):
    return agent.commit_executed_transition("a", reward=0.5, context_events=["ctx"], dt=1.0)


def _sleep(agent):
    return agent.sleep(cycles=1)


def _episode(name, value=None):
    def breaks(agent):
        for episode in agent.hippocampus.experiences:
            setattr(episode, name, Unreadable() if value is None else value)
    return breaks


def _part(path, value=None):
    def breaks(agent):
        *owners, name = path.split(".")
        owner = agent
        for step in owners:
            owner = getattr(owner, step)
        setattr(owner, name, Unreadable() if value is None else value)
    return breaks


def _read_only(path, name):
    def breaks(agent):
        *owners, last = path.split(".")
        owner = agent
        for step in owners:
            owner = getattr(owner, step)
        setattr(owner, last, ReadOnly(getattr(owner, last), name))
    return breaks


def _probabilities(agent):
    agent.thalamic_gate.last_probabilities = Unreadable()


UNREADABLE_EPISODE = SimpleNamespace(activation_energy=Unreadable(), get_context_events=_broken)

# place: what breaks in a lived agent, and the call that meets it
PARTS = {
    "Agent external clock": (_read_only("external_interaction_layer", "current_step"), _live),
    "Agent choice entropy": (_probabilities, _commit),
    "Agent history limit": (_part("_fitness_history_limit"), _live),
    "Agent lifetime": (_part("created_ts"), lambda agent: agent.get_lifetime()),
    "Agent lifetime progress": (_part("lived_steps"), lambda agent: agent.get_lifetime_progress()),
    "Agent episode neuromodulators": (_part("neuromodulators.serotonin"), _live),
    "Choice similar states": (_part("value_layer.last_similar_state_count"), _decide),
    "Choice recall confidence": (
        None, lambda agent: agent._estimate_pattern_completion_confidence([], [UNREADABLE_EPISODE])
    ),
    "Choice organ pressure": (
        _part("organ_risks", {"tool": "high_write"}),
        lambda agent: agent._modulate_pressures_for_organs({"tool": Unreadable()}),
    ),
    "Planning memory": (_part("hippocampus.experiences"), lambda agent: agent._planning_scan_experiences()),
    "Imagined path confidence": (
        None, lambda agent: agent._trajectory_numbers([SimpleNamespace(confidence=Unreadable())], "confidence")
    ),
    "Imagination number": (_part("imagination_engine.min_discount"), lambda agent: agent._apply_deliberative_planning(
        pressure_vector={"a": 0.1, "b": 0.1}, context_events=["ctx"], intensity=1.0, novelty=0.0, conflict=0.0
    )),
    "Conflict number": (_part("conflict_arbitration.b_error"), _decide),
    "Arbitration number": (_part("decision_arbitrator.hysteresis_margin"), _decide),
    "Value number": (_part("value_layer.gamma_default"), _decide),
    "Affect number": (_part("affective_space.baseline_adapt_rate"), _decide),
    "Persistence serotonin": (_part("neuromodulators.serotonin"), _live),
    "Autonomy snapshot": (_part("autonomous_runtime.snapshot", _broken), lambda agent: agent.get_autonomous_state()),
    "Wakefulness snapshot": (
        _part("wakefulness.recovery_rate"), lambda agent: agent.get_wakefulness_persistence_state()
    ),
    "Organism number": (_part("autonomous_runtime.energy_system.energy"), lambda agent: agent.autonomous_tick(1.0)),
    "Expectation emotion": (_part("emotional_memory.activation_threshold"), _sleep),
    "Expectation episodes": (_part("emotional_memory.episodes"), _sleep),
    "Sleep episode encoding_strength": (_episode("encoding_strength"), _sleep),
    "Sleep update count": (_part("value_layer._increment_update_counters", _broken), _sleep),
    "Sleep next actions": (_part("selector.actions"), _sleep),
}


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place", PARTS)
def test_a_lost_part_is_told(monkeypatch, caplog, place, strict):
    breaks, call = PARTS[place]
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    agent = _lived()
    if breaks:
        breaks(agent)
    if strict:
        with pytest.raises((RuntimeError, TypeError)):
            call(agent)
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    call(agent)
    assert place in _reported_places(caplog)


# --- what the agent goes on with


DEFAULTS = {
    "Conflict number": conflict_arbitration._safe_float,
    "Arbitration number": decision_arbitrator._safe_float,
    "Regulation number": emotional_regulation._safe_float,
    "External number": external_interaction_layer._to_float,
    "Imagination number": hippocampal_imagine_engine._safe_float,
    "Utility number": simulation_utility._f,
    "Stability number": stability_monitoring._safe_float,
    "Value number": value_layer._safe_float,
    "Organism number": autonomous_organism._f,
}


@pytest.mark.parametrize("place", DEFAULTS)
def test_a_number_that_is_not_given_is_no_error(caplog, place):
    assert DEFAULTS[place](None, 0.25) == 0.25
    assert DEFAULTS[place]("0.5", 0.25) == 0.5
    assert _reported_places(caplog) == []


@pytest.mark.parametrize("place", DEFAULTS)
def test_a_number_that_cannot_be_read_is_told(production, caplog, place):
    assert DEFAULTS[place]("much", 0.25) == 0.25
    assert _reported_places(caplog) == [place]


@pytest.mark.parametrize("place, clamp", [
    ("Background number", affective_background._clamp),
    ("Affect number", lambda value: affective_space._clamp(value, 0.0, 1.0)),
    ("Expectation number", emotional_expectations._clamp),
    ("Narrative number", emotional_memory_narratives._clamp),
    ("Emotion number", semantic_emotions._clamp),
    ("Selector number", selector._clamp),
])
def test_a_level_that_cannot_be_read_is_none(production, caplog, place, clamp):
    assert (clamp(0.4), clamp("much")) == (0.4, 0.0)
    assert _reported_places(caplog) == [place]


def _sleeper():
    return SleepManager(NOWAHippocampus(), CortexMemory(), IntentMemory())


@pytest.mark.parametrize("episode", [SimpleNamespace(), SimpleNamespace(td_abs_snapshot=None)])
def test_an_episode_without_a_number_is_no_error(caplog, episode):
    assert SleepManager._episode_number(episode, "td_abs_snapshot", 0.5) == 0.5
    assert _sleeper()._episode_salience(episode) == 0.0
    assert _reported_places(caplog) == []


@pytest.mark.parametrize("value", [NAN, INF, "much"])
def test_a_wrong_number_of_an_episode_is_unknown_and_told(production, caplog, value):
    episode = SimpleNamespace(replay_salience=value, reward=-0.3)
    assert _sleeper()._episode_salience(episode) == 0.3  # the reward stands for it, NaN is not the largest salience
    assert [message.split(" is ")[0] for message in _reported_places(caplog)] == ["Sleep episode replay_salience"]


def test_a_wrong_number_of_an_episode_raises_in_strict_mode():
    with pytest.raises(ValueError, match="Sleep episode reward is nan"):
        SleepManager._episode_number(SimpleNamespace(reward=NAN), "reward", 0.0)


def test_an_unknown_reward_does_not_take_the_salience_away():
    assert _sleeper()._episode_salience(SimpleNamespace(replay_salience=0.7, reward=None)) == 0.7


def test_an_older_error_history_is_not_an_error(caplog):
    """The rating changed the last error, and the history does not have it yet."""
    episode = SimpleNamespace(td_history_snapshot=[0.0, 1.0], td_error_snapshot=0.5, td_variance_snapshot=0.09)
    sleeper = _sleeper()
    assert (sleeper._episode_td_variance(episode), sleeper._episode_td_mean(episode)) == (0.09, 0.5)
    episode.td_error_snapshot = 1.0
    assert (sleeper._episode_td_variance(episode), sleeper._episode_td_mean(episode)) == (0.25, 0.5)
    assert _reported_places(caplog) == []


def test_the_last_error_stands_for_a_mean_that_was_not_saved():
    assert _sleeper()._episode_td_mean(SimpleNamespace(td_error_snapshot=0.5)) == 0.5
    assert _sleeper()._episode_td_mean(SimpleNamespace()) == 0.0


def test_a_feedback_in_words_adds_nothing_to_a_chain(caplog):
    def adds(name):
        return _sleeper()._chain_contribution(SimpleNamespace(consequence=SimpleNamespace(name=name), reward=1.0))

    assert (adds("feedback:0.5"), adds("feedback:good")) == (0.5, 0.0)
    assert _reported_places(caplog) == []


def test_one_unreadable_path_leaves_the_others(production):
    paths = [SimpleNamespace(depth=value) for value in (2, Unreadable(), 3)]
    assert Agent._trajectory_numbers(paths, "depth") == [2.0, 3.0]


def test_a_type_error_inside_the_simulation_does_not_repeat_it():
    calls = []

    def simulate(**request):
        calls.append(request)
        raise TypeError("inside")

    with pytest.raises(TypeError, match="inside"):
        AsyncInteractionScheduler(None, simulation_callback=simulate)._invoke_simulation({"func": 1, "steps": 2})
    assert calls == [{"func": 1, "steps": 2}]


@pytest.mark.parametrize("request_, seen", [({"steps": 2}, 2), ({"other": 1}, {"other": 1}), ({1: 2}, {1: 2}), (5, 5)])
def test_the_simulation_gets_the_request_in_the_form_it_takes(request_, seen):
    assert AsyncInteractionScheduler(None, simulation_callback=lambda steps: steps)._invoke_simulation(request_) == seen


@pytest.mark.parametrize(
    "layer", ["affective_background", "semantic_emotions", "emotional_memory", "emotional_expectations"]
)
def test_a_fingerprint_that_misses_a_layer_is_no_fingerprint(production, layer):
    """With an empty part it would say "the mind did not change" for a layer it did not read."""
    agent = _lived()
    getattr(agent, layer).snapshot = _broken
    with pytest.raises(RuntimeError, match="inside"):
        stable_fingerprint(agent)


@pytest.mark.parametrize("intensity, strength, stored", [
    (NAN, None, (1.0, 1.0)), (INF, None, (2.0, 2.0)), (-INF, None, (0.0, 0.0)),
    (0.5, NAN, (0.5, 0.5)), (0.5, INF, (0.5, 3.0)), (0.5, -INF, (0.5, 0.0)), (0.5, 0.2, (0.5, 0.2)),
])
def test_an_episode_stored_with_an_unknown_strength_is_a_usual_one(production, intensity, strength, stored):
    path = EventPath().add_event(Event("ctx", event_type=EventType.CONTEXT))
    episode = NOWAHippocampus().store(path, intensity=intensity, encoding_strength=strength)
    assert (episode.intensity, episode.encoding_strength) == stored


@pytest.mark.parametrize("value, level", [(NAN, 0.4), (INF, 1.0), (-INF, 0.0)])
def test_an_unmeasured_level_keeps_the_last_one(production, value, level):
    levels = TemporalLevels(window_size=2)
    levels.log({"valence": -0.2, "threat": 0.4})
    levels.log({"valence": -0.2, "threat": value})
    assert levels.t0 == {"valence": -0.2, "arousal": 0.0, "threat": level, "curiosity": 0.0}
    assert levels.t2["threat"] == pytest.approx(0.1 * (0.4 + level) / 2)
    levels.log({"valence": -INF})
    assert levels.t0["valence"] == -1.0


@pytest.mark.parametrize("delta", [NAN, INF, -INF, "much", None])
def test_an_unknown_dopamine_impulse_changes_nothing(production, caplog, delta):
    changed, same = NeuromodulatorState(), NeuromodulatorState()
    changed.apply_dopamine_delta(delta)
    assert changed.dopamine == same.dopamine
    assert _reported_places(caplog)[0].startswith("Dopamine impulse")


def test_an_unreadable_level_does_not_take_the_other_traces_away(production):
    affect = SimpleNamespace(valence=0.1, arousal=0.2, threat=0.3, curiosity=0.4)
    layer = AffectivePersistenceLayer()
    read = layer._compute_signals(affect, {"T0_current": {"stress": 0.3, "curiosity": 0.9, "valence": 0.8}})
    assert layer._compute_signals(affect, {"T0_current": {"stress": "much", "curiosity": 0.9, "valence": 0.8}}) == read


def test_a_life_without_errors_reports_nothing(production, caplog):
    agent = _lived()
    agent.organ_risks = {"tool": "high_write"}
    for reward in (0.5, None, -0.5):
        agent.step(["ctx", "tool"], consequence=Event("fed", event_type=EventType.CONSEQUENCE), reward=reward, dt=1.0)
        _commit(agent)
        _decide(agent)
        agent.apply_feedback_to_last_experience(1.0)
        agent.autonomous_tick(600.0)
        agent._modulate_pressures_for_organs({"tool": 0.5})
    agent.sleep(cycles=2)
    agent.get_autonomous_state(), agent.get_wakefulness_persistence_state(), agent.get_lifetime_progress()
    stable_fingerprint(agent)
    assert _reported_places(caplog) == []
