"""What holds for every kind of post the bot has, whichever module it is of (#1206): a fault on Discord's
side, a picture that fails, a channel not set, deleted or changed, a message deleted by hand, a
Discard and a stop halfway.

Each test runs on every sample of `tests/support/post_samples.py`, and every kind in the bot's own
register has one. How the shared part does each of these is pinned once, on a made-up kind, in this
folder's `test_post*.py`; here each module's own kind is held to it, as the module wrote it.
"""
from __future__ import annotations

import asyncio

import discord
import pytest

from tests.support.change_queue import (
    discard_job,
    http_error,
    restart_queue,
    run_queue,
    stopped_job,
)
from tests.support.post_samples import SAMPLES, recorded, shown, tried
from tests.support.posts import (
    delete_by_hand,
    delete_channel,
    listen,
    no_server,
    only_a_picture,
    start_again,
)
from tests.support.queue_jobs import missing_access, until
from tests.support.weather_posts import league_channel, said

_NO_KINDS = pytest.mark.xfail(
    strict=True, reason="#1206: no module's posts are on the shared part yet")

#: The channel a post's own is changed to.
NEW = 7051

every_kind = pytest.mark.parametrize("kind", SAMPLES)
every_picture = pytest.mark.parametrize(
    "kind", [kind for kind, sample in SAMPLES.items() if sample.drawn_by])


@_NO_KINDS
async def test_every_kind_of_post_has_a_sample(tmp_path):
    """The bot is built with every module's kinds of post. Each has a sample here, and no sample is of a
    kind that is gone."""
    env = await SAMPLES["weather.forecast"].league(tmp_path)

    assert set(env.bot.change_queue.post_register.posts) == set(SAMPLES)


@_NO_KINDS
@pytest.mark.parametrize("fault", [missing_access, no_server],
                         ids=["a permission is missing", "Discord is not answering"])
@every_kind
async def test_a_post_refused_goes_up_once_discord_takes_it(tmp_path, kind, fault):
    """The post falls due, and its channel refuses it: the bot lacks a permission there, or Discord is
    failing for a while. It is recorded as waiting. A minute after that is put right it is up, once,
    and recorded so."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    env.pro.fails = fault()
    await sample.falls_due(env)
    assert shown(sample, env.pro) == 0
    assert await recorded(env, kind) == ["WAITING"]

    env.pro.fails = None
    env.clock.advance(minutes=1)
    await run_queue(env.bot)

    assert shown(sample, env.pro) == 1
    assert await recorded(env, kind) == ["UP"]
    assert await stopped_job(env.db_path) is None


@_NO_KINDS
@every_picture
async def test_a_post_whose_drawing_breaks_goes_up_as_text(tmp_path, monkeypatch, kind):
    """Drawing the post's picture ends in a fault of the bot's own. The post goes up as text in the same
    try, nothing is stuck, and one line in the log channel says what it is of."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)

    def _breaks():
        raise RuntimeError("a fault in the drawing")

    sample.drawn_by(env, monkeypatch, _breaks)

    await sample.falls_due(env)

    assert shown(sample, env.pro) == 1
    assert await recorded(env, kind) == ["UP"]
    told = [line for line in await said(env)
            if sample.named in line.lower() and "Calculation Log" not in line]
    assert len(told) == 1


@_NO_KINDS
@pytest.mark.parametrize("fate", ["it is posted", "Discord refuses it", "the channel refuses posts"])
@every_picture
async def test_a_post_s_picture_leaves_no_file_behind(tmp_path, monkeypatch, kind, fate):
    """The post's picture is drawn to a file on the bot's own disc. Once the post was tried, whether Discord
    took the picture, refused it as too large or refused the post altogether, the file is gone."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    folder = tmp_path / "f1bot_render_sample"
    folder.mkdir()
    files = []

    def _draw():
        files.append(folder / f"{len(files)}.png")
        files[-1].write_bytes(b"png")
        return discord.File(str(files[-1]))

    sample.drawn_by(env, monkeypatch, _draw)
    if fate == "Discord refuses it":
        env.pro.fails = only_a_picture(
            http_error(status=413, text="Request entity too large", code=40005))
    elif fate == "the channel refuses posts":
        env.pro.fails = missing_access()

    await sample.falls_due(env)

    assert await recorded(env, kind) == [
        "WAITING" if fate == "the channel refuses posts" else "UP"]
    assert files and not any(file.exists() for file in files)


@_NO_KINDS
@every_kind
async def test_a_post_with_no_channel_set_waits_for_one(tmp_path, kind):
    """The post's channel is not set as it falls due. It waits, nothing is sent, and the log channel names
    the command that sets the channel. The command is run, and the post goes up at once."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    await sample.no_channel(env)
    await sample.falls_due(env)
    assert tried(sample, env.pro) == 0
    assert await recorded(env, kind) == ["WAITING"]
    assert any(sample.command in line for line in await said(env))

    await sample.send_to(env, env.pro.id)

    assert shown(sample, env.pro) == 1
    assert await stopped_job(env.db_path) is None


