# Issue #109 — восстановление энергии во сне без генома

English: [issue-109-genome-energy.en.md](issue-109-genome-energy.en.md)

Закрывает [issue #109](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/109). Ядро `src/` не менялось.

---

## 1. Проблема

`ChinchillaAgent` применял гены, а вместе с ними `init_autonomous_runtime`, только если вызывающий передал `genome=`. Восстановление во сне вызывает `runtime.energy_system.recover()`. Животное без генома не получало runtime, поэтому `_energy_override` во сне не рос. Штраф за неудовлетворённые потребности, погоня и беременность только тратили энергию, и животное умирало от истощения. GUI всегда передаёт `GenomeVector.random(...)`. `tools/bench_issue_28_colony.py` создавал основателей без генома, поэтому его смерти описывали этот разрыв, а не игру.

## 2. Изменение

- Генома нет: конструктор по-прежнему оставляет `agent.genome` равным `None` и не создаёт `autonomous_runtime`. Гены не подставляются. Бодрствующее поведение остаётся как на `main`: нет runtime и нет бодрствующего `autonomous_tick`.
- Во время настоящей фазы сна `_apply_sleep_recovery` восстанавливает `_energy_override` той же ограниченной формулой, что и `EnergySystem.recover`: rate `0.03`, `rest_time = sleep_duration_s / 60`, `recovered = deficit * (1 - exp(-rate * rest))`, энергия ограничена `[0, 1]`. Вне этой фазы восстановление не идёт.
- Геном передан: `_apply_genome_to_agent` не менялся. Если runtime есть, сон по-прежнему вызывает `runtime.energy_system.recover(...)`.
- Рождение и загрузка создают особь без `genome=`. Конструктор без генома runtime не создаёт, поэтому эти пути его не сбрасывают. Рекомбинированный или сохранённый геном по-прежнему инициализирует тело через `_apply_genome_to_agent`.
- `tools/bench_issue_28_colony.py` берёт геномы основателей так же, как `build_demo_runner`.

Голод и жажда на критических порогах по-прежнему могут убивать (#110). Нового потолка популяции нет. Save/load без генома по-прежнему даёт `genome is None`. Потомки родителей без генома по-прежнему имеют `genome is None`.

## 3. Тесты и стенды

CI (`python -m pytest -q`) гоняет `Demo/Colony chinchillas/tests/test_issue_109_genome_energy.py`:

- сон поднимает энергию и с геномом, и без него;
- отсутствие генома остаётся отсутствием, runtime остаётся отсутствующим, дефолт SleepManager без генома `0.5` сохраняется;
- четыре основателя без генома, рождения выключены, 180 сим-секунд, еда и вода есть: нет смерти от истощения.

Проверка основателей на ≥ 90 сим-минут — `tools/bench_issue_109_founders.py` (по умолчанию 90 минут, геномы как в GUI, рождения выключены). В обычный pytest она не входит.

Тесты, которые проверяют путь без генома, остаются без генома: `test_issue23_colony_genes.py`, `test_issue23_perception_horizon.py`, `test_storage.py` (`test_storage_old_save_without_genome_loads`), `test_issue27_inheritance.py` (`test_birth_without_genome_still_warns_and_starts_fresh`), `test_issue_56_sleep_duration.py` (явный `genome = None`), случаи срока жизни с `genome=None` в `test_colony_dt_invariance.py`. Юнит-тесты, которые не изображали колонию GUI, сохраняют текущие конструкторы. После этого изменения такие животные по-прежнему без runtime наяву и восстанавливают энергию во сне.

`tools/bench_issue_28.py` меряет стоимость реестра смертей и не гоняет живую колонию, поэтому его животные остаются без генома.
