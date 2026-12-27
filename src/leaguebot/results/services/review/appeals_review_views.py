"""appeals_review_views.py — Stage two of the penalty review: the appeals review's message and buttons.

Once a round's reports are approved, the submission channel carries the appeals review: its prompt
(:func:`_render_appeals_prompt_content`, kept current by :func:`_refresh_appeals_prompt`) and the
persistent :class:`AppealsReviewView` under it, with its clear confirmation.  Stage one's views are
in *penalty_review_views.py*; the press plumbing both share is in *penalty_wizard.py*.
"""
from __future__ import annotations

import logging

import discord

from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.results.services.review.review_message_parts import standing_parts
from leaguebot.framework.models.change import StepFailedOnDiscord, left_standing
from leaguebot.framework.services.posting.owned_channel_handler import edit_in_owned_channel
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.framework.services.posting.one_shot_view import CONFIRMED, ConfirmOrKeepView
from leaguebot.framework.utils.league_server import LeagueView, guild_of
from leaguebot.framework.utils.log_lines import refuse
from leaguebot.results.services.review.penalty_wizard import (
    _CID_AR_ADD,
    _CID_AR_APPROVE,
    _CID_AR_AV_APPROVE,
    _CID_AR_CONFIRM,
    _CID_AR_MAKE_CHANGES,
    _ask_confirm,
    _ask_stage,
    _button,
    _clear_confirmation,
    _require_appeals_current,
    _require_lm,
)
from leaguebot.results.services.review.penalty_review_views import (
    AddPenaltyModal,
    _add_remove_buttons,
    _approval_not_posted,
    _post_approval_question,
    _require_approval_message,
    _sanction_warning,
    approval_unreachable,
)
from leaguebot.results.services.review.review_driver_choices import results_drivers
from leaguebot.results.services.review.review_state import (
    PenaltyReviewState,
    _named_drivers,
    _pen_label,
    _shown,
    _staged_named,
    session_label,
)

log = logging.getLogger(__name__)


async def _render_appeals_prompt_content(state: PenaltyReviewState) -> str:
    """Build the text content for the appeals review prompt message: the staged corrections, and
    on an amendment's, whose approval applies its sanctions, attendance's warning of them after
    them (#722)."""
    lines: list[str] = [
        f"⚖️ **Appeals Review — Round {state.round_number} | {state.division_name}**",
        "",
        "Post-Race Penalty Results have been posted. "
        "Review and add any appeal corrections before approving to finalise.",
        "",
    ]
    if state.is_amendment:
        # Nothing has been posted during an amendment, so the first pass's line would be false.
        lines[2] = (
            "**Stage 3 of 3 — Appeals.** The appeals the amended sessions already carry are "
            "listed below. Approving commits the amendment and rebuilds the division's "
            "channels in round order."
        )
    if state.staged_appeals:
        named = await _named_drivers(state, (sp.driver_user_id for sp in state.staged_appeals))
        lines.append(f"**Staged Corrections ({len(state.staged_appeals)}):**")
        for i, sp in enumerate(state.staged_appeals, 1):
            pl = _pen_label(sp)
            sl = session_label(sp.session_type, is_sprint=state.is_sprint)
            lines.append(
                f"{i}. {named[sp.driver_user_id]} | {sl} | **{pl}**  ← Remove #{i} below"
            )
    else:
        lines.append(
            "**Staged Corrections:** *(none — click Add Correction to stage one)*"
        )
    warning = await _sanction_warning(state, appeals=True)
    if warning:
        lines += ["", *warning]
    return "\n".join(lines)


@posts_in_a_job
async def _refresh_appeals_prompt(state: PenaltyReviewState) -> None:
    """Edit the existing appeals prompt message to reflect current staged_appeals. As
    `_refresh_prompt`, a message gone is passed over and a refused edit raises."""
    old = standing_parts(state.appeals_prompt_message_ids, state.appeals_prompt_message_id)
    if not old:
        return
    ch = as_text_channel(state.bot.get_channel(state.submission_channel_id))
    if ch is None:
        return
    try:
        content = await _render_appeals_prompt_content(state)
        new_view = AppealsReviewView(state)
        parts, _surplus = await edit_in_owned_channel(
            ch, old, content, mentions=discord.AllowedMentions.none(), view=new_view
        )
        state.appeals_prompt_message_ids = parts
        state.appeals_prompt_message_id = parts[-1]
        state.bot.add_view(new_view, message_id=parts[-1])
    except discord.NotFound as exc:
        if left_standing(exc):
            raise StepFailedOnDiscord("the appeals prompt could not be edited") from exc
        log.warning("_refresh_appeals_prompt: failed to edit appeals prompt: %s", exc)
    except discord.HTTPException as exc:
        raise StepFailedOnDiscord("the appeals prompt could not be edited") from exc


