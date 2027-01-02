"""The posts of a division move with its channel (#1206, #688): each goes up in the new channel as it
stood, notifying nobody, and comes down from the old one after.

The posts are the made-up bulletins of `tests/support/posts.py`, sent from Pro's channel to another.
"""
from __future__ import annotations

import asyncio

import pytest

from tests.support.change_queue import discard_job, restart_queue, run_queue, stopped_job
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    OTHER_CHANNEL,
    PRO,
    PRO_CHANNEL,
    Bulletins,
    asked,
    bulletin_channel,
    bulletin_kind,
    channel_row,
    delete_by_hand,
    delete_channel,
    heard,
    listen,
    no_server,
    post_queue,
    post_rows,
    posting_env,
    row,
    save_bulletin,
    save_rows,
    set_state,
    standing,
    start_again,
    states,
)
from tests.support.queue_jobs import missing_access, until

RAIN = "No 1: rain (by hand)"
SUN = "No 1: sun (by hand)"
#: Words too long for one message: three messages, beginning with "No 1", b and c.
LONG = "|".join(letter * 1500 for letter in "abc")


@pytest.fixture
def other(posting_env):  # noqa: F811
    """The channel Pro's bulletins are sent to."""
    return bulletin_channel(posting_env, OTHER_CHANNEL)


async def _up(env, **columns) -> None:
    """Have round 3's bulletin up in Pro's channel."""
    post_queue(env, bulletin_kind(Bulletins()))
    await save_bulletin(env, **columns)
    await run_queue(env.bot)
    assert await states(env) == ["UP"]


@pytest.mark.parametrize("words", ["rain", LONG], ids=["one message", "three messages"])
async def test_a_post_moves_whole_as_it_stood_and_notifies_nobody(posting_env, other, words):  # noqa: F811
    """A bulletin is up, in one message or in three, mentioning its role. One save changes Pro's
    channel, and a thing the bulletin shows that does not count. It goes up in the new channel
    exactly as it stood, notifying nobody, and then every message of it is deleted from the old one.
    The record names the new channel and messages."""
    await _up(posting_env, words=words, role=900)
    stood = standing(posting_env.pro)
    put_up = len(posting_env.events)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL), row("round:3", aside="by email"))
    await run_queue(posting_env.bot)

    assert standing(other) == stood
    assert standing(posting_env.pro) == []
    assert [this.notifies for this in other.tries] == [[]] * len(stood)
    assert [(what, where) for what, where, _message in posting_env.events[put_up:]] == [
        *[("post", OTHER_CHANNEL)] * len(stood), *[("delete", PRO_CHANNEL)] * len(stood)]
    [record] = [each for each in await post_rows(posting_env) if each["state"] == "UP"]
    assert (record["channel_id"], record["message_ids"]) == (
        OTHER_CHANNEL, [each.id for each in other.posted])


async def test_a_post_that_changes_as_its_channel_does_goes_up_new_in_the_new_channel(posting_env, other):  # noqa: F811
    """One save changes Pro's channel and the bulletin's words. The new one goes up once, in the new
    channel, mentioning the role; the old one never moves, and comes down."""
    await _up(posting_env, role=900)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL), row("round:3", words="sun"))
    await run_queue(posting_env.bot)

    assert [(this.content, this.notifies) for this in other.tries] == [(f"<@&900> {SUN}", [900])]
    assert standing(posting_env.pro) == []


@pytest.mark.parametrize("state", ["DISCARDED", "GONE", "LEFT"])
async def test_a_post_that_is_not_up_does_not_move(posting_env, other, state):  # noqa: F811
    """The last bulletin of a round was discarded, deleted by hand, or left as its season was
    completed. Pro's channel is changed: nothing is posted in the new one, and nothing is deleted."""
    await _up(posting_env)
    await set_state(posting_env, state)
    before = list(posting_env.events)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)

    assert other.tries == []
    assert posting_env.events == before
    assert await states(posting_env) == [state]


async def test_a_post_that_is_to_come_down_comes_down_where_it_stands(posting_env, other):  # noqa: F811
    """A bulletin is no longer wanted, and Discord refuses to delete it. Pro's channel is changed:
    it is not posted in the new one, and is deleted from the old one once Discord allows it."""
    await _up(posting_env)
    posting_env.pro.fails_delete = missing_access()
    await save_bulletin(posting_env, state="nothing")
    await run_queue(posting_env.bot)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    posting_env.pro.fails_delete = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert other.tries == []
    assert standing(posting_env.pro) == []
    assert await asked(posting_env) == []


