"""SignupModuleService — CRUD for signup module tables."""
from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.signup.models.switch import SWITCH_KEY
from leaguebot.framework.db.database import get_connection, inserted_id
from leaguebot.framework.models.change import PlannedStep
from leaguebot.core.models.driver_names import SignupName, SignupNames
from leaguebot.core.models.driver_profile import DriverState
from leaguebot.core.services.drivers.driver_names import (
    read_nationality_collected,
    resolve_driver_name,
)
from leaguebot.core.services.drivers.driver_service import (
    accounts_of_profile,
    driver_names_for_profiles,
    drivers_in_states,
    set_nationality_on,
)
from leaguebot.core.services.upkeep.pack_service import CLEARED_SIGNUP_CHANNEL_ID, CLEARED_WIZARDS
from leaguebot.core.services.seasons.review_sections import Review, ReviewSection
from leaguebot.core.services.settings.channel_registry_service import find_channel_use
from leaguebot.core.services.seasons.season_lifecycle_service import (
    UNSETTLED_STATES,
    live_season_stage_on,
)
from leaguebot.signup.models.signup_module import (
    AvailabilitySlot,
    ConfigSnapshot,
    ReviewPanelRecord,
    SignupModuleConfig,
    SignupModuleSettings,
    SignupRecord,
    SignupWizardRecord,
    WizardState,
)

if TYPE_CHECKING:
    from leaguebot.core.models.server_config import ServerConfig
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.framework.utils.hooks import AwaitedHook
    from leaguebot.framework.services.switches.module_service import ModuleService

log = logging.getLogger(__name__)

#: The names of the jobs signup plans for a held signup channel as its driver's account changes:
#: the channel's deletion timer and permissions moved to the new account, or the replaced
#: account's channel deleted where the new account holds one of its own.
MOVE_HELD_CHANNEL = "move_held_channel"
DELETE_REPLACED_CHANNEL = "delete_replaced_channel"

#: The order "the driver's signup" is chosen in: the latest season first, and within a season
#: an approved signup before any other, then the latest. A seated driver's approved signup
#: therefore outranks a later one the league rejected on another of their accounts. A driver
#: cannot sign up again while approved, so within one account the rule changes nothing.
SIGNUP_PRECEDENCE_SQL = "season_id DESC, approved DESC, id DESC"


def _fmt_ms(total_ms: int) -> str:
    """Format milliseconds as M:ss.mmm (e.g. 83456 → '1:23.456')."""
    minutes, remainder = divmod(total_ms, 60_000)
    seconds, ms = divmod(remainder, 1000)
    return f"{minutes}:{seconds:02d}.{ms:03d}"


def _listing_order(pair: tuple[dict[str, Any], aiosqlite.Row | None]) -> tuple[Any, ...]:
    """The order the unassigned listings keep: Unassigned drivers first, then by total lap time
    with none last, then by the moment their signup was sent in, which a correction never moves,
    then by the signup's id; a driver holding no signup sorts as a null does (first, where a null
    sorts first)."""
    driver, signup = pair
    total = None if signup is None else signup["total_lap_ms"]
    created = None if signup is None else signup["created_at"]
    record_id = None if signup is None else signup["id"]
    return (
        driver["current_state"] != "UNASSIGNED",
        total is None, total or 0,
        created is not None, created or "",
        record_id is not None, record_id or 0,
    )


def _league_roles(
    guild: discord.Guild, league: "ServerConfig | None"
) -> tuple[discord.Role | None, discord.Role | None, discord.Role | None]:
    """The league's manager role, league admin role and base role as the server holds them,
    each None where the league has set none or the role is gone. *league* is None where the
    server is not configured, and the roles are then not read."""
    manager_role = guild.get_role(league.manager_role_id) if league else None
    admin_role = (
        guild.get_role(league.league_admin_role_id)
        if league and league.league_admin_role_id
        else None
    )
    base_role = (
        guild.get_role(league.base_role_id) if league and league.base_role_id else None
    )
    return manager_role, admin_role, base_role


def signup_channel_overwrites(
    guild: discord.Guild, league: "ServerConfig | None", *, mention: bool = False
) -> dict[discord.Role | discord.Member | discord.Object, discord.PermissionOverwrite]:
    """Who may see the signup channel, as `/signup channel` sets it.

    Nobody but the bot, the league's base role (which may read and use commands but not write)
    and its manager role and league admin role (which may read and write). A league admin
    holds the league manager tier within their own, so a channel opened to one tier and not the
    other would show them a signup they may action and no way to read it (issue #116): the admin
    role gets the manager role's sight, skipped where the league has set none. The base role
    is the league's, not this module's (issue #276). *league* is None where the server is not
    configured, and the roles are then not read.

    **The bot keeps Mention @everyone, @here and All Roles where it holds it** (*mention*, read by
    the caller on the channel before its overwrites are replaced): a league may grant it on the
    signup channel alone, as the way to let the bot ping a base role nobody may mention, and
    replacing the channel's overwrites would otherwise take the grant away after the check that
    asked for it passed, leaving `/signup open` to refuse. It is never granted where the bot did
    not hold it, so the bot takes no power the league did not give it.
    """
    manager_role, admin_role, base_role = _league_roles(guild, league)
    overwrites: dict[discord.Role | discord.Member | discord.Object, discord.PermissionOverwrite] = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, mention_everyone=True if mention else None
        ),
    }
    if base_role:
        overwrites[base_role] = discord.PermissionOverwrite(
            view_channel=True, send_messages=False, use_application_commands=True
        )
    for role in (manager_role, admin_role):
        if role is not None:
            overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
    return overwrites


def signup_channel_narrowed(
    guild: discord.Guild, league: "ServerConfig | None"
) -> dict[discord.Role, discord.PermissionOverwrite]:
    """What switching the module off sets on the signup channel, from the same role reads as
    `signup_channel_overwrites`: each of the manager role and the league admin role, where the
    league has set it and it is on the server, is allowed View Channel and Use Application
    Commands, and **has Send Messages taken off** (unset, not denied; a `PermissionOverwrite`
    cannot say "unset" in a value, so the job that applies these (`narrow_overwrites`) unsets it
    on top of what the role holds). @everyone's deny, the bot's own
    view and the base role's overwrite are left as they stand (issue #800): the channel stays
    hidden as it was, and the bot keeps its view so that switching the module on again can set
    the rest. *league* is None where the server is not configured, and nothing is then set.
    """
    manager_role, admin_role, _base_role = _league_roles(guild, league)
    return {
        role: discord.PermissionOverwrite(view_channel=True, use_application_commands=True)
        for role in (manager_role, admin_role)
        if role is not None
    }


