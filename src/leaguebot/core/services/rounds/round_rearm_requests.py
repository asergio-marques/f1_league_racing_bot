"""What every request to arm a round's timed work again shares, and the request for many rounds.

A league manager's `/round rearm` is carried out as the bot's re-arming after a refused
cancellation is (`round_amend_change.round_rearm_change`); this module holds the words that
tell the two apart and the stages of a season in which a manager's request is carried out.

**`season.rounds.rearm` is the request for a division's rounds or the season's** (a league
manager's `/round rearm` with no round, a league admin's `/season rearm`). It is judged against
the season as `/round rearm` is, at the ask and again when it runs. Its one job reads the rounds
as they stand, asks one re-arming of each that still owes timed work (`rearm_owed`), and so arms
no lead itself: the re-armings it asks, the bot's, each judge their own round when they run, and
each logs its own line as it is armed. Its reply names the rounds being armed and those with
nothing left. A league admin's Discard of it leaves every round as it stands.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.core.models.round import RearmOwed, rearm_owed
from leaguebot.core.models.season import ONGOING_STAGES, SeasonStage, SeasonStatus
from leaguebot.core.services.cancellations.cancellation_changes import ROUND_REARM
from leaguebot.core.services.seasons.season_end_changes import season_end_in_hand, season_end_refusal
from leaguebot.framework.models.change import FollowOn, PlannedStep, StepKind, StepResult, Verdict
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    StepView,
)

if TYPE_CHECKING:
    from leaguebot.core.services.seasons.season_service import SeasonService

__all__ = [
    "DISCARD_WARNING",
    "REARM_COMMAND",
    "REARM_NOTHING",
    "REARM_STAGES",
    "ROUNDS_REARM",
    "SEASON_REARM_COMMAND",
    "not_armed_again",
    "not_armed_many",
    "rearm_payload",
    "rearm_stage_refusal",
    "rearm_season_refusal",
    "rounds_rearm_change",
]

#: The command a re-arming asked for by a league manager names in its payload, as a refused
#: `/round cancel` names the cancellation. It tells the two askers apart: only this one is judged
#: for what the round owes when it runs, and for the season's stage.
REARM_COMMAND = "/round rearm"

#: The league admin's command that asks every round of the season re-armed.
SEASON_REARM_COMMAND = "/season rearm"

#: The kind of the request to arm a division's rounds, or the season's, again.
ROUNDS_REARM = "season.rounds.rearm"

#: The stages of a season in which a request to arm a round's timed work again is carried out:
#: while it is raced, and while it is pending completion, where only the next-day clean-ups of a
#: finished round can still be owed.
REARM_STAGES: frozenset[SeasonStage] = ONGOING_STAGES | {SeasonStage.PENDING_COMPLETION}

#: What the stop notice of a re-arming's judging or arming says a Discard leaves: a re-arming that
#: can be discarded is put right by asking for it again once the fault is cleared.
DISCARD_WARNING = (
    "A Discard leaves this round's timed work as it stands, perhaps with none: run `/round rearm` "
    "for it once the fault is cleared."
)


def not_armed_again(number: object, division: str) -> str:
    """How a re-arming whose judging or arming a league admin discarded names its round: not
    armed, and what puts it right."""
    return (
        f"the timed work of round {number} in **{division}** was not armed again, and a league "
        "admin discarded it; run `/round rearm` once the fault is cleared"
    )

#: What a league manager is told of a round with no timed work left to arm: *called* is "Round N in
#: **Division**".
REARM_NOTHING = "✅ {called} had no timed work left to arm. Nothing was changed."


async def rearm_season_refusal(
    ctx: CheckContext, seasons: "SeasonService", *, command: str = REARM_COMMAND
) -> str | None:
    """The refusal of a member's request to arm timed work again, which its season gives, or None.

    In the order a cancellation's check makes them: the season's own end in hand, naming its job,
    judged only as the request is asked (`CheckContext.change_id` is None); then a season that is
    not being raced or pending completion, and one archived. *command* is the command the member
    typed, "/round rearm" or "/season rearm".
    """
    season = await seasons.get_confirmed_season()
    if season is not None and ctx.change_id is None:
        hand = await season_end_in_hand(ctx.db_path, season.id)
        if hand is not None:
            return season_end_refusal(None, hand, season.season_number)
    if season is None or season.stage not in REARM_STAGES:
        return await rearm_stage_refusal(seasons, command)
    return None


async def rearm_stage_refusal(seasons: "SeasonService", command: str) -> str:
    """The refusal of a request to arm timed work again while no season is being raced or pending
    completion: the season is archived, or the command is not available."""
    latest = await seasons.get_season_for_server()
    if latest is not None and latest.status in (SeasonStatus.COMPLETED, SeasonStatus.CANCELLED):
        return f"❌ Season {latest.season_number} is archived and cannot be modified."
    return f"❌ `{command}` is available only while the season is ongoing or pending completion."


def rearm_payload(
    *, round_id: int, round_number: int, division_id: int, division_name: str,
    asked_as: str = REARM_COMMAND,
) -> dict[str, Any]:
    """The payload of one round's re-arming asked for by `/round rearm`, or for each round of a
    division or the season: it names the command and carries no scope, which the change judges
    when it runs. *asked_as* is the command the member typed, which the log line of the round's
    arming names: "/season rearm" for a round of the season's request."""
    return {
        "round_id": round_id,
        "round_number": round_number,
        "division_id": division_id,
        "division_name": division_name,
        "command": REARM_COMMAND,
        "asked_as": asked_as,
    }


