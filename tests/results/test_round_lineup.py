"""Every results paste is judged by the seats held as its round started (#947).

A round keeps the lineup it started with, and a first submission, a resubmission and an amendment
are all judged by it: whoever held a confirmed seat in the division then may be entered, a full-time
driver under the team they held and a reserve under any team but Reserve, whatever has become of
them since; nobody else may. A round moved ahead after it started has its lineup taken again as its
new start comes, by a job of its own (`results.submission.lineup`), the drivers of a session already
entered keeping their place under the team they held.

Nothing of the seats or of the validation is stubbed here: the seats change through core's own
placement writers and each paste goes through the results cog and the queue.

The league is `test_submission_open_change`'s, results on, with more of Pro seated. At its round 3's
start Liam (101) and Marco (102) hold confirmed seats at Echo ("Echo Racing"), and Noah (111)
one at Reserve; Gianni (112) is placed at IND ("India Motorsport"), not yet confirmed; and
Olivier (113) is approved and holds no seat. Admin 77 is a league manager.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import pytest

from leaguebot.framework.db.database import get_connection
from tests.results.test_submission_open_change import (
    ROUND_3,
    _ask,
    _catch_up,
    _fire_job,
    _league,
    _lineup,
    _start_passed,
)
from tests.support.change_queue import (
    MANAGER_ROLE_ID,
    acknowledgement,
    change_rows,
    discard_job,
    member_interaction,
    retry_job,
    run_queue,
    stopped_job,
    typed_message,
)
from tests.support.review_league import block_queue
from tests.support.season_league import (
    ADMIN_ID,
    ECHO,
    LIAM,
    MARCO,
    PRO,
    SEASON_ID,
    SeasonLeague,
    accept_session,
    amend_round,
    profile_id,
    round_id,
)

LINEUP_KIND = "results.submission.lineup"
IND, RESERVE = 33, 34
NOAH, GIANNI, OLIVIER = 111, 112, 113
#: Marco's account after he changes it.
MARCO_NOW = 202

#: Why a round waiting for an earlier one still fails here.
NOT_WAITING = "#1043: a round with every session in, waiting, is given a new lineup"

#: The lineup round 3 starts with.
FIRST_LINEUP = {LIAM: "Echo", MARCO: "Echo", NOAH: "Reserve"}

Change = Callable[[SeasonLeague], Awaitable[None]]


# ---------------------------------------------------------------------------
# The league and its seats
# ---------------------------------------------------------------------------


async def _round_3_to_start(tmp_path: Any, **options: Any) -> SeasonLeague:
    """The league of the module docstring, round 3 still to run."""
    league = await _league(tmp_path, **options)
    league.roles_held[ADMIN_ID] = {MANAGER_ROLE_ID}
    async with get_connection(league.db_path) as db:
        # A team's role is read through the server's list of teams, which holds Reserve already.
        await db.executemany(
            "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) VALUES (?, ?, 3, 0)",
            [("Echo", "Echo Racing"), ("IND", "India Motorsport")],
        )
        for team, name, full_name, role, reserve in (
            (IND, "IND", "India Motorsport", 813, 0), (RESERVE, "Reserve", "Reserve", 814, 1),
        ):
            await db.execute(
                "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, ?, ?, ?, 3, ?)", (team, PRO, name, full_name, reserve),
            )
            await db.execute(
                "INSERT INTO team_role_configs (team_name, role_id, updated_at) "
                "VALUES (?, ?, '2031-03-04T05:06:07+00:00')", (name, role),
            )
            for seat in (1, 2, 3):
                await db.execute(
                    "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)",
                    (team, seat),
                )
        for user in (NOAH, GIANNI, OLIVIER):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'UNASSIGNED')", (profile_id(user), str(user)),
            )
        await db.commit()
    await _seated(NOAH, "Reserve")(league)
    await _placed(GIANNI, "IND")(league)
    return league


async def _started(tmp_path: Any, monkeypatch: Any) -> SeasonLeague:
    """The league, round 3 started a minute ago by its job, its submission channel open; round 2
    is final, so that round 3 has no earlier round to wait for [RES-SUB-048]."""
    league = await _round_3_to_start(tmp_path)
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", round_id(PRO, 2))
    await _start_passed(league, minutes=1)
    await _fire_job(league, monkeypatch)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None
    [submission] = league.created
    league.channel(submission).posted = []
    league.submission = submission
    return league


def _placed(user: int, team: str) -> Change:
    """*user* placed at *team* in Pro, the placement not yet confirmed."""
    async def change(league: SeasonLeague) -> None:
        async with get_connection(league.db_path) as db:
            await league.bot.placement_service.assign_on(
                db, driver_profile_id=profile_id(user), division_id=PRO, team_name=team,
                season_id=SEASON_ID,
            )
            await db.commit()
    return change


def _confirmed(user: int) -> Change:
    async def change(league: SeasonLeague) -> None:
        await league.write(
            "UPDATE driver_season_assignments SET committed = 1 WHERE driver_profile_id = ?",
            profile_id(user),
        )
    return change


def _seated(user: int, team: str) -> Change:
    """*user* given a confirmed seat at *team* in Pro."""
    async def change(league: SeasonLeague) -> None:
        await _placed(user, team)(league)
        await _confirmed(user)(league)
    return change


def _sacked(user: int) -> Change:
    async def change(league: SeasonLeague) -> None:
        async with get_connection(league.db_path) as db:
            await league.bot.placement_service.sack_seats_on(
                db, driver_profile_id=profile_id(user), season_id=SEASON_ID,
            )
            await db.commit()
    return change


def _released(user: int) -> Change:
    async def change(league: SeasonLeague) -> None:
        async with get_connection(league.db_path) as db:
            await league.bot.placement_service.unassign_on(
                db, driver_profile_id=profile_id(user), division_id=PRO, season_id=SEASON_ID,
            )
            await db.commit()
    return change


def _moved(user: int, team: str) -> Change:
    async def change(league: SeasonLeague) -> None:
        async with get_connection(league.db_path) as db:
            await league.bot.placement_service.move_seat_on(
                db, driver_profile_id=profile_id(user), season_id=SEASON_ID, from_division_id=PRO,
                to_division_id=PRO, team_name=team,
            )
            await db.commit()
    return change


async def _echo_loses_its_role(league: SeasonLeague) -> None:
    await league.write("DELETE FROM team_role_configs WHERE team_name = 'Echo'")


async def _lineup_changes(league: SeasonLeague) -> list[dict[str, Any]]:
    """Every taking again of a lineup asked of the queue."""
    return [row for row in await change_rows(league.db_path) if row["kind"] == LINEUP_KIND]


# ---------------------------------------------------------------------------
# The pastes
# ---------------------------------------------------------------------------


def _qualifying(*entries: tuple[int, str]) -> str:
    """A qualifying of *entries*, each a driver and the team typed, in finishing order."""
    return "\n".join(
        f"{n}, <@{user}>, {team}, Soft, 1:19.{n}00, " + ("N/A" if n == 1 else f"+0.{n}00")
        for n, (user, team) in enumerate(entries, start=1)
    )


def _race(*entries: tuple[int, str]) -> str:
    """A race of *entries*, each a driver and the team typed, in finishing order."""
    return "\n".join(
        f"{n}, <@{user}>, {team}, " + ("1:30:00.000" if n == 1 else f"+{n}.000")
        + f", 1:2{n}.000, N/A"
        for n, (user, team) in enumerate(entries, start=1)
    )


async def _type(league: SeasonLeague, channel_id: int, content: str) -> None:
    """Admin 77 types *content* in *channel_id*, the results cog hears it, and the queue is run."""
    from leaguebot.results.cogs.results_cog import ResultsCog

    message = typed_message(
        league.channel(channel_id), league._member(ADMIN_ID), content, created_at=league.clock.now,
    )
    await ResultsCog(league.bot).on_message(message)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None


async def _entered(league: SeasonLeague, session: str) -> dict[int, int]:
    """Each driver round 3's *session* records, with the team they are entered for."""
    table = "race_session_results" if session.endswith("RACE") else "qualifying_session_results"
    return {
        row["driver_user_id"]: row["team_instance_id"]
        for row in await league.rows(
            f"SELECT x.driver_user_id, x.team_instance_id FROM {table} x "
            "JOIN session_results sr ON sr.id = x.session_result_id "
            "WHERE sr.round_id = ? AND sr.status = 'ACTIVE' AND sr.session_type = ?",
            ROUND_3, session,
        )
    }


