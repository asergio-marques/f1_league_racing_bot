"""The signup wizard's button views, and who is allowed to press them.

Issue #208. `signup_cog.py` was the largest uncovered file in the signup module. Most of it is
`discord.ui.View` subclasses — the buttons a driver presses at the platform, driver-type,
availability, preferred-teams, teammate and notes steps, each with a Cancel Signup beside it. None was
executed by any test.

**Every callback carries the same ownership guard, and that guard is the point of this file.**
A wizard channel is private to its driver, but a league manager can see it, and the views are
registered as *persistent* — they survive a restart and keep working on messages posted before
it. Without the guard, anyone who can see the channel could answer the questions, cancel the
signup, or press a button on somebody else's wizard. The guard is written out separately in
each callback rather than shared, which is exactly the arrangement where one copy is missed,
so **each callback is tested for it individually**.

**`_resolve_view_context` is what makes the views survive a restart.** A view rebuilt by
`bot.add_view` has no stored driver — the process that knew has gone — so it finds the owner by
looking the wizard up by channel. `test_a_view_rebuilt_after_a_restart_finds_its_driver` covers
that path; `test_a_view_whose_channel_has_no_wizard_refuses_everyone` covers what happens when
the lookup finds nothing, which must be a refusal rather than a crash or, worse, an
unauthenticated pass.

**Cancel is tested on every view that offers it.** It is the one button that destroys work, and
a driver reaching it from the platform question must be treated exactly as one reaching it from
the teammate question.

These tests are `async def` throughout, as `CLAUDE.md` requires of anything constructing a
`View`: apt's discord.py calls `asyncio.get_running_loop()` in `View.__init__`, so a sync test
building one passes on CI and raises on the Pi.

The callbacks are reached through the **class** rather than the instance. `@discord.ui.button`
leaves the plain function on the class and swaps in a `Button` object on the instance, so
`view.steam` is the button and `type(view).steam` is the code under test.

**On the change queue (#439, slice 6b, C76, C82).** Each view is handed the driver's account and
the change queue when it is built (A23). A press that passes the guard asks `signup.answer` of the
queue (Cancel Signup asks `signup.end`), acknowledged privately and the acknowledgement updated
with its outcome; the answer is saved, and judged (a step already answered, a signup already
ended), when the queue reaches it. The guard's refusals stay at the press and are tested here on
doubles; what a press does once it passes is tested through a real queue, on the league of
`tests/signup/test_preferred_teams_view.py`: Kimi (105) part-way through signing up, his signup
channel (6405) standing.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.signup.test_preferred_teams_view import _answered, _changes, _driver_state, _team_step
from tests.signup.test_wizard_advance import KIMI_CHANNEL, KIMI_LANE, _state, _typing
from tests.signup.test_wizard_availability import _slots
from tests.support.change_queue import acknowledgement, member_interaction, run_queue
from tests.support.season_league import LEWIS, MAX, SIGNING_UP, SeasonLeague
from tests.support.slot_picker import SLOT_MENU, kimi_picks_slots, pick_slots
from tests.support.teammate_picker import PICKER, base_role_held, kimi_picks, pick

SERVER_ID = 1
DRIVER_ID = "7"
OTHER_USER_ID = 8
CHANNEL_ID = 99

#: The reason a step handler gives for a press on a step already answered (commit point 19).
_ALREADY_ANSWERED = "That step has already been answered."

#: Why the tests of the availability menu fail until it is built.
_NO_SLOT_MENU = "#863: the availability question has no menu yet"


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _signups(wizard_user: str | None = DRIVER_ID) -> Any:
    """A signup service double, handed to a view when it is built (#286), whose
    `get_wizard_by_channel` reports *wizard_user* as owning the channel (no wizard where None):
    the path a view rebuilt after a restart takes."""
    signups = MagicMock()
    signups.get_wizard_by_channel = AsyncMock(
        return_value=SimpleNamespace(discord_user_id=wizard_user) if wizard_user else None
    )
    return signups


def _interaction(user_id: int = int(DRIVER_ID)):
    """An interaction from *user_id*, on a bot carrying no service a view may look up: the
    wizard is found through the signup service the view is handed (`_signups`)."""
    bot = MagicMock()
    bot.output_router.post_log = AsyncMock()

    interaction = MagicMock()
    interaction.client = bot
    interaction.guild_id = SERVER_ID
    interaction.channel_id = CHANNEL_ID
    interaction.guild = MagicMock()
    interaction.user = MagicMock()
    interaction.user.id = user_id
    interaction.user.display_name = "Driver" if str(user_id) == DRIVER_ID else "Other"
    # The response knows whether it has been used, as Discord's does, so a refusal goes where
    # the real one would.
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _refused(interaction) -> bool:
    return any(
        "not for you" in str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        if call.args
    )


def _assert_refusal_recorded(interaction, label: str, *, control: str = "button") -> None:
    """One line in the log channel, naming the button (or *control*), the driver's wizard it sits
    on, the member who pressed it, and why (core specification, "The record of what changed")."""
    lines = [str(call.args[0]) for call in interaction.client.output_router.post_log.await_args_list]
    assert len(lines) == 1, lines
    line = lines[0]
    assert line.startswith(f"⛔ the “{label}” {control}"), line
    assert "signup wizard" in line
    assert f"refused for {interaction.user.display_name} (<@{interaction.user.id}>)" in line
    assert f"This {control} is not for you." in line


# ---------------------------------------------------------------------------
# Platform view
# ---------------------------------------------------------------------------


async def test_another_member_cannot_answer_a_driver_s_platform_question():
    """The channel is private to its driver, but a league manager can see it."""
    from leaguebot.signup.services.signup_views import PlatformButtonView

    queue = MagicMock()
    view = PlatformButtonView(DRIVER_ID, queue)
    interaction = _interaction(OTHER_USER_ID)

    await type(view).steam(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Steam")
    queue.ask.assert_not_called()


async def test_another_member_cannot_cancel_a_driver_s_signup():
    """The one button that destroys work."""
    from leaguebot.signup.services.signup_views import PlatformButtonView

    queue = MagicMock()
    view = PlatformButtonView(DRIVER_ID, queue)
    interaction = _interaction(OTHER_USER_ID)

    await type(view).cancel(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Cancel Signup")
    queue.ask.assert_not_called()


# ---------------------------------------------------------------------------
# Restart recovery
# ---------------------------------------------------------------------------


async def test_a_view_whose_channel_has_no_wizard_refuses_everyone():
    """A button left in a channel whose wizard has been cleared up. The lookup finding
    nothing must refuse rather than pass unauthenticated."""
    from leaguebot.signup.services.signup_views import PlatformButtonView

    view = PlatformButtonView(signup=_signups(None))
    interaction = _interaction()

    await type(view).steam(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Steam")


async def test_a_rebuilt_view_still_refuses_the_wrong_member():
    """The guard has to hold on the recovered identity too, not only the stored one."""
    from leaguebot.signup.services.signup_views import PlatformButtonView

    view = PlatformButtonView(signup=_signups())
    interaction = _interaction(OTHER_USER_ID)

    await type(view).steam(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Steam")


# ---------------------------------------------------------------------------
# Driver type view
# ---------------------------------------------------------------------------


async def test_another_member_cannot_choose_a_driver_s_type():
    from leaguebot.signup.services.signup_views import DriverTypeButtonView

    queue = MagicMock()
    view = DriverTypeButtonView(DRIVER_ID, queue)
    interaction = _interaction(OTHER_USER_ID)

    await type(view).full_time(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Full-Time Driver")
    queue.ask.assert_not_called()


async def test_another_member_cannot_cancel_from_the_driver_type_step():
    from leaguebot.signup.services.signup_views import DriverTypeButtonView

    queue = MagicMock()
    view = DriverTypeButtonView(DRIVER_ID, queue)
    interaction = _interaction(OTHER_USER_ID)

    await type(view).cancel(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Cancel Signup")
    queue.ask.assert_not_called()


# ---------------------------------------------------------------------------
# Availability view
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_NO_SLOT_MENU)
async def test_another_member_cannot_pick_a_driver_s_time_slots():
    """The driver's availability question stands with its menu of time slots. Another member who
    can see the channel picks Monday on it: they are told it is not for them, nothing is asked of
    the queue, and one ⛔ line names the "Pick your time slots" menu, the driver's signup wizard
    and the member who picked."""
    from leaguebot.signup.services.signup_views import PickAvailabilityView

    queue = MagicMock()
    view = PickAvailabilityView(DRIVER_ID, queue, slots=_slots())
    interaction = _interaction(OTHER_USER_ID)

    await pick_slots(view, interaction, "Mon_19_00")

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, SLOT_MENU, control="menu")
    queue.ask.assert_not_called()


@pytest.mark.xfail(strict=True, reason=_NO_SLOT_MENU)
async def test_another_member_cannot_cancel_from_the_availability_step():
    """Another member who can see the driver's channel presses Cancel Signup under the menu of
    time slots: they are told it is not for them, nothing is asked of the queue, and one ⛔ line
    names the button, the driver's signup wizard and the member who pressed it."""
    from leaguebot.signup.services.signup_views import PickAvailabilityView

    queue = MagicMock()
    view = PickAvailabilityView(DRIVER_ID, queue, slots=_slots())
    interaction = _interaction(OTHER_USER_ID)

    await type(view).cancel(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Cancel Signup")
    queue.ask.assert_not_called()


# ---------------------------------------------------------------------------
# Preferred teams view — buttons built at runtime
# ---------------------------------------------------------------------------


async def test_a_button_is_offered_for_each_team_still_available():
    """Unlike the other views, this one's buttons are built from the league's own teams,
    so there is no decorator to read them off — the view has to be inspected."""
    from leaguebot.signup.services.signup_views import PreferredTeamsButtonView

    view = PreferredTeamsButtonView(
        DRIVER_ID, MagicMock(), ["Alpha", "Beta", "Gamma"]
    )

    labels = [c.label for c in view.children if getattr(c, "label", None)]
    for team in ("Alpha", "Beta", "Gamma"):
        assert team in labels


async def test_a_team_already_picked_is_excluded():
    """What stops a driver spending two of their three picks on one team."""
    from leaguebot.signup.services.signup_views import PreferredTeamsButtonView

    view = PreferredTeamsButtonView(
        DRIVER_ID, MagicMock(), ["Alpha", "Beta"], excluded=["Alpha"]
    )

    labels = [c.label for c in view.children if getattr(c, "label", None)]
    assert "Alpha" not in labels
    assert "Beta" in labels


async def test_no_preference_is_always_offered():
    """It is the driver's only way out of the loop before their third pick."""
    from leaguebot.signup.services.signup_views import PreferredTeamsButtonView

    view = PreferredTeamsButtonView(DRIVER_ID, MagicMock(), ["Alpha"])

    labels = [c.label for c in view.children if getattr(c, "label", None)]
    assert any("No Preference" in label for label in labels)


async def test_another_member_cannot_finish_a_driver_s_team_step():
    from leaguebot.signup.services.signup_views import PreferredTeamsButtonView

    queue = MagicMock()
    view = PreferredTeamsButtonView(DRIVER_ID, queue, ["Alpha"])
    interaction = _interaction(OTHER_USER_ID)

    await view._no_preference_callback(interaction)

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "No Preference")
    queue.ask.assert_not_called()


async def test_another_member_cannot_cancel_from_the_team_step():
    from leaguebot.signup.services.signup_views import PreferredTeamsButtonView

    queue = MagicMock()
    view = PreferredTeamsButtonView(DRIVER_ID, queue, ["Alpha"])
    interaction = _interaction(OTHER_USER_ID)

    await view._cancel_callback(interaction)

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Cancel Signup")
    queue.ask.assert_not_called()


# ---------------------------------------------------------------------------
# Teammate view
# ---------------------------------------------------------------------------


async def test_another_member_cannot_answer_the_teammate_question():
    from leaguebot.signup.services.signup_views import NoPreferenceTeammateView

    queue = MagicMock()
    view = NoPreferenceTeammateView(DRIVER_ID, queue)
    interaction = _interaction(OTHER_USER_ID)

    await type(view).no_preference(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "No Preference")
    queue.ask.assert_not_called()


async def test_another_member_cannot_cancel_from_the_teammate_step():
    from leaguebot.signup.services.signup_views import NoPreferenceTeammateView

    queue = MagicMock()
    view = NoPreferenceTeammateView(DRIVER_ID, queue)
    interaction = _interaction(OTHER_USER_ID)

    await type(view).cancel(view, interaction, MagicMock())

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, "Cancel Signup")
    queue.ask.assert_not_called()


