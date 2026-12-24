# QA issue #111 — colony timing checks

Russian: [issue-111-colony-timing.ru.md](issue-111-colony-timing.ru.md).

Branch: `team/issue-111-colony-timing`.
PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/144
Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/111
Base: `main` @ `78948d6790e28e2c9a8efd73b2e97ce03a752e95` (merge-base).
Product code was not changed. No merge.

## Round 1 (HEAD `0a7b8f39bf6506a9e0361fde964df55189a98b2b`)

HEAD checked: `0a7b8f39bf6506a9e0361fde964df55189a98b2b`.

Machine: Linux, Python 3.12.3, pygame 2.6.1, pytest 9.2.0, 4 logical cores. CI on `0a7b8f39`: GitHub Actions `pytest` job [159535686130](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51614786295/job/159535686130), **2784 passed, 12 skipped**, 287.15 s. The full suite was not re-run locally.

### Verdict

**FAIL**

Core `src/` is untouched. Default `SimulationRunner()` and `build_demo_runner()` trajectories match `main`. Warm-up reporting, `--seed`, `--no-births` living count, `--json`, pygame `wall_s` after setup, and CI are in place.

`--measure-ticks` does not keep real time. On the DoD command the 1× row printed `achieved 10.80x` (sim 4.9 s / wall 0.46 s, frames 30) while the HUD stayed `x1.00`. Wall-mode 1× on the same bench stays near `0.99x`. The two `achieved` numbers are not the same measurement.

### Coverage

- scenarios: 12 passed / 1 failed / 0 not run

| # | Check | Result |
| --- | --- | --- |
| 1 | `git diff --stat origin/main...HEAD -- src/` | Pass. Empty. Diff is 6 files, all under `Demo/Colony chinchillas/` and `Docs/specs/issue-53-ui-perf-memory.{en,ru}.md` |
| 2 | Default trajectory bit-for-bit vs `main` | Pass. Frozen clocks, seed 7, 3 agents, 2.5 s: SHA-256 `63af1e32e4f0bda73f32d716023e22e08f3fb3d6c78f64cdedf63774b7a77499` on both trees. Seed 14, 4 mature agents, 180 s: `b0b0637c0dff79de83f82f555f4fd43f7cf69e6845df8a00733ed1b649bca8d9` on both. `build_demo_runner(4)` with `random.Random` patched to seed 12345, 5 s: `d19f2e272d1b0f2c0e576dbc6ed974fcb703cf77faa872061f24c244f598bc9b` on both. `SimulationRunner(allow_births=True)` matched the default runner hash. `app.main` still calls `run_pygame_demo(agent_count=args.agents)`. `tools/render_promo_media.py` is unchanged; `max_frames=24` painted 24 frames on both trees |
| 3 | `--measure-ticks` vs wall-mode `achieved` | **Fail.** See defect below |
| 4 | Warm-up honesty | Pass. Default 60 s: `stop=budget`, memory `231/270/288/1024`. `--warmup-sim-min 10`: `sim=600s stop=sim`. Fuse `--warmup-sim-min 10 --warmup-wall 1`: `stop=budget (wall fuse: --warmup-sim-min was not reached)`. Tiny capacity 4: `stop=full` after 2 ticks. Manual fill: `[10,40,20,30]` → min 10 / median 25 / max 40; `[3,7,5]` → 3 / 5 / 7 |
| 5 | `--seed` | Pass. `build_demo_runner(4, seed=1)` twice: same sexes and genomes; seed 2 genomes differ. Two CLI seed-1 warm-ups of 2 s both printed memory `4/8/13/1024`. Unseeded 1 s warm-ups printed `2/3/4` then `1/2/5` |
| 6 | `--no-births` | Pass for living count. Main unseeded 60 s warm-up: 5 births, `n=9`. Branch unseeded 60 s births on: 5 births, `n=9`. Branch `--no-births` 60 s: `n=4`, births 0, `pending=3`. Seed 2, 40 s: births on `n=8` / 4 births; `--no-births` `n=4` / 0 births / `pending=4`. Forced pregnancy: births on `n=5`; `allow_births=False` `n=2`, births 0, mother not pregnant, 3 pups left in `pending_offspring_list`. Death with `allow_births=False` and energy 0: 1 death on tick 0. Adult actions/energy matched for 40 ticks of seed 7 when no birth occurred. Side effect: minor, below |
| 7 | `--measure-ticks N` | Pass for tick count. `N=30` → 30 ticks; `N=5` → 5; `N=1` → 1; `N=0` → 0. `--help` and runtime line: `measure-ticks applies to headless only; GUI uses --measure-wall`. GUI rows still used `--measure-wall` |
| 8 | `--json PATH` | Pass. File is valid JSON. DoD-2 fields match the text after the printer rounding: ticks 30, sim 4.9 vs 4.9187, achieved 10.80 vs 10.7955, agents 20, memory 21/28/35. Median 270.5 in JSON prints as 270 in text (`:.0f`) |
| 9 | `run_pygame_demo` `wall_s` | Pass. Deadline is set immediately before `while running` (`app.py` after setup and `_update_snapshot()`). New slow-setup test passed. `test_capped_pygame_loop_advances_simulation` passed. Under 12 busy loops, 10/10 capped runs passed on `main` and on the branch; 10/10 slow-setup runs passed on the branch. `max_frames=24` without `wall_s` still painted 24 frames |
| 10 | New tests ×3 | Pass. `test_issue111_colony_timing.py` plus the capped pygame test: 8 passed in 4.25 s, 4.18 s, 4.22 s. Slowest is the 0.8 s × 3 `SysFont` sleep (~3.1 s). Assertions check fill stats, stop reason, tick count, seed genomes, birth flag, and loop progress |
| 11 | Docs | Pass with a minor gap. Spec #53 §7 updated in EN and RU; RSS sentence matches the code (bench does not sample RSS). QA #53 untouched. License wording in the changed files matches the repository license. §7 still says stop reason is `full` or `budget` and does not name `sim` |
| 12 | CI `pytest` on `0a7b8f39` | Pass. `success`, 2784 passed, 12 skipped |
| 13 | PR title and body | Pass. Bilingual title, body `## EN` then `## RU`, line `Closes #111` |

