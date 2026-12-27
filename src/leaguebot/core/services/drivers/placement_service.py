"""PlacementService — the seats: a driver assigned, moved, unassigned, released and sacked, and the
judges of each.

It is handed what it does not own, by the builder: the template capacity service that tells whether
the image templates could draw a seat (`TemplateCapacityService`) and the team-role service that
reads a team's role (`TeamRoleService`); its own queries join `team_role_configs` for the roles a
driver's placements carry, and read the driver role from the settings row. A change that moves a
seat names the divisions whose lineup is owed and the roles to give or take; it posts no lineup
(`LineupPoster`), and the change queue's jobs give and take the roles.
`revoke_all_placement_roles` takes a
member's placement roles itself, through the team-role service's logging helpers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection, sole_row
from leaguebot.core.models.driver_profile import DriverState
from leaguebot.framework.models.refusal import Refused
from leaguebot.framework.services.queue.audit_service import record_change_on
from leaguebot.core.services.drivers.driver_service import write_transition
from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.core.services.drivers.team_service import team_order_key
from leaguebot.core.services.drivers.template_capacity_service import SeatsAhead, TemplateCapacityService


@dataclass
class SackSaved:
    """A sack written on the caller's save, and what is left for a job of its own to do.

    *divisions* are those the driver left, whose lineups the caller asks for. *revoke_role_ids*
    are every role the driver's placements entitled them to, read before the placements were
    removed (the driver role included), for the job that takes them back; empty for a test
    driver, who holds none. *user_id* is the driver's Discord account. *audit* is the old and new
    value of the `DRIVER_SACK` audit entry, for the caller to write.
    """

    divisions: list[int]
    revoke_role_ids: list[int]
    user_id: int
    is_test_driver: bool
    audit: dict


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def holds_confirmed_seat_on(
    db: aiosqlite.Connection, *, driver_profile_id: int, season_id: int
) -> bool:
    """Whether the driver holds a confirmed placement in the season, read on *db*."""
    cursor = await db.execute(
        "SELECT 1 FROM driver_season_assignments "
        "WHERE driver_profile_id = ? AND season_id = ? AND committed = 1 LIMIT 1",
        (driver_profile_id, season_id),
    )
    return await cursor.fetchone() is not None


async def uncommitted_placements_on(db: aiosqlite.Connection, season_id: int) -> list[dict]:
    """Every placement of *season_id* not yet committed, ordered by the division's tier, then by
    team (`team_order_key`, a placement with no seat first), then by driver, read on *db* so that
    a save sees the placements it has written and not yet committed.

    Each row: driver_profile_id, discord_user_id, is_test_driver, test_display_name,
    division_id, division_name, division_role_id, tier, team_name (the shorthand, which keys the
    role mapping), team_full_name (what a review shows) and is_reserve. The last three are None
    for a placement with no seat.
    """
    cursor = await db.execute(
        """
        SELECT dsa.driver_profile_id, dp.discord_user_id, dp.is_test_driver,
               dp.test_display_name, d.id AS division_id, d.name AS division_name,
               d.mention_role_id AS division_role_id, d.tier, ti.name AS team_name,
               ti.full_name AS team_full_name, ti.is_reserve
        FROM driver_season_assignments dsa
        JOIN driver_profiles dp ON dp.id = dsa.driver_profile_id
        JOIN divisions d ON d.id = dsa.division_id
        LEFT JOIN team_seats ts ON ts.id = dsa.team_seat_id
        LEFT JOIN team_instances ti ON ti.id = ts.team_instance_id
        WHERE dsa.season_id = ? AND dsa.committed = 0
        """,
        (season_id,),
    )
    return sorted(
        (dict(row) for row in await cursor.fetchall()),
        key=lambda r: (
            r["tier"],
            team_order_key(r["is_reserve"], r["team_full_name"], r["team_name"]),
            r["discord_user_id"],
        ),
    )


class PlacementService:
    def __init__(
        self,
        db_path: str,
        *,
        capacity: TemplateCapacityService | None = None,
        roles: TeamRoleService | None = None,
    ) -> None:
        self._db_path = db_path
        #: The template capacity service the builder hands every caller of the guards, the one on
        #: the bot, which carries the image module's drawing. `guard_assign` and `guard_move` ask
        #: it whether the image templates could draw the seat. Built over the same database and
        #: handed no drawing where a unit test exercises placement alone: no guard asks anything.
        self._capacity = capacity if capacity is not None else TemplateCapacityService(db_path)
        #: The team-role service the builder hands every caller of the roles, the one on the bot.
        #: A seat's write reads the role mapping through it, and a placement made
        #: or sacked outside the queue gives and takes the roles through its logging helpers.
        #: Built over the same database where a unit test exercises placement alone.
        self._roles = roles if roles is not None else TeamRoleService(db_path)

    # ------------------------------------------------------------------
    # Confirming placements mid-season
    # ------------------------------------------------------------------

    async def uncommitted_placements(self, season_id: int) -> list[dict]:
        """Every placement of *season_id* not yet committed (see
        :func:`uncommitted_placements_on`), read on a connection of its own."""
        async with get_connection(self._db_path) as db:
            return await uncommitted_placements_on(db, season_id)

    async def division_lineup(self, division_id: int) -> list[dict]:
        """Every driver assigned in *division_id*, committed or not, for the season review.

        One row each, ordered by team (`team_order_key`) and then by driver: *discord_user_id*,
        *is_test_driver*, *test_display_name*, *team_name* (the team's full name),
        *team_shorthand* and *is_reserve*. Read on a connection of its own.
        """
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                """
                SELECT dp.discord_user_id, dp.is_test_driver, dp.test_display_name,
                       ti.full_name AS team_name, ti.name AS team_shorthand, ti.is_reserve
                FROM driver_season_assignments dsa
                JOIN driver_profiles dp ON dp.id = dsa.driver_profile_id
                JOIN team_seats ts ON ts.id = dsa.team_seat_id
                JOIN team_instances ti ON ti.id = ts.team_instance_id
                WHERE dsa.division_id = ? AND dp.current_state = 'ASSIGNED'
                """,
                (division_id,),
            )
            return sorted(
                (dict(row) for row in await cursor.fetchall()),
                key=lambda r: (
                    team_order_key(r["is_reserve"], r["team_name"], r["team_shorthand"]),
                    r["discord_user_id"],
                ),
            )

    # ------------------------------------------------------------------
    # The test-mode guard
    # ------------------------------------------------------------------

    async def _guard_test_mode(self, driver_profile_id: int | None) -> None:
        """Refuse to seat a *real* driver while the server is in test mode.

        Test mode and a real league may not share a server, so a real driver never enters
        a division while the flag is on: their signup is refused at the button, and their
        placement here. A fake driver is let through: `/driver assign` of one, by the test-mode
        `/driver`, passes this guard, and the roster commands seat them by another path. A member
        holding no profile (*driver_profile_id* None) is a real one: a fake driver always has a
        profile. Attendance autoreserve moves drivers through `move_on`, which this guard does not
        govern.

        Unlike the capacity guards above, this is a genuine precondition rather than a
        best-effort check, so it does **not** swallow its own errors: a fault reading the
        flag must not be the thing that lets a real driver through.
        """
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT (SELECT test_mode_active FROM server_configs) AS test_mode_active, "
                "       (SELECT is_test_driver FROM driver_profiles WHERE id = ?) "
                "           AS is_test_driver, "
                "       EXISTS (SELECT 1 FROM driver_profiles WHERE id = ?) AS found",
                (driver_profile_id, driver_profile_id),
            )
            row = await sole_row(cursor)

        if driver_profile_id is not None and not row["found"]:
            # No such profile: `judge_assign_on` reports that itself, in its own words.
            return
        if not row["is_test_driver"] and row["test_mode_active"]:
            raise Refused(
                "Test mode is active — a real driver cannot be assigned to a team. "
                "Turn it off with `/test-mode toggle` first."
            )

    # ------------------------------------------------------------------
    # A division's seats
    # ------------------------------------------------------------------

    @staticmethod
    async def _team_full_name(db, division_id: int, team_name: str) -> str:
        """The full name of the division's team held under the shorthand *team_name*.

        What a reply and a log line show. The shorthand is what every key here is, so the two
        are read apart: a command answers with the name a league reads, and writes the other.
        """
        row = await (
            await db.execute(
                "SELECT full_name FROM team_instances WHERE division_id = ? AND name = ?",
                (division_id, team_name),
            )
        ).fetchone()
        return row["full_name"] if row else team_name

    @staticmethod
    async def _find_free_seat(db, division_id: int, team_name: str) -> tuple[int | None, bool]:
        """The first free seat of *team_name* in *division_id*, and whether it is Reserve, read
        only: None for the seat where the reserve team has none free and would make another.

        A race team's seats are finite and fill in number order; the reserve team makes another
        seat rather than refusing. Raises Refused for a team the division does not hold, or a
        race team with no seat free, and for the reserve team where the league runs without
        reserves (`TeamRoleService.runs_reserves_on`).
        """
        cursor = await db.execute(
            """
            SELECT ti.is_reserve, ti.full_name FROM team_instances ti
            WHERE ti.division_id = ? AND ti.name = ?
            """,
            (division_id, team_name),
        )
        ti_row = await cursor.fetchone()
        if ti_row is None:
            raise Refused(f"Team **{team_name}** not found in this division.")
        is_reserve = bool(ti_row["is_reserve"])
        if is_reserve and not await TeamRoleService.runs_reserves_on(db):
            raise Refused(
                "The Reserve team has no role, so the league runs without reserves. Set one "
                "with `/team modify team:Reserve` first."
            )

        cursor = await db.execute(
            """
            SELECT ts.id FROM team_seats ts
            JOIN team_instances ti ON ti.id = ts.team_instance_id
            WHERE ti.division_id = ? AND ti.name = ? AND ts.driver_profile_id IS NULL
            ORDER BY ts.seat_number ASC
            LIMIT 1
            """,
            (division_id, team_name),
        )
        seat_row = await cursor.fetchone()
        if seat_row is not None:
            return seat_row["id"], is_reserve
        if not is_reserve:
            raise Refused(f"**{ti_row['full_name']}** in this division has no available seats.")
        return None, is_reserve

    @staticmethod
    async def _free_seats_on(db, division_id: int, team_name: str) -> int | None:
        """How many seats of the race team *team_name* in *division_id* are free, read only; None
        for the reserve team, which makes another seat rather than running out, and for a team the
        division does not hold."""
        cursor = await db.execute(
            "SELECT ti.is_reserve, COUNT(CASE WHEN ts.driver_profile_id IS NULL THEN 1 END) AS free "
            "FROM team_instances ti LEFT JOIN team_seats ts ON ts.team_instance_id = ti.id "
            "WHERE ti.division_id = ? AND ti.name = ? GROUP BY ti.id",
            (division_id, team_name),
        )
        row = await cursor.fetchone()
        if row is None or row["is_reserve"]:
            return None
        return int(row["free"])

    async def _free_seat(self, db, division_id: int, team_name: str) -> tuple[int, bool]:
        """The first free seat of *team_name* in *division_id*, and whether it is Reserve,
        making the reserve team another seat where it has none free.

        Shared by placing a driver and moving one, so the two cannot disagree about where a
        driver may sit. Raises Refused as `_find_free_seat` does.
        """
        found, is_reserve = await self._find_free_seat(db, division_id, team_name)
        if found is not None:
            return found, is_reserve

        # Reserve has unlimited seats; create a new one
        cursor = await db.execute(
            "SELECT MAX(ts.seat_number) FROM team_seats ts "
            "JOIN team_instances ti ON ti.id = ts.team_instance_id "
            "WHERE ti.division_id = ? AND ti.name = ?",
            (division_id, team_name),
        )
        max_row = await cursor.fetchone()
        next_seat = (max_row[0] or 0) + 1
        cursor = await db.execute(
            "SELECT id FROM team_instances WHERE division_id = ? AND name = ?",
            (division_id, team_name),
        )
        ti_id = (await cursor.fetchone())["id"]
        cursor = await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (?, ?, NULL)",
            (ti_id, next_seat),
        )
        return cursor.lastrowid, is_reserve

    # ------------------------------------------------------------------
    # Move driver
    # ------------------------------------------------------------------

    async def judge_move_on(
        self,
        db,
        *,
        driver_profile_id: int,
        season_id: int,
        from_division_id: int,
        to_division_id: int,
        team_name: str,
    ) -> dict:
        """Judge a move of a driver on *db*, writing nothing: what `move_seat_on` would refuse,
        in its words, and the rows it then moves by.

        Refused where the driver holds no committed placement in the division
        left, where they already hold a seat in a different division moved into, where the team
        is the one they already sit in, and where the team has no seat free. Returns the profile's
        account (*user_id*), whether it is a test driver and the placement left (*source*).
        """
        cursor = await db.execute(
            "SELECT discord_user_id, current_state, is_test_driver FROM driver_profiles "
            "WHERE id = ?",
            (driver_profile_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            raise Refused("Driver profile not found.")

        cursor = await db.execute(
            """
            SELECT dsa.id, dsa.team_seat_id, dsa.committed, ti.name AS team_name,
                   ti.full_name AS team_full_name
            FROM driver_season_assignments dsa
            LEFT JOIN team_seats ts ON ts.id = dsa.team_seat_id
            LEFT JOIN team_instances ti ON ti.id = ts.team_instance_id
            WHERE dsa.driver_profile_id = ? AND dsa.season_id = ? AND dsa.division_id = ?
            """,
            (driver_profile_id, season_id, from_division_id),
        )
        source = await cursor.fetchone()
        if source is None:
            raise Refused("Driver holds no seat in the division they are moved from.")
        if not source["committed"]:
            raise Refused(
                "That placement is not yet confirmed. Change it with `/driver unassign` "
                "and `/driver assign`."
            )
        if from_division_id == to_division_id and source["team_name"] == team_name:
            raise Refused(
                f"Driver already sits in **{source['team_full_name']}** in this division."
            )
        if from_division_id != to_division_id:
            cursor = await db.execute(
                "SELECT 1 FROM driver_season_assignments "
                "WHERE driver_profile_id = ? AND season_id = ? AND division_id = ?",
                (driver_profile_id, season_id, to_division_id),
            )
            if await cursor.fetchone() is not None:
                raise Refused(
                    "Driver already holds a seat in the division they would move into."
                )

        await self._find_free_seat(db, to_division_id, team_name)
        return {
            "user_id": int(row["discord_user_id"]),
            "is_test_driver": bool(row["is_test_driver"]),
            "source": source,
        }

    async def move_seat_on(
        self,
        db,
        *,
        driver_profile_id: int,
        season_id: int,
        from_division_id: int,
        to_division_id: int,
        team_name: str,
    ) -> dict:
        """Move a committed driver from their seat to a team of the same or another division, on
        *db*, leaving the audit entry to the caller.

        Everything `move_on` writes but the audit entry, written on the connection handed and
        committed by no one here, so that a change on the queue writes the entry with the queue's
        clock (`audit`). It awaits nothing but *db*: no member is fetched, no role asked of
        Discord, no lineup posted, no capacity guarded (`guard_move`, an ACT's, reads templates
        off the loop). Refused as `judge_move_on` refuses.

        Returns the summary (from_division, to_division, from_team, to_team, lineups), the audit
        entry's *audit* (its old and new values and the division), what is left for the roles:
        *revoke* and *grant*, the role ids to take back and give, empty for a test driver, the
        driver's account *user_id*, and *is_test_driver*.
        """
        judged = await self.judge_move_on(
            db, driver_profile_id=driver_profile_id, season_id=season_id,
            from_division_id=from_division_id, to_division_id=to_division_id,
            team_name=team_name,
        )
        source = judged["source"]
        is_test_driver = judged["is_test_driver"]

        new_seat_id, _ = await self._free_seat(db, to_division_id, team_name)
        to_team_full_name = await self._team_full_name(db, to_division_id, team_name)

        cursor = await db.execute(
            "SELECT id, name, mention_role_id FROM divisions WHERE id IN (?, ?)",
            (from_division_id, to_division_id),
        )
        divisions = {r["id"]: r for r in await cursor.fetchall()}

        await db.execute(
            "UPDATE team_seats SET driver_profile_id = NULL WHERE id = ?",
            (source["team_seat_id"],),
        )
        await db.execute(
            "UPDATE team_seats SET driver_profile_id = ? WHERE id = ?",
            (driver_profile_id, new_seat_id),
        )
        if from_division_id == to_division_id:
            await db.execute(
                "UPDATE driver_season_assignments SET team_seat_id = ? WHERE id = ?",
                (new_seat_id, source["id"]),
            )
        else:
            # A placement in the division left goes with the seat; the points already
            # scored there stay in that division's results, which is where they count.
            await db.execute(
                "UPDATE driver_season_assignments "
                "SET division_id = ?, team_seat_id = ? "
                "WHERE id = ?",
                (to_division_id, new_seat_id, source["id"]),
            )
        audit = {
            "old_value": {"division": divisions[from_division_id]["name"],
                          "team": source["team_name"]},
            "new_value": {"division": divisions[to_division_id]["name"], "team": team_name},
            "division_id": to_division_id,
        }

        revoke: list[int] = []
        grant: list[int] = []
        if not is_test_driver:
            # Which team roles the driver still holds a seat for, now the move is written.
            cursor = await db.execute(
                """
                SELECT DISTINCT ti.name FROM driver_season_assignments dsa
                JOIN team_seats ts ON ts.id = dsa.team_seat_id
                JOIN team_instances ti ON ti.id = ts.team_instance_id
                WHERE dsa.driver_profile_id = ? AND dsa.season_id = ?
                """,
                (driver_profile_id, season_id),
            )
            teams_held = {r["name"] for r in await cursor.fetchall()}
            old_role = (
                await self._roles.team_role_on(db, source["team_name"])
                if source["team_name"] else None
            )
            new_role = await self._roles.team_role_on(db, team_name)
            held_role_ids = set()
            for held in teams_held:
                held_role = await self._roles.team_role_on(db, held)
                if held_role is not None:
                    held_role_ids.add(held_role)
            if from_division_id != to_division_id:
                revoke.append(divisions[from_division_id]["mention_role_id"])
            if old_role is not None and old_role not in held_role_ids:
                revoke.append(old_role)
            grant.append(divisions[to_division_id]["mention_role_id"])
            if new_role is not None:
                grant.append(new_role)

        return {
            "from_division": divisions[from_division_id]["name"],
            "to_division": divisions[to_division_id]["name"],
            "from_team": source["team_full_name"] or source["team_name"],
            "to_team": to_team_full_name,
            # The lineups the move touched, for the caller to post.
            "lineups": list(dict.fromkeys((from_division_id, to_division_id))),
            "audit": audit,
            "revoke": revoke,
            "grant": grant,
            "user_id": judged["user_id"],
            "is_test_driver": is_test_driver,
        }

    async def move_on(
        self,
        db,
        *,
        driver_profile_id: int,
        season_id: int,
        from_division_id: int,
        to_division_id: int,
        team_name: str,
        acting_user_id: int,
        acting_user_name: str,
        now: datetime,
    ) -> dict:
        """Move a committed driver from their seat to a team of the same or another division, on *db*.

        `move_seat_on`, and the `DRIVER_MOVE` audit entry written with it on the same
        connection, stamped with *now* (UTC) and committed by no one here, so that a
        sanction's save carries the move with the rest of its writes. Refused and
        returned as `move_seat_on` refuses and returns.
        """
        summary = await self.move_seat_on(
            db, driver_profile_id=driver_profile_id, season_id=season_id,
            from_division_id=from_division_id, to_division_id=to_division_id,
            team_name=team_name,
        )
        audit = summary["audit"]
        await record_change_on(
            db, actor_id=acting_user_id, actor_name=acting_user_name,
            change_type="DRIVER_MOVE", old_value=audit["old_value"],
            new_value=audit["new_value"], now=now, division_id=audit["division_id"],
        )
        return summary

    async def guard_move(self, to_division_id: int, season_id: int, team_name: str) -> None:
        """Refuse a move into *team_name* of *to_division_id* that would outgrow a template.

        The capacity guards a move makes before it writes: the reserve block, the
        attendance sheet's rows, the driver standings' and an image template's. Public so that
        a sanction's check, a job of its own, can ask them before the move is saved, since they
        read templates off the loop and cannot run inside a save. Raises Refused.
        """
        await self._capacity.guard_image_capacity(to_division_id, season_id, team_name)

    # ------------------------------------------------------------------
    # Assign driver
    # ------------------------------------------------------------------

    async def guard_assign(
        self,
        division_id: int,
        season_id: int,
        team_name: str,
        driver_profile_id: int | None,
        ahead: SeatsAhead = SeatsAhead(),
    ) -> None:
        """Refuse an assignment that would outgrow a template or seat a real driver in test mode.

        The guards `/driver assign` makes before it writes: the image templates' capacity
        (`TemplateCapacityService.guard_image_capacity`), then the server's test-mode flag (`_guard_test_mode`). Public
        so that the assignment's check, a job of its own, can ask them at the ask and again as the
        change starts, since they read templates off the loop and cannot run inside a save.
        *ahead* is what a pasted list places before this driver, counted as seated.
        Raises Refused.
        """
        await self._capacity.guard_image_capacity(division_id, season_id, team_name, ahead)
        await self._guard_test_mode(driver_profile_id)

    async def guard_assign_paste_test_mode(self, lines: list[dict]) -> list[str]:
        """Make `guard_assign`'s test-mode guard of every line of a pasted list of placements: the
        lines that would seat a real driver in test mode, each "Line N: " and then the words a
        single assignment refuses in. Asked before the lines are judged against the seats, as a
        single assignment asks it before it judges, so that a refused line is named for this and
        takes no seat from those after it.

        Each line is a dict carrying ``line`` and ``driver_profile_id`` (None where the member has
        no profile).
        """
        faults: list[str] = []
        for line in lines:
            try:
                await self._guard_test_mode(line["driver_profile_id"])
            except Refused as refusal:
                faults.append(f"Line {line['line']}: {refusal}")
        return faults

    async def guard_assign_paste(self, season_id: int, lines: list[dict]) -> list[str]:
        """Make `guard_assign`'s capacity guards of a pasted list of placements, in order, writing
        nothing: the faults of every line, each "Line N: " and then the words a single assignment
        refuses in. Empty where the whole list may be placed.

        A line is refused where, with the lines placed before it in its division counted as seated
        (`SeatsAhead`), it would outgrow an image template. A refused line takes nothing from the
        count, so one fault does not cascade onto the lines after it. The templates are read off
        the loop, so they are asked once per division, of the last line of each kind (the last
        line, the last reserve and the last race driver, each with every line before it ahead):
        the counts only grow down the list, so where those pass every line does. Only where one
        is refused is each line asked in turn, to name the lines past what a template draws.

        Each line is a dict carrying ``line``, ``division_id`` and ``team_name``; the caller passes
        only lines already judged sound by `guard_assign_paste_test_mode` and
        `judge_assign_paste_on`.
        """
        faults: dict[int, str] = {}
        by_division: dict[int, list[dict]] = {}
        for line in lines:
            by_division.setdefault(line["division_id"], []).append(line)
        reserve: dict[tuple[int, str], bool] = {}
        async with get_connection(self._db_path) as db:
            for division_id, placed in by_division.items():
                for line in placed:
                    key = (division_id, line["team_name"])
                    if key not in reserve:
                        cursor = await db.execute(
                            "SELECT is_reserve FROM team_instances "
                            "WHERE division_id = ? AND name = ?", key,
                        )
                        row = await cursor.fetchone()
                        reserve[key] = bool(row and row["is_reserve"])
        for division_id, placed in by_division.items():
            ahead_of: list[tuple[dict, SeatsAhead]] = []
            reserves = classified = 0
            for line in placed:
                ahead_of.append((line, SeatsAhead(len(ahead_of), reserves, classified)))
                if reserve[(division_id, line["team_name"])]:
                    reserves += 1
                else:
                    classified += 1
            last = {
                kind: next(
                    (each for each in reversed(ahead_of)
                     if kind is None or reserve[(division_id, each[0]["team_name"])] is kind),
                    None,
                )
                for kind in (None, True, False)
            }
            try:
                for each in {id(found): found for found in last.values() if found}.values():
                    await self._capacity.guard_image_capacity(
                        division_id, season_id, each[0]["team_name"], each[1]
                    )
            except Refused:
                drivers = reserves = classified = 0
                for line, _ in ahead_of:
                    try:
                        await self._capacity.guard_image_capacity(
                            division_id, season_id, line["team_name"],
                            SeatsAhead(drivers, reserves, classified),
                        )
                    except Refused as refusal:
                        faults[line["line"]] = f"Line {line['line']}: {refusal}"
                        continue
                    drivers += 1
                    if reserve[(division_id, line["team_name"])]:
                        reserves += 1
                    else:
                        classified += 1
        return [faults[number] for number in sorted(faults)]

    async def judge_assign_on(
        self,
        db,
        *,
        driver_profile_id: int | None,
        division_id: int,
        team_name: str,
        season_id: int,
        uncommitted_only: bool = False,
        confirmed: bool = False,
        signup_off: bool = False,
    ) -> dict:
        """Judge the assignment of a driver to a team of a division on *db*, writing nothing: what
        `assign_on` would refuse, in its words, and the state it would assign from.

        Raises Refused where the profile is not found, is neither Unassigned nor Assigned,
        with *uncommitted_only* already holds a confirmed placement in the season, with
        *confirmed* holds none, already holds a seat in the division, or the team is not in the
        division or has no free seat. Returns the profile's *current_state*.

        *confirmed* is the further seat of a driver already holding a confirmed one, the seat
        being confirmed at once: it is an internal guard, the caller having read the driver as
        seated, and a member holding no profile is refused it.

        With *signup_off*, a driver who is Not Signed Up is placed as well, and a member holding no
        profile (*driver_profile_id* None) is judged as one: Not Signed Up, holding no placement,
        asking only for a seat.
        """
        if driver_profile_id is None:
            if not signup_off or confirmed:
                raise Refused("Driver profile not found.")
            await self._find_free_seat(db, division_id, team_name)
            return {"current_state": DriverState.NOT_SIGNED_UP}
        cursor = await db.execute(
            "SELECT current_state FROM driver_profiles WHERE id = ?", (driver_profile_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            raise Refused("Driver profile not found.")
        current_state = DriverState(row["current_state"])
        placeable = {DriverState.UNASSIGNED, DriverState.ASSIGNED}
        if signup_off:
            placeable.add(DriverState.NOT_SIGNED_UP)
        if current_state not in placeable:
            raise Refused(
                f"Driver must be Unassigned or Assigned to be placed "
                f"(current state: {current_state.label})."
            )

        if uncommitted_only and await holds_confirmed_seat_on(
            db, driver_profile_id=driver_profile_id, season_id=season_id
        ):
            raise Refused(
                "Driver already holds a confirmed placement this season. Move them "
                "with `/driver move`, or release them from a division with "
                "`/driver release`."
            )
        if confirmed and not await holds_confirmed_seat_on(
            db, driver_profile_id=driver_profile_id, season_id=season_id
        ):
            raise Refused("Driver holds no confirmed placement this season.")

        cursor = await db.execute(
            "SELECT id FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ? AND division_id = ?",
            (driver_profile_id, season_id, division_id),
        )
        if await cursor.fetchone() is not None:
            cursor = await db.execute("SELECT name FROM divisions WHERE id = ?", (division_id,))
            div_row = await cursor.fetchone()
            div_name = div_row["name"] if div_row else str(division_id)
            raise Refused(f"Driver is already assigned to a team in **{div_name}**.")

        await self._find_free_seat(db, division_id, team_name)
        return {"current_state": current_state}

    async def judge_assign_paste_on(
        self, db, lines: list[dict], *, season_id: int, signup_off: bool = False
    ) -> list[str]:
        """Judge a pasted list of placements on *db*, in order, writing nothing: the faults of
        every line, each "Line N: " and then the words a single assignment refuses in. Empty where
        the whole paste may be placed.

        A line is judged as `judge_assign_on` judges one, which reads the database alone, and then
        against a running tally of what the lines accepted before it would take, since nothing is
        written until the list is saved: a driver placed earlier into the same division is refused
        as `judge_assign_on` refuses one already in it, and a race team's free seats are counted
        down, the lines past the last refused as `_find_free_seat` refuses a full team. The reserve
        team never runs out. A refused line takes nothing from the tally, so one fault does not
        cascade onto the lines after it. The tally follows each line's account
        (``discord_user_id``), which a member holding no profile has as well as one with.

        Each line is a dict carrying ``line``, ``driver_profile_id`` (None where the member has no
        profile), ``discord_user_id``, ``division_id`` and ``team_name``, and ``confirmed`` where
        the driver holds a confirmed seat and is given a further one, confirmed at once: such a
        line is judged with *confirmed*, any other with *uncommitted_only*.
        """
        faults: list[str] = []
        placed: set[tuple[str, int]] = set()
        seats_taken: dict[tuple[int, str], int] = {}
        for line in lines:
            division_id, team_name = line["division_id"], line["team_name"]
            confirmed = line.get("confirmed", False)
            try:
                await self.judge_assign_on(
                    db, driver_profile_id=line["driver_profile_id"], division_id=division_id,
                    team_name=team_name, season_id=season_id, uncommitted_only=not confirmed,
                    confirmed=confirmed, signup_off=signup_off,
                )
                who = (str(line["discord_user_id"]), division_id)
                if who in placed:
                    cursor = await db.execute(
                        "SELECT name FROM divisions WHERE id = ?", (division_id,)
                    )
                    row = await cursor.fetchone()
                    name = row["name"] if row else str(division_id)
                    raise Refused(f"Driver is already assigned to a team in **{name}**.")
                free = await self._free_seats_on(db, division_id, team_name)
                if free is not None and seats_taken.get((division_id, team_name), 0) >= free:
                    full_name = await self._team_full_name(db, division_id, team_name)
                    raise Refused(f"**{full_name}** in this division has no available seats.")
            except Refused as refusal:
                faults.append(f"Line {line['line']}: {refusal}")
                continue
            placed.add(who)
            seats_taken[(division_id, team_name)] = seats_taken.get((division_id, team_name), 0) + 1
        return faults

    async def assign_on(
        self,
        db,
        *,
        driver_profile_id: int,
        division_id: int,
        team_name: str,
        season_id: int,
        uncommitted_only: bool = False,
        confirmed: bool = False,
        signup_off: bool = False,
    ) -> dict:
        """Assign a driver to a team seat of a division on *db*, leaving the audit entry to the
        caller.

        Seats the driver in the team's first free seat (the reserve team making another where it
        has none), writes the assignment unconfirmed, and moves an Unassigned driver to Assigned
        (with *signup_off*, a Not Signed Up one too), on the connection handed and committed by
        no one here, so that a change on the queue writes the entry with the queue's clock
        (*audit*). An unconfirmed placement stands outside the championship: it asks no role and
        no lineup, which follow when placements are confirmed. Nothing is awaited but *db*, and the
        guards (`guard_assign`) are the caller's. *uncommitted_only* refuses a driver who already
        holds a confirmed placement in the season. Refused as `judge_assign_on` refuses, *signup_off* with it.

        With *confirmed*, the driver holding a confirmed placement is given a further seat, written
        confirmed at once and refused a driver holding none: the summary then carries, as
        `move_seat_on` does, what is left for the roles (*grant*: the division's role and the
        team's, empty for a test driver, nothing being revoked), the *lineups* to post (the
        division's) and the driver's account *user_id*, and the audit's new value is marked
        ``confirmed``.

        Returns the summary (was_unassigned, team_name, division_name) and the audit entry's
        *audit*: its old and new values and the division.
        """
        judged = await self.judge_assign_on(
            db, driver_profile_id=driver_profile_id, division_id=division_id,
            team_name=team_name, season_id=season_id, uncommitted_only=uncommitted_only,
            confirmed=confirmed, signup_off=signup_off,
        )
        current_state = judged["current_state"]

        seat_id, _ = await self._free_seat(db, division_id, team_name)
        team_full_name = await self._team_full_name(db, division_id, team_name)
        cursor = await db.execute(
            "SELECT name, mention_role_id FROM divisions WHERE id = ?", (division_id,)
        )
        division = await sole_row(cursor)
        div_name = division["name"]

        was_unassigned = current_state == DriverState.UNASSIGNED
        await db.execute(
            "UPDATE team_seats SET driver_profile_id = ? WHERE id = ?",
            (driver_profile_id, seat_id),
        )
        await db.execute(
            "INSERT INTO driver_season_assignments "
            "(driver_profile_id, season_id, division_id, team_seat_id, committed) "
            "VALUES (?, ?, ?, ?, ?)",
            (driver_profile_id, season_id, division_id, seat_id, 1 if confirmed else 0),
        )
        if current_state != DriverState.ASSIGNED:
            await write_transition(
                db, driver_profile_id, current_state, DriverState.ASSIGNED, signup_off=signup_off
            )
        new_value: dict[str, object] = {
            "team": team_name,
            "division": div_name,
            "seat_id": seat_id,
            "new_state": DriverState.ASSIGNED.value,
        }
        placed: dict[str, object] = {
            "was_unassigned": was_unassigned,
            "team_name": team_full_name,
            "division_name": div_name,
            "audit": {
                "old_value": {"state": current_state.value},
                "new_value": new_value,
                "division_id": division_id,
            },
        }
        if confirmed:
            new_value["confirmed"] = True
            cursor = await db.execute(
                "SELECT discord_user_id, is_test_driver FROM driver_profiles WHERE id = ?",
                (driver_profile_id,),
            )
            profile = await sole_row(cursor)
            grant: list[int] = []
            if not profile["is_test_driver"]:
                grant.append(division["mention_role_id"])
                team_role = await self._roles.team_role_on(db, team_name)
                if team_role is not None:
                    grant.append(team_role)
            placed["grant"] = grant
            placed["lineups"] = [division_id]
            placed["user_id"] = int(profile["discord_user_id"])
        return placed

    # ------------------------------------------------------------------
    # Unassign driver
    # ------------------------------------------------------------------

    async def judge_release_on(
        self, db, *, driver_profile_id: int, division_id: int, season_id: int
    ) -> dict:
        """Judge the release of a committed driver from one division on *db*, writing nothing:
        what `unassign_on` would refuse of it, in its words, and the facts it then unassigns by.

        Refused for a division where the driver holds no seat, for an uncommitted
        placement, which is unassigned instead, for a driver's only confirmed seat, which is
        sacked or moved instead, and as `judge_unassign_on` refuses.
        """
        cursor = await db.execute(
            "SELECT committed FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ? AND division_id = ?",
            (driver_profile_id, season_id, division_id),
        )
        row = await cursor.fetchone()
        if row is None:
            raise Refused("Driver holds no seat in that division.")
        if not row["committed"]:
            raise Refused(
                "That placement is not yet confirmed. Remove it with `/driver unassign`."
            )
        # Only a confirmed seat counts: a driver left holding nothing but an unconfirmed
        # placement has been taken out of the championship, which moving them does instead.
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ? AND division_id != ? "
            "AND committed = 1",
            (driver_profile_id, season_id, division_id),
        )
        if (await sole_row(cursor))["n"] == 0:
            raise Refused(
                "That is the driver's only seat. Sack them with `/driver sack`, or move "
                "them with `/driver move`."
            )
        return await self.judge_unassign_on(
            db, driver_profile_id=driver_profile_id, division_id=division_id,
            season_id=season_id,
        )

    async def judge_unassign_on(
        self,
        db,
        *,
        driver_profile_id: int,
        division_id: int,
        season_id: int,
        uncommitted_only: bool = False,
    ) -> dict:
        """Judge the removal of a driver's assignment from one division on *db*, writing nothing:
        what `unassign_on` would refuse, in its words, and what it would then remove.

        Raises Refused where the profile is not found, is not Assigned, holds no assignment
        in the division, or, with *uncommitted_only*, holds a confirmed one. Returns the
        profile's account (*user_id*), whether it is a test driver, and the assignment: its
        row (*assignment_id*), its seat (*seat_id*) and whether it was confirmed
        (*was_committed*).
        """
        cursor = await db.execute(
            "SELECT discord_user_id, current_state, is_test_driver FROM driver_profiles "
            "WHERE id = ?",
            (driver_profile_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            raise Refused("Driver profile not found.")
        current_state = DriverState(row["current_state"])
        if current_state != DriverState.ASSIGNED:
            raise Refused(
                f"Driver must be in Assigned state to be unassigned "
                f"(current state: {current_state.label})."
            )

        cursor = await db.execute(
            "SELECT id, team_seat_id, committed FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ? AND division_id = ?",
            (driver_profile_id, season_id, division_id),
        )
        asgn_row = await cursor.fetchone()
        if asgn_row is None:
            cursor = await db.execute("SELECT name FROM divisions WHERE id = ?", (division_id,))
            div_row = await cursor.fetchone()
            div_name = div_row["name"] if div_row else str(division_id)
            raise Refused(f"Driver is not assigned to any team in **{div_name}**.")
        was_committed = bool(asgn_row["committed"])
        if uncommitted_only and was_committed:
            raise Refused(
                "That placement has been confirmed. Move the driver with `/driver move`, "
                "or release them from the division with `/driver release`."
            )
        return {
            "user_id": int(row["discord_user_id"]),
            "is_test_driver": bool(row["is_test_driver"]),
            "assignment_id": asgn_row["id"],
            "seat_id": asgn_row["team_seat_id"],
            "was_committed": was_committed,
        }

    async def unassign_on(
        self,
        db,
        *,
        driver_profile_id: int,
        division_id: int,
        season_id: int,
        uncommitted_only: bool = False,
        signup_off: bool = False,
    ) -> dict:
        """Remove a driver's assignment from one division on *db*, leaving the audit entry to the
        caller.

        Everything the removal writes but the audit entry, written on the connection
        handed and committed by no one here, so that a change on the queue writes the entry with
        the queue's clock (*audit*). It awaits nothing but *db*: no member is fetched and no role
        asked of Discord. Roles and the lineup are owed only where the placement was committed,
        and a test driver holds no roles. Refused as `judge_unassign_on` refuses.

        A driver left holding no placement goes back to Unassigned, or with *signup_off*, where no
        signup ever made them Unassigned, to Not Signed Up, as they were before they were placed.

        Returns the summary (division_name, has_remaining_assignments, team_name, lineups), the
        audit entry's *audit* (its old and new values and the division), the driver's account
        *user_id*, and *revoke*, the role ids to take back, empty where none is owed.
        """
        judged = await self.judge_unassign_on(
            db, driver_profile_id=driver_profile_id, division_id=division_id,
            season_id=season_id, uncommitted_only=uncommitted_only,
        )
        asgn_id = judged["assignment_id"]
        seat_id = judged["seat_id"]
        was_committed = judged["was_committed"]

        # The team's shorthand (for its role) and full name (for what a reply shows).
        team_name: str | None = None
        team_full_name: str | None = None
        if seat_id is not None:
            cursor = await db.execute(
                "SELECT ti.name, ti.full_name FROM team_instances ti "
                "JOIN team_seats ts ON ts.team_instance_id = ti.id "
                "WHERE ts.id = ?",
                (seat_id,),
            )
            team_row = await cursor.fetchone()
            team_name = team_row["name"] if team_row else None
            team_full_name = team_row["full_name"] if team_row else None

        cursor = await db.execute(
            "SELECT name, mention_role_id FROM divisions WHERE id = ?", (division_id,)
        )
        div_info = await sole_row(cursor)
        div_name = div_info["name"]
        div_role_id = div_info["mention_role_id"]

        cursor = await db.execute(
            "SELECT COUNT(*) FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ? AND division_id != ?",
            (driver_profile_id, season_id, division_id),
        )
        has_remaining = (await sole_row(cursor))[0] > 0

        # The team's role goes only where the driver holds no other seat in a team mapped to it.
        team_role_id_to_revoke: int | None = None
        if team_name is not None:
            team_role_id = await self._roles.team_role_on(db, team_name)
            if team_role_id is not None:
                cursor = await db.execute(
                    """
                    SELECT COUNT(*) FROM driver_season_assignments dsa
                    JOIN team_seats ts ON ts.id = dsa.team_seat_id
                    JOIN team_instances ti ON ti.id = ts.team_instance_id
                    JOIN team_role_configs trc
                        ON trc.team_name = ti.name
                    WHERE dsa.driver_profile_id = ?
                      AND dsa.season_id = ?
                      AND dsa.division_id != ?
                      AND trc.role_id = ?
                    """,
                    (driver_profile_id, season_id, division_id, team_role_id),
                )
                if (await sole_row(cursor))[0] == 0:
                    team_role_id_to_revoke = team_role_id

        # Atomically: free the seat, delete the assignment, update the state if needed.
        if seat_id is not None:
            await db.execute(
                "UPDATE team_seats SET driver_profile_id = NULL WHERE id = ?", (seat_id,)
            )
        await db.execute("DELETE FROM driver_season_assignments WHERE id = ?", (asgn_id,))
        left_as = DriverState.NOT_SIGNED_UP if signup_off else DriverState.UNASSIGNED
        if not has_remaining:
            await write_transition(
                db, driver_profile_id, DriverState.ASSIGNED, left_as, signup_off=signup_off
            )

        revoke: list[int] = []
        if not judged["is_test_driver"] and was_committed:
            revoke = [div_role_id]
            if team_role_id_to_revoke is not None:
                revoke.append(team_role_id_to_revoke)
        return {
            "division_name": div_name,
            "has_remaining_assignments": has_remaining,
            # The name a reply shows is the full one; the shorthand stays a key.
            "team_name": team_full_name,
            # The lineup to post, for the caller to post: none while the placement was
            # uncommitted.
            "lineups": [division_id] if was_committed else [],
            "audit": {
                "old_value": {"team": team_name, "seat_id": seat_id},
                "new_value": {
                    "new_state": (DriverState.ASSIGNED if has_remaining else left_as).value,
                    "has_remaining": has_remaining,
                },
                "division_id": division_id,
            },
            "user_id": judged["user_id"],
            "revoke": revoke,
        }

    # ------------------------------------------------------------------
    # Reject: every unconfirmed placement removed
    # ------------------------------------------------------------------

    async def can_reject_on(self, db, *, driver_profile_id: int, season_id: int) -> bool:
        """Whether a driver can be turned down with the signup module off, on *db*: they are
        Assigned and hold no confirmed placement in the season, only unconfirmed ones, of which
        at least one."""
        cursor = await db.execute(
            "SELECT dp.current_state, "
            "COALESCE(SUM(dsa.committed = 1), 0) AS confirmed, "
            "COALESCE(SUM(dsa.committed = 0), 0) AS unconfirmed "
            "FROM driver_profiles dp "
            "LEFT JOIN driver_season_assignments dsa "
            "ON dsa.driver_profile_id = dp.id AND dsa.season_id = ? "
            "WHERE dp.id = ? GROUP BY dp.id",
            (season_id, driver_profile_id),
        )
        row = await cursor.fetchone()
        return (
            row is not None
            and DriverState(row["current_state"]) is DriverState.ASSIGNED
            and row["confirmed"] == 0
            and row["unconfirmed"] > 0
        )

    async def can_reject(self, *, driver_profile_id: int, season_id: int) -> bool:
        """`can_reject_on`, read on a connection of its own."""
        async with get_connection(self._db_path) as db:
            return await self.can_reject_on(
                db, driver_profile_id=driver_profile_id, season_id=season_id
            )

    async def reject_placements_on(self, db, *, driver_profile_id: int, season_id: int) -> None:
        """Remove every unconfirmed placement of a driver in a season on *db*, freeing each seat,
        on the connection handed and committed by no one here. The caller has judged
        `can_reject_on` and writes the driver's state and the audit entry. An unconfirmed
        placement stands outside the championship: it holds no role and no lineup entry, so
        nothing is owed to Discord."""
        await db.execute(
            "UPDATE team_seats SET driver_profile_id = NULL WHERE id IN ("
            "SELECT team_seat_id FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ? AND committed = 0)",
            (driver_profile_id, season_id),
        )
        await db.execute(
            "DELETE FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ? AND committed = 0",
            (driver_profile_id, season_id),
        )

    # ------------------------------------------------------------------
    # Revoke all placement roles
    # ------------------------------------------------------------------

    async def revoke_all_placement_roles(
        self,
        driver_profile_id: int,
        season_id: int | None,
        member: discord.Member,
    ) -> None:
        """Revoke all division and team roles for a driver across all active assignments.

        Nothing calls it yet. It is kept callable on its own for the ban commands to come, which
        would take the same roles as a sack does.
        """
        if season_id is None:
            return

        async with get_connection(self._db_path) as db:
            all_role_ids = await self._placement_role_ids_on(db, driver_profile_id, season_id)
        if all_role_ids:
            await self._roles._revoke_roles(member, *all_role_ids)

    @staticmethod
    async def _placement_role_ids_on(db, driver_profile_id: int, season_id: int) -> set[int]:
        """The division and team roles of the driver's placements in the season, read on *db*."""
        cursor = await db.execute(
            """
            SELECT DISTINCT d.mention_role_id
            FROM driver_season_assignments dsa
            JOIN divisions d ON d.id = dsa.division_id
            WHERE dsa.driver_profile_id = ? AND dsa.season_id = ?
            """,
            (driver_profile_id, season_id),
        )
        div_role_rows = await cursor.fetchall()
        # Team role IDs (via team_role_configs keyed on team name)
        cursor = await db.execute(
            """
            SELECT DISTINCT trc.role_id
            FROM driver_season_assignments dsa
            JOIN team_seats ts ON ts.id = dsa.team_seat_id
            JOIN team_instances ti ON ti.id = ts.team_instance_id
            JOIN team_role_configs trc
                ON trc.team_name = ti.name
            WHERE dsa.driver_profile_id = ? AND dsa.season_id = ?
            """,
            (driver_profile_id, season_id),
        )
        team_role_rows = await cursor.fetchall()
        return {r["mention_role_id"] for r in div_role_rows} | {
            r["role_id"] for r in team_role_rows
        }

    # ------------------------------------------------------------------
    # A driver's roles follow their current account
    # ------------------------------------------------------------------

    async def driver_role_ids(
        self, driver_profile_id: int, *, signup_off: bool = False
    ) -> set[int]:
        """`driver_role_ids_on` on a connection of its own."""
        async with get_connection(self._db_path) as db:
            return await self.driver_role_ids_on(db, driver_profile_id, signup_off=signup_off)

    async def driver_role_ids_on(
        self, db: aiosqlite.Connection, driver_profile_id: int, *, signup_off: bool = False
    ) -> set[int]:
        """The roles the driver's standing entitles them to, read from state, not from Discord.

        The driver role while they are Unassigned or Assigned, and the division and team
        roles of every confirmed placement in the live season — exactly what approval and
        confirming placements grant. With the signup module off (*signup_off*) approval grants
        nothing, and the driver role is given with the confirmed placements: it counts only
        for a driver holding one, so that no role runs ahead of a placement not yet
        confirmed. A test-mode driver holds no roles. Read from the league's own record so
        that it answers even when the account holding the roles has left.
        """
        cursor = await db.execute(
            "SELECT current_state, is_test_driver FROM driver_profiles WHERE id = ?",
            (driver_profile_id,),
        )
        profile = await cursor.fetchone()
        if profile is None or profile["is_test_driver"]:
            return set()
        roles: set[int] = set()
        in_standing = profile["current_state"] in (
            DriverState.UNASSIGNED.value, DriverState.ASSIGNED.value
        )
        cursor = await db.execute(
            """
            SELECT d.mention_role_id AS division_role, trc.role_id AS team_role
            FROM driver_season_assignments dsa
            JOIN seasons s ON s.id = dsa.season_id
            JOIN divisions d ON d.id = dsa.division_id
            LEFT JOIN team_seats ts ON ts.id = dsa.team_seat_id
            LEFT JOIN team_instances ti ON ti.id = ts.team_instance_id
            LEFT JOIN team_role_configs trc
                ON trc.team_name = ti.name
            WHERE dsa.driver_profile_id = ? AND dsa.committed = 1 AND s.status IN ('SETUP', 'ACTIVE')
            """,
            (driver_profile_id,),
        )
        confirmed = await cursor.fetchall()
        for row in confirmed:
            for role_id in (row["division_role"], row["team_role"]):
                if role_id:
                    roles.add(int(role_id))
        if in_standing and (confirmed or not signup_off):
            cursor = await db.execute("SELECT driver_role_id FROM server_configs")
            config = await cursor.fetchone()
            if config is not None and config["driver_role_id"]:
                roles.add(int(config["driver_role_id"]))
        return roles

    # ------------------------------------------------------------------
    # Sack driver
    # ------------------------------------------------------------------

    async def judge_sack_on(self, db, *, driver_profile_id: int, season_id: int) -> dict:
        """Judge a sack of a driver on *db*, writing nothing: what `sack_seats_on` would refuse,
        in its words, and what it would then sack by.

        Raises Refused where the profile is not found, is neither Unassigned nor Assigned, or
        holds no confirmed placement in the season. Returns the profile's account (*user_id*), its
        state, whether it is a former driver and a test driver, and the divisions it is placed in
        (*division_ids*).
        """
        cursor = await db.execute(
            "SELECT discord_user_id, current_state, former_driver, is_test_driver "
            "FROM driver_profiles WHERE id = ?",
            (driver_profile_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            raise Refused("Driver profile not found.")
        current_state = DriverState(row["current_state"])
        if current_state not in (DriverState.UNASSIGNED, DriverState.ASSIGNED):
            raise Refused(
                f"Driver must be Unassigned or Assigned to be sacked "
                f"(current state: {current_state.label})."
            )

        cursor = await db.execute(
            "SELECT division_id, committed FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ?",
            (driver_profile_id, season_id),
        )
        asgn_rows = await cursor.fetchall()
        if not any(r["committed"] for r in asgn_rows):
            raise Refused(
                "Only a driver whose placement is confirmed can be sacked. Remove an "
                "unconfirmed placement with `/driver unassign`, and turn down an "
                "Unassigned driver with `/driver reject`."
            )
        return {
            "user_id": int(row["discord_user_id"]),
            "state": current_state,
            "former_driver": bool(row["former_driver"]),
            "is_test_driver": bool(row["is_test_driver"]),
            "division_ids": [r["division_id"] for r in asgn_rows],
        }

    async def sack_seats_on(
        self, db, *, driver_profile_id: int, season_id: int
    ) -> SackSaved:
        """Sack a committed driver on *db*: free every seat, return to Not Signed Up, leaving the
        audit entry to the caller.

        Everything `sack_on` writes but the audit entry, written on the connection handed and
        committed by no one here, so that a change on the queue writes the entry with the queue's
        clock (*audit* of the result). It awaits nothing but *db*: no member is fetched and no
        role asked of Discord. The roles to take back are read **before** the placements go,
        since the placements are what they are computed from, and handed back in the result for a
        job of its own to take.

        Refused as `judge_sack_on` refuses.
        """
        judged = await self.judge_sack_on(
            db, driver_profile_id=driver_profile_id, season_id=season_id
        )
        current_state = judged["state"]
        is_test_driver = judged["is_test_driver"]
        division_ids = judged["division_ids"]

        revoke: set[int] = set()
        if not is_test_driver:
            revoke = await self._placement_role_ids_on(db, driver_profile_id, season_id)
            # The driver role granted at approval is not a placement role.
            cur = await db.execute("SELECT driver_role_id FROM server_configs")
            cfg_row = await cur.fetchone()
            if cfg_row and cfg_row["driver_role_id"]:
                revoke.add(int(cfg_row["driver_role_id"]))

        # The seats of this season alone: a former driver's seats in a completed season
        # are the archive, which a sack never changes.
        await db.execute(
            "UPDATE team_seats SET driver_profile_id = NULL "
            "WHERE driver_profile_id = ? AND team_instance_id IN ("
            "    SELECT ti.id FROM team_instances ti "
            "    JOIN divisions d ON d.id = ti.division_id WHERE d.season_id = ?)",
            (driver_profile_id, season_id),
        )
        await db.execute(
            "DELETE FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ?",
            (driver_profile_id, season_id),
        )
        await write_transition(db, driver_profile_id, current_state, DriverState.NOT_SIGNED_UP)
        return SackSaved(
            divisions=list(division_ids),
            revoke_role_ids=sorted(revoke),
            user_id=judged["user_id"],
            is_test_driver=is_test_driver,
            audit={
                "old_value": {"state": current_state.value, "divisions": division_ids},
                "new_value": {
                    "new_state": DriverState.NOT_SIGNED_UP.value,
                    "former_driver": judged["former_driver"],
                },
            },
        )

    async def sack_on(
        self,
        db,
        *,
        driver_profile_id: int,
        season_id: int,
        acting_user_id: int,
        acting_user_name: str,
        now: datetime,
    ) -> SackSaved:
        """Sack a committed driver on *db*: free every seat, return to Not Signed Up, audit it.

        `sack_seats_on`, and the `DRIVER_SACK` audit entry written with it on the same
        connection, stamped with *now* (UTC) and committed by no one here, so that a
        sanction's save carries the sack with the rest of its writes. Refused and
        returned as `sack_seats_on` refuses and returns.
        """
        saved = await self.sack_seats_on(
            db, driver_profile_id=driver_profile_id, season_id=season_id
        )
        await record_change_on(
            db, actor_id=acting_user_id, actor_name=acting_user_name,
            change_type="DRIVER_SACK", old_value=saved.audit["old_value"],
            new_value=saved.audit["new_value"], now=now,
        )
        return saved

    # ------------------------------------------------------------------
    # Division resolution helper (used by cogs)
    # ------------------------------------------------------------------

    async def resolve_division(
        self, season_id: int, division_input: str
    ) -> tuple[int, str] | None:
        """Resolve a division by tier number or name. Returns (division_id, name) or None."""
        async with get_connection(self._db_path) as db:
            # Try as integer tier first
            try:
                tier = int(division_input)
                cursor = await db.execute(
                    "SELECT id, name FROM divisions WHERE season_id = ? AND tier = ?",
                    (season_id, tier),
                )
            except ValueError:
                cursor = await db.execute(
                    "SELECT id, name FROM divisions WHERE season_id = ? AND name = ?",
                    (season_id, division_input),
                )
            row = await cursor.fetchone()
        if row is None:
            return None
        return row["id"], row["name"]
