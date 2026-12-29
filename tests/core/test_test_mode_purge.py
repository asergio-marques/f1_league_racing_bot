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
from tests.support.session_posts import record_session_post

# ── The stop notices still standing ───────────────────────────────────────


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
            (4, "QUEUED", None, None),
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
    """Core's: the hub panel, each division's lineup and calendar, the calendar of division 1
    standing in two messages (division 3 has posted neither), a review prompt and the reports beneath it, and the stop notices. A stopped job's
    notice is held; a cleared job's is a stale record, not held."""
    await db.execute("INSERT INTO server_configs (id, hub_message_id) VALUES (1, 1001)")
    for division_id, lineup, calendar in ((1, 1011, "[1012, 1013]"), (2, 1021, "[1022]")):
        await db.execute(
            "UPDATE divisions SET lineup_message_id = ?, calendar_message_ids = ? WHERE id = ?",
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
    return frozenset({1001, 1011, 1012, 1013, 1021, 1022, 1031, 1032, 1033, 1041})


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
    classification posts and their parts, a called-off note, a submission channel's four prompts
    and the parts of three, its message saying that the round waits, a config choice, a penalty's and an appeal's announcement and parts, a
    verdict banner, the announcements an amendment superseded and noted, and a review lock
    warning. The ids some of these keep as text are held as ids all the same."""
    await db.execute(
        "INSERT INTO session_results (round_id, division_id, session_type) "
        "VALUES (1, 1, 'RACE'), (2, 2, 'QUALIFYING')"
    )
    await record_session_post(db, 1, 1, "RACE", 3001, message_ids=[3001, 3002])
    await record_session_post(db, 2, 2, "QUALIFYING", 3011)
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
        "INSERT INTO called_off_notes (division_id, round_id, channel_id, message_id, "
        "channel_kind) VALUES (2, 2, '900', '3041', 'results')"
    )
    await db.execute(
        "INSERT INTO round_submission_channels (round_id, channel_id, created_at, "
        "prompt_message_id, resubmit_prompt_message_id, appeals_prompt_message_id, "
        "approval_message_id, prompt_message_ids, appeals_prompt_message_ids, "
        "approval_message_ids, waiting_message_id) VALUES (2, 901, ?, 3051, 3052, 3053, 3054, "
        "'[3055, 3051]', '[3056, 3053]', '[3057, 3054]', 3058)",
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
        3051, 3052, 3053, 3054, 3055, 3056, 3057, 3058, 3061, 3071, 3072, 3081, 3082, 3091, 3101, 3102, 3111,
    })


async def _attendance_messages(db) -> frozenset[int]:
    """Attendance's: each round's check-in call, with the last notice and the distribution
    posted beneath it where there were any, and each division's attendance sheet. Round 1's two
    notices and division 1's sheet each stand in two messages. The ids it keeps as text are held as
    ids all the same."""
    await db.execute(
        "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
        "posted_at, last_notice_msg_ids, distribution_msg_ids) VALUES "
        "(1, 1, '4001', '850', ?, '[4002, 4004]', '[4003, 4005]'), (2, 2, '4011', '851', ?, NULL, NULL)",
        (_POSTED_AT, _POSTED_AT),
    )
    await db.execute(
        "INSERT INTO attendance_division_config (division_id, attendance_channel_id, "
        "attendance_message_ids) VALUES (1, '852', '[4021, 4022]'), (2, '853', '[4031]'), "
        "(3, '854', NULL)"
    )
    return frozenset({4001, 4002, 4003, 4004, 4005, 4011, 4021, 4022, 4031})


async def _signup_messages(db) -> frozenset[int]:
    """Signup's: the information message in two parts (5000, then 5001 carrying the signup
    button) and the closed message in the signup channel, and the review panel and the correction
    choices of each driver who has them (the second driver's wizard has posted neither)."""
    await db.execute(
        "INSERT INTO signup_module_config (id, signup_channel_id, signup_button_message_id, "
        "signup_button_message_ids, signup_closed_message_id) "
        "VALUES (1, 860, 5001, '[5000, 5001]', 5002)"
    )
    await db.execute(
        "INSERT INTO signup_wizard_records (discord_user_id, signup_channel_id, last_activity_at, "
        "created_at, review_panel_message_id, correction_choices_message_id) "
        "VALUES ('77', 861, ?, ?, 5011, 5012), ('78', 862, ?, ?, NULL, NULL)",
        (_POSTED_AT, _POSTED_AT, _POSTED_AT, _POSTED_AT),
    )
    return frozenset({5000, 5001, 5002, 5011, 5012})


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

NO_WAITING_MESSAGE = pytest.mark.xfail(
    strict=True, reason="#1043: a submission's row keeps no id of its waiting message"
)

_HELD_CASES = [
    pytest.param("core", id="core"),
    pytest.param("weather", id="weather"),
    pytest.param("results", id="results"),
    pytest.param("attendance", id="attendance"),
    pytest.param("signup", id="signup"),
]


@NO_WAITING_MESSAGE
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
    ("divisions", "calendar_message_ids"): "core",
    ("season_review_prompts", "message_id"): "core",
    ("season_review_prompts", "report_message_ids"): "core",
    ("queued_change_steps", "notice_message_id"): "core",
    ("forecast_messages", "message_id"): "weather",
    ("forecast_messages", "message_ids"): "weather",
    ("session_results_posts", "results_message_id"): "results",
    ("session_results_posts", "results_message_ids"): "results",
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
    ("round_submission_channels", "prompt_message_ids"): "results",
    ("round_submission_channels", "appeals_prompt_message_ids"): "results",
    ("round_submission_channels", "approval_message_ids"): "results",
    ("round_submission_channels", "waiting_message_id"): "results",
    ("config_choices", "message_id"): "results",
    ("penalty_records", "announcement_message_id"): "results",
    ("penalty_records", "announcement_message_ids"): "results",
    ("appeal_records", "announcement_message_id"): "results",
    ("appeal_records", "announcement_message_ids"): "results",
    ("verdict_banner_messages", "message_id"): "results",
    ("round_amend_channels", "superseded_announcements"): "results",
    ("review_lock_warnings", "message_id"): "results",
    ("rsvp_embed_messages", "message_id"): "attendance",
    ("rsvp_embed_messages", "last_notice_msg_ids"): "attendance",
    ("rsvp_embed_messages", "distribution_msg_ids"): "attendance",
    ("attendance_division_config", "attendance_message_ids"): "attendance",
    ("signup_module_config", "signup_button_message_id"): "signup",
    ("signup_module_config", "signup_button_message_ids"): "signup",
    ("signup_module_config", "signup_closed_message_id"): "signup",
    ("signup_wizard_records", "review_panel_message_id"): "signup",
    ("signup_wizard_records", "correction_choices_message_id"): "signup",
}


