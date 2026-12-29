"""A season review on the change queue.

A season review is a report posted in the review's channel and, below it, the question with its
Approve button. This file holds the change that posts one and the change that takes one down.

**`season.review.post`** is the reviewer's: the whole review is posted by its jobs, in order, so
that a stopped queue holds it whole and a post Discord refuses stops the queue (core
specification [COR-REV-006]). Its payload is ``channel_id``, ``season_id``,
``reviewer_id``, ``review`` (the command), ``pictures`` (each ``name``, ``division_id``, ``kind``,
``text``, ``after_sections``, how many report sections are posted before it, none meaning none,
and where the review draws it so, ``include_uncommitted`` or ``season_number``),
``report`` (its sections, in order), ``question`` (its text, or none where the review offers no
question) and ``evidence`` (what the report was computed from, kept with the question). Its jobs:

- `post_drawing_notice`, where pictures are due, then the report's sections with one `draw_and_post`
  per picture slotted in after the sections it follows, and `delete_drawing_notice` straight after
  the last picture, so a picture stands under the division it belongs to. A picture is drawn by
  the callable the builder hands the factory, off the event loop, and posted with its text in
  place of it where Discord refuses the file (the same try). A send the connection drops on stops
  the queue too, the text not tried after a picture's. What the picture said (its notices, why it
  was not drawn, what became of its text) goes with the result and with every stop
  (`DrawnKept`); every try draws it again, so a try that posts tells its own picture's alone. A
  picture that will not draw (a render fault, not Discord's) stops nothing: its
  text stands in, the fault is kept on the job, and the question is withheld. The
  reviewer is told which pictures did not draw in their reply, and the fault is written to the log
  channel besides, since the queue does not say whether a reply could be updated;
- `post_report`, one per section, the sections after the last picture following the notice's
  deletion;
- `post_question`, whose record writes the review's `season_review_prompts` row (every report id,
  the evidence) and whose line records who ran the review; the Approve button is the view the
  builder's factory makes. Where a picture would not draw it posts nothing and records nothing,
  and `arm_expiry` finds no question to arm the five minutes from;
- `arm_expiry`, which arms the `review_expiry` timer through the scheduler the builder handed,
  five minutes after the question's job was marked done: the five minutes start when the question
  appears.

**`season.review.take_down`** is the bot's, asked for when a review ends: its five minutes ran out
(`expired`), the bot started again with the review standing (`restart`), a press was refused upon
a changed state (`refused`) or because the five minutes were up (`late`), or Approve was accepted
(`confirmed`). Its payload is ``channel_id``,
``question_id``, ``report_ids``, ``reviewer_id``, ``review`` (the command that posted it, such as
`/season placements-review`) and ``ending``, and optionally ``verb`` (what the review would have
done, ``confirmed`` unless told) and ``press_failed`` (an earlier press failed and may have been
partly done). Its jobs are:

- one `delete_messages`, for every message of the review, the question first, then the report,
  through `_delete_review_messages`: in one request where the messages are under fourteen days old
  and the bot may manage messages in the channel, and one at a time otherwise (`bulk_delete`). A
  message already gone, or its channel, completes the job, and Discord's refusal of any stops the
  queue once, naming how many were refused, a retry deleting only those left and a Discard
  leaving them for deletion by hand. A channel the cache lacks, as it does at a restart, is
  fetched from Discord before it is taken to be gone;
- `post_expiry`, but where the review was confirmed: the notice pinging the reviewer alone and
  naming the command to run again. It says the review expired (`expired`, `late`), expired while
  the bot was restarting (`restart`), or was closed because the season has changed (`refused`). A
  channel that is gone is nothing to tell. It also reads the reviewer's name, as a save waits on no
  second connection;
- `forget`, a save: the `season_review_prompts` row goes, and, but where the review was confirmed
  or its end is the refusal's (`refused`, `late`), the log line records the review's lapse, naming
  the reviewer.
  Messages a Discard left standing are named, each as a link to the message, or by its id in its
  channel where no league server is recorded, in a line of their own, for deletion by hand. It
  cannot be discarded: the review's row would stay on the bot's record, and the next restart
  would tell the reviewer it expired and record it as lapsed.

A job that fails stops the queue (core specification [COR-QUE-030]).

Nothing is posted with a mention: a review names people, it does not summon them (the notice of an
expired or closed review alone pings, and the reviewer alone).
"""

from __future__ import annotations

import asyncio
import contextvars
import dataclasses
import json
import logging
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar

import aiosqlite
import discord

