"""Forward model: what comes next, and how much of it my own act brings (issue #125).

The agent compares what it felt after an act with what it expected. The expectation has two parts:

- the world part: what comes in this situation whatever the agent does;
- the own part: what the executed act adds, read from its efference copy.

One prediction error teaches both, so the cues of the situation and the act compete for the explanation. Thunder that
hurts whatever the agent does takes the blame, and the act that was running does not. Nothing here says which change
belongs to whom: it follows from what kept coming together.

Biology: the cerebellar forward model (Wolpert, Miall, Kawato 1998). Granule cells combine the sensory context with a
copy of the motor command, and the climbing fibre brings one shared error to their synapses. Competition for a shared
error is Kamin's blocking. The attribution is a ratio with a noise floor, as in divisive normalization.

The model is stable memory. It learns only in sleep, from the episodes of the day. No choice, no value and no replay
reads it. The lessons of Go/NoGo and of the habits do, if ``PlasticityConfig.learn_by_agency`` is on (phase 2), and
the novelty of the cues a host names, if ``PlasticityConfig.attenuate_own_cues`` is on (phase 4).
"""

import math
from typing import Any, Dict, Iterable, Optional, Tuple

from learning_guard import guard_owned_writer

# The felt outcome of an act (reward or pain), learned next to the sensory events.
OUTCOME = "<outcome>"

# The novelty of a stranger. A cue that has just come is as new, less the share the agent takes for its own.
STRANGE = 0.4

# No motor command, no efference copy: only the world part can explain what comes next.
_NOTHING = "NO_ACTION"
_NO_COMMAND = ("", _NOTHING)

def sensed_change(before: Iterable[str], after: Iterable[str]) -> Dict[str, float]:
    """Events that came (+1) and went (-1) between two contexts."""
    before = dict.fromkeys(map(str, before or ()))
    after = dict.fromkeys(map(str, after or ()))
    change = {event: 1.0 for event in after if event not in before}
    change.update((event, -1.0) for event in before if event not in after)
    return change


