"""Cancelling a season on the change queue (#439, slice 5).

`/season cancel` finds the confirmed season at the command and offers its panel; the act's button
asks the change queue to cancel it, answering at once with the job it begins with. The change is
checked when asked and again when it runs, in today's words: no season being raced, the season no
longer ongoing, an amendment open, a submission holding accepted results; and, only when asked,
any end of the season already in hand. Its jobs: `unarm` removes the timed work of every round of
every division; `apply`, one save, records the cancellation (each empty open submission closed,
the uncommitted placements discarded, the raced rounds awaiting their verdicts made final, every
division not cancelled cancelled with its rounds that may still be cancelled), the season itself
left ongoing; each closed submission's channel deleted; for each division still running, its
check-in notice, each call taken down, its forecast and results notes and its calendar; each real
driver's roles taken back; the signup window closed; the forecasts posted under test mode cleared;
then one save, `end`, records the history marked cancelled, runs the driver pass, switches test
mode off and marks the season cancelled, last; then each driver the pass reaches has their signup
channel's notice, its lock or their driver role as jobs of their own, and the portraits of the
drivers deleted are discarded. The saved test-mode state is kept. Every failure stops the queue; a
Discard is named in the reply and beneath the closing line, which stays `| Success`.

Every test drives the real cog and the real queue through `tests/support/season_league.py`'s
`ongoing_league`, with "now" pinned: Pro's round 1 final, round 2 awaiting its verdicts, rounds 3
and 4 not run, round 3's check-in call standing and Pro's calendar posted; Am's four rounds not run
and its calendar never posted.
"""
from __future__ import annotations

import importlib
import json
import re
from contextlib import ExitStack, nullcontext
from datetime import timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from leaguebot.framework.db.database import get_connection
from tests.support.calendar_drawing import CalendarDrawingStub, draw_calendars_with
from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    http_error,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.season_league import (
    offered_a_panel,
    AM,
    AM_ROLE,
    CALL_MESSAGES,
    CONOR,
    DIVISIONS,
    DRIVER_ROLE,
    ECHO_ROLE,
    LIAM,
    MARCO,
    GOLF_ROLE,
    OPENING_POSTED,
    PRO,
    PRO_ROLE,
    RACED_CALL,
    SEASON_ABORT_KIND,
    SEASON_CANCEL_KIND,
    SEASON_COMPLETE_KIND,
    SEASON_ID,
    SERVER_ID,
    SHEET_POSTED,
    SIGNING_UP,
    STANDINGS_POSTED,
    SUBMISSION_CHANNEL,
    TEST_DRIVER,
    UNASSIGNED,
    WIND_DOWN_KIND,
    accept_session,
    approved_unplaced,
    backup_saved,
    cancel_season,
    complete_season,
    driver_state,
    notices_handed,
    ongoing_league,
    opening_posts_up,
    open_submission,
    posted_forecast,
    profile_id,
    removed_jobs,
    reply,
    round_id,
    season_end_changes,
    signing_up,
    tables_posted,
    window_open,
    whole_call_posted,
    wizard_state,
    wizards_recovered,
    _refusing_delete,
)


PRO_CH, AM_CH = DIVISIONS[PRO][3], DIVISIONS[AM][3]
R2, R3, R4 = round_id(PRO, 2), round_id(PRO, 3), round_id(PRO, 4)
#: The message Am's calendar was posted as, where `_am_calendar_posted` says so.
AM_CALENDAR_MESSAGE = 6002
CANCELLED = "✅ Season cancelled."
SUCCESS = "`Admin` (`<@77>`) | /season cancel | Success"
#: What opens the line of a cancellation whose last save was discarded.
INCOMPLETE = "`Admin` (`<@77>`) | /season cancel | Incomplete"
REFUSAL = "⛔ `/season cancel` refused for `Admin` (`<@77>`) — "
NOT_NOTIFIED = "⚠️ **Not notified**"
NOT_EVERYTHING = "⚠️ **Not everything could be done**"
ACK = (
    "⏳ Cancelling season 3. This message will be updated when it is done; if it takes longer, "
    "the log channel will say so. It begins with job #"
)
NO_SEASON = "❌ There is no season to cancel."
ONLY_ONCE_OPEN = (
    "❌ `/season cancel` is available only once the season's signup window has opened. Until then "
    "the season is abandoned with `/season abort`."
)
NOT_ONGOING = (
    "❌ Every division of this season is done. Complete it with `/season complete` instead."
)
AMENDED = (
    "❌ Cannot cancel the season — round 2 of **Pro** is being amended in <#8200>. Finish or "
    "cancel it first: cancelling writes every driver's history from the standings, which would "
    "carry its corrections before they are approved."
)



def _accepted(number: int) -> str:
    return (f"❌ Cannot cancel the season — results have already been accepted in the submission "
            f"channel of round {number} of **Pro** (<#{SUBMISSION_CHANNEL}>), and cancelling "
            f"would lose them.")


UNARM_DISCARDED = "Nothing was cancelled: season 3 stands as it was. Run `/season cancel` again."
CANNOT_DISCARD = (
    "⛔ This job can't be discarded: without it the rounds of season 3 would be left with no "
    "timed work, neither cancelled nor ever run. Fix what stopped it and press **Retry**."
)
#: How a discarded calendar repost is named once the season is cancelled (W1).
CALENDAR_DISCARDED = (
    "**Pro** — calendar: the calendar could not be posted, and a league admin discarded it; no "
    "command posts it again now the season is cancelled; the earlier calendar stands, to delete "
    "by hand if it should not"
)
END_DISCARDED = (
    "Season 3's divisions and rounds are cancelled, but the season itself is not: the save that "
    "records its end was discarded. Run `/season cancel` again to finish it; if the season has "
    "since moved to pending completion, complete it with `/season complete`."
)
ROLES_KEPT = (
    "<@101> — their roles of season 3 could not be taken back. Remove their division and team "
    "roles and the driver role by hand."
)
NOTICE_DISCARDED = f"<@{SIGNING_UP}> — their signup channel was closed without its notice"
WINDOW_OPEN = (
    "The signup window could not be closed. Close it with `/signup close`. "
    "Where a close time is still to come, run `/signup close-time cancel` first, and where a "
    "season's end or wind-down is still on the queue, let it finish first, as `/signup close` "
    "is refused until then."
)
FORECASTS_KEPT = (
    "The forecasts posted under test mode could not be cleared. Delete them by hand from each "
    "forecast channel."
)
SIGNUP_KEPT = f"<@{SIGNING_UP}> — their signup channel could not be closed. Delete it by hand."
DRIVER_ROLE_KEPT = (
    f"<@{UNASSIGNED}> — the driver role could not be taken back. Remove it by hand."
)
CHECKIN_R3 = (
    "\n  check-in, Pro, Round 3 (Silverstone):"
    "\n    accepted: `<@101>`"
    "\n    tentative: none"
    "\n    declined: none"
    "\n    no answer: `<@102>`"
)
#: Each module's notice of a season's cancellation, in the season's words.
SEASON_CHECKIN = (
    "📢 **Season Cancelled**\nThe season has been cancelled. There are no further check-ins to "
    "answer."
)
SEASON_FORECAST = "📢 **Season Cancelled**\nNo further weather forecasts will be posted this season."
SEASON_RESULTS = "📢 **Season Cancelled**\nNo further results will be posted this season."
#: 2.11's refusal, for each other kind of a season's end in hand.
IN_HAND = {
    SEASON_COMPLETE_KIND: (
        {"season_id": SEASON_ID, "season_number": 3},
        "⏳ Season 3 is being completed (job #{job}), so this cannot be done until that is "
        "finished. If it has stopped, press Retry or Discard on its notice in the log channel.",
    ),
    SEASON_ABORT_KIND: (
        {"season_id": SEASON_ID},
        "⏳ The season being set up is being abandoned (job #{job}), so this cannot be done until "
        "that is finished. If it has stopped, press Retry or Discard on its notice in the log "
        "channel.",
    ),
}
ALREADY = (
    "⏳ Season 3 is already being cancelled (job #{job}). If it has stopped, press Retry or "
    "Discard on its notice in the log channel."
)
#: Every channel a division's notices and calendar are posted in.
_POSTS = tuple(cid for chans in (PRO_CH, AM_CH)
               for cid in (chans.checkin, chans.forecast, chans.results, chans.calendar))


# ── Helpers ─────────────────────────────────────────────────────────────────────────


async def _asked(league: Any) -> Any:
    interaction = await cancel_season(league)
    assert not league.errors, league.errors
    return interaction


async def _change(league: Any) -> dict[str, Any]:
    rows = await season_end_changes(league, SEASON_CANCEL_KIND)
    assert len(rows) == 1, rows
    return rows[0]


async def _jobs(league: Any) -> list[dict[str, Any]]:
    """The cancellation's jobs, in order, each with its payload read back."""
    jobs = await step_rows(league.db_path, (await _change(league))["id"])
    for job in jobs:
        job["payload"] = json.loads(job["payload"] or "{}")
    return jobs


def _who(job: dict[str, Any]) -> tuple[str, int | None]:
    payload = job["payload"]
    key = payload.get("user_id", payload.get("division_id"))
    return job["name"], int(key) if key is not None else None


async def _names(league: Any) -> list[tuple[str, int | None]]:
    return [_who(job) for job in await _jobs(league)]


async def _run_through(league: Any, name: str, key: int | None = None) -> None:
    """Run the queue a job at a time until the cancellation's job *name* (for *key*) is done."""
    for _ in range(200):
        if any(_who(job) == (name, key) if key is not None else job["name"] == name
               for job in await _jobs(league) if job["done_at"]):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"the cancellation's job {name} never finished: {await _jobs(league)}")


async def _stopped_at(league: Any) -> tuple[str, int | None] | None:
    job = await stopped_job(league.db_path)
    if job is None:
        return None
    job["payload"] = json.loads(job["payload"] or "{}")
    return _who(job)


async def _stopped_name(league: Any) -> str | None:
    job = await stopped_job(league.db_path)
    return job["name"] if job else None


async def _status(league: Any) -> str:
    return (await league.season())["status"]


async def _divisions(league: Any) -> dict[int, str]:
    rows = await league.rows("SELECT id, status FROM divisions WHERE season_id = ?", SEASON_ID)
    return {row["id"]: row["status"] for row in rows}


async def _rounds(league: Any) -> dict[int, str]:
    rows = await league.rows("SELECT id, status FROM rounds WHERE division_id IN (?, ?)", PRO, AM)
    return {row["id"]: row["status"] for row in rows}


async def _history(league: Any) -> list[tuple[str, str, int]]:
    rows = await league.rows(
        "SELECT discord_user_id, division_name, cancelled FROM driver_history_entries "
        "WHERE season_number = 3 ORDER BY discord_user_id, division_name"
    )
    return [(row["discord_user_id"], row["division_name"], row["cancelled"]) for row in rows]


async def _test_mode(league: Any) -> int:
    return (await league.rows("SELECT test_mode_active FROM server_configs"))[0][
        "test_mode_active"
    ]


async def _closed(league: Any) -> dict[int, int]:
    rows = await league.rows("SELECT round_id, closed FROM round_submission_channels")
    return {row["round_id"]: row["closed"] for row in rows}


def _log_lines(league: Any) -> list[str]:
    return list(league.bot.log_channel.sent)


def _success_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if SUCCESS in line]


def _incomplete_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if INCOMPLETE in line]


def _refusal_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if line.startswith("⛔ ")]


