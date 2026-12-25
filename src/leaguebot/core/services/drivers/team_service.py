"""TeamService — the server's team list, and the division teams seeded from it."""
from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

import aiosqlite

from leaguebot.framework.db.database import get_connection, inserted_id
from leaguebot.framework.models.refusal import Refused
from leaguebot.core.models.round import RoundStatus, stored_scheduled_at
from leaguebot.core.models.team import (
    UNSEATED_TEAM_NAME, DefaultTeam, PlacedDriver, SeatedDriver, SeatHolder, TeamInstance,
)
from leaguebot.core.utils.asset_slug import normalise
from leaguebot.core.utils.input_validator import NAME, parse_role_mention, parse_user_mention

log = logging.getLogger(__name__)

RESERVE_NAME = "Reserve"

#: The normalised form the Reserve team owns. No configurable team may claim it: the
#: reserve is a singleton whose name is reserved, and a team normalising to the same word
#: would seek the same badge file (Constitution IX, XIV.11).
_RESERVE_KEY = "reserve"

#: The longest a team's shorthand may be. A shorthand is a short alias typed wherever a team is
#: entered, and names the team's artwork file.
SHORTHAND_MAX = 16

#: The longest a team's full name may be. It is what every post and graphic shows, and a longer name
#: set down on a results row cannot be read — the templates carry a team column sized for exactly
#: this much. The signup wizard's buttons, whose labels Discord caps at 80, are nowhere near it.
FULL_NAME_MAX = 32


#: What Discord reads as formatting or a mention in a name quoted back to the league: backslash,
#: star, underscore, tilde, bar, backtick, and the opening of a mention, a link and a channel.
_DISCORD_SPECIALS = "\\*_~|`<@["


def _as_typed(text: str) -> str:
    """*text* with a backslash before each character Discord would read as formatting or a
    mention, so that a name quoted back shows exactly as typed: ``**Red**`` keeps its stars and
    ``<@&98>`` is not drawn as a role."""
    return "".join("\\" + ch if ch in _DISCORD_SPECIALS else ch for ch in text)


def _is_letter_or_digit(ch: str) -> bool:
    """Whether *ch* is a letter of any script or a decimal digit. No modifier letter (category
    ``Lm``) is a letter here: not ``ʼ`` or ``ˆ``, which look like punctuation and would let a name
    carry it past the character rule, and not the word-part marks either (``ー``, ``々``, ``ๆ``,
    ``ـ``), which are refused with them (decided 2026-12-07)."""
    category = unicodedata.category(ch)
    return (category.startswith("L") and category != "Lm") or category == "Nd"


def _holds_only_allowed_characters(name: str) -> bool:
    """Whether every character of *name*, read in its composed (NFC) form, is a letter of any
    script (a modifier letter excepted, see ``_is_letter_or_digit``), a digit, a plain space,
    ``_`` or ``-``, a combining mark being allowed straight after a letter, a digit or another
    mark: an accent with no precomposed form (``q`` and U+0303) is still an accent on a letter.
    Only the plain space counts as space: a tab or a no-break space is not allowed."""
    follows_base = False
    for ch in unicodedata.normalize("NFC", name):
        if _is_letter_or_digit(ch):
            follows_base = True
        elif unicodedata.category(ch).startswith("M") and follows_base:
            continue
        elif ch in " _-":
            follows_base = False
        else:
            return False
    return True


def _holds_a_letter_or_digit(name: str) -> bool:
    return any(_is_letter_or_digit(ch) for ch in unicodedata.normalize("NFC", name))


def _characters_reply(trimmed: str) -> str:
    """The words of the character rule's refusal of *trimmed*, quoted as typed."""
    return (
        f'"{_as_typed(trimmed)}" may hold only letters, digits, spaces, _ and -, and at least '
        "one letter or digit."
    )


def _characters_refusal(trimmed: str) -> str | None:
    """The one reply to a name, already trimmed, that breaks the character rule (#741), or None.

    A name may hold only letters (of any script, accented included; a modifier letter is not
    one), digits, spaces, ``_`` and ``-``, and at least one letter or digit. The name is quoted
    as typed (``_as_typed``). The reply carries no ``⛔``, which the caller that shows it adds."""
    if _holds_only_allowed_characters(trimmed) and _holds_a_letter_or_digit(trimmed):
        return None
    return _characters_reply(trimmed)


