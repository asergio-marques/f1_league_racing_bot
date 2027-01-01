"""A driver's signup channel on the change queue: pressing Sign Up (#439, slice 6b, C75),
withdrawing (C76), the signup's expiry (C77), a rejection (C78), the held channel's deletion
(C79) and a member leaving mid-signup (C80).

Today Sign Up creates the driver's signup channel, saves the wizard, moves the driver to Pending
Signup Completion and posts the welcome itself, off the queue, and Cancel Signup ends the signup
and posts its closing notice the same way. On the queue Sign Up asks `signup.start`, a league
change run whole on the league lane (a press outside every conversation counts as a command,
decision 31): `delete_old_channel` where an old channel stands, `create_channel` (whose record
saves the wizard row), `start`, `arm_inactivity` and `post_welcome`. Its check refuses the driver
where a close waits on the queue (Q28), and where the bot may not manage channels or the category
has no room, naming the cause (decision 10). Cancel Signup asks `signup.end` on the league lane,
which changes the driver's status and asks back `signup.closing` on the driver's lane (Q-B), so a
notice Discord refuses stops that lane alone.

The expiry, asked by the 24-hour timer or the restart, is the league's whole (decision 31): its
`signup.end` returns the driver, posts the notice, locks the channel and arms its deletion on the
league lane, and is not due where an answer typed before the 24 hours ran out is queued (Q22). A
reason typed after Reject asks `signup.end` on the league lane through the press's stored
interaction, which asks back `signup.closing`, deleting the reason, on the driver's lane. The
24-hour deletion of a held channel runs on the driver's own lane (R2(d)); `/driver reassign`'s
deletion of a replaced account's channel is a command's, on the league lane. A member leaving
asks `signup.member_left` on the league lane (an event counts as a command, A27), which returns
the driver and deletes the channel; a turn of his already stopped on his lane stays stopped
(decision 24) until Retry finds it no longer due.

A league manager's `/signup cancel` (#502) opens a form for an optional reason; submitting it asks
`signup.end` on the league lane, judged again when its turn comes, which asks back
`signup.closing` on the driver's lane where their channel stands, and writes a `SIGNUP_CANCEL`
audit entry beside its line.

The league: `setup_league` at Signups, the signup module on and its window open in the signup
channel (620), which sits in the category "Signups" (630) with room to spare and the bot allowed
to manage channels there. Kevin (105) presses Sign Up in it; a channel the bot creates is given the
id 6500 and records what it is sent.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.signup.services.review_changes import CORRECTION_TIMER
from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    http_error,
    member_interaction,
    refuse_the_job,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    updated_reply,
)
from tests.support.review_league import channel
from tests.support.season_league import (
    LIAM,
    SIGNING_UP,
    SIGNUP_CHANNEL,
    SIGNUP_CHANNEL_BASE,
    UNASSIGNED,
    SeasonLeague,
    approved_unplaced,
    profile_id,
    setup_league,
    signing_up,
)
from tests.support.start_up_sweep import run_signup_start_up

#: The changes Sign Up and Cancel Signup ask, and the one the league asks back of the lane.
START_KIND = "signup.start"
END_KIND = "signup.end"
CLOSING_KIND = "signup.closing"
#: The timers the wizard arms: its 24 hours of inactivity, and the held channel's deletion.
INACTIVITY_TIMER = "signup_inactivity"
DELETE_TIMER = "signup_channel_delete"
#: The category the signup channel sits in, and the channel a Sign Up creates.
CATEGORY = 630
CATEGORY_NAME = "Signups"
NEW_CHANNEL = 6500
#: Kevin's signup channel from an earlier signup, and the one he is filling in now.
OLD_CHANNEL = SIGNUP_CHANNEL_BASE + SIGNING_UP
KEVIN_CHANNEL = SIGNUP_CHANNEL_BASE + SIGNING_UP
KEVIN_LANE = f"channel:{KEVIN_CHANNEL}"
#: A season other than the live one, under which Liam holds a signup saved after his live one.
OTHER_SEASON = 990


async def _league(tmp_path: Any, *, manage_channels: bool = True,
                  category_size: int = 3) -> SeasonLeague:
    """`setup_league` at Signups with the window open; the signup channel in the category
    "Signups", holding *category_size* channels, the bot allowed to manage channels there or
    not; each channel the bot creates recorded, its creations in `league.created`.

    The league's team service is swapped on the bot after its queue has registered the real
    change types, so the signup's start reads it when it runs (`lambda: bot.team_service`), as
    the builder keeps it (#283)."""
    os.makedirs(str(tmp_path), exist_ok=True)
    league = await setup_league(tmp_path, stage="SIGNUPS", signups_open=True)
    category = MagicMock(spec=discord.CategoryChannel)
    category.id = CATEGORY
    category.name = CATEGORY_NAME
    category.channels = [MagicMock() for _ in range(category_size)]
    allowed = MagicMock(manage_channels=manage_channels)
    category.permissions_for = MagicMock(return_value=allowed)
    league.guild.me.guild_permissions = allowed
    league.channel(SIGNUP_CHANNEL).category = category
    league.created = []
    league.order = []
    ids = iter(range(NEW_CHANNEL, NEW_CHANNEL + 10))

    async def _create(*_args: Any, **_kwargs: Any) -> Any:
        cid = next(ids)
        league.order.append(f"create {cid}")
        league.created.append(cid)
        return _held(league, cid)

    league.guild.create_text_channel = AsyncMock(side_effect=_create)
    category.create_text_channel = league.guild.create_text_channel
    # The league's default teams, which the wizard's team buttons offer (the Reserve team apart).
    from leaguebot.framework.db.database import get_connection
    from leaguebot.core.services.drivers.team_service import TeamService

    league.bot.team_service = TeamService(league.db_path)
    async with get_connection(league.db_path) as db:
        await db.executemany(
            "INSERT INTO default_teams (name, full_name, max_seats, is_reserve) "
            "VALUES (?, ?, 2, 0)",
            [("ECH", "Echo Racing"), ("GLF", "Golf Racing")],
        )
        await db.commit()
    return league


def _held(league: SeasonLeague, cid: int) -> Any:
    """Signup channel *cid* on the server, recording what it is sent, its permission edits and
    its deletion (in `league.order`); a message typed in it (`typed_message`) is kept in
    `posted` until deleted."""
    made = league._recording(channel(cid, league.events))
    made.guild = league.guild
    made.posted = []
    made.set_permissions = AsyncMock()

    async def _delete(*_args: Any, **_kwargs: Any) -> None:
        league.order.append(f"delete {cid}")
        league.channels.pop(cid, None)

    made.delete = AsyncMock(side_effect=_delete)
    league.channels[cid] = made
    return made


def _driver(league: SeasonLeague, user_id: int = SIGNING_UP, *, cid: int = SIGNUP_CHANNEL) -> Any:
    """A press by driver *user_id* in channel *cid*, not yet answered."""
    press = member_interaction(league.bot, user=league._member(user_id))
    press.guild = league.guild
    press.channel_id = cid
    press.channel = league.channel(cid)
    return press


async def _press_sign_up(league: SeasonLeague) -> Any:
    """Kevin presses Sign Up in the signup channel; gives his press. The view is handed the change
    queue when it is built (A23), never reaching it through the bot."""
    from leaguebot.signup.services.signup_views import SignupButtonView

    press = _driver(league)
    await SignupButtonView(league.bot.change_queue).signup_button.callback(press)
    return press


async def _press_cancel(league: SeasonLeague) -> Any:
    """Kevin presses Cancel Signup in his signup channel; gives his press. The view is handed his
    account and the change queue when it is built (A23), never reaching the queue through the
    bot."""
    from leaguebot.signup.services.signup_views import WithdrawButtonView

    press = _driver(league, cid=KEVIN_CHANNEL)
    view = WithdrawButtonView(str(SIGNING_UP), league.bot.change_queue)
    await view.withdraw_button.callback(press)
    return press


async def _changes_of(league: SeasonLeague, kind: str) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == kind]


async def _job_names(league: SeasonLeague, kind: str) -> list[str]:
    [change] = await _changes_of(league, kind)
    return [job["name"] for job in await step_rows(league.db_path, change["id"])]


async def _wizard(league: SeasonLeague, user_id: int = SIGNING_UP) -> dict[str, Any] | None:
    rows = await league.rows(
        "SELECT * FROM signup_wizard_records WHERE discord_user_id = ?", str(user_id)
    )
    return rows[0] if rows else None


async def _driver_state(league: SeasonLeague, user_id: int = SIGNING_UP) -> str | None:
    rows = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE discord_user_id = ?", str(user_id)
    )
    return str(rows[0]["current_state"]) if rows else None


def _armed(league: SeasonLeague, timer: str) -> list[tuple[Any, ...]]:
    return [call.args for call in league.bot.scheduler_service.arm_once.call_args_list
            if call.args and call.args[0] == timer]


def _answered(press: Any) -> str:
    """All the member was told: the acknowledgement, then the reply as updated."""
    return "\n".join(part for part in (acknowledgement(press), updated_reply(press)) if part)


def _lane(change: dict[str, Any]) -> str:
    return change.get("lane") or "league"


def _in_order(seen: list[str], wanted: list[str]) -> bool:
    """Whether *wanted* appear in *seen* in that order, others between them allowed."""
    rest = iter(seen)
    return all(name in rest for name in wanted)


# ---------------------------------------------------------------------------
# Sign Up (C75)
# ---------------------------------------------------------------------------


async def test_sign_up_is_acknowledged_and_creates_the_channel_and_welcome_as_jobs(tmp_path):
    """Kevin, signed up to nothing, presses Sign Up while signups are open and test mode is off,
    so one `signup.start` is asked of the queue. At once he is answered privately that his
    signup is under way, and no channel is created yet. When the queue runs, the `signup.start`
    change's jobs `create_channel`, `start`, `arm_inactivity` and `post_welcome` are done in that
    order: his signup channel (6500) is created, he is Pending Signup Completion, his 24 hours of
    inactivity are armed from the job's time, and the welcome is posted in the new channel."""
    league = await _league(tmp_path)

    press = await _press_sign_up(league)

    assert acknowledgement(press).startswith("⏳")
    assert league.created == []

    await run_queue(league.bot)

    names = await _job_names(league, START_KIND)
    assert _in_order(names, ["create_channel", "start", "arm_inactivity", "post_welcome"])
    assert league.created == [NEW_CHANNEL]
    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert _armed(league, INACTIVITY_TIMER) == [
        (INACTIVITY_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))
    ]
    assert league.channel(NEW_CHANNEL).texts != []


async def test_a_member_who_leaves_before_their_channel_is_made_is_dropped_not_stopped(tmp_path):
    """Kevin presses Sign Up and leaves the server before the queue reaches his signup. The change
    is found no longer due and dropped: no channel is created, he is not moved, and the league's
    lane is not stopped."""
    league = await _league(tmp_path)

    await _press_sign_up(league)
    league.absent.add(SIGNING_UP)
    await run_queue(league.bot)

    assert league.created == []
    assert await stopped_job(league.db_path) is None
    assert await _driver_state(league) != "PENDING_SIGNUP_COMPLETION"


async def test_a_discarded_channel_creation_leaves_the_driver_free_to_press_sign_up_again(
    tmp_path,
):
    """Discord refuses to create Kevin's channel and an admin discards the job. His status is not
    moved (no `start`), no 24 hours are armed and no welcome is posted; he is told to press Sign
    Up again, and pressing it again, once Discord allows, starts his signup."""
    league = await _league(tmp_path)
    create = league.guild.create_text_channel
    league.guild.create_text_channel = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )
    league.channel(SIGNUP_CHANNEL).category.create_text_channel = league.guild.create_text_channel

    press = await _press_sign_up(league)
    await run_queue(league.bot)
    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "create_channel"
    await discard_job(league.bot)

    assert await _driver_state(league) != "PENDING_SIGNUP_COMPLETION"
    assert _armed(league, INACTIVITY_TIMER) == []
    assert "Press Sign Up again" in _answered(press)

    league.guild.create_text_channel = create
    league.channel(SIGNUP_CHANNEL).category.create_text_channel = create
    again = await _press_sign_up(league)
    await run_queue(league.bot)

    assert "already have a signup in progress" not in _answered(again)
    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert (await _wizard(league)) is not None


async def test_a_discarded_start_posts_no_welcome_and_arms_no_24_hours(tmp_path):
    """Kevin presses Sign Up; his channel (6500) is made, but the save that starts his signup
    fails (the driver profiles refuse the write) and an admin discards that job. The jobs after it
    find they are no longer due (core specification [COR-QUE-061]): no 24 hours are armed and
    neither the welcome nor
    the first question is posted in his channel; he is told his signup was not started and to
    press Sign Up again."""
    league = await _league(tmp_path)
    for event in ("INSERT", "UPDATE"):
        await league.write(
            f"CREATE TRIGGER start_refused_{event.lower()} BEFORE {event} ON driver_profiles "
            "BEGIN SELECT RAISE(ABORT, 'the signup could not be started'); END"
        )

    press = await _press_sign_up(league)
    await run_queue(league.bot)
    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "start"
    await discard_job(league.bot)
    await run_queue(league.bot)

    assert league.created == [NEW_CHANNEL]
    assert _armed(league, INACTIVITY_TIMER) == []
    assert league.channel(NEW_CHANNEL).texts == []
    assert "Your signup was not started" in _answered(press)


