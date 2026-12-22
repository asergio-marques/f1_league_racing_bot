"""WizardService — what the signup wizard keeps of a driver's signup channel and its words.

The wizard itself runs as changes on the change queue (`wizard_changes`, `wizard_answers`,
`review_changes`, `closing_steps`), each answer a turn on the driver's lane. What is left here is
what those changes and signup's message listener still reach: the channel's making and its lock,
the prompts and the review panel's text, the views a question carries, the order of the questions,
which of them a driver is asked and how each is headed (`QUESTION_ORDER`, `is_asked`,
`step_number`, `question_heading`). A held channel's move to a driver's new account is
`held_channel_moves`'s, and the restart's sweep of the drivers parked awaiting a correction is
`closing_steps`'.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import discord

from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.driver_profile import DriverState
from leaguebot.signup.models.signup_module import (
    ConfigSnapshot,
    SignupRecord,
    SignupWizardRecord,
    WizardState,
    time_type_label,
)
from leaguebot.core.utils.input_validator import parse_nationality, parse_time, render_lap_time
from leaguebot.utils.messages import as_written

if TYPE_CHECKING:
    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.core.services.drivers.driver_service import DriverService
    from leaguebot.core.services.settings.config_service import ConfigService

    from leaguebot.signup.models.signup_module import AvailabilitySlot
    from leaguebot.signup.services.signup_module_service import SignupModuleService

log = logging.getLogger(__name__)

# The ids a wizard's two timers had as APScheduler jobs, before they became the scheduler
# service's `signup_inactivity` and `signup_channel_delete` timers. Nothing arms a job under
# them; the closing of a window and the switching off of signup still cancel by them.
_INACTIVITY_JOB_PREFIX = "wizard_inactivity"
_CHANNEL_DELETE_JOB_PREFIX = "wizard_channel_delete"


def inactivity_job_id(discord_user_id: str) -> str:
    """A wizard's inactivity job, named by its account: one league, one wizard per account."""
    return f"{_INACTIVITY_JOB_PREFIX}_{discord_user_id}"


def channel_delete_job_id(discord_user_id: str) -> str:
    """A held signup channel's deletion job, named by the account it belongs to."""
    return f"{_CHANNEL_DELETE_JOB_PREFIX}_{discord_user_id}"


#: What a button press is told where the wizard it belongs to is gone, and where the step it
#: answers has been answered.
_NO_WIZARD = "Wizard session not found."
_STEP_ANSWERED = "That step has already been answered."
_TEAM_PICKED = "That team has already been picked."


def _wizard_gone_or_answered(wizard: SignupWizardRecord | None) -> str:
    """Why a button press on a step that is not the wizard's current one did nothing."""
    return _NO_WIZARD if wizard is None else _STEP_ANSWERED


#: The wizard's questions, in the order a driver is asked them.
QUESTION_ORDER: tuple[WizardState, ...] = (
    WizardState.COLLECTING_NATIONALITY,
    WizardState.COLLECTING_PLATFORM,
    WizardState.COLLECTING_PLATFORM_ID,
    WizardState.COLLECTING_AVAILABILITY,
    WizardState.COLLECTING_DRIVER_TYPE,
    WizardState.COLLECTING_PREFERRED_TEAMS,
    WizardState.COLLECTING_PREFERRED_TEAMMATE,
    WizardState.COLLECTING_LAP_TIME,
    WizardState.COLLECTING_NOTES,
)


def is_reserve(driver_type: str | None) -> bool:
    """Whether *driver_type* is a reserve's, who is never asked for preferred teams."""
    return driver_type == "Reserve Driver"


def is_asked(state: WizardState, snapshot: ConfigSnapshot, draft: Mapping[str, Any]) -> bool:
    """Whether a driver with the answers *draft* is asked the question *state* under *snapshot*:
    nationality only where required, no preferred teams for a reserve, lap times only where the
    window has tracks (whichever of them the wizard stands at)."""
    if state is WizardState.COLLECTING_NATIONALITY:
        return snapshot.nationality_required
    if state is WizardState.COLLECTING_PREFERRED_TEAMS:
        return not is_reserve(draft.get("driver_type"))
    if state is WizardState.COLLECTING_LAP_TIME:
        return bool(snapshot.selected_track_ids)
    return True


def step_number(state: WizardState, snapshot: ConfigSnapshot, draft: Mapping[str, Any]) -> int:
    """The number the question *state* is headed with: one more than the questions before it
    that this driver is asked. A skipped question takes no number, so the team picks share one
    and the tracks' lap times share one. It reads only the answers to earlier questions, so no
    number shown is overtaken by a later answer."""
    earlier = QUESTION_ORDER[:QUESTION_ORDER.index(state)]
    return 1 + sum(is_asked(question, snapshot, draft) for question in earlier)


