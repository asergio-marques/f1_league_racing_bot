"""review_state.py — What a penalty review holds, and when it has moved on.

The in-memory state threaded through both stages of a round's review
(:class:`PenaltyReviewState`, with the :class:`StagedPardon` it stages), the reviews held for
the change queue to apply a staging to, the wording that names staged and applied penalties, and
the checks that say a review's buttons no longer act: the round's reports or appeals are being
approved, or the round has left the stage the review is for.  Nothing here builds a view.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.server_config import ServerConfig
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.services.drivers.driver_service import (
    current_account_map_for_division, driver_test_names_on,
)
from leaguebot.core.services.seasons import season_service
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.results.utils.results_formatter import format_session_label

#: What reads the league's server configuration, handed to a review's views so that none looks the
#: service up on the bot.
ReadServerConfig = Callable[[], Awaitable[ServerConfig | None]]

#: A pardon's type as a manager reads it, by the code it is stored under. Results keeps its own
#: copy of the three types (it may not import attendance's models), tied to the CHECK list and to
#: attendance's `PardonType` by `test_a_pardon_s_types_match_the_enum` (#720, #708).
PARDON_LABELS = {"NO_RSVP": "No-RSVP", "ABSENT": "Absence", "NO_SHOW": "No-show"}

#: A check-in answer as a manager reads it, by the code it is stored under, and `NO_RSVP` for a
#: driver who never answered. Results keeps its own copy, tied to attendance's `STATUS_WORDS` by
#: `test_a_check_in_answer_s_values_match_the_enum` (#720, #708).
CHECK_IN_WORDS = {
    "NO_RSVP": "no answer",
    "ACCEPTED": "accepted",
    "TENTATIVE": "tentative",
    "DECLINED": "declined",
}


def session_label(stype: SessionType, *, is_sprint: bool) -> str:
    """A session as the round names it: "Qualifying" and "Race" on a normal round, "Feature
    Qualifying" and "Feature Race" beside the sprint's own on a sprint round (#720)."""
    return format_session_label(stype, is_sprint=is_sprint)


# ---------------------------------------------------------------------------
# Attendance pardon staging dataclass
# ---------------------------------------------------------------------------