async def test_the_wizard_row_is_saved_with_the_channel_s_mark(tmp_path):
    """Kevin presses Sign Up and the queue runs. His wizard's row is saved naming the channel
    created (6500), in the save that marks `create_channel` done: once that job is done, the
    row stands."""
    league = await _league(tmp_path)

    await _press_sign_up(league)
    await run_queue(league.bot)

    [change] = await _changes_of(league, START_KIND)
    [created] = [job for job in await step_rows(league.db_path, change["id"])
                 if job["name"] == "create_channel"]
    assert created["done_at"]
    wizard = await _wizard(league)
    assert wizard is not None and int(wizard["signup_channel_id"]) == NEW_CHANNEL


async def test_a_created_channel_whose_save_failed_is_deleted_before_the_next_try(tmp_path):
    """Kevin presses Sign Up; Discord creates his channel (6500), but the save that would record
    it fails (the wizard's table refuses the insert). The queue stops at `create_channel`, no
    wizard row standing. Once the table takes inserts again, Retry first deletes channel 6500,
    then creates a second (6501), which his wizard's row names; only one channel is left."""
    from tests.support.change_queue import retry_job

    league = await _league(tmp_path)
    await league.write(
        "CREATE TRIGGER wizard_refused BEFORE INSERT ON signup_wizard_records "
        "BEGIN SELECT RAISE(ABORT, 'the wizard could not be saved'); END"
    )

    await _press_sign_up(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "create_channel"
    assert await _wizard(league) is None

    await league.write("DROP TRIGGER wizard_refused")
    await retry_job(league.bot, lane="league")

    assert league.order == [
        f"create {NEW_CHANNEL}", f"delete {NEW_CHANNEL}", f"create {NEW_CHANNEL + 1}"
    ]
    wizard = await _wizard(league)
    assert wizard is not None and int(wizard["signup_channel_id"]) == NEW_CHANNEL + 1


async def test_sign_up_while_a_close_waits_on_the_queue_is_refused_as_closing(tmp_path):
    """The close time has come and the timer has asked the queue to close the window, which has
    not yet run. Kevin presses Sign Up: he is told, plainly, that signups are being closed and a
    new signup cannot start; no `signup.start` change is asked, and when the queue runs no signup
    channel is created and he is not signing up."""
    from leaguebot.signup.services.window_close import close_signups_unattended

    league = await _league(tmp_path)
    await close_signups_unattended(
        change_queue=league.bot.change_queue,
        module_service=league.bot.module_service,
        signup_module_service=league.bot.signup_module_service,
        cause="timer",
    )

    press = await _press_sign_up(league)

    assert "⛔ Signups are being closed, so a new signup cannot start." in _answered(press)
    assert await _changes_of(league, START_KIND) == []
    await run_queue(league.bot)
    assert league.created == []
    assert await _driver_state(league) in (None, "NOT_SIGNED_UP")


@pytest.mark.parametrize(
    ("case", "named"),
    [
        pytest.param("no Manage Channels", "Manage Channels"),
        pytest.param("the category is full", CATEGORY_NAME),
    ],
)
async def test_sign_up_without_manage_channels_or_room_is_refused_naming_the_cause(
    tmp_path, case, named
):
    """Kevin presses Sign Up, but the bot may not create his channel:

    - no Manage Channels: the bot lacks the permission in the signup channel's category;
    - the category is full: "Signups" already holds Discord's 50 channels.

    He is refused, the refusal naming the cause (the permission, or the category by name); no
    `signup.start` change is asked, and when the queue runs nothing is created and he is not
    signing up."""
    if case == "no Manage Channels":
        league = await _league(tmp_path, manage_channels=False)
    else:
        league = await _league(tmp_path, category_size=50)

    press = await _press_sign_up(league)

    assert named in _answered(press)
    assert await _changes_of(league, START_KIND) == []
    await run_queue(league.bot)
    assert league.created == []
    assert await _driver_state(league) in (None, "NOT_SIGNED_UP")


async def test_an_old_channel_is_deleted_before_the_new_one_is_created(tmp_path):
    """Kevin signed up before and withdrew: he is Not Signed Up, his old signup channel (6405)
    still standing and named by his wizard's row. He presses Sign Up and the queue runs: the
    old channel is deleted by `delete_old_channel` before the new one (6500) is created, and
    his wizard's row names the new one."""
    league = await _league(tmp_path)
    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver) "
        "VALUES (?, 'NOT_SIGNED_UP', 0)",
        str(SIGNING_UP),
    )
    await league.write(
        "INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, wizard_state, signup_channel_id) "
        "VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', ?, 'UNENGAGED', ?)",
        str(SIGNING_UP), OLD_CHANNEL,
    )
    _held(league, OLD_CHANNEL)

    await _press_sign_up(league)
    await run_queue(league.bot)

    assert league.order == [f"delete {OLD_CHANNEL}", f"create {NEW_CHANNEL}"]
    assert _in_order(await _job_names(league, START_KIND),
                     ["delete_old_channel", "create_channel"])
    wizard = await _wizard(league)
    assert wizard is not None and int(wizard["signup_channel_id"]) == NEW_CHANNEL


async def test_a_discarded_deletion_of_the_earlier_channel_is_named_in_the_reply(tmp_path):
    """Kevin signed up before and withdrew, his old signup channel (6405) standing. He presses Sign
    Up, Discord refuses to delete the old channel and an admin discards that job. The new channel
    is created and his signup starts, and the reply says the earlier channel was left standing,
    which the bot will never delete now that his wizard's row names the new one."""
    league = await _league(tmp_path)
    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver) "
        "VALUES (?, 'NOT_SIGNED_UP', 0)",
        str(SIGNING_UP),
    )
    await league.write(
        "INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, wizard_state, signup_channel_id) "
        "VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', ?, 'UNENGAGED', ?)",
        str(SIGNING_UP), OLD_CHANNEL,
    )
    old = _held(league, OLD_CHANNEL)
    old.delete = AsyncMock(side_effect=http_error(discord.Forbidden, status=403, text="Missing"))

    press = await _press_sign_up(league)
    await run_queue(league.bot)
    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "delete_old_channel"
    await discard_job(league.bot)

    assert league.created == [NEW_CHANNEL]
    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    reply = _answered(press)
    assert f"<#{NEW_CHANNEL}>" in reply
    assert "earlier signup could not be deleted and was left standing" in reply


async def test_sign_up_posts_its_welcome_on_the_league_lane(tmp_path):
    """Kevin presses Sign Up and the queue runs. The `signup.start` change, its welcome in his
    new channel included, runs on the league lane, not on the lane of the channel it creates."""
    league = await _league(tmp_path)

    await _press_sign_up(league)
    await run_queue(league.bot)

    [change] = await _changes_of(league, START_KIND)
    assert _lane(change) == "league"
    assert change["state"] == "DONE"
    assert "post_welcome" in await _job_names(league, START_KIND)
    assert league.channel(NEW_CHANNEL).texts != []


async def test_sign_up_s_channel_is_seen_only_by_the_driver_and_both_staff_tiers(tmp_path):
    """Kevin presses Sign Up and the queue runs. His channel is named for him, ending
    "-signup", and is created hidden from everyone but Kevin, the league's manager role and
    its league admin role, so a league admin without the manager role still sees the signup
    they are entitled to approve (#116)."""
    league = await _league(tmp_path)
    [roles] = await league.rows(
        "SELECT manager_role_id, league_admin_role_id FROM server_configs"
    )

    await _press_sign_up(league)
    await run_queue(league.bot)

    created = league.guild.create_text_channel.await_args
    assert str(created.args[0] if created.args else created.kwargs["name"]).endswith("-signup")
    overwrites = created.kwargs["overwrites"]
    assert overwrites[league.guild.default_role].view_channel is False
    kevin = [key for key in overwrites if getattr(key, "id", None) == SIGNING_UP]
    assert kevin and overwrites[kevin[0]].view_channel is True
    staff = {roles["manager_role_id"], roles["league_admin_role_id"]} - {None}
    assert staff and staff <= {getattr(key, "id", None) for key in overwrites}


#: A fake driver, as the roster creates one: an ID in the synthetic range and a test name, at
#: Not Signed Up, and no member of the server behind it.
MOCK = 9000000000000000001
MOCK_NAME = "Mock Alpha"


async def _set_image_switch(league: SeasonLeague, accepted: bool) -> None:
    """The league's image configuration holding the nationality switch *accepted*, as
    `/images config nationality-toggle` saves it."""
    await league.write("INSERT OR IGNORE INTO image_config (id) VALUES (1)")
    await league.write("UPDATE image_config SET nationality_accepted = ?", int(accepted))


async def _start_mock(league: SeasonLeague) -> None:
    """Mock Alpha is created a fake driver at Not Signed Up, no member of the server holding its
    ID; the league admin Admin (77) asks `signup.start` for it, as `/signup start` does, and the
    queue runs."""
    from tests.support.season_league import ADMIN_ID

    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, 'NOT_SIGNED_UP', 1, ?)",
        str(MOCK), MOCK_NAME,
    )
    league.absent.add(MOCK)
    asked = member_interaction(league.bot, user=league._member(ADMIN_ID))
    asked.guild = league.guild
    await league.bot.change_queue.ask(
        START_KIND, {"user_id": str(MOCK)}, interaction=asked, what="Signing up"
    )
    await run_queue(league.bot)


async def test_a_fake_driver_s_signup_starts_with_no_member_behind_it(tmp_path):
    """The server is in test mode, at Signups with the window open. Mock Alpha is a fake driver
    at Not Signed Up, its ID in the synthetic range, no member of the server holding it. The
    league admin Admin (77) asks `signup.start` for it, as `/signup start` does, in its stead of
    the Sign Up press it cannot make, and the queue runs. It is not refused, though the server is
    in test mode and no member stands behind it: its jobs run in order (`create_channel`,
    `start`, `arm_inactivity`, `post_welcome`); its channel, "mock-alpha-signup", is named from
    its test name and created hidden from everyone but the league's interaction and league admin
    roles, with no overwrite for the fake driver's ID; its wizard's draft holds its test name as
    both its username and its server name; it is at Pending Signup Completion; and the welcome is
    posted in the new channel, naming it "Mock Alpha" and mentioning no account by its ID."""
    league = await _league(tmp_path)
    await league.set_test_mode(True)
    [roles] = await league.rows(
        "SELECT manager_role_id, league_admin_role_id FROM server_configs"
    )
    await _start_mock(league)

    [change] = await _changes_of(league, START_KIND)
    assert change["state"] == "DONE"
    names = await _job_names(league, START_KIND)
    assert _in_order(names, ["create_channel", "start", "arm_inactivity", "post_welcome"])
    assert league.created == [NEW_CHANNEL]
    created = league.guild.create_text_channel.await_args
    assert (created.args[0] if created.args else created.kwargs["name"]) == "mock-alpha-signup"
    overwrites = created.kwargs["overwrites"]
    assert overwrites[league.guild.default_role].view_channel is False
    assert not [key for key in overwrites if getattr(key, "id", None) == MOCK]
    staff = {roles["manager_role_id"], roles["league_admin_role_id"]} - {None}
    assert staff and staff <= {
        getattr(key, "id", None) for key, allowed in overwrites.items() if allowed.view_channel
    }
    wizard = await _wizard(league, MOCK)
    assert wizard is not None and int(wizard["signup_channel_id"]) == NEW_CHANNEL
    import json

    draft = json.loads(wizard["draft_answers_json"] or "{}")
    assert (draft.get("discord_username"), draft.get("server_display_name")) == (
        MOCK_NAME, MOCK_NAME
    )
    assert await _driver_state(league, MOCK) == "PENDING_SIGNUP_COMPLETION"
    welcome = "\n".join(league.channel(NEW_CHANNEL).texts)
    assert "Welcome to the signup wizard" in welcome and MOCK_NAME in welcome
    assert f"<@{MOCK}>" not in welcome


@pytest.mark.parametrize(
    ("switch", "first"),
    [
        pytest.param(False, "COLLECTING_PLATFORM", id="switch off"),
        pytest.param(True, "COLLECTING_NATIONALITY", id="switch on"),
    ],
)
async def test_under_test_mode_the_wizard_asks_nationality_by_the_image_switch(
    tmp_path, switch, first
):
    """The server is in test mode, at Signups with the window open, and the image module's
    nationality switch (`/images config nationality-toggle`) is on, or off. A league admin starts
    the fake driver Mock Alpha's signup, as `/signup start` does, and the queue runs. Its wizard
    follows the image switch, test mode making no difference: with the switch on it opens at
    Collecting Nationality, with it off at Collecting Platform; and the configuration frozen with
    the wizard records the switch's value, so a later step (a correction among them) asks or
    skips nationality the same way."""
    import json

    league = await _league(tmp_path)
    await _set_image_switch(league, switch)
    await league.set_test_mode(True)

    await _start_mock(league)

    wizard = await _wizard(league, MOCK)
    assert wizard is not None and wizard["wizard_state"] == first
    assert json.loads(wizard["config_snapshot_json"])["nationality_accepted"] is switch


