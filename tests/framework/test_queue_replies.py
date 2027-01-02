"""What the reply of a save says of the post that follows it (#1206): saved and being posted, then
posted, or why it is not up.

The jobs are the made-up ones of `tests/support/queue_jobs.py`, on a database built by the
migrations, and where the posts are those that comparing asks for, the bulletins of
`tests/support/posts.py`. The reply of a save that fails or is refused is in `test_queue_saves.py`, and what the
log channel says of a stuck post in `test_stop_notice.py`.
"""
from __future__ import annotations

from typing import Any

import pytest

from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    _lines,
    _queue,
    env,
)
from tests.framework.test_compare_in_the_save import _old_command
from tests.support.change_queue import (
    discard_job,
    member_interaction,
    restart_queue,
    run_queue,
    stopped_job,
    updated_reply,
)
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    WHAT,
    Bulletins,
    bulletin_kind,
    post_queue,
    posting_env,
    save_bulletin,
)
from tests.support.queue_jobs import (
    World,
    ask_job,
    missing_access,
    post_channel,
    post_kind,
    save_kind,
    until,
)

PRO = "division:1"
CHANNEL = 601
CALENDAR = "the calendar"
LINEUP = "the lineup"

POSTING = "Saved. Posting the calendar…"
POSTED = "✅ Saved, and the calendar is posted."
#: What the line of a post that waits behind the stuck calendar says, with the calendar's job.
WAITING = ("⚠️ Saved. {called} is waiting behind another post that's stuck. See the notice of job "
           "#{job} in the log channel.")


def _reads(interaction: Any) -> str:
    """What the member's reply reads now: its last update, each of these replies being one line."""
    return updated_reply(interaction).rpartition("\n")[2]


def _whole(interaction: Any) -> list[str]:
    """Every line of the member's reply as it reads now."""
    update = interaction.edit_original_response.await_args_list[-1]
    return str(update.kwargs["content"]).split("\n")


async def _save(env, name: str, *posts: str) -> Any:
    """A member's save *name* in Pro's queue, which asks for *posts*, the calendar where none is
    given; gives their interaction."""
    interaction = member_interaction(env.bot)
    await ask_job(env, "save", name, queue=PRO, interaction=interaction,
                  posts=list(posts or (CALENDAR,)), channel=CHANNEL)
    return interaction


#: A reply of a command's own too long for one message.
LONG_WORDS = "\n".join(f"line {number} of the command's own words" for number in range(120))


def _long_command() -> Any:
    """`_old_command`, its reply `LONG_WORDS`."""
    from dataclasses import replace

    return replace(_old_command("a save", None), outcome=lambda _ctx: LONG_WORDS)


async def test_the_reply_says_saved_while_the_post_goes_up_and_posted_once_it_is(env):
    """A member moves a round, and the calendar is posted after the save. While Discord takes it
    the reply says it is saved and the calendar is being posted; then, that it is posted."""
    world = World()
    sending = world.hold(CALENDAR)
    _queue(env, save_kind(world), post_kind(world))
    await restart_queue(env.bot)

    interaction = await _save(env, "move")
    await until(sending.entered.is_set)
    await until(lambda: _reads(interaction) == POSTING)

    sending.release.set()
    await until(lambda: _reads(interaction) == POSTED)


