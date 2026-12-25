"""The live attendance sheet posted again when a round, a division or a season is cancelled (#814).

A cancelled round is veiled on the attendance sheet's picture, so the sheet a league last saw,
drawn before the cancellation, would show it as a round yet to run. Attendance therefore posts
the division's sheet again as it is told of a cancellation, whatever its scope.

`redraw_on` is attendance's second subscriber to core's `cancellation_notices`, after its check-in
notice (`cancellation_notice.notices_on`): for the division told, inside the save, it plans one
job where the division has a live sheet recorded: `REDRAW_SHEET` where a round has attendance
scored, and `REDRAW_OPENING_SHEET` where none has, the sheet standing then being the opening one.
The job comes after the division's other module jobs and before its calendar
(`after_with_division`).

`redraw_steps` is signed up to `cancellation_steps` and gives the jobs themselves: the sheet job of
`/attendance sync` (`sheet_posting.sheet_step`) under its own name, and the opening sheet posted as
the season's approval posts it (`sheet_posting.post_opening`), listing the drivers seated when it
runs. Either leaves both sheets standing on a stop, and the old one is deleted after, by core's
`delete_replaced` job, which core registers for its calendar and which this module therefore does
not register again under the same name. **Neither job asks an aspect gate**: each is due while
attendance is on, and posts the picture where the image module and the attendance switch say so and
the text otherwise, as every sheet does, so that the picture's switch decides how the post is
dressed, never whether it happens (Constitution XIV, rule 8). A division with no attendance channel
stops the queue, naming the command that sets one, as every sheet job does.

**What a discard is named by** is read by core without naming attendance. Each job carries
`picture_target` ("attendance sheet") and `redo`, chosen when it is planned: `/attendance sync`
while the season is being raced; re-running the round's amendment once it is pending completion,
the sync being refused; and, under a season's cancellation, that the earlier post stands. The
opening sheet's job always says that the earlier post stands, no command posting one again at any
stage.
"""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.attendance.models.switch import SWITCH_KEY
from leaguebot.attendance.services.scoring.attendance_scoring import latest_scored_round
from leaguebot.attendance.services.sheet import attendance_sheet, sheet_posting
from leaguebot.core.models.cancellation import SCOPE_SEASON, CancellationNotices
from leaguebot.core.models.season import SeasonStage
from leaguebot.core.services.seasons.season_service import live_season_on
from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult
from leaguebot.framework.services.queue.change_types import Step, StepContext
from leaguebot.framework.utils.hooks import AwaitedHook

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.image.services.render.image_drawing import ImageDrawing

REDRAW_SHEET = "redraw_sheet"
REDRAW_OPENING_SHEET = "redraw_opening_sheet"

#: What the job's discard is named by, in attendance's own word for it (read by core's
#: `not_notified`).
PICTURE_TARGET = "attendance sheet"

_REDO_RACED = "run `/attendance sync`"
_REDO_PENDING = "re-run the round's amendment with `/results rounds amend`"
# Under a season's cancellation `redraw_on` also sets `earlier_post_stands`, the flag core reads
# to tell this; core never compares these words.
_REDO_SEASON = "the earlier post stands"


async def redraw_on(
    db: aiosqlite.Connection, scope: str, target: dict[str, Any], *, now: datetime
) -> CancellationNotices:
    """Attendance's repost of the live sheet, for the division *target* names (`division_id`,
    `division_name`), planned inside the cancellation's save and read on *db*.

    Nothing is planned where the division has no live sheet recorded. With no round scored the
    job posts the opening sheet again, and a discard of it is told that the earlier post stands.
    Otherwise the sheet is drawn against the latest scored round, which is where the sheet standing
    now stands, and what puts a discarded repost right is chosen here: `/attendance sync` while the
    season is being raced, the round's amendment once it is pending completion, and, under a
    season's cancellation, that the earlier post stands."""
    division_id = int(target["division_id"])
    row = await (await db.execute(
        "SELECT attendance_message_id FROM attendance_division_config WHERE division_id = ?",
        (division_id,),
    )).fetchone()
    if row is None or not row["attendance_message_id"]:
        return CancellationNotices()
    round_id = await latest_scored_round(db, division_id)
    if round_id is None:
        return CancellationNotices(after_with_division=(PlannedStep(REDRAW_OPENING_SHEET, {
            "division_id": division_id, "division_name": target["division_name"],
            "picture_target": PICTURE_TARGET, "redo": _REDO_SEASON, "earlier_post_stands": True,
        }),))
    stands = scope == SCOPE_SEASON
    if stands:
        redo = _REDO_SEASON
    else:
        season = await live_season_on(db)
        pending = season is not None and season.stage is SeasonStage.PENDING_COMPLETION
        redo = _REDO_PENDING if pending else _REDO_RACED
    payload: dict[str, Any] = {
        "division_id": division_id, "division_name": target["division_name"],
        "round_id": round_id, "picture_target": PICTURE_TARGET, "redo": redo,
    }
    if stands:
        # Core reads this flag, not the words of `redo`, to tell that the earlier post stands.
        payload["earlier_post_stands"] = True
    return CancellationNotices(after_with_division=(PlannedStep(REDRAW_SHEET, payload),))


def redraw_steps(
    *, modules: "ModuleService", drawing: "ImageDrawing", driver_names_read: AwaitedHook | None
) -> dict[str, Step]:
    """The steps `redraw_on` plans, by name, for `cancellation_steps`: the repost of the latest
    sheet and that of the opening sheet, each due only while attendance is on and asking no aspect
    gate. The builder hands in the *modules* service (the switch), the image module's *drawing* and
    the hook that resolves driver names. The opening sheet's step carries no `not_done`: core names
    its discard from the payload, and the not-held ending would name it twice."""

    async def run_opening(ctx: StepContext) -> StepResult:
        return await sheet_posting.post_opening(ctx, drawing, driver_names_read)

    async def record_opening(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        await attendance_sheet.record_sheet_on(
            db, int(ctx.step_payload["division_id"]), result.result
        )

    async def attendance_on(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    async def describe_opening(ctx: StepContext) -> str:
        return f"posting the opening attendance sheet of **{ctx.step_payload['division_name']}**"

    return {
        REDRAW_SHEET: sheet_posting.sheet_step(
            modules, drawing, driver_names_read, name=REDRAW_SHEET,
        ),
        REDRAW_OPENING_SHEET: Step(
            REDRAW_OPENING_SHEET, StepKind.ACT, run_opening, still_due=attendance_on,
            describe=describe_opening, record=record_opening,
        ),
    }