async def test_the_wizard_is_saved_with_the_configuration_as_it_stood_and_no_reserve_team(
    tmp_path,
):
    """Kevin presses Sign Up and the queue runs. His wizard's row holds the signup configuration
    frozen as it stood when his channel was created, its team buttons the league's full-time
    teams with no reserve team, and his draft already holding his username and server name.
    A manager changing the configuration afterwards leaves the saved snapshot as it was."""
    import json

    league = await _league(tmp_path)

    await _press_sign_up(league)
    await run_queue(league.bot)

    wizard = await _wizard(league)
    assert wizard is not None and int(wizard["signup_channel_id"]) == NEW_CHANNEL
    snapshot = json.loads(wizard["config_snapshot_json"])
    teams = snapshot.get("team_names") or []
    assert teams and not any("reserve" in str(team).lower() for team in teams)
    draft = json.loads(wizard["draft_answers_json"] or "{}")
    assert "discord_username" in draft and draft.get("server_display_name") == "Kevin"

    await league.write("UPDATE signup_module_settings SET time_image_required = 0")
    assert (await _wizard(league) or {}).get("config_snapshot_json") == wizard[
        "config_snapshot_json"
    ]


@pytest.mark.parametrize(
    ("nationality", "first"),
    [
        pytest.param(True, "Step 1 — Nationality", id="nationality required"),
        pytest.param(False, "Step 1 — Platform", id="nationality not required"),
    ],
)
async def test_the_first_question_is_nationality_only_where_required_and_a_button_step_locks_typing(
    tmp_path, nationality, first
):
    """The image module's nationality switch (`/images config nationality-toggle`) is on, or
    off. Kevin presses Sign Up and the queue runs. His welcome, posted in his new channel, asks
    nationality first where the switch is on, his wizard at Collecting Nationality and his typing
    left open; otherwise it asks his platform first, his wizard at Collecting Platform, and his
    typing in the channel is taken away, so a stray message cannot be read as an answer to a
    button-only step. Whichever is asked first is headed Step 1."""
    league = await _league(tmp_path)
    await _set_image_switch(league, nationality)

    await _press_sign_up(league)
    await run_queue(league.bot)

    welcome = "\n".join(league.channel(NEW_CHANNEL).texts)
    assert first in welcome
    wizard = await _wizard(league)
    wanted = "COLLECTING_NATIONALITY" if nationality else "COLLECTING_PLATFORM"
    assert wizard is not None and wizard["wizard_state"] == wanted
    locked = [call for call in league.channel(NEW_CHANNEL).set_permissions.await_args_list
              if getattr(call.args[0], "id", None) == SIGNING_UP
              and call.kwargs.get("send_messages") is False]
    assert bool(locked) is (not nationality)


async def test_sign_up_welcomes_the_driver_by_name_and_writes_its_started_line(tmp_path):
    """Kevin presses Sign Up and the queue runs. His welcome says "Welcome to the signup wizard,
    <@105>!", and the log channel carries the signup's "Signup | Started" line naming him."""
    league = await _league(tmp_path)

    await _press_sign_up(league)
    await run_queue(league.bot)

    assert f"Welcome to the signup wizard, <@{SIGNING_UP}>!" in "\n".join(
        league.channel(NEW_CHANNEL).texts
    )
    started = [line for line in league.log().splitlines() if "Signup | Started" in line]
    assert len(started) == 1 and f"<@{SIGNING_UP}>" in started[0]


async def test_a_member_s_sign_up_is_audited_as_its_start(tmp_path):
    """Kevin, signed up to nothing, presses Sign Up while signups are open and test mode is off,
    and the queue runs. One `SIGNUP_START` audit entry is written beside the "Signup | Started"
    line, Kevin its actor, recording him moved from Not Signed Up to Pending Signup Completion: the
    entry the test-mode `/signup start` writes for a fake driver, with the league admin its
    actor."""
    from tests.support.settings_league import audit_rows

    league = await _league(tmp_path)

    await _press_sign_up(league)
    await run_queue(league.bot)

    [entry] = [row for row in await audit_rows(league.db_path)
               if row["change_type"] == "SIGNUP_START"]
    assert entry["actor_id"] == SIGNING_UP
    assert entry["old_value"] == {"state": "NOT_SIGNED_UP", "discord_user_id": str(SIGNING_UP)}
    assert entry["new_value"] == {"new_state": "PENDING_SIGNUP_COMPLETION"}


@pytest.mark.parametrize(
    "case",
    [
        pytest.param("signups closed", id="signups closed"),
        pytest.param("module disabled", id="module disabled"),
    ],
)
async def test_a_leftover_sign_up_button_is_refused_once_signups_are_closed(tmp_path, case):
    """A Sign Up button the close could not delete still stands. Signups are now closed, or the
    signup module is off, and Kevin presses it: he is told "⛔ Signups are closed.", one refusal
    line naming him is written, no `signup.start` change is asked, and when the queue runs no
    channel is created and he is not signing up."""
    league = await _league(tmp_path)
    if case == "signups closed":
        await league.write("UPDATE signup_module_config SET signups_open = 0")
    else:
        await league.write("UPDATE server_configs SET signup_module_enabled = 0")

    press = await _press_sign_up(league)

    assert "⛔ Signups are closed." in _answered(press)
    refusals = [line for line in league.log().splitlines() if line.startswith("⛔")]
    assert len(refusals) == 1 and f"<@{SIGNING_UP}>" in refusals[0]
    assert await _changes_of(league, START_KIND) == []
    await run_queue(league.bot)
    assert league.created == []
    assert await _driver_state(league) in (None, "NOT_SIGNED_UP")


async def test_signing_up_again_disarms_the_abandoned_wizard_s_timers(tmp_path):
    """Kevin abandoned an earlier signup: he is Not Signed Up, his old channel (6405) standing
    and named by his wizard's row. He presses Sign Up and the queue runs: the old wizard's 24
    hours of inactivity and its channel's deletion are disarmed, so neither fires into the
    signup he has just begun, and fresh 24 hours are armed for it."""
    league = await _league(tmp_path)
    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver) "
        "VALUES (?, 'NOT_SIGNED_UP', 0)",
        str(SIGNING_UP),
    )
    await league.write(
        "INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, wizard_state, signup_channel_id) "
        "VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', ?, 'UNENGAGED', ?)",
        str(SIGNING_UP), OLD_CHANNEL,
    )
    _held(league, OLD_CHANNEL)

    await _press_sign_up(league)
    await run_queue(league.bot)

    disarmed = {call.args[:2] for call in league.bot.scheduler_service.disarm.call_args_list}
    assert {(INACTIVITY_TIMER, str(SIGNING_UP)), (DELETE_TIMER, str(SIGNING_UP))} <= disarmed
    assert _armed(league, INACTIVITY_TIMER)


async def test_an_abandoned_channel_already_gone_does_not_stop_sign_up(tmp_path):
    """Kevin abandoned an earlier signup whose channel (6405) was since deleted by hand, though
    his wizard's row still names it. He presses Sign Up and the queue runs: `delete_old_channel`
    completes, finding the channel gone, his new channel (6500) is created and the change is
    done, the league lane not stopped."""
    league = await _league(tmp_path)
    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver) "
        "VALUES (?, 'NOT_SIGNED_UP', 0)",
        str(SIGNING_UP),
    )
    await league.write(
        "INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, wizard_state, signup_channel_id) "
        "VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', ?, 'UNENGAGED', ?)",
        str(SIGNING_UP), OLD_CHANNEL,
    )

    await _press_sign_up(league)
    await run_queue(league.bot)

    assert league.created == [NEW_CHANNEL]
    [change] = await _changes_of(league, START_KIND)
    assert change["state"] == "DONE"
    assert await stopped_job(league.db_path, "league") is None


# ---------------------------------------------------------------------------
# Cancel Signup (C76)
# ---------------------------------------------------------------------------


async def _mid_signup(tmp_path: Any) -> SeasonLeague:
    """`_league`, Kevin part-way through signing up (Pending Signup Completion), his signup
    channel (6405) standing and recording what it is sent and its permission edits."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_SIGNUP_COMPLETION")
    _held(league, KEVIN_CHANNEL)
    return league


def _told(league: SeasonLeague) -> list[str]:
    return [text for text in league.channel(KEVIN_CHANNEL).texts if "withdrawn" in text.lower()]


def _locked(league: SeasonLeague) -> bool:
    return any(call.kwargs.get("send_messages") is False
               for call in league.channel(KEVIN_CHANNEL).set_permissions.call_args_list)


async def test_a_withdrawal_ends_the_signup_tells_the_driver_and_locks_the_channel_as_jobs(
    tmp_path,
):
    """Kevin presses Cancel Signup part-way through signing up. At once he is answered privately
    that it is under way, and nothing is posted in his channel. When the queue runs he is Not
    Signed Up, his channel is told his signup was withdrawn, his typing there is revoked, and the
    channel's deletion is armed a day after the job ran."""
    league = await _mid_signup(tmp_path)

    press = await _press_cancel(league)

    assert acknowledgement(press).startswith("⏳")
    assert league.channel(KEVIN_CHANNEL).texts == []

    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert len(_told(league)) == 1
    assert _locked(league)
    assert _armed(league, DELETE_TIMER) == [
        (DELETE_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))
    ]


async def test_a_refused_closing_notice_stops_the_queue(tmp_path):
    """Kevin presses Cancel Signup, and Discord refuses every post in his signup channel. When
    the queue runs he is Not Signed Up (the league's change is done), but the turns in his
    channel stop at `signup_notice`: no notice, his typing not revoked and no deletion armed.
    The league lane is not stopped."""
    league = await _mid_signup(tmp_path)
    league.channel(KEVIN_CHANNEL).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )

    await _press_cancel(league)
    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    job = await stopped_job(league.db_path, KEVIN_LANE)
    assert job is not None and job["name"] == "signup_notice"
    assert await stopped_job(league.db_path, "league") is None
    assert _told(league) == []
    assert not _locked(league)
    assert _armed(league, DELETE_TIMER) == []


async def test_withdraw_changes_the_status_on_the_league_and_the_notice_comes_back_on_the_driver_s_lane(
    tmp_path,
):
    """Kevin presses Cancel Signup and the queue runs. The `signup.end` change that returns him to
    Not Signed Up runs on the league lane; it asks back a `signup.closing` change, asked after
    it, on the lane of his signup channel, which posts the notice there."""
    league = await _mid_signup(tmp_path)

    await _press_cancel(league)
    await run_queue(league.bot)

    [end] = await _changes_of(league, END_KIND)
    [closing] = await _changes_of(league, CLOSING_KIND)
    assert (_lane(end), _lane(closing)) == ("league", KEVIN_LANE)
    assert end["id"] < closing["id"]
    assert (end["state"], closing["state"]) == ("DONE", "DONE")
    assert len(_told(league)) == 1


# ---------------------------------------------------------------------------
# The signup's expiry (C77)
# ---------------------------------------------------------------------------

#: A second driver signing up alongside Kevin, active an hour ago.
OTHER = SIGNING_UP + 10


async def _idle(league: SeasonLeague, user_id: int, since: Any) -> None:
    """Driver *user_id* part-way through signing up (Pending Signup Completion, asked their
    nationality), their signup channel standing, last active at *since*."""
    await signing_up(league, user_id, state="PENDING_SIGNUP_COMPLETION")
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'COLLECTING_NATIONALITY', "
        "last_activity_at = ? WHERE discord_user_id = ?",
        since.isoformat(), str(user_id),
    )
    _held(league, SIGNUP_CHANNEL_BASE + user_id)


def _timer_callback(league: SeasonLeague, timer: str) -> Any:
    """The callback the builder registered for *timer*."""
    [callback] = [call.args[1]
                  for call in league.bot.scheduler_service.register_timer.call_args_list
                  if call.args and call.args[0] == timer]
    return callback


def _expired(league: SeasonLeague, user_id: int = SIGNING_UP) -> list[str]:
    return [text for text in league.channel(SIGNUP_CHANNEL_BASE + user_id).texts
            if "expired" in text.lower()]


async def _recover_wizards(league: SeasonLeague) -> None:
    """The wizards recovered as the bot does when it starts: signup's catch-up, `recover_wizards`
    in `closing_steps`, handed the bot and the league's change queue, whose clock (`league.clock`)
    judges each 24 hours (#286)."""
    from leaguebot.signup.services.closing_steps import recover_wizards

    await recover_wizards(league.bot, queue=league.bot.change_queue)


async def test_an_expiry_asked_by_its_timer_ends_the_signup(tmp_path):
    """Kevin is part-way through signing up, last active 24 hours and a minute ago. His 24-hour
    timer fires: it asks the queue for `signup.end` as the bot, on the league lane, and nothing
    is posted yet. When the queue runs he is Not Signed Up, his channel is told his signup
    expired, his typing there is revoked, the channel's deletion is armed a day after the job
    ran, and the lapse is recorded in the log channel. No change is asked back of his lane: the
    expiry is the league's whole."""
    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now - timedelta(hours=24, minutes=1))

    await _timer_callback(league, INACTIVITY_TIMER)(str(SIGNING_UP))

    [end] = await _changes_of(league, END_KIND)
    assert (_lane(end), end["origin"]) == ("league", "BOT")
    assert _expired(league) == []

    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert len(_expired(league)) == 1
    assert _locked(league)
    assert _armed(league, DELETE_TIMER) == [
        (DELETE_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))
    ]
    assert await _changes_of(league, CLOSING_KIND) == []
    assert "lapsed" in league.log().lower()


