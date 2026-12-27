"""review_prompts.py — The penalty review's prompts and the appeals records: the prompt
posted for the review, the appeals prompt, and the appeal records inserted and applied."""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.round import RoundFormat, RoundStatus
from leaguebot.core.services.seasons import season_service
from leaguebot.framework.services.posting.owned_channel_handler import post_in_owned_channel
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.results.models.points_config import SessionType
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.results.services.points.scoring import _recompute_session_points_on

if TYPE_CHECKING:
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
    from leaguebot.results.services.review.review_state import PenaltyReviewState, ReadServerConfig


async def channel_in_penalty_review_on(db: aiosqlite.Connection, channel_id: int) -> bool:
    """Whether *channel_id* is an open submission channel in penalty review, on a handed
    connection: not closed, not being resubmitted, and a round not yet final (the one reading
    of the rule the typing guard and the lock change share).

    A channel resubmitting is not: the round is still in review, but the manager is pasting
    its results again and the guard would delete every paste.
    """
    cursor = await db.execute(
        """
        SELECT round_id
        FROM round_submission_channels
        WHERE channel_id = ?
          AND closed = 0
          AND in_penalty_review = 1
          AND resubmitting = 0
        """,
        (channel_id,),
    )
    round_ids = [row["round_id"] for row in await cursor.fetchall()]
    for round_id in round_ids:
        facts = await season_service.round_facts_on(db, round_id)
        if facts is not None and facts.status != RoundStatus.FINAL:
            return True
    return False


async def is_channel_in_penalty_review(db_path: str, channel_id: int) -> bool:
    """Return True if *channel_id* belongs to an open submission channel in
    penalty-review state (all sessions submitted/cancelled, round not yet finalized)."""
    async with get_connection(db_path) as db:
        return await channel_in_penalty_review_on(db, channel_id)


async def _build_penalty_review_state(
    bot: LeagueBot,
    queue: ChangeQueue,
    server_config: ReadServerConfig,
    router: OutputRouter,
    attendance: AttendanceAfterReview,
    round_id: int,
    division_id: int,
    submission_channel_id: int,
) -> "PenaltyReviewState":
    """Reconstruct a :class:`~leaguebot.results.services.review.review_state.PenaltyReviewState` from the DB.

    Used by the changes that put a review's prompt up: the review-open and verdict changes
    (`review_open_change`, `review_verdicts`), which a restart also asks to put a review back,
    the appeals phase's included (``status = 'AWAITING_APPEAL_VERDICTS'``).
    """
    from leaguebot.results.services.review.review_state import PenaltyReviewState

    db_path: str = bot.db_path

    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)

        sr_cursor = await db.execute(
            "SELECT session_type FROM session_results WHERE round_id = ? AND status = 'ACTIVE'",
            (round_id,),
        )
        sr_rows = await sr_cursor.fetchall()

    round_number: int = facts.round_number if facts else 0
    division_name: str = facts.division_name if facts else ""
    is_sprint = facts is not None and facts.format is RoundFormat.SPRINT

    _stype_order = list(SessionType)
    session_types_present = sorted(
        [SessionType(r["session_type"]) for r in sr_rows],
        key=lambda s: _stype_order.index(s),
    )

    return PenaltyReviewState(
        round_id=round_id,
        division_id=division_id,
        submission_channel_id=submission_channel_id,
        session_types_present=session_types_present,
        db_path=db_path,
        bot=bot,
        queue=queue,
        server_config=server_config,
        router=router,
        attendance=attendance,
        round_number=round_number,
        division_name=division_name,
        is_sprint=is_sprint,
    )