from leaguebot.core.models.fault_source import FaultSource, FaultWords
from leaguebot.core.stores import season_store
from leaguebot.core.services.modules.image_drawing import picture_remedy, why_not_drawn
from leaguebot.core.services.settings.config_service import league_server_id_on
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    ChangeOrigin,
    GuildUnavailable,
    PlannedStep,
    StepFailedOnDiscord,
    RESULT_DRAWN,
    RESULT_NOTICES,
    StepKind,
    StepResult,
    Verdict,
    DrawnNotices,
    PictureMissed,
    TextOutcome,
    drawn_kept,
)
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.queue_records import (
    step_done_at_on,
    unfinished,
)
from leaguebot.framework.services.queue.change_types import (
    Ahead,
    ChangeType,
    CheckContext,
    OutcomeContext,
    drawn_notices_of,
    Step,
    StepContext,
)
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.framework.services.posting.bulk_delete import delete_several
from leaguebot.framework.services.posting.notice_handler import (
    delete_notice, delete_notices, send_notice,
)
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS, describe_fault
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import (
    PictureLines, abandoned_line, drawn_notices_line, drawn_notices_section, name_of_member,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.jobs.scheduler import SchedulerService
    from leaguebot.framework.utils.league_bot import LeagueBot

log = logging.getLogger(__name__)

POST = "season.review.post"
TIMER = "review_expiry"
#: How long a review's question can be answered, from when it appears. A review is a photograph of
#: the season at the moment it was posted, and its button commits on the strength of it, so a
#: manager who edits a round, moves a channel or reseats a driver and then presses a button from
#: half an hour ago would approve a season nobody has actually reviewed. Five minutes is long
#: enough to read the report and short enough that little can have changed.
REVIEW_WINDOW = timedelta(minutes=5)
POST_DRAWING_NOTICE = "post_drawing_notice"
DRAW_AND_POST = "draw_and_post"
DELETE_DRAWING_NOTICE = "delete_drawing_notice"
POST_REPORT = "post_report"
POST_QUESTION = "post_question"
ARM_EXPIRY = "arm_expiry"
DRAWING_NOTICE = "\U0001f3a8 Drawing the graphics for this review \u2014 one moment."
#: How a picture's message is headed, by the kind of picture.
PICTURE_HEADINGS = {"calendar": "\U0001f4c5 **Calendar**", "lineup": "\U0001f3ce\ufe0f **Lineup**"}

class DrawnPicture(NamedTuple):
    """A review's picture drawn to a file, with the drawing's words for what it survived (its
    render notices), for the job that posts it to record among its own lines."""

    path: Path
    notices: tuple[str, ...] = ()


class PictureNotDrawn(RuntimeError):
    """A review's picture the renderer would not draw, with the render notices it was drawn with
    before it failed, which the job that posts the picture records among its own lines beside the
    fault: what a drawing noticed is not lost with the picture. *fault* is the drawing's own
    words for why, and *source* says where the fault lies: the league's own template or artwork
    unless the drawing said otherwise. Words marked with their bare reason (`FaultWords`) give it
    as `reason`, for what says why in words of its own, the stop notice; else `reason` is *fault*.
    Whatever else a drawing raises is a fault in the bot."""

    def __init__(
        self, fault: str, notices: tuple[str, ...] = (),
        source: FaultSource = FaultSource.LEAGUE,
    ) -> None:
        super().__init__(fault)
        self.notices = notices
        self.source = source
        self.reason = fault.reason if isinstance(fault, FaultWords) else fault


#: Draws a review's picture to a file, raising where it will not draw: the file alone, or the file
#: with the notices it was drawn with. It is synchronous and the change runs it in a worker
#: thread; the builder makes it.
ReviewDrawing = Callable[[Mapping[str, Any]], Path | DrawnPicture]
#: The view of the question's Approve button, made from the post's payload by the builder's
#: factory; not made where a picture did not draw.
ApproveViewFactory = Callable[[dict[str, Any]], discord.ui.View]

_HOST_LOOP: contextvars.ContextVar[asyncio.AbstractEventLoop | None] = contextvars.ContextVar(
    "season_review_host_loop", default=None
)
_T = TypeVar("_T")


def await_from_worker(coroutine: Coroutine[Any, Any, _T]) -> _T:
    """Run *coroutine* to its end from the worker thread a picture is drawn in.

    The drawing the builder hands the change is synchronous, and a picture's render is not: it
    reads the bot's services and, where a driver has no portrait, fetches it through Discord's
    own session, which belongs to the bot's event loop. So the change records that loop where the
    worker thread inherits it, and the coroutine runs there; the loop is free meanwhile, the job
    awaiting the thread. Where no loop was recorded (a drawing called by hand) the coroutine runs
    on a loop of its own.
    """
    loop = _HOST_LOOP.get()
    if loop is None:
        return asyncio.run(coroutine)
    return asyncio.run_coroutine_threadsafe(coroutine, loop).result()


TAKE_DOWN = "season.review.take_down"
DELETE_MESSAGES = "delete_messages"
POST_EXPIRY = "post_expiry"
FORGET = "forget"
#: How a review ends: approved, left unanswered five minutes, found standing at a restart, its
#: press refused upon a changed state, or its press refused because the five minutes were up.
CONFIRMED, EXPIRED, RESTART, REFUSED, LATE = "confirmed", "expired", "restart", "refused", "late"

#: What became of a review's button (`_PRESSES`): a press is being worked, the five minutes ran out
#: meanwhile, a press hit a fault and the review stands, or a take-down is asked and the button is
#: spent.
UNDER_WAY, TIMER_FIRED, FAILED, TAKING_DOWN = "UNDER_WAY", "TIMER_FIRED", "FAILED", "TAKING_DOWN"
#: What a review says it has not done when it lapses, by the family of its button.
VERBS = {"approve": "approved"}

#: What became of each standing review's button, by the id of its question. It is held in memory
#: and not on the row: only the button and the timer of the running bot read it, no change type
#: does, and a restart takes every standing review down (`RESTART`), whose lapse reads no mark, so
#: nothing is lost by it. The restart's take-down wins over a late expiry timer because the
#: scheduler is paused until start-up has ended, so `RESTART` is always the one asked. Written
#: outside any queued change, as a row's column would have been, which would have been a save
#: [ARC-CHG-001] forbids. Cleared with the league's other in-memory state (`forget_presses`), and
#: by the take-down's `forget` job with the row.
_PRESSES: dict[int, str] = {}

__all__ = [
    "ARM_EXPIRY", "ApproveViewFactory", "CONFIRMED", "DELETE_DRAWING_NOTICE", "DELETE_MESSAGES",
    "DRAW_AND_POST", "DRAWING_NOTICE", "EXPIRED", "FORGET", "LATE", "POST", "POST_DRAWING_NOTICE",
    "POST_EXPIRY", "POST_QUESTION", "POST_REPORT", "REFUSED", "RESTART", "REVIEW_WINDOW",
    "FAILED", "ReviewDrawing", "claim_take_down", "forget_presses", "mark_press",
    "recover_expired_review_prompts", "release_take_down", "take_review_down_before",
    "StandingReview", "TAKE_DOWN", "TAKING_DOWN", "TIMER_FIRED", "TIMER", "UNDER_WAY", "VERBS",
    "await_from_worker", "season_review_post_change", "season_review_take_down_change",
]


async def _review_channel(bot: Any, channel_id: int) -> discord.TextChannel | None:
    """The channel a review stands in, or None where it is gone: found in the cache, then on the
    league's server, then fetched.

    A restart takes a review down while the cache may not yet hold every channel, and a cache
    miss looks like a deleted channel, so trusting the cache alone would count a message still
    standing as gone with its channel. A channel Discord says is gone, or that the bot may not
    see, is gone; a fetch that fails otherwise stops the queue, the review's row standing until
    the try after, Retry or Discard.
    """
    channel = as_text_channel(bot.get_channel(channel_id))
    if channel is not None:
        return channel
    guild = await league_guild(bot)
    if guild is not None:
        channel = as_text_channel(guild.get_channel(channel_id))
        if channel is not None:
            return channel
    try:
        return as_text_channel(await bot.fetch_channel(channel_id))
    except (discord.NotFound, discord.Forbidden):
        return None
    except discord.HTTPException as exc:
        raise StepFailedOnDiscord("the review's channel could not be looked up") from exc


async def _delete_review_messages(ctx: StepContext) -> StepResult:
    """The step that deletes the review's messages, judging their age by the job's clock
    (`ctx.now`).

    The messages go through `bulk_delete.delete_several`, in one request where they are young
    enough and the bot may manage messages in the channel, and one at a time otherwise, the
    question first. A channel that is gone completes the job (the messages went with it), as does
    a message already gone; a refusal from Discord stops the queue once, keeping which messages
    are left, and their links, for the next try to delete and a Discard to name. A try that
    follows a stop deletes only what the one before left.

    This is not `standing_posts`' delete step with another lookup, nor a reuse of it: the
    take-down also runs at a restart, when the channel is in no cache, so the channel is fetched
    from Discord (`_review_channel`) before it is taken to be gone, where the shared step asks the
    league's server and counts a missing channel as gone."""
    payload = ctx.step_payload
    channel = await _review_channel(ctx.bot, int(payload["channel_id"]))
    if channel is None:
        return StepResult(result={"gone": True})
    kept = ctx.kept or {}
    ids = [int(i) for i in (kept["left"] if "left" in kept else payload["message_ids"])]
    left, failures = await delete_several(
        channel, ids, now=ctx.now, one=delete_notice, together=delete_notices,
    )
    if left:
        reason = (
            "1 message of the review could not be deleted" if len(left) == 1
            else f"{len(left)} messages of the review could not be deleted"
        )
        # Raised from the refusal, so the stop names that kind of fault; the count is its notice.
        raise StepFailedOnDiscord(
            reason,
            notice=reason,
            result={
                "left": left,
                "links": [channel.get_partial_message(i).jump_url for i in left],
            },
        ) from failures[0]
    return StepResult(result={"deleted": True})


def season_review_take_down_change() -> ChangeType:
    """The `season.review.take_down` change type, for the builder to register."""

    async def check(_ctx: CheckContext) -> Verdict:
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        channel_id = int(payload["channel_id"])
        planned = [
            PlannedStep(DELETE_MESSAGES, {
                "channel_id": channel_id,
                "message_ids": [int(i) for i in (payload["question_id"], *payload["report_ids"])],
                "what": "review messages",
            })
        ]
        shared = {
            key: payload[key] for key in ("channel_id", "reviewer_id", "review", "ending")
        }
        shared.update({key: payload[key] for key in ("verb", "press_failed") if key in payload})
        if payload["ending"] != CONFIRMED:
            planned.append(PlannedStep(POST_EXPIRY, dict(shared)))
        planned.append(PlannedStep(FORGET, {**shared, "question_id": int(payload["question_id"])}))
        return tuple(planned)

    @posts_in_a_job
    async def post_expiry(ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        reviewer = int(payload["reviewer_id"])
        named = await name_of_member(ctx.bot, reviewer)
        channel = await _review_channel(ctx.bot, int(payload["channel_id"]))
        if channel is None:
            return StepResult(result={"named": named, "no_channel": True})
        review = payload["review"]
        if payload["ending"] == RESTART:
            text = (
                f"⏱️ <@{reviewer}> your review expired while the bot was restarting and can no "
                f"longer be answered. Run `{review}` again."
            )
        elif payload["ending"] == REFUSED:
            text = (
                f"⛔ <@{reviewer}> your review was closed because the season has changed. "
                f"Run `{review}` again."
            )
        else:
            text = (
                f"⏱️ <@{reviewer}> your review has expired and can no longer be answered. "
                f"Run `{review}` again."
            )
        await send_notice(
            channel, text,
            mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=[discord.Object(id=reviewer)]
            ),
        )
        return StepResult(result={"named": named})

    def _named(ctx: OutcomeContext, payload: dict[str, Any]) -> str:
        for view in ctx.steps:
            named = (view.result or {}).get("named")
            if view.name == POST_EXPIRY and view.done and named:
                return str(named)
        return f"<@{payload['reviewer_id']}>"

    async def forget(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        await season_store.forget_question(db, int(payload["question_id"]))
        # Its button is spent with the row. A save that then failed to commit would leave the row
        # with no mark, but the queue stops there and a Retry carries the job on.
        mark_press(int(payload["question_id"]), None)
        lines: list[str] = []
        review = payload["review"]
        if payload["ending"] in (EXPIRED, RESTART):
            if payload["ending"] == RESTART:
                detail = (
                    "The bot restarted while it stood, so it can no longer be answered, and "
                    f"nothing has been {payload.get('verb', 'confirmed')}. Run `{review}` again."
                )
            elif payload.get("press_failed"):
                detail = (
                    "An earlier press of the button failed and may have been partly done. "
                    f"Check the failure line before running `{review}` again."
                )
            else:
                detail = (
                    f"Nothing has been {payload.get('verb', 'confirmed')}. "
                    f"Run `{review}` again."
                )
            lines.append(abandoned_line(
                _named(ctx, payload), f"`{review}`", lapsed=True, detail=detail
            ))
        # A discarded delete names what it left: the links its stop kept, or, where it stopped
        # before it tried (the channel could not be looked up), every message of the review, linked
        # on the league's server, or by id in its channel where none is recorded.
        server_id = await league_server_id_on(db)
        left: list[str] = []
        for view in ctx.steps:
            if view.name == DELETE_MESSAGES and "discarded" in (view.result or {}):
                result = view.result or {}
                if "links" in result:
                    left.extend(result["links"])
                    continue
                channel_id = view.payload["channel_id"]
                for message_id in view.payload["message_ids"]:
                    left.append(
                        f"https://discord.com/channels/{server_id}/{channel_id}/{message_id}"
                        if server_id is not None else f"{message_id} in <#{channel_id}>"
                    )
        if left:
            lines.append(
                f"SEASON REVIEW | `{review}` | NOT DELETED\n  messages: {', '.join(left)}\n"
                "  note: Discord refused to delete them and a league admin discarded the job; "
                "delete them by hand."
            )
        return StepResult(result={}, lines=tuple(lines))

    async def describe_delete(ctx: StepContext) -> str:
        return f"deleting the review's messages from <#{ctx.step_payload['channel_id']}>"

    async def describe_expiry(ctx: StepContext) -> str:
        told = f"telling <@{ctx.step_payload['reviewer_id']}> their review"
        if ctx.step_payload["ending"] == REFUSED:
            return f"{told} was closed because the season has changed"
        return f"{told} expired"

    async def describe_forget(ctx: StepContext) -> str:
        return f"forgetting the review of <@{ctx.step_payload['reviewer_id']}>"

    async def stays_on_record(ctx: StepContext) -> str:
        return (
            f"<@{ctx.step_payload['reviewer_id']}>'s review would stay on the bot's record, and "
            "the next restart would tell them it expired and record it as lapsed"
        )

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    return ChangeType(
        kind=TAKE_DOWN,
        opening=(),
        plan=plan,
        steps={
            DELETE_MESSAGES: Step(
                DELETE_MESSAGES, StepKind.DELETE, _delete_review_messages,
                describe=describe_delete,
            ),
            POST_EXPIRY: Step(
                POST_EXPIRY, StepKind.ACT, post_expiry, describe=describe_expiry
            ),
            FORGET: Step(
                FORGET, StepKind.SAVE, forget, describe=describe_forget,
                undiscardable=stays_on_record,
            ),
        },
        check=check,
        key=lambda payload: f"{TAKE_DOWN}:{payload['question_id']}",
        doing=lambda payload: f"Taking down the review of <@{payload['reviewer_id']}>",
        outcome=outcome,
    )


# ---------------------------------------------------------------------------
# season.review.post
# ---------------------------------------------------------------------------

_NO_MENTIONS = discord.AllowedMentions.none()


def _view(ctx: OutcomeContext, name: str) -> list[Any]:
    return [view for view in ctx.steps if view.name == name]


def _faults(ctx: OutcomeContext) -> list[tuple[str, str, FaultSource]]:
    """Each picture that would not draw, as its name, the fault and where it lies, in the order
    drawn."""
    return [
        (
            str(view.payload["picture"]["name"]), str(view.result["fault"]),
            FaultSource(view.result.get("fault_source", FaultSource.BOT.value)),
        )
        for view in _view(ctx, DRAW_AND_POST)
        if view.result and view.result.get("fault")
    ]


def _remedies(faults: list[tuple[str, str, FaultSource]], review: str) -> str:
    """What puts the pictures right, one sentence for each source among *faults*, in the order
    league, bot, host: to correct the template, or that the fault is in the bot, or that the host
    must install the converter, each with running *review* again."""
    present = {source for _, _, source in faults}
    sentences = []
    for source in (FaultSource.LEAGUE, FaultSource.BOT, FaultSource.HOST):
        if source not in present:
            continue
        if source is FaultSource.LEAGUE:
            sentences.append(
                f"Correct the template or the assets it names, then run `{review}` again.")
            continue
        words = picture_remedy(source, template="", then=f"run `{review}` again")
        sentences.append(f"{words[0].upper()}{words[1:]}.")
    return " ".join(sentences)


def _ids(new: int | list[int]) -> list[int]:
    """The message ids a job's `new` names, one or a list."""
    return [int(each) for each in (new if isinstance(new, list) else [new])]


def _posted_ids(ctx: OutcomeContext) -> list[int]:
    """The ids of every message of the pictures and report sections posted so far, in the
    order posted."""
    return [
        message_id
        for view in ctx.steps
        if view.name in (DRAW_AND_POST, POST_REPORT) and view.result and "new" in view.result
        for message_id in _ids(view.result["new"])
    ]


async def _channel_of(ctx: StepContext) -> discord.TextChannel:
    """The review's channel, or the stop of the queue naming it where it is gone."""
    guild = await league_guild(ctx.bot)
    if guild is None:
        raise GuildUnavailable("the league's server is not in the cache")
    channel_id = int(ctx.payload["channel_id"])
    channel = as_text_channel(guild.get_channel(channel_id))
    if channel is None:
        raise StepFailedOnDiscord(
            f"the channel <#{channel_id}> no longer exists or cannot be posted in"
        )
    return channel


def season_review_post_change(
    *, drawing: ReviewDrawing, approve_view: ApproveViewFactory, scheduler: "SchedulerService",
    now: Callable[[], datetime], discard: Callable[[Path], None] | None = None,
) -> ChangeType:
    """The `season.review.post` change type, for the builder to register.

    *drawing* draws a picture to a file (synchronously, raising where it will not draw),
    *approve_view* makes the question's view from the post's payload, *scheduler* arms the
    `review_expiry` timer, and *now* is the queue's clock, which stamps the question and arms the
    timer and which the press judges the five minutes on; the builder hands all four, so that core
    imports nothing of the image module and no job looks a service up on the bot. *discard*, where
    given, removes a drawn picture once its job is over, whatever came of the post: the builder
    hands the image module's `discard_render`, which takes the render's directory too; without it
    the file alone goes.
    """
    discard_drawn = discard or (lambda path: path.unlink(missing_ok=True))

    async def check(_ctx: CheckContext) -> Verdict:
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        report = list(payload["report"])
        pictures = sorted(
            payload.get("pictures") or (),
            key=lambda picture: min(int(picture.get("after_sections", 0)), len(report)),
        )
        planned: list[PlannedStep] = []
        if pictures:
            planned.append(PlannedStep(POST_DRAWING_NOTICE))
        posted = 0
        for index, picture in enumerate(pictures):
            due = min(int(picture.get("after_sections", 0)), len(report))
            planned.extend(PlannedStep(POST_REPORT, {"text": text}) for text in report[posted:due])
            posted = max(posted, due)
            planned.append(PlannedStep(DRAW_AND_POST, {"picture": picture}))
            if index == len(pictures) - 1:
                planned.append(PlannedStep(DELETE_DRAWING_NOTICE))
        planned.extend(PlannedStep(POST_REPORT, {"text": text}) for text in report[posted:])
        if payload.get("question") is not None:
            planned.append(PlannedStep(POST_QUESTION))
            planned.append(PlannedStep(ARM_EXPIRY))
        return tuple(planned)

    @posts_in_a_job
    async def post_drawing_notice(ctx: StepContext) -> StepResult:
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        channel = await _channel_of(ctx)
        message = (await send_notice(channel, DRAWING_NOTICE, mentions=_NO_MENTIONS))[-1]
        return StepResult(result={"new": message.id, "channel_id": channel.id})

    @posts_in_a_job
    async def draw_and_post(ctx: StepContext) -> StepResult:
        try:
            await standing_posts.remove_kept(ctx.bot, ctx.kept)
            channel = await _channel_of(ctx)
        except StepFailedOnDiscord as stop:
            # Stopped before anything was drawn: what an earlier try's picture said stands.
            raise drawn_kept(ctx.kept).carried_by(stop) from stop.__cause__
        picture = ctx.step_payload["picture"]
        name = str(picture["name"])
        fault: str | None = None
        reason = ""
        fault_source = FaultSource.BOT
        drawn: Path | None = None
        notices: tuple[str, ...] = ()
        # The worker thread inherits the loop recorded here (`await_from_worker`).
        _HOST_LOOP.set(asyncio.get_running_loop())
        try:
            made = await asyncio.to_thread(drawing, picture)
            drawn, notices = (made.path, made.notices) if isinstance(made, DrawnPicture) else (made, ())
        except Exception as exc:  # noqa: BLE001 — a render fault is no stop, it withholds Approve
            log.error("season review: %s did not draw: %s", name, exc, exc_info=True)
            if isinstance(exc, PictureNotDrawn):
                # The drawing's own words, and where it says the fault lies.
                fault, fault_source, notices = str(exc), exc.source, exc.notices
                reason = exc.reason
            else:
                # Anything else raised is a fault in the bot, named by its kind: the exception's
                # own words are in the host's log, above.
                fault = reason = describe_fault(exc)

        # What the picture said when it was drawn is a line of this job, once, naming the picture:
        # the drawing writes nothing to the log channel itself. It is the job's first line, which
        # the reply links to.
        lines: tuple[str, ...] = (
            (drawn_notices_line(ctx.named, str(ctx.payload["review"]), name, notices),)
            if notices else ()
        )
        if fault is not None:
            lines += (
                f"{ctx.named} | {ctx.payload['review']} | Picture not drawn\n"
                f"  picture: {name}\n  fault: {fault}",
            )
        linked = 0 if notices else None
        pictured = PictureLines(
            lines, (DrawnNotices(name, notices),) if notices else (), linked
        )
        # The picture, where it was not posted: every try draws it again, so only what this try's
        # says is kept.
        missed: PictureMissed | None = None
        if fault is not None:
            missed = PictureMissed(
                label=name,
                why=why_not_drawn(reason, fault_source, template=str(picture["kind"])),
                text=TextOutcome.NEXT, line=len(lines) - 1,
            )

        def stopped(exc: BaseException, keeping: PictureLines) -> StepFailedOnDiscord:
            """The stop for the send that failed with *exc*, *keeping* what the picture said."""
            return keeping.carried_by(StepFailedOnDiscord(
                f"{name} could not be posted: {str(exc) or type(exc).__name__}"
            ))

        messages: list[discord.Message] = []
        if drawn is not None:
            attachment = discord.File(str(drawn), filename=drawn.name)
            try:
                messages = await send_notice(
                    channel, PICTURE_HEADINGS.get(str(picture["kind"]), name),
                    mentions=_NO_MENTIONS, file=attachment,
                )
            except discord.HTTPException as exc:
                # Discord refused the picture: the text stands in, in the same try.
                log.warning("season review: %s was refused as a picture: %s", name, exc)
                missed = PictureMissed(label=name, why=None, text=TextOutcome.NEXT)
            except UPLOAD_FAULTS as exc:
                # The connection dropped: the queue stops, and a further try draws it again.
                raise stopped(exc, pictured.missing(
                    PictureMissed(label=name, why=None, text=TextOutcome.REDRAWN)
                )) from exc
            finally:
                attachment.close()
                discard_drawn(drawn)
        if missed is not None:
            pictured = pictured.missing(missed)
        if not messages:
            try:
                messages = await send_notice(
                    channel, str(picture["text"]), mentions=_NO_MENTIONS
                )
            except UPLOAD_FAULTS as exc:
                raise stopped(exc, pictured.text_failed(exc)) from exc
            pictured = pictured.text_now(TextOutcome.SENT)
        result: dict[str, Any] = {
            "new": [message.id for message in messages], "channel_id": channel.id,
            RESULT_NOTICES: list(notices), RESULT_DRAWN: name,
        }
        if fault is not None:
            result["fault"] = fault
            result["fault_source"] = fault_source.value
        return StepResult(result=result, lines=lines, linked=linked, drawn=pictured.drawn())

    shared_delete = standing_posts.delete_replaced_step(DELETE_DRAWING_NOTICE)

    async def delete_drawing_notice(ctx: StepContext) -> StepResult:
        posted = next(
            (view.result for view in _view(ctx, POST_DRAWING_NOTICE) if view.result), None
        )
        # A notice discarded, or one a retry removed, leaves nothing to take down: `new` is then
        # absent, empty, or names only what a failed try left, which the Discard's line names.
        if not posted or "discarded" in posted or not posted.get("new"):
            return StepResult(result={"dropped": True})
        # The notice's id is known only once it is posted, after which the pictures come before
        # its take-down, so it cannot be planned by `then` from its post: the job runs the shared
        # delete step on the notice's recorded id.
        return await shared_delete.run(dataclasses.replace(ctx, step_payload={
            "channel_id": int(posted["channel_id"]), "message_id": int(posted["new"]),
            "what": "drawing notice",
        }))

    @posts_in_a_job
    async def post_report(ctx: StepContext) -> StepResult:
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        channel = await _channel_of(ctx)
        messages = await send_notice(
            channel, str(ctx.step_payload["text"]), mentions=_NO_MENTIONS
        )
        return StepResult(
            result={"new": [message.id for message in messages], "channel_id": channel.id}
        )

    @posts_in_a_job
    async def post_question(ctx: StepContext) -> StepResult:
        # A picture that would not draw withholds the question altogether (core's rule for every
        # other fault of a review): no question, no five minutes, no expiry notice; the report
        # stands and the outcome tells the reviewer which picture failed.
        if _faults(ctx):
            return StepResult(result={"dropped": True})
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        channel = await _channel_of(ctx)
        messages = await send_notice(
            channel, str(ctx.payload["question"]), mentions=_NO_MENTIONS,
            view=approve_view(dict(ctx.payload)),
        )
        line = f"{ctx.named} | {ctx.payload['review']} | Review posted"
        return StepResult(
            result={
                "new": [message.id for message in messages], "channel_id": channel.id,
                "posted_at": now().isoformat(),
            },
            lines=(line,),
        )

    async def record_question(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        """The review's row, saved with the question's mark: every report id, and the evidence
        the report was computed from. A question withheld has no row.

        The row is keyed by the message that carries the button, the last of the question's;
        any earlier message of the question is recorded with the report's."""
        if "new" not in (result.result or {}):
            return
        *earlier, question_id = _ids(result.result["new"])
        await season_store.record_question(
            db, message_id=question_id, season_id=int(ctx.payload["season_id"]),
            channel_id=int(ctx.payload["channel_id"]), reviewer_id=int(ctx.payload["reviewer_id"]),
            review=str(ctx.payload["review"]),
            report_message_ids=[*_posted_ids(ctx), *earlier],
            posted_at=result.result["posted_at"], evidence=ctx.payload.get("evidence"),
            verb=VERBS.get(str(ctx.payload.get("view", "approve")), "confirmed"),
        )

    async def arm_expiry(ctx: StepContext) -> StepResult:
        """Arm the five minutes from when the question's job was marked done, which is when the
        question appeared (the queue's clock, as the mark has it)."""
        question = next(
            (view.result for view in _view(ctx, POST_QUESTION) if view.result), None
        )
        if not question or "discarded" in question or not question.get("new"):
            return StepResult(result={"dropped": True})
        async with get_connection(ctx.db_path) as db:
            done_at = await step_done_at_on(db, ctx.change_id, POST_QUESTION)
        posted = done_at if done_at is not None else now()
        run_at = posted + REVIEW_WINDOW
        scheduler.arm_once(TIMER, _ids(question["new"])[-1], run_at)
        return StepResult(result={"armed": run_at.isoformat()})

    async def describe_notice(ctx: StepContext) -> str:
        return f"posting the notice that the review is being drawn in <#{ctx.payload['channel_id']}>"

    async def describe_draw(ctx: StepContext) -> str:
        return f"drawing and posting {ctx.step_payload['picture']['name']} in <#{ctx.payload['channel_id']}>"

    async def describe_delete_notice(ctx: StepContext) -> str:
        return f"deleting the drawing notice from <#{ctx.payload['channel_id']}>"

    async def describe_report(ctx: StepContext) -> str:
        return f"posting a section of the review in <#{ctx.payload['channel_id']}>"

    async def describe_question(ctx: StepContext) -> str:
        return f"posting the review's question in <#{ctx.payload['channel_id']}>"

    async def describe_arm(ctx: StepContext) -> str:
        return "arming the five minutes of the review's question"

    def not_done(ctx: OutcomeContext) -> list[str]:
        """A line for each job an admin discarded (a discarded job is done with a ``discarded``
        result and no fault), saying what was not done."""
        review, channel = str(ctx.payload["review"]), ctx.payload["channel_id"]
        lines: list[str] = []
        for view in ctx.steps:
            if "discarded" not in (view.result or {}):
                continue
            if view.name == POST_DRAWING_NOTICE:
                lines.append(
                    "\u26a0\ufe0f The notice that the review is being drawn was not posted."
                )
            elif view.name == DRAW_AND_POST:
                picture = str(view.payload.get("picture", {}).get("name", "A picture"))
                lines.append(f"\u26a0\ufe0f **{picture}** was not drawn and posted.")
            elif view.name == DELETE_DRAWING_NOTICE:
                lines.append(
                    f"\u26a0\ufe0f The drawing notice was not deleted from <#{channel}>: delete "
                    "it by hand."
                )
            elif view.name == POST_REPORT:
                lines.append("\u26a0\ufe0f A section of the review was not posted.")
            elif view.name == POST_QUESTION:
                lines.append(
                    "\u26a0\ufe0f The review's question was not posted, so it cannot be "
                    f"answered: run `{review}` again."
                )
            elif view.name == ARM_EXPIRY:
                lines.append(
                    "\u26a0\ufe0f The five minutes of the review's question were not armed, so "
                    "it does not expire on its own."
                )
        return lines

    def outcome(ctx: OutcomeContext) -> str:
        faults = _faults(ctx)
        section = drawn_notices_section(drawn_notices_of(ctx.steps, DRAW_AND_POST))
        undone = not_done(ctx)
        if not faults:
            # Discord refuses an empty edit, so a review always says what became of it: posted,
            # naming which, unless its question was discarded, then what was not done.
            posted = (
                "\u2705 Configuration review posted."
                if str(ctx.payload.get("view", "approve")) == "configuration"
                else "\u2705 Placements review posted."
            )
            question_discarded = any(
                view.name == POST_QUESTION and "discarded" in (view.result or {})
                for view in ctx.steps
            )
            text = "\n".join(undone if question_discarded else [posted, *undone])
            return f"{text}\n\n{section}" if section else text
        body = "\n".join(f"- **{name}**: {fault}" for name, fault, _ in faults)
        # The review's family words what is withheld: a season's approval, or the placements'
        # (or the configuration's) confirmation, as the review's other faults say.
        withheld = {
            "approve": "the season is **not** offered for approval",
            "mid_season": "the placements are **not** offered for confirmation",
            "configuration": "the configuration is **not** offered for confirmation",
        }.get(str(ctx.payload.get("view", "approve")), "the review is **not** offered for approval")
        text = (
            "\u26d4 **A graphic could not be drawn for this review.**\n"
            f"{body}\n"
            f"Its section was shown as text, and {withheld} "
            f"while that stands, so no question was posted. "
            f"{_remedies(faults, str(ctx.payload['review']))}"
        )
        if undone:
            text = "\n".join([text, *undone])
        return f"{text}\n\n{section}" if section else text

    return ChangeType(
        kind=POST,
        opening=(),
        plan=plan,
        steps={
            POST_DRAWING_NOTICE: Step(
                POST_DRAWING_NOTICE, StepKind.ACT, post_drawing_notice, describe=describe_notice
            ),
            DRAW_AND_POST: Step(DRAW_AND_POST, StepKind.ACT, draw_and_post, describe=describe_draw),
            DELETE_DRAWING_NOTICE: Step(
                DELETE_DRAWING_NOTICE, StepKind.DELETE, delete_drawing_notice,
                describe=describe_delete_notice,
            ),
            POST_REPORT: Step(POST_REPORT, StepKind.ACT, post_report, describe=describe_report),
            POST_QUESTION: Step(
                POST_QUESTION, StepKind.ACT, post_question, describe=describe_question,
                record=record_question,
            ),
            ARM_EXPIRY: Step(ARM_EXPIRY, StepKind.ACT, arm_expiry, describe=describe_arm),
        },
        check=check,
        key=lambda payload: (
            f"{POST}:{payload['review']}:{payload['season_id']}:{payload['reviewer_id']}"
        ),
        doing=lambda payload: f"Posting the review of {payload['review']}",
        outcome=outcome,
    )


@dataclasses.dataclass(frozen=True)
class StandingReview:
    """A review's question as its row records it, and what became of its button (`_PRESSES`): what
    a press reads, in place of anything the button holds, so that a restart or a stopped queue
    changes nothing the review itself knows."""

    question_id: int
    season_id: int
    channel_id: int
    reviewer_id: int
    review: str
    report_ids: tuple[int, ...]
    posted_at: datetime
    evidence: dict[str, Any] | None
    verb: str
    press: str | None

    @property
    def deadline(self) -> datetime:
        """When the question stops being answerable: five minutes from when it was posted."""
        return self.posted_at + REVIEW_WINDOW


async def standing_review(db_path: str, question_id: int) -> StandingReview | None:
    """The review whose question is *question_id*, or None where it stands no longer."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT * FROM season_review_prompts WHERE message_id = ?", (int(question_id),)
        )
        row = await cursor.fetchone()
    if row is None:
        return None
    try:
        report = tuple(int(item) for item in json.loads(row["report_message_ids"] or "[]"))
    except (TypeError, ValueError):
        report = ()
    posted = datetime.fromisoformat(row["posted_at"])
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    evidence = json.loads(row["evidence"]) if row["evidence"] else None
    return StandingReview(
        question_id=int(row["message_id"]), season_id=int(row["season_id"]),
        channel_id=int(row["channel_id"]), reviewer_id=int(row["reviewer_id"]),
        review=str(row["review"]), report_ids=report, posted_at=posted,
        evidence=evidence, verb=str(row["verb"]), press=_PRESSES.get(int(row["message_id"])),
    )


def mark_press(
    question_id: int, to: str | None, *, only_from: tuple[str | None, ...] | None = None
) -> bool:
    """Record what became of the button's press on *question_id*, and say whether it did.

    Where *only_from* is given the mark changes only from one of those states (None among them for
    a review untouched), which is how a press claims the button: a second press, finding it
    claimed, is refused. It awaits nothing, so a claim cannot be raced.
    """
    if only_from is not None and _PRESSES.get(int(question_id)) not in only_from:
        return False
    if to is None:
        _PRESSES.pop(int(question_id), None)
    else:
        _PRESSES[int(question_id)] = to
    return True


def forget_presses() -> None:
    """Drop every review's mark, with the rest of the league's state held in memory."""
    _PRESSES.clear()


async def claim_take_down(
    db_path: str, question_id: int, ending: str
) -> tuple[dict[str, Any], str | None] | None:
    """Claim the take-down of the review whose question is *question_id*, ending *ending*: its
    payload, and the mark the review had, for `release_take_down` to put back; None where the
    review stands no longer or a take-down of it is in hand.

    The review is marked `TAKING_DOWN` before anything is asked, so that two askers at once, a
    press and the timer, ask once. An earlier press that failed (`FAILED`) is carried to the lapse,
    which says so.
    """
    review = await standing_review(db_path, question_id)
    if review is None or review.press == TAKING_DOWN:
        return None
    if not mark_press(question_id, TAKING_DOWN, only_from=(review.press,)):
        return None
    payload: dict[str, Any] = {
        "channel_id": review.channel_id, "question_id": review.question_id,
        "report_ids": list(review.report_ids), "reviewer_id": review.reviewer_id,
        "review": review.review, "ending": ending, "verb": review.verb,
    }
    if review.press == FAILED:
        payload["press_failed"] = True
    return payload, review.press


def release_take_down(question_id: int, back_to: str | None) -> None:
    """Put a claimed take-down's mark back to *back_to*, the take-down not having been asked."""
    mark_press(question_id, back_to)


async def take_review_down(
    queue: Any, db_path: str, question_id: int, ending: str
) -> int | None:
    """Ask the queue to take the review whose question is *question_id* down, ending *ending*, as
    the bot; return the change's id, or None where nothing was asked.

    Nothing is asked where the review stands no longer, or where a take-down of it is in hand
    (`claim_take_down`). A fault in the ask puts the mark back as it was.
    """
    claimed = await claim_take_down(db_path, question_id, ending)
    if claimed is None:
        return None
    payload, was = claimed
    try:
        return await queue.ask(
            TAKE_DOWN, payload, what="taking a season review down", origin=ChangeOrigin.BOT
        )
    except BaseException:
        release_take_down(question_id, was)
        raise


async def take_review_down_before(
    queue: Any, db_path: str, question_id: int, kind: str, payload: dict[str, Any], **ask: Any
) -> int | None:
    """Ask the queue for the change *kind* and, in the same save, the take-down of the review
    whose question is *question_id*, ending `CONFIRMED`, ahead of it; return *kind*'s change id, or
    None where the queue refused it.

    The review comes down ahead of the change's jobs, but only for a change the queue accepts: one
    it refuses at once leaves the review standing, with its mark as it was, and no take-down is
    left on the queue (the core specification's [COR-REV-058]). Where the review stands
    no longer, or a take-down of it is in hand, *kind* is asked alone. *ask* is what `ChangeQueue.ask`
    takes besides the kind and payload.
    """
    claimed = await claim_take_down(db_path, question_id, CONFIRMED)
    if claimed is None:
        return await queue.ask(kind, payload, **ask)
    take_down, was = claimed
    try:
        change_id = await queue.ask_after(
            Ahead(TAKE_DOWN, take_down, "taking a season review down"), kind, payload, **ask
        )
    except BaseException:
        release_take_down(question_id, was)
        raise
    if change_id is None:
        release_take_down(question_id, was)
    return change_id


def review_expiry_timer(
    db_path: str, queue_of: Callable[[], Any]
) -> Callable[[int | str], Awaitable[None]]:
    """The callback the builder registers for the `review_expiry` timer, handed the question's id.

    It reads the review's row again and acts on what the button's last press left. A review
    answered or being taken down is left to that. One whose press is under way is marked, so that
    the press, ending, takes it down if it did not go through: the expiry waits for the press. Any
    other is taken down, ending expired. Its row gone, it asks nothing: the key may be fired more
    than once. *queue_of* gives the queue when the timer fires, which a restart has rebuilt since.
    """

    async def fired(key: int | str) -> None:
        review = await standing_review(db_path, int(key))
        if review is None or review.press == TAKING_DOWN:
            return
        if review.press == UNDER_WAY:
            if mark_press(review.question_id, TIMER_FIRED, only_from=(UNDER_WAY,)):
                return
        elif review.press == TIMER_FIRED:
            return
        await take_review_down(queue_of(), db_path, review.question_id, EXPIRED)

    return fired


async def recover_expired_review_prompts(
    bot: "LeagueBot", *, approve_view: ApproveViewFactory, queue: Any
) -> None:
    """Ask the change queue to take down every season review left standing by a previous run.

    The button expires five minutes after the review posts its question, by a persistent one-off
    timer with no lateness limit, which a restart does not lose. The scheduler is held paused
    until start-up has ended, so this take-down is always asked first, and a timer firing late
    finds the row gone or already being taken down (`review_expiry_timer`). A bot restarted inside
    that window would otherwise leave a public message offering a button nothing is counting, for
    ever.

    Every row that survives to start-up is expired by definition: the bot was down, so the five
    minutes cannot have been served. Each is asked for as a ``season.review.take_down`` ending
    ``restart``, as the bot, **before the queue starts** (core specification
    [COR-RST-009]): its jobs delete the question and the report above it, post the notice pinging the
    reviewer, record the lapse in the log channel and drop the row. Nothing is deleted, posted or
    written here, so a deletion Discord refuses stops the queue with the row standing, rather than
    being lost.

    A row whose take-down is already queued, running or stopped is left to it and asked for no
    second time: what a review's press has marked is held in memory and empty after a restart, so
    the queue is what says. Each question's button is routed again by the id of its message, so a
    press made before the take-down has run reaches a view that refuses it and records the refusal
    (a press reads the row, which says its five minutes ran).

    The *queue* is the change queue the take-downs are asked of, handed in by the builder.

    A fault reading the prompts or the queued take-downs is not caught here: this is a start-up
    step, and start-up's step containment records it as the step's failure and carries on.
    """
    async with get_connection(bot.db_path) as db:
        cursor = await db.execute(
            "SELECT message_id, reviewer_id, review, verb FROM season_review_prompts"
        )
        prompts = await cursor.fetchall()
    in_hand = {
        int(payload["question_id"]) for payload in await unfinished(bot.db_path, [TAKE_DOWN])
    }

    for row in prompts:
        question_id = int(row["message_id"])
        try:
            bot.add_view(
                approve_view({"view": _review_view_of(row), "reviewer_id": row["reviewer_id"]}),
                message_id=question_id,
            )
        except Exception:
            log.exception("could not route the button of the review at %s again", question_id)
        if question_id in in_hand:
            log.info("the take-down of the review at %s is in hand, so it is left to it", question_id)
            continue
        try:
            await take_review_down(queue, bot.db_path, question_id, RESTART)
        except Exception:
            log.exception("could not ask for the take-down of the review at %s", question_id)


def _review_view_of(row: aiosqlite.Row) -> str:
    """The family of the button a standing review's row belongs to, as the builder's factory of
    review views names it. The configuration review is told by its command. The other command,
    `/season placements-review`, posts two kinds of question whose buttons carry different custom
    ids: the placements approval (``approve``, row verb ``approved``) and the mid-season
    confirmation (``mid_season``, row verb ``confirmed``), which `record_question` writes from the
    view it was posted with. Routed under the wrong id, a press finds no item and is dropped
    without a refusal, so the row's verb is what is read."""
    if str(row["review"]) == "/season config-review":
        return "configuration"
    return "approve" if str(row["verb"]) == VERBS["approve"] else "mid_season"
