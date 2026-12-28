"""`results.amend.turn`: each results paste typed into an amendment's channel, a turn on the
amendment's lane (#439, 6b, C59).

The opener's message in the channel of an amendment still open is marked ⏳ at once (`take_amended_paste`) and
`results.amend.turn` is asked for it, as the member's, on the amendment's own lane
(``channel:<amendment channel>``). Nothing waits in memory for the next paste. When its turn comes
the change judges the paste against the session the amendment then expects (`judge`), deletes the
paste (`delete_message`), and either
holds it as a draft of the amendment (`save_draft`: the round's own results stand, nothing is
written yet), the next session's prompt following with the five minutes armed again from when
it appears, or the points configuration offered where the season has several to choose from
(`post_config_choice`).

**A refused paste ends the whole amendment** [RES-AMD-041], the pastes already accepted included,
and nothing is written: the refusal is said in the channel, logged, and `end_amendment` drops the
drafts and closes the amendment's row, which is what ends the conversation. It asks, as a follow-on
of its own save, `results.amend.close`, which deletes the channel on the amendment's lane: the
amendment ending itself, a deletion Discord refuses stops its own lane and not the league's. The row
stays, closed, as it does where a channel could not be deleted: restart recovery and the next
amendment of the round find it so. The refusal said in the channel goes with it, so the interaction
channel is told of it once the channel is deleted (#949).

A message typed while a turn waits in the channel is turned away at once, with a note and a line
in the log [RES-SUB-025]. Only the member who opened the amendment is
heard.

**A conversation that has ended drops its turns.** The conversation is the amendment's row while
it carries no ``closed_at``; the league's cancelling or lapsing it, or a refusal, closes it.
"""
from __future__ import annotations

import dataclasses
import json
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import FollowOn, PlannedStep, StepKind, StepResult, Verdict
from leaguebot.core.services.drivers.team_service import TeamService
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue import typed_turns
from leaguebot.framework.services.queue.change_queue import (
    ChangeQueue,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    TakenDown,
)
from leaguebot.core.models.round import RoundFormat
from leaguebot.core.services.seasons.season_service import RoundFacts, round_facts_on
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import refusal_line
from leaguebot.framework.utils.member_names import member_named
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
from leaguebot.results.services.round_amendment import amendment_writes
from leaguebot.results.services.submission import result_submission_service as submissions, paste_reading
from leaguebot.results.utils import mistake_list
from leaguebot.utils.messages import as_written
from leaguebot.results.services.round_amendment.amend_changes import (
    ARM_LAPSE,
    COMMAND,
    WAIT,
    label_of,
    round_is_sprint,
    prompt_steps,
    record_prompt_posted,
)
from leaguebot.results.services.round_amendment.amendment_stage_changes import PROMPT_KIND
from leaguebot.results.services.review.review_posting import (
    DELETE_CHANNEL,
    DELETE_MESSAGE,
    NAMES,
    channel_taken_down,
    delete_message_step,
    display_names,
    posting_steps,
)
from leaguebot.results.services.submission.submission_steps import (
    POST,
    POST_PROMPT,
    post_choice_step,
    post_step,
)

KIND = "results.amend.turn"
CONFIG_KIND = "results.amend.config"
STAGE_ONE_KIND = "results.amend.stage_one"
CLOSE_KIND = "results.amend.close"
JUDGE = "judge"
SAVE_DRAFT = "save_draft"
END_AMENDMENT = "end_amendment"
POST_CONFIG_CHOICE = "post_config_choice"
RECORD_STAGE_ONE = "record_stage_one"

#: The configuration name a draft keeps for a season with none attached. A draft whose
#: configuration is unset is still awaiting its choice (`expected_amended_session_on`), so a
#: season with nothing to choose stores this.
NO_CONFIG = ""

__all__ = [
    "CLOSE_KIND", "CONFIG_KIND", "KIND", "NO_CONFIG", "amend_close_change",
    "STAGE_ONE_KIND", "amend_config_change", "amend_stage_one_change", "amend_turn_change",
    "take_amended_paste", "turn_steps",
]

