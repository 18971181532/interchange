"""The timetable and everything derived from it.

A timetable is stops, routes, trips and footpaths. A *trip* is one run of a
route; the pair of a trip and a segment between two stops is a *connection*.
Every engine in this package reads the same connection list, so any disagreement
between them is a bug in an engine and nothing else.
"""

from __future__ import annotations

import json
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .errors import TimetableError
from .timeutil import parse_time


@dataclass(frozen=True)
class Stop:
    id: str
    name: str


@dataclass(frozen=True)
class Trip:
    """One run of a route. ``times[i]`` is ``(arrival, departure)`` at stop ``i``."""

    times: Tuple[Tuple[int, int], ...]

    @property
    def start(self) -> int:
        return self.times[0][1]


@dataclass(frozen=True)
class Route:
    id: str
    stops: Tuple[str, ...]
    trips: Tuple[Trip, ...]

    @property
    def length(self) -> int:
        return len(self.stops)


@dataclass(frozen=True)
class Footpath:
    """A walk from one stop to another, taking a fixed number of seconds."""

    source: str
    target: str
    seconds: int


@dataclass(frozen=True)
class Connection:
    """One *ride*: board ``route`` at ``board``, alight at ``alight``.

    A ride is not a single hop. Stops in between are passed through without
    getting off, so ``min_transfer`` is charged once, at boarding. Modelling
    connections per hop instead is the classic mistake: it charges a transfer
    for staying on the same vehicle, and the answer comes out minutes late.
    """

    route: str
    trip: int
    board_segment: int
    alight_segment: int
    board: str
    alight: str
    departure: int
    arrival: int


