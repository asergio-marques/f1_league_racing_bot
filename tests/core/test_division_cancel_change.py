"""Cancelling a division on the change queue (#439, slice 4b).

`/division cancel` checks the season and the name at the command and offers its panel; the act's
button asks the change queue for the division's cancellation; its being already cancelled is the
change type's check, run when it is asked and again when it runs, in today's words. The timed work
of every round of the division is removed first; one save records the division and every round of
it whose results have not been entered cancelled, each with the status it was cancelled from, and
moves the season on where it was the last; then each enabled module's notice, each round's check-in
call taken down and the calendar's repost follow as jobs of their own; then one closing line. A
round whose results submission stands open is cancelled with the rest, as today. A second
cancellation of the division is refused at once, naming the job; so is one while its season's
completion, cancellation or abort is in hand (slice 5).

Every test drives the real cog and the real queue through `tests/support/season_league.py`'s
`ongoing_league`, with "now" pinned.
"""
from __future__ import annotations

import importlib
from contextlib import ExitStack
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from leaguebot.core.services.seasons.season_service import SeasonImmutableError
from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    followup_edits,
    http_error,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.drawn_notices import (
    TRACK_NOTICE,
    drawn_with_a_notice,
    forecast_picture,
    linked_section,
    logged_notices,
)
from tests.support.season_league import (
    offered_a_panel,
    call_posted,
    AM,
    CALL_MESSAGES,
    DIVISION_CANCEL_KIND,
    DIVISIONS,
    LIAM,
    PRO,
    RACED_CALL,
    ROUND_CANCEL_KIND,
    SEASON_ABORT_KIND,
    SEASON_CANCEL_KIND,
    SEASON_COMPLETE_KIND,
    SEASON_END_IN_HAND,
    SEASON_ID,
    SERVER_ID,
    SHEET_POSTED,
    STANDINGS_POSTED,
    SUBMISSION_CHANNEL,
    accept_session,
    amend_round,
    amendment_changes,
    cancel_division,
    cancel_round,
    cancellation_changes,
    notices_handed,
    ongoing_league,
    open_submission,
    posted_forecast,
    profile_id,
    reply,
    round_id,
    run_at_once,
    seed_season_end,
    tables_posted,
    whole_call_posted,
)
from tests.support.season_status import DONE, FORECASTS, module_line, round_block

PRO_CH, AM_CH = DIVISIONS[PRO][3], DIVISIONS[AM][3]
R2, R3, R4 = (round_id(PRO, number) for number in (2, 3, 4))
CANCELLED = "✅ Division **Pro** cancelled."
SUCCESS = "`Admin` (`<@77>`) | /division cancel | Success"
REFUSAL = "⛔ `/division cancel` refused for `Admin` (`<@77>`) — "
ACK = (
    "⏳ Cancelling **Pro**. This message will be updated when it is done; if it takes longer, the "
    "log channel will say so. It begins with job #"
)
UNARM_DISCARDED = (
    "Nothing was cancelled: **Pro** stands as it was. Run `/division cancel` again."
)
CANNOT_DISCARD = (
    "⛔ This job can't be discarded: without it the rounds of **Pro** would be left with no timed "
    "work, neither cancelled nor ever run. Fix what stopped it and press **Retry**."
)
#: How a discarded calendar repost is named, in the reply and beneath the success line (W1).
CALENDAR_DISCARDED = (
    "**Pro** — calendar: the calendar could not be posted, and a league admin discarded it; run "
    "`/division calendar-sync` while the season is still being raced"
)
CHECKIN_R3 = (
    "\n  check-in, Pro, Round 3 (Silverstone):"
    "\n    accepted: `<@101>`"
    "\n    tentative: none"
    "\n    declined: none"
    "\n    no answer: `<@102>`"
)
CHECKIN_R4 = (
    "\n  check-in, Pro, Round 4 (Silverstone):"
    "\n    accepted: none"
    "\n    tentative: none"
    "\n    declined: `<@101>`"
    "\n    no answer: none"
)
#: Round 4's check-in call, seeded by `_second_call`.
R4_CALL = (7101, 7102, 7103)
WIND_DOWN = "season.wind_down"
#: Every channel a cancellation of Pro posts in: its check-in, forecast, results and calendar.
_PRO_POSTS = (PRO_CH.checkin, PRO_CH.forecast, PRO_CH.results, PRO_CH.calendar)


# ── Helpers ─────────────────────────────────────────────────────────────────────────



async def _change(league: Any) -> dict[str, Any]:
    """The one cancellation of a division asked of the queue."""
    rows = [row for row in await cancellation_changes(league)
            if row["kind"] == DIVISION_CANCEL_KIND]
    assert len(rows) == 1, rows
    return rows[0]


async def _jobs(league: Any) -> list[dict[str, Any]]:
    return await step_rows(league.db_path, (await _change(league))["id"])


async def _run_through(league: Any, name: str) -> None:
    """Run the queue a job at a time until the cancellation's job called *name* is done."""
    for _ in range(100):
        if any(job["name"] == name and job["done_at"] for job in await _jobs(league)):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"the cancellation's job {name} never finished: {await _jobs(league)}")


async def _done(league: Any) -> None:
    """Run the queue, and see the cancellation finished on it."""
    await run_queue(league.bot)
    assert (await _change(league))["state"] == "DONE"


async def _stopped_at(league: Any) -> str | None:
    job = await stopped_job(league.db_path)
    return job["name"] if job else None


async def _statuses(league: Any) -> dict[int, str]:
    rows = await league.rows("SELECT id, status FROM rounds WHERE division_id = ?", PRO)
    return {row["id"]: row["status"] for row in rows}


async def _division(league: Any, division_id: int = PRO) -> str:
    return (await league.rows("SELECT status FROM divisions WHERE id = ?", division_id))[0][
        "status"
    ]


async def _round_audits(league: Any) -> list[str]:
    rows = await league.rows(
        "SELECT old_value FROM audit_entries WHERE change_type = 'round.status' "
        "AND division_id = ? ORDER BY id", PRO,
    )
    return [row["old_value"] for row in rows]


async def _awaiting_results(league: Any, rid: int) -> None:
    await league.write(
        "UPDATE rounds SET status = 'AWAITING_RESULTS', scheduled_at = ? WHERE id = ?",
        (league.clock.now - timedelta(hours=2)).astimezone(timezone.utc).isoformat(), rid,
    )


async def _am_finished(league: Any) -> None:
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE division_id = ?", AM)
    await league.write("UPDATE divisions SET status = 'FINISHED' WHERE id = ?", AM)


async def _second_call(league: Any) -> None:
    """Round 4's check-in call stands too, as messages 7101 to 7103, Liam having declined."""
    call, notice, distribution = R4_CALL
    await league.write(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at, last_notice_msg_ids, distribution_msg_ids) VALUES (?, ?, ?, ?, ?, ?, ?)",
        R4, PRO, str(call), str(PRO_CH.checkin), league.clock.now.isoformat(),
        json.dumps([notice]), json.dumps([distribution]),
    )
    await league.write(
        "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
        "rsvp_status, seat_kind) VALUES (?, ?, ?, 'DECLINED', 'FULL_TIME')",
        R4, PRO, profile_id(LIAM),
    )
    for message_id in R4_CALL:
        league.channel(PRO_CH.checkin).seed(message_id, "Round 4 check-in")


async def _calls_taken_down(league: Any) -> list[int]:
    """The rounds the cancellation planned a take-down of the check-in call for, in order."""
    return [json.loads(job["payload"])["round_id"] for job in await _jobs(league)
            if job["name"] == "take_down_call"]


async def _calls_recorded(league: Any) -> list[int]:
    """Pro's rounds whose check-in call is still recorded."""
    rows = await league.rows(
        "SELECT round_id FROM rsvp_embed_messages WHERE division_id = ? ORDER BY round_id", PRO
    )
    return [row["round_id"] for row in rows]


async def _check_in_cleared(league: Any, rid: int) -> int:
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", rid)
    return row["checkin_cleared"]


def _log_lines(league: Any) -> list[str]:
    return list(league.bot.log_channel.sent)


def _success_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if SUCCESS in line]


