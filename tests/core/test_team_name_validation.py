"""Unit tests for team-name validation — T026, T027, #741.

A team's shorthand names its artwork file once normalised (Constitution XIV.13), and both its
names are posted as text and drawn on graphics. Principle IX therefore constrains both names at
the moment they are set, and does so **whether or not the image module is enabled** (FR-012).

Since #741 both names may hold only letters (of any script, accented included), digits, spaces,
`_` and `-`, and at least one letter or digit, and one reply covers every fault of that rule. A
name wrapped in underscores is still refused as formatting. The season review holds every team's
shorthand and full name to the same rules.
"""
from __future__ import annotations

import pytest

from leaguebot.core.services.drivers.team_service import validate_full_name, validate_team_name


# ── Rule 1: non-empty, trimmed and normalised ─────────────────────────────


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_an_empty_name_is_refused(name):
    assert validate_team_name(name) is not None


# ── Rule 2: the characters a name may hold (#741) ─────────────────────────


def _refused(shown: str) -> str:
    """The one reply to a name breaking the character rule (#741), *shown* being the name as the
    reply quotes it: trimmed, and escaped so that Discord shows it exactly as typed."""
    return (
        f'"{shown}" may hold only letters, digits, spaces, _ and -, and at least one letter or '
        "digit."
    )


@pytest.mark.parametrize(
    "name, shown",
    [
        ("---", "---"),
        ("_ _", "\\_ \\_"),
        (" - ", "-"),
        # A letter by Unicode (an Arabic isolated form, not a modifier letter), so it passes the
        # character rule, yet it normalises to no filename: the empty-filename guard answers.
        ("\ufe70", "\ufe70"),
        # A modifier letter: a letter by Unicode, yet it only looks like punctuation.
        ("\u02bc", "\u02bc"),
    ],
)
def test_a_shorthand_with_no_letter_or_digit_is_refused(name, shown):
    assert validate_team_name(name) == _refused(shown)


@pytest.mark.parametrize(
    "name, shown",
    [
        ("Red,Bull", "Red,Bull"),
        ("(Alpha)", "(Alpha)"),
        ("!!!", "!!!"),
        ("Red Bull!", "Red Bull!"),
        ("R.B.", "R.B."),
        ("**Red** Bull", "\\*\\*Red\\*\\* Bull"),
        ("Red Bull \U0001F402", "Red Bull \U0001F402"),
        ("<@&98> RB", "\\<\\@&98> RB"),
        ("@here RB", "\\@here RB"),
        ("<@4002>", "\\<\\@4002>"),
        ("RB <@!4002>", "RB \\<\\@!4002>"),
        ("Red_Bull!", "Red\\_Bull!"),
        ("R\u02bcs", "R\u02bcs"),
    ],
)
def test_a_shorthand_outside_the_character_set_is_refused(name, shown):
    """A shorthand is typed into the comma-separated rows of a results submission and names the
    team's artwork file, and is posted as text: anything but letters, digits, spaces, `_` and `-`
    gets the one reply, the name quoted exactly as typed. Each case is short enough that the length
    rule cannot answer first."""
    assert validate_team_name(name) == _refused(shown)


@pytest.mark.parametrize(
    "full_name, shown",
    [
        ("Visa Cash App RB, Faenza", "Visa Cash App RB, Faenza"),
        ("**Red** Bull", "\\*\\*Red\\*\\* Bull"),
        ("Red Bull \U0001F402", "Red Bull \U0001F402"),
        ("@everyone Racing", "\\@everyone Racing"),
        ("Red Bull <@4002>", "Red Bull \\<\\@4002>"),
        ("Brawn & Co", "Brawn & Co"),
        ("---", "---"),
        ("Red Bull\u02c6", "Red Bull\u02c6"),
    ],
)
def test_a_full_name_outside_the_character_set_is_refused(full_name, shown):
    """The full name is held to the shorthand's character rule (#741), a comma and a name of
    punctuation alone included."""
    assert validate_full_name(full_name) == _refused(shown)


def test_underscore_formatting_is_still_refused_in_either_name():
    """A name wrapped in underscores passes the character rule, yet Discord shows it in italics or
    underlined: it keeps the formatting refusal (decided 2026-12-04)."""
    assert validate_team_name("_RB_") == (
        "The formatting `` _RB_ `` in the shorthand reads differently as text and on a graphic. "
        "Remove it, then try again."
    )
    assert validate_full_name("__Red Bull__") == (
        "The formatting `` __Red Bull__ `` in the full name reads differently as text and on a "
        "graphic. Remove it, then try again."
    )


