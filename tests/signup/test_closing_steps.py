"""Signup's own closing jobs: the closing notice in a driver's signup channel, the lock, and the
channel's deletion a day on, as the `signup.closing` change runs them on the driver's lane (#439,
slice 6b, C66).

They are three jobs, `signup_notice`, `close_signup` and `arm_deletion`, which a
league change that ended a driver's signup (Withdraw, Approve, a Reject reason) asks back of the
driver's lane; a refused notice stops that lane alone, with Retry and Discard.

The league is `tests.support.season_league`'s `ongoing_league` with signups open: season 3
ongoing, Kevin (105) part-way through signing up with his signup channel (6405) standing. The
change is asked here as the bot, as the league change that hands it back would ask it.

Last, the jobs a season's end plans to close the window in the signup channel.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from tests.support.change_queue import (
    change_rows,
    http_error,
    posted_earlier,
    read_back,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.review_league import channel
from tests.support.season_league import (
    BOT_USER_ID,
    SIGNING_UP,
    SIGNUP_CHANNEL_BASE,
    SeasonLeague,
    ongoing_league,
    signing_up,
)

#: The lane change that closes a driver's signup in their channel.
CLOSING_KIND = "signup.closing"
#: The timer that deletes a held signup channel a day on.
TIMER = "signup_channel_delete"
#: A second driver part-way through signing up, with a channel of his own.
OTHER = 107
#: Each driver's signup channel and its lane.
KEVIN_CHANNEL = SIGNUP_CHANNEL_BASE + SIGNING_UP
OTHER_CHANNEL = SIGNUP_CHANNEL_BASE + OTHER
KEVIN_LANE = f"channel:{KEVIN_CHANNEL}"
OTHER_LANE = f"channel:{OTHER_CHANNEL}"
#: The closing notice the league change hands over.
NOTICE = "Your signup has been withdrawn. This channel will be deleted in 24 hours."
#: What stands in Kevin's signup channel from earlier, by message id: a question carrying only
#: Cancel Signup, the platform question, the review panel, a correction's field choices, a line
#: the bot posted with no buttons, and a message Kevin typed.
QUESTION, PLATFORM_QUESTION, PANEL, CHOICES, PLAIN_LINE, TYPED = range(7001, 7007)
#: Those of them that carry buttons.
WITH_BUTTONS = (QUESTION, PLATFORM_QUESTION, PANEL, CHOICES)


async def _signup_so_far(
    league: SeasonLeague, *, edit_fails: dict[int, BaseException] | None = None,
) -> dict[int, Any]:
    """Seed Kevin's signup channel with what stands in it from earlier (`QUESTION` to `TYPED`),
    the edits of those named in *edit_fails* refused as given, and give each message by id."""
    from leaguebot.signup.models.signup_module import WizardState
    from leaguebot.signup.services.signup_views import AdminReviewView, CorrectionParameterView
    from leaguebot.signup.services.wizard_service import build_step_view

    driver = str(SIGNING_UP)
    signup, config, drivers = MagicMock(), MagicMock(), MagicMock()
    services = {"signup": signup, "config": config, "drivers": drivers}
    views: dict[int, discord.ui.View | None] = {
        QUESTION: build_step_view(MagicMock(), WizardState.COLLECTING_NATIONALITY, driver,
                                  **services),
        PLATFORM_QUESTION: build_step_view(MagicMock(), WizardState.COLLECTING_PLATFORM, driver,
                                           **services),
        PANEL: AdminReviewView(driver, signup=signup, drivers=drivers, config=config,
                               router=MagicMock()),
        CHOICES: CorrectionParameterView(driver, signup=signup, config=config),
        PLAIN_LINE: None,
        TYPED: None,
    }
    chan = league.channel(KEVIN_CHANNEL)
    fails = edit_fails or {}
    return {
        message_id: posted_earlier(
            chan, message_id, author=SIGNING_UP if message_id == TYPED else BOT_USER_ID,
            content="Finnish" if message_id == TYPED else f"posting {message_id}",
            view=view, edit_fails=fails.get(message_id),
        )
        for message_id, view in views.items()
    }


async def _league(tmp_path: Any) -> SeasonLeague:
    """Season 3 ongoing with signups open; Kevin (105) and a second driver (107) part-way through
    signing up, each with their signup channel standing, Discord's permission edits recorded and
    the channel read back as it stands."""
    league = await ongoing_league(tmp_path, signups_open=True)
    for user_id in (SIGNING_UP, OTHER):
        await signing_up(league, user_id)
        cid = SIGNUP_CHANNEL_BASE + user_id
        held = league._recording(channel(cid, league.events))
        held.guild = league.guild
        held.set_permissions = AsyncMock()
        read_back(held)
        league.channels[cid] = held
    return league


async def _ask_closing(league: SeasonLeague, user_id: int = SIGNING_UP) -> int | None:
    from leaguebot.framework.models.change import ChangeOrigin

    return await league.bot.change_queue.ask(
        CLOSING_KIND,
        {"user_id": str(user_id), "channel_id": SIGNUP_CHANNEL_BASE + user_id,
         "notice": NOTICE},
        what=f"closing the signup of <@{user_id}>",
        origin=ChangeOrigin.BOT,
    )


async def _closing(league: SeasonLeague, user_id: int = SIGNING_UP) -> dict[str, Any]:
    [change] = [row for row in await change_rows(league.db_path)
                if row["kind"] == CLOSING_KIND and _user_of(row) == str(user_id)]
    return change


def _user_of(change: dict[str, Any]) -> str | None:
    """The account a closing change's payload names."""
    payload = change.get("payload")
    data = json.loads(payload) if isinstance(payload, str) else (payload or {})
    return str(data["user_id"]) if data.get("user_id") is not None else None


