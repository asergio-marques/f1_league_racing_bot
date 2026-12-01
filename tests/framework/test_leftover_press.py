"""A press on a button or menu no view answers any longer is answered and recorded (#750).

A one-shot panel stops once it is answered or lapses, and every view in memory is lost at a
restart, so its buttons can outlive it. Discord would otherwise say "This interaction failed"
and nothing would be recorded. The bot's view store answers such a press instead: on a private
panel the panel's text becomes the refusal, with no buttons (D1); on a public message the refusal
comes privately and the message keeps its buttons, since others on it may still be live. Each is
recorded in the log channel, naming the control. A press from another server, or while no server
is claimed, gets the refusal `LeagueView` gives it.

Constitution, as decided in #750: no restart leaves an unanswerable button, and a press on a
withdrawn button is refused with a reply and recorded.

Every test here is `async def`: several construct a `discord.ui.View`, and the fallback runs in
the background.
"""
from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.utils.league_server import (
    REFUSAL,
    UNCLAIMED_REFUSAL,
    CallbackButton,
    LeagueView,
)
from leaguebot.framework.utils.member_names import member_named
from tests.support.change_queue import http_error, member, set_user

NOT_YET = "#750: a press no view answers reaches nothing (the leftover-press fallback is unbuilt)"

LEFTOVER = "⛔ This is no longer in use. Nothing was changed."
LEAGUE = 5550
ELSEWHERE = 5551
PRESSER = member(4242, "Admin")
NAMED = member_named("Admin", 4242)
PANEL_ID = 9001
BUTTON = {"type": 2, "style": 1, "label": "Confirm", "custom_id": "leftover:confirm"}
MENU = {
    "type": 3,
    "custom_id": "leftover:round",
    "placeholder": "Choose a round",
    "options": [{"label": "Round 1", "value": "1"}],
}


def _bot(league: int | None = LEAGUE) -> Any:
    """A bot serving *league*, its log channel recording what it is given."""
    bot = MagicMock()
    bot.league_settings.get_league_server_id = AsyncMock(return_value=league)
    bot.output_router.post_log = AsyncMock()
    return bot


def _leftover(bot: Any, control: dict[str, Any] = BUTTON, *, private: bool = True,
              guild_id: int | None = LEAGUE) -> Any:
    """A press of *control*, on a message carrying it that no view answers: a private panel where
    *private*, else a public message. Its response and follow-ups are recorded."""
    interaction = MagicMock()
    interaction.client = bot
    interaction.type = discord.InteractionType.component
    interaction.guild_id = guild_id
    interaction.user = PRESSER
    interaction.command = None
    interaction.data = {"custom_id": control["custom_id"], "component_type": control["type"]}
    interaction.custom_id = control["custom_id"]
    interaction.message.id = PANEL_ID
    interaction.message.flags.ephemeral = private
    interaction.message.components = [discord.ActionRow({"type": 1, "components": [control]})]
    answered = {"done": False}

    async def _answer(*_args: Any, **_kwargs: Any) -> None:
        answered["done"] = True

    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.followup.send = AsyncMock()
    return interaction


def _lines(bot: Any) -> list[str]:
    return [call.args[0] for call in bot.output_router.post_log.await_args_list]


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize(
    ("control", "named"),
    [(BUTTON, "Confirm"), (MENU, "Choose a round")],
    ids=["button", "menu"],
)
async def test_a_leftover_press_on_a_private_panel_turns_it_into_the_refusal(control, named):
    """D1: a press on a private panel no view answers replaces the panel's text with the refusal
    and takes its buttons away. That edit is the only reply, and the refusal is recorded once,
    naming the member and the control by its label, or a menu by its placeholder."""
    from leaguebot.framework.utils.leftover_press import answer_leftover_press

    bot = _bot()
    press = _leftover(bot, control)

    await answer_leftover_press(press)

    press.response.edit_message.assert_awaited_once_with(content=LEFTOVER, view=None)
    press.response.send_message.assert_not_awaited()
    press.followup.send.assert_not_awaited()
    [line] = _lines(bot)
    assert line.startswith("⛔") and NAMED in line and named in line


