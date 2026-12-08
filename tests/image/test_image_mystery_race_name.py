"""A mystery round is a "Mystery Grand Prix" on every graphic that names it (2026-09-01), and
the phrase, with the datum "Mystery" beside it, has one home (#710).

The abbreviation "Mystery GP" was withdrawn: no other grand prix is abbreviated anywhere in
the module, and the check-in call sets the name beside the circuit name in full.

Both are spelled once, in `image_constants` (`MYSTERY_GRAND_PRIX`, `MYSTERY_DATUM`), among
image's models, and every graphic takes them from there: the check-in call, the calendar and
the verdict card by name, the results, standings and verdict banner pictures through their
models. Each further spelling is a further chance to drift, so this pins every home to the one
constant and holds the source of every service free of the literals.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

import leaguebot.image.services
import leaguebot.results.services
from leaguebot.image.models.image_constants import MYSTERY_DATUM, MYSTERY_GRAND_PRIX

_ONE_HOME = "#710: the mystery literals are still spelled outside image_constants"


@pytest.mark.xfail(strict=True, reason=_ONE_HOME)
def test_the_check_in_call_names_the_grand_prix_in_full():
    from leaguebot.image.services.aspects import image_rsvp_service

    assert image_rsvp_service.MYSTERY_RACE_NAME is MYSTERY_GRAND_PRIX
    assert MYSTERY_GRAND_PRIX == "Mystery Grand Prix"


@pytest.mark.xfail(strict=True, reason=_ONE_HOME)
def test_the_calendar_names_the_grand_prix_in_full():
    from leaguebot.image.services.aspects import image_calendar_service

    assert image_calendar_service.MYSTERY_RACE_NAME is MYSTERY_GRAND_PRIX


@pytest.mark.xfail(strict=True, reason=_ONE_HOME)
def test_the_verdict_names_the_grand_prix_in_full():
    """The verdict card names it where it reads the round's format, so it is read out of the
    source."""
    from leaguebot.image.services.aspects import image_verdict_post

    assert "MYSTERY_GRAND_PRIX" in inspect.getsource(image_verdict_post)


def _mystery_spellings(path: Path) -> list[str]:
    """Each place *path* spells the grand prix or binds a name to the datum, as
    ``<file>:<line>``."""
    source = path.read_text(encoding="utf-8")
    found = [f"{path.name}: Mystery GP"] if "Mystery GP" in source else []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and node.value == MYSTERY_GRAND_PRIX:
            found.append(f"{path.name}:{node.lineno}")
        if (
            isinstance(node, (ast.Assign, ast.AnnAssign))
            and isinstance(node.value, ast.Constant)
            and node.value.value == MYSTERY_DATUM
        ):
            found.append(f"{path.name}:{node.lineno}")
    return found


@pytest.mark.xfail(strict=True, reason=_ONE_HOME)
def test_no_service_spells_a_mystery_round_s_names():
    """No service of the image or results module spells "Mystery Grand Prix" or binds a name to
    "Mystery": each takes `image_constants`' own, or leaves the drawing to its model. Nor does
    any still abbreviate it."""
    found = [
        spelling
        for package in (leaguebot.image.services, leaguebot.results.services)
        for root in package.__path__
        for path in sorted(Path(root).rglob("*.py"))
        for spelling in _mystery_spellings(path)
    ]
    assert found == []
