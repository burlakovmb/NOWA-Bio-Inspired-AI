# QA — issue #115: memory rollout walks stored episode order

Russian: [issue-115-memory-rollout.ru.md](issue-115-memory-rollout.ru.md)

Issue: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/issues/115. PR: https://github.com/burlakovmb/NOWA-Bio-Inspired-AI/pull/133 (draft). Branch: `team/issue-115-memory-rollout`. Head: `30c7e513044eaf233b4620a5cd6d3817bb1179b1`. Base: `main` `a3f1db10efadea0470bfa8000d43593c13d41c23`.

Machine: Linux, CPython 3.12.3, pytest 9.2.0. `NOWA_STRICT_LEARNING=1` as in `tests/conftest.py`. Product code was not changed. The full suite and `gh pr checks --watch` were not run.

Agreed fix: Variant A. An ephemeral index `(trajectory_id, episode_step) -> Experience` is built from the last `planning_memory_scan` episodes. `_estimate_rollout_value` uses an explicit `next_experience` when it is set, otherwise `(trajectory_id, episode_step + 1)`. Planning does not write `next_experience` and does not mutate `Experience` or hippocampus memory (`Docs/spec_deliberative_planning_v2`, section 2).

## Verdict

**PASS**

On recorded episodes, `next_experience` stays `None`. The memory rollout then follows stored `(trajectory_id, episode_step)` order. Depth `1` / `3` / `6` and discount `0.0` / `0.5` / `0.95` change `_estimate_rollout_value`. With imagination off, `_apply_deliberative_planning` changes with depth and discount. `terminal=True` closes the trajectory. A missing `episode_step + 1` breaks the chain. Independent `vc-lesson:*` episodes with `episode_step=0` are not joined. `save_agent` → `load_agent` keeps the multi-step value, and loaded `next_experience` stays `None`. `AGENT_STATE_SCHEMA_VERSION` stays `1`. Golden fixtures #96 are not in the diff, and `test_issue_96_golden` passed.

## Coverage

- scenarios: **12 passed / 0 failed / 2 not run**

| # | Scenario | Result |
| --- | --- | --- |
| 1 | Diff `a3f1db1..30c7e51` | Pass. Three files, `+361/-10`: `src/agent.py`, `tests/test_deliberative_planning_spec_011.py`, `tests/test_issue_115_memory_rollout.py`. `src/` only adds the ephemeral index and the `step + 1` walk. No write to `next_experience`. No hippocampus mutation. `AGENT_STATE_SCHEMA_VERSION` and golden #96 fixtures are untouched |
| 2 | Targeted pytest | Pass. `236 passed in 19.86s` |
| 3 | Real cycle `Agent.step(decision_only=True)` + `commit_executed_transition`, delayed reward | Pass. 18 stored episodes, all with `next_experience is None`, a string `trajectory_id`, and an `int` `episode_step`. Rest values: depth 1 = `0.0`; depth 3 / gamma `0.0` = `0.0`; gamma `0.5` = `0.4`; gamma `0.95` = `0.76`. Depth 6 equals depth 3 on that two-step chain. A four-step chain reaches `0.8` only at depth 6 (`0.6859`) |
| 4 | `_apply_deliberative_planning`, imagination off | Pass. Depth 1 prefers `eat` (`0.400` vs `0.300`). Depth 3 and 6 prefer `rest` (`0.414` vs `0.300`). Gamma `0.0` prefers `eat`; gamma `0.95` prefers `rest`. Hippocampus identities, rewards, trajectory fields, and unset `next_experience` stay the same after planning. No index is stored on the agent |
| 5 | `terminal=True` closes the trajectory | Pass. Two terminal steps get `traj-1` and `traj-2`, both `episode_step=0`. Rollout from the first stays `0.0`. A non-terminal step keeps the same id and steps `0` then `1`, value `0.76` |
| 6 | Missing step / eviction | Pass. Steps `0` and `2` without `1`: value `0.0`. Manual removal of step 1: value `0.0`. After the middle episode left hippocampus while steps `0` and `2` remained, value `0.0`. Naive capacity fill kept the chain because eviction ranks by salience, not by FIFO |
| 7 | Independent VC lessons `vc-lesson:1`, `vc-lesson:2`, `episode_step=0` | Pass. Rollout from the first lesson stays `0.0`. Control: the same lesson id with steps `0` then `1` yields `0.76` |
| 8 | `save_agent` → `load_agent` | Pass. 18 loaded episodes, `next_experience is None`, trajectory fields restored. Rest depth 3 value `0.76` before and after. Loaded planning still prefers `eat` at depth 1 and `rest` at depth 3. Saved document `schema_version` is `1` |
| 9 | Boundaries | Pass. `episode_step=True` / `False`, `episode_step=None`, empty or `None` `trajectory_id`: no chain. `planning_memory_scan=0` uses the existing floor of 16 and does not crash. A `next_experience` cycle stops and counts each node once (`0.29`). Duplicate `(trajectory_id, episode_step)` keeps the later episode (`0.76`). Explicit `next_experience` wins over the trajectory (`0.095` vs `0.76`). Direct `_estimate_rollout_value` without an index matches the explicit index (`0.76`) |
| 10 | Test 1 checks the chain | Pass. With the trajectory link, one-step `eat` `0.2` beats one-step `rest` `0.0`, multi-step `rest` `0.76` beats `eat`, planner prefers `rest` (`0.567` vs `0.433`). Without the link, multi-step `rest` stays `0.0` and the planner prefers `eat` (`0.567` vs `0.433`). The old unlinked setup with a `rest` tail of `0.8` still has one-step max `0.8` |
| 11 | Spec constraints | Pass. Index is local to the planning call. Only existing `Experience` objects are used. `src/` has no assignment to `next_experience` |
| 12 | Biological reading of `src/` | Pass. The walk uses order already stored on the episode (`trajectory_id`, `episode_step`). Planning does not rewrite memory |

