"""The views a signup's jobs post and the buttons they carry, beside the jobs that post them.

The sign-up button, the wizard's question buttons and menus, the withdrawal button, and
the admin review's Approve / Request Changes / Reject and correction buttons live here, with the
helpers and the state they use, so a signup job imports no cog (docs/design/architecture.md, "How
modules and core fit together"). The cogs register them and the wizard posts them.

The heavy state-machine logic is delegated to WizardService.

T016: SignupButtonView; T027: WithdrawButtonView and the question buttons; T031: AdminReviewView
(Approve, Request Changes, Reject); T035: CorrectionParameterView (one button per collectable
parameter).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection, Sequence
from typing import TYPE_CHECKING

import discord

from leaguebot.framework.models.change import ChangeOrigin
from leaguebot.core.models.driver_profile import DriverState
from leaguebot.core.utils.channel_guard import is_league_admin, is_league_manager
from leaguebot.framework.utils.background import start_background
from leaguebot.framework.utils.interaction_errors import report_failure
from leaguebot.framework.utils.league_bot import LeagueBot, bot_of
from leaguebot.signup.services.driver_naming import fake_name_of
from leaguebot.framework.utils.league_server import (
    CallbackButton,
    Handler,
    LeagueView,
    channel_id_of,
    guild_of,
)
from leaguebot.framework.utils.log_lines import record_abandoned, refuse
from leaguebot.framework.utils.member_names import interaction_member
from leaguebot.utils.messages import as_written

if TYPE_CHECKING:
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.core.services.drivers.driver_service import DriverService
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.signup.models.signup_module import AvailabilitySlot, ReviewPanelRecord
    from leaguebot.signup.services.signup_module_service import SignupModuleService

log = logging.getLogger(__name__)

#: The `custom_id` of the Cancel Signup button the first question carries.
WITHDRAW_ID = "withdraw_button"
#: What the `custom_id` of every other button or menu of a question begins with, one prefix a
#: question: the platform's, the availability's, the driver type's, the teams', the teammate's and
#: the notes'. Each question's buttons and menu, its Cancel Signup among them, build their ids from
#: its prefix, so none can leave the set a closing takes down. The ids are what a restart
#: re-registers the views by and are never changed.
PLATFORM_PREFIX, DRIVER_TYPE_PREFIX, TEAMS_PREFIX = "plat_", "dtype_", "pteam_"
AVAILABILITY_PREFIX, TEAMMATE_PREFIX, NOTES_PREFIX = "avail_", "tmmate_", "no_notes_"
QUESTION_PREFIXES = (
    PLATFORM_PREFIX, AVAILABILITY_PREFIX, DRIVER_TYPE_PREFIX, TEAMS_PREFIX, TEAMMATE_PREFIX,
    NOTES_PREFIX,
)
#: The `custom_id` of the one answer button the teammate question and the notes question carry,
#: No Preference and No Notes.
TEAMMATE_NO_PREFERENCE_ID = f"{TEAMMATE_PREFIX}nopref"
NO_NOTES_ID = f"{NOTES_PREFIX}button"
#: The `custom_id` of the teammate question's member menu, and the placeholder it shows, by which
#: the log channel names it.
TEAMMATE_PICK_ID = f"{TEAMMATE_PREFIX}pick"
_PICK_PLACEHOLDER = "Pick a member"
#: The `custom_id` of the availability question's menu of time slots, and the placeholder it
#: shows, by which the log channel names it.
AVAILABILITY_PICK_ID = f"{AVAILABILITY_PREFIX}pick"
_SLOTS_PLACEHOLDER = "Pick your time slots"
#: The `custom_id` of the review panel's three buttons.
APPROVE_ID, REQUEST_CHANGES_ID, REJECT_ID = "admin_approve", "admin_request_changes", "admin_reject"
REVIEW_IDS = frozenset({APPROVE_ID, REQUEST_CHANGES_ID, REJECT_ID})
#: What the `custom_id` of each field a correction offers begins with, the field's key following.
CORRECTION_PREFIX = "correct_"


def is_review_button(custom_id: str | None) -> bool:
    """Whether *custom_id* is that of a button of a review: the review panel's, or one of a
    correction's field choices. Both are replaced when a fresh panel is posted, and the one
    place they are told apart from a question's buttons."""
    return custom_id is not None and (
        custom_id in REVIEW_IDS or custom_id.startswith(CORRECTION_PREFIX)
    )


def is_signup_channel_button(custom_id: str | None) -> bool:
    """Whether *custom_id* is that of a button or menu the bot posts in a driver's signup channel
    to collect, review or correct a signup: any button or menu of a question, the review panel's,
    or one of a correction's field choices. The Sign Up button, which stands in the signup channel
    proper, is not one. This is the one place those ids are told apart from the rest: a signup's
    closing takes down every button it names."""
    return custom_id is not None and (
        custom_id == WITHDRAW_ID or custom_id.startswith(QUESTION_PREFIXES)
        or is_review_button(custom_id)
    )


#: What a press on a review panel that a fresh one has replaced is told, and the log channel's
#: line gives as its reason. A replaced panel normally has no buttons left; this is for the one
#: whose buttons Discord would not take off.
SUPERSEDED = "This review panel has been replaced by a newer one below. Nothing was changed."


def panel_superseded(
    pressed_message_id: object, pressed_channel_id: object, panel: ReviewPanelRecord
) -> bool:
    """Whether a press on the message *pressed_message_id*, in the channel *pressed_channel_id*,
    is a press on a review panel that the driver's wizard row, as *panel*, has replaced: the
    message is not the one the row records as the latest panel's, or the channel is not the one
    it records as the signup's (a new signup has taken the row over, and the panel left in the
    old channel is of a signup that has ended). Each is judged only where both sides are known:
    a press whose message or channel carries no id, or a row that records none, is not refused
    on that ground."""
    if (
        isinstance(pressed_channel_id, int) and panel.signup_channel_id is not None
        and pressed_channel_id != panel.signup_channel_id
    ):
        return True
    return (
        isinstance(pressed_message_id, int) and panel.review_panel_message_id is not None
        and pressed_message_id != panel.review_panel_message_id
    )


