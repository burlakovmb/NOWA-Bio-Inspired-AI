"""Issue #125, phase 4: the test animal of ``tools/bench_issue_125_mirror.py`` and its cues.

The colony runs are in the QA report. Here: the cues follow the rules of perception, the reaction to them comes from
what the forward model has learned, and nothing tells the animal which cue is its own.
"""

import ast
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import bench_issue_125_mirror as mirror  # noqa: E402
from colony_agent import ChinchillaAgent  # noqa: E402

OWN, OTHER = "sound:one", "sound:two"


def animal(cls=mirror.Listener, agent_id="me", **kwargs):
    return cls(agent_id=agent_id, name=agent_id, sex="F", rng_seed=1, **kwargs)


def bout(listener, act, context):
    listener.commit_executed_transition(act, 0.0, context_events=list(context), dt=1.0)


def day(listener, cues, acts=("eat", "rest", "explore"), rounds=20):
    """Eating brings the first cue. The second comes as often, whatever the animal does."""
    own, other = cues
    rng, came = random.Random(3), []
    for _ in range(rounds):
        for act in rng.sample(acts, len(acts)):
            bout(listener, act, ["zone:floor", *came])
            came = [own] * (act == "eat") + [other] * (rng.random() < 1 / len(acts))


# --- the cues ----------------------------------------------------------------------------------------------------


def test_the_normal_colony_has_no_test_cues():
    me = animal(ChinchillaAgent)
    assert not [event for event in me._build_context_events() if event.startswith((mirror.SOUND, mirror.SCENT))]
    for path in (ROOT / "Demo" / "Colony chinchillas" / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "bench_issue_125_mirror" not in text and "sound:" not in text and "scent:" not in text, path


def test_a_sound_is_heard_from_the_next_tick_until_a_bout_opens_with_it():
    me = animal()
    me.hear("one")
    assert OWN not in me._build_context_events()  # made in this tick
    me.sim_time += 0.1
    assert OWN in me._build_context_events()
    me.sim_time += 5.0
    assert OWN in me._build_context_events()  # the bout is still going on
    me.hear("two")
    me._forget_heard()  # a bout opens
    me.sim_time += 0.1
    assert OWN not in me._build_context_events()
    assert OTHER in me._build_context_events()  # it came while the bout was opening, so it is not lost


@pytest.mark.parametrize("act, sound, trace", [("eat", 1, 0), ("rest", 0, 1), ("dust_bath", 1, 1), ("explore", 0, 0)])
def test_what_an_act_leaves_behind(act, sound, trace):
    me, used = animal(), []
    me.on_use = used.append
    me.current_action = act
    me._record_executed_action(
        dt=0.1, executed=act, reward=0.0, context_events=["zone:floor"], decided_action=act, overridden=False,
        override_source=None, novelty=0.0, conflict=0.0, intensity=1.0, commit_affect=None,
    )
    assert (len(used), len(me.traces.left)) == (sound, trace)


def test_a_trace_is_smelled_in_its_zone_until_it_fades():
    traces = mirror.Traces()
    traces.leave("house", "x", 10.0)
    assert traces.smelled("house", 10.0) == []  # left in this tick
    assert traces.smelled("house", 10.1) == ["x"]
    assert traces.smelled("floor", 10.1) == []
    assert traces.smelled("house", 10.0 + mirror.TRACE_S) == ["x"]
    assert traces.smelled("house", 10.1 + mirror.TRACE_S) == []


def test_two_traces_of_one_animal_are_one_cue():
    me = animal()
    for when in (0.0, 0.5):
        me.traces.leave(me.position, "x", when)
    me.sim_time = 1.0
    assert me._cues() == ["scent:x"]


# --- the reaction ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("cues", [(OWN, OTHER), (OTHER, OWN)])
def test_only_after_a_night_the_own_sound_is_less_new(cues):
    me = animal()
    day(me, cues)
    reaction = [me.novelty_of(cue, ["zone:floor"], "eat") for cue in cues]
    assert reaction == [mirror.STRANGE, mirror.STRANGE]
    me.sleep(cycles=1)
    own, other = (me.novelty_of(cue, ["zone:floor"], "eat") for cue in cues)
    assert own < 0.5 * mirror.STRANGE < 0.7 * mirror.STRANGE < other


def test_the_own_sound_without_the_own_act_stays_new():
    me = animal()
    day(me, (OWN, OTHER))
    me.sleep(cycles=1)
    assert me.novelty_of(OWN, ["zone:floor"], "rest") == mirror.STRANGE


def test_a_trace_is_compared_with_every_act_the_animal_knows():
    me = animal()
    day(me, ("scent:x", "scent:y"))
    me.sleep(cycles=1)
    own, other = (me.novelty_of(cue, ["zone:floor"], "explore") for cue in ("scent:x", "scent:y"))
    assert own < other


def test_without_the_model_every_cue_is_equally_new():
    me = animal()
    me.forward_model = None
    day(me, (OWN, OTHER))
    me.sleep(cycles=1)
    assert me.novelty_of(OWN, ["zone:floor"], "eat") == me.novelty_of(OTHER, ["zone:floor"], "eat") == mirror.STRANGE


def test_the_novelty_of_the_moment_is_that_of_the_newest_cue():
    me, cues = animal(), []
    me.on_cue = lambda who, cue, novelty: cues.append((cue, novelty))
    day(me, (OWN, OTHER))
    me.sleep(cycles=1)
    bout(me, "eat", ["zone:floor"])
    assert me._compute_novelty() == 0.0
    me.hear("one")
    me.sim_time += 1.0
    alone = me._compute_novelty()
    assert alone == me.novelty_of(OWN, ["zone:floor"], "eat") < mirror.STRANGE
    me.hear("two")
    me.sim_time += 1.0
    assert me._compute_novelty() == me.novelty_of(OTHER, ["zone:floor"], "eat") > alone
    assert [cue for cue, _ in cues] == [OWN, OWN, OTHER]


def test_no_reaction_reads_whose_cue_it_is():
    """Only ``__init__`` and the act of leaving a trace know the signature."""
    tree = ast.parse(Path(mirror.__file__).read_text(encoding="utf-8"))
    listener = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Listener")
    readers = {
        method.name for method in listener.body if isinstance(method, ast.FunctionDef)
        for node in ast.walk(method)
        if isinstance(node, ast.Attribute) and node.attr in ("leaves", "scent_signature", "agent_id")
    }
    assert readers == {"__init__", "_record_executed_action"}


def test_the_bench_runs():
    call = [sys.executable, mirror.__file__, "--seeds=1", "--animals=2", "--minutes=1", "--condition=swapped"]
    row = json.loads(subprocess.run(call, capture_output=True, text=True, check=True).stdout)
    assert (row["seed"], row["condition"], row["nights"]) == (1, "swapped", 0)
    assert row["bouts"] > 0 and row["scent"]["before"]["own"] == mirror.STRANGE
