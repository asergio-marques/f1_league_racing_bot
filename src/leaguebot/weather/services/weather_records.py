"""What weather deletes of its own where core deletes rounds or the bot is packed: the drawn
phases, what an amendment withdrew, the forecast records of `forecast_messages`, and its posts and
timed steps, which go through the framework
[ARC-DAT-019].
"""
from __future__ import annotations

import aiosqlite

from leaguebot.framework.services.posting.poster import forget_subjects
from leaguebot.weather.services.draw_step import PHASES, phase_subject
from leaguebot.weather.services.weather_rounds import round_subject
from leaguebot.weather.stores import forecast_store, weather_draw_store, withdrawal_store


async def rounds_deleted_on(db: aiosqlite.Connection, round_ids: list[int]) -> None:
    """Delete weather's records of *round_ids* on *db*, committing nothing: the drawn phases,
    what an amendment withdrew, and each round's posts, timed steps and unfinished jobs on them.

    Core hands it the round ids as it deletes the rounds, in the delete's own save, so that the
    module's records go with the round or not at all [ARC-DAT-019]. Only the records go: a
    forecast already posted is not taken down here.
    """
    await forecast_store.delete_round_forecasts(db, round_ids)
    await weather_draw_store.delete_round_draws(db, round_ids)
    await withdrawal_store.delete_of(db, round_ids)
    await forget_subjects(db, [
        subject
        for round_id in round_ids
        for subject in (
            round_subject(round_id), *(phase_subject(round_id, phase) for phase in PHASES))
    ])


async def bot_packed_on(db: aiosqlite.Connection) -> None:
    """Clear weather's rows tied to the server the bot leaves, on *db*, committing nothing: each
    forecast record and what each amendment withdrew. The posts and timed steps are the pack's own to clear, and the drawn
    phases stay with their rounds.

    Core hands it the pack's connection, so that weather's rows go with the rest of the pack or
    not at all [ARC-MOD-006].
    """
    await forecast_store.delete_all_forecasts(db)
    await withdrawal_store.clear(db)
