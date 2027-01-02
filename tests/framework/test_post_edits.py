"""A post edited in place (#1206): where a fact it shows needs no new post, the message that is up
changes, nobody is notified, and nothing that is down comes back.

The posts are the made-up bulletins of `tests/support/posts.py`, whose number needs an edit and whose
words need a new post. Which facts ask for an edit is in `test_comparer.py`.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from leaguebot.core.services.upkeep import backup_service
from leaguebot.core.services.upkeep.pack_service import pack
from leaguebot.framework.db.database import get_connection
from tests.framework.test_change_queue import _lines
from tests.support.change_queue import discard_job, http_error, run_queue, stopped_job
from tests.support.connections import close_lent_connections
from tests.support.pack_hook import pack_hook
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    NOW,
    PRO,
    Bulletins,
    asked,
    bulletin_kind,
    delete_by_hand,
    only_a_swapped_picture,
    post_queue,
    post_rows,
    posting_env,
    save_bulletin,
    standing,
    start_again,
    states,
)
from tests.support.queue_jobs import missing_access


#: Words too long for one message: three messages, beginning with "No 1", b and c.
LONG = "|".join(letter * 1500 for letter in "abc")


def _shown(channel) -> list[tuple[str, str | None]]:
    """What each message standing in *channel* says, and the name of its picture."""
    return [(each.content, each.file) for each in channel.posted]


async def _up(env, world: Bulletins, **columns) -> None:
    """Have round 3's bulletin up, in Pro's channel."""
    post_queue(env, bulletin_kind(world))
    await save_bulletin(env, **columns)
    await run_queue(env.bot)
    assert await states(env) == ["UP"]


async def test_a_changed_number_changes_the_message_that_is_up(posting_env):  # noqa: F811
    """A bulletin is up, mentioning its role. Its number changes twice, in two saves close together.
    The same message is edited once, to the last number; nothing is posted, so nobody is notified."""
    await _up(posting_env, Bulletins(), role=900)
    [before] = posting_env.pro.posted

    await save_bulletin(posting_env, number=4)
    await save_bulletin(posting_env, number=5)
    await run_queue(posting_env.bot)

    assert posting_env.events[1:] == [("edit", posting_env.pro.id, before.id)]
    assert standing(posting_env.pro) == ["<@&900> No 5: rain (by hand)"]
    [record] = await post_rows(posting_env)
    assert (record["state"], record["message_ids"]) == ("UP", [before.id])


async def test_an_edit_no_longer_needed_by_the_time_it_runs_is_not_made(posting_env):  # noqa: F811
    """A bulletin's number changes, and changes back before the edit is made. Nothing is edited."""
    await _up(posting_env, Bulletins())

    await save_bulletin(posting_env, number=4)
    await save_bulletin(posting_env, number=1)
    await run_queue(posting_env.bot)

    assert posting_env.pro.edit_tries == 0
    assert await asked(posting_env) == []


async def test_a_stuck_edit_gives_way_to_a_new_post(posting_env):  # noqa: F811
    """A bulletin's edit is stuck for a permission, and then its words change. The new one goes up
    with the new number, the old one comes down, and the edit is not tried again."""
    await _up(posting_env, Bulletins())
    posting_env.pro.fails_edit = missing_access()
    await save_bulletin(posting_env, number=4)
    await run_queue(posting_env.bot)
    tried = posting_env.pro.edit_tries
    assert tried

    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == ["No 4: sun (by hand)"]
    assert posting_env.pro.edit_tries == tried
    assert await asked(posting_env) == []


async def test_an_edit_never_brings_a_post_back(posting_env):  # noqa: F811
    """Somebody deletes a bulletin while the bot is off, so the bot finds out only as it goes to edit
    its number. Nothing is posted and nothing is stuck. The bulletin is recorded as gone, and one line
    in the log channel says so."""
    await _up(posting_env, Bulletins())
    await delete_by_hand(posting_env, posting_env.pro, posting_env.pro.posted[0].id)

    await save_bulletin(posting_env, number=4)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == []
    assert await states(posting_env) == ["GONE"]
    assert await asked(posting_env) == []
    assert len([line for line in await _lines(posting_env) if "the bulletin of round:3" in line]) == 1


async def test_a_post_left_up_by_a_discarded_replacement_is_still_edited(posting_env):  # noqa: F811
    """A bulletin is up with the words "rain". Its words become "sun", Discord refuses the new one,
    and a league admin discards it. Its number then changes. The message that is up is edited to show
    the new number with its own words, so nobody is notified, and "sun" is not asked for again."""
    await _up(posting_env, Bulletins(), role=900)
    [message] = posting_env.pro.posted
    posting_env.pro.fails = missing_access()
    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    await discard_job(posting_env.bot, lane=PRO)
    posting_env.pro.fails = None
    tried, done = len(posting_env.pro.tries), len(posting_env.events)

    await save_bulletin(posting_env, number=4)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == ["<@&900> No 4: rain (by hand)"]
    assert posting_env.events[done:] == [("edit", posting_env.pro.id, message.id)]
    assert len(posting_env.pro.tries) == tried
    assert await asked(posting_env) == []


