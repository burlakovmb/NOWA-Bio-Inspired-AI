"""Issue #111: honest colony speed bench and a pygame wall_s loop budget."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import random
import time
from pathlib import Path

import pytest

from colony_agent import SLEEP_CONSOLIDATION_INTERVAL_S, ChinchillaAgent
from colony_gui.app import build_demo_runner, run_pygame_demo
from genome import GenomeVector
from simulation_runner import SimulationRunner

_BENCH_PATH = Path(__file__).resolve().parents[1] / "tools" / "bench_speed.py"


def _load_bench():
    spec = importlib.util.spec_from_file_location("colony_bench_speed_issue111", _BENCH_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeHippocampus:
    def __init__(self, size: int, capacity: int = 1024) -> None:
        self.experiences = [None] * int(size)
        self.max_experiences = int(capacity)


class _FakeAgent:
    def __init__(self, size: int, capacity: int = 1024) -> None:
        self.hippocampus = _FakeHippocampus(size, capacity)


class _FakeRunner:
    def __init__(self, sizes: list[int], capacity: int = 1024) -> None:
        self.agents = [_FakeAgent(size, capacity) for size in sizes]
        self.sim_time = 0.0
        self.total_births = 0
        self.total_deaths = 0
        self.ticks = 0

    def tick(self, dt: float) -> None:
        self.ticks += 1
        self.sim_time += float(dt)


def _seeded_colony(seed: int, count: int, journal: str, allow_births: bool = True) -> SimulationRunner:
    rng = random.Random(seed)
    runner = SimulationRunner(death_journal_path=journal, allow_births=allow_births)
    for index in range(count):
        runner.add_agent(
            ChinchillaAgent(
                sex="F" if index % 2 == 0 else "M",
                name=f"c{index}",
                agent_id=f"issue111-{seed}-{index}",
                rng_seed=seed * 100 + index,
                genome=GenomeVector.random(rng),
            )
        )
    return runner


def _fingerprint(runner: SimulationRunner) -> list[tuple]:
    rows = []
    for agent in runner.agents:
        hip = agent.hippocampus
        signatures = tuple(
            (
                tuple(sorted(sig.feature_set)),
                round(float(sig.activation_weight), 5),
                round(float(exp.activation_energy), 5),
                round(float(exp.reward), 5),
            )
            for exp, sig in zip(hip.experiences, hip.signatures)
        )
        rows.append(
            (
                agent.position,
                agent.current_action,
                round(float(agent.energy), 5),
                round(float(agent.hunger), 5),
                round(float(agent.thirst), 5),
                round(float(getattr(agent, "stress", 0.0)), 5),
                len(hip.experiences),
                signatures,
            )
        )
    return rows


def _run_seeded(seed: int, journal: str, allow_births: bool = True) -> list[tuple]:
    state = random.getstate()
    random.seed(seed)
    try:
        runner = _seeded_colony(seed, 3, journal, allow_births=allow_births)
        runner.run_for(2.5, dt=0.25)
        return _fingerprint(runner)
    finally:
        random.setstate(state)


def test_memory_fill_stats_min_median_max() -> None:
    bench = _load_bench()
    runner = _FakeRunner([10, 40, 20, 30])
    stats = bench.memory_fill_stats(runner)
    assert stats["min"] == 10.0
    assert stats["median"] == 25.0
    assert stats["max"] == 40.0
    assert stats["capacity"] == 1024.0


def test_warm_until_full_tiny_budget_reports_stop_and_stats() -> None:
    bench = _load_bench()
    runner = _FakeRunner([3, 7, 5], capacity=16)
    report = bench.warm_until_full(runner, 0.0)
    assert report["stop"] == "budget"
    assert report["agents_start"] == 3
    assert report["agents_end"] == 3
    assert report["births"] == 0
    assert report["deaths"] == 0
    assert report["memory_min"] == 3.0
    assert report["memory_median"] == 5.0
    assert report["memory_max"] == 7.0
    assert report["capacity"] == 16.0
    assert runner.ticks == 0

    full = _FakeRunner([16, 4], capacity=16)
    filled = bench.warm_until_full(full, 1.0)
    assert filled["stop"] == "full"
    assert filled["memory_max"] == 16.0
    assert full.ticks == 0


def test_measure_ticks_runs_exactly_n_ticks(tmp_path) -> None:
    bench = _load_bench()
    runner = _seeded_colony(3, 2, str(tmp_path / "ticks.jsonl"))
    row = bench.measure(runner, 10.0, wall_s=8.0, max_ticks=5)
    assert int(row["ticks"]) == 5
    assert row["agents"] == 2.0
    assert row["wall_s"] > 0.0
    assert "memory_min" in row and "memory_median" in row and "memory_max" in row


def test_measure_ticks_1x_achieved_near_realtime(tmp_path, monkeypatch) -> None:
    bench = _load_bench()
    clock = {"t": 0.0}

    def fake_perf_counter() -> float:
        clock["t"] += 0.0005
        return clock["t"]

    monkeypatch.setattr(bench.time, "perf_counter", fake_perf_counter)
    runner = _seeded_colony(3, 2, str(tmp_path / "pace.jsonl"), allow_births=False)
    row = bench.measure(runner, 1.0, wall_s=8.0, max_ticks=8)
    assert int(row["ticks"]) == 8
    assert 0.5 <= float(row["achieved"]) <= 1.5


def test_seed_repeats_demo_colony_composition() -> None:
    left = build_demo_runner(4, seed=1)
    right = build_demo_runner(4, seed=1)
    assert [agent.sex for agent in left.agents] == [agent.sex for agent in right.agents]
    assert [agent.genome.to_array() for agent in left.agents] == [
        agent.genome.to_array() for agent in right.agents
    ]
    other = build_demo_runner(4, seed=2)
    assert [agent.genome.to_array() for agent in left.agents] != [
        agent.genome.to_array() for agent in other.agents
    ]


def test_no_births_holds_population_when_birth_would_occur(tmp_path) -> None:
    runner = SimulationRunner(
        death_journal_path=str(tmp_path / "nobirth.jsonl"),
        seed=14,
        allow_births=False,
    )
    mother = ChinchillaAgent(
        sex="F",
        name="mother",
        agent_id="mother-111",
        is_mature=True,
        position="door",
        rng_seed=14,
        physiology_as_policy=True,
        action_hold=False,
    )
    father = ChinchillaAgent(
        sex="M",
        name="father",
        agent_id="father-111",
        is_mature=True,
        position="house",
        rng_seed=15,
        physiology_as_policy=True,
        action_hold=False,
    )
    runner.add_agent(mother)
    runner.add_agent(father)
    mother.hunger = 0.82
    mother.thirst = 0.15
    mother.energy = 1.0
    mother.wakefulness.wakefulness = 0.2
    mother.is_pregnant = True
    mother.gestation_timer = 0.3
    mother._current_mate_id = father.agent_id
    father.hunger = 0.1
    father.thirst = 0.1
    father.energy = 1.0
    father.wakefulness.wakefulness = 0.95
    father._sleep_consolidation_accum_s = SLEEP_CONSOLIDATION_INTERVAL_S - 1.0
    for _ in range(12):
        runner.tick(0.25)
    assert runner.total_births == 0
    assert len(runner.agents) == 2
    assert mother.pending_offspring_list == []
    assert mother.is_pregnant is False
    mother._start_pregnancy(father.agent_id)
    runner.tick(0.25)
    assert mother.is_pregnant is False
    assert mother.pending_offspring_list == []
    assert len(runner.agents) == 2

    born = SimulationRunner(
        death_journal_path=str(tmp_path / "birth.jsonl"),
        seed=14,
    )
    mother_b = ChinchillaAgent(
        sex="F",
        name="mother",
        agent_id="mother-111b",
        is_mature=True,
        position="door",
        rng_seed=14,
        physiology_as_policy=True,
        action_hold=False,
    )
    father_b = ChinchillaAgent(
        sex="M",
        name="father",
        agent_id="father-111b",
        is_mature=True,
        position="house",
        rng_seed=15,
        physiology_as_policy=True,
        action_hold=False,
    )
    born.add_agent(mother_b)
    born.add_agent(father_b)
    mother_b.hunger = 0.82
    mother_b.thirst = 0.15
    mother_b.energy = 1.0
    mother_b.wakefulness.wakefulness = 0.2
    mother_b.is_pregnant = True
    mother_b.gestation_timer = 0.3
    mother_b._current_mate_id = father_b.agent_id
    father_b.hunger = 0.1
    father_b.thirst = 0.1
    father_b.energy = 1.0
    father_b.wakefulness.wakefulness = 0.95
    father_b._sleep_consolidation_accum_s = SLEEP_CONSOLIDATION_INTERVAL_S - 1.0
    for _ in range(12):
        born.tick(0.25)
    assert born.total_births >= 1
    assert len(born.agents) >= 3


def test_default_runner_and_demo_builder_keep_prior_trajectory(tmp_path) -> None:
    default_fp = _run_seeded(7, str(tmp_path / "default.jsonl"), allow_births=True)
    explicit = SimulationRunner(allow_births=True)
    assert explicit.allow_births is True
    again = _run_seeded(7, str(tmp_path / "again.jsonl"), allow_births=True)
    assert default_fp
    assert len(default_fp) == len(again)
    for one, other in zip(default_fp, again):
        assert one[0] == other[0]
        assert one[1] == other[1]
        assert one[6] == other[6]

    demo = build_demo_runner(4)
    assert len(demo.agents) == 4
    assert demo.allow_births is True
    assert all(getattr(agent, "generation", 0) == 0 for agent in demo.agents)


def test_default_seed7_trajectory_hash_is_pinned(tmp_path) -> None:
    """Seed 7, 3 agents, 2.5 s: SHA-256 of the issue #53 fingerprint."""
    original = time.time
    time.time = lambda: 1_700_000_000.0
    state = random.getstate()
    random.seed(7)
    try:
        rng = random.Random(7)
        runner = SimulationRunner(death_journal_path=str(tmp_path / "hash.jsonl"))
        for index in range(3):
            runner.add_agent(
                ChinchillaAgent(
                    sex="F" if index % 2 == 0 else "M",
                    name=f"c{index}",
                    agent_id=f"issue53-7-{index}",
                    rng_seed=700 + index,
                    genome=GenomeVector.random(rng),
                )
            )
        runner.run_for(2.5, dt=0.25)
        digest = hashlib.sha256(repr(_fingerprint(runner)).encode()).hexdigest()
    finally:
        random.setstate(state)
        time.time = original
    assert digest == "fb015f809c7310c0ca90349ee261b383b40ca2dcf4cc0cde0a32a75ac5316499"


def test_slow_pygame_setup_still_runs_loop(tmp_path, monkeypatch) -> None:
    pygame = pytest.importorskip("pygame")
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    if pygame.get_init():
        pygame.quit()

    original = pygame.font.SysFont

    def slow_sysfont(*args, **kwargs):
        time.sleep(0.8)
        return original(*args, **kwargs)

    monkeypatch.setattr(pygame.font, "SysFont", slow_sysfont)
    runner = _seeded_colony(3, 2, str(tmp_path / "gui.jsonl"))
    before = float(runner.sim_time)
    profile: dict[str, float] = {}
    run_pygame_demo(runner=runner, speed=10.0, wall_s=0.6, frame_profile=profile)
    assert float(runner.sim_time) > before
    assert profile["paints"] >= 1.0
    assert profile["sim_advanced_s"] > 0.0
    assert profile["loop_wall_s"] > 0.0
