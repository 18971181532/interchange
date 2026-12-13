"""The shape every engine has to return.

All three engines fill the same structure: a label per ``(stop, rides)`` pair.
Keeping the bookkeeping identical is what makes the comparison in ``compare``
meaningful — the engines differ in which labels they *reach*, not in how a
label is written down.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..journey import Journey, Leg

Key = Tuple[str, int]


@dataclass(frozen=True)
class Label:
    """``you can be at stop, having taken at most rides rides, at arrival``."""

    stop: str
    rides: int
    arrival: int
    parent: Optional[Key] = None
    leg: Optional[Leg] = None


@dataclass
class Search:
    engine: str
    origin: str
    departure: int
    min_transfer: int
    max_rides: Optional[int]
    destination: Optional[str] = None
    labels: Dict[Key, Label] = field(default_factory=dict)
    stats: Dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("labels", "attempts", "scanned", "walks", "rounds"):
            self.stats.setdefault(name, 0)

    # -- writing ---------------------------------------------------------

    def touch(self, key: Key, arrival: int, parent: Optional[Key], leg: Optional[Leg]) -> bool:
        """Record a label, keeping it only if it beats what was there."""
        self.stats["attempts"] += 1
        existing = self.labels.get(key)
        if existing is not None and existing.arrival <= arrival:
            return False
        self.labels[key] = Label(key[0], key[1], arrival, parent, leg)
        self.stats["labels"] += 1
        return True

    def walk_closure(self, timetable, rides: int) -> bool:
        """Close the labels at ``rides`` under footpaths, chained to a fixpoint.

        Walks cost time but not a ride, so a chain of two footpaths must end up
        with the same ride count as a single one. Relaxing footpaths once per
        round silently loses the second hop; the exhaustive comparison against
        the Dijkstra engine is what caught this.
        """
        changed = False
        pending = [key[0] for key in self.labels if key[1] == rides]
        while pending:
            stop = pending.pop()
            label = self.labels.get((stop, rides))
            if label is None:
                continue
            for target, seconds in timetable.walks.get(stop, ()):
                self.stats["walks"] += 1
                arrival = label.arrival + seconds
                leg = Leg("walk", stop, target, label.arrival, arrival)
                if self.touch((target, rides), arrival, (stop, rides), leg):
                    changed = True
                    pending.append(target)
        return changed

    # -- reading ---------------------------------------------------------

    def ready(self, rides: int, arrival: int) -> int:
        """The earliest time you may board, having already taken ``rides`` rides.

        ``min_transfer`` is the time it takes to get off one vehicle and onto
        another, so it applies to every boarding except the first: before the
        first ride you are simply standing at the stop. Subtracting it from the
        origin label instead — the usual shortcut — quietly lets a walk start
        before the query's departure time, and a walk can chain.
        """
        return arrival + (self.min_transfer if rides else 0)

    def best_key(self, stop: str) -> Optional[Key]:
        best: Optional[Key] = None
        for key, label in self.labels.items():
            if key[0] != stop:
                continue
            if best is None or (label.arrival, label.rides) < (
                self.labels[best].arrival,
                self.labels[best].rides,
            ):
                best = key
        return best

    def earliest(self) -> Dict[str, int]:
        """The earliest arrival at every stop, with any number of rides."""
        result: Dict[str, int] = {}
        for (stop, _rides), label in self.labels.items():
            if stop not in result or label.arrival < result[stop]:
                result[stop] = label.arrival
        return result

    def journey(self, destination: str) -> Optional[Journey]:
        key = self.best_key(destination)
        if key is None:
            return None
        label = self.labels[key]
        if label.rides == 0 and not label.leg:
            return Journey(self.origin, destination, self.departure, label.arrival, ())
        legs: List[Leg] = []
        cursor: Optional[Key] = key
        while cursor is not None:
            current = self.labels[cursor]
            if current.leg is None:
                break
            legs.append(current.leg)
            cursor = current.parent
        legs.reverse()
        if not legs:
            return None
        return Journey(self.origin, destination, self.departure, legs[-1].arrival, tuple(legs))

    def describe(self) -> str:
        walks = self.stats["walks"]
        parts = [
            f"{self.stats['labels']} label" + ("" if self.stats["labels"] == 1 else "s"),
            f"{self.stats['scanned']} connection" + ("" if self.stats["scanned"] == 1 else "s") + " scanned",
            f"{walks} footpath step" + ("" if walks == 1 else "s"),
        ]
        if self.stats["rounds"]:
            parts.append(
                f"{self.stats['rounds']} round" + ("" if self.stats["rounds"] == 1 else "s")
            )
        return f"{self.engine}: " + ", ".join(parts)
