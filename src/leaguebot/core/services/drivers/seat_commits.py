"""Handing the modules the seats a save committed.

Four saves commit a seat for a driver in a division where they held none: the mid-season
confirmation of placements, `/driver assign` confirmed at once, the confirmed lines of
`/driver assign-bulk`, and `/driver move` into another division. Each hands the bot's
`seats_committed` hook, inside the save, the season, the seats and the queue's clock, so that a
module can set what it holds for a driver seated again (attendance's total for a driver it
sacked). `seats_committed_on` calls the hook and gathers each module's part into the audit entries
the save writes after its own and the lines its change's log line states beneath its own.

The season's approval commits seats too and does not call the hook: nobody has been sacked in a
season not yet approved. `/driver move` within a division commits no seat in a division and does
not call it either.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

import aiosqlite

from leaguebot.core.models.placement import CommittedSeat, SeatsCommittedPart
from leaguebot.framework.models.change import AuditRecord
from leaguebot.framework.utils.hooks import AwaitedHook


async def seats_committed_on(
    seats_committed: AwaitedHook,
    db: aiosqlite.Connection,
    season_id: int,
    seats: Iterable[CommittedSeat],
    *,
    now: datetime,
) -> tuple[tuple[AuditRecord, ...], tuple[str, ...]]:
    """Call *seats_committed* on the save's connection *db* with the season's id, the *seats*
    committed and *now*, the queue's clock, and give what the modules handed back: the audit
    entries of their writes and the lines that state them, each in the order the modules signed
    up. Where *seats* is empty the hook is not called and nothing is given."""
    committed = tuple(seats)
    if not committed:
        return (), ()
    parts: list[SeatsCommittedPart] = await seats_committed.call(db, season_id, committed, now=now)
    return (
        tuple(audit for part in parts for audit in part.audits),
        tuple(detail for part in parts for detail in part.details),
    )