@pytest.mark.parametrize("replaces", [
    pytest.param(False, id="nothing up before it"), pytest.param(True, id="one up before it"),
])
async def test_a_post_stuck_in_the_old_channel_goes_up_at_once_in_the_new(posting_env, other, replaces):  # noqa: F811
    """A bulletin is stuck, the bot having lost the permission to post in Pro's channel, which it
    never gets back; the one it is to replace may still be up there. Pro's channel is changed. The
    stuck one goes up in the new channel at once, mentioning its role, as it is its first time. The
    one before it does not move, and comes down."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    if replaces:
        await save_bulletin(posting_env, role=900)
        await run_queue(posting_env.bot)
    posting_env.pro.fails = missing_access()
    await save_bulletin(posting_env, words="sun", role=900)
    await run_queue(posting_env.bot)
    assert await stopped_job(posting_env.db_path, PRO) is not None

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)

    assert [(this.content, this.notifies) for this in other.tries] == [(f"<@&900> {SUN}", [900])]
    assert standing(posting_env.pro) == []
    assert await asked(posting_env) == []


async def test_where_the_old_channel_is_gone_there_is_nothing_to_move(posting_env, other):  # noqa: F811
    """Pro's channel is deleted from the server while the bot is off, and Pro is given another. The
    bulletin that stood in it is not brought back and nothing is stuck. Once its words change, it
    goes up in the new channel."""
    await _up(posting_env)
    await delete_channel(posting_env, posting_env.pro)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    assert other.tries == []
    assert await states(posting_env) == ["GONE"]
    assert await asked(posting_env) == []

    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    assert standing(other) == [SUN]


async def test_a_move_that_finds_the_old_channel_gone_says_so_once(posting_env, other):  # noqa: F811
    """Pro's channel is deleted from the server while the bot is off, and Pro is given another. The
    log channel says once that the bulletin was deleted, and a restart says it no more."""
    from tests.support.change_queue import queued_log_lines

    await _up(posting_env)
    await delete_channel(posting_env, posting_env.pro)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    await restart_queue(posting_env.bot)
    await run_queue(posting_env.bot)

    lines = [*posting_env.bot.log_channel.sent, *await queued_log_lines(posting_env.db_path)]
    assert len([line for line in lines if "Somebody deleted" in line]) == 1


async def test_a_post_stays_in_the_old_channel_until_the_new_one_takes_it(posting_env, other):  # noqa: F811
    """Pro's channel is changed to one the bot may not post in. The bulletin stays up in the old
    channel. Once the permission is there, it moves."""
    await _up(posting_env)
    other.fails = missing_access()
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    assert standing(posting_env.pro) == [RAIN]

    other.fails = None
    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([], [RAIN])


@pytest.mark.parametrize("last, stands_in", [
    pytest.param(504, 504, id="to a third channel"),
    pytest.param(PRO_CHANNEL, PRO_CHANNEL, id="and back"),
])
async def test_two_moves_close_together_make_one_or_none(posting_env, other, last, stands_in):  # noqa: F811
    """Pro's channel is changed twice before the bulletin moves: to another and on to a third, or to
    another and back. Nothing is ever posted in the one in between. The bulletin stands in the last,
    and was not posted again where that is where it stood."""
    third = bulletin_channel(posting_env, 504)
    await _up(posting_env)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await save_rows(posting_env, channel_row(PRO, last))
    await run_queue(posting_env.bot)

    assert other.tries == []
    channels = {PRO_CHANNEL: posting_env.pro, 504: third}
    assert {where: standing(each) for where, each in channels.items()} == {
        where: [RAIN] if where == stands_in else [] for where in channels}
    assert len(posting_env.pro.tries) == 1


async def test_a_channel_changed_again_while_a_post_is_moving_has_it_follow(posting_env, other):  # noqa: F811
    """Discord is slow to take a bulletin in its new channel, and the channel is changed again
    meanwhile. The bulletin ends up in the last one alone."""
    third = bulletin_channel(posting_env, 504)
    await _up(posting_env)
    sending = other.hold()
    await restart_queue(posting_env.bot)
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await until(sending.entered.is_set)

    await save_rows(posting_env, channel_row(PRO, 504))
    await asyncio.sleep(0.05)
    sending.release.set()
    await until(lambda: standing(third) == [RAIN] and not other.posted and not posting_env.pro.posted)
    await run_queue(posting_env.bot)

    assert len(third.tries) == 1
    assert await asked(posting_env) == []


async def test_a_stop_as_a_post_moves_leaves_one_copy(posting_env, other):  # noqa: F811
    """The bot stops once Discord has taken a bulletin in its new channel and before that is recorded.
    Back within a minute, it finds the same message by its tag: one copy stands, in the new channel."""
    await _up(posting_env)
    other.loses_the_answer = asyncio.CancelledError()
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    with pytest.raises(asyncio.CancelledError):
        await run_queue(posting_env.bot)

    posting_env.clock.advance(minutes=1)
    await start_again(posting_env)

    assert (standing(posting_env.pro), standing(other)) == ([], [RAIN])


async def test_a_move_does_not_bring_back_a_discarded_replacement(posting_env, other):  # noqa: F811
    """A bulletin is up. Its words change, the new one is refused, and a league admin discards it.
    Pro's channel is then changed. The old bulletin moves as it stood and comes down from the old
    channel, and the discarded words are posted nowhere."""
    await _up(posting_env, role=900)
    posting_env.pro.fails = missing_access()
    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    await discard_job(posting_env.bot, lane=PRO)
    posting_env.pro.fails = None
    tried = len(posting_env.pro.tries)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)

    assert [(this.content, this.notifies) for this in other.tries] == [(f"<@&900> {RAIN}", [])]
    assert standing(posting_env.pro) == []
    assert len(posting_env.pro.tries) == tried
    assert await asked(posting_env) == []


async def test_a_discarded_move_is_not_asked_for_again(posting_env, other):  # noqa: F811
    """A bulletin is up, and Pro's channel is changed to one the bot may not post in. A league admin
    discards the move. With the permission back, neither another save nor a restart moves the
    bulletin. Pro's channel is changed to a third one, and the bulletin moves there."""
    third = bulletin_channel(posting_env, 504)
    await _up(posting_env)
    await _move_discarded(posting_env, other)
    tried = len(other.tries)

    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    await start_again(posting_env)
    assert (standing(posting_env.pro), len(other.tries)) == ([RAIN], tried)
    assert await asked(posting_env) == []

    await save_rows(posting_env, channel_row(PRO, 504))
    await run_queue(posting_env.bot)
    assert (standing(posting_env.pro), standing(other), standing(third)) == ([], [], [RAIN])


