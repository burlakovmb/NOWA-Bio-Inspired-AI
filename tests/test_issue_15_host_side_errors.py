"""Issue #15: errors in the swarm, the factory, the fitness, the tool body and the save are reported, not hidden.

A birth that failed looked like a pair that did not fit, a layer that was not saved like an agent that never had it,
and a tool whose risk could not be read like a harmless one. With ``NOWA_STRICT_ERRORS=1`` the error comes through.
Without it the host goes on without the lost part, and the log names it.
"""

from __future__ import annotations

import functools
import json
import math
import random
from datetime import datetime
from types import SimpleNamespace

import pytest

import error_guard
from affective_space import AffectiveSpace
from agent import Agent
from agent_factory import AgentConfig, AgentFactory
from cortex import CortexMemory
from epigenome import EpigenomeSnapshot
from fitness import CRITERIA_ORDER, FitnessEvaluator
from genome import GenomeVector
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from mcp_body import (
    ApprovalGate,
    BusinessAgentRuntime,
    CapabilityRisk,
    MCPCapability,
    MCPToolRegistry,
    ProposedAction,
    WorldState,
    schema_binder,
)
from mcp_body._compat import apply_impulses, impulse_to_vector, outcome_impulse
from mcp_body.approval_gate import ApprovalStatus
from mcp_body.feedback import apply_feedback_to_agent
from mortality import MortalitySystem
from population_observer import PopulationObserver
from prediction_layer import PredictionLayer
from reproduction import ReproductiveSystem
from selector import ActionSelector
from sleep import SleepManager
from state_codec import AGENT_STATE_FORMAT
from storage import AgentStorage, read_agent_state, write_agent_state
from swarm import Position3D, SwarmConfig, SwarmEnvironment


@pytest.fixture
def production(monkeypatch):
    """The mode of a live host: errors are logged and the host goes on."""
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())


def _broken(*args, **kwargs):
    raise RuntimeError("inside")


class Unreadable:
    """A number, a list or a mapping that fails when it is read."""

    __float__ = __int__ = __iter__ = __len__ = __getitem__ = _broken
    get = items = keys = values = _broken


def _reported_places(caplog):
    return [record.getMessage().split(" failed")[0] for record in caplog.records if record.name == "nowa.errors"]


# --- the swarm


class Animal:
    def __init__(self, agent_id, genome=None, lived_steps=200):
        self.agent_id, self.lived_steps, self.expected_lifetime_steps = agent_id, lived_steps, 10000
        self.genome, self.epigenome = genome or GenomeVector.default(), EpigenomeSnapshot.empty()
        self.genome_inheritance_meta, self.generation, self.contexts = {}, 1, []
        self.affective_space = SimpleNamespace(axes={"valence": 0.5, "arousal": 0.2, "stress": 0.2, "curiosity": 0.2})
        self.neuromodulators = SimpleNamespace(cortisol=0.1)
        self.wakefulness = SimpleNamespace(wakefulness=0.2)
        self.autonomous_runtime = SimpleNamespace(energy_system=SimpleNamespace(energy=0.8))
        self.cortisol_history = [0.1]
        self.reproductive_system, self.mortality_system = ReproductiveSystem(), MortalitySystem()
        self.reproductive_system.reproductive_drive = 0.9

    def step(self, context, reward=None):
        self.contexts.append(list(context))

    def sleep(self, cycles=1):
        return {}

    def observe_external_input(self, *args, **kwargs):
        return None


class Kit(Animal):
    """A child whose class adds an inheritance of its own, as the chinchillas of the colony do."""

    inherited = ()

    def _inherit_nowa_from(self, mother, father):
        self.inherited += ((mother.agent_id, father and father.agent_id),)


class Nursery:
    def __init__(self):
        self.children = []

    def extract_genome(self, agent):
        return agent.genome

    def extract_epigenome(self, agent):
        return agent.epigenome

    def spawn(self, genome, epigenome=None, epigenome_noise=0.1, rng=None, agent_id=""):
        self.children.append(Kit(agent_id, genome=genome, lived_steps=0))
        return self.children[-1]


def _swarm(**config):
    swarm = SwarmEnvironment(
        config=SwarmConfig(**config), fitness_evaluator=FitnessEvaluator(), rng=random.Random(42), factory=Nursery()
    )
    for index in range(2):
        swarm.add_agent(Animal(f"a{index}"), position=Position3D(10 + index, 10, 0))
    return swarm


def _agents(swarm):
    return [slot.agent for slot in swarm._slots.values()]


def _on_agents(path, value=_broken):
    def breaks(swarm):
        for agent in _agents(swarm):
            *owners, name = path.split(".")
            owner = agent
            for step in owners:
                owner = getattr(owner, step)
            if isinstance(owner, GenomeVector):
                object.__setattr__(owner, name, value)
            else:
                setattr(owner, name, value)
    return breaks


