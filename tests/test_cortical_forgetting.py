"""Issue #112: cortical memory forgets what is no longer used.

Phase 1: the night of the last reactivation, its persistence, legacy evidence masses, and one count per episode
per night.
"""

from __future__ import annotations

import json
import random
from types import SimpleNamespace

import pytest

from agent_factory import AgentConfig, AgentFactory
from epigenome import EpigenomeSnapshot
from genome import GenomeVector
from learning_guard import learning_allowed
from sleep import CortexMemory, CorticalPattern, SleepManager
from state_codec import decode_tree, encode_tree
from storage import AgentStorage

ACTIONS = ["evade_1", "evade_2", "forage", "idle_1", "idle_2", "idle_3", "idle_4"]
BAD = ("threat:near", "action:forage")
GOOD = ("threat:near", "action:evade_1")


def _close(cortex):
    with learning_allowed():
        return cortex.close_night()


def _agent(seed=3):
    factory = AgentFactory(AgentConfig(actions=list(ACTIONS)))
    return factory, factory.spawn(genome=GenomeVector.random(random.Random(seed)), rng=random.Random(seed))


def _episode(episode_id, signature, reward):
    return SimpleNamespace(
        episode_id=episode_id,
        path=SimpleNamespace(signature=lambda signature=signature: tuple(signature)),
        stability=0.0,
        td_outcome_committed=True,
        td_committed_reward=reward,
    )


def test_store_stamps_the_current_night_and_close_night_advances_it():
    cortex = CortexMemory()
    first = cortex.store_pattern(GOOD)
    assert (cortex.night, first.last_reactivated_night) == (0, 0)
    _close(cortex)
    _close(cortex)
    assert cortex.night == 2
    assert first.last_reactivated_night == 0
    cortex.store_pattern(GOOD)
    assert first.last_reactivated_night == 2


def test_waking_reactivation_reaches_the_stamp_only_at_the_end_of_the_night():
    cortex = CortexMemory()
    used = cortex.store_pattern(GOOD)
    idle = cortex.store_pattern(BAD)
    _close(cortex)
    _close(cortex)
    # Awake: the matching pattern is only noted; its stable stamp is unchanged.
    assert [p.signature for p in cortex.activate(["action:evade_1"])] == [GOOD]
    assert used.last_reactivated_night == 0
    stats = _close(cortex)
    assert stats["cortex_reactivated"] == 1
    assert (used.last_reactivated_night, idle.last_reactivated_night, cortex.night) == (2, 0, 3)
    # The waking record is cleared with the night.
    _close(cortex)
    assert used.last_reactivated_night == 2


def test_a_pattern_without_a_stamp_reads_as_reactivated_on_the_next_night():
    cortex = CortexMemory()
    for _ in range(5):
        _close(cortex)
    legacy = CorticalPattern(BAD)
    assert legacy.last_reactivated_night is None
    cortex.patterns.append(legacy)
    _close(cortex)
    assert legacy.last_reactivated_night == 5


def _strip_masses(node):
    """Make a save look as it did before issue #85 and #112: no masses, no stamps, no night counter."""
    if isinstance(node, dict):
        node.pop("cortex_night", None)
        if node.get("name") == "CorticalPattern" and isinstance(node.get("state"), dict):
            node["state"].pop("positive_mass", None)
            node["state"].pop("negative_mass", None)
            node["state"].pop("last_reactivated_night", None)
        for value in node.values():
            _strip_masses(value)
    elif isinstance(node, list):
        for value in node:
            _strip_masses(value)


