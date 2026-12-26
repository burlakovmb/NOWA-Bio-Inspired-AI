# Issue #29 — Random estrus phase and sibling/grandparent kinship

Closes #29. Russian: [issue-29-estrus-kinship.ru.md](issue-29-estrus-kinship.ru.md)

Scope: **Colony chinchillas** demo only (`Demo/Colony chinchillas/`). Core `src/` is unchanged.

The zone graph (`sensor_system.py`) and hunger/thirst energy drain (`config_colony.py`) were already fixed on `main`. Step-wise resource refill (`REFILL_DAY_S = 600.0`, `_maybe_refill_resources`) stays as an intentional emulation of owner feeding.

---

## 1. Random deterministic estrus phase

`HeatCycle()` still starts at `_elapsed = 0.0` for manual unit tests.

A mature female `ChinchillaAgent` builds the cycle with `_make_initial_heat_cycle()` **after** `self._rng` exists:

- `_elapsed = self._rng.uniform(0.0, cycle.cycle_length_s)`
- `cycle.update(0.0)` so `phase` and `value` match `_elapsed`

The same helper runs when a female matures in `_age_step` (`heat_cycle is None`). Founders that start at `age=0` in `build_demo_runner` therefore no longer enter estrus together after `MATURITY_AGE_S`.

The draw uses the agent RNG, so a fixed seed stays deterministic (#14). `ColonyStorage` already writes and restores `heat_cycle.elapsed`, `phase`, and `value`. Saves that omit `elapsed` still load (`schema_version=1`).

## 2. Kinship beyond parent–offspring

On birth, `_create_offspring` marks bidirectional `relationship_type = "kin"`:

- **Siblings / half-siblings:** living agents in `colony` and kits already in `pending_offspring_list` whose `parents` share a non-empty mother or father id. Existing `KnownAgent.affinity` is kept.
- **Grandparents:** non-empty ids from `mother.parents` and `father.parents`, if that agent is alive in the colony.

Iteration is list order, not a hash `set`. Existing kin gates on `mount_display` (`_choose_social_offer`, `receive_social_offer`, `_can_initiate_offer`) block mating with siblings, half-siblings, and grandparents. `allogroom`, `play`, and `sniff_greet` stay available.

## 3. Tests

`Demo/Colony chinchillas/tests/test_issue_29_estrus_kinship.py`

- Two mature founders with different seeds get different `_elapsed` in `[0, HEAT_CYCLE_LENGTH_S)` and matching `phase`/`value`; the same seed repeats `_elapsed`.
- Two females maturing in `_age_step` also diverge.
- Default `HeatCycle()` stays at `_elapsed == 0.0`.
- Storage round-trip keeps heat-cycle fields, `parents`, and `kin`.
- Full siblings (same litter and later litter) and half-siblings are bidirectional `kin`; `mount_display` is blocked, `allogroom` is not.
- Living grandparents are bidirectional `kin` and block `mount_display`; dead relatives are skipped.
