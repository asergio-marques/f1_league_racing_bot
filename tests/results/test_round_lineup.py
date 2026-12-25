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
start Lewis (101) and Max (102) hold confirmed seats at Ferrari ("Scuderia Ferrari"), and Nico (111)
one at Reserve; George (112) is placed at RBR ("Oracle Red Bull Racing"), not yet confirmed; and
Oscar (113) is approved and holds no seat. Admin 77 is a league manager.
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
    FERRARI,
    LEWIS,
    MAX,
    PRO,
    SEASON_ID,
    SeasonLeague,
    amend_round,
    profile_id,
)

LINEUP_KIND = "results.submission.lineup"
RBR, RESERVE = 33, 34
NICO, GEORGE, OSCAR = 111, 112, 113
#: Max's account after he changes it.
MAX_NOW = 202

#: The lineup round 3 starts with.
FIRST_LINEUP = {LEWIS: "Ferrari", MAX: "Ferrari", NICO: "Reserve"}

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
            [("Ferrari", "Scuderia Ferrari"), ("RBR", "Oracle Red Bull Racing")],
        )
        for team, name, full_name, role, reserve in (
            (RBR, "RBR", "Oracle Red Bull Racing", 813, 0), (RESERVE, "Reserve", "Reserve", 814, 1),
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
        for user in (NICO, GEORGE, OSCAR):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'UNASSIGNED')", (profile_id(user), str(user)),
            )
        await db.commit()
    await _seated(NICO, "Reserve")(league)
    await _placed(GEORGE, "RBR")(league)
    return league


async def _started(tmp_path: Any, monkeypatch: Any) -> SeasonLeague:
    """The league, round 3 started a minute ago by its job, its submission channel open."""
    league = await _round_3_to_start(tmp_path)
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


async def _ferrari_loses_its_role(league: SeasonLeague) -> None:
    await league.write("DELETE FROM team_role_configs WHERE team_name = 'Ferrari'")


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
    """Round 3's qualifying and race entered with *raced*, all at Ferrari, and its penalty review
    opened by the last paste."""
    entries = [(user, "Ferrari") for user in raced]
    await _type(league, league.submission, _qualifying(*entries))
    await _type(league, league.submission, _race(*entries))
    assert await _entered(league, "FEATURE_RACE") == dict.fromkeys(raced, FERRARI)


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
    f"driver <@{MAX}> submitted as RBR but held a seat in **Scuderia Ferrari** when the round "
    "started."
)
TEAM_WITH_NO_ROLE = (
    f"driver <@{MAX}> held a seat in **Scuderia Ferrari** when the round started, but that team "
    "has no role, so it cannot be entered."
)


# ---------------------------------------------------------------------------
# A first submission
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("since", "driver", "typed", "team"), [
    pytest.param(_sacked(MAX), MAX, "Ferrari", FERRARI, id="sacked"),
    pytest.param(_released(MAX), MAX, "Ferrari", FERRARI, id="released"),
    pytest.param(_moved(MAX, "RBR"), MAX, "Ferrari", FERRARI, id="moved, under the old team"),
    pytest.param(_sacked(NICO), NICO, "RBR", RBR, id="a reserve sacked, under any team"),
])
async def test_a_first_submission_accepts_a_driver_seated_as_the_round_started(
    tmp_path, monkeypatch, since: Change, driver: int, typed: str, team: int,
):
    """Round 3 starts with Max at Ferrari and Nico at Reserve. Before its first paste Max is sacked,
    released, or moved to RBR, or Nico is sacked. The qualifying pasted names that driver, Max under
    Ferrari or Nico under RBR: it is accepted and recorded so."""
    league = await _started(tmp_path, monkeypatch)
    await since(league)

    await _type(league, league.submission, _qualifying((driver, typed)))

    assert await _entered(league, "FEATURE_QUALIFYING") == {driver: team}