async def _both_sessions_in(league: SeasonLeague, *raced: int) -> None:
    """Round 3's qualifying and race entered with *raced*, all at Echo. The last paste opens its
    penalty review, unless an earlier round is unfinished: round 3 then waits for it."""
    entries = [(user, "Echo") for user in raced]
    await _type(league, league.submission, _qualifying(*entries))
    await _type(league, league.submission, _race(*entries))
    assert await _entered(league, "FEATURE_RACE") == dict.fromkeys(raced, ECHO)


async def _resubmitting(league: SeasonLeague) -> None:
    """Admin 77 presses Resubmit Initial Results on round 3's review prompt."""
    [button] = [
        item
        for message in league.channel(league.submission).messages.values()
        if message.view is not None
        for item in message.view.children
        if getattr(item, "custom_id", None) == "pw_resubmit"
    ]
    press = member_interaction(league.bot, user=league._member(ADMIN_ID))
    press.channel_id = league.submission
    press.guild = league.guild
    await button.callback(press)
    await run_queue(league.bot)
    assert await league.rows(
        "SELECT 1 FROM round_submission_channels WHERE round_id = ? AND resubmitting = 1", ROUND_3
    )


async def _amending(league: SeasonLeague) -> int:
    """Round 3 is final, and `/results rounds amend` of its race opened by admin 77. Gives the
    amendment's channel."""
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", ROUND_3)
    await league.write("UPDATE round_submission_channels SET closed = 1, in_penalty_review = 0")
    asking = member_interaction(league.bot, user=league._member(ADMIN_ID))
    asking.guild = league.guild
    await league.bot.change_queue.ask(
        "results.amend.open",
        {"round_id": ROUND_3, "division_id": PRO, "session_types": ["FEATURE_RACE"]},
        interaction=asking, what="/results rounds amend Pro 3",
    )
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None
    amendment = league.created[-1]
    assert amendment != league.submission
    league.channel(amendment).posted = []
    return amendment