def _lane(change: dict[str, Any]) -> str:
    return change.get("lane") or "league"


def _armed(league: SeasonLeague) -> list[tuple[Any, ...]]:
    return [call.args for call in league.bot.scheduler_service.arm_once.call_args_list
            if call.args and call.args[0] == TIMER]


def _locked(league: SeasonLeague, cid: int = KEVIN_CHANNEL) -> bool:
    """Whether the driver's typing was revoked in *cid*."""
    return any(call.kwargs.get("send_messages") is False
               for call in league.channel(cid).set_permissions.call_args_list)


def _notices(league: SeasonLeague, cid: int = KEVIN_CHANNEL) -> list[str]:
    return [text for text in league.channel(cid).texts if text == NOTICE]


async def test_a_closing_notice_refused_stops_the_queue(tmp_path):
    """Kevin's signup has ended and Discord refuses every post in his signup channel. The closing
    change is asked and the queue runs: it stops at `signup_notice`, with no notice posted, his
    typing not revoked and no deletion armed, so a Retry finds the channel as it was. Once the
    channel takes posts again, Retry posts the notice, locks the channel and arms its deletion."""
    league = await _league(tmp_path)
    league.channel(KEVIN_CHANNEL).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )

    await _ask_closing(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, KEVIN_LANE)
    assert job is not None and job["name"] == "signup_notice"
    assert _notices(league) == []
    assert not _locked(league)
    assert _armed(league) == []

    league.channel(KEVIN_CHANNEL).send_fails = None
    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    assert len(_notices(league)) == 1
    assert _locked(league)
    assert len(_armed(league)) == 1


