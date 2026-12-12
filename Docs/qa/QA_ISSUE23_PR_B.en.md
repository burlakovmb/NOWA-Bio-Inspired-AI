# QA — issue #23 PR-B: `selection_count` and Tamagotchi

Branch: `team/issue-23-pr-b-selection-count` (base `44000ab`).
Spec: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/23#issuecomment-7521420610 (points 7 and 8).
Scope: the known-outcome counter in `src/agent.py`, the Tamagotchi double count in `Demo/Tamagochi Chinchilla/src/main.py`, and the meaning of `selection_count` in the basal-ganglia docs. Points 1–6, Virtual company, and the files of open PR #118 were not edited.

## Verdict

**PASS**

`selection_count` increments once per episode and action. A revised rating of the same pair does not increment. A changed action increments only the new channel. An empty action and `NO_ACTION` do not count. `bg_sleep_memories` is not written. An old save that lacks `bg_outcome_slots` and the channel counter fields loads. A historical slot `(action, index)` still dedups when the sleep-log row is absent. A finished Tamagotchi chain counts once when the core commit returns a result, still counts once when the host is missing, and an owner rating still counts once. Stable Go, NoGo, and habit weights do not move while awake.

## Pytest

| Suite | Result | Time |
| --- | --- | --- |
| `tests/test_issue23_pr_b_selection_count.py` and `Demo/Tamagochi Chinchilla/tests/test_issue23_selection_count.py` | **12 passed** | 0.83 s |
| `tests/test_issue13_two_tier.py`, `tests/test_qa_pr37_labile_layer.py`, `tests/test_basal_ganglia.py`, `tests/test_issue10_bg_sleep_learning.py`, `Demo/Tamagochi Chinchilla/tests/test_two_tier_host.py` | **73 passed** | 1.44 s |

Both runs used `NOWA_STRICT_LEARNING=1`. No `WakingLearningError`. The new tests ran under Python 3.13 (the interpreter that has pytest in this environment). The seed gate below ran under system Python 3.12.

## Gate G-B

Factory agents, `GenomeVector.random(Random(seed))`, actions `eat` / `rest` / `hide` / `play`, 40 waking steps with a known reward, seeds 1, 2, and 7. `random.seed(seed)` and `agent._rng.seed(seed)` were set on both sides. The factory does not pass `rng_seed`, so the thalamic gate otherwise draws from the unseeded global `random` module and two unseeded runs differ even before this change.

Action sequences match the pre-change run on all three seeds. Stable weights stay `(0.5, 0.5, 0.0)`. `bg_sleep_memories` stays empty. Counts after the 40 steps are non-zero (seed 1: eat 9, hide 11, play 10, rest 10).

## Checklist

1. One `commit_executed_transition` increments `selection_count` and `success_count` by 1. The same rating returns before another count. A changed rating (`-2`) does not increment and does not move `success_count` / `failure_count`.
2. Changing the episode's action increments the new channel only. The previous count stays.
3. `""` and `NO_ACTION` leave the counters and `_bg_outcome_slots` untouched.
4. Two calls with no episode id increment twice and store no slot.
5. A save with `bg_outcome_slots` and the channel counter fields removed loads. `selection_count` comes back as 0. A later commit counts once.
6. A saved slot `["eat", 4]` loads as `("eat", 4)` and dedups with an empty sleep log. A later action change counts `rest` once.
7. Tamagotchi: one finished `eating_and_grooming` chain with a live host increments the shared channel by 1, the core result is non-empty, and the gate `last_outcome` is still recorded. With `nowa = None` the demo increment remains and the count is still +1. One owner rating flushed under `learning_allowed()` is +1.

## Notes

- The counter is bookkeeping. `ActionChannel.record_outcome` writes `selection_count`, `success_count`, `failure_count`, and `last_outcome`. It does not assign `go_weight`, `nogo_weight`, or `habit_strength`, so `NOWA_STRICT_LEARNING=1` does not raise.
- New slots are stored as `(action_id, -1)`. `-1` is not a `bg_sleep_memories` index. The tuple length stays 2, which is what save and load already expect. An old slot with a real index still loads and still suppresses a second count of that action.
- `Agent.sleep` still clears `_bg_outcome_slots`. A rating of the same episode after that clear increments again. The spec says to keep that clear.
- `_remember_bg_outcome` is still in the file and is not called from the waking path. `deep_sleep` still does not call `_consolidate_bg_outcome_cache`.