async def _ask_appeals_approved(
    interaction: discord.Interaction,
    state: PenaltyReviewState,
    *,
    queue: ChangeQueue,
    what: str,
    approval_message_id: int | None = None,
) -> None:
    """Ask the change queue to approve the review's appeals as it stands (#439).

    *approval_message_id* is the approval question the press was made on, none for the prompt's
    own Approve, which asks no question (#783).

    The staged corrections travel in the change's payload as plain data, so what was staged
    survives a stop once it has been asked for. An amendment's appeals stage shares the screens
    and is a change of its own kind (`results.amendment.appeals.approve`).

    The queue checks the review is current, that no approval of it is in hand and that no
    amendment holds the division, and refuses in the manager's reply where one fails, naming
    *what* in the log.
    """
    staged = [c.to_payload() for c in state.staged_appeals]
    if state.is_amendment:
        from leaguebot.results.services.round_amendment.amendment_stage_changes import APPEALS_KIND

        kind = APPEALS_KIND
        payload = {
            "round_id": state.round_id,
            "division_id": state.division_id,
            "round_number": state.round_number,
            "division_name": state.division_name,
            "session_types": [st.value for st in state.session_types_present],
            "staged": staged,
            "pardons": [pardon.to_payload() for pardon in state.staged_pardons],
            "appeals_prompt_message_id": state.appeals_prompt_message_id,
            "approval_message_id": approval_message_id,
        }
    else:
        from leaguebot.results.services.review.appeals_approval_change import KIND

        kind = KIND
        payload = {
            "round_id": state.round_id,
            "division_id": state.division_id,
            "round_number": state.round_number,
            "division_name": state.division_name,
            "staged": staged,
            "appeals_prompt_message_id": state.appeals_prompt_message_id,
            "approval_message_id": approval_message_id,
        }
    await queue.ask(kind, payload, interaction=interaction, what=what)


#: What the appeals review's approval question reads with nothing staged on a first pass (#783).
_NO_CORRECTIONS = (
    "\u2705 **No corrections staged.** Approve to finalise the round with no correction applied."
)

#: As above on an amendment's last stage, whose Approve commits the amendment.
_NO_CORRECTIONS_AMENDMENT = (
    "\u2705 **No corrections staged.** Approve commits the amendment with no correction applied."
)


#: What an amendment's question says of its Approve where it lists the corrections staged.
_APPROVE_COMMITS_AMENDMENT = "Approve commits the amendment with these corrections applied."


@posts_in_a_job
async def _show_appeals_approval_step(
    interaction: discord.Interaction | None, state: PenaltyReviewState
) -> list[int] | None:
    """Post an :class:`AppealsApprovalView` message to the submission channel: the job of
    `results.review.confirm` for the appeals stage (#783), as `_show_approval_step` is the first
    stage's. *interaction* is the press that asked, none for the change's job.

    Returns every part's id in the order posted, or None where it was not posted. It says what its
    Approve does, which on an amendment is to commit the amendment, and carries attendance's
    warning of the sanctions that applies (#722), where somebody reaches a limit.

    **It lists what its Approve commits, read when the job runs** (#403). It is asked with nothing
    staged, but the press that asked may have been queued behind a staging that has since applied
    a correction; the question then names the correction rather than saying none is staged.
    """
    warning = await _sanction_warning(state, appeals=True)
    if state.staged_appeals:
        named = await _named_drivers(state, (sp.driver_user_id for sp in state.staged_appeals))
        lines = ["**Review and approve the following corrections:**", ""]
        for i, sp in enumerate(state.staged_appeals, 1):
            pl = _pen_label(sp)
            sl = session_label(sp.session_type, is_sprint=state.is_sprint)
            lines.append(f"{i}. {named[sp.driver_user_id]} | {sl} | **{pl}**")
        if state.is_amendment:
            lines += ["", _APPROVE_COMMITS_AMENDMENT]
    else:
        lines = [_NO_CORRECTIONS_AMENDMENT if state.is_amendment else _NO_CORRECTIONS]
    if warning:
        lines += ["", *warning]
    return await _post_approval_question(
        state, "\n".join(lines), AppealsApprovalView(state=state)
    )


# ---------------------------------------------------------------------------
# Appeals review view (T008 — minimal stub; expanded in T018)
# ---------------------------------------------------------------------------

