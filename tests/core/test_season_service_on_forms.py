"""The writes of a season's approval and of the two cancellations, on the save they are handed
(#439, slices 4a and 4b).

The approval is one save on the change queue: the sessions of every round, the commitment of the
placements, the points snapshot and the season's move to Ongoing commit together or not at all. So
each of core's three writes has an `_on` form, writing on the connection it is handed and
committing nothing; the queue's step commits once, after the last of them. A round's or a
division's cancellation is one save in the same way, so each has its `_on` form too.

Each test writes, reads the write back on the same connection, and then rolls back: what it finds
afterwards on a fresh connection is what a failure later in the save would leave, which is nothing.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.models.round import Round, RoundFormat, RoundStatus
from leaguebot.core.models.season import (
    ONGOING_STAGES,
    InvalidStageTransition,
    SeasonStage,
    status_of_stage,
)
from leaguebot.core.models.session import SESSIONS_BY_FORMAT

SERVER_ID = 10439
SEASON_ID = 7
DIVISION_ID = 11
ROUND_ID = 21


async def _make_db(tmp_path, *, stage: str = "PLACEMENTS") -> str:
    """Season 3 (id 7) in *stage*, Pro with one round, and two placements not yet committed."""
    db_path = os.path.join(str(tmp_path), "on_forms.db")
    await run_migrations(db_path)
    status = "SETUP" if stage == "PLACEMENTS" else "ACTIVE"
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 900, 100, 101)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status, stage) "
            "VALUES (?, 3, '2026-11-01', ?, ?)",
            (SEASON_ID, status, stage),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id, status) "
            "VALUES (?, ?, 'Pro', 1, 801, 'SETUP')",
            (DIVISION_ID, SEASON_ID),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format) "
            "VALUES (?, ?, 1, '2026-12-01T18:00:00+00:00', 'NORMAL')",
            (ROUND_ID, DIVISION_ID),
        )
        for profile_id, user_id in ((1, "101"), (2, "102")):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'ASSIGNED')",
                (profile_id, user_id),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, committed) VALUES (?, ?, ?, 0)",
                (profile_id, SEASON_ID, DIVISION_ID),
            )
        await db.commit()
    return db_path


async def _session_types(db, round_id: int = ROUND_ID) -> list[str]:
    cursor = await db.execute(
        "SELECT session_type FROM sessions WHERE round_id = ? ORDER BY id", (round_id,)
    )
    return [row["session_type"] for row in await cursor.fetchall()]


async def _committed(db) -> list[int]:
    cursor = await db.execute(
        "SELECT committed FROM driver_season_assignments WHERE season_id = ? "
        "ORDER BY driver_profile_id",
        (SEASON_ID,),
    )
    return [row["committed"] for row in await cursor.fetchall()]


async def _season(db) -> tuple[str, str]:
    cursor = await db.execute("SELECT status, stage FROM seasons WHERE id = ?", (SEASON_ID,))
    row = await cursor.fetchone()
    return row["status"], row["stage"]


async def test_sessions_are_replaced_not_added_on_the_save_handed(tmp_path):
    """Round 1 already holds a sprint's sessions, left by an earlier save. Making its sessions
    for a normal round, twice, on one connection leaves the normal round's set once; and nothing
    of it outlasts a rollback."""
    from leaguebot.core.services.seasons.season_service import create_sessions_for_round_on

    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        for session_type in SESSIONS_BY_FORMAT[RoundFormat.SPRINT]:
            await db.execute(
                "INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
                (ROUND_ID, session_type.value),
            )
        await db.commit()

    expected = [st.value for st in SESSIONS_BY_FORMAT[RoundFormat.NORMAL]]
    async with get_connection(db_path) as db:
        await create_sessions_for_round_on(db, ROUND_ID, RoundFormat.NORMAL)
        await create_sessions_for_round_on(db, ROUND_ID, RoundFormat.NORMAL)
        assert await _session_types(db) == expected
        await db.rollback()

    async with get_connection(db_path) as db:
        assert await _session_types(db) == [
            st.value for st in SESSIONS_BY_FORMAT[RoundFormat.SPRINT]
        ], "nothing is committed: the save's own commit is the queue's"


async def test_placements_are_committed_on_the_save_handed(tmp_path):
    """Liam and Marco are placed in Pro, neither committed. Committing the season's placements on
    a connection marks both committed and answers 2; nothing of it outlasts a rollback."""
    from leaguebot.core.services.seasons.season_service import commit_placements_on

    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        assert await commit_placements_on(db, SEASON_ID) == 2
        assert await _committed(db) == [1, 1]
        await db.rollback()

    async with get_connection(db_path) as db:
        assert await _committed(db) == [0, 0]


@pytest.mark.parametrize(
    "stage,moves",
    [
        pytest.param("PLACEMENTS", True, id="in placements"),
        pytest.param("ONGOING", False, id="already ongoing"),
    ],
)
async def test_the_season_moves_to_ongoing_only_from_placements(tmp_path, stage, moves):
    """A season in Placements moves to Ongoing, its divisions active with it, and the call
    answers True; a season already Ongoing is left as it is and the call answers False. Nothing
    of it outlasts a rollback."""
    from leaguebot.core.services.seasons.season_service import transition_to_active_on

    db_path = await _make_db(tmp_path, stage=stage)
    async with get_connection(db_path) as db:
        before = await _season(db)
        assert await transition_to_active_on(db, SEASON_ID) is moves
        assert await _season(db) == ("ACTIVE", "ONGOING")
        cursor = await db.execute("SELECT status FROM divisions WHERE id = ?", (DIVISION_ID,))
        division_status = (await cursor.fetchone())["status"]
        assert division_status == ("ACTIVE" if moves else "SETUP")
        await db.rollback()

    async with get_connection(db_path) as db:
        assert await _season(db) == before


# The round and division cancels (#439, slice 4b) -------------------------------------------------

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
ACTOR = {"actor_id": 77, "actor_name": "Admin", "now": NOW}


async def _ongoing_db(tmp_path, statuses, *, season_status: str = "ACTIVE") -> str:
    """Season 3 (id 7) ongoing, Pro (id 11) active alone, its rounds 1, 2, … (ids 21, 22, …) in
    *statuses*, in order. A season given as archived (`COMPLETED` or `CANCELLED`) carries that
    status as its stage too, as the schema requires of an archived season."""
    db_path = os.path.join(str(tmp_path), "cancel_on_forms.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 900, 100, 101)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status, stage) "
            "VALUES (?, 3, '2026-11-01', ?, ?)",
            (SEASON_ID, season_status,
             "ONGOING" if season_status == "ACTIVE" else season_status),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id, status) "
            "VALUES (?, ?, 'Pro', 1, 801, 'ACTIVE')",
            (DIVISION_ID, SEASON_ID),
        )
        for number, status in enumerate(statuses, start=1):
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, scheduled_at, format, "
                "status) VALUES (?, ?, ?, '2026-12-01T18:00:00+00:00', 'NORMAL', ?)",
                (ROUND_ID + number - 1, DIVISION_ID, number, status),
            )
        await db.commit()
    return db_path


async def _round_statuses(db) -> list[str]:
    cursor = await db.execute(
        "SELECT status FROM rounds WHERE division_id = ? ORDER BY round_number", (DIVISION_ID,)
    )
    return [row["status"] for row in await cursor.fetchall()]


async def _division_status(db) -> str:
    cursor = await db.execute("SELECT status FROM divisions WHERE id = ?", (DIVISION_ID,))
    return (await cursor.fetchone())["status"]



async def _round_audits(db) -> list[tuple[str, str]]:
    cursor = await db.execute(
        "SELECT old_value, new_value FROM audit_entries WHERE change_type = 'round.status' "
        "ORDER BY id"
    )
    return [(row["old_value"], row["new_value"]) for row in await cursor.fetchall()]


async def test_a_round_is_cancelled_on_the_save_handed_and_gives_its_old_status(tmp_path):
    """Pro's round 1 is final, round 2 waits for its results (no submission open) and round 3 is
    not run. Cancelling round 2 on a connection answers the status it was cancelled from,
    AWAITING_RESULTS; it reads CANCELLED there, with one round.status audit from AWAITING_RESULTS
    to CANCELLED, and Pro stays active, round 3 being still to run. Nothing of it outlasts a
    rollback."""
    from leaguebot.core.services.seasons.season_service import cancel_round_on

    db_path = await _ongoing_db(tmp_path, ("FINAL", "AWAITING_RESULTS", "NOT_RUN"))
    async with get_connection(db_path) as db:
        assert await cancel_round_on(db, ROUND_ID + 1, **ACTOR) == "AWAITING_RESULTS"
        assert await _round_statuses(db) == ["FINAL", "CANCELLED", "NOT_RUN"]
        assert await _round_audits(db) == [('"AWAITING_RESULTS"', '"CANCELLED"')]
        assert await _division_status(db) == "ACTIVE"
        await db.rollback()

    async with get_connection(db_path) as db:
        assert await _round_statuses(db) == ["FINAL", "AWAITING_RESULTS", "NOT_RUN"]
        assert await _round_audits(db) == []


@pytest.mark.parametrize(
    "status,season_status",
    [
        pytest.param("CANCELLED", "ACTIVE", id="already cancelled"),
        pytest.param("AWAITING_REPORT_VERDICTS", "ACTIVE", id="results entered"),
        pytest.param("FINAL", "ACTIVE", id="final"),
        pytest.param("NOT_RUN", "COMPLETED", id="completed season"),
        pytest.param("NOT_RUN", "CANCELLED", id="cancelled season"),
    ],
)
async def test_a_round_no_longer_cancellable_is_left_and_gives_none(
    tmp_path, status, season_status
):
    """Pro's round 1 stands in a state it may not be cancelled from: already cancelled, its
    results entered, final, or not run in a season since archived, as completed or cancelled.
    Cancelling it on a connection answers None and writes nothing: the round keeps its status
    and no audit of any kind is written. An archived season is the championship's record; a
    round inside it cannot be called off after the fact."""
    from leaguebot.core.services.seasons.season_service import cancel_round_on

    db_path = await _ongoing_db(tmp_path, (status, "NOT_RUN"), season_status=season_status)
    async with get_connection(db_path) as db:
        assert await cancel_round_on(db, ROUND_ID, **ACTOR) is None
        assert await _round_statuses(db) == [status, "NOT_RUN"]
        assert await _round_audits(db) == []
        cursor = await db.execute("SELECT COUNT(*) AS n FROM audit_entries")
        assert (await cursor.fetchone())["n"] == 0


async def test_cancelling_the_last_round_finishes_the_division_and_moves_the_season_on_in_the_same_save(
    tmp_path,
):
    """Pro, the season's only division, has round 1 final and round 2 not run. Cancelling round 2
    on a connection finishes Pro and moves the season to Pending completion on that same
    connection; a rollback leaves Pro active and the season ongoing."""
    from leaguebot.core.services.seasons.season_service import cancel_round_on

    db_path = await _ongoing_db(tmp_path, ("FINAL", "NOT_RUN"))
    async with get_connection(db_path) as db:
        assert await cancel_round_on(db, ROUND_ID + 1, **ACTOR) == "NOT_RUN"
        assert await _division_status(db) == "FINISHED"
        assert await _season(db) == ("ACTIVE", "PENDING_COMPLETION")
        await db.rollback()

    async with get_connection(db_path) as db:
        assert await _division_status(db) == "ACTIVE"
        assert await _season(db) == ("ACTIVE", "ONGOING")


@pytest.mark.parametrize(
    "statuses",
    [
        pytest.param(("FINAL", "AWAITING_RESULTS", "NOT_RUN"), id="three rounds"),
        pytest.param(("FINAL", "NOT_RUN"), id="two rounds"),
    ],
)
async def test_a_division_is_cancelled_on_the_save_handed(tmp_path, statuses):
    """Pro's round 1 is final and its later rounds wait for their results or are not run: with
    three rounds, round 2 waits for its results and round 3 is not run; with two, round 2 is not
    run. Cancelling Pro on a connection answers the ids of the rounds it called off, every one
    but round 1; Pro and those rounds read CANCELLED there, round 1 stays final, and each round
    called off is audited from the status it was cancelled from. Pro is the season's last
    running division, yet the `_on` form alone leaves the season ongoing: moving it on is the
    division change's save's, and `/season cancel`'s cascade, which shares the form, must never
    leave the season it cancels at Pending completion. Nothing of it outlasts a rollback."""
    from leaguebot.core.services.seasons.season_service import cancel_division_on

    db_path = await _ongoing_db(tmp_path, statuses)
    later = range(1, len(statuses))
    async with get_connection(db_path) as db:
        assert await cancel_division_on(db, DIVISION_ID, **ACTOR) == [ROUND_ID + n for n in later]
        assert await _division_status(db) == "CANCELLED"
        assert await _round_statuses(db) == ["FINAL"] + ["CANCELLED"] * len(later)
        assert await _round_audits(db) == [
            (f'"{statuses[n]}"', '"CANCELLED"') for n in later
        ]
        assert await _season(db) == ("ACTIVE", "ONGOING")
        await db.rollback()

    async with get_connection(db_path) as db:
        assert await _division_status(db) == "ACTIVE"
        assert await _round_statuses(db) == list(statuses)
        assert await _round_audits(db) == []


async def _round_numbers(db) -> dict[int, int]:
    cursor = await db.execute(
        "SELECT id, round_number FROM rounds WHERE division_id = ?", (DIVISION_ID,)
    )
    return {row["id"]: row["round_number"] for row in await cursor.fetchall()}


async def test_renumbering_on_the_connection_handed_commits_nothing(tmp_path):
    """Pro's rounds 1, 2 and 3 (ids 21, 22, 23) are not run, and round 1 has been moved after
    round 3. Renumbering Pro on a connection numbers them by date: round 2 becomes 1, round 3
    becomes 2 and the moved round 3. Nothing of it outlasts a rollback."""
    from leaguebot.core.services.seasons.season_service import renumber_rounds_on

    db_path = await _ongoing_db(tmp_path, ("NOT_RUN", "NOT_RUN", "NOT_RUN"))
    async with get_connection(db_path) as db:
        for round_id, moment in (
            (ROUND_ID, "2026-12-20T18:00:00+00:00"),
            (ROUND_ID + 1, "2026-12-06T18:00:00+00:00"),
            (ROUND_ID + 2, "2026-12-13T18:00:00+00:00"),
        ):
            await db.execute(
                "UPDATE rounds SET scheduled_at = ? WHERE id = ?", (moment, round_id)
            )
        await db.commit()

    async with get_connection(db_path) as db:
        await renumber_rounds_on(db, DIVISION_ID)
        assert await _round_numbers(db) == {ROUND_ID: 3, ROUND_ID + 1: 1, ROUND_ID + 2: 2}
        await db.rollback()

    async with get_connection(db_path) as db:
        assert await _round_numbers(db) == {ROUND_ID: 1, ROUND_ID + 1: 2, ROUND_ID + 2: 3}


async def test_a_cancelled_round_is_numbered_before_a_round_sharing_its_moment(tmp_path):
    """Pro's round 1 (id 21) is not run and round 2 (id 22) is cancelled, both at 18:00 on 13
    December; round 3 (id 23) is not run, a week later. Renumbering Pro numbers the cancelled
    round first at the moment they share: it becomes round 1, the round still to be run round 2,
    and round 3 stays round 3."""
    from leaguebot.core.services.seasons.season_service import renumber_rounds_on

    db_path = await _ongoing_db(tmp_path, ("NOT_RUN", "CANCELLED", "NOT_RUN"))
    async with get_connection(db_path) as db:
        for round_id, moment in (
            (ROUND_ID, "2026-12-13T18:00:00+00:00"),
            (ROUND_ID + 1, "2026-12-13T18:00:00+00:00"),
            (ROUND_ID + 2, "2026-12-20T18:00:00+00:00"),
        ):
            await db.execute(
                "UPDATE rounds SET scheduled_at = ? WHERE id = ?", (moment, round_id)
            )
        await renumber_rounds_on(db, DIVISION_ID)
        assert await _round_numbers(db) == {ROUND_ID: 2, ROUND_ID + 1: 1, ROUND_ID + 2: 3}


def test_round_holding_skips_a_cancelled_round_and_the_round_itself():
    """Three rounds of Pro at 18:00 UTC on 13 December: round 1 cancelled (id 21), round 2 not run
    (id 22), and round 3 not run (id 23), the round being moved. Asked who holds that moment, the
    judge passes over the cancelled round and names round 2, whether it is asked in UTC or as
    19:00 at +01:00; asked other than round 2, it names round 3; asked other than round 3 with
    round 2 cancelled too, it names nobody, a cancelled round never holding a moment."""
    from leaguebot.core.services.seasons.season_service import round_holding

    moment = datetime(2026, 12, 13, 18, 0, tzinfo=timezone.utc)

    def _at(round_id: int, number: int, status: RoundStatus) -> Round:
        return Round(
            id=round_id, division_id=DIVISION_ID, round_number=number,
            format=RoundFormat.NORMAL, track_name=None, scheduled_at=moment,
            status=status.value,
        )

    cancelled = _at(ROUND_ID, 1, RoundStatus.CANCELLED)
    live = _at(ROUND_ID + 1, 2, RoundStatus.NOT_RUN)
    moved = _at(ROUND_ID + 2, 3, RoundStatus.NOT_RUN)
    rounds = [cancelled, live, moved]
    at_plus_one = moment.astimezone(timezone(timedelta(hours=1)))

    assert round_holding(rounds, moment, other_than=moved) is live
    assert round_holding(rounds, at_plus_one, other_than=moved) is live
    assert round_holding(rounds, moment, other_than=live) is moved
    assert round_holding(
        [cancelled, _at(ROUND_ID + 1, 2, RoundStatus.CANCELLED), moved], moment,
        other_than=moved,
    ) is None


# ---------------------------------------------------------------------------
# A season's end (#439, slice 5)
#
# A season's completion, cancellation and abort are changes on the queue: each writes its record
# in one save, so every write it makes has a form taking the save's connection and committing
# nothing. As above, each test reads its writes back on the connection, then rolls it back and
# finds nothing written.
# ---------------------------------------------------------------------------

ACTOR_ID = 999
ACTOR_NAME = "Race Director"

# The moment the season's end is recorded at, pinned.
END_NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


async def _end_seed(
    db_path, *, season_status="ACTIVE", stage=None, divisions=(("Div A", "ACTIVE"),)
):
    """One season of *season_status*, at *stage* or the one the status defaults to, with
    *divisions*, each (name, status) holding two rounds not yet run. Returns
    (season_id, {name: (division_id, [round_ids])})."""
    await run_migrations(db_path)
    built: dict[str, tuple[int, list[int]]] = {}
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, manager_role_id, interaction_channel_id, log_channel_id) "
            "VALUES (?, 100, 200, 300)",
            (SERVER_ID,),
        )
        # A season set up has no number yet: it takes one when its placements are confirmed.
        number = 0 if season_status == "SETUP" else 1
        cur = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number, stage) "
            "VALUES ('2026-01-01', ?, ?, ?)",
            (season_status, number, stage),
        )
        season_id = cur.lastrowid
        for tier, (name, status) in enumerate(divisions, start=1):
            cur = await db.execute(
                "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id, "
                "status, tier) VALUES (?, ?, ?, ?, ?, ?)",
                (season_id, name, 10 + tier, 20 + tier, status, tier),
            )
            division_id = cur.lastrowid
            round_ids = []
            for i in (1, 2):
                cur = await db.execute(
                    "INSERT INTO rounds (division_id, round_number, track_name, scheduled_at, "
                    "format) VALUES (?, ?, 'Bahrain', ?, 'NORMAL')",
                    (division_id, i, f"2026-0{i + 3}-01T12:00:00+00:00"),
                )
                round_ids.append(cur.lastrowid)
            built[name] = (division_id, round_ids)
        await db.commit()
    return season_id, built


async def _one(db, sql, *args):
    cur = await db.execute(sql, args)
    return await cur.fetchone()


async def _season_status(db, season_id):
    return (await _one(db, "SELECT status FROM seasons WHERE id = ?", season_id))["status"]


async def _season_stage(db, season_id):
    return (await _one(db, "SELECT stage FROM seasons WHERE id = ?", season_id))["stage"]


async def _statuses(db, table, ids):
    marks = ",".join("?" * len(ids))
    cur = await db.execute(f"SELECT id, status FROM {table} WHERE id IN ({marks})", ids)
    return {row["id"]: row["status"] for row in await cur.fetchall()}


# ---------------------------------------------------------------------------
# The completion
# ---------------------------------------------------------------------------


async def test_a_season_is_completed_on_the_save_handed(tmp_path) -> None:
    from leaguebot.core.services.seasons.season_service import complete_season_on

    db_path = str(tmp_path / "bot.db")
    season_id, _ = await _end_seed(db_path, stage="PENDING_COMPLETION")

    async with get_connection(db_path) as db:
        await complete_season_on(db, season_id)
        assert await _season_status(db, season_id) == "COMPLETED"
        assert await _season_stage(db, season_id) == "COMPLETED"
        await db.rollback()
        assert await _season_status(db, season_id) == "ACTIVE"


@pytest.mark.parametrize(
    "stage", sorted(set(SeasonStage) - {SeasonStage.PENDING_COMPLETION}), ids=lambda s: s.value
)
async def test_a_season_not_pending_completion_is_not_completed(tmp_path, stage) -> None:
    """Completed is reached only from Pending completion. From any other stage the write raises,
    so that the save holding it is undone, and the season is left where it stood."""
    from leaguebot.core.services.seasons.season_service import complete_season_on

    db_path = str(tmp_path / "bot.db")
    status = status_of_stage(stage).value
    season_id, _ = await _end_seed(db_path, season_status=status, stage=stage.value)

    async with get_connection(db_path) as db:
        with pytest.raises(InvalidStageTransition):
            await complete_season_on(db, season_id)
        assert await _season_status(db, season_id) == status
        assert await _season_stage(db, season_id) == stage.value


ROUNDS_OUTSTANDING = (
    "❌ Cannot complete season — the following rounds are not yet finalised:\n"
    "- Div A — Round 2 (Bahrain)"
)
DIVISION_IN_SETUP = (
    "❌ Cannot complete season — no round is outstanding, but these divisions have not "
    "finished: **Div B**. Cancel a division that will never run, or report this."
)


@pytest.mark.parametrize(
    "case, expected",
    [
        ("rounds outstanding", ROUNDS_OUTSTANDING),
        ("a division in setup", DIVISION_IN_SETUP),
        ("none", None),
    ],
    ids=["rounds outstanding", "a division in setup", "none"],
)
async def test_the_completion_refusal_is_read_on_the_save_handed(tmp_path, case, expected) -> None:
    """Div A runs two rounds and Div B, set up and never run, holds none of its own. Each case
    makes its decisive writes on the save, uncommitted, so only a read on that save sees them.
    An ACTIVE division with nothing outstanding refuses nothing: the completion finishes it."""
    from leaguebot.core.services.seasons.season_service import completion_refusal_on

    db_path = str(tmp_path / "bot.db")
    season_id, built = await _end_seed(
        db_path, divisions=(("Div A", "ACTIVE"), ("Div B", "SETUP"))
    )
    (_, (r1, r2)) = built["Div A"]
    (div_b, b_rounds) = built["Div B"]

    async with get_connection(db_path) as db:
        await db.execute(
            f"DELETE FROM rounds WHERE id IN ({','.join('?' * len(b_rounds))})", b_rounds
        )
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (r1,))
        if case != "rounds outstanding":
            await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (r2,))
        if case == "none":
            await db.execute("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", (div_b,))

        assert await completion_refusal_on(db, season_id) == expected
        await db.rollback()


# ---------------------------------------------------------------------------
# The cancellation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stage", sorted(ONGOING_STAGES), ids=lambda s: s.value)
async def test_a_season_is_marked_cancelled_on_the_save_handed_and_nothing_else(
    tmp_path, stage
) -> None:
    from leaguebot.core.services.seasons.season_service import cancel_season_on

    db_path = str(tmp_path / "bot.db")
    season_id, built = await _end_seed(db_path, stage=stage.value)
    division_id, round_ids = built["Div A"]

    async with get_connection(db_path) as db:
        await cancel_season_on(db, season_id)
        assert await _season_status(db, season_id) == "CANCELLED"
        assert await _season_stage(db, season_id) == "CANCELLED"
        assert await _statuses(db, "divisions", [division_id]) == {division_id: "ACTIVE"}
        assert await _statuses(db, "rounds", round_ids) == {r: "NOT_RUN" for r in round_ids}
        await db.rollback()
        assert await _season_status(db, season_id) == "ACTIVE"


@pytest.mark.parametrize(
    "stage", sorted(set(SeasonStage) - ONGOING_STAGES), ids=lambda s: s.value
)
async def test_a_season_not_ongoing_is_not_marked_cancelled(tmp_path, stage) -> None:
    """Cancelled is reached only from the three ongoing stages. From any other, Pending completion
    among them, the write raises and the season is left where it stood."""
    from leaguebot.core.services.seasons.season_service import cancel_season_on

    db_path = str(tmp_path / "bot.db")
    status = status_of_stage(stage).value
    season_id, _ = await _end_seed(db_path, season_status=status, stage=stage.value)

    async with get_connection(db_path) as db:
        with pytest.raises(InvalidStageTransition):
            await cancel_season_on(db, season_id)
        assert await _season_status(db, season_id) == status
        assert await _season_stage(db, season_id) == stage.value


async def test_a_season_s_divisions_are_cancelled_on_the_save_handed_leaving_its_row(
    tmp_path,
) -> None:
    """Pro runs two rounds, the first raced and final; Am was cancelled before. Only Pro is
    cancelled, with its round not yet run; the season's row is the cancellation's last save's."""
    from leaguebot.core.services.seasons.season_service import cancel_season_divisions_on

    db_path = str(tmp_path / "bot.db")
    season_id, built = await _end_seed(
        db_path, divisions=(("Pro", "ACTIVE"), ("Am", "CANCELLED"))
    )
    pro, (raced, unraced) = built["Pro"]
    am, am_rounds = built["Am"]

    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (raced,))
        await db.commit()

        called_off = await cancel_season_divisions_on(
            db, season_id, actor_id=ACTOR_ID, actor_name=ACTOR_NAME, now=END_NOW
        )

        assert called_off == {pro: [unraced]}
        assert await _statuses(db, "divisions", [pro, am]) == {pro: "CANCELLED", am: "CANCELLED"}
        assert await _statuses(db, "rounds", [raced, unraced]) == {
            raced: "FINAL",
            unraced: "CANCELLED",
        }
        assert await _season_status(db, season_id) == "ACTIVE"
        await db.rollback()
        assert await _statuses(db, "divisions", [pro]) == {pro: "ACTIVE"}
        assert await _statuses(db, "rounds", [unraced]) == {unraced: "NOT_RUN"}


