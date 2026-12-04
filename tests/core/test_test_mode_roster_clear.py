"""`/test-mode roster clear` on the change queue (#283).

The command is a change on the league's lane: the division carried with it, the queue's
acknowledgement its first reply, and one save deleting every fake driver seated in the division,
keeping their history, and writing a `TEST_DRIVER_REMOVED` audit entry for each, as `/test-mode
roster add-bulk` writes one `TEST_DRIVER_ADDED` for each, stamped with the queue's clock, then the
reply and the line in the words the command used before the queue. A real driver is never
deleted: test mode writes a league's real tables, and run against a live season the command
would delete real drivers, so test mode and the division are judged at
the ask and again as the change starts. A division holding no fake driver is an ordinary answer,
not a failure: it is said, and recorded as nothing changed, with no audit entry. A test roster is
not a league's setting, so a fault in the save stops the league's lane, as any change's does,
with nothing saved; once a league admin discards the stopped job, the reply says nothing was
removed and to run the command again.

These run on `season_league`'s league: season 3 in Placements, test mode on, McLaren (full name
"McLaren F1 Team") in Am holding Charles, a real driver, in its first seat and the fake drivers
Mock Alpha and Mock Beta in its second and third, and Ferrari in Pro the fake driver Mock Gamma in
its third, beside Lewis and Max.
"""
from __future__ import annotations

import pytest

# Imported as a module: pytest tries to collect a bare `TestModeCog` name as a test class.
from leaguebot.core.cogs import test_mode_cog
from tests.support.change_queue import change_rows, member, run_queue, step_rows, stopped_job
from tests.support.season_league import (
    AM, CHARLES, FERRARI, LEWIS, MAX, MCLAREN, PRO, SEASON_ID, SEASON_NUMBER, season_league,
)
from tests.support.settings_league import audit_rows, last_said, said, unruled
from tests.support.settings_league import interaction as member_asks
from tests.support.setup_rounds import acknowledged
from tests.support.undecorate import undecorate


ACTOR_ID = 77
_NAMED = f"Admin (`<@{ACTOR_ID}>`)"

ALPHA, BETA, GAMMA = "9000000000000000001", "9000000000000000002", "9000000000000000003"

#: Each fake driver's id, name, team, seat and division.
_FAKES = [
    (ALPHA, "Mock Alpha", MCLAREN, 2, AM),
    (BETA, "Mock Beta", MCLAREN, 3, AM),
    (GAMMA, "Mock Gamma", FERRARI, 3, PRO),
]

#: An earlier test season, now completed, its Am division and its Alpha Racing team.
_FINISHED_SEASON, _FINISHED_AM, _FINISHED_ALPHA = 91, 92, 93

_AUDIT_TYPE = "TEST_DRIVER_REMOVED"
_DOING = "Clearing the fake drivers from **Am**"
_NOT_IN_TEST_MODE = "⛔ This command is only available when test mode is enabled."
_NO_DIVISION = "⛔ Division 'Gold' not found in the active season."


def _raced(names: str) -> str:
    """The refusal of a clear of Am holding the fake drivers *names* who have raced."""
    return (
        f"⛔ **Am** holds fake drivers who have raced: {names}. A fake driver who has raced is "
        "never removed."
    )


def _flagged(names: str) -> str:
    """The refusal of a clear of Am holding the fake drivers *names* who carry the former-driver
    flag, with no record of racing."""
    return (
        f"⛔ **Am** holds fake drivers who carry the former-driver flag: {names}. A fake driver "
        "who carries it is never removed."
    )


def _seated(names: str) -> str:
    """The refusal of a clear of Am holding the fake drivers *names* kept only by a confirmed
    seat."""
    return f"⛔ **Am** holds fake drivers in a confirmed seat: {names}. Run `/driver sack` first."


#: Why a refusal grouping the kept fake drivers by reason fails until #738 is built.
_ONE_SENTENCE_FOR_EVERY_REASON = (
    "#738: a clear's kept fake drivers are named in one sentence, whether raced, flagged or seated"
)


