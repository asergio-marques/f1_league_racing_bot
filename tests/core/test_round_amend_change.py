"""Amending a round on the change queue (#439, slice 4b, amendment A).

`/round amend` offers its confirmation as today. Confirm reads the round again and asks the change
queue for the amendment, which is judged when it is asked and again when it runs, in today's
Confirm words. Its jobs: the amendment judged (`judge`), the round's timed work removed (`unarm`),
one save writing the round's fields, its record, the weather and check-in state it withdraws and
the division's renumbering together (`apply`), the round's timed work armed again against the
round as it then stands (`arm`, which a league admin cannot discard), then the check-in call taken
down and posted again, each withdrawn forecast deleted, the invalidation notice and each phase due
at once, each a job of its own, `close`, which reads the round list for the reply, and last the
division's calendar posted again (`post_calendar`) and the one it replaces deleted
(`delete_replaced`), where one was posted before (#916).

Every test drives the real cog and the real queue through `tests/support/season_league.py`'s
`ongoing_league`, with "now" pinned. Pro's round 3 (id 213) is NOT_RUN 90 days out, its check-in
call standing; round 4 (id 214) 120 days out. The tests under "What an amendment of a raced
season's round leaves behind" amend Am's round 3 (id 223), which has no check-in call, unless they
say otherwise. The weather phases are recorded rather than run
(`phases`), patched before the league is built so that the builder's hooks reach the recorder
however they bind it; the call is posted as attendance posts it, and read from what its check-in
channel was sent (`reposts`).
"""
from __future__ import annotations

import asyncio
import contextlib
import importlib
import io
import json
import sqlite3
import sys
from collections.abc import Callable
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, call, patch

import discord
import pytest

from leaguebot.utils.messages import discord_ts
from leaguebot.weather.utils.message_builder import mystery_notice_message
from tests.support.calendar_drawing import CalendarDrawingStub, draw_calendars_with
from tests.support.change_queue import (
    discard_job,
    http_error,
    refuse_the_job,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.drawn_notices import GROUPED_NOTICE, logged_block
from tests.support.season_league import (
    call_posted,
    AM,
    CALENDAR_MESSAGE,
    CALL_MESSAGES,
    CONOR,
    DIVISIONS,
    ECHO,
    LIAM,
    LONG_LAST_NOTICE,
    MARCO,
    GOLF,
    PRO,
    PRO_ROLE,
    _admin_interaction,
    _refusing_delete,
    amend_round,
    amendment_changes,
    cancel_round,
    cancellation_changes,
    long_check_in_posts,
    ongoing_league,
    posted_forecast,
    profile_id,
    leads_armed,
    round_id,
    run_at_once,
)
from tests.support.mentions import NOBODY, notified
from tests.support.teams import reserve_team_has_a_role


PRO_CH, AM_CH = DIVISIONS[PRO][3], DIVISIONS[AM][3]
R3, R4 = round_id(PRO, 3), round_id(PRO, 4)
HORIZONS = (5, 2, 2)

AMENDED = "✅ Round amended successfully."
ACK = (
    "⏳ Amending round 3 in **Pro**. This message will be updated when it is done; if it takes "
    "longer, the log channel will say so. It begins with job #"
)
SUCCESS = "| /round amend | Success"
NOTHING_AMENDED = (
    "Nothing was amended: round 3 in **Pro** stands as it was. Run `/round amend` again."
)
SAVE_DISCARDED = (
    "Nothing was amended: round 3 in **Pro** stands as it was, its timed work armed again. Run "
    "`/round amend` again."
)
CANNOT_DISCARD = (
    "⛔ This job can't be discarded: without it round 3 in **Pro** would never run. Fix what "
    "stopped it and press **Retry**."
)
NO_LONGER = "⛔ This round can no longer be amended:\n- "
NOTHING_CHANGED = "\n\n**Nothing has been changed.** Run `/round amend` again to start over."
NOT_DONE = "⚠️ **Not done**"
#: The message of a check-in call recorded as posted late at a restart.
LATE_CALL = 7101
#: What each stop notice adds where an amendment's call is refused, by what is left of the round.
EARLIER_STANDS = "the earlier call still stands, and the answers given to it count"
ANSWERS_KEPT = ("no call stands; the answers given to the earlier call are kept, and count if "
                "this call is posted before the check-in deadline")
NONE_SEEN = "no call for this round can be seen, its message or its channel gone"
NOTHING_LEFT = ("no call stands, and no attendance rows are open for this round until this call "
                "is posted")
MAY_HAVE_LANDED = ("; it may have reached Discord all the same: the bot posts it again on its "
                   "next try, while the check-in deadline is ahead, and any second copy is to be "
                   "deleted by hand")
#: What the stop notice adds where no call stands: the command that posts one, filled in.
POST_BY_HAND = ("; once the cause is cleared, a call discarded is posted by hand with "
                "`/attendance post-check-in division: Pro round: 3`")
NOT_POSTED = "ATTENDANCE | check-in call | NOT POSTED"


def _held(number: int, moment: datetime) -> str:
    """The refusal of a move onto the moment Pro's round *number* holds."""
    return (
        f"This division already holds round {number} at {discord_ts(moment)}. "
        "Two rounds of one division cannot share a moment."
    )


# ── Recorders, patched before the league is built ──────────────────────────────────



@pytest.fixture
def phases(monkeypatch):
    """Weather's draw of each phase, recording `(phase, round id)` in `ran` as the amendment's
    `draw_forecast` job makes it, then drawn as weather draws it; a phase in `failing` raises its
    fault instead, as a fault of the bot's own (`tests/support/weather_draws.py`)."""
    from tests.support.weather_draws import recorded_draws

    return recorded_draws(monkeypatch)


class _Reposts:
    """What the `reposts` fixture saw of the league it wrapped: the check-in calls posted, and
    the fault their sends are refused with."""

    def __init__(self) -> None:
        self.league: Any = None

    @property
    def posted(self) -> list[tuple[int, int]]:
        """`(round id, division id)` of each check-in call sent since the league was built: a
        send to a check-in channel whose message stands recorded as a round's call."""
        if self.league is None:
            return []
        checkins = {DIVISIONS[division][3].checkin for division in DIVISIONS}
        sent = [(cid, mid) for kind, cid, mid in self.league.events
                if kind == "send" and cid in checkins]
        with contextlib.closing(sqlite3.connect(self.league.db_path)) as db, db:
            calls = {(int(channel), int(message)): (rid, division)
                     for rid, division, message, channel in db.execute(
                         "SELECT round_id, division_id, message_id, channel_id "
                         "FROM rsvp_embed_messages")}
        return [calls[each] for each in sent if each in calls]

    def refuse_sends(self, fault: BaseException | None) -> None:
        """Every send to Pro's check-in channel raises *fault* in its place."""
        self.league.channel(PRO_CH.checkin).send_fails = fault


@pytest.fixture
def reposts(monkeypatch):
    """The check-in call posted as attendance posts it, by its own job, and recorded from what
    Discord was sent, so that no test leans on which code posts it.

    It wraps this module's `ongoing_league`: the league each test builds gets attendance's own
    service, its writers included (`_attendance_as_it_is`), and the fixture keeps it. `posted`
    is `(round id, division id)` of each call sent to a check-in channel and recorded as the
    round's call; `refuse_sends(fault)` refuses every send to Pro's check-in channel with it."""
    record = _Reposts()
    built = ongoing_league

    async def _wrapped(*args: Any, **kwargs: Any) -> Any:
        league = await built(*args, **kwargs)
        _attendance_as_it_is(league, monkeypatch)
        record.league = league
        return league

    monkeypatch.setattr(sys.modules[__name__], "ongoing_league", _wrapped)
    return record


# ── Helpers ─────────────────────────────────────────────────────────────────────────


def _at(league: Any, **delta: float) -> str:
    """The moment *delta* from "now", as `/round amend` takes it."""
    return (league.clock.now + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%S")


async def _moment(league: Any, rid: int = R3) -> datetime:
    """Round *rid*'s moment, parsed as stored: one stored without its offset is left naive, and so
    equals no moment in UTC."""
    [row] = await league.rows("SELECT scheduled_at FROM rounds WHERE id = ?", rid)
    return datetime.fromisoformat(row["scheduled_at"])


def _when(league: Any, **delta: float) -> datetime:
    return datetime.fromisoformat(_at(league, **delta)).replace(tzinfo=timezone.utc)


async def _numbers(league: Any) -> dict[int, int]:
    rows = await league.rows("SELECT id, round_number FROM rounds WHERE division_id = ?", PRO)
    return {row["id"]: row["round_number"] for row in rows}


async def _status(league: Any, rid: int = R3) -> str:
    return (await league.rows("SELECT status FROM rounds WHERE id = ?", rid))[0]["status"]


async def _set_status(league: Any, status: str, rid: int = R3) -> None:
    await league.write("UPDATE rounds SET status = ? WHERE id = ?", status, rid)


async def _change(league: Any) -> dict[str, Any]:
    """The one amendment asked of the queue."""
    rows = await amendment_changes(league)
    assert len(rows) == 1, rows
    return rows[0]


async def _jobs(league: Any) -> list[dict[str, Any]]:
    return await step_rows(league.db_path, (await _change(league))["id"])


async def _job(league: Any, name: str) -> dict[str, Any]:
    found = [job for job in await _jobs(league) if job["name"] == name]
    assert len(found) == 1, await _jobs(league)
    return found[0]


async def _ran(league: Any) -> list[str]:
    """The amendment's jobs that were carried out, in order: those a module turned off dropped
    left out."""
    return [job["name"] for job in await _jobs(league)
            if job["done_at"] and not (job["result"] or {}).get("dropped")]


async def _run_through(league: Any, name: str) -> None:
    """Run the queue a job at a time until the amendment's job called *name* is done."""
    for _ in range(100):
        if any(job["name"] == name and job["done_at"] for job in await _jobs(league)):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"the amendment's job {name} never finished: {await _jobs(league)}")


async def _stopped_at(league: Any) -> str | None:
    job = await stopped_job(league.db_path)
    return job["name"] if job else None


async def _no_last_notice(league: Any) -> None:
    """The league runs no check-in last notice (0 hours). Round 3's last notice is recorded as
    posted, which refuses a move putting its call's moment in the past (#606); with no last notice
    only the call and the deadline are judged, so such a move is offered as before."""
    await league.write("UPDATE attendance_config SET rsvp_last_notice_hours = 0")


async def _last_notice_unposted(league: Any) -> str:
    """Round 3's last notice not yet posted, its call standing; gives the message it was."""
    [row] = await league.rows(
        "SELECT last_notice_msg_ids FROM rsvp_embed_messages WHERE round_id = ?", R3
    )
    await league.write(
        "UPDATE rsvp_embed_messages SET last_notice_msg_ids = NULL WHERE round_id = ?", R3
    )
    return str(row["last_notice_msg_ids"])


async def _amended(league: Any, number: int = 3, **fields: str) -> Any:
    """Run `/round amend` for Pro's round *number* and press its Confirm; gives the press."""
    press = await amend_round(league, "Pro", number, **fields)
    assert press is not None, "nothing was offered"
    assert not league.errors, league.errors
    return press


def _content(call: Any) -> str:
    return str(call.args[0]) if call.args else str(call.kwargs.get("content", ""))


def _acknowledged(press: Any) -> str:
    """What Confirm was first answered with: the deferred press's first follow-up."""
    calls = press.followup.send.await_args_list
    return _content(calls[0]) if calls else ""


def _outcome(press: Any) -> str:
    """What the acknowledgement was last updated to say."""
    edits = press.followup.send.return_value.edit.await_args_list
    return _content(edits[-1]) if edits else ""


def _said_to(interaction: Any) -> list[str]:
    calls = (interaction.response.send_message.await_args_list
             + interaction.followup.send.await_args_list)
    return [_content(call) for call in calls]


def _log_lines(league: Any) -> list[str]:
    return list(league.bot.log_channel.sent)


def _stop_notices(league: Any) -> list[str]:
    """The log channel's notices that the queue stopped, and its lines of a Retry that failed."""
    return [line for line in _log_lines(league)
            if "The queue is stopped at job #" in line or line.startswith("❌ Retry of job #")]


def _real_call(league: Any, monkeypatch: Any) -> None:
    """Attendance's own call poster, drawing no picture (the image module's check-in graphic
    gives none) and reading the division's check-in channel as it stands. The call's record —
    its message and the round's NO_RSVP rows — is written by the call's own job in its save
    (#439, slice 6b, C28), through attendance's stores. The attendance service's forms on a handed
    connection are attendance's own too, and the rest are left as the league's doubles."""
    from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService

    monkeypatch.setattr(
        league.bot.image_drawing, "attach_check_in_call", AsyncMock(return_value=(None, ()))
    )
    attendance = AttendanceService(league.db_path)
    league.bot.attendance_service.get_division_config = attendance.get_division_config
    for name in dir(AttendanceService):
        if name.endswith("_on") and not name.startswith("_"):
            setattr(league.bot.attendance_service, name, getattr(attendance, name))


def _attendance_as_it_is(league: Any, monkeypatch: Any) -> None:
    """`_real_call`, everything else of the attendance service made real as well."""
    from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService

    _real_call(league, monkeypatch)
    attendance = AttendanceService(league.db_path)
    for name in dir(AttendanceService):
        if not name.startswith("_") and callable(getattr(AttendanceService, name)):
            setattr(league.bot.attendance_service, name, getattr(attendance, name))


def _success_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if SUCCESS in line]


def _amend_refusals(league: Any) -> list[str]:
    return [line for line in _log_lines(league)
            if line.startswith("⛔") and "/round amend" in line]


def _everywhere(name: str, new: Any) -> ExitStack:
    """Patch season_service's *name* with *new*, and the change type's own reference to it."""
    stack = ExitStack()
    for module_name in ("leaguebot.core.services.seasons.season_service",
                        "leaguebot.core.services.rounds.round_amend_change"):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        if hasattr(module, name):
            stack.enter_context(patch.object(module, name, new))
    return stack


def _renumbering_fails() -> ExitStack:
    return _everywhere("renumber_rounds_on",
                       AsyncMock(side_effect=RuntimeError("disk I/O error")))


def _blind_to_the_queue() -> ExitStack:
    """Every check reading the queue for a change in hand finds none, as two asks in the same
    instant leave each other unseen."""
    from leaguebot.framework.services.queue import queue_records

    real = queue_records.in_hand

    async def _nothing(*_args: Any, **_kwargs: Any) -> list[Any]:
        return []

    stack = ExitStack()
    for name, module in list(sys.modules.items()):
        if name.startswith("leaguebot.") and getattr(module, "in_hand", None) is real:
            stack.enter_context(patch.object(module, "in_hand", _nothing))
    return stack


def _unarming_fails(league: Any) -> None:
    league.bot.round_jobs.cancel_round = MagicMock(
        side_effect=RuntimeError("job store unavailable")
    )


def _unarming_mended(league: Any) -> None:
    league.bot.round_jobs.cancel_round = MagicMock(
        side_effect=lambda round_id, **_only: league.unarmed.append(round_id)
    )


def _judging_fails(monkeypatch: Any) -> Callable[[], None]:
    """The amendment's windows can be read once more, by the check as the change starts, and
    not again, so that the change stops at `judge`: weather's settings, which an amendment reads
    whatever weather's switch, cannot be read a second time. Gives what mends it."""
    from leaguebot.weather.services import weather_config_service

    reading = weather_config_service.get_weather_pipeline_config
    reads = {"n": 0}

    async def _read(db_path: str) -> Any:
        reads["n"] += 1
        if reads["n"] >= 2:
            raise RuntimeError("database is locked")
        return await reading(db_path)

    monkeypatch.setattr(weather_config_service, "get_weather_pipeline_config", _read)
    return lambda: monkeypatch.setattr(
        weather_config_service, "get_weather_pipeline_config", reading
    )


async def _stopped_blocker(league: Any) -> None:
    """Am's round 3, its check-in call standing, cancelled with Am's check-in channel deleted: the
    queue stops at its notice, and whatever is asked after it waits."""
    await call_posted(league, AM, 3)
    league.remove_channel(AM_CH.checkin)
    await cancel_round(league, "Am", 3)
    assert not league.errors, league.errors
    await run_queue(league.bot)
    assert await _stopped_at(league) == "notify_checkin"


async def _clear_blocker(league: Any) -> None:
    league.restore_channel(AM_CH.checkin)
    await retry_job(league.bot)


# ── The defects ─────────────────────────────────────────────────────────────────────


async def test_a_stop_after_the_amendment_is_saved_arms_the_round_again_on_restart(tmp_path):
    """Pro's round 3 moved past round 4. The queue is stopped once the save is made; after a
    restart the round is armed against its new moment, the rounds stand renumbered and one
    success line records the amendment."""
    league = await ongoing_league(tmp_path)
    await _amended(league, scheduled_at=_at(league, days=150))
    await _run_through(league, "apply")
    assert league.armed == []

    await league.restart()
    await run_queue(league.bot)

    assert league.armed == [("results", [R3])]
    assert await _moment(league) == _when(league, days=150)
    assert (await _numbers(league))[R3] == 4 and (await _numbers(league))[R4] == 3
    assert len(_success_lines(league)) == 1


async def test_the_timed_work_is_removed_before_the_save_and_armed_after_it(tmp_path):
    """The save fails: the queue stops at it with round 3's timed work already removed and
    nothing armed; once the save goes through on Retry, the round is armed."""
    league = await ongoing_league(tmp_path)
    await _amended(league, scheduled_at=_at(league, days=150))

    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        assert league.unarmed == [R3]
        assert league.armed == []

    await retry_job(league.bot)

    assert league.unarmed == [R3]
    assert league.armed == [("results", [R3])]


async def test_the_rounds_are_renumbered_in_the_amendment_s_own_save(tmp_path):
    """Round 3 moved past round 4, and the renumbering fails: nothing of the amendment is
    written — not the moment, not its record, not the numbers — and the queue stops at the
    save."""
    league = await ongoing_league(tmp_path)
    before = await _moment(league)
    await _amended(league, scheduled_at=_at(league, days=150))

    with _renumbering_fails():
        await run_queue(league.bot)

        assert await _stopped_at(league) == "apply"
    assert await _moment(league) == before
    assert await _numbers(league) == {round_id(PRO, n): n for n in (1, 2, 3, 4)}
    assert await league.rows(
        "SELECT * FROM audit_entries WHERE change_type = 'round.scheduled_at'"
    ) == []
    assert _success_lines(league) == []


async def test_the_success_line_is_saved_with_the_amendment(tmp_path):
    """Round 3, ninety days out, moved a day later. The arming fails after the save, stopping
    the queue: the round already stands at its new moment and its success line, saved with the
    amendment, is already in the log channel. The bot restarts: the line stands once, naming the
    round by its number and its division, `round 3 in **Pro**`, never its database id, and its new
    time with the time it replaced,
    each as a Discord timestamp, `time: <t:…:F> (was <t:…:F>)`, and once only after the arming
    goes through on Retry."""
    league = await ongoing_league(tmp_path)
    await _amended(league, scheduled_at=_at(league, days=91))
    league.arming_fails = RuntimeError("job store unavailable")
    await run_queue(league.bot)
    assert await _stopped_at(league) == "arm"
    assert await _moment(league) == _when(league, days=91)
    assert len(_success_lines(league)) == 1

    await league.restart()
    await run_queue(league.bot)

    [line] = _success_lines(league)
    assert line.split("\n")[1:3] == [
        "  round 3 in **Pro**",
        f"  time: {discord_ts(_when(league, days=91))} (was {discord_ts(_when(league, days=90))})",
    ]
    league.arming_fails = None
    await retry_job(league.bot)
    assert len(_success_lines(league)) == 1


async def test_the_manager_is_told_at_once_naming_the_job_and_the_reply_is_updated_with_the_round_list(
    tmp_path,
):
    from leaguebot.core.utils.formatting import format_round_list

    league = await ongoing_league(tmp_path)
    press = await _amended(league, scheduled_at=_at(league, days=91))

    assert _acknowledged(press).startswith(ACK)
    assert _outcome(press) == ""

    await run_queue(league.bot)

    rounds = await league.bot.season_service.get_division_rounds(PRO)
    assert _outcome(press) == AMENDED + "\n\n" + format_round_list(rounds)


@pytest.mark.parametrize("cleared", ["retried", "discarded"])
async def test_a_withdrawn_forecast_discord_will_not_delete_stops_the_queue_keeping_its_record(
    tmp_path, cleared,
):
    """Weather on; round 3's phase 1 forecast (message 8001) was posted, and the round is moved
    91 days out, withdrawing it. Discord refuses to delete the message: the queue stops at its
    deletion with the forecast's record kept. Retried once Discord allows it, the message and its
    record go; discarded, the reply names it with its link, to delete by hand."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 1, 8001)
    league.undeletable.add(8001)
    press = await _amended(league, scheduled_at=_at(league, days=91))

    await run_queue(league.bot)

    assert await _stopped_at(league) == "delete_forecast"
    forecasts = "SELECT * FROM forecast_messages WHERE round_id = ? AND phase_number = 1"
    assert len(await league.rows(forecasts, R3)) == 1
    if cleared == "retried":
        league.undeletable.clear()
        await retry_job(league.bot)
        assert 8001 not in league.channel(PRO_CH.forecast).messages
        assert await league.rows(forecasts, R3) == []
        assert NOT_DONE not in _outcome(press)
        return
    await discard_job(league.bot)
    outcome = _outcome(press)
    assert outcome.startswith(AMENDED) and NOT_DONE in outcome
    named = ("**Pro** — forecast channel: the withdrawn Phase 1 forecast could not be deleted, "
             "and a league admin discarded it; delete it by hand (")
    [bullet] = [line for line in outcome.splitlines() if named in line]
    assert "8001" in bullet


#: The invalidation notice's last line where an updated forecast will follow, and where the round
#: is a mystery round now and none will.
UPDATE_FOLLOWS = "An updated forecast will be posted automatically."
NO_UPDATE_FOLLOWS = "It is now a mystery round, so no updated forecast will be posted."
SUZUKA = "Suzuka International Racing Course"


def _invalidation(round_: str, *changes: str, follows: str | None = UPDATE_FOLLOWS) -> str:
    """The invalidation notice's words after any role mention: the round as it stands after the
    amendment (*round_*), a line for each thing changed, and the line saying what *follows*, left
    out where nothing does."""
    return "\n".join([
        "⚠️ **Weather Forecast Invalidated**",
        f"{round_} has been amended, and the forecasts posted for it no longer stand.",
        *changes, *([follows] if follows else []),
    ])


def _date_line(old: datetime, new: datetime) -> str:
    """The invalidation notice's line for a round moved from *old* to *new*."""
    return f"**Date:** {discord_ts(old)} → {discord_ts(new)}"


@pytest.mark.parametrize("role, mention, allowed, pictures", [
    pytest.param(PRO_ROLE, f"<@&{PRO_ROLE}> ",
                 {"everyone": False, "users": set(), "roles": {PRO_ROLE}}, False, id="role set"),
    pytest.param(0, "", NOBODY, False, id="no role"),
    pytest.param(PRO_ROLE, f"<@&{PRO_ROLE}> ",
                 {"everyone": False, "users": set(), "roles": {PRO_ROLE}}, True,
                 id="role set, forecasts as pictures"),
])
async def test_the_invalidation_notice_notifies_the_division_s_role(
    tmp_path, monkeypatch, role, mention, allowed, pictures,
):
    """Weather on; round 3, at Silverstone, has its posted phase 1 forecast withdrawn by moving
    the round ninety-one days on. The notice in Pro's forecast channel that the forecasts no
    longer stand begins with Pro's role mention and notifies that role alone, no member and not
    everyone. Its words after the mention name the round and its circuit, the date alone as what
    changed, old and new, and say an updated forecast follows; its message and Pro's forecast
    channel are recorded as the round's one standing notice. Where Pro has no role set (0), the
    notice mentions no role, never `<@&0>`, and notifies nobody. Where forecasts are posted as
    pictures (images on, the forecast picture drawing stood in to hand back a PNG should anything
    draw one; no forecast is posted again), the notice is still text alone, carrying no file."""
    league = await ongoing_league(tmp_path, weather=True, images=pictures, horizons=HORIZONS)
    if pictures:
        monkeypatch.setattr(league.bot.image_drawing, "attach_forecast", AsyncMock(
            side_effect=lambda *_a, **_k: (
                discord.File(io.BytesIO(b"png"), filename="forecast.png"), ()))
        )
    await league.write("UPDATE divisions SET mention_role_id = ? WHERE id = ?", role, PRO)
    await posted_forecast(league, R3, 1, 8001)
    was = await _moment(league)
    await _amended(league, scheduled_at=_at(league, days=91))

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert league.texts(PRO_CH.forecast) == [mention + _invalidation(
        "Round 3 (Silverstone)", _date_line(was, _when(league, days=91)))]
    assert league.channel(PRO_CH.forecast).files == [None]
    [call] = league.channel(PRO_CH.forecast).send.await_args_list
    assert notified(call.kwargs.get("allowed_mentions")) == allowed
    [notice] = [mid for kind, mid in _forecast_events(league) if kind == "send"]
    assert await league.rows(
        "SELECT phase_number, message_id, channel_id FROM forecast_messages WHERE round_id = ?", R3
    ) == [{"phase_number": 4, "message_id": notice, "channel_id": PRO_CH.forecast}]


@pytest.mark.parametrize("track, sprint, days, number", [
    pytest.param(True, False, 91, 3, id="track and date"),
    pytest.param(False, True, 91, 3, id="format and date"),
    pytest.param(True, True, 91, 3, id="track, date and format"),
    pytest.param(False, False, 121, 4, id="moved past round 4, which renumbers it"),
])
async def test_the_invalidation_notice_names_the_round_and_each_thing_changed(
    tmp_path, track, sprint, days, number,
):
    """Weather on; Pro's round 3, a Normal round at Silverstone ninety days out, has its phase 1
    forecast posted. One amendment moves it to ninety-one days out and to Suzuka, or makes it a
    Sprint round, or both; or moves it alone, past round 4, so that it becomes round 4. The notice
    in Pro's forecast channel names the round by the number and the circuit it has after the
    amendment, then lists only what changed, each old and new: the track, the date, the format."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 1, 8001)
    was = await _moment(league)
    fields = {**({"track": SUZUKA} if track else {}), **({"format": "SPRINT"} if sprint else {})}
    await _amended(league, scheduled_at=_at(league, days=days), **fields)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert (await _numbers(league))[R3] == number
    changes = [
        *([f"**Track:** Silverstone → {SUZUKA}"] if track else []),
        _date_line(was, _when(league, days=days)),
        *(["**Format:** Normal → Sprint"] if sprint else []),
    ]
    assert league.texts(PRO_CH.forecast) == [f"<@&{PRO_ROLE}> " + _invalidation(
        f"Round {number} ({SUZUKA if track else 'Silverstone'})", *changes)]


@pytest.mark.parametrize("why", ["made a mystery round", "race passed"])
async def test_the_invalidation_notice_promises_no_updated_forecast_where_none_will_follow(
    tmp_path, why,
):
    """Weather on; Pro's round 3, a Normal round at Silverstone ninety days out, has its phase 1
    forecast posted. Made a mystery round, its notice shows the change of format alone, with no
    line for the track it no longer names, and says that no updated forecast will be posted.
    Moved a day later instead, and the amendment left waiting once the round is armed again until
    that race has passed, its notice names the round and its date and ends there, promising
    nothing."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 1, 8001)
    if why == "made a mystery round":
        await _amended(league, format="MYSTERY")
        said = _invalidation("Round 3 (Mystery)", "**Format:** Normal → Mystery",
                             follows=NO_UPDATE_FOLLOWS)
    else:
        moved = _when(league, days=91)
        said = _invalidation("Round 3 (Silverstone)", _date_line(await _moment(league), moved),
                             follows=None)
        await _amended(league, scheduled_at=_at(league, days=91))
        await _run_through(league, "arm")
        league.clock.advance(days=92)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert league.texts(PRO_CH.forecast) == [f"<@&{PRO_ROLE}> {said}"]