def pressed_panel_id(interaction: discord.Interaction) -> int | None:
    """The id of the message whose button *interaction* pressed, or None where it carries none:
    what an asked change keeps, so that its check can judge the panel as it comes up to run."""
    pressed = getattr(interaction.message, "id", None)
    return pressed if isinstance(pressed, int) else None


def pressed_panel_channel(interaction: discord.Interaction) -> int | None:
    """The id of the channel whose message *interaction* pressed a button on, or None where it
    carries none: kept beside `pressed_panel_id` for the same reason."""
    channel_id = getattr(interaction, "channel_id", None)
    return channel_id if isinstance(channel_id, int) else None

# Maps (channel_id, admin_user_id) → pending action context.
# Used to capture the admin's reason message before executing the action.
#
# **A pending reason lapses after five minutes** (`_REASON_LAPSE_SECONDS`), and nothing is done:
# the manager is told, one lapse line is written, and the signup is left as it is: awaiting review,
# or, where it moved on while the manager did not type, said to have moved on (the lapse re-reads
# the driver's state through the review view's driver service). The lapse is a task started through `start_background` and kept in the entry under "lapse" — never a
# bare `create_task`, whose reference the loop does not hold, and never an APScheduler job, which
# would outlive a restart that drops the entry. A fault in it is logged and written to the log
# channel as one line, through the router's `post_log`. It acts only while its own entry is the
# one pending, so a later press that has put another in its place is left to its own five minutes;
# a reason that arrives takes the entry and cancels the task. A restart drops a pending reason unrecorded: the store is in
# memory, and the press that began it has been logged. `clear_pending_reasons` drops every entry
# and cancels every lapse, so a pack or a factory reset leaves none to fire into a changed league.
_PENDING_REASONS: dict[tuple[int, int], dict] = {}

#: How long a manager has to type the reason after pressing Reject or Request Changes.
_REASON_LAPSE_SECONDS = 5 * 60

#: The button that parks each pending action, as the log channel names it.
_BUTTON_OF = {"reject": "Reject", "request_changes": "Request Changes"}

#: What did not happen, said where a pending reason lapses or arrives too late.
_NOTHING_DONE = {"reject": "Nothing was rejected", "request_changes": "No changes were requested"}


def reason_pending_for(discord_user_id: str | int) -> str | None:
    """The button ("Reject" or "Request Changes", as the log channel names it) whose reason a
    manager still has to type for the driver *discord_user_id*, or None where no manager awaits one.

    Read from memory, so it is for the commands that ask, never for a queued change's check, which
    reads the database and the queue alone; and it knows nothing of a restart, which drops every
    pending reason.
    """
    for entry in _PENDING_REASONS.values():
        if str(entry["discord_user_id"]) == str(discord_user_id):
            return _BUTTON_OF[entry["action"]]
    return None


def clear_pending_reasons() -> None:
    """Drop every pending reason and cancel its five-minute lapse, so none fires after.

    Signed up by the builder to the bot's hook for the in-memory clear (`/bot pack`,
    `/bot factory-reset`).
    """
    for entry in _PENDING_REASONS.values():
        lapse = entry.get("lapse")
        if lapse is not None:
            lapse.cancel()
    _PENDING_REASONS.clear()


async def _lapse_pending_reason(key: tuple[int, int], entry: dict, drivers: "DriverService") -> None:
    """After `_REASON_LAPSE_SECONDS`, end the pending *entry* unanswered: tell the manager, record
    the lapse naming them, and leave the signup as it is.

    The driver's state is read again, through *drivers* (the review view's driver service, never
    the bot), when the five minutes run out: where the signup still awaits review the manager is
    told so and may press again; where it has moved on (the driver withdrew, another manager
    decided, a cancellation) they are told that, never that it still awaits review.

    Acts only while *entry* is still the one pending under *key*: a reason that arrived has
    taken it, and a later press has replaced it.
    """
    await asyncio.sleep(_REASON_LAPSE_SECONDS)
    if _PENDING_REASONS.get(key) is not entry:
        return
    del _PENDING_REASONS[key]
    interaction: discord.Interaction = entry["interaction"]
    followup: discord.Webhook = entry["followup"]
    label = _BUTTON_OF[entry["action"]]
    nothing_done = _NOTHING_DONE[entry["action"]]
    profile = await drivers.get_profile(str(entry["discord_user_id"]))
    if profile is not None and profile.current_state == DriverState.PENDING_ADMIN_APPROVAL:
        left = "the signup still awaits review"
        detail = f"{nothing_done}; {left}. Press {label} again to give a reason."
    else:
        left = f"the signup has moved on since you pressed {label}"
        detail = f"{nothing_done}; {left}."
    try:
        await followup.send(
            f"⌛ No reason arrived within five minutes. {nothing_done}; {left}.",
            ephemeral=True,
        )
    except discord.HTTPException:
        log.warning("could not tell the manager that their %s reason lapsed", label, exc_info=True)
    await record_abandoned(
        bot_of(interaction),
        entry["actor"],
        what=f"the “{label}” button of {await _review_owner(interaction, entry['discord_user_id'])} signup review",
        lapsed=True,
        detail=detail,
    )


async def _review_owner(interaction: discord.Interaction, owner_id: str | None) -> str:
    """Whose signup review a button sits on, as the log channel names it: "`Alex`'s", by the display
    name the league's server gives them, or their mention where the name is not to be had; a fake
    driver's test name, whose account is no member's. Nobody (a panel whose driver cannot be
    found) is "a"."""
    if owner_id is None:
        return "a"
    fake = await fake_name_of(bot_of(interaction).db_path, owner_id)
    if fake is not None:
        return f"{as_written(fake)}'s"
    guild = interaction.guild
    member = guild.get_member(int(owner_id)) if guild is not None else None
    name = getattr(member, "display_name", None)
    return f"{as_written(name) if isinstance(name, str) else f'<@{owner_id}>'}'s"


async def _review_button(interaction: discord.Interaction, owner_id: str | None, label: str) -> str:
    """A button of a signup review, as the log channel names it: "the “Approve” button of `Alex`'s
    signup review"."""
    return f"the “{label}” button of {await _review_owner(interaction, owner_id)} signup review"


