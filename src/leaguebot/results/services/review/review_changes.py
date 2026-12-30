"""The changes that hold a round or a division, read together (#439, slices 2 and 3).

A round's review is carried out by seven kinds of change on the queue: opening it, putting its
appeals prompt back, closing a stale one, approving its reports, approving its appeals, and
approving an amendment's two stages. Several rules need to ask whether *any* of them is in hand for
a round or a division, a stopped one included, because nothing overtakes a stopped job:
restart recovery leaves such a round to the queue, and `/results rounds amend` is refused while
its division has one. It reads, besides, season-wide, the approval of a change to the season's
points (slice 3), which holds every division of its season: a round amendment opened while it is in
hand would have its unapproved corrections published by the approval's reposts (owner, 2026-10-06,
"Refuse it").
It reads, besides, the season's completion (slice 5, owner, 2026-10-09, "Refuse it, naming the
job"), which holds every division of its season as the points approval does: the final
classifications it posts would carry a round's unapproved corrections.
It reads the season's cancellation and abort the same way (slice 5, answer B).
It reads, too, a round's or a division's cancellation and a round amendment (slice 4b), each of
which is a job for the division (r1-1, "Any job for that division").

This module only names the kinds and reads them. It is imported by those that ask and imports the
change types for their names, so no change type imports it.
"""

from __future__ import annotations

from leaguebot.framework.db.database import get_connection
from leaguebot.core.services.cancellations.cancellation_changes import DIVISION_CANCEL, ROUND_CANCEL
from leaguebot.framework.services.queue.queue_records import in_hand, unfinished
from leaguebot.core.services.rounds.round_amend_change import ROUND_AMEND
from leaguebot.core.services.seasons.season_end_changes import (
    SEASON_ABORT,
    SEASON_CANCEL,
    SEASON_COMPLETE,
)
from leaguebot.core.services.seasons.season_service import division_on, division_rounds_on
from leaguebot.results.services.points import points_amendment_change
from leaguebot.results.services.round_amendment import amendment_stage_changes
from leaguebot.results.services.review import appeals_approval_change, report_approval_change, review_open_change
from leaguebot.results.services.submission import resubmission_failure

__all__ = ["REVIEW_KINDS", "division_job_in_hand", "round_in_hand"]

#: Every kind of change that carries out part of a round's review.
REVIEW_KINDS: tuple[str, ...] = (
    review_open_change.KIND,
    review_open_change.APPEALS_OPEN_KIND,
    review_open_change.CLOSE_STALE_KIND,
    review_open_change.PROMPT_KIND,
    report_approval_change.KIND,
    appeals_approval_change.KIND,
    amendment_stage_changes.REPORTS_KIND,
    amendment_stage_changes.APPEALS_KIND,
    amendment_stage_changes.PROMPT_KIND,
)


async def round_in_hand(db_path: str, round_id: int, *, channel_id: int) -> bool:
    """Whether a change of any review kind naming *round_id* is queued, running or stopped.

    A `results.review.prompt` counts only where it names *channel_id*, the submission channel the
    round's row names: one naming another waits on the lane of a channel deleted and replaced
    since (#1023), and is not counted here, though `division_job_in_hand` still counts it. An
    amendment's prompt is in its own channel and counts whatever that is. A request for the
    review that an ended resubmission left behind is not counted
    (`resubmission_failure.review_openings_on`).
    """
    async with get_connection(db_path) as db:
        if await resubmission_failure.review_openings_on(db, round_id):
            return True
    apart = (review_open_change.KIND, review_open_change.PROMPT_KIND)
    elsewhere = [kind for kind in REVIEW_KINDS if kind not in apart]
    if any(p.get("round_id") == round_id for p in await unfinished(db_path, elsewhere)):
        return True
    return any(
        p.get("round_id") == round_id and p.get("channel_id") == channel_id
        for p in await unfinished(db_path, (review_open_change.PROMPT_KIND,))
    )


async def division_job_in_hand(db_path: str, division_id: int) -> int | None:
    """The number of the first job a change holding *division_id* waits on, a review change of it,
    a cancellation of it or of a round of it, an amendment of a round of it, or a points approval
    or a completion, cancellation or abort of its season, or None where none is in hand, the
    change nearest its turn first.

    A change belongs to the division where its payload names the division, or names a round of it,
    or, for a points approval or a season's end, names the division's season. A change with every
    job done and only its close left gives 0, which still holds the division.
    """
    async with get_connection(db_path) as db:
        rounds = set(await division_rounds_on(db, division_id))
        division = await division_on(db, division_id)
    season_id = division.season_id if division else None
    for payload, job in await in_hand(
        db_path,
        (
            *REVIEW_KINDS,
            ROUND_CANCEL,
            DIVISION_CANCEL,
            ROUND_AMEND,
            points_amendment_change.KIND,
            SEASON_COMPLETE,
            SEASON_CANCEL,
            SEASON_ABORT,
        ),
    ):
        if (
            payload.get("division_id") == division_id
            or payload.get("round_id") in rounds
            or (season_id is not None and payload.get("season_id") == season_id)
        ):
            return job or 0
    return None
