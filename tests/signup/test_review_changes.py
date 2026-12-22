"""A signup's review and correction cycle on the change queue (#439, slice 6b, C84–C87).

Today the review panel's Approve, a reason typed after Request Changes, the choice of what to
correct and the correction's five-minute lapse each change the driver's status and post in their
signup channel at once, off the queue, and the five minutes are an asyncio task from the reason.
On the queue Approve asks `signup.approve` on the league lane — the status, the lap sum written to
the signup record by signup itself (C84), the driver role, granted where it can be and named where
it cannot — which asks back `signup.closing` on the driver's lane for the notice (Q-B). The reason
after Request Changes asks `signup.request_changes` on the league lane, which asks back
`signup.choices` on the driver's lane: the reason deleted, the choices posted, their time saved as
`correction_offered_at`, and the five minutes armed by a job of their own after it (Q23). A choice
asks `signup.correction.choose` on the league lane, judged by when it was pressed, which asks back
`signup.recollect` on the lane. The lapse, asked by its timer or the restart, is the league's whole
(decision 31), and not due where a choice pressed in time is queued.

The league: `setup_league` at Signups, the signup module on and its window open. Kimi (105) has
signed up and his signup awaits approval unless a test says otherwise: his signup record holds
two lap times (1:30.000 and 1:31.500), his signup channel (6405) stands and records what it is
sent, and his wizard's row names it. Manager 77 holds the league's manager role; the league's
driver role is 820.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import discord
import pytest

from tests.support.change_queue import (
    MANAGER_ROLE_ID,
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
    typed_message,
    updated_reply,
)
from tests.support.review_league import channel
from tests.support.season_league import (
    DRIVER_ROLE,
    SEASON_ID,
    SIGNING_UP,
    SIGNUP_CHANNEL_BASE,
    SeasonLeague,
    correction_services,
    review_services,
    setup_league,
    signing_up,
)

#: The changes the review and correction cycle asks, on the league lane and back on the lane.
APPROVE_KIND = "signup.approve"
CLOSING_KIND = "signup.closing"
REQUEST_KIND = "signup.request_changes"
CHOICES_KIND = "signup.choices"
CHOOSE_KIND = "signup.correction.choose"
RECOLLECT_KIND = "signup.recollect"
LAPSE_KIND = "signup.correction.lapse"
#: The timers: the correction's five minutes, the held channel's deletion, the wizard's 24 hours.
CORRECTION_TIMER = "correction_lapse"
DELETE_TIMER = "signup_channel_delete"
INACTIVITY_TIMER = "signup_inactivity"
KIMI_CHANNEL = SIGNUP_CHANNEL_BASE + SIGNING_UP
KIMI_LANE = f"channel:{KIMI_CHANNEL}"
#: A second driver awaiting a correction choice, with a channel of his own.
OTHER = 115
#: The manager reviewing Kimi's signup, and the reason they type after Request Changes.
REVIEWER = 77
REASON = "Lap times look mistyped"
#: Kimi's two lap times, and their sum in milliseconds.
LAP_TIMES = {"1": "1:30.000", "2": "1:31.500"}
LAP_SUM_MS = 181_500
#: Two review panels in Kimi's channel: the earlier one, and the fresh one a correction posted.
EARLIER_PANEL = 880_001
FRESH_PANEL = 880_002
#: What a press on a review panel a fresh one has replaced is told, and what its line gives.
SUPERSEDED = "This review panel has been replaced by a newer one below. Nothing was changed."
#: What a press on a correction choice whose request is over is told, and what its line gives.
ENDED = "This correction request has ended. Nothing was changed."
#: The channel a later signup of Kimi's takes his wizard row over in, his earlier one left behind.
LATER_CHANNEL = KIMI_CHANNEL + 1000


async def _league(tmp_path: Any, *, state: str = "PENDING_ADMIN_APPROVAL",
                  offered_ago: timedelta | None = None) -> SeasonLeague:
    """`setup_league` at Signups, the window open, the driver role set; Kimi at *state*, his
    signup record saved, his channel standing; manager 77 holding the manager role. Where
    *offered_ago* is given the correction choices were posted that long ago, asked for by 77."""
    os.makedirs(str(tmp_path), exist_ok=True)
    league = await setup_league(tmp_path, stage="SIGNUPS", signups_open=True)
    await league.write("UPDATE server_configs SET driver_role_id = ?", DRIVER_ROLE)
    league.roles_held[REVIEWER] = {MANAGER_ROLE_ID}
    await _signed_up(league, SIGNING_UP, state=state, offered_ago=offered_ago)
    return league


async def _signed_up(league: SeasonLeague, user_id: int, *, state: str,
                     offered_ago: timedelta | None = None) -> None:
    """Driver *user_id* at *state*, their wizard unengaged in their signup channel, their signup
    record saved with Kimi's two lap times; the correction choices posted *offered_ago*, asked
    for by 77, where given."""
    await signing_up(league, user_id, state=state)
    cid = SIGNUP_CHANNEL_BASE + user_id
    draft = {"_correction_requested_by": str(REVIEWER)} if offered_ago is not None else {}
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'UNENGAGED', draft_answers_json = ? "
        "WHERE discord_user_id = ?",
        json.dumps(draft), str(user_id),
    )
    await league.write(
        "INSERT INTO signup_records (created_at, season_id, discord_user_id, server_display_name, "
        "nationality, platform, platform_id, driver_type, lap_times_json) "
        "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?, 'British', 'Steam', 'kimi7', 'Full-Time Driver', ?)",
        SEASON_ID, str(user_id), str(user_id), json.dumps(LAP_TIMES),
    )
    if offered_ago is not None:
        await league.write(
            "UPDATE signup_wizard_records SET correction_offered_at = ? WHERE discord_user_id = ?",
            (league.clock.now - offered_ago).isoformat(), str(user_id),
        )
    made = league._recording(channel(cid, league.events))
    made.guild = league.guild
    made.posted = []
    made.set_permissions = AsyncMock()
    league.channels[cid] = made


def _manager(league: SeasonLeague) -> Any:
    manager = league._member(REVIEWER)
    manager.bot = False
    return manager


def _press(league: SeasonLeague, *, at: datetime | None = None) -> Any:
    """Manager 77's press in Kimi's signup channel, made at *at* (now unless given)."""
    press = member_interaction(league.bot, user=_manager(league),
                               created_at=at or league.clock.now)
    press.guild = league.guild
    press.channel_id = KIMI_CHANNEL
    press.channel = league.channel(KIMI_CHANNEL)
    return press


async def _press_approve(league: SeasonLeague) -> Any:
    """Manager 77 presses Approve on Kimi's review panel. The panel is handed the change queue
    when it is built (A23), and the services it reads (#286), never reaching them through the
    bot."""
    from leaguebot.signup.services.signup_views import AdminReviewView

    press = _press(league)
    view = AdminReviewView(str(SIGNING_UP), change_queue=league.bot.change_queue,
                           **review_services(league.bot))
    await view.approve_button.callback(press)
    return press


async def _press_choice(league: SeasonLeague, parameter: str = "nationality", *,
                        on: int | None = None) -> Any:
    """Manager 77 presses *parameter* among the correction choices in Kimi's channel, now, on the
    message *on* where given; otherwise the message pressed carries no id. The choices are handed
    the change queue (A23) and the services they read (#286) when they are built."""
    from leaguebot.signup.services.signup_views import CorrectionParameterView

    press = _press(league)
    if on is not None:
        press.message = discord.Object(id=on)
    view = CorrectionParameterView(str(SIGNING_UP), change_queue=league.bot.change_queue,
                                   **correction_services(league.bot))
    [button] = [item for item in view.children
                if getattr(item, "custom_id", None) == f"correct_{parameter}"]
    await button.callback(press)
    return press


async def _type_reason(league: SeasonLeague) -> tuple[Any, Any]:
    """Manager 77 has pressed Request Changes on Kimi's review panel (the press deferred and
    parked as the button parks it) and types the reason in Kimi's channel, which the review cog
    hears. Gives the stored press and the reason's message."""
    from leaguebot.signup.cogs.admin_review_cog import AdminReviewCog
    from leaguebot.signup.services.signup_views import _PENDING_REASONS

    manager = _manager(league)
    press = _press(league)
    await press.response.defer(ephemeral=True)
    _PENDING_REASONS[(KIMI_CHANNEL, REVIEWER)] = {
        "action": "request_changes",
        "discord_user_id": str(SIGNING_UP),
        "actor": manager,
        "guild": league.guild,
        "interaction": press,
        "followup": press.followup,
    }
    reason = typed_message(league.channel(KIMI_CHANNEL), manager, REASON,
                           created_at=league.clock.now)
    reason.guild = league.guild
    try:
        await AdminReviewCog(league.bot).on_message(reason)
    finally:
        _PENDING_REASONS.clear()
    return press, reason


def _timer_callback(league: SeasonLeague, timer: str) -> Any:
    """The callback the builder registered for *timer*."""
    [callback] = [call.args[1]
                  for call in league.bot.scheduler_service.register_timer.call_args_list
                  if call.args and call.args[0] == timer]
    return callback


def _armed(league: SeasonLeague, timer: str) -> list[tuple[Any, ...]]:
    return [call.args for call in league.bot.scheduler_service.arm_once.call_args_list
            if call.args and call.args[0] == timer]


async def _changes_of(league: SeasonLeague, kind: str) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == kind]


async def _job_names(league: SeasonLeague, kind: str) -> list[str]:
    [change] = await _changes_of(league, kind)
    return [job["name"] for job in await step_rows(league.db_path, change["id"])]


def _lane(change: dict[str, Any]) -> str:
    return change.get("lane") or "league"


def _in_order(seen: list[str], wanted: list[str]) -> bool:
    """Whether *wanted* appear in *seen* in that order, others between them allowed."""
    rest = iter(seen)
    return all(name in rest for name in wanted)


async def _driver_state(league: SeasonLeague, user_id: int = SIGNING_UP) -> str | None:
    rows = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE discord_user_id = ?", str(user_id)
    )
    return str(rows[0]["current_state"]) if rows else None


