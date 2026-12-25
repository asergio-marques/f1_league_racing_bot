"""The forecasts a weather switch-off withdraws: one note per division, then each forecast deleted
(#801).

Switching weather off mid-season leaves nothing that would ever take its standing forecasts down:
the switch-off removes the clean-up with the rest of weather's jobs. So the switch-off asks this
change as a follow-on (`forecasts_withdrawn_follow_on`), and it replaces what stands with one note
a division, posted first, then deletes every forecast, every part of one, every mystery round
notice and every invalidation notice of the live season, raced rounds' included, each from the
channel it was posted in. The change's jobs are:

- `plan_withdrawal`: reads the live season's divisions and their rounds through core, and weather's
  own `forecast_messages` by those round ids alone; for each division with a forecast standing it
  plans the note and then that division's `delete_forecast` jobs; each of those plans a
  `delete_forecast_part` for every earlier part of its forecast when it runs.
- `post_withdrawal_note`: the note to the division's forecast channel, sent silent and mentioning
  nobody (`send_notice`). A channel set and gone, or a send Discord refuses, raises
  `StepFailedOnDiscord` and stops the queue; a channel never set is answered "unset", the note
  skipped and the division named in the log, its forecasts still deleted.

A deletion Discord refuses stops the queue; a league admin's Discard names the forecast for
deletion by hand (`forecast_kept`).

**The steps run while weather is off, and that is deliberate** (architecture.md, "Timed work and
restarts"): the change is the switch-off's last act, telling the league that what weather leaves
standing is void, so its note carries no weather-on guard (`still_due`), unlike the module's
other posting jobs, and the deletions it takes from `cancellation_steps` never had one. What
guards it instead is its check, which drops it where weather is on again or no season is live.
Neither can happen in a season: weather cannot be switched on once the season's placements are
confirmed, and the withdrawal is asked in the save that switches it off. Pinned by
`test_the_withdrawal_s_steps_run_while_weather_is_off`.

Nothing here touches what weather keeps: the phases drawn, the forecast channels and the
deadlines stand. Forgetting a mystery round's notice clears the round's `mystery_notice_given`, as
any deletion of one does; no notice is owed again, weather being off for the season.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.core.models.division import Division
from leaguebot.core.services.cancellations.cancellation_notice_service import (
    NoticeFailure,
    failure_log_lines,
)
from leaguebot.core.services.seasons.season_lifecycle_service import kept_line
from leaguebot.core.services.seasons.season_service import (
    division_rounds_on,
    live_season_on,
    season_divisions_on,
)
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    FollowOn,
    GuildUnavailable,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.posting.notice_handler import send_notice
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.weather.services import forecast_cleanup_service
from leaguebot.weather.services.draw_guard import weather_enabled_on
from leaguebot.weather.services.forecast_changes import cancellation_steps
from leaguebot.weather.services.forecast_channel import forecast_channels_on

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing

#: The kind of the change a weather switch-off asks for.
FORECASTS_WITHDRAWN = "weather.forecasts_withdrawn"

PLAN_WITHDRAWAL = "plan_withdrawal"
POST_WITHDRAWAL_NOTE = "post_withdrawal_note"

#: The outcome the log line of a withdrawal wears.
WITHDRAWN = "Forecasts withdrawn"

#: The command that sets a division's forecast channel, named where the note found none set.
_CHANNEL_COMMAND = "/weather channel"


def withdrawal_note(division_name: str) -> str:
    """The forecast channel's note that the forecasts of *division_name* are withdrawn, word for
    word."""
    return (
        f"\U0001f4e2 **Weather Forecasts Withdrawn: {division_name}**\n"
        "The weather module has been switched off. The forecasts posted here are no longer "
        "valid, and no further forecasts will be posted this season."
    )


def forecasts_withdrawn_follow_on(command: str, what: str) -> FollowOn:
    """The follow-on a weather switch-off asks: the withdrawal, naming *command* (the one the log
    line wears) and *what* it follows."""
    return FollowOn(FORECASTS_WITHDRAWN, {"command": command}, f"Withdrawing the forecasts after {what}")


async def standing_forecasts_on(
    db: aiosqlite.Connection,
) -> list[tuple[Division, tuple[PlannedStep, ...]]]:
    """Each division of the live season that has a forecast standing, with the `delete_forecast`
    jobs that would take them down (each plans the `delete_forecast_part` of its earlier parts
    when it runs), read on *db*: none where no season is live. The season, its divisions and their
    rounds come through core; weather's own `forecast_messages` is then filtered by those round ids
    alone."""
    season = await live_season_on(db)
    if season is None:
        return []
    standing: list[tuple[Division, tuple[PlannedStep, ...]]] = []
    for division in await season_divisions_on(db, season.id):
        deletes = await forecast_cleanup_service.forecast_deletes_on(
            db, round_ids=await division_rounds_on(db, division.id)
        )
        if deletes:
            standing.append((division, deletes))
    return standing


def forecasts_withdrawn_change(
    *, now: Callable[[], datetime], drawing: "ImageDrawing"
) -> ChangeType:
    """`weather.forecasts_withdrawn`: the bot's change that withdraws the live season's standing
    forecasts once weather is switched off. *now* and *drawing* are what the deletion jobs are
    built with (`cancellation_steps`).

    **Its steps run while weather is off** (see the module docstring): its check drops it where
    weather is on again or no season is live. Not repeatable: a second ask before the first starts
    is dropped, the first finding every forecast standing then.
    """
    deleting = cancellation_steps(now=now, drawing=drawing)

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            weather_on = await weather_enabled_on(db)
            season = await live_season_on(db)
        if weather_on:
            return Verdict.not_due("weather is on again")
        if season is None:
            return Verdict.not_due("no season is live")
        return Verdict.go()

    async def plan(ctx: StepContext) -> StepResult:
        planned: list[PlannedStep] = []
        divisions: list[str] = []
        async with get_connection(ctx.db_path) as db:
            for division, deletes in await standing_forecasts_on(db):
                divisions.append(division.name)
                planned.append(PlannedStep(POST_WITHDRAWAL_NOTE, {
                    "division_id": division.id, "division_name": division.name,
                }))
                planned.extend(deletes)
        return StepResult(result={"divisions": divisions}, then=tuple(planned))

    async def post_note(ctx: StepContext) -> StepResult:
        """Tell the division's forecast channel its forecasts are withdrawn, silently and
        mentioning nobody. A channel never set is answered "unset"; one set and gone, or a send
        Discord refuses, stops the queue."""
        division_id = int(ctx.step_payload["division_id"])
        async with get_connection(ctx.db_path) as db:
            channel_id = (await forecast_channels_on(db, [division_id])).get(division_id)
        if not channel_id:
            return StepResult(result={"unset": True})
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise GuildUnavailable("the league's server is not in the cache")
        channel = guild.get_channel(int(channel_id))
        if channel is None:
            raise StepFailedOnDiscord(f"the channel <#{channel_id}> is no longer on the server")
        try:
            await send_notice(
                channel, withdrawal_note(str(ctx.step_payload["division_name"])),
                mentions=discord.AllowedMentions.none(), silent=True,
            )
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(
                f"the message could not be posted to <#{channel_id}>: {exc}"
            ) from exc
        return StepResult(result={"sent": True})

    async def describe_plan(_ctx: StepContext) -> str:
        return "finding the forecasts to withdraw"

    async def describe_note(ctx: StepContext) -> str:
        return f"posting the note that the forecasts of **{ctx.step_payload['division_name']}** are withdrawn"

    def note_not_posted(view: Any) -> str:
        return (
            f"The note that the forecasts of **{view.payload.get('division_name', '?')}** are "
            "withdrawn was not posted."
        )

    steps = {
        **deleting,
        PLAN_WITHDRAWAL: Step(PLAN_WITHDRAWAL, StepKind.ACT, plan, describe=describe_plan),
        POST_WITHDRAWAL_NOTE: Step(
            POST_WITHDRAWAL_NOTE, StepKind.ACT, post_note, describe=describe_note,
            not_done=note_not_posted,
        ),
    }

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    def finished_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        """The withdrawal's line in the log channel, under the command that asked for it: written
        only where a forecast stood, naming each division whose note found no channel set and
        each job a league admin discarded, for doing by hand."""
        planned = next((view for view in ctx.steps if view.name == PLAN_WITHDRAWAL), None)
        if planned is None or not (planned.result or {}).get("divisions"):
            return ()
        unset = [
            NoticeFailure(
                str(view.payload.get("division_name", "")), "forecast channel",
                f"no channel is set; set one with `{_CHANNEL_COMMAND}`",
            )
            for view in ctx.steps
            if view.name == POST_WITHDRAWAL_NOTE and (view.result or {}).get("unset")
        ]
        kept = [line for view in ctx.steps if (line := kept_line(steps, view)) is not None]
        return (
            f"{ctx.named} | {ctx.payload.get('command', '?')} | {WITHDRAWN}"
            + failure_log_lines(unset)
            + "".join(f"\n  not done: {line}" for line in kept),
        )

    return ChangeType(
        kind=FORECASTS_WITHDRAWN,
        opening=(PlannedStep(PLAN_WITHDRAWAL),),
        steps=steps,
        check=check,
        key=lambda _payload: FORECASTS_WITHDRAWN,
        doing=lambda _payload: "withdrawing the standing weather forecasts",
        outcome=outcome,
        finished_lines=finished_lines,
    )
