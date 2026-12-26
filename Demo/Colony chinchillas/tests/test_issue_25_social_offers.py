"""Issue #25 (K08): resolve pending social offers when free; gate and cool down blocked offers."""

from __future__ import annotations

from pathlib import Path
import random
import time

import pytest

from agent_knowledge import KnownAgent
from colony_agent import ChinchillaAgent
from config_colony import MATURITY_AGE_S, OFFER_COOLDOWNS, OFFER_TIMEOUT_S
from heat_cycle import HeatCycle
from shared_resources import SharedResources
from simulation_runner import SimulationRunner


def _pair(
    *,
    action_hold: bool = False,
    affinity: float = 0.50,
    familiarity: float = 0.70,
) -> tuple[ChinchillaAgent, ChinchillaAgent, SharedResources]:
    resources = SharedResources()
    male = ChinchillaAgent(
        sex="M",
        is_mature=True,
        age=MATURITY_AGE_S + 30.0,
        position="floor",
        resources=resources,
        action_hold=action_hold,
        rng_seed=101,
    )
    female = ChinchillaAgent(
        sex="F",
        is_mature=True,
        age=MATURITY_AGE_S + 30.0,
        position="floor",
        resources=resources,
        action_hold=action_hold,
        rng_seed=102,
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
            familiarity=familiarity,
            affinity=affinity,
            relationship_type="acquaintance",
        )
    return male, female, resources


@pytest.mark.parametrize("action_hold", [False, True])
def test_pending_offer_resolves_when_busy_target_becomes_free(action_hold: bool) -> None:
    sender, target, _ = _pair(action_hold=action_hold, affinity=0.40)
    sender.replaced_policy_action = "socialize"
    target.replaced_policy_action = "socialize"

    target.current_action = "allogroom"
    target._exclusive_action_timer = 2.5

    response = sender.send_social_offer("allogroom", target)
    assert response is None
    assert sender.pending_offer is not None
    assert sender.pending_offer.offer_type == "allogroom"

    # After 1.0 s target still has 1.5 s on its exclusive timer -> still pending.
    target.sim_step(1.0)
    sender.sim_step(1.0)
    assert sender.pending_offer is not None

    # Keep them in contact and advance past 2.5 s (< OFFER_TIMEOUT_S = 10 s).
    for _ in range(3):
        target.position = "floor"
        sender.position = "floor"
        target.sim_step(1.0)
        sender.sim_step(1.0)

    assert sender.pending_offer is None
    assert "offer_timeout" not in sender.frustration_events
    sender_history = sender.knowledge[target.agent_id].interaction_history
    target_history = target.knowledge[sender.agent_id].interaction_history
    assert any(ep.interaction_type == "allogroom" and ep.outcome == "accepted" for ep in sender_history)
    assert any(ep.interaction_type == "allogroom" and ep.outcome == "accepted" for ep in target_history)
    assert sender.knowledge[target.agent_id].affinity > 0.40


@pytest.mark.parametrize("action_hold", [False, True])
def test_female_busy_in_allogroom_keeps_male_affinity_and_mates_when_free(
    action_hold: bool,
) -> None:
    """While female is busy (19 s), male skips blocked courtship, keeps affinity 0.50, and mates once she frees up."""
    male, female, _ = _pair(action_hold=action_hold, affinity=0.50)
    male.replaced_policy_action = "socialize"
    female.replaced_policy_action = "socialize"
    assert female.heat_cycle is not None
    female.heat_cycle = HeatCycle()
    female.heat_cycle.update(450.0)
    assert female.heat_cycle.phase == "estrus"
    male.reproductive_system.reproductive_drive = 0.90
    male.social_drive = 0.40  # keep allogroom off so courtship is the candidate under test
    female.social_drive = 0.20

    female.current_action = "allogroom"
    female._exclusive_action_timer = 19.0

    for _ in range(18):
        female.position = "floor"
        male.position = "floor"
        female.sim_step(1.0)
        male.sim_step(1.0)
        male.reproductive_system.reproductive_drive = 0.90
        male.energy = 0.90
        female.energy = 0.90
        male.wakefulness.wakefulness = 0.10
        female.wakefulness.wakefulness = 0.10

    assert female.is_pregnant is False
    assert "social_reject" not in male.frustration_events
    assert male.knowledge[female.agent_id].affinity >= 0.49

    # Tick 19-20: female finishes her exclusive bout and accepts mount_display.
    for _ in range(2):
        female.position = "floor"
        male.position = "floor"
        female.sim_step(1.0)
        male.sim_step(1.0)

    assert female.is_pregnant is True
    assert "social_reject" not in male.frustration_events


