"""The three kinds of job the change queue runs besides a change with its chain of steps (#1206): a
save (`SaveJob`), a post (`PostJob`) and work on Discord (`DiscordJob`).

A module fills in one of the three and registers it as it registers a change type
(`ChangeQueue.register`), and asks for it the same way. `job_type` turns it into the `ChangeType`
the queue keeps: one row of `queued_changes` with one row of `queued_change_steps`, so a job keeps
a change's numbering, lines, notice and dispatcher. *Rejected:* a second table of jobs, which would
need its own numbering, stops and restart.

What a job says of itself, its name, its queue, what it is about, is a function of its payload, and
each is plain words to the framework, which reads no meaning into it [ARC-LAY-006].
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, ClassVar

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    ChangeOrigin,
    FollowOn,
    JobColumns,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
    WorkKind,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    tell_image_notices,
)
from leaguebot.framework.stores import ending_mark_store

Payload = dict[str, Any]


def _nothing(_payload: Payload) -> None:
    return None


def _no_names(_payload: Payload) -> tuple[str, ...]:
    return ()


@dataclass(frozen=True)
class FirstWork:
    """Work on Discord a save needs done before it (*do*), and what undoes it (*undo*)."""

    do: FollowOn
    undo: FollowOn


@dataclass(frozen=True, kw_only=True)
class _Job:
    """What every kind of job says of itself. *name* is the job's own name and *queue* the queue it
    goes through. *about* is what it is about ("round:3"), *undiscardable* what would follow
    without it where it may not be discarded, and *by_hand* what is left to do by hand where it is;
    each None where there is nothing to say."""

    kind: str
    name: Callable[[Payload], str]
    queue: Callable[[Payload], str]
    about: Callable[[Payload], str | None] = _nothing
    undiscardable: Callable[[Payload], str | None] = _nothing
    by_hand: Callable[[Payload], str | None] = _nothing


@dataclass(frozen=True, kw_only=True)
class SaveJob(_Job):
    """A save: checked again and written in one transaction. `check(db, ctx)` and `run(db, ctx)`
    read and write on *db* alone and await nothing else [ARC-DAT-006]; *doing* says what it does.
    *waits_for* names the jobs it waits for, *first* the work on Discord it needs before it, and
    *works_while_ending* says its saves go through while what they are about is being ended.
    *repeatable* says the same save may be asked again before it has started; else it is refused
    as a repeat. Two saves of one *name* are the same save, so a save's name must carry whatever
    tells two requests apart, such as the answer given as well as who gave it.

    *discarded(db, payload, now)* writes what a Discard of the save leaves to be remembered, in
    the Discard's own save. With *gives_way*, a failed save's next try waits behind every save not
    failed."""

    work: ClassVar[WorkKind] = WorkKind.SAVE
    check: Callable[[aiosqlite.Connection, CheckContext], Awaitable[Verdict]]
    run: Callable[[aiosqlite.Connection, StepContext], Awaitable[StepResult]]
    doing: Callable[[Payload], str]
    waits_for: Callable[[Payload], tuple[str, ...]] = _no_names
    first: Callable[[Payload], tuple[FirstWork, ...]] = lambda _payload: ()
    works_while_ending: bool = False
    repeatable: bool = False
    gives_way: bool = False
    discarded: Callable[[aiosqlite.Connection, Payload, datetime], Awaitable[None]] | None = None


@dataclass(frozen=True, kw_only=True)
class PostJob(_Job):
    """A post put right. `run(ctx)` reads what should be up as it runs; *called* is what the lines
    call the job. Posts of a queue go up by *due_at* (None: when asked for), then *place*, which
    the payload gives where one job serves posts of several places, then *part*. *waits_for* names the jobs it waits for and *waits_for_kinds* the kinds it may wait
    for. Where `still_due(ctx)` says no, it is dropped. *holds_up* False is an edit, or a deletion
    where *deletes* too. *channel* and *needs* are the channel it is for and the permissions the
    bot must hold there.

    *before(db, ctx)* records what must be recorded before `run` does anything on Discord
    (`Step.before`), and *record(db, ctx, result)* writes what `run` did, in the save that marks
    the job done (`Step.record`). *discarded(db, payload, now)* writes what a Discard of the job leaves to be
    remembered, in the Discard's own save, so that a post nobody wants is never asked for
    again."""

    work: ClassVar[WorkKind] = WorkKind.POST
    run: Callable[[StepContext], Awaitable[StepResult]]
    called: Callable[[Payload], str]
    place: int | Callable[[Payload], int] = 0
    due_at: Callable[[Payload], datetime | None] = _nothing
    part: Callable[[Payload], int] = lambda _payload: 0
    waits_for: Callable[[Payload], tuple[str, ...]] = _no_names
    waits_for_kinds: tuple[str, ...] = ()
    still_due: Callable[[StepContext], Awaitable[bool]] | None = None
    holds_up: bool = True
    deletes: bool = False
    channel: Callable[[Payload], int | None] = _nothing
    needs: tuple[str, ...] = ()
    #: What the lines say the job is doing, where *called* is the post's own name alone, as a
    #: save's reply needs it; None where the lines use *called*.
    doing: Callable[[Payload], str] | None = None
    before: Callable[[aiosqlite.Connection, StepContext], Awaitable[None]] | None = None
    record: Callable[[aiosqlite.Connection, StepContext, StepResult], Awaitable[None]] | None = None
    discarded: Callable[[aiosqlite.Connection, Payload, datetime], Awaitable[None]] | None = None


@dataclass(frozen=True, kw_only=True)
class DiscordJob(_Job):
    """Work on Discord, such as giving a role. It holds nothing in its queue; *called* is what the
    lines call it."""

    work: ClassVar[WorkKind] = WorkKind.DISCORD
    run: Callable[[StepContext], Awaitable[StepResult]]
    called: Callable[[Payload], str]


Job = SaveJob | PostJob | DiscordJob


def doubted_channels(kept: Mapping[str, Any]) -> tuple[int, ...]:
    """The channels a message of a post's job may stand in with no record of it: those its tries
    sent to without learning whether Discord took it (`doubts`), and the one it was bound for
    where it keeps a note that it was sending (`sending`)."""
    channels = [int(each["channel_id"]) for each in kept.get("doubts") or ()]
    if "sending" in kept and kept.get("bound_for") is not None:
        channels.append(int(kept["bound_for"]))
    return tuple(dict.fromkeys(channels))


@dataclass(frozen=True)
class JobType(ChangeType):
    """The `ChangeType` a job is kept as, with the job's own form (*job*)."""

    job: Job | None = None

    def job_columns(self, payload: Payload, now: datetime) -> JobColumns:
        job = self.job
        assert job is not None  # `job_type` alone makes one, and always gives it
        name = job.name(payload)
        if isinstance(job, PostJob):
            due = job.due_at(payload) or now
            place = job.place(payload) if callable(job.place) else job.place
            return JobColumns(
                job.work, name, job.holds_up, due.astimezone(timezone.utc).isoformat(),
                place, job.part(payload), job.waits_for(payload),
                about=job.about(payload), called=job.called(payload),
            )
        if isinstance(job, SaveJob):
            return JobColumns(job.work, name, waits_for=job.waits_for(payload))
        return JobColumns(job.work, name, holds_up=False)


