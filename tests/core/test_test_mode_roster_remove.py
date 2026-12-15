"""`/test-mode roster remove` on the change queue (#283).

The command is a change on the league's lane: the fake driver, named by its mention (#593),
carried with it by its synthetic ID, the queue's acknowledgement its first reply, and one save deleting the driver, keeping their
history, and writing its `TEST_DRIVER_REMOVED` audit entry, stamped with the queue's clock, then
the reply and the line in the words the command used before the queue. Text that is no mention, a
bare ID included, is refused at the command, before the ask. Test mode and the driver are
judged at the ask and again as the change starts. A fake driver is not a league's setting, so a
fault in the save stops the league's lane, as any change's does, with nothing saved; once a league
admin discards the stopped job, the reply says nothing was removed and to run the command again.

These run on `season_league`'s league: season 3 in Placements, test mode on, McLaren (full name
"McLaren F1 Team") in Am holding Charles, a real driver, in its first seat and the fake driver
Mock Alpha in its second.
"""
from __future__ import annotations

import pytest

# Imported as a module: pytest tries to collect a bare `TestModeCog` name as a test class.
from leaguebot.core.cogs import test_mode_cog
from tests.support.change_queue import change_rows, member, run_queue, step_rows, stopped_job
from tests.support.season_league import (
    AM,
    CHARLES,
    MCLAREN,
    SEASON_ID,
    SEASON_NUMBER,
    season_league,
)
from tests.support.settings_league import audit_rows, last_said, said, unruled
from tests.support.settings_league import interaction as member_asks
from tests.support.setup_rounds import acknowledged
from tests.support.undecorate import undecorate


ACTOR_ID = 77
_NAMED = f"Admin (`<@{ACTOR_ID}>`)"

#: Mock Alpha's synthetic id.
MOCK_ID = "9000000000000000001"

#: An earlier test season, now completed, its Am division and its Alpha Racing team.
_FINISHED_SEASON, _FINISHED_AM, _FINISHED_ALPHA = 91, 92, 93

_AUDIT_TYPE = "TEST_DRIVER_REMOVED"
_DOING = "Removing fake driver **Mock Alpha**"
_NOT_IN_TEST_MODE = "⛔ This command is only available when test mode is enabled."
_NOT_FOUND = "⛔ No test driver found for that mention on this server."
_NOT_A_MENTION = (
    "❌ `user` must be a mention of the fake driver, as `/test-mode roster list` shows it."
)

#: Why a test fails until #593 is built.
_MENTION_ONLY = "#593: roster remove still takes the fake driver by a bare ID"

_MID_SIGNUP = (
    "⛔ **Mock Alpha** has a signup in progress. Finish it — approve or reject it — or cancel it "
    "first."
)
_RACED = "⛔ **Mock Alpha** has raced, and a fake driver who has raced is never removed."
_FLAGGED = (
    "⛔ **Mock Alpha** carries the former-driver flag, and a fake driver who carries it is never "
    "removed."
)
_SEATED = "⛔ **Mock Alpha** holds a confirmed seat. Run `/driver sack` first."

_SIGNED_UP = (
    "⛔ **Mock Alpha** has signed up, and a fake driver who has signed up is never removed."
)


@pytest.fixture
async def league(tmp_path):
    """`season_league`'s season in Placements under test mode, Mock Alpha a fake driver
    in McLaren's second seat in Am; `cog` is the test-mode cog on its bot."""
    built = await season_league(tmp_path, test_mode=True)
    await built.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, 'ASSIGNED', 1, 'Mock Alpha')",
        MOCK_ID,
    )
    await built.write(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, 2, (SELECT id FROM driver_profiles WHERE discord_user_id = ?))",
        MCLAREN, MOCK_ID,
    )
    await built.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT p.id, ?, ?, s.id, 0 FROM driver_profiles p "
        "JOIN team_seats s ON s.driver_profile_id = p.id WHERE p.discord_user_id = ?",
        SEASON_ID, AM, MOCK_ID,
    )
    cog = test_mode_cog.TestModeCog.__new__(test_mode_cog.TestModeCog)
    cog.bot = built.bot
    built.cog = cog
    return built