async def test_an_amendment_saved_before_the_update_posts_its_notice_with_no_change_lines(tmp_path):
    """Weather on; Pro's round 3 has its phase 1 forecast posted and is moved a day later. The bot
    is updated once the amendment is saved: the save kept nothing of what changed, as the bot
    before the update kept it. The amendment runs on to its end, nothing raising, and its notice
    names the round and says an updated forecast follows, with no line of what changed."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 1, 8001)
    await _amended(league, scheduled_at=_at(league, days=91))
    await _run_through(league, "apply")
    saved = dict((await _job(league, "apply"))["result"])
    del saved["changed"]
    await league.write("UPDATE queued_change_steps SET result = ? WHERE change_id = ? AND name = ?",
                       json.dumps(saved), (await _change(league))["id"], "apply")

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert (await _change(league))["state"] == "DONE"
    assert league.texts(PRO_CH.forecast) == [
        f"<@&{PRO_ROLE}> " + _invalidation("Round 3 (Silverstone)")]


async def test_an_invalidation_notice_whose_record_fails_is_removed_before_it_is_posted_again(
    tmp_path,
):
    """Weather on; round 3's posted phase 1 forecast is withdrawn by moving the round. The notice
    is sent and recording it fails: the queue stops at the notice, its message standing. Retried
    once the record can be saved, that message is deleted before the notice is posted again, and
    the one now standing is the one recorded."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 1, 8001)
    await league.write(
        "CREATE TRIGGER refuse_forecast_row BEFORE INSERT ON forecast_messages "
        "BEGIN SELECT RAISE(ABORT, 'the disk is full'); END"
    )
    await _amended(league, scheduled_at=_at(league, days=91))
    await run_queue(league.bot)

    assert await _stopped_at(league) == "notify_invalidation"
    [_, (kind, copy)] = _forecast_events(league)
    assert kind == "send"

    await league.write("DROP TRIGGER refuse_forecast_row")
    await retry_job(league.bot)

    assert await _stopped_at(league) is None
    [removed, (kind, notice)] = _forecast_events(league)[2:]
    assert removed == ("delete", copy) and kind == "send"
    assert list(league.channel(PRO_CH.forecast).messages) == [notice]
    assert await _forecasts(league) == {4: notice}


@pytest.mark.parametrize("fields, changes", [
    pytest.param({"track": SUZUKA}, [f"**Track:** Silverstone → {SUZUKA}"], id="its track changed"),
    pytest.param({"track": SUZUKA, "format": "NORMAL"},
                 [f"**Track:** not set → {SUZUKA}", "**Format:** Mystery → Normal"],
                 id="a mystery round made a Normal round"),
])
@pytest.mark.parametrize("notices", [
    pytest.param([8004], id="one message"),
    pytest.param([8004, 8014], id="two messages"),
])
async def test_a_round_amended_again_while_its_invalidation_notice_stands_replaces_the_notice(
    tmp_path, fields, changes, notices,
):
    """Weather on; Pro's round 3 is ninety days out, its forecasts withdrawn by an earlier
    amendment whose notice still stands, in one message (8004) or, being too long for one, in two
    (8004 and 8014), no new forecast being out. It is amended again: from Silverstone to Suzuka,
    or, having been made a mystery round, which names no circuit, to a Normal round at Suzuka. A
    new notice names this latest change alone, a circuit the round did not have as "not set", and
    notifies Pro's role again; once it is up every message of the old one is deleted, and the new
    one is the one recorded."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    if "format" in fields:
        await league.write(
            "UPDATE rounds SET format = 'MYSTERY', track_name = NULL WHERE id = ?", R3)
    await posted_forecast(league, R3, 4, 8004)
    if len(notices) > 1:
        league.channel(PRO_CH.forecast).seed(notices[1], "the rest of the notice")
        await league.write("UPDATE forecast_messages SET message_ids = ? WHERE round_id = ?",
                           json.dumps(notices), R3)
    await _amended(league, **fields)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    [(kind, notice), *deleted] = _forecast_events(league)
    assert kind == "send" and sorted(deleted) == sorted(("delete", each) for each in notices)
    assert league.texts(PRO_CH.forecast) == [
        f"<@&{PRO_ROLE}> " + _invalidation(f"Round 3 ({SUZUKA})", *changes)]
    [sent] = league.channel(PRO_CH.forecast).send.await_args_list
    assert notified(sent.kwargs.get("allowed_mentions")) == {
        "everyone": False, "users": set(), "roles": {PRO_ROLE}}
    assert await _forecasts(league) == {4: notice}


async def test_a_second_invalidation_notice_discord_refuses_leaves_the_first_standing(tmp_path):
    """Weather on; Pro's round 3 has an earlier amendment's notice (message 8004) standing and no
    forecast. It is moved to Suzuka, and Discord refuses the new notice: the queue stops there,
    8004 still up with its record. Retried once Discord accepts, the new notice is posted and only
    then 8004 deleted."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 4, 8004)
    league.channel(PRO_CH.forecast).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )
    await _amended(league, track=SUZUKA)

    await run_queue(league.bot)

    assert await _stopped_at(league) == "notify_invalidation"
    assert _forecast_events(league) == []
    assert 8004 in league.channel(PRO_CH.forecast).messages
    assert await _forecasts(league) == {4: 8004}

    league.channel(PRO_CH.forecast).send_fails = None
    await retry_job(league.bot)

    assert await _stopped_at(league) is None
    [(kind, notice), deleted] = _forecast_events(league)
    assert kind == "send" and deleted == ("delete", 8004)
    assert await _forecasts(league) == {4: notice}


@pytest.mark.parametrize("case", ["a forecast stands beside the notice", "nothing changed"])
async def test_no_second_invalidation_notice_is_posted_where_nothing_new_was_withdrawn(
    tmp_path, case,
):
    """Weather on; Pro's round 3 has an earlier amendment's notice (message 8004) standing. Either
    its phase 1 forecast (message 8001) is up beside it, a league admin having discarded the
    notice's deletion, and the round, three days out, is moved to four days out, which withdraws
    nothing; or no forecast is up and the round is amended to Suzuka, which another amendment has
    made its circuit by the time this one runs, so that it changes nothing. No notice is posted,
    and what stood still stands with its record."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 4, 8004)
    standing = {4: 8004}
    if case == "nothing changed":
        await _amended(league, track=SUZUKA)
        await league.write("UPDATE rounds SET track_name = ? WHERE id = ?", SUZUKA, R3)
    else:
        await _place_r3(league, days=3)
        await posted_forecast(league, R3, 1, 8001)
        standing[1] = 8001
        await _amended(league, scheduled_at=_at(league, days=4))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert _forecast_events(league) == []
    assert await _forecasts(league) == standing


async def test_a_withdrawn_forecast_left_recorded_does_not_stop_the_notice_being_replaced(
    tmp_path,
):
    """Weather on; Pro's round 3 has an earlier amendment's notice (message 8004) standing, and
    still the record of the phase 1 forecast (message 8001) that amendment withdrew, a league
    admin having discarded its deletion, so that phase 1 is not performed. It is moved to Suzuka.
    A new notice is posted and then 8004 deleted; the record of 8001 is left as it is."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 4, 8004)
    await posted_forecast(league, R3, 1, 8001)
    await league.write("UPDATE rounds SET phase1_done = 0 WHERE id = ?", R3)
    await _amended(league, track=SUZUKA)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    [(kind, notice), deleted] = _forecast_events(league)
    assert kind == "send" and deleted == ("delete", 8004)
    assert await _forecasts(league) == {1: 8001, 4: notice}


@pytest.mark.parametrize("told, days", [
    pytest.param(True, 4, id="its notice posted"),
    pytest.param(False, 91, id="its notice not yet posted"),
    pytest.param(False, 3, id="its notice owed at once"),
])
async def test_a_mystery_round_moved_with_a_leftover_invalidation_notice_is_told_only_once(
    tmp_path, told, days,
):
    """Weather on; Pro's round 3 is a mystery round with an earlier amendment's notice (message
    8004) still standing, and is moved to another date, staying a mystery round. Where its own
    mystery round notice is posted, three days out, its deletion of 8004 having been discarded,
    nothing is posted or deleted and both stand. Where that notice is not yet posted, ninety days
    out, a new invalidation notice is posted and then 8004 deleted. Where the round, its notice not
    yet posted, is moved from ninety days out to three, inside its first horizon, the mystery round
    notice is posted after that and the new invalidation notice then deleted, so that the mystery
    round notice alone is left."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    if told:
        notice = await _with_its_notice_posted(league, days=3)
    else:
        await league.write(
            "UPDATE rounds SET format = 'MYSTERY', track_name = NULL WHERE id = ?", R3)
    await posted_forecast(league, R3, 4, 8004)
    before = _forecast_events(league)
    await _amended(league, scheduled_at=_at(league, days=days))

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert (await _change(league))["state"] == "DONE"
    if told:
        assert _forecast_events(league) == before
        assert await _forecasts(league) == {0: notice, 4: 8004}
    elif days == 3:
        events = _forecast_events(league)
        assert [kind for kind, _ in events] == ["send", "delete", "send", "delete"]
        [replacement, old, notice, taken_down] = [mid for _, mid in events]
        assert (old, taken_down) == (8004, replacement)
        invalidation, given = league.texts(PRO_CH.forecast)
        assert "Invalidated" in invalidation and given == mystery_notice_message()
        assert await _forecasts(league) == {0: notice}
    else:
        [(kind, replacement), deleted] = _forecast_events(league)
        assert kind == "send" and deleted == ("delete", 8004)
        assert await _forecasts(league) == {4: replacement}


@pytest.mark.parametrize("which, job, name", [
    pytest.param("replaced", "delete_forecast_part",
                 "deleting the earlier invalidation notice of **Pro**",
                 id="replaced by a second notice"),
    pytest.param("replaced in two messages", "delete_forecast_part",
                 "deleting the earlier invalidation notice of **Pro**",
                 id="in two messages, replaced by a second notice"),
    pytest.param("updated", "delete_forecast",
                 "deleting the invalidation notice of round 3 in **Pro**",
                 id="its updated forecast up"),
])
async def test_an_invalidation_notice_an_amendment_cannot_delete_stops_the_queue_by_its_name(
    tmp_path, which, job, name,
):
    """Weather on; Pro's round 3, at Silverstone Circuit, has an earlier amendment's notice
    (message 8004) standing and no forecast, and is brought forward to three days out, so that a
    second notice replaces 8004 and phase 1 is then drawn and posted at once, which takes the
    second notice down. Discord refuses to delete the first notice, which stands in one message
    (8004) or, being too long for one, in two (8004 and 8014), or refuses to delete the second
    notice: the queue stops, the log channel naming the job by the invalidation notice, which
    still stands. A league admin discards it: the amendment's reply names the invalidation notice
    for deletion by hand, with the link of each of its messages. Neither calls it a phase, a
    withdrawn forecast or a part of anything."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await league.write("UPDATE rounds SET track_name = 'Silverstone Circuit' WHERE id = ?", R3)
    for session in ("SHORT_QUALIFYING", "LONG_RACE"):
        await league.write("INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
                           R3, session)
    await posted_forecast(league, R3, 4, 8004)
    refused = [8004]
    if which == "replaced in two messages":
        refused = [8004, 8014]
        forecast = league.channel(PRO_CH.forecast)
        forecast.seed(8014, "the rest of the notice")
        _refusing_delete(league, forecast.messages[8014])
        await league.write("UPDATE forecast_messages SET message_ids = ? WHERE round_id = ?",
                           json.dumps(refused), R3)
    press = await _amended(league, scheduled_at=_at(league, days=3))
    if which == "updated":
        await _run_through(league, "delete_forecast_part")
        refused = [(await _forecasts(league))[4]]
        _refusing_delete(league, league.channel(PRO_CH.forecast).messages[refused[0]])
    league.undeletable.update(refused)

    await run_queue(league.bot)

    assert await _stopped_at(league) == job
    assert set(refused) <= set(league.channel(PRO_CH.forecast).messages)
    if which == "updated":
        assert [(await _forecasts(league))[4]] == refused
    [stopped] = _stop_notices(league)
    assert name in stopped

    await discard_job(league.bot)

    assert (await _change(league))["state"] == "DONE"
    outcome = _outcome(press)
    if len(refused) == 1:
        assert ("**Pro** — forecast channel: the invalidation notice could not be deleted, and a "
                "league admin discarded it; delete it by hand (") in outcome
    [bullet] = [line for line in outcome.splitlines()
                if "**Pro** — forecast channel: the invalidation notice" in line]
    assert "by hand" in bullet
    for each in refused:
        assert f"/{PRO_CH.forecast}/{each}" in bullet, bullet
    for wrong in ("Phase 4", "withdrawn", "a part of"):
        assert wrong not in stopped and wrong not in outcome


async def test_an_invalidation_notice_discord_refuses_stops_the_queue(tmp_path):
    """Weather on; round 3's posted phase 1 forecast is withdrawn by moving the round, and
    Discord refuses the notice that the forecasts no longer stand: the queue stops at the
    notice, which nothing puts on the old retry queue. Discarded, the reply names it."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 1, 8001)
    league.channel(PRO_CH.forecast).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )
    press = await _amended(league, scheduled_at=_at(league, days=91))

    await run_queue(league.bot)

    assert await _stopped_at(league) == "notify_invalidation"
    assert league.texts(PRO_CH.forecast) == []
    assert await league.rows(
        "SELECT * FROM pending_messages WHERE channel_id = ?", PRO_CH.forecast
    ) == []
    await discard_job(league.bot)
    outcome = _outcome(press)
    assert outcome.startswith(AMENDED) and NOT_DONE in outcome
    assert ("**Pro** — forecast channel: the notice that its forecasts no longer stand could not "
            "be posted, and a league admin discarded it") in outcome


@pytest.mark.parametrize("notice", [
    pytest.param(CALL_MESSAGES[1:2], id="one message"),
    pytest.param(LONG_LAST_NOTICE, id="two messages"),
])
async def test_a_discarded_check_in_call_take_down_is_named_and_the_call_is_still_posted_again(
    tmp_path, reposts, notice,
):
    """Attendance on; round 3's call stands (messages 7001 to 7003) and the round is brought
    forward to three days out, inside its call's window. Discord refuses to delete the last
    notice (7002): the queue stops at the take-down, the call's record kept, and no call is
    posted again while it stands stopped. A league admin discards the take-down: the amendment
    goes on, the call is posted again beside the message left standing, and the reply names 7002
    to remove by hand: "1 message could not be deleted and must be removed by hand", with a link
    to it.

    Where the last notice (7002 and 7012) and the reserve announcement (7003 and 7013) each stand
    in two messages, the call and both messages of the announcement come down at the take-down,
    and the reply names both of the notice's: "2 messages could not be deleted", with their
    links."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    standing = await long_check_in_posts(league) if len(notice) > 1 else CALL_MESSAGES
    league.undeletable.update(notice)
    press = await _amended(league, scheduled_at=_at(league, days=3))
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    assert len(await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3)) == 1
    assert set(standing) & set(league.channel(PRO_CH.checkin).messages) == set(notice)
    assert reposts.posted == []

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert reposts.posted == [(R3, PRO)]
    assert set(notice) <= set(league.channel(PRO_CH.checkin).messages)
    outcome = _outcome(press)
    assert outcome.startswith(AMENDED) and NOT_DONE in outcome
    counted = "1 message" if len(notice) == 1 else f"{len(notice)} messages"
    links = ", ".join(f"https://discord.test/{PRO_CH.checkin}/{each}" for each in notice)
    assert (f"**Pro** — check-in call: {counted} could not be deleted and must be removed by "
            f"hand ({links})") in outcome


@pytest.mark.parametrize("meanwhile", [
    "the check-in deadline passes",
    "results entered",
    "the round cancelled",
    "round 4 takes the moment",
    pytest.param("the last notice is posted"),
])
async def test_an_amendment_judged_again_when_it_runs_is_refused_in_today_s_words(
    tmp_path, meanwhile,
):
    """Attendance on; the queue is stopped at Am's round 3 cancellation. Pro's round 3 is moved
    to two hours and ten minutes out, the league running no last notice, and confirmed, and
    waits; Am's round 4 is cancelled behind it. While they wait, the check-in deadline (two hours
    before the round) passes eleven minutes on, while the reply can still be updated, or round
    3's results are entered, or it is cancelled, or Pro's round 4 is moved to the moment asked.
    Or, its 24-hour last notice not yet posted, it is moved to two days out, and its last notice
    is posted while it waits (#606). Once the queue goes on, the amendment is refused in today's
    Confirm words, nothing of it written and nothing unarmed, and Am's round 4 is cancelled."""
    reasons = {
        "the check-in deadline passes": (
            "The check-in deadline for that moment has already passed, so the round would have "
            "no check-in at all. Move it further out, or shorten the deadline."
        ),
        "results entered": (
            "This round's results have been entered, so it can no longer be amended. Drivers "
            "have reports and appeals to lodge against them."
        ),
        "the round cancelled": "This round has been cancelled and can no longer be amended.",
        "the last notice is posted": (
            "The check-in last notice for this round has already been posted, so its check-in "
            "cannot be run again this close to the race. Move it far enough out that its "
            "check-in call is still to come."
        ),
    }
    league = await ongoing_league(tmp_path, attendance=True)
    if meanwhile == "the last notice is posted":
        notice = await _last_notice_unposted(league)
        delta = dict(days=2)
    else:
        await _no_last_notice(league)
        delta = dict(hours=2, minutes=10)
    await _stopped_blocker(league)
    before = await _moment(league)
    asked = _when(league, **delta)
    reasons["round 4 takes the moment"] = _held(4, asked)
    press = await _amended(league, scheduled_at=_at(league, **delta))
    behind = await cancel_round(league, "Am", 4)
    assert not league.errors, league.errors
    if meanwhile == "the last notice is posted":
        await league.write(
            "UPDATE rsvp_embed_messages SET last_notice_msg_ids = ? WHERE round_id = ?", notice, R3
        )
    elif meanwhile == "the check-in deadline passes":
        league.clock.advance(minutes=11)
    elif meanwhile == "results entered":
        await _set_status(league, "AWAITING_REPORT_VERDICTS")
    elif meanwhile == "round 4 takes the moment":
        await league.write(
            "UPDATE rounds SET scheduled_at = ? WHERE id = ?", asked.isoformat(), R4
        )
    else:
        await _set_status(league, "CANCELLED")

    await _clear_blocker(league)

    assert _outcome(press) == NO_LONGER + reasons[meanwhile] + NOTHING_CHANGED
    assert (await _change(league))["state"] == "REFUSED"
    assert await _moment(league) == before
    assert R3 not in league.unarmed
    assert len(_amend_refusals(league)) == 1
    assert behind.followup.send.return_value.edit.await_count >= 1
    am_4 = [row for row in await cancellation_changes(league)
            if json.loads(row["payload"]).get("round_id") == round_id(AM, 4)]
    assert [row["state"] for row in am_4] == ["DONE"]


async def test_a_track_amendment_whose_first_forecast_is_posted_while_it_waits_is_refused(tmp_path):
    """Weather and attendance on; Pro's round 3 is three days out, its first forecast not yet
    drawn, and the queue is stopped at Am's round 3 cancellation. Pro's round 3 is moved to the Hungaroring and
    confirmed, and waits. While it waits, its Phase 1 forecast is posted (message 8001). Once the
    queue goes on, the amendment is refused in today's words, that the first forecast was drawn
    for its present circuit, nothing of it written: the phases drawn are asked of weather when the
    amendment runs, not taken from when it was asked."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await league.write(
        "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
        (league.clock.now + timedelta(days=3)).astimezone(timezone.utc).isoformat(), R3,
    )
    await _stopped_blocker(league)
    [before] = await league.rows("SELECT track_name FROM rounds WHERE id = ?", R3)
    press = await _amended(league, 3, track="Hungaroring")
    await posted_forecast(league, R3, 1, 8001)

    await _clear_blocker(league)

    assert _outcome(press) == NO_LONGER + (
        "The first forecast for this round has already been posted, and it was drawn for its "
        "present circuit. Amend the round's moment as well to put the forecasts back in question."
    ) + NOTHING_CHANGED
    assert (await _change(league))["state"] == "REFUSED"
    [after] = await league.rows("SELECT track_name FROM rounds WHERE id = ?", R3)
    assert after["track_name"] == before["track_name"]
    assert len(_amend_refusals(league)) == 1


async def test_a_judgement_that_stopped_and_is_retried_after_the_window_passed_is_refused_by_the_save(
    tmp_path, monkeypatch,
):
    """Attendance on, its check-in deadline one hour before the round. Pro's round 3 is moved to
    two hours from now and confirmed; the check passes, and the judgement stops, its windows
    unreadable. Am's round 4 is cancelled behind it. The clock passes the new moment while the
    judgement stands stopped; the fault is mended and Retry is pressed. The save refuses in
    today's Confirm words, nothing of the amendment written, one refusal line, the round armed
    again as it stood, and Am's round 4 is cancelled."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await league.write("UPDATE attendance_config SET rsvp_deadline_hours = 1 WHERE id = 1")
    before = await _moment(league)
    await _amended(league, scheduled_at=_at(league, hours=2))
    mend = _judging_fails(monkeypatch)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "judge"
    await cancel_round(league, "Am", 4)
    assert not league.errors, league.errors

    league.clock.advance(hours=2, minutes=1)
    mend()
    await retry_job(league.bot)

    refused = (
        NO_LONGER
        + "A round cannot be moved into the past. Its result submission would open late, at "
        "once, and not at the round's moment. Give it a moment still to come.\n- "
        "The check-in deadline for that moment has already passed, so the round would have no "
        "check-in at all. Move it further out, or shorten the deadline."
        + NOTHING_CHANGED
    )
    assert (await _job(league, "apply"))["result"]["refused"] == refused
    assert (await _change(league))["state"] == "DONE"
    assert len(_amend_refusals(league)) == 1
    assert await _moment(league) == before
    assert await league.rows(
        "SELECT * FROM audit_entries WHERE change_type = 'round.scheduled_at'"
    ) == []
    assert _success_lines(league) == []
    assert league.unarmed.count(R3) == 1
    assert league.armed == [("results", [R3]), ("attendance", [R3])]
    assert await stopped_job(league.db_path) is None
    assert await _status(league, round_id(AM, 4)) == "CANCELLED"
    am_4 = [row for row in await cancellation_changes(league)
            if json.loads(row["payload"]).get("round_id") == round_id(AM, 4)]
    assert [row["state"] for row in am_4] == ["DONE"]


@pytest.mark.parametrize("stopped", ["apply", "unarm"])
async def test_an_amendment_stopped_after_its_judgement_and_retried_once_the_deadline_passed_is_refused_by_the_save(
    tmp_path, reposts, stopped,
):
    """Attendance on, its check-in deadline two hours before the round. Pro's round 3 is moved to
    two hours and ten minutes out and confirmed; the amendment is judged allowed, and stops at its
    save (the renumbering finds the database locked) or at the removal of its timed work. Am's
    round 4 is cancelled behind it. Eleven minutes on, while the reply can still be updated, the
    check-in deadline has passed; the fault is mended and Retry is pressed. The save refuses in
    today's Confirm words, nothing of the amendment written, one refusal line, the round armed
    again as it stood, and Am's round 4 is cancelled."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    before = await _moment(league)
    press = await _amended(league, scheduled_at=_at(league, hours=2, minutes=10))
    if stopped == "apply":
        with _everywhere("renumber_rounds_on",
                         AsyncMock(side_effect=RuntimeError("database is locked"))):
            await run_queue(league.bot)
            assert await _stopped_at(league) == "apply"
    else:
        _unarming_fails(league)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "unarm"
    behind = await cancel_round(league, "Am", 4)
    assert not league.errors, league.errors

    league.clock.advance(minutes=11)
    if stopped == "unarm":
        _unarming_mended(league)
    await retry_job(league.bot)

    refused = (
        NO_LONGER
        + "The check-in deadline for that moment has already passed, so the round would have no "
        "check-in at all. Move it further out, or shorten the deadline."
        + NOTHING_CHANGED
    )
    assert _outcome(press) == refused
    assert (await _job(league, "apply"))["result"]["refused"] == refused
    assert await _moment(league) == before
    assert await league.rows(
        "SELECT * FROM audit_entries WHERE change_type = 'round.scheduled_at'"
    ) == []
    assert _success_lines(league) == []
    assert len(_amend_refusals(league)) == 1
    assert league.unarmed.count(R3) == 1
    assert league.armed == [("results", [R3]), ("attendance", [R3])]
    assert await stopped_job(league.db_path) is None
    assert behind.followup.send.return_value.edit.await_count >= 1
    am_4 = [row for row in await cancellation_changes(league)
            if json.loads(row["payload"]).get("round_id") == round_id(AM, 4)]
    assert [row["state"] for row in am_4] == ["DONE"]
    assert reposts.posted == []


async def test_a_moment_taken_by_another_round_while_the_amendment_stood_stopped_is_refused_by_the_save(
    tmp_path,
):
    """Pro's round 3 is moved to 60 days out and confirmed; the amendment is judged allowed and
    stops at the removal of its timed work. While it stands stopped, Pro's round 4 is moved to
    that same moment. The fault is mended and Retry is pressed: the save refuses, naming round 4,
    nothing of the amendment written, one refusal line, and the round armed again as it stood."""
    league = await ongoing_league(tmp_path)
    before = await _moment(league)
    asked = _when(league, days=60)
    press = await _amended(league, scheduled_at=_at(league, days=60))
    _unarming_fails(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == "unarm"

    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?", asked.isoformat(), R4)
    _unarming_mended(league)
    await retry_job(league.bot)

    refused = NO_LONGER + _held(4, asked) + NOTHING_CHANGED
    assert _outcome(press) == refused
    assert (await _job(league, "apply"))["result"]["refused"] == refused
    assert await _moment(league) == before
    assert await league.rows(
        "SELECT * FROM audit_entries WHERE change_type = 'round.scheduled_at'"
    ) == []
    assert _success_lines(league) == []
    assert len(_amend_refusals(league)) == 1
    assert league.unarmed.count(R3) == 1
    assert league.armed == [("results", [R3])]
    assert await stopped_job(league.db_path) is None


async def test_a_round_moved_onto_a_cancelled_round_s_moment_is_amended_and_numbered_after_it(
    tmp_path,
):
    """Pro's round 4 is cancelled, 120 days out. Round 3 is moved to that same moment and
    confirmed: a cancelled round holds no moment, so the amendment is carried out, and the
    cancelled round, numbered first at the moment they share, becomes round 3 and the moved
    round becomes round 4."""
    league = await ongoing_league(tmp_path)
    cancelled_at = _when(league, days=120)
    await league.write(
        "UPDATE rounds SET scheduled_at = ?, status = 'CANCELLED' WHERE id = ?",
        cancelled_at.isoformat(), R4,
    )
    press = await _amended(league, scheduled_at=_at(league, days=120))
    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert _outcome(press).startswith(AMENDED)
    assert await _moment(league) == await _moment(league, R4) == cancelled_at
    assert (await _numbers(league))[R4] == 3
    assert (await _numbers(league))[R3] == 4


async def test_a_round_gone_when_the_amendment_runs_is_refused(tmp_path):
    """Pro's round 4 is moved a day later and confirmed while the queue is stopped; the round is
    deleted while the amendment waits. Once the queue goes on, the amendment is refused with
    today's words, and nothing is unarmed."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _stopped_blocker(league)
    press = await _amended(league, 4, scheduled_at=_at(league, days=121))
    await league.write("DELETE FROM rounds WHERE id = ?", R4)

    await _clear_blocker(league)

    assert _outcome(press) == "⛔ That round no longer exists. **Nothing has been changed.**"
    assert (await _change(league))["state"] == "REFUSED"
    assert R4 not in league.unarmed
    assert len(_amend_refusals(league)) == 1


