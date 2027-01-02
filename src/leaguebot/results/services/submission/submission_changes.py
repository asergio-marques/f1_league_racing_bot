"""`results.submission.open`: opening a round's results submission on the change queue (#439, 6b).

A round's start timer asks the queue, as the bot, for this change. Its jobs move the round off
NOT_RUN (`start_round`, written through core's season service so that results writes no `rounds`
row itself) and record in the same save the lineup the round starts with (core's
`record_round_lineup_on`), create the round's submission channel beside the interaction channel and record it
(`create_channel`, [RES-SUB-003]), post the opening that pings the league
managers' role and the first session's prompt. Where results are off, the round has nothing to wait
for: it ends FINAL and the change asks the season's wind-down, creating no channel.

**The round's start and the channel's creation cannot be discarded.** Without the start the round
would never open for results and its season could never be completed; without the creation it would
never have its results submitted. Discard on either is refused, and only a Retry or one of the bot's
own tries clears it [COR-QUE-067, RES-SUB-010]. A start dropped by Retry, because its round was
cancelled meanwhile, leaves nothing owed (`still_due`). The channel's posts are planned by the
creation itself, which knows the channel they go in, and neither is due once that channel is gone
from the server: its replacement makes its own.

**A round whose start falls while the queue is stopped** is asked for all the same and waits its
turn: it stays NOT_RUN, and so cancellable, until the queue reaches the opening (Q17). A round
cancelled before then is found no longer due and the opening is dropped. So is a round whose start
an amendment has meanwhile moved ahead, where the ask is the round's start's (`at_its_start`): the
check judges again, as the opening comes up to run, that the start has passed by the queue's clock
and the round is still to be run, which is what lets the late job and a restart's catch-up always
ask, and an amendment or cancellation of the round in hand ahead of the opening decide it.

**No results channel stops the queue**, the stop naming `/results channel results`: the creation
job finds, as it runs, that the division's results channel is unset or gone from the server, and
stops rather than passing over the round. It reads the channel then, from the database, so a Retry
after the channel is set goes through. The round has moved off NOT_RUN by then, as for any refusal
of the creation.

The change runs on the league lane, whatever asked: a timer, the restart or test mode's advance.

**`results.submission.lineup`** records a postponed round's lineup again at its new start: a round
moved ahead after it started, and still awaiting its results, is judged by the seats held as the
new start comes. One save (`record`), on the league lane, in order with the seat changes, the
drivers entered in one of the round's sessions keeping their place. It posts nothing and leaves the
submission channel alone. It is due while results is on, core's `lineup_owed_on` holds and a
session is still to be entered, so a round moved again, entered in full (one waiting for an
earlier round among them) or cancelled meanwhile is dropped. It cannot be discarded: the round
would be judged by the wrong seats.

The same change, handed ``judged_teams``, is what a session's save asks where the lineup was taken
again after its paste was judged (`submission_turn_change`): its one save puts that session's
drivers back under the teams they were judged by (core's `restore_to_lineup_on`). The session is
entered by then, so it is due while the round is there, whatever has become of it.

**`results.submission.restart`** is the start-up's own: a first paste a restart cut short is
cleared (`clear`: the round's sessions and its submission row, which ends the old conversation, the
drivers of those sessions first marked to keep their place in the round's lineup), its
channel deleted (`delete_channel`, whose refusal stops the league lane, the lane that asked) and
`results.submission.open` asked afresh as a follow-on, whose channel creation cannot be discarded.
The log line telling the league to re-submit is written in the clearing's save. The clearing cannot
be discarded either: without it the round would take no results until the bot next restarts. It
completes, doing nothing, where its round's row is gone.

**`results.submission.all_cancelled`** is what a submission whose every session was entered as
cancelled hands the league [RES-SUB-055, RES-OUT-024]. **It ends the round cancelled** (`end_round`,
its first job, which cannot be discarded: without it the round would never finish and its season
could never be completed): the status, its audit, the division's finishing and the season's move on
are one save of core's, and the round is marked as not held, which sets it apart from a round
called off. There are no Provisional Results to carry the sessions' notes, so it then posts each
session's "This session was cancelled." line in the division's results channel, in running order,
each recorded as that session's results message (the posting job the review's tables use), and the
round's calendar again, struck through, where one was posted; and asks
**`results.submission.close_channel`** on the round's own lane. That says "⏭️" in the submission
channel and deletes it, closing the round's row with the deletion: the conversation ending itself,
so a refusal stops the round's lane alone and the channel keeps its row for the retry. One line in
the log channel records the ending, with whatever a league admin discarded beneath it.
The ending round no longer holds the later ones, so `end_round`'s save also asks what the
division's waiting rounds are now owed (`review_wait.wait_follow_ons_on`).
"""
from __future__ import annotations