@pytest.mark.parametrize("error, after_one_try, opens, names, ends", [
    pytest.param(missing_access(), None, "⚠️ Saved, but the calendar isn't up: ", f"<#{CHANNEL}>",
                 "It will go up once that's fixed.", id="for the league to fix"),
    pytest.param(ConnectionResetError(104, "Connection reset by peer"), POSTING,
                 "⚠️ Saved, but the calendar isn't up yet: ", "Discord could not be reached",
                 "I'll keep trying.", id="temporary"),
    pytest.param(RuntimeError("boom"), None, "⚠️ Saved, but the calendar isn't up: ",
                 "the bot hit an internal fault",
                 "A league manager can press Retry on its notice in the log channel.",
                 id="the bot's own fault"),
])
async def test_the_reply_says_why_the_post_is_not_up_as_its_notice_appears(
    env, error, after_one_try, opens, names, ends,
):
    """A member's save goes through, and the calendar after it fails: the bot may not post in its
    channel, Discord cannot be reached, or the bot has a bug. The reply says so when the notice goes
    up, which for a temporary fault is at the second try; until then it says the calendar is being
    posted. Once it goes up, the same reply says it is posted."""
    world = World(fails={CALENDAR: error})
    post_channel(env, CHANNEL, view_channel=True)
    _queue(env, save_kind(world), post_kind(world))
    interaction = await _save(env, "move")
    await run_queue(env.bot)

    if after_one_try is not None:
        assert _reads(interaction) == after_one_try
        env.clock.advance(minutes=1)
        await run_queue(env.bot)
    reply = _reads(interaction)
    assert reply.startswith(opens) and names in reply and reply.endswith(ends)

    world.fails.clear()
    post_channel(env, CHANNEL, view_channel=True, send_messages=True)
    env.clock.advance(minutes=5)
    await run_queue(env.bot)
    assert _reads(interaction) == POSTED


async def test_two_saves_that_wait_for_one_post_are_both_told_of_it(env):
    """A member's save leaves the calendar stuck. A second save needs the same calendar: it is not
    added again, and its reply says the calendar is not up, as the first one's does. Once it goes
    up, a single time, both replies say so."""
    world = World(fails={CALENDAR: missing_access()})
    _queue(env, save_kind(world), post_kind(world))
    first = await _save(env, "move")
    await run_queue(env.bot)
    second = await _save(env, "another move")
    await run_queue(env.bot)
    assert _reads(first).startswith("⚠️ Saved, but the calendar isn't up: ")
    assert _reads(second) == _reads(first)

    world.fails.clear()
    env.clock.advance(minutes=1)
    await run_queue(env.bot)

    assert world.done == ["move", "another move", CALENDAR]
    assert _reads(first) == _reads(second) == POSTED


@pytest.mark.parametrize("ends, says", [
    pytest.param("discarded", "⚠️ Saved, but the calendar was discarded, so it was not posted.",
                 id="discarded"),
    pytest.param("unneeded", "✅ Saved. The calendar is no longer needed, so it was not posted.",
                 id="no longer needed"),
])
async def test_the_reply_no_longer_promises_a_post_that_will_not_go_up(env, ends, says):
    """A member's save leaves the calendar stuck, and its reply says it will go up. A league admin
    then discards it, or it is no longer needed: the reply says that instead."""
    world = World(fails={CALENDAR: missing_access()})
    _queue(env, save_kind(world), post_kind(world))
    interaction = await _save(env, "move")
    await run_queue(env.bot)
    assert _reads(interaction).endswith("It will go up once that's fixed.")

    if ends == "discarded":
        await discard_job(env.bot, lane=PRO)
    else:
        world.unneeded.add(CALENDAR)
        env.clock.advance(minutes=1)
        await run_queue(env.bot)

    assert _reads(interaction) == says


@pytest.mark.parametrize("restarted", [
    pytest.param(False, id="fourteen minutes on"), pytest.param(True, id="after a restart"),
])
async def test_a_post_that_goes_up_too_late_for_the_reply_is_told_in_the_log_channel_alone(
    env, restarted,
):
    """A member's save leaves the calendar stuck. It goes up fifteen minutes later, or after the bot
    restarts: the reply is not updated again, and the log channel says the calendar went through."""
    world = World(fails={CALENDAR: missing_access()})
    _queue(env, save_kind(world), post_kind(world))
    interaction = await _save(env, "move")
    await run_queue(env.bot)
    told = updated_reply(interaction)
    assert told

    world.fails.clear()
    if restarted:
        await restart_queue(env.bot)
    else:
        env.clock.advance(minutes=15)
    await run_queue(env.bot)

    assert world.done == ["move", CALENDAR]
    assert updated_reply(interaction) == told
    assert any(line.startswith("✅") and CALENDAR in line for line in await _lines(env))


