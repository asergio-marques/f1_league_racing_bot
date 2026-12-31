"""Staging a penalty review, and its approval message, on the round's lane (#439, slice 6b,
C54–C56).

A round's penalty review runs in its submission channel, a conversation with a lane of its own
(`channel:<id>`). What a league manager stages there — a penalty, a pardon, an appeal correction,
a removal, Make Changes — is a change of its own, `results.review.stage`, asked with the
press or the form: the press is acknowledged privately at once, and when its turn comes the item
is applied to the review held in memory (as today, decision 21), any approval message standing is
withdrawn by a job, and the prompt is redrawn by another. No Penalties / Confirm asks
`results.review.confirm`, whose job posts the approval message and saves its id on the
submission's row, where a later staging reads it to withdraw it.

The refusals judged at the press (the review moved on, a driver not in the results) are
unchanged and are pinned where they were. These tests pin what the queue now does: nothing is
staged or redrawn until the change runs; a staging against a prompt since replaced is not due; a
refused redraw or approval message stops only the round's lane; a staging pressed while that lane
is stopped waits, and one pressed while the league is stopped is shown at once.

The league is `review_league`'s: round 3 of Pro in its report stage, its prompt 8900 and an approval
message 8901 standing in submission channel 702, Liam (101) and Marco (102) in its Feature Race.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection
from leaguebot.results.models.points_config import SessionType
from tests.support.change_queue import (
    acknowledgement,
    http_error,
    member_interaction,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    tier_member,
    updated_reply,
)
from tests.support.review_league import (
    attendance_after_review_of,
    AMEND_CHANNEL,
    APPROVAL,
    DIVISION_ID,
    LIAM,
    LIAM_PROFILE,
    MARCO,
    MARCO_PROFILE,
    PROMPT,
    ROUND_ID,
    SUBMISSION_CHANNEL,
    ReviewLeague,
    block_queue,
    changes_of,
    one,
    pardon,
    penalty,
    review_league,
    WarningAttendance,
)
from tests.support.mentions import NOBODY, notified


KIND = "results.review.stage"
CONFIRM_KIND = "results.review.confirm"
LANE = f"channel:{SUBMISSION_CHANNEL}"
APPEALS_PROMPT = 8902
#: The earlier part of a prompt and of an appeals prompt each posted in two, the part carrying the
#: buttons being `PROMPT` and `APPEALS_PROMPT` (#722).
EARLIER_PROMPT_PART, EARLIER_APPEALS_PART = 8890, 8892

#: The earlier part of an approval question posted in two, the part carrying the buttons being
#: `APPROVAL` (#722).
EARLIER_APPROVAL_PART = 8891


def _state(league: ReviewLeague, *, staged: Any = (), approval: int | None = None,
           appeals: bool = False) -> Any:
    """Round 3's review as it is held in memory, its prompt the one the channel records."""
    from leaguebot.results.services.review.review_state import PenaltyReviewState

    return PenaltyReviewState(
        round_id=ROUND_ID, division_id=DIVISION_ID, submission_channel_id=SUBMISSION_CHANNEL,
        session_types_present=[SessionType.FEATURE_RACE], db_path=league.db_path,
        bot=league.bot,
        queue=league.bot.change_queue, server_config=league.bot.config_service.get_server_config, router=league.bot.output_router, attendance=attendance_after_review_of(league.db_path), staged=list(staged), prompt_message_id=PROMPT,
        appeals_prompt_message_id=APPEALS_PROMPT if appeals else None,
        approval_message_id=approval, round_number=3, division_name="Pro",
    )


def _alex(league: ReviewLeague, *, message: int | None = None) -> Any:
    """A press by the league manager Alex, in round 3's submission channel."""
    interaction = member_interaction(
        league.bot, user=tier_member("manager", display_name="Alex", name="Alex#0001"),
    )
    interaction.channel_id = SUBMISSION_CHANNEL
    if message is not None:
        interaction.message.id = message
    return interaction


async def _add_penalty(state: Any, interaction: Any, *, driver: int = LIAM,
                       appeals: bool = False, seconds: int = 5) -> None:
    """Alex fills in Add Penalty (or Add Correction), choosing the race and *driver* from its
    lists: +5s, or *seconds*, and submits it."""
    from leaguebot.results.services.review.penalty_review_views import AddPenaltyModal
    from leaguebot.results.services.review.review_driver_choices import DriverChoice

    drivers = [DriverChoice(
        user_id=driver, label=str(driver), account_name=None, accounts=frozenset({driver}),
    )]
    modal = AddPenaltyModal(state, drivers, use_appeals_staging=appeals)
    modal.session_input._values = [SessionType.FEATURE_RACE.value]
    modal.driver_input._values = [str(driver)]
    modal.penalty_input._value = f"{seconds:+d}s"
    modal.description_input._value = "Corner cutting"
    modal.justification_input._value = "Turn 4, lap 12"
    await modal.on_submit(interaction)


async def _press(view: Any, label: str, interaction: Any) -> None:
    [button] = [item for item in view.children if getattr(item, "label", None) == label]
    await button.callback(interaction)


def _labels(league: ReviewLeague, message_id: int) -> list[str]:
    """The labels of the buttons on *message_id* as it now stands in the submission channel."""
    view = league.channel(SUBMISSION_CHANNEL).messages[message_id].view
    return [] if view is None else [getattr(item, "label", "") for item in view.children]


def _edited(league: ReviewLeague, message_id: int) -> bool:
    return ("edit", SUBMISSION_CHANNEL, message_id) in league.events


def _refuse_edits_of(league: ReviewLeague, message_id: int) -> Any:
    """Discord refuses every edit of *message_id* until the returned undo is called."""
    message = league.channel(SUBMISSION_CHANNEL).messages[message_id]
    working = message.edit
    message.edit = AsyncMock(side_effect=http_error(status=403, text="Missing Access"))

    def undo() -> None:
        message.edit = working

    return undo


#: Attendance's warning of forty drivers approving would move to Reserve (#722), long enough to
#: carry a prompt or an approval question past one message.
WARNED_OF_FORTY = [
    "**Attendance limits reached on approval (40):**",
    *(
        f"- <@{uid}> (Test Driver {uid} of the Long Display Names) — 7 points, limit 6: "
        "approving moves them to Reserve."
        for uid in range(5001, 5041)
    ),
]


def _refuses_the_buttons_once(view: str) -> Any:
    """A `fail_when` refusing the first post that carries a view of the class named *view*, and no
    other: Discord takes a message's earlier parts and refuses the last, once."""
    refused: list[bool] = []

    def _refuse(_content: Any, kwargs: dict[str, Any]) -> bool:
        if type(kwargs.get("view")).__name__ == view and not refused:
            refused.append(True)
            return True
        return False

    return _refuse


def _lane(change: dict[str, Any]) -> str:
    return change.get("lane") or "league"


async def _approval_row(db_path: str) -> Any:
    return await one(
        db_path, "SELECT approval_message_id FROM round_submission_channels WHERE round_id = ?",
        ROUND_ID,
    )


async def _prompt_row(db_path: str) -> tuple[int | None, list[int]]:
    """The prompt's part carrying the buttons and every part, in the order posted, as round 3's
    submission row names them (#722); no list kept reads as none."""
    buttons = await one(
        db_path, "SELECT prompt_message_id FROM round_submission_channels WHERE round_id = ?",
        ROUND_ID,
    )
    parts = await one(
        db_path, "SELECT prompt_message_ids FROM round_submission_channels WHERE round_id = ?",
        ROUND_ID,
    )
    return buttons, json.loads(parts or "[]")


async def _in_two_parts(league: ReviewLeague, state: Any, *, appeals: bool = False) -> None:
    """Round 3's prompt (or appeals prompt) stands in two parts (#722): an earlier part, and the
    one carrying the buttons that the channel's row and *state* already name. The row and *state*
    keep both ids, in the order posted."""
    column = "appeals_prompt_message_ids" if appeals else "prompt_message_ids"
    parts = [EARLIER_APPEALS_PART, APPEALS_PROMPT] if appeals else [EARLIER_PROMPT_PART, PROMPT]
    league.channel(SUBMISSION_CHANNEL).seed(parts[0], "review, part 1")
    async with get_connection(league.db_path) as db:
        await db.execute(f"UPDATE round_submission_channels SET {column} = ?",
                         (json.dumps(parts),))
        await db.commit()
    setattr(state, column, list(parts))


