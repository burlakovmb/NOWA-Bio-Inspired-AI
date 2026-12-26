"""Issue #125, phase 1: the agent learns what comes next and how much of it its own act brings.

The causes in these worlds are known to the test only. The agent gets a context, an executed act and an outcome.
"""

import math
import random
import sys
from pathlib import Path

import pytest

import error_guard
from agent import Agent
from agent_factory import AgentConfig, AgentFactory
from experience import Event, EventType
from forward_model import OUTCOME, ForwardModel, sensed_change
from genome import GenomeVector
from learning_guard import WakingLearningError, stable_fingerprint, stable_payload
from state_codec import StateFormatError
from storage import AgentStorage, read_agent_state, write_agent_state

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import bench_issue_125 as bench  # noqa: E402

ACTS = ("press", "wait", "groom")


def build(seed=1, capacity=128) -> Agent:
    factory = AgentFactory(AgentConfig(actions=list(ACTS), hippocampus_capacity=capacity))
    return factory.spawn(GenomeVector.default(), rng=random.Random(seed), rng_seed=seed)


def commit(agent, act, context, outcome=0.0, **kwargs):
    agent.commit_executed_transition(act, outcome, context_events=list(context), dt=1.0, **kwargs)
    return agent.hippocampus.experiences[-1]


def lamp_day(agent, rounds=8):
    """Pressing lights the lamp for one step. Nothing else does."""
    for _ in range(rounds):
        commit(agent, "press", ["cage"])
        commit(agent, "wait", ["cage", "lamp"])
        commit(agent, "groom", ["cage"])


def lit_by(agent, act):
    return agent.forward_model.attribution(["cage"], act, {"lamp": 1.0})["lamp"]


# --- the model ---------------------------------------------------------------------------------------------------


def test_a_change_is_what_came_and_what_went():
    assert sensed_change(["cage", "lamp"], ["cage", "bell"]) == {"bell": 1.0, "lamp": -1.0}
    assert sensed_change([], []) == {}


def test_a_cue_that_explains_the_outcome_blocks_a_new_one():
    blocked, control = ForwardModel(), ForwardModel()
    for _ in range(60):
        blocked.learn_outcome(["light"], "NO_ACTION", 1.0)
    for model in (blocked, control):
        for _ in range(60):
            model.learn_outcome(["light", "tone"], "NO_ACTION", 1.0)
    assert abs(blocked.predict(["tone"], "NO_ACTION").get(OUTCOME, 0.0)) < 0.05
    assert control.predict(["tone"], "NO_ACTION")[OUTCOME] == pytest.approx(0.5, abs=0.01)


def test_the_parts_add_up_to_the_prediction():
    model = ForwardModel()
    for act, after in (("press", ["cage", "lamp"]), ("wait", ["cage"]), ("press", ["cage", "bell"])):
        model.learn_change(["cage"], act, after)
    own, world = model.parts(["cage"], "press", ["lamp"])["lamp"]
    assert own > 0.0
    assert own + world == pytest.approx(model.predict(["cage"], "press")["lamp"])


@pytest.mark.parametrize("act", ["", "NO_ACTION", None])
def test_without_a_motor_command_the_world_did_it(act):
    model = ForwardModel()
    for _ in range(30):
        model.learn_change(["cage"], act, ["cage", "lamp"])
    assert [name for name, weights in model.rows["cage"].items() if weights] == [""]
    assert model.predict(["cage"], act)["lamp"] > 0.9
    assert model.attribution(["cage"], act, {"lamp": 1.0})["lamp"] == 0.0


@pytest.mark.parametrize("act", ["NO_ACTION", "a new act"])
def test_what_the_tried_acts_prevent_is_not_brought_by_another(act):
    """The light goes out with every act the agent knows. When it comes, nobody claims it who has not been tried."""
    model = ForwardModel()
    for _ in range(40):
        for tried in ACTS:
            model.learn_change(["cage"], tried, ["cage"])
        model.learn_change(["cage"], "NO_ACTION", ["cage", "light"])
    assert model.predict(["cage"], "NO_ACTION")["light"] > 0.6
    assert model.attribution(["cage"], act, {"light": 1.0})["light"] == 0.0