async def _wizard(league: SeasonLeague) -> dict[str, Any]:
    [row] = await league.rows(
        "SELECT * FROM signup_wizard_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )
    return row


async def _record(league: SeasonLeague) -> dict[str, Any]:
    [row] = await league.rows(
        "SELECT * FROM signup_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )
    return row


def _texts(league: SeasonLeague, user_id: int = SIGNING_UP) -> list[str]:
    return list(league.channel(SIGNUP_CHANNEL_BASE + user_id).texts)


def _sent_with(league: SeasonLeague, view: str) -> list[Any]:
    """The messages posted in Kimi's channel with a view of the class named *view*."""
    return [call for call in league.channel(KIMI_CHANNEL).send.call_args_list
            if type(call.kwargs.get("view")).__name__ == view]


def _choices_message_id(league: SeasonLeague) -> int:
    """The id of the latest message in Kimi's channel carrying correction choices."""
    return max(message_id for message_id, message in league.channel(KIMI_CHANNEL).messages.items()
               if type(message.view).__name__ == "CorrectionParameterView")


def _locked(league: SeasonLeague) -> bool:
    return any(call.kwargs.get("send_messages") is False
               for call in league.channel(KIMI_CHANNEL).set_permissions.call_args_list)


def _answered(press: Any) -> str:
    """All the manager was told: the acknowledgement, then the reply as updated."""
    return "\n".join(part for part in (acknowledgement(press), updated_reply(press)) if part)


# ---------------------------------------------------------------------------
# Approve (C84)
# ---------------------------------------------------------------------------


async def test_approve_saves_grants_the_role_and_tells_the_driver_as_jobs(tmp_path):
    """Manager 77 presses Approve on Kimi's review panel. At once they are answered privately
    that the approval is under way; Kimi is still awaiting approval and holds no role. When the
    queue runs, `signup.approve` runs on the league lane, `approve` before `grant_role`: Kimi is
    Unassigned, not placed (approval says he may race; the placement commands decide where),
    his signup record is marked approved (an approved signup outranks a later one of the
    driver's that was not, #243), and he is given the driver role (820), once. It asks back
    `signup.closing` on Kimi's lane, whose `signup_notice` tells his channel he was approved,
    once, naming the manager in code; his typing there is revoked and the channel's deletion armed
    a day on, the channel itself still standing, since deleting it at once would take the message
    with it. The manager's reply is updated to say the signup was approved."""
    league = await _league(tmp_path)

    press = await _press_approve(league)

    assert acknowledgement(press).startswith("⏳")
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert league.granted.get(SIGNING_UP) is None

    await run_queue(league.bot)

    [approve] = await _changes_of(league, APPROVE_KIND)
    assert _lane(approve) == "league"
    assert _in_order(await _job_names(league, APPROVE_KIND), ["approve", "grant_role"])
    assert await _driver_state(league) == "UNASSIGNED"
    assert (await _record(league))["approved"] == 1
    assert league.granted.get(SIGNING_UP) == [DRIVER_ROLE]
    [closing] = await _changes_of(league, CLOSING_KIND)
    assert _lane(closing) == KIMI_LANE
    assert "signup_notice" in await _job_names(league, CLOSING_KIND)
    [told] = [text for text in _texts(league) if "approved" in text.lower()]
    assert "approved by **`Admin`**!" in told, told
    assert _locked(league)
    assert _armed(league, DELETE_TIMER) == [
        (DELETE_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))
    ]
    assert KIMI_CHANNEL in league.channels
    league.channel(KIMI_CHANNEL).delete.assert_not_awaited()
    assert "approved" in updated_reply(press).lower()


async def test_a_role_that_cannot_be_granted_is_named_and_does_not_stop_the_queue(tmp_path):
    """Discord refuses to give Kimi the driver role. Manager 77 presses Approve and the queue
    runs: the league lane is not stopped, Kimi is Unassigned all the same, and his channel is
    told he was approved. The manager's updated reply says both that the signup was approved
    and that the driver role could not be granted, and the log channel says the role could not
    be granted."""
    league = await _league(tmp_path)
    league.grant_fails[SIGNING_UP] = http_error(discord.Forbidden, status=403)

    press = await _press_approve(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path, "league") is None
    assert await _driver_state(league) == "UNASSIGNED"
    assert any("approved" in text.lower() for text in _texts(league))
    assert "approved" in updated_reply(press).lower()
    assert "driver role could not be granted" in updated_reply(press).lower()
    assert "driver role could not be granted" in league.log().lower()


async def test_approve_saves_the_lap_sum_on_the_signup_record_itself(tmp_path):
    """Kimi's signup record holds lap times of 1:30.000 and 1:31.500. Manager 77 presses Approve
    and the queue runs: the record's total lap time is 181,500 ms, written by the approval
    itself."""
    league = await _league(tmp_path)

    await _press_approve(league)
    await run_queue(league.bot)

    assert (await _record(league))["total_lap_ms"] == LAP_SUM_MS


async def _panel_recorded(league: SeasonLeague, message_id: int) -> None:
    """Kimi's wizard row records *message_id* as the latest review panel posted in his channel."""
    await league.write(
        "UPDATE signup_wizard_records SET review_panel_message_id = ? WHERE discord_user_id = ?",
        message_id, str(SIGNING_UP),
    )


def _on_panel(press: Any, message_id: int) -> Any:
    """*press* made on the review panel posted as *message_id*."""
    press.message = discord.Object(id=message_id)
    return press


async def test_an_approval_asked_from_a_replaced_panel_is_refused_as_it_comes_up_to_run(tmp_path):
    """Kimi awaits approval, his row recording the earlier panel as the latest. Manager 77
    presses Approve on that panel and the queue accepts it; before the queue reaches it, a
    correction's fresh panel is posted and recorded. The queue runs: the approval is refused,
    77 told the panel has been replaced by a newer one below and nothing was changed, one line
    in the log says so, and Kimi still awaits approval, holds no role and is sent no notice."""
    from leaguebot.signup.services.signup_views import AdminReviewView

    league = await _league(tmp_path)
    await _panel_recorded(league, EARLIER_PANEL)
    press = _on_panel(_press(league), EARLIER_PANEL)
    view = AdminReviewView(str(SIGNING_UP), change_queue=league.bot.change_queue,
                           **review_services(league.bot))
    await view.approve_button.callback(press)
    assert acknowledgement(press).startswith("⏳")

    await _panel_recorded(league, FRESH_PANEL)
    await run_queue(league.bot)

    assert f"⛔ {SUPERSEDED}" in _answered(press)
    assert "✅" not in _answered(press)
    assert [line for line in league.log().splitlines() if SUPERSEDED in line], league.log()
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert league.granted.get(SIGNING_UP) is None
    assert await _changes_of(league, CLOSING_KIND) == []
    assert _texts(league) == []


async def _signup_taken_over(league: SeasonLeague, channel_id: int | None) -> None:
    """Kimi's wizard row saved over for a later signup in *channel_id* (None: a row recording no
    signup channel), as a new signup's save does: the review panel it recorded is cleared. A
    channel given stands, recording what is posted in it."""
    await league.write(
        "UPDATE signup_wizard_records SET signup_channel_id = ?, review_panel_message_id = NULL "
        "WHERE discord_user_id = ?",
        channel_id, str(SIGNING_UP),
    )
    if channel_id is not None and channel_id not in league.channels:
        made = league._recording(channel(channel_id, league.events))
        made.guild = league.guild
        made.posted = []
        made.set_permissions = AsyncMock()
        league.channels[channel_id] = made


@pytest.mark.parametrize("action", ["approve", "reject", "request_changes"],
                         ids=["approve", "reject", "request-changes"])
async def test_an_approval_asked_from_a_panel_in_another_channel_is_refused_as_it_comes_up_to_run(
    tmp_path, action
):
    """Kimi awaits approval in his signup channel. Manager 77 presses *action* on the review
    panel there (for Reject or Request Changes, typing the reason in that channel), and the
    queue accepts it; before the queue reaches it, Kimi's wizard row is saved over for a later
    signup in another channel. The queue runs: the approval, rejection or change request is
    refused, 77 told the panel has been replaced by a newer one below and nothing was changed,
    one line in the log says so, and Kimi still awaits approval, holds no role, is sent nothing
    in either channel and no closing is asked."""
    from leaguebot.signup.cogs.admin_review_cog import AdminReviewCog
    from leaguebot.signup.services.signup_views import AdminReviewView, _PENDING_REASONS

    league = await _league(tmp_path)
    press = _on_panel(_press(league), EARLIER_PANEL)
    view = AdminReviewView(str(SIGNING_UP), change_queue=league.bot.change_queue,
                           **review_services(league.bot))
    try:
        await getattr(view, f"{action}_button").callback(press)
        if action != "approve":
            reason = typed_message(league.channel(KIMI_CHANNEL), _manager(league), REASON,
                                   created_at=league.clock.now)
            reason.guild = league.guild
            await AdminReviewCog(league.bot).on_message(reason)
    finally:
        for entry in _PENDING_REASONS.values():
            if entry.get("lapse") is not None:
                entry["lapse"].cancel()
        _PENDING_REASONS.clear()
    kind = {"approve": APPROVE_KIND, "reject": "signup.end", "request_changes": REQUEST_KIND}
    assert len(await _changes_of(league, kind[action])) == 1

    await _signup_taken_over(league, LATER_CHANNEL)
    await run_queue(league.bot)

    assert f"⛔ {SUPERSEDED}" in _answered(press), _answered(press)
    assert "✅" not in _answered(press)
    assert [line for line in league.log().splitlines() if SUPERSEDED in line], league.log()
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert league.granted.get(SIGNING_UP) is None
    assert await _changes_of(league, CLOSING_KIND) == []
    assert _texts(league) == []
    assert list(league.channel(LATER_CHANNEL).texts) == []


def _standing_timers(league: SeasonLeague, *standing: tuple[str, str]) -> set[tuple[str, str]]:
    """The timers the scheduler holds, as (kind, key), *standing* to begin with: arming one adds
    it and disarming takes it away, as the scheduler does."""
    held = set(standing)
    scheduler = league.bot.scheduler_service
    scheduler.arm_once.side_effect = lambda kind, key, _when: held.add((kind, str(key)))
    scheduler.disarm.side_effect = lambda kind, key: held.discard((kind, str(key)))
    return held


async def _withdraw(league: SeasonLeague) -> None:
    """Kimi withdraws his signup, as Cancel Signup asks: `signup.end` for the reason withdrawn."""
    from leaguebot.framework.models.change import ChangeOrigin

    await league.bot.change_queue.ask(
        "signup.end", {"user_id": str(SIGNING_UP), "reason": "withdrawn"},
        what=f"withdrawing <@{SIGNING_UP}>'s signup", origin=ChangeOrigin.BOT,
        actor=league._member(SIGNING_UP),
    )


async def _approve(league: SeasonLeague) -> None:
    await _press_approve(league)


#: The cases of the closing's deletion against the disarm: what ends the signup, the league
#: lane's jobs that run up to and including its save, and which lane's work runs first.
_DELETION_AGAINST_THE_DISARM = [
    pytest.param(_approve, 1, False, id="approve-disarm-first"),
    pytest.param(_approve, 1, True, id="approve-closing-first"),
    pytest.param(_withdraw, 2, False, id="withdraw-disarm-first"),
    pytest.param(_withdraw, 2, True, id="withdraw-closing-first"),
]


@pytest.mark.parametrize("ending, saved_after, closing_first", _DELETION_AGAINST_THE_DISARM)
async def test_the_closing_s_deletion_survives_the_disarm_whichever_lane_runs_first(
    tmp_path, ending, saved_after, closing_first
):
    """Kimi awaits approval; his 24-hour inactivity timer and a correction lapse stand. Manager
    77 approves him, or Kimi withdraws. The league lane runs up to the save, which asks back
    `signup.closing` on Kimi's lane. Then either the league lane finishes first (its
    `disarm_timers` job) and Kimi's lane after it, or Kimi's lane first (the closing arms his
    channel's deletion a day on) and the league lane after. Either way, once both have run, the
    deletion of Kimi's channel still stands, and his inactivity and correction timers are gone:
    the end's and the approval's disarm takes only those two, never the deletion the closing
    arms."""
    league = await _league(tmp_path)
    held = _standing_timers(
        league, (INACTIVITY_TIMER, str(SIGNING_UP)), (CORRECTION_TIMER, str(SIGNING_UP))
    )

    await ending(league)
    queue = league.bot.change_queue
    await queue.run_until_idle(lane="league", steps=saved_after)
    assert await _changes_of(league, CLOSING_KIND)
    if closing_first:
        await queue.run_until_idle(lane=KIMI_LANE)
        assert (DELETE_TIMER, str(SIGNING_UP)) in held
    else:
        await queue.run_until_idle(lane="league")
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert (DELETE_TIMER, str(SIGNING_UP)) in held
    assert (INACTIVITY_TIMER, str(SIGNING_UP)) not in held
    assert (CORRECTION_TIMER, str(SIGNING_UP)) not in held


# ---------------------------------------------------------------------------
# Request Changes (C85)
# ---------------------------------------------------------------------------


async def test_request_changes_deletes_the_reason_and_posts_the_choices_as_jobs(tmp_path):
    """Manager 77 pressed Request Changes on Kimi's review panel and types "Lap times look
    mistyped" in his channel. The reason is not deleted at once, and a `signup.request_changes`
    change is asked on the league lane through the stored press. When the queue runs Kimi awaits
    a correction parameter, and `signup.choices` runs on his lane, `delete_reason` before
    `post_choices`: the reason is deleted and the correction choices posted in his channel, naming
    the manager who asked in code."""
    league = await _league(tmp_path)

    _press_made, reason = await _type_reason(league)

    assert not reason.gone
    [request] = await _changes_of(league, REQUEST_KIND)
    assert _lane(request) == "league"

    await run_queue(league.bot)

    assert await _driver_state(league) == "AWAITING_CORRECTION_PARAMETER"
    [choices] = await _changes_of(league, CHOICES_KIND)
    assert _lane(choices) == KIMI_LANE
    assert _in_order(await _job_names(league, CHOICES_KIND), ["delete_reason", "post_choices"])
    assert reason.gone
    assert len(_sent_with(league, "CorrectionParameterView")) == 1
    [asked] = [text for text in _texts(league) if "has requested a correction" in text]
    assert "**`Admin`** has requested a correction." in asked, asked


#: Every field a correction can offer, by stored key, in the order the choices offer them.
CORRECTION_FIELDS = [
    "nationality", "platform", "platform_id", "availability", "driver_type",
    "preferred_teams", "preferred_teammate", "lap_times", "notes",
]


@pytest.mark.parametrize(("driver_type", "nationality_asked", "tracks", "left_out"), [
    pytest.param("Full-Time Driver", True, ["1", "2"], set(), id="asked"),
    pytest.param("Full-Time Driver", False, ["1", "2"], {"nationality"}, id="no_nationality"),
    pytest.param("Full-Time Driver", True, [], {"lap_times"}, id="no_lap_times"),
    pytest.param(
        "Reserve Driver", True, ["1", "2"], {"preferred_teams"}, id="reserve",
        marks=pytest.mark.xfail(
            strict=True, reason="#884: a reserve is still offered Preferred Teams"
        ),
    ),
    pytest.param(None, True, ["1", "2"], set(), id="no_signup_on_record"),
])
async def test_the_choices_offer_only_the_fields_the_signup_asked(
    tmp_path, driver_type, nationality_asked, tracks, left_out
):
    """Kimi's signup is a full-time driver's or a reserve's, or none of his is on record. It was
    started under a configuration that asked nationality or did not, in a window with signup
    tracks or none, frozen on his wizard. Manager 77 types the reason after Request Changes and
    the queue runs: the one set of choices posted in his channel offers every field the signup
    asked and no other, so a manager is never offered a question the signup never put, whatever
    the league's setting says now (#861), and a reserve, never asked for preferred teams, is not
    offered them (#884). With no signup on record all nine are offered."""
    league = await _league(tmp_path)
    if driver_type is None:
        await league.write("DELETE FROM signup_records WHERE discord_user_id = ?",
                           str(SIGNING_UP))
    else:
        await league.write("UPDATE signup_records SET driver_type = ? WHERE discord_user_id = ?",
                           driver_type, str(SIGNING_UP))
    await league.write(
        "UPDATE signup_wizard_records SET config_snapshot_json = ? WHERE discord_user_id = ?",
        json.dumps({
            "nationality_required": nationality_asked, "time_type": "TIME_TRIAL",
            "time_image_required": False, "selected_track_ids": tracks, "slots": [],
        }),
        str(SIGNING_UP),
    )

    await _type_reason(league)
    await run_queue(league.bot)

    [posted] = _sent_with(league, "CorrectionParameterView")
    ids = [item.custom_id for item in posted.kwargs["view"].children]
    assert ids == [f"correct_{key}" for key in CORRECTION_FIELDS if key not in left_out]


@pytest.mark.xfail(strict=True, reason="#884: the choices' message is not recorded")
async def test_the_five_minutes_start_when_the_choices_appear(tmp_path):
    """Manager 77 types the reason after Request Changes; the queue does not reach it until
    three minutes later. When it runs, the choices' time saved on Kimi's wizard is the time they
    were posted, and the correction's lapse is armed five minutes after that — eight minutes
    after the reason was typed, not five. The message saved beside the time is the one carrying
    the choices, by which a press on an earlier request's is told apart."""
    league = await _league(tmp_path)

    await _type_reason(league)
    league.clock.advance(minutes=3)
    await run_queue(league.bot)

    wizard = await _wizard(league)
    assert datetime.fromisoformat(wizard["correction_offered_at"]) == league.clock.now
    assert _armed(league, CORRECTION_TIMER) == [
        (CORRECTION_TIMER, str(SIGNING_UP), league.clock.now + timedelta(minutes=5))
    ]
    assert wizard["correction_choices_message_id"] == _choices_message_id(league)


async def test_the_correction_timer_is_armed_by_a_job_of_its_own_after_the_choices(tmp_path):
    """Discord refuses the correction choices in Kimi's channel. Manager 77's reason is typed
    and the queue runs: Kimi's lane stops at `post_choices` and no correction lapse is armed.
    Once Discord takes the post, Retry posts the choices, and a job of its own, `arm_lapse`, is
    done after them, arming the lapse five minutes from the post."""
    from tests.support.change_queue import retry_job

    league = await _league(tmp_path)
    kimi_channel = league.channel(KIMI_CHANNEL)
    posting = kimi_channel.send.side_effect
    kimi_channel.send.side_effect = http_error(discord.Forbidden, status=403)

    await _type_reason(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, KIMI_LANE)
    assert job is not None and job["name"] == "post_choices"
    assert _armed(league, CORRECTION_TIMER) == []

    kimi_channel.send.side_effect = posting
    await retry_job(league.bot, lane=KIMI_LANE)

    arming = [job for job in await step_rows(league.db_path) if job["name"] == "arm_lapse"]
    assert len(arming) == 1 and arming[0]["done_at"]
    assert _armed(league, CORRECTION_TIMER) == [
        (CORRECTION_TIMER, str(SIGNING_UP), league.clock.now + timedelta(minutes=5))
    ]


def _refusing_to_arm(timer: str) -> Any:
    """A one-off timer that the scheduler refuses to arm for *timer*, and arms for any other."""
    def arm(name: str, *_args: Any, **_kwargs: Any) -> None:
        if name == timer:
            raise RuntimeError("the job store is unavailable")
    return arm


async def test_arming_the_five_minutes_cannot_be_discarded(tmp_path):
    """Manager 77 types the reason after Request Changes and the correction choices are posted
    in Kimi's channel, but the scheduler refuses to arm the five minutes, so Kimi's lane stops at
    `arm_lapse`. A league admin's Discard on it is refused, saying nothing would end Kimi's
    correction request once its five minutes ran out and the season's placements could not be
    confirmed until the bot restarts. The lane stays stopped there. Once the scheduler takes it,
    a Retry arms the lapse five minutes from the post."""
    league = await _league(tmp_path)
    scheduler = league.bot.scheduler_service
    scheduler.arm_once.side_effect = _refusing_to_arm(CORRECTION_TIMER)

    await _type_reason(league)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path, KIMI_LANE)
    assert stopped is not None and stopped["name"] == "arm_lapse"

    refused = await discard_job(league.bot, lane=KIMI_LANE)

    assert acknowledgement(refused) == (
        f"⛔ This job can't be discarded: without it nothing would end <@{SIGNING_UP}>'s "
        "correction request once its five minutes ran out, and the season's placements could "
        "not be confirmed until the bot restarts. Fix what stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path, KIMI_LANE))["id"] == stopped["id"]

    scheduler.arm_once.side_effect = None
    await retry_job(league.bot, lane=KIMI_LANE)

    assert await stopped_job(league.db_path) is None
    assert _armed(league, CORRECTION_TIMER)[-1] == (
        CORRECTION_TIMER, str(SIGNING_UP), league.clock.now + timedelta(minutes=5)
    )


@pytest.mark.parametrize("job", ["choose", "arm_inactivity"])
async def test_the_choice_and_its_24_hours_cannot_be_discarded(tmp_path, job):
    """Kimi awaits a correction parameter, the choices posted a minute ago, and manager 77
    presses Nationality. Either the save sending Kimi back to his nationality fails (`choose`), or
    the scheduler refuses to arm his 24 hours of inactivity (`arm_inactivity`), so the league
    lane stops at that job. A league admin's Discard on it is refused, saying, for `choose`, that
    Kimi would be left awaiting a correction nobody can choose, or, for `arm_inactivity`, that
    his signup would never time out if he stopped answering, and in both that the season's
    placements could not be confirmed until the bot restarts. The queue stays stopped there.
    Once the fault is lifted, a Retry leaves Kimi Pending Driver Correction with his 24 hours
    armed."""
    league = await _league(tmp_path, state="AWAITING_CORRECTION_PARAMETER",
                           offered_ago=timedelta(minutes=1))
    scheduler = league.bot.scheduler_service
    if job == "choose":
        await refuse_the_job(league.db_path, CHOOSE_KIND, "choose", True)
    else:
        scheduler.arm_once.side_effect = _refusing_to_arm(INACTIVITY_TIMER)

    await _press_choice(league)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path, "league")
    assert stopped is not None and stopped["name"] == job

    refused = await discard_job(league.bot, lane="league")

    follows = (
        f"<@{SIGNING_UP}> would be left awaiting a correction nobody can choose"
        if job == "choose" else
        f"<@{SIGNING_UP}>'s signup would never time out if they stopped answering, and while "
        "they correct it"
    )
    assert acknowledgement(refused) == (
        f"⛔ This job can't be discarded: without it {follows}"
        + (", and" if job == "choose" else "")
        + " the season's placements could not be confirmed until the bot restarts. Fix what "
        "stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path, "league"))["id"] == stopped["id"]
    assert await _driver_state(league) == (
        "AWAITING_CORRECTION_PARAMETER" if job == "choose" else "PENDING_DRIVER_CORRECTION"
    )

    if job == "choose":
        await refuse_the_job(league.db_path, CHOOSE_KIND, "choose", False)
    else:
        scheduler.arm_once.side_effect = None
    await retry_job(league.bot, lane="league")

    assert await stopped_job(league.db_path, "league") is None
    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"
    assert _armed(league, INACTIVITY_TIMER)[-1] == (
        INACTIVITY_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24)
    )


