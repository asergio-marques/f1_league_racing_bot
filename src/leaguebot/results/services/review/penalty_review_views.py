"""penalty_review_views.py — Stage one of the penalty review: the reports review's message, buttons and forms.

Activated by the change `results.review.open` (*review_open_change.py*) once all sessions for a
round have been submitted or cancelled.  The submission channel stays open and a
:class:`PenaltyReviewView` prompt (:func:`_render_prompt_content`, kept current by
:func:`_refresh_prompt`) is posted there, with the forms that stage a penalty or a pardon, the
clear confirmation, and the approval step with its :class:`ApprovalView`.
Stage two's views are in *appeals_review_views.py*; the press plumbing both share is in
*penalty_wizard.py*.
"""
from __future__ import annotations

import logging

from collections.abc import Callable

import discord

from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.db.database import get_connection
from leaguebot.results.services.review.review_message_parts import (
    standing_parts,
)
from leaguebot.results.models.points_config import SessionType
from leaguebot.framework.models.change import StepFailedOnDiscord, left_standing
from leaguebot.framework.services.posting.owned_channel_handler import (
    edit_in_owned_channel,
    post_in_owned_channel,
)
from leaguebot.core.models.season import SeasonStatus
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.core.services.seasons import season_service
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.core.services.drivers.driver_service import (
    accounts_of_in_division, current_account_map_for_division, driver_test_names_on,
)
from leaguebot.results.services.review.penalty_service import (
    seconds_carried_on,
    staged_seconds,
    validate_penalty_input,
)
from leaguebot.core.utils.input_validator import STEWARD_TEXT
from leaguebot.framework.utils.interaction_errors import describe_form
from leaguebot.framework.utils.league_server import (
    CallbackButton, LeagueModal, LeagueView, guild_of,
)
from leaguebot.results.services.review.review_driver_choices import (
    DriverChoice,
    check_in_drivers,
    driver_field,
    driver_label,
    match_typed_driver,
    results_drivers,
)
from leaguebot.framework.services.posting.one_shot_view import CONFIRMED, ConfirmOrKeepView, OneShotView
from leaguebot.framework.utils.log_lines import refuse, reply_reason
from leaguebot.results.services.review.penalty_wizard import (
    _CID_ADD,
    _CID_APPROVE,
    _CID_AV_APPROVE,
    _CID_AV_MAKE_CHANGES,
    _CID_CONFIRM,
    _CID_PARDON,
    _CID_RESUBMIT,
    _ask_confirm,
    _ask_stage,
    _button,
    _clear_confirmation,
    _require_current,
    _require_lm,
    _take_down_approval,
    refuse_on,
)
from leaguebot.results.services.review.review_state import (
    CHECK_IN_WORDS,
    PARDON_LABELS,
    PenaltyReviewState,
    StagedPardon,
    _appeals_review_moved_on,
    _pen_label,
    _review_moved_on,
    _named_drivers,
    _shown,
    _staged_named,
    latest_round_reached,
    session_label,
)

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prompt rendering
# ---------------------------------------------------------------------------

async def _refuse_naming(
    interaction: discord.Interaction,
    state: PenaltyReviewState,
    driver_user_id: int,
    reply: Callable[[str], str],
    *,
    what: str,
) -> None:
    """Refuse a press with *reply*, given the driver as the review names one (#706): a driver test
    mode created by its test name beside the mention, a real one by mention alone. The log line's
    reason names the driver by the mention alone, as the review's log lines do, save those of a
    refusal a change's check gives, which hold the reply and so the test name, and those that name
    a queued Add Penalty or Add Correction request."""
    named = (await _named_drivers(state, [driver_user_id]))[driver_user_id]
    await refuse(
        interaction, reply(named), what=what,
        reason=reply_reason(reply(f"<@{driver_user_id}>")),
    )


async def _sanction_warning(state: PenaltyReviewState, *, appeals: bool = False) -> list[str]:
    """Attendance's warning of the sanctions approving the review applies (#722), as lines to
    place whole, or none.

    A first pass applies them on approving its reports, so its prompt and approval question warn
    (mode ``"review"``); an amendment's report stage sanctions nobody, and its last stage, the
    appeals, applies them, so the appeals prompt warns (*appeals*, mode ``"amendment"``). A first
    pass's appeals prompt, and an amendment's report stage, have none.

    The review is judged at the round under review, the division's latest approved round being the
    last the attendance cascade from it reaches, and the pardons staged on it are counted. Asked
    of attendance and placed as given: the rule and the wording are its own."""
    if state.is_amendment != appeals:
        return []
    async with get_connection(state.db_path) as db:
        latest = await latest_round_reached(db, state.round_id, state.division_id)
    return await state.attendance.sanction_warnings(
        state.division_id, subject_round_id=state.round_id, latest_round_id=latest,
        mode="amendment" if appeals else "review", pardons=state.staged_pardons,
    )