async def take_reason(
    bot: LeagueBot, message: discord.Message, *, queue: ChangeQueue
) -> None:
    """What the review cog does with a message in a channel where a manager may owe a reason.

    Where this manager has a pending reason in this channel (`_PENDING_REASONS`), the message is
    it: the lapse is cancelled and the reason is asked of the change queue as the manager's
    `signup.end` (Reject) or `signup.request_changes`, through the press's stored interaction;
    the message is deleted by that change's own jobs, not at once. Where the press is refused (the
    signup has moved on) or is already in hand, a change of its own on the driver's lane takes the
    message down, since the change that would have done so was never asked.

    The reason completes the change the press asked for, so it counts as the button's own work: a
    fault in the queue is reported through the press's stored interaction (`report_failure`) — the
    manager is told, one failure line is written. A fault that escaped would reach the bot's event
    handler (`on_event_error`), which writes a line to the log channel but does not tell the
    manager, so the catch stays. It wraps only that call, hands the error over and returns
    (architecture.md, "Errors and failures"). A signup that has moved on since the press is a
    refusal, not a fault.
    """
    # The kinds are the changes' own, and those modules import this one.
    from leaguebot.signup.services.closing_steps import REASON_KIND
    from leaguebot.signup.services.review_changes import REQUEST
    from leaguebot.signup.services.wizard_changes import END, REJECTED

    key = (message.channel.id, message.author.id)
    pending = _PENDING_REASONS.pop(key, None)
    if pending is None:
        return
    lapse = pending.get("lapse")
    if lapse is not None:
        lapse.cancel()

    reason = message.content.strip() or "No specific reason given."

    action = pending["action"]
    interaction: discord.Interaction = pending["interaction"]
    what = await _review_button(interaction, pending["discord_user_id"], _BUTTON_OF[action])
    actor = pending["actor"]
    if action == "reject":
        kind = END
        payload = {
            "user_id": pending["discord_user_id"], "reason": REJECTED,
            "actor_id": actor.id, "actor_name": actor.display_name,
            "text": reason, "reason_message_id": message.id,
            "reason_channel_id": message.channel.id,
            "panel_message_id": pressed_panel_id(interaction),
            "panel_channel_id": pressed_panel_channel(interaction),
        }
    elif action == "request_changes":
        kind = REQUEST
        payload = {
            "user_id": pending["discord_user_id"],
            "actor_id": actor.id, "actor_name": actor.display_name,
            "text": reason, "reason_message_id": message.id,
            "reason_channel_id": message.channel.id,
            "panel_message_id": pressed_panel_id(interaction),
            "panel_channel_id": pressed_panel_channel(interaction),
        }
    else:
        return
    try:
        asked = await queue.ask(
            kind, payload, interaction=interaction, actor=actor, what=what,
        )
        if asked is None:
            await queue.ask(
                REASON_KIND, {"channel_id": message.channel.id, "message_id": message.id},
                what="taking down a manager's reason", origin=ChangeOrigin.BOT,
            )
    except Exception as error:  # noqa: BLE001 — handed to report_failure, which tells the manager
        await report_failure(interaction, error, what=what)


async def _refuse_review_button(
    interaction: discord.Interaction, owner_id: str | None, label: str, reply: str
) -> None:
    """Turn a press on a signup review's button away with *reply*, and record it.

    The line names the button and whose review it sits on, "the “Approve” button of `Alex`'s signup
    review", and the member who pressed it (`refuse`). *owner_id* is the signup's driver, None
    where it is not known.
    """
    await refuse(
        interaction,
        reply,
        what=await _review_button(interaction, owner_id, label),
    )


async def _may_review_signup(interaction: discord.Interaction, config: "ConfigService") -> bool:
    """Whether the presser holds the league manager tier, or better, as *config*, the
    configuration service the view was handed, reads the tiers.

    This panel is posted publicly into the driver's own signup channel, which the driver
    themselves can read, so this check is the only thing standing between a driver and
    approving their own signup. It is not a formality.

    It used to admit Discord's Manage Guild permission, a level the two-tier model has no
    room for, and it read the manager role by hand. Both are now one question asked of
    `is_league_manager`, so the button and the commands agree by construction rather than by
    two implementations happening to match.

    **A fault reading the configuration is not caught here.** It reaches the press's own handler
    (`LeagueView.on_error`, which tells the member and records the failure), so the press fails
    and nothing is granted: the fault is never read as a refusal, which would hide it behind
    "Insufficient permissions", and never as a grant, which would let anyone act on a review.
    """
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return False
    server_cfg = await config.get_server_config()
    if server_cfg is None:
        return False
    return is_league_manager(server_cfg, interaction.user)


