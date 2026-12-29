"""Results' opening and final standings, posted when a season is approved and when it
completes (#283).

The opening and final classifications bracket a season: the standings a league already reads
after every round, under the occasion's heading and with no message text (see
:class:`leaguebot.core.models.classification_occasion.ClassificationOccasion`). Results posts
its own, one division at a time, each a job of the season's approval or of its completion on the
change queue, signed up to the hooks core declares for placements confirmed and for a season
completed (:func:`placements_confirmed_on`, :func:`season_completed_on`, [ARC-MOD-003]). The
final classification is drawn against the division's last round with results, which results
reads for itself (:func:`final_round_on`) from its own `session_results`, exactly as core used
to read it.

**Each posting reads the division's round as it runs** (never the table itself: the opening
through core's `division_first_round`, the final through the round the completion hands its
step, [ARC-DAT-009]), **and raises where it cannot post**, for the queue to stop on — except
that it returns without posting where no standings channel is set, or where no driver is ranked,
neither of which is a fault the queue should stop on. The standings channel is read from
`division_results_config`, where `/results channel standings` keeps it. **Each posting's message
ids are recorded** against its division and occasion in `classification_posts`, with the job's
done mark (`record_posted`), so that switching results off can take the opening classification
down; the final classification's are recorded the same way, but its season is complete and the
purge never reads one. A table already sent when a later one fails is not recorded: it is named
on the failure (`result`), and the job keeps it: the next try is handed it as *kept* and removes
that copy before it posts both again.

**The opening classification is posted a second way**, by a cancellation that finds no round raced
(`standings_redraw`, #930), through the same :func:`post_opening`. Under a season's cancellation
no line about a picture that went out as text names a way to post it: nothing does
(:func:`nothing_puts_it_right`).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from typing import TYPE_CHECKING, Any, NoReturn

import discord

from leaguebot.results.models.switch import SWITCH_KEY
from leaguebot.framework.models.change import (
    PictureMissed,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    TextOutcome,
    drawn_kept,
    drawn_part,
)
from leaguebot.core.models.classification_occasion import ClassificationOccasion
from leaguebot.core.models.fault_source import FaultSource, FaultWords, source_of
from leaguebot.core.services.modules.image_drawing import (
    picture_remedy, why_not_drawn, with_host_remedy,
)
from leaguebot.framework.services.queue.change_types import Step, StepContext
from leaguebot.framework.services.switches.module_service import ModuleService
from leaguebot.core.services.seasons.season_end_changes import SEASON_CANCEL
from leaguebot.core.services.seasons.season_lifecycle_service import require_guild
from leaguebot.core.services.seasons.season_service import (
    division_first_round,
    division_rounds_on,
    round_by_id,
)
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS
from leaguebot.framework.utils.log_lines import PictureLines, framed_picture_lines
from leaguebot.results.stores.results_post_store import STANDINGS_ID_COLUMNS

if TYPE_CHECKING:
    import aiosqlite

    from leaguebot.image.services.render.image_drawing import ImageDrawing

    from leaguebot.results.services.publishing.results_post_service import PostedTable

OPENING_STANDINGS = "opening_standings"
FINAL_STANDINGS = "final_standings"


def nothing_puts_it_right(picture: str) -> str:
    """What a *picture* ("results", "standings") posted as text during a season's cancellation has
    instead of a remedy: no command posts it again once the season is cancelled, and the text
    stands."""
    return (
        "nothing does; no command posts the picture again now the season is cancelled, "
        f"and the text {picture} stand"
    )


def with_nothing_to_put_right(lines: Iterable[str]) -> tuple[str, ...]:
    """*lines* of standings pictures under a season's cancellation, each of one not drawn for
    want of Inkscape saying that nothing puts it right, with no word of the host."""
    return tuple(
        FaultWords(
            f"{line} To put it right: {nothing_puts_it_right('standings')}", line.source,
            reason=line.reason,
        )
        if isinstance(line, FaultWords) and line.source is FaultSource.HOST else line
        for line in lines
    )


def why_no_picture(fault: str, picture: str, *, nothing_to_put_right: bool) -> str | None:
    """Why the *picture* ("results", "standings") picture was not drawn, as a stop notice says it,
    *fault* being the words that say so, with no word of what to correct where
    *nothing_to_put_right*; None where Discord did not take it, the picture having been drawn."""
    from leaguebot.results.services.publishing.results_post_service import UploadFault

    if isinstance(fault, UploadFault):
        return None
    reason = fault.reason if isinstance(fault, FaultWords) else fault
    return why_not_drawn(
        reason, source_of(fault), template=None if nothing_to_put_right else picture
    )


def standings_missed(
    pictured: PictureLines,
    lines: Sequence[str],
    *,
    refused: Mapping[str, tuple[str, int]],
    undrawn: Mapping[str, int],
    nothing_to_put_right: bool,
    texts: Mapping[str, TextOutcome],
) -> PictureLines:
    """*pictured* with each championship whose standings picture was never posted, in the order
    they are posted: one of *refused*, with its fault and the index in *pictured*'s lines of the
    one saying it was posted as text; one of *undrawn*, with the index in *lines*, those the
    drawing handed back, of the one saying why. *texts* is what became of each championship's
    text."""
    for championship in STANDINGS_ID_COLUMNS:
        label = f"{championship} standings"
        if championship in refused:
            fault, index = refused[championship]
            why = why_no_picture(fault, "standings", nothing_to_put_right=nothing_to_put_right)
            pictured = pictured.missing(
                PictureMissed(label, why, texts[championship], index)
            )
        elif championship in undrawn:
            index = undrawn[championship]
            why = why_no_picture(
                lines[index], "standings", nothing_to_put_right=nothing_to_put_right
            )
            pictured = pictured.missing_from(
                [PictureMissed(label, why, texts[championship], index)], lines
            )
    return pictured


def text_outcomes(error: BaseException) -> dict[str, TextOutcome]:
    """What became of each championship's text where the standings' post failed on *error*: the
    championship *error* names (`FAILED_TEXT_ATTRIBUTE`) was refused or not confirmed, those
    before it were sent and those after it were not tried. Each is not tried where *error* names
    none."""
    from leaguebot.results.services.publishing.results_post_service import FAILED_TEXT_ATTRIBUTE

    outcomes = dict.fromkeys(STANDINGS_ID_COLUMNS, TextOutcome.NEXT)
    failed = getattr(error, FAILED_TEXT_ATTRIBUTE, None)
    if failed is None:
        return outcomes
    for championship in outcomes:
        if championship == failed:
            outcomes[championship] = (
                TextOutcome.REFUSED if isinstance(error, discord.HTTPException)
                else TextOutcome.UNCONFIRMED
            )
            break
        outcomes[championship] = TextOutcome.SENT
    return outcomes


def kept_without_missed(kept: dict[str, Any] | None) -> PictureLines:
    """What an earlier try's pictures said (*kept*), for a try that ends with nothing to post, but
    for the lines on pictures never posted: this try posts nothing in their place, and the stop
    has said why they were missing."""
    earlier = drawn_kept(kept)
    left_out = {each.line for each in earlier.missed if each.line is not None}
    linked = earlier.linked
    if linked is not None:
        linked -= sum(1 for index in left_out if index < linked)
    return PictureLines(
        tuple(line for index, line in enumerate(earlier.lines) if index not in left_out),
        earlier.pictures, linked,
    )


def _refused_picture_line(
    ctx: StepContext, championship: str | None, fault: str, *, subject: str,
    season_cancelled: bool = False,
) -> str:
    """The line a job writes to the log for a *championship* picture of its *subject* (the
    opening standings, the final classification) that went out as text: the member and the
    change it ran for, then the division, the championship, what failed (Discord's refusal and
    its reason, or the drawing's fault) and what puts it right, as the round's standings job
    says it [IMG-PST-014]. No command posts these again, so none is named;
    where *season_cancelled*, the line says only that nothing does.

    Where Discord refused the picture (an `UploadFault`) nothing of a template is at fault;
    otherwise the remedy reads by where the fault lies (`picture_remedy`): the template to fix,
    the bot's fault, or the converter's absence."""
    from leaguebot.results.services.publishing.results_post_service import UploadFault

    tail = f"no command posts the {subject} again, and the text stands"
    if season_cancelled:
        put_right = nothing_puts_it_right("standings")
    elif isinstance(fault, UploadFault):
        put_right = tail
    else:
        put_right = picture_remedy(
            source_of(fault), template=f"fix the standings template; {tail}", otherwise=tail
        )
    return (
        f"{ctx.named} | {ctx.what} | Standings posted as text\n"
        f"  division: {ctx.step_payload['division_name']}\n"
        f"  problem: the {championship} picture of the {subject} could not be "
        f"posted: {fault}\n"
        f"  to put it right: {put_right}"
    )


def _with_host_remedy(
    lines: Iterable[str], *, subject: str, season_cancelled: bool = False
) -> tuple[str, ...]:
    """*lines*, each of a picture of the *subject* not drawn for want of Inkscape given what puts
    it right: the host must install it, and no command then posts the picture again
    (`with_host_remedy`); where *season_cancelled*, that nothing does
    (:func:`with_nothing_to_put_right`)."""
    if season_cancelled:
        return with_nothing_to_put_right(lines)
    tail = f"no command posts the {subject} again, and the text stands"
    return tuple(with_host_remedy(line, otherwise=tail) for line in lines)


def _refused_picture_lines(
    ctx: StepContext, tables: "Sequence[PostedTable]", *, subject: str,
    season_cancelled: bool = False,
) -> tuple[str, ...]:
    """The lines for each table of the *subject* whose picture went out as text
    (:func:`_refused_picture_line`)."""
    return tuple(
        _refused_picture_line(
            ctx, table.championship, table.fault, subject=subject,
            season_cancelled=season_cancelled,
        )
        for table in tables if table.fault is not None
    )


def _raise_keeping_refused_pictures(
    ctx: StepContext, failure: Exception, *, subject: str, season_cancelled: bool = False,
) -> NoReturn:
    """Raise what a job raises where the *subject*'s post failed: *failure*, but where the try or
    an earlier one had something to say of a picture, a stop carrying it, with what became of each
    picture never posted, for the try that posts to hand back once. A picture refused or not drawn
    whose text failed too has its line kept there.

    A stop of the posting carries the earlier tries' lines first and then those of this try,
    still marked as the drawing handed them back (`NoticeBlock`, which only a save to the
    database loses). They are framed here, with the member and the change, before the stop that
    keeps them is raised, with each picture's label and notices and the line holding them."""
    from leaguebot.results.services.publishing.results_post_service import (
        FAILED_TEXT_ATTRIBUTE,
        PICTURE_FAULTS_ATTRIBUTE,
        UNDRAWN_ATTRIBUTE,
    )

    # The failure of the posting itself (`produce_stranding`), None where the try stopped before
    # it, which leaves what the earlier tries kept as it was.
    posting: BaseException | None = failure
    while posting is not None and not getattr(posting, _POSTING_ATTRIBUTE, False):
        posting = posting.__cause__
    new: tuple[str, ...] = ()
    if isinstance(failure, StepFailedOnDiscord):
        new = drawn_kept(failure.result).lines[len(drawn_kept(ctx.kept).lines):]
    pictured = framed_picture_lines(ctx.named, ctx.what, new, kept=ctx.kept, label=subject)
    if posting is not None:
        refused: dict[str, tuple[str, int]] = {}
        for name, fault in (getattr(posting, PICTURE_FAULTS_ATTRIBUTE, None) or {}).items():
            refused[name] = (fault, len(pictured.lines))
            pictured = pictured.plus(_refused_picture_line(
                ctx, name, fault, subject=subject, season_cancelled=season_cancelled
            ))
        pictured = standings_missed(
            pictured, new, refused=refused,
            undrawn=getattr(posting, UNDRAWN_ATTRIBUTE, None) or {},
            nothing_to_put_right=season_cancelled, texts=text_outcomes(posting),
        )
        # A retry, and the one message of a textual posting, carry both championships: what
        # became of it is what became of each.
        if isinstance(posting, UPLOAD_FAULTS) and not hasattr(posting, FAILED_TEXT_ATTRIBUTE):
            pictured = pictured.text_failed(posting)
    if isinstance(failure, StepFailedOnDiscord):
        raise pictured.carried_by(failure)
    if pictured.lines and isinstance(failure, UPLOAD_FAULTS):
        raise pictured.carried_by(
            StepFailedOnDiscord(f"the {subject} could not be posted")
        ) from failure
    raise failure


async def _opening_round(db_path: str, division_id: int):
    """The division's first round, read through core's `division_first_round`, or None where it
    has none.

    The standings are drawn against it: not because they stand after it, they stand after
    nothing, but because the grid of rounds down their side is read from the season's calendar
    and the heading context the posting resolves is keyed by a round. Every cell in that grid is
    empty, which is exactly what the opening standings should show. Approval refuses a division
    with no rounds, so None cannot normally happen.
    """
    return await division_first_round(db_path, division_id)


async def remove_earlier_try(
    guild, kept: dict[str, Any] | None, *, now: datetime
) -> dict[str, Any] | None:
    """Take down the standings a try before this one left posted in part, or None where it left none.

    The ids of an opening or final standings are recorded only once its posting is done, so a table
    already sent when a later one failed is put on the failure for the job to keep (`kept`), and the
    next try removes it here, from the channel it was posted in, which the standings channel may
    since have left: a channel the guild no longer holds holds none of them. A message that will not
    delete raises, with what is still to remove. Once the copies are down, what is returned names
    none left, so that a failure of this try names what it left, even nothing, and the job no longer
    keeps the copies removed. The earlier try's picture lines stay in it, as a stop's result
    replaces what the job kept and a failure that is not Discord's carries none of its own.
    """
    from leaguebot.results.services.publishing.results_post_service import remove_part_posted_messages

    earlier = [int(each) for each in (kept or {}).get("new") or []]
    if not earlier:
        return None
    posted_in = int((kept or {}).get("channel_id") or 0)
    earlier_channel = guild.get_channel(posted_in) if posted_in else None
    if earlier_channel is not None:
        left, failures = await remove_part_posted_messages(earlier_channel, earlier, now=now)
        if left:
            # The earlier try's picture lines go on the stop, as a stop's result replaces what
            # the job kept: the retry that does remove the tables must still hand them back.
            raise drawn_kept(kept).carried_by(StepFailedOnDiscord(
                f"{len(left)} message{'' if len(left) == 1 else 's'} of the earlier try could not be removed",
                result={"new": left, "channel_id": posted_in},
            )) from (failures[0] if failures else None)
    return {"new": [], "channel_id": posted_in, **drawn_part(kept)}


@asynccontextmanager
async def keeping(removed: dict[str, Any] | None, what: str) -> AsyncIterator[None]:
    """Carry what the earlier try's removal left on any failure of this try.

    Where the earlier try's copies are down (*removed* is not None), a failure of this one that
    names no result is given *removed*, and a failure that is not a Discord one becomes one that
    does, so that the job keeps what is true: nothing left standing.
    """
    from leaguebot.framework.models.change import StepFailedOnDiscord

    try:
        yield
    except StepFailedOnDiscord as failure:
        if removed is not None and failure.result is None:
            failure.result = removed
        raise
    except Exception as failure:
        if removed is None:
            raise
        raise StepFailedOnDiscord(
            f"the {what} standings could not be posted once the earlier try's were removed",
            result=removed,
        ) from failure


#: The attribute marking a failure as the posting's own (`produce_stranding`).
_POSTING_ATTRIBUTE = "standings_posting"

#: What each stranding's *what* calls the standings a line of its picture speaks of.
_SUBJECTS = {"opening": "opening standings", "final": "final classification"}


async def produce_stranding(
    what: str, channel_id, posting, kept: dict[str, Any] | None = None, *,
    season_cancelled: bool = False,
) -> "list[PostedTable]":
    """Await *posting*, results' ``produce_standings``, and hand back the tables it put up, naming
    on its failure a table already sent.

    The ids are recorded only once the posting is done, so a table already sent when a later one
    failed is put on the failure for the job to keep, and the next try removes it. What the
    pictures drawn for it said, on the failure or kept from an earlier try (*kept*), is kept
    beside them, for the try that posts to hand back, worded for a season's cancellation where
    *season_cancelled*.
    """

    from leaguebot.framework.models.change import (
        StepFailedOnDiscord, drawn_lines_kept, left_standing,
    )
    from leaguebot.results.services.publishing.results_post_service import DRAWN_LINES_ATTRIBUTE

    try:
        return await posting
    except Exception as failure:
        setattr(failure, _POSTING_ATTRIBUTE, True)
        stranded = left_standing(failure).get("new")
        lines = drawn_lines_kept(kept) + _with_host_remedy(
            getattr(failure, DRAWN_LINES_ATTRIBUTE, ()), subject=_SUBJECTS[what],
            season_cancelled=season_cancelled,
        )
        if stranded:
            raise StepFailedOnDiscord(
                f"the {what} standings were posted in part and the rest was refused",
                result={"new": stranded, "channel_id": int(channel_id)},
            ).carrying(lines) from failure
        if lines and isinstance(failure, UPLOAD_FAULTS):
            raise StepFailedOnDiscord(f"the {what} standings could not be posted").carrying(
                lines
            ) from failure
        raise


async def standings_channel_of(db_path: str, division_id: int) -> int | None:
    """The standings channel *division_id* was given in `division_results_config`, or None where
    it never was."""
    from leaguebot.framework.db.database import get_connection

    async with get_connection(db_path) as db:
        config = await (
            await db.execute(
                "SELECT standings_channel_id FROM division_results_config WHERE division_id = ?",
                (division_id,),
            )
        ).fetchone()
    channel_id = config["standings_channel_id"] if config is not None else None
    return int(channel_id) if channel_id else None


async def post_opening_standings(
    driver_names_read: AwaitedHook,
    guild,
    db_path: str,
    division_id: int,
    *,
    now: datetime,
    drawing: "ImageDrawing | None" = None,
    as_text: bool = False,
    kept: dict[str, Any] | None = None,
    season_cancelled: bool = False,
) -> "list[PostedTable]":
    """Post one division's opening standings, both championships, raising where it cannot, and
    return the tables put up (none where nothing is posted).

    **The standings channel is read here, from `division_results_config`,** where results' own
    settings keep it, as the posting runs. **It returns without posting where no standings
    channel is set, or where no driver is ranked** (a division never given a channel, or one with
    nobody seated): a channel the guild no longer holds raises `StepFailedOnDiscord`, for the
    change queue to stop on. The ids are recorded by the step with its done mark
    (`record_posted`), not here, so a table already sent when a later one fails is named on the
    failure (`result`), and the job keeps it: the next try is handed it as *kept* and removes
    that copy, from the channel it was posted in, before it posts both again, failing again, with
    what it still has to remove, where a message will not delete. Once that copy is down, any
    failure of the try names what the try left, even nothing, so that the job no longer keeps the
    copy removed. *drawing* is the image module's, which draws the pictures (none is drawn where it
    is None); *as_text* leaves the graphic out, which is how a job retries [ARC-PST-013].
    *season_cancelled* words a failed picture's lines for a season's cancellation
    (:func:`produce_stranding`).
    """
    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.core.services.drivers.driver_names import read_driver_names
    from leaguebot.results.services.standings import standings_service
    from leaguebot.results.services.publishing.results_post_service import (
        produce_standings,
        reserves_in_standings,
    )

    opener = await _opening_round(db_path, division_id)
    if opener is None:
        return []
    removed = await remove_earlier_try(guild, kept, now=now)
    async with keeping(removed, "opening"):
        channel_id = await standings_channel_of(db_path, division_id)
        if not channel_id:
            return []
        channel = guild.get_channel(int(channel_id))
        if channel is None:
            raise StepFailedOnDiscord(
                f"the standings channel (id {channel_id}) is not in the server"
            )

        # Twice, deliberately. The order is taken on the name the sheet will actually draw, and the
        # names are resolved from Discord by user id, so the roster has to be known before it can be
        # ordered. The first pass is read only for who is in it; the second is the one that counts.
        roster = await standings_service.opening_driver_standings(db_path, division_id)
        names = await read_driver_names(
            db_path, driver_names_read, guild, [snapshot.driver_user_id for snapshot in roster],
            division_id=division_id,
        )
        driver_snaps = await standings_service.opening_driver_standings(db_path, division_id, names)
        team_snaps = await standings_service.opening_team_standings(db_path, division_id)
        if not driver_snaps:
            return []
        return await produce_stranding(
            "opening",
            channel_id,
            produce_standings(
                db_path,
                division_id,
                opener.id,
                opener.round_number,
                opener.track_name or "",
                channel,
                driver_snaps,
                team_snaps,
                guild,
                await reserves_in_standings(db_path, division_id),
                "",
                drawing=None if as_text else drawing,
                driver_names_read=driver_names_read,
                occasion=ClassificationOccasion.SEASON_OPENING,
            ),
            kept,
            season_cancelled=season_cancelled,
        )


async def final_round_on(db: Any, division_id: int) -> int | None:
    """*division_id*'s last round with results, or None where it has none, read on the
    completion's save's connection, signed up to core's `final_round_read`.

    The final classification is drawn against that round, whose classification it *is*: results'
    own read of its `session_results`, exactly as core's read used to be — except that the round
    ids themselves come from core's `division_rounds_on`, read on this same connection, rather
    than from a join of `rounds` into this query ([ARC-DAT-009]: a query that would join
    another owner's table is split at that line, each half asked of its owner).
    """
    for round_id in await division_rounds_on(db, division_id):
        cursor = await db.execute(
            "SELECT 1 FROM session_results WHERE round_id = ? AND status = 'ACTIVE' LIMIT 1",
            (round_id,),
        )
        if await cursor.fetchone() is not None:
            return round_id
    return None


async def season_standing_on(
    db: Any, division_id: int, accounts: Sequence[str]
) -> tuple[tuple[int, int] | None, int | None]:
    """A driver's last standing in *division_id* and the division's winner's points, read on the
    save's connection, signed up to core's `season_standing_read`.

    Core hands the accounts the driver has held, and writes the season's history entry from what
    this hands back: `((position, points) or None, winner's points or None)`. The standing is the
    driver's under whichever of *accounts* it stands in the latest round that holds one: a driver
    who changed account after the last round finished it under the old one. The winner's points
    are the most any driver holds in the latest round with a standing at all. The round ids come
    from core's `division_rounds_on`, newest first, read on this same connection, rather than from
    a join of `rounds` into these queries [ARC-DAT-009]. No standing is None, and so is a
    division with no standings.
    """
    rounds = await division_rounds_on(db, division_id)
    cursor = await db.execute(
        "SELECT round_id, MAX(total_points) FROM driver_standings_snapshots "
        "WHERE division_id = ? GROUP BY round_id",
        (division_id,),
    )
    winners = {int(row[0]): int(row[1]) for row in await cursor.fetchall()}
    standings: dict[int, tuple[int, int]] = {}
    if accounts:
        marks = ",".join("?" for _ in accounts)
        cursor = await db.execute(
            "SELECT round_id, standing_position, total_points FROM driver_standings_snapshots "
            f"WHERE division_id = ? AND driver_user_id IN ({marks}) ORDER BY id",  # noqa: S608
            (division_id, *accounts),
        )
        standings = {int(row[0]): (int(row[1]), int(row[2])) for row in await cursor.fetchall()}
    standing = next((standings[each] for each in rounds if each in standings), None)
    winner = next((winners[each] for each in rounds if each in winners), None)
    return standing, winner


async def _final_round(db_path: str, division_id: int, round_id: int):
    """The round the final classification is drawn against, read through core's `round_by_id`
    (never `rounds` itself, [ARC-DAT-009]) as the posting runs."""
    return await round_by_id(db_path, division_id, round_id)


async def post_final_standings(
    driver_names_read: AwaitedHook,
    guild,
    db_path: str,
    division_id: int,
    round_id: int,
    *,
    now: datetime,
    drawing: "ImageDrawing | None" = None,
    as_text: bool = False,
    kept: dict[str, Any] | None = None,
) -> "list[PostedTable]":
    """Post one division's final standings, both championships, raising where it cannot, and
    return the tables put up (none where nothing is posted).

    Drawn against *round_id*, the division's last round that has results, whose classification
    the final standings *are*: the season's last word, restated under its own heading rather than
    recomputed into something the round's own posting would disagree with. **They are posted
    beside the round's own standings, replacing nothing** [RES-STA-042]: the
    text is a new message, never an edit of the round's, and its ids are recorded against the
    division as its final classification (`record_posted`), not on the round's. The standings
    channel is read here, from `division_results_config`, as the posting runs. A division never
    given one posts nothing; one given a channel the guild no longer holds raises
    `StepFailedOnDiscord`, for the change queue to stop on. A division with no driver to rank
    posts nothing. A table already sent when a later one failed is named on the failure
    (`result`), and the job keeps it: the next try is handed it as *kept* and removes it before it
    posts both again, as the opening standings do. *as_text* leaves the graphic out, which is
    how a job retries [ARC-PST-013].
    """
    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.results.services.standings import standings_service
    from leaguebot.results.services.publishing.results_post_service import (
        driver_standings_for_display,
        produce_standings,
        reserves_in_standings,
    )

    last = await _final_round(db_path, division_id, round_id)
    if last is None:
        return []
    removed = await remove_earlier_try(guild, kept, now=now)
    async with keeping(removed, "final"):
        channel_id = await standings_channel_of(db_path, division_id)
        if not channel_id:
            return []
        channel = guild.get_channel(int(channel_id))
        if channel is None:
            raise StepFailedOnDiscord(
                f"the standings channel (id {channel_id}) is not in the server"
            )

        driver_snaps = await driver_standings_for_display(
            db_path, division_id, round_id, guild, driver_names_read
        )
        team_snaps = await standings_service.compute_team_standings(
            db_path, division_id, round_id
        )
        if not driver_snaps:
            return []
        return await produce_stranding(
            "final",
            channel_id,
            produce_standings(
                db_path,
                division_id,
                round_id,
                last.round_number,
                last.track_name or "",
                channel,
                driver_snaps,
                team_snaps,
                guild,
                await reserves_in_standings(db_path, division_id),
                "",
                drawing=None if as_text else drawing,
                driver_names_read=driver_names_read,
                occasion=ClassificationOccasion.SEASON_FINAL,
                fresh=True,
            ),
            kept,
        )


def posted_result(
    division_id: int,
    occasion: ClassificationOccasion,
    tables: "Sequence[PostedTable]",
    channel_id: int | None,
) -> dict[str, Any]:
    """What a classification step's job carries for `record_posted`: the division and occasion,
    and for each table put up the championship it carries and the messages it went out as, the
    anchor first.

    Beside them go every table's new ids, flattened, and the channel posted to (`new` and
    `channel_id`, as a round's standings carry them), so that where the save marking the step
    done fails, the job keeps what was sent and the next try, or `not_done` on a discard, reaches
    it, the ids not yet being recorded.
    """
    return {
        "division_id": division_id,
        "occasion": occasion.value,
        "new": [each_id for each in tables for each_id in each.new],
        "channel_id": channel_id,
        "tables": [
            {"championship": each.championship, "new": list(each.new)} for each in tables
        ],
    }


async def record_posted(db: "aiosqlite.Connection", _ctx: StepContext, result: StepResult) -> None:
    """Save a division's classification ids in the save that marks the posting done, committing
    nothing, so that the ids and the mark stand or fall together [ARC-CHG-018]. A table with no
    message is a championship a text table replaced: its id is forgotten."""
    from leaguebot.results.services.publishing.results_post_service import (
        set_classification_message_id_on,
    )

    for table in result.result.get("tables", []):
        if table["championship"] is None:
            continue
        new = table["new"]
        await set_classification_message_id_on(
            db, int(result.result["division_id"]),
            ClassificationOccasion(result.result["occasion"]),
            new[0] if new else None, table["championship"],
            message_ids=json.dumps(new) if new else None,
            channel_id=result.result["channel_id"],
        )


async def placements_confirmed_on(
    db: Any, division_id: int, division_name: str
) -> tuple[PlannedStep, ...]:
    """Results' own job of placements confirmed (the season's approval): its opening standings
    for *division_id*, planned whatever results' switch says — :func:`opening_steps`'
    `still_due` drops it as it runs where results is off."""
    return (PlannedStep(OPENING_STANDINGS, {"division_id": division_id, "division_name": division_name}),)


async def season_completed_on(
    _db: Any, division_id: int, division_name: str, round_id: int
) -> tuple[PlannedStep, ...]:
    """Results' own job of a season completed: its final standings for *division_id*, drawn
    against *round_id*, planned whatever results' switch says — :func:`final_steps`' `still_due`
    drops it as it runs where results is off."""
    return (
        PlannedStep(
            FINAL_STANDINGS,
            {"division_id": division_id, "division_name": division_name, "round_id": round_id},
        ),
    )


def _posted_pictures(
    ctx: StepContext, tables: "Sequence[PostedTable]", *, subject: str,
    season_cancelled: bool = False,
) -> PictureLines:
    """What a job that has posted the *subject*'s *tables* hands back of its pictures: the lines
    an earlier try kept, the drawing's, and one for each picture that went out as text. With no
    table put up, only what was kept (`kept_without_missed`)."""
    if not tables:
        return kept_without_missed(ctx.kept)
    new = _with_host_remedy(
        (line for table in tables for line in table.lines), subject=subject,
        season_cancelled=season_cancelled,
    )
    pictured = framed_picture_lines(
        ctx.named, ctx.what, new, kept=ctx.kept, label=subject
    ).text_now(TextOutcome.SENT)
    before = len(pictured.lines)
    pictured = pictured.plus(*_refused_picture_lines(
        ctx, tables, subject=subject, season_cancelled=season_cancelled
    ))
    as_text = [table for table in tables if table.fault is not None]
    return standings_missed(
        pictured, new,
        refused={
            table.championship: (table.fault, before + n)
            for n, table in enumerate(as_text) if table.championship and table.fault is not None
        },
        undrawn={
            table.championship: table.undrawn_line
            for table in tables if table.championship and table.undrawn_line is not None
        },
        nothing_to_put_right=season_cancelled,
        texts=dict.fromkeys(STANDINGS_ID_COLUMNS, TextOutcome.SENT),
    )


async def post_opening(
    ctx: StepContext, drawing: "ImageDrawing | None", driver_names_read: AwaitedHook
) -> StepResult:
    """Run a job that posts the opening standings of the division its step names
    (`division_id`, `division_name`), and give it its result: what `record_posted` records, and
    the job's log lines and picture notices.

    Run by the approval's job and by a cancellation's repost (`standings_redraw`). It posts as
    :func:`post_opening_standings` does, the picture where *drawing* (the image module's) has one
    and as text on a later try, and raises for the queue to stop on."""
    season_cancelled = ctx.kind == SEASON_CANCEL
    guild = await require_guild(ctx.bot)
    division_id = int(ctx.step_payload["division_id"])
    channel_id = await standings_channel_of(ctx.db_path, division_id)
    try:
        tables = await post_opening_standings(
            driver_names_read, guild, ctx.db_path, division_id, drawing=drawing,
            as_text=ctx.tries > 0, kept=ctx.kept, now=ctx.now, season_cancelled=season_cancelled,
        )
    except (StepFailedOnDiscord, *UPLOAD_FAULTS) as failure:
        _raise_keeping_refused_pictures(
            ctx, failure, subject="opening standings", season_cancelled=season_cancelled
        )
    pictured = _posted_pictures(
        ctx, tables, subject="opening standings", season_cancelled=season_cancelled
    )
    return StepResult(
        result={
            **posted_result(
                division_id, ClassificationOccasion.SEASON_OPENING, tables, channel_id
            ),
            **pictured.result(),
        },
        lines=pictured.lines, linked=pictured.linked, drawn=pictured.drawn(),
    )


async def describe_opening(ctx: StepContext) -> str:
    """What a job that posts the opening standings was doing, for the line its stop writes."""
    return f"posting the opening standings of **{ctx.step_payload['division_name']}**"


def opening_steps(
    modules: ModuleService, drawing: "ImageDrawing", driver_names_read: AwaitedHook
) -> dict[str, Step]:
    """Results' step definition for the opening standings, signed up to
    *placements_confirmed_steps* beside :func:`placements_confirmed_on`. The builder hands in
    *modules*, as it hands cancellation's steps theirs, so that `still_due` reads results'
    switch without looking the service up on the bot [ARC-LAY-035]."""

    async def run(ctx: StepContext) -> StepResult:
        return await post_opening(ctx, drawing, driver_names_read)

    async def still_due(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    def not_done(view: Any) -> str:
        """The lines a discarded opening standings job leaves for doing by hand, joined by a
        plain newline: `kept_line`'s caller (`_left`, which names no module [ARC-MOD-004])
        splits them apart again, so that a table left standing in part gets its own "not done:"
        line in the approval's log and its own bullet in the reply."""
        line = (
            f"**{view.payload['division_name']}** — its opening standings could not be "
            f"posted. No command posts them again; the first round's results post the "
            f"standings as usual."
        )
        stranded = (view.result or {}).get("new")
        if stranded:
            ids = ", ".join(str(each_id) for each_id in stranded)
            line += (
                f"\n**{view.payload['division_name']}** — a part of its opening standings "
                f"was posted before the job stopped and stands in "
                f"<#{(view.result or {}).get('channel_id')}> (message {ids}): delete it by hand."
            )
        return line

    return {
        OPENING_STANDINGS: Step(
            OPENING_STANDINGS, StepKind.ACT, run, still_due=still_due, describe=describe_opening,
            record=record_posted, not_done=not_done,
        ),
    }


def final_steps(
    modules: ModuleService, drawing: "ImageDrawing", driver_names_read: AwaitedHook
) -> dict[str, Step]:
    """Results' step definition for the final standings, signed up to
    *season_completed_steps* beside :func:`season_completed_on`. The builder hands in *modules*,
    as it hands the opening standings' theirs, so that `still_due` reads results' switch
    without looking the service up on the bot [ARC-LAY-035]."""

    async def run(ctx: StepContext) -> StepResult:
        guild = await require_guild(ctx.bot)
        each = ctx.step_payload
        division_id = int(each["division_id"])
        channel_id = await standings_channel_of(ctx.db_path, division_id)
        try:
            tables = await post_final_standings(
                driver_names_read, guild, ctx.db_path, division_id, int(each["round_id"]),
                drawing=drawing, as_text=ctx.tries > 0, kept=ctx.kept, now=ctx.now,
            )
        except (StepFailedOnDiscord, *UPLOAD_FAULTS) as failure:
            _raise_keeping_refused_pictures(ctx, failure, subject="final classification")
        pictured = _posted_pictures(ctx, tables, subject="final classification")
        return StepResult(
            result={
                **posted_result(
                    division_id, ClassificationOccasion.SEASON_FINAL, tables, channel_id
                ),
                **pictured.result(),
            },
            lines=pictured.lines, linked=pictured.linked, drawn=pictured.drawn(),
        )

    async def still_due(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    async def describe(ctx: StepContext) -> str:
        return f"posting the final standings of **{ctx.step_payload['division_name']}**"

    def not_done(view: Any) -> str:
        """The lines a discarded final standings job leaves for doing by hand, joined by a
        plain newline: `kept_line`'s caller splits them apart again, so that a table left
        standing in part gets its own "not done:" line in the completion's log and its own
        bullet in the reply, word for word as the completion used to word it."""
        line = (
            f"**{view.payload['division_name']}** — its final classification could not be "
            "posted. No command posts it again."
        )
        stranded = (view.result or {}).get("new")
        if stranded:
            ids = ", ".join(str(each_id) for each_id in stranded)
            line += (
                f"\n**{view.payload['division_name']}** — a part of its final classification "
                f"was posted before the job stopped and stands in "
                f"<#{(view.result or {}).get('channel_id')}> (message {ids}): delete it by hand."
            )
        return line

    return {
        FINAL_STANDINGS: Step(
            FINAL_STANDINGS, StepKind.ACT, run, still_due=still_due, describe=describe,
            record=record_posted, not_done=not_done,
        ),
    }
