"""Weather's own note of a round, a division or a season called off (#175, #283).

Weather posts a note to the forecast channel that no forecast is coming, sent as a Discord
**silent** message: it sits in the channel for anyone reading it and pings nobody. It is a job of
its own on the change queue
(`cancellation_changes`): a channel set and gone, or a send Discord refuses, raises
`StepFailedOnDiscord`, so that the queue stops until the channel stands again and the job
is tried again, by Retry or by the bot; a channel never set is answered "no channel is set", which
the cancellation names; and a fault of the bot's own is raised as it is.

`notices_on` is weather's subscriber to core's `cancellation_notices` hook, handing back the job
(`notify_forecast_steps`'s `NOTIFY_FORECAST`) that posts this note for the division told, inside
the save that calls it, followed by the deletion of each forecast, mystery round's notice or
invalidation notice standing there (`DELETE_FORECAST`, named by its `call_target` so that one a league admin discards
is named for deletion by hand). A division's and a season's cancellation take down every one of the
division's rounds, raced and not held included. For a round called off the note is planned there
only where a forecast or notice stands; with none standing nothing is planned, and the round's
kept Phase 1 timer posts the note at the moment the forecast would have come
(`forecast_changes`). That note's record marks the round's note given
(`rounds.cancellation_note_given`), which is what tells the timer it has nothing to post. The job
itself reads its division from its own payload (`division_id`,
`division_name`, `season_id`, and a round's `round_number`, `track_name`), through *seasons*, and
drops itself, as it runs, where weather is off.

A note posted at the forecast's moment is owed only while the race is ahead [WTH-CAN-006], and a stop
can outlast it: its job carries `until_race`, and judges the race's start on every try. One posted
with the cancellation carries none, and is posted however late a retry comes [WTH-CAN-008].
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.weather.models.forecast_kinds import INVALIDATION_NOTICE
from leaguebot.weather.models.switch import SWITCH_KEY
from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.cancellation import SCOPE_DIVISION, SCOPE_ROUND, CancellationNotices
from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult
from leaguebot.core.services.cancellations.cancellation_notice_service import (
    post_cancellation_notice,
    require_division,
    round_label,
)
from leaguebot.framework.services.queue.change_types import Step, StepContext
from leaguebot.core.services.seasons import season_service
from leaguebot.core.services.seasons.season_lifecycle_service import require_guild
from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.weather.stores import forecast_store
from leaguebot.weather.services import forecast_cleanup_service
from leaguebot.weather.services.forecast_channel import forecast_channels_on

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService

log = logging.getLogger(__name__)

NOTIFY_FORECAST = "notify_forecast"


def weather_note(scope: str, division_name: str, round_number=None, track_name=None) -> str:
    """The forecast channel's note of *scope*'s cancellation, word for word."""
    if scope == SCOPE_ROUND:
        return (
            f"\U0001f4e2 **Round {round_number} Cancelled: {division_name}**\n"
            f"{round_label(round_number, track_name)} has been cancelled. "
            "No weather forecast will be posted for it."
        )
    if scope == SCOPE_DIVISION:
        return (
            f"\U0001f4e2 **Division Cancelled: {division_name}**\n"
            "No further weather forecasts will be posted for this division."
        )
    return (
        "\U0001f4e2 **Season Cancelled**\n"
        "No further weather forecasts will be posted this season."
    )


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


#: What core calls a discarded deletion of a kind of post that is no forecast.
_DELETED_AS = {0: "mystery round notice", INVALIDATION_NOTICE: "invalidation notice"}


async def _deletions_on(
    db: aiosqlite.Connection,
    division_name: str,
    *,
    keep_notice_given: bool = False,
    **of,
) -> tuple[PlannedStep, ...]:
    """One deletion for each forecast, mystery round's notice or invalidation notice standing for
    the rounds *of* names (`forecast_deletes_on`'s `round_id` or `round_ids`), read on *db*. Each
    carries *division_name* and `call_target` ("forecast", "mystery round notice" for phase 0, or
    "invalidation notice"), by which core's `not_notified` names one a league admin discards.
    *keep_notice_given* leaves a mystery round's notice recorded as given once it is deleted."""
    return tuple(
        PlannedStep(step.name, {
            **step.payload, "division_name": division_name,
            "call_target": _DELETED_AS.get(step.payload["phase"], "forecast"),
            **({"keep_notice_given": True} if keep_notice_given else {}),
        })
        for step in await forecast_cleanup_service.forecast_deletes_on(db, **of)
    )


async def notices_on(
    db: aiosqlite.Connection, scope: str, target: dict[str, Any], *, now: datetime
) -> CancellationNotices:
    """Weather's part of `cancellation_notices`: the forecast note planned for the division
    *target* names (`division_id`, `division_name`, `season_id`, and a round's `round_id`,
    `round_number`, `track_name`), so that core registers the job without naming weather. The job's
    own payload carries *scope* beside *target*'s fields, `notice_target` ("forecast channel") and
    `notice_command`, the words core's `not_notified` names this job by without naming the module,
    read back by `notify_forecast_steps`. Planned after the rounds-called-off modules'
    `with_division` steps, as the forecast note is today.

    The note comes first, then the deletion of each forecast and notice standing,
    as attendance's notice goes before the call it takes down. A division's or a season's note is
    always planned, and deletes what stands for any of the division's rounds, raced or ended as
    not held included, without waiting for the day after its start; a notice deleted so stays
    recorded as given. A round ended as not held by itself plans the note alone. A round called
    off is told at once only where something stands: with nothing standing nothing is planned, and
    the round's kept Phase 1 timer posts the note at the forecast's moment. Reads on *db*, the
    save's connection; judges nothing by *now*."""
    division_name = target["division_name"]
    called_off = False
    if scope != SCOPE_ROUND:
        deletions = await _deletions_on(
            db, division_name, keep_notice_given=True,
            round_ids=await season_service.division_rounds_on(db, int(target["division_id"])),
        )
    else:
        deletions = ()
        facts = await season_service.round_facts_on(db, int(target["round_id"]))
        if facts is not None and not facts.not_held:
            deletions = await _deletions_on(db, division_name, round_id=facts.round_id)
            if not deletions:
                return CancellationNotices()
            called_off = True
    return CancellationNotices(
        after_with_division=(note_job(scope, target, called_off=called_off), *deletions)
    )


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