#: An amendment's own record, as its turns need it, by the channel it is held open in and by its id.
_OPEN_IN_CHANNEL = (
    "SELECT id, round_id, channel_id, session_types, started_by FROM round_amend_channels "
    "WHERE channel_id = ? AND closed_at IS NULL"
)
_BY_ID = (
    "SELECT id, round_id, channel_id, session_types, started_by FROM round_amend_channels "
    "WHERE id = ?"
)


@dataclasses.dataclass(frozen=True)
class _Amendment:
    """An amendment held in a channel, with the round it amends as core reads it."""

    amend_id: int
    round_id: int
    channel_id: int
    session_types: str
    started_by: int | None
    round: RoundFacts

    @property
    def division_id(self) -> int:
        return self.round.division_id

    @property
    def round_number(self) -> int:
        return self.round.round_number

    @property
    def division_name(self) -> str:
        return self.round.division_name

    @property
    def is_sprint(self) -> bool:
        """Whether the round is a sprint round, which is how its sessions are named (#720)."""
        return self.round.format is RoundFormat.SPRINT

    @property
    def season_id(self) -> int:
        return self.round.season_id

    @property
    def season_number(self) -> int:
        return self.round.season_number


def _refusal_told(row: _Amendment, reason: str) -> str:
    """The line the interaction channel is told of a refused amendment, whose channel is deleted
    with the refusal said in it (#949). It names the opener; `channel.tell`, which posts it,
    pings nobody."""
    return (
        f"❌ Round {row.round_number} ({row.division_name})'s amendment by <@{row.started_by}> "
        "was refused, and nothing was changed. "
        f"{amendment_writes.AMENDMENT_RE_RUN} Reason: {reason}"
    )


async def _amendment_from(
    db: aiosqlite.Connection, sql: str, value: int
) -> _Amendment | None:
    """The amendment *sql* picks out, with its round read through core on the same connection,
    or None where there is none or its round is gone."""
    row = await (await db.execute(sql, (value,))).fetchone()
    if row is None:
        return None
    facts = await round_facts_on(db, int(row["round_id"]))
    if facts is None:
        return None
    return _Amendment(
        amend_id=int(row["id"]), round_id=int(row["round_id"]), channel_id=int(row["channel_id"]),
        session_types=str(row["session_types"]),
        started_by=None if row["started_by"] is None else int(row["started_by"]),
        round=facts,
    )


async def _open_amendment_in(db: aiosqlite.Connection, channel_id: int) -> _Amendment | None:
    """The amendment held open in *channel_id*."""
    return await _amendment_from(db, _OPEN_IN_CHANNEL, channel_id)


#: The tables a turn's saves may write.
_WRITES = ("amend_drafts", "round_amend_channels")

ServerConfig = Callable[[], Awaitable[Any]]


def _turn_channel(payload: dict[str, Any]) -> int:
    return int(payload["channel_id"])


def _lane(payload: dict[str, Any]) -> str:
    return f"channel:{int(payload['channel_id'])}"


async def _conversation_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
    row = await (
        await db.execute(
            "SELECT 1 FROM round_amend_channels WHERE channel_id = ? AND closed_at IS NULL",
            (int(payload["channel_id"]),),
        )
    ).fetchone()
    return row is not None


def _covered(row: _Amendment) -> list[SessionType]:
    """The sessions the amendment covers, in the order its record lists them."""
    return [SessionType(each) for each in json.loads(row.session_types)]


async def take_amended_paste(
    bot: Any, message: discord.Message, *, queue: ChangeQueue, router: OutputRouter
) -> bool:
    """What the results cog does with a message typed in a channel that holds an open amendment:
    nothing unless it is the opener's; then it is turned away where a turn waits in the channel
    (the refusal logged), else marked ⏳ and asked as a turn. Gives whether the channel is an
    amendment's, so that the cog hears it no further. *router* is the output router the refusal is
    logged through, handed by the cog."""
    async with get_connection(bot.db_path) as db:
        row = await _open_amendment_in(db, message.channel.id)
        if row is None:
            return False
        if message.author.id != row.started_by:
            return True
        expected = await submissions.expected_amended_session_on(db, row.amend_id)
    if await typed_turns.turn_waiting(
        bot.db_path, queue.types, message.channel.id, held=queue.held_turn_channels()
    ):
        await typed_turns.turn_away(message, typed_turns.TURN_AWAY_NOTE)
        waiting = (
            "its session" if expected is None
            else label_of(expected, is_sprint=row.is_sprint)
        )
        await router.post_log(
            refusal_line(
                member_named(message.author.display_name, message.author.id),
                "A results paste",
                f"Round {row.round_number} ({row.division_name}) is still waiting on an "
                f"earlier paste for {waiting}",
            )
        )
        return True
    await typed_turns.mark(message)
    await queue.ask(
        KIND,
        {
            "channel_id": message.channel.id,
            "message_id": message.id,
            "author_id": message.author.id,
            "content": message.content,
            "attachments": [attachment.url for attachment in message.attachments],
            "typed_at": message.created_at.isoformat(),
        },
        actor=message.author,
        what=f"an amended results paste for round {row.round_number}",
    )
    return True


