"""The drivers a review form offers (#720): `review_driver_choices`.

➕ Add Penalty and ➕ Add Correction choose their driver from a list of every driver in the round's
results, from any session; 🏳️ Attendance Pardon from the drivers the round's check-in holds a
record for. Both lists are read as the button is pressed, and the form has to be sent within the
press's three seconds, so a list reads the server's member cache and never fetches a member: a
real driver the cache lacks is shown by their user id.

**A driver is named as the review names them:** a real driver by their server display name, a
test driver by their test name, one driver under two accounts once, under the account they use
now.

**The order is the name shown,** ignoring case, two drivers of one name ordered by user id, so
that the order never rests on what a query or a dict happens to yield.

**Over 25 drivers, Discord's limit for a list, the form takes a typed name instead:** a driver's
Discord account name or a test driver's test name, matched ignoring case and the spaces around it,
or a mention of any account the driver has held (#593); a bare user id matches nobody. A name
matching nobody, or more than one driver, is refused.

Round 3 of Division 1 throughout, as the review's other tests use.
"""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.review_state import PenaltyReviewState
from tests.support.review_league import attendance_after_review_of
from tests.support.teams import seed_team_instances

SEASON_ID = 1
DIVISION_ID = 11
OTHER_DIVISION_ID = 12
ROUND_ID = 5
OTHER_ROUND_ID = 6

#: The drivers of round 3, by user id, with their display name and account name on the server.
ZOE, ALAN, MAX, BEA = 5001, 5002, 5003, 5004
#: Bea's account before she changed it; her race result still stands under it.
BEA_OLD = 5094
#: Max's account before he changed it, which a mention of may still name him (#593).
MAX_OLD = 5093
MEMBERS = {
    ZOE: ("Zoe", "zoe.w"),
    ALAN: ("alan", "alan_p"),
    MAX: ("Max", "maxv"),
    BEA: ("Bea", "bea.k"),
}


#: Why a test fails until #593 is built.
_ACCOUNTS = "#593: a driver offered carries no accounts, and a typed mention names nobody"


async def _make_db(tmp_path) -> str:
    """Division 1 of season 1 (with Division 2 beside it), its round 3 a normal round in review."""
    db_path = os.path.join(str(tmp_path), "driver_choices.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        for division_id, name, tier in (
            (DIVISION_ID, "Division 1", 1), (OTHER_DIVISION_ID, "Division 2", 2),
        ):
            await db.execute(
                "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
                "VALUES (?, ?, ?, ?, 555)",
                (division_id, SEASON_ID, name, tier),
            )
        await seed_team_instances(db, DIVISION_ID, 0)
        for round_id, division_id in ((ROUND_ID, DIVISION_ID), (OTHER_ROUND_ID, OTHER_DIVISION_ID)):
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                "scheduled_at, status) VALUES (?, ?, 3, 'NORMAL', 'Silverstone Circuit', "
                "'2026-06-01T00:00:00+00:00', 'AWAITING_REPORT_VERDICTS')",
                (round_id, division_id),
            )
        await db.commit()
    return db_path


async def _profile(db, user_id: int, *, test_name: str | None = None) -> int:
    cursor = await db.execute(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, 'ASSIGNED', ?, ?)",
        (str(user_id), int(test_name is not None), test_name),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


async def _results(db, session_type: SessionType, user_ids: list[int]) -> None:
    """An ACTIVE classification of *session_type* in round 3, holding *user_ids* in that order."""
    cursor = await db.execute(
        "INSERT INTO session_results (round_id, division_id, session_type, status) "
        "VALUES (?, ?, ?, 'ACTIVE')",
        (ROUND_ID, DIVISION_ID, session_type.value),
    )
    table = "race_session_results" if session_type.is_race else "qualifying_session_results"
    for position, user_id in enumerate(user_ids, 1):
        await db.execute(
            f"INSERT INTO {table} (session_result_id, driver_user_id, team_instance_id, "
            "finishing_position) VALUES (?, ?, 0, ?)",
            (cursor.lastrowid, user_id, position),
        )


