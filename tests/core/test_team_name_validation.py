"""Unit tests for team-name validation — T026, T027.

A lineup template addresses a team's block by the **normalised** team name
(Constitution XIV.11), and that form must serve as an XML `@id`. Principle IX therefore
constrains the name at the moment it is set — and does so **whether or not the image
module is enabled** (FR-012), which is the point most of these tests exist to pin.

Covers the four rejection rules, the two deliberate exemptions, and the ten shipped
default team names surviving all of it.
"""
from __future__ import annotations

import pytest

from leaguebot.core.services.drivers.team_service import validate_full_name, validate_team_name


# ── Rule 1: non-empty, trimmed and normalised ─────────────────────────────


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_an_empty_name_is_refused(name):
    assert validate_team_name(name) is not None


@pytest.mark.parametrize("name", ["!!!", "---", "()", "  @#$  "])
def test_a_name_normalising_to_nothing_is_refused(name):
    problem = validate_team_name(name)
    assert problem is not None
    assert "letter or digit" in problem


# ── Withdrawn: the name had to begin with a letter ────────────────────────


@pytest.mark.parametrize("name", ["2 Fast", "9ers", "1000 Miles", "  7 Racing"])
def test_a_name_beginning_with_a_digit_is_admitted(name):
    """047 FR-031. The rule held only while the normalised form was an XML `@id`.

    It names a **file** now — `2fast_motorsport.svg` — and a filename may begin with a
    digit. Nothing else about the name is relaxed.
    """
    assert validate_team_name(name) is None


def test_leading_punctuation_is_still_stripped():
    """`(Alpha)` normalises to `alpha`. Unchanged by the relaxation above."""
    assert validate_team_name("(Alpha)") is None


# ── Rule 3: unique within scope ───────────────────────────────────────────


def test_a_name_colliding_after_normalisation_is_refused():
    problem = validate_team_name("Red  Bull!", {"red_bull": "Red Bull"})
    assert problem is not None
    assert "Red Bull" in problem
    assert "red_bull" in problem


def test_a_distinct_name_is_accepted_against_the_same_scope():
    assert validate_team_name("Mercedes", {"red_bull": "Red Bull"}) is None


def test_uniqueness_is_only_judged_against_the_scope_supplied():
    """Rules 1, 2 and 4 are properties of the name; rule 3 needs the sibling set."""
    assert validate_team_name("Red Bull") is None
    assert validate_team_name("Red Bull", {"red_bull": "Red Bull"}) is not None


# ── Rule 4: the reserved word ─────────────────────────────────────────────


@pytest.mark.parametrize("name", ["Reserve", "reserve", "  RESERVE  ", "Reserve!"])
def test_a_name_reducing_to_the_reserved_word_is_refused(name):
    problem = validate_team_name(name)
    assert problem is not None
    assert "reserved" in problem


def test_a_name_merely_containing_reserve_is_accepted():
    assert validate_team_name("Reserve Racing") is None


# ── The shipped defaults all survive ──────────────────────────────────────


DEFAULT_TEAMS = [
    "Alpine",
    "Aston Martin",
    "Ferrari",
    "Haas",
    "McLaren",
    "Mercedes",
    "Racing Bulls",
    "Red Bull",
    "Sauber",
    "Williams",
]


def test_every_shipped_default_team_name_passes():
    """No existing server is broken by this rule, so no migration is owed."""
    seen: dict[str, str] = {}
    from leaguebot.core.utils.asset_slug import normalise

    for name in DEFAULT_TEAMS:
        assert validate_team_name(name, seen) is None, name
        seen[normalise(name)] = name
    assert len(seen) == len(DEFAULT_TEAMS), "the shipped defaults normalise uniquely"


# ── Names a league might reasonably choose ────────────────────────────────


@pytest.mark.parametrize(
    "name,key",
    [
        ("Force India (B)", "force_india_b"),
        ("Scuderia Ferrari", "scuderia_ferrari"),
        ("Sauber-Alfa", "sauber_alfa"),
        ("Åland Racing", "aland_racing"),
        ("Team 42", "team_42"),
    ],
)
def test_reasonable_names_are_accepted_and_key_as_expected(name, key):
    from leaguebot.core.utils.asset_slug import normalise

    assert validate_team_name(name) is None
    assert normalise(name) == key


