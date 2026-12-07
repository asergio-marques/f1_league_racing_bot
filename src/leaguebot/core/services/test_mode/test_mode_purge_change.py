"""`core.test_mode_purge`: the test-mode purge as a change of the queue.

The change deletes the bot's own stale messages in the channels it is asked of, and nothing else:
which messages are the bot's to take is `test_mode_purge.purgeable`'s rule. It is a member's change
carried out on the league lane whole, and it is not repeatable in the queue's sense: **only the same
purge is refused as a repeat**, the key being the channel named or "all" for a purge naming none,
so a purge of another channel queues behind it.

**It holds the hook it asks the parts through.** `held_messages_read` is handed in by the builder
that registers it and is read from no bot (architecture.md, "Services stay attached to the bot, and
are built in one place").

**The messages are chosen at the change's turn, not when the member confirmed.** One `choose` job
per channel previewed reads the channel as it stands then, asks every part which messages it holds,
and plans one `delete_message` job for each message taken, so a message posted while the purge
waited, and before the confirmation, may be among them; one posted at or after it is not
(`before`, the time of the confirmation, ISO 8601 with its offset). A last job, `close`, writes the
log channel's line, a purge that took nothing included, the member having acted. There is no audit
entry: a purge changes no configuration.

**The refusals are the check's**, judged at the ask and again as the change starts, in the same
words: test mode not on, and a channel named outright that is gone or where the bot lacks a
permission it needs. A channel of a purge naming none that is gone or not manageable at its
turn, whether or not the preview could read it, is **passed over** and named in the reply and the
line, the rest going ahead; the confirmation hands the change every channel of the sweep for it.
A `choose` job a league admin discarded is named the same way, the channel never having been read.
A `choose` job a league admin discarded is named the same way, the channel never having been read.

**A delete Discord refuses stops the queue** until it is retried or discarded; a Discard leaves
that message standing, uncounted, and the member's reply names it. A message already gone is left
gone, uncounted.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.core.services.test_mode import test_mode_purge
from leaguebot.core.services.test_mode.test_mode_service import test_mode_on
from leaguebot.core.services.test_mode.test_mode_settings import NOT_IN_TEST_MODE
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    GuildUnavailable,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.league_server import league_guild

KIND = "core.test_mode_purge"
CHOOSE = "choose"
DELETE_MESSAGE = "delete_message"
CLOSE = "close"

#: The value of `channel` in the payload of a purge naming no channel.
ALL = "all"

_COMMAND = "/test-mode purge"


async def _check(ctx: CheckContext) -> Verdict:
    """Test mode on, and a channel named outright still one the bot may clear. Where the league's
    server is not in the cache the channel is not judged: the purge's own jobs stop the queue."""
    async with get_connection(ctx.db_path) as db:
        if not await test_mode_on(db):
            return Verdict.refuse(NOT_IN_TEST_MODE)
    named = ctx.payload["channel"]
    if named != ALL:
        guild = await league_guild(ctx.bot)
        if guild is not None:
            found = test_mode_purge.clearable(guild, int(named))
            if isinstance(found, str):
                return Verdict.refuse(test_mode_purge.refusal_text(found))
    return Verdict.go()


def _choose(held_messages_read: AwaitedHook) -> Callable[[StepContext], Awaitable[StepResult]]:
    """The `choose` job's run, asking every part through *held_messages_read*."""

    async def choose(ctx: StepContext) -> StepResult:
        """Read one channel as it stands now and plan a `delete_message` job for each message the
        purge takes from it, or pass it over, naming why, where it is no longer one the bot may
        clear. A server not in the cache stops the queue."""
        channel_id = int(ctx.step_payload["channel_id"])
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise GuildUnavailable("the league's server is not in the cache")
        channel = test_mode_purge.clearable(guild, channel_id)
        if isinstance(channel, str):
            return StepResult(result={"channel_id": channel_id, "passed_over": channel})
        held = frozenset().union(*await held_messages_read.call())
        taken = await test_mode_purge.purgeable(
            channel, ctx.bot.user, held, datetime.fromisoformat(str(ctx.payload["before"]))
        )
        return StepResult(
            result={"channel_id": channel_id, "chosen": len(taken)},
            then=tuple(
                PlannedStep(DELETE_MESSAGE, {
                    "channel_id": channel_id, "message_id": message.id, "what": "bot message",
                })
                for message in taken
            ),
        )

    return choose


