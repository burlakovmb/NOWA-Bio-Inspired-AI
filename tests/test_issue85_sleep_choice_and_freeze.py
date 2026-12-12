"""Regression tests for Issue #85: periodic sleep choice margin and waking NO_ACTION freeze."""

from __future__ import annotations

import random
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from agent_factory import AgentConfig, AgentFactory
from basal_ganglia import BasalGangliaGate, NO_ACTION
from cortex import CorticalPattern
from epigenome import EpigenomeSnapshot
from genome import GenomeVector
from learning_guard import stable_fingerprint
from selector import ActionSelector

ACTIONS = ["evade_1", "evade_2", "forage", "idle_1", "idle_2", "idle_3", "idle_4"]
EVASIVE = {"evade_1", "evade_2"}


def _context_stream(seed: int, n_steps: int) -> list[list[str]]:
    rng = random.Random(seed * 10007 + 4242)
    out = []
    for _ in range(n_steps):
        threat = "threat:near" if rng.random() < 0.4 else "threat:none"
        food = "food:near" if rng.random() < 0.5 else "food:far"
        energy = "energy:mid" if rng.random() < 0.5 else "energy:high"
        out.append([threat, food, energy, "light:day"])
    return out


def _reward(ctx: list[str], executed: str) -> float:
    if "threat:near" in ctx:
        return 0.5 if executed in EVASIVE else -0.5
    return 0.25 if executed == "forage" else 0.0


def _spawn_bench_agent(seed: int):
    random.seed(seed)
    genome = GenomeVector.random(random.Random(seed))
    factory = AgentFactory(AgentConfig(actions=list(ACTIONS), hippocampus_capacity=128))
    agent = factory.spawn(genome=genome, rng=random.Random(seed + 999))
    agent._rng = random.Random(seed + 12345)
    agent.sleep_manager._rng = random.Random(seed + 54321)
    agent.plasticity.expected_wake_interval_s = 300.0
    agent.sleep_manager.replay_budget_per_sleep = 96
    agent.sleep_manager.edpc_sac_energy_budget = 96
    # Keep unit test fast while exercising the full memory/BG/sleep loop.
    agent.deliberative_planning_enabled = False
    agent.imagination_enabled = False
    return agent


def _run_contingency(agent, stream: list[list[str]], *, sleep_every: int | None, fake_now: list[float]):
    prev_pending = None
    last_executed = "forage"
    danger_total = 0
    danger_evade = 0
    danger_no_action = 0
    tail_start = max(0, len(stream) - 400)

    for idx, ctx in enumerate(stream):
        if prev_pending is not None:
            p_ctx, p_exec, p_rew, p_dec, p_ovr, p_src = prev_pending
            agent.commit_executed_transition(
                p_exec,
                reward=p_rew,
                context_events=p_ctx,
                decided_action=p_dec,
                overridden=p_ovr,
                override_source=p_src,
                novelty=0.0,
                conflict=0.0,
                intensity=1.0,
            )
            prev_pending = None

        fake_now[0] += 1.5
        decided = agent.step(
            context_events=ctx,
            dt=1.5,
            novelty=0.0,
            conflict=0.0,
            intensity=1.0,
            decision_only=True,
        )
        if decided == NO_ACTION:
            executed, ovr, src = last_executed, True, "host:default"
        else:
            executed, ovr, src = decided, False, None
            last_executed = executed

        prev_pending = (ctx, executed, _reward(ctx, executed), decided, ovr, src)

        if idx >= tail_start and "threat:near" in ctx:
            danger_total += 1
            if executed in EVASIVE:
                danger_evade += 1
            if decided == NO_ACTION:
                danger_no_action += 1

        if sleep_every is not None and (idx + 1) % sleep_every == 0:
            fake_now[0] += 300.0
            agent.advance_time(300.0)
            agent.sleep(cycles=3, sleep_duration_seconds=300.0)

    evade_rate = danger_evade / max(1, danger_total)
    na_rate = danger_no_action / max(1, danger_total)
    return evade_rate, na_rate