def test_what_another_act_undoes_is_not_brought_by_waiting():
    """One act switches the light off, waiting changes nothing. When the light comes on while waiting, no part claims it."""
    model = ForwardModel()
    for _ in range(40):
        model.learn_change(["cage", "light"], "press", ["cage"])
        model.learn_change(["cage"], "wait", ["cage"])
    own, world = model.parts(["cage"], "wait", ["light"])["light"]
    assert own > 0.1 and own + world == pytest.approx(0.0, abs=0.01)
    assert model.attribution(["cage"], "wait", {"light": 1.0})["light"] < 0.05
    assert model.attribution(["cage", "light"], "press", {"light": -1.0})["light"] > 0.3


@pytest.mark.parametrize("sign", [1.0, -1.0])
@pytest.mark.parametrize("world, share", [(0.0, 0.6 / 0.65), (0.3, 0.6 / 0.95), (-0.2, 0.4 / 0.45), (-0.6, 0.0), (-0.9, 0.0)])
def test_an_act_brings_at_most_what_was_expected(monkeypatch, world, share, sign):
    model = ForwardModel()
    monkeypatch.setattr(model, "parts", lambda *_: {"light": (0.6 * sign, world * sign)})
    assert model.attribution(["cage"], "press", {"light": sign})["light"] == pytest.approx(share)
    assert model.attribution(["cage"], "press", {"light": -sign})["light"] == 0.0


def test_acts_of_another_place_prove_nothing_here():
    """Only grooming happens on the shelf, so nothing tells whether it brings the thunder. The claim stays low."""
    alone, among = ForwardModel(), ForwardModel()
    rng = random.Random(1)
    for _ in range(200):
        after = ["shelf"] + ["thunder"] * (rng.random() < 0.5)
        for model in (alone, among):
            model.learn_change(["shelf"], "groom", after)
        for act in ("press", "wait", "eat", "drink", "run"):
            among.learn_change(["floor"], act, ["floor"])
    assert among.attribution(["shelf"], "groom", {"thunder": 1.0}) == alone.attribution(["shelf"], "groom", {"thunder": 1.0})
    assert alone.attribution(["shelf"], "groom", {"thunder": 1.0})["thunder"] < 0.3


@pytest.mark.parametrize("cues", [1, 12, 30, 60])
def test_a_rare_lesson_adds_up_in_a_rich_context(cues):
    model, context = ForwardModel(), [f"cue:{index}" for index in range(cues)]
    for _ in range(30):  # one lesson a night
        model.learn_change(context, "press", context + ["lamp"])
        model.close_night()
    assert 1.001 > model.predict(context, "press")["lamp"] > 0.9


def test_a_small_outcome_is_learned_among_many_cues():
    model, context = ForwardModel(), [f"cue:{index}" for index in range(13)]
    for _ in range(30):  # one lesson a night
        model.learn_outcome(context, "press", 0.05)
        model.close_night()
    assert model.predict(context, "press")[OUTCOME] > 0.045


def test_an_act_that_did_nothing_counts_as_tried_after_the_night():
    """Three acts changed nothing in the cage. The lamp comes with the fourth one."""
    slept, awake = ForwardModel(), ForwardModel()
    for model in (slept, awake):
        for act in ("wait", "groom", "eat"):
            model.learn_change(["cage"], act, ["cage"])
        if model is slept:
            model.close_night()
        for _ in range(30):
            model.learn_change(["cage"], "press", ["cage", "lamp"])
    share = slept.attribution(["cage"], "press", {"lamp": 1.0})["lamp"]
    assert share == awake.attribution(["cage"], "press", {"lamp": 1.0})["lamp"] > 0.35


def test_a_row_without_weights_goes_when_it_is_not_met():
    model = ForwardModel()
    model.capacity = 6
    for night in range(4):
        model.learn_change([f"spark:{night}"], "press", [f"spark:{night}"])
        model.close_night()
        assert len(model.last_met) == min(6, 2 * night + 2)
    assert "spark:0" not in model.rows
    for _ in range(4):
        model.close_night()
    assert model.rows == {} and model.last_met == {}


def test_cues_that_never_repeat_do_not_pile_up():
    model, largest = ForwardModel(), 0
    model.capacity = 500
    for night in range(6):
        for step in range(60):
            context = ["cage"] + [f"spark:{night}:{step}:{index}" for index in range(8)]
            model.learn_change(context, "press", ["cage"] + [f"spark:{night}:{step + 1}:{index}" for index in range(8)])
            largest = max(largest, model.size())
            assert model._new_weights <= 500
        model.close_night()
        assert model.size() <= 500
        assert sum(map(len, model.rows.values())) == len(model.last_met) <= 500
    assert largest <= 2 * 500 + 18 * 16