class Timetable:
    """A validated timetable plus the indexes every engine needs."""

    def __init__(
        self,
        stops: Sequence[Stop],
        routes: Sequence[Route],
        footpaths: Sequence[Footpath],
        min_transfer: int = 0,
        name: str = "",
    ) -> None:
        self.name = name
        self.min_transfer = min_transfer
        self.stops: Dict[str, Stop] = {stop.id: stop for stop in stops}
        self.stop_order: Tuple[str, ...] = tuple(stop.id for stop in stops)
        self.routes: Dict[str, Route] = {route.id: route for route in routes}
        self.route_order: Tuple[str, ...] = tuple(route.id for route in routes)
        self.footpaths: Tuple[Footpath, ...] = tuple(footpaths)
        self._validate()
        self._build_indexes()

    # -- construction ----------------------------------------------------

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Timetable":
        if not isinstance(data, dict):
            raise TimetableError("a timetable must be a JSON object")
        stops = _parse_stops(data.get("stops"))
        routes = _parse_routes(data.get("routes"))
        footpaths = _parse_footpaths(data.get("footpaths", []))
        raw_transfer = data.get("min_transfer", 0)
        # Seconds, always. "02:30" would be a two-and-a-half-hour transfer to
        # one reader and two minutes thirty to another, and no format string
        # disambiguates it.
        if not isinstance(raw_transfer, int) or isinstance(raw_transfer, bool):
            raise TimetableError("min_transfer must be a whole number of seconds")
        min_transfer = raw_transfer
        if min_transfer < 0:
            raise TimetableError("min_transfer must not be negative")
        return cls(stops, routes, footpaths, min_transfer, str(data.get("name", "")))

    @classmethod
    def load(cls, path: Path | str) -> "Timetable":
        where = Path(path)
        try:
            text = where.read_text(encoding="utf-8")
        except OSError as error:
            raise TimetableError(f"cannot read timetable: {error.strerror}", str(where)) from None
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise TimetableError(
                f"not valid JSON: {error.msg} at line {error.lineno} column {error.colno}", str(where)
            ) from None
        return cls.from_dict(data)

    # -- validation ------------------------------------------------------

    def _validate(self) -> None:
        if not self.stops:
            raise TimetableError("a timetable needs at least one stop")
        if not self.routes:
            raise TimetableError("a timetable needs at least one route")
        for route in self.routes.values():
            if route.length < 2:
                raise TimetableError(f"route {route.id!r} has fewer than two stops", route.id)
            for stop_id in route.stops:
                if stop_id not in self.stops:
                    raise TimetableError(f"route {route.id!r} calls at unknown stop {stop_id!r}", route.id)
            for position in range(route.length - 1):
                if route.stops[position] == route.stops[position + 1]:
                    raise TimetableError(
                        f"route {route.id!r} visits {route.stops[position]!r} twice in a row", route.id
                    )
            if not route.trips:
                raise TimetableError(f"route {route.id!r} has no trips", route.id)
            for trip_index, trip in enumerate(route.trips):
                where = f"{route.id}/trip{trip_index}"
                if len(trip.times) != route.length:
                    raise TimetableError(
                        f"trip has {len(trip.times)} times for {route.length} stops", where
                    )
                if trip.times[0][0] != trip.times[0][1]:
                    raise TimetableError("the first stop of a trip cannot have a dwell", where)
                if trip.times[-1][0] != trip.times[-1][1]:
                    raise TimetableError("the last stop of a trip cannot have a dwell", where)
                for position, (arrival, departure) in enumerate(trip.times):
                    if arrival > departure:
                        raise TimetableError(f"departs stop {position} before arriving", where)
                    if position + 1 < route.length:
                        if departure >= trip.times[position + 1][0]:
                            raise TimetableError(
                                f"leaves stop {position} at {departure} but reaches stop "
                                f"{position + 1} at {trip.times[position + 1][0]}",
                                where,
                            )
            self._validate_no_overtaking(route)
        for footpath in self.footpaths:
            if footpath.source not in self.stops:
                raise TimetableError(f"footpath starts at unknown stop {footpath.source!r}")
            if footpath.target not in self.stops:
                raise TimetableError(f"footpath ends at unknown stop {footpath.target!r}")
            if footpath.source == footpath.target:
                raise TimetableError("a footpath cannot start and end at the same stop")
            if footpath.seconds <= 0:
                raise TimetableError("a footpath must take a positive number of seconds")

    def _validate_no_overtaking(self, route: Route) -> None:
        """Within one route, a later trip may never arrive before an earlier one.

        RAPTOR books the earliest trip it can still catch and rides it to the
        end, which is only sound if that trip is also the best one further down
        the line. Where that is false the service is really two routes (local and
        express) and should be modelled as two. Rejecting it here is cheaper than
        letting one engine quietly disagree with the other two.
        """
        for segment in range(route.length - 1):
            previous_departure, previous_arrival = route.trips[0].times[segment][1], route.trips[0].times[
                segment + 1
            ][0]
            for trip_index in range(1, len(route.trips)):
                departure = route.trips[trip_index].times[segment][1]
                arrival = route.trips[trip_index].times[segment + 1][0]
                if departure < previous_departure or arrival < previous_arrival:
                    raise TimetableError(
                        f"trip {trip_index} overtakes trip {trip_index - 1} between "
                        f"{route.stops[segment]!r} and {route.stops[segment + 1]!r}",
                        route.id,
                    )
                previous_departure, previous_arrival = departure, arrival

    def _build_indexes(self) -> None:
        connections: List[Connection] = []
        for route in self.routes.values():
            for trip_index, trip in enumerate(route.trips):
                for board_segment in range(route.length - 1):
                    for alight_segment in range(board_segment + 1, route.length):
                        connections.append(
                            Connection(
                                route=route.id,
                                trip=trip_index,
                                board_segment=board_segment,
                                alight_segment=alight_segment,
                                board=route.stops[board_segment],
                                alight=route.stops[alight_segment],
                                departure=trip.times[board_segment][1],
                                arrival=trip.times[alight_segment][0],
                            )
                        )
        connections.sort(key=lambda c: (c.departure, c.arrival, c.route, c.trip, c.alight_segment))
        self.connections: Tuple[Connection, ...] = tuple(connections)

        by_key: Dict[Tuple[str, int, int, int], int] = {}
        for index, connection in enumerate(self.connections):
            by_key[(connection.route, connection.trip, connection.board_segment, connection.alight_segment)] = index
        self._connection_index = by_key

        boardings: Dict[str, List[int]] = {stop_id: [] for stop_id in self.stop_order}
        for index, connection in enumerate(self.connections):
            boardings[connection.board].append(index)
        self.boardings: Dict[str, Tuple[int, ...]] = {
            stop_id: tuple(indexes) for stop_id, indexes in boardings.items()
        }
        self.boarding_departures: Dict[str, Tuple[int, ...]] = {
            stop_id: tuple(self.connections[index].departure for index in indexes)
            for stop_id, indexes in self.boardings.items()
        }

        walks: Dict[str, List[Tuple[str, int]]] = {stop_id: [] for stop_id in self.stop_order}
        for footpath in self.footpaths:
            walks[footpath.source].append((footpath.target, footpath.seconds))
        self.walks: Dict[str, Tuple[Tuple[str, int], ...]] = {
            stop_id: tuple(sorted(edges)) for stop_id, edges in walks.items()
        }

        calls: Dict[str, List[Tuple[str, int]]] = {stop_id: [] for stop_id in self.stop_order}
        for route in self.routes.values():
            for position, stop_id in enumerate(route.stops):
                calls[stop_id].append((route.id, position))
        self.calls_at: Dict[str, Tuple[Tuple[str, int], ...]] = {
            stop_id: tuple(sorted(entries)) for stop_id, entries in calls.items()
        }

        # Every (route, segment) keeps its trips sorted by departure so that
        # "the earliest trip I can still catch" is a binary search.
        departures: Dict[Tuple[str, int], List[Tuple[int, int]]] = {}
        for route in self.routes.values():
            for segment in range(route.length - 1):
                departures[(route.id, segment)] = sorted(
                    (trip.times[segment][1], trip_index) for trip_index, trip in enumerate(route.trips)
                )
        self.trip_departures: Dict[Tuple[str, int], Tuple[Tuple[int, int], ...]] = {
            key: tuple(value) for key, value in departures.items()
        }

    # -- queries ---------------------------------------------------------

    def find_stop(self, text: str) -> str:
        """Resolve a stop id, a name, or an unambiguous prefix of either."""
        if text in self.stops:
            return text
        lowered = text.strip().lower()
        if not lowered:
            raise TimetableError("empty stop name")
        exact = [sid for sid, stop in self.stops.items() if stop.name.lower() == lowered or sid.lower() == lowered]
        if len(exact) == 1:
            return exact[0]
        prefix = [
            sid
            for sid, stop in self.stops.items()
            if stop.name.lower().startswith(lowered) or sid.lower().startswith(lowered)
        ]
        if len(prefix) == 1:
            return prefix[0]
        if not prefix:
            raise TimetableError(f"no stop matches {text!r}")
        listed = ", ".join(sorted(self.stops[sid].name for sid in prefix[:6]))
        raise TimetableError(f"{text!r} is ambiguous: {listed}")

    def earliest_trip(self, route_id: str, segment: int, not_before: int) -> Optional[int]:
        """Index of the earliest trip departing ``segment`` at or after ``not_before``."""
        table = self.trip_departures.get((route_id, segment))
        if not table:
            return None
        position = bisect_left(table, (not_before, -1))
        if position >= len(table):
            return None
        return table[position][1]

    def trip_time(self, route_id: str, trip_index: int, position: int) -> Tuple[int, int]:
        return self.routes[route_id].trips[trip_index].times[position]

    def connection(self, route_id: str, trip_index: int, board_segment: int, alight_segment: int) -> Connection:
        """The ride from one segment of a trip to a later one."""
        return self.connections[
            self._connection_index[(route_id, trip_index, board_segment, alight_segment)]
        ]

    def stats(self) -> Dict[str, int]:
        return {
            "stops": len(self.stops),
            "routes": len(self.routes),
            "trips": sum(len(route.trips) for route in self.routes.values()),
            "connections": len(self.connections),
            "footpaths": len(self.footpaths),
        }