# ── What it does ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("weather, attendance", [
    pytest.param(True, True),
    pytest.param(True, False),
    pytest.param(False, True),
    pytest.param(False, False),
], ids=["weather and attendance on", "weather on", "attendance on", "both off"])
async def test_the_jobs_run_in_today_s_order(tmp_path, phases, reposts, weather, attendance):
    """Round 3's call stands, and its phase 2 forecast (message 8002) was posted though phase 1
    never ran. The round is brought forward to three days out: phase 1 is now due and was never
    drawn, phase 2 is ahead again and withdrawn, and the call's window has passed, so the call is
    posted again. The jobs run in today's order, phase 1 drawn and its forecast posted by jobs of
    the amendment's own after its `rerun_phase`, and the invalidation notice the amendment posted
    deleted last of weather's, its updated forecast being up; a module off drops its own (the
    withdrawn forecast's deletion runs whatever weather's state). Whatever the modules, the round
    list is read after them, then Pro's calendar is posted again and the old one deleted, the last
    jobs of all."""
    league = await ongoing_league(tmp_path, weather=weather, attendance=attendance,
                                  horizons=HORIZONS)
    await _no_last_notice(league)
    await league.write("UPDATE rounds SET track_name = 'Silverstone Circuit' WHERE id = ?", R3)
    await posted_forecast(league, R3, 2, 8002)
    await _amended(league, scheduled_at=_at(league, days=3))

    await run_queue(league.bot)

    expected = ["judge", "unarm", "apply", "arm"]
    if attendance:
        expected += ["take_down_call", "post_call"]
    expected += ["delete_forecast"]
    if weather:
        expected += ["notify_invalidation", "rerun_phase", "draw_forecast", "post_forecast",
                     "delete_forecast"]
    expected += ["close", "post_calendar", "delete_replaced"]
    assert await _ran(league) == expected
    assert league.armed == [("weather" if weather else "results", [R3])] + (
        [("attendance", [R3])] if attendance else []
    )
    assert phases.ran == ([(1, R3)] if weather else [])
    assert reposts.posted == ([(R3, PRO)] if attendance else [])
    assert 8002 not in league.channel(PRO_CH.forecast).messages


@pytest.mark.parametrize("stopped", ["judge", pytest.param("unarm")])
async def test_a_discarded_judgement_or_removal_amends_nothing_and_leaves_the_timed_work(
    tmp_path, stopped, monkeypatch,
):
    """The amendment stops at its judgement (its windows cannot be read) or at the removal of
    the timed work, and a league admin discards it: nothing is amended, the round keeps its timed
    work, nothing is armed and no success line is written."""
    league = await ongoing_league(tmp_path)
    before = await _moment(league)
    press = await _amended(league, scheduled_at=_at(league, days=91))
    if stopped == "judge":
        _judging_fails(monkeypatch)
    else:
        _unarming_fails(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == stopped

    await discard_job(league.bot)

    assert _outcome(press) == NOTHING_AMENDED
    assert await _moment(league) == before
    assert league.unarmed == []
    assert league.armed == []
    assert _success_lines(league) == []


async def test_a_discarded_save_amends_nothing_and_arms_the_round_again_as_it_was(tmp_path):
    """The save fails and a league admin discards it: the round stands as it was, its numbers
    unchanged, and its timed work is armed again against its old moment. Nothing it shows having
    changed, Pro's calendar, standing, is not posted again."""
    league = await ongoing_league(tmp_path)
    before = await _moment(league)
    press = await _amended(league, scheduled_at=_at(league, days=150))

    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        await discard_job(league.bot)

    assert _outcome(press) == SAVE_DISCARDED
    assert await _moment(league) == before
    assert await _numbers(league) == {round_id(PRO, n): n for n in (1, 2, 3, 4)}
    assert league.unarmed == [R3]
    assert league.armed == [("results", [R3])]
    assert _success_lines(league) == []
    assert _calendar_events(league) == []


async def test_a_module_s_part_of_the_save_runs_on_its_connection_before_the_renumbering(
    tmp_path, reposts,
):
    """Weather and attendance on; round 3's call stands and its phase 2 forecast (message 8002)
    was posted. A further module signs up, after weather and attendance, to a round amended, to
    the round armed again and to the steps an amendment plans, and the queue is restarted so that
    its step is known. Pro's round 3 is moved 150 days out, past round 4.

    The module's part of the save is called once, with the save's own connection and round 3: on
    that connection core's audit of the move, its new moment as JSON, and round 3's new moment
    are written already, while
    another connection still reads the old moment, since the save has not committed; and round 3
    still bears number 3, the division not yet renumbered. What it hands back is kept with the
    save, not in memory: the queue is restarted once the save is made, and the module's part of
    the round armed again still finds it among what it is handed, and plans its own step from it,
    answering the round armed again with that step and no timed work of its own.
    The steps run in order: attendance's take-down of the call, weather's deletion of the
    withdrawn forecast and its notice, then the further module's step, carrying what the save
    handed back, then the reply's round list, then Pro's calendar posted again and the old one
    deleted. Once the queue has run, round 3 is round 4."""
    from collections.abc import Mapping

    from leaguebot.framework.db.database import get_connection
    from leaguebot.core.models.amendment import RoundArming
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult
    from leaguebot.framework.services.queue.change_types import Step
    from tests.support.change_queue import restart_queue

    further = "a_further_module_s_post"
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 2, 8002)
    [old] = await league.rows("SELECT scheduled_at FROM rounds WHERE id = ?", R3)
    seen: list[tuple[Any, ...]] = []
    carried: list[Any] = []

    async def _part(db: Any, rid: int, *_rest: Any, **_kwargs: Any) -> dict[str, Any]:
        cursor = await db.execute("SELECT round_number, scheduled_at FROM rounds WHERE id = ?",
                                  (rid,))
        number, moment = await cursor.fetchone()
        cursor = await db.execute(
            "SELECT COUNT(*) FROM audit_entries WHERE change_type = 'round.scheduled_at' "
            "AND new_value = ?", (json.dumps(moment),),
        )
        [audited] = await cursor.fetchone()
        async with get_connection(league.db_path) as other:
            cursor = await other.execute("SELECT scheduled_at FROM rounds WHERE id = ?", (rid,))
            [outside] = await cursor.fetchone()
        seen.append((rid, number, moment != old["scheduled_at"], audited,
                     outside == old["scheduled_at"]))
        return {further: [rid, number]}

    async def _posts(*args: Any, **kwargs: Any) -> RoundArming:
        [kept] = [each[further] for each in (*args, *kwargs.values())
                  if isinstance(each, Mapping) and further in each]
        return RoundArming(steps=(PlannedStep(further, {"from_the_save": kept}),))

    async def _post(ctx: Any) -> StepResult:
        carried.append(ctx.step_payload["from_the_save"])
        return StepResult()

    league.bot.round_amended.subscribe(_part)
    league.bot.round_armed.subscribe(_posts)
    league.bot.amendment_steps.subscribe(
        lambda: {further: Step(further, StepKind.ACT, _post)}
    )
    await restart_queue(league.bot)
    await _amended(league, scheduled_at=_at(league, days=150))
    await _run_through(league, "apply")
    await restart_queue(league.bot)
    await run_queue(league.bot)

    assert seen == [(R3, 3, True, 1, True)]
    assert await _ran(league) == [
        "judge", "unarm", "apply", "arm", "take_down_call", "delete_forecast",
        "notify_invalidation", further, "close", "post_calendar", "delete_replaced",
    ]
    assert carried == [[R3, 3]]
    assert (await _numbers(league))[R3] == 4


async def test_a_discarded_amendment_is_named_by_the_number_the_round_bears_when_the_reply_is_made(
    tmp_path, monkeypatch,
):
    """Attendance on; Pro's round 2 is still to be run, 60 days out. While the queue is stopped,
    amendment A moves round 2 after round 4 and amendment B changes round 3's track, pressed as
    round 3. The queue goes on: A renumbers the division, so B's round is now round 2. B's save
    stops and a league admin discards it: the reply names round 2, never round 3."""
    from leaguebot.weather.services import phase_withdrawal

    real = phase_withdrawal.withdraw_phases_on
    failing = {"on": False}

    async def _withdraw(db: Any, rid: int, numbers: Any) -> None:
        if failing["on"] and rid == R3:
            raise RuntimeError("database is locked")
        await real(db, rid, numbers)

    # Before the league is built, so that the builder's hooks bind it.
    monkeypatch.setattr(phase_withdrawal, "withdraw_phases_on", _withdraw)
    league = await ongoing_league(tmp_path, attendance=True)
    r2 = round_id(PRO, 2)
    await league.write(
        "UPDATE rounds SET status = 'NOT_RUN', scheduled_at = ? WHERE id = ?",
        (league.clock.now + timedelta(days=60)).astimezone(timezone.utc).isoformat(), r2,
    )
    await _stopped_blocker(league)
    await _amended(league, 2, scheduled_at=_at(league, days=150))
    press = await _amended(league, 3, track="Hungaroring")
    assert len(await amendment_changes(league)) == 2

    failing["on"] = True
    await _clear_blocker(league)
    assert await _stopped_at(league) == "apply"
    assert (await _numbers(league))[R3] == 2
    await discard_job(league.bot)

    assert _outcome(press) == (
        "Nothing was amended: round 2 in **Pro** stands as it was, its timed work armed again. "
        "Run `/round amend` again."
    )
    assert "round 3" not in _outcome(press)


async def test_the_arming_cannot_be_discarded_and_once_retried_arms_the_round(tmp_path):
    """The arming fails and stops the queue. A league admin's Discard on it is refused,
    privately and with one line in the log channel; the queue stays stopped at the arming, and
    nothing is discarded. Once the scheduler is mended, Retry arms round 3 against its new moment
    and the reply names nothing left undone."""
    league = await ongoing_league(tmp_path)
    press = await _amended(league, scheduled_at=_at(league, days=91))
    league.arming_fails = RuntimeError("job store unavailable")
    await run_queue(league.bot)
    assert await _stopped_at(league) == "arm"

    discarding = await discard_job(league.bot)

    assert CANNOT_DISCARD in _said_to(discarding)
    assert len([line for line in _log_lines(league)
                if line.startswith("⛔") and "can't be discarded" in line]) == 1
    assert await _stopped_at(league) == "arm"
    assert await league.rows(
        "SELECT * FROM audit_entries WHERE change_type = 'CHANGE_JOB_DISCARDED'"
    ) == []

    league.arming_fails = None
    await retry_job(league.bot)

    assert league.armed == [("results", [R3])]
    assert await _moment(league) == _when(league, days=91)
    assert await stopped_job(league.db_path) is None
    assert _outcome(press).startswith(AMENDED)
    assert NOT_DONE not in _outcome(press)


async def test_a_discarded_call_repost_names_the_command_that_posts_it(tmp_path, reposts):
    """Attendance on; round 3 is brought forward inside its call's window, so its call is taken
    down and posted again. The repost fails on a fault of the bot's own and a league admin
    discards it: the reply names the call and the command that posts it."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    reposts.refuse_sends(RuntimeError("embed could not be built"))
    press = await _amended(league, scheduled_at=_at(league, days=3))
    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_call"

    await discard_job(league.bot)

    outcome = _outcome(press)
    assert outcome.startswith(AMENDED) and NOT_DONE in outcome
    assert ("**Pro** — check-in call: the call could not be posted again, and a league admin "
            "discarded it; post it with `/attendance post-check-in`") in outcome


async def test_a_discarded_phase_run_says_it_is_drawn_when_the_bot_next_starts(tmp_path, phases):
    """Weather on; round 3 is brought forward to three days out, so its phase 1, never drawn,
    is due at once. Drawing it fails on a fault of the bot's own and a league admin discards it:
    the reply says it is drawn when the bot next starts."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    phases.failing[1] = RuntimeError("forecast could not be drawn")
    press = await _amended(league, scheduled_at=_at(league, days=3))
    await run_queue(league.bot)
    assert await _stopped_at(league) == "draw_forecast"

    await discard_job(league.bot)

    outcome = _outcome(press)
    assert outcome.startswith(AMENDED) and NOT_DONE in outcome
    assert ("**Pro** — Phase 1 forecast: not drawn, and a league admin discarded it; it is drawn "
            "when the bot next starts, while the round is still to be run") in outcome


async def test_a_module_turned_off_before_its_job_drops_it(tmp_path):
    """Weather on; round 3's posted phase 1 forecast is withdrawn by moving the round. Weather is
    turned off once the round is armed again: the forecast is still deleted, but the notice that
    the forecasts no longer stand is dropped, and nothing is posted in the forecast channel."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await posted_forecast(league, R3, 1, 8001)
    press = await _amended(league, scheduled_at=_at(league, days=91))
    await _run_through(league, "arm")
    await league.switch("weather", False)

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert (await _job(league, "notify_invalidation"))["result"] == {"dropped": True}
    assert 8001 not in league.channel(PRO_CH.forecast).messages
    assert league.texts(PRO_CH.forecast) == []
    assert NOT_DONE not in _outcome(press)


async def test_a_cancellation_queued_behind_an_amendment_runs_after_its_renumbering(tmp_path):
    """Attendance on; round 4's check-in call stands as well as round 3's; the queue is stopped.
    Pro's round 3 is moved past round 4 and confirmed, then Pro's round 4 is cancelled, each ask
    blind to the other as two asks in the same instant are. Once the queue goes on, the amendment
    renumbers the division first, so the cancellation names the round it cancels by its new
    number, 3, in its check-in notice (posted at once, its call standing, and mentioning nobody),
    its line and its reply."""
    league = await ongoing_league(tmp_path, attendance=True)
    await league.write(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at) VALUES (?, ?, '7101', ?, ?)",
        R4, PRO, str(PRO_CH.checkin), league.clock.now.isoformat(),
    )
    league.channel(PRO_CH.checkin).seed(7101, "Round 4 check-in")
    await _stopped_blocker(league)
    await _amended(league, scheduled_at=_at(league, days=150))
    with _blind_to_the_queue():
        cancelling = await cancel_round(league, "Pro", 4)
    assert not league.errors, league.errors
    assert len(await amendment_changes(league)) == 1
    assert len([row for row in await cancellation_changes(league)
                if json.loads(row["payload"]).get("round_id") == R4]) == 1

    await _clear_blocker(league)

    assert await _status(league, R4) == "CANCELLED"
    assert await _status(league) == "NOT_RUN"
    assert await _numbers(league) == {round_id(PRO, 1): 1, round_id(PRO, 2): 2, R4: 3, R3: 4}
    assert _outcome(cancelling) == (
        "✅ Round **3** in **Pro** cancelled."
    )
    notices = [text for text in league.texts(PRO_CH.checkin) if "Cancelled" in text]
    assert len(notices) == 1 and notices[0].startswith("📢 **Round 3 Cancelled: Pro**")
    [line] = [line for line in league.bot.log_channel.sent
              if "| /round cancel | Success" in line and "division: Pro" in line]
    assert "\n  round: 3" in line and "round: 4" not in line


@pytest.mark.parametrize("case", [
    pytest.param("cancelled", id="cancelled while the arming stood stopped"),
    pytest.param("results", id="results entered while the removal stood stopped"),
    pytest.param("control", id="still to be run"),
])
async def test_the_arming_is_not_due_once_the_round_can_no_longer_be_cancelled(tmp_path, case):
    """(cancelled) The arming stops; meanwhile `/season cancel`, off the queue, records round 3
    cancelled; on Retry the arming is dropped as no longer due, one line says the stopped job no
    longer stops the queue, nothing is armed and the queue goes on. (results) The removal of the
    timed work stops; meanwhile round 3's results are entered; on Retry the save refuses in
    today's Confirm words, the arming is dropped and nothing is armed. (control) The removal stops
    and the round is still to be run: on Retry the arming runs."""
    league = await ongoing_league(tmp_path)
    press = await _amended(league, scheduled_at=_at(league, days=91))
    if case == "cancelled":
        league.arming_fails = RuntimeError("job store unavailable")
        await run_queue(league.bot)
        assert await _stopped_at(league) == "arm"
        await _set_status(league, "CANCELLED")
        league.arming_fails = None
    else:
        _unarming_fails(league)
        await run_queue(league.bot)
        assert await _stopped_at(league) == "unarm"
        if case == "results":
            await _set_status(league, "AWAITING_REPORT_VERDICTS")
        _unarming_mended(league)

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    if case == "control":
        assert league.armed == [("results", [R3])]
        assert (await _change(league))["state"] == "DONE"
        return
    assert league.armed == []
    arming = await _job(league, "arm")
    assert arming["result"] == {"dropped": True}
    if case == "cancelled":
        cleared = [line.split("\n")[0] for line in _log_lines(league)
                   if "no longer stops the queue" in line]
        assert len(cleared) == 1, cleared
        assert cleared[0].startswith(f"ℹ️ Job #{arming['id']} (")
        assert cleared[0].endswith(
            ") no longer stops the queue: it is no longer due, so it was dropped. The queue runs "
            "on."
        )
    if case == "results":
        outcome = _outcome(press)
        assert outcome.startswith(NO_LONGER) and "**Nothing has been changed.**" in outcome
        assert await _moment(league) != _when(league, days=91)


@pytest.mark.parametrize("weather", [
    pytest.param(True, id="weather on"),
    pytest.param(False, id="weather off"),
])
async def test_a_mystery_round_moved_inside_its_first_horizon_is_armed_its_results_and_clean_up(
    tmp_path, weather,
):
    """Horizons 5 days, 2 days, 2 hours; Pro's round 3 is a mystery round 90 days out, its notice
    not given. It is brought forward to three days out, inside its first horizon, so its forecasts
    are not armed again. Its results submission is armed all the same, so that the round still
    opens its submission and can finish. With weather on, its mystery round notice is posted at
    once in Pro's forecast channel, once, notifying nobody, and recorded; its forecast clean-up is
    armed too, and no phase, for the clean-up a day after the race takes the notice down. With
    weather off, nothing is posted and no clean-up is armed."""
    league = await ongoing_league(tmp_path, weather=weather, horizons=HORIZONS)
    await league.write("UPDATE rounds SET format = 'MYSTERY' WHERE id = ?", R3)
    await _amended(league, scheduled_at=_at(league, days=3))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert ("results", [R3]) in league.armed
    assert ("weather", [R3]) not in league.armed
    leads = [lead for each in leads_armed(league.bot.round_jobs) if each["rnd"].id == R3
             for lead in each["leads"]]
    assert not any(lead.kind.startswith("weather_p") for lead in leads)
    cleanups = [lead for lead in leads if lead.kind == "cleanup"]
    if weather:
        assert cleanups and all(lead.clean_up for lead in cleanups)
        assert league.texts(PRO_CH.forecast) == [mystery_notice_message()]
        [(kind, notice)] = _forecast_events(league)
        assert kind == "send"
        assert await _forecasts(league) == {0: notice}
        [sent] = league.channel(PRO_CH.forecast).send.await_args_list
        assert notified(sent.kwargs.get("allowed_mentions")) == NOBODY
    else:
        assert cleanups == []
        assert _forecast_events(league) == []


async def test_a_mystery_round_whose_save_is_discarded_is_armed_again_with_its_mystery_notice(
    tmp_path,
):
    """Weather on, horizons 5 days, 2 days, 2 hours; Pro's round 3 is a mystery round 90 days
    out, its first horizon days ahead. It is brought forward to three days out, inside that
    horizon; the save stops and a league admin discards it. The round stands at its old moment,
    its first horizon still ahead, so it is armed again with its forecasts (its mystery notice
    among them) and its results submission, not its results submission alone, and the reply says
    its timed work was armed again."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await league.write("UPDATE rounds SET format = 'MYSTERY' WHERE id = ?", R3)
    before = await _moment(league)
    press = await _amended(league, scheduled_at=_at(league, days=3))

    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        await discard_job(league.bot)

    assert _outcome(press) == SAVE_DISCARDED
    assert await _moment(league) == before
    assert league.unarmed == [R3]
    assert league.armed == [("weather", [R3])]


# ── What fell due while the amendment stood stopped (owner, 2026-10-09) ────────────────


async def _place_r3(league: Any, **delta: float) -> None:
    """Pro's round 3 stands *delta* from "now", stored in UTC with its offset as production
    stores it."""
    await league.write(
        "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
        (league.clock.now + timedelta(**delta)).astimezone(timezone.utc).isoformat(), R3,
    )


async def test_a_phase_that_fell_due_while_the_save_stood_stopped_is_drawn_at_once(
    tmp_path, phases,
):
    """Weather on, horizons 5 days, 2 days, 2 hours. Pro's round 3 is two days and thirty minutes
    out, its Phase 1 drawn and its Phase 2 thirty minutes ahead. It is moved later, to two days
    and two hours out: Phase 2's new horizon, two hours ahead, is still to come when the amendment
    is judged. The save stops; two hours and ten minutes on, past Phase 2's new horizon, it is
    retried. Phase 2 is drawn at once, by a job of the amendment's, rather than left to a schedule
    whose moment has passed."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS,
                                  phases_done={R3: (1,)})
    await _place_r3(league, days=2, minutes=30)
    moved = _when(league, days=2, hours=2)
    await _amended(league, scheduled_at=_at(league, days=2, hours=2))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"

    league.clock.advance(hours=2, minutes=10)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    assert await _moment(league) == moved
    assert [json.loads(job["payload"]) for job in await _jobs(league)
            if job["name"] == "rerun_phase"] == [{"phase": 2}]
    assert phases.ran == [(2, R3)]


@pytest.mark.parametrize("stopped", [
    pytest.param("apply", id="the save stopped"),
    pytest.param("take_down_call", id="the take-down stopped after the arming"),
])
async def test_a_call_that_fell_due_while_the_amendment_stood_stopped_is_posted_again(
    tmp_path, reposts, stopped,
):
    """Attendance on, its call five days before the round and its deadline two hours before.
    Pro's round 3, its call standing (messages 7001 to 7003), is brought forward to five days and
    one hour out: the call's new moment, an hour ahead, is still to come when the amendment is
    judged, so the old call is to come down and the new one to wait for its moment. (the save
    stopped) The save stops; (the take-down stopped after the arming) the round is armed with its
    new call, and Discord refuses to delete the last notice (7002), stopping the take-down. An
    hour and ten minutes on, past the call's new moment and with its deadline still ahead, the
    fault is mended and Retry is pressed: the old call comes down and the call is posted again,
    so that one stands."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _amended(league, scheduled_at=_at(league, days=5, hours=1))
    if stopped == "apply":
        with _renumbering_fails():
            await run_queue(league.bot)
            assert await _stopped_at(league) == "apply"
    else:
        league.undeletable.add(CALL_MESSAGES[1])
        await run_queue(league.bot)
        assert await _stopped_at(league) == "take_down_call"
        assert ("attendance", [R3]) in league.armed
        league.undeletable.clear()

    league.clock.advance(hours=1, minutes=10)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    checkin = league.channel(PRO_CH.checkin)
    assert all(mid not in checkin.messages for mid in CALL_MESSAGES)
    assert reposts.posted == [(R3, PRO)]


@pytest.mark.parametrize("test_mode", [
    pytest.param(False, id="outside test mode"),
    pytest.param(True, id="under test mode too"),
])
async def test_a_call_that_fell_due_while_the_save_stood_stopped_is_posted_once_it_is_discarded(
    tmp_path, reposts, test_mode,
):
    """Attendance on, its call five days before the round. Pro's round 3 is five days and thirty
    minutes out, and no call stands for it yet: its call is thirty minutes ahead. It is moved a
    day later; the save stops, and forty minutes on, past the call's moment and with its deadline
    still ahead, a league admin discards it. The round stands at its old moment, its call due and
    none standing: the call is posted.

    Under test mode too: the amendment posts it all the same, unlike the start-up recovery,
    which leaves a test season's calls to `/test-mode advance` (owner, 2026-10-09: "Post it
    anyway")."""
    league = await ongoing_league(tmp_path, attendance=True)
    if test_mode:
        await league.set_test_mode(True)
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)
    await _place_r3(league, days=5, minutes=30)
    before = await _moment(league)
    await _amended(league, scheduled_at=_at(league, days=6, minutes=30))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(minutes=40)
        await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _moment(league) == before
    assert reposts.posted == [(R3, PRO)]