async def _render_prompt_content(state: PenaltyReviewState) -> str:
    """Build the text content for the penalty review prompt message: the staged penalties and
    pardons, and after them attendance's warning of the sanctions approving applies (#722)."""
    lines: list[str] = [
        f"🏁 **Penalty Review — Round {state.round_number} | {state.division_name}**",
        "",
        "Interim results and standings have been posted. "
        "Review them and apply any penalties below before approving."
        if state.results_posted else
        "⚠️ Not all of this round's interim results and standings were posted with its review. "
        "Approving posts them all. Apply any penalties below before approving.",
        "",
    ]
    if state.is_amendment:
        # Drawn here rather than prefixed by the caller, so that every refresh keeps it (#345).
        lines[2] = (
            "**Stage 2 of 3 — Reports.** The decisions the amended sessions already carry are "
            "listed below. Change what the corrected classification changes and leave the "
            "rest: approving keeps them exactly as they stand. Nothing is published until the "
            "appeals are approved."
        )


    async with get_connection(state.db_path) as db:
        # A result keeps the account it was recorded under; the prompt names the driver by
        # the account they use now (issue #243).
        current_of = await current_account_map_for_division(db, state.division_id)
        cursor = await db.execute(
            """
            SELECT DISTINCT driver_user_id, NULL AS test_display_name
            FROM (
                SELECT rsr.driver_user_id
                FROM race_session_results rsr
                JOIN session_results sr ON sr.id = rsr.session_result_id
                WHERE sr.round_id = ? AND sr.status = 'ACTIVE'
                UNION ALL
                SELECT qsr.driver_user_id
                FROM qualifying_session_results qsr
                JOIN session_results sr ON sr.id = qsr.session_result_id
                WHERE sr.round_id = ? AND sr.status = 'ACTIVE'
            )
            """,
            (state.round_id, state.round_id),
        )
        pre_attendees = await cursor.fetchall()
        # Fetch test display names separately. One driver under two accounts is one attendee.
        all_uids = list(dict.fromkeys(
            current_of.get(int(r["driver_user_id"]), int(r["driver_user_id"]))
            for r in pre_attendees
        ))
        test_name_map = await driver_test_names_on(db, all_uids)

    attendee_mentions = [
        f"<@{uid}>" + (f" ({name})" if (name := test_name_map.get(uid)) else "")
        for uid in all_uids
    ]
    # The staged lists name each driver as every list of the review does (#706).
    named = await _named_drivers(
        state, [sp.driver_user_id for sp in state.staged]
        + [p.driver_user_id for p in state.staged_pardons],
    )
    if attendee_mentions:
        lines.append(f"**Preliminary Attendees ({len(attendee_mentions)}):**\n- {'\n- '.join(attendee_mentions)}")
    else:
        lines.append("**Preliminary Attendees:** *(none — no session results found)*")
    lines.append("")

    if state.staged:
        lines.append(f"**Staged Penalties ({len(state.staged)}):**")
        for i, sp in enumerate(state.staged, 1):
            pl = _pen_label(sp)
            sl = session_label(sp.session_type, is_sprint=state.is_sprint)
            lines.append(
                f"{i}. {named[sp.driver_user_id]} | {sl} | **{pl}**  ← Remove #{i} below"
            )
    else:
        lines.append("**Staged Penalties:** *(none — click Add Penalty to stage one)*")

    if state.staged_pardons:
        lines.append("")
        lines.append(f"**Staged Attendance Pardons ({len(state.staged_pardons)}):**")
        for i, pardon in enumerate(state.staged_pardons, 1):
            lines.append(
                f"- {named[pardon.driver_user_id]} — **{PARDON_LABELS[pardon.pardon_type]}** "
                f"*(justification logged)*  ← Remove Pardon #{i} below"
            )

    warning = await _sanction_warning(state)
    if warning:
        lines += ["", *warning]

    return "\n".join(lines)


@posts_in_a_job
async def _refresh_prompt(state: PenaltyReviewState) -> None:
    """Edit the existing prompt to reflect the current staged list, in the messages it stands in.
    Where the text now needs more, only the extra ones are posted; where it needs fewer, those no
    longer needed are left standing for the caller to delete in a step after.

    Every change to the review comes through here, and **Make Changes** does too, so this is
    where an approval message confirming the review as it stood is withdrawn (#402). A staging
    on the queue has withdrawn it as a job of its own already, and finds none here.

    The edit is a job of the staging's change (#439): a message gone is logged and passed over,
    and an edit Discord refuses raises `StepFailedOnDiscord`, for the queue to stop the round's
    lane on and try again. A redraw that fails leaves the state on the messages it had and takes
    down the extra ones it posted; a message gone stops the queue too where an extra one could not
    be taken down, so that none is left unrecorded [COR-CHN-032].
    """
    await _take_down_approval(state)
    old = standing_parts(state.prompt_message_ids, state.prompt_message_id)
    if not old:
        return
    ch = as_text_channel(state.bot.get_channel(state.submission_channel_id))
    if ch is None:
        return
    try:
        content = await _render_prompt_content(state)
        new_view = PenaltyReviewView(state)
        parts, _surplus = await edit_in_owned_channel(
            ch, old, content, mentions=discord.AllowedMentions.none(), view=new_view
        )
        state.prompt_message_ids = parts
        state.prompt_message_id = parts[-1]
        state.bot.add_view(new_view, message_id=parts[-1])
    except discord.NotFound as exc:
        if left_standing(exc):
            raise StepFailedOnDiscord("the prompt could not be edited") from exc
        log.warning("_refresh_prompt: failed to edit prompt: %s", exc)
    except discord.HTTPException as exc:
        raise StepFailedOnDiscord("the prompt could not be edited") from exc


# ---------------------------------------------------------------------------
# Add Penalty modal
# ---------------------------------------------------------------------------