DoD bench commands, this VM:

```
python3 "Demo/Colony chinchillas/tools/bench_speed.py" --headless-only --agents 4 --seed 1
warmup 60.0s sim=7082s agents 4->4 births=0 deaths=0 memory 231/270/288/1024 stop=budget
headless 1x: achieved 0.99x (sim 7.9s / wall 8.0s, hud x1.00, ticks 95, frames 358554, agents 4, memory 231/270/289/1024)
headless 10x: achieved 9.92x (sim 79.3s / wall 8.0s, hud x10.00, ticks 88, frames 318943, agents 4, memory 234/272/291/1024)
```

```
python3 "Demo/Colony chinchillas/tools/bench_speed.py" --headless-only --agents 20 --seed 1 --no-births --measure-ticks 30 --warmup-sim-min 10
warmup 38.8s sim=600s agents 20->20 births=0 deaths=0 memory 21/28/35/1024 stop=sim
measure-ticks applies to headless only; GUI uses --measure-wall
headless 1x: ticks 30 wall 0.46s sim 4.9s achieved 10.80x (hud x1.00, frames 30, agents 20, memory 21/28/35/1024)
headless 10x: ticks 30 wall 7.29s sim 74.0s achieved 10.15x (hud x10.00, frames 10280, agents 20, memory 26/33/39/1024)
```

Same seed-1 60 s run with `--no-births`: `agents 4->4 births=0`, memory `236/256/288/1024`, 1× `0.99x`, 10× `9.90x`.

### Defects

#### [major] `--measure-ticks` reports unthrottled throughput as `achieved`

- **Steps**: 1) `python3 "Demo/Colony chinchillas/tools/bench_speed.py" --headless-only --agents 20 --seed 1 --no-births --measure-ticks 30 --warmup-sim-min 10` 2) Read the 1× row. 3) Compare with wall mode: `--headless-only --agents 4 --seed 1` (1× `achieved 0.99x`).
- **Expected**: `achieved` means simulated seconds / wall seconds of a real-time catch-up, the same quantity as wall mode and HUD “actual x”. At 1× a colony that keeps up should land near 1×. Tick mode may change the stop condition to N ticks; it should still pace frames against wall time.
- **Actual**: 1× printed `ticks 30 wall 0.46s sim 4.9s achieved 10.80x (hud x1.00, frames 30)`. The loop ran 30 frames as fast as the CPU allowed. HUD stayed at the initial `1.0` because `note_sim_pace` needs ~0.5 s of `real_dt`. A shorter 4-animal probe gave 1× `achieved 51.61x` in 0.048 s wall. 10× still took 7.29 s and 10280 frames for 30 ticks, so the two speeds are not even paced the same way. Spec #53 §7 still says achieved matches HUD “actual x”.
- **Where**: `Demo/Colony chinchillas/tools/bench_speed.py` `measure()`: tick mode skips the wall deadline, substitutes `raw_frame_dt = 1e-6`, and forces the accumulator to a full step so N ticks finish without waiting.
- **Severity**: major

