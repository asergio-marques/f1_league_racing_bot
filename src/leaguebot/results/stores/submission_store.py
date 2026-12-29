"""Every write to a round's submission and its review: the round's row (`round_submission_channels`), which holds where
the two stand, the messages of their prompts and the message saying that the round waits; a resubmission's sessions
held until the last is in (`resubmission_drafts`); the points-configuration pickers standing in a submission
(`config_choices`); and the warnings standing in a locked channel (`review_lock_warnings`).

Every write that opens, closes, forgets or moves a submission drops its pickers' rows with it, so that none outlives
the channel its message stands in. Ending a resubmission does not: the review that opens next reads its pickers, to
close their messages.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.results.models.points_config import SessionType

# ── The submission ──────────────────────────────────────────────────────────────────────────────


async def open_submission(
    db: aiosqlite.Connection, round_id: int, channel_id: int, created_at: datetime
) -> None:
    """Record a round's submission as open in a channel just made, in place of a closed one, or of one a restart
    left behind."""
    await forget(db, round_id)
    await db.execute(
        "INSERT INTO round_submission_channels (round_id, channel_id, created_at, closed) "
        "VALUES (?, ?, ?, 0)",
        (round_id, channel_id, created_at.isoformat()),
    )


async def close(db: aiosqlite.Connection, round_id: int) -> None:
    """Close a round's submission: nothing more is taken there."""
    await db.execute(
        "UPDATE round_submission_channels SET closed = 1 WHERE round_id = ?", (round_id,)
    )
    await _drop_choices(db, round_id)


async def forget(db: aiosqlite.Connection, round_id: int) -> None:
    """Forget a round's submission, which ends the conversation held in it."""
    await db.execute("DELETE FROM round_submission_channels WHERE round_id = ?", (round_id,))
    await _drop_choices(db, round_id)


async def forget_in_channel(db: aiosqlite.Connection, round_id: int, channel_id: int) -> None:
    """Forget a round's submission as its channel goes, where it is still held in that channel. The pickers go
    whichever it is held in."""
    await db.execute(
        "DELETE FROM round_submission_channels WHERE round_id = ? AND channel_id = ?",
        (round_id, channel_id),
    )
    await _drop_choices(db, round_id)


async def move_to_channel(
    db: aiosqlite.Connection, round_id: int, old_channel_id: int, channel_id: int
) -> None:
    """Point a round's submission at the channel made in place of a deleted one, with no message of the deleted one
    left named."""
    await db.execute(
        "UPDATE round_submission_channels SET channel_id = ?, prompt_message_id = NULL, "
        "prompt_message_ids = NULL, appeals_prompt_message_id = NULL, "
        "appeals_prompt_message_ids = NULL, approval_message_id = NULL, "
        "approval_message_ids = NULL, resubmit_prompt_message_id = NULL, "
        "waiting_message_id = NULL, waiting_for = NULL "
        "WHERE round_id = ? AND channel_id = ?",
        (channel_id, round_id, old_channel_id),
    )
    await _drop_choices(db, round_id)