@pytest.mark.parametrize(("since", "driver", "typed", "refusal"), [
    pytest.param(_moved(MAX, "RBR"), MAX, "RBR", MOVED_UNDER_THE_NEW_TEAM,
                 id="moved, under the new team"),
    pytest.param(_seated(OSCAR, "RBR"), OSCAR, "RBR", _not_seated(OSCAR), id="seated since"),
    pytest.param(_confirmed(GEORGE), GEORGE, "RBR", _not_seated(GEORGE), id="confirmed since"),
    pytest.param(_ferrari_loses_its_role, MAX, "Ferrari", TEAM_WITH_NO_ROLE,
                 id="a team with no role"),
])
async def test_a_first_submission_refuses_what_the_round_s_lineup_does_not_hold(
    tmp_path, monkeypatch, since: Change, driver: int, typed: str, refusal: str,
):
    """Round 3 has started. Before its first paste Max is moved from Ferrari to RBR and pasted under
    RBR; or Oscar is seated at RBR; or George's placement at RBR is confirmed; or Ferrari loses its
    role and Max is pasted under it. The paste is refused, the submission channel saying why in the
    round's own terms, the team by its full name, and nothing is recorded."""
    league = await _started(tmp_path, monkeypatch)
    await since(league)

    await _type(league, league.submission, _qualifying((driver, typed)))

    assert refusal in "\n".join(league.texts(league.submission))
    assert await _entered(league, "FEATURE_QUALIFYING") == {}


async def test_a_first_submission_refuses_a_third_driver_under_one_team(tmp_path, monkeypatch):
    """Round 3 has started with Lewis and Max at Ferrari and Nico at Reserve. A qualifying naming
    all three under Ferrari is refused, a reserve standing in counting against the team's two, and
    nothing is recorded."""
    league = await _started(tmp_path, monkeypatch)

    await _type(
        league, league.submission,
        _qualifying((LEWIS, "Ferrari"), (MAX, "Ferrari"), (NICO, "Ferrari")),
    )

    said = "\n".join(league.texts(league.submission))
    assert "has 3 drivers submitted — maximum is 2." in said
    assert await _entered(league, "FEATURE_QUALIFYING") == {}


@pytest.mark.parametrize("typed", [
    pytest.param(MAX, id="the account he raced with"),
    pytest.param(MAX_NOW, id="the account he uses now"),
])
async def test_a_driver_whose_account_changed_since_the_start_is_accepted_by_either(
    tmp_path, monkeypatch, typed: int,
):
    """Round 3 starts with Max at Ferrari, and he then changes from account 102 to 202. The
    qualifying pasted names him by either account: it is accepted, recorded under 202 at Ferrari."""
    league = await _started(tmp_path, monkeypatch)
    await league.write(
        "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
        str(MAX_NOW), profile_id(MAX),
    )

    await _type(league, league.submission, _qualifying((typed, "Ferrari")))

    assert await _entered(league, "FEATURE_QUALIFYING") == {MAX_NOW: FERRARI}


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
    """Round 3's sessions are in with Lewis and Max at Ferrari, and its penalty review is open. Max
    is sacked, admin 77 presses Resubmit Initial Results and pastes the qualifying again with Max at
    Ferrari ahead of Lewis. The paste is accepted and kept as the resubmission's qualifying."""
    league = await _started(tmp_path, monkeypatch)
    await _both_sessions_in(league, LEWIS, MAX)
    await _sacked(MAX)(league)
    await _resubmitting(league)

    await _type(league, league.submission, _qualifying((MAX, "Ferrari"), (LEWIS, "Ferrari")))

    assert await _drafted(league) == ["FEATURE_QUALIFYING"]


async def test_a_resubmission_refuses_a_driver_seated_after_the_start(tmp_path, monkeypatch):
    """Round 3's sessions are in with Lewis and Max, and its penalty review is open. Oscar is seated
    at RBR, admin 77 presses Resubmit Initial Results and pastes the qualifying again with Oscar in
    it. The paste is refused, saying he held no confirmed seat when the round started, and nothing
    of the resubmission is kept."""
    league = await _started(tmp_path, monkeypatch)
    await _both_sessions_in(league, LEWIS, MAX)
    await _seated(OSCAR, "RBR")(league)
    await _resubmitting(league)

    await _type(league, league.submission, _qualifying((LEWIS, "Ferrari"), (OSCAR, "RBR")))

    assert _not_seated(OSCAR) in "\n".join(league.texts(league.submission))
    assert await _drafted(league) == []


