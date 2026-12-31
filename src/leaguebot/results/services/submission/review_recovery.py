"""What a restart does to a round whose submission channel was left open (#439, slice 2).

Restart recovery decides here, per round: `recover_orphaned_submission_channels`
(`submission_recovery`) reads the rows of the open channels and calls it, so the wiring gains no rule. A review is
put back by asking the change queue, as the bot, for the change that does it
(``results.review.open``, ``results.appeals.open``, ``results.review.close_stale``): recovery posts nothing and deletes nothing of a review itself.

**A channel deleted while the bot was stopped is replaced before anything else is judged** (#1023):
where the server is in the cache, the channel is gone from it and the round is neither final nor
cancelled, recovery asks `results.submission.replace_channel`, whatever stage the round is at and
whatever else of it is in hand, unless a replacement of that channel is in hand already. A final
round is given no new channel [RES-RST-011].

**A round whose review, or whose submission, a change is carrying out is left alone**, a stopped
one included: a paste's turn, the cancelled sessions' lines or the closing of the channel they
leave, a resubmission or its swap, a channel's replacement (`SUBMISSION_KINDS`). Recovery over any of them would delete the
sessions of a finished round as a first paste cut short, or end a resubmission whose swap is queued. Nothing
overtakes a stopped job, so the change finishes it, and a second prompt posted beside it would
replace the one a queued approval was pressed on and refuse that approval at its check. **A change
on the lane of a channel the row no longer names is not counted**: it was left stopped in a channel
deleted and replaced since, and counting it would keep every later restart from putting the review
back. A round with no change in hand is put back by the stage it was left at:

- its report stage (the review flag is up): ``results.review.open`` with ``publish = not
  results_posted``, so interim results already posted are not posted again, and the old prompt's id
  (and the approval message's) for the change to delete once the new prompt stands, with every
  part of either where it was posted in several messages;
- every session in, no review yet, and an earlier round still unfinished [RES-SUB-048]: it goes
  on waiting [RES-RST-004], its sessions and channel kept. ``results.review.wait`` is asked only
  where the row names no message, the bot having stopped or the post having been discarded before
  one was recorded;
- its appeals stage: ``results.appeals.open`` with the old prompt's id, and every part of it;
- a FINAL round with its channel still open, which only a run from before this change can leave:
  ``results.review.close_stale``, in place of a dead review posted again at every restart;
- a round that ended cancelled, every session being entered as not held, with its channel still
  open (the bot stopped, or the closing was discarded, before it was closed): only
  ``results.submission.close_channel``, as a restart, deleting the channel. Its sessions stand and
  its notes were posted, so it is never taken for a first paste cut short, whose results recovery
  deletes, nor for a review, whatever the flag a resubmission left up;
- a round whose last paste finished but whose review never opened, because its opening was
  discarded, or because its wait ended with nothing asked: ``results.review.open`` again. **The queue's own record is the durable mark that the
  last paste finished** (:func:`~leaguebot.framework.services.queue.queue_records.ever_asked`): the paste asks
  for the review, or says that the round waits, as its last act, and the request is kept in whatever state it ends. Without the
  mark such a round, results all in and review flag still down, is indistinguishable from a first
  paste cut short, whose results recovery deletes.

Anything else is a first paste cut short and is not a review: :func:`recover_review` says so by
returning ``False``, and `submission_recovery` asks the queue for it as `results.submission.restart`.

A resubmission a restart cut short is ended by the review's opening itself. Its collection lived
in memory; recovery asks ``results.review.open`` returning from a restart, whose own jobs clear the
flag and the drafts, take the Cancel button down and tell the channel. Its ``publish`` is that of any
report stage, so tables never all posted go out with the review [RES-RST-016].
The "penalties already applied" warning is gone with the column it read: the queue carries what was
staged, so a penalty applied and unannounced cannot happen.

A failure to put a review back is raised to the caller, `submission_recovery`, which records it
against the round and goes on with the rest (it runs inside start-up, and one round unrecoverable
must not stop the others).
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import ChangeOrigin
from leaguebot.core.models.round import RoundStatus
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.queue_records import ever_asked, unfinished
from leaguebot.framework.utils.channels import channel_gone
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.framework.utils.log_lines import name_of_member
from leaguebot.results.services.review import review_open_change, review_wait
from leaguebot.results.services.submission import resubmission_changes, submission_changes, submission_turn_change
from leaguebot.results.services.submission.channel_replacement import (
    KIND as REPLACE_CHANNEL_KIND,
    ask_channel_replacement,
)
from leaguebot.results.services.review.review_changes import round_in_hand
from leaguebot.results.services.review.review_message_parts import ids_from_text

log = logging.getLogger(__name__)


class OpenChannelRow(Protocol):
    """A round's open submission channel row with its round's facts: what `recover_review` reads
    of it by column name, as a row of the channel table or a dict of it with the round's."""

    def __getitem__(self, key: str, /) -> Any: ...


