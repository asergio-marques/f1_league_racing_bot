"""What every request to arm a round's timed work again shares.

A league manager's `/round rearm` is carried out as the bot's re-arming after a refused
cancellation is (`round_amend_change.round_rearm_change`); this module holds the words that
tell the two apart and the stages of a season in which a manager's request is carried out.
"""
from __future__ import annotations

from leaguebot.core.models.season import ONGOING_STAGES, SeasonStage

__all__ = ["REARM_COMMAND", "REARM_STAGES"]

#: The command a re-arming asked for by a league manager names in its payload, as a refused
#: `/round cancel` names the cancellation. It tells the two askers apart: only this one is judged
#: for what the round owes when it runs, and for the season's stage.
REARM_COMMAND = "/round rearm"

#: The stages of a season in which a request to arm a round's timed work again is carried out:
#: while it is raced, and while it is pending completion, where only the next-day clean-ups of a
#: finished round can still be owed.
REARM_STAGES: frozenset[SeasonStage] = ONGOING_STAGES | {SeasonStage.PENDING_COMPLETION}