async def test_a_post_left_in_the_old_channel_by_a_discarded_move_is_still_edited(posting_env, other):  # noqa: F811
    """A bulletin is up, Pro's channel is changed, the new one refuses it, and the move is discarded.
    One save then changes the bulletin's number, and another its role. The message in the old channel
    is edited to show each, so nobody is notified. Nothing more goes to the new channel, the move is
    not asked for again and nothing is stuck."""
    await _up(posting_env, role=900)
    [message] = posting_env.pro.posted
    await _move_discarded(posting_env, other)
    tried, done = len(other.tries), len(posting_env.events)

    shown = []
    for changed in ({"number": 4}, {"role": 901}):
        await save_bulletin(posting_env, **changed)
        await run_queue(posting_env.bot)
        assert await asked(posting_env) == []
        shown += standing(posting_env.pro)

    assert shown == ["<@&900> No 4: rain (by hand)", "<@&901> No 4: rain (by hand)"]
    assert posting_env.events[done:] == [("edit", PRO_CHANNEL, message.id)] * 2
    assert len(other.tries) == tried
    assert await stopped_job(posting_env.db_path, PRO) is None


@pytest.mark.parametrize("part", [0, 1, 2])
async def test_what_is_left_of_a_post_deleted_in_part_moves_with_its_channel(posting_env, other, part):  # noqa: F811
    """Somebody deletes one message of a bulletin that stands in three, and Pro's channel is then
    changed. The two left are posted in the new channel in their order, notifying nobody, and then
    deleted from the old one. The deleted part is not brought back, then or by another save. Once the
    bulletin's words change, the new one goes up and both come down."""
    await _up(posting_env, words=LONG, role=900)
    listen(posting_env)
    await delete_by_hand(posting_env, posting_env.pro, posting_env.pro.posted[part].id)
    left, put_up = standing(posting_env.pro), len(posting_env.events)
    assert len(left) == 2

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    await heard(posting_env)
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([], left)
    assert [(this.content, this.notifies) for this in other.tries] == [(each, []) for each in left]
    assert [(what, where) for what, where, _message in posting_env.events[put_up:]] == [
        *[("post", OTHER_CHANNEL)] * 2, *[("delete", PRO_CHANNEL)] * 2]
    assert await asked(posting_env) == []

    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    assert standing(other) == [f"<@&900> {SUN}"]
    assert await asked(posting_env) == []


