"""Opening a round's penalty review, carried out on the change queue (#439, slice 2).

`results.review.open` opens, or opens again, a round's report stage: the interim results and
standings go out, then the penalty review prompt. It used to run inside the paste or the button
that asked for it (`enter_penalty_state`), committing between its posts and keeping what it was
doing in memory; a stop part-way left a review no restart could tell from a first paste cut short.
It is now a list of jobs the queue saves and resumes:

**A round that waits for an earlier one is not opened** (`review_wait`). `open` judges it again
in its own save, as a `/round amend` asked ahead of the opening can put an unfinished round before
this one: it then writes and posts nothing and asks `results.review.wait` for the channel to say
what it waits for, handing it the last paste's ⏳ to take off on the round's lane
[RES-SUB-048, RES-SUB-049].

**The message saying that a round waited comes down with its prompt**: where the request
``waited``, or the row names such a message, one job after the prompt's
(`take_down_waiting`) deletes it, on whichever lane the prompt is posted.

1. **`names`**, which resolves the drivers' display names from Discord, so that the save after it
   awaits nothing but its connection.
2. **`open`**, one save: the round's standings snapshots, the review flag, the round's status
   (guarded to the states before the review, so a resubmission cannot drag a round that has
   reached appeals backwards), and, for a return, the resubmission's flag and prompt cleared. The
   flag goes up before anything is posted: a stop during posting has to look like a penalty-review
   orphan on the next restart, not a mid-submission one. It plans every job after it.
   **Another round's amendment is judged here**: where one is open as the save runs, it works out
   no standings, plans no posting job and returns ``withheld``, the number of the round being
   amended. The review opens all the same, and approving its reports posts the tables.
3. **The posting jobs** (`review_posting`), where the interim results are to be published and no
   other round is being amended.
4. **`post_review_prompt`**, after them ("Prompt waits"): a post Discord refuses stops the queue
   and is tried again, and the prompt is not posted until the results are up. Its `record` saves
   the prompt's message id, and `results_posted` where the results were published, none held back
   and none of their jobs discarded. The prompt says that not all the tables were posted where
   neither this opening nor the round's row says they stand.
5. For a restart, **`delete_message`** for the old prompt, once the new one stands; for a
   resubmission's return, **`take_down_cancel`** (an `EDIT`) taking the Cancel button off its
   announcement, and **`take_down_choice`** (an `EDIT`, `submission_steps`) closing each
   points-configuration picker the resubmission left standing, as "the resubmission ended" (`open`
   reads them from `config_choices` and returns them, and the member's return hands them to the
   round's lane in the payload's ``pickers``); and for a cancel, **`post_cancel_line`**, or for a
   failure, **`post_failed_line`**, neither due where the prompt's post was discarded: the line
   follows a prompt that stands.
6. **`close`**, one save, **an opening job** so that it runs last whatever was discarded before
   it, writing the log line: for a paste, that the review is open, `| Incomplete` where a
   league admin discarded a posting job or the prompt's post, naming each table not posted with
   the commands that post it, or, where the prompt's post was discarded too, as posted again with
   the review, and the prompt as being posted again (`_not_done`, as the approvals do), and
   `| Incomplete` too where `open` held the tables back, saying which round is being amended and
   that approving the reports posts them, a line left out where the review is asked for again, as
   its own `open` judges the hold afresh; for a
   cancel or a failure, its line, now after the prompt is back, and none where the prompt was
   discarded, the review asked for again writing it once its own prompt stands (a failure whose
   request carries ``started_by_named``, the first session's, is recorded as that press's failure
   [RES-REV-070]); for a lapse, the line of the resubmission that ended. **It cannot be discarded**, nor can the prompt change's: dropping it
   could leave the round in its penalty review with no prompt, never final, until the bot restarts.
   **A Discard reopens the review** ("Discard reopens the review"):
   where `open` or the prompt's post was discarded, `close` asks, in its own save, as the bot,
   for `results.review.open` again, with the dead prompt's id as ``old_prompt_id`` (and
   ``old_approval_id``, where the request carried one, and ``old_prompt_ids`` and ``old_approval_ids``,
   every part of a message posted in several), so that a fresh prompt replaces it. Where the interim results already stand it asks with ``publish`` unset,
   as recovery does, and records them as posted in the same save. A discarded `open` wrote
   nothing, so the request it asks for carries the return (``returning`` and
   ``cancel_message_id``) on; so does a cancel or a failure whose prompt was discarded, its line
   still owed. The one asked after a cancel's or a failure's discarded `open` also carries
   ``while_resubmitting`` and ``resubmission_change``, as that resubmission is still to be ended:
   it stays tied to it, and is dropped where a Cancel is ahead of it or a later resubmission has
   begun.

**Where a conversation handed the review over, the round's lane puts the prompt up.** A request made
for a member (a last paste, a resubmission's swap or Cancel) opens the review on the league lane
without the jobs 4 and 5 above: its `close` asks `results.review.prompt` (`review_prompt_change`),
which runs on the round's lane (`channel:<id>`) and carries out jobs 4 and 5 and the closing line
itself, so a prompt Discord refuses stops that round's lane alone. The opening hands it what only it
knows (whether the tables stand, and the lines naming those a league admin discarded or an
amendment held back). A request made
by the bot alone (a restart's recovery, which has no member) keeps all the jobs on the league
lane. Discarding the prompt's post asks the review again, as before, for the same member. The
choice is read from the actor, not the origin: the review asked for again is the bot's, though made
for a member, and the member's conversation is still waiting on its prompt.

**Its pictures' notices reach the reply it was asked from** (`tell_image_notices`, [IMG-PST-040]):
the points-configuration button's, pressed for a round's last session, directly or through a
resubmission's swap, that of an approval whose `apply` was discarded, where the review opened again
posts the tables, or that of the ``/round cancel`` or ``/round amend`` that ended the round's wait.
A last paste and a round ended as not held hold no reply, and an appeals approval that ends a wait
has by then deleted the channel its own stood in, unless that deletion was discarded, so those stay
in the log channel alone.

**The check refuses a member and drops the bot.** A member's request is refused where the round
cannot enter a review, its submission channel's row is closed, or the round's reports are already
being approved. The bot's request (a lapse, a failure, a restart) is no longer due in those cases
and is dropped. Another round's amendment refuses only a publishing request of member origin, which
nothing asks today: every opening that publishes (a last paste, a swap, a restart, a replaced
channel, a discarded approval, a discarded opening or prompt) is the queue's own, and a cancel
publishes nothing. So its review is still owed, and `open` holds its tables back. The check does not
judge whether the channel can be posted in: one that stands and cannot be stops the queue at the
prompt's post, until it is set right and someone presses Retry.

**A channel found gone is replaced, not refused** [RES-REV-024]: one deleted with no deletion
heard. Here, in `results.review.prompt` and in `results.appeals.open`, the results and standings
go out as ever, the prompt's job completes with ``channel_deleted``, saving no message id, the
cancel's line, or the failure's, completes too, and `close` asks for
`results.submission.replace_channel`
(`channel_replacement`), which posts the review in a fresh channel. Gone is the channel's absence
from a cached server that is available (`channel_gone`).

The payload is ``round_id``, ``label``, ``publish`` (whether the interim results are asked to go
out; `open` holds them back while another round is being amended), ``returning`` (``"cancelled"`` or
``"failed"`` for a resubmission's return, ``"restart"`` for one a restart cut short),
``while_resubmitting`` (set on those first requests: the check finds the request no longer due, or
refuses it, where the round is no longer resubmitting, as its swap may have replaced the results
while it waited, or is being resubmitted under another change than the ``resubmission_change`` the
request names, a later resubmission it must leave alone), ``cancel_message_id``, ``old_prompt_id`` and ``old_approval_id`` (the approval
message a restart left on the row, deleted once the new prompt stands, after the old prompt, and the
row cleared). ``old_prompt_ids`` and ``old_approval_ids`` name every part of a prompt or approval
question posted in several messages (#722), in the order posted, the one carrying the buttons last;
the ``_id`` names that part alone, and stands for the whole where a request names no parts. Each
part is deleted by a job of its own, earlier parts first, and the row is cleared with the last.
``cancelled_by_named`` names who cancelled, for a request that is not that member's own: the one
asked after a deleted channel was replaced (`channel_replacement`). ``channel_deleted`` marks a
resubmission ended because its channel was deleted, which the notice then says.

**A resubmission that failed comes back as a cancelled one does** (``returning`` = ``"failed"``,
the bot's request) [RES-REV-069]: it publishes nothing, takes the Cancel button down, and tells
the channel, once the prompt stands, that the resubmission failed. The changes of a resubmission
ask it where a league admin discarded the job that replaces the round's results, or one that asks
for a session. The one asked for the first session names who pressed Resubmit
(``started_by_named``) and the round (``round_label``).

**A restart that cut a resubmission short is ended in the opening's own jobs** (``returning`` =
``"restart"``, the bot's request). The collection lived in memory, so before anything else
**`abandon_resubmission`** clears the flag (the review channel's message guard is back in force
before the prompt returns), the announcement's id and the drafts the resubmission held; the
prompt's jobs then take the Cancel button down (`take_down_cancel`, the announcement named by
``cancel_message_id``) and **`post_restart_notice`** tells the channel the sessions entered were
lost and the earlier results stand. The closing line records the lapse, naming who started it
(``started_by_named``, worked out when the request was made) and the round (``round_label``).
A channel deleted while the bot was stopped is not this path: recovery has it replaced
(`channel_replacement`), and the request made after that ends the resubmission in the fresh
channel [RES-RST-010]. So does one deleted while the bot runs [RES-REV-013]. Such a request
carries ``channel_deleted``: the notice says the channel was deleted, not that the bot restarted,
and a review asked for again after a Discard carries it on.

**Two more kinds put a review back after a restart, as the bot.** `results.appeals.open` posts a
round's appeals prompt again, replacing the old one once the new one stands, and deleting after
it the appeals approval question the submission row still names, which No Changes / Confirm posted
before the restart (#783), the row cleared with it; its `close` asks for it again where a Discard
dropped the post. Neither of its jobs can be discarded, for the appeals
review would have no prompt, and the round would not become final, until the bot restarts; its
`open` is dropped on a Retry once the round no longer awaits its appeal verdicts or its channel is
closed. `results.review.close_stale` closes a FINAL round whose
submission row a run from before this change left open: its channel is deleted and its row marked
closed with the deletion, and a line says so, in place of the dead review that used to be posted
again at every restart. Both are dropped, not stopped, where they are no longer due.
"""
from __future__ import annotations

