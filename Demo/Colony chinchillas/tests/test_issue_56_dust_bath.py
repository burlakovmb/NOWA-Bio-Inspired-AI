"""Issue #56 part 3: dust_bath is a held action on the exclusive dustbath."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import colony_agent as colony_agent_module
from colony_action_durations import load_action_durations, realizations_for
from colony_agent import (
    COLONY_ACTIONS,
    TRAVEL_GOAL_TIMEOUT_S,
    ChinchillaAgent,
)
from colony_storage import ColonyStorage
from shared_resources import SharedResources
from simulation_runner import SimulationRunner

DT_1X = 0.25
DT_5X = 1.25
DT_10X = 2.5
# Mechanic tests pin a length inside the dataset range [30, 90].
# Natural sampling is covered separately, without a monkeypatch.
BOUT_S = 40.0


def _bather(
    *,
    seed: int = 11,
    action_hold: bool = True,
    position: str = "dustbath",
    agent_id: str = "bath-1",
) -> ChinchillaAgent:
    agent = ChinchillaAgent(
        sex="F",
        rng_seed=seed,
        physiology_as_policy=False,
        action_hold=action_hold,
        position=position,
        agent_id=agent_id,
        name=agent_id,
    )
    agent.colony = [agent]
    agent.resources = SharedResources(food_pellets=1.0, hay=1.0, water=1.0)
    agent.hunger = 0.1
    agent.thirst = 0.1
    agent.energy = 1.0
    agent.wakefulness.wakefulness = 0.05
    agent.is_sleeping = False
    agent.current_action = "explore"
    agent.replaced_policy_action = "dust_bath"
    agent.affective_space.axes["stress"] = 0.4
    agent.affective_space.axes["valence"] = 0.0
    agent._resource_metabolism_step = lambda _dt: None  # type: ignore[method-assign]
    agent._apply_unmet_need_cost = lambda _dt: None  # type: ignore[method-assign]
    return agent


def _run_until_hold_ends(agent: ChinchillaAgent, dt: float, *, limit_s: float = 80.0) -> float:
    elapsed = 0.0
    agent.sim_step(dt)
    elapsed += dt
    while agent._hold_commit is not None and elapsed < limit_s:
        agent.sim_step(dt)
        elapsed += dt
    return elapsed


def test_dust_bath_is_a_colony_action_and_loader_range_is_30_90() -> None:
    assert "dust_bath" in COLONY_ACTIONS
    assert realizations_for("dust_bath") == ("dust_bath",)
    table = load_action_durations()
    assert table.range_for("dust_bath") == (30.0, 90.0)


def test_dust_bath_natural_duration_from_dataset_is_held_at_the_tray() -> None:
    agent = _bather(seed=3, position="dustbath")
    agent.sim_step(DT_1X)
    sampled = float(agent._hold_bout_duration_s or 0.0)
    assert 30.0 <= sampled <= 90.0
    assert agent.current_action == "dust_bath"
    assert agent.resources is not None
    assert agent.resources.dustbath_lock == agent.agent_id
    elapsed = DT_1X
    while agent._hold_commit is not None and elapsed < sampled + 2.0:
        agent.sim_step(DT_1X)
        elapsed += DT_1X
        if agent._hold_commit is not None:
            assert agent.position == "dustbath"
            assert agent.resources.dustbath_lock == agent.agent_id
    assert agent._hold_commit is None
    assert elapsed == pytest.approx(sampled, abs=DT_1X + 1e-9)
    assert agent.resources.dustbath_lock is None


def test_dust_bath_hold_runs_sampled_duration_at_the_resource(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    agent = _bather(seed=21)
    elapsed = 0.0
    agent.sim_step(DT_1X)
    elapsed += DT_1X
    assert agent.current_action == "dust_bath"
    assert agent.resources is not None
    assert agent.resources.dustbath_lock == agent.agent_id
    assert agent._hold_bout_elapsed_s == pytest.approx(DT_1X)
    while agent._hold_commit is not None and elapsed < BOUT_S + 2.0:
        agent.sim_step(DT_1X)
        elapsed += DT_1X
    assert agent._hold_commit is None
    assert elapsed == pytest.approx(BOUT_S, abs=DT_1X + 1e-9)
    assert agent.resources.dustbath_lock is None


def test_dust_bath_travel_does_not_spend_the_bout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    agent = _bather(seed=22, position="floor")
    agent.sim_step(DT_1X)
    assert agent.current_action == "dust_bath"
    if agent.position != "dustbath":
        assert agent._hold_bout_elapsed_s == pytest.approx(0.0)
        assert agent._travel_action == "dust_bath"
    arrived_at: float | None = None
    elapsed = DT_1X
    while agent.position != "dustbath" and elapsed < TRAVEL_GOAL_TIMEOUT_S:
        agent.sim_step(DT_1X)
        elapsed += DT_1X
        if agent.position != "dustbath":
            assert agent._hold_bout_elapsed_s == pytest.approx(0.0)
    assert agent.position == "dustbath"
    arrived_at = elapsed
    assert agent.resources is not None
    assert agent.resources.dustbath_lock == agent.agent_id
    while agent._hold_commit is not None and elapsed < arrived_at + BOUT_S + 2.0:
        agent.sim_step(DT_1X)
        elapsed += DT_1X
    assert agent._hold_commit is None
    assert (elapsed - arrived_at) == pytest.approx(BOUT_S, abs=DT_1X + 1e-9)
    assert agent.resources.dustbath_lock is None


def test_dust_bath_travel_timeout_clears_the_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: 40.0)
    agent = _bather(seed=23, position="bars")
    agent._move_towards_any = lambda * _args, **_kwargs: False  # type: ignore[method-assign]
    agent._maybe_move_position = lambda * _args, **_kwargs: False  # type: ignore[method-assign]
    elapsed = 0.0
    saw_travel = False
    while elapsed < TRAVEL_GOAL_TIMEOUT_S + 1.0:
        agent.sim_step(DT_1X)
        elapsed += DT_1X
        if agent._travel_action == "dust_bath":
            saw_travel = True
        if saw_travel and agent._travel_action is None:
            break
    assert saw_travel
    assert agent._travel_action is None
    assert elapsed >= TRAVEL_GOAL_TIMEOUT_S - 1e-9
    assert agent.position == "bars"
    assert agent.resources is not None
    assert agent.resources.dustbath_lock is None


def test_dust_bath_calming_is_dt_invariant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    drops: list[float] = []
    rises: list[float] = []
    for dt in (DT_1X, DT_5X, DT_10X):
        agent = _bather(seed=41)
        agent._advance_affect_while_awake = lambda _dt: None  # type: ignore[method-assign]
        stress_before = float(agent.affective_space.axes["stress"])
        valence_before = float(agent.affective_space.axes["valence"])
        _run_until_hold_ends(agent, dt)
        drops.append(stress_before - float(agent.affective_space.axes["stress"]))
        rises.append(float(agent.affective_space.axes["valence"]) - valence_before)
    for drop, rise in zip(drops, rises):
        assert drop == pytest.approx(drops[0], abs=1e-3)
        assert rise == pytest.approx(rises[0], abs=1e-3)
        assert drop > 0.0
        assert rise > 0.0


def test_second_agent_cannot_take_occupied_dustbath(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    first = _bather(seed=31, agent_id="bath-a")
    second = _bather(seed=32, agent_id="bath-b")
    resources = SharedResources()
    first.resources = resources
    second.resources = resources
    first.colony = [first]
    second.colony = [second]
    first.sim_step(DT_1X)
    assert resources.dustbath_lock == first.agent_id
    second.sim_step(DT_1X)
    assert resources.dustbath_lock == first.agent_id
    assert second.agent_id != resources.dustbath_lock
    assert "dustbath_blocked" in second.frustration_events
    assert second.current_action != "dust_bath"
    assert second.position != "dustbath"
    held = None if second._hold_commit is None else second._hold_commit.get("action")
    assert held != "dust_bath"


def test_busy_dustbath_falls_back_like_the_wheel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    owner = _bather(seed=31, agent_id="bath-a")
    waiter = _bather(seed=32, agent_id="bath-b", position="floor")
    resources = SharedResources()
    owner.resources = resources
    waiter.resources = resources
    owner.colony = [owner]
    waiter.colony = [waiter]
    owner.sim_step(DT_1X)
    assert resources.dustbath_lock == owner.agent_id
    waiter.sim_step(DT_1X)
    waiter.sim_step(DT_1X)
    assert resources.dustbath_lock == owner.agent_id
    assert waiter.current_action != "dust_bath"
    held = None if waiter._hold_commit is None else waiter._hold_commit.get("action")
    assert held != "dust_bath"
    owners = [agent_id for agent_id in (owner.agent_id, waiter.agent_id) if resources.dustbath_lock == agent_id]
    assert owners == [owner.agent_id]


def test_random_step_skips_busy_dustbath() -> None:
    agent = _bather(seed=17, position="floor")
    agent.replaced_policy_action = "explore"
    assert agent.resources is not None
    agent.resources.dustbath_lock = "other"
    agent.sim_time = 20.0
    for _ in range(80):
        agent.position = "floor"
        agent._last_position_change_time = 0.0
        agent._maybe_move_position(force=True)
        assert agent.position != "dustbath"
    agent.resources.dustbath_lock = None
    landed = set()
    for _ in range(80):
        agent.position = "floor"
        agent._last_position_change_time = 0.0
        agent._maybe_move_position(force=True)
        landed.add(agent.position)
    assert "dustbath" in landed


def test_dustbath_lock_releases_on_end_interrupt_leave_and_sleep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)

    finished = _bather(seed=51)
    _run_until_hold_ends(finished, DT_1X)
    assert finished.resources is not None
    assert finished.resources.dustbath_lock is None

    thirsty = _bather(seed=52)
    thirsty.sim_step(DT_1X)
    assert thirsty.resources is not None
    assert thirsty.resources.dustbath_lock == thirsty.agent_id
    thirsty.thirst = 0.95
    thirsty.sim_step(DT_1X)
    assert thirsty.resources.dustbath_lock is None
    assert thirsty._hold_commit is None or thirsty._hold_commit.get("action") != "dust_bath"

    panicked = _bather(seed=53)
    panicked.sim_step(DT_1X)
    assert panicked.resources is not None
    assert panicked.resources.dustbath_lock == panicked.agent_id
    panicked.affective_space.axes["stress"] = 0.95
    panicked._alarm_heard_this_tick = True
    panicked.sim_step(DT_1X)
    assert panicked.resources.dustbath_lock is None

    walker = _bather(seed=54)
    walker.sim_step(DT_1X)
    assert walker.resources is not None
    assert walker.resources.dustbath_lock == walker.agent_id
    walker._set_position("floor")
    assert walker.resources.dustbath_lock is None

    sleeper = _bather(seed=55)
    sleeper.sim_step(DT_1X)
    assert sleeper.resources is not None
    assert sleeper.resources.dustbath_lock == sleeper.agent_id
    sleeper.wakefulness.wakefulness = 0.95
    sleeper.sim_step(DT_1X)
    assert sleeper.resources.dustbath_lock is None

    hungry = _bather(seed=57)
    hungry.sim_step(DT_1X)
    assert hungry.resources is not None
    assert hungry.resources.dustbath_lock == hungry.agent_id
    hungry.hunger = 0.95
    hungry.sim_step(DT_1X)
    assert hungry.resources.dustbath_lock is None
    assert hungry._hold_commit is None or hungry._hold_commit.get("action") != "dust_bath"

    need_sleeper = _bather(seed=58)
    need_sleeper.sim_step(DT_1X)
    assert need_sleeper.resources is not None
    assert need_sleeper.resources.dustbath_lock == need_sleeper.agent_id
    need_sleeper.wakefulness.wakefulness = 0.75
    need_sleeper.sim_step(DT_1X)
    assert need_sleeper.resources.dustbath_lock is None
    assert need_sleeper.is_sleeping
    held = None if need_sleeper._hold_commit is None else need_sleeper._hold_commit.get("action")
    assert held != "dust_bath"

    dying = _bather(seed=56)
    dying.sim_step(DT_1X)
    assert dying.resources is not None
    assert dying.resources.dustbath_lock == dying.agent_id
    dying.energy = 0.0
    dying.sim_step(DT_1X)
    assert dying.resources.dustbath_lock is None
    assert dying.current_action == "dead"


def test_dust_bath_save_load_keeps_bout_and_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    runner = SimulationRunner(seed=8)
    agent = _bather(seed=8, agent_id="bath-save")
    runner.add_agent(agent)
    runner.resources = agent.resources
    agent.sim_step(DT_1X)
    assert agent.resources is not None
    assert agent.resources.dustbath_lock == agent.agent_id
    remaining = float(agent._action_hold_s)
    storage = ColonyStorage(save_dir=tmp_path)
    path = storage.save_colony(runner, "dust.json")
    loaded_runner = storage.load_colony(path)
    loaded = loaded_runner.agents[0]
    assert loaded.current_action == "dust_bath"
    assert loaded._action_hold_s == pytest.approx(remaining)
    assert loaded_runner.resources.dustbath_lock == loaded.agent_id
    loaded.sim_step(DT_1X)
    assert loaded.current_action == "dust_bath"
    assert loaded_runner.resources.dustbath_lock == loaded.agent_id


def test_old_save_without_dust_bath_still_loads(tmp_path: Path) -> None:
    runner = SimulationRunner(seed=9)
    agent = ChinchillaAgent(sex="M", rng_seed=9, name="Old", agent_id="old-save")
    runner.add_agent(agent)
    storage = ColonyStorage(save_dir=tmp_path)
    path = storage.save_colony(runner, "old.json")
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    for row in payload.get("agents", []):
        runtime = row.get("runtime") or {}
        runtime.pop("action_hold", None)
        if runtime.get("current_action") == "dust_bath":
            runtime["current_action"] = "rest"
    resources = payload.get("resources") or payload.get("shared_resources") or {}
    if isinstance(resources, dict):
        resources["dustbath_lock"] = None
    Path(path).write_text(json.dumps(payload), encoding="utf-8")
    loaded = storage.load_colony(path)
    assert loaded.agents
    assert loaded.resources.dustbath_lock is None
    loaded.agents[0].sim_step(0.25)


def test_env_dustbath_available_only_when_lock_is_free() -> None:
    agent = _bather(seed=61)
    assert agent.resources is not None
    assert "env:dustbath_available" in agent._build_context_events()
    agent.resources.dustbath_lock = "other"
    assert "env:dustbath_available" not in agent._build_context_events()
    agent.resources.dustbath_lock = agent.agent_id
    assert "env:dustbath_available" not in agent._build_context_events()
    agent.resources.dustbath_lock = None
    assert "env:dustbath_available" in agent._build_context_events()


def test_action_hold_false_applies_one_shot_dust_bath_calming(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    agent = _bather(seed=42, action_hold=False)
    agent._advance_affect_while_awake = lambda _dt: None  # type: ignore[method-assign]
    before = float(agent.affective_space.axes["stress"])
    agent.sim_step(DT_1X)
    assert agent.current_action == "dust_bath"
    oneshot_drop = before - float(agent.affective_space.axes["stress"])
    assert oneshot_drop > 0.0
    held = _bather(seed=42, action_hold=True)
    held._advance_affect_while_awake = lambda _dt: None  # type: ignore[method-assign]
    held_before = float(held.affective_space.axes["stress"])
    held.sim_step(DT_1X)
    held_drop = held_before - float(held.affective_space.axes["stress"])
    assert oneshot_drop > held_drop
    assert agent._action_hold_s == 0.0
    agent.replaced_policy_action = "explore"
    agent.sim_step(DT_1X)
    assert agent.resources is not None
    assert agent.resources.dustbath_lock is None


def test_seed42_1200s_founders_survive_with_dust_bath() -> None:
    runner = SimulationRunner(death_journal_path="/tmp/colony-dust-42.jsonl", seed=42)
    for index in range(4):
        runner.add_agent(
            ChinchillaAgent(
                sex="F" if index % 2 == 0 else "M",
                rng_seed=42 + index,
                name=f"d{index}",
                agent_id=f"dust-42-{index}",
                action_hold=True,
            )
        )
    founder_ids = {agent.agent_id for agent in runner.agents}
    visitor_ticks = 0
    dust_ticks = 0
    remaining = 1200.0
    while remaining > 0.0:
        runner.tick(DT_1X)
        remaining -= DT_1X
        lock = None if runner.resources is None else runner.resources.dustbath_lock
        for agent in runner.agents:
            if agent.current_action == "dust_bath":
                dust_ticks += 1
            if lock is not None and str(agent.position) == "dustbath" and agent.agent_id != lock:
                visitor_ticks += 1
    living = [agent for agent in runner.agents if agent.agent_id in founder_ids]
    assert len(founder_ids) - len(living) == 0
    assert min(float(agent.energy) for agent in living) > 0.05
    assert dust_ticks > 0
    # No path, including panic_hide, may stand on a tray another animal holds.
    assert visitor_ticks == 0
    if runner.resources.dustbath_lock is not None:
        owners = [agent for agent in runner.agents if agent.agent_id == runner.resources.dustbath_lock]
        assert owners
        assert owners[0].current_action == "dust_bath"


def _pin_needs(agent: ChinchillaAgent) -> None:
    agent.hunger = 0.1
    agent.thirst = 0.1
    agent.energy = 1.0
    agent.wakefulness.wakefulness = 0.05
    agent.is_sleeping = False
    agent._resource_metabolism_step = lambda _dt: None  # type: ignore[method-assign]
    agent._apply_unmet_need_cost = lambda _dt: None  # type: ignore[method-assign]


def test_mount_display_does_not_enter_busy_dustbath(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """QA round 2 repro: courtship must not stand on a tray another animal holds."""
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    runner = SimulationRunner(death_journal_path="/tmp/colony-dust-mount-busy.jsonl", seed=11)
    bather = ChinchillaAgent(
        sex="F",
        rng_seed=11,
        physiology_as_policy=False,
        action_hold=True,
        position="dustbath",
        agent_id="bath-11",
        name="bath-11",
    )
    mate = ChinchillaAgent(
        sex="M",
        rng_seed=12,
        physiology_as_policy=False,
        action_hold=True,
        position="house",
        agent_id="mate-11",
        name="mate-11",
    )
    _pin_needs(bather)
    _pin_needs(mate)
    bather.replaced_policy_action = "dust_bath"
    mate.replaced_policy_action = "mount_display"
    runner.add_agent(bather)
    runner.add_agent(mate)
    runner.tick(DT_1X)
    mate._current_mate_id = bather.agent_id
    visitor_ticks = 0
    for _ in range(40):
        mate._current_mate_id = bather.agent_id
        runner.tick(DT_1X)
        lock = None if runner.resources is None else runner.resources.dustbath_lock
        assert lock == bather.agent_id
        for agent in runner.agents:
            if lock is not None and str(agent.position) == "dustbath" and agent.agent_id != lock:
                visitor_ticks += 1
    assert visitor_ticks == 0
    assert mate.position != "dustbath"
    owners = [
        agent.agent_id
        for agent in runner.agents
        if runner.resources is not None and agent.agent_id == runner.resources.dustbath_lock
    ]
    assert owners == [bather.agent_id]


def test_mount_display_still_reaches_partner_outside_dustbath() -> None:
    runner = SimulationRunner(death_journal_path="/tmp/colony-dust-mount-free.jsonl", seed=11)
    female = ChinchillaAgent(
        sex="F",
        rng_seed=21,
        physiology_as_policy=False,
        action_hold=True,
        position="floor",
        agent_id="female-11",
        name="female-11",
    )
    male = ChinchillaAgent(
        sex="M",
        rng_seed=22,
        physiology_as_policy=False,
        action_hold=True,
        position="house",
        agent_id="male-11",
        name="male-11",
    )
    _pin_needs(female)
    _pin_needs(male)
    female.replaced_policy_action = "rest"
    male.replaced_policy_action = "mount_display"
    runner.add_agent(female)
    runner.add_agent(male)
    reached = False
    for _ in range(40):
        male._current_mate_id = female.agent_id
        runner.tick(DT_1X)
        if male.position == female.position:
            reached = True
            break
    assert reached