def turn_steps(
    queue: ChangeQueue,
    server_config: ServerConfig,
    teams: TeamService,
    router: OutputRouter,
    *,
    now: Callable[[], datetime],
    arm_once: Callable[[str, int | str, datetime], None],
) -> dict[str, Step]:
    """The jobs an amendment's turn and its configuration change share, keyed by their names."""

    async def judge(ctx: StepContext) -> StepResult:
        payload = ctx.payload
        channel_id = int(payload["channel_id"])
        mark = {"channel_id": channel_id, "message_id": int(payload["message_id"])}
        clear = (PlannedStep(typed_turns.CLEAR_MARK, mark),)
        delete_paste = PlannedStep(DELETE_MESSAGE, {**mark, "what": "an amended results paste", "kind": "owned"})
        async with get_connection(ctx.db_path) as db:
            row = await _open_amendment_in(db, channel_id)
            expected = None if row is None else await submissions.expected_amended_session_on(
                db, row.amend_id
            )
            drafted = [] if row is None else await amendment_writes.amend_drafts_on(
                db, row.amend_id
            )
        if row is None or expected is None:
            return StepResult(result={"judged": False}, then=clear)
        covered = _covered(row)
        round_id = row.round_id
        what = f"`{COMMAND}` of round {row.round_number} ({row.division_name})"
        label = label_of(expected, is_sprint=row.is_sprint)

        lines_raw = [
            each.strip() for each in str(payload["content"]).strip().splitlines() if each.strip()
        ]
        current_of = await paste_reading.current_accounts(ctx.db_path)
        fl_override, lines_raw, fl_refusal = paste_reading.extract_current_fl_override(
            lines_raw, expected, current_of
        )
        # A driver's team must agree across the round's sessions. The sessions being replaced are
        # read from their new pastes, never their old rows: the correction would otherwise be held
        # against the very classification it corrects.
        others = paste_reading.collected_team_assignments(drafted, expected)
        others.update(await paste_reading.other_active_team_assignments(
            ctx.db_path, round_id, expected,
            also_exclude=[each for each in covered if each is not expected],
        ))
        data = await paste_reading._build_division_validation_data(round_id, teams)
        errors, parsed = paste_reading.split_validation(
            paste_reading.validate_submission_block(
                lines_raw, expected, data.division_driver_ids, data.team_of_role,
                data.reserve_team_role_id, data.driver_team_map, data.reserve_driver_ids,
                other_active_assignments=others, current_of=current_of,
                team_names=data.team_names, team_of_shorthand=data.team_of_shorthand,
                is_sprint=row.is_sprint,
                roleless_team_of_driver=data.roleless_team_of_driver,
            )
        )

        if fl_refusal is not None:
            errors.insert(0, fl_refusal)

        def refused(reply: str, reason: str) -> StepResult:
            """The whole amendment ends, earlier pastes and all (decided 2026-09-21): the paste
            is deleted, the refusal said and logged, and the amendment ended and its channel
            taken down."""
            return StepResult(
                result={"refused": reason},
                lines=(refusal_line(ctx.named, what, reason),),
                then=(
                    delete_paste,
                    PlannedStep(POST, {"channel_id": channel_id, "text": reply}),
                    PlannedStep(END_AMENDMENT, {
                        "channel_id": channel_id, "amend_id": row.amend_id,
                        "round_id": round_id, "told": _refusal_told(row, reason),
                    }),
                    *clear,
                ),
            )

        fl_fault = None if fl_override is None else paste_reading.fl_override_fault(
            lines_raw, fl_override, current_of
        )
        if not expected.is_qualifying and fl_override is None and fl_refusal is None:
            shared = paste_reading.shared_fastest_lap_fault(lines_raw, current_of)
            if shared is not None:
                errors.append(shared)
        if errors:
            if fl_fault is not None:
                # Last of the list, its driver named by mention as the rest name theirs (#975).
                errors.append(f"FL override <@{fl_override}> {fl_fault}")
            return refused(
                "❌ Amendment rejected — validation errors were found. Check the log channel "
                "for details, then re-run `/results rounds amend`.",
                mistake_list.under_heading(f"session {label} failed validation:", errors),
            )
        if fl_override is not None and fl_fault is not None:
            guild = await league_guild(ctx.bot)
            member = None if guild is None else guild.get_member(int(fl_override))
            name = as_written(member.display_name) if member is not None else str(fl_override)
            if fl_fault == paste_reading.FL_NOT_IN_RESULTS:
                return refused(
                    f"❌ Amendment rejected — FL override **{name}** is not in the submitted "
                    "results. Re-run `/results rounds amend` to try again.",
                    f"session {label}: FL override {name} not in submitted results",
                )
            return refused(
                f"❌ Amendment rejected — FL override **{name}** has no recorded fastest lap. "
                "Re-run `/results rounds amend` to try again.",
                f"session {label}: FL override {name} has no recorded fastest lap",
            )

        if expected.is_qualifying:
            driver_rows = [
                submissions._row_dict_from_qualifying(r)
                for r in paste_reading._rows_of_kind(parsed, paste_reading.ParsedQualifyingRow)
            ]
        else:
            driver_rows = [
                submissions._row_dict_from_race(r)
                for r in paste_reading._rows_of_kind(parsed, paste_reading.ParsedRaceRow)
            ]
        draft = {
            "channel_id": channel_id, "amend_id": row.amend_id, "round_id": round_id,
            "division_id": row.division_id, "session_type": expected.value, "label": label,
            "round_number": row.round_number,
            "rows": driver_rows, "fl_override": fl_override, "mark": mark,
            "several": len(covered) > 1,
        }
        config_names = await _attached_configs(ctx.db_path, row.season_id)
        existing = await _existing_config(ctx.db_path, round_id, expected)
        if len(config_names) == 1:
            config_name: str | None = config_names[0]
        elif not config_names:
            config_name = NO_CONFIG
        elif existing is not None and existing in config_names:
            config_name = existing
        else:
            config_name = None
        if config_name is None:
            return StepResult(
                result={"judged": "configuration to choose"},
                then=(
                    delete_paste,
                    PlannedStep(POST_CONFIG_CHOICE, {
                        "channel_id": channel_id,
                        "text": f"Select the points configuration for {label}:",
                        "config_names": config_names,
                        "draft": {**draft, "mark": None},
                        "session": f"the {label} of round {row.round_number} "
                                   f"({row.division_name})",
                    }),
                    PlannedStep(ARM_LAPSE, {"channel_id": channel_id}),
                    *clear,
                ),
            )
        return StepResult(
            result={"judged": "accepted"},
            then=(delete_paste, PlannedStep(SAVE_DRAFT, {**draft, "config_name": config_name}),
                  *clear),
        )

    async def save_draft(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Hold the session as a draft of the amendment, then ask for the next session: its prompt
        and the five minutes armed again. With every session drafted nothing more is asked here."""
        payload = ctx.step_payload
        amend_id = int(payload["amend_id"])
        session = SessionType(payload["session_type"])
        already = await (
            await db.execute(
                "SELECT 1 FROM amend_drafts WHERE amend_id = ? AND session_type = ? "
                "AND config_name IS NOT NULL",
                (amend_id, session.value),
            )
        ).fetchone()
        if already is not None:
            # A backstop: two pickers for one session reach the queue, and the first held
            # it. A second press of one picker never gets here, the view refusing it.
            return StepResult(result={"saved": False})
        await db.execute(
            "INSERT OR REPLACE INTO amend_drafts (amend_id, session_type, rows_json, config_name) "
            "VALUES (?, ?, ?, ?)",
            (
                amend_id, session.value,
                json.dumps({"rows": payload["rows"], "fl_override": payload["fl_override"]}),
                payload["config_name"],
            ),
        )
        lines = (str(payload["choice_line"]),) if payload.get("choice_line") else ()
        upcoming = await submissions.expected_amended_session_on(db, amend_id)
        if upcoming is None:
            # Every session is in: stage one is the league's, handed over in this save.
            return StepResult(
                result={"saved": True}, lines=lines,
                follow_ons=(FollowOn(
                    STAGE_ONE_KIND,
                    {
                        "amend_id": amend_id, "round_id": int(payload["round_id"]),
                        "division_id": int(payload["division_id"]), "channel_id": int(payload["channel_id"]),
                    },
                    f"recording round {payload['round_number']}'s amended results",
                ),),
            )
        channel_id = int(payload["channel_id"])
        asking: list[PlannedStep] = [PlannedStep(POST_PROMPT, {
            "channel_id": channel_id, "round_id": int(payload["round_id"]),
            "session_type": upcoming.value,
        })]
        if payload.get("several"):
            # Which of the amendment's sessions is asked for, as the pastes follow one another.
            shown = label_of(upcoming, is_sprint=await round_is_sprint(db, int(payload["round_id"])))
            asking.append(PlannedStep(POST, {
                "channel_id": channel_id,
                "text": f"**{shown}** — paste the corrected results for this session.",
            }))
        asking.append(PlannedStep(ARM_LAPSE, {"channel_id": channel_id}))
        return StepResult(result={"saved": True}, lines=lines, then=tuple(asking))

    async def end_amendment(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Drop the drafts and close the amendment's row, which ends the conversation, and ask
        the channel's deletion on the amendment's lane, handing it the ending's ``farewell`` and
        ``told``. Nothing was written to the round."""
        payload = ctx.step_payload
        amend_id = int(payload["amend_id"])
        channel_id = int(payload["channel_id"])
        closing: dict[str, Any] = {"channel_id": channel_id, "round_id": payload.get("round_id")}
        for carried in ("farewell", "told"):
            if payload.get(carried):
                closing[carried] = payload[carried]
        await db.execute("DELETE FROM amend_drafts WHERE amend_id = ?", (amend_id,))
        await db.execute(
            "UPDATE round_amend_channels SET closed_at = ? WHERE id = ? AND closed_at IS NULL",
            (now().isoformat(), amend_id),
        )
        return StepResult(
            result={"ended": True},
            follow_ons=(FollowOn(CLOSE_KIND, closing, "deleting a refused amendment's channel"),),
        )

    async def choice_view(ctx: StepContext) -> discord.ui.View:
        payload = ctx.step_payload
        return submissions._ConfigSelectView(
            list(payload["config_names"]), await server_config(),
            session=str(payload["session"]),
            ask=(queue, CONFIG_KIND, dict(payload["draft"])),
            text=str(payload["text"]), router=router,
        )

    async def describe_judge(_ctx: StepContext) -> str:
        return "reading an amended results paste"

    async def describe_save(ctx: StepContext) -> str:
        payload = ctx.step_payload
        return f"holding the {payload['label']} of round {payload['round_number']}'s amendment"

    async def describe_end(_ctx: StepContext) -> str:
        return "ending the amendment"

    return {
        JUDGE: Step(JUDGE, StepKind.ACT, judge, describe=describe_judge),
        DELETE_MESSAGE: delete_message_step(),
        POST: post_step(describing="posting a line in the amendment channel"),
        SAVE_DRAFT: Step(SAVE_DRAFT, StepKind.SAVE, save_draft, describe=describe_save),
        END_AMENDMENT: Step(END_AMENDMENT, StepKind.SAVE, end_amendment, describe=describe_end),
        POST_CONFIG_CHOICE: dataclasses.replace(
            post_choice_step(
                POST_CONFIG_CHOICE, choice_view,
                describing="posting the points configuration choice",
            ),
            record=record_prompt_posted(now),
        ),
        typed_turns.CLEAR_MARK: typed_turns.clear_mark_step(),
        **prompt_steps(now=now, arm_once=arm_once),
    }


async def _attached_configs(db_path: str, season_id: int) -> list[str]:
    from leaguebot.results.services.points.season_points_service import get_attached_config_names

    return await get_attached_config_names(db_path, season_id)


async def _existing_config(db_path: str, round_id: int, session: SessionType) -> str | None:
    """The configuration the session being replaced was scored by, kept where still attached."""
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT config_name FROM session_results "
                "WHERE round_id = ? AND session_type = ? AND status = 'ACTIVE'",
                (round_id, session.value),
            )
        ).fetchone()
    return None if row is None else row["config_name"]


