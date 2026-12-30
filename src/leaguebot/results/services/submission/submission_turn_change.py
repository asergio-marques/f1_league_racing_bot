"""`results.submission.turn` and `.config`: each results paste a turn on the round's lane (#439, 6b).

**A resubmission's pastes are turns of the same shape** (`results.resubmission.turn` and
`.config`, built by `resubmission_changes`, which share these jobs): a paste is judged against the
session the resubmission then expects, and an accepted one is held as a draft (`save_draft`, in
place of `save_session`) while the round's own results stand. The last draft hands the swap to the
league (see `resubmission_changes`). Their request for a session is posted only while the round is
still being resubmitted, and each ends with `close`: that request discarded, the resubmission
fails and the review is asked for again [RES-REV-069] (`resubmission_failure`).

A league manager's message in a round's open submission channel is marked ⏳ at once (`take_paste`)
and `results.submission.turn` is asked for it, as the member's, on the round's own lane
(``channel:<submission channel>``). Nothing waits in memory for the next paste. When its turn comes
the change judges the paste against the session the round then expects (`judge`): a refused one is
answered with its errors (a long list is divided between two errors, over several messages, each a
job of its own), logged as rejected [RES-LOG-002] and the session asked
for again; so is one whose round was cancelled or whose fastest-lap override is not among the
finishers, and every paste held back or refused at its save is logged the same way, with a `reason:`
line [RES-LOG-002]. An accepted one is held back while another round of
the division is being amended, or the submission has been closed by a cancellation (`settle`), else
saved scored by the season's points configuration (`save_session`), the channel told so and asked
for the next session. The save reads again, inside itself, whether a cancellation's save has come
since the turn was settled; where it has, it saves nothing and the channel is told the round has
been cancelled (#439, slice 8). A message typed while a turn waits in the channel is turned away at
once, with a note and a line in the log.

**The points configuration is a second change.** Where the season has several attached, the turn
posts the picker (`post_config_choice`) and ends, saving nothing; the press asks
`results.submission.config` on the same lane, carrying everything the paste was judged to be, and
that change settles and saves it. The picker's buttons live in memory: a restart leaves them
dead, and the restart's own recovery clears a first paste cut short. What the picker stands for is
kept in the database (below), not in the view.

**The last paste hands the posting to the league** (a follow-on of the save: `results.review.open`
for a first submission, the swap for a resubmission), the channel told that the provisional results
and standings are being posted, the review following, with the number of its first job
[RES-SUB-053]. Its ⏳ stays: the review's prompt change clears it once the prompt appears, the
member seeing nothing else meanwhile.

**A round that waits for an earlier one asks only that its channel say so** (`review_wait`). Where
the save of the last session finds an earlier round of the division neither final nor cancelled, it
asks `results.review.wait` in place of the opening, posts no line saying that the results are being
posted, and the ⏳ comes off [RES-SUB-048, RES-SUB-049]. A message typed once every session is in,
with no turn waiting, is left alone: nothing more is expected of the channel.

**Every picker is recorded, and closed once its session is entered.** The picker's post saves a
`config_choices` row (`post_config_choice`'s record). The save that enters the session
(`save_session`, `save_draft`, a pasted `CANCELLED` included) deletes the row of the picker whose
press entered it and plans `take_down_choice` for every other picker of that session, each a job
of this lane: the picker edited to "ℹ️ This choice is closed: the … has been entered.", its
buttons off, its row deleted; one already gone completes the job, and an edit Discord refuses
stops the lane (see `submission_steps.take_down_choice_step`). A press that had passed the
queue's first check when the entry came is closed in place by the press itself, not put back
(see `result_submission_service._ConfigSelectView`).

**A session judged by an earlier lineup hands the league the restore of its drivers.** A new
lineup can be taken between a paste's judging and its session's save, most plainly while the points
configuration is being chosen. The lineup is core's and no conversation writes it, so where it no
longer holds the drivers under the teams they were judged by, the save asks
`results.submission.lineup` to put them back (a follow-on, ahead of the review's).

**Every session cancelled** hands `results.submission.all_cancelled` to the league (a follow-on of
the save), which posts each session's cancelled line in the results channel and asks the channel's
closing back of the round's lane (see `submission_changes`).

**A conversation that has ended drops its turns.** The conversation is the round's submission row;
a restart's clearing deletes it. A row closed by a cancellation still stands, so that the paste
typed before the cancellation is answered, and nothing saved, when its turn comes.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import FollowOn, PlannedStep, StepKind, StepResult, Verdict
from leaguebot.core.models.round import RoundFormat
from leaguebot.core.services.drivers.team_service import TeamService, lineup_holds_on
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue import queue_records, typed_turns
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
from leaguebot.core.services.seasons import season_service
from leaguebot.core.utils.channel_guard import is_league_manager
from leaguebot.framework.utils.log_lines import refusal_line, reply_reason
from leaguebot.framework.utils.member_names import member_named
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.points import scoring
from leaguebot.results.services.round_amendment import amendment_writes
from leaguebot.results.services.submission import result_submission_service as submissions, paste_reading
from leaguebot.results.services.points import season_points_service
from leaguebot.results.services.review import review_open_change, review_wait
from leaguebot.results.services.submission import resubmission_failure
from leaguebot.results.services.submission.submission_changes import (
    ALL_CANCELLED_KIND,
    LINEUP_KIND,
)
from leaguebot.results.services.submission.submission_steps import (
    POST,
    POST_PROMPT,
    TAKE_DOWN_CHOICE,
    post_choice_step,
    post_prompt_step,
    post_step,
    take_down_choice_step,
)
from leaguebot.results.stores import submission_store
from leaguebot.results.utils import mistake_list, results_formatter
from leaguebot.results.utils.results_formatter import already_entered_line, entered_line

KIND = "results.submission.turn"
CONFIG_KIND = "results.submission.config"
RESUBMISSION_KIND = "results.resubmission.turn"
RESUBMISSION_CONFIG_KIND = "results.resubmission.config"
SWAP_KIND = "results.resubmission.swap"
JUDGE = "judge"
SETTLE = "settle"
SAVE_SESSION = "save_session"
SAVE_DRAFT = "save_draft"
POST_CONFIG_CHOICE = "post_config_choice"
POST_OPENING_REVIEW = "post_opening_review"

__all__ = [
    "CONFIG_KIND", "KIND", "NO_CONFIG", "RESUBMISSION_CONFIG_KIND", "RESUBMISSION_KIND",
    "SWAP_KIND", "submission_config_change", "submission_turn_change", "take_paste", "turn_steps",
]

#: The configuration name a draft keeps for a season with none attached. A draft whose
#: configuration is unset is still awaiting its choice (`expected_resubmitted_session_on`), so a
#: season with nothing to choose stores this, and the swap saves the session with none.
NO_CONFIG = ""


@dataclass(frozen=True)
class _Held:
    """The round whose submission is held in a channel, with what its turns need to know of it:
    results' own row of the channel and core's facts of the round."""

    round_id: int
    closed: bool
    resubmitting: bool
    division_id: int
    round_number: int
    format: RoundFormat
    division_name: str
    season_id: int
    season_number: int
    resubmission_change: int | None


async def _round_held_in(db: aiosqlite.Connection, channel_id: int) -> _Held | None:
    """The round whose submission *channel_id* holds, read on *db*: results' row of the channel,
    and the round it names as core reads it. None where no row names the channel, or the round is
    gone."""
    held = await (
        await db.execute(
            "SELECT round_id, closed, resubmitting, resubmission_change "
            "FROM round_submission_channels WHERE channel_id = ?",
            (channel_id,),
        )
    ).fetchone()
    if held is None:
        return None
    facts = await season_service.round_facts_on(db, int(held["round_id"]))
    if facts is None:
        return None
    return _Held(
        round_id=int(held["round_id"]), closed=bool(held["closed"]),
        resubmitting=bool(held["resubmitting"]), division_id=facts.division_id,
        round_number=facts.round_number, format=facts.format, division_name=facts.division_name,
        season_id=facts.season_id, season_number=facts.season_number,
        resubmission_change=held["resubmission_change"],
    )

#: The tables a turn's saves may write.
_WRITES = (
    "session_results", "qualifying_session_results", "race_session_results",
    "round_submission_channels", "resubmission_drafts", "config_choices",
)

ServerConfig = Callable[[], Awaitable[Any]]


def _label(session: SessionType, row: _Held) -> str:
    return results_formatter.format_session_label(
        session, is_sprint=row.format is RoundFormat.SPRINT
    )


async def _session_entered(
    db: aiosqlite.Connection, payload: dict[str, Any], *, resubmission: bool
) -> bool:
    """Whether the session in *payload* is entered on *db*: a first submission's saved session, or
    a resubmission's draft that holds a configuration or is cancelled (`save_draft`'s own test)."""
    if resubmission:
        found = await (
            await db.execute(
                "SELECT 1 FROM resubmission_drafts WHERE round_id = ? AND session_type = ? "
                "AND (config_name IS NOT NULL OR status = 'CANCELLED')",
                (int(payload["round_id"]), str(payload["session_type"])),
            )
        ).fetchone()
    else:
        found = await (
            await db.execute(
                "SELECT 1 FROM session_results WHERE round_id = ? AND session_type = ?",
                (int(payload["round_id"]), str(payload["session_type"])),
            )
        ).fetchone()
    return found is not None


async def _picker_recorded(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
    """Whether the resubmission picker a choice was pressed on (``choice_message_id``) is recorded
    for the payload's round under the resubmission now in hand (``resubmission_change``). A choice
    that names no picker is taken as recorded."""
    pressed = payload.get("choice_message_id")
    if pressed is None:
        return True
    found = await (
        await db.execute(
            "SELECT 1 FROM config_choices AS c JOIN round_submission_channels AS r "
            "ON r.round_id = c.round_id "
            "WHERE c.message_id = ? AND c.round_id = ? AND c.resubmission = 1 "
            "AND c.resubmission_change IS r.resubmission_change",
            (int(pressed), int(payload["round_id"])),
        )
    ).fetchone()
    return found is not None


async def _take_down_other_pickers(
    db: aiosqlite.Connection, payload: dict[str, Any], *, resubmission: bool
) -> tuple[PlannedStep, ...]:
    """Once the session in *payload* is entered, on *db*: delete the row of the picker whose press
    entered it (``choice_message_id``, none for a pasted `CANCELLED`) and plan the closing of every
    other picker standing for that session of the round, first submission or resubmission as
    asked, each a job of this lane."""
    pressed = payload.get("choice_message_id")
    if pressed is not None:
        await submission_store.drop_choice(db, int(pressed))
    others = await (
        await db.execute(
            "SELECT message_id, channel_id FROM config_choices "
            "WHERE round_id = ? AND session_type = ? AND resubmission = ? ORDER BY message_id",
            (int(payload["round_id"]), str(payload["session_type"]), int(resubmission)),
        )
    ).fetchall()
    text = entered_line(payload)
    return tuple(
        PlannedStep(TAKE_DOWN_CHOICE, {
            "channel_id": int(other["channel_id"]), "message_id": int(other["message_id"]),
            "text": text,
        })
        for other in others
    )


def _turn_channel(payload: dict[str, Any]) -> int:
    return int(payload["channel_id"])


def _lane(payload: dict[str, Any]) -> str:
    return f"channel:{int(payload['channel_id'])}"


async def _conversation_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
    row = await (
        await db.execute(
            "SELECT 1 FROM round_submission_channels WHERE channel_id = ?",
            (int(payload["channel_id"]),),
        )
    ).fetchone()
    return row is not None


async def take_paste(
    bot: Any, message: discord.Message, *, queue: ChangeQueue, config: Any, router: OutputRouter
) -> None:
    """What the results cog does with a message typed in a channel: nothing, unless it is a league
    manager's in a round's open first submission; then it is turned away where a turn waits in the
    channel (the refusal logged), else, where a session is still expected, marked ⏳ and asked as
    a turn.

    *config* is the server configuration, read by the cog, which holds the league managers' role;
    *router* is the output router the turn-away refusal is logged through, handed by the cog.
    """
    async with get_connection(bot.db_path) as db:
        row = await _round_held_in(db, message.channel.id)
        if row is None or row.closed:
            return
        if not isinstance(message.author, discord.Member) or config is None or not (
            is_league_manager(config, message.author)
        ):
            return
        resubmitting = row.resubmitting
        expected = await (
            submissions.expected_resubmitted_session_on if resubmitting
            else submissions.expected_session_on
        )(db, row.round_id)
    if await typed_turns.turn_waiting(
        bot.db_path, queue.types, message.channel.id, held=queue.held_turn_channels()
    ):
        await typed_turns.turn_away(message, typed_turns.TURN_AWAY_NOTE)
        waiting = "its session" if expected is None else _label(expected, row)
        await router.post_log(
            refusal_line(
                member_named(message.author.display_name, message.author.id),
                "A results paste",
                f"Round {row.round_number} of season {row.season_number} "
                f"({row.division_name}) is still waiting on an "
                f"earlier paste for {waiting}",
            )
        )
        return
    if expected is None:
        # Every session is in: the round waits, or its review is open. The channel takes no more.
        return
    await typed_turns.mark(message)
    await queue.ask(
        RESUBMISSION_KIND if resubmitting else KIND,
        {
            "channel_id": message.channel.id,
            "message_id": message.id,
            "author_id": message.author.id,
            "content": message.content,
            "attachments": [attachment.url for attachment in message.attachments],
            "typed_at": message.created_at.isoformat(),
        },
        actor=message.author,
        what=(
            f"a resubmitted results paste for round {row.round_number}" if resubmitting
            else f"a results paste for round {row.round_number}"
        ),
    )


def _say(channel_id: int, text: str) -> PlannedStep:
    return PlannedStep(POST, {"channel_id": channel_id, "text": text})


def _refused_paste_line(
    named: str, *, season_number: object, division_name: object, round_number: object,
    session: str, content: str, reason: str | None = None,
) -> str:
    """The log channel's line for a results paste refused at its turn [RES-LOG-002, RES-LOG-003]:
    who pasted it, the season, division, round and session (as the round names
    it, [RES-CON-002]), the paste as typed
    (to 500 characters) and, where *reason* is given, a `reason:` line beneath the round's.

    A paste refused for its errors gives no reason, since the errors are its reason and the
    channel was told them; every other refusal gives the first line of what the channel was told.
    """
    why = "" if reason is None else f"  reason: {reason}\n"
    return (
        f"{named} | Results submitted | Refused\n"
        f"  season: {season_number}, division: {division_name}\n"
        f"  round: {round_number}, session: {session}\n"
        f"{why}"
        f"  input:\n```\n{content[:500]}\n```"
    )


def _refusal_of(named: str, payload: dict[str, Any], told: str) -> str:
    """The line for the paste a settled turn's *payload* carries, refused with what the channel
    was *told*."""
    return _refused_paste_line(
        named, season_number=payload["season_number"], division_name=payload["division_name"],
        round_number=payload["round_number"], session=str(payload["label"]),
        content=str(payload["input"]), reason=reply_reason(told),
    )


def turn_steps(
    queue: ChangeQueue,
    server_config: ServerConfig,
    teams: TeamService,
    router: OutputRouter,
    *,
    now: Callable[[], datetime],
    resubmission: bool = False,
) -> dict[str, Step]:
    """The jobs a dialogue's turn and its configuration change share, keyed by their names.

    With *resubmission* the turn judges against the session a resubmission expects and holds an
    accepted one as a draft (`save_draft`), in place of a first submission's `save_session`.
    *now* is the queue's clock, which dates the session `save_session` saves.
    """
    held_verb = "received" if resubmission else "saved"

    async def judge(ctx: StepContext) -> StepResult:
        payload = ctx.payload
        channel_id = int(payload["channel_id"])
        mark = {"channel_id": channel_id, "message_id": int(payload["message_id"])}
        clear = (PlannedStep(typed_turns.CLEAR_MARK, mark),)
        async with get_connection(ctx.db_path) as db:
            row = await _round_held_in(db, channel_id)
            if row is not None and row.resubmitting != resubmission:
                row = None
            expected = None if row is None else await (
                submissions.expected_resubmitted_session_on if resubmission
                else submissions.expected_session_on
            )(db, row.round_id)
        if row is None or expected is None:
            return StepResult(result={"judged": False}, then=clear)
        round_id = row.round_id
        label = _label(expected, row)
        content = str(payload["content"]).strip()
        season_number, division_name = row.season_number, row.division_name
        round_number = row.round_number

        def refused(reason: str | None = None) -> str:
            return _refused_paste_line(
                ctx.named, season_number=season_number, division_name=division_name,
                round_number=round_number, session=label, content=content, reason=reason,
            )

        closed = await amendment_writes.closed_by_cancellation(ctx.db_path, round_id)
        if closed:
            return StepResult(
                result={"refused": "closed"}, lines=(refused(reply_reason(closed)),),
                then=(_say(channel_id, closed), *clear),
            )
        base: dict[str, Any] = {
            "channel_id": channel_id,
            "round_id": round_id,
            "division_id": row.division_id,
            "season_id": row.season_id,
            "season_number": row.season_number,
            "round_number": row.round_number,
            "division_name": row.division_name,
            "session_type": expected.value,
            "input": content[:500],
            "label": label,
            "submitted_by": int(payload["author_id"]),
            "mark": mark,
        }
        # The resubmission the paste belongs to, which its request for a session names.
        belongs = (
            {"resubmission_change": row.resubmission_change} if resubmission else {}
        )
        base.update(belongs)
        if content.upper() == "CANCELLED":
            settle_cancelled = {
                **base, "status": "CANCELLED", "rows": [], "fl_override": None,
                "config_name": None,
                "held_then": f"Type `CANCELLED` for **{label}** again then.",
                "saved_text": f"✅ **{label}** marked as CANCELLED.",
            }
            return StepResult(
                result={"judged": "cancelled"},
                then=(PlannedStep(SETTLE, settle_cancelled), *clear),
            )

        lines = content.splitlines()
        current_of = await paste_reading.current_accounts(ctx.db_path)
        fl_override, lines, fl_refusal = paste_reading.extract_current_fl_override(
            lines, expected, current_of
        )
        if resubmission:
            # Checked against the resubmission's own drafts, not the stored results being
            # replaced: those may be wrong in exactly the way that made the manager resubmit.
            async with get_connection(ctx.db_path) as db:
                drafted = await submissions.resubmission_drafts_on(db, round_id)
            other = paste_reading.collected_team_assignments(drafted, expected)
        else:
            other = await paste_reading.other_active_team_assignments(ctx.db_path, round_id, expected)
        data = await paste_reading._build_division_validation_data(round_id, teams)
        errors, parsed = paste_reading.split_validation(
            paste_reading.validate_submission_block(
                lines, expected, data.division_driver_ids, data.team_of_role,
                data.reserve_team_role_id, data.driver_team_map, data.reserve_driver_ids,
                other_active_assignments=other, current_of=current_of,
                team_names=data.team_names, team_of_shorthand=data.team_of_shorthand,
                is_sprint=row.format is RoundFormat.SPRINT,
                roleless_team_of_driver=data.roleless_team_of_driver,
            )
        )
        again = PlannedStep(
            POST_PROMPT,
            {
                "channel_id": channel_id, "round_id": round_id, "session_type": expected.value,
                **belongs,
            },
        )
        if fl_refusal is not None:
            errors.insert(0, fl_refusal)
        fl_fault = None if fl_override is None else paste_reading.fl_override_fault(
            lines, fl_override, current_of
        )
        fl_mistake = None if fl_fault is None else f"FL override <@{fl_override}> {fl_fault}"
        if not expected.is_qualifying and fl_override is None and fl_refusal is None:
            shared = paste_reading.shared_fastest_lap_fault(lines, current_of)
            if shared is not None:
                errors.append(shared)
        if errors:
            if fl_mistake is not None:
                errors.append(fl_mistake)
            if len(errors) > 1:
                errors = [mistake_list.on_one_line(e) for e in errors]
            error_list = "\n".join(f"- {e}" for e in errors)
            said = f"❌ Validation failed:\n{error_list}\nPlease correct and resubmit."
            return StepResult(
                result={"refused": "validation"}, lines=(refused(),),
                # One job, however many messages it takes [RES-SUB-027]: the handler leaves none
                # of a refusal refused part-way standing, so a retry lists every mistake once.
                then=(_say(channel_id, said), again, *clear),
            )
        if fl_mistake is not None:
            return StepResult(
                result={"refused": "fastest lap"},
                lines=(refused(fl_mistake),),
                then=(
                    _say(channel_id, f"❌ {fl_mistake}. Please correct and resubmit."),
                    again, *clear,
                ),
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
        # Each driver's team in the lineup the paste was judged by, for the save to keep.
        judged_teams = [
            [each["driver_user_id"], data.driver_team_map[each["driver_user_id"]]]
            for each in driver_rows if each["driver_user_id"] in data.driver_team_map
        ]
        accepted = (
            f"{ctx.named} | Results submitted | Success\n"
            f"  season: {row.season_number}, division: {row.division_name}\n"
            f"  round: {row.round_number}, session: {label}\n"
            f"  input:\n```\n{content[:500]}\n```"
        )
        settle_paste = {
            **base, "status": "ACTIVE", "rows": driver_rows, "fl_override": fl_override,
            "judged_teams": judged_teams,
            "held_then": f"Paste **{label}** again then.",
            "saved_text": f"✅ **{label}** results {held_verb}.",
            "accepted_line": accepted,
        }
        # What the configuration's choice has to say is said with the save, in one post.
        said = f"✅ **{label}** results {held_verb}."
        config_names = await season_points_service.get_attached_config_names(
            ctx.db_path, row.season_id
        )
        if len(config_names) == 1:
            return StepResult(
                result={"judged": "single configuration"},
                then=(
                    PlannedStep(SETTLE, {
                        **settle_paste, "config_name": config_names[0],
                        "saved_text": f"✅ Auto-selected config **{config_names[0]}** "
                                      f"(only one attached).\n{said}",
                    }),
                    *clear,
                ),
            )
        if config_names:
            return StepResult(
                result={"judged": "configuration to choose"},
                then=(
                    PlannedStep(POST_CONFIG_CHOICE, {
                        "channel_id": channel_id,
                        "text": "🔧 Select the points configuration for this session:",
                        "config_names": config_names,
                        "settle": {**settle_paste, "mark": None},
                        "session": f"the {label} of round {row.round_number} "
                                   f"({row.division_name})",
                    }),
                    *clear,
                ),
            )
        return StepResult(
            result={"judged": "no configuration"},
            then=(
                PlannedStep(SETTLE, {
                    **settle_paste, "config_name": NO_CONFIG if resubmission else None,
                    "saved_text": said if resubmission else (
                        "⚠️ No points configuration attached to this season. "
                        f"Results will be saved without a config.\n{said}"
                    ),
                }),
                *clear,
            ),
        )

    async def settle(ctx: StepContext) -> StepResult:
        """Hold the session back where its round's submission was closed by a cancellation or
        another round of the division is being amended, else save it. Read as it is about to be
        written, so an amendment opened while the manager chose the configuration still holds. A
        cancellation saved after this, before the save, is read again by `save_session`."""
        payload = ctx.step_payload
        channel_id = int(payload["channel_id"])
        round_id = int(payload["round_id"])
        held = await amendment_writes.closed_by_cancellation(ctx.db_path, round_id) or (
            await amendment_writes.held_by_amendment(
                ctx.db_path, round_id, int(payload["division_id"]), then=str(payload["held_then"])
            )
        )
        if held:
            return StepResult(
                result={"held": True}, lines=(_refusal_of(ctx.named, payload, held),),
                then=(_say(channel_id, held),),
            )
        return StepResult(
            result={"held": False},
            then=(PlannedStep(SAVE_DRAFT if resubmission else SAVE_SESSION, dict(payload)),),
        )

    async def save_session(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        round_id = int(payload["round_id"])
        session = SessionType(payload["session_type"])
        channel_id = int(payload["channel_id"])
        closed = await amendment_writes.closed_by_cancellation_on(db, round_id)
        if closed:
            # A cancellation's save came between the settling and this save: both hold the write
            # lock in turn, so it is read here and the session is not saved against its round.
            return StepResult(
                result={"saved": False, "closed": True},
                lines=(_refusal_of(ctx.named, payload, closed),),
                then=(_say(channel_id, closed),),
            )
        already = await (
            await db.execute(
                "SELECT 1 FROM session_results WHERE round_id = ? AND session_type = ?",
                (round_id, session.value),
            )
        ).fetchone()
        if already is not None:
            # A backstop: two pickers for one session reach the queue, and the first saved
            # it. A second press of one picker never gets here, the view refusing it, and a press on
            # another picker of the session is refused by the change's check.
            return StepResult(result={"saved": False})
        saved_id = await submissions._save_session_result_in_tx(
            db, round_id, int(payload["division_id"]), session, str(payload["status"]),
            payload["config_name"], int(payload["submitted_by"]), list(payload["rows"]),
            payload["fl_override"], now=now(),
        )
        kept: tuple[FollowOn, ...] = ()
        judged_teams = payload.get("judged_teams", ())
        if not await lineup_holds_on(db, round_id, judged_teams):
            kept = (FollowOn(
                LINEUP_KIND,
                {"round_id": round_id, "session_type": session.value,
                 "judged_teams": judged_teams},
                f"keeping the drivers of round {payload['round_number']}'s {payload['label']} "
                "in its lineup",
            ),)
        if payload["config_name"] is not None:
            await scoring._apply_points_in_tx(
                db, saved_id, int(payload["season_id"]), str(payload["config_name"]), session
            )
        lines = tuple(
            line for line in (payload.get("accepted_line"), payload.get("choice_line")) if line
        )
        taken = await _take_down_other_pickers(db, payload, resubmission=False)
        then: list[PlannedStep] = [_say(channel_id, str(payload["saved_text"]))]
        upcoming = await submissions.expected_session_on(db, round_id)
        if upcoming is not None:
            then.append(PlannedStep(
                POST_PROMPT,
                {"channel_id": channel_id, "round_id": round_id, "session_type": upcoming.value},
            ))
            return StepResult(
                result={"saved": True}, lines=lines, then=(*then, *taken), follow_ons=kept,
            )
        entered = await (
            await db.execute(
                "SELECT id, session_type, status FROM session_results WHERE round_id = ?",
                (round_id,),
            )
        ).fetchall()
        if all(found["status"] == "CANCELLED" for found in entered):
            # No tables to carry the sessions' notes and no review: the league posts them in the
            # results channel and asks the channel's closing back of this lane
            # [RES-SUB-055, RES-SUB-056].
            order = list(SessionType)
            cancelled = sorted(
                ((found["session_type"], int(found["id"])) for found in entered),
                key=lambda pair: order.index(SessionType(pair[0])),
            )
            return StepResult(
                result={"saved": True, "all_cancelled": True}, lines=lines, then=(*then, *taken),
                follow_ons=(FollowOn(
                    ALL_CANCELLED_KIND,
                    {
                        "round_id": round_id, "channel_id": channel_id,
                        "round_number": int(payload["round_number"]),
                        "sessions": [
                            {"session_id": session_id, "session_type": session_type}
                            for session_type, session_id in cancelled
                        ],
                    },
                    f"posting round {payload['round_number']}'s cancelled sessions",
                ),),
            )
        # Judged in the save, so that an earlier round ended just before it is not waited for.
        if await review_wait.review_waits_on(db, round_id):
            return StepResult(
                result={"saved": True}, lines=lines, then=(*then, *taken),
                follow_ons=(*kept, review_wait.wait_request(
                    round_id, channel_id, round_number=int(payload["round_number"]),
                    division_name=str(payload["division_name"]),
                )),
            )
        then.append(PlannedStep(POST_OPENING_REVIEW, {"channel_id": channel_id, "round_id": round_id}))
        asked: dict[str, Any] = {
            "round_id": round_id,
            "round_number": int(payload["round_number"]),
            "division_name": payload["division_name"],
            "label": "Provisional Results",
            "publish": True,
        }
        if payload.get("mark") is not None:
            asked["mark"] = payload["mark"]
        return StepResult(
            result={"saved": True, "review_asked": True}, lines=lines, then=(*then, *taken),
            follow_ons=(*kept, FollowOn(
                review_open_change.KIND, asked,
                f"the penalty review of round {payload['round_number']}",
            ),),
        )

    async def save_draft(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Hold the session as a draft of the resubmission, then ask for the next session, or, with
        every session drafted, hand the swap of the round's results to the league and, unless every
        one is cancelled, say in the channel that the results are being posted."""
        payload = ctx.step_payload
        round_id = int(payload["round_id"])
        channel_id = int(payload["channel_id"])
        session = SessionType(payload["session_type"])
        already = await (
            await db.execute(
                "SELECT 1 FROM resubmission_drafts WHERE round_id = ? AND session_type = ? "
                "AND (config_name IS NOT NULL OR status = 'CANCELLED')",
                (round_id, session.value),
            )
        ).fetchone()
        if already is not None:
            # A backstop: two pickers for one session reach the queue, and the first held
            # it. A second press of one picker never gets here, the view refusing it, and a press on
            # another picker of the session is refused by the change's check.
            return StepResult(result={"saved": False})
        await submission_store.save_draft(
            db, round_id, session, str(payload["status"]), payload["rows"], payload["fl_override"],
            payload["config_name"], int(payload["submitted_by"]),
        )
        lines = tuple(
            line for line in (payload.get("accepted_line"), payload.get("choice_line")) if line
        )
        taken = await _take_down_other_pickers(db, payload, resubmission=True)
        then: list[PlannedStep] = [_say(channel_id, str(payload["saved_text"]))]
        upcoming = await submissions.expected_resubmitted_session_on(db, round_id)
        if upcoming is not None:
            then.append(PlannedStep(
                POST_PROMPT,
                {
                    "channel_id": channel_id, "round_id": round_id,
                    "session_type": upcoming.value,
                    "resubmission_change": payload.get("resubmission_change"),
                },
            ))
            return StepResult(result={"saved": True}, lines=lines, then=(*then, *taken))
        drafted = await submissions.resubmission_drafts_on(db, round_id)
        announcement = await (
            await db.execute(
                "SELECT resubmit_prompt_message_id, resubmission_change "
                "FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        everything_cancelled = all(each.status == "CANCELLED" for each in drafted)
        if not everything_cancelled:
            then.append(PlannedStep(
                POST_OPENING_REVIEW, {"channel_id": channel_id, "round_id": round_id}
            ))
        asked: dict[str, Any] = {
            "round_id": round_id,
            "channel_id": channel_id,
            "division_id": int(payload["division_id"]),
            "season_id": int(payload["season_id"]),
            "round_number": int(payload["round_number"]),
            "division_name": payload["division_name"],
            "cancel_message_id": (
                None if announcement is None else announcement["resubmit_prompt_message_id"]
            ),
            "resubmission_change": (
                None if announcement is None else announcement["resubmission_change"]
            ),
            "all_cancelled": everything_cancelled,
        }
        if payload.get("mark") is not None and not everything_cancelled:
            asked["mark"] = payload["mark"]
        return StepResult(
            result={"saved": True, "review_asked": not everything_cancelled}, lines=lines,
            then=(*then, *taken),
            follow_ons=(FollowOn(
                SWAP_KIND, asked,
                f"replacing round {payload['round_number']}'s results with the resubmission",
            ),),
        )

    async def post_opening_review(ctx: StepContext) -> StepResult:
        """Say in the channel that the provisional results and standings are being posted and the
        review follows, with a job number and, where the league's queue is stopped, the job it is
        stopped at [RES-SUB-053].

        The number is of the first job of the change that starts the posting: the review's opening
        for a first submission, the swap (`SWAP_KIND`) for a resubmission. The swap does not say
        the line itself: it waits on the league's lane, so the line would wait behind a stopped
        league queue, and a post Discord refused would stop that lane.

        One case is accepted. With the league's queue stopped, a manager who presses Cancel and
        then still pastes the last session is told that the results will be posted, though the
        cancel, ahead in the queue, ends the resubmission first.

        A resubmission that fails is the same: with the league's queue stopped, the review asked
        for as failed waits behind it, comes back once that clears, and a session pasted meanwhile
        is lost, as after a Cancel."""
        payload = ctx.step_payload
        change = await queue_records.latest_change_for_round(
            ctx.db_path, SWAP_KIND if resubmission else review_open_change.KIND,
            int(payload["round_id"]),
        )
        if change is None or change.first_job is None:
            return StepResult(result={"line": None})
        first = change.first_job
        _, stopped_at = await queue.job_numbers(change.change_id)
        line = (
            "⏳ Posting the provisional results and standings; the penalty review follows "
            f"(job #{first})."
        )
        if stopped_at is not None:
            line += (
                f" The queue is stopped at job #{stopped_at}, so they are posted once that job "
                "is cleared."
            )
        return StepResult(
            result={"line": line}, then=(_say(int(payload["channel_id"]), line),)
        )

    async def record_choice(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        """Save the picker with its post, so that entering its session, or the end of the
        resubmission it stands in, can take it down."""
        payload = ctx.step_payload
        await submission_store.record_choice(
            db, int(result.result["message_id"]), int(payload["channel_id"]),
            int(payload["settle"]["round_id"]), str(payload["settle"]["session_type"]),
            resubmission=bool(resubmission),
        )

    async def choice_view(ctx: StepContext) -> discord.ui.View:
        payload = ctx.step_payload
        return submissions._ConfigSelectView(
            list(payload["config_names"]), await server_config(),
            session=str(payload["session"]),
            ask=(
                queue,
                RESUBMISSION_CONFIG_KIND if resubmission else CONFIG_KIND,
                dict(payload["settle"]),
            ),
            text=str(payload["text"]), router=router,
        )

    async def describe_judge(_ctx: StepContext) -> str:
        return "reading a results paste"

    async def describe_settle(_ctx: StepContext) -> str:
        return "checking that the session can be entered"

    async def describe_save(ctx: StepContext) -> str:
        payload = ctx.step_payload
        return f"saving the {payload['label']} of round {payload['round_number']}"

    async def describe_draft(ctx: StepContext) -> str:
        payload = ctx.step_payload
        return f"holding the {payload['label']} of round {payload['round_number']}'s resubmission"

    async def describe_opening_review(_ctx: StepContext) -> str:
        return "working out the number of the job that posts the results"

    async def still_marked(ctx: StepContext) -> bool:
        """The last paste's ⏳ stays until the review's prompt appears and clears it."""
        return not any(
            view.name in (SAVE_SESSION, SAVE_DRAFT) and view.result
            and view.result.get("review_asked")
            for view in ctx.steps
        )

    return {
        JUDGE: Step(JUDGE, StepKind.ACT, judge, describe=describe_judge),
        SETTLE: Step(SETTLE, StepKind.ACT, settle, describe=describe_settle),
        SAVE_SESSION: Step(SAVE_SESSION, StepKind.SAVE, save_session, describe=describe_save),
        SAVE_DRAFT: Step(SAVE_DRAFT, StepKind.SAVE, save_draft, describe=describe_draft),
        POST: post_step(describing="posting a line in the submission channel"),
        POST_PROMPT: dataclasses.replace(
            post_prompt_step(),
            still_due=resubmission_failure.still_resubmitting if resubmission else None,
        ),
        POST_CONFIG_CHOICE: dataclasses.replace(
            post_choice_step(
                POST_CONFIG_CHOICE, choice_view,
                describing="posting the points configuration choice", record=record_choice,
            ),
            still_due=resubmission_failure.still_resubmitting if resubmission else None,
        ),
        TAKE_DOWN_CHOICE: take_down_choice_step(),
        POST_OPENING_REVIEW: Step(
            POST_OPENING_REVIEW, StepKind.ACT, post_opening_review,
            describe=describe_opening_review,
        ),
        typed_turns.CLEAR_MARK: dataclasses.replace(
            typed_turns.clear_mark_step(), still_due=still_marked
        ),
        **(
            {resubmission_failure.CLOSE: resubmission_failure.close_step((POST_PROMPT,))}
            if resubmission else {}
        ),
    }


def _checking(
    resubmission: bool, *, turn: bool = False
) -> Callable[[CheckContext], Awaitable[Verdict]]:
    """The check of a turn or its configuration: due while the round's submission stands, and,
    for a resubmission's configuration, while the round is still being resubmitted.

    A resubmission's *turn* is due while the submission stands: its judge finds a round no longer
    resubmitting and clears the paste's mark, which a check that dropped the change would leave
    on the message with no one to answer it.

    A resubmission's choice is refused, as its resubmission having ended, where the picker pressed
    is not recorded under the resubmission in hand (`_picker_recorded`). One recorded under an
    earlier resubmission was left standing by a take-down a league admin discarded. Every picker of
    a resubmission is recorded in the save that follows its post, so one with no row was posted as
    Cancel or a restart ended its resubmission (or its record is still being saved, when a press is
    refused and may be made again a moment later): it stands untracked, and without this a press on
    it once a new resubmission has started would enter the ended one's paste into the new one.
    Pinned by `test_a_picker_left_by_an_ended_resubmission_cannot_enter_the_next_one`.

    A configuration's choice is also refused where its session is already entered (a saved session
    of the round, or a draft that has a configuration or is cancelled): the member is told so, and
    nothing is asked. A picker for it should have been closed (see `entered_line`); this stands
    for the press that reached a button before it was.
    """

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT resubmitting FROM round_submission_channels WHERE channel_id = ?",
                    (int(ctx.payload["channel_id"]),),
                )
            ).fetchone()
            if row is None:
                return Verdict.not_due("the round's submission is gone")
            if resubmission and not turn and not row["resubmitting"]:
                return Verdict.not_due("the resubmission has ended")
            if not turn and await _session_entered(db, ctx.payload, resubmission=resubmission):
                return Verdict.refuse(already_entered_line(ctx.payload))
            if resubmission and not turn and not await _picker_recorded(db, ctx.payload):
                return Verdict.not_due("the resubmission has ended")
        return Verdict.go()

    return check


def submission_turn_change(
    *,
    queue: ChangeQueue,
    server_config: ServerConfig,
    teams: TeamService,
    router: OutputRouter,
    now: Callable[[], datetime],
    resubmission: bool = False,
) -> ChangeType:
    """The `results.submission.turn` change type, for the builder to register; with
    *resubmission*, `results.resubmission.turn`, a resubmission's paste held as a draft.

    *queue* is the change queue, which tells the job the last paste's line says it is stopped at
    [RES-SUB-053]; *server_config* reads the server configuration the points-configuration picker
    checks its presser against; *teams* is the team service the paste's validation reads the
    round's lineup from; *now* is the queue's clock, which dates the session saved. The payload
    is ``channel_id``, ``message_id``, ``author_id``, ``content``, ``attachments`` and
    ``typed_at`` of the pasted message.

    A resubmission's asks for a session only while the round is still being resubmitted, and ends
    with ``close``: a Discard of that request fails the resubmission [RES-REV-069]
    (`resubmission_failure.close_step`).
    """

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    kind = RESUBMISSION_KIND if resubmission else KIND
    closing = (PlannedStep(resubmission_failure.CLOSE),) if resubmission else ()
    return ChangeType(
        kind=kind,
        opening=(PlannedStep(JUDGE), *closing),
        steps=turn_steps(queue, server_config, teams, router, now=now, resubmission=resubmission),
        check=_checking(resubmission, turn=True),
        key=lambda payload: f"{kind}:{payload['message_id']}",
        doing=lambda _payload: (
            "Taking a resubmitted results paste" if resubmission else "Taking a results paste"
        ),
        outcome=outcome,
        lane=_lane,
        conversation_open=_conversation_open,
        writes=_WRITES,
        turn_channel=_turn_channel,
    )


def submission_config_change(
    *,
    queue: ChangeQueue,
    server_config: ServerConfig,
    teams: TeamService,
    router: OutputRouter,
    now: Callable[[], datetime],
    resubmission: bool = False,
) -> ChangeType:
    """The `results.submission.config` change type, for the builder to register: a session pasted
    and judged, saved with the configuration its press chose; with *resubmission*,
    `results.resubmission.config`, held as a draft.

    The payload is the session's (`judge`'s ``settle``) with ``config_name`` and the press's
    ``choice_line``. *now* is the queue's clock, which dates the session saved. A resubmission's
    ends with ``close``, as its turn does, and its reply also says where the resubmission then
    failed, or had already ended.
    """

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        closing = (PlannedStep(resubmission_failure.CLOSE),) if resubmission else ()
        return (PlannedStep(SETTLE, dict(payload)), *closing)

    def saved_or_not(ctx: OutcomeContext) -> str:
        payload = ctx.payload
        if any(
            view.name in (SAVE_SESSION, SAVE_DRAFT) and view.done
            and (view.result or {}).get("saved")
            for view in ctx.steps
        ):
            return (
                f"✅ The {payload['label']} of round {payload['round_number']} is "
                f"{'held' if resubmission else 'saved'}, scored by **{payload['config_name']}**."
            )
        held = next(
            (
                str(view.payload["text"]) for view in ctx.steps
                if view.name == POST and view.payload.get("text")
            ),
            None,
        )
        return held or "ℹ️ Nothing was saved."

    def outcome(ctx: OutcomeContext) -> str:
        said = saved_or_not(ctx)
        closed = next(
            (view.result or {} for view in ctx.steps if view.name == resubmission_failure.CLOSE),
            {},
        )
        if closed.get("failed"):
            return (
                f"{said}\n❌ The resubmission then failed: the next session could not be asked "
                "for. The earlier results stand, and the penalty review is being opened again."
            )
        if closed.get("ended"):
            return f"{said}\nℹ️ The resubmission had already ended. The earlier results stand."
        return said

    kind = RESUBMISSION_CONFIG_KIND if resubmission else CONFIG_KIND
    return ChangeType(
        kind=kind,
        opening=(),
        plan=plan,
        steps=turn_steps(queue, server_config, teams, router, now=now, resubmission=resubmission),
        check=_checking(resubmission),
        key=lambda payload: f"{kind}:{payload['channel_id']}:{payload['session_type']}",
        doing=lambda payload: (
            f"{'Holding' if resubmission else 'Saving'} the {payload['label']} of round "
            f"{payload['round_number']} with the {payload['config_name']} configuration"
        ),
        outcome=outcome,
        lane=_lane,
        conversation_open=_conversation_open,
        writes=_WRITES,
        turn_channel=_turn_channel,
    )
