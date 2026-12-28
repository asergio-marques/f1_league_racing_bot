"""`/driver nationality` on the change queue (#878).

A league without the signup module gives its drivers their nationality by hand: a league manager
sets or clears it with `/driver nationality`, the value one the signup wizard admits (an
adjective, a country, or `other`), stored as the canonical adjective. The command is refused while
the signup module is on, the nationality then being the one the driver's approved signup gives,
and while the image module's nationality switch is off, naming the switch; a member with no driver
profile is refused, and text the bot does not read as a nationality is refused at the command. It
is a change on the league's lane: the queue's acknowledgement its first reply, then one save
setting the profile's nationality and writing its `DRIVER_NATIONALITY_SET` audit entry and its
line, "(was …)" naming the value it replaced. A value already held changes nothing, and the line
says so. The test-mode `/driver` group carries the same command, so a fake driver is given a
nationality as a real one is.

These run on the bot the entry point builds, its configuration read from the database, with the
real queue and "now" pinned: Racer (4242) a driver holding a profile and a member of the server,
no season, the signup module off and the image module on with its nationality switch on, unless a
case says otherwise. Admin (77) runs every command.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import (
    Clock,
    change_rows,
    http_error,
    league_bot,
    league_queue,
    member,
    run_queue,
    seed_server,
    step_rows,
    stopped_job,
    tier_member,
)
from tests.support.season_league import set_module_flag
from tests.support.settings_league import audit_rows, last_said, said, unruled
from tests.support.settings_league import interaction as member_asks
from tests.support.setup_rounds import acknowledged
from tests.support.undecorate import undecorate

ACTOR_ID = 77
_NAMED = f"`Admin` (`<@{ACTOR_ID}>`)"
NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)

RACER = 4242

_KIND = "core.driver_nationality"
_AUDIT_TYPE = "DRIVER_NATIONALITY_SET"
_NOT_SET = "not set"


@pytest.fixture
async def league(tmp_path):
    """The league of the module docstring, on the bot the entry point builds, its real change
    queue's "now" pinned to `NOW`."""
    db_path = str(tmp_path / "driver_nationality.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    await set_module_flag(db_path, "images", True)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state) "
            "VALUES (?, 'UNASSIGNED')",
            (str(RACER),),
        )
        await db.commit()
    bot = await league_bot(db_path, real_config=True)
    league_queue(bot, db_path, now=Clock(NOW))
    return SimpleNamespace(bot=bot, db_path=db_path)


async def _write(league, sql: str, *args) -> None:
    """Write to the league's database directly, as nothing the bot offers would."""
    async with get_connection(league.db_path) as db:
        await db.execute(sql, args)
        await db.commit()


async def _holds(league, nationality: str | None) -> None:
    """Racer's profile holds *nationality* (None: none)."""
    await _write(
        league, "UPDATE driver_profiles SET nationality = ? WHERE discord_user_id = ?",
        nationality, str(RACER),
    )


async def _images_off(league) -> None:
    """The image module switched off, its nationality switch left on."""
    await set_module_flag(league.db_path, "images", False)


async def _season_ongoing(league) -> None:
    """A season under way."""
    await _write(
        league,
        "INSERT INTO seasons (id, start_date, status, season_number, stage) "
        "VALUES (1, '2026-09-01', 'ACTIVE', 1, 'ONGOING')",
    )


def _asks(league):
    """Admin's (77) interaction for `/driver nationality`, recording every word they are told."""
    interaction = member_asks(
        league.bot, "driver nationality",
        user=member(ACTOR_ID, "Admin", "Admin#0001"),
    )
    racer = tier_member(None, member_id=RACER, display_name="Racer", name="racer")
    interaction.guild = MagicMock()
    interaction.guild.get_member = MagicMock(return_value=racer)
    return interaction, racer


async def _ask(league, interaction, racer, **nationality) -> None:
    """Admin runs the member group's `/driver nationality` for Racer, with the `nationality`
    given in *nationality*, or none, and nothing more: the queue is not run."""
    from leaguebot.core.cogs.driver_cog import DriverCog

    await undecorate(getattr(DriverCog, "nationality"))(
        DriverCog(league.bot), interaction, racer, **nationality
    )


async def _held(league) -> list[str | None]:
    """The nationality of every profile, by id."""
    async with get_connection(league.db_path) as db:
        cursor = await db.execute("SELECT nationality FROM driver_profiles ORDER BY id")
        return [row["nationality"] for row in await cursor.fetchall()]