async def test_another_member_cannot_pick_a_driver_s_teammate():
    """The driver's teammate question stands with its member picker. Another member who can see
    the channel picks somebody on it: they are told it is not for them, nothing is asked of the
    queue, and one ⛔ line names the "Pick a member" menu, the driver's signup wizard and the
    member who picked."""
    from leaguebot.signup.services.signup_views import PickTeammateView

    queue = MagicMock()
    view = PickTeammateView(DRIVER_ID, queue)
    interaction = _interaction(OTHER_USER_ID)

    await pick(view, interaction, SimpleNamespace(id=9, display_name="Lewis", name="lewis"))

    assert _refused(interaction)
    _assert_refusal_recorded(interaction, PICKER, control="menu")
    queue.ask.assert_not_called()


# ---------------------------------------------------------------------------
# The first-message Cancel Signup, and the notes step
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "view_name, button, label",
    [
        pytest.param("WithdrawButtonView", "withdraw_button", "Cancel Signup"),
        pytest.param("NoNotesButtonView", "no_notes_button", "No Notes"),
        pytest.param("NoNotesButtonView", "cancel_button", "Cancel Signup"),
    ],
)
async def test_another_member_pressing_the_welcome_or_notes_buttons_is_refused_and_recorded(
    view_name, button, label
):
    """The Cancel Signup posted with the welcome message, and the notes step's No Notes and
    Cancel Signup, carry the same guard as every other step, and record its refusal."""
    from leaguebot.signup.services import signup_views

    queue = MagicMock()
    view = getattr(signup_views, view_name)(DRIVER_ID, queue)
    interaction = _interaction(OTHER_USER_ID)

    await getattr(type(view), button)(view, interaction, MagicMock())

    assert _refused(interaction)
    queue.ask.assert_not_called()
    _assert_refusal_recorded(interaction, label)


