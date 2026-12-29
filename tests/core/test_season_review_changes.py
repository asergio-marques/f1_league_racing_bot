"""A season review on the change queue (#439, slice 6b, C92–C98, C97a).

Today `/season placements-review` and `/season config-review` draw and post their review at once,
off the queue: the pictures and the report as the command's follow-ups, the question bound to an
`_ApproveView` whose five minutes run in memory, and the view, a refused press, a confirmation and
the restart's sweep each delete the review themselves. On the queue (decision 5, "Whole review on
the queue"; decision 19):

- `season.review.take_down` (C92), the bot's: one `delete_messages` job for the whole review, by
  id, deleting in one bulk request what is young enough and one message at a time what is not (or
  where the bot may not manage messages), a message already gone or a channel gone completing
  (#637); then `post_expiry`, the notice pinging the reviewer, but where the review was confirmed;
  then `forget`, which drops the `season_review_prompts` row and, but where confirmed, records
  the review's lapse. A refused delete stops the queue, saying how many of the review's messages
  could not be deleted, and a retry deletes only those; a Discard names each as a link for
  deletion by hand. Its payload is
  `{channel_id, question_id, report_ids, reviewer_id, review, ending}`, *ending* one of
  `confirmed`, `expired`, `restart`, `refused` (the season has changed since the review) and
  `late` (a press after the five minutes).
- `season.review.post` (C93), the reviewer's: `post_drawing_notice` where pictures are due, one
  `draw_and_post` per picture in order, `delete_drawing_notice`, one `post_report` per section,
  `post_question` (whose record writes the prompt row with every report id and the evidence the
  report was computed from) and `arm_expiry`, which arms the `review_expiry` timer five minutes
  from the question's posting. A picture is drawn through the callable the builder hands the
  factory (`drawing`, run off the event loop), and posted as text in the same try where Discord
  refuses it; one that will not draw is no stop: the question is withheld and the reviewer
  told why, in their reply or, once that can no longer be updated, the log channel.

The factories are `season_review_take_down_change()`, whose step judges a message's age by the
clock the queue hands its job, and `season_review_post_change(drawing=..., approve_view=...,
scheduler=..., now=...)` in `leaguebot.core.services.seasons.season_review_changes`; the
builder registers them with the image module's drawing, its own view factory, the scheduler service,
which `arm_expiry` arms its timer through, and the queue's clock, which stamps the question's
posting (no step looks a service up on the bot).

The league: `league_double`'s, its review channel 700 found on the league's server, Alex (4242)
the reviewer of season 1's placements.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import (
    INTERACTION_CHANNEL_ID,
    LOG_CHANNEL_ID,
    MEMBER_ID,
    SERVER_ID,
    Clock,
    acknowledgement,
    attach_queue,
    change_rows,
    discard_job,
    history_channel,
    http_error,
    league_double,
    member_interaction,
    post_in,
    refuse_the_job,
    register,
    retry_job,
    run_queue,
    seed_server,
    step_rows,
    stopped_job,
    updated_reply,
)
from tests.support.review_prompts import store_review_prompt


NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
REVIEW_CHANNEL = 700
REVIEWER = MEMBER_ID
PLACEMENTS = "/season placements-review"
TAKE_DOWN = "season.review.take_down"
BOT_USER = SimpleNamespace(id=1, name="LeagueBot")


def _alex() -> Any:
    alex = MagicMock()
    alex.id = REVIEWER
    alex.display_name = "Alex"
    alex.mention = f"<@{REVIEWER}>"
    return alex


def _server(bot: Any, *channels: Any) -> None:
    """Let *bot* and the league's server find *channels* beside the log and interaction channels,
    and Alex on the server; any other channel is gone."""
    known = {LOG_CHANNEL_ID: bot.log_channel, INTERACTION_CHANNEL_ID: bot.interaction_channel}
    known.update({channel.id: channel for channel in channels})

    async def _fetch(channel_id: int) -> Any:
        if channel_id in known:
            return known[channel_id]
        raise http_error(discord.NotFound, status=404, text="Unknown Channel")

    alex = _alex()
    guild = MagicMock(spec=discord.Guild)
    guild.id = SERVER_ID
    guild.me = BOT_USER
    guild.get_channel = MagicMock(side_effect=known.get)
    guild.get_member = MagicMock(side_effect=lambda uid: alex if uid == REVIEWER else None)
    for channel in channels:
        channel.guild = guild
    bot.get_channel = MagicMock(side_effect=known.get)
    bot.fetch_channel = AsyncMock(side_effect=_fetch)
    bot.get_guild = MagicMock(return_value=guild)


def _standing_review_channel(at: datetime | None = None) -> Any:
    """Review channel 700, holding a review the bot posted: its report R1 and R2, then its
    question Q, posted *at* where given and else so long ago that Discord would delete them only
    one at a time. Each message deleted is kept in `deleted`; what the channel is sent, in
    `sent`."""
    channel = history_channel(REVIEW_CHANNEL)
    channel.sent = []

    async def _send(content: str = "", **kwargs: Any) -> Any:
        channel.sent.append((content, kwargs))
        return post_in(channel, BOT_USER)

    channel.send = AsyncMock(side_effect=_send)
    channel.r1 = post_in(channel, BOT_USER, at=at)
    channel.r2 = post_in(channel, BOT_USER, at=at)
    channel.q = post_in(channel, BOT_USER, at=at)
    return channel


@pytest.fixture
async def standing(tmp_path):
    """The league's queue with every change type the builder registers, and Alex's placements
    review of season 1 standing in channel 700, recorded in `season_review_prompts`."""
    return await _standing(tmp_path)


async def _standing(tmp_path: Any, *, at: datetime | None = None) -> Any:
    """`standing`'s league, Alex's review posted *at* where given (`_standing_review_channel`)."""
    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    bot = league_double(db_path)
    bot.user = BOT_USER
    channel = _standing_review_channel(at)
    _server(bot, channel)
    clock = Clock(NOW)
    attach_queue(bot, db_path, now=clock)
    async with get_connection(db_path) as db:
        await store_review_prompt(
            db, season_id=1, channel_id=REVIEW_CHANNEL, message_id=channel.q.id,
            reviewer_id=REVIEWER, review=PLACEMENTS, verb="approved",
            report_message_ids=(channel.r1.id, channel.r2.id),
        )
        await db.commit()
    return SimpleNamespace(db_path=db_path, bot=bot, channel=channel, clock=clock)


async def _take_down(env: Any, ending: str) -> None:
    """The bot asks for Alex's review in channel 700 to be taken down, as *ending* has it."""
    from leaguebot.framework.models.change import ChangeOrigin

    channel = env.channel
    await env.bot.change_queue.ask(
        TAKE_DOWN,
        {"channel_id": REVIEW_CHANNEL, "question_id": channel.q.id,
         "report_ids": [channel.r1.id, channel.r2.id], "reviewer_id": REVIEWER,
         "review": PLACEMENTS, "ending": ending},
        what="taking the placements review down", origin=ChangeOrigin.BOT,
    )


async def _prompts(db_path: str) -> list[Any]:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT * FROM season_review_prompts")
        return list(await cursor.fetchall())


async def _changes(env: Any, kind: str) -> list[dict[str, Any]]:
    return [row for row in await change_rows(env.db_path) if row["kind"] == kind]


def _log(env: Any) -> str:
    return "\n".join(env.bot.log_channel.sent)


async def test_a_take_down_deletes_the_review_in_one_request_and_forgets_the_prompt(tmp_path):
    """Alex's review stands in channel 700, posted just now: report R1 and R2, question Q; the bot
    may manage messages there. The bot asks for it to be taken down, confirmed. Nothing is deleted
    until the queue runs; then Q, R1 and R2 are deleted in one bulk request and none on its own,
    the prompt's row is gone and the change is done."""
    standing = await _standing(tmp_path, at=NOW)
    channel = standing.channel
    review = (channel.q, channel.r1, channel.r2)

    await _take_down(standing, "confirmed")
    deleted_before = list(channel.deleted)
    await run_queue(standing.bot)

    assert deleted_before == []
    assert [sorted(ids) for ids in channel.bulk_calls] == [sorted(m.id for m in review)]
    assert not any(message.delete.await_count for message in review)
    assert {m.id for m in channel.deleted} == {m.id for m in review}
    assert channel.messages == []
    assert await _prompts(standing.db_path) == []
    [change] = await _changes(standing, TAKE_DOWN)
    assert change["state"] == "DONE"


async def test_a_take_down_of_a_review_older_than_fourteen_days_deletes_it_message_by_message(
    tmp_path,
):
    """Alex's review stands in channel 700, posted fifteen days ago, too old for Discord to delete
    in bulk. The bot asks for it to be taken down, confirmed: Q, R1 and R2 are each deleted on
    their own, the question first, with no bulk request; nothing stops the queue, the prompt's row
    is gone and the change is done."""
    standing = await _standing(tmp_path, at=NOW - timedelta(days=15))
    channel = standing.channel

    await _take_down(standing, "confirmed")
    await run_queue(standing.bot)

    assert channel.bulk_calls == []
    assert channel.deleted[0] is channel.q
    assert {m.id for m in channel.deleted} == {channel.q.id, channel.r1.id, channel.r2.id}
    assert await stopped_job(standing.db_path) is None
    assert await _prompts(standing.db_path) == []
    [change] = await _changes(standing, TAKE_DOWN)
    assert change["state"] == "DONE"


@pytest.mark.parametrize(
    ("ending", "lapses"),
    [
        pytest.param("expired", True, id="expired"),
        pytest.param("refused", False, id="closed, the season changed"),
    ],
)
async def test_an_expired_take_down_posts_the_expiry_notice_pinging_the_reviewer(
    standing, ending, lapses,
):
    """Alex's review ran its five minutes and the bot asks for it to be taken down, expired; or
    the season has changed since the review and it is to be taken down, refused. Once the queue
    runs the review is deleted, then one notice is posted in channel 700 naming
    `/season placements-review` to run again and allowed to ping Alex and nobody else. The log
    channel records the expired review's lapse, started by Alex, and none for the refused one,
    whose press was recorded as it was refused."""
    channel = standing.channel

    await _take_down(standing, ending)
    await run_queue(standing.bot)

    # The notice is itself a message the channel now holds: the review's three are gone.
    assert [m for m in channel.messages if m in (channel.q, channel.r1, channel.r2)] == []
    [(notice, kwargs)] = channel.sent
    assert f"<@{REVIEWER}>" in notice and PLACEMENTS in notice
    mentions = kwargs.get("allowed_mentions")
    assert mentions is not None and mentions.roles is False and mentions.everyone is False
    assert [user.id for user in mentions.users] == [REVIEWER]
    assert ("lapsed" in _log(standing)) is lapses
    if lapses:
        assert PLACEMENTS in _log(standing) and "Alex" in _log(standing)


async def test_a_closed_notice_discord_refuses_is_named_as_such_in_the_stop(standing):
    """The season has changed since Alex's review and the bot asks for it to be taken down,
    refused. The review is deleted, but Discord refuses the notice that takes its place in channel
    700, so the queue stops there. The log channel's notice of the stop says the job was telling
    Alex their review was closed because the season has changed, not that it expired."""
    standing.channel.send = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions"))

    await _take_down(standing, "refused")
    await run_queue(standing.bot)

    job = await stopped_job(standing.db_path)
    assert job is not None and job["name"] == "post_expiry"
    # The log sets its mentions in code marks.
    [stop] = [line.replace("`", "") for line in standing.bot.log_channel.sent
              if "The queue is stopped at job #" in line]
    assert (f"telling <@{REVIEWER}> their review was closed because the season has changed"
            in stop), stop
    assert "expired" not in stop, stop


async def test_a_confirmed_take_down_posts_no_notice(standing):
    """Alex's review was approved and the bot asks for it to be taken down, confirmed. Once the
    queue runs the review is deleted, nothing is posted in channel 700 and no lapse is recorded."""
    await _take_down(standing, "confirmed")
    await run_queue(standing.bot)

    assert standing.channel.sent == []
    assert "lapsed" not in _log(standing)


