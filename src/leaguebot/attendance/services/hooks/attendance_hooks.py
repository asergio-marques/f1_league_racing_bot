"""What attendance gives core's hooks: its deletes, its leads for a round, its part of a review
and its refusal of a season's confirmation.

Core declares the hooks and attendance signs up to them in its wiring [ARC-MOD-003]. Each delete
clears attendance's own rows on the connection core's delete was handed and commits nothing; the
readers give core attendance's leads for a round, its lead times, its section of a season's review
and the channel lines the placements review shows, and the ids of the messages it holds a record
of, for the test-mode purge to leave; and `confirmation_refusals` refuses a season confirmed with
auto-reserve on and no Reserve role.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, TYPE_CHECKING

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.attendance.models.switch import SWITCH_KEY
from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService
from leaguebot.attendance.services.check_in.check_in_leads import check_in_leads
from leaguebot.attendance.models.attendance import AttendanceWindows
from leaguebot.core.models.round import RoundLead
from leaguebot.core.services.seasons.confirmation_refusals import Confirmation, Refusal
from leaguebot.core.services.seasons.review_sections import Review, ReviewSection
from leaguebot.core.services.seasons.approval_checks import channel_fault
from leaguebot.attendance.services.settings.division_channels import CHANNELS, channel_needs

if TYPE_CHECKING:
    import discord

    from leaguebot.core.services.drivers.team_role_service import TeamRoleService
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.image.services.render.image_drawing import ImageDrawing


async def rounds_deleted_on(db: aiosqlite.Connection, round_ids: list[int]) -> None:
    """Delete attendance's rows of *round_ids* on *db*, committing nothing: each driver's
    attendance of the round, with the pardons that hang from it, and the round's RSVP embed.

    Core hands it the round ids as it deletes the rounds, in the delete's own save, so that the
    module's rows go with the round or not at all [ARC-DAT-019].
    """
    marks = ",".join("?" * len(round_ids))
    await db.execute(
        f"DELETE FROM driver_round_attendance WHERE round_id IN ({marks})", round_ids  # noqa: S608
    )
    await db.execute(
        f"DELETE FROM rsvp_embed_messages WHERE round_id IN ({marks})", round_ids  # noqa: S608
    )


async def divisions_deleted_on(db: aiosqlite.Connection, division_ids: list[int]) -> None:
    """Delete attendance's settings of *division_ids* on *db*, committing nothing: the
    division's channels for the RSVP and the attendance sheet."""
    marks = ",".join("?" * len(division_ids))
    await db.execute(
        f"DELETE FROM attendance_division_config WHERE division_id IN ({marks})",  # noqa: S608
        division_ids,
    )


async def profiles_deleted_on(db: aiosqlite.Connection, profile_ids: list[int]) -> None:
    """Delete attendance's rows of the drivers *profile_ids* on *db*, committing nothing: each
    driver's attendance of every round, with the pardons that hang from it (they go by the
    cascade from the attendance row).

    Core hands it the profile ids as it deletes the drivers, in the delete's own save, so that
    the module's rows go with the drivers or not at all [ARC-DAT-019].
    """
    marks = ",".join("?" * len(profile_ids))
    await db.execute(
        f"DELETE FROM driver_round_attendance WHERE driver_profile_id IN ({marks})",  # noqa: S608
        profile_ids,
    )


