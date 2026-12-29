"""Graphics draw a driver under the signup they gave for the season being drawn (issue #220).

Signups are kept, never overwritten, so a driver who has signed up in two seasons holds a
record for each. A graphic of one season reads the name from that season's signup; with no
season named, or none held for it, it reads the driver's latest signup. The nationality is not
a signup's: a driver holds one, on their profile (#878).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.services.drivers.driver_names import read_driver_names, read_driver_nationalities
from leaguebot.image.models.driver_flag import FLAG_MISSING, DriverFlag
from leaguebot.image.services.aspects.image_verdict_service import VerdictKind

SERVER_ID = 22060
USER = 5150



def _hook(db_path):
    """The hook signup answers how a driver is named, as the builder signs it up."""
    from tests.support.review_workflows import sign_up_driver_names_read

    holder = SimpleNamespace(db_path=db_path)
    sign_up_driver_names_read(holder)
    return holder.driver_names_read


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "identity.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 1, 2, 3)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status, season_number) "
            "VALUES (1, '2025-01-01', 'COMPLETED', 1), (2, '2026-01-01', 'ACTIVE', 2)",
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id, tier) "
            "VALUES (11, 1, 'Old Pro', 1, 1), (21, 2, 'Pro', 1, 1)"
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at) VALUES (111, 11, 1, 'NORMAL', 'Silverstone Circuit', "
            "'2025-06-01T14:00:00+00:00')"
        )
        await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state) "
            "VALUES (?, 'ASSIGNED')",
            (str(USER),),
        )
        for season_id, name, nationality in ((1, "Old Name", "French"), (2, "New Name", "British")):
            await db.execute(
                "INSERT INTO signup_records (created_at, season_id, discord_user_id, "
                "server_display_name, nationality) VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?, ?)",
                (season_id, str(USER), name, nationality),
            )
        await db.commit()
    return path


async def test_a_graphic_of_the_earlier_season_draws_that_seasons_signup(db_path):
    assert (await read_driver_names(db_path, _hook(db_path), None, [USER], division_id=11))[USER] == "Old Name"


async def test_a_graphic_of_the_later_season_draws_its_own_signup(db_path):
    assert (await read_driver_names(db_path, _hook(db_path), None, [USER], division_id=21))[USER] == "New Name"


async def test_with_no_season_named_the_latest_signup_is_read(db_path):
    assert (await read_driver_names(db_path, _hook(db_path), None, [USER]))[USER] == "New Name"


async def test_a_season_holding_no_signup_falls_back_to_the_latest(db_path):
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM signup_records WHERE season_id = 1")
        await db.commit()

    assert (await read_driver_names(db_path, _hook(db_path), None, [USER], division_id=11))[USER] == "New Name"


async def test_a_verdict_draws_the_driver_s_one_nationality(db_path):
    """The driver signed up to season 1 giving French and to season 2 giving British, and their
    profile holds German. Round 111 belongs to season 1; the verdict drawn for it flies Germany's
    flag, for the driver's own nationality, not that season's signup's."""
    from unittest.mock import MagicMock

    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET nationality = 'German' WHERE discord_user_id = ?",
            (str(USER),),
        )
        await db.commit()

    from leaguebot.image.services.aspects.image_verdict_post import build_drawing

    drawing = await build_drawing(
        guild=MagicMock(), db_path=db_path, driver_names_read=_hook(db_path),
        round_id=111,
        kind=VerdictKind.PENALTY, season_number=1, division_name="Old Pro", round_number=1,
        session_label="Feature Race", driver_name="Old Name", driver_discord_id=USER,
        penalty_description="+5s", description_text="", justification_text="",
    )

    assert drawing.driver_flag == DriverFlag(country="Germany")


async def test_a_verdict_is_drawn_without_the_flag_of_a_driver_who_cannot_be_read(
    db_path, monkeypatch
):
    """The driver's nationality cannot be read as the verdict is drawn, the database failing: the
    drawing is made all the same, its flag missing, so that the picture is posted and says so."""
    import sqlite3
    from unittest.mock import AsyncMock, MagicMock

    from leaguebot.image.services.aspects import driver_flags
    from leaguebot.image.services.aspects.image_verdict_post import build_drawing

    monkeypatch.setattr(
        driver_flags, "read_driver_nationalities",
        AsyncMock(side_effect=sqlite3.OperationalError("disk I/O error")),
    )

    drawing = await build_drawing(
        guild=MagicMock(), db_path=db_path, driver_names_read=_hook(db_path), round_id=111,
        kind=VerdictKind.PENALTY, season_number=1, division_name="Old Pro", round_number=1,
        session_label="Feature Race", driver_name="Old Name", driver_discord_id=USER,
        penalty_description="+5s", description_text="", justification_text="",
    )

    assert drawing.driver_name == "Old Name"
    assert drawing.driver_flag == FLAG_MISSING


#: The account the driver of the fixture moves to, leaving USER a past account of theirs.
USER_NOW = 5151


@pytest.mark.parametrize(
    ("season_id", "name"),
    [
        pytest.param(1, "Old Name", id="season-1"),
        pytest.param(2, "New Name", id="season-2"),
        pytest.param(None, "New Name", id="no-season-named"),
    ],
)
async def test_a_driver_is_read_with_the_nationality_their_profile_holds(db_path, season_id, name):
    """The driver signed up to season 1 as Old Name, French, and to season 2 as New Name,
    British, and their profile holds German as their one nationality. They then move from account
    5150 to 5151. Read for season *season_id* (none named reads the latest signup), through
    their current account and, as a verdict reads, through their past one, the driver carries
    that season's signup name and German, the profile's nationality, not a signup's; and the
    graphics' nationality reader, asked for the current account, answers German."""
    from leaguebot.core.services.drivers.driver_names import read_driver_records

    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_profiles SET nationality = 'German', discord_user_id = ? "
            "WHERE discord_user_id = ?",
            (str(USER_NOW), str(USER)),
        )
        await db.commit()

    now = await read_driver_records(db_path, _hook(db_path), [USER_NOW], season_id=season_id)
    past = await read_driver_records(
        db_path, _hook(db_path), [USER], season_id=season_id, any_account=True
    )

    for records, asked in ((now, USER_NOW), (past, USER)):
        record = records[str(asked)]
        assert (record.signup_name, record.nationality) == (name, "German")
    assert await read_driver_nationalities(db_path, [USER_NOW]) == {USER_NOW: "German"}


async def test_a_server_display_name_is_cleaned_before_it_is_drawn(db_path):
    """Every graphic's names come through here, and are cleaned by the lineup's chain (#362)."""
    from unittest.mock import MagicMock

    guild = MagicMock()
    guild.get_member = lambda _uid: SimpleNamespace(display_name="Marco \U0001F3CE\uFE0F Racer")

    names = await read_driver_names(db_path, _hook(db_path), guild, [USER])

    assert names[USER] == "Marco Racer"

