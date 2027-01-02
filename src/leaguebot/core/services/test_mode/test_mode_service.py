"""test_mode_service — Test mode state management and phase queue.

Provides async functions consumed by TestModeCog, among them:
  - NOT_IN_TEST_MODE:             what a test-mode command tells a member outside test mode
  - switch_test_mode_off_on:      switch test mode off on a save's connection, the fake drivers
                                  kept
  - count_live_real_drivers:      how many real drivers stand in the way of enabling test mode
  - get_next_pending_phase, get_passed_over_steps: the next step to advance and the steps advance
                                  passes over, each module handing back its own through the
                                  bot's `pending_steps_read` hook, which core orders
  - AdvanceSteps, advance_next_step: the step `/test-mode advance` runs for each kind of a
                                  round's job, signed up by its module on the object the builder
                                  makes, and the one call that picks it, takes its job down and
                                  runs it
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, TypedDict

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.core.stores import league_store
from leaguebot.core.services.rounds.active_rounds import ActiveRound, read_active_rounds
from leaguebot.framework.utils.hooks import AwaitedHook

if TYPE_CHECKING:
    from leaguebot.core.services.rounds.round_jobs import RoundJobs
    from leaguebot.framework.services.queue.change_queue import LentReply

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Return-type hints
# ---------------------------------------------------------------------------

class PhaseEntry(TypedDict):
    round_id: int
    round_number: int
    division_id: int
    #: 0 = mystery notice — from the job store as well, where it is armed as Phase 1's kind and
    #: weather's step reads the round's format, 1|2|3 = weather phases of a round of any other
    #: format, 4 = result submission, 5|6|7 = the check-in call, its last notice and its
    #: deadline, 8|9 = the forecast and the check-in cleanups a day after the round.
    phase_number: int
    #: The kind of round job the step is armed under (`RoundJobs.sign_up_kinds`): Phase 1's for the
    #: mystery notice (0) as for Phase 1, the key of the step its module signed up
    #: (`AdvanceSteps.register_step`).
    kind: str
    track_name: str
    division_name: str
    #: The APScheduler job the entry came from; None wherever it was found from database
    #: state instead — result submission always, and any phase the job store has lost.
    job_id: str | None


@dataclass(frozen=True)
class PendingStep:
    """A step a module hands back as pending or passed over: its round, its phase number (see
    `PhaseEntry`) and the kind of round job it is armed under, which names the step the module
    signed up for it (`AdvanceSteps.register_step`).

    *owed_when_called_off* marks the notice a round called off still owes where its module keeps no
    timer for it; one that keeps a timer is known by its kind (`RoundJobs.kept_kinds`)."""

    round_id: int
    phase_number: int
    kind: str
    owed_when_called_off: bool = False


@dataclass(frozen=True)
class ModuleSteps:
    """What one module hands back of the rounds it was handed: its *pending* steps, and those
    advance *passed_over* because the change queue would drop them as not due."""

    pending: list[PendingStep]
    passed_over: list[PendingStep] = field(default_factory=list)


#: A step's place among those of its round, by phase number: the notice or Phase 1 (0, 1), the
#: check-in call (5), Phase 2, the last notice (6), Phase 3, the deadline (7) and result
#: submission (4), then the clean-ups (8, 9), which fall a day after the round. A round has the
#: notice or Phase 1, never both. It is the order the modules' steps fall in at their default
#: lead times, which core keeps because no module knows another's.
STEP_ORDER = {0: 0, 1: 0, 5: 1, 2: 2, 6: 3, 3: 4, 7: 5, 4: 6, 8: 7, 9: 8}

#: The clean-ups: offered once nothing else is pending anywhere, and the only steps a round that
#: has ended still has.
CLEAN_UP_PHASES = frozenset({8, 9})


# ---------------------------------------------------------------------------
# The step advance runs for each kind of round job
# ---------------------------------------------------------------------------

class AdvanceStatus(Enum):
    ASKED = "asked"
    NOT_DUE = "not due"
    REFUSED = "refused"


@dataclass(frozen=True)
class AdvanceOutcome:
    """What became of the step `/test-mode advance` ran, as its module words it.

    *reply* goes to the maintainer. *log* is the lines of the success line in the log channel
    below its first, which the command writes. The command makes no reply or line of its own from
    anything here, so a module's step owns every word of its kind's advance.
    """

    status: AdvanceStatus
    reply: str
    log: str = ""

    @classmethod
    def asked(cls, reply: str, log: str) -> AdvanceOutcome:
        """The step is on the change queue: *reply* to the maintainer, *log* under the success
        line."""
        return cls(AdvanceStatus.ASKED, reply, log)

    @classmethod
    def not_due(cls, reply: str) -> AdvanceOutcome:
        """The change queue dropped the step as not due: *reply* alone, nothing logged."""
        return cls(AdvanceStatus.NOT_DUE, reply)

    @classmethod
    def refused(cls, reply: str) -> AdvanceOutcome:
        """The step is refused: *reply* as a refusal, recorded in the log channel."""
        return cls(AdvanceStatus.REFUSED, reply)


class AdvanceStepFailed(Exception):
    """A step failed, its fault the exception's `__cause__`. *step* names it as the failure report
    words it ("Phase 2", "the RSVP deadline"), and *track* the weather phase's track."""

    def __init__(self, step: str, *, track: str | None = None) -> None:
        super().__init__(step)
        self.step = step
        self.track = track


