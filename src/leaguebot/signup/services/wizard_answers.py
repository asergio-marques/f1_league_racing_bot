"""A driver's answers in their signup channel on the change queue (#439, slice 6b, C81-C83).

A typed answer is a turn on the lane of the driver's signup channel (``channel:<id>``). The signup
cog marks the message ⏳ at once and asks `signup.answer`; a wizard button, or a pick on the
availability or teammate menu, asks the same change with the press, acknowledged privately and
updated. A message typed while an earlier answer still waits is turned away (`typed_turns`).
Nothing waits in memory for the next answer: the wizard's row, the 24 hours' timer and the queue's
records are the state.

**The judging is pure.** `judge_answer` and `judge_button` read the wizard and what was typed or
pressed and give the answers to keep (`Accepted`) or the refusal and the step its log line names
(`Refused`); they save and post nothing. A picked teammate is judged against the server too:
`_picked_member` reads what the picked member is as the pick is judged, for the check and for the
`judge` job alike, and hands it to `judge_button`. A member the cache lacks is fetched, and only
Discord's not-found says they have left: a league server missing from the cache, or a lookup
Discord refuses otherwise, is a fault, never a refusal of the pick.

The jobs do: `judge` reads the wizard as it stands when the turn comes and plans, `save_answer`
keeps the answer and moves the wizard on (a save of the wizard's row alone, R3), `arm_inactivity`
sets the 24 hours again from that moment, `show_next` posts the next question (taking typing away
or giving it back in the same job) and `clear_mark` takes the ⏳ off. An answer to a question the
wizard has moved past is refused when its turn comes, naming the step it was typed at. A button or
a pick is judged by the change's check, so a refusal is the queue's: the press's acknowledgement is
updated and one line records it.

**An answered question keeps only Cancel Signup.** A button answer or a pick the wizard took sends
the id of the question its button or menu sat on, and `take_answer_buttons`, right after the save,
edits that question (addressed by its id, so the channel is not read) to carry Cancel Signup alone,
so that a press of an answer button on a question the wizard has moved past is not offered. The
edit is decoration: where Discord refuses it, or finds the question gone, the answer stands, the
next question is posted and one line in the log channel says which. A question answered by typing
(a fake driver's teammate, the notes) is not known by its message: once its answer is taken, the
job reads the channel back for the message carrying that question's answer button and edits it the
same.

**The last answer hands over.** It saves the complete draft on the lane and asks, as a follow-on
of its own save, `signup.submit` of the league: the signup is saved, the driver moved to Pending
Admin Approval and the wizard parked in one save, the driver's name read first by a job of its
own (a save waits on no second connection) and their timers taken away after. That asks back
`signup.panel` on the driver's lane, which locks typing, posts the review panel and takes the ⏳
off, so the mark outlives the whole hand-over (R10). The panel's post cannot be discarded (#439,
slice 8): dropped, the driver would wait for approval with no panel, an unsettled signup that
refuses the season's placements, so a Discard on it is refused and only a Retry moves it. Where
the channel is confirmed gone when the panel is due (`_signup_channel_or_gone`), nothing is posted
and the job asks `signup.end` of the league's queue in its own save, so the driver is not left
awaiting a review that can never be posted; a league server missing from the cache, or a lookup
that cannot tell, stops the job until a Retry instead. Nor can
`arm_inactivity` or a correction's `commit` (#439, slice 8): dropped, a signup would never time
out, or a correction would never be submitted, while the driver corrects it, either an unsettled
signup that refuses the season's placements. A driver whose signup a close of the window
ended meanwhile is no longer due: the submit is dropped, nothing saved.

**Rejected:** keeping the draft in memory until the last answer, which a restart would lose; one
change for the whole signup, which would hold a driver's lane until the league had approved them.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    FollowOn,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.driver_profile import DriverState
from leaguebot.core.services.drivers.driver_service import state_of_account_on
from leaguebot.framework.services.posting import standing_posts
from leaguebot.core.services.rounds import track_service
from leaguebot.framework.services.queue import typed_turns
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.core.utils.input_validator import SIGNUP_ANSWER, parse_nationality
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import abandoned_line, refusal_line
from leaguebot.utils.messages import as_written, chunk_message
from leaguebot.framework.utils.member_names import member_named
from leaguebot.signup.services.driver_naming import mention_or_name, name_of_driver
from leaguebot.signup.models.signup_module import (
    ConfigSnapshot,
    SignupRecord,
    SignupWizardRecord,
    WizardState,
    time_type_label,
)
from leaguebot.signup.services.closing_steps import CHANNEL_GONE, END, INACTIVITY_TIMER
from leaguebot.signup.services.signup_posting import (
    ButtonsTaken,
    post,
    replace_view,
    take_buttons_down,
)
from leaguebot.signup.services.signup_views import (
    NO_NOTES_ID,
    TEAMMATE_NO_PREFERENCE_ID,
    is_review_button,
)
from leaguebot.signup.services.wizard_service import (
    _CORRECTION_LABELS,
    _CORRECTION_PARAMETER_STATES,
    _TEAM_PICKED,
    QUESTION_ORDER,
    WizardService,
    _wizard_gone_or_answered,
    build_step_view,
    is_asked,
    question_heading,
)

if TYPE_CHECKING:
    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.core.services.drivers.driver_service import DriverService
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.framework.utils.league_bot import LeagueBot
    from leaguebot.signup.services.signup_module_service import SignupModuleService

ANSWER = "signup.answer"
SUBMIT = "signup.submit"
PANEL = "signup.panel"
JUDGE = "judge"
REFUSE = "refuse"
SAVE_ANSWER = "save_answer"
TAKE_ANSWER_BUTTONS = "take_answer_buttons"
ARM_INACTIVITY = "arm_inactivity"
SHOW_NEXT = "show_next"
NAME_DRIVER = "name_driver"
COMMIT = "commit"
DISARM = "disarm_timers"
POST_PANEL = "post_panel"

#: How long a driver has to answer before their signup lapses.
INACTIVITY = timedelta(hours=24)

#: The step each state asks, as a refusal's log line names it (the review's buttons name them so).
STEP_NAMES: dict[WizardState, str] = {
    WizardState.COLLECTING_NATIONALITY: "Nationality",
    WizardState.COLLECTING_PLATFORM: "Platform",
    WizardState.COLLECTING_PLATFORM_ID: "Platform ID",
    WizardState.COLLECTING_AVAILABILITY: "Availability",
    WizardState.COLLECTING_DRIVER_TYPE: "Driver Type",
    WizardState.COLLECTING_PREFERRED_TEAMS: "Preferred Teams",
    WizardState.COLLECTING_PREFERRED_TEAMMATE: "Preferred Teammate",
    WizardState.COLLECTING_LAP_TIME: "Lap Times",
    WizardState.COLLECTING_NOTES: "Notes",
}

#: The questions answered by typing that also carry a button of their own, and the `custom_id` of
#: that button (a fake driver's teammate and its No Preference, the notes and No Notes): a typed
#: answer takes it off.
_TYPED_WITH_BUTTONS = {
    WizardState.COLLECTING_PREFERRED_TEAMMATE: TEAMMATE_NO_PREFERENCE_ID,
    WizardState.COLLECTING_NOTES: NO_NOTES_ID,
}
#: The states a button or menu answers alone, so that typing is taken away while they stand.
_BUTTON_ONLY = WizardService._BUTTON_ONLY_STATES
#: The platforms and driver types a typed or pressed answer may name.
_PLATFORMS = ["Steam", "EA", "Xbox", "PlayStation"]
_DRIVER_TYPES = ["Full-Time Driver", "Reserve Driver"]
#: The button or menu of each step, by the state it answers.
BUTTON_STATES: dict[str, WizardState] = {
    "platform": WizardState.COLLECTING_PLATFORM,
    "availability": WizardState.COLLECTING_AVAILABILITY,
    "driver_type": WizardState.COLLECTING_DRIVER_TYPE,
    "team": WizardState.COLLECTING_PREFERRED_TEAMS,
    "teammate": WizardState.COLLECTING_PREFERRED_TEAMMATE,
    "notes": WizardState.COLLECTING_NOTES,
}
#: Where a wizard still stands that a driver is mid-signup or waiting on review.
_OPEN_DRIVER_STATES = (
    DriverState.PENDING_SIGNUP_COMPLETION,
    DriverState.PENDING_DRIVER_CORRECTION,
    DriverState.PENDING_ADMIN_APPROVAL,
    DriverState.AWAITING_CORRECTION_PARAMETER,
)

__all__ = [
    "ANSWER", "Accepted", "PANEL", "Refused", "STEP_NAMES", "SUBMIT", "answer_change",
    "judge_answer", "judge_button", "ordinal_prompt", "panel_change", "submit_change",
    "take_typed_answer",
]


@dataclass(frozen=True)
class Accepted:
    """An answer the wizard keeps. *answers* are the keys to merge into the draft and *drop* the
    bookkeeping keys to take out of it; *lap_advanced* says a lap time was given for the track
    the wizard asks, and *sub_step* that the team step has more picks to take. *line* is what a
    button's answer leaves in the log channel; a correction the answer ends writes "Correction
    submitted" instead, while one it does not end (a further team pick, or a driver type that
    goes on to the preferred teams) records it."""

    answers: dict[str, Any]
    drop: tuple[str, ...] = ()
    lap_advanced: bool = False
    sub_step: bool = False
    line: str | None = None


@dataclass(frozen=True)
class PickedMember:
    """What `judge_button` is told of the member a driver picked as their preferred teammate, as
    they stand when the pick is judged. *display_name* and *username* are what is kept of them,
    "Lewis (lewis44)"; *holds_base_role* says they hold the league's base role, which decides who
    may be picked, and *is_driver* that they are the driver picking."""

    display_name: str
    username: str
    holds_base_role: bool
    is_driver: bool


@dataclass(frozen=True)
class Refused:
    """An answer the wizard turns away: *reply* is said in the driver's channel (or to the
    presser), and *step* is the step the log line names."""

    step: str
    reply: str


def _refused(step: str, reply: str) -> Refused:
    return Refused(step, reply)


#: The most of a wrong answer a refusal quotes back, and the most answers it quotes: a refusal is
#: posted in a job that cannot be discarded, so what it quotes of what a driver typed is bounded
#: where it is built (#459).
_QUOTED_AT_MOST = 80
_QUOTED_COUNT = 5


def _quoted(typed: list[str]) -> list[str]:
    """What a refusal quotes of the wrong answers *typed*: the first few, each cut short."""
    return [
        each if len(each) <= _QUOTED_AT_MOST else f"{each[:_QUOTED_AT_MOST]}…"
        for each in typed[:_QUOTED_COUNT]
    ]


def _teams_of(snapshot: Any) -> tuple[list[str], dict[str, str]]:
    """The teams the wizard offers, by full name, and each typed name that stands for one."""
    names = list(snapshot.team_names)
    typed = {name.casefold(): name for name in names}
    typed.update({
        short.casefold(): full for short, full in snapshot.team_shorthands.items() if full in names
    })
    return names, typed


def judge_answer(
    wizard: SignupWizardRecord, message: Any, *, fake: bool = False
) -> Accepted | Refused:
    """Judge what the driver typed at the question their wizard asks.

    *message* gives ``content`` and ``attachments``; *fake* says the driver is a fake driver, the
    one whose teammate is typed (a real driver picks theirs, `judge_button`). An availability is
    never typed, a fake driver's too: it is picked from the menu. Pure: the wizard is read and
    nothing is saved or posted, so that the check and the job that saves it share one set of
    rules.
    """
    state = wizard.wizard_state
    snapshot = wizard.config_snapshot
    step = STEP_NAMES.get(state, "")
    if snapshot is None or state not in STEP_NAMES:
        return _refused(step, _wizard_gone_or_answered(wizard))
    content = str(message.content)
    raw = content.strip()

    if state is WizardState.COLLECTING_NATIONALITY:
        value = parse_nationality(content)
        if value is None:
            return _refused(step, (
                "❌ Invalid nationality. Please enter your full nationality (e.g. `British`) "
                "or country name (e.g. `United Kingdom`), or type `other`."
            ))
        return Accepted({"nationality": value})

    if state is WizardState.COLLECTING_PLATFORM:
        match = next((p for p in _PLATFORMS if p.lower() == raw.lower()), None)
        if match is None:
            return _refused(step, f"❌ Invalid platform. Please choose one of: {' / '.join(_PLATFORMS)}")
        return Accepted({"platform": match})

    if state is WizardState.COLLECTING_PLATFORM_ID:
        if not raw:
            return _refused(step, "❌ Platform ID cannot be empty.")
        refusal = SIGNUP_ANSWER.check("platform ID", raw).refusal
        if refusal is not None:
            return _refused(step, f"❌ {refusal}")
        return Accepted({"platform_id": raw})

    if state is WizardState.COLLECTING_AVAILABILITY:
        return _refused(step, "❌ Please pick the time slots you can attend from the menu.")

    if state is WizardState.COLLECTING_DRIVER_TYPE:
        match = next((t for t in _DRIVER_TYPES if t.lower() == raw.lower()), None)
        if match is None:
            return _refused(step, f"❌ Please choose one of: {' / '.join(_DRIVER_TYPES)}")
        return Accepted({"driver_type": match})

    if state is WizardState.COLLECTING_PREFERRED_TEAMS:
        if raw.lower() == "no preference":
            return Accepted({"preferred_teams": []})
        names, typed = _teams_of(snapshot)
        parts = [part.strip() for part in re.split(r"[,\n]+", raw) if part.strip()]
        if len(parts) > 3:
            return _refused(step, "❌ Please select up to 3 teams.")
        bad_teams = [part for part in parts if part.casefold() not in typed]
        if bad_teams:
            listed = ", ".join(f"`{each}`" for each in _quoted(bad_teams))
            valid = ", ".join(f"`{name}`" for name in names)
            return _refused(step, f"❌ Unknown team(s): {listed}.\nValid teams: {valid}")
        return Accepted({"preferred_teams": [typed[part.casefold()] for part in parts]})

    if state is WizardState.COLLECTING_PREFERRED_TEAMMATE:
        if not fake:
            return _refused(step, (
                "❌ Please pick your preferred teammate from the menu, or press "
                "**No Preference**."
            ))
        refusal = SIGNUP_ANSWER.check("preferred teammate", raw).refusal
        if refusal is not None:
            return _refused(step, f"❌ {refusal}")
        return Accepted({"preferred_teammate": None if raw.lower() == "no preference" else raw})

    if state is WizardState.COLLECTING_LAP_TIME:
        index = wizard.current_lap_track_index
        if index >= len(snapshot.selected_track_ids):
            # Should not happen: accepted so that the wizard moves on, with no time stored.
            return Accepted({})
        if snapshot.time_image_required and not message.attachments:
            return _refused(step, (
                "❌ A screenshot of your lap time is required. "
                "Please attach an image along with your time."
            ))
        normalised = WizardService._normalise_lap_time(content)
        if normalised is None:
            label = time_type_label(snapshot.time_type)
            return _refused(step, f"❌ Invalid {label} time. Use format `M:ss.mmm` (e.g. `1:23.456`).")
        lap_times = dict(wizard.draft_answers.get("lap_times", {}))
        lap_times[snapshot.selected_track_ids[index]] = normalised
        return Accepted({"lap_times": lap_times}, lap_advanced=True)

    # COLLECTING_NOTES
    if raw.lower() == "no notes":
        return Accepted({"notes": None})
    if len(raw) > 50:
        return _refused(step, "❌ Notes must be 50 characters or fewer.")
    refusal = SIGNUP_ANSWER.check("notes", raw).refusal
    if refusal is not None:
        return _refused(step, f"❌ {refusal}")
    return Accepted({"notes": raw})


def judge_button(
    wizard: SignupWizardRecord | None, button: str, value: str | list[str] | None,
    picked: PickedMember | None = None,
) -> Accepted | Refused:
    """Judge a press of a wizard button, or a pick on one of its menus: *button* is its kind
    (`BUTTON_STATES`) and *value* what it names (the platform, the driver type, a team, the
    picked teammate's account id, the ids of the slots ticked; None for No Preference and No
    Notes). *picked* is what a picked teammate is (`_picked_member`), None where they are not in
    the server.

    A press on a step the wizard has moved past, or with no wizard, is refused; so is a team the
    driver has already picked (a button on an earlier sub-step's message still offers it), and a
    slot the wizard's frozen list lacks. Pure.
    """
    if wizard is None or wizard.config_snapshot is None:
        return _refused("", _wizard_gone_or_answered(None))
    if wizard.wizard_state is not BUTTON_STATES[button]:
        return _refused("", _wizard_gone_or_answered(wizard))
    if button == "platform":
        return Accepted({"platform": value}, line=f"Platform: {value}")
    if button == "driver_type":
        return Accepted({"driver_type": value}, line=f"Driver type: {value}")
    if button == "availability":
        # The menu's pick is always a list of ids; anything else is no pick at all.
        return _judge_slots(wizard.config_snapshot, value if isinstance(value, list) else [])
    if button == "teammate":
        if value is None:
            return Accepted(
                {"preferred_teammate": None}, line="Preferred teammate: no preference"
            )
        return _judge_pick(picked)
    if button == "notes":
        return Accepted({"notes": None})
    draft = wizard.draft_answers
    step = int(draft.get("_pref_teams_step", 0))
    picks = list(draft.get("preferred_teams") or [])
    if value is None:
        # No Preference ends the picking; a pick already made is kept, and the line names it.
        return Accepted(
            {"preferred_teams": picks}, drop=("_pref_teams_step",),
            line=(f"Preferred teams: {', '.join(picks)}" if picks
                  else "Preferred team: no preference"),
        )
    if value in picks:
        return _refused("", _TEAM_PICKED)
    picks.append(value)
    remaining = [name for name in wizard.config_snapshot.team_names if name not in picks]
    done = step + 1 >= 3 or not remaining
    if done:
        return Accepted(
            {"preferred_teams": picks}, drop=("_pref_teams_step",),
            line=f"Preferred team: {value}",
        )
    return Accepted(
        {"preferred_teams": picks, "_pref_teams_step": step + 1}, sub_step=True,
        line=f"Preferred team: {value}",
    )


def _judge_slots(snapshot: ConfigSnapshot, ticked: list[str]) -> Accepted | Refused:
    """Judge the slots a driver ticked on the availability menu: kept by their durable ids, in
    the chronological order of the wizard's frozen list whatever order they were ticked in."""
    kept = [slot for slot in snapshot.slots if slot.slot_id in ticked]
    if not kept or len(kept) != len(set(ticked)):
        return _refused(
            STEP_NAMES[WizardState.COLLECTING_AVAILABILITY], "That option is no longer available."
        )
    return Accepted(
        {"availability_slot_ids": [slot.slot_id for slot in kept]},
        line=f"Availability: {', '.join(slot.display_label for slot in kept)}",
    )


def _judge_pick(picked: PickedMember | None) -> Accepted | Refused:
    """Judge the member a driver picked as their preferred teammate: only a member of the server
    who holds the league's base role, and is not the driver, is taken, and is kept by name."""
    step = STEP_NAMES[WizardState.COLLECTING_PREFERRED_TEAMMATE]
    if picked is None:
        return _refused(step, (
            "That member is no longer in the server. Pick another, or press **No Preference**."
        ))
    if picked.is_driver:
        return _refused(step, (
            "You cannot pick yourself as your preferred teammate. Pick another member, or press "
            "**No Preference**."
        ))
    if not picked.holds_base_role:
        return _refused(step, (
            f"**{as_written(picked.display_name)}** does not hold the league's base role, so they cannot be "
            "your preferred teammate. Pick another member, or press **No Preference**."
        ))
    name = f"{picked.display_name} ({picked.username})"
    return Accepted({"preferred_teammate": name}, line=f"Preferred teammate: {as_written(name)}")


async def _picked_member(
    bot: "LeagueBot", wizard: SignupWizardRecord | None, button: str,
    value: str | list[str] | None, *, config: "ConfigService",
) -> PickedMember | None:
    """What the member picked as a preferred teammate is, for `judge_button`: None where they are
    no longer in the server, and for any press that is not a pick on a wizard still standing at
    the teammate question, which is judged without them.

    Raises `StepFailedOnDiscord` where it cannot be told: the league's server is not to be found,
    or Discord refuses the lookup other than by saying there is no such member.
    """
    if (
        button != "teammate" or not isinstance(value, str) or wizard is None
        or wizard.wizard_state is not WizardState.COLLECTING_PREFERRED_TEAMMATE
    ):
        return None
    guild = await league_guild(bot)
    if guild is None:
        raise StepFailedOnDiscord("the league's server could not be found")
    member_id = int(value)
    member = guild.get_member(member_id)
    if member is None:
        try:
            member = await guild.fetch_member(member_id)
        except discord.NotFound:
            return None
        except discord.HTTPException as error:
            raise StepFailedOnDiscord(f"member {member_id} could not be looked for") from error
    server_cfg = await config.get_server_config()
    base_role_id = None if server_cfg is None else server_cfg.base_role_id
    return PickedMember(
        display_name=member.display_name,
        username=member.name,
        holds_base_role=any(role.id == base_role_id for role in member.roles),
        is_driver=str(member_id) == wizard.discord_user_id,
    )


def ordinal_prompt(
    step: int, picks: list[str], snapshot: ConfigSnapshot, draft: Mapping[str, Any]
) -> str:
    """The question for the team step's *step*-th sub-step (1 or 2), after *picks*, headed under
    *snapshot* for the driver's answers *draft*."""
    ordinal = ["1st", "2nd", "3rd"][step]
    heading = question_heading(
        WizardState.COLLECTING_PREFERRED_TEAMS, snapshot, draft, f"{ordinal} Preferred Team"
    )
    return (
        f"{heading} *(so far: {', '.join(picks)})*\n"
        f"Select your {ordinal} preferred team, or press **No Preference** to finish."
    )


def _next(wizard: SignupWizardRecord, accepted: Accepted) -> tuple[str, WizardState | None]:
    """Where the wizard goes once *accepted* is kept: ("move", state), ("stay", state) for the
    team sub-step and the lap time of the next track, or ("done", None) once the signup is
    complete or a correction ends. The order of the questions is `wizard_service.QUESTION_ORDER`
    and which of them are skipped is `wizard_service.is_asked`'s; lap times are asked once per
    selected track.

    A correction asks one question and ends, unless the answer makes a later question asked that
    was not asked of the answers held before it, when it goes on to that one: a reserve
    corrected to full-time is asked their preferred teams, which no reserve ever was (#884). A
    driver type given as it stood changes nothing and ends the correction, which is why the
    choice of Driver Type takes the signup's present one into the draft.

    *Rejected:* naming Driver Type and the preferred teams in the correction's own move, which
    would be a second judgement of who is asked what, beside `is_asked`."""
    snapshot = wizard.config_snapshot
    assert snapshot is not None
    state = wizard.wizard_state
    draft = {**wizard.draft_answers, **accepted.answers}
    for key in accepted.drop:
        draft.pop(key, None)
    lap_index = wizard.current_lap_track_index + (1 if accepted.lap_advanced else 0)
    if accepted.sub_step:
        return "stay", state
    if state is WizardState.COLLECTING_LAP_TIME and lap_index < len(snapshot.selected_track_ids):
        return "stay", state
    correcting = bool(draft.get("_is_correction"))
    for follower in QUESTION_ORDER[QUESTION_ORDER.index(state) + 1:]:
        if is_asked(follower, snapshot, draft) and not (
            correcting and is_asked(follower, snapshot, wizard.draft_answers)
        ):
            return "move", follower
    return "done", None


def _owner(display_name: str | None, user_id: int | str) -> str:
    """Whose wizard a line names: "`Alex`'s", or "<@id>'s" where no name is to be had."""
    if isinstance(display_name, str) and display_name:
        return f"{as_written(display_name)}'s"
    return f"<@{user_id}>'s"


def _what(step: str, owner: str) -> str:
    return f"the {step} step of {owner} signup wizard"


async def take_typed_answer(
    bot: "LeagueBot", message: discord.Message, wizard: SignupWizardRecord, *,
    queue: "ChangeQueue", router: "OutputRouter", drivers: "DriverService",
) -> None:
    """What the signup cog does with a message typed in a wizard's channel by someone who may
    answer it (`may_answer`: the driver, or a league admin for a fake driver under test mode; the
    answer is the wizard's driver's and the typist is the actor): nothing where the wizard asks
    nothing; else turned away where an earlier answer still waits
    (a note, the message deleted, a line in the log), else marked ⏳ at once and asked as a turn
    of the driver's lane. The answer is judged when its turn comes. *router* is the output router
    the turned-away line is written through and *drivers* names a fake driver whose wizard it is."""
    state = wizard.wizard_state
    if state not in STEP_NAMES:
        return
    author = message.author
    # Whose wizard it is: the typist's own, or a fake driver's, named by its test name.
    if str(author.id) == wizard.discord_user_id:
        called = getattr(author, "display_name", None)
    else:
        called = await drivers.fake_driver_name(wizard.discord_user_id)
    owner = _owner(called, wizard.discord_user_id)
    what = _what(STEP_NAMES[state], owner)
    if await typed_turns.turn_waiting(
        bot.db_path, queue.types, message.channel.id, held=queue.held_turn_channels()
    ):
        await typed_turns.turn_away(message, typed_turns.TURN_AWAY_NOTE)
        await router.post_log(refusal_line(
            member_named(getattr(author, "display_name", None), author.id), what,
            "an earlier answer is still waiting its turn",
        ))
        return
    await typed_turns.mark(message)
    await queue.ask(
        ANSWER,
        {
            "user_id": wizard.discord_user_id,
            "channel_id": message.channel.id,
            "state": state.value,
            "message_id": message.id,
            "content": message.content,
            "attachments": [attachment.url for attachment in message.attachments],
            "typed_at": message.created_at.isoformat(),
            "owner": owner,
        },
        actor=author,
        what=what,
    )


def _channel_of(payload: dict[str, Any]) -> int:
    return int(payload["channel_id"])


async def _driver_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
    """Whether the driver of the channel still has a signup in hand: their wizard stands and they
    are mid-signup or waiting on review. A close, a withdrawal or an expiry ends it."""
    cursor = await db.execute(
        "SELECT discord_user_id FROM signup_wizard_records WHERE signup_channel_id = ?",
        (_channel_of(payload),),
    )
    for row in await cursor.fetchall():
        if await state_of_account_on(db, row["discord_user_id"]) in _OPEN_DRIVER_STATES:
            return True
    return False


def _saved(ctx: StepContext) -> bool:
    return any(
        view.name == SAVE_ANSWER and view.done and (view.result or {}).get("saved")
        for view in ctx.steps
    )


async def _set_typing(
    channel: discord.TextChannel, member: discord.Member, *, allowed: bool, reason: str
) -> None:
    try:
        await channel.set_permissions(
            member, view_channel=True, send_messages=allowed, reason=reason
        )
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(
            f"typing in the signup channel {channel.id} could not be {'given back' if allowed else 'taken away'}"
        ) from error


async def _text_channel(ctx: StepContext, channel_id: int) -> discord.TextChannel | None:
    guild = await league_guild(ctx.bot)
    found = None if guild is None else guild.get_channel(channel_id)
    return found if isinstance(found, discord.TextChannel) else None


async def _signup_channel_or_gone(
    ctx: StepContext, channel_id: int
) -> discord.TextChannel | None:
    """The signup channel *channel_id*, or None where Discord confirms it is gone (#439, slice 8).

    A channel the cache lacks is looked for with `fetch_channel`: not found, or found as no text
    channel, is gone. What cannot tell gone from standing stops the queue until a Retry clears it
    — a league server missing from the cache, or a lookup that fails for any other reason,
    Forbidden included — rather than ending the signup of a driver whose channel may well stand.
    """
    guild = await league_guild(ctx.bot)
    if guild is None:
        raise StepFailedOnDiscord("the league's server could not be found")
    found = guild.get_channel(channel_id)
    if found is not None:
        return found if isinstance(found, discord.TextChannel) else None
    try:
        fetched = await guild.fetch_channel(channel_id)
    except discord.NotFound:
        return None
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(f"signup channel {channel_id} could not be looked for") from error
    return fetched if isinstance(fetched, discord.TextChannel) else None


async def channel_gone_ending(
    ctx: StepContext, user_id: str, channel_id: int | None, drivers: "DriverService",
) -> StepResult:
    """The result of a job that found the driver's signup channel gone, or found that the wizard
    names none (*channel_id* None): nothing is posted, and `signup.end` is asked of the league's
    queue in the job's own save (#439, slice 8)."""
    named, fake = await name_of_driver(ctx.bot, drivers, user_id)
    return StepResult(
        result={"no_channel": True, "ended": True},
        follow_ons=(FollowOn(
            END,
            {"user_id": user_id, "reason": CHANNEL_GONE, "channel_id": channel_id, "named": named},
            f"ending {named if fake else f'<@{user_id}>'}'s signup, their signup channel being gone",
        ),),
    )


def _answer_key(payload: dict[str, Any]) -> str:
    """One answer once: the driver, the question, and the message typed or what was pressed or
    picked. The slots ticked are taken sorted, so the same ones ticked in another order are the
    same pick."""
    value = payload.get("value")
    if isinstance(value, list):
        value = sorted(value)
    return (
        f"{ANSWER}:{payload['user_id']}:{payload.get('state') or payload.get('button')}:"
        f"{payload.get('message_id') or value}"
    )


def answer_change(
    *,
    signup: Callable[[], "SignupModuleService"],
    queue_of: Callable[[], "ChangeQueue"],
    config: "ConfigService",
    drivers: Callable[[], "DriverService"],
    now: Callable[[], datetime],
    arm_once: Callable[[str, str, datetime], None],
) -> ChangeType:
    """The `signup.answer` change type, for the builder to register, on the lane of the driver's
    signup channel.

    The payload is ``user_id`` (the driver's account, as text), ``channel_id`` and, of a typed
    answer, ``state`` (the question it answers), ``message_id``, ``content``, ``attachments`` (the
    urls), ``typed_at`` and ``owner`` (whose wizard, for the line), or, of a button's, ``button``
    and ``value`` (`judge_button`), with ``answered_message_id``, the question the button sat on
where its message is known. *signup* is the module service, *queue_of* the change queue
    the questions' buttons are handed, *now* the queue's clock and *arm_once* the scheduler
    service's one-off timer, handed so that no job looks the scheduler up on the bot.

    A button is judged by the check, so its refusal is the queue's. A typed answer is judged by
    its `judge` job, which plans what follows. The change writes only the wizard's row.
    """

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        if payload.get("button") is None:
            return Verdict.go()
        wizard = await signup().get_wizard(str(payload["user_id"]))
        button, value = str(payload["button"]), payload.get("value")
        picked = await _picked_member(ctx.bot, wizard, button, value, config=config)
        judged = judge_button(wizard, button, value, picked)
        if isinstance(judged, Refused):
            return Verdict.refuse(f"⛔ {judged.reply}")
        return Verdict.go()

    async def judge(ctx: StepContext) -> StepResult:
        payload = ctx.payload
        user_id = str(payload["user_id"])
        channel_id = _channel_of(payload)
        mark = (
            {"channel_id": channel_id, "message_id": int(payload["message_id"])}
            if payload.get("message_id") is not None else None
        )
        clear = (PlannedStep(typed_turns.CLEAR_MARK, mark),) if mark is not None else ()
        wizard = await signup().get_wizard(user_id)
        if wizard is None or wizard.config_snapshot is None:
            return StepResult(result={"judged": False}, then=clear)
        button = payload.get("button")
        if button is not None:
            value = payload.get("value")
            picked = await _picked_member(ctx.bot, wizard, str(button), value, config=config)
            judged: Accepted | Refused = judge_button(wizard, str(button), value, picked)
        else:
            asked = WizardState(payload["state"])
            if wizard.wizard_state is not asked:
                judged = _refused(STEP_NAMES[asked], "⛔ That step has already been answered.")
            else:
                judged = judge_answer(wizard, SimpleNamespace(
                    content=payload["content"], attachments=list(payload.get("attachments") or []),
                ), fake=await drivers().fake_driver_name(user_id) is not None)
        if isinstance(judged, Refused):
            reason = judged.reply.splitlines()[0].removeprefix("❌").removeprefix("⛔").strip()
            # A button's payload names no owner: a fake driver's wizard is named by its test name.
            owner = payload.get("owner") or _owner(await drivers().fake_driver_name(user_id), user_id)
            what = _what(judged.step, str(owner))
            return StepResult(
                result={"refused": reason},
                lines=(refusal_line(ctx.named, what, reason),),
                then=(PlannedStep(REFUSE, {"channel_id": channel_id, "text": judged.reply}), *clear)
                if mark is not None else (),
            )
        kind, to_state = _next(wizard, judged)
        line = None
        if judged.line is not None and not (
            kind == "done" and wizard.draft_answers.get("_is_correction")
        ):
            line = f"{ctx.named} | Signup | {judged.line}"
            # A league admin answers for a fake driver: the line names it too, by its test name.
            fake_name = await drivers().fake_driver_name(user_id)
            if fake_name is not None:
                line += f"\n  driver: {fake_name}"
        saving = {
            "user_id": user_id, "channel_id": channel_id,
            "state": wizard.wizard_state.value, "answers": judged.answers,
            "drop": list(judged.drop), "lap_advanced": judged.lap_advanced,
            "kind": kind, "to_state": None if to_state is None else to_state.value,
            "line": line, "mark": mark,
        }
        planned = [PlannedStep(SAVE_ANSWER, saving)]
        answered = payload.get("answered_message_id")
        if button is not None and isinstance(answered, int):
            planned.append(PlannedStep(TAKE_ANSWER_BUTTONS, {
                "user_id": user_id, "channel_id": channel_id, "message_id": answered,
                "step": STEP_NAMES[wizard.wizard_state],
            }))
        elif button is None and wizard.wizard_state in _TYPED_WITH_BUTTONS:
            # The question's message is not known to a typed answer: its channel is read back.
            planned.append(PlannedStep(TAKE_ANSWER_BUTTONS, {
                "user_id": user_id, "channel_id": channel_id, "message_id": None,
                "step": STEP_NAMES[wizard.wizard_state],
                "answer_button": _TYPED_WITH_BUTTONS[wizard.wizard_state],
            }))
        if kind != "done":
            planned.append(PlannedStep(ARM_INACTIVITY, {"user_id": user_id}))
            planned.append(PlannedStep(SHOW_NEXT, {
                "user_id": user_id, "channel_id": channel_id, "from_state": wizard.wizard_state.value,
                "kind": kind,
            }))
            planned.extend(clear)
        return StepResult(result={"judged": kind}, then=tuple(planned))

    async def refuse(ctx: StepContext) -> StepResult:
        channel = await _text_channel(ctx, int(ctx.step_payload["channel_id"]))
        if channel is None:
            return StepResult(result={"no_channel": True})
        await post(
            channel, str(ctx.step_payload["text"]), mentions=discord.AllowedMentions.none(),
            refused=f"the refusal could not be posted in channel {channel.id}",
        )
        return StepResult(result={})

    async def save_answer(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        pl = ctx.step_payload
        wizard = await signup().get_wizard_on(db, str(pl["user_id"]))
        if wizard is None or wizard.wizard_state.value != pl["state"]:
            # The wizard moved on, or ended, since the turn was judged.
            return StepResult(result={"saved": False})
        wizard.draft_answers.update(pl["answers"])
        for key in pl["drop"]:
            wizard.draft_answers.pop(key, None)
        if pl["lap_advanced"]:
            wizard.current_lap_track_index += 1
        if pl["kind"] == "move":
            wizard.wizard_state = WizardState(pl["to_state"])
        wizard.last_activity_at = now().isoformat()
        await signup().save_wizard_on(db, wizard)
        lines = (str(pl["line"]),) if pl.get("line") else ()
        if pl["kind"] != "done":
            return StepResult(result={"saved": True}, lines=lines)
        return StepResult(
            result={"saved": True}, lines=lines,
            follow_ons=(FollowOn(
                SUBMIT,
                {"user_id": pl["user_id"], "channel_id": pl["channel_id"], "mark": pl.get("mark")},
                "submitting a signup",
            ),),
        )

    async def take_answer_buttons(ctx: StepContext) -> StepResult:
        from leaguebot.signup.services.signup_views import WithdrawButtonView

        pl = ctx.step_payload
        channel = await _text_channel(ctx, int(pl["channel_id"]))
        if channel is None:
            return StepResult(result={"no_channel": True})
        def only_cancel() -> WithdrawButtonView:
            return WithdrawButtonView(
                str(pl["user_id"]), queue_of(), signup=signup(), config=config,
                drivers=drivers(),
            )

        if pl["message_id"] is not None:
            outcome = await replace_view(channel, int(pl["message_id"]), only_cancel())
            refused, gone = outcome == "refused", outcome == "gone"
        else:
            answer_button = str(pl["answer_button"])
            found = await take_buttons_down(
                channel, me=ctx.bot.user, matches=lambda custom_id: custom_id == answer_button,
                leaving=only_cancel,
            )
            refused, gone = bool(found.refused), bool(found.gone)
        if not (refused or gone):
            return StepResult(result={})
        who = await mention_or_name(ctx.db_path, pl["user_id"])
        question = f"{who}'s {str(pl['step']).lower()} question in <#{channel.id}>"
        lines = []
        if refused:
            lines.append(
                f"{ctx.named} | Signup | ⚠️ The answer buttons on {question} could not be removed; "
                "a press of one is refused."
            )
        if gone:
            lines.append(f"{ctx.named} | Signup | {question} was already gone.")
        return StepResult(result={"refused": refused, "gone": gone}, lines=tuple(lines))

    async def arm_inactivity(ctx: StepContext) -> StepResult:
        arm_once(INACTIVITY_TIMER, str(ctx.step_payload["user_id"]), now() + INACTIVITY)
        return StepResult(result={})

    @posts_in_a_job
    async def show_next(ctx: StepContext) -> StepResult:
        pl = ctx.step_payload
        user_id = str(pl["user_id"])
        channel = await _text_channel(ctx, int(pl["channel_id"]))
        if channel is None:
            raise StepFailedOnDiscord("the signup channel could not be found to post in")
        wizard = await signup().get_wizard(user_id)
        if wizard is None or wizard.config_snapshot is None:
            return StepResult(result={"no_wizard": True})
        snapshot = wizard.config_snapshot
        member = channel.guild.get_member(int(user_id))
        moved = pl["kind"] == "move"
        if member is not None and moved:
            if WizardState(pl["from_state"]) in _BUTTON_ONLY:
                await _set_typing(channel, member, allowed=True, reason="Signup wizard button step answered")
            if wizard.wizard_state in _BUTTON_ONLY:
                await _set_typing(channel, member, allowed=False, reason="Signup wizard channel hold")
        queue = queue_of()
        state = wizard.wizard_state
        fake = await drivers().fake_driver_name(user_id) is not None
        if not moved and state is WizardState.COLLECTING_PREFERRED_TEAMS:
            from leaguebot.signup.services.signup_views import PreferredTeamsButtonView

            picks = list(wizard.draft_answers.get("preferred_teams") or [])
            text = ordinal_prompt(
                int(wizard.draft_answers.get("_pref_teams_step", 1)), picks,
                snapshot, wizard.draft_answers,
            )
            view: discord.ui.View = PreferredTeamsButtonView(
                user_id, queue, snapshot.team_names, excluded=picks, signup=signup(),
                config=config, drivers=drivers(),
            )
        else:
            async with get_connection(ctx.db_path) as db:
                track_map = await track_service.get_track_name_map(db)
            text = WizardService._prompt_for_state(
                state, snapshot, wizard, track_name_map=track_map, fake=fake
            )
            view = build_step_view(
                queue, state, user_id, snapshot.team_names, signup=signup(),
                config=config, drivers=drivers(), fake=fake, slots=snapshot.slots,
            )
        await post(
            channel, text, view=view, mentions=discord.AllowedMentions.none(),
            refused=f"the next question could not be posted in channel {channel.id}",
        )
        return StepResult(result={})

    async def describe_judge(_ctx: StepContext) -> str:
        return "reading a signup answer"

    async def describe_refuse(_ctx: StepContext) -> str:
        return "telling the driver their answer was not taken"

    async def describe_save(_ctx: StepContext) -> str:
        return "keeping a signup answer"

    async def describe_take(ctx: StepContext) -> str:
        return f"taking the answer buttons off a question in <#{ctx.step_payload['channel_id']}>"

    async def describe_arm(_ctx: StepContext) -> str:
        return "arming the signup's 24 hours again"

    async def would_never_time_out(ctx: StepContext) -> str:
        who = await mention_or_name(ctx.db_path, ctx.step_payload["user_id"])
        return (
            f"{who}'s signup would never time out if they stopped "
            "answering, and while they correct it the season's placements could not be "
            "confirmed until the bot restarts"
        )

    async def describe_show(ctx: StepContext) -> str:
        return f"asking the next question in <#{ctx.step_payload['channel_id']}>"

    def outcome(ctx: OutcomeContext) -> str:
        for view in ctx.steps:
            if view.name == JUDGE and (view.result or {}).get("refused"):
                return f"⛔ {(view.result or {})['refused']}"
        return "✅ Your answer has been taken."

    steps = {
        JUDGE: Step(JUDGE, StepKind.ACT, judge, describe=describe_judge),
        REFUSE: Step(REFUSE, StepKind.ACT, refuse, describe=describe_refuse),
        SAVE_ANSWER: Step(SAVE_ANSWER, StepKind.SAVE, save_answer, describe=describe_save),
        TAKE_ANSWER_BUTTONS: Step(
            TAKE_ANSWER_BUTTONS, StepKind.ACT, take_answer_buttons, still_due=_saved_due,
            describe=describe_take,
        ),
        ARM_INACTIVITY: Step(
            ARM_INACTIVITY, StepKind.ACT, arm_inactivity, still_due=_saved_due,
            describe=describe_arm, undiscardable=would_never_time_out,
        ),
        SHOW_NEXT: Step(
            SHOW_NEXT, StepKind.ACT, show_next, still_due=_saved_due, describe=describe_show
        ),
        typed_turns.CLEAR_MARK: typed_turns.clear_mark_step(),
    }
    return ChangeType(
        kind=ANSWER,
        opening=(PlannedStep(JUDGE),),
        steps=steps,
        check=check,
        key=_answer_key,
        doing=lambda _p: "Taking a signup answer",
        outcome=outcome,
        lane=lambda p: f"channel:{_channel_of(p)}",
        conversation_open=_driver_open,
        writes=("signup_wizard_records",),
        turn_channel=_channel_of,
    )


async def _saved_due(ctx: StepContext) -> bool:
    """Whether the answer was kept: a job after the save is not due where the save found the
    wizard moved on."""
    return _saved(ctx)


def submit_change(
    *,
    signup: Callable[[], "SignupModuleService"],
    drivers: Callable[[], "DriverService"],
    cancel_timers: Callable[[str], None],
    now: Callable[[], datetime],
) -> ChangeType:
    """The `signup.submit` change type, for the builder to register, on the league lane: the last
    answer's hand-over (decision 22, Q-A, "every change of a driver's status is the league's").
    *now* is the queue's clock, which stamps the signup the save stores.

    The payload is ``user_id``, ``channel_id`` and the ⏳ ``mark`` of the last typed answer, if any.
    `name_driver` reads the driver's name and state before anything is written (a save waits on no
    second connection, and a correction is told from a first submission by the state they stood in);
    `commit` is one save: the signup record, the driver at Pending Admin Approval, the wizard parked
    with its draft cleared, and the line ("Submitted", or "Correction submitted" naming what was
    corrected). A correction leaves a driver who is not asked preferred teams with none, as any
    reserve's signup has, so that one corrected back to full-time is asked for them again; one that
    went on from Driver Type to the teams names both in its line (#884). `disarm_timers` takes the
    24 hours away. It asks back `signup.panel` on the driver's lane, saying that a correction's
    panel replaces the earlier. Behind a close of the window, or any end of the signup, it is no
    longer due and nothing is saved.
    """

    async def check(ctx: CheckContext) -> Verdict:
        wizard = await signup().get_wizard(str(ctx.payload["user_id"]))
        if wizard is None or wizard.wizard_state is WizardState.UNENGAGED:
            return Verdict.not_due("the signup has ended")
        return Verdict.go()

    async def name_driver(ctx: StepContext) -> StepResult:
        user_id = str(ctx.payload["user_id"])
        guild = await league_guild(ctx.bot)
        member = None if guild is None else guild.get_member(int(user_id))
        profile = await drivers().get_profile(user_id)
        return StepResult(result={
            "named": member_named(getattr(member, "display_name", None), int(user_id)),
            "fake": await drivers().fake_driver_name(user_id),
            "prior_state": None if profile is None else profile.current_state.value,
        })

    def _named(ctx: StepContext) -> tuple[str, str | None, str | None]:
        for view in ctx.steps:
            if view.name == NAME_DRIVER and view.done:
                found = view.result or {}
                return str(found["named"]), found.get("prior_state"), found.get("fake")
        return f"<@{ctx.payload['user_id']}>", None, None

    async def commit(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        user_id = str(ctx.payload["user_id"])
        named, prior, fake = _named(ctx)
        wizard = await signup().get_wizard_on(db, user_id)
        if wizard is None or wizard.wizard_state is WizardState.UNENGAGED:
            return StepResult(result={"committed": False})
        draft = wizard.draft_answers
        correcting = bool(draft.get("_is_correction"))
        existing = await signup().get_record_on(db, user_id)
        corrected = next(
            (key for key, state in _CORRECTION_PARAMETER_STATES.items() if state == wizard.wizard_state),
            None,
        )
        # A correction standing at the teams with a driver type other than the signup's went on to
        # them from Driver Type. Judged before the answers are applied to the signup.
        went_on = (
            existing is not None and corrected == "preferred_teams" and "driver_type" in draft
            and draft["driver_type"] != existing.driver_type
        )
        if correcting:
            # A correction amends the signup it was asked of, and makes no new one (#220).
            if existing is None:
                return StepResult(result={"committed": False})
            record = existing
            for key in (
                "nationality", "platform", "platform_id", "availability_slot_ids", "driver_type",
                "preferred_teams", "preferred_teammate", "lap_times", "notes",
            ):
                if key in draft:
                    setattr(record, key, draft[key])
            # A driver corrected to a type that is never asked preferred teams keeps none (#884).
            snapshot = wizard.config_snapshot
            if snapshot is not None and not is_asked(
                WizardState.COLLECTING_PREFERRED_TEAMS, snapshot,
                {"driver_type": record.driver_type},
            ):
                record.preferred_teams = []
        else:
            record = SignupRecord(
                id=-1, discord_user_id=user_id,
                discord_username=draft.get("discord_username"),
                server_display_name=draft.get("server_display_name"),
                nationality=draft.get("nationality"), platform=draft.get("platform"),
                platform_id=draft.get("platform_id"),
                availability_slot_ids=draft.get("availability_slot_ids", []),
                driver_type=draft.get("driver_type"),
                preferred_teams=draft.get("preferred_teams", []),
                preferred_teammate=draft.get("preferred_teammate"),
                lap_times=draft.get("lap_times", {}), notes=draft.get("notes"),
            )
            if prior == DriverState.PENDING_DRIVER_CORRECTION.value and existing is not None:
                record.id = existing.id
        await signup().save_record_on(db, record, now=now())
        await drivers().transition_on(db, user_id, DriverState.PENDING_ADMIN_APPROVAL)
        wizard.wizard_state = WizardState.UNENGAGED
        wizard.draft_answers = {}
        await signup().save_wizard_on(db, wizard)
        if not correcting:
            text = "Submitted"
        elif corrected is None:
            text = "Correction submitted"
        else:
            names = ("driver_type", corrected) if went_on else (corrected,)
            text = f"Correction submitted: {', '.join(_CORRECTION_LABELS[key] for key in names)}"
        return StepResult(
            result={"committed": True},
            lines=(
                f"{ctx.named} | Signup | {text}\n  driver: {fake}" if fake is not None
                else f"{named} | Signup | {text}",
            ),
            follow_ons=(FollowOn(
                PANEL,
                {"user_id": user_id, "channel_id": _channel_of(ctx.payload),
                 "mark": ctx.payload.get("mark"), **({"replaces": True} if correcting else {})},
                "posting a signup's review panel",
            ),),
        )

    async def disarm(ctx: StepContext) -> StepResult:
        cancel_timers(str(ctx.payload["user_id"]))
        return StepResult(result={})

    async def describe_name(_ctx: StepContext) -> str:
        return "reading the driver's name for their signup"

    async def describe_commit(_ctx: StepContext) -> str:
        return "saving the driver's signup"

    async def describe_disarm(_ctx: StepContext) -> str:
        return "taking the signup's 24 hours away"

    async def would_never_be_submitted(ctx: StepContext) -> str:
        who = await mention_or_name(ctx.db_path, ctx.payload["user_id"])
        return (
            f"{who}'s signup would never be submitted, and while they "
            "correct it the season's placements could not be confirmed until the bot restarts"
        )

    return ChangeType(
        kind=SUBMIT,
        opening=(PlannedStep(NAME_DRIVER), PlannedStep(COMMIT), PlannedStep(DISARM)),
        steps={
            NAME_DRIVER: Step(NAME_DRIVER, StepKind.ACT, name_driver, describe=describe_name),
            COMMIT: Step(
                COMMIT, StepKind.SAVE, commit, describe=describe_commit,
                undiscardable=would_never_be_submitted,
            ),
            DISARM: Step(DISARM, StepKind.ACT, disarm, describe=describe_disarm),
        },
        check=check,
        key=lambda p: f"{SUBMIT}:{p['user_id']}",
        doing=lambda _p: "Submitting a signup",
        outcome=lambda _ctx: "",
        turn_channel=_channel_of,
    )


async def post_review_panel(
    channel: discord.TextChannel, user_id: str, *, signup: "SignupModuleService", db_path: str,
    drivers: "DriverService", view: Callable[[], discord.ui.View],
) -> int | None:
    """Post the review panel of *user_id*'s signup in *channel*, and give the id of its last
    message, the one carrying the buttons, or None where there was no signup to post. The panel runs
    as long as the driver's answers do, so it is divided through `chunk_message` into messages
    Discord takes, each posted whole, the Approve / Request Changes / Reject buttons *view* gives on
    the last (#459). Raises `StepFailedOnDiscord` where Discord refuses a part, its `result` holding
    the ids of the parts already sent (as `new`, in `channel_id`) for the job to keep, so that its
    next try removes them before it posts the panel again (`standing_posts.remove_kept`).

    The panel notifies the driver whose signup it is and nobody else, a fake driver's panel
    nobody at all. It quotes the driver's free-text answers and a picked teammate's name, any of
    which may read as a mention of another member, a role or everybody (#362); the bot holds the
    permission to mention everybody where the driver does not."""
    record = await signup.get_record(user_id)
    if record is None:
        return None
    wizard = await signup.get_wizard(user_id)
    slot_labels = {
        slot.slot_id: slot.display_label
        for slot in (wizard.config_snapshot.slots if wizard and wizard.config_snapshot else [])
    }
    async with get_connection(db_path) as db:
        track_map = await track_service.get_track_name_map(db)
    fake = await drivers.fake_driver_name(user_id) is not None
    parts = chunk_message(
        WizardService._format_review_panel(
            record, slot_labels, track_name_map=track_map, fake=fake,
        )
    )
    mentions = discord.AllowedMentions(
        everyone=False, roles=False, users=[] if fake else [discord.Object(id=int(user_id))],
    )
    sent: list[int] = []
    for number, part in enumerate(parts, start=1):
        try:
            sent.append(await post(
                channel, part, view=view() if number == len(parts) else None,
                mentions=mentions,
                refused=f"the review panel could not be posted in channel {channel.id}",
            ))
        except StepFailedOnDiscord as refusal:
            if sent:
                raise StepFailedOnDiscord(
                    refusal.reason, result={"new": sent, "channel_id": channel.id},
                ) from refusal.__cause__
            raise
    return sent[-1]


def correction_lapse_line(
    lapse: dict[str, Any], *, panel: bool, gone: bool = False, driver_gone: bool = False,
) -> str:
    """The log channel's record of a correction's lapse, naming the manager who asked and the
    driver (*lapse*'s ``manager`` and ``driver``), and whether a fresh review panel is in the
    driver's channel, or that the channel was gone and the signup ended, or (*driver_gone*) that
    the driver was no longer awaiting review when the panel came to be posted, so none was.

    The last is worded so that it holds however the signup ended before the panel posted: a
    withdrawal, a departure or a season's end. The log records that ending beside it."""
    driver = lapse["driver"]
    return abandoned_line(
        str(lapse["manager"]),
        f"the correction request for {driver}'s signup",
        lapsed=True,
        detail=(
            f"{driver}'s signup channel was gone, so no fresh review panel could be posted "
            "and their signup is ended."
            if gone else
            f"{driver} was no longer awaiting review when the fresh review panel came to be "
            "posted, so no fresh review panel was posted."
            if driver_gone else
            f"{driver} is back in the approval queue"
            + ("; a fresh review panel is in their channel." if panel else ".")
        ),
    )


def _earlier_review_lines(
    named: str, who: str, channel_id: int, taken: ButtonsTaken,
) -> tuple[str, ...]:
    """The log channel's lines for what Discord would not let the bot do taking the buttons off
    the earlier review panel and correction choices in *who*'s signup channel: one where it
    refused, one where it found messages gone. Neither stops the fresh panel being posted."""
    lines = []
    if taken.refused:
        lines.append(
            f"{named} | Signup | ⚠️ The buttons of the earlier review panel or correction choices "
            f"in {who}'s signup channel <#{channel_id}> could not all be removed; a press of "
            "one is refused."
        )
    if taken.gone:
        lines.append(
            f"{named} | Signup | {taken.gone} of the earlier review panel or correction choices "
            f"in {who}'s signup channel <#{channel_id}> "
            f"{'was' if taken.gone == 1 else 'were'} already gone."
        )
    return tuple(lines)


def panel_change(
    *,
    signup: Callable[[], "SignupModuleService"],
    drivers: Callable[[], "DriverService"],
    config: "ConfigService",
    router: "OutputRouter",
    queue_of: Callable[[], "ChangeQueue"],
) -> ChangeType:
    """The `signup.panel` change type, for the builder to register, on the driver's lane: the league
    asked it back once the signup was saved. Its one job `post_panel` takes the driver's typing
    away, now that the channel holds a review rather than a question, and posts the review panel
    (users may be notified, never a group, #362), divided into messages Discord takes where it is
    long, and only while the driver still awaits their review (a panel carrying a correction's lapse
    still writes the lapse's record where the driver has gone, posting nothing, and the parts of a
    divided panel a refused try sent are removed); then `clear_mark` takes the ⏳ off the last
    answer, the mark outliving the whole hand-over. The payload is ``user_id``, ``channel_id``, the
    ``mark``, ``replaces`` where the panel replaces an earlier one (a correction's submission, or a
    lapse) and, where a correction's lapse asked it, the ``lapse`` whose record the job writes once
    the panel stands. The save that marks the job done also records on the driver's wizard row the
    message carrying the panel's buttons (``review_panel_message_id``), by which a press on a
    replaced panel is told apart. A panel that replaces one reads the driver's channel back first
    and takes the buttons off the earlier review panel and any correction choices still standing, so
    that a press of one is not offered beside the fresh panel's; a first submission reads nothing. A
    refusal of Discord, or a message found gone, is a line in the log channel
    (`_earlier_review_lines`) and never stops the lane: the fresh panel is posted all the same. A
    channel gone from the server is nothing to post in: the signup ends instead
    (`channel_gone_ending`). *queue_of* gives the change queue the panel's buttons are handed, and
    *drivers*, *config* and *router* the services they read."""

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        shared = {"user_id": str(payload["user_id"]), "channel_id": _channel_of(payload)}
        if payload.get("lapse") is not None:
            shared["lapse"] = payload["lapse"]
        shared["replaces"] = bool(payload.get("replaces") or payload.get("lapse") is not None)
        planned = [PlannedStep(POST_PANEL, shared)]
        if payload.get("mark") is not None:
            planned.append(PlannedStep(typed_turns.CLEAR_MARK, dict(payload["mark"])))
        return tuple(planned)

    async def standing(_ctx: CheckContext) -> Verdict:
        return Verdict.go()

    def _review_view(user_id: str) -> discord.ui.View:
        from leaguebot.signup.services.signup_views import AdminReviewView

        return AdminReviewView(
            user_id, change_queue=queue_of(), signup=signup(), drivers=drivers(),
            config=config, router=router,
        )

    async def open_(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
        if payload.get("lapse") is not None:
            return True  # the lapse's record is owed whether or not the conversation stands
        row = await (
            await db.execute(
                "SELECT 1 FROM signup_wizard_records WHERE signup_channel_id = ?",
                (_channel_of(payload),),
            )
        ).fetchone()
        return row is not None

    async def owed(ctx: StepContext) -> bool:
        """Whether the panel is still owed: the driver still awaits their review, and their
        wizard still names the channel it is for. A driver who withdrew while it was stopped
        has nothing left to be reviewed (#459)."""
        user_id = str(ctx.step_payload["user_id"])
        profile = await drivers().get_profile(user_id)
        if profile is None or profile.current_state != DriverState.PENDING_ADMIN_APPROVAL:
            return False
        wizard = await signup().get_wizard(user_id)
        return wizard is not None and str(wizard.signup_channel_id) == str(
            ctx.step_payload["channel_id"]
        )

    @posts_in_a_job
    async def post_panel(ctx: StepContext) -> StepResult:
        user_id = str(ctx.step_payload["user_id"])
        lapse = ctx.step_payload.get("lapse")
        if not await owed(ctx):
            # Judged here, not in a `still_due`: the parts a refused try of a divided panel
            # sent are the driver's answers with no buttons, and go with the panel. Their
            # removal is best effort, so that a step that cannot be discarded still completes
            # once its panel is not owed (architecture.md, "How a change is carried out"): a
            # deletion Discord refuses is named for removal by hand, and the parts go anyway
            # with the held channel.
            noted: list[str] = []
            try:
                await standing_posts.remove_kept(ctx.bot, ctx.kept)
            except StepFailedOnDiscord as refused:
                who = await mention_or_name(ctx.db_path, user_id)
                noted.append(
                    f"  {refused}: the earlier parts of {who}'s review panel in "
                    f"<#{ctx.step_payload['channel_id']}> need removing by hand."
                )
            if lapse is not None:
                noted.insert(0, correction_lapse_line(lapse, panel=False, driver_gone=True))
            return StepResult(result={"dropped": True}, lines=tuple(noted))
        channel = await _signup_channel_or_gone(ctx, int(ctx.step_payload["channel_id"]))
        if channel is None:
            ended = await channel_gone_ending(
                ctx, user_id, int(ctx.step_payload["channel_id"]), drivers()
            )
            if lapse is None:
                return ended
            return StepResult(
                result=ended.result, follow_ons=ended.follow_ons,
                lines=(correction_lapse_line(lapse, panel=False, gone=True),),
            )
        member = channel.guild.get_member(int(user_id))
        if member is not None:
            await _set_typing(channel, member, allowed=False, reason="Signup wizard channel hold")
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        earlier: tuple[str, ...] = ()
        if ctx.step_payload.get("replaces"):
            taken = await take_buttons_down(channel, me=ctx.bot.user, matches=is_review_button)
            who = await mention_or_name(ctx.db_path, user_id)
            earlier = _earlier_review_lines(ctx.named, who, channel.id, taken)
        panel_message_id = await post_review_panel(
            channel, user_id, signup=signup(), db_path=ctx.db_path, drivers=drivers(),
            view=lambda: _review_view(user_id),
        )
        posted = panel_message_id is not None
        lines = () if lapse is None else (correction_lapse_line(lapse, panel=posted),)
        return StepResult(
            result={"panel_message_id": panel_message_id} if posted else {"no_record": True},
            lines=earlier + lines,
        )

    async def record_panel(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        """In the save that marks the posting done, the message carrying the panel's buttons on
        the driver's wizard row, so that a press on any other review panel is known for a
        replaced one."""
        panel_message_id = (result.result or {}).get("panel_message_id")
        if panel_message_id is not None:
            await signup().set_review_panel_on(
                db, str(ctx.step_payload["user_id"]), int(panel_message_id)
            )

    async def describe_panel(ctx: StepContext) -> str:
        return f"posting the review panel in <#{ctx.step_payload['channel_id']}>"

    async def would_wait_unreviewed(ctx: StepContext) -> str:
        who = await mention_or_name(ctx.db_path, ctx.step_payload["user_id"])
        return (
            f"{who} would wait for approval with no review panel, "
            "and the season's placements could not be confirmed"
        )

    return ChangeType(
        kind=PANEL,
        opening=(),
        plan=plan,
        steps={
            POST_PANEL: Step(
                POST_PANEL, StepKind.ACT, post_panel, describe=describe_panel,
                undiscardable=would_wait_unreviewed, record=record_panel,
            ),
            typed_turns.CLEAR_MARK: typed_turns.clear_mark_step(),
        },
        check=standing,
        key=lambda p: f"{PANEL}:{p['user_id']}",
        doing=lambda _p: "Posting a signup's review panel",
        outcome=lambda _ctx: "",
        lane=lambda p: f"channel:{_channel_of(p)}",
        conversation_open=open_,
        writes=("signup_wizard_records",),
        turn_channel=_channel_of,
    )

