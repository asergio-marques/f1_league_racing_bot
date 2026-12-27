"""Choosing a parameter — sending a driver back to one question, on the change queue.

Issue #208. `tests/signup/test_correction_parameter_timeout.py` covers the window *lapsing*, and
`tests/signup/test_correction_parameter_view.py` the panel and that each button re-opens its own
step; this file holds what the choice does to the driver's signup once the queue reaches it. On
the queue (#439, slice 6b, C86) a press on the correction choices asks
`signup.correction.choose` on the league lane — Kevin's state, the step re-opened, a fresh 24-hour
deadline armed by a job of its own — which asks `signup.recollect` back of his lane for the
permission and the prompt.

**It re-opens exactly one question, and the wizard must not run on from there.** The
`_is_correction` flag is what the last answer's turn reads to commit instead of continuing, so
without it a driver asked to fix their platform would be walked through every subsequent question
again. `test_the_wizard_is_marked_as_a_correction` holds it. **The one exception is a reserve
corrected to full-time** (#884): a reserve is never asked for preferred teams, so the correction
goes on to ask them, and is submitted once they are answered.

**Three of the nine parameters need the wizard set up beyond its step**, and each is the kind of
thing a reader trims: *lap times* go back to the first track, *preferred teams* clears its
sub-step counter and accumulated picks, and *driver type* takes the signup's present one into the
wizard, for the answer to be compared with.

**The write permission is set for the step being returned to, not merely restored.** A driver
returned to a typed question with typing revoked cannot answer at all.

**The reason is consumed.** It was written down when the manager asked for changes, and appears
exactly once — in the prompt the driver reads.

The league is `tests/signup/test_review_changes.py`'s: Kevin (105) awaiting a correction parameter,
the choices posted a minute ago at manager 77's request, in his signup channel (6405), which
records what it is sent and its permission edits. His wizard's configuration names two tracks
and two teams, and stands at the third lap-time track.
"""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest

from tests.signup.test_review_changes import (
    INACTIVITY_TIMER,
    KEVIN_CHANNEL,
    _answered,
    _armed,
    _driver_state,
    _league,
    _press_choice,
    _record,
    _texts,
    _wizard,
)
from tests.signup.test_wizard_availability import _slots
from tests.support.change_queue import member_interaction, run_queue, updated_reply
from tests.support.season_league import LIAM, SIGNING_UP, SeasonLeague
from tests.support.slot_picker import kevin_picks_slots
from tests.support.teammate_picker import base_role_held, kevin_picks

_ENDED = "This correction request has ended. Nothing was changed."

#: The configuration Kevin's wizard started against.
SNAPSHOT = {
    "nationality_required": True,
    "time_type": "TIME_TRIAL",
    "time_image_required": False,
    "selected_track_ids": ["1", "2"],
    "team_names": ["Alpha", "Beta"],
    "slots": [],
}


async def _awaiting(tmp_path: Any, *, state: str = "AWAITING_CORRECTION_PARAMETER",
                    **draft: Any) -> SeasonLeague:
    """Kevin at *state* (awaiting a correction parameter unless given), the choices posted a
    minute ago by 77, his wizard at the third lap-time track holding *draft* beside the
    manager who asked."""
    league = await _league(tmp_path, state=state, offered_ago=timedelta(minutes=1))
    answers = {"_correction_requested_by": "77", **draft}
    await league.write(
        "UPDATE signup_wizard_records SET config_snapshot_json = ?, draft_answers_json = ?, "
        "current_lap_track_index = 2 WHERE discord_user_id = ?",
        json.dumps(SNAPSHOT), json.dumps(answers), str(SIGNING_UP),
    )
    return league


async def _choose(league: SeasonLeague, parameter: str) -> Any:
    """Manager 77 presses *parameter* among the choices; the queue then runs."""
    press = await _press_choice(league, parameter)
    await run_queue(league.bot)
    return press


async def _draft(league: SeasonLeague) -> dict[str, Any]:
    return dict(json.loads((await _wizard(league))["draft_answers_json"] or "{}"))


def _typing(league: SeasonLeague) -> list[bool]:
    """Each permission edit of Kevin's channel's typing, in order."""
    return [call.kwargs["send_messages"]
            for call in league.channel(KEVIN_CHANNEL).set_permissions.call_args_list
            if "send_messages" in call.kwargs]