async def delete_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete the submissions of *round_ids* and their pickers. A resubmission's drafts are
    `delete_rounds_drafts`', since an erased season keeps them."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM round_submission_channels WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )
    await db.execute(
        f"DELETE FROM config_choices WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


async def forget_server(db: aiosqlite.Connection) -> None:
    """Forget, in every submission, the messages of its review's prompt, of its resubmission's announcement and
    saying that it waits, by which they would be edited or deleted, and drop every picker: they stand on a server
    the bot is leaving."""
    await db.execute(
        "UPDATE round_submission_channels "
        "SET prompt_message_id = NULL, prompt_message_ids = NULL, "
        "resubmit_prompt_message_id = NULL, waiting_message_id = NULL, waiting_for = NULL"
    )
    await db.execute("DELETE FROM config_choices")


# ── The wait ────────────────────────────────────────────────────────────────────────────────────


async def record_waiting_message(
    db: aiosqlite.Connection, round_id: int, message_id: int, waiting_for: str
) -> None:
    """Record the message saying that a round waits, and the numbers of the rounds it names."""
    await db.execute(
        "UPDATE round_submission_channels SET waiting_message_id = ?, waiting_for = ? "
        "WHERE round_id = ?",
        (message_id, waiting_for, round_id),
    )


async def forget_waiting_message(db: aiosqlite.Connection, round_id: int) -> None:
    """Forget the message saying that a round waits, taken down as its review opened."""
    await db.execute(
        "UPDATE round_submission_channels SET waiting_message_id = NULL, waiting_for = NULL "
        "WHERE round_id = ?",
        (round_id,),
    )


# ── The review ──────────────────────────────────────────────────────────────────────────────────


async def open_review(db: aiosqlite.Connection, round_id: int) -> None:
    """Mark a round's submission as in review: its results are in."""
    await db.execute(
        "UPDATE round_submission_channels SET in_penalty_review = 1 WHERE round_id = ?",
        (round_id,),
    )


async def mark_results_posted(db: aiosqlite.Connection, round_id: int) -> None:
    """Mark a round's interim results as posted, so that a review opened again posts none twice."""
    await db.execute(
        "UPDATE round_submission_channels SET results_posted = 1 WHERE round_id = ?",
        (round_id,),
    )


# ── The messages of its prompts ─────────────────────────────────────────────────────────────────
#
# A prompt may stand in several messages: the one kept by itself carries the buttons, and the list, as JSON, is every
# message in order.


async def record_review_prompt(
    db: aiosqlite.Connection, round_id: int, message_id: int | None, message_ids: str | None, *,
    results_posted: bool,
) -> None:
    """Record the messages the penalty review's prompt stands in, None where it stands in none. *results_posted*
    marks the interim results as posted with it; where it is false the mark is left as it stands."""
    await db.execute(
        "UPDATE round_submission_channels SET prompt_message_id = ?, prompt_message_ids = ?, "
        "results_posted = CASE WHEN ? THEN 1 ELSE results_posted END WHERE round_id = ?",
        (message_id, message_ids, int(results_posted), round_id),
    )


async def record_appeals_prompt(
    db: aiosqlite.Connection, round_id: int, message_id: int, message_ids: str
) -> None:
    """Record the messages the appeals review's prompt stands in."""
    await db.execute(
        "UPDATE round_submission_channels SET appeals_prompt_message_id = ?, "
        "appeals_prompt_message_ids = ? WHERE round_id = ?",
        (message_id, message_ids, round_id),
    )


async def record_approval_question(
    db: aiosqlite.Connection, round_id: int, message_id: int, message_ids: str
) -> None:
    """Record the messages the approval question stands in: the penalty review's or the appeals', which never stand
    together (#783)."""
    await db.execute(
        "UPDATE round_submission_channels SET approval_message_id = ?, "
        "approval_message_ids = ? WHERE round_id = ?",
        (message_id, message_ids, round_id),
    )


async def forget_approval_question(db: aiosqlite.Connection, round_id: int) -> None:
    """Forget a round's approval question, whichever messages it stands in."""
    await db.execute(
        "UPDATE round_submission_channels SET approval_message_id = NULL, "
        "approval_message_ids = NULL WHERE round_id = ?",
        (round_id,),
    )


async def forget_approval_question_in(
    db: aiosqlite.Connection, round_id: int, message_ids: Sequence[int]
) -> None:
    """Forget a round's approval question where the message with its buttons is one of *message_ids*, so that a
    question asked since is left named."""
    marks = ", ".join("?" for _ in message_ids)
    await db.execute(
        "UPDATE round_submission_channels SET approval_message_id = NULL, "
        "approval_message_ids = NULL WHERE round_id = ? "  # noqa: S608
        f"AND approval_message_id IN ({marks})",
        (round_id, *message_ids),
    )


# ── A resubmission ──────────────────────────────────────────────────────────────────────────────


async def begin_resubmission(
    db: aiosqlite.Connection, round_id: int, started_by: int, change_id: int
) -> None:
    """Mark a round as being resubmitted, by whom and by which change. It starts from nothing, whatever an earlier
    attempt left."""
    await db.execute(
        "UPDATE round_submission_channels SET resubmitting = 1, resubmit_started_by = ?, "
        "resubmission_change = ? WHERE round_id = ?",
        (started_by, change_id, round_id),
    )
    await _drop_drafts(db, round_id)


async def record_resubmission_announcement(
    db: aiosqlite.Connection, round_id: int, message_id: int
) -> None:
    """Record the message that announces a resubmission, for a restart to take its button down."""
    await db.execute(
        "UPDATE round_submission_channels SET resubmit_prompt_message_id = ? "
        "WHERE round_id = ?",
        (message_id, round_id),
    )


async def save_draft(
    db: aiosqlite.Connection, round_id: int, session_type: SessionType, status: str,
    rows: Sequence[Any], fl_override: int | None, config_name: str | None, submitted_by: int,
) -> None:
    """Hold one session of a resubmission, in place of the one held before."""
    await db.execute(
        "INSERT OR REPLACE INTO resubmission_drafts "
        "(round_id, session_type, status, rows_json, config_name, submitted_by) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            round_id, session_type.value, status,
            json.dumps({"rows": rows, "fl_override": fl_override}),
            config_name, submitted_by,
        ),
    )


