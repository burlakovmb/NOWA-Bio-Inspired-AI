"""Issue #125, phase 2: an outcome teaches the act at the share the act answers for.

``PlasticityConfig.learn_by_agency`` is off by default: the episodes get their tags and nothing else changes.
"""

import json
import random
import sys
import time
from pathlib import Path

import pytest

from agent import Agent
from agent_factory import AgentConfig, AgentFactory
from forward_model import OUTCOME, ForwardModel
from genome import GenomeVector
from intent_memory import IntentMemory
from labile_layer import PlasticityConfig
from learning_guard import learning_allowed
from storage import AgentStorage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import bench_issue_125 as bench  # noqa: E402

ACTS = ("press", "wait", "groom")


def build(learn_by_agency=True, seed=1) -> Agent:
    factory = AgentFactory(AgentConfig(actions=list(ACTS), hippocampus_capacity=128))
    agent = factory.spawn(GenomeVector.default(), rng=random.Random(seed), rng_seed=seed)
    agent.plasticity.learn_by_agency = learn_by_agency
    return agent


def commit(agent, act, context, outcome=0.0, **kwargs):
    agent.commit_executed_transition(act, outcome, context_events=list(context), dt=1.0, **kwargs)
    return agent.hippocampus.experiences[-1]


def know_the_thunder(agent, pain=-0.8):
    """The agent has learned before: thunder hurts whatever it does, and nothing comes without it."""
    with learning_allowed():
        for _ in range(40):
            for act in ACTS:
                agent.forward_model.learn_outcome(["thunder"], act, pain)
                agent.forward_model.learn_outcome(["cage"], act, 0.0)


# --- how much an act answers for ---------------------------------------------------------------------------------


def test_an_act_answers_for_what_nothing_else_explains():
    model = ForwardModel()
    assert model.agency(["cage"], "press", -0.8) == 1.0
    for _ in range(40):
        for act in ACTS:
            model.learn_outcome(["thunder"], act, -0.8)
            model.learn_outcome(["cage"], act, 0.5 if act == "press" else 0.0)
    assert model.agency(["thunder"], "press", -0.8) < 0.15
    assert model.agency(["cage"], "press", 0.5) > 0.7
    # The thunder explains a pain. It does not explain food.
    assert model.agency(["thunder"], "press", 0.5) == 1.0


@pytest.mark.parametrize("act", ["press", "NO_ACTION"])
@pytest.mark.parametrize("outcome", [-0.8, 0.5])
def test_an_act_never_compared_with_another_answers_whole(act, outcome):
    """The lamp was met with this act only, or with doing nothing only: nothing shows what comes there without it."""
    model = ForwardModel()
    for _ in range(40):
        model.learn_outcome(["lamp"], act, outcome)
        model.learn_outcome(["cage"], "wait", 0.0)
    assert not model.can_judge(["lamp"], act)
    assert model.agency(["lamp"], act, outcome) == 1.0
    assert model.agency(["lamp", "cage"], act, outcome) == 1.0


@pytest.mark.parametrize("other", ["wait", "NO_ACTION", ""])
def test_the_outcome_without_the_act_takes_its_share(other):
    """Another act, or doing nothing, shows what comes without this one."""
    comes_anyway, comes_with_the_act = ForwardModel(), ForwardModel()
    for _ in range(40):
        for model, without in ((comes_anyway, 0.8), (comes_with_the_act, 0.0)):
            model.learn_outcome(["lamp"], "press", 0.8)
            model.learn_outcome(["lamp"], other, without)
    assert comes_anyway.agency(["lamp"], "press", 0.8) < 0.3
    assert comes_with_the_act.agency(["lamp"], "press", 0.8) > 0.8
    assert ForwardModel.from_dict(json.loads(json.dumps(comes_anyway.to_dict()))).agency(
        ["lamp"], "press", 0.8) == comes_anyway.agency(["lamp"], "press", 0.8)