async def check_save(db: aiosqlite.Connection, job: SaveJob, ctx: CheckContext) -> Verdict:
    """What the check of the save *job* finds on *db*: first that what it is about is not being
    ended (`queue_records.mark_ending`), unless its kind works while ending, and then the job's own
    check. A member's save about what is ending is refused with the mark's words, and the bot's own
    is dropped."""
    about = job.about(ctx.payload)
    if about is not None and not job.works_while_ending:
        words = await ending_mark_store.words_of(db, about)
        if words is not None:
            if ctx.origin is ChangeOrigin.MEMBER:
                return Verdict.refuse(words)
            return Verdict.not_due(words)
    return await job.check(db, ctx)


def first_work_of(change_type: ChangeType | None, payload: Payload) -> tuple[FirstWork, ...]:
    """The work on Discord a change of *change_type* carrying *payload* needs done before it: a
    save's `SaveJob.first`, and none for anything else."""
    if isinstance(change_type, JobType) and isinstance(change_type.job, SaveJob):
        return change_type.job.first(payload)
    return ()


def waiting_circle(
    known: Mapping[str, ChangeType], new: ChangeType
) -> tuple[str, ...]:
    """The kinds of post that would wait for each other in a circle once *new* is known beside
    *known*, in the order they wait; empty where there is none. A kind that may wait for another
    post of its own kind is no circle."""
    after = {
        kind: each.job.waits_for_kinds
        for kind, each in {**known, new.kind: new}.items()
        if isinstance(each, JobType) and isinstance(each.job, PostJob)
    }
    return waiting_circle_of(after, new.kind)


def waiting_circle_of(after: Mapping[str, tuple[str, ...]], new: str) -> tuple[str, ...]:
    """The circle through the kind *new* among kinds that may each wait for those *after* gives
    it, in the order they wait; empty where there is none. One that waits for its own kind is no
    circle."""
    paths: list[tuple[str, ...]] = [(new,)]
    seen: set[str] = set()
    while paths:
        path = paths.pop()
        for kind in after.get(path[-1], ()):
            if kind == new and len(path) > 1:
                return path
            if kind not in path and kind not in seen:
                seen.add(kind)
                paths.append((*path, kind))
    return ()


def job_type(job: Job) -> JobType:
    """The change type of *job*: one step, named as the kind, doing the job."""
    if isinstance(job, SaveJob):
        called = job.doing
        step_kind = StepKind.SAVE

        async def _check(ctx: CheckContext) -> Verdict:
            async with get_connection(ctx.db_path) as db:
                return await check_save(db, job, ctx)
    else:
        called = (job.doing if isinstance(job, PostJob) else None) or job.called
        step_kind = StepKind.ACT

        async def _check(ctx: CheckContext) -> Verdict:
            return Verdict.go()

    async def _describe(ctx: StepContext) -> str:
        return called(ctx.payload)

    def _outcome(ctx: OutcomeContext) -> str:
        return "✅ Saved." if isinstance(job, SaveJob) else "✅ Done."

    step = Step(
        job.kind, step_kind, job.run,
        still_due=job.still_due if isinstance(job, PostJob) else None, describe=_describe,
        record=job.record if isinstance(job, PostJob) else None,
        before=job.before if isinstance(job, PostJob) else None,
    )
    return JobType(
        kind=job.kind, opening=(PlannedStep(job.kind),), steps={job.kind: step}, check=_check,
        key=job.name, doing=called, outcome=_outcome, lane=job.queue, job=job,
        # What a job draws reaches the reply of the command that asked for it, where one is lent.
        tell_origin=tell_image_notices,
        repeatable=job.repeatable if isinstance(job, SaveJob) else True,
    )