@pytest.mark.parametrize("ending", ["discarded", "refused"])
async def test_a_round_whose_moment_passed_while_its_save_stood_stopped_opens_its_results_submission(
    tmp_path, ending,
):
    """Pro's round 3 is two hours and five minutes out (a round at 20:00, amended at 17:55). It
    is moved thirty minutes later, and the save stops. (discarded) Ten minutes past its old
    moment a league admin discards the save; (refused) ten minutes past its new moment the save
    is retried and refuses it, that moment having passed. Either way the round stands at its old
    moment, now gone by, and still to be run: its results submission is run at once, rather than
    left to a job armed for a moment already past."""
    league = await ongoing_league(tmp_path)
    await _place_r3(league, hours=2, minutes=5)
    before = await _moment(league)
    await _amended(league, scheduled_at=_at(league, hours=2, minutes=35))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        if ending == "discarded":
            league.clock.advance(hours=2, minutes=15)
            await discard_job(league.bot)
    if ending == "refused":
        league.clock.advance(hours=2, minutes=45)
        await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _moment(league) == before
    assert await _status(league) == "NOT_RUN"
    assert run_at_once(league.bot.round_jobs) == [(R3, "results")]


async def test_a_check_in_deadline_that_passed_while_the_save_stood_stopped_is_run_once_it_is_discarded(
    tmp_path, reposts,
):
    """Attendance on, its deadline two hours before the round. Pro's round 3 is two hours and
    five minutes out, its call standing (7001) and its reserves not yet distributed. It is moved
    a day later; the save stops, and ten minutes on, past the old deadline, a league admin
    discards it. The round stands at its old moment, its deadline gone by with its call
    standing: the deadline is run at once, as a restart runs it — the call's buttons taken off
    and one notice of the placements posted in Pro's check-in channel and recorded — and no
    call is posted."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _deadline_not_yet_run(league)
    before = await _place_and_discard_past_the_deadline(league)

    assert await stopped_job(league.db_path) is None
    assert await _moment(league) == before
    assert ("edit", PRO_CH.checkin, CALL_MESSAGES[0]) in league.events
    [announced] = _sent_in_check_in(league)
    assert await _distribution_recorded(league) == json.dumps([announced])
    assert reposts.posted == []


async def _deadline_not_yet_run(league: Any, *, reserves: bool = True) -> None:
    """Round 3's reserves not yet distributed: the Reserve team holds a role, unless *reserves* is
    False, the league then running without reserves, and no announcement is recorded."""
    if reserves:
        await reserve_team_has_a_role(league.db_path)
    await league.write(
        "UPDATE rsvp_embed_messages SET distribution_msg_ids = NULL WHERE round_id = ?", R3
    )


async def _place_and_discard_past_the_deadline(league: Any) -> datetime:
    """Pro's round 3 two hours and five minutes out is moved a day later; the save stops, and ten
    minutes on, past the old deadline, a league admin discards it. The round's moment before."""
    await _place_r3(league, hours=2, minutes=5)
    before = await _moment(league)
    await _amended(league, scheduled_at=_at(league, days=1, hours=2))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(minutes=10)
        await discard_job(league.bot)
    return before


def _sent_in_check_in(league: Any) -> list[int]:
    return [mid for kind, cid, mid in league.events if kind == "send" and cid == PRO_CH.checkin]


async def _distribution_recorded(league: Any) -> Any:
    [row] = await league.rows(
        "SELECT distribution_msg_ids FROM rsvp_embed_messages WHERE round_id = ?", R3)
    return row["distribution_msg_ids"]


async def test_an_amendment_s_late_reserve_placement_cannot_be_discarded(tmp_path, reposts):
    """Attendance on. Pro's round 3 is two hours and five minutes out, its call standing (7001)
    and its reserves not yet distributed. It is moved a day later; the save stops, and ten
    minutes on, past the old deadline, a league admin discards it, so the round is armed again
    as it stood and its deadline, gone by, is run at once. The save of that job, which places the
    reserves, fails and stops the queue at `distribute`. A league admin's Discard on it is
    refused, saying the reserves of round 3 in Pro would never be placed; the queue stays stopped
    there and nothing is announced. Once the fault is lifted, a Retry places them, takes the
    call's buttons off and posts one notice of the placements, recorded."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _deadline_not_yet_run(league)
    await refuse_the_job(league.db_path, "season.round.amend", "distribute", True)
    await _place_and_discard_past_the_deadline(league)
    assert await _stopped_at(league) == "distribute"

    discarding = await discard_job(league.bot)

    assert (
        "⛔ This job can't be discarded: without it the reserves of round 3 in **Pro** would "
        "never be placed. Fix what stopped it and press **Retry**."
    ) in _said_to(discarding)
    assert await _stopped_at(league) == "distribute"
    assert _sent_in_check_in(league) == []

    await refuse_the_job(league.db_path, "season.round.amend", "distribute", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("edit", PRO_CH.checkin, CALL_MESSAGES[0]) in league.events
    [announced] = _sent_in_check_in(league)
    assert await _distribution_recorded(league) == json.dumps([announced])


async def test_an_amendment_s_deadline_whose_announcement_is_refused_stops_the_queue(
    tmp_path, reposts,
):
    """As the deadline run once its save is discarded (Pro's round 3, its old deadline passed),
    Discord refusing every post in Pro's check-in channel: the announcement of the placements is
    not posted, so the queue stops with nothing recorded, rather than the refusal being logged
    on the host alone."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _deadline_not_yet_run(league)
    reposts.refuse_sends(http_error(discord.Forbidden, status=403, text="Missing Permissions"))

    await _place_and_discard_past_the_deadline(league)

    assert await stopped_job(league.db_path) is not None
    assert await _distribution_recorded(league) is None


async def test_an_amendment_s_deadline_whose_lock_is_refused_stops_the_queue(tmp_path, reposts):
    """As the deadline run once its save is discarded (Pro's round 3, its old deadline passed),
    Discord refusing the edit that takes the call's buttons off (7001): the queue stops there,
    nothing yet announced."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _deadline_not_yet_run(league)
    league.channel(PRO_CH.checkin).messages[CALL_MESSAGES[0]].edit = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions"))

    await _place_and_discard_past_the_deadline(league)

    assert await stopped_job(league.db_path) is not None
    assert _sent_in_check_in(league) == []


#: The amendment's jobs of weather and attendance: how each is reached, the job, and the name the
#: log channel's notice gives it when it stops the queue, the round named by the number it bears
#: once renumbered where the amendment renumbers it.
_NAMED_JOBS = [
    pytest.param("moved past round 4", "take_down_call",
                 "taking down the check-in call of round 4 in **Pro**", id="take_down_call"),
    pytest.param("moved past round 4", "delete_forecast",
                 "deleting a withdrawn forecast of round 4 in **Pro**",
                 id="delete_forecast withdrawn"),
    pytest.param("phase 1's forecast superseded at once", "delete_forecast",
                 "deleting the superseded Phase 1 forecast of round 3 in **Pro**",
                 id="delete_forecast superseded"),
    pytest.param("moved past round 4", "notify_invalidation",
                 "telling **Pro** its forecasts no longer stand", id="notify_invalidation"),
    pytest.param("round 4 brought before round 3", "post_call",
                 "posting the check-in call of round 3 in **Pro** again", id="post_call"),
    pytest.param("its deadline passed while the save stood stopped", "distribute",
                 "placing the reserves of round 3 in **Pro**", id="distribute"),
    pytest.param("its deadline passed so, in a league without reserves", "distribute",
                 "closing the check-in of round 3 in **Pro**", id="distribute without reserves"),
    pytest.param("its call gone before its deadline was run", "close_without_call",
                 "closing the check-in of round 3 in **Pro**, which has no call",
                 id="close_without_call"),
    pytest.param("its deadline passed while the save stood stopped", "announce",
                 "posting the reserve announcement of round 3 in **Pro**", id="announce"),
    pytest.param("the day after it passed while the save stood stopped", "clean_up_check_in",
                 "finding what is left of the check-in of round 3 in **Pro**",
                 id="clean_up_check_in"),
    pytest.param("a mystery round's notice owed at once", "rerun_phase",
                 "recording the mystery round notice of round 3 in **Pro**",
                 id="rerun_phase of a mystery round notice"),
    pytest.param("a mystery round's notice owed at once", "draw_forecast",
                 "recording the mystery round notice of round 3 in **Pro**",
                 id="draw_forecast of a mystery round notice"),
]


@pytest.mark.parametrize("scenario, job, name", _NAMED_JOBS)
async def test_a_module_s_job_of_the_amendment_is_named_as_today_when_it_stops_the_queue(
    tmp_path, reposts, scenario, job, name,
):
    """Attendance on, and weather too where a forecast is withdrawn; the save of one job of the
    amendment fails, so the queue stops at it. Moved past round 4: round 3's call stands and its
    phase 2 forecast (message 8002) was posted, and the round is moved 150 days out, so it is
    round 4 by the time its call is taken down, the withdrawn forecast deleted and the division
    told. Round 4 brought before round 3: round 4, with no call, is moved to three days out, so it
    is round 3 when its call is posted. Phase 1's forecast superseded at once: weather alone on,
    round 3, nothing drawn, is brought forward to one day out, so phases 1 and 2 are drawn at once
    and phase 1's forecast is deleted as phase 2's supersedes it. Its deadline passed while the
    save stood stopped: round 3, two hours and five minutes out, is moved a day later, the save
    stops, and ten minutes on, past the old deadline, a league admin discards it, so the deadline
    is run; or the same in a league without reserves, the Reserve team having no role, where the
    job closes the check-in. Its call gone before its deadline was run: as the last, but the round's call record is
    deleted once the round is armed again, so its check-in is closed as having no call. The day
    after it passed while the save stood stopped: weather on too, round 3, thirty minutes out, its
    phase 3 forecast (message 8003) posted, is moved a day later, the save stops, and a day and
    forty minutes on a league admin discards it, so what is left of its check-in is cleaned up.
    A mystery round's notice owed at once: weather on too, round 3, a mystery round whose notice is
    not given, is brought forward to three days out, so the notice is recorded, then posted.
    The log channel's notice that the queue stopped names the job word for word as it always
    has, but for the mystery round notice's jobs, which it names as "recording the mystery round
    notice", never as drawing a phase's forecast."""
    if scenario == "phase 1's forecast superseded at once":
        league, _ = await _drawn_at_once(tmp_path, days=1)
    else:
        forecasts = scenario in ("moved past round 4",
                                 "the day after it passed while the save stood stopped",
                                 "a mystery round's notice owed at once")
        league = await ongoing_league(tmp_path, weather=forecasts, attendance=True,
                                      **({"horizons": HORIZONS} if forecasts else {}))
        await _no_last_notice(league)
    await refuse_the_job(league.db_path, "season.round.amend", job, True)
    if scenario == "phase 1's forecast superseded at once":
        await run_queue(league.bot)
    elif scenario == "its call gone before its deadline was run":
        await _deadline_not_yet_run(league)
        await _place_r3(league, hours=2, minutes=5)
        await _amended(league, scheduled_at=_at(league, days=1, hours=2))
        with _renumbering_fails():
            await run_queue(league.bot)
            assert await _stopped_at(league) == "apply"
            league.clock.advance(minutes=10)
            await discard_job(league.bot, run=False)
        await _run_through(league, "arm")
        await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)
        await run_queue(league.bot)
    elif scenario == "moved past round 4":
        await posted_forecast(league, R3, 2, 8002)
        await _amended(league, scheduled_at=_at(league, days=150))
        await run_queue(league.bot)
    elif scenario == "a mystery round's notice owed at once":
        await league.write(
            "UPDATE rounds SET format = 'MYSTERY', track_name = NULL WHERE id = ?", R3)
        await _amended(league, scheduled_at=_at(league, days=3))
        await run_queue(league.bot)
    elif scenario == "round 4 brought before round 3":
        await _amended(league, number=4, scheduled_at=_at(league, days=3))
        await run_queue(league.bot)
    elif scenario == "the day after it passed while the save stood stopped":
        await _place_r3(league, minutes=30)
        await posted_forecast(league, R3, 3, 8003)
        await _amended(league, scheduled_at=_at(league, days=1))
        with _renumbering_fails():
            await run_queue(league.bot)
            assert await _stopped_at(league) == "apply"
            league.clock.advance(days=1, minutes=40)
            await discard_job(league.bot)
    else:
        await _deadline_not_yet_run(league, reserves="without reserves" not in scenario)
        await _place_and_discard_past_the_deadline(league)

    assert await _stopped_at(league) == job
    # Both ends of the name pinned: the notice reads "… stopped at job #N: {name} for {request} …".
    assert f": {name} for " in _stop_notices(league)[-1]


async def test_an_amendment_s_clean_up_whose_delete_is_refused_stops_the_queue(tmp_path):
    """Attendance on. Pro's round 3 is thirty minutes out, its call standing (7001 to 7003). It
    is moved a day later; the save stops, and a day and forty minutes on, past the check-in's
    clean-up due a day after the old moment, a league admin discards it. Discord refuses to
    delete the last notice (7002): the queue stops there, the notice still standing and the
    round's check-in not marked over, rather than the refusal being logged on the host alone."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _place_r3(league, minutes=30)
    league.undeletable.add(CALL_MESSAGES[1])
    await _amended(league, scheduled_at=_at(league, days=1))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(days=1, minutes=40)
        await discard_job(league.bot)

    assert await stopped_job(league.db_path) is not None
    assert CALL_MESSAGES[1] in league.channel(PRO_CH.checkin).messages
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 0


@pytest.mark.parametrize("notice", [
    pytest.param([CALL_MESSAGES[1]], id="one message"),
    pytest.param([CALL_MESSAGES[1], 7012], id="two messages"),
])
async def test_an_amendment_s_discarded_clean_up_delete_is_named_by_its_link(tmp_path, notice):
    """Attendance on. Pro's round 3 was raced twenty-three hours and fifty-five minutes ago, its
    call standing (7001 to 7003). It is moved to a day from now; the save stops, and ten minutes
    on, past the check-in's clean-up due a day after the old moment, a league admin discards it.
    Discord refuses to delete the last notice, which stands in one message (7002) or in two (7002
    and 7012), and the queue stops there. A league admin discards that too: the reply, still within
    Discord's fourteen minutes, names each message of the last notice by its link, for the admin to
    open and delete by hand, not by a bare message id."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _place_r3(league, hours=-23, minutes=-55)
    if len(notice) > 1:
        checkin = league.channel(PRO_CH.checkin)
        checkin.seed(notice[1], "the rest of the last notice")
        _refusing_delete(league, checkin.messages[notice[1]])
        await league.write(
            "UPDATE rsvp_embed_messages SET last_notice_msg_ids = ? WHERE round_id = ?",
            json.dumps(notice), R3)
    league.undeletable.update(notice)
    press = await _amended(league, scheduled_at=_at(league, days=1))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(minutes=10)
        await discard_job(league.bot)
    assert await _stopped_at(league) == "delete_message"

    while await _stopped_at(league) == "delete_message":
        await discard_job(league.bot)
    assert await _stopped_at(league) is None

    told = _outcome(press)
    if len(notice) == 1:
        named = ("could not be deleted a day after the round, and a league admin discarded it; "
                 f"delete it by hand (https://discord.test/{PRO_CH.checkin}/{notice[0]})")
        assert named in told, told
    for each in notice:
        assert any(f"https://discord.test/{PRO_CH.checkin}/{each}" in line and "by hand" in line
                   for line in told.splitlines()), told


async def test_the_clean_ups_that_fell_due_while_the_save_stood_stopped_are_run_once_it_is_discarded(
    tmp_path,
):
    """Weather and attendance on. Pro's round 3 is thirty minutes out, its Phase 3 forecast
    (message 8003) posted and its call standing (7001 to 7003). It is moved a day later; the save
    stops, and a day and forty minutes on, past the clean-ups due a day after the old moment, a
    league admin discards it. The round stands at its old moment: its Phase 3 forecast is deleted
    and its check-in taken down, as a restart takes them down."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await _no_last_notice(league)
    await _place_r3(league, minutes=30)
    await posted_forecast(league, R3, 3, 8003)
    before = await _moment(league)
    await _amended(league, scheduled_at=_at(league, days=1))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(days=1, minutes=40)
        await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _moment(league) == before
    assert 8003 not in league.channel(PRO_CH.forecast).messages
    checkin = league.channel(PRO_CH.checkin)
    assert all(mid not in checkin.messages for mid in CALL_MESSAGES)
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 1


@pytest.mark.parametrize("standing", [
    pytest.param("phase 2", id="phase 3 never posted"),
    pytest.param("mystery notice", id="a mystery round's notice"),
])
async def test_a_late_clean_up_deletes_whichever_phase_is_still_standing(tmp_path, standing):
    """Weather on. Pro's round 3 is thirty minutes out with one forecast recorded: (phase 3 never
    posted) its Phase 2 forecast (message 8002), or (a mystery round's notice) round 3 a mystery
    round with its notice (message 8000). It is moved to a day from now; the save stops, and a
    day and forty minutes on, past the clean-up due a day after the old moment, a league admin
    discards it. The round stands at its old moment, and its clean-up deletes whichever of the
    notice and Phases 1 to 3 is still recorded (owner, 2026-10-12, 2026-11-19): the message goes,
    its record with it. A mystery round still reads its notice given."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await _place_r3(league, minutes=30)
    forecast = league.channel(PRO_CH.forecast)
    message, phase = (8002, 2) if standing == "phase 2" else (8000, 0)
    await posted_forecast(league, R3, phase, message)
    await _amended(league, scheduled_at=_at(league, days=1))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(days=1, minutes=40)
        await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert message not in forecast.messages
    assert await league.rows(
        "SELECT * FROM forecast_messages WHERE round_id = ? AND phase_number = ?", R3, phase) == []
    if standing == "mystery notice":
        [row] = await league.rows("SELECT mystery_notice_given FROM rounds WHERE id = ?", R3)
        assert row["mystery_notice_given"] == 1


@pytest.mark.parametrize("standing, named", [
    pytest.param((3, 8003), "the Phase 3 forecast", id="phase 3"),
    pytest.param((0, 8000), "the mystery round notice", id="a mystery round's notice"),
])
async def test_a_late_clean_up_s_forecast_deletion_is_named_as_the_clean_up_names_it(
    tmp_path, standing, named,
):
    """Weather on. Pro's round 3 was raced twenty-three hours and fifty-five minutes ago, its
    results not yet in and its Phase 3 forecast (message 8003) standing, or, round 3 a mystery
    round, its notice (message 8000). It is moved to a day from now; the save stops, and ten
    minutes on, past the clean-up due a day after the old moment, a league admin discards it. The
    round stands at its old moment, so the message is to be deleted, as its clean-up deletes it;
    Discord refuses, and the queue stops, its notice naming the job "deleting the Phase 3
    forecast of round 3 in **Pro** a day after it", or "deleting the mystery round notice of
    round 3 in **Pro** a day after it". A league admin discards that too: the reply, still within
    Discord's fourteen minutes, names it as the Phase 3 forecast, or the mystery round notice,
    that could not be deleted a day after the round, with its link to delete it by hand. None
    calls it withdrawn, nor a mystery round's notice a phase: it is the race's own."""
    phase, message = standing
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await _place_r3(league, hours=-23, minutes=-55)
    await posted_forecast(league, R3, phase, message)
    league.undeletable.add(message)
    press = await _amended(league, scheduled_at=_at(league, days=1))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(minutes=10)
        await discard_job(league.bot)
    assert await _stopped_at(league) == "delete_forecast"

    notices = _stop_notices(league)
    assert any(f"deleting {named} of round 3 in **Pro** a day after it" in line
               for line in notices), notices
    assert not any("withdrawn" in line or "Phase 0" in line for line in notices), notices

    await discard_job(league.bot)

    outcome = _outcome(press)
    assert NOT_DONE in outcome, outcome
    said = (f"**Pro** — forecast channel: {named} could not be deleted a day after the round, "
            "and a league admin discarded it; delete it by hand (")
    bullets = [line for line in outcome.splitlines() if said in line]
    assert len(bullets) == 1, outcome
    assert str(message) in bullets[0]
    assert "withdrawn" not in outcome
    assert "Phase 0" not in outcome
    assert message in league.channel(PRO_CH.forecast).messages


async def test_a_late_clean_up_is_named_by_the_phase_still_standing(tmp_path, monkeypatch):
    """Weather on. Pro's round 3 was raced twenty-three hours and fifty-five minutes ago, its
    Phase 3 never posted, so its Phase 2 forecast (message 8002) stands. It is moved to a day
    from now; the save stops, and ten minutes on, past the clean-up due a day after the old
    moment, a league admin discards it. The round stands at its old moment, so its clean-up is
    due; finding the forecasts to delete fails, and the queue stops, its notice naming the job
    "deleting the Phase 2 forecast of round 3 in **Pro** a day after it". A league admin discards
    that too: the reply names the Phase 2 forecast as not deleted a day after the round. Neither
    names a phase that is not standing."""
    import leaguebot.weather.services.forecast_cleanup_service as cleanup

    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await _place_r3(league, hours=-23, minutes=-55)
    await posted_forecast(league, R3, 2, 8002)
    press = await _amended(league, scheduled_at=_at(league, days=1))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(minutes=10)
        monkeypatch.setattr(cleanup, "forecast_deletes",
                            AsyncMock(side_effect=RuntimeError("unreadable")))
        await discard_job(league.bot)
    assert await _stopped_at(league) == "clean_up_forecast"

    notices = _stop_notices(league)
    assert any("deleting the Phase 2 forecast of round 3 in **Pro** a day after it" in line
               for line in notices), notices
    assert not any("Phase 3" in line for line in notices), notices

    await discard_job(league.bot)

    outcome = _outcome(press)
    assert ("**Pro** — forecast channel: the Phase 2 forecast was not deleted a day after the "
            "round, and a league admin discarded it; it is deleted when the bot next starts"
            ) in outcome, outcome
    assert 8002 in league.channel(PRO_CH.forecast).messages


@pytest.mark.parametrize("ending", ["discarded", "refused"])
async def test_a_discarded_catch_up_is_named_whatever_became_of_the_save(
    tmp_path, phases, ending,
):
    """Weather on, horizons 5 days, 2 days, 2 hours. Pro's round 3 is two days and five minutes
    out, its Phase 1 drawn, its Phase 2 five minutes ahead. It is brought forward to ten minutes
    out and the save stops. Twelve minutes on, past the old Phase 2 horizon, (discarded) a league
    admin discards the save, or (refused) Retry is pressed and the save refuses it, its new moment
    having passed. The round is armed again at its old moment and its Phase 2, due meanwhile, is
    drawn at once; drawing it fails, stopping the queue at its `draw_forecast` job, and a league admin
    discards it. The reply names it under
    "Not done" beneath what became of the save, and the log channel names the job discarded."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS,
                                  phases_done={R3: (1,)})
    await _place_r3(league, days=2, minutes=5)
    press = await _amended(league, scheduled_at=_at(league, minutes=10))
    phases.failing[2] = RuntimeError("forecast could not be drawn")
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(minutes=12)
        if ending == "discarded":
            await discard_job(league.bot)
    if ending == "refused":
        await retry_job(league.bot)
    assert await _stopped_at(league) == "draw_forecast"

    await discard_job(league.bot)

    head = SAVE_DISCARDED if ending == "discarded" else (
        NO_LONGER
        + "A round cannot be moved into the past. Its result submission would open late, at "
        "once, and not at the round's moment. Give it a moment still to come."
        + NOTHING_CHANGED
    )
    outcome = _outcome(press)
    assert outcome.startswith(head) and NOT_DONE in outcome
    assert ("**Pro** — Phase 2 forecast: not drawn, and a league admin discarded it; it is drawn "
            "when the bot next starts, while the round is still to be run") in outcome
    assert any("| Discard job #" in line
               and "not done: drawing the Phase 2 forecast of round 3 in **Pro** now" in line
               for line in _log_lines(league))


async def test_a_call_whose_deadline_passed_while_its_take_down_stood_stopped_is_given_up_as_a_restart_does(
    tmp_path, reposts,
):
    """Attendance on, its deadline two hours before the round. Pro's round 3, its call standing,
    is brought forward to three hours out, so its call is to be taken down and posted again.
    Discord refuses to delete the last notice (7002), stopping the take-down. An hour and ten
    minutes on, past the new deadline, the fault is mended and Retry is pressed: the call comes
    down and is not posted again, the log channel says so in the words a restart uses, and the
    round's check-in is marked closed."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _amended(league, scheduled_at=_at(league, hours=3))
    league.undeletable.add(CALL_MESSAGES[1])
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"

    league.clock.advance(hours=1, minutes=10)
    league.undeletable.clear()
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert reposts.posted == []
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 1
    [line] = [line for line in _log_lines(league)
              if line.startswith("ATTENDANCE | check-in call | NOT POSTED")]
    assert ("reason: the round's check-in deadline passed before its call could be posted"
            in line)
    assert "round: 3" in line


# ── Each catching-up job judged again when it runs (owner, 2026-10-09) ────────────────


def _given_up_lines(league: Any, number: int = 3) -> list[str]:
    """The log channel's lines giving up a call of Pro's round *number*."""
    return [line for line in _log_lines(league)
            if line.startswith("ATTENDANCE | check-in call | NOT POSTED")
            and "division: Pro" in line and f"round: {number}\n" in line]


async def _call_to_post_at_once(league: Any) -> None:
    """Attendance on, its call five days before the round. Pro's round 3 is five days and thirty
    minutes out, and no call stands for it. It is moved a day later; the save stops, and forty
    minutes on, past the call's moment, a league admin discards it. The round is armed again at
    its old moment with its call to post at once, a job not yet run."""
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)
    await _place_r3(league, days=5, minutes=30)
    await _amended(league, scheduled_at=_at(league, days=6, minutes=30))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
    league.clock.advance(minutes=40)
    await discard_job(league.bot, run=False)
    await _run_through(league, "arm")
    assert "post_call" in [job["name"] for job in await _jobs(league)]


@pytest.mark.parametrize("path", ["first post", "after the take-down"])
async def test_a_call_posted_late_at_a_restart_before_the_amendment_posts_it_is_posted_once(
    tmp_path, reposts, path,
):
    """(first post) As `_call_to_post_at_once`; (after the take-down) attendance on, Pro's round
    3, its call standing, is brought forward to three days out, and the old call is taken down,
    the new one to post. The bot restarts before the amendment's job posts the call, and the
    start-up recovery posts it late. When the job runs, the call stands: it is neither taken down
    nor posted again, and the division is called once."""
    from leaguebot.attendance.wiring import start_up_steps

    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    if path == "first post":
        await _call_to_post_at_once(league)
    else:
        await _amended(league, scheduled_at=_at(league, days=3))
        await _run_through(league, "take_down_call")

    await dict(start_up_steps(league.bot))["missed check-in calls"]()
    assert reposts.posted == []
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    assert reposts.posted == [(R3, PRO)]
    assert len(await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3)) == 1