async def test_ending_a_signup_cannot_be_discarded(tmp_path):
    """Kevin is correcting his signup (Pending Driver Correction), last active 24 hours and a
    minute ago. His 24-hour timer fires, but the save ending his signup fails, so the league lane
    stops at `end`. A league admin's Discard on it is refused, saying Kevin's signup would never
    end and the season's placements could not be confirmed, with no promise that a restart would
    end it. He is still
    Pending Driver Correction, his channel is not told his signup expired, his typing there is
    not revoked, the channel's deletion is not armed, and the queue stays stopped there. Once the
    fault is lifted, a Retry ends it: he is Not Signed Up, told once, his typing revoked and the
    deletion armed a day on."""
    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now - timedelta(hours=24, minutes=1))
    await league.write(
        "UPDATE driver_profiles SET current_state = 'PENDING_DRIVER_CORRECTION' "
        "WHERE discord_user_id = ?", str(SIGNING_UP),
    )
    await refuse_the_job(league.db_path, END_KIND, "end", True)

    await _timer_callback(league, INACTIVITY_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == "end"

    refused = await discard_job(league.bot, lane="league")

    said = acknowledgement(refused)
    assert said.startswith(
        f"⛔ This job can't be discarded: without it <@{SIGNING_UP}>'s signup would never end"
    ), said
    assert "placements could not be confirmed" in said and "restart" not in said, said
    assert said.endswith("Fix what stopped it and press **Retry**."), said
    assert (await stopped_job(league.db_path, "league"))["id"] == stopped["id"]
    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"
    assert _expired(league) == []
    assert not _locked(league)
    assert _armed(league, DELETE_TIMER) == []

    await refuse_the_job(league.db_path, END_KIND, "end", False)
    await retry_job(league.bot, lane="league")

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert len(_expired(league)) == 1
    assert _locked(league)
    assert _armed(league, DELETE_TIMER) == [
        (DELETE_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))
    ]


async def test_ending_a_signup_awaiting_review_cannot_be_discarded(tmp_path):
    """Kevin's signup awaits review, his signup channel (6405) standing. Manager 77 has pressed
    Reject and types the reason, but the save ending Kevin's signup fails, so the league lane stops
    at `end`. A league admin's Discard on it is refused, saying Kevin would stay awaiting review
    and the season's placements could not be confirmed, with no promise that a restart would end
    it; he still awaits review and the queue stays stopped there."""
    from leaguebot.signup.cogs.admin_review_cog import AdminReviewCog
    from leaguebot.signup.services.signup_views import _PENDING_REASONS
    from tests.support.change_queue import typed_message

    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    _held(league, KEVIN_CHANNEL)
    await refuse_the_job(league.db_path, END_KIND, "end", True)
    manager = league._member(REVIEWER)
    manager.bot = False
    press = member_interaction(league.bot, user=manager)
    press.guild = league.guild
    press.channel_id = KEVIN_CHANNEL
    await press.response.defer(ephemeral=True)
    _PENDING_REASONS[(KEVIN_CHANNEL, REVIEWER)] = {
        "action": "reject",
        "discord_user_id": str(SIGNING_UP),
        "actor": manager,
        "guild": league.guild,
        "interaction": press,
        "followup": press.followup,
    }
    reason = typed_message(league.channel(KEVIN_CHANNEL), manager, REASON,
                           created_at=league.clock.now)
    reason.guild = league.guild
    try:
        await AdminReviewCog(league.bot).on_message(reason)
        await run_queue(league.bot)
    finally:
        _PENDING_REASONS.clear()
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == "end"

    refused = await discard_job(league.bot, lane="league")

    said = acknowledgement(refused)
    assert said.startswith(f"⛔ This job can't be discarded: without it <@{SIGNING_UP}>"), said
    assert "awaiting review" in said and "placements could not be confirmed" in said, said
    assert "restart" not in said and "never end" not in said, said
    assert (await stopped_job(league.db_path, "league"))["id"] == stopped["id"]
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"


# ---------------------------------------------------------------------------
# A signup whose channel is gone when its review panel is due (#439, slice 8, F1)
# ---------------------------------------------------------------------------

#: Kevin as the log channel shows him.
KEVIN_NAMED = f"`Kevin` (`<@{SIGNING_UP}>`)"
#: Kevin as the panel's job names him, carried in the ending's payload; the log channel wraps the
#: mention when it writes the line.
KEVIN_NAMED_IN_PAYLOAD = f"`Kevin` (<@{SIGNING_UP}>)"
#: The line the ending writes in the log channel.
CHANNEL_GONE_LINE = (
    f"{KEVIN_NAMED} | Signup | Ended\n  channel: <#{KEVIN_CHANNEL}>\n  Their signup channel was "
    "gone when their review panel was due, so their signup ended. They may press Sign Up again "
    "while signups are open."
)


async def _ask_channel_gone(league: SeasonLeague) -> int | None:
    """Ask the queue, as the bot, to end Kevin's signup because his signup channel (6405) was gone
    when his review panel was due, as the panel's job does; gives the change's id, or None where
    it was not due."""
    from leaguebot.framework.models.change import ChangeOrigin
    from leaguebot.signup.services.wizard_changes import CHANNEL_GONE

    return await league.bot.change_queue.ask(
        END_KIND,
        {"user_id": str(SIGNING_UP), "reason": CHANNEL_GONE, "channel_id": KEVIN_CHANNEL,
         "named": KEVIN_NAMED_IN_PAYLOAD},
        what=f"ending <@{SIGNING_UP}>'s signup, their signup channel being gone",
        origin=ChangeOrigin.BOT,
    )


async def _withdrew(league: SeasonLeague) -> None:
    await league.write(
        "UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED' WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )


async def _left(league: SeasonLeague) -> None:
    await league.write(
        "UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    await league.write(
        "DELETE FROM signup_wizard_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )


async def _signed_up_again(league: SeasonLeague) -> None:
    await league.write(
        "UPDATE signup_wizard_records SET signup_channel_id = ? WHERE discord_user_id = ?",
        NEW_CHANNEL, str(SIGNING_UP),
    )


@pytest.mark.parametrize(
    ("moved_on", "state"),
    [(_withdrew, "NOT_SIGNED_UP"), (_left, "NOT_SIGNED_UP"),
     (_signed_up_again, "PENDING_ADMIN_APPROVAL")],
    ids=["withdrew", "left", "signed up again"],
)
async def test_a_driver_moved_on_before_their_gone_channel_is_found_is_not_ended_again(
    tmp_path, moved_on, state,
):
    """Kevin awaits approval, his signup channel 6405 deleted. Before the ending of his signup for
    the gone channel is asked, he has withdrawn, or left the server (his wizard's row gone with
    him), or signed up again and is awaiting approval with a new channel 6500. The ending is not
    due: nothing is saved, he stays where he is, and nothing is written to the log channel."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    league.remove_channel(KEVIN_CHANNEL)
    await moved_on(league)
    wizard = await _wizard(league)

    asked = await _ask_channel_gone(league)
    await run_queue(league.bot)

    assert asked is None
    assert await _changes_of(league, END_KIND) == []
    assert await _driver_state(league) == state
    assert await _wizard(league) == wizard
    assert "| Signup | Ended" not in league.log()


async def test_ending_a_signup_whose_channel_is_gone_cannot_be_discarded(tmp_path):
    """Kevin awaits approval, his signup channel 6405 deleted, and the ending of his signup for
    the gone channel is asked with his name already found, so its jobs are `end` and, after it,
    `disarm_timers`. Its save
    fails, stopping the league lane there. A league admin's Discard on it is refused, saying Kevin
    would be left awaiting approval with no signup channel and no review panel, and the season's
    placements could not be confirmed; he is still awaiting approval and the queue stays stopped.
    Once the fault is lifted, a Retry ends his signup: he is Not Signed Up, his wizard ended, and
    the log channel is told once, naming him and the channel, that his signup ended because his
    signup channel was gone."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    league.remove_channel(KEVIN_CHANNEL)
    await refuse_the_job(league.db_path, END_KIND, "end", True)

    assert await _ask_channel_gone(league) is not None
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == "end"
    assert await _job_names(league, END_KIND) == ["end", "disarm_timers"]

    refused = await discard_job(league.bot, lane="league")

    assert acknowledgement(refused) == (
        f"⛔ This job can't be discarded: without it <@{SIGNING_UP}> would be left awaiting "
        "approval with no signup channel and no review panel, and the season's placements could "
        "not be confirmed. Fix what stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path, "league"))["id"] == stopped["id"]
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"

    await refuse_the_job(league.db_path, END_KIND, "end", False)
    await retry_job(league.bot, lane="league")

    assert await stopped_job(league.db_path) is None
    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert (await _wizard(league))["wizard_state"] == "UNENGAGED"
    assert league.log().count(CHANNEL_GONE_LINE) == 1


async def test_a_driver_whose_signup_ended_for_a_gone_channel_may_sign_up_again(tmp_path):
    """Kevin's signup ended because his signup channel 6405 was gone when his review panel was due;
    his wizard still names 6405. He presses Sign Up and the queue runs: the old channel is found
    gone, a new channel 6500 is created, he is part-way through signing up in it, and the league
    lane is not stopped."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    league.remove_channel(KEVIN_CHANNEL)
    await _ask_channel_gone(league)
    await run_queue(league.bot)
    assert await _driver_state(league) == "NOT_SIGNED_UP"

    await _press_sign_up(league)
    await run_queue(league.bot)

    assert league.created == [NEW_CHANNEL]
    [change] = await _changes_of(league, START_KIND)
    assert change["state"] == "DONE"
    assert await stopped_job(league.db_path, "league") is None
    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert (await _wizard(league))["signup_channel_id"] == NEW_CHANNEL


@pytest.mark.parametrize("state", ["NOT_SIGNED_UP", "UNASSIGNED"],
                         ids=["not signed up", "unassigned"])
async def test_a_channel_gone_ending_is_not_due_once_the_driver_is_no_longer_signing_up(
    tmp_path, state,
):
    """Kevin's signup has ended: he is Not Signed Up (it expired) or Unassigned (he was approved),
    his wizard ended but still naming his signup channel 6405, which is then deleted. The ending
    of his signup for a deleted channel is asked, as the bot sees the channel go. It is not due:
    no change is taken up, he stays where he is, his wizard is untouched and nothing is written
    to the log channel."""
    from leaguebot.signup.services.wizard_changes import DELETED, ask_channel_gone

    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    await league.write(
        "UPDATE driver_profiles SET current_state = ? WHERE discord_user_id = ?",
        state, str(SIGNING_UP),
    )
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED' WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    league.remove_channel(KEVIN_CHANNEL)
    wizard = await _wizard(league)

    asked = await ask_channel_gone(
        league.bot.change_queue, user_id=str(SIGNING_UP), channel_id=KEVIN_CHANNEL,
        named=KEVIN_NAMED_IN_PAYLOAD, found=DELETED,
    )
    await run_queue(league.bot)

    assert asked is None
    assert await _changes_of(league, END_KIND) == []
    assert await _driver_state(league) == state
    assert await _wizard(league) == wizard
    assert "| Signup | Ended" not in league.log()


async def test_an_answer_typed_before_the_24_hours_counts_though_it_runs_after(tmp_path):
    """Kevin was last active 23 hours and 59 minutes ago. He types his nationality, which waits
    its turn on his lane; two minutes later, his 24 hours run out and the timer asks for his
    signup's expiry. When the queue runs, after the 24 hours, the answer counts: he is still
    Pending Signup Completion, no expiry notice is posted, his channel is not locked and no
    deletion is armed."""
    from leaguebot.signup.cogs.signup_cog import SignupCog
    from tests.support.change_queue import typed_message

    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now - timedelta(hours=23, minutes=59))
    kevin = league._member(SIGNING_UP)
    kevin.bot = False
    answer = typed_message(league.channel(KEVIN_CHANNEL), kevin, "British",
                           created_at=league.clock.now)
    answer.guild = league.guild
    league.bot.wizard_service.get_wizard_by_channel = AsyncMock(
        side_effect=league.bot.signup_module_service.get_wizard_by_channel
    )
    cog = SignupCog.__new__(SignupCog)
    cog.bot = league.bot

    await cog.on_message(answer)
    league.clock.advance(minutes=2)
    await _timer_callback(league, INACTIVITY_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert _expired(league) == []
    assert not _locked(league)
    assert _armed(league, DELETE_TIMER) == []


async def test_a_timer_that_fires_before_the_24_hours_since_the_last_answer_ends_nothing(
    tmp_path,
):
    """Kevin answered 23 hours ago, and a timer armed earlier fires now. The expiry it asks is
    found not due: when the queue runs he is still Pending Signup Completion, told nothing, his
    channel not locked and no deletion armed."""
    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now - timedelta(hours=23))

    await _timer_callback(league, INACTIVITY_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert _expired(league) == []
    assert not _locked(league)
    assert _armed(league, DELETE_TIMER) == []


@pytest.mark.parametrize("naive", [False, True], ids=["with a zone", "without a zone"])
async def test_a_restart_asks_the_expiry_of_each_lapsed_signup(tmp_path, naive):
    """The bot starts again, its queue's clock two days ahead of the host's. Kevin was last active
    25 hours before the queue's clock, a second driver (115) 23 hours before it, both part-way
    through signing up, each time stored with its zone or, as in older rows, without one (read as
    UTC). Recovering the wizards (signup's catch-up, handed the bot and the queue) judges the 24
    hours by the queue's clock, not the host's: it asks the queue for Kevin's `signup.end` as the
    bot, on the league lane, before the queue starts, asks nothing for the second driver, and
    arms no 24-hour timer for either, the second's own timer still standing in the scheduler.
    When the queue runs Kevin is Not Signed Up and told his signup expired; the second driver is
    still signing up."""
    league = await _league(tmp_path)
    league.clock.advance(days=2)
    for user_id, idle_hours in ((SIGNING_UP, 25), (OTHER, 23)):
        since = league.clock.now - timedelta(hours=idle_hours)
        await _idle(league, user_id, since)
        if naive:
            await league.write(
                "UPDATE signup_wizard_records SET last_activity_at = ? WHERE discord_user_id = ?",
                since.replace(tzinfo=None).isoformat(), str(user_id),
            )

    await _recover_wizards(league)

    [end] = await _changes_of(league, END_KIND)
    assert (_lane(end), end["origin"]) == ("league", "BOT")
    assert str(SIGNING_UP) in str(end["payload"])
    assert str(OTHER) not in str(end["payload"])
    assert _armed(league, INACTIVITY_TIMER) == []

    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert len(_expired(league)) == 1
    assert await _driver_state(league, OTHER) == "PENDING_SIGNUP_COMPLETION"
    assert _expired(league, OTHER) == []


async def test_expiry_is_not_due_while_signup_is_off(tmp_path):
    """Kevin is part-way through signing up, last active 24 hours and a minute ago, and the
    signup module is off. His 24-hour timer fires and the queue runs: the expiry is not due. He
    is still Pending Signup Completion, his channel is not told his signup expired, his typing
    there is not revoked and no deletion of the channel is armed."""
    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now - timedelta(hours=24, minutes=1))
    await league.switch("signup", False)

    await _timer_callback(league, INACTIVITY_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert _expired(league) == []
    assert not _locked(league)
    assert _armed(league, DELETE_TIMER) == []


# ---------------------------------------------------------------------------
# A rejection (C78)
# ---------------------------------------------------------------------------

#: The league manager reviewing Kevin's signup, and the reason they type after Reject.
REVIEWER = 77
REASON = "Lap time not credible"


def _rejected(league: SeasonLeague) -> list[str]:
    return [text for text in league.channel(KEVIN_CHANNEL).texts if "rejected" in text.lower()]


def _said_to(press: Any) -> str:
    """All the manager's stored press was used to tell them: its follow-ups and its edits."""
    return " ".join(
        str(call) for call in (press.followup.send.call_args_list
                               + press.edit_original_response.call_args_list)
    )


async def test_a_reject_reason_is_deleted_and_the_signup_ended_as_jobs(tmp_path):
    """Kevin's signup awaits approval, his signup channel (6405) standing. Manager 77 has pressed
    Reject on the review panel, which waits for the reason (the press deferred and parked as the
    button parks it), and types "Lap time not credible" in Kevin's channel. The reason is not
    deleted at once. A `signup.end` change is asked on the league lane through the stored press;
    when the queue runs Kevin is Not Signed Up, and it asks back a `signup.closing` change on his
    lane, whose `delete_reason` deletes the manager's message before `signup_notice` tells the
    channel the signup was rejected, giving the reason. His typing is revoked, the channel's
    deletion armed a day on, and the manager is told the signup was rejected."""
    from leaguebot.signup.cogs.admin_review_cog import AdminReviewCog
    from leaguebot.signup.services.signup_views import _PENDING_REASONS
    from tests.support.change_queue import typed_message

    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    _held(league, KEVIN_CHANNEL)
    manager = league._member(REVIEWER)
    manager.bot = False
    press = member_interaction(league.bot, user=manager)
    press.guild = league.guild
    press.channel_id = KEVIN_CHANNEL
    await press.response.defer(ephemeral=True)
    # The acknowledgement of a deferred press is its first follow-up, and editing that message is
    # editing the press's original response, as Discord has it.
    press.followup.send.return_value = MagicMock(edit=press.edit_original_response)
    _PENDING_REASONS[(KEVIN_CHANNEL, REVIEWER)] = {
        "action": "reject",
        "discord_user_id": str(SIGNING_UP),
        "actor": manager,
        "guild": league.guild,
        "interaction": press,
        "followup": press.followup,
    }
    reason = typed_message(league.channel(KEVIN_CHANNEL), manager, REASON,
                           created_at=league.clock.now)
    reason.guild = league.guild
    try:
        await AdminReviewCog(league.bot).on_message(reason)

        assert not reason.gone
        [end] = await _changes_of(league, END_KIND)
        assert _lane(end) == "league"

        await run_queue(league.bot)
    finally:
        _PENDING_REASONS.clear()

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    [closing] = await _changes_of(league, CLOSING_KIND)
    assert _lane(closing) == KEVIN_LANE
    assert _in_order(await _job_names(league, CLOSING_KIND), ["delete_reason", "signup_notice"])
    assert reason.gone
    told = _rejected(league)
    assert len(told) == 1 and REASON in told[0]
    assert _locked(league)
    assert _armed(league, DELETE_TIMER) == [
        (DELETE_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))
    ]
    assert "rejected" in _said_to(press).lower()


# ---------------------------------------------------------------------------
# The held channel's deletion (C79)
# ---------------------------------------------------------------------------

DELETE_KIND = "signup.channel.delete"


async def _held_after_signup(league: SeasonLeague, user_id: int = SIGNING_UP,
                             cid: int = KEVIN_CHANNEL) -> Any:
    """Driver *user_id*'s signup has ended (Not Signed Up), their signup channel *cid* held,
    read-only, its wizard's row naming it; gives the channel."""
    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver) "
        "VALUES (?, 'NOT_SIGNED_UP', 0)",
        str(user_id),
    )
    await league.write(
        "INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, wizard_state, signup_channel_id) "
        "VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', ?, 'UNENGAGED', ?)",
        str(user_id), cid,
    )
    return _held(league, cid)


async def test_the_24_hour_deletion_is_a_job_and_a_refused_one_stops_the_queue(tmp_path):
    """Kevin's signup ended a day ago and his signup channel (6405) is held. Its 24-hour timer
    fires and asks `signup.channel.delete`; Discord refuses to delete the channel. The turns in
    his channel stop at `delete_channel`, the channel and his wizard's row standing. Once
    Discord allows it, Retry deletes the channel, and the job's record deletes the row."""
    from tests.support.change_queue import retry_job

    league = await _league(tmp_path)
    held = await _held_after_signup(league)
    refusal = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    held.delete = AsyncMock(side_effect=refusal)

    await _timer_callback(league, DELETE_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, KEVIN_LANE)
    assert job is not None and job["name"] == "delete_channel"
    assert await _wizard(league) is not None

    held.delete = AsyncMock(return_value=None)
    await retry_job(league.bot, lane=KEVIN_LANE)

    held.delete.assert_awaited_once()
    assert await _wizard(league) is None
    assert await stopped_job(league.db_path, KEVIN_LANE) is None


async def test_the_24_hour_deletion_runs_on_the_driver_s_lane_and_a_refusal_stops_only_it(
    tmp_path,
):
    """Kevin's signup channel (6405) is held. Its 24-hour timer fires: the `signup.channel.delete`
    change is asked as the bot on the lane of his channel, not the league's. Discord refuses the
    deletion: his lane stops, and the league lane does not."""
    league = await _league(tmp_path)
    held = await _held_after_signup(league)
    held.delete = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )

    await _timer_callback(league, DELETE_TIMER)(str(SIGNING_UP))

    [change] = await _changes_of(league, DELETE_KIND)
    assert (_lane(change), change["origin"]) == (KEVIN_LANE, "BOT")

    await run_queue(league.bot)

    assert await stopped_job(league.db_path, KEVIN_LANE) is not None
    assert await stopped_job(league.db_path, "league") is None
    assert league.channel(KEVIN_CHANNEL) is held