class GenomeDouble:
    def __init__(self, real, methods):
        self._real = real
        self.__dict__.update(methods)

    def __getattr__(self, name):
        return getattr(self._real, name)


def _genome(method):
    """The genome is frozen, so a double stands for it. ``crossover`` fails in the mode of the swarm only."""
    def breaks(swarm):
        for agent in _agents(swarm):
            real, methods = agent.genome, {}
            if method == "mutate":
                child = SimpleNamespace(mutate=_broken)
                methods["crossover"] = lambda other, **kwargs: (child, None)
            elif method == "uniform":
                methods["crossover"] = lambda other, mode, **kwargs: (
                    _broken() if mode == "uniform" else real.crossover(real, mode=mode, **kwargs)
                )
            else:
                methods[method] = _broken
            agent.genome = GenomeDouble(real, methods)
    return breaks


def _child(name):
    """A child that does not take ``name``."""
    def breaks(swarm):
        class Rigid(Kit):
            def __setattr__(self, key, value):
                if key == name and self.__dict__.get("ready"):
                    _broken()
                super().__setattr__(key, value)

        def spawn(**kwargs):
            child = Rigid(kwargs["agent_id"], genome=kwargs["genome"], lived_steps=0)
            child.ready = True
            return child
        swarm.factory.spawn = spawn
    return breaks


def _nursery(name, value=_broken):
    return lambda swarm: setattr(swarm.factory, name, value)


def _inheritance(swarm):
    class Orphan(Kit):
        _inherit_nowa_from = _broken
    swarm.factory.spawn = lambda **kwargs: Orphan(kwargs["agent_id"], genome=kwargs["genome"], lived_steps=0)


def _record(swarm):
    class Record(dict):
        update = _broken

    def spawn(**kwargs):
        child = Kit(kwargs["agent_id"], genome=kwargs["genome"], lived_steps=0)
        child.genome_inheritance_meta = Record()
        return child
    swarm.factory.spawn = spawn


def _full_place(swarm):
    add = swarm.add_agent
    swarm.add_agent = lambda agent, position=None: _broken() if isinstance(agent, Kit) else add(agent, position)


# place: what breaks, and how many children the tick brings then
SWARM = {
    "Swarm resources": (lambda swarm: setattr(swarm.ecology, "consume", _broken), 1),
    "Swarm readiness": (_on_agents("reproductive_system.update"), 1),
    "Swarm vitality": (_on_agents("cortisol_history", [Unreadable()]), 1),
    "Swarm death": (_on_agents("mortality_system.is_dead"), 1),
    "Swarm readiness check": (_on_agents("reproductive_system.is_ready"), 0),
    "Swarm kinship": (_genome("distance"), 1),
    "Swarm birth genomes": (_nursery("extract_genome"), 0),
    "Swarm birth crossover": (_genome("uniform"), 1),
    "Swarm birth arithmetic crossover": (_genome("crossover"), 0),
    "Swarm birth mutation": (_genome("mutate"), 0),
    "Swarm birth epigenome": (_nursery("extract_epigenome"), 1),
    "Swarm birth agent": (_nursery("spawn"), 0),
    "Swarm birth parents": (_child("parents"), 1),
    "Swarm birth generation": (_child("generation"), 1),
    "Swarm birth inheritance record": (_record, 1),
    "Swarm birth inheritance": (_inheritance, 1),
    "Swarm birth place": (_full_place, 0),
    "Swarm birth readiness": (_on_agents("reproductive_system.register_reproduction"), 1),
    "Swarm diversity": (_genome("distance"), 1),
}


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place", SWARM)
def test_a_lost_part_of_the_life_of_a_swarm(monkeypatch, caplog, place, strict):
    breaks, births = SWARM[place]
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    swarm = _swarm(crossover_mode="uniform")
    breaks(swarm)
    if strict:
        with pytest.raises(RuntimeError, match="inside"):
            swarm.tick()
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    state = swarm.tick()
    assert place in _reported_places(caplog)
    assert (state.births_this_step, state.agent_count) == (births, 2 + births)


def test_a_healthy_swarm_reports_nothing(production, caplog):
    swarm = _swarm()
    assert swarm.tick().births_this_step == 1
    swarm.run_generation(steps=3)
    assert _reported_places(caplog) == []


def test_a_child_inherits_once():
    swarm = _swarm()
    swarm.tick()
    assert swarm.factory.children[0].inherited == (("a0", "a1"),)


