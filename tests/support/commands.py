"""Every command the bot declares, read off the cog classes with no bot and no gateway."""
from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Iterable, Iterator

from discord import app_commands
from discord.ext import commands as discord_commands


def _walk(objects: Iterable) -> Iterator[app_commands.Command]:
    for obj in objects:
        if isinstance(obj, app_commands.Group):
            yield from _walk(obj.commands)
        else:
            yield obj


def every_command() -> dict[str, list[app_commands.Command]]:
    """Every app command the bot declares, by its full name, off the cog classes.

    A name may carry more than one command: the member `/driver` and `/signup` groups and their
    test-mode variants share their names. A cog imported into a second module is met twice and
    kept once.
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