async def test_close_signup_takes_every_signup_button_down_locks_the_channel_and_asks_its_deletion_a_day_on(
    tmp_path,
):
    """Kevin's signup has ended. His signup channel holds, from earlier, a question carrying only
    Cancel Signup, the platform question, the review panel, a correction's nine field choices, a
    line the bot posted with no buttons and a message Kevin typed. The closing change is asked and
    the queue runs: its jobs `signup_notice`, `close_signup` and `arm_deletion` are done in that
    order, and no other; each of the four messages with buttons is edited once to carry none,
    notifying no one, while the plain line and Kevin's message are left as they were; the notice is
    posted in his signup channel, notifying neither everyone nor any role; his typing there is
    revoked; and the channel's deletion is armed, keyed to his account, a day after the job ran."""
    league = await _league(tmp_path)
    earlier = await _signup_so_far(league)

    await _ask_closing(league)
    await run_queue(league.bot)

    change = await _closing(league)
    jobs = await step_rows(league.db_path, change["id"])
    assert [job["name"] for job in jobs] == ["signup_notice", "close_signup", "arm_deletion"]
    assert all(job["done_at"] for job in jobs)
    assert len(_notices(league)) == 1
    [send] = [call for call in league.channel(KEVIN_CHANNEL).send.call_args_list
              if (call.args[0] if call.args else call.kwargs.get("content")) == NOTICE]
    mentions = send.kwargs.get("allowed_mentions")
    assert mentions is not None and mentions.everyone is False and mentions.roles is False
    assert _locked(league)
    assert _armed(league) == [(TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))]
    for message_id in WITH_BUTTONS:
        message = earlier[message_id]
        assert message.components == [], message_id
        [edit] = message.edit.await_args_list
        nobody = edit.kwargs.get("allowed_mentions")
        assert nobody is not None and not (nobody.everyone or nobody.roles or nobody.users)
    for message_id in (PLAIN_LINE, TYPED):
        earlier[message_id].edit.assert_not_awaited()


def _closing_lines(league: SeasonLeague) -> tuple[list[str], list[str]]:
    """The log channel's lines a closing wrote about Kevin's signup channel's buttons: those that
    could not be removed, and those of messages already gone."""
    about = [line for line in league.log().splitlines()
             if f"<#{KEVIN_CHANNEL}>" in line and " | Signup | " in line]
    return ([line for line in about if "⚠️" in line],
            [line for line in about if "already gone" in line])


@pytest.mark.parametrize(("edit_fails", "history_fails", "warned", "gone"), [
    pytest.param(
        {PANEL: http_error(discord.Forbidden, status=403, text="Missing Permissions"),
         QUESTION: http_error(discord.NotFound, status=404, text="Unknown Message")},
        None, 1, 1, id="one edit refused, another message gone",
    ),
    pytest.param(
        {}, http_error(discord.Forbidden, status=403, text="Missing Access"), 1, 0,
        id="the channel not read",
    ),
    pytest.param({}, RuntimeError("not Discord's"), None, None, id="a fault not Discord's"),
])
async def test_buttons_discord_will_not_remove_are_noted_and_the_closing_goes_on(
    tmp_path, edit_fails, history_fails, warned, gone,
):
    """Kevin's signup has ended, his signup channel holding what `_signup_so_far` seeds. The
    closing change is asked and the queue runs.

    Where Discord refuses the review panel's edit (403) and finds the Cancel Signup question
    already gone (404), the closing is done all the same: his lane is not stopped, his typing is
    revoked and the deletion armed; the platform question and the correction choices lose their
    buttons; and the log channel has one ⚠️ line under Signup naming his signup channel and one
    line under Signup naming it and saying messages there were already gone. Where Discord refuses
    to read the channel back (403), the closing is done just the same, with the one ⚠️ line and no
    line of messages gone. A fault that is not Discord's
    refusal stops his lane at `close_signup`, with the deletion not armed."""
    league = await _league(tmp_path)
    earlier = await _signup_so_far(league, edit_fails=edit_fails)
    if history_fails is not None:
        read_back(league.channel(KEVIN_CHANNEL), fails=history_fails)

    await _ask_closing(league)
    await run_queue(league.bot)

    if warned is None:
        job = await stopped_job(league.db_path, KEVIN_LANE)
        assert job is not None and job["name"] == "close_signup"
        assert _armed(league) == []
        return
    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    assert (await _closing(league))["state"] == "DONE"
    assert _locked(league)
    assert len(_armed(league)) == 1
    refused, already_gone = _closing_lines(league)
    assert (len(refused), len(already_gone)) == (warned, gone), league.log()
    if history_fails is None:
        assert earlier[PLATFORM_QUESTION].components == []
        assert earlier[CHOICES].components == []