@pytest.mark.xfail(strict=True, reason=NOT_YET)
async def test_a_private_panel_discord_will_not_edit_gets_the_refusal_privately():
    """Where Discord refuses to edit the private panel, the refusal comes as a private reply
    instead, and it is still recorded once."""
    from leaguebot.framework.utils.leftover_press import answer_leftover_press

    bot = _bot()
    press = _leftover(bot)
    press.response.edit_message.side_effect = http_error(discord.NotFound, status=404)

    await answer_leftover_press(press)

    press.response.send_message.assert_awaited_once_with(LEFTOVER, ephemeral=True)
    [line] = _lines(bot)
    assert NAMED in line and "Confirm" in line


@pytest.mark.xfail(strict=True, reason=NOT_YET)
async def test_a_leftover_press_on_a_public_message_is_refused_privately_and_keeps_its_buttons():
    """A public message may carry buttons other views still answer, as the hub's panel does: the
    refusal goes to the member alone, the message is left as it is, and the refusal is recorded
    naming the control."""
    from leaguebot.framework.utils.leftover_press import answer_leftover_press

    bot = _bot()
    press = _leftover(bot, private=False)

    await answer_leftover_press(press)

    press.response.send_message.assert_awaited_once_with(LEFTOVER, ephemeral=True)
    press.response.edit_message.assert_not_awaited()
    [line] = _lines(bot)
    assert NAMED in line and "Confirm" in line


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize(
    ("guild_id", "league", "refusal"),
    [(ELSEWHERE, LEAGUE, REFUSAL), (LEAGUE, None, UNCLAIMED_REFUSAL)],
    ids=["another server", "no server claimed"],
)
async def test_a_leftover_press_the_league_would_not_admit_gets_that_refusal(
    guild_id, league, refusal
):
    """Constitution I: a press from a server not the league's, or one while no server is
    claimed, is refused as `LeagueView` refuses it, privately, and the panel is left as it is.
    Neither reaches the log channel."""
    from leaguebot.framework.utils.leftover_press import answer_leftover_press

    bot = _bot(league)
    press = _leftover(bot, guild_id=guild_id)

    await answer_leftover_press(press)

    press.response.send_message.assert_awaited_once_with(refusal, ephemeral=True)
    press.response.edit_message.assert_not_awaited()
    bot.output_router.post_log.assert_not_awaited()


# ── The seam: discord.py's own dispatch of a press ────────────────────────────
#
# The fallback overrides `ViewStore.dispatch_view`, a private seam of discord.py, because an
# `on_interaction` listener cannot tell a stopped view from a live one. These tests run a press
# through the real `ConnectionState.parse_interaction_create` of the bot `create_bot` builds.


_BOT_USER: Any = {"id": "7002", "username": "bot", "discriminator": "0", "avatar": None}


def _built_bot(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, AsyncMock]:
    """The bot as `create_bot` builds it, serving `LEAGUE`, with the fallback replaced by a
    recorder."""
    from leaguebot.__main__ import create_bot
    from leaguebot.framework.utils import leftover_press

    fallback = AsyncMock()
    monkeypatch.setattr(leftover_press, "answer_leftover_press", fallback)
    bot = create_bot()
    set_user(bot, discord.ClientUser(state=bot._connection, data=_BOT_USER))
    bot.league_settings = MagicMock()
    bot.league_settings.get_league_server_id = AsyncMock(return_value=LEAGUE)
    return bot, fallback


