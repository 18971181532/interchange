"""ANSI colour, switched off when the output is not a terminal."""

from __future__ import annotations

import os
import sys
from typing import Optional

_RESET = "\033[0m"


class Ink:
    def __init__(self, colour: bool = True) -> None:
        self.colour = colour

    def _wrap(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}{_RESET}" if self.colour else text

    def bold(self, text: str) -> str:
        return self._wrap(text, "1")

    def dim(self, text: str) -> str:
        return self._wrap(text, "2")

    def green(self, text: str) -> str:
        return self._wrap(text, "32")

    def amber(self, text: str) -> str:
        return self._wrap(text, "33")

    def red(self, text: str) -> str:
        return self._wrap(text, "31")

    def blue(self, text: str) -> str:
        return self._wrap(text, "34")

    def cyan(self, text: str) -> str:
        return self._wrap(text, "36")


def supports_colour(stream=None) -> bool:
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return bool(getattr(stream, "isatty", lambda: False)())


def default_ink(stream: Optional[object] = None) -> Ink:
    return Ink(supports_colour(stream))
