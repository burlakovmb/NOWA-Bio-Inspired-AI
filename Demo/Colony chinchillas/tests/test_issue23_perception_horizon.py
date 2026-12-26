"""``dr_perception_radius_factor`` is a zone-graph horizon (issue #23, C3).

Horizon 1 is the previous neighbour radius. Known animals outside that
horizon stay in memory and are not perceived directly. Fear still spreads only on contact.
"""

from __future__ import annotations

from agent_knowledge import KnownAgent
from colony_agent import (
    PERCEPTION_RADIUS_OWN_ZONE_MAX,
    PERCEPTION_RADIUS_TWO_STEP_ABOVE,
    ChinchillaAgent,
)
from genome import GENE_REGISTRY, GenomeVector
from sensor_system import ADJACENT_ZONES, ZONES, is_same_or_adjacent, zone_distance, within_zone_horizon
from zone_snapshot import ZoneSnapshot


def _genome(factor: float | None) -> GenomeVector:
    genes = {key: descriptor.default for key, descriptor in GENE_REGISTRY.items()}
    if factor is not None:
        genes["dr_perception_radius_factor"] = factor
    return GenomeVector(genes=genes)


def _animal(name: str, zone: str, factor: float | None = None, *, genome: GenomeVector | None = None) -> ChinchillaAgent:
    if genome is None and factor is not None:
        genome = _genome(factor)
    return ChinchillaAgent(
        sex="F",
        name=name,
        agent_id=name,
        rng_seed=1,
        position=zone,
        genome=genome,
    )


def _know(listener: ChinchillaAgent, other: ChinchillaAgent) -> None:
    listener.knowledge[other.agent_id] = KnownAgent(
        agent_id=other.agent_id,
        name=other.name,
        sex=other.sex,
        last_seen_position=other.position,
        last_seen_time=0.0,
    )


def _categories(listener: ChinchillaAgent, colony: list[ChinchillaAgent]) -> dict[str, str]:
    for animal in colony:
        animal.colony = colony
    listener._perceive()
    return {item.agent_id: item.category for item in listener.perceived_others}


def _emit(caller: ChinchillaAgent) -> None:
    caller.is_sleeping = False
    caller._apply_affect_impulse(stress=0.9, intensity=1.0)
    caller.sim_time += 0.1
    assert caller._is_emitting_alarm()


def test_horizon_one_matches_adjacency_for_every_zone_pair() -> None:
    zones = list(ZONES) + ["nowhere"]
    for source in zones:
        for target in zones:
            assert within_zone_horizon(source, target, 1) is is_same_or_adjacent(source, target)
            assert zone_distance(source, target) == zone_distance(target, source)
    assert zone_distance("floor", "house") == 1
    assert zone_distance("floor", "shelf_mid") == 2
    assert zone_distance("floor", "shelf_upper") == 3
    assert zone_distance("floor", "waterer") == 2
    assert zone_distance("floor", "door") == 4
    for zone, neighbours in ADJACENT_ZONES.items():
        assert zone_distance(zone, zone) == 0
        for other in neighbours:
            assert zone_distance(zone, other) == 1


def test_factor_boundaries_and_missing_gene() -> None:
    bare = _animal("bare", "floor")
    assert bare.genome is None
    assert bare._perception_horizon() == 1

    default = _animal("default", "floor", genome=GenomeVector.default())
    assert default.genome.genes["dr_perception_radius_factor"] == 1.0
    assert default._perception_horizon() == 1

    missing = _animal("missing", "floor", genome=GenomeVector.default())
    del missing.genome.genes["dr_perception_radius_factor"]
    assert missing._perception_horizon() == 1

    missing.genome.genes["dr_perception_radius_factor"] = "nope"
    assert missing._perception_horizon() == 1
    missing.genome.genes["dr_perception_radius_factor"] = float("nan")
    assert missing._perception_horizon() == 1

    assert _animal("own", "floor", factor=PERCEPTION_RADIUS_OWN_ZONE_MAX)._perception_horizon() == 0
    assert _animal("just-above", "floor", factor=PERCEPTION_RADIUS_OWN_ZONE_MAX + 1e-9)._perception_horizon() == 1
    assert _animal("edge", "floor", factor=PERCEPTION_RADIUS_TWO_STEP_ABOVE)._perception_horizon() == 1
    assert _animal("wide", "floor", factor=PERCEPTION_RADIUS_TWO_STEP_ABOVE + 1e-9)._perception_horizon() == 2