async def end_resubmission(
    db: aiosqlite.Connection, round_id: int, *, replaced: bool
) -> None:
    """End a round's resubmission: its mark, its announcement's message and its drafts go, so that the next asks for
    the first session again.
    *replaced* is whether its results took the place of the earlier ones, which then are still to be posted; one
    cancelled or cut short leaves the earlier ones as they stand. The pickers are left for the review to close."""
    if replaced:
        await db.execute(
            "UPDATE round_submission_channels SET resubmitting = 0, results_posted = 0, "
            "resubmit_prompt_message_id = NULL WHERE round_id = ?",
            (round_id,),
        )
    else:
        await db.execute(
            "UPDATE round_submission_channels SET resubmitting = 0, "
            "resubmit_prompt_message_id = NULL WHERE round_id = ?",
            (round_id,),
        )
    await _drop_drafts(db, round_id)


async def _drop_drafts(db: aiosqlite.Connection, round_id: int) -> None:
    await db.execute("DELETE FROM resubmission_drafts WHERE round_id = ?", (round_id,))


async def delete_rounds_drafts(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete what a resubmission of any of *round_ids* holds."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM resubmission_drafts WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


# ── The points-configuration pickers ────────────────────────────────────────────────────────────


async def record_choice(
    db: aiosqlite.Connection, message_id: int, channel_id: int, round_id: int, session_type: str, *,
    resubmission: bool,
) -> None:
    """Record a picker as it is posted, so that its session's being entered, or the end of the resubmission it stands
    in, can take it down. A resubmission's names the change that started it."""
    await db.execute(
        "INSERT OR REPLACE INTO config_choices "
        "(message_id, channel_id, round_id, session_type, resubmission, resubmission_change) "
        "VALUES (?, ?, ?, ?, ?, "
        "(SELECT resubmission_change FROM round_submission_channels "
        "WHERE round_id = ? AND ?))",
        (
            message_id, channel_id, round_id, session_type, int(resubmission), round_id,
            int(resubmission),
        ),
    )


async def drop_choice(db: aiosqlite.Connection, message_id: int) -> None:
    """Drop one picker, taken down or pressed."""
    await db.execute("DELETE FROM config_choices WHERE message_id = ?", (message_id,))


async def _drop_choices(db: aiosqlite.Connection, round_id: int) -> None:
    await db.execute("DELETE FROM config_choices WHERE round_id = ?", (round_id,))


# ── The locked channel's warnings ───────────────────────────────────────────────────────────────


async def record_lock_warning(
    db: aiosqlite.Connection, message_id: int, channel_id: int, due_at: str
) -> None:
    """Record a warning posted in a locked channel, and when it is due to be taken down."""
    await db.execute(
        "INSERT OR REPLACE INTO review_lock_warnings (message_id, channel_id, due_at) "
        "VALUES (?, ?, ?)",
        (message_id, channel_id, due_at),
    )


async def drop_lock_warning(db: aiosqlite.Connection, message_id: int) -> None:
    """Drop a warning taken down."""
    await db.execute("DELETE FROM review_lock_warnings WHERE message_id = ?", (message_id,))
