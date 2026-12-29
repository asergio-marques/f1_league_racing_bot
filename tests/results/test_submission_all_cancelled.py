"""A round whose every session is cancelled (#439, slice 6b, C47a).

Where the last paste of a submission enters its session as CANCELLED and every other session was
cancelled too, there are no Provisional Results to carry the cancelled sessions' notes [RES-SUB-056]
and the round skips both review stages [RES-SUB-055]. The turn hands
`results.submission.all_cancelled` to the league: it posts each session's "This session was
cancelled." line in the division's results channel, each recorded as that session's results
message, and then asks round 3's own lane for `results.submission.close_channel`, which says
"⏭️" in the submission channel and deletes it. That deletion is the conversation ending itself,
so where Discord refuses it, only the round's lane stops (decision 25).

The league is `ongoing_league`'s, results on: Pro's round 3 awaits results, its submission open in
channel `SUBMISSION_CHANNEL`, its Feature Qualifying already entered as cancelled; the admin (77)
holds the league managers' role and types CANCELLED for the Feature Race, the last session.

**The round ends cancelled** (#439, slice 8, Part E; owner 2026-10-23, "Fold in: round
cancelled"). The change's first job, `end_round`, marks round 3 CANCELLED and not held in one
save, with its `round.status` audit, finishing Pro where it was the last round outstanding and
winding the season down where that was the last division (core specification [COR-RND-018]). It
cannot be discarded:
without it the round would never finish and the season could never be completed. Its calendar is
reposted struck through where one was posted, and the log channel gets one `Round cancelled` line,
naming any job discarded with its fix. Where `end_round` finds a session no longer entered as
cancelled, it writes nothing, and the channel still closes.
"""
from __future__ import annotations

import importlib
from contextlib import ExitStack
from typing import Any
from unittest.mock import AsyncMock, patch

import discord
import pytest

from leaguebot.core.models.round import RoundFormat
from leaguebot.results.services.submission.result_submission_service import get_sessions_for_format
from leaguebot.results.utils import results_formatter
from tests.support.change_queue import (
    MANAGER_ROLE_ID,
    change_rows,
    discard_job,
    http_error,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    typed_message,
)
from tests.support.season_league import (
    ADMIN_ID,
    AM,
    RENAMED_JOB,
    CALL_MESSAGES,
    DIVISIONS,
    OPENING_POSTED,
    PRO,
    SEASON_ID,
    SHEET_POSTED,
    SUBMISSION_CHANNEL,
    SeasonLeague,
    accept_session,
    complete_season,
    notices_handed,
    ongoing_league,
    open_submission,
    opening_posts_up,
    rename_module_job,
    reply,
    round_id,
)
from tests.support.session_posts import record_session_post, session_post

ALL_CANCELLED_KIND = "results.submission.all_cancelled"
CLOSE_KIND = "results.submission.close_channel"
ROUND_3 = round_id(PRO, 3)
RESULTS = DIVISIONS[PRO][3].results
LANE = f"channel:{SUBMISSION_CHANNEL}"
CALENDAR = DIVISIONS[PRO][3].calendar

#: The refusal of a Discard on the round's ending.
CANNOT_DISCARD_END = (
    "⛔ This job can't be discarded: without it round 3 in **Pro** would never finish, and "
    "season 3 could not be completed. Fix what stopped it and press **Retry**."
)
#: How a discarded calendar repost is named beneath the round's line (W1).
CALENDAR_DISCARDED = (
    "**Pro** — calendar: the calendar could not be posted, and a league admin discarded it; run "
    "`/division calendar-sync` while the season is still being raced"
)
_HEADED_BY_A_CODE_NAME = pytest.mark.xfail(
    strict=True, reason="#1149: the log line of a round ending cancelled is not headed in words",
)
#: The head of the line that records the round ending cancelled.
ENDED_LINE = "| Round cancelled | Success"
CHECKIN = DIVISIONS[PRO][3].checkin
FORECAST = DIVISIONS[PRO][3].forecast
#: What sets each module's "round cancelled" notice apart, in `/round cancel`'s words (Q-E5).
CHECKIN_NOTICE = "There is no check-in to answer for it, and nobody is charged for it."
FORECAST_NOTE = "No weather forecast will be posted for it."
RESULTS_NOTE = "No results will be posted for it."
STANDINGS_NOTE = "The standings do not change for it."
STANDINGS = DIVISIONS[PRO][3].standings

QUALIFYING, RACE = (
    results_formatter.format_session_label(session, is_sprint=False)
    for session in get_sessions_for_format(RoundFormat.NORMAL)[:2]
)

async def _league(tmp_path: Any, **modules: bool) -> SeasonLeague:
    """The league of the module docstring, the race not yet entered; *modules* turn weather or
    attendance on beside results."""
    league = await ongoing_league(tmp_path, **modules)
    league.roles_held[ADMIN_ID] = {MANAGER_ROLE_ID}
    await league.write("UPDATE rounds SET status = 'AWAITING_RESULTS' WHERE id = ?", ROUND_3)
    await open_submission(league, ROUND_3)
    sub = league.channel(SUBMISSION_CHANNEL)
    if not isinstance(getattr(sub, "posted", None), list):
        sub.posted = []
    await accept_session(league, ROUND_3, session="FEATURE_QUALIFYING", status="CANCELLED")
    return league


async def _cancel_the_race(league: SeasonLeague) -> None:
    """The admin types CANCELLED for the race in round 3's submission channel, and the results
    cog hears it."""
    from leaguebot.results.cogs.results_cog import ResultsCog

    message = typed_message(
        league.channel(SUBMISSION_CHANNEL), league._member(ADMIN_ID), "CANCELLED",
        created_at=league.clock.now,
    )
    await ResultsCog(league.bot).on_message(message)


async def _recorded(league: SeasonLeague) -> dict[str, int | None]:
    """Each of round 3's sessions, by type, with the results message recorded for it."""
    recorded: dict[str, int | None] = {}
    for row in await league.rows(
        "SELECT session_type FROM session_results WHERE round_id = ?", ROUND_3,
    ):
        post = await session_post(league.db_path, ROUND_3, row["session_type"])
        recorded[row["session_type"]] = None if post is None else post.message_id
    return recorded


async def _round(league: SeasonLeague) -> tuple[str, int]:
    """Round 3's status, and whether it is marked as not held."""
    [row] = await league.rows("SELECT status, not_held FROM rounds WHERE id = ?", ROUND_3)
    return row["status"], row["not_held"]


async def _round_audits(league: SeasonLeague) -> list[tuple[Any, ...]]:
    """Each `round.status` audit of round 3's division: actor, old status, new status."""
    rows = await league.rows(
        "SELECT actor_id, old_value, new_value FROM audit_entries "
        "WHERE change_type = 'round.status' AND division_id = ? ORDER BY id", PRO,
    )
    return [(row["actor_id"], row["old_value"], row["new_value"]) for row in rows]


def _ended_lines(league: SeasonLeague) -> list[str]:
    """The log channel's lines recording a round ending cancelled."""
    return [line for line in league.bot.log_channel.sent if ENDED_LINE in line]


async def _stopped_at(league: SeasonLeague) -> str | None:
    job = await stopped_job(league.db_path)
    return None if job is None else job["name"]


async def _closed(league: SeasonLeague) -> bool:
    [row] = await league.rows(
        "SELECT closed FROM round_submission_channels WHERE round_id = ?", ROUND_3
    )
    return bool(row["closed"])