def _lines(league) -> list[str]:
    """Every line the log channel took, without the rule drawn beneath each."""
    return [unruled(str(line)) for line in league.bot.log_channel.sent]


def _shown(nationality: str | None) -> str:
    return nationality if nationality is not None else _NOT_SET


def _doing(nationality: str | None, name: str = "Racer") -> str:
    """The queue's acknowledgement of the change: setting the nationality asked for, or clearing
    it where none is."""
    if nationality is None:
        return f"Clearing **`{name}`**'s nationality"
    return f"Setting **`{name}`**'s nationality to **{nationality}**"


def _done(new: str | None, old: str | None, name: str = "Racer") -> str:
    """The reply once the change is saved: the nationality held now, and the one it replaced."""
    return f"✅ **`{name}`**'s nationality is now **{_shown(new)}** (was **{_shown(old)}**)."


#: The refusal while the signup module is on: the nationality is then the approved signup's.
_SIGNUP_ON = (
    "⛔ The signup module is on, so a driver's nationality is the one their approved signup "
    "gives. `/driver nationality` sets one only while the signup module is off."
)

#: The refusal while the image module's nationality switch is off, naming the switch.
_SWITCH_OFF = (
    "⛔ `/images config nationality-toggle` is off, so this league accepts no nationality and "
    "none can be set."
)


async def _switch_off(league) -> None:
    """The image module's nationality switch off, as `/images config nationality-toggle
    enable:False` saves it."""
    await _write(league, "UPDATE image_config SET nationality_accepted = 0")



def _refusal_line(reply: str) -> str:
    """The log channel's line for a refusal of `/driver nationality`, the reply's first line its
    reason."""
    from leaguebot.framework.utils.log_lines import reply_reason

    return f"⛔ `/driver nationality` refused for {_NAMED} — {reply_reason(reply)}"


async def _nothing_written(league, held: str | None) -> None:
    """Racer still holds *held*, and no change was queued or audited."""
    assert await _held(league) == [held]
    assert await change_rows(league.db_path) == []
    assert await audit_rows(league.db_path) == []


# ---------------------------------------------------------------------------
# The nationality field
# ---------------------------------------------------------------------------


async def test_the_nationality_field_offers_the_canonical_nationalities(league):
    """Admin starts typing in the `nationality` field of `/driver nationality`. "brit" offers
    British alone, matched by its adjective; "united king" offers British alone, matched by the
    country that maps to it; nothing typed offers the first 25 of the canonical nationalities in
    alphabetical order. Each choice is named and valued by the adjective, and every value offered
    is one the command reads as itself. In both the member group and the test-mode group the
    `nationality` field may be left empty, and offers these choices as it is typed in."""
    from leaguebot.core.cogs.driver_cog import DriverCog
    from leaguebot.core.cogs.driver_test_cog import DriverTestCog
    from leaguebot.core.utils.input_validator import parse_nationality
    from leaguebot.core.utils.nationality_autocomplete import nationality_choices
    from leaguebot.core.utils.nationality_data import NATIONALITY_LOOKUP

    canonical = sorted(set(NATIONALITY_LOOKUP.values()))
    offered = {typed: nationality_choices(typed) for typed in ("brit", "united king", "")}

    assert [(c.name, c.value) for c in offered["brit"]] == [("British", "British")]
    assert [(c.name, c.value) for c in offered["united king"]] == [("British", "British")]
    assert [c.value for c in offered[""]] == canonical[:25]
    for choices in offered.values():
        assert all(c.name == c.value and parse_nationality(c.value) == c.value for c in choices)
    for cog in (DriverCog(league.bot), DriverTestCog(league.bot)):
        [group] = [c for c in cog.get_app_commands() if c.name == "driver"]
        field = group.get_command("nationality").get_parameter("nationality")
        assert field.required is False
        assert field.autocomplete


