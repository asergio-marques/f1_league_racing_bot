"""The posting jobs a round's review republishes its tables through (#439, slice 2).

Every change type of a round's review (opening it, approving its reports and its appeals, an
amendment's stages) plans its posts from this module, so that all of them post, delete and name
a failure the same way. `plan_posts` reads, on the save it is handed, the jobs a republication of
a round needs; `posting_steps()` gives the jobs themselves, keyed by their names, for a change
type's `steps`; `not_done(ctx)` gives, from the change's jobs, one line for each posting job a
league admin discarded, for the change's outcome and its `Incomplete` line.

**Post the replacement, then delete what it replaces.** A republication used to delete the
league's copy and then post the new one, so a post Discord refused left the channel empty. Each
posting job posts and keeps the ids of what it replaces, and plans one `delete_message` job for
each, which runs after the new message stands. A stop between the two leaves both messages up and
the delete to be carried out when the bot starts again.

**A post's id is saved with its done mark** (`Step.record`): the new ids are written on the save
that marks the job done, so a stop can leave a message posted, never an id unsaved beside a job
marked done. A picture is the exception (see below).

**The job reads its channel when it runs**, never when it is planned: a channel set while the
job is stopped is posted to on the next try or Retry. A channel the division was never given plans
no job, as the republication has always stood silent about one never set; a channel given and since
deleted fails its job and stops the queue, for the manager to set the channel and press Retry.

**A job that fails part-way keeps what it sent.** The ids of the chunks of a table that Discord
refused midway, which the bot could not take down itself, travel on the failure; the next try
removes them first, so a retry leaves no second copy.

**A retry posts as text** [ARC-PST-013]: the picture is attempted on the first try
alone. Image's posting functions, for a results table's picture and for a standings picture alike,
save no id and delete no message: they hand back what they posted with the messages it replaces,
so a drawn table is recorded and its old messages deleted by this module's jobs as a text table's
are. What a picture said (its notices, why it was not drawn, what became of its text) goes with
the job's result and with every stop of it (`DrawnKept`), a dropped connection included, so the
try that posts hands it back.

**A standings job covers a round's both championships**, since the text flow posts one message
carrying both and only the graphics are posted one each.

**What a stop names.** A posting job describes itself by what it posts and where ("round 3's
Feature Race results in <#700>"), so the stop notice, which carries the kind of fault, says what
to repair. No sync command is named while the bot is still trying the job: a sync would post a
second copy. Only a job discarded is named with the command that finishes it, or, while the season
is pending completion, where the sync commands are refused, with `/results rounds amend` instead.

**A channel is deleted by a job of its own** (`delete_channel`), last in an approval that ends a
round's channel: a channel already gone completes it, and its `record` forgets the amendment record
naming the channel in the save that marks it done. A channel Discord refuses to delete stops the
queue, and once discarded is named for deletion by hand.

**The batch notice is a pair of jobs** bracketing a republication, each a job like any other: a
notice Discord refuses stops the queue (the owner's rule, every failure stops it). One whose channel
is gone from the server completes, posting nothing (`_post_batch_notice`).
"""
from __future__ import annotations

import dataclasses
import json
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from datetime import datetime
from functools import partial
from typing import TYPE_CHECKING, Any, TypedDict

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    GuildUnavailable,
    PictureMissed,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    TextOutcome,
    DRAWN_KEYS,
    drawn_kept,
    left_standing,
)
from leaguebot.core.models.classification_occasion import ClassificationOccasion
from leaguebot.core.models.round import Round, RoundStatus
from leaguebot.core.models.fault_source import FaultSource, FaultWords, source_of
from leaguebot.core.models.season import SeasonStage
from leaguebot.core.services.modules.image_drawing import (
    picture_remedy, why_not_drawn, with_host_remedy,
)
from leaguebot.core.services.rounds import track_service
from leaguebot.core.services.seasons import season_service
from leaguebot.framework.services.queue.change_types import (
    OutcomeContext, Step, StepContext, drawn_notices_in,
)
from leaguebot.framework.utils.channels import as_text_channel, channel_gone
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.services.posting.notice_handler import delete_notice, send_notice
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS
from leaguebot.framework.utils.log_lines import (
    PictureLines, drawn_notices_section, framed_picture_lines,
)
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.models.standings_kept import StandingsKept
from leaguebot.results.models.standings_snapshot import (
    DriverStandingsSnapshot,
    TeamStandingsSnapshot,
)
from leaguebot.results.services.standings import standings_service
from leaguebot.results.services.standings.season_standings_posts import (
    final_round_on,
    nothing_puts_it_right,
    with_nothing_to_put_right,
)
from leaguebot.results.services.standings.standings_settings import standings_kept_on
from leaguebot.results.services.publishing.results_drawing_composer import points_cell_map
from leaguebot.results.services.publishing.results_post_service import (
    AMEND_COMMAND,
    DRAWN_LINES_ATTRIBUTE,
    FAILED_TEXT_ATTRIBUTE,
    PICTURE_FAULTS_ATTRIBUTE,
    UNDRAWN_ATTRIBUTE,
    UploadFault,
    _delete_posting,
    amend_again_line,
    _label_from_status,
    _parse_ids,
    _sr_from_row,
    delete_round_channel,
    driver_standings_for_display,
    load_driver_rows,
    picture_fallback_line,
    produce_cancelled_session_line,
    produce_session_results,
    produce_standings,
    set_classification_message_id_on,
    set_standings_message_id_on,
    standings_display_names,
)
from leaguebot.results.stores import (
    results_post_store,
    round_amendment_store,
    standings_store,
    submission_store,
)
from leaguebot.results.stores.results_post_store import (
    STANDINGS_CHANNEL_COLUMNS,
    STANDINGS_ID_COLUMNS,
    STANDINGS_IDS_COLUMNS,
)

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing

log = logging.getLogger(__name__)

NAMES = "names"
POST_SESSION_RESULTS = "post_session_results"
POST_STANDINGS = "post_standings"
POST_STANDINGS_AFRESH = "post_standings_afresh"
DELETE_MESSAGE = "delete_message"
POST_BATCH_NOTICE = "post_batch_notice"
DELETE_BATCH_NOTICE = "delete_batch_notice"
DELETE_CHANNEL = "delete_channel"

#: The notice a republication posts in the submission channel while it draws, where its change
#: type gives no words of its own.
DEFAULT_NOTICE = "\U0001f3a8 Updating results and standings — one moment."

_RESULTS_SYNC = "/results rounds sync"
_STANDINGS_SYNC = "/results standings sync"
_AMEND = AMEND_COMMAND
#: The remedy of a job that has none: a table posted again under a season's cancellation, which no
#: command posts again once the season is cancelled, so that its text stands (`_put_right`).
NO_REMEDY = "none"


#: The job that deletes an approval message a review no longer stands behind.
WITHDRAW_APPROVAL = "withdraw_approval"


