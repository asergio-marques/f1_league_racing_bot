"""The confirmations open, noted on the change queue so that a stop cannot lose their lapse (#750).

A one-shot panel notes itself open as it is posted (`confirmation.open`) and ended once it closes
(`confirmation.end`), each a row of `open_confirmations` written by the queue, as the bot's own
bookkeeping with no acknowledgement (D5, D6). At the next start, `confirmation.lapsed_at_start`
records every row left by the run before as lapsed, "It lapsed when the bot stopped." beneath, in
its own save, and deletes the rows (D3). A restore brings back no open confirmation (D8), and a
pack clears them with the rest (`tests/core/test_pack_service.py`). Where one of these jobs fails,
the stop notice names it in plain words, for the command whose confirmation it was (D7).

These tests use the real change types on a database built by the migrations, with "now" pinned.
"""
from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.framework.models.change import ChangeOrigin
from leaguebot.framework.utils.log_lines import abandoned_line
from leaguebot.framework.utils.member_names import member_named
from tests.support.change_queue import (
    Clock,
    attach_queue,
    league_double,
    member,
    member_interaction,
    run_queue,
    seed_server,
    stopped_job,
)

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
WHAT = "`/round amend` of round 3"
DETAIL = (
    "Nothing was done from this confirmation. Run `/round amend` again if it is still needed."
)
NAMED = member_named("Admin", 4242)
# The log channel wraps every mention in code, so that it names without notifying
# (`OutputRouter._as_log_line`): Admin as a line there shows them.
NAMED_IN_LOG = NAMED.replace("<@4242>", "`<@4242>`")
LAPSED_AT_STOP = "It lapsed when the bot stopped."
# What the stop notice of an end note says of a Discard: the row stays, so the next start records
# the confirmation as lapsed though it was answered (the owner's call, 2026-12-01).
DISCARD_MAY_LAPSE = "Discarding it may make the next start record this confirmation as lapsed."


@pytest.fixture
async def env(tmp_path):
    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    bot = league_double(db_path)
    return SimpleNamespace(db_path=db_path, bot=bot, clock=Clock(NOW))


def _attach(env) -> Any:
    """Register the three confirmation change types alone on a real queue."""
    from leaguebot.framework.services.posting.open_confirmations import (
        open_confirmation_types,
    )

    return attach_queue(env.bot, env.db_path, now=env.clock, types=open_confirmation_types())


def _payload(token: str = "t-1", *, named: str = NAMED, member_id: int = 4242,
             what: str = WHAT, detail: str = DETAIL) -> dict[str, Any]:
    return {"token": token, "member_named": named, "member_id": member_id, "what": what,
            "detail": detail}


async def _ask(env, kind: str, payload: dict[str, Any]) -> None:
    await env.bot.change_queue.ask(kind, payload, what=f"{payload['what']}'s confirmation",
                                   origin=ChangeOrigin.BOT)


async def _rows(db_path: str) -> list[dict[str, Any]]:
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT token, member_named, member_id, what, detail FROM open_confirmations "
            "ORDER BY token")
        return [dict(row) for row in await cursor.fetchall()]


async def _seed_rows(db_path: str, *payloads: dict[str, Any]) -> None:
    async with get_connection(db_path) as db:
        for payload in payloads:
            await db.execute(
                "INSERT INTO open_confirmations (token, member_named, member_id, what, detail) "
                "VALUES (:token, :member_named, :member_id, :what, :detail)", payload)
        await db.commit()


async def _settle() -> None:
    """Let the work the panel started in the background run to its end."""
    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running))


def _log(env) -> str:
    return "\n".join(env.bot.log_channel.sent)


async def test_an_open_writes_the_row_with_the_member_s_name(env):
    """A panel noted open for Admin's `/round amend` of round 3: once the queue has run, its row
    holds its token, Admin as the log channel names them, their id, the command and the lapse's
    detail; and nothing is said in the log channel."""
    _attach(env)

    await _ask(env, "confirmation.open", _payload())
    await run_queue(env.bot)

    [row] = await _rows(env.db_path)
    assert (row["token"], row["member_named"], int(row["member_id"]), row["what"],
            row["detail"]) == ("t-1", NAMED, 4242, WHAT, DETAIL)
    assert _log(env) == ""


@pytest.mark.parametrize("run_between", [True, False],
                         ids=["the open run first", "both asked before the queue ran"])
async def test_an_end_deletes_the_row_and_is_saved_after_its_open(env, run_between):
    """A panel noted open and then ended, whether the queue ran the open before the end was asked
    or both were waiting together: no row is left, the end having been saved after its open; a
    second panel, still open, keeps its row."""
    _attach(env)

    await _ask(env, "confirmation.open", _payload("t-1"))
    await _ask(env, "confirmation.open", _payload("t-2"))
    if run_between:
        await run_queue(env.bot)
    await _ask(env, "confirmation.end", _payload("t-1"))
    await run_queue(env.bot)

    assert [row["token"] for row in await _rows(env.db_path)] == ["t-2"]
    assert await stopped_job(env.db_path) is None


