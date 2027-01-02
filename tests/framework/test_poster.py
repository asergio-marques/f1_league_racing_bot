"""How one post is put up and taken down (#1206): the new one before the old, the picture or its text,
the same message whatever a try met, and what became of it recorded.

The posts are the made-up bulletins of `tests/support/posts.py`. Edits are in `test_post_edits.py`,
moves in `test_post_moves.py`, and posts deleted by hand in `test_posts_deleted_by_hand.py`.
"""
from __future__ import annotations

import asyncio

import discord
import pytest

from leaguebot.framework.db.database import get_connection
from tests.framework.test_change_queue import _lines
from tests.framework.test_change_queue_controls import _buttons
from tests.support.change_queue import (
    discard_job,
    http_error,
    restart_queue,
    run_queue,
    stopped_job,
)
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    COMMAND,
    PRO,
    PRO_CHANNEL,
    Bulletins,
    asked,
    bulletin_channel,
    bulletin_kind,
    channel_row,
    no_server,
    only_a_picture,
    post_queue,
    post_rows,
    posting_env,
    row,
    save_bulletin,
    save_rows,
    set_state,
    standing,
    states,
)
from tests.support.queue_jobs import missing_access, until

RAIN = "No 1: rain (by hand)"
SUN = "No 1: sun (by hand)"
#: Words too long for one message: three messages, beginning with "No 1", b and c.
LONG = "|".join(letter * 1500 for letter in "abc")


def _too_large() -> discord.HTTPException:
    """Discord's refusal of a picture that is too big for it."""
    return http_error(status=413, text="Request entity too large", code=40005)


async def _saved(env, words: str) -> None:
    """Wait until the bulletin's *words* are saved by the started queue."""
    async def _wait() -> None:
        while True:
            async with get_connection(env.db_path) as db:
                cursor = await db.execute("SELECT 1 FROM bulletins WHERE words = ?", (words,))
                if await cursor.fetchone() is not None:
                    return
            await asyncio.sleep(0.01)

    await asyncio.wait_for(_wait(), 5)


def _kinds_of(events) -> list[str]:
    return [what for what, _channel, _message in events]