def _asks(league):
    """Admin's (77) interaction for `/test-mode roster remove`, recording every word they are
    told."""
    return member_asks(
        league.bot, "test-mode roster remove", user=member(ACTOR_ID, "Admin", "Admin#0001")
    )


async def _ask(league, interaction, user: str = f"<@{MOCK_ID}>") -> None:
    """Admin removes the driver named by the text *user* (Mock Alpha's mention unless said
    otherwise), and nothing more: the queue is not run."""
    await undecorate(test_mode_cog.TestModeCog.roster_remove)(league.cog, interaction, user)


async def _drivers(league) -> list[dict]:
    """Every driver profile still standing: their id, whether fake, and the McLaren seat they
    hold."""
    return await league.rows(
        "SELECT p.discord_user_id, p.is_test_driver, s.seat_number "
        "FROM driver_profiles p "
        "LEFT JOIN team_seats s ON s.driver_profile_id = p.id AND s.team_instance_id = ? "
        "WHERE p.discord_user_id IN (?, ?) ORDER BY p.id",
        MCLAREN, str(CHARLES), MOCK_ID,
    )


#: Charles and Mock Alpha, both in their McLaren seats.
_BOTH = [
    {"discord_user_id": str(CHARLES), "is_test_driver": 0, "seat_number": 1},
    {"discord_user_id": MOCK_ID, "is_test_driver": 1, "seat_number": 2},
]


def _watch_deletions(league) -> list[list[int]]:
    """Sign a module up to the bot's own delete hook, as attendance and results are, and return
    the profile ids it is handed at each call. On the connection it is handed it renames every
    driver it is told of, so that a test can see whether what a module wrote went with the
    save."""
    handed: list[list[int]] = []

    async def deleting(db, profile_ids: list[int]) -> None:
        handed.append(list(profile_ids))
        await db.execute(
            "UPDATE driver_profiles SET test_display_name = 'Erased' "
            f"WHERE id IN ({','.join('?' for _ in profile_ids)})",
            profile_ids,
        )

    league.bot.profiles_deleted.subscribe(deleting)
    return handed


async def _profile_id(league) -> int:
    [row] = await league.rows("SELECT id FROM driver_profiles WHERE discord_user_id = ?", MOCK_ID)
    return row["id"]


def _lines(league) -> list[str]:
    """Every line the log channel took, without the rule drawn beneath each."""
    return [unruled(str(line)) for line in league.bot.log_channel.sent]


def _refused(refusal: str) -> str:
    return f"⛔ `/test-mode roster remove` refused for {_NAMED} — {refusal[2:]}"


