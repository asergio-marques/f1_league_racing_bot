"""`/test-mode purge` clears the bot's own stale posts and leaves every post a league relies on.

A purge deletes only the bot's messages, in the channels it covers, and spares every post any
part of the bot still holds a record of, in any season: the hub panel, lineups and calendars,
results and standings posts, verdicts, check-in calls, forecasts, the signup button, review
prompts and panels, and the queue's stop notices still standing. These pin what is held, how the
channels are chosen, and the change that carries the deletions out.
"""
from __future__ import annotations

import importlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import Account, button_rows
from tests.support.channel_uses import setting_channels_given
from tests.support.held_messages import held_messages_given, held_on

# ── The stop notices still standing ───────────────────────────────────────


@pytest.mark.xfail(strict=True, reason="#753: queue_records has no notice_message_ids_on yet")
async def test_notice_message_ids_on_returns_standing_stop_notices(tmp_path):
    """A stop notice stands while its job is stopped, and the purge must leave it.

    A job stopped on a running change keeps its notice; a job since cleared, and a job of a
    change since discarded, keep only a stale record of theirs, which is not a notice standing.
    """
    from leaguebot.framework.services.queue.queue_records import notice_message_ids_on

    path = str(tmp_path / "league.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        for change_id, state, done_at, notice in (
            (1, "RUNNING", None, 9001),
            (2, "DONE", "2026-12-01T10:00:00+00:00", 9002),
            (3, "DISCARDED", None, 9003),
            (4, "RUNNING", None, None),
        ):
            await db.execute(
                "INSERT INTO queued_changes (id, kind, dedup_key, payload, origin, state, what) "
                "VALUES (?, 'core.test', 'core.test', '{}', 'MEMBER', ?, 'a test change')",
                (change_id, state),
            )
            await db.execute(
                "INSERT INTO queued_change_steps (change_id, position, name, done_at, tries, "
                "failing_since, last_failure, notice_message_id, notice_channel_id) "
                "VALUES (?, 0, 'post', ?, 1, '2026-12-01T09:00:00+00:00', 'refused', ?, ?)",
                (change_id, done_at, notice, None if notice is None else 500),
            )
        await db.commit()

        standing = await notice_message_ids_on(db)

    assert set(standing) == {9001}


# ── What each part holds ──────────────────────────────────────────────────

_POSTED_AT = "2026-11-20T18:00:00+00:00"


async def _seed_league(db) -> None:
    """Two seasons, so that what an earlier one holds is seen to count: season 1 completed with
    division 1, season 2 live with divisions 2 and 3, and a round in each of 1 and 2."""
    await db.execute(
        "INSERT INTO seasons (id, start_date, status, season_number) VALUES "
        "(1, '2026-01-10', 'COMPLETED', 1), (2, '2026-09-05', 'ACTIVE', 2)"
    )
    await db.execute(
        "INSERT INTO divisions (id, season_id, name, mention_role_id, status) VALUES "
        "(1, 1, 'Old', 11, 'FINISHED'), (2, 2, 'Pro', 12, 'ACTIVE'), (3, 2, 'Am', 13, 'ACTIVE')"
    )
    await db.execute(
        "INSERT INTO rounds (id, division_id, round_number, format, scheduled_at) VALUES "
        "(1, 1, 1, 'NORMAL', '2026-02-01T18:00:00+00:00'), "
        "(2, 2, 1, 'NORMAL', '2026-10-01T18:00:00+00:00')"
    )