class AppealsReviewView(LeagueView):
    """Persistent appeals review prompt view.

    Mirrors the :class:`PenaltyReviewView` structure:
    - ➕ Add Correction — opens the Add Correction form at once, the session and the driver chosen in it (#720)
    - No Changes / Confirm — asks the approval question, with nothing staged (a clear confirmation
      first when something is, whose clearing is followed by the question; #783)
    - ✅ Approve — applies staged corrections and asks the queue for ``results.appeals.approve``

    Dynamic Remove buttons are added per staged_appeals entry at construction time. The view
    needs its state and nothing registers it at start-up: after a restart every button of an old
    prompt, the fixed ones as the Remove buttons, matches no registered view, so the shared
    leftover-press fallback (`leftover_press`) refuses it privately and records the refusal.
    """

    def __init__(self, state: PenaltyReviewState) -> None:
        super().__init__(timeout=None)
        self.state = state

        for item in self.children:
            if not isinstance(item, discord.ui.Button):
                continue
            if item.custom_id == _CID_AR_ADD:
                item.disabled = len(state.session_types_present) == 0
            elif item.custom_id == _CID_AR_APPROVE:
                item.disabled = len(state.staged_appeals) == 0

        # Dynamic Remove buttons — one per staged correction
        _add_remove_buttons(
            self,
            [
                (f"Remove #{idx + 1}", f"ar_remove_{idx}", self._make_remove_cb(idx, state))
                for idx in range(len(state.staged_appeals))
            ],
        )

    def _make_remove_cb(self, idx: int, state: PenaltyReviewState):
        async def cb(interaction: discord.Interaction) -> None:
            if not await _require_lm(
                interaction, state, what=_button(f"Remove #{idx + 1}", state, "appeals")
            ):
                return
            if not await _require_appeals_current(
                interaction, state, what=_button(f"Remove #{idx + 1}", state, "appeals")
            ):
                return
            if idx < len(state.staged_appeals):
                removed = state.staged_appeals[idx]
                pl = _pen_label(removed)
                shown = await _shown(state, removed.driver_user_id)
                named = (await _named_drivers(state, [removed.driver_user_id]))[removed.driver_user_id]
                what = _button(f"Remove #{idx + 1}", state, "appeals")
                await _ask_stage(
                    state.queue,
                    interaction,
                    state,
                    {"op": "remove", "list": "appeals", "entry": removed.to_payload()},
                    appeals=True,
                    doing="Removing a staged correction from the appeals review",
                    reply=f"\U0001f5d1\ufe0f Removed: {named} | {pl}",
                    what=what,
                    log_what=what,
                    log_detail=[f"removed: {pl} for <@{shown}>"],
                )
            else:
                await refuse(
                    interaction,
                    "⚠️ That entry no longer exists (the list may have changed).",
                    what=_button(f"Remove #{idx + 1}", state, "appeals"),
                )
        return cb

    @discord.ui.button(
        label="➕ Add Correction",
        style=discord.ButtonStyle.primary,
        custom_id=_CID_AR_ADD,
        row=0,
    )
    async def add_correction_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state, "appeals")
        ):
            return
        if not await _require_appeals_current(
            interaction, self.state, what=_button(button.label, self.state, "appeals")
        ):
            return
        drivers = await results_drivers(self.state, guild_of(interaction))
        await interaction.response.send_modal(
            AddPenaltyModal(self.state, drivers, use_appeals_staging=True)
        )

    @discord.ui.button(
        label="No Changes / Confirm",
        style=discord.ButtonStyle.secondary,
        custom_id=_CID_AR_CONFIRM,
        row=0,
    )
    async def no_changes_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state, "appeals")
        ):
            return
        if not await _require_appeals_current(
            interaction, self.state, what=_button(button.label, self.state, "appeals")
        ):
            return
        if not self.state.staged_appeals:
            # No corrections: the approval question is posted by a change on the round's lane,
            # which refuses the press where the channel is out of reach (#783).
            what = _button("No Changes / Confirm", self.state, "appeals")
            await _ask_confirm(
                self.state.queue,
                interaction,
                self.state,
                what=what,
                appeals=True,
                log_what=what,
                log_detail=["posted the approval question: no corrections staged"],
            )
        else:
            # Ask for explicit confirmation before clearing
            view = _AppealsConfirmClearView(self.state, member=interaction.user)
            await interaction.response.send_message(
                f"⚠️ You have **{len(self.state.staged_appeals)}** staged correction(s). "
                "Pressing **🗑️ Clear and proceed with no corrections** will discard all of them; "
                "the approval question follows. **Keep it** leaves them staged.",
                view=view,
                ephemeral=True,
            )
            view.bind(interaction.edit_original_response)

    @discord.ui.button(
        label="✅ Approve",
        style=discord.ButtonStyle.success,
        custom_id=_CID_AR_APPROVE,
        row=0,
    )
    async def approve_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state, "appeals")
        ):
            return
        if not await _require_appeals_current(
            interaction, self.state, what=_button(button.label, self.state, "appeals")
        ):
            return
        if not self.state.staged_appeals:
            await refuse(
                interaction,
                "⚠️ No corrections are staged. "
                "Use **No Changes / Confirm** to finalise without corrections.",
                what=_button(button.label, self.state, "appeals"),
            )
            return
        await _ask_appeals_approved(
            interaction,
            self.state,
            queue=self.state.queue,
            what=_button(button.label, self.state, "appeals"),
        )


