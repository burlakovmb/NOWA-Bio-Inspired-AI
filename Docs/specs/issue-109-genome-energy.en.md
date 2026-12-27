# Issue #109 — sleep energy recovery without a genome

Russian: [issue-109-genome-energy.ru.md](issue-109-genome-energy.ru.md)

Closes [issue #109](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/109). Core `src/` is unchanged.

---

## 1. Problem

`ChinchillaAgent` applied genes, and with them `init_autonomous_runtime`, only when the caller passed `genome=`. Sleep recovery calls `runtime.energy_system.recover()`. An animal created without a genome had no runtime, spent energy on unmet needs, and died of exhaustion. The GUI always passes `GenomeVector.random(...)`. `tools/bench_issue_28_colony.py` created founders without a genome, so its deaths described that gap rather than the game.

## 2. Change

- No genome: the constructor still leaves `agent.genome` as `None` and calls `init_autonomous_runtime()` with the core defaults. Genes are not invented.
- Genome present: `_apply_genome_to_agent` is unchanged.
- Birth and load construct the kit without `genome=`, so they now receive that default runtime first. Before re-applying the recombined or saved genome, the colony drops the runtime (`_drop_autonomous_runtime`) so gene thresholds still initialize a fresh body.
- `tools/bench_issue_28_colony.py` draws founder genomes the same way as `build_demo_runner`.

Hunger and thirst at the critical thresholds can still kill (#110). There is no new population cap. Save/load of a missing genome still loads `genome is None`. Offspring of genome-less parents still have `genome is None`.

## 3. Tests and benches

CI (`python -m pytest -q`) runs `Demo/Colony chinchillas/tests/test_issue_109_genome_energy.py`:

- sleep raises energy with a genome and without one;
- a missing genome stays missing, and the no-genome SleepManager default `0.5` stays;
- four genome-less founders, births off, 180 simulated seconds, food and water present: no exhaustion death.

The ≥ 90 simulated-minute founder check is `tools/bench_issue_109_founders.py` (default 90 minutes, GUI-like genomes, births off). It is not part of the default pytest suite.

Tests that assert the no-genome path stay without a genome: `test_issue23_colony_genes.py`, `test_issue23_perception_horizon.py`, `test_storage.py` (`test_storage_old_save_without_genome_loads`), `test_issue27_inheritance.py` (`test_birth_without_genome_still_warns_and_starts_fresh`), `test_issue_56_sleep_duration.py` (explicit `genome = None`), lifespan cases with `genome=None` in `test_colony_dt_invariance.py`. Unit tests that never claimed to be the GUI colony keep their current constructors; after this change those animals still recover energy in sleep.

`tools/bench_issue_28.py` measures death-registry cost and does not run a living colony, so its animals stay without a genome.

Giving a genome-less animal the default runtime also starts the same awake `autonomous_tick` path GUI animals already use. That path advances affect and Process S, and awake rest can keep energy above the exhaustion line. These existing asserts were written on the old body that had no runtime, and they also fail if the same constructors are given `GenomeVector.default()`. Their asserts were not rewritten:

- `Demo/Colony chinchillas/tests/test_issue_54_alarm.py::test_awake_affect_advances_once_per_tick`
- `Demo/Colony chinchillas/tests/test_issue_56_dust_bath.py::test_dust_bath_calming_is_dt_invariant`
- `Demo/Colony chinchillas/tests/test_issue_56_dust_bath.py::test_dustbath_lock_releases_on_end_interrupt_leave_and_sleep`
- `Demo/Colony chinchillas/tests/test_issue_56_rate_relief.py::test_groom_and_rest_calming_over_a_bout_is_dt_invariant`
- `Demo/Colony chinchillas/tests/test_issue_56_rate_relief.py::test_starvation_stress_onset_matches_at_1x_and_5x`
- `Demo/Colony chinchillas/tests/test_issue_56_sleep_duration.py::test_need_sleep_bout_holds_until_hysteresis_wake_threshold`
- `tests/test_k01_colony_ablation.py::test_rest_policy_loses_survival_and_reproduction_to_the_core`
- `tests/test_qa_pr36_colony_core.py::test_ablation_rest_loses_and_seed_is_deterministic`