#### [minor] `--no-births` leaves pups in `pending_offspring_list`

- **Steps**: 1) Warm `build_demo_runner(4, allow_births=False)` for 60 s. 2) Inspect living count and each mother's `pending_offspring_list`. Repeat with seed 2 for 40 s. 3) Force a pregnancy as in `test_no_births_holds_population_when_birth_would_occur`.
- **Expected**: living count stays at the start value; births are not added to the colony. Pregnancy should not stick after gestation ends.
- **Actual**: living count stayed 4, `total_births=0`. After gestation the mother was not pregnant, and 3 (unseeded 60 s) or 4 (seed 2, 40 s) pups remained in `pending_offspring_list` because `_spawn_pending_offspring()` is skipped with `check_reproduction()`. Forced pregnancy: `n=2`, pending 3.
- **Where**: `Demo/Colony chinchillas/src/simulation_runner.py` `_tick_once`; birth itself still runs in `ChinchillaAgent._give_birth`.
- **Severity**: minor

#### [minor] Spec #53 §7 omits `stop=sim`

- **Steps**: Read `Docs/specs/issue-53-ui-perf-memory.en.md` §7 and run `--warmup-sim-min 10`.
- **Expected**: documented stop reasons match the printer: `full`, `budget`, `sim`, plus the wall-fuse suffix.
- **Actual**: §7 says stop reason is `full` or `budget`. The bench prints `stop=sim` and `(wall fuse: --warmup-sim-min was not reached)`.
- **Where**: `Docs/specs/issue-53-ui-perf-memory.en.md` and `.ru.md` §7.
- **Severity**: minor

### Recommendations

- Pace `--measure-ticks` with the same wall-clock catch-up as wall mode, or print throughput under a different label and keep `achieved` for the real-time ratio. Add a test that 1× tick-mode `achieved` stays near the wall-mode 1× ratio.
- Either admit no offspring and skip `_give_birth`, or document that `--no-births` holds colony membership while pups stay pending.
- Name `stop=sim` in spec #53 §7.
- Compare the default trajectory hash against `main` in the new tests, not only two runs on the same tree.

### Release readiness

- no

The default demo path and the pygame `wall_s` fix can land after `--measure-ticks` `achieved` is either paced or relabelled. Until then the DoD tick-mode table is not comparable with the wall-mode speed table.

## Round 2 (HEAD `e13ab270ff2664ffef7227763332722ccc5272a2`)

HEAD checked: `e13ab270ff2664ffef7227763332722ccc5272a2`.
Machine: Linux, Python 3.12.3, pygame 2.6.1, pytest 9.2.0, 4 logical cores. CI on `e13ab270`: GitHub Actions `pytest` job [159551854972](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51619601297/job/159551854972), **2786 passed, 12 skipped**, 296.40 s. The full suite was not re-run locally. Colony demo tests: **444 passed** in 87.33 s.

### Verdict

**PASS**

Round 1 defects D1–D4 are closed on this HEAD. `--measure-ticks` uses the same real-time catch-up as wall mode and stops after exactly N ticks. `--no-births` blocks conception, leaves `pending_offspring_list` empty, and holds the living count. Spec #53 §7 names `full` / `budget` / `sim` and the wall fuse in EN and RU. The pinned seed-7 hash `fb015f80…` matches `main` and fails when the 2.5 s trajectory is lengthened. Core `src/` is untouched. Default trajectories match `main`.

### Coverage

- scenarios: 17 passed / 0 failed / 0 not run

Round 1 checks 1–13 were repeated, plus D1–D4 closure.