@dataclass
class StagedPardon:
    """In-memory representation of a staged attendance pardon."""
    driver_user_id: int       # Discord user ID (display / audit)
    driver_profile_id: int    # FK — driver_profiles.id
    attendance_id: int        # FK — driver_round_attendance.id
    pardon_type: str          # 'NO_RSVP' | 'ABSENT' | 'NO_SHOW'
    justification: str
    grantor_id: int           # Discord user ID of staging admin
    #: When a pardon read back from the round was granted, so that an amendment writing it out
    #: again keeps the time as well as the grantor (#345). None for one staged now.
    granted_at: str | None = None

    def to_payload(self) -> dict[str, Any]:
        """This staged pardon as plain data, for the payload of a change on the queue (#439)."""
        return {
            "driver_user_id": self.driver_user_id,
            "driver_profile_id": self.driver_profile_id,
            "attendance_id": self.attendance_id,
            "pardon_type": self.pardon_type,
            "justification": self.justification,
            "grantor_id": self.grantor_id,
            "granted_at": self.granted_at,
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "StagedPardon":
        """The staged pardon `to_payload` gave."""
        return cls(
            driver_user_id=int(payload["driver_user_id"]),
            driver_profile_id=int(payload["driver_profile_id"]),
            attendance_id=int(payload["attendance_id"]),
            pardon_type=payload["pardon_type"],
            justification=payload["justification"],
            grantor_id=int(payload["grantor_id"]),
            granted_at=payload.get("granted_at"),
        )


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

@dataclass
class PenaltyReviewState:
    """Mutable state threaded through every step of the penalty review wizard."""
    round_id: int
    division_id: int
    submission_channel_id: int
    session_types_present: list[SessionType]
    db_path: str
    bot: LeagueBot
    #: The change queue the review's buttons and forms ask their changes of, handed in by whoever
    #: builds the state, so that a view never looks it up on the bot.
    queue: ChangeQueue
    #: Reads the league's server configuration, handed in with the queue, which the tier check of
    #: every button reads the roles from, so that a view never looks the service up on the bot.
    server_config: ReadServerConfig
    #: The output router the review's presses write their log lines through, handed in with the
    #: queue, so that a view never looks it up on the interaction's client.
    router: OutputRouter
    #: Attendance's share of the review, handed in with the router, which the pardon form reads
    #: the driver's attendance row through, so that a view never looks it up on the bot.
    attendance: AttendanceAfterReview
    staged: list[StagedPenalty] = field(default_factory=list)
    staged_appeals: list[StagedPenalty] = field(default_factory=list)
    staged_pardons: list[StagedPardon] = field(default_factory=list)
    #: The prompt, the appeals prompt and the approval question each run to as many messages as
    #: their text needs (#722): the `*_ids` hold every part in the order posted, and the id
    #: without the *s* the last, the one carrying the buttons, which a button's refusal on a
    #: replaced message compares.
    prompt_message_id: int | None = None
    prompt_message_ids: list[int] = field(default_factory=list)
    appeals_prompt_message_id: int | None = None
    appeals_prompt_message_ids: list[int] = field(default_factory=list)
    #: The approval message **No Penalties / Confirm** posted, while it stands (#402). Its buttons
    #: act only while they sit on this message; see :func:`_take_down_approval`.
    approval_message_id: int | None = None
    approval_message_ids: list[int] = field(default_factory=list)
    round_number: int = 0
    division_name: str = ""
    #: True where this review is an **amendment replaying a settled round**, not the round's
    #: first pass through review (#345).
    #:
    #: The stages are the same and the views are the same; what differs is what approving one
    #: means. A first pass moves the round on — report review sets `AWAITING_APPEAL_VERDICTS`,
    #: appeal review sets `FINAL`, refreshes the division's status and may wind the season
    #: down. An amended round is *already* FINAL, so replaying those transitions would move a
    #: settled round backwards and forwards through states it has long since left, and could
    #: finish a division or wind down a season a second time.
    #:
    #: Read by the finalisers, which hand an amendment's stages to functions of their own.
    is_amendment: bool = False
    #: False where not all of the round's interim results and standings stand posted, a table held
    #: back by another round's amendment or discarded: the report prompt says so, and every redraw
    #: of it reads this.
    results_posted: bool = True
    #: True where the round is a sprint round, which is how its sessions are named: "Feature
    #: Race" beside the sprint's own, where a normal round's are "Qualifying" and "Race" (#720).
    #: Read from the round's format wherever a review's state is built, `session_label` names
    #: a session by it.
    is_sprint: bool = False


async def _staged_named(state: PenaltyReviewState, penalties: list[StagedPenalty]) -> str:
    """The penalties as a log line names them: "+5s for <@1>, DSQ for <@2>".

    A driver is named by the account they use now (`_shown`), as the Remove presses read it.
    """
    named = []
    for sp in penalties:
        shown = await _shown(state, sp.driver_user_id)
        named.append(f"{_pen_label(sp)} for <@{shown}>")
    return ", ".join(named)


def _staged_refusal(staged: list[StagedPenalty], *, appeals: bool) -> str | None:
    """Why a stage cannot be confirmed with nothing applied, saying how many entries are staged on
    it, or None where none is [RES-REV-072], [RES-REV-115]. *appeals* names the entries
    corrections. A staged pardon is not counted."""
    if not staged:
        return None
    one, many = ("correction", "corrections") if appeals else ("penalty", "penalties")
    if len(staged) == 1:
        return f"⚠️ 1 {one} is staged. Remove it, or press **✅ Approve** to apply it."
    return (
        f"⚠️ {len(staged)} {many} are staged. Remove them, or press "
        "**✅ Approve** to apply them."
    )


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _pen_label(sp: StagedPenalty) -> str:
    """Format a staged penalty as a human-readable string.

    A disqualification and no further action carry no seconds, and are labelled by the word the
    manager typed (#138).
    """
    if sp.penalty_type in ("DSQ", "NFA"):
        return sp.penalty_type
    assert sp.penalty_seconds is not None
    return f"+{sp.penalty_seconds}s" if sp.penalty_seconds > 0 else f"{sp.penalty_seconds}s"


def _entries_named(staged: list[StagedPenalty], places: list[int]) -> str:
    """The entries at *places* as a refusal names them, by the number on their Remove button and
    their seconds, in the order given: "#3 (**-5s**) and #2 (**-10s**)"."""
    named = [f"#{place + 1} (**{_pen_label(staged[place])}**)" for place in places]
    if len(named) == 1:
        return named[0]
    return f"{', '.join(named[:-1])} and {named[-1]}"


async def _shown(state: PenaltyReviewState, driver_user_id: int) -> int:
    """The account a message names *driver_user_id*'s driver by: the one they use now.

    A staged penalty carries the account its result row stands under, which is what applies
    it; the driver may have moved on from that account since (issue #243).
    """
    async with get_connection(state.db_path) as db:
        current_of = await current_account_map_for_division(db, state.division_id)
    return current_of.get(driver_user_id, driver_user_id)


async def _named_drivers(
    state: PenaltyReviewState, driver_user_ids: Iterable[int],
) -> dict[int, str]:
    """How a review names each of *driver_user_ids*' drivers, keyed by the account given.

    By the account they use now, as `_shown` (issue #243), and a driver test mode created by its
    test name beside the mention, `<@id> (Bruno Bianchi)`: such a driver has no Discord account, so
    a mention alone shows as an unknown user (#706). A real driver is named by mention alone.
    Every staged list a penalty or appeals review draws, the approval question's among them, and
    the reply to each press, a refusal among them, name their drivers through here; the attendee list
    names its own the same way. A log line keeps the mention alone, save that of a refusal a
    change's check gives (a removal's, or an amendment's approval's [RES-AMD-087]), which holds the
    reply and so the test name, and those that name a queued Add Penalty or Add Correction request.
    Read on one connection, however many.
    """
    ids = list(dict.fromkeys(driver_user_ids))
    if not ids:
        return {}
    async with get_connection(state.db_path) as db:
        return await _named_drivers_on(db, state.division_id, ids)


async def _named_drivers_on(
    db: aiosqlite.Connection, division_id: int, driver_user_ids: Iterable[int],
) -> dict[int, str]:
    """`_named_drivers` for a caller that holds no review, such as an amendment's approval check:
    read on *db*, for the drivers of the division."""
    current_of = await current_account_map_for_division(db, division_id)
    shown = {uid: int(current_of.get(uid, uid)) for uid in driver_user_ids}
    names = await driver_test_names_on(db, sorted(set(shown.values())))
    named = {}
    for uid, current in shown.items():
        name = names.get(current)
        named[uid] = f"<@{current}>" + (f" ({name})" if name else "")
    return named


#: What a review answers while its reports are being approved (#402).
_BEING_APPROVED = (
    "⏳ This round's reports are being approved. Its appeals review is posted below once they are."
)


#: What a review answers while its appeals are being approved (#482).
_APPEALS_BEING_APPROVED = "⏳ This round's appeals are being approved."


async def _review_moved_on(state: PenaltyReviewState) -> str | None:
    """Why this review can no longer be acted on, or None while it can (#402).

    Every control of the review acts on *state*, which is held in memory and outlives the stage
    it was built for. The prompt and the approval message stayed on screen, and worked, through a
    resubmission, through the appeals stage and while an approval was still being applied — so a
    manager could approve results already being replaced, approve the reports a second time, or
    be told a penalty was removed when it had been applied. Every control asks this first.

    A first pass is current while all four hold:

    - its reports are not already being approved: no `results.reports.approve` of the round is in
      hand on the change queue, **a stopped one included** (#439). The approval is a change, and
      the queue, not this review's memory, says it is closing;
    - the round still awaits its report verdicts. Approved, it waits on appeals, and a round
      that has ended has nothing left to review. This is what closes its pardons: they
      are written when the reports are approved;
    - no resubmission is collecting, which replaces the results this review is of;
    - its prompt is the one the channel records. Every review posts a prompt of its own and
      records it, so a review whose prompt has been replaced — by a cancelled or completed
      resubmission, or by restart recovery — is an old one, whatever its state still holds.

    The last three are :func:`review_stage_refusal`, which the approval's own check asks as well.

    An amendment's round is FINAL throughout, so none of that applies to it. Its review closes
    once its reports are approved, **pardons included**, as a first pass's does (decided
    2026-09-23, #402). Its pardons stayed open until its appeals were approved, because that is
    when an amendment writes them; they are still written then, with everything else it commits,
    so that a revert has nothing to take back (#345) — but they are changed in the report stage
    alone.

    **One race is left open.** A resubmission records itself only after logging what it
    discards, so an approval pressed in that moment passes the check. The window is one log post
    wide, and both buttons would have to be pressed inside it.
    """
    if state.is_amendment:
        # Read from the amendment's row (#439): the stage was approved once its save was made,
        # whichever process asks, and it is a change the queue carries out and resumes.
        async with get_connection(state.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT reports_approved_at FROM round_amend_channels WHERE round_id = ?",
                    (state.round_id,),
                )
            ).fetchone()
        if row is None or row["reports_approved_at"] is None:
            return None
        return (
            "❌ This amendment's reports are already approved, so neither they nor its pardons "
            "can be changed any more. Its appeals are reviewed below."
        )
    from leaguebot.framework.services.queue.queue_records import unfinished
    from leaguebot.results.services.review.report_approval_change import KIND

    if any(p.get("round_id") == state.round_id for p in await unfinished(state.db_path, [KIND])):
        return _BEING_APPROVED
    return await review_stage_refusal(state.db_path, state.round_id, state.prompt_message_id)