import dataclasses
import re
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    ChangeOrigin,
    FollowOn,
    GuildUnavailable,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.round import RoundFormat, RoundStatus
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.change_queue import (
    ChangeQueue,
    LentReply,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.core.services.seasons import season_service
from leaguebot.results.services.publishing.cancellation_notice import ask_cancelled_notice
from leaguebot.core.services.rounds.calendar_post_service import POST_CALENDAR, calendar_steps
from leaguebot.core.services.cancellations.cancellation_changes import not_notified
from leaguebot.core.services.cancellations.cancellation_notice_service import failure_log_lines
from leaguebot.core.services.drivers.team_service import (
    keep_in_lineup_on,
    lineup_owed_on,
    record_round_lineup_on,
    restore_to_lineup_on,
)
from leaguebot.core.services.seasons.season_lifecycle_service import WIND_DOWN, kept_line
from leaguebot.core.services.seasons.season_service import set_round_status_on
from leaguebot.framework.utils.channels import channel_gone
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.results.services.publishing.standings_redraw import REDRAW_STANDINGS
from leaguebot.results.services.review import review_posting, review_wait
from leaguebot.results.services.module.module_switch_settings import results_enabled_on
from leaguebot.results.services.review.review_posting import (
    DELETE_CHANNEL,
    DELETE_MESSAGE,
    NAMES,
    POST_SESSION_RESULTS,
    POST_STANDINGS,
    display_names,
    posting_steps,
    withdraw_round_standings_on,
)
from leaguebot.core.services.test_mode.test_mode_service import (
    AdvanceOutcome,
    AdvanceStep,
    AdvanceStepFailed,
    PhaseEntry,
    round_result_status,
)
from leaguebot.results.services.submission.result_submission_service import (
    _PROFILES_IN_ROUND_SQL,
    expected_session_on,
    get_sessions_for_format,
    is_submission_open,
)
from leaguebot.results.services.standings.standings_service import cascade_recompute_from_round_on
from leaguebot.results.services.submission.submission_steps import (
    CREATE_CHANNEL,
    POST,
    POST_PROMPT,
    create_channel_step,
    post_prompt_step,
    post_step,
)
from leaguebot.results.stores import session_result_store, submission_store
from leaguebot.results.utils import results_formatter

if TYPE_CHECKING:
    from leaguebot.core.models.server_config import ServerConfig
    from leaguebot.image.services.render.image_drawing import ImageDrawing
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview

KIND = "results.submission.open"
START_ROUND = "start_round"
POST_OPENING = "post_opening"
#: Where the opening's mention goes, until the creation knows the role is on the server.
_MENTION = "<<mention>>"

#: The restart's clearing of a submission a restart cut short.
RESTART_KIND = "results.submission.restart"
CLEAR = "clear"
#: The taking again of a postponed round's lineup at its new start.
LINEUP_KIND = "results.submission.lineup"
RECORD_LINEUP = "record"

#: A submission whose every session was cancelled: the league's notes, then the lane's closing.
ALL_CANCELLED_KIND = "results.submission.all_cancelled"
CLOSE_KIND = "results.submission.close_channel"
ASK_CLOSE = "ask_close"
#: The first job of that change: the round ends cancelled.
END_ROUND = "end_round"

__all__ = [
    "ALL_CANCELLED_KIND", "CLOSE_KIND", "KIND", "LINEUP_KIND", "RESTART_KIND", "advance_step",
    "ask_submission_lineup", "ask_submission_open", "ask_submission_restart",
    "clear_submission_on", "submission_all_cancelled_change", "submission_channel_request",
    "submission_close_change", "submission_lineup_change", "submission_open_change",
    "submission_restart_change",
]

def _make_slug(name: str) -> str:
    """Convert a division name to a Discord-channel-safe slug."""
    slug = name.lower().replace(" ", "-")
    slug = re.sub(r"[^a-z0-9-]", "", slug)
    return slug[:24]  # keep channel name short


async def _channel_not_gone(ctx: StepContext) -> bool:
    """Whether the channel a post goes in still stands on the server: a submission channel
    deleted by hand takes its posts with it, and its replacement makes its own. A server missing
    from the cache, or unavailable, says nothing, so the post stays due."""
    guild = await league_guild(ctx.bot)
    return guild is None or not channel_gone(guild, int(ctx.step_payload["channel_id"]))


def submission_channel_request(
    server: ServerConfig | None, facts: season_service.RoundFacts,
) -> dict[str, Any]:
    """What the channel of a round's submission is created with (`create_channel_step`): its name,
    the channel whose category it joins (the league's interaction channel) and the roles that may
    read and write in it, the league managers' and the league admins'. The opening and the
    replacement of a deleted channel both ask with it, so that the two channels are alike."""
    roles = () if server is None else (server.manager_role_id, server.league_admin_role_id)
    return {
        "name": f"S{facts.season_number}-{_make_slug(facts.division_name)}-"
                f"R{facts.round_number}-results",
        "beside_channel_id": None if server is None else server.interaction_channel_id,
        "role_ids": [each for each in roles if each],
    }


def submission_open_change(*, config: ConfigService, now: Callable[[], datetime]) -> ChangeType:
    """The `results.submission.open` change type, for the builder to register.

    *config* reads the league's roles and channels on the opening's connection, to name who sees the
    channel. *now* is the queue's clock, read when the channel's row is written and, for an opening
    asked by the round's start, by the check that judges the start has come. The payload is
    ``{"round_id": int}``, with ``"at_its_start": True`` where the round's start asked it (its job on
    time or late, or the restart's catch-up), so that the check judges the round still due.
    """

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            row = await season_service.round_facts_on(db, int(ctx.payload["round_id"]))
        if row is None:
            return Verdict.not_due("the round is gone")
        if row.status is RoundStatus.CANCELLED:
            return Verdict.not_due("the round was cancelled")
        if ctx.payload.get("at_its_start"):
            # Asked by the round's start, on time or caught up: the round is judged due again here,
            # the change having waited its turn, behind an amendment or a cancellation of the round
            # among them. An amendment that has since moved the start ahead, or a change that has
            # since opened or ended the round, leaves nothing to open; one refused leaves the
            # opening to run.
            if row.status is not RoundStatus.NOT_RUN:
                return Verdict.not_due("the round is no longer to be run")
            if row.scheduled_at > now():
                return Verdict.not_due("the round's start has not come")
        async with get_connection(ctx.db_path) as db:
            standing = await (
                await db.execute(
                    "SELECT 1 FROM round_submission_channels WHERE round_id = ? AND closed = 0",
                    (int(ctx.payload["round_id"]),),
                )
            ).fetchone()
        if standing is not None:
            # An earlier opening already made the channel (this one waited behind it, as test
            # mode's advance can ask twice): a second would orphan the first's channel.
            return Verdict.not_due("the round's submission is already open")
        return Verdict.go()

    async def not_cancelled(ctx: StepContext) -> bool:
        async with get_connection(ctx.db_path) as db:
            row = await season_service.round_facts_on(db, int(ctx.payload["round_id"]))
        return row is not None and row.status is not RoundStatus.CANCELLED

    async def opening_due(ctx: StepContext) -> bool:
        return await not_cancelled(ctx) and await _channel_not_gone(ctx)

    async def start_round(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        round_id = int(ctx.payload["round_id"])
        row = await season_service.round_facts_on(db, round_id)
        if row is None:
            raise LookupError(f"round {round_id} is not there to start")
        if not await results_enabled_on(db):
            # Nobody will ever enter a result, so the round ends here; the division finishing may
            # have been the season's last, which the wind-down judges (the queue drops it if not).
            await set_round_status_on(
                db, round_id, RoundStatus.FINAL, only_from=(RoundStatus.NOT_RUN.value,)
            )
            await season_service.refresh_division_status_on(db, row.division_id)
            return StepResult(
                result={"results": False},
                follow_ons=(FollowOn(WIND_DOWN, {}, f"Winding the season down after {ctx.what}"),),
            )
        # The round keeps the seats held as it starts, by which its results are judged. Only as
        # it leaves NOT_RUN: a start run again, by a restart reopening a submission, records
        # nothing over the first.
        if await set_round_status_on(
            db, round_id, RoundStatus.AWAITING_RESULTS, only_from=(RoundStatus.NOT_RUN.value,)
        ):
            await record_round_lineup_on(db, round_id, row.division_id)
        server = await config.get_server_config_on(db)
        manager_role = None if server is None else server.manager_role_id
        fmt = row.format
        is_sprint = fmt is RoundFormat.SPRINT
        sessions = ", ".join(
            results_formatter.format_session_label(each, is_sprint=is_sprint)
            for each in get_sessions_for_format(fmt)
        )
        opening = (
            f"✅ Results submission open for **Round {row.round_number}** "
            f"({row.division_name}) - {fmt.label}. Sessions: {sessions}.{_MENTION}\n\n"
            "Submit results one driver per line (comma-separated), or type `CANCELLED` to skip a "
            "session."
        )
        first = await expected_session_on(db, round_id)
        create: dict[str, Any] = {
            **submission_channel_request(server, row),
            "round_number": row.round_number,
            "division_id": row.division_id,
            "division_name": row.division_name,
            "opening": opening,
            "manager_role_id": manager_role,
            "first_session": None if first is None else first.value,
        }
        return StepResult(result={"results": True}, then=(PlannedStep(CREATE_CHANNEL, create),))

    async def record_channel(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        """Replace the round's row (a prior closed submission or an orphan of a restart would hit
        the UNIQUE constraint) with the channel just made, in the save that marks the job done."""
        round_id = int(ctx.payload["round_id"])
        await submission_store.open_submission(
            db, round_id, int(result.result["channel_id"]), now()
        )

    shared_create = create_channel_step(record_channel)

    async def create(ctx: StepContext) -> StepResult:
        """Create the channel, and plan its opening and first prompt, which know where they go.

        The division's results channel must be set and on the server, as the results are posted
        there once they are in: else the queue stops here, naming the command that sets it. It is
        read as the job runs, so a Retry after it is set goes through.
        """
        payload = ctx.step_payload
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise GuildUnavailable("the league's server is not in the cache")
        async with get_connection(ctx.db_path) as db:
            configured = await (
                await db.execute(
                    "SELECT results_channel_id FROM division_results_config WHERE division_id = ?",
                    (int(payload["division_id"]),),
                )
            ).fetchone()
        results_channel = None if configured is None else configured["results_channel_id"]
        if results_channel is None or guild.get_channel(int(results_channel)) is None:
            raise StepFailedOnDiscord(
                f"**{payload['division_name']}** has no results channel on the server, so round "
                f"{payload['round_number']}'s results submission cannot open: set one with "
                "`/results channel results`, then press Retry"
            )
        made = await shared_create.run(ctx)
        channel_id = made.result["channel_id"]
        # The league managers enter the results, so they are the ones pinged, where their role is
        # on the server; the division's role cannot see this channel (#136).
        role_id = payload.get("manager_role_id")
        pinged = [int(role_id)] if role_id and guild.get_role(int(role_id)) is not None else []
        planned = [
            PlannedStep(
                POST_OPENING,
                {
                    "channel_id": channel_id,
                    "text": payload["opening"].replace(
                        _MENTION, f" <@&{pinged[0]}>" if pinged else ""
                    ),
                    "mention_role_ids": pinged,
                },
            )
        ]
        if payload.get("first_session") is not None:
            planned.append(
                PlannedStep(
                    POST_PROMPT,
                    {
                        "channel_id": channel_id,
                        "round_id": int(ctx.payload["round_id"]),
                        "session_type": payload["first_session"],
                    },
                )
            )
        return dataclasses.replace(made, then=tuple(planned))

    async def would_never_have_results(ctx: StepContext) -> str:
        payload = ctx.step_payload
        return (
            f"round {payload['round_number']} in **{payload['division_name']}** "
            "would never have its results submitted"
        )

    async def describe_create(ctx: StepContext) -> str:
        payload = ctx.step_payload
        return (
            f"creating the results submission channel of round {payload['round_number']} in "
            f"**{payload['division_name']}**"
        )

    async def would_never_open(ctx: StepContext) -> str:
        called = await season_service.round_called(ctx.db_path, int(ctx.payload["round_id"]))
        return f"{called} would never open for results, and its season could never be completed"

    async def describe_start(_ctx: StepContext) -> str:
        return "starting the round"

    def opened(_ctx: OutcomeContext) -> str:
        return ""

    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(START_ROUND),),
        steps={
            START_ROUND: Step(
                START_ROUND, StepKind.SAVE, start_round, still_due=not_cancelled,
                describe=describe_start, undiscardable=would_never_open,
            ),
            CREATE_CHANNEL: dataclasses.replace(
                shared_create, run=create, still_due=not_cancelled, describe=describe_create,
                undiscardable=would_never_have_results,
            ),
            POST_OPENING: dataclasses.replace(
                post_step(POST_OPENING, describing="posting the results submission's opening"),
                still_due=opening_due,
            ),
            POST_PROMPT: dataclasses.replace(post_prompt_step(), still_due=opening_due),
        },
        check=check,
        key=lambda payload: f"{KIND}:{payload['round_id']}",
        doing=lambda _payload: "opening a round's results submission",
        outcome=opened,
    )


async def ask_submission_open(
    queue: ChangeQueue, db_path: str, round_id: int, *, at_its_start: bool = False,
) -> None:
    """Ask the queue, as the bot, to open *round_id*'s results submission.

    With *at_its_start*, the ask is the round's start's, on time or caught up, and the change's
    check judges when it comes up to run that the round is still due: its start has passed by the
    queue's clock and it is still to be run. Without it, the ask is test mode's advance's, which
    opens a round before its start and is judged on the round alone.

    The round's number is read here, on a connection of its own, to name the change.
    """
    async with get_connection(db_path) as db:
        row = await season_service.round_facts_on(db, round_id)
    number = "a round" if row is None else f"round {row.round_number}"
    payload: dict[str, Any] = {"round_id": round_id}
    if at_its_start:
        payload["at_its_start"] = True
    await queue.ask(
        KIND, payload, what=f"opening {number}'s results submission", origin=ChangeOrigin.BOT,
    )


async def _profiles_entered_on(db: aiosqlite.Connection, round_id: int) -> list[int]:
    """The driver profiles recorded in *round_id*'s ACTIVE sessions, read on *db*."""
    cursor = await db.execute(_PROFILES_IN_ROUND_SQL, (round_id, round_id))
    return [int(row["profile_id"]) for row in await cursor.fetchall()]


def submission_lineup_change(*, now: Callable[[], datetime]) -> ChangeType:
    """The `results.submission.lineup` change type, for the builder to register.

    The payload is ``{"round_id": int}``. *now* is the queue's clock, by which the check, and a
    Retry, judge that the round's new start has come. A session's save adds ``session_type`` and
    ``judged_teams``, pairs of (account, team instance), for the restore of those drivers.
    """

    async def owed(db_path: str, payload: dict[str, Any]) -> bool:
        round_id = int(payload["round_id"])
        async with get_connection(db_path) as db:
            if "judged_teams" in payload:
                return await season_service.round_facts_on(db, round_id) is not None
            return (
                await results_enabled_on(db)
                and await lineup_owed_on(db, round_id, now())
                and await expected_session_on(db, round_id) is not None
            )

    async def check(ctx: CheckContext) -> Verdict:
        if not await owed(ctx.db_path, ctx.payload):
            return Verdict.not_due("the round is owed no new lineup")
        return Verdict.go()

    async def still_owed(ctx: StepContext) -> bool:
        return await owed(ctx.db_path, ctx.payload)

    async def record(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        round_id = int(ctx.payload["round_id"])
        if "judged_teams" in ctx.payload:
            await restore_to_lineup_on(db, round_id, ctx.payload["judged_teams"])
            return StepResult()
        row = await season_service.round_facts_on(db, round_id)
        if row is None:
            raise LookupError(f"round {round_id} is not there to take a lineup of")
        await record_round_lineup_on(
            db, round_id, row.division_id, keeping=await _profiles_entered_on(db, round_id)
        )
        return StepResult()

    def named(payload: dict[str, Any]) -> str:
        if "judged_teams" in payload:
            return "keeping a session's drivers in a postponed round's lineup"
        return "saving a postponed round's lineup"

    async def describe_record(ctx: StepContext) -> str:
        return named(ctx.payload)

    def key(payload: dict[str, Any]) -> str:
        of_round = f"{LINEUP_KIND}:{payload['round_id']}"
        if "judged_teams" in payload:
            return f"{of_round}:{payload['session_type']}"
        return of_round

    async def would_be_judged_wrongly(ctx: StepContext) -> str:
        called = await season_service.round_called(ctx.db_path, int(ctx.payload["round_id"]))
        return f"{called} would be judged by the wrong seats"

    def recorded(_ctx: OutcomeContext) -> str:
        return ""

    return ChangeType(
        kind=LINEUP_KIND,
        opening=(PlannedStep(RECORD_LINEUP),),
        steps={
            RECORD_LINEUP: Step(
                RECORD_LINEUP, StepKind.SAVE, record, still_due=still_owed,
                describe=describe_record, undiscardable=would_be_judged_wrongly,
            ),
        },
        check=check,
        key=key,
        doing=named,
        outcome=recorded,
    )


async def ask_submission_lineup(queue: ChangeQueue, db_path: str, round_id: int) -> None:
    """Ask the queue, as the bot, to record *round_id*'s lineup again at its new start. The
    round's number is read here to name the change."""
    async with get_connection(db_path) as db:
        row = await season_service.round_facts_on(db, round_id)
    number = "a round" if row is None else f"round {row.round_number}"
    await queue.ask(
        LINEUP_KIND, {"round_id": round_id}, what=f"saving {number}'s lineup",
        origin=ChangeOrigin.BOT,
    )


def advance_step(queue: ChangeQueue, db_path: str) -> AdvanceStep:
    """The step `/test-mode advance` runs for a round's results: it asks *queue*, as the bot, to
    open the round's submission, early.

    **It refuses while a submission channel stands open**, so that the maintainer finishes the
    round in front of them before stepping past it. Advance offers this step only while no results
    stand for the round, so an open channel means the round awaits its results, and the refusal
    asks for them. The refusal names a review only where the round's status says one is under way,
    which happens only where a paste lands between advance choosing the step and running it: the
    penalty review for a round awaiting report verdicts, the appeals review for one awaiting appeal
    verdicts, whose report verdicts are settled already. The round's results job is already down by
    then (`run_advance_step`): a refusal means the submission is open, so the job has run.

    **A round called off keeps this step** (#757), for its cancellation notes: advance asks them
    (`ask_cancelled_notice`) in the opening's place, and the reply says the notes are on the queue.

    **With results off the step is the round's start** (#717): advance offers it for a round not yet
    run, and the queue closes the round as final, no channel being made; the replies name the
    round's start, and say the round closes as final.

    **Where the queue drops the opening as not due, it replies so and records nothing** (core
    specification, "Test mode"), as a check-in step does: the round was cancelled or deleted, or its
    submission opened, between advance choosing the step and the queue checking it, which waits out
    a held queue first, so the check above can be stale by then.
    """

    async def step(entry: PhaseEntry, lent: LentReply) -> AdvanceOutcome:
        # *lent* is for a step that draws a picture; opening a submission draws none.
        division, number = entry["division_name"], entry["round_number"]
        async with get_connection(db_path) as db:
            facts = await season_service.round_facts_on(db, entry["round_id"])
            results_on = await results_enabled_on(db)
        if facts is not None and facts.status is RoundStatus.CANCELLED and not facts.not_held:
            # A round called off keeps this step for its notes, asked in the opening's place.
            try:
                noted = await ask_cancelled_notice(queue, db_path, entry["round_id"])
            except Exception as exc:  # noqa: BLE001 — named by the command, which reports it
                raise AdvanceStepFailed("the round start") from exc
            if noted is None:
                return AdvanceOutcome.not_due(
                    f"📢 The **cancellation notes** for **{division}** — **Round {number}** were "
                    f"not due."
                )
            return AdvanceOutcome.asked(
                f"📢 The **cancellation notes** for **{division}** — **Round {number}** are on "
                f"the change queue: they go to the results and standings channels as soon as the "
                f"queue reaches them.",
                f"  phase: cancellation notes\n  division: {division}\n  round: {number}",
            )
        if await is_submission_open(db_path, entry["round_id"]):
            status = await round_result_status(db_path, entry["round_id"])
            review = {
                "AWAITING_REPORT_VERDICTS": "penalty review",
                "AWAITING_APPEAL_VERDICTS": "appeals review",
            }.get(status or "")
            if review is not None:
                return AdvanceOutcome.refused(
                    f"⏸️ **{division}** — **Round {number}** is awaiting {review} approval. "
                    f"Please complete the {review} in the submission channel before advancing."
                )
            return AdvanceOutcome.refused(
                f"⏸️ Result submission for **{division}** — **Round {number}** is already in "
                f"progress. Please submit results in the submission channel before advancing."
            )
        try:
            change = await queue.ask(
                KIND, {"round_id": entry["round_id"]},
                what=f"opening round {number}'s results submission in {division}",
                origin=ChangeOrigin.BOT,
            )
        except Exception as exc:  # noqa: BLE001 — named by the command, which reports it
            raise AdvanceStepFailed("the round start") from exc
        if not results_on:
            # No channel is made and no submission opens: the start closes the round as final.
            if change is None:
                return AdvanceOutcome.not_due(
                    f"⏩ The start of **{division}** — **Round {number}** was not due."
                )
            return AdvanceOutcome.asked(
                f"⏩ The start of **{division}** — **Round {number}** "
                f"(**{entry['track_name']}**) is on the change queue: with results off, the round "
                f"closes as final as soon as the queue reaches it.",
                f"  phase: round start (on the change queue)\n  division: {division}\n"
                f"  round: Round {number}",
            )
        if change is None:
            return AdvanceOutcome.not_due(
                f"⏩ The result submission of **{division}** — **Round {number}** was not due."
            )
        return AdvanceOutcome.asked(
            f"⏩ The result submission of **{division}** — **Round {number}** "
            f"(**{entry['track_name']}**) is on the change queue: its submission channel "
            f"appears as soon as the queue reaches it.",
            f"  phase: result submission (on the change queue)\n  division: {division}\n"
            f"  round: {number}",
        )

    return step


async def clear_submission_on(db: aiosqlite.Connection, round_id: int) -> None:
    """Clear *round_id*'s first submission on *db*, committing nothing: its sessions, its
    submission row, which ends the old conversation, and its pickers. The drivers of those sessions
    are first marked to keep their place in the round's lineup, should the round be moved ahead and
    its lineup taken again. The restart's clearing and the replacement of a deleted channel both
    call it, inside their save."""
    await keep_in_lineup_on(db, round_id, await _profiles_entered_on(db, round_id))
    await session_result_store.delete_rounds(db, [round_id])
    await submission_store.forget(db, round_id)


def submission_restart_change() -> ChangeType:
    """The `results.submission.restart` change type, for the builder to register.

    The payload is ``{"round_id": int, "channel_id": int}``, the channel the restart found the
    round's submission open in. It is due while the round's submission row stands open in that
    channel and in no review; a round cancelled, one whose row is gone and one whose submission
    has since been opened in another channel are dropped. A discarded deletion leaves the channel
    standing with no row naming it, so the log channel is told, once, to delete it by hand.
    """

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT closed, in_penalty_review FROM round_submission_channels "
                    "WHERE round_id = ? AND channel_id = ?",
                    (int(ctx.payload["round_id"]), int(ctx.payload["channel_id"])),
                )
            ).fetchone()
        if row is None or row["closed"] or row["in_penalty_review"]:
            return Verdict.not_due("the round has no submission left open")
        return Verdict.go()

    async def clear(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        round_id = int(ctx.payload["round_id"])
        row = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?", (round_id,),
            )
        ).fetchone()
        facts = await season_service.round_facts_on(db, round_id)
        if row is None or facts is None:
            return StepResult(result={"cleared": False})
        await clear_submission_on(db, round_id)
        line = (
            "System | Bot restarted mid-result-submission | Notice\n"
            f"  round: R{facts.round_number}\n"
            "  Sessions submitted before restart have been cleared. "
            "Submission wizard re-opened — please re-submit all sessions."
        )
        return StepResult(
            result={"cleared": True},
            lines=(line,),
            then=(
                PlannedStep(
                    DELETE_CHANNEL,
                    {
                        "round_id": round_id,
                        "channel_id": int(row["channel_id"]),
                        "reason": "Orphaned submission channel cleanup on restart",
                        "what": "cut-short submission channel",
                        "round_number": facts.round_number,
                    },
                ),
            ),
            follow_ons=(
                FollowOn(
                    KIND, {"round_id": round_id},
                    f"Opening round {facts.round_number}'s results submission afresh",
                ),
            ),
        )

    async def describe_clear(_ctx: StepContext) -> str:
        return "clearing the results submission a restart cut short"

    async def would_take_no_results(ctx: StepContext) -> str:
        called = await season_service.round_called(ctx.db_path, int(ctx.payload["round_id"]))
        return f"{called} would take no results until the bot next restarts"

    def cleared(_ctx: OutcomeContext) -> str:
        return ""

    def left_standing(ctx: OutcomeContext) -> tuple[str, ...]:
        """One line for the channel a league admin discarded the deletion of: no row names it any
        more, so the log channel is the only record of it."""
        lines: list[str] = []
        for view in ctx.steps:
            if view.name == DELETE_CHANNEL and "discarded" in (view.result or {}):
                lines.append(
                    f"⚠️ The {view.payload['what']} <#{view.payload['channel_id']}> of round "
                    f"{view.payload['round_number']} was not deleted, and no record of it is "
                    "kept: delete it by hand."
                )
        return tuple(lines)

    return ChangeType(
        kind=RESTART_KIND,
        opening=(PlannedStep(CLEAR),),
        steps={
            CLEAR: Step(
                CLEAR, StepKind.SAVE, clear, describe=describe_clear,
                undiscardable=would_take_no_results,
            ),
            DELETE_CHANNEL: posting_steps()[DELETE_CHANNEL],
        },
        check=check,
        key=lambda payload: f"{RESTART_KIND}:{payload['round_id']}",
        doing=lambda _payload: "clearing a results submission a restart cut short",
        outcome=cleared,
        finished_lines=left_standing,
    )


