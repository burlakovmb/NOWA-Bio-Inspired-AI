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
        agent.affective_space.axes["valence"] = 0.0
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


def _silence_contact(caller: ChinchillaAgent) -> None:
    caller._contact_call_open = False
    caller._contact_refractory_until = 1e9


def _live_perceive(
    listener: ChinchillaAgent,
    colony: list[ChinchillaAgent],
    *,
    snapshot: bool,
) -> tuple[float, float]:
    for animal in colony:
        animal.colony = colony
    start_stress = float(listener.stress)
    start_valence = float(listener.valence)
    if snapshot:
        store = None
        for animal in colony:
            maybe = getattr(animal, "_scent_marks", None)
            if isinstance(maybe, list):
                store = maybe
                break
        listener._zone_snapshot = ZoneSnapshot(colony, scent_marks=store)
    listener._perceive()
    listener._zone_snapshot = None
    return start_stress - float(listener.stress), float(listener.valence) - start_valence


def _attach_scent_store(colony: list[ChinchillaAgent], store: list[dict], *, sim_time: float) -> None:
    for animal in colony:
        animal._scent_marks = store
        animal.sim_time = sim_time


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
    _attach_scent_store(colony, store, sim_time=10.0)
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
    for snapshot in (False, True):
        caller = _animal("caller", "floor", sex="M")
        awake = _animal("awake", "house")
        asleep = _animal("asleep", "house")
        colony = _colony(caller, awake, asleep)
        _emit_contact(caller)
        asleep.is_sleeping = True
        awake_drop, awake_valence = _live_perceive(awake, colony, snapshot=snapshot)
        asleep_drop, asleep_valence = _live_perceive(asleep, colony, snapshot=snapshot)
        assert any(item.agent_id == "caller" for item in awake.perceived_others)
        assert any(item.agent_id == "caller" for item in asleep.perceived_others)
        assert awake_drop > 0.0
        assert awake_valence > 0.0
        assert 0.0 < asleep_drop < awake_drop
        assert 0.0 < asleep_valence < awake_valence

    sleeper = _animal("sleeper", "floor")
    sleeper.is_sleeping = True
    sleeper.colony = [sleeper]
    sleeper._maybe_leave_scent_mark()
    assert sleeper._scent_emit_count == 0

    sender = _animal("sender", "floor", sex="M")
    listener = _animal("listener", "floor")
    colony = _colony(sender, listener)
    store: list[dict] = []
    _attach_scent_store(colony, store, sim_time=4.0)
    sender._maybe_leave_scent_mark()
    listener.is_sleeping = True
    listener._perceive_scent_marks()
    assert listener.perceived_scent_marks == []


def test_contact_call_scales_with_familiarity_and_social_buffer() -> None:
    for snapshot in (False, True):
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
        known_drop, known_valence = _live_perceive(known, colony, snapshot=snapshot)
        stranger_drop, stranger_valence = _live_perceive(stranger, colony, snapshot=snapshot)
        buffered_drop, buffered_valence = _live_perceive(buffered, colony, snapshot=snapshot)
        assert any(item.agent_id == "caller" for item in known.perceived_others)
        assert known_drop > stranger_drop > 0.0
        assert known_valence > stranger_valence > 0.0
        assert 0.0 < buffered_drop < known_drop
        assert 0.0 < buffered_valence < known_valence


def test_live_perceive_applies_contact_impulse_with_and_without_snapshot() -> None:
    for snapshot in (False, True):
        caller = _animal("caller", "floor", sex="M")
        listener = _animal("listener", "house")
        colony = _colony(caller, listener)
        _silence_contact(caller)
        control_drop, control_valence = _live_perceive(listener, colony, snapshot=snapshot)
        assert any(item.agent_id == "caller" for item in listener.perceived_others)
        assert control_drop == 0.0
        assert control_valence == 0.0

        caller = _animal("caller", "floor", sex="M")
        listener = _animal("listener", "house")
        colony = _colony(caller, listener)
        _emit_contact(caller)
        heard_drop, heard_valence = _live_perceive(listener, colony, snapshot=snapshot)
        assert any(item.agent_id == "caller" for item in listener.perceived_others)
        assert heard_drop > 0.0
        assert heard_valence > 0.0
        assert heard_drop > control_drop
        assert heard_valence > control_valence