def test_pending_offer_times_out_when_target_stays_busy_past_timeout() -> None:
    sender, target, _ = _pair(action_hold=False, affinity=0.45)
    target.current_action = "allogroom"
    target._exclusive_action_timer = OFFER_TIMEOUT_S + 20.0

    assert sender.send_social_offer("allogroom", target) is None
    for _ in range(int(OFFER_TIMEOUT_S) + 1):
        sender.position = "floor"
        target.position = "floor"
        target.sim_step(1.0)
        sender.sim_step(1.0)

    assert sender.pending_offer is None
    assert "offer_timeout" in sender.frustration_events
    assert any(ep.outcome == "timeout" for ep in sender.knowledge[target.agent_id].interaction_history)


def test_pending_offer_drops_cleanly_on_death_or_lost_sender_precondition() -> None:
    from social_layer import PendingOffer

    male, female, _ = _pair(action_hold=False, affinity=0.55)
    assert female.heat_cycle is not None
    female.heat_cycle.phase = "estrus"
    female.heat_cycle.value = 0.85
    male.reproductive_system.reproductive_drive = 0.85

    female.current_action = "allogroom"
    female._exclusive_action_timer = 2.0
    male.pending_offer = PendingOffer("mount_display", female.agent_id, male.sim_time)

    # Male loses energy below courtship gate while waiting.
    male.energy = 0.15
    for _ in range(3):
        female.position = "floor"
        male.position = "floor"
        female.sim_step(1.0)
        male.sim_step(1.0)

    assert male.pending_offer is None
    assert female.is_pregnant is False
    assert "social_reject" not in male.frustration_events
    assert "offer_timeout" not in male.frustration_events
    assert male.knowledge[female.agent_id].affinity == pytest.approx(0.55)

    # Target dies while an offer is pending -> cleared without timeout/reject.
    sender2, target2, _ = _pair(action_hold=False, affinity=0.50)
    target2.current_action = "allogroom"
    target2._exclusive_action_timer = 5.0
    assert sender2.send_social_offer("allogroom", target2) is None
    target2.current_action = "dead"
    sender2.current_action = "socialize"
    sender2._social_step()
    assert sender2.pending_offer is None
    assert not sender2.frustration_events


def test_choose_social_offer_checks_preconditions_and_preserves_affinity_over_19_ticks() -> None:
    """Audit repro: a male unable to initiate mount_display must not retry every tick and lose 0.50 -> 0.12."""
    male, female, resources = _pair(action_hold=False, affinity=0.50)
    assert female.heat_cycle is not None
    female.heat_cycle.phase = "estrus"
    female.heat_cycle.value = 0.85
    male.reproductive_system.reproductive_drive = 0.95
    male.social_drive = 0.40  # below allogroom threshold (0.50)
    male.energy = 0.24  # below mount_display energy threshold

    for _ in range(19):
        male.sim_time += 1.0
        male._perceive()
        offer_type, _ = male._choose_social_offer()
        assert offer_type != "mount_display"
        male.current_action = "socialize"
        male._social_step()

    assert male.knowledge[female.agent_id].affinity == pytest.approx(0.50)
    assert "social_reject" not in male.frustration_events
    assert all(ep.outcome != "rejected" for ep in male.knowledge[female.agent_id].interaction_history)

    # Restore male energy, but make female non-receptive (high stress >= 0.82).
    male.energy = 0.90
    female.affective_space.axes["stress"] = 0.90
    male._perceive()
    assert male._choose_social_offer()[0] != "mount_display"

    # Empty bowls alone do not block a sated pair.
    female.affective_space.axes["stress"] = 0.05
    resources.food_pellets = 0.05
    resources.hay = 0.05
    resources.water = 0.02
    male.hunger = 0.15
    male.thirst = 0.15
    female.hunger = 0.15
    female.thirst = 0.15
    male.energy = 0.90
    female.energy = 0.90
    male._perceive()
    assert male._choose_social_offer()[0] == "mount_display"

    # Critical hunger of the initiator blocks mating even when bowls are full.
    resources.food_pellets = 1.0
    resources.hay = 1.0
    resources.water = 1.0
    male.hunger = 0.60
    male._perceive()
    assert male._choose_social_offer()[0] != "mount_display"


