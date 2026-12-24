# QA issue #111 — замеры скорости колонии

English: [issue-111-colony-timing.en.md](issue-111-colony-timing.en.md).

Ветка: `team/issue-111-colony-timing`.
PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/144
Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/111
База: `main` @ `78948d6790e28e2c9a8efd73b2e97ce03a752e95` (merge-base).
Код продукта не менялся. Merge не выполнялся.

## Раунд 1 (HEAD `0a7b8f39bf6506a9e0361fde964df55189a98b2b`)

Проверенный HEAD: `0a7b8f39bf6506a9e0361fde964df55189a98b2b`.

Машина: Linux, Python 3.12.3, pygame 2.6.1, pytest 9.2.0, 4 логических ядра. CI на `0a7b8f39`: GitHub Actions `pytest`, job [159535686130](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51614786295/job/159535686130), **2784 passed, 12 skipped**, 287.15 s. Полный набор локально не гонялся.

### Вердикт

**FAIL**

Ядро `src/` не тронуто. Траектории `SimulationRunner()` и `build_demo_runner()` по умолчанию совпадают с `main`. Отчёт прогрева, `--seed`, численность при `--no-births`, `--json`, `wall_s` после подготовки pygame и CI на месте.

`--measure-ticks` не держит реальное время. На команде DoD строка 1× напечатала `achieved 10.80x` (sim 4.9 s / wall 0.46 s, frames 30), HUD остался `x1.00`. В wall-режиме 1× на том же стенде около `0.99x`. Это не одна и та же величина `achieved`.

### Покрытие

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

### Дефекты

#### [major] `--measure-ticks` печатает нетроттлированную пропускную способность как `achieved`

- **Шаги**: 1) `python3 "Demo/Colony chinchillas/tools/bench_speed.py" --headless-only --agents 20 --seed 1 --no-births --measure-ticks 30 --warmup-sim-min 10` 2) Прочитать строку 1×. 3) Сравнить с wall-режимом: `--headless-only --agents 4 --seed 1` (1× `achieved 0.99x`).
- **Ожидалось**: `achieved` — simulated seconds / wall seconds catch-up в реальном времени, та же величина, что в wall-режиме и HUD «факт x». На 1× колония, которая успевает, должна дать около 1×. Режим тиков может менять условие останова на N тиков; кадры всё равно должны идти по wall-времени.
- **Факт**: 1× напечатал `ticks 30 wall 0.46s sim 4.9s achieved 10.80x (hud x1.00, frames 30)`. Цикл сделал 30 кадров так быстро, как позволил CPU. HUD остался на начальном `1.0`, потому что `note_sim_pace` ждёт ~0.5 s `real_dt`. Короткий зонд на 4 животных дал на 1× `achieved 51.61x` за 0.048 s wall. На 10× те же 30 тиков заняли 7.29 s и 10280 кадров, так что две скорости даже тактируются по-разному. Spec #53 §7 по-прежнему пишет, что achieved совпадает с HUD «факт x».
- **Где**: `Demo/Colony chinchillas/tools/bench_speed.py` `measure()`: в режиме тиков нет wall-дедлайна, `raw_frame_dt = 1e-6`, аккумулятор принудительно поднимается до полного шага, чтобы N тиков закончились без ожидания.
- **Severity**: major

#### [minor] `--no-births` оставляет детёнышей в `pending_offspring_list`

- **Шаги**: 1) Прогреть `build_demo_runner(4, allow_births=False)` 60 s. 2) Посмотреть численность и `pending_offspring_list` матерей. Повторить с seed 2 на 40 s. 3) Поставить беременность как в `test_no_births_holds_population_when_birth_would_occur`.
- **Ожидалось**: численность остаётся стартовой; рождения не добавляются в колонию. После конца беременности самка не должна оставаться беременной.
- **Факт**: численность осталась 4, `total_births=0`. После беременности самка уже не беременна, а 3 детёныша (без seed, 60 s) или 4 (seed 2, 40 s) остались в `pending_offspring_list`, потому что вместе с `check_reproduction()` пропускается `_spawn_pending_offspring()`. Принудительная беременность: `n=2`, pending 3.
- **Где**: `Demo/Colony chinchillas/src/simulation_runner.py` `_tick_once`; сами роды по-прежнему идут в `ChinchillaAgent._give_birth`.
- **Severity**: minor

#### [minor] Spec #53 §7 не называет `stop=sim`

- **Шаги**: Прочитать `Docs/specs/issue-53-ui-perf-memory.ru.md` §7 и запустить `--warmup-sim-min 10`.
- **Ожидалось**: причины останова в тексте совпадают с печатью: `full`, `budget`, `sim` и суффикс wall fuse.
- **Факт**: §7 пишет, что причина останова `full` или `budget`. Стенд печатает `stop=sim` и `(wall fuse: --warmup-sim-min was not reached)`.
- **Где**: `Docs/specs/issue-53-ui-perf-memory.en.md` и `.ru.md` §7.
- **Severity**: minor

### Рекомендации

