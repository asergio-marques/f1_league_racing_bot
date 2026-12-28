"""Every write to `driver_portraits`, the register of the portraits the bot obtained.

A portrait with no row here is the league's own, which the bot never overwrites or removes; when each
write is made around its file, and why, is `driver_portrait_service`'s to say.
"""
from __future__ import annotations

import aiosqlite


async def record_portrait(db: aiosqlite.Connection, user_id: str, key: str) -> None:
    """Record the portrait of the account *user_id* as the bot's, under *key*, in place of any key it had."""
    await db.execute(
        "INSERT INTO driver_portraits (discord_user_id, avatar_key) "
        "VALUES (?, ?) "
        "ON CONFLICT(discord_user_id) DO UPDATE SET avatar_key = excluded.avatar_key",
        (user_id, key),
    )


async def forget_portrait(db: aiosqlite.Connection, user_id: str) -> None:
    """Let go of the portrait of the account *user_id*: the bot holds none of theirs any longer."""
    await db.execute("DELETE FROM driver_portraits WHERE discord_user_id = ?", (user_id,))