def _logged(league: SeasonLeague) -> str:
    """The log channel's text, its mentions read without the backticks it posts them in."""
    return league.log().replace("`<@", "<@").replace(">`", ">")


def _not_seated(user: int) -> str:
    return f"driver <@{user}> held no confirmed seat in this division when the round started."


MOVED_UNDER_THE_NEW_TEAM = (
    f"driver <@{MARCO}> submitted as IND but held a seat in **Echo Racing** when the round "
    "started."
)
TEAM_WITH_NO_ROLE = (
    f"driver <@{MARCO}> held a seat in **Echo Racing** when the round started, but that team "
    "has no role, so it cannot be entered."
)


# ---------------------------------------------------------------------------
# A first submission
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("since", "driver", "typed", "team"), [
    pytest.param(_sacked(MARCO), MARCO, "Echo", ECHO, id="sacked"),
    pytest.param(_released(MARCO), MARCO, "Echo", ECHO, id="released"),
    pytest.param(_moved(MARCO, "IND"), MARCO, "Echo", ECHO, id="moved, under the old team"),
    pytest.param(_sacked(NOAH), NOAH, "IND", IND, id="a reserve sacked, under any team"),
])
async def test_a_first_submission_accepts_a_driver_seated_as_the_round_started(
    tmp_path, monkeypatch, since: Change, driver: int, typed: str, team: int,
):
    """Round 3 starts with Marco at Echo and Noah at Reserve. Before its first paste Marco is sacked,
    released, or moved to IND, or Noah is sacked. The qualifying pasted names that driver, Marco under
    Echo or Noah under IND: it is accepted and recorded so."""
    league = await _started(tmp_path, monkeypatch)
    await since(league)

    await _type(league, league.submission, _qualifying((driver, typed)))

    assert await _entered(league, "FEATURE_QUALIFYING") == {driver: team}


@pytest.mark.parametrize(("since", "driver", "typed", "refusal"), [
    pytest.param(_moved(MARCO, "IND"), MARCO, "IND", MOVED_UNDER_THE_NEW_TEAM,
                 id="moved, under the new team"),
    pytest.param(_seated(OLIVIER, "IND"), OLIVIER, "IND", _not_seated(OLIVIER), id="seated since"),
    pytest.param(_confirmed(GIANNI), GIANNI, "IND", _not_seated(GIANNI), id="confirmed since"),
    pytest.param(_echo_loses_its_role, MARCO, "Echo", TEAM_WITH_NO_ROLE,
                 id="a team with no role"),
])
async def test_a_first_submission_refuses_what_the_round_s_lineup_does_not_hold(
    tmp_path, monkeypatch, since: Change, driver: int, typed: str, refusal: str,
):
    """Round 3 has started. Before its first paste Marco is moved from Echo to IND and pasted under
    IND; or Olivier is seated at IND; or Gianni's placement at IND is confirmed; or Echo loses its
    role and Marco is pasted under it. The paste is refused, the submission channel saying why in the
    round's own terms, the team by its full name, and nothing is recorded."""
    league = await _started(tmp_path, monkeypatch)
    await since(league)

    await _type(league, league.submission, _qualifying((driver, typed)))

    assert refusal in "\n".join(league.texts(league.submission))
    assert await _entered(league, "FEATURE_QUALIFYING") == {}


async def test_a_first_submission_refuses_a_third_driver_under_one_team(tmp_path, monkeypatch):
    """Round 3 has started with Liam and Marco at Echo and Noah at Reserve. A qualifying naming
    all three under Echo is refused, a reserve standing in counting against the team's two, and
    nothing is recorded."""
    league = await _started(tmp_path, monkeypatch)

    await _type(
        league, league.submission,
        _qualifying((LIAM, "Echo"), (MARCO, "Echo"), (NOAH, "Echo")),
    )

    said = "\n".join(league.texts(league.submission))
    assert "has 3 drivers submitted — maximum is 2." in said
    assert await _entered(league, "FEATURE_QUALIFYING") == {}