# ── Withdrawn: the name had to begin with a letter ────────────────────────


@pytest.mark.parametrize("name", ["2 Fast", "9ers", "1000 Miles", "  7 Racing"])
def test_a_name_beginning_with_a_digit_is_admitted(name):
    """047 FR-031. The rule held only while the normalised form was an XML `@id`.

    It names a **file** now — `2fast_motorsport.svg` — and a filename may begin with a
    digit. Nothing else about the name is relaxed.
    """
    assert validate_team_name(name) is None


# ── Rule 3: unique within scope ───────────────────────────────────────────


def test_a_name_colliding_after_normalisation_is_refused():
    problem = validate_team_name("red-bull", {"red_bull": "Red Bull"})
    assert problem is not None
    assert "Red Bull" in problem
    assert "red_bull" in problem


def test_a_distinct_name_is_accepted_against_the_same_scope():
    assert validate_team_name("Mercedes", {"red_bull": "Red Bull"}) is None


def test_uniqueness_is_only_judged_against_the_scope_supplied():
    """Rules 1, 2 and 4 are properties of the name; rule 3 needs the sibling set."""
    assert validate_team_name("Red Bull") is None
    assert validate_team_name("Red Bull", {"red_bull": "Red Bull"}) is not None


# ── A team's name may not be another team's other name (#744) ────────────

#: Why the cross-comparison of a team's two names is expected to fail until it is built.
NOT_YET_COMPARED = "#744: a name is not yet compared with the other teams' other names"


def _held_as_full_name(held: str) -> str:
    return f'"{held}" is already the full name of another team, so it cannot be a shorthand.'


def _held_as_shorthand(held: str) -> str:
    return f'"{held}" is already the shorthand of another team, so it cannot be a full name.'


@pytest.mark.parametrize(
    "kind, name, held, reply",
    [
        pytest.param(
            "shorthand", "scuderia FERRARI", "Scuderia Ferrari",
            _held_as_full_name("Scuderia Ferrari"), id="shorthand-another-s-full-name",
            marks=pytest.mark.xfail(strict=True, reason=NOT_YET_COMPARED),
        ),
        pytest.param(
            "shorthand", "E\u0301quipe Rouge", "\u00c9quipe Rouge",
            _held_as_full_name("\u00c9quipe Rouge"), id="shorthand-decomposed-accent",
            marks=pytest.mark.xfail(strict=True, reason=NOT_YET_COMPARED),
        ),
        pytest.param(
            "full name", "FERRARI", "Ferrari", _held_as_shorthand("Ferrari"),
            id="full-name-another-s-shorthand",
            marks=pytest.mark.xfail(strict=True, reason=NOT_YET_COMPARED),
        ),
        pytest.param(
            "full name", "\u00c9QUIPE", "E\u0301quipe", _held_as_shorthand("E\u0301quipe"),
            id="full-name-decomposed-accent",
            marks=pytest.mark.xfail(strict=True, reason=NOT_YET_COMPARED),
        ),
        pytest.param(
            "shorthand", "Red-Bull", "Red Bull", None, id="shorthand-alike-but-not-the-same",
            marks=pytest.mark.xfail(strict=True, reason=NOT_YET_COMPARED),
        ),
        pytest.param(
            "full name", "Red-Bull", "Red Bull", None, id="full-name-alike-but-not-the-same",
            marks=pytest.mark.xfail(strict=True, reason=NOT_YET_COMPARED),
        ),
    ],
)
def test_a_name_may_not_be_another_team_s_other_name(kind, name, held, reply):
    """A shorthand may not be another team's full name, nor a full name another team's shorthand,
    compared trimmed, composed and ignoring case as two full names are, so that a name read in a
    post names one team only (decided 2026-12-14). The reply quotes the other team's name as it is
    held. A name alike only once normalised for a filename, "Red-Bull" beside "Red Bull", is
    another name and is admitted."""
    from leaguebot.core.services.drivers.team_service import full_name_key

    other = {full_name_key(held): held}
    if kind == "shorthand":
        assert validate_team_name(name, full_names=other) == reply
    else:
        assert validate_full_name(name, shorthands=other) == reply