def test_a_change_that_nothing_predicted_is_not_ones_own():
    assert ForwardModel().attribution(["cage"], "press", {"lamp": 1.0}) == {"lamp": 0.0}


def test_the_only_act_an_agent_knows_is_still_an_act():
    """Doing nothing is one of the alternatives, so an agent that has only ever pressed can bring something about."""
    model = ForwardModel()
    for _ in range(30):
        model.learn_change(["cage"], "press", ["cage", "lamp"])
    assert 0.2 < model.attribution(["cage"], "press", {"lamp": 1.0})["lamp"] < 0.5


def test_a_faint_trace_is_not_a_claim():
    model = ForwardModel()
    model.rows = {"cage": {"press": {"lamp": 0.02}}}
    assert model.parts(["cage"], "press", ["lamp"])["lamp"] == pytest.approx((0.01, 0.01))
    assert model.attribution(["cage"], "press", {"lamp": 1.0})["lamp"] == pytest.approx(0.01 / 0.07)


def test_a_cue_counts_once_however_often_it_is_named():
    once, twice = ForwardModel(), ForwardModel()
    once.learn_change(["cage", "bell"], "press", ["lamp"])
    twice.learn_change(["cage", "bell", "cage"], "press", ["lamp", "lamp"])
    assert once.rows == twice.rows
    assert once.predict(["cage"], "press") == twice.predict(["cage", "cage"], "press")
    assert once.parts(["cage"], "press", ["lamp"]) == twice.parts(["cage", "cage"], "press", ["lamp"])


def test_a_small_error_makes_no_new_connection():
    model = ForwardModel()
    model.rows = {"cage": {"": {"lamp": 0.01}}}
    model.learn_change(["cage", "bell"], "wait", ["cage", "bell"])
    assert model.rows["bell"] == {"": {}, "wait": {}}
    assert 0.0 < model.rows["cage"][""]["lamp"] < 0.01


def test_what_followed_says_nothing_about_the_outcome():
    model = ForwardModel()
    model.learn_outcome(["cage"], "press", 1.0)
    expected = model.predict(["cage"], "press")[OUTCOME]
    model.learn_change(["cage"], "press", ["cage", "lamp"])
    assert model.predict(["cage"], "press")[OUTCOME] == expected > 0.0


def test_no_context_teaches_nothing():
    model = ForwardModel()
    model.learn_change([], "press", ["lamp"])
    model.learn_outcome([], "press", 1.0)
    assert model.rows == {}


# --- forgetting ----------------------------------------------------------------------------------------------------


def test_unused_rows_fade_and_go_and_used_ones_stay():
    model = ForwardModel()
    for _ in range(10):
        model.learn_change(["old"], "press", ["lamp"])
    before = model.rows["old"]["press"]["lamp"]
    for night in range(60):
        model.learn_change(["cage"], "press", ["cage", "bell"])
        model.close_night()
        if night == model.idle_grace_nights:
            assert model.rows["old"]["press"]["lamp"] == before
    assert set(model.rows) == {"cage"}
    assert model.last_met == {("cage", ""): 59, ("cage", "press"): 59}
    assert model.rows["cage"]["press"]["bell"] > 0.3


def test_weak_weights_go_first_and_the_capacity_holds():
    model = ForwardModel()
    for _ in range(20):
        model.learn_change(["cage"], "press", ["cage", "lamp"])
    model.learn_change(["cage"], "press", ["cage"] + [f"spark:{index}" for index in range(20)])
    model.capacity = 6
    stats = model.close_night()
    assert model.size() == stats["forward_weights"] == 6
    assert stats["forward_forgotten"] > 0
    assert "lamp" in model.rows["cage"]["press"]
    model.rows["cage"][""]["trace"] = model.weight_floor / 2
    model.close_night()
    assert "trace" not in model.rows["cage"][""]


# --- the agent -------------------------------------------------------------------------------------------------------


