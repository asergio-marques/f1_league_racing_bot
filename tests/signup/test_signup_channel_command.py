"""`/signup channel` — setting the channel, and the permissions that go with it.

The command had no test of its own, and that is how a `NameError` shipped: the guard
against reusing the bot's command channel was replaced by the server-wide
`find_channel_use` check (775443d), and the `server_cfg` that guard had fetched was left
referenced fifty lines below, where the manager role's overwrite is built. Nothing
exercised the command past the guard, so nothing noticed.

These drive the command to its end. The permission overwrites are the part that was broken
and the part most easily broken again, since they are built from three roles read from
three different places.

**It is a signup `Setting` on the change queue** (#286, item 13): the manager is answered with
the queue's acknowledgement, the channel and its audit entry are one save, and the overwrites
follow the save, the new channel's set first and the old channel's cleared last (#481). Every
refusal the bot can foresee, its permission on either channel among them, refuses with nothing
saved; only a refusal Discord gives that the check could not foresee leaves the channel saved,
with the fault named. The tests run the settings league (`settings_league`) with signup on and its
configuration read from the database, the guild and the bot finding the channels each test gives, and run the queue.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.framework.services.queue.setting_change import NOTHING_SAVED
from leaguebot.framework.utils.interaction_errors import failure_reply
from leaguebot.signup.cogs.signup_cog import SignupCog
from tests.support.change_queue import (
    ADMIN_ROLE_ID,
    INTERACTION_CHANNEL_ID,
    MANAGER_ROLE_ID,
    SERVER_ID,
    Clock,
    acknowledgement,
    league_bot,
    league_queue,
    run_queue,
    seed_server,
    step_rows,
    stopped_job,
)
from tests.support.current_documents import ROOT, current_text_paths
from tests.support.settings_league import (
    NOW,
    SettingsLeague,
    fault_in,
    interaction,
    last_said,
    log_lines,
    scheduler_double,
    switch,
)
from tests.support.undecorate import undecorate

BASE_ROLE = 555
#: The member running the command, as a log line names them.
NAMED = "Admin"
#: The signup channel the league holds before a move, and the channel it is moved to.
OLD, NEW = 650, 700


async def _league(tmp_path, *, configured: bool = True, held: int | None = None):
    """The settings league with signup alone on (`settings_league`), its configuration read from
    the database, its base role `BASE_ROLE`, holding the signup module's configuration where
    *configured*, its signup channel *held*."""
    db_path = os.path.join(str(tmp_path), "settings.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    bot = await league_bot(db_path, scheduler=scheduler_double(), real_config=True)
    await switch(bot, ("signup",), on=True)
    league_queue(bot, db_path, now=Clock(NOW))
    league = SettingsLeague(bot, db_path, bot.scheduler_service)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE server_configs SET base_role_id = ?", (BASE_ROLE,))
        if configured:
            await db.execute(
                "INSERT INTO signup_module_config (id, signup_channel_id) VALUES (1, ?)", (held,)
            )
        await db.commit()
    return league


def _discord(league, *channels):
    """The guild of the league holding *channels*, found by the guild and by the bot alike; every
    role is found, and the bot is a member of it. Returns the list each channel's edit appends
    `(channel id, overwrites)` to, in the order Discord was asked."""
    edits: list[tuple[int, dict]] = []
    by_id = {channel.id: channel for channel in channels}
    me = MagicMock(name="the bot's member")
    guild = MagicMock()
    guild.id = SERVER_ID
    guild.get_channel = MagicMock(side_effect=lambda cid: by_id.get(cid))
    guild.get_role = MagicMock(side_effect=lambda rid: MagicMock(spec=discord.Role, id=rid))
    guild.get_member = MagicMock(return_value=me)
    guild.default_role = MagicMock(spec=discord.Role)
    guild.me = me
    for channel in channels:
        channel.guild = guild
        fault = channel._fault

        async def _edit(*, overwrites, _channel=channel, _fault=fault):
            edits.append((_channel.id, overwrites))
            if _fault is not None:
                raise _fault

        channel.edit = AsyncMock(side_effect=_edit)
    league.bot.get_guild = MagicMock(return_value=guild)
    league.bot.get_channel = MagicMock(side_effect=lambda cid: by_id.get(cid))
    league.guild = guild
    return edits


def _channel(
    channel_id: int = NEW, *, manage_channels=True, manage_roles=True, denied=(), fault=None
):
    """A text channel on which the bot holds Manage Channel and Manage Permissions, as
    *manage_channels* and *manage_roles* say, and every other permission but those *denied*, each
    named as `discord.Permissions` names it (`embed_links`), whose edit raises *fault* where one is
    given."""
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = channel_id
    channel.name = f"signups-{channel_id}"
    channel.mention = f"<#{channel_id}>"
    permissions = MagicMock(
        manage_channels=manage_channels, manage_roles=manage_roles,
        view_channel=True, send_messages=True,
    )
    for attribute in denied:
        setattr(permissions, attribute, False)
    channel.permissions_for = MagicMock(return_value=permissions)
    channel._fault = fault
    return channel


async def _ask(league, channel):
    """The member runs `/signup channel` for *channel*, the queue not yet run."""
    asked = interaction(league.bot, "signup channel")
    if getattr(league, "guild", None) is not None:
        asked.guild = league.guild
    await undecorate(SignupCog.signup_channel)(SignupCog(league.bot), asked, channel)
    return asked


async def _run(league, channel):
    """The member runs `/signup channel` for *channel*, then the queue."""
    asked = await _ask(league, channel)
    await run_queue(league.bot)
    return asked


async def _stored(db_path):
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT signup_channel_id FROM signup_module_config")
        row = await cursor.fetchone()
    return None if row is None else row[0]


async def _audits(db_path) -> list[tuple[str, int]]:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT change_type, actor_id FROM audit_entries ORDER BY id")
        return [tuple(row) for row in await cursor.fetchall()]


def _forbidden():
    return discord.Forbidden(MagicMock(status=403, reason="Forbidden"), "Missing Permissions")


#: The hub's words for a channel whose permissions the bot may not set.
def _may_not_edit(channel) -> str:
    return (
        f"❌ The bot needs **Manage Channel** and **Manage Permissions** on {channel.mention} "
        "to set who may see it. The signup channel was not changed."
    )


def _cannot_use(channel_id: int, missing: str) -> str:
    """The refusal of *channel_id* as the signup channel where the bot lacks *missing* there, in
    the words every channel setting uses, word for word."""
    return (
        f"❌ The bot is missing permissions it needs in <#{channel_id}> as the signup channel: "
        f"{missing}. Give the bot them there, or pick another channel. Nothing was changed."
    )


async def _assert_one_refusal_line(league, command: str, said: str) -> None:
    [line] = await log_lines(league)
    assert line.startswith(f"⛔ `{command}` refused for `{NAMED}` (")
    assert said in line


async def test_setting_a_free_channel_stores_it(tmp_path):
    """The regression: this raised `NameError` before reaching the store. The league held no
    signup channel, so the Success line gives the new one and that it replaced none:
    `channel: #signups-700 (was not set)`."""
    league = await _league(tmp_path)
    channel = _channel()
    _discord(league, channel)

    await _run(league, channel)

    assert await _stored(league.db_path) == NEW
    [line] = await log_lines(league)
    assert f"\n  channel: #signups-{NEW} (was not set)" in line


async def test_the_manager_role_is_read_for_the_overwrites(tmp_path):
    """What the orphaned `server_cfg` was for.

    The role is fetched from the guild by the id on the server config; losing that read
    is what raised, and a silent `None` here would leave the stewards unable to see the
    channel they had just configured.
    """
    league = await _league(tmp_path)
    channel = _channel()
    _discord(league, channel)

    await _run(league, channel)

    asked = [call.args[0] for call in league.guild.get_role.call_args_list]
    assert MANAGER_ROLE_ID in asked, "the manager role was never looked up"
    assert BASE_ROLE in asked, "the base role was never looked up"


@pytest.mark.parametrize("admin_role", [ADMIN_ROLE_ID, None], ids=["admin-role-set", "no-admin-role"])
async def test_the_new_channel_is_opened_to_the_manager_and_admin_roles(tmp_path, admin_role):
    """The league's manager role is 900; its league admin role is 901, or none is set. The
    manager sets 700 as the signup channel and the queue runs. Discord is asked to edit 700
    once, and the overwrites it carries let the manager role see and write in it, and the
    admin role as well where one is set; where none is set, no overwrite names 901."""
    league = await _league(tmp_path)
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE server_configs SET league_admin_role_id = ?", (admin_role,))
        await db.commit()
    channel = _channel()
    edits = _discord(league, channel)

    await _run(league, channel)

    [(edited, overwrites)] = edits
    assert edited == NEW
    opened = {
        target.id for target, overwrite in overwrites.items()
        if isinstance(getattr(target, "id", None), int)
        and overwrite.view_channel is True and overwrite.send_messages is True
    }
    assert MANAGER_ROLE_ID in opened
    if admin_role is None:
        assert ADMIN_ROLE_ID not in {getattr(target, "id", None) for target in overwrites}
    else:
        assert ADMIN_ROLE_ID in opened


async def test_a_channel_already_in_use_is_refused(tmp_path):
    """The guard that replaced the old one: the league's interaction channel is the bot's
    command channel."""
    league = await _league(tmp_path)
    channel = _channel(INTERACTION_CHANNEL_ID)
    _discord(league, channel)

    asked = await _run(league, channel)

    assert "already the" in last_said(asked)
    assert await _stored(league.db_path) is None, "a refused channel was stored"


async def test_the_command_runs_to_the_end_without_an_unbound_name(tmp_path):
    """A blunt guard against the class of fault, not the instance, and the answer every
    settings command gives (criterion 6).

    The body reads three roles and two configurations from four places, and an editing
    slip that drops one of the reads raises only when the command is run all the way
    through. The manager sets 700 as the signup channel: before the queue runs they are told
    it is under way, and nothing is stored or edited; once it runs, they are told the channel
    is set, and the channel and one audit entry by them are saved.
    """
    league = await _league(tmp_path)
    channel = _channel()
    edits = _discord(league, channel)

    asked = await _ask(league, channel)

    assert acknowledgement(asked).startswith("⏳ ")
    assert await _stored(league.db_path) is None
    assert edits == []

    await run_queue(league.bot)

    assert last_said(asked) == f"✅ Signup channel set to <#{NEW}>."
    assert await _stored(league.db_path) == NEW
    assert [kind for kind, _actor in await _audits(league.db_path)] == ["SIGNUP_CHANNEL_SET"]


@pytest.mark.parametrize("where", ["save", "server-not-to-hand"])
async def test_a_fault_saves_no_channel_and_says_to_run_it_again(tmp_path, where):
    """Criterion 6: the manager sets 700 as the signup channel, and as the queue runs it the audit
    entry's write faults (*save*), or the league's server is no longer to hand for the check
    (*server-not-to-hand*), which is not a channel the bot is judged unable to use but a check
    that cannot be made, so `/signup channel` does not stand aside and save as other channel
    settings do (decided 2026-11-18). Nothing is saved, no channel's permissions are touched, the
    manager is told nothing was saved and to run the command again, and no Success line is
    written."""
    league = await _league(tmp_path)
    channel = _channel()
    edits = _discord(league, channel)

    asked = await _ask(league, channel)
    if where == "save":
        with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
            await run_queue(league.bot)
    else:
        league.bot.get_guild = MagicMock(return_value=None)
        await run_queue(league.bot)

    assert last_said(asked) == failure_reply(
        "`/signup channel`", NOTHING_SAVED.format(command="/signup channel")
    )
    assert await _stored(league.db_path) is None
    assert await _audits(league.db_path) == []
    assert edits == []
    assert not any(" | Success" in line for line in await log_lines(league))


# ---------------------------------------------------------------------------
# What the bot may not do: foreseen and refused, or met late and named (D1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "refused, denied, missing",
    [
        pytest.param("new", ("manage_roles",), "Manage Permissions", id="new-only-manage-channels"),
        pytest.param("new", ("manage_channels",), "Manage Channel", id="new-only-manage-roles"),
        pytest.param("new", ("send_messages",), "Send Messages", id="new-no-send-messages"),
        pytest.param("new", ("view_channel",), "View Channel", id="new-no-view-channel"),
        pytest.param("old", ("manage_roles",), None, id="old-only-manage-channels"),
        pytest.param("old", ("manage_channels",), None, id="old-only-manage-roles"),
    ],
)
async def test_signup_channel_refuses_a_channel_lacking_what_the_bot_needs_before_anything_is_edited(
    tmp_path, refused, denied, missing
):
    """Core spec, Channels, and the signup spec. The league's signup channel is 650 and the
    manager moves it to 700. Where the bot lacks one of View Channel, Send Messages, Manage
    Channel and Manage Permissions on 700, the new channel, it is refused in the words every
    channel setting uses, naming what the bot lacks there; where it lacks Manage Channel or Manage
    Permissions on 650, the old channel, whose permissions the move clears, it is refused in the
    hub's words naming 650, as before. Either way the move is refused before anything is edited:
    neither channel's permissions are touched, 650 stays the signup channel, and one refusal line
    is written."""
    league = await _league(tmp_path, held=OLD)
    old = _channel(OLD, denied=denied if refused == "old" else ())
    new = _channel(NEW, denied=denied if refused == "new" else ())
    edits = _discord(league, old, new)

    asked = await _run(league, new)

    said = _cannot_use(NEW, missing) if refused == "new" else _may_not_edit(old)
    assert last_said(asked) == said
    assert edits == []
    assert await _stored(league.db_path) == OLD
    await _assert_one_refusal_line(league, "/signup channel", said.removeprefix("❌ "))


async def test_signup_channel_takes_a_channel_where_the_bot_lacks_only_embed_links(tmp_path):
    """Signup spec: the signups-open post is plain text (#825), so the signup channel does not
    need Embed Links. The league's signup channel is 650 and the manager moves it to 700, where
    the bot holds every permission but Embed Links. The move is not refused: once the queue runs
    the manager is told 700 is set, and 700 is saved as the signup channel."""
    league = await _league(tmp_path, held=OLD)
    old, new = _channel(OLD), _channel(NEW, denied=("embed_links",))
    _discord(league, old, new)

    asked = await _run(league, new)

    assert last_said(asked) == f"✅ Signup channel set to <#{NEW}>."
    assert await _stored(league.db_path) == NEW


@pytest.mark.parametrize("mentionable, mention_everyone", [
    pytest.param(False, False, id="role closed to mentions, bot may not mention every role"),
    pytest.param(False, True, id="role closed to mentions, bot may mention every role"),
    pytest.param(True, False, id="role open to mentions"),
])
async def test_signup_channel_refuses_a_channel_where_the_bot_cannot_ping_the_base_role(
    tmp_path, mentionable, mention_everyone
):
    """The signups-open post pings the base role (#825), so the signup channel's check asks that
    the ping can notify. The league's signup channel is 650 and the manager moves it to 700. The
    base role allows anyone to mention it or not, as *mentionable* says, and the bot holds Mention
    @everyone, @here and All Roles on 700 or not, as *mention_everyone* says. Where the role is
    closed to mentions and the bot lacks that permission, the move is refused before anything is
    edited, naming both ways out, giving the bot the permission or letting anyone mention the base
    role: 650 stays the signup channel and neither channel's permissions are touched. Otherwise
    700 is set, and the bot's own overwrite on 700 keeps Mention @everyone, @here and All Roles
    where it held it there, which replacing 700's overwrites would otherwise take away, and is not
    given it where it did not."""
    league = await _league(tmp_path, held=OLD)
    old = _channel(OLD)
    new = _channel(NEW, denied=() if mention_everyone else ("mention_everyone",))
    edits = _discord(league, old, new)
    league.guild.get_role = MagicMock(side_effect=lambda rid: MagicMock(
        spec=discord.Role, id=rid, mention=f"<@&{rid}>", mentionable=mentionable))

    asked = await _run(league, new)

    if mentionable or mention_everyone:
        assert last_said(asked) == f"✅ Signup channel set to <#{NEW}>."
        assert await _stored(league.db_path) == NEW
        [bot_own] = [overwrites[league.guild.me] for cid, overwrites in edits if cid == NEW]
        assert bot_own.mention_everyone is (True if mention_everyone else None)
        return
    said = last_said(asked)
    assert said.startswith("❌ ")
    assert "Mention @everyone, @here and All Roles" in said
    assert "let anyone mention the base role" in said.lower()
    assert edits == []
    assert await _stored(league.db_path) == OLD


@pytest.mark.parametrize("meanwhile", ["permission_lost", "channel_deleted"])
async def test_a_signup_channel_change_is_refused_as_it_starts_where_its_channel_can_no_longer_be_used(
    tmp_path, meanwhile
):
    """Core spec, Channels: a channel's needs are judged again as the change starts. The league's
    signup channel is 650 and the manager moves it to 700, the bot holding every permission on
    both, and is acknowledged. Before the change runs, the bot is denied Send Messages on 700
    (*permission_lost*), or 700 is deleted (*channel_deleted*). The move is refused: the manager's
    reply becomes the refusal, naming what the bot lacks on 700 or that 700 is no longer on the
    server; 650 stays the signup channel, neither channel's permissions are touched, nothing is
    audited, and one refusal line is written."""
    league = await _league(tmp_path, held=OLD)
    old, new = _channel(OLD), _channel(NEW)
    edits = _discord(league, old, new)

    asked = await _ask(league, new)
    assert acknowledgement(asked).startswith("⏳ ")
    if meanwhile == "permission_lost":
        new.permissions_for.return_value.send_messages = False
        said = _cannot_use(NEW, "Send Messages")
    else:
        standing = {OLD: old}
        league.guild.get_channel = MagicMock(side_effect=standing.get)
        league.bot.get_channel = MagicMock(side_effect=standing.get)
        league.guild.fetch_channel = AsyncMock(
            side_effect=discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Channel")
        )
        said = f"❌ <#{NEW}> is no longer on the server. Nothing was changed."
    await run_queue(league.bot)

    assert last_said(asked) == said
    assert await _stored(league.db_path) == OLD
    assert edits == []
    assert await _audits(league.db_path) == []
    await _assert_one_refusal_line(league, "/signup channel", said.removeprefix("❌ "))


async def test_an_unforeseen_refusal_keeps_the_channel_and_names_the_fault(tmp_path):
    """The bot holds both permissions on 700, so the check foresees nothing; Discord refuses
    the overwrites all the same. 700 stays saved as the signup channel, and both the reply and
    the one Success line name 700 and the fault, in plain words rather than Discord's error."""
    league = await _league(tmp_path)
    channel = _channel(fault=_forbidden())
    _discord(league, channel)

    asked = await _run(league, channel)

    assert await _stored(league.db_path) == NEW
    replied = last_said(asked)
    assert f"Signup channel set to <#{NEW}>" in replied
    assert "Discord refused or failed a request from the bot" in replied
    assert "Missing Permissions" not in replied
    [line] = await log_lines(league)
    assert line.startswith(f"`{NAMED}` (")
    assert "| /signup channel | Success" in line
    assert "Discord refused or failed a request from the bot" in line


async def test_moving_the_signup_channel_sets_the_new_before_clearing_the_old(tmp_path):
    """#481: the league's signup channel is 650 and the manager moves it to 700. Discord is
    asked to set 700's overwrites first and only then to clear 650's, so a refusal on 700 can
    never leave 650 already stripped; 700 is saved, and the Success line gives the channel it
    replaced: `channel: #signups-700 (was <#650>)`."""
    league = await _league(tmp_path, held=OLD)
    old, new = _channel(OLD), _channel(NEW)
    edits = _discord(league, old, new)

    await _run(league, new)

    assert [channel_id for channel_id, _overwrites in edits] == [NEW, OLD]
    assert edits[0][1] != {}
    assert edits[1][1] == {}
    assert await _stored(league.db_path) == NEW
    [line] = await log_lines(league)
    assert f"\n  channel: #signups-{NEW} (was <#{OLD}>)" in line


#: The "signups are closed" notice the last close posted, standing in the old signup channel, and
#: the copy of it a move posts in the new one.
OLD_NOTICE, CARRIED_NOTICE = 950, 951
#: The closed notice's words, as a close posts them.
CLOSED = "🔒 Signups are now closed."


def _holding(channel, events, *standing, post_fault=None, delete_fault=None):
    """*channel* holding the messages *standing*, recording in *events* each message Discord posts
    there, as `("send", channel id, message id, text, allowed mentions)`, and each it deletes, as
    `("delete", channel id, message id)`. A post is given the id `CARRIED_NOTICE` and raises
    *post_fault* where one is given; a delete raises *delete_fault* where one is given, and
    `NotFound` for a message not standing. A message's link is Discord's
    (`https://discord.com/channels/<server>/<channel>/<message>`)."""
    held = set(standing)

    async def _send(content=None, **kwargs):
        if post_fault is not None:
            raise post_fault
        held.add(CARRIED_NOTICE)
        events.append(("send", channel.id, CARRIED_NOTICE, content, kwargs.get("allowed_mentions")))
        return MagicMock(id=CARRIED_NOTICE)

    def _message(message_id):
        message = MagicMock(name=f"message {message_id}")
        message.id = message_id
        message.jump_url = f"https://discord.com/channels/{SERVER_ID}/{channel.id}/{message_id}"

        async def _delete(*_args, **_kwargs):
            if delete_fault is not None:
                raise delete_fault
            if message_id not in held:
                raise discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Message")
            held.discard(message_id)
            events.append(("delete", channel.id, message_id))

        message.delete = AsyncMock(side_effect=_delete)
        return message

    channel.send = AsyncMock(side_effect=_send)
    channel.get_partial_message = MagicMock(side_effect=_message)
    channel.fetch_message = AsyncMock(side_effect=_message)
    return channel


async def _closed_notice(league, *, message_id=OLD_NOTICE, channel_id: int | None = OLD) -> None:
    """The last close's notice, *message_id*, kept by the configuration as posted in *channel_id*
    (None where no channel was recorded beside it); signups are closed."""
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE signup_module_config SET signups_open = 0, signup_closed_message_id = ?, "
            "signup_closed_message_channel_id = ?",
            (message_id, channel_id),
        )
        await db.commit()


async def _notice_kept(db_path) -> tuple[int | None, int | None]:
    """The closed notice as the configuration keeps it: its id and the channel it was posted in."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT signup_closed_message_id, signup_closed_message_channel_id "
            "FROM signup_module_config"
        )
        return tuple(await cursor.fetchone())


def _sent(events) -> list[tuple]:
    return [event for event in events if event[0] == "send"]


def _deleted(events) -> list[tuple]:
    return [event for event in events if event[0] == "delete"]


@pytest.mark.parametrize("recorded, standing", [
    pytest.param(OLD, True, id="recorded-in-the-old-channel"),
    pytest.param(None, True, id="no-channel-recorded"),
    pytest.param(OLD, False, id="old-notice-deleted-by-hand"),
])
async def test_a_move_while_signups_are_closed_carries_the_closed_notice_across(
    tmp_path, recorded, standing
):
    """Signups are closed, and the last close's "🔒 Signups are now closed." notice (950) was
    posted in the league's signup channel, 650, kept with 650 as its channel or, from before
    channels were kept beside it, with none. The manager moves the signup channel to 700 and the
    queue runs. The notice is posted in 700 (951) notifying nobody, and only then is 950 deleted
    from 650, as two steps after the permissions, in that order; the configuration keeps 951 with
    700 as its channel, the manager is told only that the channel was set, nothing is logged as
    a failure, and the queue goes on. Where 950 was already deleted by hand from 650, which still
    stands (*old-notice-deleted-by-hand*), it is left gone: the move ends the same way, with
    nothing named to delete by hand."""
    league = await _league(tmp_path, held=OLD)
    await _closed_notice(league, channel_id=recorded)
    events: list[tuple] = []
    old = _holding(_channel(OLD), events, *((OLD_NOTICE,) if standing else ()))
    new = _holding(_channel(NEW), events)
    _discord(league, old, new)

    asked = await _run(league, new)

    assert last_said(asked) == f"✅ Signup channel set to <#{NEW}>."
    [sent] = _sent(events)
    assert sent[:4] == ("send", NEW, CARRIED_NOTICE, CLOSED)
    assert sent[4].to_dict() == discord.AllowedMentions.none().to_dict()
    if standing:
        assert _deleted(events) == [("delete", OLD, OLD_NOTICE)]
        assert events.index(sent) < events.index(("delete", OLD, OLD_NOTICE))
    else:
        assert _deleted(events) == []
    assert await _notice_kept(league.db_path) == (CARRIED_NOTICE, NEW)
    assert [line for line in await log_lines(league) if line.startswith("❌ ")] == []
    assert await stopped_job(league.db_path) is None
    from leaguebot.signup.services.channel_setting import (
        CARRY_CLOSED,
        DELETE_CARRIED_CLOSED,
        SET_PERMISSIONS,
    )

    rows = await step_rows(league.db_path)
    names = [row["name"] for row in rows]
    assert names[names.index(SET_PERMISSIONS):] == [
        SET_PERMISSIONS, CARRY_CLOSED, DELETE_CARRIED_CLOSED,
    ]
    assert all(row["done_at"] for row in rows)


@pytest.mark.parametrize("held, notice", [
    pytest.param(None, (None, None), id="no-notice-first-configuration"),
    pytest.param(OLD, (OLD_NOTICE, NEW), id="notice-already-in-the-new-channel"),
])
async def test_a_closed_notice_already_in_the_new_channel_or_none_held_posts_nothing(
    tmp_path, held, notice
):
    """Signups are closed and the manager sets 700 as the signup channel. Where no close has ever
    posted a notice (*no-notice-first-configuration*: no signup channel was set before), or the
    notice the last close posted (950) already stands in 700 (*notice-already-in-the-new-channel*:
    700 was the signup channel when signups closed, and it is moved back there from 650), nothing
    is posted in 700
    and nothing deleted; the configuration keeps the notice as it was, and the manager is told
    the channel was set."""
    league = await _league(tmp_path, held=held)
    message_id, channel_id = notice
    if message_id is not None:
        await _closed_notice(league, message_id=message_id, channel_id=channel_id)
    events: list[tuple] = []
    old = _holding(_channel(OLD), events)
    new = _holding(_channel(NEW), events, *(() if message_id is None else (message_id,)))
    _discord(league, old, new)

    asked = await _run(league, new)

    assert last_said(asked) == f"✅ Signup channel set to <#{NEW}>."
    assert _sent(events) == [] and _deleted(events) == []
    assert await _notice_kept(league.db_path) == notice
    assert await _stored(league.db_path) == NEW


@pytest.mark.parametrize("refused", ["post", "delete"])
async def test_a_closed_notice_that_cannot_be_carried_stays_where_it_was(tmp_path, refused):
    """Signups are closed and the last close's notice (950) stands in the signup channel, 650. The
    manager moves the signup channel to 700, and Discord refuses the notice's post in 700
    (*post*), or its deletion from 650 once it is posted in 700 (*delete*). 700 is saved as the
    signup channel either way, and the queue goes on.

    Where the post is refused, the configuration keeps 950 in 650 and nothing is deleted; the
    reply says the notice was not carried, naming 650, where the next `/signup open` takes it
    down. Where the deletion is refused, the configuration keeps the copy posted in 700 (951),
    and the reply names the old notice with its link, to delete by hand. Either way the log
    channel carries one failure line for `/signup channel`."""
    league = await _league(tmp_path, held=OLD)
    await _closed_notice(league)
    events: list[tuple] = []
    old = _holding(
        _channel(OLD), events, OLD_NOTICE,
        delete_fault=_forbidden() if refused == "delete" else None,
    )
    new = _holding(_channel(NEW), events, post_fault=_forbidden() if refused == "post" else None)
    _discord(league, old, new)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    assert await stopped_job(league.db_path) is None
    replied = last_said(asked)
    assert f"Signup channel set to <#{NEW}>" in replied
    assert _deleted(events) == []
    if refused == "post":
        assert _sent(events) == []
        assert await _notice_kept(league.db_path) == (OLD_NOTICE, OLD)
        assert f"<#{OLD}>" in replied
        assert "/signup open" in replied
    else:
        assert len(_sent(events)) == 1
        assert await _notice_kept(league.db_path) == (CARRIED_NOTICE, NEW)
        assert f"https://discord.com/channels/{SERVER_ID}/{OLD}/{OLD_NOTICE}" in replied
        assert "by hand" in replied
    [failed] = [line for line in await log_lines(league) if line.startswith("❌ ")]
    assert failed.startswith(f"❌ `/signup channel` failed for `{NAMED}` (")
    said = (
        f"The closed notice was not carried to <#{NEW}>" if refused == "post"
        else "The old closed notice could not be"
    )
    assert replied.count(said) == 1


async def test_a_refused_carry_from_a_deleted_signup_channel_says_no_notice_stands(
    tmp_path
):
    """Signups are closed and the last close's notice (950) was posted in the signup channel, 650,
    which has since been deleted from the server, taking the notice with it. The admin replaces
    the signup channel with 700, and Discord refuses the notice's post in 700. 700 is saved as the
    signup channel and the queue goes on; the reply says the notice was not carried and that the
    old signup channel is gone, so none stands to take down, never that it still stands in 650."""
    league = await _league(tmp_path, held=OLD)
    await _closed_notice(league)
    events: list[tuple] = []
    new = _holding(_channel(NEW), events, post_fault=_forbidden())
    _discord(league, new)
    missing = discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Channel")

    fetch = league.bot.fetch_channel

    async def _fetch(channel_id):
        if channel_id == OLD:
            raise missing
        return await fetch(channel_id)

    league.guild.fetch_channel = AsyncMock(side_effect=_fetch)
    league.bot.fetch_channel = AsyncMock(side_effect=_fetch)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    assert await stopped_job(league.db_path) is None
    assert _sent(events) == [] and _deleted(events) == []
    replied = last_said(asked)
    assert (
        f"⚠️ The closed notice was not carried to <#{NEW}>: the old signup channel is gone, so "
        f"no notice stands to take down, and the next `/signup open` posts in <#{NEW}> as usual."
    ) in replied
    assert "still stands" not in replied
    assert replied.count("was not carried") == 1


@pytest.mark.parametrize("step, warning", [
    pytest.param(
        "carry",
        f"⚠️ The closed notice was not carried to <#{NEW}>: delete any copy of it in <#{NEW}> by "
        "hand; the one in the earlier signup channel stays for the next `/signup open` to take "
        "down.",
        id="carry-posted-but-not-recorded",
    ),
    pytest.param(
        "take-down",
        f"⚠️ The old closed notice could not be deleted (in <#{OLD}>): delete it by hand.",
        id="take-down-server-unavailable",
    ),
])
async def test_a_closed_notice_carry_or_take_down_that_fails_without_a_refusal_is_named_in_the_reply(
    tmp_path, step, warning
):
    """Signups are closed and the last close's notice (950) stands in the signup channel, 650. The
    manager moves the signup channel to 700, and one of the notice's two steps fails with no
    refusal from Discord: the copy is posted in 700 but the database will not record it (*carry*),
    or the league's server is unavailable as the old notice is taken down from 650 (*take-down*).
    700 is saved as the signup channel, the queue goes on, and the manager's reply carries that
    step's warning line, once, saying what was not done and what to do by hand: for the carry, to
    delete any copy in 700 by hand, the recorded notice in 650 staying for the next `/signup open`;
    for the take-down, naming 650, where the old notice stands."""
    from leaguebot.framework.models.change import GuildUnavailable

    league = await _league(tmp_path, held=OLD)
    await _closed_notice(league)
    if step == "carry":
        async with get_connection(league.db_path) as db:
            await db.execute(
                "CREATE TRIGGER refuse_the_notice BEFORE UPDATE OF signup_closed_message_id "
                "ON signup_module_config BEGIN SELECT RAISE(ABORT, 'database or disk is full'); "
                "END"
            )
            await db.commit()
    events: list[tuple] = []
    old = _holding(
        _channel(OLD), events, OLD_NOTICE,
        delete_fault=(
            GuildUnavailable("the league's server is not in the cache")
            if step == "take-down" else None
        ),
    )
    new = _holding(_channel(NEW), events)
    _discord(league, old, new)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    assert await stopped_job(league.db_path) is None
    replied = last_said(asked)
    assert f"Signup channel set to <#{NEW}>" in replied
    assert replied.count(warning) == 1


@pytest.mark.parametrize("gone", [
    pytest.param(True, id="gone"),
    pytest.param(False, id="standing"),
])
async def test_a_signup_channel_deleted_mid_season_is_replaced(tmp_path, gone):
    """Season 3's configuration is confirmed (the season waiting for its signup window), which
    fixes the signup settings, signups are closed and the last close's notice (950) was posted in
    the league's signup channel, 650; an admin runs `/signup channel` for 700.

    Where 650 has since been deleted from the server, the command is a repair: it is not refused
    as fixed for the season; 700 is saved as the signup channel, Discord is asked to set 700's
    overwrites and nothing of 650's, the closed notice is posted in 700 (951) and kept with 700
    as its channel, the old notice counts as gone with its channel, the queue goes on, and the
    admin is told the channel was set. Where 650 still stands, the repair is not owed and the
    command is refused as fixed for Season 3, as before: 650 stays the signup channel, no channel
    is edited, nothing is posted or deleted, and one refusal line is written."""
    league = await _league(tmp_path, held=OLD)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO seasons (start_date, status, season_number, stage) "
            "VALUES ('2026-09-17', 'SETUP', 3, 'WAITING')"
        )
        await db.commit()
    await _closed_notice(league)
    events: list[tuple] = []
    new = _holding(_channel(NEW), events)
    old = _holding(_channel(OLD), events, OLD_NOTICE)
    edits = _discord(league, new) if gone else _discord(league, old, new)
    # Where 650 is gone from the server, Discord answers so when the bot asks for it; where it
    # stands, Discord hands it back.
    missing = discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Channel")
    fetch = league.bot.fetch_channel

    async def _fetch(channel_id):
        if channel_id == OLD:
            if gone:
                raise missing
            return old
        return await fetch(channel_id)

    league.guild.fetch_channel = AsyncMock(side_effect=_fetch)
    league.bot.fetch_channel = AsyncMock(side_effect=_fetch)

    asked = await _run(league, new)

    if gone:
        assert "fixed for Season 3" not in last_said(asked)
        assert await _stored(league.db_path) == NEW
        assert [channel_id for channel_id, _overwrites in edits] == [NEW]
        assert edits[0][1] != {}
        assert "✅ Signup channel set to <#700>." in last_said(asked)
        assert [event[:4] for event in _sent(events)] == [
            ("send", NEW, CARRIED_NOTICE, CLOSED)
        ]
        assert _deleted(events) == []
        assert await _notice_kept(league.db_path) == (CARRIED_NOTICE, NEW)
        assert await stopped_job(league.db_path) is None
    else:
        assert "fixed for Season 3" in last_said(asked)
        assert await _stored(league.db_path) == OLD
        assert edits == []
        assert events == []
        await _assert_one_refusal_line(league, "/signup channel", "fixed for Season 3")


#: The information message, with its Sign Up button, that the window was opened with in the old
#: signup channel.
OLD_INFORMATION = 900


async def _signups_open_in_the_old_channel(league) -> None:
    """Season 3 in its Signups stage with the window open, its information message
    (`OLD_INFORMATION`) recorded as posted in the old signup channel, 650."""
    async with get_connection(league.db_path) as db:
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number, stage) "
            "VALUES ('2026-09-17', 'SETUP', 3, 'SIGNUPS')"
        )
        await db.execute(
            "INSERT INTO signup_windows (season_id, selected_tracks_json, opened_at) "
            "VALUES (?, '[]', '2026-09-20T10:00:00+00:00')",
            (cursor.lastrowid,),
        )
        await db.execute(
            "UPDATE signup_module_config SET signups_open = 1, signup_button_message_id = ?, "
            "selected_tracks_json = '[]'",
            (OLD_INFORMATION,),
        )
        await db.commit()


async def _information_parts_kept(db_path) -> list[int]:
    """Every message of the window's information message, in order, as the configuration keeps
    them (#825)."""
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT signup_button_message_ids FROM signup_module_config")
        return json.loads((await cursor.fetchone())[0])


async def _sign_up_button_kept(db_path) -> tuple[int, int]:
    """The window's information message as the configuration keeps it: its id and the channel it
    was posted in."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT signup_button_message_id, signup_button_message_channel_id "
            "FROM signup_module_config"
        )
        return tuple(await cursor.fetchone())


@pytest.mark.parametrize("close_in, every_hour", [
    pytest.param(None, False, id="no-close-time"),
    pytest.param(timedelta(days=7), False, id="close-time-ahead"),
    pytest.param(timedelta(minutes=-1), False, id="close-time-passed"),
    pytest.param(None, True, id="in-parts"),
])
async def test_a_signup_channel_replaced_while_signups_are_open_carries_the_sign_up_button(
    tmp_path, close_in, every_hour,
):
    """Season 3 is in its Signups stage with the window open, its information message (900)
    posted in the league's signup channel, 650, which has since been deleted from the server. The
    window has no close time, one a week on by the queue's clock, or one a minute gone, as a
    discarded automatic close leaves it. An admin replaces the channel with 700 through `/signup
    channel`: 700 is saved, the information message with its Sign Up button is posted in 700, and
    that post (901) is kept as the window's information message with 700 as the channel it was
    posted in, so drivers can sign up again without the window being closed and reopened. The
    message carries an "Auto-closes" line for the close time a week on alone: never for one
    already passed. The old message went with its channel, so nothing is left to delete by hand:
    the queue goes on and the admin is told the move succeeded. Where the league offers a slot at
    every hour of the week, the message runs to more than one part, all posted in 700 (901, 902,
    and on): every part's id is kept, in order, and the last one's, carrying the button and the
    base role's ping, as the Sign Up button's, posted in 700, so a later close takes every part
    down (#825)."""
    from leaguebot.signup.services.signup_views import SignupButtonView

    league = await _league(tmp_path, held=OLD)
    await _signups_open_in_the_old_channel(league)
    close_at = None if close_in is None else (NOW + close_in).isoformat()
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE signup_module_config SET signup_button_message_channel_id = ?, close_at = ?",
            (OLD, close_at),
        )
        if every_hour:
            await db.executemany(
                "INSERT OR IGNORE INTO signup_availability_slots (day_of_week, time_hhmm) "
                "VALUES (?, ?)",
                [(day, f"{hour:02d}:00") for day in range(1, 8) for hour in range(24)],
            )
        await db.commit()
    new = _channel(NEW)
    sent: list[int] = []

    async def _send(*args, **kwargs):
        # The league's log lines land in 700 too here; each ends with a rule, and is no part.
        if args and str(args[0]).endswith("―"):
            return MagicMock(id=800)
        sent.append(901 + len(sent))
        return MagicMock(id=sent[-1])

    new.send = AsyncMock(side_effect=_send)
    _discord(league, new)
    gone = discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Channel")

    async def _fetch(channel_id):
        if channel_id == OLD:
            raise gone
        return new

    league.guild.fetch_channel = AsyncMock(side_effect=_fetch)
    league.bot.fetch_channel = AsyncMock(side_effect=_fetch)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    parts = [
        call for call in new.send.await_args_list
        if not (call.args and str(call.args[0]).endswith("―"))
    ]
    assert len(parts) == len(sent)
    if every_hour:
        assert len(sent) > 1
    else:
        assert sent == [901]
    assert [isinstance(call.kwargs.get("view"), SignupButtonView) for call in parts] == (
        [False] * (len(parts) - 1) + [True]
    )
    assert not [call for call in parts if "embed" in call.kwargs]
    texts = [call.args[0] if call.args else call.kwargs["content"] for call in parts]
    shown = "Auto-closes" in "\n".join(texts)
    assert shown == (close_in is not None and close_in > timedelta(0))
    assert texts[-1].endswith(" — click below to sign up!")
    assert [role.id for role in parts[-1].kwargs["allowed_mentions"].roles] == [BASE_ROLE]
    assert await _sign_up_button_kept(league.db_path) == (sent[-1], NEW)
    assert await _information_parts_kept(league.db_path) == sent
    assert await stopped_job(league.db_path) is None
    assert last_said(asked).startswith("✅")


async def _a_move_whose_last_part_is_refused(league, *, deletes_refused: bool = False):
    """Signups open in the league's old signup channel (650), since deleted from the server, and a
    slot at every hour of the week, so the information message runs to more than one part. The
    new channel (700) accepts every part but the last, the one carrying the Sign Up button, and
    refuses every deletion where *deletes_refused*. Returns 700, the ids of the parts it accepted
    (901 on) and the list of those deleted from it."""
    await _signups_open_in_the_old_channel(league)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE signup_module_config SET signup_button_message_channel_id = ?", (OLD,)
        )
        await db.executemany(
            "INSERT OR IGNORE INTO signup_availability_slots (day_of_week, time_hhmm) "
            "VALUES (?, ?)",
            [(day, f"{hour:02d}:00") for day in range(1, 8) for hour in range(24)],
        )
        await db.commit()
    new = _channel(NEW)
    sent: list[int] = []
    deleted: list[int] = []

    async def _send(*args, **kwargs):
        # The league's log lines land in 700 too here; each ends with a rule, and is no part.
        if args and str(args[0]).endswith("―"):
            return MagicMock(id=800)
        if "view" in kwargs:
            raise _forbidden()
        sent.append(901 + len(sent))
        return _partial(sent[-1])

    def _partial(message_id):
        async def _delete(*_args, **_kwargs):
            if deletes_refused:
                raise _forbidden()
            deleted.append(message_id)
        return MagicMock(id=message_id, delete=AsyncMock(side_effect=_delete))

    async def _delete_messages(messages, *_args, **_kwargs):
        if deletes_refused:
            raise _forbidden()
        deleted.extend(message.id for message in messages)

    new.send = AsyncMock(side_effect=_send)
    new.get_partial_message = MagicMock(side_effect=_partial)
    new.fetch_message = AsyncMock(side_effect=_partial)
    new.delete_messages = AsyncMock(side_effect=_delete_messages)
    _discord(league, new)
    gone = discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Channel")

    async def _fetch(channel_id):
        if channel_id == OLD:
            raise gone
        return new

    league.guild.fetch_channel = AsyncMock(side_effect=_fetch)
    league.bot.fetch_channel = AsyncMock(side_effect=_fetch)

    return new, sent, deleted


async def test_a_signup_channel_move_whose_information_message_is_refused_part_way_takes_down_the_parts_it_posted(
    tmp_path,
):
    """Season 3 is in its Signups stage with the window open, its information message (900)
    posted in the league's signup channel, 650, since deleted from the server. The league offers a
    slot at every hour of the week, so the message runs to more than one part, and in the new
    channel, 700, Discord accepts the earlier parts but refuses the last, the one carrying the
    Sign Up button. An admin replaces the channel with 700 through `/signup channel`: 700 is saved,
    every part posted in 700 is deleted again, the window's information message is left as it was
    recorded (900, in 650), the queue goes on, and the admin is told the information message with
    its Sign Up button could not be posted in 700."""
    league = await _league(tmp_path, held=OLD)
    new, sent, deleted = await _a_move_whose_last_part_is_refused(league)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    assert sent
    assert sorted(deleted) == sent
    assert await _sign_up_button_kept(league.db_path) == (OLD_INFORMATION, OLD)
    assert await stopped_job(league.db_path) is None
    assert (
        f"The information message with its Sign Up button could not be posted in <#{NEW}>"
        in last_said(asked)
    )


async def test_a_signup_channel_move_whose_information_message_is_refused_part_way_names_the_parts_it_could_not_take_down(
    tmp_path,
):
    """Season 3 is in its Signups stage with the window open, its information message (900)
    posted in the league's signup channel, 650, since deleted from the server. The league offers a
    slot at every hour of the week, so the message runs to more than one part. In the new channel,
    700, Discord accepts the earlier parts, refuses the last, the one carrying the Sign Up button,
    and then refuses every deletion of the parts it accepted. An admin replaces the channel with
    700 through `/signup channel`: 700 is saved, the queue goes on, the window's information
    message is left as it was recorded (900, in 650), and the admin is told the information
    message could not be posted in 700 and that the parts left standing there, each named by its
    message link, could not be deleted and are to be deleted by hand."""
    league = await _league(tmp_path, held=OLD)
    new, sent, deleted = await _a_move_whose_last_part_is_refused(league, deletes_refused=True)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    assert sent and deleted == []
    assert await _sign_up_button_kept(league.db_path) == (OLD_INFORMATION, OLD)
    assert await stopped_job(league.db_path) is None
    said = last_said(asked)
    assert (
        f"The information message with its Sign Up button could not be posted in <#{NEW}>"
        in said
    ), said
    assert f"left standing in <#{NEW}> could not be deleted" in said, said
    for message_id in sent:
        assert f"https://discord.com/channels/{SERVER_ID}/{NEW}/{message_id}" in said, said
    assert "by hand" in said, said


async def test_a_dropped_connection_part_way_through_the_information_message_names_the_parts_left(
    tmp_path,
):
    """As a move whose last part is refused, but the connection drops instead: the new channel,
    700, takes every part but the last and then cannot be reached, so no part posted there can be
    deleted either. 700 is saved, the queue goes on, the window's information message is left as
    it was recorded, and the admin is told the information message could not be posted in 700,
    each part left standing there named by its message link for deletion by hand."""
    league = await _league(tmp_path, held=OLD)
    new, _sent_parts, _deleted_parts = await _a_move_whose_last_part_is_refused(league)
    sent: list[int] = []

    async def _dropped(*_args, **_kwargs):
        raise OSError("connection reset")

    def _part(message_id):
        return MagicMock(id=message_id, delete=AsyncMock(side_effect=_dropped))

    async def _send(*args, **kwargs):
        if args and str(args[0]).endswith("\u2015"):
            return MagicMock(id=800)
        if "view" in kwargs:
            raise OSError("connection reset")
        sent.append(901 + len(sent))
        return _part(sent[-1])

    new.send = AsyncMock(side_effect=_send)
    new.get_partial_message = MagicMock(side_effect=_part)
    new.delete_messages = AsyncMock(side_effect=_dropped)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    assert sent
    assert await _sign_up_button_kept(league.db_path) == (OLD_INFORMATION, OLD)
    assert await stopped_job(league.db_path) is None
    said = last_said(asked)
    assert (
        f"The information message with its Sign Up button could not be posted in <#{NEW}>"
        in said
    ), said
    for message_id in sent:
        assert f"https://discord.com/channels/{SERVER_ID}/{NEW}/{message_id}" in said, said
    assert "by hand" in said, said


async def test_the_host_s_log_keeps_the_traceback_of_a_part_that_could_not_be_removed(
    tmp_path, caplog,
):
    """As a move whose last part is refused: the new channel takes every part but the last, and
    the connection drops as the bot takes them down again. The host's log line that the parts
    could not be removed carries the full error."""
    league = await _league(tmp_path, held=OLD)
    new, _sent_parts, _deleted_parts = await _a_move_whose_last_part_is_refused(league)

    async def _dropped(*_args, **_kwargs):
        raise OSError("connection reset")

    def _part(message_id):
        return MagicMock(id=message_id, delete=AsyncMock(side_effect=_dropped))

    async def _send(*args, **kwargs):
        if args and str(args[0]).endswith("\u2015"):
            return MagicMock(id=800)
        if "view" in kwargs:
            raise OSError("connection reset")
        return _part(901)

    new.send = AsyncMock(side_effect=_send)
    new.get_partial_message = MagicMock(side_effect=_part)
    new.delete_messages = AsyncMock(side_effect=_dropped)

    await _run(league, new)

    [kept] = [
        record for record in caplog.records
        if record.getMessage().startswith("the parts of the signup information could not be")
    ]
    assert kept.exc_info is not None


async def test_a_signup_channel_replaced_while_a_close_s_notice_waits_posts_no_sign_up_button(
    tmp_path,
):
    """Season 3 is in its Signups stage with the window open, its information message (900)
    posted in the league's signup channel, 650, which has since been deleted from the server.
    Signups were being closed, and the queue is stopped at the close's "Signups are now closed"
    post, its next try an hour away. An admin replaces the channel with 700 through
    `/signup channel`: 700 is saved and its permissions set, but no information message with a
    Sign Up button is posted in it, and the window's information message is left as it was
    recorded. The admin is answered ✅ that the channel is set, with an ℹ️ line beneath saying
    no Sign Up button was posted because signups are closing and that Retry on the close posts
    the closed notice there; the close is still stopped at its post."""
    from leaguebot.signup.services.signup_views import SignupButtonView

    league = await _league(tmp_path, held=OLD)
    await _signups_open_in_the_old_channel(league)
    async with get_connection(league.db_path) as db:
        await db.execute(
            "UPDATE signup_module_config SET signup_button_message_channel_id = ?", (OLD,)
        )
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES ('signup.close', 'signup.close', '{}', 'MEMBER', 'RUNNING', '`/signup close`')"
        )
        await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, payload, tries, "
            "failing_since, last_failure, next_try_at) "
            "VALUES (?, 0, 'post_closed', '{}', 1, ?, ?, ?)",
            (cursor.lastrowid, NOW.isoformat(), "the signup channel could not be found to post in",
             (NOW + timedelta(hours=1)).isoformat()),
        )
        await db.commit()
    new = _channel(NEW)
    new.send = AsyncMock(return_value=MagicMock(id=901))
    _discord(league, new)
    gone = discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Channel")

    async def _fetch(channel_id):
        if channel_id == OLD:
            raise gone
        return new

    league.guild.fetch_channel = AsyncMock(side_effect=_fetch)
    league.bot.fetch_channel = AsyncMock(side_effect=_fetch)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    assert not [
        call for call in new.send.await_args_list
        if isinstance(call.kwargs.get("view"), SignupButtonView)
    ]
    assert await _sign_up_button_kept(league.db_path) == (OLD_INFORMATION, OLD)
    said = last_said(asked)
    first, *beneath = said.splitlines()
    assert first == f"✅ Signup channel set to <#{NEW}>."
    assert [line for line in beneath if line.startswith("ℹ️") and "Retry" in line], said
    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "post_closed"


