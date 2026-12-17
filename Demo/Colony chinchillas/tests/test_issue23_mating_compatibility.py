"""Issue #23 PR-D2: rank eligible mating partners by compatibility. No 0.4 cutoff."""

from __future__ import annotations

import inspect
from types import SimpleNamespace

import pytest

from agent_knowledge import KnownAgent, PerceivedOther, PublicState
from colony_agent import (
    COMPATIBILITY_WEIGHT,
    ChinchillaAgent,
    _pair_genome_distance,
    _reproduction_snapshot,
)
from colony_swarm_bridge import ColonySwarmBridge
from config_colony import MATURITY_AGE_S
from genome import GenomeVector
from reproduction import MIN_COMPATIBILITY_THRESHOLD, compute_compatibility


def _animal(sex: str, agent_id: str, *, mature: bool = True) -> ChinchillaAgent:
    animal = ChinchillaAgent(
        sex=sex,
        name=agent_id,
        agent_id=agent_id,
        is_mature=mature,
        age=MATURITY_AGE_S + 30.0,
        position="floor",
        rng_seed=1,
    )
    animal.energy = 0.90
    animal.social_drive = 0.20
    animal.affective_space.axes["stress"] = 0.05
    animal.affective_space.axes["arousal"] = 0.0
    animal.affective_space.axes["curiosity"] = 1.0
    animal.reproductive_system.reproductive_drive = 1.0
    assert animal.neuromodulators is not None
    animal.neuromodulators.cortisol = 0.0
    if animal.heat_cycle is not None:
        animal.heat_cycle.phase = "estrus"
        animal.heat_cycle.value = 0.8
    return animal


def _male() -> ChinchillaAgent:
    male = _animal("M", "male")
    male.affective_space.axes["valence"] = 1.0
    return male


def _female(agent_id: str) -> ChinchillaAgent:
    return _animal("F", agent_id)


def _set_pair_profile(female: ChinchillaAgent, *, high: bool) -> None:
    female.affective_space.axes["valence"] = 1.0 if high else -1.0
    female.neuromodulators.cortisol = 0.0 if high else 1.0
    female.reproductive_system.reproductive_drive = 1.0 if high else 0.0


def _see(
    observer: ChinchillaAgent,
    other: ChinchillaAgent,
    *,
    category: str = "nearby",
    affinity: float = 0.50,
    relation: str = "acquaintance",
    receptive: bool = True,
) -> None:
    known = KnownAgent(
        agent_id=other.agent_id,
        name=other.name,
        sex=other.sex,
        last_seen_position="floor",
        last_seen_time=0.0,
        familiarity=0.70,
        affinity=affinity,
        relationship_type=relation,
    )
    observer.knowledge[other.agent_id] = known
    observer.perceived_others.append(
        PerceivedOther(
            agent_id=other.agent_id,
            category=category,
            public_state=PublicState(
                agent_id=other.agent_id,
                name=other.name,
                position="floor",
                affect_tone="calm",
                current_action="idle",
                is_receptive=receptive,
                sex=other.sex,
                age_category="adult",
                scent_signature=other.agent_id,
            ),
            known=known,
        )
    )


def _bind(male: ChinchillaAgent, *females: ChinchillaAgent) -> None:
    male.colony = [male, *females]


def _mount_base(affinity: float, drive: float, urgency: float) -> float:
    return affinity + 0.32 + (0.22 * drive) + (0.16 * urgency) + 0.05


def test_single_low_compatibility_partner_is_kept() -> None:
    assert COMPATIBILITY_WEIGHT == 0.25
    male = _male()
    female = _female("only")
    _set_pair_profile(female, high=False)
    _see(male, female, affinity=0.50)
    _bind(male, female)

    compatibility = male._mating_compatibility(female)
    assert compatibility == pytest.approx(0.125)
    assert compatibility < MIN_COMPATIBILITY_THRESHOLD

    assert male._courtship_target() is female
    offer, target = male._choose_social_offer()
    assert offer == "mount_display"
    assert target is female


def test_courtship_ranks_by_compatibility_and_keeps_perception_order_on_ties() -> None:
    male = _male()
    earlier = _female("z-earlier")
    later = _female("a-later")
    _set_pair_profile(earlier, high=False)
    _set_pair_profile(later, high=True)
    _see(male, earlier)
    _see(male, later)
    _bind(male, later, earlier)

    assert male._mating_compatibility(later) == pytest.approx(0.875)
    assert male._mating_compatibility(later) > male._mating_compatibility(earlier)
    assert male._courtship_target() is later

    _set_pair_profile(earlier, high=True)
    male.perceived_others.clear()
    _see(male, earlier)
    _see(male, later)
    assert male._mating_compatibility(earlier) == male._mating_compatibility(later)
    assert male._courtship_target() is earlier