def test_periodic_sleep_preserves_learned_context_contingent_evasion():
    """Calm foraging habit consolidated in sleep must not bleed into threat:near."""
    stream = _context_stream(seed=0, n_steps=800)

    clock_sleep = [1_000_000.0]
    with patch("time.time", side_effect=lambda: clock_sleep[0]):
        slept = _spawn_bench_agent(0)
        evade_sleep, na_sleep = _run_contingency(slept, stream, sleep_every=200, fake_now=clock_sleep)

    # Channel habit_strength itself still consolidates in sleep (two-tier contract),
    # while context gating keeps calm foraging from hijacking danger decisions.
    assert slept.bg_action_channels["forage"].habit_strength > 0.5
    assert na_sleep == pytest.approx(0.0, abs=0.02)
    assert evade_sleep >= 0.90


def _commit_danger_outcomes(agent, clock: list[float], danger_ctx: list[str]) -> None:
    for action, reward in (("forage", -0.5), ("evade_1", 0.5)):
        for _ in range(6):
            clock[0] += 1.5
            agent.commit_executed_transition(
                action,
                reward=reward,
                context_events=danger_ctx,
                decided_action=action,
                terminal=True,
                dt=1.5,
            )


def _episodes_for(agent, action: str) -> list:
    return [exp for exp in agent.hippocampus.experiences if f"action:{action}" in exp.path.signature()]


def test_punished_episodes_are_stored_in_cortex_with_negative_valence():
    """A bad outcome is remembered in cortex with a negative sign, kept across sleeps, and not forgotten sooner."""
    clock = [1_000_000.0]
    with patch("time.time", side_effect=lambda: clock[0]):
        agent = _spawn_bench_agent(1)
        danger_ctx = ["threat:near", "food:near", "energy:high", "light:day"]
        _commit_danger_outcomes(agent, clock, danger_ctx)

        agent.sleep_manager.decay_rate_sleep = 0.0
        agent.sleep(cycles=2, sleep_duration_seconds=300.0)

        active = agent.cortex.activate(danger_ctx)
        good = [p for p in active if "action:evade_1" in p.signature]
        bad = [p for p in active if "action:forage" in p.signature]
        assert good, "Rewarded evade_1 episodes must consolidate into cortex"
        assert bad, "Punished forage episodes must consolidate into cortex, not be dropped"
        assert all(p.valence > 0.0 for p in good)
        assert all(p.valence < 0.0 for p in bad)
        # Not weakened by the punishment: at least the strength of a fresh trace (issue #112 starts it below 1.0).
        assert all(float(p.strength) >= agent.cortex.initial_strength for p in bad)
        # Offline replay still trains Go/NoGo from the punished episodes.
        assert agent.bg_action_channels["forage"].nogo_weight > 0.5

        # Punishment does not make an episode easier to forget: it gets the same
        # consolidation stability as a comparable rewarded one.
        punished = _episodes_for(agent, "forage")
        rewarded = _episodes_for(agent, "evade_1")
        assert len(punished) == len(rewarded) > 0
        assert min(exp.stability for exp in punished) == pytest.approx(
            min(exp.stability for exp in rewarded)
        )

        bad_ids = {id(p) for p in bad}
        negative_before = {id(p): p.negative_mass for p in bad}
        for _ in range(2):
            clock[0] += 3600.0
            agent.advance_time(3600.0)
            agent.sleep(cycles=2, sleep_duration_seconds=300.0)

        kept = [p for p in agent.cortex.patterns if id(p) in bad_ids]
        assert len(kept) == len(bad_ids), "A negative pattern must stay in cortex after later sleeps"
        assert all(p.valence < 0.0 for p in kept)
        assert all(p.negative_mass >= negative_before[id(p)] for p in kept)
        assert len(_episodes_for(agent, "forage")) == len(_episodes_for(agent, "evade_1"))


def test_signed_cortical_pressure_inhibits_the_action_of_a_negative_pattern():
    """+0.3 * strength * valence: a stored bad outcome pushes its action down, later good evidence only shifts it."""
    selector = ActionSelector(ACTIONS)
    bad = CorticalPattern(("threat:near", "action:forage"), source_experiences=4, positive_mass=0.0, negative_mass=4.0)
    good = CorticalPattern(("threat:near", "action:evade_1"), source_experiences=4)
    pressures = selector.compute_pressures([], [bad, good])
    assert bad.valence == pytest.approx(-1.0)
    assert good.valence == pytest.approx(1.0)
    assert pressures["forage"] < 0.0 < pressures["evade_1"]

    # A later good outcome moves the balance but keeps the negative evidence.
    bad.add_evidence(positive=2.0)
    assert bad.negative_mass == pytest.approx(4.0)
    assert bad.valence == pytest.approx((2.0 - 4.0) / 6.0)


