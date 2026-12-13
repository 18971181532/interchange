"""Deterministic timetable generator.

Every example in this repository is produced by this module, so the numbers in
the README can be rebuilt from a seed instead of pasted from somewhere.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

from .timeutil import format_time


def build(
    stops: int = 20,
    lines: int = 5,
    seed: int = 0,
    headway: int = 900,
    hop: int = 180,
    dwell: int = 20,
    walk: int = 600,
    first: int = 6 * 3600,
    last: int = 20 * 3600,
) -> Dict[str, Any]:
    """A grid city: stops on a lattice, lines along rows and columns."""
    if stops < 2:
        raise ValueError("a city needs at least two stops")
    columns = max(2, math.ceil(math.sqrt(stops)))
    rows = max(2, math.ceil(stops / columns))
    identifiers: List[str] = []
    names: List[str] = []
    grid: List[List[str]] = []
    for row in range(rows):
        line_of_stops: List[str] = []
        for column in range(columns):
            if len(identifiers) >= stops:
                break
            stop_id = f"{chr(ord('A') + column)}{row + 1}"
            identifiers.append(stop_id)
            names.append(f"{chr(ord('A') + column)}{row + 1}")
            line_of_stops.append(stop_id)
        grid.append(line_of_stops)

    candidates: List[List[str]] = []
    for row in grid:
        if len(row) >= 2:
            candidates.append(list(row))
    for column in range(columns):
        vertical = [grid[row][column] for row in range(rows) if column < len(grid[row])]
        if len(vertical) >= 2:
            candidates.append(vertical)
    # A fixed, seed-dependent shuffle keeps the city reproducible but not always
    # the same five lines.
    order = list(range(len(candidates)))
    state = (seed * 2654435761 + 12345) & 0xFFFFFFFF
    for index in range(len(order) - 1, 0, -1):
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        swap = state % (index + 1)
        order[index], order[swap] = order[swap], order[index]
    chosen = [candidates[index] for index in order[: max(1, min(lines, len(candidates)))]]

    routes = []
    for number, sequence in enumerate(chosen, start=1):
        times = _line_times(len(sequence), first, hop, dwell)
        trips = []
        start = first
        while start <= last:
            trips.append([_stamp(start + arrival - first, start + departure - first) for arrival, departure in times])
            start += headway
        routes.append({"id": f"R{number}", "stops": sequence, "trips": trips})

    footpaths = []
    seen = set()
    for row in range(rows):
        for column in range(columns):
            if row >= len(grid) or column >= len(grid[row]):
                continue
            stop_id = grid[row][column]
            for other_row, other_column in ((row + 1, column), (row, column + 1)):
                if other_row < len(grid) and other_column < len(grid[other_row]):
                    other = grid[other_row][other_column]
                    for source, target in ((stop_id, other), (other, stop_id)):
                        if (source, target) not in seen:
                            seen.add((source, target))
                            footpaths.append({"source": source, "target": target, "seconds": walk})

    return {
        "name": f"grid-{columns}x{rows}-s{seed}",
        "min_transfer": 60,
        "stops": [{"id": stop_id, "name": name} for stop_id, name in zip(identifiers, names)],
        "footpaths": footpaths,
        "routes": routes,
    }


def _line_times(count: int, start: int, hop: int, dwell: int) -> List[tuple]:
    times = []
    clock = start
    for position in range(count):
        arrival = clock
        departure = arrival if position in (0, count - 1) else arrival + dwell
        times.append((arrival, departure))
        clock = departure + hop
    return times


def _stamp(arrival: int, departure: int) -> str:
    if arrival == departure:
        return format_time(arrival)
    return f"{format_time(arrival)}/{format_time(departure)}"