def test_an_episode_keeps_the_context_that_really_followed():
    agent = build()
    first = commit(agent, "press", ["cage"])
    assert not hasattr(first, "sensed_next_events")
    second = commit(agent, "wait", ["cage", "lamp"])
    assert first.sensed_next_events == ["cage", "lamp"]
    assert not hasattr(second, "sensed_next_events")


def test_a_consequence_of_the_host_is_felt_too():
    agent = build()
    first = commit(agent, "press", ["cage"], consequence=Event("click", event_type=EventType.CONSEQUENCE))
    commit(agent, "wait", ["cage"])
    assert first.sensed_next_events == ["cage", "consequence:click"]


def test_nothing_follows_the_end_of_a_life_story():
    agent = build()
    commit(agent, "press", ["cage"])
    last = commit(agent, "wait", ["cage", "lamp"], terminal=True)
    assert set(agent.last_self_attribution) == {"lamp"}
    commit(agent, "wait", ["elsewhere"])
    assert not hasattr(last, "sensed_next_events")
    assert agent.last_self_attribution == {}


def test_a_forgotten_episode_does_not_hand_its_place_to_an_older_one():
    agent = build()
    older = commit(agent, "press", ["cage"])
    commit(agent, "wait", ["cage", "lamp"])
    kept = older.sensed_next_events
    del agent.hippocampus.experiences[-1]
    commit(agent, "groom", ["cage", "bell"])
    assert older.sensed_next_events is kept


def test_the_agent_learns_in_sleep_what_its_act_brings():
    agent = build()
    lamp_day(agent)
    assert agent.forward_model.rows == {}
    assert lit_by(agent, "press") == 0.0
    for _ in range(3):
        agent.sleep(cycles=1)
        lamp_day(agent)
    assert lit_by(agent, "press") > 0.6
    assert lit_by(agent, "wait") == lit_by(agent, "groom") == 0.0
    commit(agent, "press", ["cage"])
    commit(agent, "wait", ["cage", "lamp"])
    assert agent.last_self_attribution == {"lamp": pytest.approx(lit_by(agent, "press"))}


def test_the_copy_is_of_the_act_the_body_did():
    agent = build()
    commit(agent, "press", ["cage"], 1.0, decided_action="wait", overridden=True, override_source="reflex")
    commit(agent, "press", ["cage"], 1.0, decided_action="wait", overridden=True, override_source="reflex")
    agent.sleep(cycles=1)
    assert set(agent.forward_model.rows["cage"]) == {"", "press"}


def test_a_rating_under_another_name_does_not_move_the_act():
    agent = build()
    commit(agent, "press", ["cage"])
    commit(agent, "wait", ["cage", "lamp"])
    rated = agent.hippocampus.experiences[0]
    agent.apply_feedback_to_last_experience(0.5, episode_id=rated.episode_id, action_id="groom")
    assert rated.replay_action_id == "groom"
    agent.sleep(cycles=1)
    learned = agent.forward_model.rows["cage"]
    assert "groom" not in learned and learned["press"]["lamp"] > 0.0 and learned["press"][OUTCOME] > 0.0


def test_what_the_body_did_is_claimed_and_not_what_was_decided():
    agent = build()
    for _ in range(3):
        lamp_day(agent)
        agent.sleep(cycles=1)
    commit(agent, "press", ["cage"], decided_action="wait", overridden=True, override_source="reflex")
    commit(agent, "wait", ["cage", "lamp"])
    assert agent.last_self_attribution["lamp"] > 0.5


def test_waking_life_does_not_change_the_model():
    agent = build()
    lamp_day(agent)
    agent.sleep(cycles=1)
    before = stable_payload(agent)["forward_model"]
    assert before
    lamp_day(agent)
    assert stable_payload(agent)["forward_model"] == before
    for write in (lambda m: m.learn_change(["cage"], "press", []), lambda m: m.close_night()):
        with pytest.raises(WakingLearningError):
            write(agent.forward_model)


def test_the_model_only_records(monkeypatch):
    """With and without it the agent makes the same choices and learns the same."""
    clock, lives = [0], []
    monkeypatch.setattr("time.time", lambda: clock[0])  # the core reads the wall clock (issue #14)
    for on in (True, False):
        clock[0] = 1_700_000_000
        agent = build(seed=5)
        if not on:
            agent.forward_model = None
        rng, chosen = random.Random(3), []
        for step in range(90):
            clock[0] += 1
            context = ["cage"] + ["lamp"] * (rng.random() < 0.5)
            chosen.append(agent.step(context, reward=rng.choice((-1.0, 0.2, 1.0)), dt=1.0))
            if step % 30 == 29:
                agent.sleep(cycles=2)
        payload = stable_payload(agent)
        lives.append((chosen, payload.pop("forward_model"), payload, agent._rng.getstate()))
    assert lives[0][1] and not lives[1][1]
    assert lives[0][0] == lives[1][0]
    assert lives[0][2:] == lives[1][2:]