@posts_in_a_job
async def send_review_prompt(
    bot: LeagueBot, sub_channel: discord.TextChannel, state: "PenaltyReviewState"
) -> list[int]:
    """Post the penalty review prompt of *state* in *sub_channel*, notifying nobody, in as many
    messages as it needs (#722), and register its view on the last, so that its buttons keep
    working across a restart. Gives every message's id in the order posted; *state* learns them too.

    The one place the prompt is sent, which the review's `post_review_prompt` job calls (#439).
    """
    from leaguebot.results.services.review.penalty_review_views import (
        PenaltyReviewView,
        _render_prompt_content,
    )

    view = PenaltyReviewView(state=state)
    content = await _render_prompt_content(state)
    parts = await post_in_owned_channel(
        sub_channel, content, mentions=discord.AllowedMentions.none(), view=view
    )
    state.prompt_message_ids = parts
    state.prompt_message_id = parts[-1]
    bot.add_view(view, message_id=parts[-1])
    return parts


@posts_in_a_job
async def send_appeals_prompt(
    bot: LeagueBot, sub_channel: discord.TextChannel, state: "PenaltyReviewState"
) -> list[int]:
    """Post the appeals review prompt of *state* in *sub_channel*, notifying nobody, in as many
    messages as it needs (#722), and register its view on the last, so that its buttons keep
    working across a restart. Gives every message's id in the order posted; *state* learns them too.

    The one place the appeals prompt is sent, which `_post_appeals_prompt` and the queue's
    `post_appeals_prompt` job both call (#439).
    """
    from leaguebot.results.services.review.appeals_review_views import (
        AppealsReviewView,
        _render_appeals_prompt_content,
    )

    appeals_view = AppealsReviewView(state=state)
    content = await _render_appeals_prompt_content(state)
    parts = await post_in_owned_channel(
        sub_channel, content, mentions=discord.AllowedMentions.none(), view=appeals_view
    )
    state.appeals_prompt_message_ids = parts
    state.appeals_prompt_message_id = parts[-1]
    bot.add_view(appeals_view, message_id=parts[-1])
    return parts