#: What the reply says of a request for many rounds whose rounds all owe nothing.
_NONE_LEFT = "✅ None of the rounds of {where} had timed work left to arm. Nothing was changed."
DIVISION_GONE = "⛔ That division no longer exists. **Nothing has been changed.**"
_DISCARD_MANY = (
    "A Discard leaves every round's timed work as it stands, perhaps with none: run `/round rearm` "
    "for the division, or `/season rearm` for the season, once the fault is cleared."
)
READ = "read"


def _where(payload: dict[str, Any]) -> str:
    """The rounds a request covers, as the reply names them: "**Pro**", or "season 3"."""
    if payload.get("division_id") is None:
        return f"season {payload['season_number']}"
    return f"**{payload['division_name']}**"


def _command_of(payload: dict[str, Any]) -> str:
    return REARM_COMMAND if payload.get("division_id") is not None else SEASON_REARM_COMMAND


def rounds_rearm_change(*, seasons: "SeasonService") -> ChangeType:
    """The change that asks every round of a division, or of the season, to be armed again.

    The payload is ``{"season_id", "season_number", "division_id", "division_name"}``, the two
    division entries None for the season. A member's request is refused by the season as a single
    round's is (`rearm_season_refusal`), by a season that is not the one it was asked of, and by a
    division since gone.
    """

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        command = _command_of(payload)
        refusal = await rearm_season_refusal(ctx, seasons, command=command)
        if refusal is not None:
            return Verdict.refuse(refusal)
        season = await seasons.get_confirmed_season()
        if season is None or season.id != int(payload["season_id"]):
            return Verdict.refuse(await rearm_stage_refusal(seasons, command))
        if payload.get("division_id") is not None:
            if await seasons.get_division(int(payload["division_id"])) is None:
                return Verdict.refuse(DIVISION_GONE)
        return Verdict.go()

    async def read(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Read the rounds as they stand and ask one re-arming of each that owes timed work."""
        payload = ctx.payload
        query = (
            "SELECT r.id, r.round_number, r.status, r.not_held, d.id AS division_id, "
            "d.name AS division_name FROM rounds r JOIN divisions d ON d.id = r.division_id "
            "WHERE d.season_id = ?"
        )
        params: list[Any] = [int(payload["season_id"])]
        if payload.get("division_id") is not None:
            query += " AND d.id = ?"
            params.append(int(payload["division_id"]))
        cursor = await db.execute(query + " ORDER BY d.tier, r.round_number", params)
        by_division = payload.get("division_id") is None
        armed: list[str] = []
        nothing: list[str] = []
        follow_ons: list[FollowOn] = []
        for row in await cursor.fetchall():
            called = f"round {row['round_number']}"
            if by_division:
                called += f" in **{row['division_name']}**"
            if rearm_owed(row["status"], bool(row["not_held"])) is RearmOwed.NONE:
                nothing.append(called)
                continue
            armed.append(called)
            follow_ons.append(FollowOn(
                ROUND_REARM,
                rearm_payload(
                    round_id=int(row["id"]), round_number=int(row["round_number"]),
                    division_id=int(row["division_id"]), division_name=str(row["division_name"]),
                    asked_as=_command_of(payload),
                ),
                f"arming round {row['round_number']} in **{row['division_name']}** again",
            ))
        return StepResult(result={"armed": armed, "nothing": nothing}, follow_ons=tuple(follow_ons))

    def kept(ctx: OutcomeContext) -> dict[str, Any] | None:
        """What the reading kept, or None where a league admin discarded it."""
        view: StepView = next((each for each in ctx.steps if each.name == READ), StepView(
            name="", payload={}, result=None, done=False,
        ))
        return view.result if view.result and "armed" in view.result else None

    def outcome(ctx: OutcomeContext) -> str:
        where = _where(ctx.payload)
        result = kept(ctx)
        if result is None:
            return "⚠️ **Not done**\n  • " + not_armed_many(where, _command_of(ctx.payload))
        if not result["armed"]:
            return _NONE_LEFT.format(where=where)
        count = len(result["armed"])
        text = (
            f"✅ Arming the timed work of {count} round{'s' if count != 1 else ''} of {where} "
            f"again: {', '.join(result['armed'])}."
        )
        if result["nothing"]:
            text += f" Nothing was left to arm for {', '.join(result['nothing'])}."
        return text

    def finished_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        where = _where(ctx.payload).replace("**", "")
        head = f"{ctx.named} | {_command_of(ctx.payload)} | "
        result = kept(ctx)
        if result is None:
            return (
                "⚠️ A re-arming was discarded: "
                + not_armed_many(_where(ctx.payload), _command_of(ctx.payload)),
            )
        if not result["armed"]:
            return (
                head + "Nothing changed" + f"\n  rounds of {where}"
                + "\n  reason: no timed work left to arm",
            )
        lines = head + "Success" + f"\n  rounds of {where}"
        lines += "\n  armed: " + ", ".join(result["armed"]).replace("**", "")
        if result["nothing"]:
            lines += "\n  nothing left to arm: " + ", ".join(result["nothing"]).replace("**", "")
        return (lines,)

    return ChangeType(
        kind=ROUNDS_REARM,
        opening=(PlannedStep(READ),),
        steps={
            READ: Step(
                READ, StepKind.SAVE, read, discard_warning=_DISCARD_MANY,
                describe=_describe_read,
            ),
        },
        check=check,
        key=lambda payload: f"{ROUNDS_REARM}:{payload['season_id']}:{payload.get('division_id')}",
        doing=lambda payload: f"Arming the rounds of {_where(payload)} again",
        outcome=outcome,
        finished_lines=finished_lines,
    )


async def _describe_read(ctx: StepContext) -> str:
    return f"reading which rounds of {_where(ctx.payload)} owe timed work, to arm it again"


def not_armed_many(where: str, command: str) -> str:
    """How a request for many rounds whose reading a league admin discarded names them: not
    armed, and what puts it right."""
    return (
        f"the timed work of the rounds of {where} was not armed again, and a league admin "
        f"discarded it; run `{command}` once the fault is cleared"
    )
