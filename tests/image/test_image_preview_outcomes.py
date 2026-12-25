"""The previews that fabricate an outcome (045, US2 and US3).

Nine kinds draw data a league cannot configure in advance: a classification of a session not
yet run, a forecast not yet made, an attendance record not yet kept, a verdict no steward has
issued. What they must *not* fabricate is the league's own division, round, teams or drivers,
and these tests hold both halves of that line.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import aiosqlite
import pytest
from lxml import etree

from leaguebot.__main__ import LeaguePreviewSources
from leaguebot.attendance.services.hooks.preview_sources import AttendancePreviewSources
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.image.services.config.image_config_service import ImageConfigService
from leaguebot.image.services.preview.image_preview_service import (
    build_attendance_preview,
    build_results_preview,
    build_rsvp_preview,
    build_standings_preview,
    build_verdict_preview,
    build_weather_preview,
    resolve_context as _resolve_context,
)
from leaguebot.core.services.seasons.season_service import SeasonService
from tests.support.saves import create_image_defaults
from tests.support.teams import reserve_team_has_a_role


async def resolve_context(bot, *args, **kwargs):
    """`image_preview_service.resolve_context`, handed the hook signup answers how a driver is
    named, as the command hands it from the bot, so that the names and flags a preview draws are
    signup's."""
    from tests.support.review_workflows import sign_up_driver_names_read

    holder = SimpleNamespace(db_path=bot.db_path)
    sign_up_driver_names_read(holder)
    kwargs.setdefault("driver_names_read", holder.driver_names_read)
    return await _resolve_context(bot, *args, **kwargs)

SERVER_ID = 8383
NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
TRACK = "Albert Park Circuit"

#: The shipped templates, which a preview draws where the league has no template of its own.
_TEMPLATES = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"

#: Each phase's description, as the weather specification names it.
_PHASE_DESCRIPTIONS = {
    1: "Initial chance of rain",
    2: "Initial session forecast",
    3: "Final session forecast",
}


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "outcomes.db")
    await run_migrations(path)
    async with aiosqlite.connect(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 1, 2, 3)",
            (SERVER_ID,),
        )
        await db.commit()
    return path



def _drawing(db_path):
    """Image's drawing over the league's own configuration, the image module on, as the
    command hands it to the preview to ask whether a nationality is accepted."""
    from unittest.mock import AsyncMock, MagicMock

    from leaguebot.image.services.render.image_drawing import ImageDrawing
    from tests.support.switches import answer_switch

    modules = MagicMock()
    answer_switch(modules, "images", True)
    return ImageDrawing(
        modules, ImageConfigService(db_path), MagicMock(),
        renderer=MagicMock(), post_log=AsyncMock(), db_path=db_path,
    )


@pytest.fixture
async def bot(db_path):
    config_service = ImageConfigService(db_path)
    await create_image_defaults(config_service)
    return SimpleNamespace(
        db_path=db_path,
        season_service=SeasonService(db_path),
        image_config_service=config_service,
        preview_sources=LeaguePreviewSources(AttendancePreviewSources(db_path)),
        drawing=_drawing(db_path),
    )


@pytest.fixture
async def league(db_path):
    """Two teams of two seated drivers, and rounds of every format; the Reserve team's role set,
    so a division given a Reserve team draws it."""
    await reserve_team_has_a_role(db_path)
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES (?, 'ACTIVE', 3)",
            (NOW.date().isoformat(),),
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, status, tier) "
            "VALUES (?, 'Premier', 1, 'ACTIVE', 1)",
            (season_id,),
        )
        division_id = cursor.lastrowid

        for number, fmt in ((1, "NORMAL"), (2, "SPRINT"), (3, "ENDURANCE"), (4, "MYSTERY")):
            await db.execute(
                "INSERT INTO rounds (division_id, round_number, format, track_name, "
                "scheduled_at, status) VALUES (?, ?, ?, ?, ?, 'NOT_RUN')",
                (
                    division_id,
                    number,
                    fmt,
                    None if fmt == "MYSTERY" else TRACK,
                    (NOW + timedelta(days=14 * number)).isoformat(),
                ),
            )

        user_id = 9_100_000
        for team_name in ("Redline", "Bluewave"):
            cursor = await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
                "VALUES (?, ?, ?, 2, 0)",
                (division_id, team_name, team_name),
            )
            team_id = cursor.lastrowid
            for seat_number in (1, 2):
                cursor = await db.execute(
                    "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                    (team_id, seat_number),
                )
                seat_id = cursor.lastrowid
                cursor = await db.execute(
                    "INSERT INTO driver_profiles (discord_user_id, "
                    "current_state) VALUES (?, 'ACTIVE')",
                    (user_id,),
                )
                profile_id = cursor.lastrowid
                await db.execute(
                    "INSERT INTO signup_records (created_at, discord_user_id, "
                    "server_display_name, discord_username, nationality) "
                    "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?, 'British')",
                    (str(user_id), f"{team_name} {seat_number}", "d", ),
                )
                await db.execute(
                    "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                    "division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                    (profile_id, season_id, division_id, seat_id),
                )
                user_id += 1
        await db.commit()
    return division_id


async def _context(bot, *, round_number=None, **kwargs):
    return await resolve_context(
        bot, "Premier", round_number=round_number, **kwargs
    )


# ── Check-in call (T018) ──────────────────────────────────────────────────


class TestRsvpPreview:
    async def test_it_draws_the_rounds_own_values(self, bot, league):
        context = await _context(bot, round_number=1)

        requests = await build_rsvp_preview(bot, context)

        assert len(requests) == 1
        assert requests[0][1] == "rsvp_template"

    @pytest.mark.parametrize(
        ("round_number", "fmt", "count"),
        [(2, "SPRINT", 4), (1, "NORMAL", 2)],
        ids=["sprint-names-four", "two-session-names-two"],
    )
    async def test_a_round_names_as_many_sessions_as_its_format_runs(
        self, bot, league, round_number, fmt, count
    ):
        """The session list follows the round's own format, not a fabricated one."""
        from leaguebot.image.services.aspects.image_rsvp_service import session_names

        context = await _context(bot, round_number=round_number)

        assert context.round.format.value == fmt
        assert len(session_names(context.round.format.value)) == count

    @pytest.mark.parametrize(
        ("stored", "hours"),
        [((1, 5), 5), ((0, 5), 5), (None, 2)],
        ids=["stored-while-on", "stored-while-off", "none-stored-draws-the-default"],
    )
    async def test_the_check_in_preview_draws_the_deadline_the_league_configured(
        self, bot, league, db_path, stored, hours
    ):
        """Round 1 (two weeks out): the deadline drawn on `/images test rsvp` stands as many
        hours before the round as the league's stored check-in deadline, whether or not the
        attendance module is on, and two hours before it where none is stored."""
        from leaguebot.image.utils.svg_document import load_svg

        if stored is not None:
            async with get_connection(db_path) as db:
                await db.execute(
                    "INSERT INTO attendance_config (id, module_enabled, rsvp_deadline_hours) "
                    "VALUES (1, ?, ?)",
                    stored,
                )
                await db.commit()
        context = await _context(bot, round_number=1)

        [(_label, key, spec_builder)] = await build_rsvp_preview(bot, context)
        spec = spec_builder(load_svg(_TEMPLATES / f"{key}.svg"))

        def hour(drawn: str) -> int:
            return int(re.search(r"(\d{1,2}):\d{2}", drawn).group(1))

        assert (hour(spec.text["round_time"]) - hour(spec.text["deadline_time"])) % 12 == hours


# ── Results (T022) ────────────────────────────────────────────────────────