Not run, on purpose:

- The full repository suite. CI on PR #133 runs it.
- `gh pr checks --watch`.

Targeted pytest (`python3 -m pytest -q --no-header -p no:warnings`):

- `tests/test_deliberative_planning_spec_011.py`
- `tests/test_issue_115_memory_rollout.py`
- hippocampus: `tests/test_hippocampus.py`, `tests/test_hippocampus_2_0.py`, `tests/test_issue17_hippocampus_differential.py`, `tests/test_issue17_hippocampus_exactness.py`
- sleep: `tests/test_sleep_consolidation.py`, `tests/test_sleep_replay_storage.py`, `tests/test_sleep_replay_td_bg.py`, `tests/test_issue85_sleep_choice_and_freeze.py`, `tests/test_issue9_sleep_value_replay.py`, `tests/test_qa_pr35_sleep_learning.py`, `tests/test_qa_pr40_sleep_consolidation.py`, `tests/test_issue10_bg_sleep_learning.py`
- storage / save-load: `tests/test_agent_lifetime_save_load.py`, `tests/test_issue_87_save_agent_components.py`, `tests/test_save_load_affect.py`, `tests/test_value_layer_storage.py`, `tests/test_stability_monitoring_storage.py`, `tests/test_semantic_emotions_storage.py`, `tests/test_affective_space_storage.py`, `tests/test_conflict_arbitration_storage.py`, `tests/test_emotional_expectations_storage.py`, `tests/test_emotional_memory_narratives_storage.py`, `tests/test_emotional_regulation_storage.py`, `tests/test_chains_save_load.py`, `tests/test_check_save.py`
- VC: `Demo/Virtual company/tests/test_lesson_trajectories.py`, `Demo/Virtual company/tests/test_body_lessons.py`, `Demo/Virtual company/tests/test_issue_96_golden.py`

Independent probe (not committed): 70 checks passed, 0 failed, 1 note. A follow-up probe then removed the middle episode from hippocampus and confirmed the chain break. The note does not fail a scenario.

## Defects

No blocking defects.

## Recommendations

- `planning_memory_scan=0` still scans 16 episodes. That floor was already in `_apply_deliberative_planning`; the new helper copies it. Worth documenting if a later spec wants `0` to mean “scan nothing”.
- Hippocampus capacity eviction ranks by salience. A short fill of a tiny memory kept the delayed-reward chain. The chain-break rule still holds whenever `episode_step + 1` is absent.
- At gamma `0.5`, rest rollout is `0.4`, but in this delayed-reward setup the planner still ranked `eat` above `rest`. Q uses `gamma * rollout`, so a mid discount need not flip the action. Depth 1 vs 3 at gamma `0.95` does flip it.
- Duplicate keys in the scan window keep the later episode, as the PR states. Hosts that append two episodes with the same `(trajectory_id, episode_step)` should treat that as a collision.
- Episodes outside the planning scan window are not joined by the lazy index. That matches the window planning already reads.

## Release readiness

- Yes. Variant A holds on `30c7e51`. PR #133 was left as a draft and was not merged.
