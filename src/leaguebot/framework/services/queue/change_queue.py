"""The change queue: a change asked for is acknowledged at once and carried out step by step.

`docs/design/architecture.md`, "How a change is carried out", designs it; the core specification's
section of that name holds the rules a league sees. This module holds the engineering decisions,
each pinned by a test in `tests/framework/test_change_queue.py`. The decisions that govern the types a
change is made of, a step's four kinds, its record and a fault's ending, are in `change_types`,
which holds `Step` and `ChangeType`. What is read of the queue's tables by a function of its own,
outside the class (what is in hand, what was ever asked, the job numbering and the emptying of a
restored database), is in `queue_records`.

**A change is a row, and so is each of its steps.** `queued_changes` and `queued_change_steps`
are the queue's own record. A step's mark (`done_at`) is saved in the same transaction as the step's
own writes, its audit records and its log lines, so a stop leaves a step wholly done or not done,
and a restart carries the change on from its first step not done. A step marked done is never run
again.

**One change runs at a time on a lane, in the order asked.** One dispatcher task,
`ChangeQueue._task`, is kept on the instance and started by `start()` (idempotent), from `start_up`
and never from an interaction, so that it inherits no interaction's context. It wakes on the signal
or when the next try falls due and starts one task per lane that has something to do, kept in
`_workers`: `ALWAYS_RUN_LANES`' always (the league's own changes), and at most
`CONVERSATION_LANES_AT_ONCE` conversations' besides, the oldest change first, the rest waiting for
a slot. A league's repair settings (the ones that let it back into the bot, and every setting that
points the bot at a channel; `setting_change` says which) run on the league lane too, and may
overtake a stopped head there [ARC-CHG-028]. A lane's task holds that lane's `_working` lock while
it drains the lane, and has a catch-all of its own, so that a fault outside any change pauses only
its lane (`WORKER_PAUSE_AFTER_FAULT`); the dispatcher holds no lane's lock. The league lane's task
runs once when the queue starts, so that a fault there is met at once. `run_until_idle` is the
tests' loop: serial, one change at a time across lanes, the lowest change id first, taking each
lane's lock as it runs that lane's head, so that a test's drain and the production task never drain
one lane at once. A due time the dispatcher cannot act on, because its lane has a task already or
every conversation slot is taken, is not waited for (`_seconds_to_next_try`): the task ending wakes
it, so it neither spins nor sleeps through.

**One save at a time, across lanes.** SQLite has one writer, so every save the queue makes
(the request's, its acknowledgement's mark, the restart's, a start, an end, a `SAVE` step's, a
mark, a stop, the notice's id, a Retry, a Discard, a finish) holds `ChangeQueue._writing`, an
in-process lock, for the length of the save and no longer. *Rejected:* one worker for every lane,
which holds a conversation behind the league's Discord calls; and SQLite's own busy wait, which
gives up after `_BUSY_TIMEOUT_SECONDS` where a save is held longer. No Discord call is made under
the lock: a save is handed the connection and waits on nothing else. The lock order is
`_working[lane]`, then `_asking`, then `_writing`, and never the other way. Pinned by
`test_two_lanes_saves_never_overlap`.

**A conversation the league ends is found no longer due.** A change type of a conversation's lane
says, through `conversation_open`, whether its conversation still stands, and the worker asks it
before every job, and again in the save of a `SAVE` step or of a record. A job whose conversation
has ended is marked done as dropped, with a line saying so; what a job already sent stands. A job
the lane is already stopped at stays stopped: the bot makes no scheduled try of it once its
conversation has ended (`_choose` clears its `next_try_at`, as a restart does), and a Retry makes a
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
league change type may declare the tables it writes and be confined to them likewise. *Rejected:* trusting each step to
keep to its tables, which a lane's own tests would never catch once the flows are many; and a
separate connection per lane, which SQLite would not make a second writer. Pinned by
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
`ChangeType.overtakes_a_stop` (`_heads`), which `_choose` takes instead of a stopped head and
runs to its own end before the head is tried again, every ordinary change still waiting behind
the head. Whether a kind overtakes a stop is read from the kind itself, `Setting.repairs_the_bot`
set once by `setting_change`, and the queue keeps no list of kinds of its own. Of the lanes that
can run, the head asked first goes first.

**A job that fails stops the queue,** but for the jobs of a settings change (below), and an
overtaking change still runs past its lane's own stopped head. Whatever the
failure, from Discord or from the bot, and whether in a job or in a bot change's check as it starts
(`_stop`), nothing behind the job runs on its lane until it is cleared, save such an overtaking
change: `_choose` runs nothing else of a lane while its head's next job is
stopped and not yet due, and the other lanes carry on. A stop
is the job's own record (`failing_since`, `tries`, `last_failure`, `next_try_at`), the change's
state staying as it was. The bot tries a stopped job again on `RETRY_AFTER`, counted from the first
failure, and says nothing of a try that fails but the last, which says the bot has stopped trying
on its own. A request made while the queue is stopped is queued at the back and says where the
queue is stopped.

**A stop is cleared in three ways:** a try that goes through (the bot's own, or Retry), which
writes one line saying so, or finds the job no longer due, or the change's request refused at its
check, which write a line saying that instead; a league manager's or admin's Retry, at any time; and a league admin's
Discard, which drops that one job, the request's later jobs running on and each checking whether
it is still due, or the whole change where it had not started. Retry and Discard work directly on
the queue's own records, never as changes of their own: the queue is stopped, so a change queued
behind it could not run. Each is a press on the stop notice (`QueueStopView`) and is refused, with
a line, where the presser may not use it or the notice's job no longer stops the queue.

**A job whose loss could stop a season from being started or completed, or would leave the league
no way to put it right, cannot be discarded** (`Step.undiscardable`; the core specification's
[COR-QUE-067]): the arming of a round's timed work, the opening of a round's
results submission, a cancellation's save once its timed work is removed, the closing jobs of a
review, the signup jobs that settle a driver, and the like. Dropping one would leave a round that
never runs or never ends, a driver nobody can settle, or records the bot would go on holding
wrongly, and nothing else puts it right. Its Discard is refused and recorded as any refused press
is, the job stays stopped, and only Retry, or the bot's own tries, clears it. Every such job is one
a Retry can always clear: where its work is no longer owed, its `still_due` drops it or it
completes doing nothing, so that an undiscardable job is never one that can only fail. The notice keeps its Discard button all the same: `QueueStopView` is one
persistent view with fixed `custom_id`s, found again after a restart, and a notice without the
button would need a second view chosen per notice. A change stopped at its check, before any job
ran, sits on its first job, so its Discard is refused where that job cannot be discarded (a round's
results submission opening, a restart's clearing, a signup's review panel), and drops the whole
change where only a later job cannot.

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

**The stop notice is one log-channel message** carrying the stop line and the buttons. It is
posted by the router's `post_notice`, after the stop's save and never on the log-line retry queue
(that would send it again without its buttons), and posted again by the queue, at start-up and on
each pass of the worker, while `notice_message_id` is empty. `strip_view` takes the buttons off
once the job clears.

A notice that has landed whose save of `notice_message_id` failed is kept in memory
(`_unsaved_notices`), and only that save is tried again: the notice is not posted again, and the
admins are not mentioned again. Meanwhile the notice's buttons work and it counts as standing, and
it loses its buttons when its stop clears, as a recorded one does. The memory is lost at a restart:
a restart before the save lands posts the notice again and mentions the admins again, and the first
notice's buttons are refused as those of a notice of no stop and stay on it (accepted).

**A restart leaves a stopped job stopped.** `start()` clears its `next_try_at`, so that only Retry
or Discard moves the queue, and writes one line saying so. A change cut off by the stop, with no job
failed, carries on from its first job not done. Where recording a stop itself fails, nothing is
marked: the worker's catch-all logs it and the job runs again, its failure recorded then.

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
(`leaguebot.framework.utils.catch_up_gate`). A queue never held (every test's, bar those of the hold) asks at once. *Rejected:* refusing a request made during the
catch-up, which would turn away what a league manager asked for a moment after a restart, and
queueing it unchecked, which would decide it against a league the catch-up has not finished
changing. Pinned by `test_a_request_during_the_sweep_waits_until_the_sweep_has_asked_its_own`.

**The acknowledgement is updated, never stored.** The member's interaction is held in memory against
the change id, and only while fewer than 14 minutes (a minute short of Discord's token) have passed
since the acknowledgement. An interaction already answered is acknowledged through a follow-up,
and that message is what the outcome updates. After a restart, or later, nothing is updated and the log channel alone
records the outcome: every change type writes its outcome line as a step.

**A reply that is not a change's can be lent to one.** A command that words and sends its own
reply after asking (`/test-mode advance`) lends it (`lend_reply`) with the ask, which registers it
against the change under the asking lock (`_asking`), once the save has committed and before the
worker can choose the change, so that no change can finish unnoted, and sends it through
`send_lent`; the change's note (`ChangeType.tell_origin`) is then added to it as to the reply of
the change that asked for a follow-on. The fourteen minutes run from the lending, since Discord
counts from the command and an ask can wait. A note arriving while the reply is being sent is added
once it is. *Rejected:* registering by change id after the ask, by which time the change
may have finished; and making the command's reply the change's own, which would change its words
and its refusals. Pinned by `test_a_reply_lent_to_an_ask_is_noted_once_the_change_is_done`.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable, Collection
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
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
    PictureMissed,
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
)
from leaguebot.framework.stores import queue_store
from leaguebot.framework.services.posting.channel_tell_change import KIND as CHANNEL_TELL
from leaguebot.framework.services.queue.audit_service import record_change_on
from leaguebot.framework.services.queue.change_types import (
    Ahead,
    ChangeRefused,
    ChangeType,
    CheckContext,
    DiscardedContext,
    OutcomeContext,
    RefusedContext,
    Step,
    StepContext,
    StepView,
    TakenDown,
)
from leaguebot.framework.services.queue.queue_stop_view import QueueStopView
from leaguebot.framework.utils.in_a_job import running_job
from leaguebot.framework.utils.interaction_errors import (
    UPLOAD_FAULTS,
    describe_fault,
    failure_line,
)
from leaguebot.framework.utils.log_lines import (
    PictureLines,
    cleared_line,
    conversation_ended_line,
    discarded_line,
    held_behind_text,
    hour_line,
    refusal_line,
    refuse,
    reply_reason,
    restart_line,
    retried_line,
    retry_failed_line,
    stop_fault,
    stop_line,
    unposted_picture_lines,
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
    """Raised under `_asking` by an ask that meets the standstill there, to leave the lock and be
    answered as `_stood_against` answers it; caught by `ask` and `ask_after`, which never let it
    out."""


#: How long after the acknowledgement it may still be updated: a minute short of the fifteen
#: Discord's token lasts.
UPDATABLE_FOR = timedelta(minutes=14)

#: How long the worker pauses after a fault outside any change (a locked database, say) before it
#: looks again, so that it neither ends nor spins.
WORKER_PAUSE_AFTER_FAULT = 5.0

#: When the bot tries a stopped job again, in minutes after its first failure. After the last the
#: bot no longer tries on its own, and only Retry or Discard moves the queue.
RETRY_AFTER = (1, 5, 10, 15, 30, 60)

#: How many conversations' lanes have a task at once, beside the league's, which always has its slot.
CONVERSATION_LANES_AT_ONCE = 3

#: How often the stop notice is posted again, once the marks of `RETRY_AFTER` are spent and it has
#: still not landed.
NOTICE_REPOST_EVERY = timedelta(hours=1)


@dataclass
class _Held:
    """A member's interaction held to update, with the follow-up message that acknowledged it
    where the interaction was already answered (a deferred command, a form), None where the
    acknowledgement was its response.

    *told* is what the reply last said, and *notes* what follow-ons have added to it
    (`ChangeType.tell_origin`), which each later update of the change's own carries again; a note
    sent on its own is not among them. A follow-on's own entry is *borrowed* from the change that
    asked for it, or from the one that change was lent it by: the same reply, to add a note to and
    never to update, as of *acknowledged*. A reply *kept* is one the change that was acknowledged
    with it has finished with, held for the later change of kind and key *keep_for*
    (`ChangeQueue.keep_reply`); the change that takes it over is updated through it as of
    *acknowledged*.

    *log_links* keeps, against the id of each job of the change, the link to the log message
    holding the line the job named (`StepResult.linked`), for the outcome to read as
    `StepView.log_link`. Memory alone, like the reply it feeds: a restart loses both, and no table
    carries it. It is keyed by job and stays with a reply kept for a later change.

    *gone* is set once the change has taken down the channel the reply stood in, for a follow-on's
    note to leave it alone too: the follow-on's own steps say nothing of that channel."""

    interaction: discord.Interaction
    message: discord.WebhookMessage | None
    told: str | None = None
    notes: list[str] = field(default_factory=list)
    borrowed: "_Held | None" = None
    acknowledged: datetime | None = None
    keep_for: tuple[str, str] | None = None
    kept: bool = False
    log_links: dict[int, str] = field(default_factory=dict)
    gone: bool = False


