# QA issue #111 — замеры скорости колонии

English: [issue-111-colony-timing.en.md](issue-111-colony-timing.en.md).

Ветка: `team/issue-111-colony-timing`. Проверенный HEAD: `0a7b8f39bf6506a9e0361fde964df55189a98b2b`.
PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/144
Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/111
База: `main` @ `78948d6790e28e2c9a8efd73b2e97ce03a752e95` (merge-base).
Код продукта не менялся. Merge не выполнялся.

Машина: Linux, Python 3.12.3, pygame 2.6.1, pytest 9.2.0, 4 логических ядра. CI на `0a7b8f39`: GitHub Actions `pytest`, job [159535686130](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51614786295/job/159535686130), **2784 passed, 12 skipped**, 287.15 s. Полный набор локально не гонялся.

## Вердикт

**FAIL**

Ядро `src/` не тронуто. Траектории `SimulationRunner()` и `build_demo_runner()` по умолчанию совпадают с `main`. Отчёт прогрева, `--seed`, численность при `--no-births`, `--json`, `wall_s` после подготовки pygame и CI на месте.

`--measure-ticks` не держит реальное время. На команде DoD строка 1× напечатала `achieved 10.80x` (sim 4.9 s / wall 0.46 s, frames 30), HUD остался `x1.00`. В wall-режиме 1× на том же стенде около `0.99x`. Это не одна и та же величина `achieved`.

## Покрытие

- сценарии: 12 пройдено / 1 провалено / 0 не запускалось

| # | Проверка | Результат |
| --- | --- | --- |
| 1 | `git diff --stat origin/main...HEAD -- src/` | Пройдено. Пусто. Diff — 6 файлов, только `Demo/Colony chinchillas/` и `Docs/specs/issue-53-ui-perf-memory.{en,ru}.md` |
| 2 | Траектория по умолчанию бит-в-бит с `main` | Пройдено. Замороженные часы, seed 7, 3 агента, 2.5 s: SHA-256 `63af1e32e4f0bda73f32d716023e22e08f3fb3d6c78f64cdedf63774b7a77499` на обоих деревьях. Seed 14, 4 зрелых агента, 180 s: `b0b0637c0dff79de83f82f555f4fd43f7cf69e6845df8a00733ed1b649bca8d9` на обоих. `build_demo_runner(4)` с `random.Random`, подменённым на seed 12345, 5 s: `d19f2e272d1b0f2c0e576dbc6ed974fcb703cf77faa872061f24c244f598bc9b` на обоих. `SimulationRunner(allow_births=True)` совпал с хэшем раннера по умолчанию. `app.main` по-прежнему вызывает `run_pygame_demo(agent_count=args.agents)`. `tools/render_promo_media.py` не менялся; `max_frames=24` дал 24 кадра на обоих деревьях |
| 3 | `--measure-ticks` против `achieved` wall-режима | **Провал.** Дефект ниже |
| 4 | Честность прогрева | Пройдено. 60 s по умолчанию: `stop=budget`, память `231/270/288/1024`. `--warmup-sim-min 10`: `sim=600s stop=sim`. Предохранитель `--warmup-sim-min 10 --warmup-wall 1`: `stop=budget (wall fuse: --warmup-sim-min was not reached)`. Ёмкость 4: `stop=full` после 2 тиков. Ручной пример: `[10,40,20,30]` → min 10 / median 25 / max 40; `[3,7,5]` → 3 / 5 / 7 |
| 5 | `--seed` | Пройдено. `build_demo_runner(4, seed=1)` дважды: те же пол и геномы; seed 2 даёт другие геномы. Два CLI-прогрева seed 1 по 2 s оба напечатали память `4/8/13/1024`. Прогревы без seed по 1 s: `2/3/4`, затем `1/2/5` |
| 6 | `--no-births` | Пройдено по численности. На `main` прогрев 60 s без seed: 5 рождений, `n=9`. На ветке без seed, рождения включены: 5 рождений, `n=9`. На ветке `--no-births` 60 s: `n=4`, births 0, `pending=3`. Seed 2, 40 s: с рождениями `n=8` / 4 рождения; `--no-births` `n=4` / 0 рождений / `pending=4`. Принудительная беременность: с рождениями `n=5`; `allow_births=False` `n=2`, births 0, мать не беременна, 3 детёныша остаются в `pending_offspring_list`. Смерть при `allow_births=False` и energy 0: 1 смерть на тике 0. Действия и энергия взрослых совпали за 40 тиков seed 7, пока рождения не было. Побочка: minor, ниже |
| 7 | `--measure-ticks N` | Пройдено по числу тиков. `N=30` → 30 тиков; `N=5` → 5; `N=1` → 1; `N=0` → 0. `--help` и строка прогона: `measure-ticks applies to headless only; GUI uses --measure-wall`. Строки GUI по-прежнему брали `--measure-wall` |
| 8 | `--json PATH` | Пройдено. Файл — валидный JSON. Поля DoD-2 совпадают с текстом после округления печати: ticks 30, sim 4.9 против 4.9187, achieved 10.80 против 10.7955, agents 20, memory 21/28/35. Медиана 270.5 в JSON печатается как 270 (`:.0f`) |
| 9 | `wall_s` у `run_pygame_demo` | Пройдено. Срок ставится сразу перед `while running` (`app.py` после подготовки и `_update_snapshot()`). Новый тест с медленной подготовкой прошёл. `test_capped_pygame_loop_advances_simulation` прошёл. Под 12 пустыми циклами 10/10 capped-прогонов прошли на `main` и на ветке; 10/10 прогонов с медленной подготовкой прошли на ветке. `max_frames=24` без `wall_s` по-прежнему рисует 24 кадра |
| 10 | Новые тесты ×3 | Пройдено. `test_issue111_colony_timing.py` плюс capped pygame: 8 passed за 4.25 s, 4.18 s, 4.22 s. Самый долгий — сон `SysFont` 0.8 s × 3 (~3.1 s). Проверки смотрят fill stats, причину останова, число тиков, геномы seed, флаг рождений и продвижение цикла |
| 11 | Документация | Пройдено с мелким пробелом. Spec #53 §7 обновлён в EN и RU; фраза про RSS совпадает с кодом (стенд RSS не снимает). QA #53 не тронут. Формулировка лицензии в изменённых файлах совпадает с лицензией репозитория. §7 всё ещё пишет, что причина останова `full` или `budget`, и не называет `sim` |
| 12 | CI `pytest` на `0a7b8f39` | Пройдено. `success`, 2784 passed, 12 skipped |
| 13 | Заголовок и тело PR | Пройдено. Двуязычный заголовок, тело `## EN` затем `## RU`, строка `Closes #111` |

