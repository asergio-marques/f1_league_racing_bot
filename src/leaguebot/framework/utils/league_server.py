"""One bot serves one league, on one Discord server — and this is where that is enforced.

**The league's server is the one `server_configs` row.** The first `/bot init` claims it, and
`ConfigService.claim_on` refuses to claim a second, so whichever server was set up
first is the league's until `/bot pack` clears the claim again. No setting names
the server in advance: a bot that is invited only where its host puts it — Discord's *Public Bot*
switch off, as the README requires — never meets a second server anyway, and this is the
safeguard for the mistake, not the mechanism a league relies on.

**The server is checked here, once, and nowhere after.** Every slash command passes through
`LeagueCommandTree.interaction_check` before its body runs, and every event listener asks
`is_foreign_guild` before it reads anything; `tests/repository/test_one_league_server.py` holds each
new listener to it. Past that point nothing in the bot scopes by
server: the tables carry no `server_id`, the services take none, and a query reads the
league's data because the database holds no other. A per-query scope that could never fail
would only suggest to a reader that it might.

**Buttons, menus and modals are checked too**, by `LeagueView` and `LeagueModal`, which every
view and modal in the bot derives from. The tree does not see them, and "the bot only posts in
the league's channels" is not enough: the persistent views answer their custom ids on any
message, so once a league has moved to another server, every button left on the old one would
otherwise still act on the league's data. `tests/repository/test_one_league_server.py` holds that no
view or modal derives from discord.py's own classes directly.

**A press no view answers is admitted here too**, by `leaguebot.framework.utils.leftover_press`,
which answers a button or menu a restart or a stopped view left behind, with the same refusals for
a foreign server and for an unclaimed one before it answers anything else.

**Upon another server the bot stays, and refuses.** It does not leave: leaving would make an
owner's mistake silent, where a refusal and the start-up warning below make it visible.
Autocomplete is refused by offering nothing, Discord accepting no message in reply to one.

**Before any server is set up**, or after `/bot pack` has freed the claim, no server is
foreign, and every command falls through to the tier guards — which refuse all but `/bot init`
and its four setting commands, as they always have. Buttons and forms are refused outright
while no server is claimed; see `LeagueView`.

**While a restore is waiting, nothing is admitted.** `admits` is also where the bot, standing still
for a staged restore (`leaguebot.framework.services.queue.standstill`), takes nothing from
anyone in the league's server: a command, a press or a form is refused with the standstill's reason,
seen by its member alone, and recorded in the log channel as one refusal line through `refuse`, the
one way the bot records a refusal. An autocomplete is refused by offering nothing, and records
nothing. The check comes after the server's own, so that someone on another server is refused as
ever, in the host's log alone, whether or not a restore waits.

**The same three classes are where a failure is answered.** A command, button or form that
raises is reported to its member, the log channel and the host's log by
`leaguebot.framework.utils.interaction_errors.report_failure`, which each class's `on_error` calls.

**A failed Discord event is answered by `on_event_error`**, which the builder attaches to the bot
as its `on_error`. An event has no member to tell, so the full error goes to the host's log and
one line, from `event_failure_line`, to the log channel.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Awaitable, Callable

import discord
from discord import app_commands

from leaguebot.framework.utils.answering import answer_for
from leaguebot.framework.utils.interaction_errors import (
    control_named,
    describe,
    describe_form,
    event_failure_line,
    report_failure,
)
from leaguebot.framework.utils.league_bot import LeagueBot, bot_of

log = logging.getLogger(__name__)

REFUSAL = "⛔ This bot serves another server's league and takes no commands here."

#: What a button or form is told while the bot serves no server at all.
UNCLAIMED_REFUSAL = (
    "⛔ This bot is between servers and acts on nothing until `/bot init` claims one."
)


async def is_foreign_guild(bot: LeagueBot, guild_id: int | None) -> bool:
    """Whether *guild_id* is a server other than the league's.

    False outside a server (a DM carries no guild, and the tier guards refuse it themselves)
    and False while no league is set up, so that `/bot init` can reach the server that will
    become the league's.
    """
    if guild_id is None:
        return False
    league = await bot.league_settings.get_league_server_id()
    return league is not None and guild_id != league


def guild_of(interaction: discord.Interaction) -> discord.Guild:
    """The server *interaction* came from, which by the time a command body asks is the league's.

    Every command body runs behind a tier guard, and a guard admits only a member, in the
    league's command channel — so an interaction that reaches a body has a server. discord.py
    types it as optional because an interaction in general need not. A None here means a body
    ran with no guard in front of it, and that is raised by name rather than left to surface
    as an ``AttributeError`` on ``None`` somewhere further in.
    """
    guild = interaction.guild
    if guild is None:
        command = getattr(interaction.command, "qualified_name", None)
        what = f"/{command}" if command else "An interaction"
        raise RuntimeError(
            f"{what} reached its body outside a server: it needs a guard that refuses a "
            "direct message"
        )
    return guild


def channel_id_of(interaction: discord.Interaction) -> int:
    """The id of the channel *interaction* came from.

    A command, a press or a submission always comes from a channel. discord.py types the id as
    optional because an interaction in general need not carry one, so a None here is raised by
    name rather than stored as a key or looked up.
    """
    channel_id = interaction.channel_id
    if channel_id is None:
        raise RuntimeError("An interaction arrived from no channel")
    return channel_id


async def league_guild(bot: LeagueBot) -> discord.Guild | None:
    """The league's Discord server, or None where none is set up or it is not in the cache.

    The one route from a scheduled job or a restart to the guild: the id lives in
    `server_configs` and nowhere else, so nothing reads it off a data row.
    """
    league = await bot.league_settings.get_league_server_id()
    return None if league is None else bot.get_guild(league)


def _what_was_tried(interaction: discord.Interaction) -> str:
    """What the member tried, as the log channel names it: the command, the control pressed, or a
    form."""
    if interaction.type is discord.InteractionType.component:
        return f"a press of `{control_named(interaction)}`"
    if interaction.type is discord.InteractionType.modal_submit:
        return "a form submission"
    return describe(interaction)


async def _refused_while_still(reason: str | None, interaction: discord.Interaction) -> bool:
    """Whether the bot stands still for a staged restore (*reason* is its reason, None where it
    does not), and *interaction* was refused for it.

    The member is answered with *reason*, and one refusal line goes to the log channel, through
    `refuse`. An autocomplete is refused by offering nothing, and recorded nowhere: Discord
    accepts no message in reply to one. The caller reads the standstill off the bot, so that this
    helper reaches nothing through it.
    """
    if reason is None:
        return False
    if interaction.type is not discord.InteractionType.autocomplete:
        from leaguebot.framework.utils.log_lines import refuse

        await refuse(interaction, reason, what=_what_was_tried(interaction))
    return True


async def admits(
    client: LeagueBot, interaction: discord.Interaction, *, while_unclaimed: bool = True
) -> bool:
    """Whether *interaction* may proceed: True unless it comes from a server not the league's.

    *while_unclaimed* is whether it may proceed while no server is claimed. The command tree
    passes True, so that `/bot init` can reach the server that will become the league's;
    the views and modals pass False — see `LeagueView`.

    A refused interaction is answered with `REFUSAL` or `UNCLAIMED_REFUSAL`, seen by its
    member alone — save an autocomplete, to which Discord accepts no message.

    **While the bot stands still for a staged restore**, every one this would otherwise admit
    (from the league's server, in a direct message, or, while no server is claimed, a command
    from any) is refused too: answered with the standstill's reason, and recorded in the log
    channel as one refusal line, naming the member and what they tried. An autocomplete is
    offered nothing and recorded nowhere. One from another server is refused as ever, in the
    host's log alone, whether or not the bot stands still: it is no member of the league.

    An admitted one is recorded, through `leaguebot.framework.utils.answering`, as the interaction
    this task answers: discord.py runs the check and the body in one task, so every log line
    the body writes can find its member there if the log channel cannot take it.
    """
    league = await client.league_settings.get_league_server_id()
    standstill = getattr(client, "standstill", None)
    still_for = standstill.reason if standstill is not None and standstill.active else None
    if league is None:
        # A direct message is refused too, where a view asks: a press in one acts on the
        # league's data as surely as a press in a server does.
        if while_unclaimed:
            if await _refused_while_still(still_for, interaction):
                return False
            answer_for(interaction)
            return True
        message = UNCLAIMED_REFUSAL
        log.info(
            "refused an interaction from server %s while no server is claimed (user %s)",
            interaction.guild_id,
            getattr(interaction.user, "id", None),
        )
    elif interaction.guild_id is None or interaction.guild_id == league:
        # Outside a server the tier guards, or the view's own checks, decide.
        if await _refused_while_still(still_for, interaction):
            return False
        answer_for(interaction)
        return True
    else:
        message = REFUSAL
        log.info(
            "refused an interaction from server %s, which is not the league's (user %s)",
            interaction.guild_id,
            getattr(interaction.user, "id", None),
        )
    if interaction.type is not discord.InteractionType.autocomplete:
        await interaction.response.send_message(message, ephemeral=True)
    return False


class LeagueCommandTree(app_commands.CommandTree[LeagueBot]):
    """The command tree, refusing every command from a server that is not the league's, and
    answering every command that fails."""

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        return await admits(self.client, interaction)

    async def on_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError, /
    ) -> None:
        command = interaction.command
        if command is not None and command._has_any_error_handlers():
            # A command that handles its own errors has answered already, as the library's
            # own handler assumes.
            return
        await report_failure(interaction, error, what=describe(interaction))


class LeagueView(discord.ui.View):
    """The base of every view the bot posts, refusing a press from a server not the league's.

    Discord asks a view's `interaction_check` before any of its buttons or menus runs. A view
    that overrides it must call this one first.

    **While no server is claimed, every press is refused.** Between `/bot pack` and the next `/bot
    init` no server is foreign, and the buttons the bot left on the server it moved from would
    otherwise act on the league's data from there. Before the first `/bot init` the bot has posted
    nothing, so nothing is lost.
    """

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        return await admits(bot_of(interaction), interaction, while_unclaimed=False)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item, /
    ) -> None:
        await report_failure(interaction, error, what=describe(interaction, item))


class LeagueModal(discord.ui.Modal):
    """The base of every modal the bot shows, refusing a submission from a server not the
    league's, as `LeagueView` refuses a press."""

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        return await admits(bot_of(interaction), interaction, while_unclaimed=False)

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item | None = None,
        /,
    ) -> None:
        # A modal's failure names no item, and discord.py passes none. `item` is declared
        # because discord.py's own `Modal` narrows `BaseView.on_error`, and a subclass has to
        # satisfy both.
        await report_failure(interaction, error, what=describe_form(self))


