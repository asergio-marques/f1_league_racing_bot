"""How many rounds' standings a standings channel keeps (#721).

The league's one setting, kept in `results_module_config.standings_kept` and set by
`/results standings keep`. Its CHECK list and this enum are tied by a schema test.
"""

from __future__ import annotations

from enum import Enum


class StandingsKept(Enum):
    """Every round's standings stand in the channel, or only the latest raced round's."""

    EVERY_ROUND = "EVERY_ROUND"
    LATEST = "LATEST"