@pytest.mark.parametrize(
    "fault",
    [
        _forbidden,
        lambda: discord.HTTPException(MagicMock(status=500, reason="Server Error"), "boom"),
    ],
    ids=["forbidden", "http-error"],
)
async def test_a_move_that_cannot_unlock_the_old_channel_says_so_and_stands(tmp_path, fault):
    """The signup channel is <#650>, and the manager moves it to <#700>. Discord will not clear
    the old channel's permissions, but the new channel is set: the move stands, and both the
    reply and the one Success line name <#650> as left as it was, to put right by hand."""
    league = await _league(tmp_path, held=OLD)
    old, new = _channel(OLD, fault=fault()), _channel(NEW)
    _discord(league, old, new)

    asked = await _run(league, new)

    assert await _stored(league.db_path) == NEW
    replied = last_said(asked)
    assert f"Signup channel set to <#{NEW}>" in replied
    assert f"<#{OLD}>" in replied
    [line] = await log_lines(league)
    assert line.startswith(f"`{NAMED}` (")
    assert "| /signup channel | Success" in line
    assert f"<#{OLD}>" in line


async def test_a_signup_channel_edit_fault_goes_to_the_failure_path(tmp_path):
    """Anything but Discord's refusal is a fault in the bot. The manager sets 700, and setting
    its overwrites raises an error of the bot's own once the channel is saved. It is work after
    the save, so 700 stays saved as the signup channel; the manager is not told the channel was
    set as if all went well, but that its permissions on <#700> were not set; the log channel
    carries one failure line for `/signup channel` naming the kind of fault; and the error's own
    text reaches neither the reply nor the log."""
    league = await _league(tmp_path)
    channel = _channel(fault=RuntimeError("gateway closed"))
    _discord(league, channel)

    asked = await _run(league, channel)

    assert await _stored(league.db_path) == NEW
    replied = last_said(asked)
    assert replied != f"✅ Signup channel set to <#{NEW}>."
    assert f"<#{NEW}>" in replied and "permission" in replied.lower()
    assert "gateway closed" not in replied
    lines = await log_lines(league)
    [failed] = [line for line in lines if line.startswith("❌ ")]
    assert failed.startswith(f"❌ `/signup channel` failed for `{NAMED}` (")
    assert "— the bot hit an internal fault." in failed
    assert "RuntimeError" not in failed
    assert not any("gateway closed" in line for line in lines)


