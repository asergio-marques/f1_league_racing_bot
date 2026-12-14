"""Tests for verdict_announcement_service: the penalty wording, the repair hint, the round's
label, and whether a round's banner stands last in its division's verdicts channel. The
sanction's card and its banner are posted by queued jobs (#439, slice 6b), pinned in
tests/attendance/test_attendance_sync.py."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.services.review.verdict_announcement_service import (
    describe_penalty,
    translate_penalty,
)


# ---------------------------------------------------------------------------
# translate_penalty
# ---------------------------------------------------------------------------

class TestTranslatePenalty:
    @pytest.mark.parametrize(
        "typed, expected",
        [
            pytest.param("+5s", "5 seconds added", id="positive_with_sign_and_s"),
            pytest.param("5s", "5 seconds added", id="positive_no_sign_with_s"),
            pytest.param("5", "5 seconds added", id="positive_no_sign_no_s"),
            pytest.param("-3s", "3 seconds removed", id="negative_with_s"),
            pytest.param("-10", "10 seconds removed", id="negative_no_s"),
            pytest.param("DSQ", "Disqualified", id="dsq_uppercase"),
            pytest.param("dsq", "Disqualified", id="dsq_lowercase"),
            pytest.param("Dsq", "Disqualified", id="dsq_mixed_case"),
            pytest.param("  DSQ  ", "Disqualified", id="dsq_with_whitespace"),
            pytest.param("+30s", "30 seconds added", id="large_penalty"),
            pytest.param("-1s", "1 seconds removed", id="single_second_removed"),
        ],
    )
    def test_the_typed_value_is_worded(self, typed, expected):
        assert translate_penalty(typed) == expected

    @pytest.mark.parametrize("typed", ["NFA", "nfa", "  Nfa  "])
    def test_no_further_action_says_no_penalty_follows(self, typed):
        assert translate_penalty(typed) == NO_FURTHER_ACTION


#: What a cleared driver's verdict reads, in the announcement and on the graphic alike
#: (decided 2026-09-24, #138).
NO_FURTHER_ACTION = "No further action"


def test_no_further_action_is_described_as_no_penalty_and_never_as_a_disqualification():
    """It carries no seconds, as a disqualification does — and a record with no seconds was
    read as one, so it has to be recognised before that fallback is reached (#138)."""
    assert describe_penalty("NFA", None) == NO_FURTHER_ACTION


def test_a_disqualification_is_still_described_as_one():
    assert describe_penalty("DSQ", None) == "Disqualified"


@pytest.mark.parametrize(
    ("penalty_type", "seconds", "expected"),
    [
        ("TIME_PENALTY", 5, "5 seconds added"),
        ("TIME_PENALTY", 12, "12 seconds added"),
        ("TIME_PENALTY", -3, "3 seconds removed"),
        ("TIME_PENALTY", None, "Disqualified"),
    ],
)
def test_a_positive_magnitude_adds_and_a_negative_one_removes(penalty_type, seconds, expected):
    """Confirmed by the author on 2026-08-14: positive adds, negative removes. The graphic
    draws this wording as the announcement carries it (XIV.7's one rendering)."""
    assert describe_penalty(penalty_type, seconds) == expected


def test_a_round_label_names_the_round_as_a_league_numbers_it():
    from leaguebot.results.services.review.verdict_announcement_service import _round_label

    assert _round_label(SimpleNamespace(round_number=3, division_name="Pro")) == "Round 3 (Pro)"


def test_a_round_label_without_a_round_number_says_the_round():
    from leaguebot.results.services.review.verdict_announcement_service import _round_label

    assert _round_label(SimpleNamespace()) == "The round"
    assert _round_label(SimpleNamespace(round_number="not a number")) == "The round"


# ---------------------------------------------------------------------------
# Whether a round's banner stands last (#759)
# ---------------------------------------------------------------------------

#: The division's verdicts channel, and one it used before.
VERDICTS, OLD_VERDICTS = 704, 799

#: Each case: the banners recorded, oldest first, as (round number, channel, message id), and
#: whether round 2's banner then stands last. Message ids of differing length are compared as
#: numbers, never as text.
STANDING = [
    pytest.param([], False, id="no-banner"),
    pytest.param([(1, VERDICTS, 900), (2, VERDICTS, 1000)], True,
                 id="its-banner-is-the-latest"),
    pytest.param([(2, VERDICTS, 900), (1, VERDICTS, 1000)], False,
                 id="another-round-s-banner-came-later"),
    pytest.param([(2, VERDICTS, 900), (1, OLD_VERDICTS, 1000)], True,
                 id="a-later-banner-stands-in-another-channel"),
    pytest.param([(1, VERDICTS, 900), (2, OLD_VERDICTS, 1000)], False,
                 id="its-banner-is-in-a-channel-no-longer-used"),
    pytest.param([(2, VERDICTS, 900), (1, VERDICTS, 950), (2, VERDICTS, 1000)], True,
                 id="its-newer-banner-stands-last"),
]


@pytest.mark.xfail(strict=True, reason="#759: no check of whether a round's banner stands last")
@pytest.mark.parametrize("banners, stands_last", STANDING)
async def test_a_round_s_banner_stands_last_only_where_no_later_banner_stands_in_its_channel(
    tmp_path, banners, stands_last,
):
    """Pro, of season 1, posts its verdicts in channel 704, and used 799 before; its rounds 1 and
    2 are final. The banners of *banners* are recorded, in that order. Round 2's banner stands
    last only where its latest banner is in 704 and no banner recorded in 704 has a larger
    message id, judged from the records alone."""
    from leaguebot.results.services.review.verdict_announcement_service import (
        _round_banner_stands_last_on,
    )

    path = str(tmp_path / "banners.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status, stage) "
            "VALUES (1, 1, '2026-01-01', 'ACTIVE', 'ONGOING')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (11, 1, 'Pro', 1, 555)"
        )
        for number in (1, 2):
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                "scheduled_at, status) VALUES (?, 11, ?, 'NORMAL', 'Silverstone', ?, 'FINAL')",
                (number, number, f"2026-09-0{number}T18:00:00+00:00"),
            )
        await db.execute(
            "INSERT INTO division_results_config (division_id, reserves_in_standings, "
            "penalty_channel_id) VALUES (11, 1, ?)",
            (str(VERDICTS),),
        )
        for number, channel, message in banners:
            await db.execute(
                "INSERT INTO verdict_banner_messages (round_id, channel_id, message_id, "
                "posted_at) VALUES (?, ?, ?, '2026-09-10T12:00:00+00:00')",
                (number, str(channel), str(message)),
            )
        await db.commit()

        assert await _round_banner_stands_last_on(db, 2) is stands_last