def test_legacy_pattern_masses_come_from_its_episode_count():
    """A pattern saved before the sign was built from 5 episodes: 2 punished ones must not flip it.

    A record that has only `negative_mass` is not such a save (no version wrote one): the codec leaves its positive
    mass at the class default of 1.0 and does not take the episode count.
    """
    encoded = encode_tree([CorticalPattern(GOOD, source_experiences=5)])
    _strip_masses(encoded)
    restored = decode_tree(encoded)[0]
    assert (restored.positive_mass, restored.negative_mass) == (5.0, 0.0)
    assert restored.last_reactivated_night is None
    restored.add_evidence(0.0, 2.0)
    assert restored.valence == pytest.approx(3.0 / 7.0)

    record = {"patterns": [{"context_signature": "threat:near", "action": "evade_1", "strength": 0.8,
                            "reinforcement_count": 5}]}
    assert EpigenomeSnapshot.from_dict(record).patterns[0].positive_mass == 5.0
    cortex = SimpleNamespace(patterns=[])
    AgentFactory(AgentConfig(actions=list(ACTIONS)))._apply_cortex_patterns(cortex, record["patterns"])
    assert (cortex.patterns[0].positive_mass, cortex.patterns[0].negative_mass) == (5.0, 0.0)


def test_pattern_rows_and_snapshots_without_masses_take_the_episode_count():
    factory = AgentFactory(AgentConfig(actions=list(ACTIONS)))
    row = {"context_signature": "threat:near", "action": "evade_1", "strength": 0.8, "reinforcement_count": 5,
           "last_reactivated_night": 3}
    extracted = factory._extract_cortex_patterns(SimpleNamespace(patterns=[dict(row)]))[0]
    assert (extracted["positive_mass"], extracted["last_reactivated_night"]) == (5.0, 3)
    for bad_stamp in (-2, True, "x"):
        extracted = factory._extract_cortex_patterns(
            SimpleNamespace(patterns=[dict(row, last_reactivated_night=bad_stamp)]))[0]
        assert "last_reactivated_night" not in extracted
    snapshot = EpigenomeSnapshot.extract(
        cortex_patterns=[dict(row)], action_metadata={}, value_profiles={}, source_generation=0,
        source_lineage_id="", min_reinforcement=1, min_stability=0.0, min_confirmation=0.0)
    assert [p.positive_mass for p in snapshot.patterns] == [5.0]


def test_waking_reactivations_survive_a_save_before_the_night(tmp_path):
    _factory, agent = _agent()
    used = CorticalPattern(GOOD)
    used.last_reactivated_night = 0
    agent.cortex.patterns = [used]
    agent.cortex.night = 4
    agent.cortex.activate(["action:evade_1"])
    storage = AgentStorage(save_dir=str(tmp_path))
    path = storage.save_agent(agent.hippocampus, agent.cortex, agent.selector, filename="day.nowa", agent=agent)

    _factory, other = _agent(4)
    storage.load_agent(other.hippocampus, other.cortex, other.selector, path, agent=other)
    stats = _close(other.cortex)
    assert (stats["cortex_reactivated"], stats["cortex_decayed"]) == (1, 0)
    assert other.cortex.patterns[0].last_reactivated_night == 4

    # Loading replaces the live waking record: what the loading agent saw belongs to another memory.
    _factory, third = _agent(5)
    third.cortex.patterns = [CorticalPattern(BAD)]
    third.cortex.activate(["action:forage"])
    path = storage.save_agent(other.hippocampus, other.cortex, other.selector, filename="night.nowa", agent=other)
    storage.load_agent(third.hippocampus, third.cortex, third.selector, path, agent=third)
    assert third.cortex._awake_reactivated == set()

    # A damaged record loads what it can instead of failing halfway through the load.
    document = json.loads(open(path, encoding="utf-8").read())
    _set_key(document, "cortex_awake_reactivated", [["a", ["b"]], ["action:forage"]])
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(document, fh)
    storage.load_agent(third.hippocampus, third.cortex, third.selector, path, agent=third)
    assert third.cortex._awake_reactivated == {("action:forage",)}


def _set_key(node, key, value):
    if isinstance(node, dict):
        if key in node:
            node[key] = value
        for child in node.values():
            _set_key(child, key, value)
    elif isinstance(node, list):
        for child in node:
            _set_key(child, key, value)


