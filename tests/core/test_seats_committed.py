"""The seats a save commits, handed to the modules (#840, slice 3).

A save that commits a seat for a driver in a division hands the modules, inside that save, the
season and the seats it committed, as (profile id, division id) pairs, and the queue's clock, so
that attendance can set the total of a driver it sacked and who is seated again. The saves that do
are the mid-season confirmation of placements, `/driver assign` confirmed at once, the confirmed
lines of `/driver assign-bulk`, and `/driver move` into another division. A placement left
uncommitted, and a move within one division, commit no seat in a division and hand nothing.

Each module's part of the save is handed back to it: the audit entries the save writes and the
lines its log line states beneath its own. A recording part stands in for attendance's here, on
the bot the entry point builds; attendance is off, so its own part does nothing.
"""
from __future__ import annotations

import pytest

#: The audit entry the recording part hands back, once for each seat it is handed.
_SEEN = "SEAT_COMMITTED_SEEN"


def _detail(profile_id: int, division_id: int) -> str:
    """The line the recording part states beneath the change's line for one seat."""
    return f"seat committed: profile {profile_id} in division {division_id}"


async def _mid_season_confirmation(tmp_path, monkeypatch):
    """`placing_league`'s season placing drivers mid-season: Max at Ferrari in Pro and Charles at
    McLaren in Am not yet committed. The admin presses ✅ Confirm placements on a mid-season
    `/season placements-review`."""
    from tests.support.season_league import placing_league, post_mid_season_review, press_approve

    league = await placing_league(tmp_path, monkeypatch=monkeypatch)
    _record(league)
    await press_approve(league, await post_mid_season_review(league))
    return league


async def _assign_confirmed_at_once(tmp_path, _monkeypatch):
    """The season is ongoing; Lewis holds a committed seat at Ferrari in Pro. The admin runs
    `/driver assign` of Lewis to McLaren in Am, confirmed at once."""
    from tests.core.test_driver_assign import _ask_assign
    from tests.core.test_driver_move import _ongoing
    from tests.support.season_league import LEWIS

    league = await _ongoing(tmp_path)
    _record(league)
    await _ask_assign(league, LEWIS)
    return league


async def _assign_left_uncommitted(tmp_path, _monkeypatch):
    """The season is ongoing with placements open; Valtteri was approved and never placed. The
    admin runs `/driver assign` of Valtteri to McLaren in Am, which places him uncommitted."""
    from tests.core.test_driver_assign import _ask_assign, _placing
    from tests.core.test_driver_assign_bulk import _placements_open_mid_season

    league = await _placing(tmp_path)
    await _placements_open_mid_season(league)
    _record(league)
    await _ask_assign(league, 106)
    return league


async def _assign_bulk_mixed(tmp_path, _monkeypatch):
    """The season is ongoing with placements open; Lewis holds a committed seat at Ferrari in Pro
    and Valtteri none. The admin pastes Valtteri into Alpine in Pro, placed uncommitted, and Lewis
    into Williams in Am, confirmed at once."""
    from tests.core.test_driver_assign_bulk import _paste, _placements_open_mid_season, _placing_bulk

    league = await _placing_bulk(tmp_path)
    await _placements_open_mid_season(league)
    _record(league)
    await _paste(league, "<@106>, Pro, Alpine\n<@101>, Am, Williams")
    return league


async def _move_to_another_division(tmp_path, _monkeypatch):
    """The season is ongoing; Lewis holds a committed seat at Ferrari in Pro. The admin runs
    `/driver move` of Lewis from Pro into McLaren in Am."""
    from tests.core.test_driver_move import _ask_move, _ongoing
    from tests.support.season_league import LEWIS

    league = await _ongoing(tmp_path)
    _record(league)
    await _ask_move(league, LEWIS)
    return league


async def _move_within_a_division(tmp_path, _monkeypatch):
    """The season is ongoing; Lewis holds a committed seat at Ferrari in Pro, and Alpine in Pro a
    free seat. The admin runs `/driver move` of Lewis from Pro into Alpine in Pro."""
    from tests.core.test_driver_assign import _ongoing_alpine
    from tests.core.test_driver_move import _ask_move
    from tests.support.season_league import LEWIS

    league = await _ongoing_alpine(tmp_path)
    _record(league)
    await _ask_move(league, LEWIS, "Pro", "Alpine", "Pro")
    return league


