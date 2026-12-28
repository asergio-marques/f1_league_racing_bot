"""A round amended, as the check-in answers it, and the steps test mode's advance asks.

An amendment moves a round and so what its check-in owes, and attendance takes part in it through
these of core's events, subscribed in wiring:

- `amendment_judged` is attendance's part of the judgement (`check_in_amendment_rules`): the
  deadline refusal, the refusals of a move past the last notice or after it is posted, the
  warning of a call due, and whether the check-in is reopened, kept for the save;
- `round_amended_on` reopens the round's check-in in the amendment's save where the amendment
  reopened it, handing back whether a call stood when the save was made and whether the check-in
  was reopened, kept with the save for the arming to read;
- `amendment_posts`, when the round is armed again (`round_armed`), answers a `RoundArming`: the
  posts the round now owes of attendance's, in order (the standing call taken down and posted
  again, or a call posted where none stands, and the deadline run where it passed) and the
  check-in's timers as `RoundLead` records (`check_in_leads`), armed only while attendance is on;
- `amendment_clean_ups` hands core the clean-ups due;
- `check_in_failure` words a step of its own an outcome names as left undone
  (`amendment_step_failure`).

`amendment_steps` is what an amendment asks of the check-in: the steps of the call, the deadline
and the clean-up it plans, with the take-down of the call it replaces. `give_up_text_for` words
the line giving up a call for a round whose deadline has passed.

`advance_steps` is the step `/test-mode advance` runs for each of attendance's kinds of round job,
each asking the queue as the bot, early, with `advanced` in its payload so that no clock judges it.

The jobs themselves are the call's (`check_in_call`), the last notice's (`check_in_last_notice`),
the deadline's (`check_in_deadline`) and the clean-up's (`check_in_clean_up`); what they share is in
`check_in_changes`.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.attendance.models.switch import SWITCH_KEY
from leaguebot.attendance.models.attendance import (
    CHECK_IN_CALL,
    CHECK_IN_CLEAN_UP,
    CHECK_IN_DEADLINE,
    CHECK_IN_LAST_NOTICE,
    AttendanceWindows,
)
from leaguebot.attendance.services.check_in import rsvp_service
from leaguebot.attendance.services.check_in.attendance_config_service import (
    WINDOWS_KEPT,
    AttendanceService,
    windows_if_on,
    windows_kept,
)
from leaguebot.attendance.services.check_in.check_in_call import (
    call_what,
    check_in_steps,
    close_check_in_on,
    given_up_text,
)
from leaguebot.attendance.services.check_in.check_in_changes import (
    ANNOUNCE,
    CLEAN_UP_CHECK_IN,
    CLOSE_WITHOUT_CALL,
    DELETE_MESSAGE,
    DISTRIBUTE,
    LOCK_CALL,
    MARK_CLEARED,
    PLAN_CLEAN_UP,
    POST_CALL,
    TAKE_DOWN_CALL,
    CheckInViewFactory,
    call_row,
    standing_call_row,
)
from leaguebot.attendance.services.check_in.check_in_amendment_rules import judge_check_in
from leaguebot.attendance.services.check_in.check_in_clean_up import (
    check_in_clean_up_steps,
    clean_up_what,
    take_down_steps,
)
from leaguebot.attendance.services.check_in.check_in_deadline import (
    SEATS_AT_DEADLINE,
    check_in_deadline_steps,
    deadline_what,
    ran_reserves,
    seats_at_deadline_of,
    seats_at_deadline_on,
)
from leaguebot.attendance.services.check_in.check_in_last_notice import last_notice_what
from leaguebot.attendance.services.settings.module_switch_settings import attendance_enabled_on
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.services.posting import standing_posts
from leaguebot.core.models.amendment import AmendmentPart, RoundArming
from leaguebot.framework.models.change import ChangeOrigin, PlannedStep, StepKind, StepResult
from leaguebot.attendance.services.check_in.check_in_leads import check_in_leads, check_in_moments
from leaguebot.core.models.round import ROUND_CANCELLABLE, Round, RoundStatus
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.change_types import Step, StepContext, StepView
from leaguebot.core.services.rounds.round_moments import clean_up_moment
from leaguebot.core.services.rounds.round_steps import judge_kept, named_now
from leaguebot.core.services.seasons import season_service
from leaguebot.core.services.test_mode.test_mode_service import (
    AdvanceOutcome,
    AdvanceStep,
    AdvanceStepFailed,
    PhaseEntry,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.image.services.render.image_drawing import ImageDrawing

log = logging.getLogger(__name__)


def part_judged(
    attendance: AttendanceWindows | None,
    *,
    moment: datetime,
    now: datetime,
    called: bool,
    notified: bool,
    moved: bool,
) -> AmendmentPart:
    """Attendance's part of judging an amendment that leaves a round at *moment*, at *now*, by the
    lead times *attendance* (none where the module is off), the round's call standing as *called*,
    its last notice posted as *notified* and the round moved as *moved*: the check-in's refusals
    and its warning of a call due (`judge_check_in`), and whether the check-in is reopened, which
    it keeps for the save (`round_amended_on`), with the lead times themselves, as
    ``attendance_windows``, for the jobs that follow (`windows_kept`). Pure."""
    part = judge_check_in(
        moment=moment, now=now, windows=attendance, called=called, notified=notified, moved=moved
    ).part
    if attendance is None:
        return part
    return dataclasses.replace(
        part, kept={**part.kept, WINDOWS_KEPT: dataclasses.asdict(attendance)}
    )


async def amendment_judged(
    db: aiosqlite.Connection | None,
    rnd: Round,
    changes: Mapping[str, Any],
    *,
    moment: datetime,
    now: datetime,
    db_path: str | None = None,
    windows: AttendanceWindows | None = None,
    **_context: Any,
) -> AmendmentPart:
    """Attendance's part of judging an amendment of *rnd* that leaves it at *moment*, at *now*, by
    the lead times the league has, which core hands it none of, and by what has been posted of the
    round's check-in. In a save the lead times and what is posted are read on *db*, the connection
    of the save that judges it again. Asked outside one, what is posted is read on a connection
    opened on *db_path*, and the lead times are *windows*, which `wiring` reads through the
    module's own reader (none where the module is off). The amendment moves the round where
    *moment* is not the round's own (`part_judged`). Subscribed to core's `amendment_judged`."""
    if db is None:
        if db_path is None:
            raise ValueError("no connection, or no database path, to judge on")
        async with get_connection(db_path) as own:
            called, notified = await check_in_posted_on(own, rnd.id)
        attendance = windows
    else:
        called, notified = await check_in_posted_on(db, rnd.id)
        attendance = await windows_if_on(db)
    return part_judged(
        attendance, moment=moment, now=now, called=called, notified=notified,
        moved=moment != rnd.scheduled_at,
    )


async def round_amended_on(
    db: aiosqlite.Connection, round_id: int, *, reopened: bool, **_context: Any
) -> dict[str, Any]:
    """Attendance's part of the amendment's save: reopen the round's check-in on *db* where the
    amendment *reopened* it, committing nothing. Subscribed to core's `round_amended`.

    Hands back what the amendment's arming reads of it, kept with the save: whether a call stood
    when the save was made, read before the check-in was reopened, and whether it was reopened.
    """
    cursor = await db.execute(
        "SELECT 1 FROM rsvp_embed_messages WHERE round_id = ?", (round_id,)
    )
    called = await cursor.fetchone() is not None
    if reopened:
        await rsvp_service.reopen_check_in_on(db, round_id)
    return {"called": called, "reopened": reopened}


async def check_in_posted_on(db: aiosqlite.Connection, round_id: int) -> tuple[bool, bool]:
    """Whether the round's check-in call stands and whether its last notice has been posted, read
    on *db*, in that order: a round with no call has no last notice either."""
    cursor = await db.execute(
        "SELECT last_notice_msg_ids FROM rsvp_embed_messages WHERE round_id = ?", (round_id,)
    )
    row = await cursor.fetchone()
    return (row is not None, row is not None and row["last_notice_msg_ids"] is not None)


def _call_fell_due(
    rnd: Round, attendance: AttendanceWindows | None, now: Callable[[], datetime]
) -> bool:
    """Whether the round's check-in call has fallen due at *now*: its moment has passed."""
    if attendance is None:
        return False
    moments = check_in_moments(rnd.scheduled_at, attendance)
    return moments["rsvp_notice"] <= now()