def _signed_up_kept(names: str) -> str:
    """The refusal of a clear of Am holding the fake drivers *names* who have signed up."""
    return (
        f"⛔ **Am** holds fake drivers who have signed up: {names}. A fake driver who has signed "
        "up is never removed."
    )


async def _seat_fake(league, user_id, name, team, seat, division) -> None:
    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, 'ASSIGNED', 1, ?)",
        user_id, name,
    )
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, ?, (SELECT id FROM driver_profiles WHERE discord_user_id = ?))",
        team, seat, user_id,
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT p.id, ?, ?, s.id, 0 FROM driver_profiles p "
        "JOIN team_seats s ON s.driver_profile_id = p.id WHERE p.discord_user_id = ?",
        SEASON_ID, division, user_id,
    )


@pytest.fixture
async def league(tmp_path):
    """`season_league`'s season in Placements under test mode, Mock Alpha and Mock Beta fake
    drivers at McLaren in Am beside Charles, Mock Gamma at Ferrari in Pro beside Lewis and Max;
    `cog` is the test-mode cog on its bot."""
    built = await season_league(tmp_path, test_mode=True)
    for fake in _FAKES:
        await _seat_fake(built, *fake)
    cog = test_mode_cog.TestModeCog.__new__(test_mode_cog.TestModeCog)
    cog.bot = built.bot
    built.cog = cog
    return built


def _asks(league):
    """Admin's (77) interaction for `/test-mode roster clear`, recording every word they are
    told."""
    return member_asks(
        league.bot, "test-mode roster clear", user=member(ACTOR_ID, "Admin", "Admin#0001")
    )


async def _ask(league, interaction, division: str = "Am") -> None:
    """Admin clears *division*, and nothing more: the queue is not run."""
    await undecorate(test_mode_cog.TestModeCog.roster_clear)(league.cog, interaction, division)


async def _drivers(league) -> list[str]:
    """The id of every driver profile still standing, real and fake, in id order."""
    rows = await league.rows("SELECT discord_user_id FROM driver_profiles ORDER BY id")
    return [row["discord_user_id"] for row in rows]


#: Every driver the league holds before the clear.
_EVERYONE = [str(LEWIS), str(MAX), str(CHARLES), ALPHA, BETA, GAMMA]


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


async def _profile_ids(league, *user_ids: str) -> list[int]:
    """The profile ids of *user_ids*, in id order."""
    rows = await league.rows(
        "SELECT id FROM driver_profiles WHERE discord_user_id IN "
        f"({','.join('?' for _ in user_ids)}) ORDER BY id",
        *user_ids,
    )
    return [row["id"] for row in rows]


async def _names(league) -> list[str | None]:
    """Every fake driver's name, in id order."""
    rows = await league.rows(
        "SELECT test_display_name FROM driver_profiles WHERE is_test_driver = 1 ORDER BY id"
    )
    return [row["test_display_name"] for row in rows]


def _lines(league) -> list[str]:
    """Every line the log channel took, without the rule drawn beneath each."""
    return [unruled(str(line)) for line in league.bot.log_channel.sent]


def _refused(refusal: str) -> str:
    return f"⛔ `/test-mode roster clear` refused for {_NAMED} — {refusal[2:]}"


async def _alpha_confirmed_in_a_finished_season(league) -> None:
    """Mock Alpha, kept from an earlier test season, now completed, held a confirmed seat at
    Alpha Racing in that season's own Am, placed there without signing up and never racing: a
    seat that is that season's record and not one they hold now."""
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
        _FINISHED_ALPHA, ALPHA,
    )
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) SELECT p.id, ?, ?, s.id, 1 FROM driver_profiles p "
        "JOIN team_seats s ON s.driver_profile_id = p.id "
        "WHERE p.discord_user_id = ? AND s.team_instance_id = ?",
        _FINISHED_SEASON, _FINISHED_AM, ALPHA, _FINISHED_ALPHA,
    )


