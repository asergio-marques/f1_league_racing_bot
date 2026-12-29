"""Arming a round's timed work again after a refused cancellation (#439, slice 8, F2).

A round's, a division's or a season's cancellation removes the timed work of its rounds before
its save. Where the save then refuses the cancellation (a session accepted on the round's
submission meanwhile), each round still to be run or awaiting its results is armed again by a
change of its own, `season.round.rearm`, asked by the bot: it is judged as the round stands when
it runs, arms the round's timed work as an amended round's arming does, and catches up what fell
due meanwhile; a round already raced has its next-day clean-ups armed again alone. A league
manager asks the same change through `/round rearm` (#718). Its judging and its arming may be
discarded, a Discard naming `/round rearm` as what puts the round right.

Every test drives the real queue through `tests/support/season_league.py`'s `ongoing_league`,
with "now" pinned, and asks the re-arming directly as the refused cancellation asks it. Pro's
round 3 (id 213) is NOT_RUN 90 days out unless a test moves it.
"""
from __future__ import annotations

from datetime import timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import discord
import pytest

from leaguebot.weather.utils.message_builder import mystery_notice_message
from tests.support.change_queue import (
    change_rows,
    discard_job,
    http_error,
    member_interaction,
    run_queue,
    stopped_job,
    tier_member,
)
from tests.support.drawn_notices import (
    TRACK_NOTICE,
    call_picture,
    drawn_with_a_notice,
    forecast_picture,
    linked_section,
)
from tests.support.season_league import (
    CALL_MESSAGES,
    DIVISIONS,
    PRO,
    SEASON_CANCEL_KIND,
    SEASON_END_IN_HAND,
    SEASON_ID,
    ongoing_league,
    posted_forecast,
    leads_armed,
    reply,
    round_id,
    run_at_once,
    seed_season_end,
)

PRO_CH = DIVISIONS[PRO][3]
R3, R4 = round_id(PRO, 3), round_id(PRO, 4)
HORIZONS = (5, 2, 2)
REARM_KIND = "season.round.rearm"
ARMED_AGAIN = (
    "⏱️ The timed work of round 3 in **Pro** is armed again, `/round cancel` having been refused"
)
CLEAN_UPS_ARMED_AGAIN = (
    "⏱️ The next-day clean-ups of round 3 in **Pro** are armed again, `/round cancel` having been "
    "refused"
)
#: The league manager who asks `/round rearm` in these tests, and how the log names them.
MANAGER_ID = 78
MANAGER_NAMED = "`Manager` (`<@78>`)"
#: What a stopped re-arming's notice says a Discard of its judging or arming leaves (#718).
DISCARD_WARNING = (
    "A Discard leaves this round's timed work as it stands, perhaps with none: run `/round rearm` "
    "for it once the fault is cleared."
)
#: How the reply (a manager's) or the log line (the bot's) names a re-arming whose judging or
#: arming a league admin discarded (#718).
NOT_ARMED_DISCARDED = (
    "the timed work of round 3 in **Pro** was not armed again, and a league admin discarded it; "
    "run `/round rearm` once the fault is cleared"
)


# ── Helpers ─────────────────────────────────────────────────────────────────────────



async def _ask_rearm(league: Any, rid: int = R3, number: int = 3, *,
                     cleanups_only: bool = False, command: str = "/round cancel") -> int | None:
    """Ask, as the bot, for round *number* of Pro (id *rid*) to be armed again, as a refused
    `/round cancel` asks it; with *cleanups_only*, its clean-ups alone, as for a raced round. With
    *command* "/round rearm", as a request to re-arm a division's or the season's rounds asks it
    for each round (#718)."""
    from leaguebot.framework.models.change import ChangeOrigin

    payload: dict[str, Any] = {
        "round_id": rid, "round_number": number, "division_id": PRO, "division_name": "Pro",
        "command": command,
    }
    if cleanups_only:
        payload["cleanups_only"] = True
    return await league.bot.change_queue.ask(
        REARM_KIND, payload, what=f"arming the timed work of round {number} in **Pro** again",
        origin=ChangeOrigin.BOT,
    )


