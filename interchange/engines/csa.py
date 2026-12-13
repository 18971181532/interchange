"""Connection scan: sort the connections once, then walk the list.

The scan is in departure order, so a single pass answers an unbounded query.
With a transfer limit the pass count *is* the ride count: pass ``k`` may only
board using what pass ``k - 1`` reached, which is why the loop is a loop.

The one trap is footpaths. They cost time but not a ride, so they are closed to
a fixpoint after each pass — otherwise a walk that follows a walk is silently
dropped and the answer is late by exactly the length of the second walk.
"""

from __future__ import annotations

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
    result = Search("csa", origin, departure, timetable.min_transfer, max_rides, destination)
    result.touch((origin, 0), departure, None, None)
    result.walk_closure(timetable, 0)

    limit = max_rides if max_rides is not None else len(timetable.stops)
    for rides in range(1, limit + 1):
        result.stats["rounds"] = rides
        changed = False
        for connection in timetable.connections:
            result.stats["scanned"] += 1
            previous = result.labels.get((connection.board, rides - 1))
            if previous is None:
                continue
            if connection.departure < result.ready(rides - 1, previous.arrival):
                continue
            leg = Leg(
                "ride",
                connection.board,
                connection.alight,
                connection.departure,
                connection.arrival,
                connection.route,
                connection.trip,
            )
            if result.touch(
                (connection.alight, rides), connection.arrival, (connection.board, rides - 1), leg
            ):
                changed = True
        changed = result.walk_closure(timetable, rides) or changed
        if not changed:
            break

    return result