async def ask_submission_restart(
    queue: ChangeQueue, db_path: str, round_id: int, channel_id: int,
) -> None:
    """Ask the queue, as the bot, to clear *round_id*'s submission a restart cut short, found open
    in *channel_id*, and open it afresh. The round's number is read here to name the change."""
    async with get_connection(db_path) as db:
        row = await season_service.round_facts_on(db, round_id)
    number = "a round" if row is None else f"round {row.round_number}"
    await queue.ask(
        RESTART_KIND, {"round_id": round_id, "channel_id": channel_id},
        what=f"clearing {number}'s results submission a restart cut short",
        origin=ChangeOrigin.BOT,
    )


async def _round_has_submission(ctx: CheckContext) -> Verdict:
    """Whether the round still has a submission row, whichever channel it names: a channel deleted
    by hand is replaced while the round's ending waits, and the ending is due all the same."""
    async with get_connection(ctx.db_path) as db:
        row = await (
            await db.execute(
                "SELECT 1 FROM round_submission_channels WHERE round_id = ?",
                (int(ctx.payload["round_id"]),),
            )
        ).fetchone()
    return Verdict.go() if row is not None else Verdict.not_due("the round's submission is gone")


async def _submission_standing(ctx: CheckContext) -> Verdict:
    async with get_connection(ctx.db_path) as db:
        row = await (
            await db.execute(
                "SELECT 1 FROM round_submission_channels WHERE round_id = ? AND channel_id = ?",
                (int(ctx.payload["round_id"]), int(ctx.payload["channel_id"])),
            )
        ).fetchone()
    return Verdict.go() if row is not None else Verdict.not_due("the round's submission is gone")