# ---------------------------------------------------------------------------
# A request that has ended
# ---------------------------------------------------------------------------


async def test_a_driver_with_no_wizard_is_left_alone(tmp_path):
    """Kevin's wizard is gone when manager 77 presses Platform. The choice is refused, 77 told
    why rather than that Kevin is being re-collected, and nothing changes: Kevin still awaits a
    correction parameter and nothing is posted in his channel."""
    league = await _awaiting(tmp_path)
    await league.write("DELETE FROM signup_wizard_records WHERE discord_user_id = ?",
                       str(SIGNING_UP))

    press = await _choose(league, "platform")

    assert "re-collect" not in (updated_reply(press) or "").lower()
    assert await _driver_state(league) == "AWAITING_CORRECTION_PARAMETER"
    assert _texts(league) == []


@pytest.mark.parametrize(
    "state",
    ["PENDING_ADMIN_APPROVAL", "PENDING_DRIVER_CORRECTION", "UNASSIGNED", "NOT_SIGNED_UP"],
    ids=["window-lapsed", "already-chosen", "approved", "rejected"],
)
async def test_a_request_that_has_ended_is_refused_and_changes_nothing(tmp_path, state):
    """Manager 77 presses Platform after the correction request has ended: its five minutes
    lapsed and Kevin is back awaiting review, another parameter was already chosen, or the signup
    was approved or rejected. The choice is refused with "This correction request has ended.
    Nothing was changed." and changes nothing: Kevin stays at *state*, his wizard's step is
    untouched, no 24-hour deadline is armed and nothing is posted in his channel (D2)."""
    league = await _awaiting(tmp_path, state=state)

    press = await _choose(league, "platform")

    assert _ENDED in _answered(press)
    assert await _driver_state(league) == state
    assert (await _wizard(league))["wizard_state"] == "UNENGAGED"
    assert _armed(league, INACTIVITY_TIMER) == []
    assert _texts(league) == []


# ---------------------------------------------------------------------------
# The correction itself
# ---------------------------------------------------------------------------


async def test_the_driver_is_asked_to_correct_rather_than_to_sign_up_again(tmp_path):
    """Manager 77 presses Platform; once the queue runs Kevin is Pending Driver Correction, not
    back at the start of signing up."""
    league = await _awaiting(tmp_path)

    await _choose(league, "platform")

    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"


async def test_the_wizard_is_marked_as_a_correction(tmp_path):
    """The last answer's turn reads this to commit instead of continuing. Without it a driver
    asked to fix one answer is walked through every later question again. Once the queue runs
    Kevin's wizard is marked as a correction."""
    league = await _awaiting(tmp_path)

    await _choose(league, "platform")

    assert (await _draft(league))["_is_correction"] is True


async def test_a_fresh_inactivity_deadline_is_armed(tmp_path):
    """Kevin now has 24 hours to answer, the same as any other step: once the queue runs his
    24-hour inactivity timer is armed, a day from now."""
    league = await _awaiting(tmp_path)

    await _choose(league, "platform")

    [armed] = _armed(league, INACTIVITY_TIMER)
    assert armed[1] == str(SIGNING_UP)
    assert armed[2] == league.clock.now + timedelta(hours=24)


# ---------------------------------------------------------------------------
# The parameters needing more than a step change
# ---------------------------------------------------------------------------


async def test_correcting_lap_times_starts_again_from_the_first_track(tmp_path):
    """Kevin's wizard stands at the third lap-time track. Left there, he would be asked about the
    track after the last one he answered, or about none at all. Once Lap Times is chosen and the
    queue runs, his wizard is back at the first track."""
    league = await _awaiting(tmp_path)

    await _choose(league, "lap_times")

    assert (await _wizard(league))["current_lap_track_index"] == 0


async def test_correcting_preferred_teams_clears_the_previous_picks(tmp_path):
    """Kevin had picked Alpha and Beta, two picks into the loop. The loop appends, so without the
    reset his new choices would join the ones the league rejected: once Preferred Teams is chosen
    and the queue runs, his picks are empty and the loop's counter is gone."""
    league = await _awaiting(tmp_path, preferred_teams=["Alpha", "Beta"], _pref_teams_step=2)

    await _choose(league, "preferred_teams")

    draft = await _draft(league)
    assert draft["preferred_teams"] == []
    assert "_pref_teams_step" not in draft