class AddPenaltyModal(LeagueModal, title="Add Penalty"):
    """Five-field form: session, driver, penalty value, description and justification (#720).

    The session is chosen from the round's own sessions, named as the round names them, and the
    driver from *drivers*, those in the round's results from any session, or typed where they are
    too many for a list (`driver_field`). Both are checked on submit, as the rest are: a driver
    not in the chosen session's results is refused. *use_appeals_staging* is the appeals review's
    Add Correction, which takes the same form.
    """

    def __init__(
        self,
        state: PenaltyReviewState,
        drivers: list[DriverChoice],
        *,
        use_appeals_staging: bool = False,
    ) -> None:
        super().__init__(title="Add Correction" if use_appeals_staging else "Add Penalty")
        self.state = state
        self.drivers = drivers
        self.use_appeals_staging = use_appeals_staging
        self.session_input: discord.ui.Select = discord.ui.Select(
            placeholder="The session it is for",
            required=True,
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(
                    label=session_label(stype, is_sprint=state.is_sprint), value=stype.value
                )
                for stype in state.session_types_present
            ],
        )
        self.driver_input = driver_field(drivers)
        self.penalty_input: discord.ui.TextInput = discord.ui.TextInput(
            placeholder="+5s  or  -3s  or  DSQ  or  NFA (no further action)",
            required=True,
            max_length=10,
        )
        self.description_input: discord.ui.TextInput = discord.ui.TextInput(
            placeholder="Brief description of the incident",
            required=True,
            max_length=200,
            style=discord.TextStyle.paragraph,
        )
        self.justification_input: discord.ui.TextInput = discord.ui.TextInput(
            placeholder="Why this penalty was applied",
            required=True,
            max_length=200,
            style=discord.TextStyle.paragraph,
        )
        self.add_item(discord.ui.Label(text="Session", component=self.session_input))
        self.add_item(driver_label(self.driver_input))
        self.add_item(discord.ui.Label(text="Penalty value", component=self.penalty_input))
        self.add_item(discord.ui.Label(text="Penalty description", component=self.description_input))
        self.add_item(discord.ui.Label(text="Justification", component=self.justification_input))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        # Not deferred for the queue to answer the form, as it says it is under way (#439, C54);
        # a refusal below defers first, so that it is answered as it always was.

        # The review may have moved on while the form was open (#402), whichever it stages on:
        # the penalty review, or the appeals review the round moved on to (#482).
        refusal = (
            await _appeals_review_moved_on(self.state)
            if self.use_appeals_staging
            else await _review_moved_on(self.state)
        )
        if refusal is not None:
            await interaction.response.defer(ephemeral=True)
            await refuse(interaction, refusal, what=describe_form(self))
            return

        # Both texts are published in the verdict, so neither may mention a group or carry an
        # emoji (#204).
        for label, text_input in (
            ("description", self.description_input),
            ("justification", self.justification_input),
        ):
            refusal = STEWARD_TEXT.check(label, text_input.value).refusal
            if refusal is not None:
                await refuse(
                    interaction, f"❌ {refusal}", what=describe_form(self)
                )
                return

        # The session, and the driver, chosen from the form's lists or matched from the typed name.
        session_type = SessionType(self.session_input.values[0])
        if isinstance(self.driver_input, discord.ui.TextInput):
            matched = match_typed_driver(self.drivers, self.driver_input.value)
            if isinstance(matched, str):
                await refuse(interaction, matched, what=describe_form(self))
                return
            driver_user_id = matched
        else:
            driver_user_id = int(self.driver_input.values[0])

        # Verify the driver is in the selected session's results [RES-REV-054].
        #
        # Any account the driver has held names them, and the result may stand under one
        # they have since left (issue #243). The row is found by every account of theirs,
        # and the penalty is staged under the account the row holds — which is the one it
        # is applied by — while every message names the account they use now.
        async with get_connection(self.state.db_path) as db:
            accounts = await accounts_of_in_division(db, self.state.division_id, driver_user_id)
            shown_user_id = int(
                (await current_account_map_for_division(db, self.state.division_id)).get(
                    driver_user_id, driver_user_id
                )
            )
        in_accounts = ",".join("?" for _ in accounts)
        current_time_ms: int | None = None
        current_time_penalty_s: int = 0
        driver_found = False

        if not session_type.is_qualifying:
            async with get_connection(self.state.db_path) as db:
                cursor = await db.execute(
                    f"""
                    SELECT rsr.driver_user_id,
                           rsr.base_time_ms, rsr.ingame_time_penalties_ms,
                           rsr.postrace_time_penalties_ms, rsr.appeal_time_penalties_ms
                    FROM session_results sr
                    JOIN race_session_results rsr ON rsr.session_result_id = sr.id
                    WHERE sr.round_id = ? AND sr.session_type = ? AND sr.status = 'ACTIVE'
                      AND rsr.driver_user_id IN ({in_accounts})
                    """,
                    (self.state.round_id, session_type.value, *accounts),
                )
                rsr_row = await cursor.fetchone()
                if rsr_row is not None:
                    driver_found = True
                    driver_user_id = int(rsr_row["driver_user_id"])
                    base_ms = rsr_row["base_time_ms"]
                    ingame_ms = rsr_row["ingame_time_penalties_ms"] or 0
                    postrace_ms = rsr_row["postrace_time_penalties_ms"] or 0
                    appeal_ms = rsr_row["appeal_time_penalties_ms"] or 0
                    if base_ms is not None:
                        current_time_ms = base_ms + ingame_ms + postrace_ms + appeal_ms
                    current_time_penalty_s = await seconds_carried_on(
                        db, self.state.round_id, session_type, driver_user_id
                    )
        else:
            async with get_connection(self.state.db_path) as db:
                cursor = await db.execute(
                    f"""
                    SELECT qsr.driver_user_id FROM session_results sr
                    JOIN qualifying_session_results qsr ON qsr.session_result_id = sr.id
                    WHERE sr.round_id = ? AND sr.session_type = ? AND sr.status = 'ACTIVE'
                      AND qsr.driver_user_id IN ({in_accounts})
                    """,
                    (self.state.round_id, session_type.value, *accounts),
                )
                qsr_row = await cursor.fetchone()
                driver_found = qsr_row is not None
                if qsr_row is not None:
                    driver_user_id = int(qsr_row["driver_user_id"])

        if not driver_found:
            sl = session_label(session_type, is_sprint=self.state.is_sprint)
            await _refuse_naming(
                interaction, self.state, shown_user_id,
                lambda who: f"❌ {who} was not found in the **{sl}** results.",
                what=describe_form(self),
            )
            return

        # current_time_ms and current_time_penalty_s already computed above.

        # Adjust for TIME penalties already staged in this wizard session for the
        # same driver+session — a second negative penalty must not exceed whatever
        # headroom remains after previously staged reductions.
        staging_list = (
            self.state.staged_appeals if self.use_appeals_staging else self.state.staged
        )
        current_time_penalty_s += staged_seconds(staging_list, driver_user_id, session_type)

        # Validate the penalty value
        result = validate_penalty_input(
            driver_user_id=driver_user_id,
            session_type=session_type,
            penalty_value=self.penalty_input.value,
            current_time_ms=current_time_ms,
            current_time_penalty_s=current_time_penalty_s,
        )
        if isinstance(result, str):
            await refuse(
                interaction, f"❌ {result}", what=describe_form(self)
            )
            return

        # Stage the penalty (with description and justification) and refresh.
        result.description = self.description_input.value.strip()
        result.justification = self.justification_input.value.strip()

        pl = _pen_label(result)
        sl = session_label(session_type, is_sprint=self.state.is_sprint)
        named = (await _named_drivers(self.state, [shown_user_id]))[shown_user_id]
        action = "Correction" if self.use_appeals_staging else "Penalty"
        review = "appeals" if self.use_appeals_staging else "penalty"
        await _ask_stage(
            self.state.queue,
            interaction,
            self.state,
            {"op": "penalty", "penalty": result.to_payload()},
            appeals=self.use_appeals_staging,
            doing=f"Staging a {action.lower()} in the {review} review",
            reply=f"\u2705 Staged {action}: {named} | {sl} | **{pl}**",
            # The request's name in the lines of it refused, stopped, retried or discarded names
            # the driver, whom the form's own refusals leave as "the driver"; `log_what`, the
            # staging's line, names them in its detail.
            what=f"{describe_form(self)} for {named}",
            log_what=describe_form(self),
            log_detail=[
                f"review: {review} review of round {self.state.round_number} "
                f"({self.state.division_name})",
                f"staged: {action} {pl} for <@{shown_user_id}> in {sl}",
            ],
        )


