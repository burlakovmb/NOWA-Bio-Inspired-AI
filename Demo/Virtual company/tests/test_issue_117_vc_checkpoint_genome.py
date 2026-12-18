"""Issue #117: sandbox restore applies checkpoint.genome; employee mind keeps spawn_default."""

import random

import pytest

from agent_factory import AgentConfig, AgentFactory
from genome import GENE_REGISTRY
from neuromodulators import NeuromodulatorField
from nowa_body.employee_checkpoint import load_mind, save_mind
from nowa_body.employee_session import spawn_employee_agent
from nowa_sandbox.sandbox_agent_factory import create_procurement_agent
from nowa_sandbox.sandbox_checkpoint import load_checkpoint, restore_agent, save_checkpoint
from nowa_sandbox.training_loop import SandboxTrainingResult
from state_codec import (
    AGENT_STATE_FORMAT,
    AGENT_STATE_SCHEMA_VERSION,
    dump_state,
    load_state,
)

_NM_INDEX = {
    "nm_da_ne_weight": (2, 0),
    "nm_ne_da_weight": (0, 2),
    "nm_da_ach_weight": (3, 0),
    "nm_ach_da_weight": (0, 3),
}
_UNEXPRESSED = ("dr_perception_radius_factor", "lt_max_lifespan_factor")


def _phenotype_genes(agent):
    factory = AgentFactory(AgentConfig(actions=list(getattr(agent.selector, "actions", []) or [])))
    stored = getattr(agent, "genome", None)
    agent.genome = None
    try:
        return dict(factory.extract_genome(agent).genes)
    finally:
        agent.genome = stored


def _assert_phenotype(agent, genes):
    restored = _phenotype_genes(agent)
    for key, expected in genes.items():
        if key in _UNEXPRESSED:
            continue
        assert restored[key] == pytest.approx(expected), key


def _assert_spawn_default(agent):
    matrix = agent.neuromodulators.interaction_field.INTERACTION_MATRIX
    assert float(matrix[2][0]) == pytest.approx(-0.2)  # DA -> NE
    assert float(matrix[0][2]) == pytest.approx(0.2)  # NE -> DA
    assert float(matrix[3][0]) == pytest.approx(-0.3)  # DA -> ACh
    assert float(matrix[0][3]) == pytest.approx(-0.3)  # ACh -> DA
    energy = agent.autonomous_runtime.energy_system
    thresholds = agent.autonomous_runtime.hard_limits.drive_thresholds
    assert float(energy.recovery_rate) == pytest.approx(0.05)
    assert float(energy.cognitive_cost) == pytest.approx(0.03)
    assert float(thresholds["curiosity"]) == pytest.approx(0.45)
    assert float(thresholds["social_drive"]) == pytest.approx(0.50)
    neuromodulators = agent.neuromodulators
    assert float(neuromodulators.ACC_K_NE) == pytest.approx(0.5)
    assert float(neuromodulators.ACC_K_CORT) == pytest.approx(0.7)
    assert float(neuromodulators.ACC_K_HT_INHIBITION) == pytest.approx(0.35)
    assert float(neuromodulators.DECAY_HALF_LIFE) == pytest.approx(90.0)


def _strip_legacy_mind(path):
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


def test_sandbox_restore_into_other_seed_matches_checkpoint_genome(tmp_path):
    source = create_procurement_agent("buyer-src", rng=random.Random(40), seed_intuition=False)
    other = create_procurement_agent("buyer-other", rng=random.Random(41), seed_intuition=False)
    if getattr(source, "genome", None) is None or getattr(source, "neuromodulators", None) is None:
        pytest.skip("core agent unavailable")

    source_genes = dict(source.genome.genes)
    other_genes = dict(other.genome.genes)
    assert source_genes != other_genes
    source.neuromodulators.dopamine = 0.64
    source.plasticity.capture_kappa = 0.31
    class_matrix = NeuromodulatorField.INTERACTION_MATRIX

    path = save_checkpoint(tmp_path / "ckpt.pkl", source, SandboxTrainingResult())
    checkpoint = load_checkpoint(path)
    assert checkpoint.genome is not None
    assert dict(checkpoint.genome.genes) == source_genes

    assert restore_agent(checkpoint, other) is True
    _assert_phenotype(other, source_genes)
    for key, (row, col) in _NM_INDEX.items():
        assert float(other.neuromodulators.interaction_field.INTERACTION_MATRIX[row][col]) == pytest.approx(
            source_genes[key]
        )
    assert float(other.neuromodulators.dopamine) == pytest.approx(0.64)
    assert float(other.plasticity.capture_kappa) == pytest.approx(0.31)
    assert other.sleep_manager.labile is other.labile
    assert other.sleep_manager.plasticity is other.plasticity
    assert other.genome.genes != other_genes
    for key in GENE_REGISTRY:
        if key in _UNEXPRESSED:
            continue
        assert other.genome.genes[key] == pytest.approx(source_genes[key])
    assert NeuromodulatorField.INTERACTION_MATRIX is class_matrix


def test_employee_mind_keeps_spawn_default_phenotype(tmp_path):
    source = spawn_employee_agent("buyer")
    if getattr(source, "neuromodulators", None) is None or getattr(source, "autonomous_runtime", None) is None:
        pytest.skip("core agent unavailable")
    _assert_spawn_default(source)

    path = tmp_path / "mind.nowa"
    save_mind(source, path)
    restored = spawn_employee_agent("buyer-restored")
    load_mind(restored, path)
    _assert_spawn_default(restored)
    assert "INTERACTION_MATRIX" in restored.neuromodulators.interaction_field.__dict__


def test_employee_legacy_mind_keeps_spawn_default_phenotype(tmp_path):
    source = spawn_employee_agent("buyer")
    if getattr(source, "neuromodulators", None) is None or getattr(source, "autonomous_runtime", None) is None:
        pytest.skip("core agent unavailable")

    path = tmp_path / "mind.nowa"
    save_mind(source, path)
    _strip_legacy_mind(path)
    class_matrix = NeuromodulatorField.INTERACTION_MATRIX

    restored = spawn_employee_agent("buyer-legacy")
    load_mind(restored, path)

    _assert_spawn_default(restored)
    assert "INTERACTION_MATRIX" in restored.neuromodulators.interaction_field.__dict__
    assert NeuromodulatorField.INTERACTION_MATRIX is class_matrix