def _bullets(text: str, heading: str) -> list[str]:
    """The bullets of the reply's section under *heading*, in order, up to the next heading."""
    assert heading in text, text
    section = text.split(heading, 1)[1].split("\n⚠️ ", 1)[0]
    return [line.strip()[2:] for line in section.splitlines() if line.strip().startswith("- ")]


def _not_notified(text: str) -> list[str]:
    return _bullets(text, NOT_NOTIFIED)


def _not_done(text: str) -> list[str]:
    return _bullets(text, NOT_EVERYTHING)


def _logged(text: str) -> str:
    """*text* as the log channel carries it: every mention in backticks, naming without
    notifying."""
    return re.sub(r"(<@&?\d+>)", r"`\1`", text)


def _posted(league: Any) -> list[list[str]]:
    return [league.texts(cid) for cid in _POSTS]


def _modules() -> list[Any]:
    found = []
    for name in ("leaguebot.__main__",
                 "leaguebot.core.services.seasons.season_service",
                 "leaguebot.core.services.seasons.season_end_service",
                 "leaguebot.core.services.seasons.season_lifecycle_service",
                 "leaguebot.core.services.seasons.season_end_changes",
                 "leaguebot.core.services.cancellations.cancellation_changes",
                 "leaguebot.core.services.test_mode.test_mode_service",
                 "leaguebot.core.services.test_mode.test_roster_service",
                 "leaguebot.weather.services.forecast_cleanup_service"):
        try:
            found.append(importlib.import_module(name))
        except ImportError:
            continue
    return found


def _failing(name: str) -> ExitStack:
    """*name* raises, as a fault of the database would, wherever core or the change type keeps
    it."""
    stack = ExitStack()
    new = AsyncMock(side_effect=RuntimeError("disk I/O error"))
    for module in _modules():
        if hasattr(module, name):
            stack.enter_context(patch.object(module, name, new))
    return stack


def _flush_failing(monkeypatch: Any, failing: dict[str, bool]) -> None:
    """Weather's reading of the forecasts posted under test mode (`forecast_deletes`, which
    plans a delete job for each), which the season end's `flush_forecasts` job makes, raises
    while *failing* says so; patched before the league is built, in every module that holds
    it, so the builder's hook reaches it however it binds it."""
    from leaguebot.weather.services import forecast_changes, forecast_cleanup_service

    reading = forecast_cleanup_service.forecast_deletes
    raising = _raising_while(failing, reading)
    for module in [*_modules(), forecast_changes]:
        if getattr(module, "forecast_deletes", None) is reading:
            monkeypatch.setattr(module, "forecast_deletes", raising)


def _raising_while(failing: dict[str, bool], reading: Any) -> Any:
    """*reading*, raising as a fault of the database would while *failing* says so."""

    async def _read(*args: Any, **kwargs: Any) -> Any:
        if failing["now"]:
            raise RuntimeError("the forecasts could not be read")
        return await reading(*args, **kwargs)

    return _read


def _unarming_fails(league: Any) -> None:
    league.bot.round_jobs.cancel_rounds = MagicMock(
        side_effect=RuntimeError("the job store is locked")
    )


def _unarming_works(league: Any) -> None:
    def _cancel_rounds(round_ids: Any, **_kwargs: Any) -> dict[int, list[str]]:
        league.unarmed.extend(round_ids)
        return {rid: removed_jobs(rid) for rid in round_ids}

    league.bot.round_jobs.cancel_rounds = MagicMock(side_effect=_cancel_rounds)


async def _formers(league: Any, *user_ids: int) -> None:
    """Each of *user_ids* is a former driver, so that the driver pass keeps them."""
    for user_id in user_ids:
        await league.write(
            "UPDATE driver_profiles SET former_driver = 1 WHERE discord_user_id = ?", str(user_id)
        )


async def _awaiting_results(league: Any, rid: int) -> None:
    await league.write(
        "UPDATE rounds SET status = 'AWAITING_RESULTS', scheduled_at = ? WHERE id = ?",
        (league.clock.now - timedelta(hours=2)).astimezone(timezone.utc).isoformat(), rid,
    )


async def _empty_submission(league: Any) -> None:
    """Pro's round 3 waits for its results, its submission open in 690 with nothing accepted."""
    await _awaiting_results(league, R3)
    await open_submission(league, R3)


async def _am_calendar_posted(league: Any) -> None:
    await league.write("UPDATE divisions SET calendar_message_ids = ? WHERE id = ?",
                       json.dumps([AM_CALENDAR_MESSAGE]), AM)
    league.channel(AM_CH.calendar).seed(AM_CALENDAR_MESSAGE, "Am's calendar")


async def _amendment_open(league: Any) -> None:
    await league.write(
        "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at) "
        "VALUES (?, 8200, '[\"FEATURE_RACE\"]', ?)",
        R2, league.clock.now.isoformat(),
    )


async def _seed_change(league: Any, kind: str, payload: dict[str, Any], *,
                       stopped: bool) -> int:
    """A change of *kind* with *payload* waiting on the queue, its first job not done, stopping
    the queue where *stopped*; behind an earlier change of three jobs long done, so that the
    job's number and its change's id differ. Gives the job's number."""
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES ('hub.refresh', 'hub.refresh', '{}', 'BOT', 'DONE', 'refreshing the hub')"
        )
        for position in range(3):
            await db.execute(
                "INSERT INTO queued_change_steps (change_id, position, name, done_at) "
                "VALUES (?, ?, 'refresh', '2026-10-05T11:00:00+00:00')",
                (cursor.lastrowid, position),
            )
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES (?, ?, ?, 'MEMBER', 'QUEUED', 'a change of the test')",
            (kind, f"{kind}:{json.dumps(payload, sort_keys=True)}", json.dumps(payload)),
        )
        change_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, payload, tries, "
            "failing_since, last_failure) VALUES (?, 0, 'first', '{}', ?, ?, ?)",
            (change_id, 1 if stopped else 0,
             "2026-10-05T12:00:00+00:00" if stopped else None,
             "OperationalError" if stopped else None),
        )
        job = cursor.lastrowid
        await db.commit()
    assert job is not None and job != change_id
    return job


def _forbidden() -> discord.HTTPException:
    return http_error(discord.Forbidden, status=403, text="Missing Permissions")


# ── Defect 5, and the cancellation's windows ────────────────────────────────────────


async def test_a_signup_window_that_cannot_be_closed_stops_the_queue(tmp_path):
    """The signup window is open and the cancellation queued; recording the window closed fails.
    The queue stops at `post_closed`, whose record writes the window's close, with the season
    still active, the window open and nothing written to its history; retried, the window closes
    and the season is cancelled."""
    league = await ongoing_league(tmp_path, signups_open=True)
    league.close_fails = RuntimeError("the window could not be recorded closed")
    await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("post_closed", None)
    assert await _status(league) == "ACTIVE"
    assert await window_open(league)
    assert await _history(league) == []

    league.close_fails = None
    await retry_job(league.bot)
    assert not await window_open(league)
    assert await _status(league) == "CANCELLED"


@pytest.mark.parametrize("where", [
    pytest.param("the flush"),
    pytest.param("the switch-off"),
])
async def test_test_mode_that_cannot_be_switched_off_stops_the_queue(tmp_path, monkeypatch, where):
    failing = {"now": where == "the flush"}
    if where == "the flush":
        _flush_failing(monkeypatch, failing)
    league = await ongoing_league(tmp_path, test_mode=True)
    await _asked(league)

    if where == "the flush":
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("flush_forecasts", None)
    else:
        with _failing("switch_test_mode_off_on"):
            await run_queue(league.bot)
        assert await _stopped_at(league) == ("end", None)
    assert await _status(league) == "ACTIVE"
    assert await _history(league) == []
    assert await driver_state(league, TEST_DRIVER) == "ASSIGNED"
    assert await _test_mode(league) == 1

    failing["now"] = False
    await retry_job(league.bot)
    assert await _status(league) == "CANCELLED"
    assert await driver_state(league, TEST_DRIVER) == "NOT_SIGNED_UP"
    assert await _test_mode(league) == 0


async def test_a_role_discord_will_not_take_back_stops_the_queue_and_once_discarded_is_named(
    tmp_path,
):
    league = await ongoing_league(tmp_path, attendance=True, held=True)
    league.revoke_fails[LIAM] = _forbidden()
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("revoke_roles", LIAM)
    assert league.texts(PRO_CH.checkin)
    assert await _status(league) == "ACTIVE"
    assert await _history(league) == []

    del league.revoke_fails[LIAM]
    await discard_job(league.bot)
    assert await _status(league) == "CANCELLED"
    assert CANCELLED in reply(interaction)
    assert ROLES_KEPT in _not_done(reply(interaction))
    [line] = _success_lines(league)
    assert f"  not done: {_logged(ROLES_KEPT)}" in line


async def test_a_notice_discord_refuses_stops_the_queue_and_once_discarded_is_named_not_notified(
    tmp_path,
):
    league = await ongoing_league(tmp_path, weather=True, held=True)
    league.channel(PRO_CH.forecast).send_fails = _forbidden()
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("notify_forecast", PRO)
    assert league.revoked == {}
    assert await _status(league) == "ACTIVE"

    await discard_job(league.bot)

    named = ("**Pro** — forecast channel: the notice could not be posted, and a league admin "
             "discarded it")
    assert CANCELLED in reply(interaction)
    assert named in _not_notified(reply(interaction))
    assert len(league.texts(PRO_CH.results)) == 1
    [line] = _success_lines(league)
    assert f"\n  not notified: {named}" in line
    assert await _status(league) == "CANCELLED"


async def test_a_notice_channel_deleted_stops_the_queue_and_goes_through_once_it_is_set_again(
    tmp_path,
):
    league = await ongoing_league(tmp_path, attendance=True)
    league.remove_channel(PRO_CH.checkin)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("notify_checkin", PRO)
    assert await _status(league) == "ACTIVE"

    league.restore_channel(PRO_CH.checkin)
    await retry_job(league.bot)

    assert len(league.texts(PRO_CH.checkin)) == 1
    assert CANCELLED in reply(interaction)
    assert NOT_NOTIFIED not in reply(interaction)
    assert await _status(league) == "CANCELLED"


async def test_a_call_message_discord_will_not_delete_stops_the_queue_keeping_the_call_s_record(
    tmp_path,
):
    league = await ongoing_league(tmp_path, attendance=True)
    league.undeletable.add(CALL_MESSAGES[1])
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_name(league) == "take_down_call"
    assert len(await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3)) == 1

    league.undeletable.clear()
    await retry_job(league.bot)

    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", R3) == []
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CH.checkin).messages)
    assert CANCELLED in reply(interaction)
    assert await _status(league) == "CANCELLED"