def test_masses_stamp_and_night_survive_save_and_load(tmp_path):
    _factory, agent = _agent()
    bad = CorticalPattern(BAD, source_experiences=5, positive_mass=1.0, negative_mass=4.0)
    bad.last_reactivated_night = 7
    agent.cortex.patterns = [bad]
    agent.cortex.night = 9
    storage = AgentStorage(save_dir=str(tmp_path))
    path = storage.save_agent(agent.hippocampus, agent.cortex, agent.selector, filename="a.nowa", agent=agent)

    _factory, other = _agent(4)
    storage.load_agent(other.hippocampus, other.cortex, other.selector, path, agent=other)
    loaded = other.cortex.patterns[0]
    assert (loaded.positive_mass, loaded.negative_mass) == (1.0, 4.0)
    assert loaded.valence == pytest.approx(-0.6)
    assert (loaded.last_reactivated_night, other.cortex.night) == (7, 9)


def test_a_save_without_masses_loads_as_an_endorsement(tmp_path):
    _factory, agent = _agent()
    agent.cortex.patterns = [CorticalPattern(GOOD, source_experiences=3)]
    storage = AgentStorage(save_dir=str(tmp_path))
    path = storage.save_agent(agent.hippocampus, agent.cortex, agent.selector, filename="old.nowa", agent=agent)
    document = json.loads(open(path, encoding="utf-8").read())
    _strip_masses(document)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(document, fh)

    _factory, other = _agent(4)
    other.cortex.night = 4
    storage.load_agent(other.hippocampus, other.cortex, other.selector, path, agent=other)
    loaded = other.cortex.patterns[0]
    assert loaded.valence == pytest.approx(1.0)
    assert loaded.positive_mass == 3.0
    _close(other.cortex)
    assert loaded.last_reactivated_night == 4


def test_stamp_survives_genome_transfer_and_an_inherited_trace_starts_fresh():
    factory, agent = _agent()
    own = CorticalPattern(GOOD, source_experiences=3, positive_mass=2.0)
    own.last_reactivated_night = 6
    agent.cortex.patterns = [own]
    agent.cortex.night = 8
    rows = factory._extract_cortex_patterns(agent.cortex)
    assert rows[0]["last_reactivated_night"] == 6
    factory._apply_cortex_patterns(agent.cortex, rows)
    assert agent.cortex.patterns[0].last_reactivated_night == 6

    snapshot = factory.extract_epigenome(agent)
    child = factory.spawn(genome=GenomeVector.random(random.Random(5)), epigenome=snapshot, epigenome_noise=0.0,
                          rng=random.Random(5))
    inherited = child.cortex.patterns
    assert inherited and all(p.last_reactivated_night is None for p in inherited)


def test_an_episode_is_counted_once_in_a_night_of_three_cycles():
    cortex = CortexMemory()
    manager = SleepManager(SimpleNamespace(experiences=[]), cortex)
    cluster = [_episode("e1", GOOD, 0.5), _episode("e2", GOOD, -0.5)]
    manager._night_episodes = set()
    manager._night_reinforced = set()
    for _ in range(3):
        manager._consolidate_cluster(cluster)
    pattern = cortex.patterns[0]
    start = cortex.initial_strength
    assert (pattern.positive_mass, pattern.negative_mass, pattern.strength) == (1.0, 1.0, start)
    # A new episode the same night adds its evidence, but no second strength step.
    manager._consolidate_cluster(cluster + [_episode("e3", GOOD, 0.5)])
    assert (pattern.positive_mass, pattern.negative_mass, pattern.strength) == (2.0, 1.0, start)
    with learning_allowed():
        manager._close_night()
    assert cortex.night == 1
    # With no night open every call counts: only sleep_cycle marks the episodes that it has learned.
    manager._consolidate_cluster(cluster)
    assert (pattern.positive_mass, pattern.negative_mass) == pytest.approx((3.0, 2.0))
    assert pattern.strength == pytest.approx(start + cortex.strength_step)
    assert pattern.last_reactivated_night == 1