# ---------------------------------------------------------------------------
# What a press does once it passes the guard, on the change queue
# ---------------------------------------------------------------------------

#: Every view that offers Cancel Signup, and the button on it.
CANCELS = [
    ("WithdrawButtonView", "withdraw_button"),
    ("NoNotesButtonView", "cancel_button"),
    ("PlatformButtonView", "cancel"),
    ("DriverTypeButtonView", "cancel"),
    ("PreferredTeamsButtonView", "_cancel_callback"),
    ("NoPreferenceTeammateView", "cancel"),
    pytest.param("PickTeammateView", "cancel"),
    pytest.param("PickAvailabilityView", "cancel",
                 marks=pytest.mark.xfail(strict=True, reason=_NO_SLOT_MENU)),
]

#: The reason a press of Cancel Signup is refused where the signup has already ended (S5-A6).
_ALREADY_ENDED = "This signup has already ended. Nothing was changed."


async def _kimi_at(tmp_path: Any, state: str, **kwargs: Any) -> SeasonLeague:
    """Kimi's wizard at *state*."""
    return await _team_step(tmp_path, state=state, **kwargs)


async def _press_on(league: SeasonLeague, view_name: str, button: str, *,
                    registered: bool = False, message: Any = None) -> Any:
    """Kimi presses *button* on *view_name*, built for him and handed the change queue (A23),
    or re-registered at start with the queue and the signup service it finds his wizard
    through (#286), on *message* where given, as the question the buttons sit on; gives his
    press. A *button* ``pteam_<n>`` is the team step's *n*-th team."""
    from leaguebot.signup.services import signup_views
    from tests.signup.test_preferred_teams_view import KIMI_CHANNEL, TEAMS

    press = member_interaction(league.bot, user=league._member(SIGNING_UP),
                               created_at=league.clock.now)
    press.guild = league.guild
    press.channel_id = KIMI_CHANNEL
    press.channel = league.channel(KIMI_CHANNEL)
    if message is not None:
        press.message = message
    account = None if registered else str(SIGNING_UP)
    handed = {"signup": league.bot.signup_module_service} if registered else {}
    if view_name == "PreferredTeamsButtonView":
        team = button.startswith("pteam_") and button[len("pteam_"):].isdigit()
        if team:
            # A team button finds the wizard's teams through the signup service it is handed.
            handed = {"signup": league.bot.signup_module_service}
        view = signup_views.PreferredTeamsButtonView(
            account, league.bot.change_queue, list(TEAMS), **handed
        )
        if team:
            press.data = {"custom_id": button, "component_type": 2}
            await view._make_team_callback(int(button[len("pteam_"):]))(press)
            return press
        await getattr(view, button)(press)
        return press
    view = getattr(signup_views, view_name)(account, league.bot.change_queue, **handed)
    await getattr(type(view), button)(view, press, MagicMock())
    return press


