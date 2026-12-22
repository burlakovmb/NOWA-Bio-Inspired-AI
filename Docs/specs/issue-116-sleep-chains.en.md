# Issue #116, fix 2: temporal chains are formed with the same arithmetic, once per set of episodes

Russian: [issue-116-sleep-chains.ru.md](issue-116-sleep-chains.ru.md)

Part of #116. Baseline: `c23bb87` (main).

Code: `src/sleep.py` (`SleepManager._form_chains_from_recent`, new `_chain_contribution`). Test: `tests/test_issue_116_sleep_chains.py`. Results: [QA report](../qa/issue-116-sleep-chains.en.md).

---

## 1. Problem

Every sleep cycle calls `_form_chains_from_recent`. For each of 6 window lengths and each window of the flat event list of the last 50 episodes it walked all 50 episodes, rebuilt `path.signature()` of each to look for a shared event, and worked out again what the episode adds to `net_affect`. In a 60-minute colony run this function took 18–19 % of the time under CPython and 9–14 % under PyPy.

## 2. Solution

The model does not change: the same windows, the same episodes per window, the same sum in the same order, the same calls of `ChainMemory.add_or_update`.

- The signature of each episode is built once. For each event name a bit mask keeps the episodes that contain it.
- The episodes of a window are the union of the masks of its names. `net_affect` depends only on that set, so it is summed once per set and kept for the other windows with the same set.
- `_chain_contribution` holds the rule for one episode, moved out of the loop unchanged: the value of a `feedback:X` consequence, else the known reward, else the raw signed reward clipped to [-1, 1], else a tenth of the intensity; any other consequence adds nothing. Later the last step was removed: an episode with an unknown outcome adds 0. It is worked out once per episode.

The sum goes in the order of the episodes, because float addition is not associative. An episode is still worked out only when the first window needs it, so a broken episode raises at the same window, with the same chains already formed.

The event names must be hashable, as `ChainMemory` requires for its keys already. With an unhashable name the old function formed the chains before the first such window and then raised; now it raises before the first chain.

## 3. What stays as is

The parameters (`max_recent`, `min_len`, `max_len`), the return value, the chain memory and its forgetting (#86), the extra pass with `max_len=9`, and the division by the number of recent episodes.
