"""The check-in calls standing, their pictures drawn again when the pictures' dates are restyled (#829).

Attendance's part of the hook `picture_dates_restyled`: where the time zone, the clock format or
the date format the pictures draw their dates in has changed, each check-in call standing in a
division's check-in channel that carries a picture has the picture drawn again, on the same
message. The check-in graphic draws the round's date and its deadline, so it is the one static
graphic a restyle makes stale [ATT-CAL-071].
**A switch of the calendar output is no restyle of it**, so the hook's other cause
plans nothing.

**The swap is the graphic's second call site**, reached from the image settings and from no button,
no answer and no deadline: the message is edited with the new picture as its only attachment and
nothing else, so its embed, its buttons and every answer stay as they are, and the call keeps its
place in the channel. It is done before the call's deadline and after it alike, a call standing
until its clean-up. It is asked of the calls with a picture alone, judged when the job runs from
the message itself, and only while the check-in picture output is on (`check_in_wanted`): a call
posted as text has no picture to be stale, and one posted while the output was on is left alone
once it is off, as every static graphic is left standing.

**A call whose season is completed or cancelled is left alone** (#886). A call stays on record until
its clean-up, a day after its round, which can be later than its season's end, and no restyle
touches an archive. The plan leaves such a call out, and the job judges it again as it runs: a
season's completion already waiting in the queue when the restyle is asked runs before the swap
does.

**A picture that cannot be drawn again leaves the old one, and the log says so**, naming the call
as the image notices do (the call's round, season and division). Where Discord
refuses to hand over the message or to take the edit is no such failure: it is a post like any
other, **the job stops the league's lane for a Retry or a Discard** [ARC-CHG-023], and the old
picture stands meanwhile. A call whose message is gone is passed over (an `EDIT` step completes
where the message is not found).

**The notices also reach the reply to the setting** ([IMG-PST-025], [IMG-PST-028]): the job's
result names its pictures and the line holding their notices, the line saying that the old picture
stands going ahead of it.

**What the picture had to say is kept with a stop** (`StepResult.drawn`, or the stop's own
result), for a Discard to tell. A try draws the picture again, so a retry tells the new picture's
notices alone and keeps nothing of the earlier one; a try that ends with nothing to draw, the call
or its channel gone, its season over or its picture missing, hands back what was kept, less any
reason a stop has given. That the old picture stands is never kept: only the try that finds it
standing and cannot draw another says so.

The jobs are `swap_check_in_picture`, asked by core's change (`dated_pictures`) on the league's
lane; this module plans them, and defines the step handed back through
`picture_dates_restyled_steps`.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import discord

from leaguebot.attendance.models.switch import SWITCH_KEY
from leaguebot.attendance.services.check_in import rsvp_service
from leaguebot.attendance.services.check_in.check_in_changes import (
    call_row,
    scheduled_at_of,
    season_over,
)
from leaguebot.core.models.fault_source import FaultWords, source_of
from leaguebot.core.models.round import RoundFormat
from leaguebot.core.services.modules.dated_pictures import RESTYLED
from leaguebot.core.services.modules.image_drawing import why_not_drawn
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    PictureMissed,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    TextOutcome,
)
from leaguebot.framework.services.posting.notice_handler import edit_notice
from leaguebot.framework.services.queue.change_types import Step, StepContext
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS
from leaguebot.framework.utils.log_lines import (
    PictureLines,
    framed_picture_lines,
    job_notice_lines,
    unposted_picture_lines,
)

if TYPE_CHECKING:
    from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.image.services.render.image_drawing import ImageDrawing

#: The job that draws one standing call's picture again.
SWAP_CHECK_IN_PICTURE = "swap_check_in_picture"


def _named(season_number: Any, division_name: str, round_number: Any) -> str:
    """The call as the image notices name it: "check-in call of round 3 in Season 3 **Pro**", the
    season left out where its number is unknown."""
    season = f"Season {season_number} " if season_number is not None else ""
    return f"check-in call of round {round_number} in {season}**{division_name}**"


def check_in_restyled(
    modules: "ModuleService", drawing: "ImageDrawing"
) -> Callable[[str, str], Awaitable[list[PlannedStep]]]:
    """The subscriber of `picture_dates_restyled`, handed the module service and the image module's
    drawing: one `swap_check_in_picture` job for each check-in call standing in a season
    neither completed nor cancelled, none where the cause is not a restyle, attendance is off or
    the league draws no check-in picture."""

    async def plan(db_path: str, cause: str) -> list[PlannedStep]:
        if cause != RESTYLED or not await modules.is_enabled(SWITCH_KEY):
            return []
        if not await drawing.check_in_wanted():
            return []
        planned: list[PlannedStep] = []
        async with get_connection(db_path) as db:
            cursor = await db.execute(
                "SELECT round_id, division_id, message_id, channel_id FROM rsvp_embed_messages "
                "WHERE message_id IS NOT NULL AND channel_id IS NOT NULL "
                "ORDER BY round_id, division_id"
            )
            for row in await cursor.fetchall():
                call = await call_row(db, row["round_id"])
                if call is None or season_over(call):
                    continue
                planned.append(PlannedStep(SWAP_CHECK_IN_PICTURE, {
                    "round_id": row["round_id"], "division_id": row["division_id"],
                    "message_id": row["message_id"], "channel_id": row["channel_id"],
                    "round_number": call["round_number"], "division_name": call["division_name"],
                }))
        return planned

    return plan


def check_in_restyled_steps(
    service: "AttendanceService", drawing: "ImageDrawing"
) -> Callable[[], dict[str, Step]]:
    """The subscriber of `picture_dates_restyled_steps`: the definition of the job above, handed
    attendance's service and the image module's drawing."""

    async def swap(ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        round_id = int(payload["round_id"])
        async with get_connection(ctx.db_path) as db:
            row = await call_row(db, round_id)
        channel = as_text_channel(ctx.bot.get_channel(int(payload["channel_id"])))
        if row is None or channel is None:
            return _ended(ctx, "gone")
        if season_over(row):
            return _ended(ctx, "season_over")
        message = await channel.fetch_message(int(payload["message_id"]))
        if not message.attachments:
            return _ended(ctx, "no_picture")
        what = _named(row["season_number"], row["division_name"], row["round_number"])
        faults: list[str] = []
        attachment, drawn = await rsvp_service._checkin_attachment(
            drawing,
            service,
            division_id=row["division_id"],
            division_name=row["division_name"],
            division_tier=row["division_tier"],
            season_number=row["season_number"],
            round_number=row["round_number"],
            round_format=RoundFormat(row["format"]),
            scheduled_at=scheduled_at_of(row),
            track_name=row["track_name"],
            race_name=row["track_gp_name"],
            country_name=row["track_country"],
            faults=faults,
            then="the picture is drawn again with the next restyle of the dates",
        )
        try:
            if attachment is None:
                missed = _not_redrawn(ctx, what, faults, drawn)
                # That the old picture stands is written by this try alone and never kept: by
                # the time of a later one the call or its picture may be gone.
                stands = job_notice_lines(ctx.named, ctx.what, (
                    f"⚠️ Check-in call image — {what}: the picture could not be drawn. The old "
                    "picture stands.",
                ))
                return StepResult(
                    result={"kept": True, **missed.result()},
                    lines=(*stands, *missed.lines),
                    linked=None if missed.linked is None else len(stands) + missed.linked,
                    drawn=missed.drawn(),
                )
            pictured = framed_picture_lines(ctx.named, ctx.what, drawn, label="check-in call")
            try:
                await edit_notice(
                    message, mentions=discord.AllowedMentions.none(), attachments=[attachment]
                )
            except discord.NotFound:
                raise  # a call gone completes the job (`StepKind.EDIT`)
            except UPLOAD_FAULTS as exc:
                # A result of its own, empty where this picture said nothing, so that an
                # earlier try's is not kept in its place.
                raise pictured.missing(
                    PictureMissed(label=what, why=None, text=TextOutcome.REDRAWN)
                ).carried_by(StepFailedOnDiscord(
                    f"the picture of the call could not be swapped: "
                    f"{str(exc) or type(exc).__name__}",
                    result={},
                )) from exc
        finally:
            drawing.discard_attachment(attachment)
        return StepResult(
            result={"swapped": True, **pictured.result()},
            lines=pictured.lines,
            linked=pictured.linked,
            drawn=pictured.drawn(),
        )

    async def describe(ctx: StepContext) -> str:
        payload = ctx.step_payload
        return (
            f"drawing the picture of the check-in call of round {payload.get('round_number', '?')} "
            f"in **{payload.get('division_name', '?')}** again"
        )

    step = Step(SWAP_CHECK_IN_PICTURE, StepKind.EDIT, swap, describe=describe)
    return lambda: {SWAP_CHECK_IN_PICTURE: step}


def _ended(ctx: StepContext, outcome: str) -> StepResult:
    """The result of a try with nothing to draw, *outcome* saying why, which hands back what the
    log is still owed of an earlier try's picture (`unposted_picture_lines`)."""
    kept = unposted_picture_lines(ctx.named, ctx.what, ctx.kept)
    return StepResult(
        result={outcome: True, **kept.result()},
        lines=kept.lines,
        linked=kept.linked,
        drawn=kept.drawn(),
    )


def _not_redrawn(
    ctx: StepContext, what: str, faults: list[str], drawn: tuple[str, ...]
) -> PictureLines:
    """What the drawing noticed where the picture of *what* could not be drawn again, this try's
    alone. Why it could not be drawn, which *faults* or a line of *drawn* carries (`FaultWords`),
    goes with it for a stop notice, no text ever standing for it."""
    pictured = framed_picture_lines(ctx.named, ctx.what, drawn, label="check-in call")
    missed_by = next(
        (each for each in (*faults, *drawn) if isinstance(each, FaultWords)), None
    )
    if missed_by is None:
        return pictured
    return pictured.missing(PictureMissed(
        label=what,
        why=why_not_drawn(missed_by.reason, source_of(missed_by), template="check-in call"),
        text=TextOutcome.NONE,
        line=pictured.line_ending(missed_by),
    ))


__all__ = [
    "SWAP_CHECK_IN_PICTURE", "check_in_restyled", "check_in_restyled_steps",
]