def validate_team_name(
    name: str,
    existing_keys: dict[str, str] | None = None,
    full_names: dict[str, str] | None = None,
) -> str | None:
    """Why *name* cannot be a team's **shorthand**, or None where it can.

    The shorthand is the team's short alias: typed wherever a team is entered, and the
    name of its artwork file. So it is held to a length of its own, at most ``SHORTHAND_MAX``
    characters, besides the rules below.

    The rules are checked in this order, the first to fail answering:

    1. not empty;
    2. at most ``SHORTHAND_MAX`` characters, so an over-long name is told its length before
       its characters;
    3. the character rule (``_characters_refusal``): only letters, digits, spaces, ``_`` and
       ``-``, and one letter or digit at least. It is why a shorthand can be typed into the
       comma-separated rows of a results submission, and why it holds no mention, emoji or
       markup but underscore formatting. The name is read in its NFC form and only the plain
       space counts;
    4. no underscore formatting (``NAME``): ``_RB_`` and ``__RB__`` pass the character rule yet
       Discord shows them in italics or underlined;
    5. a name that, though it passes the character rule, normalises to no filename (a letter such
       as U+FE70, an Arabic isolated form, decomposes to a mark alone) gets the character rule's
       reply;
    6. not the reserved word;
    7. not the normalised shorthand of another team in the scope;
    8. not the full name of another team (*full_names*): a name read in a post would otherwise
       name a different team than the one whose shorthand it is. Compared as two full names are,
       by ``full_name_key``: trimmed, composed and ignoring case, so "Red-Bull" beside "Red Bull"
       is another name.

    The normalised shorthand is the filename under which every graphic that draws a team
    badge seeks that team's image (Constitution XIV.13) — the lineup, both results graphics,
    both standings graphics, the attendance sheet and the verdict. Constraining the datum is
    the business of the module that owns it (Principle IX); discovering the collision at
    render time is not. These rules bind **whether or not the image module is enabled**: a name
    is cheapest to constrain at the one moment it is set, and a league enabling the module later
    would otherwise hold names it could not correct without losing that team's history.

    The normalised form need not begin with a **letter**: templates address teams by ordinal,
    the name reaches the module as a filename and in no other way, and a filename may begin with
    a digit. "2Fast Motorsport" is admitted.

    *existing_keys* maps an already-taken normalised key to the name that holds it, within
    the scope being checked — the server for the server's team list, the division for the
    teams of a season. Omit it to check only the properties of the name itself.

    Returns a message ready to show a user, or None.
    """
    trimmed = (name or "").strip()
    if not trimmed:
        return "A team's shorthand cannot be empty."

    if len(trimmed) > SHORTHAND_MAX:
        return (
            f'"{trimmed}" is {len(trimmed)} characters long. A shorthand may be at most '
            f"{SHORTHAND_MAX}."
        )

    refusal = _characters_refusal(trimmed)
    if refusal is not None:
        return refusal

    refusal = NAME.check("shorthand", trimmed).refusal
    if refusal is not None:
        return refusal

    key = normalise(trimmed)
    if not key:
        return _characters_reply(trimmed)

    if key == _RESERVE_KEY:
        return (
            f'"{trimmed}" reduces to "{_RESERVE_KEY}", which is reserved for the Reserve '
            f"team of every division. Choose another name."
        )

    clash = (existing_keys or {}).get(key)
    if clash is not None:
        return (
            f'"{trimmed}" and "{clash}" both reduce to "{key}", so both would draw the '
            f"same team image. Choose a more distinct name."
        )

    held = (full_names or {}).get(full_name_key(trimmed))
    if held is not None:
        return f'"{held}" is already the full name of another team, so it cannot be a shorthand.'

    return None


def full_name_key(full_name: str) -> str:
    """The key two full names are compared by: trimmed, composed (NFC) and casefolded, so that
    ``\u00c9quipe`` typed with a combining accent is the same name as typed precomposed."""
    return unicodedata.normalize("NFC", (full_name or "").strip()).casefold()


def team_order_key(
    is_reserve: bool | int | None, full_name: str | None, shorthand: str | None
) -> tuple[bool, bool, str, str]:
    """The key core's lists of a division's teams or the server's are sorted by, and the lists
    a caller orders to match them: the reserve team last, then the full name ignoring case
    (`full_name_key`), then the shorthand as the last tiebreak. A missing team, a placement with
    no seat whose fields are all None, sorts first. The standings and the attendance sheets keep
    orders of their own.

    The sort is done here and never in SQL: SQLite's ``NOCASE`` folds only ASCII, and a team's
    name may hold accented letters.
    """
    return (
        shorthand is not None,
        bool(is_reserve),
        full_name_key(full_name or ""),
        shorthand or "",
    )


def validate_full_name(
    full_name: str,
    taken: dict[str, str] | None = None,
    shorthands: dict[str, str] | None = None,
) -> str | None:
    """Why *full_name* cannot be a team's **full name**, or None where it can.

    The full name is what every post and graphic shows. It is never typed to name a
    team, so it holds no rule of a reference, but it is held to the shorthand's character rule
    (``_characters_refusal``) all the same, so that both names read alike. The rules are checked
    in this order, the first to fail answering:

    1. not empty;
    2. at most ``FULL_NAME_MAX`` characters;
    3. the character rule: only letters, digits, spaces, ``_`` and ``-``, and one letter or
       digit at least;
    4. no underscore formatting (``NAME``): ``__Red Bull__`` passes the character rule yet
       Discord shows it underlined;
    5. not ``UNSEATED_TEAM_NAME``, in any case, which is what the standings and the attendance
       sheet show for a driver holding no seat. A name merely containing that word is a name;
    6. unique — two teams showing the same name could not be told apart in a standings table;
    7. not the shorthand of another team (*shorthands*), compared as two full names are.

    *taken* maps an already-taken full name, by ``full_name_key``, to the full name that holds it, the
    Reserve team's included. Omit it to check only the properties of the name itself.

    Returns a message ready to show a user, or None.
    """
    trimmed = (full_name or "").strip()
    if not trimmed:
        return "A team's full name cannot be empty."

    if len(trimmed) > FULL_NAME_MAX:
        return (
            f"The full name is {len(trimmed)} characters long. A full name may be at most "
            f"{FULL_NAME_MAX}."
        )

    refusal = _characters_refusal(trimmed)
    if refusal is not None:
        return refusal

    refusal = NAME.check("full name", trimmed).refusal
    if refusal is not None:
        return refusal

    if trimmed.casefold() == UNSEATED_TEAM_NAME.casefold():
        return (
            f'"{trimmed}" is what the standings and the attendance sheet show for a driver who '
            f"holds no seat, so it cannot be a team's full name. Choose another name."
        )

    clash = (taken or {}).get(full_name_key(trimmed))
    if clash is not None:
        return f'"{clash}" is already the full name of a team. A full name names one team only.'

    held = (shorthands or {}).get(full_name_key(trimmed))
    if held is not None:
        return f'"{held}" is already the shorthand of another team, so it cannot be a full name.'

    return None


# ---------------------------------------------------------------------------
# The lineup a round keeps
# ---------------------------------------------------------------------------


