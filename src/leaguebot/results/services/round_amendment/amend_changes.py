"""`results.amend.open`: opening an amendment of a round's results on the change queue (#439, 6b).

`/results rounds amend` asks the queue for this change with its interaction, acknowledged
privately as under way. The change is the league's, whole (a command's jobs go on one lane): it
deletes a finished amendment's channel that survived (`delete_stale`), creates the amendment
channel beside the interaction channel and records its row against the round, the opener
included (`create_channel`), posts the opening with its **Cancel Amendment** button
(`post_opening`) and the first session's prompt, recording when it appeared (`post_prompt`,
`prompt_posted_at`), and arms the five minutes the first paste has from then, in a job of its
own (`arm_lapse`; Q18). The five minutes run from when the bot actually showed the prompt, not
from when the command was typed, so a prompt held behind a stopped queue costs the manager
nothing.

**The command's gates are the change's check**, judged when it is asked and again when it comes
up to run: the module, the live season's stage, the round being FINAL, no job of the division's
on the queue, the sessions chosen being results the round holds, and no other amendment open in
the division (results specification, one amendment is open in a division at a time). A request
refused as it runs tells the manager why in the acknowledgement, and creates nothing.

**A finished amendment's row gives way to the new one.** A row that carries ``closed_at`` has
ended and could not delete its channel; it holds nothing open, but its channel is taken down
first and its row replaced by the new amendment's.
"""
from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.results.models.switch import SWITCH_KEY
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
from leaguebot.core.models.round import RoundFormat, RoundStatus
from leaguebot.framework.services.queue.change_queue import (
    ChangeQueue,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.core.services.seasons.season_service import live_season, round_facts_on
from leaguebot.core.utils.season_gate import LIVE_STAGES, stage_refusal
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.utils.results_formatter import format_session_label
from leaguebot.results.services.round_amendment.amend_views import AmendCancelView
from leaguebot.results.services.review.review_changes import division_job_in_hand
from leaguebot.results.services.review.review_posting import DELETE_CHANNEL, posting_steps
from leaguebot.results.services.round_amendment.amendment_writes import open_amendment_in_division
from leaguebot.results.services.submission.result_submission_service import (
    get_sessions_for_format,
)
from leaguebot.results.services.submission.submission_steps import (
    CREATE_CHANNEL,
    POST_PROMPT,
    create_channel_step,
    post_choice_step,
    post_prompt_step,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.settings.config_service import ConfigService

KIND = "results.amend.open"
PLAN_OPEN = "plan_open"
DELETE_STALE = "delete_stale"
POST_OPENING = "post_opening"
ARM_LAPSE = "arm_lapse"
#: The one-off timer an amendment's five minutes are armed under, keyed by the amendment's row.
TIMER = "amend_lapse"
#: The change that ends an amendment nobody answered, asked by that timer, the half-hour sweep and
#: the restart (`amend_end_changes`), and the key it is asked under for an amendment.
LAPSE_KIND = "results.amend.lapse"
#: How long a paste or a choice of configuration may take, from when its prompt appeared.
WAIT = timedelta(minutes=5)

#: The command's name as a refusal quotes it back.
COMMAND = "results rounds amend"

ServerConfig = Callable[[], Awaitable[Any]]

__all__ = [
    "ARM_LAPSE", "COMMAND", "DELETE_STALE", "KIND", "LAPSE_KIND", "PLAN_OPEN", "POST_OPENING", "TIMER", "WAIT",
    "amend_open_change", "amendable_sessions", "amendment_open_refusal", "label_of", "lapse_key",
    "prompt_steps", "record_prompt_posted", "round_is_sprint",
]


def label_of(session: SessionType, *, is_sprint: bool) -> str:
    """The session as an amendment's prompts name it: as the round names it, "Qualifying" and
    "Race" on a normal round, the sprint's own four on a sprint round (#720)."""
    return format_session_label(session, is_sprint=is_sprint)


def session_named(name: str, *, is_sprint: bool) -> SessionType | None:
    """The session a round gives *name* to, or None where it names none of the round's sessions.

    The inverse of `label_of` over the sessions the round's format has: "Race" is a normal
    round's Feature Race, and "Sprint Race" names nothing on a normal round. A stored code
    such as FEATURE_RACE is no name and finds nothing (#720)."""
    sessions = get_sessions_for_format(RoundFormat.SPRINT if is_sprint else RoundFormat.NORMAL)
    return next((each for each in sessions if label_of(each, is_sprint=is_sprint) == name), None)


async def round_is_sprint(db: aiosqlite.Connection, round_id: int) -> bool:
    """Whether *round_id* is a sprint round, which is how its sessions are named (#720)."""
    facts = await round_facts_on(db, round_id)
    if facts is None:
        raise LookupError(f"round {round_id} is not in the database")
    return facts.format is RoundFormat.SPRINT


async def amendable_sessions(db_path: str, round_id: int) -> list[SessionType]:
    """The sessions of *round_id* an amendment may re-enter, in running order: those whose
    results stand. A superseded session is not what the round is any more."""
    async with get_connection(db_path) as db:
        rows = await (
            await db.execute(
                "SELECT session_type FROM session_results WHERE round_id = ? AND status = 'ACTIVE'",
                (round_id,),
            )
        ).fetchall()
    order = list(SessionType)
    return sorted((SessionType(each["session_type"]) for each in rows), key=order.index)


def amendment_open_refusal(division_name: str, open_row: Any, *, is_sprint: bool) -> str:
    """Why `/results rounds amend` was refused: another amendment is open in the division. Its
    sessions are named as the open amendment's round names them (#720), *is_sprint* saying which
    kind of round that is."""
    channel_id = open_row["channel_id"] if open_row else None
    if channel_id is None:
        return f"❌ {division_name} already has an amendment open. Finish or cancel it first."
    try:
        sessions = ", ".join(
            label_of(SessionType(each), is_sprint=is_sprint)
            for each in json.loads(open_row["session_types"])
        )
    except (TypeError, ValueError):
        sessions = "its sessions"
    return (
        f"❌ {division_name} already has an amendment open — round "
        f"{open_row['round_number']}, {sessions} — in <#{channel_id}>. Finish or cancel it "
        "there first: one amendment is open in a division at a time."
    )


def lapse_key(amend_id: int) -> str:
    """The key an amendment's lapse is asked under (`LAPSE_KIND`)."""
    return f"{LAPSE_KIND}:{amend_id}"


def record_prompt_posted(
    now: Callable[[], datetime]
) -> Callable[[aiosqlite.Connection, StepContext, StepResult], Awaitable[None]]:
    """The record of a prompt's posting: when it appeared (`prompt_posted_at`), saved with the
    post's mark, since the five minutes run from then. A step that posts a prompt of the
    amendment carries it, whether it asks a paste or a choice of configuration."""

    async def record(db: aiosqlite.Connection, ctx: StepContext, _result: StepResult) -> None:
        await db.execute(
            "UPDATE round_amend_channels SET prompt_posted_at = ? WHERE channel_id = ?",
            (now().isoformat(), int(ctx.step_payload["channel_id"])),
        )

    return record


def prompt_steps(
    *,
    now: Callable[[], datetime],
    arm_once: Callable[[str, int | str, datetime], None],
    keep_reply: Callable[[int, str, str], None] | None = None,
) -> dict[str, Step]:
    """The two jobs that follow every prompt an amendment shows, keyed by their names: the
    prompt's posting, which records when it appeared (`prompt_posted_at`), and `arm_lapse`, which
    arms the five minutes from then (Q18). The opening and every paste's turn plan them.

    The timer is armed under the key ``<amendment>:<when the prompt appeared>``, so that when it
    fires it can tell, from the row, whether a later prompt has since replaced the one it was
    armed for and asks nothing if so. *keep_reply*, handed by the change that holds the manager's
    reply (the opening), keeps that reply for the lapse the timer may ask, which has none of its
    own (`ChangeQueue.keep_reply`).
    """
    async def arm_lapse(ctx: StepContext) -> StepResult:
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT id, prompt_posted_at FROM round_amend_channels WHERE channel_id = ?",
                    (int(ctx.step_payload["channel_id"]),),
                )
            ).fetchone()
        if row is None or row["prompt_posted_at"] is None:
            return StepResult(result={"armed": False})
        arm_once(
            TIMER, f"{row['id']}:{row['prompt_posted_at']}",
            datetime.fromisoformat(row["prompt_posted_at"]) + WAIT,
        )
        if keep_reply is not None:
            keep_reply(ctx.change_id, LAPSE_KIND, lapse_key(int(row["id"])))
        return StepResult(result={"armed": True})

    async def describe_arm(_ctx: StepContext) -> str:
        return "arming the timer that ends an amendment nobody answers"

    return {
        POST_PROMPT: dataclasses.replace(post_prompt_step(), record=record_prompt_posted(now)),
        ARM_LAPSE: Step(ARM_LAPSE, StepKind.ACT, arm_lapse, describe=describe_arm),
    }