def question_heading(
    state: WizardState, snapshot: ConfigSnapshot, draft: Mapping[str, Any], title: str
) -> str:
    """The heading of the question *state*: its step number and *title*, or *title* alone where
    the draft is a correction's, which asks one question again, and a second only where the
    answer to that one calls for it (a reserve corrected to full-time)."""
    if draft.get("_is_correction"):
        return f"**{title}**"
    return f"**Step {step_number(state, snapshot, draft)} — {title}**"


def build_step_view(
    queue: "ChangeQueue",
    state: WizardState,
    discord_user_id: str,
    team_names: list[str] | None = None,
    *,
    signup: "SignupModuleService",
    config: "ConfigService",
    drivers: "DriverService",
    fake: bool = False,
    slots: "Sequence[AvailabilitySlot]" = (),
) -> discord.ui.View:
    """The view that answers the wizard's question at *state*, for the driver *discord_user_id*,
    handed the change queue, *signup*, the signup service it finds the wizard through, and
    *config* and *drivers*, with which it judges who may answer (`may_answer`). *fake* says the
    driver is a fake driver, whose teammate is typed rather than picked. *slots* are the time
    slots the availability question's menu lists."""
    from leaguebot.signup.services.signup_views import (  # lazy import — avoid circular
        WithdrawButtonView,
        PlatformButtonView,
        PickAvailabilityView,
        DriverTypeButtonView,
        PreferredTeamsButtonView,
        NoPreferenceTeammateView,
        PickTeammateView,
        NoNotesButtonView,
    )
    handed: dict[str, Any] = {"signup": signup, "config": config, "drivers": drivers}
    if state == WizardState.COLLECTING_PLATFORM:
        return PlatformButtonView(discord_user_id, queue, **handed)
    if state == WizardState.COLLECTING_AVAILABILITY:
        return PickAvailabilityView(discord_user_id, queue, slots=slots, **handed)
    if state == WizardState.COLLECTING_DRIVER_TYPE:
        return DriverTypeButtonView(discord_user_id, queue, **handed)
    if state == WizardState.COLLECTING_PREFERRED_TEAMS:
        return PreferredTeamsButtonView(discord_user_id, queue, team_names or [], **handed)
    if state == WizardState.COLLECTING_PREFERRED_TEAMMATE:
        teammate = NoPreferenceTeammateView if fake else PickTeammateView
        return teammate(discord_user_id, queue, **handed)
    if state == WizardState.COLLECTING_NOTES:
        return NoNotesButtonView(discord_user_id, queue, signup=signup, config=config, drivers=drivers)
    return WithdrawButtonView(discord_user_id, queue, signup=signup, config=config, drivers=drivers)


# ---------------------------------------------------------------------------
# WizardService
# ---------------------------------------------------------------------------


#: The answer a manager may ask a driver to correct, by the key the review's buttons carry, and
#: the wizard step that re-collects it. `wizard_answers.submit_change`'s `commit` reads it
#: backwards to name what was corrected.
_CORRECTION_PARAMETER_STATES: dict[str, WizardState] = {
    "nationality":          WizardState.COLLECTING_NATIONALITY,
    "platform":             WizardState.COLLECTING_PLATFORM,
    "platform_id":          WizardState.COLLECTING_PLATFORM_ID,
    "availability":         WizardState.COLLECTING_AVAILABILITY,
    "driver_type":          WizardState.COLLECTING_DRIVER_TYPE,
    "preferred_teams":      WizardState.COLLECTING_PREFERRED_TEAMS,
    "preferred_teammate":   WizardState.COLLECTING_PREFERRED_TEAMMATE,
    "lap_times":            WizardState.COLLECTING_LAP_TIME,
    "notes":                WizardState.COLLECTING_NOTES,
}

#: Each correctable answer by the label its review button shows, which the log names it by:
#: "Correction submitted: Lap Times". The cog's `CorrectionParameterView._PARAMETERS` carries the
#: same labels, and its choice line, "Correction requested: Lap Times", writes them the same way.
_CORRECTION_LABELS: dict[str, str] = {
    "nationality":          "Nationality",
    "platform":             "Platform",
    "platform_id":          "Platform ID",
    "availability":         "Availability",
    "driver_type":          "Driver Type",
    "preferred_teams":      "Preferred Teams",
    "preferred_teammate":   "Preferred Teammate",
    "lap_times":            "Lap Times",
    "notes":                "Notes",
}