_BOT = ChangeOrigin.BOT


def _name_every_part(
    payload: dict[str, Any], row: OpenChannelRow, column: str, key: str
) -> None:
    """Put in *payload*, as *key*, every part of a message the row's *column* names, in the order
    posted (#722): the single id beside it is only the part carrying the buttons, and a message
    posted in several comes down whole. A row naming no parts leaves the payload as it is."""
    try:
        parts = ids_from_text(row[column])
    except (KeyError, IndexError):
        return
    if parts:
        payload[key] = parts

#: Every kind of change that carries out part of a round's submission: a paste's turn, the
#: cancelled sessions' lines and the closing of a channel they leave, a resubmission and its swap,
#: the opening of the submission and its clearing at a restart (the row of an opening whose
#: prompt is still to be posted already stands open), the replacement of a deleted channel, and
#: the message saying that a round waits. A payload names its round, or only the channel it was
#: typed in.
SUBMISSION_KINDS: tuple[str, ...] = (
    submission_changes.KIND,
    submission_changes.RESTART_KIND,
    submission_turn_change.KIND,
    submission_turn_change.CONFIG_KIND,
    submission_turn_change.RESUBMISSION_KIND,
    submission_turn_change.RESUBMISSION_CONFIG_KIND,
    submission_turn_change.SWAP_KIND,
    submission_changes.ALL_CANCELLED_KIND,
    submission_changes.CLOSE_KIND,
    resubmission_changes.KIND,
    REPLACE_CHANNEL_KIND,
    review_wait.KIND,
)

#: Those of `SUBMISSION_KINDS` that run on the lane of the channel their payload names.
_CHANNEL_LANE_KINDS: tuple[str, ...] = (
    submission_turn_change.KIND,
    submission_turn_change.CONFIG_KIND,
    submission_turn_change.RESUBMISSION_KIND,
    submission_turn_change.RESUBMISSION_CONFIG_KIND,
    submission_changes.CLOSE_KIND,
    resubmission_changes.KIND,
    review_wait.KIND,
)


async def _submission_in_hand(db_path: str, round_id: int, channel_id: int) -> bool:
    """Whether a change of a submission kind naming *round_id* or its *channel_id* is queued,
    running or stopped. One on a channel's own lane counts only where that channel is
    *channel_id*, the one the round's row names."""
    elsewhere = [kind for kind in SUBMISSION_KINDS if kind not in _CHANNEL_LANE_KINDS]
    if any(
        payload.get("round_id") == round_id or payload.get("channel_id") == channel_id
        for payload in await unfinished(db_path, elsewhere)
    ):
        return True
    return any(
        payload.get("channel_id") == channel_id
        for payload in await unfinished(db_path, _CHANNEL_LANE_KINDS)
    )


