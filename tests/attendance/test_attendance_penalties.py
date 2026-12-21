"""Attendance's one read of its three penalties (``attendance/services/settings/penalties.py``).

Every reader that scores with the no-RSVP, absent and no-show penalties reads them here: the
scoring, the warnings' projection, a penalty change's warnings and the previews. Each caller
decides what no configuration means to it, so the read hands back the stored triple or None,
and, for the previews alone, the schema's own column defaults in place of None.
"""
from __future__ import annotations

import os

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations

_UNBUILT = "#840: the penalties are not yet read through one function"


async def _league(tmp_path, stored: tuple[int, int, int] | None) -> str:
    """A migrated database whose attendance configuration holds the no-RSVP, absent and no-show
    penalties *stored*, the module on, or no configuration at all where *stored* is None."""
    db_path = os.path.join(str(tmp_path), "penalties.db")
    await run_migrations(db_path)
    if stored is not None:
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO attendance_config "
                "(id, module_enabled, no_rsvp_penalty, absent_penalty, no_show_penalty) "
                "VALUES (1, 1, ?, ?, ?)",
                stored,
            )
            await db.commit()
    return db_path


@pytest.mark.xfail(strict=True, reason=_UNBUILT)
@pytest.mark.parametrize(
    "stored, read",
    [
        pytest.param((2, 3, 4), (2, 3, 4), id="stored"),
        pytest.param((0, 0, 3), (0, 0, 3), id="noughts-stored"),
        pytest.param(None, None, id="none-stored"),
    ],
)
async def test_the_penalties_are_read_as_stored_or_as_none(tmp_path, stored, read):
    """A league whose no-RSVP, absent and no-show penalties are stored as 2, 3 and 4 has them
    read as (2, 3, 4); one storing 0, 0 and 3 has them read as (0, 0, 3), a nought read as a
    nought and not as nothing stored; a league holding no attendance configuration has None read,
    for each caller to decide what that means."""
    from leaguebot.attendance.services.settings.penalties import stored_penalties_on

    db_path = await _league(tmp_path, stored)

    async with get_connection(db_path) as db:
        assert await stored_penalties_on(db) == read


@pytest.mark.xfail(strict=True, reason=_UNBUILT)
@pytest.mark.parametrize(
    "stored, read",
    [
        pytest.param(None, (1, 1, 1), id="none-stored-reads-the-defaults"),
        pytest.param((2, 3, 4), (2, 3, 4), id="stored-reads-as-stored"),
    ],
)
async def test_the_penalties_fall_back_to_the_schema_s_defaults(tmp_path, stored, read):
    """With no attendance configuration stored, the penalties read for a preview are the
    schema's own column defaults, 1, 1 and 1, and the read writes no configuration; with 2, 3
    and 4 stored they are read as stored. The schema's defaults themselves read 1, 1 and 1
    either way, whatever the league stores."""
    from leaguebot.attendance.services.settings.penalties import (
        default_penalties_on,
        penalties_on,
    )

    db_path = await _league(tmp_path, stored)

    async with get_connection(db_path) as db:
        assert await penalties_on(db) == read
        assert await default_penalties_on(db) == (1, 1, 1)
        rows = (await (await db.execute("SELECT COUNT(*) FROM attendance_config")).fetchone())[0]
    assert rows == (0 if stored is None else 1)