async def clear_approval_on_the_row(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    """The record of an approval message's withdrawal: the row no longer names the message taken
    down (a payload of ``round_id`` and ``message_ids``, or one ``message_id``). Shared by the
    staging, which withdraws the message, and a put-back of the penalty review, which deletes the
    one a restart left.

    A question posted in several messages (#722) is withdrawn by one such job over all its parts,
    the one carrying the buttons last: it clears the row, its list of parts with it, where the
    row names one of the messages as its ``approval_message_id`` (#637)."""
    payload = ctx.step_payload
    ids = [int(i) for i in payload.get("message_ids") or [payload["message_id"]]]
    await submission_store.forget_approval_question_in(db, int(payload["round_id"]), ids)


def delete_message_step(
    name: str = DELETE_MESSAGE,
    *,
    record: Callable[[aiosqlite.Connection, StepContext, StepResult], Awaitable[None]] | None = None,
) -> Step:
    """The shared deletion of old messages, under *name* and with *record* written in the save
    that marks it done: the one delete a change of results plans for the messages of a channel it
    replaces, so that none copies it (a payload of ``channel_id``, ``message_ids`` or one
    ``message_id``, ``what`` and ``kind``)."""
    return Step(
        name, StepKind.DELETE, _delete_message, describe=_describe_delete, record=record,
    )


def posting_steps(
    drawing: ImageDrawing | None = None, driver_names_read: AwaitedHook | None = None
) -> dict[str, Step]:
    """The posting jobs, keyed by their names, for a change type's `steps`.

    *drawing* is the image module's, which the session's results post draws its picture with, handed
    by the builder to each change type that posts results; a change type that takes only the
    deletions and the names hands none, and its results post, never run, would post the text.

    *driver_names_read* is the hook signup answers how a driver is named, which the names a full tie
    is ordered by are resolved through; none leaves the tie ordered by user id.
    """
    return {
        NAMES: Step(
            NAMES, StepKind.ACT, partial(_resolve_names, driver_names_read), describe=_describe_names
        ),
        POST_SESSION_RESULTS: Step(
            POST_SESSION_RESULTS, StepKind.ACT, partial(_post_session_results, drawing, driver_names_read),
            still_due=_session_still_due, describe=_describe_session_post,
            record=_record_session_post,
        ),
        POST_STANDINGS: Step(
            POST_STANDINGS, StepKind.ACT, partial(_post_standings, drawing, driver_names_read),
            describe=_describe_standings_post, record=_record_standings_post,
        ),
        POST_STANDINGS_AFRESH: Step(
            POST_STANDINGS_AFRESH, StepKind.ACT, partial(_post_standings_afresh, drawing, driver_names_read),
            describe=_describe_standings_post, record=_record_standings_post,
        ),
        DELETE_MESSAGE: delete_message_step(),
        POST_BATCH_NOTICE: Step(
            POST_BATCH_NOTICE, StepKind.ACT, _post_batch_notice,
            describe=_describe_notice_post,
        ),
        DELETE_BATCH_NOTICE: Step(
            DELETE_BATCH_NOTICE, StepKind.DELETE, _delete_batch_notice,
            still_due=_notice_posted, describe=_describe_notice_delete,
        ),
        DELETE_CHANNEL: Step(
            DELETE_CHANNEL, StepKind.DELETE, _delete_channel,
            describe=_describe_channel_delete, record=_record_channel_deleted,
        ),
    }


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def _in_running_order(sessions: Iterable[aiosqlite.Row]) -> list[aiosqlite.Row]:
    """*sessions* in the order a round runs them, so that a cancelled session's line stands in
    its place among the tables however late its row was written."""
    order = list(SessionType)
    return sorted(sessions, key=lambda session: order.index(SessionType(session["session_type"])))


async def plan_posts(
    db: aiosqlite.Connection,
    round_id: int,
    *,
    label: str,
    later_rounds: bool = False,
    notice: bool | str = False,
    notice_channel_id: int | None = None,
) -> list[PlannedStep]:
    """The jobs that republish *round_id*'s results and standings under *label*, in order, read on *db*.

    The notice that brackets them, where *notice* asks for one (``True`` for the default words,
    or the words themselves): the submission channel's, or *notice_channel_id* where the caller
    posts it elsewhere (an amendment's channel). Then one results job for each ACTIVE or CANCELLED
    session (a cancelled one posts its line in the table's place) whose division has a results
    channel; one standings job for the round where the division has a standings channel; and, where *later_rounds*, one for each later round of the division that is
    not cancelled and has standings posted, in round order, each under its own lifecycle label.
    A round with no ACTIVE session had nothing posted and plans none of its own.

    Where the league keeps only the latest round's standings (`standings_kept_on`), the standings
    are one job, for the division's latest raced round under its own label, wherever one of the
    above would have been planned: the round's own, or any asked for by *later_rounds*, which then
    plans it whether or not an earlier round's standings stood, so that a round withdrawn puts the
    one before it back. No raced round left plans none.

    Each posting job carries the command that finishes it should a league admin discard it
    (`/results rounds amend` while the season is pending completion, where the sync commands are
    refused), since an outcome is formed with nothing awaited.
    """
    facts = await season_service.round_facts_on(db, round_id)
    if facts is None:
        return []
    config = await (
        await db.execute(
            "SELECT results_channel_id, standings_channel_id FROM division_results_config "
            "WHERE division_id = ?",
            (facts.division_id,),
        )
    ).fetchone()
    row: dict[str, Any] = {
        "division_id": facts.division_id, "round_number": facts.round_number,
        "results_channel_id": None if config is None else config["results_channel_id"],
        "standings_channel_id": None if config is None else config["standings_channel_id"],
    }
    pending = await pending_completion_on(db)
    only_the_latest = await standings_kept_on(db) is StandingsKept.LATEST
    planned: list[PlannedStep] = []

    notice_channel = notice_channel_id
    if notice and notice_channel is None:
        submission = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        notice_channel = None if submission is None else int(submission["channel_id"])
    notice_text = DEFAULT_NOTICE if notice is True else (notice or "")
    if notice and notice_channel is not None:
        planned.append(
            PlannedStep(POST_BATCH_NOTICE, {"channel_id": notice_channel, "text": notice_text})
        )

    sessions = await (
        await db.execute(
            "SELECT id, session_type, status FROM session_results "
            "WHERE round_id = ? AND status IN ('ACTIVE', 'CANCELLED') "
            "ORDER BY id",
            (round_id,),
        )
    ).fetchall()
    sessions = _in_running_order(sessions)
    if any(session["status"] == "ACTIVE" for session in sessions):
        if row["results_channel_id"]:
            for session in sessions:
                planned.append(PlannedStep(POST_SESSION_RESULTS, {
                    "session_id": int(session["id"]), "round_id": round_id, "label": label,
                    "round_number": row["round_number"],
                    "session": f"{_session_name(session['session_type'])} results",
                    "remedy": _AMEND if pending else _RESULTS_SYNC,
                }))
        if row["standings_channel_id"] and not only_the_latest:
            planned.append(_standings_job(round_id, row["round_number"], label, pending))

    if only_the_latest:
        own = any(session["status"] == "ACTIVE" for session in sessions)
        if row["standings_channel_id"] and (own or later_rounds):
            latest = await _latest_raced_round(db, facts.division_id)
            if latest is not None:
                planned.append(_standings_job(
                    latest.id, latest.round_number,
                    label if latest.id == round_id else _label_from_status(latest.status),
                    pending,
                ))
    elif later_rounds and row["standings_channel_id"]:
        after = [
            r for r in await season_service.rounds_from_on(db, facts.division_id, round_id)
            if r.id != round_id and r.status != RoundStatus.CANCELLED.value
        ]
        posted = await _with_standings_posted(db, facts.division_id, [r.id for r in after])
        for rnd in after:
            if rnd.id in posted:
                planned.append(_standings_job(
                    rnd.id, rnd.round_number, _label_from_status(rnd.status), pending,
                ))

    if notice and notice_channel is not None:
        planned.append(PlannedStep(DELETE_BATCH_NOTICE, {"channel_id": notice_channel}))
    return planned


async def _latest_raced_round(db: aiosqlite.Connection, division_id: int) -> Round | None:
    """*division_id*'s latest round with results, in round order, or None where none is raced.

    The round is `final_round_on`'s, the one reading of "the last round with results", and its
    row is found among the rounds core holds for the division, read on *db*.
    """
    latest = await final_round_on(db, division_id)
    if latest is None:
        return None
    return next(
        (r for r in await season_service.division_rounds_in_order_on(db, division_id)
         if r.id == latest),
        None,
    )


async def pending_completion_on(db: aiosqlite.Connection) -> bool:
    """Whether the live season is in its Pending completion stage, read on *db*."""
    season = await season_service.live_season_on(db)
    return season is not None and season.stage == SeasonStage.PENDING_COMPLETION


async def _with_standings_posted(
    db: aiosqlite.Connection, division_id: int, round_ids: list[int]
) -> set[int]:
    """Those of *round_ids* of *division_id* that have standings posted, read on *db*."""
    if not round_ids:
        return set()
    marks = ", ".join("?" for _ in round_ids)
    cursor = await db.execute(
        f"SELECT round_id FROM round_standings_posts WHERE division_id = ? "  # noqa: S608
        f"AND round_id IN ({marks}) "
        "AND (standings_message_id IS NOT NULL OR constructor_standings_message_id IS NOT NULL)",
        (division_id, *round_ids),
    )
    return {int(r["round_id"]) for r in await cursor.fetchall()}


def _refused_picture_line(
    ctx: StepContext, error: BaseException, rnd: Any, payload: dict[str, Any], *, picture: str
) -> tuple[str, ...]:
    """The line for a *picture* ("results", "standings") whose post failed on *error* after the
    picture was refused or would not draw, and whose text failed too: the picture's own line, as
    the try that posts the text would have written it, for the stop to keep and the retry to hand
    back once. None where *error* carries no such fault."""
    faults = getattr(error, PICTURE_FAULTS_ATTRIBUTE, None)
    if not faults:
        return ()
    fault = next(iter(faults.values()))
    return (picture_fallback_line(
        ctx.named, ctx.what, picture=picture, division=rnd["division_name"],
        round_number=rnd["round_number"], fault=fault,
        put_right=_put_right(
            picture, payload["remedy"], at_discord=isinstance(fault, UploadFault),
            source=source_of(fault),
        ),
    ),)


def _put_right(
    picture: str, remedy: str, *, at_discord: bool = False,
    source: FaultSource = FaultSource.LEAGUE,
) -> str:
    """What puts a *picture* that went out as text right, by the job's own *remedy*: the sync
    command while the season is being raced, the round's amendment once it is pending completion
    and the sync commands are refused [RES-MOD-053]. Where Discord refused the upload, or the
    connection failed it, the template is not at fault: the picture is posted again with the same
    command. Otherwise it is worded by where the fault lies, *source* (`picture_remedy`): the
    template to fix where the league's, or the bot's fault or the converter's absence to be cleared
    first, the same command posting the picture after. A job with `NO_REMEDY` says that nothing
    does, whoever's the fault, and that the text stands, as the calendar's line does, with no word
    of where the fault lies."""
    if remedy == NO_REMEDY:
        return nothing_puts_it_right(picture)
    if at_discord:
        if remedy == _AMEND:
            return f"post the {picture} picture again by amending the round with `{_AMEND}`"
        return f"post the {picture} picture again with `{remedy}`"
    then = _then(remedy)
    return picture_remedy(source, template=f"fix the {picture} template, then {then}", then=then)


def _then(remedy: str) -> str:
    """What posts a picture again, by the job's own *remedy*: the amendment of the round where the
    sync commands are refused, otherwise the sync command."""
    return f"amend the round with `{_AMEND}`" if remedy == _AMEND else f"run `{remedy}`"


def _with_host_remedy(lines: tuple[str, ...], remedy: str) -> tuple[str, ...]:
    """*lines*, each of a picture not drawn for want of Inkscape given what puts it right: the host
    must install it, and the job's own *remedy* then posts the picture (`with_host_remedy`). A job
    with `NO_REMEDY` says only that nothing does, with no word of the host (`_put_right`)."""
    if remedy == NO_REMEDY:
        return with_nothing_to_put_right(lines)
    return tuple(with_host_remedy(line, then=_then(remedy)) for line in lines)


def _why_no_picture(fault: str, picture: str, remedy: str) -> str | None:
    """Why the *picture* picture was not drawn, as a stop notice says it, *fault* being the words
    that say so; None where Discord did not take it, the picture having been drawn."""
    if isinstance(fault, UploadFault):
        return None
    reason = fault.reason if isinstance(fault, FaultWords) else fault
    return why_not_drawn(
        reason, source_of(fault), template=None if remedy == NO_REMEDY else picture
    )


def _results_not_rendered(
    lines: tuple[str, ...], remedy: str, text: TextOutcome
) -> list[PictureMissed]:
    """The results picture as one never posted, where its render gave a line of *lines* saying
    why (`FaultWords`), *text* being what became of its text."""
    return [
        PictureMissed("results", _why_no_picture(line, "results", remedy), text, index)
        for index, line in enumerate(lines)
        if isinstance(line, FaultWords)
    ]


def _standings_missed(
    pictured: PictureLines,
    lines: tuple[str, ...],
    faults: Mapping[str, str],
    undrawn: Mapping[str, int],
    remedy: str,
    texts: Mapping[str, TextOutcome],
) -> PictureLines:
    """*pictured* with each championship whose standings picture was never posted, in the order
    they are posted: one with a fault of *faults*, whose line is the last of *pictured*, saying
    it was posted as text; one of *undrawn*, whose line of *lines* says why. *texts* is what
    became of each championship's text."""
    posted_as_text = len(pictured.lines) - 1
    for championship in STANDINGS_ID_COLUMNS:
        label = f"{championship} standings"
        if championship in faults:
            pictured = pictured.missing(PictureMissed(
                label, _why_no_picture(faults[championship], "standings", remedy),
                texts[championship], posted_as_text,
            ))
        elif championship in undrawn:
            index = undrawn[championship]
            pictured = pictured.missing_from(
                [PictureMissed(
                    label, _why_no_picture(lines[index], "standings", remedy),
                    texts[championship], index,
                )],
                lines,
            )
    return pictured


def _text_outcomes(error: BaseException) -> dict[str, TextOutcome]:
    """What became of each championship's text where the standings' post failed on *error*: the
    championship *error* names (`FAILED_TEXT_ATTRIBUTE`) was refused or not confirmed, those
    before it were sent and those after it were not tried. Each is not tried where *error* names
    none."""
    outcomes = dict.fromkeys(STANDINGS_ID_COLUMNS, TextOutcome.NEXT)
    failed = getattr(error, FAILED_TEXT_ATTRIBUTE, None)
    if failed is None:
        return outcomes
    for championship in outcomes:
        if championship == failed:
            outcomes[championship] = (
                TextOutcome.REFUSED if isinstance(error, discord.HTTPException)
                else TextOutcome.UNCONFIRMED
            )
            break
        outcomes[championship] = TextOutcome.SENT
    return outcomes


def _handed_back(ctx: StepContext, result: dict[str, Any]) -> StepResult:
    """*result* of a try that ends with no table to post, handing back what an earlier try's
    pictures said, but for the lines on pictures never posted: this try posts nothing in their
    place, and the stop has said why they were missing."""
    kept = drawn_kept(ctx.kept)
    left_out = {each.line for each in kept.missed if each.line is not None}
    linked = kept.linked
    if linked is not None:
        linked -= sum(1 for index in left_out if index < linked)
    pictured = PictureLines(
        tuple(line for index, line in enumerate(kept.lines) if index not in left_out),
        kept.pictures, linked,
    )
    return StepResult(
        result={**result, **pictured.result()}, lines=pictured.lines, linked=pictured.linked,
        drawn=pictured.drawn(),
    )


def _standings_job(
    round_id: int, round_number: int, label: str, pending: bool, *, fresh: bool = False,
    step: str = POST_STANDINGS,
) -> PlannedStep:
    payload: dict[str, Any] = {
        "round_id": round_id, "round_number": round_number, "label": label,
        "remedy": _AMEND if pending else _STANDINGS_SYNC,
    }
    if fresh:
        payload["fresh"] = True
    return PlannedStep(step, payload)


async def plan_division_posts(
    db: aiosqlite.Connection, division_id: int, *, division_name: str | None = None,
    results_only: bool = False, standings_only: bool = False,
) -> list[PlannedStep]:
    """The jobs that rebuild everything a division's results and standings channels show, read on
    *db*: every round's results in round order, then every round's standings in round order, each
    a new message (a repost, never an edit), under the round's own lifecycle label.

    Division-wide rather than one round, since a repost lands at the bottom of a channel and
    replacing one round alone would read 2, 3, 4, 5, 1. A round with no ACTIVE session had nothing
    posted and plans none; a channel the division was never given plans none of its jobs.

    With *division_name*, every job carries it as `"division"` and `not_done` names it ("Round 2's
    Feature Race results in Pro were not posted"): a change that reposts several divisions says
    which. Planned with none, as the amendment's rebuild plans them, the lines name no division.

    With *results_only*, the standings jobs are left out: `/results rounds sync` reposts the
    results, and the standings are `/results standings sync`'s.

    With *standings_only*, the results jobs are left out and each standings job is the one that
    draws the round's standings again from its results when it runs (`post_standings_afresh`,
    which `/results standings sync` plans), not the one that draws the stored snapshot.

    Where the league keeps only the latest round's standings (`standings_kept_on`), the standings
    jobs are one, for the latest raced round; every round's results jobs stay.
    """
    config = await (
        await db.execute(
            "SELECT results_channel_id, standings_channel_id FROM division_results_config "
            "WHERE division_id = ?",
            (division_id,),
        )
    ).fetchone()
    if config is None:
        return []
    pending = await pending_completion_on(db)
    held = await season_service.division_rounds_in_order_on(db, division_id)
    raced = await _rounds_with_active_session(db, [r.id for r in held])
    rounds: list[dict[str, Any]] = [
        {"id": r.id, "round_number": r.round_number, "status": r.status}
        for r in held if r.id in raced
    ]
    only_the_latest = await standings_kept_on(db) is StandingsKept.LATEST
    results: list[PlannedStep] = []
    standings: list[PlannedStep] = []
    for rnd in rounds:
        label = _label_from_status(rnd["status"] or "")
        if config["results_channel_id"] and not standings_only:
            sessions = await (
                await db.execute(
                    "SELECT id, session_type FROM session_results "
                    "WHERE round_id = ? AND status IN ('ACTIVE', 'CANCELLED') ORDER BY id",
                    (rnd["id"],),
                )
            ).fetchall()
            for session in _in_running_order(sessions):
                results.append(PlannedStep(POST_SESSION_RESULTS, {
                    "session_id": int(session["id"]), "round_id": int(rnd["id"]), "label": label,
                    "round_number": rnd["round_number"],
                    "session": f"{_session_name(session['session_type'])} results",
                    "remedy": _AMEND if pending else _RESULTS_SYNC,
                }))
        if (
            config["standings_channel_id"] and not results_only
            and not (only_the_latest and rnd is not rounds[-1])
        ):
            standings.append(_standings_job(
                int(rnd["id"]), rnd["round_number"], label, pending, fresh=True,
                step=POST_STANDINGS_AFRESH if standings_only else POST_STANDINGS,
            ))
    planned = [*results, *standings]
    if division_name is not None:
        for step in planned:
            step.payload["division"] = division_name
    return planned


async def _rounds_with_active_session(db: aiosqlite.Connection, round_ids: list[int]) -> set[int]:
    """Those of *round_ids* with an ACTIVE session of results, read on *db*."""
    if not round_ids:
        return set()
    marks = ", ".join("?" for _ in round_ids)
    cursor = await db.execute(
        f"SELECT DISTINCT round_id FROM session_results "  # noqa: S608
        f"WHERE status = 'ACTIVE' AND round_id IN ({marks})",
        tuple(round_ids),
    )
    return {int(r["round_id"]) for r in await cursor.fetchall()}


async def withdraw_round_standings_on(
    db: aiosqlite.Connection, round_id: int
) -> tuple[bool, list[tuple[int, int]]]:
    """Delete the standings *round_id* holds on *db*, committing nothing, and say what was posted.

    For a round that ends cancelled after a resubmission: its provisional standings no longer
    stand for anything. Returns whether the round held any (a first submission holds none) and,
    for every message that carried the round's standings, drivers' and constructors', the channel
    it was posted in and its id, for the caller to plan the deletion of once the round's notes
    stand. A message whose channel was never recorded is taken to be in the division's present
    standings channel (`standing_posts.posted_in`), and is left out where the division has none.
    The ids are read before their row is deleted.
    """
    facts = await season_service.round_facts_on(db, round_id)
    if facts is None:
        return False, []
    row = await (await db.execute(
        "SELECT standings_channel_id FROM division_results_config WHERE division_id = ?",
        (facts.division_id,),
    )).fetchone()
    held = False
    posts: list[tuple[int, int]] = []
    for table in ("driver_standings_snapshots", "team_standings_snapshots"):
        count = await (await db.execute(
            f"SELECT COUNT(*) AS n FROM {table} WHERE round_id = ?", (round_id,)  # noqa: S608
        )).fetchone()
        held = held or bool(count and count["n"])
    if not held:
        return False, []
    present = None if row is None or not row["standings_channel_id"] else int(
        row["standings_channel_id"]
    )
    posted_row = await (await db.execute(
        "SELECT * FROM round_standings_posts WHERE round_id = ?", (round_id,)
    )).fetchone()
    if posted_row is not None:
        for championship, anchor_column in STANDINGS_ID_COLUMNS.items():
            if not posted_row[anchor_column]:
                continue
            anchor = int(posted_row[anchor_column])
            posted = _parse_ids(posted_row[STANDINGS_IDS_COLUMNS[championship]]) or [anchor]
            channel = standing_posts.posted_in(
                posted_row[STANDINGS_CHANNEL_COLUMNS[championship]], present
            )
            if channel is None:
                continue
            for message_id in (anchor, *posted):
                if (channel, message_id) not in posts:
                    posts.append((channel, message_id))
    await results_post_store.delete_standings_posts(db, [round_id])
    await standings_store.delete_rounds(db, [round_id])
    return True, posts


def _in_division(payload: dict[str, Any]) -> str:
    """" in Pro" where the job was planned with its division's name, else nothing."""
    division = payload.get("division")
    return f" in {division}" if division else ""


def _named_by_number(payload: dict[str, Any]) -> list[str]:
    """What a discarded `delete_message` job that never ran names where its payload carries several
    messages: each by its number in its channel, as the job's own list gives them. Empty where it
    carries one or none, which the caller names by its channel as before."""
    ids = payload.get("message_ids") or ()
    if len(ids) < 2:
        return []
    return [f"{each} in <#{payload['channel_id']}>" for each in ids]


def not_done(ctx: OutcomeContext, *, reposted: bool = False) -> list[str]:
    """One line for each posting job a league admin discarded, in the order the jobs stood.

    What was not done: a message not deleted is linked for deletion by hand, a notice left
    standing is linked too, a channel left standing is named. A deletion that left several messages
    counts them and links each. The tables not posted end with one
    line naming the commands that finish them, **both sync commands** since a league reads a
    round's results and the division's standings separately and each has its own, or
    `/results rounds amend` alone while the season is pending completion, where the sync commands
    are refused (the jobs carry which, since an outcome is formed with nothing awaited). A table
    that stopped part-way keeps the messages it had already sent, and a discard names them for
    deletion by hand: nothing else will remove them (a retry did).

    *reposted* is for a change that posts every table afresh itself once the outcome is formed (a
    review's opening whose prompt was discarded too, asking for the review again): the last line
    then says so in place of the commands, which would post the tables a second time.
    """
    lines: list[str] = []
    pending = False
    unposted = False
    for view in ctx.steps:
        result = view.result or {}
        if "discarded" not in result:
            continue
        payload = view.payload
        if view.name == POST_SESSION_RESULTS:
            unposted = True
            pending = pending or payload["remedy"] == _AMEND
            lines.append(
                f"⚠️ Round {payload.get('round_number', '?')}'s "
                f"{payload.get('session', 'results')}{_in_division(payload)} were not posted."
            )
        elif view.name in (POST_STANDINGS, POST_STANDINGS_AFRESH):
            unposted = True
            pending = pending or payload["remedy"] == _AMEND
            lines.append(
                f"⚠️ Round {payload.get('round_number', '?')}'s standings"
                f"{_in_division(payload)} were not posted."
            )
        if view.name in (POST_SESSION_RESULTS, POST_STANDINGS, POST_STANDINGS_AFRESH) and result.get("new"):
            ids = ", ".join(str(i) for i in result["new"])
            lines.append(
                f"⚠️ A part of it was posted before it stopped and stands in "
                f"<#{result['channel_id']}> (message {ids}): delete it by hand, or the "
                f"{'review' if reposted else 'sync'} will post the whole table beside it."
            )
        elif view.name == DELETE_MESSAGE:
            links = result.get("links") or _named_by_number(payload) or [
                result.get("link") or f"in <#{payload['channel_id']}>"
            ]
            if len(links) == 1:
                lines.append(f"⚠️ An earlier message could not be deleted ({links[0]}): delete it by hand.")
            else:
                lines.append(
                    f"⚠️ {len(links)} earlier messages could not be deleted "
                    f"({', '.join(links)}): delete them by hand."
                )
        elif view.name == POST_BATCH_NOTICE:
            lines.append("⚠️ The \"one moment\" notice was not posted.")
        elif view.name == DELETE_BATCH_NOTICE:
            link = result.get("link") or f"in <#{payload['channel_id']}>"
            lines.append(f"⚠️ The \"one moment\" notice could not be deleted ({link}): delete it by hand.")
        elif view.name == DELETE_CHANNEL:
            lines.append(
                f"⚠️ The channel <#{payload['channel_id']}> could not be deleted: delete it by hand."
            )
    if unposted and reposted:
        lines.append("Every table is posted again with the review.")
    elif unposted:
        lines.append(
            amend_again_line()
            if pending else
            f"Repair the cause, then run `{_RESULTS_SYNC}` and `{_STANDINGS_SYNC}`."
        )
    return lines


def with_drawn_notices(ctx: OutcomeContext, reply: str) -> str:
    """*reply* with the section its change ends in for the pictures its jobs drew with render
    notices (`drawn_notices_in`), each under the label its log line gives it with the link to the
    message holding it, after a blank line; *reply* as it stood where none was. The reply a
    results change that posts pictures (an approval, an amendment's rebuild, a sync) ends with
    ([IMG-PST-025]: a command's output carries the notices of what it drew)."""
    section = drawn_notices_section(drawn_notices_in(ctx.steps))
    return f"{reply}\n\n{section}" if section else reply


def channel_taken_down(ctx: OutcomeContext) -> int | None:
    """The id of the channel the change's `delete_channel` job has taken down (it deleted it, or
    found it already gone), None while the job is not done or was discarded and the channel stands.
    What a results change's `reply_taken_down` reads: the reply that stood in that channel went
    with it (`ChangeType.reply_taken_down`)."""
    for view in ctx.steps:
        result = view.result or {}
        if view.name == DELETE_CHANNEL and view.done and (result.get("deleted") or result.get("gone")):
            return int(view.payload["channel_id"])
    return None


# ---------------------------------------------------------------------------
# The drivers' display names
# ---------------------------------------------------------------------------


async def _describe_names(ctx: StepContext) -> str:
    return "looking up the drivers' display names for the standings"


async def _resolve_names(
    driver_names_read: AwaitedHook | None, ctx: StepContext
) -> StepResult:
    """Resolve, from Discord, the names the division's standings are drawn under.

    A job of its own before the save that recomputes the snapshots, so that the save awaits
    nothing but its connection; the names also order a full tie, so the stored classification and
    the one the league is shown cannot disagree. Read by `display_names`. The division is the
    job's own, or the one of the change's `round_id`.
    """
    try:
        guild: discord.Guild | None = await _league_guild(ctx.bot)
    except GuildUnavailable:
        # Names are not what the change cannot go on without: the standings are ordered, in a
        # full tie, by user id, and a job that needs the server stops the queue on its own.
        guild = None
    division_id = ctx.step_payload.get("division_id")
    if division_id is None:
        division_id = (await _round_row(ctx.db_path, int(ctx.payload["round_id"])))["division_id"]
    names = await standings_display_names(
        ctx.db_path, int(division_id), guild, driver_names_read
    )
    return StepResult(result={"names": names})


def display_names(ctx: StepContext, division_id: int | None = None) -> dict[int, str] | None:
    """The names the change's `names` job resolved, or None where it resolved none (the keys
    came through JSON as text).

    With *division_id*, the names of that division's `names` job (a change that resolves several
    plans one for each, its payload's `division_id`); with none, the first job done, which is how
    a change of one division reads them.
    """
    for view in ctx.steps:
        if division_id is not None and view.payload.get("division_id") != division_id:
            continue
        if view.name == NAMES and view.done:
            found = (view.result or {}).get("names")
            return None if found is None else {int(k): v for k, v in found.items()}
    return None


# ---------------------------------------------------------------------------
# What a job reads when it runs
# ---------------------------------------------------------------------------


async def _league_guild(bot: LeagueBot) -> discord.Guild:
    """The league's server through core's `league_guild`, or `GuildUnavailable` where it gives None."""
    guild = await league_guild(bot)
    if guild is None:
        raise GuildUnavailable("the league's server is not in the cache")
    return guild


class _RoundRow(TypedDict):
    """A round as core reads it with its division's results configuration as results reads it;
    the configuration's fields are None where the division has none."""

    id: int
    division_id: int
    round_number: int
    race_name: str
    status: str
    division_name: str
    results_channel_id: int | None
    standings_channel_id: int | None
    reserves_in_standings: int | None


async def _round_row(db_path: str, round_id: int) -> _RoundRow:
    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)
        if facts is None:
            raise LookupError(f"round {round_id} is not in the database")
        race_name = await track_service.grand_prix_on(db, facts.track_name)
        config = await (
            await db.execute(
                "SELECT results_channel_id, standings_channel_id, reserves_in_standings "
                "FROM division_results_config WHERE division_id = ?",
                (facts.division_id,),
            )
        ).fetchone()
    return {
        "id": facts.round_id, "division_id": facts.division_id,
        "round_number": facts.round_number,
        "race_name": race_name,
        "status": facts.status.value, "division_name": facts.division_name,
        "results_channel_id": None if config is None else config["results_channel_id"],
        "standings_channel_id": None if config is None else config["standings_channel_id"],
        "reserves_in_standings": None if config is None else config["reserves_in_standings"],
    }


