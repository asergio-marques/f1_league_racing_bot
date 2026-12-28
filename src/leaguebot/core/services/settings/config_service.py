"""ConfigService — the league's bot configuration, and the claim on its server.

**The table holds one row, and the claim is a column of it.** `server_id` is the league's server,
and NULL while the bot serves none. `/bot pack` clears it with the four settings and leaves the row,
because the row also carries what belongs to the league rather than the server — test mode and two
module flags — and those travel with it. Deleting the row would lose them. So "configured" means
"the row holds a server", never "a row exists", and every read here says so.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.server_config import ServerConfig
from leaguebot.core.utils.channel_guard import is_league_admin, is_league_manager
from leaguebot.framework.models.league_settings import SettingsRow

log = logging.getLogger(__name__)


#: Frees the claim: the server and the four settings, leaving the row. Shared with
#: `pack_service`, which runs it inside its own transaction.
RELEASE_CLAIM_SQL = (
    "UPDATE server_configs SET server_id = NULL, manager_role_id = NULL, "
    "interaction_channel_id = NULL, log_channel_id = NULL, league_admin_role_id = NULL"
)


async def league_server_id_on(db: aiosqlite.Connection) -> int | None:
    """The league's server, the one the configuration row holds, or None while none is claimed,
    read on *db*: `ConfigService.get_league_server_id_on` for a module reading core's tables only
    through core's code [ARC-DAT-009] that has the connection of its own save and no service. It
    writes nothing and commits nothing."""
    cursor = await db.execute(
        "SELECT server_id FROM server_configs WHERE server_id IS NOT NULL LIMIT 1"
    )
    row = await cursor.fetchone()
    return None if row is None else int(row["server_id"])


#: The four roles a league sets for itself, by column, as a refusal names each.
LEAGUE_ROLE_NAMES: dict[str, str] = {
    "league_admin_role_id": "the league admin role",
    "manager_role_id": "the manager role",
    "base_role_id": "the base role",
    "driver_role_id": "the driver role",
}


async def league_role_held_on(
    db: aiosqlite.Connection, role_id: int, columns: Iterable[str] = tuple(LEAGUE_ROLE_NAMES)
) -> str | None:
    """Which of the league's own roles, of those in *columns*, *role_id* already is, read on *db*
    and named as a refusal names it ("the base role"), or None where it is none of them. One that
    is both the league admin role and the manager role, as it may be, is named as both.

    The league admin and manager roles say who governs the bot, and the bot itself grants the
    driver role and a team's, so one role serving on both sides would make a league admin of a
    driver the bot approves or places. Every command that sets one of these roles, or a team's,
    asks here, naming in *columns* those its own role must be kept apart from. It writes nothing
    and commits nothing."""
    cursor = await db.execute(
        "SELECT league_admin_role_id, manager_role_id, base_role_id, driver_role_id "
        "FROM server_configs WHERE server_id IS NOT NULL"
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    held = [LEAGUE_ROLE_NAMES[column] for column in columns if row[column] == role_id]
    return " and ".join(held) if held else None


class ConfigService:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def get_server_config(self) -> ServerConfig | None:
        """Return the league's ServerConfig, or None while no server is claimed."""
        async with get_connection(self._db_path) as db:
            return await self.get_server_config_on(db)

    async def get_server_config_on(self, db: aiosqlite.Connection) -> ServerConfig | None:
        """`get_server_config` on *db*: the league's configuration as that connection sees it, or
        None while no server is claimed.

        For a module's save that needs the league's roles and channels (results' opening of a
        submission reads them to name the channel's visibility) on the connection it writes with.
        It writes nothing and commits nothing.
        """
        cursor = await db.execute(
            "SELECT server_id, manager_role_id, interaction_channel_id, "
            "       log_channel_id, league_admin_role_id, test_mode_active, "
            "       base_role_id, driver_role_id, hub_channel_id, hub_message_id "
            "FROM server_configs WHERE server_id IS NOT NULL",
        )
        row = await cursor.fetchone()

        if row is None:
            return None
        return ServerConfig(
            server_id=row["server_id"],
            manager_role_id=row["manager_role_id"],
            interaction_channel_id=row["interaction_channel_id"],
            log_channel_id=row["log_channel_id"],
            league_admin_role_id=row["league_admin_role_id"],
            test_mode_active=bool(row["test_mode_active"]),
            base_role_id=row["base_role_id"],
            driver_role_id=row["driver_role_id"],
            hub_channel_id=row["hub_channel_id"],
            hub_message_id=row["hub_message_id"],
        )

    async def league_role_held(self, role_id: int, columns: Iterable[str]) -> str | None:
        """`league_role_held_on`, on a connection of its own."""
        async with get_connection(self._db_path) as db:
            return await league_role_held_on(db, role_id, columns)

    async def get_league_server_id(self) -> int | None:
        """The league's server: the one that holds the configuration row, or None.

        `/bot init` claims it and `/bot pack` frees it; see `leaguebot.framework.utils.league_server`, which asks
        this before every command.
        """
        async with get_connection(self._db_path) as db:
            return await self.get_league_server_id_on(db)

    async def get_league_server_id_on(self, db: aiosqlite.Connection) -> int | None:
        """`get_league_server_id` on *db*, for a save that must see its own writes: `/bot init`'s
        save asks it, after its claim is refused, who holds the league."""
        return await league_server_id_on(db)

    def is_league_admin(self, config: SettingsRow | None, member: discord.Member) -> bool:
        """Whether *member* holds the league admin tier, which the framework's change queue asks of
        a Discard through `AuthorityTiers`. The rule is `channel_guard`'s, which this hands over."""
        return is_league_admin(config, member)

    def is_league_manager(self, config: SettingsRow | None, member: discord.Member) -> bool:
        """Whether *member* holds the league manager tier (the league admin's carries it), which
        the framework's change queue asks of a Retry through `AuthorityTiers`. The rule is
        `channel_guard`'s, which this hands over."""
        return is_league_manager(config, member)

    async def claim_on(self, db: aiosqlite.Connection, cfg: ServerConfig) -> bool:
        """Claim the league's server for *cfg* on *db*, committing nothing. Returns whether it did.

        `/bot init`'s save (`core/services/settings/bot_init_change.py`) calls this on the connection its
        change writes the four settings and the audit entry with, so the claim, the settings and
        the audit entry are one save: a fault in any of them leaves the claim untaken.

        Claim-only, and deliberately so: every later change to a setting goes through the setters
        below, which write a single column each. Writing neither `test_mode_active` nor the
        module flags here means a claim can never carry a stale value of either over what the
        row already held.

        **It is also the claim.** One bot serves one league, and the league's
        server is the `server_id` of the one row this table holds. A fresh bot has no row,
        and the insert writes one only while none exists; a packed bot has a row whose
        `server_id` is NULL, and the update writes only while it still is. Only the four settings
        are written there — test mode and the module flags are the league's and came with it. Either
        way the condition is part of the statement, not a read before it, so two servers racing to
        `/bot init` cannot both win.
        """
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

    #: The four settings `/bot init` establishes and the four commands beside it repair, the
    #: league's two roles, which `/bot base-role` and `/bot driver-role` set, and the hub's
    #: channel and the panel posted there.
    #: Named here rather than interpolated from the caller so that no command can reach a
    #: column of its own choosing.
    _SETTABLE_COLUMNS = {
        "manager_role_id",
        "interaction_channel_id",
        "log_channel_id",
        "league_admin_role_id",
        "base_role_id",
        "driver_role_id",
        "hub_channel_id",
        "hub_message_id",
    }

    async def set_core_setting_on(
        self, db: aiosqlite.Connection, column: str, value: int | None
    ) -> bool:
        """Write one core-config column on *db*, committing nothing: a setting's own save.

        One column at a time is the point: test mode, the module flags, the league's two
        roles and the other settings are each written by their own command, and a whole-row
        save from any of them would carry stale values over the others. Writing on the
        connection a change's save is handed means the value and its audit entry go in the
        one save `setting_change` makes of them.

        Returns False where no server is claimed, a packed row included: its settings
        belong to the next server's `/bot init`.
        """
        if column not in self._SETTABLE_COLUMNS:
            raise ValueError(f"{column!r} is not a core setting")

        cursor = await db.execute(
            f"UPDATE server_configs SET {column} = ? WHERE server_id IS NOT NULL",
            (value,),
        )
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Validation helpers (require a live guild object)
    # ------------------------------------------------------------------

    @staticmethod
    def validate_role(guild: discord.Guild, role_id: int) -> discord.Role:
        """Return the Role object; raise ValueError if not found."""
        role = guild.get_role(role_id)
        if role is None:
            raise ValueError(f"Role id={role_id} not found in guild {guild.id}")
        return role

    @staticmethod
    def validate_channel(guild: discord.Guild, channel_id: int) -> discord.TextChannel:
        """Return the TextChannel; raise ValueError if not found or wrong type."""
        channel = guild.get_channel(channel_id)
        if channel is None or not isinstance(channel, discord.TextChannel):
            raise ValueError(
                f"Text channel id={channel_id} not found in guild {guild.id}"
            )
        return channel
