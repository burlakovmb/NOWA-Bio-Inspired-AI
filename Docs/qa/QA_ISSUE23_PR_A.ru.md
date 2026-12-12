# Отчёт QA — Issue #23 PR-A (документы и уборка)

English version: [QA_ISSUE23_PR_A.en.md](QA_ISSUE23_PR_A.en.md)

Объём: только пункты 1, 3 и 5 задачи #23.

## Что проверено

| Пункт | Результат |
|-------|-----------|
| README: эпигеном как ламаркистский вариант; при рождении в колонии передаётся только геном | По спеке владельца |
| Доки колонии: сигналы роя спящие (внешние наблюдения; социальное влияние — крики и заражение страхом) | `SPEC_ColonySwarmBridge`, `IMPLEMENTATION_DESCRIPTION`, `COLONY_SPEC` |
| Удалён вызов `swarm.update_ecology` из `SimulationRunner` | `simulation_runner.py`; метод моста сохранён |

## Команды и результаты

Из корня репозитория:

```bash
# Совпадение траектории (sim-clock), сиды 3 и 6, 12 мин, 12 животных
for s in 3 6; do
  python3 tools/bench_issue_28_colony.py --first-seed "$s" --seeds 1 --animals 12 --minutes 12 --sim-clock
done
```

До и после снятия `update_ecology` с исполнителя (сравнение на ветке `team/issue-23-pr-a-docs`):

| seed | deaths | births | digest |
|------|--------|--------|--------|
| 3 | 0 | 0 | `53190f050d85a4b6` |
| 6 | 0 | 0 | `35344ab9a61b904e` |

Дайджесты и демография совпали.

```bash
pip install -r requirements-dev.txt
python3 -m pytest -q --no-header -p no:warnings "Demo/Colony chinchillas/tests"
```

Результат: **353 passed**.

```bash
python3 tools/check_markdown_links.py 2>&1 | tail -n 1
```

Результат: **204 broken relative link(s)** (как на `main`; новых битых ссылок PR не добавил).

## Замечания

- `swarm.update_signals()` в `SimulationRunner.tick` оставлен; снятие вызова — открытый вопрос к владельцу (AleChief).
- Статья не менялась (пункт 1).