async def test_every_session_cancelled_posts_each_line_recorded_before_the_channel_closes(
    tmp_path,
):
    """Round 3's qualifying was entered as cancelled; the admin types CANCELLED for the race.
    When the queue runs, `results.submission.all_cancelled` is asked on the league lane, its first
    job `end_round`, which ends round 3 cancelled and marked as not held. Pro's
    results channel carries one "This session was cancelled." line for the qualifying and one for
    the race, each recorded as its session's results message. Only after both are posted does
    `results.submission.close_channel`, on round 3's lane, say "⏭️" in the submission channel and
    delete it, closing the submission row. No penalty review is asked and the queue is not
    stopped. The results channel's "round cancelled" note comes after both lines."""
    league = await _league(tmp_path)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    changes = await change_rows(league.db_path)
    [handed] = [row for row in changes if row["kind"] == ALL_CANCELLED_KIND]
    assert handed["lane"] == "league"
    assert (await step_rows(league.db_path, handed["id"]))[0]["name"] == "end_round"
    assert await _round(league) == ("CANCELLED", 1)
    [closing] = [row for row in changes if row["kind"] == CLOSE_KIND]
    assert closing["lane"] == LANE
    assert not [row for row in changes if row["kind"] == "results.review.open"]

    results = league.channel(RESULTS)
    recorded = await _recorded(league)
    lines = {}
    for session, label in (("FEATURE_QUALIFYING", QUALIFYING), ("FEATURE_RACE", RACE)):
        message_id = recorded[session]
        assert message_id is not None, session
        content = results.messages[message_id].content
        assert "This session was cancelled" in content and label in content
        lines[session] = message_id

    sent = [event for event in league.events if event[0] == "send" and event[1] == RESULTS]
    deleted = [index for index, event in enumerate(league.events)
               if event[0] == "delete_channel" and event[1] == SUBMISSION_CHANNEL]
    assert deleted, "the submission channel was not deleted"
    posted_at = [league.events.index(event) for event in sent if event[2] in lines.values()]
    assert len(posted_at) == 2 and max(posted_at) < deleted[0]
    texts = league.texts(RESULTS)
    [note] = [index for index, text in enumerate(texts) if RESULTS_NOTE in text]
    assert all(index < note for index, text in enumerate(texts)
               if "This session was cancelled" in text)
    assert "⏭️" in "\n".join(league.texts(SUBMISSION_CHANNEL))
    assert await _closed(league)


async def test_a_refused_deletion_of_an_all_cancelled_channel_stops_only_the_round_s_lane(
    tmp_path,
):
    """Discord refuses to delete round 3's submission channel. The admin types CANCELLED for the
    race. When the queue runs, both cancelled lines are posted and recorded in the results
    channel, then round 3's own lane stops at the channel's deletion; the league lane is not
    stopped, and the channel stands."""
    league = await _league(tmp_path)
    league.channel(SUBMISSION_CHANNEL).delete_fails = http_error(
        status=403, text="Missing Permissions"
    )

    await _cancel_the_race(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, LANE)
    assert job is not None and job["name"] == "delete_channel"
    assert await stopped_job(league.db_path, "league") is None
    assert all(message_id is not None for message_id in (await _recorded(league)).values())
    assert not any(event[0] == "delete_channel" and event[1] == SUBMISSION_CHANNEL
                   for event in league.events)


# ---------------------------------------------------------------------------
# The round ends cancelled (#439, slice 8, Part E)
# ---------------------------------------------------------------------------


async def test_a_round_whose_every_session_is_cancelled_ends_cancelled_with_its_audit(tmp_path):
    """Round 3 awaits its results, its qualifying entered as cancelled; the admin types CANCELLED
    for the race. When the queue runs, round 3 is CANCELLED and marked as not held, and one
    `round.status` audit records the admin moving it from AWAITING_RESULTS to CANCELLED
    (core specification [COR-RND-019]). Rounds 1, 2 and 4 keep their statuses: round 2, still in
    its penalty review, holds nothing up, and round 3's channel never says that it waits for it
    [RES-SUB-052, RES-SUB-055]."""
    league = await _league(tmp_path)
    before = await league.rows(
        "SELECT id, status FROM rounds WHERE division_id = ? AND id != ? ORDER BY id", PRO, ROUND_3
    )

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _round(league) == ("CANCELLED", 1)
    assert await _round_audits(league) == [(ADMIN_ID, '"AWAITING_RESULTS"', '"CANCELLED"')]
    after = await league.rows(
        "SELECT id, status FROM rounds WHERE division_id = ? AND id != ? ORDER BY id", PRO, ROUND_3
    )
    assert [(row["id"], row["status"]) for row in after] == [
        (row["id"], row["status"]) for row in before
    ]
    assert (round_id(PRO, 2), "AWAITING_REPORT_VERDICTS") in [
        (row["id"], row["status"]) for row in after
    ]
    assert "cannot be posted yet" not in "\n".join(league.texts(SUBMISSION_CHANNEL))


async def test_a_resubmission_entering_every_session_cancelled_ends_the_round_cancelled(
    tmp_path, monkeypatch,
):
    """Round 3 of Pro is in its penalty review, awaiting its report verdicts. Alex, a league
    manager, presses Resubmit and types CANCELLED for its qualifying and then for its race. When
    the queue runs, `results.submission.all_cancelled` reads the drivers' names and then runs
    `end_round` (the round holding standings to withdraw), round 3 is
    CANCELLED and marked as not held, and one `round.status` audit records it moving from
    AWAITING_REPORT_VERDICTS to CANCELLED; the resubmission closes channel 702 rather than
    asking the review again (core specification [COR-RND-018]). No review following, the channel
    was never told that the results are being posted."""
    from leaguebot.framework.db.database import get_connection
    from tests.results.test_resubmission_changes import (
        REVIEW_OPEN,
        ROUND_ID as REVIEWED_ROUND,
        _changes,
        _press_resubmit,
        _reviewing,
        _type,
    )
    from tests.results.test_review_open_change import SUBMISSION_CHANNEL as REVIEW_CHANNEL

    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    asked_before = len(await _changes(league, REVIEW_OPEN))

    await _type(league, "CANCELLED")
    await _type(league, "CANCELLED")

    assert await stopped_job(league.db_path) is None
    [handed] = await _changes(league, ALL_CANCELLED_KIND)
    names = [row["name"] for row in await step_rows(league.db_path, handed["id"])]
    assert names[:2] == ["names", "end_round"]
    async with get_connection(league.db_path) as db:
        [row] = await (await db.execute(
            "SELECT status, not_held, division_id FROM rounds WHERE id = ?", (REVIEWED_ROUND,)
        )).fetchall()
        audits = await (await db.execute(
            "SELECT old_value, new_value FROM audit_entries "
            "WHERE change_type = 'round.status' AND division_id = ? ORDER BY id",
            (row["division_id"],),
        )).fetchall()
    assert (row["status"], row["not_held"]) == ("CANCELLED", 1)
    assert [(audit["old_value"], audit["new_value"]) for audit in audits] == [
        ('"AWAITING_REPORT_VERDICTS"', '"CANCELLED"')
    ]
    assert ("delete_channel", REVIEW_CHANNEL, REVIEW_CHANNEL) in league.events
    assert len(await _changes(league, REVIEW_OPEN)) == asked_before
    said = [str(message.content)
            for message in league.channel(REVIEW_CHANNEL).held_at_deletion.values()]
    assert said and not [text for text in said if text.startswith("⏳ Posting")]


