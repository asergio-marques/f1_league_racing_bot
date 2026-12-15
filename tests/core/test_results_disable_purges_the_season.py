"""Switching the results module off mid-season ends the season's rounds and erases its results.

Issue #167. `/module disable results` used to write the flag and nothing else, so every round
already sitting at AWAITING_RESULTS, AWAITING_REPORT_VERDICTS or AWAITING_APPEAL_VERDICTS stayed
there for ever: its division never finished, `/season complete` refused for the rest of the
season, and — because enabling is refused while a season is ACTIVE — the league could not undo
it either. `/season cancel` was the only way out.

Two things now happen instead, decided 2026-09-14:

- every round only the results module could have moved is closed as FINAL, so the divisions
  finish and the season can be completed; and
- the season's results are destroyed entire — classifications, standings, and the results and
  standings messages already posted — because a disabled module holds and shows nothing.

What survives is deliberate and pinned below: the points configurations, the season's own copy
of them, and the division channel bindings. The verdicts already announced go with the results
(decided 2026-09-21, issue #189): they were left standing until then only because no message id
was recorded to find them by.

**The switch-off is carried out on the change queue** (#439, defect 8). Its first step erases the
rows, drops the flag and closes the rounds in one save, keeping the ids of every message to take
down; a job for each message or channel then takes it down, and a closing job counts what went.
These tests press the confirmation and run the queue to the end, and read the reply as the
acknowledgement was updated. A removal that fails stops the queue until it is cleared (owner,
2026-10-02): the tests of a message the bot could not remove discard it as a league admin would,
and read it from the links the reply then carries.

Every test that constructs the confirmation view is `async def`: apt's discord.py 2.5.0 calls
`asyncio.get_running_loop()` in `View.__init__` where the pinned 2.7.1 defers it.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.services.publishing.results_post_service import (
    STANDINGS_CONSTRUCTORS,
    set_standings_message_id_on,
)
from leaguebot.core.cogs.module_cog import ModuleCog, _ConfirmDisableResultsView
from tests.support.change_queue import (
    INTERACTION_CHANNEL_ID,
    LOG_CHANNEL_ID,
    SERVER_ID,
    discard_job,
    league_bot,
    league_queue,
    member,
    member_interaction,
    run_queue,
    stopped_job,
    updated_reply,
)
from tests.support.teams import seed_team_instances

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
ACTOR_ID = 4242
ACTOR_NAME = "Admin"
BOT_USER_ID = 77
RESULTS_CHANNEL_ID = 9001
STANDINGS_CHANNEL_ID = 9002
VERDICTS_CHANNEL_ID = 9003


# ---------------------------------------------------------------------------
# Discord stubs
# ---------------------------------------------------------------------------


class _FakeChannel:
    """A channel that records what was deleted from it.

    Each message a posting recorded is deleted, one at a time or, where several are under
    fourteen days old, in one bulk request (`delete_messages`), each request's ids kept in
    `bulk_calls`; the bot may manage the channel's messages. `tried` keeps the id of every message
    a deletion of its own was tried on, in order. One id is recorded here, which is the
    single-message case every posting under 2000 characters takes.

    An id in `refuse` will not delete, as for a bot that has lost its permissions there, and a bulk
    request naming one is refused whole; one in `gone`, or one already deleted, is not there to
    delete, as for a message a manager has already deleted by hand.
    """

    def __init__(self, channel_id: int) -> None:
        self.id = channel_id
        self.deleted_messages: list[int] = []
        self.deleted = False
        self.refuse: set[int] = set()
        self.gone: set[int] = set()
        self.tried: list[int] = []
        self.bulk_calls: list[list[int]] = []
        self.guild = MagicMock()

    def permissions_for(self, _member):
        return MagicMock(manage_messages=True)

    async def delete_messages(self, messages, *_args, **_kwargs) -> None:
        ids = [message.id for message in messages]
        self.bulk_calls.append(ids)
        if self.refuse.intersection(ids):
            raise discord.Forbidden(MagicMock(status=403), "Missing Permissions")
        self.deleted_messages.extend(
            i for i in ids if i not in self.gone and i not in self.deleted_messages
        )

    async def fetch_message(self, message_id: int):
        if message_id in self.gone:
            raise discord.NotFound(MagicMock(status=404), "Unknown Message")
        message = MagicMock()
        message.id = message_id
        message.author.id = BOT_USER_ID

        async def _delete() -> None:
            self.tried.append(message_id)
            if message_id in self.deleted_messages:
                raise discord.NotFound(MagicMock(status=404), "Unknown Message")
            if message_id in self.refuse:
                raise discord.Forbidden(MagicMock(status=403), "Missing Permissions")
            self.deleted_messages.append(message_id)

        message.delete = _delete
        return message

    def get_partial_message(self, message_id: int):
        message = MagicMock()
        message.id = message_id

        async def _delete() -> None:
            await (await self.fetch_message(message_id)).delete()

        message.delete = _delete
        return message

    def history(self, **kwargs):
        async def _empty():
            return
            yield  # pragma: no cover - makes this an async generator

        return _empty()

    async def delete(self, reason: str | None = None) -> None:
        self.deleted = True


async def _make_bot(db_path: str, *, guild: bool = True) -> MagicMock:
    """The league's bot (`league_bot`): a real router and services on *db_path*, and a fake
    server whose channels are in `bot.channels`. Its change queue is attached by `_disable`, so a
    test that never reaches the queue does not need it attached."""

    bot = await league_bot(db_path)
    bot.user.id = BOT_USER_ID
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)

    channels = {
        RESULTS_CHANNEL_ID: _FakeChannel(RESULTS_CHANNEL_ID),
        STANDINGS_CHANNEL_ID: _FakeChannel(STANDINGS_CHANNEL_ID),
        VERDICTS_CHANNEL_ID: _FakeChannel(VERDICTS_CHANNEL_ID),
    }
    bot.channels = channels
    fake_guild = MagicMock()
    fake_guild.id = SERVER_ID
    fake_guild.get_channel = lambda cid: channels.get(cid)
    bot.get_guild = MagicMock(
        side_effect=lambda sid: fake_guild if guild and sid == SERVER_ID else None
    )
    return bot


@pytest.fixture(autouse=True)
def _no_panel_to_refresh(monkeypatch):
    """The hub has no panel here; turning results off refreshes it as a change of its own."""
    from leaguebot.core.services.modules import hub_service

    monkeypatch.setattr(hub_service, "refresh_panel", AsyncMock(return_value=None))


async def _make_cog(db_path: str, *, guild: bool = True) -> ModuleCog:
    cog = ModuleCog.__new__(ModuleCog)
    cog.bot = await _make_bot(db_path, guild=guild)
    return cog


def _make_interaction() -> MagicMock:
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user.id = ACTOR_ID
    interaction.user.display_name = ACTOR_NAME
    interaction.user.__str__ = lambda self: "admin#0001"  # type: ignore[assignment]
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------


async def _seed(
    tmp_path,
    *,
    round_statuses=("AWAITING_RESULTS",),
    season_status: str = "ACTIVE",
    division_status: str = "ACTIVE",
    server_id: int = SERVER_ID,
    with_results_data: bool = True,
) -> tuple[str, int, list[int]]:
    """Seed a season with one division and one round per status. Returns (db, div_id, rounds)."""
    db_path = os.path.join(str(tmp_path), "purge.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT OR IGNORE INTO server_configs "
            "(server_id, interaction_role_id, interaction_channel_id, log_channel_id) "
            "VALUES (?, 900, ?, ?)",
            (server_id, INTERACTION_CHANNEL_ID, LOG_CHANNEL_ID),
        )
        await db.execute(
            "INSERT OR REPLACE INTO results_module_config (id, module_enabled) "
            "VALUES (?, 1)",
            (1,),
        )
        await db.execute(
            "INSERT INTO attendance_config (id, module_enabled) VALUES (?, 0)",
            (1,),
        )
        cur = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', ?, 1)",
            (season_status,),
        )
        season_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, tier, status) "
            "VALUES (?, 'Division 1', 555, 1, ?)",
            (season_id, division_status),
        )
        division_id = cur.lastrowid
        await seed_team_instances(db, division_id, 7)
        await db.execute(
            "INSERT INTO division_results_config "
            "(division_id, results_channel_id, standings_channel_id) VALUES (?, ?, ?)",
            (division_id, RESULTS_CHANNEL_ID, STANDINGS_CHANNEL_ID),
        )
        # Configuration that must survive the purge.
        await db.execute(
            "INSERT INTO points_config_store (config_name) VALUES ('100%')"
        )
        await db.execute(
            "INSERT INTO season_points_entries "
            "(season_id, config_name, session_type, position, points) "
            "VALUES (?, '100%', 'RACE', 1, 25)",
            (season_id,),
        )

        round_ids: list[int] = []
        for number, status in enumerate(round_statuses, start=1):
            cur = await db.execute(
                "INSERT INTO rounds (division_id, round_number, track_name, scheduled_at, "
                "format, status) VALUES (?, ?, 'Bahrain', ?, 'NORMAL', ?)",
                (division_id, number, f"2026-0{number}-01T12:00:00+00:00", status),
            )
            round_ids.append(cur.lastrowid)
        await db.commit()

    if with_results_data:
        for index, round_id in enumerate(round_ids):
            await _seed_results_for_round(db_path, round_id, division_id, index)

    return db_path, division_id, round_ids


async def _seed_results_for_round(
    db_path: str, round_id: int, division_id: int, index: int
) -> None:
    """One raced round's worth of results: a session, a driver row, a verdict, standings."""
    async with get_connection(db_path) as db:
        cur = await db.execute(
            "INSERT INTO session_results "
            "(round_id, division_id, session_type, status, config_name, results_message_id) "
            "VALUES (?, ?, 'RACE', 'ACTIVE', '100%', ?)",
            (round_id, division_id, 1000 + index),
        )
        session_result_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, team_instance_id, finishing_position) "
            "VALUES (?, 42, 7, 1)",
            (session_result_id,),
        )
        race_result_id = cur.lastrowid
        # Verdicts point into race_session_results with no ON DELETE CASCADE — the purge has to
        # take them first or the whole delete fails on the foreign key.
        await db.execute(
            "INSERT INTO penalty_records "
            "(race_result_id, penalty_type, description, justification, "
            " applied_by, applied_at) "
            "VALUES (?, 'TIME', '5s', 'contact', 'steward', '2026-01-02T00:00:00')",
            (race_result_id,),
        )
        await db.execute(
            "INSERT INTO appeal_records "
            "(race_result_id, penalty_type, description, justification, "
            " submitted_by, submitted_at) "
            "VALUES (?, 'TIME', '5s', 'appealed', 'driver', '2026-01-03T00:00:00')",
            (race_result_id,),
        )
        await db.execute(
            "INSERT INTO driver_standings_snapshots "
            "(round_id, division_id, driver_user_id, standing_position, total_points) "
            "VALUES (?, ?, 42, 1, 25)",
            (round_id, division_id),
        )
        await set_standings_message_id_on(db, division_id, round_id, 2000 + index)
        await set_standings_message_id_on(
            db, division_id, round_id, 3000 + index, STANDINGS_CONSTRUCTORS
        )
        await db.execute(
            "INSERT INTO team_standings_snapshots "
            "(round_id, division_id, team_instance_id, standing_position, total_points) "
            "VALUES (?, ?, 7, 1, 25)",
            (round_id, division_id),
        )
        await db.execute(
            "INSERT INTO round_submission_channels "
            "(round_id, channel_id, created_at, closed) "
            "VALUES (?, ?, '2026-01-01T00:00:00', 0)",
            (round_id, 8000 + index),
        )
        await db.commit()