class AdminReviewView(LeagueView):
    """Approve / Request Changes / Reject buttons for admin signup review (T031).

    Restricted to the league manager tier — the manager role, or the league admin role.
    First action wins; subsequent interactions receive an ephemeral error.
    FR-039, A-004.
    """

    def __init__(
        self,
        discord_user_id: str | None = None,
        *,
        change_queue: ChangeQueue | None = None,
        signup: "SignupModuleService",
        drivers: "DriverService",
        config: "ConfigService",
        router: "OutputRouter",
    ) -> None:
        super().__init__(timeout=None)
        self._discord_user_id = discord_user_id
        # Handed the change queue and the services it reads when it is built, by whoever posts or
        # registers the panel: the signup service it finds the channel's driver through, the driver
        # service it reads their state from, the configuration service whose tiers judge the
        # presser, and the output router that writes its lines to the log channel.
        self._queue = change_queue
        self._signup = signup
        self._drivers = drivers
        self._config = config
        self._router = router

    async def _resolve(self, interaction: discord.Interaction) -> str | None:
        """Return the driver's account, resolving it from the channel when not stored."""
        _user_id = self._discord_user_id
        if _user_id is None:
            wizard = await self._signup.get_wizard_by_channel(channel_id_of(interaction))
            _user_id = wizard.discord_user_id if wizard else None
        return _user_id

    async def _guard(self, interaction: discord.Interaction, label: str):
        """Check permissions and race-condition guard.  Returns (True, user_id) to proceed.

        A press on a panel the driver's wizard row does not record as the latest, or in a
        channel it does not record as the signup's, is refused as replaced, where both are known
        (`panel_superseded`). Each refusal is answered to the presser and recorded in the log
        channel (`refuse`), as the button *label* of the signup review it sits on.
        """
        if not await _may_review_signup(interaction, self._config):
            await _refuse_review_button(
                interaction, self._discord_user_id, label, "⛔ Insufficient permissions."
            )
            return False, None
        _user_id = await self._resolve(interaction)
        if _user_id is None:
            await _refuse_review_button(
                interaction, None, label, "⛔ Could not identify driver for this signup."
            )
            return False, None
        # Race-condition guard: driver must still be in PENDING_ADMIN_APPROVAL
        profile = await self._drivers.get_profile(_user_id)
        if profile is None or profile.current_state != DriverState.PENDING_ADMIN_APPROVAL:
            await _refuse_review_button(
                interaction, _user_id, label, "⛔ This signup has already been actioned."
            )
            return False, None
        # A fresh panel replaced the one pressed, whose buttons Discord would not take off.
        if panel_superseded(
            pressed_panel_id(interaction), pressed_panel_channel(interaction),
            await self._signup.get_review_panel(_user_id),
        ):
            await _refuse_review_button(interaction, _user_id, label, f"⛔ {SUPERSEDED}")
            return False, None
        return True, _user_id

    @discord.ui.button(label="Approve", style=discord.ButtonStyle.success, custom_id=APPROVE_ID)
    async def approve_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        ok, _user_id = await self._guard(interaction, "Approve")
        if not ok:
            return
        if self._queue is None:
            raise RuntimeError("a signup review panel was built with no change queue to ask")
        # Acknowledged privately and updated with what became of it; the state it was pressed in
        # is judged again, by the change's check, when the queue reaches it.
        await self._queue.ask(
            "signup.approve",
            {
                "user_id": _user_id, "actor_name": interaction.user.display_name,
                "panel_message_id": pressed_panel_id(interaction),
                "panel_channel_id": pressed_panel_channel(interaction),
            },
            interaction=interaction,
            what=await _review_button(interaction, _user_id, "Approve"),
        )

    async def _ask_for_reason(
        self,
        interaction: discord.Interaction,
        user_id: str,
        label: str,
        action: str,
        prompt: str,
    ) -> None:
        """Park the press, which the manager's next message in this channel completes, and say so.

        The entry keeps the press's own interaction, through which the reason step answers the
        manager and records what became of it, and the press is written to the log channel
        ("`Manager` (<@id>) | the “Reject” button of `Alex`'s signup review | Asked for a reason").
        The reason lapses after five minutes (`_PENDING_REASONS`).
        """
        await interaction.response.defer(ephemeral=True)
        key = (channel_id_of(interaction), interaction.user.id)
        entry: dict = {
            "action": action,
            "discord_user_id": user_id,
            "actor": interaction.user,
            "guild": interaction.guild,
            "interaction": interaction,
            "followup": interaction.followup,
        }
        _PENDING_REASONS[key] = entry
        await interaction.followup.send(prompt, ephemeral=True)
        await self._router.post_log(
            f"{interaction_member(interaction)} | "
            f"the “{label}” button of {await _review_owner(interaction, user_id)} signup review | "
            "Asked for a reason"
        )
        # Started last, so the lapse's line can never come before the press's own.
        if _PENDING_REASONS.get(key) is entry:
            entry["lapse"] = start_background(
                _lapse_pending_reason(key, entry, self._drivers),
                name="signup reason lapse",
                report=self._router.post_log,
            )

    @discord.ui.button(
        label="Request Changes", style=discord.ButtonStyle.secondary, custom_id=REQUEST_CHANGES_ID,
    )
    async def request_changes_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        ok, _user_id = await self._guard(interaction, "Request Changes")
        if not ok:
            return
        await self._ask_for_reason(
            interaction, _user_id, "Request Changes", "request_changes",
            "Please type the reason for requesting changes in this channel. "
            "Your message will be automatically deleted.",
        )

    @discord.ui.button(label="Reject", style=discord.ButtonStyle.danger, custom_id=REJECT_ID)
    async def reject_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        ok, _user_id = await self._guard(interaction, "Reject")
        if not ok:
            return
        await self._ask_for_reason(
            interaction, _user_id, "Reject", "reject",
            "Please type the reason for rejecting this signup in this channel. "
            "Your message will be automatically deleted.",
        )