@pytest.mark.parametrize("path", ["first post", "after the take-down"])
async def test_a_call_standing_when_the_amendment_s_post_runs_past_its_deadline_is_not_given_up(
    tmp_path, reposts, path,
):
    """Attendance on, its call five days before the round and its deadline two hours before.
    (first post) As `_call_to_post_at_once`; (after the take-down) Pro's round 3, its call
    standing, is brought forward to five days and one hour out, and the old call is taken down,
    the new one to post. Before the amendment's post runs, a call is posted for the round all the
    same (by `/attendance post-check-in`, or its timer), and the round's deadline passes. When the
    job runs, the call standing is live: it is not given up, no line says it was not posted, and
    the round's check-in is not closed."""
    league = await ongoing_league(tmp_path, attendance=True)
    if path == "first post":
        await _call_to_post_at_once(league)
        league.clock.advance(hours=119)
    else:
        await _amended(league, scheduled_at=_at(league, days=5, hours=1))
        await _run_through(league, "take_down_call")
        league.clock.advance(hours=120)
    await league.write(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at) VALUES (?, ?, ?, ?, ?)",
        R3, PRO, str(LATE_CALL), str(PRO_CH.checkin), league.clock.now.isoformat(),
    )

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    assert _given_up_lines(league) == []
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 0
    assert len(await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3)) == 1
    assert reposts.posted == []


async def test_a_phase_whose_race_passed_while_a_job_before_it_stood_stopped_is_not_drawn(
    tmp_path, phases, reposts,
):
    """Weather and attendance on, horizons 5 days, 2 days, 2 hours. Pro's round 3, its call
    standing, is brought forward to a day out: its Phase 1 and Phase 2, never drawn, are to be
    drawn at once, and its call taken down and posted again. Discord refuses to delete the last
    notice (7002), stopping the take-down ahead of them. A day and an hour on, past the race, the
    fault is mended and Retry is pressed: each phase is judged again as its job runs, and no
    forecast is drawn for a round already raced."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await _no_last_notice(league)
    league.undeletable.add(CALL_MESSAGES[1])
    await _amended(league, scheduled_at=_at(league, days=1))
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    assert [json.loads(job["payload"]) for job in await _jobs(league)
            if job["name"] == "rerun_phase"] == [{"phase": 1}, {"phase": 2}]

    league.clock.advance(days=1, hours=1)
    league.undeletable.clear()
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    assert phases.ran == []


async def _closing_the_check_in_fails(league: Any) -> None:
    """The database refuses to mark any round's check-in closed, as a full disk would."""
    await league.write(
        "CREATE TRIGGER closing_fails BEFORE UPDATE OF checkin_cleared ON rounds "
        "WHEN NEW.checkin_cleared = 1 BEGIN SELECT RAISE(ABORT, 'disk I/O error'); END"
    )


async def test_a_call_given_up_whose_save_fails_stops_the_queue_and_is_given_up_once_retried(
    tmp_path, reposts,
):
    """As a call given up once its take-down stood stopped past the deadline (Pro's round 3
    brought forward to three hours out, the last notice 7002 undeletable, an hour and ten minutes
    on), the database refusing to close the round's check-in: a fault of the bot's own, which
    stops the queue at the call's job, the log channel not yet told. Once the fault is mended and
    Retry pressed, the call is given up, and the log channel told once."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _amended(league, scheduled_at=_at(league, hours=3))
    league.undeletable.add(CALL_MESSAGES[1])
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    await _closing_the_check_in_fails(league)
    league.clock.advance(hours=1, minutes=10)
    league.undeletable.clear()
    await retry_job(league.bot)

    assert await _stopped_at(league) == "post_call"
    assert _given_up_lines(league) == []

    await league.write("DROP TRIGGER closing_fails")
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    assert len(_given_up_lines(league)) == 1
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 1


async def test_an_amendment_s_call_whose_record_failed_is_taken_down_and_given_up_past_its_deadline(
    tmp_path, reposts,
):
    """Attendance on, its deadline two hours before the round. Pro's round 3, its call standing,
    is brought forward to three hours out. The old call is taken down and the new one posted, but
    its record cannot be saved, so the queue stops with the message standing. On Retry an hour and
    ten minutes on, past the deadline, that copy is deleted, no other is posted and the call is
    given up: no message nobody can answer is left in the channel."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _amended(league, scheduled_at=_at(league, hours=3))
    await league.write(
        "CREATE TRIGGER refuse_the_call BEFORE INSERT ON rsvp_embed_messages "
        f"WHEN NEW.round_id = {R3} BEGIN SELECT RAISE(ABORT, 'record refused'); END"
    )
    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_call"
    [copy] = [mid for kind, cid, mid in league.events if kind == "send" and cid == PRO_CH.checkin]

    await league.write("DROP TRIGGER refuse_the_call")
    league.clock.advance(hours=1, minutes=10)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("delete", PRO_CH.checkin, copy) in league.events
    assert [mid for kind, cid, mid in league.events
            if kind == "send" and cid == PRO_CH.checkin] == [copy]
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
    assert len(_given_up_lines(league)) == 1
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 1


async def test_an_old_call_left_by_a_discarded_take_down_is_not_given_up_past_its_deadline(
    tmp_path, reposts,
):
    """Attendance on, its deadline two hours before the round. Pro's round 3, its call standing
    and answered, is brought forward to three hours out. Discord refuses to delete the call
    (7001), stopping the take-down, and an hour and ten minutes on, past the deadline, a league
    admin discards it. The old call still stands, so it is left as it is: nothing is posted or
    given up, its record and answers are kept and the round's check-in is not closed
    [ATT-CHG-032]."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    answers = await league.rows(
        "SELECT driver_profile_id, rsvp_status FROM driver_round_attendance WHERE round_id = ?", R3)
    assert answers
    await _amended(league, scheduled_at=_at(league, hours=3))
    league.undeletable.add(CALL_MESSAGES[0])
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"

    league.clock.advance(hours=1, minutes=10)
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _job(league, "post_call"))["result"] == {"left": True}
    assert reposts.posted == []
    assert _given_up_lines(league) == []
    [row] = await league.rows("SELECT message_id FROM rsvp_embed_messages WHERE round_id = ?", R3)
    assert row["message_id"] == str(CALL_MESSAGES[0])
    assert await league.rows(
        "SELECT driver_profile_id, rsvp_status FROM driver_round_attendance WHERE round_id = ?", R3
    ) == answers
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 0


async def test_a_call_given_up_after_its_take_down_clears_the_round_s_answers_and_placements(
    tmp_path, reposts,
):
    """As a call given up once its take-down stood stopped past the deadline (Pro's round 3
    brought forward to three hours out, the last notice 7002 undeletable, an hour and ten minutes
    on), Liam having accepted the old call and Marco not answered it, and the deadline's timer,
    armed with the round, having placed Marco in Echo meanwhile. The round's answers and its
    placement go in the save that closes its check-in, so that the log channel's line, written
    once, holds true: no attendance rows stand for the round, and it counts nothing against
    anyone (owner, 2026-10-09: "Clear the answers, keep the line true")."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _amended(league, scheduled_at=_at(league, hours=3))
    league.undeletable.add(CALL_MESSAGES[1])
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    await league.write(
        "UPDATE driver_round_attendance SET assigned_team_id = ? "
        "WHERE round_id = ? AND driver_profile_id = ?",
        ECHO, R3, profile_id(MARCO),
    )
    league.clock.advance(hours=1, minutes=10)
    league.undeletable.clear()

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    [line] = _given_up_lines(league)
    assert "this round will count nothing against anyone" in line
    assert await league.rows("SELECT * FROM driver_round_attendance WHERE round_id = ?", R3) == []
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", R3)
    assert row["checkin_cleared"] == 1


async def test_under_test_mode_a_round_whose_moment_passed_while_its_save_stood_stopped_is_left_to_test_mode_advance(
    tmp_path,
):
    """Test mode on, results on, weather off. Pro's round 3 is two hours and five minutes out; it
    is moved thirty minutes later and the save stops. Ten minutes past its old moment a league
    admin discards the save: the round stands at its old moment, gone by, and still to be run.
    Neither is its results submission armed nor is it run at once, `/test-mode advance` running a
    test season's rounds in their turn (owner, 2026-10-09: "Leave it to /test-mode advance"), as
    the season's approval leaves them (core specification [COR-TST-039])."""
    league = await ongoing_league(tmp_path)
    await league.set_test_mode(True)
    await _place_r3(league, hours=2, minutes=5)
    await _amended(league, scheduled_at=_at(league, hours=2, minutes=35))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(hours=2, minutes=15)
        await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _status(league) == "NOT_RUN"
    assert league.armed == []
    assert run_at_once(league.bot.round_jobs) == []


async def test_under_test_mode_an_amended_round_whose_moment_is_ahead_is_left_to_test_mode_advance(
    tmp_path,
):
    """Test mode on, results on, weather off. Pro's round 3 is moved to a hundred and fifty days
    out, and the amendment goes through. The season's approval armed no results job for its
    rounds, leaving each to `/test-mode advance` (core specification [COR-TST-039]): the amendment
    arms none either, though the round's moment is still ahead, so that the
    round does not open on time by the clock while its neighbours wait for the advance. Outside
    test mode it is armed (`test_a_stop_after_the_amendment_is_saved_arms_the_round_again_on_restart`)."""
    league = await ongoing_league(tmp_path)
    await league.set_test_mode(True)
    await _amended(league, scheduled_at=_at(league, days=150))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert await _moment(league) == _when(league, days=150)
    assert league.armed == []
    assert run_at_once(league.bot.round_jobs) == []


async def test_under_test_mode_with_weather_on_an_amended_round_is_armed_with_its_result_submission(
    tmp_path,
):
    """Test mode on, results on, weather on, horizons 5 days, 2 days, 2 hours. Pro's round 3 is
    moved to a hundred and fifty days out, and the amendment goes through. The exception that
    leaves a test season's submissions to `/test-mode advance` holds only with weather off (core
    specification [COR-TST-039]): the round is armed again with its forecasts
    and its results submission together, and nothing is run at once."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await league.set_test_mode(True)
    await _amended(league, scheduled_at=_at(league, days=150))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert league.armed == [("weather", [R3])]
    assert run_at_once(league.bot.round_jobs) == []


async def test_under_test_mode_an_amendment_armed_after_its_round_s_moment_takes_the_results_job_down(
    tmp_path,
):
    """Test mode on, results off, so that the round is armed with its `results` job as the
    season's approval arms it. Pro's round 3 is two hours and five minutes out; it is moved thirty
    minutes later and the save stops. Ten minutes past its old moment a league admin discards the
    save, and the round is armed again at its old moment, gone by, while the bot stays up. Its
    `results` job, armed with no lateness limit, would run at once and open the submission, which
    `/test-mode advance` is to do in its turn: so the arming takes the round's `results` job down
    again, and no submission is run at once."""
    league = await ongoing_league(tmp_path, results=False)
    await league.set_test_mode(True)
    await _place_r3(league, hours=2, minutes=5)
    await _amended(league, scheduled_at=_at(league, hours=2, minutes=35))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(hours=2, minutes=15)
        await discard_job(league.bot)

    taken_down = league.bot.round_jobs.cancel_round.call_args_list
    assert call(R3, only=frozenset({"results"})) in taken_down
    assert run_at_once(league.bot.round_jobs) == []


async def test_a_phase_drawn_at_once_is_not_armed_as_well(tmp_path, phases):
    """Weather on, horizons 5 days, 2 days, 2 hours. Pro's round 3, its Phase 1 never drawn, is
    brought forward to four days, twenty-three hours and fifty-eight minutes out: its Phase 1
    horizon passed two minutes ago, so a job of the amendment's draws it at once. The round is
    armed again without a Phase 1 timer, which, its moment passed by less than the scheduler's
    five minutes' grace, would run at once and draw the phase a second time."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await _amended(league, scheduled_at=_at(league, days=4, hours=23, minutes=58))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    [armed] = leads_armed(league.bot.round_jobs)
    assert sorted(lead.kind for lead in armed["leads"] if lead.kind.startswith("weather_p")) == [
        "weather_p2", "weather_p3",
    ]
    assert phases.ran == [(1, R3)]


async def _passed_while_the_save_stood_stopped(league: Any, **after: float) -> None:
    """Pro's round 3 is two hours and five minutes out; it is moved a day later and the save
    stops. *after* on, a league admin discards it: the round is armed again at its old moment."""
    await _place_r3(league, hours=2, minutes=5)
    await _amended(league, scheduled_at=_at(league, days=1, hours=2))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(**after)
        await discard_job(league.bot)
    assert await stopped_job(league.db_path) is None


async def test_a_passed_round_s_results_submission_is_run_at_once_after_it_is_armed(tmp_path):
    """As a round whose moment passed while its save stood stopped (ten minutes past it, the save
    discarded): its results submission is armed with the round first and run at once after,
    the run replacing the job armed for a moment already gone. The other way round, the job armed
    would replace the run, and be skipped by the scheduler."""
    league = await ongoing_league(tmp_path)
    await _passed_while_the_save_stood_stopped(league, hours=2, minutes=15)

    names = [call[0] for call in league.bot.round_jobs.method_calls
             if call[0] in ("arm_leads", "run_lead_now")]
    assert names == ["arm_leads", "run_lead_now"]


async def test_a_check_in_deadline_whose_reserves_were_distributed_is_not_run_again(
    tmp_path, reposts,
):
    """Attendance on, its deadline two hours before the round. Pro's round 3, its call standing,
    has had its reserves distributed (its distribution announced, message 7003). It is moved a
    day later; the save stops, and ten minutes on, past the old deadline, a league admin discards
    it. The deadline has been run: it is not run again — the call is not edited and nothing is
    posted in Pro's check-in channel — and no call is posted."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _passed_while_the_save_stood_stopped(league, minutes=10)

    assert "run_deadline" not in [job["name"] for job in await _jobs(league)]
    assert ("edit", PRO_CH.checkin, CALL_MESSAGES[0]) not in league.events
    assert _sent_in_check_in(league) == []
    assert reposts.posted == []


async def test_a_call_whose_check_in_was_closed_is_not_posted(tmp_path, reposts):
    """As `_call_to_post_at_once`'s round, its check-in closed (`checkin_cleared`) and no call
    standing, as a call given up leaves it: once the stopped save is discarded past the call's
    moment, the call is not posted."""
    league = await ongoing_league(tmp_path, attendance=True)
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)
    await league.write("UPDATE rounds SET checkin_cleared = 1 WHERE id = ?", R3)
    await _place_r3(league, days=5, minutes=30)
    await _amended(league, scheduled_at=_at(league, days=6, minutes=30))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(minutes=40)
        await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert "post_call" not in [job["name"] for job in await _jobs(league)]
    assert reposts.posted == []


async def test_no_phase_is_drawn_for_a_round_whose_race_passed_while_its_save_stood_stopped(
    tmp_path, phases,
):
    """Weather on, horizons 5 days, 2 days, 2 hours; no phase of Pro's round 3 drawn. As a round
    whose moment passed while its save stood stopped (ten minutes past it, the save discarded):
    every horizon has passed, but so has the race, and no phase is drawn for it."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await _passed_while_the_save_stood_stopped(league, hours=2, minutes=15)

    assert "rerun_phase" not in [job["name"] for job in await _jobs(league)]
    assert phases.ran == []


async def test_a_check_in_taken_down_after_its_round_is_not_given_up_once_a_take_down_is_discarded(
    tmp_path, reposts,
):
    """Attendance on. Pro's round 3, its call standing and answered (Liam accepted, Marco not),
    is brought forward to three hours out, so its call is to be taken down and posted again.
    Discord refuses to delete the last notice (7002), stopping the take-down. While it stands
    stopped, the round is run and its check-in taken down a day after it, as its clean-up does
    (the call's record gone, the check-in marked over). A day and four hours on, a league admin
    discards the take-down: the check-in is over, so the call is neither posted nor given up, no
    line says it was not posted, and the answers stand."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    league.undeletable.add(CALL_MESSAGES[1])
    await _amended(league, scheduled_at=_at(league, hours=3))
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)
    await league.write("UPDATE rounds SET checkin_cleared = 1 WHERE id = ?", R3)
    league.clock.advance(days=1, hours=4)

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _job(league, "post_call"))["result"] == {"dropped": True}
    assert _given_up_lines(league) == []
    assert reposts.posted == []
    assert len(await league.rows(
        "SELECT * FROM driver_round_attendance WHERE round_id = ?", R3
    )) == 2


@pytest.mark.parametrize("fault", ["Discord refuses the post", "the channel is gone"])
async def test_a_call_posted_again_after_its_take_down_that_fails_says_its_answers_are_kept(
    tmp_path, monkeypatch, fault,
):
    """Attendance on. Pro's round 3, its call standing and answered (Liam accepted, Marco not),
    is brought forward to three days out, so its call is taken down, which goes through, and
    posted again. Posting it fails, Discord refusing the message or the check-in channel gone:
    the queue stops at `post_call`, and its stop notice says no call stands and that the answers
    to the earlier call are kept and count if this call is posted before the deadline (owner,
    2026-10-11: "Notice says what's left"), and gives `/attendance post-check-in` with Pro and
    round 3 filled in ([ATT-CAL-038], [ATT-CAL-041]); the log channel says nothing of a call not
    posted.
    The answers are kept. A league admin discards the job: the reply names the check-in call and
    `/attendance post-check-in`."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    _real_call(league, monkeypatch)
    press = await _amended(league, scheduled_at=_at(league, days=3))
    await _run_through(league, "take_down_call")
    if fault == "Discord refuses the post":
        league.channel(PRO_CH.checkin).send_fails = http_error(
            discord.Forbidden, status=403, text="Missing Permissions"
        )
    else:
        league.remove_channel(PRO_CH.checkin)

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_call"
    assert (await _change(league))["state"] != "DONE"
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
    assert len(await league.rows(
        "SELECT * FROM driver_round_attendance WHERE round_id = ?", R3
    )) == 2
    assert any(f"{ANSWERS_KEPT}{POST_BY_HAND}" in line for line in _stop_notices(league))
    assert not [line for line in _log_lines(league) if line.startswith(NOT_POSTED)]

    await discard_job(league.bot)

    outcome = _outcome(press)
    assert NOT_DONE in outcome
    assert "**Pro** — check-in call:" in outcome and "`/attendance post-check-in`" in outcome
    assert "no attendance rows were opened" not in outcome


async def test_a_call_not_given_up_because_results_came_in_is_recorded_as_left(
    tmp_path, reposts, caplog,
):
    """Attendance on. Pro's round 3, its call standing, is brought forward to three hours out;
    Discord refuses to delete the last notice (7002), stopping the take-down. While it stands
    stopped the round is raced and its results entered. An hour and ten minutes on, past the
    deadline, the fault is mended and Retry is pressed: there is nothing to give up for a round
    whose results are in, and the job records that it left the call as it was, not that it gave
    it up. The host's log names the give-up, not the start-up recovery, as what did nothing."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _amended(league, scheduled_at=_at(league, hours=3))
    league.undeletable.add(CALL_MESSAGES[1])
    await run_queue(league.bot)
    assert await _stopped_at(league) == "take_down_call"
    await _set_status(league, "AWAITING_REPORT_VERDICTS")
    league.clock.advance(hours=1, minutes=10)
    league.undeletable.clear()

    with caplog.at_level("INFO"):
        await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _job(league, "post_call"))["result"] == {"left": True}
    assert _given_up_lines(league) == []
    said = [record.getMessage() for record in caplog.records
            if "nothing given up" in record.getMessage()]
    assert said and all(not line.startswith("_recover_missed_check_in_calls:") for line in said)


async def test_a_call_posted_again_whose_send_times_out_stops_the_queue_saying_it_may_have_landed(
    tmp_path, monkeypatch,
):
    """Attendance on. Pro's round 3, its call standing, is brought forward to three days out;
    its call is taken down and posted again, and the send times out. The queue stops at
    `post_call`, the amendment not finished, its stop notice saying the call may have reached
    Discord all the same; the log channel says nothing of a call not posted (owner, 2026-10-10,
    decision 3; 2026-10-11, "Notice says what's left"). Once the send goes through, Retry posts
    the call, once, and the amendment finishes."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    _real_call(league, monkeypatch)
    await _amended(league, scheduled_at=_at(league, days=3))
    await _run_through(league, "take_down_call")
    league.channel(PRO_CH.checkin).send_fails = asyncio.TimeoutError()

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_call"
    assert (await _change(league))["state"] != "DONE"
    assert any("it may have reached Discord all the same" in line
               for line in _stop_notices(league))
    assert not [line for line in _log_lines(league) if line.startswith(NOT_POSTED)]

    league.channel(PRO_CH.checkin).send_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    [row] = await league.rows("SELECT message_id FROM rsvp_embed_messages WHERE round_id = ?", R3)
    assert int(row["message_id"]) in league.channel(PRO_CH.checkin).messages


async def test_a_call_whose_send_times_out_stops_the_queue_saying_it_will_be_posted_again(
    tmp_path, monkeypatch,
):
    """Attendance on. Pro's round 3, its call standing and answered, is brought forward to three
    days out; its call is taken down and posted again, and the send times out, and times out
    again on Retry. The stop notice, and the line of the Retry that failed, each say that no call
    stands and the answers are kept, that the call may have reached Discord all the same: the bot
    posts it again on its next try, while the check-in deadline is ahead, and any second copy is
    to be deleted by hand ([ATT-CAL-040]; owner, 2026-10-11: "Notice says what's left"), and which
    command posts it by hand ([ATT-CAL-041])."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    _real_call(league, monkeypatch)
    await _amended(league, scheduled_at=_at(league, days=3))
    await _run_through(league, "take_down_call")
    league.channel(PRO_CH.checkin).send_fails = asyncio.TimeoutError()

    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_call"
    await retry_job(league.bot)

    assert await _stopped_at(league) == "post_call"
    [stop] = [line for line in _stop_notices(league) if "The queue is stopped at job #" in line]
    retried = [line for line in _stop_notices(league) if line.startswith("❌ Retry of job #")]
    assert retried
    for line in (stop, retried[-1]):
        assert f"{ANSWERS_KEPT}{MAY_HAVE_LANDED}{POST_BY_HAND}" in line


async def test_a_refused_first_call_whose_round_keeps_answers_gives_the_command_once(
    tmp_path, monkeypatch,
):
    """Attendance on. Pro's round 3 has no call standing but holds the answers given to an earlier
    one, and an amendment is to post its call at once (`_call_to_post_at_once`). Discord refuses
    it: the stop notice says the answers are kept and gives `/attendance post-check-in` for Pro and
    round 3, once ([ATT-CAL-038], [ATT-CAL-041])."""
    league = await ongoing_league(tmp_path, attendance=True)
    _real_call(league, monkeypatch)
    await _call_to_post_at_once(league)
    league.channel(PRO_CH.checkin).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_call"
    notice = _stop_notices(league)[-1]
    assert "answers given to an earlier call of this round are kept, and count" in notice
    assert notice.count("`/attendance post-check-in division: Pro round: 3`") == 1


async def test_a_refused_call_of_a_round_renumbered_gives_the_command_for_its_new_number(
    tmp_path, monkeypatch,
):
    """Attendance on. Pro's round 4, with no call yet, is moved to three days out, before round 3,
    so it is round 3 when its call is posted, and Discord refuses the call. The stop notice gives
    `/attendance post-check-in` for round 3, the number the round bears by then, never round 4
    ([ATT-CAL-041])."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    _real_call(league, monkeypatch)
    await _amended(league, number=4, scheduled_at=_at(league, days=3))
    league.channel(PRO_CH.checkin).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_call"
    assert POST_BY_HAND in _stop_notices(league)[-1]
    assert "round: 4`" not in _stop_notices(league)[-1]


@pytest.mark.parametrize("fault", ["the call is refused", "the channel is gone"])
async def test_a_call_posted_again_that_discord_refuses_stops_the_queue_and_is_posted_on_retry(
    tmp_path, monkeypatch, fault,
):
    """Attendance on, its call five days before the round. Pro's round 3 has no call standing
    and no answers; an amendment's save stops and is discarded past the call's moment, so the
    amendment is to post the call at once (`_call_to_post_at_once`). Posting it fails, Discord
    refusing it or the check-in channel gone: the queue stops at `post_call`, its stop notice
    saying no call stands and no attendance rows are open until this one is posted, and giving
    `/attendance post-check-in` with Pro and round 3 filled in ([ATT-CAL-041]); the log channel
    says nothing of a call not posted. Once the cause is cleared, Retry posts the call
    once and the amendment finishes (owner, 2026-10-10, decision 3: "Stop the queue")."""
    league = await ongoing_league(tmp_path, attendance=True)
    _real_call(league, monkeypatch)
    await league.write("DELETE FROM driver_round_attendance WHERE round_id = ?", R3)
    await _call_to_post_at_once(league)
    checkin = league.channel(PRO_CH.checkin)
    if fault == "the call is refused":
        checkin.send_fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    else:
        league.remove_channel(PRO_CH.checkin)

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_call"
    assert any(NOTHING_LEFT in line and POST_BY_HAND in line for line in _stop_notices(league))
    assert not [line for line in _log_lines(league) if line.startswith(NOT_POSTED)]
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []

    if fault == "the call is refused":
        checkin.send_fails = None
    else:
        league.restore_channel(PRO_CH.checkin)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    [row] = await league.rows("SELECT message_id FROM rsvp_embed_messages WHERE round_id = ?", R3)
    assert int(row["message_id"]) in checkin.messages


