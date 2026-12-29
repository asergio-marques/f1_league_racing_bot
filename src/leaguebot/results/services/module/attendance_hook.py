"""What a round's review asks of attendance (#439, slice 2, plan 2.6).

`AttendanceAfterReview` is the protocol the builder hands to results, whose change types take it, so
that results imports nothing of attendance: the change types call these methods and attendance
implements them (`leaguebot.attendance.services.hooks.attendance_after_review`). It is attached to the bot
as `bot.attendance_after_review` and declared on `LeagueBot`. Its duties are recording a round's
attendance and pardons, recalculating after an amendment, posting the sheet, the sanctions a
change owes, which attendance judges from the round it concerns, warning of the sanctions a change
would apply, redrawing a lineup, reading a not-held round's check-in and naming what would stop a
points amendment's recalculation.

**Each method checks attendance's switch itself and does nothing while it is off**
[ARC-MOD-020], save these: `enabled` reports the switch, `sync_hint` reads none,
`change_sanction_roles` acts whatever it says, a sanction already saved being owed its roles
[ATT-SAN-039], and so do the six reads that write nothing, which have no write to withhold
(`pardons_of_on`, `attendance_row_of`, `called_to_check_in`, `latest_scored_round`,
`recorded_pardons`, `recorded_pardons_on`). The writers read the switch on the connection they are handed. **The writers
write on the save they are handed and commit nothing**, so the round's attendance lands with the
penalties and points or not at all. **The posting methods raise** `StepFailedOnDiscord` where they
could not post, for the queue to stop on and try again.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol, TypeVar

import aiosqlite
import discord

from leaguebot.framework.models.change import PlannedStep

if TYPE_CHECKING:
    from leaguebot.results.services.review.verdict_announcement_service import AnnouncedVerdict

_Pardon = TypeVar("_Pardon")


class AttendanceAfterReview(Protocol):
    """Attendance's share of a round's review."""

    async def enabled(self) -> bool:
        """Whether attendance is on: asked by a job of results' own that serves only attendance's
        posts, the heading over a round's sanction cards, which has nothing to head once
        attendance is off."""

    async def record_on(
        self, db: aiosqlite.Connection, round_id: int, division_id: int, pardons: Any,
        now: datetime,
    ) -> None:
        """Record who attended the round, write the staged *pardons* (stamped *now*, kept if
        already there) and award the round's points, carrying every later round's running
        total on from it."""

    async def pardons_to_review(self, pardons: Sequence[_Pardon]) -> list[_Pardon]:
        """The *pardons* an amendment's review may offer the manager: all of them while
        attendance is on, none while it is off, where the approval would write none of them
        back."""

    async def rewrite_pardons_on(
        self, db: aiosqlite.Connection, round_id: int, pardons: Any, now: datetime
    ) -> None:
        """Leave the round carrying exactly *pardons*: an amendment's."""

    async def pardons_of_on(self, db: aiosqlite.Connection, round_id: int) -> Any:
        """The round's pardons as they stand, on the connection *db* the caller reads and writes
        on: an amendment's snapshot keeps what is given back, **as it is**, whatever it holds
        (attendance's own value), and hands it to `put_back_pardons_on` if the amendment is
        undone. A read writing nothing, so it acts whatever attendance's switch says."""

    async def put_back_pardons_on(
        self, db: aiosqlite.Connection, round_id: int, saved: Any
    ) -> None:
        """Leave the round carrying exactly the pardons *saved*, which `pardons_of_on` gave: the
        revert of an abandoned amendment's. Written on *db*, the caller's connection, and
        committed by the caller; **only while attendance is on**, as `rewrite_pardons_on`
        writes, so the pardons of a league that turned attendance off meanwhile stay as they
        are."""

    async def attendance_row_of(
        self, round_id: int, division_id: int, profile_id: int
    ) -> dict[str, Any] | None:
        """The attendance row of the driver *profile_id* in the round, as the pardon form needs it:
        its ``id``, which a pardon is staged against, and its ``rsvp_status``; None where the
        driver has none. A read writing nothing, so it acts whatever attendance's switch says."""

    async def called_to_check_in(self, round_id: int, division_id: int) -> list[dict[str, Any]]:
        """The drivers the round's check-in holds an attendance record for in the division, as
        rows the pardon form's driver list is made from: ``driver_profile_id``,
        ``discord_user_id``, the driver's current account, and ``test_display_name``, a test
        driver's test name, None for any other. A read writing nothing, so it acts whatever
        attendance's switch says; a round nobody has been called to gives none."""

    async def latest_scored_round(self, division_id: int) -> int | None:
        """The division's latest round with a recorded attendance total, which is where its
        current attendance sheet stands; None where it has none, and so has no sheet to correct.
        A read writing nothing, so it acts whatever attendance's switch says."""

    async def recorded_pardons(self, round_id: int) -> list[dict[str, Any]]:
        """The pardons the round has recorded, oldest first, as rows the review's staged pardons
        are rebuilt from: ``attendance_id``, ``pardon_type``, ``justification``, ``granted_by``,
        ``granted_at``, ``driver_profile_id`` and ``discord_user_id``, the driver's current
        account. A read writing nothing, so it acts whatever attendance's switch says."""

    async def recorded_pardons_on(
        self, db: aiosqlite.Connection, round_id: int
    ) -> list[dict[str, Any]]:
        """`recorded_pardons` on *db*, for an approval's audit: the pardons the round carries as
        the save has left them. A read writing nothing, so it acts whatever attendance's switch
        says."""

    async def recalculate_on(
        self, db: aiosqlite.Connection, round_id: int, division_id: int, *, rebuild: bool = True
    ) -> None:
        """Rebuild the round's attended flags from its results, in both directions [ATT-PTS-004],
        and carry the totals through every later final round: an amendment's. With *rebuild*
        False the attended flags are left as recorded and only the points and the totals are
        worked out again: a points amendment's, which changes nobody's attendance, so that a
        driver recorded as attending a round whose results hold no row for them stays attending.

        Saved on *db*, the caller's connection, and committed by the caller: the recalculation
        is one transaction with whatever else the approval writes (#187). Pardons already
        recorded are kept [ATT-PTS-016] and the totals are carried forward through every later
        approved round [ATT-PTS-023]. The sheet and the sanctions that follow are planned
        against the latest approved round of the division, where the totals now stand (#238).
        Does nothing while attendance is off."""

    async def post_sheet(
        self, round_id: int, division_id: int, *, as_text: bool,
    ) -> dict[str, Any] | None:
        """Post the division's attendance sheet as at *round_id*, which marks the sanctions
        standing against its drivers by what attendance has recorded (#711). Raises where it
        could not post; *as_text* leaves the graphic out.

        Saves and deletes nothing (#439). Gives the sheet posted and the one it replaces (`new`,
        `old`, `old_channel_id`, `channel_id`, `takes_slot`) for the job to save and to plan the
        old one's deletion, or an empty result where nothing was due; None while attendance is
        off. Raises where the division has no attendance channel, for the job to stop the queue."""

    async def record_sheet_on(
        self, db: aiosqlite.Connection, division_id: int, posted: Mapping[str, Any]
    ) -> None:
        """Save the sheet's id as the division's live sheet, on the save handed, committing
        nothing; it reads attendance's switch on *db* and writes nothing while attendance is
        off."""

    async def sanction_candidates(
        self, subject_round_id: int, division_id: int
    ) -> list[dict[str, Any]]:
        """Each driver still owed a sanction for a change concerning *subject_round_id*, the round
        the change records or corrects, which attendance judges from (none where it is the
        division's last round): a dict of ``driver_profile_id``,
        ``driver_user_id``, ``sanction`` (``"AUTOSACK"`` or ``"AUTORESERVE"``),
        ``other_divisions``, the divisions an autosack reaches, whose sheets are posted again,
        ``reserve``, whether the driver is in the division's Reserve team, and
        ``judged_round_id``, the round the sanction was judged at. Results copies a candidate
        whole and reads neither.
        A driver already sanctioned is not listed, so a sanction tried again applies only what
        is owed."""

    async def sanction_warnings(
        self, division_id: int, *, subject_round_id: int, latest_round_id: int, mode: str,
        pardons: Sequence[Any] = (),
    ) -> list[str]:
        """The lines warning of each driver the change concerning *subject_round_id* would
        sanction in the division, for results to place on its prompt, question or panel: a heading
        and one line a driver, or none where nobody is, attendance is off or no limit is set. The
        heading names the division in mode ``"points"``, whose panel carries every division's.
        *latest_round_id* is the division's latest approved round, which results reads
        (`latest_round_reached`; for a points amendment, `approval_divisions_on`'s latest round
        awaiting appeals or final), *mode* is ``"review"`` (a report approval), ``"amendment"`` (an
        amendment's last stage) or ``"points"`` (a points amendment), and *pardons* the staged
        pardons the first two count. Reads only; the change judges again when it runs, so the
        warning is advisory."""

    async def check_sanction(
        self, round_id: int, division_id: int, candidate: dict[str, Any]
    ) -> None:
        """Refuse a candidate's sanction that cannot be saved, before it is: an autoreserve in a
        division with no Reserve team, or one the capacity guards refuse. Raises
        `StepFailedOnDiscord` carrying the reason; does nothing for an autosack, and while
        attendance is off."""

    async def apply_sanction_on(
        self, db: aiosqlite.Connection, round_id: int, division_id: int,
        candidate: dict[str, Any], *, now: datetime,
    ) -> dict[str, Any] | None:
        """Save one candidate's sanction on the save handed, committing nothing, as the bot, its
        audit entry stamped with *now* (UTC), the queue's clock.

        Every read and write is on *db*, and nothing else is awaited: no role is changed and
        nothing posted. Returns ``line``, the log line the job carries, and ``roles``, None for
        a test driver, else the ``user_id`` and ``profile_id`` with the role ids to ``revoke``
        and to ``grant`` for `change_sanction_roles`. None where attendance is off, and only
        there, so None tells the job nothing was applied. Raises where the sanction does not
        apply."""

    async def change_sanction_roles(
        self, user_id: int, profile_id: int, *, revoke: list[int], grant: list[int]
    ) -> dict[str, Any]:
        """Change the roles of a driver whose sanction was saved: take *revoke* and give *grant*,
        less what the driver is entitled to as they stand now (so a retry after a manager
        placed them again keeps the roles they hold). **Acts whatever attendance's switch says**,
        which `enabled` reports and `sync_hint` never reads: a sanction already saved is owed its
        roles [ATT-SAN-039]. Raises
        `StepFailedOnDiscord` where Discord refuses, where the member cannot be fetched for any
        reason but absence, or where a role to give is no longer on the server; returns
        ``{"absent": True}`` for a member who left the server."""

    async def announce_sanction(
        self, round_id: int, division_id: int, candidate: dict[str, Any], *, as_text: bool
    ) -> AnnouncedVerdict | None:
        """Announce one candidate's sanction in the verdicts channel, beneath the banner of
        *round_id*, which is the round whose verdicts it follows. Raises where it could not
        post.

        Gives every message of the card and its channel, for the job to keep, and the lines the job
        writes to the log, from the member and the change it ran for: what the card's picture was
        drawn with and, where it went out as text in its place, why. None while attendance is
        off."""

    async def refresh_lineup(
        self, division_id: int, *, as_text: bool
    ) -> dict[str, Any] | None:
        """Post the division's lineup afresh, as text where *as_text* (a job tried again, #439).
        Raises where it could not post.

        Gives the message posted and the one it replaces (`new`, `old`, `old_channel_id`,
        `channel_id`, `division_name`, `form`), for the job to save and to plan the old one's
        deletion; None while attendance is off."""

    async def check_in_read_on(
        self, db: aiosqlite.Connection, target: dict[str, Any]
    ) -> list[PlannedStep]:
        """Plan the reading of the check-in of the round *target* names (`division_id`,
        `division_name`, `round_id` and `round_number`), for a round ended with every session
        entered as not held: called inside the save that ends it, on its connection *db*, and
        planning nothing while attendance is off.

        Only the plan is attendance's here: the job's step definition reaches the change through
        core's `cancellation_steps`, where attendance registers it."""

    async def recalculation_faults(self, season_id: int, guild: discord.Guild | None) -> list[str]:
        """What stands between the season and recalculating its attendance, as lines a league can
        read: the channels each of its divisions' attendance posting needs, a cancelled
        division's included, since an approved points amendment recalculates and reposts its
        raced rounds as a live division's. Read-only, and an empty list while attendance is off,
        where a league must not be refused for a channel it never configured. *guild* is the
        league's server, None where it is not in the cache."""

    async def sync_hint(self, division_id: int, round_id: int) -> str:
        """The line telling a manager how to finish sanctions that did not all apply."""