async def test_the_last_round_ending_cancelled_finishes_the_division_and_winds_the_season_down(
    tmp_path,
):
    """Every other round of the season is done: Pro's rounds 1 and 2 are final and its round 4
    was called off, and Am is finished. The admin types CANCELLED for round 3's race, its
    qualifying already entered as cancelled. When the queue runs, round 3 ends cancelled, Pro
    finishes, the season moves on to pending completion and its wind-down is asked. A
    `/season complete` then is asked of the queue, not refused on round 3's account
    [COR-RND-015, COR-RND-019]."""
    league = await _league(tmp_path)
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE id IN (?, ?)",
                       round_id(PRO, 1), round_id(PRO, 2))
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", round_id(PRO, 4))
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE division_id = ?", AM)
    await league.write("UPDATE divisions SET status = 'FINISHED' WHERE id = ?", AM)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _round(league) == ("CANCELLED", 1)
    [division] = await league.rows("SELECT status FROM divisions WHERE id = ?", PRO)
    assert division["status"] == "FINISHED"
    [season] = await league.rows("SELECT stage FROM seasons WHERE id = ?", SEASON_ID)
    assert season["stage"] == "PENDING_COMPLETION"
    kinds = [row["kind"] for row in await change_rows(league.db_path)]
    assert "season.wind_down" in kinds

    await complete_season(league)

    assert "season.complete" in [row["kind"] for row in await change_rows(league.db_path)]


async def test_the_round_ending_cancelled_is_struck_through_on_its_calendar_reposted(tmp_path):
    """Pro's calendar was posted. Round 3 ends cancelled when the admin types CANCELLED for its
    race: Pro's calendar is posted again, once, with round 3 shown as cancelled (core specification
    [COR-RND-020])."""
    league = await _league(tmp_path)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    calendar = league.texts(CALENDAR)
    assert len(calendar) == 1 and calendar[0].count("— Cancelled") == 1


async def test_no_calendar_is_posted_where_none_stood(tmp_path):
    """Pro's calendar was never posted. Round 3 ends cancelled when the admin types CANCELLED for
    its race, and no calendar is posted (core specification [COR-CAL-011])."""
    league = await _league(tmp_path)
    await league.write("UPDATE divisions SET calendar_message_ids = NULL WHERE id = ?", PRO)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _round(league) == ("CANCELLED", 1)
    assert league.texts(CALENDAR) == []