@pytest.mark.parametrize("typed", [
    pytest.param(MARCO, id="the account he raced with"),
    pytest.param(MARCO_NOW, id="the account he uses now"),
])
async def test_a_driver_whose_account_changed_since_the_start_is_accepted_by_either(
    tmp_path, monkeypatch, typed: int,
):
    """Round 3 starts with Marco at Echo, and he then changes from account 102 to 202. The
    qualifying pasted names him by either account: it is accepted, recorded under 202 at Echo."""
    league = await _started(tmp_path, monkeypatch)
    await league.write(
        "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
        str(MARCO_NOW), profile_id(MARCO),
    )

    await _type(league, league.submission, _qualifying((typed, "Echo")))

    assert await _entered(league, "FEATURE_QUALIFYING") == {MARCO_NOW: ECHO}


@pytest.mark.parametrize(("holder", "typed"), [
    pytest.param(MARCO_NOW, MARCO, id="the line by the account he uses now"),
    pytest.param(MARCO, MARCO_NOW, id="the line by the account he raced with"),
])
async def test_an_fl_line_finds_its_driver_by_either_account(
    tmp_path, monkeypatch, holder: int, typed: int,
):
    """Round 3 starts with Liam and Marco at Echo, and Marco then changes from account 102 to 202.
    After the qualifying, the race is pasted with an `FL:` line naming him by one account and his
    row by the other: it is accepted, with 202 as its fastest-lap holder."""
    league = await _started(tmp_path, monkeypatch)
    await league.write(
        "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
        str(MARCO_NOW), profile_id(MARCO),
    )
    await _type(league, league.submission, _qualifying((LIAM, "Echo"), (typed, "Echo")))

    await _type(
        league, league.submission, f"FL: <@{holder}>\n" + _race((LIAM, "Echo"), (typed, "Echo")),
    )

    [race] = await league.rows(
        "SELECT fl_driver_override FROM session_results WHERE round_id = ? "
        "AND session_type = 'FEATURE_RACE'", ROUND_3,
    )
    assert race["fl_driver_override"] == MARCO_NOW


# ---------------------------------------------------------------------------
# A resubmission
# ---------------------------------------------------------------------------


async def _drafted(league: SeasonLeague) -> list[str]:
    return [row["session_type"] for row in await league.rows(
        "SELECT session_type FROM resubmission_drafts WHERE round_id = ?", ROUND_3
    )]


async def test_a_resubmission_accepts_a_driver_sacked_since_the_first_submission(
    tmp_path, monkeypatch,
):
    """Round 3's sessions are in with Liam and Marco at Echo, and its penalty review is open. Marco
    is sacked, admin 77 presses Resubmit Initial Results and pastes the qualifying again with Marco at
    Echo ahead of Liam. The paste is accepted and kept as the resubmission's qualifying."""
    league = await _started(tmp_path, monkeypatch)
    await _both_sessions_in(league, LIAM, MARCO)
    await _sacked(MARCO)(league)
    await _resubmitting(league)

    await _type(league, league.submission, _qualifying((MARCO, "Echo"), (LIAM, "Echo")))

    assert await _drafted(league) == ["FEATURE_QUALIFYING"]


async def test_a_resubmission_refuses_a_driver_seated_after_the_start(tmp_path, monkeypatch):
    """Round 3's sessions are in with Liam and Marco, and its penalty review is open. Olivier is seated
    at IND, admin 77 presses Resubmit Initial Results and pastes the qualifying again with Olivier in
    it. The paste is refused, saying he held no confirmed seat when the round started, and nothing
    of the resubmission is kept."""
    league = await _started(tmp_path, monkeypatch)
    await _both_sessions_in(league, LIAM, MARCO)
    await _seated(OLIVIER, "IND")(league)
    await _resubmitting(league)

    await _type(league, league.submission, _qualifying((LIAM, "Echo"), (OLIVIER, "IND")))

    assert _not_seated(OLIVIER) in "\n".join(league.texts(league.submission))
    assert await _drafted(league) == []


# ---------------------------------------------------------------------------
# An amendment
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("raced", "since", "driver", "typed", "team"), [
    pytest.param((LIAM, MARCO), _sacked(MARCO), MARCO, "Echo", ECHO, id="raced, since sacked"),
    pytest.param((LIAM, MARCO), _moved(MARCO, "IND"), MARCO, "Echo", ECHO,
                 id="raced, since moved, under the old team"),
    pytest.param((LIAM,), _sacked(MARCO), MARCO, "Echo", ECHO,
                 id="left out of the results, since sacked"),
    pytest.param((LIAM,), _sacked(NOAH), NOAH, "IND", IND,
                 id="a reserve left out, since sacked, under any team"),
])
async def test_an_amendment_accepts_a_driver_seated_as_the_round_started(
    tmp_path, monkeypatch, raced: tuple[int, ...], since: Change, driver: int, typed: str,
    team: int,
):
    """Round 3 started with Liam and Marco at Echo and Noah at Reserve, and is final. Marco raced in
    it and has since been sacked, or moved to IND; or was left out of its results and has since been
    sacked; or Noah was left out and has since been sacked. Admin 77 amends the race with that
    driver ahead of Liam, Marco under Echo or Noah under IND: the amended race is recorded so."""
    league = await _started(tmp_path, monkeypatch)
    await _both_sessions_in(league, *raced)
    await since(league)
    amendment = await _amending(league)

    await _type(league, amendment, _race((driver, typed), (LIAM, "Echo")))

    assert "failed validation" not in league.log()
    assert await _entered(league, "FEATURE_RACE") == {driver: team, LIAM: ECHO}


