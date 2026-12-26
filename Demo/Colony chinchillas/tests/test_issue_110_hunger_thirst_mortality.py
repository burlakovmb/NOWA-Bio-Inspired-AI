"""Issue #110: hunger and thirst must be able to kill, and empty resources must not pin mating."""

from __future__ import annotations

import random

import pytest

from agent_knowledge import KnownAgent
from colony_agent import (
    COLONY_BODY_STEP_S,
    FOOD_BITE_STOCK_FLOOR,
    HUNGER_CRITICAL_THRESHOLD,
    HUNGER_NEED_THRESHOLD,
    RESOURCE_MISSING_ENERGY_PENALTY_PER_S,
    SLEEP_CRITICAL_THRESHOLD,
    THIRST_CRITICAL_THRESHOLD,
    THIRST_NEED_THRESHOLD,
    WATER_MISSING_ENERGY_PENALTY_PER_S,
    WATER_SIP_STOCK_FLOOR,
    ChinchillaAgent,
)
from config_colony import MATURITY_AGE_S, RESOURCE_CONSUMPTION_MULTIPLIER
from genome import GenomeVector
from shared_resources import SharedResources
from simulation_runner import SimulationRunner


def _quiet(sex: str, seed: int) -> ChinchillaAgent:
    agent = ChinchillaAgent(sex=sex, rng_seed=seed, physiology_as_policy=True)
    agent.wakefulness.wakefulness = 0.05
    agent.energy = 0.95
    agent.hunger = 0.20
    agent.thirst = 0.20
    agent.is_sleeping = False
    agent.current_action = "explore"
    return agent


def test_crumb_and_drop_floors_still_charge_missing_resource_penalties() -> None:
    agent = _quiet("M", 110)
    agent.resources = SharedResources(
        food_pellets=0.046,
        hay=0.046,
        water=0.016,
    )
    agent.colony = [agent]
    agent.hunger = HUNGER_CRITICAL_THRESHOLD
    agent.thirst = THIRST_CRITICAL_THRESHOLD
    agent.energy = 0.80
    agent.current_action = "explore"
    agent.is_sleeping = False

    agent._resource_metabolism_step(1.0)

    food_penalty = RESOURCE_MISSING_ENERGY_PENALTY_PER_S * float(RESOURCE_CONSUMPTION_MULTIPLIER)
    water_penalty = WATER_MISSING_ENERGY_PENALTY_PER_S * float(RESOURCE_CONSUMPTION_MULTIPLIER)
    assert agent.resources.food_pellets == pytest.approx(0.046)
    assert agent.resources.hay == pytest.approx(0.046)
    assert agent.resources.water == pytest.approx(0.016)
    assert 0.046 <= FOOD_BITE_STOCK_FLOOR
    assert 0.016 <= WATER_SIP_STOCK_FLOOR
    assert agent.energy == pytest.approx(0.80 - food_penalty - water_penalty)


def test_need_band_skips_empty_resource_penalties_at_the_floors() -> None:
    agent = _quiet("F", 117)
    agent.resources = SharedResources(
        food_pellets=0.046,
        hay=0.046,
        water=0.016,
    )
    agent.colony = [agent]
    agent.hunger = (HUNGER_NEED_THRESHOLD + HUNGER_CRITICAL_THRESHOLD) / 2.0
    agent.thirst = (THIRST_NEED_THRESHOLD + THIRST_CRITICAL_THRESHOLD) / 2.0
    agent.energy = 0.80
    agent.current_action = "explore"
    agent.is_sleeping = False

    agent._resource_metabolism_step(1.0)

    assert HUNGER_NEED_THRESHOLD <= agent.hunger < HUNGER_CRITICAL_THRESHOLD
    assert THIRST_NEED_THRESHOLD <= agent.thirst < THIRST_CRITICAL_THRESHOLD
    assert agent.resources.food_pellets == pytest.approx(0.046)
    assert agent.resources.hay == pytest.approx(0.046)
    assert agent.resources.water == pytest.approx(0.016)
    assert agent.energy == pytest.approx(0.80)