# ---------------------------------------------------------------------------
# An amendment
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("raced", "since", "driver", "typed", "team"), [
    pytest.param((LEWIS, MAX), _sacked(MAX), MAX, "Ferrari", FERRARI, id="raced, since sacked"),
    pytest.param((LEWIS, MAX), _moved(MAX, "RBR"), MAX, "Ferrari", FERRARI,
                 id="raced, since moved, under the old team"),
    pytest.param((LEWIS,), _sacked(MAX), MAX, "Ferrari", FERRARI,
                 id="left out of the results, since sacked"),
    pytest.param((LEWIS,), _sacked(NICO), NICO, "RBR", RBR,
                 id="a reserve left out, since sacked, under any team"),
])
async def test_an_amendment_accepts_a_driver_seated_as_the_round_started(
    tmp_path, monkeypatch, raced: tuple[int, ...], since: Change, driver: int, typed: str,
    team: int,
):
    """Round 3 started with Lewis and Max at Ferrari and Nico at Reserve, and is final. Max raced in
    it and has since been sacked, or moved to RBR; or was left out of its results and has since been
    sacked; or Nico was left out and has since been sacked. Admin 77 amends the race with that
    driver ahead of Lewis, Max under Ferrari or Nico under RBR: the amended race is recorded so."""
    league = await _started(tmp_path, monkeypatch)
    await _both_sessions_in(league, *raced)
    await since(league)
    amendment = await _amending(league)

    await _type(league, amendment, _race((driver, typed), (LEWIS, "Ferrari")))

    assert "failed validation" not in league.log()
    assert await _entered(league, "FEATURE_RACE") == {driver: team, LEWIS: FERRARI}


@pytest.mark.parametrize(("since", "driver", "refusal"), [
    pytest.param(_moved(MAX, "RBR"), MAX, MOVED_UNDER_THE_NEW_TEAM, id="moved, under the new team"),
    pytest.param(_seated(OSCAR, "RBR"), OSCAR, _not_seated(OSCAR), id="seated since"),
])
async def test_an_amendment_refuses_what_the_round_s_lineup_does_not_hold(
    tmp_path, monkeypatch, since: Change, driver: int, refusal: str,
):
    """Round 3 started with Lewis and Max at Ferrari, its results hold Lewis alone, and it is final.
    Max has since moved to RBR, or Oscar been seated there. Admin 77 amends the race with that driver
    under RBR: the amendment is refused, the log channel saying why, and the race stands as it was."""
    league = await _started(tmp_path, monkeypatch)
    await _both_sessions_in(league, LEWIS)
    await since(league)
    amendment = await _amending(league)

    await _type(league, amendment, _race((driver, "RBR"), (LEWIS, "Ferrari")))

    assert refusal in _logged(league)
    assert await _entered(league, "FEATURE_RACE") == {LEWIS: FERRARI}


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


async def _new_start_comes(league: SeasonLeague, monkeypatch: Any) -> None:
    """The week passes and round 3's `results` job fires at its new start; the queue is not run."""
    league.clock.advance(days=7, minutes=1)
    await _fire_job(league, monkeypatch)


async def _oscar_for_max(league: SeasonLeague) -> None:
    """Between the two starts Max is sacked and Oscar seated at RBR."""
    await _sacked(MAX)(league)
    await _seated(OSCAR, "RBR")(league)


NEW_LINEUP = {LEWIS: "Ferrari", NICO: "Reserve", OSCAR: "RBR"}


async def test_a_postponed_round_is_judged_by_the_seats_held_at_its_new_start(
    tmp_path, monkeypatch,
):
    """Round 3 starts, and before any result is entered is moved a week on; Max is then sacked and
    Oscar seated at RBR. As the new start comes the lineup is taken again, with nothing posted and
    the submission channel left as it is. A qualifying with Max is refused, saying he held no
    confirmed seat when the round started; one with Oscar at RBR is accepted."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _oscar_for_max(league)
    said, logged = league.texts(league.submission), league.log()

    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)

    assert await _lineup(league) == NEW_LINEUP
    assert league.created == [league.submission]
    assert (league.texts(league.submission), league.log()) == (said, logged)

    await _type(league, league.submission, _qualifying((LEWIS, "Ferrari"), (MAX, "Ferrari")))
    assert _not_seated(MAX) in "\n".join(league.texts(league.submission))
    assert await _entered(league, "FEATURE_QUALIFYING") == {}

    await _type(league, league.submission, _qualifying((LEWIS, "Ferrari"), (OSCAR, "RBR")))
    assert await _entered(league, "FEATURE_QUALIFYING") == {LEWIS: FERRARI, OSCAR: RBR}


async def test_a_paste_before_the_new_start_is_judged_by_the_first_lineup(tmp_path, monkeypatch):
    """Round 3 starts and is moved a week on; Max is then sacked and Oscar seated at RBR. Before the
    new start comes, a qualifying with Oscar is refused, saying he held no confirmed seat when the
    round started, and one with Max at Ferrari is accepted."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _oscar_for_max(league)

    await _type(league, league.submission, _qualifying((LEWIS, "Ferrari"), (OSCAR, "RBR")))
    assert _not_seated(OSCAR) in "\n".join(league.texts(league.submission))

    await _type(league, league.submission, _qualifying((LEWIS, "Ferrari"), (MAX, "Ferrari")))
    assert await _entered(league, "FEATURE_QUALIFYING") == {LEWIS: FERRARI, MAX: FERRARI}


