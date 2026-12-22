# Issue #116, правка 1: мост колонии хранит смещения сверх восьмого места

English: [issue-116-overflow-offset.en.md](issue-116-overflow-offset.en.md)

База: `c23bb87` (main). Только демо колонии, `src/` не затронут.

Код: `Demo/Colony chinchillas/src/colony_swarm_bridge.py`, `tools/bench_issue_112_colony.py`. Тест: `Demo/Colony chinchillas/tests/test_colony_swarm_bridge.py`. Результаты: [отчёт QA](../qa/issue-116-overflow-offset.ru.md).

---

## 1. Проблема

В зоне 8 фиксированных мест. Для каждого животного сверх восьмого `_overflow_offset` строил `random.Random(str)`, а `sync_positions` идёт дважды за тик. Сид-строка хешируется SHA-512, а в `random` под PyPy он на чистом Python. В прогоне колонии на 60 минут `sync_positions` занимал 27 % времени под PyPy и 4 % под CPython.

## 2. Решение

Смещение зависит только от животного, зоны и номера, поэтому `ColonySwarmBridge` его хранит: `_overflow_offsets` сопоставляет животному его смещения по зоне и номеру. Смещение вычисляется один раз, с той же сид-строкой, что и раньше. `remove_agent` удаляет смещения животного, поэтому хранилище не переживает животных колонии. Окно колонии уже хранит свои смещения так же (`colony_gui/cage_view.py`).

В `tools/bench_issue_112_colony.py` был кэш этих смещений с пометкой «временный, пока не закрыт #116». Он убран вместе с `--no-offset-cache` и полем `offset_cache`. Отпечатки не меняются. Прогон под PyPy дерева старше этой правки на этом стенде теперь медленнее; это записано в ограничениях `Docs/specs/issue-124-bench-workflow.ru.md`.

## 3. Не входит в правку

- Остальные попарные циклы, названные в issue.
- `_unknown_zone_offset`: он вызывается только для зоны, которую мост не знает.
