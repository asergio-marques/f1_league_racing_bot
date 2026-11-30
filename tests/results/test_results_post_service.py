"""Tests for results_post_service.py — heading format and lifecycle labels.

Covers:
- _label_from_status: all three status values and fallback
- produce_session_results: heading + label appear in the sent message
- produce_standings: heading + label appear in the sent message
"""
from __future__ import annotations

import discord
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from leaguebot.results.services.publishing.results_post_service import _label_from_status
from leaguebot.framework.utils.hooks import AwaitedHook
from tests.support.change_queue import in_a_job


# ---------------------------------------------------------------------------
# _label_from_status — pure unit tests
# ---------------------------------------------------------------------------

class TestLabelFromStatus:
    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            ("AWAITING_REPORT_VERDICTS", "Provisional Results"),
            ("AWAITING_APPEAL_VERDICTS", "Post-Race Penalty Results"),
            ("FINAL", "Final Results"),
            ("UNKNOWN", "Results"),
            ("", "Results"),
        ],
        ids=["provisional", "post-race-penalty", "final", "unknown-fallback", "empty-fallback"],
    )
    def test_each_status_has_its_label(self, status, expected):
        """The three status labels are distinct, and anything else falls back to "Results"."""
        assert _label_from_status(status) == expected


# ---------------------------------------------------------------------------
# produce_session_results — heading and label in message content
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_session_results_include_heading_and_label(tmp_path):
    """produce_session_results must prepend 'heading\\nlabel\\n' to the table."""
    from leaguebot.framework.db.database import run_migrations, get_connection
    from leaguebot.results.services.publishing.results_post_service import produce_session_results
    from leaguebot.results.models.session_result import SessionResult, DriverSessionResult

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, interaction_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (1, 10, 20, 30)"
        )
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 3)"
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id) VALUES (?, 'Main', 777)",
            (season_id,),
        )
        division_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, status, scheduled_at) "
            "VALUES (?, 5, 'NORMAL', 'AWAITING_REPORT_VERDICTS', '2026-06-01T18:00:00+00:00')",
            (division_id,),
        )
        round_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (round_id, division_id),
        )
        session_result_id = cursor.lastrowid
        await db.commit()

    session_result = SessionResult(
        id=session_result_id,
        round_id=round_id,
        division_id=division_id,
        session_type="FEATURE_RACE",
        status="ACTIVE",
        config_name=None,
        submitted_by=None,
        submitted_at=None,
        results_message_id=None,
    )
    driver_rows: list[DriverSessionResult] = []

    captured_content: list[str] = []

    mock_channel = AsyncMock()
    async def fake_send(content, **kwargs):
        captured_content.append(content)
        msg = MagicMock()
        msg.id = 9999
        return msg
    mock_channel.send = fake_send

    mock_guild = MagicMock()
    mock_guild.get_member.return_value = None
    mock_guild.fetch_member = AsyncMock(side_effect=Exception("not found"))

    with in_a_job():
        await produce_session_results(
            db_path=db_path,
            session_result=session_result,
            driver_rows=driver_rows,
            points_map={},
            results_channel=mock_channel,
            guild=mock_guild,
            round_number=5,
            track_name="Monaco",
            label="Provisional Results",
            driver_names_read=AwaitedHook(),
        )

    assert len(captured_content) == 1
    content = captured_content[0]
    # Heading must contain season number, division, round, and session
    assert "Season 3" in content
    assert "Main" in content
    assert "Round 5" in content
    # Label must appear on its own line
    assert "Provisional Results" in content
    # Heading must come before label
    heading_pos = content.find("Season 3")
    label_pos = content.find("Provisional Results")
    assert heading_pos < label_pos


@pytest.mark.asyncio
async def test_session_results_label_appears_for_all_status_values(tmp_path):
    """Each of the three lifecycle label values must appear in the post content."""
    from leaguebot.framework.db.database import run_migrations, get_connection
    from leaguebot.results.services.publishing.results_post_service import produce_session_results
    from leaguebot.results.models.session_result import SessionResult, DriverSessionResult

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, interaction_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (1, 10, 20, 30)"
        )
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 1)"
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id) VALUES (?, 'Alpha', 777)",
            (season_id,),
        )
        division_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, status, scheduled_at) "
            "VALUES (?, 1, 'NORMAL', 'FINAL', '2026-06-01T18:00:00+00:00')",
            (division_id,),
        )
        round_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (round_id, division_id),
        )
        session_result_id = cursor.lastrowid
        await db.commit()

    session_result = SessionResult(
        id=session_result_id,
        round_id=round_id,
        division_id=division_id,
        session_type="FEATURE_RACE",
        status="ACTIVE",
        config_name=None,
        submitted_by=None,
        submitted_at=None,
        results_message_id=None,
    )

    mock_guild = MagicMock()
    mock_guild.get_member.return_value = None
    mock_guild.fetch_member = AsyncMock(side_effect=Exception("not found"))

    for status in ("AWAITING_REPORT_VERDICTS", "AWAITING_APPEAL_VERDICTS", "FINAL"):
        label = _label_from_status(status)
        captured: list[str] = []

        mock_channel = AsyncMock()
        async def fake_send(content, **kwargs):
            captured.append(content)
            msg = MagicMock()
            msg.id = 9999
            return msg
        mock_channel.send = fake_send

        with in_a_job():
            await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=mock_channel,
                guild=mock_guild,
                round_number=1,
                track_name="Monza",
                label=label,
                driver_names_read=AwaitedHook(),
            )

        assert label in captured[0], f"Label '{label}' not found for status {status}"