async def review_stage_refusal(
    db_path: str, round_id: int, prompt_message_id: int | None
) -> str | None:
    """Why a first pass's review is no longer at its report stage, or None while it is: the round
    awaits its report verdicts, no resubmission is collecting, and *prompt_message_id* is the
    prompt the channel records. Read from the database alone, so the approval's check and a
    control's check read one rule."""
    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)
        cursor = await db.execute(
            "SELECT resubmitting, prompt_message_id FROM round_submission_channels "
            "WHERE round_id = ? AND closed = 0",
            (round_id,),
        )
        row = await cursor.fetchone()
    status = facts.status if facts is not None and row is not None else None
    if status == RoundStatus.AWAITING_APPEAL_VERDICTS:
        return (
            "❌ This round's post-race penalties have already been approved, and its pardons "
            "with them. Its appeals are reviewed below; a decision already applied is changed "
            "with `/results rounds amend` once the round is final."
        )
    if row is None or status != RoundStatus.AWAITING_REPORT_VERDICTS:
        return "❌ This round's penalty review is over, so nothing here can be changed."
    if row["resubmitting"]:
        return (
            "❌ This round's results are being resubmitted. The penalty review is posted again "
            "once every session is in, or when the resubmission is cancelled."
        )
    if row["prompt_message_id"] != prompt_message_id:
        return (
            "❌ This penalty review has been replaced by a newer one in this channel. "
            "Use that one."
        )
    return None


