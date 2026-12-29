"""A driver's answers in their signup channel on the change queue (#439, slice 6b, C81–C83).

Today a typed answer is judged, saved and followed by the next question at once, off the queue,
by the wizard service, and a wizard button does the same from its press. On the queue a typed
answer is a turn on the lane of the driver's signup channel: the signup cog marks it ⏳ at once
and asks `signup.answer`, whose jobs save the answer (or refuse it, recorded), post the next
question (granting or revoking typing in the same job) and clear the mark. A message typed while
an earlier answer still waits is turned away at once, with a note, and deleted. A wizard button
asks the same change with the press, acknowledged privately and updated. The last answer saves the
complete draft on the lane and hands `signup.submit` to the league, which saves the signup and
asks back `signup.panel` on the lane, posting the review panel (decision 22, Q-B). A driver's
turns write only their wizard's row (R3).

The league: `setup_league` at Signups with the window open. Kevin (105) is part-way through
signing up (Pending Signup Completion), his signup channel (6405) standing and recording what it
is sent, his wizard asking for his nationality unless a test says otherwise.
"""

from __future__ import annotations

import asyncio
import os
from datetime import timedelta
from collections.abc import Sequence
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from tests.support.change_queue import (
    MARK,
    acknowledgement,
    change_rows,
    discard_job,
    held_on,
    http_error,
    member_interaction,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    typed_message,
    updated_reply,
)
from tests.support.review_league import channel
from tests.support.season_league import (
    LIAM,
    SEASON_ID,
    SIGNING_UP,
    SIGNUP_CHANNEL_BASE,
    SeasonLeague,
    setup_league,
    signing_up,
)
from tests.support.teammate_picker import PICKER, base_role_held, kevin_picks

#: The changes a driver's answers ask, and those the league runs and asks back for the last.
ANSWER_KIND = "signup.answer"
SUBMIT_KIND = "signup.submit"
PANEL_KIND = "signup.panel"
KEVIN_CHANNEL = SIGNUP_CHANNEL_BASE + SIGNING_UP
KEVIN_LANE = f"channel:{KEVIN_CHANNEL}"
#: Every answer Kevin has given before his notes, his last question.
ANSWERED_TO_NOTES = {
    "discord_username": "kevin",
    "server_display_name": "Kevin",
    "nationality": "British",
    "platform": "Steam",
    "platform_id": "kevin7",
    "availability_slot_ids": [],
    "driver_type": "Full-Time Driver",
    "preferred_teams": [],
    "preferred_teammate": None,
    "lap_times": {},
}


async def _league(tmp_path: Any, *, state: str = "COLLECTING_NATIONALITY",
                  draft: dict[str, Any] | None = None,
                  driver_state: str = "PENDING_SIGNUP_COMPLETION") -> SeasonLeague:
    """`setup_league` at Signups, the window open; Kevin at *driver_state*, his wizard at *state*
    holding *draft*, nationality required, no lap times asked, saved in a save of the test's own
    as a signup job's record saves it; his signup channel standing."""
    from leaguebot.signup.models.signup_module import (
        ConfigSnapshot,
        SignupWizardRecord,
        WizardState,
    )
    from leaguebot.framework.db.database import get_connection
    from leaguebot.signup.services.signup_module_service import SignupModuleService

    os.makedirs(str(tmp_path), exist_ok=True)
    league = await setup_league(tmp_path, stage="SIGNUPS", signups_open=True)
    await signing_up(league, SIGNING_UP, state=driver_state)
    signups = SignupModuleService(league.db_path)
    async with get_connection(league.db_path) as db:
        await signups.save_wizard_on(db, SignupWizardRecord(
            id=-1,
            discord_user_id=str(SIGNING_UP),
            wizard_state=WizardState(state),
            signup_channel_id=KEVIN_CHANNEL,
            config_snapshot=ConfigSnapshot(
                nationality_accepted=True,
                time_type="TIME_TRIAL",
                time_image_required=False,
                selected_track_ids=[],
                slots=[],
                team_names=["Alpha", "Beta"],
            ),
            draft_answers=dict(draft or {}),
            current_lap_track_index=0,
            last_activity_at=league.clock.now.isoformat(),
        ))
        await db.commit()
    made = league._recording(channel(KEVIN_CHANNEL, league.events))
    made.guild = league.guild
    made.posted = []
    made.set_permissions = AsyncMock()
    league.channels[KEVIN_CHANNEL] = made
    league.bot.wizard_service.get_wizard_by_channel = AsyncMock(
        side_effect=signups.get_wizard_by_channel
    )
    return league


def _kevin(league: SeasonLeague) -> Any:
    kevin = league._member(SIGNING_UP)
    kevin.bot = False
    return kevin


async def _type(league: SeasonLeague, content: str) -> Any:
    """Kevin types *content* in his signup channel, and the signup cog hears it. Gives the
    message."""
    from leaguebot.signup.cogs.signup_cog import SignupCog

    message = typed_message(league.channel(KEVIN_CHANNEL), _kevin(league), content,
                            created_at=league.clock.now)
    message.guild = league.guild
    cog = SignupCog.__new__(SignupCog)
    cog.bot = league.bot
    await cog.on_message(message)
    return message


async def _press_platform(league: SeasonLeague, platform: str, *, message: Any = None) -> Any:
    """Kevin presses *platform* on the platform question, on *message* where given, as the
    question the buttons sit on; gives his press. The view is handed his account and the change
    queue when it is built (A23)."""
    from leaguebot.signup.services.signup_views import PlatformButtonView

    press = member_interaction(league.bot, user=league._member(SIGNING_UP))
    press.guild = league.guild
    press.channel_id = KEVIN_CHANNEL
    press.channel = league.channel(KEVIN_CHANNEL)
    if message is not None:
        press.message = message
    view = PlatformButtonView(str(SIGNING_UP), league.bot.change_queue)
    [button] = [child for child in view.children if getattr(child, "label", None) == platform]
    await button.callback(press)
    return press


async def _wizard(league: SeasonLeague) -> dict[str, Any]:
    [row] = await league.rows(
        "SELECT * FROM signup_wizard_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )
    return row


async def _draft(league: SeasonLeague) -> dict[str, Any]:
    import json

    return dict(json.loads((await _wizard(league))["draft_answers_json"]))


async def _driver_state(league: SeasonLeague) -> str:
    [row] = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE discord_user_id = ?", str(SIGNING_UP)
    )
    return str(row["current_state"])


async def _changes_of(league: SeasonLeague, kind: str) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == kind]


def _lane(change: dict[str, Any]) -> str:
    return change.get("lane") or "league"


def _texts(league: SeasonLeague) -> list[str]:
    return league.channel(KEVIN_CHANNEL).texts


def _panels(league: SeasonLeague) -> list[Any]:
    """The review panels posted in Kevin's channel."""
    return [call for call in league.channel(KEVIN_CHANNEL).send.call_args_list
            if type(call.kwargs.get("view")).__name__ == "AdminReviewView"]


def _panel_message_id(league: SeasonLeague) -> int:
    """The id of the one review panel posted in Kevin's channel: the message carrying its
    buttons."""
    [panel] = _panels(league)
    [message] = [message for message in league.channel(KEVIN_CHANNEL).messages.values()
                 if getattr(message, "view", None) is panel.kwargs["view"]]
    return int(message.id)


def _revoked(league: SeasonLeague) -> bool:
    return any(call.kwargs.get("send_messages") is False
               for call in league.channel(KEVIN_CHANNEL).set_permissions.call_args_list)


# ---------------------------------------------------------------------------
# A typed answer (C81)
# ---------------------------------------------------------------------------


async def test_a_typed_answer_is_marked_and_saved_with_the_next_question_when_its_turn_comes(
    tmp_path,
):
    """Kevin types "British" at the nationality question. At once his message is marked ⏳,
    nothing is posted in his channel and nothing is saved, and one `signup.answer` change waits
    on the lane of his channel. When the queue runs his nationality is saved, his wizard asks the
    platform question (posted in his channel) and the ⏳ is taken off his message."""
    league = await _league(tmp_path)

    message = await _type(league, "British")

    assert MARK in message.marks
    assert _texts(league) == []
    assert "nationality" not in await _draft(league)
    [change] = await _changes_of(league, ANSWER_KIND)
    assert _lane(change) == KEVIN_LANE

    await run_queue(league.bot)

    assert (await _draft(league))["nationality"] == "British"
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_PLATFORM"
    assert any("Step 2 — Platform" in text for text in _texts(league))
    assert MARK not in message.marks