@pytest.mark.parametrize("error, goes", [
    pytest.param(missing_access(), "up", id="stuck already, then put right"),
    pytest.param(ConnectionResetError(104, "Connection reset by peer"), "up",
                 id="its notice comes later, then it goes up"),
    pytest.param(missing_access(), "discarded", id="stuck already, then discarded"),
])
async def test_the_reply_says_its_post_waits_behind_a_stuck_one_and_changes_once_it_is_up(
    env, error, goes,
):
    """Pro's calendar fails, for a missing permission or because Discord cannot be reached. Another
    member's save asks for Pro's lineup, which waits behind it. Their reply says so, naming the
    calendar's job, once that job has its notice: at once for the permission, and for the network
    only at the second try, the reply saying until then that the lineup is being posted. Once the
    calendar goes up or is discarded, the lineup goes up and the same reply says so."""
    world = World(fails={CALENDAR: error})
    _queue(env, save_kind(world), post_kind(world))
    await _save(env, "move")
    await run_queue(env.bot)

    interaction = await _save(env, "another driver", LINEUP)
    await run_queue(env.bot)
    if isinstance(error, ConnectionResetError):
        assert _reads(interaction) == "Saved. Posting the lineup…"
        env.clock.advance(minutes=1)
        await run_queue(env.bot)
    calendar = await stopped_job(env.db_path, PRO)
    assert _whole(interaction) == [WAITING.format(called="The lineup", job=calendar["id"])]

    if goes == "discarded":
        await discard_job(env.bot, lane=PRO)
    else:
        world.fails.clear()
        env.clock.advance(minutes=5)
    await run_queue(env.bot)
    assert _whole(interaction) == ["✅ Saved, and the lineup is posted."]


@pytest.mark.parametrize("posts, posting, posted", [
    pytest.param(3, "Saved. Posting sheet 1, sheet 2 and sheet 3…",
                 "✅ Saved, and sheet 1, sheet 2 and sheet 3 are posted.", id="three are named"),
    pytest.param(6, "Saved. Posting 6 posts…", "✅ Saved, and all 6 posts are up.",
                 id="six are counted"),
])
async def test_a_reply_names_up_to_three_posts_and_counts_more(env, posts, posting, posted):
    """A member's save is followed by three posts, or by six. While the first is being sent the
    reply names the three, and only counts the six; once all are up, likewise."""
    world = World()
    sending = world.hold("sheet 1")
    _queue(env, save_kind(world), post_kind(world))
    await restart_queue(env.bot)

    interaction = await _save(env, "move", *(f"sheet {n}" for n in range(1, posts + 1)))
    await until(sending.entered.is_set)
    await until(lambda: _reads(interaction) == posting)

    sending.release.set()
    await until(lambda: _reads(interaction) == posted)


@pytest.mark.parametrize("posts, last", [
    pytest.param(3, None, id="three"), pytest.param(6, "and 3 more, in the log channel", id="six"),
])
async def test_each_post_that_is_not_up_has_a_line_of_its_own_up_to_three(env, posts, last):
    """A member's save is followed by three posts, or by six, and the bot may not post in their
    channel. The first is stuck and the others wait behind it. The reply gives each of the first
    three its line, the first saying why it isn't up and the others that they wait, and counts
    the rest in one more."""
    world = World(fails={"sheet 1": missing_access()})
    _queue(env, save_kind(world), post_kind(world))

    interaction = await _save(env, "move", *(f"sheet {n}" for n in range(1, posts + 1)))
    await run_queue(env.bot)

    job = (await stopped_job(env.db_path, PRO))["id"]
    first, *others = _whole(interaction)
    assert first.startswith("⚠️ Saved, but sheet 1 isn't up: ")
    assert others == [WAITING.format(called=f"Sheet {n}", job=job) for n in (2, 3)] + (
        [last] if last else [])