async def test_correcting_another_parameter_leaves_the_lap_index_alone(tmp_path):
    """The reset is specific to lap times; Kevin correcting his notes has not unanswered his lap
    times, and his wizard stays at the third track."""
    league = await _awaiting(tmp_path)

    await _choose(league, "notes")

    assert (await _wizard(league))["current_lap_track_index"] == 2


# ---------------------------------------------------------------------------
# The prompt, and the write permission
# ---------------------------------------------------------------------------


async def test_the_driver_is_prompted_in_their_channel_and_named(tmp_path):
    """Manager 77 presses Platform ID; once the queue runs one prompt in Kevin's channel mentions
    him and asks for his platform id."""
    league = await _awaiting(tmp_path)

    await _choose(league, "platform_id")

    [prompt] = _texts(league)
    assert f"<@{SIGNING_UP}>" in prompt
    assert "platform id" in prompt.lower()


@pytest.mark.parametrize(("parameter", "heading"), [
    pytest.param("platform_id", "**Platform ID**", id="Platform ID"),
    pytest.param("preferred_teammate", "**Preferred Teammate**", id="Preferred Teammate"),
    pytest.param("lap_times", "**Time Trial (1/2: Albert Park Circuit)**", id="Lap Times"),
])
async def test_a_question_asked_again_carries_no_step_number(tmp_path, parameter, heading):
    """Only one question is being asked, so a step number would say nothing. Manager 77 presses
    Platform ID, Preferred Teammate or Lap Times; once the queue runs the prompt in Kevin's
    channel is headed with the question's name alone, for lap times the first of his two tracks,
    and holds no "Step"."""
    league = await _awaiting(tmp_path)

    await _choose(league, parameter)

    [prompt] = _texts(league)
    assert heading in prompt.splitlines()
    assert "Step" not in prompt


async def test_the_reason_the_manager_gave_reaches_the_driver(tmp_path):
    """It is the whole point of asking rather than rejecting: the reason 77 gave, "Your platform
    ID does not match your account", is in Kevin's prompt."""
    league = await _awaiting(
        tmp_path, _correction_reason="Your platform ID does not match your account"
    )

    await _choose(league, "platform_id")

    assert "does not match your account" in "\n".join(_texts(league))


async def test_the_reason_is_consumed_so_a_later_correction_cannot_reuse_it(tmp_path):
    """Popped, not read: once the queue has run the choice, Kevin's wizard holds no reason, so a
    second correction cannot tell him to fix what he already fixed."""
    league = await _awaiting(tmp_path, _correction_reason="Wrong platform")

    await _choose(league, "platform_id")

    assert "_correction_reason" not in await _draft(league)


async def test_no_reason_gives_no_reason_line(tmp_path):
    """With no reason given, Kevin's prompt carries no "Reason:" line."""
    league = await _awaiting(tmp_path)

    await _choose(league, "platform_id")

    assert "**Reason:**" not in "\n".join(_texts(league))


async def test_returning_to_a_button_step_revokes_typing(tmp_path):
    """Platform is answered by a button, so once the queue runs Kevin's typing in his channel is
    revoked, and never granted."""
    league = await _awaiting(tmp_path)

    await _choose(league, "platform")

    assert _typing(league) == [False]


async def test_returning_to_a_typed_step_restores_typing(tmp_path):
    """The case that matters. Notes are typed, so once the queue runs Kevin's typing in his
    channel is granted, and never revoked: with it revoked he could not answer at all, and the
    correction would stall until his 24 hours ended his signup."""
    league = await _awaiting(tmp_path)

    await _choose(league, "notes")

    assert _typing(league) == [True]