@pytest.mark.parametrize(("since", "driver", "refusal"), [
    pytest.param(_moved(MARCO, "IND"), MARCO, MOVED_UNDER_THE_NEW_TEAM, id="moved, under the new team"),
    pytest.param(_seated(OLIVIER, "IND"), OLIVIER, _not_seated(OLIVIER), id="seated since"),
])
async def test_an_amendment_refuses_what_the_round_s_lineup_does_not_hold(
    tmp_path, monkeypatch, since: Change, driver: int, refusal: str,
):
    """Round 3 started with Liam and Marco at Echo, its results hold Liam alone, and it is final.
    Marco has since moved to IND, or Olivier been seated there. Admin 77 amends the race with that driver
    under IND: the amendment is refused, the log channel saying why, and the race stands as it was."""
    league = await _started(tmp_path, monkeypatch)
    await _both_sessions_in(league, LIAM)
    await since(league)
    amendment = await _amending(league)

    await _type(league, amendment, _race((driver, "IND"), (LIAM, "Echo")))

    assert refusal in _logged(league)
    assert await _entered(league, "FEATURE_RACE") == {LIAM: ECHO}


# ---------------------------------------------------------------------------
# A round moved ahead after it started
# ---------------------------------------------------------------------------


async def _postponed(league: SeasonLeague) -> None:
    """Admin 77 moves round 3, already started, a week on with `/round amend`."""
    week_on = (league.clock.now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")
    assert await amend_round(league, "Pro", 3, scheduled_at=week_on) is not None
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None
    [row] = await league.rows("SELECT scheduled_at FROM rounds WHERE id = ?", ROUND_3)
    assert row["scheduled_at"].startswith(week_on)


async def _round_2_unfinished(league: SeasonLeague) -> None:
    """Round 2, final since `_started`, awaits its results again."""
    await league.write(
        "UPDATE rounds SET status = 'AWAITING_RESULTS' WHERE id = ?", round_id(PRO, 2)
    )


async def _new_start_comes(league: SeasonLeague, monkeypatch: Any) -> None:
    """The week passes and round 3's `results` job fires at its new start; the queue is not run."""
    league.clock.advance(days=7, minutes=1)
    await _fire_job(league, monkeypatch)


async def _olivier_for_marco(league: SeasonLeague) -> None:
    """Between the two starts Marco is sacked and Olivier seated at IND."""
    await _sacked(MARCO)(league)
    await _seated(OLIVIER, "IND")(league)


NEW_LINEUP = {LIAM: "Echo", NOAH: "Reserve", OLIVIER: "IND"}


async def test_a_postponed_round_is_judged_by_the_seats_held_at_its_new_start(
    tmp_path, monkeypatch,
):
    """Round 3 starts, and before any result is entered is moved a week on; Marco is then sacked and
    Olivier seated at IND. As the new start comes the lineup is taken again, with nothing posted and
    the submission channel left as it is. A qualifying with Marco is refused, saying he held no
    confirmed seat when the round started; one with Olivier at IND is accepted."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _olivier_for_marco(league)
    said, logged = league.texts(league.submission), league.log()

    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)

    assert await _lineup(league) == NEW_LINEUP
    assert league.created == [league.submission]
    assert (league.texts(league.submission), league.log()) == (said, logged)

    await _type(league, league.submission, _qualifying((LIAM, "Echo"), (MARCO, "Echo")))
    assert _not_seated(MARCO) in "\n".join(league.texts(league.submission))
    assert await _entered(league, "FEATURE_QUALIFYING") == {}

    await _type(league, league.submission, _qualifying((LIAM, "Echo"), (OLIVIER, "IND")))
    assert await _entered(league, "FEATURE_QUALIFYING") == {LIAM: ECHO, OLIVIER: IND}


async def test_a_paste_before_the_new_start_is_judged_by_the_first_lineup(tmp_path, monkeypatch):
    """Round 3 starts and is moved a week on; Marco is then sacked and Olivier seated at IND. Before the
    new start comes, a qualifying with Olivier is refused, saying he held no confirmed seat when the
    round started, and one with Marco at Echo is accepted."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _olivier_for_marco(league)

    await _type(league, league.submission, _qualifying((LIAM, "Echo"), (OLIVIER, "IND")))
    assert _not_seated(OLIVIER) in "\n".join(league.texts(league.submission))

    await _type(league, league.submission, _qualifying((LIAM, "Echo"), (MARCO, "Echo")))
    assert await _entered(league, "FEATURE_QUALIFYING") == {LIAM: ECHO, MARCO: ECHO}


async def test_a_postponed_round_keeps_the_drivers_of_a_session_already_entered(
    tmp_path, monkeypatch,
):
    """Round 3's qualifying is entered with Liam and Marco at Echo, and the round is then moved a
    week on. Liam moves to IND, Marco and Noah are sacked, and Olivier is seated at IND. As the new
    start comes the lineup is taken again: Liam and Marco keep their places at Echo, Olivier is in
    it, and Noah, in no session entered, is not. The race pasted with Noah is refused; with Liam
    and Marco at Echo and Olivier at IND it is accepted."""
    league = await _started(tmp_path, monkeypatch)
    await _type(league, league.submission, _qualifying((LIAM, "Echo"), (MARCO, "Echo")))
    await _postponed(league)
    for change in (_moved(LIAM, "IND"), _sacked(MARCO), _sacked(NOAH), _seated(OLIVIER, "IND")):
        await change(league)

    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)

    assert await _lineup(league) == {LIAM: "Echo", MARCO: "Echo", OLIVIER: "IND"}
    raced = [(LIAM, "Echo"), (MARCO, "Echo"), (OLIVIER, "IND")]
    await _type(league, league.submission, _race(*raced, (NOAH, "IND")))
    assert _not_seated(NOAH) in "\n".join(league.texts(league.submission))
    await _type(league, league.submission, _race(*raced))
    assert await _entered(league, "FEATURE_RACE") == {LIAM: ECHO, MARCO: ECHO, OLIVIER: IND}