class SignupModuleService:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    # ── Config ────────────────────────────────────────────────────────

    async def get_config(self) -> SignupModuleConfig | None:
        async with get_connection(self._db_path) as db:
            return await config_on(db)

    async def drivers_mid_signup(
        self, states: Iterable[DriverState]
    ) -> list[tuple[str, DriverState, int | None]]:
        """Each driver whose state is one of *states*, oldest profile first, as their account, their
        state and their signup channel.

        A driver with no wizard record, or one whose channel was never made, has no channel (None).
        `/signup close` lists them for its confirmation, so a manager can follow the link and
        nudge someone to finish before closing.
        """
        wanted = tuple(state.value for state in states)
        if not wanted:
            return []
        async with get_connection(self._db_path) as db:
            drivers = await drivers_in_states(db, wanted)
            channels = {}
            for driver in drivers:
                cursor = await db.execute(
                    "SELECT signup_channel_id FROM signup_wizard_records WHERE discord_user_id = ?",
                    (driver["discord_user_id"],),
                )
                wizard = await cursor.fetchone()
                channels[driver["discord_user_id"]] = None if wizard is None else wizard["signup_channel_id"]
        return [
            (
                driver["discord_user_id"],
                DriverState(driver["current_state"]),
                channels[driver["discord_user_id"]],
            )
            for driver in drivers
        ]

    async def driver_signups(
        self, profile_ids: Iterable[int], season_id: int | None = None
    ) -> dict[int, aiosqlite.Row]:
        """The signup that is each driver's, keyed by their profile id, as `driver_signup_on`
        chooses it across the accounts core holds for them. A driver with none is absent.

        Where *season_id* is named, the driver's signup to that season is the one that stands for
        them, and where they made none to it, their latest of all: a signup is kept, never
        overwritten, so a driver who has signed up in several seasons is named by what they gave
        for the season asked about.
        """
        found: dict[int, aiosqlite.Row] = {}
        async with get_connection(self._db_path) as db:
            for profile_id in profile_ids:
                accounts = await accounts_of_profile(db, profile_id)
                row = None
                if season_id is not None:
                    row = await driver_signup_on(db, accounts, season_id=season_id)
                if row is None:
                    row = await driver_signup_on(db, accounts)
                if row is not None:
                    found[profile_id] = row
        return found

    async def live_season_signup(self, profile_id: int) -> aiosqlite.Row | None:
        """The signup that is the driver's for the live season, as `driver_signup_on` chooses it
        across the accounts core holds for them, or None where they have none for it. Where no
        season is live, their signups of every season are considered."""
        async with get_connection(self._db_path) as db:
            live = await live_season_stage_on(db)
            return await driver_signup_on(
                db, await accounts_of_profile(db, profile_id),
                season_id=None if live is None else live[0],
            )

    async def _unsettled_drivers(self) -> list[tuple[dict[str, Any], aiosqlite.Row | None]]:
        """Every driver whose signup is unsettled (core's `UNSETTLED_STATES`), each beside their
        signup, in the order the listings keep (`_listing_order`)."""
        async with get_connection(self._db_path) as db:
            drivers = await drivers_in_states(db, UNSETTLED_STATES)
            paired = [
                (driver, await driver_signup_on(db, await accounts_of_profile(db, driver["id"])))
                for driver in drivers
            ]
        return sorted(paired, key=_listing_order)

    async def get_unassigned_drivers_seeded(self) -> list[dict]:
        """Return every unsettled signup: Unassigned drivers in seed order, then the rest.

        Unassigned drivers are seeded by total_lap_ms ASC NULLS LAST, then by the moment their
        signup was submitted — not approved, and not last corrected. A driver still awaiting
        approval or correction follows them, holding no seed (``seed`` is None) — they are
        listed because confirming placements waits on them too.

        A driver whose signup holds no name is named as core names one without it
        (`resolve_driver_name`): a fake driver left Unassigned, which holds no signup, by its test
        name, and any other by their account.
        """
        unsettled = await self._unsettled_drivers()
        identities = await driver_names_for_profiles(
            self._db_path, [driver["id"] for driver, _row in unsettled]
        )
        results = []
        for i, (driver, row) in enumerate(unsettled, start=1):
            account, test_name = identities.get(
                driver["id"], (driver["discord_user_id"], None)
            )
            total_ms = None if row is None else row["total_lap_ms"]
            results.append({
                "seed": i if driver["current_state"] == "UNASSIGNED" else None,
                "state": driver["current_state"],
                "discord_user_id": driver["discord_user_id"],
                "server_display_name": (row and row["server_display_name"])
                or resolve_driver_name(discord_user_id=account, test_display_name=test_name),
                "platform": (row and row["platform"]) or "—",
                "availability_slot_ids": json.loads((row and row["availability_slot_ids"]) or "[]"),
                "driver_type": (row and row["driver_type"]) or "—",
                "preferred_teams": json.loads((row and row["preferred_teams"]) or "[]"),
                "preferred_teammate": None if row is None else row["preferred_teammate"],
                "notes": None if row is None else row["notes"],
                "total_lap_ms": total_ms,
                "total_lap_fmt": _fmt_ms(total_ms) if total_ms is not None else "—",
            })
        return results

    async def get_unassigned_drivers_for_export(
        self, slots: list[AvailabilitySlot]
    ) -> list[dict]:
        """Return every unsettled signup, as the seeded listing orders it, enriched for CSV.

        Each row dict contains:
          seed, display_name, discord_user_id, driver_type, total_lap_fmt,
          slot_presence (dict {slot_sequence_id: bool}),
          preferred_team_1, preferred_team_2, preferred_team_3,
          platform, platform_id

        ``slot_presence`` is **keyed** by the display ordinal, because that is the CSV
        column order, but each answer is **matched** on the slot's durable ID. Matching
        on the ordinal is wrong: it is a chronological position
        recomputed on every read, so a slot added or removed since the driver signed up
        would put their X under somebody else's time.

        A driver whose signup holds no name is named as core names one without it
        (`resolve_driver_name`): a fake driver left Unassigned, which holds no signup, by its test
        name, and any other by their account.
        """
        slots_ordered = sorted(slots, key=lambda s: s.slot_sequence_id)
        unsettled = await self._unsettled_drivers()
        identities = await driver_names_for_profiles(
            self._db_path, [driver["id"] for driver, _row in unsettled]
        )
        results = []
        for i, (driver, row) in enumerate(unsettled, start=1):
            account, test_name = identities.get(
                driver["id"], (driver["discord_user_id"], None)
            )
            total_ms = None if row is None else row["total_lap_ms"]
            slot_ids_raw: list[str] = json.loads((row and row["availability_slot_ids"]) or "[]")
            slot_presence = {s.slot_sequence_id: (s.slot_id in slot_ids_raw) for s in slots_ordered}

            preferred_teams_raw: list[str] = json.loads((row and row["preferred_teams"]) or "[]")
            preferred_team_1 = preferred_teams_raw[0] if len(preferred_teams_raw) > 0 else ""
            preferred_team_2 = preferred_teams_raw[1] if len(preferred_teams_raw) > 1 else ""
            preferred_team_3 = preferred_teams_raw[2] if len(preferred_teams_raw) > 2 else ""

            display_name = (
                row and (row["server_display_name"] or row["discord_username"])
            ) or resolve_driver_name(discord_user_id=account, test_display_name=test_name)
            results.append({
                "seed": i if driver["current_state"] == "UNASSIGNED" else None,
                "state": driver["current_state"],
                "display_name": display_name,
                "discord_user_id": driver["discord_user_id"],
                "driver_type": (row and row["driver_type"]) or "",
                "total_lap_fmt": _fmt_ms(total_ms) if total_ms is not None else "",
                "slot_presence": slot_presence,
                "preferred_team_1": preferred_team_1,
                "preferred_team_2": preferred_team_2,
                "preferred_team_3": preferred_team_3,
                "platform": (row and row["platform"]) or "",
                "platform_id": (row and row["platform_id"]) or "",
            })
        return results

    async def switch_off_on(self, db: aiosqlite.Connection, *, now: datetime) -> None:
        """Write the signup module's switch-off on *db*, committing nothing, so that
        `signup_off_change`'s save carries it with the switch-off's audit: the open window's
        record is stamped closed at *now*, the configuration's window state is cleared and the
        module's flag comes down.

        **The configuration is kept**, signup channel included (constitution, Principle X,
        rule 3): so are the time slots and the three question settings, which no key joins to
        it, and the closed notice's message (`signup_closed_message_id`) with its channel, which
        the first opening after the module is switched back on takes down. A channel can be
        deleted or given another job while the module is off, which the switch-on checks
        (`kept_channels`).

        What is cleared is the window's state: the row reads the window closed, with no Sign Up
        button and no close time. The close clears it as a window closes (`set_window_closed_on`),
        but a switch-off whose close job was discarded never ran it, and a kept row left reading
        an open window would bring signup back on with one. The window's record is stamped closed
        with the module's going off, or the next opening would make a second open window, which
        the schema refuses.
        """
        await db.execute(
            "UPDATE signup_module_config "
            "SET signups_open = 0, signup_button_message_id = NULL, "
            "    signup_button_message_ids = NULL, "
            "    signup_button_message_channel_id = NULL, close_at = NULL"
        )
        await db.execute(
            "UPDATE signup_windows SET closed_at = ? WHERE closed_at IS NULL",
            (now.isoformat(),),
        )
        await db.execute("UPDATE server_configs SET signup_module_enabled = 0")

    async def move_base_role_overwrite(
        self,
        modules: "ModuleService",
        guild: discord.Guild,
        old_role_id: int | None,
        new_role: discord.Role,
        *,
        channel_uses_read: "AwaitedHook",
    ) -> None:
        """Carry the signup channel's base-role overwrite from *old_role_id* to *new_role*.

        The base role is the league's (issue #276), but who may see the signup channel is
        this module's: the channel is visible to the base role and to nobody else, so a new
        role without the overwrite would leave members unable to see where they are told to
        sign up. The old role's overwrite goes in the same breath, or it keeps access it is
        no longer entitled to. Re-setting the same role touches only the grant: a "remove
        then add" on one role would briefly revoke it, and outright if the grant failed.

        The overwrite is carried while the module is off as well (issue #800): the switch-off leaves
        the base role's overwrite on the kept channel (`signup_off_change`), so a base role changed
        meanwhile would leave the old role seeing a channel it is no longer entitled to. Nothing is
        done without a signup channel, or where the module is off and another setting now holds
        the kept channel: *modules* says whether the module is on, and while it is off it answers
        for no channel (`channel_uses`), so any use *channel_uses_read* finds on it is another
        setting's, and the channel is that setting's to arrange. While the module is on there is
        no lookup. A refusal from Discord (`discord.HTTPException`) is logged and never raised:
        Discord refuses an overwrite for reasons that have nothing to do with the setting, and the
        role the league chose is still the right one to have stored. The channel is repairable by
        hand.
        """
        module_on = await modules.is_enabled(SWITCH_KEY)
        cfg = await self.get_config()
        if cfg is None or cfg.signup_channel_id is None:
            return
        if not module_on and await find_channel_use(
            self._db_path, cfg.signup_channel_id, channel_uses_read=channel_uses_read
        ) is not None:
            return
        channel = guild.get_channel(cfg.signup_channel_id)
        if channel is None or not isinstance(channel, discord.TextChannel):
            return
        try:
            if old_role_id and old_role_id != new_role.id:
                old_role = guild.get_role(old_role_id)
                if old_role is not None:
                    await channel.set_permissions(old_role, overwrite=None)
            await channel.set_permissions(
                new_role,
                view_channel=True,
                send_messages=False,
                use_application_commands=True,
            )
        except discord.HTTPException:
            log.warning("move_base_role_overwrite: could not update the signup channel", exc_info=True)

    # ── Settings ──────────────────────────────────────────────────────

    async def get_settings(self) -> SignupModuleSettings:
        """Return settings row; if missing, return defaults."""
        async with get_connection(self._db_path) as db:
            return await settings_on(db)

    # ── Availability slots ────────────────────────────────────────────

    async def get_slots(self) -> list[AvailabilitySlot]:
        """Return slots ordered chronologically (Mon→Sun, time asc).

        ``slot_sequence_id`` is the display ordinal, always 1..N in that order, and is
        therefore **recomputed on every call** — it changes whenever the slot list does.
        ``slot_id`` is the durable identity and is what a driver's recorded availability
        is stored against; see ``AvailabilitySlot``.
        """
        async with get_connection(self._db_path) as db:
            return await slots_on(db)

    # ── Window state helpers ──────────────────────────────────────────

    async def get_window_state(self) -> bool:
        """Return True if signups are currently open."""
        async with get_connection(self._db_path) as db:
            return await window_state_on(db)

    async def set_window_open_on(
        self,
        db: aiosqlite.Connection,
        button_message_id: int,
        selected_tracks: list[str],
        *,
        now: datetime,
        channel_id: int | None = None,
        message_ids: Sequence[int] | None = None,
    ) -> None:
        """Open the window, and record it as a window of the server's active season, on the
        caller's connection, committing nothing: the Sign Up button's message is kept with
        *channel_id*, the channel it was posted in, and the previous closed notice, with its
        channel, forgotten (it is taken down by this opening).

        *message_ids* is every part of the information message, in the order posted, the last
        being *button_message_id*; where none is given the message is the button's alone.

        The record is what a signup made through this window is kept against (issue #220):
        the tracks it asked times for, and later its close time. A server with no active
        season records none — `/signup open` refuses there, so only a caller outside that
        command reaches this without one.

        The season's first window keeps the time slots as they stand with the season's copy of its
        configuration (`_keep_slots_on`), since they are fixed from this moment; a later window
        leaves them as the first kept them.
        """
        await db.execute(
            "UPDATE signup_module_config "
            "SET signups_open = 1, signup_button_message_id = ?, selected_tracks_json = ?, "
            "    signup_button_message_channel_id = ?, signup_button_message_ids = ?, "
            "    signup_closed_message_id = NULL, "
            "    signup_closed_message_channel_id = NULL "
            "",
            (
                button_message_id, json.dumps(selected_tracks), channel_id,
                json.dumps([button_message_id] if message_ids is None else list(message_ids)),
            ),
        )
        season_id = await self._live_season_id(db)
        if season_id is not None:
            if not await _season_has_window_on(db, season_id):
                await _keep_slots_on(db, season_id)
            await db.execute(
                "INSERT INTO signup_windows (season_id, selected_tracks_json, opened_at) "
                "VALUES (?, ?, ?)",
                (season_id, json.dumps(selected_tracks), now.isoformat()),
            )

    @staticmethod
    async def _live_season_id(db) -> int | None:
        live = await live_season_stage_on(db)
        return None if live is None else live[0]

    async def live_season_has_opened(self) -> bool:
        """Whether the server's active season has ever opened signups, the window since closed or
        not. False where there is no active season."""
        async with get_connection(self._db_path) as db:
            season_id = await self._live_season_id(db)
            return season_id is not None and await _season_has_window_on(db, season_id)

    async def get_windows(self, season_id: int) -> list[dict]:
        """Every signup window *season_id* opened, oldest first."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT id, season_id, selected_tracks_json, close_at, opened_at, closed_at "
                "FROM signup_windows WHERE season_id = ? ORDER BY id",
                (season_id,),
            )
            rows = await cursor.fetchall()
        return [
            {
                "id": row["id"],
                "season_id": row["season_id"],
                "selected_tracks": json.loads(row["selected_tracks_json"]),
                "close_at": row["close_at"],
                "opened_at": row["opened_at"],
                "closed_at": row["closed_at"],
            }
            for row in rows
        ]

    async def set_window_closed_on(
        self, db: aiosqlite.Connection, *, now: datetime, closed_msg_id: int | None = None,
        closed_channel_id: int | None = None,
    ) -> None:
        """Record the window closed on the caller's connection, committing nothing: the Sign Up
        button's id, with its channel, and the close time are cleared, *closed_msg_id* is kept
        with *closed_channel_id*, the channel it was posted in, so the next opening deletes the
        notice from there, and the open window's record is stamped closed at *now*. The
        configuration is the one record of the notice: a switch-off keeps it, so the next
        opening still finds the notice there."""
        await db.execute(
            "UPDATE signup_module_config "
            "SET signups_open = 0, signup_button_message_id = NULL, "
            "    signup_button_message_ids = NULL, "
            "    signup_button_message_channel_id = NULL, signup_closed_message_id = ?, "
            "    signup_closed_message_channel_id = ?, close_at = NULL "
            "",
            (closed_msg_id, closed_channel_id if closed_msg_id else None),
        )
        # The window record keeps the close time it carried; only its closing is stamped.
        await db.execute(
            "UPDATE signup_windows SET closed_at = ? WHERE closed_at IS NULL",
            (now.isoformat(),),
        )

    async def set_close_at_on(
        self, db: aiosqlite.Connection, close_at_iso: str | None
    ) -> None:
        """Persist (or clear) the auto-close time on the caller's connection, committing nothing."""
        await db.execute(
            "UPDATE signup_module_config SET close_at = ?",
            (close_at_iso,),
        )
        await db.execute(
            "UPDATE signup_windows SET close_at = ? "
            "WHERE closed_at IS NULL",
            (close_at_iso,),
        )

    async def get_season_config(self, season_id: int) -> dict | None:
        """The signup configuration kept with *season_id*, or None: the settings it was confirmed
        with, and the time slots as its signups first opened, none until then."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT time_type, time_image_required, slots_json, "
                "captured_at FROM season_signup_config WHERE season_id = ?",
                (season_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return {
            "time_type": row["time_type"],
            "time_image_required": bool(row["time_image_required"]),
            "slots": json.loads(row["slots_json"]),
            "captured_at": row["captured_at"],
        }

    async def get_selected_tracks(self) -> list[str]:
        """Return the list of selected track IDs for the current signup window."""
        cfg = await self.get_config()
        return cfg.selected_tracks if cfg else []

    # ── SignupRecord CRUD ─────────────────────────────────────────────

    _RECORD_COLUMNS = (
        "id, season_id, window_id, discord_user_id, discord_username, "
        "server_display_name, nationality, platform, platform_id, availability_slot_ids, "
        "driver_type, preferred_teams, preferred_teammate, lap_times_json, notes, "
        "total_lap_ms"
    )

    async def get_record(
        self, discord_user_id: str, season_id: int | None = None
    ) -> SignupRecord | None:
        """The driver's latest signup, in *season_id* where one is named.

        Records are never overwritten (issue #220), so "the" record of a driver is the most
        recent of theirs: the one a review, a correction or an approval acts upon.
        """
        query = (
            f"SELECT {self._RECORD_COLUMNS} FROM signup_records WHERE discord_user_id = ?"
        )
        params: list = [discord_user_id]
        if season_id is not None:
            query += " AND season_id = ?"
            params.append(season_id)
        query += " ORDER BY id DESC LIMIT 1"
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(query, params)
            row = await cursor.fetchone()
        if row is None:
            return None
        return self._row_to_signup_record(row)

    async def get_record_on(
        self, db: aiosqlite.Connection, discord_user_id: str
    ) -> SignupRecord | None:
        """The driver's latest signup, read on the connection handed (a save's)."""
        cursor = await db.execute(
            f"SELECT {self._RECORD_COLUMNS} FROM signup_records WHERE discord_user_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (discord_user_id,),
        )
        row = await cursor.fetchone()
        return None if row is None else self._row_to_signup_record(row)

    async def get_records(self, season_id: int) -> list[SignupRecord]:
        """Every signup kept under *season_id*, oldest first."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                f"SELECT {self._RECORD_COLUMNS} FROM signup_records "
                "WHERE season_id = ? ORDER BY id",
                (season_id,),
            )
            rows = await cursor.fetchall()
        return [self._row_to_signup_record(row) for row in rows]

    async def save_record_on(
        self, db: aiosqlite.Connection, record: SignupRecord, *, now: datetime
    ) -> int:
        """Store *record* on the connection handed, returning its id; commits nothing. *now*
        stamps the moment a new signup was made.

        A record not yet stored (``id`` of -1 or below 1) is inserted as a new signup, under
        the season and window it names or, where it names none, under the server's active
        season and that season's latest window. A stored record is updated in place.
        """
        fields = (
            record.discord_username,
            record.server_display_name,
            record.nationality,
            record.platform,
            record.platform_id,
            json.dumps(record.availability_slot_ids),
            record.driver_type,
            json.dumps(record.preferred_teams),
            record.preferred_teammate,
            json.dumps(record.lap_times),
            record.notes,
        )
        if record.id is not None and record.id > 0:
            await db.execute(
                """
                UPDATE signup_records SET
                    discord_username = ?, server_display_name = ?, nationality = ?,
                    platform = ?, platform_id = ?, availability_slot_ids = ?,
                    driver_type = ?, preferred_teams = ?, preferred_teammate = ?,
                    lap_times_json = ?, notes = ?
                WHERE id = ?
                """,
                (*fields, record.id),
            )
            return record.id

        season_id = record.season_id
        if season_id is None:
            season_id = await self._live_season_id(db)
        window_id = record.window_id
        if window_id is None and season_id is not None:
            cursor = await db.execute(
                "SELECT MAX(id) AS id FROM signup_windows WHERE season_id = ?",
                (season_id,),
            )
            row = await cursor.fetchone()
            window_id = row["id"] if row is not None else None
        cursor = await db.execute(
            """
            INSERT INTO signup_records
                (season_id, window_id, discord_user_id, discord_username,
                 server_display_name, nationality, platform, platform_id,
                 availability_slot_ids, driver_type, preferred_teams,
                 preferred_teammate, lap_times_json, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (season_id, window_id, record.discord_user_id, *fields, now.isoformat()),
        )
        new_id = inserted_id(cursor)
        record.id, record.season_id, record.window_id = new_id, season_id, window_id
        return new_id

    @staticmethod
    def _row_to_signup_record(row) -> SignupRecord:
        return SignupRecord(
            id=row["id"],
            discord_user_id=row["discord_user_id"],
            discord_username=row["discord_username"],
            server_display_name=row["server_display_name"],
            nationality=row["nationality"],
            platform=row["platform"],
            platform_id=row["platform_id"],
            availability_slot_ids=json.loads(row["availability_slot_ids"] or "[]"),
            driver_type=row["driver_type"],
            preferred_teams=json.loads(row["preferred_teams"] or "[]"),
            preferred_teammate=row["preferred_teammate"],
            lap_times=json.loads(row["lap_times_json"] or "{}"),
            notes=row["notes"],
            total_lap_ms=row["total_lap_ms"] if "total_lap_ms" in row.keys() else None,
            season_id=row["season_id"] if "season_id" in row.keys() else None,
            window_id=row["window_id"] if "window_id" in row.keys() else None,
        )

    # ── SignupWizardRecord CRUD ────────────────────────────────────────

    async def get_wizard(
        self, discord_user_id: str
    ) -> SignupWizardRecord | None:
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT id, discord_user_id, wizard_state, signup_channel_id, "
                "       config_snapshot_json, draft_answers_json, current_lap_track_index, "
                "       last_activity_at, correction_offered_at, held_until, "
                "       review_panel_message_id, correction_choices_message_id "
                "FROM signup_wizard_records WHERE discord_user_id = ?",
                (discord_user_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return self._row_to_wizard_record(row)

    async def get_wizard_on(
        self, db: aiosqlite.Connection, discord_user_id: str
    ) -> SignupWizardRecord | None:
        """The driver's wizard, read on the connection handed (a save's)."""
        cursor = await db.execute(
            "SELECT id, discord_user_id, wizard_state, signup_channel_id, "
            "       config_snapshot_json, draft_answers_json, current_lap_track_index, "
            "       last_activity_at, correction_offered_at, held_until, "
            "       review_panel_message_id, correction_choices_message_id "
            "FROM signup_wizard_records WHERE discord_user_id = ?",
            (discord_user_id,),
        )
        row = await cursor.fetchone()
        return None if row is None else self._row_to_wizard_record(row)

    async def get_wizard_by_channel(
        self, channel_id: int
    ) -> SignupWizardRecord | None:
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT id, discord_user_id, wizard_state, signup_channel_id, "
                "       config_snapshot_json, draft_answers_json, current_lap_track_index, "
                "       last_activity_at, correction_offered_at, held_until, "
                "       review_panel_message_id, correction_choices_message_id "
                "FROM signup_wizard_records "
                "WHERE signup_channel_id = ?",
                (channel_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return self._row_to_wizard_record(row)

    async def save_wizard_on(self, db: aiosqlite.Connection, wizard: SignupWizardRecord) -> None:
        """Save the wizard's record on the connection handed, inserting it or updating the one
        the driver holds; commits nothing: the caller's save does.
        """
        snapshot_json = (
            json.dumps(self._snapshot_to_dict(wizard.config_snapshot))
            if wizard.config_snapshot else None
        )
        await self.save_wizard_row_on(
            db, discord_user_id=wizard.discord_user_id,
            wizard_state=wizard.wizard_state.value,
            signup_channel_id=wizard.signup_channel_id, snapshot_json=snapshot_json,
            draft_answers=wizard.draft_answers,
            current_lap_track_index=wizard.current_lap_track_index,
            last_activity_at=wizard.last_activity_at,
        )

    async def save_wizard_row_on(
        self,
        db: aiosqlite.Connection,
        *,
        discord_user_id: str,
        wizard_state: str,
        signup_channel_id: int | None,
        snapshot_json: str | None,
        draft_answers: dict[str, Any],
        current_lap_track_index: int,
        last_activity_at: str,
    ) -> None:
        """Insert or update a driver's wizard row on the connection handed; commits nothing.

        A signup that begins or goes on is not held, so the row's ``held_until`` is cleared. The
        row's ``review_panel_message_id``, and its ``correction_choices_message_id`` with the
        ``correction_offered_at`` written beside it, are kept only where the channel is the one
        they were posted in: a signup that takes the row over in a new channel, while the old one
        is still held, leaves no panel or correction choices of the old channel to be pressed as
        the new signup's latest. A row
        is created at the moment of its first activity, so *last_activity_at* stamps both.
        What `save_wizard_on` writes, for a change that saves the row in the same save as a job's
        mark. *snapshot_json* is the configuration as `_snapshot_to_dict` freezes it, already
        encoded, so that a job which made it can hand it on in its result.
        """
        await db.execute(
            """
            INSERT INTO signup_wizard_records
                (discord_user_id, wizard_state, signup_channel_id,
                 config_snapshot_json, draft_answers_json, current_lap_track_index,
                 last_activity_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(discord_user_id) DO UPDATE SET
                wizard_state             = excluded.wizard_state,
                signup_channel_id        = excluded.signup_channel_id,
                config_snapshot_json     = excluded.config_snapshot_json,
                draft_answers_json       = excluded.draft_answers_json,
                current_lap_track_index  = excluded.current_lap_track_index,
                last_activity_at         = excluded.last_activity_at,
                held_until               = NULL,
                review_panel_message_id  = CASE
                    WHEN signup_channel_id IS excluded.signup_channel_id
                    THEN review_panel_message_id END,
                correction_offered_at    = CASE
                    WHEN signup_channel_id IS excluded.signup_channel_id
                    THEN correction_offered_at END,
                correction_choices_message_id = CASE
                    WHEN signup_channel_id IS excluded.signup_channel_id
                    THEN correction_choices_message_id END
            """,
            (
                discord_user_id,
                wizard_state,
                signup_channel_id,
                snapshot_json,
                json.dumps(draft_answers),
                current_lap_track_index,
                last_activity_at,
                last_activity_at,
            ),
        )

    async def mark_approved_on(
        self, db: aiosqlite.Connection, discord_user_id: str
    ) -> tuple[str | None, str] | None:
        """Mark the latest signup of *discord_user_id* approved on the connection handed, and
        make the nationality it gave the driver's, through core; commits nothing: the approval's
        save does.

        A signup that gave none (the league asked none, or a bulk list left it blank) leaves the
        driver's nationality, and the signup keeps its own answer. Hands back the nationality
        replaced (None where the driver held none) and the one set, for the approval's audit
        entry, or None where the approval changed nothing.
        """
        cursor = await db.execute(
            "SELECT id, nationality FROM signup_records WHERE discord_user_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (discord_user_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        await db.execute("UPDATE signup_records SET approved = 1 WHERE id = ?", (row["id"],))
        given = row["nationality"]
        if not given:
            return None
        replaced = await set_nationality_on(db, discord_user_id, str(given))
        return None if replaced == given else (replaced, str(given))

    async def set_correction_choices_on(
        self,
        db: aiosqlite.Connection,
        discord_user_id: str,
        offered_at: str | None,
        message_id: int | None,
    ) -> None:
        """Record the correction choices standing for a driver, on the connection handed: when
        they were posted and the message carrying them; commits nothing. The five minutes a
        manager has to choose run from that moment, and a press on the choices of any other
        message is of an earlier request. Both None clears them, where no choices stand."""
        await db.execute(
            "UPDATE signup_wizard_records SET correction_offered_at = ?, "
            "correction_choices_message_id = ? WHERE discord_user_id = ?",
            (offered_at, message_id, discord_user_id),
        )

    async def get_review_panel_message_id(self, discord_user_id: str) -> int | None:
        """The message carrying the buttons of the driver's latest review panel, or None where
        the driver has no wizard row or it records none (`set_review_panel_on`)."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT review_panel_message_id FROM signup_wizard_records "
                "WHERE discord_user_id = ?",
                (discord_user_id,),
            )
            row = await cursor.fetchone()
        return None if row is None else row["review_panel_message_id"]

    async def get_review_panel(self, discord_user_id: str) -> ReviewPanelRecord:
        """Where the driver's latest review panel stands: the channel and the message their
        wizard row records, each None where it records none or the driver has no row. Reads those
        two columns only, so a row whose state is not the wizard's own (a signup under review) is
        read all the same."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT signup_channel_id, review_panel_message_id FROM signup_wizard_records "
                "WHERE discord_user_id = ?",
                (discord_user_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return ReviewPanelRecord(None, None)
        return ReviewPanelRecord(row["signup_channel_id"], row["review_panel_message_id"])

    async def set_review_panel_on(
        self, db: aiosqlite.Connection, discord_user_id: str, message_id: int
    ) -> None:
        """Record the message that carries a driver's latest review panel's buttons, on the
        connection handed; commits nothing: the save that marks the panel's posting done does.
        A press on any other review panel of the driver's is the press of a replaced one. The
        wizard's own saves in the same channel leave it, so it outlives the wizard's end at
        submission; a save in a new channel clears it (`save_wizard_row_on`)."""
        await db.execute(
            "UPDATE signup_wizard_records SET review_panel_message_id = ? "
            "WHERE discord_user_id = ?",
            (message_id, discord_user_id),
        )

    async def set_total_lap_ms_on(
        self, db: aiosqlite.Connection, discord_user_id: str, total_ms: int | None
    ) -> None:
        """Store *total_ms*, the sum of a driver's signup lap times, on their latest signup, on
        the connection handed; commits nothing. The seeding value a placement is made from."""
        await db.execute(
            "UPDATE signup_records SET total_lap_ms = ? WHERE id = ("
            "  SELECT id FROM signup_records WHERE discord_user_id = ?"
            "  ORDER BY id DESC LIMIT 1)",
            (total_ms, discord_user_id),
        )

    async def delete_wizard_on(self, db: aiosqlite.Connection, discord_user_id: str) -> None:
        """Delete a driver's wizard record on the connection handed; commits nothing.

        For a change whose job records the deletion of the driver's channel in the save that
        marks the job done. A row that names a channel goes only with that channel, a pack
        excepted, so that a row names a channel only while the channel may stand.
        """
        await db.execute(
            "DELETE FROM signup_wizard_records WHERE discord_user_id = ?",
            (discord_user_id,),
        )

    async def end_wizard_on(self, db: aiosqlite.Connection, discord_user_id: str) -> None:
        """Mark a driver's signup over on the connection handed; commits nothing.

        The wizard is unengaged, so a restart's recovery never re-arms or expires it. The signup
        channel is kept: the channel's deletion still reads it. A driver with no wizard record is
        nothing to end.
        """
        await db.execute(
            "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED' "
            "WHERE discord_user_id = ?",
            (discord_user_id,),
        )

    async def get_all_active_wizards(self) -> list[SignupWizardRecord]:
        """Return all wizard records not in UNENGAGED state for a server."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT id, discord_user_id, wizard_state, signup_channel_id, "
                "       config_snapshot_json, draft_answers_json, current_lap_track_index, "
                "       last_activity_at, correction_offered_at, held_until, "
                "       review_panel_message_id, correction_choices_message_id "
                "FROM signup_wizard_records "
                "WHERE wizard_state != 'UNENGAGED'",
            )
            rows = await cursor.fetchall()
        return [self._row_to_wizard_record(r) for r in rows]

    async def get_all_active_wizards_all_servers(self) -> list[SignupWizardRecord]:
        """Return all non-UNENGAGED wizard records across all servers (for restart recovery)."""
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT id, discord_user_id, wizard_state, signup_channel_id, "
                "       config_snapshot_json, draft_answers_json, current_lap_track_index, "
                "       last_activity_at, correction_offered_at, held_until, "
                "       review_panel_message_id, correction_choices_message_id "
                "FROM signup_wizard_records WHERE wizard_state != 'UNENGAGED'"
            )
            rows = await cursor.fetchall()
        return [self._row_to_wizard_record(r) for r in rows]

    @staticmethod
    def _row_to_wizard_record(row) -> SignupWizardRecord:
        from leaguebot.signup.models.signup_module import ConfigSnapshot, AvailabilitySlot
        snapshot: ConfigSnapshot | None = None
        if row["config_snapshot_json"]:
            d = json.loads(row["config_snapshot_json"])
            # The snapshot stores each slot's durable identity. The slots are read in
            # chronological order, the order the availability menu lists them in and a
            # pick is kept in; the display ordinal is rebuilt from that order, as
            # get_slots derives it, and the wizard does not show it.
            # A snapshot written before the durable identity existed carries
            # slot_sequence_id and no slot_id: both are derived here, so it reads
            # correctly without migrating stored JSON.
            snapshot_slots = sorted(
                d.get("slots", []),
                key=lambda s: (s["day_of_week"], s["time_hhmm"]),
            )
            slots = [
                AvailabilitySlot(
                    id=s["id"],
                    slot_id=s.get("slot_id")
                    or AvailabilitySlot.make_slot_id(s["day_of_week"], s["time_hhmm"]),
                    slot_sequence_id=i,
                    day_of_week=s["day_of_week"],
                    time_hhmm=s["time_hhmm"],
                    display_label=AvailabilitySlot.make_label(s["day_of_week"], s["time_hhmm"]),
                )
                for i, s in enumerate(snapshot_slots, start=1)
            ]
            snapshot = ConfigSnapshot(
                nationality_required=d["nationality_required"],
                time_type=d["time_type"],
                time_image_required=d["time_image_required"],
                selected_track_ids=d["selected_track_ids"],
                slots=slots,
                team_names=d.get("team_names", []),
                team_shorthands=d.get("team_shorthands", {}),
            )
        return SignupWizardRecord(
            id=row["id"],
            discord_user_id=row["discord_user_id"],
            wizard_state=WizardState(row["wizard_state"]),
            signup_channel_id=row["signup_channel_id"],
            config_snapshot=snapshot,
            draft_answers=json.loads(row["draft_answers_json"] or "{}"),
            current_lap_track_index=row["current_lap_track_index"],
            last_activity_at=row["last_activity_at"],
            correction_offered_at=row["correction_offered_at"],
            correction_choices_message_id=row["correction_choices_message_id"],
            held_until=row["held_until"],
            review_panel_message_id=row["review_panel_message_id"],
        )

    # ── Config snapshot ───────────────────────────────────────────────

    async def capture_config_snapshot(self, nationality_required: bool) -> ConfigSnapshot:
        """Capture a copy of current settings + slots + selected tracks for wizard isolation.

        Whether a nationality is asked is not a setting of this module: the caller hands the
        image module's switch as it stands (`read_nationality_collected`)."""
        settings = await self.get_settings()
        slots = await self.get_slots()
        cfg = await self.get_config()
        return ConfigSnapshot(
            nationality_required=nationality_required,
            time_type=settings.time_type,
            time_image_required=settings.time_image_required,
            selected_track_ids=cfg.selected_tracks if cfg else [],
            slots=list(slots),
        )

    @staticmethod
    def _snapshot_to_dict(snapshot: ConfigSnapshot) -> dict:
        """Freeze the configuration a wizard started against.

        Each slot is stored by its durable identity. The display ordinal is deliberately
        **not** stored: it is a chronological position, and storing one is what issue #126
        was. ``_row_to_wizard_record`` rebuilds it from the snapshot's own order.
        """
        return {
            "nationality_required": snapshot.nationality_required,
            "time_type": snapshot.time_type,
            "time_image_required": snapshot.time_image_required,
            "selected_track_ids": snapshot.selected_track_ids,
            "team_names": snapshot.team_names,
            "team_shorthands": snapshot.team_shorthands,
            "slots": [
                {
                    "id": s.id,
                    "slot_id": s.slot_id,
                    "day_of_week": s.day_of_week,
                    "time_hhmm": s.time_hhmm,
                }
                for s in snapshot.slots
            ],
        }