async def _core_messages(db) -> frozenset[int]:
    """Core's: the hub panel, each division's lineup and calendar (division 3 has posted
    neither), a review prompt and the reports beneath it, and the stop notices. A stopped job's
    notice is held; a cleared job's is a stale record, not held."""
    await db.execute("INSERT INTO server_configs (id, hub_message_id) VALUES (1, 1001)")
    for division_id, lineup, calendar in ((1, 1011, 1012), (2, 1021, 1022)):
        await db.execute(
            "UPDATE divisions SET lineup_message_id = ?, calendar_message_id = ? WHERE id = ?",
            (lineup, calendar, division_id),
        )
    await db.execute(
        "INSERT INTO season_review_prompts (message_id, season_id, channel_id, reviewer_id, "
        "review, report_message_ids, posted_at) VALUES (1031, 2, 600, 700, 'placements', "
        "'[1032, 1033]', ?)",
        (_POSTED_AT,),
    )
    for change_id, state, done_at, notice in (
        (1, "RUNNING", None, 1041),
        (2, "DONE", _POSTED_AT, 1042),
    ):
        await db.execute(
            "INSERT INTO queued_changes (id, kind, dedup_key, payload, origin, state, what) "
            "VALUES (?, 'core.test', 'core.test', '{}', 'MEMBER', ?, 'a test change')",
            (change_id, state),
        )
        await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, done_at, tries, "
            "failing_since, last_failure, notice_message_id, notice_channel_id) "
            "VALUES (?, 0, 'post', ?, 1, ?, 'refused', ?, 500)",
            (change_id, done_at, _POSTED_AT, notice),
        )
    return frozenset({1001, 1011, 1012, 1021, 1022, 1031, 1032, 1033, 1041})


async def _weather_messages(db) -> frozenset[int]:
    """Weather's: each forecast, every part of one posted in parts, and the one message of a
    forecast recorded before parts were kept."""
    await db.execute(
        "INSERT INTO forecast_messages (round_id, division_id, phase_number, message_id, "
        "posted_at, channel_id, message_ids) VALUES "
        "(1, 1, 1, 2001, ?, 800, '[2001, 2002]'), (2, 2, 2, 2011, ?, 801, NULL)",
        (_POSTED_AT, _POSTED_AT),
    )
    return frozenset({2001, 2002, 2011})


async def _results_messages(db) -> frozenset[int]:
    """Results': each session's results post and its parts, a round's standings and a season's
    classification posts and their parts, a called-off note, a submission channel's four prompts,
    a config choice, a penalty's and an appeal's announcement and parts, a verdict banner, the
    announcements an amendment superseded and noted, and a review lock warning. The ids some of
    these keep as text are held as ids all the same."""
    await db.execute(
        "INSERT INTO session_results (round_id, division_id, session_type, results_message_id, "
        "results_message_ids) VALUES (1, 1, 'RACE', 3001, '[3001, 3002]'), "
        "(2, 2, 'QUALIFYING', 3011, NULL)"
    )
    await db.execute(
        "INSERT INTO round_standings_posts (round_id, division_id, standings_message_id, "
        "constructor_standings_message_id, standings_message_ids, "
        "constructor_standings_message_ids) VALUES (2, 2, 3021, 3022, '[3021, 3023]', "
        "'[3022, 3024]')"
    )
    await db.execute(
        "INSERT INTO classification_posts (division_id, occasion, standings_message_id, "
        "constructor_standings_message_id, standings_message_ids, "
        "constructor_standings_message_ids) VALUES (1, 'SEASON_FINAL', 3031, 3032, "
        "'[3031, 3033]', '[3032, 3034]')"
    )
    await db.execute(
        "INSERT INTO called_off_notes (division_id, round_id, channel_id, message_id) "
        "VALUES (2, 2, '900', '3041')"
    )
    await db.execute(
        "INSERT INTO round_submission_channels (round_id, channel_id, created_at, "
        "prompt_message_id, resubmit_prompt_message_id, appeals_prompt_message_id, "
        "approval_message_id) VALUES (2, 901, ?, 3051, 3052, 3053, 3054)",
        (_POSTED_AT,),
    )
    await db.execute(
        "INSERT INTO config_choices (message_id, channel_id, round_id, session_type) "
        "VALUES (3061, 901, 2, 'RACE')"
    )
    await db.execute(
        "INSERT INTO penalty_records (penalty_type, description, justification, applied_by, "
        "applied_at, announcement_channel_id, announcement_message_id, announcement_message_ids) "
        "VALUES ('TIME', 'a penalty', 'a reason', '700', ?, '902', '3071', '[3071, 3072]')",
        (_POSTED_AT,),
    )
    await db.execute(
        "INSERT INTO appeal_records (penalty_type, description, justification, submitted_by, "
        "submitted_at, announcement_channel_id, announcement_message_id, "
        "announcement_message_ids) VALUES ('TIME', 'an appeal', 'a reason', '700', ?, '902', "
        "'3081', '[3081, 3082]')",
        (_POSTED_AT,),
    )
    await db.execute(
        "INSERT INTO verdict_banner_messages (round_id, channel_id, message_id, posted_at) "
        "VALUES (2, '902', '3091', ?)",
        (_POSTED_AT,),
    )
    await db.execute(
        "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at, "
        "superseded_announcements) VALUES (1, 903, '[\"RACE\"]', ?, ?)",
        (_POSTED_AT, '[{"anchor": "3101", "chunks": "[3101, 3102]", "channel_id": "902", '
                     '"driver_user_id": 77}]'),
    )
    await db.execute(
        "INSERT INTO review_lock_warnings (message_id, channel_id, due_at) VALUES (3111, 904, ?)",
        (_POSTED_AT,),
    )
    return frozenset({
        3001, 3002, 3011, 3021, 3022, 3023, 3024, 3031, 3032, 3033, 3034, 3041,
        3051, 3052, 3053, 3054, 3061, 3071, 3072, 3081, 3082, 3091, 3101, 3102, 3111,
    })