def _gateway_press(custom_id: str, *, message_id: int = PANEL_ID) -> dict[str, Any]:
    """The gateway's payload for a press of the button *custom_id* on message *message_id*, in the
    league's server."""
    user = {"id": "4242", "username": "admin", "discriminator": "0", "avatar": None}
    return {
        "id": "7001",
        "application_id": "7002",
        "type": 3,
        "token": "token",
        "version": 1,
        "guild_id": str(LEAGUE),
        "channel": {"id": "7003", "type": 0, "guild_id": str(LEAGUE), "name": "panels",
                    "position": 0, "permission_overwrites": []},
        "channel_id": "7003",
        "member": {"user": user, "roles": [], "joined_at": "2026-01-01T00:00:00+00:00",
                   "deaf": False, "mute": False, "flags": 0},
        "attachment_size_limit": 8388608,
        "data": {"custom_id": custom_id, "component_type": 2},
        "message": {
            "id": str(message_id),
            "channel_id": "7003",
            "author": _BOT_USER,
            "content": "A panel",
            "timestamp": "2026-01-01T00:00:00+00:00",
            "edited_timestamp": None,
            "tts": False,
            "mention_everyone": False,
            "mentions": [],
            "mention_roles": [],
            "attachments": [],
            "embeds": [],
            "pinned": False,
            "type": 0,
            "flags": 64,
            "components": [{"type": 1, "components": [dict(BUTTON, custom_id=custom_id)]}],
        },
    }


async def _settle() -> None:
    """Let the work the press started in the background run to its end."""
    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running))


class _Answering(LeagueView):
    """A view answering the button *custom_id*, its presses set on `pressed`."""

    def __init__(self, custom_id: str, *, timeout: float | None = None) -> None:
        super().__init__(timeout=timeout)
        self.pressed = asyncio.Event()
        self.add_item(CallbackButton(on_press=self._press, label="Confirm", custom_id=custom_id))

    async def _press(self, _interaction: discord.Interaction) -> None:
        self.pressed.set()


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize("left", ["never registered", "stopped"])
async def test_a_press_no_view_answers_reaches_the_fallback(monkeypatch, left):
    """Through discord.py's own dispatch, a press whose button no view answers reaches the
    fallback, once: one whose id was never registered (a button a restart left), and one whose
    view has stopped (a panel answered or lapsed)."""
    bot, fallback = _built_bot(monkeypatch)
    custom_id = "leftover:confirm"
    if left == "stopped":
        view = _Answering(custom_id)
        bot.add_view(view, message_id=PANEL_ID)
        view.stop()

    bot._connection.parse_interaction_create(_gateway_press(custom_id))
    await _settle()

    fallback.assert_awaited_once()
    [press] = [arg for arg in fallback.await_args.args if isinstance(arg, discord.Interaction)]
    assert press.data["custom_id"] == custom_id and press.message.id == PANEL_ID


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize("registered", ["per message", "persistent", "the hub's"])
async def test_a_press_a_registered_view_answers_never_reaches_the_fallback(
    monkeypatch, registered
):
    """A press a view answers goes to that view alone: one registered for its message, one
    registered for any message (as Retry and Discard are), and the hub's panel."""
    bot, fallback = _built_bot(monkeypatch)
    if registered == "the hub's":
        from leaguebot.core.services.modules import hub_service

        pressed = asyncio.Event()

        async def press(*_args: Any, **_kwargs: Any) -> None:
            pressed.set()

        monkeypatch.setattr(hub_service, "press", press)
        option = hub_service.HubOption(
            key="licence", label="View licence", order=10, respond=AsyncMock()
        )
        hub_options = hub_service.HubOptions()
        hub_options.register_option(option)
        bot.add_view(hub_service.HubPanelView([option], hub_options=hub_options))
        custom_id = f"{hub_service.CUSTOM_ID_PREFIX}licence"
    else:
        custom_id = "registered:confirm"
        view = _Answering(custom_id)
        bot.add_view(view, message_id=PANEL_ID if registered == "per message" else None)
        pressed = view.pressed

    bot._connection.parse_interaction_create(_gateway_press(custom_id))
    await asyncio.wait_for(pressed.wait(), timeout=5)
    await _settle()

    fallback.assert_not_awaited()