def _channel(guild: discord.Guild, channel_id: int, setting: str) -> discord.TextChannel:
    """The channel *channel_id* of the guild, or a failure naming what to repair where it is gone."""
    channel = as_text_channel(guild.get_channel(channel_id))
    if channel is None:
        raise StepFailedOnDiscord(
            f"the {setting} channel <#{channel_id}> no longer exists or cannot be posted in"
        )
    return channel


async def _remove_kept(guild: discord.Guild, kept: dict[str, Any] | None, *, now: datetime) -> None:
    """Take down the messages a job's last try sent and could not take down itself.

    They are removed before the job posts again, so a retry leaves no second copy. A channel
    since deleted holds none of them. A message that cannot be removed fails the job again,
    keeping what it still has to remove.
    """
    if kept is None:
        return
    ids = [int(i) for i in kept.get("new") or []]
    channel_id = kept.get("channel_id")
    if not ids or channel_id is None:
        return
    channel = as_text_channel(guild.get_channel(int(channel_id)))
    if channel is None:
        kept["new"] = []
        return
    failures: list[discord.HTTPException] = []
    left = await _delete_posting(
        channel, ids[0], ids, label="part-posted message",
        kind="standing", now=now, failures=failures,
    )
    if left:
        # The earlier try's picture lines go on the stop, as a stop's result replaces what the
        # job kept: the retry that does remove the text must still hand them back.
        raise drawn_kept(kept).carried_by(StepFailedOnDiscord(
            f"{len(left)} message{'' if len(left) == 1 else 's'} of the earlier try could not be "
            f"removed",
            result={"new": left, "channel_id": int(channel_id)},
        )) from (failures[0] if failures else None)
    kept["new"] = []


