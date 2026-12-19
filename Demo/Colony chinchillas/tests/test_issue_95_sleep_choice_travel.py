"""Issue #95: a cancelled sleep choice must not clear an active walk to food or water."""

from __future__ import annotations

from pathlib import Path
import random
import time

import pytest

import colony_agent as colony_agent_module
from colony_agent import (
    SLEEP_CRITICAL_THRESHOLD,
    SLEEP_WAKEFULNESS_THRESHOLD,
    ChinchillaAgent,
)
from agent import Agent
from colony_behavior_profile import UnconditionedReflex
from config_colony import RESOURCE_CONSUMPTION_MULTIPLIER
from shared_resources import SharedResources
from simulation_runner import SimulationRunner

BITE = 0.003 * RESOURCE_CONSUMPTION_MULTIPLIER


def _walker(
    *,
    position: str = "house",
    hunger: float = 0.15,
    thirst: float = 0.75,
    wakefulness: float = 0.2,
    action_hold: bool = True,
) -> ChinchillaAgent:
    resources = SharedResources()
    agent = ChinchillaAgent(
        sex="F",
        position=position,
        resources=resources,
        physiology_as_policy=True,
        action_hold=action_hold,
        rng_seed=19,
    )
    agent.colony = [agent]
    agent.hunger = hunger
    agent.thirst = thirst
    agent.energy = 1.0
    agent.wakefulness.wakefulness = wakefulness
    agent.is_sleeping = False
    agent._sleep_entered_by_need = False
    agent._food_source_preference = "food_pellets"
    agent.affective_space.axes["stress"] = 0.05
    agent.sim_time = 0.0
    agent._last_position_change_time = 0.0
    agent._decision_script: list[str] = []
    return agent


