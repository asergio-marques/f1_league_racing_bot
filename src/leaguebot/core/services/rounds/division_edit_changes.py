"""`core.division_rename` and `core.division_amend`: `/division rename` and `/division amend`, on
the change queue.

Each a change type of its own on the league lane, registered by the builder: rename for a division
of the season being set up, amend for one of the live season, whose deleted role it also replaces
while that season is raced (below). One SAVE step changes the division's name, or for amend what
was given of its name, tier and role, and writes its `DIVISION_RENAMED` or `DIVISION_AMENDED` audit
entry (the division whole as it stood and as it stands, so that it reads as the division's state
either side rather than as a difference) and the log channel's line, stamped with the queue's
clock, all on the save's own connection. A division given the values it already holds is answered
as such, recording that nothing was changed and writing no audit entry; an amendment changes only
what it was given, so that amending a tier does not rewrite the role.

**A fault in the save stops the lane**, as a failed job does, for the reason `/season setup`'s does
(`season_setup_change.py`): a league admin exists to discard the job and clear the stop.

**The division is judged by its id.** It is read from the name the member typed as the change is
asked for (`ChangeType.fill`) and judged by its id from then on, so that a division deleted
meanwhile is refused as it starts and a division given its name since is never renamed in its
place. Every refusal is the check's, judged at the ask and again as the change starts, in the
league's log channel either time, in the order a manager has always met them: for amend, nothing
given to change; the season not in Placements (for amend, nor being raced), the division not found,
a name the league's rules refuse, a name another division holds (compared without regard to case,
the division's own name excepted, so that correcting `Pro` to `PRO` does not refuse itself) and,
for amend, a tier below 1 or one another division holds. A name or a tier taken by a change asked
just before is thus refused as it starts, in the words it would have met at the ask, rather than
reaching the schema's rule that holds each once per season (`001_baseline.sql`).

**The role amend gives is judged last** (`division_role.py`), as a new division's is: what the bot
can grant at the ask alone, and what else holds it at the ask and again as the change starts. The
role the division already holds is not refused for its holding it.

**Once the season is raced, amend replaces a role no longer on the server and nothing else**
[COR-DIV-030]: in the three ongoing states a role given alone is taken, and a name or a tier, a
cancelled division and a division whose role is still on the server are refused. That is judged at
the ask and again as the change starts, so a second replacement queued behind the first is refused.
Where the league's server is not in the cache nobody can tell whether the role is gone: the ask
refuses, and the check as the change starts lets it through [ARC-ERR-021], the ask having found the
role gone, as `/bot base-role` and `/bot driver-role` let theirs through. The save then plans one
job a driver with a confirmed seat in the division, giving the new role (`role_move_step`, which
ends on a role Discord refuses rather than stopping the lane), and last a job writing the line, so
that it carries how many were given it and who was not [COR-DIV-031].
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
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
from leaguebot.core.models.division import Division, DivisionStatus
from leaguebot.core.models.season import ONGOING_STAGES, Season, SeasonStage, SeasonStatus
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.core.stores import division_store
from leaguebot.core.services.drivers.role_moves import (
    MOVE_ROLES,
    drivers_moved,
    problems_reported,
    role_move_step,
    with_problems,
)
from leaguebot.core.services.rounds.division_role import (
    held_refusal_on,
    refused_in_save,
    role_refusal,
)
from leaguebot.core.services.rounds.round_add_changes import saved_result
from leaguebot.core.services.seasons.season_service import (
    division_amendment_changes_nothing,
    live_season,
    live_season_on,
    validate_division_name,
    validate_division_tier,
)
from leaguebot.core.utils.formatting import format_division_list
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import NOT_SET, replaced

if TYPE_CHECKING:
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService
    from leaguebot.core.services.seasons.season_service import SeasonService

DIVISION_RENAME = "core.division_rename"
DIVISION_AMEND = "core.division_amend"

#: The name of the step that changes the division and writes its audit entry and its line.
SAVE = "save"

#: `/division rename` as the line names it.
RENAME = "/division rename"

#: `/division amend` as the line names it.
AMEND = "/division amend"

#: `/division amend` refused where the season is neither in Placements nor being raced.
AMEND_NOT_NOW = (
    f"❌ `{AMEND}` is only permitted while the season is in placements or, to replace a role no "
    "longer on the server, while it is being raced."
)

#: The name of the step that writes the line of a role's replacement, once its drivers are given it.
CLOSE = "close"

#: The reason Discord's audit log is given for giving a driver the role that replaced a deleted one.
REPLACED_REASON = "Division role replaced"

#: The reply once a league admin has discarded the stopped save of an amendment: nothing was
#: amended.
NOTHING_AMENDED = (
    "Nothing was amended: division **{division}** stands as it was. "
    "Run `/division amend` again."
)

#: The reply once a league admin has discarded the stopped save of a rename: nothing was renamed.
NOTHING_RENAMED = (
    "Nothing was renamed: division **{division}** stands as it was. "
    "Run `/division rename` again."
)


async def division_by_name(
    seasons: "SeasonService", payload: dict[str, Any], name: str
) -> None:
    """Fill *payload* with the division of the season being set up that *name* names, as
    `_name_division` has it."""
    await _name_division(seasons, payload, name, await seasons.get_setup_season())


async def _name_division(
    seasons: "SeasonService", payload: dict[str, Any], name: str, season: Season | None
) -> None:
    """Fill *payload* with the division of *season* that *name* names, without regard to case: its
    own spelling as `division` and its id as `division_id`, which is None, and `division` the typed
    name, where there is none."""
    payload["division"] = name
    payload["division_id"] = None
    if season is None:
        return
    wanted = name.lower()
    division = next(
        (d for d in await seasons.get_divisions(season.id) if d.name.lower() == wanted), None
    )
    if division is not None:
        payload["division"] = division.name
        payload["division_id"] = division.id


async def placed_division(
    seasons: "SeasonService", payload: dict[str, Any], refusal_in_placements: str
) -> tuple[Division, list[Division]] | Verdict:
    """The division the request names by its id and the divisions of the season being set up, or
    the verdict refusing the request: *refusal_in_placements* where no season is being set up or
    it is not yet in Placements, and the division not found where it has gone."""
    season = await seasons.get_setup_season()
    if season is None or season.stage is not SeasonStage.PLACEMENTS:
        return Verdict.refuse(refusal_in_placements)
    held = await seasons.get_divisions(season.id)
    division = next((d for d in held if d.id == payload["division_id"]), None)
    if division is None:
        return Verdict.refuse(f"❌ Division `{payload['division']}` not found.")
    return division, held


def name_taken(name: str, division: Division, held: list[Division]) -> Verdict | None:
    """The verdict refusing *name* where a division other than *division* holds it, else None."""
    if any(d.name.lower() == name.lower() for d in held if d.id != division.id):
        return Verdict.refuse(f"❌ A division named **{name}** already exists.")
    return None


def division_values(division: Division) -> dict[str, Any]:
    """*division* as the audit entry holds it."""
    return {
        "name": division.name,
        "tier": division.tier,
        "mention_role_id": division.mention_role_id,
    }


async def held_division(
    seasons: "SeasonService", db: aiosqlite.Connection, payload: dict[str, Any]
) -> Division:
    """The division the request names by its id, as *db* holds it, or a LookupError where the
    check, made as the change started, has been overtaken."""
    season = await seasons.get_setup_season_on(db)
    if season is None:
        raise LookupError("no season is being set up")
    division = next(
        (d for d in await seasons.get_divisions_on(db, season.id)
         if d.id == payload["division_id"]),
        None,
    )
    if division is None:
        raise LookupError(f"no division named {payload['division']} is being set up")
    return division


def listing(divisions: list[Division]) -> list[dict[str, Any]]:
    """*divisions* as a result holds them, for the reply to list."""
    return [{"name": d.name, "tier": d.tier, "role_id": d.mention_role_id} for d in divisions]


def listed(saved: dict[str, Any]) -> str:
    """The divisions a saved result holds, as the reply lists them."""
    return format_division_list(
        [
            Division(
                id=0, season_id=0, name=d["name"], mention_role_id=d["role_id"],
                tier=d["tier"],
            )
            for d in saved["divisions"]
        ]
    )


def _rename_check(seasons: "SeasonService") -> Callable[[CheckContext], Awaitable[Verdict]]:
    async def check(ctx: CheckContext) -> Verdict:
        """The refusals, in the order they come, each read from the database."""
        payload = ctx.payload
        found = await placed_division(
            seasons, payload,
            f"❌ `{RENAME}` can only be used while the season is in placements.",
        )
        if isinstance(found, Verdict):
            return found
        division, held = found
        new_name = str(payload["new_name"])
        refusal = validate_division_name(new_name)
        if refusal is not None:
            return Verdict.refuse(f"❌ {refusal}")
        return name_taken(new_name, division, held) or Verdict.go()

    return check


def _rename_save(
    seasons: "SeasonService",
) -> Callable[[aiosqlite.Connection, StepContext], Awaitable[StepResult]]:
    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Rename the division and write its audit entry and its line; or, where it already bears
        the name, record that nothing was changed."""
        payload = ctx.payload
        division = await held_division(seasons, db, payload)
        new_name = str(payload["new_name"])
        if division_amendment_changes_nothing(division, new_name=new_name):
            line = (
                f"{ctx.named} | {RENAME} | Nothing changed\n"
                f"  division: {division.name}\n"
                "  reason: it already bears that name"
            )
            return StepResult(
                result={"outcome": "unchanged", "division": division.name}, lines=(line,)
            )
        await division_store.rename(db, division.id, new_name)
        before = division_values(division)
        line = (
            f"{ctx.named} | {RENAME} | Success\n"
            f"  name: {replaced(new_name, division.name)}"
        )
        return StepResult(
            result={
                "outcome": "renamed",
                "old_name": division.name,
                "new_name": new_name,
                "divisions": listing(await seasons.get_divisions_on(db, division.season_id)),
            },
            audits=(
                AuditRecord(
                    "DIVISION_RENAMED", before, {**before, "name": new_name},
                    division_id=division.id,
                ),
            ),
            lines=(line,),
        )

    return save