async def test_the_start_job_records_each_confirmation_left_open_as_lapsed(env):
    """Two confirmations were open when the bot stopped: Admin's `/round amend` of round 3 and
    Other's `/module disable`. Asked at the start, the job writes one lapse line for each, naming
    the member who opened it as the log channel shows them, their mention in code, with its detail
    and "It lapsed when the bot stopped." beneath, and deletes both rows."""
    from leaguebot.framework.services.posting.open_confirmations import ask_lapsed_at_start

    other = member_named("Other", 4343)
    other_in_log = other.replace("<@4343>", "`<@4343>`")
    disable_detail = (
        "Nothing was done from this confirmation. "
        "Run `/module disable results` again if it is still needed."
    )
    await _seed_rows(env.db_path, _payload("t-1"),
                     _payload("t-2", named=other, member_id=4343, what="`/module disable`",
                              detail=disable_detail))
    _attach(env)

    await ask_lapsed_at_start(env.bot.change_queue)
    await run_queue(env.bot)

    log = _log(env)
    assert abandoned_line(NAMED_IN_LOG, WHAT, lapsed=True) in log
    assert abandoned_line(other_in_log, "`/module disable`", lapsed=True) in log
    assert DETAIL in log and disable_detail in log
    assert log.count(LAPSED_AT_STOP) == 2
    assert log.count("lapsed unconfirmed") == 2
    assert await _rows(env.db_path) == []
    assert await stopped_job(env.db_path) is None


async def test_with_none_left_open_the_start_job_records_nothing(env):
    """No confirmation was open when the bot stopped: the start job writes nothing to the log
    channel and stops nothing."""
    from leaguebot.framework.services.posting.open_confirmations import ask_lapsed_at_start

    _attach(env)

    await ask_lapsed_at_start(env.bot.change_queue)
    await run_queue(env.bot)

    assert "lapsed" not in _log(env)
    assert await stopped_job(env.db_path) is None


async def test_a_restore_s_staged_file_loses_its_open_confirmations(tmp_path):
    """A backup taken while a confirmation was open is staged for a restore: emptying its queue
    empties its open confirmations too, so the restored league has none (D8)."""
    from leaguebot.framework.services.queue.queue_records import empty_queue_in

    path = str(tmp_path / "staged.db")
    await run_migrations(path)
    await _seed_rows(path, _payload("t-1"))

    empty_queue_in(path)

    db = sqlite3.connect(path)
    try:
        assert db.execute("SELECT COUNT(*) FROM open_confirmations").fetchone()[0] == 0
    finally:
        db.close()


