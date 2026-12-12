"""Issue #23 point 8: a finished Tamagotchi chain is counted once."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DEMO_SRC = Path(__file__).resolve().parent.parent / "src"
REPO_SRC = Path(__file__).resolve().parents[3] / "src"
for _path in (REPO_SRC, DEMO_SRC):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))


@pytest.fixture(autouse=True)
def fail_if_waking_learning_error_was_caught(monkeypatch):
    monkeypatch.setenv("NOWA_STRICT_LEARNING", "1")
    import learning_guard

    raised: list[str] = []
    original = learning_guard.WakingLearningError

    class _CountingWakingLearningError(original):
        def __init__(self, *args):
            raised.append(" ".join(str(item) for item in args))
            super().__init__(*args)

    monkeypatch.setattr(learning_guard, "WakingLearningError", _CountingWakingLearningError)
    yield
    if raised:
        pytest.fail("WakingLearningError was raised and caught: " + " | ".join(raised))


def _cage():
    from main import ChinchillaAgent

    demo_dir = Path(__file__).resolve().parent.parent
    agent = ChinchillaAgent(
        demo_dir=str(demo_dir),
        use_pygame=False,
        use_gui=False,
    )
    agent._last_nowa_save = float(agent.total_sim_time)
    agent._memory_save_timer = 0.0
    agent.running = True
    agent.paused = False
    return agent


def _finish_chain(agent, chain: str) -> None:
    agent.last_chain_name = chain
    agent.chain_executor.current_chain = None
    agent.sim_step(0.1)


def test_finished_chain_counts_once_when_the_core_records_it():
    agent = _cage()
    chain = "eating_and_grooming"
    assert chain in agent.bg_channels
    host = agent.nowa
    assert host is not None
    assert host.bg_action_channels is agent.bg_channels
    before = int(agent.bg_channels[chain].selection_count)
    _finish_chain(agent, chain)
    assert agent._last_value_update
    assert int(agent.bg_channels[chain].selection_count) == before + 1
    assert host.bg_sleep_memories == {}
    assert agent.bg_gate.last_outcome[0] == chain


def test_owner_rating_still_counts_once():
    from learning_guard import learning_allowed

    agent = _cage()
    chain = "eating_and_grooming"
    agent.last_chain_name = chain
    before = int(agent.bg_channels[chain].selection_count)
    agent._apply_training_feedback(4)
    with learning_allowed():
        agent._flush_owner_feedback()
    assert int(agent.bg_channels[chain].selection_count) == before + 1


def test_finished_chain_still_counts_when_the_host_is_missing():
    agent = _cage()
    chain = "eating_and_grooming"
    agent.nowa = None
    before = int(agent.bg_channels[chain].selection_count)
    _finish_chain(agent, chain)
    assert not agent._last_value_update
    assert int(agent.bg_channels[chain].selection_count) == before + 1
    assert agent.bg_gate.last_outcome[0] == chain
