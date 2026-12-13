"""RAPTOR: one round per ride, one scan per route.

Instead of relaxing connections, RAPTOR asks a coarser question once per round:
*for this route, how far can one ride take me from the stops I have already
reached?* Routes are scanned only when one of their stops improved in the
previous round, which is where the work saving comes from.

The subtlety is that a route may be reachable at several of its stops, and the
best boarding point is not simply the one reached first: a later stop reached a
little later can still be worth walking to if it is further along the line. So a
scan starts at the first reachable call and, at every later call that is also
reachable, asks whether a different trip would now be better. Without that
switch the engine can miss a stop that the slow engines find, and the exhaustive
comparison against them is what caught it.

One more property makes this cheap: inside a single route no trip overtakes the
trip before it, so the earliest trip you can catch is also the best one for
every stop further along. ``Timetable`` refuses to load a route that breaks it.
"""

from __future__ import annotations

from typing import Dict, Optional, Set

from ..journey import Leg
from .base import Search


def search(
    timetable,
    origin: str,
    destination: Optional[str],
    departure: int,
    max_rides: Optional[int] = None,
) -> Search:
    result = Search("raptor", origin, departure, timetable.min_transfer, max_rides, destination)
    result.touch((origin, 0), departure, None, None)
    result.walk_closure(timetable, 0)
    # The first round starts from everything the initial walk reached, not just
    # the origin: you may walk to a stop and board there.
    frontier = [stop for (stop, count) in result.labels if count == 0]

    limit = max_rides if max_rides is not None else len(timetable.stops)
    for rides in range(1, limit + 1):
        result.stats["rounds"] = rides
        plan = _plan_round(timetable, result, frontier, rides)
        if not plan:
            break
        improved: Set[str] = set()
        for route_id in sorted(plan):
            _scan_route(timetable, result, rides, route_id, plan[route_id], improved)
        if not improved:
            break
        result.walk_closure(timetable, rides)
        frontier = [stop for (stop, count) in result.labels if count == rides]

    return result


def _plan_round(timetable, result: Search, frontier, rides: int) -> Dict[str, Dict[int, int]]:
    """For each route, the time you could board at each of its reachable stops."""
    plan: Dict[str, Dict[int, int]] = {}
    for stop in frontier:
        label = result.labels.get((stop, rides - 1))
        if label is None:
            continue
        entry = result.ready(rides - 1, label.arrival)
        for route_id, position in timetable.calls_at.get(stop, ()):
            slots = plan.setdefault(route_id, {})
            if position not in slots or entry < slots[position]:
                slots[position] = entry
    return plan


def _scan_route(
    timetable,
    result: Search,
    rides: int,
    route_id: str,
    entries: Dict[int, int],
    improved: Set[str],
) -> None:
    route = timetable.routes[route_id]
    already = []  # arrivals, per position, from the boardings scanned so far
    for board in sorted(entries):
        entry = entries[board]
        # A boarding further along is worthless if an earlier one already gets
        # there at least as soon: you would be watching your own bus leave.
        if any(reached.get(board, -1) <= entry for reached in already):
            continue
        trip = timetable.earliest_trip(route_id, board, entry)
        if trip is None:
            continue
        board_at = timetable.trip_time(route_id, trip, board)[1]
        reached: Dict[int, int] = {}
        for position in range(board, route.length - 1):
            arrival = timetable.trip_time(route_id, trip, position + 1)[0]
            reached[position + 1] = arrival
            result.stats["scanned"] += 1
            leg = Leg(
                "ride", route.stops[board], route.stops[position + 1], board_at, arrival, route_id, trip
            )
            if result.touch((route.stops[position + 1], rides), arrival, (route.stops[board], rides - 1), leg):
                improved.add(route.stops[position + 1])
        already.append(reached)
