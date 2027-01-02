"""The change queue: a change asked for is acknowledged at once and carried out step by step.

`docs/design/architecture.md`, "How a change is carried out", designs it; the core specification's
section of that name holds the rules a league sees. This module holds the engineering decisions,
each pinned by a test in `tests/framework/test_change_queue.py`. The decisions that govern the types a
change is made of, a step's four kinds, its record and a fault's ending, are in `change_types`,
which holds `Step` and `ChangeType`. What is read of the queue's tables by a function of its own,
outside the class (what is in hand, what was ever asked, the job numbering and the emptying of a
restored database), is in `queue_records`. The three kinds of job besides, a save, a post and work
on Discord, are `job_kinds`'. The queue's locks, their one order and the job in hand are
`queue_locks`'. The member's reply, held and updated, is `replies`'. Which change is next on a lane
is `queue_order`'s. The stop notice is `stop_notice`'s. Discard is `discards`'. The words for a
failure are `FaultSorter`'s. `make_change_queue` makes the queue with every part it is made of.

**A change is a row, and so is each of its steps.** `queued_changes` and `queued_change_steps`
are the queue's own record. A step's mark (`done_at`) is saved in the same transaction as the step's
own writes, its audit records and its log lines, so a stop leaves a step wholly done or not done,
and a restart carries the change on from its first step not done. A step marked done is never run
again.

**Every save compares the posts** of the queues it touched (`StepResult.touches`) with those that
are up, after its writes and before it commits (`_compare_in`), and saves the jobs that put them
right with the change, so that a stop can't fall between the two.

**A job is a change with one step** (`job_kinds`). Posts and work on Discord are carried out on the
lane their queue names, one at a time, in `queue_order`'s order, and apart from the lane's changes
with a chain of steps, which they neither hold nor are held by.

**One job waits for each post.** Asking for a post that already waits adds nothing; asking while it
is being tried adds one more, as that try has read what it shows. A post being tried is `RUNNING`,
and one whose try fails waits again, `QUEUED` (`queue_store.wait_again`). Pinned by
`tests/framework/test_queue_posts.py`.

**One worker does every save** (`SaveJob`), oldest turn first across the lanes, so that a stuck post
holds none and the worker waits for nothing on Discord: it chooses its next save under a lock of
its own (`queue_locks`), what it saved is told off the worker (`_tell_off_worker`), and a member's
reply is held before the worker can choose their save, its updates waiting for the acknowledgement
(`Replies.expect`). While a change with a chain of steps is acknowledged, which holds `asking`, a
request not yet saved still waits, and so does a save whose work on Discord a lane has yet to
finish. A save is checked again inside its own
transaction and starts no other way. One that meets a busy database is tried `SAVE_TRIES` times at
once. A member's save that fails is undone and they are told to ask again, never tried later; one of
the bot's own stops and is tried as any job is, holding no other save. Pinned by
`tests/framework/test_queue_saves.py`.

**One change runs at a time on a lane, in the order asked.** One dispatcher task,
`ChangeQueue._task`, is kept on the instance and started by `start()` (idempotent), from `start_up`
and never from an interaction, so that it inherits no interaction's context. It wakes on the signal
or when the next try falls due and starts one task per lane that has something to do, kept in
`_workers`: every lane's but a conversation's at once (the league's, each division's, the hub's),
and at most `CONVERSATION_LANES_AT_ONCE` conversations' besides, the oldest change first, the rest
waiting for a slot. A league's repair settings (the ones that let it back into the bot, and every
setting that points the bot at a channel; `setting_change` says which) run on the league lane too,
and may overtake a stopped head there [ARC-CHG-028]. A lane's task holds that lane's lock
(`QueueLocks.working`) while it drains the lane, and has a catch-all of its own, so that a fault
outside any change pauses only its lane (`WORKER_PAUSE_AFTER_FAULT`); the dispatcher holds no lane's
lock. The league lane's task runs once when the queue starts, so that a fault there is met at once.
`run_until_idle` is the tests' loop: serial, one change at a time across lanes, the lowest change id
first, taking each lane's lock as it runs that lane's head, so that a test's drain and the
production task never drain one lane at once. A due time the dispatcher cannot act on, because its
lane has a task already or every conversation slot is taken, is not waited for
(`_seconds_to_next_try`): the task ending wakes it, so it neither spins nor sleeps through.

**A conversation the league ends is found no longer due.** A change type of a conversation's lane
says, through `conversation_open`, whether its conversation still stands, and the worker asks it
before every job, and again in the save of a `SAVE` step or of a record. A job whose conversation
has ended is marked done as dropped, with a line saying so; what a job already sent stands. A job
the lane is already stopped at stays stopped: the bot makes no scheduled try of it once its
conversation has ended (`_choose` clears its `next_try_at`), and a Retry makes a
try that finds it no longer due and clears the stop, a Discard dropping it (unless the job cannot be
discarded, which a Discard refuses all the same). The conversation's other
changes are then found no longer due in turn.

**A conversation's save may write only its conversation's own tables.** A change type of a
conversation's lane declares, in `ChangeType.writes`, the tables its kind writes (the conversation's
own rows, never the league's). A change type that declares `writes`, on whichever lane, has the
connection of every save made for it, a `SAVE` step's or a record's, given an SQLite authorizer
(`_confine`) that refuses an insert, update or delete on any table but those and the queue's own
(`QUEUE_TABLES`: the job's mark, its audit records, its log lines and the changes it asks), so the
mark, the lines and the refusal pass; an empty `writes` allows the queue's own tables alone. A
breach raises in the step, rolling its save back whole and stopping the lane at the job, so it never
lands. `writes=None`, the default, restricts nothing: most league change types leave it so, and a
league change type may declare the tables it writes and be confined to them likewise. *Rejected:*
trusting each step to keep to its tables, which a lane's own tests would never catch once the flows
are many; and a separate connection per lane, which SQLite would not make a second writer. Pinned by
`test_a_conversation_lane_s_save_may_not_write_another_table` and
`test_a_conversation_save_s_mark_and_lines_pass_and_a_league_save_is_not_restricted`.

**Jobs are carried out strictly in order.** Each step of a change is a job with a number of its own,
its `id` in `queued_change_steps`, never renumbered or reused (a restored state and a factory reset
carry the numbering on: `queue_records.highest_job_number` and
`queue_records.carry_job_numbering`) and shown wherever the job is
named. A member's
request is acknowledged once and is made of jobs that run one after another: `_choose` takes, of
each lane, the RUNNING change, or else the QUEUED change with the lowest id, and nothing on that
lane overtakes it — save a queued or already-running change of a kind marked
`ChangeType.overtakes_a_stop` (`QueueOrder.heads`), which `_choose` takes instead of a stopped head
and runs to its own end before the head is tried again, every ordinary change still waiting behind
the head. Whether a kind overtakes a stop is read from the kind itself, `Setting.repairs_the_bot`
set once by `setting_change`, and the queue keeps no list of kinds of its own. Of the lanes that can
run, the head asked first goes first.

**A job that fails stops its lane's chain of changes,** but for the jobs of a settings change
(below), and an overtaking change still runs past its lane's own stopped head; a stuck post holds
the later posts of its lane alone, and a save or work on Discord only what waits for it. Whatever
the failure, from Discord or from the bot, and whether in a job or in a bot change's check as it
starts (`_stop`), nothing behind the job runs on its lane until it is cleared, save such an
overtaking change: `_choose` runs nothing else of a lane while its head's next job is stopped and
not yet due, and the other lanes carry on. A stop is the job's own record (`failing_since`, `tries`,
`last_failure`, `next_try_at`), the change's state staying as it was. `Tries` says when the bot
tries a stopped job again, from the kind of the failure (`fault_kind`) and of the one before it, and
a try that fails adds no line. A post that last failed for a permission the bot still lacks is not
sent again until Discord says the bot has it. A request made while the queue is stopped is queued at
the back and says where the queue is stopped.

**A stop is cleared in three ways:** a try that goes through (the bot's own, or Retry), which
writes one line saying so, or finds the job no longer due, or the change's request refused at its
check, which write a line saying that instead; a league manager's or admin's Retry, at any time; and a league admin's
Discard, which drops that one job, the request's later jobs running on and each checking whether
it is still due, or the whole change where it had not started. Retry and Discard work directly on
the queue's own records, never as changes of their own: the queue is stopped, so a change queued
behind it could not run. Each is a press on the stop notice (`QueueStopView`) and is refused, with
a line, where the presser may not use it or the notice's job no longer stops the queue.

**What a job's pictures said is kept with its stop, and told once** (`StepResult.drawn`,
`StepFailedOnDiscord.carrying`). The stop notice and a failed Retry's line say why a picture was
not posted, and each reason they give is marked on the job (`DRAWN_TOLD`), in the save that keeps
where the notice landed and in that of the Retry's line, so that a reason that first arose on a try
which wrote nothing is still owed. A Discard writes in its own save every kept line nothing has
told (`log_lines.unposted_picture_lines`), and so does a job ended with nothing more to post: no
longer due, or the message it edits gone. The job's result keeps the pictures for the reply.
Pinned by `test_a_discard_tells_a_reason_that_first_arose_on_a_silent_try` and
`test_a_stopped_post_no_longer_due_still_tells_its_picture_s_notices`
(`tests/framework/test_change_queue_drawn.py`).

**A restart tries a stopped job at once.** `start()` makes it due, one stopped on a fault in the
bot and tried for the last time included, as the restart may bring the correction; it writes no
line, posts no notice already standing and mentions no one again. A change cut off by the stop, with
no job failed, carries on from its first job not done. Where recording a stop itself fails, nothing
is marked: the worker's catch-all logs it and the job runs again, its failure recorded then.

**The queue forms no standard line of its own.** A refusal is `log_lines.refusal_line`, a stop
`log_lines.stop_line` and so on for each of its lines: each standard line is formed in one place. Every line the queue
writes goes through the `OutputRouter` it was handed, never one looked up on the bot (a service does
not use the bot to look up other services).

**The check runs twice**: when the change is asked for, so that a member is refused at once, and
when it starts, since what it checked may have changed in between. A change type may ask a change
of its own where its check refuses a member's change as it starts (`ChangeType.on_refused`), saved
with the refusal: the season's confirmation tells the channel it was read in of a refusal its
member can no longer be told of. It may likewise ask one where a league admin discards a member's
change stopped at its check before it started (`ChangeType.on_discarded`), saved with the Discard;
a hook that raises is logged on the host and the Discard goes ahead without it, Discard being the
queue's last way past a stop.

**A request repeating a change is refused only while it could still be the same request:** where
the last change asked for, whatever became of any other, has the same key and has not started.
Asked again once anything else has been asked for after it, or once it has started, a change is
queued again; a once-only change is refused by its own check once done. The bot's own bookkeeping
notes (`ChangeType.bookkeeping`) do not count as asked for in between.

**After a restart the queue is held until the start-up sweep has asked its own.** The entry point
calls `hold()` before the bot connects; from then on every `ask` and `ask_after` waits, before its
check, until `release()` is called, which `sweeping()` does on leaving, whether the sweep succeeded
or raised, and which start-up calls itself where it fails before the sweep begins (calling it twice
is harmless). The sweep's own asks are made inside `sweeping()`, which marks them by a context
variable, so they pass the hold; a task started from outside it does not inherit the mark. A held ask
that has an interaction not yet answered defers it, privately, before it waits, so that Discord's
three seconds do not lapse, and its acknowledgement or refusal is then a follow-up, as for any
deferred interaction. A command answered off the queue waits the same way through `wait_out_the_hold`
(`leaguebot.framework.utils.catch_up_gate`). A queue never held (every test's, bar those of the
hold) asks at once. *Rejected:* refusing a request made during the catch-up, which would turn away
what a league manager asked for a moment after a restart, and queueing it unchecked, which would
decide it against a league the catch-up has not finished changing. Pinned by
`test_a_request_during_the_sweep_waits_until_the_sweep_has_asked_its_own`.

"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import logging
import sqlite3
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Collection
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Optional

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection, never_lend
from leaguebot.framework.models.change import (
    ALWAYS_RUN_LANES,
    AuditRecord,
    ChangeOrigin,
    ChangeState,
    DRAWN_KEYS,
    drawn_part,
    reasons_of,
    reasons_told,
    with_reasons_told,
    FollowOn,
    LEAGUE_LANE,
    PlannedStep,
    StepFailedOnDiscord,
    drawn_kept,
    StepKind,
    StepResult,
    Verdict,
    VerdictKind,
    left_standing,
    WorkKind,
)
from leaguebot.framework.models.fault import FaultKind, LeagueToFix, NoLongerNeeded
from leaguebot.framework.models.posts import Unworked, Work
from leaguebot.framework.stores import queue_store, step_store, stop_notice_store
from leaguebot.framework.services.posting.channel_tell_change import KIND as CHANNEL_TELL
from leaguebot.framework.services.posting.comparer import Comparer
from leaguebot.framework.services.posting.post_register import PostRegister
from leaguebot.framework.services.posting.wake_up import MARK, STEP, WakeUp
from leaguebot.framework.services.posting.poster import (
    COMPARE,
    DELETED,
    Poster,
    bring_back,
    deletion_to_record,
)
from leaguebot.framework.services.queue.audit_service import record_change_on
from leaguebot.framework.services.queue.change_types import (
    Ahead,
    ChangeRefused,
    ChangeType,
    CheckContext,
    OutcomeContext,
    RefusedContext,
    SavedLines,
    Step,
    StepContext,
    StepView,
    TakenDown,
)
from leaguebot.framework.services.queue.discards import Discards
from leaguebot.framework.services.queue.job_kinds import (
    Job,
    JobType,
    PostJob,
    SaveJob,
    check_save,
    first_work_of,
    job_type,
    waiting_circle,
)
from leaguebot.framework.services.queue.queue_locks import QueueLocks
from leaguebot.framework.services.queue.queue_order import (
    SAVES,
    QueueOrder,
    read_steps,
    stopped_jobs,
    worker_of,
)
from leaguebot.framework.services.queue.queue_stop_view import QueueStopView
from leaguebot.framework.services.queue.replies import (
    FollowedPost,
    Held,
    LentReply,
    PostStands,
    Replies,
)
from leaguebot.framework.services.queue.stop_notice import StopNotice
from leaguebot.framework.services.queue.tries import Tries
from leaguebot.framework.utils.background import start_background
from leaguebot.framework.utils.fault_sorter import FaultSorter, Where
from leaguebot.framework.utils.in_a_job import running_job
from leaguebot.framework.utils.interaction_errors import (
    UPLOAD_FAULTS,
    failure_line,
    failure_reply,
)
from leaguebot.framework.utils.log_lines import (
    PictureLines,
    cleared_line,
    conversation_ended_line,
    held_behind_text,
    refusal_line,
    refuse,
    reply_reason,
    retried_line,
    retry_failed_line,
    stop_fault,
    unposted_picture_lines,
    unworked_post_line,
    went_through_line,
)
from leaguebot.framework.utils.member_names import interaction_member, member_named
from leaguebot.utils.messages import chunk_message, fits_one_chunk

if TYPE_CHECKING:
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.utils.league_bot import LeagueBot
    from leaguebot.framework.services.posting.league_settings import LeagueSettings
    from leaguebot.framework.services.queue.authority import AuthorityTiers

log = logging.getLogger(__name__)

#: True inside `ChangeQueue.sweeping()`, and in the tasks started there: an ask made so passes the
#: hold. A task started from outside the sweep keeps its own, False.
_in_the_sweep: ContextVar[bool] = ContextVar("in_the_sweep", default=False)


class _StoodStill(Exception):
    """Raised under `QueueLocks.asking` by an ask that meets the standstill there, to leave the lock
    and be answered as `_stood_against` answers it; caught by `ask` and `ask_after`, which never let
    it out."""


#: How long the worker pauses after a fault outside any change (a locked database, say) before it
#: looks again, so that it neither ends nor spins.
WORKER_PAUSE_AFTER_FAULT = 5.0

#: How many times in all a save that meets a busy database is tried at once.
SAVE_TRIES = 3

#: How many conversations' lanes have a task at once. No other lane waits for a slot.
CONVERSATION_LANES_AT_ONCE = 3


def _is_conversation(lane: str) -> bool:
    return lane.startswith("channel:")

#: The queue's own tables: a conversation lane's save may always write them, since the job's mark,
#: its audit records, its log lines and the changes it asks are the queue's, not the lane's.
QUEUE_TABLES = frozenset(
    {"queued_changes", "queued_change_steps", "pending_messages", "audit_entries"}
)

#: SQLite's authorizer action codes for a write to a table: `arg1` of the callback names the table.
_TABLE_WRITES = frozenset({sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE})


async def _confine(db: aiosqlite.Connection, writes: Collection[str] | None) -> None:
    """Refuse, on *db*, a write to any table but those of *writes* and the queue's own; see the
    module. None leaves the connection unrestricted; an empty *writes* allows the queue's own
    tables alone."""
    if writes is None:
        return
    # Every save may write the record of the posts and of the moments reached.
    allowed = {name.lower() for name in writes} | QUEUE_TABLES | {"posts", "timed_steps"}

    def _authorise(
        action: int, table: str | None, _arg2: str | None, _database: str | None,
        _source: str | None,
    ) -> int:
        if action in _TABLE_WRITES and (table or "").lower() not in allowed:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    await never_lend(db, _authorise)


def _is_save(change_type: ChangeType) -> bool:
    """Whether *change_type* is a save job, which the save worker carries out."""
    return isinstance(change_type, JobType) and isinstance(change_type.job, SaveJob)


def _refusal_text(verdict: Verdict) -> str:
    """What a member is told of a request whose check is not GO: the verdict's reply, or where
    it gives none (a check of the bot's kind), its reason."""
    return verdict.reply or f"⚠️ {verdict.reason}"


@dataclass(frozen=True)
class _Recheck:
    """What is asked again in the save that runs a step's work or its record, with the write lock
    held: the step's `still_due`, and its change's `conversation_open` on the save's connection.
    Where either says no, the step is marked done as dropped with *ended*, and its work or record
    is not run."""

    due: Callable[[], Awaitable[bool]] | None
    still_open: Callable[[aiosqlite.Connection], Awaitable[bool]] | None
    ended: StepResult


#: Set in the save worker's task: what it would tell Discord of a save is told off it
#: (`ChangeQueue._tell_off_worker`).
_OFF_THE_WORKER: ContextVar[bool] = ContextVar("tell_off_the_worker", default=False)


def _digest(error: BaseException) -> str:
    """What tells one failure from another for the host's log: the exception's class and its own
    words, which may give a new reason where the fault a league reads is the same (the earlier
    try's messages left standing, after a send that failed). A digest, as a job's row keeps no
    exception's text."""
    return hashlib.sha256(f"{type(error).__qualname__}: {error}".encode()).hexdigest()


class ChangeQueue:
    """Acknowledges the changes asked for and carries them out one at a time; see the module.

    **It keeps asking, running and finishing**: the dispatcher, a change's start and end, a step's
    run, its stop and Retry. Each other part of the queue's work is a class of its own, made by
    `make_change_queue` and handed in: `QueueOrder` says what is next and only reads, `StopNotice`
    keeps the notice of each problem, `Discards` carries out Discard, `Replies` holds the member's
    reply, `Tries` says when a failed job is tried and told, and `FaultSorter` what kind its failure
    is. All take their locks from the one `QueueLocks`, in its one order, so that no part reaches
    into another's state for a lock. *Rejected:* one class for all of it, which had grown past
    reading; and mixins, which split the file and leave one state machine. The types are
    `change_types`' and the bookkeeping `queue_records`'.
    """

    def __init__(
        self,
        db_path: str,
        bot: "LeagueBot",
        output_router: "OutputRouter",
        config_service: "LeagueSettings",
        *,
        tiers: "AuthorityTiers",
        locks: QueueLocks,
        replies: Replies,
        order: QueueOrder,
        notices: StopNotice,
        discards: Discards,
        sorter: FaultSorter,
        tries: Tries,
        post_register: PostRegister,
        comparer: Comparer,
        wake_up: WakeUp,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        #: Every kind of post and timed step, which each module's wiring adds its own to.
        self.post_register = post_register
        self._comparer = comparer
        #: Marks what falls due, and what the advance command reaches before its time.
        self.wake_up = wake_up
        # When something next falls due, as last worked out; None where nothing is to be woken for.
        self._next_due: datetime | None = None
        self._sorter = sorter
        self._tries = tries
        self._locks = locks
        self._replies = replies
        self._order = order
        self._notices = notices
        self._discards = discards
        self._db_path = db_path
        self._bot = bot
        self._router = output_router
        # Handed in by the builder: the queue reads the league's settings from it, and looks no
        # service up on the bot. Who holds which tier is the league's rule, so the tiers are handed
        # too, and Retry and Discard ask them of the presser.
        self._config = config_service
        self._tiers = tiers
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._types: dict[str, ChangeType] = {}
        self._signal = asyncio.Event()
        self._task: Optional["asyncio.Task[None]"] = None
        # The task of each lane that has one, by lane; see the module.
        self._workers: dict[str, "asyncio.Task[None]"] = {}
        # Set at start: the league lane's task runs once whether or not it has work.
        self._first_pass = False
        # A job a Retry has made due, with who pressed it and when its next try stood before: a
        # Retry that fails writes its own line and leaves the schedule as it was.
        self._retrying: dict[int, tuple[str, str | None]] = {}
        # What the save worker has saved and Discord is still to be told, in the order of the
        # saves, and the task telling it.
        self._tellings: deque[Callable[[], Awaitable[None]]] = deque()
        self._teller: asyncio.Task[None] | None = None
        # The hold (`hold`): None until the entry point holds the queue, set when released.
        self._hold: asyncio.Event | None = None
        # The channels of the typed answers whose ask waits out the hold, kept apart from the
        # replies held (`Replies`): each is dropped once its ask is saved or refused.
        self._held_turns: set[int] = set()
        # The standstill (`stand_still`): why the queue takes nothing, None while it does; whether
        # the hold in place is the standstill's own, and so is the standstill's to lift; and an
        # event that is set while the queue is not still, for an ask that waits for it to resume.
        self._standstill_reason: str | None = None
        self._still_hold = False
        self._resumed = asyncio.Event()
        self._resumed.set()

    # ------------------------------------------------------------------
    # Registering and asking
    # ------------------------------------------------------------------

    def now(self) -> datetime:
        """The queue's clock: the time a change type's check and writers are to take as "now", so
        that they and the retry schedule never disagree and a test that moves the clock moves
        them all."""
        return self._clock()

    async def job_numbers(self, change_id: int) -> tuple[int | None, int | None]:
        """The number of *change_id*'s first job not done, and of the job the queue is stopped
        at (None where it is not stopped), for a request made with no interaction to
        acknowledge, which says in a channel what the acknowledgement would. The stop is the one
        on the change's own lane, as an acknowledgement names it."""
        async with get_connection(self._db_path) as db:
            steps = await read_steps(db, change_id)
            cursor = await db.execute("SELECT lane FROM queued_changes WHERE id = ?", (change_id,))
            row = await cursor.fetchone()
        first = next((row["id"] for row in steps if row["done_at"] is None), None)
        stopped = await stopped_jobs(
            self._db_path, lane=row["lane"] if row is not None else None, steps_only=True
        )
        return first, (stopped[0][2]["id"] if stopped else None)

    @property
    def types(self) -> tuple[ChangeType, ...]:
        """The change types made known, which a listener reads to tell whether a turn waits in
        a channel (`typed_turns.turn_waiting`)."""
        return tuple(self._types.values())

    def register(self, change_type: ChangeType | Job) -> None:
        """Make *change_type* known, a job as the change type it is kept as (`job_type`). A `SAVE`
        step carrying a `record` is refused: it writes in its own run. So is a step that both ends
        on a fault and is undiscardable: it never stops a lane to be discarded. So is a kind of post
        that would close a circle of kinds waiting for each other, neither of which would ever go
        up."""
        if not isinstance(change_type, ChangeType):
            change_type = job_type(change_type)
        circle = waiting_circle(self._types, change_type)
        if circle:
            raise ValueError(f"kinds of post wait for each other: {', '.join(circle)}")
        for step in change_type.steps.values():
            if step.on_fault is not None and step.undiscardable is not None:
                raise ValueError(
                    f"step {step.name!r} of {change_type.kind!r} ends on a fault and so cannot "
                    "be undiscardable"
                )
            if step.record is not None and step.kind is StepKind.SAVE:
                raise ValueError(
                    f"step {step.name!r} of {change_type.kind!r} is a SAVE and cannot carry a record"
                )
        self._types[change_type.kind] = change_type

    def _type(self, kind: str) -> ChangeType:
        try:
            return self._types[kind]
        except KeyError:
            raise KeyError(f"no change type {kind!r} is registered") from None

    def hold(self) -> None:
        """From now, every `ask` and `ask_after` waits, before its check, until `release()`: the
        entry point's, before the bot connects, so that nothing a member does or Discord reports
        lands on a lane ahead of what the start-up sweep asks. Held already, it stays held."""
        if self._hold is None or self._hold.is_set():
            self._hold = asyncio.Event()

    def release(self) -> None:
        """Let the asks that wait for the hold go ahead, and every ask after them. Harmless where
        the queue is not held or is released already."""
        if self._hold is not None:
            self._hold.set()
        self._signal.set()

    async def stand_still(self, reason: str, *, limit: float) -> bool:
        """Take nothing more until `resume()`, and say whether the lanes have gone quiet: wait up
        to *limit* seconds for the job each lane has in hand, which is never cut off, and False
        where one is still running at the limit. Then the queue is still all the same, and
        `resume()` lets it go on.

        From the call: the dispatcher starts no lane and no lane takes a job; an ask is answered
        as `_stood_against` says, with *reason* for a member's; and the queue is held (`hold`), so
        that what waits for a hold waits for the resume, the start-up's own hold being left in
        place. The asking lock is taken and let go once, so that an ask that was saving when the
        queue stood still has saved and every later one meets the flag under the lock (`_ask`)."""
        self._standstill_reason = reason
        self._resumed.clear()
        held_by_us = self._hold is None or self._hold.is_set()
        self.hold()
        self._still_hold = self._still_hold or held_by_us
        async with self._locks.asking:
            pass
        loop = asyncio.get_running_loop()
        deadline = loop.time() + limit
        while True:
            # Read again each time round: a save that ends meanwhile has more to tell.
            busy = [each for each in (*self._workers.values(), self._teller)
                    if each is not None and not each.done()]
            if not busy:
                return True
            _done, pending = await asyncio.wait(busy, timeout=max(deadline - loop.time(), 0))
            if pending:
                return False

    def restate(self, reason: str) -> None:
        """Give *reason* for every refusal from now on, the queue staying still as it is. For a
        standstill whose cause changes while it lasts (a restore being prepared, then waiting for
        its restart). Does nothing where the queue is not still."""
        if self._standstill_reason is not None:
            self._standstill_reason = reason

    def resume(self) -> None:
        """Take changes again after `stand_still`: the dispatcher is woken, what waited is asked
        and run. Lifts only the hold `stand_still` put in place: the start-up's, still in place
        before the sweep has asked its own, is left to the sweep. Does nothing where the queue is
        not still."""
        if self._standstill_reason is None:
            return
        self._standstill_reason = None
        self._resumed.set()
        if self._still_hold:
            self._still_hold = False
            self.release()
        self._signal.set()

    async def _stood_against(
        self,
        kind: str,
        payload: dict[str, Any],
        *,
        interaction: discord.Interaction | None,
        what: str,
        refusal_what: str | None,
        origin: ChangeOrigin,
    ) -> bool:
        """Answer an ask made while the queue stands still, and say whether that was the end of it.

        A member's request with its interaction, admitted just before the queue stood still, is
        refused with the standstill's reason and recorded: saved, it would be lost at the restart
        and the member left on "thinking…". A typed message is dropped, with a line on the host: it
        is not answered, and the channel is not left waiting. Anything else (an event, the bot's
        own bookkeeping) waits for the resume, and then goes on, its check run again. False where
        the queue is not still, or the ask waited and may go on."""
        reason = self._standstill_reason
        if reason is None:
            return False
        if origin is ChangeOrigin.MEMBER and interaction is not None:
            await refuse(interaction, reason, what=refusal_what or what)
            return True
        declares = self._type(kind).turn_channel
        if declares is not None and declares(payload) is not None:
            log.info("%s was dropped, as the bot stands still: %s", what, reason)
            return True
        await self._resumed.wait()
        return False

    @asynccontextmanager
    async def sweeping(self) -> AsyncIterator[None]:
        """The start-up sweep's own asks are made inside it and pass the hold; leaving it, whether
        the sweep succeeded or raised, releases the hold."""
        token = _in_the_sweep.set(True)
        try:
            yield
        finally:
            _in_the_sweep.reset(token)
            self.release()

    def _holding(self) -> asyncio.Event | None:
        """The hold, where a request made now has to wait for it: the queue is held, not yet
        released, and the request is not the sweep's own."""
        hold = self._hold
        if hold is None or hold.is_set() or _in_the_sweep.get():
            return None
        return hold

    async def wait_out_the_hold(self, interaction: discord.Interaction) -> bool:
        """For a command answered off the queue: wait, where the queue is held, until it is
        released, and say whether it had to. An interaction not yet answered is deferred first,
        as an ask's is (`_out_the_hold`), so that Discord shows "thinking…" and its three seconds
        do not lapse; the command then answers by a follow-up."""
        hold = self._holding()
        if hold is None:
            return False
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True, thinking=True)
        await hold.wait()
        return True

    async def wait_for_release(self, timeout: float) -> bool:
        """Wait up to *timeout* seconds for the hold to end, and say whether the queue is not held
        now. For a press that no view answers yet: a view registered by the start-up may take it
        once the sweep is over (`leaguebot.framework.utils.leftover_press`)."""
        hold = self._holding()
        if hold is None:
            return True
        try:
            await asyncio.wait_for(hold.wait(), timeout)
        except asyncio.TimeoutError:
            return False
        return True

    @asynccontextmanager
    async def _out_the_hold(
        self, kind: str, payload: dict[str, Any], interaction: discord.Interaction | None
    ) -> AsyncIterator[None]:
        """Wait, where the queue is held and the ask is not the sweep's, until it is released, and
        stay inside until the ask is saved or refused. An interaction not yet answered is deferred
        first, privately and with `thinking=True`, so that Discord shows the member "thinking…" for a
        button or a form as for a command, and its three seconds do not lapse; a form opened from a
        slash command takes only that kind of deferral. While it waits, and until the ask is through, the channel of a kind that declares a
        `turn_channel` is a held turn channel (`held_turn_channels`)."""
        hold = self._holding()
        if hold is None:
            yield
            return
        if interaction is not None and not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True, thinking=True)
        declares = self._type(kind).turn_channel
        channel = None if declares is None else declares(payload)
        if channel is not None:
            self._held_turns.add(channel)
        try:
            await hold.wait()
            yield
        finally:
            if channel is not None:
                self._held_turns.discard(channel)

    def held_turn_channels(self) -> frozenset[int]:
        """The channels of the typed answers waiting out the hold, for `turn_waiting`: a second
        message typed there is turned away as at any other time."""
        return frozenset(self._held_turns)

    async def check(
        self, kind: str, payload: dict[str, Any], *, origin: ChangeOrigin = ChangeOrigin.MEMBER
    ) -> Verdict:
        """What *kind*'s check finds of a request carrying *payload* now.

        Always the ask: `change_id` is None, so *kind*'s `fill`, where it has one, is run on
        *payload* first.
        """
        change_type = self._type(kind)
        ctx = CheckContext(payload, self._bot, self._db_path, origin)
        if change_type.fill is not None:
            await change_type.fill(ctx)
        return await change_type.check(ctx)

    async def refused_now(
        self,
        kind: str,
        payload: dict[str, Any],
        *,
        interaction: discord.Interaction,
        what: str,
    ) -> bool:
        """Whether *kind*'s request carrying *payload* is refused now, told to *interaction*'s
        member and written to the log as `ask` would refuse it; nothing is saved either way.

        For a command that offers a panel before it asks: a request the check refuses is refused
        at once, with no panel to press, and one it lets through is asked, and judged again, once
        the panel's act is pressed.

        It does not wait for the start-up hold, as `ask` does: it reads and writes no lane, so it
        cannot disturb the order the hold protects, and the press's ask still waits.
        """
        verdict = await self.check(kind, payload)
        if verdict.kind is VerdictKind.GO:
            return False
        await refuse(
            interaction, _refusal_text(verdict), what=what, detail=verdict.reason or None
        )
        return True

    def _ask_a_save_alone(
        self, kind: str, interaction: discord.Interaction | None
    ) -> None:
        """Raise where *kind* is a post or work on Discord and is asked with an *interaction*: a
        member asks for a save, and its reply speaks of the posts that follow it. Such a job holds
        no reply of its own, which would promise what a Discard takes away, and which a second
        member asking for a post already waiting would take over."""
        change_type = self._types.get(kind)
        if (
            interaction is not None
            and isinstance(change_type, JobType)
            and not isinstance(change_type.job, SaveJob)
        ):
            raise ValueError(
                f"{kind} is not a save, so no member's interaction can ask for it: ask for a "
                f"save whose posts follow it"
            )

    async def ask(
        self,
        kind: str,
        payload: dict[str, Any],
        *,
        interaction: discord.Interaction | None = None,
        actor: Any = None,
        what: str,
        refusal_what: str | None = None,
        origin: ChangeOrigin = ChangeOrigin.MEMBER,
        lent: LentReply | None = None,
    ) -> int | None:
        """Ask for a change: check it, save it, and acknowledge it. Returns its id, or None
        where it was refused or is no longer due.

        A member's request that fails the check, or repeats the last change asked for before it
        has started, is refused at once through *interaction* (the line naming *refusal_what*,
        or *what*) and nothing is saved. Otherwise the change and its opening steps are saved
        in one transaction, the member is told it is under way, and the worker is woken. A fault
        in the save raises to the caller. A fault after the save does not: the change goes ahead,
        so once it is saved its id is returned and the worker woken whatever the acknowledgement
        meets (`_acknowledge_saved`). Pinned by
        `test_a_fault_acknowledging_a_saved_change_still_returns_its_id_and_runs_it`.

        Where the queue is held (`hold`), it waits first, before its check. Where it stands still
        (`stand_still`), it is answered as `_stood_against` says, before the hold and again under
        the asking lock.

        *lent* is a command's own reply (`lend_reply`), for a change of a kind with a
        `tell_origin` to add its note to; a change refused, dropped or not saved is lent nothing.

        A post or work on Discord asked with an interaction raises (`_ask_a_save_alone`).
        """
        self._ask_a_save_alone(kind, interaction)
        while True:
            if await self._stood_against(
                kind, payload, interaction=interaction, what=what, refusal_what=refusal_what,
                origin=origin,
            ):
                return None
            try:
                async with self._out_the_hold(kind, payload, interaction):
                    return await self._ask(
                        kind, payload, interaction=interaction, actor=actor, what=what,
                        refusal_what=refusal_what, origin=origin, lent=lent,
                    )
            except _StoodStill:
                continue

    async def _ask(
        self,
        kind: str,
        payload: dict[str, Any],
        *,
        interaction: discord.Interaction | None = None,
        actor: Any = None,
        what: str,
        refusal_what: str | None = None,
        origin: ChangeOrigin = ChangeOrigin.MEMBER,
        lent: LentReply | None = None,
    ) -> int | None:
        """`ask`, once the hold has let it through."""
        change_type = self._type(kind)
        member = actor if actor is not None else (interaction.user if interaction else None)
        verdict = await self.check(kind, payload, origin=origin)
        if verdict.kind is not VerdictKind.GO:
            if origin is ChangeOrigin.MEMBER and interaction is not None:
                await refuse(
                    interaction,
                    _refusal_text(verdict),
                    what=refusal_what or what,
                    detail=verdict.reason or None,
                )
                return None
            if verdict.kind is VerdictKind.NOT_DUE:
                log.info("%s is no longer due, so it was not asked for: %s", what, verdict.reason)
                return None
            if origin is ChangeOrigin.MEMBER:
                # A member's request refused with no interaction to tell (a paste, say) is not
                # saved either: nobody asked for what the check refuses.
                log.info("%s was refused, so it was not asked for: %s", what,
                         verdict.reply or verdict.reason)
                return None

        alone = _is_save(change_type)
        # A lane's worker passes over this lock to choose its next change, so it cannot pick a
        # change with a chain of steps up before it is acknowledged. The save worker takes its own.
        async with self._locks.asking:
            if self._standstill_reason is not None:
                raise _StoodStill
            lane = change_type.lane(payload)
            async with self._locks.taking_saves:
                async with self._locks.writing, get_connection(self._db_path) as db:
                    await db.execute("BEGIN IMMEDIATE")
                    saved = await self._insert(
                        db, change_type, payload, origin=origin, member=member, what=what,
                        now=self._clock(),
                    )
                    if saved is not None:
                        await db.commit()
                    else:
                        await db.rollback()
                if saved is not None:
                    if lent is not None and lent.held.acknowledged is not None:
                        self._replies.lend(
                            saved[0], change_type, lent.held, lent.held.acknowledged
                        )
                    held = self._hold_reply(saved[0], change_type, payload, interaction)
            if saved is not None and not alone:
                try:
                    await self._acknowledge_saved(
                        saved[0], change_type, payload, held=held, lane=lane,
                        first_job=saved[1],
                    )
                finally:
                    self._signal.set()

        if saved is None:
            await self._refuse_repeat(
                change_type, payload, interaction=interaction, origin=origin,
                what=what, refusal_what=refusal_what,
            )
            return None
        change_id, first_job = saved
        if alone:
            self._signal.set()
            await self._acknowledge_saved(
                change_id, change_type, payload, held=held, lane=lane, first_job=first_job,
            )
        return change_id

    async def _insert(
        self,
        db: aiosqlite.Connection,
        change_type: ChangeType,
        payload: dict[str, Any],
        *,
        origin: ChangeOrigin,
        member: Any,
        what: str,
        now: datetime,
        check_repeat: bool = True,
    ) -> tuple[int, int | None] | None:
        """Write *change_type*'s change and its opening steps on *db*, whose transaction is open:
        its id and the id of its first job, or None where it repeats the last change asked on its
        lane before that has started, which writes nothing. *check_repeat* is false where the
        caller has made that check already, as `ask_after` does before it writes the first of two."""
        if check_repeat and await self._repeats(db, change_type, payload):
            return None
        return await self._write_change(
            db, change_type, payload, origin=origin, actor_id=getattr(member, "id", None),
            actor_name=None if member is None else str(member),
            actor_display=getattr(member, "display_name", None), what=what, now=now,
        )

    async def _write_change(
        self,
        db: aiosqlite.Connection,
        change_type: ChangeType,
        payload: dict[str, Any],
        *,
        origin: ChangeOrigin,
        actor_id: int | None,
        actor_name: str | None,
        actor_display: str | None,
        what: str,
        now: datetime,
        needed_by: int | None = None,
    ) -> tuple[int, int | None]:
        """Write the row of *change_type*'s change and its opening steps on *db*: its id and the id
        of its first job. A post that already waits is not written again: the id of the change
        that waits for it is given, with no job. A save is written with the work on Discord it
        needs first, each a job of the bot's own marked as done for it (*needed_by*), and takes its
        turn once nothing is left for it to wait for.

        *now* is read once by the save that writes, and handed to everything it writes: posts one
        save makes due at once share their due time, so that their places and parts order them."""
        columns = change_type.job_columns(payload, now)
        if needed_by is not None:
            columns = dataclasses.replace(columns, needed_by=needed_by)
        if columns.work is WorkKind.POST and columns.name is not None:
            waiting = await queue_store.waiting_post(db, columns.name)
            if waiting is not None:
                return waiting, None
        change_id = await queue_store.insert_change(
            db, kind=change_type.kind, dedup_key=change_type.key(payload), payload=payload,
            origin=origin, actor_id=actor_id, actor_name=actor_name, actor_display=actor_display,
            what=what, lane=change_type.lane(payload), job=columns,
        )
        first_job: int | None = None
        for position, planned in enumerate(change_type.opening_steps(payload)):
            job_id = await queue_store.insert_job(
                db, change_id, position, planned.name, planned.payload
            )
            if first_job is None:
                first_job = job_id
        if columns.work is WorkKind.SAVE:
            for work in first_work_of(change_type, payload):
                await self._write_change(
                    db, self._type(work.do.kind), work.do.payload, origin=ChangeOrigin.BOT,
                    actor_id=actor_id, actor_name=actor_name, actor_display=actor_display,
                    what=work.do.what, now=now, needed_by=change_id,
                )
            await queue_store.give_turns(db)
        return change_id, first_job

    async def _repeats(
        self, db: aiosqlite.Connection, change_type: ChangeType, payload: dict[str, Any]
    ) -> bool:
        """Whether *change_type*'s change repeats the last asked on its lane, not yet started.

        A bookkeeping change (`ChangeType.bookkeeping`) is not "asked for after" anything: the bot
        notes it between two identical requests of a member, which must still be one request. Nor
        is a post or work on Discord, the bot's own too.
        """
        skipped = sorted(kind for kind, known in self._types.items() if known.bookkeeping)
        cursor = await db.execute(
            "SELECT dedup_key, state FROM queued_changes WHERE lane = ? "
            f"AND kind NOT IN ({', '.join('?' * len(skipped))}) "
            "AND work NOT IN ('POST', 'DISCORD') ORDER BY id DESC LIMIT 1",
            (change_type.lane(payload), *skipped),
        )
        last = await cursor.fetchone()
        return (
            not change_type.repeatable
            and last is not None
            and last["dedup_key"] == change_type.key(payload)
            and last["state"] == ChangeState.QUEUED.value
        )

    async def _refuse_repeat(
        self,
        change_type: ChangeType,
        payload: dict[str, Any],
        *,
        interaction: discord.Interaction | None,
        origin: ChangeOrigin,
        what: str,
        refusal_what: str | None,
    ) -> None:
        """Say that a request repeats a change not yet started, and was not asked for again."""
        reason = (
            f"{change_type.doing(payload)} has already been asked for and has not started "
            f"yet, so it was not asked for again."
        )
        if interaction is not None and origin is ChangeOrigin.MEMBER:
            await refuse(interaction, f"⚠️ {reason}", what=refusal_what or what)
        else:
            log.info("%s was not asked for again: %s", what, reason)

    def _hold_reply(
        self,
        change_id: int,
        change_type: ChangeType,
        payload: dict[str, Any],
        interaction: discord.Interaction | None,
    ) -> Held | None:
        """Hold the reply of a change just saved, before its worker can choose it: the member's
        *interaction*, which is then to be acknowledged (`_acknowledge_saved`), or else the reply
        kept for a change of its kind and key. Gives what is to be acknowledged."""
        if interaction is None:
            self._replies.adopt_kept(change_id, change_type.kind, change_type.key(payload))
            return None
        return self._replies.expect(change_id, interaction)

    async def _acknowledge_saved(
        self,
        change_id: int,
        change_type: ChangeType,
        payload: dict[str, Any],
        *,
        held: Held | None,
        lane: str,
        first_job: int | None,
    ) -> None:
        """Acknowledge the change just saved through the reply *held* for it, where it has one.

        The change is saved, so nothing here raises to the request, as `Replies.acknowledge` holds
        for the answer itself: a fault is logged on the host with its traceback and the change goes
        ahead. A fault looking up whether its lane is stopped still answers the member, without
        naming the stop, which the stop notice and the log channel already carry. The queue's own
        telling of a change's outcome never fails the change.
        """
        if held is None:
            return
        try:
            try:
                # A job waits behind no stopped change with a chain of steps, so none is named.
                stopped = [] if isinstance(change_type, JobType) else await stopped_jobs(
                    self._db_path, lane=lane, steps_only=True
                )
            except Exception:  # noqa: BLE001 — the change is saved and goes ahead whatever this does
                log.error(
                    "could not tell whether the queue is stopped ahead of change %s; it is "
                    "acknowledged without saying so", change_id, exc_info=True,
                )
                stopped = []
            await self._replies.acknowledge(
                change_id, change_type, payload, held,
                first_job=first_job, stopped_at=stopped[0][2]["id"] if stopped else None,
                lane=lane, overtaking=change_type.overtakes_a_stop,
            )
        except Exception:  # noqa: BLE001 — the change is saved and goes ahead whatever this does
            log.error(
                "could not acknowledge change %s; it goes ahead all the same", change_id,
                exc_info=True,
            )
        finally:
            # Whatever happened, nothing is left waiting for the acknowledgement.
            self._replies.settle(change_id, held)

    async def ask_after(
        self,
        ahead: "Ahead",
        kind: str,
        payload: dict[str, Any],
        *,
        interaction: discord.Interaction | None = None,
        actor: Any = None,
        what: str,
        refusal_what: str | None = None,
        origin: ChangeOrigin = ChangeOrigin.MEMBER,
    ) -> int | None:
        """Ask for the change *kind* with another, *ahead*, to be carried out before it: the
        request is checked as `ask` checks it, and, where it passes, the two are saved in one
        transaction, *ahead* first. Returns the id of *kind*'s change, or None where it was
        refused, repeats one not yet started, or is no longer due, when neither is saved.

        An approval's take-down of its review is asked so (core specification [COR-REV-058]): the
        review comes down ahead of the approval's jobs, but only for an approval
        the queue accepts, and a request it refuses leaves the review standing. Asking the
        take-down first and taking it back on a refusal would leave it queued, and carried out, if
        the bot stopped or the ask raised between the two; one save cannot. Only *kind*'s change
        is acknowledged. *ahead* is dropped, and *kind* asked alone, where *ahead* repeats a
        change not yet started or is no longer due.

        *ahead* names no member where it is the bot's (`ChangeOrigin.BOT`), as that take-down is,
        and names the member who asked *kind* where it is a member's (`ChangeOrigin.MEMBER`): a
        change a member's press saves ahead of the one it asks is the member's own, as that one is.

        Where the queue is held (`hold`), it waits first, before its check. Where it stands still
        (`stand_still`), it is answered as `_stood_against` says, before the hold and again under
        the asking lock.
        """
        self._ask_a_save_alone(kind, interaction)
        while True:
            if await self._stood_against(
                kind, payload, interaction=interaction, what=what, refusal_what=refusal_what,
                origin=origin,
            ):
                return None
            try:
                async with self._out_the_hold(kind, payload, interaction):
                    return await self._ask_after(
                        ahead, kind, payload, interaction=interaction, actor=actor, what=what,
                        refusal_what=refusal_what, origin=origin,
                    )
            except _StoodStill:
                continue

    async def _ask_after(
        self,
        ahead: "Ahead",
        kind: str,
        payload: dict[str, Any],
        *,
        interaction: discord.Interaction | None = None,
        actor: Any = None,
        what: str,
        refusal_what: str | None = None,
        origin: ChangeOrigin = ChangeOrigin.MEMBER,
    ) -> int | None:
        """`ask_after`, once the hold has let it through."""
        change_type = self._type(kind)
        ahead_type = self._type(ahead.kind)
        member = actor if actor is not None else (interaction.user if interaction else None)
        verdict = await self.check(kind, payload, origin=origin)
        if verdict.kind is not VerdictKind.GO:
            return await self._ask(
                kind, payload, interaction=interaction, actor=actor, what=what,
                refusal_what=refusal_what, origin=origin,
            )
        ahead_due = (
            await self.check(ahead.kind, ahead.payload, origin=ahead.origin)
        ).kind is VerdictKind.GO

        alone = _is_save(change_type)
        async with self._locks.asking:
            if self._standstill_reason is not None:
                raise _StoodStill
            lane = change_type.lane(payload)
            async with self._locks.taking_saves:
                async with self._locks.writing, get_connection(self._db_path) as db:
                    await db.execute("BEGIN IMMEDIATE")
                    first = saved = None
                    now = self._clock()
                    # The change asked for is checked for a repeat first, for what is written
                    # ahead of it would otherwise be the last change on its lane.
                    if not await self._repeats(db, change_type, payload):
                        if ahead_due:
                            first = await self._insert(
                                db, ahead_type, ahead.payload, origin=ahead.origin,
                                member=member if ahead.origin is ChangeOrigin.MEMBER else None,
                                what=ahead.what, now=now,
                            )
                        saved = await self._insert(
                            db, change_type, payload, origin=origin, member=member, what=what,
                            now=now, check_repeat=False,
                        )
                    if saved is not None:
                        await db.commit()
                    else:
                        await db.rollback()
                if saved is not None:
                    if first is not None:
                        self._hold_reply(first[0], ahead_type, ahead.payload, None)
                    held = self._hold_reply(saved[0], change_type, payload, interaction)
            if saved is not None and not alone:
                try:
                    await self._acknowledge_saved(
                        saved[0], change_type, payload, held=held, lane=lane,
                        first_job=saved[1],
                    )
                finally:
                    self._signal.set()

        if saved is None:
            await self._refuse_repeat(
                change_type, payload, interaction=interaction, origin=origin,
                what=what, refusal_what=refusal_what,
            )
            return None
        change_id, first_job = saved
        if alone:
            self._signal.set()
            await self._acknowledge_saved(
                change_id, change_type, payload, held=held, lane=lane, first_job=first_job,
            )
        return change_id

    def lend_reply(self, interaction: discord.Interaction) -> LentReply:
        """The reply a command is about to send through *interaction*, which it has deferred, to
        lend to a change it asks (`ask`) and to send with `send_lent` (`Replies.lend_reply`)."""
        return self._replies.lend_reply(interaction)

    async def send_lent(self, reply: LentReply, text: str) -> None:
        """Send *text* as the *reply* lent (`Replies.send_lent`)."""
        await self._replies.send_lent(reply, text)

    def keep_reply(self, change_id: int, kind: str, key: str) -> None:
        """Keep the reply of change *change_id* for the later change of *kind* whose key is *key*
        (`Replies.keep`)."""
        self._replies.keep(change_id, kind, key)

    # ------------------------------------------------------------------
    # The worker
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start the worker, once: a second call does nothing.

        A change a stop cut off, with no job failed, carries on as it was. A job that was stopped
        on a failure is tried at once (`_try_stopped_jobs_at_once`). Every log line saved and never
        tried, which the stop came between the save and the delivery of, is delivered, with no
        interaction to tell if it fails. Any stop notice not saved is posted again, and the view of
        its buttons is registered, so that a notice posted before the restart still works.
        """
        if self._task is not None and not self._task.done():
            return
        self._bot.add_view(QueueStopView(self))
        await self._try_stopped_jobs_at_once()
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT id FROM pending_messages WHERE failure_reason = '' ORDER BY id"
            )
            never_tried = [row["id"] for row in await cursor.fetchall()]
        await self._router.deliver_queued(never_tried)
        await self._notices.keep_up()
        self._first_pass = True
        self._task = asyncio.create_task(self._work(), name="change-queue")
        self._task.add_done_callback(self._worker_ended)

    async def _try_stopped_jobs_at_once(self) -> None:
        """Make every stopped job due now, in one save, so that the start tries each again. A
        job whose conversation has ended is set back by `_choose`, which makes no try of it."""
        stopped = await stopped_jobs(self._db_path)
        if not stopped:
            return
        now = self._clock()
        async with self._locks.writing, get_connection(self._db_path) as db:
            for _change, _steps, job in stopped:
                await queue_store.set_next_try(db, job["id"], at=now)
            await db.commit()

    async def _name_job(
        self, change: aiosqlite.Row, row: aiosqlite.Row, ctx: StepContext
    ) -> str:
        """What the job *row* is doing, as a line names it: its step's `describe`, or the
        change's own words where there is none, or it cannot be had: the queue's own telling of a
        change's outcome never fails the change."""
        change_type = self._types.get(change["kind"])
        step = None if change_type is None else change_type.steps.get(row["name"])
        if step is None or step.describe is None:
            return str(change["what"])
        try:
            return await step.describe(ctx)
        except Exception:  # noqa: BLE001 — the line goes ahead naming the change
            log.error("could not describe job %r of %s", row["name"], change["what"],
                      exc_info=True)
            return str(change["what"])

    async def _name_stopped(
        self, change: aiosqlite.Row, steps: list[aiosqlite.Row], job: aiosqlite.Row
    ) -> str:
        """What the job *job* the queue is stopped at is doing, as a line names it
        (`_name_job`)."""
        return await self._name_job(change, job, self._step_context(change, steps, job))

    def _step_context(
        self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row], row: aiosqlite.Row
    ) -> StepContext:
        return StepContext(
            **self._context_fields(change, step_rows),
            step_name=row["name"],
            step_payload=json.loads(row["payload"]),
            tries=row["tries"],
            kept=json.loads(row["result"]) if row["result"] else None,
            reply_updatable=self._replies.updatable(change) is not None,
            now=self.now(),
        )

    def forget_held(self) -> None:
        """Drop every interaction held to update, what is still to be told of the saves made, the
        telling under way with it, and what is remembered of stopped jobs (when each notice was
        tried, and each Retry made), with the bugs the comparison of posts and the wake-up have met, for a
        pack or a factory reset, which delete the changes they belong to. A factory reset gives the changes' ids out again, so a telling left to run
        would write the old league's outcome into the new one's reply."""
        self._tellings.clear()
        if self._teller is not None:
            self._teller.cancel()
            self._teller = None
        self._replies.forget()
        self._notices.forget()
        self._retrying.clear()
        self._comparer.forget()
        self.wake_up.forget()

    async def stop(self) -> None:
        """Stop the dispatcher, every lane's task and the telling of what was saved, leaving any
        change where it stood for the next start, which delivers the lines never tried."""
        task, self._task = self._task, None
        teller, self._teller = self._teller, None
        self._tellings.clear()
        tasks = [each for each in (task, teller) if each is not None]
        tasks += self._workers.values()
        for each in tasks:
            each.cancel()
        for each in tasks:
            try:
                await each
            except asyncio.CancelledError:
                pass
        self._workers.clear()

    @staticmethod
    def _worker_ended(task: "asyncio.Task[None]") -> None:
        if not task.cancelled() and (error := task.exception()) is not None:
            log.error("the change queue's worker stopped on a fault", exc_info=error)

    async def _work(self) -> None:
        """The dispatcher: start the lanes' tasks, then sleep until woken or until the earliest
        retry is due."""
        while True:
            self._signal.clear()
            try:
                await self._dispatch()
            except Exception:  # noqa: BLE001 — a fault outside any change must not end the queue
                log.error("the change queue's dispatcher met a fault and carries on",
                          exc_info=True)
                await asyncio.sleep(WORKER_PAUSE_AFTER_FAULT)
                continue
            # The wait is built only once the time to the next try is known, so a cancel while
            # that is read drops no coroutine unawaited.
            wait = await self._seconds_to_next_try()
            try:
                await asyncio.wait_for(self._signal.wait(), wait)
            except asyncio.TimeoutError:
                pass

    async def _dispatch(self) -> None:
        """Start a task for each lane that has something to do and none: a conversation's while
        fewer than `CONVERSATION_LANES_AT_ONCE` have one, the oldest change first, and every other
        lane's always. A lane has something to do where its head or its job can run now, or a stop
        notice of its own is due to be posted or no longer says how things are. While the queue
        stands still, none."""
        if self._standstill_reason is not None:
            return
        await self._ask_what_fell_due()
        async with get_connection(self._db_path) as db:
            heads = await self._order.runnable(db, None)
            jobs = await self._order.next_jobs(db)
        wanted = [change["lane"] for change, _job in heads]
        wanted += [worker_of(change) for change in jobs]
        for change, _steps, job in await self._notices.missing():
            if self._notices.due(job) <= self._clock():
                wanted.append(change["lane"])
        wanted += await self._notices.stale_lanes()
        if self._first_pass:
            self._first_pass = False
            wanted.insert(0, LEAGUE_LANE)
        conversations = sum(1 for lane in self._workers if _is_conversation(lane))
        for lane in dict.fromkeys(sorted(wanted, key=lambda each: each not in ALWAYS_RUN_LANES)):
            if lane in self._workers:
                continue
            if _is_conversation(lane):
                if conversations >= CONVERSATION_LANES_AT_ONCE:
                    continue
                conversations += 1
            self._start_lane(lane)

    def _start_lane(self, lane: str) -> None:
        if self._standstill_reason is not None:
            return
        task = asyncio.create_task(self._work_lane(lane), name=f"change-queue:{lane}")
        self._workers[lane] = task
        task.add_done_callback(lambda ended: self._lane_ended(lane, ended))

    def _lane_ended(self, lane: str, task: "asyncio.Task[None]") -> None:
        """A lane's task is done: free its slot and wake the dispatcher, which may start the lane
        again or a lane that waited for the slot."""
        if self._workers.get(lane) is task:
            del self._workers[lane]
        if not task.cancelled() and (error := task.exception()) is not None:
            log.error("the change queue's worker of lane %s stopped on a fault", lane,
                      exc_info=error)
        self._signal.set()

    async def _work_lane(self, lane: str) -> None:
        """Carry out what can run on *lane*; a fault outside any change pauses this lane alone,
        and it looks again after. The save worker waits for nothing it tells Discord."""
        _OFF_THE_WORKER.set(lane == SAVES)
        while True:
            try:
                await self.run_until_idle(lane=lane)
                return
            except Exception:  # noqa: BLE001 — a fault outside any change must not end the lane
                log.error("the change queue's worker of lane %s met a fault and carries on",
                          lane, exc_info=True)
                await asyncio.sleep(WORKER_PAUSE_AFTER_FAULT)

    async def _tell_off_worker(self, telling: Callable[[], Awaitable[None]]) -> None:
        """Carry out *telling*, what the log channel and a member are told of a change already
        saved: at once, save on the save worker, which takes the next save without waiting for it,
        as Discord never holds up anybody else's save. The dispatcher is then woken for what the
        save asked for, and the tellings go out one at a time in the order of the saves."""
        if not _OFF_THE_WORKER.get():
            await telling()
            return
        self._signal.set()
        self._tellings.append(telling)
        self._start_teller()

    def _start_teller(self) -> None:
        if not self._tellings or (self._teller is not None and not self._teller.done()):
            return
        self._teller = start_background(self._tell_in_turn(), name="change-queue:telling")
        # One telling that raises ends the task, which the helper logs; the rest still go.
        self._teller.add_done_callback(
            lambda ended: None if ended.cancelled() else self._start_teller())

    async def _tell_in_turn(self) -> None:
        _OFF_THE_WORKER.set(False)
        while self._tellings:
            await self._tellings.popleft()()

    async def _seconds_to_next_try(self) -> float | None:
        """How long until the earliest stopped job is due for a try, or the earliest stop notice
        that has not landed is due to be posted again; None where nothing waits.

        A job or notice on a lane that has a task already, or on a conversation's while every
        conversation slot is taken, is left out: the task ending wakes the dispatcher, so waiting
        for a time that has passed would spin. None while the queue stands still: nothing is tried
        until it resumes, which wakes the dispatcher.
        """
        if self._standstill_reason is not None:
            return None
        conversations = sum(1 for lane in self._workers if _is_conversation(lane))

        def _counts(lane: str) -> bool:
            if lane in self._workers:
                return False
            return not _is_conversation(lane) or conversations < CONVERSATION_LANES_AT_ONCE

        async with get_connection(self._db_path) as db:
            tries = await self._order.tries_due(db)
        times = [due for worker, due in tries if _counts(worker)]
        times += [
            self._notices.due(job) for change, _steps, job in
            await self._notices.missing() if _counts(change["lane"])
        ]
        if self._next_due is not None:
            times.append(self._next_due)
        if not times:
            return None
        return max((min(times) - self._clock()).total_seconds(), 0.05)

    async def _ask_what_fell_due(self) -> bool:
        """Where something has fallen due and is not marked, ask for the save that marks it, and
        say whether it was asked; note when something next falls due.

        Nothing is marked while the queue stands still, so that a copy taken then holds no mark
        of what it did not carry out, nor while it is held, so that nothing lands on a lane ahead
        of what the start-up sweep asks. While the marking save is still to be done there is
        nothing to wake for: its end wakes the dispatcher."""
        self._next_due = None
        if self._marking_barred():
            return False
        async with get_connection(self._db_path) as db:
            if await queue_store.unfinished_save(db, MARK):
                return False
            due = await self.wake_up.next_due(db)
        now = self._clock()
        if due is None or due > now:
            self._next_due = due
            return False
        # Not `asking`, which is held while Discord takes an acknowledgement: this is a save, and
        # the dispatcher waits here before it starts any lane.
        async with (
            self._locks.taking_saves, self._locks.writing, get_connection(self._db_path) as db,
        ):
            # Read again: the queue may have been stood still while the locks were waited for.
            if self._marking_barred():
                return False
            await db.execute("BEGIN IMMEDIATE")
            if await queue_store.unfinished_save(db, MARK):
                await db.rollback()
                return False
            await self._write_change(
                db, self._type(MARK), {}, origin=ChangeOrigin.BOT, actor_id=None,
                actor_name=None, actor_display=None,
                what=self._type(MARK).doing({}), now=now,
            )
            await db.commit()
        return True

    def _marking_barred(self) -> bool:
        """Whether nothing may be marked as due: the queue stands still, or is held."""
        hold = self._hold
        return self._standstill_reason is not None or (hold is not None and not hold.is_set())

    async def compare_all(self) -> None:
        """Ask for the comparison of every post with what should be up, as a save of the bot's
        own, which the start-up sweep asks after its last step. Where one still waits to be done,
        none is added.

        In the same save, the discarded moments of each kind of step that a start brings back
        (`again_at_start`) are forgotten, so that they fall due again."""
        async with (
            self._locks.taking_saves, self._locks.writing, get_connection(self._db_path) as db,
        ):
            await db.execute("BEGIN IMMEDIATE")
            for step in self.post_register.steps.values():
                if step.again_at_start:
                    await step_store.forget_discarded_of(db, step.kind)
            if await queue_store.unfinished_save(db, COMPARE):
                await db.commit()
                self._signal.set()
                return
            await self._write_change(
                db, self._type(COMPARE), {}, origin=ChangeOrigin.BOT, actor_id=None,
                actor_name=None, actor_display=None,
                what=self._type(COMPARE).doing({}), now=self._clock(),
            )
            await db.commit()
        self._signal.set()

    async def run_until_idle(self, *, steps: int | None = None, lane: str | None = None) -> None:
        """Carry out what can run now, in order: until nothing can, or *steps* steps are done.

        On *lane*, that lane alone, holding its lock for the length of the drain, as a lane's task
        does. Without one, every lane, serially: the head asked first goes first, each taking its
        lane's lock as it runs, which is the tests' runner.
        """
        if lane is not None:
            async with self._locks.working(lane):
                if await self._drain(lane, steps) and self._standstill_reason is None:
                    await self._notices.keep_up(lane)
            return
        done = 0
        await self._ask_what_fell_due()
        while True:
            head = await self._next_lane()
            if head is None:
                # What was just done may itself have made something due.
                if await self._ask_what_fell_due():
                    continue
                # The dispatcher beside this drain may have asked for the mark since the queue was
                # read: it is work that can run now, unless it waits for a try.
                if await self._next_lane() is not None:
                    continue
                break
            async with self._locks.working(head):
                progress = await self._advance(head)
            if progress:
                done += 1
                if steps is not None and done >= steps:
                    return
        for each in sorted({change["lane"] for change, _s, _j in
                            await stopped_jobs(self._db_path)}):
            async with self._locks.working(each):
                await self._notices.keep_up(each)

    async def _drain(self, lane: str, steps: int | None) -> bool:
        """Do the work of *lane*, its lock held: False where *steps* were done first."""
        done = 0
        while True:
            progress = await self._advance(lane)
            if progress is None:
                return True
            if progress:
                done += 1
                if steps is not None and done >= steps:
                    return False

    async def _next_lane(self) -> str | None:
        """The lane of the change to work on next, across lanes; None where nothing can run."""
        async with self._locks.asking, get_connection(self._db_path) as db:
            change = await self._choose(db)
        return None if change is None else worker_of(change)

    async def _advance(self, lane: str) -> bool | None:
        """Do the next unit of work on *lane*, its lock held: start a change, run a job, or finish
        a change.

        Returns True where a job was done, False for other progress, and None where nothing
        can run now.
        """
        async with self._locks.choosing(lane), get_connection(self._db_path) as db:
            change = await self._choose(db, lane)
            if change is None:
                return None
            self._locks.take_in_hand(lane, change["id"])
            try:
                step_rows = await read_steps(db, change["id"])
            except BaseException:
                self._locks.let_go(lane)
                raise
        try:
            return await self._carry_out(change, step_rows)
        finally:
            self._locks.let_go(lane)

    async def _carry_out(
        self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row]
    ) -> bool:
        """Carry out the unit of work on *change*, which `_advance` has chosen."""
        pending = next((row for row in step_rows if row["done_at"] is None), None)
        change_type = self._types.get(change["kind"])
        if change_type is None:
            unknown = KeyError(f"no change type {change['kind']!r} is registered")
            log.error("%s (change %s) cannot be carried out", change["what"], change["id"],
                      exc_info=unknown)
            await self._stop(change, pending, unknown)
            return False
        work = WorkKind(change["work"])
        if change["state"] == ChangeState.QUEUED.value:
            if work is WorkKind.STEPS:
                return await self._start(change, change_type, pending)
            # A save is checked in its own transaction, and a post or work on Discord has no
            # check to make before it starts.
            if work is not WorkKind.SAVE and pending is not None and not await self._take(change):
                return False
        if pending is None:
            await self._finish(change, step_rows)
            return False
        return await self._run_step(change, change_type, step_rows, pending)

    async def _take(self, change: aiosqlite.Row) -> bool:
        """Mark a post or work on Discord as running, so that a request for the same post made
        from now adds another; False where it was ended or removed meanwhile."""
        async with self._locks.writing, get_connection(self._db_path) as db:
            started = await queue_store.start_change(db, change["id"], overtaking=False)
            await db.commit()
        return started

    async def _choose(
        self, db: aiosqlite.Connection, lane: str | None = None
    ) -> aiosqlite.Row | None:
        """What to work on next on *lane*, its change with a chain of steps before its job
        (`QueueOrder.next_in_queue`), or across lanes, the one asked first. None while the queue
        stands still (`stand_still`)."""
        if self._standstill_reason is not None:
            return None
        change = await self._choose_change(db, lane)
        if lane == SAVES:
            return await self._order.next_save(db)
        if lane is not None:
            return change or await self._order.next_in_queue(db, lane)
        found = [change, *await self._order.next_jobs(db)]
        return min(
            (each for each in found if each is not None), key=lambda each: each["id"],
            default=None,
        )

    async def _choose_change(
        self, db: aiosqlite.Connection, lane: str | None
    ) -> aiosqlite.Row | None:
        """The change with a chain of steps to work on next, in strict order within each lane, on
        *lane* or across lanes.

        A lane whose head's next job is stopped and not yet due (its `next_try_at` in the future,
        or none left) is not runnable and holds only itself, save for a queued change behind it
        that overtakes a stop (`QueueOrder.heads`), which is taken instead; the stopped head stays
        stopped and nothing else on the lane runs meanwhile. Of the runnable lanes' heads the one
        asked first, the lowest id, is taken, so that one runner carrying out one change at a time
        is deterministic.
        """
        for change, job in await self._order.runnable(db, lane):
            if (
                job is not None and job["failing_since"] is not None
                and job["id"] not in self._retrying and await self._conversation_over(db, change)
            ):
                # Due for a try of its own, but its conversation has ended: no try is made, so
                # that it cannot post into a conversation the league has taken down. It waits
                # for Retry or Discard.
                async with self._locks.writing:
                    await queue_store.stop_trying(db, job["id"])
                    await db.commit()
                continue
            return change
        return None

    async def _conversation_over(self, db: aiosqlite.Connection, change: aiosqlite.Row) -> bool:
        """Whether the conversation *change* belongs to has ended, read on *db*; False for a
        change of no conversation."""
        change_type = self._types.get(change["kind"])
        if change_type is None or change_type.conversation_open is None:
            return False
        return not await change_type.conversation_open(db, json.loads(change["payload"]))

    # ------------------------------------------------------------------
    # Starting a change: the second check
    # ------------------------------------------------------------------

    async def _start(
        self, change: aiosqlite.Row, change_type: ChangeType, pending: aiosqlite.Row | None
    ) -> bool:
        """Run the second check of a change not yet started, and act on what it finds.

        A member's change refused is refused, and the queue goes on; a bot change no longer due is
        dropped. A bot change refused, or a check that raises, stops the queue on the change, at
        its first job not done, and the check runs again at each try. A member's change whose type
        has `on_check_fault` is instead ended, as a failure, and the queue goes on.
        """
        try:
            verdict = await change_type.check(
                CheckContext(
                    json.loads(change["payload"]),
                    self._bot,
                    self._db_path,
                    ChangeOrigin(change["origin"]),
                    change["id"],
                )
            )
        except Exception as error:  # noqa: BLE001 — a check that raises stops the queue
            log.log(self._failure_level(pending), "the check of %s raised (change %s)",
                    change["what"], change["id"], exc_info=error)
            if not await self._end_on_check_fault(change, change_type, pending, error):
                await self._stop(change, pending, error)
            return False
        if verdict.kind is VerdictKind.GO:
            await self._go(change, pending, overtaking=change_type.overtakes_a_stop)
            return False

        if change_type.conversation_open is not None:
            async with self._locks.asking, get_connection(self._db_path) as db:
                over = await self._conversation_over(db, change)
            if over:
                # The change belongs to a conversation the league has ended, which is why its
                # check fails: a turn that has not started is no longer due, as one that has is
                # (R4), not a refusal with a line of its own in the log channel.
                await self._drop_ended(change, pending, verdict)
                return False

        await self._turn_away(change, verdict, pending)
        return False

    async def _turn_away(
        self, change: aiosqlite.Row, verdict: Verdict, pending: aiosqlite.Row | None
    ) -> None:
        """Act on a check that is not GO as a change comes up: a member's is refused, the bot's
        dropped where it is no longer due, and otherwise stopped, to be tried again."""
        if change["origin"] == ChangeOrigin.MEMBER.value:
            await self._refuse(change, verdict, pending)
        elif verdict.kind is VerdictKind.NOT_DUE:
            await self._drop(change, verdict.reason, pending, line=verdict.line)
        else:
            await self._stop(change, pending, ChangeRefused(verdict.reason or verdict.reply))

    async def _end_on_check_fault(
        self, change: aiosqlite.Row, change_type: ChangeType, pending: aiosqlite.Row | None,
        error: Exception,
    ) -> bool:
        """End a member's change whose check raised as it started, where its type says to: REFUSED,
        in one save with the failure line (and the line clearing a stop it had, if any), the
        acknowledgement then updated with the reply `on_check_fault` forms. False, and nothing
        done, where the change is not a member's, its type has no hook, or the hook raises. A hook
        that raises stops the lane, on the check's own fault."""
        hook = change_type.on_check_fault
        if hook is None or change["origin"] != ChangeOrigin.MEMBER.value:
            return False
        try:
            reply = hook(change["what"], json.loads(change["payload"]), error)
        except Exception as hook_error:  # noqa: BLE001 — a hook that raises stops the queue
            log.log(self._failure_level(pending), "the check-fault hook of %s raised (change %s)",
                    change["what"], change["id"], exc_info=hook_error)
            return False
        lines = [failure_line(change["what"], self._named(change), error)]
        cleared = self._cleared(change, pending, "its request failed at its check")
        if cleared is not None:
            lines.append(cleared)
        ids = await self._end(change, ChangeState.REFUSED, *lines)
        await self._tell_ended(change, ids, reply, pending=pending)
        return True

    async def _go(
        self, change: aiosqlite.Row, pending: aiosqlite.Row | None, *, overtaking: bool = False
    ) -> None:
        """Start the change whose check has passed.

        Where the check had stopped the queue (the change's first job carries a stop), passing
        clears that stop, in the same save as the start: the job's tries, failing_since,
        last_failure and next_try_at are reset, so that a failure of the job itself is a first
        failure with a notice of its own and the whole schedule, and the line saying job #N went
        through is written. The notice's buttons come off once the save is made.

        *overtaking* marks the change RUNNING with `overtook_a_stop` set, so it can run beside a
        lane's own stopped head, itself RUNNING and stopped, without tripping the one-RUNNING-
        per-lane rule that holds between every other pair of changes on a lane
        (`queued_changes_one_running`).
        """
        stopped = pending is not None and pending["failing_since"] is not None
        ids: list[int] = []
        async with self._locks.writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                started = await queue_store.start_change(db, change["id"], overtaking=overtaking)
                if started and stopped and pending is not None:
                    await queue_store.start_tries_afresh(db, pending["id"])
                    await stop_notice_store.forget(
                        db, stop_notice_store.job_notice(pending["id"])
                    )
                    line_id = await self._router.queue_log_on(
                        db, went_through_line(
                            pending["id"], change["what"], change["lane"],
                            holds_up=self._notices.holds_up(change),
                        )
                    )
                    if line_id is not None:
                        ids.append(line_id)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        if not started:
            log.warning(
                "change %s was ended or removed while its check ran, so it did not start",
                change["id"],
            )
            return
        if stopped and pending is not None:
            self._retrying.pop(pending["id"], None)
            stopped_job = pending

            async def _told() -> None:
                await self._router.deliver_queued(
                    ids, interaction=self._replies.answerable(change))
                await self._notices.strip(stopped_job)

            await self._tell_off_worker(_told)

    async def _refuse(
        self, change: aiosqlite.Row, verdict: Verdict, pending: aiosqlite.Row | None = None
    ) -> None:
        """Refuse a member's change that fails its check as it starts: the acknowledgement is
        updated with the refusal's reply, and the line is saved with the mark.

        Where the check had stopped the queue on the change, the refusal clears the stop: a line
        says so, saved with the refusal, and the stop notice loses its buttons. The change type's
        `on_refused` is asked first, and the follow-ons it returns are saved with the refusal, so
        that the two commit together or not at all. A hook that raises stops the lane, on the
        hook's fault.
        """
        reply = _refusal_text(verdict)
        follow_ons: tuple[FollowOn, ...] = ()
        on_refused = self._types[change["kind"]].on_refused
        if on_refused is not None:
            try:
                follow_ons = on_refused(
                    RefusedContext(
                        json.loads(change["payload"]),
                        reply,
                        verdict.reason,
                        change["actor_id"],
                        change["what"],
                        self._replies.updatable(change) is not None,
                    )
                )
            except Exception as error:  # noqa: BLE001 — a hook that raises stops the queue
                log.log(self._failure_level(pending), "the refusal hook of %s raised (change %s)",
                        change["what"], change["id"], exc_info=error)
                await self._stop(change, pending, error)
                return
        named = self._named(change)
        lines = [
            refusal_line(
                named, change["what"], reply_reason(reply), detail=verdict.reason or None
            )
        ]
        cleared = self._cleared(
            change, pending, "its request was refused at its check"
        )
        if cleared is not None:
            lines.append(cleared)
        ids = await self._end(change, ChangeState.REFUSED, *lines, follow_ons=follow_ons)
        await self._tell_ended(change, ids, reply, pending=pending)

    async def _drop(
        self, change: aiosqlite.Row, reason: str, pending: aiosqlite.Row | None = None,
        *, line: str = "",
    ) -> None:
        """Drop a bot change that is no longer due: the host's log says so, and the log channel
        where the check gave a *line* for it, written in the save that ends the change.

        Where the check had stopped the queue on the change, the drop clears the stop: a line
        in the log channel says so, and the stop notice loses its buttons.
        """
        cleared = self._cleared(change, pending, "it is no longer due, so it was dropped")
        ids = await self._end(
            change, ChangeState.DROPPED,
            *([line] if line else []), *([cleared] if cleared is not None else []),
        )
        log.info("%s is no longer due, so it was dropped: %s", change["what"], reason)
        await self._tell_ended(change, ids, None, pending=pending)

    async def _drop_ended(
        self, change: aiosqlite.Row, pending: aiosqlite.Row | None, verdict: Verdict
    ) -> None:
        """Drop a change not yet started whose conversation the league has ended: a line in the log
        channel says it is no longer due, naming the job it would have begun with, and a stop at
        that job is cleared in the same save. A press whose acknowledgement is still held is
        told what its check said, as a refusal tells it, so that it is never left saying it is
        under way."""
        job_id = change["id"] if pending is None else pending["id"]
        lines = [conversation_ended_line(job_id, change["what"])]
        cleared = self._cleared(change, pending, "its conversation was ended, so it was dropped")
        if cleared is not None:
            lines.append(cleared)
        ids = await self._end(change, ChangeState.DROPPED, *lines)
        log.info("%s is no longer due: its conversation was ended", change["what"])
        reply = (_refusal_text(verdict)
                 if change["origin"] == ChangeOrigin.MEMBER.value else None)
        await self._tell_ended(change, ids, reply, pending=pending)

    async def _tell_ended(
        self, change: aiosqlite.Row, ids: list[int], reply: str | None, *,
        pending: aiosqlite.Row | None = None,
    ) -> None:
        """Tell of the change *change*, saved as ended: deliver its lines *ids*, take the buttons
        off the stop notice of the job *pending* where it had stopped, update its reply with
        *reply* where given, and let go of its interaction."""

        async def _told() -> None:
            await self._router.deliver_queued(ids, interaction=self._replies.answerable(change))
            await self._strip_stop(pending)
            if reply is not None:
                await self._replies.update(change, reply)
            self._release(change)

        await self._tell_off_worker(_told)

    def _cleared(
        self, change: aiosqlite.Row, pending: aiosqlite.Row | None, why: str
    ) -> str | None:
        """The line saying the stop at the change's first job clears, *why*; None where that job
        was not stopped, or no notice of its stop was owed."""
        if (
            pending is None or pending["failing_since"] is None
            or not self._notices.told(change, pending)
        ):
            return None
        return cleared_line(pending["id"], change["what"], why, change["lane"],
                            holds_up=self._notices.holds_up(change))

    def _forget_retry(self, job_id: int) -> None:
        """Forget a Retry under way on the job *job_id*, which has been discarded."""
        self._retrying.pop(job_id, None)

    async def _strip_stop(self, pending: aiosqlite.Row | None) -> None:
        """Take the buttons off the stop notice of the job *pending*, once its stop has cleared
        without the job going through, and forget a Retry under way on it."""
        if pending is None or pending["failing_since"] is None:
            return
        self._retrying.pop(pending["id"], None)
        await self._notices.strip(pending)

    async def _end(
        self,
        change: aiosqlite.Row,
        state: ChangeState,
        *lines: str,
        follow_ons: tuple[FollowOn, ...] = (),
        failed_work: int | None = None,
    ) -> list[int]:
        """Mark the change *state*, with each of *lines* saved on the retry queue and each of
        *follow_ons* asked for, in the same save. Returns the lines' ids, for delivery once saved. A change removed under the
        worker is left, and its lines unwritten.

        A save ended here does not go through: the work on Discord it needed first that has not
        begun is dropped, with *failed_work* whose failure ends it, and what was done is undone,
        each by a job of its own, in the same save."""
        ids: list[int] = []
        async with self._locks.writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                if await queue_store.set_state(db, change["id"], state):
                    for line in lines:
                        line_id = await self._router.queue_log_on(db, line)
                        if line_id is not None:
                            ids.append(line_id)
                    undoing: tuple[FollowOn, ...] = ()
                    if change["work"] == WorkKind.SAVE.value:
                        await queue_store.drop_first_work(db, change["id"], failed=failed_work)
                        undoing = await self._undoing(db, change)
                    now = self._clock()
                    for follow_on in (*follow_ons, *undoing):
                        await self._ask_on(db, change, follow_on, now=now)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return ids

    def _release(self, change: aiosqlite.Row) -> None:
        """Let go of the change's interaction, unless it is kept for a later change
        (`keep_reply`), and wake the worker for what comes next."""
        self._replies.release(change["id"])
        self._signal.set()

    @staticmethod
    def _named(change: aiosqlite.Row) -> str:
        """The member who asked as the log channel names them, or "the bot" where nobody did."""
        if change["actor_id"] is None:
            return "the bot"
        return member_named(change["actor_display"], change["actor_id"])

    # ------------------------------------------------------------------
    # A step
    # ------------------------------------------------------------------

    def _outcome_context(
        self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row] | tuple[aiosqlite.Row, ...]
    ) -> OutcomeContext:
        return OutcomeContext(**self._context_fields(change, step_rows))

    def _context_fields(
        self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row] | tuple[aiosqlite.Row, ...]
    ) -> dict[str, Any]:
        return {
            "bot": self._bot,
            "db_path": self._db_path,
            "change_id": change["id"],
            "kind": change["kind"],
            "payload": json.loads(change["payload"]),
            "what": change["what"],
            "actor_id": change["actor_id"],
            "actor_name": change["actor_name"],
            "named": self._named(change),
            "steps": tuple(
                StepView(
                    row["name"],
                    json.loads(row["payload"]),
                    json.loads(row["result"]) if row["result"] else None,
                    row["done_at"] is not None,
                    self._replies.log_link(change["id"], row["id"]),
                )
                for row in step_rows
            ),
        }

    async def _run_step(
        self,
        change: aiosqlite.Row,
        change_type: ChangeType,
        step_rows: list[aiosqlite.Row],
        row: aiosqlite.Row,
    ) -> bool:
        """Run the step *row*, saving its mark with its writes, audits and lines.

        A step no longer due is marked done as dropped. One that raises has its save rolled back
        whole, and stops the queue at it. A `DELETE` or `EDIT` job whose message is already gone
        (`_already_gone`) is expected, not a fault: the host's log carries one info line for it,
        with no traceback, where any other failure is logged at `_failure_level` with its own.
        """
        step = change_type.steps.get(row["name"])
        if step is None:
            unknown = KeyError(f"change type {change['kind']!r} has no step {row['name']!r}")
            log.error("%s (change %s) cannot be carried out", change["what"], change["id"],
                      exc_info=unknown)
            await self._stop(change, row, unknown)
            return False
        ctx = self._step_context(change, step_rows, row)
        stopped_as = await self._stopped_as(change, row, ctx)
        recheck = await self._recheck(change, change_type, step, ctx, row, stopped_as)
        produced: StepResult | None = None
        try:
            if step.still_due is not None and not await step.still_due(ctx):
                dropped = StepResult(result={"dropped": True})
                return await self._complete(
                    change, row, self._with_owed(change, row, dropped, ctx.kept), stopped_as
                )
            if step.kind is not StepKind.SAVE and recheck.still_open is not None:
                async with get_connection(self._db_path) as db:
                    standing = await recheck.still_open(db)
                if not standing:
                    ended = self._with_owed(change, row, recheck.ended, ctx.kept)
                    return await self._complete(change, row, ended, stopped_as)
            cause = self._standing_cause(change, change_type, row)
            if cause is not None:
                raise cause
            if step.kind is StepKind.SAVE:
                for attempt in range(1, SAVE_TRIES + 1):
                    try:
                        saved, turned = await self._save_once(
                            change, change_type, step, ctx, row, recheck, stopped_as
                        )
                        break
                    except sqlite3.OperationalError as error:
                        if not self._tried_again_at_once(change, error, attempt):
                            raise
                if turned is not None:
                    await self._turn_away(change, turned, row)
                    return False
                return await self._delivered(change, saved, row)
            if step.before is not None:
                await self._save_before(step.before, ctx, change_type.writes, row["id"])
            with running_job(row["id"]):
                produced = await step.run(ctx)
            return await self._complete(
                change, row, produced, stopped_as,
                record=self._recording(step, ctx, produced, change_type.writes, row["id"]),
                recheck=recheck,
            )
        except Exception as error:  # noqa: BLE001 — the failure path for changes; see `_stop`
            if self._already_gone(step, error, produced):
                log.info("job %s (%r) of %s found its message already gone (change %s)",
                         row["id"], row["name"], change["what"], change["id"])
            elif self._fails_as_before(change, change_type, row, error):
                log.warning("job %s (%r) of %s failed again as before (change %s)",
                            row["id"], row["name"], change["what"], change["id"])
            else:
                log.log(self._failure_level(row), "job %s (%r) of %s raised (change %s)",
                        row["id"], row["name"], change["what"], change["id"], exc_info=error)
            return await self._step_failed(change, step, ctx, row, error, produced)

    async def _save_before(
        self, before: Callable[[aiosqlite.Connection, StepContext], Awaitable[None]],
        ctx: StepContext, writes: Collection[str] | None, job_id: int,
    ) -> None:
        """Save what job *job_id* has recorded before it does anything on Discord
        (`Step.before`), on a connection confined to *writes*."""
        async with self._locks.writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                await _confine(db, writes)
                with running_job(job_id):
                    await before(db, ctx)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    def _where(self, change: aiosqlite.Row, change_type: ChangeType | None) -> Where | None:
        """The channel the post of *change* is for, with what the bot needs there; None for
        anything else, and where the channel is not known."""
        if not isinstance(change_type, JobType) or not isinstance(change_type.job, PostJob):
            return None
        channel_id = change_type.job.channel(json.loads(change["payload"]))
        if channel_id is None or not change_type.job.needs:
            return None
        channel = self._bot.get_channel(channel_id)
        if not isinstance(channel, (discord.abc.GuildChannel, discord.Thread)):
            return None
        return Where(channel, change_type.job.needs)

    def _standing_cause(
        self, change: aiosqlite.Row, change_type: ChangeType, row: aiosqlite.Row
    ) -> LeagueToFix | None:
        """What the job *row*, last failed for the league to fix, still fails on as far as Discord
        has already told the bot: a permission it lacks in the post's channel. Nothing is sent
        while it stands. None where there is no such cause."""
        if row["fault_kind"] != FaultKind.LEAGUE_TO_FIX.value:
            return None
        where = self._where(change, change_type)
        fault = None if where is None else self._sorter.lacking(where)
        return None if fault is None else LeagueToFix(fault.words, fault.fix)

    def _fails_as_before(
        self, change: aiosqlite.Row, change_type: ChangeType, row: aiosqlite.Row,
        error: Exception,
    ) -> bool:
        """Whether *error* is the failure the job *row* already has, so that the host's log needs
        one short line for it rather than the whole of it again."""
        if row["failing_since"] is None:
            return False
        fault = self._sorter.sort(error, self._where(change, change_type))
        return (fault.kind.value == row["fault_kind"]
                and str(row["last_failure"]).startswith(fault.words)
                and row["logged"] == _digest(error))

    @staticmethod
    def _recording(
        step: Step, ctx: StepContext, result: StepResult, writes: Collection[str] | None,
        job_id: int,
    ) -> Callable[[aiosqlite.Connection], Awaitable[None]] | None:
        """The step's record bound to what it returned, to run in the save marking it done, on a
        connection confined to *writes* (a conversation lane's), as job *job_id*; None where it
        carries none."""
        record = step.record
        if record is None:
            return None

        async def _record(db: aiosqlite.Connection) -> None:
            await _confine(db, writes)
            with running_job(job_id):
                await record(db, ctx, result)

        return _record

    async def _save_once(
        self,
        change: aiosqlite.Row,
        change_type: ChangeType,
        step: Step,
        ctx: StepContext,
        row: aiosqlite.Row,
        recheck: _Recheck,
        stopped_as: str | None,
    ) -> tuple[SavedLines | None, Verdict | None]:
        """Run the `SAVE` step *row* in one save, the write lock held: what was saved, as
        `_save_result` gives it, and None. A save job is checked again first, on the same
        connection; where that check is not GO, nothing is saved and its verdict is given."""
        async with self._locks.writing:
            # Asked again with the lock held: a save of another lane may have landed since the
            # check before it, and none can land between this one and the save.
            due_again = recheck.due is None or await recheck.due()
            async with get_connection(self._db_path) as db:
                await db.execute("BEGIN IMMEDIATE")
                try:
                    turned = await self._check_save(db, change, change_type)
                    if turned is not None:
                        await db.rollback()
                        return None, turned
                    due_again = due_again and (
                        recheck.still_open is None or await recheck.still_open(db)
                    )
                    if due_again:
                        await _confine(db, change_type.writes)
                        with running_job(row["id"]):
                            result = await step.run(db, ctx)
                    else:
                        result = recheck.ended
                    saved = await self._save_result(db, change, row, result, stopped_as)
                    if saved is None:
                        await db.rollback()
                    else:
                        await db.commit()
                except BaseException:
                    await db.rollback()
                    raise
        return saved, None

    async def _check_save(
        self, db: aiosqlite.Connection, change: aiosqlite.Row, change_type: ChangeType
    ) -> Verdict | None:
        """What a save job's check finds on *db*, whose transaction is open, where it is not GO;
        None where it is, and for every other change."""
        if not isinstance(change_type, JobType) or not isinstance(change_type.job, SaveJob):
            return None
        verdict = await check_save(
            db,
            change_type.job,
            CheckContext(
                json.loads(change["payload"]), self._bot, self._db_path,
                ChangeOrigin(change["origin"]), change["id"],
            ),
        )
        return None if verdict.kind is VerdictKind.GO else verdict

    def _tried_again_at_once(
        self, change: aiosqlite.Row, error: sqlite3.OperationalError, attempt: int
    ) -> bool:
        """Whether the save job that met *error* on its *attempt*-th try is tried again at once:
        a busy database, and tries left."""
        return (
            change["work"] == WorkKind.SAVE.value and attempt < SAVE_TRIES
            and self._sorter.sort(error).kind is FaultKind.TEMPORARY
        )

    async def _end_failed_save(
        self, change: aiosqlite.Row, error: Exception, *, work: int | None = None
    ) -> None:
        """End a member's save that failed, its writes rolled back, or whose work on Discord
        (*work*) failed before it: REFUSED, with the failure line, and the reply saying that nothing
        was saved [COR-QUE-043, COR-FLT-002]."""
        ids = await self._end(
            change, ChangeState.REFUSED,
            failure_line(change["what"], self._named(change), error),
            failed_work=work,
        )
        await self._tell_ended(
            change, ids, failure_reply(change["what"], "Nothing was saved. Try it again.")
        )

    async def _fail_first_work(self, change: aiosqlite.Row, error: Exception) -> bool:
        """Where *change* is work on Discord a member's save needs first, fail that save with it,
        with no later try of either [COR-QUE-043]; False for every other job, a piece of the bot's
        own save's being tried again."""
        if change["needed_by"] is None:
            return False
        async with get_connection(self._db_path) as db:
            save = await queue_store.change_row(db, change["needed_by"])
        if save is None or save["origin"] != ChangeOrigin.MEMBER.value:
            return False
        if save["state"] in (ChangeState.QUEUED.value, ChangeState.RUNNING.value):
            await self._end_failed_save(save, error, work=change["id"])
        else:
            await self._end(change, ChangeState.DROPPED)
        self._release(change)
        return True

    async def _undoing(
        self, db: aiosqlite.Connection, save: aiosqlite.Row, work: aiosqlite.Row | None = None
    ) -> tuple[FollowOn, ...]:
        """What undoes the work on Discord done for *save*, which does not go through: of each
        piece done, or of *work* alone, one that finished after the save had ended. A piece
        discarded, or no longer needed, is over without having been done, and is not undone."""
        first = first_work_of(self._types.get(save["kind"]), json.loads(save["payload"]))
        if not first:
            return ()
        done = []
        for row in await queue_store.first_work(db, save["id"]):
            result = json.loads(row["result"]) if row["result"] else {}
            if (row["state"] == ChangeState.DONE.value
                    and (work is None or row["id"] == work["id"])
                    and not (result.get("discarded") or result.get("dropped"))):
                done.append(row)
        return tuple(
            piece.undo for row in done for piece in first
            if piece.do.kind == row["kind"]
            # Compared as each was kept: a tuple or a number as a key is read back otherwise.
            and json.loads(json.dumps(piece.do.payload)) == json.loads(row["payload"])
        )

    async def _recheck(
        self, change: aiosqlite.Row, change_type: ChangeType, step: Step, ctx: StepContext,
        row: aiosqlite.Row, stopped_as: str | None,
    ) -> _Recheck:
        """What is asked again in the save of the job *row*, formed beforehand since nothing but
        the connection is awaited in a save.

        The step's `still_due` is asked again only for a `SAVE` step and a step with a record, the
        saves that write what the change is for. A job found no longer due because its
        conversation ended says so in a line of its own, unless it had stopped the lane, where
        the line saying it no longer stops it is that line.
        """
        still_due = step.still_due
        due: Callable[[], Awaitable[bool]] | None = None
        if still_due is not None and (step.kind is StepKind.SAVE or step.record is not None):

            async def _again() -> bool:
                return await still_due(ctx)

            due = _again
        conversation_open = change_type.conversation_open
        if conversation_open is None:
            return _Recheck(due, None, StepResult(result={"dropped": True}))
        payload = json.loads(change["payload"])

        async def _standing(db: aiosqlite.Connection) -> bool:
            return await conversation_open(db, payload)

        lines: tuple[str, ...] = ()
        if stopped_as is None:
            lines = (conversation_ended_line(
                row["id"], await self._name_job(change, row, ctx)),)
        return _Recheck(due, _standing, StepResult(result={"dropped": True}, lines=lines))

    async def _stopped_as(
        self, change: aiosqlite.Row, row: aiosqlite.Row, ctx: StepContext
    ) -> str | None:
        """What the job *row* is called in the line saying it went through, where it had been
        stopped; None where it had not."""
        if row["failing_since"] is None:
            return None
        return await self._name_job(change, row, ctx)

    async def _complete(
        self, change: aiosqlite.Row, row: aiosqlite.Row, result: StepResult,
        stopped_as: str | None,
        record: Callable[[aiosqlite.Connection], Awaitable[None]] | None = None,
        recheck: _Recheck | None = None,
    ) -> bool:
        """Save the mark of a step whose work needed no connection, with *result*'s audits and
        lines, then deliver the lines. The step's *record* runs first, in the same save, so that
        what it writes lands with the mark or not at all.

        *recheck* is asked, where the step has a record, with the write lock held: where the step
        is then no longer due, or its conversation has ended, the record is not run and the step
        is marked done as dropped, what it sent standing untracked, and what its pictures said
        written all the same (`_with_owed`).
        """
        async with self._locks.writing:
            checking = recheck if recheck is not None and record is not None else None
            due_again = checking is None or checking.due is None or await checking.due()
            async with get_connection(self._db_path) as db:
                await db.execute("BEGIN IMMEDIATE")
                try:
                    if checking is not None and not (
                        due_again
                        and (checking.still_open is None or await checking.still_open(db))
                    ):
                        kept = json.loads(row["result"]) if row["result"] else None
                        if result.drawn is not None:
                            kept = with_reasons_told(result.drawn.saved(), reasons_told(kept))
                        result, record = self._with_owed(change, row, checking.ended, kept), None
                    if record is not None:
                        await record(db)
                    saved = await self._save_result(db, change, row, result, stopped_as)
                    if saved is None:
                        await db.rollback()
                    else:
                        await db.commit()
                except BaseException:
                    await db.rollback()
                    raise
        return await self._delivered(change, saved, row)

    def _owed_pictures(
        self, change: aiosqlite.Row, row: aiosqlite.Row, kept: dict[str, Any] | None
    ) -> PictureLines:
        """What the log is still owed of the pictures of the job *row*, which will post nothing
        more, from what it *kept* (`unposted_picture_lines`). A stop notice that landed and could
        not be saved has told its reasons all the same (`StopNotice.unsaved_reasons`)."""
        told = self._notices.unsaved_reasons(row["id"])
        if told is not None:
            kept = with_reasons_told(kept or {}, told)
        return unposted_picture_lines(self._named(change), change["what"], kept)

    def _with_owed(
        self, change: aiosqlite.Row, row: aiosqlite.Row, ended: StepResult,
        kept: dict[str, Any] | None,
    ) -> StepResult:
        """*ended*, the end of a job that posts nothing more (no longer due, or the message it
        edits gone), with what the log is still owed of its pictures after its own lines, and
        what was *kept* of them on its result, for the reply to list [COR-QUE-089]. *ended* as it
        stands where the job kept nothing of a picture."""
        if not drawn_part(kept):
            return ended
        owed = self._owed_pictures(change, row, kept)
        return dataclasses.replace(
            ended,
            result={**ended.result, **drawn_part(kept)},
            lines=(*ended.lines, *owed.lines),
            linked=None if owed.linked is None else len(ended.lines) + owed.linked,
        )

    async def _delivered(
        self, change: aiosqlite.Row, saved: SavedLines | None, row: aiosqlite.Row
    ) -> bool:
        """Deliver the lines the save of the job *row* wrote, keep the link to the one it named
        for the outcome (`Held.log_links`), and take the buttons off its stop notice where it
        had one; False where the save was not made."""
        if saved is None:
            return False
        lines = saved
        # Only now that the save is committed: a bug whose line was rolled back is told again,
        # and a lane given a post, or whose failed one is due, is seen.
        self._told_of(saved.unworked)
        if saved.asked:
            self._signal.set()

        async def _told() -> None:
            links = await self._router.deliver_queued(
                lines.ids, interaction=await self._replies.answerable_in_place(change)
            )
            self._replies.keep_link(change["id"], row["id"], lines.linked, links)
            await self._notices.strip(row)

        await self._tell_off_worker(_told)
        return True

    async def _step_failed(
        self,
        change: aiosqlite.Row,
        step: Step,
        ctx: StepContext,
        row: aiosqlite.Row,
        error: Exception,
        produced: StepResult | None = None,
    ) -> bool:
        """Deal with the job *row* raising *error*, its save already rolled back.

        `NotFound` completes a `DELETE` job (the message is already gone, and no line says so)
        and an `EDIT` job (with its `gone_line`), its record run as it is marked. Every other
        failure, from Discord or from the bot, stops the queue at the job, unless the step sets
        `on_fault`: the job is then marked done with what that returns, in a save of its own, and
        the lane goes on. Where the step had
        returned and what failed was the save that marks it (its record raising), *produced* is
        kept on the job as a partial result, so that the next try can remove what this one sent,
        with what its pictures said (`StepResult.drawn`), so that the notices are not lost.
        What a post left standing is kept there too (`_kept_of`), and such a `NotFound` completes
        nothing: the job stops the queue, so that the messages are not lost with it.
        A hook that raises stops the lane, on the job's own fault.

        A job (`job_kinds`) that raises `NoLongerNeeded` is over, not failed: a save is turned away
        as by its check (`_turn_away`), and every other job is marked done as dropped. A member's
        save that fails is ended (`_end_failed_save`) and stops nothing.
        """
        if isinstance(error, NoLongerNeeded) and change["work"] != WorkKind.STEPS.value:
            if change["work"] == WorkKind.SAVE.value:
                # As its check saying so: the save does not go through, so what it needed on
                # Discord first is undone.
                await self._turn_away(change, Verdict.not_due(str(error)), row)
                return False
            return await self._complete(
                change, row, StepResult(result={"dropped": True}),
                await self._stopped_as(change, row, ctx),
            )
        if change["work"] == WorkKind.SAVE.value and change["origin"] == ChangeOrigin.MEMBER.value:
            await self._end_failed_save(change, error)
            return False
        if await self._fail_first_work(change, error):
            return False
        if self._already_gone(step, error, produced):
            lines: tuple[str, ...] = ()
            if step.kind is StepKind.EDIT and step.gone_line is not None:
                gone = step.gone_line if isinstance(step.gone_line, str) else step.gone_line(ctx)
                lines = (gone,)
            completed = self._with_owed(
                change, row, StepResult(result={"gone": True}, lines=lines), ctx.kept
            )
            return await self._complete(
                change, row, completed, await self._stopped_as(change, row, ctx),
                record=self._recording(
                    step, ctx, completed, self._types[change["kind"]].writes, row["id"]),
                recheck=await self._recheck(
                    change, self._types[change["kind"]], step, ctx, row,
                    await self._stopped_as(change, row, ctx),
                ),
            )
        if step.on_fault is not None:
            try:
                ended = step.on_fault(ctx, error)
            except Exception as hook_error:  # noqa: BLE001 — a hook that raises stops the queue
                log.log(self._failure_level(row), "the fault hook of job %s (%r) raised "
                        "(change %s)", row["id"], row["name"], change["id"], exc_info=hook_error)
            else:
                return await self._complete(
                    change, row, ended, await self._stopped_as(change, row, ctx)
                )
        job = await self._name_job(change, row, ctx)
        kept: dict[str, Any] | None = None
        if produced is not None and step.kind is not StepKind.SAVE:
            kept = produced.result
            if produced.drawn is not None:
                held = {key: value for key, value in kept.items() if key not in DRAWN_KEYS}
                kept = {**held, **produced.drawn.saved()}
        await self._stop(change, row, error, job=job, partial=self._kept_of(error, ctx, kept))
        return False

    @staticmethod
    def _kept_of(
        error: Exception, ctx: StepContext, produced: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """What the job *error* stops keeps: the result of a step whose record raised
        (*produced*), else the one the failure carries, else what the job kept already, from which
        a try has taken out the messages it removed (`standing_posts.remove_kept`). The messages
        noted on the failure as left standing are added to its `new`, beside what else it holds,
        never in its place."""
        kept = produced
        if kept is None and isinstance(error, StepFailedOnDiscord):
            kept = error.result
        if kept is None:
            kept = ctx.kept
        noted = left_standing(error)
        if not noted:
            return kept
        held = dict(kept or {})
        earlier = held.get("new") or []
        ids = [*(earlier if isinstance(earlier, list) else [earlier]), *noted["new"]]
        return {**held, "new": list(dict.fromkeys(ids)), "channel_id": noted["channel_id"]}

    @staticmethod
    def _already_gone(step: Step, error: Exception, produced: StepResult | None) -> bool:
        """Whether *error* says the message a `DELETE` or `EDIT` job *step* acts on is already
        gone: Discord answered `NotFound` before the job returned (*produced* is None). Such a job
        is complete, not failed."""
        return (
            produced is None
            and not left_standing(error)
            and isinstance(error, discord.NotFound)
            and step.kind in (StepKind.DELETE, StepKind.EDIT)
        )

    @staticmethod
    def _failure_level(row: aiosqlite.Row | None) -> int:
        """How loud the host's log is about a failure: an error the first time a job fails, a
        warning at each try after."""
        return logging.ERROR if row is None or row["failing_since"] is None else logging.WARNING

    async def _stop(
        self,
        change: aiosqlite.Row,
        row: aiosqlite.Row | None,
        error: BaseException,
        *,
        job: str | None = None,
        partial: dict[str, Any] | None = None,
    ) -> None:
        """Stop the queue at the job *row* of *change*, which failed with *error*.

        A job that fails is stuck until it is cleared, whatever the kind of the failure.
        The failure is saved in one save, then the stop notice is brought up to date
        (`StopNotice.keep`, which says when it is posted and what it says), and the member's
        acknowledgement is told, where it can still be updated, once that notice is owed. The caller
        has put the traceback in the host's log, as the catch-all it is. When the job is tried next
        is `Tries.next_try`'s, counted from this failure, and a try that fails writes no line. A
        Retry's try that fails (`retry`) writes one line naming the presser and the kind of fault
        instead, and leaves the schedule as it stood. A partial result a failure carries is kept on
        the job, as is the result of a step whose record raised (*partial*); the record a failure
        carries (`StepFailedOnDiscord.record`) is written in the same save. *row* is the job, or for
        a check that fails before the change starts, the change's first job not done; *job* names
        it, the change's own words where none is given.

        **The kind of fault a line names** is the sorter's words for *error* (`FaultSorter`), never
        an exception's type or message: for a bot change its check refused, the check's reason;
        for a failure a job gave Discord, the words for the failure that caused it where it names
        one, else its reason. After them, the stop notice and a failed Retry's line say why each
        picture the job keeps as missed was not posted and what became of its text, then what a
        job adds of what its failure leaves (`StepFailedOnDiscord.notice`): the amendment's
        check-in call says what is left for the round (`log_lines.stop_fault`).

        Where the save itself raises, nothing is marked: the worker's catch-all logs it and the
        job runs again, so that its failure is recorded then.
        """
        what = change["what"]
        if row is None:
            log.error("%s for %s (change %s) failed with no job to stop at, so it was dropped",
                      what, self._named(change), change["id"], exc_info=error)
            await self._end(change, ChangeState.DROPPED)
            self._release(change)
            return
        first = row["failing_since"] is None
        now = self._clock()
        since = now if first else datetime.fromisoformat(row["failing_since"])
        fault = self._sorter.sort(
            error, self._where(change, self._types.get(change["kind"]))
        )
        name = self._notices.name_of(change, row)
        before = None if first or row["fault_kind"] is None else FaultKind(row["fault_kind"])
        next_try = self._tries.next_try(fault.kind, before=before, now=now)
        if partial is None and isinstance(error, StepFailedOnDiscord):
            partial = error.result
        # What the job keeps once this try is recorded (`queue_store.record_failed_try`): formed
        # afresh at each try, as each failure overwrites the last [COR-QUE-089].
        before_this = json.loads(row["result"]) if row["result"] else None
        held = partial or before_this
        notice = error.notice if isinstance(error, StepFailedOnDiscord) else None
        failure = stop_fault(fault.words, drawn_kept(held).missed, notice)
        named = job if job is not None else what
        line = None
        # Read, not popped: the entry goes once the save has committed, so a save that raises
        # leaves it for the try the worker makes again, which is still the Retry's.
        retried = self._retrying.get(row["id"])
        if retried is not None:
            # A Retry's try that fails is no mark of the schedule: it leaves it as it was.
            presser, stood = retried
            next_try = None if stood is None else datetime.fromisoformat(stood)
            line = retry_failed_line(
                presser, row["id"], named, failure, change["lane"],
                follows_without=await self._notices.follows_without(change, row["id"]),
                holds_up=self._notices.holds_up(change),
            )
        # What has been told stays marked through the try, and a failed Retry's line tells what
        # this try gave.
        if held is not None:
            told = reasons_told(before_this)
            if retried is not None:
                told = (*told, *reasons_of(held))
            if told:
                partial = with_reasons_told(held, told)
        ids: list[int] = []
        async with self._locks.writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                recorded = await queue_store.record_failed_try(
                    db, row["id"], tries=row["tries"] + 1, failing_since=since, failure=failure,
                    fault_kind=fault.kind, next_try=next_try, partial=partial, fix=fault.fix,
                    notice=name, logged=_digest(error),
                )
                # A problem that starts where an earlier one was has a notice of its own.
                if (recorded and first and not name.startswith("job:")
                        and not await self._notices.shared(db, name, row["id"])):
                    await stop_notice_store.forget(db, name)
                if recorded and change["work"] == WorkKind.POST.value:
                    await queue_store.wait_again(db, change["id"], change["name"])
                if recorded and line is not None:
                    line_id = await self._router.queue_log_on(db, line)
                    if line_id is not None:
                        ids.append(line_id)
                if (
                    recorded
                    and isinstance(error, StepFailedOnDiscord)
                    and error.record is not None
                ):
                    await error.record(db)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        self._retrying.pop(row["id"], None)

        async def _told() -> None:
            await self._router.deliver_queued(
                ids, interaction=await self._replies.answerable_in_place(change))
            of_steps = change["work"] == WorkKind.STEPS.value
            if first or not of_steps:
                await self._notices.keep(name)
            # A job's reply speaks of the stop once its notice is owed.
            if change["work"] == WorkKind.POST.value:
                # Those waiting behind it are told of the wait once its notice is owed.
                await self._tell_saves(
                    change["id"], behind=change["lane"] if change["holds_up"] else None)
            tried = {"tries": row["tries"] + 1, "fault_kind": fault.kind.value}
            told_before = not first and self._notices.told(change, row)
            if not told_before and self._notices.told(change, tried):
                await self._replies.update(
                    change,
                    f"❌ {what[:1].upper() + what[1:]} is stopped at job #{row['id']} and will be "
                    f"tried again.",
                )

        await self._tell_off_worker(_told)

    # ------------------------------------------------------------------
    # Retry and Discard
    # ------------------------------------------------------------------

    async def retry(
        self, notice_message_id: int | None, interaction: discord.Interaction
    ) -> None:
        """Retry on the stop notice *notice_message_id*, pressed through *interaction*.

        The notice of failed edits tries each of them; every other tries the one job it is of.
        The queue is stopped, so a Retry works directly on the queue's own records and is not
        itself queued. It is a league manager's or a league admin's, at any time, and is refused,
        privately and with a line in the log channel, to anyone else and where the notice's job
        no longer stops the queue (it cleared, was discarded, or went with a pack), and where the
        worker is trying the job's change at that moment, as a Discard is. Otherwise the
        job is made due now, the worker is woken, the presser is told and the log names them.
        The try is the worker's, in the order of the queue: where it fails, `_stop` records it.
        """
        found = await self._notices.stopped_at(notice_message_id)
        what = "Retry of a stopped job" if found is None else f"Retry of job #{found[2]['id']}"
        config = await self._config.get_server_config()
        member = interaction.user
        tiers = self._tiers
        if not isinstance(member, discord.Member) or not tiers.is_league_manager(config, member):
            await refuse(
                interaction,
                "⛔ Only a league manager or a league admin may retry a stopped job.",
                what=what,
            )
            return
        if found is None:
            await refuse(
                interaction,
                "⛔ That job is no longer stuck, so there is nothing to retry.",
                what=what,
            )
            return
        presser = interaction_member(interaction)
        # Under both locks a worker chooses under, as a Discard is under its worker's: a worker
        # holds its own as it chooses a change and takes it in hand, so a Retry is saved before the
        # worker chooses, or finds the change in hand and is refused. A press saved while a try is
        # under way would leave its entry behind once the try had cleared the stop, and a later
        # failure would be read as the Retry's. Nothing is sent to Discord under either.
        line_ids: list[int] = []
        named: list[str] = []
        async with self._locks.asking, self._locks.taking_saves:
            busy = next(
                ((change, job) for change, _steps, job in await self._retried(notice_message_id)
                 if self._locks.in_hand(worker_of(change), change["id"])),
                None,
            )
            tried = [] if busy is not None else await self._retried(notice_message_id)
            for change, steps, job in tried:
                name = await self._name_stopped(change, steps, job)
                named.append(f"#{job['id']} ({name})")
                before = (self._retrying[job["id"]][1] if job["id"] in self._retrying
                          else job["next_try_at"])
                async with self._locks.writing, get_connection(self._db_path) as db:
                    await db.execute("BEGIN IMMEDIATE")
                    try:
                        if await queue_store.set_next_try(db, job["id"], at=self._clock()):
                            line_id = await self._router.queue_log_on(
                                db, retried_line(presser, job["id"], name, change["what"])
                            )
                            if line_id is not None:
                                line_ids.append(line_id)
                        await db.commit()
                    except BaseException:
                        await db.rollback()
                        raise
                self._retrying[job["id"]] = (presser, before)
        if busy is not None:
            await refuse(
                interaction,
                f"⛔ Job #{busy[1]['id']} is being tried now. Press Retry again once the "
                f"try has ended, if {self._notices.still_stuck(busy[0])}.",
                what="Retry of a stopped job",
            )
            return
        if not tried:
            await refuse(
                interaction,
                "⛔ That job is no longer stuck, so there is nothing to retry.",
                what=what,
            )
            return
        # Nothing is awaited between letting the locks go and this call, which is therefore first
        # for the lock every delivery goes through one at a time: the line saying the job is tried
        # again stands above whatever its try then writes.
        await self._router.deliver_queued(line_ids, interaction=interaction)
        which = (f"Job {named[0]} is" if len(named) == 1
                 else f"Jobs {', '.join(named[:-1])} and {named[-1]} are")
        await self._tell(interaction, f"🔁 {which} being tried again now.")
        self._signal.set()

    async def _retried(
        self, notice_message_id: int | None
    ) -> list[tuple[aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row]]:
        """The jobs a Retry on the notice *notice_message_id* tries: each failed edit of a channel,
        and else the one job the notice is of."""
        found = await self._notices.all_stopped_at(notice_message_id)
        if found and self._notices.name_of(found[0][0], found[0][2]).startswith("edits:"):
            return found
        return found[:1]

    @staticmethod
    async def _tell(interaction: discord.Interaction, text: str) -> None:
        """Answer the member who pressed, seen by them alone. Never raises: the queue's own telling,
        of an outcome, a stop or a press, never undoes what it tells, and the press has done what it
        did."""
        try:
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        except Exception:  # noqa: BLE001 — the press has been carried out and recorded
            log.warning("could not tell the member what their press did", exc_info=True)

    async def discard(
        self, notice_message_id: int | None, interaction: discord.Interaction
    ) -> None:
        """Discard on the stop notice *notice_message_id*, pressed through *interaction*: a press
        on the notice's button, which `Discards` carries out or refuses."""
        await self._discards.discard(notice_message_id, interaction)

    async def messages_deleted(
        self, channel_id: int, message_ids: Collection[int] | None
    ) -> None:
        """Somebody deleted *message_ids* of *channel_id*, or, None, the channel itself. Where a
        post stands in them, a save of the bot's own is asked to record it."""
        async with get_connection(self._db_path) as db:
            payload = await deletion_to_record(db, channel_id, message_ids)
        if payload is not None:
            await self.ask(
                DELETED, payload, what="Recording a deleted post", origin=ChangeOrigin.BOT)

    async def _save_result(
        self, db: aiosqlite.Connection, change: aiosqlite.Row, row: aiosqlite.Row,
        result: StepResult, stopped_as: str | None,
    ) -> SavedLines | None:
        """Write the step's mark, audits and lines on *db*, without committing.

        *stopped_as* names the job where it had been stopped and so goes through at last (or is
        found no longer due and dropped), which adds the line saying so, saved with the mark; it is formed beforehand, since nothing
        but the connection is awaited in a save.

        Returns the ids of the lines queued, and the id of the one `result.linked` names, or None
        where the mark updated no row: the change was removed under the worker (by a factory
        reset), so nothing of the step is saved and the host's log says so.
        """
        now = self._clock()
        if not await queue_store.finish_job(
            db, change["id"], row["position"], result.result, at=now
        ):
            log.warning(
                "change %s was removed while its step %r ran, so nothing of the step was saved",
                change["id"], row["name"],
            )
            return None
        self._retrying.pop(row["id"], None)
        for audit in result.audits:
            await self._audit(db, change, audit)
        ids: list[int] = []
        linked_id: int | None = None
        lines = list(result.lines)
        if stopped_as is not None and await self._notices.closes(db, change, row):
            holds_up = self._notices.holds_up(change)
            lines.append(
                cleared_line(row["id"], stopped_as, "it is no longer due, so it was dropped",
                             change["lane"], holds_up=holds_up)
                if (result.result or {}).get("dropped")
                else went_through_line(row["id"], stopped_as, change["lane"], holds_up=holds_up)
            )
        for index, line in enumerate(lines):
            line_id = await self._router.queue_log_on(db, line)
            if line_id is not None:
                ids.append(line_id)
                if index == result.linked:
                    linked_id = line_id
        await self._plan_steps(db, change, row, result.then)
        for follow_on in result.follow_ons:
            await self._ask_on(db, change, follow_on, now=now)
        unworked, asked = await self._compare_in(db, change, result.touches, now)
        for each in unworked:
            line_id = await self._router.queue_log_on(db, unworked_post_line(each.called))
            if line_id is not None:
                ids.append(line_id)
        return SavedLines(ids, linked_id, unworked, asked)

    def _told_of(self, unworked: tuple[Unworked, ...]) -> None:
        """Take *unworked* as told, once its lines are saved: by the comparison and the wake-up
        alike, which can meet one bug in a kind's reading."""
        self._comparer.told(unworked)
        self.wake_up.told(unworked)

    async def _compare_after_discard(
        self, db: aiosqlite.Connection, change: aiosqlite.Row, now: datetime
    ) -> tuple[Unworked, ...]:
        """`_compare_in` for the queue of *change*, whose job a Discard is saving as dropped."""
        unworked, _asked = await self._compare_in(db, change, (change["lane"],), now)
        return unworked

    async def _compare_in(
        self, db: aiosqlite.Connection, change: aiosqlite.Row,
        touches: tuple[str, ...] | None, now: datetime,
    ) -> tuple[tuple[Unworked, ...], bool]:
        """Compare, on the save's *db* and before it commits, the posts of the queues *touches*
        (None: every queue) with those that are up, and ask for what puts each right. A post that
        already waits is not asked for again, and one that failed is tried at once where its
        channel has changed. The reply of a save job, or of a command made of steps, speaks of the
        postings it asked for or freed. The bugs met
        are returned, with whether anything was asked for or freed."""
        await self.wake_up.forget_moved(db, touches)
        # A reply lent to this change is passed to what it asks for, so that the notices of a
        # picture drawn there are added to it.
        lendable = self._replies.to_lend(change)
        for payload in await self.wake_up.steps_to_ask(db):
            step_id, _first_job = await self._write_change(
                db, self._type(STEP), payload, origin=ChangeOrigin.BOT,
                actor_id=change["actor_id"], actor_name=change["actor_name"],
                actor_display=change["actor_display"],
                what=self._type(STEP).doing(payload), now=now,
            )
            if lendable is not None:
                self._replies.lend(step_id, self._type(STEP), *lendable)
        found = await self._comparer.compare(db, touches, now)
        asked = False
        # The messages this save says that are to be read first, by the queue of each: asked
        # before the rest, so that the deletions asked after them can wait for them.
        to_read: dict[str, list[str]] = {}
        for difference in sorted(found.differences, key=lambda each: not each.read_first):
            change_type = self._type(difference.work.value)
            payload = {
                "kind": difference.kind, "subject": difference.subject,
                "queue": difference.queue, "called": difference.called,
                "place": difference.place,
                "due_at": None if difference.due_at is None else difference.due_at.isoformat(),
            }
            deletes = difference.work is Work.TAKE_DOWN
            if deletes and difference.queue in to_read:
                payload["waits_for"] = to_read[difference.queue]
            change_id, first_job = await self._write_change(
                db, change_type, payload, origin=ChangeOrigin.BOT,
                actor_id=change["actor_id"], actor_name=change["actor_name"],
                actor_display=change["actor_display"], what=change_type.doing(payload), now=now,
            )
            if difference.read_first:
                # Whether asked now or already waiting, a deletion asked here waits for it.
                name = change_type.job_columns(payload, now).name
                assert name is not None  # a post job always has one
                to_read.setdefault(difference.queue, []).append(name)
            if first_job is None:
                # A deletion already waiting waits for what is to be read first as well.
                for name in payload.get("waits_for", ()):
                    await queue_store.add_waits_for(db, change_id, name)
                if not await queue_store.free_post(
                    db, change_id, bound_for=difference.channel_id, at=now
                ):
                    continue
            asked = True
            if lendable is not None:
                self._replies.lend(change_id, change_type, *lendable)
            # A member's save, or one of today's commands, is told of what it asked to be posted:
            # a new post, or one moved. A deletion or an edit puts nothing up, and one that fails
            # is told in the log channel by its own notice.
            posts = difference.work in (Work.PUT_UP, Work.MOVE)
            if posts and change["work"] in (WorkKind.SAVE.value, WorkKind.STEPS.value):
                await queue_store.add_tell(db, change_id, change["id"])
        # One bug in a kind's reading can be met by both, and is told in one line.
        met = {
            (each.kind, each.subject): each
            for each in (*self.wake_up.unworked(), *found.unworked)
        }
        return tuple(met.values()), asked

    @staticmethod
    async def _plan_steps(
        db: aiosqlite.Connection, change: aiosqlite.Row, row: aiosqlite.Row,
        planned: tuple[PlannedStep, ...],
    ) -> None:
        """Insert *planned* steps after the step *row*, renumbering the later ones to make room."""
        if not planned:
            return
        cursor = await db.execute(
            "SELECT position FROM queued_change_steps WHERE change_id = ? AND position > ? "
            "ORDER BY position DESC",
            (change["id"], row["position"]),
        )
        later = [each["position"] for each in await cursor.fetchall()]
        await queue_store.make_room(db, change["id"], later, len(planned))
        for offset, step in enumerate(planned, start=1):
            await queue_store.insert_job(
                db, change["id"], row["position"] + offset, step.name, step.payload
            )

    async def _ask_on(
        self, db: aiosqlite.Connection, change: aiosqlite.Row, follow_on: FollowOn, *,
        now: datetime,
    ) -> None:
        """Queue *follow_on* as a change of the bot's for the same actor, in the step's save, made
        at that save's *now*.

        It is never refused as a repeat: the step that asks for it has just run, so what it asks
        for is wanted whatever was asked for before.
        """
        change_type = self._type(follow_on.kind)
        change_id, _first_job = await self._write_change(
            db, change_type, follow_on.payload, origin=ChangeOrigin.BOT,
            actor_id=change["actor_id"], actor_name=change["actor_name"],
            actor_display=change["actor_display"], what=follow_on.what, now=now,
        )
        if (change["work"] == WorkKind.SAVE.value and isinstance(change_type, JobType)
                and isinstance(change_type.job, PostJob)):
            await queue_store.add_tell(db, change_id, change["id"])
        lendable = self._replies.to_lend(change)
        if lendable is not None:
            self._replies.lend(change_id, change_type, *lendable)

    async def _audit(
        self, db: aiosqlite.Connection, change: aiosqlite.Row, audit: AuditRecord
    ) -> None:
        await record_change_on(
            db,
            actor_id=change["actor_id"],
            actor_name=change["actor_name"],
            change_type=audit.change_type,
            old_value=audit.old_value,
            new_value=audit.new_value,
            now=self._clock(),
            division_id=audit.division_id,
        )

    async def bring_back_discarded(
        self, db: aiosqlite.Connection, subjects: Collection[str]
    ) -> None:
        """Let every post and timed step of *subjects* that was discarded come back, in the save
        of *db*, as a re-arming has it: that save's comparison and marking then ask for them."""
        await step_store.forget_discarded(db, subjects)
        await bring_back(db, subjects)

    # ------------------------------------------------------------------
    # Finishing, and the member's reply
    # ------------------------------------------------------------------

    async def _finish(self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row]) -> None:
        """Mark the change DONE and update its acknowledgement with the outcome.

        Lines or an outcome that cannot be worded are logged and left out: the queue's own
        telling of a change's outcome never fails the change.
        """
        change_type = self._types[change["kind"]]
        lines: tuple[str, ...] = ()
        if change_type.finished_lines is not None:
            try:
                lines = change_type.finished_lines(self._outcome_context(change, step_rows))
            except Exception:  # noqa: BLE001 — the change is done whatever its lines' wording does
                log.error("could not word the lines closing %s (change %s)", change["what"],
                          change["id"], exc_info=True)
        told: FollowOn | None = None
        try:
            told = await self._told_instead(change, step_rows)
        except Exception:  # noqa: BLE001 — the change is done whatever telling its outcome does
            log.error("could not tell the interaction channel what became of %s (change %s)",
                      change["what"], change["id"], exc_info=True)
        line_ids: list[int] = []
        async with self._locks.writing, get_connection(self._db_path) as db:
            await queue_store.set_state(db, change["id"], ChangeState.DONE)
            for line in lines:
                line_id = await self._router.queue_log_on(db, line)
                if line_id is not None:
                    line_ids.append(line_id)
            now = self._clock()
            if told is not None:
                await self._ask_on(db, change, told, now=now)
            if change["needed_by"] is not None:
                save = await queue_store.change_row(db, change["needed_by"])
                if save is not None and save["state"] in (
                    ChangeState.REFUSED.value, ChangeState.DROPPED.value,
                ):
                    for undo in await self._undoing(db, save, change):
                        await self._ask_on(db, save, undo, now=now)
            await db.commit()
        await self._tell_off_worker(
            lambda: self._tell_finished(change, step_rows, line_ids))

    async def _tell_finished(
        self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row], line_ids: list[int]
    ) -> None:
        """Tell of the change *change*, saved as done: deliver its lines *line_ids*, update its
        acknowledgement with the outcome, and let go of its interaction."""
        change_type = self._types[change["kind"]]
        if line_ids:
            await self._router.deliver_queued(line_ids)
        # A save followed by posts says how they stand, in place of its outcome.
        if change["work"] == WorkKind.SAVE.value and await self._tell_posts(change["id"]):
            self._release(change)
            return
        if change["work"] == WorkKind.POST.value:
            await self._tell_saves(change["id"])
        try:
            text = change_type.outcome(self._outcome_context(change, step_rows))
        except Exception:  # noqa: BLE001 — the change is done whatever its outcome's wording does
            log.error("could not word what became of %s (change %s)", change["what"],
                      change["id"], exc_info=True)
            self._release(change)
            return
        # A command made of steps keeps its own words, with the posts it asked for beneath.
        posts_told = False
        if change["work"] == WorkKind.STEPS.value:
            self._replies.keep_own_words(change, text)
            posts_told = await self._tell_posts(change["id"])
        if not posts_told:
            await self._replies.update(change, text)
        tell = change_type.tell_origin
        await self._replies.tell_origin(
            change,
            None if tell is None else lambda: tell(self._outcome_context(change, step_rows)),
        )
        self._release(change)

    async def _end_discarded_post(self, change: aiosqlite.Row) -> None:
        """What `_finish` does for a post that ran, for the post of *change*, which a Discard
        ended in its own save: the saves it follows and its own reply are told, and it is let go."""
        await self._tell_saves(change["id"])
        async with get_connection(self._db_path) as db:
            steps = await read_steps(db, change["id"])
        change_type = self._types[change["kind"]]
        await self._replies.update(
            change, change_type.outcome(self._outcome_context(change, steps))
        )
        tell = change_type.tell_origin
        await self._replies.tell_origin(
            change,
            None if tell is None else lambda: tell(self._outcome_context(change, steps)),
        )
        self._release(change)

    async def _tell_saves(self, post_id: int, *, behind: str | None = None) -> None:
        """Bring up to date the reply of each save that speaks of the post *post_id*, and with
        *behind*, a lane's name, of each that speaks of a post of that lane."""
        async with get_connection(self._db_path) as db:
            saves = await queue_store.told_saves(db, post_id)
            if behind is not None:
                saves += [
                    each for each in await queue_store.told_saves_of(db, behind)
                    if each not in saves
                ]
        for save_id in saves:
            await self._tell_posts(save_id)

    async def _tell_posts(self, save_id: int) -> bool:
        """Have the reply of the save *save_id* say how the posts that follow it stand
        (`Replies.follow`); whether any follows it."""
        async with self._replies.telling(save_id):
            async with get_connection(self._db_path) as db:
                save = await queue_store.change_row(db, save_id)
                posts = await queue_store.posts_told_to(db, save_id)
                if save is None or not posts:
                    return False
                # A save made while a post is being sent asks for that post again, in case the job at
                # work read older facts. The reply speaks of the post once, as the latest job has it.
                followed: dict[str, FollowedPost] = {}
                for post in posts:
                    stands = self._followed(post, await self._stuck_ahead(db, post))
                    followed[stands.called] = stands
            await self._replies.follow(save, list(followed.values()))
            return True

    async def _stuck_ahead(self, db: aiosqlite.Connection, post: aiosqlite.Row) -> int | None:
        """The number of the stuck job the post of the change *post* waits behind, once that job
        has its notice; None where it waits behind none, or is itself tried or done."""
        if (post["state"] != ChangeState.QUEUED.value or not post["holds_up"]
                or post["failing_since"] is not None):
            return None
        for each in await queue_store.posts_in_order(db, post["lane"]):
            if each["id"] == post["id"]:
                return None
            if each["failing_since"] is not None and self._notices.told(each, each):
                return int(each["job_id"])
        return None

    def _followed(self, post: aiosqlite.Row, ahead: int | None) -> FollowedPost:
        """How the post of the row *post* (`queue_store.posts_told_to`) stands, *ahead* being the
        stuck job it waits behind (`_stuck_ahead`). It is stuck once its notice is owed
        (`StopNotice.told`)."""
        called = post["called"] or str(post["what"])
        result = json.loads(post["job_result"]) if post["job_result"] else {}
        if post["state"] == ChangeState.DISCARDED.value or (
            post["job_done_at"] is not None and result.get("discarded")
        ):
            return FollowedPost(called, PostStands.DISCARDED)
        if post["state"] in (ChangeState.DROPPED.value, ChangeState.REFUSED.value) or (
            post["job_done_at"] is not None
            and result.get("dropped") and not result.get("stands")
        ):
            return FollowedPost(called, PostStands.UNNEEDED)
        if post["job_done_at"] is not None:
            return FollowedPost(called, PostStands.POSTED)
        if ahead is not None:
            return FollowedPost(called, PostStands.WAITING, behind=ahead)
        if post["failing_since"] is None or not self._notices.told(post, post):
            return FollowedPost(called, PostStands.PENDING)
        return FollowedPost(
            called, PostStands.STUCK, FaultKind(post["fault_kind"]), post["last_failure"] or "a fault",
        )

    def _taken_down(
        self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row] | tuple[aiosqlite.Row, ...]
    ) -> TakenDown | None:
        """What the change's type says it has deleted (`ChangeType.reply_taken_down`), None where
        it says nothing or has no such hook. A hook that raises raises here: its callers
        (`_finish`, through `_told_instead`, and `_taken_down_now`) log it and carry on as for a
        change that took nothing down."""
        change_type = self._types.get(change["kind"])
        if change_type is None or change_type.reply_taken_down is None:
            return None
        return change_type.reply_taken_down(self._outcome_context(change, step_rows))

    async def _taken_down_now(self, change: aiosqlite.Row) -> TakenDown | None:
        """`_taken_down`, read from the change's steps as they stand: for a caller that holds no
        step rows (`Replies.update`, `Replies.answerable_in_place`). A type with no hook is answered
        before any connection is opened. A hook or a read that raises is logged and answers None,
        as for a change that took nothing down: the stop, the lines and the reply stand whatever
        the hook's fault."""
        change_type = self._types.get(change["kind"])
        if change_type is None or change_type.reply_taken_down is None:
            return None
        try:
            async with get_connection(self._db_path) as db:
                return self._taken_down(change, await read_steps(db, change["id"]))
        except Exception:  # noqa: BLE001 — the reply stands whatever its hook's fault
            log.error("could not tell whether %s took down the reply's channel (change %s)",
                      change["what"], change["id"], exc_info=True)
            return None

    async def _told_instead(
        self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row]
    ) -> FollowOn | None:
        """The `channel.tell` follow-on that tells the interaction channel what became of a change
        that took down a channel (`ChangeType.reply_taken_down`), where its reply cannot be updated
        elsewhere: it stood in the channel taken down, or none is held (a bot's change, a restart,
        fourteen minutes on). None otherwise, and with no interaction channel set, where it is
        logged as a warning. A fault reading the hook or the settings raises, for `_finish` to log."""
        taken_down = self._taken_down(change, step_rows)
        if taken_down is None:
            return None
        held = self._replies.updatable(change)
        if held is not None and held.interaction.channel_id != taken_down.channel_id:
            return None
        if CHANNEL_TELL not in self._types:
            raise KeyError(f"no change type {CHANNEL_TELL!r} is registered to tell: {taken_down.told}")
        config = await self._config.get_server_config()
        channel_id = None if config is None else config.interaction_channel_id
        if not channel_id:
            log.warning("no interaction channel is set to tell what became of %s (change %s): %s",
                        change["what"], change["id"], taken_down.told)
            return None
        return FollowOn(
            CHANNEL_TELL,
            {"channel_id": channel_id, "text": taken_down.told},
            f"Telling <#{channel_id}> what became of {change['what']}",
        )