async def _announce(
    db_path: str,
    table: str,
    message_id: int,
    *,
    chunks: list[int] | None = None,
    channel_id: int = VERDICTS_CHANNEL_ID,
) -> None:
    """Record the seeded verdict of *table* as announced, as `_record_announcement` does."""
    async with get_connection(db_path) as db:
        await db.execute(
            f"UPDATE {table} SET announcement_message_id = ?, "  # noqa: S608
            "announcement_message_ids = ?, announcement_channel_id = ?",
            (str(message_id), json.dumps(chunks or [message_id]), str(channel_id)),
        )
        await db.commit()


async def _banner(
    db_path: str, round_id: int, message_id: int, *, heads_sanctions: bool = False
) -> None:
    """Record a verdict banner over *round_id*, as `_record_banner` does."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO verdict_banner_messages "
            "(round_id, channel_id, message_id, posted_at, heads_sanctions) "
            "VALUES (?, ?, ?, '2026-01-02T00:00:00', ?)",
            (round_id, str(VERDICTS_CHANNEL_ID), str(message_id), int(heads_sanctions)),
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------


async def _round_status(db_path: str, round_id: int) -> str:
    async with get_connection(db_path) as db:
        cur = await db.execute("SELECT status FROM rounds WHERE id = ?", (round_id,))
        return (await cur.fetchone())["status"]


async def _open_divisions(db_path: str) -> int:
    """How many divisions of the season being raced are neither finished nor cancelled, read
    from the divisions' own statuses: none means the season may be completed."""
    async with get_connection(db_path) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM divisions d JOIN seasons s ON s.id = d.season_id "
            "WHERE s.status = 'ACTIVE' AND d.status NOT IN ('FINISHED', 'CANCELLED')"
        )
        row = await cur.fetchone()
    return row[0]