async def _draft(league: SeasonLeague) -> dict[str, Any]:
    import json

    from tests.signup.test_wizard_advance import _wizard

    wizard = await _wizard(league)
    assert wizard is not None
    return dict(json.loads(wizard["draft_answers_json"]))


def _one_refusal(league: SeasonLeague, label: str, reason: str, *,
                 control: str = "button") -> None:
    """One ⛔ line in the log channel, naming *label*'s button (or *control*) on Kimi's signup
    wizard, Kimi as the member who used it, and *reason*."""
    lines = [line for line in league.log().splitlines() if line.startswith("⛔")]
    assert len(lines) == 1, league.log()
    assert lines[0].startswith(f"⛔ the “{label}” {control}"), lines[0]
    assert "signup wizard" in lines[0]
    assert f"refused for Kimi (`<@{SIGNING_UP}>`)" in lines[0], lines[0]
    assert reason in lines[0], lines[0]


@pytest.mark.parametrize(
    "button,platform",
    [("steam", "Steam"), ("ea", "EA"), ("xbox", "Xbox"), ("playstation", "PlayStation")],
)
async def test_each_platform_button_reports_its_own_platform(tmp_path, button, platform):
    """Four near-identical callbacks; one passing the wrong string would record a driver on a
    platform they never chose. Kimi, at the platform question, presses each in turn (one
    league each): he is answered at once that it is under way, and once the queue runs his
    platform is the one the button names."""
    league = await _kimi_at(tmp_path, "COLLECTING_PLATFORM")

    press = await _press_on(league, "PlatformButtonView", button)

    assert acknowledgement(press).startswith("⏳")
    await run_queue(league.bot)
    assert (await _draft(league))["platform"] == platform


async def test_a_view_rebuilt_after_a_restart_finds_its_driver(tmp_path):
    """The view is re-registered at start with no stored driver — the process that knew has
    gone — and the change queue and the signup service, so the owner is found by looking the
    wizard up by channel through that service: Kimi presses Steam on it, the answer is asked of the queue as his, and once it
    runs Steam is his platform."""
    league = await _kimi_at(tmp_path, "COLLECTING_PLATFORM")

    await _press_on(league, "PlatformButtonView", "steam", registered=True)
    await run_queue(league.bot)

    assert (await _draft(league))["platform"] == "Steam"


@pytest.mark.parametrize(
    "button,driver_type",
    [("full_time", "Full-Time Driver"), ("reserve", "Reserve Driver")],
)
async def test_each_driver_type_button_reports_its_own_type(tmp_path, button, driver_type):
    """The answer that decides whether the driver is asked about teams at all. Kimi, at the
    driver type question, presses each (one league each); once the queue runs his driver type
    is the one the button names."""
    league = await _kimi_at(tmp_path, "COLLECTING_DRIVER_TYPE")

    await _press_on(league, "DriverTypeButtonView", button)
    await run_queue(league.bot)

    assert (await _draft(league))["driver_type"] == driver_type


@pytest.mark.parametrize("view_name, registered", [
    pytest.param("NoPreferenceTeammateView", False, id="typed form"),
    pytest.param("PickTeammateView", False, id="picker"),
    pytest.param("PickTeammateView", True, id="picker posted before a restart"),
])
async def test_no_preference_answers_the_teammate_question(tmp_path, view_name, registered):
    """Kimi, at the teammate question, presses No Preference: on the form of the question a fake
    driver types at, on the member picker a real driver is given, or on the picker registered at
    start-up, which finds the wizard by its channel (one league each). The press asks
    signup.answer on the lane of his signup channel, and once the queue runs his wizard has moved
    past the teammate question with no teammate recorded."""
    league = await _kimi_at(tmp_path, "COLLECTING_PREFERRED_TEAMMATE")

    await _press_on(league, view_name, "no_preference", registered=registered)

    [asked] = await _changes(league)
    assert (asked["kind"], asked.get("lane")) == ("signup.answer", KIMI_LANE)
    await run_queue(league.bot)
    assert await _state(league) != "COLLECTING_PREFERRED_TEAMMATE"
    assert (await _draft(league)).get("preferred_teammate") is None


