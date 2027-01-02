"""What falls due (`WakeUp`): the next moment anything is due, and the marks of those reached.

There are no timers. Each kind of post and timed step says every time something of it is due
(`moments`), and the queue sleeps no longer than until the earliest not yet marked. One save of
the bot's own (`MARK`) then marks all that is due, one row of `timed_steps` for each moment, and
each marked moment of a timed step is carried out by a save of its own (`STEP`), in the order the
moments fell due. *Rejected:* a timer for each event, which every amendment, cancellation, restart
and restore had to move, and which was lost or left running wherever one did not.

**A mark holds the time it was due**, so that a moment moved later has its mark forgotten, in the
save that moves it, and falls due again, while one moved earlier once reached stays done. Each
moment of a subject takes the earliest mark no earlier than it; a mark passed over is forgotten.
A mark taken by one moment while it holds the time of another is moved to the first's time: there
is one mark for each time, and the other moment has still to be marked at it.

**A step is asked for from its mark**, so that one marked by the clock, by the advance command
(`reach`) or before a restore are all carried out alike.

A bug in one kind's reading leaves that kind unmarked and holds up no other [ARC-ERR-016]. It is
kept (`unworked`) for the queue to tell the log channel of in its next save, once: again only after
it has worked in between, or after a restart [ARC-ERR-001].
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.models.change import LEAGUE_LANE, StepResult, Verdict
from leaguebot.framework.models.posts import Moment, StepState, Unworked
from leaguebot.framework.services.posting.post_kinds import PostKind, TimedStep
from leaguebot.framework.services.posting.post_register import PostRegister
from leaguebot.framework.services.queue.change_types import CheckContext, StepContext
from leaguebot.framework.services.queue.job_kinds import SaveJob
from leaguebot.framework.stores import queue_store, step_store

log = logging.getLogger(__name__)

#: The kind of the save that marks what is due, and of the one that carries a timed step out.
MARK = "timed.mark"
STEP = "timed.step"


@dataclass(frozen=True)
class _Due:
    """One subject's moments as against its marks."""

    kind: PostKind | TimedStep
    subject: str
    queue: str
    #: The times due and not marked, earliest first.
    unmarked: tuple[datetime, ...]
    #: The marks no moment takes any longer.
    stale: tuple[datetime, ...]
    #: The marks to move, each from its time to that of the moment which takes it, earliest
    #: first, with what became of it.
    moved: tuple[tuple[datetime, datetime, StepState], ...]


def _matched(
    due: Sequence[datetime], marked: Sequence[datetime]
) -> tuple[tuple[datetime, ...], tuple[datetime, ...], tuple[tuple[datetime, datetime], ...]]:
    """Of the times *due* and the marks *marked*, each in order: the times no mark covers, the
    marks passed over, and the marks to move, each as (its time, the time it moves to); see the
    module."""
    unmarked: list[datetime] = []
    stale: list[datetime] = []
    moved: list[tuple[datetime, datetime]] = []
    times = set(due)
    marks = iter(marked)
    mark = next(marks, None)
    for at in due:
        while mark is not None and mark < at:
            stale.append(mark)
            mark = next(marks, None)
        if mark is None:
            unmarked.append(at)
        else:
            if mark != at and mark in times:
                moved.append((mark, at))
            mark = next(marks, None)
    return tuple(unmarked), tuple(stale), tuple(moved)


async def fall_due_again(db: aiosqlite.Connection, subjects: Collection[str]) -> None:
    """Forget, in the save of *db*, every mark of *subjects*, done or discarded alike: each moment
    of theirs that has passed is then marked and carried out again. For a save that withdraws what
    a step did."""
    await step_store.forget_subjects(db, subjects)


async def mark_done(
    db: aiosqlite.Connection, kind: str, subject: str, at: datetime
) -> None:
    """Record, in the save of *db*, the moment *at* of *subject* as done with, under a *kind* no
    registered kind has, so that no moment takes the mark and none forgets it: for something a
    caller brings about before its time, and reads back with `marked_times`. It goes with the
    records of what it is about."""
    await step_store.forget(db, kind, subject, at)
    await step_store.record(db, kind, subject, at, StepState.DONE)


async def marked_times(db: aiosqlite.Connection, kind: str) -> Mapping[str, datetime]:
    """The latest time marked of each subject of *kind*, read on *db*: for a post the advance
    command may reach before its time, which its kind then takes as due."""
    latest: dict[str, datetime] = {}
    for mark in await step_store.of_kind(db, kind):
        latest[mark.subject] = max(mark.due_at, latest.get(mark.subject, mark.due_at))
    return latest


