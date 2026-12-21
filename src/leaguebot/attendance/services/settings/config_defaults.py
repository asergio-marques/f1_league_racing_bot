"""The one read of `attendance_config`'s column defaults.

The module keeps one copy of its packaged defaults, the schema's own: the row the module's switch-on
writes leaves them to the column defaults. Every reader that wants them where no configuration is
stored (`windows_on`, `AttendanceService.get_config_or_defaults`, `penalties.default_penalties_on`)
reads them here, so no two can differ, and none writes a row. Imports only `aiosqlite`, so that the
scoring can read through it without a cycle.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import aiosqlite


async def config_defaults_on(
    db: aiosqlite.Connection, columns: Sequence[str] | None = None
) -> dict[str, Any]:
    """The schema's default of each of `attendance_config`'s *columns*, or of every column where
    none is given, as SQLite holds it (text, None where a column has no default). Reads only."""
    if columns is None:
        cursor = await db.execute("SELECT name, dflt_value FROM pragma_table_info('attendance_config')")
    else:
        marks = ", ".join("?" * len(columns))
        cursor = await db.execute(
            "SELECT name, dflt_value FROM pragma_table_info('attendance_config') "  # noqa: S608
            f"WHERE name IN ({marks})",
            tuple(columns),
        )
    return {row["name"]: row["dflt_value"] for row in await cursor.fetchall()}