async def test_rearming_the_24_hours_cannot_be_discarded(tmp_path):
    """Kevin types "British" at the nationality question. His answer is saved, but the scheduler
    refuses to arm his 24 hours of inactivity again, so his channel's lane stops at
    `arm_inactivity`. A league admin's Discard on it is refused, saying Kevin's signup would never
    time out if he stopped answering and, while he corrects it, the season's placements could not
    be confirmed until the bot restarts. The lane stays stopped there, his nationality saved and
    the platform question not yet posted. Once the scheduler takes it, a Retry arms his 24 hours
    from then and posts the platform question."""
    league = await _league(tmp_path)
    arm_once = league.bot.scheduler_service.arm_once

    def refusing(name: str, *_args: Any, **_kwargs: Any) -> None:
        if name == "signup_inactivity":
            raise RuntimeError("the job store is unavailable")

    arm_once.side_effect = refusing

    await _type(league, "British")
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path, KEVIN_LANE)
    assert stopped is not None and stopped["name"] == "arm_inactivity"

    refused = await discard_job(league.bot, lane=KEVIN_LANE)

    assert acknowledgement(refused) == (
        f"⛔ This job can't be discarded: without it <@{SIGNING_UP}>'s signup would never time "
        "out if they stopped answering, and while they correct it the season's placements could "
        "not be confirmed until the bot restarts. Fix what stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path, KEVIN_LANE))["id"] == stopped["id"]
    assert (await _draft(league))["nationality"] == "British"
    assert not any("Step 2 — Platform" in text for text in _texts(league))

    arm_once.side_effect = None
    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path) is None
    assert arm_once.call_args.args == (
        "signup_inactivity", str(SIGNING_UP), league.clock.now + timedelta(hours=24)
    )
    assert any("Step 2 — Platform" in text for text in _texts(league))


@pytest.mark.parametrize("held", [
        pytest.param(False, id="at any time"),
        pytest.param(True, id="during the catch-up after a restart"),
    ])
async def test_a_typed_answer_while_its_turn_waits_is_turned_away_with_a_note_and_a_line(
    tmp_path, held,
):
    """Kevin types "British", and before its turn comes types "French". The second message is
    turned away at once: it is deleted, a note in his channel says his earlier message is still
    waiting its turn, and a line in the log channel records the refusal at the nationality step.
    Only one `signup.answer` change is asked; when the queue runs his nationality is British. So
    too just after a restart, while the catch-up holds his first answer's turn: "French" is turned
    away all the same, and "British" is asked, and marked ⏳, once the catch-up ends."""
    league = await _league(tmp_path)
    queue = league.bot.change_queue

    if held:
        queue.hold()
        asking = asyncio.create_task(_type(league, "British"))
        await held_on(queue, KEVIN_CHANNEL)
    else:
        await _type(league, "British")
    second = await _type(league, "French")
    if held:
        assert await _changes_of(league, ANSWER_KIND) == []
        async with queue.sweeping():
            pass
        first = await asyncio.wait_for(asking, timeout=5)
        assert MARK in first.marks

    assert second.gone
    assert any("still waiting its turn" in text for text in _texts(league))
    assert "nationality" in league.log().lower()
    assert len(await _changes_of(league, ANSWER_KIND)) == 1

    await run_queue(league.bot)

    assert (await _draft(league))["nationality"] == "British"


async def test_a_typed_answer_refused_is_answered_by_its_job_and_recorded(tmp_path):
    """Kevin types "Klingon" at the nationality question. Nothing is posted at once. When the
    queue runs, the job answers in his channel that the nationality is invalid, the refusal is
    recorded in the log channel at the nationality step of his wizard, his name in code, nothing is
    saved, his wizard still asks his nationality, and the ⏳ is taken off his message."""
    league = await _league(tmp_path)

    message = await _type(league, "Klingon")

    assert _texts(league) == []

    await run_queue(league.bot)

    assert any(text.startswith("❌ Invalid nationality") for text in _texts(league))
    assert "the Nationality step of `Kevin`'s signup wizard" in league.log(), league.log()
    assert "nationality" not in await _draft(league)
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_NATIONALITY"
    assert MARK not in message.marks


async def test_a_typed_answer_to_a_question_the_wizard_has_moved_past_is_refused_naming_the_step(
    tmp_path,
):
    """Kevin types "British" at the nationality question; before its turn comes his wizard has
    moved on to the platform ID question. When the queue runs the answer is refused: nothing is
    saved, his wizard still asks his platform ID, and a line in the log channel names the
    nationality step the answer was typed at."""
    league = await _league(tmp_path)

    await _type(league, "British")
    await league.write(
        "UPDATE signup_wizard_records SET wizard_state = 'COLLECTING_PLATFORM_ID' "
        "WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    await run_queue(league.bot)

    assert "nationality" not in await _draft(league)
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_PLATFORM_ID"
    assert "nationality" in league.log().lower()


async def test_a_refused_next_question_stops_the_queue_with_the_answer_saved(tmp_path):
    """Kevin types "British", and Discord refuses every post in his channel. When the queue runs
    his nationality is saved and his wizard moves to the platform question, but the turns in his
    channel stop at `show_next`; the ⏳ stays on his message, and the league lane is not
    stopped."""
    league = await _league(tmp_path)
    league.channel(KEVIN_CHANNEL).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Permissions"
    )

    message = await _type(league, "British")
    await run_queue(league.bot)

    assert (await _draft(league))["nationality"] == "British"
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_PLATFORM"
    job = await stopped_job(league.db_path, KEVIN_LANE)
    assert job is not None and job["name"] == "show_next"
    assert await stopped_job(league.db_path, "league") is None
    assert MARK in message.marks


async def test_a_button_only_step_revokes_typing_in_the_job_that_posts_it(tmp_path):
    """Kevin types "British"; the next question, his platform, is answered by buttons alone. At
    once his typing is left as it is. When the queue runs, the `show_next` job revokes his typing
    in his channel and posts the platform question; no job of its own touches his
    permissions."""
    league = await _league(tmp_path)

    await _type(league, "British")

    assert not _revoked(league)

    await run_queue(league.bot)

    assert _revoked(league)
    assert any("Step 2 — Platform" in text for text in _texts(league))
    [change] = await _changes_of(league, ANSWER_KIND)
    names = [job["name"] for job in await step_rows(league.db_path, change["id"])]
    assert "show_next" in names
    assert not any("permission" in name or "typing" in name for name in names)


async def test_an_answer_is_taken_while_the_league_is_stopped(tmp_path):
    """The league lane is stopped at a job Discord refuses. Kevin types "British": his answer runs
    on his own lane regardless. His nationality is saved and the platform question posted, and
    the league lane is still stopped."""
    from tests.support.review_league import block_queue

    league = await _league(tmp_path)
    await block_queue(league, lane="league")

    await _type(league, "British")
    await run_queue(league.bot)

    assert (await _draft(league))["nationality"] == "British"
    assert any("Step 2 — Platform" in text for text in _texts(league))
    assert await stopped_job(league.db_path, "league") is not None


async def test_a_driver_s_answer_writes_only_the_wizard_row(tmp_path):
    """Kevin types "British" and the queue runs. His wizard's row has changed; his driver profile
    and the signup records are exactly as they were (decision 22: every change of a driver's
    status is the league's)."""
    league = await _league(tmp_path)
    profiles = await league.rows("SELECT * FROM driver_profiles ORDER BY id")
    records = await league.rows("SELECT * FROM signup_records ORDER BY id")
    before = await _wizard(league)

    await _type(league, "British")
    await run_queue(league.bot)

    assert await _wizard(league) != before
    assert await league.rows("SELECT * FROM driver_profiles ORDER BY id") == profiles
    assert await league.rows("SELECT * FROM signup_records ORDER BY id") == records


# ---------------------------------------------------------------------------
# A wizard button (C82)
# ---------------------------------------------------------------------------


async def test_a_wizard_button_answer_is_a_turn_acknowledged_privately_and_updated(tmp_path):
    """Kevin's wizard asks his platform, and he presses Steam. At once he is answered privately
    that it is under way, and nothing is saved. When the queue runs his platform is saved as
    Steam, his wizard asks his platform ID (posted in his channel), and his private answer is
    updated with the outcome."""
    league = await _league(tmp_path, state="COLLECTING_PLATFORM", draft={"nationality": "British"})

    press = await _press_platform(league, "Steam")

    assert acknowledgement(press).startswith("⏳")
    assert "platform" not in await _draft(league)

    await run_queue(league.bot)

    assert (await _draft(league))["platform"] == "Steam"
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_PLATFORM_ID"
    assert any("Step 3 — Platform ID" in text for text in _texts(league))
    assert updated_reply(press)


async def test_a_button_answer_s_line_records_the_answer(tmp_path):
    """Kevin presses Steam at the platform question and the queue runs. A line in the log channel
    records his answer, "Platform: Steam"."""
    league = await _league(tmp_path, state="COLLECTING_PLATFORM", draft={"nationality": "British"})

    await _press_platform(league, "Steam")
    await run_queue(league.bot)

    assert "Platform: Steam" in league.log()


