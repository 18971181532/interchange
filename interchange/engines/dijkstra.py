"""Time-dependent Dijkstra over ``(stop, rides)`` states.

This is the slow engine and the honest one: it relaxes every connection that
leaves a settled state, so anything it misses is a mistake in the graph, not in
a pruning rule. The other two engines are judged against it.
"""

from __future__ import annotations

from bisect import bisect_left
from heapq import heappop, heappush
from typing import Optional

from ..journey import Leg
from .base import Search


def search(
    timetable,
    origin: str,
    destination: Optional[str],
    departure: int,
    max_rides: Optional[int] = None,
) -> Search:
    result = Search("dijkstra", origin, departure, timetable.min_transfer, max_rides, destination)
    # No journey needs more rides than there are stops: every ride that matters
    # ends somewhere new. Without a cap the state space grows without bound,
    # because "the same arrival after one more ride" is always a new state.
    limit = max_rides if max_rides is not None else len(timetable.stops)
    result.touch((origin, 0), departure, None, None)
    queue = [(departure, 0, origin)]

    while queue:
        arrival, rides, stop = heappop(queue)
        settled = result.labels.get((stop, rides))
        if settled is None or arrival > settled.arrival:
            continue

        for target, seconds in timetable.walks.get(stop, ()):
            result.stats["walks"] += 1
            leg = Leg("walk", stop, target, arrival, arrival + seconds)
            if result.touch((target, rides), arrival + seconds, (stop, rides), leg):
                heappush(queue, (arrival + seconds, rides, target))

        if rides >= limit:
            continue

        departures = timetable.boarding_departures.get(stop, ())
        first = bisect_left(departures, result.ready(rides, arrival))
        for index in timetable.boardings.get(stop, ())[first:]:
            result.stats["scanned"] += 1
            connection = timetable.connections[index]
            leg = Leg(
                "ride",
                stop,
                connection.alight,
                connection.departure,
                connection.arrival,
                connection.route,
                connection.trip,
            )
            if result.touch((connection.alight, rides + 1), connection.arrival, (stop, rides), leg):
                heappush(queue, (connection.arrival, rides + 1, connection.alight))

    return result
