"""Issue #116: forming temporal chains from recent episodes is faster and gives the same chains bit for bit.

``_form_chains_reference`` is ``SleepManager._form_chains_from_recent`` as it was on ``main`` at c23bb87. The
reference and the current method get the same generated episodes and the same scripted clock; after every call the
chain memories must agree in the chains, their order, every float bit, usage counts, stability, night stamps and
time stamps.
"""

from __future__ import annotations

import itertools
import math
import random
from types import SimpleNamespace

import pytest

import temporal_chains
from cortex import CortexMemory
from experience import Event, EventType, Experience, Path
from hippocampus import NOWAHippocampus
from sleep import SleepManager


def _form_chains_reference(self, max_recent: int = 50, min_len: int = 2, max_len: int = 7) -> int:
    if not hasattr(self, 'chain_memory') or self.chain_memory is None:
        return 0

    recent = self.hippocampus.experiences[-max_recent:]
    updated = 0

    flat_events = []
    for exp in recent:
        flat_events.extend(list(exp.path.signature()))

    if not flat_events:
        for exp in recent:
            if hasattr(exp.path, 'events'):
                for event in exp.path.events:
                    flat_events.append(event.name)

    if not flat_events:
        return 0

    for L in range(min_len, max_len + 1):
        for i in range(0, max(0, len(flat_events) - L + 1)):
            subseq = tuple(flat_events[i:i+L])
            net = 0.0
            for exp in recent:
                if any(e in subseq for e in exp.path.signature()):
                    if getattr(exp, 'consequence', None) and exp.consequence is not None:
                        name = getattr(exp.consequence, 'name', '')
                        if name.startswith('feedback:'):
                            try:
                                val = float(name.split(':', 1)[1])
                                net += val
                            except Exception:
                                pass
                    elif self._episode_reward_known(exp):
                        net += float(self._offline_reward(exp))
                    else:
                        raw_rew = getattr(exp, "reward", None)
                        has_signed_rew = False
                        if raw_rew is not None:
                            try:
                                rew_v = float(raw_rew)
                                if math.isfinite(rew_v) and abs(rew_v) > 1e-12:
                                    net += max(-1.0, min(1.0, rew_v))
                                    has_signed_rew = True
                            except (TypeError, ValueError):
                                pass
                        if not has_signed_rew:
                            net += exp.intensity * 0.1

            net = net / max(1.0, len(recent))

            self.chain_memory.add_or_update(subseq, net)
            updated += 1

    return updated


# How an episode gets its share of net_affect: (consequence name, raw reward, committed reward).
SOURCES = {
    "feedback": lambda rng: (f"feedback:{rng.uniform(-3, 3)!r}", 0.0, None),
    "feedback_not_a_number": lambda rng: ("feedback:good", rng.uniform(-1, 1), None),
    "feedback_nan": lambda rng: ("feedback:nan", 0.0, None),
    "other_consequence": lambda rng: (rng.choice(("ate_hay", "feedback_2:0.5")), rng.uniform(-1, 1), rng.uniform(-1, 1)),
    "committed": lambda rng: (None, rng.uniform(-1, 1), rng.uniform(-2, 2)),
    "committed_not_finite": lambda rng: (None, rng.uniform(-1, 1), math.inf),
    "raw": lambda rng: (None, rng.uniform(-2, 2), None),
    "raw_not_a_number": lambda rng: (None, "bad", None),
    "raw_not_finite": lambda rng: (None, rng.choice((math.nan, math.inf)), None),
    "raw_missing": lambda rng: (None, None, None),
    "intensity": lambda rng: (None, rng.choice((0.0, 1e-13, 1e-12)), None),
}


def _episode(rng, source, names):
    consequence, reward, committed = SOURCES[source](rng)
    exp = Experience(
        Path([Event(name) for name in names]),
        consequence=Event(consequence, EventType.CONSEQUENCE) if consequence else None,
        intensity=rng.uniform(0.0, 2.0),
        reward=reward,
    )
    if committed is not None:
        exp.td_outcome_committed = True
        exp.td_committed_reward = committed
    return exp


def _episodes(rng, count, sources):
    vocabulary = [f"e{k}" for k in range(rng.choice((3, 12, 60)))] + ["action:eat", "action:hide"]
    episodes = []
    for _ in range(count):
        length = rng.choice((0, 1, 2, 5, 9))  # 0: an empty signature
        episodes.append(_episode(rng, rng.choice(sources), rng.choices(vocabulary, k=length)))
    return episodes