async def _redrawn_whole(league: ReviewLeague, *, appeals: bool = False) -> list[int]:
    """The parts the channel's row now names for round 3's prompt (or appeals prompt), having
    checked that the redrawn prompt, short enough for one message, stands as one, the first of
    the two it stood in, edited by the redraw with nothing posted, that the buttons' id is it, and
    that the other is not left standing beside it. Returns the parts."""
    column = "appeals_prompt_message_ids" if appeals else "prompt_message_ids"
    old = [EARLIER_APPEALS_PART, APPEALS_PROMPT] if appeals else [EARLIER_PROMPT_PART, PROMPT]
    async with get_connection(league.db_path) as db:
        row = await (await db.execute(
            f"SELECT {column} AS parts, {column[:-1]} AS buttons FROM round_submission_channels "
            "WHERE round_id = ?",
            (ROUND_ID,),
        )).fetchone()
    parts = json.loads(row["parts"])
    standing = league.channel(SUBMISSION_CHANNEL).messages
    assert parts == old[:1] and parts[0] in standing
    assert ("edit", SUBMISSION_CHANNEL, parts[0]) in league.events
    assert league.sent_to(SUBMISSION_CHANNEL) == []
    assert row["buttons"] == parts[-1]
    assert [part for part in old if part in standing and part not in parts] == []
    return parts


@pytest.mark.parametrize("split", [
    pytest.param(False, id="one-message"),
    pytest.param(True, id="two-parts"),
])
async def test_a_penalty_added_is_staged_and_the_prompt_redrawn_when_its_turn_comes(
    tmp_path, split,
):
    """Alex adds a five-second penalty for Liam in round 3's review. He is answered at once that
    it is under way, and nothing is redrawn yet; the staging is a change on round 3's lane. When
    the queue runs it, the prompt is redrawn with the penalty's Remove button, notifying nobody,
    and his answer is updated with what was staged. Where the prompt stood in two parts (#722),
    the redrawn prompt, short enough for one, is written into the first of them, which takes the
    buttons and is the one part the row now names; nothing is posted. The second part, no longer
    needed, is taken down by a job of its own."""
    league = await review_league(tmp_path)
    state = _state(league)
    if split:
        await _in_two_parts(league, state)
    interaction = _alex(league)

    await _add_penalty(state, interaction)

    assert acknowledgement(interaction).startswith("⏳")
    assert not _edited(league, PROMPT)
    [change] = await changes_of(league.db_path, KIND)
    assert _lane(change) == LANE

    await run_queue(league.bot)

    [change] = await changes_of(league.db_path, KIND)
    assert change["state"] == "DONE"
    assert "Staged Penalty" in updated_reply(interaction)
    if split:
        parts = await _redrawn_whole(league)
        assert "Remove #1" in _labels(league, parts[-1])
        superseded = [json.loads(row["payload"]) for row in await step_rows(league.db_path)
                      if row["change_id"] == change["id"] and row["name"] == "delete_superseded"]
        assert [job["message_ids"] for job in superseded] == [[PROMPT]]
        return
    assert _edited(league, PROMPT)
    assert "Remove #1" in _labels(league, PROMPT)
    redraw = league.channel(SUBMISSION_CHANNEL).messages[PROMPT].edit.await_args
    assert notified(redraw.kwargs.get("allowed_mentions")) == NOBODY


@pytest.mark.parametrize("split", [
    pytest.param(False, id="one-message"),
    pytest.param(True, id="two-parts"),
])
async def test_a_staging_against_a_replaced_prompt_is_not_due(tmp_path, split):
    """Round 3's lane is stopped when Alex adds a penalty for Liam, so his staging waits. Before
    it runs, the review's prompt is replaced (as a restart puts the review back with a fresh
    prompt, 8950). When the stop clears, the staging is found no longer due: the old prompt is not
    redrawn and nothing is left stopped. Where the prompt stood in two parts (#722) and is replaced
    by a fresh one in two (8949, 8950), the staging is not due either, the parts with the buttons
    being told apart: no part of the old prompt is redrawn or taken down by it."""
    league = await review_league(tmp_path)
    state = _state(league)
    if split:
        await _in_two_parts(league, state)
    holder = await block_queue(league, lane=LANE)
    await _add_penalty(state, _alex(league))
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET prompt_message_id = 8950")
        if split:
            await db.execute("UPDATE round_submission_channels SET prompt_message_ids = ?",
                             (json.dumps([8949, 8950]),))
        await db.commit()

    holder["fail"] = False
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert not _edited(league, PROMPT)
    assert "Remove #1" not in _labels(league, PROMPT)
    [change] = await changes_of(league.db_path, KIND)
    assert change["state"] in ("DONE", "REFUSED")
    if split:
        assert not _edited(league, EARLIER_PROMPT_PART)
        assert EARLIER_PROMPT_PART in league.channel(SUBMISSION_CHANNEL).messages


async def test_a_refused_redraw_stops_the_queue_with_the_item_staged(tmp_path):
    """Discord refuses the edit of round 3's prompt when Alex's penalty for Liam is staged.
    Round 3's lane stops at the redraw; the league lane is not stopped. Retry redraws the prompt
    with the one penalty staged, not two."""
    league = await review_league(tmp_path)
    undo = _refuse_edits_of(league, PROMPT)

    await _add_penalty(_state(league), _alex(league))
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "redraw"
    assert await stopped_job(league.db_path, "league") is None

    undo()
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    labels = _labels(league, PROMPT)
    assert "Remove #1" in labels
    assert "Remove #2" not in labels


@pytest.mark.parametrize("undeletable", [
    pytest.param(False, id="taken down at once"),
    pytest.param(True, id="Discord will not delete it"),
])
async def test_a_redraw_refused_part_way_through_posting_leaves_the_old_prompt_standing(
    tmp_path, undeletable,
):
    """Round 3's prompt stands as one message (8900) when Alex adds a penalty for Liam, and
    attendance warns of forty drivers, so the redrawn prompt needs several messages (#722): the
    extra ones are posted first. Discord takes the earlier of them and refuses the last, which
    carries the buttons: round 3's lane stops at the redraw, and the prompt still stands as it was,
    its buttons on it and its row naming it alone. What was sent of the extra ones is taken down at
    once or, where Discord will not delete it, by the retry before it posts. Retried, the redraw
    edits the prompt where it stands and posts the extra messages: the prompt stands whole once,
    8900 its first part, its buttons on its last alone and the row naming every part."""
    league = await review_league(tmp_path)
    state = _state(league)
    state.attendance = WarningAttendance(league.db_path, WARNED_OF_FORTY)
    submission = league.channel(SUBMISSION_CHANNEL)
    others = set(submission.messages) - {PROMPT}
    submission.fail_when = _refuses_the_buttons_once("PenaltyReviewView")
    if undeletable:
        submission.message_delete_fails = http_error(text="Discord is down")

    await _add_penalty(state, _alex(league))
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "redraw"
    first_try = league.sent_to(SUBMISSION_CHANNEL)
    assert first_try, "the first try posted no extra message before its last was refused"
    assert set(submission.messages) - others == {PROMPT, *(first_try if undeletable else [])}
    assert not _edited(league, PROMPT)
    assert await _prompt_row(league.db_path) in ((PROMPT, []), (PROMPT, [PROMPT]))

    submission.message_delete_fails = None
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert [part for part in first_try if part in submission.messages] == []
    parts = sorted(set(submission.messages) - others)
    assert parts[0] == PROMPT and len(parts) > 1
    assert _edited(league, PROMPT)
    assert [submission.messages[part].view is not None for part in parts] == (
        [False] * (len(parts) - 1) + [True]
    )
    assert "Remove #1" in _labels(league, parts[-1])
    assert await _prompt_row(league.db_path) == (parts[-1], parts)