#: A kind's step, handed the entry it was picked for and the command's reply, to lend to a change
#: it asks that draws a picture, which adds the picture's notices to it (`ChangeQueue.ask`'s
#: *lent*). It raises `AdvanceStepFailed` for a fault, from the fault, to be named.
AdvanceStep = Callable[[PhaseEntry, "LentReply"], Awaitable[AdvanceOutcome]]

class AdvanceSteps:
    """Each round job kind's `/test-mode advance` step, one for each kind.

    The builder makes one, hands it to every module's sign-up and keeps it on the bot
    (`LeagueBot.advance_steps`), as it signs a kind's handler up with the scheduler
    (`register_timer`) and a module's switch reader with the module service (`register_switch`): a
    keyed hook is an object of its own, never a registry the module keeps for the process
    [ARC-MOD-009].
    """

    def __init__(self) -> None:
        self._steps: dict[str, AdvanceStep] = {}

    def register_step(self, kind: str, step: AdvanceStep) -> None:
        """Sign up *step* as what `/test-mode advance` runs for a job of *kind*: the builder's,
        once for each kind, before the bot connects."""
        self._steps[kind] = step

    def step_for(self, kind: str) -> AdvanceStep:
        """The step signed up for *kind*. Raises `LookupError` naming it where none is: a fault in
        the bot's assembly."""
        step = self._steps.get(kind)
        if step is None:
            raise LookupError(f"no /test-mode advance step is signed up for {kind}")
        return step


async def run_advance_step(
    round_jobs: RoundJobs, entry: PhaseEntry, *, advance_steps: AdvanceSteps, lent: LentReply
) -> AdvanceOutcome:
    """Run the step *advance_steps* holds for the *entry*'s kind and return what became of it.

    The round's job of that kind is taken down first, by round and kind, whether the entry came
    from the job store or was found from database state: left queued, it would fire the step
    again at its own moment. It goes before the step runs, so that a step that raises leaves no
    job to ask it a second time. A kind with no step signed up raises `AdvanceStepFailed`
    naming the kind, as a step that fails does, and takes no job down.
    """
    kind = entry["kind"]
    try:
        step = advance_steps.step_for(kind)
    except LookupError as exc:
        raise AdvanceStepFailed(kind) from exc
    round_jobs.cancel_round(entry["round_id"], only=frozenset({kind}))
    return await step(entry, lent)


@dataclass(frozen=True)
class AdvanceRun:
    """What `advance_next_step` did at one moment.

    *entry* is the step picked, None where nothing is left to advance, and *passed_over* the
    weather steps of raced rounds passed over on the way. *outcome* is what became of the step,
    and *failure* the exception of a step that failed, in place of an outcome: one of the two is
    set where an entry was picked.
    """

    entry: PhaseEntry | None
    passed_over: list[PhaseEntry] = field(default_factory=list)
    outcome: AdvanceOutcome | None = None
    failure: AdvanceStepFailed | None = None