class CorrectionParameterView(LeagueView):
    """One button per collectable wizard parameter; admin selects which to re-collect (T035).

    Restricted to the league manager tier or above, through `_may_review_signup`. Handed the
    change queue when it is built, a press asks `signup.correction.choose` of it with the time it
    was pressed, acknowledged privately and updated with what became of it; the five minutes a
    manager has to choose are judged against that time by the change's check, so a choice pressed
    in time counts though the queue reaches it later. FR-042.

    *offered* names the fields to offer, by stored key: a correction offers only the questions
    the driver's signup asked, so Nationality is left out where the configuration it started
    under did not ask it, Lap Times where its window had no signup tracks (signup spec,
    "Wizard flow", #861), and Preferred Teams where the signup is a reserve's (#884). Left out,
    it offers all nine: the instance registered at start-up to answer presses on panels already
    posted must reach a handler for every one.
    """

    _PARAMETERS = [
        ("Nationality",         "nationality"),
        ("Platform",            "platform"),
        ("Platform ID",         "platform_id"),
        ("Availability",        "availability"),
        ("Driver Type",         "driver_type"),
        ("Preferred Teams",     "preferred_teams"),
        ("Preferred Teammate",  "preferred_teammate"),
        ("Lap Times",           "lap_times"),
        ("Notes",               "notes"),
    ]

    def __init__(
        self,
        discord_user_id: str | None = None,
        *,
        change_queue: ChangeQueue | None = None,
        signup: "SignupModuleService",
        config: "ConfigService",
        offered: Collection[str] | None = None,
    ) -> None:
        super().__init__(timeout=None)  # persistent: the logical timeout is the correction timer's
        self._discord_user_id = discord_user_id
        # Handed the change queue and the services it reads when it is built: the signup service
        # it finds the channel's driver through and the configuration service whose tiers judge
        # the presser.
        self._queue = change_queue
        self._signup = signup
        self._config = config

        for label, param_key in self._PARAMETERS:
            if offered is not None and param_key not in offered:
                continue

            def make_callback(p: str, label: str) -> Handler:
                async def callback(inter: discord.Interaction) -> None:
                    _user_id = self._discord_user_id
                    if not await _may_review_signup(inter, self._config):
                        await _refuse_review_button(
                            inter, _user_id, label, "⛔ Insufficient permissions."
                        )
                        return
                    if _user_id is None:
                        wizard = await self._signup.get_wizard_by_channel(channel_id_of(inter))
                        _user_id = wizard.discord_user_id if wizard else None
                    if _user_id is None:
                        await _refuse_review_button(
                            inter, None, label, "⛔ Could not identify driver for this correction."
                        )
                        return
                    if self._queue is None:
                        raise RuntimeError(
                            "the correction choices were built with no change queue to ask"
                        )
                    # The request's being open, and the five minutes, are judged by the change's
                    # check at the time of the press and again as the queue reaches it.
                    # The choices' own message, which comes down once a choice is taken.
                    choices_id = getattr(inter.message, "id", None)
                    await self._queue.ask(
                        "signup.correction.choose",
                        {
                            "user_id": _user_id, "parameter": p, "label": label,
                            "pressed_at": inter.created_at.isoformat(),
                            **({"choices_message_id": choices_id}
                               if isinstance(choices_id, int) else {}),
                        },
                        interaction=inter,
                        what=await _review_button(inter, _user_id, label),
                    )
                return callback

            btn = CallbackButton(
                label=label,
                style=discord.ButtonStyle.secondary,
                custom_id=f"{CORRECTION_PREFIX}{param_key}",
                on_press=make_callback(param_key, label),
            )
            self.add_item(btn)


_MAX_TEAM_BUTTONS = 20  # upper bound for pteam_N stub handlers in registration mode


async def _resolve_view_context(
    interaction: discord.Interaction,
    stored_user_id: str | None,
    signup: "SignupModuleService | None",
) -> str | None:
    """Return the account of the driver a persistent-view callback belongs to.

    When the stored value is None (view registered for restart recovery via
    ``bot.add_view``), looks up the wizard by channel ID, through *signup*, the signup service
    the view was handed, to identify the owning driver. None where the channel holds no wizard.
    """
    if stored_user_id is not None:
        return stored_user_id
    wizard = await _signup_of(signup).get_wizard_by_channel(channel_id_of(interaction))
    return wizard.discord_user_id if wizard else None


async def may_answer(
    actor: discord.User | discord.Member,
    owner_id: str,
    *,
    config: "ConfigService | None" = None,
    drivers: "DriverService | None" = None,
) -> bool:
    """Whether *actor* may answer the wizard whose driver is the account *owner_id*: every button
    of the wizard and every message typed in its channel is judged here.

    The driver may. So may a league admin where the driver is a fake driver and the server is in
    test mode, a fake driver having no account to answer from (`config` reads the tiers and the
    test-mode flag, `drivers` says whether the driver is fake: both the wizard's views are handed).
    A real driver's wizard answers nobody else, test mode or not, and a view built with neither
    answers only its driver.
    """
    if str(actor.id) == owner_id:
        return True
    if config is None or drivers is None or not isinstance(actor, discord.Member):
        return False
    server_cfg = await config.get_server_config()
    if server_cfg is None or not server_cfg.test_mode_active:
        return False
    if not is_league_admin(server_cfg, actor):
        return False
    return await drivers.fake_driver_name(owner_id) is not None


class WizardStepView(LeagueView):
    """What every view that answers a wizard's question shares: the driver it is for (None where
    registered at start-up, to be found by its channel), the change queue, and the services its
    presses are judged and its wizard found through."""

    def __init__(
        self,
        discord_user_id: str | None = None,
        queue: ChangeQueue | None = None,
        signup: "SignupModuleService | None" = None,
        *,
        config: "ConfigService | None" = None,
        drivers: "DriverService | None" = None,
    ) -> None:
        super().__init__(timeout=None)
        self._discord_user_id = discord_user_id
        self._queue = queue
        self._signup = signup
        self._config = config
        self._drivers = drivers

    async def _may_answer(self, interaction: discord.Interaction, owner_id: str) -> bool:
        return await may_answer(
            interaction.user, owner_id, config=self._config, drivers=self._drivers
        )


def _signup_of(signup: "SignupModuleService | None") -> "SignupModuleService":
    """The signup service a step view was handed, or a failure naming the view built without it:
    every view the bot posts or registers is handed it, so none is a refusal to the driver."""
    if signup is None:
        raise RuntimeError("a signup step view was built with no signup service to find its wizard through")
    return signup


async def _wizard_owner(
    interaction: discord.Interaction, owner_id: str | None, drivers: "DriverService | None"
) -> str:
    """Whose signup wizard a button sits on, as the log channel names it: "`Alex`'s", by the display
    name the league's server gives them, or their mention where the name is not to be had; a fake
    driver's test name, whose account is no member's and a mention of it reaches nobody, even
    where a league admin pressed. Nobody (a channel whose wizard is gone) is "a"."""
    if owner_id is None:
        return "a"
    fake = None if drivers is None else await drivers.fake_driver_name(owner_id)
    if fake is not None:
        return f"{as_written(fake)}'s"
    name = None
    if str(interaction.user.id) == owner_id:
        name = getattr(interaction.user, "display_name", None)
    else:
        guild = interaction.guild
        member = guild.get_member(int(owner_id)) if guild is not None else None
        name = getattr(member, "display_name", None)
    return f"{as_written(name) if isinstance(name, str) else f'<@{owner_id}>'}'s"


def _pressed_label(interaction: discord.Interaction, fallback: str) -> str:
    """The label of the button that was pressed, read from its own message by its `custom_id`;
    *fallback* where the message does not carry it."""
    data = interaction.data
    custom_id = data.get("custom_id") if isinstance(data, dict) else None
    for row in getattr(interaction.message, "components", None) or []:
        for child in getattr(row, "children", None) or []:
            label = getattr(child, "label", None)
            if custom_id is not None and getattr(child, "custom_id", None) == custom_id and isinstance(label, str):
                return label
    return fallback