@NO_WAITING_MESSAGE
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


# ── The change that carries a purge out ───────────────────────────────────

_KIND = "core.test_mode_purge"
#: The bot's own account in the change's league, its clock, and when the purge was confirmed.
_BOT = Account(1)
_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
#: The two channels the change's league holds messages in.
_PURGED, _OTHER = 700, 701


@pytest.fixture
async def purge_league(tmp_path):
    """The league's server in test mode, its interaction channel 100 and log channel 101, on the
    bot the entry point builds, its change queue's "now" pinned to `_NOW`; and channels 700 and
    701 on its server, empty until a test posts in them, where the bot may manage messages."""
    from tests.support.change_queue import (
        Clock,
        INTERACTION_CHANNEL_ID,
        LOG_CHANNEL_ID,
        league_bot,
        league_queue,
        seed_server,
        set_user,
    )

    path = str(tmp_path / "purge.db")
    await run_migrations(path)
    await seed_server(path)
    async with get_connection(path) as db:
        await db.execute("UPDATE server_configs SET test_mode_active = 1")
        await db.commit()
    bot = await league_bot(path, real_config=True)
    set_user(bot, _BOT)
    purged, other = _cleared(_PURGED), _cleared(_OTHER)
    known = {LOG_CHANNEL_ID: bot.log_channel, INTERACTION_CHANNEL_ID: bot.interaction_channel,
             _PURGED: purged, _OTHER: other}
    guild = MagicMock(spec=discord.Guild)
    guild.id = 12408
    guild.me = _BOT
    guild.get_channel = MagicMock(side_effect=known.get)
    purged.guild = other.guild = guild
    bot.get_channel = MagicMock(side_effect=known.get)
    bot.get_guild = MagicMock(return_value=guild)
    league_queue(bot, path, now=Clock(_NOW))
    return SimpleNamespace(bot=bot, db_path=path, purged=purged, other=other, guild=guild)


