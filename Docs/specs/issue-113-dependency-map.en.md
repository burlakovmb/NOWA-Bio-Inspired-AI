# Issue #113 — a generated dependency map of the code

Russian: [issue-113-dependency-map.ru.md](issue-113-dependency-map.ru.md)

Baseline: `96e9c89` (`main`).

Code: `tools/depmap.py` (commands, reports, page), `tools/depmap_scan.py` (the static scan), `tools/depmap_page.html` (page template), `tools/depmap_saveload.py` (what a save loses). Workflow: `.github/workflows/dependency-map.yml`. Tests: `tests/test_depmap.py`. Nothing in `src/` or `Demo/` changes.

---

## 1. Problem

Modules of the core depend on each other in two ways. Imports are visible at the head of a file. Attributes are not: `sleep.py` reads fields of `Agent` and never imports `agent.py`, because the agent passes itself in. Whoever changes a field has to find its readers by text search, and many names (`rng`, `update`, `decay`) belong to several classes.

#113 proposes a generated map and shows a prototype page. The issue gives no script and no command, so the page cannot be regenerated and goes stale with the next merge.

## 2. The proposal, checked

The claims of the issue text were checked on `44000ab`, the commit the prototype was made from, and on the baseline.

| Claim | `44000ab` | `96e9c89` |
|---|---|---|
| 478 Python files, 69 core modules, 151 import links, 8 layers, no cycles | exact | 502 files, 70 modules, 155 links, 8 layers, no cycles |
| 6 slots of `Experience` are written and never read: `encoded_at`, `labile_contribution`, `neuromodulator_snapshot`, `td_applied_delta`, `td_sign_snapshot`, `two_tier_replay_priority` | confirmed | still true |
| 3 slots of `Experience` are written only by tests: `action_stability`, `state_distance`, `state_estimate_variance` | confirmed | still true |
| The rollout follows `next_experience`, which nothing writes | confirmed | fixed by #115: it now goes on through `trajectory_id` and `episode_step`. The old read stays as the first choice, and only tests write the field |
| 67 pairs of core modules are coupled through attributes without an import, 7 of them against an import | 117 and 13 | 118 and 13 |

The last row differs because the owner of a field is found by type here, not only by a unique name. A pair is counted when a file touches a field of a class whose module it does not import.

The idea holds. What the prototype lacked for daily use: a way to regenerate it, an answer to one question without opening a page of the whole project, a check in CI, and a mark on every link that says how sure it is.

## 3. What is implemented

```bash
python tools/depmap.py check                    # import contract; exit code 1 on a violation
python tools/depmap.py show Experience.reward   # who writes it, who reads it, with lines
python tools/depmap.py show storage             # a module: imports, importers, foreign fields it touches
python tools/depmap.py report unread            # summary | contract | links | unread | unwritten | hosts | blind
python tools/depmap.py build                    # build/depmap/: depmap.html, depmap.txt, depmap.json
python tools/depmap_saveload.py                 # fields that a save does not bring back
```

Standard library only; nothing of the project is executed except by `depmap_saveload.py`. The first `show` takes 10 to 15 seconds, later ones 0.2 until a Python file changes: the cache in `build/depmap/` is keyed by the content of all of them. `check` does not need types and takes about 4 seconds.

### 3.1 The questions of the issue

| Question | Choice |
|---|---|
| Is the map wanted, and which parts | All parts of the prototype, plus `show` and `check`. These two are the ones for daily work; the page is for an overview |
| Where it lives | The generator in `tools/`. A local build goes to `build/`, which is in `.gitignore`. The copy in the repository is rebuilt on request, by a tag (3.5): rebuilt by every PR, it would conflict in every one |
| Form | Text for a terminal and for agents, one self-contained HTML page (English and Russian, light and dark), JSON for scripts |
| CI | The import contract is a test, so the `tests` workflow runs it as it is. Findings such as unread fields do not fail anything: some are intended |

### 3.2 Import contract

- The core imports only the core and the standard library.
- Hosts do not import each other.
- Code does not import tests.
- The core has no import cycles, imports inside functions included. The message names the shortest cycle with the line of each import.

