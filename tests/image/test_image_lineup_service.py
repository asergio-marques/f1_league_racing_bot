"""Unit tests for lineup resolution.

Covers:
  1. The five-link driver-name chain, in order, and its refusal to emit a mention.
  2. Seats drawn in ascending seat number, not joining order.
  3. An unoccupied seat resolved as unoccupied rather than omitted.
  4. Two teams normalising to one key — both drawn, each in its own block.
  5. The reserve block present only where the division fields a reserve driver.
  6. The nationality suppression flag.
"""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from leaguebot.image.models.driver_flag import FLAG_MISSING, NO_FLAG, DriverFlag
from leaguebot.image.services.aspects.driver_flags import flag_of
from leaguebot.image.services.aspects.image_lineup_service import (
    LineupDataError,
    resolve_driver_name,
    resolve_drawing,
)


def _seat(number: int, uid: str | None = None, **extra):
    if uid is None:
        return NS(seat_number=number, discord_user_id=None)
    values = dict(
        discord_user_id=uid,
        server_display_name=None,
        discord_username=None,
        test_display_name=None,
        flag=flag_of("British", accepted=True),
    )
    values.update(extra)
    return NS(seat_number=number, **values)


def _team(name: str, seats, is_reserve: bool = False):
    return NS(name=name, is_reserve=is_reserve, seats=seats)


def _draw(teams, **kwargs):
    return resolve_drawing(division_name="Elite", teams=teams, **kwargs)


# ── The driver-name chain ─────────────────────────────────────────────────


def test_the_server_display_name_wins():
    assert (
        resolve_driver_name(
            discord_user_id="7",
            display_name="Nick",
            signup_display_name="Signup",
            signup_username="user",
            test_display_name="Test",
        )
        == "Nick"
    )


def test_the_chain_falls_through_in_order():
    assert (
        resolve_driver_name(
            discord_user_id="7", signup_display_name="Signup", signup_username="user"
        )
        == "Signup"
    )
    assert resolve_driver_name(discord_user_id="7", signup_username="user") == "user"
    assert resolve_driver_name(discord_user_id="7", test_display_name="Test") == "Test"
    # A test driver is drawn by its test display name, not skipped: with no
    # Discord account and no signup record, the chain reaches the fourth link.
    assert (
        resolve_driver_name(discord_user_id="900001", test_display_name="Test Driver 1")
        == "Test Driver 1"
    )


def test_the_chain_ends_at_the_user_id_and_never_at_nothing():
    """An image cannot carry a mention, so every driver is named — always."""
    assert resolve_driver_name(discord_user_id="7") == "7"


def test_a_blank_link_is_skipped():
    assert resolve_driver_name(discord_user_id="7", display_name="   ") == "7"


# ── Seats ─────────────────────────────────────────────────────────────────


def test_seats_are_drawn_in_ascending_seat_number():
    """A reserve seat vacated and reused draws in its seat's place, not last."""
    team = _team("India", [_seat(3, "c"), _seat(1, "a"), _seat(2, "b")])
    seats = _draw([team]).teams[0].seats
    assert [s.seat_number for s in seats] == [1, 2, 3]


def test_an_unoccupied_seat_is_resolved_not_omitted():
    team = _team("India", [_seat(1, "a"), _seat(2)])
    seats = _draw([team]).teams[0].seats
    assert len(seats) == 2
    assert seats[1].occupied is False
    assert seats[1].driver_name == ""
    assert seats[1].flag == NO_FLAG
    assert seats[1].portrait_datum is None


def test_a_team_that_seats_nobody_is_kept_with_every_seat_unoccupied():
    drawing = _draw([_team("Foxtrot", [_seat(1), _seat(2)])])
    assert len(drawing.teams) == 1
    assert drawing.teams[0].occupied_count == 0


def test_the_portrait_is_keyed_on_the_user_id_not_the_name():
    seat = _draw([_team("India", [_seat(1, "424242", server_display_name="Marco")])]).teams[0].seats[0]
    assert seat.portrait_datum == "424242"


# ── Ordinals ──────────────────────────────────────────────────────────────


