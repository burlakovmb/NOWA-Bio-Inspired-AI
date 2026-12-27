"""Issue #17: the faster hippocampus must behave exactly like the one it replaced.

The reference is ``src/hippocampus.py`` as it was at commit 0e486e1, read from
its git blob (or from the file named by ``NOWA_HIPPOCAMPUS_BASE``) and checked
against a pinned SHA-256. The reference and the current module each run in a
private copy of ``experience.py`` with a private scripted clock, and both
receive the same seeded operations: stores, activations, reinforcement,
recalls, sleep-style list replacement, direct field writes, parameter
changes, save/reload and save/handoff between the two versions.

After every operation the return value, every Experience slot, every
SignatureTrace slot (caches included), the hippocampus state and the number
of clock reads must be identical. Floats are compared bit for bit.

Issue #14 sorts the feature window ``reinforce`` appends. The pinned blob
still uses set order. ``_reference_source`` applies that one sorted append
after the SHA-256 check, so this file still guards every other behavior.

Only a missing reference (no git, not a checkout, or the blob absent, as in a
shallow clone) skips these tests. Timing is not measured here.
"""

import hashlib
import os
import random
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

BASE_COMMIT = "0e486e1384e872d1d8914e1664abedf0bd268cfb"
BASE_BLOB = "a7600722d9e80a82f713c4e4846db2555e20032f"
BASE_SHA256 = "7fe07f06212f44153666c1ea752f86fd56a76be06c8efbe459fb77b1766b912c"

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def _lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _missing_reference(message: str) -> None:
    """Skip locally when the pinned BASE is missing; fail in CI so it cannot go unnoticed."""
    if os.environ.get("CI"):
        pytest.fail(
            f"{message} In CI the pinned blob must be present: give actions/checkout "
            f"fetch-depth: 0 so {BASE_BLOB} is available, or set NOWA_HIPPOCAMPUS_BASE."
        )
    pytest.skip(message)


def _reference_source() -> bytes:
    """Pinned reference bytes. Missing reference skips locally and fails in CI."""
    override = os.environ.get("NOWA_HIPPOCAMPUS_BASE")
    if override:
        data = _lf(Path(override).read_bytes())
    else:
        git = shutil.which("git")
        if git is None:
            _missing_reference("git is not installed; set NOWA_HIPPOCAMPUS_BASE to the 0e486e1 hippocampus")
        inside = subprocess.run(
            [git, "-C", str(ROOT), "rev-parse", "--git-dir"], capture_output=True, text=True
        )
        if inside.returncode != 0:
            _missing_reference("not a git checkout; set NOWA_HIPPOCAMPUS_BASE to the 0e486e1 hippocampus")
        exists = subprocess.run(
            [git, "-C", str(ROOT), "cat-file", "-e", BASE_BLOB], capture_output=True, text=True
        )
        if exists.returncode != 0:
            _missing_reference(f"blob {BASE_BLOB} ({BASE_COMMIT} src/hippocampus.py) is not in this clone")
        blob = subprocess.run([git, "-C", str(ROOT), "cat-file", "blob", BASE_BLOB], capture_output=True)
        assert blob.returncode == 0, blob.stderr
        data = _lf(blob.stdout)
    digest = hashlib.sha256(data).hexdigest()
    assert digest == BASE_SHA256, f"reference hippocampus has sha256 {digest}, expected {BASE_SHA256}"
    # Checked above against the pinned blob. Issue #14's sorted feature
    # window is applied only after that, on the copy the differential runs.
    old = b"self._append_recent_events(list(query_features))"
    new = b"self._append_recent_events(sorted(query_features))"
    assert data.count(old) == 1, "pinned hippocampus no longer has one list(query_features) append"
    return data.replace(old, new, 1)


@pytest.fixture(scope="module")
def reference_source() -> bytes:
    return _reference_source()


EXPERIENCE_SOURCE = (SRC / "experience.py").read_bytes()
CANDIDATE_PATH = SRC / "hippocampus.py"
CANDIDATE_SOURCE = CANDIDATE_PATH.read_bytes()
_WORLD_COUNTER = [0]


class ScriptedClock:
    """Stands in for ``time``. The same script and call count give the same values."""

    def __init__(self, start: float):
        self.now = float(start)
        self.step = 0.0
        self.calls = 0

    def time(self) -> float:
        self.calls += 1
        self.now += self.step
        return self.now


def _load_module(name: str, source: bytes, filename: str) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__file__ = filename
    # dataclasses resolves string annotations through sys.modules.
    sys.modules[name] = module
    exec(compile(source, filename, "exec"), module.__dict__)
    return module


class World:
    """One hippocampus version with its own experience module and clock."""

    def __init__(self, label: str, hippocampus_source: bytes, filename: str, params: dict):
        _WORLD_COUNTER[0] += 1
        tag = f"_issue17_{label}_{_WORLD_COUNTER[0]}"
        self.label = label
        self.clock = ScriptedClock(1_700_000_000.0)
        self.exp_mod = _load_module(tag + "_experience", EXPERIENCE_SOURCE, str(SRC / "experience.py"))
        previous = sys.modules.get("experience")
        sys.modules["experience"] = self.exp_mod
        try:
            self.hip_mod = _load_module(tag + "_hippocampus", hippocampus_source, filename)
        finally:
            if previous is None:
                sys.modules.pop("experience", None)
            else:
                sys.modules["experience"] = previous
        self.module_names = (tag + "_experience", tag + "_hippocampus")
        self.exp_mod.time = self.clock
        self.hip_mod.time = self.clock
        self.hip = self.hip_mod.NOWAHippocampus(**params)
        self.base_capacity = self.hip.max_experiences
        self._seq = {}
        # Every observed object stays referenced, so no id() is reused.
        self._retained = []

    def close(self) -> None:
        for name in self.module_names:
            sys.modules.pop(name, None)

    def raised(self, exc: BaseException):
        """Exception type and text, with this world's module names made generic."""
        text = str(exc)
        for name, generic in zip(self.module_names, ("experience", "hippocampus")):
            text = text.replace(name, generic)
        return ("raised", type(exc).__name__, text)

    def event(self, name: str, kind: str = "CONTEXT"):
        return self.exp_mod.Event(name, getattr(self.exp_mod.EventType, kind))

    def path(self, tokens):
        path = self.exp_mod.Path()
        for token in tokens:
            kind = "ACTION" if token.startswith("action:") else "CONTEXT"
            path = path.add_event(self.event(token, kind))
        return path

    def seq(self, obj) -> int:
        key = id(obj)
        if key not in self._seq:
            self._seq[key] = len(self._seq)
            self._retained.append(obj)
        return self._seq[key]