# --- the night -------------------------------------------------------------------------------------------------------


def count_lessons(agent, monkeypatch):
    lessons = []
    for name in ("learn_change", "learn_outcome"):
        original = getattr(agent.forward_model, name)

        def counted(context, act, felt, name=name, original=original):
            lessons.append((name, act))
            return original(context, act, felt)

        monkeypatch.setattr(agent.forward_model, name, counted)
    return lessons


def test_each_transition_and_each_outcome_is_learned_once(monkeypatch):
    agent = build()
    lessons = count_lessons(agent, monkeypatch)
    commit(agent, "press", ["cage"], 1.0)
    commit(agent, "wait", ["cage", "lamp"], None)
    agent.sleep(cycles=3)
    assert lessons == [("learn_change", "press"), ("learn_outcome", "press")]
    agent.sleep(cycles=3)
    assert len(lessons) == 2
    commit(agent, "groom", ["cage"], None)  # now the last act of that day has its next context
    agent.sleep(cycles=1)
    assert lessons[2:] == [("learn_change", "wait")]
    agent.sleep(cycles=1)
    assert len(lessons) == 3
    assert agent.forward_model.night == 4


def test_a_changed_rating_is_a_new_lesson_about_the_outcome_only(monkeypatch):
    agent = build()
    lessons = count_lessons(agent, monkeypatch)
    commit(agent, "press", ["cage"], 1.0)
    commit(agent, "wait", ["cage"], None)
    agent.sleep(cycles=1)
    agent.apply_feedback_to_last_experience(-2, episode_id=agent.hippocampus.experiences[0].episode_id)
    agent.sleep(cycles=1)
    assert lessons[2:] == [("learn_outcome", "press")]


