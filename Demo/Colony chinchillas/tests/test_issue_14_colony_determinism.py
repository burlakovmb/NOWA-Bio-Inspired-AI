"""Issue #14 PR-2: colony births, sleep, and zone walks repeat from a seed.

Wall-clock ``time.time()`` stays in ``IntentTrace`` (and the core). These
tests freeze it so the comparison is the seeded streams, not the clock.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

_COLONY_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_COLONY_SRC) not in sys.path:
    sys.path.insert(0, str(_COLONY_SRC))

from colony_agent import SLEEP_CONSOLIDATION_INTERVAL_S, ChinchillaAgent
from simulation_runner import SimulationRunner

_CLOCK = 1_700_000_000.0
_REPO = Path(__file__).resolve().parents[3]


@contextmanager
def _frozen_clock(stamp: float = _CLOCK):
    original = time.time
    time.time = lambda: stamp
    try:
        yield
    finally:
        time.time = original


def _rng_token(rng: random.Random | None) -> list | None:
    if rng is None:
        return None
    version, state, gauss = rng.getstate()
    return [version, list(state), gauss]


def _offspring_record(agent: ChinchillaAgent) -> dict:
    return {
        "agent_id": agent.agent_id,
        "sex": agent.sex,
        "name": agent.name,
        "generation": agent.generation,
        "parents": [agent.parents[0], agent.parents[1]],
        "position": agent.position,
        "hunger": agent.hunger,
        "thirst": agent.thirst,
        "food": agent._food_source_preference,
        "duration_rng": _rng_token(agent._duration_rng),
        "motor_rng": _rng_token(agent._rng),
        "sleep_rng": _rng_token(agent.sleep_manager._rng),
        "affect_rng": _rng_token(agent.affective_space.rng),
        "selector_rng": _rng_token(getattr(agent.selector, "rng", None)),
    }


def _colony_snapshot(seed: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="colony14-") as folder:
        runner = SimulationRunner(
            seed=seed,
            death_journal_path=str(Path(folder) / "deaths.jsonl"),
        )
        mother = ChinchillaAgent(
            sex="F",
            name="mother",
            agent_id="mother-14",
            is_mature=True,
            position="door",
            rng_seed=seed,
            physiology_as_policy=True,
            action_hold=False,
        )
        father = ChinchillaAgent(
            sex="M",
            name="father",
            agent_id="father-14",
            is_mature=True,
            position="house",
            rng_seed=seed + 1,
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

        trace = []

        def _trace_row() -> list[dict]:
            return [
                {
                    "id": agent.agent_id,
                    "position": agent.position,
                    "action": agent.current_action,
                    "sleeping": bool(agent.is_sleeping),
                }
                for agent in runner.agents
            ]

        trace.append(_trace_row())
        for _ in range(12):
            runner.tick(0.25)
            trace.append(_trace_row())
        offspring = [agent for agent in runner.agents if agent.generation >= 1]
        return {
            "births": runner.total_births,
            "sim_time": runner.sim_time,
            "trace": trace,
            "offspring": [_offspring_record(agent) for agent in offspring],
            "mother_position": mother.position,
            "father_action": father.current_action,
            "father_sleeping": bool(father.is_sleeping or father.current_action == "sleep"),
            "father_consolidation_accum": father._sleep_consolidation_accum_s,
            "father_sleep_rng": _rng_token(father.sleep_manager._rng),
            "agent_count": len(runner.agents),
        }


def colony_snapshot(seed: int = 14) -> dict:
    """One seeded colony with a birth, a sleep bout, and a walk off ``door``."""
    saved = dict(ChinchillaAgent._generation_name_counters)
    ChinchillaAgent._generation_name_counters.clear()
    try:
        with _frozen_clock():
            return _colony_snapshot(seed)
    finally:
        ChinchillaAgent._generation_name_counters.clear()
        ChinchillaAgent._generation_name_counters.update(saved)


def _assert_lived(snapshot: dict) -> None:
    assert snapshot["births"] >= 1
    assert snapshot["offspring"]
    assert snapshot["mother_position"] != "door"
    assert snapshot["father_sleeping"] is True
    assert snapshot["father_consolidation_accum"] < SLEEP_CONSOLIDATION_INTERVAL_S - 1.0
    moved = {
        row["position"]
        for tick in snapshot["trace"]
        for row in tick
        if row["id"] == "mother-14"
    }
    assert "door" in moved
    assert len(moved) >= 2
    for child in snapshot["offspring"]:
        parsed = uuid.UUID(child["agent_id"])
        assert parsed.version == 4
        assert str(parsed) == child["agent_id"]
        assert child["parents"] == ["mother-14", "father-14"]
        assert child["duration_rng"] is not None
        assert child["sleep_rng"] is not None
        assert child["motor_rng"] != child["duration_rng"]


def _hash_payload(hash_seed: str) -> dict:
    script = (
        "import json, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import test_issue_14_colony_determinism as harness\n"
        "print(json.dumps(harness.colony_snapshot(), sort_keys=True))\n"
    )
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = str(hash_seed)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.setdefault("NOWA_STRICT_LEARNING", "1")
    completed = subprocess.run(
        [sys.executable, "-c", script, str(Path(__file__).resolve().parent)],
        cwd=str(_REPO),
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    assert completed.returncode == 0, (
        f"PYTHONHASHSEED={hash_seed} failed\n"
        + (completed.stdout or "")[-1500:]
        + "\n"
        + (completed.stderr or "")[-2000:]
    )
    return json.loads(completed.stdout.strip().splitlines()[-1])


def test_seeded_colony_independent_of_pythonhashseed() -> None:
    first = _hash_payload("0")
    second = _hash_payload("1")
    _assert_lived(first)
    assert first == second


def test_two_seeded_runners_match_without_touching_global_random() -> None:
    before = random.getstate()
    first = colony_snapshot()
    assert random.getstate() == before
    second = colony_snapshot()
    assert random.getstate() == before
    _assert_lived(first)
    assert first == second
    assert first["offspring"][0]["duration_rng"] == second["offspring"][0]["duration_rng"]
    assert first["offspring"][0]["agent_id"] == second["offspring"][0]["agent_id"]


def test_injected_rng_without_rng_seed_gives_offspring_their_own_streams() -> None:
    before = random.getstate()
    left = ChinchillaAgent(sex="F", name="left", agent_id="left", rng=random.Random(5))
    right = ChinchillaAgent(sex="F", name="right", agent_id="right", rng=random.Random(5))
    left_child = left._create_offspring(None, father_id_hint="sire")
    right_child = right._create_offspring(None, father_id_hint="sire")
    assert random.getstate() == before
    assert left_child.agent_id == right_child.agent_id
    parsed = uuid.UUID(left_child.agent_id)
    assert parsed.version == 4
    assert left_child._rng is not left._rng
    assert left_child._duration_rng.getstate() == right_child._duration_rng.getstate()
    assert left_child.sleep_manager._rng.random() == right_child.sleep_manager._rng.random()
    assert left_child.affective_space.rng.random() == right_child.affective_space.rng.random()
    assert left._duration_rng.getstate() != right._duration_rng.getstate()


def test_unseeded_agent_keeps_a_valid_id() -> None:
    before = random.getstate()
    agent = ChinchillaAgent(sex="F")
    parsed = uuid.UUID(agent.agent_id)
    assert parsed.version == 4
    assert str(parsed) == agent.agent_id
    child = agent._create_offspring(None)
    child_id = uuid.UUID(child.agent_id)
    assert child_id.version == 4
    assert str(child_id) == child.agent_id
    assert child.agent_id != agent.agent_id
    assert child._rng is agent._rng
    assert random.getstate() == before