async def _attendance_messages(db) -> frozenset[int]:
    """Attendance's: each round's check-in call, with the last notice and the distribution
    posted beneath it where there were any, and each division's attendance sheet. The ids it
    keeps as text are held as ids all the same."""
    await db.execute(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at, last_notice_msg_id, distribution_msg_id) VALUES "
        "(1, 1, '4001', '850', ?, '4002', '4003'), (2, 2, '4011', '851', ?, NULL, NULL)",
        (_POSTED_AT, _POSTED_AT),
    )
    await db.execute(
        "INSERT INTO attendance_division_config (division_id, attendance_channel_id, "
        "attendance_message_id) VALUES (1, '852', '4021'), (2, '853', '4031'), (3, '854', NULL)"
    )
    return frozenset({4001, 4002, 4003, 4011, 4021, 4031})


async def _signup_messages(db) -> frozenset[int]:
    """Signup's: the signup button and the closed message in the signup channel, and the review
    panel of each driver who has one (the second driver's wizard has posted none)."""
    await db.execute(
        "INSERT INTO signup_module_config (id, signup_channel_id, signup_button_message_id, "
        "signup_closed_message_id) VALUES (1, 860, 5001, 5002)"
    )
    await db.execute(
        "INSERT INTO signup_wizard_records (discord_user_id, signup_channel_id, last_activity_at, "
        "created_at, review_panel_message_id) VALUES ('77', 861, ?, ?, 5011), "
        "('78', 862, ?, ?, NULL)",
        (_POSTED_AT, _POSTED_AT, _POSTED_AT, _POSTED_AT),
    )
    return frozenset({5001, 5002, 5011})


#: Each part that holds messages: the module and function the purge's hook asks it through,
#: and the seeding of every message column the part owns, handing back the ids it should hold.
#: Every part's columns are seeded in every case, so that a reader is seen to answer for its own
#: alone.
_PARTS = {
    "core": ("leaguebot.core.services.test_mode.test_mode_purge", "core_held_messages",
             _core_messages),
    "weather": ("leaguebot.weather.services.forecast_cleanup_service", "held_messages",
                _weather_messages),
    "results": ("leaguebot.results.services.module.results_purge_service", "held_messages",
                _results_messages),
    "attendance": ("leaguebot.attendance.services.hooks.attendance_hooks", "held_messages",
                   _attendance_messages),
    "signup": ("leaguebot.signup.services.signup_module_service", "held_messages",
               _signup_messages),
}

_HELD_CASES = [
    pytest.param("core", id="core", marks=pytest.mark.xfail(
        strict=True, reason="#753: core has no reader of the messages it holds yet")),
    pytest.param("weather", id="weather", marks=pytest.mark.xfail(
        strict=True, reason="#753: weather has no reader of the forecasts it holds yet")),
    pytest.param("results", id="results", marks=pytest.mark.xfail(
        strict=True, reason="#753: results has no reader of the posts it holds yet")),
    pytest.param("attendance", id="attendance", marks=pytest.mark.xfail(
        strict=True, reason="#753: attendance has no reader of the check-in posts it holds yet")),
    pytest.param("signup", id="signup", marks=pytest.mark.xfail(
        strict=True, reason="#753: signup has no reader of the posts it holds yet")),
]


