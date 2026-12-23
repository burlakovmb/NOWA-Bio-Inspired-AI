"""Issue #56 part 2: eat/drink relief and groom/rest calming are rates."""

from __future__ import annotations

import pytest

import colony_agent as colony_agent_module
from colony_agent import (
    DRINK_RELIEF,
    EAT_RELIEF,
    HUNGER_NEED_THRESHOLD,
    SLEEP_CRITICAL_THRESHOLD,
    THIRST_AVAILABILITY_THRESHOLD,
    THIRST_NEED_THRESHOLD,
    ChinchillaAgent,
)
from config_colony import RESOURCE_CONSUMPTION_MULTIPLIER
from shared_resources import SharedResources

BITE = 0.003 * RESOURCE_CONSUMPTION_MULTIPLIER
DT_1X = 0.25
DT_5X = 1.25
DT_10X = 2.5
BOUT_S = 10.0


def _held_eater(*, seed: int = 11, action_hold: bool = True) -> ChinchillaAgent:
    agent = ChinchillaAgent(
        sex="F",
        rng_seed=seed,
        physiology_as_policy=False,
        action_hold=action_hold,
        position="bowl_pellets",
    )
    agent.colony = [agent]
    agent.resources = SharedResources(food_pellets=1.0, hay=1.0, water=1.0)
    agent.hunger = 0.95
    agent.thirst = 0.1
    agent.energy = 1.0
    agent.wakefulness.wakefulness = 0.05
    agent.is_sleeping = False
    agent.current_action = "explore"
    agent.replaced_policy_action = "eat"
    agent._food_source_preference = "food_pellets"
    agent._resource_metabolism_step = lambda _dt: None  # type: ignore[method-assign]
    agent._apply_unmet_need_cost = lambda _dt: None  # type: ignore[method-assign]
    return agent


def _held_drinker(*, seed: int = 12) -> ChinchillaAgent:
    agent = _held_eater(seed=seed)
    agent.position = "waterer"
    agent.hunger = 0.1
    agent.thirst = 0.95
    agent.replaced_policy_action = "drink"
    return agent


def _run_bout(agent: ChinchillaAgent, dt: float, duration_s: float = BOUT_S) -> None:
    elapsed = 0.0
    agent.sim_step(dt)
    elapsed += dt
    while elapsed + 1e-12 < duration_s:
        agent.sim_step(dt)
        elapsed += dt
    # The last slice may land exactly on the bout end.
    if agent._hold_commit is not None:
        agent.sim_step(dt)


def test_eat_and_drink_full_bout_relief_is_dt_invariant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    eat_relief: list[float] = []
    eat_taken: list[float] = []
    drink_relief: list[float] = []
    drink_taken: list[float] = []
    for dt in (DT_1X, DT_5X, DT_10X):
        eater = _held_eater(seed=21)
        hunger_before = eater.hunger
        food_before = float(eater.resources.food_pellets)
        _run_bout(eater, dt)
        eat_relief.append(hunger_before - eater.hunger)
        eat_taken.append(food_before - float(eater.resources.food_pellets))

        drinker = _held_drinker(seed=22)
        thirst_before = drinker.thirst
        water_before = float(drinker.resources.water)
        _run_bout(drinker, dt)
        drink_relief.append(thirst_before - drinker.thirst)
        drink_taken.append(water_before - float(drinker.resources.water))

    for relief in eat_relief:
        assert relief == pytest.approx(EAT_RELIEF, abs=1e-6)
        # A per-tick full bite would scale with 10 / dt, not stay at one relief.
        assert relief < EAT_RELIEF * 1.5
    for taken in eat_taken:
        assert taken == pytest.approx(BITE, abs=1e-9)
    for relief in drink_relief:
        assert relief == pytest.approx(DRINK_RELIEF, abs=1e-6)
    for taken in drink_taken:
        assert taken == pytest.approx(BITE, abs=1e-9)
    assert eat_relief[0] == pytest.approx(eat_relief[1], abs=1e-6)
    assert eat_relief[0] == pytest.approx(eat_relief[2], abs=1e-6)
    assert drink_taken[0] == pytest.approx(drink_taken[2], abs=1e-9)


