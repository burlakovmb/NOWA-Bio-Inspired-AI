"""Colony components take six genome fields at creation, birth, and load.

``lr_consolidation_threshold`` is written onto ``stability_index_threshold``.
No genome leaves the ``SleepManager`` default 0.5. A default genome uses the
registry value 0.3.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from colony_agent import (
    SLEEP_RECOVERY_DURATION_FACTOR,
    WAKEFULNESS_ACCUMULATION_FACTOR,
    ChinchillaAgent,
)
from colony_storage import ColonyStorage
from genome import GENE_REGISTRY, GenomeVector
from learning_guard import stable_fingerprint
from shared_resources import SharedResources
from simulation_runner import SimulationRunner
from wakefulness import WakefulnessState


def _custom_genome() -> GenomeVector:
    genes = {key: descriptor.default for key, descriptor in GENE_REGISTRY.items()}
    genes.update(
        {
            "wk_circadian_amplitude": 0.42,
            "wk_circadian_phase": 0.8,
            "wk_accumulation_factor": 1.5,
            "wk_recovery_factor": 0.5,
            "lr_similarity_threshold": 0.45,
            "lr_consolidation_threshold": 0.22,
        }
    )
    return GenomeVector(genes=genes, lineage_id="custom")


def _phenotype(agent: ChinchillaAgent) -> dict[str, float]:
    wake = agent.wakefulness
    return {
        "circadian_amplitude": float(wake.circadian_amplitude),
        "circadian_phase": float(wake.circadian_phase),
        "accumulation_rate": float(wake.accumulation_rate),
        "recovery_rate": float(wake.recovery_rate),
        "similarity_threshold": float(agent.hippocampus.activation_similarity_threshold),
        "consolidation_threshold": float(agent.sleep_manager.stability_index_threshold),
    }


def _assert_same_phenotype(left: ChinchillaAgent, right: ChinchillaAgent) -> None:
    got = _phenotype(left)
    expected = _phenotype(right)
    for key, value in expected.items():
        assert got[key] == pytest.approx(value), key


def test_no_genome_keeps_constructor_components() -> None:
    agent = ChinchillaAgent(sex="F", name="bare", rng_seed=1)

    assert agent.genome is None
    phenotype = _phenotype(agent)
    assert phenotype["similarity_threshold"] == pytest.approx(0.6)
    assert phenotype["consolidation_threshold"] == pytest.approx(0.5)
    assert phenotype["circadian_amplitude"] == pytest.approx(WakefulnessState.CIRCADIAN_AMPLITUDE)
    assert phenotype["circadian_phase"] == pytest.approx(WakefulnessState.CIRCADIAN_PHASE)
    assert phenotype["accumulation_rate"] == pytest.approx(WakefulnessState.ACCUMULATION_RATE)
    assert phenotype["recovery_rate"] == pytest.approx(WakefulnessState.RECOVERY_RATE)
    assert agent.sleep_manager.hippocampus is agent.hippocampus


def test_default_genome_matches_no_genome_except_consolidation_gene() -> None:
    bare = ChinchillaAgent(sex="F", name="bare", rng_seed=1)
    agent = ChinchillaAgent(
        sex="F",
        name="founder",
        rng_seed=1,
        genome=GenomeVector.default(),
    )

    bare_phenotype = _phenotype(bare)
    agent_phenotype = _phenotype(agent)
    for key, value in bare_phenotype.items():
        if key == "consolidation_threshold":
            continue
        assert agent_phenotype[key] == pytest.approx(value), key
    gene_default = float(GENE_REGISTRY["lr_consolidation_threshold"].default)
    assert gene_default == pytest.approx(0.3)
    assert agent.genome is not None
    assert agent.genome.genes["lr_consolidation_threshold"] == pytest.approx(gene_default)
    assert bare_phenotype["consolidation_threshold"] == pytest.approx(0.5)
    assert agent.sleep_manager.stability_index_threshold == pytest.approx(gene_default)


def test_custom_genome_scales_rates_without_replacing_colony_clock() -> None:
    agent = ChinchillaAgent(sex="M", name="ada", rng_seed=2, genome=_custom_genome())
    phenotype = _phenotype(agent)

    assert phenotype["circadian_amplitude"] == pytest.approx(0.42)
    assert phenotype["circadian_phase"] == pytest.approx(0.8)
    assert phenotype["similarity_threshold"] == pytest.approx(0.45)
    assert phenotype["accumulation_rate"] == pytest.approx(WakefulnessState.ACCUMULATION_RATE * 1.5)
    assert phenotype["recovery_rate"] == pytest.approx(WakefulnessState.RECOVERY_RATE * 0.5)
    assert phenotype["accumulation_rate"] != pytest.approx(
        WakefulnessState.ACCUMULATION_RATE * WAKEFULNESS_ACCUMULATION_FACTOR * 1.5
    )
    assert WAKEFULNESS_ACCUMULATION_FACTOR == pytest.approx(30.0)
    assert SLEEP_RECOVERY_DURATION_FACTOR == pytest.approx(22.0)
    assert agent.genome is not None
    assert agent.genome.genes["lr_consolidation_threshold"] == pytest.approx(0.22)
    assert phenotype["consolidation_threshold"] == pytest.approx(0.22)

    agent.wakefulness.wakefulness = 0.0
    agent.wakefulness.update_waking(elapsed_seconds=1.0 * WAKEFULNESS_ACCUMULATION_FACTOR)
    assert agent.wakefulness.wakefulness == pytest.approx(
        WAKEFULNESS_ACCUMULATION_FACTOR * phenotype["accumulation_rate"]
    )

    agent.wakefulness.wakefulness = 0.5
    recovery_s = agent._sleep_recovery_duration_s(1.0)
    assert recovery_s == pytest.approx(SLEEP_RECOVERY_DURATION_FACTOR)
    agent.wakefulness.update_sleeping(elapsed_seconds=recovery_s)
    assert agent.wakefulness.wakefulness == pytest.approx(0.5 - recovery_s * phenotype["recovery_rate"])


def test_creation_birth_and_load_match_for_one_genome(monkeypatch, tmp_path: Path) -> None:
    target = _custom_genome()

    def _fixed_crossover(self, other, alpha=0.5, mode="arithmetic", rng=None):
        del self, other, alpha, mode, rng
        return target, target

    def _fixed_mutate(self, rate=0.05, sigma_scale=1.0, rng=None):
        del self, rate, sigma_scale, rng
        return target

    monkeypatch.setattr(GenomeVector, "crossover", _fixed_crossover)
    monkeypatch.setattr(GenomeVector, "mutate", _fixed_mutate)

    created = ChinchillaAgent(sex="F", name="created", rng_seed=3, genome=target)
    mother = ChinchillaAgent(
        sex="F",
        name="mother",
        is_mature=True,
        rng_seed=4,
        genome=GenomeVector.default(),
    )
    father = ChinchillaAgent(
        sex="M",
        name="father",
        is_mature=True,
        rng_seed=5,
        genome=GenomeVector.default(),
    )
    mother.colony = [mother, father]
    father.colony = [mother, father]
    child = mother._create_offspring(father)

    assert child.genome is target
    _assert_same_phenotype(child, created)
    assert child.sleep_manager.hippocampus is child.hippocampus

    runner = SimulationRunner()
    runner.add_agent(created)
    storage = ColonyStorage(save_dir=tmp_path)
    saved = storage.save_colony(runner, "genes.json")
    loaded_runner = storage.load_colony(saved)
    loaded = loaded_runner.agents[0]

    _assert_same_phenotype(loaded, created)
    assert loaded.genome is not None
    assert loaded.genome.genes["lr_consolidation_threshold"] == pytest.approx(0.22)
    assert loaded.genome.genes["wk_accumulation_factor"] == pytest.approx(1.5)
    assert loaded.genome.genes["lr_similarity_threshold"] == pytest.approx(0.45)
    assert loaded.sleep_manager.stability_index_threshold == pytest.approx(0.22)


def test_save_without_genome_reloads_constructor_components(tmp_path: Path) -> None:
    bare = ChinchillaAgent(sex="M", name="legacy", rng_seed=6)
    runner = SimulationRunner()
    runner.add_agent(bare)
    storage = ColonyStorage(save_dir=tmp_path)
    saved = storage.save_colony(runner, "legacy.json")
    loaded = storage.load_colony(saved).agents[0]

    assert loaded.genome is None
    _assert_same_phenotype(loaded, bare)
    assert loaded.hippocampus.activation_similarity_threshold == pytest.approx(0.6)
    assert loaded.sleep_manager.stability_index_threshold == pytest.approx(0.5)


def test_second_colony_apply_keeps_components_and_level() -> None:
    from agent_factory import AgentConfig, AgentFactory
    from learning_guard import initializing

    agent = ChinchillaAgent(sex="F", name="twice", rng_seed=7, genome=_custom_genome())
    before = _phenotype(agent)
    level = 0.25
    agent.wakefulness.wakefulness = level

    with initializing():
        AgentFactory(AgentConfig(actions=list(agent.base_abilities)))._apply_genome_to_agent(
            agent,
            agent.genome.to_agent_params(),
        )

    got = _phenotype(agent)
    for key, value in before.items():
        assert got[key] == pytest.approx(value), key
    assert agent.wakefulness.wakefulness == pytest.approx(level)
    assert agent.sleep_manager.stability_index_threshold == pytest.approx(0.22)


def test_genome_agent_keeps_stable_tier_until_sleep(monkeypatch) -> None:
    monkeypatch.setenv("NOWA_STRICT_LEARNING", "1")
    agent = ChinchillaAgent(
        sex="F",
        name="Luna",
        rng_seed=1,
        genome=_custom_genome(),
        physiology_as_policy=True,
    )
    agent.colony = [agent]
    agent.resources = SharedResources()
    agent.hunger = 0.2
    agent.thirst = 0.2
    agent.wakefulness.wakefulness = 0.1

    before = stable_fingerprint(agent)
    for _ in range(4):
        agent.sim_step(1.0)

    assert stable_fingerprint(agent) == before
    agent.sleep(cycles=1, sleep_duration_seconds=0.0)
    assert stable_fingerprint(agent) != before
