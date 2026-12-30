"""The bot's slash commands as Discord takes them: a sync replaces every command shown in one place.

Discord refuses a whole sync for one command that breaks a limit, and says where the breach is. So does
this, in the same form, which discord.py reads to name the command. What each breach is called is Discord's
where it documents it, and otherwise this server's own wording.
"""
from __future__ import annotations

import unicodedata
from typing import Any

SUB_COMMAND, GROUP, STRING, INTEGER, NUMBER, CHANNEL = 1, 2, 3, 4, 10, 7

#: Every kind of option but a subcommand and a group: text, whole number, yes or no, member, channel, role,
#: anything mentionable, number and file.
VALUES = {3, 4, 5, 6, 7, 8, 9, 10, 11}

COMMAND_FIELDS = {
    "type", "name", "description", "options", "default_member_permissions", "dm_permission", "contexts",
    "integration_types", "nsfw",
}
_NAMED = {"type", "name", "description"}
#: The fields each kind of option may have. One of another kind on it is a thing this server does not know.
OPTION_FIELDS: dict[int, set[str]] = {
    SUB_COMMAND: _NAMED | {"options"},
    GROUP: _NAMED | {"options"},
    **{kind: _NAMED | {"required"} for kind in VALUES},
    STRING: _NAMED | {"required", "choices", "autocomplete"},
    INTEGER: _NAMED | {"required", "choices", "autocomplete", "min_value", "max_value"},
    NUMBER: _NAMED | {"required", "choices", "autocomplete", "min_value", "max_value"},
    CHANNEL: _NAMED | {"required", "channel_types"},
}

MOST_COMMANDS = MOST_NAME = 100
MOST_OPTIONS = MOST_CHOICES = 25
#: The most characters one command may hold, its names, descriptions and choices together.
MOST_CHARACTERS = 8000


def unknown_in(commands: Any) -> list[str]:
    """What *commands*, the body of a sync, holds that this server has no answer for."""
    if not isinstance(commands, list):
        return ["a body that is not a list of commands"]
    found: list[str] = []

    def look(options: list[dict[str, Any]], where: str) -> None:
        for option in options:
            here = f"{where} {option.get('name')}"
            known = OPTION_FIELDS.get(option.get("type", 0))
            if known is None:
                found.append(f"an option of the kind {option.get('type')} on {here}")
                continue
            found.extend(f"`{name}` on {here}" for name in sorted(set(option) - known))
            for choice in option.get("choices") or []:
                found.extend(f"`{name}` on a choice of {here}" for name in sorted(set(choice) - {"name", "value"}))
            look(option.get("options") or [], here)

    for command in commands:
        here = f"/{command.get('name')}"
        if command.get("type", 1) != 1:
            found.append(f"a command of the kind {command.get('type')}, {here}")
        found.extend(f"`{name}` on {here}" for name in sorted(set(command) - COMMAND_FIELDS))
        look(command.get("options") or [], here)
    return found