def _cleared(channel_id: int) -> Any:
    """A channel whose messages stand newest first in `messages`, each one deleted kept in
    `deleted`, read back as Discord's history reads it: only what was posted strictly before the
    time, or the snowflake, it is handed."""
    from tests.support.change_queue import history_channel

    channel = history_channel(channel_id)

    async def _history(*, limit: int | None = 100, before: Any = None, **_kwargs: Any) -> Any:
        standing = list(channel.messages)
        if before is not None:
            cut = getattr(before, "created_at", before)
            standing = [message for message in standing if message.created_at < cut]
        for message in standing if limit is None else standing[:limit]:
            yield message

    channel.history = _history
    return channel


def _stale(channel: Any, *, fails: Exception | None = None) -> Any:
    """A message of the bot's posted in *channel* the day before the purge, carrying no button;
    `fails` refuses its deletion."""
    from tests.support.change_queue import post_in

    message = post_in(channel, _BOT, fails=fails)
    message.created_at = _NOW - timedelta(days=1)
    message.components = []
    return message


def _payload(*channel_ids: int, sweep: bool = False) -> dict[str, Any]:
    """What a confirmed purge asks the change with: the channels previewed, the channel named, or
    "all" for a purge naming none, and when it was confirmed."""
    return {
        "channel_ids": list(channel_ids),
        "channel": "all" if sweep else channel_ids[0],
        "before": _NOW.isoformat(),
    }


async def _purge(league: Any, payload: dict[str, Any]) -> tuple[Any, int | None]:
    """Admin confirms a purge asked with *payload*; the queue is not run. Gives Admin's
    interaction and the change's id, None where it was refused."""
    from tests.support.change_queue import member_interaction

    interaction = member_interaction(league.bot)
    interaction.command = SimpleNamespace(qualified_name="test-mode purge")
    change_id = await league.bot.change_queue.ask(
        _KIND, payload, interaction=interaction, what="/test-mode purge"
    )
    return interaction, change_id


def _told(interaction: Any) -> str:
    """Everything Admin was told, the first answer and every update of it, as one text."""
    from tests.support.change_queue import updated_reply

    first = [str(c.args[0]) if c.args else str(c.kwargs.get("content", ""))
             for c in interaction.response.send_message.await_args_list]
    return "\n".join([*first, updated_reply(interaction)])


async def _purges(league: Any) -> list[dict[str, Any]]:
    from tests.support.change_queue import change_rows

    return [row for row in await change_rows(league.db_path) if row["kind"] == _KIND]


def _purge_lines(league: Any) -> list[str]:
    """The lines the log channel was sent recording a purge's success."""
    sent = [str(c.args[0]) if c.args else str(c.kwargs.get("content", ""))
            for c in league.bot.log_channel.send.await_args_list]
    return [line for line in sent if "/test-mode purge | Success" in line]


