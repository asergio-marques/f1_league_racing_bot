"""The confirmations open, noted on the change queue so that a stop cannot lose their lapse.

A one-shot panel (`OneShotView`) is a manager's private confirmation, and one left open when the
bot stops would otherwise never be recorded as lapsed, its timer living in memory. So the panel
notes itself open as it is posted (`confirmation.open`) and ended as it closes (`confirmation.end`),
each a row of `open_confirmations` written by one job of the league's lane. At the next start,
`confirmation.lapsed_at_start` records each row left behind as lapsed, "It lapsed when the bot
stopped." beneath, in its own save, and deletes the rows.

**These are the bot's own bookkeeping.** They are asked as the bot's and acknowledge nothing: no
member is told a note is under way.

**Every row the start job finds is an earlier run's.** The queue is held while the bot starts, so a
confirmation this run opens is asked behind the start-up sweep that asks the lapse, and no run token
is kept to tell the two apart (`ask_lapsed_at_start`, signed up as a core start-up step).

**They are `bookkeeping` changes**, on the league's lane for the start-up ordering, which the queue's
repeat check passes over: a note landing between two identical requests of a member leaves them one
request, and the second is refused as a repeat.

**Each is discardable, with no `on_fault` and no `on_check_fault`.** A fault stops the league's
lane, as any job's does. A Discard of an open note loses at most the lapse line of one confirmation.
A discarded end note leaves its row, which the next start records as lapsed though the confirmation
was answered, replaced or closed by a change, and its stop notice says so (`DISCARD_MAY_LAPSE`). A
discarded lapse job leaves its rows, since a Discard does not run its save, and the next start
records them. The stop notice names the job in plain words, "recording that a confirmation opened",
"recording that a confirmation ended" or "recording the confirmations left open at the last stop";
the first two for the confirmation's command, the member who opened it being the one the queue names
as asking.

**Rows live when a restore is swapped in are lost unrecorded**: the restored league brings back no
open confirmation, and one open at the swap is never recorded as lapsed.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import aiosqlite

from leaguebot.framework.models.change import (
    ChangeOrigin,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    Step,
    StepContext,
)
from leaguebot.framework.utils.log_lines import abandoned_line

OPEN = "confirmation.open"
END = "confirmation.end"
LAPSED_AT_START = "confirmation.lapsed_at_start"

#: Beneath the detail of a lapse recorded at the next start.
LAPSED_WHEN_STOPPED = "It lapsed when the bot stopped."

#: What the end note's stop notice says of a Discard: the row stays, so the next start records the
#: confirmation as lapsed though it was answered, replaced or closed by a change. A discarded open
#: leaves no row, so says nothing.
DISCARD_MAY_LAPSE = "Discarding it may make the next start record this confirmation as lapsed."

#: What the stop notice calls the start-up's change: it covers every confirmation left open, so it
#: names no command and no member.
START_UP_WHAT = "the start-up"


def open_key(token: str) -> str:
    """The key under which the open note of the confirmation *token* is asked of the queue."""
    return f"{OPEN}:{token}"


async def note_open_on(db: aiosqlite.Connection, payload: dict[str, Any]) -> None:
    """Write the row of the confirmation *payload* describes. Commits nothing."""
    await db.execute(
        "INSERT OR REPLACE INTO open_confirmations "
        "(token, member_named, member_id, what, detail) VALUES (?, ?, ?, ?, ?)",
        (
            payload["token"],
            payload["member_named"],
            int(payload["member_id"]),
            payload["what"],
            payload["detail"],
        ),
    )


async def note_end_on(db: aiosqlite.Connection, token: str) -> None:
    """Delete the row of the confirmation *token*. Commits nothing."""
    await db.execute("DELETE FROM open_confirmations WHERE token = ?", (token,))


async def clear_open_confirmations_on(db: aiosqlite.Connection) -> int:
    """Delete every row, on *db*, and give how many: a pack's, which records no lapse for them.

    Written on the caller's connection and transaction, and not committed here, as
    `retry_service.clear_pending_on` is.
    """
    return (await db.execute("DELETE FROM open_confirmations")).rowcount


def clear_open_confirmations_sync(db: sqlite3.Connection) -> None:
    """Delete every row from the database *db* holds open, where it has the table; commit nothing.

    The restore's, for the file it has staged (`queue_records.empty_queue_in`), whose own commit
    saves it. A file from before the table has none to clear.
    """
    found = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'open_confirmations'"
    ).fetchone()
    if found is not None:
        db.execute("DELETE FROM open_confirmations")


async def lapse_lines_on(db: aiosqlite.Connection) -> tuple[str, ...]:
    """One lapse line for each confirmation left open, the rows deleted. Commits nothing."""
    cursor = await db.execute(
        "SELECT member_named, what, detail FROM open_confirmations ORDER BY rowid"
    )
    rows = await cursor.fetchall()
    await db.execute("DELETE FROM open_confirmations")
    return tuple(
        abandoned_line(
            row["member_named"],
            row["what"],
            lapsed=True,
            detail=f"{row['detail']}\n{LAPSED_WHEN_STOPPED}",
        )
        for row in rows
    )


async def ask_lapsed_at_start(queue: ChangeQueue) -> None:
    """Ask for the lapse of every confirmation the last run left open, as the bot's own change.

    A core start-up step hands it the queue, so that the ask is made inside the sweep and ahead of
    any confirmation this run opens.
    """
    await queue.ask(LAPSED_AT_START, {}, what=START_UP_WHAT, origin=ChangeOrigin.BOT)


async def _check(_ctx: CheckContext) -> Verdict:
    return Verdict.go()


def _change(kind: str, step: Step, doing: str, key: Any) -> ChangeType:
    return ChangeType(
        kind=kind,
        opening=(PlannedStep(step.name),),
        steps={step.name: step},
        check=_check,
        key=key,
        doing=lambda _payload: doing,
        outcome=lambda _ctx: "",
        repeatable=True,
        bookkeeping=True,
    )


def open_confirmation_types() -> tuple[ChangeType, ChangeType, ChangeType]:
    """The three change types, for the builder to register."""

    async def note_open(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        await note_open_on(db, ctx.payload)
        return StepResult(result={"opened": True})

    async def note_end(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        await note_end_on(db, str(ctx.payload["token"]))
        return StepResult(result={"ended": True})

    async def lapse(db: aiosqlite.Connection, _ctx: StepContext) -> StepResult:
        lines = await lapse_lines_on(db)
        return StepResult(result={"lapsed": len(lines)}, lines=lines)

    async def describe_open(_ctx: StepContext) -> str:
        return "recording that a confirmation opened"

    async def describe_end(_ctx: StepContext) -> str:
        return "recording that a confirmation ended"

    async def describe_lapse(_ctx: StepContext) -> str:
        return "recording the confirmations left open at the last stop"

    def keyed(kind: str) -> Any:
        return lambda payload: f"{kind}:{payload.get('token', '')}"

    return (
        _change(
            OPEN,
            Step("note_open", StepKind.SAVE, note_open, describe=describe_open),
            "Recording that a confirmation opened",
            lambda payload: open_key(str(payload.get("token", ""))),
        ),
        _change(
            END,
            Step("note_end", StepKind.SAVE, note_end, describe=describe_end,
                 discard_warning=DISCARD_MAY_LAPSE),
            "Recording that a confirmation ended",
            keyed(END),
        ),
        _change(
            LAPSED_AT_START,
            Step("lapse", StepKind.SAVE, lapse, describe=describe_lapse),
            "Recording the confirmations left open at the last stop",
            keyed(LAPSED_AT_START),
        ),
    )