async def test_a_calendar_discord_refuses_stops_the_queue_and_puts_nothing_on_the_old_retry_queue(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    league.channel(PRO_CH.calendar).send_fails = _forbidden()
    interaction = await _asked(league)

    await run_queue(league.bot)

    assert await _stopped_at(league) == ("post_calendar", PRO)
    assert await league.rows("SELECT * FROM pending_messages") == []
    assert _success_lines(league) == []

    league.channel(PRO_CH.calendar).send_fails = None
    await retry_job(league.bot)
    assert len(league.texts(PRO_CH.calendar)) == 1
    assert CANCELLED in reply(interaction)


async def test_a_discarded_calendar_repost_says_no_command_posts_it_again_once_the_season_is_cancelled(
    tmp_path,
):
    """Discord refuses Pro's calendar repost during a season cancel, and a league admin discards
    it. The season ends cancelled, so `/division calendar-sync` would be refused: the reply and
    the success line say no command posts it again and the earlier calendar stands."""
    league = await ongoing_league(tmp_path)
    league.channel(PRO_CH.calendar).send_fails = _forbidden()
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("post_calendar", PRO)
    await discard_job(league.bot)

    assert CANCELLED in reply(interaction)
    assert CALENDAR_DISCARDED in _not_notified(reply(interaction))
    [line] = _success_lines(league)
    assert f"\n  not notified: {CALENDAR_DISCARDED}" in line
    assert await _status(league) == "CANCELLED"


#: How a discarded calendar repost is named once the season's end was discarded as well: the
#: season is not cancelled, so `/division calendar-sync` still posts it (W1; core specification
#: [COR-CAL-023]).
CALENDAR_DISCARDED_NOT_ENDED = (
    "**Pro** — calendar: the calendar could not be posted, and a league admin discarded it; run "
    "`/division calendar-sync` while the season is still being raced"
)


async def test_a_discarded_calendar_repost_is_named_when_the_season_s_end_is_discarded_too(
    tmp_path,
):
    """Discord refuses Pro's calendar repost during a season cancel, and a league admin discards
    it; the save recording the season's end then fails, and the admin discards that too. Season 3
    is not cancelled, and running `/season cancel` again tells no division twice, so the reply
    and a line in the log channel both name the discarded calendar with `/division
    calendar-sync`, which still works."""
    league = await ongoing_league(tmp_path)
    league.channel(PRO_CH.calendar).send_fails = _forbidden()
    interaction = await _asked(league)

    with _failing("cancel_season_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("post_calendar", PRO)
        await discard_job(league.bot)
        assert await _stopped_at(league) == ("end", None)
        await discard_job(league.bot)

    assert END_DISCARDED in reply(interaction)
    assert CALENDAR_DISCARDED_NOT_ENDED in _not_notified(reply(interaction))
    assert any(
        f"\n  not notified: {CALENDAR_DISCARDED_NOT_ENDED}" in line for line in _log_lines(league)
    ), _log_lines(league)
    assert await _status(league) == "ACTIVE"


@pytest.mark.parametrize("ended", [
    pytest.param(True, id="the season ended"),
    pytest.param(False, id="the last save discarded too"),
])
@pytest.mark.parametrize("in_parts, refused", [
    pytest.param(False, 8101, id="a forecast in one message"),
    pytest.param(True, 8100, id="the earlier part of a forecast in two"),
    pytest.param(True, 8101, id="the last part of a forecast in two"),
])
async def test_a_discarded_deletion_of_a_forecast_is_named_once(
    tmp_path, in_parts, refused, ended,
):
    """Weather is on and test mode off. Pro's round 3 has its Phase 1 forecast up: as 8101 alone,
    or in two messages, 8100 then 8101. Discord refuses to delete 8101, or in two messages the
    earlier 8100 or the last, 8101. The season is cancelled, the queue stops at that deletion, and
    a league admin discards it. The season ends cancelled; or its last save fails and is discarded
    too, leaving it not cancelled. Either way what still stands is named once, under Not notified,
    with its link, in the reply and in the closing line (Success, or Incomplete), and never again
    as something not done: the one message, or both where the last of two was refused, the earlier
    one never having been tried."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    earlier_refused = refused == 8100
    link = f"https://discord.com/channels/{SERVER_ID}/{PRO_CH.forecast}/8101"
    standing = "1 message"
    if in_parts:
        if earlier_refused:
            link = f"https://discord.test/{PRO_CH.forecast}/8100"
        else:
            standing = "2 messages"
            link = f"https://discord.com/channels/{SERVER_ID}/{PRO_CH.forecast}/8100, {link}"
        await league.write(
            "UPDATE forecast_messages SET message_ids = '[8100, 8101]' WHERE message_id = 8101"
        )
        forecast = league.channel(PRO_CH.forecast)
        forecast.seed(8100, "Phase 1 forecast, first part")
        _refusing_delete(league, forecast.messages[8100])
    league.undeletable.add(refused)
    interaction = await _asked(league)

    with nullcontext() if ended else _failing("cancel_season_on"):
        await run_queue(league.bot)
        assert await _stopped_name(league) == (
            "delete_forecast_part" if earlier_refused else "delete_forecast")
        await discard_job(league.bot)
        if not ended:
            assert await _stopped_at(league) == ("end", None)
            await discard_job(league.bot)

    assert await _stopped_at(league) is None
    assert await _status(league) == ("CANCELLED" if ended else "ACTIVE")
    named = (f"**Pro** — forecast: {standing} could not be deleted and must be removed by hand "
             f"({link})")
    told = reply(interaction)
    assert (CANCELLED if ended else END_DISCARDED) in told
    assert _not_notified(told).count(named) == 1
    assert NOT_EVERYTHING not in told
    [line] = _success_lines(league) if ended else _incomplete_lines(league)
    assert line.count(f"\n  not notified: {named}") == 1
    assert "not done:" not in line


async def test_a_driver_s_roles_not_taken_back_are_named_when_the_season_s_end_is_discarded_too(
    tmp_path,
):
    """The drivers hold their roles. The season is cancelled, Discord refuses to take back
    Liam's, and a league admin discards the job; the save recording the season's end then fails,
    and is discarded too. The season is not cancelled, and the reply, under Not everything could
    be done, and the log's Incomplete line name Liam's roles to remove by hand."""
    league = await ongoing_league(tmp_path, held=True)
    league.revoke_fails[LIAM] = _forbidden()
    interaction = await _asked(league)

    with _failing("cancel_season_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("revoke_roles", LIAM)
        await discard_job(league.bot)
        assert await _stopped_at(league) == ("end", None)
        await discard_job(league.bot)

    assert await _status(league) == "ACTIVE"
    assert END_DISCARDED in reply(interaction)
    assert _not_done(reply(interaction)) == [ROLES_KEPT]
    [line] = _incomplete_lines(league)
    assert line.count(f"\n  not done: {_logged(ROLES_KEPT)}") == 1


async def test_the_check_in_of_a_round_called_off_is_written_when_the_season_s_end_is_discarded(
    tmp_path,
):
    """Pro's round 3, not yet run, has its check-in call up. The season is cancelled and the call
    comes down; then the save recording the season's end fails, and a league admin discards it,
    the only job discarded. The log's Incomplete line carries round 3's check-in, which no later
    cancellation could write, its call being gone."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _asked(league)

    with _failing("cancel_season_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("end", None)
        await discard_job(league.bot)

    assert await _status(league) == "ACTIVE"
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CH.checkin).messages)
    [line] = _incomplete_lines(league)
    assert line.count(CHECKIN_R3) == 1


async def test_a_submission_channel_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await _empty_submission(league)
    league.channel(SUBMISSION_CHANNEL).delete_fails = _forbidden()
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_name(league) == "delete_channel"
    assert await _closed(league) == {R3: 1}
    assert await _divisions(league) == {PRO: "CANCELLED", AM: "CANCELLED"}
    assert await _status(league) == "ACTIVE"

    await discard_job(league.bot)

    named = (f"**Pro** — results submission channel of round 3: it could not be deleted, and a "
             f"league admin discarded it; delete <#{SUBMISSION_CHANNEL}> by hand")
    assert CANCELLED in reply(interaction)
    assert named in _not_notified(reply(interaction))
    [line] = _success_lines(league)
    assert f"\n  not notified: {named}" in line
    assert await _status(league) == "CANCELLED"


async def test_a_stop_part_way_is_finished_on_restart_telling_nobody_twice(tmp_path):
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await _asked(league)
    await _run_through(league, "notify_checkin", AM)

    await league.restart()
    await run_queue(league.bot)

    for chans in (PRO_CH, AM_CH):
        assert len(league.texts(chans.checkin)) == 1
        assert len(league.texts(chans.forecast)) == 1
        assert len(league.texts(chans.results)) == 1
    assert len(league.texts(PRO_CH.calendar)) == 1
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CH.checkin).messages)
    assert await _status(league) == "CANCELLED"
    assert len(_success_lines(league)) == 1


async def test_the_admin_is_told_at_once_naming_the_job_and_the_reply_is_updated(tmp_path):
    league = await ongoing_league(tmp_path)
    interaction = await _asked(league)

    assert acknowledgement(interaction).startswith(ACK)
    interaction.response.defer.assert_not_awaited()
    assert await _status(league) == "ACTIVE"
    assert await _divisions(league) == {PRO: "ACTIVE", AM: "ACTIVE"}

    await run_queue(league.bot)
    assert CANCELLED in reply(interaction)


