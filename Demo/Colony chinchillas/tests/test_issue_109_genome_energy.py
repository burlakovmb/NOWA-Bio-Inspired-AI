"""Issue #109: sleep restores energy with or without a genome."""

from __future__ import annotations

import random

import pytest

from colony_agent import SLEEP_WAKEFULNESS_THRESHOLD, ChinchillaAgent
from genome import GENE_REGISTRY, GenomeVector
from shared_resources import SharedResources
from simulation_runner import SimulationRunner


def _ready_for_need_sleep(agent: ChinchillaAgent) -> None:
    agent.colony = [agent]
    agent.resources = SharedResources()
    agent.hunger = 0.10
    agent.thirst = 0.10
    agent.energy = 0.40
    agent.is_sleeping = False
    agent.current_action = "sleep"
    agent.wakefulness.wakefulness = SLEEP_WAKEFULNESS_THRESHOLD + 0.05


def _recover_in_sleep(agent: ChinchillaAgent) -> tuple[float, float]:
    _ready_for_need_sleep(agent)
    before = float(agent.energy)
    agent._apply_sleep_recovery(10.0)
    return before, float(agent.energy)


def test_animal_without_genome_keeps_genome_absent_and_gets_default_runtime() -> None:
    agent = ChinchillaAgent(sex="F", rng_seed=109)

    assert agent.genome is None
    assert agent.autonomous_runtime is not None
    assert agent.sleep_manager.stability_index_threshold == pytest.approx(0.5)


def test_sleep_recovers_energy_without_genome() -> None:
    agent = ChinchillaAgent(sex="M", rng_seed=1091)
    before, after = _recover_in_sleep(agent)

    assert agent.genome is None
    assert agent.is_sleeping is True
    assert after > before


def test_sleep_recovers_energy_with_genome_and_keeps_phenotype() -> None:
    genes = {key: descriptor.default for key, descriptor in GENE_REGISTRY.items()}
    genes["lr_consolidation_threshold"] = 0.22
    genome = GenomeVector(genes=genes, lineage_id="issue-109")
    agent = ChinchillaAgent(sex="F", rng_seed=1092, genome=genome)
    before, after = _recover_in_sleep(agent)

    assert agent.genome is not None
    assert agent.genome.genes["lr_consolidation_threshold"] == pytest.approx(0.22)
    assert agent.sleep_manager.stability_index_threshold == pytest.approx(0.22)
    assert agent.autonomous_runtime is not None
    assert agent.is_sleeping is True
    assert after > before


def test_genome_founders_match_gui_random_draw() -> None:
    rng = random.Random(109)
    agent = ChinchillaAgent(
        sex="F",
        generation=0,
        rng_seed=1093,
        genome=GenomeVector.random(rng),
    )
    assert agent.genome is not None
    assert agent.autonomous_runtime is not None


def test_short_run_founders_without_genome_do_not_die_of_exhaustion() -> None:
    """CI stand-in for the 90 sim-min check: default runtime keeps sleep recovery."""
    runner = SimulationRunner(seed=109, allow_births=False)
    agents = []
    for index in range(4):
        agent = ChinchillaAgent(
            sex="F" if index % 2 == 0 else "M",
            rng_seed=10900 + index,
            physiology_as_policy=True,
        )
        runner.add_agent(agent)
        agents.append(agent)

    runner.run_for(180.0, dt=0.5)

    assert runner.resources.food_pellets > 0.0 or runner.resources.hay > 0.0
    assert runner.resources.water > 0.0
    for agent in agents:
        assert agent.genome is None
        assert agent.mortality_system.cause_of_death != "exhaustion"
        assert not agent.mortality_system.is_dead()
        assert float(agent.energy) > 0.08