async def _refuse_wizard_button(
    interaction: discord.Interaction,
    owner_id: str | None,
    label: str,
    reply: str,
    drivers: "DriverService | None",
    *,
    control: str = "button",
) -> None:
    """Turn a press on a signup wizard's button (or *control*, "menu") away with *reply*, and
    record it.

    The line names the button and whose wizard it sits on, "the “Steam” button of `Alex`'s signup
    wizard", and the member who pressed it (`refuse`). *owner_id* is the wizard's driver, None
    where the channel holds no wizard.
    """
    await refuse(
        interaction,
        reply,
        what=(
            f"the “{label}” {control} of "
            f"{await _wizard_owner(interaction, owner_id, drivers)} signup wizard"
        ),
    )


async def _not_for_you(
    interaction: discord.Interaction, owner_id: str | None, label: str,
    drivers: "DriverService | None", *, control: str = "button",
) -> None:
    """Refuse a use of a button (or *control*, "menu") by somebody who does not own the wizard it
    is on."""
    await _refuse_wizard_button(
        interaction, owner_id, label, f"⛔ This {control} is not for you.", drivers,
        control=control,
    )


async def _withdraw(
    interaction: discord.Interaction, queue: ChangeQueue | None, owner_id: str,
    drivers: "DriverService | None",
) -> None:
    """Ask the queue to end the signup of the driver whose Cancel Signup button *interaction*
    pressed (`signup.end`, withdrawn).

    The press is acknowledged privately and the acknowledgement updated with what became of it.
    Where the signup has already ended, the change's check refuses it and the refusal is recorded,
    naming the button and the driver's signup wizard; a withdrawal is never claimed then. *queue*
    is the change queue the view was handed when it was built, and *drivers* names a fake driver
    whose wizard it is.
    """
    if queue is None:
        raise RuntimeError("a signup view was built with no change queue to ask")
    await queue.ask(
        "signup.end",
        {"user_id": owner_id, "reason": "withdrawn"},
        interaction=interaction,
        what="Withdrawing a signup",
        refusal_what=(
            f"the “Cancel Signup” button of {await _wizard_owner(interaction, owner_id, drivers)} signup wizard"
        ),
    )


async def _answer(
    interaction: discord.Interaction,
    queue: ChangeQueue | None,
    owner_id: str,
    label: str,
    button: str,
    value: str | list[str] | None,
    drivers: "DriverService | None",
    *,
    control: str = "button",
) -> None:
    """Ask the queue to take the answer a wizard button or menu (*control*) names
    (`signup.answer`): the press is acknowledged privately and the acknowledgement updated with
    what became of it. The answer is judged, by the change's check, when the queue reaches it: a
    step already answered, a team already picked, and a wizard gone are refused then, the line
    naming the button and the driver's signup wizard. *queue* is the change queue the view was
    handed when it was built; *button* is the kind `wizard_answers.judge_button` knows, *value*
    what the button names (or the picked member's account id, or the picked slots' ids) and
    *drivers* names a fake driver whose wizard it is. The payload carries the id of the question the
    button sits on (``answered_message_id``), for the answer's job to take its answer buttons off,
    leaving Cancel Signup."""
    if queue is None:
        raise RuntimeError("a signup view was built with no change queue to ask")
    owner = await _wizard_owner(interaction, owner_id, drivers)
    named = f"the “{label}” {control} of {owner} signup wizard"
    question = getattr(interaction.message, "id", None)
    await queue.ask(
        "signup.answer",
        {
            "user_id": owner_id,
            "channel_id": channel_id_of(interaction),
            "button": button,
            "value": value,
            "answered_message_id": question if isinstance(question, int) else None,
        },
        interaction=interaction,
        what=named,
        refusal_what=named,
    )


#: The states a driver may stand in when they press Sign Up having already got a profile,
#: split by the refusal each earns. Between them they cover every state that is not
#: ``NOT_SIGNED_UP``, which is what lets the callback below use a bare ``else`` for the
#: approved arm: a state belonging to neither set gets a refusal rather than falling
#: through into the wizard and signing somebody up by accident. Add a state — a ban, when
#: the stewarding module brings one — and you must put it in one of these.
#:
#: ``APPROVED_STATES`` is deliberately not branched on: the ``else`` is what reads it, and
#: naming the set here is how that ``else`` says which states it believes it is catching.
#: It is **not** dead code — deleting it as unused takes the cover check in
#: ``tests/core/test_signup_button_driver_states.py`` with it, which is the only thing
#: standing between a new driver state and a silent, wrongly granted signup. That test pins
#: both the cover and the disjointness.
IN_PROGRESS_STATES = {
    DriverState.PENDING_SIGNUP_COMPLETION,
    DriverState.PENDING_ADMIN_APPROVAL,
    DriverState.AWAITING_CORRECTION_PARAMETER,
    DriverState.PENDING_DRIVER_CORRECTION,
}
APPROVED_STATES = {
    DriverState.UNASSIGNED,
    DriverState.ASSIGNED,
}


#: How the log channel names the Sign Up button in a refusal it records.
_SIGN_UP_BUTTON = "the “Sign Up” button"


class SignupButtonView(LeagueView):
    """Persistent signup button view (T016).

    Posted in the signup channel when signups are opened.  The button
    callback is fully implemented in T028 (wizard integration).
    """

    def __init__(self, queue: ChangeQueue) -> None:
        super().__init__(timeout=None)
        self._queue = queue

    @discord.ui.button(
        label="Sign Up",
        style=discord.ButtonStyle.primary,
        custom_id="signup_button",
    )
    async def signup_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        """Ask the queue for the driver's signup: every refusal is that change's check."""
        if not interaction.guild:
            return
        await self._queue.ask(
            "signup.start",
            {"user_id": str(interaction.user.id)},
            interaction=interaction,
            what="Signing up",
            refusal_what=_SIGN_UP_BUTTON,
        )