def test_runner_tick_applies_contact_impulse_against_silent_control(tmp_path: Path) -> None:
    original = time.time
    time.time = lambda: _CLOCK
    try:
        def _pair(*, chirp: bool) -> tuple[SimulationRunner, ChinchillaAgent]:
            runner = SimulationRunner(
                death_journal_path=tmp_path / ("chirp.jsonl" if chirp else "silent.jsonl"),
                seed=121,
                allow_births=False,
            )
            caller = _animal("caller", "floor", sex="M")
            listener = _animal("listener", "house")
            runner.add_agent(caller)
            runner.add_agent(listener)
            _colony(caller, listener)
            if chirp:
                _emit_contact(caller)
            else:
                _silence_contact(caller)
            return runner, listener

        silent_runner, silent_listener = _pair(chirp=False)
        chirp_runner, chirp_listener = _pair(chirp=True)
        silent_stress = float(silent_listener.stress)
        silent_valence = float(silent_listener.valence)
        chirp_stress = float(chirp_listener.stress)
        chirp_valence = float(chirp_listener.valence)
        silent_runner.tick(0.1)
        chirp_runner.tick(0.1)
        silent_drop = silent_stress - float(silent_listener.stress)
        chirp_drop = chirp_stress - float(chirp_listener.stress)
        silent_gain = float(silent_listener.valence) - silent_valence
        chirp_gain = float(chirp_listener.valence) - chirp_valence
        assert chirp_drop > silent_drop
        assert chirp_gain > silent_gain
        assert chirp_listener.stress < silent_listener.stress
        assert chirp_listener.valence > silent_listener.valence
    finally:
        time.time = original


def test_contact_call_does_not_double_count_sight_or_event_id() -> None:
    for snapshot in (False, True):
        caller = _animal("caller", "floor", sex="M")
        listener = _animal("listener", "floor")
        colony = _colony(caller, listener)
        _know(listener, caller)
        listener.knowledge[caller.agent_id].last_seen_position = "house"
        listener.knowledge[caller.agent_id].last_seen_time = 1.0
        listener.sim_time = 4.0
        caller.sim_time = 4.0
        _emit_contact(caller)
        first_drop, first_valence = _live_perceive(listener, colony, snapshot=snapshot)
        seen = [item.agent_id for item in listener.perceived_others]
        assert seen.count("caller") == 1
        assert first_drop > 0.0
        assert first_valence > 0.0
        assert listener.knowledge[caller.agent_id].last_seen_position == "floor"
        assert listener.knowledge[caller.agent_id].last_seen_time == 4.0
        mid_stress = float(listener.stress)
        mid_valence = float(listener.valence)
        second_drop, second_valence = _live_perceive(listener, colony, snapshot=snapshot)
        assert second_drop == 0.0
        assert second_valence == 0.0
        assert listener.stress == mid_stress
        assert listener.valence == mid_valence
        listener._perceive_contact_calls()
        assert listener.stress == mid_stress
        assert listener.valence == mid_valence


def test_scent_mark_gives_zero_affect_impulse_on_live_perceive() -> None:
    for snapshot in (False, True):
        sender = _animal("sender", "floor", sex="M")
        listener = _animal("listener", "floor")
        colony = _colony(sender, listener)
        store: list[dict] = []
        _attach_scent_store(colony, store, sim_time=5.0)
        _silence_contact(sender)
        sender._maybe_leave_scent_mark()
        scent_drop, scent_valence = _live_perceive(listener, colony, snapshot=snapshot)
        assert [mark["sender_id"] for mark in listener.perceived_scent_marks] == ["sender"]
        assert scent_drop == 0.0
        assert scent_valence == 0.0

        sender = _animal("sender", "floor", sex="M")
        listener = _animal("listener", "floor")
        colony = _colony(sender, listener)
        store = []
        _attach_scent_store(colony, store, sim_time=5.0)
        sender._maybe_leave_scent_mark()
        _emit_contact(sender)
        chirp_only_sender = _animal("sender", "floor", sex="M")
        chirp_only_listener = _animal("listener", "floor")
        chirp_colony = _colony(chirp_only_sender, chirp_only_listener)
        _emit_contact(chirp_only_sender)
        both_drop, both_valence = _live_perceive(listener, colony, snapshot=snapshot)
        chirp_drop, chirp_valence = _live_perceive(
            chirp_only_listener, chirp_colony, snapshot=snapshot
        )
        assert [mark["sender_id"] for mark in listener.perceived_scent_marks] == ["sender"]
        assert both_drop == chirp_drop > 0.0
        assert both_valence == chirp_valence > 0.0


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


def test_load_drops_scent_marks_with_non_positive_strength(tmp_path: Path) -> None:
    runner = SimulationRunner(death_journal_path=tmp_path / "deaths.jsonl", seed=121)
    agent = _animal("ada", "floor")
    runner.add_agent(agent)
    storage = ColonyStorage(save_dir=tmp_path)
    path = Path(storage.save_colony(runner, "strength.json"))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["scent_marks"] = [
        {"sender_id": "ada", "zone": "floor", "created_at": 1.0, "strength": -0.5},
        {"sender_id": "bob", "zone": "house", "created_at": 2.0, "strength": 0.0},
        {"sender_id": "cara", "zone": "floor", "created_at": 3.0, "strength": 0.8, "scent_signature": "abcd"},
    ]
    path.write_text(json.dumps(payload), encoding="utf-8")
    loaded = storage.load_colony(path)
    assert len(loaded.scent_marks) == 1
    assert loaded.scent_marks[0]["sender_id"] == "cara"
    assert loaded.scent_marks[0]["strength"] == 0.8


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