def _rename_doing(payload: dict[str, Any]) -> str:
    return f"Renaming division **{payload['division']}** to **{payload['new_name']}**"


def _rename_outcome(ctx: OutcomeContext) -> str:
    saved = saved_result(ctx)
    match saved.get("outcome"):
        case "renamed":
            return (
                f"✅ Division **{saved['old_name']}** renamed to **{saved['new_name']}**.\n\n"
                + listed(saved)
            )
        case "unchanged":
            return (
                f"ℹ️ Division **{saved['division']}** is already named "
                f"**{saved['division']}**. Nothing was changed."
            )
        case _:
            return NOTHING_RENAMED.format(division=ctx.payload["division"])


def division_rename_change(*, seasons: "SeasonService") -> ChangeType:
    """The `core.division_rename` change type, for the builder to register: *seasons* is what the
    fill and the check read the season being set up and its divisions through, and the save reads
    and changes the division through."""

    async def fill(ctx: CheckContext) -> None:
        await division_by_name(seasons, ctx.payload, str(ctx.payload["current_name"]))

    return ChangeType(
        kind=DIVISION_RENAME,
        opening=(PlannedStep(SAVE),),
        steps={SAVE: Step(SAVE, StepKind.SAVE, _rename_save(seasons))},
        check=_rename_check(seasons),
        key=lambda payload: f"{DIVISION_RENAME}|{json.dumps(payload, sort_keys=True)}",
        doing=_rename_doing,
        outcome=_rename_outcome,
        fill=fill,
        lane=lambda _payload: LEAGUE_LANE,
        writes=("divisions",),
    )