def _stranded(error: Exception, channel_id: int) -> dict[str, Any] | None:
    """What a failed send left standing, noted on the failure, as a result."""
    left = left_standing(error).get("new")
    return {"new": left, "channel_id": channel_id} if left else None


def _deletes(
    channel_id: int, ids: list[int], what: str, *, kind: str = "standing",
    name: str = DELETE_MESSAGE, **more: Any,
) -> tuple[PlannedStep, ...]:
    """One job for *ids*, in *channel_id*, the ids once each and in order; none where there are
    none. It is a `delete_message` job, or one of *name* that runs the same step (a withdrawn
    approval question, whose payload carries *more*, its ``round_id``). The one author of the
    job's payload (``channel_id``, ``message_ids``, ``what`` and ``kind``), so that every change
    that takes down several messages of a channel plans them as one job (#637)."""
    once = list(dict.fromkeys(int(i) for i in ids))
    if not once:
        return ()
    return (PlannedStep(name, {
        **more, "channel_id": channel_id, "message_ids": once, "what": what, "kind": kind,
    }),)


def _deletes_by_channel(
    items: Iterable[tuple[int, int, str]], *, what: str, several: str | None = None,
    kind: str = "standing",
) -> tuple[PlannedStep, ...]:
    """One `delete_message` job for each channel *items* name, in the order each is first seen,
    carrying its messages. *items* are ``(channel_id, message_id, what)``: a job is called by its
    items' own ``what`` where they all share one, and by *what*, which names them together,
    otherwise. A job of several messages is called by *several*, the plural of the shared ``what``,
    where one is given. Each reads after "the earlier" in the job's description."""
    grouped: dict[int, list[tuple[int, str]]] = {}
    for channel_id, message_id, named in items:
        grouped.setdefault(int(channel_id), []).append((int(message_id), named))
    planned: list[PlannedStep] = []
    for channel_id, found in grouped.items():
        names = {named for _, named in found}
        ids = [message_id for message_id, _ in found]
        label = names.pop() if len(names) == 1 else what
        if several is not None and len(set(ids)) > 1 and label != what:
            label = several
        planned.extend(_deletes(channel_id, ids, label, kind=kind))
    return tuple(planned)