def test_a_real_night_counts_each_episode_once():
    """deep_sleep with 3 cycles: the evidence added equals the episodes consolidated, not 3 times that."""
    _factory, agent = _agent(11)
    rng = random.Random(11)
    for _ in range(120):
        threat = rng.random() < 0.4
        ctx = ["threat:near" if threat else "threat:none", "light:day"]
        action = agent.step(context_events=ctx, dt=1.5, decision_only=True)
        executed = action if action in ACTIONS else "forage"
        reward = (0.5 if executed.startswith("evade") else -0.5) if threat else 0.0
        agent.commit_executed_transition(executed, reward=reward, context_events=ctx, decided_action=action)
    before = sum(p.positive_mass + p.negative_mass for p in agent.cortex.patterns)
    consolidate = agent.sleep_manager._consolidate_cluster
    stored = []
    agent.sleep_manager._consolidate_cluster = lambda cluster: stored.append(consolidate(cluster)) or stored[-1]
    stats = agent.sleep(cycles=3)
    added = sum(p.positive_mass + p.negative_mass for p in agent.cortex.patterns) - before
    episodes = {str(getattr(e, "episode_id", "")) for e in agent.hippocampus.experiences}
    assert 0 < added <= len(episodes)
    assert agent.cortex.night == 1
    # A cluster whose episodes were all counted earlier this night stores nothing and is not counted.
    assert None in stored
    assert stats["total_patterns"] == sum(1 for p in stored if p is not None) > 0


def test_strength_is_capped_and_a_new_pattern_starts_below_the_cap():
    cortex = CortexMemory()
    first = cortex.store_pattern(GOOD)
    assert first.strength == pytest.approx(0.5) and first.strength < cortex.strength_cap
    for _ in range(30):
        cortex.store_pattern(GOOD)
    assert first.strength == pytest.approx(1.0)


def test_the_dopamine_boost_respects_the_cap():
    cortex = CortexMemory()
    pattern = cortex.store_pattern(GOOD)
    manager = SleepManager(SimpleNamespace(experiences=[]), cortex)
    manager.neuromodulators = SimpleNamespace(dopamine=1.0)
    for _ in range(100):
        manager._apply_neuromodulators_during_sleep()
    assert pattern.strength == pytest.approx(1.0)


def test_inert_strength_settings_restore_the_cortex_before_issue_112():
    cortex = CortexMemory()
    cortex.strength_cap = None
    cortex.initial_strength = 1.0
    pattern = cortex.store_pattern(GOOD)
    for _ in range(30):
        cortex.store_pattern(GOOD)
    assert pattern.strength == pytest.approx(4.0)


def test_evidence_rescale_keeps_the_valence_and_bounds_the_total():
    cortex = CortexMemory()
    pattern = cortex.store_pattern(BAD, positive_evidence=30.0, negative_evidence=90.0)
    valence = pattern.valence
    _close(cortex)
    assert pattern.positive_mass + pattern.negative_mass == pytest.approx(cortex.evidence_cap)
    assert pattern.valence == pytest.approx(valence, abs=1e-12)
    # Within a night nothing is lost: the bound applies only when the night closes.
    cortex.store_pattern(BAD, positive_evidence=0.0, negative_evidence=50.0)
    assert pattern.positive_mass + pattern.negative_mass == pytest.approx(70.0)


def test_a_bad_memory_never_turns_positive_through_the_rescale():
    cortex = CortexMemory()
    pattern = cortex.store_pattern(BAD, positive_evidence=0.0, negative_evidence=1000.0)
    for _ in range(200):
        _close(cortex)
    assert pattern.negative_mass == pytest.approx(cortex.evidence_cap)
    assert pattern.valence == pytest.approx(-1.0)


