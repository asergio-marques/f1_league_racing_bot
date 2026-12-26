"""Unit tests for track_service — DB-backed track registry."""

from __future__ import annotations

import pytest


# ---------------------------------------------------------------------------
# Fixtures — the registry the baseline seeds
# ---------------------------------------------------------------------------

@pytest.fixture
async def db(tmp_path):
    """A connection to a migrated database, whose registry is the one every league starts
    with: 1 is Albert Park Circuit, 5 Jeddah Corniche Circuit, 13 Spa-Francorchamps."""
    from leaguebot.framework.db.database import get_connection, run_migrations

    path = str(tmp_path / "tracks.db")
    await run_migrations(path)
    async with get_connection(path) as connection:
        yield connection


# ---------------------------------------------------------------------------
# get_all_tracks
# ---------------------------------------------------------------------------

class TestGetAllTracks:
    async def test_returns_every_row(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import get_all_tracks
        rows = await get_all_tracks(db)
        (count,) = await (await db.execute("SELECT COUNT(*) FROM tracks")).fetchone()
        assert count > 0
        assert len(rows) == count

    async def test_ordered_by_id(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import get_all_tracks
        rows = await get_all_tracks(db)
        ids = [r["id"] for r in rows]
        assert ids == sorted(ids)

    async def test_row_fields_present(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import get_all_tracks
        rows = await get_all_tracks(db)
        row = rows[0]
        assert row["id"] == 1
        assert row["name"] == "Albert Park Circuit"
        assert row["gp_name"] == "Australian Grand Prix"
        assert row["country"] == "Australia"
        assert row["mu"] == pytest.approx(0.1)
        assert row["sigma"] == pytest.approx(0.05)


# ---------------------------------------------------------------------------
# get_track_by_name
# ---------------------------------------------------------------------------

class TestGetTrackByName:
    async def test_found(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import get_track_by_name
        row = await get_track_by_name(db, "Circuit de Spa-Francorchamps")
        assert row is not None
        assert row["id"] == 13
        assert row["mu"] == pytest.approx(0.3)

    async def test_not_found(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import get_track_by_name
        row = await get_track_by_name(db, "Unknown Circuit")
        assert row is None


# ---------------------------------------------------------------------------
# grand_prix_on — what a results or standings picture names a round by
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("track_name", "expected"),
    [
        pytest.param("Silverstone Circuit", "British Grand Prix", id="a-registered-circuit"),
        pytest.param("Silverstone", "Silverstone", id="a-circuit-the-registry-lacks"),
        pytest.param(None, "", id="no-track"),
    ],
)
async def test_a_circuit_is_named_by_its_grand_prix(db, track_name, expected) -> None:
    """A registered circuit is named by its grand prix; one the registry lacks by the circuit
    itself, so that a mandatory field is never left blank; and a round with no track by
    nothing."""
    from leaguebot.core.services.rounds.track_service import grand_prix_on

    assert await grand_prix_on(db, track_name) == expected


# ---------------------------------------------------------------------------
# resolve_track_name
# ---------------------------------------------------------------------------

JEDDAH = "Jeddah Corniche Circuit"  # id 5, one digit, so the label pads it


class TestResolveTrackName:
    """The forms `/round add track:` and `/round amend track:` actually receive.

    The autocomplete offers "05 - Jeddah Corniche Circuit" as the display label and the
    name as the value, so picking a suggestion sends the name. Typing or pasting the label — or
    editing a previous command in place — sends the label, which used to be rejected
    as an unknown track even though it is exactly what the bot had just displayed.
    """

    async def test_bare_id(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, "5") == JEDDAH

    async def test_zero_padded_id_as_the_label_shows_it(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, "05") == JEDDAH

    async def test_canonical_name(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, JEDDAH) == JEDDAH

    async def test_name_in_any_case(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, "jEDDAH cORNICHE cIRCUIT") == JEDDAH

    async def test_the_autocomplete_label_with_an_en_dash(self, db) -> None:
        """The bug: the label the autocomplete itself displays was refused."""
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, f"05 \u2013 {JEDDAH}") == JEDDAH

    async def test_the_label_with_a_hyphen_a_keyboard_produces(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, f"5 - {JEDDAH}") == JEDDAH

    async def test_the_id_wins_over_a_mismatched_name_beside_it(self, db) -> None:
        """The id is authoritative; the text after the dash was only ever displayed."""
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, f"1 \u2013 {JEDDAH}") == "Albert Park Circuit"

    async def test_surrounding_whitespace_is_ignored(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, f"  {JEDDAH}  ") == JEDDAH

    async def test_unknown_name(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, "Unknown Circuit") is None

    @pytest.mark.parametrize(
        "raw",
        [
            pytest.param("99", id="no-such-id"),
            pytest.param("²", id="a-superscript"),
            pytest.param(f"² – {JEDDAH}", id="a-superscript-in-a-label"),
            pytest.param("9" * 20, id="too-long-to-look-up"),
        ],
    )
    async def test_unknown_id(self, db, raw) -> None:
        """A superscript digit is refused like the rest: `isdigit` accepts it and `int` does
        not, so it used to raise instead. So did a number longer than SQLite can hold."""
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, raw) is None

    async def test_empty_is_no_track(self, db) -> None:
        from leaguebot.core.services.rounds.track_service import resolve_track_name
        assert await resolve_track_name(db, "   ") is None


# ---------------------------------------------------------------------------
# Read on a connection of the service's own, from the database's path
# ---------------------------------------------------------------------------


@pytest.fixture
async def db_file(tmp_path) -> str:
    """A migrated database's path, its registry the one every league starts with."""
    from leaguebot.framework.db.database import run_migrations

    path = str(tmp_path / "tracks.db")
    await run_migrations(path)
    return path


class TestReadByPath:
    async def test_every_track_is_listed_in_id_order(self, db_file) -> None:
        """What `/track list` and the circuit autocomplete show: every track, by id."""
        from leaguebot.framework.db.database import get_connection
        from leaguebot.core.services.rounds.track_service import get_all_tracks, list_tracks

        async with get_connection(db_file) as db:
            expected = [tuple(r) for r in await get_all_tracks(db)]

        rows = await list_tracks(db_file)

        assert [tuple(r) for r in rows] == expected
        assert [r["id"] for r in rows] == sorted(r["id"] for r in rows)

    async def test_a_track_is_resolved_from_the_label_or_found_unknown(self, db_file) -> None:
        """What `/round amend track:` resolves: the autocomplete's label names its track, and
        a number naming none is unknown."""
        from leaguebot.core.services.rounds.track_service import resolve_track

        assert await resolve_track(db_file, f"05 \u2013 {JEDDAH}") == JEDDAH
        assert await resolve_track(db_file, "99") is None