# ---------------------------------------------------------------- snapshots


def _norm(value, world: World):
    """Exact, comparable form. Floats by hex, containers in iteration order."""
    kind = type(value)
    if value is None or kind is bool or kind is int or kind is str:
        return (kind.__name__, value)
    if kind is float:
        return ("float", "nan" if value != value else value.hex())
    if kind is tuple or kind is list:
        return (kind.__name__, tuple(_norm(item, world) for item in value))
    if kind is set or kind is frozenset:
        return (kind.__name__, tuple(_norm(item, world) for item in value))
    if kind is dict:
        return ("dict", tuple((_norm(k, world), _norm(v, world)) for k, v in value.items()))
    name = kind.__name__
    if name in ("Experience", "SignatureTrace"):
        return (name, world.seq(value))
    if name in ("Event", "Path"):
        return (name, _norm(value.__getstate__(), world))
    if name == "EventType":
        return ("EventType", value.name)
    raise TypeError(f"unexpected {kind!r} in hippocampus state")


def _id_ref(value, resident_ids):
    """id() caches point at a resident position, nothing, or a non-resident."""
    if not isinstance(value, int) or isinstance(value, bool):
        return ("raw", repr(value))
    if value == 0:
        return ("none",)
    if value in resident_ids:
        return ("resident", resident_ids[value])
    return ("stale",)


def snapshot(world: World, result):
    hip = world.hip
    exps = list(hip.experiences)
    sigs = list(hip.signatures)
    resident_ids = {id(sig): index for index, sig in enumerate(sigs)}
    state = {"result": _norm(result, world)}
    hip_state = []
    for key, value in vars(hip).items():
        if key == "_nov_ids":
            hip_state.append((key, tuple(_id_ref(item, resident_ids) for item in value)))
        else:
            hip_state.append((key, _norm(value, world)))
    state["hippocampus"] = tuple(hip_state)
    state["experiences"] = tuple(
        _norm(exp.__getstate__(), world) if hasattr(exp, "__getstate__") else _norm(exp, world)
        for exp in exps
    )
    sig_states = []
    for sig in sigs:
        if sig is None or type(sig).__name__ != "SignatureTrace":
            sig_states.append(_norm(sig, world))
            continue
        fields = []
        for key, value in sig.__getstate__().items():
            if key in ("_nov_arg", "_nov_arg2"):
                fields.append((key, _id_ref(value, resident_ids)))
            else:
                fields.append((key, _norm(value, world)))
        sig_states.append(tuple(fields))
    state["signatures"] = tuple(sig_states)
    evicted = getattr(hip, "last_evicted", None) or []
    state["evicted"] = tuple(_norm(exp.__getstate__(), world) for exp in evicted)
    state["clock"] = (world.clock.calls, world.clock.now.hex())
    return state


def _first_difference(left, right, path="state"):
    if type(left) is not type(right):
        return f"{path}: {left!r} != {right!r}"
    if isinstance(left, dict):
        for key in left:
            if key not in right:
                return f"{path}.{key}: missing"
            found = _first_difference(left[key], right[key], f"{path}.{key}")
            if found:
                return found
        return None
    if isinstance(left, tuple):
        if len(left) != len(right):
            return f"{path}: length {len(left)} != {len(right)}: {left!r} vs {right!r}"[:2000]
        for index, (a, b) in enumerate(zip(left, right)):
            found = _first_difference(a, b, f"{path}[{index}]")
            if found:
                return found
        return None
    if left != right:
        return f"{path}: {left!r} != {right!r}"
    return None


# ------------------------------------------------------------- persistence


def _transfer(value, target: World, memo: dict):
    """Rebuild a saved graph in another world through __getstate__/__setstate__.

    This is what state_codec does, minus JSON text: objects come back through
    ``__setstate__``, shared references stay shared, sets come back in the
    sorted order the codec writes them.
    """
    kind = type(value)
    if value is None or kind in (bool, int, float, str):
        return value
    key = id(value)
    if key in memo:
        return memo[key]
    name = kind.__name__
    if name in ("Experience", "Path", "Event", "SignatureTrace"):
        owner = target.hip_mod if name == "SignatureTrace" else target.exp_mod
        cls = getattr(owner, name)
        obj = cls.__new__(cls)
        memo[key] = obj
        state = {k: _transfer(v, target, memo) for k, v in value.__getstate__().items()}
        obj.__setstate__(state)
        return obj
    if name == "EventType":
        return getattr(target.exp_mod.EventType, value.name)
    if kind is tuple:
        return tuple(_transfer(item, target, memo) for item in value)
    if kind is list:
        out = []
        memo[key] = out
        out.extend(_transfer(item, target, memo) for item in value)
        return out
    if kind is dict:
        out = {}
        memo[key] = out
        for k, v in value.items():
            out[_transfer(k, target, memo)] = _transfer(v, target, memo)
        return out
    if kind in (set, frozenset):
        ordered = sorted(value, key=lambda item: (type(item).__name__, repr(item)))
        return kind(_transfer(item, target, memo) for item in ordered)
    raise TypeError(f"cannot transfer {kind!r}")