def test_sated_animal_skips_empty_resource_penalties_at_the_floors() -> None:
    agent = _quiet("F", 115)
    agent.resources = SharedResources(
        food_pellets=0.046,
        hay=0.046,
        water=0.016,
    )
    agent.colony = [agent]
    agent.hunger = 0.20
    agent.thirst = 0.20
    agent.energy = 0.80
    agent.current_action = "explore"
    agent.is_sleeping = False

    agent._resource_metabolism_step(1.0)

    assert agent.resources.food_pellets == pytest.approx(0.046)
    assert agent.resources.hay == pytest.approx(0.046)
    assert agent.resources.water == pytest.approx(0.016)
    assert agent.energy == pytest.approx(0.80)
    assert agent.hunger < HUNGER_NEED_THRESHOLD
    assert agent.thirst < THIRST_NEED_THRESHOLD


def test_dry_waterer_does_not_waive_thirst_cost_for_a_failed_drink() -> None:
    agent = _quiet("F", 111)
    agent.resources = SharedResources(food_pellets=0.70, hay=0.40, water=0.016)
    agent.colony = [agent]
    agent.hunger = 0.40
    agent.thirst = 0.90
    agent.energy = 0.80
    agent.current_action = "drink"
    agent._water_acquired_this_tick = False

    agent._apply_unmet_need_cost(1.0)

    assert agent.energy == pytest.approx(0.80 - 0.025)


def test_empty_bowls_do_not_waive_hunger_cost_for_a_failed_eat() -> None:
    agent = _quiet("M", 112)
    agent.resources = SharedResources(food_pellets=0.046, hay=0.046, water=0.70)
    agent.colony = [agent]
    agent.hunger = 0.90
    agent.thirst = 0.20
    agent.energy = 0.80
    agent.current_action = "eat"
    agent._food_acquired_this_tick = False

    agent._apply_unmet_need_cost(1.0)

    assert agent.energy == pytest.approx(0.80 - 0.020)


def _rest_times_during_body_step(agent: ChinchillaAgent) -> list[float]:
    runtime = agent.init_autonomous_runtime()
    assert runtime is not None
    energy_system = runtime.energy_system
    original = energy_system.update
    seen: list[float] = []

    def _record(
        tick_dt: float,
        cognitive_load: float = 1.0,
        rest_time: float = 0.0,
        _orig=original,
    ):
        seen.append(float(rest_time))
        return _orig(tick_dt, cognitive_load=cognitive_load, rest_time=rest_time)

    energy_system.update = _record
    try:
        agent._advance_autonomous_body(COLONY_BODY_STEP_S)
    finally:
        energy_system.update = original
    return seen


def test_critical_need_blocks_awake_rest_recovery() -> None:
    runner = SimulationRunner(seed=3, allow_births=False)
    runner._refill_enabled = False
    agent = _quiet("F", 113)
    runner.add_agent(agent)
    runner.resources.water = 0.016
    runner.resources.food_pellets = 0.70
    runner.resources.hay = 0.40
    agent.hunger = 0.30
    agent.thirst = 0.90
    agent.is_sleeping = False
    agent.init_autonomous_runtime()
    agent.energy = 0.70
    start = float(agent.energy)

    rest_times = _rest_times_during_body_step(agent)
    assert rest_times
    assert all(rest == 0.0 for rest in rest_times)

    for _ in range(24):
        runner.tick(0.5)
        runner.resources.water = 0.016

    assert float(agent.energy) < start - 0.05
    assert float(agent.energy) < 0.70


def test_need_band_does_not_force_awake_rest_to_zero() -> None:
    agent = _quiet("M", 118)
    agent.resources = SharedResources(food_pellets=0.70, hay=0.40, water=0.016)
    agent.colony = [agent]
    agent.hunger = 0.30
    agent.thirst = (THIRST_NEED_THRESHOLD + THIRST_CRITICAL_THRESHOLD) / 2.0
    agent.is_sleeping = False
    agent.current_action = "explore"
    agent.init_autonomous_runtime()
    agent.energy = 0.70

    assert THIRST_NEED_THRESHOLD <= agent.thirst < THIRST_CRITICAL_THRESHOLD
    assert agent._penalty_band_open() is True
    assert agent._critical_need_open() is False
    rest_times = _rest_times_during_body_step(agent)
    assert rest_times
    assert any(rest > 0.0 for rest in rest_times)


