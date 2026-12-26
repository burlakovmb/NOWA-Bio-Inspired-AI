"""Issue #29: seeded estrus phase and sibling/grandparent kinship."""

from __future__ import annotations

from pathlib import Path

import pytest

from colony_agent import ChinchillaAgent
from colony_storage import ColonyStorage
from config_colony import HEAT_CYCLE_LENGTH_S, MATURITY_AGE_S
from heat_cycle import HeatCycle
from simulation_runner import SimulationRunner
from social_offers import SocialOffer


def _assert_phase_matches_elapsed(cycle: HeatCycle) -> None:
    probe = HeatCycle(
        cycle_length_s=cycle.cycle_length_s,
        estrus_duration=cycle.estrus_duration,
    )
    probe._elapsed = float(cycle._elapsed)
    probe.update(0.0)
    assert cycle.phase == probe.phase
    assert cycle.value == pytest.approx(probe.value)


def _force_estrus(female: ChinchillaAgent) -> None:
    female.is_mature = True
    if female.heat_cycle is None:
        female.heat_cycle = HeatCycle()
    female.heat_cycle.phase = "estrus"
    female.heat_cycle.value = 0.85
    female.energy = 0.9
    female.affective_space.axes["stress"] = 0.1


def _mount(male: ChinchillaAgent, female: ChinchillaAgent):
    offer = SocialOffer("mount_display", male.agent_id, male.get_public_state(), 0.9)
    return female.receive_social_offer(offer)


def _allogroom(sender: ChinchillaAgent, target: ChinchillaAgent):
    offer = SocialOffer("allogroom", sender.agent_id, sender.get_public_state(), 0.4)
    return target.receive_social_offer(offer)


def _sniff(sender: ChinchillaAgent, target: ChinchillaAgent):
    return sender.send_social_offer("sniff_greet", target)


def _raise_affinity(left: ChinchillaAgent, right: ChinchillaAgent, affinity: float) -> None:
    left.knowledge[right.agent_id].affinity = affinity
    right.knowledge[left.agent_id].affinity = affinity


def _assert_bidirectional_kin(left: ChinchillaAgent, right: ChinchillaAgent) -> None:
    assert left.knowledge[right.agent_id].relationship_type == "kin"
    assert right.knowledge[left.agent_id].relationship_type == "kin"


def _force_opposite_sex_pair(
    first: ChinchillaAgent,
    second: ChinchillaAgent,
) -> tuple[ChinchillaAgent, ChinchillaAgent]:
    if first.sex == "M" and second.sex == "F":
        male, female = first, second
    elif first.sex == "F" and second.sex == "M":
        male, female = second, first
    else:
        # Keep a mature parent unchanged; flip the younger animal.
        younger, older = (first, second) if first.age <= second.age else (second, first)
        if older.sex == "F":
            younger.sex = "M"
            younger.heat_cycle = None
            male, female = younger, older
        else:
            younger.sex = "F"
            younger.heat_cycle = HeatCycle()
            male, female = older, younger
    male.is_mature = True
    female.is_mature = True
    male.energy = 0.9
    _force_estrus(female)
    return male, female


def _assert_sniff_keeps_kin_and_blocks_mount(
    left: ChinchillaAgent,
    right: ChinchillaAgent,
    colony: list[ChinchillaAgent],
) -> None:
    _assert_bidirectional_kin(left, right)
    male, female = _force_opposite_sex_pair(left, right)
    male.colony = colony
    female.colony = colony
    greet = _sniff(male, female)
    assert greet is not None
    assert greet.accepted is True
    _assert_bidirectional_kin(male, female)
    reverse = _sniff(female, male)
    assert reverse is not None
    assert reverse.accepted is True
    _assert_bidirectional_kin(male, female)
    _raise_affinity(male, female, 0.8)
    blocked = _mount(male, female)
    assert blocked is not None
    assert blocked.accepted is False
    assert blocked.reason == "kin"
    assert female.is_pregnant is False


def test_heat_cycle_default_elapsed_stays_zero() -> None:
    cycle = HeatCycle()
    assert cycle._elapsed == 0.0
    assert cycle.phase == "anestrus"


def test_mature_founders_get_seeded_distinct_estrus_phases() -> None:
    first = ChinchillaAgent(sex="F", is_mature=True, rng_seed=101)
    second = ChinchillaAgent(sex="F", is_mature=True, rng_seed=202)
    twin = ChinchillaAgent(sex="F", is_mature=True, rng_seed=101)

    assert first.heat_cycle is not None
    assert second.heat_cycle is not None
    assert twin.heat_cycle is not None
    assert 0.0 <= first.heat_cycle._elapsed < HEAT_CYCLE_LENGTH_S
    assert 0.0 <= second.heat_cycle._elapsed < HEAT_CYCLE_LENGTH_S
    assert first.heat_cycle._elapsed != second.heat_cycle._elapsed
    assert first.heat_cycle._elapsed == twin.heat_cycle._elapsed
    _assert_phase_matches_elapsed(first.heat_cycle)
    _assert_phase_matches_elapsed(second.heat_cycle)
    _assert_phase_matches_elapsed(twin.heat_cycle)


