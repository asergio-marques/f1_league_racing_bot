"""Attendance's notice of a round, a division or a season called off (#175, #283).

Attendance words, finds its channel for and posts its own notice, to the division's check-in
channel. A division's or a season's mentions the division role as the check-in call does; a
round's, called off or ended as not held, mentions nobody and is posted silently, telling the
drivers being the league's to do (#757). At a round's cancellation it is planned only where the
round's call stands; otherwise the round's kept call timer posts it later. It is a job of its own
on the change queue: a channel set and gone raises `StepFailedOnDiscord`, so that the queue stops
until the channel is set again and Retry is pressed.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from leaguebot.core.models.cancellation import SCOPE_DIVISION, SCOPE_ROUND, SCOPE_SEASON
from leaguebot.framework.db.database import get_connection
from tests.support.cancellation_notice import (
    DIVISION_ID,
    ROLE_ID,
    RSVP,
    SEASON_ID,
    notice_bot,
    notice_db,
    notice_guild,
    post_notice,
    pro,
)
from tests.support.mentions import NOBODY, notified


async def test_the_check_in_notice_posts_only_to_the_check_in_channel(tmp_path):
    """Pro's notice of round 3's cancellation, posted by attendance, reaches Pro's check-in
    channel and no other."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    await post_notice("attendance", bot, guild)
    for cid, channel in channels.items():
        if cid == RSVP:
            channel.send.assert_awaited_once()
        else:
            channel.send.assert_not_awaited()


@pytest.mark.parametrize("scope", [
    pytest.param(SCOPE_ROUND, marks=pytest.mark.xfail(
        strict=True, reason="#757: a round's check-in notice mentions the division role and is "
        "not silent")),
    SCOPE_DIVISION,
    SCOPE_SEASON,
])
async def test_a_round_s_notice_mentions_nobody_and_a_division_s_still_the_role(tmp_path, scope):
    """Pro, whose role is 555, is told of a cancellation in its check-in channel. Round 3's
    (Monza), whether called off or ended as not held, opens with its heading, mentions nobody,
    may notify nobody and is posted silently; a division's or a season's opens with Pro's role and
    may notify that role alone (no member, not @everyone), and is not silent."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    await post_notice("attendance", bot, guild, scope=scope)
    call = channels[RSVP].send.await_args
    content = call.args[0]
    if scope == SCOPE_ROUND:
        assert content.startswith("\U0001f4e2 **Round 3 Cancelled: Pro**\n")
        assert "no check-in to answer" in content
        assert notified(call.kwargs.get("allowed_mentions")) == NOBODY
        assert call.kwargs.get("silent") is True
    else:
        assert content.startswith(f"<@&{ROLE_ID}>\n\U0001f4e2 ")
        assert notified(call.kwargs.get("allowed_mentions")) == {
            "everyone": False, "users": set(), "roles": {ROLE_ID}
        }
        assert not call.kwargs.get("silent")


async def test_the_attendance_notice_of_a_division_with_no_role_notifies_nobody(tmp_path):
    """Pro has no role set. Its check-in channel's notice of its own cancellation mentions no
    role, and notifies nobody."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    await post_notice("attendance", bot, guild, scope=SCOPE_DIVISION,
                      division=pro(role_id=None))
    call = channels[RSVP].send.await_args
    assert not call.args[0].startswith("<@&")
    assert notified(call.kwargs.get("allowed_mentions")) == NOBODY


@pytest.mark.parametrize("scope", [SCOPE_ROUND, SCOPE_DIVISION, SCOPE_SEASON])
async def test_every_scope_says_something_in_the_check_in_channel(tmp_path, scope):
    """A round's, a division's and a season's cancellation each post a notice in Pro's check-in
    channel, none of them answering that no channel is set."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    assert await post_notice("attendance", bot, guild, scope=scope) is None
    channels[RSVP].send.assert_awaited_once()


async def test_a_raising_notice_raises_where_its_channel_is_gone(tmp_path):
    """Pro's check-in channel is set but no longer on the server. Posting attendance's notice
    raises StepFailedOnDiscord, caused by nothing else, so the queue stops until the channel is
    set again and Retry is pressed."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    bot = notice_bot(await notice_db(tmp_path))
    guild, _ = notice_guild(missing=(RSVP,))
    with pytest.raises(StepFailedOnDiscord) as caught:
        await post_notice("attendance", bot, guild)
    assert caught.value.__cause__ is None


#: The moment a cancellation judges at, in the tests of what attendance plans at it.
_NOW = datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc)
#: Pro's round 3, at Monza, in the tests of what attendance plans at a cancellation.
_ROUND = 31


async def _round_3(db_path: str, *, not_held: bool, call_stands: bool) -> None:
    """Pro, running, holds round 3 (Monza, a week after `_NOW`), recorded cancelled: called off,
    or ended as not held where *not_held*; where *call_stands* its check-in call is posted, as
    message 9001 in the check-in channel."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET status = 'ACTIVE' WHERE id = ?", (DIVISION_ID,))
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status, not_held) "
            "VALUES (?, ?, 3, 'NORMAL', 'Monza', '2026-05-27T18:00:00+00:00', 'CANCELLED', ?)",
            (_ROUND, DIVISION_ID, int(not_held)),
        )
        if call_stands:
            await db.execute(
                "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, "
                "posted_at) VALUES (?, ?, '9001', ?, ?)",
                (_ROUND, DIVISION_ID, str(RSVP), _NOW.isoformat()),
            )
        await db.commit()


_PLANNED_WHETHER_OR_NOT_ITS_CALL_STANDS = (
    "#757: attendance plans a round's notice at its cancellation whether or not its call stands"
)


@pytest.mark.parametrize("scope, not_held, call_stands, planned", [
    pytest.param(SCOPE_ROUND, False, True, True, id="called off, call standing"),
    pytest.param(SCOPE_ROUND, False, False, False, id="called off, no call yet",
                 marks=pytest.mark.xfail(strict=True, reason=_PLANNED_WHETHER_OR_NOT_ITS_CALL_STANDS)),
    pytest.param(SCOPE_ROUND, True, False, True, id="not held"),
    pytest.param(SCOPE_DIVISION, False, False, True, id="division"),
])
async def test_a_round_s_notice_is_planned_at_cancellation_only_where_its_call_stands(
    tmp_path, scope, not_held, call_stands, planned,
):
    """Pro's round 3 (Monza) is recorded cancelled, a week before its race. Attendance's part of
    the cancellation's save, handed the save's connection, the scope, Pro's round 3 and the
    moment, plans the check-in notice at once only where it is due now: for a round called off,
    only where its check-in call stands (otherwise the round's kept call timer posts it at the
    call's moment); for a round ended as not held, and for a division's cancellation, always, as
    today. Each notice planned names the scope and is posted to the check-in channel."""
    from leaguebot.attendance.services.hooks.cancellation_notice import notices_on

    db_path = await notice_db(tmp_path)
    await _round_3(db_path, not_held=not_held, call_stands=call_stands)
    target = {"division_id": DIVISION_ID, "division_name": "Pro", "season_id": SEASON_ID}
    if scope == SCOPE_ROUND:
        target |= {"round_id": _ROUND, "round_number": 3, "track_name": "Monza"}

    async with get_connection(db_path) as db:
        notices = await notices_on(db, scope, target, now=_NOW)

    steps = [*notices.steps, *notices.after_with_division]
    if not planned:
        assert steps == []
        return
    [step] = steps
    assert step.name == "notify_checkin"
    assert step.payload["scope"] == scope
    assert step.payload["notice_target"] == "check-in channel"