async def test_request_changes_changes_the_status_on_the_league_and_the_choices_come_back_on_the_lane(
    tmp_path,
):
    """Discord refuses the correction choices in Kimi's channel. Manager 77's reason is typed
    and the queue runs: `signup.request_changes` is done on the league lane, Kimi awaiting a
    correction parameter, and the league lane is not stopped; the choices, asked back on Kimi's
    lane, stop that lane alone."""
    league = await _league(tmp_path)
    league.channel(KIMI_CHANNEL).send.side_effect = http_error(discord.Forbidden, status=403)

    await _type_reason(league)
    await run_queue(league.bot)

    [request] = await _changes_of(league, REQUEST_KIND)
    assert (_lane(request), request["state"]) == ("league", "DONE")
    assert await _driver_state(league) == "AWAITING_CORRECTION_PARAMETER"
    assert await stopped_job(league.db_path, "league") is None
    job = await stopped_job(league.db_path, KIMI_LANE)
    assert job is not None and job["name"] == "post_choices"


# ---------------------------------------------------------------------------
# The choice of what to correct (C86)
# ---------------------------------------------------------------------------


async def test_a_choice_pressed_in_time_counts_though_it_runs_after(tmp_path):
    """Kimi awaits a correction parameter, the choices posted four minutes and 59 seconds ago.
    Manager 77 presses Nationality now; the queue reaches it two minutes later, past the five
    minutes. The choice counts: Kimi is Pending Driver Correction, his wizard asks his
    nationality again, `signup.recollect` on his lane posts the prompt to re-submit it, and his
    24 hours of inactivity are armed from when it ran. The manager is answered privately and
    the reply updated."""
    league = await _league(tmp_path, state="AWAITING_CORRECTION_PARAMETER",
                           offered_ago=timedelta(minutes=4, seconds=59))

    press = await _press_choice(league)

    assert acknowledgement(press).startswith("⏳")

    league.clock.advance(minutes=2)
    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_NATIONALITY"
    [recollect] = await _changes_of(league, RECOLLECT_KIND)
    assert _lane(recollect) == KIMI_LANE
    assert any("re-submit" in text.lower() for text in _texts(league))
    assert _armed(league, INACTIVITY_TIMER) == [
        (INACTIVITY_TIMER, str(SIGNING_UP), league.clock.now + timedelta(hours=24))
    ]
    assert updated_reply(press)