@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_a_removal_and_its_audit_entry_and_line_are_one_save(league):
    """The core specification's test roster, changed by hand under test mode, and its record of
    what changed. The season is in Placements under test mode, Mock Alpha a fake driver
    in McLaren's second seat in Am beside Charles, a real driver, in its first. Admin (77) runs
    `/test-mode roster remove` with Mock Alpha's mention. They are answered at once with the
    queue's acknowledgement, "Removing fake driver **Mock Alpha**", naming its first job, and
    nothing is written until the queue runs the change, of kind `core.test_roster_remove`. Once
    it has, Mock Alpha's profile is gone and McLaren's second seat free, Charles untouched in the
    first; one audit entry, `TEST_DRIVER_REMOVED`, by Admin, on Am, stamped with the queue's
    clock, records the driver, id, team's full name and division, each unset after, and no
    nationality, a fake driver's being its signup's alone;
    the bot's own delete hook, which each module signs up to so that it deletes its own rows of
    the driver, is called once, with Mock Alpha's profile; the acknowledgement reads today's
    reply, naming the driver and the team's full name; and the log channel holds the success
    line once, naming the driver with their mention, which carries the ID a maintainer would need
    to add the driver back, and the team, with no `user_id` line (#803)."""
    handed = _watch_deletions(league)
    profile_id = await _profile_id(league)
    interaction = _asks(league)

    await _ask(league, interaction)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(interaction)[0] == f"{acknowledged(_DOING)} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == [
        "core.test_roster_remove"
    ]
    assert await _drivers(league) == _BOTH
    assert await audit_rows(league.db_path) == []
    assert handed == []
    await run_queue(league.bot)

    assert await _drivers(league) == _BOTH[:1]
    assert handed == [[profile_id]]
    assert await league.rows(
        "SELECT 1 FROM team_seats WHERE team_instance_id = ? AND seat_number = 2 "
        "AND driver_profile_id IS NULL",
        MCLAREN,
    )
    old = {"driver": "Mock Alpha", "user_id": MOCK_ID, "team": "McLaren F1 Team",
           "division": "Am"}
    assert [
        (row["change_type"], row["old_value"], row["new_value"],
         row["actor_id"], row["division_id"], row["timestamp"])
        for row in await audit_rows(league.db_path)
    ] == [(
        _AUDIT_TYPE, old, dict.fromkeys(old), ACTOR_ID, AM, league.clock.now.isoformat(),
    )]
    assert last_said(interaction) == (
        "✅ Removed fake driver **Mock Alpha** from **McLaren F1 Team**."
    )
    assert _lines(league) == [
        f"{_NAMED} | /test-mode roster remove | Success\n"
        f"  driver: Mock Alpha (`<@{MOCK_ID}>`)\n"
        "  team: McLaren F1 Team"
    ]


async def _test_mode_off(league) -> None:
    await league.set_test_mode(False)


def _signing_up(state: str):
    """Mock Alpha gives up McLaren's seat and their place in Am, and is part way through a
    signup, at *state*."""

    async def meanwhile(league) -> None:
        await _unseated(league)
        await league.write(
            "UPDATE driver_profiles SET current_state = ? WHERE discord_user_id = ?",
            state, MOCK_ID,
        )

    return meanwhile


async def _former_driver(league) -> None:
    """Mock Alpha carries the former-driver flag, as a driver sacked after racing does."""
    await league.write(
        "UPDATE driver_profiles SET former_driver = 1 WHERE discord_user_id = ?", MOCK_ID
    )


async def _raced(league) -> None:
    """Results holds a record of Mock Alpha in Am: the modules, asked which divisions an
    account raced in, name Am for Mock Alpha's ID and none for any other."""

    async def raced_in(db, accounts):
        return {AM} if MOCK_ID in accounts else set()

    league.bot.divisions_raced_read.subscribe(raced_in)


async def _seat_confirmed(league) -> None:
    """Mock Alpha's McLaren seat in Am is confirmed: the placement committed."""
    await league.write(
        "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = "
        "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
        MOCK_ID,
    )


async def _raced_and_seated(league) -> None:
    """Results holds a record of Mock Alpha in Am, and their McLaren seat in Am is confirmed."""
    await _raced(league)
    await _seat_confirmed(league)


async def _raced_and_flagged(league) -> None:
    """Mock Alpha carries the former-driver flag, and results holds a record of them in Am, as a
    driver who raced and was then sacked does."""
    await _former_driver(league)
    await _raced(league)


async def _flagged_and_seated(league) -> None:
    """Mock Alpha carries the former-driver flag, and their McLaren seat in Am is confirmed."""
    await _former_driver(league)
    await _seat_confirmed(league)


async def _signup_kept(league, *, approved: bool) -> None:
    """Signup keeps a signup record under Mock Alpha's ID, approved or not."""
    await league.write(
        "INSERT INTO signup_records (season_id, discord_user_id, created_at, approved) "
        "VALUES (?, ?, '2026-01-01T00:00:00', ?)",
        SEASON_ID, MOCK_ID, int(approved),
    )