_PARAMS = (
    "max_experiences", "activation_decay_half_life", "decay_rate", "activation_threshold",
    "max_features", "top_k_recall", "novelty_window", "cycle_length", "context_history_size",
    "activation_similarity_threshold", "reinforce_similarity_threshold",
    "consolidation_min_probability", "novelty_capacity_bias",
)


def _save(world: World) -> dict:
    hip = world.hip
    return {
        "experiences": hip.experiences,
        "decision": hip.export_persistent_state(),
        "seq": int(getattr(hip, "_episode_seq", 0)),
    }


def _load(world: World, payload: dict, fresh: bool, legacy: bool) -> None:
    """The steps of storage.AgentStorage.load_agent for the hippocampus."""
    restored = _transfer(payload, world, {})
    if fresh:
        old = world.hip
        hip = world.hip_mod.NOWAHippocampus()
        for name in _PARAMS:
            setattr(hip, name, getattr(old, name))
        world.hip = hip
    hip = world.hip
    hip.experiences = restored["experiences"]
    if legacy:
        hip.signatures = []
        hip._nov_valid = False
    else:
        hip.import_persistent_state(restored["decision"])
    hip._sync_episode_index()
    highest = int(hip._highest_episode_seq())
    hip._episode_seq = max(int(restored["seq"]), highest, int(getattr(hip, "_episode_seq", 0)))


# ------------------------------------------------------------- operations

SMALL_VOCAB = [
    "ctx:a", "ctx:b", "ctx:c", "loc:nest", "loc:open", "need:food", "need:water",
    "action:go", "action:stop", "action:eat", "shared", "tag:x",
]
LONG_TOKEN = "long:" + "z" * 90
CONFIGS = {
    "small-cap": dict(max_experiences=6, novelty_window=3, max_features=4, context_history_size=4),
    "mid": dict(max_experiences=24, novelty_window=5, max_features=12, context_history_size=12),
    "default-window": dict(max_experiences=40, novelty_window=25),
    "window-one": dict(max_experiences=15, novelty_window=1, top_k_recall=1),
    "all-shared": dict(max_experiences=20, novelty_window=4, cycle_length=1),
    "exact-drive": dict(max_experiences=18, novelty_window=6, activation_threshold=0.0),
}
CONFIG_TRAITS = {"all-shared": {"shared"}, "exact-drive": {"exact_drive"}}


def make_stream(seed: int, config: str, length: int) -> list:
    rng = random.Random(f"{config}:{seed}")
    traits = CONFIG_TRAITS.get(config, set())
    rare = [f"tok:{index}" for index in range(60)]

    def tokens(low=0, high=8):
        count = rng.randint(low, high)
        pool = SMALL_VOCAB if rng.random() < 0.7 else rare
        out = [rng.choice(pool) for _ in range(count)]
        if rng.random() < 0.04:
            out.append(LONG_TOKEN)
        if rng.random() < 0.05:
            out.extend(rng.choice(rare) for _ in range(rng.randint(8, 14)))
        if "shared" in traits:
            out.append("shared")
        return out

    def clock():
        roll = rng.random()
        if roll < 0.55:
            return ("tick", rng.choice((1e-4, 1e-3, 0.25)))
        if roll < 0.75:
            return ("frozen",)
        if roll < 0.9:
            return ("jump", rng.choice((60.0, 3600.0, 20_000.0, 90_000.0)))
        return ("back", rng.choice((0.5, 30.0, 4000.0)))

    def drive():
        if "exact_drive" in traits:
            return 1.0, 0.0, None
        intensity = rng.choice((1.0, 1.0, 0.5, 1.7, 0.0))
        if rng.random() < 0.01:
            intensity = 2.5  # NaN is an input error since issue #15
        return intensity, rng.choice((0.0, 0.0, 0.3, -0.5, 1.0)), rng.choice((None, 1.0, 1.25))

    ops = []
    last_query = ["ctx:a"]
    for _ in range(length):
        roll = rng.random()
        op = {"clock": clock(), "r": rng.random()}
        if roll < 0.30:
            intensity, reward, enc = drive()
            op.update(op="store", tokens=tokens(), intensity=intensity, reward=reward, enc=enc,
                      consequence=rng.choice((None, None, "good", "bad")),
                      form=rng.choice(("path",) * 8 + ("list", "dict", "str")))
        elif roll < 0.55:
            mode = rng.random()
            if mode < 0.35:
                op.update(op="activate_resident")
            elif mode < 0.55:
                query = last_query
                op.update(op="activate", query=list(query))
            elif mode < 0.62:
                op.update(op="activate", query=rng.choice(([], ["", "  "], ["unseen:1", "unseen:2"])))
            else:
                query = tokens(1, 6) or ["ctx:a"]
                last_query = query
                op.update(op="activate", query=list(query))
        elif roll < 0.60:
            op.update(op="reinforce", resident=rng.random() < 0.6, tokens=tokens(1, 6),
                      intensity=rng.choice((1.0, 0.4)))
        elif roll < 0.65:
            op.update(op=rng.choice(("recall_signature", "recall_recent", "recall_drive", "recall_int",
                                     "get_experience")), tokens=tokens(0, 5))
        elif roll < 0.67:
            op.update(op=rng.choice(("candidates", "statistics")))
        elif roll < 0.80:
            op.update(op="mutate", field=rng.choice((
                "energy", "rc", "stability", "last_activated", "episode_id", "sig_weight",
                "sig_anchor", "restamp", "restamp_sync", "unready")),
                value=rng.choice((0.0, 0.01, 0.02, 0.5, 1.0, 1.5, -0.25, float("nan"))),
                tokens=tokens(0, 5))
        elif roll < 0.85:
            op.update(op="list", kind=rng.choice(("filter", "append_idless", "append_idless", "del",
                                                  "reverse", "clear", "sigs_reset")),
                      tokens=tokens(1, 5))
        elif roll < 0.94:
            op.update(op="param", name=rng.choice((
                "scale", "similarity", "capacity", "bias", "prune", "half_life", "decay_rate",
                "top_k")), pick=rng.random())
        else:
            op.update(op="persist", fresh=rng.random() < 0.5, legacy=rng.random() < 0.25,
                      source=rng.choice(("self", "reference", "candidate")))
        ops.append(op)
    return ops