def _state(db_path: str) -> PenaltyReviewState:
    return PenaltyReviewState(
        round_id=ROUND_ID,
        division_id=DIVISION_ID,
        submission_channel_id=1,
        session_types_present=[SessionType.FEATURE_QUALIFYING, SessionType.FEATURE_RACE],
        db_path=db_path,
        bot=MagicMock(),
        queue=MagicMock(),
        server_config=AsyncMock(return_value=None),
        router=MagicMock(),
        attendance=attendance_after_review_of(db_path),
        round_number=3,
        division_name="Division 1",
    )


def _guild(members: dict[int, tuple[str, str]]):
    """The league's server, whose member cache holds *members* (user id -> display name, account
    name). A member it does not hold is answered None, as `get_member` answers; `fetch_member`
    would go to Discord, and is recorded."""
    guild = MagicMock(spec=discord.Guild)
    guild.get_member = MagicMock(side_effect=lambda uid: (
        SimpleNamespace(id=uid, display_name=members[uid][0], name=members[uid][1])
        if uid in members else None
    ))
    guild.fetch_member = AsyncMock()
    return guild


def _choices(count: int):
    from leaguebot.results.services.review.review_driver_choices import DriverChoice

    return [
        DriverChoice(
            user_id=6000 + n, label=f"Driver {n:02d}", account_name=f"driver{n:02d}",
            accounts=frozenset({6000 + n}),
        )
        for n in range(count)
    ]


# ---------------------------------------------------------------------------
# The drivers of the round's results
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_results_list_holds_every_driver_of_the_round_s_results_once_in_name_order(
    tmp_path,
):
    """Round 3 is a normal round. Bea changed her Discord account during it: her Qualifying result
    stands under the account she uses now, her Race result under the one she used before. Its
    Qualifying holds Zoe, alan, Max and Bea; its Race holds Max and Bea. Listed for the penalty
    form, the round's drivers read alan, Bea, Max, Zoe, by name ignoring case, each once (Bea once
    across her two accounts), each valued by their user id, Bea by her current one, each carrying
    their account name and every account they have held: Bea both of hers."""
    from leaguebot.results.services.review.review_driver_choices import results_drivers

    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        for user_id in (ZOE, ALAN, MAX):
            await _profile(db, user_id)
        bea = await _profile(db, BEA_OLD)
        await db.execute(
            "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?", (str(BEA), bea)
        )
        await _results(db, SessionType.FEATURE_QUALIFYING, [ZOE, ALAN, MAX, BEA])
        await _results(db, SessionType.FEATURE_RACE, [MAX, BEA_OLD])
        await db.commit()

    choices = await results_drivers(_state(db_path), _guild(MEMBERS))

    assert [(c.label, c.user_id, c.account_name, c.accounts) for c in choices] == [
        ("alan", ALAN, "alan_p", {ALAN}),
        ("Bea", BEA, "bea.k", {BEA_OLD, BEA}),
        ("Max", MAX, "maxv", {MAX}),
        ("Zoe", ZOE, "zoe.w", {ZOE}),
    ]


async def test_a_fake_driver_appears_by_its_test_name(tmp_path):
    """Round 3's Race holds Max, a real driver the server shows as "Max", and a test driver named
    "Kai Kimura", whose made-up account no server member holds. The list names Max by his display
    name and the test driver by its test name, which is also what a typed name matches it by."""
    from leaguebot.results.services.review.review_driver_choices import results_drivers

    kai = 7001
    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        await _profile(db, MAX)
        await _profile(db, kai, test_name="Kai Kimura")
        await _results(db, SessionType.FEATURE_RACE, [kai, MAX])
        await db.commit()

    choices = await results_drivers(_state(db_path), _guild(MEMBERS))

    assert [(c.label, c.user_id, c.account_name) for c in choices] == [
        ("Kai Kimura", kai, "Kai Kimura"),
        ("Max", MAX, "maxv"),
    ]


async def test_a_driver_the_member_cache_lacks_is_shown_by_user_id_and_never_fetched(tmp_path):
    """Round 3's Race holds Max and a real driver (5009) the server's member cache does not hold.
    The list shows that driver by their user id, with no account name, and never asks Discord for
    the member: the form must be sent within the press's three seconds, which a fetch could
    outlast. This is the constraint `review_driver_choices`' docstring states."""
    from leaguebot.results.services.review.review_driver_choices import results_drivers

    uncached = 5009
    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        await _profile(db, MAX)
        await _profile(db, uncached)
        await _results(db, SessionType.FEATURE_RACE, [MAX, uncached])
        await db.commit()
    guild = _guild(MEMBERS)

    choices = await results_drivers(_state(db_path), guild)

    assert [(c.label, c.user_id, c.account_name) for c in choices] == [
        (str(uncached), uncached, None),
        ("Max", MAX, "maxv"),
    ]
    guild.fetch_member.assert_not_awaited()


