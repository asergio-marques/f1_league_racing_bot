"""Results' note of a round, a division or a season called off (#175, #283).

Results words, finds its channel for and posts its own note: to the division's results channel,
that no results are coming, sent as a Discord silent message that pings nobody. It is a job of its
own on the change queue: a channel never set answers "no channel is set", which the cancellation
names, and a fault of the bot's own is raised as it is. A round's cancellation posts a like note to
the division's standings channel, that the standings do not change for it (#757).
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.core.models.cancellation import SCOPE_DIVISION, SCOPE_ROUND, SCOPE_SEASON
from tests.support.cancellation_notice import (
    DIVISION_ID,
    RESULTS,
    SEASON_ID,
    STANDINGS,
    notice_bot,
    notice_db,
    notice_guild,
    post_notice,
    pro,
)
from tests.support.mentions import NOBODY, notified
from tests.support.season_league import DIVISIONS, PRO, ongoing_league, round_id


async def test_the_results_note_posts_only_to_the_results_channel(tmp_path):
    """Pro's note of round 3's cancellation, posted by results, reaches Pro's results channel and
    no other."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    await post_notice("results", bot, guild)
    for cid, channel in channels.items():
        if cid == RESULTS:
            channel.send.assert_awaited_once()
        else:
            channel.send.assert_not_awaited()


async def test_the_results_note_notifies_nobody_and_is_silent(tmp_path):
    """Pro's results channel is told round 3 is called off: silently, and notifying nobody."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    await post_notice("results", bot, guild)
    call = channels[RESULTS].send.await_args
    assert call.kwargs.get("silent") is True
    assert notified(call.kwargs.get("allowed_mentions")) == NOBODY


@pytest.mark.parametrize("scope", [SCOPE_ROUND, SCOPE_DIVISION, SCOPE_SEASON])
async def test_every_scope_says_something_in_the_results_channel(tmp_path, scope):
    """A round's, a division's and a season's cancellation each post a note in Pro's results
    channel, none of them answering that no channel is set."""
    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    assert await post_notice("results", bot, guild, scope=scope) is None
    channels[RESULTS].send.assert_awaited_once()


def test_a_round_note_with_no_track_names_mystery():
    from leaguebot.results.services.publishing.cancellation_notice import results_note

    assert "Round 3 (Mystery)" in results_note(SCOPE_ROUND, "Pro", round_number=3)


async def test_a_raising_notice_lets_a_fault_of_the_bot_s_own_through_unchanged(tmp_path):
    """Sending the results note fails with a ValueError, a fault of the bot's own rather than
    Discord's. It is raised as it is, not turned into StepFailedOnDiscord."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    bot = notice_bot(await notice_db(tmp_path))
    guild, channels = notice_guild()
    channels[RESULTS].send.side_effect = ValueError("bad content")
    with pytest.raises(ValueError, match="bad content") as caught:
        await post_notice("results", bot, guild)
    assert not isinstance(caught.value, StepFailedOnDiscord)


async def test_a_raising_notice_names_a_channel_never_set(tmp_path):
    """Pro has no results channel set. Posting the results note raises nothing, sends nothing
    and answers "no channel is set", which the cancellation names."""
    bot = notice_bot(await notice_db(tmp_path, results=False))
    guild, channels = notice_guild()
    assert await post_notice("results", bot, guild) == "no channel is set"
    for channel in channels.values():
        channel.send.assert_not_awaited()


@pytest.mark.xfail(strict=True, reason="#757: results has no standings note")
async def test_the_standings_note_is_silent_and_posts_only_to_the_standings_channel(tmp_path):
    """Pro's round 3 (Monza) is called off, and results' standings-note job runs. Pro's standings
    channel, and no other, gets "📢 **Round 3 Cancelled: Pro**" then "Round 3 (Monza) has been
    cancelled. The standings do not change for it.", silently and notifying nobody; the job
    answers the message it posted, for the note to be kept and taken down later."""
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.framework.services.queue.change_types import StepContext
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.results.services.publishing.cancellation_notice import notify_results_steps
    from tests.support.change_queue import in_a_job

    db_path = await notice_db(tmp_path)
    bot = notice_bot(db_path)
    guild, channels = notice_guild()
    bot.config_service.get_league_server_id = AsyncMock(return_value=1)
    bot.league_settings = bot.config_service
    bot.get_guild = MagicMock(return_value=guild)
    seasons = MagicMock(spec=SeasonService)
    seasons.get_divisions = AsyncMock(return_value=[pro()])
    steps = notify_results_steps(modules=MagicMock(spec=ModuleService), seasons=seasons)
    ctx = StepContext(
        bot=bot, db_path=db_path, change_id=1, kind="round.cancel", payload={},
        what="cancelling round 3", actor_id=None, actor_name=None, named="Tester", steps=(),
        step_name="notify_standings",
        step_payload={
            "division_id": DIVISION_ID, "division_name": "Pro", "season_id": SEASON_ID,
            "round_id": 31, "round_number": 3, "track_name": "Monza", "scope": SCOPE_ROUND,
        },
    )

    with in_a_job():
        result = await steps["notify_standings"].run(ctx)

    for cid, channel in channels.items():
        if cid == STANDINGS:
            channel.send.assert_awaited_once()
        else:
            channel.send.assert_not_awaited()
    call = channels[STANDINGS].send.await_args
    assert call.args[0] == (
        "\U0001f4e2 **Round 3 Cancelled: Pro**\n"
        "Round 3 (Monza) has been cancelled. The standings do not change for it."
    )
    assert call.kwargs.get("silent") is True
    assert notified(call.kwargs.get("allowed_mentions")) == NOBODY
    assert "message_id" in result.result


