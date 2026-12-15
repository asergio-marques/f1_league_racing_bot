"""A driver's check-in answer on the change queue (#439, slice 6b, C35): a press of Accept,
Tentative or Decline asks an `attendance.check_in.answer` change, whose jobs save the answer
(`save_answer`) and redraw the call (`redraw`) when its turn comes.

The league is `ongoing_league`'s with attendance on, its attendance service
reading the database: Pro has Lewis and Max seated at Ferrari, its check-in channel is 603, and
round 3's call stands there as message 7001, Lewis having accepted and Max not answered. Round 3
is moved to three days off, well before its two-hour check-in deadline, unless a test says
otherwise. A test presses a button of the call as a driver (`handle_rsvp_button`, the press
carrying the moment it was made) and runs the queue.

The press is acknowledged privately as under way and the acknowledgement updated with its
outcome (decision 8 of the slice). The answer is judged against the locks at the moment it was
pressed, not when its turn comes (Q10; Constitution XIII). A burst of answers to one call makes
one redraw; a refused redraw stops the queue with the answer saved (Q4); a call gone completes
its redraw.

`/attendance test rsvp`'s form asks one such change carrying every entry (C36): its jobs save
them all (`save_answers`) and redraw the call once.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock

import discord
import pytest

from leaguebot.attendance.cogs.check_in_buttons import handle_rsvp_button
from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    http_error,
    member,
    member_interaction,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    updated_reply,
)
from tests.support.review_league import block_queue
from tests.support.season_league import (
    CALL_MESSAGES,
    DIVISIONS,
    LEWIS,
    MAX,
    PRO,
    SeasonLeague,
    attendance_from_the_database,
    ongoing_league,
    profile_id,
    round_id,
)

KIND = "attendance.check_in.answer"
CHECK_IN = DIVISIONS[PRO][3].checkin
ROUND_3 = round_id(PRO, 3)
CALL = CALL_MESSAGES[0]


async def _league(tmp_path: Any, *, race_in: timedelta = timedelta(days=3)) -> SeasonLeague:
    """The league of the module docstring, round 3 raced *race_in* from now."""
    league = await ongoing_league(tmp_path, attendance=True)
    attendance_from_the_database(league)
    when = league.clock.now + race_in
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       when.astimezone(timezone.utc).isoformat(), ROUND_3)
    return league


async def _press(league: SeasonLeague, user_id: int, action: str, *,
                 pressed_at: Any = None) -> Any:
    """*user_id* presses *action* ("accept", "tentative" or "decline") on round 3's call at
    *pressed_at* (now where not given); the queue is not run. Gives the interaction."""
    name = {LEWIS: "Lewis", MAX: "Max"}[user_id]
    interaction = member_interaction(
        league.bot, user=member(user_id, name),
        created_at=pressed_at or league.clock.now,
    )
    await handle_rsvp_button(interaction, f"rsvp_{action}_r{ROUND_3}")
    return interaction


async def _answer(league: SeasonLeague, user_id: int) -> str | None:
    rows = await league.rows(
        "SELECT rsvp_status FROM driver_round_attendance WHERE round_id = ? "
        "AND driver_profile_id = ?", ROUND_3, profile_id(user_id),
    )
    return rows[0]["rsvp_status"] if rows else None


async def _kept_presses(league: SeasonLeague, user_id: int) -> list[tuple[Any, ...]]:
    """Every press of *user_id*'s kept for round 3, oldest first: each as its answer, the moment
    it was pressed, the reason it was refused (None where it was recorded) and the lock moment it
    was judged against, the two moments read back as datetimes (#725)."""
    rows = await league.rows(
        "SELECT h.answer, h.answered_at, h.refused, h.judged_against FROM check_in_answers h "
        "JOIN driver_round_attendance a ON a.id = h.attendance_id "
        "WHERE a.round_id = ? AND a.driver_profile_id = ? ORDER BY h.id",
        ROUND_3, profile_id(user_id),
    )
    return [
        (
            row["answer"],
            datetime.fromisoformat(row["answered_at"]),
            row["refused"],
            datetime.fromisoformat(row["judged_against"]) if row["judged_against"] else None,
        )
        for row in rows
    ]


def _redraws(league: SeasonLeague) -> list[int]:
    """The ids of the messages edited in Pro's check-in channel, in order."""
    return [mid for kind, ch, mid in league.events if kind == "edit" and ch == CHECK_IN]


async def _answer_changes(league: SeasonLeague) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == KIND]


