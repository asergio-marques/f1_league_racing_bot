"""The league's standings setting (#721): how many rounds' standings a channel keeps.

`standings_kept_on` reads it and `set_standings_kept_on` writes it, on a connection already open.
It is one setting for the league, not a season's, kept when results is switched off. A league
that never chose keeps every round's standings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from leaguebot.framework.models.change import AuditRecord
from leaguebot.framework.services.queue.setting_change import Saved
from leaguebot.results.models.standings_kept import StandingsKept

if TYPE_CHECKING:
    import aiosqlite


async def standings_kept_on(db: "aiosqlite.Connection") -> StandingsKept:
    """What the league's standings channels keep, read on *db*; no row reads as every round."""
    cursor = await db.execute("SELECT standings_kept FROM results_module_config WHERE id = 1")
    row = await cursor.fetchone()
    if row is None or row[0] is None:
        return StandingsKept.EVERY_ROUND
    return StandingsKept(row[0])


async def set_standings_kept_on(db: "aiosqlite.Connection", kept: StandingsKept) -> Saved:
    """Set what the standings channels keep, on *db*, committing nothing.

    A value already held writes nothing and comes back unchanged. Otherwise the row is upserted
    (it is made, results off, if there is none) and one `STANDINGS_KEPT_SET` entry records the
    value from its old to its new. The new value is in the result as `kept`.
    """
    current = await standings_kept_on(db)
    if current is kept:
        return Saved(changed=False, result={"kept": kept.value})
    await db.execute(
        """
        INSERT INTO results_module_config (id, standings_kept) VALUES (1, ?)
        ON CONFLICT (id) DO UPDATE SET standings_kept = excluded.standings_kept
        """,
        (kept.value,),
    )
    return Saved(
        changed=True,
        audits=(
            AuditRecord(
                "STANDINGS_KEPT_SET",
                {"standings_kept": current.value},
                {"standings_kept": kept.value},
            ),
        ),
        result={"kept": kept.value},
    )
