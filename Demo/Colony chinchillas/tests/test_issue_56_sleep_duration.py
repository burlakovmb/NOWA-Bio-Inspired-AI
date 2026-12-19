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