# ---------------------------------------------------------------------------
# Add Pardon modal
# ---------------------------------------------------------------------------

#: The pardon button's label, named by the refusal of a press on a round nobody was called to.
_PARDON_BUTTON = "🏳️ Attendance Pardon"

_PARDON_DESCRIPTIONS = {
    "NO_RSVP": "Never answered the check-in",
    "ABSENT": "Did not accept, and did not race",
    "NO_SHOW": "Accepted, and did not race",
}


class AddPardonModal(LeagueModal, title="Attendance Pardon"):
    """Three-field modal for staging an attendance pardon during penalty review.

    The driver is chosen from *drivers*, those the round's check-in holds a record for, or typed
    where they are too many for a list (`driver_field`); the pardon is chosen from the three
    `PARDON_LABELS`, each valued by its code; the justification is typed (#720).
    """

    def __init__(self, state: PenaltyReviewState, drivers: list[DriverChoice]) -> None:
        super().__init__()
        self.state = state
        self.drivers = drivers
        self.driver_id_input = driver_field(drivers)
        self.pardon_type_input: discord.ui.Select = discord.ui.Select(
            placeholder="Which charge to lift",
            required=True,
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(
                    label=label, value=code, description=_PARDON_DESCRIPTIONS[code]
                )
                for code, label in PARDON_LABELS.items()
            ],
        )
        self.justification_input: discord.ui.TextInput = discord.ui.TextInput(
            placeholder="Reason for granting this pardon",
            required=True,
            max_length=300,
            style=discord.TextStyle.paragraph,
        )
        self.add_item(driver_label(self.driver_id_input))
        self.add_item(discord.ui.Label(text="Pardon", component=self.pardon_type_input))
        self.add_item(discord.ui.Label(text="Justification", component=self.justification_input))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        # Not deferred for the queue to answer the form, as it says it is under way (#439, C54);
        # a refusal below defers first, so that it is answered as it always was.

        # --- The review may have moved on while the form was open [RES-REV-131] (#402) ---
        refusal = await _review_moved_on(self.state)
        if refusal is not None:
            await interaction.response.defer(ephemeral=True)
            await refuse(
                interaction, refusal, what=describe_form(self)
            )
            return

        # --- The driver, chosen from the list or matched from the typed name ---
        if isinstance(self.driver_id_input, discord.ui.TextInput):
            matched = match_typed_driver(self.drivers, self.driver_id_input.value)
            if isinstance(matched, str):
                await refuse(interaction, matched, what=describe_form(self))
                return
            driver_user_id = matched
        else:
            driver_user_id = int(self.driver_id_input.values[0])

        pardon_type = self.pardon_type_input.values[0]

        justification = self.justification_input.value.strip()
        # Refused as a penalty's texts are (#204). The log channel it reaches notifies nobody and
        # draws nothing; this keeps one rule for every text a steward types.
        refusal = STEWARD_TEXT.check("justification", justification).refusal
        if refusal is not None:
            await refuse(
                interaction, f"❌ {refusal}", what=describe_form(self)
            )
            return

        from leaguebot.framework.db.database import get_connection
        from leaguebot.core.services.drivers.driver_service import current_account_of, resolve_driver_profile_id

        async with get_connection(self.state.db_path) as db:
            # --- Resolve driver profile ID ---
            profile_id = await resolve_driver_profile_id(driver_user_id, db)
            if profile_id is None:
                await refuse(
                    interaction, f"❌ No driver profile found for <@{driver_user_id}> in this server.", what=describe_form(self)
                )
                return
            # Any account the driver has held names them; the pardon is staged, and every
            # message names them, by the one they use now (issue #243). It is matched to
            # the round through the profile, so the account it names changes nothing else.
            driver_user_id = int(await current_account_of(db, driver_user_id))

            # --- Determine attendance from session results directly.
            #     The pre-computed attended flag on the DRA row is not populated
            #     until the report approval's save, so we query results here instead.
            #     A driver is considered attended if they appear in ANY active
            #     session result for this round [ATT-PTS-001]. ---
            cursor = await db.execute(
                """
                SELECT 1 FROM (
                    SELECT rsr.driver_profile_id
                    FROM race_session_results rsr
                    JOIN session_results sr ON sr.id = rsr.session_result_id
                    WHERE sr.round_id = ? AND sr.status = 'ACTIVE'
                      AND rsr.driver_profile_id = ?
                    UNION ALL
                    SELECT qsr.driver_profile_id
                    FROM qualifying_session_results qsr
                    JOIN session_results sr ON sr.id = qsr.session_result_id
                    WHERE sr.round_id = ? AND sr.status = 'ACTIVE'
                      AND qsr.driver_profile_id = ?
                ) LIMIT 1
                """,
                (self.state.round_id, profile_id,
                 self.state.round_id, profile_id),
            )
            attended_in_results = (await cursor.fetchone()) is not None

        # --- Fetch DRA row, from attendance, whose row it is ---
        dra_row = await self.state.attendance.attendance_row_of(
            self.state.round_id, self.state.division_id, profile_id
        )
        if dra_row is None:
            await _refuse_naming(
                interaction, self.state, driver_user_id,
                lambda who: f"❌ No attendance row found for {who} in this round. "
                "Ensure results have been submitted first.",
                what=describe_form(self),
            )
            return

        attendance_id = dra_row["id"]
        rsvp_status = dra_row["rsvp_status"]

        # --- Validate pardon type against driver state [ATT-PAR-003] ---
        # A refusal names the pardon by its label and the answer by its word, never a code (#708).
        label = PARDON_LABELS[pardon_type]
        answered = (
            "never answered the check-in"
            if rsvp_status == "NO_RSVP"
            else f"answered the check-in *{CHECK_IN_WORDS[rsvp_status]}*"
        )
        if pardon_type == "NO_RSVP" and rsvp_status != "NO_RSVP":
            await _refuse_naming(
                interaction, self.state, driver_user_id,
                lambda who: f"❌ {label} pardon rejected: {who} {answered} — "
                f"a {label} pardon is for a driver who never answered.",
                what=describe_form(self),
            )
            return
        if pardon_type == "ABSENT":
            if rsvp_status not in {"NO_RSVP", "TENTATIVE", "DECLINED"}:
                await _refuse_naming(
                    interaction, self.state, driver_user_id,
                    lambda who: f"❌ {label} pardon rejected: {who} {answered} — "
                    f"an {label} pardon needs no answer, tentative or declined.",
                    what=describe_form(self),
                )
                return
            if attended_in_results:
                await _refuse_naming(
                    interaction, self.state, driver_user_id,
                    lambda who: f"❌ {label} pardon rejected: {who} is present in session results.",
                    what=describe_form(self),
                )
                return
        if pardon_type == "NO_SHOW":
            if rsvp_status != "ACCEPTED":
                await _refuse_naming(
                    interaction, self.state, driver_user_id,
                    lambda who: f"❌ {label} pardon rejected: {who} {answered} — "
                    f"a {label} pardon is for a driver who accepted.",
                    what=describe_form(self),
                )
                return
            if attended_in_results:
                await _refuse_naming(
                    interaction, self.state, driver_user_id,
                    lambda who: f"❌ {label} pardon rejected: {who} is present in session results.",
                    what=describe_form(self),
                )
                return

        # --- Check for duplicate in staged_pardons [ATT-PAR-008] ---
        duplicate = any(
            p.attendance_id == attendance_id and p.pardon_type == pardon_type
            for p in self.state.staged_pardons
        )
        if duplicate:
            await _refuse_naming(
                interaction, self.state, driver_user_id,
                lambda who: f"❌ A {PARDON_LABELS[pardon_type]} pardon for {who} is already staged.",
                what=describe_form(self),
            )
            return

        # --- Stage the pardon ---
        pardon = StagedPardon(
            driver_user_id=driver_user_id,
            driver_profile_id=profile_id,
            attendance_id=attendance_id,
            pardon_type=pardon_type,
            justification=justification,
            grantor_id=interaction.user.id,
        )
        named = (await _named_drivers(self.state, [driver_user_id]))[driver_user_id]
        # --- Ask the round's lane to stage it; the log alone shows the justification
        #     [ATT-PAR-017] ---
        await _ask_stage(
            self.state.queue,
            interaction,
            self.state,
            {"op": "pardon", "pardon": pardon.to_payload()},
            appeals=False,
            doing="Staging an attendance pardon in the penalty review",
            reply=f"\u2705 Pardon staged: {named} \u2014 **{PARDON_LABELS[pardon_type]}**",
            what=describe_form(self),
            log_what="ATTENDANCE_PARDON_STAGED",
            log_detail=[
                f"pardon: {PARDON_LABELS[pardon_type]}",
                f"driver: <@{driver_user_id}> | round: {self.state.round_number} "
                f"({self.state.division_name})",
                f"justification: {justification}",
            ],
        )