async def test_a_redraw_that_finds_the_prompt_deleted_and_cannot_take_down_its_extra_message_stops_the_queue(  # noqa: E501
    tmp_path,
):
    """Round 3's prompt stands as one message (8900), which somebody has deleted by hand, when Alex
    adds a penalty for Liam and attendance warns of forty drivers, so the redrawn prompt needs
    several messages. Discord takes the extra ones, answers "not found" for the prompt and will not
    delete the extra ones: round 3's lane stops at the redraw, the job keeping every extra message
    and the channel it stands in. Discord then answers again and Retry is pressed: those messages
    are deleted, no message of the prompt is left standing unrecorded and nothing is left stopped
    [COR-QUE-085]."""
    league = await review_league(tmp_path)
    state = _state(league)
    state.attendance = WarningAttendance(league.db_path, WARNED_OF_FORTY)
    submission = league.channel(SUBMISSION_CHANNEL)
    del submission.messages[PROMPT]
    others = set(submission.messages)
    submission.message_delete_fails = http_error(text="Discord is down")

    await _add_penalty(state, _alex(league))
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "redraw"
    extra = league.sent_to(SUBMISSION_CHANNEL)
    assert extra, "the redraw posted no extra message before it found the prompt gone"
    assert set(submission.messages) - others == set(extra)
    kept = stopped["result"]
    assert (kept["new"], kept["channel_id"]) == (extra, SUBMISSION_CHANNEL)

    submission.message_delete_fails = None
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert set(extra) <= set(league.deleted_in(SUBMISSION_CHANNEL))
    assert set(submission.messages) == others


@pytest.mark.parametrize("needs", [
    pytest.param("more", id="more messages"),
    pytest.param("as many", id="as many messages"),
    pytest.param("fewer", id="fewer messages"),
])
async def test_a_redraw_whose_record_failed_is_retried_leaving_the_standing_prompt_and_deleting_what_it_superseded(  # noqa: E501
    tmp_path, needs,
):
    """Alex adds a penalty for Liam in round 3's review. The prompt stands as one message (8900)
    and attendance warns of forty drivers, so the redrawn prompt needs more (#722); or it stands
    as one and still needs one; or it stands in two (8890 and 8900) and needs one. The redraw
    reaches Discord, but saving which messages the prompt now stands in fails once, as a fault of
    the database would, and round 3's lane stops at the redraw. Retried, the redraw keeps the
    prompt it drew, with no further copy posted: the message it first stood in is its first, its
    buttons are on its last alone and the row names every part. Only a message the prompt no
    longer needs is deleted: 8900 where it stood in two, none otherwise."""
    import dataclasses

    from leaguebot.results.services.review.review_stage_change import REDRAW

    league = await review_league(tmp_path)
    state = _state(league)
    if needs == "more":
        state.attendance = WarningAttendance(league.db_path, WARNED_OF_FORTY)
    if needs == "fewer":
        await _in_two_parts(league, state)
    first = EARLIER_PROMPT_PART if needs == "fewer" else PROMPT
    submission = league.channel(SUBMISSION_CHANNEL)
    standing = set(submission.messages)
    queue = league.bot.change_queue
    change_type = queue._type(KIND)
    redraw = change_type.steps[REDRAW]
    record = redraw.record
    assert record is not None
    failed: list[bool] = []

    async def _record_fails_once(db: Any, ctx: Any, result: Any) -> None:
        if not failed:
            failed.append(True)
            raise RuntimeError("disk I/O error")
        await record(db, ctx, result)

    queue.register(dataclasses.replace(change_type, steps={
        **change_type.steps, REDRAW: dataclasses.replace(redraw, record=_record_fails_once),
    }))

    await _add_penalty(state, _alex(league))
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "redraw"
    extra = sorted(set(submission.messages) - standing)
    assert bool(extra) is (needs == "more")
    assert league.deleted_in(SUBMISSION_CHANNEL) == []

    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    superseded = [PROMPT] if needs == "fewer" else []
    assert league.deleted_in(SUBMISSION_CHANNEL) == superseded
    assert set(submission.messages) == (standing | set(extra)) - set(superseded)
    parts = [first, *extra]
    assert [submission.messages[part].view is not None for part in parts] == (
        [False] * (len(parts) - 1) + [True]
    )
    assert "Remove #1" in _labels(league, parts[-1])
    assert await _prompt_row(league.db_path) == (parts[-1], parts)


async def test_a_staging_while_the_queue_is_stopped_is_kept_and_applied_when_it_clears(tmp_path):
    """Round 3's lane is stopped at another job when Alex adds a penalty for Liam. He is
    answered that it is under way and the prompt is left as it is; once the stop clears, the
    staging runs and the prompt is redrawn with the penalty."""
    league = await review_league(tmp_path)
    holder = await block_queue(league, lane=LANE)
    interaction = _alex(league)

    await _add_penalty(_state(league), interaction)
    await run_queue(league.bot)

    assert acknowledgement(interaction).startswith("⏳")
    assert not _edited(league, PROMPT)

    holder["fail"] = False
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert "Remove #1" in _labels(league, PROMPT)
    [change] = await changes_of(league.db_path, KIND)
    assert change["state"] == "DONE"


async def test_a_staging_is_shown_while_the_league_is_stopped(tmp_path):
    """The league lane is stopped at a job of its own when Alex adds a penalty for Liam. The
    staging runs on round 3's lane all the same: the prompt is redrawn with the penalty while the
    league stays stopped."""
    league = await review_league(tmp_path)
    await block_queue(league)

    await _add_penalty(_state(league), _alex(league))
    await run_queue(league.bot)

    [change] = await changes_of(league.db_path, KIND)
    assert _lane(change) == LANE
    assert change["state"] == "DONE"
    assert "Remove #1" in _labels(league, PROMPT)
    assert await stopped_job(league.db_path, "league") is not None
    assert await stopped_job(league.db_path, LANE) is None


@pytest.mark.parametrize("split, refused, appeals", [
    pytest.param(False, False, False, id="one-message"),
    pytest.param(True, False, False, id="two-parts"),
    pytest.param(True, True, False, id="two-parts-refused-and-discarded"),
    pytest.param(False, False, True, id="appeals-review"),
])
async def test_staging_withdraws_a_standing_approval_message_as_a_job(
    tmp_path, split, refused, appeals
):
    """Round 3's approval message 8901 stands, its id on the submission's row, when Alex adds a
    penalty for Liam. Nothing is deleted at the press; when the staging runs, a job of its own
    withdraws the approval message, before the prompt is redrawn, and the row no longer names it.
    Where the question was posted just now in two parts, the buttons on the second (#722), one
    `withdraw_approval` job carries both parts, the buttons last, deletes them in one bulk request
    in the bot-owned submission channel, and clears the row of both (#637). Where Discord refuses
    the bulk request and each part alike, the queue stops once at that one job; a league admin
    discards it, both parts still stand, the prompt is redrawn all the same, and the row is
    cleared of both all the same (#637).

    On the appeals review (#783), round 3 awaiting its appeal verdicts with its appeals prompt
    8902 standing, the approval question 8901 is No Changes / Confirm's: Alex adding a correction
    for Liam withdraws it alike, before the appeals prompt is redrawn, and the row no longer
    names it."""
    from tests.support.change_queue import discard_job
    from tests.support.review_league import NOW

    if appeals:
        league = await review_league(tmp_path, round_status="AWAITING_APPEAL_VERDICTS",
                                     appeals_prompt=APPEALS_PROMPT)
        league.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")
    else:
        league = await review_league(tmp_path)
    redrawn_prompt = APPEALS_PROMPT if appeals else PROMPT
    submission = league.channel(SUBMISSION_CHANNEL)
    parts = [APPROVAL]
    if split:
        del submission.messages[APPROVAL]
        parts = [submission.seed(EARLIER_APPROVAL_PART, "approve, part 1", at=NOW),
                 submission.seed(APPROVAL, "approve these penalties?", at=NOW)]
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET approval_message_id = ?, "
            "approval_message_ids = ? WHERE round_id = ?",
            (parts[-1], json.dumps(parts), ROUND_ID),
        )
        await db.commit()
    state = _state(league, approval=parts[-1], appeals=appeals)
    state.approval_message_ids = list(parts)

    await _add_penalty(state, _alex(league), appeals=appeals)

    assert [part for part in parts if part in submission.messages] == parts
    if refused:
        submission.bulk_fails = http_error(discord.Forbidden, status=403, text="Missing Access")
        for part in parts:
            submission.messages[part].delete = AsyncMock(
                side_effect=http_error(discord.Forbidden, status=403, text="Missing Access")
            )

    await run_queue(league.bot)

    if refused:
        job = await stopped_job(league.db_path, LANE)
        assert job is not None and job["name"] == "withdraw_approval", job
        await discard_job(league.bot, lane=LANE)
        assert await stopped_job(league.db_path, LANE) is None
        assert [part for part in parts if part in submission.messages] == parts
        assert ("edit", SUBMISSION_CHANNEL, PROMPT) in league.events
    else:
        assert [part for part in parts if part in submission.messages] == []
        redrawn = league.events.index(("edit", SUBMISSION_CHANNEL, redrawn_prompt))
        for part in parts:
            assert league.events.index(("delete", SUBMISSION_CHANNEL, part)) < redrawn
    [change] = await changes_of(league.db_path, KIND)
    withdrawals = [json.loads(row["payload"]) for row in await step_rows(league.db_path)
                   if row["change_id"] == change["id"] and row["name"] == "withdraw_approval"]
    assert len(withdrawals) == 1
    for column in ("approval_message_id", "approval_message_ids"):
        assert await one(
            league.db_path,
            f"SELECT {column} FROM round_submission_channels WHERE round_id = ?", ROUND_ID,
        ) is None, column
    if split:
        assert withdrawals[0]["message_ids"] == parts
        assert submission.bulk_calls == [parts]


