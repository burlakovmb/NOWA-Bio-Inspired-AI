"""Issue #17: the shortcut scans give the numbers the unshortcut scans give.

These checks need no historical source. Each one compares an optimized path
with a direct computation built from the module's unchanged formula helpers
(``_fast_similarity``, ``_mask_jaccard``) or from the closed form:

- activate: matches, order, energies and the fallback, at several thresholds;
- novelty: every cached maximum against a fresh scan of the window;
- eviction: the victim against a full sort of the eviction keys;
- decay: shared-anchor, signed-zero and future anchors against the formula;
- ids and capacity edge cases that must keep their earlier behaviour.

The full comparison with the unmodified 0e486e1 module is in
``test_issue17_hippocampus_differential.py``.
"""

import random

import pytest

import hippocampus as hippocampus_module
from experience import Event, EventType, Experience, Path
from hippocampus import NOWAHippocampus, SignatureTrace

VOCAB = ["ctx:a", "ctx:b", "ctx:c", "loc:nest", "loc:open", "need:food", "need:water", "tag:x", "shared"]


class _Clock:
    def __init__(self, now=1_700_000_000.0):
        self.now = now

    def time(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = _Clock()
    monkeypatch.setattr(hippocampus_module, "time", fake)
    monkeypatch.setattr("experience.time", fake)
    return fake


def _path(tokens):
    path = Path()
    for token in tokens:
        kind = EventType.ACTION if token.startswith("action:") else EventType.CONTEXT
        path = path.add_event(Event(token, kind))
    return path


def _filled(rng, count, **params):
    hip = NOWAHippocampus(**params)
    for _ in range(count):
        tokens = rng.sample(VOCAB, rng.randint(0, 4)) + [rng.choice(("action:go", "action:stop"))]
        hip.store(
            _path(tokens),
            intensity=rng.choice((1.0, 1.0, 0.6)),
            reward=rng.choice((0.0, 0.0, 0.4, -0.3)),
            encoding_strength=rng.choice((None, 1.0, 1.2)),
        )
    return hip


def _expected_activation(hip, query, now):
    """The unshortcut scan: full blend per trace, then the stable sorts."""
    features = hip._sanitize_features(query)
    drive = hip._build_drive_vector(intensity=1.0)
    tokens = hip._build_context_tokens(features)
    context = hip._encode_context_vector(features, drive, now, context_tokens=tokens)
    qmask, qcount = hip._bits_for(features, hip._feature_bits)
    tmask, tcount = hip._bits_for(tokens, hip._token_bits)
    threshold = hip.activation_similarity_threshold
    matches = []
    for exp, sig in zip(hip.experiences, hip.signatures):
        feature_sim = hip._mask_jaccard(qmask, qcount, sig.feature_mask, sig.feature_count)
        if (0.80 * feature_sim) + (0.15 * sig._activate_drive_sim) + 0.05 < threshold - 1e-12:
            continue
        similarity = hip._fast_similarity(qmask, qcount, drive, context, tokens, tmask, tcount, sig)
        if similarity >= threshold:
            matches.append((similarity, exp))
    if not matches:
        ranked = [
            (hip._mask_jaccard(qmask, qcount, sig.feature_mask, sig.feature_count), exp)
            for exp, sig in zip(hip.experiences, hip.signatures)
        ]
        ranked.sort(key=lambda item: item[0], reverse=True)
        matches = [item for item in ranked if item[0] > 0.0][: hip.top_k_recall]
    energies = {}
    for similarity, exp in matches:
        energies[id(exp)] = min(1.0, max(0.0, max(exp.activation_energy, similarity)))
    matches.sort(key=lambda item: item[0], reverse=True)
    return [exp for _, exp in matches], energies


@pytest.mark.parametrize("threshold", [0.0, 0.15, 0.19, 0.2, 0.35, 1.0])
@pytest.mark.parametrize("seed", range(4))
def test_activation_matches_unshortcut_scan(clock, seed, threshold):
    rng = random.Random(seed)
    hip = _filled(rng, 40, max_experiences=64, activation_similarity_threshold=threshold)
    queries = [
        rng.sample(VOCAB, 2),
        ["unseen:1"],
        ["shared", "ctx:a"],
    ]
    queries.append(list(queries[0]))  # the same query again reads the per-trace cache
    for query in queries:
        for exp in hip.experiences:
            exp.activation_energy = rng.choice((0.0, 0.1, 0.5))
        for exp, sig in zip(hip.experiences, hip.signatures):
            sig.activation_weight = exp.activation_energy
        expected, energies = _expected_activation(hip, query, clock.now)
        result = hip.activate(query)
        assert result == expected
        for exp in result:
            assert exp.activation_energy == energies[id(exp)]
            assert exp.last_activated == clock.now
        for exp, sig in zip(hip.experiences, hip.signatures):
            assert sig.activation_weight == exp.activation_energy


def _fresh_novelty(hip, sig):
    window = hip.signatures[-hip.novelty_window:]
    best = 0.0
    for other in window:
        if other is sig:
            continue
        value = hip._mask_jaccard(sig.feature_mask, sig.feature_count, other.feature_mask, other.feature_count)
        if value > best:
            best = value
    return best


@pytest.mark.parametrize("window", [1, 3, 25])
def test_novelty_cache_matches_fresh_window_scan(clock, window):
    rng = random.Random(window)
    hip = NOWAHippocampus(max_experiences=30, novelty_window=window)
    for step in range(160):
        tokens = rng.sample(VOCAB, rng.randint(0, 3))  # empty paths too: Jaccard 1.0
        hip.store(_path(tokens), reward=rng.choice((0.0, 0.5)))
        clock.now += 0.25
        if step % 17 == 0 and hip.signatures:
            sig = hip.signatures[rng.randrange(len(hip.signatures))]
            sig.feature_set = set(rng.sample(VOCAB, 2))
            hip._stamp_signature(sig)
            hip._nov_valid = False
        if len(hip.experiences) >= hip.max_experiences:
            hip._sync_novelty_cache()
            for sig in hip.signatures:
                assert sig._nov_max == _fresh_novelty(hip, sig)


def _rank_key(hip, index, exp, sig):
    scale = min(2.0, max(0.5, hip.novelty_sensitivity_scale))
    novelty = min(1.0, max(0.0, (1.0 - sig._nov_max) * scale))
    bias = hip.novelty_capacity_bias
    blend = ((1.0 - bias) * sig.activation_weight) + (bias * novelty)
    return (blend, novelty, exp.reinforcement_count, exp.last_activated, -index)


@pytest.mark.parametrize("seed", range(6))
def test_capacity_victim_matches_full_key_sort(clock, seed):
    rng = random.Random(seed)
    hip = _filled(rng, 12, max_experiences=12, novelty_window=4)
    for _ in range(30):
        for exp, sig in zip(hip.experiences, hip.signatures):
            # Coarse values so exact ties in every key field are common.
            sig.activation_weight = rng.choice((0.25, 0.5, 0.5, 1.0))
            exp.reinforcement_count = rng.choice((1, 1, 2))
            exp.last_activated = rng.choice((10.0, 10.0, 20.0))
        protected = rng.choice([None] + [exp.episode_id for exp in hip.experiences])
        hip.experiences.append(Experience(_path(["ctx:new"])))
        hip.experiences[-1].episode_id = f"extra-{rng.random()}"
        hip._ensure_signature_store()
        hip._sync_novelty_cache()
        keys = [
            (_rank_key(hip, index, exp, sig), index, exp)
            for index, (exp, sig) in enumerate(zip(hip.experiences, hip.signatures))
        ]
        eligible = [item for item in keys if not protected or item[2].episode_id != protected]
        expected = min(eligible or keys)[2]
        hip._enforce_capacity(protect_id=protected)
        assert hip.last_evicted == [expected]


def _factor(elapsed, half_life, rate):
    if elapsed <= 0.0:
        return 1.0
    steps = elapsed / half_life
    factor = (0.90 * (0.5 ** steps)) + (0.10 * ((1.0 - rate) ** steps)) if rate > 0.0 else 0.5 ** steps
    return min(1.0, max(0.0, factor))


def test_decay_shared_signed_zero_and_future_anchors(clock):
    clock.now = 0.0
    hip = NOWAHippocampus(activation_threshold=0.0)
    for index in range(5):
        hip.store(_path([f"ctx:{index}"]))
    anchors = [0.0, -0.0, 0.0, 30.0, -12.5]
    for sig, exp, anchor in zip(hip.signatures, hip.experiences, anchors):
        sig.last_decay_ts = anchor
        sig.activation_weight = 0.8
        exp.activation_energy = 0.6
    clock.now = 20.0
    hip._apply_decay()
    for sig, exp, anchor in zip(hip.signatures, hip.experiences, anchors):
        factor = _factor(20.0 - anchor, hip.activation_decay_half_life, hip.decay_rate)
        if anchor < 20.0:
            assert sig.activation_weight == 0.8 * factor
            assert exp.activation_energy == 0.6 * factor
            assert sig.last_decay_ts == 20.0
        else:
            # A future anchor is left as it is.
            assert (sig.activation_weight, exp.activation_energy, sig.last_decay_ts) == (0.8, 0.6, 30.0)

    # A future anchor first in the list must not lend its factor to the rest.
    hip.signatures[0].last_decay_ts = 500.0
    clock.now = 40.0
    before = [sig.activation_weight for sig in hip.signatures]
    stamps = [sig.last_decay_ts for sig in hip.signatures]
    hip._apply_decay()
    for sig, weight, stamp in zip(hip.signatures, before, stamps):
        if stamp > 40.0:
            assert sig.activation_weight == weight
        else:
            assert sig.activation_weight == weight * _factor(40.0 - stamp, hip.activation_decay_half_life, hip.decay_rate)


def test_resident_without_id_still_fails_the_capacity_store(clock):
    """Earlier behaviour, kept on purpose: the victim scan reads every episode_id."""
    hip = NOWAHippocampus(max_experiences=3)
    for index in range(2):
        hip.store(_path([f"ctx:{index}"]))
    # Low weights first, so the id-less resident cannot win the victim scan:
    # its episode_id must be read anyway, as the earlier code read it.
    for exp in hip.experiences:
        exp.activation_energy = 0.1
    hip.experiences.append(Experience(_path(["ctx:no-id"])))
    with pytest.raises(AttributeError):
        hip.store(_path(["ctx:new"]))
    assert len(hip.experiences) == 4


def test_cleared_episode_id_still_triggers_index_resync(clock):
    hip = NOWAHippocampus(max_experiences=10)
    stored = [hip.store(_path([f"ctx:{index}"])) for index in range(3)]
    old_id = stored[1].episode_id
    stored[1].episode_id = None
    hip.store(_path(["ctx:later"]))
    assert old_id not in hip._episodes_by_id
    assert hip.get_experience(old_id) is None
    assert [exp.episode_id for exp in hip.experiences] == ["ep-1", None, "ep-3", "ep-4"]


def test_capacity_store_stamps_an_unstamped_trace(clock):
    """The capacity store stamps a trace left unstamped before scoring novelty."""
    hip = NOWAHippocampus(max_experiences=5, novelty_window=3)
    for index in range(5):
        hip.store(_path([f"ctx:{index % 2}", "action:go"]))
    marked = hip.signatures[3]
    marked.feature_set = {"ctx:fresh", "action:go"}
    marked._mask_ready = False
    # The marked trace has the top weight, so it cannot be the victim.
    for sig in hip.signatures:
        sig.activation_weight = 0.1
    marked.activation_weight = 1.0
    hip.store(_path(["ctx:fresh", "action:stop"]))
    assert marked in hip.signatures and marked._mask_ready
    for sig in hip.signatures:
        assert (sig.feature_mask, sig.feature_count) == hip._bits_for(sig.feature_set, hip._feature_bits)
        assert sig._nov_max == _fresh_novelty(hip, sig)


def test_zero_masks_from_an_imported_table_match_unshortcut_scan(clock):
    """Both masks zero gives Jaccard 1.0, as in _mask_jaccard.

    Only a malformed imported bit table (every value 0) reaches this case.
    """
    hip = NOWAHippocampus(max_experiences=10, novelty_window=3)
    for index in range(6):
        hip.store(_path([] if index % 3 == 0 else [f"ctx:{index}", "need:food"]))
    data = hip.export_persistent_state()
    data["feature_bits"] = {key: 0 for key in data["feature_bits"]}
    data["token_bits"] = {key: 0 for key in data["token_bits"]}
    hip.import_persistent_state(data)
    for sig in hip.signatures:
        hip._stamp_signature(sig)
    query = ["ctx:1", "need:food"]
    for threshold in (0.2, 0.0, 1.0):
        hip.activation_similarity_threshold = threshold
        # Zero energies, so each activated energy equals its similarity.
        for exp, sig in zip(hip.experiences, hip.signatures):
            exp.activation_energy = 0.0
            sig.activation_weight = 0.0
        expected, energies = _expected_activation(hip, query, clock.now)
        result = hip.activate(query)
        assert result == expected
        for exp in result:
            assert exp.activation_energy == energies[id(exp)]
        qmask, qcount = hip._bits_for(hip._sanitize_features(query), hip._feature_bits)
        assert qmask == 0
        for sig in hip.signatures:
            assert sig._fs_val == hip._mask_jaccard(qmask, qcount, sig.feature_mask, sig.feature_count)


class _CountingClock(_Clock):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def time(self):
        self.calls += 1
        return self.now


def test_clock_reads_per_operation_are_unchanged(monkeypatch):
    """Decay depends on when the clock is read, so the read count is part of the contract."""
    fake = _CountingClock()
    monkeypatch.setattr(hippocampus_module, "time", fake)
    monkeypatch.setattr("experience.time", fake)
    hip = NOWAHippocampus(max_experiences=3)
    paths = [_path([f"ctx:{index}"]) for index in range(5)]

    def reads(action):
        before = fake.calls
        action()
        return fake.calls - before

    assert reads(lambda: hip.store(paths[0])) == 3  # no traces yet: no decay read
    assert reads(lambda: hip.store(paths[1])) == 4
    assert reads(lambda: hip.store(paths[2])) == 4
    assert reads(lambda: hip.store(paths[3])) == 4  # at capacity
    assert reads(lambda: hip.activate(["ctx:1"])) == 2
    assert reads(lambda: hip.activate(["unseen"])) == 2
    assert reads(lambda: hip.activate([])) == 2


def test_renamed_id_with_unchanged_count_does_not_renumber(clock):
    """Ids are rescanned only when the count of stored ids differs from the index."""
    hip = NOWAHippocampus(max_experiences=10)
    for index in range(3):
        hip.store(_path([f"ctx:{index}"]))
    hip.experiences[1].episode_id = "ep-99"
    stored = hip.store(_path(["ctx:new"]))
    assert stored.episode_id == "ep-4"


MAIN_ERA_TRACE_FIELDS = (
    "feature_set", "drive_vector", "context_vector", "timestamp", "context_tokens",
    "activation_weight", "repetition_count", "reward_signal", "source_experience", "last_decay_ts",
)


def test_capacity_store_stamps_legacy_traces_first(clock):
    """Main-era traces load unstamped; the next store at capacity must stamp them before novelty."""
    hip = NOWAHippocampus(max_experiences=6, novelty_window=3)
    for index in range(6):
        hip.store(_path([f"ctx:{index % 3}", "need:food", "action:go"]))
    data = hip.export_persistent_state()
    legacy = []
    for sig in data["signatures"]:
        trace = SignatureTrace.__new__(SignatureTrace)
        trace.__setstate__({name: getattr(sig, name) for name in MAIN_ERA_TRACE_FIELDS})
        legacy.append(trace)
    data["signatures"] = legacy
    for key in ("feature_bits", "token_bits", "nov_ids", "nov_valid"):
        data.pop(key)
    hip.import_persistent_state(data)
    assert not any(sig._mask_ready for sig in hip.signatures)
    hip.store(_path(["ctx:1", "need:food", "action:stop"]))
    assert all(sig._mask_ready for sig in hip.signatures)
    for sig in hip.signatures:
        assert (sig.feature_mask, sig.feature_count) == hip._bits_for(sig.feature_set, hip._feature_bits)
        assert sig._nov_max == _fresh_novelty(hip, sig)