def dumps(data: Dict[str, Any]) -> str:
    """Write a timetable the way a person would read it: one trip per line.

    ``json.dumps(..., indent=2)`` puts every single time on its own line, which
    turns a 500-trip timetable into five thousand lines of noise. This keeps the
    outer shape indented and each trip on one line, so the file stays diffable.
    """
    out: List[str] = ["{"]
    out.append(f'  "name": {json.dumps(data.get("name", ""), ensure_ascii=False)},')
    out.append(f'  "min_transfer": {json.dumps(data.get("min_transfer", 0))},')

    stops = [f"    {json.dumps(stop, ensure_ascii=False)}" for stop in data.get("stops", [])]
    if stops:
        out.append('  "stops": [')
        out.append(",\n".join(stops))
        out.append("  ],")
    else:
        out.append('  "stops": [],')

    footpaths = [f"    {json.dumps(item, ensure_ascii=False)}" for item in data.get("footpaths", [])]
    if footpaths:
        out.append('  "footpaths": [')
        out.append(",\n".join(footpaths))
        out.append("  ],")
    else:
        out.append('  "footpaths": [],')

    blocks: List[str] = []
    for route in data.get("routes", []):
        block = [
            "    {",
            f'      "id": {json.dumps(route["id"], ensure_ascii=False)},',
            f'      "stops": {json.dumps(list(route["stops"]), ensure_ascii=False)},',
            '      "trips": [',
        ]
        trips = [f"        {json.dumps(list(trip), ensure_ascii=False)}" for trip in route["trips"]]
        if trips:
            block.append(",\n".join(trips))
        block.append("      ]")
        block.append("    }")
        blocks.append("\n".join(block))
    if blocks:
        out.append('  "routes": [')
        out.append(",\n".join(blocks))
        out.append("  ]")
    else:
        out.append('  "routes": []')
    out.append("}")
    return "\n".join(out)