async def on_event_error(bot: LeagueBot, event: str, /, *args: object, **kwargs: object) -> None:
    """Report the failure of the listener for the Discord event *event*, called inside its `except`.

    The builder attaches it to the bot as `on_error`, with the bot bound first, in place of
    discord.py's own, which only logs. It is a function here, beside the base classes, and
    never a method of the bot (architecture.md, "Errors and failures"). The listener's own
    arguments are dropped: they can hold a member's message, and neither the host's log nor the
    log channel needs it to say which event failed.

    The host's log keeps the full error with its traceback, once. The log channel gets one line
    through the bot's log writer, which keeps a line it cannot post for retry as it keeps any.

    **It never raises**, being itself a failure path: where the line cannot be recorded, because
    the writer raises or the bot has none yet, that is logged and nothing more.
    """
    error = sys.exc_info()[1]
    log.error("the bot's handling of the Discord event %s failed", event, exc_info=error)
    if error is None:
        return
    router = getattr(bot, "output_router", None)
    if router is None:
        return
    try:
        await router.post_log(event_failure_line(event, error))
    except Exception as exc:  # noqa: BLE001 — the handler must never raise
        log.error(
            "could not record in the log channel that the handling of %s failed: %s",
            event,
            exc,
            exc_info=True,
        )


