"""What an amendment to a round costs its check-in: attendance's part of the judgement.

Core judges an amendment's own rules and asks each module for its part (`amendment_judged`,
answered by `check_in_amendment`). The check-in's part is whether each of its windows (the call,
the last notice, the deadline) would have run already were the round always to have stood at its
new moment: where it would, what was posted stands, and where it would not, it is armed again for
the new moment. The call is the exception: where its moment has passed and the deadline has not, it
is posted at once where none stands, or posted again where one does, and the confirmation says
which. A round brought inside its deadline is refused, for a check-in that opens and closes in the
same instant asks a question nobody can answer. A round *moved* so that its call's moment has
passed is refused too where its last notice's moment has passed or its last notice is posted, for
drivers could not be expected to answer a call so late; a circuit or format corrected without
moving the round is not.

The arming of the round is not told here which windows had passed: it judges for itself whether
the call or the deadline has (`check_in_amendment.amendment_posts`), at the same moments
(`check_in_moments`), and the job that posts the call judges it once more as it runs. Both run
later than this, after a wait or a stop of the queue at times, and either can fall due in between
[ATT-CHG-027].

**Pure by design**: no database, no Discord, and ``now`` passed in rather than read from the wall
clock. The windows are the lead times the module is configured with, or none where it is off, in
which case the round has no check-in to lose and none of its windows are judged.
"""
from __future__ import annotations

from datetime import datetime

from leaguebot.core.models.amendment import AmendmentPart
from leaguebot.attendance.models.attendance import AttendanceWindows
from leaguebot.attendance.services.check_in.check_in_leads import check_in_moments


def judge_check_in(
    *,
    moment: datetime,
    now: datetime,
    windows: AttendanceWindows | None,
    called: bool,
    notified: bool,
    moved: bool,
) -> AmendmentPart:
    """The check-in's part of an amendment that leaves the round at *moment*, judged at *now*.

    Args:
        moment:   The round's moment once amended.
        now:      The moment to judge against. Never the wall clock.
        windows:  The check-in lead times, or None where attendance is off.
        called:   Whether a check-in call stands for the round.
        notified: Whether the round's last notice has been posted.
        moved:    Whether the amendment moves the round, rather than correcting its circuit or
                  format where it stands.

    Returns:
        An `AmendmentPart`. It keeps ``reopened``, whether the amendment reopens the check-in:
        with attendance on, an allowed amendment always does, one whose deadline has passed being
        refused. It refuses an amendment whose deadline has passed, and a *moved*
        round whose call's moment has passed and whose last notice is posted or its moment passed,
        the one most specific refusal being given. It warns where the call's moment has passed and
        the amendment is allowed: that the call is posted at once, or the call standing posted
        again. Refusals never change what is kept, which the re-arming of a round reads alone.
    """
    refusals: list[str] = []
    warnings: list[str] = []
    reopened = False
    if windows is not None:
        # ``<=`` rather than ``<``: a window falling exactly now counts as having passed, the same
        # threshold `approval_window_service` holds to, so the two cannot disagree about a single
        # round. A deadline of 0 hours is the round's own start time, the documented meaning of
        # the setting, not an absent window.
        moments = check_in_moments(moment, windows)
        call_passed = moments["rsvp_notice"] <= now
        deadline_passed = moments["rsvp_deadline"] <= now
        # Absent from the moments where the last notice is 0 hours: no last notice at all.
        last_notice = moments.get("rsvp_last_notice")
        reopened = not deadline_passed

        # A check-in that would open and close in the same instant asks a question nobody can
        # answer, and the round would be recorded afterwards as perfect attendance for the whole
        # division. This is the one refusal the moment itself earns for any amendment.
        if deadline_passed:
            refusals.append(
                "The check-in deadline for that moment has already passed, so the round would "
                "have no check-in at all. Move it further out, or shorten the deadline."
            )
        elif call_passed:
            # Drivers cannot be expected to answer a call posted at once in good time where the
            # last notice has gone out or would already have: such a move is refused. Correcting
            # a circuit or a format where the round stands is the league's remedy, and is not.
            if moved and last_notice is not None and notified:
                refusals.append(
                    "The check-in last notice for this round has already been posted, so its "
                    "check-in cannot be run again this close to the race. Move it far enough "
                    "out that its check-in call is still to come."
                )
            elif moved and last_notice is not None and last_notice <= now:
                refusals.append(
                    "The check-in last notice for that moment has already passed, so drivers "
                    "would have no time left to answer the check-in. Move it further out, or "
                    "shorten the last notice."
                )
            elif called:
                warnings.append(
                    "The check-in call for that moment is already due, so the call already "
                    "posted will be posted again at once, carrying what changed and keeping "
                    "every answer given to it."
                )
            else:
                warnings.append(
                    "The check-in call for that moment is already due, so it will be posted at "
                    "once."
                )
    return AmendmentPart(
        refusals=tuple(refusals), warnings=tuple(warnings), kept={"reopened": reopened}
    )