async def test_raced_rounds_are_closed_on_the_save_handed(tmp_path) -> None:
    """Round 1 is awaiting its report verdicts, round 2 not yet run. Round 1 is made final and
    audited at the moment handed, and handed alone to the hook a round made final calls, once, on
    the save's connection; round 2 is left to the divisions' cancellation, and never handed."""
    from leaguebot.core.services.seasons.season_service import close_raced_rounds_on
    from tests.support.final_hook import recording_hook

    db_path = str(tmp_path / "bot.db")
    season_id, built = await _end_seed(db_path)
    division_id, (awaiting, unraced) = built["Div A"]
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?", (awaiting,)
        )
        await db.commit()

    hook, handed = recording_hook()
    async with get_connection(db_path) as db:
        closed = await close_raced_rounds_on(
            db, season_id, actor_id=ACTOR_ID, actor_name=ACTOR_NAME, now=END_NOW,
            rounds_made_final=hook,
        )

        assert closed == [awaiting]
        assert handed == [(db, [awaiting])]
        assert await _statuses(db, "rounds", [awaiting, unraced]) == {
            awaiting: "FINAL",
            unraced: "NOT_RUN",
        }
        audit = await _one(
            db,
            "SELECT actor_id, division_id, old_value, new_value, timestamp FROM audit_entries "
            "WHERE change_type = 'round.status'",
        )
        assert dict(audit) == {
            "actor_id": ACTOR_ID,
            "division_id": division_id,
            "old_value": '"AWAITING_REPORT_VERDICTS"',
            "new_value": '"FINAL"',
            "timestamp": END_NOW.isoformat(),
        }
        await db.rollback()
        assert await _statuses(db, "rounds", [awaiting]) == {awaiting: "AWAITING_REPORT_VERDICTS"}


