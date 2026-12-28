"""Every write to where results' posts stand: each session's table (`session_results_posts`), each round's standings
(`round_standings_posts`), a division's opening and final classifications (`classification_posts`), and the notes of
what was called off (`called_off_notes`).

A posting's ids sit on a row that is the posting's own [ARC-PST-008], never on the results or the standings it
shows: a resubmission deletes a round's sessions and writes them again, and a recomputation reorders and drops
standings, and the record stands through both with nothing copying it across. Each keeps the channel it was posted
in beside its ids, so that a channel moved since never aims a deletion at the wrong one.

The names of the two championships, and of the columns that hold each one's posting, are here for the reads to share.
"""
from __future__ import annotations

import json
from collections.abc import Sequence

import aiosqlite

from leaguebot.core.models.classification_occasion import ClassificationOccasion

#: The two championships, in the order they are posted.
STANDINGS_DRIVERS = "drivers"
STANDINGS_CONSTRUCTORS = "constructors"

#: Championship → the column naming the message that carries it, on `round_standings_posts` and on
#: `classification_posts` alike.
STANDINGS_ID_COLUMNS = {
    STANDINGS_DRIVERS: "standings_message_id",
    STANDINGS_CONSTRUCTORS: "constructor_standings_message_id",
}

#: The same two, for the chunk list each posting occupies (#345).
STANDINGS_IDS_COLUMNS = {
    STANDINGS_DRIVERS: "standings_message_ids",
    STANDINGS_CONSTRUCTORS: "constructor_standings_message_ids",
}

#: The same two, for the channel each championship was posted in.
STANDINGS_CHANNEL_COLUMNS = {
    STANDINGS_DRIVERS: "standings_message_channel_id",
    STANDINGS_CONSTRUCTORS: "constructor_standings_message_channel_id",
}

#: A posting of a round whose session was not entered again: the condition on `session_results_posts`, taking the
#: round's id twice. Shared with the read that finds their messages, so that what is read is what is deleted.
UNENTERED = (
    "round_id = ? AND session_type NOT IN "
    "(SELECT session_type FROM session_results WHERE round_id = ?)"
)

# ── A session's table ───────────────────────────────────────────────────────────────────────────


async def record_session_post(
    db: aiosqlite.Connection, round_id: int, division_id: int, session_type: str,
    message_ids: Sequence[int], channel_id: int,
) -> None:
    """Record a session's posting, one for each session of a round: a new one replaces the old in place."""
    await db.execute(
        "INSERT INTO session_results_posts (round_id, division_id, session_type, "
        "results_message_id, results_message_ids, results_message_channel_id) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(round_id, session_type) DO UPDATE SET "
        "results_message_id = excluded.results_message_id, "
        "results_message_ids = excluded.results_message_ids, "
        "results_message_channel_id = excluded.results_message_channel_id",
        (
            round_id, division_id, session_type, message_ids[0], json.dumps(list(message_ids)),
            channel_id,
        ),
    )


async def note_session_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int
) -> None:
    """Note the channel of each of a division's session postings that recorded none, before they are carried to the
    results channel the division has moved to."""
    await db.execute(
        "UPDATE session_results_posts SET results_message_channel_id = ? "
        "WHERE division_id = ? AND results_message_channel_id IS NULL",
        (channel_id, division_id),
    )


async def forget_unentered_session_posts(db: aiosqlite.Connection, round_id: int) -> None:
    """Forget the postings of a round whose session was not entered again (`UNENTERED`)."""
    await db.execute(
        f"DELETE FROM session_results_posts WHERE {UNENTERED}",  # noqa: S608
        (round_id, round_id),
    )