async def test_a_session_saved_after_the_new_start_keeps_its_drivers_in_the_lineup(
    tmp_path, monkeypatch,
):
    """The season has two points configurations attached. Round 3's qualifying is pasted with
    Liam and Marco at Echo, and waits for its configuration to be chosen. The round is moved a
    week on, Marco is moved to IND, and the new start comes, taking the lineup again with Marco at IND.
    The configuration is then chosen: the qualifying is saved and Marco keeps his place at Echo,
    so the race with him there is accepted."""
    from unittest.mock import AsyncMock, MagicMock

    from tests.results.test_submission_turn_change import HEAVY, _button, _choice, _two_configs

    async def choose() -> None:
        *_, picker = [
            message for message in league.channel(league.submission).messages.values()
            if message.view is not None
            and "Select the points configuration" in str(message.content)
        ]
        press = _choice(league, picker)
        press.channel_id = league.submission
        press.followup.send = AsyncMock(return_value=MagicMock(edit=AsyncMock()))
        await _button(picker, HEAVY).callback(press)
        await run_queue(league.bot)
        assert await stopped_job(league.db_path) is None

    league = await _started(tmp_path, monkeypatch)
    await _two_configs(league)
    entries = [(LIAM, "Echo"), (MARCO, "Echo")]
    await _type(league, league.submission, _qualifying(*entries))
    await _postponed(league)
    await _moved(MARCO, "IND")(league)
    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)
    assert await _lineup(league) == {LIAM: "Echo", MARCO: "IND", NOAH: "Reserve"}

    await choose()
    assert await _lineup(league) == {LIAM: "Echo", MARCO: "Echo", NOAH: "Reserve"}
    await _type(league, league.submission, _race(*entries))
    await choose()

    assert await _entered(league, "FEATURE_RACE") == {LIAM: ECHO, MARCO: ECHO}


async def test_a_restore_the_save_asks_of_the_league_holds_back_no_new_lineup(
    tmp_path, monkeypatch,
):
    """The season has two points configurations attached. Round 3's qualifying is pasted with
    Liam and Marco at Echo, the round is moved a week on, Marco is moved to IND, and the new start
    comes. The round is moved a week on again, and the configuration is then chosen while the
    lineup cannot be written: the qualifying is saved, and the league's queue stops at putting Marco
    back. The second new start comes and its lineup is asked beside the stopped restore. Once the
    fault is lifted, Retry runs both, and Marco keeps his place at Echo."""
    from unittest.mock import AsyncMock, MagicMock

    from tests.results.test_submission_turn_change import HEAVY, _button, _choice, _two_configs

    league = await _started(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, league.submission, _qualifying((LIAM, "Echo"), (MARCO, "Echo")))
    await _postponed(league)
    await _moved(MARCO, "IND")(league)
    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)
    await _postponed(league)
    await league.write(
        "CREATE TRIGGER refuse_the_lineup BEFORE INSERT ON round_lineups "
        "BEGIN SELECT RAISE(ABORT, 'disk fault'); END"
    )

    *_, picker = [
        message for message in league.channel(league.submission).messages.values()
        if message.view is not None
        and "Select the points configuration" in str(message.content)
    ]
    press = _choice(league, picker)
    press.channel_id = league.submission
    press.followup.send = AsyncMock(return_value=MagicMock(edit=AsyncMock()))
    await _button(picker, HEAVY).callback(press)
    await run_queue(league.bot)

    assert await _entered(league, "FEATURE_QUALIFYING") == {LIAM: ECHO, MARCO: ECHO}
    assert await stopped_job(league.db_path) is not None
    assert (await _lineup_changes(league))[-1]["lane"] == "league"
    assert (await _lineup(league))[MARCO] == "IND"

    await _new_start_comes(league, monkeypatch)
    assert len(await _lineup_changes(league)) == 3

    await league.write("DROP TRIGGER refuse_the_lineup")
    await retry_job(league.bot)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _lineup(league) == {LIAM: "Echo", MARCO: "Echo", NOAH: "Reserve"}


