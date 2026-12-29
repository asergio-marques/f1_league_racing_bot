"""A division's attendance sheet, a job of the change queue (#439, slice 6).

A sheet is posted by the `post_sheet` job, which `/attendance sync` plans among the jobs of its
own change. A sheet Discord refuses stops the queue at the `post_sheet` job, to be tried again as
text [ATT-SHT-056, ARC-PST-013] or discarded. One on which the connection drops does the same.
What its picture said, its lines, its notices and why it was never posted, is kept with every stop
(`StepResult.drawn` where the save fails), for the try that posts. A division with no attendance channel set stops it
too, naming the command that sets one.

**The opening and final sheets, posted when a season is approved and when it completes
(#283),** are two further occasions this module posts, under the same rules: the attendance
sheet a league already reads after every round, under the occasion's heading and with no
message text (see
:class:`leaguebot.core.models.classification_occasion.ClassificationOccasion`). Attendance posts
its own, one division at a time, each a job of the season's approval or of its completion on the
change queue, signed up to the hooks core declares for placements confirmed and for a season
completed, after results' own standings [ARC-MOD-003]. The opening sheet is drawn against the
division's first round, read through core's `division_first_round`; the final sheet is drawn
against the round the completion hands its step, the division's last round with results, which
results reads for itself and hands on. Neither reads `rounds` itself, and each raises where it
cannot post, for the queue to stop on.

**The opening sheet is posted a second way**, by a cancellation that finds no round scored
(`sheet_redraw`, #930), through the same :func:`post_opening`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.attendance.models.switch import SWITCH_KEY
from leaguebot.attendance.services.sheet import attendance_sheet
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.models.change import (
    DRAWN_KEYS,
    GuildUnavailable,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    TextOutcome,
    drawn_kept,
)
from leaguebot.core.models.classification_occasion import ClassificationOccasion
from leaguebot.framework.services.queue.change_types import (
    Step,
    StepContext,
)
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.switches.module_service import ModuleService
from leaguebot.core.services.seasons.season_end_changes import SEASON_CANCEL
from leaguebot.core.services.seasons.season_lifecycle_service import require_guild
from leaguebot.core.services.seasons.season_service import division_first_round
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import (
    PictureLines,
    framed_picture_lines,
    unposted_picture_lines,
)

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing

POST_SHEET = "post_sheet"
OPENING_SHEET = "opening_sheet"
FINAL_SHEET = "final_sheet"


def _sheet_replaced(result: dict[str, Any], division_name: str) -> tuple[PlannedStep, ...]:
    """The job that deletes the sheet a posted one replaces, from the channel it was posted in
    (`standing_posts.replaced`), or none where the sheet takes no live slot or nothing was due."""
    if not result.get("takes_slot"):
        return ()
    return standing_posts.replaced(
        result.get("channel_id"), result.get("old"), result.get("new"),
        what="attendance sheet", division_name=division_name,
        old_channel_id=result.get("old_channel_id"),
    )


def _sheet_pictures(ctx: StepContext, lines: tuple[str, ...] = ()) -> PictureLines:
    """The lines a sheet job hands back: those an earlier try kept on its stop, then *lines*, the
    sheet's own, with each picture's notices opened with the member and the change
    (`framed_picture_lines`)."""
    return framed_picture_lines(ctx.named, ctx.what, lines, kept=ctx.kept, label="attendance sheet")


def _posted_result(posted: dict[str, Any], drawn: PictureLines) -> dict[str, Any]:
    """A sheet job's result: the sheet posted (`attendance_sheet.sheet_result`), less the lines it
    wrote, which the job hands back as its own, and with the pictures' notices for the reply."""
    left_out = ("faults", *DRAWN_KEYS)
    return {
        **{key: value for key, value in posted.items() if key not in left_out}, **drawn.result()
    }


def _posted_pictures(ctx: StepContext, posted: dict[str, Any]) -> PictureLines:
    """The lines and pictures of a sheet job that stopped at nothing, *posted* being the sheet's
    result: a picture never posted has had its text sent, and where nothing was posted (a round
    since cancelled), only what the log is still owed of an earlier try's picture
    (`unposted_picture_lines`)."""
    if not posted.get("new"):
        return unposted_picture_lines(ctx.named, ctx.what, ctx.kept)
    lines = attendance_sheet.sheet_lines(posted)
    drawn = _sheet_pictures(ctx, lines).missing_from(drawn_kept(posted).missed, lines)
    return drawn.text_now(TextOutcome.SENT)