def amend_open_change(
    *,
    modules: ModuleService,
    config: ConfigService,
    server_config: ServerConfig,
    now: Callable[[], datetime],
    arm_once: Callable[[str, int | str, datetime], None],
    queue_of: Callable[[], ChangeQueue],
) -> ChangeType:
    """The `results.amend.open` change type, for the builder to register.

    *modules* tells whether results are on, *config* reads the league's roles and channels on the
    save's own connection (the opening channel is named and opened to them), *server_config* reads
    the server configuration the Cancel button checks its presser against, *now* is the queue's
    clock (read when the prompt's time is recorded), *arm_once* the scheduler service's and
    *queue_of* the change queue the Cancel button asks, handed here so that no job looks either up
    on the bot. The payload is ``{"round_id", "division_id", "session_types"}``, the
    sessions as session-type values in running order.
    """

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        division_id = int(payload["division_id"])
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.refuse("❌ The Results & Standings module is not enabled.")
        season = await live_season(ctx.db_path)
        refusal = stage_refusal(
            season.stage if season is not None else None, COMMAND, stages=LIVE_STAGES
        )
        if refusal is not None or season is None:
            return Verdict.refuse(refusal or "")
        async with get_connection(ctx.db_path) as db:
            row = await round_facts_on(db, round_id)
            if row is None or row.division_id != division_id or row.season_id != season.id:
                return Verdict.refuse("❌ Round not found.")
            held = await (
                await db.execute(
                    "SELECT session_type FROM session_results "
                    "WHERE round_id = ? AND status = 'ACTIVE'",
                    (round_id,),
                )
            ).fetchall()
        if row.status != RoundStatus.FINAL:
            return Verdict.refuse(
                "❌ This round cannot be amended yet. Round results must reach **FINAL** status "
                "(approved through the full penalty review and appeals process) before they can "
                "be amended."
            )
        waiting_on = await division_job_in_hand(ctx.db_path, division_id)
        if waiting_on is not None:
            # 0 is a change with only its close left: it still holds the division, but has no
            # job a manager could Retry or Discard to name.
            naming = f" (job #{waiting_on})" if waiting_on else ""
            return Verdict.refuse(
                f"⏸️ A round of {row.division_name} has a job on the change queue{naming}, so "
                "it cannot be amended until that is done. Let it finish, or "
                "press **Retry** or **Discard** on its notice if it has stopped, then amend "
                "again."
            )
        if not held:
            return Verdict.refuse("❌ No results found for this round.")
        present = {each["session_type"] for each in held}
        for chosen in payload["session_types"]:
            if chosen not in present:
                named = label_of(SessionType(chosen), is_sprint=row.format is RoundFormat.SPRINT)
                return Verdict.refuse(f"❌ No {named} session found for this round.")
        other = await open_amendment_in_division(ctx.db_path, division_id)
        if other is not None:
            return Verdict.refuse(amendment_open_refusal(
                row.division_name, other, is_sprint=bool(other["is_sprint"])
            ))
        return Verdict.go()

    async def plan_open(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        row = await round_facts_on(db, round_id)
        if row is None:
            raise LookupError(f"round {round_id} is not there to amend")
        server = await config.get_server_config_on(db)
        stale = await (
            await db.execute(
                "SELECT channel_id FROM round_amend_channels "
                "WHERE round_id = ? AND closed_at IS NOT NULL",
                (round_id,),
            )
        ).fetchone()
        # Recorded in running order whatever order the sessions were asked in: the pastes are
        # taken in that order, and the first prompt asks for the first of them.
        order = list(SessionType)
        sessions = sorted((SessionType(each) for each in payload["session_types"]), key=order.index)
        slug = re.sub(r"[^a-z0-9-]", "", row.division_name.lower().replace(" ", "-"))[:20]
        # The league admin role is opened to the amendment channel on the same terms as the
        # interaction role: a league admin holds the league manager tier within their own, and a
        # channel opened to one role and not the other would leave them able to cancel an
        # amendment they cannot see (issue #116).
        roles = [] if server is None else [
            each for each in (server.interaction_role_id, server.league_admin_role_id)
            if each
        ]
        planned: list[PlannedStep] = []
        if stale is not None:
            planned.append(PlannedStep(DELETE_STALE, {
                "channel_id": int(stale["channel_id"]), "round_id": round_id,
                "what": "finished amendment channel",
                "reason": "Finished amendment channel left behind",
            }))
        planned.append(PlannedStep(CREATE_CHANNEL, {
            "name": f"amend-S{row.season_number}-{slug}-R{row.round_number}",
            "beside_channel_id": None if server is None else server.interaction_channel_id,
            "role_ids": roles,
            "round_id": round_id,
            "round_number": row.round_number,
            "division_name": row.division_name,
            "session_types": [each.value for each in sessions],
            "is_sprint": row.format is RoundFormat.SPRINT,
            "opener_id": ctx.actor_id,
        }))
        return StepResult(result={"planned": len(planned)}, then=tuple(planned))

    async def record_channel(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        """Record the amendment against its round, in the save that marks the channel's creation
        done: the row of a finished amendment that stood in its place gives way."""
        payload = ctx.step_payload
        round_id = int(payload["round_id"])
        await db.execute(
            "DELETE FROM round_amend_channels WHERE round_id = ? AND closed_at IS NOT NULL",
            (round_id,),
        )
        await db.execute(
            "INSERT INTO round_amend_channels "
            "(round_id, channel_id, session_types, created_at, started_by) VALUES (?, ?, ?, ?, ?)",
            (
                round_id, int(result.result["channel_id"]), json.dumps(payload["session_types"]),
                now().isoformat(), ctx.actor_id,
            ),
        )

    shared_create = create_channel_step(record_channel)

    async def create(ctx: StepContext) -> StepResult:
        """Create the channel, and plan its opening, first prompt and timer, which know where
        they go."""
        payload = ctx.step_payload
        made = await shared_create.run(ctx)
        channel_id = int(made.result["channel_id"])
        sessions = [SessionType(each) for each in payload["session_types"]]
        labels = ", ".join(
            label_of(each, is_sprint=bool(payload["is_sprint"])) for each in sessions
        )
        opening = (
            f"📋 **Amend Results — Round {payload['round_number']} ({payload['division_name']})**\n"
            f"Sessions: {labels}.\n"
            "**Stage 1 of 3.** Paste each session's corrected results when asked, in the same "
            "format as a first submission — the two sanction columns amendments used to take "
            "have been withdrawn. The reports and appeals of these sessions are reviewed "
            "together in the two stages that follow.\n"
            "Click **❌ Cancel Amendment** to abort and delete this channel."
        )
        return dataclasses.replace(made, then=(
            PlannedStep(POST_OPENING, {
                "channel_id": channel_id, "text": opening,
                "opener_id": payload["opener_id"], "round_number": payload["round_number"],
                "division_name": payload["division_name"],
                "session_types": payload["session_types"],
            }),
            PlannedStep(POST_PROMPT, {
                "channel_id": channel_id, "round_id": int(payload["round_id"]),
                "session_type": sessions[0].value,
            }),
            PlannedStep(ARM_LAPSE, {"channel_id": channel_id}),
        ))

    async def opening_view(ctx: StepContext) -> discord.ui.View:
        payload = ctx.step_payload
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT id FROM round_amend_channels WHERE channel_id = ?",
                    (int(payload["channel_id"]),),
                )
            ).fetchone()
        if row is None:
            raise LookupError(f"channel {payload['channel_id']} holds no amendment")
        return AmendCancelView(
            amend_id=int(row["id"]),
            opener_id=int(payload["opener_id"]),
            queue=queue_of(),
            db_path=ctx.db_path,
            server_cfg=await server_config(),
            what=(
                f"`/results rounds amend` of round {payload['round_number']} "
                f"({payload['division_name']})"
            ),
        )

    async def describe_plan(_ctx: StepContext) -> str:
        return "opening the amendment"

    async def describe_create(ctx: StepContext) -> str:
        return f"creating the amendment channel of round {ctx.step_payload['round_number']}"

    def opened(ctx: OutcomeContext) -> str:
        """The manager's reply: the channel, or the channel that was not created, and a line for
        each job an admin discarded (a discarded job is done with a ``discarded`` result)."""
        made: dict[str, Any] | None = None
        lines: list[str] = []
        for view in ctx.steps:
            result = view.result or {}
            discarded = "discarded" in result
            channel = view.payload.get("channel_id")
            if view.name == CREATE_CHANNEL:
                if discarded:
                    lines.append(
                        "⚠️ The amendment channel was not created, so nothing was opened: "
                        "run `/results rounds amend` again."
                    )
                elif view.done and result:
                    made = result
            elif not discarded:
                continue
            elif view.name == PLAN_OPEN:
                lines.append(
                    "⚠️ The amendment was not opened: run `/results rounds amend` again."
                )
            elif view.name == DELETE_STALE:
                lines.append(
                    f"⚠️ The finished amendment's channel <#{channel}> was not deleted, and no "
                    "record of it is kept: delete it by hand."
                )
            elif view.name == POST_OPENING:
                lines.append(f"⚠️ The opening message was not posted in <#{channel}>.")
            elif view.name == POST_PROMPT:
                lines.append(
                    f"⚠️ The first session's prompt was not posted in <#{channel}>, so no time "
                    "limit runs on the amendment: cancel it there and run "
                    "`/results rounds amend` again."
                )
        if made is not None:
            lines.insert(0, f"✅ Amendment channel created: <#{made['channel_id']}>")
        return "\n".join(lines)

    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(PLAN_OPEN),),
        steps={
            PLAN_OPEN: Step(PLAN_OPEN, StepKind.SAVE, plan_open, describe=describe_plan),
            DELETE_STALE: dataclasses.replace(
                posting_steps()[DELETE_CHANNEL], name=DELETE_STALE
            ),
            CREATE_CHANNEL: dataclasses.replace(
                shared_create, run=create, describe=describe_create
            ),
            POST_OPENING: post_choice_step(
                POST_OPENING, opening_view, describing="posting the amendment's opening"
            ),
            **prompt_steps(
                now=now, arm_once=arm_once,
                keep_reply=lambda change_id, kind, key: queue_of().keep_reply(change_id, kind, key),
            ),
        },
        check=check,
        key=lambda payload: f"{KIND}:{payload['round_id']}",
        doing=lambda _payload: "Opening an amendment of a round's results",
        outcome=opened,
    )
