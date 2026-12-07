"""Weather's note of a round, a division or a season called off (#175, #283).

Weather words, finds its channel for and posts its own note: to the division's forecast channel,
that no forecast is coming, sent as a Discord silent message that pings nobody. It is a job of its
own on the change queue: a send Discord refuses raises `StepFailedOnDiscord` from the refusal.
At a round's cancellation it is planned, with the deletion of each forecast up, only where a
forecast or a mystery round's notice stands; otherwise the round's kept Phase 1 timer posts it
later (#757).
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from leaguebot.core.models.cancellation import SCOPE_DIVISION, SCOPE_ROUND, SCOPE_SEASON
from leaguebot.framework.db.database import get_connection
from tests.support.cancellation_notice import (
    DIVISION_ID,
    FORECAST,
    SEASON_ID,
    notice_bot,
    notice_db,
    notice_guild,
    post_notice,
)
from tests.support.mentions import NOBODY, notified


async def test_the_forecast_note_posts_only_to_the_forecast_channel(tmp_path):
    """Pro's note of round 3's cancellation, posted by weather, reaches Pro's forecast channel and
    no other."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    await post_notice("weather", bot, guild)
    for cid, channel in channels.items():
        if cid == FORECAST:
            channel.send.assert_awaited_once()
        else:
            channel.send.assert_not_awaited()


async def test_the_forecast_note_notifies_nobody_and_is_silent(tmp_path):
    """Pro's forecast channel is told round 3 is called off: silently, and notifying nobody."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    await post_notice("weather", bot, guild)
    call = channels[FORECAST].send.await_args
    assert call.kwargs.get("silent") is True
    assert notified(call.kwargs.get("allowed_mentions")) == NOBODY


@pytest.mark.parametrize("scope", [SCOPE_ROUND, SCOPE_DIVISION, SCOPE_SEASON])
async def test_every_scope_says_something_in_the_forecast_channel(tmp_path, scope):
    """A round's, a division's and a season's cancellation each post a note in Pro's forecast
    channel, none of them answering that no channel is set."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    assert await post_notice("weather", bot, guild, scope=scope) is None
    channels[FORECAST].send.assert_awaited_once()


def test_a_round_note_names_the_round_and_its_track():
    from leaguebot.weather.services.cancellation_notice import weather_note

    note = weather_note(SCOPE_ROUND, "Pro", round_number=3, track_name="Monza")
    assert "Round 3 (Monza)" in note
    assert "No weather forecast" in note


async def test_a_raising_notice_raises_where_discord_refuses(tmp_path):
    """Discord refuses the forecast note in Pro's forecast channel (Forbidden). Posting it raises
    StepFailedOnDiscord, raised from Discord's refusal, which the stop notice names."""
    from unittest.mock import MagicMock

    import discord

    from leaguebot.framework.models.change import StepFailedOnDiscord

    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    refusal = discord.Forbidden(MagicMock(status=403), "Missing Access")
    channels[FORECAST].send.side_effect = refusal
    with pytest.raises(StepFailedOnDiscord) as caught:
        await post_notice("weather", bot, guild)
    assert caught.value.__cause__ is refusal


#: The moment a cancellation judges at, in the tests of what weather plans at it.
_NOW = datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc)
#: Pro's round 3, at Monza, in the tests of what weather plans at a cancellation.
_ROUND = 31