async def test_a_move_of_what_is_left_refused_part_way_leaves_no_second_copy(posting_env, other):  # noqa: F811
    """Somebody deletes the first message of a bulletin that stands in three, and Pro's channel is then
    changed. The new channel takes the first of the two left and refuses the second. The copy sent is
    deleted at once, and the two old messages stay up. Once the channel takes both, the next try posts
    them in order, notifying nobody, and deletes both old ones."""
    await _up(posting_env, words=LONG, role=900)
    listen(posting_env)
    await delete_by_hand(posting_env, posting_env.pro, posting_env.pro.posted[0].id)
    left, put_up = standing(posting_env.pro), len(posting_env.events)
    other.fails = lambda this: no_server() if this.content.startswith("c") else None

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    await heard(posting_env)
    assert (standing(posting_env.pro), standing(other)) == (left, [])
    assert [(what, where) for what, where, _message in posting_env.events[put_up:]] == [
        ("post", OTHER_CHANNEL), ("delete", OTHER_CHANNEL)]

    other.fails = None
    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([], left)
    assert [this.notifies for this in other.tries] == [[]] * len(other.tries)
    assert [(what, where) for what, where, _message in posting_env.events[put_up + 2:]] == [
        *[("post", OTHER_CHANNEL)] * 2, *[("delete", PRO_CHANNEL)] * 2]
    assert await asked(posting_env) == []


@pytest.mark.parametrize("deleted", [(0,), (0, 1, 2)], ids=["one message of three", "all of it"])
async def test_a_move_does_not_bring_back_what_was_deleted_while_the_bot_was_off(
    posting_env, other, deleted,  # noqa: F811
):
    """A bulletin stands in three messages. Somebody deletes one, or all, and the bot does not hear
    of it. Pro's channel is then changed. The deleted messages are not brought back: what is left
    moves, and where nothing is left nothing is posted and the post is recorded as gone. The log
    channel says once that somebody deleted it."""
    from tests.support.change_queue import queued_log_lines

    await _up(posting_env, words=LONG, role=900)
    ids = [each.id for each in posting_env.pro.posted]
    await delete_by_hand(posting_env, posting_env.pro, *[ids[index] for index in deleted])
    left = standing(posting_env.pro)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([], left)
    assert await states(posting_env) == (["GONE"] if not left else ["CLOSED", "GONE"])
    lines = [*posting_env.bot.log_channel.sent, *await queued_log_lines(posting_env.db_path)]
    assert len([line for line in lines if "Somebody deleted" in line]) == 1
    assert await asked(posting_env) == []