@pytest.mark.parametrize("context", [["lamp"], ["lamp", "lamp"], ["lamp", "a new cue"]])
def test_agency_by_hand(context):
    model = ForwardModel()
    model.rows["lamp"] = {"": {OUTCOME: 0.3}, "press": {OUTCOME: 0.5}, "wait": {OUTCOME: 0.2}, "groom": {}}
    # With the press 0.3 + 0.5 = 0.8 is expected. Whatever the agent does, at least 0.3 + 0 comes: grooming brings no more.
    assert model.agency(context, "press", 0.5) == pytest.approx(1.0 - 0.3 / (0.05 + 0.8))
    assert model.agency(context, "press", 2.0) == pytest.approx(1.0 - 0.3 / 2.0)
    assert model.agency(context, "press", -1.0) == 1.0


def test_an_act_known_to_hurt_does_not_excuse_another():
    """Grooming brings no pain here, so the pain can be avoided: both acts that bring it answer for it."""
    model = ForwardModel()
    for _ in range(40):
        for act in ACTS:
            model.learn_outcome(["cage"], act, 0.0 if act == "groom" else -0.8)
    assert min(model.agency(["cage"], act, -0.8) for act in ("press", "wait")) > 0.8


def test_the_world_explains_no_more_than_was_expected_of_it():
    """Everything is a little unpleasant here. That does not explain a strong pain."""
    model = ForwardModel()
    for _ in range(40):
        for act in ACTS:
            model.learn_outcome(["cage"], act, -0.1)
    assert model.agency(["cage"], "press", -0.1) < 0.5
    assert model.agency(["cage"], "press", -1.0) > 0.85


def test_doing_nothing_is_forgotten_as_an_act_tried_in_vain():
    model = ForwardModel()
    model.learn_outcome(["lamp"], "NO_ACTION", 0.0)
    for _ in range(ForwardModel.idle_grace_nights + 1):
        assert "NO_ACTION" in model.rows["lamp"]
        model.close_night()
    model.close_night()
    assert "lamp" not in model.rows


def test_doing_nothing_is_counted_once_in_the_own_part():
    model = ForwardModel()
    for _ in range(40):
        model.learn_outcome(["lamp"], "press", 0.8)
    before = model.parts(["lamp"], "press", [OUTCOME])[OUTCOME]
    model.learn_change(["lamp"], "NO_ACTION", ["lamp"])
    after = model.parts(["lamp"], "press", [OUTCOME])[OUTCOME]
    assert "NO_ACTION" in model.rows["lamp"] and after == before


def test_agency_and_attribution_are_shares():
    rng, model = random.Random(3), ForwardModel()
    contexts = [["cage"], ["cage", "lamp"], ["lamp", "bell"], []]
    for _ in range(300):
        model.learn_outcome(rng.choice(contexts), rng.choice(ACTS + ("NO_ACTION",)), rng.uniform(-1.0, 1.0))
    for context in contexts:
        for act in ACTS + ("NO_ACTION", "a new act"):
            for outcome in (-1.0, -0.1, 0.0, 0.1, 1.0):
                assert 0.0 <= model.attribution(context, act, {OUTCOME: outcome})[OUTCOME] < 1.0
                assert 0.0 < model.agency(context, act, outcome) <= 1.0


# --- the tags of an episode --------------------------------------------------------------------------------------


@pytest.mark.parametrize("on", [False, True])
def test_an_episode_is_tagged_with_the_agency_of_its_outcome(on):
    agent = build(on)
    know_the_thunder(agent)
    struck = commit(agent, "press", ["thunder"], -0.8)
    fed = commit(agent, "press", ["cage"], 0.5)
    assert struck.agency == agent.forward_model.agency(["thunder"], "press", -0.8) < 0.15
    assert fed.agency > 0.9


