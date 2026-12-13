"""Errors raised while reading, validating or routing a timetable."""


class InterchangeError(Exception):
    """Base class for everything this package raises on purpose."""


class TimetableError(InterchangeError):
    """The timetable is malformed: a stop is missing, a time goes backwards."""

    def __init__(self, message: str, where: str = "") -> None:
        self.message = message
        self.where = where
        super().__init__(f"{where}: {message}" if where else message)


class RoutingError(InterchangeError):
    """A query could not be answered at all (unknown stop, empty timetable)."""