def test_a_team_takes_the_ordinal_of_its_position():
    """The block a team fills is where it stands in the division's list."""
    drawing = _draw(
        [
            _team("India", [_seat(1, "a")]),
            _team("Foxtrot", [_seat(1, "b")]),
            _team("Delta", [_seat(1, "c")]),
        ]
    )
    assert [t.ordinal for t in drawing.teams] == [1, 2, 3]
    assert [t.display_name for t in drawing.teams] == ["India", "Foxtrot", "Delta"]


def test_the_name_is_carried_for_the_badge_and_not_for_a_field():
    """The name reaches the module as a filename and in no other way."""
    drawing = _draw([_team("Echo Racing (B)", [_seat(1, "a")])])
    assert drawing.teams[0].image_datum == "Echo Racing (B)"
    assert drawing.teams[0].ordinal == 1


def test_two_teams_normalising_alike_are_no_longer_fatal():
    """They draw the same badge, each in its own block. The clash is refused where a team's
    shorthand is set [COR-TEA-021].

    It was fatal while the normalised name *was* the template field and the two would
    have collided on it. A render is not the moment to discover a naming problem, and
    refusing the graphic would punish the wrong occasion.
    """
    drawing = _draw(
        [_team("Golf GP", [_seat(1, "a")]), _team("Golf  GP!", [_seat(1, "b")])]
    )
    assert [t.ordinal for t in drawing.teams] == [1, 2]


@pytest.mark.parametrize("name", ["Reserve!", "!!!"], ids=["reserved-word", "nothing"])
def test_a_team_normalising_to_the_reserved_word_or_nothing_is_no_longer_fatal(name):
    drawing = _draw([_team(name, [_seat(1, "a")])])
    assert drawing.teams[0].ordinal == 1


# ── The reserve block ─────────────────────────────────────────────────────


def test_a_division_with_reserve_drivers_carries_the_block():
    drawing = _draw(
        [_team("India", [_seat(1, "a")]), _team("Reserve", [_seat(1, "r")], True)]
    )
    assert drawing.reserve is not None
    assert drawing.reserve.is_reserve is True


def test_a_division_with_no_reserve_driver_carries_no_block():
    """This is what removes `reserve_group` in its entirety [IMG-LIN-017]."""
    drawing = _draw(
        [_team("India", [_seat(1, "a")]), _team("Reserve", [], True)]
    )
    assert drawing.reserve is None


def test_the_reserve_team_occupies_no_ordinal():
    """The reserve team is a singleton and is never addressed as `team_<x>_`."""
    drawing = _draw(
        [_team("India", [_seat(1, "a")]), _team("Reserve", [_seat(1, "r")], True)]
    )
    assert [t.ordinal for t in drawing.teams] == [1]
    assert drawing.reserve.ordinal == 0


def test_the_reserve_does_not_consume_a_position():
    """A reserve listed first must not push the real teams along by one."""
    drawing = _draw(
        [
            _team("Reserve", [_seat(1, "r")], True),
            _team("India", [_seat(1, "a")]),
            _team("Foxtrot", [_seat(1, "b")]),
        ]
    )
    assert [(t.ordinal, t.display_name) for t in drawing.teams] == [
        (1, "India"),
        (2, "Foxtrot"),
    ]


# ── Nationality ───────────────────────────────────────────────────────────


def test_a_recorded_nationality_becomes_the_country_flag_datum():
    """The datum is the driver's country, not their nationality [IMG-ART-031].

    One flag directory serves a driver and a round alike, so both must ask it for
    the same filename.
    """
    seat = _draw([_team("India", [_seat(1, "a", flag=flag_of("Dutch", accepted=True))])]).teams[0].seats[0]
    assert seat.flag.country == "Netherlands"


def test_the_country_datum_uses_the_track_registry_spelling():
    """``British`` yields the spelling ``tracks.country`` holds, so that a British
    driver and the British Grand Prix resolve one file."""
    seat = _draw([_team("India", [_seat(1, "a", flag=flag_of("British", accepted=True))])]).teams[0].seats[0]
    assert seat.flag.country == "United Kingdom"


def test_other_is_a_datum_like_any_other():
    """``Other`` is not a country and gains none; it is carried through."""
    seat = _draw([_team("India", [_seat(1, "a", flag=flag_of("Other", accepted=True))])]).teams[0].seats[0]
    assert seat.flag == DriverFlag(country="Other")