def test_an_episode_is_tagged_with_its_changes_and_the_one_in_contact():
    agent = build()
    for _ in range(8):
        commit(agent, "press", ["cage"])
        commit(agent, "wait", ["cage", "lamp"])
        commit(agent, "groom", ["cage"])
    agent.sleep(cycles=1)
    pressed = commit(agent, "press", ["cage"])
    assert not hasattr(pressed, "self_attribution") and not hasattr(pressed, "contact_at_change")
    after = commit(agent, "wait", ["cage", "lamp", "bell"], contact_id="chin-7")
    assert pressed.self_attribution == agent.last_self_attribution
    assert pressed.self_attribution["lamp"] > 0.5 and pressed.self_attribution["bell"] == 0.0
    assert pressed.contact_at_change == "chin-7"
    agent.step(["cage"], dt=1.0)
    assert after.self_attribution and not hasattr(after, "contact_at_change")


def test_the_one_in_contact_is_kept_without_a_model():
    agent = build()
    agent.forward_model = None
    first = commit(agent, "press", ["cage"])
    commit(agent, "wait", ["cage"], contact_id="chin-7")
    assert first.contact_at_change == "chin-7" and not hasattr(first, "self_attribution")


@pytest.mark.parametrize("rated_as", [None, "wait"])
def test_a_later_rating_is_shared_by_the_act_and_the_place_of_the_episode(rated_as):
    """The rating comes from another place, or names another act. The thunder explains the pain all the same."""
    agent, control = build(True), build(False)
    for each in (agent, control):
        know_the_thunder(each)
        commit(each, "press", ["thunder"], None)
        each.apply_feedback_to_last_experience(-0.8, context_events=["cage"], action_id=rated_as)
    late, whole = (each.hippocampus.experiences[-1] for each in (agent, control))
    assert late.agency == agent.forward_model.agency(["thunder"], "press", -0.8) < 0.15
    assert 0.0 < late.labile_contribution["nogo_delta"] < 0.2 * whole.labile_contribution["nogo_delta"]


def test_the_executed_act_answers_for_the_outcome_not_the_named_one():
    agent = build()
    with learning_allowed():
        for _ in range(40):
            for act in ACTS:
                agent.forward_model.learn_outcome(["cage"], act, -0.8 if act == "press" else -0.4)
    episode = commit(agent, "press", ["cage"], None)
    for rating in (-1.6, -1.0):  # after the first one the replay goes by the named act
        agent.apply_feedback_to_last_experience(rating, action_id="wait")
        press, wait = (agent.forward_model.agency(["cage"], act, rating / 2) for act in ("press", "wait"))
        assert episode.agency == press != wait


def test_a_failed_outcome_leaves_the_agency_it_had(monkeypatch):
    monkeypatch.setenv("NOWA_STRICT_ERRORS", "0")
    agent = build()
    know_the_thunder(agent)
    episode = commit(agent, "press", ["thunder"], -0.8)
    before = episode.agency
    monkeypatch.setattr(agent.labile, "apply_outcome", lambda **kwargs: 1 / 0)
    agent.apply_feedback_to_last_experience(0.9)
    assert episode.agency == before < 0.15 and episode.td_committed_reward == -0.8


@pytest.mark.parametrize("known", [[], ["cage"]])
def test_a_scene_with_something_new_is_judged_at_night(known):
    agent = build()
    if known:
        know_the_thunder(agent)
    day = [commit(agent, act, known + ["hail"], -0.8) for _ in range(8) for act in ACTS]
    assert not any(hasattr(episode, "agency") for episode in day)
    agent.sleep(cycles=1)
    kept = [episode for episode in day if episode in agent.hippocampus.experiences]
    assert kept and max(episode.agency for episode in kept) < 0.3


def test_a_new_cue_beside_a_known_cause_gets_no_lesson_of_its_own_while_awake():
    """The thunder explains the pain, whatever else is new. Where nothing is known the lesson counts whole."""
    agent, control = build(True), build(False)
    lessons = []
    for each in (agent, control):
        know_the_thunder(each)
        scenes = (["thunder", "hail"], ["hail"])
        lessons.append([commit(each, "press", scene, -0.8).labile_contribution["nogo_delta"] for scene in scenes])
        assert not any(hasattr(episode, "agency") for episode in each.hippocampus.experiences)
    (beside, alone), (beside_off, alone_off) = lessons
    assert 0.0 < beside < 0.2 * beside_off and alone == pytest.approx(alone_off, rel=0.05)


