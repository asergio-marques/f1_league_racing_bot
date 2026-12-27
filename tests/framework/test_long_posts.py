"""A post too long for one message, through each of the three handlers that post.

The notice, standing-post and bot-owned channel handlers divide a long text themselves and give
back every message posted. The buttons and the picture go on the last. Where a later message
fails, those already sent are taken down at once, Discord's own error is raised, and any that
could not be taken down is noted on it (`note_left_standing`, read back with `left_standing`).
An edit posts any extra messages first, then edits, and gives back the messages that now stand
and those no longer needed, which its caller deletes.

The channel is `tests/support/review_league.py`'s fake, which holds the messages standing in it.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest

from tests.support.change_queue import http_error, in_a_job
from tests.support.mentions import notified
from tests.support.review_league import channel as fake_channel

CHANNEL = 601
#: Messages standing in the channel before an edit.
FIRST, SECOND, THIRD = 7001, 7002, 7003
LIAM, STRANGER, LAST = 9000000000000000012, 9000000000000000013, 9000000000000000014

#: Sixty, a hundred and five lines of a calendar: two, three and one message of it.
_LINES = [f"Round {n:03d} — Silverstone Circuit, in a full-length race" for n in range(1, 101)]
TWO, THREE, ONE = "\n".join(_LINES[:60]), "\n".join(_LINES), "\n".join(_LINES[:5])

NOT_DIVIDED = "#1117: the handler sends a long text as one message"
NOT_EDITED = "#1117: the handler edits one message and cannot post or give up others"


async def _notice(channel: Any, text: str, **parts: Any) -> list[int]:
    from leaguebot.framework.services.posting.notice_handler import send_notice

    return [message.id for message in await send_notice(channel, text, **parts)]


async def _standing(channel: Any, text: str, **parts: Any) -> list[int]:
    from leaguebot.framework.services.posting.standing_post_handler import post_standing

    return await post_standing(channel, text, **parts)


async def _owned(channel: Any, text: str, **parts: Any) -> list[int]:
    from leaguebot.framework.services.posting.owned_channel_handler import post_in_owned_channel

    return await post_in_owned_channel(channel, text, **parts)


async def _edit_standing(
    channel: Any, ids: list[int], text: str, **parts: Any
) -> tuple[list[int], list[int]]:
    from leaguebot.framework.services.posting.standing_post_handler import edit_standing

    return await edit_standing(channel, ids, text, **parts)


async def _edit_owned(
    channel: Any, ids: list[int], text: str, **parts: Any
) -> tuple[list[int], list[int]]:
    from leaguebot.framework.services.posting.owned_channel_handler import edit_in_owned_channel

    return await edit_in_owned_channel(channel, ids, text, **parts)


posting = pytest.mark.parametrize("post", [
    pytest.param(_notice, id="a notice"),
    pytest.param(_standing, id="a standing post"),
    pytest.param(_owned, id="a post in a channel of the bot's"),
])
editing = pytest.mark.parametrize("edit", [
    pytest.param(_edit_standing, id="a standing post"),
    pytest.param(_edit_owned, id="a post in a channel of the bot's"),
])


def _nobody() -> discord.AllowedMentions:
    return discord.AllowedMentions.none()


def _failing_send(
    channel: Any, *, at: int, error: Exception, undeletable: dict[int, Exception] | None = None,
) -> list[int]:
    """Make the *at*-th message sent to *channel* fail with *error*, and the messages numbered in
    *undeletable* fail to be deleted; give the ids of those sent, filled as they are."""
    send = channel.send.side_effect
    sent: list[int] = []
    tried = 0

    async def _send(content: str = "", **kwargs: Any) -> Any:
        nonlocal tried
        tried += 1
        if tried == at:
            raise error
        message = await send(content, **kwargs)
        sent.append(message.id)
        if tried in (undeletable or {}):
            message.delete = AsyncMock(side_effect=(undeletable or {})[tried])
        return message

    channel.send.side_effect = _send
    return sent


def _forbidden() -> discord.HTTPException:
    return http_error(discord.Forbidden, status=403, text="Missing Permissions")


def _dropped() -> Exception:
    return aiohttp.ClientConnectionError("Connection lost")


# ---------------------------------------------------------------------------
# Posting
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=NOT_DIVIDED)
@posting
async def test_a_long_text_is_posted_as_several_and_every_message_is_given_back(post):
    """A calendar of 100 lines, some 5,500 characters, is posted through each handler: three
    messages stand, each one Discord accepts, together holding every line whole and in order, and
    the id of every one is given back in the order posted."""
    channel = fake_channel(CHANNEL, [])

    with in_a_job():
        given = await post(channel, THREE, mentions=_nobody())

    standing = list(channel.messages.values())
    assert len(standing) == 3
    assert given == [message.id for message in standing]
    assert all(len(message.content) <= 2000 for message in standing)
    assert "\n".join(message.content for message in standing) == THREE


@pytest.mark.xfail(strict=True, reason=NOT_DIVIDED)
@pytest.mark.parametrize("post, parts", [
    pytest.param(_notice, ("view", "file"), id="a notice"),
    pytest.param(_standing, ("view", "file", "embed"), id="a standing post"),
    pytest.param(_owned, ("view",), id="a post in a channel of the bot's"),
])
async def test_the_buttons_and_the_picture_go_on_the_last_message_and_the_mentions_allowed_on_each(
    post, parts,
):
    """A text in several messages names one driver at its head, another the post may not notify
    beside them, and a third at its foot. The buttons, the picture and the embed, where the
    handler takes them, are on the last message alone. The first message notifies the first driver
    and the last the third; none notifies the driver the post may not, a role or @everyone."""
    channel = fake_channel(CHANNEL, [])
    text = f"<@{LIAM}> and <@{STRANGER}>\n{TWO}\n<@{LAST}>, confirm below"
    mentions = discord.AllowedMentions(
        everyone=False, roles=False, users=[discord.Object(LIAM), discord.Object(LAST)]
    )
    given = {name: MagicMock(name=name) for name in parts}

    with in_a_job():
        await post(channel, text, mentions=mentions, **given)

    *earlier, last = channel.send.await_args_list
    assert earlier
    for name, part in given.items():
        assert last.kwargs[name] is part
        assert all(call.kwargs.get(name) is None for call in earlier)
    told = []
    for call in (*earlier, last):
        allowed = notified(call.kwargs["allowed_mentions"])
        assert allowed["everyone"] is False and allowed["roles"] == set()
        content = str(call.args[0] if call.args else call.kwargs["content"])
        told.append({int(each) for each in re.findall(r"<@(\d+)>", content)} & allowed["users"])
    assert told == [{LIAM}, *(set() for _ in earlier[1:]), {LAST}]


@pytest.mark.xfail(strict=True, reason=NOT_DIVIDED)
@pytest.mark.parametrize("failure", [
    pytest.param(_forbidden, id="a refusal"),
    pytest.param(_dropped, id="a dropped connection"),
])
@posting
async def test_a_later_message_refused_takes_down_those_already_sent_and_raises_what_discord_raised(
    post, failure,
):
    """A calendar of three messages whose third fails, refused by Discord or lost with
    the connection: the two already sent are deleted at once, nothing is left standing, and what
    is raised is the failure itself, with nothing noted on it."""
    channel = fake_channel(CHANNEL, [])
    error = failure()
    sent = _failing_send(channel, at=3, error=error)

    with in_a_job(), pytest.raises(type(error)) as raised:
        await post(channel, THREE, mentions=_nobody())

    assert raised.value is error
    assert len(sent) == 2
    assert channel.messages == {}
    from leaguebot.framework.models.change import left_standing

    assert left_standing(error) == {}


@pytest.mark.xfail(strict=True, reason=NOT_DIVIDED)
@pytest.mark.parametrize("failure, undeletable, noted", [
    pytest.param(_forbidden, {1: _forbidden}, [0], id="Discord refuses one delete"),
    pytest.param(_dropped, {1: _dropped, 2: _dropped}, [0, 1],
                 id="the connection is down for the deletes too"),
])
@posting
async def test_a_message_that_cannot_be_taken_down_is_noted_on_the_failure(
    post, failure, undeletable, noted,
):
    """A calendar's third message fails. Discord refuses to delete the first message sent: the
    second is still deleted, and the first is noted on the failure with its channel. The
    connection down for both deletes: both are noted. Either way what is raised is still the
    failure of the third message, not of a delete."""
    channel = fake_channel(CHANNEL, [])
    error = failure()
    sent = _failing_send(channel, at=3, error=error,
                         undeletable={number: fails() for number, fails in undeletable.items()})

    with in_a_job(), pytest.raises(type(error)) as raised:
        await post(channel, THREE, mentions=_nobody())

    assert raised.value is error
    left = [sent[index] for index in noted]
    assert list(channel.messages) == left
    from leaguebot.framework.models.change import left_standing

    assert left_standing(error) == {"new": left, "channel_id": CHANNEL}


# ---------------------------------------------------------------------------
# Editing
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=NOT_EDITED)
@pytest.mark.parametrize("before, text", [
    pytest.param([FIRST], TWO, id="one message to two"),
    pytest.param([FIRST, SECOND], THREE, id="two messages to three"),
])
@editing
async def test_an_edit_that_needs_more_messages_posts_the_rest_and_moves_the_buttons_to_the_last(
    edit, before, text,
):
    """A prompt of one message or of two, its buttons on its last, is edited to a longer text that
    needs one message more: that one is posted first, carrying the buttons, then every message
    already standing is edited to its share of the text, and the one that was the last loses its
    own. All are given back as standing, in order, and none as no longer needed."""
    events: list = []
    channel = fake_channel(CHANNEL, events)
    for message_id in before:
        channel.seed(message_id, "an earlier part")
    channel.messages[before[-1]].view = MagicMock(name="the old buttons")
    buttons = MagicMock(name="the new buttons")

    with in_a_job():
        standing, surplus = await edit(channel, before, text, mentions=_nobody(), view=buttons)

    assert [event for event, *_ in events] == ["send", *["edit"] * len(before)]
    assert {message_id for event, _, message_id in events if event == "edit"} == set(before)
    assert standing == list(channel.messages) and standing[:len(before)] == before
    assert len(standing) == len(before) + 1
    assert surplus == []
    *earlier, last = channel.messages.values()
    assert "\n".join(message.content for message in (*earlier, last)) == text
    assert all(message.view is None for message in earlier) and last.view is buttons


@pytest.mark.xfail(strict=True, reason=NOT_EDITED)
@editing
async def test_an_edit_that_needs_as_many_messages_edits_each_and_posts_nothing(edit):
    """A prompt of two messages, its buttons on the second, is edited to another text of two: both
    are edited, each to its share of the text, nothing is posted or deleted, and the new buttons
    are on the second alone. Both are given back as standing and none as no longer needed."""
    events: list = []
    channel = fake_channel(CHANNEL, events)
    for message_id in (FIRST, SECOND):
        channel.seed(message_id, "an earlier part")
    channel.messages[SECOND].view = MagicMock(name="the old buttons")
    buttons = MagicMock(name="the new buttons")

    with in_a_job():
        standing, surplus = await edit(
            channel, [FIRST, SECOND], TWO, mentions=_nobody(), view=buttons
        )

    assert (standing, surplus) == ([FIRST, SECOND], [])
    assert sorted(events) == [("edit", CHANNEL, FIRST), ("edit", CHANNEL, SECOND)]
    first, second = channel.messages.values()
    assert f"{first.content}\n{second.content}" == TWO
    assert first.view is None and second.view is buttons


@pytest.mark.xfail(strict=True, reason=NOT_EDITED)
@editing
async def test_an_edit_that_needs_fewer_messages_hands_back_those_to_delete(edit):
    """A prompt of three messages is edited to a text of one: the first is edited to the whole
    text and carries the buttons, nothing is posted, and the other two are given back as no longer
    needed, still standing for the caller's next job to delete."""
    events: list = []
    channel = fake_channel(CHANNEL, events)
    for message_id in (FIRST, SECOND, THIRD):
        channel.seed(message_id, "an earlier part")
    buttons = MagicMock(name="the buttons")

    with in_a_job():
        standing, surplus = await edit(
            channel, [FIRST, SECOND, THIRD], ONE, mentions=_nobody(), view=buttons
        )

    assert (standing, surplus) == ([FIRST], [SECOND, THIRD])
    assert channel.messages[FIRST].content == ONE
    assert channel.messages[FIRST].view is buttons
    assert list(channel.messages) == [FIRST, SECOND, THIRD]
    assert not any(event in ("send", "delete") for event, *_ in events)


