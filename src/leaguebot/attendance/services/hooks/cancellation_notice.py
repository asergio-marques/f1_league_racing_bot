"""Attendance's own notice of a round, a division or a season called off (#175, #283).

Attendance's notice goes to the division's check-in channel, where drivers answer whether they are
racing and so where they learn they need not. A division's or a season's mentions the division
role as the check-in call does, the one notification of the cancellation; a round's, called off or
ended as not held, mentions nobody and is posted silently, telling the drivers being the league's
to do (#757). It is a job of its own on the change queue (`cancellation_changes`): a channel set and gone, or a send Discord refuses,
raises `StepFailedOnDiscord`, so that the queue stops until the channel stands again and the job
is tried again, by Retry or by the bot; a channel never set is answered "no channel is set", which
the cancellation names; and a fault of the bot's own is raised as it is.

`notices_on` is attendance's subscriber to core's `cancellation_notices` hook, handing back the
job (`notify_checkin_steps`'s `NOTIFY_CHECKIN`) that posts this notice for the division told,
inside the save that calls it. For a round called off it is planned there only where the round's
call stands (the call is taken down and the notice replaces it at once); otherwise the round's kept
call timer posts it at the call's moment (`check_in_call`). Its record closes the round's check-in,
which is what tells the kept timer and `/test-mode advance` that the notice is given. The job
itself reads its division from its own payload
(`division_id`, `division_name`, `season_id`, and a round's `round_number`, `track_name`), through
*seasons*, and drops itself, as it runs, where attendance is off.

A notice posted at the call's moment is owed only while the round's check-in deadline is ahead
[ATT-CAN-010, ATT-CAN-012], and a stop can outlast it: its job carries `until_deadline`, and judges
the deadline on every try. One posted with the cancellation carries none, and is posted however
late a retry comes [ATT-CAN-009].
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.attendance.models.switch import SWITCH_KEY
from leaguebot.attendance.stores import check_in_call_store
from leaguebot.attendance.services.check_in.check_in_changes import (
    call_row,
    deadline_of,
    standing_call_row,
)
from leaguebot.attendance.services.settings.division_channels import rsvp_channel_on
from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.cancellation import SCOPE_DIVISION, SCOPE_ROUND, CancellationNotices
from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult
from leaguebot.core.services.cancellations.cancellation_notice_service import (
    post_cancellation_notice,
    require_division,
    round_label,
)
from leaguebot.framework.services.queue.change_types import Step, StepContext
from leaguebot.core.services.seasons.season_lifecycle_service import require_guild
from leaguebot.core.services.seasons import season_service
from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.league_bot import LeagueBot

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService

log = logging.getLogger(__name__)

NOTIFY_CHECKIN = "notify_checkin"


def attendance_notice(scope: str, division_name: str, round_number=None, track_name=None) -> str:
    """The check-in channel's notice of *scope*'s cancellation, word for word."""
    if scope == SCOPE_ROUND:
        return (
            f"\U0001f4e2 **Round {round_number} Cancelled: {division_name}**\n"
            f"{round_label(round_number, track_name)} has been cancelled. "
            "There is no check-in to answer for it, and nobody is charged for it."
        )
    if scope == SCOPE_DIVISION:
        return (
            f"\U0001f4e2 **Division Cancelled: {division_name}**\n"
            "This division has been cancelled. There are no further check-ins to answer."
        )
    return (
        "\U0001f4e2 **Season Cancelled**\n"
        "The season has been cancelled. There are no further check-ins to answer."
    )


@posts_in_a_job
async def post_notice(
    bot: LeagueBot,
    guild,
    division,
    *,
    scope: str,
    round_number: int | None = None,
    track_name: str | None = None,
) -> str | None:
    """Post attendance's notice of *division*'s cancellation to its check-in channel, as a job on
    the change queue: a division's or a season's mentioning the division role, a round's mentioning
    nobody and posted silently. Returns "no channel is set" where the division has none; raises
    `StepFailedOnDiscord` (no cause) where the channel is set and gone, and `from` Discord's
    refusal where it refuses the send; any other exception is a fault of the bot's own and
    propagates unchanged.
    """
    async with get_connection(bot.db_path) as db:
        channel_id = await rsvp_channel_on(db, division.id)
    content = attendance_notice(
        scope, division.name, round_number=round_number, track_name=track_name
    )
    if scope == SCOPE_ROUND:
        return await post_cancellation_notice(
            guild, channel_id, content, mentions=discord.AllowedMentions.none(), silent=True
        )
    role_id = getattr(division, "mention_role_id", None)
    ping = f"<@&{role_id}>\n" if role_id else ""
    mentions = (
        discord.AllowedMentions(roles=[discord.Object(id=int(role_id))], users=False, everyone=False)
        if role_id
        else discord.AllowedMentions.none()
    )
    return await post_cancellation_notice(guild, channel_id, ping + content, mentions=mentions)


async def notices_on(
    db: aiosqlite.Connection, scope: str, target: dict[str, Any], *, now: datetime
) -> CancellationNotices:
    """Attendance's part of `cancellation_notices`: the check-in notice planned for the division
    *target* names (`division_id`, `division_name`, `season_id`, and a round's `round_id`,
    `round_number`, `track_name`), so that core registers the job without naming attendance. The
    job's own payload carries *scope* beside *target*'s fields, and `notice_target` ("check-in
    channel"), the words core's `not_notified` names this job by without naming the module, read
    back by `notify_checkin_steps`.

    A division's or a season's notice, and that of a round ended as not held, is always planned. A
    round called off is told at once only where its call stands, which the notice replaces; with
    none posted yet nothing is planned, and the round's kept call timer posts the notice at the
    call's moment. The job of a round called off says so (`called_off`), so that its record closes
    the round's check-in. Reads on *db*, the save's connection; judges nothing by *now*."""
    payload = {
        **target, "scope": scope, "notice_target": "check-in channel",
        "notice_command": "/attendance channel rsvp",
    }
    if scope == SCOPE_ROUND:
        facts = await season_service.round_facts_on(db, int(target["round_id"]))
        if facts is not None and not facts.not_held:
            if await standing_call_row(db, facts.round_id) is None:
                return CancellationNotices()
            payload["called_off"] = True
    return CancellationNotices(steps=(PlannedStep(NOTIFY_CHECKIN, payload),))


def notify_checkin_steps(*, modules: "ModuleService", seasons: SeasonService) -> dict[str, Step]:
    """The step `cancellation_notices` plans for attendance (`NOTIFY_CHECKIN`): posts this
    notice for the division named in the job's own payload, due only while attendance is on. The
    builder hands in *modules* (the switch) and *seasons* (the division read) and signs this up to
    core's `cancellation_steps`.
    """

    async def too_late(ctx: StepContext) -> bool:
        """Whether the job's notice is owed only until its round's check-in deadline
        (`until_deadline`) and that has passed as this try starts."""
        if not ctx.step_payload.get("until_deadline"):
            return False
        round_id = int(ctx.step_payload["round_id"])
        async with get_connection(ctx.db_path) as db:
            row = await call_row(db, round_id)
        if row is None:
            raise LookupError(f"round {round_id} is no longer there")
        return ctx.now >= deadline_of(row)

    async def notify_checkin(ctx: StepContext) -> StepResult:
        """Post the notice, or nothing where it is too late: the job is then `dropped`, by which the
        queue says in the log channel that it was no longer due, never that it went through, and
        its record closes the round's check-in as it does for a notice given.

        The deadline is judged here and never in the job's `still_due`, which the queue asks again
        before the record is saved: a deadline passing while the notice was being sent would drop
        the record and leave the check-in of a round told open."""
        payload = ctx.step_payload
        if await too_late(ctx):
            log.info("round %s's deadline has passed — its cancellation notice is not posted",
                     payload["round_id"])
            return StepResult(result={"dropped": True})
        guild = await require_guild(ctx.bot)
        division = await require_division(seasons, payload["season_id"], payload["division_id"])
        problem = await post_notice(
            ctx.bot, guild, division,
            scope=payload.get("scope", ctx.payload.get("scope", SCOPE_ROUND)),
            round_number=payload.get("round_number", ctx.payload.get("round_number")),
            track_name=payload.get("track_name", ctx.payload.get("track_name")),
        )
        return StepResult(result={"unset": True} if problem else {"sent": True})

    async def close_check_in(db: aiosqlite.Connection, ctx: StepContext, _result: StepResult) -> None:
        """Record the notice of a round called off as given, or as too late to give: its check-in
        closed, so that no other notice is owed it. A round ended as not held is not closed, its
        call being taken down by its next-day clean-up."""
        if ctx.step_payload.get("called_off"):
            await check_in_call_store.close_check_in(db, int(ctx.step_payload["round_id"]))

    async def attendance_on(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    async def describe(ctx: StepContext) -> str:
        return f"posting the check-in notice for **{ctx.step_payload['division_name']}**"

    return {
        NOTIFY_CHECKIN: Step(
            NOTIFY_CHECKIN, StepKind.ACT, notify_checkin, still_due=attendance_on,
            describe=describe, record=close_check_in,
        ),
    }
