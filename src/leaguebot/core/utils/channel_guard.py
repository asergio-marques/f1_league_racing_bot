"""The two tiers of authority, and the guards that ask for them.

Every command of the bot sits in one tier and no other:

  **League admin** holds the league admin role. They govern what the bot is upon the server
  and everything that may undo a league entire — starting over, enabling and disabling a
  module, every command of test mode, and the commands that destroy what a league is built
  from where nothing puts it back.

  **League manager** holds the manager role, or the league admin role. They run the
  league: its seasons, divisions, rounds, tracks, teams, drivers and seats, the
  configuration of every module, and the results and standings that follow.

Both tiers are roles the league configures. **Discord's own permissions are not a route to
either**, and `manage_guild` is consulted nowhere. A Discord permission is a property of the server
— it carries the power to delete channels and ban members, and is given for reasons that have
nothing to do with a racing league. A tier is a property of the league.

**The server owner** stands outside both, for one command alone: `/bot factory-reset`, which
returns the bot to a fresh install and leaves nothing of the league behind. No role the league
configures can reach it, because a role is itself something the league configures and a
factory reset destroys; only the Discord server's owner may run it, whatever roles anyone
else holds. It is the one exception to "a tier is a role the league configures"; `server_owner_only`
asks for it.

Within the two tiers the single exception is `bot_setup_only`, worn by `/bot init` and the four single-setting
commands. Those accept the Administrator permission as well as the role, and run from any
channel, because they are what repairs the settings every other guard reads: a deleted
interaction channel, or a league admin role removed from the server, would otherwise be
unrepairable.

**Order of the checks.** Channel first, then permission. Whether refusing an unauthorised
member in the wrong channel discloses more than it should is a separate question, not settled
here.

**Before the bot is set up.** With no `ServerConfig` there is no channel to check and no role
anyone can hold, so only `bot_setup_only` proceeds — on the Administrator permission, which
is the only thing that can exist at that point. Every other command is refused and told to
run `/bot init`.

**A refusal names a role, never mentions one.** A refusal that pinged the league admin role
would notify every holder of it each time somebody mistyped a command.

**A refusal is recorded in the log channel, where the league's own can be told from the rest.**
The tier guards record every refusal of a command used on the league's server, save one of a
command marked `changes_nothing` — a view, a list or a preview, which record nothing, a refusal
included, and whose refusal the member alone sees: the wrong
channel, no league admin role configured, not a league admin, not a league manager. Two kinds go
to the host's log alone, the member being answered as ever: a refusal before the bot is set up,
when there is no log channel, and any refusal of a command used in a direct message, from which
the bot cannot tell whether the person belongs to the league. Whether to record rests on whether
a server configuration exists and on the interaction having come from a server, never on the log
channel's id, which the output router alone names.
"""

from __future__ import annotations

import functools
import logging
import sqlite3
from typing import Callable, Any

import discord
from discord import Interaction

# `app_commands` is imported for its side effect on *other* modules, and removing it as an
# unused import breaks every command whose signature names it.
#
# `functools.wraps` gives each guard's wrapper the identity of the function it wraps, but not
# its globals: the wrapper is defined here, so `wrapper.__globals__` is this module's. Cogs
# run under `from __future__ import annotations`, so a parameter annotated
# `app_commands.Range[int, 1, 9999]` reaches discord.py as the *string* "app_commands.Range[...]",
# and `_extract_parameters_from_callback` resolves it against `callback.__globals__` — this
# namespace. A name a command signature uses must therefore be importable here, however
# unused it looks. Pinned by `test_a_command_annotation_resolves_against_this_module`.
from discord import app_commands  # noqa: F401

from leaguebot.framework.utils.interaction_errors import describe
from leaguebot.framework.utils.log_lines import refuse

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The two tiers
# ---------------------------------------------------------------------------

