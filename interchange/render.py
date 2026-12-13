"""Turning searches into text and into SVG.

Everything here returns strings. No printing, no colours unless an ``Ink`` is
handed in — so the tests can compare exactly what a user would see.
"""

from __future__ import annotations

import unicodedata
from typing import Iterable, List, Optional, Sequence

from .ink import Ink
from .journey import Journey
from .profile import Band, Sample
from .timeutil import format_span, format_time


def width(text: str) -> int:
    """Display width, counting East Asian wide characters as two columns."""
    total = 0
    for character in text:
        total += 2 if unicodedata.east_asian_width(character) in ("W", "F") else 1
    return total


def pad(text: str, size: int, align: str = "left") -> str:
    gap = max(0, size - width(text))
    if align == "right":
        return " " * gap + text
    return text + " " * gap


def table(
    headers: Sequence[str],
    rows: Iterable[Sequence[str]],
    aligns: Optional[Sequence[str]] = None,
    indent: str = "  ",
) -> List[str]:
    rows = [list(row) for row in rows]
    aligns = list(aligns or ["left"] * len(headers))
    sizes = [width(head) for head in headers]
    for row in rows:
        for index, cell in enumerate(row):
            sizes[index] = max(sizes[index], width(cell))
    lines = [indent + "  ".join(pad(head, sizes[i]) for i, head in enumerate(headers)).rstrip()]
    lines.append(indent + "  ".join("-" * size for size in sizes))
    for row in rows:
        lines.append(
            indent + "  ".join(pad(cell, sizes[i], aligns[i]) for i, cell in enumerate(row)).rstrip()
        )
    return lines


def itinerary(journey: Journey, ink: Optional[Ink] = None) -> List[str]:
    ink = ink or Ink(False)
    lines: List[str] = [
        f"{ink.bold(journey.origin)} · leave {format_time(journey.departure)} · "
        f"arrive {ink.bold(format_time(journey.arrival))} "
        f"({format_span(journey.duration)} elapsed)"
    ]
    rows: List[List[str]] = []
    previous_arrival: Optional[int] = None
    for index, leg in enumerate(journey.legs, start=1):
        if previous_arrival is not None and leg.departure > previous_arrival:
            rows.append(
                [
                    "",
                    ink.dim(f"wait {format_span(leg.departure - previous_arrival)} at {leg.source}"),
                    "",
                    "",
                    "",
                    "",
                ]
            )
        label = f"ride {leg.route}" if leg.kind == "ride" else "walk"
        rows.append(
            [
                str(index),
                label,
                f"{leg.source} → {leg.target}",
                format_time(leg.departure),
                format_time(leg.arrival),
                format_span(leg.duration),
            ]
        )
        previous_arrival = leg.arrival
    lines.extend(
        table(
            ["#", "leg", "from → to", "depart", "arrive", "takes"],
            rows,
            ["right", "left", "left", "right", "right", "right"],
        )
    )
    changes = journey.transfers
    summary = f"{journey.rides} ride{'s' if journey.rides != 1 else ''}"
    if changes:
        summary += f", {changes} change{'s' if changes != 1 else ''}"
    if journey.walking:
        summary += f", {format_span(journey.walking)} on foot"
    lines.append(ink.dim("  " + summary))
    return lines


def comparison(rows: Sequence[dict], stops_agreeing: int, total_stops: int, ink: Optional[Ink] = None) -> List[str]:
    ink = ink or Ink(False)
    body: List[List[str]] = []
    for row in rows:
        body.append(
            [
                row["engine"],
                format_time(row["arrival"]) if row["arrival"] is not None else "—",
                f"{row['labels']:,}",
                f"{row['scanned']:,}",
                f"{row['walks']:,}",
            ]
        )
    lines = table(["engine", "arrival", "labels", "scanned", "walks"], body, ["left", "right", "right", "right", "right"])
    if rows:
        fastest = min(rows, key=lambda row: row["scanned"])
        # Dijkstra is the baseline: it is the engine with no shortcut to defend.
        baseline = next((row for row in rows if row["engine"] == "dijkstra"), None)
        baseline = baseline or max(rows, key=lambda row: row["scanned"])
        if baseline["scanned"] and fastest["scanned"] is not None:
            factor = baseline["scanned"] / max(1, fastest["scanned"])
            lines.append(
                ink.dim(
                    f"  {fastest['engine']} scans {factor:.0f}× fewer connections than "
                    f"{baseline['engine']}; arrival times agree on {stops_agreeing} of {total_stops} stops"
                )
            )
    return lines