def _resident(world: World, fraction: float):
    exps = world.hip.experiences
    if not exps:
        return None, None
    index = int(fraction * len(exps)) % len(exps)
    sigs = world.hip.signatures
    return index, (exps[index], sigs[index] if index < len(sigs) else None)


def _apply_clock(world: World, spec) -> None:
    clock = world.clock
    if spec[0] == "tick":
        clock.step = spec[1]
    elif spec[0] == "frozen":
        clock.step = 0.0
    elif spec[0] == "jump":
        clock.now += spec[1]
        clock.step = 1e-3
    else:
        clock.now -= spec[1]
        clock.step = 0.0


_SIMILARITY = (0.0, 0.1, 0.15, 0.19, 0.19999999999999998, 0.2, 0.2000000001, 0.35, 1.0)


def apply_op(world: World, op: dict, peers: dict):
    """Run one operation. Returns the raw result (or the raised exception)."""
    _apply_clock(world, op["clock"])
    hip = world.hip
    name = op["op"]
    try:
        if name == "store":
            tokens = op["tokens"]
            consequence = world.event(op["consequence"], "CONSEQUENCE") if op["consequence"] else None
            form = op["form"]
            if form == "path":
                path = world.path(tokens)
            elif form == "list":
                path = list(tokens)
            elif form == "str":
                path = tokens[0] if tokens else "lonely"
            else:
                path = {"features": list(tokens)}
                if op["r"] < 0.5:
                    path["timestamp"] = world.clock.now - 5.0
            return hip.store(path, consequence=consequence, intensity=op["intensity"],
                             reward=op["reward"], encoding_strength=op["enc"])
        if name == "activate_resident":
            _, pair = _resident(world, op["r"])
            query = list(pair[0].path.signature()) if pair else ["ctx:a"]
            return hip.activate(query)
        if name == "activate":
            return hip.activate(list(op["query"]))
        if name == "reinforce":
            _, pair = _resident(world, op["r"])
            tokens = list(pair[0].path.signature()) if (pair and op["resident"]) else op["tokens"]
            return hip.reinforce(world.path(tokens), intensity=op["intensity"])
        if name == "recall_signature":
            query = {"features": set(op["tokens"])}
            if op["r"] < 0.3:
                query["drive_vector"] = (1.0, 0.2, 0.9)
                query["context_tokens"] = list(op["tokens"])
            return hip.recall_signature(query)
        if name == "recall_recent":
            return hip.recall_recent(limit=1 + int(op["r"] * 4))
        if name == "recall_drive":
            return hip.recall_by_drive(op["tokens"][0] if op["tokens"] else "", limit=3)
        if name == "recall_int":
            return hip.recall(2)
        if name == "get_experience":
            return hip.get_experience(f"ep-{int(op['r'] * 30)}")
        if name == "candidates":
            return hip.get_candidates_for_sleep()
        if name == "statistics":
            return hip.get_statistics()
        if name == "mutate":
            return _mutate(world, op)
        if name == "list":
            return _list_op(world, op)
        if name == "param":
            return _param(world, op)
        if name == "persist":
            source = op["source"]
            origin = world if source == "self" else peers[source]
            _load(world, peers["saved"][origin.label], fresh=op["fresh"], legacy=op["legacy"])
            return None
        raise AssertionError(name)
    except Exception as exc:  # compared, not hidden: both sides must raise alike
        return world.raised(exc)


def _mutate(world: World, op: dict):
    hip = world.hip
    index, pair = _resident(world, op["r"])
    if pair is None:
        return None
    exp, sig = pair
    field = op["field"]
    value = op["value"]
    if field == "energy":
        exp.activation_energy = value
    elif field == "rc":
        exp.reinforcement_count = 1 + int(abs(value) * 3) if value == value else 3
    elif field == "stability":
        exp.stability = 1.0 if value >= 0.5 else 0.05
    elif field == "last_activated":
        exp.last_activated = world.clock.now - (value if value == value else 1.0) * 100.0
    elif field == "episode_id":
        exp.episode_id = None if value < 0.5 else f"ep-{int(value * 7)}"
    elif sig is None:
        return None
    elif field == "sig_weight":
        sig.activation_weight = value
    elif field == "sig_anchor":
        sig.last_decay_ts = world.clock.now + (value if value == value else 0.0) * 200.0 - 100.0
    elif field in ("restamp", "restamp_sync"):
        sig.feature_set = set(op["tokens"])
        hip._stamp_signature(sig)
        if field == "restamp_sync":
            hip._nov_valid = False
            hip._sync_novelty_cache()
    elif field == "unready":
        sig._mask_ready = False
    return index


def _list_op(world: World, op: dict):
    hip = world.hip
    kind = op["kind"]
    if kind == "filter":
        hip.experiences = [exp for exp in hip.experiences
                           if exp.stability >= 0.5 or exp.reinforcement_count >= 2 or exp.activation_energy > 0.7]
    elif kind == "append_idless":
        hip.experiences.append(world.exp_mod.Experience(world.path(op["tokens"])))
    elif kind == "del":
        if hip.experiences:
            del hip.experiences[int(op["r"] * len(hip.experiences))]
    elif kind == "reverse":
        hip.experiences.reverse()
    elif kind == "clear":
        hip.experiences.clear()
    elif kind == "sigs_reset":
        hip.signatures = []
        hip._nov_valid = False
    return len(hip.experiences)


