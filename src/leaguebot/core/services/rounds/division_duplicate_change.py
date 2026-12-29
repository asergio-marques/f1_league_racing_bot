"""`core.division_duplicate`: `/division duplicate`, on the change queue.

One SAVE step inserts the copy into the season being set up, copies each round of the source into
it with its moment moved by the offset and renumbers the copies, seeds its teams from the league's
list (the Reserve team included), and writes its `DIVISION_DUPLICATED` audit entry and the log
channel's line, stamped with the queue's clock, all on the save's own connection, so that no
division is ever left with its rounds and no teams. The copy inherits none of the source's
channels.

**A fault in the save stops the lane**, as a failed job does, for the reason `/season setup`'s does
(`season_setup_change.py`): a league admin exists to discard the job and clear the stop.

**The source is judged by its id.** It is read from the name the member typed as the change is
asked for (`ChangeType.fill`) and named as it is stored from then on, so that a division deleted
meanwhile is refused as it starts and a division given its name since is never copied in its
place. Every refusal is the check's, judged at the ask and again as the change starts, in the
league's log channel either time, in the order a manager has always met them: the season not in
Placements, a tier below 1, the source not found, a name the league's rules refuse, a name the
season holds already and a tier it holds already. A name or a tier taken by a copy asked just
before is thus refused as it starts, in the words it would have met at the ask, rather than
reaching the schema's rule that holds each once per season (`001_baseline.sql`).
The role is judged last (`division_role.py`): what the bot can grant at the ask alone, and what
else holds it each time and again in the save, which then writes nothing but the refusal's line.
An offset that moves a round of the source beyond the dates a datetime holds is no refusal: the
check works the shifted moments out, so it raises at the ask, to the general failure reply, with
nothing queued and the lane running, rather than faulting the save and stopping the lane.

**The warnings are the reply's, never a refusal:** a shifted moment in the past, judged against the
queue's clock as the copy is saved, and rounds shifted onto one moment, each given once.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.framework.models.change import (
    AuditRecord,
    LEAGUE_LANE,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.season import SeasonStage
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.core.services.rounds.division_edit_changes import (
    division_by_name,
    held_division,
    listed,
    listing,
)
from leaguebot.core.services.rounds.division_role import (
    held_refusal_on,
    refused_in_save,
    role_refusal,
)
from leaguebot.core.services.rounds.round_add_changes import saved_result
from leaguebot.core.services.seasons.season_service import validate_division_name, validate_division_tier
from leaguebot.core.utils.formatting import format_round_list
from leaguebot.utils.messages import discord_ts

if TYPE_CHECKING:
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.core.services.drivers.team_service import TeamService

KIND = "core.division_duplicate"

#: The name of the step that copies the division, seeds its teams and writes its audit entry and
#: its line.
SAVE = "save"

#: The command as the line names it.
COMMAND = "/division duplicate"

#: The reply once a league admin has discarded the stopped save: nothing was duplicated.
DISCARDED = "Nothing was duplicated: no division was created. Run `/division duplicate` again."


def _delta(payload: dict[str, Any]) -> timedelta:
    """The offset as the time each round of the source is moved by."""
    return timedelta(days=payload["day_offset"], hours=payload["hour_offset"])


def _offset(payload: dict[str, Any]) -> str:
    """The offset as the reply and the line give it."""
    return f"{payload['day_offset']:+}d {payload['hour_offset']:+}h"


def _check(seasons: "SeasonService") -> Callable[[CheckContext], Awaitable[Verdict]]:
    async def check(ctx: CheckContext) -> Verdict:
        """The refusals, in the order they come, each read from the database."""
        payload = ctx.payload
        season = await seasons.get_setup_season()
        if season is None or season.stage is not SeasonStage.PLACEMENTS:
            return Verdict.refuse(
                f"❌ `{COMMAND}` can only be used while the season is in placements."
            )
        tier, new_name = int(payload["tier"]), str(payload["new_name"])
        refusal = validate_division_tier(tier, [])
        if refusal is not None:
            return Verdict.refuse(f"⛔ {refusal}")
        held = await seasons.get_divisions(season.id)
        if all(d.id != payload["division_id"] for d in held):
            return Verdict.refuse(f"❌ Division `{payload['division']}` not found in this season.")
        refusal = validate_division_name(new_name)
        if refusal is not None:
            return Verdict.refuse(f"❌ {refusal}")
        if any(d.name.lower() == new_name.lower() for d in held):
            return Verdict.refuse(f"❌ A division named **{new_name}** already exists.")
        refusal = validate_division_tier(tier, [d.tier for d in held])
        if refusal is not None:
            return Verdict.refuse(f"⛔ {refusal}")
        # The shifted moments are worked out here for the error they may raise: an offset that
        # moves a round beyond the dates a datetime holds fails at the ask, rather than in the
        # save, where a fault would stop the lane.
        delta = _delta(payload)
        _shifted_moments = [
            rnd.scheduled_at + delta
            for rnd in await seasons.get_division_rounds(payload["division_id"])
        ]
        return await role_refusal(ctx, int(payload["role_id"])) or Verdict.go()

    return check


def _warnings(moments: list[datetime], now: datetime) -> list[str]:
    """The warnings the copy's *moments* earn, judged against *now*, each given once."""
    warnings: list[str] = []
    for moment in moments:
        if moment < now:
            warnings.append(
                f"⚠️ One or more shifted datetimes are in the past: {discord_ts(moment)}"
            )
            break
    for moment, count in Counter(moments).items():
        if count > 1:
            warnings.append(
                f"⚠️ Multiple rounds share the same shifted datetime: {discord_ts(moment)}"
            )
            break
    return warnings


