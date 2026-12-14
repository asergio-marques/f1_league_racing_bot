"""RetryService — persistent message retry queue.

When the log channel cannot take a line, the line is kept here with ``enqueue`` by
``OutputRouter``, and ``RetryCog`` runs ``attempt_delivery`` on a 5-minute loop until it is
delivered. It carries log lines alone: the posts of a change (a calendar, a lineup, a sheet,
a results table, a forecast) are jobs of the change queue, which stops on a post that fails and
tries it again, as text, on its own schedule, so a late delivery never goes unrecorded here.

The line is sent through the log writer (`output_router.send_log_text`), which divides it and
mentions nobody, so a late line is sent as the router sends a fresh one. This module keeps the
channel lookup, the lock, the count of tries and the lines recording a stuck or delivered entry.

Constitution Principle V: successful and stuck-entry retry outcomes are posted
to the calculation log channel for full observability.

FR-009: ``attempt_delivery`` NEVER calls ``enqueue`` on its own delivery
failures — the entry's ``retry_count`` is incremented instead.

**A line is sent once.** The change queue writes a log line in the save of the step it records
(``OutputRouter.queue_log_on``) and delivers it once that save is committed
(``OutputRouter.deliver_queued``), while this loop may find the same row. Both take
:func:`delivery_lock` and read the row again under it, so a line delivered by one is gone when
the other looks, and is never sent twice.

**A row with an empty ``failure_reason`` was never tried:** the bot stopped between saving the
line and sending it. Nothing failed, so its delivery here writes no "Retry delivery succeeded"
line. A row that did fail carries its reason, and its eventual delivery is recorded as the core
specification asks ("When the bot stops").
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
import weakref
from datetime import datetime
from typing import TYPE_CHECKING

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.pending_message import PendingMessage
from leaguebot.framework.utils.background import start_background
from leaguebot.utils.messages import discord_ts

if TYPE_CHECKING:
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.utils.league_bot import LeagueBot

log = logging.getLogger(__name__)

RETRY_WARN_THRESHOLD: int = 12  # ~1 hour at 5-min intervals

_LOCKS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = (
    weakref.WeakKeyDictionary()
)


def delivery_lock() -> asyncio.Lock:
    """The lock a delivery of a pending row is made under, so that no row is sent twice.

    One lock for each running event loop: an ``asyncio.Lock`` is bound to the loop it first has to
    wait in, and a module-level one would fail in any later loop (a test's, a restart's).
    """
    loop = asyncio.get_running_loop()
    lock = _LOCKS.get(loop)
    if lock is None:
        lock = _LOCKS[loop] = asyncio.Lock()
    return lock


# ---------------------------------------------------------------------------
# enqueue
# ---------------------------------------------------------------------------

async def enqueue(
    db_path: str,
    channel_id: int,
    content: str,
    failure_reason: str,
    *,
    now: datetime,
) -> None:
    """Persist a failed channel message for later retry, enqueued at *now*."""
    async with get_connection(db_path) as db:
        await db.execute(
            """
            INSERT INTO pending_messages
                (channel_id, content, failure_reason, enqueued_at,
                 retry_count, last_attempted_at)
            VALUES (?, ?, ?, ?, 0, NULL)
            """,
            (channel_id, content, failure_reason, now.isoformat()),
        )
        await db.commit()
    log.warning(
        "Enqueued failed message for retry: channel=%s reason=%s",
        channel_id, failure_reason,
    )


# ---------------------------------------------------------------------------
# get_all_pending
# ---------------------------------------------------------------------------

_COLUMNS = (
    "SELECT id, channel_id, content, failure_reason, enqueued_at, retry_count, last_attempted_at "
    "FROM pending_messages "
)


async def clear_pending_on(db: aiosqlite.Connection) -> int:
    """Delete every log line still waiting for delivery, on *db*, and give how many.

    Written on the caller's connection and transaction, and not committed here: the caller
    commits the deletion with whatever else it clears, or rolls it back with it.
    """
    return (await db.execute("DELETE FROM pending_messages")).rowcount


def carry_pending_lines_sync(
    target: str | os.PathLike[str], source: str | os.PathLike[str]
) -> int:
    """Replace the log lines kept for retry in the database at *target* with those in *source*,
    and give how many were carried.

    For a restore: the state put in place keeps the lines the live database was keeping, not the
    ones kept when the backup was saved, some of which have been delivered since and would be posted
    a second time. Each line keeps its place, its count of tries and the rest. A database with no
    such table on either side carries nothing and is left as it is. Synchronous, as the start
    that calls it runs before any connection is open.
    """
    reader = sqlite3.connect(str(source))
    try:
        try:
            rows = reader.execute(
                "SELECT id, channel_id, content, failure_reason, enqueued_at, retry_count, "
                "last_attempted_at FROM pending_messages ORDER BY id"
            ).fetchall()
        except sqlite3.OperationalError:
            return 0
    finally:
        reader.close()
    writer = sqlite3.connect(str(target))
    try:
        try:
            writer.execute("DELETE FROM pending_messages")
        except sqlite3.OperationalError:
            return 0
        writer.executemany(
            "INSERT INTO pending_messages (id, channel_id, content, failure_reason, enqueued_at, "
            "retry_count, last_attempted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        writer.commit()
    finally:
        writer.close()
    return len(rows)


async def pending_channel_ids_on(db: aiosqlite.Connection) -> set[int]:
    """The channels the log lines still waiting for delivery are bound for, each once, read on *db*.

    A value that is not a channel id (a TEXT column holds whatever it was given) is logged and
    left out, so that one bad row never stops a clean-up reaching the rest.
    """
    found: set[int] = set()
    cursor = await db.execute("SELECT channel_id FROM pending_messages WHERE channel_id IS NOT NULL")
    for row in await cursor.fetchall():
        try:
            found.add(int(row[0]))
        except (TypeError, ValueError):
            log.warning("pending_messages.channel_id holds %r, which is not a channel id", row[0])
    return found


def _message_of(row: aiosqlite.Row) -> PendingMessage:
    last_attempted: datetime | None = None
    if row["last_attempted_at"]:
        last_attempted = datetime.fromisoformat(row["last_attempted_at"])
    return PendingMessage(
        id=row["id"],
        channel_id=row["channel_id"],
        content=row["content"],
        failure_reason=row["failure_reason"],
        enqueued_at=datetime.fromisoformat(row["enqueued_at"]),
        retry_count=row["retry_count"],
        last_attempted_at=last_attempted,
    )


async def get_all_pending(db_path: str) -> list[PendingMessage]:
    """Return all pending retry entries ordered by enqueue time (oldest first)."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(_COLUMNS + "ORDER BY enqueued_at ASC")
        rows = await cursor.fetchall()
    return [_message_of(row) for row in rows]