async def test_a_postponed_round_keeps_the_drivers_of_a_session_a_restart_cleared(
    tmp_path, monkeypatch,
):
    """Round 3's qualifying is entered with Liam and Marco at Echo, and the round is then moved a
    week on. Liam moves to IND, Marco and Noah are sacked, and Olivier is seated at IND. The bot
    restarts mid-submission: the qualifying is cleared and the submission opened afresh, the first
    lineup standing. As the new start comes Liam and Marco keep their places at Echo, Olivier is in
    the lineup and Noah is not; and so again when the round, with nothing entered since, is moved a
    second week on and that start comes. The qualifying pasted again with Liam and Marco at Echo
    is accepted."""
    from leaguebot.results.wiring import start_up_steps

    league = await _started(tmp_path, monkeypatch)
    qualifying = _qualifying((LIAM, "Echo"), (MARCO, "Echo"))
    await _type(league, league.submission, qualifying)
    assert await _entered(league, "FEATURE_QUALIFYING") == {LIAM: ECHO, MARCO: ECHO}
    await _postponed(league)
    for change in (_moved(LIAM, "IND"), _sacked(MARCO), _sacked(NOAH), _seated(OLIVIER, "IND")):
        await change(league)

    await dict(start_up_steps(league.bot))["orphaned submission channels"]()
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None
    assert await _entered(league, "FEATURE_QUALIFYING") == {}
    [_, league.submission] = league.created
    league.channel(league.submission).posted = []
    assert await _lineup(league) == FIRST_LINEUP

    kept = {LIAM: "Echo", MARCO: "Echo", OLIVIER: "IND"}
    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)
    assert await _lineup(league) == kept

    await _postponed(league)
    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)
    assert len(await _lineup_changes(league)) == 2
    assert await _lineup(league) == kept

    await _type(league, league.submission, qualifying)
    assert await _entered(league, "FEATURE_QUALIFYING") == {LIAM: ECHO, MARCO: ECHO}


async def _opened_early(tmp_path: Any, monkeypatch: Any) -> SeasonLeague:
    league = await _round_3_to_start(tmp_path)
    await _start_passed(league, days=-7)
    await _ask(league)
    await run_queue(league.bot)
    return league


async def _opened_early_and_its_track_amended(tmp_path: Any, monkeypatch: Any) -> SeasonLeague:
    """The track alone, which `/round amend` changes only while the round's moment is to come."""
    league = await _opened_early(tmp_path, monkeypatch)
    assert await amend_round(league, "Pro", 3, track="Hungaroring") is not None
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None
    [row] = await league.rows("SELECT track_name, status FROM rounds WHERE id = ?", ROUND_3)
    assert (row["track_name"], row["status"]) == ("Hungaroring", "AWAITING_RESULTS")
    return league


async def _its_review_opened(tmp_path: Any, monkeypatch: Any) -> SeasonLeague:
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _both_sessions_in(league, LIAM, MARCO)
    return league


