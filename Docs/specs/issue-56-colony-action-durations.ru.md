# Issue #56 — длительность действий колонии

English: [issue-56-colony-action-durations.en.md](issue-56-colony-action-durations.en.md)

Задача: [ #56 ](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/56). Только код демо. **Коммиты PR не правят `src/`.** Связанные QA: [часть 1](../qa/issue-56-part1-sleep-duration.ru.md), [часть 2](../qa/issue-56-part2-rate-relief.ru.md). Удержание похода к миске и поилке: [issue-80-colony-food-economy.ru.md](issue-80-colony-food-economy.ru.md).

Спека покрывает три последовательные части issue #56:

| Часть | PR | Ветка |
| --- | --- | --- |
| 1. Длина эпизода сна | [#134](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/134) | `team/issue-56-part1-sleep-duration` |
| 2. Облегчение и успокоение как скорость | [#140](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/140) | `team/issue-56-part2-rate-relief` |
| 3. `dust_bath` на `dustbath` | этот PR | `team/issue-56-part3-dust-bath` |

---

## 1. Проблема

В `Demo/Colony chinchillas/` несоциальные действия длились один тик. Еда и питьё снимали почти всю потребность за этот тик. Поля `duration` датасета колония не читала. Отдельного действия пылевой ванны не было. Сон шёл с `SLEEP_RECOVERY_DURATION_FACTOR = 22`. Успокоение groom и rest было импульсом за тик, поэтому 1x и 10x не совпадали.

Биология из задачи: пылевая ванна шиншилл порядка 10 мин ([doi:10.3758/bf03332734](https://doi.org/10.3758/bf03332734)). Время демо сжато примерно в 130 раз, ориентир колонии — **30–90 сим. с**.

---

## 2. Часть 1 — длина эпизода сна (PR #134)

`SLEEP_RECOVERY_DURATION_FACTOR` равен **9.0** (было 22.0). Восстановление на тике сна: `dt * 9.0`.

Поведение в текущем `main` после мержа:

- Тик входа в сон применяет только восстановление. Давление бодрствования на этом тике не добавляется, поэтому Process S `0.95` при `dt=0.1` остаётся живым.
- Тик, который пересекает `0.70` снизу, сохраняет порог входа и не откатывает значение ниже `0.70`.
- Сон по потребности открыт от входа до Process S `< 0.49`, пока его не прервут голод/жажда в полосе штрафа, `panic_hide` или смерть.
- При `ACTION_HOLD=True` рефлекс `panic_hide` снимает сон и выполняет `hide`.
- Удержание eat и drink сначала заканчивает выбранный эпизод, затем сон может его срезать. Поход к миске по-прежнему уступает сну.

QA раунда 2 на `f365a6f` зафиксировал **FAIL** по длине эпизода в живой колонии: bout основателей на сидах 1–4 всё ещё заканчивались около 120–129 с из-за полосы штрафа голода/жажды, ни один bout основателя не достиг 300 с. Смертность на этих сидах осталась 0. Часть 2 позже изменила облегчение еды и пробуждение из штрафа; эта спека фиксирует смерженные константы сна и числа QA и заново часть 1 не меряет.

Код: `Demo/Colony chinchillas/src/colony_agent.py`. Тесты: `Demo/Colony chinchillas/tests/test_issue_56_sleep_duration.py`.

---

## 3. Часть 2 — облегчение по скорости, успокоение, hold у ресурса (PR #140)

Удержанные `eat` и `drink` применяют `EAT_RELIEF` / `DRINK_RELIEF` и укус миски как `amount * dt / bout_duration`. Полный эпизод даёт одно облегчение и один укус при `dt=0.25`, `1.25` и `2.5`.

`groom_self` так же размазывает `stress=-0.05`, `valence=+0.05`. `rest` размазывает `stress=-0.03`. `ACTION_HOLD=False` сохраняет прежний разовый укус и импульс.

Часы выбранной еды стартуют только у миски или поилки. Поход bout не тратит. После прибытия `_action_hold_s` не меньше несъеденного остатка. Поход длиннее `TRAVEL_GOAL_TIMEOUT_S = 15` заканчивается. QA раунда 2 на `bd2f3d0` зафиксировал **FAIL**, потому что поход ещё тратил таймер hold; поздние коммиты того же PR (`4728edb`, мерж `325b654`) стартуют hold у ресурса. `tests/test_k02_decide_act_learn.py` фиксирует сид колонийной еды на `3`.

Пробуждение из полосы штрафа остаётся открытым, пока голод и жажда не упадут ниже availability. `_must_wake_to_drink_or_eat` по-прежнему будит голодающего спящего. Порог стресса за 300 с голода на 1x и 5x проверяет `test_issue_56_rate_relief.py`.

Код: `colony_agent.py`, `colony_action_durations.py`. Тесты: `test_issue_56_rate_relief.py`, `test_action_hold.py`.

---

## 4. Часть 3 — `dust_bath` (этот PR)

### 4.1 Действие, длительность, GUI

`dust_bath` входит в `base_abilities` колонии, группа `self_care`, как у `groom_self`. Он попадает в `COLONY_ACTIONS`.

`ACTION_REALIZATIONS["dust_bath"] = ("dust_bath",)`. Загрузчик объединяет диапазоны датасета. В файлах колонии теперь:

| Файл | Прежние duration `dust_bath` | Сейчас |
| --- | --- | --- |
| `chinchilla_realizations_basic.json` | `[10, 30]`, `[12, 30]` | `[30, 90]`, `[30, 90]` |
| `chinchilla_realizations_extended.json` | `[12, 30]` | `[30, 90]` |

Объединение ровно `(30, 90)`. Hold сэмплирует этот диапазон. В Python нет хардкода 30–90.

GUI: `ACTION_ANIMATIONS["dust_bath"] = "dustbath_loop"`, `ACTION_SFX["dust_bath"] = "rustling"`, `ACTION_VISUAL_ZONE_HINTS["dust_bath"] = ["dustbath"]`.

Новых habits и рефлексов, которые выбирают `dust_bath`, нет. Строки датасета уже используют контекст `env:dustbath_available` и параметр `drive: grooming`. Habits в `colony_agent_profile.json` не сеют правило grooming → `dust_bath`. `_build_context_events` добавляет `env:dustbath_available` только при свободном `dustbath_lock`, чтобы политика могла выучить этот признак.

### 4.2 Hold, поход, успокоение

Тот же шаблон hold у ресурса, что у eat/drink после PR #140:

1. Один раз выбрать длительность bout (`_ensure_hold_bout_duration`).
2. Идти к `dustbath`. Поход не увеличивает `_hold_bout_elapsed_s`. `TRAVEL_GOAL_TIMEOUT_S = 15`.
3. По прибытии `acquire_exclusive("dustbath")`. Часы hold и успокоение идут только пока этот агент держит lock.
4. Успокоение за полный bout задают именованные константы `DUST_BATH_CALMING_STRESS = -0.08`, `DUST_BATH_CALMING_VALENCE = 0.06`, `DUST_BATH_CALMING_INTENSITY = 0.35`. У `groom_self` это `-0.05` / `+0.05` / `0.3`. Числа пылевой ванны стоят на той же шкале аффекта и больше, потому что bout — отдельное действие комфорта, а не короткий груминг. Это **не** биологическое измерение. `_apply_affect_impulse` по-прежнему умножает на intensity, как у groom и rest. Итоговый спад не зависит от dt.

`ACTION_HOLD=False` даёт разовый импульс у купалки и не держит таймер hold.

### 4.3 Эксклюзивный lock

`dustbath_lock` уже был в `SharedResources`. Эта часть берёт его по прибытии и снимает, когда:

- bout закончился или прерван (`urgent_drink` / драйв жажды или голода, `panic_hide`, пробуждение);
- агент уходит из `dustbath` (`_set_position`);
- исполняемое действие больше не `dust_bath`;
- начинается сон по потребности или добровольный сон;
- агент умирает;
- save/load восстанавливает `dustbath_lock` вместе с остальным `SharedResources`. Старый сейв без hold `dust_bath` по-прежнему грузится (`restore_action_hold(None)`).

Если lock держит другой агент, `_try_acquire_resource` даёт ту же frustration, что у колеса. Животное снимает `dust_bath`, прерывает hold или не стартует его и отходит на `floor`, `house` или `corner`. Второго владельца нет. Ожидающий не держит hold `dust_bath` без владения lock.

`groom_self`, `play` и `rest` по-прежнему могут зайти в `dustbath`, пока lock свободен. Пока lock держит другой агент, эти случайные цели убирают `dustbath`. `_maybe_move_position` и другие случайные шаги к соседям тоже исключают `dustbath`, пока lock не свободен. Направленные походы через `_move_towards_any` берут тот же фильтр, включая `mount_display` к партнёру на купалке: ухаживающий не заходит на занятый `dustbath` и может шагнуть в другую соседнюю зону или ждать. Соседний скачок на `mate.position` в этом случае запрещён. Владелец `dust_bath` и претендент, идущий к свободной купалке, по-прежнему заходят. При захвате lock другие животные, уже стоящие в купалке, отходят, чтобы на тике не оставался гость без lock. Сон по потребности на onset снимает lock и сбрасывает hold `dust_bath` на том же тике. `panic_hide` телепортирует в `house` и на купалку не встаёт.

### 4.4 Тамагочи

У Тамагочи **свои** копии в `Demo/Tamagochi Chinchilla/Datasets/`. Там duration `dust_bath` по-прежнему `[10, 30]` и `[12, 30]`. Этот PR их не меняет.

Колонийный `colony_action_durations._dataset_dirs` ищет `Demo/Colony chinchillas/Datasets`, соседний `datasets` и `repo_root/datasets`. Папку Тамагочи он **не** читает.

`DatasetLoader` Тамагочи читает свои `Datasets/chinchilla_realizations_{basic,extended,advanced}.json`. `demo_action_realizer._build_pygame_command` берёт длительность из `ActionMetadata` в `Demo/Tamagochi Chinchilla/src/config.py` (`dust_bath`: `duration_min=10`, `duration_max=40`) и масштабирует `TIME_SCALE`, а не из поля JSON `duration`. Правка JSON колонии длительность Тамагочи не меняет. Тесты Тамагочи после правки датасета колонии остались зелёными.

### 4.5 Тесты

`Demo/Colony chinchillas/tests/test_issue_56_dust_bath.py`: диапазон загрузчика, естественный bout из датасета в `[30, 90]`, hold у купалки, часы похода, timeout похода, dt-инвариантное успокоение, эксклюзивный lock и отказ от занятой купалки, случайные шаги мимо занятой купалки, `mount_display` мимо занятой купалки, `mount_display` по-прежнему доходит до партнёра вне купалки, снятие при прерывании/уходе/сне/смерти/`urgent_feed`, save/load, старый сейв, `env:dustbath_available`, `action_hold=False`, выживание seed 42 / 1200 с и инвариант визитов без lock.

`tests/test_k01_colony_ablation.py` и `tests/test_qa_pr36_colony_core.py` удлиняют окно ухаживания ядра с 160 с до 200 с. Сид 11 по-прежнему даёт роды; hold `dust_bath` сдвинул первый mount на шаг 173.

---

## 5. Дальше

- Habits колонии по-прежнему не кладут `drive: grooming` на `dust_bath`. Обучение может использовать `env:dustbath_available`.
- Числа длины эпизода из QA части 1 здесь заново не мерялись.
- Issue #56 остаётся открытым, пока владелец его не закроет.
