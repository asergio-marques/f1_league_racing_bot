"""Work on Discord (#1206): roles given and taken, and channels made, locked and deleted, and how
such a job stands in its queue.

`DiscordWork` carries out each of the five; `TeamRoleService`, which hands it the giving and the
taking, keeps its own tests. The jobs of the queue are the made-up ones of
`tests/support/queue_jobs.py`. What a save needs on Discord first is in `test_queue_saves.py`.
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.models.change import StepFailedOnDiscord
from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    _lines,
    _queue,
    _scratch,
    _try_at,
    env,
)
from tests.support.change_queue import discard_job, http_error, in_a_job, run_queue
from tests.support.queue_jobs import (
    World,
    ask_job,
    missing_access,
    post_kind,
    save_kind,
    unfinished,
    work_kind,
)

_NO_WORK = "#1206: no one class does the bot's work on Discord, and no job is made for it"

LIAM = 101
DIVISION_ROLE = 801
TEAM_ROLE = 811
PRO = "division:1"
WHY = "Driver placement"


def _guild(*, roles: tuple[int, ...] = (DIVISION_ROLE, TEAM_ROLE), left: bool = False) -> Any:
    """A server holding *roles*, which Liam holds too, unless he has *left* it."""
    guild = MagicMock(spec=discord.Guild)
    known = {role_id: MagicMock(spec=discord.Role, id=role_id) for role_id in roles}
    guild.get_role.side_effect = known.get
    guild.liam = MagicMock(spec=discord.Member, id=LIAM, roles=list(known.values()))
    guild.fetch_member = AsyncMock(
        return_value=guild.liam,
        side_effect=http_error(discord.NotFound, status=404, text="Unknown Member", code=10007)
        if left else None,
    )
    guild.calendar = MagicMock(spec=discord.TextChannel)
    return guild


async def _do(action: str, guild: Any) -> Any:
    """Carry out *action* of `DiscordWork` in *guild*, on Liam's two roles or on the channel."""
    from leaguebot.framework.services.queue.discord_work import DiscordWork

    work = DiscordWork()
    with in_a_job():
        if action == "give":
            return await work.give_roles(guild, LIAM, DIVISION_ROLE, TEAM_ROLE, reason=WHY)
        if action == "take":
            return await work.take_roles(guild, LIAM, DIVISION_ROLE, TEAM_ROLE, reason=WHY)
        if action == "make":
            return await work.make_channel(guild, "liam-signup", overwrites={}, reason=WHY)
        if action == "lock":
            return await work.lock_channel(guild.calendar, guild.liam, reason=WHY)
        return await work.delete_channel(guild.calendar, reason=WHY)


def _call(action: str, guild: Any) -> AsyncMock:
    """The request to Discord that *action* makes."""
    return {"give": guild.liam.add_roles, "take": guild.liam.remove_roles,
            "make": guild.create_text_channel, "lock": guild.calendar.set_permissions,
            "delete": guild.calendar.delete}[action]


@pytest.mark.xfail(strict=True, reason=_NO_WORK)
@pytest.mark.parametrize("action", ["give", "take", "make", "lock", "delete"])
async def test_each_piece_of_work_is_asked_of_discord_once_with_its_reason(action):
    """Liam is given two roles, or loses them; a channel is made, closed to what he types, or
    deleted. Discord is asked once, with the reason its audit log shows."""
    guild = _guild()

    done = await _do(action, guild)

    call = _call(action, guild)
    call.assert_awaited_once()
    assert call.await_args.kwargs["reason"] == WHY
    if action in ("give", "take"):
        assert {role.id for role in call.await_args.args} == {DIVISION_ROLE, TEAM_ROLE}
    if action == "make":
        assert done is call.return_value
    if action == "lock":
        assert call.await_args.args == (guild.liam,)
        assert call.await_args.kwargs["send_messages"] is False