#: The tier a decorated command sits in, readable off its callback. Set by the three
#: decorators below and asserted in bulk by `tests/core/test_command_tiers.py`, which is
#: what stops a new command shipping without a tier or drifting into the wrong one.
TIER_ATTRIBUTE = "__league_tier__"

#: Marks a command exempt from the interaction-channel rule. Only `bot_setup_only` and
#: `server_owner_only` set it.
CHANNEL_EXEMPT_ATTRIBUTE = "__league_channel_exempt__"

LEAGUE_ADMIN = "league admin"
LEAGUE_MANAGER = "league manager"
SERVER_OWNER = "server owner"

_NOT_SET_UP = (
    "⛔ This server has not been set up yet. A server administrator must run `/bot init`."
)
_NOT_IN_A_SERVER = "⛔ This command can only be used inside a server."
_WRONG_CHANNEL = "⛔ This command can only be used in the configured interaction channel."
_NO_ADMIN_ROLE = (
    "⛔ No league admin role is configured, so nobody holds the tier this command asks "
    "for. Somebody with Discord's **Administrator** permission can set one with "
    "`/bot admin-role`, from any channel."
)


def _role_name(guild: Any, role_id: int | None, fallback: str) -> str:
    """The role's name for a refusal message.

    Its *name*, never its mention: a refusal that pinged the role would notify every holder
    of it each time somebody mistyped a command. Falls back to a description where the role
    has been deleted from the server, which is exactly when a member is most likely to meet
    one of these refusals.
    """
    if guild is None or role_id is None:
        return fallback
    role = guild.get_role(role_id)
    return f"**{role.name}**" if role is not None else fallback


def role_grant_refusal(
    role: Any,
    *,
    stands_for: str = "a team",
    remedy: str = "Choose a role of the team's own.",
    managed_remedy: str | None = None,
) -> str | None:
    """Why the bot could not grant *role* to a driver, or None where it can.

    A team's role is granted to every driver placed in it and revoked when they leave. One the bot
    cannot grant would stop the change queue at each of them when the season's placements are
    confirmed, and leave the driver a later command places without it [COR-QUE-048]. The four cases
    are refused where the role is set, which is the one moment a league is there to choose another:

    * **@everyone**, which is everybody on the server and is granted to nobody;
    * a role **managed by Discord or a bot** — a bot's own, Server Booster, a linked role — which
      Discord grants and revokes itself and refuses anybody else;
    * a role **at or above the bot's own highest**, which Discord refuses by hierarchy;
    * **any** role while the bot lacks Manage Roles.

    The hierarchy and the permission can change after this, so this is a check at the moment of
    setting and not a guarantee; it catches the misconfiguration a league can see and fix.

    The league's driver role is granted on the same terms, so *stands_for* names what the role
    is for in the first two refusals. *remedy* follows the `@everyone` refusal alone. A managed
    role is refused in one plain sentence that names what it cannot be given to, followed by
    *managed_remedy* only where the caller has one for it. The last two name their own remedy,
    which is the same whatever the role is for.
    """
    if getattr(role, "is_default", None) is not None and role.is_default():
        return (
            f"`@everyone` is everybody on the server, so it cannot stand for {stands_for}. "
            f"{remedy}"
        )
    if getattr(role, "managed", False):
        mention = getattr(role, "mention", None) or getattr(role, "name", "that role")
        sentence = (
            f"{mention} is managed by Discord or a bot, so it can't be given to {stands_for}."
        )
        return sentence if managed_remedy is None else f"{sentence} {managed_remedy}"

    me = getattr(getattr(role, "guild", None), "me", None)
    if me is None:
        return None
    permissions = getattr(me, "guild_permissions", None)
    if permissions is not None and not getattr(permissions, "manage_roles", False):
        return (
            "I cannot grant any role: the bot is missing the **Manage Roles** permission. "
            "Grant it, then try again."
        )
    top_role = getattr(me, "top_role", None)
    if top_role is not None and not top_role > role:
        mention = getattr(role, "mention", None) or getattr(role, "name", "that role")
        return (
            f"{mention} sits at or above my own highest role, so Discord will not let me "
            "grant it. Move my role above it in the server's role list, then try again."
        )
    return None