@pytest.mark.parametrize("job", [
    "opened",
    pytest.param("ended"),
])
async def test_a_stopped_note_is_named_for_the_command_and_its_member(env, job):
    """Admin's panel for `/round amend` of round 3 is noted open, or noted ended once Go is
    pressed, while the table cannot be written: the queue stops, and its notice names the job as
    "recording that a confirmation opened" (or "ended"), for `/round amend` of round 3's
    confirmation, and names Admin as the log channel shows them (D6, D7). The end note's notice says
plainly that discarding it may make the next start record that confirmation as lapsed, its row
being left behind; the open note's does not, since discarding it leaves no row."""
    from leaguebot.framework.services.posting.one_shot_view import OneShotView

    import discord

    class Panel(OneShotView):
        @discord.ui.button(label="Go")
        async def go(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
            if not await self.claim(interaction):
                return
            await self.close(interaction, "✅ Done.")

    queue = _attach(env)
    view = Panel(change_queue=queue, output_router=env.bot.output_router,
                 member=member(4242, "Admin"), what=WHAT, lapse_detail=DETAIL, timeout=120,
                 about="round.amend:3")

    async def drop_the_table() -> None:
        async with get_connection(env.db_path) as db:
            await db.execute("DROP TABLE open_confirmations")
            await db.commit()

    if job == "opened":
        await drop_the_table()
        view.bind(AsyncMock())
        await _settle()
    else:
        view.bind(AsyncMock())
        await _settle()
        await run_queue(env.bot)
        await drop_the_table()
        await view.go.callback(member_interaction(env.bot))
        await _settle()
    await run_queue(env.bot)

    assert await stopped_job(env.db_path) is not None
    notice = next(line for line in env.bot.log_channel.sent if "is stopped at job" in line)
    assert f"recording that a confirmation {job}" in notice
    assert f"{WHAT}'s confirmation" in notice
    assert NAMED_IN_LOG in notice
    assert (DISCARD_MAY_LAPSE in notice) == (job == "ended")


@pytest.mark.parametrize("job", ["opened", "ended"])
async def test_a_stopped_note_for_a_panel_no_command_opened_is_named_as_the_panel(env, job):
    """Alex's clear confirmation of the penalty review of round 3 (Division 1), a panel no command
    opened, is noted open, or noted ended once Go is pressed, while the table cannot be written: the
    queue stops, and its notice names the job as "recording that a confirmation opened" (or
    "ended") for the clear confirmation of the penalty review of round 3 (Division 1), as the panel
    is named, with no "'s confirmation" after it, and names Alex as the log channel shows them
    (S2-5). A command's panel is named for its command's confirmation, as the test above pins."""
    from leaguebot.framework.services.posting.one_shot_view import OneShotView

    import discord

    panel = "the clear confirmation of the penalty review of round 3 (Division 1)"
    alex_in_log = member_named("Alex", 4545).replace("<@4545>", "`<@4545>`")

    class Panel(OneShotView):
        @discord.ui.button(label="Go")
        async def go(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
            await self.claim(interaction)
            await self.close(interaction, "✅ Done.")

    alex = member(4545, "Alex", "Alex#0001")
    queue = _attach(env)
    view = Panel(change_queue=queue, output_router=env.bot.output_router,
                 member=alex, what=panel, lapse_detail=DETAIL,
                 named_as_panel=True, timeout=120, about=panel)

    async def drop_the_table() -> None:
        async with get_connection(env.db_path) as db:
            await db.execute("DROP TABLE open_confirmations")
            await db.commit()

    if job == "opened":
        await drop_the_table()
        view.bind(AsyncMock())
        await _settle()
    else:
        view.bind(AsyncMock())
        await _settle()
        await run_queue(env.bot)
        await drop_the_table()
        await view.go.callback(member_interaction(env.bot, user=alex))
        await _settle()
    await run_queue(env.bot)

    assert await stopped_job(env.db_path) is not None
    notice = next(line for line in env.bot.log_channel.sent if "is stopped at job" in line)
    assert f"recording that a confirmation {job} for {panel} ({alex_in_log}" in notice
    assert "'s confirmation" not in notice


async def test_a_stopped_start_job_is_named_for_no_command_or_member(env):
    """At the start, the job recording the confirmations left open at the last stop runs while
    their table cannot be read: the queue stops, and its notice names the job as "recording the
    confirmations left open at the last stop", naming no command and no member, since the one job
    covers every confirmation left open (D7)."""
    from leaguebot.framework.services.posting.open_confirmations import ask_lapsed_at_start

    await _seed_rows(env.db_path, _payload("t-1"))
    _attach(env)
    async with get_connection(env.db_path) as db:
        await db.execute("DROP TABLE open_confirmations")
        await db.commit()

    await ask_lapsed_at_start(env.bot.change_queue)
    await run_queue(env.bot)

    assert await stopped_job(env.db_path) is not None
    notice = next(line for line in env.bot.log_channel.sent if "is stopped at job" in line)
    assert "recording the confirmations left open at the last stop" in notice
    assert "'s confirmation" not in notice
    assert "4242" not in notice


async def test_a_discarded_start_job_s_confirmations_are_recorded_at_the_next_start(env):
    """Admin's `/round amend` confirmation was open when the bot stopped. At the start, the job
    recording it as lapsed cannot save, and a league admin presses Discard. Its row stays, so at
    the next start, with the fault gone, the job records Admin's confirmation as lapsed, "It lapsed
    when the bot stopped." beneath, and deletes the row: a Discard puts the record off to the next
    start and never loses it (the owner's call, "Recorded later", 2026-12-01)."""
    from leaguebot.framework.services.posting.open_confirmations import (
        LAPSED_AT_START,
        ask_lapsed_at_start,
    )
    from tests.support.change_queue import discard_job, refuse_the_job, restart_queue

    await _seed_rows(env.db_path, _payload("t-1"))
    _attach(env)
    await refuse_the_job(env.db_path, LAPSED_AT_START, "lapse", True)

    await ask_lapsed_at_start(env.bot.change_queue)
    await run_queue(env.bot)
    assert await stopped_job(env.db_path) is not None
    await discard_job(env.bot)

    assert await stopped_job(env.db_path) is None
    assert LAPSED_AT_STOP not in _log(env)
    assert [row["token"] for row in await _rows(env.db_path)] == ["t-1"]

    await refuse_the_job(env.db_path, LAPSED_AT_START, "lapse", False)
    await restart_queue(env.bot)
    await ask_lapsed_at_start(env.bot.change_queue)
    await run_queue(env.bot)

    log = _log(env)
    assert abandoned_line(NAMED_IN_LOG, WHAT, lapsed=True) in log
    assert log.count(LAPSED_AT_STOP) == 1
    assert await _rows(env.db_path) == []
    assert await stopped_job(env.db_path) is None
