"""`/test-mode purge [channel]`: the preview a league admin is shown, and the confirmation on it.

The command defers, reads back the channels it covers, and shows the league admin who ran it how
many of the bot's messages would go from each, with "🗑️ Delete the old messages" and "Keep it",
the bot's shared confirm-or-keep panel (#830); nothing is asked of the change queue until they
confirm, and the preview records nothing. The act's press asks the `core.test_mode_purge` change
with the channels previewed and the time of the press; only the member who ran the command may
press, and a Keep it or a lapse is recorded once. Which messages
and channels a purge takes, and the change itself, are tested in `test_test_mode_purge.py`; the
command's refusal outside test mode with the cog's others, in `test_test_mode_cog_refusals.py`.
"""
from __future__ import annotations

import asyncio
import re
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.core.cogs.test_mode_cog import TestModeCog as Cog
from leaguebot.framework.db.database import get_connection
from tests.core.test_test_mode_purge import (
    _CONFIRMED,
    _ME,
    _MEMBER,
    _posted,
    _reachable,
    _server,
    _server_league,
)
from tests.support.channel_uses import setting_channels_given
from tests.support.held_messages import held_messages_given
from tests.support.undecorate import undecorate

_KIND = "core.test_mode_purge"
#: The league admin who runs the command, and another who presses its buttons.
ALEX_ID, BLAKE_ID = 4242, 4343
#: The change queue's clock as Alex runs the command, and as its act button is pressed.
_SHOWN = _CONFIRMED
_PRESSED = _CONFIRMED + timedelta(minutes=5)
_YESTERDAY = _CONFIRMED - timedelta(days=1)
#: The purge panel's two buttons: its act, and the shared "Keep it" (#830).
DELETE = "\U0001f5d1\ufe0f Delete the old messages"
KEEP = "Keep it"
#: What the panel reads once Alex presses Keep it (#830).
KEPT = "\u21a9\ufe0f Kept. Nothing was done from this confirmation."
LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was done from it. "
    "Run `/test-mode purge` again if it is still needed."
)


def _body():
    """`/test-mode purge`'s body, past its guards, found by its name."""
    for command in Cog.test_mode.walk_commands():
        if command.qualified_name == "test-mode purge":
            return undecorate(command)
    raise AssertionError("the bot has no /test-mode purge")


async def _league(tmp_path, *, stale: bool = True) -> SimpleNamespace:
    """A league in test mode on its server, whose interaction channel 100, log channel 101 and
    hub 102 stand. Where *stale*, 100 holds two of the bot's messages from the day before and a
    member's, 102 one of the bot's beside the hub panel 66, which core holds a record of, and 101
    one of the bot's; otherwise 100 holds a member's message alone and 102 and 101 nothing."""
    path = await _server_league(tmp_path)
    async with get_connection(path) as db:
        await db.execute("UPDATE server_configs SET test_mode_active = 1")
        if stale:
            await db.execute("UPDATE server_configs SET hub_message_id = 66")
        await db.commit()
    interaction, log, hub = _reachable(100), _reachable(101), _reachable(102)
    if stale:
        _posted(interaction, 61, _ME, at=_YESTERDAY)
        _posted(interaction, 62, _ME, at=_YESTERDAY)
        _posted(hub, 63, _ME, at=_YESTERDAY)
        _posted(hub, 66, _ME, at=_YESTERDAY)
        _posted(log, 64, _ME, at=_YESTERDAY)
    _posted(interaction, 65, _MEMBER, at=_YESTERDAY)
    guild = _server(interaction, log, hub)
    guild.id = 12408

    bot = MagicMock()
    bot.db_path = path
    bot.user = _ME
    bot.get_guild = MagicMock(return_value=guild)
    bot.get_channel = MagicMock(side_effect=guild.get_channel.side_effect)
    bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(test_mode_active=True)
    )
    bot.output_router.post_log = AsyncMock()
    bot.change_queue.ask = AsyncMock(return_value=7)
    bot.change_queue.now = MagicMock(return_value=_SHOWN)
    bot.setting_channels_read = setting_channels_given(path)["setting_channels_read"]
    bot.held_messages_read = held_messages_given(path)["held_messages_read"]
    cog = Cog.__new__(Cog)
    cog.bot = bot
    return SimpleNamespace(cog=cog, guild=guild, interaction=interaction, log=log, hub=hub)