- Тактировать `--measure-ticks` тем же wall-clock catch-up, что и wall-режим, либо печатать пропускную способность под другим именем и оставить `achieved` для отношения в реальном времени. Добавить тест, что `achieved` на 1× в режиме тиков близок к wall-режиму 1×.
- Либо не допускать детёнышей и не вызывать `_give_birth`, либо описать, что `--no-births` держит состав колонии, а детёныши остаются pending.
- Назвать `stop=sim` в spec #53 §7.
- В новых тестах сравнивать хэш траектории по умолчанию с `main`, а не только два прогона на одном дереве.

### Готовность к релизу

- нет

Путь демо по умолчанию и правка `wall_s` у pygame могут войти после того, как `achieved` у `--measure-ticks` будет либо тактирован, либо переименован. Пока таблица DoD в режиме тиков несравнима с таблицей скорости wall-режима.

## Раунд 2 (HEAD `e13ab270ff2664ffef7227763332722ccc5272a2`)

Проверенный HEAD: `e13ab270ff2664ffef7227763332722ccc5272a2`.
Машина: Linux, Python 3.12.3, pygame 2.6.1, pytest 9.2.0, 4 логических ядра. CI на `e13ab270`: GitHub Actions `pytest`, job [159551854972](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/actions/runs/51619601297/job/159551854972), **2786 passed, 12 skipped**, 296.40 s. Полный набор локально не гонялся. Тесты демо колонии: **444 passed** за 87.33 s.

### Вердикт

**PASS**

Дефекты раунда 1 D1–D4 на этом HEAD закрыты. `--measure-ticks` идёт тем же catch-up реального времени, что и wall-режим, и останавливается ровно после N тиков. `--no-births` блокирует зачатие, оставляет `pending_offspring_list` пустым и держит численность. Spec #53 §7 называет `full` / `budget` / `sim` и wall fuse в EN и RU. Закреплённый хэш seed 7 `fb015f80…` совпадает с `main` и падает, если траекторию 2.5 s удлинить. Ядро `src/` не тронуто. Траектории по умолчанию совпадают с `main`.

### Покрытие

- сценарии: 17 пройдено / 0 провалено / 0 не запускалось

Проверки раунда 1 № 1–13 повторены, плюс закрытие D1–D4.

