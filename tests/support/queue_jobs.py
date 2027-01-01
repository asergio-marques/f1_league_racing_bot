"""Made-up saves, posts and work on Discord, for the tests of the queue's own rules (#1206).

No module uses the queue's three kinds of job yet, so these stand in for them. Each kind here does
what its payload says, and a `World` holds what its jobs meet and what they did, by the name each
job is given:

- `fails[name]` is raised at every try of the job while it is set, and `gates[name]` holds a try
  part way (`hold`);
- `check_fails[name]` is raised by a save's check, `refuses[name]` is the refusal it gives, and
  `unneeded` the names no longer needed, which a save's check and a post's `still_due` both read;
- `tried` is every try begun and `done` every one that went through, each in order, and `shown`
  what each post read of `shows` as its try began.

A save writes its name into the `scratch` table of the `env` fixture of
`tests/framework/test_change_queue.py`, before it fails where it is to fail, so that a test sees
whether it was undone.

`ask_job` asks for one job, a member's or the bot's. The forms the jobs fill in are those of
`leaguebot.framework.services.queue.job_kinds`, read here as:

- `SaveJob(kind, check(db, ctx), run(db, ctx), doing, queue, name, waits_for, first)`, whose `first`
  gives the `FirstWork(do, undo)` done on Discord before the save, each a `FollowOn`; where the
  save does not go through, the `undo` of each one done is asked as a job of its own;
- `PostJob(kind, run(ctx), called, name, queue, place, due_at, part, waits_for, waits_for_kinds,
  still_due, holds_up, deletes, channel, needs)`, where `holds_up=False` is an edit, or a deletion
  with `deletes=True`, and `channel` and `needs` are the channel it is for and the permissions the
  bot must hold there;
- `DiscordJob(kind, run(ctx), called, name, queue)`.

Each of the three also takes `about`, the name of what it is about ("round:3"), `undiscardable`, what
would follow without the job where it may not be discarded, and `by_hand`, what is left to do by hand
where it is discarded, each None where there is nothing to say. `SaveJob` takes `works_while_ending`
too, True where its saves go through though what they are about is marked as ending.

A save asks for the posts that follow it as its result's `follow_ons`, and its reply speaks of them.

Where a field takes a payload it is a callable of it, as on `ChangeType`. They are registered and
asked as a change type is, through `ChangeQueue.register`, which refuses a kind of post that closes a
circle of `waits_for_kinds`, and `ChangeQueue.ask`.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import discord

from tests.support.change_queue import change_rows, http_error, member_interaction, text_channel

WHAT = "`/made-up`"
#: How a save's acknowledgement and replies say what it does.
DOING = "Doing the made-up thing"
#: What the bot needs in the channel a made-up post is for.
NEEDS = ("view_channel", "send_messages")


def missing_access() -> discord.HTTPException:
    """Discord's refusal for a missing permission: the league's to fix, so tried every time."""
    return http_error(discord.Forbidden, status=403, text="Missing Permissions", code=50013)


def busy_database() -> sqlite3.OperationalError:
    """What SQLite raises while another save holds the database: a temporary fault."""
    return sqlite3.OperationalError("database is locked")


def post_channel(env: Any, channel_id: int, **granted: bool) -> Any:
    """A channel of the league's server, found by its id, in which Discord has told the bot that it
    holds the permissions *granted* and no other."""
    channel = text_channel(channel_id)
    channel.mention = f"<#{channel_id}>"
    channel.permissions_for.return_value = discord.Permissions(**granted)
    others = env.bot.get_channel.side_effect
    env.bot.get_channel.side_effect = (
        lambda asked: channel if asked == channel_id else others(asked))
    return channel


@dataclass
class World:
    """What the made-up jobs meet, and what they did; see the module."""

    fails: dict[str, BaseException] = field(default_factory=dict)
    check_fails: dict[str, BaseException] = field(default_factory=dict)
    refuses: dict[str, str] = field(default_factory=dict)
    unneeded: set[str] = field(default_factory=set)
    gates: dict[str, SimpleNamespace] = field(default_factory=dict)
    shows: dict[str, str] = field(default_factory=dict)
    tried: list[str] = field(default_factory=list)
    done: list[str] = field(default_factory=list)
    shown: list[str] = field(default_factory=list)
    checks: list[tuple[Any, bool]] = field(default_factory=list)
    saves: list[Any] = field(default_factory=list)

    def hold(self, name: str) -> SimpleNamespace:
        """Hold the next try of *name* once it has begun: `entered` is set then, and the try goes
        on once `release` is."""
        gate = SimpleNamespace(entered=asyncio.Event(), release=asyncio.Event())
        self.gates[name] = gate
        return gate

    async def meet(self, name: str) -> None:
        """A try of *name* begins: noted, held where it is to be, and failed where it is to fail."""
        self.tried.append(name)
        gate = self.gates.pop(name, None)
        if gate is not None:
            gate.entered.set()
            await gate.release.wait()
        if name in self.fails:
            raise self.fails[name]


def _queue_of(payload: dict[str, Any]) -> str:
    return str(payload["queue"])


def _name_of(payload: dict[str, Any]) -> str:
    return str(payload["name"])


def _waits_for(payload: dict[str, Any]) -> tuple[str, ...]:
    return tuple(payload.get("waits_for", ()))


def _common() -> dict[str, Any]:
    """What a job of any kind says of itself: what it is about, and what its discard would leave.
    Each is read from its payload."""
    return {"about": lambda payload: payload.get("about"),
            "undiscardable": lambda payload: payload.get("undiscardable"),
            "by_hand": lambda payload: payload.get("by_hand")}


def save_kind(world: World, kind: str = "save", **more: Any) -> Any:
    """A kind of save. Its payload may name the work on Discord it needs first (`first`), each
    piece done by a job of the kind `work` and undone by another, named "undo <name>", and the
    posts that follow it (`posts`), each of the kind `post`, in the save's own queue, for its
    payload's `channel` and for the same request. *more* may give `works_while_ending`."""
    from leaguebot.framework.models.change import FollowOn, StepResult, Verdict
    from leaguebot.framework.services.queue.job_kinds import FirstWork, SaveJob

    async def _check(db: Any, ctx: Any) -> Any:
        name = ctx.payload["name"]
        world.checks.append((db, db.in_transaction))
        if name in world.check_fails:
            raise world.check_fails[name]
        if name in world.unneeded:
            return Verdict.not_due("the round was cancelled")
        if name in world.refuses:
            return Verdict.refuse(world.refuses[name])
        return Verdict.go()

    async def _run(db: Any, ctx: Any) -> Any:
        name = ctx.payload["name"]
        world.saves.append(db)
        await db.execute("INSERT INTO scratch (v) VALUES (?)", (name,))
        await world.meet(name)
        world.done.append(name)
        return StepResult(follow_ons=tuple(
            FollowOn("post", {"name": post, "queue": ctx.payload["queue"],
                              "channel": ctx.payload.get("channel")}, WHAT)
            for post in ctx.payload.get("posts", ())
        ))

    def _work(name: str, payload: dict[str, Any]) -> Any:
        return FollowOn("work", {"name": name, "queue": payload["queue"]}, name)

    def _first(payload: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(
            FirstWork(do=_work(name, payload), undo=_work(f"undo {name}", payload))
            for name in payload.get("first", ())
        )

    return SaveJob(kind=kind, check=_check, run=_run, doing=lambda _payload: DOING,
                   queue=_queue_of, name=_name_of, waits_for=_waits_for, first=_first,
                   **_common(), **more)


def post_kind(world: World, kind: str = "post", **more: Any) -> Any:
    """A kind of post, due at its payload's `due` and then by its `part`, for its payload's
    `channel` where it names one. *more* may give its `place`, the kinds it may wait for
    (`waits_for_kinds`), or `holds_up=False` for an edit, with `deletes=True` for a deletion."""
    from leaguebot.framework.models.change import StepResult
    from leaguebot.framework.services.queue.job_kinds import PostJob

    async def _run(ctx: Any) -> Any:
        name = ctx.payload["name"]
        reads = world.shows.get(name, "")
        await world.meet(name)
        world.done.append(name)
        world.shown.append(reads)
        return StepResult()

    async def _still_due(ctx: Any) -> bool:
        return ctx.payload["name"] not in world.unneeded

    def _due_at(payload: dict[str, Any]) -> datetime | None:
        return datetime.fromisoformat(payload["due"]) if "due" in payload else None

    return PostJob(kind=kind, run=_run, called=_name_of, name=_name_of, queue=_queue_of,
                   due_at=_due_at, part=lambda payload: int(payload.get("part", 0)),
                   waits_for=_waits_for, still_due=_still_due, needs=NEEDS,
                   channel=lambda payload: payload.get("channel"), **_common(), **more)


def work_kind(world: World, kind: str = "work", **more: Any) -> Any:
    """A kind of work on Discord, such as giving a role."""
    from leaguebot.framework.models.change import StepResult
    from leaguebot.framework.services.queue.job_kinds import DiscordJob

    async def _run(ctx: Any) -> Any:
        name = ctx.payload["name"]
        await world.meet(name)
        world.done.append(name)
        return StepResult()

    return DiscordJob(kind=kind, run=_run, called=_name_of, name=_name_of, queue=_queue_of,
                      **_common(), **more)


async def ask_job(env: Any, kind: str, name: str, *, queue: str = "league", by_bot: bool = False,
                  interaction: Any = None, what: str | None = None,
                  **payload: Any) -> int | None:
    """Ask for the job *name* of *kind* in *queue*: the bot's own where *by_bot*, else a member's,
    through *interaction* where given. *what* is the request as the log channel names it, by
    default the job's name for the bot's own and `WHAT` for a member's. *payload* is the rest of
    what it is asked with."""
    from leaguebot.framework.models.change import ChangeOrigin

    asked = {"name": name, "queue": queue, **payload}
    if isinstance(asked.get("due"), datetime):
        asked["due"] = asked["due"].isoformat()
    if by_bot:
        return await env.bot.change_queue.ask(
            kind, asked, what=what or name, origin=ChangeOrigin.BOT)
    return await env.bot.change_queue.ask(
        kind, asked, what=what or WHAT, interaction=interaction or member_interaction(env.bot))


async def unfinished(env: Any) -> list[str]:
    """The name of each job asked for and not yet over, in the order asked."""
    return [json.loads(row["payload"])["name"] for row in await change_rows(env.db_path)
            if row["state"] in ("QUEUED", "RUNNING")]


async def until(holds: Callable[[], bool], *, timeout: float = 5.0) -> None:
    """Wait for the started queue's own workers to bring *holds* about."""
    async def _wait() -> None:
        while not holds():
            await asyncio.sleep(0.01)

    await asyncio.wait_for(_wait(), timeout)
