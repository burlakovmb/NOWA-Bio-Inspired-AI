"""One snapshot of the colony per tick, read through the zone adjacency matrix (issue #28).

Before the animals step, the runner records where every animal stands (Z: animal x zone), its public state, whether
it is eating and whether it is giving an alarm call. Per-zone groups are built once; what can be perceived from a
zone is its row of the adjacency matrix A (``sensor_system.ADJACENCY``) applied to them. ``near(zone, horizon)``
widens that row to zones at most ``horizon`` steps away and caches each ``(zone, horizon)`` pair. The default horizon
is 1, the adjacency row. Every animal then reads its own zone's row instead of scanning the whole colony, and all of
them read the same snapshot, so what an animal perceives does not depend on the order in which the animals step. An
alarm given during a tick is heard on the next one.
"""

from __future__ import annotations

from typing import Any

from sensor_system import ADJACENCY, ZONE_DISTANCE, ZONE_INDEX, ZONES


class ZoneSnapshot:
    def __init__(self, animals: list[Any], scent_marks: list[Any] | None = None) -> None:
        self.order: list[Any] = list(animals)
        self.index: dict[str, int] = {}
        self.by_id: dict[str, Any] = {}
        self.zone: dict[str, str] = {}
        self.public: dict[str, Any] = {}
        self.eating: dict[str, bool] = {}
        self.alarm_event: dict[str, int] = {}  # animal id -> event id, only for animals calling now
        self.contact_call_event: dict[str, int] = {}  # animal id -> event id, only for animals chirping now
        members: dict[str, list[Any]] = {}
        for position, animal in enumerate(self.order):
            animal_id = str(animal.agent_id)
            if animal_id in self.by_id:
                continue  # the first one, as a scan of the colony found it
            self.index[animal_id] = position
            self.by_id[animal_id] = animal
            zone = str(animal.position)
            self.zone[animal_id] = zone
            self.public[animal_id] = animal.get_public_state()
            self.eating[animal_id] = str(getattr(animal, "current_action", "")) == "eat"
            # Asking every animal once per tick also samples its stress once per tick for the alarm rise.
            if animal._is_emitting_alarm():
                self.alarm_event[animal_id] = int(getattr(animal, "_alarm_event_id", 0))
            emit_contact = getattr(animal, "_is_emitting_contact_call", None)
            if callable(emit_contact) and emit_contact():
                self.contact_call_event[animal_id] = int(getattr(animal, "_contact_event_id", 0))
            members.setdefault(zone, []).append(animal)
        self._members = members
        copied: list[dict[str, Any]] = []
        if isinstance(scent_marks, list):
            for item in scent_marks:
                if isinstance(item, dict):
                    copied.append(dict(item))
        self.scent_marks = copied
        # Keyed by (zone, horizon) so two horizons never share one list.
        self._near: dict[tuple[str, int], list[Any]] = {}
        self._near_ids: dict[tuple[str, int], frozenset[str]] = {}

    def near(self, zone: str, horizon: int = 1) -> list[Any]:
        """Animals within ``horizon`` steps of ``zone``, in colony order.

        Horizon 1 is this zone or the next one: the zone's row of A times Z.
        Horizon 0 is this zone only. A larger horizon walks ``ZONE_DISTANCE``.
        A position outside the zone map only sees itself. A repeated call with
        the same zone and horizon returns the cached list.
        """
        zone = str(zone)
        try:
            steps = int(horizon)
        except (TypeError, ValueError):
            steps = 1
        if steps < 0:
            steps = 0
        key = (zone, steps)
        cached = self._near.get(key)
        if cached is not None:
            return cached
        row = ZONE_INDEX.get(zone)
        if row is None:  # a position outside the zone map only sees itself
            found = list(self._members.get(zone, []))
        elif steps <= 1:
            # Horizon 0 is the diagonal. Horizon 1 is the adjacency row, the
            # same list ``near(zone)`` returned before horizons existed.
            found = [
                animal
                for col, linked in enumerate(ADJACENCY[row])
                if linked and (steps == 1 or col == row)
                for animal in self._members.get(ZONES[col], [])
            ]
            found.sort(key=lambda animal: self.index[str(animal.agent_id)])
        else:
            found = [
                animal
                for col, other in enumerate(ZONES)
                if ZONE_DISTANCE.get((zone, other), 10**9) <= steps
                for animal in self._members.get(ZONES[col], [])
            ]
            found.sort(key=lambda animal: self.index[str(animal.agent_id)])
        self._near[key] = found
        return found

    def near_ids(self, zone: str, horizon: int = 1) -> frozenset[str]:
        """Ids of the animals of ``near(zone, horizon)``."""
        key = (zone, horizon)
        found = self._near_ids.get(key)
        if found is None:
            found = self._near_ids[key] = frozenset(str(animal.agent_id) for animal in self.near(zone, horizon))
        return found

    def in_zone(self, zone: str) -> list[Any]:
        """Animals in ``zone`` itself, in colony order."""
        return self._members.get(str(zone), [])

    def eaters_in(self, zone: str) -> list[Any]:
        """Animals eating in ``zone`` itself (crowding at a bowl is not shared with the next zone)."""
        return [animal for animal in self.in_zone(zone) if self.eating[str(animal.agent_id)]]