@dataclass(frozen=True)
class LentReply:
    """A command's own reply, not a change's, lent to a change the command asks
    (`ChangeQueue.lend_reply`, `ChangeQueue.ask`'s *lent*) and sent through the queue
    (`ChangeQueue.send_lent`), so that the change can add its note to it."""

    held: _Held


@dataclass(frozen=True)
class _Saved:
    """What a step's save queued: the *ids* of its log lines, for delivery once it commits, and
    the id of the one the job named to link to (`StepResult.linked`), None where there is none or
    it was not queued."""

    ids: list[int]
    linked: int | None = None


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
    allowed = {name.lower() for name in writes} | QUEUE_TABLES

    def _authorise(
        action: int, table: str | None, _arg2: str | None, _database: str | None,
        _source: str | None,
    ) -> int:
        if action in _TABLE_WRITES and (table or "").lower() not in allowed:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    await never_lend(db, _authorise)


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


class ChangeQueue:
    """Acknowledges the changes asked for and carries them out one at a time; see the module.

    **It is one class.** Asking, the dispatcher, a change's start and end, a step's run, the stop
    and its notice, Retry and Discard, the audit and the held reply are one state machine around
    one lock order (`_working[lane]`, then `_asking`, then `_writing`) and the attributes they
    share, which every group of methods reads or writes: the saves hold `_writing`, the dispatcher
    reads `_held`, `_trying` and `_retrying`, and a stop is read by the worker, the dispatcher, a
    Retry and a Discard alike. *Rejected:* mixins, which would split the file and leave one state
    machine whose lock order no single class states; and collaborator objects, which would reach
    into the queue's private state or be handed all of it. What reads none of that state is out: the
    types (`change_types`) and the bookkeeping in `queue_records`.
    """

    def __init__(
        self,
        db_path: str,
        bot: "LeagueBot",
        output_router: "OutputRouter",
        config_service: "LeagueSettings",
        *,
        tiers: "AuthorityTiers",
        clock: Callable[[], datetime] | None = None,
    ) -> None:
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
        self._held: dict[int, _Held] = {}
        self._signal = asyncio.Event()
        # One lock per lane, made on first use (`_lock`): held by the lane's worker while it
        # drains the lane.
        self._working: dict[str, asyncio.Lock] = {}
        self._asking = asyncio.Lock()
        # Taken around each save, so that two lanes never write at once; see the module.
        self._writing = asyncio.Lock()
        # The change each lane's worker is carrying out a unit of, by lane, which a Retry or a
        # Discard must not meet under it. Set and read only under `_asking`, so a press and the
        # worker's choice of a change are in one order: either the press is saved before the
        # choice, or it is refused. A lane trying a job refuses only its own presses.
        self._trying: dict[str, int] = {}
        self._task: Optional["asyncio.Task[None]"] = None
        # The task of each lane that has one, by lane; see the module.
        self._workers: dict[str, "asyncio.Task[None]"] = {}
        # Set at start: the league lane's task runs once whether or not it has work.
        self._first_pass = False
        # When each stopped job's notice was last attempted, for the job whose notice has not
        # landed: the schedule of its re-posting. Lost at a restart, which posts it at once.
        self._notice_tried: dict[int, datetime] = {}
        # A stop notice that has landed in the log channel but whose message could not be saved
        # on its job, by job id: the channel, the message and the reasons for undrawn pictures it
        # gave. Posted again would be a second notice, so the save is tried again instead. Lost at
        # a restart; see `_post_notice`.
        self._unsaved_notices: dict[int, tuple[int, int, tuple[tuple[str, str], ...]]] = {}
        # A job a Retry has made due, with who pressed it and when its next try stood before: a
        # Retry that fails writes its own line and leaves the schedule as it was.
        self._retrying: dict[int, tuple[str, str | None]] = {}
        # The hold (`hold`): None until the entry point holds the queue, set when released.
        self._hold: asyncio.Event | None = None
        # The channels of the typed answers whose ask waits out the hold, kept apart from `_held`,
        # which holds the kept replies: each is dropped once its ask is saved or refused.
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
            steps = await self._read_steps(db, change_id)
            cursor = await db.execute("SELECT lane FROM queued_changes WHERE id = ?", (change_id,))
            row = await cursor.fetchone()
        first = next((row["id"] for row in steps if row["done_at"] is None), None)
        stopped = await self._stopped_jobs(lane=row["lane"] if row is not None else None)
        return first, (stopped[0][2]["id"] if stopped else None)

    @property
    def types(self) -> tuple[ChangeType, ...]:
        """The change types made known, which a listener reads to tell whether a turn waits in
        a channel (`typed_turns.turn_waiting`)."""
        return tuple(self._types.values())

    def register(self, change_type: ChangeType) -> None:
        """Make *change_type* known. A `SAVE` step carrying a `record` is refused: it writes in
        its own run. So is a step that both ends on a fault and is undiscardable: it never stops
        a lane to be discarded."""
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
        async with self._asking:
            pass
        lanes = list(self._workers.values())
        if not lanes:
            return True
        _done, pending = await asyncio.wait(lanes, timeout=limit)
        return not pending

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
        """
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

        # The worker passes over this lock to choose its next change, so it cannot pick the
        # change up before its acknowledgement is recorded and the interaction is held.
        async with self._asking:
            if self._standstill_reason is not None:
                raise _StoodStill
            lane = change_type.lane(payload)
            async with self._writing, get_connection(self._db_path) as db:
                await db.execute("BEGIN IMMEDIATE")
                saved = await self._insert(
                    db, change_type, payload, origin=origin, member=member, what=what
                )
                if saved is not None:
                    await db.commit()
                else:
                    await db.rollback()

            if saved is None:
                await self._refuse_repeat(
                    change_type, payload, interaction=interaction, origin=origin,
                    what=what, refusal_what=refusal_what,
                )
                return None
            change_id, first_job = saved
            if lent is not None and lent.held.acknowledged is not None:
                self._lend(change_id, change_type, lent.held, lent.held.acknowledged)
            try:
                await self._acknowledge_saved(
                    change_id, change_type, payload, interaction=interaction, lane=lane,
                    first_job=first_job,
                )
            finally:
                self._signal.set()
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
        check_repeat: bool = True,
    ) -> tuple[int, int | None] | None:
        """Write *change_type*'s change and its opening steps on *db*, whose transaction is open:
        its id and the id of its first job, or None where it repeats the last change asked on its
        lane before that has started, which writes nothing. *check_repeat* is false where the
        caller has made that check already, as `ask_after` does before it writes the first of two."""
        if check_repeat and await self._repeats(db, change_type, payload):
            return None
        change_id = await queue_store.insert_change(
            db, kind=change_type.kind, dedup_key=change_type.key(payload), payload=payload,
            origin=origin, actor_id=getattr(member, "id", None),
            actor_name=None if member is None else str(member),
            actor_display=getattr(member, "display_name", None), what=what,
            lane=change_type.lane(payload),
        )
        first_job: int | None = None
        for position, planned in enumerate(change_type.opening_steps(payload)):
            job_id = await queue_store.insert_job(
                db, change_id, position, planned.name, planned.payload
            )
            if first_job is None:
                first_job = job_id
        return change_id, first_job

    async def _repeats(
        self, db: aiosqlite.Connection, change_type: ChangeType, payload: dict[str, Any]
    ) -> bool:
        """Whether *change_type*'s change repeats the last asked on its lane, not yet started.

        A bookkeeping change (`ChangeType.bookkeeping`) is not "asked for after" anything: the bot
        notes it between two identical requests of a member, which must still be one request.
        """
        skipped = sorted(kind for kind, known in self._types.items() if known.bookkeeping)
        cursor = await db.execute(
            "SELECT dedup_key, state FROM queued_changes WHERE lane = ? "
            f"AND kind NOT IN ({', '.join('?' * len(skipped))}) ORDER BY id DESC LIMIT 1",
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

    async def _acknowledge_saved(
        self,
        change_id: int,
        change_type: ChangeType,
        payload: dict[str, Any],
        *,
        interaction: discord.Interaction | None,
        lane: str,
        first_job: int | None,
    ) -> None:
        """Acknowledge a change just saved to *interaction*, or adopt the reply kept for it.

        The change is saved, so nothing here raises to the request, as `_acknowledge` holds for the
        answer itself: a fault is logged on the host with its traceback and the change goes ahead.
        A fault looking up whether its lane is stopped still answers the member, without naming
        the stop, which the stop notice and the log channel already carry. The queue's own telling
        of a change's outcome never fails the change.
        """
        try:
            if interaction is None:
                self._adopt_kept_reply(change_id, change_type.kind, change_type.key(payload))
                return
            try:
                stopped = await self._stopped_jobs(lane=lane)
            except Exception:  # noqa: BLE001 — the change is saved and goes ahead whatever this does
                log.error(
                    "could not tell whether the queue is stopped ahead of change %s; it is "
                    "acknowledged without saying so", change_id, exc_info=True,
                )
                stopped = []
            await self._acknowledge(
                change_id, change_type, payload, interaction,
                first_job=first_job, stopped_at=stopped[0][2]["id"] if stopped else None,
                lane=lane, overtaking=change_type.overtakes_a_stop,
            )
        except Exception:  # noqa: BLE001 — the change is saved and goes ahead whatever this does
            log.error(
                "could not acknowledge change %s; it goes ahead all the same", change_id,
                exc_info=True,
            )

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

        async with self._asking:
            if self._standstill_reason is not None:
                raise _StoodStill
            lane = change_type.lane(payload)
            async with self._writing, get_connection(self._db_path) as db:
                await db.execute("BEGIN IMMEDIATE")
                first = saved = None
                # The change asked for is checked for a repeat first, for what is written ahead of
                # it would otherwise be the last change on its lane.
                if not await self._repeats(db, change_type, payload):
                    if ahead_due:
                        first = await self._insert(
                            db, ahead_type, ahead.payload, origin=ahead.origin,
                            member=member if ahead.origin is ChangeOrigin.MEMBER else None,
                            what=ahead.what,
                        )
                    saved = await self._insert(
                        db, change_type, payload, origin=origin, member=member, what=what,
                        check_repeat=False,
                    )
                if saved is not None:
                    await db.commit()
                else:
                    await db.rollback()

            if saved is None:
                await self._refuse_repeat(
                    change_type, payload, interaction=interaction, origin=origin,
                    what=what, refusal_what=refusal_what,
                )
                return None
            change_id, first_job = saved
            try:
                if first is not None:
                    await self._acknowledge_saved(
                        first[0], ahead_type, ahead.payload, interaction=None,
                        lane=ahead_type.lane(ahead.payload), first_job=first[1],
                    )
                await self._acknowledge_saved(
                    change_id, change_type, payload, interaction=interaction, lane=lane,
                    first_job=first_job,
                )
            finally:
                self._signal.set()
            return change_id

    def lend_reply(self, interaction: discord.Interaction) -> LentReply:
        """The reply a command is about to send through *interaction*, which it has deferred, to
        lend to a change it asks (`ask`) and to send with `send_lent`. It can be noted for
        `UPDATABLE_FOR` from this call."""
        return LentReply(_Held(interaction, None, acknowledged=self._clock()))

    async def send_lent(self, reply: LentReply, text: str) -> None:
        """Send *text* as the *reply* lent: a private follow-up, with any note that arrived first,
        in as many parts as it needs. The first part's message is kept for the notes that follow,
        and those that arrived while it was being sent are added once it is. A send Discord
        refuses raises, for the command's own failure report."""
        held = reply.held
        text = "\n".join([text, *held.notes])
        held.notes = []
        first, *rest = chunk_message(text)
        message = await held.interaction.followup.send(first, ephemeral=True, wait=True)
        for part in rest:
            await held.interaction.followup.send(part, ephemeral=True)
        held.message = message
        meanwhile, held.notes, held.told = held.notes, [], text
        for note in meanwhile:
            await self._add_note(None, held, note)

    def _lend(
        self, change_id: int, change_type: ChangeType, reply: _Held, acknowledged: datetime
    ) -> None:
        """Lend *reply* to change *change_id*, to note and never to update, where its kind has a
        note to add (`ChangeType.tell_origin`); *acknowledged* is when the reply's time began."""
        if change_type.tell_origin is None:
            return
        self._held[change_id] = _Held(
            reply.interaction, reply.message, borrowed=reply, acknowledged=acknowledged,
        )

    def keep_reply(self, change_id: int, kind: str, key: str) -> None:
        """Keep the reply of change *change_id* once it has finished, for the later change of *kind*
        whose key is *key*, which is asked by the bot and has no interaction of its own to tell the
        member with: an amendment's lapse, asked by a timer five minutes on, tells the manager who
        opened the amendment that it expired. The later change is updated through the reply as long
        as the reply could still be updated (`UPDATABLE_FOR` since it was acknowledged); past that
        the log channel alone tells. A change that holds no reply keeps nothing.

        *Rejected:* a second table of replies, which the register of what is held in memory would
        carry beside `_held`; a kept reply is the same entry, left in `_held` under the finished
        change's id until the later change takes it over, the memory is forgotten, or it could no
        longer be updated: the later change may never come (an amendment cancelled or approved
        asks no lapse), so a kept reply past `UPDATABLE_FOR` is let go whenever one is kept or
        taken over (`_drop_lapsed_kept`). Pinned by
        `test_a_kept_reply_no_later_change_takes_over_is_let_go_once_it_cannot_be_updated`.
        """
        held = self._held.get(change_id)
        if held is not None and held.borrowed is None:
            held.keep_for = (kind, key)

    def _drop_lapsed_kept(self) -> None:
        """Let go of every kept reply that could no longer be updated (see `keep_reply`)."""
        for old_id, held in list(self._held.items()):
            stamp = held.acknowledged
            if held.kept and (stamp is None or self._clock() - stamp >= UPDATABLE_FOR):
                del self._held[old_id]

    def _adopt_kept_reply(self, change_id: int, kind: str, key: str) -> None:
        """Hand the later change *change_id* the reply kept for its kind and key, where one is kept
        and can still be updated; one past that is dropped."""
        self._drop_lapsed_kept()
        for old_id, held in list(self._held.items()):
            if not held.kept or held.keep_for != (kind, key):
                continue
            del self._held[old_id]
            stamp = held.acknowledged
            if stamp is not None and self._clock() - stamp < UPDATABLE_FOR:
                held.keep_for = None
                held.kept = False
                held.told = None
                held.notes = []
                self._held[change_id] = held
                return

    async def _acknowledge(
        self,
        change_id: int,
        change_type: ChangeType,
        payload: dict[str, Any],
        interaction: discord.Interaction,
        *,
        first_job: int | None,
        stopped_at: int | None,
        lane: str = LEAGUE_LANE,
        overtaking: bool = False,
    ) -> None:
        """Tell the member their saved change is under way, and hold the interaction to update.

        The acknowledgement names the request's first job, *first_job*, and where its *lane* is
        stopped, at the job *stopped_at*, says so — that the request runs once that job is
        cleared, or, where *overtaking* (`ChangeType.overtakes_a_stop`), that it runs past the
        stop instead, which stays as it was.

        The change is already saved, so a failed acknowledgement is not the request's failure:
        it is logged with its details, nothing is held and `acknowledged_at` stays unset, and the
        change runs all the same, its outcome standing in the log channel alone. The queue's own
        telling of a change's outcome never fails the change.
        """
        text = (
            f"⏳ {change_type.doing(payload)}. This message will be updated when it is "
            f"done; if it takes longer, the log channel will say so."
        )
        if first_job is not None:
            text += f" It begins with job #{first_job}."
        if stopped_at is not None:
            text += f" {held_behind_text(stopped_at, lane, overtaking=overtaking)}"
        message: discord.WebhookMessage | None = None
        try:
            if interaction.response.is_done():
                # A command or a button that deferred, a form already answered: no response is
                # left to take, so the acknowledgement is a follow-up, and that message is what is
                # updated.
                message = await interaction.followup.send(text, ephemeral=True, wait=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
            async with self._writing, get_connection(self._db_path) as db:
                await queue_store.record_acknowledged(db, change_id, at=self._clock())
                await db.commit()
        except Exception:  # noqa: BLE001 — the change is saved and goes ahead whatever this does
            log.error(
                "could not acknowledge change %s to the member; its outcome stands in the log "
                "channel alone", change_id, exc_info=True,
            )
            return
        self._held[change_id] = _Held(interaction, message, acknowledged=self._clock())

    # ------------------------------------------------------------------
    # The worker
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start the worker, once: a second call does nothing.

        A change a stop cut off, with no job failed, carries on as it was. A job that was stopped
        on a failure stays stopped: its `next_try_at` is cleared, so that after a restart only
        Retry or Discard moves the queue, and one line says so. Every log line saved and never
        tried, which the stop came between the save and the delivery of, is delivered, with no
        interaction to tell if it fails. Any stop notice not saved is posted again, and the view of
        its buttons is registered, so that a notice posted before the restart still works.
        """
        if self._task is not None and not self._task.done():
            return
        self._bot.add_view(QueueStopView(self))
        await self._leave_stopped_jobs_stopped()
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT id FROM pending_messages WHERE failure_reason = '' ORDER BY id"
            )
            never_tried = [row["id"] for row in await cursor.fetchall()]
        await self._router.deliver_queued(never_tried)
        await self._post_missing_notices()
        self._first_pass = True
        self._task = asyncio.create_task(self._work(), name="change-queue")
        self._task.add_done_callback(self._worker_ended)

    async def _stopped_jobs(
        self, *, without_notice: bool = False, lane: str | None = None
    ) -> list[tuple[aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row]]:
        """Every job the queue is stopped at, in job order, each with its change and the change's
        steps; with *without_notice*, only those whose stop notice is not saved (not landed, or
        landed with its save failed), and with *lane*, only those on that lane."""
        missing = " AND s.notice_message_id IS NULL" if without_notice else ""
        on_lane = "" if lane is None else " AND c.lane = ?"
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT c.*, s.id AS job_id FROM queued_change_steps s "
                "JOIN queued_changes c ON c.id = s.change_id "
                "WHERE s.done_at IS NULL AND s.failing_since IS NOT NULL "
                f"AND c.state IN ('QUEUED', 'RUNNING'){missing}{on_lane} ORDER BY s.id",
                () if lane is None else (lane,),
            )
            changes = list(await cursor.fetchall())
            found = []
            for change in changes:
                steps = await self._read_steps(db, change["id"])
                job = next(row for row in steps if row["id"] == change["job_id"])
                found.append((change, steps, job))
        return found

    async def _leave_stopped_jobs_stopped(self) -> None:
        """Clear the `next_try_at` of every stopped job, and queue the line saying the queue is
        still stopped, in one save; the line is delivered with the rest at start-up."""
        lines: list[tuple[int, str]] = []
        for change, steps, job in await self._stopped_jobs():
            name = await self._name_job(change, job, self._step_context(change, steps, job))
            lines.append((job["id"], restart_line(job["id"], name, change["lane"])))
        if not lines:
            return
        async with self._writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                for job_id, line in lines:
                    await queue_store.stop_trying(db, job_id)
                    await self._router.queue_log_on(db, line)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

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

    def _step_context(
        self, change: aiosqlite.Row, step_rows: list[aiosqlite.Row], row: aiosqlite.Row
    ) -> StepContext:
        return StepContext(
            **self._context_fields(change, step_rows),
            step_name=row["name"],
            step_payload=json.loads(row["payload"]),
            tries=row["tries"],
            kept=json.loads(row["result"]) if row["result"] else None,
            reply_updatable=self._held_and_updatable(change) is not None,
            now=self.now(),
        )

    def forget_held(self) -> None:
        """Drop every interaction held to update, and what is remembered of stopped jobs (when
        each notice was tried, and each Retry made), for a pack or a factory reset, which delete
        the changes they belong to."""
        self._held.clear()
        self._notice_tried.clear()
        self._unsaved_notices.clear()
        self._retrying.clear()

    async def stop(self) -> None:
        """Stop the dispatcher and every lane's task, leaving any change where it stood for the
        next start."""
        task, self._task = self._task, None
        if task is None:
            return
        tasks = [task, *self._workers.values()]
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
        """Start a task for each lane that has something to do and none: `ALWAYS_RUN_LANES`'
        always, and a conversation's while fewer than `CONVERSATION_LANES_AT_ONCE` have one, the
        oldest change first. A lane has something to do where its head can run now, or a stop
        notice of its own is due to be posted again. While the queue stands still, none."""
        if self._standstill_reason is not None:
            return
        async with get_connection(self._db_path) as db:
            heads = await self._heads(db, None)
        wanted = [change["lane"] for change, job in heads if not self._waits_for_a_try(job)]
        for change, _steps, job in await self._stopped_jobs(without_notice=True):
            if self._notice_due(job) <= self._clock():
                wanted.append(change["lane"])
        if self._first_pass:
            self._first_pass = False
            wanted.insert(0, LEAGUE_LANE)
        conversations = sum(1 for lane in self._workers if lane not in ALWAYS_RUN_LANES)
        for lane in dict.fromkeys(sorted(wanted, key=lambda each: each not in ALWAYS_RUN_LANES)):
            if lane in self._workers:
                continue
            if lane not in ALWAYS_RUN_LANES:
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
        and it looks again after."""
        while True:
            try:
                await self.run_until_idle(lane=lane)
                return
            except Exception:  # noqa: BLE001 — a fault outside any change must not end the lane
                log.error("the change queue's worker of lane %s met a fault and carries on",
                          lane, exc_info=True)
                await asyncio.sleep(WORKER_PAUSE_AFTER_FAULT)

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
        conversations = sum(1 for lane in self._workers if lane not in ALWAYS_RUN_LANES)

        def _counts(lane: str) -> bool:
            if lane in self._workers:
                return False
            return lane in ALWAYS_RUN_LANES or conversations < CONVERSATION_LANES_AT_ONCE

        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT c.lane, s.next_try_at FROM queued_change_steps s "
                "JOIN queued_changes c ON c.id = s.change_id "
                "WHERE s.done_at IS NULL AND s.next_try_at IS NOT NULL "
                "AND c.state IN ('QUEUED', 'RUNNING')"
            )
            rows = list(await cursor.fetchall())
        times = [datetime.fromisoformat(row["next_try_at"]) for row in rows
                 if _counts(row["lane"])]
        times += [
            self._notice_due(job) for change, _steps, job in
            await self._stopped_jobs(without_notice=True) if _counts(change["lane"])
        ]
        if not times:
            return None
        return max((min(times) - self._clock()).total_seconds(), 0.05)

    def _notice_due(self, job: aiosqlite.Row) -> datetime:
        """When the stop notice of *job*, which has not landed, is next to be posted: at once where
        it has not been tried since the bot started, then at the first retry mark after the last
        attempt, and hourly once the marks are spent."""
        tried = self._notice_tried.get(job["id"])
        if tried is None:
            return self._clock()
        since = datetime.fromisoformat(job["failing_since"])
        marks = (since + timedelta(minutes=minutes) for minutes in RETRY_AFTER)
        return next((mark for mark in marks if mark > tried), tried + NOTICE_REPOST_EVERY)

    async def run_until_idle(self, *, steps: int | None = None, lane: str | None = None) -> None:
        """Carry out what can run now, in order: until nothing can, or *steps* steps are done.

        On *lane*, that lane alone, holding its lock for the length of the drain, as a lane's task
        does. Without one, every lane, serially: the head asked first goes first, each taking its
        lane's lock as it runs, which is the tests' runner.
        """
        if lane is not None:
            async with self._lock(lane):
                if await self._drain(lane, steps) and self._standstill_reason is None:
                    await self._post_missing_notices(lane)
            return
        done = 0
        while True:
            head = await self._next_lane()
            if head is None:
                break
            async with self._lock(head):
                progress = await self._advance(head)
            if progress:
                done += 1
                if steps is not None and done >= steps:
                    return
        for each in sorted({change["lane"] for change, _s, _j in
                            await self._stopped_jobs(without_notice=True)}):
            async with self._lock(each):
                await self._post_missing_notices(each)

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

    def _lock(self, lane: str) -> asyncio.Lock:
        return self._working.setdefault(lane, asyncio.Lock())

    async def _next_lane(self) -> str | None:
        """The lane of the change to work on next, across lanes; None where nothing can run."""
        async with self._asking, get_connection(self._db_path) as db:
            change = await self._choose(db)
        return None if change is None else str(change["lane"])

    async def _advance(self, lane: str) -> bool | None:
        """Do the next unit of work on *lane*, its lock held: start a change, run a job, or finish
        a change.

        Returns True where a job was done, False for other progress, and None where nothing
        can run now.
        """
        async with self._asking, get_connection(self._db_path) as db:
            change = await self._choose(db, lane)
            if change is None:
                return None
            self._trying[change["lane"]] = change["id"]
            try:
                step_rows = await self._read_steps(db, change["id"])
            except BaseException:
                self._trying.pop(change["lane"], None)
                raise
        try:
            return await self._carry_out(change, step_rows)
        finally:
            self._trying.pop(change["lane"], None)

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
        if change["state"] == ChangeState.QUEUED.value:
            return await self._start(change, change_type, pending)
        if pending is None:
            await self._finish(change, step_rows)
            return False
        return await self._run_step(change, change_type, step_rows, pending)

    async def _heads(
        self, db: aiosqlite.Connection, lane: str | None
    ) -> list[tuple[aiosqlite.Row, aiosqlite.Row | None]]:
        """The head of each lane (or of *lane* alone), oldest first, each with its next job not
        done. A lane's head is its RUNNING change, as one resumed after a stop, else its QUEUED
        change with the lowest id, which nothing on that lane overtakes — save a change of a kind
        marked `ChangeType.overtakes_a_stop`, listed ahead of the head so `_choose` takes it
        first (the head and every ordinary change still wait behind it): a QUEUED one once the
        head is stopped and not yet due, or one already RUNNING past the stop
        (`overtook_a_stop`), whether or not the head is due by now. Looking for the latter
        whenever the head's own lane carries a RUNNING `overtook_a_stop` change, due or not,
        keeps that change from being interleaved with the head's own jobs once the head's try
        falls due in turn: the head waits for the overtaking change to finish, exactly as every
        other change behind it does."""
        on_lane = "" if lane is None else " AND c.lane = ?"
        cursor = await db.execute(
            "SELECT * FROM queued_changes c WHERE c.state IN ('RUNNING', 'QUEUED') AND c.id = ("
            "SELECT h.id FROM queued_changes h WHERE h.lane = c.lane "
            "AND h.state IN ('RUNNING', 'QUEUED') ORDER BY h.state = 'RUNNING' DESC, h.id LIMIT 1)"
            f"{on_lane} ORDER BY c.id",
            () if lane is None else (lane,),
        )
        heads = []
        for change in await cursor.fetchall():
            job = await self._next_job(db, change["id"])
            if self._waits_for_a_try(job) or await self._overtake_in_progress(db, change):
                overtaking = await self._overtaking_change(db, change)
                if overtaking is not None:
                    heads.append((overtaking, await self._next_job(db, overtaking["id"])))
            heads.append((change, job))
        return heads

    async def _overtake_in_progress(self, db: aiosqlite.Connection, head: aiosqlite.Row) -> bool:
        """Whether *head*'s lane carries a change already RUNNING past the stop
        (`overtook_a_stop`): it must be let finish before the head is tried again, so that its
        own jobs are never interleaved with the head's."""
        cursor = await db.execute(
            "SELECT 1 FROM queued_changes WHERE lane = ? AND id > ? "
            "AND state = 'RUNNING' AND overtook_a_stop = 1 LIMIT 1",
            (head["lane"], head["id"]),
        )
        return await cursor.fetchone() is not None

    async def _next_job(self, db: aiosqlite.Connection, change_id: int) -> aiosqlite.Row | None:
        cursor = await db.execute(
            "SELECT id, failing_since, next_try_at FROM queued_change_steps "
            "WHERE change_id = ? AND done_at IS NULL ORDER BY position LIMIT 1",
            (change_id,),
        )
        return await cursor.fetchone()

    async def _overtaking_change(
        self, db: aiosqlite.Connection, head: aiosqlite.Row
    ) -> aiosqlite.Row | None:
        """The oldest change behind *head*, stopped, on *head*'s lane, that is QUEUED or already
        running past the stop (`overtook_a_stop`), whose kind overtakes a stop; None where there
        is none, or its own next job also waits for a try."""
        cursor = await db.execute(
            "SELECT * FROM queued_changes WHERE lane = ? AND id > ? "
            "AND (state = 'QUEUED' OR (state = 'RUNNING' AND overtook_a_stop = 1)) "
            "ORDER BY id",
            (head["lane"], head["id"]),
        )
        for change in await cursor.fetchall():
            change_type = self._types.get(change["kind"])
            if change_type is None or not change_type.overtakes_a_stop:
                continue
            job = await self._next_job(db, change["id"])
            return None if self._waits_for_a_try(job) else change
        return None

    def _waits_for_a_try(self, job: aiosqlite.Row | None) -> bool:
        """Whether a head's next job is stopped and not yet due: its lane runs nothing."""
        if job is None or job["failing_since"] is None:
            return False
        return job["next_try_at"] is None or (
            datetime.fromisoformat(job["next_try_at"]) > self._clock()
        )

    async def _choose(
        self, db: aiosqlite.Connection, lane: str | None = None
    ) -> aiosqlite.Row | None:
        """The change to work on next, in strict order within each lane, on *lane* or across
        lanes.

        A lane whose head's next job is stopped and not yet due (its `next_try_at` in the future,
        or none left) is not runnable and holds only itself, save for a queued change behind it
        that overtakes a stop (`_heads`), which is taken instead; the stopped head stays stopped
        and nothing else on the lane runs meanwhile. Of the runnable lanes' heads the one asked
        first, the lowest id, is taken, so that one runner carrying out one change at a time is
        deterministic. None while the queue stands still (`stand_still`).
        """
        if self._standstill_reason is not None:
            return None
        for change, job in await self._heads(db, lane):
            if self._waits_for_a_try(job):
                continue
            if (
                job is not None and job["failing_since"] is not None
                and job["id"] not in self._retrying and await self._conversation_over(db, change)
            ):
                # Due for a try of its own, but its conversation has ended: no try is made, so
                # that it cannot post into a conversation the league has taken down. It waits,
                # as a stop does after a restart, for Retry or Discard.
                async with self._writing:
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

    @staticmethod
    async def _read_steps(db: aiosqlite.Connection, change_id: int) -> list[aiosqlite.Row]:
        cursor = await db.execute(
            "SELECT * FROM queued_change_steps WHERE change_id = ? ORDER BY position",
            (change_id,),
        )
        return list(await cursor.fetchall())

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
            async with self._asking, get_connection(self._db_path) as db:
                over = await self._conversation_over(db, change)
            if over:
                # The change belongs to a conversation the league has ended, which is why its
                # check fails: a turn that has not started is no longer due, as one that has is
                # (R4), not a refusal with a line of its own in the log channel.
                await self._drop_ended(change, pending, verdict)
                return False

        if change["origin"] == ChangeOrigin.MEMBER.value:
            await self._refuse(change, verdict, pending)
        elif verdict.kind is VerdictKind.NOT_DUE:
            await self._drop(change, verdict.reason, pending, line=verdict.line)
        else:
            await self._stop(change, pending, ChangeRefused(verdict.reason or verdict.reply))
        return False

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
        await self._router.deliver_queued(ids, interaction=self._answerable(change))
        await self._strip_stop(pending)
        await self._update_reply(change, reply)
        self._release(change)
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
        async with self._writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                started = await queue_store.start_change(db, change["id"], overtaking=overtaking)
                if started and stopped and pending is not None:
                    await queue_store.start_tries_afresh(db, pending["id"])
                    line_id = await self._router.queue_log_on(
                        db, went_through_line(pending["id"], change["what"], change["lane"])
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
            await self._router.deliver_queued(ids, interaction=self._answerable(change))
            await self._strip_notice(pending)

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
                        self._held_and_updatable(change) is not None,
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
        await self._router.deliver_queued(ids, interaction=self._answerable(change))
        await self._strip_stop(pending)
        await self._update_reply(change, reply)
        self._release(change)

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
        await self._router.deliver_queued(ids, interaction=self._answerable(change))
        await self._strip_stop(pending)
        self._release(change)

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
        await self._router.deliver_queued(ids, interaction=self._answerable(change))
        await self._strip_stop(pending)
        if change["origin"] == ChangeOrigin.MEMBER.value:
            await self._update_reply(change, _refusal_text(verdict))
        self._release(change)

    @staticmethod
    def _cleared(
        change: aiosqlite.Row, pending: aiosqlite.Row | None, why: str
    ) -> str | None:
        """The line saying the stop at the change's first job clears, *why*; None where that job
        was not stopped."""
        if pending is None or pending["failing_since"] is None:
            return None
        return cleared_line(pending["id"], change["what"], why, change["lane"])

    async def _strip_stop(self, pending: aiosqlite.Row | None) -> None:
        """Take the buttons off the stop notice of the job *pending*, once its stop has cleared
        without the job going through, and forget a Retry under way on it."""
        if pending is None or pending["failing_since"] is None:
            return
        self._retrying.pop(pending["id"], None)
        await self._strip_notice(pending)

    def _notice_of(self, row: aiosqlite.Row) -> tuple[int, int] | None:
        """Where the stop notice of the job *row* is (channel id, message id), and forget the
        queue's memory of it: the message saved on the job, else the one that has landed but whose
        save failed (`_unsaved_notices`); None where the job has no notice. Called once the job's
        stop has cleared, so that the notice loses its buttons whether or not its save landed."""
        unsaved = self._unsaved_notices.pop(row["id"], None)
        if row["notice_message_id"] is not None:
            return (row["notice_channel_id"], row["notice_message_id"])
        return None if unsaved is None else unsaved[:2]

    async def _strip_notice(self, row: aiosqlite.Row) -> None:
        """Take the buttons off the stop notice of the job *row*, where it has one (`_notice_of`)."""
        notice = self._notice_of(row)
        if notice is not None:
            await self._router.strip_view(*notice)

    async def _end(
        self,
        change: aiosqlite.Row,
        state: ChangeState,
        *lines: str,
        follow_ons: tuple[FollowOn, ...] = (),
    ) -> list[int]:
        """Mark the change *state*, with each of *lines* saved on the retry queue and each of
        *follow_ons* asked for, in the same save. Returns the lines' ids, for delivery once saved. A change removed under the
        worker is left, and its lines unwritten."""
        ids: list[int] = []
        async with self._writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                if await queue_store.set_state(db, change["id"], state):
                    for line in lines:
                        line_id = await self._router.queue_log_on(db, line)
                        if line_id is not None:
                            ids.append(line_id)
                    for follow_on in follow_ons:
                        await self._ask_on(db, change, follow_on)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return ids

    def _release(self, change: aiosqlite.Row) -> None:
        """Let go of the change's interaction, unless it is kept for a later change
        (`keep_reply`), and wake the worker for what comes next."""
        held = self._held.get(change["id"])
        if held is not None and held.keep_for is not None:
            held.kept = True
            self._drop_lapsed_kept()
        else:
            self._held.pop(change["id"], None)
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
        held = self._held.get(change["id"])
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
                    None if held is None else held.log_links.get(row["id"]),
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
            if step.kind is StepKind.SAVE:
                async with self._writing:
                    # Asked again with the lock held: a save of another lane may have landed
                    # since the check above, and none can land between this one and the save.
                    due_again = recheck.due is None or await recheck.due()
                    async with get_connection(self._db_path) as db:
                        await db.execute("BEGIN IMMEDIATE")
                        try:
                            due_again = due_again and (
                                recheck.still_open is None or await recheck.still_open(db)
                            )
                            if due_again:
                                await _confine(db, change_type.writes)
                            if due_again:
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
                return await self._delivered(change, saved, row)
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
            else:
                log.log(self._failure_level(row), "job %s (%r) of %s raised (change %s)",
                        row["id"], row["name"], change["what"], change["id"], exc_info=error)
            return await self._step_failed(change, step, ctx, row, error, produced)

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
        async with self._writing:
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
        not be saved has told its reasons all the same (`_unsaved_notices`)."""
        unsaved = self._unsaved_notices.get(row["id"])
        if unsaved is not None:
            kept = with_reasons_told(kept or {}, unsaved[2])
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
        self, change: aiosqlite.Row, saved: _Saved | None, row: aiosqlite.Row
    ) -> bool:
        """Deliver the lines the save of the job *row* wrote, keep the link to the one it named
        for the outcome (`_Held.log_links`), and take the buttons off its stop notice where it
        had one; False where the save was not made."""
        if saved is None:
            return False
        links = await self._router.deliver_queued(
            saved.ids, interaction=await self._answerable_in_place(change)
        )
        self._keep_link(change["id"], row["id"], saved.linked, links)
        await self._strip_notice(row)
        return True

    def _keep_link(self, change_id: int, job_id: int, linked: int | None, links: object) -> None:
        """Keep, against the job *job_id*, the link to the line *linked* that *links*, what the
        delivery gave, holds, for the change's reply (`_Held.log_links`)."""
        held = self._held.get(change_id)
        # A router stood in for by a mock hands back no mapping: no link, and the reply still goes.
        if held is not None and linked is not None and isinstance(links, dict):
            link = links.get(linked)
            if link is not None:
                held.log_links[job_id] = link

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
        """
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

    @staticmethod
    def _fault_kind(error: BaseException, missed: tuple[PictureMissed, ...] = ()) -> str:
        """The kind of fault *error* is, as a stop line names it: in plain words
        (`describe_fault`: that the bot could not read or write its database, that Discord refused
        or failed a request, that Discord could not be reached or did not answer, or an internal
        fault), never the exception's type or message; or the reason for a bot change its check
        refused; for a failure a job gave Discord, the plain words for the failure that caused it
        where it names one, else its reason.

        After the kind, the stop notice and a failed Retry's line say why each picture the job
        keeps as *missed* was not posted and what became of its text, then what a job adds of what
        its failure leaves (`StepFailedOnDiscord.notice`): the amendment's check-in call says what
        is left for the round (`log_lines.stop_fault`)."""
        if isinstance(error, ChangeRefused):
            return str(error)
        if isinstance(error, StepFailedOnDiscord):
            cause = error.__cause__
            kind = error.reason if cause is None else describe_fault(cause)
            return stop_fault(kind, missed, error.notice)
        return stop_fault(describe_fault(error), missed)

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

        A job that fails stops the queue until it is cleared, and every kind of failure does.
        The first failure is saved in one save, then posted to the log channel as the stop notice
        (`log_lines.stop_line`, with the Retry and Discard buttons: `_post_notice`), and the
        member's acknowledgement is told, where it can still be updated. The caller has put the
        traceback in the host's log, as the catch-all it is. The job is tried again on the
        schedule, `RETRY_AFTER`, counted from that first failure; a try that fails moves it to
        the next mark and writes no line, but for the last, which writes one saying the bot has
        stopped trying on its own, and leaves no try.
        A Retry's try that fails (`retry`) writes one line naming the presser and the kind of
        fault instead, and leaves the schedule as it stood. A partial result a failure carries
        is kept on the job, as is the result of a step whose record raised (*partial*); the record a
        failure carries (`StepFailedOnDiscord.record`) is written in the same save. *row* is the job, or for a check
        that fails before the change starts, the change's first job not done; *job* names it,
        the change's own words where none is given.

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
        marks = (since + timedelta(minutes=minutes) for minutes in RETRY_AFTER)
        next_try = next((mark for mark in marks if mark > now), None)
        if partial is None and isinstance(error, StepFailedOnDiscord):
            partial = error.result
        # What the job keeps once this try is recorded (`queue_store.record_failed_try`): formed
        # afresh at each try, as each failure overwrites the last [COR-QUE-089].
        before_this = json.loads(row["result"]) if row["result"] else None
        held = partial or before_this
        kind = self._fault_kind(error, drawn_kept(held).missed)
        named = job if job is not None else what
        line = hour_line(row["id"], named) if not first and next_try is None else None
        # Read, not popped: the entry goes once the save has committed, so a save that raises
        # leaves it for the try the worker makes again, which is still the Retry's.
        retried = self._retrying.get(row["id"])
        if retried is not None:
            # A Retry's try that fails is no mark of the schedule: it leaves it as it was.
            presser, before = retried
            next_try = None if before is None else datetime.fromisoformat(before)
            line = retry_failed_line(presser, row["id"], named, kind, change["lane"])
        # What has been told stays marked through the try, and a failed Retry's line tells what
        # this try gave.
        if held is not None:
            told = reasons_told(before_this)
            if retried is not None:
                told = (*told, *reasons_of(held))
            if told:
                partial = with_reasons_told(held, told)
        ids: list[int] = []
        async with self._writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                recorded = await queue_store.record_failed_try(
                    db, row["id"], tries=row["tries"] + 1, failing_since=since, failure=kind,
                    next_try=next_try, partial=partial,
                )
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
        await self._router.deliver_queued(ids, interaction=await self._answerable_in_place(change))
        if first:
            await self._post_notice(change, row["id"], named, kind, reasons_of(held))
            await self._update_reply(
                change,
                f"❌ {what[:1].upper() + what[1:]} is stopped at job #{row['id']} and will be "
                f"tried again.",
            )

    # ------------------------------------------------------------------
    # The stop notice
    # ------------------------------------------------------------------

    async def _post_notice(
        self, change: aiosqlite.Row, job_id: int, job: str, fault: str,
        reasons: tuple[tuple[str, str], ...] = (),
    ) -> None:
        """Post the stop notice of the job *job_id*, named *job* and failing with *fault*, to the
        log channel with its Retry and Discard buttons, and keep where it landed on the job, with
        the *reasons* for undrawn pictures that *fault* gives, marked as told.

        Never raises: where the post fails the stop stands (the router has told the member), the
        attempt is noted and `_post_missing_notices` tries again on its schedule. A notice that
        lands but whose save fails is kept in `_unsaved_notices`, and the schedule then tries only
        the save, through here again, posting nothing and mentioning no one. A restart forgets
        that memory, so the notice is posted again, the admins mentioned again and the first
        notice's buttons left refused and on (accepted). The notice goes
        through the router's `post_notice`, which never puts it on the log lines' retry queue, as
        that would send it again without its buttons. The queue's own telling, of an outcome, a
        stop or a press, never undoes what it tells: the stop stands.
        """
        self._notice_tried[job_id] = self._clock()
        try:
            landed = self._unsaved_notices.get(job_id)
            if landed is None:
                admins = await self._admins_to_notify(change["lane"])
                message = await self._router.post_notice(
                    stop_line(job_id, job, change["what"], self._named(change), fault,
                              change["lane"], admins=admins,
                              discard_warning=await self._discard_warning(change, job_id)),
                    QueueStopView(self),
                    interaction=await self._answerable_in_place(change),
                    mention_role=admins,
                )
                if message is None:
                    return
                landed = (message.channel.id, message.id, reasons)
                self._unsaved_notices[job_id] = landed
            await self._keep_notice(job_id, *landed)
            self._unsaved_notices.pop(job_id, None)
        except Exception:  # noqa: BLE001 — the stop stands; the notice, or its save, is tried again
            log.error("could not post the stop notice of job %s (change %s)", job_id,
                      change["id"], exc_info=True)

    async def _discard_warning(self, change: aiosqlite.Row, job_id: int) -> str | None:
        """The stop notice's warning of what a Discard of the job *job_id* leaves, where its step
        has one (`Step.discard_warning`), else None."""
        change_type = self._types.get(change["kind"])
        if change_type is None:
            return None
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT name FROM queued_change_steps WHERE id = ?", (job_id,)
            )
            row = await cursor.fetchone()
        step = None if row is None else change_type.steps.get(row["name"])
        return None if step is None else step.discard_warning

    async def _keep_notice(
        self, job_id: int, channel_id: int, message_id: int,
        reasons: tuple[tuple[str, str], ...],
    ) -> None:
        """Save where the stop notice of the job *job_id* landed, on the job, and mark the
        *reasons* for undrawn pictures it gave as told. Raises where the save fails: the caller,
        `_post_notice`, answers for it."""
        async with self._writing, get_connection(self._db_path) as db:
            await queue_store.record_stop_notice(
                db, job_id, channel_id=channel_id, message_id=message_id
            )
            if reasons:
                cursor = await db.execute(
                    "SELECT result FROM queued_change_steps WHERE id = ?", (job_id,)
                )
                row = await cursor.fetchone()
                if row is not None and row["result"]:
                    await queue_store.record_kept(
                        db, job_id, with_reasons_told(json.loads(row["result"]), reasons)
                    )
            await db.commit()

    async def _admins_to_notify(self, lane: str) -> int | None:
        """The league admins' role, where a stop notice of *lane* is to mention it, else None.

        A league stop always mentions them; a conversation's only where no other conversation's
        stop notice stands (one that has landed, saved or not, on a job still stopped), so that a
        burst of conversations notifies them once. Asked only of a notice that has not landed, so a
        re-post, which is the first landing where the first post was refused, mentions them. A
        notice that has landed but whose save failed (`_unsaved_notices`) stands, as a saved one
        does. A retried save, like the hour's and the restart's lines, mentions nobody.
        """
        config = await self._config.get_server_config()
        role = None if config is None else config.league_admin_role_id
        if role is None or lane == LEAGUE_LANE:
            return role
        unsaved = list(self._unsaved_notices)
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT 1 FROM queued_change_steps s JOIN queued_changes c ON c.id = s.change_id "
                "WHERE s.done_at IS NULL AND s.failing_since IS NOT NULL "
                f"AND (s.notice_message_id IS NOT NULL OR s.id IN ({','.join('?' * len(unsaved))})) "
                "AND c.state IN ('QUEUED', 'RUNNING') "
                "AND c.lane <> ? AND c.lane <> ? LIMIT 1",
                (*unsaved, LEAGUE_LANE, lane),
            )
            standing = await cursor.fetchone()
        return None if standing is not None else role

    async def _post_missing_notices(self, lane: str | None = None) -> None:
        """Post again the stop notice of every stopped job whose notice is not saved, where it
        is due (a job whose notice landed but is not saved has only its save tried again, through
        `_post_notice`): at start-up and at the end of each pass of a lane's worker, no more often
        than the retry marks (`_notice_due`) and hourly once they are spent.

        On *lane*, that lane's alone, the caller holding its lock; without one, every lane's, which
        only the start does, before any lane has a task."""
        for change, steps, job in await self._stopped_jobs(without_notice=True, lane=lane):
            if self._notice_due(job) > self._clock():
                continue
            name = await self._name_job(change, job, self._step_context(change, steps, job))
            kept = json.loads(job["result"]) if job["result"] else None
            await self._post_notice(
                change, job["id"], name, job["last_failure"] or "a fault", reasons_of(kept)
            )

    # ------------------------------------------------------------------
    # Retry and Discard
    # ------------------------------------------------------------------

    async def retry(
        self, notice_message_id: int | None, interaction: discord.Interaction
    ) -> None:
        """Retry on the stop notice *notice_message_id*, pressed through *interaction*.

        The queue is stopped, so a Retry works directly on the queue's own records and is not
        itself queued. It is a league manager's or a league admin's, at any time, and is refused,
        privately and with a line in the log channel, to anyone else and where the notice's job
        no longer stops the queue (it cleared, was discarded, or went with a pack), and where the
        worker is trying the job's change at that moment, as a Discard is. Otherwise the
        job is made due now, the worker is woken, the presser is told and the log names them.
        The try is the worker's, in the order of the queue: where it fails, `_stop` records it.
        """
        found = await self._stopped_at(notice_message_id)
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
                "⛔ That job no longer stops the queue, so there is nothing to retry.",
                what=what,
            )
            return
        presser = interaction_member(interaction)
        # Under `_asking`, as a Discard is: the worker holds it as it chooses a change and sets
        # `_trying` under it, so a Retry is saved before the worker chooses, or finds the change
        # in hand and is refused. A press saved while a try is under way would leave its entry
        # behind once the try had cleared the stop, and a later failure would be read as the
        # Retry's.
        async with self._asking:
            if self._trying.get(found[0]["lane"]) == found[0]["id"]:
                await refuse(
                    interaction,
                    f"⛔ Job #{found[2]['id']} is being tried now. Press Retry again once the "
                    f"try has ended, if it still stops the queue.",
                    what="Retry of a stopped job",
                )
                return
            found = await self._stopped_at(notice_message_id)
            if found is None:
                await refuse(
                    interaction,
                    "⛔ That job no longer stops the queue, so there is nothing to retry.",
                    what=what,
                )
                return
            change, steps, job = found
            name = await self._name_job(change, job, self._step_context(change, steps, job))
            before = (
                self._retrying[job["id"]][1] if job["id"] in self._retrying else job["next_try_at"]
            )
            async with self._writing, get_connection(self._db_path) as db:
                await db.execute("BEGIN IMMEDIATE")
                try:
                    line_id = None
                    if await queue_store.set_next_try(db, job["id"], at=self._clock()):
                        line_id = await self._router.queue_log_on(
                            db, retried_line(presser, job["id"], name, change["what"])
                        )
                    await db.commit()
                except BaseException:
                    await db.rollback()
                    raise
            self._retrying[job["id"]] = (presser, before)
            # Delivered under the lock the worker takes to choose its next change, so that the
            # line saying the job is tried again stands above whatever its try then writes.
            await self._router.deliver_queued([] if line_id is None else [line_id],
                                              interaction=interaction)
        await self._tell(interaction, f"🔁 Job #{job['id']} ({name}) is being tried again now.")
        self._signal.set()

    async def _stopped_at(
        self, notice_message_id: int | None
    ) -> tuple[aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row] | None:
        """The job the stop notice *notice_message_id* is of, with its change and the change's
        steps, where it still stops the queue; None where it does not.

        A notice is found by the message saved on its job, or by the queue's memory of one that
        has landed but whose save failed (`_unsaved_notices`), so that its buttons work meanwhile.
        A restart forgets that memory: the notice is then posted again and the first one's
        buttons are refused, as a notice of no stop (accepted; see `_post_notice`)."""
        if notice_message_id is None:
            return None
        for found in await self._stopped_jobs():
            unsaved = self._unsaved_notices.get(found[2]["id"])
            if notice_message_id in (found[2]["notice_message_id"],
                                     None if unsaved is None else unsaved[1]):
                return found
        return None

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
        """Discard on the stop notice *notice_message_id*, pressed through *interaction*.

        Like Retry it works directly on the queue's own records, and it is refused in the same
        two cases, and also to anyone who is not a league admin, and where the worker is trying
        the job's change at that moment (the press is then to be made again once the try has
        ended: a job being tried is not dropped under the worker). It is refused, too, where the
        job's step is marked undiscardable (`Step.undiscardable`): the refusal is private, with
        one line in the log channel as any refused press has, says what would follow from
        dropping the job, and saves nothing, so that the job stays stopped and only Retry moves
        the queue on. Otherwise one save drops the job alone: it is marked done with the result
        `{"discarded": {"by", "at"}}` and what a failure had kept of its partial result, so that the change's outcome tells what was not
        done, the mark holding as `standing` a link to each message the job left standing, where
        it left any (`StepView.left_standing`), and the request's later jobs run on; a change that had not started, which stopped
        at its check, ends DISCARDED whole. The same save writes the log line naming the admin,
        job #N and what was not done, and the `CHANGE_JOB_DISCARDED` audit record. Then the
        worker is woken and the notice loses its buttons.

        A press that is not refused at once is acknowledged, then waits for the stopped lane's own
        lock (`_working`, before `_asking`, as the lock order has it), which a repair running past
        the stop may hold for a while. The job is read again and saved under both; `_asking` is
        let go, and the lines are delivered with the lane's lock still held, so that the lane's
        worker cannot finish the change, and write its reply, before the lines are in the log
        channel, while no other lane's request waits for it. Pinned by
        `test_a_discard_does_not_hold_up_another_lane_while_it_tells_the_log` and
        `test_a_discard_pressed_while_a_repair_runs_past_the_stop_is_answered_at_once`
        (`tests/framework/test_change_queue_drawn.py`).
        """
        found = await self._stopped_at(notice_message_id)
        what = "Discard of a stopped job" if found is None else f"Discard of job #{found[2]['id']}"
        config = await self._config.get_server_config()
        member = interaction.user
        tiers = self._tiers
        if not isinstance(member, discord.Member) or not tiers.is_league_admin(config, member):
            await refuse(
                interaction, "⛔ Only a league admin may discard a stopped job.", what=what
            )
            return
        if found is None:
            await refuse(
                interaction,
                "⛔ That job no longer stops the queue, so there is nothing to discard.",
                what=what,
            )
            return
        change = found[0]
        refusal = await self._undiscardable_refusal(*found)
        if refusal is not None:
            await refuse(interaction, refusal, what=what)
            return
        gone = "⛔ That job no longer stops the queue, so there is nothing to discard."
        # Under `_asking`, which the worker holds as it chooses a change and sets `_trying`.
        async with self._asking:
            if self._trying.get(change["lane"]) == change["id"]:
                await refuse(
                    interaction,
                    f"⛔ Job #{found[2]['id']} is being tried now. Press Discard again once the "
                    f"try has ended, if it still stops the queue.",
                    what=what,
                )
                return
        await self._hold_the_press(interaction)
        async with self._lock(change["lane"]):
            async with self._asking:
                # Read again under the locks: a try that ended while this press waited for them
                # may have kept more of its partial result, and the discard is saved from what
                # stands now.
                found = await self._stopped_at(notice_message_id)
                if found is not None:
                    change, steps, job = found
                    name = await self._name_job(
                        change, job, self._step_context(change, steps, job))
                    started = change["state"] == ChangeState.RUNNING.value
                    now = self._clock()
                    follow_ons = () if started else self._discard_follow_ons(change)
                    saved = await self._save_discard(
                        interaction, change, job, name, started=started, now=now,
                        follow_ons=follow_ons,
                    )
            if found is None or saved is None:
                await refuse(interaction, gone, what=what)
                return
            self._retrying.pop(job["id"], None)
            await self._tell(interaction, f"🗑️ Job #{job['id']} ({name}) is discarded.")
            links = await self._router.deliver_queued(saved.ids, interaction=interaction)
            self._keep_link(change["id"], job["id"], saved.linked, links)
        await self._strip_notice(job)
        if not started:
            await self._update_reply(
                change,
                f"⛔ {change['what'][:1].upper() + change['what'][1:]} was discarded by a league "
                f"admin: nothing of it was done.",
            )
            self._release(change)
        else:
            self._signal.set()

    @staticmethod
    async def _hold_the_press(interaction: discord.Interaction) -> None:
        """Acknowledge a press whose answer must wait, privately, so that Discord's three seconds
        do not lapse. A failed call to Discord is logged and passed over: the press is carried
        out whether or not Discord took this."""
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=True)
        except UPLOAD_FAULTS:
            log.warning("could not acknowledge a press on a stop notice", exc_info=True)

    async def _undiscardable_refusal(
        self, change: aiosqlite.Row, steps: list[aiosqlite.Row], job: aiosqlite.Row
    ) -> str | None:
        """The refusal of a Discard on *job*, or None where its step may be discarded.

        A reader that raises is logged on the host and the press is still refused, the job named
        in its place: an undiscardable job is never dropped for want of its reason.
        """
        change_type = self._types.get(change["kind"])
        step = None if change_type is None else change_type.steps.get(job["name"])
        if step is None or step.undiscardable is None:
            return None
        ctx = self._step_context(change, steps, job)
        try:
            follows = await step.undiscardable(ctx)
        except Exception:  # noqa: BLE001 — the press is refused whatever the reader does
            log.error("could not say what dropping job %r of %s would leave", job["name"],
                      change["what"], exc_info=True)
            name = await self._name_job(change, job, ctx)
            return (f"⛔ Job #{job['id']} ({name}) can't be discarded. Fix what stopped it and "
                    f"press **Retry**.")
        return (f"⛔ This job can't be discarded: without it {follows}. Fix what stopped it and "
                f"press **Retry**.")

    def _discard_follow_ons(self, change: aiosqlite.Row) -> tuple[FollowOn, ...]:
        """The follow-ons the change type's `on_discarded` asks for a member's change discarded
        before it started. A hook that raises is logged and asks none: the Discard goes ahead,
        since a Discard refused for it would be refused again at every press."""
        change_type = self._types.get(change["kind"])  # a kind the bot no longer knows has none
        on_discarded = None if change_type is None else change_type.on_discarded
        if on_discarded is None or change["origin"] != ChangeOrigin.MEMBER.value:
            return ()
        try:
            return on_discarded(
                DiscardedContext(
                    json.loads(change["payload"]),
                    change["actor_id"],
                    change["what"],
                    self._held_and_updatable(change) is not None,
                )
            )
        except Exception:  # noqa: BLE001 — the Discard goes ahead whatever the hook does
            log.error("the discard hook of %s raised (change %s)", change["what"],
                      change["id"], exc_info=True)
            return ()

    async def _standing_links(self, job: aiosqlite.Row) -> tuple[str, ...]:
        """A link to each message the job *job* keeps as left standing (`new`, one id or a list,
        in `channel_id`), for its Discard's line and for the change's outcome to name. They are
        formed once and saved in the discard mark, so that the log and the reply name the same
        messages."""
        kept = json.loads(job["result"]) if job["result"] else {}
        raw, channel_id = kept.get("new"), kept.get("channel_id")
        if not raw or channel_id is None:
            return ()
        server_id = await self._config.get_league_server_id()
        return tuple(
            f"https://discord.com/channels/{server_id}/{channel_id}/{message_id}"
            for message_id in (raw if isinstance(raw, list) else [raw])
        )

    async def _save_discard(
        self,
        interaction: discord.Interaction,
        change: aiosqlite.Row,
        job: aiosqlite.Row,
        name: str,
        *,
        started: bool,
        now: datetime,
        follow_ons: tuple[FollowOn, ...] = (),
    ) -> _Saved | None:
        """Save a Discard in one save, with its line, what the log is still owed of the job's
        pictures (`unposted_picture_lines`), its audit record and the *follow_ons* the change
        type's `on_discarded` asked for.

        Returns the lines queued, with the id of the one holding the pictures' notices, or None
        where the save matched no row: the job had cleared since it was found.
        """
        member = interaction.user
        presser = interaction_member(interaction)
        standing = await self._standing_links(job) if started else ()
        ids: list[int] = []
        linked: int | None = None
        async with self._writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                if started:
                    kept = json.loads(job["result"]) if job["result"] else {}
                    mark: dict[str, Any] = {"by": presser, "at": now.isoformat()}
                    if standing:
                        mark["standing"] = list(standing)
                    discarded = {**kept, "discarded": mark}
                    dropped = await queue_store.discard_job(db, job["id"], discarded, at=now)
                else:
                    dropped = await queue_store.discard_change(db, change["id"])
                if dropped:
                    line_id = await self._router.queue_log_on(
                        db,
                        discarded_line(presser, job["id"], name, change["what"], standing),
                    )
                    if line_id is not None:
                        ids.append(line_id)
                    if started:
                        pictured = self._owed_pictures(change, job, kept)
                        for index, line in enumerate(pictured.lines):
                            line_id = await self._router.queue_log_on(db, line)
                            if line_id is not None:
                                ids.append(line_id)
                                if index == pictured.linked:
                                    linked = line_id
                    await record_change_on(
                        db,
                        actor_id=member.id,
                        actor_name=str(member),
                        change_type="CHANGE_JOB_DISCARDED",
                        old_value={"job": job["id"], "step": job["name"],
                                   "change": change["id"], "request": change["what"],
                                   "failing_since": job["failing_since"],
                                   "last_failure": job["last_failure"]},
                        new_value={"discarded": True, "change_ended": not started},
                        now=now,
                    )
                    for follow_on in follow_ons:
                        await self._ask_on(db, change, follow_on)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return _Saved(ids, linked) if dropped else None

    async def _save_result(
        self, db: aiosqlite.Connection, change: aiosqlite.Row, row: aiosqlite.Row,
        result: StepResult, stopped_as: str | None,
    ) -> _Saved | None:
        """Write the step's mark, audits and lines on *db*, without committing.

        *stopped_as* names the job where it had been stopped and so goes through at last (or is
        found no longer due and dropped), which adds the line saying so, saved with the mark; it is formed beforehand, since nothing
        but the connection is awaited in a save.

        Returns the ids of the lines queued, and the id of the one `result.linked` names, or None
        where the mark updated no row: the change was removed under the worker (by a factory
        reset), so nothing of the step is saved and the host's log says so.
        """
        if not await queue_store.finish_job(
            db, change["id"], row["position"], result.result, at=self._clock()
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
        if stopped_as is not None:
            lines.append(
                cleared_line(row["id"], stopped_as, "it is no longer due, so it was dropped",
                             change["lane"])
                if (result.result or {}).get("dropped")
                else went_through_line(row["id"], stopped_as, change["lane"])
            )
        for index, line in enumerate(lines):
            line_id = await self._router.queue_log_on(db, line)
            if line_id is not None:
                ids.append(line_id)
                if index == result.linked:
                    linked_id = line_id
        await self._plan_steps(db, change, row, result.then)
        for follow_on in result.follow_ons:
            await self._ask_on(db, change, follow_on)
        return _Saved(ids, linked_id)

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
        self, db: aiosqlite.Connection, change: aiosqlite.Row, follow_on: FollowOn
    ) -> None:
        """Queue *follow_on* as a change of the bot's for the same actor, in the step's save.

        It is never refused as a repeat: the step that asks for it has just run, so what it asks
        for is wanted whatever was asked for before.
        """
        change_type = self._type(follow_on.kind)
        change_id = await queue_store.insert_change(
            db, kind=follow_on.kind, dedup_key=change_type.key(follow_on.payload),
            payload=follow_on.payload, origin=ChangeOrigin.BOT, actor_id=change["actor_id"],
            actor_name=change["actor_name"], actor_display=change["actor_display"],
            what=follow_on.what, lane=change_type.lane(follow_on.payload),
        )
        lendable = self._reply_to_lend(change)
        if lendable is not None:
            self._lend(change_id, change_type, *lendable)
        for position, planned in enumerate(change_type.opening_steps(follow_on.payload)):
            await queue_store.insert_job(db, change_id, position, planned.name, planned.payload)

    def _reply_to_lend(self, change: aiosqlite.Row) -> tuple[_Held, datetime] | None:
        """The reply a follow-on of *change* is lent, with when its time began: the reply *change*
        was itself lent, or else its own while it can still be updated; None where it has neither.
        A change lent a reply has no acknowledgement of its own, so the time passed on is the first
        one's. Pinned by `test_a_reply_lent_to_a_follow_on_is_passed_to_the_one_it_asks`."""
        lent = self._held.get(change["id"])
        if lent is not None and lent.borrowed is not None:
            return None if lent.acknowledged is None else (lent.borrowed, lent.acknowledged)
        held = self._held_and_updatable(change)
        if held is None:
            return None
        return held, held.acknowledged or datetime.fromisoformat(change["acknowledged_at"])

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

    # ------------------------------------------------------------------
    # Finishing, and the member's reply
    # ------------------------------------------------------------------

    def _answerable(self, change: aiosqlite.Row) -> discord.Interaction | None:
        """The change's interaction where it is held and under 14 minutes since it was
        acknowledged, otherwise None."""
        held = self._held_and_updatable(change)
        return None if held is None else held.interaction

    async def _answerable_in_place(self, change: aiosqlite.Row) -> discord.Interaction | None:
        """`_answerable`, less where the change took down the channel the interaction was answered
        in (`ChangeType.reply_taken_down`): the reply went with the channel, so a follow-up to
        the press could only fail, and the host would log an error for it. Used where a job has
        run, to deliver its lines and post a stop notice, whose router falls back on a follow-up
        to the press when the log channel fails. A hook that raises is logged and the
        interaction is answerable as for any other change."""
        interaction = self._answerable(change)
        if interaction is None:
            return None
        taken_down = await self._taken_down_now(change)
        if taken_down is not None and interaction.channel_id == taken_down.channel_id:
            return None
        return interaction

    def _held_and_updatable(self, change: aiosqlite.Row) -> "_Held | None":
        held = self._held.get(change["id"])
        if held is None or held.borrowed is not None:
            return None
        acknowledged = (
            held.acknowledged if held.acknowledged is not None
            else None if change["acknowledged_at"] is None
            else datetime.fromisoformat(change["acknowledged_at"])
        )
        if acknowledged is None or self._clock() - acknowledged >= UPDATABLE_FOR:
            return None
        return held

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
        async with self._writing, get_connection(self._db_path) as db:
            await queue_store.set_state(db, change["id"], ChangeState.DONE)
            for line in lines:
                line_id = await self._router.queue_log_on(db, line)
                if line_id is not None:
                    line_ids.append(line_id)
            if told is not None:
                await self._ask_on(db, change, told)
            await db.commit()
        if line_ids:
            await self._router.deliver_queued(line_ids)
        try:
            text = change_type.outcome(self._outcome_context(change, step_rows))
        except Exception:  # noqa: BLE001 — the change is done whatever its outcome's wording does
            log.error("could not word what became of %s (change %s)", change["what"],
                      change["id"], exc_info=True)
            self._release(change)
            return
        await self._update_reply(change, text)
        await self._tell_origin(change, change_type, step_rows)
        self._release(change)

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
        step rows (`_update_reply`, `_answerable_in_place`). A type with no hook is answered
        before any connection is opened. A hook or a read that raises is logged and answers None,
        as for a change that took nothing down: the stop, the lines and the reply stand whatever
        the hook's fault."""
        change_type = self._types.get(change["kind"])
        if change_type is None or change_type.reply_taken_down is None:
            return None
        try:
            async with get_connection(self._db_path) as db:
                return self._taken_down(change, await self._read_steps(db, change["id"]))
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
        held = self._held_and_updatable(change)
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

    async def _tell_origin(
        self, change: aiosqlite.Row, change_type: ChangeType,
        step_rows: list[aiosqlite.Row] | tuple[aiosqlite.Row, ...],
    ) -> None:
        """Add the note a follow-on has for the reply of the change that asked for it
        (`ChangeType.tell_origin`), while that reply can still be updated. A reply not yet
        updated carries the note when it is. A note that cannot be worded is logged and left: the
        queue's own telling of a change's outcome never fails the change.

        A reply lent by a command (`send_lent`) is noted as a change's is. One gone with the
        channel its change took down (`_Held.gone`) is left alone, the note standing in the log
        channel, as an edit of it could only fail. Pinned by
        `test_a_follow_on_s_note_leaves_a_reply_gone_with_its_channel_alone`."""
        lent = self._held.get(change["id"])
        if lent is None or lent.borrowed is None or lent.acknowledged is None:
            return
        if change_type.tell_origin is None:
            return
        try:
            note = change_type.tell_origin(self._outcome_context(change, step_rows))
        except Exception:  # noqa: BLE001 — the change is done whatever its note's wording does
            log.error("could not word the note on %s for the reply that asked for it (change %s)",
                      change["what"], change["id"], exc_info=True)
            return
        if note is None or self._clock() - lent.acknowledged >= UPDATABLE_FOR:
            return
        reply = lent.borrowed
        if reply.gone:
            return
        if reply.told is None:
            reply.notes.append(note)
            return
        await self._add_note(change, reply, note)

    async def _add_note(self, change: aiosqlite.Row | None, reply: _Held, note: str) -> None:
        """Add *note* to *reply*, which has been sent; *change* is the change it is the note of,
        None for one that reached a lent reply while it was being sent.

        **A note the reply has no room for is sent on its own**, to the same member alone, and the
        reply left as it stands: an update sends every part after the first as a new message, so
        a long reply rewritten for a second note would repeat its tail. Pinned by
        `test_a_note_that_does_not_fit_the_reply_is_sent_on_its_own`."""
        assert reply.told is not None  # its callers add to a reply already sent
        together = "\n".join([reply.told, note])
        if fits_one_chunk(together):
            reply.told = together
            reply.notes.append(note)
            await self._update_reply(change, together, onto=reply)
        else:
            await self._update_reply(change, note, onto=reply, apart=True)

    async def _update_reply(
        self, change: aiosqlite.Row | None, text: str, *, onto: _Held | None = None,
        apart: bool = False,
    ) -> None:
        """Update the acknowledgement with *text*, in as many parts as it needs.

        Only while the interaction is held and under 14 minutes old. A failed update is logged and
        never fails the change: the queue's own telling of a change's outcome never does. A reply
        carries the notes follow-ons have added to it (`ChangeType.tell_origin`), one added between
        two updates of the change's own included, and what it says is kept for the notes that
        follow. Where *text* and those notes no longer fit one message, each note is sent as a
        private follow-up of its own, once. Pinned by
        `test_a_note_added_to_a_reply_is_kept_when_its_change_updates_it_again`. *onto* is the reply
        of the change that asked for *change*, or one a command lent, which a note is added to
        without the reply being updated as its own. *apart* sends *text* as a private follow-up of
        its own and leaves the reply as it stands. *change* is None only for a lent reply
        (`send_lent`).

        **A reply whose channel the change took down is left alone** (`ChangeType.reply_taken_down`):
        it went with the channel, so an edit of it could only fail with `404 Unknown Message`. That
        covers every caller at once, a stop after the channel was deleted included; the outcome is
        told in the interaction channel instead (`_finish`). A hook that raises is logged and the
        reply is updated as for any other change. Pinned by
        `test_a_stop_after_the_reply_s_channel_is_taken_down_leaves_the_reply_alone`.
        """
        held = onto
        if held is None and change is not None:
            held = self._held_and_updatable(change)
        if held is None:
            return
        taken_down = None if change is None else await self._taken_down_now(change)
        if taken_down is not None and held.interaction.channel_id == taken_down.channel_id:
            held.gone = True
            return
        own_messages = [text] if apart else []
        if onto is None:
            if held.notes and not fits_one_chunk("\n".join([text, *held.notes])):
                own_messages, held.notes = held.notes, []
            text = "\n".join([text, *held.notes])
            held.told = text
        interaction = held.interaction
        try:
            for number, part in enumerate([] if apart else chunk_message(text)):
                if number == 0 and held.message is not None:
                    await held.message.edit(content=part)
                elif number == 0:
                    await interaction.edit_original_response(content=part)
                else:
                    await interaction.followup.send(part, ephemeral=True)
            for message in own_messages:
                for part in chunk_message(message.strip("\n")):
                    await interaction.followup.send(part, ephemeral=True)
        except Exception:  # noqa: BLE001 — the change is done whatever the reply's fate
            if change is None:
                log.error("could not add a note to a reply a command lent", exc_info=True)
            else:
                log.error(
                    "could not update the reply for %s (change %s)",
                    change["what"], change["id"], exc_info=True,
                )