@pytest.mark.parametrize("split", [
    pytest.param(False, id="one-message"),
    pytest.param(True, id="appeals-prompt-in-two-parts"),
])
async def test_a_pardon_and_an_appeal_correction_are_staged_alike(tmp_path, split):
    """Attendance is on and Marco (102) gave no answer to round 3's check-in. Alex stages a NO_RSVP
    pardon for him, choosing him and the pardon from the form's lists: it is a staging change on round 3's lane, and the prompt is redrawn with its
    Remove Pardon button when it runs. In a second league whose round 3 awaits its appeal
    verdicts, Alex adds a correction for Liam: it too is a staging change on the round's lane,
    and the appeals prompt is redrawn when it runs, notifying nobody. Where the appeals prompt
    stood in two parts (#722), the redrawn one is written into the first of them, which takes the
    buttons and is the one part the row now names; nothing is posted and the second is deleted."""
    from leaguebot.results.services.review.penalty_review_views import AddPardonModal

    league = await review_league(tmp_path, attendance=True)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status, seat_kind) VALUES (?, ?, ?, 'NO_RSVP', 'FULL_TIME')",
            (ROUND_ID, DIVISION_ID, MARCO_PROFILE),
        )
        await db.commit()
    from leaguebot.results.services.review.review_driver_choices import DriverChoice

    modal = AddPardonModal(
        _state(league), [DriverChoice(
            user_id=MARCO, label="Marco", account_name="marco", accounts=frozenset({MARCO}),
        )]
    )
    modal.driver_id_input._values = [str(MARCO)]
    modal.pardon_type_input._values = ["NO_RSVP"]
    modal.justification_input._value = "Told us in advance"

    await modal.on_submit(_alex(league))

    assert not _edited(league, PROMPT)
    [change] = await changes_of(league.db_path, KIND)
    assert _lane(change) == LANE
    await run_queue(league.bot)
    assert "Remove Pardon #1" in _labels(league, PROMPT)

    (tmp_path / "appeals").mkdir()
    appeals = await review_league(tmp_path / "appeals", round_status="AWAITING_APPEAL_VERDICTS",
                                  appeals_prompt=APPEALS_PROMPT)
    appeals.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")

    appeals_state = _state(appeals, appeals=True)
    if split:
        await _in_two_parts(appeals, appeals_state, appeals=True)

    await _add_penalty(appeals_state, _alex(appeals), appeals=True)

    assert not _edited(appeals, APPEALS_PROMPT)
    [change] = await changes_of(appeals.db_path, KIND)
    assert _lane(change) == LANE
    await run_queue(appeals.bot)
    if split:
        parts = await _redrawn_whole(appeals, appeals=True)
        assert "Remove #1" in _labels(appeals, parts[-1])
        return
    assert _edited(appeals, APPEALS_PROMPT)
    assert "Remove #1" in _labels(appeals, APPEALS_PROMPT)
    redraw = appeals.channel(SUBMISSION_CHANNEL).messages[APPEALS_PROMPT].edit.await_args
    assert notified(redraw.kwargs.get("allowed_mentions")) == NOBODY


@pytest.mark.parametrize("appeals", [
    pytest.param(False, id="penalty-review"),
    pytest.param(True, id="appeals-review"),
])
async def test_remove_and_make_changes_are_staged_and_redrawn_as_jobs(tmp_path, appeals):
    """Round 3's review holds penalties for Liam and Marco, its approval message 8901 standing.
    Alex presses Make Changes on the approval message, then Remove #2 on the prompt, then Remove
    #1, then No Penalties / Confirm with nothing left staged. Each of the first three is a staging
    change on round 3's lane, acknowledged at once, and changes nothing until it runs: Make Changes
    withdraws the approval message and redraws the prompt; Remove #2 leaves only Remove #1; Remove
    #1 leaves no Remove button. No Penalties / Confirm then posts the approval question again.

    On the appeals review (#783), round 3 awaiting its appeal verdicts with corrections for Liam
    and Marco staged and its appeals prompt 8902 standing, the approval question 8901 is No Changes
    / Confirm's, and the same presses do the same to the appeals prompt; nothing is approved, and
    the round still awaits its appeal verdicts."""
    from leaguebot.results.services.review.penalty_review_views import (
        ApprovalView,
        PenaltyReviewView,
    )

    if appeals:
        from leaguebot.results.services.review.appeals_review_views import (
            AppealsApprovalView,
            AppealsReviewView,
        )

        league = await review_league(tmp_path, round_status="AWAITING_APPEAL_VERDICTS",
                                     appeals_prompt=APPEALS_PROMPT)
        league.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")
        prompt, question = APPEALS_PROMPT, "AppealsApprovalView"
        confirm_label = "No Changes / Confirm"
        approval_view: Any = AppealsApprovalView
        review_view: Any = AppealsReviewView
    else:
        league = await review_league(tmp_path)
        prompt, question = PROMPT, "ApprovalView"
        confirm_label = "No Penalties / Confirm"
        approval_view, review_view = ApprovalView, PenaltyReviewView
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE round_submission_channels SET approval_message_id = ?",
                         (APPROVAL,))
        await db.commit()
    state = _state(league, approval=APPROVAL, appeals=appeals)
    (state.staged_appeals if appeals else state.staged).extend([penalty(LIAM), penalty(MARCO)])

    make_changes = _alex(league, message=APPROVAL)
    await _press(approval_view(state=state), "✏️ Make Changes", make_changes)
    assert acknowledgement(make_changes).startswith("⏳")
    assert APPROVAL in league.channel(SUBMISSION_CHANNEL).messages
    await run_queue(league.bot)
    assert APPROVAL not in league.channel(SUBMISSION_CHANNEL).messages
    assert {"Remove #1", "Remove #2"} <= set(_labels(league, prompt))

    remove = _alex(league, message=prompt)
    await _press(review_view(state=state), "Remove #2", remove)
    assert acknowledgement(remove).startswith("⏳")
    assert "Remove #2" in _labels(league, prompt)
    await run_queue(league.bot)
    labels = _labels(league, prompt)
    assert "Remove #1" in labels and "Remove #2" not in labels

    last = _alex(league, message=prompt)
    await _press(review_view(state=state), "Remove #1", last)
    assert acknowledgement(last).startswith("⏳")
    assert "Remove #1" in _labels(league, prompt)
    await run_queue(league.bot)
    assert not [label for label in _labels(league, prompt) if label.startswith("Remove")]

    await _press(review_view(state=state), confirm_label, _alex(league, message=prompt))
    await run_queue(league.bot)
    approvals = [
        mid for mid, message in league.channel(SUBMISSION_CHANNEL).messages.items()
        if type(message.view).__name__ == question
    ]
    assert len(approvals) == 1
    assert len(await changes_of(league.db_path, KIND)) == 3
    assert all(_lane(change) == LANE for change in await changes_of(league.db_path, KIND))
    if appeals:
        assert await changes_of(league.db_path, "results.appeals.approve") == []
        assert await one(
            league.db_path, "SELECT status FROM rounds WHERE id = ?", ROUND_ID,
        ) == "AWAITING_APPEAL_VERDICTS"