async def _replacement_check(
    seasons: "SeasonService", ctx: CheckContext, season_id: int
) -> Verdict:
    """The refusals of `/division amend` while the season *season_id* is raced, in the order they
    come, each read from the database and the server."""
    payload = ctx.payload
    if payload["new_name"] is not None or payload["tier"] is not None:
        return Verdict.refuse(f"{AMEND_NOT_NOW} Give `role` alone.")
    held = await seasons.get_divisions(season_id)
    division = next((d for d in held if d.id == payload["division_id"]), None)
    if division is None:
        return Verdict.refuse(f"❌ Division `{payload['division']}` not found.")
    if division.status == DivisionStatus.CANCELLED:
        return Verdict.refuse(
            f"❌ Division **{division.name}** is cancelled, so its role cannot be replaced."
        )
    guild = await league_guild(ctx.bot)
    if guild is None:
        if ctx.change_id is None:
            return Verdict.refuse(
                "❌ I cannot see the league's server just now, so I cannot tell whether the role "
                f"of division **{division.name}** is gone. Try again in a moment."
            )
    elif guild.get_role(division.mention_role_id) is not None:
        return Verdict.refuse(
            f"❌ The role of division **{division.name}** is still on the server, so it cannot be "
            "changed while the season is being raced."
        )
    refused = await role_refusal(ctx, int(payload["role_id"]), division_id=division.id)
    return refused or Verdict.go()