# ---------------------------------------------------------------------------
# A session's results
# ---------------------------------------------------------------------------


async def _session_row(db_path: str, session_id: int) -> aiosqlite.Row | None:
    async with get_connection(db_path) as db:
        return await (
            await db.execute(
                "SELECT id, round_id, division_id, session_type, status, config_name, "
                "       submitted_by, submitted_at "
                "FROM session_results WHERE id = ?",
                (session_id,),
            )
        ).fetchone()


def _session_name(session_type: str) -> str:
    return session_type.replace("_", " ").title()


async def _session_still_due(ctx: StepContext) -> bool:
    """A session still ACTIVE or CANCELLED (a cancelled one posts its line), and its division
    still given a results channel."""
    row = await _session_row(ctx.db_path, ctx.step_payload["session_id"])
    if row is None or row["status"] not in ("ACTIVE", "CANCELLED"):
        return False
    rnd = await _round_row(ctx.db_path, row["round_id"])
    return bool(rnd["results_channel_id"])


async def _describe_session_post(ctx: StepContext) -> str:
    row = await _session_row(ctx.db_path, ctx.step_payload["session_id"])
    if row is None:
        return "posting a session's results"
    rnd = await _round_row(ctx.db_path, row["round_id"])
    where = f" in <#{rnd['results_channel_id']}>" if rnd["results_channel_id"] else ""
    return (
        f"posting round {rnd['round_number']}'s {_session_name(row['session_type'])} "
        f"results{where}"
    )


def _names_hook(drawing: ImageDrawing | None, driver_names_read: AwaitedHook | None) -> AwaitedHook:
    """The hook a producer is handed. A step that may draw a picture must be given the hook signup
    answers, for a picture is drawn with the signup names and flags, so none raises here and the
    job fails where it is built wrong rather than posting a picture without them; a step with no
    drawing posts text only, which reads no names through it."""
    if driver_names_read is not None:
        return driver_names_read
    if drawing is not None:
        raise ValueError("a posting step that draws a picture needs the driver names hook")
    return AwaitedHook()