async def test_a_held_channel_due_while_down_is_deleted_on_start(tmp_path):
    """Kevin presses Cancel Signup part-way through signing up and the queue runs: his signup
    channel (6405) is held for 24 hours. Twenty-three hours on, its deletion is asked early (its
    timer fired before its time) and the queue runs: the deletion is not yet due, and the channel
    and his wizard's row stand. The bot is then down past the 24 hours and starts again, the
    queue's clock 25 hours after the withdrawal: signup's start-up steps, run in its turn of the
    start-up sweep with signup on, ask `signup.channel.delete` of Kevin's channel, as the bot, on
    his channel's lane, and when the queue runs the channel is deleted and his wizard's row with
    it."""
    league = await _mid_signup(tmp_path)
    held = league.channel(KEVIN_CHANNEL)
    await _press_cancel(league)
    await run_queue(league.bot)

    league.clock.advance(hours=23)
    await _timer_callback(league, DELETE_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)

    held.delete.assert_not_awaited()
    assert await _wizard(league) is not None

    league.clock.advance(hours=2)
    asked_before = len(await _changes_of(league, DELETE_KIND))
    assert await run_signup_start_up(league.bot, on=True) == []

    asked = await _changes_of(league, DELETE_KIND)
    assert len(asked) == asked_before + 1
    assert (_lane(asked[-1]), asked[-1]["origin"]) == (KEVIN_LANE, "BOT")

    await run_queue(league.bot)

    held.delete.assert_awaited_once()
    assert await _wizard(league) is None


async def test_a_held_channel_is_deleted_while_signup_is_off(tmp_path):
    """Kevin presses Cancel Signup part-way through signing up and the queue runs: his signup
    channel (6405) is told his signup was withdrawn and held for 24 hours. The signup module is
    then switched off. A day on, the channel's deletion timer fires and the queue runs: the
    channel is deleted on time though signup is off, the one piece of signup's work that runs
    while it is off, and nothing more is posted in it first."""
    league = await _mid_signup(tmp_path)
    held = league.channel(KEVIN_CHANNEL)
    await _press_cancel(league)
    await run_queue(league.bot)
    posted = list(held.texts)
    await league.switch("signup", False)

    league.clock.advance(hours=24)
    await _timer_callback(league, DELETE_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)

    held.delete.assert_awaited_once()
    assert held.texts == posted
    assert await _wizard(league) is None


async def test_a_held_channel_due_while_signup_is_off_is_deleted_on_start(tmp_path):
    """Kevin presses Cancel Signup part-way through signing up and the queue runs: his signup
    channel (6405) is told his signup was withdrawn and held for 24 hours. The signup module is
    then switched off, and the channel's deletion timer is lost (it never fires). The bot is down
    past the 24 hours and starts again, the queue's clock 25 hours after the withdrawal, signup
    still off: signup's start-up steps run in its turn of the start-up sweep, and when the queue
    runs the channel is deleted and his wizard's row with it. Nothing more is posted in the
    channel, and the sweep reports no failure to the log channel."""
    league = await _mid_signup(tmp_path)
    held = league.channel(KEVIN_CHANNEL)
    await _press_cancel(league)
    await run_queue(league.bot)
    posted = list(held.texts)
    await league.switch("signup", False)

    league.clock.advance(hours=25)
    assert await run_signup_start_up(league.bot, on=False) == []
    await run_queue(league.bot)

    held.delete.assert_awaited_once()
    assert held.texts == posted
    assert await _wizard(league) is None


#: A driver parked while a manager chooses what they are to correct.
CORRECTING = SIGNING_UP + 20


async def test_a_restart_while_signup_is_off_ends_releases_and_expires_no_signup(tmp_path):
    """The signup module is off and the bot starts again. Kevin is part-way through signing up,
    last active 25 hours ago, and his signup channel (6405) was deleted while the bot was down; a
    second driver (115) is part-way through signing up, last active 25 hours ago, his channel
    standing; a third (125) is parked awaiting a correction choice. Signup's start-up steps run in
    its turn of the start-up sweep, signup's switch reading off, then the queue runs. No signup is
    ended, for a channel gone or for inactivity, and no correction lapse is asked: each driver
    keeps his state and his wizard, no 24-hour timer is armed, and nothing is written to the log
    channel, the sweep reporting no failure."""
    league = await _league(tmp_path)
    idle_since = league.clock.now - timedelta(hours=25)
    await _idle(league, SIGNING_UP, idle_since)
    await _idle(league, OTHER, idle_since)
    league.remove_channel(KEVIN_CHANNEL)
    await signing_up(league, CORRECTING, state="AWAITING_CORRECTION_PARAMETER")
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED' WHERE discord_user_id = ?",
        str(CORRECTING),
    )
    await league.switch("signup", False)
    logged = league.log()

    assert await run_signup_start_up(league.bot, on=False) == []
    await run_queue(league.bot)

    assert await _changes_of(league, END_KIND) == []
    assert await _changes_of(league, "signup.correction.lapse") == []
    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert await _driver_state(league, OTHER) == "PENDING_SIGNUP_COMPLETION"
    assert await _driver_state(league, CORRECTING) == "AWAITING_CORRECTION_PARAMETER"
    for user_id in (SIGNING_UP, OTHER, CORRECTING):
        assert await _wizard(league, user_id) is not None
    assert _armed(league, INACTIVITY_TIMER) == []
    assert _expired(league, OTHER) == []
    assert league.log() == logged


# ---------------------------------------------------------------------------
# A member leaving mid-signup (C80)
# ---------------------------------------------------------------------------

MEMBER_LEFT_KIND = "signup.member_left"
#: A change of the test's own on Kevin's lane, standing for one of his turns.
KEVIN_TURN = "test.kevin_turn"