def test_the_act_of_an_episode_a_host_stored_is_read_from_its_path():
    agent = build()
    with learning_allowed():
        for _ in range(40):
            for act in ACTS:
                agent.forward_model.learn_outcome(["cage"], act, -0.8 if act == "press" else 0.0)
    episode = commit(agent, "press", ["cage"], None)
    expected = agent.forward_model.agency(["cage"], "press", -0.8)
    episode.executed_action = episode.replay_action_id = ""
    assert "action:press" in episode.path.signature()
    agent._outcome_agency(episode, -0.8)
    assert episode.agency == expected > agent.forward_model.agency(["cage"], "", -0.8)


def test_an_outcome_judged_when_it_was_felt_is_not_judged_again():
    agent = build()
    know_the_thunder(agent)
    day = [commit(agent, act, ["cage"], -0.8) for _ in range(8) for act in ACTS]
    assert min(episode.agency for episode in day) > 0.9
    felt = [episode.agency for episode in day]
    agent.sleep(cycles=2)
    assert [episode.agency for episode in day] == felt
    # The next day knows it.
    assert commit(agent, "press", ["cage"], -0.8).agency < 0.3


def test_another_rating_is_judged_anew():
    agent = build()
    episode = commit(agent, "press", ["lamp"], 0.5)
    agent.sleep(cycles=1)
    assert episode.agency == 1.0
    assert agent.apply_feedback_to_last_experience(-0.8, episode_id=agent.last_episode_id)["updated"]
    assert not hasattr(episode, "agency")  # the lamp was met with this act only: the night will see
    agent.sleep(cycles=1)
    assert episode.agency == 1.0


def test_the_tags_survive_a_save(tmp_path):
    agent = build()
    know_the_thunder(agent)
    commit(agent, "press", ["thunder"], -0.8)
    commit(agent, "wait", ["cage"], 0.0, contact_id="chin-7")
    storage = AgentStorage(save_dir=str(tmp_path))
    path = storage.save_agent(agent.hippocampus, agent.cortex, agent.selector, filename="a.nowa", agent=agent)
    fresh = build(learn_by_agency=False)
    storage.load_agent(fresh.hippocampus, fresh.cortex, fresh.selector, path, agent=fresh)
    saved, loaded = agent.hippocampus.experiences[0], fresh.hippocampus.experiences[0]
    assert loaded.agency == saved.agency < 0.15
    assert loaded.self_attribution == saved.self_attribution != {}
    assert loaded.contact_at_change == saved.contact_at_change == "chin-7"
    assert fresh.plasticity.learn_by_agency is True


# --- what learns by it -------------------------------------------------------------------------------------------


def learned(agent, act="press"):
    channel = agent.bg_action_channels[act]
    return channel.go_weight, channel.nogo_weight, channel.habit_strength


def night_after(on, context, outcome, before=know_the_thunder):
    agent = build(on)
    before(agent)
    start = learned(agent)
    episode = commit(agent, "press", context, outcome)
    waking = dict(episode.labile_contribution)
    agent.sleep(cycles=1)
    return waking, [after - earlier for after, earlier in zip(learned(agent), start)], episode, agent


def test_an_act_does_not_learn_the_pain_of_the_thunder():
    waking, night, episode, _ = night_after(True, ["thunder"], -0.8)
    waking_off, night_off, _, _ = night_after(False, ["thunder"], -0.8)
    for part, whole in ((waking["nogo_delta"], waking_off["nogo_delta"]), (night[1], night_off[1])):
        assert 0.0 < part < 0.2 * whole
    assert night_off[0] < night[0] < 0.0
    assert episode.td_committed_reward == episode.reward == -0.8  # what happened stays what happened