async def _post_session_results(
    drawing: ImageDrawing | None, driver_names_read: AwaitedHook | None, ctx: StepContext
) -> StepResult:
    payload = ctx.step_payload
    row = await _session_row(ctx.db_path, payload["session_id"])
    if row is None:
        raise LookupError(f"session result {payload['session_id']} is not in the database")
    rnd = await _round_row(ctx.db_path, row["round_id"])
    guild = await _league_guild(ctx.bot)
    if rnd["results_channel_id"] is None:
        raise LookupError(f"round {rnd['id']}'s division has no results channel")
    channel_id = int(rnd["results_channel_id"])
    channel = _channel(guild, channel_id, "results")
    await _remove_kept(guild, ctx.kept, now=ctx.now)

    session_type = SessionType(row["session_type"])
    is_sprint = str(await _round_format(ctx.db_path, row["round_id"])).upper() == "SPRINT"
    what = f"round {rnd['round_number']}'s {_session_name(row['session_type'])} results"
    if row["status"] == "CANCELLED":
        # A cancelled session has no table: its line stands in its place [RES-OUT-024].
        try:
            line = await produce_cancelled_session_line(
                ctx.db_path, _sr_from_row(row), channel, rnd["round_number"], is_sprint,
            )
        except Exception as error:
            kept = _stranded(error, channel_id)
            if kept is not None:
                raise drawn_kept(ctx.kept).carried_by(StepFailedOnDiscord(
                    "the results were posted in part and the rest was refused", result=kept
                )) from error
            raise
        ended = _handed_back(
            ctx,
            {"new": line.new, "old": line.old, "drawn": False, "channel_id": channel_id},
        )
        return dataclasses.replace(ended, then=_deletes(
            standing_posts.posted_in(line.old_channel_id, channel_id), line.old, what,
        ))
    driver_rows = await load_driver_rows(ctx.db_path, row["id"], session_type)
    points_map = points_cell_map(driver_rows)
    try:
        posted = await produce_session_results(
            ctx.db_path, _sr_from_row(row), driver_rows, points_map, channel, guild,
            rnd["round_number"], rnd["race_name"], payload["label"], is_sprint,
            # The picture on the first try alone; a retry posts the text [ARC-PST-013].
            drawing=drawing if ctx.tries == 0 else None,
            driver_names_read=_names_hook(drawing, driver_names_read),
        )
    except Exception as error:
        kept = _stranded(error, channel_id)
        drawn_lines = _with_host_remedy(
            tuple(getattr(error, DRAWN_LINES_ATTRIBUTE, ())), payload["remedy"]
        )
        pictured = framed_picture_lines(
            ctx.named, ctx.what, drawn_lines, kept=ctx.kept, label=payload["label"],
        ).plus(*_refused_picture_line(ctx, error, rnd, payload, picture="results"))
        faults = getattr(error, PICTURE_FAULTS_ATTRIBUTE, None)
        if faults:
            pictured = pictured.missing(PictureMissed(
                "results", _why_no_picture(faults["results"], "results", payload["remedy"]),
                TextOutcome.NEXT, len(pictured.lines) - 1,
            ))
        else:
            pictured = pictured.missing_from(
                _results_not_rendered(drawn_lines, payload["remedy"], TextOutcome.NEXT),
                drawn_lines,
            )
        if isinstance(error, UPLOAD_FAULTS):
            pictured = pictured.text_failed(error)
        if kept is not None:
            raise pictured.carried_by(StepFailedOnDiscord(
                "the results were posted in part and the rest was refused", result=kept
            )) from error
        if pictured.lines and isinstance(error, UPLOAD_FAULTS):
            raise pictured.carried_by(StepFailedOnDiscord(
                "the results could not be posted", result=None
            )) from error
        raise
    result = {
        "new": posted.new, "old": posted.old,
        "drawn": posted.drawn, "channel_id": channel_id,
    }
    # What the picture said when it was drawn on an earlier try, kept on that try's stop, is handed
    # back with this one's.
    drawn_lines = _with_host_remedy(posted.lines, payload["remedy"])
    pictured = framed_picture_lines(
        ctx.named, ctx.what, drawn_lines, kept=ctx.kept, label=payload["label"],
    ).text_now(TextOutcome.SENT)
    if posted.fault is not None:
        pictured = pictured.plus(picture_fallback_line(
            ctx.named, ctx.what, picture="results", division=rnd["division_name"],
            round_number=rnd["round_number"], fault=posted.fault,
            put_right=_put_right(
                "results", payload["remedy"], at_discord=posted.at_discord,
                source=posted.fault_source,
            ),
        ))
        pictured = pictured.missing(PictureMissed(
            "results", _why_no_picture(posted.fault, "results", payload["remedy"]),
            TextOutcome.SENT, len(pictured.lines) - 1,
        ))
    else:
        pictured = pictured.missing_from(
            _results_not_rendered(drawn_lines, payload["remedy"], TextOutcome.SENT), drawn_lines,
        )
    return StepResult(
        result={**result, **pictured.result()}, lines=pictured.lines, linked=pictured.linked,
        drawn=pictured.drawn(),
        then=_deletes(
            standing_posts.posted_in(posted.old_channel_id, channel_id), posted.old, what,
        ),
    )


async def _round_format(db_path: str, round_id: int) -> str:
    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)
    return "" if facts is None else facts.format.value