# ---------------------------------------------------------------------------
# A picked teammate (#864)
# ---------------------------------------------------------------------------

_TEAMMATE_STEP = "COLLECTING_PREFERRED_TEAMMATE"
#: Why a member without the league's base role is refused, as the log line gives it.
_NO_BASE_ROLE = "does not hold the league's base role"


async def test_a_member_who_loses_the_base_role_before_the_pick_s_turn_is_refused(tmp_path):
    """Kevin, at the teammate question, picks Liam, who holds the league's base role; the pick is
    taken in hand. Liam loses the role before its turn comes. When the queue runs Kevin is told
    that Liam does not hold the base role, one ⛔ line names the "Pick a member" menu, Kevin as who
    picked and the reason, no teammate is kept, his wizard still asks the question, and the turns
    in his channel are not stopped."""
    league = await _league(tmp_path, state=_TEAMMATE_STEP)
    await base_role_held(league, LIAM)

    press = await kevin_picks(league, LIAM)
    assert acknowledgement(press).startswith("⏳")
    await base_role_held(league)
    await run_queue(league.bot)

    assert _NO_BASE_ROLE in updated_reply(press)
    [line] = [line for line in league.log().splitlines() if line.startswith("⛔")]
    assert f"the “{PICKER}” menu of `Kevin`'s signup wizard" in line and _NO_BASE_ROLE in line, line
    assert f"refused for `Kevin` (`<@{SIGNING_UP}>`)" in line, line
    assert "preferred_teammate" not in await _draft(league)
    assert (await _wizard(league))["wizard_state"] == _TEAMMATE_STEP
    assert await stopped_job(league.db_path, KEVIN_LANE) is None


async def test_a_pick_refused_by_its_own_job_names_the_preferred_teammate_step(tmp_path):
    """Kevin's pick of Liam passed its check as its turn came up, and Liam no longer holds the
    base role as the answer change's judge job then runs. The job refuses the pick, planning no
    save, and its one log line names the Preferred Teammate step of Kevin's signup wizard and the
    reason."""
    from leaguebot.framework.services.queue.change_types import StepContext
    from leaguebot.signup.services.wizard_answers import ANSWER, JUDGE, answer_change

    league = await _league(tmp_path, state=_TEAMMATE_STEP)
    await base_role_held(league)
    bot = league.bot
    change = answer_change(
        signup=lambda: bot.signup_module_service, queue_of=lambda: bot.change_queue,
        config=bot.config_service, drivers=lambda: bot.driver_service,
        now=lambda: league.clock.now, arm_once=MagicMock(),
    )
    payload = {"user_id": str(SIGNING_UP), "channel_id": KEVIN_CHANNEL, "button": "teammate",
               "value": str(LIAM)}

    result = await change.steps[JUDGE].run(StepContext(
        bot=bot, db_path=league.db_path, change_id=1, kind=ANSWER, payload=dict(payload),
        what="an answer", actor_id=SIGNING_UP, actor_name="Kevin",
        named=f"`Kevin` (<@{SIGNING_UP}>)", steps=(), now=league.clock.now, step_name=JUDGE,
        step_payload=dict(payload),
    ))

    [line] = result.lines
    assert "the Preferred Teammate step of" in line and _NO_BASE_ROLE in line, line
    assert result.then == ()


@pytest.mark.parametrize("holds", [
    pytest.param(True, id="holding the base role"),
    pytest.param(False, id="without the base role"),
])
async def test_a_member_the_bot_has_not_cached_is_looked_up_before_a_pick_is_judged(
    tmp_path, holds
):
    """Liam is in the server, but the bot's own list of members lacks him, so Discord is asked.
    Kevin picks him at the teammate question and the queue runs. Where Liam holds the league's
    base role he is kept as "Liam (liam)"; where he does not, Kevin is told so, and nothing is
    kept. Kevin is never told that Liam has left the server."""
    league = await _league(tmp_path, state=_TEAMMATE_STEP)
    await base_role_held(league, *((LIAM,) if holds else ()))
    league.guild.get_member = MagicMock(
        side_effect=lambda uid: None if uid == LIAM else league._member_or_none(uid)
    )

    press = await kevin_picks(league, LIAM)
    await run_queue(league.bot)

    told = f"{acknowledgement(press)}\n{updated_reply(press)}"
    assert "no longer in the server" not in told
    assert (_NO_BASE_ROLE in told) is not holds
    assert (await _draft(league)).get("preferred_teammate") == ("Liam (liam)" if holds else None)


@pytest.mark.parametrize("server_missing", [
    pytest.param(False, id="Discord fails the lookup"),
    pytest.param(True, id="the league's server is not to be found"),
])
async def test_a_member_who_cannot_be_looked_up_stops_the_pick_rather_than_refusing_it(
    tmp_path, server_missing
):
    """Kevin, at the teammate question, picks Liam, who holds the league's base role. Before the
    pick's turn comes Discord begins to fail the lookup of Liam (503), or the bot loses sight of
    the league's server. When the queue runs, the turns in Kevin's channel stop on the pick:
    neither Kevin nor the log channel is told that Liam has left the server or that the pick is
    refused, and nothing is kept. Once Liam can be found again a Retry keeps him as
    "Liam (liam)"."""
    league = await _league(tmp_path, state=_TEAMMATE_STEP)
    await base_role_held(league, LIAM)

    press = await kevin_picks(league, LIAM)
    if server_missing:
        league.bot.get_guild = MagicMock(return_value=None)
    else:
        league.fetch_fails[LIAM] = http_error(
            discord.HTTPException, status=503, text="Service Unavailable"
        )
    await run_queue(league.bot)

    assert await stopped_job(league.db_path, KEVIN_LANE) is not None
    for told in (updated_reply(press), league.log()):
        assert "no longer in the server" not in told
        assert "refused for" not in told
    assert "preferred_teammate" not in await _draft(league)

    league.bot.get_guild = MagicMock(return_value=league.guild)
    league.fetch_fails.clear()
    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path) is None
    assert (await _draft(league))["preferred_teammate"] == "Liam (liam)"


@pytest.mark.parametrize("fake", [
    pytest.param(False, id="a real driver"),
    pytest.param(True, id="a fake driver"),
])
async def test_a_real_driver_picks_their_teammate_and_a_fake_driver_s_is_typed(tmp_path, fake):
    """Kevin, a real driver, or Mock Alpha, a fake driver under test mode answered for by the
    league admin Admin (77), is at the driver type question. Reserve Driver is pressed and the
    queue runs, so the teammate question is posted; then "Liam" is typed in the channel and the
    queue runs again.

    Kevin is asked to pick from the server's members, with the member picker above No Preference
    and Cancel Signup. What he types is refused in his channel with a message pointing to the
    menu, nothing is kept, and his wizard still asks the question.

    Mock Alpha's question asks for a username, with No Preference and Cancel Signup alone, and
    "Liam" is kept as its preferred teammate, its wizard moving on to the notes."""
    from leaguebot.signup.services.signup_views import DriverTypeButtonView
    from tests.signup.test_wizard_changes import MOCK
    from tests.support.change_queue import button_rows, tier_member
    from tests.support.season_league import ADMIN_ID

    draft = {"nationality": "British", "platform": "Steam", "platform_id": "kevin7"}
    league = await _league(tmp_path, state="COLLECTING_DRIVER_TYPE", draft=draft)
    await _mock_alpha_at(league, "COLLECTING_DRIVER_TYPE", draft=draft)
    await league.set_test_mode(True)
    driver, channel_id = (MOCK, MOCK_CHANNEL) if fake else (SIGNING_UP, KEVIN_CHANNEL)
    actor = tier_member("admin", member_id=ADMIN_ID) if fake else _kevin(league)
    press = member_interaction(league.bot, user=actor)
    press.guild = league.guild
    press.channel_id = channel_id
    press.channel = chan = league.channel(channel_id)
    view = DriverTypeButtonView(
        str(driver), league.bot.change_queue, signup=league.bot.signup_module_service,
        config=league.bot.config_service, drivers=league.bot.driver_service,
    )
    [button] = [child for child in view.children
                if getattr(child, "label", None) == "Reserve Driver"]
    await button.callback(press)
    await run_queue(league.bot)

    [asked] = chan.texts
    rows = [[item.custom_id for item in row.children]
            for row in button_rows(chan.send.call_args.kwargs["view"])]
    assert asked.endswith(
        "Enter your preferred teammate's username, or press **No Preference**." if fake else
        "Pick your preferred teammate from the server's members, or press **No Preference**."
    ), asked
    buttons = ["tmmate_nopref", "tmmate_cancel"]
    assert rows == ([buttons] if fake else [["tmmate_pick"], buttons])

    await _typed_by(league, actor, channel_id, "Liam")
    await run_queue(league.bot)

    wizard = await _wizard_of(league, driver)
    if fake:
        assert wizard["draft"]["preferred_teammate"] == "Liam"
        assert wizard["wizard_state"] == "COLLECTING_NOTES"
    else:
        assert "preferred_teammate" not in wizard["draft"]
        assert wizard["wizard_state"] == _TEAMMATE_STEP
        assert chan.texts[1:] == [_PICK_FROM_THE_MENU]


