"""Issue #125, phase 4: the test animal of ``tools/bench_issue_125_mirror.py`` and its cues.

The colony runs are in the QA report, the tests of the reaction itself in ``tests/test_issue_125_own_cues.py``. Here:
the cues follow the rules of perception, the animal gets the reaction of the core to them, and nothing tells it which
cue is its own.
"""

import ast
import json
import os
import random
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import bench_issue_125_mirror as mirror  # noqa: E402
from colony_agent import ChinchillaAgent  # noqa: E402
from forward_model import STRANGE  # noqa: E402

OWN, OTHER = "sound:one", "sound:two"


def animal(cls=mirror.Listener, agent_id="me", **kwargs):
    me = cls(agent_id=agent_id, name=agent_id, sex="F", rng_seed=1, **kwargs)
    me.plasticity.attenuate_own_cues = True
    return me


def record(listener, act, decided=None):
    """A bout opens with this act."""
    listener.current_action = act
    listener._record_executed_action(
        dt=0.1, executed=act, reward=0.0, context_events=["zone:floor"], decided_action=decided or act,
        overridden=False, override_source=None, novelty=0.0, conflict=0.0, intensity=1.0, commit_affect=None,
    )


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
        for word in ("bench_issue_125_mirror", "sound:", "scent:", "cue_novelty", "attenuate_own_cues"):
            assert word not in text, path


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
    record(me, act)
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


def test_a_mark_is_smelled_everywhere_and_by_its_animal_only():
    me, other = animal(), animal(agent_id="other")
    me.traces = other.traces = mirror.Traces()
    me.put_mark("x")
    for zone in ("floor", "house"):
        me.position = other.position = zone
        assert me._build_context_events()[-1] == "scent:x"
        assert other._cues() == []
    me.traces.leave(me.position, "x", me.sim_time)
    me.sim_time += 1.0
    assert me._cues() == ["scent:x"]  # one scent is one cue, wherever it comes from


def test_a_sham_is_a_mark_that_cannot_be_smelled():
    me = animal()
    before = me._build_context_events()
    me.put_mark(None)
    assert me.marked and me._build_context_events() == before


@pytest.mark.parametrize("act, interrupted, stays", [
    ("groom_self", False, False), ("groom_self", True, True), ("dust_bath", False, True), ("rest", False, True),
])
@pytest.mark.parametrize("scent", ["x", None])
def test_only_a_finished_grooming_takes_the_mark_off(act, interrupted, stays, scent):
    me = animal()
    me.put_mark(scent)
    record(me, act)
    assert me.marked  # the bout has only begun
    me._finish_action_hold(interrupted=interrupted)
    assert (me.marked, me.on_body) == (stays, scent if stays else None)


@pytest.mark.parametrize("asleep, by_need, marked", [(True, True, True), (True, False, False), (False, False, False)])
def test_the_bench_marks_at_the_end_of_a_real_sleep(asleep, by_need, marked):
    me = animal()
    me.is_sleeping, me._sleep_entered_by_need = asleep, by_need
    me.on_waking = lambda who: who.put_mark("x" if who.is_sleeping else "too late")
    me._wake_from_sleep()
    assert me.on_body == ("x" if marked else None) and not me.is_sleeping


# --- the reaction ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("cues", [(OWN, OTHER), (OTHER, OWN)])
def test_only_after_a_night_the_own_sound_is_less_new(cues):
    me = animal()
    day(me, cues)
    bout(me, "eat", ["zone:floor"])
    assert [me.cue_novelty(cue) for cue in cues] == [STRANGE, STRANGE]
    me.sleep(cycles=1)
    bout(me, "eat", ["zone:floor"])
    own, other = map(me.cue_novelty, cues)
    assert own < 0.5 * STRANGE < 0.7 * STRANGE < other