class TestResultsPreview:
    @pytest.mark.parametrize("round_number", [1, 3], ids=["normal", "endurance"])
    async def test_one_picture_per_session_of_a_round(self, bot, league, round_number):
        """A normal round and an endurance round run the same two feature sessions."""
        context = await _context(bot, round_number=round_number, require_teams=True)

        requests = await build_results_preview(bot, context)

        assert len(requests) == 2
        assert {r[1] for r in requests} == {
            "results_qualifying_template",
            "results_race_template",
        }

    async def test_a_sprint_round_draws_four(self, bot, league):
        """FR-023 — one per session the format runs, and a sprint runs four."""
        context = await _context(bot, round_number=2, require_teams=True)

        requests = await build_results_preview(bot, context)

        assert len(requests) == 4

    async def test_the_classification_is_over_the_leagues_own_drivers(self, bot, league):
        """The outcome is invented; who it happens to is not."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_race_rows

        context = await _context(bot, round_number=1, require_teams=True)
        role_of = {team.name: i + 1 for i, team in enumerate(context.teams)}

        rows = fabricate_race_rows(context.drivers, role_of, {}, sources=bot.preview_sources)

        assert {row.driver_user_id for row in rows} == {d.key for d in context.drivers}

    @pytest.mark.parametrize(
        "template_key, points",
        [
            pytest.param(
                "results_race_template",
                ["26", "25", "22", "20", "0", "0"],
                id="race",
            ),
            pytest.param(
                "results_qualifying_template", ["3", "2", "1", "0", "0", "0"], id="qualifying"
            ),
        ],
    )
    async def test_the_race_preview_draws_the_points_a_posting_would(
        self, bot, league, template_key, points
    ):
        """#839 — the drivers not classified score nothing, and the fastest lap's bonus is in
        its holder's points, as a posted session draws them (image spec, results pictures).

        A division of three teams with no driver seated draws six made-up drivers. The race
        has three on the lead lap, P2 holding the fastest lap, then the lapped car, the DNF
        and the DSQ; the qualifying ends with the DNS and the DSQ.
        """
        from leaguebot.image.utils.svg_document import load_svg

        async with get_connection(bot.db_path) as db:
            season = await (
                await db.execute("SELECT season_id FROM divisions WHERE id = ?", (league,))
            ).fetchone()
            cursor = await db.execute(
                "INSERT INTO divisions (season_id, name, mention_role_id, status, tier) "
                "VALUES (?, 'Six', 1, 'ACTIVE', 2)",
                (season["season_id"],),
            )
            division_id = cursor.lastrowid
            await db.execute(
                "INSERT INTO rounds (division_id, round_number, format, track_name, "
                "scheduled_at, status) VALUES (?, 1, 'NORMAL', ?, ?, 'NOT_RUN')",
                (division_id, TRACK, (NOW + timedelta(days=14)).isoformat()),
            )
            for team_name in ("Redline", "Bluewave", "Greenfield"):
                cursor = await db.execute(
                    "INSERT INTO team_instances (division_id, name, full_name, max_seats, "
                    "is_reserve) VALUES (?, ?, ?, 2, 0)",
                    (division_id, team_name, team_name),
                )
                for seat_number in (1, 2):
                    await db.execute(
                        "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                        (cursor.lastrowid, seat_number),
                    )
            await db.commit()

        context = await resolve_context(bot, "Six", round_number=1, require_teams=True)
        assert len(context.drivers) == 6

        requests = await build_results_preview(bot, context)
        spec_builder = next(spec for label, key, spec in requests if key == template_key)
        spec = spec_builder(load_svg(_TEMPLATES / f"{template_key}.svg"))

        assert [spec.text[f"row_{n}_points"] for n in range(1, 7)] == points


# ── Standings (T023) ──────────────────────────────────────────────────────


class TestStandingsPreview:
    async def test_both_championships_are_drawn(self, bot, league):
        """FR-025 — the drivers' table and the constructors' table alike."""
        context = await _context(bot, round_number=2, require_teams=True)

        requests = await build_standings_preview(bot, context)

        assert [r[1] for r in requests] == [
            "standings_drivers_template",
            "standings_constructors_template",
        ]
        # It stands after the round named.
        assert context.round.round_number == 2

    async def test_the_reserve_team_is_not_drawn_as_a_constructor(self, bot, league, db_path):
        """The reserve stands in for an absent regular; it never becomes a constructor row.

        Regression test: the reserve team used to be counted alongside the real teams,
        overflowing a template sized for the division's real constructors alone.
        """
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
                "VALUES (?, 'Reserve', 'Reserve', 1, 1)",
                (league,),
            )
            await db.commit()

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        constructors_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_constructors_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_constructors_template.svg")
        spec = constructors_spec_builder(root)

        assert spec.row_count == 2

    async def test_a_round_not_yet_run_is_empty_on_the_grid(self, bot, league):
        """FR-022 — the calendar already holds the round, but nothing has run it yet."""
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=1, require_teams=True)
        requests = await build_standings_preview(bot, context)

        drivers_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_drivers_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_drivers_template.svg")
        spec = drivers_spec_builder(root)

        assert spec.text["round_1_number"] == "1"
        assert "row_1_round_1_feature_race_result" in spec.text
        assert "row_1_round_2_feature_race_result" in spec.empty_quietly

    async def test_the_preview_grid_shows_the_highlights_a_league_would_see(
        self, bot, league
    ):
        """The preview reaches the highlights through the same funnel, with no code of its own.

        Both layers must appear, and the backgrounds must be spread over more than one row:
        the whole point of scattering the fabricated classifications is that a manager
        judging their template sees a grid, not a stripe down the winner's row.
        """
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=3, require_teams=True)
        requests = await build_standings_preview(bot, context)

        drivers_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_drivers_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_drivers_template.svg")
        spec = drivers_spec_builder(root)

        backgrounds = [key for key in spec.image_data if key.endswith("_background")]
        overlays = [key for key in spec.image_data if key.endswith("_fastest_lap")]
        assert backgrounds, "the preview drew no highlight at all"
        assert overlays, "the preview drew no fastest lap"

        rows = {key.split("_")[1] for key in backgrounds}
        assert len(rows) > 1, "every highlight fell on one row — the grid is a flat column"

    async def test_the_gap_to_the_leader_is_drawn_on_the_drivers_preview(
        self, bot, league
    ):
        """Regression: the preview drew the points and left the gap beside them blank.

        A preview stands against no reference round, so it passes no movement — and once
        passed no gaps either, on the mistaken reading that the two go together. They do
        not: the gap is arithmetic over the classification being drawn alone. A manager
        judging the template's `PTS · GAP` column saw half of what a posting would put
        there. The column is one value read two ways, so the two must reconcile.
        """
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        drivers_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_drivers_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_drivers_template.svg")
        spec = drivers_spec_builder(root)

        # The leader has no gap to draw and is emptied; everyone below carries one.
        assert "row_1_gap_to_leader" in spec.empty_quietly
        assert spec.text["row_2_gap_to_leader"].startswith("-")
        assert spec.text["row_2_gap_to_leader"] != "-0"
        leader_points = int(spec.text["row_1_points"])
        second_points = int(spec.text["row_2_points"])
        assert spec.text["row_2_gap_to_leader"] == f"-{leader_points - second_points}"

    async def test_the_gap_to_the_leader_is_drawn_on_the_constructors_preview(
        self, bot, league
    ):
        """The same omission stood on both championships, so both are pinned."""
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        constructors_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_constructors_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_constructors_template.svg")
        spec = constructors_spec_builder(root)

        assert "row_1_gap_to_leader" in spec.empty_quietly
        assert spec.text["row_2_gap_to_leader"].startswith("-")

    async def test_two_drivers_level_on_points_are_drawn_on_separate_positions(
        self, bot, league
    ):
        """#144 — the previous fixed ramp never produced a tie on a normal field."""
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        drivers_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_drivers_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_drivers_template.svg")
        spec = drivers_spec_builder(root)

        assert spec.text["row_2_position"] != spec.text["row_3_position"]
        assert spec.text["row_2_points"] == spec.text["row_3_points"]

    async def test_two_teams_level_on_points_are_drawn_on_separate_positions(
        self, bot, league, db_path
    ):
        """The same fabrication feeds the constructors table, so a third team draws its tie."""
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, 'Greenfield', 'Greenfield', 2, 0)",
                (league,),
            )
            await db.commit()

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        constructors_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_constructors_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_constructors_template.svg")
        spec = constructors_spec_builder(root)

        assert spec.text["row_2_position"] != spec.text["row_3_position"]
        assert spec.text["row_2_points"] == spec.text["row_3_points"]

    async def test_the_last_driver_and_the_last_team_are_drawn_on_no_points(
        self, bot, league
    ):
        """#144 — the previous ramp reached zero only from position 15 (drivers) or 13
        (teams), so a normal-sized division never showed a pointless entry either.
        """
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"

        drivers_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_drivers_template"
        )
        drivers_root = load_svg(root_dir / "standings_drivers_template.svg")
        drivers_spec = drivers_spec_builder(drivers_root)
        assert drivers_spec.text["row_4_points"] == "0"

        constructors_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_constructors_template"
        )
        constructors_root = load_svg(root_dir / "standings_constructors_template.svg")
        constructors_spec = constructors_spec_builder(constructors_root)
        assert constructors_spec.text["row_2_points"] == "0"

    async def test_one_driver_is_drawn_unseated_beside_the_team_fallback(
        self, bot, db_path, league
    ):
        """`/images test standings` after round 2 of the Premier division, whose two teams seat
        two drivers each: no row reads "Unseated", the leader being the only driver no other is
        level with. A third team, Greenfield, then seats two more: one driver's row reads
        "Unseated", and it is the driver on the fewest points above nought, other than the leader,
        whom no other driver is level with. Its badge is asked for with no datum, which the
        catalogue answers with the team folder's fallback and no notice; every other driver's row
        reads their team, and no constructor reads "Unseated"."""
        from leaguebot.image.utils.svg_document import load_svg

        async def drivers_spec():
            context = await _context(bot, round_number=2, require_teams=True)
            requests = await build_standings_preview(bot, context)
            builders = {key: spec for _label, key, spec in requests}
            return builders, builders["standings_drivers_template"](
                load_svg(_TEMPLATES / "standings_drivers_template.svg")
            )

        _builders, spec = await drivers_spec()
        rows = range(1, spec.row_count + 1)
        assert [n for n in rows if spec.text[f"row_{n}_team_name"] == "Unseated"] == []

        async with get_connection(db_path) as db:
            season_id = (
                await (await db.execute("SELECT season_id FROM divisions WHERE id = ?", (league,)))
                .fetchone()
            )[0]
            cursor = await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
                "VALUES (?, 'Greenfield', 'Greenfield', 2, 0)",
                (league,),
            )
            team_id = cursor.lastrowid
            for seat_number, user_id in ((1, 9_100_100), (2, 9_100_101)):
                cursor = await db.execute(
                    "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                    (team_id, seat_number),
                )
                seat_id = cursor.lastrowid
                cursor = await db.execute(
                    "INSERT INTO driver_profiles (discord_user_id, current_state) "
                    "VALUES (?, 'ACTIVE')",
                    (user_id,),
                )
                profile_id = cursor.lastrowid
                await db.execute(
                    "INSERT INTO signup_records (created_at, discord_user_id, "
                    "server_display_name, discord_username, nationality) "
                    "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'd', 'British')",
                    (str(user_id), f"Greenfield {seat_number}"),
                )
                await db.execute(
                    "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                    "division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                    (profile_id, season_id, league, seat_id),
                )
            await db.commit()

        builders, spec = await drivers_spec()
        rows = range(1, spec.row_count + 1)
        points = {n: int(spec.text[f"row_{n}_points"]) for n in rows}
        unseated = [n for n in rows if spec.text[f"row_{n}_team_name"] == "Unseated"]
        leader = max(points.values())
        alone = [
            n for n in rows
            if 0 < points[n] < leader and list(points.values()).count(points[n]) == 1
        ]

        assert alone, "the preview draws no driver it could draw as holding no seat"
        assert unseated == [min(alone, key=lambda n: points[n])]
        row = unseated[0]
        assert spec.image_data[f"row_{row}_team_image"] == ("team", "")
        assert f"row_{row}_team_image" not in spec.empty
        assert spec.catalogue.draws_fallback_when_absent(f"row_{row}_team_image")
        for n in rows:
            if n != row:
                assert spec.image_data[f"row_{n}_team_image"] == (
                    "team", spec.text[f"row_{n}_team_name"]
                )

        constructors = builders["standings_constructors_template"](
            load_svg(_TEMPLATES / "standings_constructors_template.svg")
        )
        assert sorted(
            constructors.text[f"row_{n}_team_name"]
            for n in range(1, constructors.row_count + 1)
        ) == ["Bluewave", "Greenfield", "Redline"]

    async def test_the_three_movement_markers_are_drawn_on_the_drivers_preview(
        self, bot, league
    ):
        """#144 — movement was omitted outright; a preview can fabricate a reference round.

        The four-driver fixture puts the gain on row 2, the loss on row 3, and the hold on
        rows 1 and 4 (`fabricate_standings_previous_positions`).
        """
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        drivers_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_drivers_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_drivers_template.svg")
        spec = drivers_spec_builder(root)

        markers = {
            spec.image_data[f"row_{row}_position_change_marker"][1] for row in (1, 2, 3, 4)
        }
        assert markers == {"position_change_gained", "position_change_lost", "position_change_none"}

    async def test_the_three_movement_markers_are_drawn_on_the_constructors_preview(
        self, bot, league, db_path
    ):
        """The same fabrication feeds the constructors table, so a third team draws its
        own gain and loss.
        """
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, 'Greenfield', 'Greenfield', 2, 0)",
                (league,),
            )
            await db.commit()

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        constructors_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_constructors_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_constructors_template.svg")
        spec = constructors_spec_builder(root)

        markers = {
            spec.image_data[f"row_{row}_position_change_marker"][1] for row in (1, 2, 3)
        }
        assert "position_change_gained" in markers
        assert "position_change_lost" in markers

    async def test_a_reserve_driver_is_drawn_in_the_drivers_classification(
        self, bot, league, db_path
    ):
        """#144 — `_racing_drivers` excluded the reserve team wholesale, so a preview never
        exercised `driver_is_drawn`'s reserve branch at all.
        """
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        async with get_connection(db_path) as db:
            cursor = await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, 'Reserve', 'Reserve', 1, 1)",
                (league,),
            )
            team_id = cursor.lastrowid
            cursor = await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 1)",
                (team_id,),
            )
            seat_id = cursor.lastrowid
            cursor = await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state) "
                "VALUES (?, 'ACTIVE')",
                # Bound, never written into the SQL: a literal 9_200_000 is Python's digit
                # separator, which only SQLite 3.46 and later accepts in a query.
                (9_200_000,),
            )
            profile_id = cursor.lastrowid
            await db.execute(
                "INSERT INTO signup_records (created_at, discord_user_id, server_display_name, "
                "discord_username, nationality) VALUES ('2026-01-01T00:00:00+00:00', '9200000', 'Reserve 1', 'r', "
                "'British')"
            )
            season_id = (
                await (await db.execute("SELECT season_id FROM divisions WHERE id = ?", (league,))).fetchone()
            )["season_id"]
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                (profile_id, season_id, league, seat_id),
            )
            await db.commit()

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        drivers_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_drivers_template"
        )
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "standings_drivers_template.svg")
        spec = drivers_spec_builder(root)

        assert spec.row_count == 5
        assert spec.text["row_5_driver_name"] == "Reserve 1"

        # The reserve is also the driver the preceding round does not hold: their movement
        # group leaves whole, where every regular's is drawn.
        assert "row_5_position_change_group" in spec.remove
        assert "row_5_position_change_marker" not in spec.image_data
        assert "row_4_position_change_marker" in spec.image_data

    @pytest.mark.xfail(strict=True, reason="#909: the invented standings take the teams in the order they were made")
    async def test_a_driver_is_absent_and_a_reserve_stands_in_for_one_round(
        self, bot, league, db_path
    ):
        """#144 — every regular was scattered into every round; none of the cases the spec
        asks for (an absence, a stand-in, an empty car, a team scoring nothing in a round)
        could ever occur.

        The division's teams stand alphabetically by full name, Bluewave, Greenfield, Redline
        (#909), and it is the last of them that loses a driver and the one before it whose driver
        the reserve stands in for.

        Every team seats two, the commonest division there is — and the one a first cut
        of the substitution skipped altogether, its two last regulars being teammates.

        Previewed after round 2, all of it falls in round 2, the latest round run. The reserve's
        row on the drivers' picture holds results in that round alone, the ones the constructors'
        picture shows on the car they drove (#911).
        """
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        async with get_connection(db_path) as db:
            season_id = (
                await (
                    await db.execute("SELECT season_id FROM divisions WHERE id = ?", (league,))
                ).fetchone()
            )["season_id"]

            user_id = 9_300_000
            for team_name, seats, is_reserve in (("Greenfield", 2, 0), ("Reserve", 1, 1)):
                cursor = await db.execute(
                    "INSERT INTO team_instances (division_id, name, full_name, max_seats, "
                    "is_reserve) VALUES (?, ?, ?, ?, ?)",
                    (league, team_name, team_name, seats, is_reserve),
                )
                team_id = cursor.lastrowid
                for seat_number in range(1, seats + 1):
                    cursor = await db.execute(
                        "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                        (team_id, seat_number),
                    )
                    seat_id = cursor.lastrowid
                    cursor = await db.execute(
                        "INSERT INTO driver_profiles (discord_user_id, current_state) "
                        "VALUES (?, 'ACTIVE')",
                        (user_id,),
                    )
                    profile_id = cursor.lastrowid
                    await db.execute(
                        "INSERT INTO signup_records (created_at, discord_user_id, server_display_name, "
                        "discord_username, nationality) VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'd', 'British')",
                        (str(user_id), f"{team_name} {seat_number}"),
                    )
                    await db.execute(
                        "INSERT INTO driver_season_assignments (driver_profile_id, "
                        "season_id, division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                        (profile_id, season_id, league, seat_id),
                    )
                    user_id += 1
            await db.commit()

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_standings_preview(bot, context)

        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"

        constructors_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_constructors_template"
        )
        constructors_root = load_svg(root_dir / "standings_constructors_template.svg")
        spec = constructors_spec_builder(constructors_root)

        # Redline's second driver sits round 2 out and Greenfield's second is replaced by the
        # reserve. The two teams are level on points, so each row is found by its team's name.
        # Rows past the field have their cars removed too, so every assertion names its row.
        row_of = {
            spec.text[f"row_{n}_team_name"]: f"row_{n}" for n in range(1, spec.row_count + 1)
        }
        redline, greenfield = row_of["Redline"], row_of["Greenfield"]
        removed = set(spec.remove)

        # A car nobody drove: Redline's second, for round 2 alone.
        assert f"{redline}_round_2_driver_2_group" in removed
        assert f"{redline}_round_2_driver_1_group" not in removed
        assert f"{redline}_round_1_driver_2_group" not in removed

        # The stand-in fills the car Greenfield's absent driver left, so both still stand.
        assert f"{greenfield}_round_2_driver_1_group" not in removed
        assert f"{greenfield}_round_2_driver_2_group" not in removed

        # A team conferred no points in one of the rounds run: Redline's remaining car
        # finished at the back, so no cell of theirs in round 2 carries a highlight.
        assert not [
            key
            for key in spec.image_data
            if key.startswith(f"{redline}_round_2_") and key.endswith("_background")
        ]

        drivers_spec_builder = next(
            spec for label, key, spec in requests if key == "standings_drivers_template"
        )
        drivers_spec = drivers_spec_builder(load_svg(root_dir / "standings_drivers_template.svg"))
        [reserve_row] = [
            n for n in range(1, drivers_spec.row_count + 1)
            if drivers_spec.text[f"row_{n}_driver_name"] == "Reserve 1"
        ]
        assert _drawn_results(drivers_spec, f"row_{reserve_row}_round_1_") == {}
        stood_in = _drawn_results(drivers_spec, f"row_{reserve_row}_round_2_")
        assert set(stood_in) == {
            "sprint_qualifying_result", "sprint_race_result",
            "feature_qualifying_result", "feature_race_result",
        }
        assert stood_in == _drawn_results(spec, f"{greenfield}_round_2_driver_2_")

    @pytest.mark.parametrize(
        ("unseated", "cancelled", "round_number", "regulars"),
        [
            pytest.param(
                (9_100_002, 9_100_003), False, 2, ["Redline 1", "Redline 2"],
                id="one-regular-team-with-drivers",
            ),
            pytest.param(
                (9_100_001, 9_100_003), True, 1, ["Bluewave 1", "Redline 1"],
                id="no-round-run",
                marks=pytest.mark.xfail(
                    strict=True, reason="#909: the invented standings take the teams in the order they were made"
                ),
            ),
        ],
    )
    async def test_a_reserve_who_stands_in_for_nobody_is_not_drawn(
        self, bot, league, db_path, unseated, cancelled, round_number, regulars
    ):
        """A reserve is seated beside two regular drivers. Either both drive for Redline, Bluewave
        seating nobody, and the preview is drawn after round 2; or each of the two teams seats one,
        and it is drawn after round 1, which is cancelled. The drivers' picture lists the two
        regulars alone, in the order of their teams, alphabetically by full name (#909), the last
        of them on no points."""
        from leaguebot.image.utils.svg_document import load_svg

        await _unseat(db_path, unseated)
        await _seat_reserves(db_path, league, 1)
        if cancelled:
            async with get_connection(db_path) as db:
                await db.execute(
                    "UPDATE rounds SET status = 'CANCELLED' "
                    "WHERE division_id = ? AND round_number = ?",
                    (league, round_number),
                )
                await db.commit()

        context = await _context(bot, round_number=round_number, require_teams=True)
        builders = {key: spec for _label, key, spec in await build_standings_preview(bot, context)}
        spec = builders["standings_drivers_template"](
            load_svg(_TEMPLATES / "standings_drivers_template.svg")
        )

        assert [
            spec.text[f"row_{n}_driver_name"] for n in range(1, spec.row_count + 1)
        ] == regulars
        assert spec.text[f"row_{spec.row_count}_points"] == "0"

    async def test_a_division_seating_only_reserves_lists_them_with_no_results(
        self, bot, league, db_path
    ):
        """Redline and Bluewave seat nobody and five reserves are seated, the smallest field with
        both a driver on no points and one a field of regulars would draw as Unseated. Previewed
        after round 2, the drivers' picture lists each of the five once under the Reserve team,
        only the last on no points and none with a result in any round, and the constructors'
        picture lists the two racing teams with no result for any car."""
        from leaguebot.image.utils.svg_document import load_svg

        await _unseat(db_path, (9_100_000, 9_100_001, 9_100_002, 9_100_003))
        await _seat_reserves(db_path, league, 5)

        context = await _context(bot, round_number=2, require_teams=True)
        builders = {key: spec for _label, key, spec in await build_standings_preview(bot, context)}
        drivers = builders["standings_drivers_template"](
            load_svg(_TEMPLATES / "standings_drivers_template.svg")
        )
        constructors = builders["standings_constructors_template"](
            load_svg(_TEMPLATES / "standings_constructors_template.svg")
        )

        rows = range(1, drivers.row_count + 1)
        assert sorted(drivers.text[f"row_{n}_driver_name"] for n in rows) == [
            f"Reserve {n}" for n in range(1, 6)
        ]
        assert [drivers.text[f"row_{n}_team_name"] for n in rows] == ["Reserve"] * 5
        assert [int(drivers.text[f"row_{n}_points"]) > 0 for n in rows] == [True] * 4 + [False]
        assert _drawn_results(drivers, "row_") == {}

        assert sorted(
            constructors.text[f"row_{n}_team_name"]
            for n in range(1, constructors.row_count + 1)
        ) == ["Bluewave", "Redline"]
        assert _drawn_results(constructors, "row_") == {}


