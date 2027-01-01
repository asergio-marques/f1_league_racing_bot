"""Cancelling a round on the change queue (#439, slice 4b).

`/round cancel` checks the season and the names at the command and offers its panel; the act's
button asks the change queue for the round's cancellation. The rest of today's gates are the change
type's check, run when it is asked and again when it runs, in today's words. The timed work is
removed first; one save records the round cancelled with the status it was cancelled from, finishes
its division and moves the season on; then each enabled module's notice, the check-in call's
take-down and the calendar's repost follow as jobs of their own, each of which stops the queue when
it fails; then one closing line, the check-in written beneath it. A second cancellation of the
round, or one while its division's is in hand, is refused at once, naming the job; so is one while
its season's completion, cancellation or abort is in hand (slice 5).

Every test drives the real cog and the real queue through `tests/support/season_league.py`'s
`ongoing_league`, with "now" pinned.
"""
from __future__ import annotations

import contextlib
import importlib
import json
import sqlite3
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from leaguebot.core.models.round import RoundStatus
from leaguebot.core.services.seasons.season_service import SeasonImmutableError
from tests.support.calendar_drawing import CalendarDrawingStub, draw_calendars_with
from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    http_error,
    SERVER_ID,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.season_league import (
    offered_a_panel,
    call_posted,
    AM,
    CALENDAR_MESSAGE,
    CALL_MESSAGES,
    LONG_ANNOUNCEMENT,
    LONG_LAST_NOTICE,
    DIVISION_CANCEL_KIND,
    DIVISIONS,
    OPENING_POSTED,
    PRO,
    ROUND_CANCEL_KIND,
    SEASON_ABORT_KIND,
    SEASON_CANCEL_KIND,
    SEASON_COMPLETE_KIND,
    SEASON_END_IN_HAND,
    SEASON_ID,
    SHEET_POSTED,
    STANDINGS_POSTED,
    SUBMISSION_CHANNEL,
    accept_session,
    amend_round,
    amendment_changes,
    attendance_from_the_database,
    cancel_division,
    cancel_round,
    cancellation_changes,
    long_check_in_posts,
    notes_due,
    notices_handed,
    ongoing_league,
    open_submission,
    opening_posts_up,
    picker_rows,
    posted_forecast,
    plant_picker,
    RENAMED_JOB,
    removed_jobs,
    rename_module_job,
    reply,
    round_id,
    seed_season_end,
    tables_posted,
)

PRO_CH, AM_CH = DIVISIONS[PRO][3], DIVISIONS[AM][3]
R3 = round_id(PRO, 3)
CANCELLED = "✅ Round **3** in **Pro** cancelled."
SUCCESS = "`Admin` (`<@77>`) | /round cancel | Success"
REFUSAL = "⛔ `/round cancel` refused for `Admin` (`<@77>`) — "
ACK = (
    "⏳ Cancelling round 3 in **Pro**. This message will be updated when it is done; if it takes "
    "longer, the log channel will say so. It begins with job #"
)
CHECKIN_AUDIT = (
    "\n  check-in, Pro, Round 3 (Silverstone):"
    "\n    accepted: <@101>"
    "\n    tentative: none"
    "\n    declined: none"
    "\n    no answer: <@102>"
)
#: The same, as the log channel shows it: each mention in code marks.
CHECKIN_LOGGED = CHECKIN_AUDIT.replace("<@101>", "`<@101>`").replace("<@102>", "`<@102>`")
UNARM_DISCARDED = (
    "Nothing was cancelled: round 3 in **Pro** stands as it was. Run `/round cancel` again."
)
CANNOT_DISCARD = (
    "⛔ This job can't be discarded: without it round 3 in **Pro** would be left with no timed "
    "work, neither cancelled nor ever run. Fix what stopped it and press **Retry**."
)
#: How a discarded calendar repost is named, in the reply and beneath the success line (W1).
CALENDAR_DISCARDED = (
    "**Pro** — calendar: the calendar could not be posted, and a league admin discarded it; run "
    "`/division calendar-sync` while the season is still being raced"
)
#: The jobs of a cancellation of Pro's round 3, whose check-in call stands and which nothing else
#: was posted for: the check-in notice and the call's take-down, and no forecast or results note,
#: those being left to the round's kept timers (#757).
ALL_JOBS = ["unarm", "apply", "notify_checkin", "take_down_call", "post_calendar",
            "delete_replaced", "close"]
#: The same, where round 3's Phase 1 forecast stands and its start has passed: the forecast note
#: and the forecast's deletion, and the results and standings notes, are due at once too.
ALL_JOBS_ALL_DUE = ["unarm", "apply", "notify_checkin", "take_down_call", "notify_forecast",
                    "delete_forecast", "notify_results", "notify_standings", "post_calendar",
                    "delete_replaced", "close"]
WIND_DOWN = "season.wind_down"
#: The case of a job discarded under a name of the test's own (`rename_module_job`).
_RENAMED = pytest.param("discarded under another name")
#: Every channel a cancellation in Pro posts in: its check-in, forecast, results and calendar.
_PRO_POSTS = (PRO_CH.checkin, PRO_CH.forecast, PRO_CH.results, PRO_CH.calendar)


# ── Helpers ─────────────────────────────────────────────────────────────────────────



async def _changes(league: Any, kind: str = ROUND_CANCEL_KIND) -> list[dict[str, Any]]:
    return [row for row in await cancellation_changes(league) if row["kind"] == kind]


async def _changes_of(league: Any, rid: int = R3) -> list[dict[str, Any]]:
    """Every cancellation of round *rid* asked of the queue."""
    return [row for row in await _changes(league)
            if json.loads(row["payload"]).get("round_id") == rid]


async def _change(league: Any, rid: int = R3) -> dict[str, Any]:
    """The one cancellation of round *rid* asked of the queue."""
    rows = await _changes_of(league, rid)
    assert len(rows) == 1, rows
    return rows[0]


async def _jobs(league: Any, change: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return await step_rows(league.db_path, (change or await _change(league))["id"])


async def _names(league: Any) -> list[str]:
    return [job["name"] for job in await _jobs(league)]


async def _job(league: Any, name: str) -> dict[str, Any]:
    found = [job for job in await _jobs(league) if job["name"] == name]
    assert len(found) == 1, await _jobs(league)
    return found[0]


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


async def _status(league: Any, rid: int = R3) -> str:
    return (await league.rows("SELECT status FROM rounds WHERE id = ?", rid))[0]["status"]


async def _set_status(league: Any, status: str, rid: int = R3) -> None:
    await league.write("UPDATE rounds SET status = ? WHERE id = ?", status, rid)


async def _awaiting_results(league: Any, rid: int = R3) -> None:
    """Round *rid*'s race time has passed and it waits for its results."""
    await league.write(
        "UPDATE rounds SET status = 'AWAITING_RESULTS', scheduled_at = ? WHERE id = ?",
        (league.clock.now - timedelta(hours=2)).astimezone(timezone.utc).isoformat(), rid,
    )


async def _round_audits(league: Any) -> list[dict[str, Any]]:
    return await league.rows(
        "SELECT old_value, new_value FROM audit_entries WHERE change_type = 'round.status' "
        "AND division_id = ? ORDER BY id", PRO,
    )


def _log_lines(league: Any) -> list[str]:
    return list(league.bot.log_channel.sent)


def _success_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if SUCCESS in line]


def _refusal_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if line.startswith(REFUSAL)]


def _refused(league: Any, cid: int) -> None:
    """Channel *cid* refuses every send, as Discord refusing it would."""
    league.channel(cid).send_fails = http_error(discord.Forbidden, status=403,
                                                text="Missing Access")


def _not_notified(text: str) -> list[str]:
    """The bullets of the reply's "Not notified" section, in order."""
    assert "⚠️ **Not notified**" in text, text
    section = text.split("⚠️ **Not notified**", 1)[1]
    return [line.strip()[2:] for line in section.splitlines() if line.strip().startswith("- ")]


def _everywhere(name: str, new: Any) -> ExitStack:
    """Patch season_service's *name* with *new*, and the change type's own reference to it."""
    stack = ExitStack()
    for module_name in ("leaguebot.core.services.seasons.season_service",
                        "leaguebot.core.services.cancellations.cancellation_changes"):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        if hasattr(module, name):
            stack.enter_context(patch.object(module, name, new))
    return stack


def _failing(name: str) -> ExitStack:
    """season_service's *name* raises, as a fault of the database would."""
    return _everywhere(name, AsyncMock(side_effect=RuntimeError("disk I/O error")))


async def _asked(league: Any, division: str = "Pro", number: int = 3) -> Any:
    interaction = await cancel_round(league, division, number)
    assert not league.errors, league.errors
    return interaction


async def _stopped_blocker(league: Any) -> None:
    """Am's round 3, its check-in call standing, cancelled with Am's check-in channel deleted: the
    queue stops at its notice, and whatever is asked after it waits. (A round whose call is not
    posted is told at its call's moment instead, #757.)"""
    await call_posted(league, AM, 3)
    league.remove_channel(AM_CH.checkin)
    await _asked(league, "Am", 3)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "notify_checkin"


async def _clear_blocker(league: Any) -> None:
    league.restore_channel(AM_CH.checkin)
    await retry_job(league.bot)


# ── The defects ─────────────────────────────────────────────────────────────────────


async def test_a_stop_after_the_round_is_cancelled_still_tells_the_modules_takes_its_call_down_and_reposts_its_calendar_on_restart(
    tmp_path,
):
    """Weather, results and attendance are on, and Pro's round 3 has its check-in call standing,
    its Phase 1 forecast posted (message 8101) and its start an hour past. It is cancelled, and the
    bot stops just after the save. On restart the queue finishes it: the check-in channel gets the
    check-in notice, mentioning nobody and posted silently; the call comes down; the forecast
    channel gets the forecast note and the forecast is deleted; the results and standings channels
    each get their note, silently; the calendar is posted again with the round cancelled; and the
    success line carries the round's check-in."""
    league = await ongoing_league(tmp_path, weather=True, results=True, attendance=True)
    await posted_forecast(league, R3, 1, 8101)
    await notes_due(league)
    await _asked(league)
    await _run_through(league, "apply")
    assert [job["name"] for job in await _jobs(league) if job["done_at"]] == ["unarm", "apply"]

    await league.restart()
    await run_queue(league.bot)

    assert league.texts(PRO_CH.checkin) == [
        "📢 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. There "
        "is no check-in to answer for it, and nobody is charged for it."
    ]
    sent = league.channel(PRO_CH.checkin).send.await_args.kwargs
    assert sent["allowed_mentions"].to_dict() == discord.AllowedMentions.none().to_dict()
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CH.checkin).messages)
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
    assert league.texts(PRO_CH.forecast) == [
        "📢 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. No weather "
        "forecast will be posted for it."
    ]
    assert 8101 not in league.channel(PRO_CH.forecast).messages
    assert league.texts(PRO_CH.results) == [
        "📢 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. No results will "
        "be posted for it."
    ]
    assert league.texts(PRO_CH.standings) == [
        "📢 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. The standings "
        "do not change for it."
    ]
    for cid in (PRO_CH.checkin, PRO_CH.forecast, PRO_CH.results, PRO_CH.standings):
        assert league.channel(cid).send.await_args.kwargs.get("silent") is True
    calendar = league.texts(PRO_CH.calendar)
    assert len(calendar) == 1 and calendar[0].count("— Cancelled") == 1
    lines = _success_lines(league)
    assert len(lines) == 1 and CHECKIN_LOGGED in lines[0]


async def test_a_stop_after_the_timed_work_is_removed_cancels_the_round_on_restart(tmp_path):
    """Attendance and results are on, and Pro's round 3 has its check-in call standing and its
    start an hour past. It is cancelled, and the bot stops once its timed work is removed. On
    restart the round is recorded cancelled from not run, audited once, and the check-in notice
    and the results note are each posted once."""
    league = await ongoing_league(tmp_path, attendance=True)
    await notes_due(league)
    await _asked(league)
    await _run_through(league, "unarm")
    assert league.unarmed == [R3]
    assert await _status(league) == "NOT_RUN"

    await league.restart()
    await run_queue(league.bot)

    assert await _status(league) == "CANCELLED"
    assert await _round_audits(league) == [
        {"old_value": '"NOT_RUN"', "new_value": '"CANCELLED"'}
    ]
    assert len(league.texts(PRO_CH.checkin)) == 1
    assert len(league.texts(PRO_CH.results)) == 1