def _run_until_hold_ends(agent: ChinchillaAgent, dt: float, *, limit_s: float = 180.0) -> None:
    elapsed = 0.0
    agent.sim_step(dt)
    elapsed += dt
    while agent._hold_commit is not None and elapsed < limit_s:
        agent.sim_step(dt)
        elapsed += dt
    assert agent._hold_commit is None


def test_long_eat_bout_stays_on_the_bowl_and_delivers_full_relief() -> None:
    """Seed 101 samples an eat bout longer than STUCK_MOVE_TIMEOUT_S.

    At dt=0.25 the old unstick walk left the bowl at 10 s, so the meal
    finished short of EAT_RELIEF. The same seed at 5x and 10x already
    integrated to one relief.
    """
    for dt in (DT_1X, DT_5X, DT_10X):
        agent = _held_eater(seed=101)
        hunger_before = agent.hunger
        food_before = float(agent.resources.food_pellets)
        agent.sim_step(dt)
        duration = float(agent._hold_bout_duration_s or 0.0)
        assert duration > 10.0
        while agent._hold_commit is not None and agent.sim_time < duration + 5.0:
            assert agent.position == "bowl_pellets"
            agent.sim_step(dt)
        assert agent._hold_commit is None
        assert agent.position == "bowl_pellets"
        assert hunger_before - agent.hunger == pytest.approx(EAT_RELIEF, abs=1e-6)
        assert food_before - float(agent.resources.food_pellets) == pytest.approx(BITE, abs=1e-9)


def test_eat_from_floor_delivers_full_relief_after_travel() -> None:
    """Seed 77 walks from floor to the bowl. Travel must not spend the meal."""
    for dt in (DT_1X, DT_5X, DT_10X):
        agent = _held_eater(seed=77)
        agent.position = "floor"
        hunger_before = agent.hunger
        food_before = float(agent.resources.food_pellets) + float(agent.resources.hay)
        _run_until_hold_ends(agent, dt)
        assert agent.position in {"bowl_pellets", "bowl_hay"}
        assert hunger_before - agent.hunger == pytest.approx(EAT_RELIEF, abs=1e-6)
        food_after = float(agent.resources.food_pellets) + float(agent.resources.hay)
        assert food_before - food_after == pytest.approx(BITE, abs=1e-9)


def test_drink_from_bars_delivers_full_relief_after_a_long_walk() -> None:
    """Seed 7 drink lasts 4.12 s. The walk from bars is longer than that."""
    for dt in (DT_1X, DT_5X, DT_10X):
        agent = _held_drinker(seed=7)
        agent.position = "bars"
        thirst_before = agent.thirst
        water_before = float(agent.resources.water)
        _run_until_hold_ends(agent, dt)
        assert agent.position == "waterer"
        assert thirst_before - agent.thirst == pytest.approx(DRINK_RELIEF, abs=1e-6)
        assert water_before - float(agent.resources.water) == pytest.approx(BITE, abs=1e-9)