async def test_a_corrected_teammate_is_picked_and_the_pick_submits_the_correction(tmp_path):
    """Manager 77 presses Preferred Teammate and the queue runs: Kevin, a real driver, is asked to
    pick from the server's members, the prompt carrying the member picker above No Preference and
    Cancel Signup, and his typing in his channel is revoked. He picks Liam, who holds the
    league's base role, on that prompt, and the queue runs. His signup now holds "Liam (liam)"
    as his preferred teammate and he is Pending Admin Approval again; the log channel has the
    "Correction submitted" line for Preferred Teammate and no line of the pick's own."""
    from tests.support.change_queue import button_rows

    league = await _awaiting(tmp_path)
    await base_role_held(league, LIAM)

    await _choose(league, "preferred_teammate")

    [prompt] = _texts(league)
    assert prompt.endswith(
        "Pick your preferred teammate from the server's members, or press **No Preference**."
    ), prompt
    view = league.channel(KEVIN_CHANNEL).send.call_args.kwargs["view"]
    assert [[item.custom_id for item in row.children] for row in button_rows(view)] == [
        ["tmmate_pick"], ["tmmate_nopref", "tmmate_cancel"]
    ]
    assert _typing(league) == [False]

    await kevin_picks(league, LIAM, view=view)
    await run_queue(league.bot)

    [record] = await league.rows(
        "SELECT preferred_teammate FROM signup_records WHERE discord_user_id = ?", str(SIGNING_UP)
    )
    assert record["preferred_teammate"] == "Liam (liam)"
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert "Correction submitted: Preferred Teammate" in league.log()
    assert "Preferred teammate:" not in league.log()


async def test_a_corrected_availability_is_picked_and_the_pick_submits_the_correction(tmp_path):
    """The league offers Monday 19:00, Wednesday 20:00 and Friday 21:00. Manager 77 presses
    Availability and the queue runs: Kevin is asked with the same menu as when he signed up, above
    Cancel Signup, under the question's name alone, with no step number, and his typing in his
    channel is revoked. He picks Friday and Monday on that prompt, and the queue runs. His signup
    now holds Monday and Friday and he is Pending Admin Approval again; the log channel has the
    "Correction submitted" line for Availability and no line of the pick's own."""
    from tests.support.change_queue import button_rows

    league = await _awaiting(tmp_path)
    slots = [{"id": slot.id, "slot_id": slot.slot_id, "day_of_week": slot.day_of_week,
              "time_hhmm": slot.time_hhmm} for slot in _slots()]
    await league.write(
        "UPDATE signup_wizard_records SET config_snapshot_json = ? WHERE discord_user_id = ?",
        json.dumps({**SNAPSHOT, "slots": slots}), str(SIGNING_UP),
    )

    await _choose(league, "availability")

    [prompt] = _texts(league)
    assert prompt.endswith(
        "**Availability**\nPick every time slot you can attend from the menu below."
    ), prompt
    view = league.channel(KEVIN_CHANNEL).send.call_args.kwargs["view"]
    assert [[item.custom_id for item in row.children] for row in button_rows(view)] == [
        ["avail_pick"], ["avail_cancel"]
    ]
    assert _typing(league) == [False]

    await kevin_picks_slots(league, "Fri_21_00", "Mon_19_00", view=view)
    await run_queue(league.bot)

    [record] = await league.rows(
        "SELECT availability_slot_ids FROM signup_records WHERE discord_user_id = ?",
        str(SIGNING_UP),
    )
    assert json.loads(record["availability_slot_ids"]) == ["Mon_19_00", "Fri_21_00"]
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert "Correction submitted: Availability" in league.log()
    assert "Availability:" not in league.log()


async def test_a_fake_driver_s_corrected_teammate_is_still_typed(tmp_path):
    """Kevin here is a fake driver, no member of the server behind him. Manager 77 presses
    Preferred Teammate and the queue runs: the prompt asks for a username, and carries No
    Preference and Cancel Signup alone, with no member picker."""
    from tests.support.change_queue import button_rows

    league = await _awaiting(tmp_path)
    await league.write(
        "UPDATE driver_profiles SET is_test_driver = 1, test_display_name = 'Kevin' "
        "WHERE discord_user_id = ?", str(SIGNING_UP),
    )
    league.absent.add(SIGNING_UP)

    await _choose(league, "preferred_teammate")

    [prompt] = _texts(league)
    assert prompt.endswith(
        "Enter your preferred teammate's username, or press **No Preference**."
    ), prompt
    view = league.channel(KEVIN_CHANNEL).send.call_args.kwargs["view"]
    assert [[item.custom_id for item in row.children] for row in button_rows(view)] == [
        ["tmmate_nopref", "tmmate_cancel"]
    ]