#: The platform question Kevin answers, posted earlier in his signup channel.
PLATFORM_QUESTION = 7101


@pytest.mark.parametrize(("refusal", "warned", "gone"), [
    pytest.param(http_error(discord.Forbidden, status=403, text="Missing Permissions"), 1, 0,
                 id="the edit refused"),
    pytest.param(http_error(discord.NotFound, status=404, text="Unknown Message"), 0, 1,
                 id="the question already gone"),
])
async def test_an_answered_question_discord_will_not_edit_is_noted_and_the_answer_stands(
    tmp_path, refusal, warned, gone,
):
    """Kevin's wizard asks his platform, the question standing in his signup channel with its
    buttons. He presses Steam on it, and the queue runs; Discord refuses the edit that would take
    the question's answer buttons off (403), or finds the question already gone (404). His answer
    stands all the same: his platform is saved as Steam, his wizard asks his platform ID (posted
    in his channel) and the turns in his channel are not stopped. Where the edit is refused, the
    log channel has one ⚠️ line under Signup naming his signup channel; where the question is
    already gone, one line under Signup saying so, and no ⚠️ line."""
    from tests.support.change_queue import posted_earlier
    from tests.support.season_league import BOT_USER_ID
    from leaguebot.signup.services.signup_views import PlatformButtonView

    league = await _league(tmp_path, state="COLLECTING_PLATFORM", draft={"nationality": "British"})
    question = posted_earlier(
        league.channel(KEVIN_CHANNEL), PLATFORM_QUESTION, author=BOT_USER_ID,
        content="Step 2 — Platform",
        view=PlatformButtonView(str(SIGNING_UP), league.bot.change_queue), edit_fails=refusal,
    )

    await _press_platform(league, "Steam", message=question)
    await run_queue(league.bot)

    assert (await _draft(league))["platform"] == "Steam"
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_PLATFORM_ID"
    assert any("Step 3 — Platform ID" in text for text in _texts(league))
    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    question.edit.assert_awaited_once()
    about = [line for line in league.log().splitlines()
             if f"<#{KEVIN_CHANNEL}>" in line and " | Signup | " in line]
    assert (len([line for line in about if "⚠️" in line]),
            len([line for line in about if "already gone" in line])) == (warned, gone), league.log()


# ---------------------------------------------------------------------------
# The last answer (C83)
# ---------------------------------------------------------------------------