def _interaction(league: SimpleNamespace, *, user_id: int = ALEX_ID, name: str = "Alex",
                 command: str | None = "test-mode purge") -> Any:
    """`/test-mode purge`, or a press of its buttons where *command* is None, by *name*, in the
    league's server, answering as Discord's does."""
    state = {"done": False}

    async def _answer(*_args: Any, **_kwargs: Any) -> None:
        state["done"] = True

    interaction = MagicMock()
    interaction.client = league.cog.bot
    interaction.guild = league.guild
    interaction.guild_id = league.guild.id
    if command is None:
        interaction.command = None
    else:
        interaction.command.qualified_name = command
        interaction.command._has_any_error_handlers = MagicMock(return_value=False)
    interaction.user.id = user_id
    interaction.user.display_name = name
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    interaction.edit_original_response = AsyncMock()
    interaction.followup.send = AsyncMock(return_value=MagicMock(edit=AsyncMock()))
    return interaction


async def _run(league: SimpleNamespace, channel: Any = None, *, user: Any = None) -> Any:
    """Alex, or *user*, runs `/test-mode purge`, naming *channel* or none. Gives their
    interaction."""
    interaction = _interaction(league)
    interaction.user = user or interaction.user
    await _body()(league.cog, interaction, channel)
    return interaction


def _shown(interaction: Any) -> list[Any]:
    """Every follow-up Alex was sent."""
    return interaction.followup.send.await_args_list


def _text(call: Any) -> str:
    return str(call.args[0]) if call.args else str(call.kwargs.get("content", ""))


def _offer(interaction: Any) -> tuple[str, discord.ui.View]:
    """The one follow-up the command answered with, and the buttons on it."""
    [call] = _shown(interaction)
    assert call.kwargs.get("ephemeral") is True
    view = call.kwargs.get("view")
    assert view is not None, "the preview offered no buttons"
    return _text(call), view


def _counted(text: str, channel_id: int) -> int | None:
    """The count the preview gives beside channel *channel_id*, None where it names it not."""
    for line in text.splitlines():
        if f"<#{channel_id}>" in line:
            numbers = re.findall(r"\b\d+\b", re.sub(r"<#\d+>", "", line))
            return int(numbers[0]) if numbers else None
    return None


async def _press(league: SimpleNamespace, view: Any, button: str, *,
                 user_id: int = ALEX_ID, name: str = "Alex") -> Any:
    """Alex, or *name*, presses the panel's act button ("confirm") or its other ("cancel"),
    whatever each is labelled. Gives the press."""
    press = _interaction(league, user_id=user_id, name=name, command=None)
    await getattr(view, button).callback(press)
    await _settle()
    return press


async def _settle() -> None:
    """Let the work the panel started in the background run to its end."""
    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running), return_exceptions=True)


def _purges_asked(league: SimpleNamespace) -> list[Any]:
    """Every ask of the purge's change, leaving out the panel's own bookkeeping."""
    return [
        call for call in league.cog.bot.change_queue.ask.await_args_list
        if call.args and call.args[0] == _KIND
    ]


def _log_lines(league: SimpleNamespace) -> list[str]:
    return [call.args[0] for call in league.cog.bot.output_router.post_log.await_args_list]