async def get_pending(db_path: str, entry_id: int) -> PendingMessage | None:
    """The pending entry *entry_id*, or None where it has been delivered or removed."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(_COLUMNS + "WHERE id = ?", (entry_id,))
        row = await cursor.fetchone()
    return None if row is None else _message_of(row)


# ---------------------------------------------------------------------------
# mark_delivered
# ---------------------------------------------------------------------------

async def mark_delivered(db_path: str, entry_id: int) -> None:
    """Delete the pending_messages row — message successfully delivered."""
    async with get_connection(db_path) as db:
        await db.execute(
            "DELETE FROM pending_messages WHERE id = ?", (entry_id,)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# mark_failed
# ---------------------------------------------------------------------------

async def mark_failed(
    db_path: str, entry_id: int, *, now: datetime, reason: str | None = None
) -> None:
    """Increment retry_count and record last_attempted_at (*now*) for entry_id.

    *reason* replaces the row's ``failure_reason``: a line never tried has none, and once it has
    failed its eventual delivery is recorded (see the module docstring).
    """
    async with get_connection(db_path) as db:
        await db.execute(
            """
            UPDATE pending_messages
               SET retry_count = retry_count + 1,
                   last_attempted_at = ?,
                   failure_reason = COALESCE(?, failure_reason)
             WHERE id = ?
            """,
            (now.isoformat(), reason, entry_id),
        )
        await db.commit()


# ---------------------------------------------------------------------------
# attempt_delivery
# ---------------------------------------------------------------------------

async def attempt_delivery(
    entry: PendingMessage, bot: "LeagueBot", *, router: "OutputRouter", now: datetime
) -> bool:
    """Attempt to post entry.content to the log channel as it is now, under :func:`delivery_lock`.

    The log channel set when the row is tried takes it, so that a channel set again after the
    old was deleted receives the lines that waited for it; before the bot is set up, the row's
    own channel (``entry.channel_id``) is tried.

    The row is read again under the lock, and a row already delivered is left alone (True).

    Returns True if all chunks were delivered successfully, False otherwise. A failure to read
    the log channel (a database fault in `log_destination`, which raises), to find it or to send
    gives False; a fault reading or writing the retry table raises. Never calls enqueue() (FR-009).

    *router* is the log writer the worker's own lines and the log channel's name come through,
    handed by the cog that runs the loop, never looked up on the bot here.

    *now* is the time of this try: what a failure records and the success line names as the time
    delivered.

    On success: deletes the DB row and posts a delivery notification to the
    calculation log channel (best-effort; swallowed on failure), unless the row
    was never tried (see the module docstring).

    On failure: if retry_count >= RETRY_WARN_THRESHOLD a warning is posted to
    the log channel; then mark_failed is called to increment the counter.
    The warning fires every cycle once the threshold is crossed.

    **Its three catch-alls are place 3** of the architecture's catch-all rule (around writing a
    line to the log channel): a log channel that cannot be read, found or written to fails the
    delivery, which is logged with its traceback and stays kept and counted for the next try
    (FR-009). The tries themselves are the worker's, a loop of its own.
    """
    import discord

    from leaguebot.framework.services.posting.output_router import send_log_text

    db_path: str = bot.db_path
    async with delivery_lock():
        current = await get_pending(db_path, entry.id)
        if current is None:
            return True
        entry = current
        # A row never tried has no reason, and gains the one of its first failure here.
        first_failure = not entry.failure_reason

        # --- The channel: the log channel as it is now ---
        # A row holds a log line, delivered to the log channel set when it is tried, so that one
        # set again after the old was deleted takes the lines that waited for it. Before the bot
        # is set up, the row's own channel is tried. The worker's own lines name this channel,
        # the one tried, which is the one a reader should look at.
        target = entry.channel_id
        try:
            named = await router.log_destination()
        except Exception as exc:
            log.warning(
                "attempt_delivery: cannot read the log channel for entry id=%s: %s",
                entry.id, exc, exc_info=True,
            )
            await mark_failed(
                db_path, entry.id, reason=str(exc) if first_failure else None, now=now
            )
            return False
        if named is not None:
            target = named

        # --- Warn before attempt if threshold already crossed ---
        if entry.retry_count >= RETRY_WARN_THRESHOLD:
            warn_msg = (
                f"⚠️ Stuck retry entry id={entry.id}: message to channel "
                f"<#{target}> (id={target}) has failed "
                f"{entry.retry_count} time(s) since {discord_ts(entry.enqueued_at)}. "
                f"Original failure: {entry.failure_reason}"
            )
            _safe_post_log(router, warn_msg)

        # --- Resolve channel ---
        try:
            channel = bot.get_channel(target)
            if channel is None:
                channel = await bot.fetch_channel(target)
        except Exception as exc:
            log.warning(
                "attempt_delivery: cannot fetch channel id=%s for entry id=%s: %s",
                target, entry.id, exc, exc_info=True,
            )
            await mark_failed(
                db_path, entry.id, reason=str(exc) if first_failure else None, now=now
            )
            return False

        if not isinstance(channel, discord.TextChannel):
            log.warning(
                "attempt_delivery: channel id=%s is not a TextChannel for entry id=%s",
                target, entry.id,
            )
            await mark_failed(
                db_path, entry.id,
                reason="the channel is not a text channel" if first_failure else None,
                now=now,
            )
            return False

        # --- Attempt send ---
        try:
            await send_log_text(channel, entry.content)
        except Exception as exc:
            log.warning(
                "attempt_delivery: send failed for entry id=%s channel=%s: %s",
                entry.id, target, exc, exc_info=True,
            )
            await mark_failed(
                db_path, entry.id, reason=str(exc) if first_failure else None, now=now
            )
            return False

        # --- Success ---
        await mark_delivered(db_path, entry.id)

    if first_failure:
        return True
    success_msg = (
        f"\u2705 Retry delivery succeeded for channel <#{target}> "
        f"(id={target}). "
        f"Original failure: {entry.failure_reason}. "
        f"Retries taken: {entry.retry_count}. "
        f"Delivered at: {discord_ts(now)}."
    )
    _safe_post_log(router, success_msg)
    return True


# ---------------------------------------------------------------------------
# Internal helper: best-effort log-channel post
# ---------------------------------------------------------------------------

def _safe_post_log(router: "OutputRouter", message: str) -> None:
    """Schedule a fire-and-forget post of the worker's own *message* (`_post_own_line`).

    Started through `start_background`, which holds the task until it ends, so the caller need not
    await it and the line is never collected part-way. No *report*: `_post_own_line` never raises,
    and the log channel is what a failure of it would report to.
    """
    start_background(_post_own_line(router, message), name="retry worker line")


async def post_own_line(router: "OutputRouter", message: str) -> None:
    """Post one of the worker's own lines by the path that never queues it (`_post_own_line`):
    the retry loop's report of a cycle that failed. Never raises."""
    await _post_own_line(router, message)


async def _post_own_line(router: "OutputRouter", message: str) -> None:
    """Post one of the worker's own lines, the "Stuck retry entry" warning or the "Retry delivery
    succeeded" line, to the log channel, **never queueing it** (FR-009).

    It goes through the router's path that neither queues nor warns a member (`post_log` with
    *channel*, the log channel read from `log_destination`). Queued, a line the log channel could
    not take would wait beside the row it reports on, and a stuck row would queue a fresh warning
    on every cycle, each of them a stuck row of its own, for as long as the channel stayed
    unreachable. A line that cannot be posted, or written before the bot is set up, goes to the
    host's log at WARNING instead. Never raises.

    **Its catch-all is place 3** of the architecture's catch-all rule (around writing a line to the
    log channel): the worker's own line is the one it falls back to the host's log for, since the
    log channel is what failed.
    """
    try:
        channel = await router.log_destination()
        if channel is not None and await router.post_log(message, channel=channel) is not None:
            return
    except Exception:
        log.warning("_post_own_line: failed to post the retry worker's line", exc_info=True)
    log.warning("retry worker line not posted to the log channel: %s", message)