async def _amendment_standing(ctx: CheckContext) -> Verdict:
    async with get_connection(ctx.db_path) as db:
        row = await (
            await db.execute(
                "SELECT closed_at, prompt_posted_at FROM round_amend_channels "
                "WHERE channel_id = ?",
                (int(ctx.payload["channel_id"]),),
            )
        ).fetchone()
    if row is None or row["closed_at"] is not None:
        return Verdict.not_due("the amendment has ended")
    typed, shown = ctx.payload.get("typed_at"), row["prompt_posted_at"]
    if typed is not None and shown is not None and (
        datetime.fromisoformat(typed) > datetime.fromisoformat(shown) + WAIT
    ):
        # [RES-AMD-038] (Q18): an answer counts only if typed within
        # the five minutes of the prompt it answers, however long its turn waited. The lapse has
        # the amendment.
        return Verdict.not_due("it was typed after the prompt's five minutes ran out")
    return Verdict.go()


def amend_turn_change(
    *,
    queue: ChangeQueue,
    server_config: ServerConfig,
    teams: TeamService,
    router: OutputRouter,
    now: Callable[[], datetime],
    arm_once: Callable[[str, int | str, datetime], None],
) -> ChangeType:
    """The `results.amend.turn` change type, for the builder to register.

    *server_config* reads the server configuration the points-configuration picker checks its
    presser against, *teams* the team service the paste's validation reads the round's lineup from,
    *now* is the queue's clock and *arm_once* the scheduler service's, handed
    here so that no job looks the scheduler up on the bot. The payload is ``channel_id``,
    ``message_id``, ``author_id``, ``content``, ``attachments`` and ``typed_at`` of the pasted
    message, which counts only if typed within the five minutes of the prompt it answers.
    """
    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(JUDGE),),
        steps=turn_steps(queue, server_config, teams, router, now=now, arm_once=arm_once),
        check=_amendment_standing,
        key=lambda payload: f"{KIND}:{payload['message_id']}",
        doing=lambda _payload: "Taking an amended results paste",
        outcome=lambda _ctx: "",
        lane=_lane,
        conversation_open=_conversation_open,
        writes=_WRITES,
        turn_channel=_turn_channel,
    )