def test_a_night_that_broke_off_does_not_teach_twice(monkeypatch):
    agent = build()
    lamp_day(agent, rounds=2)
    lessons = count_lessons(agent, monkeypatch)
    with monkeypatch.context() as broken:
        broken.setattr(agent.sleep_manager, "sleep_cycle", lambda *a, **k: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            agent.sleep(cycles=1)
    taught = len(lessons)
    assert taught == 11  # six outcomes and five transitions: nothing follows the last act yet
    agent.sleep(cycles=1)
    assert len(lessons) == taught


def test_an_error_in_one_lesson_is_reported_and_the_others_stay(monkeypatch):
    agent = build()
    lamp_day(agent, rounds=2)
    original = agent.forward_model.learn_change

    def fails_for_waiting(context, act, felt):
        if act == "wait":
            raise RuntimeError("lost")
        return original(context, act, felt)

    monkeypatch.setattr(agent.forward_model, "learn_change", fails_for_waiting)
    with pytest.raises(RuntimeError, match="lost"):
        agent.sleep(cycles=1)
    monkeypatch.setenv("NOWA_STRICT_ERRORS", "0")
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    agent.sleep(cycles=1)
    assert ("Sleep forward model", RuntimeError) in error_guard._REPORTED
    assert {"press", "groom"} <= set(agent.forward_model.rows["cage"])


def test_an_error_awake_leaves_the_step_whole(monkeypatch):
    agent = build()
    first = commit(agent, "press", ["cage"])
    monkeypatch.setattr(agent.forward_model, "attribution", lambda *a: 1 / 0)
    monkeypatch.setenv("NOWA_STRICT_ERRORS", "0")
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    commit(agent, "wait", ["cage", "lamp"], 1.0)
    assert ("Agent self attribution", ZeroDivisionError) in error_guard._REPORTED
    assert agent.last_self_attribution == {}
    assert first.sensed_next_events == ["cage", "lamp"]
    assert agent.hippocampus.experiences[-1].td_outcome_committed


# --- saves ----------------------------------------------------------------------------------------------------------


def save(agent, folder, name="agent.nowa"):
    return AgentStorage(save_dir=str(folder)).save_agent(
        agent.hippocampus, agent.cortex, agent.selector, filename=name, agent=agent
    )


def load(path, agent):
    AgentStorage(save_dir=str(Path(path).parent)).load_agent(
        agent.hippocampus, agent.cortex, agent.selector, path, agent=agent
    )
    return agent


def test_a_saved_agent_goes_on_as_if_nothing_happened(tmp_path):
    agent = build()
    for _ in range(2):
        lamp_day(agent)
        agent.sleep(cycles=1)
    lamp_day(agent, rounds=2)
    twin = load(save(agent, tmp_path), build())
    assert stable_fingerprint(twin) == stable_fingerprint(agent)
    assert twin.forward_model.last_met == agent.forward_model.last_met
    for life in (agent, twin):
        commit(life, "press", ["cage"])  # follows the last act before the save
        life.sleep(cycles=1)
    assert twin.forward_model.to_dict() == agent.forward_model.to_dict()
    assert twin.forward_model.last_met == agent.forward_model.last_met


def test_an_older_save_gives_an_empty_model(tmp_path):
    path = save(build(), tmp_path)
    state = read_agent_state(path)
    del state["forward_model"], state["awaited_episode_id"]
    write_agent_state(path, state)
    lived = build()
    lamp_day(lived)
    lived.sleep(cycles=1)
    lamp_day(lived)
    assert lived.last_self_attribution
    load(path, lived)
    assert lived.last_self_attribution == {}
    assert lived.forward_model.rows == {} and lived._awaited_episode_id is None
    lamp_day(lived)
    lived.sleep(cycles=1)
    assert lived.forward_model.rows
    with pytest.raises(WakingLearningError):
        lived.forward_model.close_night()


BROKEN_SECTIONS = [
    [], 0, "", False, "text", {}, {"night": 1}, {"night": None, "rows": []}, {"night": math.inf, "rows": []},
    {"night": 1, "rows": [1]}, {"night": 1, "rows": [["cage", "press", 0, [1, 2]]]},
    {"night": 1, "rows": [["cage", "press", math.inf, {}]]}, {"night": 1, "rows": [["cage", "press", 0, {"lamp": math.nan}]]},
    {"night": "3", "rows": []}, {"night": 2.7, "rows": []}, {"night": -1, "rows": []},
    {"night": 1, "rows": [["cage", "press", "0", {}]]}, {"night": 1, "rows": [["cage", "press", 0, {"lamp": "0.5"}]]},
]


@pytest.mark.parametrize("section", BROKEN_SECTIONS, ids=repr)
def test_a_broken_section_is_refused_before_anything_is_loaded(tmp_path, section):
    lived = build()
    lamp_day(lived)
    path = save(lived, tmp_path)
    state = read_agent_state(path)
    state["forward_model"] = section
    write_agent_state(path, state)
    fresh = build()
    with pytest.raises(StateFormatError):
        load(path, fresh)
    assert fresh.hippocampus.experiences == []


def test_an_agent_without_the_model_lives_sleeps_and_saves(tmp_path):
    agent = build()
    agent.forward_model = None
    lamp_day(agent)
    agent.sleep(cycles=1)
    path = save(agent, tmp_path)
    assert "forward_model" not in read_agent_state(path)
    load(path, agent)
    assert agent.forward_model is None and agent.last_self_attribution == {}


# --- own act or the world, on known causes -----------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [0, 1])
def test_shuffled_acts_give_no_attribution(seed, monkeypatch):
    for name in ("learn_change", "learn_outcome", "attribution", "agency"):
        monkeypatch.setattr(ForwardModel, name, getattr(ForwardModel, name))  # restored after the test
    bench.shuffle_efference_copy(seed)
    row = bench.room(seed)
    assert row["own"] < 0.2 and row["own_above_other"] < 0.7  # chance is 0.5


@pytest.mark.parametrize("seed", [0, 1])
def test_own_changes_stand_out_from_those_of_the_world(seed):
    row = bench.room(seed)
    assert row["own"] > 0.5 and row["other"] < 0.25 and row["own_above_other"] > 0.9


@pytest.mark.parametrize("seed", [0, 1])
def test_thunder_is_not_ones_own_doing_and_a_trap_is(seed):
    row = bench.pain(seed)
    assert row["thunder"] < 0.05 and row["trap"] > 0.3