@pytest.mark.parametrize(
    "meanwhile",
    [
        pytest.param(None, id="no earlier season"),
        pytest.param(
            _alpha_confirmed_in_a_finished_season,
            id="a confirmed seat in a finished season",
        ),
    ],
)
async def test_a_clear_and_its_audit_entries_and_line_are_one_save(league, meanwhile):
    """The core specification's test roster, changed by hand under test mode, and its record of
    what changed. The season is in Placements under test mode, Mock Alpha and Mock Beta
    fake drivers at McLaren in Am beside Charles, a real driver, and Mock Gamma a fake driver at
    Ferrari in Pro; their Am seats are not confirmed, and neither has signed up or raced. Where
    Mock Alpha is kept from an earlier test season, now completed, they held a confirmed seat
    there, which is that season's record and not a seat they hold now, so the clear is not
    refused for it. Admin (77) runs `/test-mode roster clear` of Am. They are answered at once
    with the queue's acknowledgement, "Clearing the fake drivers from **Am**", naming its first
    job, and nothing is written until the queue runs the change, of kind `core.test_roster_clear`.
    Once it has, Mock Alpha and Mock Beta are gone, and Charles, Lewis, Max and Mock Gamma, in
    another division, stand; one `TEST_DRIVER_REMOVED` audit entry for each driver removed, in
    the order they were added, by Admin, on Am, stamped with the queue's clock, records the
    driver, id, team's full name and division, each unset after, and no nationality, a fake
    driver's being its signup's alone; the bot's own
    delete hook, which each module signs up to so that it deletes its own rows of the drivers, is
    called once, with Mock Alpha's and Mock Beta's profiles; the acknowledgement reads today's
    reply, "Removed **2** fake driver(s) from **Am**."; and the
    log channel holds today's success line once, naming Am and the two removed."""
    if meanwhile is not None:
        await meanwhile(league)
    handed = _watch_deletions(league)
    removed = await _profile_ids(league, ALPHA, BETA)
    interaction = _asks(league)

    await _ask(league, interaction)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(interaction)[0] == f"{acknowledged(_DOING)} It begins with job #{first_job}."
    assert [row["kind"] for row in await change_rows(league.db_path)] == ["core.test_roster_clear"]
    assert await _drivers(league) == _EVERYONE
    assert await audit_rows(league.db_path) == []
    assert handed == []
    await run_queue(league.bot)

    assert await _drivers(league) == [str(LEWIS), str(MAX), str(CHARLES), GAMMA]
    assert handed == [removed]
    entries = [
        {"driver": "Mock Alpha", "user_id": ALPHA, "team": "McLaren F1 Team", "division": "Am"},
        {"driver": "Mock Beta", "user_id": BETA, "team": "McLaren F1 Team", "division": "Am"},
    ]
    assert [
        (row["change_type"], row["old_value"], row["new_value"],
         row["actor_id"], row["division_id"], row["timestamp"])
        for row in await audit_rows(league.db_path)
    ] == [
        (_AUDIT_TYPE, old, dict.fromkeys(old), ACTOR_ID, AM, league.clock.now.isoformat())
        for old in entries
    ]
    assert last_said(interaction) == "✅ Removed **2** fake driver(s) from **Am**."
    assert _lines(league) == [
        f"{_NAMED} | /test-mode roster clear | Success\n"
        "  division: Am\n"
        "  removed_drivers: 2"
    ]


async def test_a_division_with_no_fake_driver_changes_nothing(league):
    """An ordinary answer rather than a failure: a maintainer who cleared it a minute ago is not
    shown an error for doing it twice. The season is in Placements under test mode, Am holding
    Charles, a real driver, and no fake driver, Mock Gamma a fake driver in Pro. Admin (77) runs
    `/test-mode roster clear` of Am, and the queue runs whatever it was asked. Admin is told "No
    fake drivers found in **Am**."; every driver stands, Charles and Mock Gamma among them;
    nothing is audited; the log channel takes one line naming Admin and the command and saying
    nothing changed, as a line saying the roster was cleared would misdescribe the database; and
    the queue is not stopped."""
    for fake in (ALPHA, BETA):
        await league.write(
            "DELETE FROM driver_season_assignments WHERE driver_profile_id = "
            "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
            fake,
        )
        await league.write(
            "UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id = "
            "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
            fake,
        )
        await league.write("DELETE FROM driver_profiles WHERE discord_user_id = ?", fake)
    interaction = _asks(league)

    await _ask(league, interaction)
    await run_queue(league.bot)

    assert last_said(interaction) == "ℹ️ No fake drivers found in **Am**."
    assert await _drivers(league) == [str(LEWIS), str(MAX), str(CHARLES), GAMMA]
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [
        f"{_NAMED} | /test-mode roster clear | Nothing changed\n"
        "  division: Am\n"
        "  reason: no fake drivers to remove"
    ]
    assert await stopped_job(league.db_path) is None