async def test_a_save_s_reply_speaks_of_the_post_that_comparing_asked_for(posting_env):  # noqa: F811
    """A member's save changes what a bulletin shows and asks for no post itself: comparing does.
    The reply says that the bulletin is being posted while Discord takes it, then that it is."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    sending = posting_env.pro.hold()
    await restart_queue(posting_env.bot)
    interaction = member_interaction(posting_env.bot)

    await save_bulletin(posting_env, interaction=interaction)
    await until(sending.entered.is_set)
    await until(lambda: _reads(interaction) == "Saved. Posting the bulletin of round:3…")

    sending.release.set()
    await until(lambda: _reads(interaction) == "✅ Saved, and the bulletin of round:3 is posted.")


@pytest.mark.parametrize("columns, left", [
    pytest.param({"state": "nothing"}, [], id="deleted"),
    pytest.param({"number": 2}, ["No 2: rain (by hand)"], id="edited"),
])
async def test_a_save_s_reply_speaks_of_no_posting_where_nothing_is_posted(
    posting_env, columns, left,  # noqa: F811
):
    """A bulletin is up. A member's save makes it unwanted, or changes only its number, so that the
    bot deletes or edits it. The reply says nothing of a posting."""
    from tests.support.posts import standing

    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    interaction = member_interaction(posting_env.bot)

    await save_bulletin(posting_env, interaction=interaction, **columns)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == left
    told = [*interaction.response.send_message.await_args_list,
            *interaction.edit_original_response.await_args_list]
    assert told
    assert not [each for each in told if "Posting" in str(each) or "posted" in str(each)]


async def test_a_command_s_own_reply_stays_above_the_line_about_its_posts(posting_env):  # noqa: F811
    """One of today's commands, with words of its own for its reply, adds a bulletin while the bot
    may not post in the channel. Its reply keeps those words, and beneath them and an empty line says
    that the bulletin isn't up and, once it goes up, that it is posted, the line before it gone."""
    post_queue(posting_env, bulletin_kind(Bulletins()), types=[_old_command("a save", None)])
    posting_env.pro.fails = missing_access()
    interaction = member_interaction(posting_env.bot)

    await posting_env.bot.change_queue.ask("old", {}, what=WHAT, interaction=interaction)
    await run_queue(posting_env.bot)
    own, between, beneath = _whole(interaction)
    assert (own, between) == ("✅ Done.", "")
    assert "the bulletin of round:3 isn't up" in beneath

    posting_env.pro.fails = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)
    own, between, beneath = _whole(interaction)
    assert (own, between) == ("✅ Done.", "")
    assert "bulletin of round:3 is posted" in beneath


@pytest.mark.parametrize("sent", ["a new post", "a move"])
async def test_a_save_made_while_a_post_is_being_sent_is_told_that_it_is_posted(
    posting_env, sent,  # noqa: F811
):
    """Discord is slow over a bulletin, posted for the first time or moved to another channel.
    Another member saves something else meanwhile. Their reply says that the bulletin is being
    posted, then that it is, and never that it is no longer needed. It stands once."""
    from tests.support.posts import (
        AM,
        OTHER_CHANNEL,
        bulletin_channel,
        channel_row,
        row,
        save_rows,
        standing,
    )

    post_queue(posting_env, bulletin_kind(Bulletins()))
    channel = posting_env.pro
    if sent == "a move":
        await save_bulletin(posting_env)
        await run_queue(posting_env.bot)
        channel = bulletin_channel(posting_env, OTHER_CHANNEL)
    sending = channel.hold()
    await restart_queue(posting_env.bot)
    if sent == "a move":
        await save_rows(posting_env, channel_row("division:1", OTHER_CHANNEL))
    else:
        await save_bulletin(posting_env)
    await until(sending.entered.is_set)

    interaction = member_interaction(posting_env.bot)
    await save_rows(
        posting_env, row("spare", state="nothing", queue=AM), interaction=interaction)
    await until(lambda: _reads(interaction) == "Saved. Posting the bulletin of round:3…")

    sending.release.set()
    await until(lambda: _reads(interaction) == "✅ Saved, and the bulletin of round:3 is posted.")
    assert len(standing(channel)) == 1


