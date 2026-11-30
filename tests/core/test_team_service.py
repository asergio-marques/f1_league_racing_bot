"""Unit tests for TeamService.get_teams_with_roles."""
from __future__ import annotations

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
async def db_path(tmp_path):
    """A migrated database with the league's server_configs row."""
    path = str(tmp_path / "test.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute("INSERT INTO server_configs (server_id) VALUES (1)")
        await db.commit()
    return path


async def _add_default_team(db_path: str, name: str) -> None:
    """Team *name* on the server's list: the Reserve team is the new database's own."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) "
            "VALUES (?, ?, 2, 0)",
            (name, name),
        )
        await db.commit()


async def _add_role_config(db_path: str, team_name: str, role_id: int) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES (?, ?, '2031-03-04T05:06:07+00:00')",
            (team_name, role_id),
        )
        await db.commit()


# ---------------------------------------------------------------------------
# get_teams_with_roles
# ---------------------------------------------------------------------------

class TestGetTeamsWithRoles:
    async def test_an_empty_list_reads_as_the_reserve_team_alone(self, db_path):
        """The Reserve team always exists: a new database holds it (issue #146)."""
        from leaguebot.core.services.drivers.team_service import TeamService
        svc = TeamService(db_path)
        result = await svc.get_teams_with_roles()
        assert [r["name"] for r in result] == ["Reserve"]

    async def test_teams_without_roles_have_none_role_id(self, db_path):
        await _add_default_team(db_path, "Alpine")
        await _add_default_team(db_path, "Ferrari")
        from leaguebot.core.services.drivers.team_service import TeamService
        svc = TeamService(db_path)
        result = await svc.get_teams_with_roles()
        names = [r["name"] for r in result]
        assert "Alpine" in names
        assert "Ferrari" in names
        assert all(r["role_id"] is None for r in result)

    async def test_teams_with_roles_have_correct_role_id(self, db_path):
        await _add_default_team(db_path, "Mercedes")
        await _add_role_config(db_path, "Mercedes", 999)
        from leaguebot.core.services.drivers.team_service import TeamService
        svc = TeamService(db_path)
        result = await svc.get_teams_with_roles()
        assert [r["name"] for r in result] == ["Mercedes", "Reserve"]
        assert result[0]["role_id"] == 999

    async def test_mixed_teams_some_with_roles(self, db_path):
        await _add_default_team(db_path, "Alpine")
        await _add_default_team(db_path, "Ferrari")
        await _add_role_config(db_path, "Ferrari", 777)
        from leaguebot.core.services.drivers.team_service import TeamService
        svc = TeamService(db_path)
        result = await svc.get_teams_with_roles()
        by_name = {r["name"]: r for r in result}
        assert by_name["Alpine"]["role_id"] is None
        assert by_name["Ferrari"]["role_id"] == 777

    async def test_reserve_team_included_last(self, db_path):
        await _add_default_team(db_path, "Alpine")
        from leaguebot.core.services.drivers.team_service import TeamService
        svc = TeamService(db_path)
        result = await svc.get_teams_with_roles()
        assert result[-1]["name"] == "Reserve"
        assert result[-1]["is_reserve"] is True