#: The question Kimi answers by a button, posted earlier in his signup channel.
ANSWERED_QUESTION = 7101


def _question_posted(league: SeasonLeague, view_name: str, **built: Any) -> Any:
    """The question *view_name*'s buttons sit on, standing in Kimi's signup channel as the bot
    posted it, built for him as `build_step_view` builds it, and handed *built* besides."""
    from leaguebot.signup.services import signup_views
    from tests.support.change_queue import posted_earlier
    from tests.signup.test_preferred_teams_view import KIMI_CHANNEL, TEAMS
    from tests.support.season_league import BOT_USER_ID

    queue = league.bot.change_queue
    view = (signup_views.PreferredTeamsButtonView(str(SIGNING_UP), queue, list(TEAMS))
            if view_name == "PreferredTeamsButtonView"
            else getattr(signup_views, view_name)(str(SIGNING_UP), queue, **built))
    return posted_earlier(league.channel(KIMI_CHANNEL), ANSWERED_QUESTION, author=BOT_USER_ID,
                           content="the question", view=view)


def _button_ids(message: Any) -> list[str]:
    """The `custom_id` of each button *message* carries, row by row."""
    return [child.custom_id for row in message.components for child in row.children]


@pytest.mark.parametrize("state, view_name, button, saved", [
    pytest.param("COLLECTING_PLATFORM", "PlatformButtonView", "steam",
                 lambda draft, state: draft.get("platform") == "Steam", id="Steam"),
    pytest.param("COLLECTING_DRIVER_TYPE", "DriverTypeButtonView", "full_time",
                 lambda draft, state: draft.get("driver_type") == "Full-Time Driver",
                 id="Full-Time"),
    pytest.param("COLLECTING_PREFERRED_TEAMS", "PreferredTeamsButtonView", "pteam_0",
                 lambda draft, state: draft.get("preferred_teams") == ["Ferrari"],
                 id="a team pick"),
    pytest.param("COLLECTING_PREFERRED_TEAMS", "PreferredTeamsButtonView",
                 "_no_preference_callback",
                 lambda draft, state: state != "COLLECTING_PREFERRED_TEAMS",
                 id="team No Preference"),
    pytest.param("COLLECTING_PREFERRED_TEAMMATE", "NoPreferenceTeammateView", "no_preference",
                 lambda draft, state: state != "COLLECTING_PREFERRED_TEAMMATE",
                 id="teammate No Preference"),
    pytest.param("COLLECTING_PREFERRED_TEAMMATE", "PickTeammateView", "no_preference",
                 lambda draft, state: state != "COLLECTING_PREFERRED_TEAMMATE",
                 id="teammate No Preference beside the picker"),
    pytest.param("COLLECTING_NOTES", "NoNotesButtonView", "no_notes_button",
                 lambda draft, state: state != "COLLECTING_NOTES", id="No Notes"),
])
async def test_an_accepted_button_answer_leaves_its_question_only_cancel_signup(
    tmp_path, state, view_name, button, saved,
):
    """Kimi's wizard asks a question answered by a button, posted in his signup channel with
    its buttons: his platform (Steam), his driver type (Full-Time Driver), his teams (Ferrari,
    or No Preference), his teammate (No Preference, on the typed form and beside the member
    picker) or his notes (No Notes). He presses the answer on that question (one league each) and
    the queue runs. His answer is saved, and the question he answered is left carrying one
    control, Cancel Signup (`withdraw_button`), its answer buttons and any picker gone."""
    league = await _kimi_at(tmp_path, state)
    question = _question_posted(league, view_name)

    await _press_on(league, view_name, button, message=question)
    await run_queue(league.bot)

    assert saved(await _draft(league), await _state(league))
    assert _button_ids(question) == ["withdraw_button"]


@pytest.mark.xfail(strict=True, reason=_NO_SLOT_MENU)
@pytest.mark.parametrize("registered", [
    pytest.param(False, id="as posted"),
    pytest.param(True, id="posted before a restart"),
])
async def test_the_time_slots_picked_are_kept_in_chronological_order(tmp_path, registered):
    """Kimi, at the availability question, is offered Monday 19:00, Wednesday 20:00 and Friday
    21:00 and closes the menu with Friday and then Monday ticked: on the menu built for him, or on
    the one registered at start-up, which finds the wizard by its channel. The pick asks one
    signup.answer on the lane of Kimi's signup channel and he is answered privately that it is
    under way. Once the queue runs Monday and Friday are kept, by their lasting ids and Monday
    first, his wizard asks his driver type, one log line names the two slots in that order, and
    the question he answered carries only Cancel Signup."""
    from leaguebot.signup.services.signup_views import PickAvailabilityView

    league = await _kimi_at(tmp_path, "COLLECTING_AVAILABILITY", slots=_slots())
    question = _question_posted(league, "PickAvailabilityView", slots=_slots())
    bot = league.bot
    view = PickAvailabilityView(
        None, bot.change_queue, signup=bot.signup_module_service, config=bot.config_service,
        drivers=bot.driver_service,
    ) if registered else None

    press = await kimi_picks_slots(league, "Fri_21_00", "Mon_19_00", view=view, message=question)

    assert acknowledgement(press).startswith("⏳")
    [asked] = await _changes(league)
    assert (asked["kind"], asked.get("lane")) == ("signup.answer", KIMI_LANE)
    await run_queue(bot)
    assert (await _draft(league))["availability_slot_ids"] == ["Mon_19_00", "Fri_21_00"]
    assert await _state(league) == "COLLECTING_DRIVER_TYPE"
    [asked_next] = league.channel(KIMI_CHANNEL).texts
    assert "Driver Type" in asked_next
    lines = [line for line in league.log().splitlines() if "Availability" in line]
    assert len(lines) == 1, league.log()
    assert lines[0].endswith(
        "| Signup | Availability: Monday 19:00 UTC, Friday 21:00 UTC"
    ), lines[0]
    assert _button_ids(question) == ["withdraw_button"]