async def _leave(league: SeasonLeague, user_id: int = SIGNING_UP) -> None:
    """Driver *user_id* leaves the league's server, and the signup cog's listener hears it."""
    from leaguebot.signup.cogs.signup_cog import SignupCog

    cog = SignupCog.__new__(SignupCog)
    cog.bot = league.bot
    await cog.on_member_remove(league._member(user_id))


async def _kevin_signing_up(db: Any, _payload: dict[str, Any]) -> bool:
    """The test turn's `conversation_open`: Kevin's wizard is still running."""
    cursor = await db.execute(
        "SELECT 1 FROM signup_wizard_records WHERE discord_user_id = ? "
        "AND wizard_state != 'UNENGAGED'",
        (str(SIGNING_UP),),
    )
    return await cursor.fetchone() is not None


def _stuck_turn(league: SeasonLeague) -> list[str]:
    """Register `KEVIN_TURN`, a change of the test's own on Kevin's lane: one job posting in his
    channel, which Discord refuses, its conversation read from his wizard's row. Gives the list
    each try that reaches Discord is noted in."""
    from leaguebot.framework.models.change import (
        PlannedStep,
        StepFailedOnDiscord,
        StepKind,
        StepResult,
        Verdict,
    )
    from leaguebot.framework.services.queue.change_types import ChangeType, Step
    from tests.support.change_queue import register

    tries: list[str] = []

    async def act(_ctx: Any) -> StepResult:
        tries.append("post")
        raise StepFailedOnDiscord("Missing Access")

    async def check(_ctx: Any) -> Any:
        return Verdict.go()

    register(league.bot, ChangeType(
        kind=KEVIN_TURN,
        opening=(PlannedStep("post"),),
        steps={"post": Step("post", StepKind.ACT, act)},
        check=check,
        key=lambda _payload: KEVIN_TURN,
        doing=lambda _payload: "Posting Kevin's next question",
        outcome=lambda _ctx: "Posted.",
        lane=lambda _payload: KEVIN_LANE,
        conversation_open=_kevin_signing_up,
    ))
    return tries


async def test_a_member_leaving_ends_their_signup_and_deletes_the_channel_as_jobs(tmp_path):
    """Kevin is part-way through signing up when he leaves the server. Nothing is deleted at once:
    the listener asks the queue for `signup.member_left` as the bot, on the league lane (a member
    leaving counts as a command, A27). When the queue runs he is Not Signed Up, his signup channel
    is deleted and his wizard's row with it, and the log channel records that he left, naming
    him."""
    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now)

    await _leave(league)

    assert league.order == []
    [change] = await _changes_of(league, MEMBER_LEFT_KIND)
    assert (_lane(change), change["origin"]) == ("league", "BOT")

    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert league.order == [f"delete {KEVIN_CHANNEL}"]
    assert await _wizard(league) is None
    assert any("left" in line.lower() and f"<@{SIGNING_UP}>" in line
               for line in league.bot.log_channel.sent)


@pytest.mark.parametrize(("state", "record", "named"), [
    pytest.param("UNASSIGNED", "live", "Liam Lavoie", id="unassigned"),
    pytest.param("ASSIGNED", "live", "Liam Lavoie", id="assigned"),
    pytest.param("ASSIGNED", None, "Liam", id="assigned-no-signup-record"),
    pytest.param(
        "ASSIGNED", "another-season-after", "Liam Lavoie",
        id="assigned-another-season-s-signup-saved-after",
    ),
])
async def test_a_placed_driver_leaving_writes_the_line_through_the_queue(
    tmp_path, state, record, named,
):
    """Liam, approved or placed (*state*), leaves the server. The listener posts nothing itself:
    it asks the queue for `signup.member_left`, whose check admits him, and its save writes the
    one line "Driver left server" naming him by the name he signed up under for the live season
    ("Liam Lavoie"), even where a signup of his for another season was saved after it under
    another name, or by his Discord name ("Liam") where he has no signup record, with his state.
    The save is the line alone: he keeps his state, no timer of his is disarmed and no channel is
    deleted."""
    league = await _league(tmp_path)
    await league.write(
        "UPDATE driver_profiles SET current_state = ? WHERE discord_user_id = ?", state, str(LIAM)
    )
    if record is None:
        await league.write("DELETE FROM signup_records WHERE discord_user_id = ?", str(LIAM))
    else:
        await league.write(
            "UPDATE signup_records SET server_display_name = 'Liam Lavoie' "
            "WHERE discord_user_id = ?", str(LIAM),
        )
    if record == "another-season-after":
        await league.write(
            "INSERT INTO seasons (id, start_date, status, season_number) "
            "VALUES (?, '2025-01-01', 'COMPLETED', 1)", OTHER_SEASON,
        )
        await league.write(
            "INSERT INTO signup_records (created_at, season_id, discord_user_id, "
            "server_display_name) VALUES ('2026-02-01T00:00:00+00:00', "
            "?, ?, 'Liam From Another Season')",
            OTHER_SEASON, str(LIAM),
        )

    await _leave(league, LIAM)

    assert not any("Driver left server" in line for line in league.bot.log_channel.sent)

    await run_queue(league.bot)

    [change] = await _changes_of(league, MEMBER_LEFT_KIND)
    assert (_lane(change), change["state"]) == ("league", "DONE")
    [line] = [line for line in league.bot.log_channel.sent if "Driver left server" in line]
    assert f"Driver left server: **`{named}`** (`<@{LIAM}>`) | state: {state}" in line
    assert await _driver_state(league, LIAM) == state
    assert [call.args for call in league.bot.scheduler_service.disarm.call_args_list
            if str(LIAM) in call.args] == []
    assert league.order == []


async def test_a_member_leaving_whose_signup_record_cannot_be_read_stops_the_league_lane(
    tmp_path, monkeypatch
):
    """Kevin, part-way through signing up, leaves the server, and his signup record cannot be read
    for the line's name. The job that reads it stops the league lane, as any job's fault does,
    rather than write the line under his id: he is still Pending Signup Completion, his channel
    stands, and no line says he left."""
    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now)
    monkeypatch.setattr(
        league.bot.signup_module_service, "get_record",
        AsyncMock(side_effect=RuntimeError("the record could not be read")),
    )

    await _leave(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "name_driver"
    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert league.order == []
    assert not any("Driver left server" in line for line in league.bot.log_channel.sent)


async def test_a_save_that_fails_keeps_the_driver_s_timers(tmp_path, monkeypatch):
    """Kevin, part-way through signing up, leaves the server, and the database fails as the
    queue saves his leaving. The save is rolled back whole, so his timers are kept with it: his
    24 hours of inactivity and his channel's deletion are not disarmed, the league lane stops at
    the save's job, he is still Pending Signup Completion and his channel stands (D5: a timer is
    disarmed by a job after the save, never inside it)."""
    import sqlite3

    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now)
    monkeypatch.setattr(
        league.bot.driver_service, "transition_on",
        AsyncMock(side_effect=sqlite3.OperationalError("database or disk is full")),
    )

    await _leave(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "leave"
    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert league.order == []
    assert [call.args for call in league.bot.scheduler_service.disarm.call_args_list
            if str(SIGNING_UP) in call.args] == []


async def test_a_member_leaving_while_the_queue_is_stopped_keeps_their_channel_until_it_clears(
    tmp_path,
):
    """The league lane is stopped at a job Discord refuses when Kevin, part-way through signing
    up, leaves the server. His leaving waits behind the stop: his signup channel stands, he is
    still Pending Signup Completion and his wizard's row is kept. Once Retry clears the stop, the
    queue runs on: his channel is deleted, he is Not Signed Up and his wizard's row is gone."""
    from tests.support.change_queue import retry_job
    from tests.support.review_league import block_queue

    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now)
    holder = await block_queue(league, lane="league")

    await _leave(league)
    await run_queue(league.bot)

    assert league.order == []
    assert await _driver_state(league) == "PENDING_SIGNUP_COMPLETION"
    assert await _wizard(league) is not None

    holder["fail"] = False
    await retry_job(league.bot, lane="league")

    assert league.order == [f"delete {KEVIN_CHANNEL}"]
    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert await _wizard(league) is None


async def test_a_member_leaving_ends_the_conversation_its_stopped_turn_left_stopped(tmp_path):
    """One of Kevin's turns is stopped on his own lane, at a post in his signup channel Discord
    refuses, when he leaves the server. The league's `signup.member_left` runs regardless: he is
    Not Signed Up and his channel deleted, and the league lane is not stopped. His stopped turn
    stays stopped, the same job (decision 24, "Left stopped"). An admin's Retry on his lane then
    finds it no longer due: nothing more is tried on Discord and his lane is no longer stopped."""
    from tests.support.change_queue import retry_job

    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now)
    tries = _stuck_turn(league)
    await league.bot.change_queue.ask(
        KEVIN_TURN, {}, interaction=member_interaction(league.bot), what="Kevin's turn",
    )
    await run_queue(league.bot)
    job = await stopped_job(league.db_path, KEVIN_LANE)
    assert job is not None and job["name"] == "post"

    await _leave(league)
    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert league.order == [f"delete {KEVIN_CHANNEL}"]
    assert await stopped_job(league.db_path, "league") is None
    still = await stopped_job(league.db_path, KEVIN_LANE)
    assert still is not None and still["id"] == job["id"]

    tried = len(tries)
    await retry_job(league.bot, lane=KEVIN_LANE)

    assert len(tries) == tried
    assert await stopped_job(league.db_path, KEVIN_LANE) is None


# ---------------------------------------------------------------------------
# What an ending leaves behind, carried over from the wizard's own lifecycle tests
# ---------------------------------------------------------------------------


async def test_a_withdrawal_disarms_the_signup_s_24_hours_and_writes_one_withdrawn_line(tmp_path):
    """Kevin presses Cancel Signup part-way through signing up and the queue runs. His 24-hour
    inactivity timer is disarmed, so it cannot later fire against a driver who has withdrawn,
    and the log channel holds exactly one line saying his signup was withdrawn, naming him."""
    league = await _mid_signup(tmp_path)

    await _press_cancel(league)
    await run_queue(league.bot)

    disarmed = [call.args for call in league.bot.scheduler_service.disarm.call_args_list]
    assert (INACTIVITY_TIMER, str(SIGNING_UP)) in disarmed
    withdrawn = [line for line in league.bot.log_channel.sent if "Withdrawn" in line]
    assert len(withdrawn) == 1
    assert f"<@{SIGNING_UP}>" in withdrawn[0]


def _a_save_is_open(db_path: str) -> bool:
    """Whether a save holds the database as this is called: a second one cannot begin."""
    with contextlib.closing(sqlite3.connect(db_path, timeout=0, isolation_level=None)) as asker:
        try:
            asker.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            return True
        asker.execute("ROLLBACK")
        return False


async def test_a_signup_s_end_looks_the_driver_up_before_its_save_not_in_it(tmp_path, monkeypatch):
    """Kevin presses Cancel Signup and the queue runs. The driver is named by a job of his own
    (`name_driver`) before `end`, while no save holds the database, so the save that ends the
    signup waits on no second connection [ARC-DAT-006]; the line it writes still names him."""
    from leaguebot.signup.services import wizard_changes

    league = await _mid_signup(tmp_path)
    held: list[bool] = []
    real = wizard_changes.name_of_member

    async def _spy(bot: Any, member_id: Any) -> str:
        held.append(_a_save_is_open(league.db_path))
        return await real(bot, member_id)

    monkeypatch.setattr(wizard_changes, "name_of_member", _spy)

    await _press_cancel(league)
    await run_queue(league.bot)

    assert held == [False]
    assert _in_order(await _job_names(league, END_KIND), ["name_driver", "end"])
    withdrawn = [line for line in league.bot.log_channel.sent if "Withdrawn" in line]
    assert len(withdrawn) == 1 and f"<@{SIGNING_UP}>" in withdrawn[0]


async def test_an_expiry_for_a_driver_who_has_since_submitted_changes_nothing(tmp_path):
    """Kevin was last active 25 hours ago, but has since given his last answer: his signup awaits
    a manager's approval and his wizard is parked. His 24-hour timer fires and the queue runs.
    He is still Pending Admin Approval: no expiry notice is posted, his channel is not locked and
    no deletion is armed."""
    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now - timedelta(hours=25))
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED' WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    await league.write(
        "UPDATE driver_profiles SET current_state = 'PENDING_ADMIN_APPROVAL' "
        "WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )

    await _timer_callback(league, INACTIVITY_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert _expired(league) == []
    assert not _locked(league)
    assert _armed(league, DELETE_TIMER) == []


async def test_a_restart_asks_no_expiry_of_a_signup_already_ended_or_waiting_on_a_manager(
    tmp_path,
):
    """The bot starts again, a day and more after two signups stopped moving. Kevin's ended
    (withdrawn, lapsed or returned by a close): he is Not Signed Up, his wizard parked. The
    second driver (115) gave his last answer and waits on a manager: Pending Admin Approval, his
    wizard parked. Recovering the wizards asks no expiry of either and arms neither's 24-hour
    timer; when the queue runs nothing is posted in either channel."""
    league = await _league(tmp_path)
    since = league.clock.now - timedelta(hours=30)
    for user_id, state in ((SIGNING_UP, "NOT_SIGNED_UP"), (OTHER, "PENDING_ADMIN_APPROVAL")):
        await _idle(league, user_id, since)
        await league.write(
            "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED' "
            "WHERE discord_user_id = ?",
            str(user_id),
        )
        await league.write(
            "UPDATE driver_profiles SET current_state = ? WHERE discord_user_id = ?",
            state, str(user_id),
        )

    await _recover_wizards(league)
    await run_queue(league.bot)

    assert await _changes_of(league, END_KIND) == []
    assert _armed(league, INACTIVITY_TIMER) == []
    assert league.channel(KEVIN_CHANNEL).texts == []
    assert league.channel(SIGNUP_CHANNEL_BASE + OTHER).texts == []


@pytest.mark.parametrize("state", ["PENDING_ADMIN_APPROVAL", "AWAITING_CORRECTION_PARAMETER"])
async def test_a_member_leaving_while_waiting_on_a_manager_is_cleaned_up_too(tmp_path, state):
    """Kevin has given his last answer, his wizard parked, and waits on a manager: his signup is
    awaiting approval, or a manager has asked him to correct an answer and he has not yet been
    told which. He leaves the server and the queue runs. He is Not Signed Up, his signup channel
    is deleted and his wizard's row with it, as for a driver part-way through the questions."""
    league = await _league(tmp_path)
    await _idle(league, SIGNING_UP, league.clock.now)
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED' WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    await league.write(
        "UPDATE driver_profiles SET current_state = ? WHERE discord_user_id = ?",
        state, str(SIGNING_UP),
    )

    await _leave(league)
    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert league.order == [f"delete {KEVIN_CHANNEL}"]
    assert await _wizard(league) is None


