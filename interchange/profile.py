"""Departure-time profiles: how the arrival time moves as you leave later.

Ask the same query for every departure in a window and you get a staircase.
Inside a step you can leave later and still arrive at the same time, which is
the whole reason "what time should I leave?" has a non-obvious answer. Each
sample here is an independent query, so a profile can be checked one column at
a time against the single-query answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from . import engines


@dataclass(frozen=True)
class Sample:
    departure: int
    arrival: Optional[int]

    @property
    def reachable(self) -> bool:
        return self.arrival is not None


@dataclass(frozen=True)
class Band:
    """A run of departures that all arrive at the same time."""

    first: int
    last: int
    arrival: Optional[int]

    @property
    def width(self) -> int:
        return self.last - self.first


def profile(
    timetable,
    origin: str,
    destination: str,
    start: int,
    end: int,
    step: int,
    engine: str = engines.DEFAULT,
    max_rides: Optional[int] = None,
    limit: Optional[int] = None,
) -> List[Sample]:
    if step <= 0:
        raise ValueError("the profile step must be positive")
    samples: List[Sample] = []
    clock = start
    while clock <= end and (limit is None or len(samples) < limit):
        search = engines.run(engine, timetable, origin, destination, clock, max_rides)
        journey = search.journey(destination)
        samples.append(Sample(clock, journey.arrival if journey else None))
        clock += step
    return samples


def bands(samples: List[Sample]) -> List[Band]:
    """Collapse the staircase into runs of equal arrival."""
    if not samples:
        return []
    result: List[Band] = []
    first = samples[0].departure
    previous = samples[0]
    for sample in samples[1:]:
        if sample.arrival != previous.arrival:
            result.append(Band(first, previous.departure, previous.arrival))
            first = sample.departure
        previous = sample
    result.append(Band(first, previous.departure, previous.arrival))
    return result


def monotone(samples: List[Sample]) -> bool:
    """True if leaving later never gets you there earlier.

    This is a theorem, not an observation: a later departure can reach a subset
    of the services an earlier one could reach, so its best arrival can only be
    worse. Checking it is a cheap way to catch an engine that invents an answer.
    """
    previous: Optional[Sample] = None
    for sample in samples:
        if previous is not None and previous.reachable and sample.reachable:
            if sample.arrival < previous.arrival:
                return False
        previous = sample
    return True


def widest(bands: List[Band]) -> Optional[Band]:
    """The band with the most slack: leave this much later, arrive the same."""
    reachable = [band for band in bands if band.arrival is not None]
    return max(reachable, key=lambda band: band.width, default=None)