async def test_uncommitted_placements_are_discarded_on_the_save_handed(tmp_path) -> None:
    """Driver 1 holds a committed seat, driver 2 one placed but not yet committed. Driver 2's
    placement goes and their seat is freed; driver 1's stands."""
    from leaguebot.core.services.seasons.season_service import discard_uncommitted_placements_on

    db_path = str(tmp_path / "bot.db")
    season_id, built = await _end_seed(db_path)
    division_id, _ = built["Div A"]
    async with get_connection(db_path) as db:
        cur = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name) VALUES (?, 'ALP', 'Alpha')",
            (division_id,),
        )
        team = cur.lastrowid
        for profile, committed in ((1, 1), (2, 0)):
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, 'ASSIGNED')",
                (profile, str(100 + profile)),
            )
            cur = await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
                "VALUES (?, ?, ?)",
                (team, profile, profile),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments "
                "(driver_profile_id, season_id, division_id, team_seat_id, committed) "
                "VALUES (?, ?, ?, ?, ?)",
                (profile, season_id, division_id, cur.lastrowid, committed),
            )
        await db.commit()

    async def _held(db):
        cur = await db.execute(
            "SELECT driver_profile_id FROM team_seats WHERE driver_profile_id IS NOT NULL "
            "ORDER BY driver_profile_id"
        )
        return [row[0] for row in await cur.fetchall()]

    async def _placed(db):
        cur = await db.execute(
            "SELECT driver_profile_id FROM driver_season_assignments ORDER BY driver_profile_id"
        )
        return [row[0] for row in await cur.fetchall()]

    async with get_connection(db_path) as db:
        assert await discard_uncommitted_placements_on(db, season_id) == 1
        assert await _held(db) == [1]
        assert await _placed(db) == [1]
        await db.rollback()
        assert await _held(db) == [1, 2]
        assert await _placed(db) == [1, 2]