async def _test_mode_off(league) -> None:
    await league.set_test_mode(False)


async def _alpha_confirmed(league) -> None:
    """Mock Alpha's McLaren seat in Am is confirmed: the placement committed."""
    await league.write(
        "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = "
        "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
        ALPHA,
    )


async def _alpha_flagged(league) -> None:
    """Mock Alpha carries the former-driver flag, as a driver sacked after racing does."""
    await league.write(
        "UPDATE driver_profiles SET former_driver = 1 WHERE discord_user_id = ?", ALPHA
    )


async def _alpha_flagged_and_beta_raced(league) -> None:
    """Mock Alpha carries the former-driver flag, and results holds a record of Mock Beta in Am:
    the modules, asked which divisions an account raced in, name Am for Mock Beta's ID and none
    for any other."""
    await _alpha_flagged(league)

    async def raced_in(db, accounts):
        return {AM} if BETA in accounts else set()

    league.bot.divisions_raced_read.subscribe(raced_in)


async def _alpha_flagged_and_beta_confirmed(league) -> None:
    """Mock Alpha carries the former-driver flag, and Mock Beta's McLaren seat in Am is confirmed;
    neither has a record of racing."""
    await _alpha_flagged(league)
    await league.write(
        "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = "
        "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
        BETA,
    )


async def _alpha_raced_and_both_confirmed(league) -> None:
    """Results holds a record of Mock Alpha in Am, and Mock Alpha's and Mock Beta's McLaren seats
    in Am are both confirmed; Mock Beta has no record of racing."""
    await _alpha_confirmed(league)
    await league.write(
        "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = "
        "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
        BETA,
    )

    async def raced_in(db, accounts):
        return {AM} if ALPHA in accounts else set()

    league.bot.divisions_raced_read.subscribe(raced_in)


async def _signup_kept(league, user_id: str, *, approved: bool) -> None:
    """Signup keeps a signup record under *user_id*, approved or not."""
    await league.write(
        "INSERT INTO signup_records (season_id, discord_user_id, created_at, approved) "
        "VALUES (?, ?, '2026-01-01T00:00:00', ?)",
        SEASON_ID, user_id, int(approved),
    )


async def _alpha_signed_up(league) -> None:
    """Mock Alpha once signed up and was rejected: signup keeps the record. Their McLaren seat in
    Am is not confirmed, and neither has raced."""
    await _signup_kept(league, ALPHA, approved=False)


async def _alpha_signed_up_and_both_confirmed(league) -> None:
    """Mock Alpha's signup was approved and their McLaren seat in Am confirmed; Mock Beta never
    signed up, and their McLaren seat in Am is confirmed too."""
    await _alpha_confirmed(league)
    await _signup_kept(league, ALPHA, approved=True)
    await league.write(
        "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = "
        "(SELECT id FROM driver_profiles WHERE discord_user_id = ?)",
        BETA,
    )


