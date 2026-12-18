"""Issue #117: agent load keeps genome phenotype, including legacy saves.

``AGENT_STATE_SCHEMA_VERSION`` stays 1. New keys are optional. A file that
predates them must not replace a matrix or autonomous configuration already
installed on the live agent, and must not mutate the class interaction matrix.
"""

import random
from pathlib import Path

import pytest

from agent_factory import AgentConfig, AgentFactory
from genome import GenomeVector
from neuromodulators import NeuromodulatorField
from state_codec import (
    AGENT_STATE_FORMAT,
    AGENT_STATE_SCHEMA_VERSION,
    dump_state,
    load_state,
)
from storage import AgentStorage

_NM_INDEX = {
    "nm_da_ne_weight": (2, 0),
    "nm_ne_da_weight": (0, 2),
    "nm_da_ach_weight": (3, 0),
    "nm_ach_da_weight": (0, 3),
}
_LISTED_GENES = (
    "nm_da_ne_weight",
    "nm_ne_da_weight",
    "nm_da_ach_weight",
    "nm_ach_da_weight",
    "nm_acc_k_ne",
    "nm_acc_k_cort",
    "nm_acc_k_ht",
    "nm_decay_half_life",
    "dr_curiosity_threshold",
    "dr_social_threshold",
    "dr_energy_recovery_rate",
    "dr_cognitive_cost",
)


def _factory():
    return AgentFactory(AgentConfig(actions=["wait_and_monitor"]))


def _spawn(factory, seed):
    rng = random.Random(seed)
    genome = GenomeVector.random(rng)
    return factory.spawn(genome, rng=rng, agent_id=f"issue117-{seed}", rng_seed=seed)


def _save(agent, tmp_path, name="agent.nowa"):
    storage = AgentStorage(save_dir=str(tmp_path))
    return storage.save_agent(
        agent.hippocampus,
        agent.cortex,
        agent.selector,
        filename=name,
        agent=agent,
    )


def _load(agent, path):
    path = Path(path)
    storage = AgentStorage(save_dir=str(path.parent))
    storage.load_agent(
        agent.hippocampus,
        agent.cortex,
        agent.selector,
        path,
        agent=agent,
    )


def _matrix(agent):
    field = agent.neuromodulators.interaction_field
    return field.INTERACTION_MATRIX


def _weight(agent, gene_key):
    row, col = _NM_INDEX[gene_key]
    return float(_matrix(agent)[row][col])


def _thresholds(agent):
    return dict(agent.autonomous_runtime.hard_limits.drive_thresholds)


def _energy(agent):
    return agent.autonomous_runtime.energy_system


def _assert_listed_phenotype(agent, genes):
    for gene_key in _NM_INDEX:
        assert _weight(agent, gene_key) == pytest.approx(genes[gene_key])
    neuromodulators = agent.neuromodulators
    assert float(neuromodulators.ACC_K_NE) == pytest.approx(genes["nm_acc_k_ne"])
    assert float(neuromodulators.ACC_K_CORT) == pytest.approx(genes["nm_acc_k_cort"])
    assert float(neuromodulators.ACC_K_HT_INHIBITION) == pytest.approx(genes["nm_acc_k_ht"])
    assert float(neuromodulators.DECAY_HALF_LIFE) == pytest.approx(genes["nm_decay_half_life"])
    thresholds = _thresholds(agent)
    energy = _energy(agent)
    assert float(thresholds["curiosity"]) == pytest.approx(genes["dr_curiosity_threshold"])
    assert float(thresholds["social_drive"]) == pytest.approx(genes["dr_social_threshold"])
    assert float(energy.recovery_rate) == pytest.approx(genes["dr_energy_recovery_rate"])
    assert float(energy.cognitive_cost) == pytest.approx(genes["dr_cognitive_cost"])


def _reconstructed_genes(factory, agent):
    stored = agent.genome
    agent.genome = None
    try:
        return dict(factory.extract_genome(agent).genes)
    finally:
        agent.genome = stored


def _strip_legacy_keys(path):
    state = load_state(
        path,
        expected_format=AGENT_STATE_FORMAT,
        supported_versions=(AGENT_STATE_SCHEMA_VERSION,),
    )
    neuromodulators = state.get("neuromodulators")
    if isinstance(neuromodulators, dict):
        field = neuromodulators.get("interaction_field")
        if isinstance(field, dict):
            field.pop("interaction_matrix", None)
        for key in ("DECAY_HALF_LIFE", "ACC_K_NE", "ACC_K_CORT", "ACC_K_HT_INHIBITION"):
            neuromodulators.pop(key, None)
    autonomous = state.get("autonomous_runtime")
    if isinstance(autonomous, dict):
        autonomous.pop("drive_thresholds", None)
        autonomous.pop("recovery_rate", None)
        autonomous.pop("cognitive_cost", None)
    dump_state(
        path,
        state,
        format_id=AGENT_STATE_FORMAT,
        schema_version=AGENT_STATE_SCHEMA_VERSION,
    )