@pytest.mark.parametrize("part", _HELD_CASES)
async def test_each_part_hands_the_purge_the_messages_it_holds(tmp_path, part):
    """Each part hands back exactly the messages it holds a record of, in any season, and no
    other part's; and the builder's hook signs it up, so the purge sees them."""
    path = str(tmp_path / "league.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await _seed_league(db)
        held = {name: await seed(db) for name, (_, _, seed) in _PARTS.items()}
        await db.commit()
    module, function, _ = _PARTS[part]
    reader = getattr(importlib.import_module(module), function)

    assert await reader(path) == held[part]
    assert held[part] <= await held_on(path)


#: Every column of the schema that records a message the bot posted, by (table, column), and the
#: part whose reader hands it to the purge. `round_amend_channels.superseded_announcements` is
#: named by hand: it keeps an amendment's superseded announcements as JSON under a name no pattern
#: finds. A column added, renamed or dropped breaks the guard below until it is named here and its
#: part's seeding above, and so its reader, answers for it.
_MESSAGE_COLUMNS = {
    ("server_configs", "hub_message_id"): "core",
    ("divisions", "lineup_message_id"): "core",
    ("divisions", "calendar_message_id"): "core",
    ("season_review_prompts", "message_id"): "core",
    ("season_review_prompts", "report_message_ids"): "core",
    ("queued_change_steps", "notice_message_id"): "core",
    ("forecast_messages", "message_id"): "weather",
    ("forecast_messages", "message_ids"): "weather",
    ("session_results", "results_message_id"): "results",
    ("session_results", "results_message_ids"): "results",
    ("round_standings_posts", "standings_message_id"): "results",
    ("round_standings_posts", "constructor_standings_message_id"): "results",
    ("round_standings_posts", "standings_message_ids"): "results",
    ("round_standings_posts", "constructor_standings_message_ids"): "results",
    ("classification_posts", "standings_message_id"): "results",
    ("classification_posts", "constructor_standings_message_id"): "results",
    ("classification_posts", "standings_message_ids"): "results",
    ("classification_posts", "constructor_standings_message_ids"): "results",
    ("called_off_notes", "message_id"): "results",
    ("round_submission_channels", "prompt_message_id"): "results",
    ("round_submission_channels", "resubmit_prompt_message_id"): "results",
    ("round_submission_channels", "appeals_prompt_message_id"): "results",
    ("round_submission_channels", "approval_message_id"): "results",
    ("config_choices", "message_id"): "results",
    ("penalty_records", "announcement_message_id"): "results",
    ("penalty_records", "announcement_message_ids"): "results",
    ("appeal_records", "announcement_message_id"): "results",
    ("appeal_records", "announcement_message_ids"): "results",
    ("verdict_banner_messages", "message_id"): "results",
    ("round_amend_channels", "superseded_announcements"): "results",
    ("review_lock_warnings", "message_id"): "results",
    ("rsvp_embed_messages", "message_id"): "attendance",
    ("rsvp_embed_messages", "last_notice_msg_id"): "attendance",
    ("rsvp_embed_messages", "distribution_msg_id"): "attendance",
    ("attendance_division_config", "attendance_message_id"): "attendance",
    ("signup_module_config", "signup_button_message_id"): "signup",
    ("signup_module_config", "signup_closed_message_id"): "signup",
    ("signup_wizard_records", "review_panel_message_id"): "signup",
}


async def test_every_column_that_records_a_message_is_held_from_the_purge(tmp_path):
    """Every column of the migrated schema whose name records a message (`message_id` or
    `msg_id` in it), and the amendment's superseded announcements, is one a part answers for, and
    that part's seeding gives it a value, so that the reader's case above shows the purge leaving
    it. Seeded part by part, each column is empty until its own part's seeding fills it."""
    path = str(tmp_path / "league.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        cursor = await db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        tables = [row[0] for row in await cursor.fetchall()]
        found = set()
        for table in tables:
            cursor = await db.execute(f'PRAGMA table_info("{table}")')
            found |= {
                (table, row[1]) for row in await cursor.fetchall()
                if "message_id" in row[1] or "msg_id" in row[1]
            }
        found.add(("round_amend_channels", "superseded_announcements"))

        assert found == set(_MESSAGE_COLUMNS)
        assert set(_MESSAGE_COLUMNS.values()) == set(_PARTS)

        await _seed_league(db)
        for part, (_, _, seed) in _PARTS.items():
            own = [key for key, owner in _MESSAGE_COLUMNS.items() if owner == part]
            for table, column in own:
                cursor = await db.execute(f'SELECT COUNT("{column}") FROM "{table}"')
                assert (await cursor.fetchone())[0] == 0, f"{table}.{column} filled before {part}"
            await seed(db)
            for table, column in own:
                cursor = await db.execute(f'SELECT COUNT("{column}") FROM "{table}"')
                assert (await cursor.fetchone())[0] > 0, f"{part} leaves {table}.{column} empty"


# ── Which messages a purge takes ──────────────────────────────────────────

#: The bot's own account, and a member's.
_ME = Account(1)
_MEMBER = Account(4242)
#: When the purge was confirmed: what it takes was posted before it.
_CONFIRMED = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def _reachable(channel_id: int, *, manage: bool = True) -> Any:
    """A text channel the bot may read back, and may manage messages in unless *manage* is
    False, holding no messages until `_posted` gives it some. Its history reads what stands,
    newest first, and as Discord's does it gives only what was posted strictly before the time,
    or the snowflake, it is handed."""
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = channel_id
    channel.mention = f"<#{channel_id}>"
    channel.messages = []
    channel.read = []
    channel.permissions_for = MagicMock(return_value=SimpleNamespace(
        view_channel=True, read_message_history=True, manage_messages=manage,
    ))

    async def _history(*, limit: int | None = 100, before: Any = None, **_kwargs: Any) -> Any:
        channel.read.append(before)
        standing = sorted(channel.messages, key=lambda message: message.id, reverse=True)
        if before is not None:
            cut = getattr(before, "created_at", before)
            standing = [message for message in standing if message.created_at < cut]
        for message in standing if limit is None else standing[:limit]:
            yield message

    channel.history = _history
    return channel


def _posted(channel: Any, message_id: int, author: Any, *, at: datetime,
            view: discord.ui.View | None = None) -> Any:
    """A message *author* posted in *channel* at *at*, carrying *view*'s buttons where given."""
    message = MagicMock(spec=discord.Message)
    message.id = message_id
    message.author = author
    message.channel = channel
    message.created_at = at
    message.components = button_rows(view)
    channel.messages.append(message)
    return message


async def _taken(channel: Any, *, held: frozenset[int] = frozenset()) -> set[int]:
    """The ids of the messages a purge confirmed at `_CONFIRMED` would take from *channel*."""
    from leaguebot.core.services.test_mode.test_mode_purge import purgeable

    return {message.id for message in await purgeable(channel, _ME, held, _CONFIRMED)}


@pytest.mark.xfail(strict=True, reason="#753: there is no purge choosing the messages to delete yet")
async def test_a_purge_deletes_only_the_bot_s_messages():
    """Channel 700 holds, oldest first, the bot's stale message 11, a member's message 12 and the
    bot's stale message 13, all posted the day before the purge was confirmed. The purge takes 11
    and 13, and never the member's."""
    channel = _reachable(700)
    yesterday = _CONFIRMED - timedelta(days=1)
    _posted(channel, 11, _ME, at=yesterday)
    _posted(channel, 12, _MEMBER, at=yesterday)
    _posted(channel, 13, _ME, at=yesterday)

    assert await _taken(channel) == {11, 13}


@pytest.mark.xfail(strict=True, reason="#753: there is no purge choosing the messages to delete yet")
async def test_a_purge_leaves_the_posts_the_bot_relies_on():
    """Channel 700 holds three of the bot's messages from the day before: 21, a post some part of
    the bot still holds a record of (a lineup, say); 22, a post still carrying a button (as a
    driver's signup buttons do, whose ids are kept nowhere); and 23, a stale post. The purge,
    handed 21 as held, takes 23 alone."""
    channel = _reachable(700)
    yesterday = _CONFIRMED - timedelta(days=1)
    _posted(channel, 21, _ME, at=yesterday)
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label="Sign up", custom_id="signup:start"))
    _posted(channel, 22, _ME, at=yesterday, view=view)
    _posted(channel, 23, _ME, at=yesterday)

    assert await _taken(channel, held=frozenset({21})) == {23}