def test_a_failed_inheritance_is_not_tried_again_without_the_father(production):
    calls = []

    class Fragile(Kit):
        def _inherit_nowa_from(self, mother, father):
            calls.append((mother.agent_id, father and father.agent_id))
            _broken()

    swarm = _swarm()
    swarm.factory.spawn = lambda **kwargs: Fragile(kwargs["agent_id"], genome=kwargs["genome"], lived_steps=0)
    assert swarm.tick().births_this_step == 1
    assert calls == [("a0", "a1")]


def test_unread_resources_are_not_plenty(production):
    """The share of the last tick stays. It was 1.0: a broken ecology fed every agent in full."""
    swarm = _swarm()
    swarm._last_resource_share = 0.3
    swarm.ecology.consume = _broken
    assert swarm.tick().resource_share == 0.3


def test_an_error_inside_the_context_of_the_host_is_not_called_again(production, caplog):
    calls = []

    def context(agent):
        calls.append(agent.agent_id)
        raise TypeError("inside")

    swarm = _swarm(context_events_fn=context)
    swarm.tick()
    assert calls == ["a0", "a1"]
    assert "Swarm context" in _reported_places(caplog)
    assert all(agent.contexts and agent.contexts[0] for agent in _agents(swarm)[:2])  # the events the swarm knows


@pytest.mark.parametrize("context, seen", [
    (lambda agent, signals, swarm, step: ["rain"], ["rain"]),
    (lambda agent: "rain", ["rain"]),
    (lambda agent: "", []),
    (lambda agent_id: ["cage:" + agent_id], ["cage:a0"]),
    (lambda: ("rain", "wind"), ["rain", "wind"]),
])
def test_the_context_of_the_host_is_asked_in_the_form_it_takes(context, seen):
    swarm = _swarm(context_events_fn=context)
    swarm.tick()
    assert _agents(swarm)[0].contexts == [seen]


# --- the fitness, the observer, the factory


def test_a_lost_criterion_counts_as_zero_and_is_told(production, caplog):
    evaluator, agent = FitnessEvaluator(), Animal("a")
    healthy = evaluator.evaluate(agent)
    evaluator._evaluate_longevity = _broken
    lost = evaluator.evaluate(agent)
    assert lost.longevity == 0.0 < healthy.longevity
    assert [getattr(lost, name) for name in CRITERIA_ORDER if name != "longevity"] == [
        getattr(healthy, name) for name in CRITERIA_ORDER if name != "longevity"
    ]
    assert _reported_places(caplog) == ["Fitness longevity"]


@pytest.mark.parametrize("name", CRITERIA_ORDER)
def test_a_lost_criterion_raises_in_strict_mode(name):
    evaluator = FitnessEvaluator()
    setattr(evaluator, f"_evaluate_{name}", _broken)
    with pytest.raises(RuntimeError, match="inside"):
        evaluator.evaluate(Animal("a"))


OBSERVED = {
    "Observer fitness": lambda swarm: setattr(swarm.fitness_evaluator, "evaluate", _broken),
    "Observer resources": lambda swarm: setattr(swarm.ecology, "compute_resource_share", _broken),
    "Observer age": _on_agents("mortality_system.get_age_fraction"),
}


@pytest.mark.parametrize("place", OBSERVED)
def test_a_lost_number_of_the_population_is_told(monkeypatch, caplog, place):
    swarm = _swarm()
    swarm.tick()
    OBSERVED[place](swarm)
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    with pytest.raises(RuntimeError, match="inside"):
        PopulationObserver(swarm).observe()
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    PopulationObserver(swarm).observe()
    assert _reported_places(caplog) == [place]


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


GENES = {
    "affect": ("affective_space", "af_baseline_adapt_rate"), "drives": ("autonomous_runtime", "dr_cognitive_cost"),
    "value learning": ("value_layer", "lr_tonic_slow_rate"), "memory": ("hippocampus", "lr_similarity_threshold"),
    "sleep": ("sleep_manager", "lr_consolidation_threshold"), "imagination": ("imagination_engine", "im_value_blend"),
}


class Closed:
    def __getattr__(self, name):
        _broken()


@pytest.mark.parametrize("group", GENES)
def test_genes_that_cannot_be_read_back_are_the_defaults_and_told(monkeypatch, caplog, group):
    organ, gene = GENES[group]
    agent, factory = _lived(), AgentFactory(AgentConfig(actions=["a", "b"]))
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    setattr(agent, organ, Closed())
    with pytest.raises(RuntimeError, match="inside"):
        factory._reconstruct_genome(agent)
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    assert factory._reconstruct_genome(agent).genes[gene] == GenomeVector.default().genes[gene]
    assert _reported_places(caplog) == [f"Factory genes of the {group}"]