@pytest.mark.xfail(strict=True, reason=_NO_SLOT_MENU)
async def test_the_same_slots_picked_again_in_another_order_are_refused_as_a_repeat(tmp_path):
    """Kimi, at the availability question, picks Monday and Friday, and before the queue reaches
    it opens the menu again and picks Friday and Monday. The second pick is the same answer: he is
    told it has already been asked for and has not started yet, one ⛔ line names the "Pick your
    time slots" menu and says so, and only the first pick is queued. Once the queue runs Monday
    and Friday are kept."""
    league = await _kimi_at(tmp_path, "COLLECTING_AVAILABILITY", slots=_slots())

    await kimi_picks_slots(league, "Mon_19_00", "Fri_21_00")
    again = await kimi_picks_slots(league, "Fri_21_00", "Mon_19_00")

    repeated = "has already been asked for and has not started yet"
    assert repeated in _answered(again)
    assert len(await _changes(league)) == 1
    _one_refusal(league, SLOT_MENU, repeated, control="menu")
    await run_queue(league.bot)
    assert (await _draft(league))["availability_slot_ids"] == ["Mon_19_00", "Fri_21_00"]


#: What the picker's question carries while it stands: the picker, No Preference, Cancel Signup.
_PICKER_STANDING = ["tmmate_pick", "tmmate_nopref", "tmmate_cancel"]


@pytest.mark.parametrize("registered", [
    pytest.param(False, id="as posted"),
    pytest.param(True, id="posted before a restart"),
])
async def test_a_picked_teammate_is_kept_by_name_and_username(tmp_path, registered):
    """Kimi, at the teammate question, picks Lewis (username "lewis"), who holds the league's base
    role: on the picker built for him, or on the one registered at start-up, which finds the
    wizard by its channel. The pick asks one signup.answer on the lane of Kimi's signup channel
    and he is answered privately that it is under way. Once the queue runs his preferred teammate
    is kept as the text "Lewis (lewis)", his wizard asks his notes, he may type again, one log
    line gives the teammate picked without mentioning Lewis, and the question he answered carries
    only Cancel Signup."""
    from leaguebot.signup.services.signup_views import PickTeammateView

    league = await _kimi_at(tmp_path, "COLLECTING_PREFERRED_TEAMMATE")
    await base_role_held(league, LEWIS)
    question = _question_posted(league, "PickTeammateView")
    bot = league.bot
    view = PickTeammateView(
        None, bot.change_queue, signup=bot.signup_module_service, config=bot.config_service,
        drivers=bot.driver_service,
    ) if registered else None

    press = await kimi_picks(league, LEWIS, view=view, message=question)

    assert acknowledgement(press).startswith("⏳")
    [asked] = await _changes(league)
    assert (asked["kind"], asked.get("lane")) == ("signup.answer", KIMI_LANE)
    await run_queue(bot)
    assert (await _draft(league))["preferred_teammate"] == "Lewis (lewis)"
    assert await _state(league) == "COLLECTING_NOTES"
    assert _typing(league)[-1] is True
    lines = [line for line in league.log().splitlines() if "Preferred teammate" in line]
    assert len(lines) == 1, league.log()
    assert lines[0].endswith("| Signup | Preferred teammate: Lewis (lewis)"), lines[0]
    assert f"<@{LEWIS}>" not in league.log()
    assert _button_ids(question) == ["withdraw_button"]


@pytest.mark.parametrize("picked, reason", [
    pytest.param(LEWIS, "**Lewis** does not hold the league's base role, so they cannot be your "
                 "preferred teammate. Pick another member, or press **No Preference**.",
                 id="without the base role"),
    pytest.param(MAX, "That member is no longer in the server. Pick another, or press "
                 "**No Preference**.", id="no longer in the server"),
    pytest.param(SIGNING_UP, "You cannot pick yourself as your preferred teammate. Pick another "
                 "member, or press **No Preference**.", id="themself"),
])
async def test_a_refused_pick_leaves_the_question_and_its_picker_standing(
    tmp_path, picked, reason
):
    """The picker offers every member and cannot be limited to a role. Kimi, at the teammate
    question and holding the base role himself, picks Lewis, who does not hold it; Max, who has
    left the server; or himself (one league each). He is told privately why the pick is refused,
    one ⛔ line names the "Pick a member" menu, his signup wizard, Kimi as who picked and the
    reason, nothing is kept, nothing is posted in his channel, and the question stands with its
    picker, No Preference and Cancel Signup."""
    league = await _kimi_at(tmp_path, "COLLECTING_PREFERRED_TEAMMATE")
    await base_role_held(league, SIGNING_UP, MAX)
    league.absent.add(MAX)
    question = _question_posted(league, "PickTeammateView")

    press = await kimi_picks(league, picked, message=question)
    await run_queue(league.bot)

    assert f"⛔ {reason}" in _answered(press), _answered(press)
    _one_refusal(league, PICKER, reason.split(".")[0], control="menu")
    assert await _state(league) == "COLLECTING_PREFERRED_TEAMMATE"
    assert "preferred_teammate" not in await _draft(league)
    assert league.channel(KIMI_CHANNEL).texts == []
    assert _button_ids(question) == _PICKER_STANDING