@pytest.mark.parametrize("approved", [False, True], ids=["never signed up", "approved"])
async def test_a_member_leaving_with_no_signup_in_progress_is_left_alone(tmp_path, approved):
    """A member leaves the server with no signup in progress: Kevin, who never signed up, or a
    driver (106) whose signup was approved and who is Unassigned. The listener asks
    `signup.member_left` all the same. When the queue runs, Kevin's is dropped as no longer due
    and writes no line; the approved driver's is done, and writes only the one "Driver left
    server" line. No driver state is written or changed, no channel is deleted, and no signup
    or wizard row is removed."""
    from tests.support.season_league import UNASSIGNED, approved_unplaced

    league = await _league(tmp_path)
    user_id = UNASSIGNED if approved else SIGNING_UP
    if approved:
        await approved_unplaced(league, user_id)
    signups = await league.rows("SELECT * FROM signup_records")

    await _leave(league, user_id)
    await run_queue(league.bot)

    [change] = await _changes_of(league, MEMBER_LEFT_KIND)
    assert change["state"] == ("DONE" if approved else "DROPPED")
    left = [line for line in league.bot.log_channel.sent if "Driver left server" in line]
    assert len(left) == (1 if approved else 0)
    assert await _driver_state(league, user_id) == ("UNASSIGNED" if approved else None)
    assert league.order == []
    assert await league.rows("SELECT * FROM signup_records") == signups


# ---------------------------------------------------------------------------
# A manager's cancellation (#502)
# ---------------------------------------------------------------------------

#: The audit entry a manager's cancellation writes.
CANCEL_AUDIT = "SIGNUP_CANCEL"
#: The reason manager 77 gives on the form, where they give one.
CANCEL_REASON = "Signed up twice by mistake"


async def _ask_cancel(league: SeasonLeague, user_id: int = SIGNING_UP) -> Any:
    """`/signup cancel user:<driver user_id>`, as league manager Admin (77) runs it: the
    interaction. A form it opens is kept on `send_modal`; the queue is not run."""
    from leaguebot.signup.cogs.signup_cog import SignupCog
    from tests.support.change_queue import tier_member
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    asked = interaction(
        league.bot, "signup cancel",
        user=tier_member("manager", member_id=REVIEWER, display_name="Admin"),
    )
    asked.guild = league.guild
    asked.response.send_modal = AsyncMock()
    await undecorate(SignupCog.signup_cancel)(
        SignupCog(league.bot), asked, league._member(user_id)
    )
    return asked


async def _submit_cancel(league: SeasonLeague, asked: Any, reason: str | None = None) -> Any:
    """Admin submits the form *asked* opened, giving *reason* (none: the field left empty): the
    form's interaction. The queue is not run."""
    from tests.support.settings_league import interaction

    form = asked.response.send_modal.await_args.args[0]
    form.reason._value = reason or ""
    submitted = interaction(league.bot, None, user=asked.user)
    submitted.guild = league.guild
    await form.on_submit(submitted)
    return submitted


async def _cancel(league: SeasonLeague, reason: str | None = None,
                  user_id: int = SIGNING_UP) -> Any:
    """`/signup cancel` of *user_id*, its form submitted with *reason*: the form's
    interaction. The queue is not run."""
    return await _submit_cancel(league, await _ask_cancel(league, user_id), reason)


async def _cancel_audits(league: SeasonLeague) -> list[dict[str, Any]]:
    from tests.support.settings_league import audit_rows

    return [row for row in await audit_rows(league.db_path) if row["change_type"] == CANCEL_AUDIT]


def _cancelled(league: SeasonLeague) -> list[str]:
    return [text for text in league.channel(KEVIN_CHANNEL).texts if "cancelled" in text.lower()]


def _told_admin(submitted: Any) -> str:
    """Everything Admin was told on submitting the form: its acknowledgement and its updates."""
    from tests.support.settings_league import said

    return "\n".join(said(submitted))


def _refusal_lines(league: SeasonLeague) -> list[str]:
    return [line for line in league.bot.log_channel.sent
            if line.startswith("⛔") and "refused for" in line]


@pytest.mark.parametrize(
    "state, reason",
    [
        pytest.param("PENDING_SIGNUP_COMPLETION", CANCEL_REASON, id="filling-in"),
        pytest.param("PENDING_ADMIN_APPROVAL", CANCEL_REASON, id="awaiting-review"),
        pytest.param("AWAITING_CORRECTION_PARAMETER", CANCEL_REASON, id="awaiting-a-field"),
        pytest.param("PENDING_DRIVER_CORRECTION", CANCEL_REASON, id="correcting"),
        pytest.param("PENDING_ADMIN_APPROVAL", None, id="awaiting-review-no-reason"),
    ],
)
async def test_a_manager_s_cancellation_ends_the_signup_tells_the_driver_and_holds_the_channel(
    tmp_path, state, reason,
):
    """Kevin's signup is under way at *state*, his signup channel (6405) standing. League manager
    Admin (77) runs `/signup cancel` of Kevin and submits the form with *reason* (or none). When
    the queue runs, Kevin is Not Signed Up and his wizard ended; a `signup.end` on the league lane
    asked back a `signup.closing` on his channel's lane; his channel is told once that Admin
    cancelled his signup, with the reason where one was given; his typing there is revoked, the
    channel's deletion armed a day on, and his 24-hour and correction-window timers disarmed. The
    log channel holds one "Signup | Cancelled" line naming Admin and Kevin (and the reason); one
    `SIGNUP_CANCEL` audit entry by Admin records Kevin, his state before and Not Signed Up after;
    and Admin is told the signup was cancelled."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state=state)
    _held(league, KEVIN_CHANNEL)

    submitted = await _cancel(league, reason)
    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert (await _wizard(league))["wizard_state"] == "UNENGAGED"
    [end] = await _changes_of(league, END_KIND)
    [closing] = await _changes_of(league, CLOSING_KIND)
    assert (_lane(end), _lane(closing)) == ("league", KEVIN_LANE)
    assert end["id"] < closing["id"]
    [told] = _cancelled(league)
    assert f"<@{SIGNING_UP}>" in told and "cancelled by **`Admin`**." in told
    assert (reason in told) if reason else ("Reason" not in told)
    assert _locked(league)
    assert _armed(league, DELETE_TIMER) == [
        (DELETE_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))
    ]
    disarmed = [call.args for call in league.bot.scheduler_service.disarm.call_args_list]
    assert (INACTIVITY_TIMER, str(SIGNING_UP)) in disarmed
    assert (CORRECTION_TIMER, str(SIGNING_UP)) in disarmed
    [line] = [line for line in league.bot.log_channel.sent if "| Signup | Cancelled" in line]
    assert f"<@{REVIEWER}>" in line and f"<@{SIGNING_UP}>" in line
    assert (reason in line) if reason else ("reason:" not in line)
    [entry] = await _cancel_audits(league)
    assert entry["actor_id"] == REVIEWER
    assert entry["old_value"] == {"state": state, "discord_user_id": str(SIGNING_UP)}
    assert entry["new_value"] == {"new_state": "NOT_SIGNED_UP", "reason": reason}
    assert "✅ Signup cancelled." in _told_admin(submitted)


async def test_a_league_manager_may_cancel_their_own_signup(tmp_path):
    """League manager Admin (77) is signing up too, their signup awaiting review. Admin runs
    `/signup cancel` of themselves and submits the form with no reason. Nothing refuses it:
    when the queue runs, Admin is Not Signed Up, one `SIGNUP_CANCEL` audit entry by Admin names
    Admin as the driver, and Admin is told the signup was cancelled (a league manager
    may cancel their own signup, [SGN-END-013])."""
    league = await _league(tmp_path)
    await signing_up(league, REVIEWER, state="PENDING_ADMIN_APPROVAL")

    asked = await _ask_cancel(league, REVIEWER)
    asked.response.send_modal.assert_awaited_once()
    submitted = await _submit_cancel(league, asked)
    await run_queue(league.bot)

    assert await _driver_state(league, REVIEWER) == "NOT_SIGNED_UP"
    [entry] = await _cancel_audits(league)
    assert entry["actor_id"] == REVIEWER
    assert entry["old_value"] == {"state": "PENDING_ADMIN_APPROVAL", "discord_user_id": str(REVIEWER)}
    assert _refusal_lines(league) == []
    assert "✅ Signup cancelled." in _told_admin(submitted)


async def _approved_meanwhile(league: SeasonLeague) -> None:
    await league.write(
        "UPDATE driver_profiles SET current_state = 'UNASSIGNED' WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )


async def _signup_off_meanwhile(league: SeasonLeague) -> None:
    await league.switch("signup", False)


@pytest.mark.parametrize(
    "meanwhile, state_after",
    [
        pytest.param(_approved_meanwhile, "UNASSIGNED", id="approved-meanwhile"),
        pytest.param(_signup_off_meanwhile, "PENDING_ADMIN_APPROVAL", id="signup-off-meanwhile"),
    ],
)
async def test_a_cancellation_is_judged_again_when_its_turn_comes(tmp_path, meanwhile, state_after):
    """Kevin's signup awaits review, his signup channel standing. Admin (77) runs `/signup cancel`
    of Kevin and submits the form; before the queue runs, another manager approves Kevin
    (Unassigned), or the signup module is switched off. When the queue runs the cancellation is
    refused: Admin is told why, one refusal line is written, Kevin stays as the meanwhile left him,
    his channel is told nothing, and no audit entry is written."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    _held(league, KEVIN_CHANNEL)

    submitted = await _cancel(league, CANCEL_REASON)
    await meanwhile(league)
    await run_queue(league.bot)

    assert "⛔" in _told_admin(submitted) and "✅" not in _told_admin(submitted)
    assert len(_refusal_lines(league)) == 1
    assert await _driver_state(league) == state_after
    assert league.channel(KEVIN_CHANNEL).texts == []
    assert await _cancel_audits(league) == []


async def test_a_cancellation_whose_signup_channel_is_gone_ends_the_signup_and_posts_nothing(
    tmp_path,
):
    """Kevin is part-way through signing up, his wizard naming signup channel 6405, which has been
    deleted from the server. Admin (77) runs `/signup cancel` of Kevin and submits the form. When
    the queue runs, Kevin is Not Signed Up, one `SIGNUP_CANCEL` audit entry is written, Admin is
    told the signup was cancelled, no lane is left stopped, and nothing is posted apart from the
    cancellation's line in the log channel: no channel on the server, the interaction channel
    included, is sent anything, and no channel is created in place of Kevin's."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_SIGNUP_COMPLETION")
    league.channels.pop(KEVIN_CHANNEL)
    sends_before = [event for event in league.events if event[0] == "send"]
    interaction_before = list(league.bot.interaction_channel.sent)

    submitted = await _cancel(league, CANCEL_REASON)
    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert len(await _cancel_audits(league)) == 1
    assert "✅ Signup cancelled." in _told_admin(submitted)
    assert await stopped_job(league.db_path, "league") is None
    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    assert [event for event in league.events if event[0] == "send"] == sends_before
    assert league.bot.interaction_channel.sent == interaction_before
    assert KEVIN_CHANNEL not in league.channels and league.created == []


async def test_signup_cancel_opens_a_one_field_form_and_asks_nothing_until_it_is_submitted(
    tmp_path,
):
    """Kevin's signup awaits review, his signup channel (6405) standing. League manager Admin (77)
    runs `/signup cancel` of Kevin and leaves the form unsubmitted. One form opens, holding one
    field alone: an optional, multi-line reason with a length limit. Nothing is asked of the queue,
    and once it runs Kevin still awaits review, his channel is told nothing and no line is
    written: closing the form records nothing."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    _held(league, KEVIN_CHANNEL)

    asked = await _ask_cancel(league)
    await run_queue(league.bot)

    [call] = asked.response.send_modal.await_args_list
    form = call.args[0]
    assert [item for item in form.children] == [form.reason]
    assert form.reason.required is False
    assert form.reason.style == discord.TextStyle.paragraph
    assert isinstance(form.reason.max_length, int)
    assert await change_rows(league.db_path) == []
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert league.channel(KEVIN_CHANNEL).texts == []
    assert league.bot.log_channel.sent == []