def _drawn_results(spec, stem: str) -> dict[str, str]:
    """Every result drawn in a cell whose id starts with *stem*, keyed by the rest of the id."""
    return {
        key.removeprefix(stem): value
        for key, value in spec.text.items()
        if key.startswith(stem) and key.endswith("_result") and value
    }


async def _unseat(db_path, user_ids) -> None:
    """Take each of *user_ids* out of the seat they hold, leaving the seat empty."""
    async with get_connection(db_path) as db:
        for user_id in user_ids:
            await db.execute(
                "DELETE FROM driver_season_assignments WHERE driver_profile_id = "
                "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
                (user_id,),
            )
        await db.commit()


async def _seat_reserves(db_path, division_id, count: int) -> None:
    """Give the division a Reserve team seating *count* drivers, "Reserve 1" and on."""
    async with get_connection(db_path) as db:
        season_id = (
            await (
                await db.execute("SELECT season_id FROM divisions WHERE id = ?", (division_id,))
            ).fetchone()
        )["season_id"]
        cursor = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (?, 'Reserve', 'Reserve', ?, 1)",
            (division_id, count),
        )
        team_id = cursor.lastrowid
        for seat_number in range(1, count + 1):
            user_id = 9_500_000 + seat_number
            cursor = await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                (team_id, seat_number),
            )
            seat_id = cursor.lastrowid
            cursor = await db.execute(
                "INSERT INTO driver_profiles (discord_user_id, current_state) "
                "VALUES (?, 'ACTIVE')",
                (user_id,),
            )
            profile_id = cursor.lastrowid
            await db.execute(
                "INSERT INTO signup_records (created_at, discord_user_id, server_display_name, "
                "discord_username, nationality) "
                "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'd', 'British')",
                (str(user_id), f"Reserve {seat_number}"),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                (profile_id, season_id, division_id, seat_id),
            )
        await db.commit()


