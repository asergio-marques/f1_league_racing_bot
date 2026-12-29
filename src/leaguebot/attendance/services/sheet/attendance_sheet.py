"""A division's attendance sheet: the rows it lists, the graphic and text it is drawn as, and its posting.

`post_attendance_sheet` posts a new sheet that replaces the prior one, `_sheet_rows` and
`_opening_attendance_rows` choose the drivers it lists, `_sheet_attachment` and `_round_grid` draw
it, and `record_sheet_on` saves the one posted as the division's live one. The change that asks for
a sheet is in `sheet_posting`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Mapping, Sequence, Set
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.attendance.models.attendance import SanctionKind
from leaguebot.attendance.stores import attendance_settings_store
from leaguebot.attendance.services.scoring import attendance_scoring
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    DrawnKept,
    PictureMissed,
    StepFailedOnDiscord,
    TextOutcome,
)
from leaguebot.core.models.classification_occasion import ClassificationOccasion
from leaguebot.core.models.round import RoundFormat, RoundStatus
from leaguebot.core.models.team import SeatHolder
from leaguebot.core.services.drivers.driver_service import driver_identities_on
from leaguebot.core.services.drivers.team_service import TeamService
from leaguebot.core.models.fault_source import FaultWords, source_of
from leaguebot.core.models.season import SeasonStage
from leaguebot.core.services.modules.image_drawing import why_not_drawn, with_host_remedy
from leaguebot.core.services.seasons.season_service import (
    RoundFacts,
    division_on,
    division_rounds_in_order_on,
    live_season_on,
    round_facts_on,
    season_divisions_on,
)
from leaguebot.image.models.attendance_drawing import SANCTION_ANNOTATIONS
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.framework.services.posting.standing_post_handler import post_standing
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS, describe_fault
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.results.services.standings.standings_service import order_drivers

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing


log = logging.getLogger(__name__)


def after_round_order(
    totals: Mapping[int, int | None],
    seats: Mapping[int, tuple[int, str]],
    names: Mapping[int, str],
) -> list[int]:
    """The keys of *totals* in the order of a sheet after a round and of the final one: most
    attendance points first, drivers level on points as the standings' final tiebreak orders
    them: by team, a named team before the reserve team and the reserve team before no seat, then
    by driver, then by identifier. The textual sheet is ordered by this, and whatever draws the
    sheet is handed its rows in this order. The opening sheet, all on nought, is ordered by it too.

    *seats* maps a driver to ``(team rank, team name)``, as results' `order_drivers` takes them:
    rank 0 a named team, 1 the reserve team; a driver absent from it holds no seat. *names* are
    the names the sheet draws, by the same keys.

    The order is results' own `order_drivers`, called with the attendance points and no finishes,
    so that only the points and then the final tiebreak decide: the countback and the step for
    having taken part in a session are the standings' alone and do not apply to attendance. A step
    added to `order_drivers` after the points would reach this sheet too, which
    `test_drivers_level_on_points_are_ordered_by_the_standings_final_tiebreak` pins."""
    return order_drivers(
        totals,
        points={key: total or 0 for key, total in totals.items()},
        finish_counts={},
        first_finish_rounds={},
        participants=(),
        seats=seats,
        names=names,
    )


@posts_in_a_job
async def post_attendance_sheet(
    bot: LeagueBot,
    guild: discord.Guild,
    db_path: str,
    round_id: int,
    division_id: int,
    occasion: ClassificationOccasion = ClassificationOccasion.AFTER_ROUND,
    *,
    as_text: bool = False,
    drawing: ImageDrawing | None = None,
    driver_names_read: AwaitedHook | None = None,
    season_cancelled: bool = False,
) -> PostedSheet | None:
    """Post a new sheet to the division's attendance channel, which replaces the prior one.

    **This posts and nothing else** (#439): it saves no id and deletes no message. It returns
    the `PostedSheet` (the message posted, its channel, the sheet it replaces, whether the
    occasion takes the division's live slot, and a line for each fault the graphic fell back from or
    notice its render reported) for the job to save with its mark
    (`record_sheet_on`) and to plan the old sheet's deletion after (`standing_posts`); `None`
    where nothing was posted.

    **A sheet that cannot be posted is raised** (#439): a channel the division was given and the
    guild no longer holds, or a send Discord refuses or does not answer, raises
    `StepFailedOnDiscord`, so the queue stops on the job that called this and tries it again, and
    nothing is put on the old retry queue, which would post a second copy beside the retry. A
    division never given a channel raises too, its message naming
    `/attendance channel attendance`, so the queue stops there and does not complete having posted
    nothing; a cancelled round posts nothing and raises nothing.
    *as_text* leaves the graphic out, which is how a job retries [ATT-SHT-056, ARC-PST-013].
    A fault of the name read (`read_driver_names`) is not caught here: it propagates and stops the
    job for Retry, on the text-only path too, since the text sheet is ordered by the same names.

    **What puts a picture not drawn right** is worded by when the sheet is posted: `/attendance
    sync` while the season is being raced; re-running the round's amendment once the season is
    pending completion, which refuses the sync; and, where *season_cancelled* (the sheet is posted
    by a season's cancellation, the season being cancelled after), that nothing does and the text
    sheet stands. No command posts an opening or final sheet again, so theirs says that and that
    the text stands (`_put_right_lines`).

    *drawing* is the image module's, which the graphic is asked of; none draws no picture, as
    *as_text* does. What it hands back, the render's notices and the fault of a picture that was
    due and not drawn, are lines of the sheet's job, kept with *faults* in `PostedSheet.faults`.
    A post Discord refuses or does not answer raises with them kept (`carrying`), so that a picture
    drawn once is not lost with it. A picture never posted, not drawn or not taken by Discord, is
    told beside them (`PictureMissed`, its line an index among them), in `PostedSheet.missed` or on
    the failure. The lines a try before this one kept are the job's to add
    (`sheet_posting`'s `framed_picture_lines`), not this function's.

    **A sanction is marked by its kind on every sheet it stands on** (#711): a row carrying
    one (`_sheet_rows`) is annotated ``*(Moved to Reserve)*`` or ``*(Sacked)*``, the words the
    picture draws (image's `SANCTION_ANNOTATIONS`), whichever occasion the sheet is for and
    whichever job posts it; the caller hands in no list of the drivers sanctioned.

    **The replacement ordering [COR-QUE-079, ARC-CHG-020].** The replacement is produced and posted
    **before** the message it replaces is deleted, so that at no instant is the channel
    without a sheet. A failed post therefore leaves the division holding the sheet it had,
    rather than none at all.

    This ordering belongs to the flow and the image path inherits it, rather than carrying a
    rule of its own: two orderings in one flow would drift, and the half left deleting first
    would be the fallback — the path reached precisely because something has already gone
    wrong. There is exactly one send site below; the deletion of the sheet replaced is the job
    after it.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT * FROM attendance_division_config WHERE division_id = ?",
            (division_id,),
        )
        row = await cursor.fetchone()

    if row is None or not row["attendance_channel_id"]:
        log.warning("post_attendance_sheet: no attendance_channel_id configured for division %s", division_id)
        async with get_connection(db_path) as db:
            named = await division_on(db, division_id)
        raise StepFailedOnDiscord(
            f"**{named.name if named else 'the division'}** has no attendance channel set: "
            "set one with `/attendance channel attendance`, then press Retry."
        )

    # A round recorded as cancelled distributes no attendance points and produces no sheet,
    # whatever the `attendance` toggle says [ATT-SHT-050]. The recording flow already skips a
    # cancelled round upstream; the guard stands here too so the rule holds wherever this is
    # called from, and so that no graphic is ever generated for a posting that will not happen
    # ([IMG-PST-001]: no posting, no graphic).
    async with get_connection(db_path) as db:
        round_facts = await round_facts_on(db, round_id)
    if (
        occasion.names_a_round
        and round_facts is not None
        and round_facts.status is RoundStatus.CANCELLED
    ):
        # A season-boundary sheet is about the season and not about a round, so no round's
        # cancellation bears on it (see `leaguebot.core.models.classification_occasion`).
        log.info("post_attendance_sheet: skipping cancelled round %s", round_id)
        return None

    channel_id = int(row["attendance_channel_id"])
    prior_msg_ids = (
        json.loads(row["attendance_message_ids"]) if row["attendance_message_ids"] else None
    )
    prior_channel_id = row["attendance_message_channel_id"]

    channel = as_text_channel(guild.get_channel(channel_id))
    if channel is None:
        log.warning("post_attendance_sheet: channel %s not found for division %s", channel_id, division_id)
        raise StepFailedOnDiscord(
            f"the attendance channel (id {channel_id}) is not in the server"
        )

    # Build sheet content.
    async with get_connection(db_path) as db:
        # The division's seats, read once: they choose the rows below and name the teams the
        # picture draws (`_seat_teams`), so the text and the picture agree about who holds a seat.
        seat_holders = await TeamService.seat_holders_on(db, division_id)
        driver_rows = await _sheet_rows(db, round_id, division_id, seat_holders)

        # The opening sheet stands before any round has been attended, so
        # `driver_round_attendance` holds nothing to read and the query above returns
        # nothing. The division's seated drivers, all on zero, are the sheet.
        if occasion is ClassificationOccasion.SEASON_OPENING:
            driver_rows = await _opening_attendance_rows(db, division_id, seat_holders)

        cursor2 = await db.execute(
            """
            SELECT autoreserve_threshold, autosack_threshold
            FROM attendance_config
            """,
        )
        cfg_row = await cursor2.fetchone()

    # The name each driver is ordered and drawn under: read once, through core's chain every graphic
    # shares, so the text and the picture order by the same name [IMG-SHW-005].
    # A driver the server does not show — a fake driver, one who has left — is named by the name the
    # bot holds for them, as the picture names them. A fault of the read stops the sheet's job.
    from leaguebot.core.services.drivers.driver_names import read_driver_names

    display_names = await read_driver_names(
        db_path,
        driver_names_read if driver_names_read is not None else AwaitedHook(),
        guild,
        [int(r["discord_user_id"]) for r in driver_rows],
        division_id=division_id,
    )

    # Descending total_points_after, then as the standings' final tiebreak orders drivers: by team,
    # by the name the sheet draws, by identifier. Nobody has attended anything yet on the opening
    # sheet, so the points separate nobody and it is ordered as the opening standings grid is,
    # team then driver, and a league's two opening sheets agree about the order of the same drivers.
    by_user = {int(r["discord_user_id"]): r for r in driver_rows}
    sorted_drivers = [
        by_user[key]
        for key in after_round_order(
            {key: r["total_points_after"] for key, r in by_user.items()},
            {key: r["seat"] for key, r in by_user.items() if r["seat"] is not None},
            display_names,
        )
    ]

    # The opening and final sheets say which they are; an ordinary one names no round here,
    # the sheet itself carrying that. The phrase heads the *textual* body either way — a bare
    # table of names and numbers says nothing about what it is a table of.
    heading = (
        "**Attendance Standings**"
        if occasion.names_a_round
        else f"**Attendance — {occasion.label()}**"
    )
    lines: list[str] = [heading, ""]
    for r in sorted_drivers:
        pts = r["total_points_after"] or 0
        mention = f"<@{r['discord_user_id']}>"
        if r["test_display_name"]:
            mention += f" ({r['test_display_name']})"
        suffix = f" *({SANCTION_ANNOTATIONS[r['sanction']]})*" if r["sanction"] else ""
        lines.append(f"{mention} — {pts} attendance point{'s' if pts != 1 else ''}{suffix}")

    # Footer: a line for each threshold that is on, and none for one that is off.
    footer_lines: list[str] = []
    if cfg_row:
        ar = cfg_row["autoreserve_threshold"]
        as_ = cfg_row["autosack_threshold"]
        if ar:
            footer_lines.append(f"Drivers who reach {ar} points will be moved to reserve.")
        if as_:
            footer_lines.append(f"Drivers who reach {as_} points will be removed from all driving roles in all divisions.")

    if footer_lines:
        lines.append("")
        lines.extend(footer_lines)

    content = "\n".join(lines)

    # ── The graphic, where the league draws one ───────────────────────────
    # Rendered *before* anything is sent or destroyed, and entirely optional: a failure here
    # leaves ``attachment`` None and the textual sheet below is posted exactly as it always
    # was. The graphic never gates this posting, and this posting never gates a sanction
    # ([IMG-PST-011]: image output adds no precondition).
    faults: list[str] = []
    drawn_lines: list[str] = []
    attachment = (
        None
        if as_text
        else await _sheet_attachment(
            bot,
            guild,
            db_path,
            drawing=drawing,
            display_names=display_names,
            lines=drawn_lines,
            round_id=round_id,
            division_id=division_id,
            sorted_drivers=sorted_drivers,
            seat_holders=seat_holders,
            cfg_row=cfg_row,
            occasion=occasion,
            faults=faults,
            season_cancelled=season_cancelled,
        )
    )

    # ── Produce ───────────────────────────────────────────────────────────
    # The one send site, for the graphic and the text alike. Nothing has been destroyed at this
    # point, so a failure here leaves the previously posted sheet standing [COR-QUE-079,
    # ARC-CHG-020].
    try:
        if attachment is not None:
            # **The graphic replaces the table, not merely decorates it** [ATT-SHT-024].
            # The message carries no text: the heading is drawn on the sheet, so text above it
            # would only say it twice (the text form keeps the heading). Posting the full
            # textual body beside the attachment would tell a league everything twice and ping
            # every driver from a message whose point is the image — and the graphic carries
            # names precisely so that it carries no mention.
            new_message_ids = await post_standing(
                channel, None,
                mentions=discord.AllowedMentions.none(), file=attachment,
            )
        else:
            # The text names its drivers by mention, and notifies them, as it always has.
            new_message_ids = await post_standing(
                channel, content, mentions=discord.AllowedMentions(users=True)
            )
    except UPLOAD_FAULTS as exc:
        log.warning("post_attendance_sheet: failed to post sheet for division %s: %s", division_id, exc)
        fault_lines = (
            *await _fault_lines(db_path, division_id, round_id, occasion, faults),
            *drawn_lines,
        )
        # What failed was the picture's send, or else the text's standing in for one not drawn.
        if attachment is not None:
            label = await _label_of(db_path, division_id, round_id, occasion)
            missed: tuple[PictureMissed, ...] = (
                PictureMissed(label=label, why=None, text=TextOutcome.NEXT),
            )
        else:
            outcome = (
                TextOutcome.REFUSED if isinstance(exc, discord.HTTPException)
                else TextOutcome.UNCONFIRMED
            )
            missed = await _not_drawn(
                db_path, division_id, round_id, occasion, fault_lines,
                text=outcome, season_cancelled=season_cancelled,
            )
        raise StepFailedOnDiscord(
            f"the attendance sheet could not be posted: {str(exc) or type(exc).__name__}"
        ).carrying(fault_lines, missed=missed) from exc
    finally:
        # Posted or not, the picture has done all it will ever do: a try again posts the text
        # and never the image, so nothing reads this file again.
        if drawing is not None:
            drawing.discard_attachment(attachment)

    # The final sheet is terminal: it stands *beside* the last round's rather than replacing
    # it, so it neither claims the slot nor deletes what is in it. Claiming the slot would
    # only hand some later posting the means to delete the season's last word.
    fault_lines = (
        *await _fault_lines(db_path, division_id, round_id, occasion, faults),
        *drawn_lines,
    )
    return PostedSheet(
        message_ids=new_message_ids, channel_id=channel_id, previous=prior_msg_ids,
        takes_slot=occasion.takes_the_live_slot,
        previous_channel=int(prior_channel_id) if prior_channel_id else None,
        faults=fault_lines,
        missed=() if attachment is not None else await _not_drawn(
            db_path, division_id, round_id, occasion, fault_lines,
            text=TextOutcome.SENT, season_cancelled=season_cancelled,
        ),
    )


async def _not_drawn(
    db_path: str,
    division_id: int,
    round_id: int,
    occasion: ClassificationOccasion,
    lines: Sequence[str],
    *,
    text: TextOutcome,
    season_cancelled: bool,
) -> tuple[PictureMissed, ...]:
    """The sheet's picture as one that could not be drawn, *text* being what became of the text
    sent in its place, where one of *lines* says why (`FaultWords`); none otherwise. Under a
    season's cancellation nothing puts it right, and the reason stands alone."""
    found = next(
        ((n, line) for n, line in enumerate(lines) if isinstance(line, FaultWords)), None
    )
    if found is None:
        return ()
    index, fault = found
    why = why_not_drawn(
        fault.reason, fault.source, template=None if season_cancelled else "attendance sheet"
    )
    return (PictureMissed(
        label=await _label_of(db_path, division_id, round_id, occasion),
        why=why, text=text, line=index,
    ),)


async def _fault_lines(
    db_path: str,
    division_id: int,
    round_id: int,
    occasion: ClassificationOccasion,
    faults: list[str],
) -> tuple[str, ...]:
    """The faults the graphic fell back from, each as a line naming the sheet as its notices name
    it, by its season, its division and its occasion (`_sheet_label`), for the job that posted
    the sheet to write beside its result: "Season 3 **Pro** — attendance after round 3: …". A
    round that cannot be read is named without its season."""
    if not faults:
        return ()
    label = await _label_of(db_path, division_id, round_id, occasion)
    return tuple(
        FaultWords(f"{label}: {fault}", fault.source, reason=fault.reason)
        if isinstance(fault, FaultWords) else f"{label}: {fault}"
        for fault in faults
    )


async def _label_of(
    db_path: str, division_id: int, round_id: int, occasion: ClassificationOccasion
) -> str:
    """The sheet's name as a fault line has it (`_sheet_label`, the division in bold), read from
    the database."""
    # A round that cannot be read at this moment costs the line its season, never the sheet its
    # post or its result: the faults are still told, and the read's error goes to the host's log.
    try:
        facts = await _round_facts(db_path, round_id)
    except aiosqlite.Error:
        log.warning(
            "post_attendance_sheet: round %s could not be read, so the sheet's fault lines are "
            "written without its season", round_id, exc_info=True,
        )
        facts = None
    return _sheet_label(
        await _division_name(db_path, division_id), facts, occasion, round_id, bold=True
    )


def _sheet_label(
    division_name: str,
    facts: RoundFacts | None,
    occasion: ClassificationOccasion,
    round_id: int,
    *,
    bold: bool = False,
) -> str:
    """What the sheet is named in the log, its notices and its fault lines alike [IMG-PST-022]:
    its season, its division and its occasion, "Season 3 Pro — attendance after
    round 3" or "Season 3 Pro — attendance, Final Classification". The season is left out where
    the round cannot be read, and *bold* sets the division in bold, as a fault line has it."""
    season = f"Season {facts.season_number} " if facts is not None else ""
    division = f"**{division_name}**" if bold else division_name
    if occasion.names_a_round:
        return f"{season}{division} — attendance after round {_number_of(facts, round_id)}"
    return f"{season}{division} — attendance, {occasion.label()}"


@dataclass(frozen=True)
class PostedSheet:
    """What `post_attendance_sheet` posted: *message_ids* in *channel_id*, in order (a textual
    sheet too long for one message stands in several), replacing *previous* (the ids recorded as
    the division's live sheet when it ran, or None), and whether the
    occasion *takes_slot*, that is, replaces the live sheet and is recorded as it.
    *previous_channel* is the channel *previous* was recorded as posted in (None for a sheet
    posted before it was recorded; the division's attendance channel may have moved since).
    *faults* are the lines for a fault the graphic fell back from, the sheet going out as text or
    drawn without a part (none where it was drawn whole or not asked for), and *missed* the
    picture where it could not be drawn, its line an index among them."""

    message_ids: list[int]
    channel_id: int
    previous: list[int] | None
    takes_slot: bool
    previous_channel: int | None = None
    faults: tuple[str, ...] = ()
    missed: tuple[PictureMissed, ...] = ()


def sheet_result(posted: PostedSheet | None) -> dict[str, Any]:
    """A sheet job's result: the sheet posted (`new`, `old`, `old_channel_id`, `channel_id`,
    `takes_slot`, `faults` where the graphic fell back from any, and the picture not drawn where
    there is one, as a stop keeps it (`DrawnKept.saved`)), or an empty result where
    nothing was due (a cancelled round, a division with no opening round)."""
    if posted is None:
        return {}
    result: dict[str, Any] = {
        "new": posted.message_ids, "old": posted.previous, "old_channel_id": posted.previous_channel,
        "channel_id": posted.channel_id, "takes_slot": posted.takes_slot,
    }
    if posted.faults:
        result["faults"] = list(posted.faults)
    result.update(DrawnKept(missed=posted.missed).saved())
    return result


def sheet_lines(result: Mapping[str, Any]) -> tuple[str, ...]:
    """The lines a sheet job writes with its result: the faults the graphic fell back from, each
    as it was handed back, so that a notice block stays marked (`NoticeBlock`) for the job to open
    with the member and the change."""
    return tuple(result.get("faults") or ())


async def record_sheet_on(db: aiosqlite.Connection, division_id: int, posted: Mapping[str, Any]) -> None:
    """Save the sheet posted as the division's live one, and the channel it was posted in, on
    *db*, committing nothing.

    Only a sheet that takes the live slot is saved: the final sheet of a season stands beside the
    last round's and leaves the live sheet as it was.
    """
    if not posted.get("takes_slot") or not posted.get("new"):
        return
    await attendance_settings_store.record_sheet(
        db, division_id, posted["new"], posted["channel_id"]
    )


async def _sheet_rows(
    db, round_id: int, division_id: int, holders: Sequence[SeatHolder] | None = None
) -> list:
    """The drivers a division's attendance sheet after *round_id* lists, with their totals.

    Issue #220: every driver currently seated full-time in the division, and every driver who
    has held a seat in it during the season — full-time, or as a Reserve placed into a seat for
    a round — whether or not they still hold it. A driver sacked or moved to Reserve therefore
    stays on the sheet, which is what lets the sheet mark the sanction that still stands by its
    kind ("Moved to Reserve" or "Sacked").

    Having held a seat for a round is read from the attendance record itself: a round scores
    the full-time drivers and the Reserves placed into a seat, and nobody else, so a total
    recorded for the driver in this division is the evidence. Each driver's total is the one
    recorded at their latest scored round up to this one, and nought where none is. Each row
    carries ``seat`` too, the seat the driver holds now as `after_round_order` takes it: a named
    team, the reserve team, or None where they hold none.

    **Each row carries ``sanction`` too** (#711): the kind of sanction that still stands against
    the driver in this division, or None (`_standing_sanctions`), which the sheet marks them by
    on this posting and on every later one.

    *holders* are the division's seats as `seat_holders_on` reads them, handed by a caller that
    reads them once for the sheet's rows and its picture; none reads them here.
    """
    current = await round_facts_on(db, round_id)
    # Each driver's total at their latest scored round up to this one; an unreadable round gives
    # none.
    latest = (
        {} if current is None
        else await attendance_scoring.latest_totals_on(db, division_id, current.round_number)
    )
    if holders is None:
        holders = await TeamService.seat_holders_on(db, division_id)
    seated = {driver.profile_id for driver in holders if not driver.is_reserve}
    seat_of = {
        driver.profile_id: (1 if driver.is_reserve else 0, driver.team_name)
        for driver in holders
    }
    sanctions = await _standing_sanctions(db, division_id, seated=seated, seat_holders=seat_of.keys())
    identities = await driver_identities_on(db, latest.keys() | seated)
    return [
        {
            "driver_profile_id": profile_id,
            "discord_user_id": account,
            "test_display_name": name,
            "total_points_after": latest[profile_id].total if profile_id in latest else 0,
            "seat": seat_of.get(profile_id),
            "sanction": sanctions.get(profile_id),
        }
        for profile_id, (account, name) in sorted(identities.items())
    ]


async def _standing_sanctions(
    db, division_id: int, *, seated: Set[int], seat_holders: Collection[int]
) -> dict[int, str]:
    """The kind of sanction standing against each driver on *division_id*'s sheet, by driver.

    A sanction is noted on the driver's attendance row when it is applied (`apply_sanction_on`; a
    row holds two kinds at most, `sanction` and `sanction_also`), and stands until the driver is
    seated again **in this division**, judged on the seats the division holds at posting, as
    `seat_holders_on` reads them (a placement not yet confirmed is no seat). Every sheet is drawn at
    the division's latest round, so the seats as they stand are the seats as at the sheet's round,
    and no seat history is kept or needed.

    - ``AUTORESERVE`` recorded on the driver's rows in this division stands while the driver
      holds no full-time seat in it (*seated*).
    - ``AUTOSACK`` recorded on the driver's rows in any division of this division's season
      stands while the driver holds no seat in this division at all, the reserve team's
      included (*seat_holders*): a driver moved to Reserve here and then sacked through another
      division is sacked here too.
    - Where both stand, ``AUTOSACK`` wins.

    A driver sanctioned, reseated and later removed by hand shows the old mark again, as the
    record does not say it was cleared: accepted, as the seat is the whole of what is judged.
    """
    division = await division_on(db, division_id)
    if division is None:
        return {}
    season_division_ids = [d.id for d in await season_divisions_on(db, division.season_id)]
    standing: dict[int, str] = {}
    cursor = await db.execute(
        "SELECT DISTINCT driver_profile_id FROM driver_round_attendance "
        "WHERE division_id = ? AND (sanction = ? OR sanction_also = ?)",
        (division_id, SanctionKind.AUTORESERVE.value, SanctionKind.AUTORESERVE.value),
    )
    for row in await cursor.fetchall():
        profile_id = int(row["driver_profile_id"])
        if profile_id not in seated:
            standing[profile_id] = SanctionKind.AUTORESERVE.value
    placeholders = ",".join("?" * len(season_division_ids))
    cursor = await db.execute(
        "SELECT DISTINCT driver_profile_id FROM driver_round_attendance "
        f"WHERE (sanction = ? OR sanction_also = ?) AND division_id IN ({placeholders})",
        (SanctionKind.AUTOSACK.value, SanctionKind.AUTOSACK.value, *season_division_ids),
    )
    for row in await cursor.fetchall():
        profile_id = int(row["driver_profile_id"])
        if profile_id not in seat_holders:
            standing[profile_id] = SanctionKind.AUTOSACK.value
    return standing


async def _opening_attendance_rows(
    db, division_id: int, holders: Sequence[SeatHolder] | None = None
) -> list[dict]:
    """The division's seated drivers, all on zero, shaped like the ordinary sheet's rows.

    Posted when the season is approved, and again by a cancellation that finds no round scored.
    Selects the same drivers the sheet after a round does — seated, non-reserve — and carries each
    driver's seat besides, which is what the opening order is taken on. *holders* are the
    division's seats, as `_sheet_rows` takes them.
    """
    if holders is None:
        holders = await TeamService.seat_holders_on(db, division_id)
    seated = [driver for driver in holders if not driver.is_reserve]
    identities = await driver_identities_on(db, [driver.profile_id for driver in seated])
    return [
        {
            "driver_profile_id": driver.profile_id,
            "total_points_after": 0,
            "discord_user_id": identities[driver.profile_id][0],
            "test_display_name": identities[driver.profile_id][1],
            "seat": (0, driver.team_name),
            "sanction": None,
        }
        for driver in seated
        if driver.profile_id in identities
    ]


class _RoundGridUnreadable(Exception):
    """The grid of rounds the graphic draws could not be read from the database."""


def _stop_on_unreadable_grid(fault: Exception) -> None:
    """Raise *fault* where it is the grid of rounds failing to be read: a sheet drawn with an empty
    grid would replace the standing one with a wrong one, so its job stops and is retried. Any
    other fault of the drawing is left to the caller, the sheet posting as text alone."""
    if isinstance(fault, _RoundGridUnreadable):
        raise fault


async def _sheet_attachment(
    bot: LeagueBot,
    guild: discord.Guild,
    db_path: str,
    *,
    round_id: int,
    division_id: int,
    sorted_drivers,
    cfg_row,
    seat_holders: Sequence[SeatHolder] | None = None,
    occasion: ClassificationOccasion = ClassificationOccasion.AFTER_ROUND,
    faults: list[str] | None = None,
    drawing: ImageDrawing | None = None,
    display_names: dict[int, str] | None = None,
    lines: list[str] | None = None,
    season_cancelled: bool = False,
):
    """The sheet graphic to attach, or None to post the textual sheet alone.

    Every path out of here that is not a rendered PNG returns None, and the caller posts the
    text it would have posted anyway. That is the whole of the fallback: the module being off,
    the aspect being off, the template being invalid and the render having failed are not
    distinguished, because the answer to all four is the same.

    Nothing raised here escapes but the grid of rounds failing to be read (`_stop_on_unreadable_grid`)
    and a switch nobody signed up for, which the gate raises (a fault in the bot's assembly,
    [ARC-ERR-022]): a graphic must never prevent, delay or condition the posting it rides on,
    still less the sanctions enforced beside it [IMG-PST-011], but a sheet drawn with an empty grid
    would replace the standing one with a wrong one.

    **A fault the drawing falls back from is returned as well as logged** [ARC-ERR-020]: each
    is appended to *faults*, if given, as a clause the posting turns into a line of its job,
    so that the league is told its graphic could not be drawn, or drawn without a part, and
    the full error stays in the host's log. What the image drawing hands back, the render's
    notices and the fault of a picture that was due and not drawn, is added to *lines*, if
    given, already worded, for the job to write beside them.

    *drawing* is the image module's: none draws no picture. *display_names* is the name each driver
    is drawn under, read by the caller, which ordered *sorted_drivers* by it; none, or a driver it
    lacks, names the driver by their account alone. *seat_holders* are the division's seats, as
    the sheet's rows were read from them; none, they not having been read, draws no team named and
    none keyed. A driver's flag is drawn from the nationality their profile holds.
    """
    if bot is None or guild is None or drawing is None:
        return None

    # Asked outside the catch-all: the gate stands aside from its own faults, and a switch nobody
    # signed up for is a fault in the bot's assembly, not a picture that could not be drawn.
    if not await drawing.attendance_wanted():
        return None

    try:
        from leaguebot.image.models.attendance_drawing import DriverRecord, resolve_drawing

        from leaguebot.core.services.drivers.driver_names import (
            read_driver_nationalities,
            read_nationality_collected,
        )

        records: list[DriverRecord] = []
        user_ids = [int(row["discord_user_id"]) for row in sorted_drivers]
        profile_ids = [int(row["driver_profile_id"]) for row in sorted_drivers]

        # The grid: every round the division holds, run or not, and what each
        # conferred on each driver. The points are **read** from the record the module
        # persisted — already net of pardons — and never recomputed here [IMG-SHW-002].
        headings, cells, tracks = await _round_grid(
            db_path, division_id, profile_ids, faults=faults
        )
        profile_of = {
            int(row["discord_user_id"]): int(row["driver_profile_id"])
            for row in sorted_drivers
        }

        # The name each driver is drawn under was read by the caller, which ordered the rows by it;
        # their flag is read here, through the convention every graphic shares, called rather than
        # restated [IMG-SHW-005].
        display_names = dict(display_names or {})
        nationalities = await read_driver_nationalities(db_path, user_ids)
        collected = await read_nationality_collected(db_path, drawing)

        # The team of a row is the team of the division seating the driver **at the moment of
        # generation** — the reserve team for a reserve — and never the team whose car they
        # drove in any one round [IMG-ATT-009].
        # The shorthands come from the same seats as the names. A driver the seats do not name holds
        # none, and is drawn unseated; seats that were not read draw no row so.
        team_names, team_keys = (
            _seat_teams(seat_holders, user_ids) if seat_holders is not None else (None, None)
        )

        for row in sorted_drivers:
            key = int(row["discord_user_id"])
            display_names.setdefault(key, str(key))
            records.append(
                DriverRecord(
                    key=key,
                    total=row["total_points_after"] or 0,
                    round_points=cells.get(profile_of.get(key, -1), {}),
                    sanction=row["sanction"],
                )
            )

        division_name = await _division_name(db_path, division_id)
        facts = await _round_facts(db_path, round_id)
        round_number = _number_of(facts, round_id)
        # The heading's season, tier and grand prix [IMG-ATT-006], from the same read
        # as the round. Only a sheet standing after a round names a grand prix: a mystery round's
        # is the module's own, and a track the registry does not hold names none, the blank
        # field then reporting itself.
        mystery = False
        record = None
        if facts is not None and occasion.names_a_round:
            mystery = facts.format is RoundFormat.MYSTERY
            if not mystery and facts.track_name:
                record = tracks.get(facts.track_name)

        sheet = resolve_drawing(
            division_name=division_name,
            occasion=occasion,
            round_number=round_number,
            season_number=facts.season_number if facts is not None else None,
            division_tier=facts.division_tier if facts is not None else None,
            race_name=getattr(record, "gp_name", None) or None,
            mystery=mystery,
            records=records,
            display_names=display_names,
            team_names=team_names,
            team_keys=team_keys,
            nationalities=nationalities,
            rounds=headings,
            autoreserve_threshold=(cfg_row["autoreserve_threshold"] if cfg_row else None),
            autosack_threshold=(cfg_row["autosack_threshold"] if cfg_row else None),
            # Where the league switched nationality collection off at its source, a sheet with
            # no flags at all is exactly what was configured and raises nothing — rather than
            # one notice per driver, on every render, reporting a setting back to whoever
            # chose it [IMG-ART-036, IMG-SET-060].
            nationality_collected=collected,
        )

        label = _sheet_label(division_name, facts, occasion, round_id)
        picture, drawn = await drawing.draw_attendance_sheet(sheet, what=label)
        if lines is not None:
            lines.extend(await _put_right_lines(
                db_path, drawn, occasion=occasion, season_cancelled=season_cancelled,
            ))
        return picture
    except Exception as exc:  # noqa: BLE001 — the sheet must post whatever happens here
        _stop_on_unreadable_grid(exc)
        log.error(
            "post_attendance_sheet: the graphic could not be drawn for division %s: %s",
            division_id, exc, exc_info=True,
        )
        # Under a season's cancellation nothing posts the picture again, whatever broke it
        # [ATT-SHT-054]; otherwise the line stands as the drawing words the fault.
        tail = f". To put it right: {_NOTHING_PUTS_IT_RIGHT}" if season_cancelled else ""
        words = drawing.drawing_fault(exc)
        _note(faults, FaultWords(
            f"the graphic could not be drawn, so the sheet is posted as text: {words}{tail}",
            source_of(words), reason=words,
        ))
        return None


#: What posts a sheet's picture again while the season is being raced, and once it is pending
#: completion, `/attendance sync` being refused then.
_SYNC_THEN = "run `/attendance sync` to post the sheet again"
_AMEND_THEN = "re-run the round's amendment with `/results rounds amend`"
#: What a season's cancellation has instead, no command posting a sheet once the season is cancelled.
_NOTHING_PUTS_IT_RIGHT = (
    "nothing does; no command posts the picture again now the season is cancelled, and the text "
    "attendance sheet stands"
)


async def _put_right_lines(
    db_path: str,
    drawn: Sequence[str],
    *,
    occasion: ClassificationOccasion,
    season_cancelled: bool,
) -> tuple[str, ...]:
    """*drawn*, the lines the sheet's drawing handed back, each of a picture not drawn given what
    puts it right: where *season_cancelled*, that nothing does, with no word of where the fault
    lies, as the calendar's line has it; otherwise,
    where Inkscape is not installed, what posts the sheet again. For a sheet of a round that is
    `/attendance sync`, or the round's amendment once the season is pending completion and the
    sync is refused; an opening or final sheet (*occasion*) has no such command, and the line says
    so and that the text stands."""
    if season_cancelled:
        return tuple(
            FaultWords(
                f"{line} To put it right: {_NOTHING_PUTS_IT_RIGHT}", line.source,
                reason=line.reason,
            )
            if isinstance(line, FaultWords) else line
            for line in drawn
        )
    if not occasion.names_a_round:
        which = "opening" if occasion is ClassificationOccasion.SEASON_OPENING else "final"
        tail = f"no command posts the {which} sheet again, and the text stands"
        return tuple(with_host_remedy(line, otherwise=tail) for line in drawn)
    async with get_connection(db_path) as db:
        season = await live_season_on(db)
    pending = season is not None and season.stage is SeasonStage.PENDING_COMPLETION
    then = _AMEND_THEN if pending else _SYNC_THEN
    return tuple(with_host_remedy(line, then=then) for line in drawn)


def _note(faults: list[str] | None, clause: str) -> None:
    """Add *clause* to *faults*, where the caller keeps them."""
    if faults is not None:
        faults.append(clause)


async def _round_grid(
    db_path: str, division_id: int, profile_ids: list[int], faults: list[str] | None = None
):
    """The sheet's round columns, and the points each round conferred on each driver.

    Returns ``(headings, cells, tracks)`` where *headings* is one :class:`RoundHeading` per round
    the division holds — **every** round, run or not [IMG-ATT-010] — *cells* maps a driver
    profile id to ``{round ordinal: points}``, and *tracks* is the track registry by name, read
    once here for the headings' flags and handed back for the sheet's grand prix (empty where it
    could not be read).

    The ordinal is the round's place in the calendar, counted from 1, because that is what the
    template's ``round_<z>`` addresses. The *number* drawn on the heading is the round's own
    human-readable number, which need not agree with its position if rounds were removed.

    A round of the mystery format records no track and is drawn from the datum "Mystery", as
    every graphic draws one [IMG-SHW-019].

    **A grid that cannot be read from the database is raised** (`_RoundGridUnreadable`), never drawn
    empty. A missing cell and a stored zero are the same picture and the same meaning: the round
    counted nothing against that driver. Nothing here says why it did: a round still to be run,
    cancelled or not yet scored, one the driver holds no record for, no points given, or every
    point pardoned [IMG-ATT-011].

    A track registry that cannot be read is no fault of the grid: the headings are drawn without
    their flags, the full error goes to the host's log and a clause saying so is added to *faults*.
    """
    from leaguebot.core.services.rounds.calendar_post_service import tracks_by_name
    from leaguebot.image.models.attendance_drawing import RoundHeading

    headings: list = []
    cells: dict[int, dict[int, int | None]] = {}
    try:
        async with get_connection(db_path) as db:
            rounds = await division_rounds_in_order_on(db, division_id)

            # The heading's flag resolves by **country**, not by circuit (the column heading is
            # a flag and not a track map [IMG-ART-030]), so the registry is joined here. Without
            # it every heading on the posted sheet drew no flag at all, while `/images test
            # attendance` drew them from the same rounds.
            #
            # Read on its own terms: a registry that cannot be read costs the sheet its
            # heading flags, and must not cost it the grid. The rounds, the drivers and
            # the points they scored are what the sheet is for.
            try:
                tracks = await tracks_by_name(db_path)
            except Exception as exc:  # noqa: BLE001
                log.error(
                    "post_attendance_sheet: the track registry could not be read, so the "
                    "round headings are drawn without their flags: %s",
                    exc, exc_info=True,
                )
                _note(
                    faults,
                    f"the track registry could not be read, so the round headings are drawn "
                    f"without their flags: {describe_fault(exc)}",
                )
                tracks = {}

            ordinal_of: dict[int, int] = {}
            for ordinal, rnd in enumerate(rounds, start=1):
                ordinal_of[rnd.id] = ordinal
                mystery = rnd.format is RoundFormat.MYSTERY
                track_name = None if mystery else (rnd.track_name or None)
                record = tracks.get(track_name) if track_name else None
                headings.append(
                    RoundHeading(
                        ordinal=ordinal,
                        number=str(rnd.round_number),
                        track=track_name,
                        country=getattr(record, "country", None) if record else None,
                        mystery=mystery,
                        cancelled=rnd.status == RoundStatus.CANCELLED.value,
                    )
                )

            if ordinal_of and profile_ids:
                round_marks = ",".join("?" * len(ordinal_of))
                driver_marks = ",".join("?" * len(profile_ids))
                points_rows = await (
                    await db.execute(
                        f"SELECT round_id, driver_profile_id, points_awarded "
                        f"FROM driver_round_attendance "
                        f"WHERE division_id = ? "
                        f"  AND round_id IN ({round_marks}) "
                        f"  AND driver_profile_id IN ({driver_marks})",
                        [division_id, *ordinal_of.keys(), *profile_ids],
                    )
                ).fetchall()
                for row in points_rows:
                    points_ordinal = ordinal_of.get(int(row["round_id"]))
                    if points_ordinal is None:
                        continue
                    cells.setdefault(int(row["driver_profile_id"]), {})[points_ordinal] = (
                        row["points_awarded"]
                    )
    except aiosqlite.Error as exc:
        raise _RoundGridUnreadable(str(exc)) from exc

    return headings, cells, tracks


def _seat_teams(
    holders: Sequence[SeatHolder], user_ids: list[int]
) -> tuple[dict[int, str], dict[int, str]]:
    """The team of the division seating each driver **now**, as ``(names, shorthands)``, each keyed
    by Discord user id, mapped from the seat holders the sheet's rows were read from.

    A reserve driver's team is the reserve team, which is what the sheet draws for them — not the
    team whose car they drove in some round. The name is what is drawn; the badge is
    looked up by the team's shorthand (#381). A driver the holders do not name holds no confirmed
    seat, and appears in neither."""
    wanted = set(user_ids)
    names = {
        driver.discord_user_id: driver.team_name
        for driver in holders
        if driver.discord_user_id in wanted and driver.team_name
    }
    keys = {
        driver.discord_user_id: driver.team_key
        for driver in holders
        if driver.discord_user_id in wanted and driver.team_key
    }
    return names, keys


async def _division_name(db_path: str, division_id: int) -> str:
    async with get_connection(db_path) as db:
        division = await division_on(db, division_id)
    return division.name if division and division.name else f"Division {division_id}"


async def _round_facts(db_path: str, round_id: int) -> RoundFacts | None:
    """*round_id* with its division's and its season's facts, or None where it is gone."""
    async with get_connection(db_path) as db:
        return await round_facts_on(db, round_id)


def _number_of(facts: RoundFacts | None, round_id: int) -> str:
    """The round's number as a sheet names it, its id where the round cannot be read."""
    return str(facts.round_number) if facts and facts.round_number else str(round_id)