def _manager(episodes):
    hippocampus = NOWAHippocampus()
    hippocampus.experiences = list(episodes)
    manager = SleepManager(hippocampus, CortexMemory())
    manager.chain_memory = temporal_chains.ChainMemory()
    return manager


def _state(memory):
    return [
        (key, chain.signature, type(chain.net_affect), float(chain.net_affect).hex(),
         float(chain.stability).hex(), chain.usage_count, chain.last_seen_sleep, chain.created_at, chain.last_updated)
        for key, chain in memory.chains.items()
    ]


def _run(monkeypatch, form, episodes, calls):
    """Form the chains over several nights; return what every call did and the memory after it."""
    clock = itertools.count(1)
    monkeypatch.setattr(temporal_chains, "time", SimpleNamespace(time=lambda: float(next(clock))))
    manager = _manager(episodes)
    log = []
    for kwargs in calls:
        try:
            result = form(manager, **kwargs)
        except Exception as exc:
            result = type(exc).__name__
        log.append((result, _state(manager.chain_memory)))
        manager.chain_memory.close_night()
    return log


def _assert_same(monkeypatch, episodes, calls=({}, {"max_len": 9}, {"max_recent": 7})):
    reference = _run(monkeypatch, _form_chains_reference, episodes, calls)
    current = _run(monkeypatch, SleepManager._form_chains_from_recent, episodes, calls)
    assert current == reference
    return reference


@pytest.mark.parametrize("seed", range(12))
def test_same_chains_on_mixed_episodes(monkeypatch, seed):
    rng = random.Random(seed)
    sources = [name for name in SOURCES if name != "feedback_nan"]  # one nan would hide the other shares
    log = _assert_same(monkeypatch, _episodes(rng, rng.choice((10, 30, 60)), sources))
    assert log[0][0] > 0


@pytest.mark.parametrize("source", SOURCES)
def test_same_chains_for_each_source_of_net_affect(monkeypatch, source):
    log = _assert_same(monkeypatch, _episodes(random.Random(source), 15, [source]))
    assert log[0][0] > 0


def test_same_chains_for_other_windows_and_repeated_episodes(monkeypatch):
    rng = random.Random(3)
    episodes = _episodes(rng, 12, ["raw", "committed", "intensity"])
    episodes += episodes[:4]  # the same objects again: each place counts
    calls = [{"min_len": 1, "max_len": 2}, {"min_len": 4}, {"max_recent": 0}, {"max_recent": -5}, {"max_recent": 6}]
    log = _assert_same(monkeypatch, episodes, calls)
    assert all(result > 0 for result, _ in log)


def test_same_result_without_chains(monkeypatch):
    rng = random.Random(0)
    assert _assert_same(monkeypatch, [])[0] == (0, [])
    assert _assert_same(monkeypatch, [_episode(rng, "raw", [])] * 3)[0] == (0, [])
    assert _assert_same(monkeypatch, [_episode(rng, "raw", ["e0"])])[0] == (0, [])  # shorter than any window


def test_same_chains_when_only_the_events_name_the_path(monkeypatch):
    path = SimpleNamespace(signature=lambda: (), events=[Event(f"e{k % 3}") for k in range(8)])
    episodes = [SimpleNamespace(path=path, consequence=None, reward=0.5, intensity=1.0)] * 2
    assert _assert_same(monkeypatch, episodes)[0][0] > 0


def test_a_broken_episode_stops_at_the_same_window(monkeypatch):
    rng = random.Random(1)
    episodes = [_episode(rng, "raw", [f"a{k}", f"b{k}", f"c{k}"]) for k in range(6)]
    episodes[4] = SimpleNamespace(path=episodes[4].path, consequence=None, reward=None)  # no intensity
    result, chains = _assert_same(monkeypatch, episodes)[0]
    assert result == "AttributeError"
    assert len(chains) == 11  # the windows of two events before the first one that holds a4


def test_the_signature_of_an_episode_is_built_once(monkeypatch):
    built = []
    signature = Path.signature
    monkeypatch.setattr(Path, "signature", lambda path: built.append(path) or signature(path))
    manager = _manager(_episodes(random.Random(2), 60, ["raw"]))
    assert manager._form_chains_from_recent() > 0
    assert len(built) == 50
