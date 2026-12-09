"""Several of the bot's messages in one channel deleted together (#637).

`bulk_delete.delete_several(channel, ids, now=..., one=..., together=...)` deletes the messages
*ids* name in *channel*, through the handler's single delete (*one*) and its bulk delete
(*together*), and gives back the ids left standing and Discord's refusals. Messages under fourteen
days old (judged from their ids, against *now*) go in bulk requests of at most a hundred, where
there are at least two and the bot may manage messages in the channel; every other message is
deleted on its own, in the order given. A message already gone is not left; a bulk request Discord
refuses is tried again one message at a time, so that only what Discord refuses is left.

The channel is `history_channel`'s, its messages posted by `post_in` at a time of the test's
choosing; the handlers are the notice handler's `delete_notice` and `delete_notices`, run as a job.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import discord
import pytest

from tests.support.change_queue import history_channel, http_error, in_a_job, post_in

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
YOUNG = NOW - timedelta(hours=1)
OLD = NOW - timedelta(days=15)
BOT_USER = SimpleNamespace(id=1, name="LeagueBot")
NOT_BUILT = "#637: the bulk delete is not built yet"


async def _delete_several(channel: Any, messages: list[Any]) -> tuple[list[int], list[Any]]:
    """Delete *messages* from *channel* through `delete_several` over the notice handler, as a
    job, at NOW; give back the ids left standing and the refusals."""
    from leaguebot.framework.services.posting.bulk_delete import delete_several
    from leaguebot.framework.services.posting.notice_handler import delete_notice, delete_notices

    with in_a_job():
        left, failures = await delete_several(
            channel, [message.id for message in messages], now=NOW,
            one=delete_notice, together=delete_notices,
        )
    return list(left), list(failures)


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_young_messages_go_in_one_request_and_old_ones_singly():
    """Channel 700 holds two messages the bot posted an hour ago and two it posted fifteen days
    ago. All four are deleted: the two young ones in one bulk request, the two old ones each on
    its own, in the order given; nothing is left."""
    channel = history_channel(700)
    old_1, young_1, old_2, young_2 = (
        post_in(channel, BOT_USER, at=OLD), post_in(channel, BOT_USER, at=YOUNG),
        post_in(channel, BOT_USER, at=OLD), post_in(channel, BOT_USER, at=YOUNG),
    )

    left, failures = await _delete_several(channel, [old_1, young_1, old_2, young_2])

    assert (left, failures) == ([], [])
    assert [sorted(ids) for ids in channel.bulk_calls] == [sorted([young_1.id, young_2.id])]
    assert channel.messages == []
    assert [m for m in channel.deleted if m in (old_1, old_2)] == [old_1, old_2]
    young_1.delete.assert_not_awaited()
    young_2.delete.assert_not_awaited()


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_bulk_request_carries_at_most_a_hundred():
    """Channel 700 holds a hundred and fifty messages the bot posted an hour ago. They are
    deleted in two bulk requests, of a hundred and of fifty, and none on its own."""
    channel = history_channel(700)
    messages = [post_in(channel, BOT_USER, at=YOUNG) for _ in range(150)]

    left, _failures = await _delete_several(channel, messages)

    assert left == []
    assert [len(ids) for ids in channel.bulk_calls] == [100, 50]
    assert sorted(i for ids in channel.bulk_calls for i in ids) == sorted(m.id for m in messages)
    assert channel.messages == []
    assert not any(message.delete.await_count for message in messages)


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_lone_young_message_is_deleted_singly():
    """Channel 700 holds one message the bot posted an hour ago. It is deleted on its own, with
    no bulk request."""
    channel = history_channel(700)
    message = post_in(channel, BOT_USER, at=YOUNG)

    left, _failures = await _delete_several(channel, [message])

    assert left == []
    assert channel.bulk_calls == []
    assert channel.deleted == [message]


def _manage_messages_denied(channel: Any) -> None:
    channel.permissions_for.return_value = SimpleNamespace(manage_messages=False)


def _member_unresolved(channel: Any) -> None:
    channel.guild.me = None


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
@pytest.mark.parametrize("without", [_manage_messages_denied, _member_unresolved],
                         ids=["permission_denied", "member_unresolved"])
async def test_without_manage_messages_every_message_is_deleted_singly(without):
    """Channel 700 holds three messages the bot posted an hour ago, but the bot may not manage
    messages there, or its own member on the server cannot be found. Each message is deleted on
    its own, in the order given, with no bulk request; nothing is left."""
    channel = history_channel(700)
    messages = [post_in(channel, BOT_USER, at=YOUNG) for _ in range(3)]
    without(channel)

    left, _failures = await _delete_several(channel, messages)

    assert left == []
    assert channel.bulk_calls == []
    assert channel.deleted == messages


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_refused_bulk_request_falls_back_and_names_only_the_messages_refused():
    """Channel 700 holds three messages the bot posted an hour ago. Discord refuses the bulk
    request, then refuses to delete the second message on its own (403). The first and third are
    deleted one at a time; the second alone is left, with one refusal."""
    channel = history_channel(700)
    first, second, third = (post_in(channel, BOT_USER, at=YOUNG) for _ in range(3))
    channel.bulk_fails = http_error(status=500, text="Discord failed")
    second.fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")

    left, failures = await _delete_several(channel, [first, second, third])

    assert left == [second.id]
    assert len(failures) == 1
    assert len(channel.bulk_calls) == 1
    assert channel.deleted == [first, third]
    assert channel.messages == [second]


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_message_already_gone_is_not_left():
    """Channel 700 held three messages: one posted fifteen days ago and two an hour ago. The old
    one and one young one were deleted by hand. Deleting all three deletes the young one standing,
    in a bulk request that also names the one gone; the old one gone is tried on its own delete,
    which Discord answers with Unknown Message, and passed over. Nothing is left and nothing is
    refused."""
    channel = history_channel(700)
    old_gone = post_in(channel, BOT_USER, at=OLD)
    young = post_in(channel, BOT_USER, at=YOUNG)
    young_gone = post_in(channel, BOT_USER, at=YOUNG)
    channel.messages.remove(old_gone)
    channel.messages.remove(young_gone)
    find = channel.get_partial_message.side_effect
    tried: dict[int, Any] = {}

    def _find(message_id: int) -> Any:
        tried[message_id] = find(message_id)
        return tried[message_id]

    channel.get_partial_message.side_effect = _find

    left, failures = await _delete_several(channel, [old_gone, young, young_gone])

    assert (left, failures) == ([], [])
    assert [sorted(ids) for ids in channel.bulk_calls] == [sorted([young.id, young_gone.id])]
    assert channel.deleted == [young]
    assert old_gone.id in tried
    tried[old_gone.id].delete.assert_awaited_once()


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_a_bulk_request_on_a_channel_gone_leaves_nothing():
    """Channel 700 has been deleted: Discord answers the bulk request for its two young messages
    with Unknown Channel (404). Nothing is left, nothing is refused, and no message is tried on its
    own."""
    channel = history_channel(700)
    messages = [post_in(channel, BOT_USER, at=YOUNG) for _ in range(2)]
    channel.bulk_fails = http_error(discord.NotFound, status=404, text="Unknown Channel")

    left, failures = await _delete_several(channel, messages)

    assert (left, failures) == ([], [])
    assert len(channel.bulk_calls) == 1
    assert not any(message.delete.await_count for message in messages)