| # | Проверка | Результат |
| --- | --- | --- |
| 1 | `git diff --stat origin/main...HEAD -- src/` | Пройдено. Пусто. Diff — 9 файлов в `Demo/Colony chinchillas/` и `Docs/` |
| 2 | Траектория по умолчанию бит-в-бит с `main` | Пройдено. Отпечаток issue #53, seed 7, 3 агента, 2.5 s, `time.time` заморожен на `1700000000`: SHA-256 `fb015f809c7310c0ca90349ee261b383b40ca2dcf4cc0cde0a32a75ac5316499` на обоих деревьях, дважды, и с живыми часами. Seed 14, 4 зрелых агента, 180 s: `f1a2f9773a8d5344421343b1a7f0059e275b3402660e486218d455887db40dc6` на обоих; `allow_births=True` совпадает с раннером по умолчанию. `build_demo_runner(4)` при `random.seed(12345)` и `random.Random()`, подменённом на seed 12345, 5 s: `b998be7496851c886c7d160610f495442a665abe454dd5d1bfe87a6be0a4bf8b` на обоих, дважды. Префиксы раунда 1 `63af1e32…` / `b0b0637c…` / `d19f2e27…` — другая сериализация; метод закреплённого теста — отпечаток issue #53. `app.main` по-прежнему вызывает `run_pygame_demo(agent_count=args.agents)`. `tools/render_promo_media.py` не менялся; `max_frames=24` дал 24 кадра |
| 3 | `--measure-ticks` против `achieved` wall-режима | Пройдено. См. D1 |
| 4 | Честность прогрева | Пройдено. 60 s по умолчанию: `stop=budget`, память `229/266/287/1024`. `--warmup-sim-min 10`: `sim=600s stop=sim`. Предохранитель `--warmup-sim-min 10 --warmup-wall 1`: `stop=budget (wall fuse: --warmup-sim-min was not reached)`. Ёмкость 4: `stop=full` при `sim=58s`, память `3/4/4/4`. Ручной пример: `[10,40,20,30]` → 10 / 25 / 40; `[3,7,5]` → 3 / 5 / 7 |
| 5 | `--seed` | Пройдено. Seed 1 дважды: те же пол и геномы; seed 2 даёт другие геномы; два сборщика без seed различаются. Два CLI-прогрева seed 1 по 2 s оба напечатали память `4/8/13/1024`. Прогревы без seed по 1 s: `3/4/5`, затем `2/3/3` |
| 6 | `--no-births` | Пройдено. Прогрев `tick(2.5)` как у стенда: `main` без seed, 60 s wall, `n=12` / 8 рождений; ветка с рождениями `n=9` / 5 рождений; ветка `--no-births` `n=4` / 0 рождений / pending 0 / беременных 0. Seed 2, 40 s wall: с рождениями `n=8` / 4 рождения; `--no-births` `n=4` / 0 / pending 0 / беременных 0. Принудительная беременность: с рождениями `n=5` / 3 рождения; `allow_births=False` `n=2`, pending пуст, не беременна; повторный `_start_pregnancy` остаётся закрыт. Смерть при energy 0: 1 смерть. См. D2 |
| 7 | `--measure-ticks N` | Пройдено. `N=30` → 30; `N=5` → 5; `N=1` → 1; `N=0` → 0. `--help` и строка прогона по-прежнему говорят, что флаг только для headless |
| 8 | `--json PATH` | Пройдено. Валидный JSON. Прогон DoD в режиме тиков: ticks 30, sim 6.939 против печати 6.9, achieved 0.9956 против печати 1.00, agents 20, память min/median/max 24/29.5/36 печатается как 24/30/36 |
| 9 | `wall_s` у `run_pygame_demo` | Пройдено. Срок по-прежнему ставится сразу перед `while running`. Под 12 пустыми циклами: capped 10/10 на `main` и на ветке; медленная подготовка 10/10 на ветке. `max_frames=24` без `wall_s` дал 24 кадра |
| 10 | Новые тесты ×3 | Пройдено. `test_issue111_colony_timing.py` плюс `test_issue53_trajectory_and_gui.py`: 12 passed за 4.83 s, 4.98 s, 4.79 s. `test_reproduction.py` и `test_issue24_silent_failures.py`: 20 passed за 0.56 s |
| 11 | Документация | Пройдено. Spec #53 §7 в EN и RU называет `full` / `sim` / `budget`, суффикс wall fuse, реальное время `--measure-ticks` и сброс pending при `--no-births`. Фраза про RSS совпадает с кодом. QA #53 не тронут. В изменённой спеке нет формулировки «open source» |
| 12 | CI `pytest` на `e13ab270` | Пройдено. `success`, 2786 passed, 12 skipped |
| 13 | Заголовок и тело PR | Пройдено. Двуязычный заголовок, тело `## EN` затем `## RU`, строка `Closes #111`. Примеры стенда в теле — реальные тактированные прогоны (`1.00x` / `9.77x` и `1.00x` / `9.97x`); эта ВМ напечатала `1.00x` / `9.76x` и `1.00x` / `9.93x` |
| D1 | Режим тиков тактирован как wall-режим | Пройдено. `raw_frame_dt = 1e-6` и форс аккумулятора сняты. DoD на 20 животных: 1× `achieved 1.00x` (sim 6.9 s / wall 6.97 s, 34874 кадра); 10× `9.76x`. Зонд на 4 животных: 1× `1.00x` (sim 2.5 s / wall 2.50 s); 10× `9.93x`. Wall-режим на том же стенде: 1× `0.99x`, 10× `9.90x` |
| D2 | Нет хвоста беременности и pending | Пройдено. Принудительные и естественные прогоны `--no-births` держат pending 0 и беременных 0. `_start_pregnancy` и `_give_birth` выходят при ложном `allow_births`; `_discard_blocked_births` чистит остатки |
| D3 | Spec #53 §7 | Пройдено. EN и RU совпадают друг с другом и с печатью |
| D4 | Закреплённый хэш по умолчанию | Пройдено. Тест ждёт `fb015f80…`. Тот же digest на `main`. Замена `run_for(2.5)` на `2.75` уронила тест (`2764afd8…`); после восстановления файл снова прошёл. Замороженные и живые часы на этой ВМ дали `fb015f80…` |

Команды DoD, эта ВМ:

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

Тот же прогон seed 1, 60 s, с `--no-births`: `agents 4->4 births=0`, память `224/260/284/1024`, 1× `0.99x`, 10× `9.91x`.

`test_measure_ticks_1x_achieved_near_realtime` двигает поддельные часы на 0.0005 s за вызов `perf_counter` и напечатал achieved `0.9965` за 8 тиков. Тот же замер на настоящих часах тоже дал `0.9965`. Под 12 пустыми циклами тест прошёл 3/3. Коридор 0.5–1.5 широкий; проверка нагрузки — реальные прогоны DoD.

### Дефекты

Открытых нет. D1, D2 и D3 раунда 1 закрыты. D4 есть в тестах.

На строке 10× с 4 животными в режиме тиков HUD напечатал `x9.21`, а `achieved` был `9.93x`. Строка 10× с 20 животными напечатала HUD `x10.00`. Сам `achieved` в обоих режимах — sim/wall. Это запаздывание HUD дефектом не считается.

### Рекомендации

- Оставить `--measure-ticks` на пути реального времени; не возвращать dt кадра `1e-6`.
- По желанию: сузить тест achieved на поддельных часах или проверять ещё и wall-время, а не только коридор 0.5–1.5.
- По желанию: закрепить отпечаток seed 14 на 180 s рядом с seed 7.

### Готовность к релизу

- да

`achieved` в режиме тиков сравним с wall-режимом. `--no-births` больше не оставляет pending-детёнышей. Spec §7 совпадает с печатью. CI `pytest` на `e13ab270` успешен.