from dataclasses import replace
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, TypedDict

import aiosqlite
import discord

from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    ChangeOrigin,
    FollowOn,
    GuildUnavailable,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.round import ROUND_CANCELLABLE, RoundStatus
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.queue_records import (
    unfinished,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    tell_image_notices,
)
from leaguebot.framework.utils.channels import as_text_channel, channel_gone
from leaguebot.core.services.seasons import season_service
from leaguebot.core.services.seasons.season_service import set_round_status_on
from leaguebot.framework.services.queue import typed_turns
from leaguebot.framework.utils.log_lines import abandoned_line
from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
from leaguebot.results.services.review import review_posting, review_verdicts, review_wait
from leaguebot.results.services.submission import resubmission_failure
from leaguebot.results.services.submission.result_submission_service import (
    CANCELLED_LINE,
    FAILED_LINE,
    send_resubmission_end_line,
    take_down_cancel_message,
)
from leaguebot.results.services.review.review_state import ReadServerConfig
from leaguebot.results.services.review.review_message_parts import (
    ids_as_text, ids_from_text, parts_of, standing_parts,
)
from leaguebot.results.services.review.review_prompts import _build_penalty_review_state, send_review_prompt
from leaguebot.results.services.round_amendment.amendment_writes import (
    another_round_amended_on,
    held_by_amendment,
)
from leaguebot.results.services.review.review_posting import (
    DELETE_CHANNEL,
    DELETE_MESSAGE,
    NAMES,
    POST_SESSION_RESULTS,
    POST_STANDINGS,
    _channel,
    _league_guild,
    _record_channel_deleted,
    display_names,
    plan_posts,
    posting_steps,
)
from leaguebot.results.models.standings_kept import StandingsKept
from leaguebot.results.services.standings.standings_service import (
    cascade_recompute_from_round_on,
    compute_and_persist_round_on,
)
from leaguebot.results.services.standings.standings_settings import standings_kept_on
from leaguebot.results.services.submission.submission_steps import (
    REVIEW_OPEN_KIND,
    TAKE_DOWN_CHOICE,
    channel_replacement_request,
    post_step,
    take_down_choice_step,
)
from leaguebot.results.stores import submission_store

__all__ = [
    "APPEALS_OPEN_KIND", "CLOSE_STALE_KIND", "KIND", "PROMPT_KIND", "appeals_open_change",
    "close_stale_change", "review_open_change", "review_prompt_change",
]

KIND = REVIEW_OPEN_KIND
APPEALS_OPEN_KIND = "results.appeals.open"
CLOSE_STALE_KIND = "results.review.close_stale"
PROMPT_KIND = "results.review.prompt"
APPEALS_STAGE = "appeals"
REPORTS_APPROVE = "results.reports.approve"
APPEALS_APPROVE = "results.appeals.approve"

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing

_OPEN = "open"
_POST_REVIEW_PROMPT = "post_review_prompt"
_TAKE_DOWN_CANCEL = "take_down_cancel"
_ABANDON = "abandon_resubmission"
_POST_RESTART_NOTICE = "post_restart_notice"
_POST_CANCEL_LINE = "post_cancel_line"
_POST_FAILED_LINE = "post_failed_line"
_CLOSE = "close"

#: What a resubmission's points-configuration picker is edited to where the resubmission ends.
RESUBMISSION_ENDED_LINE = "ℹ️ This choice is closed: the resubmission ended."

RESTART_NOTICE = (
    "⚠️ **The bot restarted during a results resubmission**, and the sessions entered so "
    "far were lost. The earlier results still stand. Press **🔄 Resubmit Initial Results** "
    "again to re-enter them."
)

#: `RESTART_NOTICE` where it was the submission channel's deletion, not a restart, that cut the
#: resubmission short.
DELETED_NOTICE = (
    "⚠️ **The submission channel was deleted during a results resubmission**, and the sessions "
    "entered so far were lost. The earlier results still stand. Press "
    "**🔄 Resubmit Initial Results** again to re-enter them."
)

#: The returns whose line follows a prompt that stands, carried on where that prompt is discarded.
_ENDED_BY_ITSELF = ("cancelled", "failed")

#: Where a round may stand for its review to open: before it, or in the report stage already.
_OPENABLE = ROUND_CANCELLABLE | {RoundStatus.AWAITING_REPORT_VERDICTS.value}


def _naming(what: str, payload: dict[str, Any]) -> str:
    """*what*, naming the round and division where the payload carries them, as the approvals' do.

    `doing` reads the payload alone, so whoever asks for the change puts the round's number and
    the division's name in it where it has them, and a request without them reads generically.
    """
    if payload.get("round_number") is None:
        return what
    division = payload.get("division_name") or "its division"
    return f"{what} of round {payload['round_number']} ({division})"


async def _guild_or_none(ctx: CheckContext) -> discord.Guild | None:
    """The league's server, or None where it is not in the cache. A member's request is then
    refused and the bot's has nothing it can do: it is dropped, to be asked for again at the next
    restart, where a check that raised would stop the queue at the change, and a Discard that
    asks for the review again would ask for ever."""
    try:
        return await _league_guild(ctx.bot)
    except GuildUnavailable:
        return None


_NO_SERVER = "The league's server is not in the cache."


def _discarded(result: dict[str, Any] | None) -> bool:
    return "discarded" in (result or {})


def _dropped(result: dict[str, Any] | None) -> bool:
    return bool((result or {}).get("dropped"))


def _not_done(ctx: OutcomeContext) -> list[str]:
    """One line for each job of an opening a league admin discarded: the posting jobs'
    (`review_posting.not_done`), then the prompt's, worded as the approvals word a lost appeals
    prompt (`review_verdicts.not_done`); and where another round's amendment held the tables
    back, the line saying so (`_held_back`). The reply and the log line both read it.

    Where the prompt's post was discarded, `close` asks for the review again, and that review
    posts every table afresh where one was discarded here, so the tables not posted are named as
    posted again with it rather than with the sync commands, which would post them twice. The
    held-back line is left out there, as the review asked for again judges the amendment afresh."""
    prompt_lost = any(
        view.name == _POST_REVIEW_PROMPT and _discarded(view.result) for view in ctx.steps
    )
    lines = review_posting.not_done(ctx, reposted=prompt_lost)
    if prompt_lost:
        lines.append("⚠️ The penalty review prompt was not posted. It is being posted again.")
    else:
        lines.extend(_held_back(ctx))
    return lines


def _held_back(ctx: StepContext | OutcomeContext) -> list[str]:
    """The line saying this opening's tables were held back by another round's amendment, or
    none."""
    amended = _withheld(ctx)
    if amended is None:
        return []
    number = (_open_result(ctx) or {})["round_number"]
    return [
        f"⚠️ Round {number}'s results and standings were not posted, as round {amended} is being "
        f"amended. Approving round {number}'s reports posts them."
    ]


class _RoundAndChannel(TypedDict):
    """A round as core reads it and its submission row as results reads it; the row's fields are
    None where the round has none."""

    status: str
    division_id: int
    round_number: int
    division_name: str
    channel_id: int | None
    closed: int | None
    resubmitting: int | None
    resubmission_change: int | None
    results_posted: int | None