#: What the league's driver role stands for, in a refusal to grant it.
DRIVER_ROLE_STANDS_FOR = "the league's drivers"


def league_role_faults(
    guild: Any, base_role_id: int | None, driver_role_id: int | None
) -> list[str]:
    """What is wrong with the league's two roles upon the server, each fault a full sentence.

    Opening signups and confirming a season's configuration both ask this. A role that
    is only *stored* is not enough: the base role is who can see the signup channel and who is
    pinged when it opens, and the driver role is granted at every approval by
    `signup.approve`, whose approval stands without it where it cannot be granted [SGN-REV-018].
    Either fault would otherwise be met at every signup of the window.

    Three faults: the base role no longer on the server, the driver role no longer on the
    server, and a driver role the bot cannot grant (`role_grant_refusal`). The base role is not
    judged grantable, the league and not the bot being who grants it.

    **Judges only what it can see.** A role that is not set is the caller's to name, with the
    command that sets it; and with no guild there is nothing to look a role up in, so nothing
    is said rather than a role being called missing on no evidence.
    """
    if guild is None:
        return []
    faults: list[str] = []
    if base_role_id is not None and guild.get_role(base_role_id) is None:
        faults.append(
            "The league's **base role** is no longer on the server — replace it with "
            "`/bot base-role`."
        )
    if driver_role_id is not None:
        driver_role = guild.get_role(driver_role_id)
        if driver_role is None:
            faults.append(
                "The league's **driver role** is no longer on the server — replace it with "
                "`/bot driver-role`."
            )
        else:
            refusal = role_grant_refusal(
                driver_role,
                stands_for=DRIVER_ROLE_STANDS_FOR,
                remedy="Choose another with `/bot driver-role`.",
                managed_remedy="Choose another with `/bot driver-role`.",
            )
            if refusal is not None:
                faults.append(f"The league's **driver role**: {refusal}")
    return faults


def _member_of(interaction: Interaction) -> discord.Member | None:
    """The invoking member, or None where the interaction did not come from a server."""
    user = interaction.user
    return user if isinstance(user, discord.Member) else None


def has_administrator(member: discord.Member) -> bool:
    """Whether *member* holds Discord's Administrator permission.

    Consulted only by `bot_setup_only`. Everywhere else the tiers are roles.
    """
    return bool(member.guild_permissions.administrator)


def is_league_admin(config: Any, member: discord.Member) -> bool:
    """Whether *member* holds the league admin tier.

    False where the league has configured no admin role — there is no such thing as
    holding a tier nobody has defined, and inventing a fallback to a Discord permission is
    the conflation this model removes.
    """
    role_id = getattr(config, "league_admin_role_id", None)
    if role_id is None:
        return False
    return any(role.id == role_id for role in member.roles)


def is_league_manager(config: Any, member: discord.Member) -> bool:
    """Whether *member* holds the league manager tier.

    The manager role, or the league admin role — a league admin can do everything a
    league manager may, so the higher tier carries the lower within it and no member needs
    both roles.
    """
    if is_league_admin(config, member):
        return True
    role_id = getattr(config, "manager_role_id", None)
    if role_id is None:
        return False
    return any(role.id == role_id for role in member.roles)


def may_set_up_bot(config: Any, member: discord.Member) -> bool:
    """Whether *member* may change the bot's four settings.

    The league admin role, or Discord's Administrator permission. The permission is
    admitted here and nowhere else: these are the commands that repair the settings every
    other guard reads, so a league whose admin role was deleted — or which has not chosen
    one yet — must still have a way back.
    """
    if has_administrator(member):
        return True
    return is_league_admin(config, member)