| # | Check | Result |
| --- | --- | --- |
| 1 | `git diff --stat origin/main...HEAD -- src/` | Pass. Empty. Diff is 9 files under `Demo/Colony chinchillas/` and `Docs/` |
| 2 | Default trajectory bit-for-bit vs `main` | Pass. Issue #53 fingerprint, seed 7, 3 agents, 2.5 s, `time.time` frozen at `1700000000`: SHA-256 `fb015f809c7310c0ca90349ee261b383b40ca2dcf4cc0cde0a32a75ac5316499` on both trees, twice, and also with a live clock. Seed 14, 4 mature agents, 180 s: `f1a2f9773a8d5344421343b1a7f0059e275b3402660e486218d455887db40dc6` on both; `allow_births=True` matches the default runner. `build_demo_runner(4)` with `random.seed(12345)` and `random.Random()` patched to seed 12345, 5 s: `b998be7496851c886c7d160610f495442a665abe454dd5d1bfe87a6be0a4bf8b` on both, twice. Round 1 prefixes `63af1e32…` / `b0b0637c…` / `d19f2e27…` are a different serialization; the issue #53 fingerprint is the method in the pinned test. `app.main` still calls `run_pygame_demo(agent_count=args.agents)`. `tools/render_promo_media.py` is unchanged; `max_frames=24` painted 24 frames |
| 3 | `--measure-ticks` vs wall-mode `achieved` | Pass. See D1 |
| 4 | Warm-up honesty | Pass. Default 60 s: `stop=budget`, memory `229/266/287/1024`. `--warmup-sim-min 10`: `sim=600s stop=sim`. Fuse `--warmup-sim-min 10 --warmup-wall 1`: `stop=budget (wall fuse: --warmup-sim-min was not reached)`. Tiny capacity 4: `stop=full` at `sim=58s`, memory `3/4/4/4`. Manual fill: `[10,40,20,30]` → 10 / 25 / 40; `[3,7,5]` → 3 / 5 / 7 |
| 5 | `--seed` | Pass. Seed 1 twice: same sexes and genomes; seed 2 genomes differ; two unseeded builders differ. Two CLI seed-1 warm-ups of 2 s both printed memory `4/8/13/1024`. Unseeded 1 s warm-ups printed `3/4/5` then `2/3/3` |
| 6 | `--no-births` | Pass. Bench-style `tick(2.5)` warm-up: `main` unseeded 60 s wall `n=12` / 8 births; branch births on `n=9` / 5 births; branch `--no-births` `n=4` / 0 births / pending 0 / pregnant 0. Seed 2, 40 s wall: births on `n=8` / 4 births; `--no-births` `n=4` / 0 / pending 0 / pregnant 0. Forced pregnancy: births on `n=5` / 3 births; `allow_births=False` `n=2`, pending empty, not pregnant; a later `_start_pregnancy` stays blocked. Death with energy 0: 1 death. See D2 |
| 7 | `--measure-ticks N` | Pass. `N=30` → 30; `N=5` → 5; `N=1` → 1; `N=0` → 0. `--help` and the runtime line still say the flag is headless only |
| 8 | `--json PATH` | Pass. Valid JSON. DoD tick run: ticks 30, sim 6.939 vs printed 6.9, achieved 0.9956 vs printed 1.00, agents 20, memory min/median/max 24/29.5/36 printed as 24/30/36 |
| 9 | `run_pygame_demo` `wall_s` | Pass. Deadline still sits immediately before `while running`. Under 12 busy loops: capped 10/10 on `main` and on the branch; slow-setup 10/10 on the branch. `max_frames=24` without `wall_s` painted 24 frames |
| 10 | New tests ×3 | Pass. `test_issue111_colony_timing.py` plus `test_issue53_trajectory_and_gui.py`: 12 passed in 4.83 s, 4.98 s, 4.79 s. `test_reproduction.py` and `test_issue24_silent_failures.py`: 20 passed in 0.56 s |
| 11 | Docs | Pass. Spec #53 §7 EN and RU both name `full` / `sim` / `budget`, the wall-fuse suffix, real-time `--measure-ticks`, and `--no-births` pending discard. RSS sentence still matches the code. QA #53 untouched. No “open source” wording in the changed spec |
| 12 | CI `pytest` on `e13ab270` | Pass. `success`, 2786 passed, 12 skipped |
| 13 | PR title and body | Pass. Bilingual title, body `## EN` then `## RU`, line `Closes #111`. Bench examples in the body are real paced runs (`1.00x` / `9.77x` and `1.00x` / `9.97x`); this VM printed `1.00x` / `9.76x` and `1.00x` / `9.93x` |
| D1 | Tick mode paced like wall mode | Pass. `raw_frame_dt = 1e-6` and the accumulator force are gone. 20-animal DoD: 1× `achieved 1.00x` (sim 6.9 s / wall 6.97 s, 34874 frames); 10× `9.76x`. 4-animal probe: 1× `1.00x` (sim 2.5 s / wall 2.50 s); 10× `9.93x`. Wall mode on the same bench: 1× `0.99x`, 10× `9.90x` |
| D2 | No leftover pregnancy or pending pups | Pass. Forced and natural `--no-births` runs keep pending 0 and pregnant 0. `_start_pregnancy` and `_give_birth` return when `allow_births` is false; `_discard_blocked_births` clears leftovers |
| D3 | Spec #53 §7 | Pass. EN and RU match each other and the printer |
| D4 | Pinned default hash | Pass. Test expects `fb015f80…`. Same digest on `main`. Changing `run_for(2.5)` to `2.75` made the test fail (`2764afd8…`); restoring the file made it pass. Frozen and live clocks both produced `fb015f80…` on this VM |