async def _signed_up_and_unseated(league) -> None:
    """Mock Alpha, unseated and at Not Signed Up, once signed up and was rejected: signup keeps
    the rejected record."""
    await _unseated(league)
    await league.write(
        "UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE discord_user_id = ?",
        MOCK_ID,
    )
    await _signup_kept(league, approved=False)


async def _signed_up_awaiting_review(league) -> None:
    """Mock Alpha, unseated, has signed up and awaits a league manager's review: their signup is
    kept, not yet approved."""
    await _signing_up("PENDING_ADMIN_APPROVAL")(league)
    await _signup_kept(league, approved=False)


async def _signed_up_and_seated(league) -> None:
    """Mock Alpha's signup was approved and their McLaren seat in Am confirmed."""
    await _seat_confirmed(league)
    await _signup_kept(league, approved=True)


async def _signed_up_meanwhile(league) -> None:
    """Signup comes to keep a signup record under Mock Alpha's ID, not approved, Mock Alpha staying
    in their unconfirmed McLaren seat."""
    await _signup_kept(league, approved=False)


@pytest.mark.parametrize(
    "meanwhile, user, refusal",
    [
        pytest.param(_test_mode_off, f"<@{MOCK_ID}>", _NOT_IN_TEST_MODE, id="test mode off"),
        pytest.param(None, "<@9000000000000000009>", _NOT_FOUND, id="a mention no driver holds"),
        pytest.param(None, f"<@{CHARLES}>", _NOT_FOUND, id="a real driver's mention"),
        pytest.param(None, f"<@{MOCK_ID}>", _NOT_A_MENTION, id="Mock Alpha's bare ID"),
        *(
            pytest.param(
                _signing_up(state), f"<@{MOCK_ID}>", _MID_SIGNUP, id=f"a driver at {state}"
            )
            for state in (
                "PENDING_SIGNUP_COMPLETION", "PENDING_ADMIN_APPROVAL",
                "AWAITING_CORRECTION_PARAMETER", "PENDING_DRIVER_CORRECTION",
            )
        ),
        pytest.param(_former_driver, f"<@{MOCK_ID}>", _FLAGGED, id="a former driver"),
        pytest.param(_raced, f"<@{MOCK_ID}>", _RACED, id="a driver who raced"),
        pytest.param(_seat_confirmed, f"<@{MOCK_ID}>", _SEATED, id="a confirmed seat"),
        pytest.param(_raced_and_seated, f"<@{MOCK_ID}>", _RACED, id="raced and in a confirmed seat"),
        pytest.param(_raced_and_flagged, f"<@{MOCK_ID}>", _RACED, id="raced and flagged"),
        pytest.param(_flagged_and_seated, f"<@{MOCK_ID}>", _FLAGGED, id="flagged and in a confirmed seat"),
        pytest.param(
            _signed_up_and_unseated, f"<@{MOCK_ID}>", _SIGNED_UP, id="signed up and unseated",
        ),
        pytest.param(
            _signed_up_awaiting_review, f"<@{MOCK_ID}>", _SIGNED_UP, id="signed up awaiting review",
        ),
        pytest.param(
            _signed_up_and_seated, f"<@{MOCK_ID}>", _SIGNED_UP, id="signed up and seated",
        ),
    ],
)
@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_it_is_refused_at_the_ask(league, meanwhile, user, refusal):
    """The season is in Placements under test mode, Mock Alpha a fake driver at McLaren in Am beside
    Charles, a real driver; then test mode is switched off; or Mock Alpha, unseated, is part way
    through a signup, at each state of one in progress; or Mock Alpha carries the former-driver
    flag, or results holds a record of them racing in Am, or their seat is confirmed, or their seat
    is confirmed and they have raced or carry the flag as well, or they have raced and carry the
    flag; or none of these. Admin (77) runs `/test-mode roster remove` with Mock Alpha's mention, a
    mention no driver holds, Charles's, or Mock Alpha's bare ID. They are refused at once, seen by
    them alone: a mention naming no fake driver, a real driver's included, with "No test driver
    found for that mention on this server.", a real driver never being one test mode may remove; a
    bare ID, as text that is no mention, with "`user` must be a mention of the fake driver, as
    `/test-mode roster list` shows it."; test mode off in the words the command has always used; for a signup in
    progress, "**Mock Alpha** has a signup in progress. Finish it — approve or reject it — or cancel
    it first."; and for a driver kept for any other reason, in the one text for the most final
    reason that holds, `/driver sack` named only where a seat alone keeps them, sacking freeing
    nothing else: "**Mock Alpha** has raced, and a fake driver who has raced is never removed."
    where results holds a record of them, flag or seat or not; "**Mock Alpha** carries the
    former-driver flag, and a fake driver who carries it is never removed." where they carry the
    flag without that record, seat or not; and "**Mock Alpha** holds a confirmed seat. Run `/driver
    sack` first." where only the seat keeps them. A fake driver who holds a signup record, approved
    or rejected (unseated at Not Signed Up, unseated awaiting review, or seated and confirmed), is
    told that first, ahead of any other reason they are kept: "**Mock Alpha** has signed up, and a
    fake driver who has signed up is never removed." Nothing is queued, every driver stands as they
    were, any seat kept, the bot's delete hook is not called, nothing is audited, and the log
    channel takes the refusal line."""
    if meanwhile is not None:
        await meanwhile(league)
    before = await _drivers(league)
    handed = _watch_deletions(league)
    interaction = _asks(league)

    await _ask(league, interaction, user)

    assert said(interaction) == [refusal]
    [reply] = interaction.response.send_message.await_args_list
    assert reply.kwargs.get("ephemeral") is True
    assert await change_rows(league.db_path) == []
    assert await _drivers(league) == before
    assert handed == []
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [_refused(refusal)]