def _record(league) -> None:
    """Sign a recording part up to the bot's `seats_committed` hook, after attendance's. Each call
    is kept in `league.seats_handed`: the season's id, the seats handed as (profile id, division
    id) pairs, sorted, whether each placement reads committed on the connection handed, and the
    clock handed. It hands back an audit entry and a line for each seat."""
    from leaguebot.core.models.placement import SeatsCommittedPart
    from leaguebot.framework.models.change import AuditRecord

    league.seats_handed = []

    async def _part(db, season_id, seats, *, now):
        pairs = sorted((int(seat.profile_id), int(seat.division_id)) for seat in seats)
        committed = []
        for profile_id, division_id in pairs:
            cursor = await db.execute(
                "SELECT committed FROM driver_season_assignments "
                "WHERE driver_profile_id = ? AND division_id = ?",
                (profile_id, division_id),
            )
            committed.append(bool((await cursor.fetchone())["committed"]))
        league.seats_handed.append((season_id, pairs, committed, now))
        return SeatsCommittedPart(
            audits=tuple(
                AuditRecord(_SEEN, {}, {"profile_id": profile_id}, division_id)
                for profile_id, division_id in pairs
            ),
            details=tuple(_detail(profile_id, division_id) for profile_id, division_id in pairs),
        )

    league.bot.seats_committed.subscribe(_part)


@pytest.mark.xfail(strict=True, reason="#840: no save hands the modules the seats it commits")
@pytest.mark.parametrize(
    "arrange, header, seats",
    [
        pytest.param(
            _mid_season_confirmation, "| /season placements-review | Confirmed",
            [(42, 21), (43, 22)], id="mid-season confirmation",
        ),
        pytest.param(
            _assign_confirmed_at_once, "| /driver assign |", [(41, 22)],
            id="assign confirmed at once",
        ),
        pytest.param(_assign_left_uncommitted, "| /driver assign |", None,
                     id="assign left uncommitted"),
        pytest.param(_assign_bulk_mixed, "| /driver assign-bulk |", [(41, 22)],
                     id="assign-bulk, the confirmed line alone"),
        pytest.param(_move_to_another_division, "| /driver move |", [(41, 22)],
                     id="move to another division"),
        pytest.param(_move_within_a_division, "| /driver move |", None,
                     id="move within a division"),
    ],
)
async def test_a_save_that_seats_a_driver_hands_the_hook_the_seats_it_committed(
    tmp_path, monkeypatch, arrange, header, seats: list[tuple[int, int]] | None,
):
    """Season 3 (id 7) has Pro (21) and Am (22); a driver's profile id is their Discord id less
    60 (Lewis 41, Max 42, Charles 43, Valtteri 46). A recording part stands in for a module's,
    signed up to the hook the bot declares. The change is asked as each case says and the queue
    runs it.

    Where the save commits a seat in a division, the part is called once, inside the save: handed
    season 7, the seats committed, as (profile id, division id), the queue's clock, and a
    connection on which each of those placements already reads committed. The audit entry it hands
    back for each seat is written, on that seat's division, under the member who asked; and the
    line it hands back for each seat stands beneath the change's own success line in the log
    channel. Where the save commits none, the part is never called, no such entry is written, and
    the change's success line carries no such line."""
    from tests.support.change_queue import run_queue
    from tests.support.season_league import ADMIN_ID, SEASON_ID
    from tests.support.settings_league import audit_rows, log_lines

    league = await arrange(tmp_path, monkeypatch)
    await run_queue(league.bot)

    [line] = [each for each in await log_lines(league) if header in each.splitlines()[0]]
    beneath = [row.strip() for row in line.splitlines()[1:]]
    seen = [row for row in await audit_rows(league.db_path) if row["change_type"] == _SEEN]
    if seats is None:
        assert league.seats_handed == []
        assert seen == []
        assert not any(row.startswith("seat committed:") for row in beneath), line
        return
    assert league.seats_handed == [(SEASON_ID, seats, [True] * len(seats), league.clock.now)]
    assert sorted(
        (row["new_value"]["profile_id"], row["division_id"], row["actor_id"]) for row in seen
    ) == [(profile_id, division_id, ADMIN_ID) for profile_id, division_id in seats]
    for profile_id, division_id in seats:
        assert _detail(profile_id, division_id) in beneath, line
