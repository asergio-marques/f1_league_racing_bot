"""Attendance's share of what the image module's previews draw
(``attendance/services/hooks/preview_sources.py``).

A preview orders its fabricated rows by attendance's own rule rather than by one of the image
module's: a graphic works out no ordering (image spec, What a graphic works out).
"""
from __future__ import annotations

import os

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations

_CASES_UNBUILT = "#840: attendance does not yet hand the previews the cases a round is scored by"
_SCORING_UNBUILT = "#840: attendance does not yet score the cases a preview chooses"


async def _league(tmp_path, stored: tuple[int, int, int] | None, *, on: bool = True) -> str:
    """A migrated database whose attendance configuration holds the no-RSVP, absent and no-show
    penalties *stored*, the module on or off as *on*, or no configuration at all where *stored*
    is None."""
    db_path = os.path.join(str(tmp_path), "preview_sources.db")
    await run_migrations(db_path)
    if stored is not None:
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO attendance_config "
                "(id, module_enabled, no_rsvp_penalty, absent_penalty, no_show_penalty) "
                "VALUES (1, ?, ?, ?, ?)",
                (int(on), *stored),
            )
            await db.commit()
    return db_path


def test_the_previews_are_handed_the_sheet_s_order(tmp_path):
    """Three drivers: Zoe (1) of Apex on 2 points, Mike (2) of Bravo on 9 and Alice (3) of Bravo
    on 2. The previews are handed them as the textual sheet after a round lists them: Mike
    first, on the most points, then Zoe before Alice, level on 2 and ordered by the standings'
    final tiebreak, team first, rather than by name."""
    from leaguebot.attendance.services.hooks.preview_sources import AttendancePreviewSources

    sources = AttendancePreviewSources(str(tmp_path / "unused.db"))

    order = sources.attendance_sheet_order(
        {1: 2, 2: 9, 3: 2},
        {1: (0, "Apex"), 2: (0, "Bravo"), 3: (0, "Bravo")},
        {1: "Zoe", 2: "Mike", 3: "Alice"},
    )

    assert order == [2, 1, 3]


_SACK_TOTALS = {1: 10, 2: 9, 3: 12}


@pytest.mark.parametrize(
    "totals, reserves, autoreserve, autosack, round_number, live, owed, judged",
    [
        pytest.param(
            _SACK_TOTALS, {3}, None, 10, 2, {1, 2, 3, 4},
            {1: "AUTOSACK", 3: "AUTOSACK"}, True, id="auto-sack-mid-season",
        ),
        pytest.param(
            {1: 6, 2: 7}, {2}, 6, None, 2, {1, 2, 3, 4},
            {1: "AUTORESERVE"}, True, id="auto-reserve-passes-over-a-reserve",
        ),
        pytest.param(
            _SACK_TOTALS, {3}, None, 10, 4, {1, 2, 3, 4}, {}, False, id="last-round",
        ),
        pytest.param(
            _SACK_TOTALS, {3}, None, 10, 3, {1, 2, 3}, {}, False,
            id="last-round-the-rest-cancelled",
        ),
        pytest.param(
            _SACK_TOTALS, {3}, None, 10, 2, {1, 3, 4}, {}, False, id="round-cancelled",
        ),
    ],
)
def test_the_previews_are_handed_the_sanctions_attendance_s_rule_owes(
    tmp_path, totals, reserves, autoreserve, autosack, round_number, live, owed, judged
):
    """The previews ask attendance whom its rule sanctions after a round, rather than decide
    it themselves. Mid-season (round 2 of 4, auto-sack at 10): Zoe (1) on 10 and Alice (3) on
    12, a reserve, are both owed the auto-sack, Mike (2) on 9 nothing. With only the auto-
    reserve at 6, Zoe on 6 is owed it and Mike on 7, already a reserve, is passed over. Nobody
    is owed anything after the division's last round (round 4 of 4, or round 3 with round 4
    cancelled), nor after a round that was itself cancelled, and attendance says so of the
    round as well."""
    from leaguebot.attendance.services.hooks.preview_sources import AttendancePreviewSources

    sources = AttendancePreviewSources(str(tmp_path / "unused.db"))

    assert sources.attendance_sanctions(
        totals, reserves,
        autoreserve_threshold=autoreserve, autosack_threshold=autosack,
        round_number=round_number, live_round_numbers=live,
    ) == owed
    assert sources.attendance_sanctions_judged_at(round_number, live) is judged


#: The cases a round can go at penalties of 2, 3 and 4, by key: (points, pardoned, distributed).
_AT_2_3_4 = {
    "answered_raced": (0, False, False),
    "no_answer_raced": (2, False, False),
    "no_answer_absent": (5, False, False),
    "no_show": (4, False, False),
    "declined_absent": (3, False, False),
    "tentative_absent": (3, False, False),
    "pardoned": (0, True, False),
    "reserve_raced": (0, False, True),
    "reserve_no_show": (4, False, True),
}