async def _division_status(db_path: str, division_id: int) -> str:
    async with get_connection(db_path) as db:
        cur = await db.execute("SELECT status FROM divisions WHERE id = ?", (division_id,))
        return (await cur.fetchone())["status"]


async def _count(db_path: str, table: str) -> int:
    async with get_connection(db_path) as db:
        cur = await db.execute(f"SELECT COUNT(*) FROM {table}")  # noqa: S608
        return (await cur.fetchone())[0]


def _view(cog: ModuleCog) -> _ConfirmDisableResultsView:
    """The confirmation `/module disable results` shows the admin who ran it, with attendance
    off, handed the member, the change queue and the router as the command hands them."""
    return _ConfirmDisableResultsView(
        member=member(ACTOR_ID, ACTOR_NAME),
        change_queue=cog.bot.change_queue,
        output_router=cog.bot.output_router,
        cascade_attendance=False,
    )


async def _disable(cog: ModuleCog) -> MagicMock:
    """Press the confirmation, as the admin who asked, and run the change queue to the end."""
    league_queue(cog.bot, cog.bot.db_path, now=NOW)
    view = _view(cog)
    interaction = member_interaction(cog.bot, user=member(ACTOR_ID))
    await type(view).confirm(view, interaction, view.confirm)
    await run_queue(cog.bot)
    return interaction


