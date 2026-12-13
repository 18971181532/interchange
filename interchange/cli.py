"""The command line: seven verbs, four exit codes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import __version__, engines, report, synth
from .errors import InterchangeError, TimetableError
from .ink import default_ink
from .journey import Journey
from .profile import profile as build_profile
from .render import svg_profile
from .timeutil import parse_time
from .timetable import Timetable, dumps

EXIT_OK = 0
EXIT_UNREACHABLE = 1
EXIT_DISAGREE = 2
EXIT_BAD_INPUT = 3


class ArgumentParser(argparse.ArgumentParser):
    """Usage errors leave with 3, like every other kind of bad input."""

    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        print(f"usage error: {message}", file=sys.stderr)
        raise SystemExit(EXIT_BAD_INPUT)


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(
        prog="interchange",
        description="Three public-transit routers that have to agree with each other.",
    )
    parser.add_argument("--no-color", action="store_true", help="never colour the output")
    parser.add_argument("--version", action="version", version=f"interchange {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    route = subparsers.add_parser("route", help="plan one journey")
    _add_timetable(route)
    route.add_argument("origin")
    route.add_argument("destination")
    route.add_argument("--at", default="08:00", help="departure time, HH:MM (default 08:00)")
    route.add_argument("--engine", choices=engines.ORDER, default=engines.DEFAULT)
    route.add_argument("--transfers", type=int, default=None, help="maximum number of changes")
    route.add_argument("--json", action="store_true", help="print the journey as JSON")
    route.set_defaults(handler=cmd_route)

    compare = subparsers.add_parser("compare", help="run all three engines and check they agree")
    _add_timetable(compare)
    compare.add_argument("origin")
    compare.add_argument("destination")
    compare.add_argument("--at", default="08:00")
    compare.add_argument("--transfers", type=int, default=None)
    compare.add_argument("--json", action="store_true")
    compare.set_defaults(handler=cmd_compare)

    prof = subparsers.add_parser("profile", help="arrival time for every departure in a window")
    _add_timetable(prof)
    prof.add_argument("origin")
    prof.add_argument("destination")
    prof.add_argument("--from", dest="start", default="07:00")
    prof.add_argument("--to", dest="end", default="09:00")
    prof.add_argument("--step", type=int, default=60, help="seconds between sampled departures")
    prof.add_argument("--engine", choices=engines.ORDER, default=engines.DEFAULT)
    prof.add_argument("--transfers", type=int, default=None)
    prof.add_argument("--svg", help="also write the stair-step chart to this path")
    prof.add_argument("--json", action="store_true")
    prof.set_defaults(handler=cmd_profile)

    check = subparsers.add_parser("check", help="validate a timetable, or an itinerary against it")
    _add_timetable(check)
    check.add_argument("--journey", help="a journey JSON file to re-check against the timetable")
    check.add_argument("--json", action="store_true")
    check.set_defaults(handler=cmd_check)

    gen = subparsers.add_parser("gen", help="write a generated timetable")
    gen.add_argument("--stops", type=int, default=20)
    gen.add_argument("--lines", type=int, default=5)
    gen.add_argument("--seed", type=int, default=0)
    gen.add_argument("--headway", type=int, default=900, help="seconds between trips")
    gen.add_argument("--out", help="write here instead of stdout")
    gen.set_defaults(handler=cmd_gen)

    demo = subparsers.add_parser("demo", help="run the built-in demonstrations")
    demo.add_argument("--only", help="run just one claim, by name")
    demo.set_defaults(handler=cmd_demo)

    version = subparsers.add_parser("version", help="print the version")
    version.set_defaults(handler=cmd_version)
    return parser


def _add_timetable(parser: ArgumentParser) -> None:
    parser.add_argument("timetable", help="a timetable JSON file")


# -- verbs ---------------------------------------------------------------


def cmd_route(args) -> int:
    timetable = Timetable.load(args.timetable)
    origin = timetable.find_stop(args.origin)
    destination = timetable.find_stop(args.destination)
    departure = parse_time(args.at)
    max_rides = None if args.transfers is None else args.transfers + 1
    search = engines.run(args.engine, timetable, origin, destination, departure, max_rides)
    lines, payload = report.route_report(timetable, search, origin, destination, departure, _ink(args))
    _emit(lines, payload, args)
    return EXIT_OK if payload["journey"] else EXIT_UNREACHABLE


def cmd_compare(args) -> int:
    timetable = Timetable.load(args.timetable)
    origin = timetable.find_stop(args.origin)
    destination = timetable.find_stop(args.destination)
    departure = parse_time(args.at)
    max_rides = None if args.transfers is None else args.transfers + 1
    lines, payload, agree = report.compare_report(
        timetable, origin, destination, departure, max_rides, _ink(args)
    )
    _emit(lines, payload, args)
    return EXIT_OK if agree else EXIT_DISAGREE


def cmd_profile(args) -> int:
    timetable = Timetable.load(args.timetable)
    origin = timetable.find_stop(args.origin)
    destination = timetable.find_stop(args.destination)
    start = parse_time(args.start)
    end = parse_time(args.end)
    max_rides = None if args.transfers is None else args.transfers + 1
    samples = build_profile(timetable, origin, destination, start, end, args.step, args.engine, max_rides)
    lines, payload = report.profile_report(
        timetable, origin, destination, samples, start, end, args.step, args.engine, _ink(args)
    )
    if args.svg:
        title = f"{origin} → {destination}: arrival against departure, {timetable.name}"
        Path(args.svg).write_text(svg_profile(samples, title), encoding="utf-8")
        lines.append(_ink(args).dim(f"  wrote {args.svg}"))
    _emit(lines, payload, args)
    return EXIT_OK


def cmd_check(args) -> int:
    timetable = Timetable.load(args.timetable)
    ink = _ink(args)
    if not args.journey:
        lines, payload, ok = report.check_report(timetable, args.timetable, ink)
        _emit(lines, payload, args)
        return EXIT_OK if ok else EXIT_DISAGREE
    path = Path(args.journey)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise TimetableError(f"cannot read journey: {error.strerror}", str(path)) from None
    except json.JSONDecodeError as error:
        raise TimetableError(f"not valid JSON: {error.msg}", str(path)) from None
    # Accept either a bare journey or the whole `route --json` payload, so
    # `route --json > f.json` can be fed straight back in.
    if isinstance(raw, dict) and "journey" in raw:
        raw = raw["journey"]
    journey = Journey.from_dict(raw)
    for stop_id in (journey.origin, journey.destination):
        if stop_id not in timetable.stops:
            raise TimetableError(f"journey mentions unknown stop {stop_id!r}", str(path))
    lines, payload, ok = report.journey_check_report(journey, timetable, str(path), ink)
    _emit(lines, payload, args)
    return EXIT_OK if ok else EXIT_DISAGREE


def cmd_gen(args) -> int:
    data = synth.build(stops=args.stops, lines=args.lines, seed=args.seed, headway=args.headway)
    text = dumps(data)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.out} · {len(data['stops'])} stops · {len(data['routes'])} routes")
    else:
        print(text)
    return EXIT_OK


def cmd_demo(args) -> int:
    from . import demo as demo_module

    return demo_module.run(only=args.only, ink=default_ink(sys.stdout))


def cmd_version(args) -> int:
    print(f"interchange {__version__}")
    return EXIT_OK


# -- plumbing ------------------------------------------------------------


def _ink(args):
    if getattr(args, "no_color", False):
        from .ink import Ink

        return Ink(False)
    return default_ink(sys.stdout)


def _emit(lines: Sequence[str], payload: dict, args) -> None:
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print("\n".join(lines))


def _force_utf8() -> None:
    """Pipes and consoles on Windows default to a code page that cannot hold "→".

    Reconfiguring the two standard streams costs nothing where it is already
    UTF-8 and stops every non-ASCII tabular character from raising mid-report.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    _force_utf8()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_code:
        return int(exit_code.code or 0)
    try:
        return int(args.handler(args))
    except TimetableError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except InterchangeError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except BrokenPipeError:
        return EXIT_OK
