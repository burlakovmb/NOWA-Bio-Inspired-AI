"""Issue #15: a TypeError raised inside a learning or decision call is not answered with a poorer second call.

The core repeated ``store``, ``process``, ``choose``, ``reinforce``, ``step`` and ``sleep`` with fewer arguments on
``TypeError``, to serve objects with a shorter signature. An error raised inside the method took the same way: the
call ran again, without the reward. Now the signature is read before the call, and the call happens once.
"""

from __future__ import annotations

import inspect
import logging
import types

import pytest

import call_compat
import error_guard
from agent import Agent
from call_compat import accepted_kwargs, accepts_call
from cortex import CortexMemory
from fitness import FitnessEvaluator
from hippocampus import NOWAHippocampus
from hippocampus_seeder import HippocampusSeeder, SeedEpisode
from intent_memory import IntentMemory
from mcp_body.approval_gate import ApprovalStatus
from mcp_body.feedback import apply_feedback_to_agent
from selector import ActionSelector
from sleep import SleepManager
from swarm import SwarmConfig, SwarmEnvironment


@pytest.fixture
def production(monkeypatch):
    """The mode of a live host: errors are logged and the agent goes on."""
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())


def _agent(selector=None):
    hippocampus, cortex, intents = NOWAHippocampus(max_experiences=64), CortexMemory(), IntentMemory()
    selector = selector or ActionSelector(actions=["a", "b"])
    return Agent(hippocampus, cortex, selector, SleepManager(hippocampus, cortex, intents), intents, rng_seed=1)


def _raise_inside(owner, name, after=False):
    """Make ``owner.name`` raise a TypeError of its own, before or after doing its work. Returns the calls."""
    original, calls = getattr(owner, name), []

    def broken(*args, **kwargs):
        calls.append(kwargs)
        if after:
            original(*args, **kwargs)
        raise TypeError("inside")

    setattr(owner, name, broken)
    return calls


# --- the helper


def test_accepted_kwargs_keeps_what_the_function_takes():
    kwargs = {"a": 1, "b": 2}
    assert accepted_kwargs(lambda a, b: None, kwargs) == kwargs
    assert accepted_kwargs(lambda x, *, b: None, kwargs) == {"b": 2}
    assert accepted_kwargs(lambda **other: None, kwargs) == kwargs
    assert accepted_kwargs(lambda *a: None, kwargs) == {}  # *a is not a keyword named "a"
    assert accepted_kwargs(lambda a, /, b: None, kwargs) == {"b": 2}


def test_a_function_and_its_bound_method_are_read_apart():
    def store(first, a):
        pass

    kwargs = {"first": 0, "a": 1}
    assert accepted_kwargs(types.MethodType(store, object()), kwargs) == {"a": 1}
    assert accepted_kwargs(store, kwargs) == kwargs


def test_accepted_kwargs_reads_a_signature_once_and_keeps_methods_apart(monkeypatch):
    read = []
    signature = call_compat.inspect.signature
    monkeypatch.setattr(call_compat.inspect, "signature", lambda func: read.append(func) or signature(func))

    class Short:
        def store(self, a):
            pass

    class Long:
        def store(self, a, b):
            pass

    for _ in range(3):
        assert accepted_kwargs(Short().store, {"a": 1, "b": 2}) == {"a": 1}
        assert accepted_kwargs(Long().store, {"a": 1, "b": 2}) == {"a": 1, "b": 2}
    assert len(read) == 2


def test_accepted_kwargs_passes_everything_when_the_signature_cannot_be_read():
    class Opaque:
        __slots__ = ()  # no weak references: not cached either
        __signature__ = "not a signature"

        def __call__(self, **kwargs):
            pass

    assert accepted_kwargs(Opaque(), {"a": 1}) == {"a": 1}
    assert accepts_call(Opaque(), 1, a=1)


def test_dropped_arguments_are_logged_once(caplog, monkeypatch):
    monkeypatch.setattr(call_compat, "_REPORTED", set())

    def only_a(a):
        pass

    class Callable:
        def __call__(self, a):
            pass

    with caplog.at_level(logging.WARNING, logger="nowa.call_compat"):
        for _ in range(3):
            accepted_kwargs(only_a, {"a": 1, "reward": 2.0})
            accepted_kwargs(Callable(), {"a": 1, "reward": 2.0})
    assert [record.getMessage() for record in caplog.records] == [
        f"{func.__module__}.{func.__qualname__} does not take reward; called without" for func in (only_a, Callable)
    ]