def amend_config_change(
    *,
    queue: ChangeQueue,
    server_config: ServerConfig,
    teams: TeamService,
    router: OutputRouter,
    now: Callable[[], datetime],
    arm_once: Callable[[str, int | str, datetime], None],
) -> ChangeType:
    """The `results.amend.config` change type, for the builder to register: a session pasted and
    judged, held as a draft of the amendment with the configuration its press chose, on the
    amendment's lane.

    The payload is the session's draft (what `judge` plans for the configuration picker) with the
    press's ``config_name`` and ``choice_line``, the one line the choice leaves in the log
    channel. The arguments are `amend_turn_change`'s.
    """

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        return (PlannedStep(SAVE_DRAFT, dict(payload)),)

    def outcome(ctx: OutcomeContext) -> str:
        payload = ctx.payload
        saved = any(
            view.name == SAVE_DRAFT and view.done and (view.result or {}).get("saved")
            for view in ctx.steps
        )
        if saved:
            return (
                f"✅ The {payload['label']} of round {payload['round_number']} is held, "
                f"scored by **{payload['config_name']}**."
            )
        return "ℹ️ Nothing was saved."

    return ChangeType(
        kind=CONFIG_KIND,
        opening=(),
        plan=plan,
        steps=turn_steps(queue, server_config, teams, router, now=now, arm_once=arm_once),
        check=_amendment_standing,
        key=lambda payload: f"{CONFIG_KIND}:{payload['channel_id']}:{payload['session_type']}",
        doing=lambda payload: (
            f"Holding the {payload['label']} of round {payload['round_number']}'s amendment "
            f"with the {payload['config_name']} configuration"
        ),
        outcome=outcome,
        lane=_lane,
        conversation_open=_conversation_open,
        writes=_WRITES,
        turn_channel=_turn_channel,
    )