async def _replacement_in_hand(db_path: str, round_id: int, channel_id: int) -> bool:
    """Whether the replacement of *channel_id*, the deleted channel of *round_id*, is queued,
    running or stopped."""
    return any(
        payload.get("round_id") == round_id and payload.get("channel_id") == channel_id
        for payload in await unfinished(db_path, (REPLACE_CHANNEL_KIND,))
    )

__all__ = ["recover_review"]

async def recover_review(
    bot: LeagueBot,
    row: OpenChannelRow,
    guild: discord.Guild | None,
    *,
    queue: ChangeQueue,
) -> bool:
    """Put round ``row["round_id"]``'s review back, or leave it to the queue; give ``False`` where
    the round is no review but a first paste cut short. A failure is raised, not swallowed.

    *queue* is the change queue the review is put back through, handed by whoever calls the
    recovery and never looked up on the bot [ARC-LAY-036].

    *row* is the round's open submission channel row with its round's ``status``, ``division_id``,
    ``round_number`` and the division's ``division_name``. *guild* is the league's server, or
    ``None`` where it is not in the cache (or unavailable, which is read the same), in which case a round that is a review is left as it is
    for the next restart to find.
    """
    round_id = int(row["round_id"])
    channel_id = int(row["channel_id"])
    # A server Discord has marked unavailable is cached with no channels, so it is read as one
    # missing from the cache.
    if guild is not None and guild.unavailable is True:
        guild = None
    # Gone is absence from the server; a channel that stands and cannot be posted in is not
    # gone, and a server missing from the cache says nothing either way.
    if (
        guild is not None and channel_gone(guild, channel_id)
        and row["status"] not in (RoundStatus.FINAL.value, RoundStatus.CANCELLED.value)
    ):
        if not await _replacement_in_hand(bot.db_path, round_id, channel_id):
            await ask_channel_replacement(queue, bot.db_path, round_id, channel_id)
            log.info("Recovery: asked the queue to replace round %s's deleted channel", round_id)
        return True
    if await round_in_hand(bot.db_path, round_id, channel_id=channel_id) or await _submission_in_hand(
        bot.db_path, round_id, channel_id
    ):
        log.info("Recovery: round %s's review is in hand on the queue, left to it", round_id)
        return True
    stage = await _stage(bot.db_path, row)
    if stage is None:
        return False
    await _put_back(bot, row, guild, stage, queue)
    return True


async def _stage(db_path: str, row: OpenChannelRow) -> str | None:
    """The stage a round with no change in hand was left at: ``"final"``, ``"cancelled"``,
    ``"appeals"``, ``"report"``, ``"waiting"`` or ``"opening"``, or ``None`` where it is a first
    paste cut short.

    A round that ended cancelled is told before its review flag is read: a resubmission leaves the
    flag at 1, and the round is no review but one whose channel is left to close."""
    status = row["status"] or ""
    if status == RoundStatus.FINAL.value:
        return "final"
    if status == RoundStatus.CANCELLED.value:
        return "cancelled"
    if row["in_penalty_review"]:
        return "appeals" if status == RoundStatus.AWAITING_APPEAL_VERDICTS.value else "report"
    round_id = int(row["round_id"])
    async with get_connection(db_path) as db:
        if await review_wait.review_waits_on(db, round_id):
            return "waiting"
    if any(
        payload.get("round_id") == round_id
        for payload in await ever_asked(db_path, [review_open_change.KIND, review_wait.KIND])
    ):
        return "opening"
    return None


async def _restart_payload(bot: LeagueBot, row: OpenChannelRow, round_label: str) -> dict[str, Any]:
    """What the review's opening needs to end a resubmission a restart cut short: the round, the
    announcement whose Cancel button comes down, and who started it (named now, as a save may
    not wait on Discord) with the round's name, for the lapse line."""
    return {
        "round_id": int(row["round_id"]), "channel_id": int(row["channel_id"]),
        "label": "Provisional Results", "returning": "restart",
        "while_resubmitting": True,
        "round_number": int(row["round_number"]), "division_name": row["division_name"],
        "cancel_message_id": row["resubmit_prompt_message_id"],
        "started_by_named": await name_of_member(bot, row["resubmit_started_by"]),
        "round_label": round_label,
    }