async def _manager_rearm(league: Any, rid: int = R3, number: int = 3) -> Any:
    """Ask, as league manager 78 through `/round rearm`, for round *number* of Pro (id *rid*) to
    be armed again, with the payload and the name the command gives (no `cleanups_only`: the
    change judges what the round owes when it runs). The queue is not run. Gives the
    interaction."""
    interaction = member_interaction(
        league.bot, user=tier_member("manager", member_id=MANAGER_ID, display_name="Manager"),
    )
    interaction.guild = league.guild
    interaction.command = SimpleNamespace(qualified_name="round rearm")
    await league.bot.change_queue.ask(
        REARM_KIND,
        {"round_id": rid, "round_number": number, "division_id": PRO, "division_name": "Pro",
         "command": "/round rearm"},
        interaction=interaction, what="`/round rearm`",
    )
    return interaction


async def _asked_by(league: Any, asker: str, rid: int = R3, number: int = 3) -> Any:
    """The re-arming of round *number* of Pro asked by *asker*: "bot", as a refused `/round
    cancel` asks it, or "manager", through `/round rearm`. Gives the manager's interaction, or
    None for the bot's; either way the change is asked."""
    if asker == "bot":
        assert await _ask_rearm(league, rid, number) is not None
        return None
    interaction = await _manager_rearm(league, rid, number)
    assert len(await _rearmings(league)) == 1, reply(interaction)
    return interaction


def _manager_lines(league: Any, outcome: str) -> list[str]:
    """The log channel's lines for the manager's `/round rearm` ending in *outcome*."""
    head = f"{MANAGER_NAMED} | /round rearm | {outcome}"
    return [line for line in league.bot.log_channel.sent if head in line]


def _refusal_lines(league: Any) -> list[str]:
    return [line for line in league.bot.log_channel.sent
            if line.startswith(f"⛔ `/round rearm` refused for {MANAGER_NAMED} — ")]


def _stop_notice(league: Any) -> str:
    return next(line for line in league.bot.log_channel.sent if "is stopped at job" in line)


async def _rearmings(league: Any) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == REARM_KIND]


async def _place(league: Any, rid: int = R3, **delta: float) -> None:
    """Round *rid* stands *delta* from "now", stored in UTC with its offset as production stores
    it."""
    await league.write(
        "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
        (league.clock.now + timedelta(**delta)).astimezone(timezone.utc).isoformat(), rid,
    )


async def _stopped_at(league: Any) -> str | None:
    job = await stopped_job(league.db_path)
    return job["name"] if job else None


def _real_attendance(league: Any, monkeypatch: Any) -> None:
    """Attendance's own service in place of the league's double, drawing no check-in picture,
    so that a call posted is posted and recorded as attendance posts and records it."""
    from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService

    monkeypatch.setattr(
        league.bot.image_drawing, "attach_check_in_call", AsyncMock(return_value=(None, ()))
    )
    attendance = AttendanceService(league.db_path)
    for name in dir(AttendanceService):
        if not name.startswith("_") and callable(getattr(AttendanceService, name)):
            setattr(league.bot.attendance_service, name, getattr(attendance, name))


async def _calls_posted(league: Any) -> list[int]:
    """The rounds whose check-in call was sent to Pro's check-in channel and recorded."""
    sent = {mid for kind, cid, mid in league.events if kind == "send" and cid == PRO_CH.checkin}
    rows = await league.rows("SELECT round_id, message_id FROM rsvp_embed_messages")
    return [row["round_id"] for row in rows if int(row["message_id"]) in sent]


@pytest.fixture
def phases(monkeypatch):
    """Weather's draw of each phase, recorded as `(phase, round id)` in `ran`; a phase in
    `failing` raises its fault instead (`tests/support/weather_draws.py`)."""
    from tests.support.weather_draws import recorded_draws

    return recorded_draws(monkeypatch)