@pytest.mark.asyncio
@pytest.mark.xfail(
    strict=True, reason="#733: the posted table names only a driver who scored the bonus"
)
async def test_the_posted_table_names_the_stored_fastest_lap_holder_on_a_tie(tmp_path):
    """Two drivers tie on the lowest lap, neither scored, and the `FL:` line names the second:
    the posted table's fastest-lap footnote names the second."""
    from leaguebot.framework.db.database import run_migrations, get_connection
    from leaguebot.results.services.publishing.results_post_service import produce_session_results
    from leaguebot.results.models.session_result import (
        OutcomeModifier,
        RaceSessionResult,
        SessionResult,
    )

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, interaction_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (1, 10, 20, 30)"
        )
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 3)"
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id) VALUES (?, 'Main', 777)",
            (season_id,),
        )
        division_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, status, scheduled_at) "
            "VALUES (?, 5, 'NORMAL', 'FINAL', '2026-06-01T18:00:00+00:00')",
            (division_id,),
        )
        round_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "fl_driver_override) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', 102)",
            (round_id, division_id),
        )
        session_result_id = cursor.lastrowid
        await db.commit()

    session_result = SessionResult(
        id=session_result_id,
        round_id=round_id,
        division_id=division_id,
        session_type="FEATURE_RACE",
        status="ACTIVE",
        config_name=None,
        submitted_by=None,
        submitted_at=None,
        results_message_id=None,
    )
    driver_rows = [
        RaceSessionResult(
            id=position,
            session_result_id=session_result_id,
            driver_user_id=user_id,
            team_instance_id=500 + position,
            finishing_position=position,
            outcome=OutcomeModifier.CLASSIFIED,
            base_time_ms=5025678 + position,
            laps_behind=None,
            ingame_time_penalties_ms=0,
            postrace_time_penalties_ms=0,
            appeal_time_penalties_ms=0,
            fastest_lap="1:23.000",
            fastest_lap_bonus=0,
            points_awarded=0,
        )
        for position, user_id in ((1, 101), (2, 102))
    ]

    captured_content: list[str] = []
    mock_channel = AsyncMock()

    async def fake_send(content, **kwargs):
        captured_content.append(content)
        msg = MagicMock()
        msg.id = 9999
        return msg

    mock_channel.send = fake_send
    mock_guild = MagicMock()
    mock_guild.get_member.return_value = None
    mock_guild.fetch_member = AsyncMock(side_effect=Exception("not found"))

    with in_a_job():
        await produce_session_results(
            db_path=db_path,
            session_result=session_result,
            driver_rows=driver_rows,
            points_map={101: 25, 102: 18},
            results_channel=mock_channel,
            guild=mock_guild,
            round_number=5,
            track_name="Monaco",
            label="Final Results",
            driver_names_read=AwaitedHook(),
        )

    content = "\n".join(captured_content)
    assert "🏎 **Fastest lap** — <@102> — 1:23.000" in content


# ---------------------------------------------------------------------------
# produce_standings — heading and label in message content
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_produce_standings_includes_heading_and_label(tmp_path):
    """produce_standings must include the heading and label in the posted standings message."""
    from leaguebot.framework.db.database import run_migrations, get_connection
    from leaguebot.results.services.publishing.results_post_service import produce_standings

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, interaction_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (1, 10, 20, 30)"
        )
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 2)"
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id) VALUES (?, 'Beta', 777)",
            (season_id,),
        )
        division_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, status, scheduled_at) "
            "VALUES (?, 3, 'NORMAL', 'FINAL', '2026-06-01T18:00:00+00:00')",
            (division_id,),
        )
        round_id = cursor.lastrowid
        await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (round_id, division_id),
        )
        await db.commit()

    captured_content: list[str] = []
    mock_channel = AsyncMock()

    async def fake_send(content, **kwargs):
        captured_content.append(content)
        msg = MagicMock()
        msg.id = 8888
        return msg
    mock_channel.send = fake_send

    mock_guild = MagicMock()
    mock_guild.get_member.return_value = None
    mock_guild.get_role.return_value = None

    with in_a_job():
        await produce_standings(
            db_path=db_path,
            division_id=division_id,
            round_id=round_id,
            round_number=3,
            track_name="Silverstone",
            standings_channel=mock_channel,
            driver_snapshots=[],
            team_snapshots=[],
            guild=mock_guild,
            show_reserves=False,
            label="Final Results",
            driver_names_read=AwaitedHook(),
        )

    assert len(captured_content) == 1
    content = captured_content[0]
    assert "Season 2" in content
    assert "Beta" in content
    assert "Round 3" in content
    assert "Final Results" in content