# --- the agent


@pytest.mark.parametrize("after", [False, True])
def test_an_error_inside_store_reaches_the_caller_of_step(after):
    agent = _agent()
    calls = _raise_inside(agent.hippocampus, "store", after=after)
    with pytest.raises(TypeError, match="inside"):
        agent.step(["ctx"], reward=-1.0)
    assert [call["reward"] for call in calls] == [-1.0]
    assert [exp.reward for exp in agent.hippocampus.experiences] == ([-1.0] if after else [])


def test_an_error_inside_store_reaches_the_caller_of_commit():
    agent = _agent()
    action = agent.step(["ctx"], decision_only=True)
    calls = _raise_inside(agent.hippocampus, "store")
    with pytest.raises(TypeError, match="inside"):
        agent.commit_executed_transition(action, reward=-1.0, context_events=["ctx"])
    assert [call["reward"] for call in calls] == [-1.0]


@pytest.mark.parametrize("fail", ["store", "process", "commit"])
def test_a_rating_after_a_failed_step_does_not_reach_the_episode_before(fail):
    agent = _agent()
    agent.step(["ctx"], reward=None)
    earlier = agent.hippocampus.experiences[-1]
    assert agent.step(["ctx"], decision_only=True) and agent.last_episode_id == earlier.episode_id
    _raise_inside(*((agent.basal_ganglia, "process") if fail == "process" else (agent.hippocampus, "store")))
    with pytest.raises(TypeError, match="inside"):
        if fail == "commit":
            agent.commit_executed_transition("a", context_events=["ctx"])
        else:
            agent.step(["ctx"], reward=None)
    assert agent.apply_feedback_to_last_experience(2)["updated"] is False
    assert agent.apply_feedback_to_last_experience(2, episode_id=earlier.episode_id)["updated"] is True


def test_the_core_components_get_every_argument():
    agent, seen = _agent(), {}

    def record(owner, name):
        original = getattr(owner, name)
        setattr(owner, name, lambda *args, **kwargs: seen.setdefault(name, kwargs) and original(*args, **kwargs))

    record(agent.hippocampus, "store")
    record(agent.basal_ganglia, "process")
    agent.step(["ctx"], reward=-1.0, intensity=0.7)
    assert set(seen["store"]) == {"consequence", "intensity", "reward", "encoding_strength"}
    assert (seen["store"]["reward"], seen["store"]["intensity"]) == (-1.0, 0.7)
    assert seen["store"]["encoding_strength"] >= 0.7
    process = inspect.signature(type(agent.basal_ganglia).process).parameters
    assert set(seen["process"]) == set(process) - {"self"}


def test_a_shorter_store_gets_the_arguments_it_takes():
    agent, seen = _agent(), []
    agent.hippocampus.store = lambda path, consequence=None, reward=None: seen.append(reward)
    agent.step(["ctx"], reward=-1.0)
    assert seen == [-1.0]


def test_an_error_inside_the_basal_ganglia_is_not_retried():
    agent = _agent()
    calls = _raise_inside(agent.basal_ganglia, "process")
    with pytest.raises(TypeError, match="inside"):
        agent.step(["ctx"], reward=0.5)
    assert len(calls) == 1


def test_a_shorter_process_gets_the_arguments_it_takes():
    agent, seen = _agent(), []

    def process(self, pressure_vector, dopamine_level, cortisol_level, norepinephrine_level, visit_counts):
        seen.append(visit_counts)
        return dict(pressure_vector)

    agent.basal_ganglia.process = types.MethodType(process, agent.basal_ganglia)
    agent.step(["ctx"], reward=0.5)
    assert len(seen) == 1 and set(seen[0]) >= {"a", "b"}


class _Proposer:
    """A selector without ``compute_pressures``: the agent asks ``choose`` for a hint."""

    actions = ["a", "b"]

    def __init__(self, broken=False):
        self.broken, self.calls = broken, []

    def choose(self, hippocampal, cortical, intent_pressure, temporal_chains_bias, prediction_pressure):
        self.calls.append((intent_pressure, temporal_chains_bias, prediction_pressure))
        if self.broken:
            raise TypeError("inside")
        return "b"