def _nights_to_flip(evidence_cap):
    cortex = CortexMemory()
    cortex.evidence_cap = evidence_cap
    pattern = None
    for _ in range(40):  # a long run of bad outcomes, 10 a night
        pattern = cortex.store_pattern(BAD, positive_evidence=0.0, negative_evidence=10.0)
        _close(cortex)
    for night in range(1, 200):  # then good outcomes, 10 a night
        cortex.store_pattern(BAD, positive_evidence=10.0, negative_evidence=0.0)
        _close(cortex)
        assert pattern.negative_mass > 0.0  # the old evidence is never reset
        if pattern.valence > 0.0:
            return night
    return None


def test_a_reversal_changes_the_sign_within_a_few_nights_with_the_cap():
    assert _nights_to_flip(20.0) == 2
    assert _nights_to_flip(None) == 41


def _idle_life(valence_masses, start=None):
    """Nights an unused pattern survives after it was last stored."""
    cortex = CortexMemory()
    pattern = cortex.store_pattern(BAD, positive_evidence=valence_masses[0], negative_evidence=valence_masses[1])
    if start is not None:
        pattern.strength = start
    for night in range(1, 200):
        _close(cortex)
        if pattern not in cortex.patterns:
            return night
    return None


def test_an_unused_pattern_is_pruned_after_the_expected_number_of_idle_nights():
    # Start 0.5; nights 0-3 are reactivation and grace; ambivalent loses 15 % a night, strongly signed 7.5 %.
    assert _idle_life((1.0, 1.0)) == 14  # 0.5 * 0.85 ** 10 < 0.1 on the 10th idle night after the grace
    assert _idle_life((0.0, 2.0)) == 25  # 0.5 * 0.925 ** 21 < 0.1
    assert _idle_life((2.0, 0.0)) == 25


def test_decay_keeps_the_valence_and_a_reactivated_pattern_does_not_decay():
    cortex = CortexMemory()
    used = cortex.store_pattern(GOOD, positive_evidence=3.0, negative_evidence=1.0)
    idle = cortex.store_pattern(BAD, positive_evidence=1.0, negative_evidence=3.0)
    for _ in range(12):
        cortex.activate(["action:evade_1"])
        _close(cortex)
    assert used.strength == pytest.approx(cortex.initial_strength)
    assert idle.strength < cortex.initial_strength
    assert (used.valence, idle.valence) == (pytest.approx(0.5), pytest.approx(-0.5))
    assert cortex.removal_counts["pruned"] == 0


def test_a_significant_pattern_in_use_survives_a_long_run():
    cortex = CortexMemory()
    kept = cortex.store_pattern(BAD, positive_evidence=0.0, negative_evidence=5.0)
    for night in range(300):
        if night % 3 == 0:
            cortex.activate(["threat:near", "action:forage"])
        if night < 50:
            cortex.store_pattern(("place:%d" % night, "action:idle_1"))
        _close(cortex)
    assert kept in cortex.patterns
    assert kept.valence == pytest.approx(-1.0)
    assert len(cortex.patterns) == 1
    assert cortex.removal_counts["pruned"] == 50


def test_a_strength_above_the_cap_from_an_old_save_is_capped_at_the_end_of_the_night():
    cortex = CortexMemory()
    old = cortex.store_pattern(GOOD)
    old.strength = 965.0
    _close(cortex)
    assert old.strength == pytest.approx(1.0)


def test_a_failed_night_does_not_leave_its_episode_set_behind():
    _factory, agent = _agent(7)
    manager = agent.sleep_manager

    def boom():
        raise RuntimeError("cycle failed")

    manager.sleep_cycle = boom
    with pytest.raises(RuntimeError):
        agent.sleep(cycles=2)
    assert manager._night_episodes is None and manager._night_reinforced is None


def _filled(capacity, count):
    cortex = CortexMemory()
    cortex.capacity = capacity
    for k in range(count):
        cortex.store_pattern(("place:%02d" % k, "action:idle_1"))
    return cortex