@pytest.mark.parametrize(
    "meanwhile, division, refusal",
    [
        pytest.param(_test_mode_off, "Am", _NOT_IN_TEST_MODE, id="test mode off"),
        pytest.param(None, "Gold", _NO_DIVISION, id="a division the season does not hold"),
        pytest.param(
            _alpha_confirmed, "Am", _seated("**Mock Alpha**"), id="a confirmed seat",
            marks=pytest.mark.xfail(strict=True, reason=_ONE_SENTENCE_FOR_EVERY_REASON),
        ),
        pytest.param(
            _alpha_flagged_and_beta_raced, "Am",
            f"{_raced('**Mock Beta**')} {_flagged('**Mock Alpha**')[2:]}",
            id="one who raced and one flagged",
            marks=pytest.mark.xfail(strict=True, reason=_ONE_SENTENCE_FOR_EVERY_REASON),
        ),
        pytest.param(
            _alpha_flagged_and_beta_confirmed, "Am",
            f"{_flagged('**Mock Alpha**')} {_seated('**Mock Beta**')[2:]}",
            id="one flagged and one in a confirmed seat",
            marks=pytest.mark.xfail(strict=True, reason=_ONE_SENTENCE_FOR_EVERY_REASON),
        ),
        pytest.param(
            _alpha_raced_and_both_confirmed, "Am",
            f"{_raced('**Mock Alpha**')} {_seated('**Mock Beta**')[2:]}",
            id="one who raced in a confirmed seat and one in a confirmed seat",
            marks=pytest.mark.xfail(strict=True, reason=_ONE_SENTENCE_FOR_EVERY_REASON),
        ),
        pytest.param(
            _alpha_signed_up, "Am", _signed_up_kept("**Mock Alpha**"), id="one who signed up",
        ),
        pytest.param(
            _alpha_signed_up_and_both_confirmed, "Am",
            f"{_signed_up_kept('**Mock Alpha**')} {_seated('**Mock Beta**')[2:]}",
            id="one who signed up and one confirmed who never did",
            marks=pytest.mark.xfail(strict=True, reason=_ONE_SENTENCE_FOR_EVERY_REASON),
        ),
    ],
)
async def test_it_is_refused_at_the_ask(league, meanwhile, division, refusal):
    """Run against a live season this would delete real drivers. The season is in Placements
    under test mode, Mock Alpha and Mock Beta fake drivers at McLaren in Am; then test mode is
    switched off; or Mock Alpha's seat is confirmed; or Mock Alpha carries the former-driver flag
    and results holds a record of Mock Beta racing in Am, or Mock Beta's seat is confirmed; or
    results holds a record of Mock Alpha racing in Am and both seats are confirmed; or none of
    these. Admin (77) runs `/test-mode roster clear` of Am, or of Gold, which the season
    does not hold. They are refused at once, seen by them alone: in the words the command has
    always used; or, for Am holding a fake driver who is kept, the whole division refused, naming
    every such driver and no other, each once, grouped by the reason that keeps them, one
    sentence for each reason that holds, in the order raced, flag, seat, whatever order the
    drivers were created in, a driver kept for several reasons named in the first of them alone,
    so that Mock Alpha, raced and seated, is named among those who have raced and Mock Beta alone
    in the seat's sentence: "**Am** holds fake drivers who have raced: **Mock Beta**. A fake
    driver who has raced is never removed."; "**Am** holds fake drivers who carry the
    former-driver flag: **Mock Alpha**. A fake driver who carries it is never removed."; and
    "**Am** holds fake drivers in a confirmed seat: **Mock Alpha**. Run `/driver sack` first.",
    `/driver sack` named only for a seat. Where Mock Alpha holds a signup record, approved or
    rejected, the reply names them first, and once, in a sentence of its own: "**Am** holds fake
    drivers who have signed up: **Mock Alpha**. A fake driver who has signed up is never
    removed."; where Mock Beta, who never signed up, holds a confirmed seat beside Mock Alpha's,
    the same line goes on to name Mock Beta alone in the seat's sentence. Only the first
    sentence carries ⛔. Nothing is queued, every driver stands, Mock Beta included
    where only Mock Alpha is named, the bot's delete hook is not called, nothing is audited, and
    the log channel takes the refusal line."""
    if meanwhile is not None:
        await meanwhile(league)
    handed = _watch_deletions(league)
    interaction = _asks(league)

    await _ask(league, interaction, division)

    assert said(interaction) == [refusal]
    [reply] = interaction.response.send_message.await_args_list
    assert reply.kwargs.get("ephemeral") is True
    assert await change_rows(league.db_path) == []
    assert await _drivers(league) == _EVERYONE
    assert handed == []
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [_refused(refusal)]