async def test_an_answer_is_saved_and_the_call_redrawn_when_its_turn_comes(tmp_path):
    """Max presses Accept. Nothing is saved or redrawn as he presses; the queue saves his answer
    as accepted and then redraws the call (7001), in that order."""
    league = await _league(tmp_path)

    await _press(league, MAX, "accept")
    assert await _answer(league, MAX) == "NO_RSVP"
    assert _redraws(league) == []
    await run_queue(league.bot)

    assert await _answer(league, MAX) == "ACCEPTED"
    assert _redraws(league) == [CALL]
    [change] = await _answer_changes(league)
    assert [step["name"] for step in await step_rows(league.db_path, change["id"])] == [
        "save_answer", "redraw",
    ]
    assert await stopped_job(league.db_path) is None


async def test_an_answer_pressed_before_the_lock_counts_though_it_runs_after(tmp_path):
    """Round 3 races in three hours, so its check-in locks in one. Max presses Decline now; the
    queue reaches it two hours later, past the lock. Nothing is saved as he presses; his answer is
    judged at the press, so the queue saves it as declined and redraws the call. The press is kept
    as recorded, with the moment he pressed, not the moment it was saved, and the deadline it was
    judged against, an hour after the press (#725)."""
    league = await _league(tmp_path, race_in=timedelta(hours=3))
    pressed_at = league.clock.now

    await _press(league, MAX, "decline")
    assert await _answer(league, MAX) == "NO_RSVP"
    league.clock.advance(hours=2)
    await run_queue(league.bot)

    assert await _answer(league, MAX) == "DECLINED"
    assert _redraws(league) == [CALL]
    # The league's check-in deadline is two hours before the race (the module docstring).
    assert await _kept_presses(league, MAX) == [
        ("DECLINED", pressed_at, None, pressed_at + timedelta(hours=1)),
    ]


@pytest.mark.xfail(strict=True, reason="#593: a driver's own press is acknowledged in lower case")
async def test_an_answer_pressed_after_the_lock_is_refused(tmp_path):
    """Round 3 races in an hour, so its check-in locked an hour ago. Max presses Accept: he is
    first told his answer to round 3's call is being saved, then, as the queue saves it, told the
    RSVP deadline has passed (#725). His answer stays unanswered, the call is not redrawn, and
    nothing is left on the queue for it."""
    league = await _league(tmp_path, race_in=timedelta(hours=1))

    interaction = await _press(league, MAX, "accept")
    await run_queue(league.bot)

    ack = acknowledgement(interaction)
    assert "⏳ Saving your answer to the check-in call of round 3 of **Pro**." in ack
    assert "The RSVP deadline has passed" not in ack
    assert "The RSVP deadline has passed" in updated_reply(interaction)
    assert await _answer(league, MAX) == "NO_RSVP"
    assert _redraws(league) == []
    assert await stopped_job(league.db_path) is None
    assert all(row["state"] != "QUEUED" for row in await _answer_changes(league))


@pytest.mark.xfail(strict=True, reason="#593: a driver's own press is acknowledged in lower case")
async def test_an_answer_pressed_after_the_lock_waits_while_the_queue_is_stopped(tmp_path):
    """Round 3 races in an hour, so its check-in locked an hour ago, and the queue is stopped at
    another job. Max presses Accept: he is told at once, privately, that his answer is being
    saved, and is told nothing more, and nothing is kept, while the queue is stopped. Once the
    stop is cleared his reply is updated to say the RSVP deadline has passed, his answer stays
    unanswered, the call is not redrawn, and the press is kept as refused at the deadline, with
    the moment he pressed and the deadline it was judged against, an hour before it (#725)."""
    league = await _league(tmp_path, race_in=timedelta(hours=1))
    holder = await block_queue(league)
    pressed_at = league.clock.now

    interaction = await _press(league, MAX, "accept")
    await run_queue(league.bot)

    ack = acknowledgement(interaction)
    assert "⏳ Saving your answer to the check-in call of round 3 of **Pro**." in ack
    assert interaction.response.send_message.await_args.kwargs.get("ephemeral") is True
    assert "The RSVP deadline has passed" not in ack + updated_reply(interaction)
    assert await _kept_presses(league, MAX) == []

    holder["fail"] = False
    await retry_job(league.bot)

    assert "The RSVP deadline has passed" in updated_reply(interaction)
    assert await _answer(league, MAX) == "NO_RSVP"
    assert _redraws(league) == []
    # The league's check-in deadline is two hours before the race (the module docstring).
    assert await _kept_presses(league, MAX) == [
        ("ACCEPTED", pressed_at, "LOCKED_AT_DEADLINE", pressed_at - timedelta(hours=1)),
    ]