async def _seed_full_grid(db_path, division_id) -> None:
    """Eight more two-seat teams beside the fixture's two: a twenty-car field."""
    async with get_connection(db_path) as db:
        season_id = (
            await (
                await db.execute("SELECT season_id FROM divisions WHERE id = ?", (division_id,))
            ).fetchone()
        )["season_id"]
        user_id = 9_400_000
        for team_name in ("Solaris", "Nordvik", "Carmine", "Halcyon",
                          "Ironbark", "Veloce", "Zephyr", "Greenfield"):
            cursor = await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, ?, ?, 2, 0)",
                (division_id, team_name, team_name),
            )
            team_id = cursor.lastrowid
            for seat_number in (1, 2):
                cursor = await db.execute(
                    "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                    (team_id, seat_number),
                )
                seat_id = cursor.lastrowid
                cursor = await db.execute(
                    "INSERT INTO driver_profiles (discord_user_id, current_state) "
                    "VALUES (?, 'ACTIVE')",
                    (user_id,),
                )
                profile_id = cursor.lastrowid
                await db.execute(
                    "INSERT INTO signup_records (created_at, discord_user_id, server_display_name, "
                    "discord_username, nationality) VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'd', 'British')",
                    (str(user_id), f"{team_name} {seat_number}"),
                )
                await db.execute(
                    "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                    "division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                    (profile_id, season_id, division_id, seat_id),
                )
                user_id += 1
        await db.commit()


def _drawn_feature_finishes(spec, stem: str, round_count: int) -> list[tuple]:
    """The classified Feature Race finishes a row's grid shows, as the standings tally them.

    Read back off the drawing — the cells a manager would look at to check the order — so
    the test judges the picture and not the data behind it. A cell holding an outcome
    literal (DNF, DNS, DSQ) is not a classified finish and is not counted.
    """
    finishes = []
    for number in range(1, round_count + 1):
        for key, value in spec.text.items():
            if (
                key.startswith(f"{stem}_round_{number}_")
                and key.endswith("feature_race_result")
                and value.isdigit()
            ):
                finishes.append((stem, "FEATURE_RACE", "CLASSIFIED", int(value), number))
    return finishes


def _countback_differs(finish_counts, first_finish_rounds) -> bool:
    return (finish_counts.get("row_2"), first_finish_rounds.get("row_2")) != (
        finish_counts.get("row_3"),
        first_finish_rounds.get("row_3"),
    )


