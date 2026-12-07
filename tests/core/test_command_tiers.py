"""Every command of the bot sits in one tier, and this is the register of which.

Issue #116 found 147 of the bot's commands at the wrong level of authority, and nothing in
the suite noticed because a command's permission was only ever asserted one command at a
time, in the test file for its own cog, when somebody remembered. This asserts all of them
at once.

**Why the league admin commands are named and the league managers are not.** The core
specification says "Where this specification does not state a tier, the command is a league
manager's", and this table is shaped the same way. A new command therefore passes by being a
league manager's, which is the right default, and fails the moment it claims the higher tier
without that being written down here.

A command carrying no tier guard at all fails too — `TIER_ATTRIBUTE` is absent — so nothing
can ship unguarded either.

**The whole set is read off the classes, with no bot and no gateway.** `__cog_app_commands__`
is built by `CogMeta` when the class body is read, so importing the cogs is enough; a test
that needed a live Discord connection would belong to full system testing and not here.
"""
from __future__ import annotations

import importlib
import pkgutil

import pytest
from discord import app_commands
from discord.ext import commands as discord_commands

from leaguebot.core.utils.channel_guard import (
    CHANNEL_EXEMPT_ATTRIBUTE,
    LEAGUE_ADMIN,
    LEAGUE_MANAGER,
    SERVER_OWNER,
    TIER_ATTRIBUTE,
)

#: A league admin's command, given in the interaction channel.
ADMIN = "league admin"

#: A league admin's command, exempt from the interaction channel because it is one of the
#: five that set the bot up — and reachable by Discord's Administrator permission as well as
#: by the role, for the same reason.
SETUP = "league admin, any channel"

#: Every command that is **not** a league manager's, and why. Anything absent is a league
#: manager's, which is the default the core specification states.
LEAGUE_ADMIN_COMMANDS: dict[str, str] = {
    # The bot upon the server. These five repair the settings every other guard reads.
    "bot init": SETUP,
    "bot admin-role": SETUP,
    "bot interaction-role": SETUP,
    "bot interaction-channel": SETUP,
    "bot log-channel": SETUP,
    # Freeing the server, and clearing everything of the league's tied to it (#247).
    "bot pack": ADMIN,
    # Arming and disarming a module server-wide.
    "module enable": ADMIN,
    "module disable": ADMIN,
    # Destroying what a league is built from, where nothing puts it back.
    "season cancel": ADMIN,
    "season complete": ADMIN,
    # Deletes a season whose placements were never confirmed, its signups included (#220).
    "season abort": ADMIN,
    # Arms every round of the season again at once, a whole season's timers in one request
    # (#718); one round or one division is a league manager's, through `/round rearm`.
    "season rearm": ADMIN,
    "division cancel": ADMIN,
    "division delete": ADMIN,
    "round cancel": ADMIN,
    "round delete": ADMIN,
    "team remove": ADMIN,
    "driver sack": ADMIN,
    # The same rule, on three commands the issue itself had at the lower tier.
    # `/results rounds amend` overwrites a FINAL round's classification in place — it does
    # not supersede, whatever the comment in `amend_session_results` used to claim.
    "results rounds amend": ADMIN,
    # Approval overwrites the season's points entire; the rest of `/results amend` writes
    # only the modification store, which `revert` discards.
    "results amend review": ADMIN,
    # Deletes a points configuration outright, attached to the standing season or not.
    "results config remove": ADMIN,
    # The whole of test mode.
    "test-mode toggle": ADMIN,
    "test-mode advance": ADMIN,
    "test-mode review": ADMIN,
    "test-mode nationality": ADMIN,
    "test-mode set-former-driver": ADMIN,
    "test-mode roster add": ADMIN,
    "test-mode roster add-bulk": ADMIN,
    "test-mode roster clear": ADMIN,
    "test-mode roster list": ADMIN,
    "test-mode roster remove": ADMIN,
    # Signs fake drivers up and approves them in bulk, while signups are open (#600).
    "test-mode roster sign-up-bulk": ADMIN,
    "test-mode backup save": ADMIN,
    "test-mode backup lock": ADMIN,
    "test-mode backup restore": ADMIN,
    "test-mode backup status": ADMIN,
    # Clears the bot's stale posts from earlier test runs (#753).
    "test-mode purge": ADMIN,
    # A module's test tool sits under the module's own group, and is test mode's all the same.
    "attendance test rsvp": ADMIN,
    # Starts a fake driver's signup in its stead, in the test-mode `/signup` alone (#600, D16).
    "signup start": ADMIN,
}


#: The commands only the Discord server's owner may run, from any channel. The one exception to
#: every tier being a role the league configures (issue #247).
SERVER_OWNER_COMMANDS: frozenset[str] = frozenset({"bot factory-reset"})


def _walk(objects):
    for obj in objects:
        if isinstance(obj, app_commands.Group):
            yield from _walk(obj.commands)
        else:
            yield obj