async def test_a_discard_brings_the_edit_it_held_back_with_no_other_save(
    posting_env,  # noqa: F811
):
    """A bulletin is up with the words "rain". Its words become "sun" and Discord refuses the new
    one; its number then changes while that post is stuck. A league admin discards it, and nothing
    else is saved. The message that is up is edited to the new number at once."""
    await _up(posting_env, Bulletins(), role=900)
    [message] = posting_env.pro.posted
    posting_env.pro.fails = missing_access()
    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    await save_bulletin(posting_env, number=4)
    await run_queue(posting_env.bot)
    posting_env.pro.fails = None
    done = len(posting_env.events)

    await discard_job(posting_env.bot, lane=PRO)

    assert standing(posting_env.pro) == ["<@&900> No 4: rain (by hand)"]
    assert posting_env.events[done:] == [("edit", posting_env.pro.id, message.id)]
    assert await asked(posting_env) == []


@pytest.mark.parametrize("words", ["rain", LONG], ids=["a text of one message", "a text of three"])
@pytest.mark.parametrize("fault", ["it cannot be drawn", "Discord refuses it"])
async def test_an_edit_swaps_a_picture_turns_it_into_text_and_back(posting_env, words, fault):  # noqa: F811
    """A bulletin is up as a picture. Its number changes three times: the picture is swapped; then no
    picture can be had, and the whole text takes its place in the same try; then the picture is back,
    alone. Each time the record names exactly the messages that stand, and nobody is notified."""
    world = Bulletins(picture="drawn")
    await _up(posting_env, world, role=900, words=words)
    sent = len(posting_env.pro.tries)

    async def _edited_to(number: int) -> list[tuple[str, str | None]]:
        await save_bulletin(posting_env, number=number)
        await run_queue(posting_env.bot)
        [record] = await post_rows(posting_env)
        assert record["message_ids"] == [each.id for each in posting_env.pro.posted]
        assert await asked(posting_env) == []
        return _shown(posting_env.pro)

    assert await _edited_to(2) == [("<@&900> No 2", f"{words}-2.png")]

    if fault == "it cannot be drawn":
        world.picture = RuntimeError("no such template")
    else:
        posting_env.pro.fails_edit = only_a_swapped_picture(
            http_error(status=413, text="Request entity too large", code=40005))
    first, *others = words.split("|")
    assert await _edited_to(3) == [
        (f"<@&900> No 3: {first} (by hand)", None), *((each, None) for each in others)]

    world.picture, posting_env.pro.fails_edit = "drawn", None
    assert await _edited_to(4) == [("<@&900> No 4", f"{words}-4.png")]
    assert [this.notifies for this in posting_env.pro.tries[sent:]] == [[]] * len(others)


async def test_an_edit_stuck_on_a_bug_does_not_block_a_pack_which_ends_it(posting_env):  # noqa: F811
    """A bulletin's edit fails on a bug, is tried once more, and waits for Retry. Its season is over,
    and the league packs the bot: the pack goes through, the record of every post goes, and the edit
    is never tried again, a restart included."""
    await _up(posting_env, Bulletins())
    await _stuck_on_a_bug(posting_env)
    tried = posting_env.pro.edit_tries
    async with get_connection(posting_env.db_path) as db:  # a season that is over asks for nothing
        await db.execute("UPDATE bulletins SET state = 'leave'")
        await db.commit()

    await pack(posting_env.db_path, MagicMock(cancel_all=MagicMock(return_value=0)),
               bot_packed=pack_hook(), actor_id=1, actor_name="Admin", now=NOW)
    assert await asked(posting_env) == []
    assert await post_rows(posting_env) == []
    posting_env.clock.advance(minutes=5)
    await start_again(posting_env)

    assert posting_env.pro.edit_tries == tried


async def test_an_edit_stuck_on_a_bug_is_made_once_a_state_saved_meanwhile_is_restored(  # noqa: F811
        posting_env, tmp_path):
    """A bulletin's edit is stuck on a bug as the league's state is saved. With the bug gone, that
    state is restored, whose queue is empty: the first comparison of the new start makes the edit."""
    await _up(posting_env, Bulletins())
    await _stuck_on_a_bug(posting_env)
    scheduler = str(tmp_path / "jobs.db")
    backup_service.save(posting_env.db_path, scheduler)
    backup_service.stage_restore(posting_env.db_path, scheduler)
    close_lent_connections()
    backup_service.apply_staged_restore(posting_env.db_path, scheduler)
    assert await asked(posting_env) == []

    posting_env.pro.fails_edit = None
    await start_again(posting_env)

    assert standing(posting_env.pro) == ["No 4: rain (by hand)"]
    assert await states(posting_env) == ["UP"]