def _deadline_passed(
    rnd: Round, attendance: AttendanceWindows, now: Callable[[], datetime]
) -> bool:
    """Whether the round's check-in deadline has passed at *now*."""
    moments = check_in_moments(rnd.scheduled_at, attendance)
    return moments["rsvp_deadline"] <= now()


async def amendment_posts(
    db: aiosqlite.Connection,
    round_id: int,
    *,
    rnd: Round,
    kept: Mapping[str, Any],
    now: Callable[[], datetime],
    **_context: Any,
) -> RoundArming:
    """What attendance owes the round armed again, reading the round's call on *db*: the posts, in
    order (the check-in call taken down and posted again, or posted where none stands, and the
    deadline run where it passed), and the check-in's timers at the lead times *attendance*, armed
    only while attendance is on, the lead times being those the judgement kept
    (`windows_kept`), read afresh where it kept none. Subscribed to core's `round_armed`.

    A call that stood at the save (*kept*, `round_amended_on`) is taken down and its post planned
    with it, the post judging when it runs whether the call is due then: the take-down can stop on
    Discord and be retried after the new call's moment, which the timer armed meanwhile has found
    taken by the old call. Otherwise the call is planned only where none stands and the check-in
    is not over and it has fallen due as the round is armed, saved or not; one still to come is
    the timer's. A standing call left in place whose deadline has passed with no distribution
    recorded has its deadline run, as the start-up recovery runs it, on the seats read in the
    amendment's own save (`seats_at_deadline_on`).
    """
    attendance = windows_kept(kept) or await windows_if_on(db)
    found = await _amendment_standing(db, round_id)
    taking_down = bool(kept.get("reopened") and kept.get("called"))
    call_left = bool(found["called"]) and not taking_down
    planned: list[PlannedStep] = []
    if taking_down:
        planned += [
            PlannedStep(TAKE_DOWN_CALL, {
                "division_id": rnd.division_id,
                "division_name": found["division_name"],
                "season_id": found["season_id"],
                "round_id": round_id,
                "round_number": rnd.round_number,
            }),
            PlannedStep(POST_CALL, {"repost": True}),
        ]
    elif (not found["called"] and not found["checkin_cleared"]
          and _call_fell_due(rnd, attendance, now)):
        planned.append(PlannedStep(POST_CALL, {"repost": False}))
    if (attendance is not None and call_left and found["undistributed"]
            and _deadline_passed(rnd, attendance, now)):
        planned.append(PlannedStep(DISTRIBUTE, {
            SEATS_AT_DEADLINE: await seats_at_deadline_on(db, rnd.division_id),
        }))
    armed = attendance is not None and await attendance_enabled_on(db)
    return RoundArming(
        steps=tuple(planned),
        jobs=check_in_leads(attendance) if armed and attendance is not None else None,
    )