async def _sacked_without_racing(league) -> None:
    """Mock Alpha's McLaren placement in Am is confirmed, which records them as a member of Am,
    and then `/driver sack` sacks them: their seat is freed, their placement gone, and they are
    back at Not Signed Up, the former-driver flag still clear and results holding no record of
    them, so that they never raced."""
    from leaguebot.core.services.drivers.placement_service import PlacementService
    from leaguebot.framework.db.database import get_connection

    await _seat_confirmed(league)
    async with get_connection(league.db_path) as db:
        [row] = await (await db.execute(
            "SELECT id FROM driver_profiles WHERE discord_user_id = ?", (MOCK_ID,)
        )).fetchall()
        await PlacementService(league.db_path).sack_seats_on(
            db, driver_profile_id=row["id"], season_id=SEASON_ID
        )
        await db.commit()


async def _kept_from_a_finished_season(league) -> None:
    """Mock Alpha holds no seat in the live season and is at Not Signed Up, kept from an earlier
    test season, now completed, in which they held a confirmed seat at Alpha Racing in that
    season's own Am, placed there without signing up and never racing."""
    await _unseated(league)
    await league.write(
        "UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE discord_user_id = ?",
        MOCK_ID,
    )
    await league.write(
        "INSERT INTO seasons (id, start_date, status, season_number) "
        "VALUES (?, '2030-01-01', 'COMPLETED', ?)",
        _FINISHED_SEASON, SEASON_NUMBER - 1,
    )
    await league.write(
        "INSERT INTO divisions (id, season_id, name, mention_role_id, tier, status) "
        "VALUES (?, ?, 'Am', 902, 2, 'FINISHED')",
        _FINISHED_AM, _FINISHED_SEASON,
    )
    await league.write(
        "INSERT INTO team_instances (id, division_id, name, full_name) "
        "VALUES (?, ?, 'ALP', 'Alpha Racing')",
        _FINISHED_ALPHA, _FINISHED_AM,
    )
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, 1, (SELECT id FROM driver_profiles WHERE discord_user_id = ?))",
        _FINISHED_ALPHA, MOCK_ID,
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT p.id, ?, ?, s.id, 1 FROM driver_profiles p "
        "JOIN team_seats s ON s.driver_profile_id = p.id WHERE p.discord_user_id = ?",
        _FINISHED_SEASON, _FINISHED_AM, MOCK_ID,
    )


