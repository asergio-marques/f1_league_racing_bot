"""The standings posted again when a round, a division or a season is cancelled (#814).

A cancelled round is veiled on the standings pictures, so the picture a league last saw, drawn
before the cancellation, would show it as a round yet to run. Results therefore posts the latest
raced round's standings again as a division is told of a cancellation, whatever its scope, or,
where no round is raced yet, the opening classification.

`redraw_on` is results' second subscriber to core's `cancellation_notices`, after its notes
(`cancellation_notice.notices_on`): for the division told, inside the save, it plans one job
(`REDRAW_STANDINGS`) where a standings channel is set, a round has been raced, and that round has
standings posted. A division whose latest raced round has no standings posted gets nothing. A
division with no round raced has only its opening classification: where one stands recorded, the
job planned is `REDRAW_OPENING_STANDINGS`; a record left with no message, as a later standings
post under "only the latest" leaves it, plans nothing. Either job comes after the division's
other module jobs and before its calendar (`after_with_division`). The opening classification's
job has a name of its own, its payload naming no round: a round ended as not held drops, by name
and round, the `REDRAW_STANDINGS` jobs whose round its later-rounds repost posts already
(`submission_changes`).

`redraw_steps` is signed up to `cancellation_steps` and gives the job itself, `post_standings`'s
own posting made afresh (`fresh`, so that a stop leaves both messages standing), and the deletion
of each old message it names. **The job asks no aspect gate**: it is due while results is on, and
posts the picture where the image module and the standings switch say so and the text otherwise,
as every standings post does, so that the picture's switch decides how the post is dressed, never
whether it happens (Constitution XIV, rule 8). A job whose picture cannot be drawn posts the text,
and one Discord refuses stops the queue, as any posting job does.

**The opening classification is posted again as the approval posts it**
(`season_standings_posts.post_opening`), lists the drivers seated when it runs, and takes the old
messages down after, clearing the record of a championship it no longer posts on its own. Where
nobody is seated nothing is posted and the old one stands.

**What a discard is named by** is read by core without naming results. The job carries
`picture_target` ("standings") and `redo`, chosen when it is planned: the sync command while the
season is being raced; re-running the round's amendment once it is pending completion, the sync
commands being refused; and, under a season's cancellation, that the earlier post stands, no
command posting a table again once the season is cancelled. The opening classification's job
always says that the earlier post stands, no command posting one again at any stage. The deletions
of the old standings either job hands back carry `division_name` and `deletion_target` ("the old
standings") for the same reader.
"""
from __future__ import annotations

import dataclasses
from datetime import datetime
from functools import partial
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.core.models.cancellation import SCOPE_SEASON, CancellationNotices
from leaguebot.core.models.classification_occasion import ClassificationOccasion
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult
from leaguebot.framework.services.queue.change_types import Step, StepContext
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.results.models.switch import SWITCH_KEY
from leaguebot.results.services.publishing.results_post_service import (
    AMEND_COMMAND,
    STANDINGS_CONSTRUCTORS,
    STANDINGS_DRIVERS,
    _label_from_status,
)
from leaguebot.results.services.review import review_posting
from leaguebot.results.services.review.review_posting import (
    NO_REMEDY,
    delete_message_step,
    pending_completion_on,
)
from leaguebot.results.services.standings import season_standings_posts

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.image.services.render.image_drawing import ImageDrawing

REDRAW_STANDINGS = "redraw_standings"
REDRAW_OPENING_STANDINGS = "redraw_opening_standings"

#: What the job's discard is named by, in results' own word for it (read by core's `not_notified`).
PICTURE_TARGET = "standings"
#: What a deletion of an old standings message is named by when a league admin discards it.
OLD_STANDINGS = "the old standings"

_STANDINGS_SYNC = "/results standings sync"
_REDO_RACED = f"run `{_STANDINGS_SYNC}`"
_REDO_PENDING = f"re-run the round's amendment with `{AMEND_COMMAND}`"
# Under a season's cancellation `redraw_on` also sets `earlier_post_stands`, the flag core reads
# to tell this; core never compares these words.
_REDO_SEASON = "the earlier post stands"


def _redo(scope: str, pending: bool) -> str:
    """What puts a discarded repost right, worded for core's reply and the log line."""
    if scope == SCOPE_SEASON:
        return _REDO_SEASON
    return _REDO_PENDING if pending else _REDO_RACED


async def _opening_standing_on(
    db: aiosqlite.Connection, division_id: int, present: int
) -> review_posting._Superseded:
    """Every message *division_id*'s opening classification is recorded as standing in, each in
    the channel it was posted in (*present*, the standings channel, where none was recorded), and
    in `opening` the championships recorded with one."""
    found = review_posting._Superseded()
    row = await (await db.execute(
        "SELECT * FROM classification_posts WHERE division_id = ? AND occasion = ?",
        (division_id, ClassificationOccasion.SEASON_OPENING.value),
    )).fetchone()
    if row is not None:
        for championship in (STANDINGS_DRIVERS, STANDINGS_CONSTRUCTORS):
            if review_posting._standing_messages(
                row, championship, present, "opening classification", found
            ):
                found.opening.append(championship)
    return found