async def _appeals_review_moved_on(state: PenaltyReviewState) -> str | None:
    """Why the appeals review can no longer be acted on, or None while it can (#482).

    The appeals prompt and its clear confirmation outlive the stage they were built for, as the
    penalty review's do (:func:`_review_moved_on`): pressed after the appeals were approved, or
    while they are being approved, a control staged a correction that would never be applied, or
    cleared a list already being applied. Every control of the appeals review asks this first.
    It is current while its appeals are not being approved and the round still awaits its
    appeal verdicts. An amendment's appeals stage keeps the rule it had, none here.

    The appeals are being approved while a `results.appeals.approve` of the round is in hand on
    the change queue, **a stopped one included** (#439): the approval is a change, and the queue,
    not this review's memory, says it is closing. The rest is :func:`appeals_stage_refusal`,
    which the approval's own check asks as well.

    Once the approval is done the round is final, and the rest refuses.
    """
    if state.is_amendment:
        return None
    from leaguebot.framework.services.queue.queue_records import unfinished
    from leaguebot.results.services.review.appeals_approval_change import KIND

    if any(
        p.get("round_id") == state.round_id for p in await unfinished(state.db_path, [KIND])
    ):
        return _APPEALS_BEING_APPROVED
    return await appeals_stage_refusal(
        state.db_path, state.round_id, state.appeals_prompt_message_id
    )