async def _disable_discarding(cog: ModuleCog) -> tuple[MagicMock, int]:
    """Press the confirmation and run the queue, then discard, as a league admin, every job that
    stops it, running the queue on after each. Gives the interaction and how many were discarded.
    """
    interaction = await _disable(cog)
    discarded = 0
    while await stopped_job(cog.bot.db_path) is not None and discarded < 10:
        await discard_job(cog.bot)
        discarded += 1
    return interaction, discarded


def _left_standing(reply: str) -> list[str]:
    """The link of every message the reply names as left standing, in the order named."""
    return re.findall(r"https://discord\.com/channels/\S+", reply)


# ---------------------------------------------------------------------------
# The rounds are closed, so the season can be completed — the #167 regression
# ---------------------------------------------------------------------------


async def test_each_state_only_results_could_move_is_closed(tmp_path) -> None:
    """The three awaiting states, the whole of the dead end."""
    for status in (
        "AWAITING_RESULTS",
        "AWAITING_REPORT_VERDICTS",
        "AWAITING_APPEAL_VERDICTS",
    ):
        directory = tmp_path / status
        directory.mkdir()
        db_path, division_id, (round_id,) = await _seed(
            directory, round_statuses=(status,)
        )
        await _disable(await _make_cog(db_path))

        assert await _round_status(db_path, round_id) == "FINAL", status
        assert await _count(db_path, "session_results") == 0, status
        assert await _division_status(db_path, division_id) == "FINISHED", status
        assert await _open_divisions(db_path) == 0, status


async def test_a_round_still_waiting_on_the_clock_is_left_alone(tmp_path) -> None:
    """NOT_RUN waits on its own moment, not on results.

    The `results.submission.open` change's `start_round` step closes it as FINAL when that
    moment arrives with the module off, and it still has its weather and its check-in to run
    first. Closing it here would end rounds that have not been raced.
    """
    db_path, division_id, (not_run, awaiting) = await _seed(
        tmp_path, round_statuses=("NOT_RUN", "AWAITING_RESULTS")
    )
    await _disable(await _make_cog(db_path))

    assert await _round_status(db_path, not_run) == "NOT_RUN"
    assert await _round_status(db_path, awaiting) == "FINAL"
    # The division is still open, because the NOT_RUN round has yet to happen.
    assert await _division_status(db_path, division_id) == "ACTIVE"


async def test_a_cancelled_round_is_left_alone(tmp_path) -> None:
    db_path, _, (cancelled,) = await _seed(tmp_path, round_statuses=("CANCELLED",))
    await _disable(await _make_cog(db_path))

    assert await _round_status(db_path, cancelled) == "CANCELLED"


async def test_a_cancelled_division_s_rounds_are_left_alone(tmp_path) -> None:
    """A cancelled division was called off; the disable has no business reopening its books."""
    db_path, _, (round_id,) = await _seed(
        tmp_path, round_statuses=("AWAITING_RESULTS",), division_status="CANCELLED"
    )
    await _disable(await _make_cog(db_path))

    assert await _round_status(db_path, round_id) == "AWAITING_RESULTS"


async def test_a_season_not_yet_running_has_nothing_closed_or_deleted(tmp_path) -> None:
    """Between seasons the disable is the cheap thing it always was."""
    db_path, _, (round_id,) = await _seed(
        tmp_path, round_statuses=("AWAITING_RESULTS",), season_status="SETUP"
    )
    await _disable(await _make_cog(db_path))

    assert await _round_status(db_path, round_id) == "AWAITING_RESULTS"
    assert await _count(db_path, "session_results") == 1


async def test_every_closed_round_is_audited(tmp_path) -> None:
    db_path, _, _ = await _seed(
        tmp_path, round_statuses=("AWAITING_RESULTS", "AWAITING_APPEAL_VERDICTS")
    )
    await _disable(await _make_cog(db_path))

    async with get_connection(db_path) as db:
        cur = await db.execute(
            "SELECT old_value, new_value FROM audit_entries "
            "WHERE change_type = 'round.status' ORDER BY old_value"
        )
        rows = [dict(r) for r in await cur.fetchall()]

    assert [r["old_value"] for r in rows] == [
        '"AWAITING_APPEAL_VERDICTS"',
        '"AWAITING_RESULTS"',
    ]
    assert {r["new_value"] for r in rows} == {'"FINAL"'}


