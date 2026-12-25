"""The six-field row validators the result submission wizard reads.

Issue #208. `validate_qualifying_row` and `validate_race_row` — the eight-field forms a league
pastes in bulk — already have cover. Their six-field wizard counterparts,
`_validate_qualifying_row_wizard` and `_validate_race_row_wizard`, did not, and they are what a
league manager actually types a round's results into.

**They are the boundary between a league's typing and its championship.** Everything downstream
— the points, the standings, the graphics, the attendance record — is computed from whatever
these accept, so a row admitted wrongly is a wrong championship, and nothing later re-checks it.

**A refusal returns a string rather than raising**, and the string is shown to the manager
verbatim. So every refusal is asserted to quote the offending field back: a manager pasting
twenty rows needs to know which one, and "invalid input" for a twenty-row block is no help at
all. The tests read the message, not just the fact of refusal.

**The first row is special in a race and in qualifying alike, for different reasons.** First
place has no gap to quote and no delta to be behind, so a race's leading row must give an
absolute time — a delta there would be a gap to nobody — while a qualifying leader's gap field
is simply not checked. `test_the_leading_race_row_must_give_an_absolute_time` and
`test_a_qualifying_leader_s_gap_is_not_checked` sit on the two halves.

**A retirement is not asked for a lap, but what it gives is read.** A driver who did not start
has no fastest lap and no time, so a `DNS`, `DNF` or `DSQ` row may give `N/A`; but a lap it does
give must be a time the bot can read, as a finisher's must, or the row is refused (#769).

The tyre compound's rules are pinned with the closed set in `test_result_submission_service.py`.
"""
from __future__ import annotations

import pytest

from leaguebot.results.services.submission.paste_reading import (
    _validate_qualifying_row_wizard,
    _validate_race_row_wizard,
)

DRIVER = "<@4242>"
TEAM = "<@&5353>"


def _qualifying(
    position: str = "1",
    driver: str = DRIVER,
    team: str = TEAM,
    best_lap: str = "1:23.456",
    gap: str = "N/A",
) -> str:
    return f"{position}, {driver}, {team}, Soft, {best_lap}, {gap}"


def _race(
    position: str = "1",
    driver: str = DRIVER,
    team: str = TEAM,
    total_time: str = "1:23:45.678",
    fastest_lap: str = "1:23.456",
    penalties: str = "N/A",
) -> str:
    return f"{position}, {driver}, {team}, {total_time}, {fastest_lap}, {penalties}"


def _refused(result) -> bool:
    return isinstance(result, str)


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "validator,line",
    [
        (_validate_qualifying_row_wizard, "1, <@1>, <@&2>, Soft"),
        (_validate_qualifying_row_wizard, "1, <@1>, <@&2>, Soft, 1:23.456, N/A, extra"),
    ],
    ids=["too-few", "too-many"],
)
def test_a_qualifying_row_must_have_six_fields(validator, line):
    """The count is quoted back, because a manager pasting twenty rows needs to know which
    one and by how much."""
    result = validator(line)

    assert _refused(result)
    assert "6 comma-separated fields" in result


def test_a_race_row_must_have_six_fields():
    result = _validate_race_row_wizard("1, <@1>, <@&2>", is_first=True)

    assert _refused(result)
    assert "6 comma-separated fields" in result


def test_surrounding_whitespace_is_forgiven():
    """A pasted block carries it, and refusing over spacing would refuse most real input."""
    result = _validate_qualifying_row_wizard(
        "  1 ,  <@4242> ,  <@&5353> , Soft , 1:23.456 , N/A  "
    )

    assert not _refused(result)
    assert result.position == 1


# ---------------------------------------------------------------------------
# Position, driver and team
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "position",
    [
        "0x",
        "first",
        "abc",
        "-1",
        "1.5",
        "",
        pytest.param(
            "²",
            marks=pytest.mark.xfail(
                strict=True, reason="#975: a superscript position is raised on, not refused"
            ),
        ),
    ],
)
def test_a_position_that_is_not_a_whole_number_is_refused(position):
    """A superscript digit is refused like the rest: `isdigit` accepts it and `int` does not, so
    a raise here would fail the turn and stop the channel's queue."""
    result = _validate_qualifying_row_wizard(_qualifying(position=position))

    assert result == f"Position must be a positive integer, got `{position}`"