def _day(value: int = 5):
    choice = MagicMock()
    choice.value = str(value)
    choice.name = "Friday"
    return choice


#: Every refusal `/signup channel` makes, the fixed-configuration refusal it shares with the
#: signup settings commands, and the slot commands' own once signups have opened: the command's
#: body, its arguments, the setup, the command as the line names it, and a fragment of the reply.
SIGNUP_CHANNEL_REFUSALS = [
    pytest.param("signup_channel", lambda: (_channel(),), "unconfigured", "/signup channel",
                 "not configured", id="signup-channel-not-configured"),
    pytest.param("signup_channel", lambda: (_channel(INTERACTION_CHANNEL_ID),), None,
                 "/signup channel", "already the", id="signup-channel-already-in-use"),
    pytest.param("signup_channel",
                 lambda: (_channel(INTERACTION_CHANNEL_ID, denied=("send_messages",)),), None,
                 "/signup channel", "already the", id="signup-channel-already-in-use-lacking"),
    pytest.param("signup_channel", lambda: (_channel(),), "fixed", "/signup channel",
                 "fixed for Season 3", id="signup-channel-fixed"),
    pytest.param("time_type", lambda: (), "fixed", "/signup time-type",
                 "fixed for Season 3", id="signup-time-type-fixed"),
    pytest.param("time_image", lambda: (), "fixed", "/signup time-image",
                 "fixed for Season 3", id="signup-time-image-fixed"),
    pytest.param("time_slot_add", lambda: (_day(), "21:00"), "opened", "/signup time-slot add",
                 "fixed for Season 3", id="signup-time-slot-add-fixed"),
    pytest.param("time_slot_remove", lambda: (1,), "opened", "/signup time-slot remove",
                 "fixed for Season 3", id="signup-time-slot-remove-fixed"),
]


