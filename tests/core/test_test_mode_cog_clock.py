"""The commands that read the season's time hand their services the change queue's clock (#283).

architecture.md, "The time is always passed in": the change queue's clock is the bot's clock, and
a cog hands a service its `now` from `bot.change_queue.now()`, never the host's. `/test-mode
advance` is held to it in `test_test_mode_advance.py`; this is `/season status`, which took over
the retired `/test-mode review` (#717), and beside it the hooks the status reads each module's
progress and each round's leads through. Each queue's clock reads a moment years from the host's,
so that a host reading cannot pass for it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.core.cogs import season_cog as cog_module
from leaguebot.core.cogs.season_cog import SeasonCog as _Cog
from tests.support.undecorate import undecorate

#: The change queue's clock.
QUEUE_NOW = datetime(2031, 3, 4, 5, 6, tzinfo=timezone.utc)

_NOT_BUILT = "#717: /season status does not build its reply through build_season_status yet"


def _cog() -> _Cog:
    """A season cog, its change queue's clock at `QUEUE_NOW`."""
    bot = MagicMock()
    bot.db_path = "/tmp/does-not-matter.db"
    bot.output_router.post_log = AsyncMock(return_value=None)
    bot.change_queue.now = MagicMock(return_value=QUEUE_NOW)
    cog = _Cog.__new__(_Cog)
    cog.bot = bot
    return cog


def _interaction(command: str) -> MagicMock:
    """*command*, run by the league manager Alex."""
    interaction = MagicMock()
    interaction.command.qualified_name = command
    interaction.guild_id = 1
    interaction.user.id = 4242
    interaction.user.display_name = "Alex"
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.mark.xfail(strict=True, reason=_NOT_BUILT)
async def test_the_status_judges_the_season_at_the_queue_s_time(monkeypatch):
    """Alex runs `/season status`. The status is built at the change queue's time, the moment
    each step is judged due or passed over by, over the bot's own round jobs, and is what Alex is
    shown, to Alex alone."""
    cog = _cog()
    status = AsyncMock(return_value="Season status")
    monkeypatch.setattr(cog_module, "build_season_status", status, raising=False)
    interaction = _interaction("season status")

    await undecorate(_Cog.season_status)(cog, interaction)

    status.assert_awaited_once()
    assert status.await_args.args[:2] == (cog.bot.db_path, cog.bot.round_jobs)
    assert status.await_args.kwargs.get("now") == QUEUE_NOW
    interaction.response.send_message.assert_awaited_once_with("Season status", ephemeral=True)


@pytest.mark.xfail(strict=True, reason=_NOT_BUILT)
async def test_the_status_asks_each_module_s_progress_of_the_bot_s_hooks(monkeypatch):
    """Alex runs `/season status`. The status reads each module's progress of each round, and
    each round's leads, through the hooks the bot carries, which the builder signs each module up
    to, so that each module marks its own steps and names its own offsets."""
    cog = _cog()
    status = AsyncMock(return_value="Season status")
    monkeypatch.setattr(cog_module, "build_season_status", status, raising=False)

    await undecorate(_Cog.season_status)(cog, _interaction("season status"))

    status.assert_awaited_once()
    assert status.await_args.kwargs.get("round_progress_read") is cog.bot.round_progress_read
    assert status.await_args.kwargs.get("round_leads_read") is cog.bot.round_leads_read