def band_table(bands: Sequence[Band], ink: Optional[Ink] = None) -> List[str]:
    ink = ink or Ink(False)
    rows = []
    for band in bands:
        rows.append(
            [
                f"{format_time(band.first)}–{format_time(band.last)}",
                format_time(band.arrival) if band.arrival is not None else "no service",
                format_span(band.width) if band.width else "one departure",
            ]
        )
    return table(["leaving", "arriving", "window"], rows, ["left", "right", "right"])


def spark(samples: Sequence[Sample], ink: Optional[Ink] = None) -> str:
    """One character per sample: how much the wait shrinks as you leave later."""
    blocks = "▁▂▃▄▅▆▇█"
    reachable = [sample for sample in samples if sample.reachable]
    if not reachable:
        return "  " + "·" * len(samples) + "   (no service in this window)"
    waits = [sample.arrival - sample.departure for sample in reachable]
    lowest, highest = min(waits), max(waits)
    span = max(1, highest - lowest)
    cells = []
    for sample in samples:
        if not sample.reachable:
            cells.append("·")
        else:
            level = int((highest - (sample.arrival - sample.departure)) / span * (len(blocks) - 1))
            cells.append(blocks[level])
    return "  " + "".join(cells) + f"   (wait {format_span(lowest)} … {format_span(highest)})"


def svg_profile(samples: Sequence[Sample], title: str, width: int = 720, height: int = 300) -> str:
    """A step chart: departure time across, arrival time up."""
    reachable = [sample for sample in samples if sample.reachable]
    if not reachable:
        raise ValueError("a profile with no reachable departure has nothing to draw")
    left, right, top, bottom = 76, 24, 34, 46
    first_departure = samples[0].departure
    last_departure = samples[-1].departure
    low = min(sample.arrival for sample in reachable)
    high = max(sample.arrival for sample in reachable)
    if high == low:
        high = low + 60
    plot_width = width - left - right
    plot_height = height - top - bottom

    def x(departure: int) -> float:
        span = max(1, last_departure - first_departure)
        return left + (departure - first_departure) / span * plot_width

    def y(arrival: int) -> float:
        return top + (high - arrival) / (high - low) * plot_height

    parts: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" role="img" aria-labelledby="t">',
        f'<title id="t">{_escape(title)}</title>',
        '<rect width="100%" height="100%" fill="#fbfaf7"/>',
        f'<text x="{left}" y="22" font-family="ui-sans-serif,system-ui,sans-serif" font-size="13" '
        f'fill="#3d3a34">{_escape(title)}</text>',
    ]
    for step in range(5):
        value = low + (high - low) * step / 4
        line_y = y(int(value))
        parts.append(
            f'<line x1="{left}" y1="{line_y:.1f}" x2="{width - right}" y2="{line_y:.1f}" '
            'stroke="#e4e0d8" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 8}" y="{line_y + 4:.1f}" text-anchor="end" font-family="ui-monospace,'
            f'monospace" font-size="10" fill="#8a857c">{format_time(int(value))}</text>'
        )
    path: List[str] = []
    for sample in samples:
        if not sample.reachable:
            continue
        if not path:
            path.append(f"M {x(sample.departure):.1f} {y(sample.arrival):.1f}")
            path.append(f"H {x(sample.departure):.1f}")
        else:
            path.append(f"V {y(sample.arrival):.1f}")
            path.append(f"H {x(sample.departure):.1f}")
    parts.append(
        f'<path d="{" ".join(path)}" fill="none" stroke="#2f6f4f" stroke-width="2" '
        'stroke-linejoin="round"/>'
    )
    parts.append(
        f'<text x="{width - right}" y="{height - 12}" text-anchor="end" font-family="ui-monospace,'
        f'monospace" font-size="10" fill="#8a857c">{format_time(first_departure)} → '
        f'{format_time(last_departure)} departures</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )
