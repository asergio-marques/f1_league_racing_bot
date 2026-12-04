"""Ending the season being set up on the change queue: its abort, and its cancel before it is
raced (#439, slice 5; #740).

`/season abort` ends a season in Configuration or Waiting, before its signup window first opens;
`/season cancel` ends one in Signups or Placements, from that opening until its placements are
confirmed. Both are the same change, `season.abort`, which carries the command that asked it and
speaks in that command's words. The command checks its confirmation word and finds the season
being set up at the press, then asks the change queue to end it, answering at once with the job it
begins with. The change is checked when asked and again when it runs: no season set up, or one at
a stage the command does not take; and, only when asked, any end of the season already in hand.
Its jobs: `close_window` cancels the signup close timer and closes the window; the forecasts
posted under test mode are cleared; then one save, `end`, runs the driver pass without writing
any history, switches test mode off and deletes the season, last; then each driver the pass
reaches has their signup channel's notice, its lock or their driver role as jobs of their own,
the portraits of the drivers deleted are discarded, and the setup the bot holds in memory is let
go. The saved test-mode state is kept. Every failure stops the queue; a Discard is named in the
reply and beneath the closing line, which stays `| Success` with the drivers returned and deleted.

Every test drives the real cog and the real queue through `tests/support/season_league.py`'s
`setup_league`, with "now" pinned: season 3 (id 7) in Placements, Lewis, Max and Charles placed and
not yet confirmed, the setup held in memory. A test asking on that league asks `/season cancel`;
one asking `/season abort` moves the season back to Configuration or Waiting first.
"""
from __future__ import annotations

import importlib
import json
import re
from contextlib import ExitStack
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from leaguebot.framework.db.database import get_connection
from tests.support.change_queue import (
    acknowledgement,
    discard_job,
    http_error,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.season_league import (
    CHARLES,
    DRIVER_ROLE,
    LEWIS,
    MAX,
    SEASON_ABORT_KIND,
    SEASON_CANCEL_KIND,
    SEASON_COMPLETE_KIND,
    SEASON_ID,
    SIGNING_UP,
    TEST_DRIVER,
    UNASSIGNED,
    abort_season,
    approved_unplaced,
    backup_saved,
    cancel_season,
    driver_state,
    reply,
    season_end_changes,
    setup_league,
    signing_up,
    window_open,
    wizard_state,
    wizards_recovered,
)


ABORTED = (
    "✅ The season has been aborted. Nothing of it remains, and a new season may be set up with "
    "`/season setup`."
)
CANCELLED = (
    "✅ The season has been cancelled. Nothing of it remains, and a new season may be set up with "
    "`/season setup`."
)
ABORT_SUCCESS = "Admin (`<@77>`) | /season abort | Success"
CANCEL_SUCCESS = "Admin (`<@77>`) | /season cancel | Success"
ABORT_REFUSAL = "⛔ `/season abort` refused for Admin (`<@77>`) — "
CANCEL_REFUSAL = "⛔ `/season cancel` refused for Admin (`<@77>`) — "
NOT_EVERYTHING = "⚠️ **Not everything could be done**"
ABORT_ACK = (
    "⏳ Aborting the season being set up. This message will be updated when it is done; if it "
    "takes longer, the log channel will say so. It begins with job #"
)
CANCEL_ACK = (
    "⏳ Cancelling the season being set up. This message will be updated when it is done; if it "
    "takes longer, the log channel will say so. It begins with job #"
)
WORD = "❌ Type exactly `CONFIRM` in the `confirm` field to proceed."
ONLY_BEFORE = (
    "❌ `/season abort` is available only before the season's signup window first opens. From "
    "then on the season is cancelled with `/season cancel`."
)
ABORT_END_DISCARDED = (
    "Nothing was aborted: the season stands as it was. Run `/season abort` again."
)
CANCEL_END_DISCARDED = (
    "Nothing was cancelled: the season stands as it was. Run `/season cancel` again."
)
#: What each command says of the season being set up: its acknowledgement, its reply once the
#: season is gone, its closing line, its refusal line, and its reply where its save is discarded.
WORDS = {
    "abort": (ABORT_ACK, ABORTED, ABORT_SUCCESS, ABORT_REFUSAL, ABORT_END_DISCARDED),
    "cancel": (CANCEL_ACK, CANCELLED, CANCEL_SUCCESS, CANCEL_REFUSAL, CANCEL_END_DISCARDED),
}
#: Why each test of a season ended before it is raced fails until #740 is built.
CANCEL_NOT_YET = "#740: /season cancel does not yet end a season in Signups or Placements"
ABORT_NOT_YET = "#740: /season abort is not yet limited to Configuration and Waiting"
ABANDONED_NOT_YET = "#740: a second end of the season being set up is not yet told it is abandoned"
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
DRIVER_ROLE_KEPT = f"<@{LEWIS}> — the driver role could not be taken back. Remove it by hand."
#: 2.11's refusal, for each other kind of a season's end in hand.
IN_HAND = {
    SEASON_COMPLETE_KIND: (
        {"season_id": SEASON_ID, "season_number": 3},
        "⏳ Season 3 is being completed (job #{job}), so this cannot be done until that is "
        "finished. If it has stopped, press Retry or Discard on its notice in the log channel.",
    ),
    SEASON_CANCEL_KIND: (
        {"season_id": SEASON_ID, "season_number": 3},
        "⏳ Season 3 is being cancelled (job #{job}), so this cannot be done until that is "
        "finished. If it has stopped, press Retry or Discard on its notice in the log channel.",
    ),
}
ALREADY = (
    "⏳ The season being set up is already being abandoned (job #{job}). If it has stopped, press "
    "Retry or Discard on its notice in the log channel."
)


# ── A forecast posted in two messages ───────────────────────────────────────────────


async def _forecast_in_two_parts(tmp_path: Any) -> Any:
    """A season being set up under test mode, with Pro's Phase 1 forecast of round 4 posted in
    two messages: 9400, then 9401, the last, which its record names."""
    from tests.support.season_league import (
        DIVISIONS,
        PRO,
        _refusing_delete,
        posted_forecast,
        round_id,
    )

    league = await setup_league(tmp_path, test_mode=True)
    await posted_forecast(league, round_id(PRO, 4), 1, 9401)
    forecast = league.channel(DIVISIONS[PRO][3].forecast)
    forecast.seed(9400, "Phase 1 forecast, first part")
    _refusing_delete(league, forecast.messages[9400])
    await league.write("UPDATE forecast_messages SET message_ids = ? WHERE message_id = ?",
                       "[9400, 9401]", 9401)
    return league


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_a_forecast_posted_in_two_parts_is_deleted_whole_when_the_season_is_aborted(
    tmp_path,
):
    """Pro's Phase 1 forecast of round 4 stands as two messages. Admin 77 cancels the season in its placements and
    the queue runs: both parts are deleted and the queue does not stop."""
    from tests.support.season_league import DIVISIONS, PRO

    league = await _forecast_in_two_parts(tmp_path)
    await _asked(league, "cancel")

    await run_queue(league.bot)

    assert await _stopped_at(league) is None
    assert not await _season_stands(league)
    assert not {9400, 9401} & set(league.channel(DIVISIONS[PRO][3].forecast).messages)


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_a_discarded_deletion_of_a_forecast_s_earlier_part_is_named_with_its_link(tmp_path):
    """As above, but Discord refuses to delete the first part (9400). The queue stops at
    weather's own deletion of that part (`delete_forecast_part`); a league admin discards it. The
    cancel goes on, and the reply names the earlier Phase 1 forecast as to be deleted by hand, with
    the message's link."""
    from tests.support.season_league import DIVISIONS, PRO

    league = await _forecast_in_two_parts(tmp_path)
    league.undeletable.add(9400)
    interaction = await _asked(league, "cancel")

    await run_queue(league.bot)

    assert await _stopped_at(league) == ("delete_forecast_part", None)
    assert 9400 in league.channel(DIVISIONS[PRO][3].forecast).messages

    await discard_job(league.bot)
    await run_queue(league.bot)

    assert not await _season_stands(league)
    named = "its earlier Phase 1 forecast could not be deleted ("
    [entry] = [line for line in _not_done(reply(interaction)) if named in line]
    assert "9400" in entry and "delete it by hand" in entry


# ── Helpers ─────────────────────────────────────────────────────────────────────────


async def _asked(league: Any, command: str, **kwargs: Any) -> Any:
    """Run `/season abort` or `/season cancel`, as *command* says, as admin 77."""
    ask = abort_season if command == "abort" else cancel_season
    interaction = await ask(league, **kwargs)
    assert not league.errors, league.errors
    return interaction


async def _change(league: Any) -> dict[str, Any]:
    rows = await season_end_changes(league, SEASON_ABORT_KIND)
    assert len(rows) == 1, rows
    return rows[0]


async def _jobs(league: Any) -> list[dict[str, Any]]:
    """The abort's jobs, in order, each with its payload read back."""
    jobs = await step_rows(league.db_path, (await _change(league))["id"])
    for job in jobs:
        job["payload"] = json.loads(job["payload"] or "{}")
    return jobs


def _who(job: dict[str, Any]) -> tuple[str, int | None]:
    key = job["payload"].get("user_id")
    return job["name"], int(key) if key is not None else None


async def _names(league: Any) -> list[str]:
    return [job["name"] for job in await _jobs(league)]


async def _run_through(league: Any, name: str) -> None:
    """Run the queue a job at a time until the abort's job *name* is done."""
    for _ in range(200):
        if any(job["name"] == name and job["done_at"] for job in await _jobs(league)):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"the abort's job {name} never finished: {await _jobs(league)}")


async def _stopped_at(league: Any) -> tuple[str, int | None] | None:
    job = await stopped_job(league.db_path)
    if job is None:
        return None
    job["payload"] = json.loads(job["payload"] or "{}")
    return _who(job)


async def _season_stands(league: Any) -> bool:
    return bool(await league.rows("SELECT id FROM seasons WHERE id = ?", SEASON_ID))


async def _test_mode(league: Any) -> int:
    return (await league.rows("SELECT test_mode_active FROM server_configs"))[0][
        "test_mode_active"
    ]


def _log_lines(league: Any) -> list[str]:
    return list(league.bot.log_channel.sent)


def _success_lines(league: Any, command: str = "cancel") -> list[str]:
    """The closing lines `| Success` of *command*."""
    success = WORDS[command][2]
    return [line for line in _log_lines(league) if success in line]


def _refusal_lines(league: Any) -> list[str]:
    return [line for line in _log_lines(league) if line.startswith("⛔ ")]


def _not_done(text: str) -> list[str]:
    """The bullets of the reply's "Not everything could be done" section, in order."""
    assert NOT_EVERYTHING in text, text
    section = text.split(NOT_EVERYTHING, 1)[1]
    return [line.strip()[2:] for line in section.splitlines() if line.strip().startswith("• ")]


def _logged(text: str) -> str:
    """*text* as the log channel carries it: every mention in backticks, naming without
    notifying."""
    return re.sub(r"(<@&?\d+>)", r"`\1`", text)


def _modules() -> list[Any]:
    found = []
    for name in ("leaguebot.__main__",
                 "leaguebot.core.services.seasons.season_service",
                 "leaguebot.core.services.seasons.season_end_service",
                 "leaguebot.core.services.seasons.season_lifecycle_service",
                 "leaguebot.core.services.seasons.season_end_changes",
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


def _deletion_failing() -> Any:
    """`SeasonService.delete_season` raises, as a fault of the database would."""
    from leaguebot.core.services.seasons.season_service import SeasonService

    return patch.object(SeasonService, "delete_season",
                        AsyncMock(side_effect=RuntimeError("disk I/O error")))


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


async def _confirmed(league: Any) -> None:
    """The season's placements were confirmed: it is ongoing."""
    await league.write("UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING' WHERE id = ?",
                       SEASON_ID)


def _forbidden() -> discord.HTTPException:
    return http_error(discord.Forbidden, status=403, text="Missing Permissions")


async def _driver_role_held(league: Any) -> None:
    """The league's driver role (820) is set, and Lewis, Max, Charles and the test driver hold
    it on the server, as approved drivers do before their placements are confirmed."""
    await league.write("UPDATE server_configs SET driver_role_id = ?", DRIVER_ROLE)
    for user_id in (LEWIS, MAX, CHARLES, TEST_DRIVER):
        league.roles_held.setdefault(user_id, set()).add(DRIVER_ROLE)


# ── Defect 5: every failure stops the queue ─────────────────────────────────────────


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_a_signup_window_that_cannot_be_closed_stops_the_queue(tmp_path):
    """The signup window is open and the cancel queued; recording the window closed fails. The
    queue stops at `post_closed`, whose record writes the window's close, with the season still
    standing and the window open; retried, the window closes and the season is deleted."""
    league = await setup_league(tmp_path, signups_open=True)
    league.close_fails = RuntimeError("the window could not be recorded closed")
    await _asked(league, "cancel")

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("post_closed", None)
    assert await _season_stands(league)
    assert await window_open(league)

    league.close_fails = None
    await retry_job(league.bot)
    assert not await window_open(league)
    assert not await _season_stands(league)


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
@pytest.mark.parametrize("where", [
    pytest.param("the flush"),
    pytest.param("the switch-off"),
])
async def test_test_mode_that_cannot_be_switched_off_stops_the_queue(tmp_path, monkeypatch, where):
    failing = {"now": where == "the flush"}
    if where == "the flush":
        _flush_failing(monkeypatch, failing)
    league = await setup_league(tmp_path, test_mode=True)
    await _asked(league, "cancel")

    if where == "the flush":
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("flush_forecasts", None)
    else:
        with _failing("switch_test_mode_off_on"):
            await run_queue(league.bot)
        assert await _stopped_at(league) == ("end", None)
    assert await _season_stands(league)
    assert await driver_state(league, TEST_DRIVER) == "ASSIGNED"
    assert await _test_mode(league) == 1

    failing["now"] = False
    await retry_job(league.bot)
    assert not await _season_stands(league)
    assert await driver_state(league, TEST_DRIVER) == "NOT_SIGNED_UP"
    assert await _test_mode(league) == 0


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_a_close_timer_that_cannot_be_cancelled_stops_the_queue(tmp_path):
    """Signups are open and the season is cancelled in its placements. Disarming the signup close timer fails, the job
    store locked: the queue stops with the season still standing. Retried with the store free,
    the close timer is disarmed once, the window is closed and the season is gone."""
    league = await setup_league(tmp_path, signups_open=True)
    scheduler = league.bot.scheduler_service
    failing = {"now": True}

    def _disarm(kind, _key):
        if kind == "signup.close_timer" and failing["now"]:
            raise RuntimeError("job store locked")

    scheduler.disarm = MagicMock(side_effect=_disarm)
    await _asked(league, "cancel")

    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is not None
    assert await _season_stands(league)

    failing["now"] = False
    scheduler.disarm.reset_mock()
    await retry_job(league.bot)
    assert [c.args[0] for c in scheduler.disarm.call_args_list].count("signup.close_timer") == 1
    assert not await window_open(league)
    assert not await _season_stands(league)


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_a_signup_channel_the_driver_pass_cannot_close_stops_the_queue(tmp_path):
    league = await setup_league(tmp_path)
    await signing_up(league)
    league.hold_fails[SIGNING_UP] = _forbidden()
    await _asked(league, "cancel")

    await run_queue(league.bot)
    assert await _stopped_at(league) == ("signup_notice", SIGNING_UP)
    assert SIGNING_UP not in league.locked
    assert not await _season_stands(league)

    del league.hold_fails[SIGNING_UP]
    await retry_job(league.bot)
    assert league.notices == [(SIGNING_UP, "🔒 This season has ended. This channel will be "
                                           "automatically deleted in 24 hours.")]
    assert league.locked == [SIGNING_UP]
    assert len(_success_lines(league)) == 1


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_the_driver_pass_test_mode_and_the_season_s_deletion_are_saved_together(tmp_path):
    league = await setup_league(tmp_path, test_mode=True)
    await _asked(league, "cancel")

    with _deletion_failing():
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("end", None)
    for user_id in (LEWIS, MAX, TEST_DRIVER):
        assert await driver_state(league, user_id) == "ASSIGNED"
    assert await _test_mode(league) == 1
    assert await _season_stands(league)

    await retry_job(league.bot)
    assert await driver_state(league, LEWIS) is None
    assert await driver_state(league, TEST_DRIVER) == "NOT_SIGNED_UP"
    assert await _test_mode(league) == 0
    assert not await _season_stands(league)


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_a_stop_part_way_is_finished_on_restart(tmp_path):
    """The cancel is run as far as `post_closed`, which records the window closed, and the bot
    stops there with the season still standing. When it starts again, the cancel is finished:
    the season deleted, test mode off, and one closing line written."""
    league = await setup_league(tmp_path, signups_open=True, test_mode=True)
    await _asked(league, "cancel")
    await _run_through(league, "post_closed")
    assert not await window_open(league)
    assert await _season_stands(league)

    await league.restart()
    await run_queue(league.bot)

    assert not await _season_stands(league)
    assert await _test_mode(league) == 0
    assert len(_success_lines(league)) == 1


#: Each command asked of the season being set up, at a stage where it is accepted: `/season abort`
#: while it waits for its signups, `/season cancel` in its placements.
_ASKED_AT = [
    pytest.param("abort", "WAITING", id="abort in waiting"),
    pytest.param("cancel", "PLACEMENTS", id="cancel in placements",
                 marks=pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)),
]


@pytest.mark.parametrize(("command", "stage"), _ASKED_AT)
async def test_the_admin_is_told_at_once_naming_the_job_and_the_reply_is_updated(
    tmp_path, command, stage,
):
    """Admin 77 runs `/season abort` while the season waits for its signups, or `/season cancel`
    in its placements. The reply comes at once, naming the command's first job, and nothing is
    deferred; once the queue has run it reads that the season was aborted, or cancelled, and the
    season is gone."""
    ack, done, _success, _refusal, _discarded = WORDS[command]
    league = await setup_league(tmp_path, stage=stage)
    interaction = await _asked(league, command)

    assert acknowledgement(interaction).startswith(ack)
    interaction.response.defer.assert_not_awaited()
    assert await _season_stands(league)

    await run_queue(league.bot)
    assert done in reply(interaction)
    assert not await _season_stands(league)


@pytest.mark.parametrize("how", [
    pytest.param("waiting", id="waiting behind a stopped job"),
    pytest.param("stopped", id="stopped at its own job"),
])
@pytest.mark.parametrize(("command", "stage"), [
    pytest.param("abort", "WAITING", id="abort in waiting",
                 marks=pytest.mark.xfail(strict=True, reason=ABANDONED_NOT_YET)),
    pytest.param("cancel", "SIGNUPS", id="cancel in signups",
                 marks=pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)),
])
async def test_a_second_abort_is_refused_at_once_naming_the_job(tmp_path, command, stage, how):
    """Admin 77 runs `/season abort` while the season waits for its signups, or `/season cancel`
    while it takes them, and the change waits behind a stopped job, or has stopped at its own
    save. The same command run again is refused at once, saying the season being set up is
    already being abandoned and naming the job: one more ⛔ line, and nothing more asked."""
    league = await setup_league(tmp_path, stage=stage, signups_open=stage == "SIGNUPS")
    if how == "waiting":
        await _seed_change(league, "hub.refresh", {}, stopped=True)
        await _asked(league, command)
        job = next(j["id"] for j in await _jobs(league) if j["done_at"] is None)
    else:
        with _deletion_failing():
            await _asked(league, command)
            await run_queue(league.bot)
        job = (await stopped_job(league.db_path))["id"]
    refusals = len(_refusal_lines(league))

    second = await _asked(league, command)

    assert reply(second) == ALREADY.format(job=job)
    assert len(_refusal_lines(league)) == refusals + 1
    assert len(await season_end_changes(league)) == 1


@pytest.mark.parametrize("confirmed", [False, True], ids=["setting-up", "ongoing"])
@pytest.mark.parametrize("kind", [SEASON_COMPLETE_KIND, SEASON_CANCEL_KIND])
@pytest.mark.parametrize("stopped", [False, True], ids=["waiting", "stopped"])
async def test_an_abort_is_refused_at_once_while_another_end_of_the_season_is_in_hand(
    tmp_path, kind, stopped, confirmed,
):
    """The season's completion (or its cancellation) is in hand on the queue, waiting or
    stopped, while it is set up or once its placements are confirmed and it stands ongoing.
    `/season abort confirm:CONFIRM` is refused at once in 2.11's words, naming that job, and
    not as available only before the signup window first opens: one ⛔ line, no abort asked,
    and the season stands."""
    league = await setup_league(tmp_path)
    if confirmed:
        await _confirmed(league)
    payload, text = IN_HAND[kind]
    job = await _seed_change(league, kind, payload, stopped=stopped)

    interaction = await _asked(league, "abort")

    assert reply(interaction) == text.format(job=job)
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(ABORT_REFUSAL)
    assert await season_end_changes(league, SEASON_ABORT_KIND) == []
    assert await _season_stands(league)


# ── The checks ──────────────────────────────────────────────────────────────────────


async def _nothing(_league: Any) -> None:
    return None


async def _no_season(league: Any) -> None:
    await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED' WHERE id = ?",
                       SEASON_ID)


def _active_at(stage: str) -> Any:
    """The season's placements were confirmed and it stands at *stage*."""
    async def _set(league: Any) -> None:
        await league.write("UPDATE seasons SET status = 'ACTIVE', stage = ? WHERE id = ?",
                           stage, SEASON_ID)
    return _set


async def _taking_signups(league: Any) -> None:
    """The season being set up has opened its signup window and is taking signups."""
    from tests.support.season_league import _open_signups

    await league.write("UPDATE seasons SET stage = 'SIGNUPS' WHERE id = ?", SEASON_ID)
    await _open_signups(league)


#: Each refusal of `/season abort` at the press: what sets it up, the confirmation word, and the
#: reply.
_PRESS_REFUSALS = {
    "the word": (_nothing, "confirm", WORD),
    "no season": (_no_season, "CONFIRM", ONLY_BEFORE),
    "an ongoing season": (_confirmed, "CONFIRM", ONLY_BEFORE),
    "a season taking signups while ongoing": (_active_at("ONGOING_SIGNUPS"), "CONFIRM",
                                              ONLY_BEFORE),
    "a season placing drivers while ongoing": (_active_at("ONGOING_PLACEMENTS"), "CONFIRM",
                                               ONLY_BEFORE),
    "a season pending completion": (_active_at("PENDING_COMPLETION"), "CONFIRM", ONLY_BEFORE),
    "a season taking signups": (_taking_signups, "CONFIRM", ONLY_BEFORE),
    "a season in placements": (_nothing, "CONFIRM", ONLY_BEFORE),
}


@pytest.mark.parametrize("case", [
    case if case == "the word"
    else pytest.param(case, marks=pytest.mark.xfail(strict=True, reason=ABORT_NOT_YET))
    for case in sorted(_PRESS_REFUSALS)
])
async def test_the_command_is_refused_at_once_in_today_s_words(tmp_path, case):
    """`/season abort` is refused at once, with nothing asked of the queue, the season standing
    and Lewis still placed: without the exact word, with no season, or with the season past its
    signup window's first opening, whether still being set up (taking signups, or in
    placements) or already confirmed."""
    setup, word, text = _PRESS_REFUSALS[case]
    league = await setup_league(tmp_path)
    await setup(league)

    interaction = await _asked(league, "abort", confirm=word)

    assert reply(interaction) == text
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(ABORT_REFUSAL)
    assert await season_end_changes(league) == []
    assert await _season_stands(league)
    assert await driver_state(league, LEWIS) == "ASSIGNED"


async def _window_opened(league: Any) -> None:
    """The season's signup window opened while the abort waited: it takes signups."""
    await _taking_signups(league)


def _overtaken() -> str:
    """The cancel's refusal where the season's placements were confirmed while it waited."""
    from leaguebot.core.services.seasons.season_end_changes import CANCEL_OVERTAKEN

    assert "`/season cancel`" in CANCEL_OVERTAKEN
    return CANCEL_OVERTAKEN


@pytest.mark.parametrize(("command", "stage", "moved", "refused"), [
    pytest.param("abort", "WAITING", _window_opened, lambda: ONLY_BEFORE,
                 id="an abort overtaken by the window opening",
                 marks=pytest.mark.xfail(strict=True, reason=ABORT_NOT_YET)),
    pytest.param("cancel", "PLACEMENTS", _confirmed, _overtaken,
                 id="a cancel overtaken by the placements' confirmation",
                 marks=pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)),
])
async def test_a_season_confirmed_while_the_abort_waited_is_refused_when_it_runs(
    tmp_path, command, stage, moved, refused,
):
    """Admin 77 runs `/season abort` while the season waits for its signups, and the signup
    window opens before the abort's turn comes; or `/season cancel` in its placements, and the
    placements are confirmed before its turn. When it runs it is refused: the reply says why,
    and never that the season is gone; one ⛔ line; the change is refused, the queue does not
    stop, the season stands with Lewis placed, and a window that opened is still open."""
    _ack, done, _success, refusal, _discarded = WORDS[command]
    league = await setup_league(tmp_path, stage=stage)
    interaction = await _asked(league, command)
    await moved(league)

    await run_queue(league.bot)

    assert refused() in reply(interaction)
    assert done not in reply(interaction)
    assert len(_refusal_lines(league)) == 1
    assert _refusal_lines(league)[0].startswith(refusal)
    assert (await _change(league))["state"] == "REFUSED"
    assert await stopped_job(league.db_path) is None
    assert await _season_stands(league)
    assert await driver_state(league, LEWIS) == "ASSIGNED"
    if moved is _window_opened:
        assert await window_open(league)


# ── What it does ────────────────────────────────────────────────────────────────────


#: The jobs that close the signup window in its channel, wherever the close plans them, and the
#: job after the close's save that takes its timers away.
WINDOW_JOBS = ("delete_button", "post_closed", "disarm_timers")


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_the_jobs_run_in_order(tmp_path):
    league = await setup_league(tmp_path, signups_open=True, test_mode=True)
    await signing_up(league)
    await _asked(league, "cancel")

    await run_queue(league.bot)

    # The window's own Discord jobs (the Sign Up button's deletion, the closed notice) are
    # read apart: where they fall beside `close_window` is the close's to say.
    names = [name for name in await _names(league) if name not in WINDOW_JOBS]
    assert names[:3] == ["close_window", "flush_forecasts", "end"]
    assert names[-2:] == ["discard_portraits", "close"]
    assert "signup_notice" in names[3:-2]
    assert (
        names[3:-2].count("swap_test_mode_commands")
        == names.count("swap_test_mode_commands") == 1
    )
    assert set(names[3:-2]) <= {"signup_notice", "close_signup", "take_driver_role",
                                "swap_test_mode_commands"}
    assert "discard_backup" not in names
    assert not await _season_stands(league)


