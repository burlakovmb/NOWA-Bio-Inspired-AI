"""Regression tests for Issue #85: periodic sleep choice margin and waking NO_ACTION freeze."""

from __future__ import annotations

import random
from unittest.mock import patch

import pytest

from agent_factory import AgentConfig, AgentFactory
from basal_ganglia import BasalGangliaGate, NO_ACTION
from cortex import CorticalPattern
from genome import GenomeVector
from learning_guard import stable_fingerprint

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


def test_punished_episodes_do_not_form_excitatory_cortical_patterns():
    """Negative-reward episodes still update Q/NoGo in sleep but are not stored as positive cortex patterns."""
    clock = [1_000_000.0]
    with patch("time.time", side_effect=lambda: clock[0]):
        agent = _spawn_bench_agent(1)
        danger_ctx = ["threat:near", "food:near", "energy:high", "light:day"]
        bad_sig = tuple(danger_ctx + ["action:forage"])
        # Pre-seed an old excitatory pattern for the same signature to ensure punishment weakens it.
        seeded = agent.cortex.store_pattern(bad_sig, source_experiences=1)
        assert isinstance(seeded, CorticalPattern)
        initial_strength = float(seeded.strength)

        for _ in range(6):
            clock[0] += 1.5
            agent.commit_executed_transition(
                "forage",
                reward=-0.5,
                context_events=danger_ctx,
                decided_action="forage",
                terminal=True,
                dt=1.5,
            )
        for _ in range(6):
            clock[0] += 1.5
            agent.commit_executed_transition(
                "evade_1",
                reward=0.5,
                context_events=danger_ctx,
                decided_action="evade_1",
                terminal=True,
                dt=1.5,
            )

        agent.sleep_manager.decay_rate_sleep = 0.0
        agent.sleep(cycles=2, sleep_duration_seconds=300.0)

        active = agent.cortex.activate(danger_ctx)
        good_sigs = [p for p in active if "action:evade_1" in p.signature]
        bad_sigs = [p for p in active if "action:forage" in p.signature]
        assert good_sigs, "Rewarded evade_1 episodes must consolidate into cortex"
        assert all(float(p.strength) < initial_strength for p in bad_sigs)
        assert agent.bg_action_channels["forage"].nogo_weight > 0.5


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