@pytest.mark.xfail(strict=True, reason="#975: a superscript position is raised on, not refused")
def test_a_race_position_typed_as_a_superscript_is_refused():
    """The race validator tests the position for itself, so the qualifying test does not cover
    it."""
    result = _validate_race_row_wizard(_race(position="²"), is_first=False)

    assert result == "Position must be a positive integer, got `²`"


@pytest.mark.parametrize("driver", ["Liam", "notamention", "4242", "<@&4242>", ""])
def test_a_driver_that_is_not_a_member_mention_is_refused(driver):
    """A role mention where a member should be is the mistake this catches — the two look
    almost identical and a role would silently become a driver id."""
    result = _validate_qualifying_row_wizard(_qualifying(driver=driver))

    assert _refused(result)
    assert "Driver" in result
    assert "Discord member mention" in result


def test_an_empty_team_is_refused():
    result = _validate_qualifying_row_wizard(_qualifying(team=""))

    assert _refused(result)
    assert "Team" in result


@pytest.mark.parametrize("team", ["Alpha", "<@5353>"])
def test_a_team_that_is_not_a_role_mention_is_carried_as_typed(team):
    """A team may be typed by its shorthand (#381), and which team a text names is the
    division's business: `validate_submission_block` resolves it, and refuses what names none,
    `<@5353>` included."""
    result = _validate_qualifying_row_wizard(_qualifying(team=team))

    assert result.team_typed == team
    assert result.team_role_id is None


def test_a_valid_row_carries_the_ids_through():
    result = _validate_qualifying_row_wizard(_qualifying())

    assert result.driver_user_id == 4242
    assert result.team_role_id == 5353


# ---------------------------------------------------------------------------
# Qualifying times
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("best_lap", ["quick", "badtime"])
def test_a_qualifying_best_lap_must_be_a_time(best_lap):
    result = _validate_qualifying_row_wizard(_qualifying(best_lap=best_lap))

    assert _refused(result)
    assert "Best Lap" in result


@pytest.mark.parametrize("outcome", ["DNS", "DNF", "DSQ", "dnf"])
def test_a_retirement_may_stand_in_for_a_qualifying_time(outcome):
    """A driver who did not set a lap has no lap to give."""
    result = _validate_qualifying_row_wizard(_qualifying(best_lap=outcome))

    assert not _refused(result)


@pytest.mark.parametrize("gap", ["anything", "WHATEVER_IGNORED"])
def test_a_qualifying_leader_s_gap_is_not_checked(gap):
    """First place has nobody to be behind, so whatever sits in the field is ignored
    rather than refused — a league writing "—" or "Pole" there is not wrong."""
    result = _validate_qualifying_row_wizard(_qualifying(position="1", gap=gap))

    assert not _refused(result)


@pytest.mark.parametrize("gap", ["miles", "INVALID"])
def test_a_following_driver_s_gap_must_be_a_delta_a_time_or_absent(gap):
    result = _validate_qualifying_row_wizard(_qualifying(position="2", gap=gap))

    assert _refused(result)
    assert "Gap" in result


@pytest.mark.parametrize("gap", ["+0:01.234", "1:23.456", "N/A"])
def test_the_three_acceptable_gap_forms(gap):
    result = _validate_qualifying_row_wizard(_qualifying(position="2", gap=gap))

    assert not _refused(result)


# ---------------------------------------------------------------------------
# Race times
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("total_time", ["+0:01.234", "+0:00.000"])
def test_the_leading_race_row_must_give_an_absolute_time(total_time):
    """A delta in first place would be a gap to nobody, a zero one included, and every
    following driver's gap is computed from this one."""
    result = _validate_race_row_wizard(_race(total_time=total_time), is_first=True)

    assert _refused(result)
    assert "absolute time" in result


@pytest.mark.parametrize(
    "total_time", ["+0:01.234", "1:23:45.678", "1 Lap", "2 Laps", "DNF", "DSQ", "DNS"]
)
def test_a_following_race_row_accepts_every_way_of_being_behind(total_time):
    """A delta, an absolute time, a lap gap, or a retirement — all four are real outcomes
    and refusing any of them would refuse a real race."""
    result = _validate_race_row_wizard(_race(position="2", total_time=total_time), is_first=False)

    assert not _refused(result)