async def test_two_drivers_of_one_name_are_ordered_by_id(tmp_path):
    """Round 3's Race holds two drivers the server both shows as "Sam" (5021 and 5022), the later
    id finishing first, and Zoe. The list reads Sam (5021), Sam (5022), Zoe: two drivers of one name
    are ordered by user id, never by where they finished."""
    from leaguebot.results.services.review.review_driver_choices import results_drivers

    first, second = 5021, 5022
    members = {**MEMBERS, first: ("Sam", "sam.one"), second: ("Sam", "sam.two")}
    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        for user_id in (first, second, ZOE):
            await _profile(db, user_id)
        await _results(db, SessionType.FEATURE_RACE, [ZOE, second, first])
        await db.commit()

    choices = await results_drivers(_state(db_path), _guild(members))

    assert [(c.label, c.user_id) for c in choices] == [
        ("Sam", first), ("Sam", second), ("Zoe", ZOE),
    ]


# ---------------------------------------------------------------------------
# The drivers called to the round's check-in
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
async def test_the_check_in_list_holds_the_drivers_called_to_the_round(tmp_path):
    """Round 3's check-in holds a record for Zoe, alan and Max in Division 1, Max having changed
    his Discord account since he joined; Bea's record is Division 2's round 3. Listed for the
    pardon form, the drivers read alan, Max, Zoe, in name order, each valued by their user id and
    carrying every account they have held, Max both of his: Bea, called to another division's
    round, is not offered, and nobody is offered for having raced (no results are held)."""
    from leaguebot.results.services.review.review_driver_choices import check_in_drivers

    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        for user_id in (ZOE, ALAN, MAX_OLD):
            profile = await _profile(db, user_id)
            if user_id == MAX_OLD:
                await db.execute(
                    "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
                    (str(MAX), profile),
                )
            await db.execute(
                "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
                "rsvp_status) VALUES (?, ?, ?, 'ACCEPTED')",
                (ROUND_ID, DIVISION_ID, profile),
            )
        bea = await _profile(db, BEA)
        await db.execute(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status) VALUES (?, ?, ?, 'ACCEPTED')",
            (OTHER_ROUND_ID, OTHER_DIVISION_ID, bea),
        )
        await db.commit()

    choices = await check_in_drivers(_state(db_path), _guild(MEMBERS))

    assert [(c.label, c.user_id, c.accounts) for c in choices] == [
        ("alan", ALAN, {ALAN}), ("Max", MAX, {MAX_OLD, MAX}), ("Zoe", ZOE, {ZOE}),
    ]