@pytest.mark.parametrize("command, args, setup, named, said", SIGNUP_CHANNEL_REFUSALS)
async def test_every_signup_channel_refusal_reaches_the_log_channel(
    tmp_path, command, args, setup, named, said
):
    """Each refusal answers the manager as before and writes one line in the standard form."""
    league = await _league(tmp_path, configured=setup != "unconfigured")
    if setup in ("fixed", "opened"):
        async with get_connection(league.db_path) as db:
            await db.execute(
                "INSERT INTO seasons (start_date, status, season_number, stage) "
                "VALUES ('2026-09-17', 'SETUP', 3, ?)",
                ("SIGNUPS" if setup == "opened" else "WAITING",),
            )
            if setup == "opened":
                await db.execute(
                    "INSERT INTO signup_windows (season_id, opened_at) "
                    "SELECT id, '2026-09-18T12:00:00+00:00' FROM seasons"
                )
            await db.commit()
    arguments = args()
    _discord(league, *(a for a in arguments if isinstance(a, discord.TextChannel)))
    asked = interaction(league.bot, named.lstrip("/"))
    asked.guild = league.guild

    await undecorate(getattr(SignupCog, command))(SignupCog(league.bot), asked, *arguments)
    await run_queue(league.bot)

    assert said in last_said(asked)
    await _assert_one_refusal_line(league, named, said)


# ---------------------------------------------------------------------------
# The withdrawn alias (#124)
# ---------------------------------------------------------------------------


def test_the_signup_config_group_holds_only_view():
    """`/signup config channel` called the `/signup channel` command object, which is not
    callable, so it raised on every use and never set a channel (#124). It is withdrawn;
    `/signup channel` is the way to set it, and `view` is all the group holds."""
    assert [command.name for command in SignupCog.config_group.commands] == ["view"]


def test_nothing_current_offers_the_withdrawn_config_channel():
    """A guide or reply naming it would send a league to a command Discord no longer offers.
    `specs/` is a historical record and is not read."""
    offenders = sorted(
        str(path.relative_to(ROOT))
        for path in current_text_paths()
        if "/signup config channel" in path.read_text(encoding="utf-8")
    )
    assert offenders == []