def test_mount_display_adds_compatibility_weight_and_keeps_a_low_single() -> None:
    male = _male()
    high_affinity = _female("high-affinity")
    mid_affinity = _female("mid-affinity")
    low_affinity = _female("low-affinity")
    _set_pair_profile(high_affinity, high=False)
    _set_pair_profile(mid_affinity, high=True)
    _set_pair_profile(low_affinity, high=True)
    _see(male, high_affinity, affinity=0.50)
    _see(male, low_affinity, affinity=0.20)
    _see(male, mid_affinity, affinity=0.34)
    _bind(male, high_affinity, low_affinity, mid_affinity)

    drive = male._reproductive_drive_score()
    urgency = high_affinity.heat_cycle.urgency()
    assert urgency == low_affinity.heat_cycle.urgency() == mid_affinity.heat_cycle.urgency()
    compat = {
        high_affinity: male._mating_compatibility(high_affinity),
        mid_affinity: male._mating_compatibility(mid_affinity),
        low_affinity: male._mating_compatibility(low_affinity),
    }
    assert compat[high_affinity] == pytest.approx(0.125)
    assert compat[mid_affinity] == pytest.approx(0.875)
    assert compat[low_affinity] == pytest.approx(0.875)

    totals = {
        female: _mount_base(male.knowledge[female.agent_id].affinity, drive, urgency)
        + (COMPATIBILITY_WEIGHT * compat[female])
        for female in (high_affinity, mid_affinity, low_affinity)
    }
    assert totals[high_affinity] > totals[low_affinity]
    assert totals[mid_affinity] > totals[high_affinity]
    offer, target = male._choose_social_offer()
    assert offer == "mount_display"
    assert target is mid_affinity

    male.perceived_others.clear()
    _see(male, high_affinity, affinity=0.50)
    offer, target = male._choose_social_offer()
    assert offer == "mount_display"
    assert target is high_affinity
    assert male._mating_compatibility(high_affinity) < MIN_COMPATIBILITY_THRESHOLD


def test_mount_display_tie_keeps_earlier_perception_order() -> None:
    male = _male()
    earlier = _female("z-earlier")
    later = _female("a-later")
    _set_pair_profile(earlier, high=True)
    _set_pair_profile(later, high=True)
    _see(male, earlier, affinity=0.40)
    _see(male, later, affinity=0.40)
    _bind(male, later, earlier)

    assert male._mating_compatibility(earlier) == male._mating_compatibility(later)
    offer, target = male._choose_social_offer()
    assert offer == "mount_display"
    assert target is earlier


def test_missing_genome_leaves_distance_unset_and_still_scores() -> None:
    male = _male()
    female = _female("genomes")
    _set_pair_profile(female, high=True)
    _see(male, female)
    _bind(male, female)

    male.genome = None
    female.genome = GenomeVector.default()
    assert _pair_genome_distance(male, female) is None
    assert ColonySwarmBridge._genome_distance(None, male, female) is None

    male.genome = GenomeVector.default()
    female.genome = None
    assert _pair_genome_distance(male, female) is None

    male.genome = None
    female.genome = None
    assert _pair_genome_distance(male, female) is None
    distance = _pair_genome_distance(male, female)
    left = _reproduction_snapshot(male, distance)
    right = _reproduction_snapshot(female, distance)
    assert left["genome_distance"] is None
    assert right["genome_distance"] is None
    assert left["genome_distance"] == right["genome_distance"]
    compatibility = male._mating_compatibility(female)
    assert compatibility == pytest.approx(compute_compatibility(left, right))
    assert compatibility == pytest.approx(0.875)
    assert male._courtship_target() is female

    male.genome = GenomeVector.default()
    female.genome = GenomeVector.default()
    distance = _pair_genome_distance(male, female)
    assert distance == pytest.approx(0.0)
    assert ColonySwarmBridge._genome_distance(None, male, female) == pytest.approx(distance)
    assert _reproduction_snapshot(male, distance)["genome_distance"] == distance
    assert _reproduction_snapshot(female, distance)["genome_distance"] == distance
    assert male._mating_compatibility(female) is not None

    class _BrokenGenome:
        def distance(self, _other: object) -> float:
            raise RuntimeError("genome distance failed")

    male.genome = _BrokenGenome()
    female.genome = _BrokenGenome()
    assert _pair_genome_distance(male, female) is None
    assert ColonySwarmBridge._genome_distance(None, male, female) is None
    assert male._mating_compatibility(female) is not None