def test_direct_blocked_offer_starts_cooldown_without_rejection_penalty() -> None:
    male, female, _ = _pair(action_hold=False, affinity=0.50)
    assert female.heat_cycle is not None
    female.heat_cycle.phase = "estrus"
    female.heat_cycle.value = 0.85
    male.reproductive_system.reproductive_drive = 0.90
    male.energy = 0.18
    male.sim_time = 12.0

    response = male.send_social_offer("mount_display", female)
    assert response is not None
    assert response.accepted is False
    assert response.reason == "blocked"
    assert male._is_offer_available("mount_display") is False
    assert male._offer_cooldowns["mount_display"] == pytest.approx(12.0 + OFFER_COOLDOWNS["mount_display"])
    assert male.knowledge[female.agent_id].affinity == pytest.approx(0.50)
    assert "social_reject" not in male.frustration_events
    assert len(male.knowledge[female.agent_id].interaction_history) == 0

    juvenile = ChinchillaAgent(sex="M", age=100.0, is_mature=False, position="floor")
    juvenile.colony = [juvenile, female]
    juvenile.sim_time = 5.0
    juv_resp = juvenile.send_social_offer("mount_display", female)
    assert juv_resp is not None and juv_resp.reason == "blocked"
    assert juvenile._is_offer_available("mount_display") is False
    assert "social_reject" not in juvenile.frustration_events


def test_extended_1800s_adult_colony_resolves_pending_offers_without_blocked_rejections(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [1_700_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])

    blocked_outcomes = 0
    pending_resolved = 0
    orig_outcome = ChinchillaAgent._handle_social_outcome
    orig_resolve_pending = ChinchillaAgent._resolve_pending_offer

    def checked_outcome(self: ChinchillaAgent, target_id: str, offer_type: str, response) -> None:
        nonlocal blocked_outcomes
        if getattr(response, "reason", None) == "blocked":
            blocked_outcomes += 1
        return orig_outcome(self, target_id, offer_type, response)

    def checked_resolve(self: ChinchillaAgent) -> bool:
        nonlocal pending_resolved
        before = self.pending_offer
        before_hist = 0
        if before is not None and before.target_id in self.knowledge:
            before_hist = len(self.knowledge[before.target_id].interaction_history)
        handled = orig_resolve_pending(self)
        if before is not None and self.pending_offer is None and before.target_id in self.knowledge:
            if len(self.knowledge[before.target_id].interaction_history) > before_hist:
                pending_resolved += 1
        return handled

    monkeypatch.setattr(ChinchillaAgent, "_handle_social_outcome", checked_outcome)
    monkeypatch.setattr(ChinchillaAgent, "_resolve_pending_offer", checked_resolve)

    rng_state = random.getstate()
    random.seed(5)
    try:
        runner = SimulationRunner(
            death_journal_path=str(tmp_path / "deaths-25.jsonl"),
            seed=5,
        )
        for index in range(6):
            runner.add_agent(
                ChinchillaAgent(
                    sex="F" if index % 2 == 0 else "M",
                    is_mature=True,
                    age=MATURITY_AGE_S + 20.0,
                    agent_id=f"s5-a{index:02d}",
                    rng_seed=5000 + index,
                    action_hold=True,
                )
            )
        while runner.sim_time < 1800.0 - 1e-9:
            clock[0] += 0.25
            runner.tick(0.25)

        assert blocked_outcomes == 0
        assert runner.total_deaths == 0
        assert runner.total_births >= 1
        assert pending_resolved >= 1
    finally:
        random.setstate(rng_state)