async def test_a_new_post_goes_up_before_the_old_one_comes_down(posting_env):  # noqa: F811
    """A bulletin is up and its words change. The new one is posted, mentioning the role again, and
    the old one is deleted after it; the record names the message now up."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env, role=900)
    await run_queue(posting_env.bot)
    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)

    assert _kinds_of(posting_env.events) == ["post", "post", "delete"]
    [left] = posting_env.pro.posted
    assert left.content == f"<@&900> {SUN}"
    assert [this.notifies for this in posting_env.pro.tries] == [[900], [900]]
    up = [each for each in await post_rows(posting_env) if each["state"] == "UP"]
    assert [(each["message_ids"], each["channel_id"]) for each in up] == [([left.id], PRO_CHANNEL)]


@pytest.mark.parametrize("fault", ["it cannot be drawn", "Discord refuses it",
                                   "the bot may not attach files"])
async def test_a_picture_that_fails_goes_up_as_text_in_the_same_try(posting_env, fault):  # noqa: F811
    """A bulletin has a picture, and it cannot be drawn, is too big for Discord, or the bot may not
    attach files in the channel. Its text goes up at once, under the tag the picture had; nothing is
    stuck, and one line in the log channel names the bulletin, with the reason where Discord refused
    the picture: it is too large, or the bot lacks Attach Files in that channel."""
    world = Bulletins(picture="drawn")
    if fault == "it cannot be drawn":
        world.picture = RuntimeError("no such template")
    elif fault == "Discord refuses it":
        posting_env.pro.fails = only_a_picture(_too_large())
    else:
        posting_env.pro = bulletin_channel(posting_env, PRO_CHANNEL, attach_files=False)
        posting_env.pro.fails = only_a_picture(missing_access())
    post_queue(posting_env, bulletin_kind(world))

    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)

    assert [(each.content, each.file) for each in posting_env.pro.posted] == [(RAIN, None)]
    tags = {this.nonce for this in posting_env.pro.tries}
    assert len(tags) == 1 and None not in tags
    assert await states(posting_env) == ["UP"]
    assert await stopped_job(posting_env.db_path, PRO) is None
    [line] = [line for line in await _lines(posting_env) if "the bulletin of round:3" in line]
    reasons = {"Discord refuses it": ["too large"],
               "the bot may not attach files": ["Attach Files", posting_env.pro.mention]}
    assert all(reason in line for reason in reasons.get(fault, []))


async def test_a_post_whose_picture_and_text_both_fail_is_tried_as_a_picture_again(posting_env):  # noqa: F811
    """A bulletin's picture cannot be drawn and its text is refused, the bot lacking a permission. A
    minute later both are put right, and it goes up as a picture."""
    world = Bulletins(picture=RuntimeError("no such template"))
    post_queue(posting_env, bulletin_kind(world))
    posting_env.pro.fails = missing_access()
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    assert await stopped_job(posting_env.db_path, PRO) is not None
    assert await states(posting_env) == ["WAITING"]

    world.picture, posting_env.pro.fails = "drawn", None
    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert [each.file for each in posting_env.pro.posted] == ["rain-1.png"]
    assert await states(posting_env) == ["UP"]


async def test_a_post_in_several_messages_is_recorded_replaced_and_deleted_whole(posting_env):  # noqa: F811
    """A bulletin too long for one message goes up as three, all of them recorded. A shorter one
    replaces it, and all three come down."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)
    three = [message.id for message in posting_env.pro.posted]
    assert len(three) == 3
    assert [each["message_ids"] for each in await post_rows(posting_env)] == [three]

    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [SUN]


@pytest.mark.parametrize("restarted", [
    pytest.param(False, id="the bot runs on"), pytest.param(True, id="a restart in between"),
])
async def test_where_one_part_of_a_post_is_refused_those_already_up_come_down(posting_env, restarted):  # noqa: F811
    """Discord takes two of a bulletin's three messages and refuses the third. The two come down at
    once. A minute later, the bot having run on or restarted, the whole of it goes up: three messages
    stand, all recorded. None carries the tag of one deleted, which Discord would refuse."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.fails = lambda this: no_server() if this.content.startswith("c") else None
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)
    assert standing(posting_env.pro) == []

    posting_env.pro.fails = None
    posting_env.clock.advance(minutes=1)
    if restarted:
        await restart_queue(posting_env.bot)
    await run_queue(posting_env.bot)

    assert [each[:4] for each in standing(posting_env.pro)] == ["No 1", "bbbb", "cccc"]
    [record] = await post_rows(posting_env)
    assert record["message_ids"] == [message.id for message in posting_env.pro.posted]


async def test_a_part_given_back_out_of_its_place_is_put_back_in_order(posting_env):  # noqa: F811
    """Discord takes the third message of a bulletin and its answer is lost, so the first two come
    down. A minute later the bot sends the three again and is given back the third, which stands
    above the two just sent. It sends all three again: they stand once each, in order, and are
    recorded."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    lost: list[bool] = []

    def _lose_the_third(this):
        if this.content.startswith("c") and not lost:
            lost.append(True)
            posting_env.pro.loses_the_answer = TimeoutError()

    posting_env.pro.fails = _lose_the_third
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)

    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert lost == [True]
    assert [each[:4] for each in standing(posting_env.pro)] == ["No 1", "bbbb", "cccc"]
    [record] = await post_rows(posting_env)
    assert record["message_ids"] == [message.id for message in posting_env.pro.posted]