async def test_a_command_that_saves_again_while_its_post_is_sent_names_the_post_once(posting_env):  # noqa: F811
    """One of today's commands adds a bulletin, and saves again while Discord is still taking it. Its
    reply names the bulletin once, as posted, and the bulletin stands once."""
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step
    from tests.support.posts import row, standing

    sending = posting_env.pro.hold()

    async def _go(_ctx):
        return Verdict.go()

    async def _add(db, *_ctx):
        await db.execute(*row("round:3"))
        return StepResult()

    async def _wait(_ctx):
        await sending.entered.wait()
        return StepResult()

    async def _again(_db, *_ctx):
        return StepResult()

    steps = {"add": Step("add", StepKind.SAVE, _add), "wait": Step("wait", StepKind.ACT, _wait),
             "again": Step("again", StepKind.SAVE, _again)}
    post_queue(posting_env, bulletin_kind(Bulletins()), types=[ChangeType(
        kind="old", opening=tuple(PlannedStep(name) for name in steps), steps=steps, check=_go,
        key=lambda _payload: "old", doing=lambda _payload: "Doing the old thing",
        outcome=lambda _ctx: "✅ Done.")])
    await restart_queue(posting_env.bot)
    interaction = member_interaction(posting_env.bot)

    await posting_env.bot.change_queue.ask("old", {}, what=WHAT, interaction=interaction)
    await until(lambda: interaction.edit_original_response.await_args_list
                and _whole(interaction)[0] == "✅ Done.")
    assert _whole(interaction) == ["✅ Done.", "", "Saved. Posting the bulletin of round:3…"]

    sending.release.set()
    await until(lambda: _reads(interaction) == "✅ Saved, and the bulletin of round:3 is posted.")
    assert len(standing(posting_env.pro)) == 1


async def test_a_long_reply_is_not_sent_again_as_its_post_changes(posting_env):  # noqa: F811
    """One of today's commands has a reply of its own too long for one message, and adds a bulletin
    while the bot may not post in the channel. Each part of the reply goes out once, and beneath them
    a message about the bulletin: that it is being posted, then that it isn't up and, once it goes
    up, that it is. That one message is edited each time, and nothing is sent again."""
    post_queue(posting_env, bulletin_kind(Bulletins()), types=[_long_command()])
    posting_env.pro.fails = missing_access()
    interaction = member_interaction(posting_env.bot)

    await posting_env.bot.change_queue.ask("old", {}, what=WHAT, interaction=interaction)
    await run_queue(posting_env.bot)
    later = [call.args[0] for call in interaction.followup.send.await_args_list]
    [first] = interaction.edit_original_response.await_args_list
    assert "\n".join([first.kwargs["content"], *later[:-1]]) == LONG_WORDS
    assert later[-1] == "Saved. Posting the bulletin of round:3…"

    posting_env.pro.fails = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)
    assert interaction.followup.send.await_count == len(later)
    assert interaction.edit_original_response.await_count == 1
    stuck, posted = [call.kwargs["content"] for call in
                     interaction.followup.send.return_value.edit.await_args_list]
    assert "the bulletin of round:3 isn't up" in stuck
    assert posted == "✅ Saved, and the bulletin of round:3 is posted."