async def test_a_burst_of_answers_makes_one_redraw(tmp_path):
    """Max presses Accept, then Decline, and Lewis presses Tentative, all before the queue runs.
    Each answer is saved — Max's last one declined, Lewis tentative — and the call is redrawn
    once, by the last of them."""
    league = await _league(tmp_path)

    await _press(league, MAX, "accept")
    await _press(league, MAX, "decline")
    await _press(league, LEWIS, "tentative")
    await run_queue(league.bot)

    assert await _answer(league, MAX) == "DECLINED"
    assert await _answer(league, LEWIS) == "TENTATIVE"
    assert _redraws(league) == [CALL]
    assert await stopped_job(league.db_path) is None


async def test_a_call_gone_completes_the_redraw_with_a_line(tmp_path):
    """The call (7001) was deleted by hand. Max presses Accept: his answer is saved, the redraw
    finds the call gone and completes, and the queue does not stop."""
    league = await _league(tmp_path)
    del league.channel(CHECK_IN).messages[CALL]

    await _press(league, MAX, "accept")
    await run_queue(league.bot)

    assert await _answer(league, MAX) == "ACCEPTED"
    assert await stopped_job(league.db_path) is None
    [change] = await _answer_changes(league)
    [redraw] = [step for step in await step_rows(league.db_path, change["id"])
                if step["name"] == "redraw"]
    assert redraw["done_at"] is not None


async def test_an_answer_is_acknowledged_privately_and_updated_and_kept_while_the_queue_is_stopped(
    tmp_path,
):
    """The queue is stopped at another job. Max presses Accept: he is answered privately at once
    that his answer is under way, and nothing is saved or redrawn while the queue is stopped.
    Once the stop is cleared his answer is saved, the call redrawn, and his reply updated to say
    his RSVP is now Accepted."""
    league = await _league(tmp_path)
    holder = await block_queue(league)

    interaction = await _press(league, MAX, "accept")
    await run_queue(league.bot)

    ack = acknowledgement(interaction)
    assert ack and "Your RSVP has been updated" not in ack
    assert interaction.response.send_message.await_args.kwargs.get("ephemeral") is True
    assert await _answer(league, MAX) == "NO_RSVP"
    assert _redraws(league) == []

    holder["fail"] = False
    await retry_job(league.bot)

    assert await _answer(league, MAX) == "ACCEPTED"
    assert _redraws(league) == [CALL]
    assert "Accepted" in updated_reply(interaction)


@pytest.mark.xfail(
    strict=True,
    reason="#593: the test RSVP acknowledgement is in lower case, and a mention is refused",
)
async def test_test_rsvp_s_entries_are_saved_and_the_call_redrawn_once(tmp_path):
    """Test mode is on. A maintainer (77) submits `/attendance test rsvp`'s form for Pro's round 3
    with two entries, each naming its driver by mention: Lewis declines and Max accepts. Nothing is
    saved or redrawn as the form is submitted, and the acknowledgement reads, capitalised, "⏳
    Setting 2 test RSVP answer(s) on the check-in call of **Pro**."; the queue then saves both
    answers in one change and redraws the call (7001) once, and the maintainer's reply says both
    entries were applied and the call is redrawn on the queue."""
    from leaguebot.attendance.cogs.test_commands import _RsvpBulkSetModal

    league = await _league(tmp_path)
    await league.set_test_mode(True)
    interaction = member_interaction(league.bot, user=member(77, "Maintainer"),
                                     created_at=league.clock.now)
    modal = _RsvpBulkSetModal(
        division_name="Pro", division_id=PRO, round_id=ROUND_3,
        embed_message_id=CALL, bot=league.bot,
    )
    modal.entries._value = f"<@{LEWIS}>, decline\n<@{MAX}>, accept"  # type: ignore[attr-defined]

    await modal.on_submit(interaction)
    assert await _answer(league, LEWIS) == "ACCEPTED"
    assert await _answer(league, MAX) == "NO_RSVP"
    assert _redraws(league) == []
    await run_queue(league.bot)

    assert await _answer(league, LEWIS) == "DECLINED"
    assert await _answer(league, MAX) == "ACCEPTED"
    assert _redraws(league) == [CALL]
    [change] = await _answer_changes(league)
    assert [step["name"] for step in await step_rows(league.db_path, change["id"])] == [
        "save_answers", "redraw",
    ]
    assert acknowledgement(interaction).startswith(
        "⏳ Setting 2 test RSVP answer(s) on the check-in call of **Pro**."
    )
    replied = acknowledgement(interaction) + "\n" + updated_reply(interaction)
    assert "Applied 2 update(s)" in replied
    assert "queue" in replied
    assert await stopped_job(league.db_path) is None