async def _record_session_post(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    """Save the new ids as the session's posting, and the channel they were posted in, with the
    job's mark, a picture's as a text table's. Nothing is written where the session is gone."""
    new = result.result.get("new") or []
    if not new:
        return
    session = await (
        await db.execute(
            "SELECT round_id, division_id, session_type FROM session_results WHERE id = ?",
            (ctx.step_payload["session_id"],),
        )
    ).fetchone()
    if session is None:
        return
    await results_post_store.record_session_post(
        db, session["round_id"], session["division_id"], session["session_type"], new,
        result.result["channel_id"],
    )


# ---------------------------------------------------------------------------
# A round's standings
# ---------------------------------------------------------------------------


async def _describe_standings_post(ctx: StepContext) -> str:
    rnd = await _round_row(ctx.db_path, ctx.step_payload["round_id"])
    where = f" in <#{rnd['standings_channel_id']}>" if rnd["standings_channel_id"] else ""
    return f"posting round {rnd['round_number']}'s standings{where}"


async def _post_standings(
    drawing: ImageDrawing | None,
    driver_names_read: AwaitedHook | None,
    ctx: StepContext,
    *,
    recompute: bool = False,
) -> StepResult:
    """Post one round's standings, drawing the snapshots the round stores, or with *recompute*
    the standings worked out again from the results as they stand when the job runs."""
    payload = ctx.step_payload
    round_id = payload["round_id"]
    rnd = await _round_row(ctx.db_path, round_id)
    if not rnd["standings_channel_id"]:
        return _handed_back(ctx, {"dropped": True})
    division_id = int(rnd["division_id"])
    guild = await _league_guild(ctx.bot)
    channel_id = int(rnd["standings_channel_id"])
    channel = _channel(guild, channel_id, "standings")
    await _remove_kept(guild, ctx.kept, now=ctx.now)

    if recompute:
        driver_snaps = await driver_standings_for_display(
            ctx.db_path, division_id, round_id, guild, driver_names_read
        )
        team_snaps = await standings_service.compute_team_standings(
            ctx.db_path, division_id, round_id
        )
    else:
        driver_snaps, team_snaps = await _stored_standings(
            ctx.db_path, division_id, round_id, guild, driver_names_read
        )
    show_reserves = (
        bool(rnd["reserves_in_standings"]) if rnd["reserves_in_standings"] is not None else True
    )
    try:
        tables = await produce_standings(
            ctx.db_path, division_id, round_id, rnd["round_number"], rnd["race_name"],
            channel, driver_snaps, team_snaps, guild, show_reserves, payload["label"],
            drawing=drawing if ctx.tries == 0 else None,
            driver_names_read=_names_hook(drawing, driver_names_read),
            # A retry after a part-posted try posts afresh: the earlier try went down the
            # picture path, whose tables replace what stood rather than edit it, and what it
            # sent has just been removed.
            fresh=bool(payload.get("fresh")) or _left_posted(ctx.kept),
        )
    except Exception as error:
        kept = _stranded(error, channel_id)
        drawn_lines = _with_host_remedy(
            tuple(getattr(error, DRAWN_LINES_ATTRIBUTE, ())), payload["remedy"]
        )
        pictured = framed_picture_lines(
            ctx.named, ctx.what, drawn_lines, kept=ctx.kept, label=payload["label"],
        ).plus(*_refused_picture_line(ctx, error, rnd, payload, picture="standings"))
        pictured = _standings_missed(
            pictured, drawn_lines,
            getattr(error, PICTURE_FAULTS_ATTRIBUTE, None) or {},
            getattr(error, UNDRAWN_ATTRIBUTE, None) or {},
            payload["remedy"], _text_outcomes(error),
        )
        # A retry, and the one message of a textual posting, carry both championships: what
        # became of it is what became of each.
        if isinstance(error, UPLOAD_FAULTS) and not hasattr(error, FAILED_TEXT_ATTRIBUTE):
            pictured = pictured.text_failed(error)
        if kept is not None:
            raise pictured.carried_by(StepFailedOnDiscord(
                "the standings were posted in part and the rest was refused", result=kept
            )) from error
        if pictured.lines and isinstance(error, UPLOAD_FAULTS):
            raise pictured.carried_by(StepFailedOnDiscord(
                "the standings could not be posted", result=None
            )) from error
        raise
    what = f"round {rnd['round_number']}'s standings"
    taken_down: list[tuple[int, int, str]] = []
    new: list[int] = []
    for table in tables:
        taken_down.extend(
            (standing_posts.posted_in(table.old_channel_id, channel_id), old, what)
            for old in table.old
        )
        if not table.edited:
            new.extend(table.new)
    superseded = await _superseded_standings(ctx.db_path, division_id, round_id, channel_id)
    taken_down.extend(superseded.messages)
    then = _deletes_by_channel(taken_down, what="standings")
    result = {
        "tables": [
            {"new": t.new, "old": t.old, "edited": t.edited, "championship": t.championship}
            for t in tables
        ],
        "new": new, "channel_id": channel_id,
        "division_id": division_id, "round_id": round_id,
        "superseded_rounds": superseded.rounds, "opening": superseded.opening,
    }
    failed = next((t for t in tables if t.fault is not None), None)
    fault = failed.fault if failed is not None else None
    # What the pictures said when they were drawn on an earlier try, kept on that try's stop, is
    # handed back with this one's.
    drawn_lines = _with_host_remedy(
        tuple(line for t in tables for line in t.lines), payload["remedy"]
    )
    pictured = framed_picture_lines(
        ctx.named, ctx.what, drawn_lines, kept=ctx.kept, label=payload["label"],
    ).text_now(TextOutcome.SENT)
    if fault is not None:
        pictured = pictured.plus(picture_fallback_line(
            ctx.named, ctx.what, picture="standings", division=rnd["division_name"],
            round_number=rnd["round_number"], fault=fault,
            put_right=_put_right(
                "standings", payload["remedy"],
                at_discord=failed is not None and failed.at_discord,
                source=FaultSource.LEAGUE if failed is None else failed.fault_source,
            ),
        ))
    pictured = _standings_missed(
        pictured, drawn_lines,
        {t.championship: t.fault for t in tables if t.championship and t.fault is not None},
        {
            t.championship: t.undrawn_line
            for t in tables if t.championship and t.undrawn_line is not None
        },
        payload["remedy"], dict.fromkeys(STANDINGS_ID_COLUMNS, TextOutcome.SENT),
    )
    return StepResult(
        result={**result, **pictured.result()}, lines=pictured.lines, linked=pictured.linked,
        drawn=pictured.drawn(), then=then,
    )


@dataclasses.dataclass(frozen=True)
class _Superseded:
    """What a standings post under "only the latest" takes down, as the job finds it when it runs:
    each message with the channel it stands in and what to call it, the rounds' ids to clear
    (round and championship) and the opening classification's (championship)."""

    messages: list[tuple[int, int, str]] = dataclasses.field(default_factory=list)
    rounds: list[tuple[int, str]] = dataclasses.field(default_factory=list)
    opening: list[str] = dataclasses.field(default_factory=list)


def _standing_messages(
    row: aiosqlite.Row, championship: str, present: int, what: str, into: _Superseded
) -> bool:
    """Add to *into* every message *row* records for *championship*, in the channel it was posted
    in, and say whether it recorded any."""
    anchor = row[STANDINGS_ID_COLUMNS[championship]]
    if not anchor:
        return False
    posted = _parse_ids(row[STANDINGS_IDS_COLUMNS[championship]]) or [int(anchor)]
    channel = standing_posts.posted_in(row[STANDINGS_CHANNEL_COLUMNS[championship]], present)
    for message_id in dict.fromkeys((int(anchor), *posted)):
        into.messages.append((channel, message_id, what))
    return True


async def _superseded_standings(
    db_path: str, division_id: int, round_id: int, present: int
) -> _Superseded:
    """What *round_id*'s standings post takes down where the league keeps only the latest round's:
    every other round's standings of the division and its opening classification, each in the
    channel it was posted in, read when the job runs. Never the final classification, which stands
    beside the last round's. Nothing where every round's standings are kept.

    Read when the job runs and not when it is planned, since a reading at planning could be stale
    by the time the lane reaches the job; and read here, by the job every standings post goes
    through, so that a sync, a correction and the apply that puts a channel right all take down
    what is superseded by one reading, none leaving earlier standings to pile up.

    *present* is the division's standings channel, where one was posted without its channel
    recorded."""
    found = _Superseded()
    async with get_connection(db_path) as db:
        if await standings_kept_on(db) is not StandingsKept.LATEST:
            return found
        rows = await (await db.execute(
            "SELECT * FROM round_standings_posts WHERE division_id = ? AND round_id != ?",
            (division_id, round_id),
        )).fetchall()
        opening = await (await db.execute(
            "SELECT * FROM classification_posts WHERE division_id = ? AND occasion = ?",
            (division_id, ClassificationOccasion.SEASON_OPENING.value),
        )).fetchone()
        numbers = {
            r.id: r.round_number
            for r in await season_service.division_rounds_in_order_on(db, division_id)
        }
    for row in rows:
        what = f"round {numbers.get(int(row['round_id']), '?')}'s standings"
        for championship in STANDINGS_ID_COLUMNS:
            if _standing_messages(row, championship, present, what, found):
                found.rounds.append((int(row["round_id"]), championship))
    if opening is not None:
        for championship in STANDINGS_ID_COLUMNS:
            if _standing_messages(opening, championship, present, "opening classification", found):
                found.opening.append(championship)
    return found


def _left_posted(kept: dict[str, Any] | None) -> bool:
    """True where an earlier try left a table posted in part, which this try's text replaces
    afresh: what it kept beside what its pictures said (`DRAWN_KEYS`) is not one."""
    return any(key not in DRAWN_KEYS for key in kept or {})


async def _post_standings_afresh(
    drawing: ImageDrawing | None, driver_names_read: AwaitedHook | None, ctx: StepContext
) -> StepResult:
    """`/results standings sync`'s job: a round's standings recomputed, then posted anew."""
    return await _post_standings(drawing, driver_names_read, ctx, recompute=True)


async def _stored_standings(
    db_path: str,
    division_id: int,
    round_id: int,
    guild: discord.Guild,
    driver_names_read: AwaitedHook | None,
) -> tuple[list[DriverStandingsSnapshot], list[TeamStandingsSnapshot]]:
    """The standings the round's snapshots hold, which a posting draws.

    The snapshot is the order a league was shown, and the save that changed the round's points
    has recomputed it (on names the `names` job resolved), so a posting draws what is stored
    rather than computing it a second time. Where the round holds no snapshot, or no team's, the
    standings are computed as they always were.
    """
    async with get_connection(db_path) as db:
        drivers = await (await db.execute(
            "SELECT driver_user_id, standing_position, total_points, finish_counts, "
            "       first_finish_rounds FROM driver_standings_snapshots "
            "WHERE round_id = ? AND division_id = ? ORDER BY standing_position",
            (round_id, division_id),
        )).fetchall()
        teams = await (await db.execute(
            "SELECT team_instance_id, standing_position, total_points, finish_counts, "
            "       first_finish_rounds FROM team_standings_snapshots "
            "WHERE round_id = ? AND division_id = ? ORDER BY standing_position",
            (round_id, division_id),
        )).fetchall()
        division_rounds = await season_service.division_rounds_on(db, division_id)
        marks = ", ".join("?" for _ in division_rounds)
        raced = {
            int(r["driver_user_id"]) for r in await (await db.execute(
                "SELECT rsr.driver_user_id FROM race_session_results rsr "  # noqa: S608
                "JOIN session_results sr ON sr.id = rsr.session_result_id "
                f"WHERE sr.round_id IN ({marks}) AND sr.status = 'ACTIVE' "
                "UNION SELECT qsr.driver_user_id FROM qualifying_session_results qsr "
                "JOIN session_results sr ON sr.id = qsr.session_result_id "
                f"WHERE sr.round_id IN ({marks}) AND sr.status = 'ACTIVE'",
                (*division_rounds, *division_rounds),
            )).fetchall()
        } if division_rounds else set()
    if drivers:
        driver_snaps = [
            DriverStandingsSnapshot(
                id=0, round_id=round_id, division_id=division_id,
                driver_user_id=int(r["driver_user_id"]),
                standing_position=int(r["standing_position"]),
                total_points=int(r["total_points"]),
                finish_counts={int(k): v for k, v in json.loads(r["finish_counts"]).items()},
                first_finish_rounds={
                    int(k): v for k, v in json.loads(r["first_finish_rounds"]).items()
                },
                race_participant=int(r["driver_user_id"]) in raced,
            )
            for r in drivers
        ]
    else:
        driver_snaps = await driver_standings_for_display(
            db_path, division_id, round_id, guild, driver_names_read
        )
    if teams:
        team_snaps = [
            TeamStandingsSnapshot(
                id=0, round_id=round_id, division_id=division_id,
                team_instance_id=int(r["team_instance_id"]),
                standing_position=int(r["standing_position"]),
                total_points=int(r["total_points"]),
                finish_counts={int(k): v for k, v in json.loads(r["finish_counts"]).items()},
                first_finish_rounds={
                    int(k): v for k, v in json.loads(r["first_finish_rounds"]).items()
                },
            )
            for r in teams
        ]
    else:
        team_snaps = await standings_service.compute_team_standings(
            db_path, division_id, round_id
        )
    return driver_snaps, team_snaps


async def _record_standings_post(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    """Save each table's ids with the job's mark: an edit keeps its anchor, a post names its own."""
    if result.result.get("dropped"):
        return
    for table in result.result["tables"]:
        if table["championship"] is None:
            continue
        # A table with nothing new is a championship whose message a text table replaced: its
        # id is forgotten, the old message coming down in its own job.
        new = table["new"]
        await set_standings_message_id_on(
            db, result.result["division_id"], result.result["round_id"],
            new[0] if new else None, table["championship"],
            message_ids=json.dumps(new) if new else None, channel_id=result.result["channel_id"],
        )
    # What the post took down under "only the latest" is forgotten with it, so that nothing later
    # reaches for a message already gone.
    for round_id, championship in result.result.get("superseded_rounds", []):
        await set_standings_message_id_on(
            db, result.result["division_id"], round_id, None, championship
        )
    for championship in result.result.get("opening", []):
        await set_classification_message_id_on(
            db, result.result["division_id"], ClassificationOccasion.SEASON_OPENING, None,
            championship,
        )


# ---------------------------------------------------------------------------
# Taking an old message down
# ---------------------------------------------------------------------------


async def _describe_delete(ctx: StepContext) -> str:
    payload = ctx.step_payload
    return f"deleting the earlier {payload.get('what', 'message')} in <#{payload['channel_id']}>"


async def _delete_message(ctx: StepContext) -> StepResult:
    """Delete the old messages of one channel a job names, judging their age by the job's clock
    (`ctx.now`): a message already gone, or its channel, completes the job.

    The ids are the payload's ``message_ids``, or its one ``message_id`` where the planner names a
    single message whose record reads it. They go through `_delete_posting`, in one request where
    they are young enough and the bot may manage messages in the channel, one at a time otherwise.
    A refusal stops the queue once, naming which are left, and their links, for the next try, which
    deletes only those, and for a Discard to name (`not_done`). One message left keeps the words
    of a single message ("the earlier message could not be deleted"); several are counted."""
    payload = ctx.step_payload
    guild = await _league_guild(ctx.bot)
    channel = as_text_channel(guild.get_channel(int(payload["channel_id"])))
    if channel is None:
        return StepResult(result={"gone": True})
    kept = ctx.kept or {}
    if "left" in kept:
        ids = [int(i) for i in kept["left"]]
    elif "message_ids" in payload:
        ids = [int(i) for i in payload["message_ids"]]
    else:
        ids = [int(payload["message_id"])]
    failures: list[discord.HTTPException] = []
    left = await _delete_posting(
        channel, ids[0], ids, label=payload.get("what", "message"),
        kind=payload["kind"], now=ctx.now, failures=failures,
    )
    if left:
        several = f"{len(left)} earlier messages could not be deleted"
        raise StepFailedOnDiscord(
            "the earlier message could not be deleted" if len(left) == 1 else several,
            notice=None if len(left) == 1 else several,
            result={
                "left": left,
                "links": [channel.get_partial_message(i).jump_url for i in left],
            },
        ) from (failures[0] if failures else None)
    return StepResult(result={"deleted": True})


# ---------------------------------------------------------------------------
# The batch notice
# ---------------------------------------------------------------------------


async def _describe_notice_post(ctx: StepContext) -> str:
    return f"posting the notice that results are being updated in <#{ctx.step_payload['channel_id']}>"


async def _describe_notice_delete(ctx: StepContext) -> str:
    return f"deleting the notice that results are being updated in <#{ctx.step_payload['channel_id']}>"


async def _post_batch_notice(ctx: StepContext) -> StepResult:
    """Post the notice that results are being updated, completing with nothing posted where its
    channel is gone from the server: nobody is there to read it, and a stop would hold back the
    replacement of a submission channel deleted by hand."""
    guild = await _league_guild(ctx.bot)
    channel_id = int(ctx.step_payload["channel_id"])
    if channel_gone(guild, channel_id):
        return StepResult(result={"gone": True})
    channel = _channel(guild, channel_id, "submission")
    message = (await send_notice(
        channel,
        ctx.step_payload.get("text") or DEFAULT_NOTICE,
        mentions=discord.AllowedMentions.none(),
    ))[-1]
    return StepResult(
        result={"message_id": message.id, "channel_id": channel_id, "link": message.jump_url}
    )


def _posted_notice(ctx: StepContext) -> dict[str, Any] | None:
    """The result of the notice job that posted the notice in this job's channel, if it did."""
    for view in reversed(ctx.steps):
        result = view.result or {}
        if (
            view.name == POST_BATCH_NOTICE
            and view.payload.get("channel_id") == ctx.step_payload["channel_id"]
            and result.get("message_id") is not None
        ):
            return result
    return None


async def _notice_posted(ctx: StepContext) -> bool:
    """The notice is deleted only if it was posted: a discarded post leaves nothing to delete."""
    return _posted_notice(ctx) is not None


async def _delete_batch_notice(ctx: StepContext) -> StepResult:
    posted = _posted_notice(ctx)
    if posted is None:
        return StepResult(result={"dropped": True})
    guild = await _league_guild(ctx.bot)
    channel = as_text_channel(guild.get_channel(int(posted["channel_id"])))
    if channel is None:
        return StepResult(result={"gone": True})
    try:
        await delete_notice(channel.get_partial_message(int(posted["message_id"])))
    except discord.NotFound:
        raise
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(
            "the notice could not be deleted", result={"link": posted.get("link")}
        ) from error
    return StepResult(result={"deleted": True})


# ---------------------------------------------------------------------------
# Taking a channel down
# ---------------------------------------------------------------------------


async def _describe_channel_delete(ctx: StepContext) -> str:
    payload = ctx.step_payload
    return f"deleting the {payload.get('what', 'channel')} <#{payload['channel_id']}>"


async def _delete_channel(ctx: StepContext) -> StepResult:
    """Delete a round's submission or amendment channel: a channel already gone completes the job.

    The job's `record` forgets the amendment record that names the channel, as
    the closing of a submission has always done once the channel has gone, so a channel that could not be
    deleted keeps it for the retry.
    """
    payload = ctx.step_payload
    guild = await _league_guild(ctx.bot)
    channel = guild.get_channel(int(payload["channel_id"]))
    if channel is None:
        return StepResult(result={"gone": True})
    try:
        await delete_round_channel(
            channel, reason=payload.get("reason") or "Results submission complete"
        )
    except discord.NotFound:
        raise
    except discord.HTTPException as error:
        raise StepFailedOnDiscord("the channel could not be deleted") from error
    return StepResult(result={"deleted": True})


async def _record_channel_deleted(
    db: aiosqlite.Connection, ctx: StepContext, _result: StepResult
) -> None:
    """Forget the amendment record naming the channel, in the save that marks the deletion done:
    scoped by the channel as well as the round, since a fresh amendment of the round may by now
    hold its own record."""
    payload = ctx.step_payload
    await round_amendment_store.delete_in_channel(
        db, int(payload["round_id"]), int(payload["channel_id"])
    )


async def _record_submission_channel_gone(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    """Forget the amendment record naming the channel and the round's submission row, in the save
    that marks a cancellation's deletion done: the row's going is the end of that conversation, so
    a paste still waiting on the channel's lane is found no longer due when its turn comes, rather
    than refused in a channel that is no longer there. Scoped by the channel as well as the round,
    as the amendment record's forgetting is."""
    await _record_channel_deleted(db, ctx, result)
    payload = ctx.step_payload
    await submission_store.forget_in_channel(
        db, int(payload["round_id"]), int(payload["channel_id"])
    )


def cancellation_delete_step() -> Step:
    """The step a cancellation deletes a round's submission channel with: `DELETE_CHANNEL`, whose
    record also ends the submission's conversation by deleting its row."""
    return dataclasses.replace(posting_steps()[DELETE_CHANNEL], record=_record_submission_channel_gone)


def cancellation_steps() -> dict[str, Step]:
    """The steps results plans in a cancellation of rounds, by name: the deletion of a submission
    channel. Subscribed to core's `cancellation_steps`."""
    return {DELETE_CHANNEL: cancellation_delete_step()}


__all__ = [
    "cancellation_steps", "cancellation_delete_step", "channel_taken_down", "NO_REMEDY", "WITHDRAW_APPROVAL", "NAMES", "display_names", "DEFAULT_NOTICE", "DELETE_BATCH_NOTICE", "DELETE_CHANNEL", "DELETE_MESSAGE", "POST_BATCH_NOTICE",
    "POST_SESSION_RESULTS", "POST_STANDINGS", "POST_STANDINGS_AFRESH", "not_done", "plan_division_posts", "plan_posts", "posting_steps",
]