# ---------------------------------------------------------------------------
# The abort
# ---------------------------------------------------------------------------


async def test_a_season_is_deleted_on_the_save_handed_and_nothing_committed(tmp_path) -> None:
    """A season being set up, its division and its rounds, deleted on the save with the delete
    hooks the builder makes; rolled back, every row of it is still there."""
    from leaguebot.core.services.seasons.season_service import SeasonService
    from tests.support.delete_hooks import SEASON_HOOKS, delete_hooks

    db_path = str(tmp_path / "bot.db")
    season_id, built = await _end_seed(
        db_path, season_status="SETUP", divisions=(("Pro", "SETUP"),)
    )
    division_id, round_ids = built["Pro"]

    async def _left(db):
        return (
            await _one(db, "SELECT COUNT(*) FROM seasons WHERE id = ?", season_id),
            await _one(db, "SELECT COUNT(*) FROM divisions WHERE id = ?", division_id),
            await _one(db, "SELECT COUNT(*) FROM rounds WHERE division_id = ?", division_id),
        )

    async with get_connection(db_path) as db:
        await SeasonService.delete_season(db, season_id, **delete_hooks(*SEASON_HOOKS))
        assert [row[0] for row in await _left(db)] == [0, 0, 0]
        await db.rollback()
        assert [row[0] for row in await _left(db)] == [1, 1, len(round_ids)]


