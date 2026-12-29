"""Resolving the names the standings are ordered and posted under.

Issue #208. `results_post_service.py`'s name resolution is small, easy to read as redundant, and
carries a decision that a later reader would almost certainly try to optimise away.

**The standings are computed twice, deliberately.** The final tiebreak orders two entries level
on everything else alphabetically by driver; the names are resolved from Discord by user id; so
the roster has to be known before it can be ordered. The first pass is read only for *who is in
it*, the second is the one that counts. `test_the_standings_are_computed_twice_to_order_by_name`
is the test that stops the second call being removed as a duplicate — and removing it would not
fail anything else, because the first pass returns a perfectly plausible order.

**With nothing to resolve a name from, a full tie falls back to user id.** That is not a
degradation to be fixed: it is deterministic, which is what the ordering needs above all, and
it is what happens in every context with no guild in scope.

**A name is whatever resolves at the moment of computing, and no earlier one is kept** (decided
2026-09-15). A driver renamed mid-season therefore moves among the entries they are tied with,
and a round reposted after the rename can order such a pair the other way about than when it
was first published. That is accepted rather than worked around — preserving the old order
would mean the standings reading a name nobody is called any more.

**`standings_display_names` resolves across the division, not per round**, so a cascade rewriting
every round orders them all on one resolution. The roster only grows as a season runs, so the
division's last round holds every driver an earlier one could — which is why the query takes the
highest round number and why it skips cancelled rounds, whose roster is not the season's.
"""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.services.publishing.results_post_service import (
    _build_test_driver_display,
    driver_standings_for_display,
    standings_display_names,
)

SERVER_ID = 11608
SEASON_ID = 1
DIVISION_ID = 11
DRIVER_A = 4001
DRIVER_B = 4002


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(tmp_path, *, rounds=((1, "FINAL"),)) -> str:
    db_path = os.path.join(str(tmp_path), "display_names.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 900, 100, 101)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Division 1', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        for number, status in rounds:
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                "scheduled_at, status) "
                "VALUES (?, ?, ?, 'NORMAL', 'Silverstone Circuit', '2026-06-01T00:00:00+00:00', ?)",
                (number, DIVISION_ID, number, status),
            )
        await db.commit()
    return db_path


async def _add_test_driver(db_path: str, user_id: int, name: str | None) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles "
            "(discord_user_id, current_state, is_test_driver, test_display_name) "
            "VALUES (?, 'ACTIVE', 1, ?)",
            (str(user_id), name),
        )
        await db.commit()


async def _add_real_driver(db_path: str, user_id: int) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles "
            "(discord_user_id, current_state, is_test_driver) "
            "VALUES (?, 'ACTIVE', 0)",
            (str(user_id),),
        )
        await db.commit()


def _snap(user_id: int):
    return SimpleNamespace(driver_user_id=user_id)


# ---------------------------------------------------------------------------
# Test driver names
# ---------------------------------------------------------------------------


async def test_a_test_driver_is_shown_with_their_display_name(tmp_path):
    """Test drivers share one Discord account, so the mention alone cannot tell them
    apart — the name is the only thing distinguishing a grid of them."""
    db_path = await _make_db(tmp_path)
    await _add_test_driver(db_path, DRIVER_A, "Test Liam")

    result = await _build_test_driver_display(db_path, [DRIVER_A])

    assert result[DRIVER_A] == f"<@{DRIVER_A}> (Test Liam)"


async def test_a_real_driver_is_not_in_the_test_driver_map(tmp_path):
    """The map is consulted first and falls through for anybody absent, so including a
    real driver would give them a test driver's rendering."""
    db_path = await _make_db(tmp_path)
    await _add_real_driver(db_path, DRIVER_A)

    assert await _build_test_driver_display(db_path, [DRIVER_A]) == {}


async def test_a_test_driver_with_no_name_is_left_out(tmp_path):
    """An empty pair of brackets reads as a missing name rather than as a driver."""
    db_path = await _make_db(tmp_path)
    await _add_test_driver(db_path, DRIVER_A, None)

    assert await _build_test_driver_display(db_path, [DRIVER_A]) == {}


async def test_asking_about_nobody_queries_nothing(tmp_path):
    """The `IN ()` clause would be malformed, so the empty case returns before the query."""
    db_path = await _make_db(tmp_path)

    assert await _build_test_driver_display(db_path, []) == {}


# ---------------------------------------------------------------------------
# The double computation
# ---------------------------------------------------------------------------


def _standings(calls: list):
    """Record each `compute_driver_standings` call, returning one snapshot."""

    async def _compute(db_path, division_id, round_id, names=None):
        calls.append(names)
        return [_snap(DRIVER_A), _snap(DRIVER_B)]

    return patch(
        "leaguebot.results.services.standings.standings_service.compute_driver_standings",
        new=AsyncMock(side_effect=_compute),
    )


