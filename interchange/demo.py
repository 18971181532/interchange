"""The demonstrations: seven claims, each one an assertion about this code.

``interchange demo`` runs them all and exits non-zero if any of them stops being
true. They are written to be read — each one is a small, complete argument.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from . import engines, profile as profiles, synth
from .errors import TimetableError
from .ink import Ink
from .timeutil import format_time
from .timetable import Timetable


def run(only: Optional[str] = None, ink: Optional[Ink] = None) -> int:
    ink = ink or Ink(False)
    chosen = [claim for claim in CLAIMS if only is None or claim.name == only]
    if not chosen:
        names = ", ".join(claim.name for claim in CLAIMS)
        print(f"no claim named {only!r}; try one of {names}")
        return 3
    failures = 0
    print(ink.bold(f"interchange {_version()} · {len(chosen)} claim(s)"))
    for claim in chosen:
        print()
        print(ink.bold(f"{claim.name} — {claim.title}"))
        try:
            ok, lines = claim.run()
        except (AssertionError, TimetableError, KeyError, ValueError) as error:
            ok, lines = False, [f"the claim itself failed: {error!r}"]
        for line in lines:
            print(f"  {line}")
        print("  " + (ink.green("holds") if ok else ink.red("does not hold")))
        failures += 0 if ok else 1
    print()
    if failures:
        print(ink.red(f"{failures} claim(s) do not hold"))
        return 1
    print(ink.green(f"all {len(chosen)} claim(s) hold"))
    return 0


def _version() -> str:
    from . import __version__

    return __version__


# -- the claims ----------------------------------------------------------


def _agreement():
    timetable = Timetable.from_dict(synth.build(stops=9, lines=3, seed=3, headway=900))
    queries = 0
    compared = 0
    disagreements = []
    for origin in timetable.stop_order:
        for destination in timetable.stop_order:
            for departure in (7 * 3600, 12 * 3600 + 1800):
                tables = {
                    name: engines.run(name, timetable, origin, destination, departure).earliest()
                    for name in engines.ORDER
                }
                queries += 1
                for stop in timetable.stop_order:
                    values = {table.get(stop) for table in tables.values()}
                    compared += 1
                    if len(values) > 1:
                        disagreements.append((origin, destination, departure, stop, values))
    ok = not disagreements
    lines = [
        f"city {timetable.name}: {len(timetable.stops)} stops, {len(timetable.connections):,} rides",
        f"{queries} queries × {len(timetable.stops)} stops = {compared:,} arrival times compared",
        f"{len(disagreements)} disagreement(s) between dijkstra, csa and raptor",
    ]
    if disagreements:
        first = disagreements[0]
        lines.append(f"first: from {first[0]} to {first[1]} at {format_time(first[2])}, stop {first[3]}: {first[4]}")
    return ok, lines


def _fewer_scans():
    timetable = Timetable.from_dict(synth.build(stops=20, lines=6, seed=5, headway=600))
    origin, destination, departure = timetable.stop_order[0], timetable.stop_order[-1], 8 * 3600
    counts = {}
    arrivals = {}
    for name in engines.ORDER:
        search = engines.run(name, timetable, origin, destination, departure)
        counts[name] = search.stats["scanned"]
        journey = search.journey(destination)
        arrivals[name] = journey.arrival if journey else None
    ok = len(set(arrivals.values())) == 1 and counts["raptor"] < counts["dijkstra"]
    ratio = counts["dijkstra"] / max(1, counts["raptor"])
    lines = [
        f"city {timetable.name}: {len(timetable.stops)} stops, {len(timetable.connections):,} rides",
        f"query {origin} → {destination} at {format_time(departure)}",
        f"one answer: {format_time(arrivals['raptor'])} for all three engines",
        "  " + "   ".join(f"{name} {counts[name]:,}" for name in engines.ORDER) + "   (connections scanned)",
        f"raptor does {ratio:.0f}× less work than dijkstra and finds the same arrival time",
    ]
    return ok, lines


def _rounds_bound_changes():
    timetable = Timetable.from_dict(synth.build(stops=16, lines=5, seed=11, headway=900))
    origin, destination = _directly_connected(timetable)
    if origin is None:
        return False, ["no pair of stops is joined by a single ride, so the claim cannot be tested"]
    rows = []
    limit_holds = True
    arrivals = []
    for changes in (0, 1, 2):
        search = engines.run("raptor", timetable, origin, destination, 8 * 3600, changes + 1)
        journey = search.journey(destination)
        arrivals.append(journey.arrival if journey else None)
        limit_holds = limit_holds and search.stats["rounds"] <= changes + 1
        rows.append(
            f"at most {changes} change(s): {search.stats['rounds']} round(s), "
            f"arrives {format_time(journey.arrival) if journey else 'nowhere'}"
        )
    reachable = [arrival for arrival in arrivals if arrival is not None]
    ordered = all(
        arrivals[i] is None or (arrivals[i + 1] is not None and arrivals[i + 1] <= arrivals[i])
        for i in range(len(arrivals) - 1)
    )
    ok = limit_holds and ordered and len(reachable) == 3
    return ok, [
        f"{origin} → {destination} on city {timetable.name}",
        *rows,
        "a transfer limit is a round limit, and one more round can only arrive earlier",
    ]


def _directly_connected(timetable):
    for connection in timetable.connections:
        if connection.board != connection.alight:
            return connection.board, connection.alight
    return None, None


def _itineraries_check_out():
    timetable = Timetable.from_dict(synth.build(stops=12, lines=4, seed=7, headway=900))
    checked = 0
    bad = []
    for index, origin in enumerate(timetable.stop_order):
        destination = timetable.stop_order[(index * 5 + 3) % len(timetable.stop_order)]
        for name in engines.ORDER:
            search = engines.run(name, timetable, origin, destination, 8 * 3600)
            journey = search.journey(destination)
            if journey is None:
                continue
            checked += 1
            problems = journey.validate(timetable)
            if problems:
                bad.append((name, origin, destination, problems))
    ok = checked > 0 and not bad
    lines = [
        f"{checked} itineraries from three engines, re-checked against the timetable alone",
        "each ride is matched to a real trip, each walk to a real footpath, each change to the minimum",
    ]
    if bad:
        lines.append(f"first failure: {bad[0]}")
    return ok, lines


def _walk_chains():
    data = {
        "name": "two-walks",
        "min_transfer": 60,
        "stops": ["A", "B", "C"],
        "footpaths": [
            {"source": "A", "target": "B", "seconds": 60},
            {"source": "B", "target": "C", "seconds": 60},
        ],
        "routes": [{"id": "R1", "stops": ["A", "C"], "trips": [["09:00", "09:40"]]}],
    }
    timetable = Timetable.from_dict(data)
    answers = {}
    for name in engines.ORDER:
        search = engines.run(name, timetable, "A", "C", 8 * 3600)
        answers[name] = search.earliest().get("C")
    ok = set(answers.values()) == {8 * 3600 + 120}
    lines = [
        "A → C, leaving 08:00: the only fast way is two footpaths in a row, 60 s each",
        "  " + "   ".join(f"{name} {format_time(value)}" for name, value in answers.items()),
        "the ride at 09:00 is slower, so the answer is the walk chain: 08:02",
        "a single footpath relaxation pass would answer 08:01 and be quietly wrong",
    ]
    return ok, lines


def _overtaking_is_rejected():
    data = {
        "name": "overtaking",
        "stops": ["A", "B"],
        "routes": [
            {
                "id": "R1",
                "stops": ["A", "B"],
                "trips": [["08:00", "08:40"], ["08:05", "08:20"]],
            }
        ],
    }
    message = ""
    try:
        Timetable.from_dict(data)
    except TimetableError as error:
        message = str(error)
    ok = "overtakes" in message
    lines = [
        "a route whose second trip leaves later and arrives earlier is two services, not one",
        f"the loader says: {message or 'nothing — it accepted the timetable'}",
    ]
    return ok, lines


def _staircase():
    timetable = Timetable.from_dict(synth.build(stops=12, lines=4, seed=2, headway=900))
    origin, destination = timetable.stop_order[0], timetable.stop_order[-1]
    samples = profiles.profile(timetable, origin, destination, 7 * 3600, 9 * 3600, 60)
    bands = profiles.bands(samples)
    widest = profiles.widest(bands)
    ok = profiles.monotone(samples) and widest is not None and widest.width > 0
    lines = [
        f"{origin} → {destination}, sampled every minute from 07:00 to 09:00",
        f"{len(samples)} departures collapse into {len(bands)} bands of equal arrival",
        "arrival never gets earlier as the departure gets later — that is a theorem, and it holds for all "
        f"{len(samples)} samples",
    ]
    if widest is not None:
        lines.append(
            f"the widest band: leave anywhere from {format_time(widest.first)} to "
            f"{format_time(widest.last)} and still arrive at {format_time(widest.arrival)}"
        )
    return ok, lines


@dataclass(frozen=True)
class Claim:
    name: str
    title: str
    run: Callable[[], Tuple[bool, List[str]]]


CLAIMS: List[Claim] = [
    Claim("agree", "all three engines return the same arrival at every stop", _agreement),
    Claim("fewer-scans", "raptor finds the same answer with far less work", _fewer_scans),
    Claim("rounds", "a transfer limit is a round limit", _rounds_bound_changes),
    Claim("itineraries-check", "every itinerary re-checks against the timetable", _itineraries_check_out),
    Claim("walk-chains", "two footpaths in a row cost two walks, not one", _walk_chains),
    Claim("overtaking", "the loader rejects a route whose trips overtake", _overtaking_is_rejected),
    Claim("staircase", "arrival is a staircase, and it is wide", _staircase),
]
