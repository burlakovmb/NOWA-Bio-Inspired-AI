# Отчёт QA — Issue #23 пункт 3 (убрать проход сигналов роя из такта колонии)

English version: [QA_ISSUE23_P3.en.md](QA_ISSUE23_P3.en.md)

Объём: только пункт 3 задачи #23. Решение владельца: [комментарий от 2026-12-12](https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/23#issuecomment-7652764164). #121 в эту правку не входит.

## Что проверено

| Пункт | Результат |
|-------|-----------|
| `SimulationRunner._tick_once` больше не вызывает `swarm.update_signals()` | Удалено из `Demo/Colony chinchillas/src/simulation_runner.py` |
| `ColonySwarmBridge.update_signals` и `test_bridge_update_signals_delivers_payload` | Без изменений |
| Ядро `src/` (`swarm.py`, `Agent.observe_external_input`, слой внешнего взаимодействия) | Не трогалось |
| Документы: колония проход не выполняет; метод моста остаётся; социальное восприятие — зоны и сигнал тревоги (`ChinchillaAgent._perceive`, `_perceive_alarm_calls`); расширение — #121 | `SPEC_ColonySwarmBridge`, `IMPLEMENTATION_DESCRIPTION`, `COLONY_SPEC`, оба языка. Формулировка PR #119, что исполнитель сохраняет вызов, заменена, а не повторена |
| README колонии | В `Demo/Colony chinchillas/` README нет |
| Тест раннера | Теста, что раннер вызывает `update_signals`, не было. Добавлен `test_runner_tick_does_not_call_update_signals` |

## Команды и результаты

Из корня репозитория. Дайджест — зона и действие каждого животного на каждом тике (`tools/bench_issue_28_colony.py`).

```bash
python3 tools/bench_issue_28_colony.py --first-seed 1 --seeds 1 --animals 12 --minutes 2 --sim-clock
```

До и после снятия вызова (то же дерево, часы симуляции):

| сид | животных | минуты | смерти | рождения | дайджест |
|-----|----------|--------|--------|----------|----------|
| 1 | 12 | 2 | 0 | 0 | `d9627659243639c8` |

Обе строки совпали, включая остальные поля бенча (`mean_stress` 0,0057, `food_intake` 0,072, `scares` 1, `reaction_s_median` 0,1, `heard_share` 1,0, `cascade_mean` 0, `flee_s_median` 0,2, `fled` 1).

```bash
python3 -m pytest -q --no-header -p no:warnings "Demo/Colony chinchillas/tests"
```

Результат: **354 passed** за 108,46 с.

## Замечания

- Теста, что раннер не вызывает `update_ecology`, нет; новый тест закрывает просьбу, аналога для копирования не нашлось.
- Другие сиды, прогоны со смертями и прогоны дольше 45 минут остаются на последующий QA по #23, как оставил владелец.
