"""The record of the posts on the shared part, as the rest of the bot asks of it."""
from __future__ import annotations

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.stores import post_store, step_store


async def held_messages(db_path: str) -> frozenset[int]:
    """The ids of every message of every post on the shared part, in any season and any state: the
    messages the test-mode purge must leave (it asks each part through `held_messages_read`)."""
    async with get_connection(db_path) as db:
        return await post_store.message_ids(db)


async def clear_records(db: aiosqlite.Connection) -> None:
    """Forget, on *db*, every post and every moment reached, for a caller that clears the league's
    records while no job is held. Written on the caller's connection and transaction."""
    await post_store.clear(db)
    await step_store.clear(db)