def _param(world: World, op: dict):
    hip = world.hip
    pick = op["pick"]
    name = op["name"]
    if name == "scale":
        return hip.set_novelty_sensitivity_scale((0.2, 0.5, 1.0, 1.6, 3.0)[int(pick * 5)])
    if name == "similarity":
        hip.activation_similarity_threshold = _SIMILARITY[int(pick * len(_SIMILARITY))]
    elif name == "capacity":
        # Shrinking below the resident count exercises the overflow>1 path.
        hip.max_experiences = max(1, int(world.base_capacity * (0.4 + 1.2 * pick)))
    elif name == "bias":
        hip.novelty_capacity_bias = (0.0, 0.55, 1.0)[int(pick * 3)]
    elif name == "prune":
        hip.activation_threshold = (0.0, 0.03, 0.3)[int(pick * 3)]
    elif name == "half_life":
        hip.activation_decay_half_life = (5.0, 60.0, 3600.0)[int(pick * 3)]
    elif name == "decay_rate":
        hip.decay_rate = (0.0, 0.015, 0.5)[int(pick * 3)]
    elif name == "top_k":
        hip.top_k_recall = 1 + int(pick * 5)
    return None


def run_differential(reference: bytes, seed: int, config: str, length: int) -> dict:
    """Apply one stream to both versions; fail at the first difference."""
    params = CONFIGS[config]
    ref = World("reference", reference, "<hippocampus 0e486e1>", params)
    cand = World("candidate", CANDIDATE_SOURCE, str(SRC / "hippocampus.py"), params)
    counts = {"ops": 0, "raised": 0, "evicted": 0, "max_n": 0}
    try:
        stream = make_stream(seed, config, length)
        for step, op in enumerate(stream):
            peers = {"reference": ref, "candidate": cand}
            if op["op"] == "persist":
                # Both sides load the same saved bytes: their own, or one version's.
                peers["saved"] = {"reference": _save(ref), "candidate": _save(cand)}
            left = apply_op(ref, op, peers)
            right = apply_op(cand, op, peers)
            a = snapshot(ref, left)
            b = snapshot(cand, right)
            if a != b:
                detail = _first_difference(a, b)
                pytest.fail(f"{config} seed {seed} step {step} op {op}: {detail}")
            counts["ops"] += 1
            counts["raised"] += isinstance(left, tuple) and left[:1] == ("raised",)
            counts["evicted"] += len(getattr(ref.hip, "last_evicted", None) or [])
            counts["max_n"] = max(counts["max_n"], len(ref.hip.experiences))
    finally:
        ref.close()
        cand.close()
    return counts


# ------------------------------------------------------------------- tests

STREAM_SEEDS = int(os.environ.get("NOWA_ISSUE17_DIFF_SEEDS", "2"))
STREAM_LENGTH = int(os.environ.get("NOWA_ISSUE17_DIFF_LENGTH", "220"))


@pytest.mark.parametrize("config", sorted(CONFIGS))
@pytest.mark.parametrize("seed", range(STREAM_SEEDS))
def test_operation_streams_match_reference(reference_source, config, seed):
    counts = run_differential(reference_source, seed, config, STREAM_LENGTH)
    assert counts["ops"] == STREAM_LENGTH


def _pair(reference_source, **params):
    ref = World("reference", reference_source, "<hippocampus 0e486e1>", params)
    cand = World("candidate", CANDIDATE_SOURCE, str(SRC / "hippocampus.py"), params)
    return ref, cand


def _same(ref, cand, left, right, label):
    a = snapshot(ref, left)
    b = snapshot(cand, right)
    assert a == b, f"{label}: {_first_difference(a, b)}"


def _both(ref, cand, label, action):
    results = []
    for world in (ref, cand):
        try:
            results.append(action(world))
        except Exception as exc:
            results.append(world.raised(exc))
    _same(ref, cand, results[0], results[1], label)
    return results


def test_idless_resident_at_capacity_raises_like_base(reference_source):
    """D-BASE-1: an episode appended without an id fails the capacity store the same way."""
    ref, cand = _pair(reference_source, max_experiences=4, novelty_window=2)
    try:
        for index in range(3):
            _both(ref, cand, f"fill {index}", lambda w, i=index: w.hip.store(w.path([f"ctx:{i}", "action:go"])))
        # Fourth resident, appended directly: no signature yet and no id.
        _both(ref, cand, "append", lambda w: w.hip.experiences.append(w.exp_mod.Experience(w.path(["ctx:odd"]))))
        first = _both(ref, cand, "store at capacity", lambda w: w.hip.store(w.path(["ctx:new", "action:go"])))
        assert first[0][:2] == ("raised", "AttributeError")
        # The new episode was appended before the victim scan failed.
        assert len(ref.hip.experiences) == len(cand.hip.experiences) == 5
        _both(ref, cand, "next store", lambda w: w.hip.store(w.path(["ctx:later", "action:stop"])))
        assert len(cand.hip.last_evicted) == len(ref.hip.last_evicted) == 2
    finally:
        ref.close()
        cand.close()


def test_nan_inputs_follow_explicit_clamps(reference_source):
    """NaN drive, energy, weight, anchor and blend all take the reference path."""
    nan = float("nan")
    ref, cand = _pair(reference_source, max_experiences=5, novelty_window=2, activation_threshold=0.0)
    try:
        for world in (ref, cand):
            world.clock.step = 1e-3
        _both(ref, cand, "strongest", lambda w: w.hip.store(w.path(["ctx:a", "action:go"]), intensity=2.0))
        for index in range(4):
            _both(ref, cand, f"fill {index}", lambda w, i=index: w.hip.store(w.path(["ctx:a", f"tag:{i}"])))
        for threshold in (0.0, 0.2):
            def query(w, t=threshold):
                w.hip.activation_similarity_threshold = t
                return w.hip.activate(["ctx:a"])
            _both(ref, cand, f"activate at {threshold}", query)
        def poison(w):
            w.hip.experiences[1].activation_energy = nan
            w.hip.signatures[2].activation_weight = nan
            w.hip.signatures[3].last_decay_ts = nan
        _both(ref, cand, "poison", poison)
        _both(ref, cand, "activate after poison", lambda w: w.hip.activate(["tag:1", "ctx:a"]))
        _both(ref, cand, "store after poison", lambda w: w.hip.store(w.path(["ctx:b", "action:go"])))
        _both(ref, cand, "second store", lambda w: w.hip.store(w.path(["ctx:c", "action:go"])))
    finally:
        ref.close()
        cand.close()


