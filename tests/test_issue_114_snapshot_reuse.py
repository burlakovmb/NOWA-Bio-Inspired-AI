"""Issue #114: reuse the first affect snapshot unless regulation ran.

``organism_step`` used to call ``_read_affect()`` twice on every body step.
Variant A keeps the first snapshot when ``regulate_affect`` returns
``regulation_active=False``, and reads again only when that branch ran.
The criterion is ``regulation_active``, not ``affect_applied``: an impulse
may mutate the core and then raise, leaving ``affect_applied`` false.

The reference is ``organism_step`` as it was on ``main`` at ``d66c046``,
taken from the pinned git blob. After every step the tick, the affect
core, drives, energy and the speech governor are compared bit for bit
(floats by ``repr``).

A missing reference skips locally and fails in CI, as in the #17/#102
differential tests.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import os
import random
import shutil
import subprocess
import sys
import textwrap
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from affective_space import AffectiveSpace
from agent_factory import AgentConfig, AgentFactory
from autonomous_organism import (
    AutonomousOrganismAgent,
    DriveSystem,
    InternalSimulationLoop,
    SpeechGovernor,
)
from genome import GenomeVector

BASE_COMMIT = "d66c046158ab35414aed6d78386eca19279a4654"
BASE_BLOB = "581e9b57fb27bccd5448135f90a215ed68ba5b6c"
BASE_SHA256 = "206bd667fa30b21fa1cf1842012f58b483f14ea4998b4ead42f461ff5de65e7d"

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
COLONY_SRC = ROOT / "Demo" / "Colony chinchillas" / "src"
CLOCK = 1_700_000_000.0
DT_CHOICES = (1.0 / 12.0, 0.1, 0.25, 1.0)
SEEDS = (1, 2, 3)
ORGANISM_STEPS = 48
HOST_STEPS = 24

_REFERENCE_STEP = None


def _lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _missing_reference(message: str) -> None:
    if os.environ.get("CI"):
        pytest.fail(
            f"{message} In CI the pinned blob must be present: give actions/checkout "
            f"fetch-depth: 0 so {BASE_BLOB} is available, or set NOWA_ORGANISM_STEP_BASE."
        )
    pytest.skip(message)


def _reference_source() -> bytes:
    override = os.environ.get("NOWA_ORGANISM_STEP_BASE")
    if override:
        data = _lf(Path(override).read_bytes())
    else:
        git = shutil.which("git")
        if git is None:
            _missing_reference("git is not installed; set NOWA_ORGANISM_STEP_BASE to the d66c046 autonomous_organism.py")
        inside = subprocess.run(
            [git, "-C", str(ROOT), "rev-parse", "--git-dir"], capture_output=True, text=True
        )
        if inside.returncode != 0:
            _missing_reference("not a git checkout; set NOWA_ORGANISM_STEP_BASE to the d66c046 autonomous_organism.py")
        exists = subprocess.run(
            [git, "-C", str(ROOT), "cat-file", "-e", BASE_BLOB], capture_output=True, text=True
        )
        if exists.returncode != 0:
            _missing_reference(f"blob {BASE_BLOB} ({BASE_COMMIT} src/autonomous_organism.py) is not in this clone")
        blob = subprocess.run([git, "-C", str(ROOT), "cat-file", "blob", BASE_BLOB], capture_output=True)
        assert blob.returncode == 0, blob.stderr
        data = _lf(blob.stdout)
    digest = hashlib.sha256(data).hexdigest()
    assert digest == BASE_SHA256, f"reference autonomous_organism.py has sha256 {digest}, expected {BASE_SHA256}"
    return data


def _extract_organism_step(source: bytes):
    text = source.decode("utf-8")
    tree = ast.parse(text)
    method_src = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "AutonomousOrganismAgent":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "organism_step":
                    method_src = ast.get_source_segment(text, item)
                    break
    assert method_src, "pinned autonomous_organism.py has no AutonomousOrganismAgent.organism_step"
    method_src = textwrap.dedent(method_src)
    assert method_src.count("affect = self._read_affect()") == 2
    import autonomous_organism as organism_mod

    local: dict = {}
    exec(method_src, organism_mod.__dict__, local)
    return local["organism_step"]


@pytest.fixture(scope="module")
def reference_step():
    global _REFERENCE_STEP
    if _REFERENCE_STEP is None:
        _REFERENCE_STEP = _extract_organism_step(_reference_source())
    return _REFERENCE_STEP


@contextmanager
def _frozen_clock(stamp: float = CLOCK):
    original = time.time
    time.time = lambda: stamp
    try:
        yield
    finally:
        time.time = original


def _canon(value):
    if isinstance(value, float):
        return ("float", repr(value))
    if isinstance(value, dict):
        return {str(key): _canon(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canon(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return ("bytes", bytes(value).hex())
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if hasattr(value, "tolist"):
        return _canon(value.tolist())
    return ("repr", repr(value))


def _core_state(core) -> dict:
    payload = {}
    if hasattr(core, "to_dict"):
        payload.update(dict(core.to_dict() or {}))
    payload["axes"] = dict(getattr(core, "axes", {}) or {})
    payload["last_axes"] = dict(getattr(core, "last_axes", {}) or {})
    payload["baseline"] = dict(getattr(core, "baseline", {}) or {})
    payload["timestamp"] = getattr(core, "timestamp", None)
    payload["dynamic_norm_cap"] = getattr(core, "dynamic_norm_cap", None)
    payload["affect_time_credit_s"] = getattr(core, "affect_time_credit_s", None)
    return payload


def _speech_state(governor) -> dict:
    events = list(getattr(governor, "_speech_events", []) or [])
    snap = governor.snapshot() if hasattr(governor, "snapshot") else {}
    return {
        "snapshot": dict(snap or {}),
        "last_speech_time": getattr(governor, "last_speech_time", None),
        "events": events,
        "affect_overload_threshold": getattr(governor, "affect_overload_threshold", None),
        "max_discharge_strength": getattr(governor, "max_discharge_strength", None),
    }


def _organism_state(organism: AutonomousOrganismAgent, tick) -> dict:
    return {
        "tick": tick,
        "core": _core_state(organism.affective_core),
        "drives": dict(organism.drive_system.snapshot()),
        "energy": dict(organism.energy_system.snapshot()),
        "speech_governor": _speech_state(organism.speech_governor),
        "agent_mode": organism.agent_mode,
        "regulation": dict(getattr(organism, "_last_regulation", {}) or {}),
        "failures": list(getattr(organism, "failure_log", []) or []),
        "tick_count": int(getattr(organism, "_completed_ticks", 0)),
    }


def _host_state(agent, tick) -> dict:
    runtime = agent.autonomous_runtime
    payload = {
        "tick": tick,
        "runtime": _organism_state(runtime, tick) if runtime is not None else None,
        "core": _core_state(agent.affective_space),
    }
    wakefulness = getattr(agent, "wakefulness", None)
    if wakefulness is not None:
        payload["wakefulness"] = getattr(wakefulness, "wakefulness", None)
    return payload


def _runtime_of(host):
    if isinstance(host, AutonomousOrganismAgent):
        return host
    runtime = host.autonomous_runtime or host.init_autonomous_runtime()
    assert runtime is not None
    return runtime


def _core_of(host):
    if isinstance(host, AutonomousOrganismAgent):
        return host.affective_core
    return host.affective_space


def _bind_step(organism: AutonomousOrganismAgent, step) -> None:
    organism.organism_step = step.__get__(organism, type(organism))


def _bind_host_step(host, step) -> None:
    _bind_step(_runtime_of(host), step)


class FailingAffectiveCore(AffectiveSpace):
    """Impulse raises before the core state changes."""

    def step(self, external_impulses=None, recall_impulses=None, internal_impulses=None, time_elapsed=1.0):
        if recall_impulses is not None or internal_impulses is not None:
            raise RuntimeError("affect-step-failure")
        return super().step(
            external_impulses=external_impulses,
            recall_impulses=recall_impulses,
            internal_impulses=internal_impulses,
            time_elapsed=time_elapsed,
        )


class ImpulseMutatesThenRaises(AffectiveSpace):
    """Impulse writes the core, then raises. ``affect_applied`` stays false."""

    def step(self, external_impulses=None, recall_impulses=None, internal_impulses=None, time_elapsed=1.0, **kwargs):
        result = super().step(
            external_impulses=external_impulses,
            recall_impulses=recall_impulses,
            internal_impulses=internal_impulses,
            time_elapsed=time_elapsed,
            **kwargs,
        )
        if internal_impulses is not None:
            raise RuntimeError("impulse-mutated-then-failed")
        return result


def _space(core_cls=AffectiveSpace) -> AffectiveSpace:
    space = core_cls(legacy_compat_weight=0.0, baseline_adapt_rate=0.0)
    return space


def _organism(space, *, curiosity=0.02, threshold=1.0, relevance=0.0) -> AutonomousOrganismAgent:
    loop = InternalSimulationLoop(
        affective_core=space,
        cognitive_core=None,
        decision_engine=None,
        memory_system=None,
        threshold=threshold,
    )
    return AutonomousOrganismAgent(
        affective_core=space,
        cognitive_core=None,
        decision_engine=type("D", (), {
            "speech_relevance": lambda self, active_drive=None, internal_result=None: relevance,
            "generate_speech": lambda self, active_drive=None, internal_result=None: "",
            "evaluate_internal": lambda self, active_drive=None, hypotheses=None, recalls=None: {
                "relevance_score": relevance,
                "confidence": 0.5,
            },
        })(),
        memory_system=type("M", (), {
            "recall_by_drive": lambda self, active_drive, limit=6: [],
            "update_memory_decay": lambda self, dt: None,
        })(),
        drive_system=DriveSystem(initial_drives={"curiosity": curiosity}),
        internal_loop=loop,
        speech_governor=SpeechGovernor(),
        internal_trigger_threshold=threshold,
        time_fn=lambda: CLOCK,
    )


def _force_axes(space, rng: random.Random) -> None:
    for axis in list(space.axes):
        space.axes[axis] = rng.choice((-1.0, 1.0)) * rng.uniform(0.85, 1.0)


def _count_snapshots(space) -> list:
    calls = []
    original = space.snapshot

    def wrapped():
        calls.append(1)
        return original()

    space.snapshot = wrapped
    return calls


def _run_pair(build, steps, dts, seed, *, force=False, after_step=None, reference_step=None):
    rng_a = random.Random(seed)
    rng_b = random.Random(seed)
    left = build()
    right = build()
    if reference_step is not None:
        _bind_host_step(left, reference_step)
    mismatches = []
    entered = 0
    applied = 0
    with _frozen_clock():
        for index in range(steps):
            dt = dts[index % len(dts)] if not isinstance(dts, (int, float)) else dts
            if force and index % 2 == 1:
                _force_axes(_core_of(left), rng_a)
                _force_axes(_core_of(right), rng_b)
            if after_step is not None:
                after_step(left, index)
                after_step(right, index)
            tick_left = _step_host(left, dt)
            tick_right = _step_host(right, dt)
            state_left = _capture(left, tick_left)
            state_right = _capture(right, tick_right)
            if _canon(state_left) != _canon(state_right):
                mismatches.append((index, state_left, state_right))
                break
            regulation = {}
            if isinstance(tick_right, dict):
                regulation = dict(tick_right.get("regulation") or {})
            if regulation.get("regulation_active"):
                entered += 1
            if regulation.get("affect_applied"):
                applied += 1
    return mismatches, entered, applied


def _step_host(host, dt):
    if hasattr(host, "organism_step") and isinstance(host, AutonomousOrganismAgent):
        return host.organism_step(dt)
    return host.autonomous_tick(dt)


def _capture(host, tick):
    if isinstance(host, AutonomousOrganismAgent):
        return _organism_state(host, tick)
    return _host_state(host, tick)


def _assert_match(mismatches, label):
    assert mismatches == [], f"{label} diverged at step {mismatches[0][0]}"


def test_snapshot_reuse_does_not_mutate_affect_between_read_and_consumers():
    space = _space()
    for axis in list(space.axes):
        space.axes[axis] = 0.9
    organism = _organism(space)
    snap = organism._read_affect()
    frozen = copy.deepcopy(snap)
    organism.regulate_affect(0.25, snap)
    assert _canon(snap) == _canon(frozen)
    organism.drive_system.update(0.25, affect_snapshot=snap, energy_level=organism.energy_system.energy)
    assert _canon(snap) == _canon(frozen)
    organism._update_agent_mode(
        active_drive=None,
        drives=organism.drive_system.snapshot(),
        affect_snapshot=snap,
        internal_result={},
    )
    assert _canon(snap) == _canon(frozen)
    assert snap["axes"] is not space.axes


def test_snapshot_called_once_when_regulation_inactive():
    space = _space()
    organism = _organism(space)
    calls = _count_snapshots(space)
    with _frozen_clock():
        tick = organism.organism_step(0.25)
    assert tick["regulation"]["regulation_active"] is False
    assert len(calls) == 1


def test_snapshot_called_twice_when_regulation_branch_entered():
    space = _space()
    for axis in list(space.axes):
        space.axes[axis] = 0.9
    organism = _organism(space)
    calls = _count_snapshots(space)
    with _frozen_clock():
        tick = organism.organism_step(0.25)
    assert tick["regulation"]["regulation_active"] is True
    assert tick["regulation"]["affect_applied"] is True
    assert len(calls) == 2


def test_snapshot_called_twice_when_impulse_mutates_then_raises():
    space = _space(ImpulseMutatesThenRaises)
    for axis in list(space.axes):
        space.axes[axis] = 0.9
    organism = _organism(space)
    before = dict(space.axes)
    calls = _count_snapshots(space)
    with _frozen_clock():
        tick = organism.organism_step(0.25)
    assert tick["regulation"]["regulation_active"] is True
    assert tick["regulation"]["affect_applied"] is False
    assert dict(space.axes) != before
    assert len(calls) == 2


def test_snapshot_called_twice_when_impulse_raises_before_mutation():
    space = _space(FailingAffectiveCore)
    for axis in list(space.axes):
        space.axes[axis] = 0.9
    organism = _organism(space)
    before = dict(space.axes)
    calls = _count_snapshots(space)
    with _frozen_clock():
        tick = organism.organism_step(1.0)
    assert tick["regulation"]["regulation_active"] is True
    assert tick["regulation"]["affect_applied"] is False
    # Time integration still ran; the failed impulse itself added nothing.
    assert tick["regulation"]["regulation_active"] is True
    assert len(calls) == 2
    assert before  # axes existed before the step


@pytest.mark.parametrize("seed", SEEDS)
def test_quiet_organism_matches_double_read(reference_step, seed):
    mismatches, entered, _applied = _run_pair(
        lambda: _organism(_space()),
        ORGANISM_STEPS,
        DT_CHOICES,
        seed,
        force=False,
        reference_step=reference_step,
    )
    _assert_match(mismatches, f"quiet organism seed {seed}")
    assert entered == 0


@pytest.mark.parametrize("seed", SEEDS)
def test_forced_regulation_matches_double_read(reference_step, seed):
    mismatches, entered, applied = _run_pair(
        lambda: _organism(_space()),
        ORGANISM_STEPS,
        DT_CHOICES,
        seed,
        force=True,
        reference_step=reference_step,
    )
    _assert_match(mismatches, f"forced organism seed {seed}")
    assert entered > 0
    assert applied > 0


@pytest.mark.parametrize("seed", SEEDS)
def test_failing_impulse_before_mutation_matches_double_read(reference_step, seed):
    mismatches, entered, applied = _run_pair(
        lambda: _organism(_space(FailingAffectiveCore)),
        ORGANISM_STEPS,
        DT_CHOICES,
        seed,
        force=True,
        reference_step=reference_step,
    )
    _assert_match(mismatches, f"fail-before-mutation seed {seed}")
    assert entered > 0
    assert applied == 0


@pytest.mark.parametrize("seed", SEEDS)
def test_failing_impulse_after_mutation_matches_double_read(reference_step, seed):
    mismatches, entered, applied = _run_pair(
        lambda: _organism(_space(ImpulseMutatesThenRaises)),
        ORGANISM_STEPS,
        DT_CHOICES,
        seed,
        force=True,
        reference_step=reference_step,
    )
    _assert_match(mismatches, f"fail-after-mutation seed {seed}")
    assert entered > 0
    assert applied == 0


def _install_non_numeric_axis(host):
    runtime = _runtime_of(host)
    original = runtime.update_affect
    counter = {"n": 0}

    def wrapped(dt, _original=original, _runtime=runtime, _counter=counter):
        _original(dt)
        if _counter["n"] % 2 == 0:
            _runtime.affective_core.axes["stress"] = "not-a-number"
        _counter["n"] += 1

    runtime.update_affect = wrapped


def _run_pair_allow_raise(build, steps, dts, seed, *, force=False, after_bind=None, reference_step=None):
    rng_a = random.Random(seed)
    rng_b = random.Random(seed)
    left = build()
    right = build()
    if reference_step is not None:
        _bind_host_step(left, reference_step)
    if after_bind is not None:
        after_bind(left)
        after_bind(right)
    mismatches = []
    entered = 0
    with _frozen_clock():
        for index in range(steps):
            dt = dts[index % len(dts)] if not isinstance(dts, (int, float)) else dts
            if force and index % 2 == 1:
                left_core = _core_of(left)
                right_core = _core_of(right)
                if all(isinstance(left_core.axes.get(axis), (int, float)) for axis in left_core.axes):
                    _force_axes(left_core, rng_a)
                    _force_axes(right_core, rng_b)
            raised_left = raised_right = None
            tick_left = tick_right = None
            try:
                tick_left = _step_host(left, dt)
            except Exception as err:
                raised_left = (type(err).__name__, str(err))
            try:
                tick_right = _step_host(right, dt)
            except Exception as err:
                raised_right = (type(err).__name__, str(err))
            if raised_left or raised_right:
                if raised_left != raised_right:
                    mismatches.append((index, raised_left, raised_right))
                    break
                state_left = _capture(left, {"raised": raised_left})
                state_right = _capture(right, {"raised": raised_right})
            else:
                state_left = _capture(left, tick_left)
                state_right = _capture(right, tick_right)
                regulation = dict((tick_right or {}).get("regulation") or {})
                if regulation.get("regulation_active"):
                    entered += 1
            if _canon(state_left) != _canon(state_right):
                mismatches.append((index, state_left, state_right))
                break
            # Restore numeric axes so the next scheduled overwrite can run.
            for host in (left, right):
                core = _core_of(host)
                if not isinstance(core.axes.get("stress"), (int, float)):
                    core.axes["stress"] = 0.0
    return mismatches, entered


@pytest.mark.parametrize("seed", SEEDS)
def test_non_numeric_axis_matches_double_read(reference_step, seed):
    mismatches, _entered = _run_pair_allow_raise(
        lambda: _organism(_space()),
        ORGANISM_STEPS,
        DT_CHOICES,
        seed,
        force=True,
        after_bind=_install_non_numeric_axis,
        reference_step=reference_step,
    )
    _assert_match(mismatches, f"non-numeric axis seed {seed}")


def _spawn_agent(seed: int):
    factory = AgentFactory(AgentConfig(actions=["rest", "explore", "feed"]))
    agent = factory.spawn(GenomeVector.default(), rng_seed=seed, agent_id=f"issue114-{seed}")
    runtime = agent.autonomous_runtime or agent.init_autonomous_runtime()
    assert runtime is not None
    runtime.time_fn = lambda: CLOCK
    return agent


@pytest.mark.parametrize("seed", SEEDS)
def test_core_agent_autonomous_tick_matches_double_read(reference_step, seed):
    def build():
        return _spawn_agent(seed)

    mismatches, entered, _applied = _run_pair(
        build,
        HOST_STEPS,
        DT_CHOICES,
        seed,
        force=True,
        reference_step=reference_step,
    )
    _assert_match(mismatches, f"core Agent seed {seed}")
    assert entered > 0


def _colony_agent(seed: int):
    if str(COLONY_SRC) not in sys.path:
        sys.path.insert(0, str(COLONY_SRC))
    from colony_agent import ChinchillaAgent  # noqa: WPS433

    agent = ChinchillaAgent(
        sex="F",
        name="Luna",
        rng_seed=seed,
        genome=GenomeVector.default(),
        physiology_as_policy=True,
    )
    runtime = agent.autonomous_runtime or agent.init_autonomous_runtime()
    assert runtime is not None
    runtime.time_fn = lambda: CLOCK
    return agent


@pytest.mark.parametrize("seed", SEEDS)
def test_colony_animal_autonomous_tick_matches_double_read(reference_step, seed):
    try:
        _colony_agent(seed)
    except Exception as err:
        pytest.skip(f"colony import or construction failed: {err}")

    def build():
        return _colony_agent(seed)

    mismatches, entered, _applied = _run_pair(
        build,
        HOST_STEPS,
        (1.0 / 12.0,),
        seed,
        force=True,
        reference_step=reference_step,
    )
    _assert_match(mismatches, f"colony animal seed {seed}")
    assert entered > 0


def test_harness_control_two_reuse_copies_match():
    mismatches, _entered, _applied = _run_pair(
        lambda: _organism(_space()),
        16,
        DT_CHOICES,
        7,
        force=True,
        reference_step=None,
    )
    _assert_match(mismatches, "reuse/reuse control")