async def _extra_refused(channel: Any) -> tuple[Exception, int]:
    error = _forbidden()
    _failing_send(channel, at=2, error=error)
    return error, 0


async def _edit_refused(channel: Any) -> tuple[Exception, int]:
    error = _forbidden()
    channel.messages[FIRST].edit = AsyncMock(side_effect=error)
    return error, 0


async def _found_gone(channel: Any) -> tuple[Exception, int]:
    error = http_error(discord.NotFound, status=404, text="Unknown Message")
    channel.messages[FIRST].edit = AsyncMock(side_effect=error)
    return error, 0


async def _found_gone_and_an_extra_undeletable(channel: Any) -> tuple[Exception, int]:
    error, _none = await _found_gone(channel)
    _failing_send(channel, at=0, error=error, undeletable={1: _forbidden()})
    return error, 1


@pytest.mark.xfail(strict=True, reason=NOT_EDITED)
@pytest.mark.parametrize("fails", [
    pytest.param(_extra_refused, id="an extra message refused"),
    pytest.param(_edit_refused, id="an edit refused"),
    pytest.param(_found_gone, id="a message found gone"),
    pytest.param(_found_gone_and_an_extra_undeletable,
                 id="a message found gone and an extra Discord will not delete"),
])
@editing
async def test_an_edit_that_fails_after_its_extra_messages_takes_them_down(
    edit, fails: Callable[[Any], Awaitable[tuple[Exception, int]]],
):
    """A prompt of one message is edited to a text of three, so two extra are posted first. The
    second extra is refused, the edit is refused, or the prompt is found gone: what Discord raised
    is raised, and every extra message is taken down, the prompt alone left. Where Discord will
    not delete one of the extras either, that one is noted on the failure."""
    channel = fake_channel(CHANNEL, [])
    channel.seed(FIRST, ONE)
    error, stuck = await fails(channel)

    with in_a_job(), pytest.raises(type(error)) as raised:
        await edit(channel, [FIRST], THREE, mentions=_nobody(), view=None)

    assert raised.value is error
    extras = [message_id for message_id in channel.messages if message_id != FIRST]
    assert len(extras) == stuck
    from leaguebot.framework.models.change import left_standing

    assert left_standing(error) == (
        {"new": extras, "channel_id": CHANNEL} if stuck else {}
    )