@pytest.mark.parametrize(
    "unplaced",
    [
        pytest.param(_sacked_without_racing, id="sacked without racing"),
        pytest.param(
            _kept_from_a_finished_season,
            id="kept from a finished season",
        ),
    ],
)
@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_a_fake_driver_holding_no_confirmed_seat_now_is_removed(league, unplaced):
    """D15 refuses only a fake driver who has raced or holds a confirmed seat now. The season is
    in Placements under test mode, Mock Alpha a fake driver at McLaren in Am beside Charles, a
    real driver. Mock Alpha's placement is confirmed and then `/driver sack` sacks them, without
    their ever racing: the former-driver flag is clear and results holds no record of them; or
    Mock Alpha, unseated in the live season and at Not Signed Up, is kept from an earlier test
    season, now completed, in which they held a confirmed seat at Alpha Racing without signing up
    or racing, a seat that is that season's record and not one they hold now. Admin (77) runs
    `/test-mode roster remove` with Mock Alpha's mention and the queue runs it. Mock Alpha is removed,
    not refused: their profile is gone and Charles stays, and the bot's delete hook is
    handed Mock Alpha's profile. Holding no seat, Mock Alpha has no team, and nothing names one:
    one `TEST_DRIVER_REMOVED` audit entry by Admin, on no division, records the driver and the ID
    with team and division unset, each unset after; the reply reads "✅ Removed fake driver
    **Mock Alpha**."; and the log channel holds the one success line, naming Mock Alpha with
    their mention and no `user_id` line (#803), with no team line."""
    await unplaced(league)

    async def raced_nowhere(db, accounts):
        return set()

    league.bot.divisions_raced_read.subscribe(raced_nowhere)
    handed = _watch_deletions(league)
    profile_id = await _profile_id(league)
    interaction = _asks(league)

    await _ask(league, interaction)
    await run_queue(league.bot)

    assert await _drivers(league) == _BOTH[:1]
    assert handed == [[profile_id]]
    old = {"driver": "Mock Alpha", "user_id": MOCK_ID, "team": None, "division": None}
    assert [
        (row["change_type"], row["old_value"], row["new_value"], row["actor_id"],
         row["division_id"])
        for row in await audit_rows(league.db_path)
    ] == [(_AUDIT_TYPE, old, dict.fromkeys(old), ACTOR_ID, None)]
    assert last_said(interaction) == "✅ Removed fake driver **Mock Alpha**."
    assert _lines(league) == [
        f"{_NAMED} | /test-mode roster remove | Success\n"
        f"  driver: Mock Alpha (`<@{MOCK_ID}>`)"
    ]


async def _removed_meanwhile(league) -> None:
    await league.write(
        "DELETE FROM driver_season_assignments WHERE driver_profile_id = "
        "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
        MOCK_ID,
    )
    await league.write(
        "UPDATE team_seats SET driver_profile_id = NULL WHERE team_instance_id = ? "
        "AND seat_number = 2",
        MCLAREN,
    )
    await league.write("DELETE FROM driver_profiles WHERE discord_user_id = ?", MOCK_ID)