async def test_the_purge_is_audited_with_what_it_took(tmp_path) -> None:
    db_path, _, _ = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    await _disable(await _make_cog(db_path))

    async with get_connection(db_path) as db:
        cur = await db.execute(
            "SELECT new_value FROM audit_entries WHERE change_type = 'RESULTS_SEASON_PURGED'"
        )
        row = await cur.fetchone()

    assert row is not None
    recorded = json.loads(row["new_value"])
    assert recorded["sessions"] == 1
    assert recorded["rounds_closed"] == 1
    # Saved with the switch-off, before any is tried: the messages to remove, not those removed.
    assert recorded["messages"] == 3
    assert "left_standing" not in recorded


# ---------------------------------------------------------------------------
# The results are erased
# ---------------------------------------------------------------------------


async def test_every_result_of_the_season_is_deleted(tmp_path) -> None:
    db_path, _, _ = await _seed(
        tmp_path, round_statuses=("AWAITING_RESULTS", "AWAITING_APPEAL_VERDICTS")
    )
    await _disable(await _make_cog(db_path))

    for table in (
        "session_results",
        "race_session_results",
        "penalty_records",
        "appeal_records",
        "driver_standings_snapshots",
        "team_standings_snapshots",
        "round_submission_channels",
    ):
        assert await _count(db_path, table) == 0, table


async def test_a_verdict_does_not_block_the_delete(tmp_path) -> None:
    """penalty_records points into race_session_results with no ON DELETE CASCADE.

    With `PRAGMA foreign_keys` ON, deleting the session's results while a verdict still points
    into them fails the whole transaction — so the verdicts go first. Pinned because the
    ordering looks arbitrary and reads as tidy-up-able.
    """
    db_path, _, _ = await _seed(tmp_path, round_statuses=("AWAITING_APPEAL_VERDICTS",))
    assert await _count(db_path, "penalty_records") == 1

    interaction = await _disable(await _make_cog(db_path))

    assert "1 session result(s)" in updated_reply(interaction)
    assert await _count(db_path, "penalty_records") == 0
    assert await _count(db_path, "appeal_records") == 0


async def test_the_posted_results_and_standings_are_unposted(tmp_path) -> None:
    db_path, _, _ = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    cog = await _make_cog(db_path)
    await _disable(cog)

    results_channel = cog.bot.channels[RESULTS_CHANNEL_ID]
    standings_channel = cog.bot.channels[STANDINGS_CHANNEL_ID]
    assert results_channel.deleted_messages == [1000]
    assert sorted(standings_channel.deleted_messages) == [2000, 3000]


async def test_announced_verdicts_are_taken_down(tmp_path) -> None:
    """**The verdicts go with the results** (decided 2026-09-21, issue #189).

    They were left in the verdicts channel only because no message id was recorded to find them
    by. Now that one is, a season whose results are destroyed does not keep its decisions on
    display over a classification that no longer exists.
    """
    db_path, _, _ = await _seed(tmp_path, round_statuses=("FINAL",))
    await _announce(db_path, "penalty_records", 5001)
    await _announce(db_path, "appeal_records", 6001)
    cog = await _make_cog(db_path)

    interaction = await _disable(cog)

    assert sorted(cog.bot.channels[VERDICTS_CHANNEL_ID].deleted_messages) == [5001, 6001]
    assert "2 verdict(s) removed" in updated_reply(interaction)
    assert await _count(db_path, "penalty_records") == 0
    assert await _count(db_path, "appeal_records") == 0


#: Two ids of messages posted at the queue's time, young enough for a bulk request.
YOUNG_CHUNKS = [discord.utils.time_snowflake(NOW) + 1, discord.utils.time_snowflake(NOW) + 2]


@pytest.mark.parametrize("chunks", [
    pytest.param([5001, 5002], id="older-than-fourteen-days"),
    pytest.param(YOUNG_CHUNKS, id="under-fourteen-days"),
])
async def test_a_verdict_goes_by_every_chunk_it_recorded(tmp_path, chunks) -> None:
    """By the list written when it was posted, as every other posting is (#345). A verdict whose
    two chunks were posted under fourteen days ago goes in one bulk request carrying both
    (#637); one whose chunks are older goes one message at a time."""
    db_path, _, _ = await _seed(tmp_path, round_statuses=("FINAL",))
    await _announce(db_path, "penalty_records", chunks[0], chunks=chunks)
    cog = await _make_cog(db_path)

    interaction = await _disable(cog)

    verdicts = cog.bot.channels[VERDICTS_CHANNEL_ID]
    assert sorted(verdicts.deleted_messages) == chunks
    assert verdicts.bulk_calls == ([chunks] if chunks == YOUNG_CHUNKS else [])
    assert "1 verdict(s) removed" in updated_reply(interaction)