async def record_round_lineup_on(
    db: aiosqlite.Connection, round_id: int, division_id: int, *, keeping: Iterable[int] = ()
) -> None:
    """Record who holds a seat of *division_id* as *round_id*'s lineup, on *db*, committing
    nothing: one row for each driver whose placement is confirmed, the Reserve team's included.

    It replaces any lineup the round has, whole, save two rows of it, which stay as they are, team
    and all: a driver in *keeping* (by profile), and a driver marked ``kept``
    (`keep_in_lineup_on`). It also notes the round's moment as the one the lineup was recorded for
    (``rounds.lineup_recorded_for``).

    The lineup is a record of a moment, by which the round's results are judged: no later change of
    seat alters it. Pinned by ``test_a_later_change_of_seat_leaves_the_round_s_lineup_as_it_was``.
    """
    from leaguebot.core.services.seasons.season_lifecycle_service import uncommitted_seat_excluded

    profiles = list(keeping)
    marks = ", ".join("?" for _ in profiles)
    await db.execute(
        "DELETE FROM round_lineups WHERE round_id = ? AND kept = 0 "
        f"AND driver_profile_id NOT IN ({marks})",
        (round_id, *profiles),
    )
    await db.execute(
        f"""
        INSERT INTO round_lineups (round_id, driver_profile_id, team_instance_id)
        SELECT ?, ts.driver_profile_id, ts.team_instance_id
        FROM team_seats ts
        JOIN team_instances ti ON ti.id = ts.team_instance_id
        WHERE ti.division_id = ?
          AND ts.driver_profile_id IS NOT NULL
          AND {uncommitted_seat_excluded("ts")}
        ORDER BY ts.id
        ON CONFLICT (round_id, driver_profile_id) DO NOTHING
        """,
        (round_id, division_id),
    )
    await db.execute(
        "UPDATE rounds SET lineup_recorded_for = scheduled_at WHERE id = ?", (round_id,)
    )


async def keep_in_lineup_on(
    db: aiosqlite.Connection, round_id: int, profile_ids: Iterable[int]
) -> None:
    """Mark the drivers *profile_ids* in *round_id*'s lineup as kept, on *db*, committing nothing:
    `record_round_lineup_on` leaves their rows as they are from then on. For a caller about to
    remove the record that they were entered in one of the round's sessions."""
    profiles = list(profile_ids)
    marks = ", ".join("?" for _ in profiles)
    await db.execute(
        f"UPDATE round_lineups SET kept = 1 WHERE round_id = ? AND driver_profile_id IN ({marks})",
        (round_id, *profiles),
    )


async def restore_to_lineup_on(
    db: aiosqlite.Connection, round_id: int, team_of_account: Iterable[tuple[int, int]]
) -> None:
    """Put each driver of *team_of_account*, pairs of (account, team instance), in *round_id*'s
    lineup under that team, on *db*, committing nothing. For a session entered after a new lineup
    was taken between its paste's judging and its save: a new lineup keeps only the drivers of the
    sessions entered by then, and these are entered since, so they keep the places they were judged
    by.
    Pinned by ``test_a_session_saved_after_the_new_start_keeps_its_drivers_in_the_lineup``."""
    await db.executemany(
        "INSERT INTO round_lineups (round_id, driver_profile_id, team_instance_id) "
        "SELECT ?, driver_profile_id, ? FROM driver_accounts WHERE discord_user_id = ? "
        "ON CONFLICT (round_id, driver_profile_id) "
        "DO UPDATE SET team_instance_id = excluded.team_instance_id",
        [(round_id, team_id, str(account)) for account, team_id in team_of_account],
    )


async def lineup_holds_on(
    db: aiosqlite.Connection, round_id: int, team_of_account: Iterable[tuple[int, int]]
) -> bool:
    """Whether *round_id*'s lineup holds each driver of *team_of_account*, pairs of (account, team
    instance), under that team, read on *db*."""
    for account, team_id in team_of_account:
        cursor = await db.execute(
            "SELECT 1 FROM round_lineups l "
            "JOIN driver_accounts a ON a.driver_profile_id = l.driver_profile_id "
            "WHERE l.round_id = ? AND l.team_instance_id = ? AND a.discord_user_id = ?",
            (round_id, team_id, str(account)),
        )
        if await cursor.fetchone() is None:
            return False
    return True


#: A round owed a new lineup, as `r`: it awaits its results, its moment has come, and that moment
#: is not the one its lineup was recorded for, the round having been moved ahead since it started.
_OWED_A_LINEUP = (
    "r.status = ? AND r.scheduled_at <= ? AND r.scheduled_at IS NOT r.lineup_recorded_for"
)


def _owed_a_lineup_at(now: datetime) -> tuple[str, str]:
    return RoundStatus.AWAITING_RESULTS.value, stored_scheduled_at(now)


async def lineup_owed_on(db: aiosqlite.Connection, round_id: int, now: datetime) -> bool:
    """Whether *round_id*'s lineup is to be recorded again at *now*, read on *db*: the round awaits
    its results, its moment has come, and that moment differs from the one its lineup was recorded
    for."""
    cursor = await db.execute(
        f"SELECT 1 FROM rounds r WHERE r.id = ? AND {_OWED_A_LINEUP}",
        (round_id, *_owed_a_lineup_at(now)),
    )
    return await cursor.fetchone() is not None