DoD bench commands, this VM:

```
python3 "Demo/Colony chinchillas/tools/bench_speed.py" --headless-only --agents 4 --seed 1
warmup 60.0s sim=7032s agents 4->4 births=0 deaths=0 memory 229/266/287/1024 stop=budget
headless 1x: achieved 0.99x (sim 7.9s / wall 8.0s, hud x1.00, ticks 95, frames 381952, agents 4, memory 229/267/287/1024)
headless 10x: achieved 9.90x (sim 79.2s / wall 8.0s, hud x10.00, ticks 95, frames 332574, agents 4, memory 234/269/290/1024)
```

```
python3 "Demo/Colony chinchillas/tools/bench_speed.py" --headless-only --agents 20 --seed 1 --no-births --measure-ticks 30 --warmup-sim-min 10
warmup 40.7s sim=600s agents 20->20 births=0 deaths=0 memory 24/28/35/1024 stop=sim
measure-ticks applies to headless only; GUI uses --measure-wall
headless 1x: ticks 30 wall 6.97s sim 6.9s achieved 1.00x (hud x1.00, frames 34874, agents 20, memory 24/30/36/1024)
headless 10x: ticks 30 wall 7.58s sim 74.0s achieved 9.76x (hud x10.00, frames 8561, agents 20, memory 28/33/41/1024)
```

```
python3 "Demo/Colony chinchillas/tools/bench_speed.py" --headless-only --agents 4 --seed 1 --measure-ticks 30
warmup 60.0s sim=6948s agents 4->4 births=0 deaths=0 memory 227/258/281/1024 stop=budget
measure-ticks applies to headless only; GUI uses --measure-wall
headless 1x: ticks 30 wall 2.50s sim 2.5s achieved 1.00x (hud x1.00, frames 71660, agents 4, memory 227/258/281/1024)
headless 10x: ticks 30 wall 2.92s sim 29.0s achieved 9.93x (hud x9.21, frames 68361, agents 4, memory 228/260/281/1024)
```

Same seed-1 60 s run with `--no-births`: `agents 4->4 births=0`, memory `224/260/284/1024`, 1× `0.99x`, 10× `9.91x`.

`test_measure_ticks_1x_achieved_near_realtime` advances a fake clock by 0.0005 s per `perf_counter` call and printed achieved `0.9965` with 8 ticks. The same measure on the real clock also printed `0.9965`. Under 12 busy loops the test passed 3/3. The 0.5–1.5 band is wide; the real DoD benches are the load check.

### Defects

None open. Round 1 D1, D2, and D3 are closed. D4 is in the tests.

On the 4-animal 10× tick row the HUD printed `x9.21` while `achieved` was `9.93x`. The 20-animal 10× row printed HUD `x10.00`. `achieved` itself is sim/wall in both modes. This HUD lag is not scored as a defect.

### Recommendations

- Keep `--measure-ticks` on the real-time path; do not restore the `1e-6` frame dt.
- Optional: tighten the fake-clock achieved test, or assert wall time as well as the 0.5–1.5 band.
- Optional: pin the seed-14 180 s fingerprint as well as seed 7.

### Release readiness

- yes

Tick-mode `achieved` is comparable with wall mode. `--no-births` no longer leaves pending pups. Spec §7 matches the printer. CI `pytest` on `e13ab270` succeeded.