def make_change_queue(
    db_path: str,
    bot: "LeagueBot",
    output_router: "OutputRouter",
    config_service: "LeagueSettings",
    *,
    tiers: "AuthorityTiers",
    clock: Callable[[], datetime] | None = None,
) -> ChangeQueue:
    """The change queue with every part it is made of, complete once made [ARC-LAY-034]: the
    builder's, and the tests'. A part is handed the queue's `now`, and keeps no clock of its
    own."""
    queue: ChangeQueue

    def _now() -> datetime:
        return queue.now()

    locks = QueueLocks()
    tries = Tries()
    order = QueueOrder(now=_now, type_of=lambda kind: queue._types.get(kind))
    replies = Replies(
        db_path, now=_now, locks=locks,
        taken_down=lambda change: queue._taken_down_now(change),
    )
    notices = StopNotice(
        db_path, router=output_router, config_service=config_service, locks=locks,
        replies=replies, tries=tries, now=_now, type_of=lambda kind: queue._types.get(kind),
        name_job=lambda change, steps, job: queue._name_stopped(change, steps, job),
        view=lambda discard: QueueStopView(queue, discard=discard),
        step_context=lambda change, steps, job: queue._step_context(change, steps, job),
    )
    discards = Discards(
        db_path, router=output_router, config_service=config_service, tiers=tiers, locks=locks,
        replies=replies, notices=notices, now=_now,
        type_of=lambda kind: queue._types.get(kind),
        name_job=lambda change, steps, job: queue._name_stopped(change, steps, job),
        owed_pictures=lambda change, row, kept: queue._owed_pictures(change, row, kept),
        ask_on=lambda db, change, follow_on, now: queue._ask_on(db, change, follow_on, now=now),
        undoing=lambda db, save: queue._undoing(db, save),
        tell=ChangeQueue._tell,
        forget_retry=lambda job_id: queue._forget_retry(job_id),
        end_post=lambda change: queue._end_discarded_post(change),
        release=lambda change: queue._release(change),
        wake=lambda: queue._signal.set(),
        compare=lambda db, change, now: queue._compare_after_discard(db, change, now),
        told=lambda unworked: queue._told_of(unworked),
    )
    post_register = PostRegister()
    sorter = FaultSorter()
    wake_up = WakeUp(post_register, now=_now)
    queue = ChangeQueue(
        db_path, bot, output_router, config_service, tiers=tiers, locks=locks,
        replies=replies, order=order, notices=notices, discards=discards, sorter=sorter,
        tries=tries, post_register=post_register, comparer=Comparer(post_register),
        wake_up=wake_up, clock=clock,
    )
    for job in Poster(post_register, sorter).jobs():
        queue.register(job)
    for own in wake_up.jobs():
        queue.register(own)
    return queue
