"""A mystery round is a "Mystery Grand Prix" on every graphic that names it (2026-09-01), and
the phrase, with the datum "Mystery" beside it, has one home (#710).

The abbreviation "Mystery GP" was withdrawn: no other grand prix is abbreviated anywhere in
the module, and the check-in call sets the name beside the circuit name in full.

Both are spelled once, in `image_constants` (`MYSTERY_GRAND_PRIX`, `MYSTERY_DATUM`), among
image's models, and every graphic takes them from there: the check-in call, the calendar and
the verdict card by name, the results, standings and verdict banner pictures through their
models. The check-in call and the calendar are pinned to the one constant here.
"""
from __future__ import annotations

import pytest

from leaguebot.image.models.image_constants import MYSTERY_GRAND_PRIX


def test_the_check_in_call_names_the_grand_prix_in_full():
    from leaguebot.image.services.aspects import image_rsvp_service

    assert image_rsvp_service.MYSTERY_RACE_NAME is MYSTERY_GRAND_PRIX
    assert MYSTERY_GRAND_PRIX == "Mystery Grand Prix"


def test_the_calendar_names_the_grand_prix_in_full():
    from leaguebot.image.services.aspects import image_calendar_service

    assert image_calendar_service.MYSTERY_RACE_NAME is MYSTERY_GRAND_PRIX