async def test_a_closing_notice_asked_back_runs_on_the_driver_s_lane_and_a_refusal_stops_only_it(
    tmp_path,
):
    """Kevin's and another driver's signups have both ended; Discord refuses posts in Kevin's
    signup channel alone. Each closing change is asked and the queue runs: Kevin's runs on his
    channel's lane and stops there, while the league lane is not stopped and the other driver's
    closing, on his own channel's lane, is done, his notice posted and his channel locked."""
    league = await _league(tmp_path)
    league.channel(KEVIN_CHANNEL).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )

    await _ask_closing(league)
    await _ask_closing(league, OTHER)
    await run_queue(league.bot)

    kevin, other = await _closing(league), await _closing(league, OTHER)
    assert (_lane(kevin), _lane(other)) == (KEVIN_LANE, OTHER_LANE)
    assert await stopped_job(league.db_path, KEVIN_LANE) is not None
    assert await stopped_job(league.db_path, "league") is None
    assert await stopped_job(league.db_path, OTHER_LANE) is None
    assert other["state"] == "DONE"
    assert len(_notices(league, OTHER_CHANNEL)) == 1
    assert _locked(league, OTHER_CHANNEL)



async def test_every_button_a_signup_channel_carries_is_one_its_closing_takes_down():
    """Every button and menu the bot posts in a driver's signup channel: each question's, whatever
    state the wizard is in (three time slots offered where it asks for availability, two teams
    where it asks for teams, and the member picker where it asks for a teammate), the review panel's Approve, Request Changes and Reject, and each of
    the nine fields a correction offers. Each one is a button or menu a signup's closing takes
    down, so that none stays live once the signup has ended."""
    from leaguebot.signup.models.signup_module import WizardState
    from leaguebot.signup.services.signup_views import (
        AdminReviewView,
        CorrectionParameterView,
        is_signup_channel_button,
    )
    from leaguebot.signup.services.wizard_service import build_step_view
    from tests.signup.test_wizard_availability import _slots

    driver = str(SIGNING_UP)
    signup, config, drivers = MagicMock(), MagicMock(), MagicMock()
    views = [
        build_step_view(MagicMock(), state, driver, ["India Motorsport", "Echo"],
                        slots=_slots(), signup=signup, config=config, drivers=drivers)
        for state in WizardState
    ]
    views.append(AdminReviewView(driver, signup=signup, drivers=drivers, config=config,
                                 router=MagicMock()))
    views.append(CorrectionParameterView(driver, signup=signup, config=config))

    ids = sorted({item.custom_id for view in views for item in view.children
                  if isinstance(item, (discord.ui.Button, discord.ui.Select, discord.ui.UserSelect))
                  and item.custom_id is not None})
    assert {"withdraw_button", "plat_cancel", "avail_pick", "avail_cancel", "tmmate_pick",
            "admin_reject", "correct_notes"} <= set(ids)
    assert [each for each in ids if not is_signup_channel_button(each)] == []


#: The signup channel, and the one the Sign Up button was posted in before `/signup channel`
#: moved it.
SIGNUP_CHANNEL, BUTTON_POSTED_IN = 620, 621
#: The Sign Up button's message.
BUTTON = 6201