def test_animal_without_drinkable_water_loses_energy_and_dies() -> None:
    runner = SimulationRunner(seed=4, allow_births=False)
    runner._refill_enabled = False
    agent = _quiet("M", 114)
    runner.add_agent(agent)
    runner.resources.water = 0.016
    runner.resources.food_pellets = 0.80
    runner.resources.hay = 0.80
    agent.hunger = 0.70
    agent.thirst = 0.90
    agent.energy = 0.95
    start = float(agent.energy)
    lowest = start

    for _ in range(400):
        runner.tick(0.5)
        runner.resources.water = min(float(runner.resources.water), 0.016)
        lowest = min(lowest, float(agent.energy))
        if agent.mortality_system.is_dead():
            break

    assert lowest < start
    assert agent.mortality_system.is_dead()
    assert agent.mortality_system.cause_of_death == "exhaustion"


def test_need_band_thirst_without_water_survives_the_old_lethal_window() -> None:
    runner = SimulationRunner(seed=8, allow_births=False)
    runner._refill_enabled = False
    agent = _quiet("F", 119)
    runner.add_agent(agent)
    runner.resources.water = 0.016
    runner.resources.food_pellets = 0.80
    runner.resources.hay = 0.80
    agent.hunger = 0.40
    agent.thirst = 0.64
    agent.energy = 0.95
    agent.is_sleeping = False

    for _ in range(30):
        runner.tick(0.5)
        runner.resources.water = min(float(runner.resources.water), 0.016)
        agent.thirst = min(float(agent.thirst), 0.70)

    assert agent.thirst < THIRST_CRITICAL_THRESHOLD
    assert not agent.mortality_system.is_dead()
    assert float(agent.energy) > 0.50


def test_critical_thirst_wakes_unless_sleep_is_critical() -> None:
    agent = _quiet("F", 120)
    agent.resources = SharedResources()
    agent.colony = [agent]
    agent.hunger = 0.20
    agent.thirst = THIRST_CRITICAL_THRESHOLD
    agent.is_sleeping = True
    agent._sleep_entered_by_need = True
    agent.current_action = "sleep"
    agent.wakefulness.wakefulness = 0.75
    assert agent.wakefulness.wakefulness < SLEEP_CRITICAL_THRESHOLD
    assert agent._must_wake_to_drink_or_eat() is True

    agent.hunger = HUNGER_CRITICAL_THRESHOLD
    agent.thirst = 0.20
    assert agent._must_wake_to_drink_or_eat() is True

    agent.wakefulness.wakefulness = SLEEP_CRITICAL_THRESHOLD
    assert agent._must_wake_to_drink_or_eat() is False


def test_critical_thirst_at_dry_waterer_switches_to_eat_when_food_remains() -> None:
    runner = SimulationRunner(seed=5, allow_births=False)
    runner._refill_enabled = False
    agent = _quiet("F", 115)
    runner.add_agent(agent)
    runner.resources.water = 0.016
    runner.resources.food_pellets = 0.70
    runner.resources.hay = 0.04
    agent.position = "waterer"
    agent.hunger = 0.95
    agent.thirst = 0.95
    agent.energy = 0.90
    agent.current_action = "drink"
    start_energy = float(agent.energy)
    saw_eat = False
    drink_ticks = 0
    steps = 0

    for _ in range(80):
        runner.tick(0.5)
        runner.resources.water = 0.016
        steps += 1
        if agent.current_action == "eat" or agent._travel_action == "eat":
            saw_eat = True
        if agent.current_action == "drink":
            drink_ticks += 1
        if agent.mortality_system.is_dead():
            break

    assert saw_eat
    assert drink_ticks < steps
    assert float(agent.energy) < start_energy
    assert agent.thirst >= THIRST_NEED_THRESHOLD