async def test_cancelling_the_last_outstanding_round_winds_the_season_down_as_a_change_of_its_own_even_across_a_restart(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await league.write("UPDATE seasons SET stage = 'ONGOING_PLACEMENTS' WHERE id = ?", SEASON_ID)
    for number in (2, 4):
        await _set_status(league, "FINAL", round_id(PRO, number))
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE division_id = ?", AM)
    await league.write("UPDATE divisions SET status = 'FINISHED' WHERE id = ?", AM)
    await _asked(league)
    await _run_through(league, "apply")

    wind_downs = [row for row in await change_rows(league.db_path) if row["kind"] == WIND_DOWN]
    assert len(wind_downs) == 1
    assert (await league.season())["stage"] == "ONGOING_PLACEMENTS"

    await league.restart()
    await run_queue(league.bot)

    assert (await league.season())["stage"] == "PENDING_COMPLETION"
    assert all(row["state"] == "DONE" for row in await change_rows(league.db_path))


@pytest.mark.parametrize("status", [
    "NOT_RUN",
    "AWAITING_RESULTS",
])
async def test_the_round_s_audit_records_the_status_it_was_cancelled_from(tmp_path, status):
    league = await ongoing_league(tmp_path)
    if status == "AWAITING_RESULTS":
        await _awaiting_results(league)
    await _asked(league)

    await _done(league)

    assert await _round_audits(league) == [
        {"old_value": json.dumps(status), "new_value": '"CANCELLED"'}
    ]


@pytest.mark.parametrize("refused, job, note, target, other", [
    pytest.param(PRO_CH.forecast, "notify_forecast", "forecast note", "forecast channel",
                 PRO_CH.results, id="forecast"),
    pytest.param(PRO_CH.results, "notify_results", "results note", "results channel",
                 PRO_CH.forecast, id="results"),
    pytest.param(PRO_CH.standings, "notify_standings", "standings note", "standings channel",
                 PRO_CH.results, id="standings"),
])
async def test_a_notice_discord_refuses_stops_the_queue_and_once_discarded_is_named_not_notified(
    tmp_path, refused, job, note, target, other,
):
    """Weather and results are on, and Pro's round 3 has its Phase 1 forecast posted and its start
    an hour past, so its forecast, results and standings notes are all due at its cancellation.
    Discord refuses Pro's forecast note, its results note or its standings note: the queue stops
    at it before the calendar, and the log channel's stop line names it as "posting the forecast
    note for **Pro**", "posting the results note for **Pro**" or "posting the standings note for
    **Pro**". A league admin discards it: the reply's "Not notified" section and the success line
    name the forecast, results or standings channel, and another note and the calendar are still
    posted."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    await notes_due(league)
    _refused(league, refused)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == job
    assert league.texts(PRO_CH.calendar) == []
    [stop] = [line for line in _log_lines(league) if "The queue is stopped at job #" in line]
    assert f"posting the {note} for **Pro**" in stop
    assert "`/round cancel`" in stop
    assert "`Admin` (`<@77>`)" in stop
    assert "failed (Discord refused or failed a request from the bot)" in stop

    await discard_job(league.bot)

    named = f"**Pro** — {target}: the notice could not be posted, and a league admin discarded it"
    assert CANCELLED in reply(interaction)
    assert named in _not_notified(reply(interaction))
    assert len(league.texts(other)) == 1
    assert len(league.texts(PRO_CH.calendar)) == 1
    lines = _success_lines(league)
    assert len(lines) == 1 and f"\n  not notified: {named}" in lines[0]


@pytest.mark.parametrize("module, days", [
    pytest.param("attendance", 0, id="check-in notice"),
    pytest.param("attendance", 91, id="check-in notice, past the deadline"),
    pytest.param("weather", 91, id="forecast note, past the race"),
])
async def test_a_notice_channel_deleted_stops_the_queue_and_goes_through_once_it_is_set_again(
    tmp_path, module, days,
):
    """Pro's round 3, 90 days ahead, has its check-in call or its Phase 1 forecast (8101) standing
    when it is cancelled, so its notice is posted with the cancellation. The channel is gone and the
    queue stops. Set again and retried, at once or *days* on, past the check-in deadline and the
    race, the notice is posted: only one left to its post's own moment is ever too late
    [ATT-CAN-009, WTH-CAN-008]."""
    league = await ongoing_league(tmp_path, **{module: True})
    channel, job = PRO_CH.checkin, "notify_checkin"
    if module == "weather":
        channel, job = PRO_CH.forecast, "notify_forecast"
        await posted_forecast(league, R3, 1, 8101)
    league.remove_channel(channel)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == job

    league.clock.advance(days=days)
    league.restore_channel(channel)
    await retry_job(league.bot)

    assert len(league.texts(channel)) == 1
    [success] = _success_lines(league)
    assert "not notified" not in success
    if not days:  # Discord takes no edit of a reply that old
        assert CANCELLED in reply(interaction)
        assert "Not notified" not in reply(interaction)


@pytest.mark.parametrize("cleared", [
    "retried",
    "discarded",
    _RENAMED,
    "discarded with two left",
    "retried with long notices",
    "discarded with long notices",
])
async def test_a_call_message_discord_will_not_delete_stops_the_queue_keeping_the_call_s_record(
    tmp_path, monkeypatch, cleared,
):
    """Attendance on, and Discord refuses to delete round 3's check-in call (message 7002) as the
    cancellation takes it down: the queue stops at the take-down, the call's record kept.
    Retried once Discord allows it, the call comes down and nothing is named; discarded, the
    reply's Not notified section and the success line name the message to delete by hand, "1
    message could not be deleted and must be removed by hand", with a link to 7002. Either
    way the success line carries round 3's check-in. Discarded under a name of the test's own,
    which core does not know, it is named, and the check-in written, in the same words: core
    reads them from the job's own result, never by its name. Where Discord refuses the call
    (7001) as well, the discard names both: "2 messages could not be deleted and must be removed
    by hand", with a link to 7001 and to 7002.

    Where the call's last notice (7002 and 7012) and reserve announcement (7003 and 7013) each
    stand in two messages, and Discord refuses the last notice's second and the announcement's
    first, the other three come down at once; retried, all five are gone; discarded, the two are
    named in the same words."""
    job = "take_down_call"
    if cleared == "discarded under another name":
        from leaguebot.attendance.services.check_in import check_in_clean_up

        rename_module_job(
            monkeypatch, steps=(check_in_clean_up, "take_down_steps"),
            planner=(check_in_clean_up, "take_down_called_off_on"), old=job,
        )
        job = RENAMED_JOB
    league = await ongoing_league(tmp_path, attendance=True)
    standing = CALL_MESSAGES
    refused = CALL_MESSAGES[:2] if cleared == "discarded with two left" else CALL_MESSAGES[1:2]
    if cleared.endswith("with long notices"):
        standing = await long_check_in_posts(league)
        refused = (LONG_LAST_NOTICE[1], LONG_ANNOUNCEMENT[0])
    league.undeletable.update(refused)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == job
    assert len(await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3)) == 1
    assert set(standing) & set(league.channel(PRO_CH.checkin).messages) == set(refused)

    if cleared.startswith("retried"):
        league.undeletable.clear()
        await retry_job(league.bot)
        assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
        assert not set(standing) & set(league.channel(PRO_CH.checkin).messages)
        assert "Not notified" not in reply(interaction)
    else:
        await discard_job(league.bot)
        counted = "1 message" if len(refused) == 1 else f"{len(refused)} messages"
        links = ", ".join(f"https://discord.test/{PRO_CH.checkin}/{each}" for each in refused)
        named = (f"**Pro** — check-in call: {counted} could not be deleted and must be removed "
                 f"by hand ({links})")
        assert named in _not_notified(reply(interaction))
        assert f"\n  not notified: {named}" in _success_lines(league)[0]
    assert CHECKIN_LOGGED in _success_lines(league)[0]


async def test_a_take_down_stopped_by_a_fault_not_discord_s_still_names_the_call_once_discarded(
    tmp_path, monkeypatch,
):
    """Attendance on, and round 3's take-down of its check-in call stops on a fault of the bot's
    own, not Discord's, before it deletes anything, so its job keeps no list of messages left
    standing. A league admin discards it: the call still stands, so the reply's Not notified
    section and the success line still name the check-in call, its messages counting none and
    linking none: "its messages could not be deleted and must be removed by hand"."""
    from leaguebot.attendance.services.check_in import check_in_clean_up

    async def broken(*_args, **_kwargs):
        raise RuntimeError("the check-in could not be read")

    monkeypatch.setattr(check_in_clean_up, "checkin_record", broken)
    league = await ongoing_league(tmp_path, attendance=True)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    await discard_job(league.bot)

    named = "**Pro** — check-in call: its messages could not be deleted and must be removed by hand"
    assert named in _not_notified(reply(interaction))
    assert f"\n  not notified: {named}" in _success_lines(league)[0]


@pytest.mark.parametrize("cleared", [
    "retried",
    "discarded",
])
async def test_a_forecast_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named(
    tmp_path, cleared,
):
    """Weather is on, Pro's round 3 has its Phase 1 forecast up (message 8101), and Discord
    refuses to delete it as round 3 is cancelled: the forecast note is posted first, then the queue
    stops at the forecast's deletion, before the calendar. Retried once Discord allows it, the
    forecast comes down and nothing is named; discarded, the reply's Not notified section and the
    success line name the forecast to delete by hand, "**Pro** — forecast: 1 message could not
    be deleted and must be removed by hand", with a link to 8101 on the league's server, and the
    calendar is still posted."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    league.undeletable.add(8101)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "delete_forecast"
    assert len(league.texts(PRO_CH.forecast)) == 1
    assert league.texts(PRO_CH.calendar) == []

    if cleared == "retried":
        league.undeletable.clear()
        await retry_job(league.bot)
        assert 8101 not in league.channel(PRO_CH.forecast).messages
        assert "Not notified" not in reply(interaction)
    else:
        await discard_job(league.bot)
        named = ("**Pro** — forecast: 1 message could not be deleted and must be removed by "
                 f"hand (https://discord.com/channels/{SERVER_ID}/{PRO_CH.forecast}/8101)")
        assert named in _not_notified(reply(interaction))
        assert f"\n  not notified: {named}" in _success_lines(league)[0]
    assert CANCELLED in reply(interaction)
    assert len(league.texts(PRO_CH.calendar)) == 1


async def test_a_discarded_deletion_of_an_earlier_forecast_part_is_named(tmp_path):
    """Weather is on, and Pro's round 3 has its Phase 1 forecast up in two parts: 8100 posted
    first, then 8101, the part its record names. Discord deletes 8101 but refuses to delete 8100
    as round 3 is cancelled: the queue stops at that part's deletion, `delete_forecast_part`. A
    league admin discards it: the reply's Not notified section and the success line name the part
    to delete by hand, "**Pro** — forecast: 1 message could not be deleted and must be removed
    by hand", with a link to 8100, and the calendar is still posted."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    await league.write(
        "UPDATE forecast_messages SET message_ids = '[8100, 8101]' WHERE message_id = 8101"
    )
    forecast = league.channel(PRO_CH.forecast)
    forecast.seed(8100, "Phase 1 forecast, first part")
    league.undeletable.add(8100)
    refused = forecast.messages[8100].delete.side_effect

    async def _refusing(*args: Any, **kwargs: Any) -> None:
        if 8100 in league.undeletable:
            raise http_error(discord.Forbidden, status=403, text="Missing Permissions")
        await refused(*args, **kwargs)

    forecast.messages[8100].delete = AsyncMock(side_effect=_refusing)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "delete_forecast_part"
    assert 8101 not in forecast.messages
    assert 8100 in forecast.messages

    await discard_job(league.bot)

    named = ("**Pro** — forecast: 1 message could not be deleted and must be removed by "
             f"hand (https://discord.test/{PRO_CH.forecast}/8100)")
    assert named in _not_notified(reply(interaction))
    assert f"\n  not notified: {named}" in _success_lines(league)[0]
    assert CANCELLED in reply(interaction)
    assert len(league.texts(PRO_CH.calendar)) == 1


@pytest.mark.parametrize(
    ("module", "steps_of", "job"),
    [
        ("attendance", "notify_checkin_steps", "notify_checkin"),
        ("weather", "notify_forecast_steps", "notify_forecast"),
        ("results", "notify_results_steps", "notify_results"),
        pytest.param(
            "results", "notify_results_steps", "notify_standings",
        ),
    ],
    ids=["check-in notice", "forecast note", "results note", "standings note"],
)
async def test_a_notice_stops_where_the_league_s_server_is_not_in_the_cache(
    module: str, steps_of: str, job: str, tmp_path: Any
) -> None:
    """Round 3 (Monza) of Pro is cancelled, and each module's notice job runs while the league's
    server is set up but not in the bot's cache, as just after a restart. The job raises
    GuildUnavailable, so the queue stops on the server and Retry runs it again: it never reports a
    channel that is still there as gone, nor ends as "no channel is set" without having looked."""
    from leaguebot.framework.models.change import GuildUnavailable
    from leaguebot.framework.services.queue.change_types import StepContext
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.seasons.season_service import SeasonService
    from tests.support.cancellation_notice import (
        DIVISION_ID, SEASON_ID, notice_bot, notice_db, notice_module, pro,
    )
    from tests.support.change_queue import in_a_job

    db_path = await notice_db(tmp_path)
    notices = notice_module(module)
    seasons = MagicMock(spec=SeasonService)
    seasons.get_divisions = AsyncMock(return_value=[pro()])
    steps = getattr(notices, steps_of)(modules=MagicMock(spec=ModuleService), seasons=seasons)
    bot = notice_bot(db_path)
    bot.config_service.get_league_server_id = AsyncMock(return_value=1)
    bot.league_settings = bot.config_service
    bot.get_guild = MagicMock(return_value=None)
    ctx = StepContext(
        bot=bot, db_path=db_path, change_id=1, kind="round.cancel", payload={},
        what="cancelling round 3", actor_id=None, actor_name=None, named="Tester", steps=(),
        now=datetime(2026, 10, 1, 12, tzinfo=timezone.utc),
        step_name=job,
        step_payload={
            "division_id": DIVISION_ID, "division_name": "Pro", "season_id": SEASON_ID,
            "round_number": 3, "track_name": "Monza", "scope": "round",
        },
    )

    with in_a_job(), pytest.raises(GuildUnavailable):
        await steps[job].run(ctx)


async def test_a_discarded_check_in_notice_still_has_the_call_taken_down(tmp_path):
    """Discord refuses the check-in notice for Pro's round 3, so the queue stops at it, and a
    league admin discards it. The log channel's stop line names it as "posting the check-in notice
    for **Pro**". The call still comes down whether or not the notice could be posted
    [ATT-CAN-019]: messages 7001-7003 are deleted and the call's record is gone,
    its check-in is still written beneath the success line, and the discarded notice is named."""
    league = await ongoing_league(tmp_path, attendance=True)
    _refused(league, PRO_CH.checkin)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "notify_checkin"
    [stop] = [line for line in _log_lines(league) if "The queue is stopped at job #" in line]
    assert "posting the check-in notice for **Pro**" in stop
    await discard_job(league.bot)

    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CH.checkin).messages)
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
    named = "**Pro** — check-in channel: the notice could not be posted, and a league admin discarded it"
    assert CANCELLED in reply(interaction)
    assert named in _not_notified(reply(interaction))
    [line] = _success_lines(league)
    assert CHECKIN_LOGGED in line
    assert f"\n  not notified: {named}" in line


async def test_a_calendar_discord_refuses_stops_the_queue_and_puts_nothing_on_the_old_retry_queue(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    _refused(league, PRO_CH.calendar)
    interaction = await _asked(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_calendar"
    assert await league.rows("SELECT * FROM pending_messages") == []
    assert _success_lines(league) == []

    league.channel(PRO_CH.calendar).send_fails = None
    await retry_job(league.bot)
    assert len(league.texts(PRO_CH.calendar)) == 1
    assert CANCELLED in reply(interaction)
    # One success line records the cancellation, after the last job.
    assert len(_success_lines(league)) == 1
    jobs = await _jobs(league)
    assert jobs[-1]["name"] == "close" and all(job["done_at"] for job in jobs)


async def test_the_admin_is_told_at_once_naming_the_job_and_the_reply_is_updated_with_the_outcome(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    interaction = await _asked(league)

    assert acknowledgement(interaction).startswith(ACK)
    interaction.response.defer.assert_not_awaited()
    assert await _status(league) == "NOT_RUN"

    await _done(league)

    assert CANCELLED in reply(interaction)


async def _first_stopped_at_apply(league: Any) -> int:
    await _asked(league)
    with _failing("cancel_round_on"):
        await run_queue(league.bot)
    assert await _stopped_at(league) == "apply"
    return (await _job(league, "apply"))["id"]


async def _first_waiting_behind_a_blocker(league: Any) -> int:
    await _stopped_blocker(league)
    await _asked(league)
    await _asked(league, "Pro", 4)
    return (await _job(league, "unarm"))["id"]


@pytest.mark.parametrize("first", [
    pytest.param(_first_waiting_behind_a_blocker, id="waiting behind a stopped blocker"),
    pytest.param(_first_stopped_at_apply, id="stopped at its save"),
])
async def test_a_second_cancel_of_the_round_is_refused_at_once_naming_the_job(tmp_path, first):
    league = await ongoing_league(tmp_path, attendance=True)
    job = await first(league)
    asked = len(await cancellation_changes(league))

    second = await _asked(league)

    assert reply(second) == (
        f"⏳ Round 3 in **Pro** is already being cancelled (job #{job}). If it has stopped, "
        "press Retry or Discard on its notice in the log channel."
    )
    assert len(_refusal_lines(league)) == 1
    assert len(await cancellation_changes(league)) == asked


async def test_a_round_cancel_while_its_division_s_cancellation_is_in_hand_is_refused_naming_the_job(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await cancel_division(league, "Pro")
    with _failing("cancel_division_on"):
        await run_queue(league.bot)
    assert await _stopped_at(league) == "apply"
    division_change = (await _changes(league, DIVISION_CANCEL_KIND))[0]
    job = [j for j in await _jobs(league, division_change) if j["name"] == "apply"][0]["id"]

    interaction = await _asked(league)

    assert reply(interaction).startswith(
        f"⏳ **Pro** is being cancelled (job #{job}), and its rounds with it."
    )
    assert len(_refusal_lines(league)) == 1
    assert await _changes_of(league) == []
    assert await _status(league) == "NOT_RUN"


@pytest.mark.parametrize("first_done", [
    pytest.param(False, id="its job waiting"),
    pytest.param(True, id="only its close left"),
])
@pytest.mark.parametrize(("kind", "stage"), [
    pytest.param(SEASON_COMPLETE_KIND, "PENDING_COMPLETION",
                 id="its completion, the season pending completion"),
    pytest.param(SEASON_CANCEL_KIND, "ONGOING", id="its cancellation"),
    pytest.param(SEASON_ABORT_KIND, "ONGOING", id="its abort"),
])
async def test_a_round_cancel_is_refused_at_once_while_its_season_s_end_is_in_hand(
    tmp_path, kind, stage, first_done,
):
    """Season 3's completion, its cancellation or its abort waits on the queue; for the
    completion, the season has moved to pending completion, as it has by then. Cancelling Pro's
    round 3 is refused at once, naming the season's end and its job, ahead of the refusal of a
    season no longer ongoing: nothing is asked, nothing unarmed, the round stands, and one
    refusal line is written. Where the season's end has done its first job, leaving only its
    close, it is refused in the same words with " (job #N)" left out, as there is no job but the
    close to name."""
    league = await ongoing_league(tmp_path)
    await league.write("UPDATE seasons SET stage = ? WHERE id = ?", stage, SEASON_ID)
    job = await seed_season_end(league.db_path, kind, first_done=first_done)

    interaction = await _asked(league)

    if first_done:
        assert reply(interaction) == SEASON_END_IN_HAND[kind].replace(" (job #{job})", "")
        assert "job #" not in reply(interaction)
    else:
        assert reply(interaction) == SEASON_END_IN_HAND[kind].format(job=job)
    assert len(_refusal_lines(league)) == 1
    assert await _changes_of(league) == []
    assert league.unarmed == []
    assert await _status(league) == "NOT_RUN"


# ── The checks ──────────────────────────────────────────────────────────────────────


async def _no_season(league: Any) -> None:
    await league.write("UPDATE seasons SET status = 'SETUP', stage = 'PLACEMENTS' WHERE id = ?",
                       SEASON_ID)


async def _archived(league: Any) -> None:
    league.bot.season_service.assert_season_mutable = AsyncMock(
        side_effect=SeasonImmutableError("Season 3 is archived and cannot be modified.")
    )


async def _already_cancelled(league: Any) -> None:
    await _set_status(league, "CANCELLED")


async def _submission_open(league: Any) -> None:
    await _awaiting_results(league)
    await open_submission(league, R3)


async def _session_accepted(league: Any) -> None:
    """Round 3's submission stands open and has accepted a session's results."""
    await _submission_open(league)
    await accept_session(league, R3)


async def _nothing(_league: Any) -> None:
    return None


#: The refusal for round 3 once its open submission has accepted a session.
_ACCEPTED_R3 = (
    f"❌ Cannot cancel Round 3 — results have already been accepted in its submission channel "
    f"<#{SUBMISSION_CHANNEL}>, and cancelling would lose them."
)


#: Each refusal at the command, before any panel is offered: what sets it up, the division and
#: round typed, and today's reply.
_PRESS_REFUSALS = {
    "no season being raced": (_no_season, "Pro", 3,
                              "❌ `/round cancel` is available only while the season is ongoing."),
    "archived": (_archived, "Pro", 3,
                 "❌ This season is archived (COMPLETED) and cannot be modified."),
    "unknown division": (_nothing, "Nope", 3, "❌ Division `Nope` not found."),
    "unknown round": (_nothing, "Pro", 9, "❌ Round 9 not found in division `Pro`."),
    "already cancelled": (_already_cancelled, "pro", 3,
                          "❌ Round 3 in **Pro** is already cancelled."),
    "results entered": (_nothing, "Pro", 2,
                        "❌ Cannot cancel Round 2 — its results have already been entered, and "
                        "the drivers' reports and appeals depend on it."),
    "a session accepted": (_session_accepted, "Pro", 3, _ACCEPTED_R3),
}


@pytest.mark.parametrize("case", sorted(_PRESS_REFUSALS))
async def test_the_command_is_refused_at_once_in_today_s_words(tmp_path, case):
    setup, division, number, text = _PRESS_REFUSALS[case]
    league = await ongoing_league(tmp_path, attendance=True, weather=True)
    await setup(league)
    before = await league.rows("SELECT id, status FROM rounds ORDER BY id")

    interaction = await _asked(league, division, number)

    assert not offered_a_panel(interaction)
    assert reply(interaction) == text
    assert len(_refusal_lines(league)) == 1
    assert await cancellation_changes(league) == []
    await run_queue(league.bot)
    assert league.unarmed == []
    assert await league.rows("SELECT id, status FROM rounds ORDER BY id") == before
    assert [league.texts(cid) for cid in _PRO_POSTS] == [[], [], [], []]


@pytest.mark.parametrize("status", [
    pytest.param(s) if s in ("AWAITING_RESULTS", "NOT_RUN") else s
    for s in sorted(s.value for s in RoundStatus)
])
async def test_every_cancellable_state_is_cancelled_and_no_other(tmp_path, status):
    league = await ongoing_league(tmp_path)
    if status == "AWAITING_RESULTS":
        await _awaiting_results(league)
    else:
        await _set_status(league, status)

    await _asked(league)
    await run_queue(league.bot)

    if status in ("NOT_RUN", "AWAITING_RESULTS"):
        assert await _status(league) == "CANCELLED"
    else:
        assert await _status(league) == status
        assert len(_refusal_lines(league)) == 1


async def _results_entered(league: Any) -> None:
    await _set_status(league, "AWAITING_REPORT_VERDICTS")


async def _pending_completion(league: Any) -> None:
    await league.write("UPDATE seasons SET stage = 'PENDING_COMPLETION' WHERE id = ?", SEASON_ID)


#: Each way the round or its season can change while its cancellation waits, and the reply's
#: words for it when the cancellation comes up to run.
_RUN_REFUSALS = {
    "results entered": (_results_entered,
                        "❌ Cannot cancel Round 3 — its results have already been entered, and "
                        "the drivers' reports and appeals depend on it."),
    "a session accepted while it waited": (_session_accepted, _ACCEPTED_R3),
    "the round written cancelled": (_already_cancelled,
                                    "❌ Round 3 in **Pro** is already cancelled."),
    "the season moved to pending completion": (
        _pending_completion, "❌ `/round cancel` is available only while the season is ongoing."
    ),
}


@pytest.mark.parametrize("case", sorted(_RUN_REFUSALS))
async def test_a_refusal_found_when_the_cancel_runs_updates_the_reply_and_the_queue_goes_on(
    tmp_path, case,
):
    """Pro's round 3 cancellation waits behind a stopped one and something changes meanwhile; it
    is refused when it runs, and Am's round 4 cancellation behind it still runs. Where the season
    itself moved to Pending completion, Am's round 4 is refused for the same reason."""
    change, text = _RUN_REFUSALS[case]
    season_moved_on = case == "the season moved to pending completion"
    league = await ongoing_league(tmp_path, attendance=True)
    await _stopped_blocker(league)
    interaction = await _asked(league)
    await _asked(league, "Am", 4)
    await change(league)

    await _clear_blocker(league)

    assert text in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert len(_refusal_lines(league)) == (2 if season_moved_on else 1)
    assert R3 not in league.unarmed
    assert (round_id(AM, 4) in league.unarmed) is not season_moved_on
    assert await _stopped_at(league) is None
    states = {row["dedup_key"]: row["state"] for row in await change_rows(league.db_path)}
    assert states.pop(f"{ROUND_CANCEL_KIND}:{R3}") == "REFUSED"
    if season_moved_on:
        assert states.pop(f"{ROUND_CANCEL_KIND}:{round_id(AM, 4)}") == "REFUSED"
    assert set(states.values()) == {"DONE"}


async def test_a_cancel_waiting_behind_its_division_s_cancellation_is_refused_as_already_cancelled_when_it_runs(
    tmp_path, monkeypatch,
):
    league = await ongoing_league(tmp_path, attendance=True)
    await _stopped_blocker(league)
    await cancel_division(league, "Pro")
    from leaguebot.core.services.cancellations import cancellation_changes as module

    # Asked as though the in-hand refusal had not seen the division's cancellation.
    with monkeypatch.context() as patched:
        patched.setattr(module, "cancellation_in_hand", AsyncMock(return_value=None))
        interaction = await _asked(league)
    assert len(await _changes_of(league)) == 1

    await _clear_blocker(league)

    assert await _status(league) == "CANCELLED"
    assert "❌ Round 3 in **Pro** is already cancelled." in reply(interaction)
    assert len(_refusal_lines(league)) == 1
    # Am's round 3, the blocker, has its own success line; Pro's round 3 has none.
    assert [line for line in _success_lines(league) if "division: Pro" in line] == []


async def _renumbered(league: Any) -> None:
    """Pro's round 2's date moved past round 4's, and the division renumbered by date, as an
    amended date renumbers it: the round asked for as round 3 is now round 2."""
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       (league.clock.now + timedelta(days=200)).astimezone(timezone.utc).isoformat(),
                       round_id(PRO, 2))
    from leaguebot.framework.db.database import get_connection
    from leaguebot.core.services.seasons.season_service import renumber_rounds_on

    async with get_connection(league.db_path) as db:
        await renumber_rounds_on(db, PRO)
        await db.commit()
    assert (await league.rows("SELECT round_number FROM rounds WHERE id = ?", R3)) == [
        {"round_number": 2}
    ]