async def _not_signed_up(league: SeasonLeague) -> int:
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (?, ?, 'NOT_SIGNED_UP', 0)",
        profile_id(SIGNING_UP), str(SIGNING_UP),
    )
    return SIGNING_UP


async def _no_profile(_league: SeasonLeague) -> int:
    return SIGNING_UP


async def _unassigned(league: SeasonLeague) -> int:
    await approved_unplaced(league, UNASSIGNED)
    return UNASSIGNED


async def _assigned(_league: SeasonLeague) -> int:
    return LIAM


@pytest.mark.parametrize(
    "driver, state, names_driver_reject",
    [
        pytest.param(_not_signed_up, "NOT_SIGNED_UP", False, id="not-signed-up"),
        pytest.param(_no_profile, None, False, id="no-profile"),
        pytest.param(_unassigned, "UNASSIGNED", True, id="unassigned"),
        pytest.param(_assigned, "ASSIGNED", False, id="assigned"),
    ],
)
async def test_a_cancellation_of_a_driver_with_no_signup_in_progress_is_refused_before_the_form(
    tmp_path, driver, state, names_driver_reject,
):
    """Admin (77) runs `/signup cancel` of a member with no signup under way: Kevin Not Signed Up,
    or with no driver profile at all; a driver approved and not yet placed (Unassigned); or Liam,
    placed in a seat (Assigned). No form opens: Admin is told why, the approved-and-unplaced
    driver's refusal pointing to `/driver reject` and the placed driver's not, and naming the driver
    by their mention, which is not in code, so that it shows as the driver; and one refusal line
    names the command and gives the same reason. Nothing is asked of the queue and the member's
    status is unchanged."""
    league = await _league(tmp_path)
    user_id = await driver(league)

    asked = await _ask_cancel(league, user_id)
    await run_queue(league.bot)

    asked.response.send_modal.assert_not_awaited()
    reply = _told_admin(asked)
    assert "⛔" in reply
    assert f"<@{user_id}>" in reply and f"`<@{user_id}>" not in reply
    [line] = _refusal_lines(league)
    assert line.startswith("⛔ `/signup cancel` refused for `Admin` (")
    assert ("/driver reject" in reply) is names_driver_reject
    assert ("/driver reject" in line) is names_driver_reject
    assert await change_rows(league.db_path) == []
    assert await _driver_state(league, user_id) == state


async def _expiry_not_due_ahead(league: SeasonLeague) -> None:
    """Kevin part-way through signing up, his last answer 24 hours and a minute ago: his timer
    fires and his expiry, due as it is asked, is queued. Kevin's answer is then saved, so the
    expiry will prove not due when its turn comes. The queue is not run."""
    await _idle(league, SIGNING_UP, league.clock.now - timedelta(hours=24, minutes=1))
    await _timer_callback(league, INACTIVITY_TIMER)(str(SIGNING_UP))
    assert [change["state"] for change in await _changes_of(league, END_KIND)] == ["QUEUED"]
    await league.write(
        "UPDATE signup_wizard_records SET last_activity_at = ? WHERE discord_user_id = ?",
        league.clock.now.isoformat(), str(SIGNING_UP),
    )


async def _withdrawal_ahead(league: SeasonLeague) -> None:
    """Kevin part-way through signing up, his channel standing, presses Cancel Signup. The queue
    is not run."""
    await signing_up(league, SIGNING_UP, state="PENDING_SIGNUP_COMPLETION")
    _held(league, KEVIN_CHANNEL)
    await _press_cancel(league)


@pytest.mark.parametrize(
    "ahead, cancels",
    [
        pytest.param(_expiry_not_due_ahead, True, id="expiry-not-due-ahead"),
        pytest.param(_withdrawal_ahead, False, id="withdrawal-ahead"),
    ],
)
async def test_a_cancellation_asked_behind_an_expiry_that_proves_not_due_still_cancels(
    tmp_path, ahead, cancels,
):
    """Kevin is part-way through signing up and another ending of his signup waits on the queue: his
    expiry, asked when his 24 hours ran out but due no longer, an answer of his having been saved
    since, or his own withdrawal. Admin (77) runs `/signup cancel` of Kevin and submits the form; it
    is queued, not refused as a repeat of the ending ahead. When the queue runs, Kevin is Not Signed
    Up. Behind the expiry, which proves not due, the cancellation goes ahead: one
    "Signup | Cancelled" line, one `SIGNUP_CANCEL` audit entry, his channel told once and Admin told
    it was cancelled. Behind the withdrawal, which ends the signup first, the cancellation is
    refused by its own check as Kevin having no signup in progress: Admin is told so, one refusal
    line is written, and no line, audit entry or notice of a cancellation follows."""
    league = await _league(tmp_path)
    await ahead(league)

    submitted = await _cancel(league, CANCEL_REASON)
    await run_queue(league.bot)

    reply = _told_admin(submitted)
    assert "already been asked for" not in reply
    assert await _driver_state(league) == "NOT_SIGNED_UP"
    cancel_lines = [line for line in league.bot.log_channel.sent
                    if "| Signup | Cancelled" in line]
    if cancels:
        assert len(cancel_lines) == 1
        assert len(await _cancel_audits(league)) == 1
        assert len(_cancelled(league)) == 1
        assert _expired(league) == []
        assert "✅ Signup cancelled." in reply
    else:
        assert cancel_lines == []
        assert await _cancel_audits(league) == []
        assert _cancelled(league) == []
        assert "⛔" in reply and "no signup in progress" in reply and "✅" not in reply
        assert len(_refusal_lines(league)) == 1


# ---------------------------------------------------------------------------
# An ending asked behind another ending of the same driver (#502)
# ---------------------------------------------------------------------------


async def _reject_asked(league: SeasonLeague) -> Any:
    """Manager 77 has pressed Reject on Kevin's review panel (the press deferred and parked as the
    button parks it) and types "Lap time not credible" in Kevin's channel, which the review cog
    hears: a rejection is asked of the queue, which is not run. Gives the stored press."""
    from leaguebot.signup.cogs.admin_review_cog import AdminReviewCog
    from leaguebot.signup.services.signup_views import _PENDING_REASONS
    from tests.support.change_queue import typed_message

    manager = league._member(REVIEWER)
    manager.bot = False
    press = member_interaction(league.bot, user=manager)
    press.guild = league.guild
    press.channel_id = KEVIN_CHANNEL
    await press.response.defer(ephemeral=True)
    press.followup.send.return_value = MagicMock(edit=press.edit_original_response)
    _PENDING_REASONS[(KEVIN_CHANNEL, REVIEWER)] = {
        "action": "reject",
        "discord_user_id": str(SIGNING_UP),
        "actor": manager,
        "guild": league.guild,
        "interaction": press,
        "followup": press.followup,
    }
    reason = typed_message(league.channel(KEVIN_CHANNEL), manager, REASON,
                           created_at=league.clock.now)
    reason.guild = league.guild
    try:
        await AdminReviewCog(league.bot).on_message(reason)
    finally:
        _PENDING_REASONS.clear()
    return press


async def _signup_audits(league: SeasonLeague) -> list[str]:
    """The kinds of the signup audit entries written, in order."""
    from tests.support.settings_league import audit_rows

    return [row["change_type"] for row in await audit_rows(league.db_path)
            if row["change_type"].startswith("SIGNUP_")]


@pytest.mark.parametrize(
    "first, second, refusal, audited, rejections, withdrawals",
    [
        pytest.param(_reject_asked, _press_cancel, "This signup has already ended.",
                     "SIGNUP_REJECT", 1, 0, id="withdrawal-behind-rejection"),
        pytest.param(_press_cancel, _reject_asked,
                     "This signup has moved on since you pressed Reject.",
                     "SIGNUP_WITHDRAW", 0, 1, id="rejection-behind-withdrawal"),
    ],
)
async def test_an_ending_asked_behind_another_that_ends_the_signup_is_refused_at_its_turn(
    tmp_path, first, second, refusal, audited, rejections, withdrawals,
):
    """Kevin's signup awaits review, his signup channel (6405) standing. One ending of it is asked
    and, before the queue runs, a second: manager 77 rejects it (typing the reason) and Kevin then
    presses Cancel Signup; or Kevin presses Cancel Signup and 77 then types a Reject reason. The
    second is queued, never answered that it "has already been asked for". When the queue runs the
    first ends the signup: Kevin is Not Signed Up, his channel gets the first's notice alone
    (rejected, or withdrawn), and the first's audit entry alone is written. The second is refused by
    its own check when its turn comes: Kevin is told his signup has already ended, or 77 that the
    signup has moved on since they pressed Reject."""
    league = await _league(tmp_path)
    await signing_up(league, SIGNING_UP, state="PENDING_ADMIN_APPROVAL")
    _held(league, KEVIN_CHANNEL)

    await first(league)
    press = await second(league)
    await run_queue(league.bot)

    told = "\n".join((_answered(press), _said_to(press)))
    assert "already been asked for" not in told, told
    assert refusal in told, told
    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert len(_rejected(league)) == rejections
    assert len(_told(league)) == withdrawals
    assert await _signup_audits(league) == [audited]


async def test_a_withdrawal_asked_behind_an_expiry_that_proves_not_due_goes_through(tmp_path):
    """Kevin is part-way through signing up and his 24 hours have run out: his timer fires and his
    expiry is queued, then an answer of his is saved, so it is due no longer. Before the queue runs
    Kevin presses Cancel Signup: the withdrawal is queued, never answered that it "has already been
    asked for". When the queue runs the expiry proves not due and the withdrawal goes ahead: Kevin is
    Not Signed Up, his channel is told once that he withdrew and never that his signup expired, and
    one `SIGNUP_WITHDRAW` audit entry is written."""
    league = await _league(tmp_path)
    await _expiry_not_due_ahead(league)

    press = await _press_cancel(league)
    await run_queue(league.bot)

    assert "already been asked for" not in _answered(press)
    assert await _driver_state(league) == "NOT_SIGNED_UP"
    assert len(_told(league)) == 1
    assert _expired(league) == []
    assert await _signup_audits(league) == ["SIGNUP_WITHDRAW"]


async def test_a_long_welcome_left_part_posted_is_removed_before_it_is_posted_again(
    tmp_path, monkeypatch,
):
    """Kevin presses Sign Up, and the welcome with its first question runs to more than one
    message. Discord takes its first, refuses the second and will not delete the first: the queue
    stops at `post_welcome`. Once Discord answers again, Retry deletes the message left standing
    before it posts the welcome, so the welcome stands once."""
    from leaguebot.signup.services.wizard_service import WizardService

    question = "\n".join(f"Item {n:03} " + "x" * 60 for n in range(40))
    monkeypatch.setattr(
        WizardService, "_prompt_for_state", staticmethod(lambda *_a, **_k: question))
    league = await _league(tmp_path)
    create = league.guild.create_text_channel.side_effect
    made: list[Any] = []

    async def _create(*args: Any, **kwargs: Any) -> Any:
        held = await create(*args, **kwargs)
        held.fail_when = lambda content, _kwargs: "Item 039" in content
        held.message_delete_fails = http_error(text="Discord is down")
        made.append(held)
        return held

    league.guild.create_text_channel.side_effect = _create

    await _press_sign_up(league)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_welcome"
    [held] = made
    assert [m for m in held.messages.values() if "Item 000" in m.content]

    held.fail_when = None
    held.message_delete_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len([m for m in held.messages.values() if "Item 000" in m.content]) == 1
    assert len([m for m in held.messages.values() if "Item 039" in m.content]) == 1


async def test_a_long_welcome_posted_but_not_recorded_stands_once_after_a_retry(
    tmp_path, monkeypatch,
):
    """Kevin presses Sign Up, and the welcome with its first question runs to more than one
    message. It is posted whole, saving that it was posted fails once, as a fault of the database
    would, and the queue stops at `post_welcome`. Retried, the messages of the first try are
    deleted before the welcome is posted again, so it stands once."""
    import dataclasses

    from leaguebot.signup.services.wizard_service import WizardService

    question = "\n".join(f"Item {n:03} " + "x" * 60 for n in range(40))
    monkeypatch.setattr(
        WizardService, "_prompt_for_state", staticmethod(lambda *_a, **_k: question))
    league = await _league(tmp_path)
    create = league.guild.create_text_channel.side_effect
    made: list[Any] = []

    async def _create(*args: Any, **kwargs: Any) -> Any:
        made.append(await create(*args, **kwargs))
        return made[-1]

    league.guild.create_text_channel.side_effect = _create
    queue = league.bot.change_queue
    change_type = queue._type("signup.start")
    failed: list[bool] = []

    async def _record_fails_once(db: Any, ctx: Any, result: Any) -> None:
        if not failed:
            failed.append(True)
            raise RuntimeError("disk I/O error")

    queue.register(dataclasses.replace(change_type, steps={
        **change_type.steps,
        "post_welcome": dataclasses.replace(
            change_type.steps["post_welcome"], record=_record_fails_once,
        ),
    }))

    await _press_sign_up(league)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_welcome"
    [held] = made
    assert len([m for m in held.messages.values() if "Item" in m.content]) > 1

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len([m for m in held.messages.values() if "Item 000" in m.content]) == 1
    assert len([m for m in held.messages.values() if "Item 039" in m.content]) == 1