def _saved_night(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("a night is not a whole number from 0")
    return value


class ForwardModel:
    """Local delta rule over the cues that are present.

    ``rows[cue][act]`` holds the weights to the events that this cue predicts together with this act. The act ``""``
    is the world part.
    """

    learning_rate = 0.3
    # Attribution = own / (noise_floor + own + world). A change nothing predicted is not claimed as one's own.
    noise_floor = 0.05
    # A smaller surprise makes no new connection. It still corrects those that exist.
    surprise_floor = 0.02
    # A smaller weight is dropped at the end of the night.
    weight_floor = 0.0005
    # Forgetting, once a night, by the rule of the cortex (issue #112): a row not met for more than idle_grace_nights
    # fades, and an act that never changed anything is remembered as tried for as long. Above capacity the smallest
    # weights go first, and of the rows without weights those not met for longest.
    idle_grace_nights = 3
    idle_decay_per_night = 0.15
    capacity = 4096

    def __init__(self):
        self.rows: Dict[str, Dict[str, Dict[str, float]]] = {}
        self.last_met: Dict[Tuple[str, str], int] = {}
        self.night = 0
        self._new_weights = 0

    @staticmethod
    def _command(act: Any) -> str:
        act = str(act or "")
        return "" if act in _NO_COMMAND else act

    def predict(self, context: Iterable[str], act: Any) -> Dict[str, float]:
        """Expected change of every event these cues know, and the expected outcome under ``OUTCOME``."""
        expected: Dict[str, float] = {}
        command = self._command(act)
        for cue in dict.fromkeys(map(str, context or ())):
            tried = self.rows.get(cue, {})
            for part in ("", command) if command else ("",):
                for event, weight in tried.get(part, {}).items():
                    expected[event] = expected.get(event, 0.0) + weight
        return expected

    def parts(self, context: Iterable[str], act: Any, events: Iterable[str]) -> Dict[str, Tuple[float, float]]:
        """``{event: (own, world)}``; the two add up to the prediction.

        Own is what this act adds to what would come otherwise: the average over the acts tried with the same cue and
        doing nothing. Without a command, or with a cue the act was never tried with, there is no own part.
        """
        command = self._command(act)
        cues = [self.rows.get(cue, {}) for cue in dict.fromkeys(map(str, context or ()))]
        result = {}
        for event in events:
            own = world = 0.0
            for tried in cues:
                world += tried.get("", {}).get(event, 0.0)
                if command and command in tried:
                    added = [weights.get(event, 0.0) for name, weights in tried.items() if name not in _NO_COMMAND]
                    otherwise = sum(added) / (len(added) + 1)
                    own += tried[command].get(event, 0.0) - otherwise
                    world += otherwise
            result[event] = (own, world)
        return result

    def attribution(self, context: Iterable[str], act: Any, felt: Dict[str, float]) -> Dict[str, float]:
        """How much of each felt change the act brought, in [0, 1)."""
        shares = {}
        for event, (own, world) in self.parts(context, act, felt).items():
            sign = 1.0 if felt[event] >= 0.0 else -1.0
            # The parts can cancel, and then nobody expected the change: an act brings at most what both expect.
            mine, other = max(0.0, min(own * sign, (own + world) * sign)), max(0.0, world * sign)
            shares[event] = mine / (self.noise_floor + mine + other)
        return shares

    def agency(self, context: Iterable[str], act: Any, outcome: float) -> float:
        """How much of this outcome the act answers for, in (0, 1]. The world answers for what comes whatever the agent does.

        For each cue that is what came at least with everything else tried there: with every other act, and with doing
        nothing. A cue met with this act only says nothing about it. If no cue does, the act takes the outcome whole,
        as without the model. An outcome larger than expected is the world's only as far as it was expected anyway.
        """
        command = self._command(act) or _NOTHING
        sign = 1.0 if outcome >= 0.0 else -1.0
        expected = anyway = 0.0
        for cue in dict.fromkeys(map(str, context or ())):
            weight = {name: weights.get(OUTCOME, 0.0) * sign for name, weights in self.rows.get(cue, {}).items()}
            others = [value for name, value in weight.items() if name not in ("", command)]
            if others:
                world = weight.get("", 0.0)
                expected += world + weight.get(command, 0.0)
                anyway += world + min(others)
        anyway = max(0.0, anyway)
        return 1.0 - anyway / max(abs(outcome), self.noise_floor + max(expected, anyway))

    def can_judge(self, context: Iterable[str], act: Any) -> bool:
        """Whether every cue here is known, and one of them also with something else than this act."""
        command = self._command(act) or _NOTHING
        known = [self.rows.get(cue, {}) for cue in map(str, context or ())]
        return all(known) and any(name not in ("", command) for tried in known for name in tried)

    def learn_change(self, context: Iterable[str], act: Any, after: Iterable[str]) -> None:
        """One lesson: the context, the executed act and the context that came next."""
        context = list(context or ())
        expected = self.predict(context, act)
        error = {event: -value for event, value in expected.items() if event != OUTCOME}
        for event, change in sensed_change(context, after).items():
            error[event] = change - expected.get(event, 0.0)
        self._learn(context, act, error)

    def learn_outcome(self, context: Iterable[str], act: Any, outcome: float) -> None:
        self._learn(context, act, {OUTCOME: float(outcome) - self.predict(context, act).get(OUTCOME, 0.0)})

    def _learn(self, context: Iterable[str], act: Any, error: Dict[str, float]) -> None:
        """One error for all active rows: they share the step, and so they compete for the explanation."""
        if not guard_owned_writer(self, "ForwardModel.learn"):
            return
        command = self._command(act)
        cues = list(dict.fromkeys(map(str, context or ())))
        active = [(cue, part) for part in (("", command) if command else ("",)) for cue in cues]
        for cue, part in active:
            weights = self.rows.setdefault(cue, {}).setdefault(part, {})
            self.last_met[cue, part] = self.night
            if not command:  # an empty row: doing nothing was tried here
                self.rows[cue].setdefault(_NOTHING, {})
                self.last_met[cue, _NOTHING] = self.night
            for event, value in error.items():
                step = self.learning_rate * value / len(active)
                if event in weights:
                    weights[event] += step
                elif abs(value) >= self.surprise_floor:
                    weights[event] = step
                    self._new_weights += 1
        if self.capacity and self._new_weights > self.capacity:
            self._keep_strongest()

    def close_night(self) -> Dict[str, int]:
        """Forget: fade the rows not met for long, drop what is too weak, keep at most ``capacity`` weights."""
        if not guard_owned_writer(self, "ForwardModel.close_night"):
            return {}
        before = self.size()
        self._keep_strongest()
        for cue, tried in list(self.rows.items()):
            for part, weights in list(tried.items()):
                idle = self.night - self.last_met.get((cue, part), self.night)
                fade = 1.0 - self.idle_decay_per_night if idle > self.idle_grace_nights else 1.0
                kept = {
                    event: weight * fade for event, weight in weights.items() if abs(weight * fade) >= self.weight_floor
                }
                if kept or idle <= self.idle_grace_nights:
                    tried[part] = kept
                else:
                    del tried[part]
                    self.last_met.pop((cue, part), None)
            if not tried:
                del self.rows[cue]
        self._drop_longest_unmet()
        self.night += 1
        return {"forward_weights": self.size(), "forward_forgotten": before - self.size()}

    def _keep_strongest(self) -> None:
        self._new_weights = 0
        excess = self.size() - int(self.capacity or 0)
        if not self.capacity or excess <= 0:
            return
        weakest = sorted(
            (abs(weight), cue, part, event)
            for cue, tried in self.rows.items() for part, weights in tried.items() for event, weight in weights.items()
        )
        for _weight, cue, part, event in weakest[:excess]:
            del self.rows[cue][part][event]

    def _drop_longest_unmet(self) -> None:
        excess = len(self.last_met) - int(self.capacity or 0)
        if not self.capacity or excess <= 0:
            return
        empty = [row for row in self.last_met if not self.rows[row[0]][row[1]]]
        for cue, part in sorted(empty, key=lambda row: (self.last_met[row], row))[:excess]:
            del self.rows[cue][part]
            del self.last_met[cue, part]
            if not self.rows[cue]:
                del self.rows[cue]

    def size(self) -> int:
        return sum(len(weights) for tried in self.rows.values() for weights in tried.values())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "night": self.night,
            "rows": [
                [cue, part, self.last_met.get((cue, part), self.night), dict(weights)]
                for cue, tried in self.rows.items() for part, weights in tried.items()
            ],
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "ForwardModel":
        """``None``, a save from before the model existed, gives an empty one."""
        model = cls()
        if data is None:
            return model
        model.night = _saved_night(data["night"])
        for cue, part, met, weights in data["rows"]:
            if not all(type(weight) in (int, float) and math.isfinite(weight) for weight in weights.values()):
                raise ValueError("a weight is not a finite number")
            row = {str(event): float(weight) for event, weight in weights.items()}
            model.rows.setdefault(str(cue), {})[str(part)] = row
            model.last_met[str(cue), str(part)] = _saved_night(met)
        return model