def test_the_key_and_the_asset_filename_come_from_one_rule():
    """Constitution XIV.13, v4.3.0 — one datum, one spelling in id and filename alike: core's key
    and the image module's asset file name."""
    from leaguebot.core.utils.asset_slug import normalise
    from leaguebot.image.utils.asset_resolver import filename_for

    assert normalise("Red Bull") == "red_bull"
    assert filename_for("Red Bull") == "red_bull.svg"


# ══════════════════════════════════════════════════════════════════════════
# 047 FR-032 — the same criteria at `season review`
#
# `validate_team_name` is exercised above as a function. This section covers the
# *review* path that applies it across a server's team list and every division of the
# season under setup — the half that had no test, in a method sitting beside one this
# feature rewrote.
# ══════════════════════════════════════════════════════════════════════════

import logging  # noqa: E402

from leaguebot.framework.db.database import get_connection, run_migrations  # noqa: E402
from leaguebot.core.services.drivers.team_service import TeamService  # noqa: E402


async def _seed(path, server_teams, division_teams):
    """Season 1 in setup, its one division Elite (id 10), and the two team lists.

    The names are the shorthands under review, so each is its own full name too."""
    await run_migrations(str(path))
    async with get_connection(str(path)) as db:
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) VALUES (1, '2026-01-01', 'SETUP')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id, tier) "
            "VALUES (10, 1, 'Elite', 3001, 1)"
        )
        for name in server_teams:
            await db.execute(
                "INSERT INTO default_teams (name, full_name) VALUES (?, ?)", (name, name)
            )
        for name in division_teams:
            await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name) VALUES (10, ?, ?)",
                (name, name),
            )
        await db.commit()


async def _review_problems(tmp_path, server_teams, division_teams):
    path = tmp_path / "review.db"
    await _seed(path, server_teams, division_teams)
    from leaguebot.core.services.seasons import approval_checks

    return await approval_checks.team_name_problems(TeamService(str(path)), 1)


@pytest.mark.parametrize(
    "server_teams, division_teams",
    [
        pytest.param(["Red Bull", "Ferrari"], ["Haas"], id="sound"),
        # FR-031 reaching the review, not the command alone.
        pytest.param(["2Fast Motorsport"], ["9ers"], id="digit-led"),
    ],
)
@pytest.mark.asyncio
async def test_season_review_passes_a_sound_team_list(tmp_path, server_teams, division_teams):
    problems = await _review_problems(tmp_path, server_teams, division_teams)

    assert problems == []


@pytest.mark.asyncio
async def test_season_review_names_every_offending_team_not_just_the_first(tmp_path):
    """A manager fixing them one review at a time is a manager the check is failing."""
    problems = await _review_problems(tmp_path, ["!!!", "???"], ["Reserve!"])

    assert len(problems) == 3
    assert any("!!!" in p for p in problems)
    assert any("???" in p for p in problems)
    assert any("Reserve!" in p for p in problems)


@pytest.mark.asyncio
async def test_season_review_reports_the_scope_a_fault_was_found_in(tmp_path):
    problems = await _review_problems(tmp_path, ["!!!"], ["???"])

    assert any("the server's team list" in p for p in problems)
    assert any("Elite" in p for p in problems)


@pytest.mark.asyncio
async def test_season_review_catches_two_teams_normalising_alike(tmp_path):
    """No longer fatal at render (047), so the review is where it must be caught."""
    problems = await _review_problems(tmp_path, [], ["Red Bull", "Red  Bull!"])

    assert len(problems) == 1
    assert "red_bull" in problems[0]



@pytest.mark.asyncio
async def test_a_team_name_check_that_cannot_read_the_teams_stands_aside(tmp_path, caplog):
    """A stated exception (architecture.md, "A catch-all error handler"): the check only keeps
    a team name from becoming a bad artwork filename, so where the teams cannot be read it finds
    nothing wrong, and the review and the approval carry on with the names unchecked. The fault
    goes to the host's log and nowhere else."""
    from leaguebot.core.services.seasons import approval_checks

    unreadable = TeamService(str(tmp_path))  # a directory, which no connection can open

    with caplog.at_level(logging.ERROR):
        problems = await approval_checks.team_name_problems(unreadable, 1)

    assert problems == []
    assert any(
        "team name check failed" in record.getMessage() and record.exc_info
        for record in caplog.records
    )