async def _insert_appeal_records_on(
    db: aiosqlite.Connection,
    staged_appeals: list,
    applied_pr: list[dict],
    actor_id: int,
    *,
    now: datetime,
) -> list[dict]:
    """Write one ``appeal_records`` row per upheld correction on *db*, committing nothing.

    *applied_pr* are the penalty records the corrections were applied as, in the order the
    corrections were staged. Each appeal keeps its own author and time where it was read back
    from the round (#345), and is given *now* otherwise. Returns the records written, shaped as
    the verdict announcement reads them.
    """
    records: list[dict] = []
    now_str = now.isoformat()
    for sp, pr in zip(staged_appeals, applied_pr):
        race_result_id = pr.get("race_result_id")
        qual_result_id = pr.get("qual_result_id")
        cursor = await db.execute(
            """
            INSERT INTO appeal_records (
                race_result_id, qual_result_id,
                status, penalty_type, time_seconds,
                description, justification, submitted_by, submitted_at,
                announcement_channel_id
            ) VALUES (?, ?, 'UPHELD', ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                race_result_id,
                qual_result_id,
                sp.penalty_type,
                sp.penalty_seconds,
                sp.description,
                sp.justification,
                # An appeal read back from the round keeps its own author and time (#345).
                sp.decided_by or str(actor_id),
                sp.decided_at or now_str,
            ),
        )
        records.append(
            {
                "id": cursor.lastrowid,
                "race_result_id": race_result_id,
                "qual_result_id": qual_result_id,
                "driver_user_id": sp.driver_user_id,
                "penalty_type": sp.penalty_type,
                "time_seconds": sp.penalty_seconds,
                "description": sp.description,
                "justification": sp.justification,
                "submitted_by": sp.decided_by or str(actor_id),
                "announcement_channel_id": None,
            }
        )
    return records


async def _apply_staged_appeals_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    staged_appeals: list,
    actor_id: int,
    *,
    now: datetime,
) -> list[dict]:
    """Apply a round's upheld appeal corrections on *db* and record each as an appeal record.

    What `_apply_staged_appeals` does, written on the connection it is handed and committing
    nothing, so the corrections, the points they move and the appeal records are one save with
    the rest of the stage. The points are recalculated by `_recompute_session_points_on`, which
    **raises** on a session it cannot score: the save is rolled back and the change stops,
    where the old form logged the failure and published the old points (defect 3).

    Shared by the first pass and the amendment's appeal stage. Returns the appeal records
    written, shaped as the verdict announcement reads them, in the order the corrections were
    staged.
    """
    from leaguebot.results.services.review import penalty_service as _ps

    if not staged_appeals:
        return []

    applied_pr = await _ps.apply_penalties_on(
        db, round_id, division_id, staged_appeals, actor_id, now=now, _phase="APPEAL",
    )
    await _recompute_session_points_on(db, round_id)
    return await _insert_appeal_records_on(db, staged_appeals, applied_pr, actor_id, now=now)


async def _snapshot_staged_drivers_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    staged,
) -> list[dict]:
    """Return the picture an approval's log entry takes of every driver referenced in *staged*,
    read on *db*: one entry per driver, by driver, giving ``driver_user_id`` and the
    championship ``total_points`` once, and beneath it ``sessions``, one entry for each session
    of the round the driver has a result in, named by ``session_type`` and in running order
    (sprint qualifying, sprint race, feature qualifying, feature race). A session gives its
    ``finishing_position`` and ``session_points``, the fastest lap's bonus point included, and a
    race also its ``post_race_time_penalty_seconds`` and ``appeal_time_penalty_seconds``,
    signed. A qualifying session carries no time penalty and so no such fields. Penalties are
    stored in milliseconds but only ever written as whole seconds, so the division is exact.

    Read on the connection it is handed, so a change's one save can take the picture before and
    after what it writes (#439).
    """
    from leaguebot.results.services.standings.standings_service import compute_driver_standings_on

    if not staged:
        return []

    driver_ids = sorted({sp.driver_user_id for sp in staged})

    placeholders = ",".join("?" * len(driver_ids))
    cursor = await db.execute(
        f"""
        SELECT sr.session_type, driver_user_id, finishing_position,
               points_awarded + fastest_lap_bonus AS session_points,
               postrace_time_penalties_ms, appeal_time_penalties_ms
        FROM race_session_results rsr
        JOIN session_results sr ON sr.id = rsr.session_result_id
        WHERE sr.round_id = ? AND rsr.driver_user_id IN ({placeholders})
        UNION ALL
        SELECT sr.session_type, driver_user_id, finishing_position,
               points_awarded AS session_points,
               NULL AS postrace_time_penalties_ms, NULL AS appeal_time_penalties_ms
        FROM qualifying_session_results qsr
        JOIN session_results sr ON sr.id = qsr.session_result_id
        WHERE sr.round_id = ? AND qsr.driver_user_id IN ({placeholders})
        """,
        (round_id, *driver_ids, round_id, *driver_ids),
    )
    dsr_rows = await cursor.fetchall()
    # The standings are keyed by the account a driver uses now; a staged penalty by the
    # one its result stands under (issue #243).
    from leaguebot.core.services.drivers.driver_service import current_account_map_for_division

    current_of = await current_account_map_for_division(db, division_id)

    # Get total_points from latest standings snapshot
    driver_snaps = await compute_driver_standings_on(db, division_id, round_id)
    pts_map = {snap.driver_user_id: snap.total_points for snap in driver_snaps}

    running_order = list(SessionType)
    result = []
    for uid in driver_ids:
        rows = sorted(
            (r for r in dsr_rows if r["driver_user_id"] == uid),
            key=lambda r: running_order.index(SessionType(r["session_type"])),
        )
        sessions = []
        for r in rows:
            entry = {
                "session_type": r["session_type"],
                "finishing_position": r["finishing_position"],
                "session_points": r["session_points"],
            }
            if SessionType(r["session_type"]).is_race:
                entry["post_race_time_penalty_seconds"] = r["postrace_time_penalties_ms"] // 1000
                entry["appeal_time_penalty_seconds"] = r["appeal_time_penalties_ms"] // 1000
            sessions.append(entry)
        result.append(
            {
                "driver_user_id": uid,
                "total_points": pts_map.get(current_of.get(uid, uid), 0),
                "sessions": sessions,
            }
        )
    return result
