"""The flag each driver is drawn with (`leaguebot/image/services/aspects/driver_flags.py`): the one
place the nationality a driver holds meets the image module's nationality switch, for every picture
that draws drivers."""
from __future__ import annotations

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.image.models.driver_flag import FLAG_MISSING, NO_FLAG, DriverFlag
from leaguebot.image.services.aspects.driver_flags import flag_of, read_driver_flags, read_flags_of

BRITISH, STATELESS, UNKNOWN, PAST_ACCOUNT = 101, 102, 103, 104


@pytest.mark.parametrize(
    ("nationality", "accepted", "flag"),
    [
        pytest.param("British", True, DriverFlag(country="United Kingdom"), id="held"),
        pytest.param("Other", True, DriverFlag(country="Other"), id="other-is-a-value"),
        pytest.param(None, True, FLAG_MISSING, id="none-held"),
        pytest.param("  ", True, FLAG_MISSING, id="blank"),
        pytest.param("British", False, NO_FLAG, id="switch-off-beats-one-held"),
        pytest.param(None, False, NO_FLAG, id="switch-off-none-held"),
    ],
)
def test_the_flag_follows_the_switch_and_then_the_nationality(nationality, accepted, flag):
    """With nationalities accepted a driver flies their country's flag, and one holding none is
    missing theirs; with them not accepted there is no flag and nothing to report, for a driver
    who gave a nationality before the switch was turned off as for any other."""
    assert flag_of(nationality, accepted=accepted) == flag


@pytest.fixture
async def db_path(tmp_path):
    """A league holding a British driver (101), whose past account is 104, and a driver with no
    nationality (102); 103 is nobody's account."""
    path = str(tmp_path / "flags.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.executemany(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state, nationality) "
            "VALUES (?, ?, 'ACTIVE', ?)",
            [(1, str(BRITISH), "British"), (2, str(STATELESS), None)],
        )
        # Each profile's own account is recorded as the profile is made.
        await db.execute(
            "INSERT INTO driver_accounts (discord_user_id, driver_profile_id) VALUES (?, 1)",
            (str(PAST_ACCOUNT),),
        )
        await db.commit()
    return path


async def _switch_off(db_path):
    async with get_connection(db_path) as db:
        await db.execute("INSERT OR IGNORE INTO image_config (id) VALUES (1)")
        await db.execute("UPDATE image_config SET nationality_accepted = 0")
        await db.commit()


async def test_every_driver_asked_for_is_answered(db_path):
    """The British driver flies the United Kingdom's flag; the driver holding no nationality, and
    the account no driver holds, are each missing theirs."""
    assert await read_driver_flags(db_path, [BRITISH, STATELESS, UNKNOWN]) == {
        BRITISH: DriverFlag(country="United Kingdom"),
        STATELESS: FLAG_MISSING,
        UNKNOWN: FLAG_MISSING,
    }


async def test_no_driver_has_a_flag_while_nationalities_are_not_accepted(db_path):
    """The switch off, every driver asked for is answered with no flag and nothing to report, and so
    is every nationality a preview would invent."""
    await _switch_off(db_path)

    assert await read_driver_flags(db_path, [BRITISH, STATELESS, UNKNOWN]) == {
        BRITISH: NO_FLAG, STATELESS: NO_FLAG, UNKNOWN: NO_FLAG,
    }
    assert await read_flags_of(db_path, ["British", "Other"]) == [NO_FLAG, NO_FLAG]


async def test_a_past_account_finds_the_driver_only_where_asked(db_path):
    """A verdict names the account a result was recorded under, which the driver may have left:
    asked for any account, 104 is the British driver's; asked for current ones, it is nobody's."""
    assert await read_driver_flags(db_path, [PAST_ACCOUNT], any_account=True) == {
        PAST_ACCOUNT: DriverFlag(country="United Kingdom")
    }
    assert await read_driver_flags(db_path, [PAST_ACCOUNT]) == {PAST_ACCOUNT: FLAG_MISSING}


async def test_an_unreadable_switch_draws_the_flags(db_path):
    """The image configuration cannot be read, its table gone: the flags are drawn, as the switch's
    default has it."""
    async with get_connection(db_path) as db:
        await db.execute("DROP TABLE image_config")
        await db.commit()

    assert await read_driver_flags(db_path, [BRITISH]) == {
        BRITISH: DriverFlag(country="United Kingdom")
    }