@pytest.mark.parametrize("picture", [None, "drawn"])
async def test_a_post_discord_took_without_saying_so_is_not_posted_twice(posting_env, picture):  # noqa: F811
    """Discord posts a bulletin and its answer is lost on the way. The bot tries again a minute later
    under the same tag, and Discord gives back the message it took: one stands, and is recorded."""
    post_queue(posting_env, bulletin_kind(Bulletins(picture=picture)))
    posting_env.pro.loses_the_answer = TimeoutError()
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)

    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    [stands] = posting_env.pro.posted
    [record] = await post_rows(posting_env)
    assert (record["state"], record["message_ids"]) == ("UP", [stands.id])


@pytest.mark.parametrize("minutes, copies", [
    pytest.param(1, 1, id="back within a minute"), pytest.param(10, 2, id="back after ten"),
])
async def test_a_stop_after_posting_and_before_recording_loses_no_post(posting_env, minutes, copies):  # noqa: F811
    """The bot stops once Discord has taken a bulletin and before it is recorded. Back within a
    minute, it finds the same message by its tag, and one stands. Back after ten, Discord no longer
    knows the tag: a second copy goes up, and a line in the log channel says that one may stand."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.loses_the_answer = asyncio.CancelledError()
    await save_bulletin(posting_env)
    with pytest.raises(asyncio.CancelledError):
        await run_queue(posting_env.bot)

    posting_env.clock.advance(minutes=minutes)
    await restart_queue(posting_env.bot)
    await until(lambda: len(posting_env.pro.tries) == 2)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [RAIN] * copies
    [record] = await post_rows(posting_env)
    assert (record["state"], record["message_ids"]) == ("UP", [posting_env.pro.posted[-1].id])
    said = [line for line in await _lines(posting_env)
            if "second copy" in line and "the bulletin of round:3" in line]
    assert len(said) == copies - 1


async def test_a_change_while_a_post_is_being_sent_brings_one_more(posting_env):  # noqa: F811
    """Discord is slow to take a bulletin, and its words change twice meanwhile; both saves go
    through before Discord answers. It then goes up once more, with the last words, and the first
    comes down."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    sending = posting_env.pro.hold()
    await restart_queue(posting_env.bot)
    await save_bulletin(posting_env)
    await until(sending.entered.is_set)

    for words in ("hail", "sun"):
        await save_bulletin(posting_env, words=words)
    await _saved(posting_env, "sun")
    assert standing(posting_env.pro) == []
    sending.release.set()
    await until(lambda: standing(posting_env.pro) == [SUN])

    assert [this.content for this in posting_env.pro.tries] == [RAIN, SUN]


@pytest.mark.parametrize("stuck", [
    pytest.param(False, id="not yet tried"), pytest.param(True, id="stuck"),
])
async def test_a_post_no_longer_wanted_by_the_time_it_runs_is_not_posted(posting_env, stuck):  # noqa: F811
    """A bulletin waits to go up, or is stuck, and a save makes it unwanted. It is never posted, no
    notice of it keeps its buttons, and the bulletin after it goes up."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env)
    if stuck:
        posting_env.pro.fails = missing_access()
        await run_queue(posting_env.bot)
        posting_env.pro.fails = None

    await save_rows(posting_env, row("round:3", state="nothing"), row("round:4", words="sun"))
    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [SUN]
    assert await asked(posting_env) == []
    assert not any(_buttons(message) for message in posting_env.bot.log_channel.posted)


async def test_a_post_with_no_channel_set_waits_and_goes_up_as_soon_as_it_is_set(posting_env):  # noqa: F811
    """Pro has no bulletin channel. Its bulletin waits, with a notice naming the command that sets
    one. A save sets it, and the bulletin goes up at once, without waiting for the bot's next try."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_rows(posting_env, channel_row(PRO, None), row("round:3"))
    await run_queue(posting_env.bot)
    assert await states(posting_env) == ["WAITING"]
    [notice] = posting_env.bot.log_channel.posted
    assert COMMAND in notice.content and "bulletin channel" in notice.content

    await save_rows(posting_env, channel_row(PRO, PRO_CHANNEL))
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [RAIN]


