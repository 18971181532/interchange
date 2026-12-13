"""The three engines, behind one name."""

from __future__ import annotations

from typing import Optional

from ..errors import InterchangeError
from . import csa, dijkstra, raptor
from .base import Label, Search

ENGINES = {
    "dijkstra": dijkstra.search,
    "csa": csa.search,
    "raptor": raptor.search,
}

ORDER = ("dijkstra", "csa", "raptor")
DEFAULT = "raptor"


def run(
    name: str,
    timetable,
    origin: str,
    destination: Optional[str],
    departure: int,
    max_rides: Optional[int] = None,
) -> Search:
    try:
        engine = ENGINES[name]
    except KeyError:
        raise InterchangeError(
            f"unknown engine {name!r}; choose one of {', '.join(ORDER)}"
        ) from None
    return engine(timetable, origin, destination, departure, max_rides)


__all__ = ["ENGINES", "ORDER", "DEFAULT", "Label", "Search", "run"]