async def test_a_reply_speaks_of_a_post_as_its_latest_job_has_it(posting_env):  # noqa: F811
    """A member adds a bulletin, and while Discord takes it changes its words in the same command;
    Discord then refuses the new one. The reply says once that the bulletin isn't up, not that it is
    posted, as the job before it was."""
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step
    from tests.support.posts import row

    sending = posting_env.pro.hold()

    async def _go(_ctx):
        return Verdict.go()

    async def _add(db, *_ctx):
        await db.execute(*row("round:3"))
        return StepResult()

    async def _wait(_ctx):
        await sending.entered.wait()
        posting_env.pro.fails = lambda this: missing_access() if "sun" in this.content else None
        return StepResult()

    async def _change(db, *_ctx):
        await db.execute(*row("round:3", words="sun"))
        return StepResult()

    steps = {"add": Step("add", StepKind.SAVE, _add), "wait": Step("wait", StepKind.ACT, _wait),
             "change": Step("change", StepKind.SAVE, _change)}
    post_queue(posting_env, bulletin_kind(Bulletins()), types=[ChangeType(
        kind="old", opening=tuple(PlannedStep(name) for name in steps), steps=steps, check=_go,
        key=lambda _payload: "old", doing=lambda _payload: "Doing the old thing",
        outcome=lambda _ctx: "✅ Done.")])
    await restart_queue(posting_env.bot)
    interaction = member_interaction(posting_env.bot)

    await posting_env.bot.change_queue.ask("old", {}, what=WHAT, interaction=interaction)
    await until(lambda: interaction.edit_original_response.await_args_list
                and _whole(interaction)[0] == "✅ Done.")
    sending.release.set()
    await until(lambda: "the bulletin of round:3 isn't up" in _reads(interaction))
    assert len(_whole(interaction)) == 3



async def test_a_post_that_goes_up_while_a_long_reply_is_sent_is_told_once(posting_env):  # noqa: F811
    """One of today's commands has a long reply, and the bulletin it added goes up while the reply's
    parts are still being sent. Each part goes out once, and one message beneath them ends by saying
    that the bulletin is posted."""
    import asyncio

    sending = posting_env.pro.hold()
    post_queue(posting_env, bulletin_kind(Bulletins()), types=[_long_command()])
    await restart_queue(posting_env.bot)
    interaction = member_interaction(posting_env.bot)
    followed = interaction.followup.send.return_value
    started, go_on, sent, tellings = asyncio.Event(), asyncio.Event(), [], []
    queue = posting_env.bot.change_queue
    tell = queue._tell_posts

    async def _telling(save_id):
        tellings.append(save_id)
        return await tell(save_id)

    queue._tell_posts = _telling

    async def _slowly(content, **_kwargs):
        started.set()
        await go_on.wait()
        sent.append(content)
        return followed

    interaction.followup.send.side_effect = _slowly
    await posting_env.bot.change_queue.ask("old", {}, what=WHAT, interaction=interaction)
    await until(started.is_set)
    sending.release.set()
    await until(lambda: len(tellings) == 2)
    await asyncio.sleep(0.05)
    go_on.set()

    await until(lambda: followed.edit.await_args_list)
    [first] = interaction.edit_original_response.await_args_list
    assert "\n".join([first.kwargs["content"], *sent[:-1]]) == LONG_WORDS
    assert sent[-1] == "Saved. Posting the bulletin of round:3…"
    [edit] = followed.edit.await_args_list
    assert edit.kwargs["content"] == "✅ Saved, and the bulletin of round:3 is posted."


async def test_a_long_reply_whose_last_message_failed_is_not_sent_again(posting_env):  # noqa: F811
    """A command's long reply goes out, and Discord fails the message beneath it about the bulletin.
    Once the bulletin goes up, that message alone is sent."""
    post_queue(posting_env, bulletin_kind(Bulletins()), types=[_long_command()])
    posting_env.pro.fails = missing_access()
    interaction = member_interaction(posting_env.bot)
    sent = []

    def _failing(content, **_kwargs):
        if content.startswith(("Saved.", "⚠️ Saved")):
            raise ConnectionResetError(104, "Connection reset by peer")
        sent.append(content)
        return interaction.followup.send.return_value

    interaction.followup.send.side_effect = _failing
    await posting_env.bot.change_queue.ask("old", {}, what=WHAT, interaction=interaction)
    await run_queue(posting_env.bot)
    parts = list(sent)
    posting_env.pro.fails = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert interaction.edit_original_response.await_count == 1
    assert sent == [*parts, "✅ Saved, and the bulletin of round:3 is posted."]