async def config_on(db: aiosqlite.Connection) -> SignupModuleConfig | None:
    """The module's configuration, read on *db*, or None where it has none (see
    `SignupModuleService.get_config`)."""
    cursor = await db.execute(
        "SELECT signup_channel_id, "
        "       signups_open, signup_button_message_id, selected_tracks_json, "
        "       signup_closed_message_id, close_at, "
        "       signup_button_message_channel_id, signup_closed_message_channel_id, "
        "       signup_button_message_ids "
        "FROM signup_module_config",
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return SignupModuleConfig(
        signup_channel_id=row["signup_channel_id"],
        signups_open=bool(row["signups_open"]),
        signup_button_message_id=row["signup_button_message_id"],
        selected_tracks=json.loads(row["selected_tracks_json"] or "[]"),
        signup_closed_message_id=row["signup_closed_message_id"],
        close_at=row["close_at"],
        signup_button_message_channel_id=row["signup_button_message_channel_id"],
        signup_closed_message_channel_id=row["signup_closed_message_channel_id"],
        signup_button_message_ids=button_message_ids_of(
            row["signup_button_message_ids"], row["signup_button_message_id"]
        ),
    )


def button_message_ids_of(raw_ids: str | None, button_id: int | None) -> list[int]:
    """Every part of the information message, in order, from the column that lists them
    (*raw_ids*, a JSON list) and the id of the one that carries the Sign Up button (*button_id*):
    the button's alone where no list was kept, and none where no message stands."""
    if raw_ids is not None:
        return [int(each) for each in json.loads(raw_ids)]
    return [] if button_id is None else [int(button_id)]


async def window_state_on(db: aiosqlite.Connection) -> bool:
    """Whether signups are open, read on *db*: False where the module has no configuration."""
    cursor = await db.execute("SELECT signups_open FROM signup_module_config")
    row = await cursor.fetchone()
    return bool(row["signups_open"]) if row else False


async def settings_on(db: aiosqlite.Connection) -> SignupModuleSettings:
    """The module's settings, read on *db*; the defaults where none are saved."""
    cursor = await db.execute(
        "SELECT time_type, time_image_required FROM signup_module_settings"
    )
    row = await cursor.fetchone()
    if row is None:
        return SignupModuleSettings(time_type="TIME_TRIAL", time_image_required=True)
    return SignupModuleSettings(
        time_type=row["time_type"],
        time_image_required=bool(row["time_image_required"]),
    )


async def slots_on(db: aiosqlite.Connection) -> list[AvailabilitySlot]:
    """The availability slots, read on *db*, ordered Monday to Sunday and by time, numbered 1..N
    in that order (see `SignupModuleService.get_slots`)."""
    cursor = await db.execute(
        "SELECT id, day_of_week, time_hhmm FROM signup_availability_slots "
        "ORDER BY day_of_week ASC, time_hhmm ASC"
    )
    return [
        AvailabilitySlot(
            id=row["id"],
            slot_id=AvailabilitySlot.make_slot_id(row["day_of_week"], row["time_hhmm"]),
            slot_sequence_id=i,
            day_of_week=row["day_of_week"],
            time_hhmm=row["time_hhmm"],
            display_label=AvailabilitySlot.make_label(row["day_of_week"], row["time_hhmm"]),
        )
        for i, row in enumerate(await cursor.fetchall(), start=1)
    ]


async def signup_enabled_on(db: aiosqlite.Connection) -> bool:
    """Whether the signup module is on, read on *db*: the module's switch reader, which the builder
    signs up with `ModuleService` and the module's own work asks. A league that has never
    switched it on has no row, and reads as off."""
    cursor = await db.execute("SELECT signup_module_enabled FROM server_configs")
    row = await cursor.fetchone()
    return row is not None and bool(row["signup_module_enabled"])


async def configuration_confirmed_on(
    db: aiosqlite.Connection, season_id: int, now: datetime
) -> None:
    """Keep the signup settings *season_id* is confirmed with, on *db*, committing nothing: the
    time type and whether a time image is required, stamped *now*.

    Core hands it the season's id and the queue's clock as the season's configuration is
    confirmed, in the confirmation's own save, so that the season moves on with its signup
    settings kept or not at all (architecture.md, "How modules and core fit together"). From that
    moment those settings are fixed until the season ends, so the snapshot is exactly what every
    signup of the season answered. Called again for the season it replaces the snapshot, never
    duplicating it. While the signup module is off it keeps nothing, the hook being called whatever
    the modules' switches say.

    The time slots are not kept here: they may change until the season's signups first open, and
    that opening keeps them (`_keep_slots_on`).
    """
    if not await signup_enabled_on(db):
        return
    settings = await settings_on(db)
    await db.execute(
        "INSERT INTO season_signup_config "
        "(season_id, time_type, time_image_required, captured_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(season_id) DO UPDATE SET "
        "time_type = excluded.time_type, "
        "time_image_required = excluded.time_image_required, "
        "captured_at = excluded.captured_at",
        (season_id, settings.time_type, int(settings.time_image_required), now.isoformat()),
    )


async def _season_has_window_on(db: aiosqlite.Connection, season_id: int) -> bool:
    """Whether *season_id* has a signup window on record, open or closed, read on *db*."""
    cursor = await db.execute(
        "SELECT 1 FROM signup_windows WHERE season_id = ? LIMIT 1", (season_id,)
    )
    return await cursor.fetchone() is not None


async def _keep_slots_on(db: aiosqlite.Connection, season_id: int) -> None:
    """Keep the time slots as they stand with *season_id*'s copy of its signup configuration, on
    *db*, committing nothing. The copy was made as the configuration was confirmed
    (`configuration_confirmed_on`); a season that holds none is left without one."""
    slots = [
        {"slot_id": slot.slot_id, "day_of_week": slot.day_of_week, "time_hhmm": slot.time_hhmm}
        for slot in await slots_on(db)
    ]
    await db.execute(
        "UPDATE season_signup_config SET slots_json = ? WHERE season_id = ?",
        (json.dumps(slots), season_id),
    )


async def driver_signup_on(
    db: aiosqlite.Connection, accounts: list[str], *, season_id: int | None = None
) -> aiosqlite.Row | None:
    """The signup record that is the driver's, read on *db*, or None where they have none.

    A driver's signups are kept under the account each was made from, so *accounts* are every
    account the driver has held (core's `accounts_of_profile`), and the signup is chosen across all
    of them in `SIGNUP_PRECEDENCE_SQL`'s order: records are kept, never overwritten, and an
    approved one outranks a later one that was not. Where *season_id* is named, only the signups
    kept under that season are considered.

    This is the signup that stands for the driver. `get_record`, `get_record_on`,
    `mark_approved_on` and `set_total_lap_ms_on` choose differently on purpose: the latest on one
    account, the signup under review, which a review, a correction or an approval acts upon.
    """
    if not accounts:
        return None
    where = f"discord_user_id IN ({', '.join('?' * len(accounts))})"
    params: list[Any] = list(accounts)
    if season_id is not None:
        where += " AND season_id = ?"
        params.append(season_id)
    cursor = await db.execute(
        f"SELECT * FROM signup_records WHERE {where} ORDER BY {SIGNUP_PRECEDENCE_SQL} LIMIT 1",
        params,
    )
    return await cursor.fetchone()


async def signed_up_on(db: aiosqlite.Connection, accounts: Iterable[str]) -> set[str]:
    """The accounts among *accounts* that hold any signup record, read on *db*: in any season,
    approved or rejected, whatever the module's switch says. A wizard begun and abandoned leaves
    no signup record, and so does not count.

    Signed up to core's `signed_up_read`, which the roster's add, add-bulk, sign-up-bulk, remove
    and clear ask on the connection they hold: a fake driver who has signed up is never removed,
    and no new fake driver takes an ID that holds a signup (architecture.md, "How
    modules and core fit together"). Accounts are handed as text, as they are kept.
    """
    held = list(accounts)
    if not held:
        return set()
    cursor = await db.execute(
        "SELECT DISTINCT discord_user_id FROM signup_records "
        f"WHERE discord_user_id IN ({', '.join('?' * len(held))})",
        held,
    )
    return {str(row[0]) for row in await cursor.fetchall()}


async def driver_names(
    service: SignupModuleService, profile_ids: Iterable[int], season_id: int | None = None
) -> SignupNames:
    """How each driver of *profile_ids* is named by their signup, keyed by profile id.

    Subscribed to core's `driver_names_read`. A driver with no signup is absent from the answer,
    and core names them by their account. A driver is named by their signup to *season_id*, else
    their latest (`SignupModuleService.driver_signups`). Reads only, and whatever the module's
    switch says: a signup kept while the module was on still names its driver.
    """
    return SignupNames(
        drivers={
            profile_id: SignupName(
                name=row["server_display_name"] or None,
                username=row["discord_username"] or None,
            )
            for profile_id, row in (await service.driver_signups(profile_ids, season_id)).items()
        },
    )


async def driver_turned_down_on(db: aiosqlite.Connection, driver_profile_id: int) -> None:
    """Withdraw the approval of the latest approved signup of *driver_profile_id*, under any of
    their accounts, on *db*, committing nothing.

    Core hands it the driver as it turns them down, in the save that does it, so that the signup
    ceases to be approved, and no longer outranks the driver's others, with the turn-down or not at
    all (architecture.md, "How modules and core fit together"). The signup is kept. While the
    signup module is off it withdraws nothing, the hook being called whatever the modules'
    switches say.
    """
    if not await signup_enabled_on(db):
        return
    accounts = await accounts_of_profile(db, driver_profile_id)
    if not accounts:
        return
    await db.execute(
        "UPDATE signup_records SET approved = 0 WHERE id = ("
        "  SELECT id FROM signup_records WHERE approved = 1"
        f"  AND discord_user_id IN ({', '.join('?' * len(accounts))})"
        "  ORDER BY id DESC LIMIT 1)",
        accounts,
    )


async def driver_account_changed_on(
    db: aiosqlite.Connection, replaced: str, new: str
) -> tuple[PlannedStep, ...]:
    """Move the held signup channel of the driver whose current account changes from *replaced*
    to *new*, on *db*, committing nothing, and hand back the jobs that follow it.

    Core hands it the two accounts as it changes them, in the save that does it, so that the
    wizard record moves with the change or not at all (architecture.md, "How modules and core fit
    together"). After an approval or a rejection the channel stays open, read-only, for 24 hours,
    and a reassign cannot happen while a signup is in progress, so any channel the replaced
    account holds is such a held one. Its record is re-keyed here, an abandoned draft on the new
    account (a signup never begun) deleted in the same save, which it would otherwise collide
    with; the job `MOVE_HELD_CHANNEL` then moves the channel's deletion timer, kept at the moment
    it was already due, and its permissions. Where the new account holds a held channel of its own
    that one is kept, the replaced account's record is left for the job `DELETE_REPLACED_CHANNEL`
    to delete with the channel, and nothing is re-keyed: the driver can keep only one. While the
    signup module is off it moves nothing, the hook being called whatever the modules' switches
    say.
    """
    if not await signup_enabled_on(db):
        return ()
    cursor = await db.execute(
        "SELECT signup_channel_id FROM signup_wizard_records WHERE discord_user_id = ?",
        (replaced,),
    )
    held = await cursor.fetchone()
    if held is None or held["signup_channel_id"] is None:
        return ()
    channel_id = int(held["signup_channel_id"])
    cursor = await db.execute(
        "SELECT signup_channel_id FROM signup_wizard_records WHERE discord_user_id = ?",
        (new,),
    )
    theirs = await cursor.fetchone()
    if theirs is not None and theirs["signup_channel_id"] is not None:
        return (PlannedStep(DELETE_REPLACED_CHANNEL, {"user_id": replaced, "channel_id": channel_id}),)
    await db.execute("DELETE FROM signup_wizard_records WHERE discord_user_id = ?", (new,))
    await db.execute(
        "UPDATE signup_wizard_records SET discord_user_id = ? WHERE discord_user_id = ?",
        (new, replaced),
    )
    return (
        PlannedStep(
            MOVE_HELD_CHANNEL,
            {"from_account": replaced, "to_account": new, "channel_id": channel_id},
        ),
    )


async def season_deleted_on(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete signup's rows of *season_id* on *db*, committing nothing: the season's sign-up
    records, its windows and its configuration.

    Core hands it the season id as it deletes the season, in the delete's own save, so that the
    module's rows go with the season or not at all (architecture.md, "The database"). The records
    go before the windows they point at.
    """
    await db.execute("DELETE FROM signup_records WHERE season_id = ?", (season_id,))
    await db.execute("DELETE FROM signup_windows WHERE season_id = ?", (season_id,))
    await db.execute("DELETE FROM season_signup_config WHERE season_id = ?", (season_id,))


async def bot_packed_on(db: aiosqlite.Connection) -> dict[str, Any]:
    """Clear signup's rows tied to the server the bot leaves, on *db*, committing nothing: every
    wizard record, and the signup channel, the Sign Up button's message and the closed post's
    message, each with its channel, in the configuration, if it has one.

    Core hands it the pack's connection, so that signup's rows go with the rest of the pack or
    not at all (architecture.md, "The database"). The module stays enabled with nothing
    configured, which is the state `/module enable signup` itself leaves it in. It hands back what
    the reply and the audit entry report: how many wizards it cleared, and the signup channel's
    id as it stood, None where there was no configuration.
    """
    row = await (await db.execute("SELECT signup_channel_id FROM signup_module_config")).fetchone()
    wizards = (await db.execute("DELETE FROM signup_wizard_records")).rowcount
    await db.execute(
        "UPDATE signup_module_config SET signup_channel_id = NULL, "
        "signup_button_message_id = NULL, signup_button_message_ids = NULL, "
        "signup_button_message_channel_id = NULL, "
        "signup_closed_message_id = NULL, signup_closed_message_channel_id = NULL"
    )
    return {
        CLEARED_WIZARDS: wizards,
        CLEARED_SIGNUP_CHANNEL_ID: None if row is None else row["signup_channel_id"],
    }


async def clear_signup_channel_on(db: aiosqlite.Connection) -> int | None:
    """Clear the signup channel the configuration keeps, on *db*, committing nothing, and give
    the id it held, None where none was kept: the switch-on's save clears one another setting took
    while the module was off (`kept_channels`), so that the league sets it again. Nothing else of
    the configuration is touched."""
    cursor = await db.execute("SELECT signup_channel_id FROM signup_module_config")
    row = await cursor.fetchone()
    if row is None or row["signup_channel_id"] is None:
        return None
    await db.execute("UPDATE signup_module_config SET signup_channel_id = NULL")
    return int(row["signup_channel_id"])


async def review_section(
    service: SignupModuleService,
    modules: "ModuleService",
    drawing: "ImageDrawing",
    *,
    review: Review,
    season_id: int,
    division_ids: list[int],
) -> ReviewSection | None:
    """Signup's section of a season review: its channel, settings and available slots, or None
    where the module is off. Whether a nationality is asked is the image module's switch, asked of
    *drawing* through core's reader.

    Subscribed to core's `review_sections_read`. Both reviews also get the signup channel they
    show beside the module's line in their Modules section, where signup has a configuration.
    Reads only.
    """
    if not await modules.is_enabled(SWITCH_KEY):
        return None
    config = await service.get_config()
    settings = await service.get_settings()
    slots = await service.get_slots()
    channel = (
        f"<#{config.signup_channel_id}>"
        if config and config.signup_channel_id
        else "*(not configured)*"
    )
    time_type = settings.time_type.replace("_", " ").title()
    time_image = "Required" if settings.time_image_required else "Not required"
    nationality = (
        "Required" if await read_nationality_collected(service._db_path, drawing)
        else "Not required"
    )
    labels = [slot.display_label for slot in slots] if slots else ["*(none configured)*"]
    return ReviewSection(
        module="signup",
        lines=[
            "**Signup Config**",
            f"- Channel: {channel}",
            f"- Time type: {time_type}",
            f"- Time image: {time_image}",
            f"- Nationality: {nationality}",
            f"- Available slots: {', '.join(labels)}",
            "",
        ],
        modules_note=f"Channel: {channel}" if config else None,
    )


async def held_messages(db_path: str) -> frozenset[int]:
    """The ids of every message signup holds a record of, whatever the module's switch: the
    information message, every part, and the closed message in the signup channel, and each
    driver's review panel and correction choices: the messages the test-mode purge must leave (it
    asks each part through `held_messages_read`).
    """
    held: set[int] = set()
    async with get_connection(db_path) as db:
        for read in (
            "SELECT signup_button_message_id, signup_closed_message_id FROM signup_module_config",
            "SELECT review_panel_message_id, correction_choices_message_id "
            "FROM signup_wizard_records",
        ):
            for row in await (await db.execute(read)).fetchall():
                held.update(int(value) for value in row if value is not None and value != "")
        for row in await (await db.execute(
            "SELECT signup_button_message_ids FROM signup_module_config"
        )).fetchall():
            if row["signup_button_message_ids"] is not None:
                held.update(int(each) for each in json.loads(row["signup_button_message_ids"]))
    return frozenset(held)