# ── The rules every typed name is held to (#362) ──────────────────────────


@pytest.mark.parametrize(
    "name", ["**Red** Bull", "Red Bull \U0001F402", "<@&987654321098765432> Racing", "@here Racing",
             "_Scuderia_"]
)
def test_a_team_name_with_markup_an_emoji_or_a_group_mention_is_refused(name):
    """A team's name is posted as text and drawn on graphics, so it is held to the rules every
    name a league types is held to."""
    problem = validate_team_name(name)

    assert problem is not None
    assert "shorthand" in problem


# ── A shorthand is short, and typed into comma-separated rows (#381) ───────


def test_shorthand_refuses_a_comma():
    """A shorthand is typed into the rows of a results submission, which are split on commas: one
    inside it would split the row in the wrong place. The test roster carries no team (#600), so
    the refusal names the submission alone."""
    problem = validate_team_name("Red,Bull")

    assert problem == (
        '"Red,Bull" holds a comma. A shorthand is typed into the comma-separated rows of a '
        "results submission, so it cannot hold one."
    )


def test_shorthand_refuses_seventeen_characters():
    """Sixteen is the most a shorthand may hold (decided 2026-09-22)."""
    assert validate_team_name("A" * 16) is None

    problem = validate_team_name("A" * 17)

    assert problem is not None
    assert "16" in problem


# ── A full name is what is shown (#381) ────────────────────────────────────


@pytest.mark.parametrize("full_name", ["", "   "])
def test_an_empty_full_name_is_refused(full_name):
    assert validate_full_name(full_name) is not None


def test_full_name_refuses_thirty_three_characters():
    """Thirty-two is the most a full name may hold (decided 2026-09-22): the width the
    templates give a team column, at the size the rest of a row is read at."""
    assert validate_full_name("A" * 32) is None

    problem = validate_full_name("A" * 33)

    assert problem is not None
    assert "32" in problem


def test_a_full_name_may_hold_what_a_shorthand_may_not():
    """A full name is never typed as a reference, so a comma is its own business; it is only
    ever shown."""
    assert validate_full_name("Visa Cash App RB, Faenza") is None


@pytest.mark.parametrize("full_name", ["**Red** Bull", "Red Bull \U0001F402", "@everyone Racing"])
def test_a_full_name_with_markup_an_emoji_or_a_group_mention_is_refused(full_name):
    problem = validate_full_name(full_name)

    assert problem is not None
    assert "full name" in problem


def test_full_name_must_be_unique_ignoring_case():
    """Two teams showing the same name could not be told apart in a table."""
    taken = {"oracle red bull racing": "Oracle Red Bull Racing"}

    problem = validate_full_name("ORACLE Red Bull Racing", taken)

    assert problem is not None
    assert "Oracle Red Bull Racing" in problem
    assert validate_full_name("Red Bull Racing", taken) is None


@pytest.mark.xfail(strict=True, reason="#713: Unseated is not yet refused as a full name")
@pytest.mark.parametrize("full_name", ["Unseated", "UNSEATED", "  unseated "])
def test_the_word_drawn_for_a_driver_with_no_seat_is_refused_as_a_full_name(full_name):
    """A driver holding no seat reads "Unseated" in the standings and on the attendance sheet,
    so no team may show the same name, in any case; a name merely containing it is a name."""
    problem = validate_full_name(full_name)

    assert problem is not None
    assert "holds no seat" in problem
    assert validate_full_name("Unseated GP") is None


@pytest.mark.parametrize("name", ["<@4002>", "RB <@!4002>"])
def test_shorthand_refuses_a_user_mention(name):
    problem = validate_team_name(name)

    assert problem is not None
    assert "member" in problem


def test_full_name_refuses_a_user_mention():
    problem = validate_full_name("Red Bull, driven by <@4002>")

    assert problem is not None
    assert "member" in problem