async def amendment_clean_ups(
    db: aiosqlite.Connection,
    round_id: int,
    *,
    rnd: Round,
    kept: Mapping[str, Any],
    now: Callable[[], datetime],
    **_context: Any,
) -> tuple[PlannedStep, ...]:
    """The clean-up of the round's check-in a day after the round, planned where that day has
    come and a call stands that the amendment did not take down. Read on *db*. Subscribed to
    core's `round_clean_ups_due`."""
    if clean_up_moment(rnd.scheduled_at) > now():
        return ()
    found = await _amendment_standing(db, round_id)
    if found["called"] and not (kept.get("reopened") and kept.get("called")):
        return (PlannedStep(CLEAN_UP_CHECK_IN),)
    return ()


async def _amendment_standing(db: aiosqlite.Connection, round_id: int) -> dict[str, Any]:
    """What an amendment's arming reads of a round's check-in: whether a call stands, whether
    one stands that no deadline has run (no distribution recorded), whether the check-in is over
    (``checkin_cleared``), and the division's name and season."""
    row = await call_row(db, round_id)
    if row is None:
        raise LookupError(f"round {round_id} is no longer there")
    cursor = await db.execute(
        "SELECT EXISTS (SELECT 1 FROM rsvp_embed_messages WHERE round_id = ?) AS called, "
        "EXISTS (SELECT 1 FROM rsvp_embed_messages WHERE round_id = ? "
        "AND deadline_run_at IS NULL AND distribution_msg_ids IS NULL) AS undistributed",
        (round_id, round_id),
    )
    found = await cursor.fetchone()
    return {
        "checkin_cleared": row["checkin_cleared"],
        "division_name": row["division_name"],
        "season_id": row["season_id"],
        "called": bool(found["called"]) if found else False,
        "undistributed": bool(found["undistributed"]) if found else False,
    }