def test_a_missing_nationality_is_reportable_while_nationalities_are_accepted():
    seat = _draw([_team("India", [_seat(1, "a", flag=FLAG_MISSING)])]).teams[0].seats[0]
    assert seat.flag == FLAG_MISSING


def test_a_seat_carries_no_flag_where_nationalities_are_not_accepted():
    """[IMG-ART-036, IMG-SET-060]: a configured absence raises no notice."""
    drawing = _draw([_team("India", [_seat(1, "a", flag=NO_FLAG)])])
    assert drawing.teams[0].seats[0].flag == NO_FLAG

# ── Overflow: the data measured against the template ───────────────────────

SVG_NS = "http://www.w3.org/2000/svg"


def _tpl(blocks: int, seats: int, reserve_slots: int = 2, *, groups: bool = True):
    from lxml import etree

    root = etree.Element(f"{{{SVG_NS}}}svg")
    root.set("width", "800")
    root.set("height", "600")

    def node(field_id, tag="text"):
        child = etree.SubElement(root, f"{{{SVG_NS}}}{tag}")
        child.set("id", field_id)

    node("division_name")
    for block in range(1, blocks + 1):
        if groups:
            node(f"team_{block}_group", "g")
        node(f"team_{block}_name")
        node(f"team_{block}_image", "image")
        for seat in range(1, seats + 1):
            node(f"team_{block}_driver_{seat}_name")
            node(f"team_{block}_driver_{seat}_flag", "image")
            node(f"team_{block}_driver_{seat}_image", "image")
    node("reserve_group", "g")
    node("reserve_name")
    for slot in range(1, reserve_slots + 1):
        node(f"reserve_driver_{slot}_name")
        node(f"reserve_driver_{slot}_flag", "image")
        node(f"reserve_driver_{slot}_image", "image")
    return root


def test_more_teams_than_blocks_is_fatal_and_names_the_teams():
    """A count would not tell a manager which team vanished."""
    from leaguebot.image.services.aspects.image_lineup_service import build_fill_spec

    drawing = _draw([_team(f"Team {n}", [_seat(1, str(n))]) for n in range(1, 5)])
    with pytest.raises(LineupDataError) as exc:
        build_fill_spec(drawing, _tpl(blocks=2, seats=2))

    message = str(exc.value)
    assert "Team 3" in message and "Team 4" in message
    assert "2 team blocks" in message


def test_more_drivers_than_slots_is_fatal_and_names_the_drivers():
    """The drivers are counted, not the seats: a driver is what would be dropped. India seats Ann,
    Ben and "C`al" and the template draws two: the refusal names C`al as he writes it, in code
    his own backtick does not break."""
    from leaguebot.image.services.aspects.image_lineup_service import build_fill_spec

    drawing = _draw(
        [_team("India", [_seat(1, "a"), _seat(2, "b"), _seat(3, "c")])],
        display_names={"a": "Ann", "b": "Ben", "c": "C`al"},
    )
    with pytest.raises(LineupDataError) as exc:
        build_fill_spec(drawing, _tpl(blocks=2, seats=2))

    assert "``C`al`` would be dropped" in str(exc.value)


def test_configured_seats_beyond_the_block_are_not_fatal_while_nobody_fills_them():
    """Only a driver who would be dropped is fatal [IMG-LIN-014].

    Three configured seats, two occupied, a block declaring two slots. Nobody is dropped,
    so the graphic draws — the empty third seat simply is not shown.
    """
    from leaguebot.image.services.aspects.image_lineup_service import build_fill_spec

    drawing = _draw(
        [_team("India", [_seat(1, "a"), _seat(2, "b"), _seat(3)])],
        display_names={"a": "Ann", "b": "Ben"},
    )
    spec = build_fill_spec(drawing, _tpl(blocks=1, seats=2))

    assert spec.text["team_1_driver_1_name"] == "Ann"
    assert spec.text["team_1_driver_2_name"] == "Ben"


def test_a_division_of_fewer_teams_draws_without_error():
    """The ordinary case of a league whose divisions differ in size."""
    from leaguebot.image.services.aspects.image_lineup_service import build_fill_spec

    drawing = _draw([_team("India", [_seat(1, "a")])])
    spec = build_fill_spec(drawing, _tpl(blocks=4, seats=2))

    assert spec.text["team_1_name"] == "India"
    for ordinal in (2, 3, 4):
        assert f"team_{ordinal}_group" in spec.remove