async def test_a_postponed_round_keeps_the_drivers_of_a_session_already_entered(
    tmp_path, monkeypatch,
):
    """Round 3's qualifying is entered with Lewis and Max at Ferrari, and the round is then moved a
    week on. Lewis moves to RBR, Max and Nico are sacked, and Oscar is seated at RBR. As the new
    start comes the lineup is taken again: Lewis and Max keep their places at Ferrari, Oscar is in
    it, and Nico, in no session entered, is not. The race pasted with Nico is refused; with Lewis
    and Max at Ferrari and Oscar at RBR it is accepted."""
    league = await _started(tmp_path, monkeypatch)
    await _type(league, league.submission, _qualifying((LEWIS, "Ferrari"), (MAX, "Ferrari")))
    await _postponed(league)
    for change in (_moved(LEWIS, "RBR"), _sacked(MAX), _sacked(NICO), _seated(OSCAR, "RBR")):
        await change(league)

    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)

    assert await _lineup(league) == {LEWIS: "Ferrari", MAX: "Ferrari", OSCAR: "RBR"}
    raced = [(LEWIS, "Ferrari"), (MAX, "Ferrari"), (OSCAR, "RBR")]
    await _type(league, league.submission, _race(*raced, (NICO, "RBR")))
    assert _not_seated(NICO) in "\n".join(league.texts(league.submission))
    await _type(league, league.submission, _race(*raced))
    assert await _entered(league, "FEATURE_RACE") == {LEWIS: FERRARI, MAX: FERRARI, OSCAR: RBR}


