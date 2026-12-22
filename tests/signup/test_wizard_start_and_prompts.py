"""The questions a signup asks.

Issue #208. `_prompt_for_state` (the text of every question) and `_build_step_view` (the buttons
under each) were almost entirely untested; the jobs that post the next question use both.

**Every question says what step it is and how to answer.** The prompt text is what a driver
reads, so each state is tested for its step number and its instruction; a lap-time question
names the track by name rather than id, counts through the tracks, and asks for a screenshot
where the league wants one.

**The steps are numbered as the driver is asked them.** A question a driver is not asked takes no
number, so the steps they are shown run without a gap (#860).

Pressing Sign Up is `signup.start` on the change queue (#439 slice 6b), pinned in
`tests/signup/test_wizard_changes.py`: the channel and who sees it, the configuration frozen
with no reserve team, the first question and the typing lock, the welcome, the started line,
and an abandoned signup's channel and timers. A correction's commit is pinned in
`tests/signup/test_wizard_commit.py`, and a closing notice, the lock and the channel's deletion
a day on in `tests/signup/test_closing_steps.py`: each is a job on the change queue.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.signup.models.signup_module import (
    AvailabilitySlot,
    ConfigSnapshot,
    SignupWizardRecord,
    WizardState,
)
from leaguebot.signup.services.wizard_service import WizardService
from tests.support.switches import answer_switch

SERVER_ID = 14208
DRIVER = "4242"
OLD_CHANNEL = 7199
#: Why the picker's cases fail until it is built.
_STILL_TYPED = "#864: a real driver is still asked to type their teammate"



# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _slot(seq, label, slot_id):
    return AvailabilitySlot(
        id=seq, slot_id=slot_id, slot_sequence_id=seq,
        day_of_week=1, time_hhmm="19:00", display_label=label,
    )


def _snapshot(*, nationality=False, tracks=(), time_type="TIME_TRIAL", image=False, slots=()):
    return ConfigSnapshot(
        nationality_required=nationality,
        time_type=time_type,
        time_image_required=image,
        selected_track_ids=list(tracks),
        slots=list(slots),
    )


def _wizard(state=WizardState.COLLECTING_PLATFORM, *, channel=OLD_CHANNEL, draft=None, index=0, snapshot=None):
    return SignupWizardRecord(
        id=1,
        discord_user_id=DRIVER,
        wizard_state=state,
        signup_channel_id=channel,
        config_snapshot=snapshot or _snapshot(),
        draft_answers=dict(draft or {}),
        current_lap_track_index=index,
        last_activity_at=datetime.now(timezone.utc).isoformat(),
    )


def _service(
    *,
    existing=None,
    signup_cfg=True,
    snapshot=None,
    teams=None,
    record=None,
    module_enabled=True,
    signups_open=True,
):
    signup = MagicMock()
    signup.get_wizard = AsyncMock(return_value=existing)
    signup.get_config = AsyncMock(
        return_value=SimpleNamespace(
            signup_channel_id=600,
            signups_open=signups_open,
            signup_button_message_id=8800 if signups_open else None,
        )
        if signup_cfg
        else None
    )
    signup.get_window_state = AsyncMock(return_value=signup_cfg and signups_open)
    signup.capture_config_snapshot = AsyncMock(return_value=snapshot or _snapshot())
    signup.save_wizard = AsyncMock()
    signup.delete_wizard = AsyncMock()
    signup.get_record = AsyncMock(return_value=record)
    signup.save_record = AsyncMock()

    drivers = MagicMock()

    bot = MagicMock()
    bot.driver_service = drivers
    answer_switch(bot.module_service, "signup", module_enabled)
    bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(
            manager_role_id=900, league_admin_role_id=901, test_mode_active=False
        )
    )
    bot.team_service.get_default_teams = AsyncMock(
        return_value=teams
        if teams is not None
        else [
            SimpleNamespace(name="Red", full_name="Red Racing", is_reserve=False),
            SimpleNamespace(name="Reserves", full_name="Reserves", is_reserve=True),
        ]
    )
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    # Built as the builder builds it, handed the signup module service it reads wizards through
    # and passes to the views it makes (#286), the bot then carrying none of its own.
    bot.signup_module_service = None
    return WizardService(
        ":memory:", signup, change_queue=MagicMock(), config=bot.config_service,
        drivers=bot.driver_service, bot=bot,
    )


# ---------------------------------------------------------------------------
# The questions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "state,step,instruction",
    [
        (WizardState.COLLECTING_NATIONALITY, "Step 1 — Nationality", "type `other`"),
        (WizardState.COLLECTING_PLATFORM, "Step 2 — Platform", "buttons below"),
        (WizardState.COLLECTING_PLATFORM_ID, "Step 3 — Platform ID", "gamertag"),
        (WizardState.COLLECTING_AVAILABILITY, "Step 4 — Availability", "slots you can attend"),
        (WizardState.COLLECTING_DRIVER_TYPE, "Step 5 — Driver Type", "buttons below"),
        (WizardState.COLLECTING_PREFERRED_TEAMS, "Step 6 — 1st Preferred Team", "No Preference"),
        pytest.param(
            WizardState.COLLECTING_PREFERRED_TEAMMATE, "Step 7 — Preferred Teammate",
            "Pick your preferred teammate from the server's members, or press **No Preference**.",
            marks=pytest.mark.xfail(strict=True, reason=_STILL_TYPED),
        ),
        (WizardState.COLLECTING_LAP_TIME, "Step 8 — Time Trial", "`M:ss.mmm`"),
        (WizardState.COLLECTING_NOTES, "Step 9 — Additional Notes", "max 50 chars"),
    ],
)
def test_each_question_names_its_step_and_how_to_answer(state, step, instruction):
    """The league requires a nationality and set one track, and the driver is full-time, so every
    question is asked: they are numbered 1 to 9, and each says how to answer it."""
    snapshot = _snapshot(nationality=True, tracks=["27"])
    wizard = _wizard(state, draft={"driver_type": "Full-Time Driver"}, snapshot=snapshot)

    prompt = _service()._prompt_for_state(state, snapshot, wizard)

    assert step in prompt
    assert instruction in prompt


@pytest.mark.parametrize(
    "nationality,driver_type,tracks",
    [
        pytest.param(True, "Full-Time Driver", (), id="no tracks"),
        pytest.param(True, "Reserve Driver", ("27",), id="reserve"),
        pytest.param(True, "Reserve Driver", (), id="reserve, no tracks"),
        pytest.param(False, "Full-Time Driver", ("27",), id="no nationality"),
        pytest.param(False, "Full-Time Driver", (), id="no nationality, no tracks"),
        pytest.param(False, "Reserve Driver", ("27",), id="no nationality, reserve"),
        pytest.param(False, "Reserve Driver", (), id="no nationality, reserve, no tracks"),
    ],
)
def test_the_steps_a_driver_is_shown_run_without_a_gap(nationality, driver_type, tracks):
    """A driver is not asked their nationality where the league does not require it, their
    preferred teams as a reserve, or a lap time where the window has no tracks. The questions
    they are asked are headed Step 1, 2, 3 and on, with no number missing. Which questions those
    are is written out here, not read from the wizard."""
    before_driver_type = [
        *([WizardState.COLLECTING_NATIONALITY] if nationality else []),
        WizardState.COLLECTING_PLATFORM,
        WizardState.COLLECTING_PLATFORM_ID,
        WizardState.COLLECTING_AVAILABILITY,
        WizardState.COLLECTING_DRIVER_TYPE,
    ]
    after_driver_type = [
        *([WizardState.COLLECTING_PREFERRED_TEAMS] if driver_type == "Full-Time Driver" else []),
        WizardState.COLLECTING_PREFERRED_TEAMMATE,
        *([WizardState.COLLECTING_LAP_TIME] if tracks else []),
        WizardState.COLLECTING_NOTES,
    ]
    snapshot = _snapshot(nationality=nationality, tracks=tracks)
    asked = [(state, {}) for state in before_driver_type] + [
        (state, {"driver_type": driver_type}) for state in after_driver_type
    ]

    prompts = [
        _service()._prompt_for_state(
            state, snapshot, _wizard(state, draft=draft, snapshot=snapshot)
        )
        for state, draft in asked
    ]

    numbers = [int(n) for prompt in prompts for n in re.findall(r"\*\*Step (\d+) — ", prompt)]
    assert numbers == list(range(1, len(asked) + 1))


def test_the_availability_question_lists_the_slots_by_their_numbers():
    """The driver types the ordinals; the durable slot id never reaches them (#126)."""
    snapshot = _snapshot(slots=[_slot(1, "Monday 19:00 UTC", "Mon_19_00"), _slot(2, "Friday 21:00 UTC", "Fri_21_00")])

    prompt = _service()._prompt_for_state(WizardState.COLLECTING_AVAILABILITY, snapshot)

    assert "`1` — Monday 19:00 UTC" in prompt
    assert "`2` — Friday 21:00 UTC" in prompt
    assert "Mon_19_00" not in prompt


def test_a_lap_time_question_names_the_track_and_counts_through_them():
    snapshot = _snapshot(tracks=["27", "11"])
    wizard = _wizard(WizardState.COLLECTING_LAP_TIME, index=0, snapshot=snapshot)

    prompt = _service()._prompt_for_state(
        WizardState.COLLECTING_LAP_TIME, snapshot, wizard, {"27": "Silverstone"}
    )

    assert "Time Trial (1/2: Silverstone)" in prompt
    assert "`M:ss.mmm`" in prompt


def test_an_unnamed_track_falls_back_to_its_id():
    snapshot = _snapshot(tracks=["27", "11"])
    wizard = _wizard(WizardState.COLLECTING_LAP_TIME, index=1, snapshot=snapshot)

    prompt = _service()._prompt_for_state(
        WizardState.COLLECTING_LAP_TIME, snapshot, wizard, {"27": "Silverstone"}
    )

    assert "(2/2: 11)" in prompt


def test_a_short_qualifying_league_is_asked_for_that():
    snapshot = _snapshot(tracks=["27"], time_type="SHORT_QUALIFICATION")

    prompt = _service()._prompt_for_state(
        WizardState.COLLECTING_LAP_TIME, snapshot, _wizard(snapshot=snapshot), {}
    )

    assert "Short Qualification" in prompt


def test_a_screenshot_is_asked_for_where_the_league_requires_one():
    with_image = _snapshot(tracks=["27"], image=True)
    without = _snapshot(tracks=["27"], image=False)
    svc = _service()

    assert "attach screenshot" in svc._prompt_for_state(
        WizardState.COLLECTING_LAP_TIME, with_image, _wizard(snapshot=with_image), {}
    )
    assert "attach screenshot" not in svc._prompt_for_state(
        WizardState.COLLECTING_LAP_TIME, without, _wizard(snapshot=without), {}
    )


def test_a_state_with_no_question_says_so_rather_than_raising():
    assert _service()._prompt_for_state(WizardState.UNENGAGED, _snapshot()) == "Ready for next step."


# ---------------------------------------------------------------------------
# The buttons under each question
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "state,view_name",
    [
        (WizardState.COLLECTING_PLATFORM, "PlatformButtonView"),
        (WizardState.COLLECTING_DRIVER_TYPE, "DriverTypeButtonView"),
        (WizardState.COLLECTING_PREFERRED_TEAMS, "PreferredTeamsButtonView"),
        pytest.param(WizardState.COLLECTING_PREFERRED_TEAMMATE, "PickTeammateView",
                     marks=pytest.mark.xfail(strict=True, reason=_STILL_TYPED)),
        (WizardState.COLLECTING_NOTES, "NoNotesButtonView"),
        (WizardState.COLLECTING_PLATFORM_ID, "WithdrawButtonView"),
    ],
)
async def test_each_question_gets_its_own_buttons(state, view_name):
    """A typed step still offers a way out, which is what the withdraw view is."""
    view = _service()._build_step_view(state, DRIVER, ["Red"])

    assert type(view).__name__ == view_name


@pytest.mark.xfail(strict=True, reason="#864: the question is not told whether the driver is fake")
async def test_a_fake_driver_s_teammate_question_is_typed_and_has_no_picker():
    """A fake driver is no member of the server, so its teammate question asks for a username to
    be typed and carries No Preference and Cancel Signup alone."""
    state = WizardState.COLLECTING_PREFERRED_TEAMMATE
    service = _service()

    prompt = service._prompt_for_state(state, _snapshot(), _wizard(state), fake=True)
    view = service._build_step_view(state, DRIVER, ["Red"], fake=True)

    assert prompt.endswith("Enter your preferred teammate's username, or press **No Preference**.")
    assert type(view).__name__ == "NoPreferenceTeammateView"