async def test_purge_defers_then_previews_counts_by_channel_and_queues_nothing_until_confirmed(
    tmp_path,
):
    """The interaction channel 100 holds two stale messages of the bot's and a member's, the hub
    102 one of the bot's and the hub panel, and the log channel 101 one of the bot's. Alex runs
    `/test-mode purge` naming no channel: it defers, seen by Alex alone, before reading any
    channel back, then answers by one follow-up, seen by Alex alone, giving 2 for 100 and 1 for
    102, the hub panel not counted, and not naming 101, on the bot's shared confirm-or-keep panel
    (`AskOnConfirmView`) with "🗑️ Delete the old messages" and "Keep it" (#830). Nothing is asked
    of the purge's change and nothing is logged."""
    league = await _league(tmp_path)
    read_at_defer: list[int] = []
    interaction = _interaction(league)
    answered = interaction.response.defer.side_effect

    async def _defer(*args: Any, **kwargs: Any) -> None:
        read_at_defer.extend(len(c.read) for c in (league.interaction, league.log, league.hub))
        await answered(*args, **kwargs)

    interaction.response.defer = AsyncMock(side_effect=_defer)
    await _body()(league.cog, interaction, None)

    interaction.response.defer.assert_awaited_once()
    assert interaction.response.defer.await_args.kwargs.get("ephemeral") is True
    assert read_at_defer == [0, 0, 0]
    text, view = _offer(interaction)
    assert _counted(text, 100) == 2
    assert _counted(text, 102) == 1
    assert "<#101>" not in text
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    assert isinstance(view, AskOnConfirmView)
    assert (view.confirm.label, view.cancel.label) == (DELETE, KEEP)
    assert _purges_asked(league) == []
    assert _log_lines(league) == []


async def test_purge_confirm_asks_the_change_with_the_previewed_channels_and_the_queue_s_now(
    tmp_path,
):
    """Alex runs `/test-mode purge` naming no channel, which previews 100 and 102, and presses
    "🗑️ Delete the old messages" five minutes later by the change queue's clock. The purge's change is asked once, on
    Alex's press, with the channels previewed, "all" for the channel named, and the time of the
    press by the queue's clock, written with its offset. The queue keeps it as "/test-mode purge",
    unquoted, for every line it writes of it, and a refusal of the press names
    `/test-mode purge`."""
    league = await _league(tmp_path)
    _, view = _offer(await _run(league))
    league.cog.bot.change_queue.now = MagicMock(return_value=_PRESSED)

    press = await _press(league, view, "confirm")

    [ask] = _purges_asked(league)
    payload = ask.args[1]
    assert sorted(payload["channel_ids"]) == [100, 102]
    assert payload["channel"] == "all"
    assert payload["before"] == _PRESSED.isoformat()
    assert ask.kwargs.get("interaction") is press
    assert (ask.kwargs["what"], ask.kwargs["refusal_what"]) == (
        "/test-mode purge", "`/test-mode purge`"
    )


async def test_only_the_member_who_ran_purge_may_confirm_it(tmp_path):
    """Alex runs `/test-mode purge`; Blake, another league admin, presses its "🗑️ Delete the old
    messages". Blake is told "⛔ Not your action.", seen by Blake alone, nothing is asked of the
    purge's change, and one line in the log channel records the refusal naming the command and
    Blake, as the shared confirm-or-keep panel names them (#830). Alex may still confirm it
    after."""
    league = await _league(tmp_path)
    _, view = _offer(await _run(league))

    blake = await _press(league, view, "confirm", user_id=BLAKE_ID, name="Blake")

    blake.response.send_message.assert_awaited_once_with("⛔ Not your action.", ephemeral=True)
    assert _purges_asked(league) == []
    [line] = _log_lines(league)
    assert line == f"⛔ `/test-mode purge` refused for `Blake` (<@{BLAKE_ID}>) — Not your action."

    await _press(league, view, "confirm")
    assert len(_purges_asked(league)) == 1