@pytest.mark.parametrize(
    ("occasion", "subject"),
    [
        ("AFTER_ROUND", "Season 2 Beta round 3"),
        ("SEASON_FINAL", "Season 2 Beta — Final Classification"),
    ],
    ids=["after-round", "season-final"],
)
async def test_the_standings_pictures_are_named_for_the_season_the_division_and_the_round(
    tmp_path, occasion, subject
):
    """Season 2's division Beta, its round 3 raced, with the standings pictures switched on. The
    drawing is asked to name the pictures, in the log's notices and fault lines, by the season,
    the division and the round they stand after, or by the season, the division and the occasion
    where they stand after no round (image spec, render notices)."""
    from leaguebot.core.models.classification_occasion import ClassificationOccasion
    from leaguebot.framework.db.database import run_migrations, get_connection
    from leaguebot.image.services.aspects.image_standings_post import StandingsDrawn
    from leaguebot.results.services.publishing.results_post_service import produce_standings

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        season_id = (await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 2)"
        )).lastrowid
        division_id = (await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id) VALUES (?, 'Beta', 777)",
            (season_id,),
        )).lastrowid
        round_id = (await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, status, scheduled_at) "
            "VALUES (?, 3, 'NORMAL', 'FINAL', '2026-06-01T18:00:00+00:00')",
            (division_id,),
        )).lastrowid
        await db.commit()

    drawing = MagicMock()
    drawing.aspect_wanted = AsyncMock(return_value=True)
    drawing.draw_standings = AsyncMock(return_value=StandingsDrawn(applicable=False))
    channel = AsyncMock()
    channel.send = AsyncMock(return_value=MagicMock(id=8888))
    guild = MagicMock()
    guild.get_member.return_value = None
    guild.get_role.return_value = None

    with patch(
        "leaguebot.results.services.publishing.standings_drawing_composer.build_drawings",
        new=AsyncMock(return_value=(MagicMock(), MagicMock())),
    ), in_a_job():
        await produce_standings(
            db_path, division_id, round_id, 3, "Silverstone", channel, [], [], guild, False,
            "Final Results", drawing=drawing, driver_names_read=AwaitedHook(),
            occasion=ClassificationOccasion[occasion],
        )

    assert drawing.draw_standings.await_args.kwargs["subject"] == subject

# ---------------------------------------------------------------------------
# Standings composition — T018
#
# post_standings composed one message from both championships inline. It is now split so a
# per-championship fallback can post one section alone (Constitution XIV.7, v4.5.0). The
# split changed *how* the message is assembled and must not have changed what it says.
# ---------------------------------------------------------------------------

from leaguebot.results.services.publishing.results_post_service import (  # noqa: E402
    STANDINGS_CONSTRUCTORS,
    STANDINGS_DRIVERS,
    compose_standings_message,
    standings_section,
)

_HEADING = "**Season 3 Alpha Round 4 — Feature Race**"
_LABEL = "Provisional Results"
_DRIVERS = "1. <@1> — **25 pts**\n2. <@2> — **18 pts**"
_TEAMS = "1. <@&10> — **43 pts**"


def test_the_composed_message_is_byte_identical_to_the_previous_format():
    """The exact string post_standings built inline before the split."""
    expected = (
        f"{_HEADING}\n{_LABEL}\n\n"
        f"**Driver Standings**\n{_DRIVERS}\n\n"
        f"**Team Standings**\n{_TEAMS}"
    )
    actual = compose_standings_message(
        _HEADING,
        _LABEL,
        [
            standings_section(STANDINGS_DRIVERS, _DRIVERS),
            standings_section(STANDINGS_CONSTRUCTORS, _TEAMS),
        ],
    )
    assert actual == expected


def test_a_section_carries_its_own_sub_heading():
    """So that a section posted alone still says which championship it is."""
    assert standings_section(STANDINGS_DRIVERS, _DRIVERS).startswith(
        "**Driver Standings**\n"
    )
    assert standings_section(STANDINGS_CONSTRUCTORS, _TEAMS).startswith(
        "**Team Standings**\n"
    )


def test_one_championship_alone_carries_neither_the_other_nor_its_heading():
    """The fallback grain: never re-post what a surviving graphic already drew."""
    only_drivers = compose_standings_message(
        _HEADING, _LABEL, [standings_section(STANDINGS_DRIVERS, _DRIVERS)]
    )
    assert "**Driver Standings**" in only_drivers
    assert "**Team Standings**" not in only_drivers
    assert _TEAMS not in only_drivers
    # the heading and lifecycle label still ride on it — they are message text (XIV.16)
    assert only_drivers.startswith(f"{_HEADING}\n{_LABEL}\n\n")


def test_the_constructors_section_can_stand_alone_too():
    only_teams = compose_standings_message(
        _HEADING, _LABEL, [standings_section(STANDINGS_CONSTRUCTORS, _TEAMS)]
    )
    assert "**Team Standings**" in only_teams
    assert "**Driver Standings**" not in only_teams


def test_the_two_sections_posted_apart_say_everything_the_joint_message_says():
    """Both falling back must leave a league no worse informed (SC-006)."""
    joint = compose_standings_message(
        _HEADING,
        _LABEL,
        [
            standings_section(STANDINGS_DRIVERS, _DRIVERS),
            standings_section(STANDINGS_CONSTRUCTORS, _TEAMS),
        ],
    )
    apart = [
        compose_standings_message(
            _HEADING, _LABEL, [standings_section(STANDINGS_DRIVERS, _DRIVERS)]
        ),
        compose_standings_message(
            _HEADING, _LABEL, [standings_section(STANDINGS_CONSTRUCTORS, _TEAMS)]
        ),
    ]
    for body in (_DRIVERS, _TEAMS):
        assert body in joint
        assert sum(body in message for message in apart) == 1