async def test_a_session_saved_after_the_new_start_keeps_its_drivers_in_the_lineup(
    tmp_path, monkeypatch,
):
    """The season has two points configurations attached. Round 3's qualifying is pasted with
    Lewis and Max at Ferrari, and waits for its configuration to be chosen. The round is moved a
    week on, Max is moved to RBR, and the new start comes, taking the lineup again with Max at RBR.
    The configuration is then chosen: the qualifying is saved and Max keeps his place at Ferrari,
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
    entries = [(LEWIS, "Ferrari"), (MAX, "Ferrari")]
    await _type(league, league.submission, _qualifying(*entries))
    await _postponed(league)
    await _moved(MAX, "RBR")(league)
    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)
    assert await _lineup(league) == {LEWIS: "Ferrari", MAX: "RBR", NICO: "Reserve"}

    await choose()
    assert await _lineup(league) == {LEWIS: "Ferrari", MAX: "Ferrari", NICO: "Reserve"}
    await _type(league, league.submission, _race(*entries))
    await choose()

    assert await _entered(league, "FEATURE_RACE") == {LEWIS: FERRARI, MAX: FERRARI}


async def test_a_restore_the_save_asks_of_the_league_holds_back_no_new_lineup(
    tmp_path, monkeypatch,
):
    """The season has two points configurations attached. Round 3's qualifying is pasted with
    Lewis and Max at Ferrari, the round is moved a week on, Max is moved to RBR, and the new start
    comes. The round is moved a week on again, and the configuration is then chosen while the
    lineup cannot be written: the qualifying is saved, and the league's queue stops at putting Max
    back. The second new start comes and its lineup is asked beside the stopped restore. Once the
    fault is lifted, Retry runs both, and Max keeps his place at Ferrari."""
    from unittest.mock import AsyncMock, MagicMock

    from tests.results.test_submission_turn_change import HEAVY, _button, _choice, _two_configs

    league = await _started(tmp_path, monkeypatch)
    await _two_configs(league)
    await _type(league, league.submission, _qualifying((LEWIS, "Ferrari"), (MAX, "Ferrari")))
    await _postponed(league)
    await _moved(MAX, "RBR")(league)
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

    assert await _entered(league, "FEATURE_QUALIFYING") == {LEWIS: FERRARI, MAX: FERRARI}
    assert await stopped_job(league.db_path) is not None
    assert (await _lineup_changes(league))[-1]["lane"] == "league"
    assert (await _lineup(league))[MAX] == "RBR"

    await _new_start_comes(league, monkeypatch)
    assert len(await _lineup_changes(league)) == 3

    await league.write("DROP TRIGGER refuse_the_lineup")
    await retry_job(league.bot)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _lineup(league) == {LEWIS: "Ferrari", MAX: "Ferrari", NICO: "Reserve"}


async def test_a_postponed_round_keeps_the_drivers_of_a_session_a_restart_cleared(
    tmp_path, monkeypatch,
):
    """Round 3's qualifying is entered with Lewis and Max at Ferrari, and the round is then moved a
    week on. Lewis moves to RBR, Max and Nico are sacked, and Oscar is seated at RBR. The bot
    restarts mid-submission: the qualifying is cleared and the submission opened afresh, the first
    lineup standing. As the new start comes Lewis and Max keep their places at Ferrari, Oscar is in
    the lineup and Nico is not; and so again when the round, with nothing entered since, is moved a
    second week on and that start comes. The qualifying pasted again with Lewis and Max at Ferrari
    is accepted."""
    from leaguebot.results.wiring import start_up_steps

    league = await _started(tmp_path, monkeypatch)
    qualifying = _qualifying((LEWIS, "Ferrari"), (MAX, "Ferrari"))
    await _type(league, league.submission, qualifying)
    assert await _entered(league, "FEATURE_QUALIFYING") == {LEWIS: FERRARI, MAX: FERRARI}
    await _postponed(league)
    for change in (_moved(LEWIS, "RBR"), _sacked(MAX), _sacked(NICO), _seated(OSCAR, "RBR")):
        await change(league)

    await dict(start_up_steps(league.bot))["orphaned submission channels"]()
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None
    assert await _entered(league, "FEATURE_QUALIFYING") == {}
    [_, league.submission] = league.created
    league.channel(league.submission).posted = []
    assert await _lineup(league) == FIRST_LINEUP

    kept = {LEWIS: "Ferrari", MAX: "Ferrari", OSCAR: "RBR"}
    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)
    assert await _lineup(league) == kept

    await _postponed(league)
    await _new_start_comes(league, monkeypatch)
    await run_queue(league.bot)
    assert len(await _lineup_changes(league)) == 2
    assert await _lineup(league) == kept

    await _type(league, league.submission, qualifying)
    assert await _entered(league, "FEATURE_QUALIFYING") == {LEWIS: FERRARI, MAX: FERRARI}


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
    await _both_sessions_in(league, LEWIS, MAX)
    return league


@pytest.mark.parametrize("before", [
    pytest.param(_started, id="never moved, its job fired again"),
    pytest.param(_opened_early, id="opened before its start by the advance"),
    pytest.param(_opened_early_and_its_track_amended,
                 id="opened early, its track alone then amended"),
    pytest.param(_its_review_opened, id="postponed, its last session in before the new start"),
])
async def test_a_round_owed_no_new_lineup_keeps_the_one_it_started_with(
    tmp_path, monkeypatch, before: Any,
):
    """Round 3 has started, and was either never moved; or opened a week before its start, as
    `/test-mode advance` opens one; or opened so and its track alone then changed with
    `/round amend`, which arms its `results` job again; or moved a week on and its last session
    entered before then. Max is then sacked and Oscar seated at RBR, the week passes, and the
    round's `results` job fires. No lineup is asked of the queue, and the round keeps the one it
    started with."""
    league = await before(tmp_path, monkeypatch)
    await _oscar_for_max(league)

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
    """Round 3 starts and is moved a week on; Max is sacked and Oscar seated at RBR. The bot is down
    as the new start comes, and the round's `results` job is lost. As the bot starts again results'
    catch-up asks the lineup, under test mode too, the round being open already: once the queue runs
    it holds Oscar and no longer Max."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _oscar_for_max(league)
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
    await _oscar_for_max(league)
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


@pytest.mark.parametrize("meanwhile", [
    pytest.param(_results_off, id="results turned off"),
    pytest.param(_moved_on_again, id="moved on again"),
    pytest.param(_status("AWAITING_REPORT_VERDICTS"), id="its last session entered"),
    pytest.param(_status("CANCELLED"), id="cancelled"),
])
async def test_a_new_lineup_no_longer_due_when_its_turn_comes_is_dropped(
    tmp_path, monkeypatch, meanwhile: Change,
):
    """Round 3, moved a week on, comes to its new start while the queue is stopped at another job, so
    its lineup is asked and waits. Meanwhile results is turned off, or the round is moved a week on
    again, or its last session is entered, or it is cancelled. Once the stopped job is retried the
    lineup is dropped as no longer due: the queue runs on, and the round keeps the lineup it had."""
    league = await _started(tmp_path, monkeypatch)
    await _postponed(league)
    await _oscar_for_max(league)
    holder = await block_queue(league)
    await _new_start_comes(league, monkeypatch)
    assert len(await _lineup_changes(league)) == 1
    await meanwhile(league)

    holder["fail"] = False
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _lineup(league) == FIRST_LINEUP
