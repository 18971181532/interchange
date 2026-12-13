"""Shared fixtures: a second, cruder timetable generator.

``interchange.synth`` builds grid cities. This one throws stops, routes and
footpaths together at random, without sharing a line of code with it, so a bug
that lives in the grid generator cannot hide the same bug in an engine.
"""

from __future__ import annotations

import random
from typing import Dict, List

from interchange.timeutil import format_time


def stamp(arrival: int, departure: int) -> str:
    if arrival == departure:
        return format_time(arrival)
    return f"{format_time(arrival)}/{format_time(departure)}"


def random_timetable(
    seed: int,
    stops: int = 5,
    routes: int = 3,
    trips: int = 4,
) -> Dict:
    rng = random.Random(seed)
    stop_ids = [f"S{index}" for index in range(stops)]
    built = []
    for route_index in range(routes):
        length = rng.randint(2, min(4, stops))
        sequence = rng.sample(stop_ids, length)
        # One shape per route, reused by every trip: identical relative offsets
        # mean a later trip can never overtake an earlier one.
        offsets = []
        clock = 0
        for position in range(length):
            dwell = 0 if position in (0, length - 1) else rng.choice([0, 0, 20])
            offsets.append((clock, clock + dwell))
            clock += dwell + rng.choice([90, 120, 180])
        headway = rng.choice([300, 600])
        first = 6 * 3600 + rng.randrange(0, 8) * 300
        raw_trips: List[List[str]] = []
        for trip_index in range(trips):
            start = first + trip_index * headway
            raw_trips.append([stamp(start + arrival, start + departure) for arrival, departure in offsets])
        built.append({"id": f"R{route_index}", "stops": sequence, "trips": raw_trips})

    footpaths = []
    for _ in range(rng.randint(0, 4)):
        source, target = rng.sample(stop_ids, 2)
        footpaths.append({"source": source, "target": target, "seconds": rng.choice([60, 120, 300])})
    return {
        "name": f"random-{seed}",
        "min_transfer": rng.choice([0, 60, 120]),
        "stops": stop_ids,
        "footpaths": footpaths,
        "routes": built,
    }


def hand_written() -> Dict:
    """A three-line city small enough to work out on paper."""
    return {
        "name": "paper",
        "min_transfer": 60,
        "stops": [
            {"id": "A", "name": "Alpha"},
            {"id": "B", "name": "Bravo"},
            {"id": "C", "name": "Charlie"},
        ],
        "footpaths": [{"source": "B", "target": "C", "seconds": 120}],
        "routes": [
            {"id": "R1", "stops": ["A", "B", "C"], "trips": [["08:00", "08:05/08:06", "08:11"], ["08:30", "08:35/08:36", "08:41"]]},
            {"id": "R2", "stops": ["C", "B", "A"], "trips": [["08:20", "08:25/08:26", "08:31"]]},
        ],
    }