async def test_a_purge_is_refused_at_its_turn_once_test_mode_is_off(purge_league):
    """Channel 700 holds a stale message of the bot's. Admin confirms a purge of 700 while test
    mode is on; before its turn comes test mode is switched off. At its turn the purge is
    refused, saying test mode is off, and nothing is deleted."""
    from tests.support.change_queue import run_queue

    _stale(purge_league.purged)
    interaction, change_id = await _purge(purge_league, _payload(_PURGED))
    async with get_connection(purge_league.db_path) as db:
        await db.execute("UPDATE server_configs SET test_mode_active = 0")
        await db.commit()
    await run_queue(purge_league.bot)

    assert change_id is not None
    [change] = await _purges(purge_league)
    assert change["state"] == "REFUSED"
    assert "test mode" in _told(interaction)
    assert purge_league.purged.deleted == []


async def test_a_purge_is_refused_where_the_bot_may_not_manage_messages_when_named(purge_league):
    """Channel 700 holds a stale message of the bot's, but the bot may not manage messages
    there. Admin confirms a purge naming 700: it is refused at once, the refusal naming the
    channel, nothing is saved and the message stands."""
    from tests.support.change_queue import run_queue

    message = _stale(purge_league.purged)
    purge_league.purged.permissions_for = MagicMock(return_value=SimpleNamespace(
        view_channel=True, read_message_history=True, manage_messages=False,
    ))
    interaction, change_id = await _purge(purge_league, _payload(_PURGED))
    await run_queue(purge_league.bot)

    assert change_id is None
    assert await _purges(purge_league) == []
    assert "<#700>" in _told(interaction)
    assert purge_league.purged.messages == [message]


@pytest.mark.parametrize("unreachable", [
    pytest.param("gone", id="gone"),
    pytest.param("no-manage-messages", id="no-manage-messages"),
    pytest.param("read-refused-and-discarded", id="read-refused-and-discarded"),
])
async def test_a_purge_naming_no_channel_passes_over_one_it_cannot_clear_and_names_it(
    purge_league, unreachable
):
    """Channels 700 and 701 each hold a stale message of the bot's. Admin confirms a purge naming
    no channel, which previewed both; by its turn 701 is gone from the server, or one where the
    bot may not manage messages, or Discord refuses to let the bot read 701 back, which stops the
    queue at 701's job choosing its messages, and Admin discards that job. The purge goes ahead:
    700's message is deleted and 701's stands. Admin's reply says one channel was cleared and
    names 701 as passed over; the log line counts 700 alone among the channels cleared and names
    701 as passed over, never as a channel cleared of nothing."""
    from tests.support.change_queue import discard_job, http_error, run_queue, stopped_job

    _stale(purge_league.purged)
    kept = _stale(purge_league.other)
    interaction, change_id = await _purge(purge_league, _payload(_PURGED, _OTHER, sweep=True))
    if unreachable == "gone":
        purge_league.guild.get_channel = MagicMock(side_effect={
            _PURGED: purge_league.purged,
        }.get)
        known = purge_league.bot.get_channel.side_effect
        purge_league.bot.get_channel = MagicMock(
            side_effect=lambda channel_id: None if channel_id == _OTHER else known(channel_id)
        )
    elif unreachable == "no-manage-messages":
        purge_league.other.permissions_for = MagicMock(return_value=SimpleNamespace(
            view_channel=True, read_message_history=True, manage_messages=False,
        ))
    else:
        async def _refused(**_kwargs: Any) -> Any:
            raise http_error(discord.Forbidden, status=403, text="Missing Access")
            yield  # an async generator, as Discord's history is

        purge_league.other.history = _refused
    await run_queue(purge_league.bot)
    if unreachable == "read-refused-and-discarded":
        job = await stopped_job(purge_league.db_path)
        assert job is not None and job["name"] == "choose"
        await discard_job(purge_league.bot)
        await run_queue(purge_league.bot)

    assert change_id is not None
    [change] = await _purges(purge_league)
    assert change["state"] == "DONE"
    assert len(purge_league.purged.deleted) == 1
    assert purge_league.other.messages == [kept]
    told = _told(interaction)
    assert "in 1 channel(s)" in told
    assert "<#701>" in told.split("Passed over:", 1)[-1] and "Passed over:" in told
    [line] = _purge_lines(purge_league)
    assert "channels: <#700> 1\n" in line
    assert "passed over: <#701>" in line