async def redraw_on(
    db: aiosqlite.Connection, scope: str, target: dict[str, Any], *, now: datetime
) -> CancellationNotices:
    """Results' repost of a division's standings, for the division *target* names (`division_id`,
    `division_name`), planned inside the cancellation's save and read on *db*.

    Nothing is planned where the division has no standings channel; where it has a raced round and
    no standings posted for the latest; or where it has none raced and no opening classification
    standing. With none raced and one standing, the job posts the opening classification again,
    and a discard of it is told that the earlier post stands. Otherwise the job is built as a
    standings sync's is, with the round's lifecycle label as the save leaves it and the remedy its
    text-fallback line names: the sync command, the round's amendment once the season is pending
    completion, and, under a season's cancellation, none."""
    division_id = int(target["division_id"])
    config = await (await db.execute(
        "SELECT standings_channel_id FROM division_results_config WHERE division_id = ?",
        (division_id,),
    )).fetchone()
    if config is None or not config["standings_channel_id"]:
        return CancellationNotices()
    latest = await review_posting._latest_raced_round(db, division_id)
    if latest is None:
        standing = await _opening_standing_on(db, division_id, int(config["standings_channel_id"]))
        if not standing.opening:
            return CancellationNotices()
        return CancellationNotices(after_with_division=(PlannedStep(REDRAW_OPENING_STANDINGS, {
            "division_id": division_id, "division_name": target["division_name"],
            "picture_target": PICTURE_TARGET, "redo": _REDO_SEASON, "earlier_post_stands": True,
        }),))
    if latest.id not in await review_posting._with_standings_posted(db, division_id, [latest.id]):
        return CancellationNotices()
    pending = await pending_completion_on(db)
    remedy = NO_REMEDY if scope == SCOPE_SEASON else (AMEND_COMMAND if pending else _STANDINGS_SYNC)
    job = review_posting._standings_job(
        latest.id, latest.round_number, _label_from_status(latest.status), pending,
        fresh=True, step=REDRAW_STANDINGS,
    )
    job.payload.update(
        remedy=remedy, division_name=target["division_name"], picture_target=PICTURE_TARGET,
        redo=_redo(scope, pending),
    )
    if scope == SCOPE_SEASON:
        # Core reads this flag, not the words of `redo`, to tell that the earlier post stands.
        job.payload["earlier_post_stands"] = True
    return CancellationNotices(after_with_division=(job,))


async def _redraw(
    drawing: "ImageDrawing | None", driver_names_read: AwaitedHook | None, ctx: StepContext
) -> StepResult:
    """Post the latest standings again, naming each old message the post takes down to core
    (:func:`_naming_old`)."""
    result = await review_posting._post_standings(drawing, driver_names_read, ctx)
    return dataclasses.replace(result, then=_naming_old(result.then, ctx))


def _naming_old(steps: tuple[PlannedStep, ...], ctx: StepContext) -> tuple[PlannedStep, ...]:
    """*steps*, the deletions of the old messages, each naming to core the division it is in and
    what it was, so that a deletion a league admin discards is named."""
    division = ctx.step_payload.get("division_name")
    return tuple(
        PlannedStep(step.name, {
            **step.payload, "division_name": division, "deletion_target": OLD_STANDINGS,
        })
        for step in steps
    )


async def _redraw_opening(
    drawing: "ImageDrawing | None", driver_names_read: AwaitedHook | None, ctx: StepContext
) -> StepResult:
    """Post the opening classification again and hand back the deletion of the old one.

    The old messages are read before the save that records the new ones. A championship recorded
    before and not posted on its own now, both being in one text message, is handed to the record
    as a table with no message, which forgets it, so that nothing later reaches for a deleted
    message. Where nothing was posted, nobody being seated, nothing is deleted or forgotten."""
    result = await season_standings_posts.post_opening(
        ctx, drawing, review_posting._names_hook(drawing, driver_names_read)
    )
    posted = result.result
    if not posted["new"]:
        return result
    async with get_connection(ctx.db_path) as db:
        old = await _opening_standing_on(
            db, int(ctx.step_payload["division_id"]), int(posted["channel_id"])
        )
    carried = {table["championship"] for table in posted["tables"]}
    cleared = [{"championship": each, "new": []} for each in old.opening if each not in carried]
    deletions = review_posting._deletes_by_channel(old.messages, what="opening classification")
    return dataclasses.replace(
        result,
        result={**posted, "tables": [*posted["tables"], *cleared]},
        then=_naming_old(deletions, ctx),
    )


def redraw_steps(
    *, drawing: "ImageDrawing | None", modules: "ModuleService",
    driver_names_read: AwaitedHook | None,
) -> dict[str, Step]:
    """The steps `redraw_on` plans, by name, for `cancellation_steps`: the repost of the latest
    standings and that of the opening classification, each due only while results is on and asking
    no aspect gate, and the deletion of an old message either hands back. The builder hands in the
    image module's *drawing*, the *modules* service (the switch) and the hook that resolves driver
    names. The opening classification's step carries no `not_done`: core names its discard from the
    payload, and the not-held ending would name it twice."""

    async def results_on(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    return {
        REDRAW_STANDINGS: Step(
            REDRAW_STANDINGS, StepKind.ACT, partial(_redraw, drawing, driver_names_read),
            still_due=results_on, describe=review_posting._describe_standings_post,
            record=review_posting._record_standings_post,
        ),
        REDRAW_OPENING_STANDINGS: Step(
            REDRAW_OPENING_STANDINGS, StepKind.ACT,
            partial(_redraw_opening, drawing, driver_names_read),
            still_due=results_on, describe=season_standings_posts.describe_opening,
            record=season_standings_posts.record_posted,
        ),
        review_posting.DELETE_MESSAGE: delete_message_step(),
    }
