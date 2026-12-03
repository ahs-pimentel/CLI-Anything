"""Name the program was invoked with (``cli-anything-teams`` or its alias ``sea-teams``).

Used in hints such as "run '<prog> auth login'" so they match what the user typed.
"""

from __future__ import annotations

import os
import sys

CANONICAL = "cli-anything-teams"
ALIASES = ("cli-anything-teams", "sea-teams")


def prog_name() -> str:
    invoked = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    return invoked if invoked in ALIASES else CANONICAL