def _pair() -> tuple[ChinchillaAgent, ChinchillaAgent, SharedResources]:
    resources = SharedResources()
    male = ChinchillaAgent(
        sex="M",
        is_mature=True,
        age=MATURITY_AGE_S + 30.0,
        position="floor",
        resources=resources,
        action_hold=False,
        rng_seed=201,
    )
    female = ChinchillaAgent(
        sex="F",
        is_mature=True,
        age=MATURITY_AGE_S + 30.0,
        position="floor",
        resources=resources,
        action_hold=False,
        rng_seed=202,
    )
    male.colony = [male, female]
    female.colony = [male, female]
    for src, dst in ((male, female), (female, male)):
        src.hunger = 0.15
        src.thirst = 0.15
        src.energy = 0.90
        src.wakefulness.wakefulness = 0.10
        src.affective_space.axes["stress"] = 0.05
        src.knowledge[dst.agent_id] = KnownAgent(
            agent_id=dst.agent_id,
            name=dst.name,
            sex=dst.sex,
            last_seen_position="floor",
            last_seen_time=0.0,
            familiarity=0.70,
            affinity=0.50,
            relationship_type="acquaintance",
        )
    assert female.heat_cycle is not None
    female.heat_cycle.phase = "estrus"
    female.heat_cycle.value = 0.85
    male.reproductive_system.reproductive_drive = 0.95
    return male, female, resources


def test_empty_bowls_do_not_block_conception_when_animals_are_sated() -> None:
    male, female, resources = _pair()
    resources.food_pellets = 0.0
    resources.hay = 0.0
    resources.water = 0.0
    male._perceive()

    assert male._can_initiate_offer("mount_display", female)
    offer_type, target = male._choose_social_offer()
    assert offer_type == "mount_display"
    assert target is female

    response = male.send_social_offer("mount_display", female)
    assert response is not None
    assert response.accepted is True
    assert female.is_pregnant is True


def test_critical_hunger_or_thirst_blocks_conception() -> None:
    male, female, resources = _pair()
    resources.food_pellets = 1.0
    resources.hay = 1.0
    resources.water = 1.0

    male.hunger = HUNGER_NEED_THRESHOLD
    male._perceive()
    assert not male._can_initiate_offer("mount_display", female)

    male.hunger = 0.15
    female.thirst = THIRST_NEED_THRESHOLD
    male._perceive()
    assert not female._is_receptive()
    assert not male._can_initiate_offer("mount_display", female)

    female.thirst = 0.15
    female.hunger = HUNGER_NEED_THRESHOLD
    response = male.send_social_offer("mount_display", female)
    assert response is not None
    assert response.accepted is False
    assert female.is_pregnant is False


def test_reproductive_share_follows_physiology_not_bowl_stock() -> None:
    agent = _quiet("F", 116)
    agent.resources = SharedResources(food_pellets=0.0, hay=0.0, water=0.0)
    agent.hunger = 0.10
    agent.thirst = 0.10
    assert agent._physiological_resource_share() == pytest.approx(0.90)

    agent.hunger = 0.70
    agent.thirst = 0.20
    assert agent._physiological_resource_share() == pytest.approx(0.30)


def test_sated_small_colony_survives_without_false_deaths() -> None:
    runner = SimulationRunner(seed=7, allow_births=False)
    genome_rng = random.Random(7)
    agents: list[ChinchillaAgent] = []
    for index in range(6):
        agent = ChinchillaAgent(
            sex="F" if index % 2 == 0 else "M",
            genome=GenomeVector.random(random.Random(7000 + index)),
            rng_seed=7000 + index,
            physiology_as_policy=True,
        )
        runner.add_agent(agent)
        agents.append(agent)
    _ = genome_rng

    for _ in range(240):
        runner.tick(0.5)

    assert runner.total_deaths == 0
    for agent in agents:
        assert not agent.mortality_system.is_dead()
        assert agent.mortality_system.cause_of_death != "exhaustion"
        assert float(agent.energy) > 0.2