def _not_deleted(env: Any) -> str:
    """The log channel's NOT DELETED line for Alex's review."""
    [line] = [line for line in env.bot.log_channel.sent if "NOT DELETED" in line]
    return line


@pytest.mark.parametrize(
    ("refused", "reason"),
    [
        pytest.param(("r1",), "1 message of the review could not be deleted", id="R1"),
        pytest.param(("r1", "r2"), "2 messages of the review could not be deleted",
                     id="R1 and R2"),
    ],
)
async def test_a_refused_delete_stops_the_queue_and_a_discard_names_it(standing, refused, reason):
    """Discord refuses to delete report message R1, or R1 and R2. The bot asks for the review to
    be taken down, expired: every other message of it is deleted, and the queue stops once, at the
    review's one delete job, with one notice: deleting the review's messages from channel 700,
    because 1 message (or 2 messages) of the review could not be deleted. A league admin discards
    it: the change goes on, the refused messages stand, the expiry notice still pings Alex and
    names the review to run again, the prompt's row is gone, and the log channel's NOT DELETED
    line names each refused message, as a link, and no other, for deletion by hand."""
    channel = standing.channel
    review = {"q": channel.q, "r1": channel.r1, "r2": channel.r2}
    for name in refused:
        review[name].fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    left = [review[name] for name in refused]
    gone = [message for name, message in review.items() if name not in refused]

    await _take_down(standing, "expired")
    await run_queue(standing.bot)

    job = await stopped_job(standing.db_path)
    assert job is not None and job["name"] == "delete_messages"
    assert {m.id for m in channel.deleted} == {m.id for m in gone}
    [stop] = [line for line in standing.bot.log_channel.sent
              if "of the review could not be deleted" in line]
    assert reason in stop
    assert f"deleting the review's messages from <#{REVIEW_CHANNEL}>" in stop

    await discard_job(standing.bot)
    await run_queue(standing.bot)

    # The expiry notice is itself a message the channel holds: of the review's three, the refused
    # stand, in whatever order.
    assert sorted(m.id for m in channel.messages if m in review.values()) == sorted(
        m.id for m in left)
    [(notice, _)] = channel.sent
    assert f"<@{REVIEWER}>" in notice and PLACEMENTS in notice
    assert await _prompts(standing.db_path) == []
    line = _not_deleted(standing)
    assert "by hand" in line
    assert all(f"/{REVIEW_CHANNEL}/{m.id}" in line for m in left)
    assert not any(str(m.id) in line for m in gone)
    [change] = await _changes(standing, TAKE_DOWN)
    assert change["state"] == "DONE"


async def test_a_retry_deletes_only_what_the_last_try_left(tmp_path):
    """Alex's review stands in channel 700, posted just now. Discord refuses the bulk request,
    then refuses to delete R1 on its own: Q and R2 are deleted one at a time and the queue stops.
    The fault is lifted and a league manager presses Retry: R1 alone is deleted, on its own, with
    no second bulk request; the prompt's row is gone and the change is done."""
    standing = await _standing(tmp_path, at=NOW)
    channel = standing.channel
    channel.bulk_fails = http_error(status=500, text="Discord failed")
    channel.r1.fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")

    await _take_down(standing, "confirmed")
    await run_queue(standing.bot)
    assert {m.id for m in channel.deleted} == {channel.q.id, channel.r2.id}

    channel.bulk_fails = None
    channel.r1.fails = None
    await retry_job(standing.bot)

    assert len(channel.bulk_calls) == 1
    assert channel.deleted[-1] is channel.r1
    assert channel.messages == []
    assert await stopped_job(standing.db_path) is None
    assert await _prompts(standing.db_path) == []
    [change] = await _changes(standing, TAKE_DOWN)
    assert change["state"] == "DONE"


@pytest.mark.parametrize(
    "server_recorded",
    [
        pytest.param(True, id="server recorded"),
        pytest.param(
            False, id="no server recorded",
        ),
    ],
)
async def test_a_discard_after_a_failed_channel_lookup_names_every_message_of_the_review(
    standing, server_recorded,
):
    """Channel 700 is in no cache and Discord fails to look it up (500). The bot asks for Alex's
    review to be taken down, confirmed: the queue stops at the review's delete job, nothing
    deleted. A league admin discards it: the change goes on and is done, the prompt's row is gone,
    and the log channel's NOT DELETED line names Q, R1 and R2, each as a link to its message on
    the league's server. Where the bot's record holds no league server by then, there is no log
    channel to post the line in and no link to give: the NOT DELETED line forgetting the review
    returns names each as its id in channel 700."""
    channel = standing.channel
    _server(standing.bot)

    async def _fetch(channel_id: int) -> Any:
        if channel_id == REVIEW_CHANNEL:
            raise http_error(status=500, text="Discord failed")
        return {LOG_CHANNEL_ID: standing.bot.log_channel,
                INTERACTION_CHANNEL_ID: standing.bot.interaction_channel}[channel_id]

    standing.bot.fetch_channel = AsyncMock(side_effect=_fetch)

    await _take_down(standing, "confirmed")
    await run_queue(standing.bot)
    job = await stopped_job(standing.db_path)
    assert job is not None and job["name"] == "delete_messages"

    if not server_recorded:
        async with get_connection(standing.db_path) as db:
            await db.execute("UPDATE server_configs SET server_id = NULL")
            await db.commit()
    await discard_job(standing.bot)
    await run_queue(standing.bot)

    assert channel.deleted == []
    assert await stopped_job(standing.db_path) is None
    assert await _prompts(standing.db_path) == []
    line = _not_deleted(standing) if server_recorded else await _forget_line(standing)
    for message in (channel.q, channel.r1, channel.r2):
        named = (f"https://discord.com/channels/{SERVER_ID}/{REVIEW_CHANNEL}/{message.id}"
                 if server_recorded else f"{message.id} in <#{REVIEW_CHANNEL}>")
        assert named in line
    if not server_recorded:
        assert "https://" not in line
    [change] = await _changes(standing, TAKE_DOWN)
    assert change["state"] == "DONE"


async def _forget_line(env: Any) -> str:
    """The NOT DELETED line that forgetting Alex's review returns, the take-down's `forget` run
    again on the change's steps as the queue holds them."""
    from leaguebot.core.services.seasons.season_review_changes import (
        season_review_take_down_change,
    )
    from leaguebot.framework.services.queue.change_types import StepContext, StepView

    [change] = await _changes(env, TAKE_DOWN)
    rows = await step_rows(env.db_path, change["id"])
    [forget] = [row for row in rows if row["name"] == "forget"]
    ctx = StepContext(
        bot=env.bot, db_path=env.db_path, change_id=change["id"], kind=TAKE_DOWN,
        payload=json.loads(change["payload"]), what=change["what"], actor_id=None,
        actor_name=None, named="", now=env.clock(), step_name="forget",
        step_payload=json.loads(forget["payload"]),
        steps=tuple(StepView(row["name"], json.loads(row["payload"]), row["result"],
                             row["done_at"] is not None) for row in rows),
    )
    async with get_connection(env.db_path) as db:
        result = await season_review_take_down_change().steps["forget"].run(db, ctx)
    [line] = [line for line in result.lines if "NOT DELETED" in line]
    return line


CANNOT_DISCARD_FORGET = (
    f"⛔ This job can't be discarded: without it <@{REVIEWER}>'s review would stay on the bot's "
    "record, and the next restart would tell them it expired and record it as lapsed. Fix what "
    "stopped it and press **Retry**."
)


async def test_forgetting_a_taken_down_review_cannot_be_discarded(standing):
    """Alex's review was approved and the bot asks for it to be taken down, confirmed. Its three
    messages are deleted, then forgetting the review's record fails and stops the queue. A league
    admin's Discard on it is refused, saying Alex's review would stay on the bot's record and the
    next restart would tell them it expired; the queue stays stopped there and the prompt's row
    stands. Once the fault is lifted, Retry forgets the review and the change is done."""
    with patch(
        "leaguebot.core.services.seasons.season_review_changes.mark_press",
        side_effect=RuntimeError("the press register is locked"),
    ):
        await _take_down(standing, "confirmed")
        await run_queue(standing.bot)
        job = await stopped_job(standing.db_path)
        assert job is not None and job["name"] == "forget"

        discarding = await discard_job(standing.bot)

        said = [str(call.args[0] if call.args else call.kwargs.get("content", ""))
                for call in (discarding.response.send_message.await_args_list
                             + discarding.followup.send.await_args_list)]
        assert CANNOT_DISCARD_FORGET in said
        job = await stopped_job(standing.db_path)
        assert job is not None and job["name"] == "forget"
        assert len(await _prompts(standing.db_path)) == 1

    await retry_job(standing.bot)

    assert await _prompts(standing.db_path) == []
    [change] = await _changes(standing, TAKE_DOWN)
    assert change["state"] == "DONE"


async def test_a_take_down_whose_channel_is_gone_completes(standing):
    """Channel 700 has been deleted from the server, Alex's review with it. The bot asks for the
    review to be taken down, expired: the change completes without stopping the queue, posts no
    notice, and the prompt's row is gone."""
    _server(standing.bot)

    await _take_down(standing, "expired")
    await run_queue(standing.bot)

    assert await stopped_job(standing.db_path) is None
    assert standing.channel.sent == []
    assert await _prompts(standing.db_path) == []
    [change] = await _changes(standing, TAKE_DOWN)
    assert change["state"] == "DONE"


# ---------------------------------------------------------------------------
# season.review.post (C93)
# ---------------------------------------------------------------------------

POST = "season.review.post"
TIMER = "review_expiry"
PICTURES = [
    {"name": "Pro calendar", "division_id": 11, "kind": "calendar",
     "text": "\U0001f4c5 Pro calendar, as text"},
    {"name": "Pro lineup", "division_id": 11, "kind": "lineup",
     "text": "\U0001f465 Pro lineup, as text"},
]
REPORT = ["**Season 1 placements**", "Pro: Kevin to Echo, Liam to Hotel"]
QUESTION = "Approve these placements?"
EVIDENCE = {"season_id": 1, "fingerprint": "f00d"}
#: The view the builder's factory makes for the question, stood in.
APPROVE = SimpleNamespace(name="the Approve button")


class _Drawing:
    """The drawing the builder hands: draws a picture to a file, recording each picture asked
    and the thread it ran on. A picture named in `broken` will not draw for a fault in the bot
    (its template's font cannot be loaded); one named in `refused` is refused for a fault in its
    template, the league's to correct; and one named in `absent` will not draw because Inkscape
    is not installed on the host."""

    def __init__(self, folder: Any) -> None:
        self.folder = folder
        self.asked: list[str] = []
        self.threads: list[Any] = []
        self.broken: set[str] = set()
        self.refused: set[str] = set()
        self.absent: set[str] = set()
        #: Where set, the channel whose events are counted at each drawing, in `seen`.
        self.channel: Any = None
        self.seen: list[int] = []

    def __call__(self, picture: Any) -> Any:
        import threading

        self.asked.append(picture["name"])
        self.threads.append(threading.current_thread())
        if self.channel is not None:
            self.seen.append(len(self.channel.events))
        if picture["name"] in self.broken:
            raise RuntimeError("the template's font could not be loaded")
        if picture["name"] in self.refused:
            from leaguebot.core.services.seasons.season_review_changes import PictureNotDrawn

            raise PictureNotDrawn("\u274c the lineup: the template has no rows")
        if picture["name"] in self.absent:
            from leaguebot.core.models.fault_source import FaultSource
            from leaguebot.core.services.seasons.season_review_changes import PictureNotDrawn

            raise PictureNotDrawn("\u274c Inkscape is not installed on this host.",
                                  source=FaultSource.HOST)
        drawn = self.folder / f"{picture['kind']}-{picture['division_id']}.png"
        drawn.write_bytes(b"\x89PNG\r\n\x1a\n")
        return drawn


