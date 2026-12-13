from __future__ import annotations

import sys

if sys.version_info < (3, 10):
    raise SystemExit("interchange needs Python 3.10 or newer")

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
