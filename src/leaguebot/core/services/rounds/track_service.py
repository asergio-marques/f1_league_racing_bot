"""Track service — queries against the ``tracks`` database table.

Provides application-layer access to the 28 F1 circuits the schema baseline seeds.
The retired ``track_rpc_params`` CRUD functions have been removed along with that table.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from leaguebot.framework.db.database import get_connection

if TYPE_CHECKING:
    import aiosqlite


async def get_all_tracks(db: "aiosqlite.Connection") -> list:
    """Return all track rows ordered by numeric id.

    Each row is an :class:`aiosqlite.Row` with keys:
    ``id``, ``name``, ``gp_name``, ``location``, ``country``, ``mu``, ``sigma``.
    """
    cursor = await db.execute(
        "SELECT id, name, gp_name, location, country, mu, sigma FROM tracks ORDER BY id"
    )
    return list(await cursor.fetchall())


async def list_tracks(db_path: str, *, timeout: float | None = None) -> list:
    """Every track (see :func:`get_all_tracks`), read on a connection of the service's own.

    *timeout* is how long SQLite waits for a lock; the circuit autocomplete passes its shorter
    wait, since it has three seconds to answer.
    """
    async with get_connection(db_path, timeout=timeout) as db:
        return await get_all_tracks(db)


async def get_track_by_name(db: "aiosqlite.Connection", name: str):
    """Return the track row whose ``name`` matches exactly, or ``None`` if absent.

    Args:
        db: Open aiosqlite connection.
        name: Canonical circuit name (e.g. ``"Silverstone Circuit"``).
    """
    cursor = await db.execute(
        "SELECT id, name, gp_name, location, country, mu, sigma FROM tracks WHERE name = ?",
        (name,),
    )
    return await cursor.fetchone()


def grand_prix_named(gp_name: str | None, track_name: str | None) -> str:
    """The grand prix a round is named by, given what the registry holds for its circuit.

    The rule for a picture's mandatory field naming the grand prix (the results and standings
    pictures, the previews): the registry's grand prix where the circuit has one, else the
    circuit itself, so that the field is never left blank; and nothing for a round with no
    track. *gp_name* is the registry's ``gp_name`` for *track_name*, ``None`` where the
    registry holds no such circuit.

    A picture whose field is optional and empties where the registry does not match
    (the verdict banner and card, the attendance sheet) does not use it.
    """
    if not track_name:
        return ""
    return gp_name or track_name


async def grand_prix_on(db: "aiosqlite.Connection", track_name: str | None) -> str:
    """The grand prix a round at *track_name* is named by, as :func:`grand_prix_named` gives it.

    The registry is read here, by the circuit's name; ``""`` where the round has no track.
    """
    if not track_name:
        return ""
    row = await get_track_by_name(db, track_name)
    return grand_prix_named(None if row is None else row["gp_name"], track_name)


#: The most digits a number can have and always fit SQLite's 64-bit integer.
_LONGEST_ID = 18


async def resolve_track_name(db: "aiosqlite.Connection", raw: str) -> str | None:
    """Return the canonical track name *raw* refers to, or ``None`` if it names none.

    Accepts every form a league manager can actually arrive at:

    - a bare id, ``14`` or ``04``;
    - a canonical name, in any case — ``Hungaroring``, ``hungaroring``;
    - the label the autocomplete *displays*, ``14 – Hungaroring``.

    The last of those is the reason this exists. The autocomplete offers the label as
    its display name and the bare track name as its value, so **choosing** a suggestion
    sends a clean name. A manager who types or pastes what they see on screen instead —
    or edits a previous command in place — sends the label, which matched neither the id
    branch nor the exact-name branch and was rejected as an unknown track. Both the en
    dash the autocomplete uses and the hyphen a keyboard produces are accepted, since
    the two are indistinguishable to the person reading the list.

    A number longer than ``_LONGEST_ID`` digits names no track, and is not looked up: SQLite
    would raise on it.
    """
    candidate = raw.strip()
    if not candidate:
        return None

    # "14 – Hungaroring" → the id, which is authoritative; the name after the dash is
    # only what was displayed alongside it.
    for dash in ("–", "—", "-"):
        head, sep, tail = candidate.partition(dash)
        if sep and head.strip().isdecimal():
            candidate = head.strip()
            break
        # A hyphen inside a circuit name ("Spa-Francorchamps") is not a separator, so
        # only a numeric head counts as one and anything else falls through untouched.

    if candidate.isdecimal():
        if len(candidate) > _LONGEST_ID:
            return None
        cursor = await db.execute(
            "SELECT name FROM tracks WHERE id = ?", (int(candidate),)
        )
    else:
        cursor = await db.execute(
            "SELECT name FROM tracks WHERE LOWER(name) = LOWER(?)", (candidate,)
        )
    row = await cursor.fetchone()
    return row["name"] if row else None


async def get_track_name_map(db: "aiosqlite.Connection") -> dict[str, str]:
    """Return a ``{str(id): name}`` mapping for all track rows.

    Keys are plain integer strings (e.g. ``"1"``, ``"12"``).
    Used by cogs and services that store track IDs as strings.
    """
    cursor = await db.execute("SELECT id, name FROM tracks ORDER BY id")
    rows = await cursor.fetchall()
    return {str(r["id"]): r["name"] for r in rows}


async def resolve_track(db_path: str, raw: str) -> str | None:
    """The canonical track name *raw* refers to (see :func:`resolve_track_name`), or None,
    read on a connection of the service's own."""
    async with get_connection(db_path) as db:
        return await resolve_track_name(db, raw)