@_HEADED_BY_A_CODE_NAME
async def test_a_discarded_calendar_is_named_with_division_calendar_sync(tmp_path):
    """Discord refuses Pro's calendar repost after round 3 ends cancelled, and a league admin
    discards it. The round stays cancelled, and the log channel's `Round cancelled` line names
    the calendar as not notified, with `/division calendar-sync` to put it right (core specification
    [COR-CAL-023];
    W1)."""
    league = await _league(tmp_path)
    league.channel(CALENDAR).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Access")

    await _cancel_the_race(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_calendar"
    await discard_job(league.bot)

    assert await _round(league) == ("CANCELLED", 1)
    [line] = _ended_lines(league)
    assert f"\n  not notified: {CALENDAR_DISCARDED}" in line


async def test_the_round_s_ending_cannot_be_discarded(tmp_path):
    """The round's ending stops on a fault of the database. A league admin's Discard is refused,
    saying round 3 would never finish and season 3 could not be completed; the queue stays
    stopped at `end_round`, round 3 still awaits its results, and nothing is recorded as
    discarded. Once the fault is lifted, Retry ends the round cancelled (core specification
    [COR-RND-019])."""
    league = await _league(tmp_path)

    with patch("leaguebot.core.services.seasons.season_service.refresh_division_status_on",
               new=AsyncMock(side_effect=RuntimeError("disk I/O error"))):
        await _cancel_the_race(league)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "end_round"
        discarding = await discard_job(league.bot)

        assert CANNOT_DISCARD_END in reply(discarding)
        assert await _stopped_at(league) == "end_round"
        assert await league.rows(
            "SELECT * FROM audit_entries WHERE change_type = 'CHANGE_JOB_DISCARDED'"
        ) == []
        assert await _round(league) == ("AWAITING_RESULTS", 0)

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _round(league) == ("CANCELLED", 1)


@_HEADED_BY_A_CODE_NAME
async def test_the_round_s_ending_is_written_once_to_the_log_channel(tmp_path):
    """Round 3 ends cancelled when the admin types CANCELLED for its race. The log channel gets
    one line, naming the admin, `Round cancelled | Success`, the division, the round and the
    reason, "every session was entered as not held" (core specification [COR-RND-019])."""
    league = await _league(tmp_path)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    [line] = _ended_lines(league)
    assert f"<@{ADMIN_ID}>" in line.split(ENDED_LINE)[0]
    assert "\n  division: Pro\n  round: 3\n  reason: every session was entered as not held" in line


async def test_an_ending_that_finds_a_session_not_cancelled_writes_nothing_and_still_closes_the_channel(
    tmp_path,
):
    """The admin types CANCELLED for round 3's race and the turn hands the round's ending to the
    league. Before it runs, round 3's qualifying is found entered with results after all. When
    the ending runs, round 3 keeps awaiting its results, unmarked; no `round.status` audit is
    written and no `Round cancelled` line; round 3's submission channel is still closed."""
    league = await _league(tmp_path)

    await _cancel_the_race(league)
    for _ in range(40):
        if any(row["kind"] == ALL_CANCELLED_KIND for row in await change_rows(league.db_path)):
            break
        await run_queue(league.bot, steps=1)
    else:
        raise AssertionError("the round's ending was never asked")
    await league.write(
        "UPDATE session_results SET status = 'ACTIVE' WHERE round_id = ? AND session_type = ?",
        ROUND_3, "FEATURE_QUALIFYING",
    )
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _round(league) == ("AWAITING_RESULTS", 0)
    assert await _round_audits(league) == []
    assert _ended_lines(league) == []
    assert await _closed(league)


async def test_a_first_pass_ending_cancelled_plans_no_names_and_no_standings_jobs(tmp_path):
    """A first submission of round 3 ends cancelled, so the round holds no standings. Its change
    opens with `end_round`, and plans no reading of names, no standings post and no deletion of
    one [RES-SUB-056]."""
    league = await _league(tmp_path)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    [handed] = [row for row in await change_rows(league.db_path)
                if row["kind"] == ALL_CANCELLED_KIND]
    names = [row["name"] for row in await step_rows(league.db_path, handed["id"])]
    assert names[0] == "end_round"
    assert not {"names", "post_standings", "delete_message"} & set(names)


# ---------------------------------------------------------------------------
# Its notices, and its call and forecast left until the day after (Part E, E3)
# ---------------------------------------------------------------------------


def _sends(league: SeasonLeague, channel_id: int, phrase: str) -> list[Any]:
    """Each send to channel *channel_id* whose content carries *phrase*."""
    from tests.support.season_league import _content

    return [call for call in league.channel(channel_id).send.call_args_list
            if phrase in _content(call)]


@pytest.mark.parametrize("weather, attendance", [
    pytest.param(True, True, id="every module on"),
    pytest.param(False, False, id="weather and attendance off"),
])
async def test_a_round_ending_cancelled_posts_the_round_cancelled_notices_in_check_in_forecast_and_results(
    tmp_path, weather, attendance,
):
    """Round 3 (Silverstone) ends cancelled when the admin types CANCELLED for its race. Each
    module that is on posts its "round cancelled" notice once, in `/round cancel`'s words, word
    for word, silently and mentioning nobody: Pro's check-in channel a notice, Pro's forecast,
    results and standings channels a note, each naming the round and its track; no round's notice
    pings the division role (owner, #757). A module that is off posts nothing (owner, check 1,
    "Post the notices"; Q-E5)."""
    league = await _league(tmp_path, weather=weather, attendance=attendance)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [results] = _sends(league, RESULTS, RESULTS_NOTE)
    assert str(results.args[0]) == (
        "📢 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. No results will "
        "be posted for it."
    )
    assert results.kwargs.get("silent") is True
    [standings] = _sends(league, STANDINGS, STANDINGS_NOTE)
    assert str(standings.args[0]) == (
        "📢 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. The standings "
        "do not change for it."
    )
    assert standings.kwargs.get("silent") is True
    forecasts = _sends(league, FORECAST, FORECAST_NOTE)
    checkins = _sends(league, CHECKIN, CHECKIN_NOTICE)
    if not weather:
        assert forecasts == [] and checkins == []
        return
    [forecast] = forecasts
    assert str(forecast.args[0]) == (
        "📢 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. No weather "
        "forecast will be posted for it."
    )
    assert forecast.kwargs.get("silent") is True
    [checkin] = checkins
    assert str(checkin.args[0]) == (
        "📢 **Round 3 Cancelled: Pro**\nRound 3 (Silverstone) has been cancelled. There is no "
        "check-in to answer for it, and nobody is charged for it."
    )
    assert checkin.kwargs.get("silent") is True


async def test_a_round_ending_cancelled_hands_its_division_to_the_notices_hook(tmp_path):
    """Round 3 ends cancelled when the admin types CANCELLED for its race. Inside the save that
    ends it, on that save's own connection, the hook the modules' notices are planned through is
    called once, handed the round scope and Pro's round 3: Pro's id, name and season, and the
    round's number and track."""
    league = await _league(tmp_path)
    handed = notices_handed(league)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert [
        (scope, {key: target[key] for key in ("division_id", "division_name", "season_id",
                                               "round_number", "track_name")}, in_save)
        for scope, target, in_save in handed
    ] == [("round", {"division_id": PRO, "division_name": "Pro", "season_id": SEASON_ID,
                     "round_number": 3, "track_name": "Silverstone"}, True)]


async def test_a_round_ending_cancelled_leaves_its_call_and_forecast_until_the_day_after(
    tmp_path,
):
    """Weather and attendance are on, and round 3's check-in call, last notice and announcement
    stand in Pro's check-in channel. Round 3 ends cancelled when the admin types CANCELLED for its
    race: none of the three is deleted, the call's record stays, nothing is deleted in Pro's
    forecast channel, and round 3's timed work, its clean-ups a day after the start among it, is
    not removed (owner, check 1, "Day after, as usual"; [ATT-CAN-017, WTH-STD-006])."""
    league = await _league(tmp_path, weather=True, attendance=True)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _round(league) == ("CANCELLED", 1)
    assert all(message_id in league.channel(CHECKIN).messages for message_id in CALL_MESSAGES)
    assert not [event for event in league.events
                if event[0] == "delete" and event[1] in (CHECKIN, FORECAST)]
    assert len(await league.rows(
        "SELECT * FROM rsvp_embed_messages WHERE round_id = ?", ROUND_3
    )) == 1
    assert ROUND_3 not in league.unarmed


@_HEADED_BY_A_CODE_NAME
async def test_a_discarded_notice_is_named_in_the_round_s_log_line(tmp_path):
    """Weather is on, and Discord refuses Pro's forecast note after round 3 ends cancelled. The
    queue stops at the note; a league admin discards it. The results note is still posted, and
    the round's one `Round cancelled` line names the forecast channel as not notified, the notice
    discarded (core specification [COR-RND-022])."""
    league = await _league(tmp_path, weather=True)
    league.channel(FORECAST).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Access")

    await _cancel_the_race(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "notify_forecast"
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(_sends(league, RESULTS, RESULTS_NOTE)) == 1
    [line] = _ended_lines(league)
    assert ("\n  not notified: **Pro** — forecast channel: the notice could not be posted, and a "
            "league admin discarded it") in line


@_HEADED_BY_A_CODE_NAME
@pytest.mark.parametrize("unset, target, command", [
    pytest.param("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?",
                 "forecast channel", "/weather channel", id="forecast"),
    pytest.param("UPDATE attendance_division_config SET rsvp_channel_id = NULL "
                 "WHERE division_id = ?", "check-in channel", "/attendance channel rsvp",
                 id="check-in"),
])
async def test_a_channel_never_set_is_named_with_its_command_in_the_round_s_log_line(
    tmp_path, unset, target, command,
):
    """Weather and attendance are on, and Pro has no forecast channel set, or no check-in channel.
    Round 3 ends cancelled when the admin types CANCELLED for its race: the queue does not stop,
    the results note is still posted, and the round's one `Round cancelled` line names "**Pro** —
    forecast channel: no channel is set; set one with `/weather channel`", or the check-in
    channel with `/attendance channel rsvp` (owner, #757, 2026-12-07)."""
    league = await _league(tmp_path, weather=True, attendance=True)
    await league.write(unset, PRO)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(_sends(league, RESULTS, RESULTS_NOTE)) == 1
    [line] = _ended_lines(league)
    assert f"\n  not notified: **Pro** — {target}: no channel is set; set one with `{command}`" in line


# ---------------------------------------------------------------------------
# Its check-in record, beneath its line (Part E, E3b; owner, check 2, "Write the record")
# ---------------------------------------------------------------------------


#: The heading of round 3's check-in record in the log channel.
RECORD_HEADING = "\n  check-in, Pro, Round 3 (Silverstone):"

#: The job that reads round 3's check-in, as attendance names it.
READ_CHECK_IN = "read_check_in"
#: The case of attendance's job reading the check-in run under a name of the test's own.
_RENAMED = pytest.param(True, id="under another name")


def _read_check_in_renamed(monkeypatch: Any) -> str:
    """Attendance's job reading a round's check-in runs under a name of the test's own
    (`rename_module_job`), which neither results nor core knows; give that name."""
    check_in_record = importlib.import_module("leaguebot.attendance.services.check_in.check_in_record")
    rename_module_job(
        monkeypatch, steps=(check_in_record, "read_check_in_steps"),
        planner=(check_in_record, "read_check_in_on"), old=READ_CHECK_IN,
    )
    return RENAMED_JOB


@_HEADED_BY_A_CODE_NAME
@pytest.mark.parametrize("renamed", [pytest.param(False, id="as attendance names it"), _RENAMED])
async def test_a_round_ending_cancelled_writes_its_check_in_record_beneath_its_line(
    tmp_path, monkeypatch, renamed,
):
    """Attendance is on. Round 3's check-in recorded Liam as accepted and Marco as giving no
    answer, and the reserves were distributed, Liam sent to Echo Racing. Round 3 ends
    cancelled when the admin types CANCELLED for its race: beneath its `Round cancelled` line,
    after the reason, the log channel shows the round's check-in, every driver grouped by their
    answer and Liam to Echo Racing, as `/round cancel` writes it
    [ATT-CAN-025, ATT-CAN-026]. It does so word for word with attendance's job reading it run
    under a name of the test's own: the line reads the record from the job's own result, never by
    its name."""
    from tests.support.season_league import ECHO, LIAM, profile_id

    if renamed:
        _read_check_in_renamed(monkeypatch)
    league = await _league(tmp_path, attendance=True)
    await league.write(
        "UPDATE driver_round_attendance SET assigned_team_id = ? "
        "WHERE round_id = ? AND driver_profile_id = ?", ECHO, ROUND_3, profile_id(LIAM),
    )

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [line] = _ended_lines(league)
    record = (
        RECORD_HEADING
        + "\n    accepted: `<@101>`"
        + "\n    tentative: none"
        + "\n    declined: none"
        + "\n    no answer: `<@102>`"
        + "\n    reserves: `<@101>` to Echo Racing"
    )
    assert record in line
    assert line.index("reason: every session was entered as not held") < line.index(record)


#: How a discarded read of round 3's check-in is named beneath the round's line (owner, check 2).
CHECK_IN_DISCARDED = "the check-in record of round 3 in **Pro** was not written"


def _check_in_read_failing() -> ExitStack:
    """The check-in record's `checkin_record` raises, as a fault of the database would: in
    attendance's own module, and in each module that holds its own reference to it, core's among
    them for as long as the record is read there."""
    stack = ExitStack()
    failing = AsyncMock(side_effect=RuntimeError("disk I/O error"))
    for module_name in ("leaguebot.attendance.services.check_in.check_in_record",
                        "leaguebot.attendance.services.check_in.check_in_clean_up",
                        "leaguebot.core.services.cancellations.cancellation_notice_service",
                        "leaguebot.core.services.cancellations.cancellation_changes",
                        "leaguebot.results.services.submission.submission_changes"):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        if hasattr(module, "checkin_record"):
            stack.enter_context(patch.object(module, "checkin_record", failing))
    return stack


@_HEADED_BY_A_CODE_NAME
@pytest.mark.parametrize("renamed", [pytest.param(False, id="as attendance names it"), _RENAMED])
async def test_a_discarded_check_in_record_is_named_and_the_round_still_ends_cancelled(
    tmp_path, monkeypatch, renamed,
):
    """Attendance is on and round 3's check-in call was posted. Round 3 ends cancelled when the
    admin types CANCELLED for its race, but reading its check-in fails on a fault of the
    database, and the queue stops at `read_check_in`. A league admin discards it. Round 3 is
    CANCELLED, the queue runs on with nothing left stopped, and the round's one
    `Round cancelled` line carries no check-in record and names the record, under what was not
    done, as not written ([ATT-CAN-025]; owner, check 2, "Write the record"). It does so word
    for word with the job run under a name of the test's own: the line takes the job's own words
    for its discard, never naming it."""
    job = _read_check_in_renamed(monkeypatch) if renamed else READ_CHECK_IN
    league = await _league(tmp_path, attendance=True)

    with _check_in_read_failing():
        await _cancel_the_race(league)
        await run_queue(league.bot)
        assert await _stopped_at(league) == job
        await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _round(league) == ("CANCELLED", 1)
    [line] = _ended_lines(league)
    assert f"\n  not done: {CHECK_IN_DISCARDED}" in line
    assert RECORD_HEADING not in line


@_HEADED_BY_A_CODE_NAME
async def test_no_check_in_record_is_written_where_no_call_was_posted(tmp_path):
    """Attendance is on, but round 3's check-in call was never posted, so it recorded nobody.
    Round 3 ends cancelled when the admin types CANCELLED for its race: its `Round cancelled`
    line is written with no check-in record beneath it [ATT-CAN-027]."""
    league = await _league(tmp_path, attendance=True)
    await league.write("DELETE FROM driver_round_attendance WHERE round_id = ?", ROUND_3)
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", ROUND_3)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [line] = _ended_lines(league)
    assert "check-in, Pro" not in line


@_HEADED_BY_A_CODE_NAME
async def test_no_check_in_record_is_written_while_attendance_is_off(tmp_path):
    """Attendance is off, though round 3's check-in recorded Liam and Marco. Round 3 ends
    cancelled when the admin types CANCELLED for its race: its `Round cancelled` line is written
    with no check-in record beneath it [ATT-CAN-001]."""
    league = await _league(tmp_path)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [line] = _ended_lines(league)
    assert "check-in, Pro" not in line


async def test_a_round_ending_cancelled_asks_attendance_for_its_check_in_read(tmp_path):
    """Attendance is on. Round 3 ends cancelled when the admin types CANCELLED for its race.
    Inside the save that ends it, on that save's own connection, attendance's share of a round's
    review (`AttendanceAfterReview`, as the builder hands it) is asked once for the reading of
    round 3's check-in, handed Pro's round 3: its id and number, Pro's id and name, the season's
    id and number, and its track. The reading it plans is the change's first job after the
    ending, where it stood before."""
    from leaguebot.attendance.services.check_in import check_in_record

    league = await _league(tmp_path, attendance=True)
    handed: list[tuple[bool, dict[str, Any]]] = []

    async def check_in_read_on(db: Any, target: dict[str, Any]) -> Any:
        handed.append((db.in_transaction, dict(target)))
        return list(await check_in_record.read_check_in_on(db, target))

    with patch.object(league.bot.attendance_after_review, "check_in_read_on", check_in_read_on,
                      create=True):
        await _cancel_the_race(league)
        await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert handed == [(True, {
        "round_id": ROUND_3, "division_id": PRO, "division_name": "Pro", "season_id": SEASON_ID,
        "season_number": 3, "round_number": 3, "track_name": "Silverstone",
    })]
    [change] = [row for row in await change_rows(league.db_path)
                if row["kind"] == ALL_CANCELLED_KIND]
    names = [row["name"] for row in await step_rows(league.db_path, change["id"])]
    assert names[:2] == ["end_round", READ_CHECK_IN]


async def test_a_round_ending_cancelled_plans_its_jobs_in_today_s_order(tmp_path):
    """Weather and attendance are on. Round 3 ends cancelled when the admin types CANCELLED for
    its race. Its change runs, in this order: the ending, the reading of its check-in, the
    qualifying's and the race's cancelled lines, the check-in notice, the forecast note, the
    results note, the standings note, the calendar struck through, the deletion of the calendar it replaces, and the
    asking for the channel's closing."""
    league = await _league(tmp_path, weather=True, attendance=True)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [change] = [row for row in await change_rows(league.db_path)
                if row["kind"] == ALL_CANCELLED_KIND]
    assert [row["name"] for row in await step_rows(league.db_path, change["id"])] == [
        "end_round", READ_CHECK_IN, "post_session_results", "post_session_results",
        "notify_checkin", "notify_forecast", "notify_results", "notify_standings",
        "post_calendar", "delete_replaced", "ask_close",
    ]


# ---------------------------------------------------------------------------
# Its standings, withdrawn after a resubmission (Part E, E5; owner, check 1, "Fold all three in")
# ---------------------------------------------------------------------------

#: Round 4 of the reviewed division, final, and round 2 before it, in the resubmission's league.
LATER_ROUND, EARLIER_ROUND = 22, 20
#: Round 4's standings post, standing in the standings channel before the resubmission: below
#: 9000, where the channel double's ids for the messages it is sent begin, so no message sent in
#: an earlier test can share it.
LATER_STANDINGS = 8802


async def _resubmitting(tmp_path: Any, monkeypatch: Any) -> Any:
    """`test_resubmission_changes.py`'s league: Pro (division 11) of season 1, its round 3 at
    Silverstone in its penalty review, Liam (101) first and Marco (102) second in its Feature Race,
    its provisional results table and standings posted. Alex, a league manager, has pressed
    Resubmit, and the queue has run."""
    from tests.results.test_resubmission_changes import _press_resubmit, _reviewing

    league = await _reviewing(tmp_path, monkeypatch)
    await _press_resubmit(league)
    return league


async def _seed_later_round(league: Any) -> None:
    """Round 4 of Pro at Spa, final, won by Marco alone for 25 points; its standings post
    `LATER_STANDINGS` stands, Marco first on 43 points (18 + 25) and Liam second on 25."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.results.services.publishing.results_post_service import set_standings_message_id_on
    from tests.results.test_review_open_change import DIVISION_ID, STANDINGS_CHANNEL
    from tests.support.review_league import LIAM, MARCO, MARCO_PROFILE

    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "track_name, status) VALUES (?, ?, 4, '2026-02-08T18:00:00+00:00', 'NORMAL', "
            "'Spa', 'FINAL')", (LATER_ROUND, DIVISION_ID),
        )
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')", (LATER_ROUND, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO race_session_results (session_result_id, driver_user_id, "
            "team_instance_id, finishing_position, outcome, base_time_ms, points_awarded, "
            "driver_profile_id) VALUES (?, ?, 3001, 1, 'CLASSIFIED', 3601000, 25, ?)",
            (session.lastrowid, MARCO, MARCO_PROFILE),
        )
        for driver, position, points in ((MARCO, 1, 43), (LIAM, 2, 25)):
            await db.execute(
                "INSERT INTO driver_standings_snapshots (round_id, division_id, driver_user_id, "
                "standing_position, total_points) VALUES (?, ?, ?, ?, ?)",
                (LATER_ROUND, DIVISION_ID, driver, position, points),
            )
        await set_standings_message_id_on(db, DIVISION_ID, LATER_ROUND, LATER_STANDINGS)
        await db.commit()
    league.channel(STANDINGS_CHANNEL).seed(LATER_STANDINGS, "round 4 standings")


async def _snapshot_rounds(league: Any, round_id: int) -> tuple[int, int]:
    """How many driver and team standings rows *round_id* holds."""
    from leaguebot.framework.db.database import get_connection

    async with get_connection(league.db_path) as db:
        counts = []
        for table in ("driver_standings_snapshots", "team_standings_snapshots"):
            [row] = await (await db.execute(
                f"SELECT COUNT(*) AS n FROM {table} WHERE round_id = ?", (round_id,)
            )).fetchall()
            counts.append(row["n"])
    return counts[0], counts[1]


#: A standings channel moved from 701 to this one after round 3's standings were posted in 701.
MOVED_STANDINGS_CHANNEL = 706


@pytest.mark.parametrize("moved", [
    pytest.param(False, id="kept"),
    pytest.param(True, id="moved"),
])
async def test_a_resubmission_entering_every_session_cancelled_withdraws_the_round_s_standings(
    tmp_path, monkeypatch, moved,
):
    """Round 3's provisional standings were posted in Pro's standings channel (701) when its
    review opened. Alex resubmits and types CANCELLED for its qualifying and then for its race.
    When the queue runs, round 3 holds no driver or team standings rows any more, and its
    standings posts are deleted from 701 after both sessions' "This session was cancelled." lines
    are posted (owner, check 1), by one job of `results.submission.all_cancelled` carrying every
    one of them; the earlier tables in the results channel (700) are deleted by one job too
    (#637). Where Pro's standings channel was moved to 706 before Alex resubmitted, the posts are
    still deleted from 701, where they stand."""
    import json

    from leaguebot.framework.db.database import get_connection
    from tests.results.test_resubmission_changes import ROUND_ID as REVIEWED_ROUND, _changes, _type
    from tests.results.test_review_open_change import DIVISION_ID, RESULTS_CHANNEL, STANDINGS_CHANNEL
    from tests.support.review_league import channel

    league = await _resubmitting(tmp_path, monkeypatch)
    standings = league.sent_to(STANDINGS_CHANNEL)
    assert standings and (await _snapshot_rounds(league, REVIEWED_ROUND))[0]
    if moved:
        league.channels[MOVED_STANDINGS_CHANNEL] = channel(MOVED_STANDINGS_CHANNEL, league.events)
        league.channels[MOVED_STANDINGS_CHANNEL].guild = league.guild
        async with get_connection(league.db_path) as db:
            await db.execute(
                "UPDATE division_results_config SET standings_channel_id = ? "
                "WHERE division_id = ?", (MOVED_STANDINGS_CHANNEL, DIVISION_ID),
            )
            await db.commit()

    await _type(league, "CANCELLED")
    await _type(league, "CANCELLED")

    assert await stopped_job(league.db_path) is None
    assert await _snapshot_rounds(league, REVIEWED_ROUND) == (0, 0)
    assert set(standings) <= set(league.deleted_in(STANDINGS_CHANNEL))
    [handed] = await _changes(league, ALL_CANCELLED_KIND)
    deletes = [json.loads(row["payload"]) for row in await step_rows(league.db_path, handed["id"])
               if row["name"] == "delete_message"]
    [old_standings] = [job for job in deletes if job["channel_id"] == STANDINGS_CHANNEL]
    assert set(standings) <= set(old_standings["message_ids"])
    assert len([job for job in deletes if job["channel_id"] == RESULTS_CHANNEL]) <= 1
    # A message sent to the results channel and since deleted, the earlier provisional table
    # among them, is no note line.
    standing = league.channel(RESULTS_CHANNEL).messages
    lines = [index for index, event in enumerate(league.events)
             if event[0] == "send" and event[1] == RESULTS_CHANNEL
             and (sent := standing.get(event[2])) is not None
             and "This session was cancelled" in str(sent.content)]
    assert len(lines) == 2
    deleted_at = [league.events.index(("delete", STANDINGS_CHANNEL, mid)) for mid in standings]
    assert min(deleted_at) > max(lines)


async def test_the_earlier_provisional_tables_come_down_after_each_session_s_note_stands(
    tmp_path, monkeypatch,
):
    """Round 3's provisional Feature Race table was posted in Pro's results channel when its
    review opened. Alex resubmits and types CANCELLED for both sessions. When the queue runs, the
    race's "This session was cancelled." line is posted and recorded as the race's results
    message, and only then is the earlier table deleted: no table of the first submission is
    left standing beside the notes (owner, check 1; [RES-SUB-060])."""
    from tests.results.test_resubmission_changes import ROUND_ID as REVIEWED_ROUND, _type
    from tests.results.test_review_open_change import RESULTS_CHANNEL

    league = await _resubmitting(tmp_path, monkeypatch)
    earlier = league.sent_to(RESULTS_CHANNEL)
    assert earlier

    await _type(league, "CANCELLED")
    await _type(league, "CANCELLED")

    assert await stopped_job(league.db_path) is None
    race = await session_post(league.db_path, REVIEWED_ROUND, "FEATURE_RACE")
    assert race is not None
    note = race.message_id
    assert note not in earlier
    assert "This session was cancelled" in str(league.channel(RESULTS_CHANNEL).messages[note].content)
    for message_id in earlier:
        assert message_id not in league.channel(RESULTS_CHANNEL).messages
        assert (league.events.index(("delete", RESULTS_CHANNEL, message_id))
                > league.events.index(("send", RESULTS_CHANNEL, note)))


#: A results channel moved from 700 to this one after round 3's tables were posted in 700.
MOVED_RESULTS_CHANNEL = 703
#: A Sprint Race table of round 3 standing in 700, its session one the resubmission does not
#: enter again: below 9000, where the channel double's ids for the messages it is sent begin.
UNPLACED_TABLE = 8803


async def test_a_table_the_resubmission_does_not_enter_again_comes_down_from_where_it_was_posted(
    tmp_path, monkeypatch,
):
    """Round 3's provisional tables were posted in Pro's results channel (700) when its review
    opened, and a Sprint Race table (8803) of round 3 stands there too, recorded as posted in 700,
    its session one the resubmission does not enter again. Alex resubmits; Pro's results channel is
    then moved to 703, 700 still on the server. Alex types CANCELLED for the qualifying and then
    for the race. When the queue runs, both sessions' "This session was cancelled." lines are
    posted in 703, and only then is the Sprint Race table deleted from 700, where it was posted;
    nothing is deleted from 703. The record of where the Sprint Race table stood is gone, and the
    round's two cancelled sessions alone have one."""
    from leaguebot.framework.db.database import get_connection
    from tests.results.test_resubmission_changes import ROUND_ID as REVIEWED_ROUND, _type
    from tests.results.test_review_open_change import DIVISION_ID, RESULTS_CHANNEL
    from tests.support.review_league import channel

    league = await _resubmitting(tmp_path, monkeypatch)
    league.channel(RESULTS_CHANNEL).seed(UNPLACED_TABLE, "round 3 sprint race results")
    league.channels[MOVED_RESULTS_CHANNEL] = channel(MOVED_RESULTS_CHANNEL, league.events)
    league.channels[MOVED_RESULTS_CHANNEL].guild = league.guild
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'SPRINT_RACE', 'ACTIVE')",
            (REVIEWED_ROUND, DIVISION_ID),
        )
        await record_session_post(
            db, REVIEWED_ROUND, DIVISION_ID, "SPRINT_RACE", UNPLACED_TABLE,
            message_ids=[UNPLACED_TABLE], channel_id=RESULTS_CHANNEL,
        )
        await db.execute(
            "UPDATE division_results_config SET results_channel_id = ? WHERE division_id = ?",
            (MOVED_RESULTS_CHANNEL, DIVISION_ID),
        )
        await db.commit()

    await _type(league, "CANCELLED")
    await _type(league, "CANCELLED")

    assert await stopped_job(league.db_path) is None
    assert UNPLACED_TABLE not in league.channel(RESULTS_CHANNEL).messages
    assert league.deleted_in(MOVED_RESULTS_CHANNEL) == []
    standing = league.channel(MOVED_RESULTS_CHANNEL).messages
    lines = [index for index, event in enumerate(league.events)
             if event[0] == "send" and event[1] == MOVED_RESULTS_CHANNEL
             and (sent := standing.get(event[2])) is not None
             and "This session was cancelled" in str(sent.content)]
    assert len(lines) == 2
    assert league.events.index(("delete", RESULTS_CHANNEL, UNPLACED_TABLE)) > max(lines)
    async with get_connection(league.db_path) as db:
        rows = await (await db.execute(
            "SELECT session_type FROM session_results_posts WHERE round_id = ? "
            "ORDER BY session_type", (REVIEWED_ROUND,),
        )).fetchall()
    assert [row[0] for row in rows] == ["FEATURE_QUALIFYING", "FEATURE_RACE"]


async def test_a_later_round_s_standings_are_recomputed_without_the_round_and_posted_again(
    tmp_path, monkeypatch,
):
    """Round 4 of Pro, after round 3, is final, Marco having won it for 25 points; its standings
    were posted with Marco on 43 points, counting his 18 from round 3. Alex resubmits round 3 and
    types CANCELLED for both its sessions. When the queue runs, round 4's standings are worked
    out again without round 3, Marco on 25 points, and posted again by the one standings job the
    change plans: round 4's standings post, the one standing or its replacement, shows Marco on 25
    points (owner, check 1). Round 4, now the latest raced round, is not posted a second time by
    the cancellation's own repost (#814, owner G): the change plans no `redraw_standings`, and the
    standings channel holds one post showing Marco on 25 points."""
    from leaguebot.results.services.publishing.results_post_service import get_standings_message_id
    from tests.results.test_resubmission_changes import _changes, _rows, _type
    from tests.results.test_review_open_change import DIVISION_ID, STANDINGS_CHANNEL
    from tests.support.review_league import MARCO

    league = await _resubmitting(tmp_path, monkeypatch)
    await _seed_later_round(league)

    await _type(league, "CANCELLED")
    await _type(league, "CANCELLED")

    assert await stopped_job(league.db_path) is None
    [row] = await _rows(
        league, "SELECT total_points FROM driver_standings_snapshots "
        "WHERE round_id = ? AND driver_user_id = ?", LATER_ROUND, MARCO,
    )
    assert row["total_points"] == 25
    [handed] = await _changes(league, ALL_CANCELLED_KIND)
    names = [step["name"] for step in await step_rows(league.db_path, handed["id"])]
    assert "redraw_standings" not in names
    assert names.count("post_standings") == 1
    standing = league.channel(STANDINGS_CHANNEL).messages.values()
    assert sum(f"<@{MARCO}> — **25 pts**" in str(sent.content) for sent in standing) == 1
    # The standings job edits the post in place where the new text fits in one message, and
    # replaces it otherwise: either way the post round 4's snapshot names shows Marco on 25.
    posted = await get_standings_message_id(league.db_path, DIVISION_ID, LATER_ROUND)
    post = league.channel(STANDINGS_CHANNEL).messages[posted]
    assert f"<@{MARCO}> — **25 pts**" in str(post.content), post.content


async def test_the_next_round_s_movement_is_measured_against_the_round_before(
    tmp_path, monkeypatch,
):
    """Pro's round 2 is final and holds standings, and so do round 3, in its review, and round 4,
    final. Round 4's movement is measured against round 3. Alex resubmits round 3 and types
    CANCELLED for both its sessions. When the queue runs, round 4's movement is measured against
    round 2 instead, round 3 holding no standings any more (owner, check 1)."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.results.services.standings.standings_service import reference_round_id
    from tests.results.test_resubmission_changes import ROUND_ID as REVIEWED_ROUND, _type
    from tests.results.test_review_open_change import DIVISION_ID
    from tests.support.review_league import LIAM

    league = await _resubmitting(tmp_path, monkeypatch)
    await _seed_later_round(league)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
            "track_name, status) VALUES (?, ?, 2, '2026-01-25T18:00:00+00:00', 'NORMAL', "
            "'Monza', 'FINAL')", (EARLIER_ROUND, DIVISION_ID),
        )
        await db.execute(
            "INSERT INTO driver_standings_snapshots (round_id, division_id, driver_user_id, "
            "standing_position, total_points) VALUES (?, ?, ?, 1, 0)",
            (EARLIER_ROUND, DIVISION_ID, LIAM),
        )
        await db.commit()
    assert await reference_round_id(league.db_path, DIVISION_ID, LATER_ROUND) == REVIEWED_ROUND

    await _type(league, "CANCELLED")
    await _type(league, "CANCELLED")

    assert await stopped_job(league.db_path) is None
    assert await reference_round_id(league.db_path, DIVISION_ID, LATER_ROUND) == EARLIER_ROUND


@_HEADED_BY_A_CODE_NAME
async def test_a_discarded_standings_deletion_is_named_for_deletion_by_hand(
    tmp_path, monkeypatch,
):
    """Round 3's provisional standings post stands, and Discord refuses to delete it. Alex
    resubmits round 3 and types CANCELLED for both its sessions. The queue stops at the post's
    deletion; a league admin discards it. Round 3 still ends cancelled, the post still stands,
    and the round's `Round cancelled` line names it as an earlier message that could not be
    deleted, to delete by hand."""
    from tests.results.test_resubmission_changes import ROUND_ID as REVIEWED_ROUND, _rows, _type
    from tests.results.test_review_open_change import STANDINGS_CHANNEL

    league = await _resubmitting(tmp_path, monkeypatch)
    [standing] = league.sent_to(STANDINGS_CHANNEL)
    league.channel(STANDINGS_CHANNEL).messages[standing].delete = AsyncMock(
        side_effect=http_error(status=403, text="Missing Permissions")
    )

    await _type(league, "CANCELLED")
    await _type(league, "CANCELLED")
    assert await _stopped_at(league) == "delete_message"
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [row] = await _rows(league, "SELECT status FROM rounds WHERE id = ?", REVIEWED_ROUND)
    assert row["status"] == "CANCELLED"
    assert standing in league.channel(STANDINGS_CHANNEL).messages
    [line] = _ended_lines(league)
    assert "could not be deleted" in line and "delete it by hand" in line


# ---------------------------------------------------------------------------
# The latest standings posted again (#814, owner G: a round ended as not held is a cancellation)
# ---------------------------------------------------------------------------

#: Round 1's standings post, standing in Pro's standings channel before round 3 ends: below 9000,
#: where the channel double's ids for the messages it is sent begin.
ROUND_1_STANDINGS = 8901


async def _round_1_raced(league: SeasonLeague) -> None:
    """Pro's round 1, final, has results: Liam first on 25 points and Marco second on 18 in its
    Feature Race, and its standings stand in Pro's standings channel as `ROUND_1_STANDINGS`."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.results.services.publishing.results_post_service import (
        set_standings_message_id_on,
    )
    from tests.support.season_league import LIAM, MARCO, profile_id

    rid = round_id(PRO, 1)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name, submitted_by, submitted_at) "
            "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', 'Standard', ?, ?)",
            (rid, PRO, ADMIN_ID, league.clock.now.isoformat()),
        )
        for position, (user_id, points) in enumerate(((LIAM, 25), (MARCO, 18)), start=1):
            await db.execute(
                "INSERT INTO driver_standings_snapshots (round_id, division_id, "
                "driver_user_id, driver_profile_id, standing_position, total_points) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (rid, PRO, user_id, profile_id(user_id), position, points),
            )
        await set_standings_message_id_on(
            db, PRO, rid, ROUND_1_STANDINGS, message_ids=f"[{ROUND_1_STANDINGS}]",
            channel_id=STANDINGS,
        )
        await db.commit()
    league.channel(STANDINGS).seed(ROUND_1_STANDINGS, "round 1 standings")