# ---------------------------------------------------------------------------
# Confirm-clear view (used by No Penalties / Confirm when list is non-empty)
# ---------------------------------------------------------------------------

class _ConfirmClearView(ConfirmOrKeepView):
    """The confirmation of clearing the staged penalty list: the shared confirm-or-keep panel.

    **🗑️ Clear and proceed with no penalties** clears the list and posts the approval question,
    two changes on the round's lane the press asks itself, so it is not an `AskOnConfirmView`;
    **Keep it** and a lapse change nothing. It closes in place, with no buttons, on either, on a
    refusal for the state of the review and on a lapse. Keep it and a lapse are each recorded
    (#482), the lapse naming the member who was asked and the cancel the member who pressed.
    *member* is the member who pressed No Penalties / Confirm, to whom the panel was posted. Both
    buttons are a league manager's.
    """

    def __init__(self, state: PenaltyReviewState, *, member: discord.abc.User) -> None:
        super().__init__(
            change_queue=state.queue,
            output_router=state.router,
            member=member,
            what=_clear_confirmation(state, "penalty"),
            about=f"results.clear.penalties:{state.round_id}",
            confirm_label="🗑️ Clear and proceed with no penalties",
            again="Press “No Penalties / Confirm” again",
            named_as_panel=True,
            timeout=60,
        )
        self.state = state

    async def _may_confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> bool:
        return await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        )

    async def _may_keep(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> bool:
        return await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        )

    async def _on_confirm(self, interaction: discord.Interaction) -> None:
        what = _button(self.confirm.label, self.state)
        if not await _require_current(interaction, self.state, what=what, panel=self):
            return
        if approval_unreachable(self.state) is not None:
            # Refused before anything is cleared: the list stands.
            await _approval_not_posted(interaction, self.state, what=what, panel=self)
            return
        # Closed before the work, not after it: the approval that follows can run past the
        # minute, and a view still listening then would record a lapse for a list that has gone.
        await self.close(interaction, CONFIRMED)
        cleared = await _staged_named(self.state, self.state.staged)
        queue = self.state.queue
        # Staged before the question is posted, not after: the staging withdraws any approval
        # question standing, and would withdraw the one about to be posted. Both are on the
        # round's lane, in this order; the press is answered by the first.
        await _ask_stage(
            queue,
            interaction,
            self.state,
            {"op": "clear"},
            appeals=False,
            doing="Clearing the staged penalties of the penalty review",
            reply="🗑️ Cleared the staged penalties; the approval question follows.",
            what=what,
            log_what=what,
            log_detail=[f"cleared: {cleared}"],
        )
        await _ask_confirm(queue, None, self.state, actor=interaction.user, what=what)


# ---------------------------------------------------------------------------
# Approval step helper
# ---------------------------------------------------------------------------