@_NO_KINDS
@every_kind
async def test_a_post_moves_with_its_channel(tmp_path, kind):
    """The post is up, and the league has its posts go to another channel. It is there as it stood,
    notifying nobody, and then deleted from the old one."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    new = league_channel(env, NEW)
    await sample.falls_due(env)
    [stood] = [each.content for each in env.pro.posted]
    before = len(env.events)

    await sample.send_to(env, NEW)

    assert env.pro.posted == []
    assert [each.content for each in new.posted] == [stood]
    assert [this.notifies for this in new.tries] == [[]]
    assert [(what, channel) for what, channel, _message in env.events[before:]] == [
        ("post", NEW), ("delete", env.pro.id)]


@_NO_KINDS
@every_kind
async def test_a_post_is_not_brought_back_from_a_deleted_channel(tmp_path, kind):
    """The post is up, and somebody deletes its channel from the server. It is recorded as gone. The
    league sets another channel, and the post does not go up there."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    new = league_channel(env, NEW)
    listen(env)
    await sample.falls_due(env)

    await delete_channel(env, env.pro)
    assert await recorded(env, kind) == ["GONE"]
    await sample.send_to(env, NEW)

    assert tried(sample, new) == 0
    assert await stopped_job(env.db_path) is None


@_NO_KINDS
@every_kind
async def test_a_post_deleted_by_hand_stays_deleted(tmp_path, kind):
    """Somebody deletes the post. It is recorded as gone, one line in the log channel names it, a notice or
    a note never as a phase, and a restart neither puts it up again nor says so twice."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    await sample.falls_due(env)
    listen(env)
    [up] = [each for each in env.pro.posted if sample.words in each.content]
    before = len(await said(env))

    await delete_by_hand(env, env.pro, up.id)
    await start_again(env)

    assert await recorded(env, kind) == ["GONE"]
    assert tried(sample, env.pro) == 1
    [line] = (await said(env))[before:]
    assert sample.named in line.lower()
    assert ("phase" in line.lower()) == ("phase" in sample.named)


@_NO_KINDS
@every_kind
async def test_a_post_whose_deletion_is_discarded_is_named_with_its_link(tmp_path, kind):
    """The post is due to come down, Discord refuses to delete it, and a league admin discards the
    deletion. The post stays. The log channel's line names it, a notice or a note never as a phase,
    and links to it."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    await sample.falls_due(env)
    [up] = [each for each in env.pro.posted if sample.words in each.content]
    env.pro.fails_delete = missing_access()
    await sample.is_over(env)

    await discard_job(env.bot, lane=sample.queue)

    assert shown(sample, env.pro) == 1
    [line] = [each for each in await said(env) if "| Discarded" in each]
    assert sample.named in line.lower()
    assert ("phase" in line.lower()) == ("phase" in sample.named)
    assert f"/{env.pro.id}/{up.id}" in line


@_NO_KINDS
@every_kind
async def test_a_discarded_post_is_tried_no_more(tmp_path, kind):
    """The post's channel refuses it, and a league admin discards it. It is recorded as discarded and
    nothing is stuck. The channel refusing still, a restart does not try the post again."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    env.pro.fails = missing_access()
    await sample.falls_due(env)

    await discard_job(env.bot, lane=sample.queue)
    tries = tried(sample, env.pro)
    await start_again(env)

    assert await recorded(env, kind) == ["DISCARDED"]
    assert tried(sample, env.pro) == tries
    assert await stopped_job(env.db_path) is None


@_NO_KINDS
@every_kind
async def test_a_stop_as_a_post_goes_up_leaves_one_copy(tmp_path, kind):
    """The bot stops once Discord has taken the post and before it is recorded. Back a minute later it
    sends the post again under the same tag, and Discord gives back the one it took: one copy stands,
    and is recorded."""
    sample = SAMPLES[kind]
    env = await sample.league(tmp_path)
    env.pro.loses_the_answer = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await sample.falls_due(env)

    env.clock.advance(minutes=1)
    await restart_queue(env.bot)
    await until(lambda: tried(sample, env.pro) == 2)
    await run_queue(env.bot)

    assert shown(sample, env.pro) == 1
    assert await recorded(env, kind) == ["UP"]