async def _round_3(db_path: str, *, not_held: bool, out: dict[int, int]) -> None:
    """Pro, running, holds round 3 (Monza, a week after `_NOW`), recorded cancelled: called off,
    or ended as not held where *not_held*. Each phase in *out* has its forecast posted in the
    forecast channel as the message it maps to; phase 0 is a mystery round's notice, the round
    then being a mystery round."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET status = 'ACTIVE' WHERE id = ?", (DIVISION_ID,))
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status, not_held, phase1_done, phase2_done, mystery_notice_given) "
            "VALUES (?, ?, 3, ?, 'Monza', '2026-05-27T18:00:00+00:00', 'CANCELLED', ?, ?, ?, ?)",
            (_ROUND, DIVISION_ID, "MYSTERY" if 0 in out else "NORMAL", int(not_held),
             int(1 in out), int(2 in out), int(0 in out)),
        )
        for phase, message_id in sorted(out.items()):
            await db.execute(
                "INSERT INTO forecast_messages (round_id, division_id, phase_number, message_id, "
                "channel_id, posted_at) VALUES (?, ?, ?, ?, ?, ?)",
                (_ROUND, DIVISION_ID, phase, message_id, FORECAST, _NOW.isoformat()),
            )
        await db.commit()


_NOTE_AND_DELETIONS_ONLY_WHERE_A_FORECAST_STANDS = (
    "#757: weather plans a round's note at its cancellation whether or not a forecast stands, "
    "and deletes no forecast"
)
_NOT_YET = pytest.mark.xfail(strict=True, reason=_NOTE_AND_DELETIONS_ONLY_WHERE_A_FORECAST_STANDS)


@pytest.mark.parametrize("scope, not_held, out, deleted", [
    pytest.param(SCOPE_ROUND, False, {}, None, id="called off, nothing out", marks=_NOT_YET),
    pytest.param(SCOPE_ROUND, False, {1: 8101}, [8101], id="called off, Phase 1 out",
                 marks=_NOT_YET),
    pytest.param(SCOPE_ROUND, False, {1: 8101, 2: 8102}, [8101, 8102],
                 id="called off, Phase 1 and 2 out", marks=_NOT_YET),
    pytest.param(SCOPE_ROUND, False, {0: 8100}, [8100], id="called off, mystery notice out",
                 marks=_NOT_YET),
    pytest.param(SCOPE_ROUND, True, {1: 8101}, [], id="not held, Phase 1 out"),
    pytest.param(SCOPE_DIVISION, False, {1: 8101}, [], id="division, Phase 1 out"),
])
async def test_a_round_s_note_is_planned_at_cancellation_only_where_a_forecast_stands(
    tmp_path, scope, not_held, out, deleted,
):
    """Pro's round 3 (Monza) is recorded cancelled, a week before its race, with none, one or two
    of its forecasts, or its mystery round's notice, up. Weather's part of the cancellation's save,
    handed the save's connection, the scope, Pro's round 3 and the moment, plans for a round called
    off nothing where nothing is up (the round's kept Phase 1 timer posting the note later), and
    otherwise the forecast note first, then one deletion of each forecast or notice up, each named
    by its message and as Pro's "forecast", so that one discarded is named for deletion by hand.
    A round ended as not held, and a division's cancellation, plan the note alone, as today: a
    not-held round's forecasts come down a day after its start."""
    from leaguebot.weather.services.cancellation_notice import notices_on

    db_path = await notice_db(tmp_path)
    await _round_3(db_path, not_held=not_held, out=out)
    target = {"division_id": DIVISION_ID, "division_name": "Pro", "season_id": SEASON_ID}
    if scope == SCOPE_ROUND:
        target |= {"round_id": _ROUND, "round_number": 3, "track_name": "Monza"}

    async with get_connection(db_path) as db:
        notices = await notices_on(db, scope, target, now=_NOW)

    steps = [*notices.steps, *notices.after_with_division]
    if deleted is None:
        assert steps == []
        return
    note, *deletions = steps
    assert note.name == "notify_forecast"
    assert note.payload["scope"] == scope
    assert note.payload["notice_target"] == "forecast channel"
    assert [step.name for step in deletions] == ["delete_forecast"] * len(deleted)
    assert [int(step.payload["message_id"]) for step in deletions] == deleted
    for step in deletions:
        assert step.payload["division_name"] == "Pro"
        assert step.payload["call_target"] == "forecast"