async def test_a_retried_take_down_removes_only_what_was_left(tmp_path) -> None:
    """A verdict announced in three chunks (5001, 5002, 5003) is taken down when results is
    switched off, and Discord refuses to delete the middle one: the queue stops, the first and
    last deleted. Retried once Discord takes it, the take-down tries the middle chunk alone, and
    the switch-off ends with the verdict counted as removed and nothing named as left."""
    from tests.support.change_queue import retry_job

    db_path, _, _ = await _seed(tmp_path, round_statuses=("FINAL",))
    await _announce(db_path, "penalty_records", 5001, chunks=[5001, 5002, 5003])
    cog = await _make_cog(db_path)
    verdicts = cog.bot.channels[VERDICTS_CHANNEL_ID]
    verdicts.refuse = {5002}

    interaction = await _disable(cog)

    assert await stopped_job(db_path) is not None
    assert verdicts.deleted_messages == [5001, 5003]

    verdicts.refuse = set()
    await retry_job(cog.bot)

    assert await stopped_job(db_path) is None
    assert verdicts.tried == [5001, 5002, 5003, 5002]
    assert sorted(verdicts.deleted_messages) == [5001, 5002, 5003]
    reply = updated_reply(interaction)
    assert "1 verdict(s) removed" in reply
    assert "could not be removed" not in reply


async def test_an_unreachable_verdicts_channel_still_erases_the_rows(tmp_path) -> None:
    """A channel deleted since a verdict went out holds nothing the bot could remove. That one
    is passed over and not counted, the next verdict is still taken down, and every record goes
    with the rest of the season all the same."""
    db_path, _, _ = await _seed(tmp_path, round_statuses=("FINAL",))
    await _announce(db_path, "penalty_records", 5001, channel_id=9999)
    await _announce(db_path, "appeal_records", 6001)
    cog = await _make_cog(db_path)

    interaction = await _disable(cog)

    assert "1 verdict(s) removed" in updated_reply(interaction)
    assert cog.bot.channels[VERDICTS_CHANNEL_ID].deleted_messages == [6001]
    assert await _count(db_path, "penalty_records") == 0
    assert await _count(db_path, "appeal_records") == 0


def _link(channel_id: int, message_id: int) -> str:
    return f"https://discord.com/channels/{SERVER_ID}/{channel_id}/{message_id}"


async def test_a_verdict_left_standing_is_linked_not_counted(tmp_path) -> None:
    """**What the bot could not remove is named, with a link** (decided 2026-09-21, #189).

    Its record is deleted with the rest of the season, so once the purge returns nothing could
    find the message again. Counting it as removed told the league it was gone when it was not.
    """
    db_path, _, _ = await _seed(tmp_path, round_statuses=("FINAL",))
    await _announce(db_path, "penalty_records", 5001)
    await _announce(db_path, "appeal_records", 6001)
    cog = await _make_cog(db_path)
    cog.bot.channels[VERDICTS_CHANNEL_ID].refuse = {5001}

    interaction, discarded = await _disable_discarding(cog)
    reply = updated_reply(interaction)

    assert discarded == 1
    assert "1 verdict(s) removed" in reply
    assert "1 message could not be removed — delete it by hand" in reply
    assert _left_standing(reply) == [_link(VERDICTS_CHANNEL_ID, 5001)]
    assert cog.bot.channels[VERDICTS_CHANNEL_ID].deleted_messages == [6001]


async def test_a_results_message_left_standing_is_linked(tmp_path) -> None:
    """The results and standings messages go by the same rule as the verdicts: counted only
    where they went, and linked where they did not."""
    db_path, _, _ = await _seed(tmp_path, round_statuses=("FINAL",))
    cog = await _make_cog(db_path)
    cog.bot.channels[RESULTS_CHANNEL_ID].refuse = {1000}

    interaction, discarded = await _disable_discarding(cog)
    reply = updated_reply(interaction)

    assert discarded == 1

    assert _left_standing(reply) == [_link(RESULTS_CHANNEL_ID, 1000)]
    # the two standings messages, and not the results one
    assert "2 results and standings message(s)" in reply


async def test_a_standings_message_left_standing_is_linked(tmp_path) -> None:
    """The image flow posts the constructors' table as a message of its own, and it is named
    on its own where it stays."""
    db_path, _, _ = await _seed(tmp_path, round_statuses=("FINAL",))
    cog = await _make_cog(db_path)
    cog.bot.channels[STANDINGS_CHANNEL_ID].refuse = {3000}

    interaction, discarded = await _disable_discarding(cog)
    reply = updated_reply(interaction)

    assert discarded == 1

    assert _left_standing(reply) == [_link(STANDINGS_CHANNEL_ID, 3000)]
    assert "2 results and standings message(s)" in reply
    assert cog.bot.channels[STANDINGS_CHANNEL_ID].deleted_messages == [2000]


async def test_a_message_deleted_by_hand_counts_as_removed(tmp_path) -> None:
    """A manager got there first. Nothing is left to remove, so nothing is named."""
    db_path, _, _ = await _seed(tmp_path, round_statuses=("FINAL",))
    await _announce(db_path, "penalty_records", 5001)
    cog = await _make_cog(db_path)
    cog.bot.channels[VERDICTS_CHANNEL_ID].gone = {5001}

    reply = updated_reply(await _disable(cog))

    assert "1 verdict(s) removed" in reply
    assert "could not be removed" not in reply
    assert _left_standing(reply) == []