class TestStandingsPreviewCountback:
    """#144 — the pair level on points stands in the order the countback of its own grid
    gives. It once stood in the order of the driver list, the grid scattered on its own, so
    a driver with a win could be drawn beneath one without.
    """

    async def _drawn(self, bot, key, round_number):
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=round_number, require_teams=True)
        requests = await build_standings_preview(bot, context)
        spec_builder = next(spec for label, k, spec in requests if k == key)
        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        return spec_builder(load_svg(root_dir / f"{key}.svg"))

    async def test_the_level_drivers_stand_in_the_order_the_countback_gives(
        self, bot, league, db_path
    ):
        from leaguebot.results.services.standings.standings_service import order_drivers, tally_feature_finishes

        await _seed_full_grid(db_path, league)
        for round_number in (1, 2, 3, 4):
            spec = await self._drawn(bot, "standings_drivers_template", round_number)
            assert spec.text["row_2_points"] == spec.text["row_3_points"]

            finish_counts, first_finish_rounds = tally_feature_finishes(
                _drawn_feature_finishes(spec, "row_2", round_number)
                + _drawn_feature_finishes(spec, "row_3", round_number)
            )
            ordered = order_drivers(
                ["row_2", "row_3"],
                points={"row_2": 1, "row_3": 1},
                finish_counts=finish_counts,
                first_finish_rounds=first_finish_rounds,
                participants={"row_2", "row_3"},
                seats={},
                names={},
            )
            # Where the countback is level too, the final tiebreak decides on names this
            # test does not rebuild; the countback is what is being pinned.
            if _countback_differs(finish_counts, first_finish_rounds):
                assert ordered == ["row_2", "row_3"], (
                    f"after round {round_number}, "
                    f"{spec.text['row_3_driver_name']} out-counts "
                    f"{spec.text['row_2_driver_name']} yet stands below"
                )

    async def test_the_level_teams_stand_in_the_order_the_countback_gives(
        self, bot, league, db_path
    ):
        from leaguebot.results.services.standings.standings_service import order_teams, tally_feature_finishes

        await _seed_full_grid(db_path, league)
        for round_number in (1, 2, 3, 4):
            spec = await self._drawn(bot, "standings_constructors_template", round_number)
            assert spec.text["row_2_points"] == spec.text["row_3_points"]

            finish_counts, first_finish_rounds = tally_feature_finishes(
                _drawn_feature_finishes(spec, "row_2", round_number)
                + _drawn_feature_finishes(spec, "row_3", round_number)
            )
            ordered = order_teams(
                ["row_2", "row_3"],
                points={"row_2": 1, "row_3": 1},
                finish_counts=finish_counts,
                first_finish_rounds=first_finish_rounds,
                team_meta={},
            )
            # Where the countback is level too, the final tiebreak decides on names this
            # test does not rebuild; the countback is what is being pinned.
            if _countback_differs(finish_counts, first_finish_rounds):
                assert ordered == ["row_2", "row_3"], (
                    f"after round {round_number}, {spec.text['row_3_team_name']} "
                    f"out-counts {spec.text['row_2_team_name']} yet stands below"
                )


# ── Attendance (T024) ─────────────────────────────────────────────────────