# A round whose every session was entered as not held (#439, slice 8, Part E) -------------------

async def _not_held(db) -> list[int]:
    cursor = await db.execute(
        "SELECT not_held FROM rounds WHERE division_id = ? ORDER BY round_number", (DIVISION_ID,)
    )
    return [row["not_held"] for row in await cursor.fetchall()]


def _notices_hook() -> tuple[Any, list[tuple[Any, ...]], Any]:
    """A hook with one subscriber of the test's own, as `cancellation_notices` is made: it records
    what it is handed (the connection, the scope, the round's target, and what it is handed by
    keyword: the moment it judges at) and hands back one module's notice of its own. Returns the
    hook, the record, and that notice."""
    from leaguebot.core.models.cancellation import CancellationNotices
    from leaguebot.framework.models.change import PlannedStep
    from leaguebot.framework.utils.hooks import AwaitedHook

    planned = CancellationNotices(steps=(PlannedStep("notify_test", {"round": 1}),))
    handed: list[tuple[Any, ...]] = []

    async def subscriber(db: Any, scope: str, target: dict[str, Any], **by_keyword: Any) -> Any:
        handed.append((db, scope, dict(target), by_keyword))
        return planned

    hook = AwaitedHook()
    hook.subscribe(subscriber)
    return hook, handed, planned