The baseline keeps all four. A Python file that does not parse is reported by the same check: its imports are unknown.

### 3.3 Whose field it is

The scan follows types through constructor calls, annotations, arguments at call sites, return values and containers. Every access carries how its owner was found:

| Mark | Meaning | Accesses outside tests |
|---|---|---|
| `typed` | the class follows from the code | 30 441 |
| `name` | the object is unknown, one class family declares the name | 353 |
| `ambiguous`, `orphan` | several classes declare the name, or none; counted, never drawn as a link | 3 646 |

A known class always wins over a name. Names passed to `getattr`, `setattr` and `hasattr` are followed through constants, loops over literal tuples and arguments. The 36 places where the name is computed at run time are listed by `report blind`. Types come from the code only: a stub in a test does not change them.

Checked against running objects: after 400 decisions an agent and everything it holds have 36 107 fields, and each has a writer in the map. A smaller run of this check is in the tests. It leaves out classes whose fields the core sets under a computed name.

### 3.4 Saving and loading

`depmap_saveload.py` lets an agent live 400 decisions with nights, saves it, loads it into a new agent, and compares both with a third agent that neither lived nor loaded. The third one is needed because a field that life never changed looks restored.

Seed 11: 265 fields restored, 47 lost, 2 altered, 520 not exercised by the run. Four values of `PYTHONHASHSEED` give the same result.

Lost fields with the most readers in the core: `EmotionalMemoryNarrativesLayer._current_episode` (20), `ExternalInteractionLayer.current_step` (8), `Agent._rng` (6), `Agent._transition_terminal` (5), `Agent.cortisol_history` and `BasalGangliaGate.last_nets` (4 each). Whether a loss is a defect is for the owner of the field to say: many are diagnostics of the last decision.

### 3.5 The map in the repository

The tag `Create_arch_mapping` on the last commit of a branch rebuilds the map from that commit:

```bash
git tag -f Create_arch_mapping
git push origin HEAD Create_arch_mapping
```

The workflow `dependency map` runs the save comparison, builds the map and commits two files to the same branch, then removes the tag. After it, run `git pull`.

- `Docs/architecture/dependency-map.html`: the page. GitHub does not show such a page, so it is opened from a checkout.
- `Docs/architecture/dependency-map.txt`: the same as text, readable on GitHub and by agents.

What to know:

- The map describes the commit it was built from, and the links of the page lead to that commit. It is as old as the last tag.
- The tag has to be on the last commit of exactly one branch. Otherwise the run fails, names the branches and removes the tag.
- The tagged commit has to contain the workflow file, so an older branch needs `main` merged first.
- GitHub starts no other workflow for a commit made by a workflow: `tests` does not run on the commit with the map. Only the two files change in it.
- Two branches that both rebuilt the map conflict in these files. Take either side and set the tag again.

## 4. What the map shows on the baseline

Candidates for a look, none of them changed here:

- 138 fields are written and never read by name; 114 more may be read through a string or an enumeration.
- `ValueLayer.get_layer_snapshots`, `ValueLayer.action_values` and `thalamic_layer` are read by the colony inspector (`agent_inspector.py`), and no class has them. These three sources of the panel are always empty.
- `perception_radius_factor` is read in `swarm.py` for an agent without a genome, and nothing sets it.
- Hosts use private members of core classes: Virtual company 23, Tamagotchi 9, colony 6, Warriner 1. A rename inside the core breaks them silently.

## 5. Limits

- The scan does not follow values: a field that is read into a variable nobody uses counts as read.
- "Never read" means "not by name". A field may still reach a file through `to_dict` or a save; the report says so where it sees it.
- Fields set only on objects from outside the repository are not seen.
- The three `tools/depmap*.py` files are left out of the map: the save comparison walks every field of an agent and would pass for a reader of all of them.
- The save comparison proves nothing about the fields its run did not exercise.

## 6. Out of scope

Fixing the findings, changing what is saved, and the agent rules in `.cursor/rules`. The rule for the Scout could start with `python tools/depmap.py show NAME`; that is the owner's decision.