async def test_a_discarded_post_is_recorded_and_the_one_it_would_replace_stays(posting_env):  # noqa: F811
    """A bulletin is up, and the one that would replace it is stuck. A league admin discards it: the
    old one stays up and is still recorded as up, and a later save that changes nothing on it
    brings nothing."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    posting_env.pro.fails = missing_access()
    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)

    await discard_job(posting_env.bot, lane=PRO)
    posting_env.pro.fails = None
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)

    assert await states(posting_env) == ["UP", "DISCARDED"]
    assert standing(posting_env.pro) == [RAIN]
    assert await asked(posting_env) == []


@pytest.mark.parametrize("gone", [0, 1, 2])
async def test_a_deletion_passes_over_what_is_gone_already(posting_env, gone):  # noqa: F811
    """A bulletin in three messages is to come down, and one of them is no longer there. The other
    two are deleted, nothing is stuck and the log channel says nothing."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)
    del posting_env.pro.posted[gone]

    await save_bulletin(posting_env, state="nothing")
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == []
    assert await asked(posting_env) == []
    assert await _lines(posting_env) == []


async def test_a_refused_deletion_holds_nothing_up_and_its_discard_links_to_each_message(posting_env):  # noqa: F811
    """Discord refuses to delete a bulletin that stands in three messages. The next bulletin goes up
    all the same. A league admin discards the deletion: the line names the bulletin and links to
    each of the three, and the bot does not try to delete them again."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)
    posting_env.pro.fails_delete = missing_access()

    await save_rows(posting_env, row("round:3", state="nothing"), row("round:4", words="sun"))
    await run_queue(posting_env.bot)
    assert standing(posting_env.pro)[3:] == [SUN]
    ids = [message.id for message in posting_env.pro.posted[:3]]

    await discard_job(posting_env.bot, lane=PRO)
    [line] = [line for line in await _lines(posting_env) if "| Discarded" in line]
    assert "the bulletin of round:3" in line
    assert all(f"/{PRO_CHANNEL}/{message_id}" in line for message_id in ids)
    posting_env.pro.fails_delete = None
    await save_bulletin(posting_env, "round:5")
    await run_queue(posting_env.bot)
    assert [message.id for message in posting_env.pro.posted[:3]] == ids


async def test_a_rearming_brings_back_a_discarded_post_and_none_deleted_by_hand(posting_env):  # noqa: F811
    """Round 3's bulletin was discarded and round 4's deleted by hand. One save brings back what was
    discarded of both rounds, as a re-arming does. Round 3's goes up, and round 4's does not."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.fails = missing_access()
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    await discard_job(posting_env.bot, lane=PRO)
    posting_env.pro.fails = None
    await save_bulletin(posting_env, "round:4", words="sun")
    await run_queue(posting_env.bot)
    posting_env.pro.posted.clear()
    await set_state(posting_env, "GONE", "round:4")

    await save_rows(posting_env, brings_back=["round:3", "round:4"])
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [RAIN]
    assert (await states(posting_env))[-1] == "UP"
    assert await states(posting_env, "round:4") == ["GONE"]


