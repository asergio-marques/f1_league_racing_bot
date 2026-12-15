"""A season keeps whether it accepted a driver's nationality (#878).

The image module's nationality switch is fixed for a season from the confirmation of its
configuration to its end, and every season records what it was, whether or not the signup module
is on and whatever the image module's own switch says. The record is written by the image module's
subscriber to the "configuration confirmed" hook, on the confirmation's own connection, so that it
stands or falls with the confirmation's save; a second confirmation replaces it, and deleting the
season deletes it. Nothing a league sees reads it yet: it is the season's history.

The confirmation is driven through the real queue on `configuring_league`'s season 3 (see
`tests/core/test_configuration_confirm_change.py`); the replacement and the delete call the image
module's subscribers directly, on a database the migrations build.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import run_queue, stopped_job
from tests.support.season_league import (
    SEASON_ID,
    configuring_league,
    post_config_review,
    press_approve,
)

#: Why each test here fails until the image module keeps the season's record.
NOT_BUILT = "#878: the image module does not yet keep a season's nationality switch"

#: The record's columns, as the tests read them.
RECORD = "SELECT season_id, nationality_accepted, captured_at FROM image_season_config"


def _as_naive(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).replace(tzinfo=None)


async def _records(db_path: str) -> list[tuple[Any, ...]]:
    async with get_connection(db_path) as db:
        cursor = await db.execute(f"{RECORD} ORDER BY season_id")
        return [tuple(row) for row in await cursor.fetchall()]


async def _image_config(league: Any, *, images_on: bool, accepted: bool) -> None:
    """The image module switched *images_on*, its nationality switch set *accepted*, as
    `/module enable|disable images` and `/images config nationality-toggle` leave them."""
    await league.switch("images", images_on)
    await league.write("UPDATE image_config SET nationality_accepted = ?", int(accepted))


async def _confirm(league: Any) -> None:
    """Admin presses ✅ Confirm configuration on a season-3 review, and the queue runs."""
    await press_approve(league, await post_config_review(league))
    assert not league.errors, league.errors
    await run_queue(league.bot)


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
@pytest.mark.parametrize(
    ("signup", "image_config", "accepted"),
    [
        pytest.param(False, None, 1, id="signup-off-no-image-configuration"),
        pytest.param(False, {"images_on": False, "accepted": False}, 0,
                     id="signup-off-image-off-switch-off"),
        pytest.param(True, {"images_on": False, "accepted": True}, 1,
                     id="signup-on-image-off-switch-on"),
        pytest.param(True, {"images_on": True, "accepted": False}, 0,
                     id="signup-on-image-on-switch-off"),
    ],
)
async def test_confirming_the_configuration_records_the_switch(
    tmp_path, monkeypatch, signup, image_config, accepted
):
    """Season 3 is in configuration, the signup module on or off. The league holds no image
    configuration (a fresh server, where the switch is on), or the image module is on or off with
    the nationality switch on or off. Admin confirms the configuration and the queue runs: the
    season leaves configuration, and season 3 holds one record of the switch as it stood, on (1)
    or off (0), whatever either module's switch, stamped with the queue's clock."""
    league = await configuring_league(tmp_path, signup=signup, monkeypatch=monkeypatch)
    if image_config is not None:
        await _image_config(league, **image_config)

    await _confirm(league)

    assert (await league.season())["stage"] != "CONFIGURATION"
    [(season_id, kept, captured_at)] = await _records(league.db_path)
    assert (season_id, kept) == (SEASON_ID, accepted)
    assert _as_naive(captured_at) == league.clock().replace(tzinfo=None)


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_fault_in_the_confirmation_s_save_keeps_no_record(tmp_path, monkeypatch):
    """Season 3 is in configuration with the nationality switch off, and a further subscriber to
    the "configuration confirmed" hook, called after the image module's, raises as a fault of the
    database would. Admin confirms and the queue stops at the save: the season is still in
    configuration and no record of the switch is kept, the image module having written it on the
    confirmation's connection, which is rolled back."""
    league = await configuring_league(tmp_path, monkeypatch=monkeypatch)
    await _image_config(league, images_on=False, accepted=False)

    async def failing(*_args: Any) -> None:
        raise RuntimeError("disk I/O error")

    league.bot.configuration_confirmed.subscribe(failing)

    await _confirm(league)

    assert await stopped_job(league.db_path) is not None
    assert (await league.season())["stage"] == "CONFIGURATION"
    assert await _records(league.db_path) == []


# ── The image module's subscribers, called directly ───────────────────────


@pytest.fixture
async def db_path(tmp_path):
    """A league with season 5 completed and season 6 in configuration, the image
    configuration's defaults and nothing else."""
    path = str(tmp_path / "season_config.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, interaction_channel_id, "
            "log_channel_id) VALUES (1, 1, 2, 3)"
        )
        for season_id, number, status, stage in (
            (5, 1, "COMPLETED", "COMPLETED"), (6, 2, "SETUP", "CONFIGURATION"),
        ):
            await db.execute(
                "INSERT INTO seasons (id, start_date, status, season_number, stage) "
                "VALUES (?, '2026-09-17', ?, ?, ?)",
                (season_id, status, number, stage),
            )
        await db.execute("INSERT OR IGNORE INTO image_config (id) VALUES (1)")
        await db.commit()
    return path


async def _set_switch(db_path: str, accepted: bool) -> None:
    async with get_connection(db_path) as db:
        await db.execute("UPDATE image_config SET nationality_accepted = ?", (int(accepted),))
        await db.commit()


async def _confirmed(db_path: str, season_id: int, now: datetime) -> None:
    """Season *season_id*'s configuration confirmed: the image module's subscriber called on the
    save's connection, committing nothing of its own."""
    from leaguebot.image.services.config.season_config import configuration_confirmed_on

    async with get_connection(db_path) as db:
        await configuration_confirmed_on(db, season_id, now)
        assert db.in_transaction
        await db.commit()


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_second_confirmation_replaces_the_record(db_path):
    """Season 5's configuration is confirmed with the nationality switch on; the switch is turned
    off and it is confirmed again, a day on. Season 5 keeps one record, the later: off, stamped
    with the later clock."""
    first = datetime(2026, 3, 1, 12, 30, tzinfo=timezone.utc)
    later = datetime(2026, 3, 2, 12, 30, tzinfo=timezone.utc)
    await _confirmed(db_path, 5, first)
    await _set_switch(db_path, False)

    await _confirmed(db_path, 5, later)

    [(season_id, kept, captured_at)] = await _records(db_path)
    assert (season_id, kept) == (5, 0)
    assert _as_naive(captured_at) == later.replace(tzinfo=None)


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_deleting_a_season_deletes_its_record_alone(db_path):
    """Seasons 5 and 6 are each recorded with the nationality switch on. Season 5 is deleted: the
    image module's subscriber, called on the delete's connection, deletes season 5's record and
    commits nothing; season 6's record stands."""
    from leaguebot.image.services.config.season_config import season_deleted_on

    now = datetime(2026, 3, 1, 12, 30, tzinfo=timezone.utc)
    await _confirmed(db_path, 5, now)
    await _confirmed(db_path, 6, now)

    async with get_connection(db_path) as db:
        await season_deleted_on(db, 5)
        assert db.in_transaction
        await db.commit()

    assert [row[:2] for row in await _records(db_path)] == [(6, 1)]