async def test_the_standings_are_computed_twice_to_order_by_name(tmp_path):
    """The final tiebreak orders a full tie alphabetically by driver, and the names are
    resolved by user id — so the roster has to be known before it can be ordered. The
    first pass is read only for who is in it.

    Removing the second call would not fail anything else: the first pass returns a
    perfectly plausible order, just not the one the tiebreak asks for."""
    db_path = await _make_db(tmp_path)
    calls: list = []

    with _standings(calls), patch(
        "leaguebot.results.services.publishing.results_post_service.read_driver_names",
        new=AsyncMock(return_value={DRIVER_A: "Abbott", DRIVER_B: "Blanc"}),
    ):
        await driver_standings_for_display(db_path, DIVISION_ID, 1, MagicMock(), MagicMock())

    assert len(calls) == 2
    assert calls[0] is None  # the first pass knows no names
    assert calls[1] == {DRIVER_A: "Abbott", DRIVER_B: "Blanc"}


async def test_without_a_guild_the_standings_are_computed_once(tmp_path):
    """There is nothing to resolve a name from, so the second pass would be identical —
    and a full tie falls back to ordering by user id, which is deterministic."""
    db_path = await _make_db(tmp_path)
    calls: list = []

    with _standings(calls):
        await driver_standings_for_display(db_path, DIVISION_ID, 1, None, MagicMock())

    assert len(calls) == 1


async def test_without_a_bot_the_standings_are_computed_once(tmp_path):
    db_path = await _make_db(tmp_path)
    calls: list = []

    with _standings(calls):
        await driver_standings_for_display(db_path, DIVISION_ID, 1, MagicMock(), None)

    assert len(calls) == 1


async def test_an_empty_division_is_not_computed_twice(tmp_path):
    """No drivers, so no names to resolve and nothing to reorder."""
    db_path = await _make_db(tmp_path)
    calls: list = []

    async def _compute(db_path, division_id, round_id, names=None):
        calls.append(names)
        return []

    with patch(
        "leaguebot.results.services.standings.standings_service.compute_driver_standings",
        new=AsyncMock(side_effect=_compute),
    ):
        await driver_standings_for_display(db_path, DIVISION_ID, 1, MagicMock(), MagicMock())

    assert len(calls) == 1


# ---------------------------------------------------------------------------
# Resolving across the division
# ---------------------------------------------------------------------------


async def test_the_names_are_resolved_from_the_division_s_last_round(tmp_path):
    """The roster only grows as a season runs, so the last round holds every driver an
    earlier one could — which is what lets a cascade order every round it rewrites on one
    resolution."""
    db_path = await _make_db(tmp_path, rounds=((1, "FINAL"), (2, "FINAL"), (3, "FINAL")))
    seen: list = []

    async def _compute(db_path, division_id, round_id, names=None):
        seen.append(round_id)
        return [_snap(DRIVER_A)]

    with patch(
        "leaguebot.results.services.standings.standings_service.compute_driver_standings",
        new=AsyncMock(side_effect=_compute),
    ), patch(
        "leaguebot.results.services.publishing.results_post_service.read_driver_names",
        new=AsyncMock(return_value={DRIVER_A: "Abbott"}),
    ):
        await standings_display_names(db_path, DIVISION_ID, MagicMock(), MagicMock())

    assert seen == [3]


async def test_a_cancelled_round_is_not_used_to_resolve_names(tmp_path):
    """Its roster is not the season's — a round called off may have been cancelled
    precisely because the division changed."""
    db_path = await _make_db(tmp_path, rounds=((1, "FINAL"), (2, "CANCELLED")))
    seen: list = []

    async def _compute(db_path, division_id, round_id, names=None):
        seen.append(round_id)
        return [_snap(DRIVER_A)]

    with patch(
        "leaguebot.results.services.standings.standings_service.compute_driver_standings",
        new=AsyncMock(side_effect=_compute),
    ), patch(
        "leaguebot.results.services.publishing.results_post_service.read_driver_names",
        new=AsyncMock(return_value={DRIVER_A: "Abbott"}),
    ):
        await standings_display_names(db_path, DIVISION_ID, MagicMock(), MagicMock())

    assert seen == [1]


async def test_a_division_with_no_rounds_resolves_nothing(tmp_path):
    db_path = await _make_db(tmp_path, rounds=())

    result = await standings_display_names(db_path, DIVISION_ID, MagicMock(), MagicMock())

    assert result is None


async def test_a_division_with_no_standings_resolves_nothing(tmp_path):
    """A round exists but nobody has scored — there is no roster to name."""
    db_path = await _make_db(tmp_path)

    with patch(
        "leaguebot.results.services.standings.standings_service.compute_driver_standings",
        new=AsyncMock(return_value=[]),
    ):
        result = await standings_display_names(db_path, DIVISION_ID, MagicMock(), MagicMock())

    assert result is None


@pytest.mark.parametrize(
    "guild,bot", [(None, MagicMock()), (MagicMock(), None), (None, None)],
    ids=["no-guild", "no-bot", "neither"],
)
async def test_nothing_to_resolve_from_returns_none(tmp_path, guild, bot):
    """`None` rather than an empty dict, because the caller distinguishes "no names known"
    from "names known and empty" — the first orders a tie by user id."""
    db_path = await _make_db(tmp_path)

    assert await standings_display_names(db_path, DIVISION_ID, guild, bot) is None