@pytest.mark.parametrize("both_refused", [
    pytest.param(False, id="A refused"),
    pytest.param(True, id="A and B refused"),
])
async def test_a_purge_writes_one_log_line_with_its_counts_and_names_a_discarded_delete(
    purge_league, both_refused,
):
    """Channel 700 holds three stale messages of the bot's: the hub panel, which core holds a
    record of, then A and then B; Discord refuses to delete A. Admin confirms a purge of 700: B
    is deleted, the hub panel is left, and the queue stops at A's delete job, one job per
    message. Admin discards it: the purge completes with A and the hub panel standing, Admin's
    reply names A as not deleted, "1 message could not be deleted and a league admin discarded the
    job", with a link to A, and the log channel is sent one line for it naming Admin, the
    command and its success, channel 700, one message deleted and one that could not be. Where
    Discord refuses B as well, the queue stops at each delete job in turn and Admin discards
    both: A, B and the hub panel stand, the reply reads "2 messages could not be deleted and a
    league admin discarded their jobs", with a link to each, and the log line counts none
    deleted and two that could not be."""
    from tests.support.change_queue import (
        discard_job,
        http_error,
        run_queue,
        step_rows,
        stopped_job,
        updated_reply,
    )

    panel = _stale(purge_league.purged)
    async with get_connection(purge_league.db_path) as db:
        await db.execute("UPDATE server_configs SET hub_message_id = ?", (panel.id,))
        await db.commit()
    def refusal() -> Exception:
        return http_error(discord.Forbidden, status=403, text="Missing Permissions")

    a = _stale(purge_league.purged, fails=refusal())
    b = _stale(purge_league.purged, fails=refusal() if both_refused else None)
    interaction, _ = await _purge(purge_league, _payload(_PURGED))
    await run_queue(purge_league.bot)

    for _ in range(2 if both_refused else 1):
        job = await stopped_job(purge_league.db_path)
        assert job is not None and job["name"] == "delete_message"
        await discard_job(purge_league.bot)
        await run_queue(purge_league.bot)

    [change] = await _purges(purge_league)
    assert change["state"] == "DONE"
    names = [step["name"] for step in await step_rows(purge_league.db_path, change["id"])]
    assert names.count("delete_message") == 2
    if both_refused:
        assert purge_league.purged.messages == [b, a, panel]
        assert purge_league.purged.deleted == []
        told = ("⚠️ 2 messages could not be deleted and a league admin discarded their jobs: "
                f"{b.jump_url}, {a.jump_url}")
    else:
        assert purge_league.purged.messages == [a, panel]
        assert purge_league.purged.deleted == [b]
        told = ("⚠️ 1 message could not be deleted and a league admin discarded the job: "
                f"{a.jump_url}")
    assert told in updated_reply(interaction)
    [line] = _purge_lines(purge_league)
    assert "Admin" in line
    assert "<#700>" in line
    assert f"deleted: {0 if both_refused else 1}" in line
    assert f"could not delete: {2 if both_refused else 1}" in line


async def test_a_second_purge_of_the_same_channels_is_a_repeat_but_of_another_is_not(
    purge_league,
):
    """Admin confirms a purge of 700, which waits its turn. Asking the same purge of 700 again
    is refused as a repeat, nothing more saved; a purge of 701 is not a repeat, and is saved to
    run after it."""
    _stale(purge_league.purged)
    _stale(purge_league.other)

    _, first = await _purge(purge_league, _payload(_PURGED))
    again, repeat = await _purge(purge_league, _payload(_PURGED))
    _, another = await _purge(purge_league, _payload(_OTHER))

    assert first is not None
    assert repeat is None
    assert "already" in _told(again).lower()
    assert another is not None
    assert len(await _purges(purge_league)) == 2