async def rounds_owed_a_lineup(db_path: str, now: datetime) -> list[int]:
    """The rounds of the ACTIVE season owed a new lineup at *now* (`lineup_owed_on`), earliest
    first, those of a cancelled division left out: what a restart catches up."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT r.id FROM rounds r JOIN divisions d ON d.id = r.division_id "
            "JOIN seasons s ON s.id = d.season_id "
            f"WHERE s.status = 'ACTIVE' AND d.status != 'CANCELLED' AND {_OWED_A_LINEUP} "
            "ORDER BY r.scheduled_at, r.id",
            _owed_a_lineup_at(now),
        )
        return [int(row["id"]) for row in await cursor.fetchall()]


class TeamService:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    # ------------------------------------------------------------------
    # Normalised-key lookups, for team-name validation (Principle IX)
    # ------------------------------------------------------------------

    @staticmethod
    async def _server_keys(db, *, exclude: str | None = None) -> dict[str, str]:
        """Normalised key → team name, across the server's team list.

        *exclude* drops one name from the comparison, so a rename does not collide with
        the team being renamed.
        """
        rows = await (
            await db.execute(
                "SELECT name FROM default_teams WHERE is_reserve = 0",
            )
        ).fetchall()
        return {
            normalise(r["name"]): r["name"]
            for r in rows
            if r["name"] != exclude and normalise(r["name"])
        }

    @staticmethod
    async def _server_full_names(db, *, exclude_id: int | None = None) -> dict[str, str]:
        """Full name by ``full_name_key`` → full name, across the server's team list, Reserve included.

        *exclude_id* drops one team, so a team keeping its own full name does not clash with
        itself.
        """
        rows = await (await db.execute("SELECT id, full_name FROM default_teams")).fetchall()
        return {
            full_name_key(r["full_name"]): r["full_name"]
            for r in rows
            if r["id"] != exclude_id
        }

    @staticmethod
    async def _server_shorthands(db, *, exclude_id: int | None = None) -> dict[str, str]:
        """Shorthand by ``full_name_key`` → shorthand, across the server's team list, Reserve
        included: what a full name is compared with, as two full names are.

        *exclude_id* drops one team, so a team's own two names are not compared with each other.
        """
        rows = await (await db.execute("SELECT id, name FROM default_teams")).fetchall()
        return {
            full_name_key(r["name"]): r["name"]
            for r in rows
            if r["id"] != exclude_id
        }

    # ------------------------------------------------------------------
    # Default teams (US4)
    # ------------------------------------------------------------------

    async def get_default_teams(self) -> list[DefaultTeam]:
        """Return all default teams for this server, the Reserve team included."""
        async with get_connection(self._db_path) as db:
            return await self._read_default_teams(db)

    async def get_default_teams_on(self, db: aiosqlite.Connection) -> list[DefaultTeam]:
        """`get_default_teams` on *db*, a connection the caller holds."""
        return await self._read_default_teams(db)

    @staticmethod
    async def _read_default_teams(db: aiosqlite.Connection) -> list[DefaultTeam]:
        cursor = await db.execute(
            "SELECT id, name, full_name, max_seats, is_reserve FROM default_teams",
        )
        return sorted(
            (_row_to_default_team(r) for r in await cursor.fetchall()),
            key=lambda team: team_order_key(team.is_reserve, team.full_name, team.name),
        )

    async def judge_add_on(self, db: aiosqlite.Connection, name: str, *, full_name: str) -> None:
        """Raise Refused, in the words a league is told, where a team under the shorthand
        *name* and the *full_name* cannot be added to the server's list, reading on *db* and
        writing nothing: the Reserve name, a shorthand already taken, a name the rules refuse."""
        if name == RESERVE_NAME:
            raise Refused(
                f'The team name "{RESERVE_NAME}" is protected and cannot be managed.'
            )
        existing = await db.execute("SELECT 1 FROM default_teams WHERE name = ?", (name,))
        if await existing.fetchone():
            raise Refused(f'A default team named "{name}" already exists.')

        # The normalised name must serve as a lineup template's field identifier
        # (Principle IX). Scope: the server's own team list.
        full_names = await self._server_full_names(db)
        problem = validate_team_name(
            name, await self._server_keys(db, exclude=name), full_names
        ) or validate_full_name(full_name, full_names, await self._server_shorthands(db))
        if problem is not None:
            raise Refused(problem)

    async def add_default_team_on(
        self, db: aiosqlite.Connection, name: str, *, full_name: str, max_seats: int = 2
    ) -> DefaultTeam:
        """Add a team to the server's list under its shorthand *name* and its *full_name*, on
        *db*, a connection the caller holds: commits nothing and writes no audit entry, which the
        change that calls it records.

        Raises Refused on a duplicate or the Reserve name (`judge_add_on`).
        """
        await self.judge_add_on(db, name, full_name=full_name)
        cursor = await db.execute(
            "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) "
            "VALUES (?, ?, ?, 0)",
            (name, full_name, max_seats),
        )
        return DefaultTeam(
            id=inserted_id(cursor), name=name, full_name=full_name, max_seats=max_seats,
            is_reserve=False,
        )

    async def server_team_on(self, db: aiosqlite.Connection, name: str) -> dict | None:
        """The team of the server's list whose shorthand is *name*, with its mapped role, read on
        *db*: ``{name, full_name, max_seats, is_reserve, role_id}``, or None where none is."""
        return next((t for t in await self.teams_with_roles_on(db) if t["name"] == name), None)

    async def judge_modify_on(
        self,
        db: aiosqlite.Connection,
        current_name: str,
        *,
        shorthand: str | None = None,
        full_name: str | None = None,
    ) -> tuple[int, str, str]:
        """The id of the team whose shorthand is *current_name* and the shorthand and full name it
        would carry, read on *db* and writing nothing. Raises Refused, in the words a league is
        told, where the team cannot be changed so.

        As on a rename, only the **new** names are validated: a team named before a rule existed
        must still be correctable (FR-011). The Reserve team is protected.
        """
        if current_name == RESERVE_NAME:
            raise Refused(
                f'The team name "{RESERVE_NAME}" is protected and cannot be managed.'
            )
        row = await (
            await db.execute(
                "SELECT id, name, full_name, is_reserve FROM default_teams WHERE name = ?",
                (current_name,),
            )
        ).fetchone()
        if row is None:
            raise Refused(f'No default team named "{current_name}" found.')
        if row["is_reserve"]:
            raise Refused(f'The team "{current_name}" is protected and cannot be managed.')

        new_shorthand = (shorthand or row["name"]).strip()
        new_full_name = (full_name or row["full_name"]).strip()

        if new_shorthand != row["name"]:
            conflict = await (
                await db.execute("SELECT 1 FROM default_teams WHERE name = ?", (new_shorthand,))
            ).fetchone()
            if conflict:
                raise Refused(f'A default team named "{new_shorthand}" already exists.')
            problem = validate_team_name(
                new_shorthand,
                await self._server_keys(db, exclude=current_name),
                await self._server_full_names(db, exclude_id=row["id"]),
            )
            if problem is not None:
                raise Refused(problem)

        if new_full_name != row["full_name"]:
            problem = validate_full_name(
                new_full_name,
                await self._server_full_names(db, exclude_id=row["id"]),
                await self._server_shorthands(db, exclude_id=row["id"]),
            )
            if problem is not None:
                raise Refused(problem)
        return int(row["id"]), new_shorthand, new_full_name

    async def modify_default_team_on(
        self,
        db: aiosqlite.Connection,
        current_name: str,
        *,
        shorthand: str | None = None,
        full_name: str | None = None,
    ) -> dict:
        """Change a team's shorthand, its full name, or both, on *db*, a connection the
        caller holds. Returns both as they stand.

        Everything is judged before anything is written (`judge_modify_on`), so a refusal leaves
        the team exactly as it was. Commits nothing and writes no audit entry: the change that
        calls it records the names (`TEAM_NAMES`) and re-keys the role mapping
        (`rename_team_role_config_on`).
        """
        team_id, new_shorthand, new_full_name = await self.judge_modify_on(
            db, current_name, shorthand=shorthand, full_name=full_name
        )
        await db.execute(
            "UPDATE default_teams SET name = ?, full_name = ? WHERE id = ?",
            (new_shorthand, new_full_name, team_id),
        )
        return {"name": new_shorthand, "full_name": new_full_name}

    async def judge_remove_on(self, db: aiosqlite.Connection, name: str) -> int:
        """The id of the team of the server's list whose shorthand is *name*, read on *db*.
        Raises Refused where none is, or where it is the protected Reserve team."""
        if name == RESERVE_NAME:
            raise Refused(
                f'The team name "{RESERVE_NAME}" is protected and cannot be managed.'
            )
        row = await (
            await db.execute(
                "SELECT id, is_reserve FROM default_teams WHERE name = ?", (name,),
            )
        ).fetchone()
        if row is None:
            raise Refused(f'No default team named "{name}" found.')
        if row["is_reserve"]:
            raise Refused(f'The team "{name}" is protected and cannot be managed.')
        return int(row["id"])

    async def remove_default_team_on(self, db: aiosqlite.Connection, name: str) -> None:
        """Remove a default team on *db*, a connection the caller holds: commits nothing and
        writes no audit entry. Raises Refused if protected or not found."""
        team_id = await self.judge_remove_on(db, name)
        await db.execute("DELETE FROM default_teams WHERE id = ?", (team_id,))

    # ------------------------------------------------------------------
    # Division seeding (US4/US6)
    # ------------------------------------------------------------------

    async def seed_division_teams_on(self, db: aiosqlite.Connection, division_id: int) -> None:
        """Copy the league's list of teams into team_instances and pre-create seats for the
        division, on *db*, a connection the caller holds, the list read there too: commits
        nothing.

        Both names are copied, so the division keeps the names its season ran under whatever
        becomes of the server's list afterwards.
        """
        await self._seed_teams(db, division_id, await self.get_default_teams_on(db))

    @staticmethod
    async def _seed_teams(
        db: aiosqlite.Connection, division_id: int, defaults: list[DefaultTeam]
    ) -> None:
        for team in defaults:
            cursor = await db.execute(
                "INSERT INTO team_instances "
                "(division_id, name, full_name, max_seats, is_reserve) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    division_id, team.name, team.full_name, team.max_seats,
                    int(team.is_reserve),
                ),
            )
            instance_id = cursor.lastrowid
            if not team.is_reserve:
                for seat_num in range(1, team.max_seats + 1):
                    await db.execute(
                        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
                        "VALUES (?, ?, NULL)",
                        (instance_id, seat_num),
                    )

    # ------------------------------------------------------------------
    # Read helpers for /team list (016-team-cmd-qol)
    # ------------------------------------------------------------------

    async def get_teams_with_roles(self) -> list[dict]:
        """Return all server teams joined with their optional role mapping.

        Each entry: {name, full_name, max_seats, is_reserve, role_id} where role_id is
        int | None, and ``name`` is the team's shorthand.
        Ordered by `team_order_key`: alphabetically by full name ignoring case, Reserve last.

        The read behind `/team list`, `/team modify` and team autocomplete: it writes
        nothing, the Reserve team being a row the baseline holds.
        """
        async with get_connection(self._db_path) as db:
            return await self.teams_with_roles_on(db)

    @staticmethod
    async def seated_drivers_on(db: aiosqlite.Connection, division_id: int) -> list[SeatedDriver]:
        """The drivers holding a seat of *division_id*, the reserve team's included, read on *db*;
        empty for a division with none.

        A seat held by a driver whose placement is not yet confirmed counts as empty (the
        uncommitted-placement rule). For a module reading core's tables only through core's
        services (architecture.md, "The database"), handed the connection of its own read: the
        seats a query of its own took off a join of `team_seats`, `team_instances` and
        `driver_profiles` come from here. It writes nothing and commits nothing.
        """
        from leaguebot.core.services.seasons.season_lifecycle_service import uncommitted_seat_excluded

        cursor = await db.execute(
            f"""
            SELECT dp.discord_user_id, ti.full_name AS team_name, ti.is_reserve
            FROM team_seats ts
            JOIN team_instances ti ON ti.id = ts.team_instance_id
            JOIN driver_profiles dp ON dp.id = ts.driver_profile_id
            WHERE ti.division_id = ?
              AND ts.driver_profile_id IS NOT NULL
              AND {uncommitted_seat_excluded("ts")}
            """,
            (division_id,),
        )
        seated: list[SeatedDriver] = []
        for row in await cursor.fetchall():
            try:
                user_id = int(row["discord_user_id"])
            except (TypeError, ValueError):
                continue
            seated.append(SeatedDriver(user_id, row["team_name"] or "", bool(row["is_reserve"])))
        return seated

    @staticmethod
    async def reserve_user_ids_on(db: aiosqlite.Connection) -> list[str]:
        """The account of each driver holding a Reserve seat in any division of the live season,
        read on *db*, in the order of their ids: a driver test mode created and a placement not
        yet confirmed included. Empty with no live season. It writes nothing and commits
        nothing."""
        cursor = await db.execute(
            """
            SELECT DISTINCT dp.discord_user_id
            FROM team_seats ts
            JOIN team_instances ti ON ti.id = ts.team_instance_id
            JOIN divisions d ON d.id = ti.division_id
            JOIN seasons s ON s.id = d.season_id
            JOIN driver_profiles dp ON dp.id = ts.driver_profile_id
            WHERE s.status IN ('SETUP', 'ACTIVE') AND ti.is_reserve = 1
            ORDER BY dp.discord_user_id
            """
        )
        return [str(row["discord_user_id"]) for row in await cursor.fetchall()]

    @staticmethod
    async def seat_holders_on(db: aiosqlite.Connection, division_id: int) -> list[SeatHolder]:
        """`seated_drivers_on`, with each driver's profile and team shorthand: the drivers holding
        a seat of *division_id*, the reserve team's included, a seat held on a placement not yet
        confirmed counting as empty, read on *db*. It writes nothing and commits nothing."""
        from leaguebot.core.services.seasons.season_lifecycle_service import uncommitted_seat_excluded

        cursor = await db.execute(
            f"""
            SELECT ts.driver_profile_id, dp.discord_user_id, ti.full_name AS team_name,
                   ti.name AS team_key, ti.is_reserve
            FROM team_seats ts
            JOIN team_instances ti ON ti.id = ts.team_instance_id
            JOIN driver_profiles dp ON dp.id = ts.driver_profile_id
            WHERE ti.division_id = ?
              AND ts.driver_profile_id IS NOT NULL
              AND {uncommitted_seat_excluded("ts")}
            ORDER BY ts.id
            """,
            (division_id,),
        )
        holders: list[SeatHolder] = []
        for row in await cursor.fetchall():
            try:
                user_id = int(row["discord_user_id"])
            except (TypeError, ValueError):
                continue
            holders.append(
                SeatHolder(
                    int(row["driver_profile_id"]), user_id, row["team_name"] or "",
                    row["team_key"] or "", bool(row["is_reserve"]),
                )
            )
        return holders

    @staticmethod
    async def placed_drivers_on(db: aiosqlite.Connection, division_id: int) -> list[PlacedDriver]:
        """The drivers whose placement names a seat of a team of *division_id*, the reserve team's
        included, each as the placement reads, read on *db*; empty for a division with none.

        Where `seated_drivers_on` reads the seat's own occupant, this reads the seat each driver's
        placement (`driver_season_assignments.team_seat_id`) names, and carries what a module
        reading by profile needs: the profile, the current account and the driver's state. A driver
        placed in two divisions is read in each by the seat that division holds. It writes nothing
        and commits nothing.
        """
        cursor = await db.execute(
            """
            SELECT dsa.driver_profile_id, dp.discord_user_id, dp.current_state,
                   ti.full_name AS team_name, ti.name AS team_key, ti.is_reserve
            FROM driver_season_assignments dsa
            JOIN team_seats ts ON ts.id = dsa.team_seat_id
            JOIN team_instances ti ON ti.id = ts.team_instance_id
            JOIN driver_profiles dp ON dp.id = dsa.driver_profile_id
            WHERE ti.division_id = ?
            ORDER BY dsa.id
            """,
            (division_id,),
        )
        return [
            PlacedDriver(
                profile_id=int(row["driver_profile_id"]),
                discord_user_id=int(row["discord_user_id"]),
                current_state=str(row["current_state"]),
                team_name=row["team_name"] or "",
                team_key=row["team_key"] or "",
                is_reserve=bool(row["is_reserve"]),
            )
            for row in await cursor.fetchall()
        ]

    @staticmethod
    async def divisions_placed_in_on(
        db: aiosqlite.Connection, profile_id: int, season_id: int
    ) -> list[int]:
        """The divisions of *season_id* the driver *profile_id* is placed in, in id order, read on
        *db*; empty for a driver placed in none."""
        cursor = await db.execute(
            "SELECT division_id FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND season_id = ? ORDER BY division_id",
            (profile_id, season_id),
        )
        return [int(row["division_id"]) for row in await cursor.fetchall()]

    @staticmethod
    async def teams_with_roles_on(db: aiosqlite.Connection) -> list[dict]:
        """`get_teams_with_roles` read on *db*, a connection the caller holds."""
        cursor = await db.execute(
            """
            SELECT dt.name, dt.full_name, dt.max_seats, dt.is_reserve, trc.role_id
            FROM default_teams dt
            LEFT JOIN team_role_configs trc
                   ON trc.team_name = dt.name
            """,
        )
        rows = sorted(
            await cursor.fetchall(),
            key=lambda r: team_order_key(r["is_reserve"], r["full_name"], r["name"]),
        )
        return [
            {
                "name": r["name"],
                "full_name": r["full_name"],
                "max_seats": r["max_seats"],
                "is_reserve": bool(r["is_reserve"]),
                "role_id": r["role_id"],
            }
            for r in rows
        ]

    async def resolve_division_team(self, division_id: int, text: str | None) -> TeamReference:
        """The team of the division whose shorthand *text* is."""
        return await resolve_division_team(self._db_path, division_id, text)

    async def resolve_server_team(self, text: str | None) -> TeamReference:
        """The team of the server's list whose shorthand *text* is."""
        return resolve_team_reference(
            text, await self.get_teams_with_roles(), scope=" in the server's list"
        )

    async def division_race_team_names(
        self, season_id: int
    ) -> list[tuple[str, list[tuple[str, str]]]]:
        """Each division of the season, in tier order, with its race teams (the reserve team
        left out) in `team_order_key`'s order, each as its ``(shorthand, full name)``: what the
        season review checks the names of."""
        async with get_connection(self._db_path) as db:
            divisions = await (
                await db.execute(
                    "SELECT id, name FROM divisions WHERE season_id = ? ORDER BY tier",
                    (season_id,),
                )
            ).fetchall()
            return [
                (
                    division["name"],
                    sorted(
                        [
                            (row["name"], row["full_name"])
                            for row in await (
                                await db.execute(
                                    "SELECT name, full_name FROM team_instances "
                                    "WHERE division_id = ? AND is_reserve = 0",
                                    (division["id"],),
                                )
                            ).fetchall()
                        ],
                        key=lambda names: team_order_key(False, names[1], names[0]),
                    ),
                )
                for division in divisions
            ]

    # ------------------------------------------------------------------
    # Read helpers for review output (US6)
    # ------------------------------------------------------------------

    async def get_division_teams(
        self, division_id: int, *, committed_only: bool = False
    ) -> list[dict]:
        """Return team instances with their seats for a division, in `team_order_key`'s order:
        alphabetically by full name ignoring case, the reserve team last.

        A lineup graphic addresses a team by the ordinal of its position in this list (XIV.11),
        and the lineup posting path and the ``/images test`` preview path read the same order, so
        the ordinal a team occupies on the graphic is its position in the text beside it
        (FR-009). The server's list, which a division's teams are copied from, takes the same
        order and cannot change while a season has divisions, so no lineup already drawn moves.
        """
        async with get_connection(self._db_path) as db:
            return await self.division_teams_on(db, division_id, committed_only=committed_only)

    async def get_round_lineup(self, round_id: int) -> list[dict]:
        """The teams of *round_id*'s division as `get_division_teams` returns them, each with the
        drivers of the round's lineup in place of the present seat holders, under the account they
        use now. A team's seats are those drivers alone, so it may hold none, or more than its
        ``max_seats`` where a driver was kept beside their replacement."""
        async with get_connection(self._db_path) as db:
            instance_rows = await (
                await db.execute(
                    "SELECT ti.id, ti.name, ti.full_name, ti.max_seats, ti.is_reserve "
                    "FROM team_instances ti JOIN rounds r ON r.division_id = ti.division_id "
                    "WHERE r.id = ?",
                    (round_id,),
                )
            ).fetchall()
            drivers = await (
                await db.execute(
                    "SELECT rl.team_instance_id, dp.id AS driver_profile_id, "
                    "dp.discord_user_id, dp.is_test_driver, dp.test_display_name "
                    "FROM round_lineups rl "
                    "JOIN driver_profiles dp ON dp.id = rl.driver_profile_id "
                    "WHERE rl.round_id = ? ORDER BY rl.id",
                    (round_id,),
                )
            ).fetchall()
        instance_rows = sorted(
            instance_rows,
            key=lambda r: team_order_key(r["is_reserve"], r["full_name"], r["name"]),
        )
        seats: dict[int, list[dict]] = {}
        for row in drivers:
            held = seats.setdefault(row["team_instance_id"], [])
            held.append({
                "seat_number": len(held) + 1,
                "driver_profile_id": row["driver_profile_id"],
                "discord_user_id": row["discord_user_id"],
                "is_test_driver": bool(row["is_test_driver"]),
                "test_display_name": row["test_display_name"],
            })
        return [
            {
                "id": inst["id"],
                "name": inst["name"],
                "full_name": inst["full_name"],
                "max_seats": inst["max_seats"],
                "is_reserve": bool(inst["is_reserve"]),
                "seats": seats.get(inst["id"], []),
            }
            for inst in instance_rows
        ]

    @staticmethod
    async def division_teams_on(
        db: aiosqlite.Connection, division_id: int, *, committed_only: bool = False
    ) -> list[dict]:
        """`get_division_teams` on *db*: the teams of *division_id* with their seats, in
        `team_order_key`'s order, read on the connection a caller already holds. It writes nothing
        and commits nothing."""
        from leaguebot.core.services.seasons.season_lifecycle_service import uncommitted_seat_excluded

        instance_rows = await (
            await db.execute(
                "SELECT id, name, full_name, max_seats, is_reserve "
                "FROM team_instances WHERE division_id = ?",
                (division_id,),
            )
        ).fetchall()
        instance_rows = sorted(
            instance_rows,
            key=lambda r: team_order_key(r["is_reserve"], r["full_name"], r["name"]),
        )
        teams = []
        for inst in instance_rows:
            # *committed_only* reads a seat held by a driver whose placement is not yet
            # confirmed as empty: that driver is outside the championship.
            seat_rows = await (
                await db.execute(
                    "SELECT ts.seat_number, dp.id AS driver_profile_id, dp.discord_user_id, "
                    "dp.is_test_driver, dp.test_display_name "
                    "FROM team_seats ts "
                    "LEFT JOIN driver_profiles dp ON dp.id = ts.driver_profile_id "
                    + (f"AND {uncommitted_seat_excluded('ts')} " if committed_only else "")
                    + "WHERE ts.team_instance_id = ? ORDER BY ts.seat_number",
                    (inst["id"],),
                )
            ).fetchall()
            teams.append({
                "id": inst["id"],
                "name": inst["name"],
                "full_name": inst["full_name"],
                "max_seats": inst["max_seats"],
                "is_reserve": bool(inst["is_reserve"]),
                "seats": [
                    {
                        "seat_number": s["seat_number"],
                        "driver_profile_id": s["driver_profile_id"],
                        "discord_user_id": s["discord_user_id"],
                        "is_test_driver": bool(s["is_test_driver"]),
                        "test_display_name": s["test_display_name"],
                    }
                    for s in seat_rows
                ],
            })
        return teams


