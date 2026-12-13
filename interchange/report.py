"""Assembling what the commands print, and the data behind it."""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import engines, profile as profiles
from .ink import Ink
from .journey import Journey
from .render import band_table, comparison, itinerary, spark
from .timeutil import format_span, format_time


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def header(timetable, ink: Ink) -> List[str]:
    stats = timetable.stats()
    name = timetable.name or "timetable"
    return [
        ink.bold(name),
        ink.dim(
            f"  {_plural(stats['stops'], 'stop')} · {_plural(stats['routes'], 'route')} · "
            f"{_plural(stats['trips'], 'trip')} · {_plural(stats['connections'], 'ride')} · "
            f"{_plural(stats['footpaths'], 'footpath')} · "
            f"min transfer {format_span(timetable.min_transfer)}"
        ),
    ]


def route_report(timetable, search, origin: str, destination: str, departure: int, ink: Ink) -> Tuple[List[str], dict]:
    journey = search.journey(destination)
    lines = header(timetable, ink)
    lines.append("")
    lines.append(f"{origin} → {destination} · query at {format_time(departure)} · engine {search.engine}")
    lines.append("")
    if journey is None:
        lines.append(ink.red(f"  no journey: {destination} cannot be reached from {origin}"))
        return lines, _route_payload(timetable, search, origin, destination, departure, None)

    lines.extend(itinerary(journey, ink))
    problems = journey.validate(timetable)
    if problems:
        lines.append("")
        lines.append(ink.red("  this itinerary does not check out against the timetable:"))
        for problem in problems:
            lines.append(ink.red(f"    - {problem}"))
    lines.append("")
    lines.append(ink.dim("  " + search.describe()))
    return lines, _route_payload(timetable, search, origin, destination, departure, journey)


def _route_payload(timetable, search, origin, destination, departure, journey) -> dict:
    return {
        "timetable": {"name": timetable.name, **timetable.stats()},
        "query": {
            "origin": origin,
            "destination": destination,
            "departure": format_time(departure),
            "engine": search.engine,
            "max_rides": search.max_rides,
        },
        "journey": journey.to_dict() if journey else None,
        "search": dict(search.stats),
    }


def compare_report(
    timetable,
    origin: str,
    destination: str,
    departure: int,
    max_rides: Optional[int],
    ink: Ink,
) -> Tuple[List[str], dict, bool]:
    searches = {
        name: engines.run(name, timetable, origin, destination, departure, max_rides)
        for name in engines.ORDER
    }
    arrivals = {name: search.earliest() for name, search in searches.items()}
    stops = set()
    for table in arrivals.values():
        stops.update(table)
    mismatches = []
    for stop in sorted(stops):
        seen = {name: table.get(stop) for name, table in arrivals.items()}
        if len({None if value is None else value for value in seen.values()}) > 1:
            mismatches.append({"stop": stop, "arrivals": {k: (format_time(v) if v is not None else None) for k, v in seen.items()}})

    rows = []
    for name in engines.ORDER:
        search = searches[name]
        journey = search.journey(destination)
        rows.append(
            {
                "engine": name,
                "arrival": journey.arrival if journey else None,
                "labels": search.stats["labels"],
                "scanned": search.stats["scanned"],
                "walks": search.stats["walks"],
            }
        )

    lines = header(timetable, ink)
    lines.append("")
    lines.append(
        f"{origin} → {destination} · query at {format_time(departure)} · "
        f"{len(stops)} stops reached · "
        + ("no ride limit" if max_rides is None else f"at most {max_rides - 1} change(s)")
    )
    lines.append("")
    lines.extend(comparison(rows, len(stops) - len([m for m in mismatches]), len(stops), ink))
    if mismatches:
        lines.append("")
        lines.append(ink.red(f"  the engines disagree at {len(mismatches)} stop(s):"))
        for entry in mismatches[:8]:
            detail = ", ".join(f"{name} {when or 'unreachable'}" for name, when in entry["arrivals"].items())
            lines.append(ink.red(f"    {entry['stop']}: {detail}"))
    journey = searches[engines.DEFAULT].journey(destination)
    payload = {
        "query": {
            "origin": origin,
            "destination": destination,
            "departure": format_time(departure),
            "max_rides": max_rides,
        },
        "engines": rows,
        "agree": not mismatches,
        "mismatches": mismatches,
        "journey": journey.to_dict() if journey else None,
    }
    return lines, payload, not mismatches


def profile_report(
    timetable,
    origin: str,
    destination: str,
    samples: Sequence[profiles.Sample],
    start: int,
    end: int,
    step: int,
    engine: str,
    ink: Ink,
) -> Tuple[List[str], dict]:
    bands = profiles.bands(samples)
    widest = profiles.widest(bands)
    lines = header(timetable, ink)
    lines.append("")
    lines.append(
        f"{origin} → {destination} · every {format_span(step)} from {format_time(start)} "
        f"to {format_time(end)} · engine {engine}"
    )
    lines.append("")
    lines.append(spark(samples, ink))
    lines.append("")
    lines.extend(band_table(bands, ink))
    lines.append("")
    if widest is not None:
        lines.append(
            ink.dim(
                f"  {len(samples)} departures · {len(bands)} bands · the widest band lets you "
                f"leave {format_span(widest.width)} later and still arrive at "
                f"{format_time(widest.arrival)}"
            )
        )
    payload = {
        "query": {
            "origin": origin,
            "destination": destination,
            "start": format_time(start),
            "end": format_time(end),
            "step": step,
            "engine": engine,
        },
        "samples": [
            {"departure": format_time(s.departure), "arrival": format_time(s.arrival) if s.arrival is not None else None}
            for s in samples
        ],
        "bands": [
            {
                "first": format_time(band.first),
                "last": format_time(band.last),
                "arrival": format_time(band.arrival) if band.arrival is not None else None,
            }
            for band in bands
        ],
        "widest_band": (
            {"width": widest.width, "arrival": format_time(widest.arrival)} if widest is not None else None
        ),
        "monotone": profiles.monotone(samples),
    }
    return lines, payload


def check_report(timetable, path: str, ink: Ink) -> Tuple[List[str], dict, bool]:
    stats = timetable.stats()
    lines = [
        ink.bold(str(path)),
        f"  {_plural(stats['stops'], 'stop')} · {_plural(stats['routes'], 'route')} · "
        f"{_plural(stats['trips'], 'trip')} · {_plural(stats['connections'], 'ride')} · "
        f"{_plural(stats['footpaths'], 'footpath')}",
        ink.green("  ok — every trip runs forwards, every footpath lands on a stop, no trip overtakes another"),
    ]
    return lines, {"timetable": {"name": timetable.name, **stats}, "ok": True}, True


def journey_check_report(journey: Journey, timetable, path: str, ink: Ink) -> Tuple[List[str], dict, bool]:
    problems = journey.validate(timetable)
    lines = [ink.bold(f"journey {path}"), ""]
    lines.extend(itinerary(journey, ink))
    lines.append("")
    if problems:
        lines.append(ink.red(f"  {len(problems)} problem(s):"))
        for problem in problems:
            lines.append(ink.red(f"    - {problem}"))
    else:
        lines.append(ink.green("  ok — every leg matches a ride or a footpath, and the times line up"))
    return lines, {"journey": journey.to_dict(), "problems": problems, "ok": not problems}, not problems