def _parse_stops(raw: Any) -> List[Stop]:
    if not isinstance(raw, list) or not raw:
        raise TimetableError("'stops' must be a non-empty list")
    stops: List[Stop] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        where = f"stops[{index}]"
        if isinstance(entry, str):
            stop_id, name = entry, entry
        elif isinstance(entry, dict):
            stop_id = entry.get("id")
            name = entry.get("name", stop_id)
            if not isinstance(stop_id, str) or not stop_id:
                raise TimetableError("stop needs a string 'id'", where)
            if not isinstance(name, str) or not name:
                raise TimetableError("stop 'name' must be a non-empty string", where)
        else:
            raise TimetableError("stop must be an id or an object", where)
        if stop_id in seen:
            raise TimetableError(f"duplicate stop id {stop_id!r}", where)
        seen.add(stop_id)
        stops.append(Stop(stop_id, name))
    return stops


def _parse_routes(raw: Any) -> List[Route]:
    if not isinstance(raw, list) or not raw:
        raise TimetableError("'routes' must be a non-empty list")
    routes: List[Route] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        where = f"routes[{index}]"
        if not isinstance(entry, dict):
            raise TimetableError("route must be an object", where)
        route_id = entry.get("id")
        if not isinstance(route_id, str) or not route_id:
            raise TimetableError("route needs a string 'id'", where)
        if route_id in seen:
            raise TimetableError(f"duplicate route id {route_id!r}", where)
        seen.add(route_id)
        stops = entry.get("stops")
        if not isinstance(stops, list) or len(stops) < 2 or not all(isinstance(s, str) for s in stops):
            raise TimetableError("route 'stops' must be a list of at least two stop ids", where)
        raw_trips = entry.get("trips")
        if not isinstance(raw_trips, list) or not raw_trips:
            raise TimetableError("route 'trips' must be a non-empty list", where)
        trips: List[Trip] = []
        for trip_index, raw_trip in enumerate(raw_trips):
            trip_where = f"{route_id}/trip{trip_index}"
            if not isinstance(raw_trip, list):
                raise TimetableError("a trip must be a list of times", trip_where)
            if len(raw_trip) != len(stops):
                raise TimetableError(
                    f"trip has {len(raw_trip)} times for {len(stops)} stops", trip_where
                )
            times: List[Tuple[int, int]] = []
            for position, raw_time in enumerate(raw_trip):
                if not isinstance(raw_time, str):
                    raise TimetableError(f"time at stop {position} must be a string", trip_where)
                if "/" in raw_time:
                    arrive_text, depart_text = raw_time.split("/", 1)
                    arrival = parse_time(arrive_text, trip_where)
                    departure = parse_time(depart_text, trip_where)
                else:
                    arrival = departure = parse_time(raw_time, trip_where)
                times.append((arrival, departure))
            trips.append(Trip(tuple(times)))
        trips.sort(key=lambda trip: trip.start)
        routes.append(Route(route_id, tuple(stops), tuple(trips)))
    return routes


def _parse_footpaths(raw: Any) -> List[Footpath]:
    if not isinstance(raw, list):
        raise TimetableError("'footpaths' must be a list")
    footpaths: List[Footpath] = []
    for index, entry in enumerate(raw):
        where = f"footpaths[{index}]"
        if not isinstance(entry, dict):
            raise TimetableError("a footpath must be an object", where)
        source = entry.get("source")
        target = entry.get("target")
        seconds = entry.get("seconds")
        if not isinstance(source, str) or not isinstance(target, str):
            raise TimetableError("a footpath needs string 'source' and 'target'", where)
        if not isinstance(seconds, int) or isinstance(seconds, bool):
            raise TimetableError("a footpath needs integer 'seconds'", where)
        footpaths.append(Footpath(source, target, seconds))
    return footpaths