@pytest.mark.parametrize(("command", "stage"), [
    pytest.param("abort", "CONFIGURATION", id="abort in configuration"),
    pytest.param("abort", "WAITING", id="abort in waiting"),
    pytest.param("cancel", "SIGNUPS", id="cancel in signups",
                 marks=pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)),
    pytest.param("cancel", "PLACEMENTS", id="cancel in placements",
                 marks=pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)),
])
async def test_the_season_is_deleted_with_every_record_of_it_and_takes_no_number(
    tmp_path, command, stage,
):
    """Admin 77 runs `/season abort` in Configuration or Waiting, or `/season cancel` in Signups
    (its window open) or Placements, and the queue runs: the window is closed, and the season,
    its divisions, its rounds, its signups and its drivers' assignments are all deleted, leaving
    no season to take a number."""
    league = await setup_league(tmp_path, stage=stage, signups_open=stage == "SIGNUPS")
    await _asked(league, command)

    await run_queue(league.bot)

    assert not await window_open(league)

    assert await league.rows("SELECT * FROM seasons") == []
    assert await league.rows("SELECT * FROM divisions WHERE season_id = ?", SEASON_ID) == []
    assert await league.rows("SELECT * FROM rounds") == []
    assert await league.rows("SELECT * FROM signup_records WHERE season_id = ?", SEASON_ID) == []
    assert await league.rows(
        "SELECT * FROM driver_season_assignments WHERE season_id = ?", SEASON_ID
    ) == []
    assert (await _change(league))["state"] == "DONE"


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_the_drivers_return_to_not_signed_up_with_no_history_written(tmp_path):
    league = await setup_league(tmp_path)
    await league.write("UPDATE driver_profiles SET former_driver = 1 WHERE discord_user_id = ?",
                       str(LEWIS))
    await _asked(league, "cancel")

    await run_queue(league.bot)

    assert await driver_state(league, LEWIS) == "NOT_SIGNED_UP"
    assert await driver_state(league, MAX) is None
    assert await league.rows("SELECT * FROM driver_history_entries") == []
    assert await league.rows("SELECT * FROM audit_entries WHERE change_type = 'DRIVER_PASS'")
    assert (await _change(league))["state"] == "DONE"


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_every_real_driver_returned_loses_the_driver_role_and_a_test_driver_is_passed_over(
    tmp_path,
):
    league = await setup_league(tmp_path, test_mode=True)
    await _driver_role_held(league)
    await approved_unplaced(league)
    await _asked(league, "cancel")

    await run_queue(league.bot)

    taken = sorted(uid for name, uid in map(_who, await _jobs(league))
                   if name == "take_driver_role")
    assert taken == [LEWIS, MAX, CHARLES, UNASSIGNED]
    assert league.revoked == {uid: [DRIVER_ROLE] for uid in (LEWIS, MAX, CHARLES, UNASSIGNED)}
    assert not await _season_stands(league)


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_test_mode_is_switched_off_and_its_saved_state_kept(tmp_path):
    """Under test mode, admin 77 runs `/season cancel` in the season's placements and the queue
    runs: test mode is off, the fake driver back at Not Signed Up, the saved backup kept, the
    season gone, and the reply ends with the notice to reload Discord, the `/driver` and
    `/signup` commands having been swapped back."""
    from leaguebot.core.services.test_mode.driver_commands import RELOAD

    league = await setup_league(tmp_path, test_mode=True)
    interaction = await _asked(league, "cancel")

    await run_queue(league.bot)

    assert await driver_state(league, TEST_DRIVER) == "NOT_SIGNED_UP"
    assert await _test_mode(league) == 0
    assert backup_saved(league)
    assert "discard_backup" not in await _names(league)
    assert not await _season_stands(league)
    assert reply(interaction).endswith(f"\n\n{RELOAD}")


@pytest.mark.parametrize(("command", "stage"), _ASKED_AT)
async def test_a_discarded_save_aborts_nothing(tmp_path, command, stage):
    """Under test mode, admin 77 runs `/season abort` while the season waits for its signups, or
    `/season cancel` in its placements, and the save that deletes the season fails and is
    discarded. The reply says nothing was aborted, or cancelled, and to run the command again;
    no closing line; the season stands, its drivers placed and test mode still on."""
    _ack, done, _success, _refusal, discarded = WORDS[command]
    league = await setup_league(tmp_path, stage=stage, test_mode=True)
    interaction = await _asked(league, command)

    with _deletion_failing():
        await run_queue(league.bot)
        assert await _stopped_at(league) == ("end", None)
        await discard_job(league.bot)

    assert discarded in reply(interaction)
    assert done not in reply(interaction)
    assert _success_lines(league, command) == []
    assert await _season_stands(league)
    assert await driver_state(league, LEWIS) == "ASSIGNED"
    assert await driver_state(league, TEST_DRIVER) == "ASSIGNED"
    assert await _test_mode(league) == 1


