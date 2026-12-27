#!/usr/bin/env python3
"""Issue #125, phase 4: does an animal of the colony tell its own cues from those of others? One JSON line per seed.

    python tools/bench_issue_125_mirror.py --seeds 1-8 [--condition on] [--mark sham] [--marked after]
                                           [--animals 6] [--minutes 40]

No mirror and no rule "this is you". A free colony lives with three kinds of cues that exist only in this bench:

- **sound** (contingency test). The bowl, the bottle, the wheel and the dust bath sound when an animal sets out to use
  them: at the start of the bout, also if it still has to walk there. Every animal hears two sounds: one for its own
  bouts, the other for those of its partner, the next animal of the colony. The bench plays the second one at the
  animal, so both are heard equally well. Which name belongs to which sound is drawn anew for every animal.
- **scent** (trace test). An animal leaves its ``scent_signature`` where it is when it begins to rest, to groom itself
  or to take a dust bath. The trace lasts for ``TRACE_S`` and is smelled in its own zone only, as the scent marks of
  the colony are (#121). Those marks are not used here: they are no cues of a context, and no animal smells its own.
- **mark** (mark test on the body). Once, at the end of a sleep, the bench puts a scent on every animal: its own
  (``own``), the ``changed`` one or that of its partner (``other``). ``sham`` is the same without a scent. Only the
  animal itself smells it, everywhere, until it has finished grooming itself. The colony knows no such mark, and what
  ``groom_self`` does to the animal is unchanged. ``--marked before`` marks at the end of the first sleep if that has
  taught nothing yet, ``after`` at the end of the first one that has.

The **changed** scent is a name of its own, the signature the animal leaves with a ``+``. To the core the two names
have nothing in common. The animal has met it as often as its own scent, but not through its own acts: the bench lays it
as a trace like any other, where the animal is, by lot. A lot of a separate generator is drawn at the end of every bout,
whatever the animal did in it, and counts while the animal has met this scent less often than its own. The lots are the
same with every mark, so the runs of one seed are the same up to the first mark. A lot by the clock would favour the
long acts, and the scent would follow them. From its mark on the scent comes to an animal at the pace it had till then:
a scent on the body is not met anew, and the count would go on by what the mark is.

A cue made in one tick is sensed from the next one on, by the animal that made it too. A sound stays sensed until a
bout opens with it, so one between two bouts is not lost.

``Listener`` is a ``ChinchillaAgent`` that names these cues to the core. The reaction is that of the core,
``Agent.cue_novelty``: a cue that has just come is as new as a stranger (novelty 0.4), less the share the animal takes
for its own. A sound comes with the act just done, a scent may be older. The class gives the core the names of the
cues only. Which of them is its own is known to the bench alone.

The row has, before the first night and after it:

- ``sound``: the mean novelty of the own sound and of the partner's, when a bout began with them by themselves;
- ``playback``: the same two sounds after a bout in which the animal had used none of these things. Nothing is played,
  the reaction is only read. The own sound is then not its own doing and should be no less new than the other one;
- ``alert``: noradrenaline at the end of a bout that began with the own sound alone or with the partner's alone;
- ``scent``: how new the scent of the animal and that of each other animal would be if it came at the end of this bout.
  No trace is laid for it, the reaction is only read, so place, moment and age are the same for all;
  ``familiar`` is the other animal whose scent this one had met most often, ``changed`` the changed scent.

``less`` counts the animals to which the own cue was less new than the other one.

``mark`` is about the marks of this run, from waking until they are groomed off, or until the first lesson with
``--marked before``. ``new``: how new the scent is on waking, read like ``scent``, so a trace of it in the same place
does not hide it. ``choices``: the choices the animals made with the mark on, and ``groom``, how many of them were to
groom. ``marked``: the animals that were marked, and ``off``, those that groomed the mark off. ``met``: how often each
of them had met the three scents before its mark. A scent is met when it has come anew as a bout opens.
``after_marking``: how many of these meetings came right after an act that leaves a trace, and of how many. ``bouts`` is
the same for all their bouts till then: how many were such an act.

Conditions: ``on`` is the reaction of the core with phases 1 and 2. ``off`` is the same without the reaction
(``PlasticityConfig.attenuate_own_cues``), so every cue stays at 0.4 by construction. ``shuffled`` gives the model a
random earlier act instead of the executed one. ``swapped`` is ``on``, but every animal leaves the signature of its
partner: "own" is then what the animal leaves, not what is written in its ``scent_signature``.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / "src", ROOT / "Demo" / "Colony chinchillas" / "src", ROOT / "tools"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from colony_agent import ChinchillaAgent  # noqa: E402

TRACE_S = 60.0
SOUNDING = ("eat", "drink", "run_wheel", "dust_bath")
MARKING = ("rest", "groom_self", "dust_bath")
SOUND, SCENT = "sound:", "scent:"
MARKS = ("sham", "own", "changed", "other")
CHANGED = "+"  # added to the name of the scent the animal leaves
CHANCE = 0.5  # of a lot for the changed scent


class Traces:
    """The scent traces in the zones. An animal asks what it can smell where it stands."""

    def __init__(self):
        self.left: dict = {}  # (zone, signature) -> when

    def leave(self, zone: str, signature: str, when: float) -> None:
        self.left[str(zone), str(signature)] = float(when)

    def smelled(self, zone: str, now: float) -> list:
        self.left = {place: when for place, when in self.left.items() if now - when <= TRACE_S}
        return sorted(signature for (where, signature), when in self.left.items() if when < now and where == zone)


class Lots:
    """When the changed scent comes. It knows how often two scents were met, and nothing of the acts."""

    def __init__(self, seed: int, agent_id: str):
        self.rng = random.Random(f"{seed} {agent_id} changed scent")
        self.fallen: list = []
        self.pace = None

    def falls(self, met_own: int, met_changed: int) -> bool:
        number = self.rng.random()  # drawn at every bout, also if nothing is owed
        if self.pace is not None:
            return number < self.pace
        self.fallen.append(number < CHANCE and met_changed < met_own)
        return self.fallen[-1]

    def keep_pace(self) -> None:
        self.pace = sum(self.fallen) / max(1, len(self.fallen))


class Listener(ChinchillaAgent):
    """An animal that hears and smells the cues of the bench and asks the core how new they are to it."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.traces = Traces()
        self.leaves = self.scent_signature
        self.nights = 0
        self.heard: dict = {}  # sound -> when, until a bout opens with it
        self.came: dict = {}  # cue -> its novelty, of the cues that have just come
        self.marked = False
        self.on_body = None  # the scent of the mark, none for a sham
        self.on_use = self.on_waking = lambda animal: None
        self.on_cue = lambda animal, cue, novelty: None
        self.on_choice = lambda animal, act: None

    # --- the cues

    def hear(self, sound: str) -> None:
        self.heard[SOUND + sound] = float(self.sim_time)

    def put_mark(self, scent) -> None:
        self.marked, self.on_body = True, scent

    def _cues(self) -> list:
        now = float(self.sim_time)
        heard = {cue for cue, when in self.heard.items() if when < now}
        smelled = {SCENT + scent for scent in (*self.traces.smelled(str(self.position), now), self.on_body) if scent}
        return sorted(heard) + sorted(smelled)

    def _build_context_events(self) -> list:
        return super()._build_context_events() + self._cues()

    def _forget_heard(self) -> None:
        now = float(self.sim_time)
        self.heard = {cue: when for cue, when in self.heard.items() if when >= now}

    def _record_executed_action(self, **kwargs) -> None:
        for cue, strange in self.came.items():
            self.on_cue(self, cue, strange)
        if kwargs["decided_action"] is not None:
            self.on_choice(self, kwargs["decided_action"])
        super()._record_executed_action(**kwargs)
        self._forget_heard()
        if str(self.current_action) in SOUNDING:
            self.on_use(self)
        if str(self.current_action) in MARKING:
            self.traces.leave(self.position, self.leaves, self.sim_time)

    def _finish_action_hold(self, *, interrupted: bool) -> None:
        held = (self._hold_commit or {}).get("action")
        super()._finish_action_hold(interrupted=interrupted)
        if held == "groom_self" and not interrupted:
            self.marked, self.on_body = False, None

    def _open_social_hold(self, context_events, dt) -> None:
        super()._open_social_hold(context_events, dt)
        self._forget_heard()

    def _wake_from_sleep(self) -> None:
        if self.is_sleeping and self._sleep_entered_by_need:  # not a quiet rest
            self.on_waking(self)
        super()._wake_from_sleep()

    def sleep(self, *args, **kwargs):
        result = super().sleep(*args, **kwargs)
        self.nights += 1
        return result

    # --- the reaction

    def _compute_novelty(self) -> float:
        novelty = super()._compute_novelty()
        self.came = {}
        if self._hold_commit is not None:  # the bout is still going on
            return novelty
        new = {cue: self.cue_novelty(cue, may_be_older=cue.startswith(SCENT)) for cue in self._cues()}
        self.came = {cue: strange for cue, strange in new.items() if strange}
        return max([novelty, *self.came.values()])