@pytest.mark.parametrize("times", [1, 6])
def test_an_unexpected_pain_of_ones_own_is_learned_whole(times):
    """Nothing explains it, awake or asleep, also when it comes several times and nothing else is tried in between."""
    nights = []
    for on in (True, False):
        agent = build(on)
        know_the_thunder(agent)
        start = learned(agent)
        for _ in range(times):
            waking = commit(agent, "press", ["cage"], -0.8).labile_contribution["nogo_delta"]
        agent.sleep(cycles=1)
        nights.append((waking, learned(agent)[1] - start[1]))
    assert nights[0] == pytest.approx(nights[1], rel=0.1) and min(nights[1]) > 0.0


def test_a_pain_that_comes_only_with_the_act_ends_up_its_own():
    agent = build()
    for _ in range(4):
        for _ in range(8):
            for act in ACTS:
                commit(agent, act, ["cage"], -0.8 if act == "press" else 0.0)
        agent.sleep(cycles=1)
    assert commit(agent, "press", ["cage"], -0.8).agency > 0.7


@pytest.mark.parametrize("outcome", [-0.8, 0.8])
def test_the_night_scales_the_channel_and_both_habits(outcome, monkeypatch):
    """With agency a, the night step of Go/NoGo and the rate of the habits are a times the ones without it."""
    seen = []
    keep = IntentMemory.apply_outcome
    monkeypatch.setattr(IntentMemory, "apply_outcome", lambda self, *a, **kw: (seen.append(kw), keep(self, *a, **kw))[1])

    def night(agency):
        agent = build()
        agent.bg_action_channels["press"].habit_strength = 0.5
        commit(agent, "press", ["cage"], outcome)
        agent.labile.pop_contribution(agent.last_episode_id, 0.0)
        monkeypatch.setattr(agent, "_outcome_agency", lambda *a, **kw: agency)
        start = learned(agent)
        agent.sleep_manager._apply_episode_channel_and_habit(agent.hippocampus.experiences[-1])
        return [after - earlier for after, earlier in zip(learned(agent), start)]

    with learning_allowed():
        whole, half = night(1.0), night(0.5)
    assert half == pytest.approx([0.5 * step for step in whole]) and all(whole)
    assert "agency" not in seen[-2] and seen[-1]["agency"] == 0.5


def test_a_memory_of_the_host_that_takes_no_agency_still_learns(monkeypatch):
    """It was called with an argument it does not know."""
    lessons = []

    class HostMemory:
        def apply_outcome(self, context, intent_type, outcome, affect_gain=1.0):
            lessons.append((intent_type, outcome))

    agent = build()
    commit(agent, "press", ["cage"], 0.8)
    agent.sleep_manager.intent_memory = HostMemory()
    monkeypatch.setattr(agent, "_outcome_agency", lambda *a, **kw: 0.5)
    with learning_allowed():
        agent.sleep_manager._apply_episode_channel_and_habit(agent.hippocampus.experiences[-1])
    assert lessons == [("press", 0.8)]


def test_a_habit_of_a_context_learns_at_the_share_of_the_act():
    strengths = []
    for agency in (0.0, 0.1, 1.0):
        memory = IntentMemory()
        with learning_allowed():
            memory.apply_outcome(["cage"], "press", 1.0, agency=agency)
        strengths.append(next(trace.strength for key, trace in memory.traces.items() if key.startswith("press:")))
    start, tenth, whole = strengths
    assert tenth - start == pytest.approx(0.1 * (whole - start)) and whole > start


def test_the_first_day_learns_as_without_the_setting():
    """Nothing is known yet, so nothing explains the outcome away while awake."""
    contributions = []
    for on in (False, True):
        agent = build(on)
        contributions.append([commit(agent, act, ["cage"], 0.5).labile_contribution["go_delta"] for act in ACTS])
    assert contributions[0] == contributions[1]


def test_an_error_in_the_agency_leaves_the_lesson_whole(monkeypatch):
    monkeypatch.setenv("NOWA_STRICT_ERRORS", "0")
    agent, control = build(True), build(False)
    monkeypatch.setattr(agent.forward_model, "agency", lambda *a: 1 / 0)
    broken, whole = (commit(each, "press", ["cage"], 0.5) for each in (agent, control))
    assert broken.labile_contribution["go_delta"] == whole.labile_contribution["go_delta"] > 0.0
    assert broken.td_outcome_committed and not hasattr(broken, "agency")


