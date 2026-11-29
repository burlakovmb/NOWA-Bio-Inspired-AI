"""Guard: inlined Jaccard copies in hippocampus.py stay equal to _mask_jaccard.

Each hot path is driven through a real NOWAHippocampus (store / activate /
novelty recompute / capacity-slide update). Results are compared with ==,
not an approximate tolerance. Seeded random masks plus edge cases: both
empty, one empty, no overlap, identical, and containment (full overlap of
the smaller set). An empty activate() query does not reach the inlined
copies (it returns every episode), so those empty-query cases are covered
by the novelty paths.
"""

import random

import pytest

import hippocampus as hippocampus_module
from experience import Event, EventType, Path
from hippocampus import NOWAHippocampus

BITS = 8
FEATURES = [f"bit:{i}" for i in range(BITS)]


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
        kind = EventType.ACTION if str(token).startswith("action:") else EventType.CONTEXT
        path = path.add_event(Event(token, kind))
    return path


def _features(mask: int):
    return [FEATURES[i] for i in range(BITS) if mask & (1 << i)]


def _count(mask: int) -> int:
    return mask.bit_count()


def _cases(seed: int):
    """(left, right) masks: edge cases first, then seeded random pairs."""
    pairs = [
        (0, 0),
        (0, 0b1111),
        (0b1111, 0),
        (0b1100, 0b0011),
        (0b1010, 0b1010),
        (0b1111, 0b1111),
        (0b0011, 0b1111),
        (0b1111, 0b0011),
    ]
    rng = random.Random(seed)
    for _ in range(24):
        pairs.append((rng.randrange(0, 1 << BITS), rng.randrange(0, 1 << BITS)))
    return pairs


def _hip(**params) -> NOWAHippocampus:
    hip = NOWAHippocampus(novelty_capacity_bias=0.0, **params)
    hip._bits_for(FEATURES, hip._feature_bits)
    hip._bits_for(FEATURES, hip._token_bits)
    return hip


def _store_mask(hip: NOWAHippocampus, mask: int):
    return hip.store(_path(_features(mask)))


def test_novelty_recompute_matches_mask_jaccard(clock):
    for left, right in _cases(0):
        hip = _hip(max_experiences=8, novelty_window=8)
        _store_mask(hip, 0)  # placeholders, masks overwritten below
        _store_mask(hip, 0)
        a, b = hip.signatures
        a.feature_mask, a.feature_count = left, _count(left)
        b.feature_mask, b.feature_count = right, _count(right)
        hip._novelty_recompute_one(a, hip.signatures)
        assert a._nov_max == hip._mask_jaccard(left, _count(left), right, _count(right))
        hip._novelty_recompute_one(b, hip.signatures)
        assert b._nov_max == hip._mask_jaccard(right, _count(right), left, _count(left))


def test_novelty_update_on_add_matches_mask_jaccard(clock):
    """Capacity slide in _sync_novelty_cache uses the inlined add comparison."""
    for resident, added in _cases(1):
        hip = _hip(max_experiences=3, novelty_window=3)
        _store_mask(hip, 0b1)
        _store_mask(hip, 0b10)
        _store_mask(hip, 0b100)
        hip._sync_novelty_cache()
        oldest = hip.signatures[0]
        for index, (exp, sig) in enumerate(zip(hip.experiences, hip.signatures)):
            weight = 0.0 if index == 0 else 1.0
            sig.activation_weight = weight
            exp.activation_energy = weight
            exp.reinforcement_count = 1
        for sig in hip.signatures[1:]:
            sig.feature_mask = resident
            sig.feature_count = _count(resident)
            sig._nov_ready = True
            sig._nov_max = 0.0
            sig._nov_max2 = 0.0
            sig._nov_arg = id(sig)
            sig._nov_arg2 = 0
        survivors = list(hip.signatures[1:])
        _store_mask(hip, added)
        assert oldest not in hip.signatures
        new = hip.signatures[-1]
        assert new.feature_mask == added
        expected = hip._mask_jaccard(resident, _count(resident), added, _count(added))
        for sig in survivors:
            assert sig in hip.signatures
            assert sig._nov_max == expected


def test_activate_feature_similarity_matches_mask_jaccard(clock):
    for query, stored in _cases(2):
        if query == 0:
            continue  # empty context_events takes the activate-all path
        hip = _hip(max_experiences=8, activation_similarity_threshold=0.0)
        _store_mask(hip, stored)
        sig = hip.signatures[0]
        # Overwrite so the stored mask is exactly the case, even when store()
        # also recorded context tokens derived from the same features.
        sig.feature_mask, sig.feature_count = stored, _count(stored)
        sig._fs_key = None
        hip._recent_event_window.clear()
        hip.activate(_features(query))
        assert sig._fs_val == hip._mask_jaccard(query, _count(query), stored, _count(stored))


def test_activate_token_similarity_matches_mask_jaccard(clock):
    """Token/context Jaccard is inlined in activate; _fast_similarity uses the helper."""
    for query, stored in _cases(3):
        query_tokens = tuple(_features(query))
        stored_tokens = tuple(_features(stored))
        if not query_tokens or not stored_tokens:
            # activate skips the token Jaccard when either token list is empty
            continue
        hip = _hip(max_experiences=8, activation_similarity_threshold=0.0)
        _store_mask(hip, 0b1)
        sig = hip.signatures[0]
        exp = hip.experiences[0]
        exp.activation_energy = 0.0
        sig.activation_weight = 0.0
        # Fixed non-empty feature overlap so the main loop always scores the trace.
        sig.feature_set = {"bit:0", "bit:1"}
        hip._stamp_signature(sig)
        sig.context_tokens = stored_tokens
        sig.token_mask, sig.token_count = hip._bits_for(stored_tokens, hip._token_bits)
        sig._fs_key = None
        hip._recent_event_window.clear()
        # context_history_size is 12; BITS is 8, so query tokens are exactly these.
        hip.activate(list(query_tokens))
        qmask, qcount = hip._bits_for(query_tokens, hip._feature_bits)
        tmask, tcount = hip._bits_for(query_tokens, hip._token_bits)
        drive = hip._build_drive_vector(intensity=1.0)
        tokens = hip._build_context_tokens(set(query_tokens))
        context = hip._encode_context_vector(set(query_tokens), drive, clock.now, context_tokens=tokens)
        expected = hip._fast_similarity(qmask, qcount, drive, context, tokens, tmask, tcount, sig)
        assert exp.activation_energy == expected
        assert sig._fs_val == hip._mask_jaccard(qmask, qcount, sig.feature_mask, sig.feature_count)
        assert tmask == query
        assert sig.token_mask == stored


def test_activate_fallback_matches_mask_jaccard(clock):
    """When nothing passes the threshold, activate ranks by inlined feature Jaccard."""
    for query, stored in _cases(4):
        if query == 0:
            continue
        expected = NOWAHippocampus._mask_jaccard(query, _count(query), stored, _count(stored))
        if expected >= 1.0:
            continue  # identical / both-full may already match in the main loop
        hip = _hip(max_experiences=8, activation_similarity_threshold=1.0)
        _store_mask(hip, stored)
        sig = hip.signatures[0]
        exp = hip.experiences[0]
        sig.feature_mask, sig.feature_count = stored, _count(stored)
        sig._fs_key = None
        exp.activation_energy = 0.0
        sig.activation_weight = 0.0
        hip._recent_event_window.clear()
        result = hip.activate(_features(query))
        if expected == 0.0:
            assert result == []
            assert exp.activation_energy == 0.0
        else:
            assert result == [exp]
            assert exp.activation_energy == expected