#: Set on a command that changes nothing — a view, a list, a preview. The guards answer its
#: refusals as ever but leave the log channel alone: such a command "shall record nothing"
#: (core specification [COR-LOG-005]).
CHANGES_NOTHING_ATTRIBUTE = "_changes_nothing"


def changes_nothing(func: Callable) -> Callable:
    """Mark a view, list or preview command, so a guard's refusal of it is not recorded.

    Worn directly above the `def`, below the tier guard: the guard reads the mark from the
    function it wraps, and `functools.wraps` carries it to the wrapper for anything that
    inspects the command afterwards.
    """
    setattr(func, CHANGES_NOTHING_ATTRIBUTE, True)
    return func


async def _refuse(interaction: Interaction, message: str, *, record: bool) -> None:
    """Turn the member away with *message*, seen by them alone.

    Where *record*, the refusal is written to the log channel too, through `refuse`. Where not,
    the member is answered as ever and the host's log alone keeps the refusal, naming the
    command, the user and the server: a refusal to someone whose standing the bot cannot know —
    another server, a direct message, a server not yet set up — is not the league's to read.
    """
    if record:
        await refuse(interaction, message, what=describe(interaction))
        return
    await interaction.response.send_message(message, ephemeral=True)
    log.info(
        "%s refused to user %s (id=%s) in guild %s",
        describe(interaction),
        interaction.user,
        interaction.user.id,
        interaction.guild_id,
    )