async def delete_session_posts(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete the records of every session's posting of *round_ids*."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM session_results_posts WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


# ── The standings and the classifications ───────────────────────────────────────────────────────


async def record_standings_post(
    db: aiosqlite.Connection, round_id: int, division_id: int, championship: str,
    message_id: int | None, *, message_ids: str | None, channel_id: int | None,
) -> None:
    """Record where one championship's standings after a round stand, the other's left as they are. *message_ids*
    is the posting's chunk list as JSON. A *message_id* of None clears the record, the channel with it."""
    column = STANDINGS_ID_COLUMNS[championship]
    list_column = STANDINGS_IDS_COLUMNS[championship]
    channel_column = STANDINGS_CHANNEL_COLUMNS[championship]
    await db.execute(
        f"INSERT INTO round_standings_posts (round_id, division_id, {column}, "  # noqa: S608
        f"{list_column}, {channel_column}) VALUES (?, ?, ?, ?, ?) "
        f"ON CONFLICT(round_id) DO UPDATE SET {column} = excluded.{column}, "
        f"{list_column} = excluded.{list_column}, {channel_column} = excluded.{channel_column}",
        (round_id, division_id, message_id, message_ids, channel_id if message_id else None),
    )


async def record_classification_post(
    db: aiosqlite.Connection, division_id: int, occasion: ClassificationOccasion, championship: str,
    message_id: int | None, *, message_ids: str | None, channel_id: int | None,
) -> None:
    """Record where one championship of a division's opening or final classification stands, as
    `record_standings_post` does a round's."""
    column = STANDINGS_ID_COLUMNS[championship]
    list_column = STANDINGS_IDS_COLUMNS[championship]
    channel_column = STANDINGS_CHANNEL_COLUMNS[championship]
    await db.execute(
        f"INSERT INTO classification_posts (division_id, occasion, {column}, "  # noqa: S608
        f"{list_column}, {channel_column}) VALUES (?, ?, ?, ?, ?) "
        f"ON CONFLICT(division_id, occasion) DO UPDATE SET {column} = excluded.{column}, "
        f"{list_column} = excluded.{list_column}, {channel_column} = excluded.{channel_column}",
        (division_id, occasion.value, message_id, message_ids, channel_id if message_id else None),
    )


async def note_standings_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int
) -> None:
    """Note the channel of each of a division's standings postings that recorded none, before they are carried to
    the standings channel the division has moved to."""
    for championship, anchor in STANDINGS_ID_COLUMNS.items():
        channel = STANDINGS_CHANNEL_COLUMNS[championship]
        await db.execute(
            f"UPDATE round_standings_posts SET {channel} = ? WHERE division_id = ? "  # noqa: S608
            f"AND {anchor} IS NOT NULL AND {channel} IS NULL",
            (channel_id, division_id),
        )


async def delete_standings_posts(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete the records of the standings posted for *round_ids*."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM round_standings_posts WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


# ── What was called off ─────────────────────────────────────────────────────────────────────────


async def record_called_off_note(
    db: aiosqlite.Connection, division_id: int, round_id: int | None, channel_kind: str,
    channel_id: int, message_id: int,
) -> None:
    """Record the note of a round called off, or, with no round, of its division, in place of the one that
    stood in that kind of channel for the same thing."""
    if round_id is None:
        await db.execute(
            "DELETE FROM called_off_notes WHERE division_id = ? AND round_id IS NULL "
            "AND channel_kind = ?",
            (division_id, channel_kind),
        )
    else:
        await db.execute(
            "DELETE FROM called_off_notes WHERE round_id = ? AND channel_kind = ?",
            (round_id, channel_kind),
        )
    await db.execute(
        "INSERT INTO called_off_notes (division_id, round_id, channel_id, message_id, "
        "channel_kind) VALUES (?, ?, ?, ?, ?)",
        (division_id, round_id, str(channel_id), str(message_id), channel_kind),
    )


async def delete_rounds_notes(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete the records of the notes that *round_ids* were called off."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM called_off_notes WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


async def delete_divisions(db: aiosqlite.Connection, division_ids: Sequence[int]) -> None:
    """Delete what is recorded against *division_ids*: every called-off note, their rounds' included, and their
    opening and final classifications."""
    marks = ", ".join("?" for _ in division_ids)
    await db.execute(
        f"DELETE FROM called_off_notes WHERE division_id IN ({marks})",  # noqa: S608
        tuple(division_ids),
    )
    await db.execute(
        f"DELETE FROM classification_posts WHERE division_id IN ({marks})",  # noqa: S608
        tuple(division_ids),
    )