@posts_in_a_job
async def _show_approval_step(
    interaction: discord.Interaction | None, state: PenaltyReviewState
) -> list[int] | None:
    """Post an :class:`ApprovalView` message to the submission channel: the job of
    `results.review.confirm` (#439, C56), in as many messages as it needs, its buttons on the last
    (#722).

    Returns every part's id in the order posted, or None where it was not posted. *interaction* is the press that
    asked, none for the change's job. Where the submission channel cannot
    be reached nothing is posted and nothing is said here: the change's check refuses the press
    beforehand and tells the member (`_approval_not_posted`). A message Discord refuses raises,
    for the queue to stop the round's lane at the job.

    One at a time (#402): pressing **No Penalties / Confirm** again replaces the message rather
    than leaving two approvals standing, and the one posted is recorded so that its buttons can
    tell it from any other. This posts the new question and takes down nothing: the question it
    replaces stands, as the review's last one, until a step of its own after the post deletes it
    (`review_confirm_change`), so that a post Discord refuses leaves the review its old question
    (#783).

    **It warns of the sanctions its Approve applies** (#722): attendance's lines naming each
    driver approving moves to Reserve or sacks, after the pardons, whatever is staged; none on an
    amendment's, whose last stage warns.

    **It lists what its Approve commits, the attendance pardons included** (#403). It is reached
    only with no penalty staged — the prompt's own Approve takes a staged list at once — so a
    review holding only pardons, a first pass's or an amendment's, was approved on a message
    saying nothing was staged. A pardon's justification stays in the log channel, as on the
    prompt.
    """
    named = await _named_drivers(
        state, [sp.driver_user_id for sp in state.staged]
        + [p.driver_user_id for p in state.staged_pardons],
    )
    pardons = [
        f"- {named[p.driver_user_id]} — **{PARDON_LABELS[p.pardon_type]}**"
        for p in state.staged_pardons
    ]
    pardon_heading = f"**Staged Attendance Pardons ({len(pardons)}):**"
    warning = await _sanction_warning(state)
    after = ["", *warning] if warning else []
    if state.staged:
        lines = ["**Review and approve the following penalties:**", ""]
        for i, sp in enumerate(state.staged, 1):
            pl = _pen_label(sp)
            sl = session_label(sp.session_type, is_sprint=state.is_sprint)
            lines.append(f"{i}. {named[sp.driver_user_id]} | {sl} | **{pl}**")
        if pardons:
            lines += ["", pardon_heading, *pardons]
        lines += after
    elif pardons:
        lines = [
            "✅ **No penalties staged.**",
            "",
            pardon_heading,
            *pardons,
            *after,
            "",
            "Approve to move on to the appeals with no penalty applied and these pardons granted.",
        ]
    else:
        lines = [
            "✅ **No penalties staged.** "
            "Approve to move on to the appeals with no penalty applied.",
            *after,
        ]
    return await _post_approval_question(state, "\n".join(lines), ApprovalView(state=state))


@posts_in_a_job
async def _post_approval_question(
    state: PenaltyReviewState, content: str, view: discord.ui.View
) -> list[int] | None:
    """Post *content* with *view* on its last message as the review's approval question, in the
    submission channel, and record its ids on *state*, which the view's buttons read to tell it
    from any other. Both stages' questions are posted by it, the view each its own.

    **It takes down nothing.** A question standing is replaced in *state* by the new one, so that
    the old one's buttons refuse; it is left in the channel, for the caller to read before the
    post and delete by a step of its own after it (`review_confirm_change`, [ARC-CHG-020]), a
    post Discord refuses leaving the old question as it was.

    Returns every part's id in the order posted, or None where the channel cannot be reached and
    nothing is posted. A message Discord refuses raises.
    """
    ch = as_text_channel(state.bot.get_channel(state.submission_channel_id))
    if ch is None:
        return None
    parts = await post_in_owned_channel(
        ch, content, mentions=discord.AllowedMentions.none(), view=view
    )
    state.approval_message_ids = parts
    state.approval_message_id = parts[-1]
    state.bot.add_view(view, message_id=parts[-1])
    return parts


def approval_unreachable(state: PenaltyReviewState) -> str | None:
    """What the member is told where the review's submission channel cannot be reached for the
    approval question, or None where it can."""
    if as_text_channel(state.bot.get_channel(state.submission_channel_id)) is not None:
        return None
    return (
        f"\u26a0\ufe0f The approval question could not be posted: "
        f"<#{state.submission_channel_id}> could not be reached."
    )


async def _approval_not_posted(
    interaction: discord.Interaction,
    state: PenaltyReviewState,
    *,
    what: str,
    panel: OneShotView | None = None,
) -> None:
    """Tell the member the approval question could not be posted, and record the refusal; the
    reply is the closing text of the *panel* the press is on, where there is one (`refuse_on`).

    Not a fault in the bot: the submission channel is gone or out of reach, as the amend
    review's is when it cannot be posted to. The review stands as it was.
    """
    await refuse_on(interaction, approval_unreachable(state) or "", what=what, panel=panel)


# ---------------------------------------------------------------------------
# Main persistent view
# ---------------------------------------------------------------------------

#: The rows Remove buttons are placed in, and the most a prompt can carry: five to a row.
_REMOVE_ROWS = range(1, 5)
_REMOVE_SLOTS = 5 * len(_REMOVE_ROWS)


def _add_remove_buttons(view: discord.ui.View, buttons: list[tuple]) -> None:
    """Add a view's Remove buttons in rows 1 to 4, into whatever room those rows have left.

    Each is ``(label, custom_id, callback)``. Placing them by arithmetic alone — five to a row
    from row 1 — ignored the static buttons already sitting there: the penalty review keeps its
    Attendance Pardon button on row 1, so a fifth staged penalty overflowed the row and the
    view raised ``ValueError`` as it was built. A first pass needed five penalties to reach it;
    an amendment reaches it by showing back five reports the round already carries (#345).

    Discord allows twenty-five components to a message, so a list longer than the room left is
    cut short with a warning rather than failing the whole prompt: the entries beyond it are
    still listed and still applied, and removing an earlier one brings theirs into view.
    """
    used = [0] * 5
    for item in view.children:
        if item.row is not None:
            used[item.row] += item.width
    slots = [row for row in _REMOVE_ROWS for _ in range(5 - used[row])]
    if len(buttons) > len(slots):
        log.warning(
            "_add_remove_buttons: %d Remove buttons, room for %d; the rest are not shown",
            len(buttons), len(slots),
        )
    for (label, custom_id, callback), row in zip(buttons, slots):
        btn = CallbackButton(
            label=label,
            style=discord.ButtonStyle.danger,
            custom_id=custom_id,
            row=row,
            on_press=callback,
        )
        view.add_item(btn)