def test_snapshot_matches_the_swarm_bridge() -> None:
    host = SimpleNamespace(
        genome=None,
        affective_space=SimpleNamespace(axes={"valence": 2.5}),
        neuromodulators=SimpleNamespace(cortisol=-0.4),
        reproductive_system=SimpleNamespace(reproductive_drive=1.4),
    )
    ours = _reproduction_snapshot(host, None)
    bridge = ColonySwarmBridge._build_reproduction_snapshot(None, host, None)
    assert ours == bridge
    assert ours["genome_distance"] is None
    assert ours["valence"] == pytest.approx(1.0)
    assert ours["cortisol"] == pytest.approx(0.0)
    assert ours["reproductive_drive"] == pytest.approx(1.0)

    host.neuromodulators.cortisol = "bad"
    host.affective_space.axes["valence"] = "bad"
    host.reproductive_system.reproductive_drive = "bad"
    assert _reproduction_snapshot(host, 0.3) == ColonySwarmBridge._build_reproduction_snapshot(None, host, 0.3)


@pytest.mark.parametrize("block", ["pregnant", "anestrus"])
def test_courtship_and_mount_keep_estrus_and_pregnancy_gates(block: str) -> None:
    male = _male()
    female = _female("gated")
    _set_pair_profile(female, high=True)
    if block == "pregnant":
        female.is_pregnant = True
    else:
        assert female.heat_cycle is not None
        female.heat_cycle.phase = "anestrus"
    _see(male, female, affinity=0.80)
    _bind(male, female)

    assert male._courtship_target() is None
    assert male._choose_social_offer() == (None, None)


def test_kin_and_affinity_gates_stay_on_mount_only() -> None:
    male = _male()
    kin = _female("kin")
    _set_pair_profile(kin, high=True)
    _see(male, kin, affinity=0.80, relation="kin")
    _bind(male, kin)
    assert male._courtship_target() is kin
    assert male._choose_social_offer() == (None, None)

    male.perceived_others.clear()
    shy = _female("shy")
    _set_pair_profile(shy, high=True)
    drive = male._reproductive_drive_score()
    gate = max(0.12, 0.22 - (0.18 * drive))
    _see(male, shy, affinity=gate - 0.05)
    _bind(male, shy)
    assert male._courtship_target() is shy
    assert male._choose_social_offer() == (None, None)

    male.knowledge[shy.agent_id].affinity = gate
    male.perceived_others[0].known.affinity = gate
    assert male._courtship_target() is shy
    offer, target = male._choose_social_offer()
    assert offer == "mount_display"
    assert target is shy


def test_ineligible_high_compatibility_does_not_replace_an_eligible_partner() -> None:
    male = _male()
    eligible = _female("eligible")
    distant = _female("distant")
    _set_pair_profile(eligible, high=False)
    _set_pair_profile(distant, high=True)
    _see(male, eligible, affinity=0.40)
    _see(male, distant, category="distant", affinity=0.90)
    _bind(male, eligible, distant)

    assert male._mating_compatibility(distant) > male._mating_compatibility(eligible)
    assert male._courtship_target() is eligible
    offer, target = male._choose_social_offer()
    assert offer == "mount_display"
    assert target is eligible


def test_compatibility_failure_uses_the_previous_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_args: object, **_kwargs: object) -> float:
        raise RuntimeError("compatibility failed")

    monkeypatch.setattr("colony_agent.compute_compatibility", _boom)
    male = _male()
    first = _female("first")
    second = _female("second")
    _set_pair_profile(first, high=False)
    _set_pair_profile(second, high=True)
    _see(male, first, affinity=0.30)
    _see(male, second, affinity=0.60)
    _bind(male, first, second)

    assert male._mating_compatibility(first) is None
    assert male._courtship_target() is first
    offer, target = male._choose_social_offer()
    assert offer == "mount_display"
    assert target is second


def test_core_compatibility_and_swarm_threshold_unchanged() -> None:
    assert MIN_COMPATIBILITY_THRESHOLD == 0.4
    source = inspect.getsource(compute_compatibility)
    assert "drive_alignment = _clamp(drive_a * drive_b, 0.0, 1.0)" in source
    low = compute_compatibility(
        {"genome_distance": None, "valence": 1.0, "cortisol": 0.0, "reproductive_drive": 1.0},
        {"genome_distance": None, "valence": -1.0, "cortisol": 1.0, "reproductive_drive": 0.0},
    )
    assert low == pytest.approx(0.125)
    bridge = inspect.getsource(ColonySwarmBridge.check_reproduction)
    assert "compatibility < MIN_COMPATIBILITY_THRESHOLD" in bridge
    assert "COMPATIBILITY_WEIGHT" not in bridge
    courtship = inspect.getsource(ChinchillaAgent._courtship_target)
    assert "MIN_COMPATIBILITY_THRESHOLD" not in courtship
    assert "0.4" not in courtship
