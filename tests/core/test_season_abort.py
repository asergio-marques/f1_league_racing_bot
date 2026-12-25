"""`/season abort` — a season whose placements were never confirmed, left as if it never was (#220).

Available only in Configuration and Waiting, before the season's signup window first opens (#740);
from then on the season is cancelled with `/season cancel`. The season is deleted with every
record of it, its signups included, and takes no number; its drivers go through the driver pass,
its window is closed and test mode is switched off. The command refuses at once where there is no
season; past that it offers a private panel (#830) and asks its change only on the act's button,
"⛔ Abort the season"; "Keep it" and a lapse ask nothing.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.core.cogs.season_cog import SeasonCog
from leaguebot.core.models.season import SeasonStage
from tests.support.undecorate import undecorate

SERVER_ID = 22160


def _cog(stage: SeasonStage | None) -> SeasonCog:
    cog = SeasonCog.__new__(SeasonCog)
    cog.bot = MagicMock()
    cog.bot.season_service.get_setup_or_active_season = AsyncMock(
        return_value=None if stage is None else SimpleNamespace(id=7, stage=stage)
    )
    cog.bot.change_queue.ask = AsyncMock(return_value=1)
    # Nothing refuses the request before its panel is offered; what the queue refuses is the
    # change type's own and is tested through the real queue.
    cog.bot.change_queue.refused_now = AsyncMock(return_value=False)
    cog.bot.output_router.post_log = AsyncMock()
    return cog


def _interaction():
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user.id = 42
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.mark.parametrize(
    "stage, reply",
    [
        pytest.param(
            None, "\u274c There is no season to abort.", id="abort-with-no-season",
        ),
    ],
)
async def test_every_season_abort_refusal_is_recorded(stage, reply):
    """The core specification's record of what changed: a refusal is one line naming the member,
    what was refused and why. The admin Admin (id 42) runs /season abort with no season: they
    get today's reply word for word and nothing else, no panel, nothing is asked of the change
    queue, and the log channel gets exactly one line,
    "⛔ `/season abort` refused for `Admin` (<@42>) — " and the reply's words."""
    cog = _cog(stage)
    interaction = _interaction()
    interaction.user.display_name = "Admin"
    interaction.client = cog.bot
    interaction.command.qualified_name = "season abort"
    interaction.response.is_done = MagicMock(return_value=False)

    await undecorate(SeasonCog.season_abort)(cog, interaction)

    replies = [call.args[0] for call in interaction.response.send_message.await_args_list]
    replies += [call.args[0] for call in interaction.followup.send.await_args_list]
    assert replies == [reply]
    cog.bot.change_queue.ask.assert_not_awaited()
    logged = [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]
    assert logged == [f"\u26d4 `/season abort` refused for `Admin` (<@42>) \u2014 {reply[2:]}"]


# ---------------------------------------------------------------------------
# /season abort asks on the act's button alone (#830)
# ---------------------------------------------------------------------------


def _answered_as_discord_does(cog, interaction):
    """*interaction*, connected to the cog's log channel, reading as Discord's does: not answered
    until it replies or defers, and answered from then on."""
    interaction.user.display_name = "Admin"
    interaction.client = cog.bot
    interaction.command.qualified_name = "season abort"
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    return interaction


async def _settle() -> None:
    """Let the work the panel started in the background (its open and end notes) run out."""
    import asyncio

    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running))


def _changes_asked(cog) -> list:
    """The changes asked of the queue, the panel's own open and end notes left out."""
    calls = cog.bot.change_queue.ask.await_args_list
    return [call for call in calls if not str(call.args[0]).startswith("confirmation.")]


def _logged(cog) -> list[str]:
    return [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]


async def _offered(tmp_path):
    """Season 2 is in Configuration, on a database built from the migrations; the admin (Admin,
    id 42) runs /season abort. Gives the cog, the command's interaction, and the text and view
    of the one private panel it offered."""
    from leaguebot.framework.db.database import run_migrations

    cog = _cog(SeasonStage.CONFIGURATION)
    cog.bot.season_service.get_setup_or_active_season = AsyncMock(
        return_value=SimpleNamespace(id=7, season_number=2, stage=SeasonStage.CONFIGURATION)
    )
    cog.bot.db_path = str(tmp_path / "league.db")
    await run_migrations(cog.bot.db_path)
    interaction = _answered_as_discord_does(cog, _interaction())
    interaction.edit_original_response = AsyncMock()

    await undecorate(SeasonCog.season_abort)(cog, interaction)
    await _settle()

    interaction.response.send_message.assert_awaited_once()
    call = interaction.response.send_message.await_args
    assert call.kwargs.get("ephemeral") is True
    content = call.args[0] if call.args else call.kwargs["content"]
    return cog, interaction, str(content), call.kwargs["view"]


