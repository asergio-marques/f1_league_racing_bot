"""Each season review computed by its service (`season_review_report`), with no Discord interaction.

What each review says is pinned through its command (`test_season_review_report.py`,
`test_mid_season_placements.py`, `test_season_config_review.py`). What is pinned here is what a
command is handed back: the private faults whole and in order, and the question and the evidence
together or not at all.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.core.models.round import RoundFormat
from leaguebot.core.models.season import Season, SeasonStage, SeasonStatus
from leaguebot.core.services.seasons import (
    approval_checks,
    season_fingerprint_service,
    season_review_report,
)
from leaguebot.core.services.seasons.confirmation_refusals import Refusal
from leaguebot.framework.utils.hooks import AwaitedHook
from tests.support.review_workflows import placement_faults
from tests.support.switches import answer_switch

SEASON_ID = 3
REVIEWER = 4242
NOW = datetime(2031, 3, 4, tzinfo=timezone.utc)
EVIDENCE = {"the season": "as reported"}


def _season(stage: SeasonStage, status: SeasonStatus = SeasonStatus.SETUP) -> Season:
    return Season(
        id=SEASON_ID, start_date=date(2031, 3, 1), status=status, season_number=4,
        game_edition=25, stage=stage,
    )


@pytest.fixture
def services(monkeypatch) -> dict:
    """What every review is handed, nothing wrong with any of it: one division, Pro, with one
    round a month ahead and Echo Racing with its role; every module off."""
    monkeypatch.setattr(
        season_fingerprint_service, "take_fingerprint",
        AsyncMock(return_value=season_fingerprint_service.SeasonFingerprint(dict(EVIDENCE))),
    )
    modules = MagicMock()
    for name in ("weather", "signup", "results", "attendance", "images"):
        answer_switch(modules, name, False)
    seasons, teams, drawing = MagicMock(), MagicMock(), MagicMock()
    seasons.get_divisions = AsyncMock(return_value=[SimpleNamespace(
        id=21, name="Pro", tier=1, status="ACTIVE", mention_role_id=555,
        calendar_channel_id=701, lineup_channel_id=702,
    )])
    seasons.get_division_rounds = AsyncMock(return_value=[_round(days_away=30)])
    teams.get_teams_with_roles = AsyncMock(return_value=[
        {"name": "ECH", "full_name": "Echo Racing", "role_id": 3001, "is_reserve": False},
    ])
    teams.get_division_teams = AsyncMock(return_value=[
        {"name": "ECH", "full_name": "Echo Racing", "is_reserve": False, "seats": []},
    ])
    drawing.calendar_wanted = AsyncMock(return_value=False)
    drawing.lineup_wanted = AsyncMock(return_value=False)
    drawing.nationality_review_lines = AsyncMock(return_value=["  ❌ Nationality switch: off"])
    return {
        "db_path": ":memory:",
        "season_service": seasons,
        "module_service": modules,
        "team_service": teams,
        "image_drawing": drawing,
        "fingerprint_areas_read": AwaitedHook(),
    }


def _round(*, days_away: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=1, division_id=21, round_number=1, track_name="Silverstone", status="NOT_RUN",
        format=RoundFormat.NORMAL, scheduled_at=NOW + timedelta(days=days_away),
    )


def _gate(monkeypatch, name: str, answer) -> None:
    monkeypatch.setattr(approval_checks, name, AsyncMock(return_value=answer))


def _openings(review) -> list[str]:
    """Each private fault's first line."""
    return [fault.split("\n")[0] for fault in review.faults]