class _AppealsConfirmClearView(ConfirmOrKeepView):
    """The confirmation of clearing the staged appeals corrections list: the shared panel.

    **🗑️ Clear and proceed with no corrections** clears the list and posts the approval question,
    two changes on the round's lane the press asks itself, so it is not an `AskOnConfirmView`; **Keep it** and a lapse
    change nothing. It closes in place, with no buttons, on either, on a refusal for the state of
    the review and on a lapse. Keep it and leaving it to lapse are each recorded (#482), as the
    penalty review's are. *member* is the member who pressed No Changes / Confirm, to whom the
    panel was posted. Pressing the act is a league manager's; Keep it is anyone's who was shown it.
    """

    def __init__(self, state: PenaltyReviewState, *, member: discord.abc.User) -> None:
        super().__init__(
            change_queue=state.queue,
            output_router=state.router,
            member=member,
            what=_clear_confirmation(state, "appeals"),
            about=f"results.clear.appeals:{state.round_id}",
            confirm_label="🗑️ Clear and proceed with no corrections",
            again="Press “No Changes / Confirm” again",
            named_as_panel=True,
            timeout=60,
        )
        self.state = state

    async def _may_confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> bool:
        return await _require_lm(
            interaction, self.state, what=_button(button.label, self.state, "appeals")
        )

    async def _may_keep(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> bool:
        return True

    async def _on_confirm(self, interaction: discord.Interaction) -> None:
        what = _button(self.confirm.label, self.state, "appeals")
        if not await _require_appeals_current(interaction, self.state, what=what, panel=self):
            return
        if approval_unreachable(self.state) is not None:
            # Refused before anything is cleared: the list stands.
            await _approval_not_posted(interaction, self.state, what=what, panel=self)
            return
        # Closed before the work, not after it: the question that follows can run past the
        # minute, and a view still listening then would record a lapse for a list that has gone.
        await self.close(interaction, CONFIRMED)
        cleared = await _staged_named(self.state, self.state.staged_appeals)
        queue = self.state.queue
        # Staged before the question is posted, not after: the staging withdraws any approval
        # question standing, and would withdraw the one about to be posted. Both are on the
        # round's lane, in this order; the press is answered by the first (#783).
        await _ask_stage(
            queue,
            interaction,
            self.state,
            {"op": "clear"},
            appeals=True,
            doing="Clearing the staged corrections of the appeals review",
            reply="\U0001f5d1\ufe0f Cleared the staged corrections; the approval question follows.",
            what=what,
            log_what=what,
            log_detail=[f"cleared: {cleared}"],
        )
        await _ask_confirm(
            queue, None, self.state, actor=interaction.user, what=what, appeals=True
        )


class AppealsApprovalView(LeagueView):
    """The appeals review's approval question (#783): Make Changes or the final Approve.

    Built with its state and registered with `add_view` for the one message it stands on, as the
    first stage's :class:`ApprovalView` is, and not at start-up: after a restart its buttons reach
    the shared leftover-press fallback. Its Make Changes carries the appeals prompt's id, which
    nothing used until now, and its Approve one of its own, so that a press is never taken for
    the other stage's.
    """

    def __init__(self, state: PenaltyReviewState) -> None:
        super().__init__(timeout=None)
        self.state = state

    @discord.ui.button(
        label="\u270f\ufe0f Make Changes",
        style=discord.ButtonStyle.secondary,
        custom_id=_CID_AR_MAKE_CHANGES,
    )
    async def make_changes_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        what = _button(button.label, self.state, "appeals")
        if not await _require_lm(interaction, self.state, what=what):
            return
        if not await _require_approval_message(interaction, self.state, what=what):
            return
        if not await _require_appeals_current(interaction, self.state, what=what):
            return
        await _ask_stage(
            self.state.queue,
            interaction,
            self.state,
            {"op": "make_changes"},
            appeals=True,
            doing="Returning the appeals review to staging",
            reply="\u21a9\ufe0f Returned to the appeals review. The staged corrections are intact.",
            what=what,
            log_what=what,
            log_detail=["withdrew the approval question; the staged corrections are intact"],
        )

    @discord.ui.button(
        label="\u2705 Approve",
        style=discord.ButtonStyle.success,
        custom_id=_CID_AR_AV_APPROVE,
    )
    async def approve_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        what = _button(button.label, self.state, "appeals")
        if not await _require_lm(interaction, self.state, what=what):
            return
        if not await _require_approval_message(interaction, self.state, what=what):
            return
        if not await _require_appeals_current(interaction, self.state, what=what):
            return
        await _ask_appeals_approved(
            interaction,
            self.state,
            queue=self.state.queue,
            what=what,
            approval_message_id=self.state.approval_message_id,
        )