@pytest.mark.parametrize("then", ["retried after ten minutes", "discarded"])
async def test_a_post_whose_record_fails_is_not_left_untracked(
    posting_env, monkeypatch, then,  # noqa: F811
):
    """Discord takes a bulletin and the save recording it fails. Ten minutes on, when Discord no
    longer knows the tag, the next try takes that message down and posts again, so one stands and
    is recorded. Discarded instead, the line in the log channel names the message left standing."""
    import sqlite3

    from leaguebot.framework.stores import post_store

    post_queue(posting_env, bulletin_kind(Bulletins()))
    record = post_store.put_up

    async def _full(*_args, **_kwargs):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(post_store, "put_up", _full)
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    [first] = posting_env.pro.posted
    monkeypatch.setattr(post_store, "put_up", record)

    if then == "discarded":
        await discard_job(posting_env.bot, lane=PRO)
        assert await states(posting_env) == ["DISCARDED"]
        assert any(f"/{PRO_CHANNEL}/{first.id}" in line for line in await _lines(posting_env))
        return
    posting_env.clock.advance(minutes=10)
    await run_queue(posting_env.bot)

    [stands] = posting_env.pro.posted
    assert stands.id != first.id
    [row_] = await post_rows(posting_env)
    assert (row_["state"], row_["message_ids"]) == ("UP", [stands.id])


@pytest.mark.parametrize("met", [
    pytest.param(TimeoutError, id="its answer lost"),
    pytest.param(asyncio.CancelledError, id="the bot stopped"),
])
async def test_a_message_given_back_by_its_tag_is_not_recorded_as_showing_newer_facts(
    posting_env, met,  # noqa: F811
):
    """Discord takes a bulletin, and the bot does not learn of it. Its words change before the next
    try, a minute later, which Discord answers with the message it took. The bulletin then stands
    once, with the new words, and is recorded."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.loses_the_answer = met()
    await save_bulletin(posting_env)
    if met is asyncio.CancelledError:
        with pytest.raises(asyncio.CancelledError):
            await run_queue(posting_env.bot)
    else:
        await run_queue(posting_env.bot)

    await save_bulletin(posting_env, words="sun")
    posting_env.clock.advance(minutes=1)
    if met is asyncio.CancelledError:
        await restart_queue(posting_env.bot)
        await until(lambda: standing(posting_env.pro) == [SUN])
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [SUN]
    row_ = (await post_rows(posting_env))[-1]
    assert (row_["state"], row_["message_ids"]) == ("UP", [posting_env.pro.posted[-1].id])


@pytest.mark.parametrize("then", [
    pytest.param(TimeoutError, id="its answer lost, and unwanted by the next try"),
    pytest.param(asyncio.CancelledError, id="the bot stopped, and unwanted by the next try"),
    pytest.param(None, id="its answer lost, and discarded"),
])
async def test_a_post_which_may_stand_unrecorded_is_said_in_the_log_channel(posting_env, then):  # noqa: F811
    """Discord takes a bulletin and the bot does not learn of it. Before the next try the bulletin
    becomes unwanted, so that try sends nothing; or that try is refused and a league admin discards
    it. Either way a line in the log channel says that it may stand in the channel."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    met = then or TimeoutError
    posting_env.pro.loses_the_answer = met()
    await save_bulletin(posting_env)
    if met is asyncio.CancelledError:
        with pytest.raises(asyncio.CancelledError):
            await run_queue(posting_env.bot)
    else:
        await run_queue(posting_env.bot)

    if then is None:
        posting_env.pro.fails = missing_access()
    else:  # written straight to the database, so that no save races the next try
        async with get_connection(posting_env.db_path) as db:
            await db.execute("UPDATE bulletins SET state = 'nothing'")
            await db.commit()
    posting_env.clock.advance(minutes=1)
    if met is asyncio.CancelledError:
        await restart_queue(posting_env.bot)
        await until(lambda: any("may stand" in line for line in posting_env.bot.log_channel.sent))
    await run_queue(posting_env.bot)
    if then is None:
        await discard_job(posting_env.bot, lane=PRO)

    assert standing(posting_env.pro) == [RAIN]
    assert await asked(posting_env) == []
    [said] = [line for line in await _lines(posting_env) if "may stand" in line]
    assert f"<#{PRO_CHANNEL}>" in said