async def _waiting_with_every_session_in(tmp_path: Any, monkeypatch: Any) -> SeasonLeague:
    """Moved a week on, round 3's last session is entered while round 2 awaits its results, so
    round 3 waits for it and goes on awaiting its own [RES-SUB-048]."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _round_2_unfinished(league)
    await _both_sessions_in(league, LIAM, MARCO)
    [row] = await league.rows("SELECT status FROM rounds WHERE id = ?", ROUND_3)
    assert row["status"] == "AWAITING_RESULTS"
    return league


@pytest.mark.parametrize("before", [
    pytest.param(_started, id="never moved, its job fired again"),
    pytest.param(_opened_early, id="opened before its start by the advance"),
    pytest.param(_opened_early_and_its_track_amended,
                 id="opened early, its track alone then amended"),
    pytest.param(_its_review_opened, id="postponed, its last session in before the new start"),
    pytest.param(_waiting_with_every_session_in, id="waiting, its last session in",
                 marks=pytest.mark.xfail(strict=True, reason=NOT_WAITING)),
])
async def test_a_round_owed_no_new_lineup_keeps_the_one_it_started_with(
    tmp_path, monkeypatch, before: Any,
):
    """Round 3 has started, and was either never moved; or opened a week before its start, as
    `/test-mode advance` opens one; or opened so and its track alone then changed with
    `/round amend`, which arms its `results` job again; or moved a week on and its last session
    entered before then; or the same with round 2 still awaiting its results, so that round 3
    waits, still awaiting its own results, with every session in. Marco is then sacked and Olivier
    seated at IND, the week passes, and the round's `results` job fires. No lineup is asked of the
    queue, and the round keeps the one it started with."""
    league = await before(tmp_path, monkeypatch)
    await _olivier_for_marco(league)

    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)

    assert await _lineup_changes(league) == []
    assert await _lineup(league) == FIRST_LINEUP


@pytest.mark.parametrize("test_mode", [
    pytest.param(False, id="outside test mode"),
    pytest.param(True, id="under test mode"),
])
async def test_a_restart_takes_the_lineup_of_a_new_start_the_bot_was_down_for(
    tmp_path, monkeypatch, test_mode: bool,
):
    """Round 3 starts and is moved a week on; Marco is sacked and Olivier seated at IND. The bot is down
    as the new start comes, and the round's `results` job is lost. As the bot starts again results'
    catch-up asks the lineup, under test mode too, the round being open already: once the queue runs
    it holds Olivier and no longer Marco."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _olivier_for_marco(league)
    await league.set_test_mode(test_mode)
    league.clock.advance(days=8)
    league.bot.came_up_at = league.clock.now

    await _catch_up(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _lineup(league) == NEW_LINEUP


async def test_a_new_lineup_that_cannot_be_saved_is_only_retried_and_asked_once(
    tmp_path, monkeypatch,
):
    """Round 3, moved a week on, comes to its new start, and the save of its lineup fails: the queue
    stops at it, the first lineup standing. A league admin presses Discard and is refused, told round
    3 would be judged by the wrong seats. While it stands stopped the round's job fires again and the
    catch-up runs, and neither asks the lineup a second time. Once the fault is lifted, Retry takes
    it."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _olivier_for_marco(league)
    await league.write(
        "CREATE TRIGGER refuse_the_lineup BEFORE INSERT ON round_lineups "
        "BEGIN SELECT RAISE(ABORT, 'disk fault'); END"
    )
    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None
    assert await _lineup(league) == FIRST_LINEUP

    refused = acknowledgement(await discard_job(league.bot))

    assert "can't be discarded" in refused and "round 3 in **Pro**" in refused
    assert "judged by the wrong seats" in refused
    assert (await stopped_job(league.db_path))["id"] == stopped["id"]
    await _fire_job(league, monkeypatch)
    await _catch_up(league)
    assert len(await _lineup_changes(league)) == 1

    await league.write("DROP TRIGGER refuse_the_lineup")
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _lineup(league) == NEW_LINEUP


async def _results_off(league: SeasonLeague) -> None:
    await league.switch("results", False)


async def _moved_on_again(league: SeasonLeague) -> None:
    await _start_passed(league, days=-7)


def _status(status: str) -> Change:
    async def change(league: SeasonLeague) -> None:
        await league.write("UPDATE rounds SET status = ? WHERE id = ?", status, ROUND_3)
    return change


async def _every_session_in_and_waiting(league: SeasonLeague) -> None:
    """Both of round 3's sessions are in and it waits for round 2, so it still awaits its
    results."""
    await _round_2_unfinished(league)
    for session in ("FEATURE_QUALIFYING", "FEATURE_RACE"):
        await accept_session(league, ROUND_3, session=session)


@pytest.mark.parametrize("meanwhile", [
    pytest.param(_results_off, id="results turned off"),
    pytest.param(_moved_on_again, id="moved on again"),
    pytest.param(_status("AWAITING_REPORT_VERDICTS"), id="its last session entered"),
    pytest.param(_status("CANCELLED"), id="cancelled"),
    pytest.param(_every_session_in_and_waiting, id="waiting, its last session in",
                 marks=pytest.mark.xfail(strict=True, reason=NOT_WAITING)),
])
async def test_a_new_lineup_no_longer_due_when_its_turn_comes_is_dropped(
    tmp_path, monkeypatch, meanwhile: Change,
):
    """Round 3, moved a week on, comes to its new start while the queue is stopped at another job, so
    its lineup is asked and waits. Meanwhile results is turned off, or the round is moved a week on
    again, or its last session is entered, or it is cancelled, or its last session is entered while it waits
    for round 2, still awaiting its results. Once the stopped job is retried the lineup is dropped as no longer due: the queue runs on, and the round keeps the lineup it had."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _olivier_for_marco(league)
    holder = await block_queue(league)
    await _new_start_comes(league, monkeypatch)
    assert len(await _lineup_changes(league)) == 1
    await meanwhile(league)

    holder["fail"] = False
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _lineup(league) == FIRST_LINEUP