async def test_a_placements_review_names_every_private_fault_in_order_and_withholds_its_question(
    monkeypatch, services
):
    """Season 3 is in Placements and everything is wrong at once: Pro's round went by yesterday, a
    template is missing, a module refuses the confirmation, a team's name breaks the rules, a
    signup is unsettled, Pro's role and lineup channel are gone, and the season is judged to have
    no division. The review hands back one private fault for each, in that order, and neither a
    question nor evidence."""
    answer_switch(services["module_service"], "images", True)
    services["image_drawing"].review_section = AsyncMock(return_value=["  Lineup: on"])
    services["season_service"].get_division_rounds.return_value = [_round(days_away=-1)]
    services["season_service"].capacity_counts = AsyncMock(side_effect=RuntimeError("unread"))
    refused = AwaitedHook()
    refused.subscribe(AsyncMock(return_value=[Refusal("⛔ **The module refuses.**")]))
    _gate(monkeypatch, "image_configuration_faults", ["Template **Lineup**: the file is missing."])
    _gate(monkeypatch, "lineup_problems", [])
    _gate(monkeypatch, "team_name_problems", ["**@everyone** cannot be a team's name"])
    _gate(monkeypatch, "placement_confirmation_faults", placement_faults(
        unsettled=["**Liam Lavoie** — not yet placed"],
        channels=["**Pro** has no lineup channel — `/division lineup-channel`."],
        roles=["**Pro**'s role is no longer on the server — `/division amend`."],
    ))
    _gate(monkeypatch, "season_has_divisions", False)
    placements = MagicMock()
    placements.division_lineup = AsyncMock(return_value=[])

    review = await season_review_report.placements_review(
        _season(SeasonStage.PLACEMENTS), None, REVIEWER,
        now=NOW,
        placement_service=placements,
        review_sections_read=AwaitedHook(),
        division_lines_read=AwaitedHook(),
        round_leads_read=AwaitedHook(),
        confirmation_refused=refused,
        driver_names_read=AwaitedHook(),
        division_channel_faults_read=AwaitedHook(),
        **services,
    )

    assert _openings(review)[:-1] == [
        "⛔ **This season's calendar holds dates that have already gone by.**",
        "⛔ **The image module is not correctly configured.**",
        "⛔ **The module refuses.**",
        "⛔ **Some team names break the naming rules.** Each is named at the head of the review. "
        "The season is **not** offered for approval while that stands. The team list is fixed "
        "once the configuration is confirmed, so the season must be cancelled with "
        "`/season cancel` and configured again.",
        "⛔ **Every signup must be settled before placements are confirmed.** 1 signup(s) are "
        "not, each named in the review above. Place each driver with `/driver assign`, turn them "
        "down with `/driver reject`, or finish reviewing their signup — then run "
        "`/season placements-review` again.",
        "⛔ **Every division needs a role the bot can give its drivers.**",
        "⛔ **Every division needs every channel it posts to.**",
    ]
    assert review.faults[-1].startswith(approval_checks.NO_DIVISIONS_REFUSAL)
    assert (review.question, review.evidence) == (None, None)


async def test_a_mid_season_review_names_every_private_fault_in_order_and_withholds_its_question(
    monkeypatch, services
):
    """Season 3 is placing drivers mid-season with a signup unsettled, Pro's role and lineup
    channel gone and a template missing. The review hands back one private fault for each, in that
    order, and neither a question nor evidence."""
    _gate(monkeypatch, "placement_confirmation_faults", placement_faults(
        unsettled=["**Liam Lavoie** — awaiting approval"],
        channels=["**Pro** has no lineup channel — `/division lineup-channel`."],
        roles=["**Pro**'s role is no longer on the server — `/division amend`."],
    ))
    _gate(monkeypatch, "mid_season_configuration_faults",
          ["Template **Lineup**: the file is missing."])
    placements, team_roles = MagicMock(), MagicMock()
    placements.uncommitted_placements = AsyncMock(return_value=[])
    team_roles.runs_reserves = AsyncMock(return_value=True)

    review = await season_review_report.mid_season_review(
        _season(SeasonStage.ONGOING_PLACEMENTS, SeasonStatus.ACTIVE), None, REVIEWER,
        placement_service=placements,
        team_role_service=team_roles,
        driver_names_read=AwaitedHook(),
        division_channel_faults_read=AwaitedHook(),
        **services,
    )

    assert _openings(review) == [
        "⛔ **Every signup must be settled before placements are confirmed.** 1 signup(s) are "
        "not, each named in the review above. Settle them, then run `/season placements-review` "
        "again.",
        "⛔ **Every division needs a role the bot can give its drivers.**",
        "⛔ **Every division needs every channel it posts to.**",
        "⛔ **The image module is not correctly configured.**",
    ]
    assert (review.question, review.evidence) == (None, None)


async def test_a_sound_configuration_review_carries_its_question_and_evidence(services):
    """Season 3 is in Configuration with nothing at fault. The review hands back the question,
    naming its reviewer, with the season's evidence, and tells the reviewer nothing privately."""
    config = MagicMock()
    config.get_server_config = AsyncMock(return_value=SimpleNamespace(
        test_mode_active=False, base_role_id=901, driver_role_id=902
    ))
    services.pop("season_service")

    review = await season_review_report.configuration_review(
        _season(SeasonStage.CONFIGURATION), None, REVIEWER,
        config_service=config,
        review_sections_read=AwaitedHook(),
        configuration_faults=AsyncMock(return_value=[]),
        **services,
    )

    assert review.question is not None
    assert f"Reviewed by <@{REVIEWER}>" in review.question
    assert review.evidence == EVIDENCE
    assert review.faults == []