# ── A round still to be run ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("asker", ["bot", "manager"])
async def test_a_re_arming_arms_the_round_as_it_stands_and_catches_up_the_phases_and_the_call_that_fell_due(
    tmp_path, phases, monkeypatch, asker,
):
    """Weather on (horizons 5 days, 2 days, 2 hours) and attendance on (the call five days before
    the round, the deadline two hours before). Pro's round 3 is a day and 23 hours out, no phase
    drawn and no call standing: its Phase 1 and Phase 2 horizons and its call's moment passed
    while its timed work stood removed, its Phase 3 and its deadline still ahead. Its re-arming,
    asked by the bot after a refused `/round cancel` or by a league manager's `/round rearm`,
    runs: its forecasts and its check-in are armed again, Phases 1 and 2 are drawn at once, the
    call is posted and recorded, and nothing stops the queue."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    _real_attendance(league, monkeypatch)
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)
    await _place(league, days=1, hours=23)

    await _asked_by(league, asker)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert [row["state"] for row in await _rearmings(league)] == ["DONE"]
    assert ("weather", [R3]) in league.armed
    assert ("attendance", [R3]) in league.armed
    assert sorted(phases.ran) == [(1, R3), (2, R3)]
    assert await _calls_posted(league) == [R3]


@pytest.mark.parametrize("discarded", [
    pytest.param(False, id="posted"),
    pytest.param(True, id="refused and discarded"),
])
async def test_a_re_arming_posts_a_mystery_round_s_owed_notice_once(tmp_path, discarded):
    """Weather on, horizons 5 days, 2 days, 2 hours. Pro's round 3 is a mystery round three days
    out, inside its first horizon, its notice not given. (posted) Its re-arming posts the mystery
    round notice at once in Pro's forecast channel and records it. Re-armed again, nothing more is
    posted, and the notice and its record stand. (refused and discarded) Discord refuses the
    notice, the queue stops at its post, and a league admin discards it. Discord then accepts
    posts and the round is armed again: the notice is dropped for good, nothing being posted or
    recorded, and the queue does not stop."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await league.write("UPDATE rounds SET format = 'MYSTERY', track_name = NULL WHERE id = ?", R3)
    await _place(league, days=3)
    forecast = league.channel(PRO_CH.forecast)
    if discarded:
        forecast.send_fails = http_error(discord.Forbidden, status=403, text="Missing Access")

    for times in (1, 2):
        assert await _ask_rearm(league) is not None
        await run_queue(league.bot)
        if discarded and times == 1:
            assert await _stopped_at(league) == "post_forecast"
            await discard_job(league.bot)
            forecast.send_fails = None

        assert await stopped_job(league.db_path) is None
        assert [row["state"] for row in await _rearmings(league)] == ["DONE"] * times
        events = [(kind, mid) for kind, cid, mid in league.events if cid == PRO_CH.forecast]
        recorded = await league.rows(
            "SELECT phase_number, message_id FROM forecast_messages WHERE round_id = ?", R3
        )
        if discarded:
            assert (league.texts(PRO_CH.forecast), events, recorded) == ([], [], [])
            continue
        assert league.texts(PRO_CH.forecast) == [mystery_notice_message()]
        [(kind, notice)] = events
        assert kind == "send"
        assert recorded == [{"phase_number": 0, "message_id": notice}]