def _stop_keeping_pictures(ctx: StepContext, stop: StepFailedOnDiscord) -> StepFailedOnDiscord:
    """*stop*, the posting's failure, keeping the lines an earlier try kept and this try's own,
    each picture's notices framed with the member and the change, for the try that posts. Where a
    send failed, what an earlier try kept of a picture never posted is told that its text did."""
    new = drawn_kept(stop.result)
    pictured = _sheet_pictures(ctx, new.lines)
    if isinstance(stop.__cause__, UPLOAD_FAULTS):
        pictured = pictured.text_failed(stop.__cause__)
    return pictured.missing_from(new.missed, new.lines).carried_by(stop)


def sheet_step(
    modules: ModuleService, drawing: ImageDrawing, driver_names_read: AwaitedHook | None = None,
    *, name: str = POST_SHEET,
) -> Step:
    """The job that posts a division's attendance sheet for a round, under *name* (`POST_SHEET`;
    the sheet a cancellation posts again, `sheet_redraw`, is the same job under its own).

    The payload is `{"division_id", "division_name", "round_id"}`; the sheet marks the sanctions
    standing against its drivers by what is recorded (`post_attendance_sheet`), not by anything
    the payload carries. The first
    try posts as configured (the picture where the image module has one); a try again posts the
    text. The job returns the sheet posted, saves its id as the division's live sheet with its
    mark (`record_sheet_on`) and plans, where the sheet takes the slot, the deletion of the one it
    replaces; a sheet discarded plans none, so the earlier one stands. *modules* says whether
    attendance is on and *drawing* is the image module's, which the first try asks for the
    picture; the lines it hands back are the job's, kept on a stop for the try that posts.
    """

    async def run(ctx: StepContext) -> StepResult:
        try:
            await standing_posts.remove_kept(ctx.bot, ctx.kept)
        except StepFailedOnDiscord as stop:
            raise _sheet_pictures(ctx).carried_by(stop) from stop.__cause__
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise GuildUnavailable("the league's server is not in the cache")
        payload = ctx.step_payload or ctx.payload
        try:
            posted = await attendance_sheet.post_attendance_sheet(
                ctx.bot, guild, ctx.db_path, int(payload["round_id"]),
                int(payload["division_id"]),
                as_text=ctx.tries > 0, drawing=drawing, driver_names_read=driver_names_read,
                season_cancelled=ctx.kind == SEASON_CANCEL,
            )
        except StepFailedOnDiscord as stop:
            raise _stop_keeping_pictures(ctx, stop) from stop.__cause__
        result = attendance_sheet.sheet_result(posted)
        then = _sheet_replaced(result, str(payload.get("division_name", "the division")))
        drawn = _posted_pictures(ctx, result)
        return StepResult(
            result=_posted_result(result, drawn), then=then, lines=drawn.lines,
            linked=drawn.linked, drawn=drawn.drawn(),
        )

    async def record(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        payload = ctx.step_payload or ctx.payload
        await attendance_sheet.record_sheet_on(db, int(payload["division_id"]), result.result)

    async def still_due(ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    async def describe(ctx: StepContext) -> str:
        payload = ctx.step_payload or ctx.payload
        return f"posting the attendance sheet of **{payload.get('division_name', 'the division')}**"

    return Step(name, StepKind.ACT, run, still_due=still_due, describe=describe, record=record)


async def _opening_round(db_path: str, division_id: int):
    """The division's first round, read through core's `division_first_round`, or None where it
    has none.

    The sheet is drawn against it: not because it stands after it, it stands after nothing, but
    because the grid of rounds down its side is read from the season's calendar and the heading
    context the posting resolves is keyed by a round. Every cell in that grid is empty, which is
    exactly what an opening sheet should show. Approval refuses a division with no rounds, so
    None cannot normally happen.
    """
    return await division_first_round(db_path, division_id)


async def post_opening_sheet(
    bot: Any, guild: Any, db_path: str, division_id: int, *, as_text: bool = False,
    drawing: ImageDrawing | None = None, driver_names_read: AwaitedHook | None = None,
    season_cancelled: bool = False,
) -> dict[str, Any]:
    """Post one division's opening attendance sheet, raising where it cannot be posted, and
    give the job its result (`attendance_sheet.sheet_result`).

    This always raises and saves nothing: a division with no attendance channel stops the queue,
    its failure naming `/attendance channel attendance`, and so does one given a channel the
    guild no longer holds. The opening sheet takes the division's live slot, which the job saves
    with its mark (`attendance_sheet.record_sheet_on`) and replaces by a job of its own.
    *as_text* leaves the graphic out, which is how a job retries; *drawing* and
    *season_cancelled* are `attendance_sheet.post_attendance_sheet`'s.
    """
    opener = await _opening_round(db_path, division_id)
    if opener is None:
        return attendance_sheet.sheet_result(None)
    return attendance_sheet.sheet_result(await attendance_sheet.post_attendance_sheet(
        bot,
        guild,
        db_path,
        opener.id,
        division_id,
        occasion=ClassificationOccasion.SEASON_OPENING,
        as_text=as_text,
        drawing=drawing,
        driver_names_read=driver_names_read,
        season_cancelled=season_cancelled,
    ))


async def post_opening(
    ctx: StepContext, drawing: ImageDrawing | None, driver_names_read: AwaitedHook | None
) -> StepResult:
    """Run a job that posts the opening sheet of the division its step names (`division_id`,
    `division_name`), and give it its result: the sheet posted, to record as the division's live
    sheet, the deletion of the one it replaces, and the job's log lines and picture notices.

    It posts as :func:`post_opening_sheet` does, the picture where *drawing* (the image module's)
    has one and as text on a later try, and raises for the queue to stop on."""
    try:
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
    except StepFailedOnDiscord as stop:
        raise _sheet_pictures(ctx).carried_by(stop) from stop.__cause__
    guild = await require_guild(ctx.bot)
    try:
        result = await post_opening_sheet(
            ctx.bot, guild, ctx.db_path, int(ctx.step_payload["division_id"]),
            as_text=ctx.tries > 0, drawing=drawing, driver_names_read=driver_names_read,
            season_cancelled=ctx.kind == SEASON_CANCEL,
        )
    except StepFailedOnDiscord as stop:
        raise _stop_keeping_pictures(ctx, stop) from stop.__cause__
    then = _sheet_replaced(result, str(ctx.step_payload.get("division_name", "the division")))
    drawn = _posted_pictures(ctx, result)
    return StepResult(
        result=_posted_result(result, drawn), then=then, lines=drawn.lines,
        linked=drawn.linked, drawn=drawn.drawn(),
    )


async def placements_confirmed_on(
    db: Any, division_id: int, division_name: str
) -> tuple[PlannedStep, ...]:
    """Attendance's own job of placements confirmed (the season's approval): its opening sheet
    for *division_id*, planned whatever attendance's switch says — :func:`opening_steps`'
    `still_due` drops it as it runs where attendance is off."""
    return (
        PlannedStep(OPENING_SHEET, {"division_id": division_id, "division_name": division_name}),
    )


async def describe_opening(ctx: StepContext) -> str:
    """What a job posting an opening sheet is doing, for the line of a stopped queue."""
    return f"posting the opening attendance sheet of **{ctx.step_payload['division_name']}**"


async def record_opening(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
    """Record the opening sheet a job posted as the division's live sheet, in the save that marks
    the job done."""
    await attendance_sheet.record_sheet_on(
        db, int(ctx.step_payload["division_id"]), result.result
    )


def opening_steps(
    modules: ModuleService, drawing: ImageDrawing, driver_names_read: AwaitedHook | None = None
) -> dict[str, Step]:
    """Attendance's step definition for the opening sheet, signed up to
    *placements_confirmed_steps* beside results' `season_standings_posts.opening_steps`. The
    builder hands in *modules*, as it hands cancellation's steps theirs, so that `still_due`
    reads attendance's switch without looking the service up on the bot [ARC-LAY-035], and
    *drawing*, the image module's, which the first try asks for the picture."""

    async def run(ctx: StepContext) -> StepResult:
        return await post_opening(ctx, drawing, driver_names_read)

    async def still_due(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    def not_done(view: Any) -> str:
        return (
            f"**{view.payload['division_name']}** — its opening attendance sheet could not be "
            f"posted. No command posts it again; the first round's attendance posts the sheet "
            f"as usual."
        )

    return {
        OPENING_SHEET: Step(
            OPENING_SHEET, StepKind.ACT, run, still_due=still_due, describe=describe_opening,
            record=record_opening, not_done=not_done,
        ),
    }


async def post_final_sheet(
    bot: Any, guild: Any, db_path: str, division_id: int, round_id: int, *, as_text: bool = False,
    drawing: ImageDrawing | None = None, driver_names_read: AwaitedHook | None = None,
) -> dict[str, Any]:
    """Post one division's final attendance sheet, drawn against *round_id*, raising where it
    cannot be posted, and give the job its result (`attendance_sheet.sheet_result`).

    This always raises and saves nothing: a division with no attendance channel stops the queue,
    its failure naming `/attendance channel attendance`, and so does one given a channel the
    guild no longer holds. The final sheet stands beside the last round's and takes no live slot,
    so nothing is saved for it and no sheet is replaced. *as_text* leaves the graphic out, which is
    how a job retries; *drawing* is
    `attendance_sheet.post_attendance_sheet`'s.
    """
    return attendance_sheet.sheet_result(await attendance_sheet.post_attendance_sheet(
        bot,
        guild,
        db_path,
        round_id,
        division_id,
        occasion=ClassificationOccasion.SEASON_FINAL,
        as_text=as_text,
        drawing=drawing,
        driver_names_read=driver_names_read,
    ))


async def season_completed_on(
    _db: Any, division_id: int, division_name: str, round_id: int
) -> tuple[PlannedStep, ...]:
    """Attendance's own job of a season completed: its final sheet for *division_id*, drawn
    against *round_id*, planned whatever attendance's switch says — :func:`final_steps`'
    `still_due` drops it as it runs where attendance is off."""
    return (
        PlannedStep(
            FINAL_SHEET,
            {"division_id": division_id, "division_name": division_name, "round_id": round_id},
        ),
    )


def final_steps(
    modules: ModuleService, drawing: ImageDrawing, driver_names_read: AwaitedHook | None = None
) -> dict[str, Step]:
    """Attendance's step definition for the final sheet, signed up to *season_completed_steps*
    beside results' `season_standings_posts.final_steps`. The builder hands in *modules*, as it
    hands the opening sheet's theirs, so that `still_due` reads attendance's switch without
    looking the service up on the bot [ARC-LAY-035].

    A try again first deletes the copy an earlier try sent and could not record, so that one final
    sheet stands [ATT-SHT-043]."""

    async def run(ctx: StepContext) -> StepResult:
        try:
            await standing_posts.remove_kept(ctx.bot, ctx.kept)
        except StepFailedOnDiscord as stop:
            raise _sheet_pictures(ctx).carried_by(stop) from stop.__cause__
        guild = await require_guild(ctx.bot)
        each = ctx.step_payload
        try:
            result = await post_final_sheet(
                ctx.bot, guild, ctx.db_path, int(each["division_id"]), int(each["round_id"]),
                as_text=ctx.tries > 0, drawing=drawing, driver_names_read=driver_names_read,
            )
        except StepFailedOnDiscord as stop:
            raise _stop_keeping_pictures(ctx, stop) from stop.__cause__
        # The final sheet stands beside the last round's: nothing is saved for it and no sheet is
        # replaced, so it plans no deletion and carries no record.
        drawn = _posted_pictures(ctx, result)
        return StepResult(
            result=_posted_result(result, drawn), lines=drawn.lines, linked=drawn.linked,
            drawn=drawn.drawn(),
        )

    async def still_due(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    async def describe(ctx: StepContext) -> str:
        return f"posting the final attendance sheet of **{ctx.step_payload['division_name']}**"

    def not_done(view: Any) -> str:
        name = view.payload["division_name"]
        return (
            f"**{name}** — its final classification (attendance sheet) could not be posted. "
            "No command posts it again."
        )

    return {
        FINAL_SHEET: Step(
            FINAL_SHEET, StepKind.ACT, run, still_due=still_due, describe=describe,
            not_done=not_done,
        ),
    }