def test_horizon_changes_who_is_seen_on_both_paths() -> None:
    def seen(factor: float | None, *, snapshot: bool) -> dict[str, str]:
        listener = _animal("listener", "floor", factor=factor)
        same = _animal("same", "floor")
        adjacent = _animal("adjacent", "house")
        two = _animal("two", "shelf_mid")
        three = _animal("three", "shelf_upper")
        colony = [listener, same, adjacent, two, three]
        if snapshot:
            snap = ZoneSnapshot(colony)
            listener._zone_snapshot = snap
        categories = _categories(listener, colony)
        listener._zone_snapshot = None
        return categories

    for snapshot in (False, True):
        own = seen(0.5, snapshot=snapshot)
        assert own == {"same": "unknown_nearby"}

        neighbour = seen(1.0, snapshot=snapshot)
        assert neighbour["same"] == "unknown_nearby"
        assert neighbour["adjacent"] == "unknown_nearby"
        assert "two" not in neighbour
        assert "three" not in neighbour

        wide = seen(2.0, snapshot=snapshot)
        assert wide["same"] == "unknown_nearby"
        assert wide["adjacent"] == "unknown_nearby"
        assert wide["two"] == "unknown_nearby"
        assert "three" not in wide

        bare = seen(None, snapshot=snapshot)
        assert bare == neighbour


def test_known_animal_past_the_horizon_stays_distant() -> None:
    for snapshot in (False, True):
        listener = _animal("listener", "floor", factor=2.0)
        far = _animal("far", "shelf_upper")
        two = _animal("two", "shelf_mid")
        _know(listener, far)
        _know(listener, two)
        colony = [listener, far, two]
        if snapshot:
            listener._zone_snapshot = ZoneSnapshot(colony)
        categories = _categories(listener, colony)
        listener._zone_snapshot = None
        assert "far" not in categories
        assert "far" in listener.knowledge
        assert categories["two"] == "nearby"


def test_alarm_follows_the_listener_horizon_on_both_paths() -> None:
    def heard(factor: float, caller_zone: str, *, snapshot: bool) -> bool:
        listener = _animal("listener", "floor", factor=factor)
        caller = _animal("caller", caller_zone)
        colony = [listener, caller]
        for animal in colony:
            animal.colony = colony
        _emit(caller)
        if snapshot:
            listener._zone_snapshot = ZoneSnapshot(colony)
        calls = [item[0].agent_id for item in listener._audible_alarm_calls()]
        listener._zone_snapshot = None
        return "caller" in calls

    for snapshot in (False, True):
        assert heard(0.5, "house", snapshot=snapshot) is False
        assert heard(1.0, "house", snapshot=snapshot) is True
        assert heard(1.0, "shelf_mid", snapshot=snapshot) is False
        assert heard(2.0, "shelf_mid", snapshot=snapshot) is True
        assert heard(2.0, "shelf_upper", snapshot=snapshot) is False
        assert heard(1.0, "floor", snapshot=snapshot) is True


def test_fear_still_requires_contact_when_the_horizon_is_wide() -> None:
    listener = _animal("listener", "floor", factor=2.0)
    neighbour = _animal("neighbour", "house")
    neighbour.affective_space.axes["stress"] = 0.9
    colony = [listener, neighbour]
    categories = _categories(listener, colony)
    assert categories["neighbour"] == "unknown_nearby"
    assert listener._compute_conflict(0.25) == 0.0

    neighbour.position = "floor"
    categories = _categories(listener, colony)
    assert categories["neighbour"] == "unknown_nearby"
    # Unknown animals are not a fearful contact: contact is a known animal in the same zone.
    assert listener._compute_conflict(0.25) == 0.0

    _know(listener, neighbour)
    categories = _categories(listener, colony)
    assert categories["neighbour"] == "contact"
    assert listener._compute_conflict(0.25) > 0.0


def test_snapshot_cache_is_per_horizon_and_animals_near_stays_one_step() -> None:
    listener = _animal("listener", "floor", factor=2.0)
    adjacent = _animal("adjacent", "house")
    two = _animal("two", "shelf_mid")
    colony = [listener, adjacent, two]
    for animal in colony:
        animal.colony = colony
    snapshot = ZoneSnapshot(colony)
    one = snapshot.near("floor")
    assert one is snapshot.near("floor", 1)
    wide = snapshot.near("floor", 2)
    assert wide is snapshot.near("floor", 2)
    assert one is not wide
    one_ids = {animal.agent_id for animal in one}
    wide_ids = {animal.agent_id for animal in wide}
    assert one_ids == {"listener", "adjacent"}
    assert wide_ids == {"listener", "adjacent", "two"}

    listener._zone_snapshot = snapshot
    near_ids = {animal.agent_id for animal in listener._animals_near()}
    listener._zone_snapshot = None
    assert near_ids == {"listener", "adjacent"}
    scan_ids = {animal.agent_id for animal in listener._animals_near()}
    assert scan_ids == {"listener", "adjacent"}