async def test_a_re_arming_of_a_round_whose_moment_passed_runs_its_results_submission_at_once(
    tmp_path,
):
    """Pro's round 3, still to be run, was due ten minutes ago, its timed work removed. Its
    re-arming arms its results submission and runs it at once, rather than leave it to a job
    armed for a moment already past."""
    league = await ongoing_league(tmp_path)
    await _place(league, minutes=-10)

    await _ask_rearm(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("results", [R3]) in league.armed
    assert run_at_once(league.bot.round_jobs) == [(R3, "results")]


@pytest.mark.parametrize("asker", [
    pytest.param("bot"),
    pytest.param("manager"),
])
async def test_a_re_arming_under_test_mode_runs_no_results_submission_at_once(tmp_path, asker):
    """Under test mode, with results on and weather off, Pro's round 3, still to be run, was due
    ten minutes ago. Its re-arming, asked by the bot after a refused `/round cancel` or by a
    league manager's `/round rearm`, arms no results submission and runs none at once:
    `/test-mode advance` runs a test season's rounds in their turn, as for an amended round. The
    manager is told the round's timed work is armed again."""
    league = await ongoing_league(tmp_path, test_mode=True)
    await league.set_test_mode(True)
    await _place(league, minutes=-10)

    interaction = await _asked_by(league, asker)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("results", [R3]) not in league.armed
    assert run_at_once(league.bot.round_jobs) == []
    if interaction is not None:
        assert "✅ The timed work of round 3 in **Pro** is armed again." in reply(interaction)


@pytest.mark.parametrize("case", [
    pytest.param("cancelled"),
    pytest.param("results entered"),
    pytest.param("gone"),
    pytest.param("called off, asked for /round rearm"),
    pytest.param("season completed, asked for /round rearm"),
    pytest.param("season cancelled, asked for /round rearm"),
])
async def test_a_re_arming_whose_round_can_no_longer_be_cancelled_is_dropped(tmp_path, case):
    """Pro's round 4's re-arming is asked by the bot, after a refused `/round cancel`, or (asked
    for /round rearm) as a request to re-arm Pro's rounds asks it for each round. Before it runs,
    (cancelled, called off) a later cancellation records the round cancelled, (results entered)
    its results are entered and it awaits its report verdicts, (gone) the round is deleted, or
    (season completed, season cancelled) the round ends final and season 3 is completed, or
    cancelled. When the queue runs, the re-arming is dropped as no longer due: nothing is armed
    and nothing stops the queue. (season completed, season cancelled) The log channel says so in
    one line, "⏱️ The timed work of round 4 in **Pro** was not armed again: season 3 is completed"
    (or cancelled); otherwise the log channel gets nothing."""
    league = await ongoing_league(tmp_path)
    command = "/round rearm" if "/round rearm" in case else "/round cancel"
    assert await _ask_rearm(league, R4, 4, command=command) is not None
    if case.startswith(("cancelled", "called off")):
        await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", R4)
    elif case == "results entered":
        await league.write("UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?", R4)
    elif case.startswith("season"):
        ended = "COMPLETED" if case.startswith("season completed") else "CANCELLED"
        await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", R4)
        await league.write("UPDATE seasons SET status = ?, stage = ? WHERE id = ?",
                           ended, ended, SEASON_ID)
    else:
        await league.write("DELETE FROM rounds WHERE id = ?", R4)

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert [row["state"] for row in await _rearmings(league)] == ["DROPPED"]
    assert league.armed == []
    if case.startswith("season"):
        ended = "completed" if case.startswith("season completed") else "cancelled"
        [line] = league.bot.log_channel.sent
        assert line.startswith(
            f"⏱️ The timed work of round 4 in **Pro** was not armed again: season 3 is {ended}\n"
        ), line
    else:
        assert league.bot.log_channel.sent == []


# ── A league manager's `/round rearm` ───────────────────────────────────────────────


@pytest.mark.parametrize("case", [
    pytest.param(case)
    for case in ("still to be run", "raced", "called off", "raced, no clean-up to arm")
])
async def test_a_manager_s_re_arming_replies_and_logs_what_it_armed(tmp_path, case):
    """Weather and attendance on, save (raced, no clean-up to arm) where both are off. A league
    manager runs `/round rearm` for Pro's round 3, which is (still to be run) Not run, 90 days
    out; (raced, and raced with no clean-up to arm) final, raced two hours ago; or (called off)
    cancelled, its sessions never entered as not held. What it owes is judged when it runs:
    (still to be run) its whole timed work is armed, and the reply reads "✅ The timed work of
    round 3 in **Pro** is armed again."; (raced) its next-day clean-ups alone, "✅ The next-day
    clean-ups of round 3 in **Pro** are armed again."; (called off) nothing, and (raced, no
    clean-up to arm) its clean-ups, of which no module switched on has any, so nothing either:
    "✅ Round 3 in **Pro** had no timed work left to arm. Nothing was changed.". The log channel
    has one line for it: "Manager | /round rearm | Success" naming the round by its number and
    division, "round 3 in **Pro**", never its database id, and what was armed, or "Nothing
    changed" with the reason "no timed work left to arm". Nothing stops the queue."""
    modules_on = case != "raced, no clean-up to arm"
    league = await ongoing_league(tmp_path, weather=modules_on, attendance=modules_on,
                                  horizons=HORIZONS)
    if case.startswith("raced"):
        await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", R3)
        await _place(league, hours=-2)
    elif case == "called off":
        await league.write("UPDATE rounds SET status = 'CANCELLED', not_held = 0 WHERE id = ?", R3)

    interaction = await _manager_rearm(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    if case == "still to be run":
        assert "✅ The timed work of round 3 in **Pro** is armed again." in reply(interaction)
        assert ("weather", [R3]) in league.armed and ("attendance", [R3]) in league.armed
        [line] = _manager_lines(league, "Success")
        assert "armed: timed work" in line
    elif case == "raced":
        assert ("✅ The next-day clean-ups of round 3 in **Pro** are armed again."
                in reply(interaction))
        assert league.armed == [("cleanups", [R3])]
        [line] = _manager_lines(league, "Success")
        assert "armed: next-day clean-ups" in line
    else:
        assert ("✅ Round 3 in **Pro** had no timed work left to arm. Nothing was changed."
                in reply(interaction))
        assert league.armed == []
        [line] = _manager_lines(league, "Nothing changed")
        assert "reason: no timed work left to arm" in line
    assert "\n  round 3 in **Pro**\n" in line
    assert "round_id" not in line


@pytest.mark.xfail(strict=True, reason="#572: the reply never lists what the catch-up drew")
async def test_a_manager_s_re_arming_s_reply_names_the_pictures_it_drew_with_notices(
    tmp_path, monkeypatch,
):
    """Weather on (Phase 1 five days before a round) and attendance on (the call five days before
    it). Pro's round 3 is four days out, no phase drawn and no call standing, and its check-in
    call and its forecast are each drawn with a notice, the track's name set smaller. A league
    manager runs `/round rearm` for it: the call and the Phase 1 forecast that fell due are posted
    at once. The reply says the round's timed work is armed again and ends, after a blank line, in
    one "Image notices" section naming both pictures, each linked to the log message holding its
    notice and with it beneath ([IMG-PST-025, IMG-PST-027])."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    _real_attendance(league, monkeypatch)
    drawn_with_a_notice(league, monkeypatch)
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)
    await league.write("UPDATE rounds SET track_name = 'Silverstone Circuit' WHERE id = ?", R3)
    await _place(league, days=4)

    interaction = await _manager_rearm(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    section = linked_section(league.bot.log_channel, {
        call_picture(3): TRACK_NOTICE, forecast_picture(3, 1): TRACK_NOTICE,
    })
    assert interaction.edit_original_response.await_args.kwargs["content"] == (
        f"✅ The timed work of round 3 in **Pro** is armed again.\n\n{section}"
    )


async def _season_ended(league: Any, ended: str) -> None:
    """Season 3 ended *ended* ("COMPLETED" or "CANCELLED"), archived, while the request waited."""
    await league.write("UPDATE seasons SET status = ?, stage = ? WHERE id = ?",
                       ended, ended, SEASON_ID)


@pytest.mark.parametrize("case", [
    "season's cancellation in hand", "season not yet racing", "season completed while waiting",
    "season cancelled while waiting", "round deleted while waiting",
])
async def test_a_manager_s_re_arming_is_refused_by_the_season_or_the_round(tmp_path, case):
    """A league manager runs `/round rearm` for Pro's round 4, Not run. (season's cancellation in
    hand) Season 3's cancellation waits on the queue: the request is refused at once with the
    season's own words naming the job, and nothing is asked; the queue is not run, which would
    take the waiting cancellation up. (season not yet racing) Season 3 is still having its
    drivers placed: the request is refused at once, and nothing is asked. Otherwise the request
    is asked and, before it runs, season 3 is completed or cancelled (archived), or the round is deleted: it is
    refused when it comes up, the deleted round's in the words "⛔ That round no longer exists.
    **Nothing has been changed.**". Either way the reply is a refusal (a line of it begins ⛔, ❌
    or, for the season's end in hand, ⏳) and does not say the round is armed again, one refusal
    line naming `/round rearm` and the manager is logged, the queue is not stopped and nothing is
    armed."""
    league = await ongoing_league(tmp_path)
    job = None
    if case == "season's cancellation in hand":
        job = await seed_season_end(league.db_path, SEASON_CANCEL_KIND)
    elif case == "season not yet racing":
        await league.write("UPDATE seasons SET status = 'SETUP', stage = 'PLACEMENTS' WHERE id = ?",
                           SEASON_ID)

    interaction = await _manager_rearm(league, R4, 4)
    if case == "season completed while waiting":
        await _season_ended(league, "COMPLETED")
    elif case == "season cancelled while waiting":
        await _season_ended(league, "CANCELLED")
    elif case == "round deleted while waiting":
        await league.write("DELETE FROM rounds WHERE id = ?", R4)
    if job is None:
        await run_queue(league.bot)

    if case in ("season's cancellation in hand", "season not yet racing"):
        assert await _rearmings(league) == []
    if job is not None:
        assert reply(interaction) == SEASON_END_IN_HAND[SEASON_CANCEL_KIND].format(job=job)
    elif case == "round deleted while waiting":
        assert "⛔ That round no longer exists. **Nothing has been changed.**" in reply(interaction)
    else:
        assert any(line.startswith(("⛔", "❌")) for line in reply(interaction).splitlines()), (
            reply(interaction)
        )
    assert "armed again." not in reply(interaction)
    assert len(_refusal_lines(league)) == 1, league.bot.log_channel.sent
    assert await stopped_job(league.db_path) is None
    assert league.armed == []


async def test_a_manager_s_re_arming_in_pending_completion_arms_the_last_round_s_clean_ups(
    tmp_path,
):
    """Weather and attendance on. Every round of season 3 is over and the season is pending
    completion; Pro's round 3 was raced two hours ago and is final, its timed work lost. A league
    manager's `/round rearm` for it goes through: its forecast's and check-in's next-day
    clean-ups alone are armed, and the reply reads "✅ The next-day clean-ups of round 3 in
    **Pro** are armed again."."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE status != 'CANCELLED'")
    await league.write("UPDATE seasons SET stage = 'PENDING_COMPLETION' WHERE id = ?", SEASON_ID)
    await _place(league, hours=-2)

    interaction = await _manager_rearm(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert "✅ The next-day clean-ups of round 3 in **Pro** are armed again." in reply(interaction)
    assert league.armed == [("cleanups", [R3])]


async def test_a_re_arming_takes_down_a_job_left_under_the_round_s_old_number(tmp_path):
    """Pro's round 3, Not run, still has jobs standing from when it was armed under another
    number (a division renumbered since). Its re-arming takes every job of the round down by the
    round's id first, whatever its kind, and only then arms its timed work, so no step is left
    to fire twice."""
    league = await ongoing_league(tmp_path)
    assert await _ask_rearm(league) is not None
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    calls = [(name, call) for name, *_rest in league.bot.round_jobs.mock_calls
             for call in [_rest] if name in ("cancel_round", "arm_leads")]
    names = [name for name, _call in calls]
    assert names[:1] == ["cancel_round"] and "arm_leads" in names, names
    (args, kwargs) = calls[0][1]
    assert args == (R3,) and kwargs.get("only") is None
    assert league.unarmed == [R3]


# ── It can be discarded, naming the remedy ─────────────────────────────────────────


@pytest.mark.parametrize("asker", ["bot", "manager"])
@pytest.mark.parametrize("job", ["judge", "arm"])
async def test_a_stopped_re_arming_can_be_discarded_and_names_the_remedy(
    tmp_path, job, asker, monkeypatch,
):
    """Pro's round 3's re-arming, asked by the bot after a refused `/round cancel` or by a league
    manager's `/round rearm`, stops the queue: (judge) the windows it is judged by cannot be
    read, or (arm) the scheduler refuses to arm it. The stop notice says a Discard leaves the
    round's timed work as it stands, perhaps with none, and to run `/round rearm` once the fault
    is cleared. A league admin's Discard goes through: the queue moves on and nothing is armed (a
    discarded judging arms nothing). The bot's log line, or the manager's reply, says the timed
    work of round 3 in **Pro** was not armed again, a league admin having discarded it, and to
    run `/round rearm` once the fault is cleared. Takes the place of
    `test_the_re_arming_cannot_be_discarded`."""
    league = await ongoing_league(tmp_path)
    interaction = await _asked_by(league, asker)
    from leaguebot.weather.services import weather_config_service

    if job == "judge":
        async def _unreadable(_db_path: str) -> Any:
            raise RuntimeError("database is locked")

        monkeypatch.setattr(weather_config_service, "get_weather_pipeline_config", _unreadable)
    else:
        league.arming_fails = RuntimeError("job store unavailable")
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == job
    assert DISCARD_WARNING in _stop_notice(league)

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.armed == []
    if asker == "bot":
        assert any(NOT_ARMED_DISCARDED in line for line in league.bot.log_channel.sent), (
            league.bot.log_channel.sent
        )
    else:
        assert NOT_ARMED_DISCARDED in reply(interaction)


async def test_a_re_arming_stopped_at_its_check_is_discarded_whole(tmp_path):
    """Pro's round 3's re-arming is asked; when it comes up, the rounds cannot be read, so its
    check fails and the queue stops on it before any job has run. A league admin's Discard drops
    the whole change: it is recorded as discarded, the queue moves on and nothing is armed. Takes
    the place of `test_a_re_arming_stopped_at_its_check_cannot_be_discarded_whole`."""
    league = await ongoing_league(tmp_path)
    assert await _ask_rearm(league) is not None
    await league.write("ALTER TABLE rounds RENAME TO rounds_unreadable")
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "judge"

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert [row["state"] for row in await _rearmings(league)] == ["DISCARDED"]
    assert league.armed == []


PHASE_1_NOT_DRAWN = (
    "**Pro** — Phase 1 forecast: not drawn, and a league admin discarded it; it is drawn when the "
    "bot next starts, while the round is still to be run"
)


@pytest.mark.parametrize("asker", [
    pytest.param("bot"),
    pytest.param("manager"),
])
async def test_a_discarded_catch_up_of_a_re_arming_is_named_in_the_log(tmp_path, phases, asker):
    """Weather on (horizons 5 days, 2 days, 2 hours). Pro's round 3 is three days out, its Phase 1
    never drawn, so its re-arming draws Phase 1 at once; the draw fails on a fault of the bot's
    own and a league admin discards it. (bot) The log channel says, in one line, that the timed
    work of round 3 in **Pro** is armed again, `/round cancel` having been refused, and names the
    Phase 1 forecast as not drawn, to be drawn when the bot next starts. (manager) Asked through
    `/round rearm`, the manager's reply names the same forecast under "⚠️ **Not done**"."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await _place(league, days=3)
    phases.failing[1] = RuntimeError("forecast could not be drawn")
    interaction = await _asked_by(league, asker)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "draw_forecast"

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    if asker == "bot":
        lines = [line for line in league.bot.log_channel.sent if ARMED_AGAIN in line]
        assert len(lines) == 1, league.bot.log_channel.sent
        assert PHASE_1_NOT_DRAWN in lines[0]
    else:
        assert "⚠️ **Not done**" in reply(interaction)
        assert PHASE_1_NOT_DRAWN in reply(interaction).split("⚠️ **Not done**", 1)[1]


# ── A round already raced ───────────────────────────────────────────────────────────


async def test_a_raced_round_s_re_arming_arms_its_clean_ups_alone(tmp_path):
    """Weather and attendance on. Pro's round 3 was raced two hours ago and awaits its report
    verdicts, its timed work removed. Its re-arming, asked for its clean-ups alone, arms the
    forecast's and the check-in's clean-ups due a day after its start, against the queue's clock,
    and nothing else: no forecast, no check-in and no results submission is armed or run."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await league.write("UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?", R3)
    await _place(league, hours=-2)

    assert await _ask_rearm(league, cleanups_only=True) is not None
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert [row["state"] for row in await _rearmings(league)] == ["DONE"]
    assert league.armed == [("cleanups", [R3])]
    [armed] = leads_armed(league.bot.round_jobs)
    assert sorted(lead.kind for lead in armed["leads"]) == ["cleanup", "rsvp_cleanup"]
    assert armed["now"] == league.clock.now
    assert run_at_once(league.bot.round_jobs) == []


async def test_a_switched_off_module_adds_no_clean_up_to_a_raced_round_s_re_arming(tmp_path):
    """Weather off and attendance on. Pro's round 3 was raced two hours ago and awaits its report
    verdicts, its timed work removed. Its re-arming, asked for its clean-ups alone, arms the
    check-in's clean-up alone: weather, being off, answers nothing, and core reads no module's
    switch of its own."""
    league = await ongoing_league(tmp_path, attendance=True)
    await league.write("UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?", R3)
    await _place(league, hours=-2)

    assert await _ask_rearm(league, cleanups_only=True) is not None
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [armed] = leads_armed(league.bot.round_jobs)
    assert armed["rnd"].id == R3
    assert [lead.kind for lead in armed["leads"]] == ["rsvp_cleanup"]


async def test_a_raced_round_s_clean_ups_already_due_run_at_once(tmp_path):
    """Weather and attendance on. Pro's round 3 was raced a day and an hour ago and awaits its
    report verdicts, its Phase 3 forecast (message 8003) posted and its check-in call standing
    (7001 to 7003): its clean-ups fell due an hour ago while its timed work stood removed. Its
    re-arming, asked for its clean-ups alone, runs them at once, as a restart does: the forecast
    is deleted, the call taken down and the round's check-in marked over."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await league.write("UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?", R3)
    await _place(league, days=-1, hours=-1)
    await posted_forecast(league, R3, 3, 8003)

    await _ask_rearm(league, cleanups_only=True)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert 8003 not in league.channel(PRO_CH.forecast).messages
    checkin = league.channel(PRO_CH.checkin)
    assert all(mid not in checkin.messages for mid in CALL_MESSAGES)
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 1


async def test_a_raced_round_s_clean_ups_log_line_reads_are_armed_again(tmp_path):
    """Pro's round 3 is final, raced two hours ago, its timed work removed for a `/round cancel`
    that was refused. Its re-arming, asked for its clean-ups alone, runs to its end, and the log
    channel gets one line saying exactly that the next-day clean-ups of round 3 in **Pro** are
    armed again, `/round cancel` having been refused."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", R3)
    await _place(league, hours=-2)

    assert await _ask_rearm(league, cleanups_only=True) is not None
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert [row["state"] for row in await _rearmings(league)] == ["DONE"]
    lines = [line.split("\n――", 1)[0]
             for line in league.bot.log_channel.sent if "armed again" in line]
    assert lines == [CLEAN_UPS_ARMED_AGAIN], league.bot.log_channel.sent