async def test_confirm_posts_the_approval_message_as_a_job_and_keeps_its_id(tmp_path):
    """Nothing is staged in round 3's review when Alex presses No Penalties / Confirm. He is
    answered at once and nothing is posted yet; the confirmation is a change on round 3's lane,
    whose job posts the approval message, notifying nobody, and saves its id on the submission's
    row."""
    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView

    league = await review_league(tmp_path)
    state = _state(league)
    interaction = _alex(league, message=PROMPT)
    before = set(league.channel(SUBMISSION_CHANNEL).messages)

    await _press(PenaltyReviewView(state), "No Penalties / Confirm", interaction)

    assert acknowledgement(interaction).startswith("⏳")
    assert set(league.channel(SUBMISSION_CHANNEL).messages) == before
    [change] = await changes_of(league.db_path, CONFIRM_KIND)
    assert _lane(change) == LANE

    await run_queue(league.bot)

    [posted] = set(league.channel(SUBMISSION_CHANNEL).messages) - before
    assert type(league.channel(SUBMISSION_CHANNEL).messages[posted].view).__name__ == (
        "ApprovalView"
    )
    [sent] = league.channel(SUBMISSION_CHANNEL).send.await_args_list
    assert notified(sent.kwargs.get("allowed_mentions")) == NOBODY
    assert await _approval_row(league.db_path) == posted


async def test_a_refused_approval_message_stops_the_queue(tmp_path):
    """Discord refuses the approval message Alex's No Penalties / Confirm posts in round 3's
    submission channel. Round 3's lane stops at that post, the league lane running on, and no id
    is saved; Retry posts it and saves its id."""
    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView

    league = await review_league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).fail_when = (
        lambda _content, kwargs: type(kwargs.get("view")).__name__ == "ApprovalView"
    )

    await _press(PenaltyReviewView(_state(league)), "No Penalties / Confirm",
                 _alex(league, message=PROMPT))
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "post_approval"
    assert await stopped_job(league.db_path, "league") is None
    assert await _approval_row(league.db_path) is None

    league.channel(SUBMISSION_CHANNEL).fail_when = None
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert await _approval_row(league.db_path) is not None


@pytest.mark.parametrize("undeletable", [
    pytest.param(False, id="taken down at once"),
    pytest.param(True, id="Discord will not delete them"),
])
async def test_a_refused_part_of_an_approval_question_is_taken_down_on_the_retry(
    tmp_path, undeletable,
):
    """Nothing is staged in round 3's review when Alex presses No Penalties / Confirm, and
    attendance warns of forty drivers, so the approval question needs several messages (#722).
    Discord takes the earlier parts and refuses the last, which carries the buttons: round 3's
    lane stops at the post with no id saved. The earlier parts are taken down at once or, where
    Discord will not delete them, by the retry before it posts. Retried, the job posts the whole
    question again, so one whole question stands, its buttons on its last part, whose id the row
    keeps with every part's."""
    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView

    league = await review_league(tmp_path)
    state = _state(league)
    state.attendance = WarningAttendance(league.db_path, WARNED_OF_FORTY)
    submission = league.channel(SUBMISSION_CHANNEL)
    before = set(submission.messages)
    submission.fail_when = _refuses_the_buttons_once("ApprovalView")
    if undeletable:
        submission.message_delete_fails = http_error(text="Discord is down")

    await _press(PenaltyReviewView(state), "No Penalties / Confirm",
                 _alex(league, message=PROMPT))
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "post_approval"
    first_try = league.sent_to(SUBMISSION_CHANNEL)
    assert first_try, "the first try posted no part before its last was refused"
    assert set(submission.messages) - before == (set(first_try) if undeletable else set())
    assert await _approval_row(league.db_path) is None

    submission.message_delete_fails = None
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert [part for part in first_try if part in submission.messages] == []
    parts = sorted(set(submission.messages) - before)
    assert len(parts) > 1
    assert [type(submission.messages[part].view).__name__ == "ApprovalView" for part in parts] == (
        [False] * (len(parts) - 1) + [True]
    )
    assert await _approval_row(league.db_path) == parts[-1]
    row = await one(
        league.db_path,
        "SELECT approval_message_ids FROM round_submission_channels WHERE round_id = ?",
        ROUND_ID,
    )
    assert json.loads(row) == parts


async def test_a_standing_approval_message_discord_refuses_to_delete_stops_the_lane(tmp_path):
    """Round 3's approval message 8901 stands, its id on the submission's row, when Alex presses
    No Penalties / Confirm again, and Discord refuses to delete 8901 (403). The new approval
    message is posted first and its id saved on the row (#783); round 3's lane then stops at the
    step withdrawing 8901, the league lane running on, both standing. Once Discord allows it,
    Retry deletes 8901, and the new message alone stands."""
    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView

    league = await review_league(tmp_path)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET approval_message_id = ? WHERE round_id = ?",
            (APPROVAL, ROUND_ID),
        )
        await db.commit()
    submission = league.channel(SUBMISSION_CHANNEL)
    standing = submission.messages[APPROVAL]
    working = standing.delete
    standing.delete = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )
    before = set(submission.messages)

    await _press(PenaltyReviewView(_state(league)), "No Penalties / Confirm",
                 _alex(league, message=PROMPT))
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "withdraw_approval"
    assert await stopped_job(league.db_path, "league") is None
    assert APPROVAL in submission.messages
    [posted] = set(submission.messages) - before
    assert await _approval_row(league.db_path) == posted

    standing.delete = working
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert APPROVAL not in submission.messages
    assert set(submission.messages) - before == {posted}
    assert await _approval_row(league.db_path) == posted


@pytest.mark.parametrize("appeals", [
    pytest.param(False, id="penalty-review"),
    pytest.param(True, id="appeals-review"),
])
async def test_the_approval_message_s_id_is_saved_on_the_submission_row_and_read_by_a_later_staging(
    tmp_path, appeals,
):
    """Alex confirms round 3's review with nothing staged, and the approval message is posted,
    its id saved on the submission's row. A second review of round 3, built afresh in memory with
    no approval message of its own, then stages a penalty for Liam: its staging reads the
    approval message from the row and withdraws it, and the row no longer names it.

    On the appeals review (#783), round 3 awaiting its appeal verdicts with its appeals prompt
    8902 standing, Alex presses No Changes / Confirm with nothing staged: its approval question is
    kept on the same row, and a correction for Liam staged by a review built afresh withdraws it
    alike."""
    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView

    if appeals:
        from leaguebot.results.services.review.appeals_review_views import AppealsReviewView

        league = await review_league(tmp_path, round_status="AWAITING_APPEAL_VERDICTS",
                                     appeals_prompt=APPEALS_PROMPT)
        league.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")
        await _press(AppealsReviewView(state=_state(league, appeals=True)),
                     "No Changes / Confirm", _alex(league, message=APPEALS_PROMPT))
    else:
        league = await review_league(tmp_path)
        await _press(PenaltyReviewView(_state(league)), "No Penalties / Confirm",
                     _alex(league, message=PROMPT))
    await run_queue(league.bot)
    posted = await _approval_row(league.db_path)
    assert posted is not None

    await _add_penalty(_state(league, appeals=appeals), _alex(league), appeals=appeals)
    await run_queue(league.bot)

    assert posted not in league.channel(SUBMISSION_CHANNEL).messages
    assert await _approval_row(league.db_path) is None


