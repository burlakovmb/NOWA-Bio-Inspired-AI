# Issue #109 — восстановление энергии во сне без генома

English: [issue-109-genome-energy.en.md](issue-109-genome-energy.en.md)

Закрывает [issue #109](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/109). Ядро `src/` не менялось.

---

## 1. Проблема

`ChinchillaAgent` применял гены, а вместе с ними `init_autonomous_runtime`, только если вызывающий передал `genome=`. Восстановление во сне вызывает `runtime.energy_system.recover()`. Животное без генома не получало runtime, тратило энергию на неудовлетворённые потребности и умирало от истощения. GUI всегда передаёт `GenomeVector.random(...)`. `tools/bench_issue_28_colony.py` создавал основателей без генома, поэтому его смерти описывали этот разрыв, а не игру.

## 2. Изменение

- Генома нет: конструктор по-прежнему оставляет `agent.genome` равным `None` и вызывает `init_autonomous_runtime()` со значениями ядра по умолчанию. Гены не подставляются.
- Геном передан: `_apply_genome_to_agent` не менялся.
- Рождение и загрузка создают особь без `genome=`, поэтому сначала появляется runtime по умолчанию. Перед повторным применением рекомбинированного или сохранённого генома колония сбрасывает runtime (`_drop_autonomous_runtime`), чтобы пороги генов снова инициализировали тело с нуля.
- `tools/bench_issue_28_colony.py` берёт геномы основателей так же, как `build_demo_runner`.

Голод и жажда на критических порогах по-прежнему могут убивать (#110). Нового потолка популяции нет. Save/load без генома по-прежнему даёт `genome is None`. Потомки родителей без генома по-прежнему имеют `genome is None`.

## 3. Тесты и стенды

CI (`python -m pytest -q`) гоняет `Demo/Colony chinchillas/tests/test_issue_109_genome_energy.py`:

- сон поднимает энергию и с геномом, и без него;
- отсутствие генома остаётся отсутствием, дефолт SleepManager без генома `0.5` сохраняется;
- четыре основателя без генома, рождения выключены, 180 сим-секунд, еда и вода есть: нет смерти от истощения.

Проверка основателей на ≥ 90 сим-минут — `tools/bench_issue_109_founders.py` (по умолчанию 90 минут, геномы как в GUI, рождения выключены). В обычный pytest она не входит.

Тесты, которые проверяют путь без генома, остаются без генома: `test_issue23_colony_genes.py`, `test_issue23_perception_horizon.py`, `test_storage.py` (`test_storage_old_save_without_genome_loads`), `test_issue27_inheritance.py` (`test_birth_without_genome_still_warns_and_starts_fresh`), `test_issue_56_sleep_duration.py` (явный `genome = None`), случаи срока жизни с `genome=None` в `test_colony_dt_invariance.py`. Юнит-тесты, которые не изображали колонию GUI, сохраняют текущие конструкторы; после этого изменения такие животные всё равно восстанавливают энергию во сне.

`tools/bench_issue_28.py` меряет стоимость реестра смертей и не гоняет живую колонию, поэтому его животные остаются без генома.

Runtime по умолчанию у животного без генома также включает тот же бодрствующий `autonomous_tick`, которым уже пользуются животные GUI. Этот путь двигает аффект и Process S, а отдых наяву может удерживать энергию выше порога истощения. Следующие существующие проверки писались на старом теле без runtime и так же падают, если тем же конструкторам дать `GenomeVector.default()`. Их ассерты не переписывались:

- `Demo/Colony chinchillas/tests/test_issue_54_alarm.py::test_awake_affect_advances_once_per_tick`
- `Demo/Colony chinchillas/tests/test_issue_56_dust_bath.py::test_dust_bath_calming_is_dt_invariant`
- `Demo/Colony chinchillas/tests/test_issue_56_dust_bath.py::test_dustbath_lock_releases_on_end_interrupt_leave_and_sleep`
- `Demo/Colony chinchillas/tests/test_issue_56_rate_relief.py::test_groom_and_rest_calming_over_a_bout_is_dt_invariant`
- `Demo/Colony chinchillas/tests/test_issue_56_rate_relief.py::test_starvation_stress_onset_matches_at_1x_and_5x`
- `Demo/Colony chinchillas/tests/test_issue_56_sleep_duration.py::test_need_sleep_bout_holds_until_hysteresis_wake_threshold`
- `tests/test_k01_colony_ablation.py::test_rest_policy_loses_survival_and_reproduction_to_the_core`
- `tests/test_qa_pr36_colony_core.py::test_ablation_rest_loses_and_seed_is_deterministic`