@pytest.mark.parametrize("left", ["earlier call kept", "no call can be seen", "nothing"])
async def test_a_discarded_call_post_says_what_is_left(tmp_path, monkeypatch, left):
    """Attendance on; Pro's round 3, its call standing (7001 to 7003) and answered, is brought
    forward to three days out, so its call is taken down and posted again. (earlier call kept)
    Discord refuses to delete the call itself and a league admin discards the take-down; (no
    call can be seen) it refuses to delete the last notice, the call itself deleted, and the
    take-down is discarded; (nothing) the take-down goes through. Posting the call again is then
    refused, stopping the queue, and a league admin discards it: the reply's entry for the
    check-in call says what is left — the earlier call kept with its answers counting; none to
    be seen, to post by hand once the cause is cleared; or that the call was not posted again,
    to post with `/attendance post-check-in`.

    Where the take-down was discarded, the log channel says nothing of a call not posted, and
    the reply never bids the manager remove by hand a call that is the round's only one. (earlier
    call kept) The earlier call stands with its answers, its record kept, and the stop notice
    says so, giving no command, as `/attendance post-check-in` is refused while a call stands
    ([ATT-CAL-062]); in the other two it gives it, filled in ([ATT-CAL-041]). (no call can be seen) The call itself was deleted: its record is dropped, the post
    is recorded as having vanished, the stop notice says none can be seen, and the reply never
    says it was kept (owner, 2026-10-09: "Make it"; 2026-10-11: "Notice says what's left")."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    _real_call(league, monkeypatch)
    if left == "earlier call kept":
        league.undeletable.add(CALL_MESSAGES[0])
    elif left == "no call can be seen":
        league.undeletable.add(CALL_MESSAGES[1])
    press = await _amended(league, scheduled_at=_at(league, days=3))
    if left == "nothing":
        await _run_through(league, "take_down_call")
    else:
        await run_queue(league.bot)
        assert await _stopped_at(league) == "take_down_call"
    league.channel(PRO_CH.checkin).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )
    if left == "nothing":
        await run_queue(league.bot)
    else:
        await discard_job(league.bot)
    assert await _stopped_at(league) == "post_call"
    if left != "nothing":
        assert not [line for line in _log_lines(league) if line.startswith(NOT_POSTED)]
    notices = _stop_notices(league)
    assert any(POST_BY_HAND in line for line in notices) == (left != "earlier call kept")

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    outcome = _outcome(press)
    assert NOT_DONE in outcome
    rows = await league.rows("SELECT message_id FROM rsvp_embed_messages WHERE round_id = ?", R3)
    if left == "earlier call kept":
        assert any(EARLIER_STANDS in line for line in notices)
        assert [row["message_id"] for row in rows] == [str(CALL_MESSAGES[0])]
        assert "removed by hand" not in outcome
    elif left == "no call can be seen":
        assert any(NONE_SEEN in line for line in notices)
        assert rows == []
        assert ((await _job(league, "post_call"))["result"] or {}).get("vanished") is True
        assert "removed by hand" not in outcome
        assert "kept" not in outcome
    said = {
        "earlier call kept": "it could not be posted again, so the earlier call was kept and its "
                             "answers count; see the log channel",
        "no call can be seen": "it could not be posted again and none can be seen; post it by "
                               "hand with `/attendance post-check-in` once the cause is cleared "
                               "(or the check-in channel is set), and see the log channel",
        "nothing": "the call could not be posted again, and a league admin discarded it; post it "
                   "with `/attendance post-check-in`",
    }[left]
    assert f"**Pro** — check-in call: {said}" in outcome


async def test_a_call_whose_check_in_channel_is_unset_stops_the_queue_naming_the_command(
    tmp_path, monkeypatch,
):
    """Attendance on. Pro's round 3, its call standing, is brought forward to three days out;
    its call is taken down, and then Pro's check-in channel is unset before the call is posted
    again. The queue stops at `post_call`, its stop notice naming the command that sets the
    channel; nothing is skipped quietly. Once the channel is set again, Retry posts the call and
    the amendment finishes."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    _real_call(league, monkeypatch)
    await _amended(league, scheduled_at=_at(league, days=3))
    await _run_through(league, "take_down_call")
    await league.write(
        "UPDATE attendance_division_config SET rsvp_channel_id = NULL WHERE division_id = ?", PRO
    )

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_call"
    assert ("**Pro** has no check-in channel set: set one with `/attendance channel rsvp`, then "
            "press Retry. No call stands") in league.log()
    assert "Retry.; " not in league.log()
    assert "run_rsvp_notice | SKIP" not in league.log()

    await league.write(
        "UPDATE attendance_division_config SET rsvp_channel_id = ? WHERE division_id = ?",
        str(PRO_CH.checkin), PRO,
    )
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    [row] = await league.rows("SELECT message_id FROM rsvp_embed_messages WHERE round_id = ?", R3)
    assert int(row["message_id"]) in league.channel(PRO_CH.checkin).messages


# ── The forecasts an amendment draws at once, as jobs of its own (slice 6) ─────────────


async def _drawn_at_once(tmp_path: Any, *, days: float) -> Any:
    """Weather on, horizons 5 days, 2 days, 2 hours; Pro's round 3 at Silverstone Circuit, with
    a short qualifying and a long race, nothing drawn. It is brought forward to *days* out: at
    three days phase 1 falls due at once, at one day phases 1 and 2. Gives the league and the
    press; the queue is not run."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    await league.write("UPDATE rounds SET track_name = 'Silverstone Circuit' WHERE id = ?", R3)
    for session in ("SHORT_QUALIFYING", "LONG_RACE"):
        await league.write("INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
                           R3, session)
    press = await _amended(league, scheduled_at=_at(league, days=days))
    return league, press


def _forecast_events(league: Any) -> list[tuple[str, int]]:
    """What Pro's forecast channel saw, in order: each send and delete, with its message."""
    return [(kind, mid) for kind, cid, mid in league.events if cid == PRO_CH.forecast]


async def _forecasts(league: Any) -> dict[int, int]:
    """Round 3's forecasts recorded: each phase's message id."""
    return {row["phase_number"]: int(row["message_id"]) for row in await league.rows(
        "SELECT phase_number, message_id FROM forecast_messages WHERE round_id = ?", R3)}


async def test_a_phase_drawn_at_once_whose_forecast_discord_refuses_stops_the_queue(tmp_path):
    """Round 3 brought forward to three days out, so its phase 1 is drawn at once, and Discord
    refuses its forecast: the queue stops at the amendment's `post_forecast` job, the draw
    recorded and nothing put on the old retry queue. Discord accepting, Retry posts it and
    records its id."""
    league, _press = await _drawn_at_once(tmp_path, days=3)
    league.channel(PRO_CH.forecast).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_forecast"
    [row] = await league.rows("SELECT phase1_done FROM rounds WHERE id = ?", R3)
    assert row["phase1_done"] == 1
    assert _forecast_events(league) == []
    assert await league.rows(
        "SELECT * FROM pending_messages WHERE channel_id = ?", PRO_CH.forecast
    ) == []

    league.channel(PRO_CH.forecast).send_fails = None
    await retry_job(league.bot)

    assert await _stopped_at(league) is None
    [(kind, new)] = _forecast_events(league)
    assert kind == "send"
    assert await _forecasts(league) == {1: new}


async def test_a_phase_drawn_at_once_supersedes_the_earlier_forecast_by_a_delete_job(tmp_path):
    """Round 3 brought forward to one day out, so phases 1 and 2 are drawn at once: phase 1's
    forecast is posted, then phase 2's, and phase 1's is deleted by a `delete_forecast` job after
    it. Only phase 2's forecast is left recorded."""
    league, _press = await _drawn_at_once(tmp_path, days=1)

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    first, second, deleted = _forecast_events(league)
    assert (first[0], second[0], deleted[0]) == ("send", "send", "delete")
    assert deleted[1] == first[1]
    assert await _forecasts(league) == {2: second[1]}
    weather_jobs = [name for name in await _ran(league)
                    if name in ("rerun_phase", "draw_forecast", "post_forecast", "delete_forecast")]
    assert weather_jobs[-4:] == ["rerun_phase", "draw_forecast", "post_forecast",
                                 "delete_forecast"]


async def test_a_discarded_forecast_post_of_an_amendment_is_named_in_its_reply(tmp_path):
    """Round 3 brought forward to three days out; Discord refuses phase 1's forecast and a
    league admin discards the post: the reply names it under "Not done", the draw standing."""
    league, press = await _drawn_at_once(tmp_path, days=3)
    league.channel(PRO_CH.forecast).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )
    await run_queue(league.bot)
    assert await _stopped_at(league) == "post_forecast"

    await discard_job(league.bot)

    outcome = _outcome(press)
    assert outcome.startswith(AMENDED) and NOT_DONE in outcome
    assert ("**Pro** — Phase 1 forecast: drawn but not posted, and a league admin discarded it; "
            "the draw stands in the log channel, and nothing posts it again") in outcome


async def test_a_superseded_forecast_that_will_not_delete_is_named_as_superseded_once_discarded(
    tmp_path,
):
    """Round 3 brought forward to one day out; phase 1's forecast is posted, and Discord refuses
    to delete it when phase 2's supersedes it: the queue stops at `delete_forecast`. A league
    admin discards it: the reply names the superseded forecast, with its link, to delete by
    hand."""
    league, press = await _drawn_at_once(tmp_path, days=1)
    await _run_through(league, "post_forecast")
    [(_, earlier)] = _forecast_events(league)
    league.channel(PRO_CH.forecast).messages[earlier].delete = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )

    await run_queue(league.bot)
    assert await _stopped_at(league) == "delete_forecast"
    await discard_job(league.bot)

    outcome = _outcome(press)
    assert outcome.startswith(AMENDED) and NOT_DONE in outcome
    named = ("**Pro** — forecast channel: the superseded Phase 1 forecast could not be deleted, "
             "and a league admin discarded it; delete it by hand (")
    [bullet] = [line for line in outcome.splitlines() if named in line]
    assert str(earlier) in bullet


async def test_an_amendment_s_call_saves_its_record_in_the_job(tmp_path, monkeypatch):
    """Attendance on. Pro's round 3, its call standing and answered (Liam accepted, Marco not), is
    brought forward to three days out, so its call is taken down and posted again. The call posted
    again is recorded by the job that posted it, its message the one standing in Pro's check-in
    channel and the round's attendance rows kept, and the job is done with its record in one save:
    attendance's stores each write once, on the same save
    (slice 6's A21, deferred until now)."""
    from leaguebot.attendance.stores import attendance_record_store, check_in_call_store

    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    _real_call(league, monkeypatch)
    writers = {}
    for owner, name in (
        (check_in_call_store, "record_call"), (attendance_record_store, "open_rows"),
    ):
        writers[name] = AsyncMock(wraps=getattr(owner, name))
        monkeypatch.setattr(owner, name, writers[name])
    await _amended(league, scheduled_at=_at(league, days=3))

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    sent = [mid for kind, cid, mid in league.events if kind == "send" and cid == PRO_CH.checkin]
    [row] = await league.rows("SELECT message_id, channel_id FROM rsvp_embed_messages "
                              "WHERE round_id = ?", R3)
    assert sent and row["message_id"] == str(sent[-1])
    assert row["message_id"] in {str(mid) for mid in league.channel(PRO_CH.checkin).messages}
    assert row["channel_id"] == str(PRO_CH.checkin)
    assert len(await league.rows(
        "SELECT * FROM driver_round_attendance WHERE round_id = ?", R3
    )) == 2
    embed, rows = writers["record_call"], writers["open_rows"]
    embed.assert_awaited_once()
    rows.assert_awaited_once()
    assert embed.await_args.args[0] is rows.await_args.args[0]
    # The call drew the answers it kept: Liam's accepted, Marco's not given (#608).
    [call] = league.channel(PRO_CH.checkin).send.await_args_list
    [field] = [f for f in call.kwargs["embed"].fields if "Driver Roster" in f.name]
    [liam] = [line for line in field.value.splitlines() if f"<@{LIAM}>" in line]
    [max_] = [line for line in field.value.splitlines() if f"<@{MARCO}>" in line]
    assert liam.endswith("(✅)")
    assert max_.endswith("()")


async def test_an_amendment_s_call_posted_again_writes_no_post_check_in_line(tmp_path, reposts):
    """Attendance on. Pro's round 3, its call standing, is brought forward to three days out, so
    its call is taken down and posted again by the amendment's own jobs. The log channel records
    the amendment, and no line saying the amending manager ran `/attendance post-check-in`, a
    command nobody ran (core spec, the record of what changed)."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    await _amended(league, scheduled_at=_at(league, days=3))

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert reposts.posted == [(R3, PRO)]
    assert len(_success_lines(league)) == 1
    assert [line for line in _log_lines(league) if "/attendance post-check-in" in line] == []


# ── A mystery round's notice, under an amendment (owner, 2026-11-14) ─────────────────────────


async def _with_its_notice_posted(league: Any, *, days: float) -> int:
    """Pro's round 3 made a mystery round, naming no circuit, *days* out, inside its first
    horizon; its notice asked as its timer asks it and run through the queue. Gives the notice's
    message."""
    from leaguebot.weather.services.forecast_changes import ask_forecast

    await league.write("UPDATE rounds SET format = 'MYSTERY', track_name = NULL WHERE id = ?", R3)
    await _place_r3(league, days=days)
    await ask_forecast(league.bot.change_queue, league.db_path, R3, 1)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None
    [(kind, notice)] = _forecast_events(league)
    assert kind == "send"
    assert await _forecasts(league) == {0: notice}
    return notice


@pytest.mark.parametrize("weather_on", [
    pytest.param(True, id="weather on"),
    pytest.param(False, id="weather switched off since the notice"),
])
async def test_a_mystery_round_changed_to_another_type_after_its_notice_takes_the_notice_down(
    tmp_path, weather_on,
):
    """Weather on, horizons 5 days, 2 days, 2 hours. Pro's round 3 is a mystery round three days
    out, its notice posted in Pro's forecast channel. Weather is left on, or switched off; a
    manager then changes the round to a Normal round at Silverstone Circuit, its moment as it
    stands. The amendment is allowed and finishes. The notice is deleted and its record closed,
    whatever weather's switch, and no notice that forecasts no longer stand is posted. With
    weather on, the round's Phase 1, whose horizon has passed, is drawn and posted at once, and
    is the one forecast recorded; the round is armed again for its forecasts, Phases 2 and 3 at
    the league's horizons, with no Phase 1 timer to draw it a second time. With weather off,
    nothing else is posted and no forecast is armed (criterion 1)."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    for session in ("SHORT_QUALIFYING", "LONG_RACE"):
        await league.write("INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
                           R3, session)
    notice = await _with_its_notice_posted(league, days=3)
    if not weather_on:
        await league.write("UPDATE server_configs SET weather_module_enabled = 0")
    armed_before = len(league.armed)
    forecasts_armed_before = len(leads_armed(league.bot.round_jobs))

    press = await _amended(league, format="NORMAL", track="Silverstone Circuit")
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    assert _outcome(press).startswith(AMENDED)
    after = _forecast_events(league)[1:]
    assert [mid for kind, mid in after if kind == "delete"] == [notice]
    assert notice not in league.channel(PRO_CH.forecast).messages
    assert not any("Invalidated" in text for text in league.texts(PRO_CH.forecast))
    sent = [mid for kind, mid in after if kind == "send"]
    armed = [which for which, _ in league.armed[armed_before:]]
    forecast_arming = [
        each for each in leads_armed(league.bot.round_jobs)[forecasts_armed_before:]
        if any(lead.kind.startswith("weather_p") for lead in each["leads"])
    ]
    if weather_on:
        assert len(sent) == 1
        assert await _forecasts(league) == {1: sent[0]}
        assert armed.count("weather") == 1
        [arming] = forecast_arming
        assert sorted(lead.kind for lead in arming["leads"]
                      if lead.kind.startswith("weather_p")) == ["weather_p2", "weather_p3"]
    else:
        assert sent == []
        assert await _forecasts(league) == {}
        assert "weather" not in armed
        assert forecast_arming == []


@pytest.mark.parametrize("cleared", ["retried", "discarded"])
async def test_a_mystery_round_s_notice_discord_will_not_delete_stops_the_queue_keeping_it(
    tmp_path, cleared,
):
    """Weather on, horizons 5 days, 2 days, 2 hours. Pro's round 3 is a mystery round three days
    out, its notice posted in Pro's forecast channel; a manager changes it to a Normal round at
    Silverstone Circuit, and Discord refuses to delete the notice. The queue stops, its notice
    naming the job "deleting the mystery round notice of round 3 in **Pro**", never a Phase 0
    forecast nor a withdrawn one; the notice stands in the channel with its record. Retried once
    Discord allows it, the notice and its record go and the amendment finishes with nothing left
    undone. Discarded, the amendment's reply names, under Pro's forecast channel, the mystery
    round notice that could not be deleted, with its link to delete it by hand (criterion 1)."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    for session in ("SHORT_QUALIFYING", "LONG_RACE"):
        await league.write("INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
                           R3, session)
    notice = await _with_its_notice_posted(league, days=3)
    league.undeletable.add(notice)
    _refusing_delete(league, league.channel(PRO_CH.forecast).messages[notice])

    press = await _amended(league, format="NORMAL", track="Silverstone Circuit")
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is not None
    notices = _stop_notices(league)
    assert any("deleting the mystery round notice of round 3 in **Pro**" in line
               for line in notices), notices
    assert not any("Phase 0" in line or "withdrawn" in line for line in notices), notices
    assert notice in league.channel(PRO_CH.forecast).messages
    assert (await _forecasts(league)).get(0) == notice
    if cleared == "retried":
        league.undeletable.clear()
        await retry_job(league.bot)
        await run_queue(league.bot)
        assert await stopped_job(league.db_path) is None
        assert notice not in league.channel(PRO_CH.forecast).messages
        assert 0 not in await _forecasts(league)
        assert NOT_DONE not in _outcome(press)
        return
    await discard_job(league.bot)
    await run_queue(league.bot)
    outcome = _outcome(press)
    assert outcome.startswith(AMENDED) and NOT_DONE in outcome
    named = ("**Pro** — forecast channel: the mystery round notice could not be deleted, and a "
             "league admin discarded it; delete it by hand (")
    [bullet] = [line for line in outcome.splitlines() if named in line]
    assert str(notice) in bullet
    assert "Phase 0" not in outcome and "withdrawn" not in outcome


@pytest.mark.parametrize("days", [
    pytest.param(30, id="moved later, before its first horizon again"),
    pytest.param(1, id="moved earlier"),
])
async def test_a_mystery_round_whose_date_is_moved_keeps_its_notice(tmp_path, days):
    """Weather on, horizons 5 days, 2 days, 2 hours. Pro's round 3 is a mystery round three days
    out, its notice posted. A manager moves it to *days* out, still a mystery round, and the
    amendment runs; then its Phase 1 is asked again, as a timer armed for its new first horizon
    would ask it. The notice stands with its record: nothing in Pro's forecast channel is deleted,
    nothing is posted again, and no notice that forecasts no longer stand goes out
    (criterion 2)."""
    from leaguebot.weather.services.forecast_changes import ask_forecast

    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    notice = await _with_its_notice_posted(league, days=3)

    await _amended(league, scheduled_at=_at(league, days=days))
    await run_queue(league.bot)
    await ask_forecast(league.bot.change_queue, league.db_path, R3, 1)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    assert _forecast_events(league) == [("send", notice)]
    assert notice in league.channel(PRO_CH.forecast).messages
    assert await _forecasts(league) == {0: notice}


@pytest.mark.parametrize("case, posted", [
    pytest.param("made a mystery round", True, id="made a mystery round inside its first horizon"),
    pytest.param("its horizon passed", True, id="its horizon passed while its save stood stopped"),
    pytest.param("its race passed", False, id="its race passed too while its save stood stopped"),
])
async def test_a_mystery_notice_an_amendment_finds_owed_is_posted_at_once(tmp_path, case, posted):
    """Weather on, horizons 5 days, 2 days, 2 hours; no notice of Pro's round 3 given. Either the
    round is a Normal round three days out with no forecast drawn, and is made a mystery round,
    its moment as it stands; or it is a mystery round five days and thirty minutes out, moved to
    ninety-one days out, whose save stops, and a league admin discards the save forty minutes on,
    past its first horizon, or six days on, past its race too. The round stands at its old moment
    where the save was discarded. Its mystery round notice is posted at once, once, and recorded;
    where its race has passed, nothing is posted."""
    league = await ongoing_league(tmp_path, weather=True, horizons=HORIZONS)
    if case == "made a mystery round":
        await _place_r3(league, days=3)
        await _amended(league, format="MYSTERY")
        await run_queue(league.bot)
    else:
        await league.write(
            "UPDATE rounds SET format = 'MYSTERY', track_name = NULL WHERE id = ?", R3)
        await _place_r3(league, days=5, minutes=30)
        before = await _moment(league)
        await _amended(league, scheduled_at=_at(league, days=91))
        with _renumbering_fails():
            await run_queue(league.bot)
            assert await _stopped_at(league) == "apply"
            league.clock.advance(**({"minutes": 40} if posted else {"days": 6}))
            await discard_job(league.bot)
        assert await _moment(league) == before

    assert await stopped_job(league.db_path) is None
    if posted:
        assert league.texts(PRO_CH.forecast) == [mystery_notice_message()]
        [(kind, notice)] = _forecast_events(league)
        assert kind == "send"
        assert await _forecasts(league) == {0: notice}
    else:
        assert _forecast_events(league) == []
        assert await _forecasts(league) == {}


# ── Every job a league admin discards is named in today's words ────────────────────────────
#
# Each case is the steps of one amendment of Pro's round 3 as its outcome reads them: the step's
# name, its payload, and its result, "discarded" marking the job a league admin discarded. The
# names are the queue's own, kept as they are stored, whichever module comes to name them.

_LINK = "https://discord.com/channels/5/6/7"
#: The links of two check-in call messages a discarded take-down left standing.
_CALL_LINKS = ["https://discord.com/channels/5/6/11", "https://discord.com/channels/5/6/12"]
_VANISHED = (
    "check-in call", "it could not be posted again and none can be seen; post it by hand with "
    "`/attendance post-check-in` once the cause is cleared (or the check-in channel is set), "
    "and see the log channel",
)
_EARLIER_KEPT = (
    "check-in call", "it could not be posted again, so the earlier call was kept and its answers "
    "count; see the log channel",
)
_GONE = {"discarded": True}

_UNDONE_STEPS = [
    pytest.param(
        [("take_down_call", {}, {**_GONE, "undeleted": [11, 12], "links": _CALL_LINKS})],
        [("check-in call", "2 messages could not be deleted and must be removed by hand "
          f"({', '.join(_CALL_LINKS)})")],
        id="take-down-call",
    ),
    pytest.param(
        [("take_down_call", {}, {**_GONE, "undeleted": [11]}),
         ("post_call", {}, {"vanished": True})],
        [_VANISHED], id="take-down-call-and-no-call-seen",
    ),
    pytest.param(
        [("take_down_call", {}, {**_GONE, "undeleted": [11]}),
         ("post_call", {}, {"earlier_left": True})],
        [_EARLIER_KEPT], id="take-down-call-and-the-earlier-call-kept",
    ),
    pytest.param(
        [("take_down_call", {}, {**_GONE, "undeleted": [11]}),
         ("post_call", {}, {**_GONE, "vanished": True})],
        [_VANISHED], id="take-down-and-post-call-named-once",
    ),
    pytest.param(
        [("post_call", {}, {**_GONE, "vanished": True})], [_VANISHED], id="post-call-none-seen",
    ),
    pytest.param(
        [("post_call", {}, {**_GONE, "earlier_left": True})], [_EARLIER_KEPT],
        id="post-call-earlier-kept",
    ),
    pytest.param(
        [("post_call", {}, _GONE)],
        [("check-in call", "the call could not be posted again, and a league admin discarded it; "
          "post it with `/attendance post-check-in`")],
        id="post-call",
    ),
    pytest.param(
        [("delete_forecast", {},
          {**_GONE, "phase": 1, "guild_id": 5, "channel_id": 6, "message_id": 7})],
        [("forecast channel", "the withdrawn Phase 1 forecast could not be deleted, and a league "
          f"admin discarded it; delete it by hand ({_LINK})")],
        id="delete-withdrawn-forecast",
    ),
    pytest.param(
        [("delete_forecast", {},
          {**_GONE, "phase": 0, "guild_id": 5, "channel_id": 6, "message_id": 7})],
        [("forecast channel", "the mystery round notice could not be deleted, and a league admin "
          f"discarded it; delete it by hand ({_LINK})")],
        id="delete-mystery-round-notice",
    ),
    pytest.param(
        [("delete_forecast", {"superseded": True},
          {**_GONE, "phase": 2, "channel_id": 6, "message_id": 7})],
        [("forecast channel", "the superseded Phase 2 forecast could not be deleted, and a league "
          "admin discarded it; delete it by hand (message 7 in <#6>)")],
        id="delete-superseded-forecast-with-no-link",
    ),
    pytest.param(
        [("delete_forecast", {},
          {**_GONE, "phase": 4, "guild_id": 5, "channel_id": 6, "message_id": 7})],
        [("forecast channel", "the invalidation notice could not be deleted, and a league admin "
          f"discarded it; delete it by hand ({_LINK})")],
        id="delete-invalidation-notice",
    ),
    pytest.param(
        [("delete_forecast", {"clean_up": True},
          {**_GONE, "phase": 3, "guild_id": 5, "channel_id": 6, "message_id": 7})],
        [("forecast channel", "the Phase 3 forecast could not be deleted a day after the round, "
          f"and a league admin discarded it; delete it by hand ({_LINK})")],
        id="delete-forecast-at-the-clean-up",
    ),
    pytest.param(
        [("delete_forecast", {},
          {**_GONE, "phase": 1, "guild_id": 5, "channel_id": 6, "message_id": 7,
           "undeleted": ["4", "7"], "links": ["https://discord.com/channels/5/6/4", _LINK]})],
        [("forecast channel", "the withdrawn Phase 1 forecast, in 2 messages, could not be "
          "deleted, and a league admin discarded it; delete them by hand "
          f"(https://discord.com/channels/5/6/4, {_LINK})")],
        id="delete-forecast-in-parts",
    ),
    pytest.param(
        [("notify_invalidation", {}, _GONE)],
        [("forecast channel", "the notice that its forecasts no longer stand could not be posted, "
          "and a league admin discarded it")],
        id="notify-invalidation",
    ),
    pytest.param(
        [("rerun_phase", {"phase": 2}, _GONE)],
        [("Phase 2 forecast", "not drawn, and a league admin discarded it; it is drawn when the "
          "bot next starts, while the round is still to be run")],
        id="rerun-phase",
    ),
    pytest.param(
        [("distribute", {}, _GONE)],
        [("check-in deadline", "the reserves were not distributed, and a league admin discarded "
          "it; it is run when the bot next starts, while the call stands")],
        id="distribute",
    ),
    pytest.param(
        [("lock_call", {}, _GONE)],
        [("check-in call", "the buttons could not be taken off the call at its deadline, and a "
          "league admin discarded it; the placements stand, and the call can be taken down by "
          "hand")],
        id="lock-call",
    ),
    pytest.param(
        [("announce", {}, _GONE)],
        [("reserve announcement", "the reserves' announcement could not be posted, and a league "
          "admin discarded it; the placements stand")],
        id="announce",
    ),
    pytest.param(
        [("clean_up_forecast", {"standing": [2]}, _GONE)],
        [("forecast channel", "the Phase 2 forecast was not deleted a day after the round, and a "
          "league admin discarded it; it is deleted when the bot next starts")],
        id="clean-up-one-forecast",
    ),
    pytest.param(
        [("clean_up_forecast", {"standing": [1, 2]}, _GONE)],
        [("forecast channel", "the Phase 1 and 2 forecasts were not deleted a day after the "
          "round, and a league admin discarded it; they are deleted when the bot next starts")],
        id="clean-up-two-forecasts",
    ),
    pytest.param(
        [("clean_up_forecast", {"standing": [0]}, _GONE)],
        [("forecast channel", "the mystery round notice was not deleted a day after the round, "
          "and a league admin discarded it; it is deleted when the bot next starts")],
        id="clean-up-mystery-notice",
    ),
    pytest.param(
        [("clean_up_forecast", {"standing": [0, 3]}, _GONE)],
        [("forecast channel", "the mystery round notice and the Phase 3 forecast were not "
          "deleted a day after the round, and a league admin discarded it; they are deleted when "
          "the bot next starts")],
        id="clean-up-mystery-notice-and-a-forecast",
    ),
    pytest.param(
        [("clean_up_forecast", {"standing": [4]}, _GONE)],
        [("forecast channel", "the invalidation notice was not deleted a day after the round, and "
          "a league admin discarded it; it is deleted when the bot next starts")],
        id="clean-up-invalidation-notice",
    ),
    pytest.param(
        [("clean_up_check_in", {}, _GONE)],
        [("check-in call", "the check-in was not taken down a day after the round, and a league "
          "admin discarded it; it is taken down when the bot next starts")],
        id="clean-up-check-in",
    ),
    pytest.param(
        [("delete_message", {"what": "check-in call", "channel_id": 9},
          {**_GONE, "link": _LINK})],
        [("check-in call", "the check-in call could not be deleted a day after the round, and a "
          f"league admin discarded it; delete it by hand ({_LINK})")],
        id="delete-message",
    ),
    pytest.param(
        [("delete_message", {"channel_id": 9}, _GONE)],
        [("check-in call", "the message could not be deleted a day after the round, and a league "
          "admin discarded it; delete it by hand (in <#9>)")],
        id="delete-message-with-no-link",
    ),
    pytest.param(
        [("draw_forecast", {"phase": 1}, _GONE)],
        [("Phase 1 forecast", "not drawn, and a league admin discarded it; it is drawn when the "
          "bot next starts, while the round is still to be run")],
        id="draw-forecast",
    ),
    pytest.param(
        [("post_forecast", {}, {**_GONE, "phase": 2})],
        [("Phase 2 forecast", "drawn but not posted, and a league admin discarded it; the draw "
          "stands in the log channel, and nothing posts it again")],
        id="post-forecast",
    ),
    pytest.param(
        [("delete_forecast_part", {"what": "Phase 1 forecast", "channel_id": 6}, _GONE)],
        [("forecast channel", "a part of the Phase 1 forecast could not be deleted, and a league "
          "admin discarded it; delete it by hand (in <#6>)")],
        id="delete-a-part-of-a-forecast",
    ),
    pytest.param(
        [("rerun_phase", {"phase": 0}, _GONE)],
        [("mystery round notice", "not posted, and a league admin discarded it; it is posted when "
          "the bot next starts, while the round is still to be run")],
        id="rerun-mystery-round-notice",
    ),
    pytest.param(
        [("draw_forecast", {"phase": 0}, _GONE)],
        [("mystery round notice", "not posted, and a league admin discarded it; it is posted when "
          "the bot next starts, while the round is still to be run")],
        id="draw-mystery-round-notice",
    ),
    pytest.param(
        [("post_forecast", {}, {**_GONE, "phase": 0})],
        [("mystery round notice", "not posted, and a league admin discarded it; nothing posts it "
          "again")],
        id="post-mystery-round-notice",
    ),
]


@pytest.mark.parametrize("steps, named", _UNDONE_STEPS)
async def test_each_module_job_left_undone_is_named_in_today_s_words(tmp_path, steps, named):
    """The bot is the one the entry point builds, every module's hooks signed up. Pro's round 3
    is amended, and a league admin discards one of the jobs the amendment planned: the check-in
    call's take-down or repost, a forecast's deletion, the invalidation notice, a phase's redraw,
    the reserves' distribution, the call's lock, the reserve announcement, a clean-up of the
    forecasts or of a mystery round's notice, a message's deletion, a forecast's draw or post, a
    mystery round notice's recording or post, or a part of a forecast left standing. The
    amendment's outcome reads "Round amended successfully", then, under "Not done", one line per
    job naming Pro, the thing left undone and what to do about it, word for word as today, but for
    the planning, recording and post of a mystery round's notice, told in words of their own. Any
    job of that notice names it as "the mystery round notice", never as a phase; a take-down whose
    repost is discarded too is named once, by the take-down."""
    from leaguebot.framework.db.database import run_migrations
    from leaguebot.framework.services.queue.change_types import OutcomeContext, StepView
    from tests.support.change_queue import league_bot

    path = str(tmp_path / "words.db")
    await run_migrations(path)
    bot = await league_bot(path)
    [amend] = [kind for kind in bot.change_queue.types if kind.kind == "season.round.amend"]
    ctx = OutcomeContext(
        bot=bot, db_path=path, change_id=1, kind="season.round.amend",
        payload={"division_name": "Pro", "round_number": 3}, what="`/round amend`",
        actor_id=None, actor_name=None, named="Admin",
        steps=tuple(StepView(name, payload, result, True) for name, payload, result in steps),
    )

    assert amend.outcome(ctx) == "✅ Round amended successfully.\n⚠️ **Not done**\n" + "\n".join(
        f"- **Pro** — {target}: {reason}" for target, reason in named
    )


# ── Core arms what each module's arming answer hands back (#287, #544) ─────────────────────
#
# Whether a module's timed work is armed again, and with what, is that module's answer through
# `round_armed`: a `RoundArming` carrying the steps it plans and its jobs, the leads it wants set
# for the round (`RoundLead`). Core arms them under its own naming, and arms nothing of its own.


def _lead(kind: str, offset: timedelta, label: str, **marks: Any) -> Any:
    """A lead, imported where it is made, so that this file collects before `RoundLead` exists."""
    from leaguebot.core.models.round import RoundLead

    return RoundLead(kind=kind, offset=offset, label=label, **marks)


async def test_core_arms_what_a_module_s_arming_answer_hands_back(tmp_path):
    """Weather and attendance both off. In place of the modules' own answers, one module answers
    the round armed again with forecast leads 4 days and 3 hours before the round and a clean-up a
    day after, its Phase 2 left out as drawn at once, and another with check-in leads 6 days,
    12 hours and 1 hour before it and a clean-up a day after. Pro's round 3 is moved to 60 days
    out. The round is armed once, against the queue's clock, with exactly those leads, the first
    module's then the second's, and nothing else: no result submission of core's own."""
    league = await ongoing_league(tmp_path)
    from leaguebot.core.models.amendment import RoundArming
    from leaguebot.core.services.rounds.round_moments import POST_RACE_CLEANUP_DELAY

    forecast_leads = (
        _lead("weather_p1", -timedelta(days=4), "Weather P1"),
        _lead("weather_p3", -timedelta(hours=3), "Weather P3"),
        _lead("cleanup", POST_RACE_CLEANUP_DELAY, "Forecast cleanup", clean_up=True),
    )
    check_in_leads = (
        _lead("rsvp_notice", -timedelta(days=6), "RSVP notice", ahead_only=True),
        _lead("rsvp_last_notice", -timedelta(hours=12), "RSVP last-notice", ahead_only=True),
        _lead("rsvp_deadline", -timedelta(hours=1), "RSVP deadline", ahead_only=True),
        _lead("rsvp_cleanup", POST_RACE_CLEANUP_DELAY, "RSVP cleanup", ahead_only=True,
              clean_up=True),
    )
    forecasts = RoundArming(steps=(), jobs=forecast_leads)
    check_in = RoundArming(steps=(), jobs=check_in_leads)

    async def _forecasts(*_args: Any, **_kwargs: Any) -> Any:
        return forecasts

    async def _check_in(*_args: Any, **_kwargs: Any) -> Any:
        return check_in

    league.bot.round_armed._subscribers.clear()
    league.bot.round_armed.subscribe(_forecasts)
    league.bot.round_armed.subscribe(_check_in)
    await _amended(league, scheduled_at=_at(league, days=60))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    [armed] = leads_armed(league.bot.round_jobs)
    assert armed["rnd"].id == R3
    assert list(armed["leads"]) == [*forecast_leads, *check_in_leads]
    assert armed["now"] == league.clock.now