async def give_up_text_for(db_path: str, round_id: int) -> str | None:
    """The line giving up *round_id*'s call, or None where there is nothing to give up: no call
    is owed a round that is gone, whose results are in or whose check-in is over, and a call
    standing is the round's live one."""
    async with get_connection(db_path) as db:
        row = await call_row(db, round_id)
        standing = await standing_call_row(db, round_id)
    if row is None or standing is not None:
        return None
    if row["checkin_cleared"] or row["round_status"] not in ROUND_CANCELLABLE:
        log.info("check-in call give-up: round %d's results are in or its check-in is over — "
                 "nothing given up", round_id)
        return None
    return given_up_text(row)


def amendment_steps(
    service: AttendanceService,
    router: OutputRouter,
    *,
    now: Callable[[], datetime],
    view_of: CheckInViewFactory,
    drawing: ImageDrawing,
    seasons: season_service.SeasonService,
    modules: ModuleService,
    deletes: Callable[[int, int], Awaitable[bool]],
) -> dict[str, Step]:
    """The jobs attendance defines for an amendment, by name: taking the round's call down
    (`take_down_steps`, named for the number the round bears now), posting it again, the three of
    a check-in deadline (placing the reserves, taking the buttons off the call, announcing),
    closing a check-in that has no call, and the four of taking a check-in down (its plan under
    the amendment's name `CLEAN_UP_CHECK_IN`, each deletion, the mark that it is over). *service* is
    attendance's, *router* writes the log channel's lines, *now* the queue's clock, *seasons* reads the round, *modules* says whether
    attendance is on, *deletes* is `check_in_deletes` and *view_of* builds the buttons of a call
    posted again, *drawing* the image module's, which the call posted
    again asks for its picture. Subscribed to core's `amendment_steps`.
    """
    taken_down = take_down_steps(seasons=seasons, modules=modules, deletes=deletes)
    call = check_in_steps(
        service, router, now=now, view_of=view_of, drawing=drawing, seasons=seasons,
        modules=modules,
    )
    deadline = check_in_deadline_steps(service, now=now)
    clean_up = check_in_clean_up_steps()

    def named(text: str) -> Callable[[StepContext], Awaitable[str]]:
        return named_now(seasons, text)

    def view(ctx: StepContext, name: str) -> Any:
        return next((each for each in reversed(ctx.steps) if each.name == name), None)

    def reposting(ctx: StepContext) -> bool:
        """Whether the call is posted again in place of one the amendment took down (its step
        payload, ``{"repost": True}``), rather than posted for the first time."""
        return bool(ctx.step_payload.get("repost"))

    def replacing(ctx: StepContext) -> bool:
        """Whether the call to post again replaces one still standing: the old call, whose
        take-down a league admin discarded. Otherwise any call standing when the post runs was
        posted after the take-down, or after the arming, by its timer, a restart or
        `/attendance post-check-in`, and is the round's live call."""
        taking_down = view(ctx, TAKE_DOWN_CALL)
        return reposting(ctx) and taking_down is not None and "discarded" in (
            taking_down.result or {}
        )

    async def describe_distribute(ctx: StepContext) -> str:
        """The deadline's first job, named for the round as it stands now: placing its reserves,
        or closing its check-in in a league that ran without them."""
        doing = "placing the reserves" if ran_reserves(ctx) else "closing the check-in"
        return await named(doing + " of round {number} in **{division}**")(ctx)

    async def window(ctx: StepContext) -> AttendanceWindows | None:
        """The lead times the amendment's judging kept, which the call is judged against, read
        afresh where it kept none; none where attendance is off."""
        kept = windows_kept(judge_kept(ctx.steps))
        if kept is not None:
            return kept
        async with get_connection(ctx.db_path) as db:
            return await windows_if_on(db)

    async def call_state(db_path: str, round_id: int) -> tuple[bool, bool]:
        """Whether a call stands for the round, and whether its check-in is over
        (``checkin_cleared``), read when the job runs."""
        async with get_connection(db_path) as db:
            row = await call_row(db, round_id)
            standing = await standing_call_row(db, round_id)
        if row is None:
            return False, False
        return standing is not None, bool(row["checkin_cleared"])

    async def call_still_due(ctx: StepContext) -> bool:
        """The call is posted only while attendance is on and the call has fallen due as the
        round stands when this job runs, and, as the start-up recovery of a missed call judges it
        (`_recover_missed_check_in_calls`), only where no call stands and the round's check-in
        is not over, both read then (owner, 2026-10-09). A call posted between the arming and
        this job, by its timer, a restart or `/attendance post-check-in`, is the round's live
        call, and posting again would call the division twice. The one exception is the old call
        a discarded take-down left standing, which a repost replaces (`replacing`), unless the
        check-in is over by then, as a clean-up a day after the round leaves it. A call still to
        come is posted by its timer, armed with the round; one whose deadline has passed is given
        up (`post_call`)."""
        if not await modules.is_enabled(SWITCH_KEY):
            return False
        rnd = await seasons.get_round(int(ctx.payload["round_id"]))
        if rnd is None or not _call_fell_due(rnd, await window(ctx), now):
            return False
        standing, cleared = await call_state(ctx.db_path, rnd.id)
        if cleared:
            return False
        return replacing(ctx) or not standing

    async def post_call(ctx: StepContext) -> StepResult:
        """Post the call, carrying every answer already given. Discord refusing it stops the queue
        (owner, 2026-10-10, decision 3), attendance raising with what is left for the round, which
        the stop notice says (owner, 2026-10-11) and a Discard reads in the amendment's outcome.

        The call is posted by the check-in call's own job, which posts nothing it cannot record:
        the job's record writes the call in the save that marks the job done. A call posted again
        in place of one the amendment took down (`reposting`) carries the answers of the drivers
        still of the division, and where a discarded take-down left the old call standing
        (`replacing`) the new call's record replaces the old one's. The old call's messages are
        not deleted again: the discarded take-down names those left, for deletion by hand.

        Where the round's check-in deadline has passed by the time it runs, as after a stop,
        nothing is posted: the round's check-in is closed and the log channel told in the job's
        record, as the start-up recovery gives up a missed call (owner, 2026-10-09). A call is
        given up only where none stands and the check-in is not over: one standing is the round's
        live call, or the old one a discarded take-down left, and a check-in over is settled, and
        either is left as it is. Given up, any answers left to a call the amendment took down,
        and the placements made on them, are cleared in the same save, so that the log channel's
        line that the round counts nothing against anyone holds true (owner, 2026-10-09: "Clear
        the answers, keep the line true"). The call is posted under test mode too, unlike the
        start-up recovery, which leaves a test season's calls to `/test-mode advance` (owner,
        2026-10-09: "Post it anyway")."""
        rnd = await seasons.get_round(int(ctx.payload["round_id"]))
        if rnd is None:
            raise LookupError(f"round {ctx.payload['round_id']} is no longer there")
        attendance = await window(ctx)
        if attendance is not None and _deadline_passed(rnd, attendance, now):
            standing, cleared = await call_state(ctx.db_path, rnd.id)
            if standing or cleared:
                return StepResult(result={"left": True})
            text = await give_up_text_for(ctx.db_path, rnd.id)
            if text is None:
                # Its results came in, or its check-in closed, as the give-up reads it.
                return StepResult(result={"left": True})
            return StepResult(result={"given_up": True}, lines=(text,))
        carried = dataclasses.replace(
            ctx, step_payload={**ctx.step_payload, "replacing": replacing(ctx)}
        )
        return await call[POST_CALL].run(carried)

    async def record_call(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        """The call's record, or the give-up's close, in the save that marks the job done; a call
        left as it stood is recorded as nothing."""
        if (result.result or {}).get("given_up"):
            await close_check_in_on(db, int(ctx.payload["round_id"]))
            return
        if not (result.result or {}).get("new"):
            return  # left as it stood: nothing posted, nothing to record
        record = call[POST_CALL].record
        if record is not None:
            await record(db, ctx, result)

    return {
        TAKE_DOWN_CALL: dataclasses.replace(
            taken_down[TAKE_DOWN_CALL],
            describe=named("taking down the check-in call of round {number} in **{division}**"),
        ),
        POST_CALL: Step(
            POST_CALL, StepKind.ACT, post_call, still_due=call_still_due, record=record_call,
            describe=named("posting the check-in call of round {number} in **{division}** again"),
        ),
        # The jobs of a deadline, named for the round the amendment stands for.
        DISTRIBUTE: dataclasses.replace(deadline[DISTRIBUTE], describe=describe_distribute),
        CLOSE_WITHOUT_CALL: dataclasses.replace(
            deadline[CLOSE_WITHOUT_CALL],
            describe=named(
                "closing the check-in of round {number} in **{division}**, which has no call"
            ),
        ),
        LOCK_CALL: deadline[LOCK_CALL],
        ANNOUNCE: dataclasses.replace(
            deadline[ANNOUNCE],
            describe=named("posting the reserve announcement of round {number} in **{division}**"),
        ),
        # The jobs of a clean-up: its plan under the amendment's name for it, the deletions and
        # the mark that the check-in is over.
        CLEAN_UP_CHECK_IN: dataclasses.replace(
            clean_up[PLAN_CLEAN_UP], name=CLEAN_UP_CHECK_IN,
            describe=named(
                "finding what is left of the check-in of round {number} in **{division}**"
            ),
        ),
        DELETE_MESSAGE: clean_up[DELETE_MESSAGE],
        MARK_CLEARED: clean_up[MARK_CLEARED],
    }


_CALL_VANISHED = (
    "check-in call",
    "it could not be posted again and none can be seen; post it by hand with "
    "`/attendance post-check-in` once the cause is cleared (or the check-in channel is set), and "
    "see the log channel",
)
_EARLIER_CALL_KEPT = (
    "check-in call",
    "it could not be posted again, so the earlier call was kept and its answers count; see the "
    "log channel",
)


def check_in_failure(
    view: StepView, steps: Sequence[StepView]
) -> tuple[str, str] | tuple[()] | None:
    """What a league admin's discard of one of attendance's jobs leaves, as a core outcome names
    it: the thing and what to do, `()` for a job of attendance's that leaves nothing of its own to
    name, or None for a job that is not attendance's. Subscribed to core's
    `amendment_step_failure`, which hands the discarded job and every job of the change (*steps*).

    A take-down of the call and the posting of it again are named together, once: a call that
    could not be posted again and none can be seen, or whose earlier call was kept, is named by the
    take-down where that was discarded too, and the posting names it alone otherwise.
    """
    def last(name: str) -> StepView | None:
        return next((each for each in reversed(steps) if each.name == name), None)

    def gone(each: StepView | None) -> bool:
        return each is not None and "discarded" in (each.result or {})

    result = view.result or {}
    if view.name == TAKE_DOWN_CALL:
        posting = last(POST_CALL)
        posted = (posting.result if posting is not None else None) or {}
        if posted.get("vanished"):
            return _CALL_VANISHED
        if posted.get("earlier_left"):
            return _EARLIER_CALL_KEPT
        links = [str(one) for one in result.get("links", [])]
        left = links or [str(one) for one in result.get("undeleted", [])]
        return (
            "check-in call",
            f"{len(left)} message{'' if len(left) == 1 else 's'} could not be deleted and must "
            f"be removed by hand ({'' if links else 'ids '}{', '.join(left)})",
        )
    if view.name == POST_CALL:
        if (result.get("vanished") or result.get("earlier_left")) and gone(last(TAKE_DOWN_CALL)):
            return ()
        if result.get("vanished"):
            return _CALL_VANISHED
        if result.get("earlier_left"):
            return _EARLIER_CALL_KEPT
        return (
            "check-in call",
            "the call could not be posted again, and a league admin discarded it; post it with "
            "`/attendance post-check-in`",
        )
    if view.name == DISTRIBUTE:
        return (
            "check-in deadline",
            "the reserves were not distributed, and a league admin discarded it; it is run when "
            "the bot next starts, while the call stands",
        )
    if view.name == LOCK_CALL:
        return (
            "check-in call",
            "the buttons could not be taken off the call at its deadline, and a league admin "
            "discarded it; the placements stand, and the call can be taken down by hand",
        )
    if view.name == ANNOUNCE:
        return (
            "reserve announcement",
            "the reserves' announcement could not be posted, and a league admin discarded it; the "
            "placements stand",
        )
    if view.name == CLEAN_UP_CHECK_IN:
        return (
            "check-in call",
            "the check-in was not taken down a day after the round, and a league admin discarded "
            "it; it is taken down when the bot next starts",
        )
    if view.name == DELETE_MESSAGE:
        # Named by the links its refused deletion kept, for an admin to open; by its channel
        # where it kept none.
        where, them = standing_posts.left_behind(view)
        return (
            "check-in call",
            f"the {view.payload.get('what', 'message')} could not be deleted a day after the "
            f"round, and a league admin discarded it; delete {them} by hand ({where})",
        )
    return None


def advance_steps(queue: ChangeQueue, db_path: str) -> dict[str, AdvanceStep]:
    """The step `/test-mode advance` runs for each of attendance's kinds of round job: the check-in
    call, last notice, deadline and clean-up, each asking *queue* as the bot, early.

    **Each is asked as advance's** (`advanced`): judged by no clock, so that under test mode the
    step that ends the check-in is the one advance fires, a past-dated round's call being posted
    however late it is. The payload carries the entry's division and round numbers and no
    division id, as the timers' does not carry the flag, but for the deadline's, which carries
    its division with the seats it is asked on (as the timers' does); the call's also says it
    replaces nothing and is not late. The job is named as its timer names it, by the one function
    that words it (`call_what` and its like), so that the log channel never holds two names for one
    job. A fault is named as the command words the step ("the RSVP notice").
    """

    def step_for(
        kind: str, *, step: str, what: Callable[[dict[str, Any]], str], emoji: str, name: str,
        job: str, taken_down: str | None,
    ) -> AdvanceStep:
        async def run(entry: PhaseEntry) -> AdvanceOutcome:
            division, number = entry["division_name"], entry["round_number"]
            payload: dict[str, Any] = {
                "round_id": entry["round_id"], "division_name": division,
                "round_number": number, "advanced": True,
            }
            called_off = False
            if kind == CHECK_IN_DEADLINE:
                # Read as the timer's ask reads them, so that an advanced deadline goes by the
                # seats it was asked on like any other.
                async with get_connection(db_path) as db:
                    facts = await season_service.round_facts_on(db, entry["round_id"])
                if facts is not None:
                    payload |= {
                        "division_id": facts.division_id,
                        SEATS_AT_DEADLINE: await seats_at_deadline_of(db_path, facts.division_id),
                    }
            if kind == CHECK_IN_CALL:
                payload |= {"replaces": None, "late": False}
                async with get_connection(db_path) as db:
                    facts = await season_service.round_facts_on(db, entry["round_id"])
                called_off = (
                    facts is not None and facts.status is RoundStatus.CANCELLED
                    and not facts.not_held
                )
            try:
                change = await queue.ask(
                    kind, payload, what=what(payload), origin=ChangeOrigin.BOT,
                )
            except Exception as exc:  # noqa: BLE001 — named by the command, which reports it
                raise AdvanceStepFailed(step) from exc
            if change is None:
                if called_off:
                    # The step of a round called off is its cancellation notice, not the call.
                    return AdvanceOutcome.not_due(
                        f"📢 The **cancellation notice** for **{division}** — "
                        f"**Round {number}** was not due."
                    )
                return AdvanceOutcome.not_due(
                    f"{emoji} The **{name}** for **{division}** — **Round {number}** was not due."
                )
            if called_off:
                # A round called off is told its cancellation in the call's place (#757).
                reply = (
                    f"📢 The **cancellation notice** for **{division}** — **Round {number}** is "
                    f"on the change queue: it goes to the check-in channel as soon as the queue "
                    f"reaches it."
                )
            elif taken_down is not None:
                reply = (
                    f"{emoji} The **{name}** for **{division}** — **Round {number}** is on the "
                    f"change queue: it {taken_down} as soon as the queue reaches it."
                )
            else:
                reply = (
                    f"{emoji} The **{name}** for **{division}** — **Round {number}** "
                    f"(**{entry['track_name']}**) is on the change queue: it goes to the RSVP "
                    f"channel as soon as the queue reaches it."
                )
            if called_off:
                # Logged as weather's and results' notices of a round called off are.
                log = (
                    f"  phase: cancellation notice\n  division: {division}\n"
                    f"  round: {number}"
                )
            else:
                log = f"  phase: {job}\n  division: {division}\n  round: {number}"
            return AdvanceOutcome.asked(reply, log)

        return run

    return {
        "rsvp_notice": step_for(
            CHECK_IN_CALL, step="the RSVP notice", what=call_what, emoji="📨",
            name="RSVP notice", job="rsvp_notice", taken_down=None,
        ),
        "rsvp_last_notice": step_for(
            CHECK_IN_LAST_NOTICE, step="the RSVP last-notice", what=last_notice_what,
            emoji="⏰", name="RSVP last-notice", job="rsvp_last_notice", taken_down=None,
        ),
        "rsvp_deadline": step_for(
            CHECK_IN_DEADLINE, step="the RSVP deadline", what=deadline_what, emoji="🏁",
            name="RSVP deadline", job="rsvp_deadline", taken_down=None,
        ),
        "rsvp_cleanup": step_for(
            CHECK_IN_CLEAN_UP, step="the check-in cleanup",
            what=clean_up_what, emoji="🧹",
            name="check-in cleanup", job="rsvp_cleanup",
            taken_down="takes down the check-in call, last notice and reserve announcement",
        ),
    }