@pytest.mark.parametrize(
    "statuses,ended,moves",
    [
        pytest.param(("AWAITING_RESULTS", "NOT_RUN"), 0, True, id="awaiting results"),
        pytest.param(("AWAITING_REPORT_VERDICTS", "NOT_RUN"), 0, True,
                     id="awaiting report verdicts"),
        pytest.param(("NOT_RUN", "NOT_RUN"), 0, False, id="not run"),
        pytest.param(("AWAITING_APPEAL_VERDICTS", "NOT_RUN"), 0, False,
                     id="awaiting appeal verdicts"),
        pytest.param(("FINAL", "NOT_RUN"), 0, False, id="final"),
        pytest.param(("CANCELLED", "NOT_RUN"), 0, False, id="already cancelled"),
        pytest.param(("FINAL", "AWAITING_RESULTS", "NOT_RUN"), 1, True,
                     id="the middle of three rounds"),
    ],
)
async def test_end_round_not_held_on_moves_only_a_round_awaiting_results_or_report_verdicts(
    tmp_path, statuses, ended, moves
):
    """Pro's rounds stand in *statuses*, the last not run. Ending the round at *ended* as not held
    moves it to CANCELLED, marked not held and audited, only where it awaited its results (a
    first submission) or its report verdicts (a resubmission), answering that status, every
    other round untouched and unmarked, and Pro stays active, its last round being still to run.
    Ending the middle of three rounds, round 1 final, marks that round alone. Where it moves the
    round it calls the notices hook it is handed once, on its own connection, for the round scope
    and the round (its id and number, Pro's id and name, the season's id and number, and its
    track), handing it the moment the round is ended at as `now`, and answers what the hook's subscribers planned beside the status and that same target.
    From any other status it answers None, writes nothing and calls no subscriber: the round keeps
    its status, unmarked, and no audit is written."""
    from leaguebot.core.services.seasons.season_service import end_round_not_held_on

    hook, handed, planned = _notices_hook()
    db_path = await _ongoing_db(tmp_path, statuses)
    async with get_connection(db_path) as db:
        answer = await end_round_not_held_on(
            db, ROUND_ID + ended, cancellation_notices=hook, **ACTOR
        )
        if moves:
            assert answer is not None
            assert answer.previous == statuses[ended]
            assert answer.notices == [planned]
            assert handed == [(db, "round", {
                "round_id": ROUND_ID + ended, "division_id": DIVISION_ID, "division_name": "Pro",
                "season_id": SEASON_ID, "season_number": 3, "round_number": ended + 1,
                "track_name": None,
            }, {"now": NOW})]
            assert answer.target == handed[0][2], "the round's target, handed back"
            assert await _round_statuses(db) == [
                "CANCELLED" if n == ended else status for n, status in enumerate(statuses)
            ]
            assert await _not_held(db) == [int(n == ended) for n in range(len(statuses))]
            assert await _round_audits(db) == [(f'"{statuses[ended]}"', '"CANCELLED"')]
            assert await _division_status(db) == "ACTIVE", "the last round is still to run"
        else:
            assert answer is None
            assert handed == []
            assert await _round_statuses(db) == list(statuses)
            assert await _not_held(db) == [0] * len(statuses)
            assert await _round_audits(db) == []