@pytest.mark.xfail(strict=True, reason=_NO_WORK)
@pytest.mark.parametrize("action", ["give", "take", "make", "lock", "delete"])
async def test_work_discord_refuses_fails_its_job_from_discord_s_own_error(action):
    """Discord refuses the bot any of the five: the job fails, keeping Discord's error beneath its
    own, which is what its kind of failure is read from."""
    guild = _guild()
    refused = missing_access()
    _call(action, guild).side_effect = refused

    with pytest.raises(StepFailedOnDiscord) as failed:
        await _do(action, guild)

    assert failed.value.__cause__ is refused


@pytest.mark.xfail(strict=True, reason=_NO_WORK)
@pytest.mark.parametrize("action, roles, left, asked", [
    pytest.param("take", (TEAM_ROLE,), False, [TEAM_ROLE], id="taking a role that is gone"),
    pytest.param("take", (), False, [], id="taking roles that are both gone"),
    pytest.param("take", (DIVISION_ROLE, TEAM_ROLE), True, [], id="taking from who has left"),
    pytest.param("give", (DIVISION_ROLE, TEAM_ROLE), True, [], id="giving to who has left"),
])
async def test_a_role_with_nothing_left_to_do_counts_as_done(action, roles, left, asked):
    """A role to take is no longer on the server, or Liam has left it: nothing fails, and Discord is
    asked only for what is still there."""
    guild = _guild(roles=roles, left=left)

    await _do(action, guild)

    assert [role.id for call in _call(action, guild).await_args_list for role in call.args] == asked


@pytest.mark.xfail(strict=True, reason=_NO_WORK)
async def test_deleting_a_channel_already_gone_counts_as_done():
    """Somebody has deleted the channel by hand: the bot's own deletion of it does not fail."""
    guild = _guild()
    guild.calendar.delete.side_effect = http_error(
        discord.NotFound, status=404, text="Unknown Channel", code=10003)

    await _do("delete", guild)

    guild.calendar.delete.assert_awaited_once()


# ---------------------------------------------------------------------------
# In the queue
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_NO_WORK)
async def test_a_refused_role_holds_only_what_names_it_and_is_tried_again(env):
    """Discord refuses a role in Pro's queue. Another role, a save and a post of the same queue go
    ahead; a post that waits for the role by name waits. A minute later the role is given, and that
    post goes up."""
    world = World(fails={"role": missing_access()})
    _queue(env, work_kind(world), save_kind(world), post_kind(world))
    await ask_job(env, "work", "role", queue=PRO, by_bot=True)
    await ask_job(env, "post", "welcome", queue=PRO, by_bot=True, waits_for=["role"])
    await ask_job(env, "work", "other role", queue=PRO, by_bot=True)
    await ask_job(env, "save", "check-in", queue=PRO)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)

    await run_queue(env.bot)
    assert sorted(world.done) == ["calendar", "check-in", "other role"]
    assert await _scratch(env) == ["check-in"]
    assert await unfinished(env) == ["role", "welcome"]

    world.fails.clear()
    await _try_at(env, 1)
    assert world.done[3:] == ["role", "welcome"]


@pytest.mark.xfail(strict=True, reason=_NO_WORK)
async def test_discarding_a_role_names_what_to_do_by_hand_and_ends_the_wait_for_it(env):
    """A league admin discards the role Discord refuses. The log channel says what is left to do by
    hand, the role is not tried again, and the post that waited for it goes up."""
    by_hand = "give <@101> the role <@&801>"
    world = World(fails={"role": missing_access()})
    _queue(env, work_kind(world), post_kind(world))
    await ask_job(env, "work", "role", queue=PRO, by_bot=True, by_hand=by_hand)
    await ask_job(env, "post", "welcome", queue=PRO, by_bot=True, waits_for=["role"])
    await run_queue(env.bot)

    await discard_job(env.bot)
    await _try_at(env, 10)

    [line] = [line for line in await _lines(env) if "| Discarded" in line]
    assert by_hand in line and "by hand" in line.replace(by_hand, "")
    assert world.tried == ["role", "welcome"]
    assert await unfinished(env) == []