async def _stuck_on_a_bug(env) -> None:
    """Change the number of round 3's bulletin, and have its edit fail on a bug at both its tries."""
    env.pro.fails_edit = RuntimeError("a fault in the edit")
    await save_bulletin(env, number=4)
    await run_queue(env.bot)
    env.clock.advance(minutes=1)
    await run_queue(env.bot)
    assert await asked(env) == [("edit", "round:3")]
    assert await stopped_job(env.db_path, PRO) is not None


async def test_a_message_an_edit_adds_is_not_sent_twice_where_its_answer_is_lost(
    posting_env,  # noqa: F811
):
    """A bulletin's picture cannot be drawn at an edit, so it becomes text in three messages.
    Discord takes the second of the two added and its answer is lost. A minute later the edit is
    made again: three messages stand, and no stray copy."""
    world = Bulletins(picture="drawn")
    post_queue(posting_env, bulletin_kind(world))
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)
    world.picture = RuntimeError("no rasteriser")
    lost: list[bool] = []

    def _lose_the_third(this):
        if this.content.startswith("c") and not lost:
            lost.append(True)
            posting_env.pro.loses_the_answer = TimeoutError()

    posting_env.pro.fails = _lose_the_third
    await save_bulletin(posting_env, words=LONG, number=2)
    await run_queue(posting_env.bot)

    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert lost == [True]
    assert sorted(each[:4] for each in standing(posting_env.pro)) == ["No 2", "bbbb", "cccc"]
    [record] = await post_rows(posting_env)
    assert sorted(record["message_ids"]) == sorted(each.id for each in posting_env.pro.posted)


async def test_a_message_an_edit_adds_out_of_its_place_is_put_back_in_order(
    posting_env,  # noqa: F811
):
    """A bulletin's picture cannot be drawn at an edit, so it becomes text in three messages.
    Discord takes the second of the two added and its answer is lost. A minute later the edit is
    made again and the bot is given that message back above the one it has just added before it: it
    adds both again, and the three stand once each, in order."""
    world = Bulletins(picture="drawn")
    post_queue(posting_env, bulletin_kind(world))
    await save_bulletin(posting_env, words=LONG)
    await run_queue(posting_env.bot)
    world.picture = RuntimeError("no rasteriser")
    lost: list[bool] = []

    def _lose_the_third(this):
        if this.content.startswith("c") and not lost:
            lost.append(True)
            posting_env.pro.loses_the_answer = TimeoutError()

    posting_env.pro.fails = _lose_the_third
    await save_bulletin(posting_env, words=LONG, number=2)
    await run_queue(posting_env.bot)

    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert lost == [True]
    assert [each[:4] for each in standing(posting_env.pro)] == ["No 2", "bbbb", "cccc"]
    [record] = await post_rows(posting_env)
    assert record["message_ids"] == [message.id for message in posting_env.pro.posted]


@pytest.mark.parametrize("deleted", [
    pytest.param(True, id="its message deleted by hand"),
    pytest.param(False, id="the edit refused"),
])
async def test_a_message_an_edit_added_and_could_not_delete_is_removed_by_the_next_try(
    posting_env, deleted,  # noqa: F811
):
    """A bulletin's picture cannot be drawn at an edit, so it becomes text in three messages: two
    are added, the edit of the one that was up then fails, and Discord refuses to delete the two.
    Once it allows it, the next try deletes them before anything else. Where the first message had
    been deleted by hand the post is then recorded as gone and nothing is left; else it stands in
    three messages, once each."""
    world = Bulletins(picture="drawn")
    await _up(posting_env, world, words=LONG)
    world.picture = RuntimeError("no rasteriser")
    if deleted:
        posting_env.pro.posted.clear()
    else:
        posting_env.pro.fails_edit = missing_access()
    posting_env.pro.fails_delete = missing_access()
    await save_bulletin(posting_env, words=LONG, number=2)
    await run_queue(posting_env.bot)
    assert await states(posting_env) == ["UP"]
    assert await stopped_job(posting_env.db_path, PRO) is not None
    assert await asked(posting_env) == [("edit", "round:3")]

    posting_env.pro.fails_edit = posting_env.pro.fails_delete = None
    posting_env.clock.advance(minutes=10)
    await run_queue(posting_env.bot)

    assert await asked(posting_env) == []
    assert await states(posting_env) == (["GONE"] if deleted else ["UP"])
    assert [each[:4] for each in standing(posting_env.pro)] == (
        [] if deleted else ["No 2", "bbbb", "cccc"])
    [record] = await post_rows(posting_env)
    assert record["message_ids"] == [each.id for each in posting_env.pro.posted]