async def test_a_banner_left_standing_keeps_its_record(tmp_path) -> None:
    """Linked like any other message, and not forgotten: forgetting a banner still standing
    would leave nothing to say it was ever there."""
    db_path, _, (round_id,) = await _seed(tmp_path, round_statuses=("FINAL",))
    await _banner(db_path, round_id, 7001)
    cog = await _make_cog(db_path)
    cog.bot.channels[VERDICTS_CHANNEL_ID].refuse = {7001}

    interaction, discarded = await _disable_discarding(cog)
    reply = updated_reply(interaction)

    assert discarded == 1

    assert _left_standing(reply) == [_link(VERDICTS_CHANNEL_ID, 7001)]
    assert await _count(db_path, "verdict_banner_messages") == 1


async def test_the_verdict_banner_is_taken_down_and_forgotten(tmp_path) -> None:
    """A banner is a message of its own above the cards, and left behind it would head an empty
    run. Its record goes with it, or it would name a message that no longer exists."""
    db_path, _, (round_id,) = await _seed(tmp_path, round_statuses=("FINAL",))
    await _announce(db_path, "penalty_records", 5001)
    await _banner(db_path, round_id, 7001)
    cog = await _make_cog(db_path)

    await _disable(cog)

    assert sorted(cog.bot.channels[VERDICTS_CHANNEL_ID].deleted_messages) == [5001, 7001]
    assert await _count(db_path, "verdict_banner_messages") == 0


async def test_a_banner_over_a_sanction_card_stays(tmp_path) -> None:
    """An auto-sack or auto-reserve card is the attendance module's, recorded nowhere, and stays
    where it is — so the banner over it stays too, as an amendment keeps it (2026-09-21)."""
    db_path, _, (round_id,) = await _seed(tmp_path, round_statuses=("FINAL",))
    await _banner(db_path, round_id, 7001, heads_sanctions=True)
    cog = await _make_cog(db_path)

    await _disable(cog)

    assert cog.bot.channels[VERDICTS_CHANNEL_ID].deleted_messages == []
    assert await _count(db_path, "verdict_banner_messages") == 1


async def test_an_open_submission_channel_is_closed(tmp_path) -> None:
    """A wizard left running would go on collecting results into a module that is off."""
    db_path, _, (round_id,) = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    cog = await _make_cog(db_path)
    submission_channel = _FakeChannel(8000)
    cog.bot.channels[8000] = submission_channel

    await _disable(cog)

    assert submission_channel.deleted is True


async def test_a_guild_out_of_cache_still_erases_the_rows(tmp_path) -> None:
    """A bot that cannot reach the messages is not a reason to half-erase the season.

    Nor to leave the league guessing what is still posted: every message is named with its link,
    built from the ids saved with the switch-off and the league's server as the bot records it,
    for removal by hand, and none is counted as removed (#439). Each of the four removals (the
    three messages and the round's submission channel) stops the queue until a league admin
    discards it.
    """
    db_path, _, _ = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    interaction, discarded = await _disable_discarding(await _make_cog(db_path, guild=False))

    assert discarded == 4
    assert await _count(db_path, "session_results") == 0
    assert await _count(db_path, "driver_standings_snapshots") == 0
    reply = updated_reply(interaction)
    assert "3 messages could not be removed — delete them by hand" in reply
    assert sorted(_left_standing(reply)) == sorted([
        _link(RESULTS_CHANNEL_ID, 1000),
        _link(STANDINGS_CHANNEL_ID, 2000),
        _link(STANDINGS_CHANNEL_ID, 3000),
    ])
    assert "0 results and standings message(s)" in reply


async def test_a_missing_channel_does_not_abort_the_purge(tmp_path) -> None:
    """A results channel deleted by hand must not leave the standings behind."""
    db_path, _, _ = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    cog = await _make_cog(db_path)
    del cog.bot.channels[RESULTS_CHANNEL_ID]

    await _disable(cog)

    assert await _count(db_path, "session_results") == 0
    assert cog.bot.channels[STANDINGS_CHANNEL_ID].deleted_messages != []


async def test_the_configuration_survives(tmp_path) -> None:
    """Settings are not output. The bot has always promised these come back untouched."""
    db_path, division_id, _ = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    await _disable(await _make_cog(db_path))

    assert await _count(db_path, "points_config_store") == 1
    assert await _count(db_path, "season_points_entries") == 1
    async with get_connection(db_path) as db:
        cur = await db.execute(
            "SELECT results_channel_id, standings_channel_id FROM division_results_config "
            "WHERE division_id = ?",
            (division_id,),
        )
        row = await cur.fetchone()
    assert (row["results_channel_id"], row["standings_channel_id"]) == (
        RESULTS_CHANNEL_ID,
        STANDINGS_CHANNEL_ID,
    )