async def test_nothing_is_announced_until_the_cancellation_is_recorded(tmp_path):
    league = await ongoing_league(tmp_path, weather=True, attendance=True, held=True)
    await _asked(league)

    with _failing("cancel_season_divisions_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("apply", None)

    assert _posted(league) == [[]] * len(_POSTS)
    assert set(CALL_MESSAGES) <= set(league.channel(PRO_CH.checkin).messages)
    assert league.revoked == {}
    assert await _divisions(league) == {PRO: "ACTIVE", AM: "ACTIVE"}
    assert await _history(league) == []


async def test_the_history_the_driver_pass_test_mode_and_the_season_s_cancellation_are_saved_together(
    tmp_path,
):
    league = await ongoing_league(tmp_path, test_mode=True)
    await _formers(league, LIAM)
    await _asked(league)

    with _failing("cancel_season_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("end", None)
    assert await _divisions(league) == {PRO: "CANCELLED", AM: "CANCELLED"}
    assert await _history(league) == []
    for user_id in (LIAM, MARCO, CONOR, TEST_DRIVER):
        assert await driver_state(league, user_id) == "ASSIGNED"
    assert await _test_mode(league) == 1
    assert await _status(league) == "ACTIVE"

    await retry_job(league.bot)
    assert ("101", "Pro", 1) in await _history(league)
    assert await driver_state(league, LIAM) == "NOT_SIGNED_UP"
    assert await driver_state(league, MARCO) is None
    assert await driver_state(league, TEST_DRIVER) == "NOT_SIGNED_UP"
    assert await _test_mode(league) == 0
    assert await _status(league) == "CANCELLED"


REARM_KIND = "season.round.rearm"
REARMING_ROUNDS = (
    "The timed work of its rounds still to be run, removed for the cancellation, is being armed "
    "again as it stood: round 3 in **Pro**, round 4 in **Pro**, round 1 in **Am**, round 2 in "
    "**Am**, round 3 in **Am**, round 4 in **Am**."
)


async def test_a_session_accepted_after_the_check_is_refused_by_the_first_save_writing_nothing(
    tmp_path,
):
    """Attendance on. Pro's round 1 is final and round 2 awaits its report verdicts; round 3 awaits
    its results, its submission open with nothing accepted; Pro's round 4 and Am's four rounds are
    still to be run. `/season cancel` passes its check, but removing the timed work fails and stops
    the queue; meanwhile round 3's submission accepts a session. Retried, the removal goes through
    and the first save refuses, naming round 3, and writes nothing. Each round still to
    be run or awaiting its results is armed again by a change of its own, the reply naming each in
    order of tier and round; Pro's rounds 1 and 2 have their clean-ups armed again alone; no
    season-end job is armed."""
    league = await ongoing_league(tmp_path, attendance=True)
    await _empty_submission(league)
    interaction = await _asked(league)
    round_jobs = league.bot.round_jobs
    unarming_one = round_jobs.cancel_round
    round_jobs.cancel_round = MagicMock(side_effect=RuntimeError("the job store is locked"))
    _unarming_fails(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == ("unarm", None)
    await accept_session(league, R3)
    before = await _rounds(league)

    round_jobs.cancel_round = unarming_one
    _unarming_works(league)
    await retry_job(league.bot)

    assert _accepted(3) in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert await _divisions(league) == {PRO: "ACTIVE", AM: "ACTIVE"}
    assert await _rounds(league) == before
    assert await _closed(league) == {R3: 0}
    assert [cid for kind, cid, _ in league.events if kind == "delete_channel"] == []
    assert _posted(league) == [[]] * len(_POSTS)
    assert await _status(league) == "ACTIVE"
    assert REARMING_ROUNDS in reply(interaction)
    assert "\n  timed work being armed again: round 3 in Pro, round 4 in Pro, round 1 in Am" in (
        _refusal_lines(league)[0])
    rearmings = [row for row in await change_rows(league.db_path) if row["kind"] == REARM_KIND]
    assert [row["state"] for row in rearmings] == ["DONE"] * len(rearmings)
    payloads = [json.loads(row["payload"]) for row in rearmings]
    still_to_run = [round_id(PRO, 3), round_id(PRO, 4)] + [round_id(AM, n) for n in range(1, 5)]
    raced = [round_id(PRO, 1), round_id(PRO, 2)]
    assert sorted(p["round_id"] for p in payloads if not p.get("cleanups_only")) == sorted(
        still_to_run)
    assert sorted(p["round_id"] for p in payloads if p.get("cleanups_only")) == sorted(raced)
    armed_whole = {rid for which, ids in league.armed if which != "cleanups" for rid in ids}
    assert armed_whole == set(still_to_run)
    assert {rid for which, ids in league.armed if which == "cleanups" for rid in ids} == set(raced)
    assert not [call for call in league.bot.round_jobs.method_calls
                if call[0].startswith("schedule") and "season_end" in call[0]]


@pytest.mark.parametrize("how", [
    pytest.param("waiting", id="waiting behind a stopped job"),
    pytest.param("stopped", id="stopped at its own job"),
])
async def test_a_second_cancellation_is_refused_at_once_naming_the_job(tmp_path, how):
    league = await ongoing_league(tmp_path)
    if how == "waiting":
        await _seed_change(league, "hub.refresh", {}, stopped=True)
        await _asked(league)
        job = next(j["id"] for j in await _jobs(league) if j["done_at"] is None)
    else:
        _unarming_fails(league)
        await _asked(league)
        await run_queue(league.bot)
        job = (await stopped_job(league.db_path))["id"]
    refusals = len(_refusal_lines(league))

    second = await _asked(league)

    assert reply(second) == ALREADY.format(job=job)
    assert len(_refusal_lines(league)) == refusals + 1
    assert len(await season_end_changes(league)) == 1


# ── The checks ──────────────────────────────────────────────────────────────────────


async def _nothing(_league: Any) -> None:
    return None


async def _no_season(league: Any) -> None:
    await league.write("UPDATE seasons SET status = 'COMPLETED' WHERE id = ?", SEASON_ID)


async def _pending_completion(league: Any) -> None:
    await league.write("UPDATE seasons SET stage = 'PENDING_COMPLETION' WHERE id = ?", SEASON_ID)


async def _session_accepted(league: Any) -> None:
    await _empty_submission(league)
    await accept_session(league, R3)


async def _round_in_review(league: Any) -> None:
    await open_submission(league, R2)
    await league.write(
        "UPDATE round_submission_channels SET in_penalty_review = 1 WHERE round_id = ?", R2
    )
    await accept_session(league, R2)


def _setting_up(stage: str) -> Any:
    """The season is still being set up, its placements never confirmed, and stands at *stage*,
    before its signup window first opens."""
    async def _set(league: Any) -> None:
        await league.write("UPDATE seasons SET status = 'SETUP', stage = ? WHERE id = ?",
                           stage, SEASON_ID)
    return _set


#: Each refusal at the command, before any panel is offered: what sets it up, and today's reply.
_PRESS_REFUSALS = {
    "no season": (_no_season, NO_SEASON),
    "a season in configuration": (_setting_up("CONFIGURATION"), ONLY_ONCE_OPEN),
    "a season waiting for its signups": (_setting_up("WAITING"), ONLY_ONCE_OPEN),
    "pending completion": (_pending_completion, NOT_ONGOING),
    "an amendment open": (_amendment_open, AMENDED),
    "an accepted submission": (_session_accepted, _accepted(3)),
    "a round in its review": (_round_in_review, _accepted(2)),
}


@pytest.mark.parametrize("case", sorted(_PRESS_REFUSALS))
async def test_the_command_is_refused_at_once_in_today_s_words(tmp_path, case):
    """`/season cancel` is refused at once, before any panel is offered, nothing asked of the
    queue and nothing touched: with no season; with the season being set up in Configuration or
    Waiting, before its signup window first opens, which is told to use `/season abort`; or for
    a season pending completion, a round being amended, or results accepted."""
    setup, text = _PRESS_REFUSALS[case]
    league = await ongoing_league(tmp_path, attendance=True)
    await setup(league)
    rounds = await _rounds(league)

    interaction = await _asked(league)

    assert not offered_a_panel(interaction)
    assert reply(interaction) == text
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert await season_end_changes(league) == []
    assert league.unarmed == []
    assert await _rounds(league) == rounds
    assert await _divisions(league) == {PRO: "ACTIVE", AM: "ACTIVE"}
    assert _posted(league) == [[]] * len(_POSTS)
    assert await _history(league) == []


async def _season_moved_on(league: Any) -> None:
    await _pending_completion(league)


async def _accept_r3(league: Any) -> None:
    await accept_session(league, R3)


#: Each refusal found when the cancellation runs: what changes while it waits, and the reply.
_RUN_REFUSALS = {
    "an amendment opened": (_amendment_open, AMENDED),
    "the season moved to pending completion": (_season_moved_on, NOT_ONGOING),
    "a session accepted": (_accept_r3, _accepted(3)),
}


@pytest.mark.parametrize("case", sorted(_RUN_REFUSALS))
async def test_a_refusal_found_when_the_cancellation_runs_updates_the_reply_and_the_queue_goes_on(
    tmp_path, case,
):
    change, text = _RUN_REFUSALS[case]
    league = await ongoing_league(tmp_path, attendance=True)
    await _empty_submission(league)
    interaction = await _asked(league)
    await change(league)

    await run_queue(league.bot)

    assert text in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert await stopped_job(league.db_path) is None
    assert (await _change(league))["state"] == "REFUSED"
    assert league.unarmed == []
    assert await _divisions(league) == {PRO: "ACTIVE", AM: "ACTIVE"}
    assert await _closed(league) == {R3: 0}
    assert _posted(league) == [[]] * len(_POSTS)
    assert await _status(league) == "ACTIVE"


async def test_a_season_moved_to_pending_completion_is_refused_by_the_end_save_writing_nothing(
    tmp_path,
):
    """The cancellation stands stopped at Pro's calendar, after its first save, and the season is
    meanwhile moved to Pending completion. Once the calendar goes through, the save recording the
    end refuses, a season pending completion being completed and never cancelled: no history is
    written, no driver is returned, and the queue goes on."""
    league = await ongoing_league(tmp_path)
    league.channel(PRO_CH.calendar).send_fails = _forbidden()
    interaction = await _asked(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == ("post_calendar", PRO)
    await _pending_completion(league)

    league.channel(PRO_CH.calendar).send_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert NOT_ONGOING in reply(interaction)
    assert CANCELLED not in reply(interaction)
    season = await league.season()
    assert (season["status"], season["stage"]) == ("ACTIVE", "PENDING_COMPLETION")
    assert await _history(league) == []
    for user_id in (LIAM, MARCO, CONOR):
        assert await driver_state(league, user_id) == "ASSIGNED"


@pytest.mark.parametrize("kind", [SEASON_COMPLETE_KIND, SEASON_ABORT_KIND])
@pytest.mark.parametrize("stopped", [False, True], ids=["waiting", "stopped"])
async def test_a_cancellation_is_refused_at_once_while_another_end_of_the_season_is_in_hand(
    tmp_path, kind, stopped,
):
    league = await ongoing_league(tmp_path)
    payload, text = IN_HAND[kind]
    job = await _seed_change(league, kind, payload, stopped=stopped)

    interaction = await _asked(league)

    assert reply(interaction) == text.format(job=job)
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(REFUSAL)
    assert await season_end_changes(league, SEASON_CANCEL_KIND) == []
    assert league.unarmed == []
    assert await _status(league) == "ACTIVE"


# ── What it does ────────────────────────────────────────────────────────────────────


async def test_the_jobs_run_in_order(tmp_path):
    league = await ongoing_league(tmp_path, weather=True, attendance=True, test_mode=True,
                                  held=True)
    await _am_calendar_posted(league)
    await _empty_submission(league)
    await _asked(league)

    await run_queue(league.bot)

    names = [name for name, _key in await _names(league)]
    jobs = [pair for pair in await _names(league) if pair[0] != "close_window"]
    assert [name for name, _key in jobs[:3]] == ["unarm", "apply", "delete_channel"]
    assert jobs[3:14] == [
        ("notify_checkin", PRO), ("take_down_call", PRO), ("notify_forecast", PRO),
        ("notify_results", PRO), ("post_calendar", PRO), ("delete_replaced", None),
        ("notify_checkin", AM), ("notify_forecast", AM), ("notify_results", AM),
        ("post_calendar", AM), ("delete_replaced", None),
    ]
    assert jobs[14:17] == [("revoke_roles", LIAM), ("revoke_roles", MARCO),
                           ("revoke_roles", CONOR)]
    assert jobs[17:19] == [("flush_forecasts", None), ("end", None)]
    assert names[-2:] == ["discard_portraits", "close"]
    between = names[names.index("end") + 1:names.index("discard_portraits")]
    assert (
        between.count("swap_test_mode_commands")
        == names.count("swap_test_mode_commands") == 1
    )
    assert set(between) <= {"signup_notice", "close_signup", "take_driver_role",
                            "swap_test_mode_commands"}
    assert "discard_backup" not in names
    assert await _status(league) == "CANCELLED"


async def test_the_save_hands_each_running_division_to_the_notices_hook(tmp_path):
    """The season is cancelled while Pro and Am are both still running. Inside the save, on the
    save's own connection, the hook the modules' notices are planned through is called once for
    each, in tier order, handed the season scope and the division: its id, name and season."""
    league = await ongoing_league(tmp_path)
    handed = notices_handed(league)
    await _asked(league)

    await run_queue(league.bot)

    assert handed == [
        ("season", {"division_id": each, "division_name": DIVISIONS[each][0],
                    "season_id": SEASON_ID}, True)
        for each in (PRO, AM)
    ]


async def test_every_round_of_every_division_loses_its_timed_work_first(tmp_path):
    league = await ongoing_league(tmp_path)
    await _asked(league)

    await _run_through(league, "unarm")
    assert sorted(league.unarmed) == sorted(await _rounds(league))
    round_jobs = league.bot.round_jobs
    assert round_jobs.cancel_rounds.call_count == 1
    assert round_jobs.cancel_rounds.call_args.kwargs.get("season_end") is True
    round_jobs.cancel_round.assert_not_called()
    round_jobs.cancel_season_end.assert_not_called()
    assert await _divisions(league) == {PRO: "ACTIVE", AM: "ACTIVE"}

    await run_queue(league.bot)
    assert (await _jobs(league))[0]["name"] == "unarm"
    assert await _status(league) == "CANCELLED"


async def test_the_unarming_reads_every_division_s_rounds_before_removing_any(tmp_path):
    """Pro's and Am's rounds are all read before any timed work is removed, and then removed in
    one call to the scheduler with the season-end job, so a read that fails part-way removes
    nothing: no round is removed on its own and the season-end job is not removed apart."""
    league = await ongoing_league(tmp_path)
    events: list[tuple[str, Any]] = []
    seasons = league.bot.season_service
    reading = seasons.get_division_rounds

    async def _read(division_id: int, *args: Any, **kwargs: Any) -> Any:
        events.append(("read", division_id))
        return await reading(division_id, *args, **kwargs)

    seasons.get_division_rounds = _read
    round_jobs = league.bot.round_jobs
    round_jobs.cancel_round = MagicMock(
        side_effect=lambda round_id, **_: events.append(("remove", [round_id]))
    )
    def _cancel_rounds(round_ids: Any, **kwargs: Any) -> dict[int, list[str]]:
        events.append(("remove", sorted(round_ids), kwargs.get("season_end")))
        return {rid: removed_jobs(rid) for rid in round_ids}

    round_jobs.cancel_rounds = MagicMock(side_effect=_cancel_rounds)
    await _asked(league)
    events.clear()

    await _run_through(league, "unarm")

    removals = [event for event in events if event[0] == "remove"]
    assert removals == [("remove", sorted(await _rounds(league)), True)]
    assert events.index(removals[0]) > max(
        i for i, event in enumerate(events) if event[0] == "read"
    )
    assert {event[1] for event in events if event[0] == "read"} == {PRO, AM}
    round_jobs.cancel_season_end.assert_not_called()


#: The job that, straight after the first save, removes the timers a round called off earlier
#: still keeps (#757).
UNARM_CALLED_OFF = "unarm_called_off"


@pytest.mark.parametrize("not_held", [
    pytest.param(False, id="called_off", marks=pytest.mark.xfail(
        strict=True, reason="#1206: a called-off round still keeps weather's Phase 1 timer")),
    pytest.param(True, id="not_held"),
])
async def test_a_season_cancelled_after_one_of_its_rounds_leaves_that_round_s_kept_timers_alone(
    tmp_path, not_held,
):
    """Pro's round 4 is already cancelled: called off by `/round cancel`, so it keeps its
    check-in call and start timers to post its notices; or ended cancelled because every session
    was entered as not held, keeping its clean-ups. The season is then cancelled. A round called
    off is left out of the removal before the first save, and its kept timers are removed by a job
    of their own straight after that save, never before it; a not-held round loses its timed work
    before the save with every other round, as today, and no such job is planned."""
    from tests.support.round_jobs import KEPT_WHEN_CALLED_OFF

    league = await ongoing_league(tmp_path)
    await league.write(
        "UPDATE rounds SET status = 'CANCELLED', not_held = ? WHERE id = ?", int(not_held), R4,
    )
    await _asked(league)

    await _run_through(league, "apply")

    first_pass = league.bot.round_jobs.cancel_rounds.call_args.args[0]
    assert league.unarmed_with == []
    every_round = sorted(await _rounds(league))
    if not_held:
        assert sorted(first_pass) == every_round
    else:
        assert sorted(first_pass) == [rid for rid in every_round if rid != R4]

    await run_queue(league.bot)

    assert await _status(league) == "CANCELLED"
    names = [job["name"] for job in await _jobs(league)]
    if not_held:
        assert UNARM_CALLED_OFF not in names
        league.bot.round_jobs.cancel_round.assert_not_called()
    else:
        assert names[:3] == ["unarm", "apply", UNARM_CALLED_OFF]
        assert league.unarmed_with == [(R4, {"only": KEPT_WHEN_CALLED_OFF})]


async def test_every_division_still_running_is_told_in_the_season_s_words(tmp_path):
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await _asked(league)

    await run_queue(league.bot)

    for chans in (PRO_CH, AM_CH):
        [checkin] = league.texts(chans.checkin)
        assert checkin.endswith(SEASON_CHECKIN)
        assert league.texts(chans.forecast) == [SEASON_FORECAST]
        assert league.texts(chans.results) == [SEASON_RESULTS]
    assert await _status(league) == "CANCELLED"


async def _am_cancelled(league: Any) -> None:
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE division_id = ?", AM)
    await league.write("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", AM)


async def _am_finished(league: Any) -> None:
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE division_id = ?", AM)
    await league.write("UPDATE divisions SET status = 'FINISHED' WHERE id = ?", AM)


def _repeats_merged(items: list[Any]) -> list[Any]:
    """*items* with each run of one item kept once: the deletions of an old post's messages
    counted as one."""
    return [item for i, item in enumerate(items) if i == 0 or items[i - 1] != item]


async def _reposted(league: Any) -> list[tuple[str, int]]:
    """Each repost job of the cancellation, in order, with the division it reposts: the sheet's
    by its division, the standings' by the round they are drawn against."""
    reposts = []
    for job in await _jobs(league):
        if job["name"] == "redraw_sheet":
            reposts.append(("redraw_sheet", int(job["payload"]["division_id"])))
        elif job["name"] == "redraw_standings":
            reposts.append(("redraw_standings", int(job["payload"]["round_id"]) // 10))
    return reposts


async def test_a_season_cancelled_reposts_each_running_division_in_order_before_end(tmp_path):
    """Every module is on, pictures off. In Pro and in Am, round 1 is raced: each division's
    standings stand in its standings channel and its attendance sheet in its attendance channel,
    and both calendars are posted. The season is cancelled. Each division in turn is told and has
    its tables posted again: its check-in notice (and in Pro the call taken down); its sheet posted
    again, then the old one deleted; its forecast note; its results note; its round 1 standings
    posted again, then the old ones deleted; then its calendar. Only then are the drivers' roles
    taken back and the season ended. Every old sheet and old standings message is gone."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await tables_posted(league, PRO)
    await tables_posted(league, AM)
    await _am_calendar_posted(league)
    await _asked(league)

    await run_queue(league.bot)

    names = _repeats_merged([name for name, _key in await _names(league)
                             if name != "close_window"])
    division_jobs = [
        "notify_checkin", "redraw_sheet", "delete_replaced", "notify_forecast", "notify_results",
        "redraw_standings", "delete_message", "post_calendar", "delete_replaced",
    ]
    assert names[:2 + 2 * len(division_jobs) + 1] == [
        "unarm", "apply", *division_jobs[:1], "take_down_call", *division_jobs[1:],
        *division_jobs,
    ]
    assert await _reposted(league) == [
        ("redraw_sheet", PRO), ("redraw_standings", PRO),
        ("redraw_sheet", AM), ("redraw_standings", AM),
    ]
    last_repost = max(i for i, name in enumerate(names) if name.startswith("redraw_"))
    assert last_repost < names.index("revoke_roles") < names.index("end")
    for division, chans in ((PRO, PRO_CH), (AM, AM_CH)):
        assert SHEET_POSTED[division] not in league.channel(chans.attendance).messages
        assert STANDINGS_POSTED[division] not in league.channel(chans.standings).messages
    assert await _status(league) == "CANCELLED"


async def test_a_season_cancelled_with_nothing_raced_reposts_each_division_s_opening_before_end(
    tmp_path,
):
    """Results and attendance are on, pictures off. No round is raced in Pro or in Am: each
    division's opening classification stands in its standings channel as two pictures, and its
    opening attendance sheet in its attendance channel. The season is cancelled. Pro's opening sheet
    is posted again, then its opening classification, then the same for Am, and only then are the
    drivers' roles taken back and the season ended. In each division one new message stands in place
    of the old sheet and one in place of the old classification, both headed "Opening
    Classification"."""
    league = await ongoing_league(tmp_path, attendance=True)
    await opening_posts_up(league, PRO)
    await opening_posts_up(league, AM)
    await _asked(league)

    await run_queue(league.bot)

    assert await _status(league) == "CANCELLED"
    jobs = await _jobs(league)
    names = [job["name"] for job in jobs]
    reposts = [(job["name"], int(job["payload"]["division_id"])) for job in jobs
               if job["name"].startswith("redraw_")]
    assert reposts == [
        ("redraw_opening_sheet", PRO), ("redraw_opening_standings", PRO),
        ("redraw_opening_sheet", AM), ("redraw_opening_standings", AM),
    ]
    last_repost = max(i for i, name in enumerate(names) if name.startswith("redraw_"))
    assert last_repost < names.index("revoke_roles") < names.index("end")
    for division, chans in ((PRO, PRO_CH), (AM, AM_CH)):
        for channel_id, old in ((chans.attendance, (SHEET_POSTED[division],)),
                                (chans.standings, OPENING_POSTED[division])):
            messages = league.channel(channel_id).messages
            assert not set(old) & set(messages)
            headed = [each for each in messages.values()
                      if "Opening Classification" in str(each.content)]
            assert len(headed) == 1, messages


async def test_a_division_cancelled_earlier_is_not_reposted_again(tmp_path):
    """Every module is on, pictures off. In Pro and in Am, round 1 is raced, each division's
    standings and attendance sheet standing; Am was cancelled earlier (its rounds 2 to 4 called
    off). The season is cancelled. Pro's sheet and standings are posted again; Am's are not, and
    its standings and sheet still stand as they were."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await tables_posted(league, PRO)
    await tables_posted(league, AM)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE division_id = ? AND id != ?",
                       AM, round_id(AM, 1))
    await league.write("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", AM)
    await _asked(league)

    await run_queue(league.bot)

    assert await _reposted(league) == [("redraw_sheet", PRO), ("redraw_standings", PRO)]
    assert SHEET_POSTED[AM] in league.channel(AM_CH.attendance).messages
    assert STANDINGS_POSTED[AM] in league.channel(AM_CH.standings).messages
    assert await _status(league) == "CANCELLED"


@pytest.mark.parametrize("how", ["cancelled", "finished"])
async def test_a_division_already_cancelled_or_finished_is_not_told(tmp_path, how):
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await _am_calendar_posted(league)
    await (_am_cancelled if how == "cancelled" else _am_finished)(league)
    await _asked(league)

    await run_queue(league.bot)

    assert [league.texts(cid) for cid in (AM_CH.checkin, AM_CH.forecast, AM_CH.results,
                                          AM_CH.calendar)] == [[], [], [], []]
    assert not [pair for pair in await _names(league)
                if pair[1] == AM and pair[0] != "revoke_roles"]
    assert league.texts(PRO_CH.checkin) and league.texts(PRO_CH.calendar)
    assert await _status(league) == "CANCELLED"


async def test_the_rounds_called_off_are_drawn_cancelled_on_each_calendar(tmp_path):
    league = await ongoing_league(tmp_path)
    await _am_calendar_posted(league)
    await _asked(league)

    await run_queue(league.bot)

    [pro] = league.texts(PRO_CH.calendar)
    [am] = league.texts(AM_CH.calendar)
    assert pro.count("— Cancelled") == 2
    assert am.count("— Cancelled") == 4
    assert await _status(league) == "CANCELLED"


async def test_a_calendar_never_posted_is_left_alone(tmp_path):
    league = await ongoing_league(tmp_path)
    interaction = await _asked(league)

    await run_queue(league.bot)

    assert league.texts(AM_CH.calendar) == []
    assert len(league.texts(PRO_CH.calendar)) == 1
    assert "calendar" not in reply(interaction)
    assert await _status(league) == "CANCELLED"


async def test_each_call_of_a_round_called_off_comes_down_and_its_check_in_is_written_beneath_the_line(
    tmp_path,
):
    league = await ongoing_league(tmp_path, attendance=True)
    await _asked(league)

    await run_queue(league.bot)

    assert [name for name, _key in await _names(league)].count("take_down_call") == 1
    assert not set(CALL_MESSAGES) & set(league.channel(PRO_CH.checkin).messages)
    assert await league.rows("SELECT * FROM rsvp_embed_messages WHERE division_id = ?", PRO) == []
    [line] = _success_lines(league)
    assert CHECKIN_R3 in line


async def test_a_raced_round_s_call_comes_down_with_its_season(tmp_path):
    """Pro, still running, has its raced round 2 awaiting its verdicts with its check-in call,
    last notice and distribution announcement up, and round 3, not yet run, with its call up. The
    season is cancelled: both calls come down, round 2's first, and the log writes round 3's
    check-in alone."""
    league = await ongoing_league(tmp_path, attendance=True)
    await whole_call_posted(league, R2, RACED_CALL)
    await _asked(league)

    await run_queue(league.bot)

    assert [job["payload"]["round_id"] for job in await _jobs(league)
            if job["name"] == "take_down_call"] == [R2, R3]
    assert not {*RACED_CALL, *CALL_MESSAGES} & set(league.channel(PRO_CH.checkin).messages)
    assert await league.rows("SELECT * FROM rsvp_embed_messages") == []
    [line] = _success_lines(league)
    assert CHECKIN_R3 in line and "check-in, Pro, Round 2" not in line
    assert await _status(league) == "CANCELLED"


async def test_each_division_s_forecast_is_deleted_after_its_own_note(tmp_path):
    """Weather is on and test mode off. Pro's round 3 has its Phase 1 forecast (8101) up and Am's
    round 1 its own (8201). The season is cancelled: each division's forecast channel is sent its
    note, then its forecast is deleted, Pro's before Am is told; neither forecast is recorded any
    longer, and the season ends cancelled."""
    league = await ongoing_league(tmp_path, weather=True)
    await posted_forecast(league, R3, 1, 8101)
    await posted_forecast(league, round_id(AM, 1), 1, 8201)
    await _asked(league)

    await run_queue(league.bot)

    told = [(kind, cid) if kind == "send" else (kind, mid) for kind, cid, mid in league.events
            if cid in (PRO_CH.forecast, AM_CH.forecast)]
    assert told == [("send", PRO_CH.forecast), ("delete", 8101),
                    ("send", AM_CH.forecast), ("delete", 8201)]
    assert await league.rows("SELECT * FROM forecast_messages") == []
    assert await _status(league) == "CANCELLED"


async def test_an_empty_open_submission_is_closed_in_the_first_save_and_its_channel_deleted_first_after_it(
    tmp_path,
):
    league = await ongoing_league(tmp_path, attendance=True)
    await _empty_submission(league)
    await _asked(league)

    await _run_through(league, "apply")
    assert await _closed(league) == {R3: 1}
    assert (await _rounds(league))[R3] == "CANCELLED"

    await run_queue(league.bot)
    names = [name for name, _key in await _names(league)]
    assert names[names.index("apply") + 1] == "delete_channel"
    first_send = next(i for i, event in enumerate(league.events) if event[0] == "send")
    deleted = [i for i, event in enumerate(league.events)
               if event[0] == "delete_channel" and event[1] == SUBMISSION_CHANNEL]
    assert len(deleted) == 1 and deleted[0] < first_send


async def test_uncommitted_placements_are_discarded(tmp_path):
    league = await ongoing_league(tmp_path)
    await league.write(
        "UPDATE driver_season_assignments SET committed = 0 WHERE driver_profile_id = ?",
        profile_id(MARCO),
    )
    await _asked(league)

    await _run_through(league, "apply")

    assert await league.rows(
        "SELECT * FROM driver_season_assignments WHERE driver_profile_id = ?", profile_id(MARCO)
    ) == []
    assert await league.rows(
        "SELECT * FROM team_seats WHERE driver_profile_id = ?", profile_id(MARCO)
    ) == []
    assert await _status(league) == "ACTIVE"


async def test_a_raced_round_awaiting_verdicts_is_made_final_before_the_driver_pass(tmp_path):
    """Pro's round 2, awaiting its verdicts, is made final in `apply`, before the driver pass, and
    handed alone, once, to the hook a round made final calls; Pro's rounds 3 and 4 and Am's four,
    which the cancellation makes CANCELLED, never are."""
    from tests.support.final_hook import recorder

    league = await ongoing_league(tmp_path)
    record, handed = recorder()
    league.bot.rounds_made_final.subscribe(record)
    await _asked(league)

    await _run_through(league, "apply")
    assert (await _rounds(league))[R2] == "FINAL"
    assert not [job for job in await _jobs(league) if job["name"] == "end" and job["done_at"]]
    assert await driver_state(league, MARCO) == "ASSIGNED"

    await run_queue(league.bot)
    rounds = await _rounds(league)
    assert rounds[R2] == "FINAL"
    assert {each for each, status in rounds.items() if status == "CANCELLED"} == {
        R3, R4, *(round_id(AM, number) for number in range(1, 5))
    }
    assert [ids for _db, ids in handed] == [[R2]]
    assert await _status(league) == "CANCELLED"


async def test_each_round_called_off_is_audited_with_the_status_it_was_cancelled_from(tmp_path):
    league = await ongoing_league(tmp_path)
    await _awaiting_results(league, R4)
    await _asked(league)

    await run_queue(league.bot)

    audits = await league.rows(
        "SELECT division_id, old_value FROM audit_entries WHERE change_type = 'round.status' "
        "AND new_value = '\"CANCELLED\"' ORDER BY id"
    )
    assert sorted(row["old_value"] for row in audits if row["division_id"] == PRO) == [
        '"AWAITING_RESULTS"', '"NOT_RUN"',
    ]
    assert [row["old_value"] for row in audits if row["division_id"] == AM] == ['"NOT_RUN"'] * 4


async def test_every_driver_gets_a_history_entry_marked_cancelled(tmp_path):
    league = await ongoing_league(tmp_path)
    await _formers(league, LIAM, CONOR)
    await _asked(league)

    await run_queue(league.bot)

    history = await _history(league)
    assert ("101", "Pro", 1) in history and ("103", "Am", 1) in history
    assert all(cancelled == 1 for _user, _division, cancelled in history)
    assert (await _change(league))["state"] == "DONE"


async def test_the_driver_pass_returns_the_drivers_and_deletes_those_who_never_raced(tmp_path):
    league = await ongoing_league(tmp_path)
    await _formers(league, LIAM)
    await _asked(league)

    await run_queue(league.bot)

    assert await driver_state(league, LIAM) == "NOT_SIGNED_UP"
    assert await driver_state(league, MARCO) is None
    assert not [row for row in await _history(league) if row[0] == str(MARCO)]
    assert await league.rows("SELECT * FROM signup_records WHERE discord_user_id = ?", str(MARCO))
    assert await league.rows("SELECT * FROM audit_entries WHERE change_type = 'DRIVER_PASS'")
    assert (await _change(league))["state"] == "DONE"
    assert await _status(league) == "CANCELLED"


async def test_test_mode_is_switched_off_and_its_saved_state_kept(tmp_path):
    league = await ongoing_league(tmp_path, test_mode=True)
    await _asked(league)

    await run_queue(league.bot)

    assert await driver_state(league, TEST_DRIVER) == "NOT_SIGNED_UP"
    assert await _test_mode(league) == 0
    assert backup_saved(league)
    assert "discard_backup" not in [name for name, _key in await _names(league)]
    assert await _status(league) == "CANCELLED"


async def test_the_roles_are_taken_back_after_the_notices(tmp_path):
    league = await ongoing_league(tmp_path, weather=True, attendance=True, held=True)
    await _am_calendar_posted(league)
    await _asked(league)

    await run_queue(league.bot)

    notices = [i for i, event in enumerate(league.events)
               if event[0] == "send" and event[1] in _POSTS]
    revokes = [i for i, event in enumerate(league.events) if event[0] == "revoke"]
    assert notices and revokes
    assert max(notices) < min(revokes)
    for user_id, roles in ((LIAM, {PRO_ROLE, ECHO_ROLE, DRIVER_ROLE}),
                           (MARCO, {PRO_ROLE, ECHO_ROLE, DRIVER_ROLE}),
                           (CONOR, {AM_ROLE, GOLF_ROLE, DRIVER_ROLE})):
        assert set(league.revoked[user_id]) == roles


async def test_a_discarded_unarming_cancels_nothing(tmp_path):
    league = await ongoing_league(tmp_path, attendance=True)
    _unarming_fails(league)
    rounds = await _rounds(league)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("unarm", None)
    await discard_job(league.bot)

    assert UNARM_DISCARDED in reply(interaction)
    assert CANCELLED not in reply(interaction)
    assert await _divisions(league) == {PRO: "ACTIVE", AM: "ACTIVE"}
    assert await _rounds(league) == rounds
    assert _success_lines(league) == []
    assert _posted(league) == [[]] * len(_POSTS)
    assert await _status(league) == "ACTIVE"


async def test_the_first_save_cannot_be_discarded_once_the_timed_work_is_removed(tmp_path):
    """The first save stops on a fault after every round's timed work came off. A league admin's
    Discard is refused, saying season 3's rounds would be left with no timed work; the queue stays
    stopped at the save, nothing is cancelled and nothing posted. Once the fault is lifted, Retry
    cancels the season."""
    league = await ongoing_league(tmp_path, attendance=True)
    rounds = await _rounds(league)
    interaction = await _asked(league)

    with _failing("cancel_season_divisions_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("apply", None)
        discarding = await discard_job(league.bot)

        assert CANNOT_DISCARD in reply(discarding)
        assert await _stopped_at(league) == ("apply", None)
        assert CANCELLED not in reply(interaction)
        assert sorted(league.unarmed) == sorted(rounds)
        assert await _divisions(league) == {PRO: "ACTIVE", AM: "ACTIVE"}
        assert await _rounds(league) == rounds
        assert _success_lines(league) == []
        assert _posted(league) == [[]] * len(_POSTS)
        assert await _status(league) == "ACTIVE"

    await retry_job(league.bot)

    assert CANCELLED in reply(interaction)
    assert await _divisions(league) == {PRO: "CANCELLED", AM: "CANCELLED"}
    assert await _status(league) == "CANCELLED"


@pytest.mark.parametrize("then", ["run again", "wound down meanwhile"])
async def test_a_discarded_last_save_says_to_run_the_command_again_and_running_it_again_finishes_it(
    tmp_path, then,
):
    league = await ongoing_league(tmp_path, weather=True, attendance=True)
    await _formers(league, LIAM, CONOR)
    interaction = await _asked(league)
    with _failing("cancel_season_on"):
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("end", None)
        await discard_job(league.bot)

    assert END_DISCARDED in reply(interaction)
    assert await _divisions(league) == {PRO: "CANCELLED", AM: "CANCELLED"}
    assert await _status(league) == "ACTIVE"
    assert await _history(league) == []
    posted = _posted(league)

    if then == "run again":
        again = await _asked(league)
        await run_queue(league.bot)
        assert CANCELLED in reply(again)
        assert await _status(league) == "CANCELLED"
    else:
        await _pending_completion(league)
        again = await _asked(league)
        assert reply(again) == NOT_ONGOING
        completing = await complete_season(league)
        assert not league.errors, league.errors
        await run_queue(league.bot)
        assert "✅ Season marked as complete." in reply(completing)
        assert await _status(league) == "COMPLETED"
    history = await _history(league)
    assert ("101", "Pro", 1) in history and ("103", "Am", 1) in history
    assert all(cancelled == 1 for _user, _division, cancelled in history)
    assert _posted(league) == posted


async def test_one_success_line_records_the_cancellation_after_the_last_job(tmp_path):
    league = await ongoing_league(tmp_path, attendance=True)
    league.channel(PRO_CH.calendar).send_fails = _forbidden()
    await _asked(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == ("post_calendar", PRO)
    assert _success_lines(league) == []

    league.channel(PRO_CH.calendar).send_fails = None
    await retry_job(league.bot)

    [line] = _success_lines(league)
    assert line.startswith(SUCCESS)
    assert CHECKIN_R3 in line
    assert "not done:" not in line and "not notified:" not in line
    jobs = await _jobs(league)
    assert jobs[-1]["name"] == "close" and all(job["done_at"] for job in jobs)


async def test_the_season_is_recorded_cancelled_last_audited_and_never_moved_to_pending_completion(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await _asked(league)

    await _run_through(league, "apply")
    assert (await league.season())["stage"] == "ONGOING"
    assert await _status(league) == "ACTIVE"

    await run_queue(league.bot)

    season = await league.season()
    assert season["status"] == "CANCELLED" and season["stage"] != "PENDING_COMPLETION"
    assert await _divisions(league) == {PRO: "CANCELLED", AM: "CANCELLED"}
    assert await league.rows("SELECT * FROM audit_entries WHERE change_type = 'SEASON_CANCELLED'")
    assert [row for row in await change_rows(league.db_path) if row["kind"] == WIND_DOWN_KIND] == []
    assert await league.rows("SELECT * FROM seasons WHERE status = 'ACTIVE'") == []


async def test_a_cancellation_with_signups_open_leaves_the_stage_alone_until_the_season_is_recorded(
    tmp_path,
):
    """The season ongoing with its signup window open, and a driver still filling in the wizard,
    whom the window's close returns. The queue stops at that driver's notice, which Discord
    refuses, after the window is closed and before the season's end is saved: the season is still
    ongoing with signups open, never moved on to Pending completion, where it would stand refused
    its own cancellation. Retried, the season is recorded cancelled."""
    league = await ongoing_league(tmp_path, signups_open=True)
    await league.write("UPDATE seasons SET stage = 'ONGOING_SIGNUPS' WHERE id = ?", SEASON_ID)
    await signing_up(league, state="PENDING_SIGNUP_COMPLETION")
    league.hold_fails[SIGNING_UP] = _forbidden()
    await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("signup_notice", SIGNING_UP)
    assert not await window_open(league)
    season = await league.season()
    assert (season["status"], season["stage"]) == ("ACTIVE", "ONGOING_SIGNUPS")

    del league.hold_fails[SIGNING_UP]
    await retry_job(league.bot)
    assert await _status(league) == "CANCELLED"
    assert league.locked == [SIGNING_UP]


async def test_a_module_turned_off_before_its_notice_drops_the_notice(tmp_path):
    league = await ongoing_league(tmp_path, weather=True)
    interaction = await _asked(league)
    await _run_through(league, "apply")
    await league.switch("weather", False)

    await run_queue(league.bot)

    assert league.texts(PRO_CH.forecast) == [] and league.texts(AM_CH.forecast) == []
    assert "forecast" not in reply(interaction)
    assert len(league.texts(PRO_CH.results)) == 1 and len(league.texts(AM_CH.results)) == 1
    assert await _status(league) == "CANCELLED"


async def test_a_channel_never_set_is_named_and_a_calendar_posted_as_text_is_not(
    tmp_path, monkeypatch,
):
    """Season 3 is cancelled: Pro has no forecast channel set, and Am's calendar, drawn as a
    picture, fails to draw and is posted again as text. The reply and the cancellation's line
    name Pro's forecast channel as not notified, with `/weather channel` to set it (owner, #757,
    2026-12-07), and not Am's calendar, which was posted: its fallback is its job's own line."""
    league = await ongoing_league(tmp_path, weather=True, attendance=True, images=True)
    await league.write("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)
    await league.write("UPDATE divisions SET calendar_message_ids = NULL WHERE id = ?", PRO)
    await _am_calendar_posted(league)
    draw_calendars_with(league.bot, monkeypatch,
                        CalendarDrawingStub(fault=RuntimeError("the template has no rows")))
    interaction = await _asked(league)

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert all(job["done_at"] for job in await _jobs(league))
    unset = "**Pro** — forecast channel: no channel is set; set one with `/weather channel`"
    bullets = _not_notified(reply(interaction))
    assert unset in bullets
    assert not [bullet for bullet in bullets if "calendar" in bullet]
    [line] = _success_lines(league)
    assert f"\n  not notified: {unset}" in line
    assert "calendar: posted as text" not in line and "the template has no rows" not in line
    assert await _status(league) == "CANCELLED"


async def test_a_driver_approved_but_never_placed_loses_the_driver_role(tmp_path):
    league = await ongoing_league(tmp_path, held=True)
    await approved_unplaced(league)
    await _asked(league)

    await run_queue(league.bot)

    assert ("take_driver_role", UNASSIGNED) in await _names(league)
    assert league.revoked[UNASSIGNED] == [DRIVER_ROLE]
    assert await driver_state(league, UNASSIGNED) is None
    assert await _status(league) == "CANCELLED"


async def _window_refused(tmp_path: Any, _monkeypatch: Any) -> Any:
    league = await ongoing_league(tmp_path, signups_open=True)
    league.close_fails = RuntimeError("the window could not be recorded closed")
    return league


async def _flush_refused(tmp_path: Any, monkeypatch: Any) -> Any:
    _flush_failing(monkeypatch, {"now": True})
    return await ongoing_league(tmp_path, test_mode=True)


async def _lock_refused(tmp_path: Any, _monkeypatch: Any) -> Any:
    league = await ongoing_league(tmp_path)
    await signing_up(league)
    league.lock_fails[SIGNING_UP] = _forbidden()
    return league


async def _role_refused(tmp_path: Any, _monkeypatch: Any) -> Any:
    league = await ongoing_league(tmp_path, held=True)
    await approved_unplaced(league)
    league.revoke_fails[UNASSIGNED] = _forbidden()
    return league


#: Each job a league admin may discard: the league that makes it fail, where the queue stops,
#: and what the reply and the line say was not done.
_DISCARDS = {
    "post_closed": (_window_refused, ("post_closed", None), WINDOW_OPEN),
    "flush_forecasts": (_flush_refused, ("flush_forecasts", None), FORECASTS_KEPT),
    "close_signup": (_lock_refused, ("close_signup", SIGNING_UP), SIGNUP_KEPT),
    "take_driver_role": (_role_refused, ("take_driver_role", UNASSIGNED), DRIVER_ROLE_KEPT),
}


@pytest.mark.parametrize("job", [
    pytest.param(job) if job == "post_closed" else job
    for job in sorted(_DISCARDS)
])
async def test_a_discarded_job_is_named_with_what_to_do_by_hand_beneath_the_success_line(
    tmp_path, monkeypatch, job,
):
    build, where, text = _DISCARDS[job]
    league = await build(tmp_path, monkeypatch)
    interaction = await _asked(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == where

    await discard_job(league.bot)

    assert CANCELLED in reply(interaction)
    assert text in _not_done(reply(interaction))
    [line] = _success_lines(league)
    assert f"  not done: {_logged(text)}" in line
    assert await _status(league) == "CANCELLED"


async def test_a_test_mode_forecast_whose_flush_deletion_is_discarded_is_named_in_the_reply_and_the_log(
    tmp_path,
):
    """The season ongoing under test mode, with Pro's Phase 1 forecast of round 3 (8101) standing
    in Pro's forecast channel, and Discord refusing to delete it. Admin 77 cancels the season and
    the queue runs: Pro's forecast note is posted, and the queue stops at the forecast's deletion,
    before the clearing of the forecasts posted under test mode (`flush_forecasts`). A league
    admin discards it once: the clearing does not ask for it again, the season is cancelled, and
    the forecast is named exactly once in the reply and in the closing line, under Not notified,
    with its link, and nothing is listed as not done."""
    league = await ongoing_league(tmp_path, weather=True, test_mode=True)
    await posted_forecast(league, R3, 1, 8101)
    league.undeletable.add(8101)
    interaction = await _asked(league)

    await run_queue(league.bot)
    assert await _stopped_name(league) == "delete_forecast"
    assert 8101 in league.channel(PRO_CH.forecast).messages
    assert league.texts(PRO_CH.forecast) == [SEASON_FORECAST]
    assert [job["done_at"] for job in await _jobs(league)
            if job["name"] == "flush_forecasts"] == [None]

    await discard_job(league.bot)

    assert await _stopped_name(league) is None
    assert await _status(league) == "CANCELLED"
    assert [name for name, _key in await _names(league)].count("delete_forecast") == 1
    named = (
        "**Pro** — forecast: 1 message could not be deleted and must be removed by hand "
        f"(https://discord.com/channels/{SERVER_ID}/{PRO_CH.forecast}/8101)"
    )
    assert CANCELLED in reply(interaction)
    assert _not_notified(reply(interaction)) == [named]
    assert NOT_EVERYTHING not in reply(interaction)
    [line] = _success_lines(league)
    assert line.count(f"\n  not notified: {named}") == 1
    assert "not done:" not in line


@pytest.mark.parametrize("refused, phase, what", [
    pytest.param(False, 3, "Phase 3 forecast", id="deleted"),
    pytest.param(True, 3, "Phase 3 forecast", id="refused and discarded"),
    pytest.param(
        False, 4, "invalidation notice", id="invalidation notice deleted",
    ),
    pytest.param(
        True, 4, "invalidation notice", id="invalidation notice refused and discarded",
    ),
])
async def test_the_test_mode_clearing_still_deletes_a_finished_division_s_forecast(
    tmp_path, refused, phase, what,
):
    """The season ongoing under test mode with weather on: Pro is still racing, its round 3's
    Phase 1 forecast (8101) up, and Am has finished, its round 4's Phase 3 forecast, or the notice
    that its forecasts no longer stand (8203), still up. The season is cancelled: Pro's forecast is
    deleted straight after Pro's note, and Am, which is told nothing, has its forecast or notice
    deleted by the clearing of the forecasts posted under test mode. Or Discord refuses to delete
    Am's, and a league admin discards it: the season still ends cancelled, and the forecast is
    named once, as the Phase 3 forecast or the invalidation notice, with its link, under Not
    everything could be done in the reply and as not done in the closing line."""
    league = await ongoing_league(tmp_path, weather=True, test_mode=True)
    await _am_finished(league)
    await posted_forecast(league, R3, 1, 8101)
    await posted_forecast(league, round_id(AM, 4), phase, 8203)
    if refused:
        league.undeletable.add(8203)
    interaction = await _asked(league)

    await run_queue(league.bot)
    if refused:
        assert await _stopped_name(league) == "delete_forecast"
        await discard_job(league.bot)

    assert await _stopped_name(league) is None
    assert await _status(league) == "CANCELLED"
    of_forecasts = ("notify_forecast", "delete_forecast", "flush_forecasts")
    assert [(job["name"], job["payload"].get("message_id")) for job in await _jobs(league)
            if job["name"] in of_forecasts] == [
        ("notify_forecast", None), ("delete_forecast", 8101),
        ("flush_forecasts", None), ("delete_forecast", 8203),
    ]
    assert 8101 not in league.channel(PRO_CH.forecast).messages
    assert (8203 in league.channel(AM_CH.forecast).messages) == refused
    assert league.texts(AM_CH.forecast) == []
    told = reply(interaction)
    assert CANCELLED in told and NOT_NOTIFIED not in told
    [line] = _success_lines(league)
    if not refused:
        assert NOT_EVERYTHING not in told
        assert "not done:" not in line
        return
    named = (f"The {what} of round 4 could not be deleted: delete it by hand "
             f"(https://discord.com/channels/{SERVER_ID}/{AM_CH.forecast}/8203).")
    assert _not_done(told) == [named]
    assert line.count(f"\n  not done: {_logged(named)}") == 1


# ── A signup channel's notice, before its lock (F2) ─────────────────────────────────


async def test_a_discarded_signup_notice_still_closes_the_channel_and_the_outcome_says_so(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await signing_up(league)
    league.hold_fails[SIGNING_UP] = _forbidden()
    interaction = await _asked(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == ("signup_notice", SIGNING_UP)
    assert league.locked == []

    await discard_job(league.bot)

    assert league.locked == [SIGNING_UP]
    assert league.notices == []
    assert NOTICE_DISCARDED in _not_done(reply(interaction))
    [line] = _success_lines(league)
    assert f"  not done: {_logged(NOTICE_DISCARDED)}" in line
    assert await _status(league) == "CANCELLED"


# ── A signup's end, marked in the save that ends it (amendment K2) ───────────────────

#: How a driver returned and left untold would be named, in the reply and the line: never for a
#: discarded closed notice, which drops only that post (b15-2).
RETURNED_NOT_TOLD = (
    f"<@{SIGNING_UP}> was returned to Not Signed Up when signups closed, but was not told and "
    "their channel was not closed: tell them and delete it by hand."
)


async def test_a_discarded_closed_notice_still_tells_and_closes_the_drivers_the_close_returned(
    tmp_path,
):
    """The season ongoing with its signup window open and driver 105 still filling in the
    wizard. The window's close returns 105, then `post_closed`, whose record writes the window
    closed, fails, and a league admin discards it. Only that post is dropped (b15-2): 105 is
    still told, then their channel locked, by their own jobs; the reply and the closing line say
    the window was not closed, to be closed with `/signup close`, and never name 105 as returned
    but not told; the window is still recorded open, and the season cancelled."""
    league = await ongoing_league(tmp_path, signups_open=True)
    await league.write("UPDATE seasons SET stage = 'ONGOING_SIGNUPS' WHERE id = ?", SEASON_ID)
    await signing_up(league, state="PENDING_SIGNUP_COMPLETION")
    league.close_fails = RuntimeError("the window could not be recorded closed")
    interaction = await _asked(league)
    await run_queue(league.bot)
    assert await _stopped_at(league) == ("post_closed", None)
    assert league.notices == [] and league.locked == []

    await discard_job(league.bot)

    assert [uid for uid, _notice in league.notices] == [SIGNING_UP]
    assert league.locked == [SIGNING_UP]
    assert [(kind, uid) for kind, uid, _n in league.events
            if kind in ("notice", "lock") and uid == SIGNING_UP] == [
        ("notice", SIGNING_UP), ("lock", SIGNING_UP),
    ]
    assert CANCELLED in reply(interaction)
    assert WINDOW_OPEN in _not_done(reply(interaction))
    assert RETURNED_NOT_TOLD not in reply(interaction)
    [line] = _success_lines(league)
    assert f"  not done: {_logged(WINDOW_OPEN)}" in line
    assert _logged(RETURNED_NOT_TOLD) not in line
    assert await window_open(league)
    assert await _status(league) == "CANCELLED"


async def test_the_end_save_marks_an_in_progress_signup_over(tmp_path):
    """Driver 105 is part-way through the wizard (Pending Signup Completion, their wizard
    collecting their notes) when the cancellation's `end` runs its driver pass. Their wizard is
    unengaged in that save, before any job of theirs runs, and a restart then arms no
    inactivity job for them and expires nothing. Their channel is told the season has ended,
    word for word as it always has been."""
    league = await ongoing_league(tmp_path)
    await signing_up(league, state="PENDING_SIGNUP_COMPLETION")
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'COLLECTING_NOTES' "
        "WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    await _asked(league)

    await _run_through(league, "end")

    assert await driver_state(league, SIGNING_UP) is None
    assert await wizard_state(league, SIGNING_UP) == "UNENGAGED"
    await run_queue(league.bot)
    assert await wizards_recovered(league) == {"armed": [], "expired": []}
    assert league.notices == [(SIGNING_UP, "🔒 This season has ended. This channel will be "
                                           "automatically deleted in 24 hours.")]



def _no_channel_left(league: Any, user_id: int = SIGNING_UP) -> None:
    """Driver *user_id*'s signup channel is gone from the server, so there is nothing to tell or
    lock in it."""
    from tests.support.season_league import SIGNUP_CHANNEL_BASE

    league.remove_channel(SIGNUP_CHANNEL_BASE + user_id)


async def test_a_cancellation_whose_only_line_beneath_is_a_driver_with_no_channel_left_has_no_warning_heading(
    tmp_path,
):
    """Driver 105, in review, has no signup channel left when the cancellation comes to tell them,
    and a league admin discards nothing. The reply names "<@105> had no signup channel left to
    tell" on a line of its own, under no "Not everything could be done" heading, as the
    completion's does; the closing line reads "| Success" with it beneath under `not done:`."""
    league = await ongoing_league(tmp_path)
    await signing_up(league)
    await league.write(
        "UPDATE signup_wizard_records SET signup_channel_id = NULL WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    _no_channel_left(league)
    interaction = await _asked(league)

    await run_queue(league.bot)

    no_channel = f"<@{SIGNING_UP}> had no signup channel left to tell"
    text = reply(interaction)
    assert CANCELLED in text
    assert no_channel in text.splitlines()
    assert NOT_EVERYTHING not in text
    [line] = _success_lines(league)
    assert f"  not done: {_logged(no_channel)}" in line


#: Work in hand that is not an end of the season, as a request about it would find it: each kind,
#: and its payload.
_OTHER_WORK = {
    "a round's cancellation": ("season.round.cancel", {"round_id": round_id(PRO, 3)}),
    "a division's cancellation": ("season.division.cancel", {"division_id": AM}),
    "a /round amend": ("season.round.amend", {"round_id": round_id(PRO, 4)}),
    "a review open": ("results.review.open", {"round_id": round_id(PRO, 2)}),
}


@pytest.mark.parametrize("work", list(_OTHER_WORK))
@pytest.mark.parametrize("stopped", [False, True], ids=["waiting", "stopped"])
async def test_work_in_hand_that_is_not_the_season_s_end_does_not_refuse_it(
    tmp_path, work, stopped,
):
    """Only another end of the season refuses a season's end. With a round's cancellation, a
    division's cancellation, a `/round amend` or a review open waiting on the queue, or stopping
    it, `/season cancel` on the ongoing season is acknowledged, no refusal line is written, and
    the cancellation is queued behind that work."""
    league = await ongoing_league(tmp_path)
    kind, payload = _OTHER_WORK[work]
    await _seed_change(league, kind, payload, stopped=stopped)

    interaction = await _asked(league)

    assert acknowledgement(interaction).startswith(ACK)
    assert _refusal_lines(league) == []
    # The panel's own notes (its open and its end) are queued as changes too; they are passed
    # over here, the order of the work and the cancellation alone being what is held.
    rows = [row for row in await change_rows(league.db_path)
            if not row["kind"].startswith("confirmation.")]
    assert [row["kind"] for row in rows][-2:] == [kind, SEASON_CANCEL_KIND]
    assert rows[-1]["state"] == "QUEUED"


# ── A season's end ends every conversation it closes (#439, slice 6b, C88a) ──────────
#
# A round's submission channel and a driver's signup channel each have a lane of their own, their
# typed answers taken there as turns. The cancellation marks each conversation it closes ended in
# its own save: the empty submission closed in `apply`, the wizard unengaged by the driver pass in
# `end` (through the season end's hooks, never by core writing signup's table). Each lane's waiting
# turns are then found no longer due when they come, and dropped.

SUBMISSION_TURN = "results.submission.turn"
KEVIN_TURN = "test.kevin_turn"


async def test_a_season_s_end_ends_every_conversation_it_closes(tmp_path):
    """Pro's round 3 waits for its results, its submission open in channel 690 with nothing
    accepted; driver 105 (Kevin) is part-way through signing up, his wizard collecting his notes in
    his signup channel 6405. The admin runs `/season cancel`; before the queue runs, the manager
    types CANCELLED into 690 and Kevin types his notes into 6405, each a turn on its channel's own
    lane, asked after the cancellation. The queue run: the season is cancelled, round 3's
    submission closed and its channel deleted (the deletion's record taking the submission's row
    with it) and Kevin's wizard unengaged; both turns are then found no longer due and
    dropped (the manager's whole, Kevin's job marked done as dropped), nothing saved for round 3's sessions, nothing posted in Kevin's channel by his turn,
    and neither lane stopped."""
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step
    from tests.support.change_queue import member, register
    from tests.support.season_league import SIGNUP_CHANNEL_BASE

    kevin_channel = SIGNUP_CHANNEL_BASE + SIGNING_UP
    kevin_lane = f"channel:{kevin_channel}"
    league = await ongoing_league(tmp_path)
    await _empty_submission(league)
    await signing_up(league, state="PENDING_SIGNUP_COMPLETION")
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'COLLECTING_NOTES' "
        "WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    posted: list[str] = []

    async def post(_ctx: Any) -> StepResult:
        posted.append("Kevin's next question")
        return StepResult()

    async def check(_ctx: Any) -> Any:
        return Verdict.go()

    async def kevin_signing_up(db: Any, _payload: dict[str, Any]) -> bool:
        cursor = await db.execute(
            "SELECT 1 FROM signup_wizard_records WHERE discord_user_id = ? "
            "AND wizard_state != 'UNENGAGED'",
            (str(SIGNING_UP),),
        )
        return await cursor.fetchone() is not None

    register(league.bot, ChangeType(
        kind=KEVIN_TURN,
        opening=(PlannedStep("post"),),
        steps={"post": Step("post", StepKind.ACT, post)},
        check=check,
        key=lambda _payload: KEVIN_TURN,
        doing=lambda _payload: "Taking Kevin's answer",
        outcome=lambda _ctx: "Taken.",
        lane=lambda _payload: kevin_lane,
        conversation_open=kevin_signing_up,
    ))
    await _asked(league)
    paste = await league.bot.change_queue.ask(
        SUBMISSION_TURN,
        {"channel_id": SUBMISSION_CHANNEL, "message_id": 6901, "author_id": 77,
         "content": "CANCELLED", "attachments": [],
         "typed_at": league.clock.now.isoformat()},
        actor=member(77), what="a typed answer",
    )
    answer = await league.bot.change_queue.ask(
        KEVIN_TURN, {}, actor=member(SIGNING_UP), what="Kevin's answer",
    )
    assert paste is not None and answer is not None

    await run_queue(league.bot)

    assert await _status(league) == "CANCELLED"
    assert await _closed(league) == {}
    assert await wizard_state(league, SIGNING_UP) == "UNENGAGED"
    states = {row["id"]: row["state"] for row in await change_rows(league.db_path)}
    # The manager's turn, whose check refuses a closed submission, is dropped whole; Kevin's, whose
    # check here passes, begins and has its one job found no longer due and marked done as dropped.
    assert (states[paste], states[answer]) == ("DROPPED", "DONE")
    [kevin_job] = await step_rows(league.db_path, answer)
    assert kevin_job["done_at"] is not None and kevin_job["result"] == {"dropped": True}
    assert await league.rows("SELECT * FROM session_results WHERE round_id = ?", R3) == []
    assert posted == []
    assert await stopped_job(league.db_path, f"channel:{SUBMISSION_CHANNEL}") is None
    assert await stopped_job(league.db_path, kevin_lane) is None