def test_capacity_holds_and_the_eviction_order_is_the_specified_one():
    cortex = _filled(4, 4)
    _close(cortex)
    assert cortex.removal_counts["evicted"] == 0
    strong_bad = cortex.store_pattern(BAD, positive_evidence=0.0, negative_evidence=4.0)
    strong_bad.strength = 1.0
    ambivalent = cortex.store_pattern(GOOD, positive_evidence=1.0, negative_evidence=1.0)
    ambivalent.strength = 1.0
    _close(cortex)
    assert len(cortex.patterns) == 4 and cortex.removal_counts["evicted"] == 2
    # Tonight's patterns stay while idle ones exist; among the idle, equal scores go by signature.
    assert strong_bad in cortex.patterns and ambivalent in cortex.patterns
    assert sorted(p.signature[0] for p in cortex.patterns if p.signature[0].startswith("place:")) == [
        "place:02", "place:03"]


def test_among_idle_patterns_the_ambivalent_one_goes_first():
    cortex = CortexMemory()
    # The signed pattern sorts first by signature, so only the |valence| weight keeps it.
    signed = cortex.store_pattern(GOOD, positive_evidence=0.0, negative_evidence=4.0)
    ambivalent = cortex.store_pattern(BAD, positive_evidence=2.0, negative_evidence=2.0)
    _close(cortex)
    cortex.capacity = 1
    for p in (signed, ambivalent):
        p.strength = 1.0
    _close(cortex)
    # Same strength and idle nights: the score weights |valence| (1.0 against 0.0).
    assert cortex.patterns == [signed]


def test_a_pattern_reactivated_tonight_outlasts_a_stronger_idle_one():
    cortex = CortexMemory()
    idle = cortex.store_pattern(BAD, positive_evidence=0.0, negative_evidence=4.0)
    idle.strength = 1.0
    _close(cortex)
    tonight = cortex.store_pattern(GOOD, positive_evidence=1.0, negative_evidence=1.0)
    cortex.capacity = 1
    _close(cortex)
    # By score alone the idle one wins (0.8 against 0.25); tonight's pattern goes last.
    assert cortex.patterns == [tonight]


def test_among_idle_patterns_the_longer_idle_one_goes_first():
    cortex = CortexMemory()
    old = cortex.store_pattern(("z:9", "action:x"), positive_evidence=2.0)
    _close(cortex)
    _close(cortex)
    fresh = cortex.store_pattern(("a:1", "action:x"), positive_evidence=2.0)
    _close(cortex)
    cortex.capacity = 1
    for p in (old, fresh):
        p.strength = 1.0
    _close(cortex)
    # Equal strength and |valence|; 0.8 ** 3 against 0.8 ** 1, while the signature alone would keep "z:9".
    assert cortex.patterns == [fresh]


def test_pruning_comes_before_eviction_and_keeps_a_pattern_at_the_floor():
    cortex = CortexMemory()
    cortex.capacity = 3
    weak, at_floor, a, b = (cortex.store_pattern(("place:%d" % k, "action:idle_1")) for k in range(4))
    weak.strength, at_floor.strength = 0.05, cortex.prune_strength
    a.strength = b.strength = 0.9
    stats = _close(cortex)
    # The weak pattern is a removal by disuse, not by capacity: the capacity share stays honest.
    assert (stats["cortex_pruned"], stats["cortex_evicted"]) == (1, 0)
    assert cortex.patterns == [at_floor, a, b]


def test_eviction_repeats_and_is_skipped_without_a_capacity():
    first = [p.signature for p in (lambda c: (_close(c), c)[1])(_filled(5, 9)).patterns]
    second = [p.signature for p in (lambda c: (_close(c), c)[1])(_filled(5, 9)).patterns]
    assert first == second and len(first) == 5
    unbounded = _filled(0, 9)
    _close(unbounded)
    assert len(unbounded.patterns) == 9 and unbounded.removal_counts["evicted"] == 0


def test_the_factory_capacity_reaches_the_cortex():
    _factory, agent = _agent()
    assert agent.cortex.capacity == 256