@pytest.mark.parametrize("scents", [("x", "y"), ("y", "x")])
def test_the_mark_of_the_own_scent_is_less_new_than_one_met_as_often_or_never(scents):
    me = animal()
    day(me, [mirror.SCENT + scent for scent in scents])
    me.sleep(cycles=1)
    bout(me, "sleep", ["zone:floor"])
    new = {}
    for scent in (None, *scents, scents[0] + "+"):
        me.put_mark(scent)
        new[scent] = me._compute_novelty()
    sham, own, met_as_often, never_met = new.values()
    assert sham == 0.0 < own < 0.5 * STRANGE < met_as_often < never_met == STRANGE  # a like name does not help


def test_the_novelty_of_the_moment_is_that_of_the_newest_cue():
    me = animal()
    day(me, (OWN, OTHER))
    me.sleep(cycles=1)
    bout(me, "eat", ["zone:floor"])
    assert me._compute_novelty() == 0.0
    me.hear("one")
    me.sim_time += 1.0
    alone = me._compute_novelty()
    assert alone == me.cue_novelty(OWN) < STRANGE
    me.hear("two")
    me.sim_time += 1.0
    assert me._compute_novelty() == me.cue_novelty(OTHER) > alone


def test_a_scent_may_be_older_than_the_last_act_and_a_sound_may_not():
    me = animal()
    day(me, (OWN, "scent:x"), acts=("eat", "rest"))
    asked = []
    me.cue_novelty = lambda cue, may_be_older=False: asked.append((cue, may_be_older)) or 0.1
    me.hear("one")
    me.put_mark("x")
    me.sim_time += 1.0
    assert me._compute_novelty() == 0.1 and asked == [(OWN, False), ("scent:x", True)]


def test_a_cue_counts_once_however_long_the_bout_does_not_open():
    me, cues = animal(), []
    me.on_cue = lambda who, cue, novelty: cues.append((cue, novelty))
    bout(me, "eat", ["zone:floor"])
    me.hear("one")
    for _ in range(5):  # an invitation to play goes on, and nobody asks the animal
        me.sim_time += 0.1
        me._compute_novelty()
    assert cues == []
    record(me, "rest")
    me.put_mark("x")
    assert me._compute_novelty() == 0.0  # the bout goes on: what comes now is met when the next one opens
    record(me, "rest")
    assert cues == [(OWN, STRANGE)]


def test_a_cue_is_as_new_as_a_stranger_of_the_colony():
    me = animal(ChinchillaAgent)
    me.perceived_others = [SimpleNamespace(category="unknown_nearby")]
    assert me._compute_novelty() == STRANGE == me.cue_novelty("scent:x")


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
    assert "CHANGED" not in {node.id for node in ast.walk(listener) if isinstance(node, ast.Name)}


def bench(*options):
    call = [sys.executable, mirror.__file__, "--seeds=1", "--animals=2", *options]
    row = json.loads(subprocess.run(call, capture_output=True, text=True, check=True).stdout)
    assert row["seed"] == 1 and row["bouts"] > 0 and row["scent"]["before"]["own"] == STRANGE
    return row["nights"], row["mark"]


def test_the_bench_runs():
    nights, mark = bench("--minutes=1", "--condition=swapped")
    assert nights == mark["marked"] == mark["choices"] == 0 and mark["new"] is None


def test_the_bench_marks_before_the_first_lesson():
    _nights, mark = bench("--minutes=26", "--mark=own", "--marked=before")
    assert mark["marked"] >= 1 and mark["new"] == STRANGE
    assert mark["choices"] < 40  # those with the mark on, not all of the day


@pytest.mark.parametrize("what, condition, weakened", [
    ("own", "on", True), ("own", "off", False), ("changed", "on", True),
])
def test_the_bench_marks_after_the_first_lesson(what, condition, weakened):
    nights, mark = bench("--minutes=30", f"--mark={what}", f"--condition={condition}")
    assert nights >= 1 and (mark["what"], mark["when"], mark["marked"]) == (what, "after", 2)
    assert (mark["new"] < STRANGE) is weakened
    assert mark["groom"] < mark["choices"]