async def appeals_stage_refusal(
    db_path: str, round_id: int, prompt_message_id: int | None
) -> str | None:
    """Why a first pass's review is no longer at its appeals stage, or None while it is: the round
    still awaits its appeal verdicts, and *prompt_message_id* is the appeals prompt the channel
    records. Read from the database alone, so the approval's check and a control's check read
    one rule.

    A prompt is compared only where both ids are known: a round whose prompt a run from before the
    appeals prompt was recorded posted has none stored, and a state built without one carries none.
    """
    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)
        cursor = await db.execute(
            "SELECT appeals_prompt_message_id FROM round_submission_channels WHERE round_id = ?",
            (round_id,),
        )
        row = await cursor.fetchone()
    if facts is None or facts.status != RoundStatus.AWAITING_APPEAL_VERDICTS:
        return "❌ This round's appeals review is over, so nothing here can be changed."
    stored = row["appeals_prompt_message_id"] if row is not None else None
    if stored is not None and prompt_message_id is not None and stored != prompt_message_id:
        return (
            "❌ This appeals review has been replaced by a newer one in this channel. "
            "Use that one."
        )
    return None


# ---------------------------------------------------------------------------
# The review a staging is applied to
# ---------------------------------------------------------------------------

#: The review each round's stage is held in, by (round, appeals): what the form or press that
#: stages hands over, for the staging change to apply its item to when its turn comes. Held for
#: the change only; the review's views and forms hold it for the manager.
_HELD_REVIEWS: dict[tuple[int, bool], "PenaltyReviewState"] = {}


def hold_review(state: "PenaltyReviewState", *, appeals: bool) -> None:
    """Hand the review a staging is asked for to the change that will apply it (#439, C54)."""
    _HELD_REVIEWS[(state.round_id, appeals)] = state


def held_review(round_id: int, *, appeals: bool) -> "PenaltyReviewState | None":
    """The review last handed to `hold_review` for the round's stage, or None, as after a
    restart."""
    return _HELD_REVIEWS.get((round_id, appeals))


def clear_held_reviews() -> None:
    """Drop every review handed to a staging change, as `/bot pack` and `/bot factory-reset` do
    with the rest of what the bot holds in memory (`clear_in_memory_state`)."""
    _HELD_REVIEWS.clear()


async def latest_round_reached(db: aiosqlite.Connection, round_id: int, division_id: int) -> int:
    """The last round the attendance cascade from *round_id* reaches: the division's latest round
    after it that is awaiting appeals or final, or *round_id* where there is none."""
    later = [
        r for r in await season_service.rounds_from_on(db, division_id, round_id)
        if r.id != round_id
        and r.status in (RoundStatus.AWAITING_APPEAL_VERDICTS.value, RoundStatus.FINAL.value)
    ]
    return later[-1].id if later else round_id