def _success_lines(league: SeasonLeague) -> list[str]:
    """The lines the log channel holds that record a success."""
    return [line for line in league.bot.log_channel.sent if "| Success" in line]


async def test_a_double_press_makes_one_redraw(tmp_path):
    """Max presses Accept twice before the queue runs. His answer is accepted, and the call is
    edited exactly once: the second press found nothing to change, and was left the drawing by
    the first."""
    league = await _league(tmp_path)

    await _press(league, MAX, "accept")
    await _press(league, MAX, "accept")
    await run_queue(league.bot)

    assert await _answer(league, MAX) == "ACCEPTED"
    assert _redraws(league) == [CALL]
    assert await stopped_job(league.db_path) is None


async def test_a_press_refused_at_the_save_still_draws_the_call_for_the_answer_before_it(tmp_path):
    """Round 3 races in three hours, so its check-in locks in one. Max presses Accept twice, both
    before the lock, and the queue runs. The call is edited once, and the log channel holds
    exactly one success line, the first press's: the second press's own line, that nothing
    changed, is not a success."""
    league = await _league(tmp_path, race_in=timedelta(hours=3))

    await _press(league, MAX, "accept")
    await _press(league, MAX, "accept")
    await run_queue(league.bot)

    assert _redraws(league) == [CALL]
    [line] = _success_lines(league)
    assert "answer: accepted (was: no answer)" in line
    assert "call not redrawn" not in line


async def test_a_discarded_redraw_writes_the_answer_s_line_naming_the_call_as_not_redrawn(
    tmp_path,
):
    """Discord refuses every edit of the call (7001). Max presses Accept: his answer is saved,
    and the queue stops at the redraw. A league admin discards it; his answer stands, and the
    log channel holds one success line for it, ending that the call was not redrawn."""
    league = await _league(tmp_path)
    league.channel(CHECK_IN).messages[CALL].edit = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )

    await _press(league, MAX, "accept")
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "redraw"
    assert await _answer(league, MAX) == "ACCEPTED"
    await discard_job(league.bot)
    await run_queue(league.bot)

    assert await _answer(league, MAX) == "ACCEPTED"
    [line] = _success_lines(league)
    assert "answer: accepted (was: no answer)" in line
    assert line.split("\n")[-2].strip() == "call not redrawn"


@pytest.mark.xfail(strict=True, reason="#593: the test RSVP form refuses a mention")
async def test_a_discarded_redraw_of_a_paste_says_the_call_could_not_be_redrawn(tmp_path):
    """As above, but a maintainer's `/attendance test rsvp` paste of Max's accept: the redraw is
    refused and discarded, and the maintainer's reply says the call could not be redrawn because
    its redraw was discarded; the log channel's success line ends by saying that it was not redrawn."""
    from leaguebot.attendance.cogs.test_commands import _RsvpBulkSetModal

    league = await _league(tmp_path)
    await league.set_test_mode(True)
    league.channel(CHECK_IN).messages[CALL].edit = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )
    interaction = member_interaction(league.bot, user=member(77, "Maintainer"),
                                     created_at=league.clock.now)
    modal = _RsvpBulkSetModal(
        division_name="Pro", division_id=PRO, round_id=ROUND_3,
        embed_message_id=CALL, bot=league.bot,
    )
    modal.entries._value = f"<@{MAX}>, accept"  # type: ignore[attr-defined]

    await modal.on_submit(interaction)
    await run_queue(league.bot)
    await discard_job(league.bot)
    await run_queue(league.bot)

    assert await _answer(league, MAX) == "ACCEPTED"
    assert "could not be redrawn: its redraw was discarded" in updated_reply(interaction)
    [line] = _success_lines(league)
    assert line.split("\n")[-2].strip() == "call not redrawn"