async def advance_next_step(
    db_path: str,
    round_jobs: RoundJobs,
    *,
    now: datetime,
    announce: Callable[[PhaseEntry, list[PhaseEntry]], Awaitable[None]],
    pending_steps_read: AwaitedHook,
    advance_steps: AdvanceSteps,
    lent: LentReply,
) -> AdvanceRun:
    """Pick the next step and the steps passed over at the one moment *now*, announce them, take
    the step's job down and run its kind's step (`run_advance_step`) from *advance_steps*, the
    steps read through *pending_steps_read*. *lent* is the command's reply, handed to the step.

    One moment judges both, so that a race time falling between two readings cannot leave a step
    both offered and named, or neither. *announce* is awaited with the entry and the steps passed
    over once a step is picked, before the step runs, so that the command can name them first;
    where nothing is left to advance it is not awaited and the steps passed over are returned
    with no entry. A step that fails is returned as *failure*, not raised; any other fault
    propagates.
    """
    entry = await get_next_pending_phase(
        db_path, round_jobs, now=now, pending_steps_read=pending_steps_read
    )
    passed_over = await get_passed_over_steps(
        db_path, now=now, pending_steps_read=pending_steps_read
    )
    if entry is None:
        return AdvanceRun(None, passed_over)
    await announce(entry, passed_over)
    try:
        outcome = await run_advance_step(
            round_jobs, entry, advance_steps=advance_steps, lent=lent
        )
    except AdvanceStepFailed as exc:
        return AdvanceRun(entry, passed_over, failure=exc)
    return AdvanceRun(entry, passed_over, outcome=outcome)


# ---------------------------------------------------------------------------
# Toggle
# ---------------------------------------------------------------------------

#: What a test-mode command tells a member outside test mode, and a server with no configuration.
NOT_IN_TEST_MODE = "⛔ This command is only available when test mode is enabled."


async def test_mode_on(db: aiosqlite.Connection) -> bool:
    """Whether the server is in test mode, read on the connection handed."""
    cursor = await db.execute("SELECT test_mode_active FROM server_configs")
    row = await cursor.fetchone()
    return row is not None and bool(row["test_mode_active"])


async def switch_test_mode_off_on(db: aiosqlite.Connection) -> None:
    """Switch test mode off on *db*, committing nothing, and touch nothing else.

    `/test-mode toggle` does it in its save, with the flag's audit entry. A season's end does it
    inside the save that records its end, just before the season itself is written, so the flag
    and the season's archive land together or not at all.

    The fake drivers are kept, with their history, and **no filter is added to hide them**: a kept
    driver is hidden by construction, and a reader that gains a filter of its own is a second
    place to forget. At a season's end the driver pass has left each Not Signed Up, holding no seat
    in the live season (a finished season's seat is that season's record alone), which the readers
    of a season and of a state pass by. The toggle runs no driver pass but is allowed in
    Configuration alone, where no fake driver can hold a seat or a state beyond Not Signed Up
    (`PLACEMENT_STAGES` is Placements and Ongoing, placements only). A reader keyed by a Discord
    account never reaches one, no member holding its id. The commands that do name one are
    test-mode commands (the roster's, the test-mode `/signup` and `/driver` and `/attendance test
    rsvp`), each refused while test mode is off, and any driver autocomplete among them offering
    none, so turning it on again finds the drivers usable as before (pinned by
    `test_a_fake_driver_kept_by_a_completed_season_is_listed_and_started_with_test_mode_on_again`).
    The member `/driver reject`, `unassign`, `release` and `sack` take a typed mention in
    `account`, which could name a kept fake driver: they refuse one by a check of their own
    (`driver_reference.real_driver_named`, pinned by
    `test_a_command_that_settles_a_driver_refuses_what_names_none`).
    The forecasts posted under test mode are not flushed here: that is a job of its own, before the
    save at a season's end and after it at the toggle, and the saved backup's deletion one after
    it. A server not in test mode is left as it is.
    """
    await league_store.turn_test_mode_off(db)