def amend_stage_one_change(
    *,
    queue: ChangeQueue,
    server_config: ServerConfig,
    teams: TeamService,
    router: OutputRouter,
    attendance: AttendanceAfterReview,
    now: Callable[[], datetime],
    arm_once: Callable[[str, int | str, datetime], None],
    driver_names_read: AwaitedHook | None = None,
) -> ChangeType:
    """The `results.amend.stage_one` change type, for the builder to register, on the league lane:
    the amendment's pastes, all in, recorded. *attendance* is attendance's share of a round's
    review, which keeps the round's pardons in the snapshot.

    The last paste's turn hands it over in its own save. The payload is ``amend_id``,
    ``round_id``, ``division_id`` and ``channel_id``; the pastes are read from the amendment's
    drafts when it runs. Its jobs are `names` (the standings names, resolved before the save, which
    waits on nothing but its connection) and `record_stage_one`, one save: the round snapshotted,
    each corrected classification written over it, the points applied and the standings recomputed
    (`amend_round_results_on`), the stage's line written, and the amendment's lane asked for the
    stage-two prompt (`results.amend.prompt`). Nothing is published (#345).

    A driver carrying a verdict missing from a corrected classification refuses the amendment
    (`AmendmentWouldOrphanVerdictError`): the save is undone to where it began, the refusal is logged and
    said in the channel (by the amendment's lane, ahead of the channel's deletion), and the whole
    amendment ends as a refused paste ends it, the interaction channel told of it once the channel
    is deleted. Any other fault leaves the save unwritten and stops the league's queue; the drafts
    stay, so a Retry records them. The drafts are kept once recorded: the amendment expects its
    next session by them.
    """
    steps = turn_steps(queue, server_config, teams, router, now=now, arm_once=arm_once)

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        return (
            PlannedStep(NAMES, {"division_id": int(payload["division_id"])}),
            PlannedStep(RECORD_STAGE_ONE),
        )

    async def standing(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT closed_at, pre_amendment_state FROM round_amend_channels WHERE id = ?",
                    (int(ctx.payload["amend_id"]),),
                )
            ).fetchone()
        if row is None or row["closed_at"] is not None:
            return Verdict.not_due("the amendment has ended")
        if row["pre_amendment_state"] is not None:
            return Verdict.not_due("the amendment's stage one is already recorded")
        return Verdict.go()

    async def record(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        amend_id, round_id = int(payload["amend_id"]), int(payload["round_id"])
        division_id, channel_id = int(payload["division_id"]), int(payload["channel_id"])
        row = await _amendment_from(db, _BY_ID, amend_id)
        assert row is not None  # the check found the amendment standing
        drafted = await amendment_writes.amend_drafts_on(db, amend_id)
        sessions = [
            amendment_writes.AmendedSession(
                each.session_type, each.driver_rows, each.config_name, each.fl_driver_override
            )
            for each in drafted
        ]
        assert row.started_by is not None  # an open amendment records who opened it
        what = f"`{COMMAND}` of round {row.round_number} ({row.division_name})"
        await db.execute("SAVEPOINT stage_one")
        try:
            await amendment_writes.amend_round_results_on(
                db, round_id, division_id, sessions, row.started_by,
                display_names(ctx, division_id), now=now(), attendance=attendance,
            )
        except amendment_writes.AmendmentWouldOrphanVerdictError as exc:
            await db.execute("ROLLBACK TO SAVEPOINT stage_one")
            await db.execute("RELEASE SAVEPOINT stage_one")
            return StepResult(
                result={"refused": str(exc)},
                lines=(refusal_line(ctx.named, what, str(exc)),),
                then=(
                    PlannedStep(END_AMENDMENT, {
                        "channel_id": channel_id, "amend_id": amend_id, "round_id": round_id,
                        "farewell": f"❌ {exc}", "told": _refusal_told(row, str(exc)),
                    }),
                ),
            )
        await db.execute("RELEASE SAVEPOINT stage_one")
        covered = _covered(row)
        line = (
            f"{ctx.named} | AMEND_STAGE_1 | Recorded\n"
            f"  season: {row.season_number}, division: {row.division_name!r}\n"
            f"  round: {row.round_number}, sessions: "
            + ", ".join(
                f"{label_of(each.session_type, is_sprint=row.is_sprint)}={each.config_name}"
                for each in sessions
            )
            + "\n"
            "  Corrected classification recorded. Nothing is published until the report and "
            "appeal stages are approved."
        )
        return StepResult(
            result={"recorded": True},
            lines=(line,),
            follow_ons=(FollowOn(
                PROMPT_KIND,
                {
                    "stage": "reports", "round_id": round_id, "division_id": division_id,
                    "channel_id": channel_id, "session_types": [each.value for each in covered],
                    "round_number": row.round_number,
                    "division_name": row.division_name,
                },
                f"the stage-two prompt of round {row.round_number}'s amendment",
            ),),
        )

    async def describe_record(_ctx: StepContext) -> str:
        return "recording the amended results"

    def outcome(ctx: OutcomeContext) -> str:
        refused = next(
            (str(view.result["refused"]) for view in ctx.steps
             if view.name == RECORD_STAGE_ONE and view.result and view.result.get("refused")),
            None,
        )
        return f"❌ {refused}" if refused else ""

    return ChangeType(
        kind=STAGE_ONE_KIND,
        opening=(),
        plan=plan,
        steps={
            **steps,
            NAMES: posting_steps(driver_names_read=driver_names_read)[NAMES],
            RECORD_STAGE_ONE: Step(
                RECORD_STAGE_ONE, StepKind.SAVE, record, describe=describe_record
            ),
        },
        check=standing,
        key=lambda payload: f"{STAGE_ONE_KIND}:{payload['amend_id']}",
        doing=lambda payload: f"Recording round {payload['round_id']}'s amended results",
        outcome=outcome,
        turn_channel=_turn_channel,
    )


def amend_close_change() -> ChangeType:
    """The `results.amend.close` change type, for the builder to register, on the amendment's own
    lane (``channel:<amendment channel>``): the deletion of the channel of an amendment that ended
    itself.

    The payload is ``channel_id`` and ``round_id``, and a ``farewell`` where the ending has a
    line to say first (stage one's refusal): posted ahead of the deletion, so a refusal of that post
    stops this lane and not the league's. A refusal also carries ``told``, the line the
    interaction channel is told once the channel is deleted, the refusal said in it gone with it
    (`reply_taken_down`, #949): nothing is told while the channel stands, its deletion stopped or
    discarded. The amendment's row stays, closed, which is
    what restart recovery and the next amendment of the round look for. The conversation stands
    while the row names the channel, closed or not: the deletion is the ending's own, and needs
    only its channel to stand.
    """

    async def conversation_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
        row = await (
            await db.execute(
                "SELECT 1 FROM round_amend_channels WHERE channel_id = ?",
                (int(payload["channel_id"]),),
            )
        ).fetchone()
        return row is not None

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        farewell = (
            (PlannedStep(POST, {
                "channel_id": int(payload["channel_id"]), "text": str(payload["farewell"]),
            }),)
            if payload.get("farewell") else ()
        )
        return (*farewell, PlannedStep(DELETE_CHANNEL, {
            "channel_id": int(payload["channel_id"]), "round_id": payload.get("round_id"),
            "what": "amendment channel", "reason": "Results amend complete",
        }))

    async def standing(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT 1 FROM round_amend_channels WHERE channel_id = ?",
                    (int(ctx.payload["channel_id"]),),
                )
            ).fetchone()
        return Verdict.go() if row is not None else Verdict.not_due("the amendment is gone")

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    def reply_taken_down(ctx: OutcomeContext) -> TakenDown | None:
        """The channel deleted and the line to tell in place of the refusal said in it, None
        while the channel stands or where the ending has no such line."""
        channel_id = channel_taken_down(ctx)
        told = ctx.payload.get("told")
        if channel_id is None or not told:
            return None
        return TakenDown(channel_id, str(told))

    return ChangeType(
        kind=CLOSE_KIND,
        opening=(),
        plan=plan,
        steps={
            POST: post_step(describing="posting a line in the amendment channel"),
            DELETE_CHANNEL: dataclasses.replace(posting_steps()[DELETE_CHANNEL], record=None),
        },
        check=standing,
        key=lambda payload: f"{CLOSE_KIND}:{payload['channel_id']}",
        doing=lambda _payload: "deleting an ended amendment's channel",
        outcome=outcome,
        lane=_lane,
        conversation_open=conversation_open,
        writes=(),
        reply_taken_down=reply_taken_down,
    )