@pytest.mark.parametrize("ending", ["cancel", "lapse"])
@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_purge_cancel_is_recorded_once_and_a_lapse_once_and_neither_deletes_anything(
    tmp_path, ending
):
    """Alex runs `/test-mode purge`, then presses Keep it, or leaves the confirmation to lapse.
    Nothing is asked of the purge's change, and one line in the log channel records it: cancelled
    by Alex, or lapsed unconfirmed having been started by Alex, saying beneath that nothing was
    done from this confirmation and what to run again. The panel closes itself saying the same, no
    buttons left (#830, #979)."""
    league = await _league(tmp_path)
    asked = await _run(league)
    _, view = _offer(asked)

    if ending == "cancel":
        press = await _press(league, view, "cancel")
        press.response.edit_message.assert_awaited_once_with(content=KEPT, view=None)
    else:
        await view.on_timeout()
        await _settle()
        asked.followup.send.return_value.edit.assert_awaited_once_with(content=LAPSED, view=None)

    assert _purges_asked(league) == []
    [line] = _log_lines(league)
    first, *beneath = line.splitlines()
    named = f"`Alex` (<@{ALEX_ID}>)"
    if ending == "cancel":
        assert first == f"↩️ `/test-mode purge` cancelled by {named}"
    else:
        assert first == f"⌛ `/test-mode purge` lapsed unconfirmed (started by {named})"
    assert beneath == [
        "  Nothing was done from this confirmation. "
        "Run `/test-mode purge` again if it is still needed."
    ]


async def test_purge_with_nothing_to_delete_says_so_by_follow_up_with_no_buttons_and_logs_nothing(
    tmp_path,
):
    """The interaction channel 100 holds a member's message alone, and the hub 102 and the log
    channel 101 nothing. Alex runs `/test-mode purge`: one follow-up, seen by Alex alone, says
    there is nothing to delete and offers no buttons; nothing is asked of the change queue and
    nothing is logged."""
    league = await _league(tmp_path, stale=False)

    interaction = await _run(league)

    [call] = _shown(interaction)
    assert call.kwargs.get("ephemeral") is True
    assert call.kwargs.get("view") is None
    assert "nothing to delete" in _text(call).lower()
    league.cog.bot.change_queue.ask.assert_not_awaited()
    assert _log_lines(league) == []


async def test_purge_given_a_channel_previews_that_channel_alone(tmp_path):
    """The interaction channel 100 holds two stale messages of the bot's and the hub 102 one,
    beside its panel. Alex runs `/test-mode purge` naming 102: the preview gives 1 for 102, names
    no other channel
    and reads no other back; Alex presses its act button, and the purge's change is asked of 102 alone."""
    league = await _league(tmp_path)

    interaction = await _run(league, league.hub)

    text, view = _offer(interaction)
    assert _counted(text, 102) == 1
    assert "<#100>" not in text and "<#101>" not in text
    assert league.interaction.read == [] and league.log.read == []
    await _press(league, view, "confirm")
    [ask] = _purges_asked(league)
    assert ask.args[1]["channel_ids"] == [102]
    assert ask.args[1]["channel"] == 102


def _out_of_reach(league: SimpleNamespace, how: str) -> None:
    """Make the hub 102 *how*: "gone" from the server, or one where the bot may not manage
    messages ("no-manage-messages")."""
    if how == "gone":
        known = league.guild.get_channel.side_effect
        league.guild.get_channel = MagicMock(
            side_effect=lambda channel_id: None if channel_id == 102 else known(channel_id)
        )
        league.cog.bot.get_channel = MagicMock(side_effect=league.guild.get_channel.side_effect)
    else:
        league.hub.permissions_for = MagicMock(return_value=SimpleNamespace(
            view_channel=True, read_message_history=True, manage_messages=False,
        ))