def _review_channel() -> Any:
    """Review channel 700, empty. What it is sent is kept in `sent` (content and keywords) and
    `events` ("post" or "delete", the message) in order; `refuse_files`, set, refuses any message
    carrying a file."""
    channel = history_channel(REVIEW_CHANNEL)
    channel.sent = []
    channel.events = []
    channel.refuse_files = None

    async def _send(content: str = "", **kwargs: Any) -> Any:
        if channel.refuse_files is not None and (kwargs.get("file") or kwargs.get("files")):
            raise channel.refuse_files
        message = post_in(channel, BOT_USER)
        message.content = content
        message.view = kwargs.get("view")
        message.picture = kwargs.get("file") or kwargs.get("files")
        channel.sent.append((content, kwargs))
        channel.events.append(("post", message))
        deleting = message.delete.side_effect

        async def _delete(*args: Any, **kw: Any) -> None:
            await deleting(*args, **kw)
            channel.events.append(("delete", message))

        message.delete = AsyncMock(side_effect=_delete)
        return message

    channel.send = AsyncMock(side_effect=_send)
    return channel


@pytest.fixture
async def posting(tmp_path):
    """The league, its empty review channel 700, and the drawing the builder hands; the queue is
    attached by `_attach`."""
    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    bot = league_double(db_path)
    bot.user = BOT_USER
    channel = _review_channel()
    _server(bot, channel)
    folder = tmp_path / "drawn"
    folder.mkdir()
    return SimpleNamespace(db_path=db_path, bot=bot, channel=channel, clock=Clock(NOW),
                           drawing=_Drawing(folder), views=[])


def _attach(env: Any) -> None:
    """Register `season.review.post`, built by its factory with the test's drawing, a view
    factory recording each payload it makes the question's view for, the bot's scheduler
    service and the queue's clock, handed as the builder hands them."""
    from leaguebot.core.services.seasons.season_review_changes import season_review_post_change

    def approve_view(payload: Any) -> Any:
        env.views.append(payload)
        return APPROVE

    attach_queue(env.bot, env.db_path, now=env.clock, types=(
        season_review_post_change(drawing=env.drawing, approve_view=approve_view,
                                  scheduler=env.bot.scheduler_service, now=env.clock),
    ))


def _payload() -> dict[str, Any]:
    return {"channel_id": REVIEW_CHANNEL, "season_id": 1, "reviewer_id": REVIEWER,
            "review": PLACEMENTS, "pictures": PICTURES, "report": REPORT,
            "question": QUESTION, "evidence": EVIDENCE}