async def test_with_no_module_signed_up_nothing_is_armed(tmp_path):
    """Weather and attendance both on, horizons 5 days, 2 days, 2 hours, but no module, results
    included, answers the round armed again. Pro's round 3 is moved to 60 days out. The amendment
    finishes, and nothing is armed for the round, not even a result submission: core arms only
    what the modules hand back."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    league.bot.round_armed._subscribers.clear()
    await _amended(league, scheduled_at=_at(league, days=60))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert league.armed == []
    assert [lead for each in leads_armed(league.bot.round_jobs) for lead in each["leads"]] == []
    assert run_at_once(league.bot.round_jobs) == []
    # The round jobs are asked nothing but the round's removal and its leads' arming, beside the
    # kinds the modules signed up at build.
    assert {name for name, *_ in league.bot.round_jobs.method_calls} <= {
        "cancel_round", "arm_leads", "run_lead_now", "sign_up_kinds"
    }


# ── Each module keeps its own windows (#287, T7) ───────────────────────────────────────────
#
# Core hands no module the windows of another, nor its own: each module reads its own lead times
# through its part of the judgement and keeps them in what that part keeps, which core stores in
# `judge`'s record without reading it.

async def test_core_keeps_and_hands_on_no_module_s_windows(tmp_path):
    """Weather and attendance both on, horizons 5 days, 2 days, 2 hours. Pro's round 3 is moved
    to 60 days out and the amendment runs, every module's arming answer recorded as it is asked.
    The record `judge` keeps holds no windows, and `round_armed` is handed none: no argument
    named for attendance or weather, and no forecast horizons or check-in lead times among what
    it is handed."""
    from leaguebot.attendance.models.attendance import AttendanceWindows
    from leaguebot.weather.models.weather_config import WeatherWindows

    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    handed: list[dict[str, Any]] = []

    async def _recorded(*args: Any, **kwargs: Any) -> None:
        handed.append({"args": args, "kwargs": kwargs})

    league.bot.round_armed._subscribers.clear()
    league.bot.round_armed.subscribe(_recorded)
    await _amended(league, scheduled_at=_at(league, days=60))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert "windows" not in (await _job(league, "judge"))["result"]
    [asked] = handed
    assert not {"attendance", "weather"} & set(asked["kwargs"])
    assert not any(isinstance(value, (AttendanceWindows, WeatherWindows))
                   for value in (*asked["args"], *asked["kwargs"].values()))


async def test_an_amendment_stopped_across_the_update_reads_each_module_s_windows_afresh(tmp_path):
    """Weather and attendance both on, horizons 5 days, 2 days, 2 hours, check-in lead times
    5 days, 24 hours, 2 hours. Pro's round 3 is moved to 60 days out, and the amendment stops at
    its save, its judgement kept as the bot before this update kept it: both modules' windows
    under `windows`, by name. The league then sets its horizons to 4 days, 1 day, 3 hours and its
    check-in to 6 days, 12 hours, 1 hour, and the save is retried. The amendment finishes,
    nothing raising: neither module finds a window of its own in the record, so each reads its
    windows afresh, and the round is armed once, its forecasts and its check-in at the lead times
    the league has now, with its result submission at the round."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, horizons=HORIZONS)
    await _amended(league, scheduled_at=_at(league, days=60))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
    old_record = {
        "judged": True,
        "windows": {
            "attendance": {"notice_days": 5, "last_notice_hours": 24, "deadline_hours": 2},
            "weather": {"phase_1_days": 5, "phase_2_days": 2, "phase_3_hours": 2},
        },
    }
    await league.write("UPDATE queued_change_steps SET result = ? WHERE change_id = ? AND name = ?",
                       json.dumps(old_record), (await _change(league))["id"], "judge")
    await league.write("UPDATE weather_pipeline_config SET phase_1_days = 4, phase_2_days = 1, "
                       "phase_3_hours = 3")
    await league.write("UPDATE attendance_config SET rsvp_notice_days = 6, "
                       "rsvp_last_notice_hours = 12, rsvp_deadline_hours = 1")

    await retry_job(league.bot)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    [armed] = leads_armed(league.bot.round_jobs)
    offsets = {lead.kind: lead.offset for lead in armed["leads"] if not lead.clean_up}
    assert offsets == {
        "weather_p1": -timedelta(days=4), "weather_p2": -timedelta(days=1),
        "weather_p3": -timedelta(hours=3),
        "rsvp_notice": -timedelta(days=6), "rsvp_last_notice": -timedelta(hours=12),
        "rsvp_deadline": -timedelta(hours=1),
        "results": timedelta(0),
    }


# ---------------------------------------------------------------------------
# What an amendment of a raced season's round leaves behind
# ---------------------------------------------------------------------------
#
# Am's round 3 (id 223), with no check-in call, is the round amended unless a test says
# otherwise, placed by `_place` at Bahrain International Circuit, in the NORMAL format, at a
# moment of the test's choosing; Pro's round 3 is used where its call must stand. `_amend` runs
# the queue as well as pressing Confirm.

BAHRAIN = "Bahrain International Circuit"
SILVERSTONE = "Silverstone Circuit"
AM_3 = round_id(AM, 3)


def _utc(moment) -> datetime:
    moment = datetime.fromisoformat(moment) if isinstance(moment, str) else moment
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


async def _place(league, rid: int = AM_3, *, at: timedelta, track: str = BAHRAIN) -> None:
    """Round *rid* falls *at* from "now", at *track*, in the NORMAL format."""
    await league.write(
        "UPDATE rounds SET scheduled_at = ?, track_name = ? WHERE id = ?",
        (league.clock.now + at).astimezone(timezone.utc).isoformat(), track, rid,
    )


async def _amend(league, division: str = "Am", number: int = 3, *, offered: bool = True,
                 **fields: str):
    """Run `/round amend` for *division*'s round *number*, press its Confirm and run the queue;
    gives the press. Where not *offered*, the offer is expected to refuse, and nothing is
    pressed."""
    press = await amend_round(league, division, number, **fields)
    assert (press is not None) is offered, "nothing was offered" if offered else "it was offered"
    assert not league.errors, league.errors
    await run_queue(league.bot)
    return press


async def _round(league, rid: int = AM_3) -> dict:
    return (await league.rows("SELECT * FROM rounds WHERE id = ?", rid))[0]


async def _round_audits(league) -> list[dict]:
    return await league.rows(
        "SELECT change_type, old_value, new_value FROM audit_entries "
        "WHERE change_type LIKE 'round.%' ORDER BY change_type"
    )


# ---------------------------------------------------------------------------
# amend_round actually amends — the query it opens with must name real columns
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("mystery", "asked", "track", "old_value", "new_value"),
    [
        pytest.param(
            False, {"track": SILVERSTONE}, SILVERSTONE,
            '"Bahrain International Circuit"', '"Silverstone Circuit"', id="a named track",
        ),
        pytest.param(
            True, {"track": SILVERSTONE, "format": "NORMAL"}, SILVERSTONE,
            "null", '"Silverstone Circuit"', id="a mystery round naming none",
        ),
        pytest.param(
            False, {"format": "MYSTERY"}, None,
            '"Bahrain International Circuit"', "null", id="a round made a mystery round",
        ),
    ],
)
async def test_amend_round_changes_the_field(
    tmp_path, mystery, asked, track, old_value, new_value
):
    """`/round amend` was dead on arrival: its opening SELECT asked `divisions` for a
    `division_id` column, which that table has never had, so every amendment of an active
    season's round raised `no such column: d.division_id` and the league was told the
    amendment failed. Nothing else in the suite executed this path.

    Am's round 3, at Bahrain International Circuit, or (a mystery round naming none) a mystery
    round with no track, is amended to Silverstone Circuit, the mystery round to the NORMAL
    format with it, and the queue run: the round holds the new track, and its record names the
    change from the old, each value as JSON: the old track in quotes, or null where there was
    none, and the new one in quotes. Amended to the MYSTERY format alone (a round made a mystery
    round), the round at Bahrain names no track afterwards, as a mystery round names none (core
    specification [COR-RND-030]), and its record names the track going from Bahrain
    International Circuit to null.
    """
    league = await ongoing_league(tmp_path)
    await _place(league, at=timedelta(days=90))
    if mystery:
        await league.write(
            "UPDATE rounds SET format = 'MYSTERY', track_name = NULL WHERE id = ?", AM_3
        )
    await _amend(league, **asked)

    assert (await _round(league))["track_name"] == track
    [entry] = [a for a in await _round_audits(league) if a["change_type"] == "round.track_name"]
    assert entry["old_value"] == old_value
    assert entry["new_value"] == new_value


async def test_an_amendment_to_mystery_reaches_the_modules_with_its_track_cleared(tmp_path):
    """A mystery round names no track (core specification [COR-RND-030]), and each module
    judges the amendment as it will be saved. A subscriber recording what it is handed is signed
    up to the bot's `amendment_judged`, after attendance and weather. Am's round 3, 90 days out at
    Bahrain International Circuit in the NORMAL format, is amended to the MYSTERY format alone,
    confirmed and run through the change queue. The subscriber is asked at least once outside the
    save and once inside it, every time handed the format MYSTERY with the track cleared, and the
    round is saved a mystery round holding no track."""
    from leaguebot.core.models.round import RoundFormat

    league = await ongoing_league(tmp_path)
    await _place(league, at=timedelta(days=90))
    handed: list[tuple[bool, dict[str, Any]]] = []

    async def recording(db, rnd, changes, *, moment, now):
        handed.append((db is not None, dict(changes)))

    league.bot.amendment_judged.subscribe(recording)

    await _amend(league, format="MYSTERY")

    assert {in_the_save for in_the_save, _ in handed} == {False, True}
    assert all(
        changes == {"format": RoundFormat.MYSTERY, "track_name": None} for _, changes in handed
    ), handed
    rnd = await _round(league)
    assert (rnd["format"], rnd["track_name"]) == ("MYSTERY", None)


async def test_a_round_made_mystery_and_named_a_track_is_refused_on_the_queue(tmp_path):
    """A mystery round names no track (core specification [COR-RND-030]; owner, ruling 1),
    and the rules are judged again when the amendment is confirmed. Am's round 3, 90 days out at
    Bahrain International Circuit in the NORMAL format, is asked of the change queue straight,
    as its Confirm asks it, the MYSTERY format and Silverstone Circuit together. The queue
    refuses it at once with the one reason, in the words Confirm uses, saves no change, and the
    round stands at Bahrain in the NORMAL format once the queue has run."""
    league = await ongoing_league(tmp_path)
    await _place(league, at=timedelta(days=90))
    rnd = await _round(league)
    press = _admin_interaction(league, "round amend")

    asked = await league.bot.change_queue.ask(
        "season.round.amend",
        {
            "round_id": AM_3, "round_number": 3, "division_id": rnd["division_id"],
            "division_name": "Am",
            "changes": [["format", "MYSTERY"], ["track_name", SILVERSTONE]],
        },
        interaction=press, what="`/round amend` (round 3)",
    )
    await run_queue(league.bot)

    assert asked is None
    assert NO_LONGER + (
        "A Mystery round names no track: its circuit is decided when it is run. Leave track out "
        "when changing the format to Mystery."
    ) + NOTHING_CHANGED in _said_to(press)
    assert await amendment_changes(league) == []
    rnd = await _round(league)
    assert (rnd["format"], rnd["track_name"]) == ("NORMAL", BAHRAIN)


# ---------------------------------------------------------------------------
# One line for a confirmed /round amend, saved with the amendment (#482; #439)
# ---------------------------------------------------------------------------
#
# `/round amend` wrote two success lines for one amendment: the service's "/round amend (field)"
# line, naming the fields by their columns, and the confirmation's own. The one line is in the
# cogs' success form, and is saved with the amendment, so it stands whatever fails after the
# save: the core specification's [COR-LOG-001].


@pytest.mark.parametrize(
    ("asked", "lines"),
    [
        pytest.param(
            {"track": SILVERSTONE, "format": "SPRINT"},
            [f"  track: {SILVERSTONE} (was {BAHRAIN})", "  format: Sprint (was Normal)"],
            id="a new track and format",
        ),
        pytest.param(
            {"format": "MYSTERY"},
            [f"  track: not set (was {BAHRAIN})", "  format: Mystery (was Normal)"],
            id="a round made a mystery round",
        ),
    ],
)
async def test_a_round_amendment_writes_one_line_naming_the_member_the_round_and_each_change(
    tmp_path, asked, lines,
):
    """Admin amends Am's round 3 from Bahrain International Circuit in the NORMAL format to
    Silverstone Circuit in the SPRINT format. One line is written, in the success form, naming
    Admin and `/round amend`, the round by its number and its division, `round 3 in **Am**`, and
    each field changed with the value it replaced,
    `track: Silverstone Circuit (was Bahrain International Circuit)`, named as the command's
    parameter (`track`) rather than by its column. Amended to the MYSTERY format alone (a round
    made a mystery round), the round loses its track, and the line names that too:
    `track: not set (was Bahrain International Circuit)`."""
    league = await ongoing_league(tmp_path)
    await _place(league, at=timedelta(days=90))

    await _amend(league, **asked)

    [line] = _success_lines(league)
    head, _, body = line.partition("\n")
    assert head == "`Admin` (`<@77>`) | /round amend | Success"
    changes = body.splitlines()
    assert changes[0] == "  round 3 in **Am**"
    for expected in lines:
        assert expected in changes
    assert "track_name" not in body


async def test_a_round_amendment_line_leaves_out_a_field_given_at_the_value_it_held(tmp_path):
    """Admin amends Am's round 3, which stands at Bahrain International Circuit in the NORMAL
    format, giving the track it already has and the SPRINT format. The one line names the format
    with the one it replaced, `format: Sprint (was Normal)`, and says nothing of the track, which did not change: a line reading
    'track: Bahrain International Circuit → Bahrain International Circuit' would record a change
    that was never made."""
    league = await ongoing_league(tmp_path)
    await _place(league, at=timedelta(days=90))

    await _amend(league, track=BAHRAIN, format="SPRINT")

    [line] = _success_lines(league)
    head, _, body = line.partition("\n")
    assert head == "`Admin` (`<@77>`) | /round amend | Success"
    assert "  format: Sprint (was Normal)" in body.splitlines()
    assert "track:" not in body


async def test_a_round_amendment_that_fails_after_the_save_still_leaves_its_line(
    tmp_path, phases
):
    """Admin moves Am's round 3, 90 days out with no forecast drawn, from Bahrain International
    Circuit to Silverstone Circuit and brings it forward to an hour from now, so that every phase
    falls due at once, with weather on. The amendment is saved, then the first overdue forecast
    cannot be drawn. The queue stops at that job; the round stands amended, and its one success
    line, saved with the amendment, has been written, so the record holds what changed. The
    arming failing after the save is `test_the_success_line_is_saved_with_the_amendment`'s
    case."""
    league = await ongoing_league(tmp_path, weather=True)
    await _place(league, at=timedelta(days=90))
    phases.failing[1] = RuntimeError("the fault after the save")

    await _amend(league, track=SILVERSTONE, scheduled_at=_at(league, hours=1))

    assert await _stopped_at(league) == "draw_forecast"
    assert (await _round(league))["track_name"] == SILVERSTONE
    [line] = _success_lines(league)
    assert line.startswith("`Admin` (`<@77>`) | /round amend | Success\n")
    assert f"  track: {SILVERSTONE} (was {BAHRAIN})" in line.splitlines()


# ---------------------------------------------------------------------------
# A compound amendment is one amendment — issue #115
# ---------------------------------------------------------------------------


async def test_amending_two_fields_amends_once(tmp_path, phases):
    """Amending a round's track and its date together is one amendment, not two.

    `/round amend` called the service once per field the manager gave, so changing both ran the
    whole amendment twice: the league was told twice that its forecasts had been thrown away,
    and the round was cancelled, re-armed and had its overdue phases re-run twice over. Two
    audit entries are right — one per field — and everything else happens exactly once.

    Weather on; Am's round 3, 90 days out, has had its phase 1 forecast posted (message 8101),
    so the invalidation notice is reached at all. Its track and its date (a week later) are
    amended together.
    """
    league = await ongoing_league(tmp_path, weather=True)
    await _place(league, at=timedelta(days=90))
    await posted_forecast(league, AM_3, 1, 8101)

    await _amend(league, track=SILVERSTONE, scheduled_at=_at(league, days=97))

    rnd = await _round(league)
    # Both fields landed, in one amendment.
    assert rnd["track_name"] == SILVERSTONE
    assert _utc(rnd["scheduled_at"]) == _when(league, days=97)

    # One audit entry per field — the one thing that is right to do twice.
    assert [a["change_type"] for a in await _round_audits(league)] == [
        "round.scheduled_at", "round.track_name",
    ]

    # Everything else exactly once; both horizons stay in the future, so no overdue phase re-runs.
    assert len(league.texts(DIVISIONS[AM][3].forecast)) == 1
    assert len(_success_lines(league)) == 1
    assert league.unarmed == [AM_3]
    assert league.armed == [("weather", [AM_3])]
    assert phases.ran == []


# ---------------------------------------------------------------------------
# A forecast that would still have run is kept
# ---------------------------------------------------------------------------


async def test_a_phase_that_would_still_have_run_is_kept(tmp_path):
    """Each phase is judged on its own, by whether it would have run under the new moment.

    Every amendment used to invalidate all three phases, clear every slot and wipe all three
    done flags, whatever had actually been drawn. So a round nudged an hour threw away a
    forecast that was still perfectly good, and — because the flags went with it — the next
    amendment had no record that any forecast had ever been posted, which is what the track and
    format rules read.

    Am's round 3 one day out, delayed to four, weather off. Phase 1 falls five days before it
    and is behind us either way, so it stands. Phases 2 and 3 have not come round under the new
    moment, so they are withdrawn and armed again.
    """
    league = await ongoing_league(tmp_path)
    await _place(league, at=timedelta(days=1))
    # Phases 1 and 2 have run (their horizons, 5 and 2 days out, are behind us); 3 has not.
    await league.write("UPDATE rounds SET phase1_done = 1 WHERE id = ?", AM_3)
    await league.write("UPDATE rounds SET phase2_done = 1 WHERE id = ?", AM_3)
    for phase_number in (1, 2):
        await league.write(
            "INSERT INTO phase_results (round_id, phase_number, payload, status, created_at) "
            "VALUES (?, ?, '{}', 'ACTIVE', ?)",
            AM_3, phase_number, league.clock.now.isoformat(),
        )

    await _amend(league, scheduled_at=_at(league, days=4))

    flags = await _round(league)
    results = {
        r["phase_number"]: r["status"]
        for r in await league.rows(
            "SELECT phase_number, status FROM phase_results WHERE round_id = ? "
            "ORDER BY phase_number", AM_3,
        )
    }
    # Phase 1 would still have run, so its forecast and its flag both stand.
    assert flags["phase1_done"] == 1
    assert results[1] == "ACTIVE"

    # Phase 2 would not, so it is withdrawn and will be drawn again.
    assert flags["phase2_done"] == 0
    assert results[2] == "INVALIDATED"

    # Phase 3 never ran and is still ahead either way.
    assert flags["phase3_done"] == 0


# ---------------------------------------------------------------------------
# An amended round is re-armed at the league's own horizons — issue #110
# ---------------------------------------------------------------------------


