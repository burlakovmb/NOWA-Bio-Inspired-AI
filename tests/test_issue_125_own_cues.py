"""Issue #125, phase 4: a cue that has just come is as new as a stranger, less the share the agent takes for its own.

The host names the cues to ``Agent.cue_novelty``. ``PlasticityConfig.attenuate_own_cues`` is off by default. The
sounds, scents and marks of the colony are tested with the bench, in ``test_issue_125_mirror.py`` of the demo.
"""

import ast
import itertools
import logging
import random
import time
from pathlib import Path

import pytest

import error_guard
from agent import Agent
from agent_factory import AgentConfig, AgentFactory
from forward_model import STRANGE
from genome import GenomeVector
from labile_layer import PlasticityConfig
from learning_guard import stable_fingerprint
from storage import AgentStorage

SRC = Path(error_guard.__file__).parent
ACTS = ("press", "wait", "groom")
MINE, THEIRS = "click", "bang"


def build(attenuate=True, seed=1) -> Agent:
    factory = AgentFactory(AgentConfig(actions=list(ACTS), hippocampus_capacity=128))
    agent = factory.spawn(GenomeVector.default(), rng=random.Random(seed), rng_seed=seed)
    agent.plasticity.attenuate_own_cues = attenuate
    return agent


def commit(agent, act, context=("cage",), **kwargs):
    agent.commit_executed_transition(act, 0.0, context_events=list(context), dt=1.0, **kwargs)


def lived(attenuate=True, night=True, cues=(MINE, THEIRS)) -> Agent:
    """Pressing brings the first cue. The second comes as often, whatever the agent does."""
    agent, rng, came = build(attenuate), random.Random(3), []
    for _ in range(20):
        for act in rng.sample(ACTS, len(ACTS)):
            commit(agent, act, ["cage", *came])
            came = [cues[0]] * (act == "press") + [cues[1]] * (rng.random() < 1 / len(ACTS))
    if night:
        agent.sleep(cycles=1)
    return agent


# --- the reaction ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("cues", [(MINE, THEIRS), (THEIRS, MINE)], ids=["one name", "the other name"])
@pytest.mark.parametrize("may_be_older", [False, True])
def test_the_own_cue_is_less_new_whatever_its_name(cues, may_be_older):
    agent = lived(cues=cues)
    commit(agent, "press")
    own, other = (agent.cue_novelty(cue, may_be_older) for cue in cues)
    assert 0.0 < own < 0.5 * STRANGE < other < STRANGE


def test_before_the_first_night_every_cue_is_as_new_as_a_stranger():
    agent = lived(night=False)
    commit(agent, "press")
    assert [agent.cue_novelty(cue, older) for cue in (MINE, THEIRS) for older in (False, True)] == [STRANGE] * 4


def test_the_share_is_that_of_the_forward_model():
    agent = lived()
    commit(agent, "press")
    shares = {act: agent.forward_model.attribution(["cage"], act, {MINE: 1.0})[MINE] for act in ACTS}
    assert agent.cue_novelty(MINE) == STRANGE * (1.0 - shares["press"])
    commit(agent, "wait")
    assert agent.cue_novelty(MINE) == STRANGE * (1.0 - shares["wait"])
    assert agent.cue_novelty(MINE, may_be_older=True) == STRANGE * (1.0 - max(shares.values()))


def test_a_cue_of_the_act_is_not_own_after_another_act_and_an_older_one_still_is():
    agent = lived()
    commit(agent, "wait")
    assert agent.cue_novelty(MINE) == STRANGE
    assert agent.cue_novelty(MINE, may_be_older=True) < 0.5 * STRANGE


def test_the_act_is_the_one_the_body_did():
    agent = lived()
    commit(agent, "press", decided_action="wait", overridden=True, override_source="body")
    assert agent.cue_novelty(MINE) < 0.5 * STRANGE


def test_a_cue_that_was_there_before_the_act_is_no_news():
    agent = lived()
    commit(agent, "press", ["cage", MINE])
    assert agent.cue_novelty(MINE) == 0.0 < agent.cue_novelty(THEIRS)
    assert agent.cue_novelty(MINE, context_events=["cage"]) > 0.0  # and if it had not been there


def test_another_scene_can_be_asked_about():
    agent = lived()
    commit(agent, "press")
    assert agent.cue_novelty(MINE, context_events=["never seen"]) == STRANGE
    assert agent.cue_novelty(MINE, context_events=["cage"]) == agent.cue_novelty(MINE)
    for nothing in ([], ""):
        assert agent.cue_novelty(MINE, context_events=nothing) == STRANGE


@pytest.mark.parametrize("may_be_older", [False, True])
def test_with_nothing_to_go_by_a_cue_is_as_new_as_a_stranger(may_be_older):
    newborn = build()
    assert newborn.cue_novelty(MINE, may_be_older) == STRANGE
    without_model = lived()
    commit(without_model, "press")
    without_model.forward_model = None
    assert without_model.cue_novelty(MINE, may_be_older) == STRANGE
    without_memory = lived()
    without_memory.hippocampus.experiences.clear()
    assert without_memory.cue_novelty(MINE, may_be_older) == STRANGE


