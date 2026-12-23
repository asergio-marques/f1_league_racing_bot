"""Fabricated outcomes for the `/images test` previews (045).

The fabrications are the part of a preview a reader cannot check by eye — a classification
looks plausible whether or not every driver appears exactly once. These tests pin the
invariants the spec states, so that "believable" is a property the code holds rather than
an impression the picture gives.
"""
from __future__ import annotations

import pytest

from leaguebot.results.services.publishing.preview_sources import ResultsPreviewSources

#: What the previews are handed for the sessions, rows and compounds of results: the module's own.
_SOURCES = ResultsPreviewSources()


# ---------------------------------------------------------------------------
# The prose constants rescued from the withdrawn sample-data module (T002)
# ---------------------------------------------------------------------------

class TestVerdictTextConstants:
    """FR-032 — the wrapping of a steward's prose is the verdict graphic's whole difficulty."""

    def test_every_constant_carries_text(self):
        from leaguebot.image.services.preview import image_preview_data as data

        for name in (
            "LONG_DRIVER_NAME",
            "VERDICT_TEXT_SHORT",
            "VERDICT_TEXT_FULL",
            "VERDICT_TEXT_OVER",
            "VERDICT_TEXT_HUGE",
            "VERDICT_TEXT_NOT_PROVIDED",
        ):
            value = getattr(data, name)
            assert isinstance(value, str)
            assert value.strip(), f"{name} is empty"

    def test_the_lengths_ascend(self):
        """Short < full < over. Each case must actually be the case it stands for."""
        from leaguebot.image.services.preview import image_preview_data as data

        assert len(data.VERDICT_TEXT_SHORT) < len(data.VERDICT_TEXT_FULL)
        assert len(data.VERDICT_TEXT_FULL) < len(data.VERDICT_TEXT_OVER)

    def test_the_huge_text_exceeds_the_full_text_by_an_order_of_magnitude(self):
        """FR-032 — the floor, the cut and the notice are only reachable well past the box."""
        from leaguebot.image.services.preview import image_preview_data as data

        assert len(data.VERDICT_TEXT_HUGE) > len(data.VERDICT_TEXT_FULL) * 10

    def test_the_huge_text_keeps_the_stewards_paragraph_breaks(self):
        """The graphic keeps them as the message does; a single run would not exercise that."""
        from leaguebot.image.services.preview import image_preview_data as data

        assert "\n\n" in data.VERDICT_TEXT_HUGE

    def test_the_five_text_cases_are_distinct_and_ordered(self):
        from leaguebot.image.services.preview import image_preview_data as data

        assert len(data.VERDICT_TEXT_CASES) == 5
        assert len(set(data.VERDICT_TEXT_CASES)) == 5
        assert data.VERDICT_TEXT_CASES[-1] == data.VERDICT_TEXT_NOT_PROVIDED

    def test_the_long_driver_name_is_long_enough_to_bound_a_field(self):
        """A name no league controls the length of. Thirty characters is already awkward."""
        from leaguebot.image.services.preview import image_preview_data as data

        assert len(data.LONG_DRIVER_NAME) > 30


# ---------------------------------------------------------------------------
# The standings grid's scatter (feature/standings_position_highlight)
# ---------------------------------------------------------------------------