@pytest.mark.xfail(strict=True, reason="#757: results has no cancelled-notice change")
@pytest.mark.parametrize("why", ["division cancelled", "results off", "season completed"])
async def test_the_cancelled_notice_change_is_dropped_once_the_division_is_cancelled(
    tmp_path, why,
):
    """Pro's round 3 was called off, and at its start results' cancelled-notice change is asked for
    it, as the bot. Before the queue reaches it, Pro itself is cancelled, or results is switched
    off, or the season is completed. When the queue runs the change is dropped as no longer due:
    it ends dropped, the queue does not stop, and Pro's results and standings channels are sent
    nothing, a cancelled division's own cancellation carrying its notes."""
    from leaguebot.results.services.publishing.cancellation_notice import ask_cancelled_notice
    from tests.support.change_queue import change_rows, run_queue, stopped_job

    league = await ongoing_league(tmp_path)
    round_3 = round_id(PRO, 3)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", round_3)
    await ask_cancelled_notice(league.bot.change_queue, league.db_path, round_3)
    if why == "division cancelled":
        await league.write("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", PRO)
    elif why == "results off":
        await league.switch("results", False)
    else:
        await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED'")

    await run_queue(league.bot)

    [asked] = [row for row in await change_rows(league.db_path)
               if row["kind"] == "results.round.cancelled_notice"]
    assert asked["state"] == "DROPPED"
    assert await stopped_job(league.db_path) is None
    league.channel(DIVISIONS[PRO][3].results).send.assert_not_called()
    league.channel(DIVISIONS[PRO][3].standings).send.assert_not_called()


@pytest.mark.xfail(strict=True, reason="#757: results has no cancelled-notice change")
@pytest.mark.parametrize("kind, fault", [
    pytest.param("results", "no channel set", id="results channel not set"),
    pytest.param("standings", "no channel set", id="standings channel not set"),
    pytest.param("results", "discarded", id="results note discarded"),
    pytest.param("standings", "discarded", id="standings note discarded"),
])
async def test_a_cancelled_notice_finding_no_channel_or_discarded_is_named_in_the_log_alone(
    tmp_path, kind, fault,
):
    """Pro's round 3 was called off, and at its start results' cancelled-notice change is asked
    for it, as the bot. Pro has no results channel set, or no standings channel, or that channel
    refuses every post; the queue runs, and where the note was refused it stops there and a
    league admin discards it. That note is not posted, the other one is; the log channel names
    "**Pro** — results channel: no channel is set; set one with `/results channel results`" (or
    the standings channel, with `/results channel standings`), or "**Pro** — results channel: the
    notice could not be posted, and a league admin discarded it"; and the queue goes on."""
    import discord

    from leaguebot.results.services.publishing.cancellation_notice import ask_cancelled_notice
    from tests.support.change_queue import discard_job, http_error, run_queue, stopped_job

    league = await ongoing_league(tmp_path)
    round_3 = round_id(PRO, 3)
    channel, other = (
        (DIVISIONS[PRO][3].results, DIVISIONS[PRO][3].standings) if kind == "results"
        else (DIVISIONS[PRO][3].standings, DIVISIONS[PRO][3].results)
    )
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", round_3)
    if fault == "no channel set":
        await league.write(
            f"UPDATE division_results_config SET {kind}_channel_id = NULL WHERE division_id = ?",
            PRO,
        )
    else:
        league.channel(channel).send_fails = http_error(discord.Forbidden, status=403,
                                                        text="Missing Access")
    await ask_cancelled_notice(league.bot.change_queue, league.db_path, round_3)

    await run_queue(league.bot)
    if fault == "discarded":
        stopped = await stopped_job(league.db_path)
        assert stopped is not None and stopped["name"] == f"notify_{kind}"
        await discard_job(league.bot)

    reason = (f"no channel is set; set one with `/results channel {kind}`"
              if fault == "no channel set"
              else "the notice could not be posted, and a league admin discarded it")
    assert f"**Pro** — {kind} channel: {reason}" in league.log()
    assert len(league.texts(other)) == 1
    assert league.texts(channel) == []
    assert await stopped_job(league.db_path) is None
