"""The `/images test` kind classification.

`PREVIEW_KINDS` is the one table three separate rules are read from — which parameters a
command requires, whether its division must hold a team, and what format its round must
carry. A wrong entry is not a visible bug: it is a preview quietly refusing where it should
draw, or drawing where it should refuse. These tests pin every column.
"""
from __future__ import annotations

from leaguebot.image.models.image_constants import (
    PREVIEW_KINDS,
    ROSTER_DRAWING_KINDS,
)

#: The twelve, written out rather than derived, so that adding a kind to the constant
#: without deciding its three columns fails here.
EXPECTED_KINDS = {
    "calendar",
    "lineup",
    "results",
    "standings",
    "attendance",
    "verdict",
    "verdict-banner",
    "rsvp",
    "weather-p1",
    "weather-p2",
    "weather-p3",
    "weather-mystery",
}


def test_all_twelve_kinds_are_classified():
    assert set(PREVIEW_KINDS) == EXPECTED_KINDS


def test_every_kind_declares_every_column():
    for kind, spec in PREVIEW_KINDS.items():
        assert set(spec) == {"needs_round", "draws_roster", "format_demanded"}, kind
        assert isinstance(spec["needs_round"], bool), kind
        assert isinstance(spec["draws_roster"], bool), kind
        assert spec["format_demanded"] in (None, True, False), kind


def test_only_calendar_and_lineup_take_no_round():
    takes_no_round = {k for k, s in PREVIEW_KINDS.items() if not s["needs_round"]}
    assert takes_no_round == {"calendar", "lineup"}


def test_exactly_five_kinds_draw_a_roster():
    """The split the refusal for a division with no team turns on [IMG-PRE-024].

    `rsvp` draws no roster and `verdict` does, which is the pair easiest to get wrong.
    """
    assert ROSTER_DRAWING_KINDS == {
        "lineup",
        "results",
        "standings",
        "attendance",
        "verdict",
    }
    assert "rsvp" not in ROSTER_DRAWING_KINDS


def test_the_seven_roster_free_kinds_are_the_ones_drawn_for_a_division_with_no_team():
    """`verdict-banner` is roster-free where `verdict` is not.

    They draw the same round, but the banner names nobody — no driver, no team and no
    badge — so it draws for a division that holds no team [IMG-PRE-024].
    """
    roster_free = set(PREVIEW_KINDS) - ROSTER_DRAWING_KINDS
    assert roster_free == {
        "calendar",
        "rsvp",
        "verdict-banner",
        "weather-p1",
        "weather-p2",
        "weather-p3",
        "weather-mystery",
    }


def test_only_the_weather_kinds_demand_a_format():
    demanded = {k: s["format_demanded"] for k, s in PREVIEW_KINDS.items()}
    assert demanded["weather-p1"] is False
    assert demanded["weather-p2"] is False
    assert demanded["weather-p3"] is False
    assert demanded["weather-mystery"] is True
    for kind in EXPECTED_KINDS - {
        "weather-p1",
        "weather-p2",
        "weather-p3",
        "weather-mystery",
    }:
        assert demanded[kind] is None, kind


def test_roster_drawing_kinds_is_derived_from_the_table():
    """Not written out twice. The two cannot drift because one is built from the other."""
    assert ROSTER_DRAWING_KINDS == frozenset(
        k for k, s in PREVIEW_KINDS.items() if s["draws_roster"]
    )