class TestStandingsScatter:
    """Every round of a preview grid holds a different classification.

    The builders number a field in the order they are handed it, so without a scatter the
    driver at the top of the list would win every round and the grid would draw one flat
    column — which tells a manager judging a template nothing about how it handles the
    varied grid a real season produces.
    """

    @staticmethod
    def _drivers(count: int):
        from types import SimpleNamespace

        return [
            SimpleNamespace(key=n, team_name="Team", seat_number=1)
            for n in range(1, count + 1)
        ]

    def test_every_driver_appears_exactly_once_in_every_round(self):
        from leaguebot.image.services.preview.image_preview_data import _scattered

        drivers = self._drivers(20)
        for ordinal in range(1, 13):
            order = _scattered(drivers, ordinal, 0)
            assert sorted(d.key for d in order) == [d.key for d in drivers]

    def test_two_rounds_classify_the_field_differently(self):
        from leaguebot.image.services.preview.image_preview_data import _scattered

        drivers = self._drivers(20)
        orders = {
            tuple(d.key for d in _scattered(drivers, ordinal, 0))
            for ordinal in range(1, 13)
        }
        assert len(orders) == 12

    def test_no_driver_marches_by_a_constant_from_round_to_round(self):
        """A fixed multiplier would shift the whole field alike — a rotation, which stripes.

        The grid is read as a picture, and a constant stride draws diagonal bands rather
        than a scatter.
        """
        from leaguebot.image.services.preview.image_preview_data import _scattered

        drivers = self._drivers(20)
        places = [
            [d.key for d in _scattered(drivers, ordinal, 0)].index(1)
            for ordinal in range(1, 13)
        ]
        deltas = {b - a for a, b in zip(places, places[1:])}
        assert len(deltas) > 1

    def test_the_same_round_is_classified_the_same_way_twice(self):
        """Derived, never random — two renders of one round must be comparable."""
        from leaguebot.image.services.preview.image_preview_data import _scattered

        drivers = self._drivers(20)
        first = [d.key for d in _scattered(drivers, 4, 1)]
        assert first == [d.key for d in _scattered(drivers, 4, 1)]

    def test_a_field_too_small_to_permute_is_handed_back_unchanged(self):
        from leaguebot.image.services.preview.image_preview_data import _scattered

        for count in (0, 1, 2):
            drivers = self._drivers(count)
            assert _scattered(drivers, 3, 0) == drivers

    def test_the_fastest_lap_does_not_fall_in_the_same_place_every_round(self):
        """Pinned to one position it would only ever be seen over the same chip."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers(20)
        results = fabricate_standings_round_results(
            list(range(1, 13)),
            {ordinal: "NORMAL" for ordinal in range(1, 13)},
            drivers,
            {"Team": 900}, sources=_SOURCES)
        places = {
            next(
                row.finishing_position
                for row in results[ordinal]["FEATURE_RACE"]
                if row.fastest_lap_bonus
            )
            for ordinal in range(1, 13)
        }
        assert len(places) > 1
        assert 1 in places, "a fastest lap must sometimes fall to the winner"

    def test_a_single_classification_keeps_the_second_place_it_always_had(self):
        """The results preview draws one race and needs no variation; it is untouched."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_race_rows

        rows = fabricate_race_rows(self._drivers(20), {"Team": 900}, {}, sources=_SOURCES)
        holder = [row for row in rows if row.fastest_lap_bonus]
        assert [row.finishing_position for row in holder] == [2]

    def test_a_qualifying_field_large_enough_carries_a_disqualification(self):
        """#144 — DNF and DNS were fabricated already; DSQ was the one literal never drawn."""
        from leaguebot.results.models.session_result import OutcomeModifier
        from leaguebot.image.services.preview.image_preview_data import fabricate_qualifying_rows

        rows = fabricate_qualifying_rows(self._drivers(20), {"Team": 900}, {}, sources=_SOURCES)
        assert any(row.outcome is OutcomeModifier.DSQ for row in rows)
        # It sits beside the DNS, not on top of it.
        dsq = [row for row in rows if row.outcome is OutcomeModifier.DSQ]
        dns = [row for row in rows if row.outcome is OutcomeModifier.DNS]
        assert {row.finishing_position for row in dsq}.isdisjoint(
            {row.finishing_position for row in dns}
        )

    def test_a_race_field_large_enough_carries_a_disqualification(self):
        from leaguebot.results.models.session_result import OutcomeModifier
        from leaguebot.image.services.preview.image_preview_data import fabricate_race_rows

        rows = fabricate_race_rows(self._drivers(20), {"Team": 900}, {}, sources=_SOURCES)
        dsq = [row for row in rows if row.outcome is OutcomeModifier.DSQ]
        dnf = [row for row in rows if row.outcome is OutcomeModifier.DNF]
        assert dsq
        assert {row.finishing_position for row in dsq}.isdisjoint(
            {row.finishing_position for row in dnf}
        )

    def test_the_outcomes_stand_in_the_order_a_submission_must_keep(self):
        """A preview must not draw a classification the results module would refuse.

        ``validate_submission_block`` refuses a race whose rows do not run lead-lap, then
        lapped, then DNF, then DNS, then DSQ, and a qualifying whose rows do not run
        classified, then DNF, then DNS, then DSQ. The rule sits inside that function among
        checks needing a division, so it is stated here rather than called. A DSQ placed
        ahead of the lapped car and the DNF first shipped exactly that refusal (#144).
        """
        from leaguebot.results.models.session_result import OutcomeModifier
        from leaguebot.image.services.preview.image_preview_data import fabricate_qualifying_rows, fabricate_race_rows

        def race_category(row) -> int:
            if row.outcome is OutcomeModifier.DSQ:
                return 4
            if row.outcome is OutcomeModifier.DNS:
                return 3
            if row.outcome is OutcomeModifier.DNF:
                return 2
            return 1 if row.laps_behind else 0

        qualifying_category = {
            OutcomeModifier.CLASSIFIED: 0,
            OutcomeModifier.DNF: 1,
            OutcomeModifier.DNS: 2,
            OutcomeModifier.DSQ: 3,
        }

        for count in range(1, 25):
            race = fabricate_race_rows(self._drivers(count), {"Team": 900}, {}, sources=_SOURCES)
            race_order = [race_category(row) for row in race]
            assert race_order == sorted(race_order), f"race of {count}: {race_order}"

            qualifying = fabricate_qualifying_rows(self._drivers(count), {"Team": 900}, {}, sources=_SOURCES)
            qualifying_order = [qualifying_category[row.outcome] for row in qualifying]
            assert qualifying_order == sorted(qualifying_order), (
                f"qualifying of {count}: {qualifying_order}"
            )

    def test_the_lead_lap_finishers_stand_in_order_of_their_total_time(self):
        """#839 — a lead-lap finisher's total time, penalty included, grows down the table.

        The game reports a total with its in-game penalty already added, and the order of the
        classification follows that total. Adding a penalty after the order was set once drew
        P3 a gap behind P4. The penalty must still be drawn, so dropping it does not pass.
        """
        from leaguebot.image.services.preview.image_preview_data import fabricate_race_rows
        from leaguebot.results.models.session_result import OutcomeModifier

        for count in range(1, 25):
            race = fabricate_race_rows(self._drivers(count), {"Team": 900}, {}, sources=_SOURCES)
            lead_lap = [
                row
                for row in race
                if row.outcome is OutcomeModifier.CLASSIFIED and not row.laps_behind
            ]
            totals = [row.total_time_ms for row in lead_lap]
            assert all(total is not None for total in totals), f"race of {count}: {totals}"
            assert all(a < b for a, b in zip(totals, totals[1:])), f"race of {count}: {totals}"
            if count >= 3:
                assert any(row.ingame_time_penalties_ms for row in lead_lap), (
                    f"race of {count}: no lead-lap finisher carries an in-game penalty"
                )

    def test_a_small_field_is_not_forced_to_carry_a_disqualification(self):
        """The spec's own qualifier: none of the cases are fabricated into existence."""
        from leaguebot.results.models.session_result import OutcomeModifier
        from leaguebot.image.services.preview.image_preview_data import fabricate_qualifying_rows, fabricate_race_rows

        for count in (2, 3, 4):
            qualifying = fabricate_qualifying_rows(self._drivers(count), {"Team": 900}, {}, sources=_SOURCES)
            race = fabricate_race_rows(self._drivers(count), {"Team": 900}, {}, sources=_SOURCES)
            assert all(row.outcome is not OutcomeModifier.DSQ for row in qualifying)
            assert all(row.outcome is not OutcomeModifier.DSQ for row in race)

    @pytest.mark.parametrize("session", ["race", "qualifying"])
    def test_a_driver_not_classified_scores_no_points_whatever_the_points_on_offer(
        self, session
    ):
        """#839 — a preview's points follow the results module's rule, called, not restated.

        Every position of the made-up configuration pays, so a non-finisher given its
        position's points cannot pass by accident of where it stands: a DNF, a DNS and a DSQ
        score nothing, and a classified driver scores its position's points (image spec,
        results pictures; ``compute_points_for_session``).
        """
        from leaguebot.results.models.session_result import OutcomeModifier
        from leaguebot.image.services.preview.image_preview_data import (
            fabricate_qualifying_rows,
            fabricate_race_rows,
        )

        fabricate = fabricate_race_rows if session == "race" else fabricate_qualifying_rows
        points_map = {position: 30 - position for position in range(1, 21)}
        rows = fabricate(self._drivers(6), {"Team": 900}, points_map, sources=_SOURCES)

        not_classified = [row for row in rows if row.outcome is not OutcomeModifier.CLASSIFIED]
        assert len(not_classified) == 2, [row.outcome for row in rows]
        assert [row.points_awarded for row in not_classified] == [0, 0]
        assert all(
            row.points_awarded == points_map[row.finishing_position]
            for row in rows
            if row.outcome is OutcomeModifier.CLASSIFIED
        )

    def test_no_disqualified_driver_holds_a_grid_fastest_lap(self):
        """#839 — where the grid's fastest-lap cycle lands on the DSQ, the driver just above
        takes the lap, so a six-driver grid still marks a cell outside the podium (image spec,
        standings pictures).

        Fields of six and eleven are the two where the cycle reaches the last place, which a
        large enough field gives to the DSQ.
        """
        from leaguebot.results.models.session_result import OutcomeModifier
        from leaguebot.image.services.preview.image_preview_data import (
            fabricate_standings_round_results,
        )

        ordinals = list(range(1, 11))
        for count in (6, 11):
            results = fabricate_standings_round_results(
                ordinals,
                {ordinal: "NORMAL" for ordinal in ordinals},
                self._drivers(count),
                {"Team": 900},
                sources=_SOURCES,
            )
            races = [results[ordinal]["FEATURE_RACE"] for ordinal in ordinals]
            for race in races:
                for row in race:
                    if row.outcome is OutcomeModifier.DSQ:
                        assert row.fastest_lap is None, f"field of {count}: a DSQ set the lap"
                        assert not row.fastest_lap_bonus, f"field of {count}: a DSQ scored it"
                    if row.fastest_lap_bonus:
                        assert row.outcome.is_fl_eligible, f"field of {count}: {row.outcome}"
            holders = [
                row.finishing_position
                for race in races
                for row in race
                if row.fastest_lap_bonus
            ]
            if count == 6:
                assert any(place > 3 for place in holders), (
                    f"field of six: the fastest lap never fell outside the podium: {holders}"
                )