def _amend_check(seasons: "SeasonService") -> Callable[[CheckContext], Awaitable[Verdict]]:
    async def check(ctx: CheckContext) -> Verdict:
        """The refusals, in the order they come, each read from the database."""
        payload = ctx.payload
        new_name, tier = payload["new_name"], payload["tier"]
        if new_name is None and tier is None and payload["role_id"] is None:
            return Verdict.refuse("❌ Provide at least one of: `new_name`, `tier`, `role`.")
        season = await live_season(ctx.db_path)
        if season is not None and season.stage in ONGOING_STAGES:
            return await _replacement_check(seasons, ctx, season.id)
        found = await placed_division(seasons, payload, AMEND_NOT_NOW)
        if isinstance(found, Verdict):
            return found
        division, held = found
        if new_name is not None:
            refusal = validate_division_name(str(new_name))
            if refusal is not None:
                return Verdict.refuse(f"❌ {refusal}")
            taken = name_taken(str(new_name), division, held)
            if taken is not None:
                return taken
        if tier is not None:
            refusal = validate_division_tier(
                int(tier), [d.tier for d in held if d.id != division.id]
            )
            if refusal is not None:
                return Verdict.refuse(f"⛔ {refusal}")
        if payload["role_id"] is not None:
            refused = await role_refusal(ctx, int(payload["role_id"]), division_id=division.id)
            if refused is not None:
                return refused
        return Verdict.go()

    return check


def _set_to(value: str, was: str, *, same: bool) -> str:
    """*value* with the one it replaced, or alone where the division already held it."""
    return value if same else replaced(value, was)


async def _live_division(
    seasons: "SeasonService", db: aiosqlite.Connection, payload: dict[str, Any]
) -> tuple[Season, Division]:
    """The live season and the division of it the request names by its id, as *db* holds them, or a
    LookupError where the check, made as the change started, has been overtaken."""
    season = await live_season_on(db)
    if season is None:
        raise LookupError("no season is live")
    division = next(
        (d for d in await seasons.get_divisions_on(db, season.id)
         if d.id == payload["division_id"]),
        None,
    )
    if division is None:
        raise LookupError(f"the live season holds no division named {payload['division']}")
    return season, division


def _role_given(payload: dict[str, Any], held: int | None) -> str:
    """The role as the line states it: the one given, with the one the division *held* before."""
    was = f"<@&{held}>" if held else NOT_SET
    same = int(payload["role_id"]) == held
    return f"  role: {_set_to(str(payload['role_name']), was, same=same)}"


def _success_line(named: str, division: str, given: list[str]) -> str:
    """The log channel's line of an amendment of *division*: *given* is what follows its name."""
    return "\n".join([f"{named} | {AMEND} | Success", f"  division: {division}", *given])