async def _ask_reports_approved(
    interaction: discord.Interaction,
    state: PenaltyReviewState,
    *,
    queue: ChangeQueue,
    what: str,
) -> None:
    """Ask the change queue to approve the review's reports as it stands (#439).

    The staged penalties and pardons travel in the change's payload as plain data, so what was
    staged survives a stop once it has been asked for. An amendment's report stage shares the
    screens and is a change of its own kind (`results.amendment.reports.approve`), whose payload
    carries the appeals the sessions already hold too: its save clears their records (#946).

    The queue checks the review is current, that no approval of it is in hand and that no
    amendment holds the division, and refuses in the manager's reply where one fails, naming
    *what* in the log.
    """
    if state.is_amendment:
        from leaguebot.results.services.round_amendment.amendment_stage_changes import REPORTS_KIND

        await queue.ask(
            REPORTS_KIND,
            {
                "round_id": state.round_id,
                "division_id": state.division_id,
                "round_number": state.round_number,
                "division_name": state.division_name,
                "session_types": [st.value for st in state.session_types_present],
                "staged": [penalty.to_payload() for penalty in state.staged],
                "appeals": [appeal.to_payload() for appeal in state.staged_appeals],
                "pardons": [pardon.to_payload() for pardon in state.staged_pardons],
                "prompt_message_id": state.prompt_message_id,
                "prompt_message_ids": list(state.prompt_message_ids),
                "approval_message_id": state.approval_message_id,
                "approval_message_ids": list(state.approval_message_ids),
            },
            interaction=interaction,
            what=what,
        )
        return
    from leaguebot.results.services.review.report_approval_change import KIND

    await queue.ask(
        KIND,
        {
            "round_id": state.round_id,
            "division_id": state.division_id,
            "round_number": state.round_number,
            "division_name": state.division_name,
            "staged": [penalty.to_payload() for penalty in state.staged],
            "pardons": [pardon.to_payload() for pardon in state.staged_pardons],
            "prompt_message_id": state.prompt_message_id,
            "approval_message_id": state.approval_message_id,
        },
        interaction=interaction,
        what=what,
    )