# ---------------------------------------------------------------------------
# The standings preview's fabricated totals (#144)
# ---------------------------------------------------------------------------

class TestStandingsTotals:
    """A fixed ramp clamped at zero showed a tie or a nought only by accident of the field
    size — never on a normal-sized division. These totals place both deliberately instead.
    """

    def test_second_and_third_are_level_on_points(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_totals

        for count in (3, 4, 10, 20):
            totals = fabricate_standings_totals(count, leader=120)
            assert totals[1] == totals[2]

    def test_the_leader_stands_clear_of_the_tie(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_totals

        for count in (3, 4, 10, 20):
            totals = fabricate_standings_totals(count, leader=120)
            assert totals[0] > totals[1]

    def test_no_two_entries_are_level_but_the_placed_pair(self):
        """The #144 regression: a fixed clamp put a whole block of the field level on zero."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_totals

        for count in range(2, 31):
            totals = fabricate_standings_totals(count, leader=120)
            level_pairs = {
                (i, j)
                for i in range(count)
                for j in range(i + 1, count)
                if totals[i] == totals[j]
            }
            assert level_pairs <= {(1, 2)}

    def test_the_last_entry_holds_no_points(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_totals

        for count in (2, 4, 5, 10, 20):
            totals = fabricate_standings_totals(count, leader=120)
            assert totals[-1] == 0

    def test_a_field_of_three_keeps_the_tie_off_nought(self):
        """A tie *on* nought is the accidental case #144 reported, not the deliberate one."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_totals

        totals = fabricate_standings_totals(3, leader=120)
        assert totals[1] == totals[2] != 0

    def test_the_totals_never_rise_down_the_table(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_totals

        for count in range(1, 31):
            totals = fabricate_standings_totals(count, leader=120)
            assert totals == sorted(totals, reverse=True)

    def test_a_field_of_one_and_an_empty_field(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_totals

        assert fabricate_standings_totals(1, leader=120) == [120]
        assert fabricate_standings_totals(0, leader=120) == []


# ---------------------------------------------------------------------------
# The standings preview's fabricated previous positions (#144)
# ---------------------------------------------------------------------------

class TestStandingsPreviousPositions:
    """A preview stands against no real reference round, so movement was once omitted
    outright. A fabricated previous round is no different in kind from the current round
    the preview already invents, and is what lets the three markers be drawn at all.
    """

    def test_one_entry_gained_one_lost_one_held_position(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_previous_positions
        from leaguebot.results.services.standings.standings_service import (
            MOVEMENT_GAINED,
            MOVEMENT_LOST,
            MOVEMENT_UNCHANGED,
            derive_movement,
        )

        keys = [10, 20, 30, 40]
        previous = fabricate_standings_previous_positions(keys)
        current = [(key, position, 0) for position, key in enumerate(keys, start=1)]

        movements = derive_movement(current, previous)

        directions = {m.direction for m in movements.values() if m is not None}
        assert directions == {MOVEMENT_GAINED, MOVEMENT_LOST, MOVEMENT_UNCHANGED}

    def test_no_entry_is_left_without_a_movement(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_previous_positions
        from leaguebot.results.services.standings.standings_service import derive_movement

        keys = [10, 20, 30, 40]
        previous = fabricate_standings_previous_positions(keys)
        current = [(key, position, 0) for position, key in enumerate(keys, start=1)]

        movements = derive_movement(current, previous)

        assert all(movement is not None for movement in movements.values())

    def test_a_field_too_small_to_swap_holds_every_entry_unchanged(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_previous_positions
        from leaguebot.results.services.standings.standings_service import MOVEMENT_UNCHANGED, derive_movement

        for count in (0, 1, 2):
            keys = list(range(10, 10 + count))
            previous = fabricate_standings_previous_positions(keys)
            current = [(key, position, 0) for position, key in enumerate(keys, start=1)]

            movements = derive_movement(current, previous)

            assert all(
                movement is None or movement.direction == MOVEMENT_UNCHANGED
                for movement in movements.values()
            )

    def test_a_newcomer_has_no_previous_position_to_have_moved_from(self):
        """The spec's "a driver whom the standings of the preceding round do not hold"."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_previous_positions
        from leaguebot.results.services.standings.standings_service import derive_movement

        keys = [10, 20, 30, 40, 50]
        previous = fabricate_standings_previous_positions(keys, newcomers=frozenset({50}))
        current = [(key, position, 0) for position, key in enumerate(keys, start=1)]

        movements = derive_movement(current, previous)

        assert movements[50] is None
        assert all(movements[key] is not None for key in (10, 20, 30, 40))

    def test_the_same_field_produces_the_same_previous_positions_twice(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_previous_positions

        keys = [10, 20, 30, 40, 50]
        assert fabricate_standings_previous_positions(
            keys
        ) == fabricate_standings_previous_positions(keys)


# ---------------------------------------------------------------------------
# The standings preview's driver holding no seat (#713)
# ---------------------------------------------------------------------------

class TestFabricatedUnseatedDriver:
    """The standings preview draws one racing driver as holding no seat: the one on the fewest
    points above nought, other than the leader, whom no other driver is level with, so that the
    row neither leads nor sits in the preview's placed tie or on its placed nought. None is chosen
    where no driver qualifies, or where fewer than three race."""

    def test_the_lowest_scorer_above_nought_whom_no_one_is_level_with_is_chosen(self):
        """Drivers 1 to 5 on 120, 80, 80, 40 and 0 points: driver 4, on 40, is chosen; driver 5,
        on nought, is passed over."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_unseated_driver

        assert fabricate_unseated_driver({1: 120, 2: 80, 3: 80, 4: 40, 5: 0}) == 4

    def test_a_driver_level_with_another_is_passed_over(self):
        """Drivers 1 to 5 on 120, 60, 40, 40 and 0 points: drivers 3 and 4, level on 40, are
        passed over, and driver 2, on 60, is chosen. Where two share the lead on 120, they are
        passed over as level, and driver 3, on 40, is chosen."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_unseated_driver

        assert fabricate_unseated_driver({1: 120, 2: 60, 3: 40, 4: 40, 5: 0}) == 2
        assert fabricate_unseated_driver({1: 120, 2: 120, 3: 40}) == 3

    def test_none_is_chosen_where_every_driver_leads_is_level_or_is_pointless(self):
        """Three drivers level on 10 points, three on nought, and four of whom two are level on 30
        and two on nought: no driver is chosen. Nor where the leader is the only driver alone on
        points: three on 120, 40 and 40, and four on 120, 60, 60 and nought."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_unseated_driver

        assert fabricate_unseated_driver({1: 10, 2: 10, 3: 10}) is None
        assert fabricate_unseated_driver({1: 0, 2: 0, 3: 0}) is None
        assert fabricate_unseated_driver({1: 30, 2: 30, 3: 0, 4: 0}) is None
        assert fabricate_unseated_driver({1: 120, 2: 40, 3: 40}) is None
        assert fabricate_unseated_driver({1: 120, 2: 60, 3: 60, 4: 0}) is None

    def test_none_is_chosen_where_fewer_than_three_race(self):
        """Two drivers on 120 and 60 points, one on 120, and none: no driver is chosen."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_unseated_driver

        assert fabricate_unseated_driver({1: 120, 2: 60}) is None
        assert fabricate_unseated_driver({1: 120}) is None
        assert fabricate_unseated_driver({}) is None

    def test_the_same_field_chooses_the_same_driver_whatever_its_order(self):
        """Drivers 1 to 5 on 120, 80, 80, 40 and 0 points, handed over twice and then in reverse
        order: driver 4 each time."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_unseated_driver

        points = {1: 120, 2: 80, 3: 80, 4: 40, 5: 0}
        reversed_points = dict(reversed(list(points.items())))
        assert fabricate_unseated_driver(points) == fabricate_unseated_driver(points) == 4
        assert fabricate_unseated_driver(reversed_points) == 4


# ---------------------------------------------------------------------------
# The standings preview's fabricated absence and stand-in (#144)
# ---------------------------------------------------------------------------

class TestStandingsSubstitution:
    """A driver absent from one round, a reserve standing in, and a car nobody drove — the
    spec's three cases, drawn over two *different* regular teams so a stand-in filling the
    very seat it vacates does not paper over the empty-car case with it.
    """

    #: Three regular teams and a reserve: the fixture every test in this class shares.
    TEAM_KEYS = {"Redline": 1, "Bluewave": 2, "Greenfield": 3, "Reserve": 4}

    @staticmethod
    def _drivers(team_layout):
        """*team_layout* is ``[(team_name, seat_count), ...]``, drivers numbered from 1."""
        from types import SimpleNamespace

        drivers = []
        key = 1
        for team_name, seat_count in team_layout:
            for seat_number in range(1, seat_count + 1):
                drivers.append(
                    SimpleNamespace(
                        key=key,
                        display_name=f"Driver {key}",
                        team_name=team_name,
                        team_key=team_name,
                        seat_number=seat_number,
                        nationality=None,
                    )
                )
                key += 1
        return drivers

    def test_the_absent_regular_is_not_scattered_into_the_substitution_round(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers(
            [("Redline", 2), ("Bluewave", 2), ("Greenfield", 1), ("Reserve", 1)]
        )
        reserve = drivers[-1]
        regulars = drivers[:-1]
        absent = regulars[-2]  # Bluewave 2

        results = fabricate_standings_round_results(
            [1], {1: "NORMAL"}, drivers, self.TEAM_KEYS, reserve_driver=reserve, sources=_SOURCES)

        keys_in_round = {
            row.driver_user_id for rows in results[1].values() for row in rows
        }
        assert absent.key not in keys_in_round

    def test_a_different_teams_car_is_left_with_nobody_in_it(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers(
            [("Redline", 2), ("Bluewave", 2), ("Greenfield", 1), ("Reserve", 1)]
        )
        reserve = drivers[-1]
        regulars = drivers[:-1]
        undriven = regulars[-1]  # Greenfield 1

        results = fabricate_standings_round_results(
            [1], {1: "NORMAL"}, drivers, self.TEAM_KEYS, reserve_driver=reserve, sources=_SOURCES)

        keys_in_round = {
            row.driver_user_id for rows in results[1].values() for row in rows
        }
        assert undriven.key not in keys_in_round

    def test_the_reserve_is_credited_to_the_absent_drivers_team_not_the_undriven_ones(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers(
            [("Redline", 2), ("Bluewave", 2), ("Greenfield", 1), ("Reserve", 1)]
        )
        reserve = drivers[-1]
        absent = drivers[:-1][-2]  # Bluewave 2

        results = fabricate_standings_round_results(
            [1], {1: "NORMAL"}, drivers, self.TEAM_KEYS, reserve_driver=reserve, sources=_SOURCES)

        substitute_team_ids = {
            row.team_instance_id
            for rows in results[1].values()
            for row in rows
            if row.driver_user_id == reserve.key
        }
        absent_team_id = self.TEAM_KEYS[absent.team_key or absent.team_name]
        assert substitute_team_ids == {absent_team_id}

    @pytest.mark.xfail(strict=True, reason="#911: the reserve stands in in the first round run")
    def test_a_round_before_or_after_the_substitution_is_untouched(self):
        """Rounds 1 and 2 are run: the reserve stands in in round 2, the latest, credited to the
        absent driver's team, and in round 1 both dropped drivers race and the reserve has no
        row, in any session."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers(
            [("Redline", 2), ("Bluewave", 2), ("Greenfield", 1), ("Reserve", 1)]
        )
        reserve = drivers[-1]
        regulars = drivers[:-1]
        absent, undriven = regulars[-2], regulars[-1]

        results = fabricate_standings_round_results(
            [1, 2], {1: "NORMAL", 2: "NORMAL"}, drivers,
            self.TEAM_KEYS, reserve_driver=reserve, sources=_SOURCES)

        rows_in_round_2 = [row for rows in results[2].values() for row in rows]
        assert {
            row.team_instance_id for row in rows_in_round_2 if row.driver_user_id == reserve.key
        } == {self.TEAM_KEYS[absent.team_key]}
        assert not {absent.key, undriven.key} & {row.driver_user_id for row in rows_in_round_2}

        for session, rows in results[1].items():
            assert {row.driver_user_id for row in rows} == {d.key for d in regulars}, session

    def test_no_reserve_leaves_every_driver_in_place(self):
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers([("Redline", 2), ("Bluewave", 2)])

        results = fabricate_standings_round_results(
            [1], {1: "NORMAL"}, drivers, {"Redline": 1, "Bluewave": 2}, sources=_SOURCES)

        keys_in_round = {
            row.driver_user_id for rows in results[1].values() for row in rows
        }
        assert keys_in_round == {d.key for d in drivers}

    @pytest.mark.xfail(
        strict=True, reason="#911: a reserve who stands in for nobody races for the Reserve team"
    )
    def test_a_field_too_small_carries_no_substitution(self):
        """The spec's own qualifier: nothing is fabricated into existence to reach a case. The
        regular races, and the reserve, who can stand in for nobody, has no row."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers([("Redline", 1), ("Reserve", 1)])
        reserve = drivers[-1]

        results = fabricate_standings_round_results(
            [1], {1: "NORMAL"}, drivers, {"Redline": 1, "Reserve": 2},
            reserve_driver=reserve, sources=_SOURCES)

        keys_in_round = {
            row.driver_user_id for rows in results[1].values() for row in rows
        }
        assert keys_in_round == {d.key for d in drivers[:-1]}

    def test_a_field_of_two_seat_teams_carries_the_substitution(self):
        """The commonest division there is. Its two last regulars are teammates, and taking
        the pair of them skipped the substitution on it altogether.
        """
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers(
            [("Redline", 2), ("Bluewave", 2), ("Greenfield", 2), ("Reserve", 1)]
        )
        reserve = drivers[-1]
        regulars = drivers[:-1]
        undriven = regulars[-1]  # Greenfield 2
        absent = regulars[-3]  # Bluewave 2, the last regular of another team

        results = fabricate_standings_round_results(
            [1], {1: "NORMAL"}, drivers, self.TEAM_KEYS, reserve_driver=reserve, sources=_SOURCES)

        rows = [row for session in results[1].values() for row in session]
        assert undriven.key not in {row.driver_user_id for row in rows}
        assert absent.key not in {row.driver_user_id for row in rows}
        assert {
            row.team_instance_id for row in rows if row.driver_user_id == reserve.key
        } == {self.TEAM_KEYS["Bluewave"]}

    def test_the_team_short_of_a_car_scores_nothing_in_that_round(self):
        """The spec's "a team conferred no points in one of the rounds run", placed.

        Judged by the drawing's own rule, `highlight_for`, since what a manager sees of a
        round's points on the constructors grid is the highlight and nothing else. Left to
        the scatter it never arose on a field of five teams or fewer, where every finisher
        is in the points.
        """
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results
        from leaguebot.results.services.publishing.standings_drawing_composer import highlight_for

        for team_count in range(3, 12):
            layout = [(f"Team {n}", 2) for n in range(team_count)] + [("Reserve", 1)]
            drivers = self._drivers(layout)
            team_keys = {name: n + 1 for n, (name, _) in enumerate(layout)}
            reserve = drivers[-1]
            short_team_id = team_keys[drivers[:-1][-1].team_name]

            for round_format in ("NORMAL", "SPRINT"):
                results = fabricate_standings_round_results(
                    [1], {1: round_format}, drivers, team_keys, reserve_driver=reserve, sources=_SOURCES)
                rows = [
                    row
                    for session in results[1].values()
                    for row in session
                    if row.team_instance_id == short_team_id
                ]
                assert rows, f"{team_count} teams: the short team drove nothing at all"
                assert all(highlight_for(row) == (None, False) for row in rows), (
                    f"{team_count} teams, {round_format}: the short team was drawn scoring"
                )

    @pytest.mark.xfail(strict=True, reason="#911: the reserve stands in in the first round run")
    def test_the_team_short_of_a_car_scores_as_usual_in_every_other_round(self):
        """Confined to the one round, like the rest of the substitution: round 1, run before it,
        finishes as it does over the regulars alone."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers(
            [("Redline", 2), ("Bluewave", 2), ("Greenfield", 2), ("Reserve", 1)]
        )
        reserve = drivers[-1]
        plain = fabricate_standings_round_results(
            [1], {1: "NORMAL"}, drivers[:-1], self.TEAM_KEYS, sources=_SOURCES)
        substituted = fabricate_standings_round_results(
            [1, 2], {1: "NORMAL", 2: "NORMAL"}, drivers, self.TEAM_KEYS,
            reserve_driver=reserve, sources=_SOURCES)

        def order(results):
            return {
                session: [row.driver_user_id for row in rows]
                for session, rows in results[1].items()
            }

        assert order(substituted) == order(plain)

    @pytest.mark.xfail(
        strict=True, reason="#911: a reserve who stands in for nobody races for the Reserve team"
    )
    def test_only_one_regular_team_carries_no_substitution(self):
        """Both roles would fall on the same team, which the "different team" guard refuses: both
        regulars race, and the reserve has no row."""
        from leaguebot.image.services.preview.image_preview_data import fabricate_standings_round_results

        drivers = self._drivers([("Redline", 2), ("Reserve", 1)])
        reserve = drivers[-1]

        results = fabricate_standings_round_results(
            [1], {1: "NORMAL"}, drivers, {"Redline": 1, "Reserve": 2},
            reserve_driver=reserve, sources=_SOURCES)

        keys_in_round = {
            row.driver_user_id for rows in results[1].values() for row in rows
        }
        assert keys_in_round == {d.key for d in drivers[:-1]}


# ---------------------------------------------------------------------------
# The attendance sheet's totals and the marks they earn
# ---------------------------------------------------------------------------


def _cases(table):
    """A stub of the cases attendance hands the previews (`PreviewSources.attendance_cases`),
    from *table*: each case's key to its points, whether a pardon waived it in full and whether
    it is a reserve's round distributed into a seat."""
    from types import SimpleNamespace

    return tuple(
        SimpleNamespace(key=key, points=points, pardoned=pardoned, distributed=distributed)
        for key, (points, pardoned, distributed) in table.items()
    )


#: The cases at the module's default penalties, 1 for no answer, 1 for absent, 1 for a no-show:
#: a full-time round confers 0, 1 or 2.
_AT_DEFAULTS = _cases({
    "answered_raced": (0, False, False),
    "no_answer_raced": (1, False, False),
    "no_answer_absent": (2, False, False),
    "no_show": (1, False, False),
    "declined_absent": (1, False, False),
    "tentative_absent": (1, False, False),
    "pardoned": (0, True, False),
    "reserve_raced": (0, False, True),
    "reserve_no_show": (1, False, True),
})

#: The cases at penalties of 2 for no answer, 3 for absent and 4 for a no-show: a full-time
#: round confers 0, 2, 3, 4 or 5.
_AT_2_3_4 = _cases({
    "answered_raced": (0, False, False),
    "no_answer_raced": (2, False, False),
    "no_answer_absent": (5, False, False),
    "no_show": (4, False, False),
    "declined_absent": (3, False, False),
    "tentative_absent": (3, False, False),
    "pardoned": (0, True, False),
    "reserve_raced": (0, False, True),
    "reserve_no_show": (4, False, True),
})


#: The cases at penalties of 2 for no answer, 3 for absent and nothing for a no-show: a reserve
#: distributed into a seat confers nothing whether they race or not.
_AT_2_3_0 = _cases({
    "answered_raced": (0, False, False),
    "no_answer_raced": (2, False, False),
    "no_answer_absent": (5, False, False),
    "no_show": (0, False, False),
    "declined_absent": (3, False, False),
    "tentative_absent": (3, False, False),
    "pardoned": (0, True, False),
    "reserve_raced": (0, False, True),
    "reserve_no_show": (0, False, True),
})

#: The cases at penalties of nothing for no answer, 3 for absent and 3 for a no-show: a
#: full-time round confers 0 or 3.
_AT_0_3_3 = _cases({
    "answered_raced": (0, False, False),
    "no_answer_raced": (0, False, False),
    "no_answer_absent": (3, False, False),
    "no_show": (3, False, False),
    "declined_absent": (3, False, False),
    "tentative_absent": (3, False, False),
    "pardoned": (0, True, False),
    "reserve_raced": (0, False, True),
    "reserve_no_show": (3, False, True),
})


def _most_a_round_confers(cases) -> int:
    """The most one full-time round confers among *cases*."""
    return max(case.points for case in cases if not case.distributed)


class TestAttendanceFabrication:
    """A preview sheet must exercise both marks and the absence of one.

    Totals cut from one narrow band draw a column of identical numbers under a single mark —
    a picture that tells a manager judging the template nothing about the two marks, the
    unmarked row, or how the sheet orders a field that actually differs.

    The fabrication chooses how each driver's rounds went from the cases attendance hands it, and
    attendance scores them: these tests score the choices as attendance does, each cell the
    chosen case's points and each total their sum, over stub cases at two sets of penalties.
    """

    @staticmethod
    def _drivers(count: int):
        from types import SimpleNamespace

        return [
            SimpleNamespace(key=n, team_name="Team", seat_number=1)
            for n in range(1, count + 1)
        ]

    @staticmethod
    def _marks(records, limit):
        from leaguebot.image.services.aspects.image_attendance_service import mark_for

        return {mark_for(record.total, limit) for record in records}

    @staticmethod
    def _choose(driver_count: int, round_count: int, cases, **kwargs):
        from leaguebot.image.services.preview.image_preview_data import (
            fabricate_attendance_cases,
        )

        ordinals = list(range(1, round_count + 1))
        return fabricate_attendance_cases(
            TestAttendanceFabrication._drivers(driver_count), ordinals, cases, **kwargs
        )

    @staticmethod
    def _scored(chosen, cases):
        """One record per driver, in driver order, each cell the chosen case's points and the
        total their sum, as attendance scores the choices where no cap is held."""
        from leaguebot.image.services.aspects.image_attendance_service import DriverRecord

        points = {case.key: case.points for case in cases}
        records = []
        for key in sorted(chosen):
            cells = {ordinal: points[case] for ordinal, case in chosen[key].items()}
            records.append(DriverRecord(key=key, total=sum(cells.values()), round_points=cells))
        return records

    def _sheet(self, driver_count: int, round_count: int, cases=_AT_DEFAULTS, **kwargs):
        choices = self._choose(driver_count, round_count, cases, **kwargs)
        return self._scored(choices.chosen, cases), choices.limit

    def test_the_marks_survive_a_field_of_four_and_a_single_round_run(self):
        """A preview is asked for at round one as often as at round twelve."""
        from leaguebot.image.services.aspects.image_attendance_service import MARK_NEAR, MARK_REACHED

        for driver_count, round_count in (
            (4, 1), (4, 2), (20, 1), (20, 2), (20, 12), (20, 24),
        ):
            records, limit = self._sheet(driver_count, round_count)
            assert self._marks(records, limit) == {MARK_REACHED, MARK_NEAR, None}, (
                f"{driver_count} drivers over {round_count} rounds"
            )

    def test_the_totals_are_not_all_alike(self):
        records, _limit = self._sheet(20, 12)

        assert len({record.total for record in records}) >= 10

    @pytest.mark.parametrize(
        "cases", [_AT_DEFAULTS, _AT_2_3_4], ids=["default-penalties", "penalties-2-3-4"]
    )
    def test_every_case_chosen_is_one_the_cases_offer(self, cases):
        """Twenty drivers over twelve rounds, no reserve among them: every driver is given a
        choice, every round chosen is one run, and every case chosen is one of the cases handed,
        none of them a reserve's round distributed into a seat."""
        choices = self._choose(20, 12, cases)
        offered = {case.key: case for case in cases}

        assert sorted(choices.chosen) == list(range(1, 21))
        for key, rounds in choices.chosen.items():
            assert set(rounds) <= set(range(1, 13)), key
            for case in rounds.values():
                assert case in offered, key
                assert not offered[case].distributed, key

    @pytest.mark.parametrize(
        "cases", [_AT_DEFAULTS, _AT_2_3_4], ids=["default-penalties", "penalties-2-3-4"]
    )
    def test_no_round_confers_more_than_a_round_can(self, cases):
        """Twenty drivers over twelve rounds: every cell is the points of a case handed, and the
        most one full-time round confers (2 at the defaults, 5 at penalties of 2, 3 and 4) is
        drawn in at least one cell and exceeded in none."""
        records, _limit = self._sheet(20, 12, cases)
        values = {value for record in records for value in record.round_points.values()}

        assert values <= {case.points for case in cases}
        assert max(values) == _most_a_round_confers(cases)

    @pytest.mark.parametrize(
        "cases", [_AT_DEFAULTS, _AT_2_3_4], ids=["default-penalties", "penalties-2-3-4"]
    )
    def test_one_driver_stands_at_the_limit_holding_the_greatest_total_reached_in_the_last_round_run(
        self, cases
    ):
        """Attendance sanctions every driver at or over the limit, so the totals hold exactly one
        driver there, and nobody past it: that driver holds the greatest total and reaches the
        limit in the last round run, their cell there filled. Whom attendance would sanction is
        asked of attendance, not chosen here."""
        for driver_count, round_count in (
            (4, 1), (4, 2), (20, 1), (20, 2), (20, 12), (20, 24),
        ):
            records, limit = self._sheet(driver_count, round_count, cases)
            case = f"{driver_count} drivers over {round_count} rounds"

            reached = [record for record in records if record.total >= limit]
            assert len(reached) == 1, case
            (at_limit,) = reached
            assert at_limit.total == limit, case
            assert at_limit.total == max(record.total for record in records), case
            assert (at_limit.round_points.get(round_count) or 0) > 0, case

    @pytest.mark.parametrize(
        "cases, sat_out_rounds",
        [(_AT_DEFAULTS, range(2, 6)), (_AT_2_3_4, range(3, 6))],
        ids=["default-penalties", "penalties-2-3-4"],
    )
    def test_two_drivers_stand_level_two_points_short_of_the_limit(self, cases, sat_out_rounds):
        """Two drivers stand level two points short of the limit, carrying the approached mark,
        or one point short where the limit is two (a single round run at the defaults). Two
        points short is what the driver who sat out the first round can still reach over the
        rounds left, so in a field of four that driver is still drawn: after two to five rounds
        at the defaults, and after three to five at penalties of 2, 3 and 4, where eight points
        cannot be made in the one round left after two. One record holds cells but none for the
        first round."""
        for driver_count, round_count in (
            (4, 1), (4, 2), (20, 1), (20, 2), (20, 12), (20, 24),
        ):
            records, limit = self._sheet(driver_count, round_count, cases)
            case = f"{driver_count} drivers over {round_count} rounds"
            short = limit - 1 if limit == 2 else limit - 2

            level = [record for record in records if record.total == short]
            if limit == 2:
                assert len(level) >= 2, case
            else:
                assert len(level) == 2, case

        for round_count in sat_out_rounds:
            records, _limit = self._sheet(4, round_count, cases)
            case = f"4 drivers over {round_count} rounds"

            sat_out = [
                record for record in records
                if record.round_points and 1 not in record.round_points
            ]
            assert len(sat_out) == 1, case

    @pytest.mark.parametrize(
        "cases", [_AT_DEFAULTS, _AT_2_3_4], ids=["default-penalties", "penalties-2-3-4"]
    )
    def test_a_driver_sanctioned_at_an_earlier_round_reaches_the_limit_there_and_holds_nothing_after(
        self, cases
    ):
        """At a division's last round nobody is sanctioned, so the sheet shows a sanction standing
        from the latest round run before it: a field of twenty after 4 and after 12 rounds,
        *standing_through* naming the round before the last, and the limit the one the rounds
        before the last would set. Two drivers stand on the limit and nobody past it: one
        reaches it at that earlier round, their cell there filled, and holds no record after it,
        as a sacked driver called to no later round does; the other reaches it in the last round
        run, their cell there filled."""
        for round_count in (4, 12):
            standing_through = round_count - 1
            records, limit = self._sheet(
                20, round_count, cases, standing_through=standing_through
            )
            case = f"20 drivers over {round_count} rounds"

            assert limit == self._choose(20, round_count - 1, cases).limit, case
            reached = [record for record in records if record.total >= limit]
            assert len(reached) == 2, case
            assert all(record.total == limit for record in reached), case
            standing = [
                record for record in reached
                if all(ordinal <= standing_through for ordinal in record.round_points)
            ]
            assert len(standing) == 1, case
            assert (standing[0].round_points.get(standing_through) or 0) > 0, case
            (latest,) = [record for record in reached if record is not standing[0]]
            assert (latest.round_points.get(round_count) or 0) > 0, case

    def test_nobody_but_the_driver_on_the_limit_reaches_a_limit_of_one_point(self):
        """Penalties of nothing for no answer and one for absent and for a no-show make a round
        confer one point at most, so a single round run sets the limit at one. The one driver on
        the limit reaches it, and no driver of the band does beside them."""
        cases = _cases({
            "answered_raced": (0, False, False),
            "no_answer_raced": (0, False, False),
            "no_answer_absent": (1, False, False),
            "no_show": (1, False, False),
            "declined_absent": (1, False, False),
            "tentative_absent": (1, False, False),
            "pardoned": (0, True, False),
            "reserve_raced": (0, False, True),
            "reserve_no_show": (1, False, True),
        })
        for driver_count in (4, 5, 8, 20):
            records, limit = self._sheet(driver_count, 1, cases)

            assert limit == 1, driver_count
            assert [record.total for record in records if record.total >= limit] == [1], driver_count

    def test_one_driver_holds_nothing_at_all(self):
        records, _limit = self._sheet(20, 12)

        assert any(not record.round_points for record in records)

    @pytest.mark.parametrize(
        "cases", [_AT_DEFAULTS, _AT_2_3_4], ids=["default-penalties", "penalties-2-3-4"]
    )
    def test_one_band_driver_has_a_round_a_pardon_waived_in_full(self, cases):
        """A sheet shows a round a pardon waived in full as an empty cell, so the preview draws
        one. Twenty drivers over twelve rounds: exactly one driver has one round chosen as a
        round a pardon waived in full, and that driver is one of the band below the marks: they
        hold a record for the first round (they did not sit it out), and their total stands
        below the two drivers level short of the limit. A field of four has no such driver (one
        holds nothing, two stand level short and one on the limit), so no pardon is drawn."""
        pardoned = {case.key for case in cases if case.pardoned}

        choices = self._choose(20, 12, cases)
        records = {
            record.key: record for record in self._scored(choices.chosen, cases)
        }
        short = choices.limit - 2
        waived = [
            (key, ordinal)
            for key, rounds in choices.chosen.items()
            for ordinal, case in rounds.items()
            if case in pardoned
        ]
        assert len(waived) == 1
        ((key, _ordinal),) = waived
        assert 1 in records[key].round_points
        assert records[key].total < short

        small = self._choose(4, 12, cases)
        assert not [
            case for rounds in small.chosen.values() for case in rounds.values()
            if case in pardoned
        ]

    @pytest.mark.parametrize(
        "cases, distributed_case",
        [
            pytest.param(_AT_DEFAULTS, "reserve_no_show", id="default-penalties"),
            pytest.param(_AT_2_3_4, "reserve_no_show", id="penalties-2-3-4"),
            pytest.param(_AT_2_3_0, "reserve_raced", id="no-show-penalty-nought"),
        ],
    )
    def test_one_reserve_is_distributed_into_the_latest_round_run_and_holds_nothing_before(
        self, cases, distributed_case
    ):
        """A posted sheet lists a reserve from the round they were first distributed into, and
        never one who was not, so the preview draws one. Twenty drivers in the order the preview
        fields them, drivers 18 and 19 of the reserve team between the named teams' drivers and
        the driver on the limit, over one, two and twelve rounds run: driver 18, the first reserve
        in that order, holds the latest round run alone, chosen as a reserve's round distributed
        into a seat, a no-show where that penalty confers a point and raced where it is nought,
        its points below the limit; driver 19 holds no round at all; and nobody else holds a
        reserve's round."""
        points = {case.key: case.points for case in cases}
        distributed = {case.key for case in cases if case.distributed}

        for round_count in (1, 2, 12):
            choices = self._choose(20, round_count, cases, reserves=frozenset({18, 19}))
            case = f"20 drivers over {round_count} rounds"

            assert dict(choices.chosen[18]) == {round_count: distributed_case}, case
            assert points[distributed_case] < choices.limit, case
            assert not choices.chosen.get(19), case
            assert [
                key for key, rounds in choices.chosen.items()
                if set(rounds.values()) & distributed
            ] == [18], case

    def test_a_target_the_penalties_cannot_make_falls_to_the_greatest_they_can(self):
        """Penalties of nothing for no answer, 3 for absent and 3 for a no-show make every round
        that confers anything confer 3, so totals go up in threes. Over three rounds run the limit
        is 9, and two points short of it, 7, cannot be made: the pair stand level on 6, the
        greatest total below the limit those penalties make, three short and so with no
        approaching mark. In a field of four exactly two drivers hold 6; in a field of twenty at
        least two do and nobody holds 7 or 8; in both, the driver on the limit alone holds 9."""
        from leaguebot.image.services.aspects.image_attendance_service import MARK_REACHED

        for driver_count in (4, 20):
            records, limit = self._sheet(driver_count, 3, _AT_0_3_3)
            case = f"{driver_count} drivers over 3 rounds"
            totals = [record.total for record in records]

            assert limit == 9, case
            assert [total for total in totals if total >= limit] == [9], case
            assert not [total for total in totals if 6 < total < limit], case
            if driver_count == 4:
                assert totals.count(6) == 2, case
            else:
                assert totals.count(6) >= 2, case
            assert self._marks(records, limit) == {MARK_REACHED, None}, case

    @pytest.mark.parametrize(
        "cases, limits",
        [(_AT_DEFAULTS, (2, 4, 10)), (_AT_2_3_4, (5, 10, 10))],
        ids=["default-penalties", "penalties-2-3-4"],
    )
    def test_the_limit_falls_to_what_the_rounds_run_can_confer(self, cases, limits):
        """Ten points over one round run would leave every row unmarked, so the limit is the most
        one full-time round confers times the rounds run, and no more than ten: at the defaults,
        2 after one round, 4 after two and 10 after twelve; at penalties of 2, 3 and 4, where a
        round confers up to 5, 5 after one round, 10 after two and 10 after twelve."""
        assert tuple(
            self._choose(20, round_count, cases).limit for round_count in (1, 2, 12)
        ) == limits

    def test_the_records_are_the_same_on_every_invocation(self):
        """A manager comparing two drawings needs the same numbers in both: the same limit and
        the same case chosen for every driver's every round, twenty drivers over twelve rounds."""
        first = self._choose(20, 12, _AT_DEFAULTS)
        second = self._choose(20, 12, _AT_DEFAULTS)

        assert first.limit == second.limit
        assert {key: dict(rounds) for key, rounds in first.chosen.items()} == {
            key: dict(rounds) for key, rounds in second.chosen.items()
        }


class TestFabricatedTyreCompounds:
    """FR-031's reasoning, applied to the tyres: every icon judged in one picture.

    A preview exists so a manager can see how their template handles what the bot will
    actually draw. The compounds became a closed set the module ships at Constitution
    v7.8.0, so all five are now the bot's own artwork — and a compound the fabrication
    never deals is a compound a manager never sees before a real round draws it.
    """

    @staticmethod
    def _drivers(count: int):
        from types import SimpleNamespace

        return [
            SimpleNamespace(key=n, team_name="Team", seat_number=1)
            for n in range(1, count + 1)
        ]

    def _tyres(self, count: int):
        from leaguebot.image.services.preview.image_preview_data import fabricate_qualifying_rows

        rows = fabricate_qualifying_rows(self._drivers(count), {"Team": 900}, {}, sources=_SOURCES)
        return [row.tyre for row in rows]

    def test_all_five_compounds_are_drawn_on_a_field_of_six(self):
        """Six, because one row records none — the smallest field that can show them all.

        Dealt in turn rather than keyed on the position, which would skip whichever
        compounds no position happened to land on.
        """
        from leaguebot.results.utils.tyre_compound import TYRE_COMPOUNDS

        assert set(self._tyres(6)) == {None, *TYRE_COMPOUNDS}

    def test_one_row_records_no_compound_at_all(self):
        """The absent-datum case is drawn beside the five, being a state of its own.

        A qualifying submission does not oblige a tyre, and the field is declared
        `fallback_when_absent`, so a template is judged on how it draws that too.
        """
        assert self._tyres(6).count(None) == 1

    def test_every_compound_dealt_is_one_the_vocabulary_admits(self):
        """A fabricated value outside the set would draw the placeholder in a preview and
        so misreport the template a manager is judging."""
        from leaguebot.results.utils.tyre_compound import TYRE_COMPOUNDS

        assert {t for t in self._tyres(20) if t is not None} <= set(TYRE_COMPOUNDS)

    def test_a_field_too_small_to_show_them_all_still_deals_without_repeating(self):
        dealt = [t for t in self._tyres(4) if t is not None]
        assert len(dealt) == len(set(dealt))