def test_a_division_fielding_no_team_at_all_draws():
    """The shortfall has no lower bound: every block goes, the reserve block alone remaining."""
    from leaguebot.image.services.aspects.image_lineup_service import build_fill_spec

    drawing = _draw([_team("Reserve", [_seat(1, "r")], True)])
    spec = build_fill_spec(drawing, _tpl(blocks=3, seats=2))

    for ordinal in (1, 2, 3):
        assert f"team_{ordinal}_group" in spec.remove
    assert "reserve_group" not in spec.remove


def test_the_team_count_is_carried_for_the_generic_guard():
    """A backstop behind the named check above."""
    from leaguebot.image.services.aspects.image_lineup_service import build_fill_spec

    drawing = _draw([_team("A", [_seat(1, "a")]), _team("B", [_seat(1, "b")])])
    spec = build_fill_spec(drawing, _tpl(blocks=4, seats=2))

    assert spec.row_count == 2


# ── Test mode [IMG-TST-001] ────────────────────────────────────────────────


def test_a_driver_created_by_test_mode_is_drawn_by_its_mock_name():
    """Drawn as any other driver [IMG-TST-002]: never an unoccupied seat, and at its
    team's ordinal."""
    from leaguebot.image.services.aspects.image_lineup_service import build_fill_spec

    seat = NS(
        seat_number=1,
        discord_user_id="900001",
        server_display_name=None,
        discord_username=None,
        test_display_name="Mock Driver",
        flag=FLAG_MISSING,
    )
    drawing = _draw([_team("Foxtrot", [seat])])
    spec = build_fill_spec(drawing, _tpl(blocks=2, seats=1))

    assert spec.text["team_1_driver_1_name"] == "Mock Driver"
    assert "team_1_driver_1_name" not in spec.empty_quietly


def test_a_division_seated_wholly_by_mock_drivers_has_seated_drivers():
    """Mock drivers hold their seats: the team is not one that has recruited nobody."""
    def mock(n):
        return NS(
            seat_number=n,
            discord_user_id=f"90000{n}",
            server_display_name=None,
            discord_username=None,
            test_display_name=f"Mock {n}",
            flag=FLAG_MISSING,
        )

    drawing = _draw([_team("Foxtrot", [mock(1), mock(2)])])

    assert drawing.teams[0].occupied_count == 2
    assert [s.occupied for s in drawing.teams[0].seats] == [True, True]


# ── A Discord name is cleaned before it is drawn (#362) ───────────────────


@pytest.mark.parametrize(
    "display_name, drawn",
    [
        ("Marco \U0001F3CE\uFE0F Racer", "Marco Racer"),
        ("_Marco_", "Marco"),
        ("**Marco** Racer", "Marco Racer"),
        ("@everyone Marco", "Marco"),
    ],
)
def test_a_display_name_is_drawn_without_its_emoji_and_markup(display_name, drawn):
    """The league cannot control a member's display name, so it is cleaned rather than
    refused. The Pi drew `Marco   Racer` for the first."""
    assert resolve_driver_name(discord_user_id="7", display_name=display_name) == drawn


def test_a_display_name_left_empty_falls_through_to_the_next_link():
    """A name made only of emoji cleans to nothing, and nothing is no name."""
    assert (
        resolve_driver_name(
            discord_user_id="7",
            display_name="\U0001F3CE\uFE0F\U0001F3C1",
            signup_display_name="\U0001F3CE\uFE0F",
            signup_username="marcoracer",
        )
        == "marcoracer"
    )


def test_a_name_that_cleans_to_nothing_everywhere_falls_to_the_user_id():
    assert resolve_driver_name(discord_user_id="7", display_name="\U0001F3C1") == "7"


# ── The name drawn and the artwork key part company (#381) ────────────────


def test_a_team_is_drawn_by_its_full_name_and_found_by_its_shorthand():
    drawing = _draw([NS(name="IND", full_name="India Motorsport", is_reserve=False, seats=[])])

    assert drawing.teams[0].display_name == "India Motorsport"
    assert drawing.teams[0].image_datum == "IND"


def test_a_team_with_no_full_name_is_drawn_by_its_shorthand():
    drawing = _draw([_team("IND", [])])

    assert drawing.teams[0].display_name == "IND"
    assert drawing.teams[0].image_datum == "IND"