# ---------------------------------------------------------------------------
# repost_channel_faults — established before a single row is overwritten (#187)
# ---------------------------------------------------------------------------


async def _seed_season_for_faults(tmp_path, divisions):
    """A season whose divisions carry the channels *divisions* names.

    *divisions* is ``[(name, results_channel_id, standings_channel_id), ...]``, either id
    being None for a channel the league never configured.

    Returns ``(db_path, season_id)``.
    """
    from leaguebot.framework.db.database import run_migrations, get_connection

    db_path = str(tmp_path / "faults.db")
    await run_migrations(db_path)

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, interaction_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (1, 10, 20, 30)"
        )
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 2)"
        )
        season_id = cursor.lastrowid
        for tier, (name, results_id, standings_id) in enumerate(divisions):
            cursor = await db.execute(
                "INSERT INTO divisions (season_id, name, mention_role_id, tier) "
                "VALUES (?, ?, 777, ?)",
                (season_id, name, tier),
            )
            division_id = cursor.lastrowid
            await db.execute(
                "INSERT INTO division_results_config "
                "(division_id, results_channel_id, standings_channel_id) VALUES (?, ?, ?)",
                (division_id, results_id, standings_id),
            )
        await db.commit()

    return db_path, season_id


def _permissions(**denied):
    """A permissions object granting everything except the names passed as False.

    A ``MagicMock`` rather than a real ``discord.Permissions``: the Pi runs apt's
    discord.py 2.5.0 and CI the pinned 2.7.1, and constructing library objects in a test
    is how a suite comes to pass on one and fail on the other.

    **Granting is the default, so a denial must be spelt correctly.** The validation reads
    permissions with ``getattr(permissions, name, False)`` and a ``MagicMock`` answers any
    attribute with a truthy child mock — so every permission is granted until named here.
    A **misspelt** keyword therefore grants rather than denies, and the test goes green
    while exercising the success path it was written to rule out. Every caller below pairs
    its denial with an assertion on the fault text for that reason: if the denial did not
    take, no fault is raised and the assertion fails rather than the test quietly passing.
    """
    permissions = MagicMock()
    for name, value in denied.items():
        setattr(permissions, name, value)
    return permissions


def _guild_for_faults(present=(501, 502), *, permissions=None, member=object()):
    """A guild holding *present* as text channels, each answering *permissions*.

    The bot's own member is stubbed on ``get_member`` rather than on ``guild.me``: the
    pre-flight resolves it through the member cache, because ``Guild.me`` reads
    ``self._state.user.id`` and so raises rather than returning ``None`` when the client
    has no user yet (#187).
    """
    guild = MagicMock()
    guild.id = 1
    guild.get_member = lambda _user_id: member

    def get_channel(channel_id):
        if channel_id not in present:
            return None
        channel = MagicMock(spec=discord.TextChannel)
        channel.id = channel_id
        channel.permissions_for.return_value = permissions or _permissions()
        return channel

    guild.get_channel = get_channel
    return guild


def _bot_with_images(*, enabled=False, toggles=None):
    """A bot whose image module is off by default, so no fault asks for Attach Files.

    ``user.id`` is set explicitly because the pre-flight looks the bot's own member up by
    it; a test that means to withhold the member sets ``bot.user`` to ``None``.
    """
    bot = MagicMock()
    bot.user.id = 4242
    wanted = toggles or {}
    # The image module's drawing answers whether an aspect could attach a file: the module on and
    # the aspect's toggle on.
    bot.image_drawing.aspect_attaches_files = AsyncMock(
        side_effect=lambda aspect: enabled and bool(wanted.get(aspect))
    )
    return bot


@pytest.mark.asyncio
async def test_repost_channel_faults_names_a_deleted_channel(tmp_path):
    """The first of the issue's two reproduction paths, caught before anything is written."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, 502)])

    faults = await repost_channel_faults(
        db_path, season_id, _guild_for_faults(present=(502,)), (bot := _bot_with_images()), drawing=bot.image_drawing
    )

    assert len(faults) == 1, faults
    assert "Alpha" in faults[0]
    assert "results channel" in faults[0]


@pytest.mark.asyncio
async def test_repost_channel_faults_names_a_channel_the_bot_cannot_post_to(tmp_path):
    """The issue's other reproduction path: Send Messages revoked on a live channel."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, 502)])

    faults = await repost_channel_faults(
        db_path, season_id,
        _guild_for_faults(permissions=_permissions(send_messages=False)),
        (bot := _bot_with_images()), drawing=bot.image_drawing,
    )

    assert len(faults) == 2, faults
    assert all("Send Messages" in line for line in faults)