@pytest.mark.parametrize(("command", "stage"), _ASKED_AT)
async def test_one_success_line_records_the_drivers_returned_and_deleted(tmp_path, command, stage):
    """Lewis is a former driver. Admin 77 runs `/season abort` while the season waits for its
    signups, or `/season cancel` in its placements, and the queue runs: one closing line,
    "/season abort | Success" or "/season cancel | Success", counts three drivers returned to Not
    Signed Up and two deleted, names nothing not done, and is written by the last job."""
    success = WORDS[command][2]
    league = await setup_league(tmp_path, stage=stage)
    await league.write("UPDATE driver_profiles SET former_driver = 1 WHERE discord_user_id = ?",
                       str(LEWIS))
    await _asked(league, command)

    await run_queue(league.bot)

    [line] = _success_lines(league, command)
    assert line.startswith(success)
    assert "\n  drivers returned to Not Signed Up: 3" in line
    assert "\n  drivers deleted: 2" in line
    assert "not done:" not in line
    jobs = await _jobs(league)
    assert jobs[-1]["name"] == "close" and all(job["done_at"] for job in jobs)


async def _window_refused(tmp_path: Any, _monkeypatch: Any) -> Any:
    league = await setup_league(tmp_path, signups_open=True)
    league.close_fails = RuntimeError("the window could not be recorded closed")
    return league


async def _flush_refused(tmp_path: Any, monkeypatch: Any) -> Any:
    _flush_failing(monkeypatch, {"now": True})
    return await setup_league(tmp_path, test_mode=True)


async def _lock_refused(tmp_path: Any, _monkeypatch: Any) -> Any:
    league = await setup_league(tmp_path)
    await signing_up(league)
    league.lock_fails[SIGNING_UP] = _forbidden()
    return league


async def _role_refused(tmp_path: Any, _monkeypatch: Any) -> Any:
    league = await setup_league(tmp_path)
    await _driver_role_held(league)
    league.revoke_fails[LEWIS] = _forbidden()
    return league


#: Each job a league admin may discard: the league that makes it fail, where the queue stops,
#: and what the reply and the line say was not done.
_DISCARDS = {
    "post_closed": (_window_refused, ("post_closed", None), WINDOW_OPEN),
    "flush_forecasts": (_flush_refused, ("flush_forecasts", None), FORECASTS_KEPT),
    "close_signup": (_lock_refused, ("close_signup", SIGNING_UP), SIGNUP_KEPT),
    "take_driver_role": (_role_refused, ("take_driver_role", LEWIS), DRIVER_ROLE_KEPT),
}


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
@pytest.mark.parametrize("job", [
    pytest.param(job) if job == "post_closed" else job
    for job in sorted(_DISCARDS)
])
async def test_a_discarded_job_is_named_with_what_to_do_by_hand(tmp_path, monkeypatch, job):
    build, where, text = _DISCARDS[job]
    league = await build(tmp_path, monkeypatch)
    interaction = await _asked(league, "cancel")
    await run_queue(league.bot)
    assert await _stopped_at(league) == where

    await discard_job(league.bot)

    assert CANCELLED in reply(interaction)
    assert text in _not_done(reply(interaction))
    [line] = _success_lines(league)
    assert f"  not done: {_logged(text)}" in line
    assert not await _season_stands(league)


# ── A signup channel's notice, before its lock (F2) ─────────────────────────────────


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_a_discarded_signup_notice_still_closes_the_channel_and_the_outcome_says_so(
    tmp_path,
):
    league = await setup_league(tmp_path)
    await signing_up(league)
    league.hold_fails[SIGNING_UP] = _forbidden()
    interaction = await _asked(league, "cancel")
    await run_queue(league.bot)
    assert await _stopped_at(league) == ("signup_notice", SIGNING_UP)
    assert league.locked == []

    await discard_job(league.bot)

    assert league.locked == [SIGNING_UP]
    assert league.notices == []
    assert CANCELLED in reply(interaction)
    assert NOTICE_DISCARDED in _not_done(reply(interaction))
    [line] = _success_lines(league)
    assert f"  not done: {_logged(NOTICE_DISCARDED)}" in line
    assert not await _season_stands(league)


# ── A signup's end, marked in the save that ends it (amendment K2) ───────────────────

#: How a driver returned and left untold would be named, in the reply and the line: never for a
#: discarded closed notice, which drops only that post (b15-2).
RETURNED_NOT_TOLD = (
    f"<@{SIGNING_UP}> was returned to Not Signed Up when signups closed, but was not told and "
    "their channel was not closed: tell them and delete it by hand."
)


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_a_discarded_closed_notice_still_tells_and_closes_the_drivers_the_close_returned(
    tmp_path,
):
    """The season being set up stands in Signups with its window open and driver 105 still
    filling in the wizard. The window's close returns 105, then `post_closed`, whose record
    writes the window closed, fails, and a league admin discards it. Only that post is dropped
    (b15-2): 105 is still told, then their channel locked, by their own jobs; the reply and the
    closing line say the window was not closed, to be closed with `/signup close`, and never
    name 105 as returned but not told; the window is still recorded open, and the season
    cancelled, leaving nothing of it."""
    league = await setup_league(tmp_path, stage="SIGNUPS", signups_open=True)
    await signing_up(league, state="PENDING_SIGNUP_COMPLETION")
    league.close_fails = RuntimeError("the window could not be recorded closed")
    interaction = await _asked(league, "cancel")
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
    assert not await _season_stands(league)


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_the_end_save_marks_an_in_progress_signup_over(tmp_path):
    """Driver 105 is part-way through the wizard (Pending Signup Completion, their wizard
    collecting their notes) when the cancel's `end` runs its driver pass. Their wizard is
    unengaged in that save, before any job of theirs runs, and a restart then arms no
    inactivity job for them and expires nothing."""
    league = await setup_league(tmp_path)
    await signing_up(league, state="PENDING_SIGNUP_COMPLETION")
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'COLLECTING_NOTES' "
        "WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    await _asked(league, "cancel")

    await _run_through(league, "end")

    assert await driver_state(league, SIGNING_UP) is None
    assert await wizard_state(league, SIGNING_UP) == "UNENGAGED"
    await run_queue(league.bot)
    assert await wizards_recovered(league) == {"armed": [], "expired": []}