def errors_in(commands: list[dict[str, Any]]) -> dict[str, Any]:
    """What Discord would refuse *commands* for, in the form it says so, or nothing."""
    errors: dict[str, Any] = {}

    def wrong(where: tuple[str | int, ...], code: str, message: str) -> None:
        at = errors
        for step in where:
            at = at.setdefault(str(step), {})
        at.setdefault("_errors", []).append({"code": code, "message": message})

    def length(where: tuple[str | int, ...], text: Any, most: int) -> int:
        if not isinstance(text, str) or not 1 <= len(text) <= most:
            wrong(where, "BASE_TYPE_BAD_LENGTH", f"Must be between 1 and {most} in length.")
        return len(text) if isinstance(text, str) else 0

    def named(where: tuple[str | int, ...], thing: dict[str, Any], taken: set[str]) -> int:
        """Check the name and description of *thing*, and give the characters they take."""
        name = thing.get("name")
        if not isinstance(name, str) or not _good_name(name):
            wrong((*where, "name"), "APPLICATION_COMMAND_INVALID_NAME", "Command name is invalid")
        elif name in taken:
            wrong((*where, "name"), "APPLICATION_COMMAND_OPTIONS_NAME_ALREADY_EXISTS",
                  "Option name already exists")
        else:
            taken.add(name)
        return len(name or "") + length((*where, "description"), thing.get("description"), 100)

    def choices(where: tuple[str | int, ...], option: dict[str, Any]) -> int:
        given = option.get("choices") or []
        if given and option.get("autocomplete"):
            wrong((*where, "autocomplete"), "APPLICATION_COMMAND_OPTIONS_CHOICES_AUTOCOMPLETE",
                  "An option with choices cannot be completed as it is typed")
        if len(given) > MOST_CHOICES:
            wrong((*where, "choices"), "BASE_TYPE_BAD_LENGTH", f"Must be {MOST_CHOICES} or fewer in length.")
        characters = 0
        names: set[Any] = set()
        for index, choice in enumerate(given):
            if choice.get("name") in names:
                wrong((*where, "choices", index, "name"), "APPLICATION_COMMAND_OPTIONS_CHOICE_NAME_ALREADY_EXISTS",
                      "Option choice name already exists")
            names.add(choice.get("name"))
            characters += length((*where, "choices", index, "name"), choice.get("name"), MOST_NAME)
            if option["type"] == STRING:
                characters += length((*where, "choices", index, "value"), choice.get("value"), MOST_NAME)
            elif type(choice.get("value")) not in ((int,) if option["type"] == INTEGER else (int, float)):
                wrong((*where, "choices", index, "value"), "NUMBER_TYPE_COERCE", "Value is not of the option's type")
        return characters

    def options(where: tuple[str | int, ...], given: list[dict[str, Any]], within: int | None) -> int:
        """Check the options *given* to a command (*within* None), a group or a subcommand."""
        if len(given) > MOST_OPTIONS:
            wrong((*where, "options"), "BASE_TYPE_BAD_LENGTH", f"Must be {MOST_OPTIONS} or fewer in length.")
        allowed = {None: VALUES | {SUB_COMMAND, GROUP}, GROUP: {SUB_COMMAND}, SUB_COMMAND: VALUES}[within]
        kinds = {option["type"] for option in given}
        taken: set[str] = set()
        characters, optional_seen = 0, False
        for index, option in enumerate(given):
            here = (*where, "options", index)
            kind = option["type"]
            if kind not in allowed or (kind in VALUES and kinds & {SUB_COMMAND, GROUP}):
                wrong((*here, "type"), "APPLICATION_COMMAND_OPTIONS_TYPE_INVALID",
                      "Sub-command and value options cannot be mixed, nor nested here")
            characters += named(here, option, taken)
            if kind in VALUES:
                if option.get("required") and optional_seen:
                    wrong(here, "APPLICATION_COMMAND_OPTIONS_REQUIRED_INVALID",
                          "Required options must be placed before non-required options")
                optional_seen = optional_seen or not option.get("required")
                characters += choices(here, option)
            else:
                characters += options(here, option.get("options") or [], kind)
        return characters

    if len(commands) > MOST_COMMANDS:
        wrong((), "BASE_TYPE_BAD_LENGTH", f"Must be {MOST_COMMANDS} or fewer in length.")
    taken: set[str] = set()
    for index, command in enumerate(commands):
        characters = named((index,), command, taken) + options((index,), command.get("options") or [], None)
        if characters > MOST_CHARACTERS:
            wrong((index,), "APPLICATION_COMMAND_TOO_LARGE", f"Command exceeds maximum size ({MOST_CHARACTERS})")
    return errors


def _good_name(name: str) -> bool:
    """Whether Discord takes *name*: up to 32 letters, digits, hyphens, underscores or apostrophes, and no
    capital."""
    return 1 <= len(name) <= 32 and name == name.lower() and all(
        letter in "-_'" or unicodedata.category(letter)[0] in "LN" for letter in name
    )
