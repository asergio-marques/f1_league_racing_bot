"""What the image module keeps of a season: whether it accepted a driver's nationality.

The nationality switch (`/images config nationality-toggle`) is fixed for a season from the
confirmation of its configuration to its end, and every season records what it was, so that what
was stated for one season cannot be changed afterwards. The record is the season's history, in
`image_season_config`; nothing reads it yet. The graphics read the switch itself, which equals the
season's record from the confirmation on, as the lock holds it still.

Both functions are subscribers to hooks core declares, handed the connection of the save that
calls them and committing nothing, so that the record stands or falls with that save
[ARC-MOD-006, ARC-DAT-005].
"""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from leaguebot.image.services.config.image_config_service import nationality_accepted, read_config_on
from leaguebot.image.stores import image_config_store

if TYPE_CHECKING:
    import aiosqlite


async def configuration_confirmed_on(
    db: aiosqlite.Connection, season_id: int, now: datetime
) -> None:
    """Keep whether *season_id* accepts a nationality, on *db*, committing nothing: the switch as
    it stands, stamped *now*; on where the league holds no image configuration
    (`nationality_accepted` holds that default).

    Core hands it the season's id and the queue's clock as the season's configuration is
    confirmed, in the confirmation's own save. It keeps the record whatever the image module's
    switch and whatever the signup module's: core calls every subscriber, each checking its own
    module's switch, and the nationality switch governs a league whose image module is off, so
    this one checks none. Called again for the season it replaces the record, never duplicating it.
    """
    config = await read_config_on(db)
    await image_config_store.keep_season(
        db, season_id, nationality_accepted=nationality_accepted(config), now=now
    )


async def season_deleted_on(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete the image module's record of *season_id* on *db*, committing nothing.

    Core hands it the season id as it deletes the season, in the delete's own save, so that the
    record goes with the season or not at all [ARC-DAT-019].
    """
    await image_config_store.delete_season(db, season_id)