@pytest.mark.parametrize(
    "meanwhile, refusal",
    [
        pytest.param(_test_mode_off, _NOT_IN_TEST_MODE, id="test mode turned off"),
        pytest.param(
            _alpha_confirmed, _seated("**Mock Alpha**"), id="a seat confirmed",
            marks=pytest.mark.xfail(strict=True, reason=_ONE_SENTENCE_FOR_EVERY_REASON),
        ),
    ],
)
async def test_it_is_judged_again_as_it_starts(league, meanwhile, refusal):
    """The season is in Placements under test mode, Mock Alpha and Mock Beta fake drivers at
    McLaren in Am. Admin (77) runs `/test-mode roster clear` of Am and is acknowledged; before
    the queue runs it, test mode is switched off, or Mock Alpha's seat is confirmed. The change judges again as it starts and is refused: every driver stands, the
    bot's delete hook is not called, nothing is audited, Admin's reply becomes the refusal the command gives at the ask, word for word,
    the log channel takes that refusal as its only line, and the queue is not stopped."""
    handed = _watch_deletions(league)
    interaction = _asks(league)

    await _ask(league, interaction)
    assert said(interaction)[0].startswith("⏳ ")
    await meanwhile(league)
    await run_queue(league.bot)

    assert last_said(interaction) == refusal
    assert await _drivers(league) == _EVERYONE
    assert handed == []
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [_refused(refusal)]
    assert await stopped_job(league.db_path) is None


async def test_a_fault_in_the_save_removes_nobody(league):
    """The season is in Placements under test mode, Mock Alpha and Mock Beta fake drivers at
    McLaren in Am. Admin (77) runs `/test-mode roster clear` of Am, and the audit entries' write
    fails on the database as the queue runs the change. Nothing of the clear is saved, the
    deletions, their audit entries and the line being one save: every driver stands under their
    own name, nothing a module wrote through the bot's delete hook standing, no audit entry
    stands, the log channel holds no success line, and the error's text reaches nobody.
    The league's lane stops at the job. Once a league admin discards the stopped job, Admin's
    reply says "Nothing was removed: the fake drivers in **Am** are still seated. Run
    `/test-mode roster clear` again."; and the lane is clear."""
    from tests.support.change_queue import discard_job
    from tests.support.settings_league import fault_in

    _watch_deletions(league)
    interaction = _asks(league)

    await _ask(league, interaction)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _drivers(league) == _EVERYONE
    assert await _names(league) == ["Mock Alpha", "Mock Beta", "Mock Gamma"]
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in _lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(interaction) == (
        "Nothing was removed: the fake drivers in **Am** are still seated. "
        "Run `/test-mode roster clear` again."
    )
    assert not any("database or disk is full" in text for text in said(interaction))
    assert await stopped_job(league.db_path) is None


async def test_the_same_ask_while_the_first_waits_is_refused_as_a_repeat(league):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. The
    season is in Placements under test mode, Mock Alpha and Mock Beta fake drivers at McLaren in
    Am beside Charles, Mock Gamma at Ferrari in Pro. Admin (77) runs `/test-mode roster clear` of
    Am and is acknowledged; before the queue runs it, they run it again, the same. The second is
    refused at once, seen by them alone, in the queue's words ("... has already been asked for
    and has not started yet, so it was not asked for again."), and the log channel takes that
    refusal as a line; only the one change is queued. The queue runs it: Mock Alpha and Mock Beta
    are gone and everyone else stays, with one audit entry for each of the two, and the log
    channel holds the refusal and then the one success line."""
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

    assert await _drivers(league) == [str(LEWIS), str(MAX), str(CHARLES), GAMMA]
    assert [row["change_type"] for row in await audit_rows(league.db_path)] == [_AUDIT_TYPE] * 2
    refusal, success = _lines(league)
    assert refusal == (
        f"⛔ `/test-mode roster clear` refused for {_NAMED} — "
        f"{reply_reason(repeated(_DOING))}"
    )
    assert success.startswith(f"{_NAMED} | /test-mode roster clear | Success")