# ---------------------------------------------------------------------------
# Setting, replacing and clearing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "held, typed, stored, meanwhile",
    [
        pytest.param(None, "British", "British", None, id="set"),
        pytest.param("French", "British", "British", None, id="replaced"),
        pytest.param(None, "United Kingdom", "British", None, id="a country, stored as its adjective"),
        pytest.param("British", None, None, None, id="cleared"),
        pytest.param(None, "British", "British", _images_off, id="the image module off"),
        pytest.param(None, "British", "British", _season_ongoing, id="a season under way"),
    ],
)
async def test_a_manager_sets_a_drivers_nationality(league, held, typed, stored, meanwhile):
    """Racer's profile holds *held* (none, French or British). In the fifth case the image module
    is off, its nationality switch still on; in the sixth a season is under way. Admin (77) runs
    `/driver nationality` for Racer with *typed* ("British", or the country "United Kingdom"), or
    with the value left out. They are answered at once with the queue's acknowledgement, "Setting
    **`Racer`**'s nationality to **British**", or "Clearing **`Racer`**'s nationality" where the value
    is left out, naming its first job, and nothing is written until the queue runs the change, of
    kind `core.driver_nationality`. Once it has, Racer holds *stored* (British, the country being
    stored as its adjective; none where the value was left out); one audit entry,
    `DRIVER_NATIONALITY_SET`, by Admin, on no division, stamped with the queue's clock, names Racer
    and his account and records the nationality before and after; the reply reads "✅ **`Racer`**'s
    nationality is now **<new>** (was **<old>**).", "not set" standing for none; and the log
    channel holds the success line once, naming Racer and mentioning his account, then
    "nationality: <new> (was <old>)". The change holds its save alone, a single job, so nothing is
    posted, reposted or redrawn beside it."""
    await _holds(league, held)
    if meanwhile is not None:
        await meanwhile(league)
    interaction, racer = _asks(league)

    await _ask(league, interaction, racer, **({} if typed is None else {"nationality": typed}))

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(interaction)[0] == (
        f"{acknowledged(_doing(stored))} It begins with job #{first_job}."
    )
    assert [row["kind"] for row in await change_rows(league.db_path)] == [_KIND]
    assert await _held(league) == [held]
    assert await audit_rows(league.db_path) == []
    await run_queue(league.bot)

    assert await _held(league) == [stored]
    assert len(await step_rows(league.db_path)) == 1
    assert [
        (row["change_type"], row["old_value"], row["new_value"],
         row["actor_id"], row["division_id"], row["timestamp"])
        for row in await audit_rows(league.db_path)
    ] == [(
        _AUDIT_TYPE,
        {"driver": "Racer", "user_id": str(RACER), "nationality": held},
        {"driver": "Racer", "user_id": str(RACER), "nationality": stored},
        ACTOR_ID, None, NOW.isoformat(),
    )]
    assert last_said(interaction) == _done(stored, held)
    assert _lines(league) == [
        f"{_NAMED} | /driver nationality | Success\n"
        f"  driver: `Racer` (`<@{RACER}>`)\n"
        f"  nationality: {_shown(stored)} (was {_shown(held)})"
    ]


@pytest.mark.parametrize(
    "held, typed",
    [
        pytest.param("British", "British", id="the value held"),
        pytest.param(None, None, id="a clear with none held"),
    ],
)
async def test_a_value_already_held_changes_nothing(league, held, typed):
    """The core specification's record of what changed: a setting found already holding the value
    asked for states that value alone. Racer's profile holds British, and Admin (77) runs
    `/driver nationality` for Racer with "British"; or it holds none, and Admin runs it with the
    value left out. The queue runs the change: Racer still holds the same value, no audit entry is
    written, the reply reads "Nothing changed: **`Racer`**'s nationality is already **<value>**.",
    "not set" standing for none, and the log channel holds one line, "Nothing changed", naming
    Racer and mentioning his account, then the nationality alone, with no "(was …)"."""
    await _holds(league, held)
    interaction, racer = _asks(league)

    await _ask(league, interaction, racer, **({} if typed is None else {"nationality": typed}))
    await run_queue(league.bot)

    assert await _held(league) == [held]
    assert await audit_rows(league.db_path) == []
    assert last_said(interaction) == (
        f"Nothing changed: **`Racer`**'s nationality is already **{_shown(held)}**."
    )
    assert _lines(league) == [
        f"{_NAMED} | /driver nationality | Nothing changed\n"
        f"  driver: `Racer` (`<@{RACER}>`)\n"
        f"  nationality: {_shown(held)}"
    ]


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


#: A set and a clear, each refused alike: what Racer holds, and what Admin types (None: the value
#: left out).
_SET_OR_CLEAR = [
    pytest.param(None, "British", id="a set"),
    pytest.param("French", None, id="a clear"),
]


@pytest.mark.parametrize("held, typed", _SET_OR_CLEAR)
async def test_refused_while_the_signup_module_is_on(league, held, typed):
    """The signup module is on. Racer holds no nationality and Admin (77) runs
    `/driver nationality` for him with "British"; or Racer holds French and Admin runs it with the
    value left out. Either way Admin is refused at once: "⛔ The signup module is on, so a
    driver's nationality is the one their approved signup gives. `/driver nationality` sets one
    only while the signup module is off." Racer still holds what he held, nothing is queued or
    audited, and the log channel takes the refusal as its only line."""
    await _holds(league, held)
    await set_module_flag(league.db_path, "signup", True)
    interaction, racer = _asks(league)

    await _ask(league, interaction, racer, **({} if typed is None else {"nationality": typed}))
    await run_queue(league.bot)

    assert said(interaction) == [_SIGNUP_ON]
    await _nothing_written(league, held)
    assert _lines(league) == [_refusal_line(_SIGNUP_ON)]


