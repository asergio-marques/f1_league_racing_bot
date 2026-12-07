"""What every request to arm a round's timed work again shares.

A league manager's `/round rearm` is carried out as the bot's re-arming after a refused
cancellation is (`round_amend_change.round_rearm_change`); this module holds the words that
tell the two apart and the stages of a season in which a manager's request is carried out.
"""
from __future__ import annotations

from leaguebot.core.models.season import ONGOING_STAGES, SeasonStage

__all__ = ["DISCARD_WARNING", "REARM_COMMAND", "REARM_STAGES", "not_armed_again"]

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