def _install_script(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(self: ChinchillaAgent, *args: object, **kwargs: object) -> str:
        Agent.step(self, *args, **kwargs)
        script = getattr(self, "_decision_script", None)
        if script:
            return str(script.pop(0))
        return "sleep"

    monkeypatch.setattr(ChinchillaAgent, "step", fake)


def test_micro_repro_without_hold_does_not_drop_walk_into_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With hold off, a 0.2 s tick choosing sleep after drink used to drop the walk into rest."""
    _install_script(monkeypatch)
    agent = _walker(
        position="house",
        hunger=0.15,
        thirst=0.75,
        wakefulness=0.80,
        action_hold=False,
    )
    agent._decision_script = ["drink", "sleep", "sleep"]

    agent.sim_step(0.2)
    assert agent._travel_action == "drink"
    assert agent.current_action == "drink"

    agent.sim_step(0.2)
    assert agent._travel_action == "drink"
    assert agent.current_action == "drink"
    assert agent.is_sleeping is False


@pytest.mark.parametrize("action_hold", [False, True])
def test_thirst_penalty_cancelled_sleep_reaches_waterer(
    monkeypatch: pytest.MonkeyPatch,
    action_hold: bool,
) -> None:
    """house -> floor -> bowl_hay -> waterer survives sleep choices cancelled by thirst."""
    _install_script(monkeypatch)
    if action_hold:
        # Force a mid-walk re-decision before the three hops complete.
        monkeypatch.setattr(
            colony_agent_module,
            "sample_action_duration",
            lambda _action, _rng: 1.25,
        )
    agent = _walker(
        position="house",
        hunger=0.15,
        thirst=0.75,
        wakefulness=0.80,
        action_hold=action_hold,
    )
    agent._decision_script = ["drink", "sleep", "sleep", "sleep"]

    agent.sim_step(1.25)
    assert agent.position == "floor"
    assert agent._travel_action == "drink"
    assert agent.current_action == "drink"
    assert agent.is_sleeping is False

    agent.sim_step(1.25)
    assert agent.position == "bowl_hay"
    assert agent._travel_action == "drink"
    assert agent.current_action == "drink"
    assert agent.is_sleeping is False

    agent.sim_step(1.25)
    assert agent.position == "waterer"
    assert agent.resources is not None
    assert agent.resources.water == pytest.approx(1.0 - BITE)
    assert agent.current_action == "drink"
    assert agent._travel_action is None


@pytest.mark.parametrize("action_hold", [False, True])
def test_pre_onset_cancelled_sleep_keeps_walk_and_reaches_waterer(
    monkeypatch: pytest.MonkeyPatch,
    action_hold: bool,
) -> None:
    """Sleep chosen below Process S onset (0.7) is quiet rest and must not drop an active walk."""
    _install_script(monkeypatch)
    if action_hold:
        monkeypatch.setattr(
            colony_agent_module,
            "sample_action_duration",
            lambda _action, _rng: 1.25,
        )
    # Thirst 0.52 is above availability (0.48) so the animal can drink, but below the
    # penalty band (0.58) so _penalty_service_action does not override "sleep" first.
    agent = _walker(
        position="house",
        hunger=0.15,
        thirst=0.52,
        wakefulness=0.25,
        action_hold=action_hold,
    )
    agent._decision_script = ["drink", "sleep", "sleep", "sleep"]

    agent.sim_step(1.25)
    assert agent.position == "floor"
    assert agent._travel_action == "drink"

    agent.sim_step(1.25)
    assert agent.position == "bowl_hay"
    assert agent._travel_action == "drink"
    assert agent.current_action == "drink"
    assert agent.is_sleeping is False

    agent.sim_step(1.25)
    assert agent.position == "waterer"
    assert agent.resources is not None
    assert agent.resources.water == pytest.approx(1.0 - BITE)
    assert agent._travel_action is None


def test_interpret_action_clears_walk_only_when_sleep_bout_starts() -> None:
    """Direct guard on _interpret_action, the second clear site in colony_agent.py."""
    thirsty = _walker(position="floor", hunger=0.15, thirst=0.75, wakefulness=0.80)
    thirsty._travel_action = "drink"
    thirsty._travel_target = "waterer"
    thirsty._travel_started_at = 1.0
    assert thirsty._sleep_choice_becomes_bout() is False
    thirsty._interpret_action("sleep")
    assert thirsty._travel_action == "drink"

    pre_onset = _walker(position="floor", hunger=0.15, thirst=0.52, wakefulness=0.30)
    pre_onset._travel_action = "drink"
    pre_onset._travel_target = "waterer"
    pre_onset._travel_started_at = 1.0
    assert pre_onset._sleep_choice_becomes_bout() is False
    pre_onset._interpret_action("sleep")
    assert pre_onset._travel_action == "drink"

    real_bout = _walker(
        position="floor",
        hunger=0.15,
        thirst=0.52,
        wakefulness=SLEEP_WAKEFULNESS_THRESHOLD + 0.05,
    )
    real_bout._travel_action = "drink"
    real_bout._travel_target = "waterer"
    real_bout._travel_started_at = 1.0
    assert real_bout._sleep_choice_becomes_bout() is True
    real_bout._interpret_action("sleep")
    assert real_bout._travel_action is None

    critical_sleep = _walker(
        position="floor",
        hunger=0.15,
        thirst=0.85,
        wakefulness=SLEEP_CRITICAL_THRESHOLD + 0.01,
    )
    critical_sleep._travel_action = "drink"
    critical_sleep._travel_target = "waterer"
    critical_sleep._travel_started_at = 1.0
    assert critical_sleep._sleep_choice_becomes_bout() is True
    executed, _, _ = critical_sleep._resolve_executed_action("sleep", [])
    assert executed == "sleep"
    assert critical_sleep._travel_action is None


def test_penalty_band_turns_cancelled_sleep_on_a_food_walk_into_drink() -> None:
    """Thirst entering the penalty band on a food walk used to drop the walk and keep a cancelled sleep."""
    walking_to_food = _walker(position="house", hunger=0.62, thirst=0.58, wakefulness=0.25)
    assert walking_to_food._begin_travel("eat")
    assert walking_to_food._sleep_choice_becomes_bout() is False
    executed, overridden, source = walking_to_food._resolve_executed_action("sleep", [])
    assert executed == "drink"
    assert overridden is True
    assert source == "homeostatic:travel_drink"
    assert walking_to_food._travel_action == "drink"

    # Critical Process S still keeps the night: a real bout is not replaced.
    critical_sleep = _walker(
        position="house",
        hunger=0.62,
        thirst=0.58,
        wakefulness=SLEEP_CRITICAL_THRESHOLD + 0.01,
    )
    assert critical_sleep._begin_travel("eat")
    assert critical_sleep._sleep_choice_becomes_bout() is True
    executed, _, _ = critical_sleep._resolve_executed_action("sleep", [])
    assert executed == "sleep"
    assert critical_sleep._travel_action is None

    # Without a walk to drop, the cancelled choice is left alone, as before.
    no_walk = _walker(position="house", hunger=0.62, thirst=0.58, wakefulness=0.25)
    executed, overridden, _ = no_walk._resolve_executed_action("sleep", [])
    assert executed == "sleep"
    assert overridden is False


@pytest.mark.parametrize("action_hold", [False, True])
def test_real_sleep_alarm_and_flee_reflex_still_clear_walk(
    monkeypatch: pytest.MonkeyPatch,
    action_hold: bool,
) -> None:
    _install_script(monkeypatch)
    if action_hold:
        monkeypatch.setattr(
            colony_agent_module,
            "sample_action_duration",
            lambda _action, _rng: 1.25,
        )
    sleeper = _walker(
        position="house",
        hunger=0.15,
        thirst=0.52,
        wakefulness=0.25,
        action_hold=action_hold,
    )
    sleeper._decision_script = ["drink", "sleep"]
    sleeper.sim_step(1.25)
    assert sleeper._travel_action == "drink"
    # Need sleep starts at 0.70 and would take the first tick. Raise Process S
    # only after the drink walk exists, so this check still sees a real bout
    # clear that walk.
    sleeper.wakefulness.wakefulness = 0.80
    sleeper.sim_step(1.25)
    assert sleeper._travel_action is None
    assert sleeper.is_sleeping is True
    assert sleeper.current_action == "sleep"

    alarmed = _walker(
        position="floor",
        hunger=0.15,
        thirst=0.75,
        wakefulness=0.25,
        action_hold=action_hold,
    )
    alarmed._resolve_executed_action("drink", ["zone:floor"])
    assert alarmed._travel_action == "drink"
    executed, _, source = alarmed._resolve_executed_action("socialize", ["alarm_call"])
    assert executed == "hide"
    assert source == "reflex:panic_hide"
    assert alarmed._travel_action is None

    fleeing = _walker(
        position="floor",
        hunger=0.15,
        thirst=0.75,
        wakefulness=0.25,
        action_hold=action_hold,
    )
    fleeing.unconditioned_reflexes = (
        UnconditionedReflex(
            reflex_id="loud_bang",
            trigger_any=("bang",),
            trigger_all=(),
            action="flee",
            priority=2.0,
            cooldown_s=0.0,
            override_exclusive=True,
        ),
    )
    fleeing._resolve_executed_action("drink", ["zone:floor"])
    assert fleeing._travel_action == "drink"
    executed, _, source = fleeing._resolve_executed_action("sleep", ["bang"])
    assert executed == "flee"
    assert source == "reflex:loud_bang"
    assert fleeing._travel_action is None


def _run_colony_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    seed: int,
    animals: int,
    duration_s: float,
    dt: float,
    action_hold: bool,
) -> dict[str, object]:
    """Seeded simulated-clock colony window at FEAR_CONTAGION_CONFLICT = 0.0."""
    monkeypatch.setattr(colony_agent_module, "FEAR_CONTAGION_CONFLICT", 0.0)
    clock = [1_700_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])

    cancelled_sleep_clears = 0
    orig_resolve = ChinchillaAgent._resolve_executed_action

    def checked_resolve(
        self: ChinchillaAgent,
        decided: str,
        context_events: list[str],
    ) -> tuple[str, bool, str | None]:
        nonlocal cancelled_sleep_clears
        before_walk = self._travel_action
        bout_ok = self._sleep_choice_becomes_bout()
        executed, overridden, source = orig_resolve(self, decided, context_events)
        if before_walk is not None and self._travel_action is None and executed == "sleep" and not bout_ok:
            cancelled_sleep_clears += 1
        return executed, overridden, source

    monkeypatch.setattr(ChinchillaAgent, "_resolve_executed_action", checked_resolve)

    rng_state = random.getstate()
    random.seed(seed)
    try:
        runner = SimulationRunner(
            death_journal_path=str(tmp_path / f"deaths-{seed}-{action_hold}.jsonl"),
            seed=seed,
        )
        for index in range(animals):
            runner.add_agent(
                ChinchillaAgent(
                    sex="F" if index % 2 == 0 else "M",
                    agent_id=f"s{seed}-a{index:02d}",
                    rng_seed=seed * 1000 + index,
                    action_hold=action_hold,
                )
            )
        founder_ids = {agent.agent_id for agent in runner.agents}
        while runner.sim_time < duration_s - 1e-9:
            clock[0] += dt
            runner.tick(dt)
        survivors = [agent for agent in runner.agents if agent.agent_id in founder_ids]
        return {
            "deaths": runner.total_deaths,
            "survivors": len(survivors),
            "min_energy": min((float(agent.energy) for agent in survivors), default=0.0),
            "cancelled_sleep_clears": cancelled_sleep_clears,
        }
    finally:
        random.setstate(rng_state)


def test_extended_2400s_colony_survives_at_zero_fear_contagion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """40 simulated minutes (4 refill days, past maturity) at fear=0 with 0 dropped walks."""
    result = _run_colony_window(
        tmp_path,
        monkeypatch,
        seed=6,
        animals=4,
        duration_s=2400.0,
        dt=0.25,
        action_hold=True,
    )
    assert result["cancelled_sleep_clears"] == 0
    assert result["deaths"] == 0
    assert result["survivors"] == 4
    assert float(result["min_energy"]) > 0.08


def test_extended_no_hold_210s_seed6_survives_past_105s_repro(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With hold off, seed 6 at fear=0 (2x the original 105 s death) survives without dropped walks."""
    result = _run_colony_window(
        tmp_path,
        monkeypatch,
        seed=6,
        animals=4,
        duration_s=210.0,
        dt=0.25,
        action_hold=False,
    )
    assert result["cancelled_sleep_clears"] == 0
    assert result["deaths"] == 0
    assert result["survivors"] == 4
    assert float(result["min_energy"]) > 0.08