def test_schema_version_stays_at_one():
    assert AGENT_STATE_SCHEMA_VERSION == 1


def test_save_load_keeps_random_genome_phenotype(tmp_path):
    factory = _factory()
    source = _spawn(factory, 11)
    before = factory.extract_genome(source)
    genes = dict(before.genes)
    # The draw has to actually leave the class default, or the round trip is vacuous.
    assert any(
        genes[key] != pytest.approx(float(NeuromodulatorField.INTERACTION_MATRIX[row][col]))
        for key, (row, col) in _NM_INDEX.items()
    )

    path = _save(source, tmp_path)
    document = load_state(
        path,
        expected_format=AGENT_STATE_FORMAT,
        supported_versions=(AGENT_STATE_SCHEMA_VERSION,),
    )
    field = document["neuromodulators"]["interaction_field"]
    assert isinstance(field["interaction_matrix"], dict)
    for key in ("DECAY_HALF_LIFE", "ACC_K_NE", "ACC_K_CORT", "ACC_K_HT_INHIBITION"):
        assert key in document["neuromodulators"]
    autonomous = document["autonomous_runtime"]
    assert isinstance(autonomous["drive_thresholds"], dict)
    assert "recovery_rate" in autonomous
    assert "cognitive_cost" in autonomous

    target = _spawn(factory, 12)
    assert factory.extract_genome(target).genes != genes
    _load(target, path)

    _assert_listed_phenotype(target, genes)
    restored = _reconstructed_genes(factory, target)
    for key in _LISTED_GENES:
        assert restored[key] == pytest.approx(genes[key]), key
    # The stored genome on the source is unchanged by save/load.
    assert factory.extract_genome(source).to_dict() == before.to_dict()


def test_load_into_other_seed_does_not_mutate_class_matrix(tmp_path):
    factory = _factory()
    source = _spawn(factory, 21)
    genes = dict(factory.extract_genome(source).genes)
    path = _save(source, tmp_path)
    class_matrix = NeuromodulatorField.INTERACTION_MATRIX

    target = _spawn(factory, 22)
    _load(target, path)

    _assert_listed_phenotype(target, genes)
    field = target.neuromodulators.interaction_field
    assert field.INTERACTION_MATRIX is not NeuromodulatorField.INTERACTION_MATRIX
    assert "INTERACTION_MATRIX" in field.__dict__
    assert NeuromodulatorField.INTERACTION_MATRIX is class_matrix


def test_legacy_save_keeps_live_matrix_and_autonomous_config(tmp_path):
    factory = _factory()
    source = _spawn(factory, 31)
    source.neuromodulators.dopamine = 0.81
    source.autonomous_runtime.drive_system.drives["curiosity"] = 0.66
    path = _save(source, tmp_path)
    _strip_legacy_keys(path)

    live = _spawn(factory, 32)
    genes = dict(factory.extract_genome(live).genes)
    matrix_before = tuple(tuple(row) for row in _matrix(live))
    thresholds_before = _thresholds(live)
    recovery_before = float(_energy(live).recovery_rate)
    cost_before = float(_energy(live).cognitive_cost)
    class_matrix = NeuromodulatorField.INTERACTION_MATRIX

    _load(live, path)

    assert float(live.neuromodulators.dopamine) == pytest.approx(0.81)
    assert float(live.autonomous_runtime.drive_system.drives["curiosity"]) == pytest.approx(0.66)
    assert tuple(tuple(row) for row in _matrix(live)) == matrix_before
    assert _thresholds(live) == thresholds_before
    assert float(_energy(live).recovery_rate) == pytest.approx(recovery_before)
    assert float(_energy(live).cognitive_cost) == pytest.approx(cost_before)
    assert float(live.neuromodulators.ACC_K_NE) == pytest.approx(genes["nm_acc_k_ne"])
    assert float(live.neuromodulators.ACC_K_CORT) == pytest.approx(genes["nm_acc_k_cort"])
    assert float(live.neuromodulators.ACC_K_HT_INHIBITION) == pytest.approx(genes["nm_acc_k_ht"])
    assert float(live.neuromodulators.DECAY_HALF_LIFE) == pytest.approx(genes["nm_decay_half_life"])
    assert "INTERACTION_MATRIX" in live.neuromodulators.interaction_field.__dict__
    assert NeuromodulatorField.INTERACTION_MATRIX is class_matrix