async def test_a_discarded_approval_question_that_was_not_recorded_has_each_message_named(
    tmp_path,
):
    """Alex presses No Penalties / Confirm and attendance warns of forty drivers, so the approval
    question is posted in several messages. Saving its id fails, as a fault of the database would,
    and round 3's lane stops at the post. A league admin discards it: the log channel's line links
    every message of the question, for deletion by hand."""
    import dataclasses

    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView
    from tests.support.change_queue import discard_job, queued_log_lines

    league = await review_league(tmp_path)
    state = _state(league)
    state.attendance = WarningAttendance(league.db_path, WARNED_OF_FORTY)
    submission = league.channel(SUBMISSION_CHANNEL)
    before = set(submission.messages)
    queue = league.bot.change_queue
    change_type = queue._type(CONFIRM_KIND)

    async def _record_fails(db: Any, ctx: Any, result: Any) -> None:
        raise RuntimeError("disk I/O error")

    queue.register(dataclasses.replace(change_type, steps={
        **change_type.steps,
        "post_approval": dataclasses.replace(
            change_type.steps["post_approval"], record=_record_fails,
        ),
    }))

    await _press(PenaltyReviewView(state), "No Penalties / Confirm",
                 _alex(league, message=PROMPT))
    await run_queue(league.bot)

    parts = sorted(set(submission.messages) - before)
    assert len(parts) > 1
    stopped = await stopped_job(league.db_path, LANE)
    assert stopped is not None and stopped["name"] == "post_approval"

    await discard_job(league.bot, lane=LANE)

    logged = [*await queued_log_lines(league.db_path), *league.bot.log_channel.sent]
    [said] = [line for line in logged if f"| Discard job #{stopped['id']} |" in line]
    for part in parts:
        assert f"/{SUBMISSION_CHANNEL}/{part}" in said


# ---------------------------------------------------------------------------
# No more time taken back than penalties (#1032)
# ---------------------------------------------------------------------------

#: The account Liam uses now, where he has changed account since round 3.
LIAM_NOW = 201
#: How Liam is named where test mode created him: by his test name beside his mention.
TEST_LIAM = f"<@{LIAM}> (Test Liam)"


def _staged(driver: int, what: int | str,
            session: SessionType = SessionType.FEATURE_RACE) -> Any:
    """An entry staged for *driver* in *session*: seconds, or "DSQ" or "NFA"."""
    if isinstance(what, int):
        return replace(penalty(driver, what), session_type=session)
    return replace(
        penalty(driver), session_type=session, penalty_type=what, penalty_seconds=None,
    )


async def _review_holding(
    tmp_path: Any, entries: Iterable[Any], *, appeals: bool = False, amendment: bool = False,
    sprint: bool = False, kept: Iterable[Any] = (), pardons: Iterable[Any] = (),
    in_game: Mapping[tuple[int, SessionType], int] | None = None,
    from_reports: Mapping[int, int] | None = None,
) -> tuple[ReviewLeague, Any]:
    """Round 3 in its penalty review, or its appeals review (*appeals*), with *entries* staged in
    that order and *pardons* beside them; or, with *amendment*, final and under an amendment at its
    report stage or its appeals stage, in the amendment channel. *kept* are the corrections an
    amendment's report stage keeps for its appeals stage. *in_game* gives a driver seconds of
    penalties in the game in a session, by (driver, session): in the race, or in the Sprint Race,
    which the round then has. *from_reports* gives a driver seconds of penalties from the approved
    reports in the race, by driver. *sprint* makes it a sprint round. Gives the league and the
    review's state."""
    if amendment:
        from tests.results.test_amendment_stage_changes import (
            AMEND_APPEALS_PROMPT,
            AMEND_PROMPT,
            _amend_league,
        )

        league = await _amend_league(tmp_path, reports_approved=appeals)
    elif appeals:
        league = await review_league(tmp_path, round_status="AWAITING_APPEAL_VERDICTS",
                                     appeals_prompt=APPEALS_PROMPT)
        league.channel(SUBMISSION_CHANNEL).seed(APPEALS_PROMPT, "appeals review")
    else:
        league = await review_league(tmp_path)
    state = _state(league, appeals=appeals)
    if amendment:
        state.is_amendment = True
        state.submission_channel_id = AMEND_CHANNEL
        state.prompt_message_id = AMEND_PROMPT
        state.appeals_prompt_message_id = AMEND_APPEALS_PROMPT if appeals else None
    (state.staged_appeals if appeals else state.staged).extend(entries)
    state.staged_appeals.extend(kept)
    state.staged_pardons.extend(pardons)
    state.is_sprint = sprint
    async with get_connection(league.db_path) as db:
        if sprint:
            await db.execute("UPDATE rounds SET format = 'SPRINT' WHERE id = ?", (ROUND_ID,))
        for (driver, session_type), seconds in (in_game or {}).items():
            if session_type is not SessionType.FEATURE_RACE:
                state.session_types_present.append(session_type)
                session = await db.execute(
                    "INSERT INTO session_results (round_id, division_id, session_type, status) "
                    "VALUES (?, ?, ?, 'ACTIVE')",
                    (ROUND_ID, DIVISION_ID, session_type.value),
                )
                await db.execute(
                    "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                    "team_instance_id, finishing_position, outcome, base_time_ms) "
                    "VALUES (?, ?, 3001, 1, 'CLASSIFIED', 1800000)",
                    (session.lastrowid, driver),
                )
            await db.execute(
                "UPDATE race_session_results SET ingame_time_penalties_ms = ? "
                "WHERE driver_user_id = ? AND session_result_id IN "
                "(SELECT id FROM session_results WHERE session_type = ?)",
                (seconds * 1000, driver, session_type.value),
            )
        for driver, seconds in (from_reports or {}).items():
            carried = await db.execute(
                "UPDATE race_session_results SET postrace_time_penalties_ms = ? "
                "WHERE driver_user_id = ? AND session_result_id IN "
                "(SELECT id FROM session_results WHERE session_type = ?)",
                (seconds * 1000, driver, SessionType.FEATURE_RACE.value),
            )
            assert carried.rowcount == 1
        await db.commit()
    return league, state


async def _press_remove(league: ReviewLeague, state: Any, label: str, *,
                        appeals: bool = False) -> Any:
    """Alex presses the Remove button *label* on the review's prompt as it now stands; the queue
    is not run. Gives his interaction."""
    from leaguebot.results.services.review.appeals_review_views import AppealsReviewView
    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView

    interaction = _alex(
        league, message=state.appeals_prompt_message_id if appeals else state.prompt_message_id,
    )
    interaction.channel_id = state.submission_channel_id
    view: Any = AppealsReviewView(state=state) if appeals else PenaltyReviewView(state)
    await _press(view, label, interaction)
    return interaction


async def _press_confirm(league: ReviewLeague, state: Any, *, appeals: bool = False) -> Any:
    """Alex presses No Penalties / Confirm, or No Changes / Confirm in the appeals review, on the
    review's prompt; the queue is not run. Gives his interaction."""
    from leaguebot.results.services.review.appeals_review_views import AppealsReviewView
    from leaguebot.results.services.review.penalty_review_views import PenaltyReviewView

    interaction = _alex(
        league, message=state.appeals_prompt_message_id if appeals else state.prompt_message_id,
    )
    view: Any = AppealsReviewView(state=state) if appeals else PenaltyReviewView(state)
    await _press(view, "No Changes / Confirm" if appeals else "No Penalties / Confirm", interaction)
    return interaction


def _questions(league: ReviewLeague) -> list[int]:
    """The approval questions, of either review, standing in the submission channel."""
    return [
        mid for mid, message in league.channel(SUBMISSION_CHANNEL).messages.items()
        if type(message.view).__name__ in ("ApprovalView", "AppealsApprovalView")
    ]


async def _name_liam(league: ReviewLeague, named: str) -> None:
    """Make Liam the driver a refusal names as *named*: under his mention, as the league has him;
    under `LIAM_NOW`'s, the account he has changed to since the round; or as `TEST_LIAM`, a driver
    test mode created."""
    async with get_connection(league.db_path) as db:
        if named == f"<@{LIAM_NOW}>":
            await db.execute("UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
                             (str(LIAM_NOW), LIAM_PROFILE))
        elif named == TEST_LIAM:
            await db.execute(
                "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = 'Test Liam' "
                "WHERE id = ?", (LIAM_PROFILE,),
            )
        else:
            assert named == f"<@{LIAM}>"
        await db.commit()


def _logged(named: str) -> str:
    """A driver's name as the log channel writes it: the mention in code."""
    return re.sub(r"<@\d+>", r"`\g<0>`", named)


def _refusals(league: ReviewLeague) -> list[str]:
    """The log channel's entries recording a refusal, without the rule closing each."""
    return [
        "\n".join(part for part in sent.splitlines() if part.strip("―"))
        for sent in league.bot.log_channel.sent if sent.startswith("⛔")
    ]


