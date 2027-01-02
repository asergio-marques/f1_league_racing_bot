"""The job that posts weather's note of a round called off, as the round's kept Phase 1 timer
plans it (`forecast_changes`).

A job of its own on the change queue: a channel set and gone, or a send Discord refuses, raises
`StepFailedOnDiscord`, so that the queue stops until the channel stands again and the job is tried
again; a channel never set is answered "no channel is set"; and a fault of the bot's own is raised
as it is. The job drops itself, as it runs, where weather is off. The note it posts and the notes
of a cancelled division and season are worded in `cancellation_note_post`, which also puts them up
on the shared part.

A note posted at the forecast's moment is owed only while the race is ahead [WTH-CAN-006], and a stop
can outlast it: its job carries `until_race`, and judges the race's start on every try.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.weather.models.switch import SWITCH_KEY
from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.cancellation import SCOPE_ROUND
from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult
from leaguebot.core.services.cancellations.cancellation_notice_service import (
    post_cancellation_notice,
    require_division,
)
from leaguebot.framework.services.queue.change_types import Step, StepContext
from leaguebot.core.services.seasons import season_service
from leaguebot.core.services.seasons.season_lifecycle_service import require_guild
from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.weather.stores import forecast_store
from leaguebot.weather.services.cancellation_note_post import weather_note
from leaguebot.weather.services.forecast_channel import forecast_channels_on

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService

log = logging.getLogger(__name__)

NOTIFY_FORECAST = "notify_forecast"


async def _forecast_channel(db_path: str, division_id: int) -> int | None:
    """The division's forecast channel, as `forecast_channels_on` reads it; None where it has none
    set or does not exist."""
    async with get_connection(db_path) as db:
        return (await forecast_channels_on(db, [division_id])).get(division_id)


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
    """Post weather's note of *division*'s cancellation to its forecast channel, silently, as a
    job on the change queue. Returns "no channel is set" where the division has none; raises
    `StepFailedOnDiscord` (no cause) where the channel is set and gone, and `from` Discord's
    refusal where it refuses the send; any other exception is a fault of the bot's own and
    propagates unchanged.
    """
    channel_id = await _forecast_channel(bot.db_path, division.id)
    content = weather_note(scope, division.name, round_number=round_number, track_name=track_name)
    return await post_cancellation_notice(
        guild, channel_id, content, mentions=discord.AllowedMentions.none(), silent=True,
    )


def note_job(
    scope: str, target: dict[str, Any], *, called_off: bool = False, until_race: bool = False
) -> PlannedStep:
    """The job that posts weather's note for the division *target* names, carrying *scope* beside
    *target*'s fields, the words core names it by when it finds no channel (`notice_target`,
    `notice_command`) and, for a round called off, `called_off`, which its record answers to.
    *until_race* marks a note owed only while its round's race is ahead, which its job judges on
    every try."""
    return PlannedStep(NOTIFY_FORECAST, {
        **target, "scope": scope, "notice_target": "forecast channel",
        "notice_command": "/weather channel", **({"called_off": True} if called_off else {}),
        **({"until_race": True} if until_race else {}),
    })


def notify_forecast_steps(*, modules: "ModuleService", seasons: SeasonService) -> dict[str, Step]:
    """The step `cancellation_notices` plans for weather (`NOTIFY_FORECAST`): posts this note for
    the division named in the job's own payload, due only while weather is on. The builder hands
    in *modules* (the switch) and *seasons* (the division read) and signs this up to core's
    `cancellation_steps`.
    """

    async def too_late(ctx: StepContext) -> bool:
        """Whether the job's note is owed only until its round's race (`until_race`) and that has
        started as this try starts."""
        if not ctx.step_payload.get("until_race"):
            return False
        round_id = int(ctx.step_payload["round_id"])
        async with get_connection(ctx.db_path) as db:
            facts = await season_service.round_facts_on(db, round_id)
        if facts is None:
            raise LookupError(f"round {round_id} is no longer there")
        return ctx.now >= facts.scheduled_at

    async def notify_forecast(ctx: StepContext) -> StepResult:
        """Post the note, or nothing where it is too late: the job is then `dropped`, by which the
        queue says in the log channel that it was no longer due, never that it went through.

        The race's start is judged here and never in the job's `still_due`, which the queue asks
        again before the record is saved: a race starting while the note was being sent would drop
        the record of a note that was posted."""
        payload = ctx.step_payload
        if await too_late(ctx):
            log.info("round %s's race time has passed — its cancellation note is not posted",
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

    async def give_note(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        """Record the note of a round called off as given, so that the round's kept Phase 1
        timer, and `/test-mode advance`, find nothing owed. One too late to post is not recorded
        as given, as one whose first try comes too late is not."""
        if ctx.step_payload.get("called_off") and not result.result.get("dropped"):
            await forecast_store.record_cancellation_note(db, int(ctx.step_payload["round_id"]))

    async def weather_on(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    async def describe(ctx: StepContext) -> str:
        return f"posting the forecast note for **{ctx.step_payload['division_name']}**"

    return {
        NOTIFY_FORECAST: Step(
            NOTIFY_FORECAST, StepKind.ACT, notify_forecast, still_due=weather_on,
            describe=describe, record=give_note,
        ),
    }