@pytest.mark.asyncio
async def test_repost_channel_faults_wants_read_message_history(tmp_path):
    """A repost replaces what it posted and finds it with fetch_message, which needs it."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, None)])

    faults = await repost_channel_faults(
        db_path, season_id,
        _guild_for_faults(permissions=_permissions(read_message_history=False)),
        (bot := _bot_with_images()), drawing=bot.image_drawing,
    )

    assert len(faults) == 1, faults
    assert "Read Message History" in faults[0]


@pytest.mark.asyncio
async def test_repost_channel_faults_ignores_an_unconfigured_channel(tmp_path):
    """A division with no standings channel is ordinary configuration, not a fault (#187)."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, None)])

    faults = await repost_channel_faults(
        db_path, season_id, _guild_for_faults(present=(501,)), (bot := _bot_with_images()), drawing=bot.image_drawing
    )

    assert faults == []


@pytest.mark.asyncio
async def test_repost_channel_faults_asks_for_attach_files_only_with_graphics(tmp_path):
    """Attach Files is asked of a league that has the graphics on, and of no other (#187)."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, 502)])
    guild = _guild_for_faults(permissions=_permissions(attach_files=False))

    text_only = await repost_channel_faults(
        db_path, season_id, guild, (bot := _bot_with_images(enabled=False)), drawing=bot.image_drawing
    )
    assert text_only == [], "a text-only league was refused a permission it never uses"

    with_graphics = await repost_channel_faults(
        db_path, season_id, guild,
        (bot := _bot_with_images(enabled=True, toggles={"results": True, "standings": True})), drawing=bot.image_drawing,
    )
    assert len(with_graphics) == 2, with_graphics
    assert all("Attach Files" in line for line in with_graphics)


@pytest.mark.asyncio
async def test_repost_channel_faults_asks_per_aspect(tmp_path):
    """The standings aspect being on does not ask Attach Files of the results channel."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, 502)])

    faults = await repost_channel_faults(
        db_path, season_id,
        _guild_for_faults(permissions=_permissions(attach_files=False)),
        (bot := _bot_with_images(enabled=True, toggles={"standings": True})), drawing=bot.image_drawing,
    )

    assert len(faults) == 1, faults
    assert "standings channel" in faults[0]


@pytest.mark.asyncio
async def test_repost_channel_faults_refuses_a_channel_that_is_not_text(tmp_path):
    """A repointed id could hand the posting a category; both post functions type a
    TextChannel and nothing else enforces it."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, None)])
    guild = MagicMock()
    guild.id = 1
    guild.get_member = lambda _user_id: object()
    guild.get_channel = lambda channel_id: MagicMock(spec=discord.CategoryChannel)

    faults = await repost_channel_faults(db_path, season_id, guild, (bot := _bot_with_images()), drawing=bot.image_drawing)

    assert len(faults) == 1, faults
    assert "not a text channel" in faults[0]


@pytest.mark.asyncio
async def test_repost_channel_faults_reports_a_guild_the_bot_cannot_see(tmp_path):
    """Today this path overwrites the points and silently reposts nothing at all (#187)."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, 502)])

    faults = await repost_channel_faults(db_path, season_id, None, (bot := _bot_with_images()), drawing=bot.image_drawing)

    assert len(faults) == 1, faults
    assert "not in this server" in faults[0]


@pytest.mark.asyncio
async def test_repost_channel_faults_refuses_when_the_bot_member_is_unknown(tmp_path):
    """Without its own member object there is no permission arithmetic to do, and
    guessing would defeat the gate."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, 502)])

    # Not in the member cache.
    faults = await repost_channel_faults(
        db_path, season_id, _guild_for_faults(member=None), (bot := _bot_with_images()), drawing=bot.image_drawing
    )
    assert len(faults) == 1, faults
    assert "own permissions" in faults[0]

    # And the other way it can be unresolvable: the client has no user of its own yet.
    bot = _bot_with_images()
    bot.user = None
    faults = await repost_channel_faults(db_path, season_id, _guild_for_faults(), bot, drawing=bot.image_drawing)
    assert len(faults) == 1, faults
    assert "own permissions" in faults[0]


@pytest.mark.asyncio
async def test_repost_channel_faults_resolves_the_bot_member_from_the_cache(tmp_path):
    """The bot's own member is looked up by id, never taken from ``guild.me`` (#187). In a
    healthy division nothing is wrong, so nothing is reported and the amendment may proceed."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, 502)])
    guild = _guild_for_faults()
    looked_up: list[int] = []
    guild.get_member = lambda user_id: looked_up.append(user_id) or object()
    bot = _bot_with_images()
    bot.user.id = 4242

    faults = await repost_channel_faults(
        db_path, season_id, guild, bot, drawing=bot.image_drawing
    )

    assert faults == []
    assert looked_up == [4242], "the member was not resolved through the cache by id"


@pytest.mark.asyncio
async def test_repost_channel_faults_names_every_division_at_fault(tmp_path):
    """Five divisions failing is five things to repair; naming one buries the rest."""
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(
        tmp_path, [("Alpha", 501, None), ("Beta", 503, None), ("Gamma", 505, None)]
    )

    faults = await repost_channel_faults(
        db_path, season_id, _guild_for_faults(present=()), (bot := _bot_with_images()), drawing=bot.image_drawing
    )

    assert len(faults) == 3, faults
    assert [name in " ".join(faults) for name in ("Alpha", "Beta", "Gamma")] == [True] * 3


@pytest.mark.asyncio
async def test_repost_channel_faults_names_a_cancelled_division_s_deleted_channel(tmp_path):
    """A points approval reposts the raced rounds of a division since cancelled, so a results
    channel that division configured and the server has lost is named as a live division's is,
    and refuses the approval until it is set again."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.results.services.publishing.results_post_service import repost_channel_faults

    db_path, season_id = await _seed_season_for_faults(tmp_path, [("Alpha", 501, None)])
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET status = 'CANCELLED'")
        await db.commit()

    faults = await repost_channel_faults(
        db_path, season_id, _guild_for_faults(present=()), (bot := _bot_with_images()), drawing=bot.image_drawing
    )

    assert faults == ["**Alpha** — the results channel (id 501) is not in the server."]


# ---------------------------------------------------------------------------
# driver_standings_for_display — the order is taken on the name that is drawn (#143)
# ---------------------------------------------------------------------------


async def _seed_two_tied_drivers(tmp_path, server_id: int = 300):
    """A division whose two drivers are level on every criterion the championship scores.

    Returns ``(db_path, division_id, round_id)``. Nobody has raced, so nothing but the final
    tiebreak can separate them.
    """
    from leaguebot.framework.db.database import get_connection, run_migrations

    db_path = str(tmp_path / "tied.db")
    await run_migrations(db_path)

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, interaction_role_id, interaction_channel_id, log_channel_id) "
            "VALUES (?, 10, 20, 30)",
            (server_id,),
        )
        cur = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 1)"
        )
        season_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) "
            "VALUES (?, 'Alpha', 777, 888)",
            (season_id,),
        )
        division_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (?, 'Alpha', 'Alpha', 2, 0)",
            (division_id,),
        )
        team_id = cur.lastrowid
        for seat_number, user_id in enumerate((1, 2), start=1):
            cur = await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state) "
                "VALUES (?, 'ACTIVE')",
                (user_id,),
            )
            await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
                "VALUES (?, ?, ?)",
                (team_id, seat_number, cur.lastrowid),
            )
        cur = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, scheduled_at) "
            "VALUES (?, 1, 'NORMAL', '2026-01-01T18:00:00+00:00')",
            (division_id,),
        )
        round_id = cur.lastrowid
        await db.commit()

    return db_path, division_id, round_id


def _guild_naming(names: dict[int, str]):
    """A guild whose members carry *names*, resolved by ``get_member``."""
    guild = MagicMock()

    def _member(user_id):
        if user_id not in names:
            return None
        member = MagicMock()
        member.display_name = names[user_id]
        return member

    guild.get_member.side_effect = _member
    guild.fetch_member = AsyncMock(return_value=None)
    return guild


def _hook(db_path):
    """The hook signup answers how a driver is named, as the builder signs it up."""
    from types import SimpleNamespace

    from tests.support.review_workflows import sign_up_driver_names_read

    holder = SimpleNamespace(db_path=db_path)
    sign_up_driver_names_read(holder)
    return holder.driver_names_read


@pytest.mark.asyncio
async def test_the_posted_standings_are_ordered_on_the_resolved_names(tmp_path):
    """The order inverts with the names, so it cannot be the user id deciding it."""
    from leaguebot.results.services.publishing.results_post_service import driver_standings_for_display

    db_path, division_id, round_id = await _seed_two_tied_drivers(tmp_path)
    names_read = _hook(db_path)

    forwards = await driver_standings_for_display(
        db_path, division_id, round_id, _guild_naming({1: "zulu", 2: "alpha"}), names_read
    )
    backwards = await driver_standings_for_display(
        db_path, division_id, round_id, _guild_naming({1: "alpha", 2: "zulu"}), names_read
    )

    assert [s.driver_user_id for s in forwards] == [2, 1]
    assert [s.driver_user_id for s in backwards] == [1, 2]


@pytest.mark.asyncio
async def test_the_standings_fall_back_to_the_id_with_no_bot_in_scope(tmp_path):
    """Nothing to resolve a name from, so the tie falls to the ascending user id."""
    from leaguebot.results.services.publishing.results_post_service import driver_standings_for_display

    db_path, division_id, round_id = await _seed_two_tied_drivers(tmp_path, server_id=301)

    snaps = await driver_standings_for_display(
        db_path, division_id, round_id, _guild_naming({1: "zulu", 2: "alpha"}), None
    )

    assert [s.driver_user_id for s in snaps] == [1, 2]


@pytest.mark.asyncio
async def test_the_stored_order_matches_the_order_that_is_drawn(tmp_path):
    """The whole point of resolving names on the recomputation as well as on the posting.

    The names are resolved first and the cascade handed them, as a points approval's `names`
    job and its save do (#439)."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.results.services.standings import standings_service
    from leaguebot.results.services.publishing.results_post_service import (
        driver_standings_for_display,
        standings_display_names,
    )

    db_path, division_id, round_id = await _seed_two_tied_drivers(tmp_path, server_id=302)
    names_read = _hook(db_path)
    guild = _guild_naming({1: "zulu", 2: "alpha"})

    names = await standings_display_names(db_path, division_id, guild, names_read)
    async with get_connection(db_path) as db:
        await standings_service.cascade_recompute_from_round_on(db, division_id, round_id, names)
        await db.commit()
    drawn = await driver_standings_for_display(
        db_path, division_id, round_id, guild, names_read
    )

    async with get_connection(db_path) as db:
        rows = await (
            await db.execute(
                "SELECT driver_user_id FROM driver_standings_snapshots "
                "WHERE division_id = ? AND round_id = ? ORDER BY standing_position",
                (division_id, round_id),
            )
        ).fetchall()

    stored = [int(r["driver_user_id"]) for r in rows]
    assert stored == [s.driver_user_id for s in drawn]
    assert stored == [2, 1], "the tie should be settled by name, not by user id"


@pytest.mark.asyncio
async def test_the_cascade_falls_back_to_the_id_with_no_guild(tmp_path):
    """The one path that genuinely holds no guild still recomputes, ordered by id: no names
    are resolved, and the cascade is handed none."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.results.services.standings import standings_service
    from leaguebot.results.services.publishing.results_post_service import standings_display_names

    db_path, division_id, round_id = await _seed_two_tied_drivers(tmp_path, server_id=303)

    names = await standings_display_names(db_path, division_id, None, None)
    assert names is None
    async with get_connection(db_path) as db:
        await standings_service.cascade_recompute_from_round_on(db, division_id, round_id, names)
        await db.commit()

    async with get_connection(db_path) as db:
        rows = await (
            await db.execute(
                "SELECT driver_user_id FROM driver_standings_snapshots "
                "WHERE division_id = ? AND round_id = ? ORDER BY standing_position",
                (division_id, round_id),
            )
        ).fetchall()

    assert [int(r["driver_user_id"]) for r in rows] == [1, 2]


# ---------------------------------------------------------------------------
# The cascade reports what it could not post (#237)
#
# The gate #187 built ran before an *amendment* overwrote a season. The penalty and appeal
# approvals run the same cascade and had no gate at all: they delete each message before
# posting its replacement, so a channel that had gone missing cost the league the posting it
# already had, and the approval was logged as a success regardless.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_merge_faults_does_not_repeat_a_line():
    """The two reposts word an identical fault identically (#237 review).

    Both run over the same division, so a standings channel that has gone missing is found
    by each of them and described in the same words. Concatenating handed the manager the
    same bullet twice, reading as two problems to repair rather than one.
    """
    from leaguebot.results.services.publishing.results_post_service import merge_faults

    fault = "**Alpha** — the standings channel <#502> no longer exists."
    later = "The standings of round 2 were not reposted."

    assert merge_faults([fault], [fault, later]) == [fault, later]


@pytest.mark.asyncio
async def test_merge_faults_keeps_the_order_it_was_given():
    from leaguebot.results.services.publishing.results_post_service import merge_faults

    assert merge_faults(["a", "b"], ["c"], []) == ["a", "b", "c"]


# ---------------------------------------------------------------------------
# results_sync_hint — once the season is pending completion, the amendment is what reposts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_pending_completion_hint_names_results_rounds_amend(tmp_path):
    """Both sync commands are refused there, so the hint names the one command that reposts,
    by the name a manager now types (#462)."""
    from leaguebot.framework.db.database import get_connection, run_migrations
    from leaguebot.results.services.publishing.results_post_service import results_sync_hint

    db_path = str(tmp_path / "sync_hint.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number, stage) "
            "VALUES ('2026-01-01', 'ACTIVE', 3, 'PENDING_COMPLETION')"
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id) VALUES (?, 'Main', 777)",
            (season_id,),
        )
        division_id = cursor.lastrowid
        await db.commit()

    hint = await results_sync_hint(db_path, division_id)

    assert hint.startswith(
        "Repair the cause, then amend the round again with "
        "`/results rounds amend division_name:Main` — "
    )


# ---------------------------------------------------------------------------
# The producers post and nothing more (#439)
#
# `produce_session_results` and `produce_standings` send, and hand back what they put up and
# what it replaces: the change queue saves the new ids with a job's done mark and takes the old
# messages down as jobs of their own, once the new ones stand.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_producers_post_without_saving_or_deleting(tmp_path):
    from leaguebot.framework.db.database import get_connection
    from leaguebot.results.models.session_result import SessionResult
    from leaguebot.results.services.publishing.results_post_service import (
        PostedTable,
        get_standings_message_id,
        get_standings_message_ids,
        produce_session_results,
        produce_standings,
        set_standings_message_id_on,
    )
    from tests.support.review_league import (
        DIVISION_ID,
        OLD_RESULTS,
        OLD_STANDINGS,
        RESULTS_CHANNEL,
        ROUND_ID,
        STANDINGS_CHANNEL,
        channel,
        make_db,
    )

    continuation = OLD_STANDINGS + 1
    db_path = await make_db(
        tmp_path, attendance=False, config_name="Standard",
        round_status="AWAITING_REPORT_VERDICTS", verdicts_channel=True, other_division=False,
        appeals_prompt=None,
    )
    async with get_connection(db_path) as db:
        # The standings stand as two messages, the anchor and one continuation.
        await set_standings_message_id_on(
            db, DIVISION_ID, ROUND_ID, OLD_STANDINGS,
            message_ids=f"[{OLD_STANDINGS}, {continuation}]",
        )
        session_id = (await (await db.execute(
            "SELECT id FROM session_results WHERE round_id = ?", (ROUND_ID,))).fetchone())[0]
        await db.commit()

    async def _stored() -> tuple:
        async with get_connection(db_path) as db:
            results = await (await db.execute(
                "SELECT results_message_id, results_message_ids FROM session_results")).fetchone()
        standings = (
            await get_standings_message_id(db_path, DIVISION_ID, ROUND_ID),
            await get_standings_message_ids(db_path, DIVISION_ID, ROUND_ID),
        )
        return tuple(results), standings

    stored = await _stored()
    events: list[tuple[str, int, int]] = []
    results_channel = channel(RESULTS_CHANNEL, events)
    results_channel.seed(OLD_RESULTS, "provisional results")
    standings_channel = channel(STANDINGS_CHANNEL, events)
    standings_channel.seed(OLD_STANDINGS, "provisional standings")
    standings_channel.seed(continuation, "provisional standings, continued")
    guild = MagicMock()
    guild.get_member.return_value = None
    guild.get_role.return_value = None

    session = SessionResult(
        id=session_id, round_id=ROUND_ID, division_id=DIVISION_ID,
        session_type="FEATURE_RACE", status="ACTIVE", config_name="Standard",
        submitted_by=None, submitted_at=None, results_message_id=OLD_RESULTS,
    )

    async def _results(**kwargs) -> PostedTable:
        with in_a_job():
            return await produce_session_results(
                db_path, session, [], {}, results_channel, guild, 3, "Silverstone",
                "Provisional Results", **kwargs,
                driver_names_read=AwaitedHook(),
            )

    async def _standings(label: str = "Provisional Results", **kwargs) -> list[PostedTable]:
        with in_a_job():
            return await produce_standings(
                db_path, DIVISION_ID, ROUND_ID, 3, "Silverstone", standings_channel, [], [],
                guild, True, label, **kwargs,
                driver_names_read=AwaitedHook(),
            )

    # A session's results: posted afresh, the old posting handed back and left standing.
    posted = await _results()
    sent = [mid for kind, cid, mid in events if kind == "send" and cid == RESULTS_CHANNEL]
    assert posted == PostedTable(sent, [OLD_RESULTS])
    assert OLD_RESULTS in results_channel.messages

    # Standings that fit: edited in place, only the continuation it no longer fills handed back.
    assert await _standings() == [
        PostedTable([OLD_STANDINGS], [continuation], edited=True, championship="drivers")
    ]

    # Standings too long for one message: sent afresh, the whole previous posting handed back.
    long_label = "\n".join(f"Provisional line {n}" for n in range(200))
    tables = await _standings(long_label)
    assert len(tables) == 1 and len(tables[0].new) > 1
    assert tables[0].old == [OLD_STANDINGS, continuation]
    assert tables[0].edited is False

    assert not [event for event in events if event[0] == "delete"]
    assert {OLD_STANDINGS, continuation} <= set(standings_channel.messages)
    assert await _stored() == stored

    # The stored anchor deleted by hand: sent afresh, nothing handed back.
    del standings_channel.messages[OLD_STANDINGS]
    tables = await _standings()
    assert len(tables) == 1 and tables[0].old == [] and tables[0].edited is False

    # A session's results drawn as a picture: handed back with the posting it replaces, as a
    # text table is, for the caller's jobs to save and delete.
    import io

    drawing = MagicMock()
    drawing.draw_results = AsyncMock(
        return_value=(discord.File(io.BytesIO(b"\x89PNG"), filename="results.png"), ())
    )
    drawing.aspect_wanted = AsyncMock(return_value=True)
    with patch(
        "leaguebot.results.services.publishing.results_drawing_composer.build_drawing",
        new=AsyncMock(return_value=MagicMock()),
    ):
        posted = await _results(drawing=drawing)
    picture = [mid for kind, cid, mid in events if kind == "send" and cid == RESULTS_CHANNEL][-1]
    assert posted == PostedTable([picture], [OLD_RESULTS], drawn=True)
    # The standings drawn as pictures save and delete nothing either; what they report is
    # pinned in `test_image_standings_post.py`.
    from leaguebot.image.services.aspects.image_standings_post import StandingsDrawn

    drawing.draw_standings = AsyncMock(return_value=StandingsDrawn(
        applicable=True,
        drivers=discord.File(io.BytesIO(b"\x89PNG"), filename="drivers.png"),
        constructors=discord.File(io.BytesIO(b"\x89PNG"), filename="constructors.png"),
    ))
    await _standings(drawing=drawing)

    assert not [event for event in events if event[0] == "delete"]
    assert await _stored() == stored


async def test_the_public_reserves_reader_defaults_to_shown(tmp_path):
    """The public reserves reader, on a database built by the migrations, reads a division with
    no results configuration as showing its reserves, and one whose reserves are hidden as not."""
    import os

    from leaguebot.framework.db.database import get_connection, run_migrations
    from leaguebot.results.services.publishing.results_post_service import reserves_in_standings

    db_path = os.path.join(str(tmp_path), "reserves.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status, stage) "
            "VALUES (1, 1, '2026-01-01', 'ACTIVE', 'ONGOING')"
        )
        for division_id, name in ((11, "Pro"), (12, "Am")):
            await db.execute(
                "INSERT INTO divisions (id, season_id, name, tier, status, mention_role_id) "
                "VALUES (?, 1, ?, 1, 'ACTIVE', 555)",
                (division_id, name),
            )
        await db.execute(
            "INSERT INTO division_results_config (division_id, reserves_in_standings) "
            "VALUES (12, 0)"
        )
        await db.commit()

    assert await reserves_in_standings(db_path, 11) is True
    assert await reserves_in_standings(db_path, 12) is False