async def _describe_choose(ctx: StepContext) -> str:
    return f"choosing the bot's messages to delete in <#{ctx.step_payload['channel_id']}>"


async def _describe_delete(ctx: StepContext) -> str:
    return f"deleting one of the bot's messages in <#{ctx.step_payload['channel_id']}>"


@dataclass
class _Tally:
    """What became of a purge: by channel read, how many messages were deleted; the channels
    passed over, with why; and the links of the messages a Discard left standing."""

    deleted: dict[int, int] = field(default_factory=dict)
    passed_over: dict[int, str] = field(default_factory=dict)
    left: list[str] = field(default_factory=list)


def _tally(ctx: OutcomeContext) -> _Tally:
    tally = _Tally()
    for step in ctx.steps:
        result = step.result or {}
        if step.name == CHOOSE:
            channel_id = int(step.payload["channel_id"])
            if "passed_over" in result:
                tally.passed_over[channel_id] = str(result["passed_over"])
            elif "discarded" in result:
                # A read Discord failed and a league admin discarded: the channel was never read.
                tally.passed_over[channel_id] = (
                    f"❌ <#{channel_id}> could not be read, and the job was discarded"
                )
            else:
                tally.deleted.setdefault(channel_id, 0)
        elif step.name == DELETE_MESSAGE:
            if result.get("discarded"):
                tally.left.append(str(result.get("link", "a message")))
            elif result.get("deleted"):
                channel_id = int(step.payload["channel_id"])
                tally.deleted[channel_id] = tally.deleted.get(channel_id, 0) + 1
    return tally


async def _close(_db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
    """Write the log channel's line: the count deleted in each channel, the channels passed over
    and the messages that could not be deleted. A purge that took nothing is still recorded, the
    command having acted and found nothing."""
    tally = _tally(ctx)
    lines = [
        f"{ctx.named} | {_COMMAND} | Success",
        "  channels: "
        + (", ".join(f"<#{each}> {count}" for each, count in tally.deleted.items()) or "none"),
    ]
    if tally.passed_over:
        lines.append("  passed over: " + ", ".join(f"<#{each}>" for each in tally.passed_over))
    lines.append(f"  deleted: {sum(tally.deleted.values())}")
    lines.append(f"  could not delete: {len(tally.left)}")
    return StepResult(result={"closed": True}, lines=("\n".join(lines),))


async def _describe_close(_ctx: StepContext) -> str:
    return "recording the purge"


def _outcome(ctx: OutcomeContext) -> str:
    """The member's reply. Its channel count is of the channels something was deleted in, not of
    every channel read: the log line names each channel read, with its count."""
    tally = _tally(ctx)
    cleared = sum(1 for count in tally.deleted.values() if count)
    parts = [
        f"✅ Deleted {sum(tally.deleted.values())} bot message(s) in {cleared} channel(s)."
    ]
    if tally.passed_over:
        parts.append(
            "Passed over: " + "; ".join(f"{reason}." for reason in tally.passed_over.values())
        )
    if tally.left:
        parts.append(
            f"⚠️ {len(tally.left)} message(s) could not be deleted and a league admin discarded "
            f"the job: {', '.join(tally.left)}"
        )
    return " ".join(parts)


def _doing(payload: dict[str, Any]) -> str:
    named = payload["channel"]
    where = "every channel it covers" if named == ALL else f"<#{named}>"
    return f"Deleting the bot's old messages in {where}"


def _plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
    """One `choose` job for each channel previewed, then `close`."""
    return (
        *(PlannedStep(CHOOSE, {"channel_id": int(each)}) for each in payload["channel_ids"]),
        PlannedStep(CLOSE),
    )


def test_mode_purge_change(*, held_messages_read: AwaitedHook) -> ChangeType:
    """The `core.test_mode_purge` change type, for the builder to register, handed the hook every
    part is asked through for the messages it holds."""
    steps: dict[str, Step] = {
        CHOOSE: Step(CHOOSE, StepKind.ACT, _choose(held_messages_read), describe=_describe_choose),
        DELETE_MESSAGE: dataclasses.replace(
            standing_posts.delete_replaced_step(DELETE_MESSAGE), describe=_describe_delete
        ),
        CLOSE: Step(CLOSE, StepKind.SAVE, _close, describe=_describe_close),
    }
    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(CLOSE),),
        steps=steps,
        check=_check,
        key=lambda payload: f"{KIND}:{payload['channel']}",
        doing=_doing,
        outcome=_outcome,
        plan=_plan,
    )