def test_a_following_race_row_refuses_anything_else():
    result = _validate_race_row_wizard(_race(position="2", total_time="ages"), is_first=False)

    assert _refused(result)
    assert "Total Time" in result


def _retired(outcome: str, fastest_lap: str):
    """A row's arguments for P2 retired with *outcome*, giving *fastest_lap*."""
    return (_race(position="2", total_time=outcome, fastest_lap=fastest_lap), False)


@pytest.mark.parametrize(
    ("row", "is_first", "fastest_lap"),
    [
        pytest.param(_race(fastest_lap="quick"), True, "quick", id="finisher-quick"),
    ]
    + [
        pytest.param(
            *_retired(outcome, lap), lap, id=f"{outcome.lower()}-{name}",
        )
        for outcome in ("DNF", "DNS", "DSQ")
        for lap, name in (("1:23.4", "tenth"), ("abc", "abc"), ("—", "dash"))
    ],
)
def test_a_race_fastest_lap_must_be_a_time_or_absent(row, is_first, fastest_lap):
    """A finisher's row, or a DNF, DNS or DSQ row at P2, gives a Fastest Lap that is neither a
    time the bot reads nor N/A: "quick", a time to a tenth ("1:23.4"), "abc" or a dash. The row
    is refused, and the refusal names the Fastest Lap and quotes the cell back (results spec
    :352, :356; #769)."""
    result = _validate_race_row_wizard(row, is_first=is_first)

    assert _refused(result)
    assert "Fastest Lap" in result
    assert f"`{fastest_lap}`" in result


@pytest.mark.parametrize(
    ("row", "is_first"),
    [
        pytest.param(_race(fastest_lap="1:23.456"), True, id="finisher-time"),
        pytest.param(_race(fastest_lap="N/A"), True, id="finisher-n/a"),
        pytest.param(_race(fastest_lap="n/a"), True, id="finisher-lower-n/a"),
        pytest.param(*_retired("DNF", "1:23.456"), id="dnf-time"),
        pytest.param(*_retired("DNS", "1:23.456"), id="dns-time"),
        pytest.param(*_retired("DSQ", "1:23.456"), id="dsq-time"),
    ],
)
def test_the_two_acceptable_fastest_lap_forms(row, is_first):
    """A finisher's row gives a time or N/A, and a DNF, DNS or DSQ row at P2 gives a real time:
    the row is accepted. A retirement's N/A is pinned in `test_result_submission_service.py`."""
    result = _validate_race_row_wizard(row, is_first=is_first)

    assert not _refused(result)


def test_time_penalties_must_be_a_time_or_absent():
    result = _validate_race_row_wizard(_race(penalties="five seconds"), is_first=True)

    assert _refused(result)
    assert "Time Penalties" in result


@pytest.mark.parametrize("penalties", ["5.000", "0:05.000", "N/A"])
def test_the_acceptable_penalty_forms(penalties):
    result = _validate_race_row_wizard(_race(penalties=penalties), is_first=True)

    assert not _refused(result)


# ---------------------------------------------------------------------------
# What a wizard row leaves for later
# ---------------------------------------------------------------------------


def test_a_parsed_row_carries_no_later_penalty_at_all():
    """The six-field form is typed before any penalty is reviewed, and post-race and appeal
    penalties are applied by the review stages as records with a justification and an author.
    A parsed row has no field for them, so nothing typed can reach them (#345)."""
    qualifying = _validate_qualifying_row_wizard(_qualifying())
    race = _validate_race_row_wizard(_race(), is_first=True)

    for row in (qualifying, race):
        assert not hasattr(row, "postrace_penalty")
        assert not hasattr(row, "appeal_penalty")


@pytest.mark.parametrize("outcome", ["DNS", "DNF", "DSQ"])
def test_the_outcome_is_derived_from_the_time_field(outcome):
    """The manager types the retirement once, in the time field, rather than repeating it
    in a column of its own — so the two can never disagree."""
    race = _validate_race_row_wizard(
        _race(position="2", total_time=outcome), is_first=False
    )

    assert race.outcome.upper().endswith(outcome)