class TestAttendancePreview:
    async def test_the_sheet_is_drawn_for_the_named_round(self, bot, league):
        context = await _context(bot, round_number=2, require_teams=True)

        requests = await build_attendance_preview(bot, context)

        assert len(requests) == 1
        assert requests[0][1] == "attendance_template"

    async def test_no_record_falls_after_the_round_named(self, bot, league):
        """FR-027 — a round yet to be run confers nothing, and its cells stay empty: the Premier
        division's drivers, rounds 1 and 2 run, choose their rounds from the cases attendance
        hands the previews at the default penalties, and no driver is given a case for a round
        after round 2."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_attendance_cases

        context = await _context(bot, round_number=2, require_teams=True)
        cases = await bot.preview_sources.attendance_cases()

        choices = fabricate_attendance_cases(context.drivers, [1, 2], cases)

        assert choices.chosen
        for rounds in choices.chosen.values():
            assert all(ordinal <= 2 for ordinal in rounds)

    async def test_the_drawn_sheet_carries_both_marks(self, bot, league):
        """The marks are the whole of what the sheet says beyond its numbers.

        A preview seeded from one narrow band of totals paints a single mark down the column
        — or none at all — and leaves the two artworks and the unmarked row unjudged. A
        driver earning no mark is drawn as one, and the sheet must show that too.
        """
        from pathlib import Path

        from leaguebot.image.services.aspects.image_attendance_service import (
            MARK_ASSET_CLASS,
            MARK_NEAR,
            MARK_REACHED,
        )
        from leaguebot.image.utils.svg_document import load_svg

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_attendance_preview(bot, context)

        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        root = load_svg(root_dir / "attendance_template.svg")
        spec = requests[0][2](root)

        marks = {
            value
            for name, value in spec.image_data.items()
            if name.endswith("_points_background")
        }

        assert (MARK_ASSET_CLASS, MARK_REACHED) in marks
        assert (MARK_ASSET_CLASS, MARK_NEAR) in marks
        marked = [n for n in spec.image_data if n.endswith("_points_background")]
        assert len(marked) < len(context.drivers)

    @pytest.mark.parametrize(
        ("stored", "cells", "limit"),
        [
            pytest.param((1, 2, 3, 4), {2, 3, 4, 5}, 10, id="penalties-2-3-4"),
            pytest.param((0, 2, 3, 4), {2, 3, 4, 5}, 10, id="penalties-2-3-4-attendance-off"),
            pytest.param((1, 0, 0, 0), {1, 2}, 4, id="penalties-nought-scored-at-defaults"),
        ],
    )
    async def test_the_preview_s_cells_are_the_points_attendance_scores_at_the_league_s_penalties(
        self, bot, league, db_path, stored, cells, limit
    ):
        """`/images test attendance` after round 2 of the Premier division, whose two teams seat
        two drivers each, with the league's penalties stored. At 2 for no answer, 3 for absent and
        4 for a no-show, whether attendance is on or off, every filled cell is a figure those
        penalties give a round (2, 3, 4 or 5) and the limit drawn is 10, the most a round confers
        twice over. At penalties of nothing, which confer no point, the preview scores at the
        defaults of 1, 1 and 1: every filled cell is 1 or 2 and the limit is 4. In every case one
        row alone reaches the limit, standing on it, both marks are drawn, and every row's total
        is the sum of the cells drawn beneath it."""
        from leaguebot.image.services.aspects.image_attendance_service import (
            MARK_ASSET_CLASS,
            MARK_NEAR,
            MARK_REACHED,
        )
        from leaguebot.image.utils.svg_document import load_svg

        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO attendance_config (id, module_enabled, no_rsvp_penalty, "
                "absent_penalty, no_show_penalty) VALUES (1, ?, ?, ?, ?)",
                stored,
            )
            await db.commit()

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_attendance_preview(bot, context)
        spec = requests[0][2](load_svg(_TEMPLATES / "attendance_template.svg"))

        rows = range(1, len(context.drivers) + 1)
        filled = {
            int(spec.text[f"row_{n}_round_{r}_points"])
            for n in rows
            for r in (1, 2)
            if spec.text.get(f"row_{n}_round_{r}_points")
        }
        assert filled and filled <= cells
        assert int(spec.text["limit_value"]) == limit
        totals = [int(spec.text.get(f"row_{n}_points") or 0) for n in rows]
        assert [total for total in totals if total >= limit] == [limit]
        for n, total in zip(rows, totals):
            drawn = [
                int(value)
                for name, value in spec.text.items()
                if name.startswith(f"row_{n}_round_") and name.endswith("_points") and value
            ]
            assert total == sum(drawn), f"row {n} totals {total} over cells {drawn}"
        marks = {
            value
            for name, value in spec.image_data.items()
            if name.endswith("_points_background")
        }
        assert (MARK_ASSET_CLASS, MARK_REACHED) in marks
        assert (MARK_ASSET_CLASS, MARK_NEAR) in marks

    @pytest.mark.parametrize(
        ("stored", "round_2_cell", "total"),
        [
            pytest.param(None, "1", 1, id="defaults"),
            pytest.param((1, 1, 1, 0), "", 0, id="no-show-penalty-nought"),
        ],
    )
    async def test_the_preview_draws_one_reserve_from_the_round_first_distributed_into(
        self, bot, league, db_path, monkeypatch, stored, round_2_cell, total
    ):
        """`/images test attendance` after round 2 of the Premier division, whose two teams seat
        two drivers each and whose Reserve team seats two more, Reserve 1 and Reserve 2. With no
        penalty configured the defaults of 1, 1 and 1 apply. One of the two reserves is drawn,
        distributed into a seat for round 2, the latest round run: their round 1 cell is empty
        and their round 2 cell carries the no-show penalty, 1, their total 1. With penalties of
        1, 1 and 0 the reserve is still drawn, holding a total of 0, both cells empty. The other
        reserve, never distributed, holds no record and is not drawn. Attendance is asked to
        score the rounds the preview chose, and exactly one round of one driver is one a pardon
        waived in full, its cell drawn empty."""
        from leaguebot.image.utils.svg_document import load_svg

        async with get_connection(db_path) as db:
            if stored is not None:
                await db.execute(
                    "INSERT INTO attendance_config (id, module_enabled, no_rsvp_penalty, "
                    "absent_penalty, no_show_penalty) VALUES (1, ?, ?, ?, ?)",
                    stored,
                )
            cursor = await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, 'Reserve', 'Reserve', 2, 1)",
                (league,),
            )
            team_id = cursor.lastrowid
            season_id = (
                await (
                    await db.execute("SELECT season_id FROM divisions WHERE id = ?", (league,))
                ).fetchone()
            )["season_id"]
            for seat_number in (1, 2):
                user_id = 9_200_000 + seat_number
                cursor = await db.execute(
                    "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                    (team_id, seat_number),
                )
                seat_id = cursor.lastrowid
                cursor = await db.execute(
                    "INSERT INTO driver_profiles (discord_user_id, current_state) "
                    "VALUES (?, 'ACTIVE')",
                    (user_id,),
                )
                profile_id = cursor.lastrowid
                await db.execute(
                    "INSERT INTO signup_records (created_at, discord_user_id, "
                    "server_display_name, discord_username, nationality) "
                    "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'r', 'British')",
                    (str(user_id), f"Reserve {seat_number}"),
                )
                await db.execute(
                    "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                    "division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                    (profile_id, season_id, league, seat_id),
                )
            await db.commit()

        real = bot.preview_sources.attendance_scored
        chosen_seen: list[dict[int, dict[int, str]]] = []

        async def attendance_scored(chosen):
            chosen_seen.append({key: dict(rounds) for key, rounds in chosen.items()})
            return await real(chosen)

        monkeypatch.setattr(bot.preview_sources, "attendance_scored", attendance_scored)

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_attendance_preview(bot, context)
        spec = requests[0][2](load_svg(_TEMPLATES / "attendance_template.svg"))

        row_of = {}
        n = 1
        while f"row_{n}_points" in spec.text:
            row_of[spec.text[f"row_{n}_driver_name"]] = n
            n += 1

        drawn_reserves = [name for name in ("Reserve 1", "Reserve 2") if name in row_of]
        assert len(drawn_reserves) == 1, f"reserves drawn: {drawn_reserves}"
        assert len(row_of) == len(context.drivers) - 1
        reserve_row = row_of[drawn_reserves[0]]
        assert not spec.text.get(f"row_{reserve_row}_round_1_points")
        assert (spec.text.get(f"row_{reserve_row}_round_2_points") or "") == round_2_cell
        assert int(spec.text.get(f"row_{reserve_row}_points") or 0) == total

        assert len(chosen_seen) == 1, "attendance was not asked once to score the rounds chosen"
        pardoned = [
            (key, ordinal)
            for key, rounds in chosen_seen[0].items()
            for ordinal, case in rounds.items()
            if case == "pardoned"
        ]
        assert len(pardoned) == 1
        ((key, ordinal),) = pardoned
        name_of = {driver.key: driver.display_name for driver in context.drivers}
        assert not spec.text.get(f"row_{row_of[name_of[key]]}_round_{ordinal}_points")

    @pytest.mark.parametrize(
        ("cancelled", "latest_round"),
        [
            pytest.param(
                (),
                2,
                id="round-2-run",
            ),
            pytest.param(
                (2,),
                1,
                id="round-2-cancelled",
            ),
        ],
    )
    async def test_the_sacked_driver_is_drawn_unseated(
        self, bot, league, db_path, cancelled, latest_round
    ):
        """`/images test attendance` at round 2 of the Premier division (rounds 1 to 4), whose two
        teams seat two drivers each: round 2 run, or round 2 cancelled with rounds 3 and 4 still
        to come, so that the sheet stands after round 1, a round before the division's last. The
        mark Sacked falls where attendance's rule puts it, on the one driver whose total reaches
        the limit the sheet draws, having reached it in the latest round run, their cell there
        filled, and on no other. That row reads "Unseated", and its badge is asked for with no
        datum, which the catalogue answers with the team folder's fallback and no notice. Every
        other row reads its driver's team, beside that team's badge, and stands short of the
        limit."""
        from leaguebot.image.utils.svg_document import load_svg

        if cancelled:
            async with get_connection(db_path) as db:
                await db.executemany(
                    "UPDATE rounds SET status = 'CANCELLED' "
                    "WHERE division_id = ? AND round_number = ?",
                    [(league, number) for number in cancelled],
                )
                await db.commit()

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_attendance_preview(bot, context)
        spec = requests[0][2](load_svg(_TEMPLATES / "attendance_template.svg"))

        rows = range(1, len(context.drivers) + 1)
        sacked = [n for n in rows if spec.text.get(f"row_{n}_sanction") == "Sacked"]
        unseated = [n for n in rows if spec.text[f"row_{n}_team_name"] == "Unseated"]

        assert len(sacked) == 1
        assert unseated == sacked
        row = sacked[0]
        limit = int(spec.text["limit_value"])
        reached = [n for n in rows if int(spec.text.get(f"row_{n}_points") or 0) >= limit]
        assert reached == [row]
        assert int(spec.text[f"row_{row}_points"]) == limit
        assert spec.text.get(f"row_{row}_round_{latest_round}_points")
        assert spec.image_data[f"row_{row}_team_image"] == ("team", "")
        assert f"row_{row}_team_image" not in spec.empty
        assert spec.catalogue.draws_fallback_when_absent(f"row_{row}_team_image")
        for n in rows:
            if n != row:
                assert spec.text[f"row_{n}_team_name"] in {"Redline", "Bluewave"}
                assert spec.image_data[f"row_{n}_team_image"] == (
                    "team", spec.text[f"row_{n}_team_name"]
                )

    async def test_the_preview_marks_sacked_the_drivers_attendance_names(
        self, bot, league, monkeypatch
    ):
        """`/images test attendance` after round 2 of the Premier division, with attendance's
        answer to whom its rule sanctions stubbed to name two drivers short of the greatest
        total, and not the driver standing on the limit. Those two rows read "Sacked" and
        "Unseated"; the driver on the limit keeps their team, carries no annotation and is drawn
        with the mark of the limit reached. The mark is asked of attendance, not decided by the
        preview."""
        from leaguebot.image.services.aspects.image_attendance_service import (
            MARK_ASSET_CLASS,
            MARK_REACHED,
        )
        from leaguebot.image.utils.svg_document import load_svg

        named: list = []
        asked_at: list = []

        def attendance_sanctions(totals, reserves, **kwargs):
            asked_at.append(kwargs.get("round_number"))
            greatest = max(totals.values())
            named[:] = sorted(key for key, total in totals.items() if total < greatest)[:2]
            return {key: "AUTOSACK" for key in named}

        monkeypatch.setattr(
            bot.preview_sources, "attendance_sanctions", attendance_sanctions, raising=False
        )

        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_attendance_preview(bot, context)
        spec = requests[0][2](load_svg(_TEMPLATES / "attendance_template.svg"))

        assert asked_at == [2], "attendance was not asked whom it sanctions after round 2"
        name_of = {driver.key: driver.display_name for driver in context.drivers}
        rows = range(1, len(context.drivers) + 1)
        sacked = {
            spec.text[f"row_{n}_driver_name"]
            for n in rows
            if spec.text.get(f"row_{n}_sanction") == "Sacked"
        }
        unseated = {
            spec.text[f"row_{n}_driver_name"]
            for n in rows
            if spec.text[f"row_{n}_team_name"] == "Unseated"
        }
        assert sacked == {name_of[key] for key in named}
        assert unseated == sacked

        limit = int(spec.text["limit_value"])
        (at_limit,) = [
            n for n in rows if int(spec.text.get(f"row_{n}_points") or 0) >= limit
        ]
        assert spec.text[f"row_{at_limit}_team_name"] in {"Redline", "Bluewave"}
        assert not spec.text.get(f"row_{at_limit}_sanction")
        assert spec.image_data[f"row_{at_limit}_points_background"] == (
            MARK_ASSET_CLASS, MARK_REACHED
        )

    @pytest.mark.parametrize(
        ("named_round", "cancelled", "standing_round", "latest_round"),
        [
            pytest.param(4, (), 3, 4, id="last-round"),
            pytest.param(3, (4,), 2, 3, id="later-round-cancelled"),
            pytest.param(4, (4,), 2, 3, id="named-round-cancelled"),
            pytest.param(1, (2, 3, 4), None, 1, id="only-round-run"),
            pytest.param(4, (2, 3, 4), None, 1, id="only-round-run-named-cancelled"),
        ],
    )
    async def test_at_the_division_s_last_round_only_a_sanction_standing_from_an_earlier_round_is_drawn(
        self, bot, league, db_path, named_round, cancelled, standing_round, latest_round
    ):
        """`/images test attendance` on the Premier division (rounds 1 to 4) at its last round
        run: round 4; round 3 with round 4 cancelled; round 4 itself cancelled, judged at round
        3, the latest round run; and round 1 with rounds 2 to 4 cancelled, named at round 1 or
        at round 4. Attendance sanctions nobody at a division's last round, so no driver who
        reached the limit there is drawn sacked. Where a round was run before it, exactly one
        row reads "Sacked", and it alone "Unseated": a driver standing on the limit drawn, who
        reached it at the latest round run before the last, their cell there filled, and holds
        no record after it, those cells empty. The other driver on the limit, who reached it in
        the last round run, keeps their team, carries no annotation and the mark of the limit
        reached, their cell in that round filled. Where no round was run before the last, no
        row reads "Sacked" or "Unseated", and a seated row carries the mark of the limit
        reached."""
        from leaguebot.image.services.aspects.image_attendance_service import (
            MARK_ASSET_CLASS,
            MARK_REACHED,
        )
        from leaguebot.image.utils.svg_document import load_svg

        if cancelled:
            async with get_connection(db_path) as db:
                await db.executemany(
                    "UPDATE rounds SET status = 'CANCELLED' "
                    "WHERE division_id = ? AND round_number = ?",
                    [(league, number) for number in cancelled],
                )
                await db.commit()

        context = await _context(bot, round_number=named_round, require_teams=True)
        requests = await build_attendance_preview(bot, context)
        spec = requests[0][2](load_svg(_TEMPLATES / "attendance_template.svg"))

        rows = range(1, len(context.drivers) + 1)
        limit = int(spec.text["limit_value"])
        sacked = [n for n in rows if spec.text.get(f"row_{n}_sanction") == "Sacked"]
        unseated = [n for n in rows if spec.text[f"row_{n}_team_name"] == "Unseated"]
        reached_mark = (MARK_ASSET_CLASS, MARK_REACHED)

        def cell(n, round_number):
            return spec.text.get(f"row_{n}_round_{round_number}_points")

        if standing_round is None:
            assert sacked == []
            assert unseated == []
            assert any(
                spec.image_data.get(f"row_{n}_points_background") == reached_mark
                for n in rows
            )
            return

        assert len(sacked) == 1
        assert unseated == sacked
        (standing,) = sacked
        assert int(spec.text[f"row_{standing}_points"]) == limit
        assert cell(standing, standing_round)
        assert not any(cell(standing, later) for later in range(standing_round + 1, 5))

        (latest,) = [
            n for n in rows
            if n != standing and int(spec.text.get(f"row_{n}_points") or 0) >= limit
        ]
        assert spec.text[f"row_{latest}_team_name"] in {"Redline", "Bluewave"}
        assert not spec.text.get(f"row_{latest}_sanction")
        assert spec.image_data[f"row_{latest}_points_background"] == reached_mark
        assert cell(latest, latest_round)

    @pytest.mark.parametrize(
        "case",
        [
            pytest.param("names-follow-teams", id="names-follow-teams"),
            pytest.param(
                "names-against-teams", id="names-against-teams",
                marks=pytest.mark.xfail(
                    strict=True,
                    reason="#909: the invented attendance takes the teams in the order they were made",
                ),
            ),
            pytest.param(
                "named-teams-against-names", id="named-teams-against-names",
                marks=pytest.mark.xfail(
                    strict=True,
                    reason="#909: the invented attendance takes the teams in the order they were made",
                ),
            ),
            pytest.param("reserve-against-name", id="reserve-against-name"),
        ],
    )
    async def test_the_preview_draws_its_rows_in_the_sheet_s_order(
        self, bot, league, db_path, case
    ):
        """The Premier division's sheet after round 2, as `/images test attendance` previews it:
        its rows run from most points down, and drivers level on points stand in the order of
        the standings' final tiebreak, by team and then by name, as the textual sheet after a
        round orders them (image spec, Attendance, Test data). One driver stands alone on the
        limit and is drawn holding no seat; the two level two points short of it are Bluewave's
        second driver and Redline's first, the teams standing alphabetically by full name (#909).
        Once as the division stands, each driver named after their team, so that team and name
        agree (Bluewave 2 first). Once with Bluewave's second driver renamed Zed and Redline's
        first renamed Abe: the two level are then ordered one way by team (Zed, Bluewave, first)
        and the other way by name (Abe first). Once with Redline given three more seated drivers,
        Bluewave's second renamed Zed and Redline's first renamed Abe: those two are level on 1
        point, below the pair short of the limit, and are ordered one way by team (Zed first) and
        the other way by name (Abe first). Once with
        Bluewave's first driver moved to the reserve team and renamed Abe, Redline renamed
        Williams, its second driver renamed Zed and three more seated drivers given it, Williams
        3 to 5: Abe, the reserve distributed into round 2, has an empty round 1 cell and carries
        the no-show penalty of 1 in round 2, level with Zed of Williams, and the reserve team
        ranks after every named team, whatever its name, so Zed is drawn directly before Abe
        though both team and name would put Abe first."""
        from pathlib import Path

        from leaguebot.image.utils.svg_document import load_svg

        if case == "named-teams-against-names":
            async with get_connection(db_path) as db:
                cursor = await db.execute(
                    "SELECT season_id FROM divisions WHERE id = ?", (league,)
                )
                season_id = (await cursor.fetchone())[0]
                await db.execute(
                    "UPDATE team_instances SET max_seats = 5 WHERE name = 'Redline'"
                )
                for seat_number in (3, 4, 5):
                    user_id = 9_200_000 + seat_number
                    cursor = await db.execute(
                        "INSERT INTO team_seats (team_instance_id, seat_number) "
                        "SELECT id, ? FROM team_instances WHERE name = 'Redline'",
                        (seat_number,),
                    )
                    seat_id = cursor.lastrowid
                    cursor = await db.execute(
                        "INSERT INTO driver_profiles (discord_user_id, current_state) "
                        "VALUES (?, 'ACTIVE')",
                        (user_id,),
                    )
                    profile_id = cursor.lastrowid
                    await db.execute(
                        "INSERT INTO signup_records (created_at, discord_user_id, "
                        "server_display_name, discord_username, nationality) "
                        "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'd', 'British')",
                        (str(user_id), f"Redline {seat_number}"),
                    )
                    await db.execute(
                        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                        "division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                        (profile_id, season_id, league, seat_id),
                    )
                for old_name, new_name in (("Bluewave 2", "Zed"), ("Redline 1", "Abe")):
                    await db.execute(
                        "UPDATE signup_records SET server_display_name = ? "
                        "WHERE server_display_name = ?",
                        (new_name, old_name),
                    )
                await db.commit()
        elif case == "names-against-teams":
            async with get_connection(db_path) as db:
                for old_name, new_name in (("Bluewave 2", "Zed"), ("Redline 1", "Abe")):
                    await db.execute(
                        "UPDATE signup_records SET server_display_name = ? "
                        "WHERE server_display_name = ?",
                        (new_name, old_name),
                    )
                await db.commit()
        elif case == "reserve-against-name":
            async with get_connection(db_path) as db:
                cursor = await db.execute(
                    "SELECT season_id FROM divisions WHERE id = ?", (league,)
                )
                season_id = (await cursor.fetchone())[0]
                await db.execute(
                    "UPDATE team_instances SET max_seats = 5 WHERE name = 'Redline'"
                )
                for seat_number in (3, 4, 5):
                    user_id = 9_200_000 + seat_number
                    cursor = await db.execute(
                        "INSERT INTO team_seats (team_instance_id, seat_number) "
                        "SELECT id, ? FROM team_instances WHERE name = 'Redline'",
                        (seat_number,),
                    )
                    seat_id = cursor.lastrowid
                    cursor = await db.execute(
                        "INSERT INTO driver_profiles (discord_user_id, current_state) "
                        "VALUES (?, 'ACTIVE')",
                        (user_id,),
                    )
                    profile_id = cursor.lastrowid
                    await db.execute(
                        "INSERT INTO signup_records (created_at, discord_user_id, "
                        "server_display_name, discord_username, nationality) "
                        "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'd', 'British')",
                        (str(user_id), f"Williams {seat_number}"),
                    )
                    await db.execute(
                        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                        "division_id, team_seat_id) VALUES (?, ?, ?, ?)",
                        (profile_id, season_id, league, seat_id),
                    )
                cursor = await db.execute(
                    "INSERT INTO team_instances (division_id, name, full_name, max_seats, "
                    "is_reserve) VALUES (?, 'Reserve', 'Reserve', 1, 1)",
                    (league,),
                )
                cursor = await db.execute(
                    "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 1)",
                    (cursor.lastrowid,),
                )
                await db.execute(
                    "UPDATE team_instances SET name = 'Williams', full_name = 'Williams' "
                    "WHERE name = 'Redline'"
                )
                await db.execute(
                    "UPDATE driver_season_assignments SET team_seat_id = ? "
                    "WHERE driver_profile_id = (SELECT p.id FROM driver_profiles p "
                    "JOIN signup_records s ON s.discord_user_id = p.discord_user_id "
                    "WHERE s.server_display_name = 'Bluewave 1')",
                    (cursor.lastrowid,),
                )
                for old_name, new_name in (("Bluewave 1", "Abe"), ("Redline 2", "Zed")):
                    await db.execute(
                        "UPDATE signup_records SET server_display_name = ? "
                        "WHERE server_display_name = ?",
                        (new_name, old_name),
                    )
                await db.commit()
        context = await _context(bot, round_number=2, require_teams=True)
        requests = await build_attendance_preview(bot, context)

        root_dir = Path(__file__).resolve().parents[2] / "resources" / "defaults" / "templates"
        spec = requests[0][2](load_svg(root_dir / "attendance_template.svg"))

        rows = []
        while f"row_{len(rows) + 1}_points" in spec.text:
            n = len(rows) + 1
            team = spec.text[f"row_{n}_team_name"].casefold()
            rows.append((
                int(spec.text[f"row_{n}_points"]),
                # The reserve team ranks after every named team, whatever its name, and a driver
                # holding no seat after the reserve team.
                {"reserve": 1, "unseated": 2}.get(team, 0),
                team,
                spec.text[f"row_{n}_driver_name"].casefold(),
            ))
        level = [(a, b) for a, b in zip(rows, rows[1:]) if a[0] == b[0]]

        assert [row[0] for row in rows] == sorted((row[0] for row in rows), reverse=True)
        assert level, "the preview draws no two drivers level on points"
        if case in ("names-against-teams", "named-teams-against-names"):
            assert (("bluewave", "zed"), ("redline", "abe")) in [
                (a[2:], b[2:]) for a, b in level
            ]
        if case == "reserve-against-name":
            assert (("williams", "zed"), ("reserve", "abe")) in [
                (a[2:], b[2:]) for a, b in level
            ]
            (abe,) = [n for n in range(1, len(rows) + 1) if rows[n - 1][3] == "abe"]
            assert not spec.text.get(f"row_{abe}_round_1_points")
            assert spec.text.get(f"row_{abe}_round_2_points") == "1"
        assert all(a[1:] <= b[1:] for a, b in level)

    async def test_a_league_that_collects_no_nationality_draws_no_flag(self, bot, league, db_path):
        """FR-028 — the sheet does carry a flag element, and it obeys the image module's
        nationality switch, here off."""
        async with get_connection(db_path) as db:
            await db.execute("UPDATE image_config SET nationality_accepted = 0")
            await db.commit()

        context = await _context(bot, round_number=1, require_teams=True)

        assert context.nationality_collected is False
        assert all(d.nationality is None for d in context.drivers)


# ── A round really cancelled, on the grids ────────────────────────────────


@pytest.mark.parametrize(
    ("builder", "template_key", "fabricator"),
    [
        (build_standings_preview, "standings_drivers_template",
         "fabricate_standings_round_results"),
        (build_standings_preview, "standings_constructors_template",
         "fabricate_standings_round_results"),
        pytest.param(
            build_attendance_preview, "attendance_template", "fabricate_attendance_cases",
        ),
    ],
    ids=["drivers", "constructors", "attendance"],
)
async def test_a_cancelled_round_is_drawn_cancelled_with_nothing_fabricated_under_it(
    bot, league, db_path, monkeypatch, builder, template_key, fabricator
):
    """Premier's round 2 (the sprint) is recorded as cancelled, and `/images test standings` or
    `/images test attendance` is drawn after round 3, over the shipped template given an overlay
    over each of rounds 1 to 3: results or attendance records are fabricated for rounds 1 and 3
    alone, no cell of round 2 carries a value, round 2 keeps its overlay with its number still
    drawn, and rounds 1 and 3 lose theirs."""
    from leaguebot.image.services.preview import image_preview_data
    from leaguebot.image.utils.svg_document import load_svg

    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE rounds SET status = 'CANCELLED' WHERE division_id = ? AND round_number = 2",
            (league,),
        )
        await db.commit()

    fabricated_for: list[list[int]] = []
    real = getattr(image_preview_data, fabricator)

    def spy(*args, **kwargs):
        fabricated_for.append(list(args[0] if fabricator == "fabricate_standings_round_results"
                                   else args[1]))
        return real(*args, **kwargs)

    monkeypatch.setattr(image_preview_data, fabricator, spy)

    context = await _context(bot, round_number=3, require_teams=True)
    requests = await builder(bot, context)
    spec_builder = next(spec for _label, key, spec in requests if key == template_key)

    root = load_svg(_TEMPLATES / f"{template_key}.svg")
    for z in (1, 2, 3):
        [group] = root.xpath("//*[@id=$id]", id=f"round_{z}_group")
        etree.SubElement(group, "{http://www.w3.org/2000/svg}rect").set(
            "id", f"round_{z}_cancelled"
        )
    spec = spec_builder(root)

    assert fabricated_for and all(ordinals == [1, 3] for ordinals in fabricated_for)
    assert [
        field_id
        for field_id, value in spec.text.items()
        if re.match(r"row_\d+_round_2_", field_id) and value
    ] == []
    assert "round_2_cancelled" not in spec.remove
    assert spec.text["round_2_number"] == "2"
    assert {"round_1_cancelled", "round_3_cancelled"} <= set(spec.remove)


# ── Verdicts (T025) ───────────────────────────────────────────────────────


class TestVerdictPreview:
    async def test_one_picture_per_case(self, bot, league):
        context = await _context(bot, round_number=1, require_teams=True)

        requests = await build_verdict_preview(bot, context)

        assert len(requests) == 5
        assert all(r[1] == "verdicts_template" for r in requests)
        # FR-033 — the driver is one of the division's own.
        assert context.drivers[0].fabricated is False

    async def test_only_sanctions_the_module_can_issue_are_drawn(self, bot, league):
        """FR-034 — never a qualifying ban or a race ban. No further action is drawn since the
        results module can issue it (#138)."""
        context = await _context(bot, round_number=1, require_teams=True)

        requests = await build_verdict_preview(bot, context)
        labels = " ".join(label for label, _k, _s in requests).lower()

        assert "no further action" in labels
        assert "qualifying ban" not in labels
        assert "race ban" not in labels
        assert "disqualified" in labels
        assert "5 seconds added" in labels
        assert "10 seconds added" in labels
        assert "3 seconds removed" in labels


# ── Weather (T030) ────────────────────────────────────────────────────────


class TestWeatherPreview:
    @pytest.mark.parametrize("phase", [1, 2, 3])
    async def test_each_phase_draws_one_picture(self, bot, league, phase):
        context = await _context(bot, round_number=1, require_mystery=False)

        requests = await build_weather_preview(bot, context, phase=phase)

        assert len(requests) == 1

    @pytest.mark.parametrize(
        ("round_number", "sprint"),
        [(2, True), (1, False)],
        ids=["sprint-round-sprint-template", "normal-round-plain-template"],
    )
    async def test_a_round_draws_the_template_of_its_format(
        self, bot, league, round_number, sprint
    ):
        context = await _context(bot, round_number=round_number, require_mystery=False)

        requests = await build_weather_preview(bot, context, phase=2)

        assert ("sprint" in requests[0][1]) is sprint

    async def test_the_mystery_notice_carries_no_session(self, bot, league):
        context = await _context(bot, round_number=4, require_mystery=True)

        requests = await build_weather_preview(bot, context, phase=0)

        assert len(requests) == 1
        assert requests[0][1] == "weather_mystery_template"

    @pytest.mark.parametrize("phase", [1, 2, 3])
    async def test_a_sprint_round_s_preview_places_the_words_a_forecast_would(
        self, bot, league, phase
    ):
        """The text each phase's preview places on the shipped template of a sprint round.

        Image spec, "Resolution of the data to be placed" and "Test data": the likelihood of rain
        as the phase 1 message renders it, a whole percentage with its sign; each session named
        with no qualifier of its length, in the order run, with its type among Sunny, Mixed and
        Rain, all three shown at phase 2; and at phase 3 all five concrete weathers, each
        session summarised by its slots. The preview composes this text for itself, so it is
        pinned here, at the preview, and not on the sample data the tests keep.
        """
        context = await _context(bot, round_number=2, require_mystery=False)
        ((_label, key, build),) = await build_weather_preview(bot, context, phase=phase)
        text = build(etree.parse(str(_TEMPLATES / f"{key}.svg")).getroot()).text

        assert text["phase_description"] == _PHASE_DESCRIPTIONS[phase]
        assert re.fullmatch(r"\d{1,3}%", text["rain_probability"])
        if phase == 1:
            assert not any(field.startswith("session_") for field in text)
            return

        names = [text[f"session_{n}_name"] for n in range(1, 5)]
        types = [text[f"session_{n}_slot_type"] for n in range(1, 5)]
        assert names == ["Sprint Qualifying", "Sprint Race", "Feature Qualifying", "Feature Race"]
        assert set(types) <= {"Sunny", "Mixed", "Rain"}
        if phase == 2:
            assert set(types) == {"Sunny", "Mixed", "Rain"}
            assert not any("slot_" in f and "slot_type" not in f for f in text)
            return

        weathers = set()
        for n in range(1, 5):
            slots = [
                text[f"session_{n}_slot_{m}_label"]
                for m in range(1, 9)
                if f"session_{n}_slot_{m}_label" in text
            ]
            assert slots
            weathers.update(slots)
            one_weather = len(set(slots)) == 1
            assert text[f"session_{n}_summary"] == (
                slots[0] if one_weather else " → ".join(slots)
            )
        assert weathers == {"Clear", "Light Cloud", "Overcast", "Wet", "Very Wet"}