async def awaited(db: aiosqlite.Connection, kind: str) -> frozenset[str]:
    """The subjects of *kind* with a moment reached and not yet carried out or discarded, read on
    *db*: for a post that is to wait for a timed step, so that it shows what the step leaves."""
    return frozenset(
        mark.subject for mark in await step_store.reached(db) if mark.kind == kind)


class WakeUp:
    """Marks what every kind in the register has reached; see the module."""

    def __init__(self, register: PostRegister, *, now: Callable[[], datetime]) -> None:
        self._register = register
        self._now = now
        #: The bugs met, by kind and subject (None: the reading): each with its line's subject
        #: while the log channel is still to be told, None once it has been.
        self._bugs: dict[tuple[str, str | None], Unworked | None] = {}

    # ------------------------------------------------------------------
    # The bugs met
    # ------------------------------------------------------------------

    def unworked(self) -> tuple[Unworked, ...]:
        """The bugs met that the log channel has not been told of."""
        return tuple(each for each in self._bugs.values() if each is not None)

    def told(self, unworked: Collection[Unworked]) -> None:
        """Take *unworked* as told, once its lines are saved, whoever met it."""
        for each in unworked:
            self._bugs[(each.kind, each.subject)] = None

    def forget(self) -> None:
        """As `Comparer.forget`."""
        self._bugs.clear()

    def _bug(self, kind: PostKind | TimedStep, subject: str | None) -> None:
        self._bugs.setdefault((kind.kind, subject), Unworked(kind.kind, subject, kind.all_called))

    def _worked(self, kind: str, subject: str | None) -> None:
        self._bugs.pop((kind, subject), None)

    def jobs(self) -> tuple[SaveJob, ...]:
        """The save that marks what is due, and the one that carries a timed step out."""
        return (
            SaveJob(
                kind=MARK, check=self._check_mark, run=self._run_mark,
                doing=lambda _payload: "Marking what has fallen due",
                queue=lambda _payload: LEAGUE_LANE, repeatable=True, name=lambda _payload: MARK,
            ),
            SaveJob(
                kind=STEP, check=self._check_step, run=self._run_step,
                discarded=self._discarded_step, gives_way=True,
                doing=lambda payload: payload["called"][:1].upper() + payload["called"][1:],
                queue=lambda payload: payload["queue"], repeatable=True,
                name=lambda payload: _step_name(
                    payload["kind"], payload["subject"], payload["due_at"]),
            ),
        )

    # ------------------------------------------------------------------
    # What is due
    # ------------------------------------------------------------------

    async def next_due(self, db: aiosqlite.Connection) -> datetime | None:
        """The earliest time due and not marked, past or to come; None where there is none."""
        times = [
            found.unmarked[0]
            async for found in self._subjects(db, None) if found.unmarked
        ]
        return min(times, default=None)

    async def forget_moved(
        self, db: aiosqlite.Connection, queues: Collection[str] | None
    ) -> None:
        """Forget, in the save of *db*, the marks of *queues* (None: every queue) whose moments
        have moved later."""
        if queues is not None and not queues:
            return
        async for found in self._subjects(db, queues, marked_only=True):
            await self._settle(db, found)

    async def reach(self, db: aiosqlite.Connection, kind: str, subject: str) -> None:
        """Mark the next moment of *subject* of *kind*, in the save of *db*, before its time, as
        the advance command does. Nothing where none is left to mark."""
        async for found in self._subjects(db, None):
            if found.kind.kind == kind and found.subject == subject and found.unmarked:
                await self._settle(db, found)
                await self._mark(db, found, found.unmarked[0])

    async def steps_to_ask(
        self, db: aiosqlite.Connection
    ) -> list[dict[str, Any]]:
        """The payload of each step reached and not yet asked for, in the order due."""
        asks: list[dict[str, Any]] = []
        read: dict[str, tuple[Any, Any]] = {}
        for mark in await step_store.reached(db):
            kind = self._register.steps.get(mark.kind)
            due_at = mark.due_at.isoformat()
            if kind is None or await queue_store.unfinished_save(
                    db, _step_name(mark.kind, mark.subject, due_at)):
                continue
            # One kind's bug holds up no other step [ARC-ERR-016].
            try:
                if mark.kind not in read:
                    everything = await kind.read(db, None, self._now())
                    read[mark.kind] = everything, kind.subjects(everything)
            except Exception:  # noqa: BLE001 — that kind's steps are left for the next save
                log.exception("could not read for the steps of the kind %s", mark.kind)
                self._bug(kind, None)
                continue
            try:
                everything, subjects = read[mark.kind]
                if mark.subject not in subjects:
                    continue
                asks.append({
                    "kind": mark.kind, "subject": mark.subject, "due_at": due_at,
                    "queue": subjects[mark.subject],
                    "called": kind.called(everything, mark.subject),
                })
            except Exception:  # noqa: BLE001 — that step is left for the next save
                log.exception("could not ask for the %s step of %s", mark.kind, mark.subject)
                self._bug(kind, mark.subject)
                continue
            self._worked(mark.kind, mark.subject)
        return asks

    async def _subjects(
        self, db: aiosqlite.Connection, queues: Collection[str] | None,
        *, marked_only: bool = False,
    ) -> AsyncIterator[_Due]:
        """Each subject of every kind that has a moment in *queues* (None: every queue), with
        *marked_only* of the kinds that have a mark alone."""
        kinds: tuple[PostKind | TimedStep, ...] = (
            *self._register.posts.values(), *self._register.steps.values())
        for kind in kinds:
            # One kind's bug holds up no other [ARC-ERR-016].
            try:
                marks: dict[str, dict[datetime, StepState]] = {}
                for mark in await step_store.of_kind(db, kind.kind):
                    marks.setdefault(mark.subject, {})[mark.due_at] = mark.state
                if marked_only and not marks:
                    continue
                read = await kind.read(db, queues, self._now())
                subjects = kind.subjects(read)
                due: dict[str, set[datetime]] = {}
                for moment in kind.moments(read):
                    due.setdefault(moment.subject, set()).add(moment.at)
                found = []
                for subject, times in due.items():
                    queue = subjects.get(subject)
                    if queue is None or (queues is not None and queue not in queues):
                        continue
                    held = marks.get(subject, {})
                    unmarked, stale, moved = _matched(sorted(times), sorted(held))
                    found.append(_Due(
                        kind, subject, queue, unmarked, stale,
                        tuple((was, at, held[was]) for was, at in moved)))
            except Exception:  # noqa: BLE001 — that kind is left unmarked
                log.exception("could not work out when the kind %s is due", kind.kind)
                self._bug(kind, None)
                continue
            # A reading of some queues alone says nothing of the others.
            if queues is None:
                self._worked(kind.kind, None)
            for each in found:
                yield each

    async def _settle(self, db: aiosqlite.Connection, found: _Due) -> None:
        """Forget the marks no moment takes, and move those to be moved, earliest first, so that
        each moves to a time already freed."""
        for at in found.stale:
            await step_store.forget(db, found.kind.kind, found.subject, at)
        for was, at, state in found.moved:
            await step_store.forget(db, found.kind.kind, found.subject, was)
            await step_store.record(db, found.kind.kind, found.subject, at, state)

    async def _mark(self, db: aiosqlite.Connection, found: _Due, at: datetime) -> None:
        """Mark one moment: a timed step's to be carried out, a post's done with, as the save that
        marks it compares the posts."""
        await step_store.record(
            db, found.kind.kind, found.subject, at,
            StepState.REACHED if isinstance(found.kind, TimedStep) else StepState.DONE)

    # ------------------------------------------------------------------
    # The two saves
    # ------------------------------------------------------------------

    async def _check_mark(self, _db: aiosqlite.Connection, _ctx: CheckContext) -> Verdict:
        return Verdict.go()

    async def _run_mark(self, db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        touched: set[str] = set()
        async for found in self._subjects(db, None):
            await self._settle(db, found)
            for at in found.unmarked:
                if at <= ctx.now:
                    await self._mark(db, found, at)
                    touched.add(found.queue)
        return StepResult(touches=tuple(sorted(touched)))

    async def _check_step(self, db: aiosqlite.Connection, ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        state = await step_store.state_of(
            db, payload["kind"], payload["subject"], datetime.fromisoformat(payload["due_at"]))
        if state is StepState.REACHED:
            return Verdict.go()
        return Verdict.not_due("its moment has moved")

    async def _run_step(self, db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        due_at = datetime.fromisoformat(payload["due_at"])
        result = await self._register.steps[payload["kind"]].save(
            db, Moment(payload["subject"], due_at), ctx.now)
        await step_store.set_state(
            db, payload["kind"], payload["subject"], due_at, StepState.DONE)
        return result

    async def _discarded_step(
        self, db: aiosqlite.Connection, payload: dict[str, Any], _now: datetime
    ) -> None:
        await step_store.set_state(
            db, payload["kind"], payload["subject"],
            datetime.fromisoformat(payload["due_at"]), StepState.DISCARDED)


def _step_name(kind: str, subject: str, due_at: str) -> str:
    return f"{STEP}:{kind}:{subject}:{due_at}"