def _refusal_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if line.startswith("⛔ ")]


def _everywhere(name: str, new: Any) -> ExitStack:
    """Patch *name* wherever core keeps it, and the change type's own reference to it."""
    stack = ExitStack()
    for module_name in ("leaguebot.core.services.seasons.season_service",
                        "leaguebot.core.services.seasons.season_lifecycle_service",
                        "leaguebot.core.services.cancellations.cancellation_changes"):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        if hasattr(module, name):
            stack.enter_context(patch.object(module, name, new))
    return stack


def _failing(name: str) -> ExitStack:
    """*name* raises, as a fault of the database would."""
    return _everywhere(name, AsyncMock(side_effect=RuntimeError("disk I/O error")))


async def _asked(league: Any, name: str = "Pro") -> Any:
    interaction = await cancel_division(league, name)
    assert not league.errors, league.errors
    return interaction


# ── The defects ─────────────────────────────────────────────────────────────────────


async def test_a_stop_after_the_division_is_cancelled_tells_it_and_reposts_its_calendar_on_restart(
    tmp_path,
):
    league = await ongoing_league(tmp_path, weather=True, results=True, attendance=True)
    await _asked(league)
    await _run_through(league, "apply")
    assert [job["name"] for job in await _jobs(league) if job["done_at"]] == ["unarm", "apply"]

    await league.restart()
    await run_queue(league.bot)

    checkin = league.texts(PRO_CH.checkin)
    assert len(checkin) == 1 and checkin[0].startswith("<@&801>\n📢 **Division Cancelled: Pro**")
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CH.checkin).messages)
    assert len(league.texts(PRO_CH.forecast)) == 1
    assert len(league.texts(PRO_CH.results)) == 1
    calendar = league.texts(PRO_CH.calendar)
    assert len(calendar) == 1 and calendar[0].count("— Cancelled") == 2
    lines = _success_lines(league)
    assert len(lines) == 1 and CHECKIN_R3 in lines[0]


async def test_a_stop_after_the_timed_work_is_removed_cancels_the_division_on_restart(tmp_path):
    league = await ongoing_league(tmp_path)
    await _asked(league)
    await _run_through(league, "unarm")
    assert await _division(league) == "ACTIVE"

    await league.restart()
    await run_queue(league.bot)

    assert await _division(league) == "CANCELLED"
    assert (await _statuses(league))[R3] == "CANCELLED"
    assert (await _statuses(league))[R4] == "CANCELLED"


async def test_cancelling_the_last_division_moves_the_season_on_in_the_same_save(tmp_path):
    league = await ongoing_league(tmp_path)
    await _am_finished(league)
    await _asked(league)

    with _failing("advance_to_pending_completion_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
    assert await _division(league) == "ACTIVE"
    assert (await _statuses(league))[R3] == "NOT_RUN"
    assert (await league.season())["stage"] == "ONGOING"

    await retry_job(league.bot, run=False)
    await _run_through(league, "apply")

    assert await _division(league) == "CANCELLED"
    assert (await league.season())["stage"] == "PENDING_COMPLETION"


async def test_each_round_called_off_is_audited_with_the_status_it_was_cancelled_from(tmp_path):
    league = await ongoing_league(tmp_path)
    await _awaiting_results(league, R4)
    await _asked(league)

    await _done(league)

    assert sorted(await _round_audits(league)) == ['"AWAITING_RESULTS"', '"NOT_RUN"']


async def test_a_call_message_discord_will_not_delete_stops_the_queue(tmp_path):
    league = await ongoing_league(tmp_path, attendance=True)
    league.undeletable.add(CALL_MESSAGES[1])
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    assert len(await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3)) == 1
    [stop] = [line for line in _log_lines(league) if "The queue is stopped at job #" in line]
    assert "check-in call" in stop and "round 3" in stop and "**Pro**" in stop
    assert "`/division cancel`" in stop
    assert "`Admin` (`<@77>`)" in stop

    league.undeletable.clear()
    await retry_job(league.bot)

    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
    assert CANCELLED in reply(interaction)