def _boost(cortex, dopamine, cycles=3):
    """The sleep dopamine boost of one night: once per consolidation cycle."""
    manager = SleepManager(SimpleNamespace(experiences=[]), cortex)
    manager.neuromodulators = SimpleNamespace(dopamine=dopamine)
    for _ in range(cycles):
        manager._apply_neuromodulators_during_sleep()


def test_the_dopamine_boost_reaches_only_patterns_reactivated_tonight():
    cortex = CortexMemory()
    idle = cortex.store_pattern(BAD)
    matched = cortex.store_pattern(GOOD)
    _close(cortex)
    cortex.activate(["action:evade_1"])
    stored = cortex.store_pattern(("place:1", "action:idle_1"))
    unstamped = CorticalPattern(("place:2", "action:idle_1"))
    unstamped.strength = 0.5
    cortex.patterns.append(unstamped)
    start = cortex.initial_strength
    _boost(cortex, dopamine=0.4, cycles=1)
    assert idle.strength == pytest.approx(start)
    assert matched.strength == pytest.approx(start * 1.02)
    assert stored.strength == pytest.approx(start * 1.02)
    # A pattern without a stamp reads as reactivated tonight, as in close_night.
    assert unstamped.strength == pytest.approx(0.5 * 1.02)
    # The inert setting boosts every pattern, as before #112.
    cortex.dopamine_boost_reactivated_only = False
    _boost(cortex, dopamine=0.4, cycles=1)
    assert idle.strength == pytest.approx(start * 1.02)


def _idle_life_with_dopamine(valence_masses, dopamine):
    """Nights an unused pattern survives when every night has three boosts at this dopamine."""
    cortex = CortexMemory()
    pattern = cortex.store_pattern(BAD, positive_evidence=valence_masses[0], negative_evidence=valence_masses[1])
    for night in range(1, 400):
        _boost(cortex, dopamine)
        _close(cortex)
        if pattern not in cortex.patterns:
            return night
    return None


def test_dopamine_does_not_keep_an_unused_pattern_alive():
    # At dopamine 0.9 three boosts a night are x1.141. A boost of every pattern outweighs the decay of a
    # strongly signed pattern (x0.925), which is then never pruned, and keeps an ambivalent one (x0.85) for
    # 75 nights. Only the night that stores the pattern boosts it (0.5 -> 0.571), which adds one night to
    # the 14 and two to the 25 of the test above.
    assert _idle_life_with_dopamine((1.0, 1.0), 0.0) == 14
    assert _idle_life_with_dopamine((1.0, 1.0), 0.9) == 15
    assert _idle_life_with_dopamine((0.0, 2.0), 0.0) == 25
    assert _idle_life_with_dopamine((0.0, 2.0), 0.9) == 27


def test_a_real_night_boosts_what_was_reactivated_before_it_closes():
    """deep_sleep boosts in its cycles, before close_night advances the night, and passes an idle pattern by."""
    _factory, agent = _agent(5)
    cortex = agent.cortex
    idle = cortex.store_pattern(BAD)
    matched = cortex.store_pattern(GOOD)
    reinforced = cortex.store_pattern(("place:1", "action:idle_1"))
    _close(cortex)
    cortex.activate(["action:evade_1"])
    cortex.store_pattern(("place:1", "action:idle_1"))
    agent.sleep_manager.neuromodulators.dopamine = 0.9
    agent.sleep(cycles=3)
    start = cortex.initial_strength
    assert cortex.night == 2
    assert idle.strength == pytest.approx(start)
    assert matched.strength == pytest.approx(start * 1.045 ** 3)
    assert reinforced.strength == pytest.approx((start + 0.1) * 1.045 ** 3)


def test_an_empty_waking_context_reactivates_nothing():
    cortex = CortexMemory()
    pattern = cortex.store_pattern(GOOD)
    _close(cortex)
    _close(cortex)
    # An empty context matches every pattern, as before #112, but it is not a use of any of them.
    assert cortex.activate([]) == [pattern]
    assert cortex._awake_reactivated == set()
    stats = _close(cortex)
    assert stats["cortex_reactivated"] == 0
    assert pattern.last_reactivated_night == 0