async def test_end_round_not_held_on_commits_nothing(tmp_path):
    """Pro, the season's only division, has round 1 final and round 2 awaiting its report verdicts.
    Ending round 2 as not held on a connection, its notices hook signed up to by nobody, finishes
    Pro and moves the season to Pending completion on that same connection, answering the status
    it ended from and no notices; a rollback leaves round 2 awaiting its verdicts and unmarked, no
    audit, Pro active and the season ongoing."""
    from leaguebot.core.services.seasons.season_service import end_round_not_held_on
    from leaguebot.framework.utils.hooks import AwaitedHook

    db_path = await _ongoing_db(tmp_path, ("FINAL", "AWAITING_REPORT_VERDICTS"))
    async with get_connection(db_path) as db:
        answer = await end_round_not_held_on(
            db, ROUND_ID + 1, cancellation_notices=AwaitedHook(), **ACTOR
        )
        assert answer is not None
        assert (answer.previous, answer.notices) == ("AWAITING_REPORT_VERDICTS", [])
        assert await _division_status(db) == "FINISHED"
        assert await _season(db) == ("ACTIVE", "PENDING_COMPLETION")
        await db.rollback()

    async with get_connection(db_path) as db:
        assert await _round_statuses(db) == ["FINAL", "AWAITING_REPORT_VERDICTS"]
        assert await _not_held(db) == [0, 0]
        assert await _round_audits(db) == []
        assert await _division_status(db) == "ACTIVE"
        assert await _season(db) == ("ACTIVE", "ONGOING")