class WithdrawButtonView(WizardStepView):
    """Withdrawal button view — visible throughout all in-wizard driver states (T027).

    Posted in the private wizard channel immediately after the channel is
    created.  The driver can press Withdraw at any point while in any
    in-wizard state.
    """

    @discord.ui.button(
        label="Cancel Signup",
        style=discord.ButtonStyle.danger,
        custom_id=WITHDRAW_ID,
    )
    async def withdraw_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        """Cancel Signup: check the presser is the driver, then ask `signup.end` through
        `_withdraw`."""
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "Cancel Signup", self._drivers)
            return
        await _withdraw(interaction, self._queue, _user_id, self._drivers)


class NoNotesButtonView(WizardStepView):
    """The notes question's view — 'No Notes' shortcut alongside Cancel Signup."""

    @discord.ui.button(
        label="No Notes",
        style=discord.ButtonStyle.secondary,
        custom_id=NO_NOTES_ID,
    )
    async def no_notes_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "No Notes", self._drivers)
            return
        await _answer(interaction, self._queue, _user_id, "No Notes", "notes", None, self._drivers)

    @discord.ui.button(
        label="Cancel Signup",
        style=discord.ButtonStyle.danger,
        custom_id=f"{NOTES_PREFIX}cancel_button",
    )
    async def cancel_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "Cancel Signup", self._drivers)
            return
        await _withdraw(interaction, self._queue, _user_id, self._drivers)


class PlatformButtonView(WizardStepView):
    """The platform question's view — one button per platform, plus Cancel Signup."""

    async def _pick(self, interaction: discord.Interaction, platform: str) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, platform, self._drivers)
            return
        await _answer(interaction, self._queue, _user_id, platform, "platform", platform, self._drivers)

    @discord.ui.button(
        label="Steam",
        style=discord.ButtonStyle.secondary,
        custom_id=f"{PLATFORM_PREFIX}steam",
    )
    async def steam(self, i: discord.Interaction, b: discord.ui.Button) -> None:
        await self._pick(i, "Steam")

    @discord.ui.button(
        label="EA",
        style=discord.ButtonStyle.secondary,
        custom_id=f"{PLATFORM_PREFIX}ea",
    )
    async def ea(self, i: discord.Interaction, b: discord.ui.Button) -> None:
        await self._pick(i, "EA")

    @discord.ui.button(
        label="Xbox",
        style=discord.ButtonStyle.secondary,
        custom_id=f"{PLATFORM_PREFIX}xbox",
    )
    async def xbox(self, i: discord.Interaction, b: discord.ui.Button) -> None:
        await self._pick(i, "Xbox")

    @discord.ui.button(
        label="PlayStation",
        style=discord.ButtonStyle.secondary,
        custom_id=f"{PLATFORM_PREFIX}ps",
    )
    async def playstation(self, i: discord.Interaction, b: discord.ui.Button) -> None:
        await self._pick(i, "PlayStation")

    @discord.ui.button(
        label="Cancel Signup",
        style=discord.ButtonStyle.danger,
        custom_id=f"{PLATFORM_PREFIX}cancel",
    )
    async def cancel(self, interaction: discord.Interaction, b: discord.ui.Button) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "Cancel Signup", self._drivers)
            return
        await _withdraw(interaction, self._queue, _user_id, self._drivers)


class PickAvailabilityView(WizardStepView):
    """The availability question's view: one menu of the league's time slots, each by its day and
    time, over Cancel Signup. A driver picks from one to all of them, and the pick is taken when
    the menu closes. A fake driver is answered for on the same menu.

    *slots* are those frozen into the driver's wizard, in chronological order; a league holds no
    more than a menu has options (`signup_settings.MAX_SLOTS`). Built with none, it is the
    registration at start-up, which answers a menu posted before a restart: the pick carries its
    own slot ids."""

    def __init__(
        self,
        discord_user_id: str | None = None,
        queue: ChangeQueue | None = None,
        signup: "SignupModuleService | None" = None,
        *,
        config: "ConfigService | None" = None,
        drivers: "DriverService | None" = None,
        slots: "Sequence[AvailabilitySlot]" = (),
    ) -> None:
        super().__init__(discord_user_id, queue, signup, config=config, drivers=drivers)
        if slots:
            self.pick_slots.options = [
                discord.SelectOption(label=slot.display_label, value=slot.slot_id)
                for slot in slots
            ]
            self.pick_slots.max_values = len(slots)

    @discord.ui.select(
        cls=discord.ui.Select, placeholder=_SLOTS_PLACEHOLDER, min_values=1, row=0,
        custom_id=AVAILABILITY_PICK_ID,
    )
    async def pick_slots(self, interaction: discord.Interaction, menu: discord.ui.Select) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(
                interaction, _user_id, _SLOTS_PLACEHOLDER, self._drivers, control="menu"
            )
            return
        await _answer(
            interaction, self._queue, _user_id, _SLOTS_PLACEHOLDER, "availability",
            list(menu.values), self._drivers, control="menu",
        )

    @discord.ui.button(
        label="Cancel Signup",
        style=discord.ButtonStyle.danger,
        custom_id=f"{AVAILABILITY_PREFIX}cancel",
    )
    async def cancel(self, interaction: discord.Interaction, b: discord.ui.Button) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "Cancel Signup", self._drivers)
            return
        await _withdraw(interaction, self._queue, _user_id, self._drivers)


class DriverTypeButtonView(WizardStepView):
    """The driver type question's view — Full-Time / Reserve buttons, plus Cancel Signup."""

    async def _pick(self, interaction: discord.Interaction, driver_type: str) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, driver_type, self._drivers)
            return
        await _answer(interaction, self._queue, _user_id, driver_type, "driver_type", driver_type, self._drivers)

    @discord.ui.button(
        label="Full-Time Driver",
        style=discord.ButtonStyle.primary,
        custom_id=f"{DRIVER_TYPE_PREFIX}fulltime",
    )
    async def full_time(self, i: discord.Interaction, b: discord.ui.Button) -> None:
        await self._pick(i, "Full-Time Driver")

    @discord.ui.button(
        label="Reserve Driver",
        style=discord.ButtonStyle.secondary,
        custom_id=f"{DRIVER_TYPE_PREFIX}reserve",
    )
    async def reserve(self, i: discord.Interaction, b: discord.ui.Button) -> None:
        await self._pick(i, "Reserve Driver")

    @discord.ui.button(
        label="Cancel Signup",
        style=discord.ButtonStyle.danger,
        custom_id=f"{DRIVER_TYPE_PREFIX}cancel",
    )
    async def cancel(self, interaction: discord.Interaction, b: discord.ui.Button) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "Cancel Signup", self._drivers)
            return
        await _withdraw(interaction, self._queue, _user_id, self._drivers)