def _outcome(press: Any) -> str:
    """What the acknowledgement was last updated to say: the last edit of the follow-up the press
    on the act's button was acknowledged with."""
    edits = press.followup.send.return_value.edit.await_args_list
    if not edits:
        return ""
    call = edits[-1]
    return str(call.args[0]) if call.args else str(call.kwargs.get("content", ""))


@pytest.mark.parametrize("case", [
    pytest.param("cancelled", id="cancelled"),
    pytest.param("submission", id="refused, its submission has accepted a session"),
    pytest.param("retried", id="its save retried, renumbered while it stood stopped"),
])
async def test_a_round_renumbered_while_its_cancellation_waits_is_announced_by_its_number_when_it_runs(
    tmp_path, case,
):
    league = await ongoing_league(tmp_path, attendance=True)
    if case == "retried":
        # The save stops on a fault after the timed work came off; the round is renumbered
        # while it stands stopped. A league admin's Discard is refused, naming the round by its
        # new number; once the fault is lifted, Retry cancels it.
        interaction = await _asked(league)
        with _failing("cancel_round_on"):
            await run_queue(league.bot)
            assert await _stopped_at(league) == "apply"
            await _renumbered(league)
            discarding = await discard_job(league.bot)
        assert CANNOT_DISCARD.replace("round 3", "round 2") in reply(discarding)
        await retry_job(league.bot)
        outcome = _outcome(interaction)
        assert outcome == "✅ Round **2** in **Pro** cancelled."
        assert "round 3" not in outcome
        assert await _status(league) == "CANCELLED"
        return

    await _stopped_blocker(league)
    interaction = await _asked(league)
    await _renumbered(league)
    submission = case == "submission"
    if submission:
        await open_submission(league, R3)
        await accept_session(league, R3)

    await _clear_blocker(league)

    outcome = _outcome(interaction)
    if submission:
        assert outcome == _ACCEPTED_R3.replace("Round 3", "Round 2")
        assert await _status(league) == "NOT_RUN"
        refusals = _refusal_lines(league)
        assert len(refusals) == 1 and "Round 2" in refusals[0] and "Round 3" not in refusals[0]
        return
    assert outcome == "✅ Round **2** in **Pro** cancelled."
    checkin = league.texts(PRO_CH.checkin)
    assert len(checkin) == 1 and checkin[0].startswith("📢 **Round 2 Cancelled: Pro**")
    assert "Round 3" not in checkin[0]
    lines = [line for line in _success_lines(league) if "division: Pro" in line]
    assert len(lines) == 1
    assert "\n  round: 2" in lines[0] and "round: 3" not in lines[0]
    assert "Round 3" not in lines[0]