def _save(
    seasons: "SeasonService", teams: "TeamService", now: Callable[[], datetime]
) -> Callable[[aiosqlite.Connection, StepContext], Awaitable[StepResult]]:
    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Copy the division, seed its teams, and write its audit entry and its line, one save. A
        role something else has taken since the check writes nothing but the refusal."""
        payload = ctx.payload
        held = await held_refusal_on(db, int(payload["role_id"]))
        if held is not None:
            return refused_in_save(ctx, held)
        source = await held_division(seasons, db, payload)
        division = await seasons.duplicate_division_on(
            db, source.id, name=str(payload["new_name"]), role_id=int(payload["role_id"]),
            tier=int(payload["tier"]),
            offset=_delta(payload),
        )
        await teams.seed_division_teams_on(db, division.id)
        rounds = await seasons.get_division_rounds_on(db, division.id)
        new = {
            "division_id": division.id,
            "season_id": division.season_id,
            "name": division.name,
            "tier": division.tier,
            "mention_role_id": division.mention_role_id,
            "source_division_id": source.id,
            "day_offset": payload["day_offset"],
            "hour_offset": payload["hour_offset"],
        }
        offset = _offset(payload)
        line = (
            f"{ctx.named} | {COMMAND} | Success\n"
            f"  source: {source.name}\n"
            f"  new division: {division.name}, tier: {division.tier}\n"
            f"  offset: {offset}"
        )
        return StepResult(
            result={
                "outcome": "duplicated",
                "name": division.name,
                "tier": division.tier,
                "source": source.name,
                "offset": offset,
                "divisions": listing(await seasons.get_divisions_on(db, division.season_id)),
                "rounds": format_round_list(rounds),
                "warnings": _warnings([r.scheduled_at for r in rounds], now()),
            },
            audits=(
                AuditRecord(
                    "DIVISION_DUPLICATED", dict.fromkeys(new), new, division_id=division.id
                ),
            ),
            lines=(line,),
        )

    return save


def _doing(payload: dict[str, Any]) -> str:
    return (
        f"Duplicating division **{payload['division']}** as **{payload['new_name']}** "
        f"(Tier {payload['tier']})"
    )


def _outcome(ctx: OutcomeContext) -> str:
    saved = saved_result(ctx)
    if saved.get("refused"):
        return str(saved["refused"])
    if saved.get("outcome") != "duplicated":
        return DISCARDED
    warned = "".join(f"\n{warning}" for warning in saved["warnings"])
    return (
        f"✅ Division **{saved['name']}** (Tier {saved['tier']}) created from "
        f"**{saved['source']}** (offset: {saved['offset']}).\n\n"
        + listed(saved)
        + f"\n\n**{saved['name']} rounds:**\n{saved['rounds']}"
        + warned
    )


def division_duplicate_change(
    *, seasons: "SeasonService", teams: "TeamService", now: Callable[[], datetime]
) -> ChangeType:
    """The `core.division_duplicate` change type, for the builder to register: *seasons* is what
    the fill, the check and the save read and write the season's divisions and rounds through,
    *teams* what the save seeds the copy's teams through, and *now* the queue's clock, which the
    warnings are judged against."""

    async def fill(ctx: CheckContext) -> None:
        await division_by_name(seasons, ctx.payload, str(ctx.payload["source_name"]))

    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(SAVE),),
        steps={SAVE: Step(SAVE, StepKind.SAVE, _save(seasons, teams, now))},
        check=_check(seasons),
        key=lambda payload: f"{KIND}|{json.dumps(payload, sort_keys=True)}",
        doing=_doing,
        outcome=_outcome,
        fill=fill,
        lane=lambda _payload: LEAGUE_LANE,
        writes=("divisions", "rounds", "team_instances", "team_seats"),
    )


__all__ = ["DISCARDED", "KIND", "division_duplicate_change"]