async def test_a_missing_channel_still_records_the_correction(tmp_path):
    """Manager 77 presses Platform and Kevin's signup channel is deleted before the queue reaches
    the choice. The driver's state is the league's record, the prompt only how he learns of it:
    once the queue runs Kevin is Pending Driver Correction, though no prompt reached him."""
    league = await _awaiting(tmp_path)

    await _press_choice(league, "platform")
    league.remove_channel(KEVIN_CHANNEL)
    await run_queue(league.bot)

    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"


# ---------------------------------------------------------------------------
# A corrected driver type, and the preferred teams (#884)
# ---------------------------------------------------------------------------


async def _signed_up_as(league: SeasonLeague, driver_type: str, *teams: str) -> None:
    """Kevin's signup on record is a *driver_type*'s, holding *teams* as his preferred teams."""
    await league.write(
        "UPDATE signup_records SET driver_type = ?, preferred_teams = ? WHERE discord_user_id = ?",
        driver_type, json.dumps(list(teams)), str(SIGNING_UP),
    )


def _last_labels(league: SeasonLeague) -> list[str]:
    """The labels of the buttons on the last message posted in Kevin's channel, in order."""
    view = league.channel(KEVIN_CHANNEL).send.call_args.kwargs["view"]
    return [item.label for item in view.children]


async def _kevin_presses(league: SeasonLeague, label: str) -> None:
    """Kevin presses *label* on the last message posted in his channel; the queue then runs."""
    from tests.support.change_queue import button_rows

    assert label in _last_labels(league)
    view = league.channel(KEVIN_CHANNEL).send.call_args.kwargs["view"]
    [button] = [item for item in view.children if item.label == label]
    press = member_interaction(league.bot, user=league._member(SIGNING_UP),
                               created_at=league.clock.now)
    press.guild = league.guild
    press.channel_id = KEVIN_CHANNEL
    press.channel = league.channel(KEVIN_CHANNEL)
    press.message = MagicMock(components=button_rows(view))
    press.data = {"custom_id": button.custom_id, "component_type": 2}
    await button.callback(press)
    await run_queue(league.bot)


def _submitted(league: SeasonLeague) -> list[str]:
    """What each "Correction submitted" line in the log channel says of the correction."""
    return [line.partition("| Signup | ")[2] for line in league.log().splitlines()
            if "Correction submitted" in line]


async def test_a_reserve_corrected_to_full_time_is_asked_their_preferred_teams(tmp_path):
    """Kevin's signup is a reserve's, so he was never asked for preferred teams. Manager 77
    presses Driver Type, and an hour later Kevin presses Full-Time Driver. Once the queue runs he
    is asked for his first preferred team, with the teams' buttons and no step number, and has 24
    hours from then to answer. He is still Pending Driver Correction, and the log channel records
    his new driver type and no correction submitted yet. His signup still says Reserve Driver
    with no preferred teams: a new driver type whose teams are never answered is not kept."""
    league = await _awaiting(tmp_path)
    await _signed_up_as(league, "Reserve Driver")
    await _choose(league, "driver_type")
    league.clock.advance(hours=1)

    await _kevin_presses(league, "Full-Time Driver")

    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"
    [_, question] = _texts(league)
    assert question.startswith("**1st Preferred Team**\n")
    assert "Step" not in question
    assert _last_labels(league) == ["Alpha", "Beta", "No Preference", "Cancel Signup"]
    assert _armed(league, INACTIVITY_TIMER)[-1][2] == league.clock.now + timedelta(hours=24)
    assert "| Signup | Driver type: Full-Time Driver" in league.log()
    assert _submitted(league) == []
    record = await _record(league)
    assert record["driver_type"] == "Reserve Driver"
    assert json.loads(record["preferred_teams"]) == []