async def test_the_save_refuses_writing_nothing_where_the_round_moved_on_after_the_check(
    tmp_path,
):
    """Weather and attendance on. `/round cancel Pro 3` removes round 3's timed work, and its
    results are entered before the save, so the save refuses and writes nothing. The round, now
    raced, is owed its next-day clean-ups: one re-arming of its clean-ups alone is asked and runs,
    arming the forecast's and the check-in's clean-ups and nothing else."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    interaction = await _asked(league)
    await _run_through(league, "unarm")
    await _results_entered(league)

    await run_queue(league.bot)

    assert ("❌ Cannot cancel Round 3 — its results have already been entered, and the drivers' "
            "reports and appeals depend on it.") in reply(interaction)
    assert await _status(league) == "AWAITING_REPORT_VERDICTS"
    assert await _round_audits(league) == []
    assert len(_refusal_lines(league)) == 1
    assert _success_lines(league) == []
    assert league.texts(PRO_CH.calendar) == []
    rearmings = [row for row in await change_rows(league.db_path)
                 if row["kind"] == "season.round.rearm"]
    assert [row["state"] for row in rearmings] == ["DONE"]
    payload = json.loads(rearmings[0]["payload"])
    assert payload["round_id"] == R3 and payload.get("cleanups_only") is True
    assert league.armed == [("cleanups", [R3])]


# ── What it does ────────────────────────────────────────────────────────────────────


async def test_the_timed_work_is_removed_before_the_round_is_recorded_cancelled(tmp_path):
    league = await ongoing_league(tmp_path)
    seen: list[str] = []

    def _unarm(rid: int, **_kwargs: Any) -> None:
        with contextlib.closing(sqlite3.connect(league.db_path)) as db, db:
            seen.append(db.execute("SELECT status FROM rounds WHERE id = ?", (rid,)).fetchone()[0])
        league.unarmed.append(rid)

    league.bot.round_jobs.cancel_round = MagicMock(side_effect=_unarm)
    await _asked(league)

    await _done(league)

    assert (await _names(league))[:2] == ["unarm", "apply"]
    assert league.unarmed == [R3] and seen == ["NOT_RUN"]
    assert await _status(league) == "CANCELLED"


async def test_a_round_number_that_cannot_be_read_stops_the_job_before_its_timed_work_is_removed(
    tmp_path, monkeypatch,
):
    """The round's number is read before its timed work is removed, so a failure reading it
    stops the job with the timed work still in place, and a league admin who discards the job is
    told truly that the round stands as it was. Read after the removal, the same failure would
    leave the round without its timed work and the reply saying it stands."""
    from leaguebot.core.services.cancellations import cancellation_changes as module

    league = await ongoing_league(tmp_path, attendance=True)
    interaction = await _asked(league)
    read = module._round_number_now
    calls = 0

    async def _fails_once(ctx: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("disk I/O error")
        return await read(ctx)

    monkeypatch.setattr(module, "_round_number_now", _fails_once)

    await run_queue(league.bot)

    assert await _stopped_at(league) == "unarm"
    assert league.unarmed == []

    await discard_job(league.bot)

    assert _outcome(interaction) == UNARM_DISCARDED
    assert league.unarmed == []
    assert await _status(league) == "NOT_RUN"


async def _call_out(_league: Any) -> None:
    """Round 3's check-in call stands, as `ongoing_league` leaves it, and nothing else."""


async def _nothing_out(league: Any) -> None:
    """Nothing was posted for round 3: its check-in call is not up."""
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)


async def _forecast_out_and_start_passed(league: Any) -> None:
    """Round 3's check-in call stands, its Phase 1 forecast is up (8101), its start passed."""
    await posted_forecast(league, R3, 1, 8101)
    await notes_due(league)


async def _mystery_notice_out(league: Any) -> None:
    """Round 3 is a mystery round whose notice is up (8100), its check-in call standing."""
    await posted_forecast(league, R3, 0, 8100)


async def _two_forecasts_out(league: Any) -> None:
    """Round 3's Phase 1 and Phase 2 forecasts are up (8101, 8102), its check-in call standing."""
    await posted_forecast(league, R3, 1, 8101)
    await posted_forecast(league, R3, 2, 8102)


async def _start_passed(league: Any) -> None:
    """Round 3's check-in call stands and its start passed an hour ago."""
    await notes_due(league)


#: The jobs of a cancellation of round 3 with nothing posted for it: the calendar alone.
_CALENDAR_ONLY = ["unarm", "apply", "post_calendar", "delete_replaced", "close"]
#: The jobs where round 3's check-in call stands and one forecast or notice of it is up.
_FORECAST_JOBS = ["unarm", "apply", "notify_checkin", "take_down_call", "notify_forecast",
                  "delete_forecast", "post_calendar", "delete_replaced", "close"]

#: Each set of modules on, what was out for round 3 when it is cancelled, the jobs planned, the
#: channels told in order, and the forecasts deleted. Attendance's notice is due at once only where
#: the call stands; weather's only where a forecast or a mystery notice is up, with one deletion for
#: each; results' and standings' only where the start has passed. Otherwise each is left to the
#: round's kept timers.
_MODULES = {
    "every module": ({"attendance": True, "weather": True, "results": True}, _call_out,
                     ALL_JOBS, [PRO_CH.checkin, PRO_CH.calendar], ()),
    "every module, nothing posted": (
        {"attendance": True, "weather": True, "results": True}, _nothing_out,
        _CALENDAR_ONLY, [PRO_CH.calendar], ()),
    "every module, forecast out and start passed": (
        {"attendance": True, "weather": True, "results": True}, _forecast_out_and_start_passed,
        ALL_JOBS_ALL_DUE,
        [PRO_CH.checkin, PRO_CH.forecast, PRO_CH.results, PRO_CH.standings, PRO_CH.calendar],
        (8101,)),
    "attendance alone": ({"attendance": True, "results": False}, _call_out, ALL_JOBS,
                         [PRO_CH.checkin, PRO_CH.calendar], ()),
    "weather alone": ({"weather": True, "results": False}, _call_out, ALL_JOBS,
                      [PRO_CH.calendar], ()),
    "weather alone, mystery notice out": (
        {"weather": True, "results": False}, _mystery_notice_out, _FORECAST_JOBS,
        [PRO_CH.forecast, PRO_CH.calendar], (8100,)),
    "weather alone, two forecasts out": (
        {"weather": True, "results": False}, _two_forecasts_out,
        _FORECAST_JOBS[:6] + ["delete_forecast"] + _FORECAST_JOBS[6:],
        [PRO_CH.forecast, PRO_CH.calendar], (8101, 8102)),
    "results alone": ({}, _call_out, ALL_JOBS, [PRO_CH.calendar], ()),
    "results alone, start passed": (
        {}, _start_passed,
        ALL_JOBS[:4] + ["notify_results", "notify_standings"] + ALL_JOBS[4:],
        [PRO_CH.results, PRO_CH.standings, PRO_CH.calendar], ()),
    "none": ({"results": False}, _call_out, ALL_JOBS, [PRO_CH.calendar], ()),
}


@pytest.mark.parametrize("modules", [
    pytest.param(name)
    for name in sorted(_MODULES)
])
async def test_each_enabled_module_says_its_piece_in_its_own_channel_as_a_job_of_its_own(
    tmp_path, modules,
):
    """Round 3 in Pro is cancelled under each set of modules on, with its check-in call standing
    and nothing else posted for it; with nothing at all posted for it; with its Phase 1 forecast,
    its mystery round's notice, or its Phase 1 and 2 forecasts up; or with its start an hour past.
    Each module whose post is out, or whose moment has passed, says its piece at once in its own
    channel as a job of its own: the check-in notice, then the call's take-down; the forecast note,
    then one deletion for each forecast or notice up, each of which is deleted; the results note,
    then the standings note. A module that is off has its jobs dropped, and nothing else is posted
    but the calendar: a round nothing was posted for has its calendar posted and nothing more."""
    switched, out, jobs, told, deleted = _MODULES[modules]
    league = await ongoing_league(tmp_path, **switched)
    await out(league)
    await _asked(league)

    await _done(league)

    assert await _names(league) == jobs
    dropped = {job["name"] for job in await _jobs(league)
               if (job["result"] or {}).get("dropped")}
    on = {"attendance": switched.get("attendance", False),
          "weather": switched.get("weather", False),
          "results": switched.get("results", True)}
    assert dropped == (({"notify_checkin", "take_down_call"} & set(jobs))
                       if not on["attendance"] else set())
    sent = [cid for kind, cid, _mid in league.events if kind == "send"]
    assert sent == told
    for message in deleted:
        assert message not in league.channel(PRO_CH.forecast).messages


