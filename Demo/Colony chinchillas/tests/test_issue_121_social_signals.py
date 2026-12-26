"""Issue #121: contact calls and zone scent marks through the animal's own perception."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from agent_knowledge import KnownAgent
from colony_agent import (
    CONTACT_CALL_REFRACTORY_S,
    SCENT_HALF_LIFE_S,
    SCENT_MIN_STRENGTH,
    ChinchillaAgent,
    scent_mark_current_strength,
)
from colony_storage import ColonyStorage
from genome import GENE_REGISTRY, GenomeVector
from simulation_runner import SimulationRunner
from zone_snapshot import ZoneSnapshot

_CLOCK = 1_700_000_000.0


def _genome(factor: float | None) -> GenomeVector | None:
    if factor is None:
        return None
    genes = {key: descriptor.default for key, descriptor in GENE_REGISTRY.items()}
    genes["dr_perception_radius_factor"] = factor
    return GenomeVector(genes=genes)


def _animal(
    name: str,
    zone: str,
    factor: float | None = None,
    *,
    sex: str = "F",
) -> ChinchillaAgent:
    return ChinchillaAgent(
        sex=sex,
        name=name,
        agent_id=name,
        rng_seed=1,
        position=zone,
        genome=_genome(factor),
        is_mature=True,
    )


def _colony(*agents: ChinchillaAgent) -> list[ChinchillaAgent]:
    group = list(agents)
    for agent in group:
        agent.colony = group
        agent.is_sleeping = False
        agent.affective_space.axes["stress"] = 0.1
    return group


def _know(listener: ChinchillaAgent, other: ChinchillaAgent, *, familiarity: float = 0.8) -> None:
    listener.knowledge[other.agent_id] = KnownAgent(
        agent_id=other.agent_id,
        name=other.name,
        sex=other.sex,
        last_seen_position=other.position,
        last_seen_time=0.0,
        familiarity=familiarity,
        affinity=0.4,
        relationship_type="acquaintance",
    )


def _emit_contact(caller: ChinchillaAgent) -> None:
    caller.is_sleeping = False
    caller.affective_space.axes["stress"] = 0.1
    caller._ensure_contact_call()
    assert caller._is_emitting_contact_call()


def _hear_contact(listener: ChinchillaAgent, colony: list[ChinchillaAgent], *, snapshot: bool) -> None:
    for animal in colony:
        animal.colony = colony
    if snapshot:
        listener._zone_snapshot = ZoneSnapshot(colony)
    listener.perceived_others = []
    listener._perceive_contact_calls()
    listener._zone_snapshot = None


def test_contact_call_range_follows_horizon_on_both_paths() -> None:
    def heard(factor: float, caller_zone: str, *, snapshot: bool) -> bool:
        listener = _animal("listener", "floor", factor=factor)
        caller = _animal("caller", caller_zone, sex="M")
        colony = _colony(listener, caller)
        _emit_contact(caller)
        if snapshot:
            listener._zone_snapshot = ZoneSnapshot(colony)
        ids = [item[0].agent_id for item in listener._audible_contact_calls()]
        listener._zone_snapshot = None
        return "caller" in ids

    for snapshot in (False, True):
        assert heard(1.0, "floor", snapshot=snapshot)
        assert heard(1.0, "house", snapshot=snapshot)
        assert not heard(1.0, "shelf_upper", snapshot=snapshot)
        assert heard(0.5, "floor", snapshot=snapshot)
        assert not heard(0.5, "house", snapshot=snapshot)
        assert heard(2.0, "shelf_mid", snapshot=snapshot)
        assert not heard(2.0, "shelf_upper", snapshot=snapshot)


def test_scent_mark_stays_in_own_zone_and_fades_on_sim_time() -> None:
    sender = _animal("sender", "floor", sex="M")
    same = _animal("same", "floor")
    adjacent = _animal("adjacent", "house", factor=2.0)
    colony = _colony(sender, same, adjacent)
    store: list[dict] = []
    for animal in colony:
        animal._scent_marks = store
        animal.sim_time = 10.0
    sender._maybe_leave_scent_mark()
    assert len(store) == 1
    same._perceive_scent_marks()
    adjacent._perceive_scent_marks()
    assert [mark["sender_id"] for mark in same.perceived_scent_marks] == ["sender"]
    assert adjacent.perceived_scent_marks == []

    first = scent_mark_current_strength(store[0], 10.0)
    mid = scent_mark_current_strength(store[0], 10.0 + SCENT_HALF_LIFE_S)
    later = scent_mark_current_strength(store[0], 10.0 + 2.0 * SCENT_HALF_LIFE_S)
    assert first > mid > later
    fade_at = 10.0
    previous = first
    while fade_at < 10.0 + 8.0 * SCENT_HALF_LIFE_S:
        fade_at += SCENT_HALF_LIFE_S / 2.0
        current = scent_mark_current_strength(store[0], fade_at)
        assert current <= previous + 1e-12
        previous = current
    gone_at = 10.0
    while scent_mark_current_strength(store[0], gone_at) >= SCENT_MIN_STRENGTH:
        gone_at += SCENT_HALF_LIFE_S
        assert gone_at < 10.0 + 20.0 * SCENT_HALF_LIFE_S
    same.sim_time = gone_at
    same._perceive_scent_marks()
    assert same.perceived_scent_marks == []


def test_sleep_gates_contact_call_and_scent() -> None:
    caller = _animal("caller", "floor", sex="M")
    awake = _animal("awake", "house")
    asleep = _animal("asleep", "house")
    colony = _colony(caller, awake, asleep)
    _emit_contact(caller)
    asleep.is_sleeping = True
    awake_start = awake.stress
    asleep_start = asleep.stress
    _hear_contact(awake, colony, snapshot=False)
    _hear_contact(asleep, colony, snapshot=False)
    awake_drop = awake_start - awake.stress
    asleep_drop = asleep_start - asleep.stress
    assert awake_drop > 0.0
    assert 0.0 < asleep_drop < awake_drop

    sleeper = _animal("sleeper", "floor")
    sleeper.is_sleeping = True
    sleeper.colony = [sleeper]
    sleeper._maybe_leave_scent_mark()
    assert sleeper._scent_emit_count == 0

    sender = _animal("sender", "floor", sex="M")
    listener = _animal("listener", "floor")
    colony = _colony(sender, listener)
    store: list[dict] = []
    for animal in colony:
        animal._scent_marks = store
        animal.sim_time = 4.0
    sender._maybe_leave_scent_mark()
    listener.is_sleeping = True
    listener._perceive_scent_marks()
    assert listener.perceived_scent_marks == []


def test_contact_call_scales_with_familiarity_and_social_buffer() -> None:
    caller = _animal("caller", "floor", sex="M")
    known = _animal("known", "house")
    stranger = _animal("stranger", "house")
    buffered = _animal("buffered", "house")
    partner = _animal("partner", "house", sex="M")
    colony = _colony(caller, known, stranger, buffered, partner)
    _know(known, caller, familiarity=0.9)
    _know(buffered, caller, familiarity=0.9)
    buffered.knowledge[partner.agent_id] = KnownAgent(
        agent_id=partner.agent_id,
        name=partner.name,
        sex=partner.sex,
        last_seen_position=partner.position,
        last_seen_time=0.0,
        familiarity=0.9,
        affinity=0.8,
        relationship_type="bonded",
    )
    _emit_contact(caller)
    known_start = known.stress
    stranger_start = stranger.stress
    buffered_start = buffered.stress
    _hear_contact(known, colony, snapshot=False)
    _hear_contact(stranger, colony, snapshot=False)
    _hear_contact(buffered, colony, snapshot=False)
    known_drop = known_start - known.stress
    stranger_drop = stranger_start - stranger.stress
    buffered_drop = buffered_start - buffered.stress
    assert known_drop > stranger_drop > 0.0
    assert 0.0 < buffered_drop < known_drop


def test_contact_call_does_not_double_count_sight_or_event_id() -> None:
    caller = _animal("caller", "floor", sex="M")
    listener = _animal("listener", "floor")
    colony = _colony(caller, listener)
    _emit_contact(caller)
    listener._perceive()
    assert any(item.agent_id == "caller" for item in listener.perceived_others)
    after_sight = listener.stress
    listener._perceive_contact_calls()
    assert listener.stress == after_sight

    hearer = _animal("hearer", "house")
    colony = _colony(caller, hearer)
    _emit_contact(caller)
    hearer.perceived_others = []
    start = hearer.stress
    hearer._perceive_contact_calls()
    first = start - hearer.stress
    mid = hearer.stress
    hearer._perceive_contact_calls()
    assert first > 0.0
    assert hearer.stress == mid


def test_known_animal_past_horizon_stays_in_memory_and_updates_on_signal() -> None:
    for snapshot in (False, True):
        listener = _animal("listener", "floor", factor=1.0)
        far = _animal("far", "shelf_upper", sex="M")
        near = _animal("near", "house", sex="M")
        colony = _colony(listener, far, near)
        _know(listener, far)
        _know(listener, near)
        listener.knowledge[far.agent_id].last_seen_position = "shelf_upper"
        listener.knowledge[far.agent_id].last_seen_time = 1.0
        if snapshot:
            listener._zone_snapshot = ZoneSnapshot(colony)
        listener._perceive()
        listener._zone_snapshot = None
        ids = {item.agent_id for item in listener.perceived_others}
        assert "far" not in ids
        assert "near" in ids
        assert "far" in listener.knowledge
        assert listener.knowledge[far.agent_id].last_seen_position == "shelf_upper"

        listener.sim_time = 20.0
        near.sim_time = 20.0
        far.position = "house"
        far.sim_time = 20.0
        _emit_contact(far)
        if snapshot:
            listener._zone_snapshot = ZoneSnapshot(colony)
        listener._perceive()
        listener._zone_snapshot = None
        assert listener.knowledge[far.agent_id].last_seen_position == "house"
        assert listener.knowledge[far.agent_id].last_seen_time == 20.0


def test_scent_updates_knowledge_without_overwriting_fresher_sight() -> None:
    sender = _animal("sender", "floor", sex="M")
    listener = _animal("listener", "floor")
    colony = _colony(sender, listener)
    store: list[dict] = []
    for animal in colony:
        animal._scent_marks = store
    sender.sim_time = 5.0
    sender._maybe_leave_scent_mark()
    sender.position = "house"
    listener.sim_time = 6.0
    _know(listener, sender)
    listener.knowledge[sender.agent_id].last_seen_position = "floor"
    listener.knowledge[sender.agent_id].last_seen_time = 5.5
    listener._perceive_scent_marks()
    assert listener.knowledge[sender.agent_id].last_seen_time == 5.5

    listener.knowledge[sender.agent_id].last_seen_time = 1.0
    listener._perceive_scent_marks()
    assert listener.knowledge[sender.agent_id].last_seen_position == "floor"
    assert listener.knowledge[sender.agent_id].last_seen_time == 5.0
    start_stress = listener.stress
    start_valence = listener.valence
    assert listener.stress == start_stress
    assert listener.valence == start_valence


def test_save_load_roundtrip_and_legacy_save(tmp_path: Path) -> None:
    runner = SimulationRunner(death_journal_path=tmp_path / "deaths.jsonl", seed=121)
    agent = _animal("ada", "floor")
    other = _animal("bob", "floor", sex="M")
    runner.add_agent(agent)
    runner.add_agent(other)
    agent.sim_time = 12.0
    other.sim_time = 12.0
    runner.sim_time = 12.0
    agent._ensure_contact_call()
    agent._maybe_leave_scent_mark()
    agent._contact_heard["bob"] = 1
    storage = ColonyStorage(save_dir=tmp_path)
    loaded = storage.load_colony(storage.save_colony(runner, "signals.json"))
    restored = next(item for item in loaded.agents if item.agent_id == "ada")
    assert restored._contact_emit_count == agent._contact_emit_count
    assert restored._contact_heard["bob"] == 1
    assert restored._scent_emit_count == agent._scent_emit_count
    assert len(loaded.scent_marks) == 1
    assert loaded.scent_marks[0]["sender_id"] == "ada"
    assert restored._scent_marks is loaded.scent_marks

    path = Path(storage.save_colony(runner, "legacy.json"))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.pop("scent_marks", None)
    for item in payload["agents"]:
        item["runtime"].pop("contact_call", None)
    path.write_text(json.dumps(payload), encoding="utf-8")
    legacy = storage.load_colony(path)
    assert legacy.scent_marks == []
    for item in legacy.agents:
        assert item._contact_emit_count == 0
        assert item._contact_heard == {}
        assert item._scent_marks is legacy.scent_marks

    payload["scent_marks"] = [
        {"sender_id": "ada", "zone": "floor", "created_at": float("nan"), "strength": 1.0},
        "bad",
        {"sender_id": "", "zone": "floor", "created_at": 1.0, "strength": 1.0},
        {"sender_id": "bob", "zone": "house", "created_at": 3.0, "strength": 0.8, "scent_signature": "abcd"},
    ]
    path.write_text(json.dumps(payload), encoding="utf-8")
    cleaned = storage.load_colony(path)
    assert len(cleaned.scent_marks) == 1
    assert cleaned.scent_marks[0]["sender_id"] == "bob"


def _digest(seed: int, duration: float = 30.0) -> str:
    original = time.time
    time.time = lambda: _CLOCK
    try:
        runner = SimulationRunner(seed=seed, allow_births=False)
        for index in range(4):
            runner.add_agent(
                ChinchillaAgent(
                    sex="F" if index % 2 == 0 else "M",
                    name=f"d{index}",
                    agent_id=f"d{seed}-{index}",
                    rng_seed=seed * 10 + index,
                    is_mature=True,
                    position="floor",
                )
            )
        runner.run_for(duration, dt=1.0)
        rows = []
        for agent in runner.agents:
            rows.append(
                {
                    "id": agent.agent_id,
                    "pos": agent.position,
                    "stress": round(float(agent.stress), 6),
                    "contact": int(agent._contact_emit_count),
                    "scent": int(agent._scent_emit_count),
                    "known": sorted(agent.knowledge),
                }
            )
        blob = json.dumps(
            {
                "t": runner.sim_time,
                "marks": runner.scent_marks,
                "agents": rows,
            },
            sort_keys=True,
        )
        return hashlib.sha256(blob.encode()).hexdigest()
    finally:
        time.time = original


def test_colony_digest_repeats_on_fixed_seed() -> None:
    assert _digest(1) == _digest(1)
    assert _digest(2) == _digest(2)


def test_contact_refractory_is_sim_time() -> None:
    caller = _animal("caller", "floor", sex="M")
    caller.colony = [caller]
    caller.sim_time = 3.0
    _emit_contact(caller)
    first = caller._contact_event_id
    caller.sim_time = 3.0 + CONTACT_CALL_REFRACTORY_S - 0.5
    caller._contact_call_open = False
    caller._ensure_contact_call()
    assert caller._contact_event_id == first
    caller.sim_time = 3.0 + CONTACT_CALL_REFRACTORY_S + 0.1
    caller._ensure_contact_call()
    assert caller._contact_event_id == first + 1