SPY = """
import json, sys
sys.path.insert(0, sys.argv[1])
import bench_issue_125, bench_issue_125_mirror as mirror
marks, shuffled, put = [], [], mirror.Listener.put_mark
mirror.Listener.put_mark = lambda me, scent: marks.append([me.scent_signature, me.leaves, scent]) or put(me, scent)
bench_issue_125.shuffle_efference_copy = shuffled.append
mirror.run(1, 2, float(sys.argv[2]), sys.argv[3], "other", "before")
print(json.dumps([marks, shuffled]))
"""


def test_the_controls_do_what_they_say():
    def spy(minutes, condition):
        call = [sys.executable, "-c", SPY, str(ROOT / "tools"), minutes, condition]
        env = {**os.environ, "PYTHONHASHSEED": "0"}
        return json.loads(subprocess.run(call, capture_output=True, text=True, check=True, env=env).stdout)

    marks, shuffled = spy("26", "swapped")  # two animals, so the partner leaves the signature of this one
    assert marks and all(mark == signature != leaves for signature, leaves, mark in marks) and shuffled == []
    assert spy("0.1", "shuffled") == [[], [1]]


# --- the changed scent -------------------------------------------------------------------------------------------


def test_the_lots_know_how_often_two_scents_were_met_and_no_act():
    lots, draws = mirror.Lots(5, "me"), random.Random("5 me changed scent")
    fell = []
    for met_own, met_changed in [(0, 0), (1, 0), (3, 3), (4, 2), (2, 3)] * 40:
        drawn = draws.random() < mirror.CHANCE  # a number is drawn also if nothing is owed
        fell.append(lots.falls(met_own, met_changed))
        assert fell[-1] is (drawn and met_changed < met_own)
    assert 0 < sum(fell) < 80  # of the 80 that were owed
    first = {mirror.Lots(seed, who).rng.random() for seed in (5, 6) for who in ("me", "you")}
    assert len(first) == 4  # every animal of every seed has its own


@pytest.mark.parametrize("met", [(0, 9), (9, 0)])
def test_after_the_mark_the_lots_keep_their_pace_whatever_is_met(met):
    lots, draws = mirror.Lots(5, "me"), random.Random("5 me changed scent")
    fell = [lots.falls(1, 0) for _ in range(20)] + [lots.falls(1, 1) for _ in range(60)]
    lots.keep_pace()
    numbers = [draws.random() for _ in range(480)][80:]
    assert [lots.falls(*met) for _ in range(400)] == [number < sum(fell) / 80 for number in numbers]
    unused = mirror.Lots(5, "me")
    unused.keep_pace()
    assert not unused.falls(1, 0)


LIFE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import bench_issue_125_mirror as mirror
life, fell, laid, marked, paces = [], [], [], [], []
leaves, met, new = {}, {}, {}
def spy(cls, name, before):
    call = getattr(cls, name)
    def spied(*args, **kwargs):
        before(*args, **kwargs)
        return call(*args, **kwargs)
    setattr(cls, name, spied)
def opens(me, **bout):
    if not marked:
        life.append([me.agent_id, me.sim_time, bout["executed"], bout["novelty"], bout["context_events"]])
    if me.agent_id not in marked:
        leaves[me.agent_id] = mirror.SCENT + me.leaves
        met.setdefault(me.agent_id, []).extend(me.came)