@pytest.mark.parametrize("view_name, button", CANCELS)
async def test_cancelling_from_any_step_withdraws_the_signup(tmp_path, view_name, button):
    """Cancel Signup is the one button that destroys work, and a driver reaching it from the
    welcome message, the platform, availability, driver type, team, teammate or notes step is
    treated the same. Kimi presses it (one league each): it asks signup.end of the league lane, and once
    the queue runs he is Not Signed Up."""
    league = await _kimi_at(tmp_path, "COLLECTING_PLATFORM")

    await _press_on(league, view_name, button)

    assert [(asked["kind"], asked.get("lane") or "league")
            for asked in await _changes(league)] == [("signup.end", "league")]
    await run_queue(league.bot)
    assert await _driver_state(league) == "NOT_SIGNED_UP"


@pytest.mark.parametrize(
    "view_name, button, label",
    [
        ("PlatformButtonView", "steam", "Steam"),
        ("DriverTypeButtonView", "full_time", "Full-Time Driver"),
        ("PreferredTeamsButtonView", "_no_preference_callback", "No Preference"),
        ("NoPreferenceTeammateView", "no_preference", "No Preference"),
        ("NoNotesButtonView", "no_notes_button", "No Notes"),
    ],
)
async def test_a_button_on_a_step_already_answered_is_refused_and_recorded(
    tmp_path, view_name, button, label
):
    """Kimi has submitted his signup (awaiting approval, his wizard parked) and scrolls up to
    press a button from a step he has already answered. The answer is judged when the queue
    reaches it: nothing changes, Kimi is told privately "That step has already been answered.",
    and one ⛔ line names the button, his signup wizard and the reason."""
    league = await _kimi_at(tmp_path, "UNENGAGED", driver_state="PENDING_ADMIN_APPROVAL")

    press = await _press_on(league, view_name, button)
    await run_queue(league.bot)

    assert _ALREADY_ANSWERED in _answered(press)
    _one_refusal(league, label, _ALREADY_ANSWERED)
    assert await _state(league) == "UNENGAGED"
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"


async def test_a_pick_on_a_teammate_question_already_answered_is_refused_and_recorded(tmp_path):
    """Kimi has submitted his signup (awaiting approval, his wizard parked) and scrolls up to the
    teammate question's picker, where he picks Max, who has left the server. He is told privately
    "That step has already been answered.", not that Max has left, whom Discord is not asked
    about; one ⛔ line names the "Pick a member" menu, his signup wizard and the reason, and
    nothing changes."""
    league = await _kimi_at(tmp_path, "UNENGAGED", driver_state="PENDING_ADMIN_APPROVAL")
    await base_role_held(league, MAX)
    league.absent.add(MAX)

    press = await kimi_picks(league, MAX)
    await run_queue(league.bot)

    assert _ALREADY_ANSWERED in _answered(press)
    _one_refusal(league, PICKER, _ALREADY_ANSWERED, control="menu")
    league.guild.fetch_member.assert_not_awaited()
    assert await _state(league) == "UNENGAGED"
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"


@pytest.mark.xfail(strict=True, reason=_NO_SLOT_MENU)
async def test_a_pick_on_an_availability_question_already_answered_is_refused_and_recorded(
    tmp_path,
):
    """Kimi has submitted his signup (awaiting approval, his wizard parked) and scrolls up to the
    availability question's menu, where he picks Monday. He is told privately "That step has
    already been answered.", one ⛔ line names the "Pick your time slots" menu, his signup wizard
    and the reason, and nothing changes."""
    league = await _kimi_at(tmp_path, "UNENGAGED", driver_state="PENDING_ADMIN_APPROVAL",
                            slots=_slots())

    press = await kimi_picks_slots(league, "Mon_19_00")
    await run_queue(league.bot)

    assert _ALREADY_ANSWERED in _answered(press)
    _one_refusal(league, SLOT_MENU, _ALREADY_ANSWERED, control="menu")
    assert "availability_slot_ids" not in await _draft(league)
    assert await _state(league) == "UNENGAGED"
    assert await _driver_state(league) == "PENDING_ADMIN_APPROVAL"