async def test_the_last_answer_commits_the_record_and_posts_the_review_panel_as_jobs(tmp_path):
    """Kevin has answered every question but his notes, and types "Happy to race anywhere". At
    once nothing is saved and no panel posted. When the queue runs his signup is saved with
    every answer and his notes, he is Pending Admin Approval, his wizard is cleared, the review
    panel is posted in his channel, his wizard row records that panel's message as the latest
    review panel, and the ⏳ is taken off his message.

    His first review panel replaces none, so no earlier panel is looked for. His channel, read
    back as it stands, holds a review panel with its three buttons, which a first submission never
    has: it is there to show whether one is looked for. It is left as it was, and the log channel
    has no ⚠️ line and no "already gone" line about his channel."""
    from tests.support.change_queue import posted_earlier, read_back
    from tests.support.season_league import BOT_USER_ID
    from leaguebot.signup.services.signup_views import AdminReviewView

    league = await _league(tmp_path, state="COLLECTING_NOTES", draft=ANSWERED_TO_NOTES)
    chan = league.channel(KEVIN_CHANNEL)
    read_back(chan)
    probe = posted_earlier(
        chan, EARLIER_PANEL, author=BOT_USER_ID, content="**📋 Signup Review**",
        view=AdminReviewView(str(SIGNING_UP), router=MagicMock(), signup=MagicMock(),
                             drivers=MagicMock(), config=MagicMock()),
    )

    message = await _type(league, "Happy to race anywhere")

    assert await league.rows(
        "SELECT * FROM signup_records WHERE discord_user_id = ?", str(SIGNING_UP)
    ) == []
    assert _panels(league) == []

    await run_queue(league.bot)

    [record] = await league.rows(
        "SELECT * FROM signup_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )
    assert (record["nationality"], record["notes"]) == ("British", "Happy to race anywhere")
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    wizard = await _wizard(league)
    assert wizard["wizard_state"] == "UNENGAGED"
    assert await _draft(league) == {}
    assert len(_panels(league)) == 1
    assert wizard["review_panel_message_id"] == _panel_message_id(league)
    assert MARK not in message.marks
    probe.edit.assert_not_awaited()
    assert [line for line in league.log().splitlines()
            if f"<#{KEVIN_CHANNEL}>" in line and ("⚠️" in line or "already gone" in line)] == []


async def test_the_last_answer_hands_the_submission_to_the_league_and_the_panel_comes_back_on_the_lane(
    tmp_path,
):
    """Kevin types his notes, his last answer, and the queue runs. His `signup.answer` turn runs
    on his channel's lane; it hands a `signup.submit` change, asked after it, to the league lane;
    that asks back a `signup.panel` change, asked after it, on his lane, which posts the panel.
    All three are done, and his ⏳ came off only once the panel was up (R10)."""
    league = await _league(tmp_path, state="COLLECTING_NOTES", draft=ANSWERED_TO_NOTES)

    await _type(league, "Happy to race anywhere")
    await run_queue(league.bot)

    [answer] = await _changes_of(league, ANSWER_KIND)
    [submit] = await _changes_of(league, SUBMIT_KIND)
    [panel] = await _changes_of(league, PANEL_KIND)
    assert (_lane(answer), _lane(submit), _lane(panel)) == (KEVIN_LANE, "league", KEVIN_LANE)
    assert answer["id"] < submit["id"] < panel["id"]
    assert {answer["state"], submit["state"], panel["state"]} == {"DONE"}
    assert len(_panels(league)) == 1
    panel_jobs = [job["name"] for job in await step_rows(league.db_path, panel["id"])]
    assert panel_jobs[-1] == "clear_mark"


#: The review panel posted for Kevin's signup before a manager asked him to correct it, and a
#: question of his carrying only Cancel Signup, both standing in his signup channel.
EARLIER_PANEL, CANCEL_ONLY_QUESTION = 7102, 7103
#: The review panel's three buttons.
REVIEW_BUTTONS = {"admin_approve", "admin_request_changes", "admin_reject"}


async def _corrected(
    tmp_path: Any, *, panel_fails: BaseException | None = None,
    read_fails: BaseException | None = None,
) -> tuple[SeasonLeague, dict[int, Any]]:
    """A league manager asked Kevin to correct his platform ID: he is Pending Driver Correction,
    his signup already saved with "kevin7", his wizard asking the platform ID again. His signup
    channel holds, from earlier, the review panel with its three buttons (an edit of it raising
    *panel_fails* where given) and a question carrying only Cancel Signup, and is read back as it
    stands (the read raising *read_fails* where given). Gives the league and those two messages
    by id."""
    from tests.support.change_queue import posted_earlier, read_back
    from tests.support.season_league import BOT_USER_ID
    from leaguebot.signup.services.signup_views import AdminReviewView, WithdrawButtonView

    draft = dict(ANSWERED_TO_NOTES, notes="Happy to race anywhere", _is_correction=True)
    league = await _league(tmp_path, state="COLLECTING_PLATFORM_ID", draft=draft,
                           driver_state="PENDING_DRIVER_CORRECTION")
    await league.write(
        "INSERT INTO signup_records (created_at, season_id, discord_user_id, nationality, platform, "
        "platform_id, driver_type, notes) "
        "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'British', 'Steam', 'kevin7', 'Full-Time Driver', "
        "'Happy to race anywhere')",
        SEASON_ID, str(SIGNING_UP),
    )
    chan = league.channel(KEVIN_CHANNEL)
    read_back(chan, fails=read_fails)
    services = {"signup": MagicMock(), "drivers": MagicMock(), "config": MagicMock()}
    earlier = {
        EARLIER_PANEL: posted_earlier(
            chan, EARLIER_PANEL, author=BOT_USER_ID, content="**📋 Signup Review**",
            view=AdminReviewView(str(SIGNING_UP), router=MagicMock(), **services),
            edit_fails=panel_fails,
        ),
        CANCEL_ONLY_QUESTION: posted_earlier(
            chan, CANCEL_ONLY_QUESTION, author=BOT_USER_ID, content="Step 1 — Nationality",
            view=WithdrawButtonView(str(SIGNING_UP), league.bot.change_queue),
        ),
    }
    return league, earlier


async def test_a_corrected_answer_commits_the_correction_and_posts_a_fresh_panel(tmp_path):
    """A league manager asked Kevin to correct his platform ID: he is Pending Driver Correction,
    his signup already saved with "kevin7", his wizard asking the platform ID again, and the
    earlier review panel and a question carrying only Cancel Signup still stand in his channel.
    He types "kevin_new" and the queue runs. His same signup record now holds "kevin_new", he is
    Pending Admin Approval again, a fresh review panel is posted in his channel with its
    Approve, Request Changes and Reject buttons, and his wizard row records the fresh panel's
    message, not the earlier one's, as the latest review panel. The earlier panel is edited once to carry no
    buttons, notifying no one; the question carrying only Cancel Signup is left as it was."""
    league, earlier = await _corrected(tmp_path)
    [before] = await league.rows(
        "SELECT id FROM signup_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )

    await _type(league, "kevin_new")
    await run_queue(league.bot)

    [after] = await league.rows(
        "SELECT id, platform_id FROM signup_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )
    assert (after["id"], after["platform_id"]) == (before["id"], "kevin_new")
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    [fresh] = _panels(league)
    assert {getattr(child, "custom_id", None)
            for child in fresh.kwargs["view"].children} >= REVIEW_BUTTONS
    recorded = (await _wizard(league))["review_panel_message_id"]
    assert recorded == _panel_message_id(league) != EARLIER_PANEL
    panel = earlier[EARLIER_PANEL]
    assert panel.components == []
    [edit] = panel.edit.await_args_list
    nobody = edit.kwargs.get("allowed_mentions")
    assert nobody is not None and not (nobody.everyone or nobody.roles or nobody.users)
    earlier[CANCEL_ONLY_QUESTION].edit.assert_not_awaited()


@pytest.mark.parametrize(("panel_fails", "read_fails", "warned", "gone"), [
    pytest.param(None, http_error(discord.Forbidden, status=403, text="Missing Access"), 1, 0,
                 id="the channel not read"),
    pytest.param(http_error(discord.NotFound, status=404, text="Unknown Message"), None, 0, 1,
                 id="the earlier panel already gone"),
])
async def test_an_earlier_panel_discord_will_not_strip_is_noted_and_the_fresh_panel_stands(
    tmp_path, panel_fails, read_fails, warned, gone,
):
    """As the corrected answer above, Kevin types "kevin_new" to correct his platform ID and the
    queue runs; but Discord refuses to read his signup channel back (403), or finds the earlier
    review panel already gone when its buttons are taken off (404). The correction stands all the
    same: his signup holds "kevin_new", he is Pending Admin Approval, the fresh review panel is
    posted in his channel and the turns in his channel are not stopped. Where the channel is not
    read, the log channel has one ⚠️ line under Signup naming his signup channel; where the earlier
    panel is already gone, one line under Signup naming it and saying so, and no ⚠️ line."""
    league, _earlier = await _corrected(tmp_path, panel_fails=panel_fails, read_fails=read_fails)

    await _type(league, "kevin_new")
    await run_queue(league.bot)

    [record] = await league.rows(
        "SELECT platform_id FROM signup_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )
    assert record["platform_id"] == "kevin_new"
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert len(_panels(league)) == 1
    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    about = [line for line in league.log().splitlines()
             if f"<#{KEVIN_CHANNEL}>" in line and " | Signup | " in line]
    assert (len([line for line in about if "⚠️" in line]),
            len([line for line in about if "already gone" in line])) == (warned, gone), league.log()



# ---------------------------------------------------------------------------
# A fake driver's wizard, answered by a league admin (#600, D2, D13)
# ---------------------------------------------------------------------------

#: Mock Alpha's signup channel.
MOCK_CHANNEL = 6499


async def _mock_alpha_at(league: SeasonLeague, state: str,
                         draft: dict[str, Any] | None = None,
                         slots: Sequence[Any] = ()) -> None:
    """Mock Alpha, a fake driver (`test_wizard_changes.MOCK`), part-way through signing up beside
    Kevin: Pending Signup Completion, no member of the server behind it, its wizard at *state*
    holding *draft*, asking its nationality and offering the time slots *slots*, in its own signup
    channel (`MOCK_CHANNEL`), standing and recording what it is sent."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.signup.models.signup_module import (
        ConfigSnapshot,
        SignupWizardRecord,
        WizardState,
    )
    from leaguebot.signup.services.signup_module_service import SignupModuleService
    from tests.signup.test_wizard_changes import MOCK, MOCK_NAME

    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, 'PENDING_SIGNUP_COMPLETION', 1, ?)",
        str(MOCK), MOCK_NAME,
    )
    league.absent.add(MOCK)
    async with get_connection(league.db_path) as db:
        await SignupModuleService(league.db_path).save_wizard_on(db, SignupWizardRecord(
            id=-1,
            discord_user_id=str(MOCK),
            wizard_state=WizardState(state),
            signup_channel_id=MOCK_CHANNEL,
            config_snapshot=ConfigSnapshot(
                nationality_accepted=True,
                time_type="TIME_TRIAL",
                time_image_required=False,
                selected_track_ids=[],
                slots=list(slots),
                team_names=["Alpha", "Beta"],
            ),
            draft_answers=dict(draft or {}),
            current_lap_track_index=0,
            last_activity_at=league.clock.now.isoformat(),
        ))
        await db.commit()
    made = league._recording(channel(MOCK_CHANNEL, league.events))
    made.guild = league.guild
    made.posted = []
    made.set_permissions = AsyncMock()
    league.channels[MOCK_CHANNEL] = made


def _signup_entries(league: SeasonLeague) -> list[str]:
    """The log channel's entries written under "Signup", each whole as a reader sees it, the
    backticks that keep a mention from notifying taken out."""
    import re

    log = league.log().replace("`", "")
    return [entry for entry in re.split(r"\n?―+\n?", log) if "| Signup |" in entry]


async def _typed_by(league: SeasonLeague, author: Any, channel_id: int, content: str) -> Any:
    """*author* types *content* in the signup channel *channel_id*, and the signup cog hears it.
    Gives the message."""
    from leaguebot.signup.cogs.signup_cog import SignupCog

    message = typed_message(league.channel(channel_id), author, content,
                            created_at=league.clock.now)
    message.guild = league.guild
    cog = SignupCog.__new__(SignupCog)
    cog.bot = league.bot
    await cog.on_message(message)
    return message


async def _wizard_of(league: SeasonLeague, user_id: int) -> dict[str, Any]:
    import json

    [row] = await league.rows(
        "SELECT * FROM signup_wizard_records WHERE discord_user_id = ?", str(user_id)
    )
    return dict(row, draft=json.loads(row["draft_answers_json"] or "{}"))


async def test_a_league_admin_s_typed_answer_is_saved_on_the_fake_driver_s_wizard(tmp_path):
    """The server is in test mode. Mock Alpha, a fake driver, is at the nationality question,
    beside Kevin at his. The league admin Admin (77) types "British" in Mock Alpha's signup
    channel. At once the message is marked ⏳ and one `signup.answer` change waits on the lane of
    Mock Alpha's channel. When the queue runs, Mock Alpha's nationality is saved as British and
    its wizard asks the platform question, posted in its channel; Kevin's wizard is untouched, and
    no wizard is started or answered for the admin."""
    from tests.signup.test_wizard_changes import MOCK
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID

    league = await _league(tmp_path)
    await _mock_alpha_at(league, "COLLECTING_NATIONALITY")
    await league.set_test_mode(True)
    kevin_before = await _wizard(league)

    message = await _typed_by(
        league, tier_member("admin", member_id=ADMIN_ID), MOCK_CHANNEL, "British"
    )

    assert MARK in message.marks
    [change] = await _changes_of(league, ANSWER_KIND)
    assert _lane(change) == f"channel:{MOCK_CHANNEL}"

    await run_queue(league.bot)

    mock = await _wizard_of(league, MOCK)
    assert mock["draft"]["nationality"] == "British"
    assert mock["wizard_state"] == "COLLECTING_PLATFORM"
    assert any("Step 2 — Platform" in text for text in league.channel(MOCK_CHANNEL).texts)
    assert await _wizard(league) == kevin_before
    assert await league.rows(
        "SELECT * FROM signup_wizard_records WHERE discord_user_id = ?", str(ADMIN_ID)
    ) == []


@pytest.mark.parametrize(
    "fake,test_mode",
    [(False, True), (True, False)],
    ids=["a-real-driver-s-channel-under-test-mode", "a-fake-driver-s-channel-with-test-mode-off"],
)
async def test_a_league_admin_typing_in_a_wizard_not_theirs_to_answer_is_ignored(
    tmp_path, fake, test_mode
):
    """Kevin, a real driver, and Mock Alpha, a fake driver, are each at the nationality question;
    test mode is on or off as the case says. The league admin Admin (77) types "British" in
    Kevin's channel under test mode, or in Mock Alpha's with test mode off. The message is not
    marked, no `signup.answer` change is asked, and once the queue runs neither wizard has
    changed."""
    from tests.signup.test_wizard_changes import MOCK
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID

    league = await _league(tmp_path)
    await _mock_alpha_at(league, "COLLECTING_NATIONALITY")
    await league.set_test_mode(test_mode)
    before = (await _wizard(league), await _wizard_of(league, MOCK))

    message = await _typed_by(
        league, tier_member("admin", member_id=ADMIN_ID),
        MOCK_CHANNEL if fake else KEVIN_CHANNEL, "British",
    )
    await run_queue(league.bot)

    assert MARK not in message.marks
    assert await _changes_of(league, ANSWER_KIND) == []
    assert (await _wizard(league), await _wizard_of(league, MOCK)) == before


async def test_a_league_admin_s_press_on_a_fake_driver_s_wizard_is_saved_as_its_answer(tmp_path):
    """The server is in test mode. Mock Alpha, a fake driver, has given its nationality and is at
    the platform question. The league admin Admin (77) presses Steam on it, the view built for
    Mock Alpha and handed the change queue, the signup service, the configuration service and the
    driver service. At once the admin is answered privately that it is under way. When the queue
    runs Mock Alpha's platform is saved as Steam and its wizard asks the platform ID, posted in
    its channel. The answer's log line, "Platform: Steam", names Admin, who answered, and Mock
    Alpha by its test name, and nothing in the log channel mentions Mock Alpha's ID."""
    from leaguebot.signup.services.signup_views import PlatformButtonView
    from tests.signup.test_wizard_changes import MOCK, MOCK_NAME
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID

    league = await _league(tmp_path)
    await _mock_alpha_at(league, "COLLECTING_PLATFORM", draft={"nationality": "British"})
    await league.set_test_mode(True)

    press = member_interaction(league.bot, user=tier_member("admin", member_id=ADMIN_ID))
    press.guild = league.guild
    press.channel_id = MOCK_CHANNEL
    press.channel = league.channel(MOCK_CHANNEL)
    view = PlatformButtonView(
        str(MOCK), league.bot.change_queue, signup=league.bot.signup_module_service,
        config=league.bot.config_service, drivers=league.bot.driver_service,
    )
    [button] = [child for child in view.children if getattr(child, "label", None) == "Steam"]
    await button.callback(press)

    assert acknowledgement(press).startswith("⏳")

    await run_queue(league.bot)

    mock = await _wizard_of(league, MOCK)
    assert mock["draft"]["platform"] == "Steam"
    assert mock["wizard_state"] == "COLLECTING_PLATFORM_ID"
    assert any("Step 3 — Platform ID" in text for text in league.channel(MOCK_CHANNEL).texts)
    [answered] = _signup_entries(league)
    assert "Platform: Steam" in answered, answered
    assert f"<@{ADMIN_ID}>" in answered and MOCK_NAME in answered, answered
    assert f"<@{MOCK}>" not in league.log().replace("`", ""), league.log()


async def test_a_league_admin_picks_a_fake_driver_s_availability_on_its_menu(tmp_path):
    """The server is in test mode. Mock Alpha, a fake driver, is at the platform ID question, the
    league offering Monday 19:00, Wednesday 20:00 and Friday 21:00. The league admin Admin (77)
    types "mock1" in its channel and the queue runs: its availability question is posted with the
    menu of the three slots above Cancel Signup, as a real driver's is. Admin picks Wednesday on
    it and the queue runs: Wednesday is kept as Mock Alpha's availability and its wizard asks the
    driver type. The answer's one log line, "Availability: Wednesday 20:00 UTC", names Admin, who
    answered, and Mock Alpha by its test name."""
    from tests.signup.test_wizard_availability import _slots
    from tests.signup.test_wizard_changes import MOCK, MOCK_NAME
    from tests.support.change_queue import button_rows, tier_member
    from tests.support.season_league import ADMIN_ID
    from tests.support.slot_picker import pick_slots

    league = await _league(tmp_path)
    await _mock_alpha_at(league, "COLLECTING_PLATFORM_ID",
                         draft={"nationality": "British", "platform": "Steam"}, slots=_slots())
    await league.set_test_mode(True)
    admin = tier_member("admin", member_id=ADMIN_ID)

    await _typed_by(league, admin, MOCK_CHANNEL, "mock1")
    await run_queue(league.bot)

    chan = league.channel(MOCK_CHANNEL)
    view = chan.send.call_args.kwargs["view"]
    assert [[item.custom_id for item in row.children] for row in button_rows(view)] == [
        ["avail_pick"], ["avail_cancel"]
    ]

    press = member_interaction(league.bot, user=admin)
    press.guild = league.guild
    press.channel_id = MOCK_CHANNEL
    press.channel = chan
    await pick_slots(view, press, "Wed_20_00")
    await run_queue(league.bot)

    mock = await _wizard_of(league, MOCK)
    assert mock["draft"]["availability_slot_ids"] == ["Wed_20_00"]
    assert mock["wizard_state"] == "COLLECTING_DRIVER_TYPE"
    [answered] = _signup_entries(league)
    assert "Availability: Wednesday 20:00 UTC" in answered, answered
    assert f"<@{ADMIN_ID}>" in answered and MOCK_NAME in answered, answered


async def test_a_stale_press_on_a_fake_driver_s_wizard_refused_as_it_runs_names_it_by_its_test_name(
    tmp_path,
):
    """The server is in test mode. Mock Alpha, a fake driver, has answered its platform and is at
    the platform ID question. A league admin's press of Steam on its platform question, asked
    before the answer moved the wizard on, comes up as the queue runs it: the answer change's
    judge job is run for that press, whose payload names the button and no owner. It is refused,
    and its one log line names the step of Mock Alpha's signup wizard by its test name and
    mentions no account by Mock Alpha's ID."""
    from leaguebot.framework.services.queue.change_types import StepContext
    from leaguebot.signup.services.wizard_answers import ANSWER, JUDGE, answer_change
    from tests.signup.test_wizard_changes import MOCK, MOCK_NAME
    from tests.support.season_league import ADMIN_ID

    league = await _league(tmp_path)
    await _mock_alpha_at(league, "COLLECTING_PLATFORM_ID",
                         draft={"nationality": "British", "platform": "Steam"})
    await league.set_test_mode(True)
    bot = league.bot
    change = answer_change(
        signup=lambda: bot.signup_module_service, queue_of=lambda: bot.change_queue,
        config=bot.config_service, drivers=lambda: bot.driver_service,
        now=lambda: league.clock.now, arm_once=MagicMock(),
    )
    payload = {"user_id": str(MOCK), "channel_id": MOCK_CHANNEL, "button": "platform",
               "value": "Steam"}

    result = await change.steps[JUDGE].run(StepContext(
        bot=bot, db_path=league.db_path, change_id=1, kind=ANSWER, payload=dict(payload),
        what="an answer", actor_id=ADMIN_ID, actor_name="Admin", named=f"`Admin` (<@{ADMIN_ID}>)",
        steps=(), now=league.clock.now, step_name=JUDGE, step_payload=dict(payload),
    ))

    [line] = result.lines
    assert f"step of `{MOCK_NAME}`'s signup wizard" in line, line
    assert f"<@{MOCK}>" not in line, line


async def test_a_league_admin_s_last_answer_submits_the_fake_driver_s_signup_for_review(tmp_path):
    """The server is in test mode. Mock Alpha, a fake driver, has answered every question but its
    notes, its draft naming it "Mock Alpha". The league admin Admin (77) types "Happy to race
    anywhere" in Mock Alpha's signup channel, and the queue runs. Mock Alpha's signup is saved
    under its ID with its test name and those notes, it is Pending Admin Approval, and one review
    panel is posted in its channel, naming it "Mock Alpha" and mentioning no account by its ID;
    no signup is saved for the admin. The log channel's Submitted line, and every other line
    under "Signup", names Admin, who answered, and Mock Alpha by its test name, and nothing in the
    log channel mentions Mock Alpha's ID."""
    from tests.signup.test_wizard_changes import MOCK, MOCK_NAME
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID

    league = await _league(tmp_path)
    await _mock_alpha_at(league, "COLLECTING_NOTES", draft=dict(
        ANSWERED_TO_NOTES, discord_username=MOCK_NAME, server_display_name=MOCK_NAME,
    ))
    await league.set_test_mode(True)

    await _typed_by(
        league, tier_member("admin", member_id=ADMIN_ID), MOCK_CHANNEL, "Happy to race anywhere"
    )
    await run_queue(league.bot)

    [record] = await league.rows(
        "SELECT * FROM signup_records WHERE discord_user_id = ?", str(MOCK)
    )
    assert (record["server_display_name"], record["notes"]) == (
        MOCK_NAME, "Happy to race anywhere"
    )
    [profile] = await league.rows(
        "SELECT current_state FROM driver_profiles WHERE discord_user_id = ?", str(MOCK)
    )
    assert profile["current_state"] == "PENDING_ADMIN_APPROVAL"
    [panel] = [call for call in league.channel(MOCK_CHANNEL).send.call_args_list
               if type(call.kwargs.get("view")).__name__ == "AdminReviewView"]
    shown = str(panel.args[0] if panel.args else panel.kwargs.get("content"))
    assert MOCK_NAME in shown and f"<@{MOCK}>" not in shown
    assert await league.rows(
        "SELECT * FROM signup_records WHERE discord_user_id = ?", str(ADMIN_ID)
    ) == []
    entries = _signup_entries(league)
    assert [entry for entry in entries if "| Signup | Submitted" in entry], entries
    for entry in entries:
        assert f"<@{ADMIN_ID}>" in entry and MOCK_NAME in entry, entry
    assert f"<@{MOCK}>" not in league.log().replace("`", ""), league.log()


#: What a real driver who types at the teammate question is told.
_PICK_FROM_THE_MENU = (
    "❌ Please pick your preferred teammate from the menu, or press **No Preference**."
)

#: For each step, what Kevin types, and the refusal and step name the wizard gives him today.
_REFUSED = [
    pytest.param("COLLECTING_NATIONALITY", "Atlantis", "Nationality",
                 "❌ Invalid nationality. Please enter your full nationality (e.g. `British`) "
                 "or country name (e.g. `United Kingdom`), or type `other`.",
                 id="nationality"),
    pytest.param("COLLECTING_PLATFORM", "Commodore", "Platform",
                 "❌ Invalid platform. Please choose one of: Steam / EA / Xbox / PlayStation",
                 id="platform"),
    pytest.param("COLLECTING_PLATFORM_ID", "   ", "Platform ID",
                 "❌ Platform ID cannot be empty.", id="platform id"),
    pytest.param("COLLECTING_AVAILABILITY", "evenings", "Availability",
                 "❌ Please pick the time slots you can attend from the menu.", id="availability"),
    pytest.param("COLLECTING_DRIVER_TYPE", "Part-Time", "Driver Type",
                 "❌ Please choose one of: Full-Time Driver / Reserve Driver", id="driver type"),
    pytest.param("COLLECTING_PREFERRED_TEAMS", "Alpha, Beta, Gamma, Delta", "Preferred Teams",
                 "❌ Please select up to 3 teams.", id="preferred teams"),
    pytest.param("COLLECTING_PREFERRED_TEAMMATE", "Liam", "Preferred Teammate",
                 _PICK_FROM_THE_MENU, id="preferred teammate"),
    pytest.param("COLLECTING_PREFERRED_TEAMMATE", "No preference", "Preferred Teammate",
                 _PICK_FROM_THE_MENU, id="preferred teammate, no preference"),
    pytest.param("COLLECTING_LAP_TIME", "quick", "Lap Times",
                 "❌ Invalid Time Trial time. Use format `M:ss.mmm` (e.g. `1:23.456`).",
                 id="lap time"),
    pytest.param("COLLECTING_NOTES", "x" * 51, "Notes",
                 "❌ Notes must be 50 characters or fewer.", id="notes"),
]


@pytest.mark.parametrize(("state", "typed", "step", "refusal"), _REFUSED)
def test_judge_answer_holds_each_step_s_rules(state, typed, step, refusal):
    """Kevin's wizard is at *state*: Time Trial times, one track to time, no screenshot asked,
    nationality required, no availability slots. He types *typed*. Judged on its own, without a
    database or Discord, the answer is refused with today's reply for that step, and the refusal
    names the step its log line names."""
    from types import SimpleNamespace

    from leaguebot.signup.models.signup_module import (
        ConfigSnapshot,
        SignupWizardRecord,
        WizardState,
    )
    from leaguebot.signup.services.wizard_changes import Refused, judge_answer

    wizard = SignupWizardRecord(
        id=1,
        discord_user_id=str(SIGNING_UP),
        wizard_state=WizardState(state),
        signup_channel_id=KEVIN_CHANNEL,
        config_snapshot=ConfigSnapshot(
            nationality_accepted=True,
            time_type="TIME_TRIAL",
            time_image_required=False,
            selected_track_ids=["01"],
            slots=[],
            team_names=["Alpha", "Beta"],
        ),
        draft_answers={},
        current_lap_track_index=0,
        last_activity_at="2026-10-13T12:00:00+00:00",
    )

    judged = judge_answer(wizard, SimpleNamespace(content=typed, attachments=[]))

    assert isinstance(judged, Refused)
    assert (judged.step, judged.reply) == (step, refusal)


# ---------------------------------------------------------------------------
# What Discord can take (#459)
# ---------------------------------------------------------------------------

#: The longest message Discord takes.
DISCORD_LIMIT = 2000


def _over_the_limit(content: str, _kwargs: dict[str, Any]) -> bool:
    """Discord refuses a message longer than it takes."""
    return len(content) > DISCORD_LIMIT


async def test_a_long_wrong_answer_is_refused_in_one_message(tmp_path):
    """Kevin is asked his preferred teams (the league's are Alpha and Beta) and types one name
    1,990 characters long, which is no team. Discord refuses any message over 2,000 characters.
    When the queue runs he is answered in one message in his channel, no longer than Discord
    takes, which says the team is unknown and still names Alpha and Beta as the teams he may
    choose; his lane is not stopped and his wizard still asks his preferred teams."""
    league = await _league(tmp_path, state="COLLECTING_PREFERRED_TEAMS")
    league.channel(KEVIN_CHANNEL).fail_when = _over_the_limit

    await _type(league, "Z" * 1990)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [refusal] = [text for text in _texts(league) if text.startswith("❌")]
    assert len(refusal) <= DISCORD_LIMIT
    assert refusal.startswith("❌ Unknown team(s):")
    assert "Valid teams: `Alpha`, `Beta`" in refusal
    assert (await _wizard(league))["wizard_state"] == "COLLECTING_PREFERRED_TEAMS"


# ---------------------------------------------------------------------------
# A stuck review panel released by a withdrawal (#459)
# ---------------------------------------------------------------------------

#: The manager who asked for Kevin's correction, in the lapse's case.
REVIEWER = 77
#: The timer the correction's five minutes are kept by.
CORRECTION_TIMER = "correction_lapse"


async def _submitted(tmp_path: Any) -> SeasonLeague:
    """Kevin has answered every question but his notes, and types "Happy to race anywhere"."""
    league = await _league(tmp_path, state="COLLECTING_NOTES", draft=ANSWERED_TO_NOTES)
    _refuse_the_panel(league)
    await _type(league, "Happy to race anywhere")
    return league


async def _lapsed(tmp_path: Any) -> SeasonLeague:
    """Kevin's signup is saved and manager 77 asked him for a correction five minutes ago; nobody
    chose which answer, and the correction's five minutes run out."""
    league = await _league(
        tmp_path, state="UNENGAGED", draft={"_correction_requested_by": str(REVIEWER)},
        driver_state="AWAITING_CORRECTION_PARAMETER",
    )
    await league.write(
        "INSERT INTO signup_records (created_at, season_id, discord_user_id, "
        "server_display_name, nationality, platform, platform_id, driver_type) "
        "VALUES (?, ?, ?, 'Kevin', 'Finnish', 'Steam', 'kevin7', 'Full-Time Driver')",
        league.clock.now.isoformat(), SEASON_ID, str(SIGNING_UP),
    )
    await league.write(
        "UPDATE signup_wizard_records SET correction_offered_at = ? WHERE discord_user_id = ?",
        (league.clock.now - timedelta(minutes=5)).isoformat(), str(SIGNING_UP),
    )
    _refuse_the_panel(league)
    [callback] = [call.args[1]
                  for call in league.bot.scheduler_service.register_timer.call_args_list
                  if call.args and call.args[0] == CORRECTION_TIMER]
    await callback(str(SIGNING_UP))
    return league


async def _submitted_at_length(tmp_path: Any) -> SeasonLeague:
    """As `_submitted`, but Kevin gave a platform ID and a preferred teammate of 1,900 characters
    each, so his review panel runs to two or more messages: Discord takes the earlier parts,
    refuses the last, the one carrying the buttons, and will not delete those it took, so they
    stand in his channel (`message_delete_fails`, for a test to clear)."""
    league = await _league(
        tmp_path, state="COLLECTING_NOTES",
        draft=dict(ANSWERED_TO_NOTES, platform_id="P" * 1900, preferred_teammate="T" * 1900),
    )
    _refuse_the_panel(league)
    league.channel(KEVIN_CHANNEL).message_delete_fails = http_error(text="Discord is down")
    await _type(league, "Happy to race anywhere")
    return league


def _panel_parts(league: SeasonLeague) -> list[str]:
    """The messages of Kevin's divided review panel standing in his channel, in order."""
    return [message.content for message in league.channel(KEVIN_CHANNEL).messages.values()
            if message.content.startswith("**📋 Signup Review**")
            or "P" * 1900 in message.content or "T" * 1900 in message.content]


def _refuse_the_panel(league: SeasonLeague) -> None:
    """Discord refuses the review panel in Kevin's channel, and takes every other post."""
    league.channel(KEVIN_CHANNEL).fail_when = (
        lambda _content, kwargs: type(kwargs.get("view")).__name__ == "AdminReviewView"
    )


async def _press_cancel(league: SeasonLeague) -> None:
    """Kevin presses Cancel Signup, left on an earlier question in his channel."""
    from leaguebot.signup.services.signup_views import WithdrawButtonView

    press = member_interaction(league.bot, user=_kevin(league))
    press.guild = league.guild
    press.channel_id = KEVIN_CHANNEL
    press.channel = league.channel(KEVIN_CHANNEL)
    view = WithdrawButtonView(str(SIGNING_UP), league.bot.change_queue)
    await view.withdraw_button.callback(press)


async def _leave(league: SeasonLeague) -> None:
    """Kevin leaves the league's server, and the signup cog's listener hears it."""
    from leaguebot.signup.cogs.signup_cog import SignupCog

    cog = SignupCog.__new__(SignupCog)
    cog.bot = league.bot
    await cog.on_member_remove(_kevin(league))


#: The head of the log channel's record of Kevin's correction lapsing, whatever follows it.
LAPSE_RECORDED = (
    "⌛ the correction request for `Kevin`'s signup lapsed unconfirmed "
    f"(started by `Admin` (`<@{REVIEWER}>`))"
)


def _lapse_detail(league: SeasonLeague) -> str:
    """The lines beneath the log channel's record of Kevin's correction lapsing, joined."""
    _, after = league.log().split(LAPSE_RECORDED, 1)
    detail = []
    for line in after.split("\n")[1:]:
        if not line.startswith("  "):
            break
        detail.append(line.strip())
    return " ".join(detail)


@pytest.mark.parametrize("waiting, going", [
    pytest.param(_submitted, _press_cancel, id="after his signup is submitted, he withdraws"),
    pytest.param(
        _submitted_at_length, _press_cancel,
        id="after part of his divided panel is posted, he withdraws",
    ),
    pytest.param(_lapsed, _press_cancel, id="after his correction lapses, he withdraws"),
    pytest.param(_lapsed, _leave, id="after his correction lapses, he leaves"),
])
async def test_a_withdrawn_driver_s_panel_is_no_longer_owed(tmp_path, waiting, going):
    """Kevin is owed a review panel in his channel (*waiting*: his signup just submitted, or his
    correction lapsed and he is back awaiting approval), and Discord refuses it. When the queue
    runs, the job posting it stops his channel's lane alone: the league lane is not stopped.
    Where his panel runs to several messages, its earlier parts are posted before the refusal,
    and Discord will not delete them, so they stand in his channel. Kevin then goes (*going*: he presses Cancel Signup, or leaves the server), and the league
    runs it: he is Not Signed Up. Discord takes the panel again and deletes again, and a Retry on his
    lane clears it without posting the panel, which is no longer owed to anyone: no part of it stays in his
    channel. Where his correction had
    lapsed, the log channel still records the lapse, naming manager 77 and Kevin: it happened,
    whether or not the panel it owed him is ever posted. The record says Kevin was no longer
    awaiting review and no fresh review panel was posted, never that he is back in the approval
    queue."""
    league = await waiting(tmp_path)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path, KEVIN_LANE)
    assert stopped is not None and stopped["name"] == "post_panel"
    assert await stopped_job(league.db_path, "league") is None
    assert bool(_panel_parts(league)) is (waiting is _submitted_at_length)

    await going(league)
    await run_queue(league.bot)

    assert await _driver_state(league) == "NOT_SIGNED_UP"

    league.channel(KEVIN_CHANNEL).fail_when = None
    league.channel(KEVIN_CHANNEL).message_delete_fails = None
    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path) is None
    assert [message for message in league.channel(KEVIN_CHANNEL).messages.values()
            if type(message.view).__name__ == "AdminReviewView"] == []
    assert _panel_parts(league) == []
    if waiting is _lapsed:
        assert LAPSE_RECORDED in league.log()
        detail = _lapse_detail(league)
        assert "no longer awaiting review" in detail and "no fresh review panel" in detail, detail
        assert "back in the approval queue" not in detail, detail


async def test_a_dropped_panel_whose_parts_discord_will_not_remove_still_clears(tmp_path):
    """Kevin's divided review panel stopped his lane after its earlier parts were posted, Discord
    refusing to delete them, and he has since withdrawn. When the job is retried, Discord takes
    posts again but still refuses to remove those earlier parts, which stand in his channel.
    The job cannot be discarded, so it must still clear: it completes without the panel, his lane
    is no longer stopped, and the log names the parts left for a manager to remove by hand
    (an undiscardable step completes once its work is no longer owed [ARC-CHG-034])."""
    league = await _submitted_at_length(tmp_path)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path, KEVIN_LANE)
    assert stopped is not None and stopped["name"] == "post_panel"

    await _press_cancel(league)
    await run_queue(league.bot)
    assert await _driver_state(league) == "NOT_SIGNED_UP"

    left = _panel_parts(league)
    assert left
    league.channel(KEVIN_CHANNEL).fail_when = None
    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path) is None
    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    assert "need removing by hand" in league.log()
    assert _panel_parts(league) == left
    assert [message for message in league.channel(KEVIN_CHANNEL).messages.values()
            if type(message.view).__name__ == "AdminReviewView"] == []