def submission_all_cancelled_change(
    *, seasons: "SeasonService", drawing: "ImageDrawing", attendance: "AttendanceAfterReview",
    cancellation_notices: AwaitedHook, cancellation_steps: dict[str, Step],
    now: Callable[[], datetime],
    driver_names_read: AwaitedHook | None = None,
) -> ChangeType:
    """The `results.submission.all_cancelled` change type, for the builder to register, on the
    league lane.

    The payload is the last turn's: ``round_id``, ``channel_id``, ``round_number`` and
    ``sessions``, each ``{"session_id", "session_type"}`` of the round's cancelled sessions in
    running order. A resubmission's adds ``resubmission`` and ``old_tables``, each the channel an
    earlier results table was recorded as posted in (None where none was) and its message id,
    for the tables of the sessions the resubmission does not enter. *seasons* posts the calendar, drawn
    through *drawing*, the image module's own answer to core's drawing protocol (#283),
    *attendance* is attendance's share of a round's review, asked inside the save, on its
    connection, to plan the reading of the round's check-in, *cancellation_notices* is the hook
    each module's own notice is planned through, which core's writer calls inside the same save,
    *cancellation_steps* holds every step definition the modules hand back to core's `cancellation_steps` hook (the
    same the three cancellations register: the modules' own notices among them, attendance's
    check-in reading, and review posting's and attendance's take-down of the call) so this
    change carries the jobs *attendance* and *cancellation_notices* plan, and *now* is the
    queue's clock, read when the round's ending is audited.

    Its first job, ``end_round`` (a save, **never to be discarded**: without it the round would
    never finish and its season could never be completed), ends the round CANCELLED through core's
    ``end_round_not_held_on``: the status and its audit, the division's refresh, the season's
    move on and the notices' planning, in one save. A resubmission leaves the standings its first
    submission posted, so that save withdraws them too: their rows are deleted and the later rounds' worked out again without
    the round, on the names the ``names`` job resolved first. It then plans, in this order, the
    reading of the check-in, one posting job for each session (the line, in the results channel,
    saved as the session's results message; a division with no results channel has none to post),
    the deletion of the withdrawn standings' posts and of the old tables (one job for each channel
    and each kind of message), the later rounds'
    standings posted again, the notices, and the round's calendar again, struck through, where one
    stands; its follow-ons are the season's wind-down and what the division's waiting rounds are now
    owed. Where the save finds a session not cancelled after all, or the round past
    the point it can end from, it writes and plans nothing. ``ask_close`` asks the closing of the
    channel of the round's lane in its own save either way. A discarded line leaves the others and
    the closing to go on.

    The change is due while the round has a submission row, and ``ask_close`` closes the channel
    that row names: a channel deleted by hand while the change waited has been replaced.
    """

    async def end_round(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        statuses = [
            each["status"]
            for each in await (
                await db.execute(
                    "SELECT status FROM session_results WHERE round_id = ?", (round_id,)
                )
            ).fetchall()
        ]
        if (
            not statuses
            or any(status != "CANCELLED" for status in statuses)
            or await expected_session_on(db, round_id) is not None
        ):
            return StepResult(result={"ended": False})
        ended = await season_service.end_round_not_held_on(
            db, round_id, actor_id=ctx.actor_id or 0, actor_name=ctx.actor_name or "System",
            now=now(), cancellation_notices=cancellation_notices,
        )
        if ended is None:
            return StepResult(result={"ended": False})
        previous = ended.previous
        target = ended.target
        configured = await (await db.execute(
            "SELECT results_channel_id FROM division_results_config WHERE division_id = ?",
            (int(target["division_id"]),),
        )).fetchone()
        # A resubmission leaves the standings its first submission posted: they are withdrawn
        # with the round, and the later rounds' worked out again without it.
        held, standings_posts = await withdraw_round_standings_on(db, round_id)
        if held:
            await cascade_recompute_from_round_on(
                db, int(target["division_id"]), round_id, display_names(ctx)
            )
        posts = tuple(
            PlannedStep(POST_SESSION_RESULTS, {
                "session_id": int(session["session_id"]), "round_id": round_id,
                "label": "Provisional Results", "round_number": payload["round_number"],
                "session": f"{str(session['session_type']).replace('_', ' ').title()} results",
                "remedy": "/results rounds sync",
            })
            for session in payload["sessions"]
        )
        results_channel = None if configured is None else configured["results_channel_id"]
        deletions = (
            *review_posting._deletes_by_channel(
                ((int(channel), message_id, "standings post")
                 for channel, message_id in standings_posts if channel),
                what="standings posts", several="standings posts",
            ),
            *review_posting._deletes_by_channel(
                ((int(channel), message_id, "results table")
                 for channel, message_id in (
                     (standing_posts.posted_in(recorded, results_channel), message_id)
                     for recorded, message_id in payload.get("old_tables") or []
                 ) if channel),
                what="results tables", several="results tables",
            ),
        )
        reposts = (
            await review_posting.plan_posts(db, round_id, label="", later_rounds=True)
            if held else []
        )
        # A round's standings the later rounds' repost posts already are not posted a second time
        # by the cancellation's own repost of the latest standings.
        reposted = {int(step.payload["round_id"]) for step in reposts}
        by_notices = [
            step
            for planned in ended.notices
            for step in (*planned.steps, *planned.after_with_division)
            if not (step.name == REDRAW_STANDINGS and int(step.payload["round_id"]) in reposted)
        ]
        check_in_read = await attendance.check_in_read_on(db, target)
        return StepResult(
            result={"ended": True, "previous": previous, **target},
            lines=tuple(line for planned in ended.notices for line in planned.lines),
            then=(
                *check_in_read,
                *posts,
                *deletions,
                *reposts,
                *by_notices,
                PlannedStep(POST_CALENDAR, {**target, "round_ids": [round_id], "only_if_posted": True}),
            ),
            follow_ons=(
                FollowOn(WIND_DOWN, {}, f"Winding the season down after {ctx.what}"),
                # The round has ended, so a later one waiting for it may open its review (#1043).
                *await review_wait.wait_follow_ons_on(db, int(target["division_id"])),
            ),
        )

    async def describe_end_round(_ctx: StepContext) -> str:
        return "ending the round cancelled, every session being entered as not held"

    async def would_never_finish(ctx: StepContext) -> str:
        round_id = int(ctx.payload["round_id"])
        called = await season_service.round_called(ctx.db_path, round_id)
        async with get_connection(ctx.db_path) as db:
            row = await season_service.round_facts_on(db, round_id)
        season = "its season" if row is None else f"season {row.season_number}"
        return f"{called} would never finish, and {season} could not be completed"

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        names = (PlannedStep(NAMES),) if payload.get("resubmission") else ()
        return (*names, PlannedStep(END_ROUND), PlannedStep(ASK_CLOSE))

    async def ask_close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        row = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?", (round_id,),
            )
        ).fetchone()
        channel_id = payload["channel_id"] if row is None else row["channel_id"]
        asked = {"round_id": round_id, "channel_id": int(channel_id)}
        return StepResult(
            result={"asked": True},
            follow_ons=(FollowOn(
                CLOSE_KIND, asked,
                f"closing round {payload['round_number']}'s submission channel",
            ),),
        )

    async def describe_ask_close(_ctx: StepContext) -> str:
        return "asking for the submission channel to be closed"

    steps: dict[str, Step] = {
        END_ROUND: Step(
            END_ROUND, StepKind.SAVE, end_round, describe=describe_end_round,
            undiscardable=would_never_finish,
        ),
        NAMES: posting_steps(driver_names_read=driver_names_read)[NAMES],
        POST_SESSION_RESULTS: posting_steps(drawing, driver_names_read)[POST_SESSION_RESULTS],
        POST_STANDINGS: posting_steps(drawing, driver_names_read)[POST_STANDINGS],
        DELETE_MESSAGE: posting_steps()[DELETE_MESSAGE],
        **calendar_steps(seasons, drawing),
        **cancellation_steps,
        ASK_CLOSE: Step(ASK_CLOSE, StepKind.SAVE, ask_close, describe=describe_ask_close),
    }

    def check_in_record_line(ctx: OutcomeContext) -> str:
        """The round's check-in, read by the job attendance planned, from its own
        result (`{"record": text}`), never by its name."""
        return "".join(
            str(view.result["record"])
            for view in ctx.steps
            if view.result is not None and "record" in view.result
        )

    def check_in_not_written_lines(ctx: OutcomeContext) -> list[str]:
        """What a league admin's discard of the check-in's reading leaves undone, in the job's
        own words (`kept_line`), never naming it."""
        return [text for view in ctx.steps if (text := kept_line(steps, view)) is not None]

    def ended_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        """The one line recording the ending, with what a league admin discarded beneath it; none
        where the ending found nothing to end."""
        ended = next(
            (view.result or {} for view in ctx.steps if view.name == END_ROUND), {}
        )
        if not ended.get("ended"):
            return ()
        # An old standings message a league admin discarded the deletion of is named once, by core
        # (`not_notified`), from the `deletion_target` its job carries, and not again by results'.
        unnamed_by_core = dataclasses.replace(ctx, steps=tuple(
            view for view in ctx.steps if "deletion_target" not in view.payload
        ))
        line = (
            f"{ctx.named} | Round cancelled | Success\n"
            f"  division: {ended['division_name']}\n"
            f"  round: {ended['round_number']}\n"
            "  reason: every session was entered as not held"
            + check_in_record_line(ctx)
            + failure_log_lines(not_notified(ctx))
            + "".join(f"\n  {text}" for text in check_in_not_written_lines(ctx))
            + "".join(f"\n  {text}" for text in review_posting.not_done(unnamed_by_core))
        )
        return (line,)

    return ChangeType(
        kind=ALL_CANCELLED_KIND,
        opening=(),
        plan=plan,
        steps=steps,
        check=_round_has_submission,
        key=lambda payload: f"{ALL_CANCELLED_KIND}:{payload['round_id']}",
        doing=lambda payload: f"posting round {payload['round_number']}'s cancelled sessions",
        outcome=lambda _ctx: "",
        turn_channel=lambda payload: int(payload["channel_id"]),
        finished_lines=ended_lines,
    )