def test_interrupted_eat_hold_delivers_partial_relief(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    agent = _held_eater(seed=31)
    hunger_before = agent.hunger
    food_before = float(agent.resources.food_pellets)
    agent.sim_step(DT_1X)
    relief = hunger_before - agent.hunger
    taken = food_before - float(agent.resources.food_pellets)
    # Tick 1 of a 10 s bout is 0.25/10 of the meal, not the whole relief.
    assert relief == pytest.approx(EAT_RELIEF * (DT_1X / BOUT_S), abs=1e-6)
    assert taken == pytest.approx(BITE * (DT_1X / BOUT_S), abs=1e-9)
    assert relief < EAT_RELIEF * 0.5

    agent.sim_step(DT_1X)
    agent.sim_step(DT_1X)
    relief = hunger_before - agent.hunger
    taken = food_before - float(agent.resources.food_pellets)
    expected_frac = (3.0 * DT_1X) / BOUT_S
    assert relief == pytest.approx(EAT_RELIEF * expected_frac, abs=1e-6)
    assert taken == pytest.approx(BITE * expected_frac, abs=1e-9)
    assert relief < EAT_RELIEF
    assert agent._hold_commit is not None


def test_drink_hold_stays_while_thirst_is_above_availability() -> None:
    """A rate sip can leave thirst just under 0.58 while hunger is still high.

    Hunger must not cut that drink hold, or the next second thirst is hot
    again and the animal never finishes either bout.
    """
    agent = ChinchillaAgent(
        sex="F",
        rng_seed=41,
        physiology_as_policy=True,
        action_hold=True,
        position="waterer",
    )
    agent.colony = [agent]
    agent.resources = SharedResources(food_pellets=1.0, hay=1.0, water=1.0)
    agent.hunger = 0.66
    agent.thirst = 0.55
    agent.energy = 1.0
    agent.wakefulness.wakefulness = 0.1
    agent.current_action = "drink"
    assert agent.thirst < THIRST_NEED_THRESHOLD
    assert agent.thirst >= THIRST_AVAILABILITY_THRESHOLD
    assert agent.hunger >= HUNGER_NEED_THRESHOLD
    assert agent._drive_interrupt_reason("drink", agent.hunger, agent.thirst, 0.9) is None
    assert agent._drive_interrupt_reason("drink", agent.hunger, 0.40, 0.9) == "drive:hunger"
    assert agent._drive_interrupt_reason("eat", agent.hunger, THIRST_NEED_THRESHOLD, 0.9) == "drive:thirst"


def test_action_hold_false_keeps_one_shot_eat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    agent = _held_eater(seed=32, action_hold=False)
    hunger_before = agent.hunger
    food_before = float(agent.resources.food_pellets)
    agent.sim_step(DT_1X)
    assert hunger_before - agent.hunger == pytest.approx(EAT_RELIEF)
    assert food_before - float(agent.resources.food_pellets) == pytest.approx(BITE)


def _calming_agent(action: str, *, seed: int) -> ChinchillaAgent:
    agent = ChinchillaAgent(
        sex="M",
        rng_seed=seed,
        physiology_as_policy=True,
        action_hold=True,
        position="floor",
    )
    agent.colony = [agent]
    agent.resources = SharedResources()
    agent.hunger = 0.1
    agent.thirst = 0.1
    agent.energy = 1.0
    agent.wakefulness.wakefulness = 0.05
    agent.is_sleeping = False
    agent.replaced_policy_action = action
    agent.affective_space.axes["stress"] = 0.6
    agent.affective_space.axes["valence"] = 0.0
    agent._resource_metabolism_step = lambda _dt: None  # type: ignore[method-assign]
    agent._apply_unmet_need_cost = lambda _dt: None  # type: ignore[method-assign]
    return agent


def _integrate_calming(action: str, dt: float, monkeypatch: pytest.MonkeyPatch) -> tuple[float, float]:
    monkeypatch.setattr(colony_agent_module, "sample_action_duration", lambda _action, _rng: BOUT_S)
    held = _calming_agent(action, seed=41)
    held._advance_affect_while_awake = lambda _dt: None  # type: ignore[method-assign]
    stress_before = float(held.affective_space.axes["stress"])
    valence_before = float(held.affective_space.axes["valence"])
    _run_bout(held, dt)
    return (
        stress_before - float(held.affective_space.axes["stress"]),
        float(held.affective_space.axes["valence"]) - valence_before,
    )


def test_groom_and_rest_calming_over_a_bout_is_dt_invariant(monkeypatch: pytest.MonkeyPatch) -> None:
    groom = [_integrate_calming("groom_self", dt, monkeypatch) for dt in (DT_1X, DT_5X, DT_10X)]
    rest = [_integrate_calming("rest", dt, monkeypatch) for dt in (DT_1X, DT_5X, DT_10X)]
    for stress_drop, valence_rise in groom:
        assert stress_drop == pytest.approx(groom[0][0], abs=1e-3)
        assert valence_rise == pytest.approx(groom[0][1], abs=1e-3)
        assert stress_drop > 0.0
        assert valence_rise > 0.0
    for stress_drop, _valence_rise in rest:
        assert stress_drop == pytest.approx(rest[0][0], abs=1e-3)
        assert stress_drop > 0.0

    # One-shot ACTION_HOLD=False still applies the historical impulse once.
    oneshot = _calming_agent("groom_self", seed=42)
    oneshot.action_hold = False
    oneshot._advance_affect_while_awake = lambda _dt: None  # type: ignore[method-assign]
    before = float(oneshot.affective_space.axes["stress"])
    oneshot.sim_step(DT_1X)
    assert before - float(oneshot.affective_space.axes["stress"]) == pytest.approx(groom[0][0], abs=2e-3)


def _starve(dt: float, *, seed: int = 7) -> tuple[float | None, float]:
    agent = ChinchillaAgent(
        sex="F",
        rng_seed=seed,
        physiology_as_policy=True,
        action_hold=True,
        position="floor",
    )
    agent.colony = [agent]
    agent.resources = SharedResources(food_pellets=0.0, hay=0.0, water=0.0)
    agent.hunger = 0.9
    agent.thirst = 0.9
    agent.position = "waterer"
    agent.energy = 1.0
    agent.wakefulness.wakefulness = 0.1
    agent.is_sleeping = False
    agent.affective_space.axes["stress"] = 0.0
    onset: float | None = None
    elapsed = 0.0
    while elapsed + 1e-12 < 300.0:
        # Empty bowls exhaust a free agent in seconds. Pin energy so the
        # 300 s window measures stress onset, not death.
        agent.energy = 1.0
        agent.position = "waterer"
        agent.sim_step(dt)
        elapsed += dt
        if onset is None and float(agent.affective_space.axes["stress"]) > 0.3:
            onset = elapsed
        if agent.mortality_system.is_dead():
            break
    return onset, float(agent.affective_space.axes["stress"])


def test_starvation_stress_onset_matches_at_1x_and_5x() -> None:
    onset_1x, stress_1x = _starve(DT_1X)
    onset_5x, stress_5x = _starve(DT_5X)
    assert stress_1x > 0.3
    assert stress_5x > 0.3
    assert onset_1x is not None
    assert onset_5x is not None
    assert onset_1x <= 300.0
    assert onset_5x <= 300.0
    assert abs(onset_1x - onset_5x) <= 5.0


def test_must_wake_to_drink_or_eat_on_penalty_band_unless_sleep_is_critical() -> None:
    agent = ChinchillaAgent(sex="F", rng_seed=51, physiology_as_policy=True, action_hold=True)
    agent.colony = [agent]
    agent.resources = SharedResources()
    agent.hunger = 0.1
    agent.thirst = THIRST_NEED_THRESHOLD
    agent.energy = 1.0
    agent.is_sleeping = True
    agent._sleep_entered_by_need = True
    agent.current_action = "sleep"
    agent.wakefulness.wakefulness = 0.75
    assert agent.wakefulness.wakefulness < SLEEP_CRITICAL_THRESHOLD
    assert agent._must_wake_to_drink_or_eat() is True

    agent.hunger = HUNGER_NEED_THRESHOLD
    agent.thirst = 0.1
    assert agent._must_wake_to_drink_or_eat() is True
    # A rate slice can leave hunger just under the penalty line. The animal
    # stays awake until hunger is back under availability.
    agent.hunger = HUNGER_NEED_THRESHOLD - 0.01
    assert agent._must_wake_to_drink_or_eat() is True
    agent.hunger = 0.2
    agent.thirst = 0.1
    assert agent._must_wake_to_drink_or_eat() is False

    agent.hunger = HUNGER_NEED_THRESHOLD
    agent.thirst = 0.1
    agent.is_sleeping = True
    agent._sleep_entered_by_need = True
    agent.current_action = "sleep"
    agent.sim_step(DT_1X)
    assert agent.is_sleeping is False

    critical = ChinchillaAgent(sex="M", rng_seed=52, physiology_as_policy=True, action_hold=True)
    critical.colony = [critical]
    critical.resources = SharedResources()
    critical.hunger = 0.1
    critical.thirst = 0.9
    critical.energy = 1.0
    critical.is_sleeping = True
    critical._sleep_entered_by_need = True
    critical.current_action = "sleep"
    critical.wakefulness.wakefulness = SLEEP_CRITICAL_THRESHOLD
    assert critical._must_wake_to_drink_or_eat() is False
    # Recovery on this tick can move Process S a hair under 0.9. Start
    # above the line so critical sleep still outranks thirst for the tick.
    critical.wakefulness.wakefulness = 0.95
    assert critical._must_wake_to_drink_or_eat() is False
    critical.sim_step(DT_1X)
    assert critical.is_sleeping is True
    assert critical.current_action == "sleep"
