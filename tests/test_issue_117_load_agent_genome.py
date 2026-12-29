"""Issue #117: agent load keeps genome phenotype, including legacy saves.

``AGENT_STATE_SCHEMA_VERSION`` stays 1. New keys are optional. A file that
predates them must not replace a matrix or autonomous configuration already
installed on the live agent, and must not mutate the class interaction matrix.
"""

import random
import time
from pathlib import Path

import pytest

from agent import (
    _AFFECTIVE_RNG_SALT,
    _REALIZER_RNG_SALT,
    _SELECTOR_RNG_SALT,
    _SLEEP_RNG_SALT,
    _fork_rng,
)
from agent_factory import AgentConfig, AgentFactory
from genome import GENE_REGISTRY, GenomeVector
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
_NEW_GENES = (
    "wk_accumulation_factor",
    "wk_recovery_factor",
    "lr_similarity_threshold",
    "im_goal_bias",
    "im_confidence_decay",
    "im_novelty_weight",
    "im_value_blend",
)
# No runtime slot on the core agent.
_UNEXPRESSED = ("dr_perception_radius_factor", "lt_max_lifespan_factor")
_DECISION_ACTIONS = ("forage", "school", "flee", "hide", "rest", "explore", "mate")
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


def _expressed_off(restored, expected):
    off = []
    for key in GENE_REGISTRY:
        if key in _UNEXPRESSED:
            continue
        if restored[key] != pytest.approx(expected[key]):
            off.append(key)
    return off


def _strip_new_phenotype_keys(path):
    state = load_state(
        path,
        expected_format=AGENT_STATE_FORMAT,
        supported_versions=(AGENT_STATE_SCHEMA_VERSION,),
    )
    wake = state.get("wakefulness")
    if isinstance(wake, dict):
        wake.pop("accumulation_rate", None)
        wake.pop("recovery_rate", None)
    state.pop("hippocampus_activation_similarity_threshold", None)
    state.pop("imagination", None)
    dump_state(
        path,
        state,
        format_id=AGENT_STATE_FORMAT,
        schema_version=AGENT_STATE_SCHEMA_VERSION,
    )


def _live_new_phenotype(agent):
    engine = agent.imagination_engine
    return {
        "accumulation_rate": float(agent.wakefulness.accumulation_rate),
        "recovery_rate": float(agent.wakefulness.recovery_rate),
        "similarity": float(agent.hippocampus.activation_similarity_threshold),
        "goal_bias": float(engine.goal_bias),
        "confidence_decay": float(engine.confidence_decay),
        "novelty": float(engine.state_novelty_weight),
        "value_blend": float(agent.imagination_value_blend),
    }


def test_cross_genome_load_keeps_the_seven_phenotype_genes(tmp_path):
    factory = _factory()
    source = _spawn(factory, 41)
    genes = dict(factory.extract_genome(source).genes)
    path = _save(source, tmp_path)
    document = load_state(
        path,
        expected_format=AGENT_STATE_FORMAT,
        supported_versions=(AGENT_STATE_SCHEMA_VERSION,),
    )
    assert "accumulation_rate" in document["wakefulness"]
    assert "recovery_rate" in document["wakefulness"]
    assert "hippocampus_activation_similarity_threshold" in document
    assert set(document["imagination"]) == {
        "goal_bias",
        "confidence_decay",
        "state_novelty_weight",
        "value_blend",
        "rng_state",
    }

    target = _spawn(factory, 42)
    stored_genome = target.genome
    assert factory.extract_genome(target).genes != genes
    _load(target, path)

    # The file carries phenotype, not the genome object. extract_genome still
    # returns the destination GenomeVector.
    assert target.genome is stored_genome
    assert factory.extract_genome(target) is stored_genome
    restored = _reconstructed_genes(factory, target)
    assert _expressed_off(restored, genes) == []
    for key in _NEW_GENES:
        assert restored[key] == pytest.approx(genes[key]), key
    for key in _LISTED_GENES:
        assert restored[key] == pytest.approx(genes[key]), key