# ---------------------------------------------------------------------------
# Over 25 drivers, a typed name
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
@pytest.mark.parametrize("form", ["penalty", "pardon"])
@pytest.mark.parametrize("count", [25, 26])
async def test_a_list_of_more_than_25_drivers_becomes_a_typed_name(tmp_path, form, count):
    """The penalty form, or the pardon form, is built for a round of 25 drivers, or of 26. At 25 the
    driver field is a required one-choice list of the 25, each labelled by name and valued by user
    id, in the order handed; at 26, more than Discord lets a list hold, it is a typed field, which
    says it takes an account name, a test name or a mention, never a user ID (#593). The penalty
    form holds five fields either way, Discord's limit, and the pardon form three."""
    from leaguebot.results.services.review.penalty_review_views import (
        AddPardonModal,
        AddPenaltyModal,
    )

    choices = _choices(count)
    state = _state(os.path.join(str(tmp_path), "unused.db"))
    if form == "penalty":
        modal = AddPenaltyModal(state, choices)
        field, fields = modal.driver_input, 5
    else:
        modal = AddPardonModal(state, choices)
        field, fields = modal.driver_id_input, 3

    assert len(modal.children) == fields
    if count == 25:
        assert isinstance(field, discord.ui.Select)
        assert field.required and field.min_values == 1 and field.max_values == 1
        assert [(o.label, o.value) for o in field.options] == [
            (c.label, str(c.user_id)) for c in choices
        ]
    else:
        assert isinstance(field, discord.ui.TextInput)
        assert field.required
        [label] = [
            child for child in modal.children
            if isinstance(child, discord.ui.Label) and child.component is field
        ]
        assert label.description == (
            "Account name, test name or mention: too many drivers for a list"
        )
        assert "mention" in (field.placeholder or "")
        assert "user id" not in (field.placeholder or "").casefold()


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
@pytest.mark.parametrize("form", ["penalty", "pardon"])
async def test_the_typed_driver_field_fits_discords_limits(tmp_path, form):
    """The penalty form, or the pardon form, is built for a round of 26 drivers, so that its driver
    is a typed field. Every field the form sends Discord keeps its name within 45 characters and
    its description within 100, Discord's limits, past which Discord refuses to open the form at
    all and the manager pressing the button sees it fail."""
    from leaguebot.results.services.review.penalty_review_views import (
        AddPardonModal,
        AddPenaltyModal,
    )

    state = _state(os.path.join(str(tmp_path), "unused.db"))
    form_class = AddPenaltyModal if form == "penalty" else AddPardonModal
    modal = form_class(state, _choices(26))

    labels = [child for child in modal.children if isinstance(child, discord.ui.Label)]
    assert len(labels) == len(modal.children)
    for label in labels:
        payload = label.to_component_dict()
        assert len(payload["label"]) <= 45, payload["label"]
        assert len(payload.get("description", "")) <= 100, payload.get("description")


@pytest.mark.xfail(strict=True, reason=_ACCOUNTS)
@pytest.mark.parametrize(
    "typed,found",
    [
        pytest.param("  MaxV ", MAX, id="an-account-name-in-any-case-with-spaces-around-it"),
        pytest.param("kai kimura", 7001, id="a-test-driver-by-test-name"),
        pytest.param(f" <@{ZOE}> ", ZOE, id="a-mention"),
        pytest.param(f"<@{BEA_OLD}>", BEA, id="a-mention-of-a-past-account"),
        pytest.param(str(ZOE), "no driver", id="a-bare-user-id"),
        pytest.param("lewis", "no driver", id="a-name-matching-nobody"),
        pytest.param("Sam Stand-in", "more than one", id="a-name-matching-two-drivers"),
    ],
)
async def test_a_typed_driver_name_is_matched_against_the_list(typed, found):
    """The round's drivers are Max (account maxv), Zoe (zoe.w), Bea (bea.k, who held the account
    5094 before her present one), the test driver "Kai Kimura" and two test drivers both named
    "Sam Stand-in". A typed name is matched against each driver's account name or test name,
    ignoring case and the spaces around it, and a typed mention against every account each driver
    has held: one match gives that driver's user id, a mention of Bea's old account her current
    one. Zoe's user id typed bare matches nobody (#593). A name matching nobody is refused, saying
    no driver of the round goes by it; a name matching two is refused, saying more than one does
    and to give a mention instead. Each refusal quotes what was typed."""
    from leaguebot.results.services.review.review_driver_choices import (
        DriverChoice,
        match_typed_driver,
    )

    choices = [
        DriverChoice(user_id=MAX, label="Max", account_name="maxv", accounts=frozenset({MAX})),
        DriverChoice(user_id=ZOE, label="Zoe", account_name="zoe.w", accounts=frozenset({ZOE})),
        DriverChoice(
            user_id=BEA, label="Bea", account_name="bea.k", accounts=frozenset({BEA_OLD, BEA}),
        ),
        DriverChoice(
            user_id=7001, label="Kai Kimura", account_name="Kai Kimura",
            accounts=frozenset({7001}),
        ),
        DriverChoice(
            user_id=7002, label="Sam Stand-in", account_name="Sam Stand-in",
            accounts=frozenset({7002}),
        ),
        DriverChoice(
            user_id=7003, label="Sam Stand-in", account_name="Sam Stand-in",
            accounts=frozenset({7003}),
        ),
    ]

    result = match_typed_driver(choices, typed)

    if isinstance(found, int):
        assert result == found
    else:
        assert isinstance(result, str)
        assert found in result.casefold()
        assert typed.strip() in result
        if found == "more than one":
            assert "mention" in result.casefold()