@pytest.mark.xfail(strict=True, reason="#753: there is no purge choosing the messages to delete yet")
async def test_a_purge_spares_what_was_posted_after_it_was_confirmed():
    """Channel 700 holds the bot's message 31, posted a minute before the purge was confirmed,
    32 posted the moment it was confirmed (its own acknowledgement, say) and 33 a minute after.
    The purge takes 31 alone."""
    channel = _reachable(700)
    _posted(channel, 31, _ME, at=_CONFIRMED - timedelta(minutes=1))
    _posted(channel, 32, _ME, at=_CONFIRMED)
    _posted(channel, 33, _ME, at=_CONFIRMED + timedelta(minutes=1))

    assert await _taken(channel) == {31}


# ── Which channels a purge covers ─────────────────────────────────────────


async def _seed_channels(db) -> None:
    """Every kind of channel the bot holds, over two seasons (`_seed_league`'s): the server's
    interaction 100, log 101 and hub 102; the completed season's division 1 with lineup 110,
    calendar 111 and forecast 112, and its results 130, standings 131 and verdicts 132; the live
    season's division 2 with lineup 120, calendar 121 and forecast 122, and its check-in 140 and
    attendance 141; a check-in call posted in 142 before attendance's channel moved; signup's
    channel 150; a season review prompt posted in 170. And the channels the bot created: a
    driver's signup wizard 151, a round's submission channel 160 and its amendment channel 161."""
    await db.execute(
        "INSERT INTO server_configs (id, interaction_channel_id, log_channel_id, hub_channel_id) "
        "VALUES (1, 100, 101, 102)"
    )
    for division_id, lineup, calendar, forecast in ((1, 110, 111, 112), (2, 120, 121, 122)):
        await db.execute(
            "UPDATE divisions SET lineup_channel_id = ?, calendar_channel_id = ?, "
            "forecast_channel_id = ? WHERE id = ?",
            (lineup, calendar, forecast, division_id),
        )
    await db.execute(
        "INSERT INTO division_results_config (division_id, results_channel_id, "
        "standings_channel_id, penalty_channel_id) VALUES (1, 130, 131, '132')"
    )
    await db.execute(
        "INSERT INTO attendance_division_config (division_id, rsvp_channel_id, "
        "attendance_channel_id) VALUES (2, '140', '141')"
    )
    await db.execute(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at) VALUES (2, 2, '4011', '142', ?)",
        (_POSTED_AT,),
    )
    await db.execute("INSERT INTO signup_module_config (id, signup_channel_id) VALUES (1, 150)")
    await db.execute(
        "INSERT INTO signup_wizard_records (discord_user_id, signup_channel_id, last_activity_at, "
        "created_at) VALUES ('77', 151, ?, ?)",
        (_POSTED_AT, _POSTED_AT),
    )
    await db.execute(
        "INSERT INTO round_submission_channels (round_id, channel_id, created_at) "
        "VALUES (2, 160, ?)",
        (_POSTED_AT,),
    )
    await db.execute(
        "INSERT INTO round_amend_channels (round_id, channel_id, session_types, created_at) "
        "VALUES (1, 161, '[\"RACE\"]', ?)",
        (_POSTED_AT,),
    )
    await db.execute(
        "INSERT INTO season_review_prompts (message_id, season_id, channel_id, reviewer_id, "
        "review, posted_at) VALUES (1031, 1, 170, 700, 'placements', ?)",
        (_POSTED_AT,),
    )