async def test_a_message_lost_in_an_outage_is_said_once_the_post_goes_up(posting_env):  # noqa: F811
    """Discord takes a bulletin and its answer is lost, and the next two tries do not reach it. The
    one after them, eleven minutes on, goes through: Discord no longer knows the tag, so two stand,
    and a line in the log channel says that it is up and that a second copy may stand."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.loses_the_answer = TimeoutError()
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    posting_env.pro.fails = TimeoutError()
    for minutes in (1, 5):
        posting_env.clock.advance(minutes=minutes)
        await run_queue(posting_env.bot)

    posting_env.pro.fails = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [RAIN, RAIN]
    [said] = [line for line in await _lines(posting_env) if "may stand" in line]
    assert "which is now up" in said and "second copy" in said and f"<#{PRO_CHANNEL}>" in said


async def test_a_message_a_shorter_post_does_not_send_again_is_said(posting_env):  # noqa: F811
    """A bulletin's picture cannot be drawn, so it goes up as text in three messages, and the
    answer for the third is lost. At the next try the picture is drawn and one message does. The
    third of the text still stands above it, and a line in the log channel says that the bulletin is
    up and that a second copy, or part of one, may stand."""
    world = Bulletins(picture=RuntimeError("no rasteriser"))
    post_queue(posting_env, bulletin_kind(world))
    lost: list[bool] = []

    def _lose_the_third(this):
        if this.content.startswith("c") and not lost:
            lost.append(True)
            posting_env.pro.loses_the_answer = TimeoutError()

    posting_env.pro.fails = _lose_the_third
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)

    world.picture = "drawn"
    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert len(standing(posting_env.pro)) == 2
    [said] = [line for line in await _lines(posting_env) if "may stand" in line]
    assert "which is now up" in said and "part of one" in said and f"<#{PRO_CHANNEL}>" in said


async def test_a_post_the_bot_stopped_on_long_ago_is_still_said_after_a_refused_try(posting_env):  # noqa: F811
    """The bot stops while sending a bulletin and is back ten minutes on. The next try is refused, and
    a league admin discards it: the line says that the bulletin may stand in the channel."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.loses_the_answer = asyncio.CancelledError()
    await save_bulletin(posting_env)
    with pytest.raises(asyncio.CancelledError):
        await run_queue(posting_env.bot)

    posting_env.clock.advance(minutes=10)
    posting_env.pro.fails = missing_access()
    await restart_queue(posting_env.bot)
    await until(lambda: len(posting_env.pro.tries) == 2)
    await run_queue(posting_env.bot)
    await discard_job(posting_env.bot, lane=PRO)

    [said] = [line for line in await _lines(posting_env) if "may stand" in line]
    assert f"<#{PRO_CHANNEL}>" in said