Команды DoD, эта ВМ:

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

Тот же прогон seed 1, 60 s, с `--no-births`: `agents 4->4 births=0`, память `236/256/288/1024`, 1× `0.99x`, 10× `9.90x`.

## Дефекты

### [major] `--measure-ticks` печатает нетроттлированную пропускную способность как `achieved`

- **Шаги**: 1) `python3 "Demo/Colony chinchillas/tools/bench_speed.py" --headless-only --agents 20 --seed 1 --no-births --measure-ticks 30 --warmup-sim-min 10` 2) Прочитать строку 1×. 3) Сравнить с wall-режимом: `--headless-only --agents 4 --seed 1` (1× `achieved 0.99x`).
- **Ожидалось**: `achieved` — simulated seconds / wall seconds catch-up в реальном времени, та же величина, что в wall-режиме и HUD «факт x». На 1× колония, которая успевает, должна дать около 1×. Режим тиков может менять условие останова на N тиков; кадры всё равно должны идти по wall-времени.
- **Факт**: 1× напечатал `ticks 30 wall 0.46s sim 4.9s achieved 10.80x (hud x1.00, frames 30)`. Цикл сделал 30 кадров так быстро, как позволил CPU. HUD остался на начальном `1.0`, потому что `note_sim_pace` ждёт ~0.5 s `real_dt`. Короткий зонд на 4 животных дал на 1× `achieved 51.61x` за 0.048 s wall. На 10× те же 30 тиков заняли 7.29 s и 10280 кадров, так что две скорости даже тактируются по-разному. Spec #53 §7 по-прежнему пишет, что achieved совпадает с HUD «факт x».
- **Где**: `Demo/Colony chinchillas/tools/bench_speed.py` `measure()`: в режиме тиков нет wall-дедлайна, `raw_frame_dt = 1e-6`, аккумулятор принудительно поднимается до полного шага, чтобы N тиков закончились без ожидания.
- **Severity**: major

### [minor] `--no-births` оставляет детёнышей в `pending_offspring_list`

- **Шаги**: 1) Прогреть `build_demo_runner(4, allow_births=False)` 60 s. 2) Посмотреть численность и `pending_offspring_list` матерей. Повторить с seed 2 на 40 s. 3) Поставить беременность как в `test_no_births_holds_population_when_birth_would_occur`.
- **Ожидалось**: численность остаётся стартовой; рождения не добавляются в колонию. После конца беременности самка не должна оставаться беременной.
- **Факт**: численность осталась 4, `total_births=0`. После беременности самка уже не беременна, а 3 детёныша (без seed, 60 s) или 4 (seed 2, 40 s) остались в `pending_offspring_list`, потому что вместе с `check_reproduction()` пропускается `_spawn_pending_offspring()`. Принудительная беременность: `n=2`, pending 3.
- **Где**: `Demo/Colony chinchillas/src/simulation_runner.py` `_tick_once`; сами роды по-прежнему идут в `ChinchillaAgent._give_birth`.
- **Severity**: minor

### [minor] Spec #53 §7 не называет `stop=sim`

- **Шаги**: Прочитать `Docs/specs/issue-53-ui-perf-memory.ru.md` §7 и запустить `--warmup-sim-min 10`.
- **Ожидалось**: причины останова в тексте совпадают с печатью: `full`, `budget`, `sim` и суффикс wall fuse.
- **Факт**: §7 пишет, что причина останова `full` или `budget`. Стенд печатает `stop=sim` и `(wall fuse: --warmup-sim-min was not reached)`.
- **Где**: `Docs/specs/issue-53-ui-perf-memory.en.md` и `.ru.md` §7.
- **Severity**: minor

## Рекомендации

- Тактировать `--measure-ticks` тем же wall-clock catch-up, что и wall-режим, либо печатать пропускную способность под другим именем и оставить `achieved` для отношения в реальном времени. Добавить тест, что `achieved` на 1× в режиме тиков близок к wall-режиму 1×.
- Либо не допускать детёнышей и не вызывать `_give_birth`, либо описать, что `--no-births` держит состав колонии, а детёныши остаются pending.
- Назвать `stop=sim` в spec #53 §7.
- В новых тестах сравнивать хэш траектории по умолчанию с `main`, а не только два прогона на одном дереве.

## Готовность к релизу

- нет

Путь демо по умолчанию и правка `wall_s` у pygame могут войти после того, как `achieved` у `--measure-ticks` будет либо тактирован, либо переименован. Пока таблица DoD в режиме тиков несравнима с таблицей скорости wall-режима.