def _every_command() -> dict[str, list[app_commands.Command]]:
    """Every app command the bot declares, by its full name, off the cog classes.

    A name may carry more than one command: the member `/driver` and `/signup` groups and their
    test-mode variants share their names, and each is held to the register. A cog imported into a second
    module is met twice and kept once.
    """
    import leaguebot

    found: dict[str, list[app_commands.Command]] = {}
    for module_info in pkgutil.walk_packages(leaguebot.__path__, "leaguebot."):
        if ".cogs." not in module_info.name:
            continue
        module = importlib.import_module(module_info.name)
        for attribute in dir(module):
            candidate = getattr(module, attribute)
            if (
                isinstance(candidate, type)
                and issubclass(candidate, discord_commands.Cog)
                and candidate is not discord_commands.Cog
            ):
                for command in _walk(getattr(candidate, "__cog_app_commands__", []) or []):
                    same_name = found.setdefault(command.qualified_name, [])
                    if not any(command is seen for seen in same_name):
                        same_name.append(command)
    return found


COMMANDS = _every_command()


def test_the_cogs_declare_commands_at_all():
    """A guard on the guard: an import that quietly found nothing would pass everything."""
    assert len(COMMANDS) > 100


#: `/clean-bot` is retired (#753) and gone from the register; it fails here until it is gone
#: from the code as well.
CLEAN_BOT_NOT_RETIRED = "#753: /clean-bot is not retired yet"

#: `/test-mode purge` is in the register (#753); the register names a command the bot does not
#: have until it is built.
PURGE_NOT_BUILT = "#753: there is no /test-mode purge yet"


def _case(name: str):
    if name == "clean-bot":
        return pytest.param(name, marks=pytest.mark.xfail(strict=True, reason=CLEAN_BOT_NOT_RETIRED))
    return name


@pytest.mark.parametrize("name", [_case(name) for name in sorted(COMMANDS)])
def test_every_command_sits_at_the_tier_the_register_gives_it(name):
    """Every command of the name, the member `/driver` and `/signup` and their test-mode variants
    alike."""
    expected = LEAGUE_ADMIN_COMMANDS.get(name)
    for command in COMMANDS[name]:
        callback = command.callback
        tier = getattr(callback, TIER_ATTRIBUTE, None)
        exempt = getattr(callback, CHANNEL_EXEMPT_ATTRIBUTE, None)

        if name in SERVER_OWNER_COMMANDS:
            assert tier == SERVER_OWNER, f"/{name} should be the server owner's alone"
            assert exempt is True, f"/{name} should run from any channel"
        elif expected is None:
            assert tier == LEAGUE_MANAGER, (
                f"/{name} is a league admin's in the code and a league manager's here. Either "
                f"the guard is wrong, or the register needs the command adding to it — the "
                f"second is a decision about who may run it, not a test to update."
            )
            assert exempt is False, f"/{name} is exempt from the interaction channel"
        else:
            assert tier == LEAGUE_ADMIN, f"/{name} should be a league admin's"
            assert exempt is (expected is SETUP), (
                f"/{name} is {'not ' if expected is SETUP else ''}exempt from the interaction "
                f"channel and should be the other way about"
            )


@pytest.mark.xfail(strict=True, reason=PURGE_NOT_BUILT)
def test_the_register_names_no_command_that_does_not_exist():
    """A renamed or withdrawn command leaves its entry behind, and the entry says nothing."""
    missing = sorted((set(LEAGUE_ADMIN_COMMANDS) | SERVER_OWNER_COMMANDS) - set(COMMANDS))
    assert missing == [], f"the register names commands the bot does not have: {missing}"


def test_only_the_setup_commands_and_the_factory_reset_run_outside_the_interaction_channel():
    """Every other command of either tier is given in the interaction channel."""
    exempt = sorted(
        name
        for name, commands in COMMANDS.items()
        for command in commands
        if getattr(command.callback, CHANNEL_EXEMPT_ATTRIBUTE, False)
    )
    assert exempt == [
        "bot admin-role",
        "bot factory-reset",
        "bot init",
        "bot interaction-channel",
        "bot interaction-role",
        "bot log-channel",
    ]


@pytest.mark.xfail(strict=True, reason="#753: /clean-bot is not retired yet, nor /test-mode purge built")
def test_the_tiers_divide_as_the_register_says():
    """The headline split, so a wholesale drift shows up as one failure rather than many.

    The totals are not asserted: a new command is expected to arrive as a league manager's
    and should not have to edit this file to do it. What is asserted is that the two tiers
    account for every command between them, and that the higher one holds exactly what the
    register above names.
    """
    admin = {
        name
        for name, commands in COMMANDS.items()
        for command in commands
        if getattr(command.callback, TIER_ATTRIBUTE, None) == LEAGUE_ADMIN
    }
    manager = {
        name
        for name, commands in COMMANDS.items()
        for command in commands
        if getattr(command.callback, TIER_ATTRIBUTE, None) == LEAGUE_MANAGER
    }

    owner = {
        name
        for name, commands in COMMANDS.items()
        for command in commands
        if getattr(command.callback, TIER_ATTRIBUTE, None) == SERVER_OWNER
    }

    assert admin == set(LEAGUE_ADMIN_COMMANDS)
    assert owner == SERVER_OWNER_COMMANDS
    assert admin | manager | owner == set(COMMANDS)
    assert admin & manager == set()
