# Issue #109 — sleep energy recovery without a genome

Russian: [issue-109-genome-energy.ru.md](issue-109-genome-energy.ru.md)

Closes [issue #109](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/109). Core `src/` is unchanged.

---

## 1. Problem

`ChinchillaAgent` applied genes, and with them `init_autonomous_runtime`, only when the caller passed `genome=`. Sleep recovery calls `runtime.energy_system.recover()`. An animal created without a genome had no runtime, so `_energy_override` never rose in sleep. Unmet-need cost, chasing and pregnancy only drained energy, and the animal died of exhaustion. The GUI always passes `GenomeVector.random(...)`. `tools/bench_issue_28_colony.py` created founders without a genome, so its deaths described that gap rather than the game.

## 2. Change

- No genome: the constructor still leaves `agent.genome` as `None` and leaves `autonomous_runtime` absent. Genes are not invented. Awake behavior stays as on `main`: no runtime and no awake `autonomous_tick`.
- During a real sleep bout, `_apply_sleep_recovery` recovers `_energy_override` with the same bounded formula as `EnergySystem.recover`: rate `0.03`, `rest_time = sleep_duration_s / 60`, `recovered = deficit * (1 - exp(-rate * rest))`, energy clamped to `[0, 1]`. Recovery does not run outside that bout.
- Genome present: `_apply_genome_to_agent` is unchanged. If a runtime exists, sleep still calls `runtime.energy_system.recover(...)`.
- Birth and load construct the kit without `genome=`. Genome-less construction does not create a runtime, so those paths do not drop one. A recombined or saved genome still initializes the body through `_apply_genome_to_agent`.
- `tools/bench_issue_28_colony.py` draws founder genomes the same way as `build_demo_runner`.

Hunger and thirst at the critical thresholds can still kill (#110). There is no new population cap. Save/load of a missing genome still loads `genome is None`. Offspring of genome-less parents still have `genome is None`.

## 3. Tests and benches

CI (`python -m pytest -q`) runs `Demo/Colony chinchillas/tests/test_issue_109_genome_energy.py`:

- sleep raises energy with a genome and without one;
- a missing genome stays missing, the runtime stays absent, and the no-genome SleepManager default `0.5` stays;
- four genome-less founders, births off, 180 simulated seconds, food and water present: no exhaustion death.

The ≥ 90 simulated-minute founder check is `tools/bench_issue_109_founders.py` (default 90 minutes, GUI-like genomes, births off). It is not part of the default pytest suite.

Tests that assert the no-genome path stay without a genome: `test_issue23_colony_genes.py`, `test_issue23_perception_horizon.py`, `test_storage.py` (`test_storage_old_save_without_genome_loads`), `test_issue27_inheritance.py` (`test_birth_without_genome_still_warns_and_starts_fresh`), `test_issue_56_sleep_duration.py` (explicit `genome = None`), lifespan cases with `genome=None` in `test_colony_dt_invariance.py`. Unit tests that never claimed to be the GUI colony keep their current constructors. After this change those animals still have no runtime while awake, and they recover energy in sleep.

`tools/bench_issue_28.py` measures death-registry cost and does not run a living colony, so its animals stay without a genome.
