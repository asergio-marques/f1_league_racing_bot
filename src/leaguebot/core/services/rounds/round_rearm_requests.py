"""What every request to arm a round's timed work again shares.

A league manager's `/round rearm` is carried out as the bot's re-arming after a refused
cancellation is (`round_amend_change.round_rearm_change`); this module holds the words that
tell the two apart and the stages of a season in which a manager's request is carried out.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from leaguebot.core.models.season import ONGOING_STAGES, SeasonStage, SeasonStatus
from leaguebot.core.services.seasons.season_end_changes import season_end_in_hand, season_end_refusal
from leaguebot.framework.services.queue.change_types import CheckContext

if TYPE_CHECKING:
    from leaguebot.core.services.seasons.season_service import SeasonService

__all__ = [
    "DISCARD_WARNING",
    "REARM_COMMAND",
    "REARM_NOTHING",
    "REARM_STAGES",
    "not_armed_again",
    "rearm_season_refusal",
]

#: The command a re-arming asked for by a league manager names in its payload, as a refused
#: `/round cancel` names the cancellation. It tells the two askers apart: only this one is judged
#: for what the round owes when it runs, and for the season's stage.
REARM_COMMAND = "/round rearm"

#: The stages of a season in which a request to arm a round's timed work again is carried out:
#: while it is raced, and while it is pending completion, where only the next-day clean-ups of a
#: finished round can still be owed.
REARM_STAGES: frozenset[SeasonStage] = ONGOING_STAGES | {SeasonStage.PENDING_COMPLETION}

#: What the stop notice of a re-arming's judging or arming says a Discard leaves: a re-arming that
#: can be discarded is put right by asking for it again once the fault is cleared.
DISCARD_WARNING = (
    "A Discard leaves this round's timed work as it stands, perhaps with none: run `/round rearm` "
    "for it once the fault is cleared."
)


def not_armed_again(number: object, division: str) -> str:
    """How a re-arming whose judging or arming a league admin discarded names its round: not
    armed, and what puts it right."""
    return (
        f"the timed work of round {number} in **{division}** was not armed again, and a league "
        "admin discarded it; run `/round rearm` once the fault is cleared"
    )

#: What a league manager is told of a round with no timed work left to arm: *called* is "Round N in
#: **Division**".
REARM_NOTHING = "✅ {called} had no timed work left to arm. Nothing was changed."


async def rearm_season_refusal(
    ctx: CheckContext, seasons: "SeasonService", *, command: str = REARM_COMMAND
) -> str | None:
    """The refusal of a member's request to arm timed work again, which its season gives, or None.

    In the order a cancellation's check makes them: the season's own end in hand, naming its job,
    judged only as the request is asked (`CheckContext.change_id` is None); then a season that is
    not being raced or pending completion, and one archived. *command* is the command the member
    typed, "/round rearm" or "/season rearm".
    """
    season = await seasons.get_confirmed_season()
    if season is not None and ctx.change_id is None:
        hand = await season_end_in_hand(ctx.db_path, season.id)
        if hand is not None:
            return season_end_refusal(None, hand, season.season_number)
    if season is None or season.stage not in REARM_STAGES:
        latest = await seasons.get_season_for_server()
        if latest is not None and latest.status in (SeasonStatus.COMPLETED, SeasonStatus.CANCELLED):
            return f"❌ Season {latest.season_number} is archived and cannot be modified."
        return (
            f"❌ `{command}` is available only while the season is ongoing or pending completion."
        )
    return None
