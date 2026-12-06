"""`/round rearm` and `/season rearm`: the commands that ask a round's timed work armed again (#718).

`/round rearm division round` asks one round's re-arming (`season.round.rearm`), and `/round
rearm division` with no round asks the re-arming of every round of the division
(`season.rounds.rearm`); both are a league manager's. `/season rearm`, a league admin's, asks the
re-arming of every round of the season. Each command only resolves the names and asks: the
season's gates are the change's check. The queue is not run here; `test_round_rearm_change.py`
and `test_rounds_rearm_change.py` run what is asked.

Every test runs the command on `tests/support/season_league.py`'s `ongoing_league`.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    member_interaction,
    tier_member,
)
from tests.support.season_league import (
    ADMIN_ID,
    PRO,
    SEASON_ID,
    SEASON_NUMBER,
    ongoing_league,
    reply,
    round_id,
)
from tests.support.undecorate import undecorate

MANAGER_ID = 78
MANAGER_NAMED = "Manager (`<@78>`)"
ADMIN_NAMED = "Admin (`<@77>`)"
NOT_YET = "#718: there is no `/round rearm` or `/season rearm` command"


def _interaction(league: Any, command: str) -> Any:
    """League manager 78's interaction with `/round rearm`, or league admin 77's with `/season
    rearm`."""
    if command == "round rearm":
        user = tier_member("manager", member_id=MANAGER_ID, display_name="Manager")
    else:
        user = tier_member("admin", member_id=ADMIN_ID, display_name="Admin")
    interaction = member_interaction(league.bot, user=user)
    interaction.guild = league.guild
    interaction.command = SimpleNamespace(qualified_name=command)
    return interaction


async def _round_rearm(league: Any, division: str, number: int | None = None) -> Any:
    """Run `/round rearm` for *division*, and round *number* where given; the queue is not run."""
    from leaguebot.core.cogs.round_cog import RoundCog

    interaction = _interaction(league, "round rearm")
    if number is None:
        await undecorate(RoundCog.round_rearm)(league.round_cog, interaction, division)
    else:
        await undecorate(RoundCog.round_rearm)(league.round_cog, interaction, division, number)
    return interaction


async def _season_rearm(league: Any) -> Any:
    """Run `/season rearm`; the queue is not run."""
    from leaguebot.core.cogs.season_cog import SeasonCog

    interaction = _interaction(league, "season rearm")
    await undecorate(SeasonCog.season_rearm)(league.cog, interaction)
    return interaction


async def _asked(league: Any) -> list[tuple[str, dict[str, Any]]]:
    return [(row["kind"], json.loads(row["payload"]))
            for row in await change_rows(league.db_path)
            if row["kind"] in ("season.round.rearm", "season.rounds.rearm")]


@pytest.mark.xfail(strict=True, reason=NOT_YET)
async def test_rearming_a_round_asks_the_queue_with_the_round(tmp_path):
    """A league manager runs `/round rearm` for round 3 of Pro, Not run, in the ongoing season
    3. It asks the queue for round 3's re-arming, naming the round, its division and
    `/round rearm`, and leaving what the round owes to be judged when it runs (no "clean-ups
    only"); the manager is answered at once "Arming round 3 in **Pro** again"."""
    league = await ongoing_league(tmp_path)

    interaction = await _round_rearm(league, "Pro", 3)

    [(kind, payload)] = await _asked(league)
    assert kind == "season.round.rearm"
    assert payload["round_id"] == round_id(PRO, 3)
    assert payload["round_number"] == 3
    assert (payload["division_id"], payload["division_name"]) == (PRO, "Pro")
    assert payload["command"] == "/round rearm"
    assert "cleanups_only" not in payload
    assert "Arming round 3 in **Pro** again" in acknowledgement(interaction)


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize("form", ["division", "season"])
async def test_rearming_a_division_or_the_season_asks_for_their_rounds(tmp_path, form):
    """(division) A league manager runs `/round rearm` for Pro with no round number; (season) a
    league admin runs `/season rearm`. Each asks the queue for one request covering the rounds
    of Pro, or of the whole of season 3 (no division), and the member is answered at once
    "Arming the rounds of **Pro** again", or "Arming the rounds of season 3 again"."""
    league = await ongoing_league(tmp_path)

    if form == "division":
        interaction = await _round_rearm(league, "Pro")
        division, said = (PRO, "Pro"), "Arming the rounds of **Pro** again"
    else:
        interaction = await _season_rearm(league)
        division, said = (None, None), f"Arming the rounds of season {SEASON_NUMBER} again"

    [(kind, payload)] = await _asked(league)
    assert kind == "season.rounds.rearm"
    assert (payload["season_id"], payload["season_number"]) == (SEASON_ID, SEASON_NUMBER)
    assert (payload.get("division_id"), payload.get("division_name")) == division
    assert said in acknowledgement(interaction)


@pytest.mark.xfail(strict=True, reason=NOT_YET)
@pytest.mark.parametrize("case", [
    "division not found", "round not found", "no season", "no season, /season rearm",
])
async def test_every_round_rearm_refusal_is_recorded(tmp_path, case):
    """(division not found) `/round rearm` for division "Nope": "❌ Division `Nope` not found.";
    (round not found) for round 9 of Pro, which has four: "❌ Round 9 not found in division
    `Pro`."; (no season) season 3 completed, so no season is being raced, for `/round rearm` of
    round 3 of Pro or for `/season rearm`: refused with a ❌ reply. Each time nothing is asked of
    the queue and the log channel records one refusal of the command for the member."""
    league = await ongoing_league(tmp_path)
    if case.startswith("no season"):
        await league.write(
            "UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED' WHERE id = ?", SEASON_ID
        )

    if case == "no season, /season rearm":
        interaction = await _season_rearm(league)
        command, named = "/season rearm", ADMIN_NAMED
    else:
        division, number = {"division not found": ("Nope", 3), "round not found": ("Pro", 9),
                            "no season": ("Pro", 3)}[case]
        interaction = await _round_rearm(league, division, number)
        command, named = "/round rearm", MANAGER_NAMED

    if case == "division not found":
        assert reply(interaction) == "❌ Division `Nope` not found."
    elif case == "round not found":
        assert reply(interaction) == "❌ Round 9 not found in division `Pro`."
    else:
        assert reply(interaction).startswith("❌")
    assert await _asked(league) == []
    refusals = [line for line in league.bot.log_channel.sent
                if line.startswith(f"⛔ `{command}` refused for {named} — ")]
    assert len(refusals) == 1, league.bot.log_channel.sent