async def _review(env: Any) -> Any:
    """Alex's `/season placements-review` asks the queue to post his review of season 1 in
    channel 700; the queue is not run."""
    interaction = member_interaction(env.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    await env.bot.change_queue.ask(POST, _payload(), interaction=interaction,
                                   what="posting the placements review")
    return interaction


def _posts(channel: Any) -> list[Any]:
    return [message for event, message in channel.events if event == "post"]


def _question(channel: Any) -> Any:
    return [m for m in _posts(channel) if m.content == QUESTION][-1]


async def test_a_review_posts_the_drawing_notice_before_drawing_and_deletes_it_after(posting):
    """Alex's review of season 1 carries Pro's calendar and lineup pictures. Once the queue runs,
    "🎨 Drawing the graphics for this review — one moment." is posted in channel 700 before the
    first picture is drawn, and deleted after both pictures are posted and before the report's
    first section appears."""
    _attach(posting)
    posting.drawing.channel = posting.channel
    await _review(posting)
    await run_queue(posting.bot)

    channel = posting.channel
    notice = _posts(channel)[0]
    assert notice.content.startswith("\U0001f3a8 Drawing the graphics")
    assert posting.drawing.seen and min(posting.drawing.seen) >= 1
    order = channel.events
    deleted_at = order.index(("delete", notice))
    pictures = [i for i, (event, m) in enumerate(order) if event == "post" and m.picture]
    first_report = next(i for i, (event, m) in enumerate(order)
                        if event == "post" and m.content == REPORT[0])
    assert len(pictures) == 2 and max(pictures) < deleted_at < first_report


async def test_each_review_picture_is_drawn_and_posted_by_a_job_of_its_own_in_order(posting):
    """Alex's review carries Pro's calendar, then its lineup. Once the queue runs, the calendar is
    drawn and posted, then the lineup, each by a `draw_and_post` job of its own; the report's two
    sections follow in order and then the question, carrying the Approve view the builder's
    factory made for this review."""
    _attach(posting)
    await _review(posting)
    await run_queue(posting.bot)

    [change] = await _changes(posting, POST)
    assert change["state"] == "DONE"
    names = [job["name"] for job in await step_rows(posting.db_path, change["id"])]
    assert names.count("draw_and_post") == 2
    assert posting.drawing.asked == ["Pro calendar", "Pro lineup"]
    posts = _posts(posting.channel)
    pictures = [m for m in posts if m.picture]
    assert len(pictures) == 2
    contents = [m.content for m in posts]
    assert contents[-3:] == [*REPORT, QUESTION]
    assert _question(posting.channel).view is APPROVE
    assert posting.views and posting.views[0]["season_id"] == 1



async def test_a_review_picture_is_posted_after_the_report_sections_it_follows(posting):
    """Alex's review of season 1 has three report sections: the season's heading, Pro's
    configuration and the season's unsettled signups. Pro's calendar and lineup each follow one
    section, the heading. Once the queue runs, channel 700 reads: the drawing notice, the
    heading, Pro's calendar, Pro's lineup, the notice deleted as soon as the lineup is up, Pro's
    configuration and the unsettled signups, then the question."""
    _attach(posting)
    report = ["**Season 1 placements**", "\U0001f4c2 **Configuration**", "**Unsettled signups**"]
    pictures = [{**picture, "after_sections": 1} for picture in PICTURES]
    interaction = member_interaction(posting.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    await posting.bot.change_queue.ask(
        POST, {**_payload(), "pictures": pictures, "report": report},
        interaction=interaction, what="posting the placements review",
    )
    await run_queue(posting.bot)

    def _read(event: str, message: Any) -> str:
        if event == "delete":
            return "notice deleted"
        if message.picture:
            return message.content + " picture"
        return message.content

    notice, *rest = [_read(event, message) for event, message in posting.channel.events]
    assert notice.startswith("\U0001f3a8 Drawing the graphics")
    assert rest == [
        report[0], "\U0001f4c5 **Calendar** picture", "\U0001f3ce\ufe0f **Lineup** picture",
        "notice deleted", *report[1:], QUESTION,
    ]


async def test_a_refused_review_picture_falls_back_to_text_in_the_same_try(posting):
    """Discord refuses every message carrying a file in channel 700 (no Attach Files). Once the
    queue runs, each picture is posted as its text instead, in the same try: the queue does not
    stop, and the report and question follow."""
    posting.channel.refuse_files = http_error(discord.Forbidden, status=403,
                                              text="Missing Permissions")
    _attach(posting)
    await _review(posting)
    await run_queue(posting.bot)

    assert await stopped_job(posting.db_path) is None
    contents = [m.content for m in _posts(posting.channel)]
    assert PICTURES[0]["text"] in contents and PICTURES[1]["text"] in contents
    assert contents.index(PICTURES[0]["text"]) < contents.index(PICTURES[1]["text"])
    assert contents[-1] == QUESTION


async def test_a_long_section_and_a_refused_picture_s_long_text_are_posted_as_several_and_taken_down_whole(
    posting,
):
    """Alex's review of season 1 has two long sections in its report, the image outputs, fourteen
    of them each with two reasons beneath it, and Pro's calendar of 32 rounds, and has Pro's
    lineup, 60 reserves on one line, as a picture Discord refuses (no Attach Files); each text
    runs past 2,000 characters. Once the queue runs, each stands as several messages: every
    output in the same message as its reasons and the section's heading on its first alone, no
    round's line divided, the reserves divided only between their names. The review's record
    keeps every message. The review is then taken down, and nothing of it is left."""
    from leaguebot.core.services.seasons.season_review_changes import (
        claim_take_down,
        season_review_take_down_change,
    )
    from leaguebot.framework.models.change import ChangeOrigin

    rounds = [f"Round {number}: Circuit de Barcelona-Catalunya — <t:{1790000000 + number}:F> (Normal)"
              for number in range(1, 33)]
    reserves = [f"<@{900000000000000000 + number}> (Reserve Driver {number})"
                for number in range(1, 61)]
    outputs = [f"  ❌ Output {number:02}\n" + "\n".join(
        f"      ↳ Reason {reason} for output {number:02}: " + "x" * 40 for reason in "ab")
        for number in range(14)]
    images = "\n".join(["**Image output**", *outputs])
    calendar = "\n".join(["\U0001f4c5 **Calendar**", *rounds])
    lineup = "\U0001f465 **Lineup**\n**Reserve**: " + ", ".join(reserves)
    assert all(len(text) > 2000 for text in (images, calendar, lineup))
    posting.channel.refuse_files = http_error(discord.Forbidden, status=403,
                                              text="Missing Permissions")
    _attach(posting)
    register(posting.bot, season_review_take_down_change())
    interaction = member_interaction(posting.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    await posting.bot.change_queue.ask(
        POST, {**_payload(), "pictures": [{**PICTURES[1], "text": lineup}],
               "report": [REPORT[0], images, calendar]},
        interaction=interaction, what="posting the placements review",
    )
    await run_queue(posting.bot)

    assert await stopped_job(posting.db_path) is None
    question = _question(posting.channel)
    standing = [m for m in reversed(posting.channel.messages) if m is not question]
    texts = [m.content for m in standing]
    assert all(len(text) <= 2000 for text in texts)
    of_images = [text for text in texts if "Output " in text]
    assert len(of_images) == 2
    assert "\n".join(of_images) == images
    assert all(any(output in text for text in of_images) for output in outputs)
    assert sum("Round " in text for text in texts) == 2
    assert [line for text in texts for line in text.split("\n") if "Round " in line] == rounds
    assert sum("<@" in text for text in texts) == 2
    assert re.findall(r"<@\d+> \(Reserve Driver \d+\)", "\n".join(texts)) == reserves
    [row] = await _prompts(posting.db_path)
    assert sorted(json.loads(row["report_message_ids"])) == sorted(m.id for m in standing)

    claimed = await claim_take_down(posting.db_path, question.id, "confirmed")
    assert claimed is not None
    await posting.bot.change_queue.ask(
        TAKE_DOWN, claimed[0], what="taking the placements review down", origin=ChangeOrigin.BOT,
    )
    await run_queue(posting.bot)

    assert posting.channel.messages == []


async def test_the_question_s_record_writes_the_prompt_row_with_every_report_id(posting):
    """Once Alex's review is posted, `season_review_prompts` holds one row for its question: season
    1, channel 700, Alex as reviewer, `/season placements-review`, the ids of both pictures and
    both report sections as its report, and the evidence the report was computed from."""
    _attach(posting)
    await _review(posting)
    await run_queue(posting.bot)

    question = _question(posting.channel)
    report = [m.id for m in _posts(posting.channel)
              if m is not question and not m.content.startswith("\U0001f3a8")]
    [row] = await _prompts(posting.db_path)
    assert row["message_id"] == question.id
    assert (row["season_id"], row["channel_id"], row["reviewer_id"], row["review"]) == (
        1, REVIEW_CHANNEL, REVIEWER, PLACEMENTS)
    assert sorted(json.loads(row["report_message_ids"])) == sorted(report)
    assert len(report) == 4
    assert json.loads(row["evidence"]) == EVIDENCE


async def test_a_posted_review_writes_one_line_naming_who_ran_it(posting):
    """Alex's `/season placements-review` is asked of the queue and the queue posts it, its
    question standing in channel 700. The log channel then holds one line naming Alex and
    `/season placements-review` as the review posted, so a later lapse or refusal reads against
    it (#482, criterion 6), and no refusal."""
    _attach(posting)
    await _review(posting)
    await run_queue(posting.bot)

    lines = [line.replace("`", "") for line in posting.bot.log_channel.sent]
    posted = [line for line in lines if PLACEMENTS in line and "Review posted" in line]
    assert len(posted) == 1, lines
    assert posted[0].startswith(f"Alex (<@{REVIEWER}>) | {PLACEMENTS}"), posted
    assert not any(line.startswith("⛔") for line in lines), lines


async def test_the_question_s_five_minutes_start_when_it_is_posted(posting):
    """The queue is stopped at 12:00 when Alex runs his review; it clears at 12:03. The question is
    posted at 12:03 and its row records it posted at 12:03 by the queue's clock, and a job after it
    arms the review's expiry timer for its question at 12:08, five minutes from its posting, not
    from the command."""
    from datetime import timedelta

    from tests.support.change_queue import retry_job
    from tests.support.review_league import block_queue

    _attach(posting)
    holder = await block_queue(SimpleNamespace(bot=posting.bot, db_path=posting.db_path))
    await _review(posting)
    posting.clock.advance(minutes=3)
    holder["fail"] = False
    await retry_job(posting.bot)
    await run_queue(posting.bot)

    question = _question(posting.channel)
    armed = [call.args for call in posting.bot.scheduler_service.arm_once.call_args_list
             if call.args and call.args[0] == TIMER]
    assert armed == [(TIMER, question.id, NOW + timedelta(minutes=8))]
    [row] = await _prompts(posting.db_path)
    assert datetime.fromisoformat(row["posted_at"]) == NOW + timedelta(minutes=3)
    [change] = await _changes(posting, POST)
    names = [job["name"] for job in await step_rows(posting.db_path, change["id"])]
    assert names.index("arm_expiry") > names.index("post_question")


async def test_a_question_whose_posting_was_not_marked_arms_its_five_minutes_on_the_queue_s_clock(
        posting):
    """Alex's question 9001 is posted, but the queue holds no mark of when its job was done. The
    queue's clock reads 12:00 on 1 October; the host's is left alone. The review's `arm_expiry`
    job arms the expiry timer for question 9001 at 12:05 on 1 October by the queue's clock, and
    says so in its result."""
    from datetime import timedelta

    from leaguebot.framework.services.queue.change_types import StepContext, StepView
    from leaguebot.core.services.seasons.season_review_changes import season_review_post_change

    change_type = season_review_post_change(
        drawing=posting.drawing, approve_view=lambda payload: APPROVE,
        scheduler=posting.bot.scheduler_service, now=posting.clock,
    )
    ctx = StepContext(
        bot=posting.bot, db_path=posting.db_path, change_id=1, kind=POST, payload=_payload(),
        what="posting the placements review", actor_id=REVIEWER, actor_name="Alex",
        named="Alex", now=posting.clock(), step_name="arm_expiry",
        steps=(StepView("post_question", {}, {"new": 9001}, True),),
    )

    result = await change_type.steps["arm_expiry"].run(ctx)

    posting.bot.scheduler_service.arm_once.assert_called_once_with(
        TIMER, 9001, NOW + timedelta(minutes=5)
    )
    assert result.result == {"armed": (NOW + timedelta(minutes=5)).isoformat()}


async def test_a_review_while_the_queue_is_stopped_is_acknowledged_and_posted_when_it_clears(
        posting):
    """The queue is stopped when Alex runs his review. He is answered at once, and nothing is
    posted in channel 700 while it stands. Once the stop clears the whole review is posted, the
    question last."""
    from tests.support.change_queue import retry_job
    from tests.support.review_league import block_queue

    _attach(posting)
    holder = await block_queue(SimpleNamespace(bot=posting.bot, db_path=posting.db_path))
    interaction = await _review(posting)
    await run_queue(posting.bot)

    assert acknowledgement(interaction)
    assert posting.channel.sent == []

    holder["fail"] = False
    await retry_job(posting.bot)
    await run_queue(posting.bot)

    assert [m.content for m in _posts(posting.channel)][-1] == QUESTION


#: What the reply says puts a picture right, by where its fault lies: the league's template, the
#: bot, or the host that has not installed the converter.
_TEMPLATE_SENTENCE = (
    f"Correct the template or the assets it names, then run `{PLACEMENTS}` again."
)
_BOT_SENTENCE = (
    "The fault is in the bot, and its detail is in the host's log; once it is cleared, "
    f"run `{PLACEMENTS}` again."
)
_HOST_SENTENCE = (
    "Inkscape is not installed on the machine running the bot, and the host must install it; "
    f"once it has, run `{PLACEMENTS}` again."
)
_FONT = "the template's font could not be loaded"
_BOT_WORDS = "the bot hit an internal fault"
_REFUSED_WORDS = "\u274c the lineup: the template has no rows"
_ABSENT_WORDS = "\u274c Inkscape is not installed on this host."
_AM_LINEUP = {"name": "Am lineup", "division_id": 12, "kind": "lineup",
              "text": "\U0001f465 Am lineup, as text"}


@pytest.mark.parametrize(("faults", "pictures", "said", "sentences", "unsaid"), [
    pytest.param(
        {"broken": {"Pro lineup"}}, PICTURES, {"Pro lineup": _BOT_WORDS}, [_BOT_SENTENCE],
        [_FONT, "Correct the template", "Inkscape"],
        id="bot"),
    pytest.param(
        {"refused": {"Pro lineup"}}, PICTURES, {"Pro lineup": _REFUSED_WORDS},
        [_TEMPLATE_SENTENCE], ["The fault is in the bot", "Inkscape"], id="template"),
    pytest.param(
        {"absent": {"Pro lineup"}}, PICTURES, {"Pro lineup": _ABSENT_WORDS}, [_HOST_SENTENCE],
        ["Correct the template", "The fault is in the bot"],
        id="host"),
    pytest.param(
        {"absent": {"Pro calendar"}, "broken": {"Pro lineup"}, "refused": {"Am lineup"}},
        [*PICTURES, _AM_LINEUP],
        {"Pro calendar": _ABSENT_WORDS, "Pro lineup": _BOT_WORDS, "Am lineup": _REFUSED_WORDS},
        [_TEMPLATE_SENTENCE, _BOT_SENTENCE, _HOST_SENTENCE], [_FONT],
        id="all_three"),
])
async def test_a_picture_that_will_not_draw_withholds_the_button_and_is_told_in_the_reviewer_s_reply(
        posting, faults, pictures, said, sentences, unsaid):
    """A picture of Alex's review will not draw: Pro's lineup for a fault in the bot (its
    template's font cannot be loaded), for a fault in its template the league corrects (it has no
    rows), or because Inkscape is not installed on the host; or all three at once, Pro's
    calendar the converter's, Pro's lineup the bot's and Am's lineup the template's. Once the
    queue runs the queue does not stop and the report is posted, but the question is withheld:
    none is posted, no view is made, no row is kept for it and no five minutes are armed. Alex's
    reply names each picture not drawn with its fault, a fault in the bot by its kind alone and
    the others in their own words, and says the season is not offered for approval; the log
    channel's "Picture not drawn" line names the same. The reply then says what puts it right,
    one sentence for each source present, in the order template, bot, host: to correct the
    template, that the fault is in the bot and its detail in the host's log, or that the host
    must install Inkscape, each with running `/season placements-review` again."""
    for kind, names in faults.items():
        setattr(posting.drawing, kind, names)
    _attach(posting)
    interaction = member_interaction(posting.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    await posting.bot.change_queue.ask(POST, {**_payload(), "pictures": pictures},
                                       interaction=interaction,
                                       what="posting the placements review")
    await run_queue(posting.bot)

    assert await stopped_job(posting.db_path) is None
    [change] = await _changes(posting, POST)
    assert change["state"] == "DONE"
    assert QUESTION not in [m.content for m in _posts(posting.channel)]
    assert REPORT[0] in [m.content for m in _posts(posting.channel)]
    assert posting.views == []
    reply = updated_reply(interaction)
    assert "season is **not** offered for approval" in reply
    for name, words in said.items():
        assert f"- **{name}**: {words}" in reply
        assert f"Picture not drawn\n  picture: {name}\n  fault: {words}" in _log(posting)
    assert [sentence in reply for sentence in sentences] == [True] * len(sentences)
    assert [reply.index(sentence) for sentence in sentences] == sorted(
        reply.index(sentence) for sentence in sentences)
    for words in unsaid:
        assert words not in reply
        assert words not in _log(posting)
    async with get_connection(posting.db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM season_review_prompts")
        assert (await cursor.fetchone())[0] == 0


@pytest.mark.parametrize(("view", "review", "pictures", "question", "said"), [
    pytest.param("approve", PLACEMENTS, PICTURES, QUESTION, "\u2705 Placements review posted.",
                 id="approve"),
    pytest.param("mid_season", PLACEMENTS, PICTURES, QUESTION,
                 "\u2705 Placements review posted.", id="mid_season"),
    pytest.param("configuration", "/season config-review", [], QUESTION,
                 "\u2705 Configuration review posted.", id="configuration"),
    pytest.param("configuration", "/season config-review", [], None,
                 "\u2705 Configuration review posted.", id="configuration_with_report_faults"),
])
async def test_a_review_posted_with_nothing_at_fault_says_so_in_the_reviewer_s_reply(
        posting, view, review, pictures, question, said):
    """Alex's review of season 1 is posted with no picture that will not draw and no image
    notices: a placements review before approval or mid-season, carrying Pro's calendar and
    lineup, or a configuration review, which draws nothing, offered for confirmation or, its
    report holding a fault, posted with no question. Once the queue runs, Alex's reply, which
    said the review was under way, is updated to exactly "✅ Placements review posted." or
    "✅ Configuration review posted.", never left as it was (#588)."""
    _attach(posting)
    interaction = member_interaction(posting.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    await posting.bot.change_queue.ask(
        POST,
        {**_payload(), "view": view, "review": review, "pictures": pictures,
         "question": question},
        interaction=interaction, what="posting the review",
    )
    await run_queue(posting.bot)

    assert await stopped_job(posting.db_path) is None
    assert updated_reply(interaction) == said


@pytest.mark.parametrize(("refused", "job", "said"), [
    pytest.param(
        {QUESTION}, "post_question",
        "⚠️ The review's question was not posted, so it cannot be answered: run "
        "`/season placements-review` again.",
        id="question"),
    pytest.param(
        {REPORT[1]}, "post_report",
        "✅ Placements review posted.\n⚠️ A section of the review was not posted.",
        id="report_section"),
    pytest.param(
        {"\U0001f3ce️ **Lineup**", PICTURES[1]["text"]}, "draw_and_post",
        "✅ Placements review posted.\n⚠️ **Pro lineup** was not drawn and posted.",
        id="picture"),
])
async def test_a_review_whose_posting_job_was_discarded_names_what_was_not_done(
        posting, refused, job, said):
    """Discord fails every post of one part of Alex's placements review in channel 700: its
    question, the second section of its report, or Pro's lineup (as a picture and as text
    alike). The queue stops at that job and a league admin discards it, and the rest of the
    review runs on. Alex's reply, which said the review was under way, is updated to name what
    was not done: a discarded question says it was not posted and cannot be answered, and to run
    `/season placements-review` again, with no "✅ Placements review posted."; a discarded report
    section or picture follows "✅ Placements review posted." with a line saying that section, or
    that picture by name, was not posted. The line saying the review was stopped stands above
    it."""
    _attach(posting)
    send = posting.channel.send.side_effect

    async def _refusing(content: str = "", **kwargs: Any) -> Any:
        if content in refused:
            raise http_error(status=500, text="Discord failed")
        return await send(content, **kwargs)

    posting.channel.send = AsyncMock(side_effect=_refusing)
    interaction = await _review(posting)
    await run_queue(posting.bot)

    stopped = await stopped_job(posting.db_path)
    assert stopped is not None and stopped["name"] == job
    await discard_job(posting.bot)

    assert await stopped_job(posting.db_path) is None
    [change] = await _changes(posting, POST)
    assert change["state"] == "DONE"
    # The reply said the review was stopped, then was updated to its outcome beneath.
    stopped_line, outcome = updated_reply(interaction).split("\n", 1)
    assert stopped_line.startswith("\u274c Posting the placements review is stopped")
    assert outcome == said


@pytest.mark.parametrize(("view", "withheld"), [
    ("mid_season", "the placements are **not** offered for confirmation"),
    ("configuration", "the configuration is **not** offered for confirmation"),
])
async def test_a_drawing_fault_words_what_is_withheld_by_the_review_s_family(
        posting, view, withheld):
    """Pro's lineup will not draw in a mid-season or a configuration review. Alex's reply says
    the placements (or the configuration) are not offered for confirmation, as the review's
    other faults say, and not that the season is not offered for approval."""
    posting.drawing.broken = {"Pro lineup"}
    _attach(posting)
    interaction = member_interaction(posting.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    await posting.bot.change_queue.ask(
        POST, {**_payload(), "view": view}, interaction=interaction,
        what="posting the review",
    )
    await run_queue(posting.bot)

    assert withheld in updated_reply(interaction)
    assert "season is **not** offered for approval" not in updated_reply(interaction)


async def test_a_drawing_fault_is_told_in_the_log_channel_once_the_reply_cannot_be_updated(
        posting):
    """Pro's lineup will not draw, and Alex's reply can no longer be updated (its token has run
    out). Once the queue runs, the log channel names "Pro lineup" as not drawn."""
    posting.drawing.broken = {"Pro lineup"}
    _attach(posting)
    interaction = await _review(posting)
    expired = http_error(discord.NotFound, status=404, text="Unknown Webhook")
    interaction.edit_original_response = AsyncMock(side_effect=expired)
    interaction.followup.send = AsyncMock(side_effect=expired)
    await run_queue(posting.bot)

    assert "Pro lineup" in _log(posting)


async def test_the_review_s_drawing_runs_through_the_callable_the_builder_hands_off_the_event_loop(
        posting):
    """Once Alex's review runs, each of its pictures is drawn by the callable the builder handed
    the change's factory, given the picture as the review asked it, and on a thread other than
    the one the event loop runs on."""
    import threading

    _attach(posting)
    await _review(posting)
    await run_queue(posting.bot)

    assert posting.drawing.asked == ["Pro calendar", "Pro lineup"]
    assert posting.drawing.threads
    assert all(thread is not threading.current_thread() for thread in posting.drawing.threads)


def _with_image_s_drawing(bot: Any) -> None:
    """Attach to *bot* the image module's drawing, built over the bot's services as the builder
    builds it, so that a review's lineup drawn through it reaches image's own code."""
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    bot.image_drawing = ImageDrawing(
        bot.module_service, bot.image_config_service, bot.image_validity_service,
        renderer=bot.image_render_service, post_log=bot.output_router.post_log,
        db_path=bot.db_path,
    )


@pytest.mark.parametrize("uncommitted", [False, True], ids=["placements", "mid_season"])
async def test_the_builder_s_drawing_of_a_review_lineup_obtains_missing_portraits(
        posting, monkeypatch, uncommitted):
    """The real change types are registered, as the builder registers them, and the drawing it
    hands `season.review.post` is kept, and the bot carries the image module's drawing as the
    builder attaches it. Asked, off the event loop, to draw Pro's lineup for Alex's review, it
    has the image module draw the lineup obtaining each seated driver's
    missing portrait (#407), so the review is not judged on a placeholder the league will not
    see [IMG-PLR-010]. A mid-season review's
    lineup, asked with `include_uncommitted`, is drawn with its uncommitted drivers in it, as
    confirming will post it (#374); a placements review's, without."""
    import asyncio

    from leaguebot.core.services.seasons import season_review_changes
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    handed: dict[str, Any] = {}
    built = season_review_changes.season_review_post_change

    def _capture(**kwargs: Any) -> Any:
        handed.update(kwargs)
        return built(**kwargs)

    monkeypatch.setattr(season_review_changes, "season_review_post_change", _capture)
    drawn = posting.drawing.folder / "lineup-11.png"
    drawn.write_bytes(b"\x89PNG\r\n\x1a\n")
    render = AsyncMock(return_value=({}, SimpleNamespace(problem=None, png_paths=[drawn],
                                                         notices=[])))
    monkeypatch.setattr(ImageDrawing, "_render_lineup", render)
    monkeypatch.setattr(ImageDrawing, "lineup_wanted", AsyncMock(return_value=True))
    _with_image_s_drawing(posting.bot)
    attach_queue(posting.bot, posting.db_path, now=posting.clock)

    picture = dict(PICTURES[1])
    if uncommitted:
        picture["include_uncommitted"] = True

    await asyncio.to_thread(handed["drawing"], picture)

    assert render.await_count == 1
    assert render.await_args.kwargs["obtain_missing_portraits"] is True
    assert bool(render.await_args.kwargs.get("include_uncommitted")) is uncommitted


def _lineup_will_not_post() -> Any:
    """The image module's decision not to post Pro's lineup: its template has no rows."""
    from leaguebot.image.models.image_module import PROBLEM_MISSING_MANDATORY_FIELD, Problem
    from leaguebot.image.services.render.image_render_service import REJECT_COMMAND, PostingDecision

    return PostingDecision(action=REJECT_COMMAND, problem=Problem(
        kind=PROBLEM_MISSING_MANDATORY_FIELD, detail="the template has no rows"))


@pytest.mark.parametrize(("failing", "fault"), [
    ("render_raises", "the template's font could not be loaded"),
    pytest.param("will_not_post", "\u274c the lineup: the template has no rows"),
    ("switched_off", "the lineup could not be drawn"),
    ("no_server", "the lineup could not be drawn"),
])
async def test_the_builder_s_drawing_of_a_review_lineup_that_will_not_draw_keeps_today_s_words(
        posting, monkeypatch, failing, fault):
    """The real change types are registered, as the builder registers them, and the bot carries
    the image module's drawing as the builder attaches it. Asked to draw Pro's lineup for Alex's
    review, the image module cannot: its renderer fails because the template's font cannot be
    loaded, or it will not post the lineup because the template has no rows, or the lineup is
    switched off, or the league's server is not found. The drawing raises. The renderer's fault,
    a fault in the bot, is raised as it was met, the `RuntimeError` with its own message and no
    "\u274c", for the review's posting to word by its kind. The others read as they do today: the
    image module's reason after "\u274c the lineup:", marked as the league's to correct, or "the
    lineup could not be drawn" (core specification [COR-REV-030, COR-REV-033])."""
    import asyncio

    from leaguebot.core.services.seasons import season_review_changes
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    handed: dict[str, Any] = {}
    built = season_review_changes.season_review_post_change

    def _capture(**kwargs: Any) -> Any:
        handed.update(kwargs)
        return built(**kwargs)

    monkeypatch.setattr(season_review_changes, "season_review_post_change", _capture)
    render = AsyncMock(return_value=({}, SimpleNamespace(
        problem=_lineup_will_not_post().problem, png_paths=[], notices=[])))
    if failing == "render_raises":
        render = AsyncMock(side_effect=RuntimeError("the template's font could not be loaded"))
    monkeypatch.setattr(ImageDrawing, "_render_lineup", render)
    monkeypatch.setattr(ImageDrawing, "lineup_wanted",
                        AsyncMock(return_value=failing != "switched_off"))
    if failing == "no_server":
        posting.bot.get_guild = MagicMock(return_value=None)
    _with_image_s_drawing(posting.bot)
    attach_queue(posting.bot, posting.db_path, now=posting.clock)

    with pytest.raises(Exception) as raised:
        await asyncio.to_thread(handed["drawing"], dict(PICTURES[1]))

    assert str(raised.value) == fault
    if failing == "render_raises":
        assert type(raised.value) is RuntimeError
    if failing == "will_not_post":
        from leaguebot.core.models.fault_source import FaultSource

        assert raised.value.source is FaultSource.LEAGUE


#: The kinds of fault a stop names in the tests below.
_REFUSED = "Discord refused or failed a request from the bot"
_NOT_RECORDED = "the bot could not read or write its database"
_UNREACHED = "Discord could not be reached or did not answer"
#: What the stop notice gives in its brackets, by how a review's picture was stopped.
_FAILED = {
    "refused": f"({_REFUSED}; Discord did not take the picture, and the text sent in its place "
               "was refused too)",
    "dropped": f"({_UNREACHED}; it was posting the picture, and a further try draws it again)",
    "not recorded": f"({_NOT_RECORDED})",
}
_SAYS_WHAT_BECAME = pytest.mark.xfail(
    strict=True, reason="#1178: a stop says nothing of the review's picture or its text")


def _stop_notice(env: Any) -> str:
    """The one stop notice in the log channel."""
    [notice] = [line for line in env.bot.log_channel.sent
                if line.startswith("❌ The queue is stopped at job #")]
    return notice


async def _stop_the_review(env: Any, stopped: str, stopping: bool = True) -> None:
    """While *stopping*, review channel 700 refuses the first picture and every message after it
    (*stopped* "refused"), or the connection drops at each ("dropped"), or each picture lands and
    the bot cannot save the job that posted it ("not recorded"); otherwise the fault is lifted."""
    if stopped == "not recorded":
        await refuse_the_job(env.db_path, POST, "draw_and_post", stopping)
        return
    env.refusing = stopping
    if not stopping:
        return
    fault = (aiohttp.ServerDisconnectedError() if stopped == "dropped"
             else http_error(discord.Forbidden, status=403, text="Missing Permissions"))
    send = env.channel.send.side_effect
    from_here = False

    async def _refuse_from_the_first_picture(content: str = "", **kwargs: Any) -> Any:
        nonlocal from_here
        if env.refusing and (from_here or kwargs.get("file")):
            from_here = True
            raise fault
        return await send(content, **kwargs)

    env.channel.send.side_effect = _refuse_from_the_first_picture


@pytest.mark.parametrize("outcome", [
    "posted",
    pytest.param("refused", marks=_SAYS_WHAT_BECAME, id="refused-then-retried"),
    pytest.param("dropped", marks=_SAYS_WHAT_BECAME, id="connection-dropped-then-retried"),
    pytest.param("not recorded", id="not-recorded-then-retried"),
    "lineup-not-drawn",
])
async def test_a_review_s_lineup_and_calendar_notices_reach_the_log_once_in_its_posting_job(
        posting, monkeypatch, tmp_path, outcome):
    """The real change types are registered, as the builder registers them, and the drawing the
    bot carries draws Alex's review's two pictures of Pro as PNGs: Pro's calendar of season 1 with
    one notice (round 12 not fitting) and Pro's lineup with two (Zara's flag and portrait falling
    back), each grouped by kind as the drawing hands them back. Once the queue runs, both pictures
    are posted and the queue does not stop; the log channel holds each picture's notices once, in
    a line opening with Alex and `/season placements-review` and naming what was drawn (the calendar or the lineup, and Pro) and carrying them grouped as
    they came, never bulleted again, which the job that drew and posted it carries among its own
    lines ([IMG-PST-021]; the owner's decision on #288: code inside a job never calls `post_log`).

    Where the post is stopped, review channel 700 refuses the first picture and every message
    after it, the text standing in for the picture too, or the connection drops at that picture,
    or it is posted and cannot be recorded, so the queue stops at that picture's post. The stop
    notice says what became of the picture and its text, that a further try draws it again where
    the connection dropped, and nothing of a picture that went out. The fault is lifted and a
    Retry draws the picture again and carries the review on to its end. Each notice is still held
    once, never lost with the stopped post.

    Where the lineup is not drawn, the image module draws it with its notice and then will not
    draw it (its template has no rows): the lineup's text goes out in its place and the queue does
    not stop. Its notice is still held once, naming the lineup and Pro, beside the job's "Picture
    not drawn" line for the lineup, never lost with the picture.

    In every case Alex's reply ends in one "Image notices" section listing each picture's grouped
    notices under the picture's name, "Pro calendar" and "Pro lineup", linked to the log channel's message
    holding it [IMG-PST-025]. Where both pictures were posted,
    the reply opens "✅ Placements review posted." and the section follows after a blank line;
    where the lineup was not drawn,
    the fault block comes first and the section after it."""
    from leaguebot.core.services.modules.image_drawing import LineupPicture
    from tests.support.calendar_drawing import CalendarDrawingStub, draw_calendars_with
    from tests.support.change_queue import queued_log_lines
    from tests.support.drawn_notices import (
        GROUPED_NOTICE, NOTICE, ZARA_FALLBACKS, logged_block, told_section,
    )

    drawn = {}
    for kind in ("calendar", "lineup"):
        folder = tmp_path / f"f1bot_render_{kind}"
        folder.mkdir()
        drawn[kind] = folder / f"{kind}.png"
        drawn[kind].write_bytes(b"\x89PNG\r\n\x1a\n")
    calendar_notice, lineup_notice = NOTICE, "a fallback flag stood in for Zara's"
    grouped = {"Pro calendar": GROUPED_NOTICE, "Pro lineup": ZARA_FALLBACKS}
    draw_calendars_with(posting.bot, monkeypatch,
                        CalendarDrawingStub(picture=drawn["calendar"], notices=GROUPED_NOTICE))
    stopped, not_drawn = outcome in _FAILED, outcome == "lineup-not-drawn"
    lineup = (LineupPicture(path=None, problem="the template has no rows", notices=ZARA_FALLBACKS)
              if not_drawn else
              LineupPicture(path=drawn["lineup"], problem=None, notices=ZARA_FALLBACKS))
    monkeypatch.setattr(posting.bot.image_drawing, "draw_review_lineup",
                        AsyncMock(return_value=lineup))
    posting.bot.season_service.get_division = AsyncMock(
        return_value=SimpleNamespace(id=11, name="Pro", tier=1))
    posting.bot.season_service.get_division_rounds = AsyncMock(return_value=[])
    attach_queue(posting.bot, posting.db_path, now=posting.clock)
    interaction = member_interaction(posting.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    pictures = [{**PICTURES[0], "season_number": 1}, PICTURES[1]]
    await posting.bot.change_queue.ask(
        POST, {**_payload(), "pictures": pictures, "question": None},
        interaction=interaction, what="posting the placements review",
    )
    if stopped:
        await _stop_the_review(posting, outcome)

    await run_queue(posting.bot)
    if stopped:
        assert (await stopped_job(posting.db_path))["name"] == "draw_and_post"
        assert f" failed {_FAILED[outcome]}. The bot tries again" in _stop_notice(posting)
        await _stop_the_review(posting, outcome, False)
        for png in drawn.values():  # drawn afresh on the retry, as a render writes a new file
            png.parent.mkdir(exist_ok=True)
            png.write_bytes(b"\x89PNG\r\n\x1a\n")
        await retry_job(posting.bot)
        await run_queue(posting.bot)

    assert await stopped_job(posting.db_path) is None
    if not stopped:
        assert len([m for m in _posts(posting.channel) if m.picture]) == (1 if not_drawn else 2)
    logged = [*posting.bot.log_channel.sent, *await queued_log_lines(posting.db_path)]
    for notice, name in ((calendar_notice, "Pro calendar"), (lineup_notice, "Pro lineup")):
        named = [line for line in logged if notice in line]
        assert len(named) == 1, logged
        opening = named[0].split(" | Image render notices", 1)[0].replace("`", "")
        assert opening.startswith(f"Alex (<@{REVIEWER}>) | {PLACEMENTS}"), named[0]
        assert f"| {logged_block(name, grouped[name])}" in named[0], named[0]
    if not_drawn:
        not_drawn_lines = [line for line in logged if "Picture not drawn" in line]
        assert len(not_drawn_lines) == 1, logged
        assert "lineup" in not_drawn_lines[0].lower(), not_drawn_lines[0]
        assert "the template has no rows" in not_drawn_lines[0], not_drawn_lines[0]
    told = updated_reply(interaction)
    assert told.count("⚠️ **Image notices**") == 1, told
    for notice, name in ((calendar_notice, "Pro calendar"), (lineup_notice, "Pro lineup")):
        [held] = [n for n, line in enumerate(posting.bot.log_channel.sent, 1) if notice in line]
        section = told_section(name, f"https://discord.test/{held}", grouped[name])
        assert section.removeprefix("⚠️ **Image notices**\n") in told, told
    if not_drawn:
        assert told.index("⛔ **A graphic could not be drawn for this review.**") < told.index(
            "\n\n⚠️ **Image notices**\n"), told
    else:
        assert "✅ Placements review posted.\n\n⚠️ **Image notices**\n" in told, told


@pytest.mark.parametrize("stopped", ["refused", "not recorded"])
@pytest.mark.xfail(strict=True, reason="#1178: a discarded picture's notices are never told")
async def test_a_discarded_review_picture_s_notices_are_told(posting, stopped):
    """Alex's review draws Pro's calendar with one notice, round 12 not fitting. Channel 700
    refuses it and then its text, and the queue stops; or the picture is posted and cannot be
    recorded, and a Retry cannot delete that copy, so it stops there again. A league admin
    discards the job. The rest of the review is posted, and the notice is in the log channel once
    and in Alex's reply, under "Pro calendar" and linked to that message."""
    from leaguebot.core.services.seasons.season_review_changes import DrawnPicture
    from tests.support.drawn_notices import GROUPED_NOTICE, NOTICE, logged_block, told_section

    draw = posting.drawing
    posting.drawing = lambda picture: DrawnPicture(
        draw(picture), GROUPED_NOTICE if picture["kind"] == "calendar" else ())
    _attach(posting)
    interaction = await _review(posting)
    await _stop_the_review(posting, stopped)

    await run_queue(posting.bot)
    assert (await stopped_job(posting.db_path))["name"] == "draw_and_post"
    await _stop_the_review(posting, stopped, False)
    if stopped == "not recorded":
        _posts(posting.channel)[-1].delete = AsyncMock(
            side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions"))
        await retry_job(posting.bot)
        assert (await stopped_job(posting.db_path))["name"] == "draw_and_post"
    await discard_job(posting.bot)
    await run_queue(posting.bot)

    assert await stopped_job(posting.db_path) is None
    assert _question(posting.channel)
    logged = posting.bot.log_channel.sent
    [held] = [n for n, line in enumerate(logged, 1) if NOTICE in line]
    assert logged_block("Pro calendar") in logged[held - 1], logged[held - 1]
    told = updated_reply(interaction)
    assert told_section("Pro calendar", f"https://discord.test/{held}") in told, told


@pytest.mark.parametrize(("fault", "stopped", "why"), [
    pytest.param("league", "refused", "the template has no rows; correct the lineup template",
                 id="the league's fault"),
    pytest.param("league", "dropped", "the template has no rows; correct the lineup template",
                 id="the league's fault, the connection dropped on the text"),
    pytest.param("bot", "refused", "the bot hit an internal fault; the fault is in the bot, and its detail "
                 "is in the host's log", id="the bot's fault"),
])
@pytest.mark.xfail(
    strict=True, reason="#1178: a stop does not say why the review's picture could not be drawn")
async def test_a_review_picture_neither_drawn_nor_posted_as_text_stops_saying_why(
        posting, fault, stopped, why):
    """Alex's review cannot draw Pro's lineup, for a fault in its template or in the bot, and
    channel 700 refuses the text sent in its place, or the connection drops as it is sent: the
    queue stops. The stop notice says why there is no picture, with what puts it right by where
    the fault lies, and that the text was refused too, or that Discord did not confirm it; it
    shows no raw error and does not name the command. Once the channel accepts and Retry is pressed, the text is posted and the log channel says once that the picture was not
    drawn."""
    from leaguebot.core.services.seasons.season_review_changes import PictureNotDrawn

    draw = posting.drawing

    def _no_lineup(picture: Any) -> Any:
        if picture["kind"] == "lineup":
            raise (PictureNotDrawn("the template has no rows") if fault == "league"
                   else RuntimeError("KeyError: 7"))
        return draw(picture)

    posting.drawing = _no_lineup
    _attach(posting)
    await _review(posting)
    send = posting.channel.send.side_effect

    async def _refuse_the_text(content: str = "", **kwargs: Any) -> Any:
        if content == PICTURES[1]["text"]:
            raise (aiohttp.ServerDisconnectedError() if stopped == "dropped"
                   else http_error(discord.Forbidden, status=403, text="Missing Permissions"))
        return await send(content, **kwargs)

    posting.channel.send.side_effect = _refuse_the_text

    await run_queue(posting.bot)

    assert (await stopped_job(posting.db_path))["name"] == "draw_and_post"
    notice = _stop_notice(posting)
    kind, became = {
        "refused": (_REFUSED, "the text sent in its place was refused too"),
        "dropped": (_UNREACHED, "Discord did not confirm the text sent in its place"),
    }[stopped]
    assert (f" failed ({kind}; the picture could not be drawn ({why}), and {became}). "
            "The bot tries again") in notice
    assert "KeyError" not in notice

    posting.channel.send.side_effect = send
    await retry_job(posting.bot)
    await run_queue(posting.bot)

    assert await stopped_job(posting.db_path) is None
    assert any(content == PICTURES[1]["text"] for content, _ in posting.channel.sent)
    assert sum("Picture not drawn" in line for line in posting.bot.log_channel.sent) == 1


async def test_a_review_picture_s_repeated_notice_is_counted_once_in_the_log_and_the_reply(
        posting, monkeypatch, tmp_path):
    """The real change types are registered, as the builder registers them, and the bot carries
    the image module's drawing as the builder attaches it. Alex's review asks for Pro's lineup
    alone, and the image module draws it as a PNG with twenty-five identical font substitutions,
    one for each name drawn. Once the queue runs, the log channel holds one line naming Pro's
    lineup in which the twenty-five are one notice, counted (×25) and naming the font, under the
    heading "Font substituted"; and Alex's reply lists them under "Pro lineup" the same way, once,
    never twenty-five times ([IMG-PST-020]; issue #635)."""
    from leaguebot.image.models.image_module import RenderNotice
    from leaguebot.image.services.render.image_drawing import ImageDrawing
    from tests.support.change_queue import queued_log_lines

    folder = tmp_path / "f1bot_render_lineup"
    folder.mkdir()
    png = folder / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    font = [
        RenderNotice(image_type="lineup_template", notice_kind="FONT_SUBSTITUTED",
                     detail="Formula1 Display was unavailable, so a substitute was drawn",
                     field_id=f"team_{n}_driver_name")
        for n in range(25)
    ]
    monkeypatch.setattr(ImageDrawing, "_render_lineup", AsyncMock(return_value=(
        {}, SimpleNamespace(problem=None, png_paths=[png], notices=font))))
    monkeypatch.setattr(ImageDrawing, "lineup_wanted", AsyncMock(return_value=True))
    _with_image_s_drawing(posting.bot)
    attach_queue(posting.bot, posting.db_path, now=posting.clock)
    interaction = member_interaction(posting.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    await posting.bot.change_queue.ask(
        POST, {**_payload(), "pictures": [PICTURES[1]], "question": None},
        interaction=interaction, what="posting the placements review",
    )

    await run_queue(posting.bot)

    assert await stopped_job(posting.db_path) is None
    logged = [*posting.bot.log_channel.sent, *await queued_log_lines(posting.db_path)]
    [line] = [each for each in logged if "Formula1 Display" in each]
    assert "| Image render notices — Pro lineup:\n" in line, line
    assert line.count("Formula1 Display") == 1 and "(×25)" in line, line
    assert "Font substituted" in line and "lineup_template" not in line, line
    told = updated_reply(interaction)
    assert told.count("Formula1 Display") == 1 and "(×25)" in told, told
    assert "**Pro lineup** ([see them in the log](" in told, told


async def test_a_drawn_picture_s_render_directory_is_gone_once_its_job_completes(
        posting, tmp_path):
    """Alex's review carries two pictures, each drawn by the image module into a directory of its
    own (as `tempfile.mkdtemp(prefix="f1bot_render_")` makes it), the builder handing
    `discard_render` to the change. Once the queue runs, both pictures are posted and neither
    render directory is left behind."""
    import tempfile
    from pathlib import Path

    from leaguebot.core.services.seasons.season_review_changes import season_review_post_change
    from leaguebot.image.services.render.image_render_service import discard_render

    made: list[Path] = []

    def drawing(picture: Any) -> Path:
        folder = Path(tempfile.mkdtemp(prefix="f1bot_render_", dir=tmp_path))
        drawn = folder / f"{picture['kind']}.png"
        drawn.write_bytes(b"\x89PNG\r\n\x1a\n")
        made.append(drawn)
        return drawn

    attach_queue(posting.bot, posting.db_path, now=posting.clock, types=(
        season_review_post_change(drawing=drawing, approve_view=lambda payload: APPROVE,
                                  scheduler=posting.bot.scheduler_service,
                                  discard=discard_render, now=posting.clock),
    ))
    await _review(posting)
    await run_queue(posting.bot)

    assert len(made) == 2 and len([m for m in _posts(posting.channel) if m.picture]) == 2
    assert [path.parent.exists() for path in made] == [False, False]


async def test_the_builder_hands_the_review_the_image_module_s_discard_of_a_render(
        posting, monkeypatch):
    """The real change types are registered, as the builder registers them. The factory of
    `season.review.post` is handed the image module's `discard_render`, so that a picture's render
    directory goes with it."""
    from leaguebot.core.services.seasons import season_review_changes
    from leaguebot.image.services.render.image_render_service import discard_render

    handed: dict[str, Any] = {}
    built = season_review_changes.season_review_post_change

    def _capture(**kwargs: Any) -> Any:
        handed.update(kwargs)
        return built(**kwargs)

    monkeypatch.setattr(season_review_changes, "season_review_post_change", _capture)
    attach_queue(posting.bot, posting.db_path, now=posting.clock)

    assert handed["discard"] is discard_render


# ---------------------------------------------------------------------------
# The restart (C98)
# ---------------------------------------------------------------------------

CONFIG = "/season config-review"


async def test_a_restart_asks_the_take_down_of_each_review_standing_before_the_queue_starts(
        standing):
    """Two reviews stand in channel 700 when the bot starts: Alex's placements review (report R1
    and R2, question Q) and his configuration review (question C). The restart's step deletes and
    posts nothing itself, and asks two take-downs of the queue. Once the queue runs, every message
    of both is deleted, each review's notice says it expired while the bot was restarting and pings
    Alex, and both prompts' rows are gone."""
    from leaguebot.__main__ import _approve_view_for
    from leaguebot.core.services.seasons.season_review_changes import recover_expired_review_prompts

    channel = standing.channel
    config_question = post_in(channel, BOT_USER)
    async with get_connection(standing.db_path) as db:
        await store_review_prompt(db, season_id=1, channel_id=REVIEW_CHANNEL,
                                  message_id=config_question.id, reviewer_id=REVIEWER,
                                  review=CONFIG)
        await db.commit()

    await recover_expired_review_prompts(standing.bot,
                                          approve_view=_approve_view_for(standing.bot),
                                          queue=standing.bot.change_queue)

    assert channel.deleted == [] and channel.sent == []
    assert len(await _changes(standing, TAKE_DOWN)) == 2

    await run_queue(standing.bot)

    # Every message of both reviews is gone; the two notices just posted are what the channel holds.
    assert {channel.q, channel.r1, channel.r2, config_question}.isdisjoint(channel.messages)
    notices = [content for content, _ in channel.sent]
    assert len(notices) == len(channel.messages) == 2
    assert all("restarting" in notice and f"<@{REVIEWER}>" in notice for notice in notices)
    assert any(PLACEMENTS in notice for notice in notices)
    assert any(CONFIG in notice for notice in notices)
    assert await _prompts(standing.db_path) == []


async def test_a_review_whose_take_down_is_in_hand_is_not_asked_again_at_a_second_start(standing):
    """Discord refuses to delete Alex's report message R1. The bot starts and asks the review's
    take-down, which stops at R1's delete. The bot starts again with it still stopped: the
    restart's step asks no second take-down, and the review's row still stands."""
    from leaguebot.__main__ import _approve_view_for
    from leaguebot.core.services.seasons.season_review_changes import recover_expired_review_prompts

    standing.channel.r1.fails = http_error(discord.Forbidden, status=403,
                                           text="Missing Permissions")

    await recover_expired_review_prompts(standing.bot,
                                          approve_view=_approve_view_for(standing.bot),
                                          queue=standing.bot.change_queue)
    await run_queue(standing.bot)
    assert (await stopped_job(standing.db_path))["name"] == "delete_messages"

    await recover_expired_review_prompts(standing.bot,
                                          approve_view=_approve_view_for(standing.bot),
                                          queue=standing.bot.change_queue)

    assert len(await _changes(standing, TAKE_DOWN)) == 1
    assert len(await _prompts(standing.db_path)) == 1


# ---------------------------------------------------------------------------
# The question's button (C93–C97): what a press reads, and what it asks of the queue
# ---------------------------------------------------------------------------

#: The area of the season the tests change, as the review's evidence names it.
PRO_ROUNDS = "Division Pro's rounds"


def _approve_view(env: Any, monkeypatch: Any) -> tuple[Any, Any]:
    """An Approve view for Alex's review, the view the builder's factory makes for the question,
    whose approval (`season_review_workflows.approve_season`) is stood in, recorded and goes
    through. Returns the view and the stand-in."""
    from leaguebot.__main__ import _approve_view_for
    from leaguebot.core.services.seasons import season_review_workflows

    approval = AsyncMock(return_value=True)
    monkeypatch.setattr(season_review_workflows, "approve_season", approval)
    return _approve_view_for(env.bot)({"view": "approve", "reviewer_id": REVIEWER}), approval


def _press_on(env: Any, question: Any) -> Any:
    """Alex's press of the button on *question*, in channel 700."""
    interaction = member_interaction(env.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    interaction.message = question
    return interaction


async def _press_approve(view: Any, interaction: Any) -> None:
    await type(view).approve(view, interaction, MagicMock())


async def _posted_a_moment_ago(env: Any, question_id: int) -> None:
    """The question's row says it was posted just now by the queue's clock, so its five minutes
    are still running."""
    async with get_connection(env.db_path) as db:
        await db.execute(
            "UPDATE season_review_prompts SET posted_at = ? WHERE message_id = ?",
            (env.clock.now.isoformat(), question_id),
        )
        await db.commit()


async def _evidence_of(env: Any, question_id: int, value: str) -> None:
    """The question's row records the evidence its report was computed from: Pro's rounds as
    *value*."""
    async with get_connection(env.db_path) as db:
        await db.execute(
            "UPDATE season_review_prompts SET evidence = ? WHERE message_id = ?",
            (json.dumps({PRO_ROUNDS: value}), question_id),
        )
        await db.commit()


def _season_now(monkeypatch: Any, value: str) -> None:
    """The season as it stands now: Pro's rounds as *value*."""
    from leaguebot.core.services.seasons import season_fingerprint_service as sfs

    async def _now(*_args: Any, **_kwargs: Any) -> Any:
        return sfs.SeasonFingerprint({PRO_ROUNDS: value})

    monkeypatch.setattr(sfs, "take_fingerprint", _now)


async def _take_downs(env: Any) -> list[dict[str, Any]]:
    return [json.loads(row["payload"]) for row in await _changes(env, TAKE_DOWN)]


def _refusals(env: Any) -> list[str]:
    return [line for line in env.bot.log_channel.sent if line.startswith("⛔")]


def _expiry_callback(env: Any) -> Any:
    """The callback the builder registered for the review's expiry timer."""
    [callback] = [call.args[1] for call in env.bot.scheduler_service.register_timer.call_args_list
                  if call.args and call.args[0] == TIMER]
    return callback


async def test_the_private_faults_stay_a_reply(standing):
    """Alex's placements review finds that Pro has no lineup channel. The fault is told to Alex
    alone, as a private follow-up of his command: nothing is posted in channel 700, nothing is
    kept as part of the review, and nothing is asked of the queue for it."""
    from leaguebot.core.cogs.season_cog import SeasonCog, _ReviewPoster

    interaction = member_interaction(standing.bot, user=_alex())
    poster = _ReviewPoster(interaction)

    await SeasonCog._send_channel_faults(
        poster, ["Pro has no lineup channel: set one with `/division lineup-channel`"]
    )

    calls = interaction.followup.send.await_args_list
    assert calls and all(call.kwargs.get("ephemeral") is True for call in calls)
    assert "Pro has no lineup channel" in calls[0].args[0]
    assert standing.channel.sent == []
    assert await change_rows(standing.db_path) == []


async def test_a_confirmation_asks_the_take_down_before_the_approval_and_the_review_is_gone_before_its_first_job(
        tmp_path, monkeypatch):
    """Season 3 is in placements, ready to approve, and the league admin's placements review of it
    stands in channel 610 (report R1 and R2, question Q), posted a moment ago, its row recording
    the season as it stands. The admin presses Approve, and the real approval runs past every gate.
    The review's take-down is asked of the queue before the season's approval, ending confirmed
    and naming Q, R1 and R2 in channel 610, so it runs on the queue ahead of the approval's jobs;
    the button deletes nothing itself. Run a job at a time, the queue takes the review down, its
    row with it, before any of the approval's jobs is done."""
    from leaguebot.__main__ import _approve_view_for
    from leaguebot.core.services.seasons.season_approval_change import KIND as APPROVAL
    from tests.support.review_workflows import take_season_fingerprint
    from tests.support.season_league import ADMIN_ID, SEASON_ID, Review, press_approve, season_league
    from tests.support.season_league import REVIEW_CHANNEL as CHANNEL_610

    league = await season_league(tmp_path, monkeypatch=monkeypatch)
    channel = history_channel(CHANNEL_610)
    channel.guild = league.guild
    league.channels[CHANNEL_610] = channel
    me = SimpleNamespace(id=league.bot.user.id, name="LeagueBot")
    r1, r2, q = (post_in(channel, me) for _ in range(3))
    evidence = (
        await take_season_fingerprint(league.bot, league.db_path, SEASON_ID)
    ).areas
    async with get_connection(league.db_path) as db:
        await store_review_prompt(
            db, season_id=SEASON_ID, channel_id=CHANNEL_610, message_id=q.id,
            reviewer_id=ADMIN_ID, review=PLACEMENTS,
            posted_at=league.clock.now.isoformat(), report_message_ids=(r1.id, r2.id),
        )
        await db.execute("UPDATE season_review_prompts SET evidence = ? WHERE message_id = ?",
                         (json.dumps(evidence), q.id))
        await db.commit()
    view = _approve_view_for(league.bot)({"view": "approve", "reviewer_id": ADMIN_ID})
    review = Review(view=view, prompt=q, report=[r1, r2])

    await press_approve(league, review)

    rows = await change_rows(league.db_path)
    take_downs = [row for row in rows if row["kind"] == TAKE_DOWN]
    approvals = [row for row in rows if row["kind"] == APPROVAL]
    assert (len(take_downs), len(approvals)) == (1, 1), (league.errors, rows)
    assert take_downs[0]["id"] < approvals[0]["id"]
    payload = json.loads(take_downs[0]["payload"])
    assert payload["ending"] == "confirmed"
    assert (payload["channel_id"], payload["question_id"]) == (CHANNEL_610, q.id)
    assert sorted(payload["report_ids"]) == sorted([r1.id, r2.id])
    assert channel.deleted == []

    async def _jobs_all_done(change_id: int) -> bool:
        return all(job["done_at"] for job in await step_rows(league.db_path, change_id))

    # A job at a time, until the take-down's last job is done: finishing the change is a unit of
    # its own, which the queue goes on from into the next change's first job.
    for _ in range(20):
        if await _jobs_all_done(take_downs[0]["id"]):
            break
        await run_queue(league.bot, steps=1)

    assert await _jobs_all_done(take_downs[0]["id"])
    assert channel.messages == []
    assert await _prompts(league.db_path) == []
    assert not [job for job in await step_rows(league.db_path, approvals[0]["id"])
                if job["done_at"]]


@pytest.mark.parametrize("ending", [
    pytest.param("expired", id="five_minutes"),
    pytest.param("refused", id="refused_press"),
])
async def test_the_five_minutes_and_a_refused_press_ask_the_take_down(
    standing, monkeypatch, ending,
):
    """Alex's review stands in channel 700. Either its five minutes run out (the review's expiry
    timer fires for Q), or Alex presses Approve a moment after it was posted, by the queue's
    clock, but the season has changed since the report (Pro's rounds), so the press is refused,
    the reply naming Pro's rounds as changed. Either way nothing is deleted or posted at once: the
    review's take-down is asked of the queue as the bot's, naming channel 700, Q, R1, R2, Alex and
    `/season placements-review`, ending expired or refused."""
    channel = standing.channel
    if ending == "expired":
        await _expiry_callback(standing)(channel.q.id)
    else:
        await _posted_a_moment_ago(standing, channel.q.id)
        await _evidence_of(standing, channel.q.id, "before")
        _season_now(monkeypatch, "after")
        view, approval = _approve_view(standing, monkeypatch)
        press = _press_on(standing, channel.q)
        await _press_approve(view, press)
        approval.assert_not_awaited()
        reply = acknowledgement(press)
        assert "has changed since this review" in reply and PRO_ROUNDS in reply

    assert channel.deleted == [] and channel.sent == []
    [payload] = await _take_downs(standing)
    assert payload["ending"] == ending
    assert (payload["channel_id"], payload["question_id"]) == (REVIEW_CHANNEL, channel.q.id)
    assert sorted(payload["report_ids"]) == sorted([channel.r1.id, channel.r2.id])
    assert (payload["reviewer_id"], payload["review"]) == (REVIEWER, PLACEMENTS)
    [change] = await _changes(standing, TAKE_DOWN)
    assert change["origin"] == "BOT"


async def test_approve_refuses_where_the_season_changed_while_the_review_waited(
    posting, monkeypatch,
):
    """The queue is stopped when Alex runs his review of season 1; its evidence is what the
    command computed the report from, Pro's rounds "before". While the review waits, Pro's
    rounds change. The stop clears and the review is posted. Alex presses Approve a moment after
    the question appears: he is refused, privately, the reply naming Pro's rounds as changed and
    saying nothing was approved; one ⛔ line is in the log channel; the approval is never asked;
    and the review's take-down is asked, ending refused."""
    from leaguebot.core.services.seasons.season_review_changes import season_review_take_down_change
    from tests.support.change_queue import register, retry_job
    from tests.support.review_league import block_queue

    _attach(posting)
    register(posting.bot, season_review_take_down_change())
    holder = await block_queue(SimpleNamespace(bot=posting.bot, db_path=posting.db_path))
    interaction = member_interaction(posting.bot, user=_alex())
    interaction.channel_id = REVIEW_CHANNEL
    await posting.bot.change_queue.ask(
        POST, {**_payload(), "evidence": {PRO_ROUNDS: "before"}}, interaction=interaction,
        what="posting the placements review",
    )
    _season_now(monkeypatch, "after")
    holder["fail"] = False
    await retry_job(posting.bot)
    await run_queue(posting.bot)

    question = _question(posting.channel)
    await _posted_a_moment_ago(posting, question.id)
    view, approval = _approve_view(posting, monkeypatch)
    press = _press_on(posting, question)
    await _press_approve(view, press)

    approval.assert_not_awaited()
    reply = acknowledgement(press)
    assert "has changed since this review" in reply and PRO_ROUNDS in reply
    assert "Nothing has been approved" in reply
    [line] = _refusals(posting)
    assert "Approve" in line
    [payload] = await _take_downs(posting)
    assert (payload["ending"], payload["question_id"]) == ("refused", question.id)


# ---------------------------------------------------------------------------
# An expired review's button (C97a)
# ---------------------------------------------------------------------------


def _refused_as_expired(env: Any, interaction: Any) -> None:
    """Alex was refused, privately, the review's five minutes being up: the press deferred at once,
    and the refusal a private follow-up in its place. The refusal is the one ⛔ line in the log
    channel, naming the button and its review."""
    reply = acknowledgement(interaction)
    assert "five minutes are up" in reply and "Nothing has been approved" in reply
    interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    assert interaction.followup.send.await_args.kwargs.get("ephemeral") is True
    [line] = _refusals(env)
    assert "Approve" in line and PLACEMENTS in line


async def test_a_press_on_a_review_whose_five_minutes_ran_is_refused_and_recorded(
    standing, monkeypatch,
):
    """Alex's review stands in channel 700, its question Q posted on 7 September, so its five
    minutes ran long ago, but nothing has yet taken it down. Alex presses Approve on Q through a
    view just built for it. He is refused, privately, told the review's five minutes are up and
    nothing was approved; one ⛔ line naming Approve and `/season placements-review` is in the log
    channel; the approval is never asked; and the button itself deletes and posts nothing in channel
    700."""
    view, approval = _approve_view(standing, monkeypatch)
    interaction = _press_on(standing, standing.channel.q)

    await _press_approve(view, interaction)

    approval.assert_not_awaited()
    _refused_as_expired(standing, interaction)
    assert standing.channel.deleted == [] and standing.channel.sent == []


@pytest.mark.parametrize("mark", ["UNDER_WAY", "TIMER_FIRED"])
async def test_a_late_press_beside_one_under_way_leaves_the_review_to_it(
    standing, monkeypatch, mark,
):
    """Alex's review stands past its five minutes and his first press is being worked (or the
    timer has fired and waits for it). A second press is refused as expired, privately, and
    recorded, but asks no take-down: the first press settles how the review ends, so its approval
    cannot go through with the review taken down as an expired one."""
    from leaguebot.core.services.seasons import season_review_changes

    season_review_changes.mark_press(standing.channel.q.id, getattr(season_review_changes, mark))
    view, approval = _approve_view(standing, monkeypatch)
    interaction = _press_on(standing, standing.channel.q)

    await _press_approve(view, interaction)

    approval.assert_not_awaited()
    _refused_as_expired(standing, interaction)
    assert await _take_downs(standing) == []


async def test_a_press_refused_while_an_approval_is_in_hand_leaves_no_review_past_its_timer(
        standing, monkeypatch):
    """Alex's review stands in channel 700, posted a moment ago. He presses Approve while an
    approval of the season is in hand, and while the press is worked the review's five minutes
    run out: its timer fires and leaves the review to the press. The press is refused, the season
    being approved already, and the review's take-down is then asked, ending expired, so the
    review does not stand past its five minutes (core: "Upon their passing its message shall be
    deleted")."""
    from leaguebot.core.services.seasons.season_approval_change import ALREADY_BEING_APPROVED

    channel = standing.channel
    await _posted_a_moment_ago(standing, channel.q.id)
    fired = _expiry_callback(standing)

    async def _in_hand(*_args: Any, **_kwargs: Any) -> bool:
        await fired(channel.q.id)
        return True

    view, approval = _approve_view(standing, monkeypatch)
    # The view asks whether an approval is in hand by the name its own module binds.
    monkeypatch.setattr(sys.modules[type(view).__module__], "approval_in_hand", _in_hand)
    interaction = _press_on(standing, channel.q)

    await _press_approve(view, interaction)

    approval.assert_not_awaited()
    assert acknowledgement(interaction) == ALREADY_BEING_APPROVED
    [payload] = await _take_downs(standing)
    assert (payload["ending"], payload["question_id"]) == ("expired", channel.q.id)


async def test_a_review_standing_after_a_restart_refuses_a_press_and_records_it(standing):
    """The bot restarts with Alex's review standing in channel 700, posted on 7 September. The
    restart's step routes the button on Q again, before the queue starts, rather than leaving it
    dead. Alex presses it before the review's take-down has run: he is refused, privately, its
    five minutes being up, the refusal is recorded in the log channel, and the button deletes
    nothing itself."""
    from leaguebot.__main__ import _approve_view_for
    from leaguebot.core.services.seasons.season_review_changes import recover_expired_review_prompts

    approve_view = type(
        _approve_view_for(standing.bot)({"view": "approve", "reviewer_id": REVIEWER})
    )
    standing.bot.add_view = MagicMock()
    await recover_expired_review_prompts(standing.bot,
                                          approve_view=_approve_view_for(standing.bot),
                                          queue=standing.bot.change_queue)

    routed = [(call.args[0], call.kwargs.get("message_id"))
              for call in standing.bot.add_view.call_args_list
              if call.args and isinstance(call.args[0], approve_view)]
    [(view, message_id)] = routed
    assert message_id == standing.channel.q.id

    interaction = _press_on(standing, standing.channel.q)
    await _press_approve(view, interaction)

    _refused_as_expired(standing, interaction)
    assert standing.channel.deleted == []


async def test_a_press_hands_the_approval_what_remains_of_the_review_s_five_minutes(
        standing, monkeypatch):
    """Alex's review stands in channel 700, its question posted four minutes ago by its row, on
    the queue's clock, and
    the season is as its evidence describes it. Alex presses Approve on a view just built for it:
    the approval is asked once, handed as its deadline the question's posting time plus five
    minutes, about one minute on, so a backup question under test mode shares what is left of
    the review's five minutes rather than taking five of its own (core specification
    [COR-SAV-028])."""
    from datetime import timedelta

    from leaguebot.core.services.seasons.season_review_changes import REVIEW_WINDOW

    posted = standing.clock.now - timedelta(minutes=4)
    async with get_connection(standing.db_path) as db:
        await db.execute(
            "UPDATE season_review_prompts SET posted_at = ? WHERE message_id = ?",
            (posted.isoformat(), standing.channel.q.id),
        )
        await db.commit()
    await _evidence_of(standing, standing.channel.q.id, "as reviewed")
    _season_now(monkeypatch, "as reviewed")
    view, approval = _approve_view(standing, monkeypatch)

    await _press_approve(view, _press_on(standing, standing.channel.q))

    approval.assert_awaited_once()
    deadline = approval.await_args.kwargs["deadline"]
    expected = posted + REVIEW_WINDOW
    assert abs((deadline - expected).total_seconds()) < 2, (deadline, expected)


async def test_the_review_s_five_minutes_are_armed_by_a_job_after_the_question_and_ask_the_take_down(
        standing):
    """The builder registers the review's expiry timer, which the review's `arm_expiry` job arms
    for its question after it is posted. Fired for Alex's question Q, it reads Q's row again and
    asks the review's take-down once, as the bot, ending expired; nothing is deleted until the
    queue runs, and then the review is gone and its expiry notice posted pinging Alex. Fired again
    for Q, its row now gone, it asks nothing."""
    channel = standing.channel
    callback = _expiry_callback(standing)

    await callback(channel.q.id)

    assert channel.deleted == []
    [payload] = await _take_downs(standing)
    assert (payload["ending"], payload["question_id"]) == ("expired", channel.q.id)

    await run_queue(standing.bot)

    # The review's own messages are gone; the expiry notice just posted is the one left.
    assert {channel.q, channel.r1, channel.r2}.isdisjoint(channel.messages)
    [(notice, _kwargs)] = channel.sent
    assert f"<@{REVIEWER}>" in notice

    await callback(channel.q.id)

    assert len(await _changes(standing, TAKE_DOWN)) == 1


@pytest.mark.parametrize(("job", "refused"), [
    pytest.param("post_drawing_notice", "\U0001f3a8", id="drawing-notice"),
    pytest.param("post_question", QUESTION, id="question"),
])
async def test_a_discard_after_the_retry_removed_the_earlier_copy_runs_the_review_on(
    posting, job, refused,
):
    """Alex's review posts the drawing notice, or its question, and the database refuses to save
    the job done. The retry deletes that copy, and Discord then refuses the post. A league admin
    discards the job: the job that follows it, taking the notice down or arming the question's
    five minutes, has nothing to act on and drops out, and the review runs to its end."""
    from tests.support.change_queue import refuse_the_job

    _attach(posting)
    await refuse_the_job(posting.db_path, POST, job, True)
    await _review(posting)
    await run_queue(posting.bot)
    assert (await stopped_job(posting.db_path))["name"] == job
    await refuse_the_job(posting.db_path, POST, job, False)
    send = posting.channel.send.side_effect

    async def _refusing(content: str = "", **kwargs: Any) -> Any:
        if content.startswith(refused):
            raise http_error(status=500, text="Discord failed")
        return await send(content, **kwargs)

    posting.channel.send = AsyncMock(side_effect=_refusing)
    await retry_job(posting.bot)
    assert (await stopped_job(posting.db_path))["name"] == job
    assert not [m for m in posting.channel.messages if m.content.startswith(refused)]

    await discard_job(posting.bot)

    assert await stopped_job(posting.db_path) is None
    [change] = await _changes(posting, POST)
    assert change["state"] == "DONE"
