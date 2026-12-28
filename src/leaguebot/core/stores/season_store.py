"""Every write to the league's seasons (`seasons`), and to the questions their reviews have standing
(`season_review_prompts`), one row to each question.
"""
from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from datetime import date
from typing import Any

import aiosqlite

from leaguebot.core.models.season import SeasonStage, SeasonStatus, status_of_stage
from leaguebot.framework.db.database import inserted_id


async def insert_season(
    db: aiosqlite.Connection, *, start_date: date, season_number: int, game_edition: int
) -> int:
    """Open a season being set up, in Configuration; its id."""
    cursor = await db.execute(
        "INSERT INTO seasons (start_date, status, season_number, game_edition, stage) "
        "VALUES (?, 'SETUP', ?, ?, ?)",
        (
            start_date.isoformat(),
            season_number,
            game_edition,
            SeasonStage.CONFIGURATION.value,
        ),
    )
    return inserted_id(cursor)


async def move_stage(
    db: aiosqlite.Connection,
    season_id: int,
    target: SeasonStage,
    *,
    only_from: Collection[SeasonStage],
) -> bool:
    """Move a season to *target*, with the status that goes with it, where it stands in one of *only_from*;
    whether it moved."""
    stages = sorted(stage.value for stage in only_from)
    cursor = await db.execute(
        "UPDATE seasons SET status = ?, stage = ? "
        f"WHERE id = ? AND stage IN ({','.join('?' for _ in stages)})",
        (status_of_stage(target).value, target.value, season_id, *stages),
    )
    return cursor.rowcount > 0


async def activate(db: aiosqlite.Connection, season_id: int) -> bool:
    """Make a season active, where it is still being set up and in Placements; whether it moved. The trigger
    ``seasons_stage_follow_status`` takes the stage to Ongoing with the status."""
    cursor = await db.execute(
        "UPDATE seasons SET status = ? WHERE id = ? AND status = 'SETUP' AND stage = 'PLACEMENTS'",
        (SeasonStatus.ACTIVE.value, season_id),
    )
    return cursor.rowcount > 0


async def delete_season(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete a season's own row, everything that points at it having gone."""
    await db.execute("DELETE FROM seasons WHERE id = ?", (season_id,))


async def record_question(
    db: aiosqlite.Connection,
    *,
    message_id: int,
    season_id: int,
    channel_id: int,
    reviewer_id: int,
    review: str,
    report_message_ids: Sequence[int],
    posted_at: str,
    evidence: Any,
    verb: str,
) -> None:
    """Record a review's question as standing: the message with its button, those of its report, and the
    evidence the report was computed from."""
    await db.execute(
        "INSERT INTO season_review_prompts "
        "(message_id, season_id, channel_id, reviewer_id, review, report_message_ids, "
        "posted_at, evidence, verb) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            message_id, season_id, channel_id, reviewer_id, review,
            json.dumps(list(report_message_ids)), posted_at, json.dumps(evidence), verb,
        ),
    )


async def forget_question(db: aiosqlite.Connection, message_id: int) -> None:
    """Forget the question whose button is on *message_id*."""
    await db.execute("DELETE FROM season_review_prompts WHERE message_id = ?", (message_id,))


async def delete_season_questions(db: aiosqlite.Connection, season_id: int) -> None:
    """Forget every question of a season."""
    await db.execute("DELETE FROM season_review_prompts WHERE season_id = ?", (season_id,))


async def clear_questions(db: aiosqlite.Connection) -> None:
    """Forget every question, as the bot leaves the server."""
    await db.execute("DELETE FROM season_review_prompts")