@pytest.mark.parametrize("driver_state", [
    pytest.param("NOT_SIGNED_UP", id="not signed up"),
    pytest.param("UNASSIGNED", id="unassigned"),
    pytest.param("ASSIGNED", id="assigned"),
])
@pytest.mark.parametrize("view_name, button", CANCELS)
async def test_a_cancel_signup_press_after_the_signup_ended_is_refused_and_recorded(
    tmp_path, view_name, button, driver_state
):
    """Kimi presses a Cancel Signup left in his channel after his signup ended, his wizard
    parked: he is Not Signed Up; or he was approved and is Unassigned, holding the driver role;
    or he was placed and is Assigned, in McLaren's second seat and holding the driver role and
    McLaren's (#444). The press is judged as the change runs: he is told "⛔ This signup has
    already ended. Nothing was changed.", never that it was withdrawn, and one ⛔ line names the
    Cancel Signup button of his signup wizard and the reason. His state, his seat and his roles
    are as they were."""
    from tests.support.season_league import (
        DRIVER_ROLE,
        MCLAREN,
        MCLAREN_ROLE,
        SEASON_ID,
        TEAMS as SEASON_TEAMS,
        profile_id,
    )

    league = await _kimi_at(tmp_path, "UNENGAGED", driver_state=driver_state)
    if driver_state != "NOT_SIGNED_UP":
        await league.write(
            "INSERT INTO signup_records (created_at, season_id, discord_user_id, server_display_name) "
            "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'Kimi')", SEASON_ID, str(SIGNING_UP),
        )
        league.roles_held.setdefault(SIGNING_UP, set()).add(DRIVER_ROLE)
    if driver_state == "ASSIGNED":
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (?, 2, ?)", MCLAREN, profile_id(SIGNING_UP),
        )
        [seat] = await league.rows(
            "SELECT id FROM team_seats WHERE driver_profile_id = ?", profile_id(SIGNING_UP)
        )
        await league.write(
            "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
            "team_seat_id, committed) VALUES (?, ?, ?, ?, 1)",
            profile_id(SIGNING_UP), SEASON_ID, SEASON_TEAMS[MCLAREN][0], seat["id"],
        )
        league.roles_held[SIGNING_UP].add(MCLAREN_ROLE)
    seats = "SELECT team_instance_id, seat_number FROM team_seats WHERE driver_profile_id = ?"
    seated = await league.rows(seats, profile_id(SIGNING_UP))
    held = set(league.roles_held.get(SIGNING_UP, set()))

    press = await _press_on(league, view_name, button)
    await run_queue(league.bot)

    answered = _answered(press)
    assert f"⛔ {_ALREADY_ENDED}" in answered, answered
    assert "withdrawn" not in answered, answered
    _one_refusal(league, "Cancel Signup", _ALREADY_ENDED.split(".")[0])
    assert await _driver_state(league) == driver_state
    assert await league.rows(seats, profile_id(SIGNING_UP)) == seated
    assert league.revoked.get(SIGNING_UP, []) == []
    assert league.roles_held.get(SIGNING_UP, set()) == held


# ---------------------------------------------------------------------------
# Who may answer a wizard (#600, D2, D13)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "who,owner,test_mode,may",
    [
        ("driver", "real", False, True),
        ("member", "real", False, False),
        ("admin", "real", True, False),
        ("admin", "fake", True, True),
        ("admin", "fake", False, False),
        ("manager", "fake", True, False),
        ("member", "fake", True, False),
    ],
    ids=[
        "the-driver-on-their-own",
        "another-member-on-a-real-driver-s",
        "a-league-admin-on-a-real-driver-s-under-test-mode",
        "a-league-admin-on-a-fake-driver-s-under-test-mode",
        "a-league-admin-on-a-fake-driver-s-with-test-mode-off",
        "a-league-manager-on-a-fake-driver-s-under-test-mode",
        "another-member-on-a-fake-driver-s-under-test-mode",
    ],
)
async def test_who_may_answer_a_signup_wizard(tmp_path, who, owner, test_mode, may):
    """The league at Signups, the window open: Kimi (105), a real driver, part-way through
    signing up, and Mock Alpha, a fake driver, at Pending Signup Completion; test mode on or off
    as the case says. `may_answer` is asked whether *who* may answer the wizard of *owner*,
    handed the configuration service and the driver service the wizard's views are handed: Kimi
    himself, the league admin Admin (77), a league manager holding the manager role alone, or
    a member holding neither. The driver may answer their own wizard; a league admin may answer a
    fake driver's while test mode is on, and nobody else may answer anyone's."""
    from leaguebot.signup.services.signup_views import may_answer
    from tests.signup.test_wizard_changes import MOCK, MOCK_NAME
    from tests.support.change_queue import tier_member
    from tests.support.season_league import ADMIN_ID

    league = await _kimi_at(tmp_path, "COLLECTING_PLATFORM")
    await league.write(
        "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
        "test_display_name) VALUES (?, 'PENDING_SIGNUP_COMPLETION', 1, ?)",
        str(MOCK), MOCK_NAME,
    )
    await league.set_test_mode(test_mode)
    actor = {
        "driver": lambda: league._member(SIGNING_UP),
        "admin": lambda: tier_member("admin", member_id=ADMIN_ID),
        "manager": lambda: tier_member("manager", member_id=OTHER_USER_ID),
        "member": lambda: tier_member(None, member_id=OTHER_USER_ID),
    }[who]()
    owner_id = str(SIGNING_UP if owner == "real" else MOCK)

    assert await may_answer(
        actor, owner_id,
        config=league.bot.config_service, drivers=league.bot.driver_service,
    ) is may