@pytest.mark.parametrize("held, typed", _SET_OR_CLEAR)
async def test_refused_while_the_nationality_switch_is_off(league, held, typed):
    """The image module's nationality switch is off, the signup module off. Racer holds no
    nationality and Admin (77) runs `/driver nationality` for him with "British"; or Racer holds
    French and Admin runs it with the value left out, a clear being refused as a set is. Either
    way Admin is refused at once, naming the switch: "⛔ `/images config nationality-toggle` is
    off, so this league accepts no nationality and none can be set." Racer still holds what he
    held, nothing is queued or audited, and the log channel takes the refusal as its only line."""
    await _holds(league, held)
    await _switch_off(league)
    interaction, racer = _asks(league)

    await _ask(league, interaction, racer, **({} if typed is None else {"nationality": typed}))
    await run_queue(league.bot)

    assert said(interaction) == [_SWITCH_OFF]
    await _nothing_written(league, held)
    assert _lines(league) == [_refusal_line(_SWITCH_OFF)]


async def test_a_value_the_bot_does_not_know_is_refused_at_the_command(league):
    """Racer holds no nationality. Admin (77) runs `/driver nationality` for him with "Narnian",
    which is neither a nationality nor a country the bot knows. Admin is refused at once, naming
    what was typed: "⛔ `Narnian` is not a nationality the bot knows. Pick one from the list, or
    type `other`." Nothing is asked of the queue: no change is queued, Racer still holds none, no
    audit entry is written, and the log channel takes the refusal as its only line."""
    unknown = (
        "⛔ `Narnian` is not a nationality the bot knows. Pick one from the list, or type `other`."
    )
    interaction, racer = _asks(league)

    await _ask(league, interaction, racer, nationality="Narnian")

    assert said(interaction) == [unknown]
    await _nothing_written(league, None)
    assert _lines(league) == [_refusal_line(unknown)]


async def test_a_member_with_no_profile_is_refused(league):
    """The signup module is off and Racer, a member of the server, holds no driver profile.
    Admin (77) runs `/driver nationality` for him with "British". Admin is refused at once: "⛓ No
    driver profile found for **`Racer`**." No profile is made, nothing is queued or audited, and the
    log channel takes the refusal as its only line."""
    no_profile = "⛓ No driver profile found for **`Racer`**."
    await _write(league, "DELETE FROM driver_profiles")
    interaction, racer = _asks(league)

    await _ask(league, interaction, racer, nationality="British")
    await run_queue(league.bot)

    assert said(interaction) == [no_profile]
    assert await _held(league) == []
    assert await change_rows(league.db_path) == []
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [_refusal_line(no_profile)]


# ---------------------------------------------------------------------------
# Judged again as the change starts
# ---------------------------------------------------------------------------


async def _signup_on(league) -> None:
    """The signup module switched on."""
    await set_module_flag(league.db_path, "signup", True)


async def _racer_left(league) -> None:
    """Racer leaves the server: Discord knows no such member."""
    server = MagicMock(spec=discord.Guild)
    server.get_member = MagicMock(return_value=None)
    server.fetch_member = AsyncMock(
        side_effect=http_error(discord.NotFound, status=404, text="Unknown Member")
    )
    league.bot.get_guild = MagicMock(return_value=server)


async def _profile_deleted(league) -> None:
    """Racer's driver profile deleted."""
    await _write(league, "DELETE FROM driver_profiles")