def test_an_agent_without_a_model_learns_every_outcome_whole():
    agent, control = build(True), build(False)
    agent.forward_model = None
    for each in (agent, control):
        for act in ACTS * 3:
            commit(each, act, ["cage"], 0.5)
        each.sleep(cycles=1)
    assert [learned(agent, act) for act in ACTS] == [learned(control, act) for act in ACTS]


# --- the setting -------------------------------------------------------------------------------------------------


def test_the_setting_is_off_and_survives_a_save():
    assert PlasticityConfig().learn_by_agency is False
    assert PlasticityConfig.from_dict({}).learn_by_agency is False
    data = json.loads(json.dumps(PlasticityConfig(learn_by_agency=True).to_dict()))
    assert PlasticityConfig.from_dict(data).learn_by_agency is True


def test_switched_off_the_tags_change_nothing(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    lives = []
    for tagged in (True, False):
        clock[0] = 1_700_000_000.0
        agent, rng, life = build(False), random.Random(5), []
        if not tagged:
            agent.forward_model = None
        for step in range(150):
            clock[0] += 1.0
            context = ["cage"] + ["thunder"] * (rng.random() < 0.3)
            act = agent.step(context, decision_only=True, dt=1.0) or "wait"
            commit(agent, act, context, -0.5 if "thunder" in context else 0.2)
            life.append(act)
            if step % 50 == 49:
                agent.sleep(cycles=2)
        lives.append((life, [learned(agent, act) for act in ACTS], agent._rng.getstate()))
    assert lives[0] == lives[1]


# --- the gate ----------------------------------------------------------------------------------------------------


def test_the_thunder_no_longer_spoils_the_foraging(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    clock[0] = 1_700_000_000.0
    worlds = ("calm", "thunder", "trap", "gift")
    off, on = (
        [bench.forage(seed, learn_by_agency=learn, worlds=worlds) for seed in range(4)] for learn in (False, True)
    )
    gain = {world: [after[world] - before[world] for before, after in zip(off, on)] for world in worlds}
    assert min(gain["thunder"]) > -0.01 and sum(gain["thunder"]) / 4 > 0.02
    assert min(gain["gift"]) > 0.0 and sum(gain["gift"]) / 4 > 0.05 and min(gain["calm"]) > 0.0
    assert max(map(abs, gain["trap"])) < 0.03  # foraging that hurts is avoided as before


def test_an_act_that_turned_bad_is_given_up_by_an_agent_that_chooses(monkeypatch):
    """An agent that chooses soon does one thing only, so little shows what comes without it."""
    clock = [0.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    calm_deltas = []
    for seed in range(2):
        clock[0] = 1_700_000_000.0
        off = bench.life(seed, learn_by_agency=False, worlds=("calm", "turns", "second"), daily=True)
        clock[0] = 1_700_000_000.0
        on = bench.life(seed, learn_by_agency=True, worlds=("calm", "turns", "second"), daily=True)
        on_day2, off_day2 = on["calm_days"][2], off["calm_days"][2]
        assert on_day2 > off_day2, f"seed={seed} calm day 2: on={on_day2} off={off_day2}"
        for day_idx in range(2, 6):
            on_d, off_d = on["calm_days"][day_idx], off["calm_days"][day_idx]
            assert on_d >= off_d - 0.005, f"seed={seed} calm day {day_idx}: on={on_d} off={off_d}"
        assert on["calm"] >= off["calm"] - 0.005, f"seed={seed} calm: on={on['calm']} off={off['calm']}"
        calm_deltas.append(on["calm"] - off["calm"])
        assert on["turns_forage"] < off["turns_forage"] + 0.05 and on["second_groom"] < off["second_groom"] + 0.05
    assert sum(calm_deltas) / 2 > 0.0