spy(mirror.Listener, "_record_executed_action", opens)
spy(mirror.Listener, "put_mark", lambda me, scent: marked.append(me.agent_id))
spy(mirror.Lots, "keep_pace", lambda lots: paces.append([len(marked), sum(lots.fallen) / len(lots.fallen)]))
spy(mirror.Traces, "leave", lambda traces, zone, scent, when: laid.append(scent) if scent.endswith("+") else None)
falls = mirror.Lots.falls
mirror.Lots.falls = lambda *args: fell.append(falls(*args)) or fell[-1]
novelty = mirror.Listener.cue_novelty
def reads(me, cue, **scene):
    strange = novelty(me, cue, **scene)
    if "context_events" in scene and me.nights:
        new.setdefault(me.agent_id, {}).setdefault(cue, []).append(strange)
    return strange
mirror.Listener.cue_novelty = reads
row = mirror.run(101, 2, 27.0, sys.argv[2], sys.argv[3])
row["spied"] = [leaves, met, new]
print(json.dumps([life, [len(fell), sum(fell), len(laid)], marked, row, paces]))
"""


@pytest.fixture(scope="module")
def lives():
    """One seed with every mark, and with the signatures exchanged."""
    env = {**os.environ, "PYTHONHASHSEED": "0"}
    runs = {
        kind: subprocess.Popen([sys.executable, "-c", LIFE, str(ROOT / "tools"), *kind], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True, env=env)
        for kind in [("on", mark) for mark in mirror.MARKS] + [("swapped", "sham")]
    }
    return {kind: json.loads(run.communicate()[0]) for kind, run in runs.items()}


def test_the_changed_scent_is_met_as_often_as_the_own_one(lives):
    for _life, _lots, marked, row, _paces in lives.values():
        met = row["mark"]["met"]
        assert len(marked) == len(met["own"]) == len(met["changed"]) == 2 and min(met["own"]) >= 2
        assert all(abs(own - changed) <= 1 for own, changed in zip(met["own"], met["changed"]))


def test_the_row_says_how_often_each_scent_was_met_and_how_new_it_was(lives):
    for _life, _lots, marked, row, _paces in lives.values():
        leaves, met, new = row["spied"]
        partner = dict(zip(leaves, reversed(leaves)))
        scents = {who: {"own": own, "changed": own + "+", "other": leaves[partner[who]]} for who, own in leaves.items()}
        for whose, counted in row["mark"]["met"].items():
            assert counted == [met[who].count(scents[who][whose]) for who in marked]
        if row["mark"]["what"] == "sham":  # a scent on the body is read once more
            after = row["scent"]["after"]
            assert after["own"] != after["changed"]
            for whose in ("own", "changed"):
                read = [mirror.mean(new[who][scents[who][whose]]) for who in new]
                assert after[whose] == pytest.approx(sum(read) / len(read), abs=1e-4)


def test_the_changed_scent_does_not_follow_the_acts(lives):
    for _life, (drawn, fell, laid), _marked, row, _paces in lives.values():
        assert drawn == row["bouts"]  # one lot at the end of every bout, whatever the act was
        assert laid == fell > 0  # and nothing but the lot lays the scent
        after = {what: marking / count for what, (marking, count) in row["mark"]["after_marking"].items()}
        assert after["changed"] < 0.5 < after["own"]


def test_from_its_mark_on_the_changed_scent_keeps_its_pace(lives):
    for _life, _lots, _marked, _row, paces in lives.values():
        assert [marked for marked, _pace in paces] == [0, 1]  # each animal, at its own mark
        assert paces[0] == lives["on", "sham"][4][0] and 0.0 < paces[0][1] < mirror.CHANCE


def test_until_the_mark_the_runs_of_a_seed_are_the_same(lives):
    sham, *others = (lives["on", mark] for mark in mirror.MARKS)
    assert len(sham[0]) > 50 and any(cue.startswith(mirror.SCENT) and cue.endswith("+") for bout in sham[0]
                                     for cue in bout[-1])
    for other in others:
        assert other[0] == sham[0] and other[2][0] == sham[2][0]
        assert [met[0] for met in other[3]["mark"]["met"].values()] == [
            met[0] for met in sham[3]["mark"]["met"].values()
        ]
