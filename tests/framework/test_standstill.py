"""The standstill: while a restore is staged, the scheduler and the change queue are held together,
and resumed together where the staging comes to nothing (#826).

What the queue does while it stands still is pinned in `test_change_queue.py`, and the scheduler's
hold in `test_scheduler_lifecycle.py`; here, that the service drives both, and that a command, a
press or a form is refused meanwhile, with the reason, and recorded.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.__main__ import create_bot
from leaguebot.framework.utils.league_server import LeagueModal, LeagueView
from tests.framework.test_change_queue import _queue, env  # noqa: F401 — `env` is the fixture
from tests.support.change_queue import restart_queue
from tests.support.queue_jobs import World, ask_job, post_kind, save_kind, until, work_kind

LEAGUE = 5550

#: The reason the bot is stood still with, as restore staging gives it.
STOOD = "⛔ A restore is waiting: the bot takes nothing until it is restarted."
#: The reason restore staging stands the bot still with while it waits and copies, before it
#: restates it as `STOOD` (owner, 2026-12-14).
PREPARING = "⛔ A restore is being prepared: try again in a minute."


@pytest.mark.parametrize("queue_still", [True, False], ids=["queue still", "queue not still"])
async def test_stand_still_holds_the_scheduler_and_the_queue_and_resume_releases_both(queue_still):
    """Standing still holds the scheduler, then stands the queue still with the reason and the
    limit, and says what the queue said; meanwhile the service is active and carries the reason.
    Resuming resumes the queue and releases the scheduler, and the service is no longer active."""
    from leaguebot.framework.services.queue.standstill import Standstill

    calls = MagicMock()
    scheduler = calls.scheduler
    queue = calls.queue
    queue.stand_still = AsyncMock(return_value=queue_still)
    standstill = Standstill(scheduler, queue)
    assert standstill.active is False
    assert standstill.reason is None

    assert await standstill.stand_still(STOOD, limit=60) is queue_still

    assert standstill.active is True
    assert standstill.reason == STOOD
    assert [c[0] for c in calls.mock_calls] == ["scheduler.hold", "queue.stand_still"]
    queue.stand_still.assert_awaited_once_with(STOOD, limit=60)

    standstill.resume()

    assert standstill.active is False
    assert standstill.reason is None
    assert [c[0] for c in calls.mock_calls][2:] == ["queue.resume", "scheduler.release"]


async def test_restating_the_reason_keeps_the_bot_still_and_tells_the_queue():
    """The bot stands still saying a restore is being prepared; once the restore is staged the
    reason is restated as a restore waiting. The service carries the new reason and stays active,
    the queue is told the new reason for its own refusals, and nothing is resumed or released."""
    from leaguebot.framework.services.queue.standstill import Standstill

    calls = MagicMock()
    queue = calls.queue
    queue.stand_still = AsyncMock(return_value=True)
    standstill = Standstill(calls.scheduler, queue)
    await standstill.stand_still(PREPARING, limit=60)
    assert standstill.reason == PREPARING

    standstill.restate(STOOD)

    assert standstill.active is True
    assert standstill.reason == STOOD
    assert [c[0] for c in calls.mock_calls][2:] == ["queue.restate"]
    queue.restate.assert_called_once_with(STOOD)


@pytest.mark.xfail(strict=True, reason="#1206: the queue has no saves, posts or work on Discord")
@pytest.mark.parametrize("kind", ["save", "post", "work"])
async def test_each_kind_of_job_stands_still_until_the_queue_is_resumed(env, kind):  # noqa: F811
    """One job is in hand and another is behind it in the same queue: two saves, two posts or two
    roles. A restore is staged. The bot stands still only once the job in hand has ended, and the
    other is not begun until the queue is resumed."""
    world = World()
    _queue(env, save_kind(world), post_kind(world), work_kind(world))
    await ask_job(env, kind, "first", queue="division:1", by_bot=True)
    await ask_job(env, kind, "second", queue="division:1", by_bot=True)
    in_hand = world.hold("first")
    await restart_queue(env.bot)
    queue = env.bot.change_queue
    await until(in_hand.entered.is_set)

    standing = asyncio.create_task(queue.stand_still(STOOD, limit=5))
    await asyncio.sleep(0.05)
    assert not standing.done()
    in_hand.release.set()
    assert await asyncio.wait_for(standing, 5) is True
    await asyncio.sleep(0.05)
    assert world.tried == ["first"]

    queue.resume()
    await until(lambda: world.done == ["first", "second"])


# ── What a member is told while it stands still ───────────────────────────


def _bot(league: int | None):
    bot = create_bot()
    bot.config_service = MagicMock()
    bot.config_service.get_league_server_id = AsyncMock(return_value=league)
    bot.league_settings = bot.config_service
    return bot


def _interaction(guild_id: int | None, *, kind=discord.InteractionType.application_command):
    interaction = MagicMock()
    interaction.guild_id = guild_id
    interaction.type = kind
    interaction.user.id = 7
    interaction.response.send_message = AsyncMock()
    return interaction


def _standing_still(bot, reason=STOOD):
    """*bot*, standing still with *reason*, its log channel recording what it is sent."""
    bot.standstill = SimpleNamespace(active=True, reason=reason)
    bot.output_router = MagicMock()
    bot.output_router.post_log = AsyncMock()
    return bot


@pytest.mark.parametrize(
    "reason", [PREPARING, STOOD], ids=["while a restore is prepared", "once it is staged"]
)
@pytest.mark.parametrize("entry", ["command", "press", "form", "leftover press"])
async def test_a_command_press_or_form_while_the_bot_stands_still_is_refused_and_recorded(
    entry, reason,
):
    """The bot stands still, while staging waits for the change in hand or once a restore is
    staged. A member in the league's server runs a command, presses a button, submits a form, or
    presses a button no view answers any more: it does not proceed, the member alone is told the
    reason the bot stands still with (the restore being prepared, or waiting), and one refusal
    line naming them and giving that reason goes to the log channel."""
    kind = {
        "command": discord.InteractionType.application_command,
        "form": discord.InteractionType.modal_submit,
    }.get(entry, discord.InteractionType.component)
    bot = _standing_still(_bot(LEAGUE), reason)
    interaction = _interaction(LEAGUE, kind=kind)
    interaction.client = bot
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.user.display_name = "Admin"
    interaction.data = {"custom_id": "old:button"}
    interaction.message = None

    if entry == "command":
        admitted = await bot.tree.interaction_check(interaction)
    elif entry == "press":
        admitted = await LeagueView().interaction_check(interaction)
    elif entry == "form":
        class _Modal(LeagueModal, title="t"):
            pass

        admitted = await _Modal().interaction_check(interaction)
    else:
        from leaguebot.framework.utils.leftover_press import answer_leftover_press

        await answer_leftover_press(interaction)
        admitted = False

    assert admitted is False
    interaction.response.send_message.assert_awaited_once_with(reason, ephemeral=True)
    [line] = [call.args[0] for call in bot.output_router.post_log.await_args_list]
    assert line.startswith("⛔ ")
    assert "refused for `Admin`" in line
    assert reason.removeprefix("⛔ ") in line


async def test_autocomplete_while_the_bot_stands_still_offers_nothing_and_records_nothing():
    """While the bot stands still for a staged restore, a member types into a command's option:
    the autocomplete does not proceed, nothing is sent, and the log channel records nothing."""
    bot = _standing_still(_bot(LEAGUE))
    interaction = _interaction(LEAGUE, kind=discord.InteractionType.autocomplete)
    interaction.client = bot

    assert await bot.tree.interaction_check(interaction) is False
    interaction.response.send_message.assert_not_awaited()
    bot.output_router.post_log.assert_not_awaited()