@pytest.mark.parametrize(("presses", "teams", "shown"), [
    pytest.param(["Alpha", "Beta"], ["Alpha", "Beta"], "Alpha, Beta", id="both teams"),
    pytest.param(["No Preference"], [], "No Preference", id="no preference"),
])
async def test_the_teams_picked_after_the_new_driver_type_submit_the_correction(
    tmp_path, presses, teams, shown
):
    """Kevin, a reserve corrected to full-time, is asked for his preferred teams. He presses Alpha
    then Beta, which are all the teams there are, or No Preference. Once the queue runs his one
    signup is a full-time driver's holding those teams in that order, or none, he is Pending
    Admin Approval, and the log channel has one "Correction submitted" line, naming both
    answers. The last message in his channel is the fresh review panel, which the league manager
    reads: it shows Full-Time Driver, and those teams in that order or "No Preference"."""
    league = await _awaiting(tmp_path)
    await _signed_up_as(league, "Reserve Driver")
    await _choose(league, "driver_type")
    await _kevin_presses(league, "Full-Time Driver")

    for label in presses:
        await _kevin_presses(league, label)

    record = await _record(league)
    assert record["driver_type"] == "Full-Time Driver"
    assert json.loads(record["preferred_teams"]) == teams
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert _submitted(league) == ["Correction submitted: Driver Type, Preferred Teams"]
    panel = _texts(league)[-1].splitlines()
    assert "**Driver type:** Full-Time Driver" in panel
    assert f"**Preferred teams:** {shown}" in panel


async def test_a_full_time_driver_corrected_to_reserve_loses_their_preferred_teams(tmp_path):
    """Kevin's signup is a full-time driver's, preferring Alpha and Beta. Manager 77 presses
    Driver Type and Kevin presses Reserve Driver. Once the queue runs he is asked nothing more:
    his signup is a reserve's with no preferred teams, as any reserve's is, he is Pending Admin
    Approval, and the log channel says the driver type was corrected. The last message in his
    channel is the fresh review panel, showing Reserve Driver and "Not collected" for his
    teams."""
    league = await _awaiting(tmp_path)
    await _signed_up_as(league, "Full-Time Driver", "Alpha", "Beta")
    await _choose(league, "driver_type")

    await _kevin_presses(league, "Reserve Driver")

    assert "1st Preferred Team" not in "\n".join(_texts(league))
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    assert _submitted(league) == ["Correction submitted: Driver Type"]
    record = await _record(league)
    assert record["driver_type"] == "Reserve Driver"
    assert json.loads(record["preferred_teams"]) == []
    panel = _texts(league)[-1].splitlines()
    assert "**Driver type:** Reserve Driver" in panel
    assert "**Preferred teams:** Not collected" in panel


@pytest.mark.parametrize(("driver_type", "teams"), [
    pytest.param("Full-Time Driver", ["Alpha"], id="full-time"),
    pytest.param("Reserve Driver", [], id="reserve"),
])
async def test_a_driver_type_answered_as_it_stood_ends_the_correction(
    tmp_path, driver_type, teams
):
    """Kevin's signup is a full-time driver's preferring Alpha, or a reserve's with no preferred
    teams. Manager 77 presses Driver Type and Kevin gives the same driver type again. Nothing has
    changed, so once the queue runs he is not asked for preferred teams, he is Pending Admin
    Approval, and his signup's driver type and teams are as they were."""
    league = await _awaiting(tmp_path)
    await _signed_up_as(league, driver_type, *teams)
    await _choose(league, "driver_type")

    await _kevin_presses(league, driver_type)

    assert "1st Preferred Team" not in "\n".join(_texts(league))
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"
    record = await _record(league)
    assert record["driver_type"] == driver_type
    assert json.loads(record["preferred_teams"]) == teams


async def test_a_full_time_driver_s_corrected_teams_are_logged_as_the_teams_alone(tmp_path):
    """Kevin's signup is a full-time driver's. Manager 77 presses Preferred Teams and Kevin presses
    Alpha then Beta. Once the queue runs the log channel has one "Correction submitted" line,
    naming Preferred Teams and not a driver type he was never asked again."""
    league = await _awaiting(tmp_path)
    await _signed_up_as(league, "Full-Time Driver")
    await _choose(league, "preferred_teams")

    await _kevin_presses(league, "Alpha")
    await _kevin_presses(league, "Beta")

    assert _submitted(league) == ["Correction submitted: Preferred Teams"]


async def test_a_driver_type_chosen_with_no_signup_on_record_is_still_asked_again(tmp_path):
    """Kevin awaits a correction, but no signup of his is on record. Manager 77 presses Driver
    Type; once the queue runs he is Pending Driver Correction and asked his driver type. The
    choice cannot be discarded, so failing on the missing signup would hold the league's queue
    for good."""
    league = await _awaiting(tmp_path)
    await league.write("DELETE FROM signup_records WHERE discord_user_id = ?", str(SIGNING_UP))

    await _choose(league, "driver_type")

    assert await _driver_state(league) == "PENDING_DRIVER_CORRECTION"
    assert _last_labels(league) == ["Full-Time Driver", "Reserve Driver", "Cancel Signup"]


