"""Issue #14 PR-1: core determinism without breaking unseeded callers.

Wall-clock ``time.time()`` stays in the core. These tests freeze it so the
comparison is the seeded RNG and the ordered hippocampal window, not the clock.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from action_intent import ActionIntent, IntentType, RealizationExperience, RealizationMemory
from action_realizer import ActionRealizer
from affective_background import AffectiveBackgroundField
from agent import Agent
from agent_factory import AgentConfig, AgentFactory
from cortex import CortexMemory
from genome import GenomeVector
from hippocampus import NOWAHippocampus
from hippocampus_seeder import HippocampusSeeder, SeedEpisode
from intent_memory import IntentMemory
from selector import ActionSelector
from sleep import SleepManager

_CLOCK = 1_700_000_000.0
_ACTIONS = ["rest", "explore", "feed"]


@contextmanager
def _frozen_clock(stamp: float = _CLOCK):
    original = time.time
    time.time = lambda: stamp
    try:
        yield
    finally:
        time.time = original


def _build_agent(rng_seed):
    hippocampus = NOWAHippocampus(max_experiences=48)
    cortex = CortexMemory()
    memory = IntentMemory()
    selector = ActionSelector(actions=list(_ACTIONS))
    sleep_manager = SleepManager(hippocampus, cortex, memory)
    return Agent(
        hippocampus,
        cortex,
        selector,
        sleep_manager,
        memory,
        rng_seed=rng_seed,
    )


def _cortex_rows(agent: Agent) -> list:
    rows = []
    for pattern in list(getattr(agent.cortex, "patterns", []) or []):
        signature = getattr(pattern, "signature", ())
        rows.append(
            {
                "signature": [str(part) for part in tuple(signature)],
                "strength": float(pattern.strength),
                "source_experiences": int(pattern.source_experiences),
                "positive_mass": float(pattern.positive_mass),
                "negative_mass": float(pattern.negative_mass),
                "activation_count": int(pattern.activation_count),
                "created_at": float(pattern.created_at),
                "last_activated": float(pattern.last_activated),
                "last_reactivated_night": pattern.last_reactivated_night,
            }
        )
    return rows


def wake_sleep_trace(rng_seed: int = 7) -> dict:
    """Waking decisions plus cortex after several nights, on a fixed clock."""
    with _frozen_clock():
        agent = _build_agent(rng_seed)
        contexts = ["north", "south", "east", "west"]
        decisions = []
        for trial in range(12):
            context = contexts[trial % 4]
            reward = 1.0 if trial % 3 == 0 else -0.4
            decisions.append(
                agent.step([context], reward=reward, dt=1.0, terminal=True)
            )
        agent.sleep(cycles=2)
        for trial in range(8):
            context = contexts[trial % 4]
            decisions.append(
                agent.step([context], reward=0.6, dt=1.0, terminal=True)
            )
        agent.sleep(cycles=1)
        for trial in range(6):
            decisions.append(
                agent.step([contexts[trial % 4]], reward=0.2, dt=1.0, terminal=True)
            )
        return {"decisions": [str(item) for item in decisions], "cortex": _cortex_rows(agent)}


def waking_decisions(random_seed: int) -> list:
    """No rng_seed: the global random module still owns waking choice."""
    with _frozen_clock():
        random.seed(random_seed)
        agent = _build_agent(None)
        decisions = []
        for trial in range(16):
            context = "north" if trial % 2 == 0 else "south"
            decisions.append(agent.step([context], dt=1.0, terminal=True))
        return [str(item) for item in decisions]


def hippocampus_snapshot() -> dict:
    """Seeder store+reinforce twice, so the recent window enters the next tokens."""
    with _frozen_clock():
        hippocampus = NOWAHippocampus(max_experiences=32, context_history_size=8)
        episode = SeedEpisode(
            context_tokens=["alpha", "beta"],
            action="explore",
            consequence="found",
            reward=1.0,
            intensity=0.8,
            reinforce=True,
        )
        seeder = HippocampusSeeder([episode])
        host = type("Host", (), {})()
        host.hippocampus = hippocampus
        added = int(seeder.seed_agent(host) or 0)
        added += int(seeder.seed_agent(host) or 0)
        traces = []
        for sig in list(hippocampus.signatures):
            traces.append(
                {
                    "context_tokens": [str(token) for token in tuple(sig.context_tokens)],
                    "context_vector": [float(part) for part in tuple(sig.context_vector)],
                }
            )
        return {
            "added": added,
            "traces": traces,
            "recent": [str(token) for token in list(hippocampus._recent_event_window)],
        }


def affective_snapshot() -> dict:
    field = AffectiveBackgroundField(rng=random.Random(1))
    traces = {
        "anxiety": 0.4,
        "tension": 0.55,
        "satisfaction": 0.2,
        "interest": 0.8,
        "zeta": 0.35,
        "alpha": 0.15,
        "mu": 0.6,
    }
    updated = field.update(traces, wakefulness=0.25, lifetime_progress=0.4, time_elapsed=2.0)
    updated = field.update(traces, wakefulness=0.25, lifetime_progress=0.5, time_elapsed=1.5)
    return {str(key): float(value) for key, value in sorted(updated.items())}


def _hash_payload(hash_seed: str, call: str):
    repo = Path(__file__).resolve().parents[1]
    script = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path('tests').resolve()))\n"
        "import test_issue_14_core_determinism as harness\n"
        f"print(json.dumps({call}, sort_keys=True))\n"
    )
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = str(hash_seed)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.setdefault("NOWA_STRICT_LEARNING", "1")
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, (
        f"PYTHONHASHSEED={hash_seed} {call} failed\n"
        + (completed.stdout or "")[-1500:]
        + "\n"
        + (completed.stderr or "")[-2000:]
    )
    return json.loads(completed.stdout.strip().splitlines()[-1])


def test_hippocampus_reinforce_independent_of_pythonhashseed():
    first = _hash_payload("0", "harness.hippocampus_snapshot()")
    second = _hash_payload("1", "harness.hippocampus_snapshot()")
    assert first["added"] >= 2
    assert first["traces"], first
    assert first == second


def test_affective_background_update_independent_of_pythonhashseed():
    first = _hash_payload("0", "harness.affective_snapshot()")
    second = _hash_payload("1", "harness.affective_snapshot()")
    assert first
    assert any(value != 0.0 for value in first.values())
    assert first == second


def test_same_rng_seed_matches_decisions_and_cortex_in_one_process():
    first = wake_sleep_trace(11)
    second = wake_sleep_trace(11)
    assert first["decisions"]
    assert first["cortex"], first
    assert first == second
    assert set(first["decisions"]).issubset(set(_ACTIONS))


def test_seeded_agent_wake_sleep_independent_of_pythonhashseed():
    first = _hash_payload("0", "harness.wake_sleep_trace(7)")
    second = _hash_payload("1", "harness.wake_sleep_trace(7)")
    assert first["decisions"]
    assert first["cortex"], first
    assert first == second


def test_unseeded_agent_waking_decisions_follow_random_seed():
    first = waking_decisions(5)
    second = waking_decisions(5)
    assert first
    assert first == second
    assert set(first).issubset(set(_ACTIONS))


def test_seeded_selector_and_realizer_do_not_consume_global_random():
    with _frozen_clock():
        random.seed(1234)
        before = random.getstate()
        left = _build_agent(9)
        right = _build_agent(9)
        assert random.getstate() == before
        left_choices = [left.selector.choose([], []) for _ in range(6)]
        right_choices = [right.selector.choose([], []) for _ in range(6)]
        assert left_choices == right_choices
        assert random.getstate() == before

        memory = RealizationMemory()
        for output, stability in (("one", 0.4), ("two", 0.5), ("three", 0.55)):
            experience = RealizationExperience(
                IntentType.ACKNOWLEDGE,
                output,
                intensity=1.0,
            )
            experience.stability = stability
            memory.store(experience)
        intent = ActionIntent(IntentType.ACKNOWLEDGE)
        left_realizer = ActionRealizer(memory, confidence_threshold=0.7, rng=left._action_rng)
        right_memory = RealizationMemory()
        for output, stability in (("one", 0.4), ("two", 0.5), ("three", 0.55)):
            experience = RealizationExperience(
                IntentType.ACKNOWLEDGE,
                output,
                intensity=1.0,
            )
            experience.stability = stability
            right_memory.store(experience)
        right_realizer = ActionRealizer(
            right_memory,
            confidence_threshold=0.7,
            rng=right._action_rng,
        )
        left_text = [left_realizer.realize(intent) for _ in range(6)]
        right_text = [right_realizer.realize(intent) for _ in range(6)]
        assert left_text == right_text
        assert random.getstate() == before


def test_explicit_sleep_manager_rng_is_kept_and_fork_does_not_advance_agent_rng():
    with _frozen_clock():
        hippocampus = NOWAHippocampus(max_experiences=16)
        cortex = CortexMemory()
        memory = IntentMemory()
        custom = random.Random(5)
        sleep_manager = SleepManager(hippocampus, cortex, memory, rng=custom)
        agent = Agent(
            hippocampus,
            cortex,
            ActionSelector(actions=list(_ACTIONS)),
            sleep_manager,
            memory,
            rng_seed=3,
        )
        assert agent.sleep_manager is sleep_manager
        assert sleep_manager._rng is custom
        assert sleep_manager._rng_supplied is True
        assert agent._rng.getstate() == random.Random(3).getstate()

        seeded = _build_agent(3)
        assert seeded.sleep_manager._rng_supplied is False
        assert seeded.sleep_manager._rng is not custom
        assert seeded._rng.getstate() == random.Random(3).getstate()
        draw_a = seeded.sleep_manager._rng.random()
        twin = _build_agent(3)
        draw_b = twin.sleep_manager._rng.random()
        assert draw_a == draw_b


def test_factory_rng_seed_reaches_agent_streams():
    factory = AgentFactory(
        AgentConfig(actions=list(_ACTIONS), hippocampus_capacity=64, cortex_capacity=32)
    )
    left = factory.spawn(GenomeVector.default(), agent_id="left", rng_seed=4)
    right = factory.spawn(GenomeVector.default(), agent_id="right", rng_seed=4)
    assert left.sleep_manager._rng.random() == right.sleep_manager._rng.random()
    assert left.affective_background.rng.random() == right.affective_background.rng.random()
    assert left.selector.rng.random() == right.selector.rng.random()
    assert left._action_rng.random() == right._action_rng.random()
    plain = factory.spawn(GenomeVector.default(), agent_id="plain")
    assert plain.selector.rng is None
    assert plain._action_rng is None
