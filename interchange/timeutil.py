"""Clock arithmetic. Seconds since midnight in, human strings out."""

from .errors import TimetableError

MAX_SECONDS = 36 * 3600


def parse_time(text: str, where: str = "") -> int:
    """Read ``HH:MM`` or ``HH:MM:SS`` into seconds since midnight."""
    raw = text.strip()
    parts = raw.split(":")
    if not 2 <= len(parts) <= 3:
        raise TimetableError(f"time {raw!r} is not HH:MM or HH:MM:SS", where)
    try:
        values = [int(part) for part in parts]
    except ValueError:
        raise TimetableError(f"time {raw!r} has a non-numeric field", where) from None
    if len(values) == 2:
        values.append(0)
    hour, minute, second = values
    if hour < 0 or minute < 0 or second < 0:
        raise TimetableError(f"time {raw!r} is negative", where)
    if minute > 59 or second > 59:
        raise TimetableError(f"time {raw!r} has an out-of-range minute or second", where)
    if hour * 3600 + minute * 60 + second > MAX_SECONDS:
        raise TimetableError(f"time {raw!r} is past {MAX_SECONDS // 3600}:00", where)
    return hour * 3600 + minute * 60 + second


def format_time(seconds: int) -> str:
    """Seconds since midnight to ``HH:MM``, or ``HH:MM:SS`` when it has one."""
    sign = "-" if seconds < 0 else ""
    seconds = abs(seconds)
    hour, rest = divmod(seconds, 3600)
    minute, second = divmod(rest, 60)
    if second:
        return f"{sign}{hour:02d}:{minute:02d}:{second:02d}"
    return f"{sign}{hour:02d}:{minute:02d}"


def format_span(seconds: int) -> str:
    """A duration as words: ``4 min``, ``1 h 12 min``, ``45 s``."""
    if seconds < 60:
        return f"{seconds} s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min" if not rest else f"{minutes} min {rest} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"
