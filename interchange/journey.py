"""Journeys: what the engines produce, and how anyone can check one.

A journey is a list of legs. Every leg either rides a connection that exists in
the timetable or walks a footpath that exists in the timetable. ``validate``
re-derives all of that from the timetable alone, so a printed itinerary can be
checked without trusting the engine that printed it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from .errors import TimetableError
from .timeutil import format_span, format_time, parse_time


def _required(data: dict, key: str, where: str):
    if key not in data:
        raise TimetableError(f"missing {key!r}", where)
    return data[key]


@dataclass(frozen=True)
class Leg:
    kind: str  # "ride" or "walk"
    source: str
    target: str
    departure: int
    arrival: int
    route: Optional[str] = None
    trip: Optional[int] = None

    @property
    def duration(self) -> int:
        return self.arrival - self.departure


@dataclass(frozen=True)
class Journey:
    origin: str
    destination: str
    departure: int
    arrival: int
    legs: Tuple[Leg, ...] = ()

    @property
    def rides(self) -> int:
        return sum(1 for leg in self.legs if leg.kind == "ride")

    @property
    def transfers(self) -> int:
        return max(0, self.rides - 1)

    @property
    def walking(self) -> int:
        return sum(leg.duration for leg in self.legs if leg.kind == "walk")

    @property
    def duration(self) -> int:
        return self.arrival - self.departure

    def to_dict(self) -> dict:
        return {
            "origin": self.origin,
            "destination": self.destination,
            "departure": format_time(self.departure),
            "arrival": format_time(self.arrival),
            "legs": [
                {
                    "kind": leg.kind,
                    "source": leg.source,
                    "target": leg.target,
                    "departure": format_time(leg.departure),
                    "arrival": format_time(leg.arrival),
                    **({"route": leg.route, "trip": leg.trip} if leg.kind == "ride" else {}),
                }
                for leg in self.legs
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Journey":
        """Read back what ``to_dict`` wrote, so an itinerary can be re-checked later."""
        if not isinstance(data, dict):
            raise TimetableError("a journey file must be a JSON object")
        legs = []
        raw_legs = data.get("legs", [])
        if not isinstance(raw_legs, list):
            raise TimetableError("a journey's 'legs' must be a list")
        for index, entry in enumerate(raw_legs):
            where = f"legs[{index}]"
            if not isinstance(entry, dict):
                raise TimetableError("a leg must be an object", where)
            legs.append(
                Leg(
                    kind=str(_required(entry, "kind", where)),
                    source=str(_required(entry, "source", where)),
                    target=str(_required(entry, "target", where)),
                    departure=parse_time(str(_required(entry, "departure", where)), where),
                    arrival=parse_time(str(_required(entry, "arrival", where)), where),
                    route=entry.get("route"),
                    trip=entry.get("trip"),
                )
            )
        return cls(
            origin=str(_required(data, "origin", "journey")),
            destination=str(_required(data, "destination", "journey")),
            departure=parse_time(str(_required(data, "departure", "journey")), "journey"),
            arrival=parse_time(str(_required(data, "arrival", "journey")), "journey"),
            legs=tuple(legs),
        )

    def validate(self, timetable) -> List[str]:
        """Return every reason this journey is not a legal trip. Empty means fine."""
        problems: List[str] = []
        min_transfer = timetable.min_transfer
        if not self.legs:
            if self.origin != self.destination:
                problems.append("a journey with no legs cannot move between two stops")
            if self.arrival != self.departure:
                problems.append("a journey with no legs cannot take time")
            return problems

        first, last = self.legs[0], self.legs[-1]
        if first.source != self.origin:
            problems.append(f"journey starts at {first.source!r} but claims origin {self.origin!r}")
        if last.target != self.destination:
            problems.append(f"journey ends at {last.target!r} but claims destination {self.destination!r}")
        if last.arrival != self.arrival:
            problems.append("journey arrival does not match the last leg")
        if first.departure < self.departure:
            problems.append("the first leg leaves before the requested departure time")

        rides_so_far = 0
        for index, leg in enumerate(self.legs):
            if leg.arrival < leg.departure:
                problems.append(f"leg {index + 1} arrives before it departs")
            if leg.kind == "ride":
                problems.extend(self._check_ride(index, leg, timetable, min_transfer))
            elif leg.kind == "walk":
                problems.extend(self._check_walk(index, leg, timetable))
            else:
                problems.append(f"leg {index + 1} has unknown kind {leg.kind!r}")
            if index:
                previous = self.legs[index - 1]
                if leg.source != previous.target:
                    problems.append(
                        f"leg {index + 1} starts at {leg.source!r} but leg {index} ends at "
                        f"{previous.target!r}"
                    )
                wait = leg.departure - previous.arrival
                if wait < 0:
                    problems.append(f"leg {index + 1} departs before leg {index} arrives")
                elif leg.kind == "ride" and rides_so_far and wait < min_transfer:
                    problems.append(
                        f"leg {index + 1} boards {format_span(wait)} after alighting, "
                        f"below the {format_span(min_transfer)} minimum transfer"
                    )
            if leg.kind == "ride":
                rides_so_far += 1
        return problems

    def _check_ride(self, index: int, leg: Leg, timetable, min_transfer: int) -> List[str]:
        label = f"leg {index + 1}"
        if leg.route is None or leg.trip is None:
            return [f"{label} rides without naming a route and trip"]
        route = timetable.routes.get(leg.route)
        if route is None:
            return [f"{label} rides unknown route {leg.route!r}"]
        if not 0 <= leg.trip < len(route.trips):
            return [f"{label} rides trip {leg.trip} of route {leg.route!r}, which has {len(route.trips)}"]
        times = route.trips[leg.trip].times
        for start, stop_id in enumerate(route.stops):
            if stop_id != leg.source or times[start][1] != leg.departure:
                continue
            for end in range(start + 1, route.length):
                if route.stops[end] == leg.target and times[end][0] == leg.arrival:
                    return []
        return [
            f"{label} claims {leg.route} trip {leg.trip} runs {format_time(leg.departure)}"
            f"→{format_time(leg.arrival)} from {leg.source!r} to {leg.target!r}, "
            "but the timetable disagrees"
        ]

    def _check_walk(self, index: int, leg: Leg, timetable) -> List[str]:
        label = f"leg {index + 1}"
        for footpath in timetable.footpaths:
            if footpath.source == leg.source and footpath.target == leg.target:
                if leg.arrival - leg.departure == footpath.seconds:
                    return []
        return [
            f"{label} walks from {leg.source!r} to {leg.target!r} in "
            f"{format_span(leg.duration)}, which no footpath matches"
        ]