async def _put_back(
    bot: LeagueBot,
    row: OpenChannelRow,
    guild: discord.Guild | None,
    stage: str,
    queue: ChangeQueue,
) -> None:
    round_id = int(row["round_id"])
    channel_id = int(row["channel_id"])
    resubmitting = bool(row["resubmitting"])
    round_label = f"round {row['round_number']} ({row['division_name']})"

    if guild is None:
        log.warning(
            "Recovery: the league's server is not in the cache, cannot restore the review of "
            "round %s", round_id,
        )
        return
    if stage == "cancelled":
        # Its sessions stand and its notes were posted: only the channel is left, whether it
        # stands or has been deleted since (the closing then completes at once).
        await queue.ask(
            submission_changes.CLOSE_KIND,
            {"round_id": round_id, "channel_id": channel_id, "round_number": int(row["round_number"]),
             "restart": True},
            origin=_BOT, what=f"closing the submission channel of {round_label}",
        )
        log.info("Recovery: asked the queue to close the channel of round %s, ended cancelled", round_id)
        return
    # Only a final round reaches here with its channel gone, any other having had it replaced, and
    # a final round is given no new one [RES-RST-011].
    if channel_gone(guild, channel_id):
        log.warning(
            "Recovery: channel %s of round %s is gone, and a final round is given no new one",
            channel_id, round_id,
        )
        return

    if stage == "waiting":
        if row["waiting_message_id"] is None:
            wait = review_wait.wait_request(
                round_id, channel_id, round_number=int(row["round_number"]),
                division_name=row["division_name"],
            )
            await queue.ask(wait.kind, wait.payload, origin=_BOT, what=wait.what)
        log.info("Recovery: round %s still waits for earlier rounds", round_id)
        return
    if stage == "final":
        await queue.ask(
            review_open_change.CLOSE_STALE_KIND,
            {
                "round_id": round_id, "round_number": int(row["round_number"]),
                "division_name": row["division_name"],
            },
            origin=_BOT, what=f"closing the stale review of {round_label}",
        )
    elif stage == "appeals":
        payload: dict[str, Any] = {
            "round_id": round_id, "division_id": int(row["division_id"]),
            "round_number": int(row["round_number"]), "division_name": row["division_name"],
        }
        if row["appeals_prompt_message_id"] is not None:
            payload["old_prompt_id"] = int(row["appeals_prompt_message_id"])
            _name_every_part(payload, row, "appeals_prompt_message_ids", "old_prompt_ids")
        await queue.ask(
            review_open_change.APPEALS_OPEN_KIND, payload, origin=_BOT,
            what=f"posting the appeals review of {round_label} again",
        )
    else:
        payload = {
            "round_id": round_id, "label": "Provisional Results",
            "publish": not row["results_posted"],
            "round_number": int(row["round_number"]), "division_name": row["division_name"],
        }
        if resubmitting:
            # The collection lived in memory and is gone: the opening ends the resubmission in
            # its own jobs, the earlier results standing.
            payload.update(await _restart_payload(bot, row, round_label))
        if row["prompt_message_id"] is not None:
            payload["old_prompt_id"] = int(row["prompt_message_id"])
            _name_every_part(payload, row, "prompt_message_ids", "old_prompt_ids")
        if row["approval_message_id"] is not None:
            # The approval message speaks for what was staged before the restart, which is lost:
            # it goes with the old prompt, once the new one stands.
            payload["old_approval_id"] = int(row["approval_message_id"])
            _name_every_part(payload, row, "approval_message_ids", "old_approval_ids")
        await queue.ask(
            review_open_change.KIND, payload, origin=_BOT,
            what=f"opening the penalty review of {round_label} again",
        )
    log.info("Recovery: asked the queue to put back the %s of round %s", stage, round_id)