async def count_live_real_drivers(db_path: str) -> int:
    """Return how many *live* real drivers this server holds.

    A live real driver is a driver_profiles row with is_test_driver = 0 whose state is
    anything but NOT_SIGNED_UP: someone mid-signup, unassigned or assigned. A row
    sitting at NOT_SIGNED_UP is a retained former driver — the profile of someone who has
    left, kept only for their history — and is not in the league, so it does not count.

    Test mode and a real league may not share a server while test mode is on: a mixed roster
    corrupts the standings, the attendance sheets and the lineup graphics alike, and the signup and
    placement paths refuse real drivers outright. This count is what /test-mode toggle refuses on.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM driver_profiles "
            "WHERE is_test_driver = 0 AND current_state != 'NOT_SIGNED_UP'",
        )
        row = await cursor.fetchone()

    return int(row["n"]) if row is not None else 0


# ---------------------------------------------------------------------------
# Phase advancement queue
# ---------------------------------------------------------------------------

#: The statuses of a round that has ended, or whose appeals are being judged.
_ENDED_STATUSES = frozenset({"FINAL", "AWAITING_APPEAL_VERDICTS", "CANCELLED"})


async def _active_rounds(db_path: str) -> list[ActiveRound]:
    """The rounds of the active season as core reads them, by race time and then division: those
    of a cancelled division are left out. A cancelled round is read: one that ended so because
    every session was entered as not held still has its clean-ups, and one called off still has
    the notices its kept timers owe (`get_next_pending_phase`)."""
    return await read_active_rounds(db_path, "1 = 1", "r.scheduled_at ASC, d.id ASC")


def _entry(rnd: ActiveRound, step: PendingStep, job_id: str | None = None) -> PhaseEntry:
    """*step* of *rnd* as an entry, with the job it was found from, if any."""
    is_mystery = rnd.format.upper() == "MYSTERY"
    return PhaseEntry(
        round_id=rnd.round_id,
        round_number=rnd.round_number,
        division_id=rnd.division_id,
        phase_number=step.phase_number,
        kind=step.kind,
        track_name=rnd.track_name or ("Mystery" if is_mystery else "Unknown"),
        division_name=rnd.division_name,
        job_id=job_id,
    )


async def get_next_pending_phase(
    db_path: str,
    round_jobs: RoundJobs,
    *,
    now: datetime,
    pending_steps_read: AwaitedHook,
) -> PhaseEntry | None:
    """Return the next step to advance, from what each module hands back as pending.

    Core reads the active season's rounds and asks each module, through *pending_steps_read*,
    which of its steps of them are still pending as *now* stands; it knows no module's tables.
    A module that is off hands nothing back. A round that has ended (FINAL, its appeals being
    judged, or cancelled because every session was entered as not held) keeps only its clean-ups.
    **A round called off** (cancelled, and not ended as not held) keeps, beside them, the steps of
    the kinds of job it keeps armed (`RoundJobs.kept_kinds`) and those a module marks as owed
    (`PendingStep.owed_when_called_off`): each module hands one back only while its notice is still
    owed, and advance offers it in its turn. Core names no kind: it asks *round_jobs* which are
    kept. Nothing is returned where there is no active season, or nothing
    is pending.

    The scheduler orders what it holds by fire time, and a job is matched to the step its module
    hands back by round and kind: the step is offered with the job's id, and a job its module
    hands back no step for is stale and passed over, but only after every earlier round (and for a
    clean-up, which falls a day after its round, its own) is checked for a step the job store
    cannot see: one its job misfired or was evicted, or never armed for a past-dated round, or
    one that never has a job, such as result submission. An earlier round whose first step still
    has its job queued waits for that job, which fires later: taken from database state ahead of
    it, a division racing first would run its whole chain before the next division's call. Once
    the job store has nothing, the rounds are walked in order for the first step of each, and the
    clean-ups come last: with nothing else pending anywhere, whatever is still standing is what
    remains to take down.

    A step's place within its round is `STEP_ORDER`.
    """
    rounds = await _active_rounds(db_path)
    if not rounds:
        return None
    answers: list[ModuleSteps] = await pending_steps_read.call(db_path, rounds, now=now)
    steps: dict[int, list[PendingStep]] = {rnd.round_id: [] for rnd in rounds}
    for answer in answers:
        for step in answer.pending:
            if step.round_id in steps:
                steps[step.round_id].append(step)

    def offered(rnd: ActiveRound, step: PendingStep) -> bool:
        """Whether advance still offers *step* of *rnd*: any step of a round not ended, the
        clean-ups of one that has, and the notices still owed of one called off."""
        if rnd.status not in _ENDED_STATUSES or step.phase_number in CLEAN_UP_PHASES:
            return True
        called_off = rnd.status == "CANCELLED" and not rnd.not_held
        return called_off and (step.kind in round_jobs.kept_kinds or step.owed_when_called_off)

    for rnd in rounds:
        steps[rnd.round_id] = sorted(
            (step for step in steps[rnd.round_id] if offered(rnd, step)),
            key=lambda step: STEP_ORDER[step.phase_number],
        )

    def first(rnd: ActiveRound, *, clean_up: bool) -> PhaseEntry | None:
        """*rnd*'s first step of its kind of step, or None."""
        step = next(
            (
                s for s in steps[rnd.round_id]
                if (s.phase_number in CLEAN_UP_PHASES) == clean_up
            ),
            None,
        )
        return None if step is None else _entry(rnd, step)

    jobs = round_jobs.get_pending_advance_jobs({rnd.round_id for rnd in rounds})
    held = {(job["round_id"], job["kind"]) for job in jobs}
    for job in jobs:
        phase = job["phase_number"]
        job_kind = job["kind"]
        index = next((i for i, rnd in enumerate(rounds) if rnd.round_id == job["round_id"]), None)
        if index is None:
            continue
        is_cleanup = phase in CLEAN_UP_PHASES
        for rnd in rounds[: index + 1 if is_cleanup else index]:
            entry = first(rnd, clean_up=False)
            if entry is not None and (rnd.round_id, entry["kind"]) not in held:
                return entry
        job_step = next((s for s in steps[job["round_id"]] if s.kind == job_kind), None)
        if job_step is None:
            continue  # its module hands back no such step: stale
        return _entry(rounds[index], job_step, job["job_id"])

    for rnd in rounds:
        entry = first(rnd, clean_up=False)
        if entry is not None:
            return entry
    for rnd in rounds:
        entry = first(rnd, clean_up=True)
        if entry is not None:
            return entry
    return None


