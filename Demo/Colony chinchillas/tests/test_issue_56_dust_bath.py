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
BOUT_S = 12.0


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
    assert second.frustration_events or second.position != "dustbath"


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
    runner.run_for(1200.0, dt=0.25)
    living = [agent for agent in runner.agents if agent.agent_id in founder_ids]
    assert len(founder_ids) - len(living) == 0
    assert min(float(agent.energy) for agent in living) > 0.05
    if runner.resources.dustbath_lock is not None:
        owners = [agent for agent in runner.agents if agent.agent_id == runner.resources.dustbath_lock]
        assert owners
        assert owners[0].current_action == "dust_bath"