# ---------------------------------------------------------------------------
# Finding a team from what a league typed
# ---------------------------------------------------------------------------

#: A Discord ID typed out: 17 to 20 digits. Longer than any shorthand may be, so never one.
_DISCORD_ID_RE = re.compile(r"^\d{17,20}$", re.ASCII)

_HOW_TO_NAME_A_TEAM = "Name a team by its shorthand."


@dataclass(frozen=True)
class TeamReference:
    """What a typed team resolved to: the team, or why it names none."""

    team: Mapping | None = None
    refusal: str | None = None


def resolve_team_reference(
    text: str | None, teams: Sequence[Mapping], *, scope: str = ""
) -> TeamReference:
    """The team of *teams* whose shorthand *text* is, ignoring case, or why it names none.

    A team is typed by its **shorthand** and by nothing else: the commands offer it by autocomplete,
    and pasted text — a results submission — takes it alone. The full name is only
    ever shown, and the role is only for mentioning the team, so neither names one here.

    A role mention, ``@everyone``, ``@here``, a mention of a member and a Discord ID typed out
    each look like something a league might type for a team, and each is refused saying what
    it is, rather than as a shorthand no team has.

    *teams* are mappings carrying ``name``, the shorthand, as ``TeamService.get_teams_with_roles``
    and ``resolve_division_team`` return them. *scope* finishes the refusal of a shorthand no
    team holds — " of this division".
    """
    typed = (text or "").strip()
    if not typed:
        return TeamReference(refusal=f"No team was named. {_HOW_TO_NAME_A_TEAM}")

    if typed.lower() in ("@everyone", "@here"):
        return TeamReference(
            refusal=f"`{typed.lower()}` is not a team. {_HOW_TO_NAME_A_TEAM}"
        )
    if parse_role_mention(typed) is not None:
        return TeamReference(
            refusal=f"{typed} is a role, and a role does not name a team. {_HOW_TO_NAME_A_TEAM}"
        )
    if parse_user_mention(typed) is not None:
        return TeamReference(refusal=f"{typed} is a member, not a team. {_HOW_TO_NAME_A_TEAM}")
    if _DISCORD_ID_RE.match(typed):
        return TeamReference(
            refusal=f"`{typed}` is a Discord ID, not a team. {_HOW_TO_NAME_A_TEAM}"
        )

    folded = typed.casefold()
    match = next((t for t in teams if (t.get("name") or "").casefold() == folded), None)
    if match is None:
        return TeamReference(refusal=f"No team{scope} has the shorthand `{typed}`.")
    return TeamReference(team=match)