# ── Rule 4: the reserved word ─────────────────────────────────────────────


@pytest.mark.parametrize("name", ["Reserve", "reserve", "  RESERVE  ", "-Reserve-"])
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
        ("Force India B", "force_india_b"),
        ("Scuderia Ferrari", "scuderia_ferrari"),
        ("Sauber-Alfa", "sauber_alfa"),
        ("Åland Racing", "aland_racing"),
        ("Team 42", "team_42"),
        ("\u00c9quipe_Rouge-2", "equipe_rouge_2"),
        # The same name typed decomposed: the E and its accent as two characters.
        ("E\u0301quipe_Rouge-2", "equipe_rouge_2"),
        # An accent with no precomposed form, after a letter.
        ("Saq\u0303 Racing", "saq_racing"),
        # Letters of any script.
        ("\u041c\u043e\u0441\u043a\u0432\u0430 2", "\u043c\u043e\u0441\u043a\u0432\u0430_2"),
    ],
)
def test_reasonable_names_are_accepted_and_key_as_expected(name, key):
    from leaguebot.core.utils.asset_slug import normalise

    assert validate_team_name(name) is None
    assert normalise(name) == key


@pytest.mark.parametrize(
    "full_name",
    ["Scuderia S\u00e3o Paulo 2", "Mercedes-AMG_F1 Team", "E\u0301quipe N\u0303andu\u0301"],
)
def test_a_full_name_of_letters_digits_spaces_underscores_and_hyphens_is_accepted(full_name):
    """The last is typed decomposed, each accent a character of its own after its letter."""
    assert validate_full_name(full_name) is None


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

import itertools  # noqa: E402
import logging  # noqa: E402

from leaguebot.framework.db.database import get_connection, run_migrations  # noqa: E402
from leaguebot.core.services.drivers.team_service import TeamService  # noqa: E402


def _named(teams, numbered):
    """Each team as its (shorthand, full name) pair: one given as a shorthand alone takes the sound
    full name `Team <n>`, *numbered* counting across the seed."""
    pairs = []
    for team in teams:
        if isinstance(team, tuple):
            pairs.append(team)
        else:
            pairs.append((team, f"Team {next(numbered)}"))
    return pairs


async def _seed(path, server_teams, division_teams):
    """Season 1 in setup, its one division Elite (id 10), and the two team lists.

    A team is given as its shorthand alone, taking a sound full name of its own, or as a
    (shorthand, full name) pair."""
    numbered = itertools.count(1)
    server_teams = _named(server_teams, numbered)
    division_teams = _named(division_teams, numbered)
    await run_migrations(str(path))
    async with get_connection(str(path)) as db:
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) VALUES (1, '2026-01-01', 'SETUP')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id, tier) "
            "VALUES (10, 1, 'Elite', 3001, 1)"
        )
        for name, full_name in server_teams:
            await db.execute(
                "INSERT INTO default_teams (name, full_name) VALUES (?, ?)", (name, full_name)
            )
        for name, full_name in division_teams:
            await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name) VALUES (10, ?, ?)",
                (name, full_name),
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
        pytest.param(
            [("RB-2", "Scuderia S\u00e3o Paulo 2")],
            [("\u00c9quipe_1", "Mercedes-AMG_F1 Team")],
            id="letters-digits-spaces-underscores-hyphens",
        ),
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


@pytest.mark.xfail(strict=True, reason="#744: a shorthand's review line does not name its team")
@pytest.mark.asyncio
async def test_season_review_catches_two_teams_normalising_alike(tmp_path):
    """No longer fatal at render (047), so the review is where it must be caught. "Red Bull" sorts
    first, so Red-Bull is at fault, its line naming the team by its full name, "Team 2" (#744)."""
    problems = await _review_problems(tmp_path, [], ["Red Bull", "Red-Bull"])

    assert problems == [
        'division **Elite**: the shorthand of team Team 2: "Red-Bull" and "Red Bull" both reduce '
        'to "red_bull", so both would draw the same team image. Choose a more distinct name.'
    ]


