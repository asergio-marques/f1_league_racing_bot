"""Withdrawing a round's forecast phases on the save a change hands weather.

`/round amend` is a change on the change queue, and its one save writes the amended round and
everything the amendment withdraws. What it withdraws for weather is weather's own: each
withdrawn phase's flag, its results, and the session data it drew. Weather writes it, through
`weather_draw_store` and on the connection the save hands it, and commits nothing, so it outlasts
nothing the save does not.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.services.posting.wake_up import fall_due_again
from leaguebot.weather.stores import weather_draw_store
from leaguebot.weather.services.draw_step import PHASES, phase_subject
from leaguebot.weather.services.round_phases import phases_drawn_on
from leaguebot.weather.services.withdrawn_notice_post import withdraw_on


async def withdraw_phases_on(
    db: aiosqlite.Connection, round_id: int, phases: Iterable[int]
) -> None:
    """Mark each of *phases* of the round not performed on *db*, committing nothing.

    Only the phases given are touched, and a phase that still stands keeps its flag, which is
    what lets the rules refuse a later track change on the strength of a forecast that is
    genuinely still posted. A Phase 2 that stands keeps the slot types it chose even where Phase 3
    is drawn again (`withdraw_draw`).
    """
    for phase in sorted(set(phases)):
        await weather_draw_store.withdraw_draw(db, round_id, phase)


async def round_amended_on(
    db: aiosqlite.Connection,
    round_id: int,
    *,
    withdrawn: Sequence[int],
    changed: Sequence[Sequence[Any]],
    now: datetime,
    **_context: Any,
) -> dict[str, Any]:
    """Weather's part of the amendment's save: withdraw the *withdrawn* phases of the round on
    *db*, committing nothing. Subscribed to core's `round_amended`.

    The marks of the round's draws are forgotten too, so that a phase whose moment has passed and
    has no draw is drawn again, and one whose moment is ahead falls due at it. The notice that the
    forecasts no longer stand is recorded as owed here too (`withdraw_on`), from what the
    amendment *changed*, at *now*.

    Reads the round's flags for each phase before the withdrawal clears them. Hands back what the
    amendment's arming reads of it, kept with the save: the phases withdrawn and those of them
    that were posted.
    """
    drawn = (await phases_drawn_on(db, [round_id]))[round_id]
    await withdraw_phases_on(db, round_id, withdrawn)
    await fall_due_again(db, [phase_subject(round_id, phase) for phase in PHASES])
    posted = [n for n in withdrawn if drawn[n]]
    await withdraw_on(db, round_id, withdrew=bool(posted), changed=changed, at=now)
    return {"withdrawn": list(withdrawn), "posted": posted}