async def test_a_round_ended_not_held_reposts_the_latest_standings(tmp_path):
    """Pro's round 1 is raced, Liam on 25 points, and its standings stand in Pro's standings
    channel (602). Round 3 ends cancelled when the admin types CANCELLED for its race, the last of
    its sessions. Its change posts round 1's standings again, after results' notes and before the
    calendar: a new message in 602 showing Liam on 25 points, recorded as round 1's standings,
    and the old post deleted after it."""
    league = await _league(tmp_path)
    await _round_1_raced(league)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [change] = [row for row in await change_rows(league.db_path)
                if row["kind"] == ALL_CANCELLED_KIND]
    names = [row["name"] for row in await step_rows(league.db_path, change["id"])]
    assert (names.index("notify_standings") < names.index("redraw_standings")
            < names.index("post_calendar"))
    [row] = await league.rows(
        "SELECT standings_message_id FROM round_standings_posts WHERE round_id = ?",
        round_id(PRO, 1),
    )
    new = int(row["standings_message_id"])
    channel = league.channel(STANDINGS)
    assert new != ROUND_1_STANDINGS and ROUND_1_STANDINGS not in channel.messages
    assert "<@101> — **25 pts**" in str(channel.messages[new].content)


@_HEADED_BY_A_CODE_NAME
@pytest.mark.parametrize("discarded", ["the repost", "the old standings' deletion"])
async def test_a_discarded_repost_or_old_standings_deletion_is_named_once_in_the_log(
    tmp_path, discarded,
):
    """Pro's round 1 is raced and its standings stand in Pro's standings channel (602). Round 3
    ends cancelled when the admin types CANCELLED for its race, and its change posts round 1's
    standings again. Discord refuses the repost ("the repost"), or refuses to delete round 1's old
    standings after it ("the old standings' deletion"); the queue stops there and a league admin
    discards the job. The round's one `Round cancelled` line names it once: "**Pro** — standings:
    the repost could not be made, and a league admin discarded it; run `/results standings sync`",
    or "**Pro** — the old standings: it could not be deleted (<link>), and a league admin
    discarded it; delete it by hand", and never a second time in other words."""
    league = await _league(tmp_path)
    await _round_1_raced(league)
    channel = league.channel(STANDINGS)
    if discarded == "the repost":
        sending = channel.send.side_effect

        async def _refuse_the_standings(content: str = "", **kwargs: Any) -> Any:
            if "Driver Standings" in (content or ""):
                raise http_error(discord.Forbidden, status=403, text="Missing Access")
            return await sending(content, **kwargs)

        channel.send = AsyncMock(side_effect=_refuse_the_standings)
        stops_at, named, said = (
            "redraw_standings",
            "**Pro** — standings: the repost could not be made, and a league admin discarded "
            "it; run `/results standings sync`",
            "could not be made",
        )
    else:
        channel.messages[ROUND_1_STANDINGS].delete = AsyncMock(
            side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
        )
        stops_at, named, said = (
            "delete_message", "**Pro** — the old standings: it could not be deleted (",
            "could not be deleted",
        )

    await _cancel_the_race(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == stops_at
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [line] = _ended_lines(league)
    assert line.count(named) == 1, line
    assert line.count(said) == 1, line
    if discarded != "the repost":
        assert "delete it by hand" in line, line


ATTENDANCE = DIVISIONS[PRO][3].attendance


async def _first_to_race(tmp_path: Any) -> SeasonLeague:
    """`_league`'s league with attendance on, round 3 being Pro's first to come to its results:
    rounds 1 and 2 were cancelled, and Pro's opening posts stand (`opening_posts_up`)."""
    league = await _league(tmp_path, attendance=True)
    await opening_posts_up(league)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id IN (?, ?)",
                       round_id(PRO, 1), round_id(PRO, 2))
    return league