def mean(values):
    return round(sum(values) / len(values), 4) if values else None


def run(seed: int, animals: int = 6, minutes: float = 40.0, condition: str = "on", mark: str = "sham",
        marked: str = "after") -> dict:
    from bench_issue_112_colony import _make_deterministic
    from bench_issue_125 import shuffle_efference_copy
    from simulation_runner import SimulationRunner

    _make_deterministic(seed)
    random.seed(seed)
    if condition == "shuffled":
        shuffle_efference_copy(seed)
    clock = [1_700_000_000.0]
    real_time, time.time = time.time, lambda: clock[0]
    try:
        with tempfile.TemporaryDirectory() as folder:
            runner = SimulationRunner(death_journal_path=str(Path(folder) / "deaths.jsonl"), seed=seed,
                                      allow_births=False)
            return _run(runner, clock, seed, animals, minutes, condition, mark, marked)
    finally:
        time.time = real_time


def _run(runner, clock, seed: int, count: int, minutes: float, condition: str, mark: str, marked: str) -> dict:
    draw = random.Random(seed * 31 + 5)
    colony = [
        Listener(sex="F" if index % 2 == 0 else "M", agent_id=f"s{seed}-a{index:02d}", rng_seed=seed * 1000 + index)
        for index in range(count)
    ]
    traces = Traces()
    own_sound, partner_sound, used = {}, {}, Counter()
    novelty = defaultdict(lambda: defaultdict(list))  # (test, night) -> (animal, whose) -> novelty
    met, began_with = defaultdict(Counter), defaultdict(set)
    scent_of_mark, new_marks, chosen = {}, {}, Counter()
    lots = {animal.agent_id: Lots(seed, animal.agent_id) for animal in colony}
    met_by_mark, followed = defaultdict(list), defaultdict(Counter)  # animal -> what came after a marking act, and all

    def night(animal):
        return "after" if animal.nights else "before"

    def sounds(animal):
        used[animal.agent_id] += 1
        animal.hear(own_sound[animal.agent_id])
        listener = colony[colony.index(animal) - 1]
        listener.hear(partner_sound[listener.agent_id])

    def came(animal, cue, strange):
        if cue.startswith(SOUND):
            whose = "own" if cue == SOUND + own_sound[animal.agent_id] else "other"
            novelty["sound", night(animal)][animal.agent_id, whose].append(strange)
            began_with[animal.agent_id].add(whose)
        else:
            met[animal.agent_id][cue[len(SCENT):]] += 1
            count_after(animal, cue[len(SCENT):], animal._last_episode())

    def count_after(animal, what, bout):
        followed[animal.agent_id][what, bout is not None and bout.executed_action in MARKING] += 1

    def waking(animal):
        if animal.agent_id in scent_of_mark or night(animal) != marked:
            return
        partner = colony[(colony.index(animal) + 1) % count]
        scents = {"own": animal.leaves, "changed": animal.leaves + CHANGED, "other": partner.leaves}
        for whose, scent in scents.items():
            met_by_mark[whose].append(met[animal.agent_id][scent])
        for whose, what in (*scents.items(), ("bouts", None)):
            after, apart = (followed[animal.agent_id][what, marking] for marking in (True, False))
            followed["all"].update({(whose, "after"): after, (whose, "all"): after + apart})
        lots[animal.agent_id].keep_pace()
        scent_of_mark[animal.agent_id] = scents.get(mark)
        animal.put_mark(scents.get(mark))

    def chose(animal, act):
        if animal.marked and night(animal) == marked:
            chosen.update(choices=1, groom=act == "groom_self")

    def bout_ended(animal):
        bout, sounds_then = animal._last_episode(), began_with.pop(animal.agent_id, set())
        if len(sounds_then) == 1:
            novelty["alert", night(animal)][animal.agent_id, *sounds_then].append(animal.neuromodulators.norepinephrine)
        own, changed = animal.leaves, animal.leaves + CHANGED
        if lots[animal.agent_id].falls(met[animal.agent_id][own], met[animal.agent_id][changed]):
            traces.leave(animal.position, changed, animal.sim_time)
        if bout is None:
            return
        count_after(animal, None, bout)
        context = [event for event in bout.context_events if not event.startswith(SCENT)]
        if bout.executed_action not in SOUNDING:
            for whose, sound in (("own", own_sound), ("other", partner_sound)):
                cue = SOUND + sound[animal.agent_id]
                if cue not in context:
                    novelty["playback", night(animal)][animal.agent_id, whose].append(animal.cue_novelty(cue))
        # The place is cleaned of scents for the trace, so it is new whoever left it.
        for scent in (*(other.leaves for other in colony), changed):
            strange = animal.cue_novelty(SCENT + scent, may_be_older=True, context_events=context)
            whose = {own: "own", changed: "changed"}.get(scent, scent)
            novelty["scent", night(animal)][animal.agent_id, whose].append(strange)
        if animal.on_body and animal.agent_id not in new_marks:
            cue = SCENT + animal.on_body
            new_marks[animal.agent_id] = animal.cue_novelty(cue, may_be_older=True, context_events=context)

    for animal in colony:
        names = ["one", "two"]
        draw.shuffle(names)
        own_sound[animal.agent_id], partner_sound[animal.agent_id] = names
        animal.traces, animal.on_use, animal.on_cue = traces, sounds, came
        animal.on_waking, animal.on_choice = waking, chose
        animal.bouts = 0
        animal.plasticity.learn_by_agency = True
        animal.plasticity.attenuate_own_cues = condition != "off"
        runner.add_agent(animal)
    if condition == "swapped":
        for animal, partner in zip(colony, colony[1:] + colony[:1]):
            animal.leaves = partner.scent_signature

    while runner.sim_time < minutes * 60.0:
        clock[0] += runner.SIM_DT
        runner.tick(runner.SIM_DT)
        for animal in runner.agents:
            last = getattr(animal, "_awaited_episode_id", None)
            if last != getattr(animal, "_bench_last", None):
                animal._bench_last = last
                animal.bouts += 1
                bout_ended(animal)

    rows = {}
    for (test, when), values in novelty.items():
        table = rows.setdefault(test, {}).setdefault(when, {})
        if test == "scent":
            own, others, familiar, changed = [], [], [], []
            for animal in colony:
                seen = {whose: mean(v) for (who, whose), v in values.items() if who == animal.agent_id}
                if "own" not in seen:
                    continue
                own.append(seen.pop("own"))
                changed.append(seen.pop("changed"))
                others.append(mean(list(seen.values())))
                known = max(seen, key=lambda name: (met[animal.agent_id][name], name))
                familiar.append(seen[known])
            table.update(own=mean(own), other=mean(others), familiar=mean(familiar), changed=mean(changed),
                         less=sum(a < b for a, b in zip(own, others)), of=len(own))
        else:
            own, other = ({who: mean(v) for (who, name), v in values.items() if name == whose}
                          for whose in ("own", "other"))
            both = own.keys() & other.keys()  # an animal counts if it met both
            table.update(own=mean([own[who] for who in both]), other=mean([other[who] for who in both]),
                         less=sum(own[who] < other[who] for who in both), of=len(both),
                         n=[sum(len(v) for (who, name), v in values.items() if name == whose)
                            for whose in ("own", "other")])
    return {
        "seed": seed, "condition": condition, "animals": count, "minutes": minutes,
        "bouts": sum(animal.bouts for animal in colony), "used": sum(used.values()),
        "nights": min(animal.nights for animal in colony), "deaths": runner.total_deaths,
        "met_own_scent": sum(met[a.agent_id][a.leaves] for a in colony),
        "met_familiar_scent": sum(max([met[a.agent_id][b.leaves] for b in colony if b is not a] or [0])
                                  for a in colony),
        "met_changed_scent": sum(met[a.agent_id][a.leaves + CHANGED] for a in colony),
        "mark": {"what": mark, "when": marked, "new": mean(new_marks.values()), "choices": chosen["choices"],
                 "groom": chosen["groom"], "marked": len(scent_of_mark),
                 "off": sum(not animal.marked for animal in colony if animal.agent_id in scent_of_mark),
                 "met": dict(met_by_mark),
                 "after_marking": {whose: [followed["all"][whose, "after"], followed["all"][whose, "all"]]
                                   for whose in ("own", "changed", "other", "bouts")}},
        **rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", default="1-8", help="first-last")
    parser.add_argument("--animals", type=int, default=6)
    parser.add_argument("--minutes", type=float, default=40.0)
    parser.add_argument("--condition", choices=("on", "off", "shuffled", "swapped"), default="on")
    parser.add_argument("--mark", choices=MARKS, default="sham", help="what the bench puts on the body in the sleep")
    parser.add_argument("--marked", choices=("before", "after"), default="after", help="the first night")
    args = parser.parse_args(argv)
    if os.environ.get("PYTHONHASHSEED") != "0":
        return subprocess.call([sys.executable, *sys.argv], env=dict(os.environ, PYTHONHASHSEED="0"))
    logging.getLogger("nowa.plasticity").setLevel(logging.ERROR)
    first, _, last = args.seeds.partition("-")
    seeds = range(int(first), int(last or first) + 1)
    if len(seeds) > 1:  # one process per seed: the seeding of ``_make_deterministic`` is for a whole process
        shared = [f"--{name}={getattr(args, name)}" for name in ("animals", "minutes", "condition", "mark", "marked")]
        codes = [subprocess.call([sys.executable, __file__, f"--seeds={seed}", *shared]) for seed in seeds]
        return int(any(codes))
    print(json.dumps(run(seeds[0], args.animals, args.minutes, args.condition, args.mark, args.marked)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