@pytest.mark.parametrize("review, seconds, first, session, liam", [
    pytest.param({}, (10, -10), "#2 (**-10s**)", "Race", f"<@{LIAM}>",
                 id="penalty-review"),
    pytest.param({"appeals": True}, (10, -10), "#2 (**-10s**)", "Race", f"<@{LIAM}>",
                 id="appeals-review"),
    pytest.param({"amendment": True}, (10, -10), "#2 (**-10s**)", "Race", f"<@{LIAM}>",
                 id="amendment-report-stage"),
    pytest.param({"amendment": True, "appeals": True}, (10, -10), "#2 (**-10s**)", "Race",
                 f"<@{LIAM}>", id="amendment-appeals-stage"),
    pytest.param({}, (10, -5, -5), "#3 (**-5s**) and #2 (**-5s**)", "Race", f"<@{LIAM}>",
                 id="two-to-remove-first"),
    pytest.param({}, (10, 5, -5, -5), "#4 (**-5s**)", "Race", f"<@{LIAM}>",
                 id="no-more-named-than-needed"),
    pytest.param({"sprint": True}, (10, -10), "#2 (**-10s**)", "Feature Race", f"<@{LIAM}>",
                 id="sprint-round"),
    pytest.param({}, (10, -10), "#2 (**-10s**)", "Race", f"<@{LIAM_NOW}>",
                 id="driver-changed-account"),
    pytest.param({}, (10, -10), "#2 (**-10s**)", "Race", TEST_LIAM, id="test-driver"),
])
async def test_a_removal_that_would_leave_more_taken_back_than_penalties_is_refused(
    tmp_path, review, seconds, first, session, liam,
):
    """[RES-REV-047] Liam, given no penalty in the game, has +10s staged in round 3's race and then
    -10s, or -5s twice. Alex presses Remove #1, on the +10s. He is refused at the press, told which
    negative sanctions to remove first, the newest named first, by their numbers and seconds, and
    the session as the round names it. Only as many are named as are needed: with a +5s staged as
    well as the +10s, the later -5s alone. Nothing staged changes, the prompt is not redrawn and no
    change is saved; one line in the log channel names Alex, the button, the reason and Liam. Once
    Alex has removed the sanctions named, Remove #1 goes through. It is so in the penalty review,
    in the appeals review and in both stages of an amendment. Where Liam has changed account since
    the round, the reply and the log line name him by the account he uses now; where test mode
    created him, by his test name beside his mention ([COR-TST-051])."""
    league, state = await _review_holding(
        tmp_path, [_staged(LIAM, each) for each in seconds], **review,
    )
    await _name_liam(league, liam)
    appeals = bool(review.get("appeals"))
    staged = state.staged_appeals if appeals else state.staged
    before = list(staged)

    refused = await _press_remove(league, state, "Remove #1", appeals=appeals)

    assert acknowledgement(refused) == (
        f"❌ Removing this **+10s** would leave {liam} with more time taken back than penalties "
        f"in the **{session}**. Remove {first} first."
    )
    assert await changes_of(league.db_path, KIND) == []
    await run_queue(league.bot)
    assert staged == before
    assert [event for event in league.events if event[0] == "edit"] == []
    [line] = _refusals(league)
    for named in ("`Alex`", "Remove #1", _logged(liam), "more time taken back than penalties", session):
        assert named in line, (named, line)
    assert len(line.splitlines()) == 1

    for number in range(len(seconds), 0, -1):
        removed = await _press_remove(league, state, f"Remove #{number}", appeals=appeals)
        await run_queue(league.bot)
        assert "Removed" in updated_reply(removed)
        assert staged == before[:number - 1]
    assert _refusals(league) == [line]


@pytest.mark.parametrize("entries, review, label, left", [
    pytest.param([_staged(LIAM, 10), _staged(LIAM, -10)],
                 {"in_game": {(LIAM, SessionType.FEATURE_RACE): 10}},
                 "Remove #1", [1], id="covered-by-a-penalty-given-in-the-game"),
    pytest.param([_staged(LIAM, 10), _staged(LIAM, 10), _staged(LIAM, -10)], {},
                 "Remove #1", [1, 2], id="covered-by-another-staged-penalty"),
    pytest.param([_staged(LIAM, 5), _staged(LIAM, -10)],
                 {"appeals": True, "from_reports": {LIAM: 10}},
                 "Remove #1", [1], id="covered-by-a-penalty-from-the-approved-reports"),
    pytest.param([_staged(LIAM, 10), _staged(MARCO, -10)],
                 {"in_game": {(MARCO, SessionType.FEATURE_RACE): 10}},
                 "Remove #1", [1], id="another-driver-s-sanction"),
    pytest.param([_staged(LIAM, 10), _staged(LIAM, -10, SessionType.SPRINT_RACE)],
                 {"sprint": True, "in_game": {(LIAM, SessionType.SPRINT_RACE): 10}},
                 "Remove #1", [1], id="a-sanction-in-another-session"),
    pytest.param([_staged(LIAM, -5), _staged(LIAM, -10)], {"amendment": True},
                 "Remove #1", [1], id="a-negative-sanction-itself"),
    pytest.param([_staged(LIAM, -10), _staged(LIAM, "DSQ")], {"amendment": True},
                 "Remove #2", [0], id="a-disqualification"),
    pytest.param([_staged(LIAM, -10), _staged(LIAM, "NFA")], {"amendment": True},
                 "Remove #2", [0], id="no-further-action"),
    pytest.param([_staged(MARCO, -10)], {"amendment": True, "pardons": [pardon()]},
                 "Remove Pardon #1", [0], id="a-pardon"),
    pytest.param([_staged(LIAM, 10)], {"amendment": True, "kept": [_staged(LIAM, -10)]},
                 "Remove #1", [], id="taken-back-by-a-correction-kept-for-the-appeals-stage"),
])
async def test_a_removal_that_leaves_no_more_taken_back_than_penalties_is_carried_out(
    tmp_path, entries, review, label, left,
):
    """[RES-REV-045], [RES-REV-046], [RES-REV-047] Alex presses Remove in round 3's review, and the
    entry is taken off the list and the prompt redrawn, nothing refused. A +10s of Liam's goes
    where his -10s is still covered by 10 seconds he was given in the game, or by a second +10s
    staged; where the -10s is Marco's, or is Liam's in the Sprint Race. In the appeals review a +5s
    of his goes where his -10s is still covered by 10 seconds from the approved reports. A negative sanction, a
    disqualification, no further action or a pardon goes even where the driver already has more
    taken back than penalties, as in an amendment whose corrected classification dropped the
    penalty the sanction was measured against. In an amendment's report stage a +10s goes though a
    -10s correction kept for the appeals stage takes it back: the appeals stage is measured when it
    is approved."""
    league, state = await _review_holding(tmp_path, entries, **review)
    appeals = bool(review.get("appeals"))
    remaining = [entries[place] for place in left]

    press = await _press_remove(league, state, label, appeals=appeals)
    assert acknowledgement(press).startswith("⏳")
    await run_queue(league.bot)

    [change] = await changes_of(league.db_path, KIND)
    assert change["state"] == "DONE"
    assert "Removed" in updated_reply(press)
    assert state.staged == ([] if appeals else remaining)
    assert state.staged_appeals == (remaining if appeals else list(review.get("kept", ())))
    assert state.staged_pardons == []
    prompt = state.appeals_prompt_message_id if appeals else state.prompt_message_id
    assert ("edit", state.submission_channel_id, prompt) in league.events
    assert _refusals(league) == []


async def test_a_removal_is_measured_again_when_its_turn_comes(tmp_path):
    """[COR-QUE-014], [RES-REV-047] Liam has +10s staged in round 3's penalty review, whose lane is
    stopped at another job. Alex stages -10s for Liam against it, then presses Remove #1 on the
    +10s, which passes at the press, the -10s not being staged yet, then stages +5s for Marco. Once
    the lane clears, the -10s is staged, the removal is refused, its reply updated to name #2, and
    Marco's +5s is staged all the same. One line in the log channel records the refusal, and
    nothing is left stopped."""
    league, state = await _review_holding(tmp_path, [_staged(LIAM, 10)])
    holder = await block_queue(league, lane=LANE)
    await _add_penalty(state, _alex(league), seconds=-10)
    press = await _press_remove(league, state, "Remove #1")
    assert acknowledgement(press).startswith("⏳")
    await _add_penalty(state, _alex(league), driver=MARCO)

    holder["fail"] = False
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert [change["state"] for change in await changes_of(league.db_path, KIND)] == [
        "DONE", "REFUSED", "DONE",
    ]
    assert [(entry.driver_user_id, entry.penalty_seconds) for entry in state.staged] == [
        (LIAM, 10), (LIAM, -10), (MARCO, 5),
    ]
    assert updated_reply(press) == (
        f"❌ Removing this **+10s** would leave <@{LIAM}> with more time taken back than penalties "
        "in the **Race**. Remove #2 (**-10s**) first."
    )
    [line] = _refusals(league)
    for named in ("`Alex`", "Remove #1", f"<@{LIAM}>", "more time taken back than penalties"):
        assert named in line, (named, line)


