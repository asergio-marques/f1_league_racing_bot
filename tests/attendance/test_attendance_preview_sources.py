"""Attendance's share of what the image module's previews draw
(``attendance/services/hooks/preview_sources.py``).

A preview orders its fabricated rows by attendance's own rule rather than by one of the image
module's: a graphic works out no ordering (image spec, What a graphic works out).
"""
from __future__ import annotations

import pytest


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
@pytest.mark.xfail(
    strict=True,
    reason="#840: attendance does not yet hand the previews the sanctions its rule owes",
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
