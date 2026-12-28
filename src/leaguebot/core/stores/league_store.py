"""Every write to the league's one row of settings (`server_configs`): the server that holds the league, core's
settings, the hub's panel and test mode. A module's own flag on the row is that module's store's.
"""
from __future__ import annotations

import aiosqlite

from leaguebot.core.models.server_config import ServerConfig

#: The four settings `/bot init` establishes and the four commands beside it repair, the
#: league's two roles, which `/bot base-role` and `/bot driver-role` set, and the hub's
#: channel and the panel posted there.
#: Named here rather than interpolated from the caller so that no command can reach a
#: column of its own choosing.
SETTABLE_COLUMNS = frozenset({
    "manager_role_id",
    "interaction_channel_id",
    "log_channel_id",
    "league_admin_role_id",
    "base_role_id",
    "driver_role_id",
    "hub_channel_id",
    "hub_message_id",
})


async def claim(db: aiosqlite.Connection, cfg: ServerConfig) -> bool:
    """Claim the league for the server of *cfg*, with its four settings; whether it did.

    A fresh bot has no row, and the insert writes one only while none exists; a packed bot has a row whose
    `server_id` is NULL, and the update writes only while it still is. Either way the condition is part of the
    statement, not a read before it, so two servers racing to `/bot init` cannot both win. Neither the module
    flags nor, on a row already there, test mode is written: they are the league's, and came with it."""
    cursor = await db.execute(
        """
        UPDATE server_configs
        SET server_id = ?, manager_role_id = ?, interaction_channel_id = ?,
            log_channel_id = ?, league_admin_role_id = ?
        WHERE server_id IS NULL
        """,
        (
            cfg.server_id,
            cfg.manager_role_id,
            cfg.interaction_channel_id,
            cfg.log_channel_id,
            cfg.league_admin_role_id,
        ),
    )
    if cursor.rowcount > 0:
        return True
    cursor = await db.execute(
        """
        INSERT INTO server_configs
            (server_id, manager_role_id, interaction_channel_id,
             log_channel_id, league_admin_role_id, test_mode_active)
        SELECT ?, ?, ?, ?, ?, ?
        WHERE NOT EXISTS (SELECT 1 FROM server_configs)
        """,
        (
            cfg.server_id,
            cfg.manager_role_id,
            cfg.interaction_channel_id,
            cfg.log_channel_id,
            cfg.league_admin_role_id,
            int(cfg.test_mode_active),
        ),
    )
    return cursor.rowcount > 0


async def release_claim(db: aiosqlite.Connection) -> None:
    """Free the claim: the server and the four settings, leaving the row."""
    await db.execute(
        "UPDATE server_configs SET server_id = NULL, manager_role_id = NULL, "
        "interaction_channel_id = NULL, log_channel_id = NULL, league_admin_role_id = NULL"
    )


async def set_setting(db: aiosqlite.Connection, column: str, value: int | None) -> bool:
    """Write one of core's settings; whether there was a claimed server to write it for."""
    if column not in SETTABLE_COLUMNS:
        raise ValueError(f"{column!r} is not a core setting")
    cursor = await db.execute(
        f"UPDATE server_configs SET {column} = ? WHERE server_id IS NOT NULL",
        (value,),
    )
    return cursor.rowcount > 0


async def set_hub_message(db: aiosqlite.Connection, message_id: int) -> None:
    """Record the message of the hub's panel."""
    await db.execute(
        "UPDATE server_configs SET hub_message_id = ? WHERE server_id IS NOT NULL", (message_id,)
    )


async def turn_test_mode_on(db: aiosqlite.Connection) -> None:
    """Switch test mode on."""
    await db.execute("UPDATE server_configs SET test_mode_active = 1")


async def turn_test_mode_off(db: aiosqlite.Connection) -> None:
    """Switch test mode off, a league not in it left as it is."""
    await db.execute("UPDATE server_configs SET test_mode_active = 0 WHERE test_mode_active")


async def clear_roles(db: aiosqlite.Connection) -> None:
    """Clear the league's two roles, which belong to the server the bot leaves."""
    await db.execute("UPDATE server_configs SET base_role_id = NULL, driver_role_id = NULL")


async def clear_hub(db: aiosqlite.Connection) -> None:
    """Clear the hub's channel and its panel's message."""
    await db.execute("UPDATE server_configs SET hub_channel_id = NULL, hub_message_id = NULL")