@pytest.mark.xfail(
    strict=True,
    reason="#744: a review line names its team by its shorthand, and a name is not yet compared "
    "with the other teams' other names",
)
@pytest.mark.asyncio
async def test_season_review_names_every_full_name_breaking_the_rules(tmp_path):
    """Constitution IX: the review fails a season any team of which breaks the naming rules,
    naming every offending team, by its full name as it stands, as every review names a team.
    RBX holds "Red Bull" first, by name, so RBY is the one at fault; EQA holds "\u00c9quipe Rouge"
    first, so EQB, typing it with a decomposed accent, is. FER holds the full name "Ferrari", so
    the team whose shorthand is "ferrari" is at fault, and MCL holds the shorthand, so the team
    whose full name is "mcl" is (#744)."""
    problems = await _review_problems(
        tmp_path,
        [("RBR", "Red Bull, Racing")],
        [("HAA", "Haas & Co"), ("ALP", "__Alpine__"), ("UNS", "unseated"),
         ("RBX", "Red Bull"), ("RBY", "RED BULL"),
         ("EQA", "\u00c9quipe Rouge"), ("EQB", "E\u0301quipe Rouge"),
         ("FER", "Ferrari"), ("ferrari", "Scuderia"),
         ("MCL", "McLaren"), ("WOK", "mcl")],
    )

    elite = "division **Elite**"
    assert problems == [
        f"the server's team list: the full name of team Red Bull, Racing: "
        f"{_refused('Red Bull, Racing')}",
        f"{elite}: the full name of team __Alpine__: The formatting `` __Alpine__ `` in the full "
        "name reads differently as text and on a graphic. Remove it, then try again.",
        f'{elite}: the full name of team E\u0301quipe Rouge: "\u00c9quipe Rouge" is already the '
        "full name of a team. A full name names one team only.",
        f"{elite}: the full name of team Haas & Co: {_refused('Haas & Co')}",
        f'{elite}: the full name of team RED BULL: "Red Bull" is already the full name of a team. '
        "A full name names one team only.",
        f'{elite}: the full name of team unseated: "unseated" is what the standings and the '
        "attendance sheet show for a driver who holds no seat, so it cannot be a team's full "
        "name. Choose another name.",
        f'{elite}: the full name of team mcl: "MCL" is already the shorthand of another team, so '
        "it cannot be a full name.",
        f'{elite}: the shorthand of team Scuderia: "Ferrari" is already the full name of another '
        "team, so it cannot be a shorthand.",
    ]


@pytest.mark.asyncio
async def test_a_team_name_check_that_cannot_read_the_teams_stands_aside(tmp_path, caplog):
    """A stated exception (architecture.md, "A catch-all error handler"): the check only keeps
    a team's names from breaking the naming rules, so where the teams cannot be read it finds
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


# ── A shorthand is short (#381) ───────────────────────────────────────────


def test_shorthand_refuses_seventeen_characters():
    """Sixteen is the most a shorthand may hold (decided 2026-09-22)."""
    assert validate_team_name("A" * 16) is None

    problem = validate_team_name("A" * 17)

    assert problem is not None
    assert "16" in problem
    # The length is judged first: an over-long name breaking the character rule is told its
    # length, not its characters (#741).
    assert validate_team_name("Red Bull Racing!!") == (
        '"Red Bull Racing!!" is 17 characters long. A shorthand may be at most 16.'
    )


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
    # The length is judged first, before the character rule (#741).
    assert validate_full_name("Visa Cash App RB, Faenza (Italy)!") == (
        "The full name is 33 characters long. A full name may be at most 32."
    )


def test_full_name_must_be_unique_ignoring_case():
    """Two teams showing the same name could not be told apart in a table."""
    taken = {"oracle red bull racing": "Oracle Red Bull Racing"}

    problem = validate_full_name("ORACLE Red Bull Racing", taken)

    assert problem is not None
    assert "Oracle Red Bull Racing" in problem
    assert validate_full_name("Red Bull Racing", taken) is None


@pytest.mark.parametrize("full_name", ["Unseated", "UNSEATED", "  unseated "])
def test_the_word_drawn_for_a_driver_with_no_seat_is_refused_as_a_full_name(full_name):
    """A driver holding no seat reads "Unseated" in the standings and on the attendance sheet,
    so no team may show the same name, in any case; a name merely containing it is a name."""
    problem = validate_full_name(full_name)

    assert problem is not None
    assert "holds no seat" in problem
    assert validate_full_name("Unseated GP") is None