def test_a_child_of_an_unknown_crossover_is_told(production, caplog):
    factory = AgentFactory(AgentConfig(actions=["a", "b"]))
    parents = [factory.spawn_default(agent_id=name) for name in ("m", "f")]
    crossover = GenomeVector.crossover

    def picky(self, other, mode="arithmetic", **kwargs):
        return _broken() if mode == "uniform" else crossover(self, other, mode=mode, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(GenomeVector, "crossover", picky)
        child = factory.spawn_child(*parents, crossover_mode="uniform", rng=random.Random(1), agent_id="c")
    assert child.genome.generation == 1
    assert _reported_places(caplog) == ["Factory crossover"]


# --- the tool body


def _capability(risk=CapabilityRisk.READ_ONLY, approval=False):
    return MCPCapability(
        tool_id="mail", server_name="s", display_name="Mail", description="", risk_level=risk,
        requires_approval=approval, input_schema={"type": "object", "properties": {}},
    )


def _action():
    return ProposedAction(
        action_id="1", agent_id="a", tool_id="mail", tool_params={}, risk_level=CapabilityRisk.READ_ONLY,
        intent_summary="read", requires_approval=False,
    )


def test_a_tool_whose_risk_cannot_be_read_waits_for_a_person(production, caplog):
    """The gate trusted the low risk the proposer gave, and the action ran."""
    done = []
    gate = ApprovalGate(lambda tool, params: done.append(tool) or {"status": "ok"}, capability_lookup=_broken)
    assert gate.route(_action()).status == ApprovalStatus.PENDING
    assert (done, len(gate.pending_queue)) == ([], 1)
    assert _reported_places(caplog) == ["Approval capability"]


def test_a_tool_the_registry_knows_or_does_not_know_goes_as_before():
    for lookup in (lambda tool_id: _capability(), lambda tool_id: None, None):
        gate = ApprovalGate(lambda tool, params: {"status": "ok"}, capability_lookup=lookup)
        assert gate.route(_action()).status == ApprovalStatus.APPROVED
    gate = ApprovalGate(
        _broken, capability_lookup=lambda tool_id: _capability(CapabilityRisk.HIGH_WRITE, approval=True)
    )
    assert gate.route(_action()).status == ApprovalStatus.PENDING


def test_a_person_who_was_not_notified_is_told_in_the_log(production, caplog):
    gate = ApprovalGate(
        _broken, notification_channel=_broken,
        capability_lookup=lambda tool_id: _capability(CapabilityRisk.HIGH_WRITE, approval=True),
    )
    assert gate.route(_action()).status == ApprovalStatus.PENDING
    assert _reported_places(caplog) == ["Approval notice"]


def test_an_error_inside_the_affect_does_not_repeat_the_impulse(production, caplog):
    calls = []

    def step(external_impulses=None, time_elapsed=0.0):
        calls.append(external_impulses)
        raise TypeError("inside")

    assert apply_impulses(SimpleNamespace(step=step), [{"valence": 0.5}]) is False
    assert len(calls) == 1
    assert _reported_places(caplog) == ["Body impulse"]


@pytest.mark.parametrize("step, given", [
    (lambda external_impulses, time_elapsed: (external_impulses, time_elapsed), ([{"valence": 0.5}], 0.0)),
    (lambda inputs, time_elapsed: (inputs, time_elapsed), ({"valence": 0.5}, 0.0)),
    (lambda inputs: inputs, {"valence": 0.5}),
])
def test_an_affect_gets_the_impulse_in_the_form_it_takes(step, given):
    seen = []
    taken = functools.wraps(step)(lambda **given: seen.append(step(**given)))  # keeps the honest signature
    assert apply_impulses(SimpleNamespace(step=taken), [{"valence": 0.5}]) is True
    assert seen == [given]


def test_an_affect_that_takes_no_impulse_is_told_and_not_stepped_without_it(production, caplog):
    stepped = []
    space = SimpleNamespace(step=lambda vector=None: stepped.append(vector))
    assert apply_impulses(space, [{"valence": 0.5}]) is False
    assert stepped == [] and _reported_places(caplog) == ["Body impulse"]


def test_an_error_inside_the_encoder_is_not_answered_with_a_poorer_call():
    calls = []

    def encode_outcome(status, result, tool_id=""):
        calls.append(tool_id)
        raise TypeError("inside")

    record = SimpleNamespace(
        status=ApprovalStatus.REJECTED, execution_result=None, proposed_action=SimpleNamespace(tool_id="mail")
    )
    with pytest.raises(TypeError, match="inside"):
        apply_feedback_to_agent(SimpleNamespace(), record, encoder=SimpleNamespace(encode_outcome=encode_outcome))
    assert calls == ["mail"]


def _runtime(agent=None, encoder=None, **options):
    registry = MCPToolRegistry("a")
    registry.register(_capability(CapabilityRisk.HIGH_WRITE, approval=True))
    return BusinessAgentRuntime(
        agent or SimpleNamespace(), registry, ApprovalGate(lambda tool, params: {"status": "ok"}),
        encoder=encoder, **options,
    )


@pytest.mark.parametrize("encode, tokens", [
    (lambda state, extra_events=None: (["full"], []), ["full"]),
    (lambda state: (["short"], []), ["short"]),
    (lambda state, results: (["old"], []), ["old"]),
])
def test_an_encoder_is_asked_in_the_form_it_takes(encode, tokens):
    assert _runtime(encoder=SimpleNamespace(encode=encode))._build_context({})[0] == tokens


def test_an_error_inside_the_encoder_is_not_a_short_signature():
    def encode(state, extra_events=None):
        raise TypeError("inside")

    with pytest.raises(TypeError, match="inside"):
        _runtime(encoder=SimpleNamespace(encode=encode))._build_context({})


def _mind(**methods):
    return SimpleNamespace(affective_space=SimpleNamespace(**methods))


def _unread_result():
    state = WorldState()
    state._walk = _broken
    state.update_from_read("t", {"status": "ok", "value": 1})


def _unknown_outcome():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(AffectiveSpace, "outcome_impulse", _broken)
        assert outcome_impulse("rejected")["valence"] < 0.0  # the table of the body stands for it


def _bind():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(schema_binder.SchemaBinder, "_bind", _broken)
        assert schema_binder.SchemaBinder().bind(_capability(), WorldState()) is None


def _wake():
    _runtime(SimpleNamespace(wakefulness=SimpleNamespace(update_waking=_broken)))._accumulate_wakefulness()


BODY = {
    "Body binding": _bind,
    "Body wakefulness": _wake,
    "Body organ": lambda: _runtime(SimpleNamespace(register_action_channel=_broken)),
    "Body organ risk": lambda: _runtime(SimpleNamespace(set_organ_risk=_broken)),
    "Body event names": lambda: _runtime(event_classifier=_broken)._classifier_event_names({"tool_results": {"t": 1}}),
    "Body classifier": lambda: _runtime(event_classifier=_broken)._overlay_classifier({"tool_results": {"t": 1}}),
    "Body event tokens": lambda: schema_binder._tokens_from_events(Unreadable()),
    "Body affective weights": lambda: _runtime(_mind(rank_weights=_broken))._rank_weights(),
    "Body affect": lambda: _runtime(_mind(snapshot=_broken))._affect_snapshot(),
    "Body outcome impulse": _unknown_outcome,
    "Body impulse vector": lambda: impulse_to_vector(SimpleNamespace(to_core_vector=_broken)),
    "Body world state": _unread_result,
}


@pytest.mark.parametrize("place", BODY)
def test_a_lost_part_of_the_tool_body_is_told(monkeypatch, caplog, place):
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    with pytest.raises(RuntimeError, match="inside"):
        BODY[place]()
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    BODY[place]()
    assert _reported_places(caplog) == [place]


# --- the save


def _save(agent, tmp_path, name="agent.nowa"):
    return AgentStorage(str(tmp_path)).save_agent(
        agent.hippocampus, agent.cortex, agent.selector, filename=name, agent=agent
    )


def _load(path, tmp_path):
    agent = _lived()
    AgentStorage(str(tmp_path)).load_agent(agent.hippocampus, agent.cortex, agent.selector, path, agent=agent)
    return agent


def _set(path, value=_broken):
    def breaks(agent):
        *owners, name = path.split(".")
        owner = agent
        for step in owners:
            owner = getattr(owner, step)
        setattr(owner, name, value)
    return breaks


# place: what breaks in the agent, and the fields the save has to go without
SAVED = {
    "Save sleep manager": (_set("sleep_manager.chain_memory.to_dict"), {"sleep_manager"}),
    "Save neuromodulators": (_set("neuromodulators.to_dict"), {"neuromodulators"}),
    "Save affective persistence": (_set("affective_persistence.to_dict"), {"affective_persistence"}),
    "Save affective space": (_set("affective_space.to_dict"), {"affective_space"}),
    "Save emotional memory": (_set("emotional_memory.to_dict"), {"emotional_memory"}),
    "Save value layer": (_set("value_layer.to_dict"), {"value_layer"}),
    "Save temporal levels": (_set("temporal.get_levels"), {"temporal_levels"}),
    "Save temporal window": (_set("temporal.t1", Unreadable()), None),
    "Save affect": (_set("affect_state.to_dict"), set()),  # the four main fields are saved another way
    "Save action channels": (_set("bg_action_channels", Unreadable()), {"bg_action_channels", "bg_sleep_memories"}),
    "Save waking tags": (_set("labile.to_dict"), {
        "labile_layer", "plasticity_config", "host_clock_s", "bg_outcome_slots", "waking_action_td"
    }),
    "Save forward model": (_set("forward_model.to_dict"), {"forward_model"}),
    "Save trajectory": (_set("_trajectory_seq", Unreadable()), {
        "trajectory_seq", "trajectory_step", "trajectory_id", "trajectory_closed", "action_visit_counts"
    }),
    "Save runtime counters": (_set("total_sim_time", Unreadable()), {"agent_runtime"}),
    "Save wakefulness": (_set("get_wakefulness_persistence_state"), {"wakefulness"}),
    "Save autonomy": (_set("get_autonomous_state"), {"autonomous_runtime"}),
    "Save imagination": (_set("imagination_value_blend", Unreadable()), {"imagination"}),
    "Save habits": (_set("intent_memory.to_dict"), {"intent_memory"}),
}


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place", SAVED)
def test_a_part_that_cannot_be_saved_does_not_take_the_others_along(monkeypatch, caplog, tmp_path, place, strict):
    breaks, lost = SAVED[place]
    agent = _lived()
    healthy = set(read_agent_state(_save(agent, tmp_path, "healthy.nowa")))
    breaks(agent)
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    if strict:
        with pytest.raises(RuntimeError, match="inside"):
            _save(agent, tmp_path)
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    if lost is None:  # the window is lost for the averages too, and the levels go with it
        lost = {"temporal_levels"}
        place = "Save temporal levels"
    saved = set(read_agent_state(_save(agent, tmp_path)))
    assert healthy - saved == lost
    assert _reported_places(caplog) == [place]


# field of the save: the place that tells its loss, and what the agent keeps from its life before the load
LOADED = {
    "temporal_levels": "temporal levels", "sleep_manager": "sleep manager", "neuromodulators": "neuromodulators",
    "affective_persistence": "affective persistence", "affective_background": "affective background",
    "affective_space": "affective space", "semantic_emotions": "semantic emotions",
    "emotional_memory": "emotional memory", "emotional_expectations": "emotional expectations",
    "emotional_regulation": "emotional regulation", "conflict_arbitration": "conflict arbitration",
    "emotional_stability": "emotional stability", "value_layer": "value layer",
    "bg_action_channels": "action channels", "bg_sleep_memories": "sleep memories", "host_clock_s": "waking tags",
    "agent_lifetime": "lifetime", "wakefulness": "wakefulness", "affect_state": "affect",
    "selector_action_metadata": "action metadata",
}


def _rest(agent):
    """What a load gives back, without the parts named in ``LOADED``."""
    return (
        len(agent.hippocampus.experiences), len(agent.cortex.patterns), agent._trajectory_seq, agent._trajectory_id,
        agent.forward_model.to_dict(), sorted(agent._action_visit_counts.items()),
    )


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("field", LOADED)
def test_a_damaged_part_of_a_save_does_not_take_the_others_along(monkeypatch, caplog, tmp_path, field, strict):
    agent = _lived()
    agent.step(["other"], reward=-1.0, dt=1.0)
    path = _save(agent, tmp_path)
    write_agent_state(path, {**read_agent_state(path), field: ["damaged"]})
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    if strict:
        with pytest.raises(Exception):
            _load(path, tmp_path)
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    loaded = _load(path, tmp_path)
    assert _reported_places(caplog) == [f"Load {LOADED[field]}"]
    assert _rest(loaded) == _rest(agent)
    loaded.step(["ctx"], reward=1.0, dt=1.0)
    loaded.sleep(cycles=1)


def test_a_damaged_count_is_lost_alone(production, caplog, tmp_path):
    agent = _lived()
    path = _save(agent, tmp_path)
    counts = {("damaged", "a"): "x", **agent._action_visit_counts}
    write_agent_state(path, {**read_agent_state(path), "action_visit_counts": counts})
    loaded = _load(path, tmp_path)
    assert loaded._action_visit_counts == agent._action_visit_counts != {}
    assert _rest(loaded) == _rest(agent)
    assert _reported_places(caplog) == ["Load visit counts"]


@pytest.mark.parametrize("missing", [*LOADED, "labile_layer", "imagination", "autonomous_runtime", "intent_memory"])
def test_an_older_save_without_a_field_is_no_error(caplog, tmp_path, missing):
    path = _save(_lived(), tmp_path)
    state = read_agent_state(path)
    del state[missing]
    write_agent_state(path, state)
    _load(path, tmp_path)
    assert _reported_places(caplog) == []


def test_a_healthy_save_and_load_report_nothing(production, caplog, tmp_path):
    agent = _lived()
    path = _save(agent, tmp_path)
    loaded = _load(path, tmp_path)
    assert read_agent_state(_save(loaded, tmp_path, "again.nowa")).keys() == read_agent_state(path).keys()
    assert _reported_places(caplog) == []


def test_a_component_without_to_dict_is_saved_as_it_is(tmp_path):
    agent = _lived()
    storage = AgentStorage(str(tmp_path))
    path = storage.save_agent(
        agent.hippocampus, agent.cortex, agent.selector, filename="a.nowa",
        neuromodulators={"dopamine": 0.3}, semantic_emotions=[{"emotion": "joy"}],
    )
    state = read_agent_state(path)
    assert (state["neuromodulators"], state["semantic_emotions"]) == ({"dopamine": 0.3}, [{"emotion": "joy"}])


@pytest.mark.parametrize("part, field", [
    ("neuromodulators", "cortisol"), ("emotional_regulation", "depressive_bias"), ("affect_state", "threat"),
])
def test_a_field_that_is_nan_in_a_save_counts_as_not_saved(tmp_path, part, field):
    """The clamps of the core made the largest value of it: the agent woke up with a cortisol of 1."""
    path = _save(_lived(), tmp_path)
    loaded = []
    for change in (lambda values: values.update({field: math.nan}), lambda values: values.pop(field)):
        state = read_agent_state(path)
        assert math.isfinite(state[part][field])
        change(state[part])
        write_agent_state(str(tmp_path / "changed.nowa"), state)
        loaded.append(getattr(_load(str(tmp_path / "changed.nowa"), tmp_path), part).to_dict()[field])
    assert loaded[0] == loaded[1] < 1.0


@pytest.mark.parametrize("path", [
    "affective_persistence.decay_rate_range", "conflict_arbitration.error_history_window",
    "conflict_arbitration.recent_failures", "emotional_stability.history.background_anxiety",
    "emotional_stability.history.baseline_buffer", "emotional_stability.history.dominant_intensity",
    "emotional_stability.history.neuromodulators.cortisol", "hippocampus_decision.novelty_history",
    "labile_layer.config.replay_priority_weights", "plasticity_config.replay_priority_weights",
    "sleep_manager.replay_priority_weights", "value_layer.alpha_effective_trajectory",
])
def test_a_list_with_a_nan_in_a_save_counts_as_not_saved(tmp_path, path):
    """A sample of NaN was read as the largest one, and a weight of NaN stayed for life."""
    saved, (*parents, field), loaded = _save(_lived(), tmp_path), path.split("."), []

    def part_of(file):
        state = read_agent_state(file)
        return state, functools.reduce(dict.__getitem__, parents, state)

    for spoil in (True, False):
        state, part = part_of(saved)
        numbers = part.pop(field)
        if spoil:
            part[field] = [*numbers, math.nan][-max(1, len(numbers)):]
        write_agent_state(str(tmp_path / "changed.nowa"), state)
        again = _save(_load(str(tmp_path / "changed.nowa"), tmp_path), tmp_path, "again.nowa")
        loaded.append(part_of(again)[1][field])
    assert loaded[0] == loaded[1] and "nan" not in repr(loaded[0])


def test_a_learned_value_that_is_nan_in_a_save_is_not_learned_and_the_others_stay(tmp_path):
    """It stayed NaN for life: every update of the value starts from the value it has."""
    agent = _lived()
    lost, *kept = agent.value_layer.values
    agent.value_layer.values[lost] = math.nan
    loaded = _load(_save(agent, tmp_path), tmp_path).value_layer
    assert dict(loaded.values) == {key: agent.value_layer.values[key] for key in kept} and kept
    assert loaded._get_value(lost) == 0.0


def test_an_episode_keeps_its_nan_and_the_agent_sleeps_with_it(tmp_path):
    agent = _lived()
    agent.hippocampus.experiences[0].replay_salience = math.nan
    loaded = _load(_save(agent, tmp_path), tmp_path)
    assert math.isnan(loaded.hippocampus.experiences[0].replay_salience)


def test_a_nan_in_a_save_is_told_when_it_is_written_and_when_it_is_read(caplog, monkeypatch, tmp_path):
    """The strict mode does not refuse the save: an agent of the user is in it."""
    path = str(tmp_path / "state.nowa")
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    write_agent_state(path, {"level": math.nan, "never": -math.inf})
    assert json.loads(open(path, encoding="utf-8").read())["format"] == AGENT_STATE_FORMAT
    state = read_agent_state(path)
    assert math.isnan(state["level"]) and state["never"] == -math.inf
    assert [message.split(" is ")[0] for message in _reported_places(caplog)] == ["Saved number", "Loaded number"]


# --- the calls that a host answers in more than one form, and the losses that need more setting up


@pytest.mark.parametrize("encode_outcome, given", [
    (lambda status, result, tool_id="": (["full", status, tool_id], {}), ["full", "ok", "mail"]),
    (lambda action, result: (["short", action], {}), ["short", "send"]),
])
def test_an_outcome_is_encoded_in_the_form_the_encoder_takes(encode_outcome, given):
    stored = []
    agent = SimpleNamespace(hippocampus=SimpleNamespace(store=lambda path, **kwargs: stored.append(path)))
    record = SimpleNamespace(
        status=ApprovalStatus.APPROVED, execution_result={"status": "ok"},
        proposed_action=SimpleNamespace(tool_id="mail", intent_summary="send"),
    )
    apply_feedback_to_agent(agent, record, encoder=SimpleNamespace(encode_outcome=encode_outcome))
    assert [event.name for event in stored[0].events][:len(given)] == given


@pytest.mark.parametrize("mark", [lambda seen: lambda now: seen.append(now), lambda seen: lambda: seen.append("slept")])
def test_a_sleep_scheduler_is_told_once_in_the_form_it_takes(mark):
    seen, now = [], datetime(2026, 1, 1)
    agent = _lived()
    runtime = _runtime(agent)
    runtime._run_decision_cycle = lambda observations: {}
    runtime.sleep_scheduler = SimpleNamespace(should_sleep=lambda agent, now: (True, "tired"), mark_slept=mark(seen))
    assert runtime.run_cycle({}, now=now)["slept"] is True
    assert seen in ([now], ["slept"])


@pytest.mark.parametrize("encode_tool, tokens", [
    (lambda tool_id, payload, event_classifier=None, world_state=None: [tool_id, str(world_state is not None)],
     ["mail", "True"]),
    (lambda tool_id, payload: [tool_id], ["mail"]),
])
def test_an_older_encoder_is_asked_in_the_form_it_takes(encode_tool, tokens):
    runtime = _runtime(encoder=SimpleNamespace(encode_tool_result=encode_tool))
    assert runtime._legacy_encode({"tool_results": {"mail": {"value": 1}}})[0] == tokens


def _reopen(agent, tmp_path, target):
    """Loads a save into an agent whose ``target`` refuses it. The save is older: the memory rebuilds its index."""
    path = _save(agent, tmp_path)
    state = read_agent_state(path)
    del state["hippocampus_decision"]
    write_agent_state(path, state)
    fresh = _lived()
    _set(target)(fresh)
    AgentStorage(str(tmp_path)).load_agent(fresh.hippocampus, fresh.cortex, fresh.selector, path, agent=fresh)
    return fresh


REFUSED = {
    "Load episode index": "hippocampus._sync_episode_index",
    "Load episode counter": "hippocampus._highest_episode_seq",
    "Load default action metadata": "selector._default_action_metadata",
    "Load autonomy": "restore_autonomous_state",
}


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place", REFUSED)
def test_an_agent_that_refuses_a_part_of_a_save_gets_the_rest(monkeypatch, caplog, tmp_path, place, strict):
    agent = _lived()
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    if strict:
        with pytest.raises(RuntimeError, match="inside"):
            _reopen(agent, tmp_path, REFUSED[place])
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    loaded = _reopen(agent, tmp_path, REFUSED[place])
    assert place in _reported_places(caplog)
    assert loaded.neuromodulators.to_dict() == agent.neuromodulators.to_dict()
    assert _rest(loaded)[1:] == _rest(agent)[1:]


def test_a_broken_reward_of_the_host_is_unknown_and_asked_once(production, caplog):
    calls = []

    def reward(agent, events):
        calls.append(agent.agent_id)
        raise TypeError("inside")

    _swarm(reward_fn=reward).tick()
    assert calls == ["a0", "a1"]
    assert "Swarm reward" in _reported_places(caplog)


def test_an_agent_that_refuses_the_swarm_is_added_and_told(production, caplog):
    swarm, agent = _swarm(), Animal("a2")
    agent.set_environment_interface = _broken
    swarm.add_agent(agent, position=Position3D(50, 50, 0))
    assert len(_agents(swarm)) == 3
    assert _reported_places(caplog) == ["Swarm environment"]


def test_a_context_the_host_gives_as_one_string_is_one_event():
    swarm = _swarm()
    assert swarm._resolve_context_events("a0", None, {"a0": "food"}) == ["food"]
    assert swarm._resolve_context_events("a0", None, {"a0": ["food", "wheel"]}) == ["food", "wheel"]
    assert swarm._resolve_context_events("a0", None, {"a0": ""}) == []