@pytest.mark.parametrize(("recorded", "deleted_from"), [
    pytest.param(BUTTON_POSTED_IN, BUTTON_POSTED_IN, id="moved since"),
    pytest.param(None, SIGNUP_CHANNEL, id="no channel recorded"),
])
def test_a_season_end_s_close_deletes_the_button_where_it_was_posted(recorded, deleted_from):
    """A season ends with signups open: the signup channel is 620 and the information message,
    in two parts (6200, then the Sign Up button, 6201), was posted in 621 before the channel was
    moved, or has no channel recorded (a message posted before channels were kept). The jobs the
    close plans delete both parts in one job from 621, or from the present signup channel where
    none is recorded, and post "Signups are now closed" with no channel fixed in advance: the job
    posts in the signup channel as it stands when it runs."""
    from leaguebot.signup.services.closing_steps import (
        DELETE_BUTTON,
        POST_CLOSED,
        window_close_jobs,
    )

    delete, post = window_close_jobs(
        "season end", 0, channel_id=SIGNUP_CHANNEL, button_message_ids=[BUTTON - 1, BUTTON],
        button_channel_id=recorded,
    )

    assert (delete.name, delete.payload["channel_id"], delete.payload["message_ids"]) == (
        DELETE_BUTTON, deleted_from, [BUTTON - 1, BUTTON]
    )
    assert (post.name, post.payload.get("channel_id")) == (POST_CLOSED, None)


async def test_a_long_closing_notice_left_part_posted_is_removed_before_it_is_posted_again(tmp_path):
    """Kevin's signup has ended with a notice too long for one message, as a long rejection reason
    makes it. Discord takes its first message, refuses the second and will not delete the first:
    the closing stops at `signup_notice`. Once Discord answers again, Retry deletes the message
    left standing before it posts the notice, so the notice stands once."""
    from leaguebot.framework.models.change import ChangeOrigin

    league = await _league(tmp_path)
    held = league.channel(KEVIN_CHANNEL)
    notice = "\n".join(f"Item {n:03} " + "x" * 60 for n in range(40))
    held.fail_when = lambda content, _kwargs: "Item 039" in content
    held.message_delete_fails = http_error(text="Discord is down")

    await league.bot.change_queue.ask(
        CLOSING_KIND,
        {"user_id": str(SIGNING_UP), "channel_id": KEVIN_CHANNEL, "notice": notice},
        what="closing Kevin's signup", origin=ChangeOrigin.BOT,
    )
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path, KEVIN_LANE))["name"] == "signup_notice"
    assert [m.content for m in held.messages.values() if "Item 000" in m.content]

    held.fail_when = None
    held.message_delete_fails = None
    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    standing = [m.content for m in held.messages.values() if "Item" in m.content]
    assert "\n".join(standing) == notice


async def test_a_long_closing_notice_posted_but_not_recorded_stands_once_after_a_retry(tmp_path):
    """Kevin's signup has ended with a notice too long for one message. The notice is posted in
    several messages, saving that it was posted fails once, as a fault of the database would, and
    the closing stops at `signup_notice`. Retried, the messages of the first try are deleted before
    the notice is posted again, so it stands once."""
    import dataclasses

    from leaguebot.framework.models.change import ChangeOrigin

    league = await _league(tmp_path)
    held = league.channel(KEVIN_CHANNEL)
    notice = "\n".join(f"Item {n:03} " + "x" * 60 for n in range(40))
    queue = league.bot.change_queue
    change_type = queue._type(CLOSING_KIND)
    failed: list[bool] = []

    async def _record_fails_once(db: Any, ctx: Any, result: Any) -> None:
        if not failed:
            failed.append(True)
            raise RuntimeError("disk I/O error")

    queue.register(dataclasses.replace(change_type, steps={
        **change_type.steps,
        "signup_notice": dataclasses.replace(
            change_type.steps["signup_notice"], record=_record_fails_once,
        ),
    }))

    await queue.ask(
        CLOSING_KIND,
        {"user_id": str(SIGNING_UP), "channel_id": KEVIN_CHANNEL, "notice": notice},
        what="closing Kevin's signup", origin=ChangeOrigin.BOT,
    )
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path, KEVIN_LANE))["name"] == "signup_notice"
    assert len([m for m in held.messages.values() if "Item" in m.content]) > 1

    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    standing = [m.content for m in held.messages.values() if "Item" in m.content]
    assert "\n".join(standing) == notice