@pytest.mark.parametrize(
    "meanwhile, refusal, left",
    [
        pytest.param(_signup_on, _SIGNUP_ON, [None], id="signup switched on"),
        pytest.param(_switch_off, _SWITCH_OFF, [None], id="the switch saved off"),
        pytest.param(
            _profile_deleted, "⛓ No driver profile found for **`Racer`**.", [],
            id="the profile deleted",
        ),
        pytest.param(
            _racer_left, "⛔ **`Racer`** has left the server.", [None], id="the driver gone",
            marks=pytest.mark.xfail(
                strict=True, reason="#1110: a nationality of a driver who has left is not refused"
            ),
        ),
    ],
)
async def test_the_refusals_are_judged_again_as_the_change_starts(league, meanwhile, refusal, left):
    """Racer holds no nationality. Admin (77) runs `/driver nationality` for him with "British"
    and is acknowledged; before the queue runs the change, the signup module is switched on, the
    image module's nationality switch is saved off, Racer's driver profile is deleted, or Racer
    leaves the server [COR-PLC-007]. The change judges again as it starts and is refused: Admin's reply becomes the refusal the command
    gives at the ask, word for word (the signup module's, the switch's naming
    `/images config nationality-toggle`, "⛓ No driver profile found for **`Racer`**.", or "⛔
    **`Racer`** has left the server."); Racer
    holds no nationality still (or no profile at all), no audit entry is written, the log channel
    takes that refusal as its only line, and the league's lane is not stopped."""
    interaction, racer = _asks(league)

    await _ask(league, interaction, racer, nationality="British")
    assert said(interaction)[0].startswith(acknowledged(_doing("British")))
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(interaction) == refusal
    assert await _held(league) == left
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [_refusal_line(refusal)]
    assert await stopped_job(league.db_path) is None


# ---------------------------------------------------------------------------
# A fault in the save
# ---------------------------------------------------------------------------


async def test_a_discarded_save_changes_nothing(league):
    """Racer holds no nationality. Admin (77) runs `/driver nationality` for him with "British",
    and the audit entry's write fails on the database as the queue runs the change. The
    nationality is not saved either, the nationality and its audit entry being one save: Racer
    holds none still, no audit entry stands and the log channel holds no success line. The
    league's lane stops at the job. Once a league admin discards the stopped job, Admin's reply
    reads "Nothing was changed: **`Racer`**'s nationality is still **not set**. Run
    `/driver nationality` again.", and the lane is clear."""
    from tests.support.change_queue import discard_job
    from tests.support.settings_league import fault_in

    interaction, racer = _asks(league)

    await _ask(league, interaction, racer, nationality="British")
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _held(league) == [None]
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in _lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(interaction) == (
        "Nothing was changed: **`Racer`**'s nationality is still **not set**. "
        "Run `/driver nationality` again."
    )
    assert await _held(league) == [None]
    assert await stopped_job(league.db_path) is None


# ---------------------------------------------------------------------------
# A fake driver, through the test-mode form
# ---------------------------------------------------------------------------


#: A fake driver, which no member field can name.
GHOST = "9000000000000000001"


async def test_a_fake_driver_is_given_a_nationality_through_the_test_mode_form(league):
    """The server is in test mode, and Ghost, a fake driver at Not Signed Up with no member behind
    it, holds no nationality, beside Racer. Admin (77) runs the test-mode group's
    `/driver nationality`, naming Ghost by its mention, with "British", and the queue runs the
    change. Ghost holds British and Racer still none; the reply reads "✅ **`Ghost`**'s nationality
    is now **British** (was **not set**)."; one `DRIVER_NATIONALITY_SET` audit entry, by Admin,
    on no division, names Ghost by its test name and its account; and the log channel's success
    line names Ghost and mentions its account, then "nationality: British (was not set)". The
    change holds its save alone, a single job, so nothing is posted or redrawn beside it."""
    from leaguebot.core.cogs.driver_test_cog import DriverTestCog

    await _write(league, "UPDATE server_configs SET test_mode_active = 1")
    await _write(
        league,
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, 'NOT_SIGNED_UP', 1, 'Ghost')",
        GHOST,
    )
    interaction, _racer = _asks(league)

    await undecorate(getattr(DriverTestCog, "nationality"))(
        DriverTestCog(league.bot), interaction, user=f"<@{GHOST}>", nationality="British"
    )
    assert said(interaction)[0].startswith(acknowledged(_doing("British", "Ghost")))
    await run_queue(league.bot)

    assert await _held(league) == [None, "British"]
    assert len(await step_rows(league.db_path)) == 1
    assert last_said(interaction) == _done("British", None, "Ghost")
    assert [
        (row["change_type"], row["old_value"], row["new_value"], row["actor_id"],
         row["division_id"])
        for row in await audit_rows(league.db_path)
    ] == [(
        _AUDIT_TYPE,
        {"driver": "Ghost", "user_id": GHOST, "nationality": None},
        {"driver": "Ghost", "user_id": GHOST, "nationality": "British"},
        ACTOR_ID, None,
    )]
    assert _lines(league) == [
        f"{_NAMED} | /driver nationality | Success\n"
        f"  driver: `Ghost` (`<@{GHOST}>`)\n"
        "  nationality: British (was not set)"
    ]