async def test_a_choice_pressed_after_the_five_minutes_is_refused(tmp_path):
    """Kimi awaits a correction parameter, the choices posted five minutes and one second ago,
    their lapse not yet run. Manager 77 presses Nationality and the queue runs: the press is
    refused (⛔), Kimi still awaits a correction parameter and no prompt to re-submit is
    posted."""
    league = await _league(tmp_path, state="AWAITING_CORRECTION_PARAMETER",
                           offered_ago=timedelta(minutes=5, seconds=1))

    press = await _press_choice(league)
    await run_queue(league.bot)

    assert "⛔" in _answered(press)
    assert await _driver_state(league) == "AWAITING_CORRECTION_PARAMETER"
    assert not any("re-submit" in text.lower() for text in _texts(league))


async def _a_request_lapsed(league: SeasonLeague) -> int:
    """Manager 77 asks for changes to Kimi's signup, the choices are posted and nobody chooses:
    the five minutes run out and Kimi awaits approval again. Gives the id of the choices' message,
    whose buttons the lapse leaves."""
    await _type_reason(league)
    await run_queue(league.bot)
    earlier = _choices_message_id(league)
    league.clock.advance(minutes=5)
    await _timer_callback(league, CORRECTION_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    return earlier


async def _refused_as_ended(league: SeasonLeague, earlier: int) -> None:
    """Manager 77 presses Platform on the *earlier* request's choices: he is told the request has
    ended, one line in the log says so, no choice is asked of the queue, and once the queue runs
    Kimi still awaits a correction parameter, his wizard as it was."""
    before = await _wizard(league)

    press = await _press_choice(league, "platform", on=earlier)

    assert await _changes_of(league, CHOOSE_KIND) == []
    await run_queue(league.bot)
    assert f"⛔ {ENDED}" in _answered(press), _answered(press)
    assert "✅" not in _answered(press)
    refusals = [line for line in league.log().splitlines() if " refused for " in line]
    assert len(refusals) == 1 and "the “Platform” button" in refusals[0], league.log()
    assert ENDED in refusals[0]
    assert await _driver_state(league) == "AWAITING_CORRECTION_PARAMETER"
    assert await _wizard(league) == before


@pytest.mark.xfail(strict=True, reason="#884: an earlier request's choice answers the later one")
async def test_a_choice_left_from_an_earlier_request_is_refused(tmp_path):
    """Manager 77's first request for changes lapsed with nobody choosing, its buttons left in
    Kimi's channel. 77 asks again and the new choices are posted. He presses Platform on the
    earlier message: he is told "This correction request has ended. Nothing was changed.", the
    log channel has one line saying so, no choice is queued, and Kimi still awaits a correction
    parameter, his wizard as it was. 77 then presses Notes on the new message, which is taken:
    Kimi is Pending Driver Correction, asked for his notes again."""
    league = await _league(tmp_path)
    earlier = await _a_request_lapsed(league)
    await _type_reason(league)
    await run_queue(league.bot)
    standing = _choices_message_id(league)
    assert standing != earlier

    await _refused_as_ended(league, earlier)

    await _press_choice(league, "notes", on=standing)
    await run_queue(league.bot)
    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_NOTES"


@pytest.mark.xfail(strict=True, reason="#884: an earlier request's choice answers the later one")
async def test_a_choice_pressed_before_the_new_choices_are_posted_is_refused(tmp_path):
    """Manager 77's first request for changes lapsed, its buttons left in Kimi's channel. 77 asks
    again, but Discord refuses the new choices, so none are posted yet. He presses Platform on the
    earlier message: he is told "This correction request has ended. Nothing was changed.", the
    log channel has one line saying so, no choice is queued, and Kimi still awaits a correction
    parameter, his wizard as it was."""
    league = await _league(tmp_path)
    earlier = await _a_request_lapsed(league)
    league.channel(KIMI_CHANNEL).send.side_effect = http_error(discord.Forbidden, status=403)
    await _type_reason(league)
    await run_queue(league.bot)
    assert _choices_message_id(league) == earlier

    await _refused_as_ended(league, earlier)


# ---------------------------------------------------------------------------
# The correction's lapse (C87)
# ---------------------------------------------------------------------------


async def test_a_lapse_asked_by_its_timer_returns_the_driver_and_posts_the_notice_and_panel(
    tmp_path,
):
    """Kimi awaits a correction parameter, the choices posted five minutes ago at manager 77's
    request. The correction's timer fires: it asks `signup.correction.lapse` as the bot, on the
    league lane, and nothing is posted yet. When the queue runs Kimi is back awaiting approval;
    his channel is told, mentioning manager 77, that he is back in the approval queue, a fresh
    review panel is posted there, and the lapse is recorded in the log channel."""
    league = await _league(tmp_path, state="AWAITING_CORRECTION_PARAMETER",
                           offered_ago=timedelta(minutes=5))

    await _timer_callback(league, CORRECTION_TIMER)(str(SIGNING_UP))

    [lapse] = await _changes_of(league, LAPSE_KIND)
    assert (_lane(lapse), lapse["origin"]) == ("league", "BOT")
    assert _texts(league) == []

    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    told = [text for text in _texts(league) if "approval queue" in text.lower()]
    assert len(told) == 1 and f"<@{REVIEWER}>" in told[0]
    assert len(_sent_with(league, "AdminReviewView")) == 1
    assert "lapsed" in league.log().lower()


async def test_a_restart_asks_the_lapse_of_each_driver_awaiting_a_choice(tmp_path):
    """The bot starts again. Kimi's correction choices were posted ten minutes ago, a second
    driver's (115) one minute ago, both awaiting a correction parameter. Recovering the
    correction requests (the start's own sweep, handed the change queue) asks the queue for a
    `signup.correction.lapse` of each, as the bot on the league lane, before the queue starts,
    posting nothing; a restart releases every driver awaiting a choice. When the queue runs both
    are back awaiting approval."""
    from leaguebot.signup.services.closing_steps import recover_correction_timeouts

    league = await _league(tmp_path, state="AWAITING_CORRECTION_PARAMETER",
                           offered_ago=timedelta(minutes=10))
    await _signed_up(league, OTHER, state="AWAITING_CORRECTION_PARAMETER",
                     offered_ago=timedelta(minutes=1))

    await recover_correction_timeouts(league.db_path, league.bot.change_queue)

    lapses = await _changes_of(league, LAPSE_KIND)
    assert sorted((_lane(change), change["origin"]) for change in lapses) == [
        ("league", "BOT"), ("league", "BOT")
    ]
    asked = " ".join(str(change["payload"]) for change in lapses)
    assert str(SIGNING_UP) in asked and str(OTHER) in asked
    assert _texts(league) == [] and _texts(league, OTHER) == []

    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert await _driver_state(league, OTHER) == "PENDING_ADMIN_APPROVAL"


async def test_a_lapse_is_not_due_where_a_choice_is_queued(tmp_path):
    """Kimi's correction choices were posted four minutes and 59 seconds ago. Manager 77 presses
    Nationality, which waits its turn; two minutes later the correction's timer fires and asks
    the lapse. When the queue runs the choice counts and the lapse does nothing: Kimi is Pending
    Driver Correction, nothing says he is back in the approval queue, and no fresh review panel
    is posted."""
    league = await _league(tmp_path, state="AWAITING_CORRECTION_PARAMETER",
                           offered_ago=timedelta(minutes=4, seconds=59))

    await _press_choice(league)
    league.clock.advance(minutes=2)
    await _timer_callback(league, CORRECTION_TIMER)(str(SIGNING_UP))
    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"
    assert not any("approval queue" in text.lower() for text in _texts(league))
    assert _sent_with(league, "AdminReviewView") == []
