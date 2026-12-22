"""Attendance's one read of its three penalties: no-RSVP, absent and no-show.

Every reader that scores with them reads them here: `distribute_attendance_points`, the warnings'
projection (`sanction_warnings.projected_totals_on`), a penalty change's warnings
(`penalty_recalculation.penalty_change_warnings`) and the previews (`hooks.preview_sources`). Each
caller decides what no configuration means to it, so the read gives it the choice:

- `stored_penalties_on` gives the stored triple, or None where attendance holds no configuration,
  which the scoring takes as a league to score nothing, the projection as one to project nothing
  and the penalty change as one to warn of nothing.
- `penalties_on` gives the stored triple or, where none is stored, the schema's own column defaults
  (`default_penalties_on`, by `config_defaults_on`), as the previews need them, writing nothing.

**Why one read** (pinned by the tests of `test_attendance_penalties.py` and the three callers'
no-configuration cases): the four readers each held their own SELECT and their own `or 0`, and a
column added or a rule for a stored NULL would have reached some and not the others. Imports only
`aiosqlite` and `config_defaults`, so the scoring can read through it without a cycle.
"""

from __future__ import annotations

import aiosqlite

from leaguebot.attendance.services.settings.config_defaults import config_defaults_on

#: The three penalty columns, in the order a triple holds them.
PENALTY_COLUMNS = ("no_rsvp_penalty", "absent_penalty", "no_show_penalty")


async def stored_penalties_on(db: aiosqlite.Connection) -> tuple[int, int, int] | None:
    """The (no-RSVP, absent, no-show) penalties as stored, a stored NULL read as nought, or None
    where attendance holds no configuration. Reads only."""
    row = await (await db.execute(f"SELECT {', '.join(PENALTY_COLUMNS)} FROM attendance_config")).fetchone()  # noqa: S608
    if row is None:
        return None
    return (
        int(row["no_rsvp_penalty"] or 0),
        int(row["absent_penalty"] or 0),
        int(row["no_show_penalty"] or 0),
    )


async def default_penalties_on(db: aiosqlite.Connection) -> tuple[int, int, int]:
    """The (no-RSVP, absent, no-show) penalties the schema's column defaults give, whatever the
    league stores. Reads only."""
    defaults = await config_defaults_on(db, PENALTY_COLUMNS)
    return (
        int(defaults["no_rsvp_penalty"]),
        int(defaults["absent_penalty"]),
        int(defaults["no_show_penalty"]),
    )


async def penalties_on(db: aiosqlite.Connection) -> tuple[int, int, int]:
    """The penalties as stored, or the schema's defaults where attendance holds no configuration,
    writing nothing."""
    stored = await stored_penalties_on(db)
    return stored if stored is not None else await default_penalties_on(db)