# ---------------------------------------------------------------------------
# The league is told first
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="#830: the results-only disable is not yet the shared confirm-or-keep panel")
async def test_a_running_season_is_confirmed_even_with_attendance_off(tmp_path) -> None:
    """The half that was silent: a league without attendance got no warning at all. The warning
    is the bot's shared confirm-or-keep panel (`AskOnConfirmView`), offering "🔌 Disable and
    delete the results" beside "Keep it"."""
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    db_path, _, (round_id,) = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    cog = await _make_cog(db_path)
    interaction = _make_interaction()

    await cog._disable_results(interaction)

    warning = interaction.response.send_message.await_args.args[0]
    assert "destroys this season's results" in warning
    assert "none of this can be undone" in warning.lower()
    view = interaction.response.send_message.await_args.kwargs["view"]
    assert isinstance(view, _ConfirmDisableResultsView)
    assert isinstance(view, AskOnConfirmView)
    assert view.confirm.label == "🔌 Disable and delete the results"
    assert view.cancel.label == "Keep it"
    # Nothing written until the button is pressed.
    assert await _round_status(db_path, round_id) == "AWAITING_RESULTS"
    assert await _count(db_path, "session_results") == 1


async def test_the_warning_says_verdicts_are_taken_down(tmp_path) -> None:
    """They go with the results (decided 2026-09-21, #189), and the manager is told before
    confirming. The warning once said the bot could not take them back, which stopped being
    true the moment each verdict's message id was recorded."""
    db_path, _, _ = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    interaction = _make_interaction()

    await (await _make_cog(db_path))._disable_results(interaction)

    warning = interaction.response.send_message.await_args.args[0]
    assert "verdict already announced is removed from the verdicts channel" in warning
    assert "cannot take those back" not in warning


@pytest.mark.xfail(strict=True, reason="#830: the results disable's Keep it does not yet close with the shared kept line")
async def test_cancelling_erases_nothing(tmp_path) -> None:
    """"Keep it" erases nothing, and the panel itself reads "↩️ Kept. Results & Standings remains
    enabled and nothing was deleted.", with no buttons left (#750)."""
    db_path, _, (round_id,) = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    cog = await _make_cog(db_path)
    view = _view(cog)
    interaction = member_interaction(cog.bot, user=member(ACTOR_ID, ACTOR_NAME))

    await view.cancel.callback(interaction)

    assert await _round_status(db_path, round_id) == "AWAITING_RESULTS"
    assert await _count(db_path, "session_results") == 1
    [closed] = interaction.response.edit_message.await_args_list
    assert closed.kwargs["content"] == (
        "↩️ Kept. Results & Standings remains enabled and nothing was deleted."
    )
    assert closed.kwargs["view"] is None


async def test_the_reply_names_what_was_destroyed(tmp_path) -> None:
    db_path, _, _ = await _seed(tmp_path, round_statuses=("AWAITING_RESULTS",))
    interaction = await _disable(await _make_cog(db_path))

    reply = updated_reply(interaction)
    assert "This season's results are gone" in reply
    assert "1 round(s) closed with no results" in reply


async def test_an_open_amendment_is_closed_with_the_season(tmp_path) -> None:
    """**An amendment outlives the purge otherwise, and cannot be undone** (#345).

    It holds a snapshot of the round as it stood and a deadline by which the sweep reverts it.
    Once the purge has deleted the session the snapshot names, every sweep fails that foreign
    key and retries five minutes later for ever — and the channel it would have deleted stays
    open on a module that is off.
    """
    db_path, _, (round_id,) = await _seed(tmp_path, round_statuses=("FINAL",))
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
            "pre_amendment_state, expires_at) VALUES (?, 9100, '[\"FEATURE_RACE\"]', "
            "'2026-01-01T00:00:00', '{}', '2026-01-01T00:30:00')",
            (round_id,),
        )
        await db.commit()
    cog = await _make_cog(db_path)
    amend_channel = _FakeChannel(9100)
    cog.bot.channels[9100] = amend_channel

    await _disable(cog)

    assert amend_channel.deleted is True
    assert await _count(db_path, "round_amend_channels") == 0


async def test_an_open_amendment_is_forgotten_even_with_no_guild(tmp_path) -> None:
    """Deleting the channel needs a guild; forgetting the amendment does not — and a row that
    survived would name a session the purge went on to delete, which the sweep then fails to
    revert every five minutes for ever."""
    db_path, _, (round_id,) = await _seed(tmp_path, round_statuses=("FINAL",))
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
            "pre_amendment_state, expires_at) VALUES (?, 9100, '[\"FEATURE_RACE\"]', "
            "'2026-01-01T00:00:00', '{}', '2026-01-01T00:30:00')",
            (round_id,),
        )
        await db.commit()

    await _disable(await _make_cog(db_path, guild=False))

    assert await _count(db_path, "round_amend_channels") == 0