def test_an_epigenome_blend_keeps_the_stamp_of_a_pattern_the_agent_already_had():
    factory, agent = _agent()
    had = CorticalPattern(GOOD, source_experiences=3, positive_mass=2.0)
    had.strength = 0.3
    had.last_reactivated_night = 6
    fresh = CorticalPattern(BAD, source_experiences=3, positive_mass=2.0)
    fresh.strength = 0.3
    agent.cortex.patterns = [had, fresh]
    agent.cortex.night = 9
    snapshot = EpigenomeSnapshot.from_dict({"patterns": [
        {"context_signature": "threat:near", "action": "evade_1", "strength": 0.9, "reinforcement_count": 4},
    ]})
    stats = factory._inject_epigenome(agent, snapshot, 0.0, random.Random(1))
    assert stats["patterns_injected"] == 1
    blended = agent.cortex.patterns[0]
    assert blended.strength == pytest.approx(0.9)
    assert blended.last_reactivated_night == 6
    bare = CorticalPattern(GOOD, source_experiences=3, positive_mass=2.0)  # no stamp: the blend adds none
    bare.strength = 0.3
    agent.cortex.patterns = [bare]
    assert factory._inject_epigenome(agent, snapshot, 0.0, random.Random(1))["patterns_injected"] == 1
    assert agent.cortex.patterns[0].last_reactivated_night is None


def test_the_capacity_is_declared_on_the_class_and_unset_by_default():
    assert CortexMemory.capacity is None
    cortex = CortexMemory()
    for k in range(9):
        cortex.store_pattern(("place:%02d" % k, "action:idle_1"))
    assert _close(cortex)["cortex_evicted"] == 0 and len(cortex.patterns) == 9


INERT = {
    "strength_cap": None,
    "initial_strength": 1.0,
    "evidence_cap": None,
    "idle_decay_per_night": 0.0,
    "prune_strength": 0.0,
    "capacity": None,
    "dopamine_boost_reactivated_only": False,
}


def test_all_inert_settings_reproduce_the_cortex_before_issue_112_over_many_nights():
    """Before #112: a new pattern at 1.0, +0.1 per store, every pattern times 1 + 0.05 * dopamine in each cycle,
    masses that only add up, and nothing bounded or removed. The stamp and the night counter are bookkeeping.
    Not covered by an inert value: one count per episode and one strength step per night inside deep_sleep.
    """
    cortex = CortexMemory()
    for key, value in INERT.items():
        setattr(cortex, key, value)
    used = cortex.store_pattern(GOOD, source_experiences=30, positive_evidence=30.0)
    idle = [
        cortex.store_pattern(("place:%03d" % k, "action:idle_1"), positive_evidence=1.0, negative_evidence=1.0)
        for k in range(300)
    ]
    nights, cycles, dopamine = 40, 3, 0.4
    factor = (1.0 + 0.05 * dopamine) ** cycles
    expected_used = 1.0
    for _ in range(nights):
        cortex.store_pattern(GOOD, source_experiences=5, positive_evidence=4.0, negative_evidence=1.0)
        _boost(cortex, dopamine, cycles)
        stats = _close(cortex)
        assert (stats["cortex_rescaled"], stats["cortex_decayed"], stats["cortex_pruned"], stats["cortex_evicted"]) == (
            0, 0, 0, 0)
        expected_used = (expected_used + 0.1) * factor
    assert len(cortex.patterns) == 301 and cortex.removal_counts == {"pruned": 0, "evicted": 0}
    assert used.strength == pytest.approx(expected_used)
    assert (used.positive_mass, used.negative_mass) == (30.0 + 4.0 * nights, 1.0 * nights)
    for pattern in idle:
        assert pattern.strength == pytest.approx(factor ** nights)
        assert (pattern.positive_mass, pattern.negative_mass) == (1.0, 1.0)
