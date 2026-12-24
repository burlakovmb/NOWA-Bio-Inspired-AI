#!/usr/bin/env python3
"""Achieved colony speed at 1x and 10x.

Drives the same catch-up as the pygame frame loop: wall time accumulates,
each simulation tick is ``sim_step * speed``, and a slow tick may widen
``sim_step`` up to 0.25s. The reported multiplier is simulated seconds
divided by wall seconds, which is what the HUD calls "actual x".

Warm-up advances the colony until the largest hippocampus is at capacity
or the warmup wall budget runs out. After the action hold (#100) the
default 60 s budget usually ends before any hippocampus is full, so the
bench prints the fill (min / median / max of capacity) next to the rate.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

# The bench paints through SDL's dummy driver: same blit path, no window.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

DEMO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(DEMO_SRC) not in sys.path:
    sys.path.insert(0, str(DEMO_SRC))

from colony_gui.app import (  # noqa: E402
    SIM_ACCUMULATOR_MAX_STEPS,
    SIM_FRAME_DT_CAP_S,
    SIM_MAX_CATCHUP_STEPS,
    _adaptive_sim_step_s,
    _apply_sim_load_adaptation,
    build_demo_runner,
    run_pygame_demo,
)
from colony_gui.colony_gui import ColonyGUI  # noqa: E402


def _memory_sizes(runner) -> list[int]:
    return [len(agent.hippocampus.experiences) for agent in runner.agents]


def _memory_size(runner) -> int:
    sizes = _memory_sizes(runner)
    return max(sizes) if sizes else 0


def _capacity(runner) -> int:
    if not runner.agents:
        return 0
    return max(int(agent.hippocampus.max_experiences) for agent in runner.agents)


def memory_fill_stats(runner) -> dict[str, float]:
    """Min / median / max hippocampus fill and the colony capacity."""
    sizes = _memory_sizes(runner)
    capacity = _capacity(runner)
    if not sizes:
        return {
            "min": 0.0,
            "median": 0.0,
            "max": 0.0,
            "capacity": float(capacity),
        }
    return {
        "min": float(min(sizes)),
        "median": float(statistics.median(sizes)),
        "max": float(max(sizes)),
        "capacity": float(capacity),
    }


def _colony_snapshot(runner) -> dict[str, float]:
    fill = memory_fill_stats(runner)
    return {
        "agents": float(len(runner.agents)),
        "memory": fill["max"],
        "memory_min": fill["min"],
        "memory_median": fill["median"],
        "memory_max": fill["max"],
        "capacity": fill["capacity"],
        "sim_s": float(getattr(runner, "sim_time", 0.0)),
    }


def warm_until_full(
    runner,
    wall_budget_s: float,
    warmup_sim_min: float | None = None,
) -> dict[str, float | int | str | bool]:
    """Advance with ``tick(2.5)`` until the largest hippocampus is full.

    Stops when that maximum reaches capacity, or when ``wall_budget_s``
    elapses. ``warmup_sim_min`` instead warms until that many simulated
    minutes, still using the wall budget as a fuse.
    """
    agents_start = len(runner.agents)
    births_start = int(getattr(runner, "total_births", 0))
    deaths_start = int(getattr(runner, "total_deaths", 0))
    deadline = time.perf_counter() + max(0.0, wall_budget_s)
    target_sim_s = None if warmup_sim_min is None else max(0.0, float(warmup_sim_min)) * 60.0
    stop = "budget"
    fuse = False
    while True:
        if target_sim_s is None and _memory_size(runner) >= _capacity(runner) and runner.agents:
            stop = "full"
            break
        if target_sim_s is not None and float(runner.sim_time) >= target_sim_s:
            stop = "sim"
            break
        if time.perf_counter() >= deadline:
            stop = "budget"
            fuse = target_sim_s is not None
            break
        runner.tick(2.5)
    fill = memory_fill_stats(runner)
    return {
        "sim_s": float(runner.sim_time),
        "agents_start": int(agents_start),
        "agents_end": int(len(runner.agents)),
        "births": int(getattr(runner, "total_births", 0)) - births_start,
        "deaths": int(getattr(runner, "total_deaths", 0)) - deaths_start,
        "memory_min": fill["min"],
        "memory_median": fill["median"],
        "memory_max": fill["max"],
        "capacity": fill["capacity"],
        "stop": stop,
        "wall_fuse": fuse,
    }


def measure(
    runner,
    speed: float,
    wall_s: float,
    max_ticks: int | None = None,
) -> dict[str, float]:
    """Run the GUI catch-up for ``wall_s`` seconds, or for ``max_ticks`` ticks."""
    gui = ColonyGUI(runner)
    gui.speed = float(speed)
    gui._update_snapshot()
    accumulator = 0.0
    cost_ema = 0.0
    sim_start = float(runner.sim_time)
    wall_start = time.perf_counter()
    deadline = wall_start + max(0.05, wall_s)
    previous = wall_start
    frames = 0
    ticks = 0
    tick_limit = None if max_ticks is None else max(0, int(max_ticks))
    while True:
        now = time.perf_counter()
        if tick_limit is not None:
            if ticks >= tick_limit:
                break
        elif now >= deadline:
            break
        raw_frame_dt = max(0.0, now - previous)
        previous = now
        frames += 1
        if raw_frame_dt <= 0.0 and tick_limit is None:
            continue
        if raw_frame_dt <= 0.0:
            raw_frame_dt = 1e-6
        sim_frame_dt = min(raw_frame_dt, SIM_FRAME_DT_CAP_S)
        sim_before = float(runner.sim_time)
        accumulator += sim_frame_dt
        if tick_limit is not None and accumulator < _adaptive_sim_step_s(len(runner.agents)):
            # A tiny first frame would otherwise wait for wall time to
            # accumulate a full step. Force one step so N ticks finish.
            accumulator = _apply_sim_load_adaptation(
                _adaptive_sim_step_s(len(runner.agents)),
                cost_ema,
            )
        step = _apply_sim_load_adaptation(
            _adaptive_sim_step_s(len(runner.agents)),
            cost_ema,
        )
        taken = 0
        while accumulator >= step and taken < SIM_MAX_CATCHUP_STEPS:
            if tick_limit is not None and ticks >= tick_limit:
                break
            started = time.perf_counter()
            gui._sim_tick(step)
            cost = time.perf_counter() - started
            cost_ema = cost if cost_ema <= 0.0 else (cost_ema * 0.9) + (cost * 0.1)
            accumulator -= step
            taken += 1
            ticks += 1
        if taken >= SIM_MAX_CATCHUP_STEPS:
            accumulator = min(accumulator, step)
        accumulator = min(accumulator, step * SIM_ACCUMULATOR_MAX_STEPS)
        gui.note_sim_pace(
            real_dt=raw_frame_dt,
            sim_advanced=float(runner.sim_time) - sim_before,
        )
        gui._update_snapshot()
    wall = time.perf_counter() - wall_start
    simulated = float(runner.sim_time) - sim_start
    snap = _colony_snapshot(runner)
    return {
        "speed": float(speed),
        "wall_s": wall,
        "sim_s": simulated,
        "achieved": (simulated / wall) if wall > 0.0 else 0.0,
        "hud": float(gui.achieved_speed_ratio) * float(speed),
        "frames": float(frames),
        "ticks": float(ticks),
        "memory": snap["memory"],
        "agents": snap["agents"],
        "memory_min": snap["memory_min"],
        "memory_median": snap["memory_median"],
        "memory_max": snap["memory_max"],
        "capacity": snap["capacity"],
    }


def measure_gui(runner, speed: float, wall_s: float) -> tuple[dict[str, float], dict[str, float]]:
    """Drive the real pygame loop, including the render cap, for ``wall_s``."""
    profile: dict[str, float] = {}
    sim_start = float(runner.sim_time)
    wall_start = time.perf_counter()
    run_pygame_demo(runner=runner, speed=float(speed), wall_s=wall_s, frame_profile=profile)
    wall = time.perf_counter() - wall_start
    simulated = float(runner.sim_time) - sim_start
    loop_wall = float(profile.get("loop_wall_s", 0.0))
    loop_sim = float(profile.get("sim_advanced_s", simulated))
    snap = _colony_snapshot(runner)
    row = {
        "speed": float(speed),
        "wall_s": wall,
        "sim_s": simulated,
        "achieved": (loop_sim / loop_wall) if loop_wall > 0.0 else 0.0,
        "hud": float(profile.get("hud", 0.0)),
        "frames": float(profile.get("paints", 0.0)),
        "ticks": 0.0,
        "memory": snap["memory"],
        "agents": snap["agents"],
        "memory_min": snap["memory_min"],
        "memory_median": snap["memory_median"],
        "memory_max": snap["memory_max"],
        "capacity": snap["capacity"],
    }
    return row, profile


def _fill_text(row: dict[str, float]) -> str:
    return (
        f"agents {int(row['agents'])}, "
        f"memory {int(row['memory_min'])}/{row['memory_median']:.0f}/{int(row['memory_max'])}"
        f"/{int(row['capacity'])}"
    )


def format_row(mode: str, row: dict[str, float], tick_budget: bool = False) -> str:
    fill = _fill_text(row)
    if tick_budget:
        return (
            f"{mode} {row['speed']:.0f}x: ticks {int(row['ticks'])} "
            f"wall {row['wall_s']:.2f}s sim {row['sim_s']:.1f}s "
            f"achieved {row['achieved']:.2f}x "
            f"(hud x{row['hud']:.2f}, frames {int(row['frames'])}, {fill})"
        )
    return (
        f"{mode} {row['speed']:.0f}x: achieved {row['achieved']:.2f}x "
        f"(sim {row['sim_s']:.1f}s / wall {row['wall_s']:.1f}s, "
        f"hud x{row['hud']:.2f}, ticks {int(row['ticks'])}, "
        f"frames {int(row['frames'])}, {fill})"
    )


def format_warmup(wall_s: float, report: dict[str, float | int | str | bool]) -> str:
    line = (
        f"warmup {wall_s:.1f}s sim={float(report['sim_s']):.0f}s "
        f"agents {int(report['agents_start'])}->{int(report['agents_end'])} "
        f"births={int(report['births'])} deaths={int(report['deaths'])} "
        f"memory {int(report['memory_min'])}/{float(report['memory_median']):.0f}/"
        f"{int(report['memory_max'])}/{int(report['capacity'])} "
        f"stop={report['stop']}"
    )
    if report.get("wall_fuse"):
        line += " (wall fuse: --warmup-sim-min was not reached)"
    return line


def format_profile(profile: dict[str, float]) -> str:
    """Percent of the paint loop. ``other`` is events plus the wait between steps."""
    wall = float(profile.get("loop_wall_s", 0.0))
    if wall <= 0.0:
        return "profile: no loop time"
    names = (
        ("sim", "sim_s"),
        ("snapshot", "snapshot_s"),
        ("background", "background_s"),
        ("agents", "agents_s"),
        ("labels", "labels_s"),
        ("stats", "stats_s"),
        ("panel", "panel_s"),
        ("flip", "flip_s"),
    )
    accounted = 0.0
    parts = []
    for label, key in names:
        value = float(profile.get(key, 0.0))
        accounted += value
        parts.append(f"{label} {100.0 * value / wall:.1f}%")
    other = max(0.0, wall - accounted)
    parts.append(f"other {100.0 * other / wall:.1f}%")
    paints = int(profile.get("paints", 0.0))
    return f"profile paints {paints}: " + ", ".join(parts)


def _json_ready(value):
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, float):
        return float(value)
    if isinstance(value, (int, str, bool)) or value is None:
        return value
    return value


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Colony achieved speed at 1x and 10x. "
            "--measure-ticks applies to the headless catch-up only; "
            "the pygame loop still uses --measure-wall."
        )
    )
    parser.add_argument("--agents", type=int, default=4)
    parser.add_argument("--measure-wall", type=float, default=8.0)
    parser.add_argument("--warmup-wall", type=float, default=60.0)
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Fix genomes and colony composition. Default keeps the unseeded demo colony.",
    )
    parser.add_argument(
        "--warmup-sim-min",
        type=float,
        default=None,
        help="Warm until this many simulated minutes. --warmup-wall remains a fuse.",
    )
    parser.add_argument(
        "--no-births",
        action="store_true",
        help="Hold the living count during warmup and measurement.",
    )
    parser.add_argument(
        "--measure-ticks",
        type=int,
        default=None,
        help="Headless measurement length in ticks instead of --measure-wall. GUI still uses the wall window.",
    )
    parser.add_argument(
        "--json",
        dest="json_path",
        default=None,
        help="Write the same fields as a flat JSON object to PATH.",
    )
    parser.add_argument(
        "--headless-only",
        action="store_true",
        help="Skip the pygame loop. The default measures headless and GUI.",
    )
    args = parser.parse_args()

    runner = build_demo_runner(
        max(1, args.agents),
        seed=args.seed,
        allow_births=not args.no_births,
    )
    started = time.perf_counter()
    warmup = warm_until_full(runner, args.warmup_wall, warmup_sim_min=args.warmup_sim_min)
    warmup_wall = time.perf_counter() - started
    print(format_warmup(warmup_wall, warmup), flush=True)

    payload: dict[str, object] = {
        "agents": int(max(1, args.agents)),
        "seed": args.seed,
        "no_births": bool(args.no_births),
        "warmup_wall_s": float(warmup_wall),
        "warmup_sim_s": float(warmup["sim_s"]),
        "warmup_agents_start": int(warmup["agents_start"]),
        "warmup_agents_end": int(warmup["agents_end"]),
        "warmup_births": int(warmup["births"]),
        "warmup_deaths": int(warmup["deaths"]),
        "warmup_memory_min": float(warmup["memory_min"]),
        "warmup_memory_median": float(warmup["memory_median"]),
        "warmup_memory_max": float(warmup["memory_max"]),
        "warmup_capacity": float(warmup["capacity"]),
        "warmup_stop": str(warmup["stop"]),
        "warmup_wall_fuse": bool(warmup["wall_fuse"]),
        "measure_ticks": args.measure_ticks,
    }

    tick_budget = args.measure_ticks is not None
    if tick_budget:
        print(
            "measure-ticks applies to headless only; GUI uses --measure-wall",
            flush=True,
        )
    for speed in (1.0, 10.0):
        row = measure(
            runner,
            speed,
            args.measure_wall,
            max_ticks=args.measure_ticks,
        )
        print(format_row("headless", row, tick_budget=tick_budget), flush=True)
        prefix = f"headless_{int(speed)}x"
        for key, value in row.items():
            payload[f"{prefix}_{key}"] = value

    if args.headless_only:
        if args.json_path:
            Path(args.json_path).write_text(
                json.dumps(_json_ready(payload), indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        return
    for speed in (1.0, 10.0):
        row, profile = measure_gui(runner, speed, args.measure_wall)
        print(format_row("gui", row), flush=True)
        print(format_profile(profile), flush=True)
        prefix = f"gui_{int(speed)}x"
        for key, value in row.items():
            payload[f"{prefix}_{key}"] = value
        for key, value in profile.items():
            payload[f"{prefix}_profile_{key}"] = value
    if args.json_path:
        Path(args.json_path).write_text(
            json.dumps(_json_ready(payload), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