def submission_close_change() -> ChangeType:
    """The `results.submission.close_channel` change type, for the builder to register, on the
    round's own lane (``channel:<submission channel>``).

    The payload is ``round_id`` and ``channel_id``. It says "⏭️" in the channel and deletes it;
    the deletion's record closes the round's row, so a channel that could not be deleted keeps it
    for the retry. The line is not due where the channel is gone from the server, and the deletion
    then completes at once. The conversation stands while the row names the channel. A restart that
    finds a round ended cancelled with its channel still open asks it with ``restart``: the line was
    said when the round ended, so it only deletes the channel, which a channel already gone
    completes.
    """

    def lane(payload: dict[str, Any]) -> str:
        return f"channel:{int(payload['channel_id'])}"

    async def conversation_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
        row = await (
            await db.execute(
                "SELECT 1 FROM round_submission_channels WHERE round_id = ? AND channel_id = ?",
                (int(payload["round_id"]), int(payload["channel_id"])),
            )
        ).fetchone()
        return row is not None

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        channel_id = int(payload["channel_id"])
        delete = PlannedStep(DELETE_CHANNEL, {
            "channel_id": channel_id, "round_id": int(payload["round_id"]),
            "what": "submission channel", "reason": "Results submission complete",
        })
        if payload.get("restart"):
            return (delete,)
        return (
            PlannedStep(POST, {
                "channel_id": channel_id,
                "text": "⏭️ All sessions for this round were cancelled — no penalty review required.",
            }),
            delete,
        )

    async def record_closed(
        db: aiosqlite.Connection, ctx: StepContext, _result: StepResult
    ) -> None:
        await submission_store.close(db, int(ctx.step_payload["round_id"]))

    return ChangeType(
        kind=CLOSE_KIND,
        opening=(),
        plan=plan,
        steps={
            POST: dataclasses.replace(
                post_step(describing="posting the closing line in the submission channel"),
                still_due=_channel_not_gone,
            ),
            DELETE_CHANNEL: dataclasses.replace(
                posting_steps()[DELETE_CHANNEL], record=record_closed
            ),
        },
        check=_submission_standing,
        key=lambda payload: f"{CLOSE_KIND}:{payload['round_id']}",
        doing=lambda _payload: "closing a round's submission channel",
        outcome=lambda _ctx: "",
        lane=lane,
        conversation_open=conversation_open,
        writes=("round_submission_channels", "config_choices"),
    )