def _tier_guard(tier: str) -> Callable[[Callable], Callable]:
    """Build one of the two channel-bound tier decorators."""

    def decorate(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(self: Any, interaction: Interaction, *args: Any, **kwargs: Any) -> None:
            config = await self.bot.config_service.get_server_config()
            # Whether a refusal is recorded rests on whether a server configuration exists, and
            # on the interaction having come from a server. Not on the log channel, which is the
            # router's alone to name: with no configuration there is no league to record it for.
            # A view, list or preview changes nothing and records nothing, a refusal included.
            records = not getattr(func, CHANGES_NOTHING_ATTRIBUTE, False)
            in_a_server = interaction.guild_id is not None and records
            if config is None:
                await _refuse(interaction, _NOT_SET_UP, record=False)
                return

            if interaction.channel_id != config.interaction_channel_id:
                log.warning(
                    "%s: command /%s blocked — wrong channel (channel_id=%s, expected=%s) "
                    "by user %s (id=%s) in guild %s",
                    tier,
                    func.__name__,
                    interaction.channel_id,
                    config.interaction_channel_id,
                    interaction.user,
                    interaction.user.id,
                    interaction.guild_id,
                )
                await _refuse(interaction, _WRONG_CHANNEL, record=in_a_server)
                return

            member = _member_of(interaction)
            if member is None:
                await _refuse(interaction, _NOT_IN_A_SERVER, record=False)
                return

            if tier == LEAGUE_ADMIN:
                if config.league_admin_role_id is None:
                    await _refuse(interaction, _NO_ADMIN_ROLE, record=records)
                    return
                if not is_league_admin(config, member):
                    name = _role_name(
                        interaction.guild, config.league_admin_role_id, "the league admin role"
                    )
                    await _refuse(
                        interaction,
                        f"⛔ This command is a league admin's. You need {name}.",
                        record=records,
                    )
                    return
            elif not is_league_manager(config, member):
                manager = _role_name(
                    interaction.guild, config.manager_role_id, "the manager role"
                )
                admin = _role_name(
                    interaction.guild, config.league_admin_role_id, "the league admin role"
                )
                await _refuse(
                    interaction,
                    f"⛔ You don't have permission to use this command. "
                    f"You need {manager}, or {admin}.",
                    record=records,
                )
                return

            await func(self, interaction, *args, **kwargs)

        setattr(wrapper, TIER_ATTRIBUTE, tier)
        setattr(wrapper, CHANNEL_EXEMPT_ATTRIBUTE, False)
        return wrapper

    return decorate


#: A league admin's command, given in the interaction channel.
league_admin_only = _tier_guard(LEAGUE_ADMIN)

#: A league manager's command, given in the interaction channel. A league admin passes it
#: too, holding the lower tier within the higher.
league_manager_only = _tier_guard(LEAGUE_MANAGER)


def bot_setup_only(func: Callable) -> Callable:
    """`/bot init` and the four commands that change one setting each.

    A league admin's tier, but reachable by Discord's Administrator permission as well, and
    from any channel. Both exemptions have the same cause: these commands repair the very
    settings the other guards read, so gating them on those settings would lock a league out
    of the one failure the commands exist to fix. A refusal is recorded in the log channel
    where a configuration exists, and goes to the host's log alone before `/bot init`.
    """

    @functools.wraps(func)
    async def wrapper(self: Any, interaction: Interaction, *args: Any, **kwargs: Any) -> None:
        member = _member_of(interaction)
        if member is None:
            await _refuse(interaction, _NOT_IN_A_SERVER, record=False)
            return

        # Read before the permission check because the league admin role is one of the
        # things being repaired: a server with no configuration at all has no role for
        # anyone to hold, and the Administrator permission is the only way in.
        config = await self.bot.config_service.get_server_config()

        if not may_set_up_bot(config, member):
            # Recorded only where a configuration exists: before `/bot init` there is no log
            # channel, and the refusal goes to the host's log alone.
            name = _role_name(
                getattr(interaction, "guild", None),
                getattr(config, "league_admin_role_id", None),
                "the league admin role",
            )
            await _refuse(
                interaction,
                f"⛔ You need {name}, or Discord's **Administrator** permission, "
                f"to change the bot's settings.",
                record=config is not None,
            )
            return

        await func(self, interaction, *args, **kwargs)

    setattr(wrapper, TIER_ATTRIBUTE, LEAGUE_ADMIN)
    setattr(wrapper, CHANNEL_EXEMPT_ATTRIBUTE, True)
    return wrapper


def server_owner_only(func: Callable) -> Callable:
    """`/bot factory-reset`: the Discord server's owner, and nobody else.

    Not a tier the league configures — see the module docstring. From any channel, and
    whether or not the bot is set up, since a factory reset reads none of the settings the
    other guards rest on and may be the way out of a configuration past repair. Its setting is
    read only once the owner check has failed, and only to decide whether the refusal is
    recorded (it is where a configuration exists), so the owner's path reads none.
    """

    @functools.wraps(func)
    async def wrapper(self: Any, interaction: Interaction, *args: Any, **kwargs: Any) -> None:
        guild = getattr(interaction, "guild", None)
        if guild is None or _member_of(interaction) is None:
            await _refuse(interaction, _NOT_IN_A_SERVER, record=False)
            return
        if interaction.user.id != guild.owner_id:
            log.warning(
                "server owner: /%s refused to user %s (id=%s), who does not own guild %s",
                func.__name__,
                interaction.user,
                interaction.user.id,
                interaction.guild_id,
            )
            # The configuration is read here, after the owner check has failed, and only to
            # decide whether to record: the owner's own path reads no setting.
            # A configuration past repair is what a factory reset exists for, so a read that
            # fails must not cost the member their answer: it is kept in the host's log and
            # the refusal is not recorded.
            try:
                config = await self.bot.config_service.get_server_config()
                record = config is not None
            except sqlite3.Error:
                log.exception(
                    "server owner: /%s: the configuration could not be read, so the refusal "
                    "is not recorded in the log channel",
                    func.__name__,
                )
                record = False
            await _refuse(
                interaction,
                "⛔ Only this server's owner may factory-reset the bot, whatever roles or "
                "permissions anyone else holds.",
                record=record,
            )
            return

        await func(self, interaction, *args, **kwargs)

    setattr(wrapper, TIER_ATTRIBUTE, SERVER_OWNER)
    setattr(wrapper, CHANNEL_EXEMPT_ATTRIBUTE, True)
    return wrapper
