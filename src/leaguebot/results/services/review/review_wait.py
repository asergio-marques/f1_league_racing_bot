"""A round's initial results wait until every earlier round of its division is final (#1043).

A round **waits** where its submission is open with no review, every session of it is in, one of
them with results, and an earlier round of its division is neither final nor cancelled
[RES-SUB-048]. It keeps its sessions, its status stays that of a round awaiting its results, and
its submission channel says which rounds it waits for [RES-SUB-049].

`results.review.wait` posts that message, as the bot, on the round's own lane:

1. **`post_waiting`**, naming the rounds waited for as it runs, the message's id and those rounds
   saved on the round's submission row with the post's mark.
2. **`delete_message`**, planned by it where the row named an earlier message, so that the old one
   goes once its replacement stands [ARC-CHG-020].
3. **`clear_mark`**, where the request carries a ``mark``: a last paste's opening that found the
   round waiting hands its ⏳ over, so that a refusal to take it off stops the round's lane alone
   [COR-QUE-023]. Such a request is due while the channel stands, whether or not the round still
   waits, as nothing else would take the ⏳ off; its post says nothing that is already said.

Whether the round still waits is judged in the check and again as the post runs, never in a
`still_due`, which the queue asks before a post's record: a message posted as the wait ends is
still recorded, for the review's opening to take down.

**The review's opening takes the message down** (`take_down_waiting_step`), in a job after its
prompt that reads the row as it runs, so that a message recorded after the opening's save is
found too.

`wait_follow_ons_on` is what an ending of a round asks on its save's connection: the review of the
round now free, and the message of each round whose message no longer names what it waits for.
Results' own endings call it, and results signs it up to core's `division_rounds_changed`, for a
round cancelled or renumbered.

**A waiting round is not amended** (`amendment_judged`) [COR-AMD-013]. It still awaits its results
by status, which core would allow, so results answers core's `amendment_judged` for it.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import aiosqlite

from leaguebot.core.models.amendment import AmendmentPart
from leaguebot.core.models.round import ROUND_CANCELLABLE, ROUND_TERMINAL, Round
from leaguebot.core.services.rounds.amendment_rules_service import status_refusal
from leaguebot.core.services.seasons import season_service
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    FollowOn,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue import typed_turns
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.services.queue.queue_records import unfinished_on
from leaguebot.framework.utils.channels import channel_gone
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.results.services.review import review_posting
from leaguebot.results.services.submission import result_submission_service as submissions
from leaguebot.results.services.submission.submission_steps import (
    REPLACE_CHANNEL_KIND,
    REVIEW_OPEN_KIND,
    post_step,
)
from leaguebot.results.stores import submission_store

__all__ = [
    "KIND", "TAKE_DOWN_WAITING", "amendment_judged", "named_rounds", "review_wait_change",
    "review_waits_on", "rounds_waited_for_on", "take_down_waiting_step", "wait_follow_ons_on",
    "wait_request",
]

KIND = "results.review.wait"
TAKE_DOWN_WAITING = "take_down_waiting"
_POST_WAITING = "post_waiting"


async def rounds_waited_for_on(db: aiosqlite.Connection, round_id: int) -> list[int]:
    """The numbers of every earlier round of *round_id*'s division that is neither final nor
    cancelled, in order, read on *db*; empty where there is none [RES-SUB-048]."""
    facts = await season_service.round_facts_on(db, round_id)
    if facts is None:
        return []
    states = await season_service.division_round_states_on(db, facts.division_id)
    return [
        number for number, status in states.values()
        if number < facts.round_number and status not in ROUND_TERMINAL
    ]


async def _submission_row(db: aiosqlite.Connection, round_id: int) -> aiosqlite.Row | None:
    return await (
        await db.execute(
            "SELECT channel_id, closed, in_penalty_review, waiting_message_id, waiting_for "
            "FROM round_submission_channels WHERE round_id = ?",
            (round_id,),
        )
    ).fetchone()


async def _in_with_no_review_on(db: aiosqlite.Connection, round_id: int) -> bool:
    """Whether *round_id*'s submission is open with no review, every session in and one of them
    with results: a round whose review is owed, now or once it stops waiting."""
    row = await _submission_row(db, round_id)
    if row is None or row["closed"] or row["in_penalty_review"]:
        return False
    if await submissions.expected_session_on(db, round_id) is not None:
        return False
    found = await (
        await db.execute(
            "SELECT 1 FROM session_results WHERE round_id = ? AND status = 'ACTIVE' LIMIT 1",
            (round_id,),
        )
    ).fetchone()
    return found is not None


async def review_waits_on(db: aiosqlite.Connection, round_id: int) -> bool:
    """Whether *round_id* waits for an earlier round, read on *db* (see the module)."""
    return await _in_with_no_review_on(db, round_id) and bool(
        await rounds_waited_for_on(db, round_id)
    )


async def amendment_judged(
    db: aiosqlite.Connection | None,
    rnd: Round,
    _changes: Mapping[str, Any],
    *,
    db_path: str,
    **_context: Any,
) -> AmendmentPart | None:
    """Results' part of judging an amendment of *rnd*: a round whose every session is in is
    refused, in the words core uses of a round whose results are in [COR-AMD-013]. Subscribed to
    core's `amendment_judged`.

    Only while its status is one core would still allow (`ROUND_CANCELLABLE`), so that core's own
    refusal is not said twice. Read on *db*, the connection of the save that judges it again, or,
    asked outside a save, on one opened on *db_path*.
    """
    if rnd.status not in ROUND_CANCELLABLE:
        return None
    if db is None:
        async with get_connection(db_path) as own:
            expected = await submissions.expected_session_on(own, rnd.id)
    else:
        expected = await submissions.expected_session_on(db, rnd.id)
    if expected is not None:
        return None
    return AmendmentPart(refusals=(status_refusal(rnd.status),))


def _as_kept(numbers: list[int]) -> str:
    """The rounds a message names, as the submission row keeps them."""
    return ",".join(str(number) for number in numbers)


def named_rounds(numbers: list[int]) -> str:
    """The rounds *numbers* names, in words: "round 2", "rounds 2 and 3"."""
    named = [str(number) for number in numbers]
    if len(named) == 1:
        return f"round {named[0]}"
    return f"rounds {', '.join(named[:-1])} and {named[-1]}"


def _message(numbers: list[int]) -> str:
    return (
        "⏳ Every session of this round is in, but its initial results cannot be posted yet: "
        f"they wait for **{named_rounds(numbers)}** to be final or cancelled. The bot then posts "
        "them and opens the penalty review by itself."
    )


def wait_request(
    round_id: int, channel_id: int, *, round_number: int, division_name: str,
    mark: Mapping[str, int] | None = None,
) -> FollowOn:
    """The request to say in *channel_id*, *round_id*'s submission channel, which rounds it waits
    for: its payload and what the queue calls it. *mark* names a typed message there whose ⏳ the
    change takes off."""
    payload: dict[str, Any] = {
        "round_id": round_id, "channel_id": channel_id,
        "round_number": round_number, "division_name": division_name,
    }
    if mark is not None:
        payload["mark"] = dict(mark)
    return FollowOn(
        KIND,
        payload,
        f"saying that round {round_number} ({division_name}) waits for earlier rounds",
    )


def _opening_request(round_id: int, *, round_number: int, division_name: str) -> FollowOn:
    """The request for the review of a round that waited. ``waited`` has the opening take its
    message down, one not yet recorded included."""
    return FollowOn(
        REVIEW_OPEN_KIND,
        {
            "round_id": round_id, "round_number": round_number, "division_name": division_name,
            "label": "Provisional Results", "publish": True, "waited": True,
        },
        f"the penalty review of round {round_number}",
    )


async def wait_follow_ons_on(
    db: aiosqlite.Connection, division_id: int
) -> tuple[FollowOn, ...]:
    """What *division_id*'s waiting rounds are now owed, read on *db*, the connection of the save
    that changed where one of its rounds stands: the review of the first round that waits for
    nothing any more [RES-SUB-050, RES-SUB-051], and, for each round still waiting whose message
    does not name exactly the rounds it now waits for, the message again [RES-SUB-049].

    Only the review is withheld from a round whose review's opening, or whose channel's
    replacement, is already in hand. A round still waiting is asked its message all the same.
    """
    in_hand = {
        payload.get("round_id")
        for payload in await unfinished_on(db, (REVIEW_OPEN_KIND, REPLACE_CHANNEL_KIND))
    }
    follow_ons: list[FollowOn] = []
    states = await season_service.division_round_states_on(db, division_id)
    for round_id, (number, _status) in states.items():
        if not await _in_with_no_review_on(db, round_id):
            continue
        waited = await rounds_waited_for_on(db, round_id)
        facts = await season_service.round_facts_on(db, round_id)
        row = await _submission_row(db, round_id)
        if facts is None or row is None:
            continue
        if not waited:
            if round_id not in in_hand:
                follow_ons.append(_opening_request(
                    round_id, round_number=number, division_name=facts.division_name
                ))
        elif row["waiting_for"] != _as_kept(waited):
            follow_ons.append(wait_request(
                round_id, int(row["channel_id"]),
                round_number=number, division_name=facts.division_name,
            ))
    return tuple(follow_ons)


async def _check(ctx: CheckContext) -> Verdict:
    round_id = int(ctx.payload["round_id"])
    async with get_connection(ctx.db_path) as db:
        row = await _submission_row(db, round_id)
        if row is None or row["closed"] or int(row["channel_id"]) != int(ctx.payload["channel_id"]):
            return Verdict.not_due("The round's submission channel is closed.")
        if ctx.payload.get("mark"):
            return Verdict.go()
        if not await review_waits_on(db, round_id):
            return Verdict.not_due("The round no longer waits.")
        if row["waiting_message_id"] is not None and row["waiting_for"] == _as_kept(
            await rounds_waited_for_on(db, round_id)
        ):
            return Verdict.not_due("The channel already says which rounds it waits for.")
    return Verdict.go()


async def _conversation_open(db: aiosqlite.Connection, payload: dict[str, object]) -> bool:
    found = await (
        await db.execute(
            "SELECT 1 FROM round_submission_channels WHERE round_id = ? AND channel_id = ? "
            "AND closed = 0",
            (payload["round_id"], payload["channel_id"]),
        )
    ).fetchone()
    return found is not None


async def _record_waiting(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    message_id = result.result.get("message_id")
    if message_id is None:
        return
    await submission_store.record_waiting_message(
        db, int(ctx.payload["round_id"]), int(message_id), str(result.result["waiting_for"])
    )


def _post_waiting_step() -> Step:
    """The job that says in the submission channel which rounds the round waits for. It posts
    nothing where the channel is gone, the round no longer waits, or the channel's message already
    names them."""
    post = post_step(_POST_WAITING)

    async def run(ctx: StepContext) -> StepResult:
        round_id = int(ctx.payload["round_id"])
        channel_id = int(ctx.payload["channel_id"])
        guild = await league_guild(ctx.bot)
        if guild is not None and channel_gone(guild, channel_id):
            return StepResult(result={"gone": True})
        async with get_connection(ctx.db_path) as db:
            row = await _submission_row(db, round_id)
            waited = (
                await rounds_waited_for_on(db, round_id)
                if await review_waits_on(db, round_id) else []
            )
        said = (
            row is not None and row["waiting_message_id"] is not None
            and row["waiting_for"] == _as_kept(waited)
        )
        if row is None or not waited or said:
            await standing_posts.remove_kept(ctx.bot, ctx.kept)
            return StepResult(result={"posted": False})
        posted = await post.run(replace(
            ctx, step_payload={"channel_id": channel_id, "text": _message(waited)}
        ))
        replaced: tuple[PlannedStep, ...] = ()
        if row["waiting_message_id"] is not None:
            replaced = review_posting._deletes(
                channel_id, [int(row["waiting_message_id"])],
                "message saying the round waits", kind="owned",
            )
        return StepResult(
            result={**posted.result, "waiting_for": _as_kept(waited)}, then=replaced
        )

    async def describe(ctx: StepContext) -> str:
        return f"saying in <#{ctx.payload['channel_id']}> that the round waits"

    return Step(_POST_WAITING, StepKind.ACT, run, describe=describe, record=_record_waiting)


async def _forget_waiting(
    db: aiosqlite.Connection, ctx: StepContext, _result: StepResult
) -> None:
    await submission_store.forget_waiting_message(db, int(ctx.step_payload["round_id"]))


def take_down_waiting_step() -> Step:
    """The job that deletes the message saying that a round waits, and forgets it. The payload is
    ``round_id`` and ``channel_id``; the message is the one the round's row names as the job
    runs, and one already gone, or none, completes it."""
    delete = review_posting.delete_message_step()

    async def run(ctx: StepContext) -> StepResult:
        async with get_connection(ctx.db_path) as db:
            row = await _submission_row(db, int(ctx.step_payload["round_id"]))
        if row is None or row["waiting_message_id"] is None:
            return StepResult()
        return await delete.run(replace(ctx, step_payload={
            "channel_id": int(row["channel_id"]), "message_id": int(row["waiting_message_id"]),
            "what": "message saying the round waits", "kind": "owned",
        }))

    async def describe(ctx: StepContext) -> str:
        return (
            "taking down the message saying that the round waits in "
            f"<#{ctx.step_payload['channel_id']}>"
        )

    return Step(
        TAKE_DOWN_WAITING, StepKind.DELETE, run, describe=describe, record=_forget_waiting,
    )


def review_wait_change() -> ChangeType:
    """The change that says in a round's submission channel that its initial results cannot be
    posted yet; see the module. The payload is ``round_id``, ``channel_id``, ``round_number``,
    ``division_name`` and, where a last paste's ⏳ is to be taken off, ``mark``."""

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        clear = (
            (PlannedStep(typed_turns.CLEAR_MARK, dict(payload["mark"])),)
            if payload.get("mark") else ()
        )
        return (PlannedStep(_POST_WAITING), *clear)

    return ChangeType(
        kind=KIND,
        opening=(),
        plan=plan,
        steps={
            _POST_WAITING: _post_waiting_step(),
            review_posting.DELETE_MESSAGE: review_posting.delete_message_step(),
            typed_turns.CLEAR_MARK: typed_turns.clear_mark_step(),
        },
        check=_check,
        key=lambda payload: f"{KIND}:{payload['round_id']}",
        doing=lambda payload: (
            f"Saying that round {payload['round_number']} ({payload['division_name']}) waits "
            "for earlier rounds"
        ),
        outcome=outcome,
        lane=lambda payload: f"channel:{int(payload['channel_id'])}",
        conversation_open=_conversation_open,
        writes=("round_submission_channels",),
    )