def test_an_episode_that_is_not_of_the_last_act_says_nothing():
    agent = lived()
    commit(agent, "press", ["cage", MINE])
    agent._awaited_episode_id = "forgotten"  # as when the host has stored another episode in between
    assert agent.cue_novelty(MINE) == agent.cue_novelty(MINE, may_be_older=True) == STRANGE


@pytest.mark.parametrize("attenuate", [True, False])
def test_no_cue_is_no_news(attenuate):
    agent = lived(attenuate)
    commit(agent, "press")
    for nothing in (None, ""):
        assert agent.cue_novelty(nothing) == agent.cue_novelty(nothing, may_be_older=True) == 0.0


def test_a_cue_need_not_be_a_string():
    agent = lived()
    commit(agent, "press", ["cage", 7])
    assert agent.cue_novelty(7) == agent.cue_novelty("7") == 0.0 < agent.cue_novelty(8) == STRANGE


def test_an_error_is_reported_and_the_cue_is_as_new_as_a_stranger(monkeypatch, caplog):
    monkeypatch.delenv("NOWA_STRICT_ERRORS", raising=False)
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    agent = lived()
    commit(agent, "press")
    monkeypatch.setattr(agent.forward_model, "attribution", lambda *_args: {})
    with caplog.at_level(logging.WARNING):
        assert agent.cue_novelty(MINE) == STRANGE
    assert "Agent cue novelty failed" in caplog.text


# --- the setting -------------------------------------------------------------------------------------------------


def test_the_setting_is_off_and_survives_a_save(tmp_path):
    assert PlasticityConfig().attenuate_own_cues is False
    assert PlasticityConfig.from_dict({}).attenuate_own_cues is False  # a save from before it existed
    storage = AgentStorage(save_dir=str(tmp_path))
    for value in (True, False):
        saved, loaded = build(value), build(not value)
        path = storage.save_agent(saved.hippocampus, saved.cortex, saved.selector, filename="a.nowa", agent=saved)
        storage.load_agent(loaded.hippocampus, loaded.cortex, loaded.selector, path, agent=loaded)
        assert loaded.plasticity.attenuate_own_cues is value


def test_off_no_cue_is_weakened_and_the_model_is_not_asked(monkeypatch):
    agent = lived(attenuate=False)
    commit(agent, "press", ["cage", "there"])
    monkeypatch.setattr(agent.forward_model, "attribution", None)
    assert agent.cue_novelty(MINE) == agent.cue_novelty(MINE, may_be_older=True) == STRANGE
    assert agent.cue_novelty("there") == 0.0


def test_an_agent_whose_host_names_no_cue_lives_the_same_with_the_setting_on(monkeypatch):
    def life(attenuate):
        ticks = itertools.count(1_700_000_000.0, 0.01)
        monkeypatch.setattr(time, "time", lambda: next(ticks))
        random.seed(5)
        agent, acts = lived(attenuate), []
        for step in range(30):
            acts.append(agent.step(["cage"] + [MINE] * (step % 3 == 0), novelty=0.4 * (step % 2), dt=1.0))
        agent.sleep(cycles=1)
        agent.plasticity.attenuate_own_cues = False  # the setting itself is a part of the fingerprint
        return acts, stable_fingerprint(agent), agent.neuromodulators.norepinephrine

    assert life(True) == life(False)


def test_asking_changes_nothing():
    agent = lived()
    commit(agent, "press")
    before = stable_fingerprint(agent), random.getstate(), dict(agent.last_self_attribution)
    context = list(agent.hippocampus.experiences[-1].context_events)
    for cue in (MINE, THEIRS, "never met"):
        for may_be_older in (False, True):
            agent.cue_novelty(cue, may_be_older)
    assert (stable_fingerprint(agent), random.getstate(), dict(agent.last_self_attribution)) == before
    assert agent.hippocampus.experiences[-1].context_events == context


# --- what the core must not know ---------------------------------------------------------------------------------


def test_the_core_does_not_know_whose_a_cue_is_and_never_asks_by_itself():
    calls = []
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for word in ("scent_signature", "is_self", "sound:", "scent:"):
            assert word not in text, (path, word)
        calls += [
            path for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Attribute) and node.attr == "cue_novelty"
        ]
    assert calls == []


def test_the_reaction_reads_only_the_model_and_the_last_episode():
    tree = ast.parse((SRC / "agent.py").read_text(encoding="utf-8"))
    reaction = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "cue_novelty")
    read = set()
    for node in ast.walk(reaction):
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "self":
            read.add(node.attr)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "getattr" and ast.unparse(node.args[0]) == "self":
            read.add(ast.literal_eval(node.args[1]))
    assert read == {"_last_episode", "_read_context", "plasticity", "forward_model", "_selector_actions"}
