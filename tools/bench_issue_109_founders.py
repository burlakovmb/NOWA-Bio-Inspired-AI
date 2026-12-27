#!/usr/bin/env python3
"""Issue #109: founders with food and water stay alive past 90 simulated minutes.

From the repository root, with the colony demo's dependencies installed:

    python tools/bench_issue_109_founders.py [--seeds 2] [--animals 4] [--minutes 90] [--genome]

Default founders match the GUI (``GenomeVector.random``). ``--no-genome`` keeps
``genome`` unset and still expects sleep recovery after the colony default runtime.
Births stay off so the run measures founder exhaustion, not unbounded growth.
CI runs the short pytest in ``Demo/Colony chinchillas/tests/test_issue_109_genome_energy.py``,
not this bench.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "src", ROOT / "Demo" / "Colony chinchillas" / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from colony_agent import ChinchillaAgent  # noqa: E402
from genome import GenomeVector  # noqa: E402
from simulation_runner import SimulationRunner  # noqa: E402


def run_seed(seed: int, animals: int, minutes: float, with_genome: bool) -> dict:
    random.seed(seed)
    genome_rng = random.Random(seed)
    with tempfile.TemporaryDirectory(prefix=f"issue109-{seed}-") as folder:
        runner = SimulationRunner(
            seed=seed,
            allow_births=False,
            death_journal_path=str(Path(folder) / "deaths.jsonl"),
        )
        founders: list[ChinchillaAgent] = []
        for index in range(animals):
            kwargs = {
                "sex": "F" if index % 2 == 0 else "M",
                "generation": 0,
                "agent_id": f"s{seed}-a{index:02d}",
                "rng_seed": seed * 1000 + index,
                "physiology_as_policy": True,
            }
            if with_genome:
                kwargs["genome"] = GenomeVector.random(genome_rng)
            agent = ChinchillaAgent(**kwargs)
            runner.add_agent(agent)
            founders.append(agent)

        runner.run_for(minutes * 60.0, dt=0.5)
        deaths = []
        for agent in founders:
            cause = str(getattr(agent.mortality_system, "cause_of_death", "") or "")
            deaths.append(
                {
                    "id": agent.agent_id,
                    "dead": bool(agent.mortality_system.is_dead()),
                    "cause": cause,
                    "energy": float(agent.energy),
                    "genome": agent.genome is not None,
                }
            )
        exhaustion = [row for row in deaths if row["cause"] == "exhaustion"]
        food_left = float(runner.resources.food_pellets) + float(runner.resources.hay)
        water_left = float(runner.resources.water)
        return {
            "seed": seed,
            "minutes": minutes,
            "with_genome": with_genome,
            "food_left": food_left,
            "water_left": water_left,
            "exhaustion_deaths": len(exhaustion),
            "founders": deaths,
            "ok": len(exhaustion) == 0 and food_left > 0.0 and water_left > 0.0,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--animals", type=int, default=4)
    parser.add_argument("--minutes", type=float, default=90.0)
    parser.add_argument("--genome", dest="with_genome", action="store_true", default=True)
    parser.add_argument("--no-genome", dest="with_genome", action="store_false")
    parser.add_argument("--json", dest="json_path", default="")
    args = parser.parse_args(argv)

    rows = [
        run_seed(seed, args.animals, args.minutes, args.with_genome)
        for seed in range(args.seeds)
    ]
    payload = {"runs": rows, "ok": all(row["ok"] for row in rows)}
    text = json.dumps(payload, indent=2)
    if args.json_path:
        Path(args.json_path).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