async def _move_discarded(env, other) -> None:
    """Change Pro's channel to *other*, which refuses the bulletin that stands, and have a league
    admin discard the move. The channel then takes what it is sent."""
    other.fails = missing_access()
    await save_rows(env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(env.bot)
    await discard_job(env.bot, lane=PRO)
    other.fails = None


async def test_a_message_lost_in_the_channel_left_behind_is_named(posting_env, other):  # noqa: F811
    """Discord takes a bulletin in Pro's channel and its answer is lost. Pro's channel is then changed,
    and the bulletin is posted in the new one: a line in the log channel names the old channel as
    where it may stand."""
    from tests.framework.test_change_queue import _lines

    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.loses_the_answer = TimeoutError()
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([RAIN], [RAIN])
    [said] = [line for line in await _lines(posting_env) if "may stand" in line]
    assert f"<#{PRO_CHANNEL}>" in said and f"<#{OTHER_CHANNEL}>" not in said


async def test_a_copy_of_what_is_left_whose_answer_is_lost_is_said_if_discarded(posting_env, other):  # noqa: F811
    """A bulletin stands in three messages and somebody deletes one. Pro's channel is changed, the
    new channel takes the first of the two left and its answer is lost, the next try is refused and
    a league admin discards the move: the line says that it may stand in the new channel."""
    from tests.framework.test_change_queue import _lines

    await _up(posting_env, words=LONG)
    listen(posting_env)
    await delete_by_hand(posting_env, posting_env.pro, posting_env.pro.posted[1].id)
    other.loses_the_answer = TimeoutError()
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    await heard(posting_env)
    other.fails = missing_access()
    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    await discard_job(posting_env.bot, lane=PRO)

    [said] = [line for line in await _lines(posting_env) if "may stand" in line]
    assert f"<#{OTHER_CHANNEL}>" in said


async def test_a_move_that_never_connected_says_nothing_of_a_second_copy(posting_env, other):  # noqa: F811
    """A bulletin is up and Pro's channel is changed while the internet is down for ten minutes, so
    that the move cannot ask the old channel for the message. Once it is back, the bulletin moves,
    and no line says that another copy may stand."""
    import aiohttp

    from tests.framework.test_change_queue import _lines

    await _up(posting_env)
    asked_for = posting_env.pro.fetch_message.side_effect
    posting_env.pro.fetch_message.side_effect = aiohttp.ConnectionTimeoutError(
        "Connection timeout to host discord.com")
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    for minutes in (1, 5):
        posting_env.clock.advance(minutes=minutes)
        await run_queue(posting_env.bot)
    assert standing(other) == []

    posting_env.pro.fetch_message.side_effect = asked_for
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([], [RAIN])
    assert [line for line in await _lines(posting_env)
            if "may stand" in line or "second copy" in line] == []


async def test_a_move_names_the_line_of_its_pictures_notices_to_link_to(posting_env, other, monkeypatch):  # noqa: F811
    """A bulletin is up with a picture that is drawn with a notice. Pro's channel is changed, and the
    picture is drawn again there. The move's job names the log channel's line of that notice as the
    one a reply may link to, as the put up did."""
    import io

    import discord

    from leaguebot.framework.models.change import NoticeBlock

    kind = bulletin_kind(Bulletins())
    notices = (NoticeBlock("Image render notices: the flag is missing"),)

    async def _picture(facts):
        return discord.File(io.BytesIO(facts["words"].encode()), filename="rain.png"), notices

    monkeypatch.setattr(kind, "picture", _picture)
    queue = post_queue(posting_env, kind)
    linked: list[str] = []
    monkeypatch.setattr(queue._replies, "keep_link", lambda _change, _job, line, links: linked.extend(
        [] if line is None else [links[line]]))

    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    put_up = len(linked)
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)

    assert standing(other) and standing(posting_env.pro) == []
    assert (put_up, len(linked)) == (1, 2)
    sent = posting_env.bot.log_channel.sent
    assert all("the flag is missing" in sent[int(link.rpartition("/")[2]) - 1] for link in linked)


async def test_a_move_of_what_is_left_tells_the_notices_of_the_picture_that_was_refused(
    posting_env, other,  # noqa: F811
):
    """A bulletin stands in three messages of text. Pro's channel is changed, its picture is then
    drawn with a notice, and the new channel refuses it. Somebody deletes one message, and the next
    try copies the two left. The notice is told once in the log channel, and once in the reply of the
    command that changed the channel."""
    from leaguebot.framework.models.change import NoticeBlock
    from tests.framework.test_change_queue import _lines
    from tests.support.change_queue import member_interaction
    from tests.support.drawn_notices import TRACK_NOTICE, logged_block

    notice = NoticeBlock(logged_block("bulletin of round 3", TRACK_NOTICE))
    world = Bulletins(picture=RuntimeError("no rasteriser"))
    kind = bulletin_kind(world)
    drawn = kind.picture

    async def _with_a_notice(facts):
        file, _ = await drawn(facts)
        return file, (notice,)

    post_queue(posting_env, kind)
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)
    listen(posting_env)
    world.picture = "drawn"
    kind.picture = _with_a_notice
    other.fails = missing_access()
    interaction = member_interaction(posting_env.bot)
    before = len(await _lines(posting_env))
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL), interaction=interaction)
    await run_queue(posting_env.bot)
    assert await stopped_job(posting_env.db_path, PRO) is not None

    await delete_by_hand(posting_env, posting_env.pro, posting_env.pro.posted[0].id)
    await heard(posting_env)
    left = standing(posting_env.pro)
    other.fails = None
    posting_env.clock.advance(minutes=10)
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([], left)
    told = "\n".join((await _lines(posting_env))[before:])
    assert told.count(TRACK_NOTICE[1]) == 1
    replied = [str(call.kwargs.get("content", call.args[0] if call.args else ""))
               for answered in (interaction.edit_original_response, interaction.followup.send)
               for call in answered.await_args_list]
    assert any(TRACK_NOTICE[1] in each for each in replied)
    assert all(each.count(TRACK_NOTICE[1]) <= 1 for each in replied)
