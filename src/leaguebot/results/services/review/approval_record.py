"""What a review's approval records, one way for the reports', the appeals' and an amendment's
(#1149). The log gives each penalty or correction applied, with its driver and reasons, and what
stood before and after for each driver sanctioned [RES-LOG-008, RES-LOG-010, RES-LOG-011]; the
audit keeps each decision with who gave it [RES-LOG-012, RES-LOG-013].

Nothing here reads or writes. The caller reads the drivers' names and the pictures of them on its
own connection (`review_state._named_drivers_on`, `review_prompts._snapshot_staged_drivers_on`),
so that a change's one save records what that save wrote.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty
from leaguebot.results.services.review.review_state import session_label
from leaguebot.results.services.review.verdict_announcement_service import describe_penalty
from leaguebot.results.services.submission.results_record import points_word

__all__ = ["decisions", "sanction_lines", "sanctioned", "sanctioned_lines"]


def sanctioned(staged: Sequence[StagedPenalty]) -> list[StagedPenalty]:
    """The entries of *staged* that sanction a driver: all but the findings of no further action
    [RES-CON-019]."""
    return [entry for entry in staged if entry.penalty_type != "NFA"]


def decisions(
    staged: Sequence[StagedPenalty], actor_id: int, when: datetime
) -> list[dict[str, Any]]:
    """*staged* as the audit keeps it: plain data, each with who gave it and when. A decision
    read back from a decided round keeps its own; one staged now takes the approver *actor_id*
    and *when*, as its verdict record does."""
    return [
        {
            **entry.to_payload(),
            "decided_by": entry.decided_by or str(actor_id),
            "decided_at": entry.decided_at or when.isoformat(),
        }
        for entry in staged
    ]


def sanction_lines(
    staged: Sequence[StagedPenalty], named: Mapping[int, str], *, noun: str, is_sprint: bool
) -> list[str]:
    """The log lines listing what an approval applied: the sanctions counted as *noun*
    ("penalties" or "corrections"), then any findings of no further action counted apart, each
    with its driver as *named* gives them, session, sanction, description and justification."""

    def listed(entries: Sequence[StagedPenalty]) -> list[str]:
        return [
            line
            for entry in entries
            for line in (
                f"    {named[entry.driver_user_id]} — "
                f"{session_label(entry.session_type, is_sprint=is_sprint)}: "
                f"{describe_penalty(entry.penalty_type, entry.penalty_seconds)}",
                f"      description: {entry.description}",
                f"      justification: {entry.justification}",
            )
        ]

    applied = sanctioned(staged)
    cleared = [entry for entry in staged if entry.penalty_type == "NFA"]
    lines = [f"  {noun} applied: {len(applied) or 'none'}", *listed(applied)]
    if cleared:
        lines += [f"  findings of no further action: {len(cleared)}", *listed(cleared)]
    return lines


def _standing(session: Mapping[str, Any]) -> str:
    scored = session["session_points"]
    return f"P{session['finishing_position']}, {scored} {points_word(scored)}"


def sanctioned_lines(
    before: Sequence[Mapping[str, Any]], after: Sequence[Mapping[str, Any]],
    named: Mapping[int, str], *, is_sprint: bool,
) -> list[str]:
    """The log lines giving each driver sanctioned their championship points, and their position
    and points in each session of the round they have a result in, *before* and *after*; none
    where no driver was sanctioned. Both are `_snapshot_staged_drivers_on`'s pictures of the same
    drivers."""
    if not after:
        return []
    was = {driver["driver_user_id"]: driver for driver in before}
    lines = ["  drivers sanctioned, before → after:"]
    for driver in after:
        old = was[driver["driver_user_id"]]
        total = driver["total_points"]
        lines.append(
            f"    {named[driver['driver_user_id']]}: {old['total_points']} → {total} "
            f"{points_word(total)} in the championship"
        )
        earlier = {session["session_type"]: session for session in old["sessions"]}
        lines += [
            f"      {session_label(SessionType(session['session_type']), is_sprint=is_sprint)}: "
            f"{_standing(earlier[session['session_type']])} → {_standing(session)}"
            for session in driver["sessions"]
        ]
    return lines