def test_maturation_in_age_step_desynchronizes_founder_females() -> None:
    first = ChinchillaAgent(sex="F", age=0.0, is_mature=False, rng_seed=11)
    second = ChinchillaAgent(sex="F", age=0.0, is_mature=False, rng_seed=22)
    twin = ChinchillaAgent(sex="F", age=0.0, is_mature=False, rng_seed=11)
    assert first.heat_cycle is None
    assert second.heat_cycle is None

    first._age_step(MATURITY_AGE_S)
    second._age_step(MATURITY_AGE_S)
    twin._age_step(MATURITY_AGE_S)

    assert first.heat_cycle is not None
    assert second.heat_cycle is not None
    assert twin.heat_cycle is not None
    assert first.heat_cycle._elapsed != second.heat_cycle._elapsed
    assert first.heat_cycle._elapsed == twin.heat_cycle._elapsed
    _assert_phase_matches_elapsed(first.heat_cycle)
    _assert_phase_matches_elapsed(second.heat_cycle)


def test_storage_roundtrip_keeps_heat_cycle_parents_and_kin(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("colony_agent.choose_litter_size", lambda rng=None: 2)
    runner = SimulationRunner()
    mother = ChinchillaAgent(sex="F", is_mature=True, position="house", rng_seed=29)
    father = ChinchillaAgent(sex="M", is_mature=True, position="house", rng_seed=30)
    runner.add_agent(mother)
    runner.add_agent(father)
    mother.colony = runner.agents
    father.colony = runner.agents
    assert mother.heat_cycle is not None
    saved_elapsed = float(mother.heat_cycle._elapsed)
    saved_phase = mother.heat_cycle.phase
    saved_value = float(mother.heat_cycle.value)

    mother.is_pregnant = True
    mother._current_mate_id = father.agent_id
    mother._give_birth()
    kits = list(mother.pending_offspring_list)
    mother.pending_offspring_list.clear()
    for kit in kits:
        runner.add_agent(kit)

    storage = ColonyStorage(save_dir=tmp_path)
    path = storage.save_colony(runner, "issue29.json")
    loaded = storage.load_colony(path)

    loaded_mother = next(agent for agent in loaded.agents if agent.agent_id == mother.agent_id)
    assert loaded_mother.heat_cycle is not None
    assert loaded_mother.heat_cycle._elapsed == pytest.approx(saved_elapsed)
    assert loaded_mother.heat_cycle.phase == saved_phase
    assert loaded_mother.heat_cycle.value == pytest.approx(saved_value)

    loaded_kits = [agent for agent in loaded.agents if agent.generation == 1]
    assert loaded_kits
    for kit in loaded_kits:
        assert kit.parents == (mother.agent_id, father.agent_id)
        assert kit.knowledge[mother.agent_id].relationship_type == "kin"
        assert loaded_mother.knowledge[kit.agent_id].relationship_type == "kin"
    if len(loaded_kits) >= 2:
        left, right = loaded_kits[0], loaded_kits[1]
        assert left.knowledge[right.agent_id].relationship_type == "kin"
        assert right.knowledge[left.agent_id].relationship_type == "kin"


def test_storage_loads_legacy_heat_cycle_without_elapsed(tmp_path: Path) -> None:
    runner = SimulationRunner()
    female = ChinchillaAgent(sex="F", is_mature=True, rng_seed=7)
    runner.add_agent(female)
    storage = ColonyStorage(save_dir=tmp_path)
    path = Path(storage.save_colony(runner, "legacy.json"))
    payload = path.read_text(encoding="utf-8")
    stripped = payload.replace('"elapsed":', '"elapsed_legacy":')
    path.write_text(stripped, encoding="utf-8")

    loaded = storage.load_colony(path)
    restored = loaded.agents[0]
    assert restored.heat_cycle is not None
    assert restored.heat_cycle._elapsed == 0.0


def test_full_siblings_are_kin_and_block_mating_but_not_allogroom(monkeypatch) -> None:
    monkeypatch.setattr(
        "colony_agent.choose_litter_size",
        lambda rng=None: 2,
    )
    mother = ChinchillaAgent(sex="F", is_mature=True, rng_seed=41)
    father = ChinchillaAgent(sex="M", is_mature=True, rng_seed=42)
    colony = [mother, father]
    mother.colony = colony
    father.colony = colony

    mother.is_pregnant = True
    mother._current_mate_id = father.agent_id
    mother._give_birth()
    litter = list(mother.pending_offspring_list)
    assert len(litter) >= 2
    first, second = litter[0], litter[1]
    colony.extend(litter)
    mother.pending_offspring_list.clear()

    assert first.knowledge[second.agent_id].relationship_type == "kin"
    assert second.knowledge[first.agent_id].relationship_type == "kin"
    assert first.knowledge[second.agent_id].familiarity >= 0.45
    assert second.knowledge[first.agent_id].familiarity >= 0.45
    assert first.knowledge[second.agent_id].affinity >= 0.20
    assert second.knowledge[first.agent_id].affinity >= 0.20

    later = mother._create_offspring(father)
    colony.append(later)
    assert later.knowledge[first.agent_id].relationship_type == "kin"
    assert first.knowledge[later.agent_id].relationship_type == "kin"

    brother = first if first.sex == "M" else second if second.sex == "M" else later
    sister = first if first.sex == "F" else second if second.sex == "F" else later
    if brother.sex != "M" or sister.sex != "F":
        brother.sex = "M"
        sister.sex = "F"
        brother.heat_cycle = None
        sister.heat_cycle = HeatCycle()
    _force_estrus(sister)
    brother.energy = 0.9
    _raise_affinity(sister, brother, 0.8)
    sister.colony = colony
    brother.colony = colony

    blocked = _mount(brother, sister)
    assert blocked is not None
    assert blocked.accepted is False
    assert blocked.reason == "kin"
    assert sister.is_pregnant is False

    sister.affective_space.axes["stress"] = 0.1
    groom = _allogroom(brother, sister)
    assert groom is not None
    assert groom.accepted is True


def test_half_siblings_sharing_mother_or_father_are_kin() -> None:
    mother = ChinchillaAgent(sex="F", is_mature=True, rng_seed=51)
    other_mother = ChinchillaAgent(sex="F", is_mature=True, rng_seed=52)
    father = ChinchillaAgent(sex="M", is_mature=True, rng_seed=53)
    other_father = ChinchillaAgent(sex="M", is_mature=True, rng_seed=54)
    colony = [mother, other_mother, father, other_father]
    for agent in colony:
        agent.colony = colony

    shared_mother_a = mother._create_offspring(father)
    colony.append(shared_mother_a)
    shared_mother_b = mother._create_offspring(other_father)
    colony.append(shared_mother_b)
    assert shared_mother_a.knowledge[shared_mother_b.agent_id].relationship_type == "kin"
    assert shared_mother_b.knowledge[shared_mother_a.agent_id].relationship_type == "kin"

    shared_father_a = mother._create_offspring(father)
    colony.append(shared_father_a)
    shared_father_b = other_mother._create_offspring(father)
    colony.append(shared_father_b)
    assert shared_father_a.knowledge[shared_father_b.agent_id].relationship_type == "kin"
    assert shared_father_b.knowledge[shared_father_a.agent_id].relationship_type == "kin"


def test_living_grandparents_are_kin_and_block_mount_dead_are_skipped() -> None:
    grandma = ChinchillaAgent(sex="F", is_mature=True, rng_seed=61)
    grandpa = ChinchillaAgent(sex="M", is_mature=True, rng_seed=62)
    maternal_dead = ChinchillaAgent(sex="F", is_mature=True, rng_seed=63)
    paternal_grandma = ChinchillaAgent(sex="F", is_mature=True, rng_seed=64)
    mother = ChinchillaAgent(
        sex="F",
        is_mature=True,
        rng_seed=65,
        parents=(grandma.agent_id, grandpa.agent_id),
    )
    father = ChinchillaAgent(
        sex="M",
        is_mature=True,
        rng_seed=66,
        parents=(paternal_grandma.agent_id, maternal_dead.agent_id),
    )
    colony = [grandma, grandpa, maternal_dead, paternal_grandma, mother, father]
    for agent in colony:
        agent.colony = colony

    maternal_dead.mortality_system.death_step = 1
    child = mother._create_offspring(father)
    colony.append(child)

    for elder in (grandma, grandpa, paternal_grandma):
        assert child.knowledge[elder.agent_id].relationship_type == "kin"
        assert elder.knowledge[child.agent_id].relationship_type == "kin"
        assert child.knowledge[elder.agent_id].familiarity >= 0.45
        assert elder.knowledge[child.agent_id].familiarity >= 0.45
        assert child.knowledge[elder.agent_id].affinity >= 0.20
        assert elder.knowledge[child.agent_id].affinity >= 0.20
    assert maternal_dead.agent_id not in child.knowledge

    child.sex = "F"
    child.heat_cycle = HeatCycle()
    _force_estrus(child)
    grandpa.energy = 0.9
    _raise_affinity(child, grandpa, 0.8)
    blocked = _mount(grandpa, child)
    assert blocked is not None
    assert blocked.accepted is False
    assert blocked.reason == "kin"


def test_siblings_keep_kin_after_sniff_greet_and_block_mount(monkeypatch) -> None:
    monkeypatch.setattr("colony_agent.choose_litter_size", lambda rng=None: 2)
    mother = ChinchillaAgent(sex="F", is_mature=True, rng_seed=81)
    father = ChinchillaAgent(sex="M", is_mature=True, rng_seed=82)
    colony = [mother, father]
    mother.colony = colony
    father.colony = colony

    mother.is_pregnant = True
    mother._current_mate_id = father.agent_id
    mother._give_birth()
    litter = list(mother.pending_offspring_list)
    mother.pending_offspring_list.clear()
    colony.extend(litter)
    for agent in colony:
        agent.colony = colony
    assert len(litter) >= 2

    _assert_sniff_keeps_kin_and_blocks_mount(litter[0], litter[1], colony)


def test_grandparents_keep_kin_after_sniff_greet_and_block_mount() -> None:
    grandma = ChinchillaAgent(sex="F", is_mature=True, rng_seed=91)
    grandpa = ChinchillaAgent(sex="M", is_mature=True, rng_seed=92)
    mother = ChinchillaAgent(
        sex="F",
        is_mature=True,
        rng_seed=93,
        parents=(grandma.agent_id, grandpa.agent_id),
    )
    father = ChinchillaAgent(sex="M", is_mature=True, rng_seed=94)
    colony = [grandma, grandpa, mother, father]
    for agent in colony:
        agent.colony = colony

    child = mother._create_offspring(father)
    colony.append(child)
    child.colony = colony

    _assert_sniff_keeps_kin_and_blocks_mount(child, grandpa, colony)
    _assert_bidirectional_kin(child, grandma)
    greet = _sniff(child, grandma)
    assert greet is not None
    assert greet.accepted is True
    _assert_bidirectional_kin(child, grandma)


def test_parent_offspring_keep_kin_after_sniff_greet_and_block_mount() -> None:
    mother = ChinchillaAgent(sex="F", is_mature=True, rng_seed=101)
    father = ChinchillaAgent(sex="M", is_mature=True, rng_seed=102)
    colony = [mother, father]
    mother.colony = colony
    father.colony = colony

    child = mother._create_offspring(father)
    colony.append(child)
    child.colony = colony

    for parent in (mother, father):
        _assert_bidirectional_kin(child, parent)
        greet = _sniff(child, parent)
        assert greet is not None
        assert greet.accepted is True
        _assert_bidirectional_kin(child, parent)
        reverse = _sniff(parent, child)
        assert reverse is not None
        assert reverse.accepted is True
        _assert_bidirectional_kin(child, parent)
        if {child.sex, parent.sex} == {"M", "F"}:
            male, female = _force_opposite_sex_pair(child, parent)
            _raise_affinity(male, female, 0.8)
            blocked = _mount(male, female)
            assert blocked is not None
            assert blocked.accepted is False
            assert blocked.reason == "kin"
            assert female.is_pregnant is False


def test_live_runner_ticks_keep_sibling_kin_and_block_mount(monkeypatch) -> None:
    monkeypatch.setattr("colony_agent.choose_litter_size", lambda rng=None: 2)
    runner = SimulationRunner(seed=29)
    mother = ChinchillaAgent(sex="F", is_mature=True, position="floor", rng_seed=111)
    father = ChinchillaAgent(sex="M", is_mature=True, position="floor", rng_seed=112)
    runner.add_agent(mother)
    runner.add_agent(father)

    mother.is_pregnant = True
    mother._current_mate_id = father.agent_id
    mother._give_birth()
    litter = list(mother.pending_offspring_list)
    mother.pending_offspring_list.clear()
    assert len(litter) >= 2
    first, second = litter[0], litter[1]
    for kit in litter:
        kit.position = "floor"
        runner.add_agent(kit)

    _assert_bidirectional_kin(first, second)
    first.social_drive = 0.95
    second.social_drive = 0.95
    for _ in range(90):
        first.position = "floor"
        second.position = "floor"
        mother.position = "floor"
        father.position = "floor"
        runner.tick(1.0)

    _assert_bidirectional_kin(first, second)
    sibling_episodes = [
        episode.interaction_type
        for episode in first.knowledge[second.agent_id].interaction_history
    ]
    assert sibling_episodes

    male, female = _force_opposite_sex_pair(first, second)
    _raise_affinity(male, female, 0.8)
    blocked = _mount(male, female)
    assert blocked is not None
    assert blocked.accepted is False
    assert blocked.reason == "kin"
    assert female.is_pregnant is False