def _repeats_merged(items: list[Any]) -> list[Any]:
    """*items* with each run of one item kept once: the messages a post is sent in, or the
    deletions of an old post's messages, counted as one."""
    return [item for i, item in enumerate(items) if i == 0 or items[i - 1] != item]


async def test_a_round_cancelled_reposts_in_order(tmp_path):
    """Every module is on, pictures off. Pro's round 1 is raced: its standings stand in the
    standings channel and Pro's attendance sheet in its attendance channel. Round 3's check-in call
    stands, its Phase 1 forecast is up and its start passed an hour ago. Round 3 is cancelled.
    Pro is told, and its tables posted again, in this order: the check-in notice and the call taken
    down; the sheet posted again, then the old sheet deleted; the forecast note and the forecast
    deleted; the results note and the standings note; round 1's standings posted again, then the
    old standings deleted; then the calendar. The old sheet and the old standings are gone."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await tables_posted(league)
    await _forecast_out_and_start_passed(league)
    await _asked(league)

    await _done(league)

    assert _repeats_merged(await _names(league)) == [
        "unarm", "apply", "notify_checkin", "take_down_call", "redraw_sheet", "delete_replaced",
        "notify_forecast", "delete_forecast", "notify_results", "notify_standings",
        "redraw_standings", "delete_message", "post_calendar", "delete_replaced", "close",
    ]
    sent = [cid for kind, cid, _mid in league.events if kind == "send"]
    assert _repeats_merged(sent) == [
        PRO_CH.checkin, PRO_CH.attendance, PRO_CH.forecast, PRO_CH.results, PRO_CH.standings,
        PRO_CH.calendar,
    ]
    assert SHEET_POSTED[PRO] not in league.channel(PRO_CH.attendance).messages
    assert STANDINGS_POSTED[PRO] not in league.channel(PRO_CH.standings).messages


async def test_a_round_cancelled_with_nothing_raced_reposts_the_opening_posts_in_order(tmp_path):
    """Every module is on, pictures off. No round of Pro is raced: its opening classification
    stands in its standings channel as two pictures, and its opening attendance sheet in its
    attendance channel. Round 3's check-in call stands, its Phase 1 forecast is up and its start
    passed an hour ago. Round 3 is cancelled. Pro is told, and its opening posts made again, in this
    order: the check-in notice and the call taken down; the opening sheet posted again, then the old
    sheet deleted; the forecast note and the forecast deleted; the results note and the standings
    note; the opening classification posted again, then both old pictures deleted; then the
    calendar. The old sheet and the old classification are gone, and each new post is headed
    "Opening Classification"."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await opening_posts_up(league)
    await _forecast_out_and_start_passed(league)
    await _asked(league)

    await _done(league)

    assert _repeats_merged(await _names(league)) == [
        "unarm", "apply", "notify_checkin", "take_down_call", "redraw_opening_sheet",
        "delete_replaced", "notify_forecast", "delete_forecast", "notify_results",
        "notify_standings", "redraw_opening_standings", "delete_message", "post_calendar",
        "delete_replaced", "close",
    ]
    sent = [cid for kind, cid, _mid in league.events if kind == "send"]
    assert _repeats_merged(sent) == [
        PRO_CH.checkin, PRO_CH.attendance, PRO_CH.forecast, PRO_CH.results, PRO_CH.standings,
        PRO_CH.calendar,
    ]
    assert SHEET_POSTED[PRO] not in league.channel(PRO_CH.attendance).messages
    assert not set(OPENING_POSTED[PRO]) & set(league.channel(PRO_CH.standings).messages)
    assert "Opening Classification" in league.texts(PRO_CH.attendance)[-1]
    assert "Opening Classification" in league.texts(PRO_CH.standings)[-1]


@pytest.mark.parametrize("refused, job, target, old", [
    pytest.param(PRO_CH.standings, "redraw_opening_standings", "standings", OPENING_POSTED[PRO],
                 id="the opening classification"),
    pytest.param(PRO_CH.attendance, "redraw_opening_sheet", "attendance sheet",
                 (SHEET_POSTED[PRO],), id="the opening sheet"),
])
async def test_a_discarded_opening_repost_is_named_once_saying_the_earlier_post_stands(
    tmp_path, refused, job, target, old,
):
    """Results and attendance are on, no round of Pro is raced and its opening posts stand. Round 3
    is cancelled, and Discord refuses the opening classification's repost, or the opening sheet's;
    a league admin discards it. The reply's "Not notified" section and the log's success line each
    name it once: "**Pro** — standings (or attendance sheet): the repost could not be made, and a
    league admin discarded it; the earlier post stands", naming no command, though the season is
    still being raced. The earlier post still stands."""
    league = await ongoing_league(tmp_path, attendance=True)
    await opening_posts_up(league)
    _refused(league, refused)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == job
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    named = (f"**Pro** — {target}: the repost could not be made, and a league admin discarded it; "
             "the earlier post stands")
    assert _not_notified(reply(interaction)) == [named]
    [line] = _success_lines(league)
    assert line.count("not notified: ") == 1 and f"\n  not notified: {named}" in line, line
    assert "sync" not in line and "/results rounds amend" not in line, line
    assert set(old) <= set(league.channel(refused).messages)


async def _cancel_pro(league: Any) -> Any:
    """Cancel Pro, as admin 77; the queue is not run."""
    return await cancel_division(league, "Pro")


async def _cancel_the_season(league: Any) -> Any:
    """Cancel season 3, as admin 77; the queue is not run."""
    from tests.support.season_league import cancel_season

    return await cancel_season(league)


@pytest.mark.parametrize(("cancel", "command"), [
    pytest.param(_asked, "/round cancel", id="/round cancel"),
    pytest.param(_cancel_pro, "/division cancel", id="/division cancel"),
    pytest.param(_cancel_the_season, "/season cancel", id="/season cancel"),
])
@pytest.mark.parametrize("posts_up", [
    pytest.param(tables_posted, id="round 1 raced"),
    pytest.param(opening_posts_up, id="nothing raced"),
])
async def test_a_cancellation_s_reply_names_the_reposted_pictures_drawn_with_notices(
    tmp_path, monkeypatch, cancel, command, posts_up,
):
    """Season 3 being raced with images, results and attendance on, the standings and attendance
    graphics switched on and their templates sound, the league drawing no calendar picture. Pro's
    round 1 is raced, its standings and its attendance sheet standing; or none of its rounds is
    raced, its opening classification and its opening sheet standing. Admin cancels Pro's round 3,
    Pro, or season 3. Pro's drivers' and constructors' standings pictures and its attendance sheet
    are posted again, each drawn as a PNG with one font substituted, a font of its own. In the log
    channel each notice is held once, in a block opening with the member and the command
    ("| `/round cancel` |") and then "Image render notices — <picture>:". The reply ends in one
    "Image notices" section listing each of the three pictures under the name its log line gives
    it, linked to the log channel's message holding it, its notice beneath, once ([IMG-PST-025];
    the calendar's notices are listed already)."""
    from types import SimpleNamespace

    from leaguebot.image.models.image_module import RenderNotice
    from leaguebot.image.services.aspects import image_attendance_post, image_standings_post
    from leaguebot.image.services.aspects.image_attendance_post import SheetRender
    from tests.support.season_league import standings_pictures_are_due

    league = await ongoing_league(tmp_path, attendance=True, images=True)
    await posts_up(league)
    draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(wanted=False))
    league.bot.image_config_service.is_aspect_enabled = AsyncMock(return_value=True)
    standings_pictures_are_due(monkeypatch)
    monkeypatch.setattr(league.bot.image_drawing, "attendance_wanted",
                        AsyncMock(return_value=True))
    fonts: list[str] = []

    def _drawn(stem: str) -> tuple[Any, RenderNotice]:
        fonts.append(f"Font{len(fonts) + 1}")
        png = tmp_path / f"{stem}_{len(fonts)}.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
        return png, RenderNotice(
            image_type=stem, notice_kind="FONT_SUBSTITUTED", field_id="driver_name_1",
            detail=f"{fonts[-1]} was unavailable, so a substitute was drawn",
        )

    async def _standings(*_args: Any, **_kwargs: Any) -> Any:
        png, notice = _drawn("standings_drivers")
        return SimpleNamespace(notices=[notice], problem=None, posts_image=True, png_paths=[png])

    async def _sheet(*_args: Any, **_kwargs: Any) -> Any:
        png, notice = _drawn("attendance_sheet")
        return SheetRender(png=png, notices=[notice])

    monkeypatch.setattr(image_standings_post, "render_png", _standings)
    monkeypatch.setattr(image_attendance_post, "render_sheet", _sheet)
    interaction = await cancel(league)
    assert not league.errors, league.errors

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(fonts) == 3, fonts
    told = reply(interaction)
    assert told.count("⚠️ **Image notices**") == 1, told
    assert "\n\n⚠️ **Image notices**\n" in told, told
    opening = f"| `{command}` | Image render notices — "
    for font in fonts:
        held = [(n, line) for n, line in enumerate(league.bot.log_channel.sent, 1)
                if font + " " in line]
        assert len(held) == 1, (font, league.bot.log_channel.sent)
        n, line = held[0]
        block = line[line.rindex(opening, 0, line.index(font + " ")):]
        label = block.removeprefix(opening).split(":\n", 1)[0]
        assert f"**{label}** ([see them in the log](https://discord.test/{n}))" in told, told
        assert told.count(font + " ") == 1, told


def _kept_timer(league: Any, kind: str) -> Any:
    """The handler weather or attendance signs up for the round's timer *kind* (`weather_p1` or
    `rsvp_notice`), as the scheduler fires it, handed a round's id."""
    from leaguebot.attendance.wiring import register_scheduler_callbacks as attendance_timers
    from leaguebot.weather.wiring import register_scheduler_callbacks as weather_timers

    attendance_timers(league.bot)
    weather_timers(league.bot)
    return [call.args[1] for call in league.bot.scheduler_service.register_timer.call_args_list
            if call.args[0] == kind][-1]


@pytest.mark.parametrize("phase, message", [
    pytest.param(1, 8101, id="its phase 1 forecast up"),
    pytest.param(0, 8100, id="its mystery notice up"),
])
async def test_a_notice_given_at_the_cancellation_is_not_given_again_when_its_kept_timer_fires(
    tmp_path, phase, message,
):
    """Weather and attendance are on, and Pro's round 3, three days off, has its check-in call
    standing and its Phase 1 forecast (or, a mystery round, its notice) up. It is cancelled: the
    check-in notice and the forecast note are posted at once, and the call and the forecast come
    down. Then its kept check-in call timer and its kept Phase 1 timer fall due, and the queue
    runs. The check-in channel holds the one check-in notice and the forecast channel the one
    forecast note, nothing more, and the queue does not stop."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    attendance_from_the_database(league)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       (league.clock.now + timedelta(days=3)).isoformat(), R3)
    await posted_forecast(league, R3, phase, message)
    await _asked(league)
    await _done(league)
    notice = "📢 **Round 3 Cancelled: Pro**\n"
    assert [text[:len(notice)] for text in league.texts(PRO_CH.checkin)] == [notice]
    assert [text[:len(notice)] for text in league.texts(PRO_CH.forecast)] == [notice]

    await _kept_timer(league, "rsvp_notice")(R3)
    await _kept_timer(league, "weather_p1")(R3)
    await run_queue(league.bot)

    assert [text[:len(notice)] for text in league.texts(PRO_CH.checkin)] == [notice]
    assert [text[:len(notice)] for text in league.texts(PRO_CH.forecast)] == [notice]
    assert message not in league.channel(PRO_CH.forecast).messages
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason="#1206: weather's steps are still a round's timers")
async def test_the_round_keeps_its_call_and_start_timers_and_loses_the_rest(tmp_path):
    """Round 3 in Pro is cancelled with weather, attendance and results on. Its timed work is
    removed once, of every kind of a round's job but the two kept when a round is called off: its
    check-in call and its start stay armed, and its last notice, deadline and clean-up go. Weather
    has no timer to keep or to lose."""
    from tests.support.round_jobs import KEPT_WHEN_CALLED_OFF, ROUND_KINDS

    league = await ongoing_league(tmp_path, weather=True, results=True, attendance=True)
    await _asked(league)

    await _done(league)

    assert league.unarmed_with == [
        (R3, {"only": frozenset(ROUND_KINDS) - KEPT_WHEN_CALLED_OFF}),
    ]


async def test_the_save_hands_the_round_s_division_to_the_notices_hook(tmp_path):
    """Round 3 (Silverstone) in Pro is cancelled. Inside the save, on the save's own connection,
    the hook the modules' notices are planned through is called once, handed the round scope and
    Pro as the save finds it: its id, name and season, and the round's id, number and track."""
    league = await ongoing_league(tmp_path)
    handed = notices_handed(league)
    await _asked(league)

    await _done(league)

    assert handed == [("round", {
        "division_id": PRO, "division_name": "Pro", "season_id": SEASON_ID,
        "round_id": R3, "round_number": 3, "track_name": "Silverstone",
    }, True)]