async def division_team_references(db, division_id: int) -> list[dict]:
    """Every team of the division, as ``resolve_team_reference`` reads a team, on *db*.

    Each carries ``id``, ``name`` (its shorthand), ``full_name``, ``is_reserve`` and
    ``role_id`` — the last through the server's mapping, which is keyed by the shorthand, and
    None for a team with no role.
    """
    rows = await (
        await db.execute(
            "SELECT ti.id, ti.name, ti.full_name, ti.is_reserve, trc.role_id "
            "FROM team_instances ti "
            "LEFT JOIN team_role_configs trc ON trc.team_name = ti.name "
            "WHERE ti.division_id = ? ORDER BY ti.is_reserve, ti.id",
            (division_id,),
        )
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "full_name": r["full_name"],
            "is_reserve": bool(r["is_reserve"]),
            "role_id": r["role_id"],
        }
        for r in rows
    ]


async def resolve_division_team(db_path: str, division_id: int, text: str | None) -> TeamReference:
    """The team of the division whose shorthand *text* is.

    A team with no role is found like any other: the Reserve team's role may be cleared, and a
    driver must still be placed into it.
    """
    async with get_connection(db_path) as db:
        teams = await division_team_references(db, division_id)
    return resolve_team_reference(text, teams, scope=" of this division")