async def test_a_long_prompt_to_re_submit_left_part_posted_is_removed_before_it_is_posted_again(
    tmp_path,
):
    """The manager asked Kevin to correct his platform ID with a reason too long for one message.
    Discord takes the prompt's first message, refuses the second and will not delete the first:
    his lane stops at `post_recollect`. Once Discord answers again, Retry deletes the message left
    standing before it posts the prompt, so the prompt stands once."""
    from leaguebot.framework.models.change import ChangeOrigin
    from leaguebot.signup.services.review_changes import RECOLLECT
    from tests.support.change_queue import http_error, retry_job, stopped_job

    league = await _awaiting(tmp_path, state="PENDING_DRIVER_CORRECTION")
    held = league.channel(KEVIN_CHANNEL)
    reason = "\n".join(f"Item {n:03} " + "x" * 60 for n in range(40))
    held.fail_when = lambda content, _kwargs: "Item 039" in content
    held.message_delete_fails = http_error(text="Discord is down")

    await league.bot.change_queue.ask(
        RECOLLECT,
        {"user_id": str(SIGNING_UP), "channel_id": KEVIN_CHANNEL,
         "parameter": "platform_id", "reason": reason},
        what="asking Kevin for his platform ID again", origin=ChangeOrigin.BOT,
    )
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, f"channel:{KEVIN_CHANNEL}")
    assert job is not None and job["name"] == "post_recollect"
    assert [m for m in held.messages.values() if "Item 000" in m.content]

    held.fail_when = None
    held.message_delete_fails = None
    await retry_job(league.bot, lane=f"channel:{KEVIN_CHANNEL}")

    assert await stopped_job(league.db_path, f"channel:{KEVIN_CHANNEL}") is None
    assert len([m for m in held.messages.values() if "Item 000" in m.content]) == 1
    assert len([m for m in held.messages.values() if "Item 039" in m.content]) == 1


async def test_a_long_prompt_to_re_submit_posted_but_not_recorded_stands_once_after_a_retry(
    tmp_path,
):
    """The manager asked Kevin to correct his platform ID with a reason too long for one message.
    The prompt is posted whole, saving that it was posted fails once, as a fault of the database
    would, and his lane stops at `post_recollect`. Retried, the messages of the first try are
    deleted before the prompt is posted again, so it stands once."""
    import dataclasses

    from leaguebot.framework.models.change import ChangeOrigin
    from leaguebot.signup.services.review_changes import RECOLLECT
    from tests.support.change_queue import retry_job, stopped_job

    league = await _awaiting(tmp_path, state="PENDING_DRIVER_CORRECTION")
    held = league.channel(KEVIN_CHANNEL)
    reason = "\n".join(f"Item {n:03} " + "x" * 60 for n in range(40))
    queue = league.bot.change_queue
    change_type = queue._type(RECOLLECT)
    failed: list[bool] = []

    async def _record_fails_once(db: Any, ctx: Any, result: Any) -> None:
        if not failed:
            failed.append(True)
            raise RuntimeError("disk I/O error")

    queue.register(dataclasses.replace(change_type, steps={
        **change_type.steps,
        "post_recollect": dataclasses.replace(
            change_type.steps["post_recollect"], record=_record_fails_once,
        ),
    }))

    await queue.ask(
        RECOLLECT,
        {"user_id": str(SIGNING_UP), "channel_id": KEVIN_CHANNEL,
         "parameter": "platform_id", "reason": reason},
        what="asking Kevin for his platform ID again", origin=ChangeOrigin.BOT,
    )
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, f"channel:{KEVIN_CHANNEL}")
    assert job is not None and job["name"] == "post_recollect"
    assert len([m for m in held.messages.values() if "Item" in m.content]) > 1

    await retry_job(league.bot, lane=f"channel:{KEVIN_CHANNEL}")

    assert await stopped_job(league.db_path, f"channel:{KEVIN_CHANNEL}") is None
    assert len([m for m in held.messages.values() if "Item 000" in m.content]) == 1
    assert len([m for m in held.messages.values() if "Item 039" in m.content]) == 1