class PenaltyReviewView(LeagueView):
    """Persistent penalty review prompt view.

    The three static buttons (Add Penalty, No Penalties / Confirm, Approve)
    carry stable ``custom_id`` values so that Discord.py can route clicks
    back to this class after a bot restart.

    Dynamic Remove buttons are added per staged entry at construction time.
    They are registered per-message (``bot.add_view(view, message_id=msg.id)``),
    and the restart loses them with the state they belong to.

    **The view needs its state, and nothing registers it at start-up.** After a restart every
    button of an old prompt, the fixed ones as the Remove buttons, matches no registered view and
    reaches the shared leftover-press fallback (`leftover_press`): refused privately and recorded,
    until the reopened review deletes the old prompt.
    """

    def __init__(self, state: PenaltyReviewState) -> None:
        super().__init__(timeout=None)
        self.state = state

        # Configure static button states
        for item in self.children:
            if not isinstance(item, discord.ui.Button):
                continue
            if item.custom_id == _CID_ADD:
                item.disabled = len(state.session_types_present) == 0
            elif item.custom_id == _CID_APPROVE:
                item.disabled = len(state.staged) == 0

        if state.is_amendment:
            # **No resubmission in an amendment** (#345). It replaces every session of the round
            # and sends it back through a first-pass review — against a round already FINAL. An
            # amendment's classification is corrected in its first stage; to start again, the
            # manager cancels and runs `/results rounds amend` afresh.
            for item in list(self.children):
                if getattr(item, "custom_id", None) == _CID_RESUBMIT:
                    self.remove_item(item)

        # Dynamic Remove buttons — one per staged entry, then one per staged pardon: a
        # first pass's until its reports are approved (#356), an amendment's reopened from the
        # round (#345).
        buttons = [
            (f"Remove #{idx + 1}", f"pw_remove_{idx}", self._make_remove_cb(idx, state))
            for idx in range(len(state.staged))
        ]
        buttons += [
            (f"Remove Pardon #{idx + 1}", f"pw_pardon_remove_{idx}",
             self._make_pardon_remove_cb(idx, state))
            for idx in range(len(state.staged_pardons))
        ]
        _add_remove_buttons(self, buttons)

    def _make_remove_cb(self, idx: int, state: PenaltyReviewState):
        async def cb(interaction: discord.Interaction) -> None:
            if not await _require_lm(
                interaction, state, what=_button(f"Remove #{idx + 1}", state)
            ):
                return
            if not await _require_current(
                interaction, state, what=_button(f"Remove #{idx + 1}", state)
            ):
                return
            if idx < len(state.staged):
                removed = state.staged[idx]
                pl = _pen_label(removed)
                shown = await _shown(state, removed.driver_user_id)
                named = (await _named_drivers(state, [removed.driver_user_id]))[removed.driver_user_id]
                what = _button(f"Remove #{idx + 1}", state)
                await _ask_stage(
                    state.queue,
                    interaction,
                    state,
                    {"op": "remove", "list": "staged", "entry": removed.to_payload()},
                    appeals=False,
                    doing="Removing a staged penalty from the penalty review",
                    reply=f"🗑️ Removed: {named} | {pl}",
                    what=what,
                    log_what=what,
                    log_detail=[f"removed: {pl} for <@{shown}>"],
                )
            else:
                await refuse(
                    interaction,
                    "⚠️ That entry no longer exists (the list may have changed).",
                    what=_button(f"Remove #{idx + 1}", state),
                )
        return cb

    def _make_pardon_remove_cb(self, idx: int, state: PenaltyReviewState):
        async def cb(interaction: discord.Interaction) -> None:
            if not await _require_lm(
                interaction, state, what=_button(f"Remove Pardon #{idx + 1}", state)
            ):
                return
            # Once a first pass's reports are approved its pardons are granted, and removing
            # one would change nothing the round carries (#356, #402).
            if not await _require_current(
                interaction, state, what=_button(f"Remove Pardon #{idx + 1}", state)
            ):
                return
            if idx < len(state.staged_pardons):
                removed = state.staged_pardons[idx]
                shown = await _shown(state, removed.driver_user_id)
                named = (await _named_drivers(state, [removed.driver_user_id]))[removed.driver_user_id]
                what = _button(f"Remove Pardon #{idx + 1}", state)
                await _ask_stage(
                    state.queue,
                    interaction,
                    state,
                    {"op": "remove", "list": "pardons", "entry": removed.to_payload()},
                    appeals=False,
                    doing="Removing a staged pardon from the penalty review",
                    reply=f"🗑️ Removed pardon: {named} | {PARDON_LABELS[removed.pardon_type]}",
                    what=what,
                    log_what=what,
                    log_detail=[f"removed: {PARDON_LABELS[removed.pardon_type]} pardon for <@{shown}>"],
                )
            else:
                await refuse(
                    interaction,
                    "⚠️ That pardon no longer exists (the list may have changed).",
                    what=_button(f"Remove Pardon #{idx + 1}", state),
                )
        return cb

    @discord.ui.button(
        label="➕ Add Penalty",
        style=discord.ButtonStyle.primary,
        custom_id=_CID_ADD,
        row=0,
    )
    async def add_penalty_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not await _require_current(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        drivers = await results_drivers(self.state, guild_of(interaction))
        await interaction.response.send_modal(AddPenaltyModal(self.state, drivers))

    @discord.ui.button(
        label="No Penalties / Confirm",
        style=discord.ButtonStyle.secondary,
        custom_id=_CID_CONFIRM,
        row=0,
    )
    async def no_penalties_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not await _require_current(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not self.state.staged:
            # No penalties — advance directly to approval step; the question is posted by
            # a change on the round's lane, which refuses the press where the channel is out of reach.
            what = _button("No Penalties / Confirm", self.state)
            await _ask_confirm(
                self.state.queue,
                interaction,
                self.state,
                what=what,
                log_what=what,
                log_detail=["posted the approval question: no penalties staged"],
            )
        else:
            # Ask for explicit confirmation before clearing [RES-REV-072]
            view = _ConfirmClearView(self.state, member=interaction.user)
            await interaction.response.send_message(
                f"⚠️ You have **{len(self.state.staged)}** staged penalty(ies). "
                "Pressing **🗑️ Clear and proceed with no penalties** will discard all of them; "
                "the approval question follows. **Keep it** leaves them staged.",
                view=view,
                ephemeral=True,
            )
            view.bind(interaction.edit_original_response)

    @discord.ui.button(
        label="✅ Approve",
        style=discord.ButtonStyle.success,
        custom_id=_CID_APPROVE,
        row=0,
    )
    async def approve_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not self.state.staged:
            await refuse(
                interaction,
                "⚠️ No penalties are staged. "
                "Use **No Penalties / Confirm** to finalise without penalties.",
                what=_button(button.label, self.state),
            )
            return
        await _ask_reports_approved(
            interaction,
            self.state,
            queue=self.state.queue,
            what=_button(button.label, self.state),
        )

    @discord.ui.button(
        label="🔄 Resubmit Initial Results",
        style=discord.ButtonStyle.danger,
        custom_id=_CID_RESUBMIT,
        row=0,
    )
    async def resubmit_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not await _require_current(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        from leaguebot.results.services.submission.resubmission_changes import ask_resubmission_start

        await ask_resubmission_start(
            interaction,
            self.state,
            queue=self.state.queue,
            what=_button(button.label, self.state),
        )

    @discord.ui.button(
        label=_PARDON_BUTTON,
        style=discord.ButtonStyle.secondary,
        custom_id=_CID_PARDON,
        row=1,
    )
    async def pardon_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not await _require_current(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        drivers = await check_in_drivers(self.state, guild_of(interaction))
        if not drivers:
            await refuse(
                interaction,
                f"❌ Nobody was called to round {self.state.round_number}'s check-in, so there "
                "is no pardon to give.",
                what=_button(_PARDON_BUTTON, self.state),
            )
            return
        await interaction.response.send_modal(AddPardonModal(self.state, drivers))


# ---------------------------------------------------------------------------
# Approval view
# ---------------------------------------------------------------------------

async def _require_approval_message(
    interaction: discord.Interaction,
    state: PenaltyReviewState,
    *,
    what: str,
) -> bool:
    """Refuse, and return False, unless *interaction* is on the review's approval message (#402).

    The refusal is recorded as *what* refused, named by the caller as `_require_lm`'s is.

    Withdrawing a message takes it off the channel, but a client already showing it can still
    press it; and before this was recorded, an approval message outlived a resubmission, a
    second one posted beside it, and the review it confirmed changing under it.
    """
    message = interaction.message
    if message is not None and message.id == state.approval_message_id:
        return True
    await refuse(
        interaction,
        "❌ This approval message was withdrawn when the review changed or moved on, so it can "
        "no longer be used.",
        what=what,
    )
    return False


class ApprovalView(LeagueView):
    """Two-button approval step: Make Changes or final Approve. Like the prompt's, it is built
    with its state and registered only for the message it stands on; after a restart its buttons
    reach the shared leftover-press fallback."""

    def __init__(self, state: PenaltyReviewState) -> None:
        super().__init__(timeout=None)
        self.state = state

    @discord.ui.button(
        label="✏️ Make Changes",
        style=discord.ButtonStyle.secondary,
        custom_id=_CID_AV_MAKE_CHANGES,
    )
    async def make_changes_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not await _require_approval_message(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not await _require_current(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        what = _button(button.label, self.state)
        await _ask_stage(
            self.state.queue,
            interaction,
            self.state,
            {"op": "make_changes"},
            appeals=False,
            doing="Returning the penalty review to staging",
            reply="↩️ Returned to penalty staging. The staged list is intact.",
            what=what,
            log_what=what,
            log_detail=["withdrew the approval question; the staged list is intact"],
        )

    @discord.ui.button(
        label="✅ Approve",
        style=discord.ButtonStyle.success,
        custom_id=_CID_AV_APPROVE,
    )
    async def approve_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await _require_lm(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        if not await _require_approval_message(
            interaction, self.state, what=_button(button.label, self.state)
        ):
            return
        # Immutability guard: reject finalize on archived season
        from leaguebot.core.services.seasons.season_service import SeasonImmutableError
        from leaguebot.framework.db.database import get_connection as _gc
        try:
            async with _gc(self.state.db_path) as _db:
                facts = await season_service.round_facts_on(_db, self.state.round_id)
            if facts is not None and facts.season_status == SeasonStatus.COMPLETED:
                raise SeasonImmutableError(
                    f"Round {self.state.round_id} belongs to an archived season."
                )
        except SeasonImmutableError:
            await refuse(
                interaction,
                "❌ This season is archived (COMPLETED) and cannot be modified.",
                what=_button(button.label, self.state),
            )
            return
        await _ask_reports_approved(
            interaction,
            self.state,
            queue=self.state.queue,
            what=_button(button.label, self.state),
        )