def test_legacy_file_keeps_live_values_of_the_seven_genes(tmp_path):
    factory = _factory()
    source = _spawn(factory, 51)
    path = _save(source, tmp_path)
    _strip_new_phenotype_keys(path)

    live = _spawn(factory, 52)
    before = _live_new_phenotype(live)
    assert before != _live_new_phenotype(source)
    _load(live, path)
    assert _live_new_phenotype(live) == before


def _reseed(agent, seed):
    agent._rng = random.Random(seed)
    agent._rng_controls_thalamic = True
    agent._action_rng = _fork_rng(agent._rng, _REALIZER_RNG_SALT)
    agent.selector.rng = _fork_rng(agent._rng, _SELECTOR_RNG_SALT)
    manager = getattr(agent, "sleep_manager", None)
    if manager is not None and not getattr(manager, "_rng_supplied", False):
        manager._rng = _fork_rng(agent._rng, _SLEEP_RNG_SALT)
    background = getattr(agent, "affective_background", None)
    if background is not None:
        background.rng = _fork_rng(agent._rng, _AFFECTIVE_RNG_SALT)


def _contexts(count, seed):
    rng = random.Random(seed)
    rows = []
    for _ in range(count):
        danger = rng.random() < 0.4
        context = [
            "threat:near" if danger else "threat:none",
            "food:" + rng.choice(("near", "far")),
        ]
        rows.append((context, danger))
    return rows


def _run_decisions(agent, contexts):
    actions = []
    rewards = []
    for index, (context, danger) in enumerate(contexts):
        decided = agent.step(
            context_events=context, reward=None, decision_only=True, dt=1.5
        )
        action = decided if decided in _DECISION_ACTIONS else "rest"
        reward = (0.5 if action in ("flee", "hide") else -0.5) if danger else 0.0
        agent.commit_executed_transition(
            action=action,
            reward=reward,
            context_events=context,
            decided_action=decided or None,
            overridden=action != decided,
        )
        actions.append(action)
        rewards.append(reward)
        if (index + 1) % 8 == 0:
            agent.sleep(cycles=1)
    runtime = agent.autonomous_runtime
    energy = None if runtime is None else float(runtime.energy_system.energy)
    return {
        "actions": actions,
        "rewards": rewards,
        "dopamine": float(agent.neuromodulators.dopamine),
        "norepinephrine": float(agent.neuromodulators.norepinephrine),
        "energy": energy,
        "wakefulness": float(agent.wakefulness.wakefulness),
    }


def test_cross_genome_load_matches_uninterrupted_decisions(tmp_path, monkeypatch):
    # Hippocampal decay reads the wall clock. The two lives run one after the
    # other, so a frozen clock keeps the later load on the same decay as the
    # uninterrupted source.
    monkeypatch.setattr(time, "time", lambda: 1_700_000_000.0)
    factory = AgentFactory(AgentConfig(actions=list(_DECISION_ACTIONS)))
    source = _spawn(factory, 61)
    source.plasticity.expected_wake_interval_s = 12.0
    warmup = _contexts(8, seed=610)
    _run_decisions(source, warmup)
    genes = dict(factory.extract_genome(source).genes)
    path = _save(source, tmp_path)

    comparison = _contexts(16, seed=611)
    _reseed(source, 7001)
    uninterrupted = _run_decisions(source, comparison)

    target = _spawn(factory, 62)
    _load(target, path)
    assert _expressed_off(_reconstructed_genes(factory, target), genes) == []
    _reseed(target, 7001)
    restored = _run_decisions(target, comparison)

    assert restored["actions"] == uninterrupted["actions"]
    assert restored["rewards"] == uninterrupted["rewards"]
    assert restored["dopamine"] == pytest.approx(uninterrupted["dopamine"])
    assert restored["norepinephrine"] == pytest.approx(uninterrupted["norepinephrine"])
    assert restored["energy"] == pytest.approx(uninterrupted["energy"])
    assert restored["wakefulness"] == pytest.approx(uninterrupted["wakefulness"])