async def test_a_removal_is_measured_on_the_list_as_it_stood_when_pressed(tmp_path, monkeypatch):
    """[RES-REV-047] Liam has +10s then -10s staged. Alex presses Remove #1 while the queue takes
    the -10s off, as a Remove #2 pressed just before it would: the press is still answered, on the
    two entries it was pressed against, and Remove #1 pressed again goes through."""
    from leaguebot.results.services.review import review_state

    league, state = await _review_holding(tmp_path, [_staged(LIAM, 10), _staged(LIAM, -10)])
    named_drivers = review_state._named_drivers

    async def the_sanction_is_removed_meanwhile(review: Any, drivers: Any) -> Any:
        del review.staged[1:]
        return await named_drivers(review, drivers)

    monkeypatch.setattr(review_state, "_named_drivers", the_sanction_is_removed_meanwhile)

    refused = await _press_remove(league, state, "Remove #1")

    assert acknowledgement(refused) == (
        f"❌ Removing this **+10s** would leave <@{LIAM}> with more time taken back than penalties "
        "in the **Race**. Remove #2 (**-10s**) first."
    )
    monkeypatch.setattr(review_state, "_named_drivers", named_drivers)
    removed = await _press_remove(league, state, "Remove #1")
    await run_queue(league.bot)
    assert "Removed" in updated_reply(removed)
    assert state.staged == []


@pytest.mark.parametrize("liam", [
    pytest.param(f"<@{LIAM}>", id="real-driver"),
    pytest.param(TEST_LIAM, id="test-driver"),
])
async def test_a_negative_sanction_is_measured_again_when_its_turn_comes(tmp_path, liam):
    """[COR-QUE-014], [RES-REV-045] The other order: Liam has +10s staged in round 3's penalty
    review, whose lane is stopped at another job. Alex presses Remove #1 on it, then stages -10s
    for Liam, which the form accepts, the +10s being still staged. Once the lane clears, the +10s
    is removed and the -10s is refused in the form's own words, its reply updated: nothing is left
    staged and nothing is left stopped. One line in the log channel records the refusal, naming
    Alex, the form, the reason, and Liam, whom the form's words leave as "the driver". Where test
    mode created Liam, the line gives his test name beside his mention ([COR-TST-051])."""
    league, state = await _review_holding(tmp_path, [_staged(LIAM, 10)])
    await _name_liam(league, liam)
    holder = await block_queue(league, lane=LANE)
    await _press_remove(league, state, "Remove #1")
    form = _alex(league)
    await _add_penalty(state, form, seconds=-10)
    assert acknowledgement(form).startswith("⏳")

    holder["fail"] = False
    await retry_job(league.bot, lane=LANE)

    assert await stopped_job(league.db_path) is None
    assert [change["state"] for change in await changes_of(league.db_path, KIND)] == [
        "DONE", "REFUSED",
    ]
    assert state.staged == []
    assert updated_reply(form) == (
        "❌ A -10s penalty cannot be applied — the driver only has 0s of time penalties in this "
        "session."
    )
    [line] = _refusals(league)
    for named in ("`Alex`", "Add Penalty", _logged(liam), "A -10s penalty cannot be applied"):
        assert named in line, (named, line)
    assert len(line.splitlines()) == 1


@pytest.mark.xfail(
    strict=True,
    reason="#951: the confirm posts a question listing the entry staged before it, not refused",
)
@pytest.mark.parametrize("appeals, button, refusal", [
    pytest.param(
        False, "No Penalties / Confirm",
        "⚠️ 1 penalty is staged. Remove it, or press **✅ Approve** to apply it.",
        id="penalty-review",
    ),
    pytest.param(
        True, "No Changes / Confirm",
        "⚠️ 1 correction is staged. Remove it, or press **✅ Approve** to apply it.",
        id="appeals-review",
    ),
])
async def test_a_confirm_queued_behind_a_staging_is_refused_in_its_turn(
    tmp_path, appeals, button, refusal,
):
    """[COR-QUE-014], [RES-REV-072], [RES-REV-115] Nothing is staged in round 3's review when Alex
    submits a +5s for Liam and, before the round's lane has run it, presses No Penalties / Confirm.
    The press passes, as nothing is staged yet, and is answered that it is under way. When the lane
    runs, the +5s is staged, and the button is refused in its turn: no approval question is posted,
    Alex's reply is updated to say that one penalty is staged, and one line in the log channel
    records the refusal. The appeals review does the same of a correction and No Changes /
    Confirm."""
    league, state = await _review_holding(tmp_path, [], appeals=appeals)
    await _add_penalty(state, _alex(league), appeals=appeals)

    press = await _press_confirm(league, state, appeals=appeals)
    assert acknowledgement(press).startswith("⏳")
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    staged = state.staged_appeals if appeals else state.staged
    assert [(entry.driver_user_id, entry.penalty_seconds) for entry in staged] == [(LIAM, 5)]
    assert [change["state"] for change in await changes_of(league.db_path, CONFIRM_KIND)] == [
        "REFUSED",
    ]
    assert _questions(league) == []
    assert updated_reply(press) == refusal
    [line] = _refusals(league)
    for named in ("`Alex`", f"“{button}”", refusal.removeprefix("⚠️ ")):
        assert named in line, (named, line)


@pytest.mark.xfail(
    strict=True,
    reason="#951: the confirm offers to clear the entry whose removal is waiting, not refused",
)
@pytest.mark.parametrize("appeals, button, refusal", [
    pytest.param(
        False, "No Penalties / Confirm",
        "⚠️ 1 penalty is staged. Remove it, or press **✅ Approve** to apply it.",
        id="penalty-review",
    ),
    pytest.param(
        True, "No Changes / Confirm",
        "⚠️ 1 correction is staged. Remove it, or press **✅ Approve** to apply it.",
        id="appeals-review",
    ),
])
async def test_a_confirm_pressed_while_a_removal_waits_is_refused_at_once(
    tmp_path, appeals, button, refusal,
):
    """[COR-QUE-012], [RES-REV-057], [RES-REV-072], [RES-REV-115] A +5s for Liam is all that is
    staged in round 3's review. Alex presses Remove #1 and, before the round's lane has run it,
    No Penalties / Confirm. The removal is under way but the +5s still stands, so the button is
    refused at once, told that one penalty is staged; no change is saved for it and one line in the
    log channel records the refusal. When the lane runs, the +5s is removed and no approval
    question is posted. Alex presses the button again, and the question is posted. The appeals
    review does the same of a correction and No Changes / Confirm."""
    league, state = await _review_holding(tmp_path, [_staged(LIAM, 5)], appeals=appeals)
    removal = await _press_remove(league, state, "Remove #1", appeals=appeals)
    assert acknowledgement(removal).startswith("⏳")

    press = await _press_confirm(league, state, appeals=appeals)

    assert acknowledgement(press) == refusal
    assert len(state.staged_appeals if appeals else state.staged) == 1
    assert await changes_of(league.db_path, CONFIRM_KIND) == []
    await run_queue(league.bot)
    assert "Removed" in updated_reply(removal)
    assert (state.staged_appeals if appeals else state.staged) == []
    assert _questions(league) == []
    [line] = _refusals(league)
    for named in ("`Alex`", f"“{button}”", refusal.removeprefix("⚠️ ")):
        assert named in line, (named, line)

    again = await _press_confirm(league, state, appeals=appeals)
    assert acknowledgement(again).startswith("⏳")
    await run_queue(league.bot)
    assert len(_questions(league)) == 1
    assert await stopped_job(league.db_path) is None