@pytest.mark.parametrize("named, how, phrase", [
    pytest.param(101, None, "log channel", id="log-channel"),
    pytest.param(102, "gone", "<#102>", id="gone"),
    pytest.param(102, "no-manage-messages", "<#102>", id="no-manage-messages"),
])
async def test_purge_naming_a_channel_it_may_not_clear_is_refused_to_alex_alone_and_recorded(
    tmp_path, named, how, phrase
):
    """The log channel 101 and the hub 102 each hold a stale message of the bot's. Alex runs
    `/test-mode purge` naming the log channel 101, or naming the hub 102 once it is gone from the
    server or the bot may not manage messages there. Alex is answered once, seen by Alex alone,
    with no buttons: the log channel is refused as the log channel, the hub refused naming
    <#102>. One line in the log channel records the refusal for Alex with its reason, and
    nothing is asked of the change queue."""
    league = await _league(tmp_path)
    if how is not None:
        _out_of_reach(league, how)

    interaction = await _run(league, league.log if named == 101 else league.hub)

    sent = interaction.response.send_message.await_args_list + _shown(interaction)
    assert len(sent) == 1 and sent[0].kwargs.get("ephemeral") is True
    assert sent[0].kwargs.get("view") is None
    assert phrase in _text(sent[0])
    [line] = _log_lines(league)
    assert line.startswith(f"⛔ `/test-mode purge` refused for `Alex` (<@{ALEX_ID}>)")
    assert phrase in line
    league.cog.bot.change_queue.ask.assert_not_awaited()


@pytest.mark.parametrize("how", ["gone", "no-manage-messages"])
async def test_purge_naming_no_channel_previews_without_one_it_cannot_clear_and_names_it(
    tmp_path, how
):
    """The interaction channel 100 holds two stale messages of the bot's; the hub 102, holding
    one, is gone from the server, or one where the bot may not manage messages. Alex runs
    `/test-mode purge` naming no channel: the preview, seen by Alex alone, still gives 2 for 100
    and offers its act button, and names 102 as passed over without counting anything for it. Nothing
    is logged and nothing is asked of the purge's change. Alex then presses it: the purge's
    change is asked with 100 and the passed-over 102 alike, so that 102 is judged again at the
    change's turn and named there if it is still out of reach."""
    league = await _league(tmp_path)
    _out_of_reach(league, how)

    text, view = _offer(await _run(league))

    assert _counted(text, 100) == 2
    assert "<#102>" in text
    assert not _counted(text, 102)
    assert view.confirm in view.children
    assert _log_lines(league) == []
    assert _purges_asked(league) == []

    await _press(league, view, "confirm")

    [ask] = _purges_asked(league)
    assert sorted(ask.args[1]["channel_ids"]) == [100, 102]
    assert ask.args[1]["channel"] == "all"


@pytest.mark.parametrize("named,again", [
    pytest.param(None, None, id="every_channel"),
    pytest.param("hub", "hub", id="one_channel"),
    pytest.param("hub", None, id="one_channel_then_every"),
    pytest.param("hub", "interaction", id="another_channel"),
])
async def test_a_purge_asked_again_replaces_only_a_purge_of_the_same_channels(
    tmp_path, named, again
):
    """Alex runs `/test-mode purge` and answers nothing, and Sam runs it. Of the same channel, or
    of every channel both times, Alex's panel closes in place saying a newer confirmation has
    replaced it, and Sam's stays live; of one channel and then every channel, or of two different
    channels, both stay live (#922)."""
    from tests.support.change_queue import (
        another_manager,
        assert_both_stand,
        assert_only_the_newer_stands,
    )

    league = await _league(tmp_path)
    ran = [
        await _run(league, None if channel is None else getattr(league, channel), user=user)
        for channel, user in ((named, None), (again, another_manager()))
    ]
    await _settle()

    first, second = (_offer(interaction)[1] for interaction in ran)
    first_edit, second_edit = (
        interaction.followup.send.return_value.edit for interaction in ran)
    if named == again:
        assert_only_the_newer_stands(first, second, first_edit)
    else:
        assert_both_stand(first, second, first_edit, second_edit)
