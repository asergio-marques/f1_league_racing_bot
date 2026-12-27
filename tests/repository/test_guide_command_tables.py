"""Each how-to guide ends with a table of its commands, and the table is the bot's own.

Issue #1098. The README held the only full list of commands, written by hand beside code that moved
on without it. The lists now stand in the guides, one command in one guide, and this holds each row
to what the bot declares: that the command exists, what options it takes and which are optional, and
who may run it.

What a command does is prose, and is not checked.
"""
from __future__ import annotations

import re

import pytest
from discord import app_commands

from leaguebot.core.utils.channel_guard import (
    CHANNEL_EXEMPT_ATTRIBUTE,
    LEAGUE_ADMIN,
    LEAGUE_MANAGER,
    SERVER_OWNER,
    TIER_ATTRIBUTE,
)
from tests.support.commands import every_command
from tests.support.current_documents import ROOT

COMMANDS = every_command()

HEADER = "| Command | Options | Who | What it does |"

#: Which command groups each guide lists.
GROUPS: dict[str, frozenset[str]] = {
    "configuring-the-core-bot.md": frozenset(
        {"bot", "division", "driver", "module", "round", "season", "team", "track"}
    ),
    "configuring-the-image-module.md": frozenset({"images"}),
    "configuring-the-results-module.md": frozenset({"results"}),
    "configuring-the-attendance-module.md": frozenset({"attendance"}),
    "configuring-the-signup-module.md": frozenset({"signup"}),
    "configuring-the-weather-module.md": frozenset({"weather"}),
    "test-mode.md": frozenset({"test-mode"}),
}

#: Commands only test mode offers, though they sit in a module's group. The test mode guide lists
#: them, so their group's guide does not.
TEST_MODE = frozenset({"signup start"})

#: What the "Who" column says, by the tier of the command's guard and whether it runs anywhere.
WHO = {
    (LEAGUE_MANAGER, False): "League manager",
    (LEAGUE_ADMIN, False): "League admin",
    (LEAGUE_ADMIN, True): "League admin or server administrator, in any channel",
    (SERVER_OWNER, True): "Server owner, in any channel",
}


def _owned(guide: str) -> set[str]:
    owned = {name for name in COMMANDS if name.split(" ")[0] in GROUPS[guide]}
    return owned | TEST_MODE if guide == "test-mode.md" else owned - TEST_MODE


def _member_form(name: str) -> app_commands.Command:
    """The command a league sees: `/driver` and `/signup` each have a test-mode form beside it, in a
    cog named for it, and only what test mode alone offers has no other."""
    return min(COMMANDS[name], key=lambda command: "_test_" in command.callback.__module__)


def _rows(guide: str) -> dict[str, tuple[str, str]]:
    """The options and the "Who" of each command in the guide's last section, by its name."""
    text = (ROOT / "docs" / "how-to" / guide).read_text(encoding="utf-8")
    title, _, section = text.rpartition("\n## ")[2].partition("\n")
    assert title == "Commands", f"{guide} ends with '{title}' rather than its commands"
    lines = [line.strip() for line in section.splitlines()]
    assert lines.count(HEADER) == 1, f"{guide}'s commands are not in one table headed {HEADER}"

    rows: dict[str, tuple[str, str]] = {}
    for line in lines:
        if line in (HEADER, "|---|---|---|---|") or not line.startswith("|"):
            continue
        row = re.match(r"\| `/([a-z0-9 -]+)` \| (.+?) \| (.+?) \| .+ \|$", line)
        assert row is not None, f"{guide} has a row that cannot be read: {line}"
        name, options, who = row.groups()
        assert name not in rows, f"{guide} lists /{name} twice"
        rows[name] = (options, who)
    return rows


def _options(command: app_commands.Command) -> str:
    """A command's options as a row gives them, in the order Discord offers them."""
    named = [
        f"`{option.display_name}`" + ("" if option.required else " (optional)")
        for option in command.parameters
    ]
    return ", ".join(named) or "—"


@pytest.mark.parametrize("guide", sorted(GROUPS))
def test_a_guide_lists_each_of_its_commands_as_the_bot_declares_it(guide: str):
    """One row a command, with its options and who may run it, none missing and none the bot
    does not have."""
    expected = {}
    for name in _owned(guide):
        command = _member_form(name)
        guard = (
            getattr(command.callback, TIER_ATTRIBUTE),
            getattr(command.callback, CHANNEL_EXEMPT_ATTRIBUTE),
        )
        expected[name] = (_options(command), WHO[guard])

    assert expected, f"{guide} owns no command"
    assert _rows(guide) == expected


def test_every_command_is_listed_in_one_guide():
    """A command added in a new group, or taken from a guide's, is still listed once."""
    listed = [name for guide in GROUPS for name in _rows(guide)]

    assert sorted(listed) == sorted(COMMANDS)