@pytest.mark.parametrize("unset, job, target, command", [
    pytest.param("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?",
                 "notify_forecast", "forecast channel", "/weather channel", id="forecast"),
    pytest.param("UPDATE division_results_config SET results_channel_id = NULL "
                 "WHERE division_id = ?", "notify_results", "results channel",
                 "/results channel results", id="results"),
    pytest.param("UPDATE division_results_config SET standings_channel_id = NULL "
                 "WHERE division_id = ?", "notify_standings", "standings channel",
                 "/results channel standings", id="standings"),
])
async def test_a_channel_never_set_is_named_not_notified_and_stops_nothing(
    tmp_path, unset, job, target, command,
):
    """Weather and results are on, Pro's round 3 has its Phase 1 forecast posted and its start an
    hour past, and Pro has no forecast channel set, or no results channel, or no standings
    channel. Round 3 is cancelled: that note is not posted, the reply's "Not notified" section and
    the success line name "**Pro** — forecast channel: no channel is set; set one with
    `/weather channel`", or the results or standings channel with `/results channel results` or
    `/results channel standings` (owner, #757, 2026-12-07), and the calendar is still posted."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    await notes_due(league)
    await league.write(unset, PRO)
    interaction = await _asked(league)

    await _done(league)

    named = f"**Pro** — {target}: no channel is set; set one with `{command}`"
    assert (await _job(league, job))["result"] == {"unset": True}
    assert named in _not_notified(reply(interaction))
    assert f"\n  not notified: {named}" in _success_lines(league)[0]
    assert len(league.texts(PRO_CH.calendar)) == 1


async def test_the_call_comes_down_after_the_check_in_notice_and_its_answers_are_kept(tmp_path):
    league = await ongoing_league(tmp_path, attendance=True)
    await _asked(league)

    await _done(league)

    events = [(kind, cid, mid) for kind, cid, mid in league.events if cid == PRO_CH.checkin]
    assert events[0][0] == "send"
    assert sorted(mid for kind, _cid, mid in events[1:] if kind == "delete") == list(CALL_MESSAGES)
    answers = await league.rows(
        "SELECT driver_profile_id, rsvp_status FROM driver_round_attendance WHERE round_id = ? "
        "ORDER BY driver_profile_id", R3,
    )
    assert [row["rsvp_status"] for row in answers] == ["ACCEPTED", "NO_RSVP"]
    taken = (await _job(league, "take_down_call"))["result"]
    assert taken["audit"] == CHECKIN_AUDIT
    assert taken["taken_down"]


async def test_the_check_in_is_written_beneath_the_success_line(tmp_path):
    league = await ongoing_league(tmp_path, attendance=True)
    await _asked(league)

    await run_queue(league.bot)

    lines = _success_lines(league)
    assert len(lines) == 1
    entry = lines[0].split("\n――", 1)[0]
    assert entry == SUCCESS + "\n  division: Pro\n  round: 3" + CHECKIN_LOGGED


async def test_a_calendar_never_posted_is_left_alone(tmp_path):
    league = await ongoing_league(tmp_path)
    await league.write("UPDATE divisions SET calendar_message_ids = NULL WHERE id = ?", PRO)
    interaction = await _asked(league)

    await _done(league)

    assert league.texts(PRO_CH.calendar) == []
    assert CALENDAR_MESSAGE in league.channel(PRO_CH.calendar).messages
    assert "calendar" not in reply(interaction)


async def test_the_calendar_is_posted_again_with_the_round_shown_cancelled(tmp_path):
    league = await ongoing_league(tmp_path)
    seasons = league.bot.season_service
    seasons.get_divisions = AsyncMock(side_effect=seasons.get_divisions)
    seasons.get_division_rounds = AsyncMock(side_effect=seasons.get_division_rounds)
    await _asked(league)
    seasons.get_divisions.reset_mock()
    seasons.get_division_rounds.reset_mock()

    await _done(league)

    seasons.get_divisions.assert_awaited_with(SEASON_ID)
    seasons.get_division_rounds.assert_awaited_with(PRO)
    calendar = league.texts(PRO_CH.calendar)
    assert len(calendar) == 1
    struck = [line for line in calendar[0].splitlines() if "— Cancelled" in line]
    assert len(struck) == 1 and "3" in struck[0]
    assert CALENDAR_MESSAGE not in league.channel(PRO_CH.calendar).messages
    held = await league.rows("SELECT calendar_message_ids FROM divisions WHERE id = ?", PRO)
    assert held[0]["calendar_message_ids"] != json.dumps([CALENDAR_MESSAGE])


async def test_a_retried_calendar_is_posted_as_text(tmp_path, monkeypatch):
    league = await ongoing_league(tmp_path, images=True)
    league.channel(PRO_CH.calendar).send_fails = http_error(status=503,
                                                            text="Service Unavailable")
    drawing = draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub())
    await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_calendar"
    assert drawing.drawn == ["Pro"]

    league.channel(PRO_CH.calendar).send_fails = None
    await retry_job(league.bot)

    assert len(league.texts(PRO_CH.calendar)) == 1
    assert league.channel(PRO_CH.calendar).files[-1] is None
    assert drawing.drawn == ["Pro"], "the retry reached for the picture"
    assert not any("posted as text" in line for line in _log_lines(league)), (
        "a retry posted as text is no fallback [COR-CAL-022, ARC-PST-013]"
    )


async def test_a_discarded_calendar_repost_names_calendar_sync_while_the_season_is_raced(tmp_path):
    """Discord refuses Pro's calendar repost after round 3 is cancelled, and a league admin
    discards it. The reply and the success line name it with the fix that works: run
    `/division calendar-sync`, which is refused once the season is no longer being raced."""
    league = await ongoing_league(tmp_path)
    _refused(league, PRO_CH.calendar)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_calendar"
    await discard_job(league.bot)

    assert CANCELLED in reply(interaction)
    assert CALENDAR_DISCARDED in _not_notified(reply(interaction))
    assert f"\n  not notified: {CALENDAR_DISCARDED}" in _success_lines(league)[0]


#: A discarded job's result: the queue keeps what its stopped try left beside the discard.
_DISCARD = {"discarded": {"by": 77, "at": "2026-12-08T20:00:00+00:00"}}
_SHEET_LINK = "https://discord.com/channels/1/55/9"
_STANDINGS_LINK = "https://discord.com/channels/1/66/7"
_SECOND_STANDINGS_LINK = "https://discord.com/channels/1/66/8"


@pytest.mark.parametrize("name,payload,result,named", [
    pytest.param(
        "redraw_standings",
        {"division_name": "Pro", "picture_target": "standings",
         "redo": "run `/results standings sync`"},
        _DISCARD,
        ["**Pro** — standings: the repost could not be made, and a league admin discarded it; "
         "run `/results standings sync`"],
        id="a standings repost while the season is raced",
    ),
    pytest.param(
        "redraw_standings",
        {"division_name": "Pro", "picture_target": "standings",
         "redo": "re-run the round's amendment with `/results rounds amend`"},
        _DISCARD,
        ["**Pro** — standings: the repost could not be made, and a league admin discarded it; "
         "re-run the round's amendment with `/results rounds amend`"],
        id="a standings repost while the season is pending completion",
    ),
    pytest.param(
        "redraw_sheet",
        {"division_name": "Pro", "picture_target": "attendance sheet",
         "redo": "the earlier post stands", "earlier_post_stands": True},
        _DISCARD,
        ["**Pro** — attendance sheet: the repost could not be made, and a league admin "
         "discarded it; the earlier post stands"],
        id="a sheet repost under a season's cancellation",
    ),
    pytest.param(
        "redraw_standings",
        {"division_name": "Pro", "picture_target": "standings",
         "redo": "run `/results standings sync`"},
        {**_DISCARD, "new": [501], "channel_id": 44},
        ["**Pro** — standings: the repost could not be made, and a league admin discarded it; "
         "run `/results standings sync`; a part of it was posted before it stopped and stands in "
         "<#44> (message 501): delete it by hand first"],
        id="a standings repost that stopped part-way",
    ),
    pytest.param(
        "redraw_standings",
        {"division_name": "Pro", "picture_target": "standings",
         "redo": "the earlier post stands", "earlier_post_stands": True},
        {**_DISCARD, "new": [501], "channel_id": 44},
        ["**Pro** — standings: the repost could not be made, and a league admin discarded it; "
         "the earlier post stands; a part of it was posted before it stopped and stands in "
         "<#44> (message 501): delete it by hand"],
        id="a standings repost that stopped part-way under a season's cancellation",
    ),
    pytest.param(
        "redraw_sheet",
        {"division_name": "Pro", "picture_target": "attendance sheet",
         "redo": "the sheet posted before stands", "earlier_post_stands": True},
        {**_DISCARD, "new": 501, "channel_id": 44},
        ["**Pro** — attendance sheet: the repost could not be made, and a league admin "
         "discarded it; the sheet posted before stands; a part of it was posted before it stopped "
         "and stands in <#44> (message 501): delete it by hand"],
        id="a repost flagged as leaving the earlier post, in the module's own words",
    ),
    pytest.param(
        "redraw_sheet",
        {"division_name": "Pro", "picture_target": "attendance sheet",
         "redo": "run `/attendance sync`"},
        {**_DISCARD, "new": 501, "channel_id": 44},
        ["**Pro** — attendance sheet: the repost could not be made, and a league admin "
         "discarded it; run `/attendance sync`; a part of it was posted before it stopped and "
         "stands in <#44> (message 501): delete it by hand first"],
        id="a sheet repost that kept a single message",
    ),
    pytest.param(
        "redraw_sheet",
        {"division_name": "Pro", "picture_target": "attendance sheet",
         "redo": "run `/attendance sync`"},
        {**_DISCARD, "new": None, "channel_id": 44},
        ["**Pro** — attendance sheet: the repost could not be made, and a league admin "
         "discarded it; run `/attendance sync`"],
        id="a sheet repost that posted nothing",
    ),
    pytest.param(
        "delete_replaced",
        {"channel_id": 55, "message_id": 9, "what": "attendance sheet", "division_name": "Pro"},
        {**_DISCARD, "link": _SHEET_LINK},
        [f"**Pro** — the old attendance sheet: it could not be deleted ({_SHEET_LINK}), and a "
         "league admin discarded it; delete it by hand"],
        id="the old attendance sheet's deletion",
    ),
    pytest.param(
        "delete_replaced",
        {"channel_id": 55, "message_id": 9, "what": "attendance sheet", "division_name": "Pro"},
        _DISCARD,
        ["**Pro** — the old attendance sheet: it could not be deleted (in <#55>), and a league "
         "admin discarded it; delete it by hand"],
        id="the old attendance sheet's deletion, its link lost",
    ),
    pytest.param(
        "delete_message",
        {"channel_id": 66, "message_id": 7, "what": "round 5's standings", "kind": "standing",
         "division_name": "Pro", "deletion_target": "the old standings"},
        {**_DISCARD, "link": _STANDINGS_LINK},
        [f"**Pro** — the old standings: it could not be deleted ({_STANDINGS_LINK}), and a "
         "league admin discarded it; delete it by hand"],
        id="the old standings' deletion, named by its payload",
    ),
    pytest.param(
        "delete_message",
        {"channel_id": 66, "message_ids": [7, 8], "what": "earlier standings", "kind": "standing",
         "division_name": "Pro", "deletion_target": "the old standings"},
        {**_DISCARD, "left": [7, 8], "links": [_STANDINGS_LINK, _SECOND_STANDINGS_LINK]},
        [f"**Pro** — the old standings: they could not be deleted ({_STANDINGS_LINK}, "
         f"{_SECOND_STANDINGS_LINK}), and a league admin discarded it; delete them by hand"],
        id="two old standings pictures' deletion, each linked",
    ),
    pytest.param(
        "delete_message",
        {"channel_id": 66, "message_ids": [8807, 8808], "what": "earlier standings",
         "kind": "standing", "division_name": "Pro", "deletion_target": "the old standings"},
        _DISCARD,
        ["**Pro** — the old standings: they could not be deleted (8807 in <#66>, 8808 in <#66>), "
         "and a league admin discarded it; delete them by hand"],
        id="two old standings pictures' deletion that never ran, each by number",
    ),
    pytest.param(
        "delete_message",
        {"channel_id": 66, "message_id": 7, "what": "round 5's standings", "kind": "standing"},
        {**_DISCARD, "link": _STANDINGS_LINK},
        [],
        id="a message's deletion naming nothing for core",
    ),
    pytest.param(
        "delete_replaced",
        {"channel_id": 44, "message_id": 3, "what": "calendar", "division_name": "Pro"},
        {**_DISCARD, "link": "https://discord.com/channels/1/44/3"},
        ["**Pro** — calendar: the earlier calendar could not be deleted "
         "(https://discord.com/channels/1/44/3); delete it by hand"],
        id="the old calendar's deletion, in its own words",
    ),
])
def test_a_discarded_repost_or_old_post_deletion_is_named_by_its_payload(
    name, payload, result, named
):
    """A cancellation's job a league admin discarded, read on its own: a repost of the standings or
    the sheet is named by its `picture_target` with what redoes it (`redo`), in each of the three
    forms a module hands. A repost that stopped after posting part of itself names that part, its
    channel and its messages (a list, or a sheet's single id), to delete by hand, "first" where a
    command is to post it again; one that posted nothing keeps the plain wording. Whether the
    remedy is that the earlier post stands, so with no "first", core reads from the flag
    `earlier_post_stands` the module sets on the repost, never from the words of its `redo`. A discarded
    deletion of an old post is named by what it was, to delete by
    hand: a replaced attendance sheet by its `what`, an old standings message by the
    `deletion_target` its payload carries; where one job left two old standings pictures, each is
    linked and the line reads "they ... them" (#637), or, where the job never ran and so left no
    links, each is named by its number in its channel. A message's deletion carrying no such key
    stays unnamed, and the calendar's own deletion keeps its words."""
    from leaguebot.core.services.cancellations.cancellation_changes import not_notified
    from leaguebot.framework.services.queue.change_types import OutcomeContext, StepView

    ctx = OutcomeContext(
        bot=None, db_path="", change_id=1, kind="season.round.cancel",
        payload={"division_name": "Pro", "round_number": 3}, what="`/round cancel`",
        actor_id=None, actor_name=None, named="Admin",
        steps=(StepView(name, payload, result, True),),
    )

    assert [failure.describe() for failure in not_notified(ctx)] == named


async def test_the_save_cannot_be_discarded_once_the_timed_work_is_removed(tmp_path):
    """The save stops on a fault after round 3's timed work came off. A league admin's Discard
    is refused, saying the round would be left with no timed work; the queue stays stopped at the
    save and nothing is discarded. Once the fault is lifted, Retry cancels the round."""
    league = await ongoing_league(tmp_path, attendance=True)
    interaction = await _asked(league)
    with _failing("cancel_round_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        discarding = await discard_job(league.bot)

        assert CANNOT_DISCARD in reply(discarding)
        assert await _stopped_at(league) == "apply"
        assert await league.rows(
            "SELECT * FROM audit_entries WHERE change_type = 'CHANGE_JOB_DISCARDED'"
        ) == []
        assert await _status(league) == "NOT_RUN"
    assert league.unarmed == [R3]

    await retry_job(league.bot)

    assert _outcome(interaction) == CANCELLED
    assert await _status(league) == "CANCELLED"
    assert len(_success_lines(league)) == 1


async def test_a_discarded_unarming_cancels_nothing(tmp_path):
    league = await ongoing_league(tmp_path)
    league.bot.round_jobs.cancel_round = MagicMock(
        side_effect=RuntimeError("the job store is locked")
    )
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == "unarm"
    [stop] = [line for line in _log_lines(league) if "The queue is stopped at job #" in line]
    assert "removing the timed work of round 3 in **Pro**" in stop
    assert "`/round cancel`" in stop
    await discard_job(league.bot)

    assert UNARM_DISCARDED in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert await _status(league) == "NOT_RUN"
    assert await _round_audits(league) == []
    assert _success_lines(league) == []


async def test_a_module_turned_off_before_its_notice_drops_the_notice(tmp_path):
    """Weather and results are on, and Pro's round 3 has its Phase 1 forecast posted and its start
    an hour past. It is cancelled, and weather is turned off once the save is done: the forecast
    note is dropped, nothing is sent to the forecast channel and the reply names no forecast,
    while the results note is still posted."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    await notes_due(league)
    interaction = await _asked(league)
    await _run_through(league, "apply")
    await league.switch("weather", False)

    await _done(league)

    assert league.texts(PRO_CH.forecast) == []
    assert (await _job(league, "notify_forecast"))["result"] == {"dropped": True}
    assert "forecast" not in reply(interaction)
    assert len(league.texts(PRO_CH.results)) == 1


@pytest.mark.parametrize("finishes", [
    pytest.param(True, id="the round finishes its division"),
    pytest.param(False, id="the division goes on"),
])
async def test_the_wind_down_is_asked_only_where_the_round_finished_its_division(
    tmp_path, finishes,
):
    league = await ongoing_league(tmp_path)
    await league.write("UPDATE seasons SET stage = 'ONGOING_PLACEMENTS' WHERE id = ?", SEASON_ID)
    if finishes:
        for number in (2, 4):
            await _set_status(league, "FINAL", round_id(PRO, number))
    await _asked(league)

    await _run_through(league, "apply")

    wind_downs = [row for row in await change_rows(league.db_path) if row["kind"] == WIND_DOWN]
    assert len(wind_downs) == (1 if finishes else 0)


async def test_a_wind_down_that_stops_stops_at_its_own_job_and_the_cancellation_reports_success(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await league.write("UPDATE seasons SET stage = 'ONGOING_PLACEMENTS' WHERE id = ?", SEASON_ID)
    for number in (2, 4):
        await _set_status(league, "FINAL", round_id(PRO, number))
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE division_id = ?", AM)
    await league.write("UPDATE divisions SET status = 'FINISHED' WHERE id = ?", AM)
    # The database refuses to move the season on to Pending completion.
    await league.write(
        "CREATE TRIGGER refuse_wind_down BEFORE UPDATE OF stage ON seasons "
        "WHEN NEW.stage = 'PENDING_COMPLETION' BEGIN SELECT RAISE(ABORT, 'disk I/O error'); END"
    )
    interaction = await _asked(league)

    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "turn_down"
    assert stopped["change_id"] != (await _change(league))["id"]
    assert (await _change(league))["state"] == "DONE"
    assert CANCELLED in reply(interaction)
    assert "pending completion" not in reply(interaction)
    assert len(_success_lines(league)) == 1
    assert "not done" not in _success_lines(league)[0]


async def test_a_cancelled_round_keeps_its_number(tmp_path):
    league = await ongoing_league(tmp_path)
    await _asked(league)

    await _done(league)

    rows = await league.rows(
        "SELECT id, round_number, status FROM rounds WHERE division_id = ? ORDER BY id", PRO
    )
    assert [(row["round_number"], row["status"]) for row in rows] == [
        (1, "FINAL"), (2, "AWAITING_REPORT_VERDICTS"), (3, "CANCELLED"), (4, "NOT_RUN"),
    ]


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


async def _amendment_in_hand(league: Any, division: int, how: str) -> int | None:
    """Round 4 of *division* moved a day later with `/round amend`, confirmed and in hand on the
    queue: waiting behind Am's round 3 cancellation, stopped at its check-in notice, or stopped
    at its own job removing the round's timed work, which the scheduler refuses. Gives the job it
    waits on, its first not done; None where no amendment is on the queue."""
    if how == "waiting":
        await _stopped_blocker(league)
    else:
        league.bot.round_jobs.cancel_round = MagicMock(
            side_effect=RuntimeError("job store unavailable")
        )
    rid = round_id(division, 4)
    name = "Pro" if division == PRO else "Am"
    await amend_round(league, name, 4, scheduled_at=await _a_day_later(league, rid))
    if how == "stopped":
        await run_queue(league.bot)
    changes = await amendment_changes(league)
    if not changes:
        return None
    steps = await step_rows(league.db_path, changes[0]["id"])
    return next(step["id"] for step in steps if step["done_at"] is None)


@pytest.mark.parametrize(("marked", "how"), [
    pytest.param(PRO, "waiting", id="its division, waiting behind a stopped job"),
    pytest.param(PRO, "stopped", id="its division, stopped at its own job"),
    pytest.param(AM, "stopped", id="another division"),
])
async def test_a_round_cancel_asked_while_a_round_of_its_division_is_being_amended_is_refused_at_once(
    tmp_path, marked, how,
):
    """A `/round amend` moving round 4 of Pro a day later has been confirmed and is on the change
    queue, waiting behind a stopped job or stopped at its own: its new date may yet renumber
    Pro's rounds. Asking to cancel Pro's round 3 meanwhile is refused at once, naming the job the
    amendment waits on, nothing queued and one refusal line written; an amendment of a round of
    Am holds nothing in Pro."""
    league = await ongoing_league(tmp_path, attendance=True)
    job = await _amendment_in_hand(league, marked, how)
    unarmed = list(league.unarmed)

    interaction = await _asked(league)

    if marked == AM:
        assert acknowledgement(interaction).startswith(ACK)
        assert len(await _changes_of(league)) == 1
        return
    assert job is not None
    assert reply(interaction) == BEING_AMENDED.format(job=job)
    assert len(_refusal_lines(league)) == 1
    assert await _changes_of(league) == []
    assert league.unarmed == unarmed
    assert await _status(league) == "NOT_RUN"


# ── An open submission (#439 slice 4b, amendment A, A2) ─────────────────────────────

ACCEPTED = (
    f"❌ Cannot cancel Round 3 — results have already been accepted in its submission channel "
    f"<#{SUBMISSION_CHANNEL}>, and cancelling would lose them."
)


async def _empty_submission(league: Any) -> None:
    """Round 3's race time has passed and its results submission stands open, nothing accepted."""
    await _awaiting_results(league)
    await open_submission(league, R3)


async def _submission_closed(league: Any) -> int | None:
    """Round 3's submission row's `closed`; None once its channel's deletion has removed the row,
    which ends the submission's conversation (design-6-1)."""
    rows = await league.rows("SELECT closed FROM round_submission_channels WHERE round_id = ?", R3)
    return rows[0]["closed"] if rows else None


def _channel_deleted(league: Any) -> bool:
    return ("delete_channel", SUBMISSION_CHANNEL, SUBMISSION_CHANNEL) in league.events


async def test_a_round_whose_open_submission_has_accepted_nothing_is_cancelled_and_its_channel_deleted(
    tmp_path,
):
    """Round 3 of Pro waits for its results, its submission open in channel 690 with nothing
    accepted and a points-configuration picker standing in it. `/round cancel Pro 3`, the queue
    run: round 3 is cancelled, its submission closed, and deleting its channel is the first job
    after the save; the channel is deleted, the picker's row goes with it, and the reply says the
    round was cancelled."""
    league = await ongoing_league(tmp_path)
    await _empty_submission(league)
    await plant_picker(league.db_path, R3, SUBMISSION_CHANNEL)
    interaction = await _asked(league)

    await _done(league)

    assert await _status(league) == "CANCELLED"
    assert await _submission_closed(league) is None
    names = await _names(league)
    assert names[names.index("apply") + 1] == "delete_channel"
    assert json.loads((await _job(league, "delete_channel"))["payload"])["channel_id"] == (
        SUBMISSION_CHANNEL
    )
    assert _channel_deleted(league)
    assert await picker_rows(league.db_path) == []
    assert CANCELLED in reply(interaction)


@pytest.mark.parametrize("accepted", [
    pytest.param({"FEATURE_RACE": "ACTIVE"}, id="ACTIVE"),
    pytest.param({"FEATURE_RACE": "CANCELLED"}, id="CANCELLED"),
    pytest.param({"FEATURE_QUALIFYING": "ACTIVE", "FEATURE_RACE": "ACTIVE"},
                 id="every session in, waiting for round 2"),
])
@pytest.mark.parametrize("when", ["at ask", pytest.param("at run")])
async def test_a_round_whose_submission_has_accepted_a_session_is_refused(
    tmp_path, when, accepted,
):
    """Round 3's open submission has accepted a session: its results (ACTIVE), or the session
    entered as not held (CANCELLED); or it has accepted both its sessions and the round waits for
    round 2, still in its penalty review [RES-SUB-047]. Asked then, or accepted while the
    cancellation waits behind a stopped one: the cancellation is refused in the new words, naming
    the channel, with one ⛔ line, and nothing is written: the round still awaits its results, its
    submission stays open and its timed work stands."""
    league = await ongoing_league(tmp_path, attendance=True)
    if when == "at ask":
        await _empty_submission(league)
        for session, status in accepted.items():
            await accept_session(league, R3, session=session, status=status)
        interaction = await _asked(league)
        assert reply(interaction) == ACCEPTED
        assert await cancellation_changes(league) == []
    else:
        await _stopped_blocker(league)
        interaction = await _asked(league)
        await _empty_submission(league)
        for session, status in accepted.items():
            await accept_session(league, R3, session=session, status=status)
        await _clear_blocker(league)
        assert ACCEPTED in reply(interaction)
        assert CANCELLED not in reply(interaction)
        assert (await _change(league))["state"] == "REFUSED"

    assert len(_refusal_lines(league)) == 1
    assert await _status(league) == "AWAITING_RESULTS"
    assert await _submission_closed(league) == 0
    assert R3 not in league.unarmed
    assert await _round_audits(league) == []
    assert not _channel_deleted(league)


@pytest.mark.parametrize("cleared", ["retried", "discarded", _RENAMED])
async def test_a_submission_channel_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named(
    tmp_path, monkeypatch, cleared,
):
    """Round 3's open, empty submission is closed with the round, but Discord refuses to delete
    its channel: the queue stops at that job, the round already cancelled. Retried once Discord
    allows it, the channel is deleted and nothing is named; discarded, the reply's Not notified
    section and the success line name the channel to delete by hand. Discarded under a name of
    the test's own, which core does not know, it is named in the same words: core reads them from
    the job itself, never by its name."""
    job = "delete_channel"
    if cleared == "discarded under another name":
        from leaguebot.results.services.review import review_posting
        from leaguebot.results.services.submission import result_submission_service

        rename_module_job(
            monkeypatch, steps=(review_posting, "cancellation_steps"),
            planner=(result_submission_service, "close_called_off_on"), old=job,
        )
        job = RENAMED_JOB
    league = await ongoing_league(tmp_path)
    await _empty_submission(league)
    league.channel(SUBMISSION_CHANNEL).delete_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == job
    assert await _status(league) == "CANCELLED"
    assert await _submission_closed(league) == 1

    if cleared == "retried":
        league.channel(SUBMISSION_CHANNEL).delete_fails = None
        await retry_job(league.bot)
        assert _channel_deleted(league)
        assert CANCELLED in reply(interaction)
        assert "Not notified" not in reply(interaction)
    else:
        await discard_job(league.bot)
        named = (f"**Pro** — results submission channel of round 3: it could not be deleted, and "
                 f"a league admin discarded it; delete <#{SUBMISSION_CHANNEL}> by hand")
        assert CANCELLED in reply(interaction)
        assert named in _not_notified(reply(interaction))
        [line] = _success_lines(league)
        assert f"\n  not notified: {named}" in line


#: What a refused cancellation's reply adds of the timed work it removed (#439, slice 8, F2).
REARMING = "Its timed work, removed for the cancellation, is being armed again as it stood."
ARMED_AGAIN = (
    "⏱️ The timed work of round 3 in **Pro** is armed again, `/round cancel` having been refused"
)
REARM_KIND = "season.round.rearm"


async def _rearmings(league: Any) -> list[dict[str, Any]]:
    """Every re-arming of a round's timed work asked of the queue, in the order asked."""
    return [row for row in await change_rows(league.db_path) if row["kind"] == REARM_KIND]


async def test_a_session_accepted_after_the_check_is_refused_by_the_save_and_its_timed_work_armed_again(
    tmp_path,
):
    """Round 3's open submission has accepted nothing when the cancellation is asked and when it
    starts to run, but removing its timed work fails and stops the queue; meanwhile the
    submission accepts a session's results. Retried, the removal goes through and the save
    refuses in the new words and writes nothing: the round still awaits its results and its
    submission stays open. The timed work it removed is armed again, by a change of its own that
    runs once the cancellation has closed: the reply says it is being armed again as it stood, the
    refusal line names the round as being armed again, and a later line says it is armed again."""
    league = await ongoing_league(tmp_path)
    await _empty_submission(league)
    interaction = await _asked(league)
    unarming = league.bot.round_jobs.cancel_round
    league.bot.round_jobs.cancel_round = MagicMock(
        side_effect=RuntimeError("the job store is locked")
    )
    await run_queue(league.bot)
    assert await _stopped_at(league) == "unarm"
    await accept_session(league, R3)

    league.bot.round_jobs.cancel_round = unarming
    await retry_job(league.bot)

    assert ACCEPTED in reply(interaction)
    assert REARMING in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert (await _change(league))["state"] == "DONE"
    assert await _status(league) == "AWAITING_RESULTS"
    assert await _submission_closed(league) == 0
    assert await _round_audits(league) == []
    [refusal] = _refusal_lines(league)
    assert "\n  timed work being armed again: round 3 in Pro" in refusal
    assert not _channel_deleted(league)
    assert [row["state"] for row in await _rearmings(league)] == ["DONE"]
    assert ("results", [R3]) in league.armed
    assert len([line for line in _log_lines(league) if ARMED_AGAIN in line]) == 1


#: What a module of the test's own, signed up to stand in a cancellation's way, refuses in.
_STOOD_IN_THE_WAY = "❌ Cannot cancel Round 3 — a module of the test's own stands in the way."


@pytest.mark.parametrize("where", ["asked", pytest.param("in the save")])
async def test_a_subscriber_s_refusal_stops_the_cancellation_in_the_check_and_the_save_writing_nothing(
    tmp_path, where,
):
    """A module of the test's own signs up to what stands in the way of a cancellation of rounds,
    and is handed the save's rounds: round 3 of Pro. Asked, where it refuses from the first, `/round
    cancel` is refused at once in its words and nothing is queued or removed. In the save, where it
    refuses only once the removal of the timed work has stopped and been retried, the save refuses
    in its words as the backstop: the reply says so and that the timed work is being armed again,
    by a change that runs. Either way one refusal line is written, every round keeps its status,
    no round's cancellation is audited and no channel is posted in."""
    league = await ongoing_league(tmp_path)
    seen: list[tuple[str, list[tuple[int, int, str]]]] = []
    refusing = {"now": where == "asked"}

    async def stands_in_the_way(_db, scope, rounds):
        seen.append((scope, [(each.round_id, each.round_number, each.division_name)
                             for each in rounds]))
        return _STOOD_IN_THE_WAY if refusing["now"] else None

    league.bot.cancellation_refused.subscribe(stands_in_the_way)
    before = await league.rows("SELECT id, status FROM rounds ORDER BY id")

    interaction = await _asked(league)
    if where == "asked":
        assert reply(interaction) == _STOOD_IN_THE_WAY
        assert await cancellation_changes(league) == []
        await run_queue(league.bot)
        assert league.unarmed == []
    else:
        unarming = league.bot.round_jobs.cancel_round
        league.bot.round_jobs.cancel_round = MagicMock(
            side_effect=RuntimeError("the job store is locked")
        )
        await run_queue(league.bot)
        assert await _stopped_at(league) == "unarm"
        refusing["now"] = True
        league.bot.round_jobs.cancel_round = unarming
        await retry_job(league.bot)
        assert _STOOD_IN_THE_WAY in reply(interaction)
        assert REARMING in reply(interaction)
        assert (await _change(league))["state"] == "DONE"
        assert [row["state"] for row in await _rearmings(league)] == ["DONE"]

    assert seen[0] == ("round", [(R3, 3, "Pro")])
    assert len(_refusal_lines(league)) == 1
    assert await league.rows("SELECT id, status FROM rounds ORDER BY id") == before
    assert await _round_audits(league) == []
    assert [league.texts(cid) for cid in _PRO_POSTS] == [[], [], [], []]


async def test_a_re_arming_queued_behind_a_cancellation_that_then_calls_the_round_off_is_dropped(
    tmp_path,
):
    """`/round cancel Pro 3` is asked, and behind it the re-arming of round 3's timed work, as a
    cancellation refused earlier asks it. The queue runs: the cancellation calls round 3 off,
    and the re-arming, finding the round cancelled, is dropped as no longer due: nothing is armed
    and nothing stops the queue."""
    from leaguebot.framework.models.change import ChangeOrigin

    league = await ongoing_league(tmp_path)
    await _asked(league)
    await league.bot.change_queue.ask(
        REARM_KIND,
        {"round_id": R3, "round_number": 3, "division_id": PRO, "division_name": "Pro",
         "command": "/round cancel"},
        what="arming the timed work of round 3 in **Pro** again", origin=ChangeOrigin.BOT,
    )

    await run_queue(league.bot)

    assert await _status(league) == "CANCELLED"
    assert await stopped_job(league.db_path) is None
    assert [row["state"] for row in await _rearmings(league)] == ["DROPPED"]
    assert league.armed == []


# ── A cancellation ends its submission's conversation (#439, slice 6b, C88a) ────────
#
# A round's submission channel has a lane of its own, its pastes taken there as turns. A league
# change that ends the conversation marks it ended in its own save; the lane's waiting turns are
# then found no longer due when they come. The save is checked again inside itself, so a paste
# accepted on the round's lane after the cancellation's check is not lost to it: the
# cancellation's save already reads the submission's accepted sessions afresh, and that test pins
# it against the lanes.

SUBMISSION_TURN = "results.submission.turn"


async def test_a_round_cancellation_ends_its_submission_s_conversation(tmp_path):
    """Round 3 of Pro waits for its results, its submission open in channel 690 with nothing
    accepted. The admin runs `/round cancel Pro 3`; before the queue runs, the manager types
    CANCELLED into channel 690, its turn asked on the round's own lane after the cancellation.
    The queue run: round 3 is cancelled and its submission closed, and the manager's turn is
    then found no longer due — dropped, with nothing saved for the round's sessions and nothing
    posted in the channel by it."""
    from tests.support.change_queue import member

    league = await ongoing_league(tmp_path)
    await _empty_submission(league)
    await _asked(league)
    turn = await league.bot.change_queue.ask(
        SUBMISSION_TURN,
        {"channel_id": SUBMISSION_CHANNEL, "message_id": 6901, "author_id": 77,
         "content": "CANCELLED", "attachments": [],
         "typed_at": league.clock.now.isoformat()},
        actor=member(77), what="a typed answer",
    )
    assert turn is not None

    await run_queue(league.bot)

    assert await _status(league) == "CANCELLED"
    assert await _submission_closed(league) is None
    [row] = [row for row in await change_rows(league.db_path) if row["id"] == turn]
    assert row["state"] == "DROPPED"
    assert await league.rows("SELECT * FROM session_results WHERE round_id = ?", R3) == []
    assert await stopped_job(league.db_path, f"channel:{SUBMISSION_CHANNEL}") is None


async def test_a_cancellation_s_save_finds_a_paste_saved_after_its_check(tmp_path):
    """Round 3 of Pro waits for its results, its submission open in channel 690 with nothing
    accepted, and the admin runs `/round cancel Pro 3`. The cancellation's check passes when it
    runs; then, while its timed work is being removed and before its save, the round's own lane
    accepts the manager's race result (as a paste's turn may, running beside the league). The
    save checks again inside itself and writes nothing: round 3 still awaits its results, its
    submission stays open with the session accepted, and its channel is not deleted. The timed
    work its removal took is armed again, by a re-arming of its own."""
    league = await ongoing_league(tmp_path)
    await _empty_submission(league)
    await _asked(league)

    def _unarm_and_accept(round_id: int, **_kwargs: Any) -> list[str]:
        league.unarmed.append(round_id)
        with contextlib.closing(sqlite3.connect(league.db_path)) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO session_results (round_id, division_id, session_type, "
                "status, config_name, submitted_by, submitted_at) VALUES (?, ?, 'FEATURE_RACE', "
                "'ACTIVE', 'Standard', 77, ?)",
                (R3, R3 // 10, league.clock.now.isoformat()),
            )
        return removed_jobs(round_id)

    league.bot.round_jobs.cancel_round = MagicMock(side_effect=_unarm_and_accept)

    await run_queue(league.bot)

    assert R3 in league.unarmed
    assert await _status(league) == "AWAITING_RESULTS"
    assert await _submission_closed(league) == 0
    assert len(await league.rows("SELECT * FROM session_results WHERE round_id = ?", R3)) == 1
    assert await _round_audits(league) == []
    assert not _channel_deleted(league)
    assert [row["state"] for row in await _rearmings(league)] == ["DONE"]
    assert ("results", [R3]) in league.armed


# ── A round whose every session was entered cancelled (#439, slice 8, Part E) ─────────────────


async def _every_session_entered_cancelled(league: Any) -> None:
    """Round 3's open submission has accepted its qualifying and its race, each entered as not
    held, and the round has not yet ended."""
    await _submission_open(league)
    for session in ("FEATURE_QUALIFYING", "FEATURE_RACE"):
        await accept_session(league, R3, session=session, status="CANCELLED")


async def _ended_not_held(league: Any) -> None:
    """Round 3 has ended cancelled because every session of it was entered as not held."""
    await _every_session_entered_cancelled(league)
    await league.write("UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = ?", R3)


@pytest.mark.parametrize(("setup", "text"), [
    pytest.param(_every_session_entered_cancelled, ACCEPTED,
                 id="before the change is taken up"),
    pytest.param(_ended_not_held, "❌ Round 3 in **Pro** is already cancelled.",
                 id="after the change is taken up"),
])
async def test_round_cancel_refuses_a_round_whose_every_session_was_entered_cancelled(
    tmp_path, setup, text,
):
    """Every session of round 3 in Pro was entered as not held. Before the round has ended,
    `/round cancel` for it is refused as having accepted a session, naming its submission
    channel; once it has ended cancelled, as already cancelled. Either way at once, with one ⛔
    line, no cancellation asked, no timed work removed and its status unchanged (core specification
    [COR-CAN-003])."""
    league = await ongoing_league(tmp_path, attendance=True)
    await setup(league)
    before = await _status(league)

    interaction = await _asked(league)

    assert reply(interaction) == text
    assert len(_refusal_lines(league)) == 1
    assert await cancellation_changes(league) == []
    await run_queue(league.bot)
    assert R3 not in league.unarmed
    assert await _status(league) == before