class WizardService:
    """What the wizard's changes and signup's message listener reach of the signup wizard.

    Dependency wiring: the service is given the signup module service in its constructor. It is
    complete once built, so a message typed in a signup channel while ``start_up`` is still
    recovering finds it already there (#228).
    """

    def __init__(self, signup_module_service: "SignupModuleService") -> None:
        # Handed the signup module service it reads wizards through, rather than looking it up on
        # the bot.
        self._signup = signup_module_service

    # ------------------------------------------------------------------
    # Channel helpers
    # ------------------------------------------------------------------

    @staticmethod
    @posts_in_a_job
    async def _create_wizard_channel(
        guild: discord.Guild,
        member: discord.Member | None,
        signup_channel_id: int | None,
        manager_role_id: int | None,
        league_admin_role_id: int | None = None,
        *,
        name: str | None = None,
    ) -> discord.TextChannel:
        """Create a private ``<username>-signup`` channel for the driver.

        A fake driver has no *member*: it is given its test name as *name*, the channel is named
        from it, and no overwrite is made for it, the staff roles alone seeing the channel.

        Visible to the driver, the bot, and both tiers of the league. The admin review panel
        is posted into this channel, so a league admin who does not also hold the manager
        role would otherwise be unable to see the signup they are entitled to approve
        (issue #116).
        """
        called = name if member is None else member.name
        safe_name = re.sub(r"[^a-z0-9_-]", "-", (called or "").lower())
        channel_name = f"{safe_name}-signup"

        overwrites: dict[Any, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
        }
        if member is not None:
            overwrites[member] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        overwrites[guild.me] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        for role_id in (manager_role_id, league_admin_role_id):
            if not role_id:
                continue
            role = guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True
                )

        category = None
        if signup_channel_id:
            signup_ch = guild.get_channel(signup_channel_id)
            if signup_ch and isinstance(signup_ch, discord.TextChannel):
                category = signup_ch.category

        channel = await guild.create_text_channel(
            channel_name,
            overwrites=overwrites,
            category=category,
            reason=f"Signup wizard for {member if member is not None else called}",
        )
        return channel

    @staticmethod
    async def _revoke_driver_write(
        channel: discord.TextChannel,
        member: discord.Member,
    ) -> None:
        """Revoke driver's send_messages permission (channel hold)."""
        await channel.set_permissions(
            member,
            view_channel=True,
            send_messages=False,
            reason="Signup wizard channel hold",
        )


    async def get_wizard_by_channel(
        self, channel_id: int
    ):  # -> SignupWizardRecord | None
        """Look up an active wizard record by channel ID.

        Thin delegation to signup_module_service; exposed here so cogs only
        need a reference to wizard_service.
        """
        return await self._signup.get_wizard_by_channel(channel_id)

    # ------------------------------------------------------------------
    # Validation helpers (implemented in T020–T021)
    # ------------------------------------------------------------------

    @staticmethod
    def _normalise_lap_time(raw: str) -> str | None:
        """A lap time in the one form the bot reads times in, ``M:SS.mmm``, or None (#362).

        Strict, as the results paste is, by the shared parser: always a dot and exactly three
        digits after it. `1:23:456` and `1:23.4` were once read here and guessed at; they are
        refused, and the driver asked again, as the prompt has always shown `1:23.456`.
        """
        ms = parse_time(raw)
        return None if ms is None else render_lap_time(ms)

    @staticmethod
    def _validate_nationality(raw: str) -> str | None:
        """Accept nationality adjective, country name, or 'other'; return canonical Title-Case string."""
        return parse_nationality(raw)

    #: The wizard steps answered by pressing a button or picking from a menu, where typing is not
    #: an answer. A fake driver types its teammate all the same: the set only moves a member's
    #: typing, and a fake driver is no member.
    _BUTTON_ONLY_STATES = frozenset({
        WizardState.COLLECTING_PLATFORM,
        WizardState.COLLECTING_AVAILABILITY,
        WizardState.COLLECTING_DRIVER_TYPE,
        WizardState.COLLECTING_PREFERRED_TEAMS,
        WizardState.COLLECTING_PREFERRED_TEAMMATE,
    })

    # ------------------------------------------------------------------
    # Prompt builder helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _prompt_for_state(
        state: WizardState,
        snapshot,  # ConfigSnapshot
        wizard: SignupWizardRecord | None = None,
        track_name_map: dict[str, str] | None = None,
        *,
        fake: bool = False,
    ) -> str:
        draft = wizard.draft_answers if wizard else {}

        def heading(title: str) -> str:
            return question_heading(state, snapshot, draft, title) + "\n"

        if state == WizardState.COLLECTING_NATIONALITY:
            return (
                heading("Nationality") +
                "Enter your nationality (e.g. `British`) or country name (e.g. `United Kingdom`), or type `other`."
            )
        if state == WizardState.COLLECTING_PLATFORM:
            return heading("Platform") + "Select your platform using the buttons below."
        if state == WizardState.COLLECTING_PLATFORM_ID:
            return heading("Platform ID") + "Enter your platform username / gamertag."
        if state == WizardState.COLLECTING_AVAILABILITY:
            return (
                heading("Availability") +
                "Pick every time slot you can attend from the menu below."
            )
        if state == WizardState.COLLECTING_DRIVER_TYPE:
            return heading("Driver Type") + "Select your driver type using the buttons below."
        if state == WizardState.COLLECTING_PREFERRED_TEAMS:
            return (
                heading("1st Preferred Team") +
                "Select your 1st preferred team, or press **No Preference** to skip."
            )
        if state == WizardState.COLLECTING_PREFERRED_TEAMMATE:
            how = (
                "Enter your preferred teammate's username" if fake
                else "Pick your preferred teammate from the server's members"
            )
            return heading("Preferred Teammate") + f"{how}, or press **No Preference**."
        if state == WizardState.COLLECTING_LAP_TIME:
            idx = wizard.current_lap_track_index if wizard else 0
            if snapshot.selected_track_ids and idx < len(snapshot.selected_track_ids):
                track_id = snapshot.selected_track_ids[idx]
                track_name = (track_name_map or {}).get(track_id, track_id)
                label = time_type_label(snapshot.time_type)
                img_note = " **(attach screenshot)**" if snapshot.time_image_required else ""
                total = len(snapshot.selected_track_ids)
                return (
                    heading(f"{label} ({idx + 1}/{total}: {track_name})") +
                    f"Enter your time in `M:ss.mmm` format (e.g. `1:23.456`).{img_note}"
                )
        if state == WizardState.COLLECTING_NOTES:
            return (
                heading("Additional Notes") +
                "Press **No Notes** or type any extra notes (max 50 chars)."
            )
        return "Ready for next step."

    # ------------------------------------------------------------------
    # Admin review panel format helper
    # ------------------------------------------------------------------

    @staticmethod
    def _format_review_panel(
        record: SignupRecord,
        slot_labels: dict[str, str] | None = None,
        track_name_map: dict[str, str] | None = None,
        *,
        fake: bool = False,
    ) -> str:
        """The review panel's text for *record*. A fake driver (*fake*) has no account to
        mention, so the panel names it by the name its signup holds and mentions nobody.

        A reserve's preferred teams read "Not collected", as they are never asked for them;
        "No Preference" is a full-time driver's who picked none (#884)."""
        # slot_labels is keyed by durable slot ID ("Mon_19_00"), which is a storage
        # form no league should ever read. An answer with no label is a time that no
        # longer exists, so it is named as such rather than printed raw.
        if record.availability_slot_ids:
            availability_str = ", ".join(
                (slot_labels or {}).get(slot_id, "Unknown slot")
                for slot_id in record.availability_slot_ids
            )
        else:
            availability_str = "None"
        if is_reserve(record.driver_type):
            teams_str = "Not collected"
        else:
            teams_str = ", ".join(record.preferred_teams) or "No Preference"
        lap_lines = (
            "\n".join(
                f"  - {(track_name_map or {}).get(tid, tid)}: `{t}`"
                for tid, t in record.lap_times.items()
            )
            if record.lap_times else "  (none required)"
        )

        # The channel is the driver's and the league managers', so each name the driver gave is
        # shown as written (core, "The record of what changed").
        def written(name: str | None) -> str:
            return as_written(name) if name else "None"

        username = written(record.discord_username)
        driver = username if fake else f"<@{record.discord_user_id}> ({username})"
        teammate = (
            as_written(record.preferred_teammate)
            if record.preferred_teammate else "No Preference"
        )
        return (
            "**📋 Signup Review**\n"
            f"**Driver:** {driver}\n"
            f"**Display name:** {written(record.server_display_name)}\n"
            f"**Nationality:** {record.nationality or 'Not collected'}\n"
            f"**Platform:** {record.platform}\n"
            f"**Platform ID:** {written(record.platform_id)}\n"
            f"**Availability:** {availability_str}\n"
            f"**Driver type:** {record.driver_type}\n"
            f"**Preferred teams:** {teams_str}\n"
            f"**Preferred teammate:** {teammate}\n"
            f"**Lap times:**\n{lap_lines}\n"
            f"**Notes:** {record.notes or 'None'}\n"
            "\nPlease wait for an admin to validate your signup.\n"
        )
