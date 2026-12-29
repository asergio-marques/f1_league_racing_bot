"""A weather forecast on the change queue: its draw, its post and the deletion of the phase it
supersedes, three jobs of one change (#439, slice 6).

Weather's timers, its start-up recovery and test mode's advance each ask the queue for a
forecast (`ask_forecast`). The scheduler hands each phase's timer straight to this module's
handler without reading the round's format, and the mystery rule is read here, at that ask: a
mystery round's phase 1 is its notice (phase 0), and its phases 2 and 3 nothing. The same rule is
read where weather answers an amendment's arming (`forecast_amendment`, `round_phases.phases_due`),
for the forecasts' timers of a round armed again and for the phases, or the mystery round's notice,
the amendment gives at once [ARC-TIM-008]. The change's jobs are:

- `draw_forecast` (a save): the phase is drawn and recorded, its flag set and its calculation line
  written to the log channel, all in the one save (weather specification
  [WTH-LOG-001]). A phase whose earlier phase is not done plans the earlier phase first.
- `post_forecast`: the forecast is posted, text composed when it is sent (`forecast_text`), the
  picture on the first try alone. Its record saves the message's id with the job's mark, and it
  plans the deletion of the forecast it supersedes (phase 2 supersedes 1, 3 supersedes 2), then
  of the invalidation notice where one stands, whichever phase or mystery round notice it posted.
  A forecast Discord refuses or does not answer, or whose forecast channel is unset, stops the
  queue [WTH-PST-025, WTH-PST-027], nothing deleted. What the picture said (its notices, why it
  was not drawn, what became of its text) goes with the result and with every stop
  (`DrawnKept`), for the try that posts to hand back.
- `delete_forecast`: the deletion of one recorded forecast, whose record carries the forgetting
  of the row; a refusal stops the queue and keeps the row. It deletes the part the row names, and
  plans a `delete_forecast_part` job, weather's own step built on the shared `delete_replaced`
  handler, for each earlier part of a forecast posted in more than one. Refused, it plans none, so
  its kept result names every part, each still standing, for a Discard to name.
- `plan_forecast_deletes`: finds the forecasts a clean-up (whichever of a round's Phase 1 to 3
  forecasts, its mystery round notice or its invalidation notice still stands, a day after it)
  or a flush (every forecast, when test mode is switched off) deletes, and plans a
  `delete_forecast` for each, so that each deletion is a job of its own.

A round called off is owed no forecast, and its first one's moment (Phase 1, or a mystery round's
notice) brings its cancellation note in its place (#757): the check lets that phase through while
the race is ahead and the note not given, the draw plans `notify_forecast` in place of drawing,
and nothing is drawn, recorded or posted as a forecast. A note Discord refuses can outlast the
race's start, so its own job judges that again on every try (`until_race`). Where the note found no
forecast channel set, or a league admin discarded it, the change's closing line names it in the log
channel, there being no command to reply to.

A forecast whose turn comes after its round's race is dropped as the change starts (its check) and
again as the post comes up, a draw already made being kept. The draws are reached through their
modules as they run, so that a test sees them. A forecast is not repeatable: a phase is done once.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.weather.models.switch import SWITCH_KEY
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    ChangeOrigin,
    GuildUnavailable,
    PictureMissed,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    TextOutcome,
    Verdict,
)
from leaguebot.core.models.cancellation import SCOPE_ROUND
from leaguebot.core.models.division import DivisionStatus
from leaguebot.core.models.round import Round, RoundFormat, RoundStatus
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.posting.standing_post_handler import post_standing
from leaguebot.framework.utils.log_lines import framed_picture_lines
from leaguebot.framework.services.queue.change_queue import (
    ChangeQueue,
    LentReply,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    StepView,
    tell_image_notices,
)
from leaguebot.core.services.cancellations.cancellation_changes import not_notified
from leaguebot.core.services.cancellations.cancellation_notice_service import (
    failure_log_lines,
    round_label,
)
from leaguebot.core.models.fault_source import FaultWords
from leaguebot.core.services.modules.image_drawing import why_not_drawn, with_host_remedy
from leaguebot.core.services.seasons.season_service import division_on, round_facts_on
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.core.services.rounds.round_steps import judge_kept, named_now, round_number_now
from leaguebot.core.services.test_mode.test_mode_service import (
    AdvanceOutcome,
    AdvanceStep,
    AdvanceStepFailed,
    PhaseEntry,
    test_mode_on,
)
from leaguebot.weather.models.forecast import Drawn, PhaseResultStatus
from leaguebot.weather.models.forecast_kinds import (
    CLEAN_UP_PHASES, FORECAST, FORECAST_CLEAN_UP, INVALIDATION_NOTICE, forecasts_named,
)
from leaguebot.weather.stores import forecast_store
from leaguebot.weather.services import (
    forecast_cleanup_service,
    mystery_notice_service,
    phase1_service,
    phase2_service,
    phase3_service,
)
from leaguebot.weather.services.cancellation_notice import notify_forecast_steps, note_job
from leaguebot.weather.services.draw_guard import (
    Lapse,
    WeatherRound,
    called_off,
    lapse,
    weather_enabled_on,
    weather_round_on,
)
from leaguebot.weather.services.forecast_channel import forecast_channels_on
from leaguebot.weather.services.round_phases import PhasesDrawn, phases_drawn_on, phases_due
from leaguebot.weather.services.weather_config_service import windows_kept_or_read
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.image.models.forecast_values import ForecastSession, ForecastValues
from leaguebot.weather.utils.message_builder import (
    NO_UPDATE_FOLLOWS,
    PHASE_DESCRIPTIONS,
    UPDATE_FOLLOWS,
    forecast_text,
    format_rain_probability,
    format_session_weather_type,
    format_slot_sequence,
    invalidation_message,
    session_type_label,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.image.services.render.image_drawing import ImageDrawing

log = logging.getLogger(__name__)

DRAW_FORECAST = "draw_forecast"
POST_FORECAST = "post_forecast"
DELETE_FORECAST = forecast_cleanup_service.DELETE_FORECAST
PLAN_FORECAST_DELETES = "plan_forecast_deletes"
#: The deletion of a forecast's earlier part, which `delete_forecast` plans for each before the last.
DELETE_FORECAST_PART = "delete_forecast_part"
FORECASTS_KEPT = (
    "The forecasts posted under test mode could not be cleared. Delete them by hand from each "
    "forecast channel."
)
#: The job that clears the forecasts posted under test mode, which plans a `delete_forecast` for each.
FLUSH_FORECASTS = "flush_forecasts"
#: The jobs an amendment plans through weather, under the names the amendment gives them.
CLEAN_UP_FORECAST = "clean_up_forecast"
NOTIFY_INVALIDATION = "notify_invalidation"
RERUN_PHASE = "rerun_phase"


def _value(ctx: StepContext, key: str, default: Any = None) -> Any:
    """The job's own value, else the change's."""
    return ctx.step_payload.get(key, ctx.payload.get(key, default))


def _occasion(phase: int | None) -> str:
    """The post of kind *phase* as a league reads it, the two notices never as a phase."""
    if phase == INVALIDATION_NOTICE:
        return "invalidation notice"
    return "mystery round notice" if phase == 0 else f"Phase {phase} forecast"


def _not_due(
    rnd: WeatherRound | None, phase: int, weather_on: bool, now: datetime, *, posting: bool
) -> str | None:
    """Why *phase* of the round is no longer to be drawn (or, *posting*, posted), else None.

    These are the guards each runner held (`draw_guard.lapse`), judged again as the change starts
    and as the post comes up, with the round's format and its race time added: a forecast for a
    race already run is dropped.

    A round called off is owed the note of its cancellation in the place of its first forecast
    (Phase 1, or a mystery round's notice, phase 0), while weather is on, its race is ahead and the
    note is not given; it is owed no forecast, so nothing is ever *posting*, nor drawn for it.
    """
    if rnd is not None and called_off(rnd.facts):
        if posting or phase not in (0, 1):
            return Lapse.CANCELLED.value
        if not weather_on:
            return Lapse.OFF.value
        if (phase == 0) != (rnd.facts.format == RoundFormat.MYSTERY):
            return "the round's format is no longer the one this forecast is for"
        if rnd.facts.scheduled_at <= now:
            return "the round's race time has passed"
        if rnd.drawn.note_given:
            return "the cancellation note is already given"
        return None
    why = lapse(rnd, weather_on)
    if why is not None:
        return why.value
    assert rnd is not None
    if (phase == 0) != (rnd.facts.format == RoundFormat.MYSTERY):
        return "the round's format is no longer the one this forecast is for"
    if rnd.facts.scheduled_at <= now:
        return "the round's race time has passed"
    done = rnd.drawn.notice_given if phase == 0 else rnd.drawn[phase]
    if posting and not done:
        return "the phase is not recorded as drawn"
    if not posting and done:
        return f"the {_occasion(phase)} is already done"
    return None


def _role_mentions(role_id: int | None) -> discord.AllowedMentions:
    """Who a weather post naming a division's role may notify: that role alone, and nobody for a
    division with no role set. No member and not everyone, ever."""
    if not role_id:
        return discord.AllowedMentions.none()
    return discord.AllowedMentions(
        everyone=False, users=False, roles=[discord.Object(id=int(role_id))]
    )


def _forecast_mentions(phase: int, role_id: int | None) -> discord.AllowedMentions:
    """Who a forecast's post may notify: its division's role alone, whether it is posted as text
    or as a picture and whether it is a first try or a retry, and nobody for the mystery notice
    (phase 0) or a division with no role set. No member and not everyone, ever."""
    return discord.AllowedMentions.none() if phase == 0 else _role_mentions(role_id)


def _drawers() -> dict[int, Callable[..., Any]]:
    """Each phase's draw, resolved through its module as it is called."""
    return {
        1: phase1_service.draw_phase1_on,
        2: phase2_service.draw_phase2_on,
        3: phase3_service.draw_phase3_on,
    }


def _parts_standing(guild_id: int | None, channel_id: int, parts: Sequence[int]) -> dict[str, Any]:
    """What a refused `delete_forecast` keeps of a forecast posted in parts: every part, none of the
    earlier ones having been tried, as `undeleted` and `links` (the keys core's `not_notified`
    reads), in the order posted. A part is named by its number and channel where the league's
    server is not in the cache to link it by. Nothing for a forecast in one message, which the
    job's own `message_id` and `link` name."""
    if len(parts) < 2:
        return {}
    return {
        "undeleted": [str(part) for part in parts],
        "links": [
            f"{part} in <#{channel_id}>" if guild_id is None
            else f"https://discord.com/channels/{guild_id}/{channel_id}/{part}"
            for part in parts
        ],
    }


def _delete_forecast_part_step() -> Step:
    """The deletion of a part of a forecast before the last, or of a replaced invalidation notice
    whole: the shared standing-post delete under weather's own name, so that one a league admin
    discards is named by weather's words at a season's end (`standing_posts.not_deleted`) and in
    an amendment (`forecast_failure`). A part carrying a `call_target` is a cancellation's, which
    core names by it, so it gives no line of its own."""
    return dataclasses.replace(
        standing_posts.delete_replaced_step(DELETE_FORECAST_PART),
        not_done=lambda view: (
            None if "call_target" in view.payload
            else standing_posts.not_deleted(view, DELETE_FORECAST_PART) or ""
        ),
    )


def forecast_steps(*, now: Callable[[], datetime], drawing: ImageDrawing) -> dict[str, Step]:
    """The three jobs of a forecast, *now* being the queue's clock and *drawing* the image
    module's, which the post job asks for the picture a forecast rides on."""

    async def draw(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        phase = int(_value(ctx, "phase"))
        round_id = int(_value(ctx, "round_id"))
        rnd = await weather_round_on(db, round_id)
        if rnd is not None and called_off(rnd.facts):
            # Nothing is drawn for a round called off: its note is posted in the forecast's place.
            return StepResult(result={"note": True}, then=(note_job(SCOPE_ROUND, {
                "division_id": rnd.division.id, "division_name": rnd.division.name,
                "season_id": rnd.facts.season_id, "round_id": round_id,
                "round_number": rnd.facts.round_number, "track_name": rnd.facts.track_name,
            }, called_off=True, until_race=True),))
        if phase == 0:
            drawn: Drawn = await mystery_notice_service.record_mystery_notice_on(db, round_id)
        else:
            drawn = await _drawers()[phase](db, round_id, now=now())
        if drawn.blocked:
            return StepResult(result={"blocked": True}, lines=(drawn.line,) if drawn.line else ())
        if drawn.earlier is not None:
            earlier = drawn.earlier
            if any(
                view.name == DRAW_FORECAST and view.done
                and view.payload.get("phase") == earlier
                for view in ctx.steps
            ):
                log.error("Phase %s: no active Phase %s result for round %s", phase, earlier,
                          round_id)
                return StepResult(result={"no_earlier": True})
            base = {**ctx.payload, **ctx.step_payload}
            return StepResult(
                result={"earlier": earlier},
                then=(
                    PlannedStep(DRAW_FORECAST, {**base, "phase": earlier}),
                    PlannedStep(DRAW_FORECAST, {**base, "phase": phase}),
                ),
            )
        if not drawn.written:
            return StepResult(result={"dropped": True})
        return StepResult(
            result={"phase": phase, "drawn": True},
            lines=(drawn.line,) if drawn.line else (),
            then=(PlannedStep(POST_FORECAST, {**ctx.payload, **ctx.step_payload,
                                              "phase": phase}),),
        )

    async def describe_draw(ctx: StepContext) -> str:
        phase = int(_value(ctx, "phase"))
        where = f"round {_value(ctx, 'round_number', '?')} in **{_value(ctx, 'division_name', '?')}**"
        if phase == 0:
            return f"recording the mystery round notice of {where}"
        return f"drawing the Phase {phase} forecast of {where}"

    async def draw_still_due(ctx: StepContext) -> bool:
        """A draw stopped before its race and tried after it is dropped: nothing drawn, recorded
        or logged. The race time is judged at the queue's clock, as the change judges it."""
        phase = int(_value(ctx, "phase"))
        async with get_connection(ctx.db_path) as db:
            rnd = await weather_round_on(db, int(_value(ctx, "round_id")))
            weather_on = await weather_enabled_on(db)
        reason = _not_due(rnd, phase, weather_on, now(), posting=False)
        if reason is not None:
            log.info("The %s of round %s is no longer to be drawn: %s.", _occasion(phase),
                     _value(ctx, "round_id"), reason)
        return reason is None

    async def post_still_due(ctx: StepContext) -> bool:
        phase = int(_value(ctx, "phase"))
        async with get_connection(ctx.db_path) as db:
            rnd = await weather_round_on(db, int(_value(ctx, "round_id")))
            weather_on = await weather_enabled_on(db)
            drawn = phase == 0 or await _active_payload(db, int(_value(ctx, "round_id")),
                                                        phase) is not None
        reason = _not_due(rnd, phase, weather_on, now(), posting=True)
        if reason is None and not drawn:
            reason = "the phase's draw no longer stands"
        if reason is not None:
            log.info("The %s of round %s is no longer to be posted: %s.", _occasion(phase),
                     _value(ctx, "round_id"), reason)
        return reason is None

    async def post(ctx: StepContext) -> StepResult:
        # What the picture said when it was drawn, on the first try, is kept with every stop that
        # follows, so that the try which posts hands it back, never lost with a stopped post.
        pictured = framed_picture_lines(ctx.named, ctx.what, (), kept=ctx.kept, label="forecast")
        try:
            await standing_posts.remove_kept(ctx.bot, ctx.kept)
        except StepFailedOnDiscord as stop:
            raise pictured.carried_by(stop) from stop.__cause__
        phase = int(_value(ctx, "phase"))
        round_id = int(_value(ctx, "round_id"))
        async with get_connection(ctx.db_path) as db:
            rnd = await weather_round_on(db, round_id)
            if rnd is None:
                raise LookupError(f"round {round_id} is no longer there")
            payload = None if phase == 0 else await _active_payload(db, round_id, phase)
            first = None if phase < 2 else await _active_payload(db, round_id, 1)
            earlier = None
            if phase >= 2:
                cursor = await db.execute(
                    "SELECT message_id FROM forecast_messages "
                    "WHERE round_id = ? AND division_id = ? AND phase_number = ?",
                    (round_id, rnd.division.id, phase - 1),
                )
                found = await cursor.fetchone()
                earlier = None if found is None else int(found["message_id"])
            cursor = await db.execute(
                "SELECT message_id FROM forecast_messages "
                "WHERE round_id = ? AND division_id = ? AND phase_number = ?",
                (round_id, rnd.division.id, INVALIDATION_NOTICE),
            )
            found = await cursor.fetchone()
            notice = None if found is None else int(found["message_id"])
        if not rnd.forecast_channel_id:
            raise pictured.carried_by(StepFailedOnDiscord(
                f"**{rnd.division.name}** has no forecast channel set: set one with "
                f"`/weather channel`, then press Retry."
            ))
        mention = rnd.division.mention_role_id
        text = forecast_text(phase, mention, payload)
        attachment = None
        if ctx.tries == 0:
            attachment, drawn_lines = await drawing.attach_forecast(
                round_id, phase,
                values=forecast_values(phase, payload, payload if phase == 1 else first),
            )
            lines = tuple(
                with_host_remedy(line, then="the next forecast is posted with its picture")
                for line in drawn_lines
            )
            # A line marked with its fault (`FaultWords`) is why there is no picture.
            pictured = framed_picture_lines(
                ctx.named, ctx.what, lines, kept=ctx.kept, label="forecast",
            ).missing_from(
                [
                    PictureMissed(
                        label="forecast",
                        why=why_not_drawn(line.reason, line.source, template="weather"),
                        text=TextOutcome.NEXT, line=index,
                    )
                    for index, line in enumerate(lines) if isinstance(line, FaultWords)
                ],
                lines,
            )
        try:
            parts = await forecast_cleanup_service.post_phase_message(
                ctx.bot,
                division_id=rnd.division.id,
                channel_id=int(rnd.forecast_channel_id),
                phase_number=phase,
                text=text,
                attachment=attachment,
                attachment_text="" if phase == 0 else f"<@&{mention}>",
                mentions=_forecast_mentions(phase, mention),
                drawing=drawing,
            )
        except StepFailedOnDiscord as stop:
            if getattr(stop, forecast_cleanup_service.SEND_FAILED_ATTRIBUTE, False):
                cause = stop.__cause__
                assert cause is not None, "a refused send is raised from its fault"
                pictured = (
                    pictured.text_failed(cause) if attachment is None
                    else pictured.missing(
                        PictureMissed(label="forecast", why=None, text=TextOutcome.NEXT)
                    )
                )
            raise pictured.carried_by(stop) from stop.__cause__
        if attachment is None:
            pictured = pictured.text_now(TextOutcome.SENT)
        result = {
            "new": list(parts), "channel_id": int(rnd.forecast_channel_id),
            "phase": phase,
            "old": earlier, "division_id": rnd.division.id,
            **pictured.result(),
        }
        then: tuple[PlannedStep, ...] = ()
        if earlier is not None:
            then = (PlannedStep(DELETE_FORECAST, {
                "round_id": round_id, "division_id": rnd.division.id, "phase": phase - 1,
                "message_id": earlier, "superseded": True,
            }),)
        if notice is not None:
            # What the notice promised is up: it comes down after the forecast it follows.
            then += (PlannedStep(DELETE_FORECAST, {
                "round_id": round_id, "division_id": rnd.division.id,
                "phase": INVALIDATION_NOTICE, "message_id": notice,
            }),)
        return StepResult(
            result=result, then=then, lines=pictured.lines, linked=pictured.linked,
            drawn=pictured.drawn(),
        )

    async def record_post(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        parts = [int(each) for each in result.result["new"]]
        await forecast_store.record_forecast(
            db, int(_value(ctx, "round_id")), int(result.result["division_id"]),
            int(result.result["phase"]), parts[-1], now=now(),
            channel_id=int(result.result["channel_id"]), message_ids=parts,
        )

    async def describe_post(ctx: StepContext) -> str:
        phase = int(_value(ctx, "phase"))
        async with get_connection(ctx.db_path) as db:
            rnd = await weather_round_on(db, int(_value(ctx, "round_id")))
        where = f"round {_value(ctx, 'round_number', '?')} in "
        where += f"<#{rnd.forecast_channel_id}>" if rnd is not None and (
            rnd.forecast_channel_id) else f"**{_value(ctx, 'division_name', '?')}**"
        if phase == 0:
            return f"posting the mystery round notice of {where}"
        return f"posting the Phase {phase} forecast of {where}"

    async def delete(ctx: StepContext) -> StepResult:
        phase = int(_value(ctx, "phase"))
        round_id = int(_value(ctx, "round_id"))
        wanted = _value(ctx, "message_id")
        async with get_connection(ctx.db_path) as db:
            division_id = _value(ctx, "division_id")
            if division_id is None:
                facts = await round_facts_on(db, round_id)
                division_id = None if facts is None else facts.division_id
            cursor = await db.execute(
                "SELECT message_id, message_ids, channel_id FROM forecast_messages "
                "WHERE round_id = ? AND division_id = ? AND phase_number = ?",
                (round_id, division_id, phase),
            )
            found = await cursor.fetchone()
            division = None if division_id is None else await division_on(db, int(division_id))
            channels = {} if division is None else await forecast_channels_on(db, [division.id])
        if (
            found is None or division is None
            or (wanted is not None and int(found["message_id"]) != int(wanted))
        ):
            return StepResult(result={"none": True})
        channel_id = standing_posts.posted_in(found["channel_id"], channels.get(division.id))
        message_id = int(found["message_id"])
        if channel_id is None:
            return StepResult(result={"none": True, "message_id": message_id})
        # A forecast posted in parts comes down whole: this job deletes the part the row names (the
        # last), and plans a `delete_forecast_part` job for each part before it, so that a refusal of
        # one part stops the queue naming that part and a Discard names it for deletion by hand.
        # Where this job is itself refused, it keeps every part, none of them having been tried.
        # A part already gone counts as deleted.
        parts = [int(part) for part in json.loads(found["message_ids"] or "[]")] or [message_id]
        try:
            await forecast_cleanup_service._discord_delete(ctx.bot, int(channel_id), message_id)
        except discord.NotFound:
            pass
        except StepFailedOnDiscord as stop:
            guild = await league_guild(ctx.bot)
            stop.result = {
                **(stop.result or {}),
                **_parts_standing(None if guild is None else guild.id, int(channel_id), parts),
            }
            raise
        except discord.HTTPException as exc:
            guild = await league_guild(ctx.bot)
            kept: dict[str, Any] = {
                "phase": phase, "channel_id": int(channel_id), "message_id": message_id,
                **_parts_standing(None if guild is None else guild.id, int(channel_id), parts),
            }
            if guild is not None:
                kept["guild_id"] = guild.id
                kept["link"] = f"https://discord.com/channels/{guild.id}/{channel_id}/{message_id}"
            raise StepFailedOnDiscord(
                f"the {_occasion(phase)} message {message_id} in channel {channel_id}"
                f" could not be deleted",
                result=kept,
            ) from exc
        # A cancellation names what it could not delete by the deletion's own `call_target`;
        # each part carries it on, so that a part a league admin discarded is named.
        carried = (
            {"call_target": ctx.step_payload["call_target"]}
            if "call_target" in ctx.step_payload else {}
        )
        then = tuple(
            PlannedStep(step.name, {**step.payload, **carried})
            for part in parts
            if part != message_id
            for step in standing_posts.replaced(
                int(channel_id), part, None, what=_occasion(phase),
                division_name=division.name, name=DELETE_FORECAST_PART,
            )
        )
        return StepResult(
            result={"phase": phase, "message_id": message_id, "channel_id": int(channel_id)},
            then=then,
        )

    async def record_delete(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        wanted = _value(ctx, "message_id")
        message_id = wanted if wanted is not None else result.result.get("message_id")
        division_id = _value(ctx, "division_id")
        round_id = int(_value(ctx, "round_id"))
        if division_id is None:
            facts = await round_facts_on(db, round_id)
            if facts is None:
                return
            division_id = facts.division_id
        await forecast_cleanup_service.forget_forecast_on(
            db, round_id, int(division_id), int(_value(ctx, "phase")),
            None if message_id is None else int(message_id),
            keep_notice_given=bool(
                _value(ctx, "clean_up", False) or _value(ctx, "keep_notice_given", False)
            ),
        )

    async def describe_delete(ctx: StepContext) -> str:
        phase = int(_value(ctx, "phase"))
        async with get_connection(ctx.db_path) as db:
            rnd = await weather_round_on(db, int(_value(ctx, "round_id")))
            recorded = None
            if _value(ctx, "message_id") is not None:
                cursor = await db.execute(
                    "SELECT channel_id FROM forecast_messages WHERE message_id = ?",
                    (int(_value(ctx, "message_id")),),
                )
                found = await cursor.fetchone()
                recorded = None if found is None else found["channel_id"]
        channel = standing_posts.posted_in(
            recorded, None if rnd is None else rnd.forecast_channel_id
        )
        where = "the forecast channel" if not channel else f"<#{channel}>"
        number = _value(ctx, "round_number", None) or (None if rnd is None
                                                       else rnd.facts.round_number)
        later = " a day after it" if _value(ctx, "clean_up", False) else ""
        return f"deleting the {_occasion(phase)} of round {number} in {where}{later}"

    async def plan_deletes(ctx: StepContext) -> StepResult:
        planned = await forecast_cleanup_service.forecast_deletes(
            ctx.db_path, round_id=_value(ctx, "round_id"), phases=_value(ctx, "phases"),
            clean_up=bool(_value(ctx, "clean_up", False)),
        )
        return StepResult(result={"planned": len(planned)}, then=planned)

    async def describe_plan(_ctx: StepContext) -> str:
        return "finding the forecasts to delete"

    return {
        DRAW_FORECAST: Step(
            DRAW_FORECAST, StepKind.SAVE, draw, still_due=draw_still_due, describe=describe_draw,
        ),
        POST_FORECAST: Step(
            POST_FORECAST, StepKind.ACT, post, still_due=post_still_due, describe=describe_post,
            record=record_post,
        ),
        DELETE_FORECAST: Step(
            DELETE_FORECAST, StepKind.DELETE, delete, describe=describe_delete,
            record=record_delete,
        ),
        DELETE_FORECAST_PART: _delete_forecast_part_step(),
        PLAN_FORECAST_DELETES: Step(
            PLAN_FORECAST_DELETES, StepKind.ACT, plan_deletes, describe=describe_plan,
        ),
    }


async def _active_payload(
    db: aiosqlite.Connection, round_id: int, phase: int
) -> dict[str, Any] | None:
    """The payload of the phase's active draw, or None where there is none."""
    cursor = await db.execute(
        "SELECT payload FROM phase_results "
        "WHERE round_id = ? AND phase_number = ? AND status = ? ORDER BY id DESC LIMIT 1",
        (round_id, phase, PhaseResultStatus.ACTIVE.value),
    )
    found = await cursor.fetchone()
    return None if found is None else json.loads(found["payload"])


def forecast_values(
    phase: int, payload: dict[str, Any] | None, first: dict[str, Any] | None
) -> ForecastValues:
    """The words of *phase*'s forecast, composed as the text composes them, for its picture.

    *payload* is the phase's own draw and *first* Phase 1's, whose likelihood of rain every phase
    carries. The picture draws these and reads nothing of weather's tables. A mystery round's
    notice (phase 0) is drawn from its template alone and carries none of them.
    """
    if phase == 0 or payload is None:
        return ForecastValues(description=PHASE_DESCRIPTIONS.get(phase, ""))
    rain = None if first is None or "rpc" not in first else format_rain_probability(first["rpc"])
    sessions: list[ForecastSession] = []
    for draw in payload.get("session_draws", ()) if phase >= 2 else ():
        slots = tuple(draw.get("slots", ())) if phase == 3 else ()
        sessions.append(ForecastSession(
            label=session_type_label(draw["session_type"]),
            weather_type=format_session_weather_type(draw["slot_type" if phase == 3 else "slot"]),
            slots=slots,
            summary=format_slot_sequence(list(slots)) if slots else None,
        ))
    return ForecastValues(
        description=PHASE_DESCRIPTIONS[phase], rain_probability=rain, sessions=tuple(sessions),
    )


def _doing(payload: dict[str, Any]) -> str:
    phase = int(payload["phase"])
    where = f"round {payload.get('round_number', '?')} in **{payload.get('division_name', '?')}**"
    if phase == 0:
        return f"posting the mystery round notice of {where}"
    return f"drawing the Phase {phase} forecast of {where}"


def forecast_change(
    *, now: Callable[[], datetime], drawing: ImageDrawing, seasons: SeasonService,
    modules: ModuleService,
) -> ChangeType:
    """`weather.forecast`: the bot's change that draws, posts and supersedes one phase's forecast,
    or posts a round called off its note in its first forecast's place. *seasons* and *modules* are
    what that note reads its division and the switch by (`notify_forecast_steps`).

    Not repeatable: a phase is done once, and its check drops a second request once it is.
    """

    async def check(ctx: CheckContext) -> Verdict:
        phase = int(ctx.payload["phase"])
        async with get_connection(ctx.db_path) as db:
            rnd = await weather_round_on(db, int(ctx.payload["round_id"]))
            weather_on = await weather_enabled_on(db)
        reason = _not_due(rnd, phase, weather_on, now(), posting=False)
        return Verdict.go() if reason is None else Verdict.not_due(reason)

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    def note_not_given_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        """The log channel's line for the note of a round called off that found no forecast
        channel set or that a league admin discarded, there being no command to reply to; none
        for a forecast, or for a note that was posted."""
        failures = not_notified(ctx)
        if not failures:
            return ()
        return (
            "WEATHER | cancellation note | NOT POSTED\n"
            f"  division: {ctx.payload.get('division_name', '?')}\n"
            f"  round: {ctx.payload.get('round_number', '?')}"
            + failure_log_lines(failures),
        )

    return ChangeType(
        kind=FORECAST,
        opening=(PlannedStep(DRAW_FORECAST),),
        steps={
            **forecast_steps(now=now, drawing=drawing),
            **notify_forecast_steps(modules=modules, seasons=seasons),
        },
        check=check,
        key=lambda payload: f"{FORECAST}:{payload['round_id']}:{payload['phase']}",
        doing=_doing,
        outcome=outcome,
        finished_lines=note_not_given_lines,
        tell_origin=tell_image_notices,
    )


@dataclass(frozen=True)
class ForecastAsked:
    """What `ask_forecast` asked: the *phase* asked (0 where a mystery round's phase 1 became its
    notice), the queue's *change* id, None where it dropped the ask as not due, and whether the
    round was *called_off*, in which case what the change posts is the note of its cancellation."""

    phase: int
    change: int | None
    called_off: bool = False


async def ask_forecast(
    queue: ChangeQueue, db_path: str, round_id: int, phase: int, lent: LentReply | None = None
) -> ForecastAsked | None:
    """Ask the queue to draw, post and supersede *phase* of *round_id*, as its timer does, and
    return what was asked; None where nothing was.

    The mystery rule is weather's: a mystery round's phase 1 is asked as its notice (phase 0),
    and its phases 2 and 3 asked of nothing. A round that is not there asks nothing either. The
    change's check drops a request that is no longer due (a format amended meanwhile, a phase
    done, a race run). *lent* is the reply of the `/test-mode advance` asking, which the change
    adds its picture's notices to.
    """
    async with get_connection(db_path) as db:
        facts = await round_facts_on(db, round_id)
    if facts is None:
        log.error("Forecast: round_id=%s not found — nothing asked of the queue.", round_id)
        return None
    if facts.format == RoundFormat.MYSTERY:
        if phase not in (0, 1):
            log.info(
                "Phase %s of mystery round %s has no forecast — nothing asked of the queue.",
                phase, round_id,
            )
            return None
        phase = 0
    payload = {
        "round_id": round_id, "phase": phase, "division_name": facts.division_name,
        "round_number": facts.round_number,
    }
    change = await queue.ask(
        FORECAST, payload, what=_doing(payload), origin=ChangeOrigin.BOT, lent=lent
    )
    return ForecastAsked(phase, change, called_off(facts))


def _clean_up_doing(payload: dict[str, Any]) -> str:
    """How the clean-up is named: by the forecasts standing when it was asked (`standing`)."""
    return (
        f"deleting {forecasts_named(payload.get('standing', ()))} of round "
        f"{payload.get('round_number', '?')} in **{payload.get('division_name', '?')}** a day "
        f"after it"
    )


def forecast_clean_up_change(*, now: Callable[[], datetime], drawing: ImageDrawing) -> ChangeType:
    """`weather.forecast.clean_up`: the bot's change that deletes a round's forecast a day after its
    race, whichever of Phases 1 to 3 still stands (a Phase 3 never posted leaves Phase 2 standing),
    a mystery round's notice or an invalidation notice, one `delete_forecast` job for each, planned
    by `plan_forecast_deletes`. A notice is taken down as a forecast is, and the round stays owed
    no notice again (the job keeps `mystery_notice_given`). A round called off, or
    of a division called off, is owed none; a round that ended cancelled because every session was
    entered as not held (`rounds.not_held`) is owed it as any round is, its forecasts having
    stood until then.

    Not repeatable: a second request for a round still waiting is dropped by the queue's own
    rule, and one after the forecast is deleted finds nothing recorded and is not due.
    """

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            facts = await round_facts_on(db, int(ctx.payload["round_id"]))
            weather_on = await weather_enabled_on(db)
            recorded = facts is not None and any([
                await _recorded(db, int(ctx.payload["round_id"]), phase)
                for phase in CLEAN_UP_PHASES
            ])
        if facts is None:
            return Verdict.not_due(Lapse.GONE.value)
        if (
            facts.status == RoundStatus.CANCELLED and not facts.not_held
        ) or facts.division_status == DivisionStatus.CANCELLED:
            return Verdict.not_due(Lapse.CANCELLED.value)
        if not weather_on:
            return Verdict.not_due(Lapse.OFF.value)
        if not recorded:
            return Verdict.not_due(
                "no forecast, mystery round notice or invalidation notice is recorded")
        return Verdict.go()

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    return ChangeType(
        kind=FORECAST_CLEAN_UP,
        opening=(PlannedStep(PLAN_FORECAST_DELETES),),
        steps=forecast_steps(now=now, drawing=drawing),
        check=check,
        key=lambda payload: f"{FORECAST_CLEAN_UP}:{payload['round_id']}",
        doing=_clean_up_doing,
        outcome=outcome,
    )


async def _recorded(db: aiosqlite.Connection, round_id: int, phase: int) -> bool:
    """Whether a forecast of *phase* is recorded for *round_id*."""
    cursor = await db.execute(
        "SELECT 1 FROM forecast_messages WHERE round_id = ? AND phase_number = ? LIMIT 1",
        (round_id, phase),
    )
    return await cursor.fetchone() is not None


@dataclass(frozen=True)
class CleanUpAsked:
    """What `ask_forecast_clean_up` asked: the phases *standing* that it names, and the queue's
    *change* id, None where it dropped the ask as not due."""

    standing: list[int]
    change: int | None


async def ask_forecast_clean_up(
    queue: ChangeQueue, db_path: str, round_id: int
) -> CleanUpAsked | None:
    """Ask the queue to delete the forecast of *round_id* that still stands (Phase 1 to 3, a
    mystery round's notice or an invalidation notice), as its
    timer does a day after the race, and return what was asked; None where nothing was. A round
    that is not there asks nothing; the change's check drops a request that is no longer due. The
    phases standing as it is asked (`standing`) name the change; the jobs delete what stands when
    they run."""
    async with get_connection(db_path) as db:
        facts = await round_facts_on(db, round_id)
        standing = [
            phase for phase in CLEAN_UP_PHASES if await _recorded(db, round_id, phase)
        ]
    if facts is None:
        log.error("Forecast clean-up: round_id=%s not found — nothing asked of the queue.",
                  round_id)
        return None
    payload = {
        "round_id": round_id, "phases": list(CLEAN_UP_PHASES), "clean_up": True,
        "standing": standing,
        "division_name": facts.division_name,
        "round_number": facts.round_number,
    }
    change = await queue.ask(FORECAST_CLEAN_UP, payload, what=_clean_up_doing(payload),
                             origin=ChangeOrigin.BOT)
    return CleanUpAsked(standing, change)


@dataclass(frozen=True)
class TimerCallbacks:
    """The handlers the scheduler fires for weather: each phase's and the clean-up's. Each takes a
    round id and asks the change queue."""

    phases: Mapping[int, Callable[[int], Awaitable[None]]]
    clean_up: Callable[[int], Awaitable[None]]


def timer_callbacks(queue: ChangeQueue, db_path: str) -> TimerCallbacks:
    """The callbacks the scheduler fires for weather, each asking *queue* as its timer does.

    Handed the queue rather than reading it off the bot [ARC-LAY-036]. A mystery round's phase
    1 timer asks for its notice, by the mystery rule in `ask_forecast`; its phases 2 and 3 ask
    for nothing.
    """

    def _phase(phase: int) -> Callable[[int], Awaitable[None]]:
        async def fire(round_id: int) -> None:
            await ask_forecast(queue, db_path, round_id, phase)

        return fire

    async def clean_up(round_id: int) -> None:
        await ask_forecast_clean_up(queue, db_path, round_id)

    return TimerCallbacks(
        phases={1: _phase(1), 2: _phase(2), 3: _phase(3)},
        clean_up=clean_up,
    )


def advance_steps(queue: ChangeQueue, db_path: str) -> dict[str, AdvanceStep]:
    """The step `/test-mode advance` runs for each of weather's kinds of round job: the three
    phases and the clean-up, each asking *queue* as its timer does (`ask_forecast`,
    `ask_forecast_clean_up`), early.

    The mystery rule is `ask_forecast`'s: a round's `weather_p1` step is its notice where its
    format is mystery and Phase 1 otherwise, so that a notice found from the job store and one
    found from database state reach the same step. A fault is named as the entry names its step:
    the notice (phase number 0), or the phase and its track. Each step's words, and the change it
    asks, are what advance has always said and asked.
    """

    def phase_step(phase: int) -> AdvanceStep:
        async def step(entry: PhaseEntry, lent: LentReply) -> AdvanceOutcome:
            division, number = entry["division_name"], entry["round_number"]
            notice = entry["phase_number"] == 0
            try:
                asked = await ask_forecast(queue, db_path, entry["round_id"], phase, lent)
            except Exception as exc:  # noqa: BLE001 — named by the command, which reports it
                if notice:
                    raise AdvanceStepFailed("the Mystery Round notice") from exc
                raise AdvanceStepFailed(f"Phase {phase}", track=entry["track_name"]) from exc
            if asked is not None and asked.called_off:
                # A round called off is owed the note of its cancellation in the forecast's place.
                if asked.change is None:
                    return AdvanceOutcome.not_due(
                        f"📢 The **cancellation note** for **{division}** — "
                        f"**Round {number}** was not due."
                    )
                return AdvanceOutcome.asked(
                    f"📢 The **cancellation note** for **{division}** — **Round {number}** is on "
                    f"the change queue: it goes to the forecast channel as soon as the queue "
                    f"reaches it.",
                    f"  phase: cancellation note\n  division: {division}\n  round: {number}",
                )
            if asked is not None and asked.phase == 0:
                if asked.change is None:
                    return AdvanceOutcome.not_due(
                        f"🔮 The **Mystery Round notice** for **{division}** — "
                        f"**Round {number}** was not due: its race has been run."
                    )
                return AdvanceOutcome.asked(
                    f"🔮 The **Mystery Round notice** for **{division}** — **Round {number}** "
                    f"is on the change queue: it goes to the division forecast channel as soon "
                    f"as the queue reaches it.",
                    f"  phase: Mystery Round notice\n  division: {division}\n"
                    f"  round: {number}",
                )
            if asked is None or asked.change is None:
                # The forecast's check dropped it (A25): its race has been run. Nothing is on the
                # queue.
                return AdvanceOutcome.not_due(
                    f"⏩ **Phase {phase}** for **{division}** — **Round {number}** was not due: "
                    f"its race has been run."
                )
            return AdvanceOutcome.asked(
                f"⏩ **Phase {phase}** for **{division}** — **{entry['track_name']}** is on the "
                f"change queue: its forecast goes to the forecast channel and its calculation "
                f"to the log channel as soon as the queue reaches it.",
                f"  phase: {phase}\n  division: {division}\n  track: {entry['track_name']}\n"
                f"  round: {number}",
            )

        return step

    async def clean_up(entry: PhaseEntry, lent: LentReply) -> AdvanceOutcome:
        division, number = entry["division_name"], entry["round_number"]
        try:
            asked = await ask_forecast_clean_up(queue, db_path, entry["round_id"])
        except Exception as exc:  # noqa: BLE001 — named by the command, which reports it
            raise AdvanceStepFailed("the forecast cleanup") from exc
        if asked is None or asked.change is None:
            return AdvanceOutcome.not_due(
                f"🧹 The **forecast cleanup** for **{division}** — **Round {number}** was not "
                f"due: no forecast stands."
            )
        return AdvanceOutcome.asked(
            f"🧹 The **forecast cleanup** for **{division}** — **Round {number}** is on the "
            f"change queue: it deletes {forecasts_named(asked.standing)} as soon as the queue "
            f"reaches it.",
            f"  phase: cleanup\n  division: {division}\n  round: {number}",
        )

    return {
        "weather_p1": phase_step(1), "weather_p2": phase_step(2), "weather_p3": phase_step(3),
        "cleanup": clean_up,
    }


def _named_whole(result: Mapping[str, Any], where: str) -> tuple[str, str, str]:
    """How a discarded deletion of a forecast counts what it left: the clause that counts its
    messages, "it" or "them", and where they stand. *where* is the one message's place, kept for a
    forecast in one message; one whose refusal kept several (`_parts_standing`) names each."""
    links = [str(each) for each in result.get("links") or ()]
    if len(links) < 2:
        return "", "it", where
    return f", in {len(links)} messages,", "them", ", ".join(links)


def forecast_failure(view: StepView, _steps: Sequence[StepView]) -> tuple[str, str] | None:
    """What a league admin's discard of one of weather's jobs leaves, as a core outcome names it:
    the thing and what to do, or None for a job that is not weather's.

    Handed to core's amendment through its hooks, so that it names a discarded weather job without
    importing weather; *_steps* is every job of the change, which weather's words never read. A
    discarded draw is made when the bot next starts, while its round is still to be run; a
    discarded post leaves the draw standing in the log channel and nothing to post it again; a
    discarded deletion of a forecast is left to delete by hand, by its link, or by the link of every
    message where one posted in parts was refused before any part was deleted, as is a part of any
    forecast posted in parts, which a `DELETE_FORECAST` plans for each part before the last; a
    discarded notice that the forecasts no longer stand is not posted again, and the clean-up a day
    after the round is made when the bot next starts.

    A mystery round's notice (phase 0) is no forecast and no draw, and has words of its own: one
    whose recording was discarded is posted when the bot next starts, while the round is still to
    be run, and one whose post was discarded is posted by nothing."""
    result = view.result or {}
    phase = view.payload.get("phase", result.get("phase"))
    occasion = f"Phase {phase} forecast" if phase else "mystery round notice"
    if view.name in (DRAW_FORECAST, RERUN_PHASE) and phase == 0:
        return (occasion, "not posted, and a league admin discarded it; it is posted when the bot "
                "next starts, while the round is still to be run")
    if view.name == POST_FORECAST and phase == 0:
        return (occasion, "not posted, and a league admin discarded it; nothing posts it again")
    if view.name == DRAW_FORECAST:
        return (occasion, "not drawn, and a league admin discarded it; it is drawn when the bot "
                "next starts, while the round is still to be run")
    if view.name == POST_FORECAST:
        return (occasion, "drawn but not posted, and a league admin discarded it; the draw "
                "stands in the log channel, and nothing posts it again")
    if view.name == DELETE_FORECAST:
        phase = result.get("phase", phase)
        where = (
            f"https://discord.com/channels/{result['guild_id']}/{result['channel_id']}/"
            f"{result['message_id']}"
            if "guild_id" in result and "message_id" in result
            else f"message {result.get('message_id')} in <#{result.get('channel_id')}>"
        )
        in_parts, them, where = _named_whole(result, where)
        if view.payload.get("clean_up"):
            what = f"the {_occasion(phase)}{in_parts} could not be deleted a day after the round"
        elif phase in (0, INVALIDATION_NOTICE):
            what = f"the {_occasion(phase)}{in_parts} could not be deleted"
        else:
            which = "superseded" if view.payload.get("superseded") else "withdrawn"
            what = f"the {which} Phase {phase} forecast{in_parts} could not be deleted"
        return ("forecast channel",
                f"{what}, and a league admin discarded it; delete {them} by hand ({where})")
    if view.name == NOTIFY_INVALIDATION:
        return ("forecast channel", "the notice that its forecasts no longer stand could not be "
                "posted, and a league admin discarded it")
    if view.name == RERUN_PHASE:
        return (f"Phase {view.payload.get('phase')} forecast",
                "not drawn, and a league admin discarded it; it is drawn when the bot next "
                "starts, while the round is still to be run")
    if view.name == CLEAN_UP_FORECAST:
        standing = view.payload.get("standing", ())
        several = len(set(standing)) > 1
        return ("forecast channel",
                f"{forecasts_named(standing)} {'were' if several else 'was'} not deleted a day "
                f"after the round, and a league admin discarded it; "
                f"{'they are' if several else 'it is'} deleted when the bot next starts")
    if view.name == DELETE_FORECAST_PART:
        where, them = standing_posts.left_behind(view)
        # A replaced invalidation notice is deleted by this job too, and whole.
        of = "" if view.payload["what"] == _occasion(INVALIDATION_NOTICE) else "a part of "
        return ("forecast channel", f"{of}the {view.payload['what']} could not be "
                f"deleted, and a league admin discarded it; delete {them} by hand ({where})")
    return None


async def amendment_clean_ups(
    db: aiosqlite.Connection, round_id: int, *, rnd: Round, now: Callable[[], datetime],
    **_context: Any,
) -> tuple[PlannedStep, ...]:
    """The clean-up of the round's forecast a day after the round, planned where that day has
    come and a forecast stands (whichever of Phases 1 to 3, a mystery round's notice or an
    invalidation notice), named by what stands. Read on *db*. Subscribed to core's
    `round_clean_ups_due`."""
    if clean_up_moment(rnd.scheduled_at) > now():
        return ()
    cursor = await db.execute(
        "SELECT DISTINCT phase_number FROM forecast_messages "
        "WHERE round_id = ? AND phase_number IN (?, ?, ?, ?, ?) "
        "ORDER BY phase_number",
        (round_id, *CLEAN_UP_PHASES),
    )
    standing = [int(row["phase_number"]) for row in await cursor.fetchall()]
    if not standing:
        return ()
    return (PlannedStep(CLEAN_UP_FORECAST, {"phases": list(CLEAN_UP_PHASES),
                                            "clean_up": True, "standing": standing}),)


def forecast_kept(view: StepView) -> str | None:
    """The line for a forecast whose deletion a league admin discarded at a season's end, with its
    link where the job kept one, or every message's where one posted in parts was refused before any
    part was deleted: it stands in its channel, to be deleted by hand. A mystery round's
    notice is named the mystery round notice, never a Phase 0 forecast. None for a deletion a
    cancellation planned for a division it told, which carries a `call_target`: core names that
    one under Not notified, and it is not named twice."""
    if "call_target" in view.payload:
        return None
    result = view.result or {}
    message = result.get("message_id", view.payload.get("message_id"))
    if "guild_id" in result and message is not None:
        where = f"https://discord.com/channels/{result['guild_id']}/{result['channel_id']}/{message}"
    else:
        where = f"message {message} in <#{result.get('channel_id')}>"
    phase = view.payload.get("phase", result.get("phase"))
    in_parts, them, where = _named_whole(result, where)
    return (
        f"The {_occasion(phase)} of round {view.payload.get('round_number', '?')}{in_parts} could "
        f"not be deleted: delete {them} by hand ({where})."
    )


async def test_mode_flushed_on(
    _db: aiosqlite.Connection, *, only_in_test_mode: bool = False
) -> tuple[PlannedStep, ...]:
    """The job that clears the forecasts posted under test mode, handed back to a change that
    switches test mode off. *only_in_test_mode* is the flag of a change that plans it before the
    save that switches test mode off (a season's abort): the job then reads, as it comes up, that
    test mode is still on, and clears nothing where it is not. Subscribed to core's
    `test_mode_flushed`."""
    return (PlannedStep(FLUSH_FORECASTS, {"only_in_test_mode": True} if only_in_test_mode else {}),)


def _flush_forecasts_step() -> Step:
    """`flush_forecasts`, an ACT: plans a `delete_forecast` for each forecast posted, so that a
    refusal of one stops the queue there, in the words a season's end gives a flush left undone.

    A forecast, by its message, that the same change has already planned a deletion for is skipped:
    a season's cancellation plans one for each standing in a division it tells, and one a league
    admin discarded keeps its record, so planning it again would stop the queue a second time for
    the same message and name it twice."""

    async def flush(ctx: StepContext) -> StepResult:
        already = {
            int(step.payload["message_id"])
            for step in ctx.steps
            if step.name == DELETE_FORECAST and step.payload.get("message_id") is not None
        }
        planned = tuple(
            job for job in await forecast_cleanup_service.forecast_deletes(ctx.db_path)
            if int(job.payload["message_id"]) not in already
        )
        return StepResult(result={"planned": len(planned)}, then=planned)

    async def still_due(ctx: StepContext) -> bool:
        if not ctx.step_payload.get("only_in_test_mode"):
            return True
        async with get_connection(ctx.db_path) as db:
            return await test_mode_on(db)

    async def describe(_ctx: StepContext) -> str:
        return "clearing the forecasts posted under test mode"

    return Step(
        FLUSH_FORECASTS, StepKind.ACT, flush, still_due=still_due, describe=describe,
        not_done=lambda _view: FORECASTS_KEPT,
    )


def season_end_steps(
    *, now: Callable[[], datetime], drawing: ImageDrawing, line_prefix: str | None = None
) -> dict[str, Step]:
    """The jobs weather defines for a season's end, by name: the deletion of a forecast
    (`DELETE_FORECAST`) and of a forecast's earlier part (`DELETE_FORECAST_PART`), and the
    `flush_forecasts` that plans a deletion for each forecast posted under test mode. *now* is the queue's clock and *drawing* the image module's; *line_prefix* is the closing line some changes
    write, which a forecast's deletion has no use for. A deletion a league admin discards is named
    by the step's own words (`forecast_kept`; a part's by `standing_posts.not_deleted`), save one a
    cancellation's notices planned, which core names by its `call_target`. Subscribed to core's
    `season_end_steps`."""
    steps = forecast_steps(now=now, drawing=drawing)
    return {
        FLUSH_FORECASTS: _flush_forecasts_step(),
        DELETE_FORECAST: dataclasses.replace(steps[DELETE_FORECAST], not_done=forecast_kept),
        DELETE_FORECAST_PART: steps[DELETE_FORECAST_PART],
    }


def cancellation_steps(*, now: Callable[[], datetime], drawing: ImageDrawing) -> dict[str, Step]:
    """The jobs weather defines for a cancellation, by name: the deletion of a forecast
    (`DELETE_FORECAST`) and of a forecast's earlier part (`DELETE_FORECAST_PART`), which the notice
    hook plans for each forecast standing in a division told. *now* is the queue's clock and
    *drawing* the image module's. Subscribed to core's `cancellation_steps`; a discarded deletion
    the hook planned is named by core from the job's own `call_target`. The deletion carries the
    same `not_done` as at a season's end (`forecast_kept`), because a season's cancellation merges
    these steps after `season_end_steps` and a bare step here would replace the one that names a
    test-mode forecast's discarded deletion."""
    steps = forecast_steps(now=now, drawing=drawing)
    return {
        DELETE_FORECAST: dataclasses.replace(steps[DELETE_FORECAST], not_done=forecast_kept),
        DELETE_FORECAST_PART: steps[DELETE_FORECAST_PART],
    }


def amendment_steps(
    *, now: Callable[[], datetime], drawing: ImageDrawing, seasons: SeasonService,
    modules: ModuleService,
) -> dict[str, Step]:
    """The jobs weather defines for an amendment, by name: a forecast's own jobs, the draw and the
    deletion named for what the amendment does with them, and the three the amendment plans
    through weather: the notice that the forecasts no longer stand (`NOTIFY_INVALIDATION`), the
    draw of a phase now due (`RERUN_PHASE`) and the deletion of the forecast a day after the round
    (`CLEAN_UP_FORECAST`, a forecast's planning of its deletions under the amendment's name for
    it). *now* is the queue's clock, *drawing* is the image module's, *seasons* names the round by the number it bears when a job
    is described, and *modules* says whether weather is on. Subscribed to core's
    `amendment_steps`."""
    defined = forecast_steps(now=now, drawing=drawing)

    def named(text: str) -> Callable[[StepContext], Awaitable[str]]:
        return named_now(seasons, text)

    async def weather_on(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    async def describe_forecast_delete(ctx: StepContext) -> str:
        if ctx.step_payload.get("clean_up"):
            return (
                f"deleting the {_occasion(ctx.step_payload['phase'])} of round "
                f"{await round_number_now(seasons, ctx)} in **{ctx.payload['division_name']}** a "
                f"day after it"
            )
        if ctx.step_payload.get("superseded"):
            return (
                f"deleting the superseded Phase {ctx.step_payload['phase']} forecast of round "
                f"{await round_number_now(seasons, ctx)} in **{ctx.payload['division_name']}**"
            )
        phase = ctx.step_payload["phase"]
        if phase in (0, INVALIDATION_NOTICE):
            return await named(
                f"deleting the {_occasion(phase)} of round {{number}} in **{{division}}**"
            )(ctx)
        return await named("deleting a withdrawn forecast of round {number} in **{division}**")(ctx)

    async def describe_clean_up(ctx: StepContext) -> str:
        """The clean-up a day after the round, named by the forecasts standing when it was planned
        (`standing`), never by a phase that is not."""
        return (
            f"deleting {forecasts_named(ctx.step_payload.get('standing', ()))} of round "
            f"{await round_number_now(seasons, ctx)} in **{ctx.payload['division_name']}** a day "
            f"after it"
        )

    async def describe_draw(ctx: StepContext) -> str:
        """The draw of a phase the amendment makes at once, and the job that plans it, each
        naming its phase, or the mystery round's notice (phase 0), which is drawn by nobody."""
        phase = ctx.step_payload.get("phase", ctx.payload.get("phase"))
        if phase == 0:
            return await named(
                "recording the mystery round notice of round {number} in **{division}**"
            )(ctx)
        return (
            f"drawing the Phase {phase} forecast of round {await round_number_now(seasons, ctx)} "
            f"in **{ctx.payload['division_name']}** now"
        )

    async def notify_invalidation(ctx: StepContext) -> StepResult:
        """Tell the division's forecast channel that its forecasts no longer stand, naming the
        round and what the amendment changed, beginning with a mention of the division's role and
        notifying that role alone (nobody where it has none). The round, its division and the
        channel are read as the step runs, and what changed is what the save kept (`changed`). An
        updated forecast is promised only where one will follow: none for a mystery round, and
        nothing is said of one once the race has passed. A channel never set is done and unnamed;
        one set and gone, or a send Discord refuses, stops the queue.

        The notice is a standing post (`record_invalidation`): a copy left by a try whose record
        failed is removed first, and a notice already standing is read before the send and its
        deletion planned after, so that a refused post leaves it up."""
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        division_id = int(ctx.payload["division_id"])
        async with get_connection(ctx.db_path) as db:
            channels = await forecast_channels_on(db, [division_id])
            division = await division_on(db, division_id)
            cursor = await db.execute(
                "SELECT message_id, message_ids, channel_id FROM forecast_messages "
                "WHERE round_id = ? AND division_id = ? AND phase_number = ?",
                (int(ctx.payload["round_id"]), division_id, INVALIDATION_NOTICE),
            )
            standing = await cursor.fetchone()
        if division_id not in channels or division is None:
            raise LookupError(f"division {ctx.payload['division_id']} is no longer there")
        rnd = await seasons.get_round(int(ctx.payload["round_id"]))
        if rnd is None:
            raise LookupError(f"round {ctx.payload['round_id']} is no longer there")
        follows: str | None = None
        if rnd.scheduled_at > now():
            follows = (
                NO_UPDATE_FOLLOWS if rnd.format == RoundFormat.MYSTERY else UPDATE_FOLLOWS
            )
        role_id = division.mention_role_id
        forecast_channel_id = channels[division_id]
        if not forecast_channel_id:
            return StepResult(result={"unset": True})
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise GuildUnavailable("the league's server is not in the cache")
        channel = guild.get_channel(int(forecast_channel_id))
        if channel is None:
            raise StepFailedOnDiscord(
                f"the channel <#{forecast_channel_id}> is no longer on the server"
            )
        try:
            sent = await post_standing(
                channel,
                invalidation_message(
                    round_label(rnd.round_number, rnd.track_name),
                    ctx.step_payload.get("changed", []), follows, role_id,
                ),
                mentions=_role_mentions(role_id),
            )
        except discord.HTTPException as exc:
            raise StepFailedOnDiscord(
                f"the message could not be posted to <#{forecast_channel_id}>: {exc}"
            ) from exc
        then = () if standing is None else standing_posts.replaced(
            int(forecast_channel_id),
            json.loads(standing["message_ids"] or "[]") or int(standing["message_id"]), sent,
            what=_occasion(INVALIDATION_NOTICE), division_name=division.name,
            name=DELETE_FORECAST_PART, old_channel_id=standing["channel_id"],
        )
        return StepResult(
            result={"new": sent, "channel_id": int(forecast_channel_id)}, then=then,
        )

    async def record_invalidation(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        """Record the notice as the round's standing one, in the save that marks it posted;
        nothing where no channel is set, none being posted."""
        if "new" not in result.result:
            return
        sent = [int(each) for each in result.result["new"]]
        await forecast_store.record_forecast(
            db, int(ctx.payload["round_id"]), int(ctx.payload["division_id"]),
            INVALIDATION_NOTICE, sent[-1], now=now(),
            channel_id=int(result.result["channel_id"]), message_ids=sent,
        )

    async def phase_still_due(ctx: StepContext) -> bool:
        """A phase is drawn at once only while weather is on and the phase is still due as the
        round stands when this job runs (`phases_due`): not drawn yet, its horizon passed and the
        race still ahead. A mystery round's notice (phase 0) is judged so too: its round still a
        mystery round and the notice not given. A job before it can stop and be retried after the
        race, and a forecast for a round already raced is no forecast (owner, 2026-10-09)."""
        if not await modules.is_enabled(SWITCH_KEY):
            return False
        rnd = await seasons.get_round(int(ctx.payload["round_id"]))
        if rnd is None:
            return False
        weather = await windows_kept_or_read(judge_kept(ctx.steps), ctx.db_path)
        async with get_connection(ctx.db_path) as db:
            drawn = (await phases_drawn_on(db, [rnd.id])).get(rnd.id, PhasesDrawn({}))
        return int(ctx.step_payload["phase"]) in phases_due(rnd, weather, now(), drawn=drawn)

    async def rerun_phase(ctx: StepContext) -> StepResult:
        """Plan the draw of a phase whose horizon has already passed, by the amended moment or while
        the amendment stood stopped, or a mystery round's owed notice (phase 0), where it is still
        due when the job runs (`phase_still_due`).
        The draw, its post and the deletion of the forecast it supersedes are jobs of the
        amendment's own, in that order, before the next phase's: Discord refusing the post or the
        deletion stops the queue (owner, 2026-10-10)."""
        phase = int(ctx.step_payload["phase"])
        return StepResult(
            result={"phase": phase},
            then=(PlannedStep(DRAW_FORECAST, {"round_id": int(ctx.payload["round_id"]),
                                              "phase": phase}),),
        )

    return {
        **defined,
        DRAW_FORECAST: dataclasses.replace(defined[DRAW_FORECAST], describe=describe_draw),
        DELETE_FORECAST: dataclasses.replace(
            defined[DELETE_FORECAST], describe=describe_forecast_delete
        ),
        NOTIFY_INVALIDATION: Step(
            NOTIFY_INVALIDATION, StepKind.ACT, notify_invalidation, still_due=weather_on,
            describe=named("telling **{division}** its forecasts no longer stand"),
            record=record_invalidation,
        ),
        RERUN_PHASE: Step(
            RERUN_PHASE, StepKind.ACT, rerun_phase, still_due=phase_still_due,
            describe=describe_draw,
        ),
        CLEAN_UP_FORECAST: dataclasses.replace(
            defined[PLAN_FORECAST_DELETES], name=CLEAN_UP_FORECAST, still_due=weather_on,
            describe=describe_clean_up,
        ),
    }
