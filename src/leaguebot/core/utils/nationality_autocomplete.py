"""The nationalities a manager could mean, offered as they type a driver's nationality.

The list is the canonical adjectives of `nationality_data.NATIONALITY_LOOKUP`, the ones the
bot stores, so every value offered is one `parse_nationality` reads as itself. It reads no
database and needs no bot.
"""

from __future__ import annotations

from discord import app_commands

from leaguebot.core.utils.nationality_data import NATIONALITY_LOOKUP

#: The most choices Discord shows for one autocomplete.
_MAX_CHOICES = 25


def nationality_choices(current: str | None) -> list[app_commands.Choice[str]]:
    """The canonical nationalities *current* could be the start of, as autocomplete choices.

    A nationality is offered by its adjective, which is both the label and the value, and is
    matched wherever the typed text (casefolded) appears in the adjective or in any key that
    maps to it, so "united king" finds British through the country. They come in alphabetical
    order, at most 25.
    """
    typed = (current or "").strip().casefold()
    matching: dict[str, set[str]] = {}
    for key, adjective in NATIONALITY_LOOKUP.items():
        matching.setdefault(adjective, {adjective.casefold()}).add(key.casefold())
    choices: list[app_commands.Choice[str]] = []
    for adjective in sorted(matching):
        if typed and not any(typed in key for key in matching[adjective]):
            continue
        choices.append(app_commands.Choice(name=adjective, value=adjective))
        if len(choices) == _MAX_CHOICES:
            break
    return choices
