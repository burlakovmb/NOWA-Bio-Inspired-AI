"""Issue #56 part 1: nominal continuous sleep episode length (colony clock)."""

from __future__ import annotations

import pytest
from wakefulness import WakefulnessState

from colony_agent import (
    SLEEP_HYSTERESIS,
    SLEEP_RECOVERY_DURATION_FACTOR,
    SLEEP_WAKEFULNESS_THRESHOLD,
    ChinchillaAgent,
    colony_expected_wake_interval_s,
)
from shared_resources import SharedResources


def _nominal_continuous_sleep_episode_sim_s() -> float:
    """Simulated seconds from sleep onset (0.7) to wake-resume threshold (0.49)."""
    wakefulness_span = SLEEP_WAKEFULNESS_THRESHOLD * (1.0 - SLEEP_HYSTERESIS)
    physiological_s = wakefulness_span / float(WakefulnessState.RECOVERY_RATE)
    return physiological_s / float(SLEEP_RECOVERY_DURATION_FACTOR)


def test_nominal_sleep_episode_length_meets_issue_56_targets() -> None:
    episode_s = _nominal_continuous_sleep_episode_sim_s()
    wake_interval_s = colony_expected_wake_interval_s()

    assert episode_s == pytest.approx(6048.0 / SLEEP_RECOVERY_DURATION_FACTOR)
    assert 540.0 <= episode_s <= 780.0
    assert episode_s >= wake_interval_s

    agent = ChinchillaAgent(sex="F", rng_seed=0)
    assert agent._sleep_recovery_duration_s(1.0) == pytest.approx(SLEEP_RECOVERY_DURATION_FACTOR)


def test_sleep_onset_at_deprivation_line_does_not_raise_process_s() -> None:
    """Onset at Process S 0.95, dt 0.1, factor 9.0: alive and pressure falls."""
    agent = ChinchillaAgent(sex="M", physiology_as_policy=False, action_hold=True)
    agent.colony = [agent]
    agent.resources = SharedResources()
    agent.hunger = 0.1
    agent.thirst = 0.1
    agent.energy = 1.0
    agent.replaced_policy_action = "rest"
    agent.wakefulness.wakefulness = 0.95

    agent.sim_step(0.1)

    assert agent.mortality_system.is_dead() is False
    assert agent.is_sleeping is True
    assert float(agent.wakefulness.wakefulness) < 0.95


def test_need_sleep_bout_holds_until_hysteresis_wake_threshold() -> None:
    """A fed, watered need bout stays asleep past 0.70 and reaches below 0.49."""
    agent = ChinchillaAgent(sex="F", rng_seed=3, physiology_as_policy=True, action_hold=True)
    agent.colony = [agent]
    agent.resources = SharedResources()
    agent.hunger = 0.1
    agent.thirst = 0.1
    agent.energy = 1.0
    agent.wakefulness.wakefulness = 0.71

    dt = 0.25
    agent.sim_step(dt)
    assert agent.is_sleeping is True
    assert agent._sleep_entered_by_need is True
    assert agent.current_action == "sleep"

    elapsed = dt
    limit_s = 780.0
    saw_below_onset = False
    while elapsed < limit_s and agent.is_sleeping:
        agent.hunger = 0.1
        agent.thirst = 0.1
        agent.sim_step(dt)
        elapsed += dt
        wake = float(agent.wakefulness.wakefulness)
        if wake < SLEEP_WAKEFULNESS_THRESHOLD:
            saw_below_onset = True
            if wake >= SLEEP_WAKEFULNESS_THRESHOLD * SLEEP_HYSTERESIS:
                assert agent.is_sleeping is True
                assert agent.current_action == "sleep"
        if wake < SLEEP_WAKEFULNESS_THRESHOLD * SLEEP_HYSTERESIS:
            break

    assert saw_below_onset is True
    assert float(agent.wakefulness.wakefulness) < SLEEP_WAKEFULNESS_THRESHOLD * SLEEP_HYSTERESIS
    assert 540.0 <= elapsed <= 780.0


def test_natural_crossing_of_onset_starts_need_sleep() -> None:
    """A well-fed agent without a genome must not stall just below Process S 0.70."""
    agent = ChinchillaAgent(sex="F", rng_seed=4, physiology_as_policy=False, action_hold=True)
    agent.colony = [agent]
    agent.resources = SharedResources()
    agent.hunger = 0.1
    agent.thirst = 0.1
    agent.energy = 1.0
    agent.genome = None
    agent.wakefulness.wakefulness = 0.69997

    agent.sim_step(0.1)

    assert agent.is_sleeping is True
    assert agent._sleep_entered_by_need is True
    assert agent.current_action == "sleep"
    # Recovery runs on the onset tick, so Process S may already be below 0.70.
    # The stall left the pre-tick value unchanged and never opened the bout.
    assert float(agent.wakefulness.wakefulness) < 0.69997

    climber = ChinchillaAgent(sex="M", rng_seed=5, physiology_as_policy=False, action_hold=True)
    climber.colony = [climber]
    climber.resources = SharedResources()
    climber.hunger = 0.1
    climber.thirst = 0.1
    climber.energy = 1.0
    climber.genome = None
    climber.wakefulness.wakefulness = 0.20
    slept = False
    for _ in range(20000):
        climber.hunger = 0.1
        climber.thirst = 0.1
        climber.sim_step(0.25)
        if climber.is_sleeping and climber._sleep_entered_by_need:
            slept = True
            break
        if float(climber.wakefulness.wakefulness) > 0.71:
            break
    assert slept is True


def test_onset_at_deprivation_line_survives_colony_steps() -> None:
    for dt in (0.1, 0.25, 2.5):
        agent = ChinchillaAgent(sex="M", physiology_as_policy=False, action_hold=True)
        agent.colony = [agent]
        agent.resources = SharedResources()
        agent.hunger = 0.1
        agent.thirst = 0.1
        agent.energy = 1.0
        agent.replaced_policy_action = "rest"
        agent.wakefulness.wakefulness = 0.95
        agent.sim_step(dt)
        assert agent.mortality_system.is_dead() is False
        assert agent.is_sleeping is True
        assert float(agent.wakefulness.wakefulness) < 0.95


def test_panic_hide_wakes_need_sleep_while_action_hold_is_on() -> None:
    agent = ChinchillaAgent(sex="M", rng_seed=6, physiology_as_policy=True, action_hold=True)
    agent.colony = [agent]
    agent.resources = SharedResources()
    agent.hunger = 0.1
    agent.thirst = 0.1
    agent.energy = 1.0
    agent.wakefulness.wakefulness = 0.72
    agent.sim_step(0.25)
    assert agent.is_sleeping is True
    assert agent._sleep_entered_by_need is True
    assert agent._action_hold_s > 0.0

    agent.affective_space.axes["stress"] = 0.95
    agent._alarm_heard_this_tick = True
    agent.sim_step(0.25)

    assert agent._hold_end_reason == "interrupted"
    assert agent.is_sleeping is False
    assert agent._sleep_entered_by_need is False
    assert agent.current_action == "hide"