async def test_amending_a_round_rearms_it_at_the_configured_horizons(tmp_path):
    """A league that configured its own forecast horizons keeps them across an amendment.

    The arming once fell back to the packaged 5 / 2 / 2 when it was not told otherwise, and the
    amendment never told it — so a league running 7 / 3 / 4 had the defaults quietly restored
    every time it moved a round, and the phases fired at moments nobody had chosen. It also put
    the amendment at odds with itself once the rules began reading the configured horizons: a
    phase would be judged at seven days and armed at five. Weather now answers its own leads,
    and core keeps no horizons of its own.

    Weather on, the league's horizons 7 / 3 / 4; Am's round 3 has its track amended. The round is
    armed once, its three phases 7 days, 3 days and 4 hours before it.
    """
    league = await ongoing_league(tmp_path, weather=True, horizons=(7, 3, 4))
    await _place(league, at=timedelta(days=90))

    await _amend(league, track=SILVERSTONE)

    [armed] = leads_armed(league.bot.round_jobs)
    phases = {lead.kind: lead.offset for lead in armed["leads"] if lead.kind.startswith("weather_p")}
    assert phases == {
        "weather_p1": -timedelta(days=7),
        "weather_p2": -timedelta(days=3),
        "weather_p3": -timedelta(hours=4),
    }


# ---------------------------------------------------------------------------
# An amended round keeps its check-in — issue #120
# ---------------------------------------------------------------------------


async def test_amending_a_round_rearms_its_check_in(tmp_path):
    """The reported defect: amending a round destroyed its check-in for good.

    Cancelling the round takes all eight of its jobs, the check-in call, its reminder and its
    deadline included, and only the weather ones were ever put back. Nothing else armed them —
    the check-in was armed from the confirmation of placements and nowhere else, and that cannot
    be run again on an active season. So the round asked nobody whether they were racing,
    opened no attendance records, charged nobody, and read afterwards as perfect attendance for
    the entire division, with nothing anywhere reporting it.

    Attendance on, at the league's timings (call 5 days out, last notice 24 hours, deadline 2
    hours); Am's round 3 (season 3, tier 2) is moved from 90 to 100 days out. The round is armed
    once, as amended, under season 3 and tier 2, its leads holding the check-in's call 5 days,
    last notice 24 hours and deadline 2 hours before it and its clean-up, against the queue's
    clock, never the wall clock.
    """
    league = await ongoing_league(tmp_path, attendance=True)
    await _place(league, at=timedelta(days=90))

    await _amend(league, scheduled_at=_at(league, days=100))

    [armed] = leads_armed(league.bot.round_jobs)
    # Armed against the league's own timings, and named for the right season and tier.
    check_in = {lead.kind: lead.offset for lead in armed["leads"] if lead.kind.startswith("rsvp_")}
    assert {kind: offset for kind, offset in check_in.items() if kind != "rsvp_cleanup"} == {
        "rsvp_notice": -timedelta(days=5),
        "rsvp_last_notice": -timedelta(hours=24),
        "rsvp_deadline": -timedelta(hours=2),
    }
    assert "rsvp_cleanup" in check_in
    assert (armed["season_number"], armed["division_tier"]) == (3, 2)
    # And against the round as amended, not as it stood.
    assert _utc(armed["rnd"].scheduled_at) == _when(league, days=100)
    # Judged against the queue's clock.
    assert armed["now"] == league.clock.now


async def test_amending_a_round_arms_no_check_in_while_attendance_is_disabled(tmp_path):
    """A disabled module produces nothing, a scheduled job included: attendance off and weather
    on, Am's round 3 moved from 90 to 100 days out is armed once, its leads holding weather's
    forecasts and no check-in."""
    league = await ongoing_league(tmp_path, attendance=False, weather=True)
    await _place(league, at=timedelta(days=90))

    await _amend(league, scheduled_at=_at(league, days=100))

    [armed] = leads_armed(league.bot.round_jobs)
    assert any(lead.kind.startswith("weather_p") for lead in armed["leads"])
    assert not [lead.kind for lead in armed["leads"] if lead.kind.startswith("rsvp_")]


# ---------------------------------------------------------------------------
# An amended round keeps its result submission — issue #133
# ---------------------------------------------------------------------------


async def test_amending_a_round_rearms_its_results_job_with_weather_off(tmp_path):
    """The result submission once came only with the weather jobs.

    So with weather switched off it was never armed, and the amendment's cancel took the
    round's results job with nothing putting it back. That job is the round's one clock-driven
    status transition — without it the round never leaves NOT_RUN, its division never finishes,
    and its season can never be completed. Results answers with its submission whatever the
    modules.

    Weather and attendance off; Am's round 3 (season 3, tier 2) moved from 90 to 100 days out:
    the round is armed once, with results' submission alone, under season 3 and tier 2.
    """
    league = await ongoing_league(tmp_path)
    await _place(league, at=timedelta(days=90))

    await _amend(league, scheduled_at=_at(league, days=100))

    [armed] = leads_armed(league.bot.round_jobs)
    assert armed["rnd"].id == AM_3
    assert [lead.kind for lead in armed["leads"]] == ["results"]
    assert (armed["season_number"], armed["division_tier"]) == (3, 2)


async def test_the_results_job_is_not_armed_twice_when_weather_is_on(tmp_path):
    """With weather on, the round's forecasts and its result submission are armed together, and
    the submission once only: arming it again would duplicate. Am's round 3 moved from 90 to 100
    days out is armed once, its leads holding one result submission."""
    league = await ongoing_league(tmp_path, weather=True)
    await _place(league, at=timedelta(days=90))

    await _amend(league, scheduled_at=_at(league, days=100))

    [armed] = leads_armed(league.bot.round_jobs)
    assert [lead.kind for lead in armed["leads"]].count("results") == 1
    assert league.armed == [("weather", [AM_3])]


# ---------------------------------------------------------------------------
# What becomes of a check-in call that has already gone out
# ---------------------------------------------------------------------------


async def _call_rows(league) -> list[dict]:
    return await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3)


async def test_a_standing_call_is_taken_down_when_the_round_moves_out_of_its_window(
    tmp_path, reposts
):
    """Moved far enough that the call would not have gone out, so the one standing is withdrawn.

    The armed job posts a fresh one at the new time. Leaving the old one up would have the
    division reading a call for a circuit, a date or a set of sessions the round no longer has.

    Attendance on; Pro's round 3, two days out, has its call standing (messages 7001 to 7003),
    and is moved 40 days out: the call's messages and its record go, and no call is posted again.
    """
    league = await ongoing_league(tmp_path, attendance=True)
    await _place(league, R3, at=timedelta(days=2))

    await _amend(league, "Pro", scheduled_at=_at(league, days=40))

    assert await _call_rows(league) == []
    checkin = league.channel(PRO_CH.checkin)
    assert not any(mid in checkin.messages for mid in CALL_MESSAGES)
    assert reposts.posted == []


async def test_a_standing_call_is_posted_again_when_its_window_has_passed(tmp_path, reposts):
    """The call was due and is still open, so it goes out again carrying what changed.

    Attendance on; Pro's round 3, two days out (the call, 5 days before, is behind us; the
    deadline, 2 hours before, is not), has its call standing and its track amended: the call is
    posted again, once."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _place(league, R3, at=timedelta(days=2))

    await _amend(league, "Pro", track=SILVERSTONE)

    assert reposts.posted == [(R3, PRO)]


async def test_a_closed_check_in_is_left_alone(tmp_path, reposts):
    """Past its deadline the check-in is settled and the reserves are distributed against it.

    Reopening it would unsettle a grid already told who is racing, so the rules refuse the
    amendment, and the check-in is left alone because nothing is amended: nothing is posted and
    nothing is taken down.

    Attendance on; Pro's round 3, one hour out (its deadline two hours before it gone by), has
    its call standing, and a manager asks to amend its track. The rules refuse an amendment
    whose check-in deadline has passed, at the offer and again when it runs, so nothing is asked
    of the queue: the call stands as it was, and none is posted.
    """
    league = await ongoing_league(tmp_path, attendance=True)
    await _place(league, R3, at=timedelta(hours=1))

    await _amend(league, "Pro", offered=False, track=SILVERSTONE)

    assert reposts.posted == []
    assert len(await _call_rows(league)) == 1
    checkin = league.channel(PRO_CH.checkin)
    assert all(mid in checkin.messages for mid in CALL_MESSAGES)


_CHECK_INS = [
    (timedelta(days=2), "moved-out"),
    (timedelta(days=2), "track"),
    (timedelta(hours=1), "track"),
]


def _amend_change(league, changes: str, days_out: timedelta) -> dict:
    """The amendment *changes* names, and whether it is offered: not where the round's check-in
    deadline has passed (*days_out* inside two hours), which the rules refuse."""
    offered = days_out > timedelta(hours=2)
    if changes == "moved-out":
        return {"offered": offered, "scheduled_at": _at(league, days=40)}
    return {"offered": offered, "track": SILVERSTONE}


@pytest.mark.parametrize(
    "days_out,changes,cleared",
    [(*_CHECK_INS[0], False), (*_CHECK_INS[1], False), (*_CHECK_INS[2], True)],
    ids=["call-withdrawn", "call-reposted", "check-in-closed"],
)
async def test_reopening_a_check_in_clears_the_mark_of_one_taken_down(
    tmp_path, reposts, days_out, changes, cleared
):
    """A round's check-in marked taken down, then reopened by an amendment, is no longer taken
    down (#425): test mode reads the mark, and would otherwise never offer the new call. A
    check-in the amendment leaves closed keeps it.

    Attendance on; Am's round 3, two days out or one hour out, its check-in marked taken down,
    is moved 40 days out or has its track amended. One hour out its check-in deadline has
    passed, and the rules refuse the amendment at the offer, so the mark stands."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _place(league, at=days_out)
    await league.write("UPDATE rounds SET checkin_cleared = 1 WHERE id = ?", AM_3)

    await _amend(league, **_amend_change(league, changes, days_out))

    assert bool((await _round(league))["checkin_cleared"]) is cleared


@pytest.mark.parametrize(
    "days_out,changes,forgotten",
    [(*_CHECK_INS[0], True), (*_CHECK_INS[1], True), (*_CHECK_INS[2], False)],
    ids=["call-withdrawn", "call-reposted", "check-in-closed"],
)
async def test_reopening_a_check_in_forgets_the_distribution_of_the_call_it_replaces(
    tmp_path, reposts, days_out, changes, forgotten
):
    """A check-in reopened by an amendment carries its answers over, not its distribution
    (#429). The reserves were placed against the call being withdrawn, and the call that
    replaces it has its own deadline to place them; a reserve keeping the old team was charged
    as a no-show after the new deadline put them on standby. A check-in the amendment leaves
    closed keeps its distribution: it is the one the division was told about.

    Attendance on; Conor accepted Am's round 3 and was placed at Golf. The round, two days
    out or one hour out, is moved 40 days out or has its track amended. One hour out its check-in
    deadline has passed, and the rules refuse the amendment at the offer, so the placement
    stands."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _place(league, at=days_out)
    await league.write(
        "INSERT INTO driver_round_attendance "
        "(round_id, division_id, driver_profile_id, rsvp_status, assigned_team_id, seat_kind) "
        "VALUES (?, ?, ?, 'ACCEPTED', ?, 'FULL_TIME')",
        AM_3, AM, profile_id(CONOR), GOLF,
    )

    await _amend(league, **_amend_change(league, changes, days_out))

    [row] = await league.rows(
        "SELECT assigned_team_id, is_standby FROM driver_round_attendance WHERE round_id = ?",
        AM_3,
    )
    assert (row["assigned_team_id"], row["is_standby"]) == (
        (None, 0) if forgotten else (GOLF, 0)
    )


# ── The division's calendar, posted again by the amendment (#916) ─────────────────────────
#
# The calendar drivers read is posted again once the amendment is saved, the last of its posts: a
# `post_calendar` job the amendment's close plans, and the `delete_replaced` that takes the old one
# down. Pro's calendar stands as message 6001 (`CALENDAR_MESSAGE`).

#: How a reply names a calendar's post, and the deletion of the one it replaced, once discarded:
#: in the words a cancellation's reply uses.
CALENDAR_NOT_POSTED = (
    "- **Pro** — calendar: the calendar could not be posted, and a league admin discarded it; run "
    "`/division calendar-sync` while the season is still being raced"
)
CALENDAR_NOT_DELETED = (
    "- **Pro** — calendar: the earlier calendar could not be deleted "
    f"(https://discord.test/{PRO_CH.calendar}/{CALENDAR_MESSAGE}); delete it by hand"
)
#: The notices the pictures of a check-in call and of a forecast are drawn with below.
CALL_NOTICE = ("Text set smaller", "- `race_name` — the race's name did not fit")
FORECAST_NOTICE = ("Text set smaller", "- `track_name` — the track's name did not fit")


def _calendar_events(league: Any, channel_id: int = PRO_CH.calendar) -> list[tuple[str, int]]:
    """What a calendar channel saw, in order: each send and delete, with its message."""
    return [(kind, mid) for kind, cid, mid in league.events if cid == channel_id]


async def _calendar_id(league: Any, division: int = PRO) -> str | None:
    [row] = await league.rows("SELECT calendar_message_ids FROM divisions WHERE id = ?", division)
    return row["calendar_message_ids"]


async def _rounds_told(league: Any) -> str:
    """The reply of an amendment that went through, down to its round list."""
    from leaguebot.core.utils.formatting import format_round_list

    rounds = await league.bot.season_service.get_division_rounds(PRO)
    return AMENDED + "\n\n" + format_round_list(rounds)


def _calendar_drawn(league: Any, tmp_path: Any, monkeypatch: Any, *notices: str) -> None:
    """The league draws its calendar, and every drawing of one gives a PNG with *notices*."""
    png = tmp_path / "calendar.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(picture=png, notices=notices))


def _call_drawn_with_a_notice(league: Any, monkeypatch: Any) -> str:
    """Every check-in call's picture comes back with `CALL_NOTICE`, headed as the image module
    heads it; gives the picture's name for Pro's round 3."""
    from leaguebot.framework.models.change import NoticeBlock

    picture = "check-in call of round 3 in Season 3 **Pro**"
    monkeypatch.setattr(league.bot.image_drawing, "attach_check_in_call", AsyncMock(
        return_value=(None, (NoticeBlock(logged_block(picture, CALL_NOTICE)),))
    ))
    return picture


def _notices_section(league: Any, *pictures: tuple[str, tuple[str, ...]]) -> str:
    """The "Image notices" section listing each of *pictures* (its name, its notices), in order,
    each linked to the log channel's one message holding its notices."""
    from leaguebot.framework.models.change import DrawnNotices
    from leaguebot.framework.utils.log_lines import drawn_notices_section

    groups = []
    for label, notices in pictures:
        [held] = [n for n, line in enumerate(league.bot.log_channel.sent, 1)
                  if notices[-1] in line]
        groups.append(DrawnNotices(label, notices, f"https://discord.test/{held}"))
    return drawn_notices_section(groups)


@pytest.mark.parametrize("changed, last_two", [
    pytest.param({}, [(3, "Silverstone", 120), (4, "Silverstone", 150)], id="date"),
    pytest.param({"track": "Hungaroring"}, [(3, "Hungaroring", 90), (4, "Silverstone", 120)],
                 id="track"),
    pytest.param({"format": "MYSTERY"}, [(3, "Mystery", 90), (4, "Silverstone", 120)],
                 id="format"),
])
async def test_an_amended_round_s_calendar_is_posted_again_with_what_changed(
    tmp_path, changed, last_two,
):
    """Season 3 being raced, every round at Silverstone, Pro's calendar (6001) and Am's (6101)
    standing, the league's calendars posted as text. Pro's round 3, 90 days out, is moved past
    round 4 to 150 days out; or given the Hungaroring; or made a mystery round. Pro's calendar is
    posted again in its calendar channel, its last two rounds reading as amended: renumbered, the
    old round 4 now round 3 and the moved one round 4; at the Hungaroring; or "Mystery". Then the
    old one is deleted, and the new one's id recorded. Am's calendar channel sees nothing, its
    calendar standing and recorded as it was."""
    league = await ongoing_league(tmp_path)
    league.channel(AM_CH.calendar).seed(6101, "Am's calendar")
    await league.write("UPDATE divisions SET calendar_message_ids = '[6101]' WHERE id = ?", AM)
    await _amended(league, **(changed or {"scheduled_at": _at(league, days=150)}))

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [posted] = league.texts(PRO_CH.calendar)
    assert posted.splitlines()[-2:] == [
        f"Round {number}: {track} — {discord_ts(_when(league, days=days))}"
        for number, track, days in last_two
    ]
    [(sent, new), (deleted, old)] = _calendar_events(league)
    assert (sent, deleted, old) == ("send", "delete", CALENDAR_MESSAGE)
    assert await _calendar_id(league) == json.dumps([new])
    assert _calendar_events(league, AM_CH.calendar) == []
    assert await _calendar_id(league, AM) == "[6101]"


async def test_an_amended_round_s_calendar_never_posted_is_left_alone(tmp_path):
    """Pro has a calendar channel and no calendar recorded as posted. Its round 3 is moved past
    round 4, and the amendment goes through: nothing is posted in Pro's calendar channel, none is
    recorded, and the reply says nothing of a calendar."""
    league = await ongoing_league(tmp_path)
    await league.write("UPDATE divisions SET calendar_message_ids = NULL WHERE id = ?", PRO)
    press = await _amended(league, scheduled_at=_at(league, days=150))

    await run_queue(league.bot)

    assert (await _change(league))["state"] == "DONE"
    assert _calendar_events(league) == []
    assert await _calendar_id(league) is None
    assert _outcome(press).startswith(AMENDED)
    assert "calendar" not in _outcome(press)


async def test_a_calendar_refused_after_an_amendment_stops_the_queue_with_the_round_already_armed(
    tmp_path, monkeypatch,
):
    """The league draws its calendar as a picture. Pro's round 3 is moved past round 4, and
    Discord refuses every post in Pro's calendar channel. The queue stops at the calendar's post,
    the round's timed work armed again already and the old calendar (6001) standing. Once Discord
    accepts, a Retry posts the calendar as text, with no picture, deletes the old one and the
    amendment finishes."""
    from leaguebot.core.services.rounds.calendar_post_service import calendar_heading

    league = await ongoing_league(tmp_path, images=True)
    _calendar_drawn(league, tmp_path, monkeypatch)
    calendar = league.channel(PRO_CH.calendar)
    calendar.send_fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    await _amended(league, scheduled_at=_at(league, days=150))

    await run_queue(league.bot)

    assert await _stopped_at(league) == "post_calendar"
    assert league.armed == [("results", [R3])]
    assert CALENDAR_MESSAGE in calendar.messages

    calendar.send_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "DONE"
    [posted] = league.texts(PRO_CH.calendar)
    assert posted.startswith(calendar_heading("Pro"))
    assert calendar.files == [None]
    assert CALENDAR_MESSAGE not in calendar.messages


@pytest.mark.parametrize("discarded, named", [
    pytest.param("post_calendar", CALENDAR_NOT_POSTED, id="the new calendar's post"),
    pytest.param("delete_replaced", CALENDAR_NOT_DELETED, id="the old calendar's deletion"),
])
async def test_a_discarded_calendar_job_of_an_amendment_is_named_in_its_reply(
    tmp_path, monkeypatch, discarded, named,
):
    """Pro's round 3 is moved past round 4. Discord refuses the new calendar, or takes it and
    refuses to delete the old one (6001). The queue stops there, and a league admin discards the
    job. The reply keeps the amendment's success and its round list, and names the one thing left
    under "Not done", with what puts it right: `/division calendar-sync` for the calendar not
    posted; for the old one, its link, to delete it by hand. The old calendar stands.

    Where it is the old one that is left, the league draws its calendar and the new one's picture
    came back with a notice: the reply ends, after "Not done", in the "Image notices" section
    naming the calendar with it."""
    drawn = discarded == "delete_replaced"
    league = await ongoing_league(tmp_path, images=drawn)
    if drawn:
        _calendar_drawn(league, tmp_path, monkeypatch, *GROUPED_NOTICE)
    calendar = league.channel(PRO_CH.calendar)
    if discarded == "post_calendar":
        calendar.send_fails = http_error(discord.Forbidden, status=403, text="Missing Access")
    else:
        _refusing_delete(league, calendar.messages[CALENDAR_MESSAGE])
        league.undeletable.add(CALENDAR_MESSAGE)
    press = await _amended(league, scheduled_at=_at(league, days=150))
    await run_queue(league.bot)
    assert await _stopped_at(league) == discarded

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    told = f"{await _rounds_told(league)}\n{NOT_DONE}\n{named}"
    if drawn:
        told += "\n\n" + _notices_section(league, ("calendar — Season 3 Pro", GROUPED_NOTICE))
    assert _outcome(press) == told
    assert CALENDAR_MESSAGE in calendar.messages


@pytest.mark.parametrize("posted", [
    pytest.param(True, id="a calendar posted"),
    pytest.param(False, id="a calendar never posted"),
])
async def test_a_discarded_close_of_an_amendment_names_the_calendar_it_did_not_post(
    tmp_path, monkeypatch, posted,
):
    """Pro's round 3 is moved past round 4. The amendment is saved, and listing the rounds for the
    reply fails and stops the queue; a league admin discards that job, which is the one that asks
    for the calendar. Where Pro's calendar was posted, the stop notice says the job posts it again,
    nothing is posted, and the reply names it under "Not done" with `/division calendar-sync`.
    Where it never was, neither says anything of a calendar."""
    league = await ongoing_league(tmp_path)
    if not posted:
        await league.write("UPDATE divisions SET calendar_message_ids = NULL WHERE id = ?", PRO)
    monkeypatch.setattr(
        "leaguebot.core.services.rounds.round_amend_change.format_round_list",
        MagicMock(side_effect=RuntimeError("database is locked")),
    )
    press = await _amended(league, scheduled_at=_at(league, days=150))
    await run_queue(league.bot)
    assert await _stopped_at(league) == "close"
    job = "listing the rounds of **Pro** for the reply"
    if posted:
        job += " and posting its calendar again"
    assert f": {job} for " in _stop_notices(league)[-1]

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _outcome(press) == (
        f"{AMENDED}\n{NOT_DONE}\n{CALENDAR_NOT_POSTED}" if posted else AMENDED
    )
    assert _calendar_events(league) == []


@pytest.mark.parametrize("others", [
    pytest.param(False, id="the calendar alone"),
    pytest.param(True, id="a check-in call and a forecast too"),
])
async def test_an_amendment_lists_the_notices_its_calendar_was_drawn_with(
    tmp_path, monkeypatch, phases, others,
):
    """The league draws its calendar, and Pro's comes back a picture with one notice, round 12 not
    fitting. Pro's round 3 is moved to 60 days out: the reply ends, after the round list, in an
    "Image notices" section naming the calendar of season 3 and Pro with its notice, linked to the
    log channel's message holding it. With weather and attendance on and the round brought forward
    to three days out instead, its check-in call is posted again and its Phase 1 forecast drawn at
    once, each picture drawn with a notice of its own: the one section lists all three, in the
    order they were posted, the calendar last."""
    league = await ongoing_league(tmp_path, images=True, weather=others, attendance=others,
                                  horizons=HORIZONS)
    _calendar_drawn(league, tmp_path, monkeypatch, *GROUPED_NOTICE)
    pictures = [("calendar — Season 3 Pro", GROUPED_NOTICE)]
    if others:
        from leaguebot.framework.models.change import NoticeBlock

        await _no_last_notice(league)
        _attendance_as_it_is(league, monkeypatch)
        call_picture = _call_drawn_with_a_notice(league, monkeypatch)
        forecast_picture = "round 3 in **Pro**, phase 1"
        monkeypatch.setattr(league.bot.image_drawing, "attach_forecast", AsyncMock(
            return_value=(None, (NoticeBlock(logged_block(forecast_picture, FORECAST_NOTICE)),))
        ))
        await league.write("UPDATE rounds SET track_name = 'Silverstone Circuit' WHERE id = ?", R3)
        pictures = [(call_picture, CALL_NOTICE), (forecast_picture, FORECAST_NOTICE), *pictures]
    press = await _amended(league, scheduled_at=_at(league, days=3 if others else 60))

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _outcome(press) == (
        await _rounds_told(league) + "\n\n" + _notices_section(league, *pictures)
    )


@pytest.mark.parametrize("ending", ["discarded", "refused"])
async def test_an_amendment_not_saved_lists_the_notices_of_the_call_it_posted(
    tmp_path, monkeypatch, ending,
):
    """Attendance on, its call five days before a round and its deadline two hours before. Pro's
    round 3 is five days and five minutes out with no call standing. It is brought forward to two
    hours and ten minutes out, and the save stops. Twelve minutes on, the call's own moment past,
    a league admin discards the save; or Retry is pressed and the save refuses it, its new check-in
    deadline having passed. The round stands as it was and its call, fallen due meanwhile, is
    posted, its picture drawn with a notice. The reply says what became of the amendment, then ends
    in the "Image notices" section naming the call, and no calendar is posted."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _no_last_notice(league)
    _attendance_as_it_is(league, monkeypatch)
    picture = _call_drawn_with_a_notice(league, monkeypatch)
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", R3)
    await _place_r3(league, days=5, minutes=5)
    press = await _amended(league, scheduled_at=_at(league, hours=2, minutes=10))
    with _renumbering_fails():
        await run_queue(league.bot)
        assert await _stopped_at(league) == "apply"
        league.clock.advance(minutes=12)
        if ending == "discarded":
            await discard_job(league.bot)
    if ending == "refused":
        await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    head = SAVE_DISCARDED if ending == "discarded" else (
        NO_LONGER
        + "The check-in deadline for that moment has already passed, so the round would have no "
        "check-in at all. Move it further out, or shorten the deadline."
        + NOTHING_CHANGED
    )
    assert _outcome(press) == f"{head}\n\n{_notices_section(league, (picture, CALL_NOTICE))}"
    assert _calendar_events(league) == []


async def test_an_amendment_s_calendar_is_posted_though_its_round_s_results_came_in_before_the_arming(
    tmp_path,
):
    """Pro's round 3 is moved from 90 to 91 days out; the amendment is saved, and arming the
    round's timed work fails and stops the queue. Meanwhile the round's results are entered. On
    Retry the arming is dropped as no longer due, and nothing is armed; the amendment stands saved,
    so Pro's calendar is posted again all the same, round 3 at its new moment."""
    league = await ongoing_league(tmp_path)
    await _amended(league, scheduled_at=_at(league, days=91))
    league.arming_fails = RuntimeError("job store unavailable")
    await run_queue(league.bot)
    assert await _stopped_at(league) == "arm"
    await _set_status(league, "AWAITING_REPORT_VERDICTS")
    league.arming_fails = None

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (await _job(league, "arm"))["result"] == {"dropped": True}
    assert league.armed == []
    [posted] = league.texts(PRO_CH.calendar)
    assert f"Round 3: Silverstone — {discord_ts(_when(league, days=91))}" in posted.splitlines()