def _amend_save(
    seasons: "SeasonService", roles: "TeamRoleService"
) -> Callable[[aiosqlite.Connection, StepContext], Awaitable[StepResult]]:
    async def save(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Change what was given of the division and write its audit entry and its line; or, where
        the division already holds every value given, record that nothing was changed. A role
        something else has taken since the check writes nothing but the refusal. While the season
        is raced the line is left to the closing job, after the jobs planned here that give each
        confirmed driver of the division the new role."""
        payload = ctx.payload
        season, division = await _live_division(seasons, db, payload)
        new_name, tier, role_id = payload["new_name"], payload["tier"], payload["role_id"]
        if division_amendment_changes_nothing(
            division, new_name=new_name, tier=tier, role_id=role_id
        ):
            line = (
                f"{ctx.named} | {AMEND} | Nothing changed\n"
                f"  division: {division.name}\n"
                "  reason: the values given are the ones it holds"
            )
            return StepResult(
                result={"outcome": "unchanged", "division": division.name}, lines=(line,)
            )
        if role_id is not None:
            refusal = await held_refusal_on(db, int(role_id), division_id=division.id)
            if refusal is not None:
                return refused_in_save(ctx, refusal)
        before = division_values(division)
        after: dict[str, Any] = {
            "name": new_name if new_name is not None else division.name,
            "tier": tier if tier is not None else division.tier,
            "mention_role_id": role_id if role_id is not None else division.mention_role_id,
        }
        await division_store.amend(
            db, division.id, name=after["name"], tier=after["tier"],
            role_id=after["mention_role_id"],
        )
        audit = AuditRecord("DIVISION_AMENDED", before, after, division_id=division.id)
        result: dict[str, Any] = {
            "division": division.name,
            "divisions": listing(await seasons.get_divisions_on(db, division.season_id)),
        }
        if season.status is SeasonStatus.ACTIVE:
            moves = tuple(
                PlannedStep(
                    MOVE_ROLES,
                    {"user_id": user_id, "revoke": [], "grant": [after["mention_role_id"]]},
                )
                for user_id in await roles.division_user_ids_on(db, division.id)
            )
            return StepResult(
                result={**result, "outcome": "replaced", "was_role_id": before["mention_role_id"]},
                audits=(audit,),
                then=(*moves, PlannedStep(CLOSE)),
            )
        given = []
        if new_name is not None:
            given.append(f"  name: {_set_to(new_name, before['name'], same=new_name == before['name'])}")
        if tier is not None:
            given.append(f"  tier: {_set_to(str(tier), str(before['tier']), same=tier == before['tier'])}")
        if role_id is not None:
            given.append(_role_given(payload, before["mention_role_id"]))
        return StepResult(
            result={**result, "outcome": "amended"},
            audits=(audit,),
            lines=(_success_line(ctx.named, division.name, given),),
        )

    return save


def _amend_close_step() -> Step:
    """The job that writes the line of a role's replacement, last, so that it carries how many
    drivers were given the new role and each who could not be."""

    async def close(_db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        saved = saved_result(ctx)
        line = _success_line(
            ctx.named,
            saved["division"],
            [
                _role_given(ctx.payload, saved["was_role_id"]),
                f"  given to: {drivers_moved(ctx)} driver(s)",
                *(f"  not done: {each}" for each in problems_reported(ctx)),
            ],
        )
        return StepResult(result={"closed": True}, lines=(line,))

    async def describe(_ctx: StepContext) -> str:
        return f"recording `{AMEND}`"

    return Step(CLOSE, StepKind.SAVE, close, describe=describe)


def _amend_doing(payload: dict[str, Any]) -> str:
    return f"Amending division **{payload['division']}**"


def _amend_outcome(ctx: OutcomeContext) -> str:
    saved = saved_result(ctx)
    if saved.get("refused"):
        return str(saved["refused"])
    match saved.get("outcome"):
        case "replaced":
            first = (
                f"✅ Division **{saved['division']}** amended. Its role is now "
                f"<@&{ctx.payload['role_id']}>, given to {drivers_moved(ctx)} driver(s)."
            )
            return with_problems(first, ctx) + "\n\n" + listed(saved)
        case "amended":
            return f"✅ Division **{saved['division']}** amended.\n\n" + listed(saved)
        case "unchanged":
            return (
                f"ℹ️ Division **{saved['division']}** already holds those values. "
                "Nothing was changed."
            )
        case _:
            return NOTHING_AMENDED.format(division=ctx.payload["division"])


def division_amend_change(*, seasons: "SeasonService", roles: "TeamRoleService") -> ChangeType:
    """The `core.division_amend` change type, for the builder to register: *seasons* is what the
    fill, the check and the save read the live season's divisions through, and *roles* reads the
    drivers of a division whose role is replaced and gives them the new one."""

    async def fill(ctx: CheckContext) -> None:
        await _name_division(
            seasons, ctx.payload, str(ctx.payload["name"]), await live_season(ctx.db_path)
        )

    return ChangeType(
        kind=DIVISION_AMEND,
        opening=(PlannedStep(SAVE),),
        steps={
            SAVE: Step(SAVE, StepKind.SAVE, _amend_save(seasons, roles)),
            MOVE_ROLES: role_move_step(roles, reason=REPLACED_REASON),
            CLOSE: _amend_close_step(),
        },
        check=_amend_check(seasons),
        key=lambda payload: f"{DIVISION_AMEND}|{json.dumps(payload, sort_keys=True)}",
        doing=_amend_doing,
        outcome=_amend_outcome,
        fill=fill,
        lane=lambda _payload: LEAGUE_LANE,
        writes=("divisions",),
    )


__all__ = [
    "AMEND_NOT_NOW",
    "DIVISION_AMEND",
    "DIVISION_RENAME",
    "NOTHING_AMENDED",
    "NOTHING_RENAMED",
    "division_amend_change",
    "division_rename_change",
]