# ---------------------------------------------------------------------------
# Naming a recorded team
# ---------------------------------------------------------------------------

async def team_names_for_instances(db_path: str, instance_ids) -> dict[int, str]:
    """The full name of each division team in *instance_ids*, keyed by its id.

    The full name is what every post and graphic shows. A graphic finds the team's
    artwork by its shorthand instead, from ``team_artwork_keys_for_instances``.

    A result, and a constructors row, record the division's **team**, never its Discord role:
    a role is resolved to the team once, when a submission types it, and a league may replace it
    mid-season. So every post and graphic names a recorded team from here, and none asks Discord
    about a role that may since have been deleted. An id holding no team is simply absent from the
    answer.
    """
    ids = sorted({int(i) for i in instance_ids})
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    async with get_connection(db_path) as db:
        rows = await (
            await db.execute(
                f"SELECT id, full_name FROM team_instances WHERE id IN ({marks})",  # noqa: S608
                ids,
            )
        ).fetchall()
    return {int(r["id"]): r["full_name"] for r in rows}


async def team_artwork_keys_for_instances(db_path: str, instance_ids) -> dict[int, str]:
    """The shorthand of each division team in *instance_ids*, keyed by its id.

    The shorthand names the team's artwork file: a graphic draws the full name, from
    ``team_names_for_instances``, and finds the badge by this. An id holding no team is simply
    absent from the answer.
    """
    ids = sorted({int(i) for i in instance_ids})
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    async with get_connection(db_path) as db:
        rows = await (
            await db.execute(
                f"SELECT id, name FROM team_instances WHERE id IN ({marks})",  # noqa: S608
                ids,
            )
        ).fetchall()
    return {int(r["id"]): r["name"] for r in rows}


# ---------------------------------------------------------------------------
# Row helper
# ---------------------------------------------------------------------------

def _row_to_default_team(row: aiosqlite.Row) -> DefaultTeam:
    return DefaultTeam(
        id=row["id"],
        name=row["name"],
        full_name=row["full_name"],
        max_seats=row["max_seats"],
        is_reserve=bool(row["is_reserve"]),
    )