#: A second driver part-way through signing up when the season is aborted.
ALSO_SIGNING_UP = SIGNING_UP + 10


def _timer_fired(league: Any, timer: str) -> Any:
    """The callback the builder registered for the scheduler service's *timer*."""
    [callback] = [call.args[1]
                  for call in league.bot.scheduler_service.register_timer.call_args_list
                  if call.args and call.args[0] == timer]
    return callback


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_448_disabling_signup_after_a_season_end_keeps_the_deletions_and_posts_no_expiry(
    tmp_path,
):
    """#448's path. Drivers 105 and 115 are part-way through signing up (Pending Signup
    Completion, their wizards collecting their notes) when admin 77 cancels the season in its placements and the
    queue runs: each signup channel is told, locked and held, its deletion armed a day after the
    queue's clock. An hour
    later league manager 77 runs `/module disable signup` and the queue runs: neither channel's
    deletion is disarmed. An hour after that the bot restarts: recovering the wizards arms no
    24-hour timer and asks no expiry. A day after the cancel each channel's deletion timer fires
    and the queue runs: both channels are deleted, and neither was posted anything after the
    switch-off, no "expired due to inactivity" notice among it."""
    from datetime import timedelta

    from leaguebot.core.cogs.module_cog import ModuleCog
    from tests.support.change_queue import member_interaction, tier_member
    from tests.support.season_league import SIGNUP_CHANNEL_BASE

    drivers = (SIGNING_UP, ALSO_SIGNING_UP)
    league = await setup_league(tmp_path)
    await league.switch("signup", True)
    for user_id in drivers:
        await signing_up(league, user_id, state="PENDING_SIGNUP_COMPLETION")
        await league.write(
            "UPDATE signup_wizard_records SET wizard_state = 'COLLECTING_NOTES' "
            "WHERE discord_user_id = ?",
            str(user_id),
        )
    held = {user_id: league.channel(SIGNUP_CHANNEL_BASE + user_id) for user_id in drivers}
    for channel in held.values():
        channel.delete = AsyncMock()
    await _asked(league, "cancel")
    await run_queue(league.bot)
    scheduler = league.bot.scheduler_service
    due = league.clock.now + timedelta(hours=24)
    assert sorted(call.args for call in scheduler.arm_once.call_args_list
                  if call.args and call.args[0] == "signup_channel_delete") == [
        ("signup_channel_delete", str(user_id), due) for user_id in drivers
    ]

    league.clock.advance(hours=1)
    disarms_before = len(scheduler.disarm.call_args_list)
    cog = ModuleCog.__new__(ModuleCog)
    cog.bot = league.bot
    manager = member_interaction(league.bot, user=tier_member("manager", member_id=77))
    manager.guild = league.guild
    manager.command = MagicMock(qualified_name="module disable")
    await cog._disable_signup(manager)
    await run_queue(league.bot)
    assert not league.errors, league.errors
    disarmed = {call.args[:2] for call in scheduler.disarm.call_args_list[disarms_before:]}
    for user_id in drivers:
        assert ("signup_channel_delete", str(user_id)) not in disarmed
    posted = {user_id: list(channel.texts) for user_id, channel in held.items()}

    league.clock.advance(hours=1)
    assert await wizards_recovered(league) == {"armed": [], "expired": []}
    await run_queue(league.bot)

    league.clock.advance(hours=22)
    for user_id in drivers:
        await _timer_fired(league, "signup_channel_delete")(str(user_id))
    await run_queue(league.bot)

    for user_id, channel in held.items():
        channel.delete.assert_awaited_once()
        assert channel.texts == posted[user_id]
        assert not any("expired" in text.lower() for text in channel.texts)


def _no_channel_left(league: Any, user_id: int = SIGNING_UP) -> None:
    """Driver *user_id*'s signup channel is gone from the server, so there is nothing to tell or
    lock in it."""
    from tests.support.season_league import SIGNUP_CHANNEL_BASE

    league.remove_channel(SIGNUP_CHANNEL_BASE + user_id)


@pytest.mark.xfail(strict=True, reason=CANCEL_NOT_YET)
async def test_an_abort_whose_only_line_beneath_is_a_driver_with_no_channel_left_has_no_warning_heading(
    tmp_path,
):
    """Driver 105, in review, has no signup channel left when the cancel comes to tell them,
    and a league admin discards nothing. The reply names "<@105> had no signup channel left to
    tell" on a line of its own, under no "Not everything could be done" heading, as the
    completion's does; the closing line reads "| Success" with it beneath under `not done:`."""
    league = await setup_league(tmp_path)
    await signing_up(league)
    await league.write(
        "UPDATE signup_wizard_records SET signup_channel_id = NULL WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    _no_channel_left(league)
    interaction = await _asked(league, "cancel")

    await run_queue(league.bot)

    no_channel = f"<@{SIGNING_UP}> had no signup channel left to tell"
    text = reply(interaction)
    assert CANCELLED in text
    assert no_channel in text.splitlines()
    assert NOT_EVERYTHING not in text
    [line] = _success_lines(league)
    assert f"  not done: {_logged(no_channel)}" in line