@pytest.mark.xfail(strict=True, reason="#753: there is no purge choosing its channels yet")
async def test_a_purge_with_no_channel_covers_every_configured_channel_but_the_log(tmp_path):
    """The league holds every kind of channel `_seed_channels` gives, over a completed season and
    a live one. A purge naming no channel covers every one of them the bot posts to or reads
    from, in either season, core's and each module's alike, and the channels it posted in since
    moved; it leaves out the log channel 101, and the wizard, submission and amendment channels
    151, 160 and 161 the bot created, which only naming them reaches."""
    from leaguebot.core.services.test_mode.test_mode_purge import purge_channels

    path = str(tmp_path / "league.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await _seed_league(db)
        await _seed_channels(db)
        await db.commit()

    covered = await purge_channels(path, **setting_channels_given(path))

    assert set(covered) == {
        100, 102, 110, 111, 112, 120, 121, 122, 130, 131, 132, 140, 141, 142, 150, 170,
    }


# ── The preview ───────────────────────────────────────────────────────────


def _server(*channels: Any) -> Any:
    """The league's server, holding *channels* and no other, the bot in it as `_ME`."""
    known = {channel.id: channel for channel in channels}
    guild = MagicMock(spec=discord.Guild)
    guild.me = _ME
    guild.get_channel = MagicMock(side_effect=known.get)
    return guild


async def _server_league(tmp_path) -> str:
    """A league whose server's interaction channel is 100, its log channel 101 and its hub 102,
    and which holds no season yet."""
    path = str(tmp_path / "league.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (id, interaction_channel_id, log_channel_id, "
            "hub_channel_id) VALUES (1, 100, 101, 102)"
        )
        await db.commit()
    return path


async def _preview(path: str, guild: Any, *, channel_id: int | None) -> Any:
    """What a league admin is shown before confirming a purge of *channel_id*, or of every
    channel it covers for None, asked of the purge's one service call."""
    from leaguebot.core.services.test_mode.test_mode_purge import preview

    return await preview(
        path, guild, _ME, channel_id=channel_id, before=_CONFIRMED,
        **setting_channels_given(path), **held_messages_given(path),
    )


@pytest.mark.xfail(strict=True, reason="#753: there is no purge preview to refuse the log channel")
async def test_a_purge_naming_the_log_channel_is_refused(tmp_path):
    """The log channel 101 holds a stale message of the bot's. A league admin asks to purge 101
    by name: the preview refuses it, saying it is the log channel, counts nothing, and never
    reads the log channel back."""
    path = await _server_league(tmp_path)
    log = _reachable(101)
    _posted(log, 51, _ME, at=_CONFIRMED - timedelta(days=1))

    outcome = await _preview(path, _server(log), channel_id=101)

    assert outcome.refusal is not None and "log channel" in outcome.refusal
    assert not outcome.counts
    assert log.read == []


#: The ways the hub channel 102 can be out of the purge's reach: gone from the server, or one
#: where the bot may not manage messages.
_UNREACHABLE = [
    pytest.param(None, id="gone"),
    pytest.param(False, id="no-manage-messages"),
]


@pytest.mark.parametrize("manage", _UNREACHABLE)
@pytest.mark.xfail(strict=True, reason="#753: there is no purge preview to pass a channel over")
async def test_a_purge_refuses_a_channel_it_cannot_clear_when_named_and_passes_it_over_in_a_sweep(
    tmp_path, manage
):
    """The interaction channel 100 holds two stale messages of the bot's; the hub channel 102 is
    gone from the server, or one where the bot may not manage messages. Named outright, 102 is
    refused, the refusal naming it. In a purge naming no channel, 102 is passed over and named as
    passed over, and the purge goes ahead with 100's two messages counted; the log channel 101 is
    counted in neither."""
    path = await _server_league(tmp_path)
    interaction = _reachable(100)
    yesterday = _CONFIRMED - timedelta(days=1)
    _posted(interaction, 61, _ME, at=yesterday)
    _posted(interaction, 62, _ME, at=yesterday)
    log = _reachable(101)
    channels = [interaction, log]
    if manage is not None:
        channels.append(_reachable(102, manage=manage))
    guild = _server(*channels)

    named = await _preview(path, guild, channel_id=102)
    swept = await _preview(path, guild, channel_id=None)

    assert named.refusal is not None and "<#102>" in named.refusal
    assert not named.counts
    assert swept.refusal is None
    assert 102 in swept.passed_over
    assert swept.counts.get(100) == 2
    assert 102 not in swept.counts and 101 not in swept.counts