async def test_the_admin_is_told_at_once_naming_the_job_and_the_reply_is_updated_with_the_outcome(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    interaction = await _asked(league)

    assert acknowledgement(interaction).startswith(ACK)
    interaction.response.defer.assert_not_awaited()
    assert await _division(league) == "ACTIVE"

    await _done(league)

    assert CANCELLED in reply(interaction)


async def test_a_second_cancel_of_the_division_is_refused_at_once_naming_the_job(tmp_path):
    league = await ongoing_league(tmp_path)
    await _asked(league)
    with _failing("cancel_division_on"):
        await run_queue(league.bot)
    assert await _stopped_at(league) == "apply"
    job = [j for j in await _jobs(league) if j["name"] == "apply"][0]["id"]

    second = await _asked(league)

    assert reply(second).startswith(f"⏳ **Pro** is being cancelled (job #{job})")
    assert len(_refusal_lines(league)) == 1
    assert len(await cancellation_changes(league)) == 1


@pytest.mark.parametrize(("kind", "stage"), [
    pytest.param(SEASON_COMPLETE_KIND, "PENDING_COMPLETION",
                 id="its completion, the season pending completion"),
    pytest.param(SEASON_CANCEL_KIND, "ONGOING", id="its cancellation"),
    pytest.param(SEASON_ABORT_KIND, "ONGOING", id="its abort"),
])
async def test_a_division_cancel_is_refused_at_once_while_its_season_s_end_is_in_hand(
    tmp_path, kind, stage,
):
    """Season 3's completion, its cancellation or its abort waits on the queue; for the
    completion, the season has moved to pending completion, as it has by then. Cancelling Pro is
    refused at once, naming the season's end and its job, ahead of the refusal of a season no
    longer ongoing: nothing is asked, nothing unarmed, Pro and its rounds stand, and one refusal
    line is written."""
    league = await ongoing_league(tmp_path)
    await league.write("UPDATE seasons SET stage = ? WHERE id = ?", stage, SEASON_ID)
    job = await seed_season_end(league.db_path, kind)
    rounds = await _statuses(league)

    interaction = await _asked(league)

    assert reply(interaction) == SEASON_END_IN_HAND[kind].format(job=job)
    assert len(_refusal_lines(league)) == 1
    assert await cancellation_changes(league) == []
    assert league.unarmed == []
    assert await _division(league) == "ACTIVE"
    assert await _statuses(league) == rounds


# ── The checks ──────────────────────────────────────────────────────────────────────


async def _nothing(_league: Any) -> None:
    return None


async def _no_season(league: Any) -> None:
    await league.write("UPDATE seasons SET status = 'SETUP', stage = 'PLACEMENTS' WHERE id = ?",
                       SEASON_ID)


async def _pending_completion(league: Any) -> None:
    await league.write("UPDATE seasons SET stage = 'PENDING_COMPLETION' WHERE id = ?", SEASON_ID)


async def _archived(league: Any) -> None:
    league.bot.season_service.assert_season_mutable = AsyncMock(
        side_effect=SeasonImmutableError("Season 3 is archived and cannot be modified.")
    )


async def _already_cancelled(league: Any) -> None:
    await league.write("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", PRO)


ONLY_ONGOING = "❌ `/division cancel` is available only while the season is ongoing."

#: Each refusal at the command, before any panel is offered: what sets it up, the name typed, and
#: today's reply.
_PRESS_REFUSALS = {
    "no season": (_no_season, "Pro", ONLY_ONGOING),
    "pending completion": (_pending_completion, "Pro", ONLY_ONGOING),
    "archived": (_archived, "Pro",
                 "❌ This season is archived (COMPLETED) and cannot be modified."),
    "unknown": (_nothing, "Nope", "❌ Division `Nope` not found."),
    "already cancelled": (_already_cancelled, "pro",
                          "❌ Division **Pro** is already cancelled."),
}


@pytest.mark.parametrize("case", sorted(_PRESS_REFUSALS))
async def test_the_command_is_refused_at_once_in_today_s_words(tmp_path, case):
    setup, name, text = _PRESS_REFUSALS[case]
    league = await ongoing_league(tmp_path, attendance=True)
    await setup(league)
    before = await _statuses(league)

    interaction = await _asked(league, name)

    assert not offered_a_panel(interaction)
    assert reply(interaction) == text
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert await cancellation_changes(league) == []
    await run_queue(league.bot)
    assert league.unarmed == []
    assert await _statuses(league) == before
    assert [league.texts(cid) for cid in _PRO_POSTS] == [[], [], [], []]


# ── What it does ────────────────────────────────────────────────────────────────────


async def test_a_raced_round_keeps_its_results_and_its_status(tmp_path):
    league = await ongoing_league(tmp_path)
    await _asked(league)

    await _done(league)

    assert await _statuses(league) == {
        round_id(PRO, 1): "FINAL", round_id(PRO, 2): "AWAITING_REPORT_VERDICTS",
        R3: "CANCELLED", R4: "CANCELLED",
    }
    assert await _division(league) == "CANCELLED"


async def test_each_round_called_off_has_its_call_taken_down_and_its_check_in_written(tmp_path):
    league = await ongoing_league(tmp_path, attendance=True)
    await _second_call(league)
    await _asked(league)

    await _done(league)

    taken = [job for job in await _jobs(league) if job["name"] == "take_down_call"]
    assert len(taken) == 2
    assert not (set(CALL_MESSAGES) | set(R4_CALL)) & set(league.channel(PRO_CH.checkin).messages)
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE division_id = ?", PRO) == []
    line = _success_lines(league)[0]
    assert CHECKIN_R3 + CHECKIN_R4 in line


async def test_a_round_whose_call_was_never_posted_is_neither_taken_down_nor_written(tmp_path):
    """Pro's round 3 has its check-in call standing and round 4 has none. Cancelling Pro takes
    round 3's call down and writes its check-in beneath the line; round 4 gets no take-down job
    and no check-in written [ATT-CAN-019, ATT-CAN-027]."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _asked(league)

    await _done(league)

    assert [job["name"] for job in await _jobs(league)].count("take_down_call") == 1
    [line] = _success_lines(league)
    assert CHECKIN_R3 in line
    assert "check-in, Pro, Round 4" not in line


async def test_a_raced_round_s_call_comes_down_with_its_division_and_its_check_in_is_not_written(
    tmp_path,
):
    """Pro's round 2 was raced three days ago and awaits its verdicts, its check-in call, last
    notice and distribution announcement still up; round 3, not yet run, has its call up. Pro is
    cancelled. Both rounds' messages are deleted, round 2's first, and neither call is recorded
    any longer. The log writes round 3's check-in and not round 2's, which the cancellation does
    not call off; round 2 is marked as cleared and its answers are kept."""
    league = await ongoing_league(tmp_path, attendance=True)
    await whole_call_posted(league, R2, RACED_CALL)
    interaction = await _asked(league)

    await _done(league)

    assert await _calls_taken_down(league) == [R2, R3]
    deleted = [mid for kind, cid, mid in league.events
               if kind == "delete" and cid == PRO_CH.checkin]
    assert deleted == [*RACED_CALL, *CALL_MESSAGES]
    assert await _calls_recorded(league) == []
    [line] = _success_lines(league)
    assert CHECKIN_R3 in line and "check-in, Pro, Round 2" not in line
    raced = next(job for job in await _jobs(league) if job["name"] == "take_down_call")
    assert "audit" not in raced["result"]
    assert await _check_in_cleared(league, R2) == 1
    answers = await league.rows(
        "SELECT rsvp_status FROM driver_round_attendance WHERE round_id = ?", R2
    )
    assert [row["rsvp_status"] for row in answers] == ["ACCEPTED"]
    assert (await _statuses(league))[R2] == "AWAITING_REPORT_VERDICTS"
    assert "Not notified" not in reply(interaction)


async def test_a_raced_round_s_call_that_cannot_be_deleted_is_named_once_discarded(tmp_path):
    """Pro's raced round 2 has its check-in call up and Discord refuses to delete its last notice
    (7202); round 3 has its call up. Pro is cancelled: the queue stops at round 2's take-down. A
    league admin discards it: round 3's call still comes down, and the reply's Not notified
    section and the success line name the one message with its link. Round 2's call stays recorded,
    the round is not marked as cleared, and its check-in is still not written to the log."""
    league = await ongoing_league(tmp_path, attendance=True)
    await whole_call_posted(league, R2, RACED_CALL)
    league.undeletable.add(RACED_CALL[1])
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    assert set(CALL_MESSAGES) <= set(league.channel(PRO_CH.checkin).messages)
    await discard_job(league.bot)

    assert (await _change(league))["state"] == "DONE"
    named = ("**Pro** — check-in call: 1 message could not be deleted and must be removed by "
             f"hand (https://discord.test/{PRO_CH.checkin}/{RACED_CALL[1]})")
    assert f"\n⚠️ **Not notified**\n- {named}" in reply(interaction)
    [line] = _success_lines(league)
    assert line.count(f"\n  not notified: {named}") == 1
    assert CHECKIN_R3 in line and "check-in, Pro, Round 2" not in line
    raced = next(job for job in await _jobs(league) if job["name"] == "take_down_call")
    assert "audit" not in raced["result"]
    assert await _calls_recorded(league) == [R2]
    assert await _check_in_cleared(league, R2) == 0


async def test_a_division_with_no_round_left_to_call_off_has_its_standing_call_taken_down(tmp_path):
    """Every round of Pro is over, though Pro has not finished: round 1 is final, round 2 awaits
    its verdicts, and rounds 3 and 4 ended because every session was entered as not held, round
    3's check-in call still up. Pro is cancelled. No round is called off, and round 3's call, last
    notice and announcement are deleted, its check-in, already written when it ended, not written
    again."""
    league = await ongoing_league(tmp_path, attendance=True)
    await league.write(
        "UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id IN (?, ?)", R3, R4
    )
    await _asked(league)

    await _done(league)

    [saved] = [job for job in await _jobs(league) if job["name"] == "apply"]
    assert saved["result"]["called_off"] == []
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CH.checkin).messages)
    assert await _calls_recorded(league) == []
    assert await _check_in_cleared(league, R3) == 1
    [line] = _success_lines(league)
    assert "check-in, Pro" not in line


async def test_a_take_down_discarded_with_its_round_is_not_planned_again_with_the_division(tmp_path):
    """Pro's round 4 has its check-in call up and Discord refuses to delete it (7101). Round 4 is
    cancelled with `/round cancel`, and a league admin discards its take-down, so the call stands
    and stays recorded. Pro is then cancelled, Discord still refusing: only round 3's call is
    taken down, the queue does not stop, and the reply names no check-in call."""
    league = await ongoing_league(tmp_path, attendance=True)
    await whole_call_posted(league, R4, R4_CALL)
    league.undeletable.add(R4_CALL[0])
    await cancel_round(league, "Pro", 4)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    await discard_job(league.bot)
    assert await _stopped_at(league) is None

    interaction = await _asked(league)
    await _done(league)

    assert await _calls_taken_down(league) == [R3]
    assert await _calls_recorded(league) == [R4]
    assert R4_CALL[0] in league.channel(PRO_CH.checkin).messages
    assert "check-in call" not in reply(interaction)


async def test_a_forecast_up_is_deleted_after_the_division_s_note(tmp_path):
    """Weather is on and Pro's round 3 has its Phase 1 forecast (8101) up. Pro is cancelled: its
    forecast channel is sent the division's note, then 8101 is deleted and no longer recorded,
    before the calendar is posted again. Nothing is left to delete by hand."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    interaction = await _asked(league)

    await _done(league)

    in_forecasts = [(kind, mid) for kind, cid, mid in league.events if cid == PRO_CH.forecast]
    assert [kind for kind, _mid in in_forecasts] == ["send", "delete"]
    assert in_forecasts[1] == ("delete", 8101)
    assert await league.rows("SELECT * FROM forecast_messages") == []
    names = [job["name"] for job in await _jobs(league)]
    assert names.index("notify_forecast") < names.index("delete_forecast") < names.index(
        "post_calendar")
    assert "Not notified" not in reply(interaction)


async def test_a_forecast_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named(
    tmp_path,
):
    """Weather is on, Pro's round 3 has its Phase 1 forecast (8101) up, and Discord refuses to
    delete it. Pro is cancelled: its note is posted, then the queue stops at the deletion, before
    the calendar. A league admin discards it: the calendar is posted, and the reply's Not notified
    section and the success line each name the forecast once, to delete by hand, with its link."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    league.undeletable.add(8101)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "delete_forecast"
    assert len(league.texts(PRO_CH.forecast)) == 1
    assert league.texts(PRO_CH.calendar) == []
    await discard_job(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert len(league.texts(PRO_CH.calendar)) == 1
    named = ("**Pro** — forecast: 1 message could not be deleted and must be removed by hand "
             f"(https://discord.com/channels/{SERVER_ID}/{PRO_CH.forecast}/8101)")
    assert reply(interaction).count(f"- {named}") == 1
    assert f"\n⚠️ **Not notified**\n- {named}" in reply(interaction)
    [line] = _success_lines(league)
    assert line.count(f"\n  not notified: {named}") == 1


@pytest.mark.parametrize("status, not_held", [
    pytest.param("AWAITING_REPORT_VERDICTS", 0, id="raced"),
    pytest.param("CANCELLED", 1, id="ended as not held"),
])
async def test_a_past_mystery_round_s_notice_deleted_with_its_division_still_reads_as_given(
    tmp_path, status, not_held,
):
    """Weather is on and Pro's round 2, a mystery round, started six hours ago with its notice
    (8100) still up: it was raced, its results in and its verdicts awaited, or it ended because
    every session was entered as not held. Pro is cancelled: the notice is deleted and no longer
    recorded, but stays marked as given, so `/season status` reads both the notice and its
    clean-up as done, rather than the notice as passed over."""
    from leaguebot.core.services.seasons.season_progress import build_season_status

    league = await ongoing_league(tmp_path, weather=True)
    await league.write(
        "UPDATE rounds SET status = ?, not_held = ?, scheduled_at = ? WHERE id = ?", status,
        not_held, (league.clock.now - timedelta(hours=6)).astimezone(timezone.utc).isoformat(), R2,
    )
    await posted_forecast(league, R2, 0, 8100)
    await _asked(league)

    await _done(league)

    assert 8100 not in league.channel(PRO_CH.forecast).messages
    assert await league.rows("SELECT * FROM forecast_messages") == []
    [row] = await league.rows("SELECT mystery_notice_given FROM rounds WHERE id = ?", R2)
    assert row["mystery_notice_given"] == 1
    league.bot.round_jobs.get_queued_runs_for_rounds.return_value = {}
    told = await build_season_status(
        league.db_path, league.bot.round_jobs, now=league.clock.now,
        round_progress_read=league.bot.round_progress_read,
        round_leads_read=league.bot.round_leads_read,
    )
    assert module_line(round_block(told, "Pro", 2), FORECASTS) == (
        f"{FORECASTS} — {DONE} Mystery notice done · {DONE} Clean-up done"
    )


async def test_the_division_is_told_in_the_division_s_words(tmp_path):
    league = await ongoing_league(tmp_path, weather=True, results=True, attendance=True)
    await _asked(league)

    await _done(league)

    assert league.texts(PRO_CH.checkin) == [
        "<@&801>\n📢 **Division Cancelled: Pro**\nThis division has been cancelled. There are no "
        "further check-ins to answer."
    ]
    assert league.texts(PRO_CH.forecast) == [
        "📢 **Division Cancelled: Pro**\nNo further weather forecasts will be posted for this "
        "division."
    ]
    assert league.texts(PRO_CH.results) == [
        "📢 **Division Cancelled: Pro**\nNo further results will be posted for this division."
    ]


async def test_the_jobs_run_in_today_s_order(tmp_path):
    league = await ongoing_league(tmp_path, weather=True, results=True, attendance=True)
    await _second_call(league)
    await _asked(league)

    await _done(league)

    assert [job["name"] for job in await _jobs(league)] == [
        "unarm", "apply", "notify_checkin", "take_down_call", "take_down_call",
        "notify_forecast", "notify_results", "post_calendar", "delete_replaced", "close",
    ]
    deleted = [mid for kind, cid, mid in league.events
               if kind == "delete" and cid == PRO_CH.checkin]
    assert deleted == list(CALL_MESSAGES) + list(R4_CALL)
    sent = [cid for kind, cid, _mid in league.events if kind == "send"]
    assert sent == [PRO_CH.checkin, PRO_CH.forecast, PRO_CH.results, PRO_CH.calendar]


async def test_a_division_cancelled_reposts_in_order(tmp_path):
    """Every module is on, pictures off. Pro's round 1 is raced: its standings stand in the
    standings channel and Pro's attendance sheet in its attendance channel; round 3's check-in call
    stands. Pro is cancelled. Pro is told, and its tables posted again, in this order: the
    check-in notice and the call taken down; the sheet posted again, then the old sheet deleted;
    the forecast note; the results note; round 1's standings posted again, then the old standings
    deleted; then the calendar. The old sheet and the old standings are gone."""
    league = await ongoing_league(tmp_path, weather=True, results=True, attendance=True)
    await tables_posted(league)
    await _asked(league)

    await _done(league)

    names = [job["name"] for job in await _jobs(league)]
    assert [name for i, name in enumerate(names) if i == 0 or names[i - 1] != name] == [
        "unarm", "apply", "notify_checkin", "take_down_call", "redraw_sheet", "delete_replaced",
        "notify_forecast", "notify_results", "redraw_standings", "delete_message",
        "post_calendar", "delete_replaced", "close",
    ]
    sent = [cid for kind, cid, _mid in league.events if kind == "send"]
    assert [cid for i, cid in enumerate(sent) if i == 0 or sent[i - 1] != cid] == [
        PRO_CH.checkin, PRO_CH.attendance, PRO_CH.forecast, PRO_CH.results, PRO_CH.standings,
        PRO_CH.calendar,
    ]
    assert SHEET_POSTED[PRO] not in league.channel(PRO_CH.attendance).messages
    assert STANDINGS_POSTED[PRO] not in league.channel(PRO_CH.standings).messages


#: The channel a module of the test's own plans deleted first of all after the save.
_ITS_CHANNEL = 4242


async def test_a_subscriber_s_planned_steps_are_planned_in_the_save_in_order(tmp_path):
    """A module of the test's own signs up to the rounds called off, after results and
    attendance, and plans a channel deleted ahead of every notice and, for Pro, round 4's call
    taken down after Pro's check-in notice. Cancelling Pro, it is handed the save's own connection,
    on which it reads round 3 already called off before the save commits, and every round of Pro in
    round order, each with its division: rounds 1 and 2, raced, marked as not called off, and
    rounds 3 and 4, which the save calls off, marked called off. Once the
    save is done its steps stand where it placed them: the channel's deletion straight after the
    save, then Pro's check-in notice, attendance's own take-down of round 3's call, the module's
    take-down of round 4's, then the forecast and results notes, the calendar and the close."""
    from leaguebot.core.models.cancellation import CalledOffSteps
    from leaguebot.framework.models.change import PlannedStep

    league = await ongoing_league(tmp_path)
    seen: list[tuple[str, list[tuple[int, int, str, bool]]]] = []
    # Round 3's status as the connection handed in reads it. Only the save's own connection
    # sees the round called off before the save commits.
    read_in_the_save: list[str] = []

    async def plans(db, scope, rounds):
        cursor = await db.execute("SELECT status FROM rounds WHERE id = ?", (R3,))
        read_in_the_save.append((await cursor.fetchone())[0])
        seen.append((scope, [(each.round_id, each.division_id, each.division_name,
                              each.called_off) for each in rounds]))
        return CalledOffSteps(
            first=(PlannedStep("delete_channel", {
                "channel_id": _ITS_CHANNEL, "round_id": R4, "what": "test channel",
                "reason": "Division cancelled", "division_name": "Pro", "round_number": 4,
            }),),
            with_division={PRO: (PlannedStep("take_down_call", {
                "division_id": PRO, "division_name": "Pro", "season_id": SEASON_ID,
                "round_id": R4, "round_number": 4,
            }),)},
        )

    league.bot.rounds_called_off.subscribe(plans)
    await _asked(league)

    await _run_through(league, "apply")

    jobs = await _jobs(league)
    [saved] = [job for job in jobs if job["name"] == "apply"]
    assert saved["result"]["called_off"] == [R3, R4]
    assert seen == [("division", [(round_id(PRO, number), PRO, "Pro", number in (3, 4))
                                  for number in (1, 2, 3, 4)])]
    assert read_in_the_save == ["CANCELLED"]
    assert [job["name"] for job in jobs] == [
        "unarm", "apply", "delete_channel", "notify_checkin", "take_down_call", "take_down_call",
        "notify_forecast", "notify_results", "post_calendar", "close",
    ]
    assert json.loads(jobs[2]["payload"])["channel_id"] == _ITS_CHANNEL
    assert [json.loads(job["payload"])["round_id"] for job in jobs[4:6]] == [R3, R4]


async def test_the_save_hands_the_division_to_the_notices_hook(tmp_path):
    """Pro is cancelled. Inside the save, on the save's own connection, the hook the modules'
    notices are planned through is called once, handed the division scope and Pro: its id, name
    and season."""
    league = await ongoing_league(tmp_path)
    handed = notices_handed(league)
    await _asked(league)

    await _done(league)

    assert handed == [
        ("division", {"division_id": PRO, "division_name": "Pro", "season_id": SEASON_ID}, True)
    ]


async def test_every_round_of_the_division_loses_its_timed_work(tmp_path):
    league = await ongoing_league(tmp_path)
    await _asked(league)

    await _done(league)

    assert sorted(league.unarmed) == [round_id(PRO, n) for n in range(1, 5)]
    assert (await _jobs(league))[0]["name"] == "unarm"


async def test_the_unarming_removes_the_division_s_rounds_in_one_pass(tmp_path):
    """Pro's four rounds lose their timed work in one call to the scheduler, handed every round
    of the division, read before anything is removed; no round is removed on its own and the
    season-end job is not asked for."""
    league = await ongoing_league(tmp_path)
    await _asked(league)

    await _run_through(league, "unarm")

    round_jobs = league.bot.round_jobs
    round_jobs.cancel_round.assert_not_called()
    assert round_jobs.cancel_rounds.call_count == 1
    call = round_jobs.cancel_rounds.call_args
    assert sorted(call.args[0]) == [round_id(PRO, n) for n in range(1, 5)]
    assert call.kwargs.get("season_end", False) is False


#: The job that, straight after the save, removes the timers a round called off earlier still
#: keeps (#757).
UNARM_CALLED_OFF = "unarm_called_off"


@pytest.mark.parametrize("not_held", [
    pytest.param(False, id="called_off", marks=pytest.mark.xfail(
        strict=True, reason="#1206: a called-off round still keeps weather's Phase 1 timer")),
    pytest.param(True, id="not_held"),
])
async def test_a_division_cancelled_after_one_of_its_rounds_leaves_that_round_s_kept_timers_alone(
    tmp_path, not_held,
):
    """Pro's round 4 is already cancelled: called off by `/round cancel`, so it keeps its
    check-in call and start timers to post its notices; or ended cancelled because every session
    was entered as not held, keeping its clean-ups. Pro is then cancelled. A round called off is
    left out of the removal before the save, and its kept timers are removed by a job of their own
    straight after the save, never before it; a not-held round loses its timed work before the
    save with the other rounds, as today, and no such job is planned."""
    from tests.support.round_jobs import KEPT_WHEN_CALLED_OFF

    league = await ongoing_league(tmp_path)
    await league.write(
        "UPDATE rounds SET status = 'CANCELLED', not_held = ? WHERE id = ?", int(not_held), R4,
    )
    await _asked(league)

    await _run_through(league, "apply")

    first_pass = league.bot.round_jobs.cancel_rounds.call_args.args[0]
    assert league.unarmed_with == []
    if not_held:
        assert sorted(first_pass) == [round_id(PRO, n) for n in range(1, 5)]
    else:
        assert sorted(first_pass) == [round_id(PRO, n) for n in range(1, 4)]

    await _done(league)

    names = [job["name"] for job in await _jobs(league)]
    if not_held:
        assert UNARM_CALLED_OFF not in names
        league.bot.round_jobs.cancel_round.assert_not_called()
    else:
        assert names[:3] == ["unarm", "apply", UNARM_CALLED_OFF]
        assert league.unarmed_with == [(R4, {"only": KEPT_WHEN_CALLED_OFF})]


async def test_the_wind_down_follows_as_a_change_of_its_own(tmp_path):
    league = await ongoing_league(tmp_path)
    await league.write("UPDATE seasons SET stage = 'ONGOING_PLACEMENTS' WHERE id = ?", SEASON_ID)
    await _am_finished(league)
    await _asked(league)

    await _run_through(league, "apply")
    wind_downs = [row for row in await change_rows(league.db_path) if row["kind"] == WIND_DOWN]
    assert len(wind_downs) == 1

    await run_queue(league.bot)
    assert (await league.season())["stage"] == "PENDING_COMPLETION"


async def test_a_discarded_save_cancels_nothing(tmp_path):
    """The save stops on a fault after Pro's timed work came off. A league admin's Discard is
    refused, saying Pro's rounds would be left with no timed work; the queue stays stopped at the
    save, nothing is cancelled and nothing posted. Once the fault is lifted, Retry cancels Pro."""
    league = await ongoing_league(tmp_path, attendance=True)
    interaction = await _asked(league)
    with _failing("cancel_division_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        discarding = await discard_job(league.bot)

        assert CANNOT_DISCARD in reply(discarding)
        assert await _stopped_at(league) == "apply"
        assert CANCELLED not in reply(interaction)
        assert await _division(league) == "ACTIVE"
        assert (await _statuses(league))[R3] == "NOT_RUN"
        assert _success_lines(league) == []
        assert [league.texts(cid) for cid in _PRO_POSTS] == [[], [], [], []]

    await retry_job(league.bot)

    assert CANCELLED in reply(interaction)
    assert await _division(league) == "CANCELLED"
    assert (await _statuses(league))[R3] == "CANCELLED"
    assert len(_success_lines(league)) == 1


async def test_a_discarded_unarming_cancels_nothing(tmp_path):
    league = await ongoing_league(tmp_path, attendance=True)
    league.bot.round_jobs.cancel_rounds = MagicMock(
        side_effect=RuntimeError("the job store is locked")
    )
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "unarm"
    await discard_job(league.bot)

    assert UNARM_DISCARDED in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert await _division(league) == "ACTIVE"
    assert (await _statuses(league))[R3] == "NOT_RUN"
    assert (await _statuses(league))[R4] == "NOT_RUN"
    assert await _round_audits(league) == []
    assert _success_lines(league) == []
    assert [league.texts(cid) for cid in _PRO_POSTS] == [[], [], [], []]


async def test_a_discarded_calendar_repost_names_calendar_sync_while_the_season_is_raced(tmp_path):
    """Discord refuses Pro's calendar repost after the division is cancelled, and a league admin
    discards it. The reply and the success line name it with the fix that works: run
    `/division calendar-sync`, which is refused once the season is no longer being raced."""
    league = await ongoing_league(tmp_path)
    league.channel(PRO_CH.calendar).send_fails = http_error(discord.Forbidden, status=403,
                                                            text="Missing Access")
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_calendar"
    await discard_job(league.bot)

    assert CANCELLED in reply(interaction)
    assert CALENDAR_DISCARDED in reply(interaction)
    [line] = _success_lines(league)
    assert f"\n  not notified: {CALENDAR_DISCARDED}" in line


async def test_a_round_s_cancellation_queued_first_runs_first_and_the_division_s_then_calls_off_the_rest(
    tmp_path,
):
    league = await ongoing_league(tmp_path, attendance=True)
    # Am's round 3's check-in call stands, so its cancellation posts the check-in notice at once.
    await league.write(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at) VALUES (?, ?, '7201', ?, ?)",
        round_id(AM, 3), AM, str(AM_CH.checkin), league.clock.now.isoformat(),
    )
    league.channel(AM_CH.checkin).seed(7201, "Round 3 check-in")
    league.remove_channel(AM_CH.checkin)
    await cancel_round(league, "Am", 3)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "notify_checkin"
    round_asked = await cancel_round(league, "Pro", 3)
    division_asked = await _asked(league)
    assert not _refusal_lines(league)

    league.restore_channel(AM_CH.checkin)
    await retry_job(league.bot)

    assert "✅ Round **3** in **Pro** cancelled." in reply(round_asked)
    assert CANCELLED in reply(division_asked)
    assert (await _statuses(league))[R3] == "CANCELLED"
    assert (await _statuses(league))[R4] == "CANCELLED"
    assert await _round_audits(league) == ['"NOT_RUN"', '"NOT_RUN"']
    kinds = [row["kind"] for row in await change_rows(league.db_path)
             if row["kind"] in (ROUND_CANCEL_KIND, DIVISION_CANCEL_KIND)]
    assert kinds == [ROUND_CANCEL_KIND, ROUND_CANCEL_KIND, DIVISION_CANCEL_KIND]
    # Every cancellation went through; the wind-down it asked drops itself where not due. Each
    # panel's own notes (its open and its end) are passed over.
    for row in await change_rows(league.db_path):
        if row["kind"].startswith("confirmation."):
            continue
        if row["kind"] in (ROUND_CANCEL_KIND, DIVISION_CANCEL_KIND):
            assert row["state"] == "DONE"
        else:
            assert (row["kind"], row["state"]) in ((WIND_DOWN, "DONE"), (WIND_DOWN, "DROPPED"))


async def test_a_round_with_a_submission_open_is_cancelled_with_its_division_and_nothing_is_refused(
    tmp_path,
):
    """Pro's round 3 waits for its results, its submission open in its channel with nothing
    accepted. /division cancel Pro, queue run: round 3 and Pro are cancelled, nothing is
    refused, and round 3's submission is closed and its channel deleted."""
    league = await ongoing_league(tmp_path)
    await _awaiting_results(league, R3)
    await open_submission(league, R3)
    interaction = await _asked(league)

    await run_queue(league.bot)

    assert (await _statuses(league))[R3] == "CANCELLED"
    assert await _division(league) == "CANCELLED"
    assert _refusal_lines(league) == []
    assert CANCELLED in reply(interaction)
    assert (await _closed(league)).get(R3) is None
    assert [cid for kind, cid, _ in league.events if kind == "delete_channel"] == [
        SUBMISSION_CHANNEL
    ]


# ── A finished division (#439 slice 4b, F1) ────────────────────────────────────────

FINISHED = "❌ Division **Pro** has finished and cannot be cancelled."


async def _pro_finished(league: Any) -> None:
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE division_id = ?", PRO)
    await league.write("UPDATE divisions SET status = 'FINISHED' WHERE id = ?", PRO)


async def test_a_finished_division_is_refused_at_once(tmp_path):
    """Every round of Pro has its results and Pro has finished, while Am still races. Asking to
    cancel Pro is refused at once: nothing is queued, one refusal line is written, and Pro and its
    rounds are left as they were."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _pro_finished(league)
    before = await _statuses(league)

    interaction = await _asked(league, "pro")

    assert reply(interaction) == FINISHED
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert await cancellation_changes(league) == []
    await run_queue(league.bot)
    assert league.unarmed == []
    assert await _division(league) == "FINISHED"
    assert await _statuses(league) == before


async def test_a_division_that_finishes_while_its_cancellation_waits_is_refused_when_it_runs(
    tmp_path,
):
    """Pro's cancellation waits behind Am's round 3 cancellation, stopped at its check-in notice.
    Meanwhile Pro's last results come in and Pro finishes. When the queue goes on, Pro's
    cancellation is refused: the reply says so, Pro stays finished and its rounds untouched."""
    league = await ongoing_league(tmp_path, attendance=True)
    # Am's round 3's check-in call stands, so its cancellation posts the check-in notice at once.
    await league.write(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at) VALUES (?, ?, '7201', ?, ?)",
        round_id(AM, 3), AM, str(AM_CH.checkin), league.clock.now.isoformat(),
    )
    league.channel(AM_CH.checkin).seed(7201, "Round 3 check-in")
    league.remove_channel(AM_CH.checkin)
    await cancel_round(league, "Am", 3)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "notify_checkin"
    interaction = await _asked(league)
    assert len(await cancellation_changes(league)) == 2
    await _pro_finished(league)
    before = await _statuses(league)

    league.restore_channel(AM_CH.checkin)
    await retry_job(league.bot)

    assert FINISHED in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert await _division(league) == "FINISHED"
    assert await _statuses(league) == before
    assert not set(before) & set(league.unarmed)
    assert len(_refusal_lines(league)) == 1
    assert (await _change(league))["state"] == "REFUSED"


# ── While an amendment is applied (#439 slice 4b, F4) ──────────────────────────────

BEING_AMENDED = (
    "⏸️ A round of **Pro** is being amended (job #{job}), so its rounds cannot be cancelled "
    "until that is done. Let that finish, or press Retry or Discard on its notice if it has "
    "stopped."
)


async def _a_day_later(league: Any, rid: int) -> str:
    """Round *rid*'s moment a day later, as `/round amend` takes it."""
    [row] = await league.rows("SELECT scheduled_at FROM rounds WHERE id = ?", rid)
    moment = datetime.fromisoformat(row["scheduled_at"]) + timedelta(days=1)
    return moment.strftime("%Y-%m-%dT%H:%M:%S")


async def _amendment_in_hand(league: Any, how: str) -> int | None:
    """Pro's round 4 moved a day later with `/round amend`, confirmed and in hand on the queue:
    waiting behind Am's round 3 cancellation, stopped at its check-in notice, or stopped at its
    own job removing the round's timed work, which the scheduler refuses. Gives the job it waits
    on, its first not done; None where no amendment is on the queue."""
    if how == "waiting":
        await call_posted(league, AM, 3)
        league.remove_channel(AM_CH.checkin)
        await cancel_round(league, "Am", 3)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "notify_checkin"
    else:
        league.bot.round_jobs.cancel_round = MagicMock(
            side_effect=RuntimeError("job store unavailable")
        )
    await amend_round(league, "Pro", 4, scheduled_at=await _a_day_later(league, R4))
    if how == "stopped":
        await run_queue(league.bot)
    changes = await amendment_changes(league)
    if not changes:
        return None
    steps = await step_rows(league.db_path, changes[0]["id"])
    return next(step["id"] for step in steps if step["done_at"] is None)


@pytest.mark.parametrize("how", [
    pytest.param("waiting", id="waiting behind a stopped job"),
    pytest.param("stopped", id="stopped at its own job"),
])
async def test_a_division_cancel_asked_while_a_round_of_it_is_being_amended_is_refused_at_once(
    tmp_path, how,
):
    """A `/round amend` moving Pro's round 4 a day later has been confirmed and is on the change
    queue, waiting behind a stopped job or stopped at its own. Asking to cancel Pro meanwhile is
    refused at once, naming the job the amendment waits on: nothing is queued, one refusal line is
    written, and Pro and its rounds are left as they were."""
    league = await ongoing_league(tmp_path, attendance=True)
    job = await _amendment_in_hand(league, how)
    before = await _statuses(league)
    unarmed = list(league.unarmed)

    interaction = await _asked(league)

    assert job is not None
    assert reply(interaction) == BEING_AMENDED.format(job=job)
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert [row for row in await cancellation_changes(league)
            if row["kind"] == DIVISION_CANCEL_KIND] == []
    assert league.unarmed == unarmed
    assert await _division(league) == "ACTIVE"
    assert await _statuses(league) == before


async def test_a_division_that_finishes_after_its_check_is_refused_by_the_save_on_a_retry(
    tmp_path,
):
    """Pro's cancellation passed its check and removed the timed work, and its save failed, so the
    queue stopped at the save. Meanwhile Pro's last results come in and Pro finishes. On Retry the
    save itself refuses: the reply says Pro has finished, Pro stays finished, its rounds keep the
    statuses they had, one refusal line is written and no wind-down is asked."""
    league = await ongoing_league(tmp_path, attendance=True)
    interaction = await _asked(league)
    with _failing("cancel_division_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
    await _pro_finished(league)
    before = await _statuses(league)

    await retry_job(league.bot)

    assert FINISHED in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert await _division(league) == "FINISHED"
    assert await _statuses(league) == before
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert _success_lines(league) == []
    assert [row for row in await change_rows(league.db_path) if row["kind"] == WIND_DOWN] == []



# ── A refused save arms the rounds again (#439 slice 8, F2) ─────────────────────────

REARM_KIND = "season.round.rearm"
REARMING_ROUNDS = (
    "The timed work of its rounds still to be run, removed for the cancellation, is being armed "
    "again as it stood: round 3 in **Pro**, round 4 in **Pro**."
)


async def _rearmings(league: Any) -> list[dict[str, Any]]:
    """Every re-arming of a round's timed work asked of the queue, in the order asked."""
    return [row for row in await change_rows(league.db_path) if row["kind"] == REARM_KIND]


async def test_a_session_accepted_after_the_check_refuses_the_save_and_arms_again_only_the_rounds_still_to_be_run(
    tmp_path,
):
    """Weather and attendance on. Pro's round 1 is final and round 2 awaits its report verdicts,
    both raced; round 3 awaits its results, its submission open with nothing accepted; round 4,
    still to be run, was due ten minutes ago. `/division cancel Pro` passes its check, but removing
    the timed work fails and stops the queue; meanwhile round 3's submission accepts a session.
    Retried, the removal goes through and the save refuses, naming round 3. Rounds 3 and 4 are
    armed again, each by a change of its own, the reply naming the two; round 4, its moment past,
    has its results submission run at once. Rounds 1 and 2, already raced, have their next-day
    clean-ups armed again alone."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await _awaiting_results(league, R3)
    await open_submission(league, R3)
    await league.write(
        "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
        (league.clock.now - timedelta(minutes=10)).astimezone(timezone.utc).isoformat(), R4,
    )
    interaction = await _asked(league)
    round_jobs = league.bot.round_jobs
    unarming = (round_jobs.cancel_round, round_jobs.cancel_rounds)
    round_jobs.cancel_round = MagicMock(side_effect=RuntimeError("the job store is locked"))
    round_jobs.cancel_rounds = MagicMock(side_effect=RuntimeError("the job store is locked"))
    await run_queue(league.bot)
    assert await _stopped_at(league) == "unarm"
    await accept_session(league, R3)
    before = await _statuses(league)

    round_jobs.cancel_round, round_jobs.cancel_rounds = unarming
    await retry_job(league.bot)

    r1, r2 = round_id(PRO, 1), round_id(PRO, 2)
    assert _accepted(3) in reply(interaction)
    assert REARMING_ROUNDS in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert await _division(league) == "ACTIVE"
    assert await _statuses(league) == before
    [refusal] = _refusal_lines(league)
    assert "\n  timed work being armed again: round 3 in Pro, round 4 in Pro" in refusal
    rearmings = await _rearmings(league)
    assert [row["state"] for row in rearmings] == ["DONE"] * 4
    payloads = {json.loads(row["payload"])["round_id"]: json.loads(row["payload"])
                for row in rearmings}
    assert sorted(payloads) == sorted([r1, r2, R3, R4])
    assert sorted(rid for rid, payload in payloads.items()
                  if payload.get("cleanups_only")) == [r1, r2]
    assert ("cleanups", [r1]) in league.armed
    assert ("cleanups", [r2]) in league.armed
    armed_whole = {rid for which, ids in league.armed if which != "cleanups" for rid in ids}
    assert armed_whole == {R3, R4}
    assert not {rid for which, ids in league.armed if which == "cleanups" for rid in ids} & {
        R3, R4}
    assert run_at_once(round_jobs) == [(R4, "results")]


async def test_a_refused_cancellation_s_reply_gains_the_notices_of_the_forecast_its_re_arming_posts(
    tmp_path, monkeypatch,
):
    """Weather on, Phase 1 five days before a round, and each forecast is drawn with a notice, the
    track's name set smaller. Pro's round 3 awaits its results, its submission open with nothing
    accepted; round 4 is five days and five minutes out. `/division cancel Pro` passes its check
    and removes the rounds' timed work. Ten minutes go by, in which round 4's Phase 1 falls due
    and round 3's submission accepts a session, so the save refuses the cancellation and the bot
    arms the rounds again, posting round 4's forecast at once. The reply says that Pro was not
    cancelled for round 3 and that rounds 3 and 4 are being armed again; once the forecast is
    posted it gains, after a blank line, one "Image notices" section with the forecast's notice,
    linked to the log message holding it, the words above it unchanged
    ([IMG-PST-025, IMG-PST-040])."""
    league = await ongoing_league(tmp_path, weather=True, horizons=(5, 2, 2))
    drawn_with_a_notice(league, monkeypatch)
    await _awaiting_results(league, R3)
    await open_submission(league, R3)
    await league.write(
        "UPDATE rounds SET track_name = 'Silverstone Circuit', scheduled_at = ? WHERE id = ?",
        (league.clock.now + timedelta(days=5, minutes=5)).astimezone(timezone.utc).isoformat(),
        R4,
    )
    interaction = await _asked(league)
    await _run_through(league, "unarm")
    league.clock.advance(minutes=10)
    await accept_session(league, R3)
    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert await _division(league) == "ACTIVE"
    drawn = logged_notices(league.bot.log_channel)
    assert drawn == {forecast_picture(4, 1): TRACK_NOTICE}
    section = linked_section(league.bot.log_channel, drawn)
    words, *noted = followup_edits(interaction)
    assert _accepted(3) in words and words.endswith(REARMING_ROUNDS), words
    assert noted == [f"{words}\n\n{section}"]


async def test_a_session_accepted_after_the_check_refuses_the_save_and_arms_the_clean_ups_of_a_round_that_ended_cancelled_as_not_held(
    tmp_path,
):
    """Pro's round 1 is final; round 2 ended cancelled because every session was entered as not
    held, its next-day clean-ups armed; round 3 was called off; round 4 awaits its results, its
    submission open with nothing accepted. `/division cancel Pro` passes its check and its
    unarming removes the timed work of every round; a session is then accepted on round 4's
    submission, so the save refuses. Round 2 has one clean-ups-only re-arming asked, which runs
    and arms its next-day clean-ups again; round 4 is armed in full; round 3, called off, is left
    alone; and the reply names round 4 alone as armed again."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    r1, r2 = round_id(PRO, 1), round_id(PRO, 2)
    await league.write("UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = ?", r2)
    await league.write("UPDATE rounds SET status = 'CANCELLED', not_held = 0 WHERE id = ?", R3)
    await _awaiting_results(league, R4)
    await open_submission(league, R4)
    interaction = await _asked(league)
    await _run_through(league, "unarm")
    assert {r2, R4} <= set(league.unarmed)
    await accept_session(league, R4)
    before = await _statuses(league)

    await run_queue(league.bot)

    assert _accepted(4) in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert ("The timed work of its rounds still to be run, removed for the cancellation, is "
            "being armed again as it stood: round 4 in **Pro**.") in reply(interaction)
    assert await _division(league) == "ACTIVE"
    assert await _statuses(league) == before
    [refusal] = _refusal_lines(league)
    assert "\n  timed work being armed again: round 4 in Pro" in refusal
    rearmings = await _rearmings(league)
    assert [row["state"] for row in rearmings] == ["DONE"] * len(rearmings)
    payloads = [json.loads(row["payload"]) for row in rearmings]
    assert sorted(payload["round_id"] for payload in payloads) == [r1, r2, R4]
    [round_2] = [payload for payload in payloads if payload["round_id"] == r2]
    assert round_2.get("cleanups_only") is True
    assert ("cleanups", [r2]) in league.armed
    armed_whole = {rid for which, ids in league.armed if which != "cleanups" for rid in ids}
    assert armed_whole == {R4}
    assert R3 not in {rid for _which, ids in league.armed for rid in ids}


# ── An open submission (#439 slice 4b, amendment A, A2) ─────────────────────────────

#: A second submission channel, for round 4.
R4_SUBMISSION = SUBMISSION_CHANNEL + 1


def _accepted(number: int, channel_id: int = SUBMISSION_CHANNEL) -> str:
    return (f"❌ Cannot cancel **Pro** — results have already been accepted in the submission "
            f"channel of round {number} (<#{channel_id}>), and cancelling would lose them.")


async def _closed(league: Any) -> dict[int, int]:
    rows = await league.rows("SELECT round_id, closed FROM round_submission_channels")
    return {row["round_id"]: row["closed"] for row in rows}


@pytest.mark.parametrize("when", ["at ask", pytest.param("at run")])
async def test_a_division_with_a_round_whose_submission_has_accepted_results_is_refused_naming_the_round(
    tmp_path, when,
):
    """Pro's round 3 waits for its results, and its open submission (channel 690) has accepted
    a session's results. `/division cancel Pro` asked then, or asked while the queue stands
    stopped and the session accepted while it waits: it is refused, naming round 3 and its
    channel, with one ⛔ line; Pro and its rounds are left as they were and its submission
    stays open."""
    league = await ongoing_league(tmp_path, attendance=True)

    async def _accepted_in_round_3() -> None:
        await _awaiting_results(league, R3)
        await open_submission(league, R3)
        await accept_session(league, R3)

    if when == "at ask":
        await _accepted_in_round_3()
        before = await _statuses(league)
        interaction = await _asked(league)
        assert reply(interaction) == _accepted(3)
        assert await cancellation_changes(league) == []
    else:
        await call_posted(league, AM, 3)
        league.remove_channel(AM_CH.checkin)
        await cancel_round(league, "Am", 3)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "notify_checkin"
        interaction = await _asked(league)
        await _accepted_in_round_3()
        before = await _statuses(league)
        league.restore_channel(AM_CH.checkin)
        await retry_job(league.bot)
        assert _accepted(3) in reply(interaction)
        assert CANCELLED not in reply(interaction)
        assert (await _change(league))["state"] == "REFUSED"

    assert len(_refusal_lines(league)) == 1
    assert await _division(league) == "ACTIVE"
    assert await _statuses(league) == before
    assert not set(before) & set(league.unarmed)
    assert await _closed(league) == {R3: 0}


async def test_a_division_with_a_round_in_its_review_is_refused(tmp_path):
    """Pro's round 2 is in its penalty review: its results accepted, its submission channel
    (690) still open for the review. `/division cancel Pro` is refused until the review is
    finished, naming round 2 and its channel, with one ⛔ line; nothing is queued, and Pro,
    round 2 and its submission are left as they were."""
    league = await ongoing_league(tmp_path, attendance=True)
    r2 = round_id(PRO, 2)
    await open_submission(league, r2)
    await league.write(
        "UPDATE round_submission_channels SET in_penalty_review = 1 WHERE round_id = ?", r2
    )
    await accept_session(league, r2)
    before = await _statuses(league)

    interaction = await _asked(league)

    assert reply(interaction) == _accepted(2)
    assert len(_refusal_lines(league)) == 1
    assert await cancellation_changes(league) == []
    await run_queue(league.bot)
    assert await _division(league) == "ACTIVE"
    assert await _statuses(league) == before
    assert (await _statuses(league))[r2] == "AWAITING_REPORT_VERDICTS"
    assert await _closed(league) == {r2: 0}


async def test_a_division_with_two_rounds_whose_submissions_have_accepted_results_is_refused_naming_the_lowest(
    tmp_path,
):
    """Pro's two rounds after round 2 both wait for their results, and each open submission has
    accepted a session's results. Their numbers are swapped, so that the round numbered 3 has the
    higher id, and its submission (691) is recorded after the other's (690): neither the order of
    the ids nor the order recorded leads to it. `/division cancel Pro` is refused at once naming
    round 3, the lowest-numbered, and its channel 691, with one ⛔ line; nothing is queued, and
    Pro, its rounds and both submissions are left as they were."""
    league = await ongoing_league(tmp_path, attendance=True)
    await league.write(
        "UPDATE rounds SET round_number = 7 - round_number WHERE id IN (?, ?)", R3, R4
    )
    for rid, channel_id in ((R3, SUBMISSION_CHANNEL), (R4, R4_SUBMISSION)):
        await _awaiting_results(league, rid)
        await open_submission(league, rid, channel_id=channel_id)
        await accept_session(league, rid)
    assert await league.rows(
        "SELECT round_number FROM rounds WHERE id IN (?, ?) ORDER BY id", R3, R4
    ) == [{"round_number": 4}, {"round_number": 3}]
    before = await _statuses(league)

    interaction = await _asked(league)

    assert reply(interaction) == _accepted(3, R4_SUBMISSION)
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert await cancellation_changes(league) == []
    await run_queue(league.bot)
    assert league.unarmed == []
    assert await _division(league) == "ACTIVE"
    assert await _statuses(league) == before
    assert await _closed(league) == {R3: 0, R4: 0}


async def test_each_closed_submission_s_channel_is_deleted_in_round_order_first_after_the_save(
    tmp_path,
):
    """Pro's rounds 3 and 4 both wait for their results, each with an open submission that has
    accepted nothing (channels 690 and 691). `/division cancel Pro`, the queue run: both
    submissions are closed in the save, and the two jobs straight after it delete round 3's
    channel, then round 4's, before any notice is posted."""
    league = await ongoing_league(tmp_path, attendance=True)
    for rid, channel_id in ((R3, SUBMISSION_CHANNEL), (R4, R4_SUBMISSION)):
        await _awaiting_results(league, rid)
        await open_submission(league, rid, channel_id=channel_id)
    interaction = await _asked(league)

    await _done(league)

    assert await _closed(league) == {}
    jobs = await _jobs(league)
    names = [job["name"] for job in jobs]
    after_save = names.index("apply") + 1
    assert names[after_save:after_save + 2] == ["delete_channel", "delete_channel"]
    assert [json.loads(job["payload"])["channel_id"]
            for job in jobs[after_save:after_save + 2]] == [SUBMISSION_CHANNEL, R4_SUBMISSION]
    deleted = [cid for kind, cid, _ in league.events if kind == "delete_channel"]
    assert deleted == [SUBMISSION_CHANNEL, R4_SUBMISSION]
    first_send = next(i for i, event in enumerate(league.events) if event[0] == "send")
    last_delete = max(i for i, event in enumerate(league.events) if event[0] == "delete_channel")
    assert last_delete < first_send
    assert CANCELLED in reply(interaction)


async def test_a_submission_channel_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named(
    tmp_path,
):
    """Pro's rounds 3 and 4 both wait for their results, each with an open submission that has
    accepted nothing (channels 690 and 691), and Discord refuses to delete round 3's. `/division
    cancel Pro`, the queue run: it stops at that deletion, Pro already cancelled and both
    submissions closed. A league admin discards the job: round 4's channel is still deleted, and
    the reply's Not notified section and the success line name round 3's channel to delete by
    hand, in the words `/round cancel` uses."""
    league = await ongoing_league(tmp_path, attendance=True)
    for rid, channel_id in ((R3, SUBMISSION_CHANNEL), (R4, R4_SUBMISSION)):
        await _awaiting_results(league, rid)
        await open_submission(league, rid, channel_id=channel_id)
    league.channel(SUBMISSION_CHANNEL).delete_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "delete_channel"
    assert await _division(league) == "CANCELLED"
    assert await _closed(league) == {R3: 1, R4: 1}

    await discard_job(league.bot)

    named = (f"**Pro** — results submission channel of round 3: it could not be deleted, and "
             f"a league admin discarded it; delete <#{SUBMISSION_CHANNEL}> by hand")
    assert (await _change(league))["state"] == "DONE"
    assert [cid for kind, cid, _ in league.events if kind == "delete_channel"] == [R4_SUBMISSION]
    assert CANCELLED in reply(interaction)
    assert f"\n⚠️ **Not notified**\n- {named}" in reply(interaction)
    [line] = _success_lines(league)
    assert f"\n  not notified: {named}" in line