#: The same at the module's defaults, 1, 1 and 1.
_AT_DEFAULTS = {
    "answered_raced": (0, False, False),
    "no_answer_raced": (1, False, False),
    "no_answer_absent": (2, False, False),
    "no_show": (1, False, False),
    "declined_absent": (1, False, False),
    "tentative_absent": (1, False, False),
    "pardoned": (0, True, False),
    "reserve_raced": (0, False, True),
    "reserve_no_show": (1, False, True),
}


@pytest.mark.xfail(strict=True, reason=_CASES_UNBUILT)
@pytest.mark.parametrize(
    "stored, on, cases, waived_no_show",
    [
        pytest.param((2, 3, 4), True, _AT_2_3_4, False, id="stored"),
        pytest.param(None, True, _AT_DEFAULTS, False, id="none-stored"),
        pytest.param((2, 3, 4), False, _AT_2_3_4, False, id="stored-while-off"),
        pytest.param(
            (0, 0, 3), True,
            {
                "answered_raced": (0, False, False),
                "no_answer_raced": (0, False, False),
                "no_answer_absent": (0, False, False),
                "no_show": (3, False, False),
                "declined_absent": (0, False, False),
                "tentative_absent": (0, False, False),
                "pardoned": (0, True, False),
                "reserve_raced": (0, False, True),
                "reserve_no_show": (3, False, True),
            },
            True,
            id="only-the-no-show-stored",
        ),
        pytest.param(
            (0, 0, 0), True, _AT_DEFAULTS, False, id="noughts-fall-back-to-the-defaults"
        ),
    ],
)
async def test_the_previews_are_handed_the_cases_a_round_is_scored_by_at_the_league_s_penalties(
    tmp_path, stored, on, cases, waived_no_show
):
    """The previews ask attendance how a driver's round can go and what each way scores, rather
    than invent the figures. With no-RSVP, absent and no-show penalties of 2, 3 and 4: answered
    and raced 0; no answer but raced 2; no answer and absent 5; answered and absent, a no-show,
    4; declined or tentative and absent 3; a round a pardon waived in full 0, marked pardoned; a
    reserve distributed into a seat 0 where they raced and 4 where they did not show, both
    marked distributed. The same with the module off. With nothing stored, the figures at the
    defaults, 1, 1 and 1. With only a no-show penalty of 3, the pardoned round is the waived
    no-show and the most a full-time round confers is 3: the driver accepted, did not attend and
    had the no-show pardon. With every penalty nought, which would confer nothing, the figures at
    the defaults again, so that every mark is drawn."""
    from leaguebot.attendance.models.attendance import CheckInAnswer, PardonType
    from leaguebot.attendance.services.hooks.preview_sources import AttendancePreviewSources

    sources = AttendancePreviewSources(await _league(tmp_path, stored, on=on))

    handed = await sources.attendance_cases()

    assert {case.key: (case.points, case.pardoned, case.distributed) for case in handed} == cases
    if waived_no_show:
        (pardoned,) = [case for case in handed if case.key == "pardoned"]
        assert pardoned.rsvp == CheckInAnswer.ACCEPTED
        assert not pardoned.attended
        assert set(pardoned.pardons) == {PardonType.NO_SHOW}


@pytest.mark.xfail(strict=True, reason=_SCORING_UNBUILT)
@pytest.mark.parametrize(
    "stored, chosen, scored",
    [
        pytest.param(
            (2, 3, 4),
            {
                1: {3: "no_show", 1: "no_answer_absent", 2: "pardoned"},
                2: {3: "reserve_no_show"},
            },
            {
                1: ({1: 5, 2: 0, 3: 4}, {1: 5, 2: 5, 3: 9}),
                2: ({3: 4}, {3: 4}),
            },
            id="stored",
        ),
        pytest.param(
            (0, 0, 0),
            {1: {1: "no_answer_absent"}},
            {1: ({1: 2}, {1: 2})},
            id="noughts-fall-back-to-the-defaults",
        ),
    ],
)
async def test_the_previews_are_handed_each_driver_s_cells_and_running_totals_by_attendance_s_rule(
    tmp_path, stored, chosen, scored
):
    """A preview hands attendance the case it chose for each driver's rounds, and attendance
    scores them. With penalties of 2, 3 and 4, driver 1 chose no answer and absent in round 1, a
    round a pardon waived in full in round 2 and a no-show in round 3 (handed out of order): the
    cells read 5, 0 and 4 and the running totals 5, 5 and 9, folded in round order. Driver 2, a
    reserve distributed into round 3 alone who did not show, holds the one cell, 4, and a total
    of 4, and no record before it. With every penalty nought, driver 1's no answer and absent
    scores 2 at the defaults."""
    from leaguebot.attendance.services.hooks.preview_sources import AttendancePreviewSources

    sources = AttendancePreviewSources(await _league(tmp_path, stored))

    assert await sources.attendance_scored(chosen) == scored