async def test_a_season_abort_offers_a_panel_and_asks_on_the_act_s_button(tmp_path):
    """Season 2 is in Configuration. The admin (Admin, id 42) runs /season abort. Nothing is
    asked of the change queue yet: the command answers with a private panel whose text ends
    "**This cannot be undone.**", offering "⛔ Abort the season" beside "Keep it", which lapses
    after two minutes; the text names season 2, and the panel is the bot's shared confirm-or-keep
    panel (`AskOnConfirmView`). The admin presses "⛔ Abort the season": the panel closes reading
    "✅ Confirmed. The outcome follows." and the queue is asked, once, through
    the press, as the admin's `/season abort`, for the season's end as one never raced, by
    `/season abort` — as the command asked at once until now."""
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    cog, interaction, text, view = await _offered(tmp_path)

    assert text.endswith("**This cannot be undone.**"), text
    assert "season 2" in text.lower(), text
    assert isinstance(view, AskOnConfirmView)
    assert view.confirm.label == "⛔ Abort the season"
    assert view.cancel.label == "Keep it"
    assert view.timeout == 120
    assert _changes_asked(cog) == []

    press = _answered_as_discord_does(cog, _interaction())
    await view.confirm.callback(press)
    await _settle()

    closed = press.response.edit_message.await_args
    assert closed.kwargs["content"] == "✅ Confirmed. The outcome follows.", closed
    assert closed.kwargs["view"] is None
    [asked] = _changes_asked(cog)
    assert asked.args[0] == "season.abort"
    assert asked.args[1] == {"season_id": 7, "command": "abort"}
    assert asked.kwargs["interaction"] is press
    assert asked.kwargs["what"] == "`/season abort`"
    interaction.response.defer.assert_not_awaited()


@pytest.mark.parametrize("ending", ["kept", "lapsed"])
@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_season_abort_left_unconfirmed_asks_nothing(tmp_path, ending):
    """Season 2 is in Configuration. The admin (Admin, id 42) runs /season abort, is offered its
    panel, and either presses "Keep it" or leaves the panel to lapse. Kept, the panel closes
    reading "↩️ Kept. Nothing was done from this confirmation." and the log channel records "↩️
    `/season abort` cancelled by `Admin` (<@42>)"; lapsed, it closes saying nothing was done from
    it and to run `/season abort` again if it is still needed, and the log records "⌛ `/season
    abort` lapsed unconfirmed (started by `Admin` (<@42>))". Beneath either line the log says the
    same, and claims nothing of how the season stands (#979). Either way nothing is asked of the change queue."""
    cog, interaction, _text, view = await _offered(tmp_path)

    if ending == "kept":
        press = _answered_as_discord_does(cog, _interaction())
        await view.cancel.callback(press)
        closed = press.response.edit_message.await_args
        expected, line = "↩️ Kept. Nothing was done from this confirmation.", (
            "↩️ `/season abort` cancelled by `Admin` (<@42>)")
    else:
        await view.on_timeout()
        closed = interaction.edit_original_response.await_args
        expected, line = (
            "⏱️ This confirmation lapsed. Nothing was done from it. "
            "Run `/season abort` again if it is still needed."), (
            "⌛ `/season abort` lapsed unconfirmed (started by `Admin` (<@42>))")
    await _settle()

    assert closed.kwargs["content"] == expected, closed
    assert closed.kwargs["view"] is None
    assert _changes_asked(cog) == []
    assert _logged(cog) == [
        f"{line}\n  Nothing was done from this confirmation. "
        "Run `/season abort` again if it is still needed."
    ]


async def test_a_season_abort_run_again_replaces_the_older_panel(tmp_path):
    """Season 2 is in Configuration. The admin runs /season abort, then Sam does, neither
    answering: the admin's panel closes in place saying a newer confirmation has replaced it, and
    Sam's stays live (#922)."""
    from tests.support.change_queue import another_manager, assert_only_the_newer_stands

    cog, first, _text, older = await _offered(tmp_path)
    second = _answered_as_discord_does(cog, _interaction())
    second.user = another_manager()
    second.edit_original_response = AsyncMock()

    await undecorate(SeasonCog.season_abort)(cog, second)
    await _settle()

    newer = second.response.send_message.await_args.kwargs["view"]
    assert_only_the_newer_stands(older, newer, first.edit_original_response)