def test_choose_is_called_once_with_the_arguments_it_takes():
    pressures = ({"a": 0.1}, {"a": 0.5}, {"b": 0.2})
    extract = lambda selector: _agent(selector)._extract_selector_pressures(  # noqa: E731
        [], [], pressures[0], 1.0, pressures[1], pressures[2]
    )
    selector = _Proposer()
    assert extract(selector) == {"a": 0.0, "b": 1.0}
    assert selector.calls == [pressures]
    selector = _Proposer(broken=True)
    with pytest.raises(TypeError, match="inside"):
        extract(selector)
    assert selector.calls == [pressures]


# --- the seeder and the approval feedback: they skip a failed episode, and say so


def _seed(hippocampus):
    episode = SeedEpisode(["ctx"], "wait", "bad", reward=-1.0, intensity=0.5, reinforce=True)
    return HippocampusSeeder([episode]).seed_agent(types.SimpleNamespace(hippocampus=hippocampus))


@pytest.mark.parametrize("method, seeded, message", [("store", 0, "was skipped"), ("reinforce", 1, "was not reinforced")])
def test_an_error_inside_the_hippocampus_is_not_seeded_without_the_reward(caplog, method, seeded, message):
    hippocampus = NOWAHippocampus()
    calls = _raise_inside(hippocampus, method)
    assert _seed(hippocampus) == seeded
    assert len(calls) == 1
    assert [exp.reward for exp in hippocampus.experiences] == [-1.0] * seeded
    assert message in caplog.text


def test_the_seeder_serves_a_shorter_hippocampus():
    seen = []
    hippocampus = types.SimpleNamespace(
        store=lambda path, consequence=None, reward=None: seen.append(reward),
        reinforce=lambda path: seen.append("reinforced"),
    )
    assert _seed(hippocampus) == 1
    assert seen == [-1.0, "reinforced"]


def _reject(hippocampus):
    record = types.SimpleNamespace(
        status=ApprovalStatus.REJECTED, execution_result=None, proposed_action=types.SimpleNamespace(tool_id="mail")
    )
    apply_feedback_to_agent(types.SimpleNamespace(hippocampus=hippocampus), record, encoder=None)


def test_a_rejection_is_not_stored_without_its_reward(production, caplog):
    hippocampus = NOWAHippocampus()
    calls = _raise_inside(hippocampus, "store")
    _reject(hippocampus)
    assert [call["reward"] for call in calls] == [-1.0]
    assert "Body feedback episode mail failed" in caplog.text


def test_feedback_serves_a_shorter_store():
    seen = []
    _reject(types.SimpleNamespace(store=lambda path, consequence=None, reward=None: seen.append(reward)))
    assert seen == [-1.0]


# --- the swarm


def _swarm():
    return SwarmEnvironment(config=SwarmConfig(), fitness_evaluator=FitnessEvaluator())


@pytest.mark.parametrize("method", ["step", "sleep"])
def test_an_error_inside_a_swarm_agent_is_not_retried(method):
    agent = types.SimpleNamespace(step=lambda context, reward=0.0: None, sleep=lambda cycles=1: None)
    calls = _raise_inside(agent, method)
    with pytest.raises(TypeError, match="inside"):
        if method == "step":
            _swarm()._invoke_agent_step(agent, ["ctx"], -1.0)
        else:
            _swarm()._invoke_agent_sleep(agent, cycles=2)
    assert len(calls) == 1


def test_the_swarm_serves_shorter_agents():
    seen = []
    for step in (
        lambda context, reward: seen.append((context, reward)),
        lambda context: seen.append(context),
        lambda: seen.append("step"),
    ):
        _swarm()._invoke_agent_step(types.SimpleNamespace(step=step), ["ctx"], -1.0)
    for sleep in (lambda *, cycles: seen.append(cycles), lambda n: seen.append(n), lambda: seen.append("sleep")):
        _swarm()._invoke_agent_sleep(types.SimpleNamespace(sleep=sleep), cycles=2)
    assert seen == [(["ctx"], -1.0), ["ctx"], "step", 2, 2, "sleep"]