class PreferredTeamsButtonView(WizardStepView):
    """The preferred teams question's view — one button per available team, No Preference, and
    Cancel Signup."""

    def __init__(
        self,
        discord_user_id: str | None = None,
        queue: ChangeQueue | None = None,
        team_names: list[str] | None = None,
        excluded: list[str] | None = None,
        signup: "SignupModuleService | None" = None,
        *,
        config: "ConfigService | None" = None,
        drivers: "DriverService | None" = None,
    ) -> None:
        super().__init__(discord_user_id, queue, signup, config=config, drivers=drivers)

        if team_names is not None:
            available = [n for n in team_names if n not in (excluded or [])]
            for i, name in enumerate(available):
                btn = CallbackButton(
                    label=name,
                    style=discord.ButtonStyle.secondary,
                    custom_id=f"{TEAMS_PREFIX}{i}",
                    on_press=self._make_team_callback(i),
                )
                self.add_item(btn)
        else:
            # Registration-mode: create stub handlers for all possible team slots
            for i in range(_MAX_TEAM_BUTTONS):
                btn = CallbackButton(
                    label=str(i + 1),
                    style=discord.ButtonStyle.secondary,
                    custom_id=f"{TEAMS_PREFIX}{i}",
                    on_press=self._make_team_callback(i),
                )
                self.add_item(btn)

        no_pref = CallbackButton(
            label="No Preference",
            style=discord.ButtonStyle.secondary,
            custom_id=f"{TEAMS_PREFIX}nopref",
            on_press=self._no_preference_callback,
        )
        self.add_item(no_pref)

        cancel_btn = CallbackButton(
            label="Cancel Signup",
            style=discord.ButtonStyle.danger,
            custom_id=f"{TEAMS_PREFIX}cancel",
            on_press=self._cancel_callback,
        )
        self.add_item(cancel_btn)

    def _make_team_callback(self, i: int):
        """Create callback for team button at index i.

        **A team button records the team its own label names** (#482, D3). The pressed button
        is found on the message it sits on by its `custom_id`, and its label is the team, so a
        press on an earlier sub-step's message, where the buttons sit at other positions than
        they would among the teams left, records the team pressed, not another. A view
        re-registered after a restart knows nothing but the `custom_id`, so the message is the
        only place the name is. A button the message does not carry is refused.
        """
        async def callback(interaction: discord.Interaction) -> None:
            _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
            named = _pressed_label(interaction, "")
            label = named or f"Team {i + 1}"
            if _user_id is None or not await self._may_answer(interaction, _user_id):
                await _not_for_you(interaction, _user_id, label, self._drivers)
                return
            wizard = await _signup_of(self._signup).get_wizard_by_channel(
                channel_id_of(interaction)
            )
            if wizard is None or wizard.config_snapshot is None:
                await _refuse_wizard_button(
                    interaction, _user_id, label, "⛔ Wizard session not found.", self._drivers
                )
                return
            if not named:
                await _refuse_wizard_button(
                    interaction, _user_id, label, "⛔ That option is no longer available.", self._drivers
                )
                return
            await _answer(interaction, self._queue, _user_id, label, "team", named, self._drivers)
        return callback

    async def _no_preference_callback(self, interaction: discord.Interaction) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "No Preference", self._drivers)
            return
        await _answer(interaction, self._queue, _user_id, "No Preference", "team", None, self._drivers)

    async def _cancel_callback(self, interaction: discord.Interaction) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "Cancel Signup", self._drivers)
            return
        await _withdraw(interaction, self._queue, _user_id, self._drivers)


class NoPreferenceTeammateView(WizardStepView):
    """The teammate question's view for a fake driver, whose teammate is typed — No Preference
    shortcut plus Cancel Signup."""

    @discord.ui.button(
        label="No Preference",
        style=discord.ButtonStyle.secondary,
        custom_id=TEAMMATE_NO_PREFERENCE_ID,
    )
    async def no_preference(self, interaction: discord.Interaction, b: discord.ui.Button) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "No Preference", self._drivers)
            return
        await _answer(interaction, self._queue, _user_id, "No Preference", "teammate", None, self._drivers)

    @discord.ui.button(
        label="Cancel Signup",
        style=discord.ButtonStyle.danger,
        custom_id=f"{TEAMMATE_PREFIX}cancel",
    )
    async def cancel(self, interaction: discord.Interaction, b: discord.ui.Button) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(interaction, _user_id, "Cancel Signup", self._drivers)
            return
        await _withdraw(interaction, self._queue, _user_id, self._drivers)


class PickTeammateView(NoPreferenceTeammateView):
    """The teammate question's view for a real driver: a menu of the server's members above No
    Preference and Cancel Signup. A fake driver is no member of the server, so its teammate is
    typed, on `NoPreferenceTeammateView`.

    It carries that view's two buttons under their ids, so registering this view at start-up
    answers both forms of the question after a restart. The menu is declared by the decorator:
    added with `add_item`, it would not fit above the inherited buttons."""

    @discord.ui.select(
        cls=discord.ui.UserSelect, placeholder=_PICK_PLACEHOLDER, min_values=1, max_values=1,
        row=0, custom_id=TEAMMATE_PICK_ID,
    )
    async def pick_member(
        self, interaction: discord.Interaction, menu: discord.ui.UserSelect
    ) -> None:
        _user_id = await _resolve_view_context(interaction, self._discord_user_id, self._signup)
        if _user_id is None or not await self._may_answer(interaction, _user_id):
            await _not_for_you(
                interaction, _user_id, _PICK_PLACEHOLDER, self._drivers, control="menu"
            )
            return
        await _answer(
            interaction, self._queue, _user_id, _PICK_PLACEHOLDER, "teammate",
            str(menu.values[0].id), self._drivers, control="menu",
        )