async def profiles_merged_on(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Move attendance's rows of the driver *absorbed_id* onto the driver *kept_id* on *db*,
    committing nothing: their attendance of every round.

    Core hands it both profile ids as it merges the drivers, inside the merge's one transaction,
    before the absorbed profile is deleted [ARC-DAT-019]. The merge's refusals guarantee
    that the two drivers never held one round between them.
    """
    await db.execute(
        "UPDATE driver_round_attendance SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )


async def bot_packed_on(db: aiosqlite.Connection) -> None:
    """Clear attendance's rows tied to the server the bot leaves, on *db*, committing nothing:
    the record of each RSVP embed posted, by which it is edited, and each division's attendance
    message id.

    Core hands it the pack's connection, so that attendance's rows go with the rest of the pack
    or not at all [ARC-MOD-006]. Only the ids go: a message already posted stays where it is,
    and every driver's attendance stays with its round.
    """
    await db.execute("DELETE FROM rsvp_embed_messages")
    await db.execute("UPDATE attendance_division_config SET attendance_message_ids = NULL")


# ── Row-to-dataclass helpers ───────────────────────────────────────────────


async def round_leads(
    attendance: AttendanceService, modules: "ModuleService"
) -> tuple[RoundLead, ...]:
    """Attendance's part of a round's leads read: the timers its check-in wants set, or none where
    the module is off, since a league without attendance has no check-in to arm or to lose. The
    subscriber to the hook (`round_leads_read`); reads only, and with no configuration stored the
    packaged defaults answer and no row is created."""
    windows = await lead_times(attendance, modules)
    return () if windows is None else check_in_leads(windows)


async def lead_times(
    attendance: AttendanceService, modules: "ModuleService"
) -> AttendanceWindows | None:
    """The check-in's three lead times as the league has them, or None where the module is off.
    Reads only: with no configuration stored, the packaged defaults answer and no row is
    created."""
    if not await modules.is_enabled(SWITCH_KEY):
        return None
    config = await attendance.get_config_or_defaults()
    return AttendanceWindows(
        notice_days=config.rsvp_notice_days,
        last_notice_hours=config.rsvp_last_notice_hours,
        deadline_hours=config.rsvp_deadline_hours,
    )


async def confirmation_refusals(
    modules: "ModuleService",
    service: AttendanceService,
    roles: "TeamRoleService",
    season_id: int,
    confirmation: Confirmation,
    guild: "discord.Guild | None" = None,
) -> list[Refusal]:
    """What attendance refuses a season's confirmation on: auto-reserve on while the Reserve team
    has no role. Such a league runs without reserves, so there is nowhere to move a driver.

    Subscribed to core's `confirmation_refused`, after signup's, and handing nothing while
    attendance is off. Each of the three confirmations is refused, naming both ways out. It judges
    nothing on the server, so *guild*, which the hook hands every subscriber, is not read, and the
    setting is the league's, so *season_id* is not either. Reads only.
    """
    if not await modules.is_enabled(SWITCH_KEY):
        return []
    config = await service.get_config()
    if config is None or not config.autoreserve_threshold or await roles.runs_reserves():
        return []
    off = "`/attendance config autoreserve 0`"
    role = "`/team modify team:Reserve`"
    standing = "auto-reserve is on while the Reserve team has no role"
    if confirmation is Confirmation.REVIEW:
        return [Refusal(
            "⛔ **Auto-reserve is on while the Reserve team has no role.** The season is **not** "
            f"offered for approval while that stands — switch it off with {off} or give the "
            f"team a role with {role}, then run `/season placements-review` again."
        )]
    if confirmation is Confirmation.APPROVAL:
        reason = f"{standing}:\n- switch it off with {off}, or give the team a role with {role}."
        return [Refusal(f"❌ Season cannot be approved — {reason}", reason)]
    return [Refusal(f"Auto-reserve is on while the Reserve team has no role — {off} or {role}.")]


async def review_section(
    service: AttendanceService,
    modules: "ModuleService",
    *,
    review: Review,
    season_id: int,
    division_ids: list[int],
) -> ReviewSection | None:
    """Attendance's section of a season review: its configuration; None where the module is off.

    Subscribed to core's `review_sections_read`. A module never configured has no configuration
    to show, its section then empty. Reads only.
    """
    if not await modules.is_enabled(SWITCH_KEY):
        return None
    config = await service.get_config()
    lines: list[str] = []
    if config:
        autoreserve = config.autoreserve_threshold
        autosack = config.autosack_threshold
        autoreserve_text = f"{autoreserve} pts" if autoreserve is not None else "*(not set)*"
        autosack_text = f"{autosack} pts" if autosack is not None else "*(not set)*"
        last_notice = (
            f"{config.rsvp_last_notice_hours}h before race"
            if config.rsvp_last_notice_hours
            else "*(disabled)*"
        )
        lines = [
            "**Attendance Config**",
            f"- RSVP notice: {config.rsvp_notice_days} day(s) before race",
            f"- Last notice: {last_notice}",
            f"- Deadline: {config.rsvp_deadline_hours}h before race",
            f"- No-RSVP penalty: {config.no_rsvp_penalty} pt(s)",
            f"- Absent penalty: {config.absent_penalty} pt(s)",
            f"- No-show penalty: {config.no_show_penalty} pt(s)",
            f"- Auto-reserve threshold: {autoreserve_text}",
            f"- Auto-sack threshold: {autosack_text}",
            "",
        ]
    return ReviewSection(module="attendance", lines=lines)


async def division_lines(
    service: AttendanceService,
    modules: "ModuleService",
    *,
    season_id: int,
    division_ids: list[int],
) -> dict[int, list[str]]:
    """The RSVP and attendance channel lines the placements review shows for each division in
    *division_ids*, "*(not set)*" where a channel is not; nothing where the module is off.

    Subscribed to core's `division_lines_read`, which hands the season (as it does every
    subscriber; the divisions named are what is read) and its divisions. Reads only.
    """
    if not await modules.is_enabled(SWITCH_KEY):
        return {}
    lines: dict[int, list[str]] = {}
    for division_id in division_ids:
        channels = await service.get_division_config(division_id)
        rsvp = (
            f"<#{channels.rsvp_channel_id}>"
            if channels and channels.rsvp_channel_id
            else "*(not set)*"
        )
        attendance = (
            f"<#{channels.attendance_channel_id}>"
            if channels and channels.attendance_channel_id
            else "*(not set)*"
        )
        lines[division_id] = [
            f"  RSVP channel: {rsvp}",
            f"  Attendance channel: {attendance}",
        ]
    return lines


async def division_channel_faults(
    service: AttendanceService,
    modules: "ModuleService",
    *,
    drawing: "ImageDrawing",
    divisions: Mapping[int, str],
    guild: Any = None,
) -> dict[int, list[str]]:
    """Each division's RSVP channel and then its attendance channel, in that order, that is not
    set, not on the *guild* or lacking a permission its use needs (`channel_needs`, asked of the
    *drawing*), by division id; nothing where the attendance module is off.

    Subscribed to core's `division_channel_faults_read`, which hands the divisions the
    confirmation judges (id to name) and the server. A division with no fault is given an empty
    list. With no *guild*, only whether each channel is set is judged. Reads only.
    """
    if not await modules.is_enabled(SWITCH_KEY):
        return {}
    needs = await channel_needs(drawing)
    found: dict[int, list[str]] = {}
    for division_id, name in divisions.items():
        channels = await service.get_division_config(division_id)
        lines: list[str] = []
        for setting, column, label, command in CHANNELS:
            value = getattr(channels, column) if channels else None
            fault = await channel_fault(guild, name, value, label, command, needs[setting])
            if fault:
                lines.append(fault)
        found[division_id] = lines
    return found


async def held_messages(db_path: str) -> frozenset[int]:
    """The ids of every message attendance holds a record of, in any season, whatever the
    module's switch: each round's check-in call with the last notice and the distribution posted
    beneath it, and each division's attendance sheet. The messages the test-mode purge must leave
    (it asks each part through `held_messages_read`). The ids kept as text are held as ids."""
    held: set[int] = set()
    async with get_connection(db_path) as db:
        for row in await (await db.execute(
            "SELECT message_id FROM rsvp_embed_messages"
        )).fetchall():
            held.update(int(value) for value in row if value is not None and value != "")
        for read in (
            "SELECT last_notice_msg_ids, distribution_msg_ids FROM rsvp_embed_messages",
            "SELECT attendance_message_ids FROM attendance_division_config",
        ):
            for row in await (await db.execute(read)).fetchall():
                held.update(int(each) for value in row for each in json.loads(value or "[]"))
    return frozenset(held)