async def test_a_first_round_ended_not_held_reposts_the_opening_posts(tmp_path):
    """No round of Pro has been raced, rounds 1 and 2 having been cancelled, and its opening
    classification and opening attendance sheet stand. Round 3 ends cancelled when the admin types
    CANCELLED for its race, the last of its sessions. Its change posts both again before the
    calendar, the sheet first: one new message in each channel, headed "Opening Classification",
    and the old sheet and both old standings pictures deleted."""
    league = await _first_to_race(tmp_path)

    await _cancel_the_race(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [change] = [row for row in await change_rows(league.db_path)
                if row["kind"] == ALL_CANCELLED_KIND]
    names = [row["name"] for row in await step_rows(league.db_path, change["id"])]
    assert (names.index("redraw_opening_sheet") < names.index("redraw_opening_standings")
            < names.index("post_calendar"))
    for channel_id, old in ((ATTENDANCE, (SHEET_POSTED[PRO],)), (STANDINGS, OPENING_POSTED[PRO])):
        messages = league.channel(channel_id).messages
        assert not set(old) & set(messages)
        headed = [each for each in messages.values()
                  if "Opening Classification" in str(each.content)]
        assert len(headed) == 1, messages


@_HEADED_BY_A_CODE_NAME
@pytest.mark.parametrize("refused, job, target", [
    pytest.param(STANDINGS, "redraw_opening_standings", "standings",
                 id="the opening classification"),
    pytest.param(ATTENDANCE, "redraw_opening_sheet", "attendance sheet", id="the opening sheet"),
])
async def test_a_discarded_opening_repost_is_named_once_beneath_a_round_ended_not_held(
    tmp_path, refused, job, target,
):
    """No round of Pro has been raced and its opening posts stand. Round 3 ends cancelled when the
    admin types CANCELLED for its race. Discord refuses the opening classification's repost, or the
    opening sheet's; the queue stops there and a league admin discards the job. The round's one
    `Round cancelled` line names it once: "**Pro** — standings (or attendance sheet): the repost
    could not be made, and a league admin discarded it; the earlier post stands", and never a
    second time in other words."""
    league = await _first_to_race(tmp_path)
    channel = league.channel(refused)
    channel.fail_when = lambda content, _kwargs: "Opening Classification" in (content or "")

    await _cancel_the_race(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == job
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [line] = _ended_lines(league)
    named = (f"**Pro** — {target}: the repost could not be made, and a league admin discarded it; "
             "the earlier post stands")
    assert line.count(named) == 1, line
    assert line.count("opening") == 0, line
    assert line.count("could not be") == 1, line


def test_every_change_that_posts_standings_hands_its_step_the_driver_names_hook(tmp_path):
    """Every change type the builder registers, the all-cancelled round's among them, builds its
    standings jobs, and its results jobs, with the driver names hook the builder signs up, so that
    a full tie in a round holding no stored standings is ordered by name and never by user id, and
    a results picture is drawn with the signup names and flags."""
    from datetime import datetime, timezone

    from tests.support.change_queue import attach_queue, league_double

    bot = league_double(str(tmp_path / "league.db"))
    queue = attach_queue(bot, str(tmp_path / "league.db"),
                         now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    posting = {
        (kind, job): queue._type(kind).steps[job].run
        for kind in sorted(queue._types)
        for job in ("post_session_results", "post_standings", "post_standings_afresh")
        if job in queue._type(kind).steps
    }

    assert ("results.submission.all_cancelled", "post_standings") in posting
    assert ("results.submission.all_cancelled", "post_session_results") in posting
    assert {key for key, run in posting.items()
            if bot.driver_names_read not in getattr(run, "args", ())} == set()