#: What a button or a menu built at runtime does when it is used.
Handler = Callable[[discord.Interaction], Awaitable[None]]


class CallbackButton(discord.ui.Button):
    """A button built at runtime, pressed through the handler it is given.

    discord.py's own way to give a button made in a loop its behaviour is to assign to its
    ``callback`` — a method, which the type check cannot follow an assignment to, and so could
    not check the handler against. This takes the handler when the button is made and calls it
    from the ``callback`` discord.py calls: the same button, pressed the same way.
    """

    def __init__(
        self,
        *,
        on_press: Handler,
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
        label: str | None = None,
        disabled: bool = False,
        custom_id: str | None = None,
        row: int | None = None,
    ) -> None:
        super().__init__(
            style=style, label=label, disabled=disabled, custom_id=custom_id, row=row
        )
        self._on_press = on_press

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._on_press(interaction)


class CallbackSelect(discord.ui.Select):
    """A menu built at runtime, answered through the handler it is given, as `CallbackButton`."""

    def __init__(
        self,
        *,
        on_choose: Handler,
        options: list[discord.SelectOption],
        placeholder: str | None = None,
        min_values: int = 1,
        max_values: int = 1,
        row: int | None = None,
    ) -> None:
        super().__init__(
            options=options,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            row=row,
        )
        self._on_choose = on_choose

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._on_choose(interaction)


def warn_if_serving_several(bot: LeagueBot) -> None:
    """Log a warning to the host when the bot sits in more than one server.

    A warning and nothing more: the refusal above already keeps the league's data to the
    league. This is what tells the host the bot was put somewhere it should not be.
    """
    guilds = sorted(bot.guilds, key=lambda guild: guild.id)
    if len(guilds) <= 1:
        return
    log.warning(
        "One bot serves one league, but this bot sits in %d servers: %s. Commands are "
        "refused everywhere but the league's own; remove the bot from the others.",
        len(guilds),
        ", ".join(f"{guild.name} ({guild.id})" for guild in guilds),
    )