def test_empty_feature_traces_use_both_zero_jaccard(reference_source):
    """Two empty paths have Jaccard 1.0 in novelty; empty queries take the no-feature branch."""
    ref, cand = _pair(reference_source, max_experiences=4, novelty_window=3)
    try:
        for index in range(7):
            tokens = [] if index % 2 == 0 else [f"ctx:{index}"]
            _both(ref, cand, f"store {index}", lambda w, t=tokens: w.hip.store(w.path(t)))
        _both(ref, cand, "empty activate", lambda w: w.hip.activate([]))
        _both(ref, cand, "stats", lambda w: w.hip.get_statistics())
        _both(ref, cand, "candidates", lambda w: w.hip.get_candidates_for_sleep(min_reinforcement=1))
    finally:
        ref.close()
        cand.close()


def test_direct_novelty_sync_after_restamp_still_stamps(reference_source):
    """A test-style direct _sync_novelty_cache() call must ensure masks first."""
    ref, cand = _pair(reference_source, max_experiences=8, novelty_window=3)
    try:
        for index in range(6):
            _both(ref, cand, f"store {index}", lambda w, i=index: w.hip.store(w.path([f"ctx:{i % 3}", "action:go"])))

        def unready_then_sync(w):
            for sig in w.hip.signatures:
                sig.feature_set = {"ctx:same", "action:go"}
                sig._mask_ready = False
            w.hip._nov_valid = False
            w.hip._sync_novelty_cache()
            return [sig._nov_max for sig in w.hip.signatures]

        _both(ref, cand, "direct sync", unready_then_sync)
        _both(ref, cand, "capacity", lambda w: setattr(w.hip, "max_experiences", 4) or w.hip._enforce_capacity())
    finally:
        ref.close()
        cand.close()


def test_decay_anchor_edge_cases(reference_source):
    """Signed zero anchors, a future anchor first in the list, and no traces."""
    ref, cand = _pair(reference_source, max_experiences=10)
    try:
        _both(ref, cand, "empty decay", lambda w: w.hip._apply_decay())
        for world in (ref, cand):
            world.clock.now = 0.0
            world.clock.step = 0.0
        for index in range(4):
            _both(ref, cand, f"store {index}", lambda w, i=index: w.hip.store(w.path([f"ctx:{i}"])))

        def zero_anchors(w):
            w.hip.signatures[0].last_decay_ts = 0.0
            w.hip.signatures[1].last_decay_ts = -0.0
            w.hip.signatures[2].last_decay_ts = -0.0
            w.clock.now = 5.0
            w.hip._apply_decay()

        _both(ref, cand, "signed zero anchors", zero_anchors)

        def future_first(w):
            w.hip.signatures[0].last_decay_ts = w.clock.now + 50.0
            w.hip.signatures[1].activation_weight = 0.001
            w.clock.now += 10.0
            w.hip._apply_decay()

        _both(ref, cand, "future anchor first", future_first)
        _both(ref, cand, "after", lambda w: w.hip.activate(["ctx:1"]))
    finally:
        ref.close()
        cand.close()


def test_repeated_identical_query_keeps_feature_cache(reference_source):
    """The per-trace _fs_key/_fs_val cache is still written and read as before."""
    ref, cand = _pair(reference_source, max_experiences=30, novelty_window=5)
    try:
        for index in range(30):
            tokens = [f"ctx:{index % 4}", f"need:{index % 3}", "action:go"]
            _both(ref, cand, f"store {index}", lambda w, t=tokens: w.hip.store(w.path(t)))
        for repeat in range(4):
            _both(ref, cand, f"repeat {repeat}", lambda w: w.hip.activate(["ctx:1", "need:2"]))
        keys = {sig._fs_key for sig in cand.hip.signatures}
        assert len(keys) == 1 and None not in keys
    finally:
        ref.close()
        cand.close()