async def test_parts_whose_deletion_goes_unanswered_are_removed_by_the_next_try(posting_env):  # noqa: F811
    """The bot is given a part back out of its place, and its deletion of the three to send them
    again gets no answer. The next try deletes them first, and the three stand once each."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    lost: list[bool] = []

    def _lose_the_third(this):
        if this.content.startswith("c") and not lost:
            lost.append(True)
            posting_env.pro.loses_the_answer = TimeoutError()

    posting_env.pro.fails = _lose_the_third
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)

    posting_env.pro.fails_delete = TimeoutError()
    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)
    posting_env.pro.fails_delete = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert [each[:4] for each in standing(posting_env.pro)] == ["No 1", "bbbb", "cccc"]
    [record] = await post_rows(posting_env)
    assert record["message_ids"] == [message.id for message in posting_env.pro.posted]


@pytest.mark.parametrize("fault", ["refused", "timed out"])
async def test_a_try_that_never_connected_leaves_nothing_in_doubt(posting_env, fault):  # noqa: F811
    """The internet is down as a bulletin falls due: three tries cannot connect to Discord, and its
    words change meanwhile. The next try goes through: one message stands, recorded with the new
    words, nothing says that another may stand, and nothing is posted again."""
    import aiohttp
    from aiohttp.client_reqrep import ConnectionKey

    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.fails = (
        aiohttp.ClientConnectorError(
            ConnectionKey("discord.com", 443, True, True, None, None, None, None),
            OSError(111, "Connection refused"))
        if fault == "refused"
        else aiohttp.ConnectionTimeoutError("Connection timeout to host discord.com")
    )
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    for minutes in (1, 5):
        posting_env.clock.advance(minutes=minutes)
        await run_queue(posting_env.bot)
    assert len(posting_env.pro.tries) == 3

    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    posting_env.pro.fails = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [SUN]
    assert [line for line in await _lines(posting_env) if "may stand" in line] == []
    [record] = await post_rows(posting_env)
    assert (record["state"], record["facts"]["words"]) == ("UP", "sun")


@pytest.mark.parametrize("ending", [
    "discarded", "no longer needed", "posted later", "posted later as text",
    "an edit no longer needed",
])
async def test_the_notices_of_a_picture_that_did_not_go_up_are_told_once(posting_env, ending):  # noqa: F811
    """A bulletin's picture is drawn with a notice, and Discord refuses both it and its text, for a
    new post or for an edit of one that is up. It is then discarded, or no longer needed, or goes
    up at a later try, as a picture or as text. The notice is told once in the log channel, and
    once in the reply of the command that asked for the post."""
    from leaguebot.framework.models.change import NoticeBlock
    from tests.support.change_queue import member_interaction
    from tests.support.drawn_notices import TRACK_NOTICE, logged_block

    notice = NoticeBlock(logged_block("bulletin of round 3", TRACK_NOTICE))
    world = Bulletins(picture="drawn")
    kind = bulletin_kind(world)
    drawn = kind.picture

    async def _with_a_notice(facts):
        file, _ = await drawn(facts)
        return file, (notice,)

    kind.picture = _with_a_notice
    post_queue(posting_env, kind)
    interaction = member_interaction(posting_env.bot)
    edit = ending == "an edit no longer needed"
    if edit:
        await save_bulletin(posting_env)
        await run_queue(posting_env.bot)
        posting_env.pro.fails_edit = posting_env.pro.fails = missing_access()
        await save_bulletin(posting_env, number=2, interaction=interaction)
    else:
        posting_env.pro.fails = missing_access()
        await save_bulletin(posting_env, interaction=interaction)
    await run_queue(posting_env.bot)
    assert await stopped_job(posting_env.db_path, PRO) is not None
    before = len(await _lines(posting_env))

    posting_env.pro.fails = posting_env.pro.fails_edit = None
    if ending == "discarded":
        await discard_job(posting_env.bot, lane=PRO)
    else:
        if ending.endswith("no longer needed"):
            await save_bulletin(posting_env, state="nothing")
        elif ending == "posted later as text":
            kind.picture = drawn
            world.picture = RuntimeError("no such template")
        await run_queue(posting_env.bot)
        posting_env.clock.advance(minutes=10)
        await run_queue(posting_env.bot)

    assert await stopped_job(posting_env.db_path, PRO) is None
    told = "\n".join((await _lines(posting_env))[before:])
    assert told.count(TRACK_NOTICE[1]) == 1
    replied = [str(call.kwargs.get("content", call.args[0] if call.args else ""))
               for sent in (interaction.edit_original_response, interaction.followup.send)
               for call in sent.await_args_list]
    assert any(TRACK_NOTICE[1] in each for each in replied)
    assert all(each.count(TRACK_NOTICE[1]) <= 1 for each in replied)


@pytest.mark.parametrize("sent", ["a new post", "an edit"])
async def test_the_notices_of_a_picture_whose_record_fails_are_told_once(
    posting_env, monkeypatch, sent,  # noqa: F811
):
    """Discord takes a bulletin's picture, drawn with a notice, and the save recording it fails. A
    new post is then discarded by a league admin; an edit of a post that is up, which cannot be
    discarded, becomes no longer needed. Either way the notice is told once in the log channel, and
    once in the reply of the command that asked for the post."""
    import sqlite3

    from leaguebot.framework.models.change import NoticeBlock
    from leaguebot.framework.stores import post_store
    from tests.support.change_queue import member_interaction
    from tests.support.drawn_notices import TRACK_NOTICE, logged_block
    from tests.support.queue_jobs import busy_database

    notice = NoticeBlock(logged_block("bulletin of round 3", TRACK_NOTICE))
    kind = bulletin_kind(Bulletins(picture="drawn"))
    drawn = kind.picture

    async def _with_a_notice(facts):
        file, _ = await drawn(facts)
        return file, (notice,)

    async def _full(*_args, **_kwargs):
        if sent == "an edit":
            raise busy_database()
        raise sqlite3.OperationalError("database or disk is full")

    kind.picture = _with_a_notice
    post_queue(posting_env, kind)
    if sent == "an edit":
        await save_bulletin(posting_env)
        await run_queue(posting_env.bot)
    monkeypatch.setattr(post_store, "shows" if sent == "an edit" else "put_up", _full)
    interaction = member_interaction(posting_env.bot)
    before = len(await _lines(posting_env))
    await save_bulletin(
        posting_env, interaction=interaction, **({"number": 2} if sent == "an edit" else {}))
    await run_queue(posting_env.bot)
    assert await stopped_job(posting_env.db_path, PRO) is not None

    if sent == "a new post":
        await discard_job(posting_env.bot, lane=PRO)
    else:
        await save_bulletin(posting_env, state="nothing")
        await run_queue(posting_env.bot)
        posting_env.clock.advance(minutes=1)
        await run_queue(posting_env.bot)
        assert await stopped_job(posting_env.db_path, PRO) is None

    told = "\n".join((await _lines(posting_env))[before:])
    assert told.count(TRACK_NOTICE[1]) == 1
    replied = [str(call.kwargs.get("content", call.args[0] if call.args else ""))
               for answered in (interaction.edit_original_response, interaction.followup.send)
               for call in answered.await_args_list]
    assert any(TRACK_NOTICE[1] in each for each in replied)
    assert all(each.count(TRACK_NOTICE[1]) <= 1 for each in replied)


@pytest.mark.parametrize("goes_up", ["as a picture", "as text"])
async def test_the_line_of_a_picture_s_notices_opens_with_the_member_and_the_post(
    posting_env, goes_up,  # noqa: F811
):
    """A bulletin's picture is drawn with a notice, and goes up, or cannot be drawn after all and the
    text goes up. The one log line with the notice opens with the member who asked and what was being
    posted, and holds the notice as the drawing gave it. The line about the text ends in one full
    stop."""
    from leaguebot.framework.models.change import NoticeBlock
    from tests.support.change_queue import member_interaction
    from tests.support.drawn_notices import TRACK_NOTICE, logged_block

    block = logged_block("bulletin of round 3", TRACK_NOTICE)
    kind = bulletin_kind(Bulletins(picture="drawn"))
    drawn = kind.picture

    async def _with_a_notice(facts):
        file, _ = await drawn(facts)
        if goes_up == "as text":
            return None, (NoticeBlock(block), "The template could not be read.")
        return file, (NoticeBlock(block),)

    kind.picture = _with_a_notice
    post_queue(posting_env, kind)
    await save_bulletin(posting_env, interaction=member_interaction(posting_env.bot))
    await run_queue(posting_env.bot)

    lines = await _lines(posting_env)
    [line] = [each for each in lines if TRACK_NOTICE[1] in each]
    member, what, told = line.split(" | ", 2)
    assert "<@" in member and what == "posting the bulletin of round:3" and told == block
    as_text = [each for each in lines if "went up as text" in each]
    assert len(as_text) == (goes_up == "as text")
    assert all(each.endswith("could not be read.") for each in as_text)
