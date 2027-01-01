"""What a restart does about the forecasts: weather's start-up step.

The wiring only names it as a step of weather's turn of the start-up sweep [ARC-LAY-022], so it
holds neither the reads nor the rules. `recover_missed_forecast_clean_ups` takes down the
forecasts whose clean-up fell due while the bot was down. It is handed the database path and the
change queue, and judges every moment at the queue's clock (`ChangeQueue.now`), the bot's clock,
so that a test moving it moves every reading. It asks the queue for what a stop left undone and
posts nothing itself; the queue runs what is asked once it starts. The sweep passes over a module
switched off, so it does not read weather's switch.

A timer that fell due while the bot was down fires late when the bot is back, having no lateness
limit, and the ask here meets the timer's on the change's key, so a forecast is taken down once.

**A round that fails stops none of the others.** Once every round has been gone through, a failure
for any is raised as one `RecoveryFailed` naming each round and its error, which the start-up sweep
reports to the log channel in one line. A database that cannot be read is raised as it is, for the
sweep to report: nothing is caught up, and nothing says so but that line.

It reads core's tables only through core's readers, and weather's own, `forecast_messages`,
here.
"""
from __future__ import annotations

import logging
from datetime import datetime

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.weather.models.forecast_kinds import CLEAN_UP_PHASES, forecasts_named
from leaguebot.core.models.division import DivisionStatus
from leaguebot.core.models.round import RoundStatus
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.core.services.seasons.season_service import round_facts_on, rounds_called
from leaguebot.weather.models.recovery_failed import RecoveryFailed
from leaguebot.weather.services import forecast_changes

log = logging.getLogger(__name__)

__all__ = ["recover_missed_forecast_clean_ups"]


async def recover_missed_forecast_clean_ups(db_path: str, *, queue: ChangeQueue) -> None:
    """Take down the forecasts whose clean-up fell due while the bot was down: weather's part of
    the start-up's missed clean-ups.

    A round's forecast (whichever of Phases 1 to 3 still stands, a mystery round's notice or an
    invalidation notice, which the host's log line names) comes down `POST_RACE_CLEANUP_DELAY` after the round's start, by the ``cleanup`` job. A job
    falling due while the bot is stopped fires late when the bot is back, having no lateness
    limit, and this ask meets the timer's on the change's key, so the forecast comes down once.

    A round called off, or of a division called off, is left alone. Its cancellation removed the
    job, and the weather module keeps the forecasts of a round called off. A round that ended
    cancelled because every session was entered as not held (`rounds.not_held`) is not left alone:
    its job was never removed. The season's status is not asked, since the live job fires after a
    season completes as well. Running a clean-up a second time finds nothing left to take down.
    The rounds are asked in the order they raced; a round whose start cannot be read fails alone.
    """
    now = queue.now()
    due: list[tuple[datetime, int, list[int]]] = []
    failures: dict[int, BaseException] = {}
    async with get_connection(db_path) as db:
        for round_id, phases in (await _standing_forecasts(db)).items():
            try:
                facts = await round_facts_on(db, round_id)
            except ValueError as error:
                log.exception("recover_missed_forecast_clean_ups: round %d cannot be read", round_id)
                failures[round_id] = error
                continue
            if facts is None or facts.division_status == DivisionStatus.CANCELLED:
                continue
            if facts.status == RoundStatus.CANCELLED and not facts.not_held:
                continue
            if clean_up_moment(facts.scheduled_at) <= now:
                due.append((facts.scheduled_at, round_id, phases))

    for _, round_id, phases in sorted(due, key=lambda each: (each[0], each[1])):
        log.info(
            "recover_missed_forecast_clean_ups: deleting %s of round_id=%d",
            forecasts_named(phases), round_id,
        )
        try:
            await forecast_changes.ask_forecast_clean_up(queue, db_path, round_id)
        except Exception as error:
            log.exception(
                "recover_missed_forecast_clean_ups: forecast cleanup failed for round %d", round_id
            )
            failures[round_id] = error
    if failures:
        raise RecoveryFailed(failures, await rounds_called(db_path, list(failures)))


async def _standing_forecasts(db: aiosqlite.Connection) -> dict[int, list[int]]:
    """The kinds of post recorded as standing, by round id, in round and kind order: Phases 1 to
    3, a mystery round's notice (phase 0) and an invalidation notice, which the clean-up
    deletes."""
    cursor = await db.execute(
        "SELECT round_id, phase_number FROM forecast_messages "
        "WHERE phase_number IN (?, ?, ?, ?, ?) "
        "ORDER BY round_id, phase_number",
        CLEAN_UP_PHASES,
    )
    standing: dict[int, list[int]] = {}
    for row in await cursor.fetchall():
        standing.setdefault(int(row["round_id"]), []).append(int(row["phase_number"]))
    return standing
