"""The rules about the words the bot sends that can be read off its source."""
from __future__ import annotations

import ast
import importlib
import pkgutil
import re
from functools import cache

from lint.report import check
from lint.source import all_sources, walk

BULLET = chr(0x2022)


@check("literal-bullets", "COR-CHN-025")
def no_text_in_the_bot_holds_a_literal_bullet() -> list[str]:
    """A list in the bot's messages is a Discord Markdown list: a bullet character typed into a message
    shows as that character, where a dash at the head of a line is rendered as a bullet point. Read from
    the parsed tree, so an escaped bullet is found as a typed one is."""
    return [
        f"{path}:{node.lineno}: open the list with '- '"
        for path, tree in all_sources()
        for node in walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and BULLET in node.value
    ]


# ── A name written before its member's mention is written in code ───────────────────────────────


#: What stands between a name and the id of the member's mention: "** (<@", the bold's end or not.
_BEFORE_A_MENTION = re.compile(r"\*{0,2} \(<@!?")


def _bare_names(tree: ast.AST) -> list[int]:
    """The line of each f-string that writes a value, not passed through `as_written`, straight before a
    member's mention."""
    found = []
    for node in walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        for name, between, member in zip(node.values, node.values[1:], node.values[2:]):
            if (
                isinstance(name, ast.FormattedValue)
                and isinstance(member, ast.FormattedValue)
                and isinstance(between, ast.Constant)
                and _BEFORE_A_MENTION.fullmatch(str(between.value))
                and not (
                    isinstance(name.value, ast.Call)
                    and isinstance(name.value.func, ast.Name)
                    and name.value.func.id == "as_written"
                )
            ):
                found.append(node.lineno)
    return found


@check("member-names-in-code", "ARC-PST-011", "COR-LOG-010")
def no_name_in_the_bot_stands_bare_before_its_mention() -> list[str]:
    """`_liam_ (<@42>)` shows as an italic "liam", and a manager then searches for the wrong name.
    `member_named` forms the pair with the name in code; a pair formed by hand is the way back to the bare
    name."""
    return [
        f"{path}:{line}: name the member with `member_named`"
        for path, tree in all_sources() for line in _bare_names(tree)
    ]


# ── Every command a message names is one the bot has ────────────────────────────────────────────


#: A command as the bot writes it in a message: backticked, slash-led, lowercase words. Trailing words
#: are kept so an argument spelled out in the message can be recognised.
COMMAND_IN_TEXT = re.compile(r"`(/[a-z][a-z0-9-]*(?: [a-z0-9-]+)*)`")

#: Stands in for an f-string's interpolation, so a name cannot be joined across one.
INTERPOLATION = "\x00"


@cache
def _registered_commands() -> tuple[frozenset[str], frozenset[str]]:
    """Every name the bot answers to, and the subset that takes arguments rather than subcommands: read
    off the cog classes, with no bot and no gateway."""
    from discord import app_commands
    from discord.ext import commands as discord_commands

    import leaguebot

    registered: set[str] = set()
    leaves: set[str] = set()

    def walk(command) -> None:
        registered.add(f"/{command.qualified_name}")
        if isinstance(command, app_commands.Group):
            for child in command.commands:
                walk(child)
        else:
            leaves.add(f"/{command.qualified_name}")

    for module_info in pkgutil.walk_packages(leaguebot.__path__, "leaguebot."):
        if ".cogs." not in module_info.name:
            continue
        module = importlib.import_module(module_info.name)
        for candidate in vars(module).values():
            if (
                isinstance(candidate, type)
                and issubclass(candidate, discord_commands.Cog)
                and candidate is not discord_commands.Cog
            ):
                for command in getattr(candidate, "__cog_app_commands__", []) or []:
                    walk(command)
    return frozenset(registered), frozenset(leaves)


def _strings(tree: ast.AST):
    """Every string literal of a module, f-strings reassembled from their literal parts."""
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            yield node.lineno, "".join(
                str(part.value) if isinstance(part, ast.Constant) else INTERPOLATION for part in node.values
            )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.lineno, node.value


def _exists(name: str) -> bool:
    """Whether the bot has this command, allowing a leaf to be named with its arguments."""
    registered, leaves = _registered_commands()
    if name in registered:
        return True
    words = name.split(" ")
    return any(" ".join(words[:index]) in leaves for index in range(1, len(words)))


@check("commands-named-in-messages", "COR-CHN-029")
def every_command_named_in_a_message_exists() -> list[str]:
    """A refusal names what puts it right, and a manager told to run a command the bot does not have finds
    nothing. A name in backticks passes if it is a registered command or group, or if it extends a
    registered **leaf** command with its arguments: `/module enable weather` names the leaf
    `/module enable` and the module it acts on. Extending a *group* is not enough: `/signup cancel-timer`
    would pass, where `/signup` exists and the subcommand never did.

    String literals are read, not the file's text, as a comment may name a command to say it does not
    exist. Docstrings are string literals and are read. A command name split across an f-string's
    interpolation is not seen: keep a name whole within one literal and it is checked."""
    named = {
        (path, line, name)
        for path, tree in all_sources()
        for line, text in _strings(tree)
        for name in COMMAND_IN_TEXT.findall(text)
    }
    if not named or not _registered_commands()[1]:
        return ["no command was found, in the messages or in the cogs: the check has stopped seeing them"]
    return [
        f"{path}:{line} names `{name}`, which is no command of the bot's"
        for path, line, name in sorted(named) if not _exists(name)
    ]