@pytest.mark.parametrize(
    "meanwhile, refusal",
    [
        pytest.param(_test_mode_off, _NOT_IN_TEST_MODE, id="test mode turned off"),
        pytest.param(_removed_meanwhile, _NOT_FOUND, id="the driver gone"),
        pytest.param(_seat_confirmed, _SEATED, id="the seat confirmed"),
        pytest.param(
            _signed_up_meanwhile, _SIGNED_UP, id="signed up meanwhile",
        ),
    ],
)
@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_it_is_judged_again_as_it_starts(league, meanwhile, refusal):
    """The season is in Placements under test mode, Mock Alpha a fake driver at McLaren in Am.
    Admin (77) runs `/test-mode roster remove` with Mock Alpha's mention and is acknowledged; before
    the queue runs it, test mode is switched off, Mock Alpha is deleted another way, Mock
    Alpha's seat is confirmed, or signup comes to keep a signup record of theirs. The change judges again as it starts and is refused:
    the bot's delete hook is not called, nothing is audited, Admin's reply becomes the refusal the command gives at the ask, word for
    word, the log channel takes that refusal as its only line, and the queue is not stopped."""
    handed = _watch_deletions(league)
    interaction = _asks(league)

    await _ask(league, interaction)
    assert said(interaction)[0].startswith("⏳ ")
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(interaction) == refusal
    assert handed == []
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [_refused(refusal)]
    assert await stopped_job(league.db_path) is None


async def _seated(league) -> None:
    """Mock Alpha stays in McLaren's second seat in Am."""


async def _unseated(league) -> None:
    """Mock Alpha gives up McLaren's second seat and their place in Am, keeping their profile."""
    await league.write(
        "DELETE FROM driver_season_assignments WHERE driver_profile_id = "
        "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
        MOCK_ID,
    )
    await league.write(
        "UPDATE team_seats SET driver_profile_id = NULL WHERE team_instance_id = ? "
        "AND seat_number = 2",
        MCLAREN,
    )


@pytest.mark.parametrize(
    "seat, drivers, reply",
    [
        pytest.param(
            _seated, _BOTH,
            "Nothing was removed: **Mock Alpha** is still seated in **Am**. "
            "Run `/test-mode roster remove` again.",
            id="a seated driver",
        ),
        pytest.param(
            _unseated,
            [_BOTH[0], {"discord_user_id": MOCK_ID, "is_test_driver": 1, "seat_number": None}],
            "Nothing was removed: **Mock Alpha** is still on the server. "
            "Run `/test-mode roster remove` again.",
            id="a driver holding no seat",
        ),
    ],
)
@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_a_fault_in_the_save_removes_nobody(league, seat, drivers, reply):
    """The season is in Placements under test mode, Mock Alpha a fake driver in McLaren's second
    seat in Am, or, in the second case, a fake driver holding no seat. Admin (77) runs
    `/test-mode roster remove` with Mock Alpha's mention, and the audit entry's write fails on the
    database as the queue runs the change. Nothing of the removal is saved, the deletion, its
    audit entry and its line being one save: Mock Alpha keeps their profile, name and any seat,
    nothing a module wrote through the bot's delete hook stands, no audit entry stands, the log
    channel holds no success line, and the error's text reaches nobody. The league's lane stops
    at the job. Once a league admin discards the stopped job, Admin's reply says "Nothing was
    removed: **Mock Alpha** is still seated in **Am**. Run `/test-mode roster remove` again.",
    or, for the driver holding no seat, "Nothing was removed: **Mock Alpha** is still on the
    server. Run `/test-mode roster remove` again.", naming no seat; and the lane is clear."""
    from tests.support.change_queue import discard_job
    from tests.support.settings_league import fault_in

    await seat(league)
    _watch_deletions(league)
    interaction = _asks(league)

    await _ask(league, interaction)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _drivers(league) == drivers
    assert await league.rows(
        "SELECT test_display_name FROM driver_profiles WHERE discord_user_id = ?", MOCK_ID
    ) == [{"test_display_name": "Mock Alpha"}]
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in _lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(interaction) == reply
    assert not any("database or disk is full" in text for text in said(interaction))
    assert await stopped_job(league.db_path) is None


@pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)
async def test_the_same_ask_while_the_first_waits_is_refused_as_a_repeat(league):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. The
    season is in Placements under test mode, Mock Alpha a fake driver in McLaren's second seat in
    Am beside Charles. Admin (77) runs `/test-mode roster remove` with Mock Alpha's mention and is
    acknowledged; before the queue runs it, they run it again, the same. The second is refused at
    once, seen by them alone, in the queue's words ("... has already been asked for and has not
    started yet, so it was not asked for again."), and the log channel takes that refusal as a
    line; only the one change is queued. The queue runs it: Mock Alpha is gone and Charles stays,
    with one audit entry, and the log channel holds the refusal and then the one success line."""
    from leaguebot.framework.utils.log_lines import reply_reason
    from tests.support.setup_rounds import repeated

    first, repeat = _asks(league), _asks(league)

    await _ask(league, first)
    await _ask(league, repeat)

    assert said(first)[0].startswith(acknowledged(_DOING))
    assert said(repeat) == [repeated(_DOING)]
    calls = repeat.response.send_message.await_args_list + repeat.followup.send.await_args_list
    assert calls and all(call.kwargs.get("ephemeral") is True for call in calls)
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert await _drivers(league) == _BOTH[:1]
    assert [row["change_type"] for row in await audit_rows(league.db_path)] == [_AUDIT_TYPE]
    refusal, success = _lines(league)
    assert refusal == (
        f"⛔ `/test-mode roster remove` refused for {_NAMED} — "
        f"{reply_reason(repeated(_DOING))}"
    )
    assert success.startswith(f"{_NAMED} | /test-mode roster remove | Success")


#: A second fake driver, kept and holding no seat, for the `user` field's suggestions.
_GHOST_ID = "9000000000000000002"


@pytest.mark.xfail(strict=True, reason="#593: roster remove's user field offers no suggestion")
@pytest.mark.parametrize("test_mode", [True, False], ids=["test mode on", "test mode off"])
async def test_the_user_field_offers_fake_drivers_by_name(league, test_mode):
    """The season is in Placements, Mock Alpha a fake driver at McLaren in Am beside Charles, a
    real driver, and Ghost a second fake driver, kept and holding no seat; test mode is on, or
    switched off. Admin (77) starts typing in the `user` field of `/test-mode roster remove`,
    nothing and "gH" alike. With test mode on it offers the fake drivers alone, by their test
    names in name order, picking one filling in its mention: Ghost and Mock Alpha for nothing
    typed, Ghost alone for "gH", and Charles, a real driver, never. With it off, the command still
    shown as every `/test-mode` command is, it offers no driver at all."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, 'NOT_SIGNED_UP', 1, 'Ghost')",
        _GHOST_ID,
    )
    if not test_mode:
        await _test_mode_off(league)
    [group] = [c for c in league.cog.get_app_commands() if c.name == "test-mode"]
    command = group.get_command("roster").get_command("remove")
    assert command.get_parameter("user").autocomplete

    offered_for = {}
    for typed in ("", "gH"):
        asked = _asks(league)
        asked.response.is_done = MagicMock(return_value=False)
        asked.response.autocomplete = AsyncMock()
        await command._invoke_autocomplete(asked, "user", SimpleNamespace(user=typed))
        [offered] = asked.response.autocomplete.await_args.args
        offered_for[typed] = [(choice.name, choice.value) for choice in offered]

    if not test_mode:
        assert offered_for == {"": [], "gH": []}
        return
    assert offered_for == {
        "": [("Ghost", f"<@{_GHOST_ID}>"), ("Mock Alpha", f"<@{MOCK_ID}>")],
        "gH": [("Ghost", f"<@{_GHOST_ID}>")],
    }