AGENT_SCENARIO = r'''
import json, os, random, sys, time, types

src, hip_path, mode, out_path, save_dir, load_path = sys.argv[1:7]
sys.path.insert(0, src)
os.environ.setdefault("NOWA_STRICT_LEARNING", "1")


class Clock:
    def __init__(self, now):
        self.now = now
        self.calls = 0

    def time(self):
        self.calls += 1
        self.now += 1e-4
        return self.now


clock = Clock(1_700_000_000.0)
time.time = clock.time

module = types.ModuleType("hippocampus")
module.__file__ = hip_path
sys.modules["hippocampus"] = module
with open(hip_path, "rb") as handle:
    exec(compile(handle.read(), hip_path, "exec"), module.__dict__)

import datetime as _datetime
import storage


class _FixedDatetime(_datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 11, 28, 12, 0, 0)


storage.datetime = _FixedDatetime

from agent import Agent
from cortex import CortexMemory
from intent_memory import IntentMemory
from labile_layer import PlasticityConfig
from selector import ActionSelector
from sleep import SleepManager
from storage import AgentStorage


def build():
    hip = module.NOWAHippocampus(max_experiences=18, novelty_window=6)
    cortex = CortexMemory()
    memory = IntentMemory()
    sleeper = SleepManager(hip, cortex, memory)
    selector = ActionSelector(actions=["go", "stop", "eat"])
    agent = Agent(hip, cortex, selector, sleeper, memory, rng_seed=3,
                  plasticity_config=PlasticityConfig(expected_wake_interval_s=600.0))
    sleeper._rng.seed(3)
    # Two affective organs draw noise from random.Random() seeded by the OS.
    # Seed them so two runs of the same version are identical.
    for organ, seed in (("affective_background", 11), ("affective_space", 12)):
        rng = getattr(getattr(agent, organ, None), "rng", None)
        if rng is not None:
            rng.seed(seed)
    return agent


plan = random.Random(9)
schedule = []
for index in range(100):
    if plan.random() < 0.12:
        context = ["unseen:%d" % index]
    else:
        context = [plan.choice(["nest", "open", "burrow"]),
                   plan.choice(["food_ok", "food_low", "water_low", "stranger"])]
    schedule.append((context, plan.choice((0.0, 0.3, -0.4, 1.0))))


def run(agent, start, stop, actions):
    for index in range(start, stop):
        context, reward = schedule[index]
        actions.append(repr(agent.step(context_events=list(context), reward=reward, novelty=0.2,
                                       conflict=0.1, intensity=1.0, dt=0.25)))
        clock.now += 0.25
        if index % 25 == 24:
            agent.sleep(cycles=1)


def parts(agent):
    return dict(sleep_manager=agent.sleep_manager, value_layer=agent.value_layer,
                conflict_arbitration=agent.conflict_arbitration,
                intent_memory=agent.intent_memory, agent=agent)


store = AgentStorage(save_dir=save_dir)


def normalize_ids(node, positions):
    """Saved id() values (nov_ids, _nov_arg, _nov_arg2) are process addresses."""
    def ref(value):
        if value == 0:
            return "none"
        return ["resident", positions[value]] if value in positions else "stale"
    if isinstance(node, list):
        return [normalize_ids(item, positions) for item in node]
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if key in ("_nov_arg", "_nov_arg2") and isinstance(value, int):
                out[key] = ref(value)
            elif key == "nov_ids" and isinstance(value, dict) and "items" in value:
                out[key] = [ref(item) for item in value["items"]]
            else:
                out[key] = normalize_ids(value, positions)
        return out
    return node


def save(agent, name):
    path = store.save_agent(agent.hippocampus, agent.cortex, agent.selector, filename=name, **parts(agent))
    with open(path, encoding="utf-8") as handle:
        document = json.load(handle)
    positions = {id(sig): index for index, sig in enumerate(agent.hippocampus.signatures)}
    with open(path + ".clock", "w", encoding="utf-8") as handle:
        handle.write(repr(clock.now))
    return path, normalize_ids(document, positions)


def load(path, now):
    agent = build()
    clock.now = now
    random.seed(77)
    store.load_agent(agent.hippocampus, agent.cortex, agent.selector, path, **parts(agent))
    return agent


actions = []
result = {}
# Some organs draw from the global generator, as in the other agent tests.
random.seed(5)
if mode in ("continue", "reload"):
    agent = build()
    run(agent, 0, 50, actions)
    mid_path, result["mid"] = save(agent, "mid.nowa")
    if mode == "reload":
        agent = load(mid_path, clock.now)
else:
    with open(load_path + ".clock", encoding="utf-8") as handle:
        agent = load(load_path, float(handle.read()))
    actions = [None] * 50
calls = clock.calls
run(agent, 50, 75, actions)
if mode != "continue":
    # A second save and reload in the same run: reload, then reload again.
    second_path, result["second"] = save(agent, "second.nowa")
    agent = load(second_path, clock.now)
run(agent, 75, 100, actions)
result["second_half_calls"] = clock.calls - calls
result["actions"] = actions
result["end_clock"] = clock.now.hex()
result["end"] = save(agent, "end.nowa")[1]
with open(out_path, "w", encoding="utf-8") as handle:
    json.dump(result, handle, sort_keys=True)
'''


def _run_agent(tmp_path, label, hip_path, mode, load_path=""):
    workdir = tmp_path / label
    workdir.mkdir()
    script = tmp_path / "agent_scenario.py"
    if not script.exists():
        script.write_text(AGENT_SCENARIO, encoding="utf-8")
    out = workdir / "result.json"
    env = dict(os.environ, PYTHONHASHSEED="0", NOWA_STRICT_LEARNING="1")
    completed = subprocess.run(
        [sys.executable, "-B", str(script), str(SRC), str(hip_path), mode, str(out), str(workdir), str(load_path)],
        capture_output=True, text=True, env=env, cwd=str(workdir), timeout=600,
    )
    assert completed.returncode == 0, completed.stderr[-4000:]
    import json

    return json.loads(out.read_text(encoding="utf-8")), workdir


def test_agent_runs_and_json_saves_match_reference(reference_source, tmp_path):
    """Real Agent steps, sleeps and JSON saves: continue, repeated reload, cross-version load."""
    reference_path = tmp_path / "hippocampus_0e486e1.py"
    reference_path.write_bytes(reference_source)
    candidate_path = CANDIDATE_PATH
    runs = {}
    for version, path in (("reference", reference_path), ("candidate", candidate_path)):
        for mode in ("continue", "reload"):
            runs[(version, mode)] = _run_agent(tmp_path, f"{version}-{mode}", path, mode)
    for mode in ("continue", "reload"):
        left, right = runs[("reference", mode)][0], runs[("candidate", mode)][0]
        assert left["actions"] == right["actions"], mode
        assert left["mid"] == right["mid"], f"{mode} mid save"
        assert left.get("second") == right.get("second"), f"{mode} second save"
        assert left["end"] == right["end"], f"{mode} end save"
        assert left["end_clock"] == right["end_clock"]
        assert left["second_half_calls"] == right["second_half_calls"]
    # A save written by one version, loaded and continued by the other.
    for writer, reader in (("reference", "candidate"), ("candidate", "reference")):
        saved = runs[(writer, "reload")][1] / "mid.nowa"
        reader_path = candidate_path if reader == "candidate" else reference_path
        crossed, _ = _run_agent(tmp_path, f"{writer}-to-{reader}", reader_path, "load", saved)
        native = runs[(writer, "reload")][0]
        assert crossed["actions"][50:] == native["actions"][50:], f"{writer} save read by {reader}"
        assert crossed["second"] == native["second"], f"{writer} save read by {reader}: second save"
        assert crossed["end"] == native["end"], f"{writer} save read by {reader}: end state"
        assert crossed["end_clock"] == native["end_clock"]
        assert crossed["second_half_calls"] == native["second_half_calls"]