def test_cortical_pattern_without_a_sign_reads_as_an_endorsement():
    """Old saves and old genome records have no masses: valence +1, behaviour unchanged."""
    legacy = CorticalPattern.__new__(CorticalPattern)
    # Same restore path as state_codec: only the stored attributes are set.
    for key, value in {
        "signature": ("threat:none", "action:forage"),
        "strength": 1.0,
        "created_at": 0.0,
        "last_activated": 0.0,
        "source_experiences": 3,
        "activation_count": 0,
    }.items():
        setattr(legacy, key, value)
    assert legacy.valence == pytest.approx(1.0)
    pressures = ActionSelector(ACTIONS).compute_pressures([], [legacy])
    assert pressures["forage"] > 0.0

    old_record = {"patterns": [{"context_signature": "threat:none", "action": "forage", "strength": 0.8, "reinforcement_count": 3}]}
    restored = EpigenomeSnapshot.from_dict(old_record).patterns[0]
    # Issue #112: the positive mass of a record without masses is its episode count, at least 1.
    assert (restored.positive_mass, restored.negative_mass) == (3.0, 0.0)

    factory = AgentFactory(AgentConfig(actions=list(ACTIONS)))
    cortex = SimpleNamespace(patterns=[])
    factory._apply_cortex_patterns(cortex, old_record["patterns"])
    assert cortex.patterns[0].valence == pytest.approx(1.0)


def test_negative_cortical_pattern_keeps_its_sign_through_genome_transfer_and_inheritance():
    """An inherited bad pattern must not turn into an endorsement of the bad action."""
    factory = AgentFactory(AgentConfig(actions=list(ACTIONS)))
    parent = factory.spawn(genome=GenomeVector.random(random.Random(3)), rng=random.Random(3))
    parent.cortex.patterns = [
        CorticalPattern(("threat:near", "action:forage"), source_experiences=5, positive_mass=1.0, negative_mass=4.0)
    ]

    snapshot = factory.extract_epigenome(parent)
    assert len(snapshot.patterns) == 1
    assert snapshot.patterns[0].negative_mass == pytest.approx(4.0)

    stored = EpigenomeSnapshot.from_dict(snapshot.to_dict())
    blended = stored.blend(EpigenomeSnapshot.empty())
    assert blended.validate() == []

    child = factory.spawn(
        genome=GenomeVector.random(random.Random(4)),
        epigenome=blended,
        epigenome_noise=0.0,
        rng=random.Random(4),
    )
    inherited = [p for p in child.cortex.patterns if "action:forage" in p.signature]
    assert len(inherited) == 1
    assert inherited[0].valence == pytest.approx((1.0 - 4.0) / 5.0)
    assert ActionSelector(ACTIONS).compute_pressures([], inherited)["forage"] < 0.0


def test_negative_pressure_suppresses_context_free_bg_habit_term():
    """Motor habit dominates under weak non-negative pressure, not under active negative inhibition."""
    bg = BasalGangliaGate()
    weak_pos = bg.process(
        pressure_vector={"habitual": 0.01, "other": 0.02},
        dopamine_level=0.1,
        cortisol_level=0.1,
        norepinephrine_level=0.1,
        habit_strengths={"habitual": 1.0, "other": 0.0},
        aversive_signal=0.0,
    )
    assert weak_pos["habitual"] > weak_pos["other"]

    inhibited = bg.process(
        pressure_vector={"habitual": -0.15, "evasive": 0.20},
        dopamine_level=0.1,
        cortisol_level=0.1,
        norepinephrine_level=0.1,
        habit_strengths={"habitual": 1.0, "evasive": 0.0},
        aversive_signal=0.2,
    )
    assert inhibited["habitual"] == pytest.approx(0.0)
    assert inhibited["evasive"] > 0.0


def test_high_stress_retention_genome_does_not_freeze_in_no_action_without_sleep():
    """Seed 26 (high af_decay_stress) learns without collapsing into 100% NO_ACTION while keeping stable tier untouched."""
    stream = _context_stream(seed=26, n_steps=800)
    clock = [1_000_000.0]
    with patch("time.time", side_effect=lambda: clock[0]):
        agent = _spawn_bench_agent(26)
        before = stable_fingerprint(agent)
        evade_rate, na_rate = _run_contingency(agent, stream, sleep_every=None, fake_now=clock)
        assert stable_fingerprint(agent) == before

    assert na_rate < 0.05
    assert evade_rate >= 0.90