async def get_passed_over_steps(
    db_path: str, *, now: datetime, pending_steps_read: AwaitedHook
) -> list[PhaseEntry]:
    """Every step the modules hand back through *pending_steps_read* as passed over as *now*
    stands: those advance does not offer because the change queue would drop them as not due,
    such as a weather step of a round whose race has been run. All of them, wherever they fall
    against the step advance offers, ordered by the round's race time, then its division, then
    the phase. `/test-mode advance` names each in its reply before the step it advances.

    A round that has ended, or whose appeals are being judged, is left out: advance offers
    nothing more for it, so it passes nothing of it over; so are a cancelled round and a round of
    a cancelled division. Nothing is recorded of a step named, so advance names it again on each
    run until the round ends, whatever the results module's state: with results off, the round's
    start ends it.
    """
    rounds = [
        rnd for rnd in await _active_rounds(db_path) if rnd.status not in _ENDED_STATUSES
    ]
    if not rounds:
        return []
    answers: list[ModuleSteps] = await pending_steps_read.call(db_path, rounds, now=now)
    place = {rnd.round_id: i for i, rnd in enumerate(rounds)}
    passed_over = sorted(
        (step for answer in answers for step in answer.passed_over if step.round_id in place),
        key=lambda step: (place[step.round_id], step.phase_number),
    )
    return [_entry(rounds[place[step.round_id]], step) for step in passed_over]


async def round_result_status(db_path: str, round_id: int) -> str | None:
    """Return a round's lifecycle state, or None if there is no such round.

    NOT_RUN -> AWAITING_RESULTS -> AWAITING_REPORT_VERDICTS -> AWAITING_APPEAL_VERDICTS -> FINAL,
    with CANCELLED as the other ending. Only FINAL and CANCELLED are terminal — a round awaiting
    appeal verdicts still has its results open to change.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT status FROM rounds WHERE id = ?",
            (round_id,),
        )
        row = await cursor.fetchone()
    return row["status"] if row else None