def test_reference_and_candidate_saves_cross_load(reference_source):
    """Save in one version, load in the other, continue; then hand back."""
    ref, cand = _pair(reference_source, max_experiences=12, novelty_window=4)
    try:
        for world in (ref, cand):
            world.clock.step = 1e-3
        stream = make_stream(99, "mid", 120)
        for step, op in enumerate(stream):
            if op["op"] == "persist":
                continue
            peers = {"reference": ref, "candidate": cand}
            _same(ref, cand, apply_op(ref, op, peers), apply_op(cand, op, peers), f"warm {step}")
            if step == 60:
                saved = {"reference": _save(ref), "candidate": _save(cand)}
                assert snapshot(ref, saved["reference"]) == snapshot(cand, saved["candidate"])
                # Reference save into both versions.
                _load(ref, saved["reference"], fresh=True, legacy=False)
                _load(cand, saved["reference"], fresh=True, legacy=False)
                _same(ref, cand, None, None, "after reference handoff")
            if step == 100:
                saved = {"reference": _save(ref), "candidate": _save(cand)}
                # Candidate save into both versions: the double handoff.
                _load(ref, saved["candidate"], fresh=True, legacy=False)
                _load(cand, saved["candidate"], fresh=True, legacy=False)
                _same(ref, cand, None, None, "after candidate handoff")
    finally:
        ref.close()
        cand.close()


def test_capacity_store_stamps_an_unstamped_trace_first(reference_source):
    """The first sync inside a capacity store must stamp a trace left unstamped.

    Nothing else in store stamps an aligned trace, so skipping that walk would
    score novelty and the victim on a stale mask.
    """
    ref, cand = _pair(reference_source, max_experiences=5, novelty_window=3)
    try:
        for index in range(5):
            _both(ref, cand, f"fill {index}",
                  lambda w, i=index: w.hip.store(w.path([f"ctx:{i % 2}", "action:go"])))

        def unstamp(w):
            sig = w.hip.signatures[3]  # inside the novelty window
            sig.feature_set = {"ctx:fresh", "action:go"}
            sig._mask_ready = False

        _both(ref, cand, "unstamp", unstamp)
        _both(ref, cand, "store at capacity", lambda w: w.hip.store(w.path(["ctx:fresh", "action:stop"])))
        assert all(sig._mask_ready for sig in cand.hip.signatures)
    finally:
        ref.close()
        cand.close()


def _zero_bit_tables(world):
    """Map every known feature and token to bit 0 through import, then restamp.

    Only a malformed imported table can do this. It makes the both-masks-zero
    Jaccard (1.0) reachable in activate, for features and for tokens.
    """
    hip = world.hip
    data = hip.export_persistent_state()
    data["feature_bits"] = {key: 0 for key in data["feature_bits"]}
    data["token_bits"] = {key: 0 for key in data["token_bits"]}
    hip.import_persistent_state(data)
    for sig in hip.signatures:
        hip._stamp_signature(sig)


def test_zero_query_mask_uses_both_empty_jaccard(reference_source):
    ref, cand = _pair(reference_source, max_experiences=10, novelty_window=3)
    try:
        for index in range(6):
            tokens = [] if index % 3 == 0 else [f"ctx:{index}", "need:food"]
            _both(ref, cand, f"store {index}", lambda w, t=tokens: w.hip.store(w.path(t)))
        _both(ref, cand, "zero bit tables", _zero_bit_tables)
        for threshold in (0.2, 0.0, 1.0):
            def query(w, t=threshold):
                w.hip.activation_similarity_threshold = t
                return w.hip.activate(["ctx:1", "need:food"])
            _both(ref, cand, f"activate at {threshold}", query)
        assert cand.hip.signatures[1]._fs_val == 1.0
    finally:
        ref.close()
        cand.close()


MAIN_ERA_TRACE_FIELDS = (
    "feature_set", "drive_vector", "context_vector", "timestamp", "context_tokens",
    "activation_weight", "repetition_count", "reward_signal", "source_experience", "last_decay_ts",
)


def _legacy_import(world):
    """Reload the store as main-era payloads: traces without scan caches, no bit tables.

    SignatureTrace.__setstate__ accepts such payloads and leaves every mask
    unstamped (``_mask_ready`` False). import_persistent_state accepts the
    missing tables and novelty ids.
    """
    cls = world.hip_mod.SignatureTrace
    data = world.hip.export_persistent_state()
    legacy = []
    for sig in data["signatures"]:
        trace = cls.__new__(cls)
        trace.__setstate__({name: getattr(sig, name) for name in MAIN_ERA_TRACE_FIELDS})
        legacy.append(trace)
    data["signatures"] = legacy
    for key in ("feature_bits", "token_bits", "nov_ids", "nov_valid"):
        data.pop(key)
    world.hip.import_persistent_state(data)


def test_capacity_store_stamps_legacy_traces_first(reference_source):
    """Supported legacy state: unstamped traces, then a store at capacity with no recall first."""
    ref, cand = _pair(reference_source, max_experiences=6, novelty_window=3)
    try:
        for index in range(6):
            _both(ref, cand, f"fill {index}",
                  lambda w, i=index: w.hip.store(w.path([f"ctx:{i % 3}", "need:food", "action:go"])))
        _both(ref, cand, "legacy import", _legacy_import)
        assert not any(sig._mask_ready for sig in cand.hip.signatures)
        _both(ref, cand, "store at capacity", lambda w: w.hip.store(w.path(["ctx:1", "need:food", "action:stop"])))
        _both(ref, cand, "next store", lambda w: w.hip.store(w.path(["ctx:2", "action:go"])))
        assert all(sig._mask_ready for sig in cand.hip.signatures)
    finally:
        ref.close()
        cand.close()