async def _round_and_channel(db_path: str, round_id: int) -> _RoundAndChannel | None:
    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)
        if facts is None:
            return None
        channel = await (
            await db.execute(
                "SELECT channel_id, closed, resubmitting, resubmission_change, results_posted "
                "FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
    return {
        "status": facts.status.value, "division_id": facts.division_id,
        "round_number": facts.round_number, "division_name": facts.division_name,
        "channel_id": None if channel is None else channel["channel_id"],
        "closed": None if channel is None else channel["closed"],
        "resubmitting": None if channel is None else channel["resubmitting"],
        "resubmission_change": None if channel is None else channel["resubmission_change"],
        "results_posted": None if channel is None else channel["results_posted"],
    }


async def _post_review_prompt(
    ctx: StepContext, queue: ChangeQueue, server_config: ReadServerConfig, router: OutputRouter,
    attendance: AttendanceAfterReview,
) -> StepResult:
    round_id = int(ctx.payload["round_id"])
    row = await _round_and_channel(ctx.db_path, round_id)
    if row is None or row["channel_id"] is None:
        raise LookupError(f"round {round_id} has no submission channel to post the prompt in")
    guild = await _league_guild(ctx.bot)
    if channel_gone(guild, int(row["channel_id"])):
        # Deleted with no deletion heard: nothing to post, and `close` asks for its replacement.
        return StepResult(
            result={"channel_deleted": True, "channel_id": int(row["channel_id"])}
        )
    channel = _channel(guild, int(row["channel_id"]), "submission")
    # The prompt a try posted and failed to save the ids of, or what a post refused part-way
    # could not take down.
    await standing_posts.remove_kept(ctx.bot, ctx.kept)
    state = await _build_penalty_review_state(
        ctx.bot, queue, server_config, router, attendance, round_id, int(row["division_id"]),
        channel.id,
        # They stand where this opening posted them or the round's row already said so.
        results_posted=_posted_by_this_opening(ctx) or bool(row["results_posted"]),
    )
    parts = await send_review_prompt(ctx.bot, channel, state)
    return StepResult(result={
        "message_id": parts[-1], "message_ids": parts, "new": parts, "channel_id": channel.id,
    })


def _post_prompt_job(
    queue: ChangeQueue, server_config: ReadServerConfig, router: OutputRouter,
    attendance: AttendanceAfterReview,
) -> Callable[[StepContext], Awaitable[StepResult]]:
    """The `post_review_prompt` job, handed the queue its prompt's buttons ask their changes of and
    the reader of the configuration their tier check reads, *router* the output router their
    presses are logged through, and *attendance* attendance's share of the review, which the
    prompt's state carries for the pardon form."""

    async def post(ctx: StepContext) -> StepResult:
        return await _post_review_prompt(ctx, queue, server_config, router, attendance)

    return post


async def _record_prompt(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    """Save the prompt's id, so the next restart can replace it, and `results_posted` where
    the interim results went out: none held back and no job posting them discarded.

    Where the channel was found gone no prompt stands, so the row is left naming none: a
    resubmission deletes its review's prompt and leaves it named, and the replacement reads a
    named prompt as a review that had opened (`channel_replacement`)."""
    posted = _posted_by_this_opening(ctx)
    if result.result.get("channel_deleted"):
        # No prompt stands, but the tables do: the review asked for again posts none twice.
        await submission_store.record_review_prompt(
            db, int(ctx.payload["round_id"]), None, None, results_posted=posted
        )
        return
    await submission_store.record_review_prompt(
        db, int(ctx.payload["round_id"]), result.result["message_id"],
        ids_as_text(parts_of(result.result)), results_posted=posted,
    )


async def _take_down_cancel_job(ctx: StepContext) -> StepResult:
    guild = await _league_guild(ctx.bot)
    channel = as_text_channel(guild.get_channel(int(ctx.step_payload["channel_id"])))
    if channel is not None:
        await take_down_cancel_message(
            channel.get_partial_message(int(ctx.step_payload["message_id"]))
        )
    return StepResult()


async def _prompt_not_discarded(ctx: StepContext) -> bool:
    """The cancel's line, and the failure's, follow the prompt: where a league admin discarded the
    prompt's post, the review asked for again carries the return on and posts its line once its
    own prompt stands."""
    return not any(
        view.name == _POST_REVIEW_PROMPT and _discarded(view.result) for view in ctx.steps
    )


def _appeals_prompt_discarded(ctx: StepContext) -> bool:
    """Whether a league admin discarded the appeals prompt's post in this run."""
    return any(
        view.name == review_verdicts.POST_APPEALS_PROMPT and _discarded(view.result)
        for view in ctx.steps
    )


async def _appeals_prompt_not_discarded(ctx: StepContext) -> bool:
    """The appeals review's old approval question is deleted once the new appeals prompt stands:
    where its post was discarded, the prompt asked for again finds the question still on the row
    and deletes it once its own prompt stands."""
    return not _appeals_prompt_discarded(ctx)


def _withdraw_approval_step(still_due: Callable[[StepContext], Awaitable[bool]] = _prompt_not_discarded) -> Step:
    """The deletion of the approval message a restart left, its row cleared with it. Like the
    cancel's line it follows the prompt: where the prompt's post was discarded, the review asked
    for again carries the id on and deletes the message once its own prompt stands."""
    return replace(
        review_posting.delete_message_step(
            review_posting.WITHDRAW_APPROVAL, record=review_posting.clear_approval_on_the_row,
        ),
        still_due=still_due,
    )


async def _replacement_owed(
    db: aiosqlite.Connection, ctx: StepContext, job: str,
) -> tuple[FollowOn, ...]:
    """The request to replace the round's submission channel where *job*, a prompt's post, found
    it deleted with no deletion heard [RES-REV-024]; empty otherwise."""
    gone = next(
        (
            view.result for view in ctx.steps
            if view.name == job and (view.result or {}).get("channel_deleted")
        ),
        None,
    )
    if gone is None:
        return ()
    round_id = int(ctx.payload["round_id"])
    facts = await season_service.round_facts_on(db, round_id)
    if facts is None:
        return ()
    return (channel_replacement_request(
        round_id, int(gone["channel_id"]),
        round_number=facts.round_number, division_name=facts.division_name,
    ),)


def _end_line_job(line: str) -> Callable[[StepContext], Awaitable[StepResult]]:
    """The job that posts *line*, telling how a resubmission ended, completing where the channel
    is gone, so that `close` is reached."""

    async def post(ctx: StepContext) -> StepResult:
        guild = await _league_guild(ctx.bot)
        if channel_gone(guild, int(ctx.step_payload["channel_id"])):
            return StepResult(result={"gone": True})
        channel = _channel(guild, int(ctx.step_payload["channel_id"]), "submission")
        await send_resubmission_end_line(channel, line)
        return StepResult()

    return post


async def _describe_prompt(ctx: StepContext) -> str:
    row = await _round_and_channel(ctx.db_path, int(ctx.payload["round_id"]))
    where = "" if row is None or row["channel_id"] is None else f" in <#{row['channel_id']}>"
    return f"posting the penalty review prompt{where}"


async def _describe_take_down(ctx: StepContext) -> str:
    return f"taking the Cancel button off the resubmission in <#{ctx.step_payload['channel_id']}>"


async def _describe_cancel_line(ctx: StepContext) -> str:
    return f"posting that the resubmission was cancelled in <#{ctx.step_payload['channel_id']}>"


async def _describe_failed_line(ctx: StepContext) -> str:
    return f"posting that the resubmission failed in <#{ctx.step_payload['channel_id']}>"

def _tables_discarded(ctx: StepContext | OutcomeContext) -> bool:
    """Whether a league admin discarded a job that posts the interim results."""
    return any(
        _discarded(view.result) for view in ctx.steps
        if view.name in (POST_SESSION_RESULTS, POST_STANDINGS)
    )


def _withheld(ctx: StepContext | OutcomeContext) -> int | None:
    """The number of the round whose amendment held this opening's tables back, or None. A job
    saved before the opening recorded it carries none."""
    return (_open_result(ctx) or {}).get("withheld")


def _posted(ctx: StepContext | OutcomeContext) -> bool:
    """Whether the interim results went out in this opening: asked for, not held back, and no job
    posting them discarded."""
    return (
        bool(ctx.payload.get("publish", True))
        and _withheld(ctx) is None
        and not _tables_discarded(ctx)
    )


def _posted_by_this_opening(ctx: StepContext) -> bool:
    """`_posted`, for a job of either change that puts the prompt up: asked of the round's lane,
    the opening on the league lane said what it posted."""
    if "results_posted" in ctx.payload:
        return bool(ctx.payload["results_posted"])
    return _posted(ctx)


def prompt_steps(payload: dict[str, Any], channel_id: int) -> list[PlannedStep]:
    """The jobs that put the review's prompt up, in order: the prompt, the old prompt's deletion
    once the new one stands, the old approval message's, the resubmission's Cancel button taken
    down, and for a cancel or a failure its line. Beside the Cancel button come the resubmission's pickers, those the payload names in
    ``pickers`` (each a ``message_id`` and ``channel_id``, read by the opening where a resubmission
    ends), each edited to say the resubmission ended."""
    steps = [PlannedStep(_POST_REVIEW_PROMPT)]
    if payload.get("take_down_waiting"):
        steps.append(PlannedStep(review_wait.TAKE_DOWN_WAITING, {
            "round_id": int(payload["round_id"]), "channel_id": channel_id,
        }))
    steps.extend(review_posting._deletes(
        channel_id, standing_parts(payload.get("old_prompt_ids") or [], payload.get("old_prompt_id")),
        "penalty review prompt", kind="owned",
    ))
    # The approval message speaks for what was staged before the restart, which is lost. Every part
    # of it goes in one job, the part carrying the buttons last, whose record clears the row.
    steps.extend(review_posting._deletes(
        channel_id,
        standing_parts(payload.get("old_approval_ids") or [], payload.get("old_approval_id")),
        "penalty approval message", kind="owned", name=review_posting.WITHDRAW_APPROVAL,
        round_id=int(payload["round_id"]),
    ))
    if payload.get("cancel_message_id") is not None:
        steps.append(PlannedStep(_TAKE_DOWN_CANCEL, {
            "channel_id": channel_id, "message_id": int(payload["cancel_message_id"]),
        }))
    for picker in payload.get("pickers") or ():
        steps.append(PlannedStep(TAKE_DOWN_CHOICE, {
            "channel_id": int(picker["channel_id"]), "message_id": int(picker["message_id"]),
            "text": RESUBMISSION_ENDED_LINE,
        }))
    if payload.get("returning") == "restart":
        steps.append(PlannedStep(_POST_RESTART_NOTICE, {"channel_id": channel_id}))
    if payload.get("returning") == "cancelled":
        steps.append(PlannedStep(_POST_CANCEL_LINE, {"channel_id": channel_id}))
    if payload.get("returning") == "failed":
        steps.append(PlannedStep(_POST_FAILED_LINE, {"channel_id": channel_id}))
    return steps


def appeals_stage_steps(payload: dict[str, Any]) -> list[PlannedStep]:
    """The jobs that put the appeals stage up, in order: each message the stage-one review leaves
    standing taken down (``takedowns``), then the appeals prompt."""
    channel_id = int(payload["channel_id"])
    takedowns = payload.get("takedowns", [])
    steps = list(review_posting._deletes(
        channel_id, [int(down["message_id"]) for down in takedowns],
        " and ".join(dict.fromkeys(str(down["what"]) for down in takedowns)), kind="owned",
    ))
    steps.append(PlannedStep(
        review_verdicts.POST_APPEALS_PROMPT,
        {"round_id": int(payload["round_id"]), "division_id": int(payload["division_id"])},
    ))
    return steps


def _closing_lines(
    ctx: OutcomeContext, number: Any, division: str, *, open_lost: bool, prompt_lost: bool,
    left: list[str] | None, channel_deleted: bool = False,
) -> tuple[str, ...]:
    """The line the log carries once the review is open (or back): none where the opening was
    discarded, none for a cancel or a failure whose prompt was discarded (the review asked for
    again records it once its own prompt stands), the cancel's or the failure's line for a return
    (a failure at the start, whose payload names who pressed, as that press's failure), else the
    manager's line, `Incomplete` where a table or the prompt was discarded, naming each (*left*,
    as `_not_done` gives it). Where the prompt found its channel gone (*channel_deleted*) no
    prompt stands, so the manager's line does not say the review opened: it names what was
    discarded and is absent where nothing was, the channel's replacement telling of the rest."""
    returning = ctx.payload.get("returning")
    resubmission = f"the resubmission of round {number}{division}"
    if returning == "restart" and not open_lost:
        return (abandoned_line(
            str(ctx.payload["started_by_named"]),
            f"the “Resubmit Initial Results” button of {ctx.payload['round_label']}",
            lapsed=True,
            detail="The sessions entered were lost. The earlier results stand. "
                   "Press Resubmit again to re-enter them.",
        ),)
    if open_lost or (returning in _ENDED_BY_ITSELF and prompt_lost):
        return ()
    if returning == "cancelled":
        # The review a replaced channel asks again is the bot's: the cancel is still the member's.
        return (abandoned_line(
            ctx.payload.get("cancelled_by_named") or ctx.named, resubmission, lapsed=False,
            detail="The earlier results stand.\nPress 🔄 Resubmit Initial Results to start again.",
        ),)
    if returning == "failed" and ctx.payload.get("started_by_named") is not None:
        # The request for the first session, the one the press itself makes [RES-REV-070].
        return (
            f"❌ {ctx.payload['started_by_named']} | the “Resubmit Initial Results” button of "
            f"{ctx.payload['round_label']} | Failed\n"
            "  The first session could not be asked for. The earlier results stand.\n"
            "  Press 🔄 Resubmit Initial Results to start again.",
        )
    if returning == "failed":
        return (
            f"❌ {resubmission} failed before the earlier results were replaced\n"
            "  The earlier results stand.\n"
            "  Press 🔄 Resubmit Initial Results to start again.",
        )
    if ctx.actor_id is not None:
        # A table or the prompt a league admin discarded is named, with the commands that post a
        # table, as the approvals' lines name theirs: the review is open, but the league's
        # channels are not as a Success would say.
        left = left or []
        if channel_deleted and not left:
            return ()
        head = "Penalty review" if channel_deleted else "Penalty review opened"
        return (f"{ctx.named} | {head} | "
                f"{'Incomplete' if left else 'Success'}\n"
                f"  round {number}{division}"
                + "".join(f"\n  {text}" for text in left),)
    return ()


async def _reopening(
    db: aiosqlite.Connection, payload: dict[str, Any], number: Any, *, prompt_lost: bool,
    tables_stand: bool, carry_return: bool, still_to_end: bool = False,
) -> FollowOn:
    """The request for the review again that follows a Discard ("Discard reopens the review"):
    a fresh prompt replaces the dead one, and the interim results are not posted twice where they
    already stand. *still_to_end* says that the request discarded would have ended a resubmission
    and wrote nothing, so the one asked again stays tied to that resubmission
    (`resubmission_failure.in_hand`): with a Cancel ahead of it, or a later resubmission begun,
    it is then dropped."""
    round_id = int(payload["round_id"])
    if prompt_lost and tables_stand:
        await submission_store.mark_results_posted(db, round_id)
    stored = await (
        await db.execute(
            "SELECT results_posted FROM round_submission_channels WHERE round_id = ?",
            (round_id,),
        )
    ).fetchone()
    again: dict[str, Any] = {
        "round_id": round_id,
        "label": payload.get("label") or "Provisional Results",
        "publish": not (stored is not None and stored["results_posted"]),
        "old_prompt_id": payload.get("old_prompt_id"),
        "old_prompt_ids": payload.get("old_prompt_ids"),
        "old_approval_id": payload.get("old_approval_id"),
        "old_approval_ids": payload.get("old_approval_ids"),
        "round_number": payload.get("round_number"),
        "division_name": payload.get("division_name"),
    }
    if carry_return:
        for key in (
            "returning", "cancel_message_id", "started_by_named", "cancelled_by_named",
            "round_label", "channel_deleted",
        ):
            if payload.get(key) is not None:
                again[key] = payload[key]
    if still_to_end:
        for key in ("while_resubmitting", "resubmission_change"):
            if payload.get(key) is not None:
                again[key] = payload[key]
    if payload.get("mark") is not None:
        again["mark"] = payload["mark"]
    if payload.get("waited") or payload.get("take_down_waiting"):
        again["waited"] = True
    return FollowOn(
        KIND, again,
        f"the penalty review of round {number}, opened again after a job of it was discarded",
    )


def _open_result(ctx: StepContext | OutcomeContext) -> dict[str, Any] | None:
    """What the opening's ``open`` job returned, where it has run."""
    return next((view.result for view in ctx.steps if view.name == _OPEN), None)


def _hand_the_prompt_over(ctx: StepContext, channel_id: int) -> StepResult:
    """Ask the round's lane, in the opening's last save, to put the prompt up (C44a).

    The prompt is the submission channel's own post, so the round's lane posts it (R2(c)); the
    league's opening has put the interim results out by now, as the prompt waits for them. What the
    opening knows and the lane's change cannot read from its own steps goes in the payload: whether
    the results stand, whether an amendment held them back, and the lines naming what was not
    posted, worded for a prompt that stood and for one that is posted again.
    """
    payload = ctx.payload
    asked = {
        "round_id": int(payload["round_id"]),
        "channel_id": channel_id,
        "label": payload.get("label") or "Provisional Results",
        "publish": bool(payload.get("publish", True)),
        "round_number": payload.get("round_number"),
        "division_name": payload.get("division_name"),
        "old_prompt_id": payload.get("old_prompt_id"),
        "old_prompt_ids": payload.get("old_prompt_ids"),
        "old_approval_id": payload.get("old_approval_id"),
        "old_approval_ids": payload.get("old_approval_ids"),
        "cancel_message_id": payload.get("cancel_message_id"),
        "pickers": (_open_result(ctx) or {}).get("pickers", []),
        "returning": payload.get("returning"),
        "tables_discarded": _tables_discarded(ctx),
        "results_posted": _posted(ctx),
        "tables_withheld": _withheld(ctx) is not None,
        "left": review_posting.not_done(ctx, reposted=False) + _held_back(ctx),
        "left_reposted": review_posting.not_done(ctx, reposted=True),
        "mark": payload.get("mark"),
        "take_down_waiting": (_open_result(ctx) or {}).get("take_down_waiting", False),
    }
    if payload.get("returning") == "cancelled":
        # Who cancelled, for whatever writes the cancel's record in this prompt's place.
        asked["cancelled_by_named"] = payload.get("cancelled_by_named") or ctx.named
    if payload.get("returning") == "failed":
        # Who pressed, and on which round, for a failure's record written there likewise.
        for key in ("started_by_named", "round_label"):
            if payload.get(key) is not None:
                asked[key] = payload[key]
    return StepResult(
        result={"closed": True},
        follow_ons=(FollowOn(
            PROMPT_KIND, asked,
            f"the penalty review prompt of round {payload.get('round_number') or payload['round_id']}",
        ),),
    )


def _marked_channel(payload: dict[str, Any]) -> int | None:
    """The channel of the typed message the opening was asked with (its ``mark``), which waits
    while the opening is in hand: the last paste handed the review to the league, and a message
    typed after it is turned away like any typed while a turn waits. None where the opening was
    asked by no message (a round's start, a restart)."""
    mark = payload.get("mark")
    return int(mark["channel_id"]) if mark else None


def _opening_key(payload: dict[str, Any]) -> str:
    """The key of a request to open a round's review: the round's, and, where the request is tied
    to a resubmission, that resubmission's too. One left waiting by an ended resubmission then does
    nothing to refuse, as a repeat of itself, the Cancel press on the next."""
    key = f"{KIND}:{payload['round_id']}"
    change = payload.get("resubmission_change")
    return key if change is None else f"{key}:{change}"


def review_open_change(
    *, queue: ChangeQueue, server_config: ReadServerConfig, router: OutputRouter,
    attendance: AttendanceAfterReview, drawing: ImageDrawing | None = None,
    driver_names_read: AwaitedHook | None = None,
) -> ChangeType:
    """The change that opens a round's penalty review; see the module. *queue* is the one its
    prompt's buttons ask their changes of, *server_config* reads the configuration their tier check
    reads the roles from, *router* the output router their presses are logged through and
    *attendance* attendance's share of the review, which their state carries for the pardon
    form."""

    async def check(ctx: CheckContext) -> Verdict:
        member = ctx.origin is ChangeOrigin.MEMBER

        def no(reason: str) -> Verdict:
            # A member is refused; the bot's request has nothing left to do.
            return Verdict.refuse(f"⚠️ {reason}", reason) if member else Verdict.not_due(reason)

        round_id = int(ctx.payload["round_id"])
        row = await _round_and_channel(ctx.db_path, round_id)
        if row is None:
            return no("The round is no longer there.")
        if row["status"] not in _OPENABLE:
            return no(f"The round is {str(row['status']).replace('_', ' ').lower()}, so its "
                      f"penalty review cannot be opened.")
        if row["channel_id"] is None or row["closed"]:
            return no("The round's submission channel is closed.")
        if ctx.payload.get("while_resubmitting") and not resubmission_failure.in_hand(
            ctx.payload, row["resubmitting"], row["resubmission_change"]
        ):
            # The resubmission this would end has ended already: its swap replaced the results
            # (or another return ended it) while this waited. Ending it again would say the earlier
            # results stand over the replaced ones. A request asked again after its prompt was
            # discarded does not carry the mark, as the flag it waits on is cleared by then; one
            # asked again after its `open` was discarded, which ended nothing, carries it.
            return no("The resubmission has already ended.")
        approving = await unfinished(ctx.db_path, [REPORTS_APPROVE], excluding=ctx.change_id)
        if any(p.get("round_id") == round_id for p in approving):
            return no("The round's reports are being approved.")
        # Another round's amendment holds the division: opening this review would publish its
        # unapproved standings, and leave them published if it were cancelled or lapsed. So a
        # publishing request of member origin is refused, though nothing asks one today: a last
        # paste's and a swap's openings are follow-ons, of the bot's origin. The bot's is never
        # dropped for it: its review is still owed, and the amendment may be undone before its turn
        # comes, so `open` judges the hold in its own save and holds only the tables back. A review
        # put back without publishing (a resubmission's cancel or failure, a restart's) computes
        # and posts nothing, so the amendment holds nothing it could expose.
        if member and bool(ctx.payload.get("publish", True)):
            held = await held_by_amendment(
                ctx.db_path, round_id, int(row["division_id"]),
                then="The review opens once that ends.",
            )
            if held is not None:
                return no(held)
        guild = await _guild_or_none(ctx)
        if guild is None:
            return no(_NO_SERVER)
        return Verdict.go()

    async def open_review(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        facts = await season_service.round_facts_on(db, round_id)
        row = await (
            await db.execute(
                "SELECT channel_id, waiting_message_id FROM round_submission_channels "
                "WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        if facts is None or row is None:
            raise LookupError(f"round {round_id} has no submission channel to open a review in")
        division_id = facts.division_id
        if await review_wait.review_waits_on(db, round_id):
            return StepResult(
                result={"opened": False, "waiting": True, "round_number": facts.round_number},
                follow_ons=(review_wait.wait_request(
                    round_id, int(row["channel_id"]), round_number=facts.round_number,
                    division_name=facts.division_name, mark=payload.get("mark"),
                ),),
            )
        publish = bool(payload.get("publish", True))
        label = payload.get("label") or "Provisional Results"
        withheld: int | None = None
        if publish:
            # Judged here, under the lock, and not as the change is asked: an amendment a restart
            # undoes ahead of this change no longer holds anything.
            amendment = await another_round_amended_on(db, round_id, division_id)
            if amendment is not None:
                withheld, publish = int(amendment["round_number"]), False
        if publish:
            if await standings_kept_on(db) is StandingsKept.LATEST:
                # Only the latest round's standings stand, and a round reviewed late is not it:
                # the rounds after it are worked out again, so that what is posted counts it.
                # Where every round's standings are kept the opening posts only this round's, and
                # the report and appeals approvals recompute and repost the rounds after it.
                await cascade_recompute_from_round_on(
                    db, division_id, round_id, display_names(ctx)
                )
            else:
                await compute_and_persist_round_on(db, round_id, division_id, display_names(ctx))
        returning = payload.get("returning")
        await submission_store.open_review(db, round_id)
        if returning:
            await submission_store.end_resubmission(db, round_id, replaced=False)
        # The results are in, so the round now waits on report verdicts and can no longer be
        # cancelled: the drivers have reports and appeals to lodge. Written in the save that
        # sets the flag, so the round and its channel never contradict each other.
        await set_round_status_on(
            db, round_id, RoundStatus.AWAITING_REPORT_VERDICTS, only_from=ROUND_CANCELLABLE
        )

        channel_id = int(row["channel_id"])
        pickers: list[dict[str, int]] = []
        if returning:
            # The pickers a resubmission leaves standing, closed once the prompt is back.
            pickers = [
                {"message_id": int(found["message_id"]), "channel_id": int(found["channel_id"])}
                for found in await (
                    await db.execute(
                        "SELECT message_id, channel_id FROM config_choices "
                        "WHERE round_id = ? AND resubmission = 1 ORDER BY message_id",
                        (round_id,),
                    )
                ).fetchall()
            ]
        take_down = bool(payload.get("waited")) or row["waiting_message_id"] is not None
        then: list[PlannedStep] = []
        if publish:
            then.extend(await plan_posts(db, round_id, label=label))
        if ctx.actor_id is None:
            then.extend(prompt_steps(
                {**payload, "pickers": pickers, "take_down_waiting": take_down}, channel_id
            ))
        return StepResult(
            result={
                "opened": True, "pickers": pickers, "withheld": withheld,
                "round_number": facts.round_number, "take_down_waiting": take_down,
            },
            then=tuple(then),
        )

    async def names_not_discarded(ctx: StepContext) -> bool:
        """The save reads the display names only where the results are published, and is due
        only where they were resolved: a discarded `names` leaves nothing changed."""
        if not bool(ctx.payload.get("publish", True)):
            return True
        return not any(view.name == NAMES and _discarded(view.result) for view in ctx.steps)

    async def close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        facts = await season_service.round_facts_on(db, round_id)
        channel = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        channel_id = None if channel is None else channel["channel_id"]
        number = "?" if facts is None else facts.round_number
        division = "" if facts is None else f" ({facts.division_name})"
        views = {view.name: view for view in ctx.steps}
        opened = views.get(_OPEN)
        open_lost = opened is None or _discarded(opened.result) or _dropped(opened.result)
        prompt = views.get(_POST_REVIEW_PROMPT)
        prompt_lost = prompt is not None and _discarded(prompt.result)

        if (_open_result(ctx) or {}).get("waiting"):
            return StepResult(result={"closed": True})
        if not open_lost and ctx.actor_id is not None and facts is not None and channel_id:
            return _hand_the_prompt_over(ctx, int(channel_id))

        returning = payload.get("returning")
        lines = _closing_lines(
            ctx, number, division, open_lost=open_lost, prompt_lost=prompt_lost,
            left=None if open_lost else _not_done(ctx),
        )
        if not (open_lost or prompt_lost):
            return StepResult(
                result={"closed": True}, lines=lines,
                follow_ons=await _replacement_owed(db, ctx, _POST_REVIEW_PROMPT),
            )

        # A discarded `open` wrote nothing, so the return is carried on; so is a cancel whose
        # prompt was discarded, its line still owed until a prompt stands.
        return StepResult(
            result={"closed": True, "reopened": True},
            lines=lines,
            follow_ons=(await _reopening(
                db, payload, number, prompt_lost=prompt_lost,
                tables_stand=_posted(ctx),
                carry_return=open_lost or returning in _ENDED_BY_ITSELF,
                # A restart's own `abandon` has ended its resubmission already.
                still_to_end=open_lost and returning in _ENDED_BY_ITSELF,
            ),),
        )

    async def describe_open(_ctx: StepContext) -> str:
        return "opening the penalty review"

    async def describe_close(_ctx: StepContext) -> str:
        return "recording that the penalty review is open"

    async def would_be_left_unreviewed(ctx: StepContext) -> str:
        called = await season_service.round_called(ctx.db_path, int(ctx.payload["round_id"]))
        return (
            f"{called} could be left in its penalty review with no prompt, never final, until "
            "the bot restarts"
        )

    def outcome(ctx: OutcomeContext) -> str:
        done = {view.name: view for view in ctx.steps}
        opened = done.get(_OPEN)
        if opened is None or _discarded(opened.result) or _dropped(opened.result):
            return "Nothing was changed. The penalty review is being opened again."
        number = ctx.payload.get("round_number") or ctx.payload["round_id"]
        division = ctx.payload.get("division_name")
        named = f"round {number}" + (f" ({division})" if division else "")
        if (opened.result or {}).get("waiting"):
            return "⏳ Nothing was posted: the round waits for earlier rounds."
        if ctx.payload.get("returning") == "cancelled":
            # What the Cancel press was told before the review was asked for
            # [RES-REV-067].
            return "\n".join([
                f"↩️ Resubmission of {named} cancelled. The earlier results stand.",
                *_not_done(ctx),
            ])
        reply = f"✅ The penalty review is open ({named})."
        return "\n".join([reply, *_not_done(ctx)])

    async def abandon(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        round_id = int(ctx.payload["round_id"])
        await submission_store.end_resubmission(db, round_id, replaced=False)
        return StepResult(result={"abandoned": True})

    async def describe_abandon(ctx: StepContext) -> str:
        cause = "the deletion of its channel" if ctx.payload.get("channel_deleted") else "a restart"
        return f"ending the resubmission {cause} cut short"

    notice = post_step(
        _POST_RESTART_NOTICE, describing="telling the channel the resubmission was lost"
    )

    async def post_restart_notice(ctx: StepContext) -> StepResult:
        """Say the sessions entered were lost; completing, posting nothing, where the channel is
        gone."""
        guild = await _league_guild(ctx.bot)
        if channel_gone(guild, int(ctx.step_payload["channel_id"])):
            return StepResult(result={"posted": False})
        text = DELETED_NOTICE if ctx.payload.get("channel_deleted") else RESTART_NOTICE
        return await notice.run(replace(ctx, step_payload={**ctx.step_payload, "text": text}))

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        if payload.get("returning") == "restart":
            return (
                PlannedStep(NAMES), PlannedStep(_ABANDON), PlannedStep(_OPEN), PlannedStep(_CLOSE)
            )
        return (PlannedStep(NAMES), PlannedStep(_OPEN), PlannedStep(_CLOSE))

    steps: dict[str, Step] = {
        **{name: step for name, step in posting_steps(drawing, driver_names_read).items()},
        _ABANDON: Step(_ABANDON, StepKind.SAVE, abandon, describe=describe_abandon),
        _POST_RESTART_NOTICE: Step(
            _POST_RESTART_NOTICE, StepKind.ACT, post_restart_notice, describe=notice.describe,
        ),
        _OPEN: Step(
            _OPEN, StepKind.SAVE, open_review, still_due=names_not_discarded,
            describe=describe_open,
        ),
        _POST_REVIEW_PROMPT: Step(
            _POST_REVIEW_PROMPT, StepKind.ACT, _post_prompt_job(queue, server_config, router, attendance),
            describe=_describe_prompt, record=_record_prompt,
        ),
        _TAKE_DOWN_CANCEL: Step(
            _TAKE_DOWN_CANCEL, StepKind.EDIT, _take_down_cancel_job, describe=_describe_take_down,
        ),
        TAKE_DOWN_CHOICE: take_down_choice_step(),
        review_wait.TAKE_DOWN_WAITING: review_wait.take_down_waiting_step(),
        review_posting.WITHDRAW_APPROVAL: _withdraw_approval_step(),
        _POST_CANCEL_LINE: Step(
            _POST_CANCEL_LINE, StepKind.ACT, _end_line_job(CANCELLED_LINE),
            still_due=_prompt_not_discarded,
            describe=_describe_cancel_line,
        ),
        _POST_FAILED_LINE: Step(
            _POST_FAILED_LINE, StepKind.ACT, _end_line_job(FAILED_LINE),
            still_due=_prompt_not_discarded, describe=_describe_failed_line,
        ),
        _CLOSE: Step(
            _CLOSE, StepKind.SAVE, close, describe=describe_close,
            undiscardable=would_be_left_unreviewed,
        ),
    }
    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(NAMES), PlannedStep(_OPEN), PlannedStep(_CLOSE)),
        plan=plan,
        steps=steps,
        check=check,
        key=_opening_key,
        doing=lambda payload: _naming("Opening the penalty review", payload),
        outcome=outcome,
        turn_channel=_marked_channel,
        tell_origin=tell_image_notices,
    )


def review_prompt_change(
    *, queue: ChangeQueue, server_config: ReadServerConfig, router: OutputRouter,
    attendance: AttendanceAfterReview,
) -> ChangeType:
    """The change that puts a round's penalty review prompt up, on the round's lane (C44a).

    Asked by `results.review.open` in its last save where a conversation handed the review over (a
    last paste, a resubmission's swap or Cancel): it posts the stage prompt in the submission
    channel, deletes the old one once the new stands, takes a resubmission's Cancel button down and
    posts the cancel line, and records the prompt's id on the round's row. A refusal stops the
    round's lane alone. Where the prompt's post is discarded its `close` asks the review again, as
    the opening did when the prompt was one of its own jobs, and writes the opening's line.

    The payload is the opening's own (``round_id``, ``label``, ``publish``, ``old_prompt_id``,
    ``cancel_message_id``, ``returning``) with ``channel_id`` (the lane), ``results_posted``,
    ``tables_discarded``, ``tables_withheld`` (another round's amendment held them back), the
    lines ``left`` and ``left_reposted`` the opening worded, and
    ``pickers`` (the resubmission's pickers to close, where it ends). The
    conversation still stands while the round's row names the channel and is not closed.

    **The same change puts the appeals stage up** (C44b), where its payload has ``stage`` set to
    `APPEALS_STAGE`: the reports approval, in its last save, asks it to take the stage-one prompt
    and the approval message down (``takedowns``, each ``message_id`` and ``what``) and to post the
    appeals prompt for ``round_id`` and ``division_id``, saving its id on the round's row, whose
    stage-one approval message it clears in its own `close` (#783). A
    prompt whose post is discarded is asked for again by `results.appeals.open`, as the approval
    did when the prompt was one of its own jobs.
    """

    async def check(ctx: CheckContext) -> Verdict:
        row = await _round_and_channel(ctx.db_path, int(ctx.payload["round_id"]))
        if row is None or row["channel_id"] is None or row["closed"] or (
            int(row["channel_id"]) != int(ctx.payload["channel_id"])
        ):
            return Verdict.not_due("The round's submission channel is closed.")
        if ctx.payload.get("stage") == APPEALS_STAGE and (
            row["status"] != RoundStatus.AWAITING_APPEAL_VERDICTS.value
        ):
            return Verdict.not_due("The round is no longer awaiting its appeal verdicts.")
        return Verdict.go()

    async def conversation_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
        row = await (
            await db.execute(
                "SELECT 1 FROM round_submission_channels WHERE round_id = ? AND channel_id = ? "
                "AND closed = 0",
                (int(payload["round_id"]), int(payload["channel_id"])),
            )
        ).fetchone()
        return row is not None

    async def close_appeals_stage(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Where the appeals prompt's post was discarded, ask for it again, as the bot: the stage
        stays open with no prompt otherwise ("Discard reopens the review").

        The row stops naming stage one's approval message, which the stage's jobs have taken down:
        the appeals review's own question is kept in the same columns (#783), so the row must name
        only the question the appeals review holds: a staging, a replacement and a restart's
        put-back read the row for the question to delete, and would otherwise take stage one's
        deleted message for it."""
        await submission_store.forget_approval_question(db, int(ctx.payload["round_id"]))
        if not _appeals_prompt_discarded(ctx):
            return StepResult(
                result={"closed": True},
                follow_ons=await _replacement_owed(db, ctx, review_verdicts.POST_APPEALS_PROMPT),
            )
        again = {
            "round_id": int(ctx.payload["round_id"]),
            "division_id": int(ctx.payload["division_id"]),
            "old_prompt_id": None,
            "round_number": ctx.payload.get("round_number"),
            "division_name": ctx.payload.get("division_name"),
        }
        return StepResult(
            result={"closed": True, "reopened": True},
            follow_ons=(FollowOn(
                APPEALS_OPEN_KIND, again,
                "the appeals review prompt, posted again after its post was discarded",
            ),),
        )

    async def close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        if payload.get("stage") == APPEALS_STAGE:
            return await close_appeals_stage(db, ctx)
        facts = await season_service.round_facts_on(db, int(payload["round_id"]))
        number = "?" if facts is None else facts.round_number
        division = "" if facts is None else f" ({facts.division_name})"
        prompt = next((view for view in ctx.steps if view.name == _POST_REVIEW_PROMPT), None)
        prompt_lost = prompt is not None and _discarded(prompt.result)
        channel_deleted = prompt is not None and bool((prompt.result or {}).get("channel_deleted"))
        # Either way the review asked for again posts every table afresh where one was discarded,
        # and judges another round's amendment afresh.
        left = list(payload["left_reposted" if prompt_lost or channel_deleted else "left"])
        if prompt_lost:
            left.append("⚠️ The penalty review prompt was not posted. It is being posted again.")
        lines = _closing_lines(
            ctx, number, division, open_lost=False, prompt_lost=prompt_lost, left=left,
            channel_deleted=channel_deleted,
        )
        if not prompt_lost:
            return StepResult(
                result={"closed": True}, lines=lines,
                follow_ons=await _replacement_owed(db, ctx, _POST_REVIEW_PROMPT),
            )
        return StepResult(
            result={"closed": True, "reopened": True},
            lines=lines,
            follow_ons=(await _reopening(
                db, payload, number, prompt_lost=True,
                tables_stand=bool(payload["results_posted"]),
                carry_return=payload.get("returning") in _ENDED_BY_ITSELF,
            ),),
        )

    async def describe_close(_ctx: StepContext) -> str:
        return "recording that the penalty review is open"

    async def would_be_left_unreviewed(ctx: StepContext) -> str:
        called = await season_service.round_called(ctx.db_path, int(ctx.payload["round_id"]))
        review = "appeals" if ctx.payload.get("stage") == APPEALS_STAGE else "penalty"
        return (
            f"{called} could be left in its {review} review with no prompt, never final, until "
            "the bot restarts"
        )

    def outcome(ctx: OutcomeContext) -> str:
        if ctx.payload.get("stage") == APPEALS_STAGE:
            left = review_posting.not_done(ctx)
            if any(
                view.name == review_verdicts.POST_APPEALS_PROMPT and _discarded(view.result)
                for view in ctx.steps
            ):
                return "\n".join([
                    "⚠️ The appeals review prompt was not posted. It is being posted again.", *left,
                ])
            return "\n".join([
                f"✅ The appeals review prompt is up (round {ctx.payload['round_id']}).", *left,
            ])
        return f"✅ The penalty review prompt is up (round {ctx.payload['round_id']})."

    def finished_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        """A discarded appeals prompt is named in the log, as the approval's own line named it
        when the prompt was one of its jobs: the reply that approved the reports has long been
        sent."""
        if ctx.payload.get("stage") != APPEALS_STAGE:
            return ()
        prompt = next(
            (v for v in ctx.steps if v.name == review_verdicts.POST_APPEALS_PROMPT), None
        )
        if prompt is None or not _discarded(prompt.result):
            return ()
        number = ctx.payload.get("round_number") or ctx.payload["round_id"]
        return (
            f"{ctx.named} | Penalty review approved | Incomplete\n"
            f"  round: {number} ({ctx.payload.get('division_name', '?')})\n"
            "  ⚠️ The appeals review prompt was not posted. It is being posted again.",
        )

    def tell_origin(ctx: OutcomeContext) -> str | None:
        """The manager's reply to the approval, while it can be updated, hears of a discarded
        appeals prompt too: the approval's own reply was sent before the prompt was tried."""
        if ctx.payload.get("stage") != APPEALS_STAGE:
            return None
        prompt = next(
            (v for v in ctx.steps if v.name == review_verdicts.POST_APPEALS_PROMPT), None
        )
        if prompt is None or not _discarded(prompt.result):
            return None
        return "⚠️ The appeals review prompt was not posted. It is being posted again."

    steps: dict[str, Step] = {
        DELETE_MESSAGE: posting_steps()[DELETE_MESSAGE],
        review_verdicts.POST_APPEALS_PROMPT: review_verdicts.appeals_prompt_step(queue, server_config, router, attendance),
        _POST_REVIEW_PROMPT: Step(
            _POST_REVIEW_PROMPT, StepKind.ACT, _post_prompt_job(queue, server_config, router, attendance),
            describe=_describe_prompt, record=_record_prompt,
        ),
        _TAKE_DOWN_CANCEL: Step(
            _TAKE_DOWN_CANCEL, StepKind.EDIT, _take_down_cancel_job, describe=_describe_take_down,
        ),
        TAKE_DOWN_CHOICE: take_down_choice_step(),
        review_wait.TAKE_DOWN_WAITING: review_wait.take_down_waiting_step(),
        review_posting.WITHDRAW_APPROVAL: _withdraw_approval_step(),
        _POST_CANCEL_LINE: Step(
            _POST_CANCEL_LINE, StepKind.ACT, _end_line_job(CANCELLED_LINE),
            still_due=_prompt_not_discarded, describe=_describe_cancel_line,
        ),
        _POST_FAILED_LINE: Step(
            _POST_FAILED_LINE, StepKind.ACT, _end_line_job(FAILED_LINE),
            still_due=_prompt_not_discarded, describe=_describe_failed_line,
        ),
        _CLOSE: Step(
            _CLOSE, StepKind.SAVE, close, describe=describe_close,
            undiscardable=would_be_left_unreviewed,
        ),
        typed_turns.CLEAR_MARK: typed_turns.clear_mark_step(),
    }

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        if payload.get("stage") == APPEALS_STAGE:
            return (*appeals_stage_steps(payload), PlannedStep(_CLOSE))
        # The last paste's ⏳ is cleared once the prompt stands (the member seeing nothing else
        # while the league worked), a reopening after a discard carrying it on.
        clear = (
            (PlannedStep(typed_turns.CLEAR_MARK, dict(payload["mark"])),)
            if payload.get("mark") else ()
        )
        return (*prompt_steps(payload, int(payload["channel_id"])), *clear, PlannedStep(_CLOSE))

    def key(payload: dict[str, Any]) -> str:
        stage = ":appeals" if payload.get("stage") == APPEALS_STAGE else ""
        return f"{PROMPT_KIND}{stage}:{payload['round_id']}"

    def doing(payload: dict[str, Any]) -> str:
        if payload.get("stage") == APPEALS_STAGE:
            return _naming("Putting up the appeals review prompt", payload)
        return _naming("Putting up the penalty review prompt", payload)

    return ChangeType(
        kind=PROMPT_KIND,
        opening=(),
        steps=steps,
        check=check,
        key=key,
        doing=doing,
        outcome=outcome,
        lane=lambda payload: f"channel:{int(payload['channel_id'])}",
        conversation_open=conversation_open,
        writes=("round_submission_channels", "config_choices"),
        plan=plan,
        finished_lines=finished_lines,
        tell_origin=tell_origin,
    )


def _refusal(ctx: CheckContext, reason: str) -> Verdict:
    """A member's request is refused; the bot's request has nothing left to do."""
    if ctx.origin is ChangeOrigin.MEMBER:
        return Verdict.refuse(f"⚠️ {reason}", reason)
    return Verdict.not_due(reason)


def appeals_open_change(
    *, queue: ChangeQueue, server_config: ReadServerConfig, router: OutputRouter,
    attendance: AttendanceAfterReview,
    driver_names_read: AwaitedHook | None = None,
) -> ChangeType:
    """The change that posts a round's appeals prompt again, as the bot, after a restart or a
    Discard; see the module. Its payload is ``round_id``, ``division_id`` and ``old_prompt_id``,
    the prompt it replaces once the new one stands."""

    async def check(ctx: CheckContext) -> Verdict:
        round_id = int(ctx.payload["round_id"])
        row = await _round_and_channel(ctx.db_path, round_id)
        if row is None:
            return _refusal(ctx, "The round is no longer there.")
        if row["status"] != RoundStatus.AWAITING_APPEAL_VERDICTS.value:
            return _refusal(ctx, "The round is no longer awaiting its appeal verdicts.")
        if row["channel_id"] is None or row["closed"]:
            return _refusal(ctx, "The round's submission channel is closed.")
        approving = await unfinished(ctx.db_path, [APPEALS_APPROVE], excluding=ctx.change_id)
        if any(p.get("round_id") == round_id for p in approving):
            return _refusal(ctx, "The round's appeals are being approved.")
        guild = await _guild_or_none(ctx)
        if guild is None:
            return _refusal(ctx, _NO_SERVER)
        return Verdict.go()

    async def plan(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Plan the prompt, then the old prompt's deletion: the new one stands first."""
        round_id = int(ctx.payload["round_id"])
        facts = await season_service.round_facts_on(db, round_id)
        row = await (
            await db.execute(
                "SELECT channel_id, approval_message_id, approval_message_ids "
                "FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        if facts is None or row is None:
            raise LookupError(f"round {round_id} has no submission channel to post a prompt in")
        then = [PlannedStep(
            review_verdicts.POST_APPEALS_PROMPT,
            {"round_id": round_id, "division_id": facts.division_id},
        )]
        then.extend(review_posting._deletes(
            int(row["channel_id"]),
            standing_parts(ctx.payload.get("old_prompt_ids") or [], ctx.payload.get("old_prompt_id")),
            "appeals review prompt", kind="owned",
        ))
        # The approval question No Changes / Confirm posted before the restart is read from the
        # row, which names it (#783): it speaks for what was staged before the restart, which is
        # lost, and its Approve would stand beside a review that holds no question. It is deleted
        # once the new prompt stands, the row cleared with it.
        if row["approval_message_id"] is not None:
            then.extend(review_posting._deletes(
                int(row["channel_id"]),
                standing_parts(
                    ids_from_text(row["approval_message_ids"]), int(row["approval_message_id"])
                ),
                "appeals approval question", kind="owned",
                name=review_posting.WITHDRAW_APPROVAL, round_id=round_id,
            ))
        return StepResult(result={"planned": True}, then=tuple(then))

    async def close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Where the prompt's post was discarded, ask for it again: the stage stays open with no
        prompt otherwise ("Discard reopens the review"). Where it found the channel gone, ask for
        the channel's replacement."""
        if not _appeals_prompt_discarded(ctx):
            return StepResult(
                result={"closed": True},
                follow_ons=await _replacement_owed(db, ctx, review_verdicts.POST_APPEALS_PROMPT),
            )
        again = {
            "round_id": int(ctx.payload["round_id"]),
            "division_id": int(ctx.payload["division_id"]),
            "old_prompt_id": None,
            "round_number": ctx.payload.get("round_number"),
            "division_name": ctx.payload.get("division_name"),
        }
        return StepResult(
            result={"closed": True, "reopened": True},
            follow_ons=(FollowOn(
                APPEALS_OPEN_KIND, again,
                "the appeals review prompt, posted again after its post was discarded",
            ),),
        )

    async def still_awaiting_appeals(ctx: StepContext) -> bool:
        """The reopening is owed while its round awaits its appeal verdicts with its submission
        row open: a Retry after the round became final, or its channel closed, drops it."""
        row = await _round_and_channel(ctx.db_path, int(ctx.payload["round_id"]))
        return (
            row is not None
            and row["status"] == RoundStatus.AWAITING_APPEAL_VERDICTS.value
            and row["channel_id"] is not None
            and not row["closed"]
        )

    async def would_have_no_prompt(ctx: StepContext) -> str:
        called = await season_service.round_called(ctx.db_path, int(ctx.payload["round_id"]))
        return (
            f"{called}'s appeals review would have no prompt, and the round would not become "
            "final, until the bot restarts"
        )

    async def describe_plan(_ctx: StepContext) -> str:
        return "working out where the appeals review prompt goes"

    async def describe_close(_ctx: StepContext) -> str:
        return "recording that the appeals review prompt is back"

    def outcome(ctx: OutcomeContext) -> str:
        left = review_posting.not_done(ctx)
        prompt = next(
            (v for v in ctx.steps if v.name == review_verdicts.POST_APPEALS_PROMPT), None
        )
        if prompt is not None and _discarded(prompt.result):
            left.append("⚠️ The appeals review prompt was not posted. It is being posted again.")
        return "\n".join(["✅ The appeals review prompt is posted again.", *left])

    steps: dict[str, Step] = {
        **posting_steps(driver_names_read=driver_names_read),
        review_verdicts.POST_APPEALS_PROMPT: review_verdicts.appeals_prompt_step(queue, server_config, router, attendance),
        review_posting.WITHDRAW_APPROVAL: _withdraw_approval_step(_appeals_prompt_not_discarded),
        _OPEN: Step(
            _OPEN, StepKind.SAVE, plan, still_due=still_awaiting_appeals,
            describe=describe_plan, undiscardable=would_have_no_prompt,
        ),
        _CLOSE: Step(
            _CLOSE, StepKind.SAVE, close, describe=describe_close,
            undiscardable=would_have_no_prompt,
        ),
    }
    return ChangeType(
        kind=APPEALS_OPEN_KIND,
        opening=(PlannedStep(_OPEN), PlannedStep(_CLOSE)),
        steps=steps,
        check=check,
        key=lambda payload: f"{APPEALS_OPEN_KIND}:{payload['round_id']}",
        doing=lambda payload: _naming("Posting the appeals review prompt again", payload),
        outcome=outcome,
    )


def close_stale_change() -> ChangeType:
    """The change that closes a FINAL round's submission channel a run from before this change
    left open; see the module. Its payload is ``round_id``."""

    async def check(ctx: CheckContext) -> Verdict:
        row = await _round_and_channel(ctx.db_path, int(ctx.payload["round_id"]))
        if row is None:
            return _refusal(ctx, "The round is no longer there.")
        if row["status"] != RoundStatus.FINAL.value:
            return _refusal(ctx, "The round is not final, so its review is not stale.")
        if row["channel_id"] is None or row["closed"]:
            return _refusal(ctx, "The round's submission channel is already closed.")
        return Verdict.go()

    async def stale(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        round_id = int(ctx.payload["round_id"])
        row = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        if row is None:
            raise LookupError(f"round {round_id} has no submission channel to close")
        return StepResult(
            result={"planned": True},
            then=(PlannedStep(DELETE_CHANNEL, {
                "channel_id": int(row["channel_id"]), "round_id": round_id,
                "what": "submission channel", "reason": "Stale penalty review closed",
            }),),
        )

    async def record_closed(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        """Mark the row closed with the deletion, so a channel that could not be deleted keeps
        its row for the retry."""
        await submission_store.close(db, int(ctx.step_payload["round_id"]))
        await _record_channel_deleted(db, ctx, result)

    async def close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        facts = await season_service.round_facts_on(db, int(ctx.payload["round_id"]))
        where = "" if facts is None else f"round {facts.round_number} ({facts.division_name})"
        return StepResult(
            result={"closed": True},
            lines=(
                f"{ctx.named} | Stale penalty review closed | Success\n"
                f"  {where}\n"
                "  The round is final, and its submission channel was left open by an older run: "
                "it was closed.",
            ),
        )

    async def describe_stale(_ctx: StepContext) -> str:
        return "closing a final round's stale submission channel"

    async def describe_close(_ctx: StepContext) -> str:
        return "recording that the stale penalty review was closed"

    def outcome(ctx: OutcomeContext) -> str:
        return "\n".join(["✅ The stale penalty review is closed.", *review_posting.not_done(ctx)])

    steps: dict[str, Step] = {
        DELETE_CHANNEL: replace(posting_steps()[DELETE_CHANNEL], record=record_closed),
        _OPEN: Step(_OPEN, StepKind.SAVE, stale, describe=describe_stale),
        _CLOSE: Step(_CLOSE, StepKind.SAVE, close, describe=describe_close),
    }
    return ChangeType(
        kind=CLOSE_STALE_KIND,
        opening=(PlannedStep(_OPEN), PlannedStep(_CLOSE)),
        steps=steps,
        check=check,
        key=lambda payload: f"{CLOSE_STALE_KIND}:{payload['round_id']}",
        doing=lambda payload: _naming("Closing a stale penalty review", payload),
        outcome=outcome,
    )