async def test_a_long_next_question_left_part_posted_is_removed_before_it_is_posted_again(
    tmp_path, monkeypatch,
):
    """Kevin types "British", and the next question runs to more than one message. Discord takes
    its first, refuses the second and will not delete the first: his lane stops at `show_next`.
    Once Discord answers again, Retry deletes the message left standing before it posts the
    question, so the question stands once."""
    from leaguebot.signup.services.wizard_service import WizardService

    question = "\n".join(f"Item {n:03} " + "x" * 60 for n in range(40))
    monkeypatch.setattr(
        WizardService, "_prompt_for_state", staticmethod(lambda *_a, **_k: question))
    league = await _league(tmp_path)
    held = league.channel(KEVIN_CHANNEL)
    held.fail_when = lambda content, _kwargs: "Item 039" in content
    held.message_delete_fails = http_error(text="Discord is down")

    await _type(league, "British")
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path, KEVIN_LANE))["name"] == "show_next"
    assert [m for m in held.messages.values() if "Item 000" in m.content]

    held.fail_when = None
    held.message_delete_fails = None
    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    standing = [m.content for m in held.messages.values() if "Item" in m.content]
    assert "\n".join(standing) == question


async def test_a_long_next_question_posted_but_not_recorded_stands_once_after_a_retry(
    tmp_path, monkeypatch,
):
    """Kevin types "British", and the next question runs to more than one message. It is posted
    whole, saving that it was posted fails once, as a fault of the database would, and his lane
    stops at `show_next`. Retried, the messages of the first try are deleted before the question is
    posted again, so it stands once."""
    import dataclasses

    from leaguebot.signup.services.wizard_service import WizardService

    question = "\n".join(f"Item {n:03} " + "x" * 60 for n in range(40))
    monkeypatch.setattr(
        WizardService, "_prompt_for_state", staticmethod(lambda *_a, **_k: question))
    league = await _league(tmp_path)
    held = league.channel(KEVIN_CHANNEL)
    queue = league.bot.change_queue
    change_type = queue._type("signup.answer")
    failed: list[bool] = []

    async def _record_fails_once(db: Any, ctx: Any, result: Any) -> None:
        if not failed:
            failed.append(True)
            raise RuntimeError("disk I/O error")

    queue.register(dataclasses.replace(change_type, steps={
        **change_type.steps,
        "show_next": dataclasses.replace(
            change_type.steps["show_next"], record=_record_fails_once,
        ),
    }))

    await _type(league, "British")
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path, KEVIN_LANE))["name"] == "show_next"
    assert len([m for m in held.messages.values() if "Item" in m.content]) > 1

    await retry_job(league.bot, lane=KEVIN_LANE)

    assert await stopped_job(league.db_path, KEVIN_LANE) is None
    standing = [m.content for m in held.messages.values() if "Item" in m.content]
    assert "\n".join(standing) == question
