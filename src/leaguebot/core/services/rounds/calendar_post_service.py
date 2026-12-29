"""Post a division's calendar, as a graphic or as text.

**The branch this service exists for.** When the images module is enabled and the
`calendar` aspect is toggled on, the calendar is conveyed as a generated image. When
either is off — or when the generation meets a fatal error on a posting nobody commanded —
it is conveyed in the traditional textual manner. Priority is given to the graphic where
one can be produced; the text is what the league falls back to, never what it loses.

**Only the textual form carries a heading:**

    📅 **Elite — Race Calendar**

A graphic does not. The picture draws the division's own name and says what it is, so a
line of message text above it repeats the picture rather than introducing it, and the
lineup graphic carries none either. The heading is still built in one place, because the text is
posted from two — the first try and the retry that follows a refusal, both of them the change
queue's.

Both forms post the calendar and nothing more: the id is saved with the post's mark and the
message it replaces is deleted by a job after it (`standing_posts`), so whichever posted last is the
one the next replacement deletes.
"""
from __future__ import annotations

import dataclasses
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, overload

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    GuildUnavailable,
    PlannedStep,
    StepKind,
    StepFailedOnDiscord,
    DRAWN_KEYS,
    RESULT_DRAWN,
    RESULT_NOTICES,
    StepResult,
    Verdict,
    DrawnKept,
    DrawnNotices,
    PictureMissed,
    TextOutcome,
    drawn_kept,
)
from leaguebot.core.models.fault_source import FaultSource, FaultWords
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.models.season import ONGOING_STAGES, STAGES_OF_STATUS, SeasonStage, SeasonStatus
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.change_types import (
    CheckContext,
    ChangeType,
    OutcomeContext,
    Step,
    StepContext,
    StepView,
    drawn_notices_of,
)
from leaguebot.core.stores import division_store
from leaguebot.core.services.modules.image_drawing import (
    CalendarPicture, ImageDrawing, picture_remedy, why_not_drawn,
)
from leaguebot.core.services.seasons.season_end_changes import SEASON_CANCEL
from leaguebot.framework.services.posting.standing_post_handler import post_standing
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS, describe_fault
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import (
    PictureLines, drawn_notices_line, drawn_notices_section, refusal_line, reply_reason,
)
from leaguebot.core.utils.season_gate import stage_label, stage_refusal

if TYPE_CHECKING:
    from leaguebot.core.services.seasons.season_service import SeasonService

log = logging.getLogger(__name__)

#: A round's status once it is called off; read from the round model rather than restated.
CANCELLED_STATUS = RoundStatus.CANCELLED.value


async def tracks_by_name(db_path: str) -> dict:
    """The track registry keyed by name.

    Rounds record a track's **name**, not an id (there is no foreign key), so this is the
    join the calendar makes for a round's country and grand prix name. A name matching no
    entry leaves both mandatory values undeterminable, which is fatal [IMG-CAL-006]: drawn as
    a mystery round, a real one would be shown as something it is not. The text prints the
    round's track name and needs no entry, so it cannot fail this way.
    """
    from types import SimpleNamespace

    from leaguebot.core.services.rounds.track_service import get_all_tracks

    async with get_connection(db_path) as db:
        rows = await get_all_tracks(db)
    return {
        row["name"]: SimpleNamespace(
            name=row["name"], gp_name=row["gp_name"], country=row["country"]
        )
        for row in rows
    }


def calendar_heading(division_name: str) -> str:
    """The heading both forms carry. The textual flow's own string, kept in one place."""
    return f"\U0001f4c5 **{division_name} — Race Calendar**"


def textual_calendar(division_name: str, rounds) -> str:
    """The traditional posting: a heading and one line per round.

    A round's time is a Discord timestamp, which every reader sees in their own zone —
    the one thing the graphic cannot do [COR-CAL-002, IMG-SHW-018].

    A cancelled round keeps its line, struck through and marked, so the calendar still shows
    the season as it was planned and says which weekend was called off. Every other
    line is unchanged, byte for byte.
    """
    lines = [calendar_heading(division_name)]
    # Ordered by the moment each is run, not by the round number [COR-CAL-002]. The image module
    # changes nothing in this text, byte for byte.
    for entry in sorted(rounds, key=lambda r: r.scheduled_at):
        unix = int(entry.scheduled_at.timestamp())
        track = entry.track_name or "Mystery"
        line = f"Round {entry.round_number}: {track} — <t:{unix}:F>"
        if getattr(entry, "status", None) == CANCELLED_STATUS:
            line = f"~~{line}~~ — Cancelled"
        lines.append(line)
    return "\n".join(lines)


#: The attribute under which a `StepFailedOnDiscord` the calendar's post raises holds the
#: `CalendarPosting` the picture drawn before it came back with, for the job to keep its lines on
#: its stop.
POSTING_ATTRIBUTE = "calendar_posting"


@dataclass
class CalendarPosting:
    """What one division's calendar posting produced."""

    division_id: int
    posted_as_image: bool = False
    #: Every message the calendar was posted in, in order; empty where nothing was posted.
    message_ids: list[int] = field(default_factory=list)
    channel_id: int | None = None
    problem: str | None = None
    fault_source: FaultSource = FaultSource.LEAGUE
    notices: list[str] = field(default_factory=list)
    #: A graphic was wanted and could not be drawn, *problem* saying why.
    not_drawn: bool = False
    #: The send was of the graphic, not of the text.
    sent_picture: bool = False

    @property
    def fell_back(self) -> bool:
        """True where a graphic was wanted, could not be made, and text stood in its place.

        Not true for every problem: an unset calendar channel is also a `problem` with no
        picture, but posts nothing at all (no `message_ids`), so it is a fallback to nothing
        rather than to text.
        """
        return (
            self.problem is not None
            and not self.posted_as_image
            and bool(self.message_ids)
        )


#: The calendar's command-output states, mirroring ``image_lineup_post``'s. Named here
#: rather than imported so the calendar's own branch keeps its vocabulary in one file.
#:
#: The league does not convey its calendar as a graphic — the caller posts its text.
NOT_APPLICABLE = "NOT_APPLICABLE"
#: A graphic was drawn and is the caller's to send and discard.
DREW = "DREW"
#: A graphic was wanted and could not be made. A **commanded** posting rejects rather than
#: substitutes text [COR-CAL-017, IMG-PST-008], so the message says what is at fault.
REJECTED = "REJECTED"


@dataclass
class CalendarCommandOutcome:
    """What a command-output calendar render produced."""

    action: str = NOT_APPLICABLE
    message: str | None = None
    notices: list = field(default_factory=list)
    png_path: Path | None = None
    fault_source: FaultSource = FaultSource.LEAGUE

    @property
    def drew(self) -> bool:
        return self.action == DREW


async def render_for_command(
    drawing: ImageDrawing,
    division,
    rounds,
    tracks,
    *,
    season_number=None,
) -> CalendarCommandOutcome:
    """Produce a division's calendar PNG as **command output**, posting it nowhere.

    The counterpart of the image drawing's `draw_review_lineup`, and it exists for the
    same reason: `/season placements-review` shows a manager what their league will see, and that is
    not the calendar *of record*. This function writes no ``calendar_message_ids``, deletes
    nothing from the calendar channel and touches no channel at all — which
    :func:`post_division_calendar` necessarily does, and is why a flag on it would not
    serve.

    The caller owns the returned path and must hand it to *drawing*'s ``discard_picture``.
    """
    if not await drawing.calendar_wanted():
        return CalendarCommandOutcome()

    try:
        picture = await drawing.draw_calendar(
            division, rounds, tracks, season_number=season_number
        )
    except Exception as exc:  # noqa: BLE001 — a resolution fault, reported like any other
        log.exception("calendar: command render raised for division %s", division.id)
        return CalendarCommandOutcome(
            action=REJECTED,
            message=_not_drawn_words(describe_fault(exc), FaultSource.BOT),
            fault_source=FaultSource.BOT,
        )

    notices = list(picture.notices)
    if picture.problem is not None:
        return CalendarCommandOutcome(
            action=REJECTED,
            message=_not_drawn_words(picture.problem, picture.fault_source),
            notices=notices,
            fault_source=picture.fault_source,
        )
    if picture.path is None:
        return CalendarCommandOutcome(
            action=REJECTED,
            message="\u274c The calendar image could not be drawn.",
            notices=notices,
        )

    return CalendarCommandOutcome(action=DREW, notices=notices, png_path=picture.path)


def _not_drawn_words(reason: str, source: FaultSource) -> FaultWords:
    """The command's words for a calendar that could not be drawn, carrying *reason* bare
    (`FaultWords`) for what says why in words of its own."""
    return FaultWords(
        f"\u274c The calendar image could not be drawn \u2014 {reason}", source, reason=reason
    )


@posts_in_a_job
async def replace_calendar_message(
    channel,
    *,
    content: str | None,
    image_path: Path | None,
) -> list[int]:
    """Post the calendar that replaces the division's last, and give the id of each message it
    is posted in, in order: a textual calendar too long for one Discord message is several.

    It goes through the standing-post handler and notifies nobody.

    Deleting the messages replaced is the job after this one (`standing_posts`), and saving the
    ids is the post job's `record`: this sends and nothing else, so a post Discord refuses can
    never have taken the old calendar down.

    *content* is None for a graphic, which carries no message text of its own, and the
    textual calendar otherwise. Discord accepts a message with an attachment and no text;
    it would refuse one with neither, which is why None never reaches the branch below
    that sends without a file.
    """
    import discord

    if image_path is not None:
        # Closed here, where the attachment is, so the file's handle is released before
        # the caller's `finally` hands the path to `drawing.discard_picture` — the only
        # place the render itself is released, so core need not import the image
        # module's own discard, which knows its render directories as its private rule.
        try:
            attachment = discord.File(str(image_path), filename=image_path.name)
        except OSError as exc:
            # A fault of the host's files, raised as one so that the post job, which takes an
            # `OSError` from the send for Discord's, does not blame it on Discord.
            raise RuntimeError(f"the calendar picture {image_path} could not be opened") from exc
        try:
            return await post_standing(
                channel, content, mentions=discord.AllowedMentions.none(), file=attachment
            )
        finally:
            attachment.close()
    return await post_standing(channel, content, mentions=discord.AllowedMentions.none())


async def post_division_calendar(
    drawing: ImageDrawing,
    guild,
    division,
    rounds,
    tracks,
    *,
    season_number=None,
    commanded: bool = False,
    as_text: bool = False,
) -> CalendarPosting:
    """Convey one division's calendar, as a graphic where one can be produced.

    *commanded* distinguishes a posting a user asked for from one reached at a schedule or
    at approval [COR-CAL-017, IMG-PST-008]. An uncommanded posting falls back to the text; a
    commanded one does not — the caller is told what is at fault and nothing is posted, so
    the one person able to fix the template is given the chance.

    A job on the change queue calls this, so a Discord fault raises `StepFailedOnDiscord` from
    the fault for the queue to stop on: a calendar channel that is set and no longer on the
    server, or a send Discord refuses or does not answer (`UPLOAD_FAULTS`). Nothing goes to the
    old retry queue, the queue's own stop and retry being the retry. The posting saves nothing and
    deletes nothing: the id is the job's `record` and the old calendar the job's after it. A
    calendar channel never set still returns the posting with its problem, there being nothing to
    retry.

    *as_text* posts the textual calendar without drawing: the retry of a job whose picture
    could not be posted goes as text [COR-CAL-022, ARC-PST-013].
    """
    import discord

    result = CalendarPosting(division_id=division.id)

    channel = guild.get_channel(division.calendar_channel_id) if guild else None
    result.channel_id = division.calendar_channel_id or None
    if channel is None:
        if division.calendar_channel_id:
            raise StepFailedOnDiscord(
                f"the calendar channel <#{division.calendar_channel_id}> of {division.name} "
                "is no longer on the server"
            )
        result.problem = "no calendar channel is configured for this division"
        return result

    # A graphic carries no heading. The picture draws the division's own name and says
    # what it is, so a line of message text above it repeats the picture rather than
    # introducing it — the lineup graphic has never carried one either. The textual
    # calendar keeps its heading below, where it is the only thing naming the list.
    content: str | None = None
    image_path: Path | None = None

    # Everything from the render to the post sits inside one `finally`, so the picture is
    # released whichever way this ends — posted, refused to a commanded caller, or lost to
    # a Discord fault that stops the change queue at the posting.
    try:
        if not as_text and await drawing.calendar_wanted():
            picture: CalendarPicture | None
            try:
                picture = await drawing.draw_calendar(
                    division, rounds, tracks, season_number=season_number
                )
            except Exception as exc:  # noqa: BLE001
                log.exception("calendar: render raised for division %s", division.id)
                picture = None
                result.problem = describe_fault(exc)
                result.fault_source = FaultSource.BOT
            if picture is not None:
                result.notices = list(picture.notices)
                if picture.problem is not None:
                    result.problem = picture.problem
                    result.fault_source = picture.fault_source
                elif picture.path is not None:
                    image_path = picture.path

            result.not_drawn = result.problem is not None
            if result.problem is not None and commanded:
                # Commanded: reject, post nothing, delete nothing.
                return result

        if image_path is None:
            # Either the league conveys its calendar as text, or a graphic was wanted and
            # could not be made and this posting is not one a user commanded.
            content = textual_calendar(division.name, rounds)

        result.sent_picture = image_path is not None
        try:
            message_ids = await replace_calendar_message(
                channel, content=content, image_path=image_path
            )
        except UPLOAD_FAULTS as exc:
            failure = StepFailedOnDiscord(
                f"the calendar of {division.name} could not be posted: "
                f"{str(exc) or type(exc).__name__}"
            )
            setattr(failure, POSTING_ATTRIBUTE, result)
            raise failure from exc

        result.message_ids = message_ids
        result.posted_as_image = image_path is not None
        return result
    finally:
        drawing.discard_picture(image_path)


# ── /division calendar-sync, on the change queue ─────────────────────────────

#: The kind of the change that posts a division's calendar again on a member's command.
CALENDAR_SYNC = "calendar.sync"
POST_CALENDAR = "post_calendar"
CLOSE = "close"
#: The command `calendar_sync_change` carries out, as a league types it, without its slash.
SYNC_COMMAND = "division calendar-sync"
_COMMAND = f"`/{SYNC_COMMAND}`"

#: What puts a calendar fallen back to text right, by where its fault lies (`picture_remedy`): for
#: the league's own, correct the template, then run the sync command, which is refused once every
#: division is done; for the bot's or the host's, the command alone, once the fault is cleared. A
#: season being cancelled as the posting ran has none, the command being no longer there.
_RUN_THE_SYNC = "run `/division calendar-sync` while the season is still being raced"
_FIX_IT = f"fix the calendar template, then {_RUN_THE_SYNC}"
#: What a discard that leaves a calendar unposted is named as, with what puts it right.
CALENDAR_NOT_POSTED = (
    f"the calendar could not be posted, and a league admin discarded it; {_RUN_THE_SYNC}"
)
_NOTHING_PUTS_IT_RIGHT = (
    "nothing does; no command posts the picture again now the season is cancelled, and the "
    "text calendar stands"
)


def calendar_left_undone(view: StepView) -> str | None:
    """What a league admin's discard of one of a calendar's two jobs leaves undone, with what puts
    it right, for the outcome of the change that planned them: the post (`post_calendar`), or the
    deletion of the calendar it replaced, a `delete_replaced` told from a module's own replaced
    post by the job's `what`. None for any other job. The caller asks it of a discarded job alone,
    and words for itself a season cancelled for good, where no command posts the calendar again."""
    if view.name == POST_CALENDAR:
        return CALENDAR_NOT_POSTED
    if view.name != standing_posts.DELETE_REPLACED or view.payload.get("what") != "calendar":
        return None
    where, them = standing_posts.left_behind(view)
    return f"the earlier calendar could not be deleted ({where}); delete {them} by hand"


def _fallen_back_to_text_line(
    ctx: StepContext, division_name: str, problem: str, source: FaultSource
) -> str:
    """The `post_calendar` job's own log line where its calendar fell back to text, opening with
    the member and the change it ran for, as every other job line does [COR-LOG-007],
    then naming the division, the problem, and what puts it right [COR-CAL-018]. A season being
    cancelled by the change this job runs for is read from the change's own kind, there being no
    command left once the season is cancelled that posts the picture again. Otherwise what puts it
    right is worded by where the fault lies, *source*."""
    put_right = (
        _NOTHING_PUTS_IT_RIGHT if ctx.kind == SEASON_CANCEL
        else picture_remedy(source, template=_FIX_IT, then=_RUN_THE_SYNC)
    )
    return (
        f"{ctx.named} | {ctx.what} | Calendar posted as text\n"
        f"  division: {division_name}\n"
        f"  problem: {problem}\n"
        f"  to put it right: {put_right}"
    )


def _drawn_as(division_name: str, season_number: int | None) -> str:
    """What the calendar's log line, and the reply listing its notices, call the picture: the
    season and the division it is of [IMG-PST-022], the season left out only where
    its number is unknown."""
    season = f"Season {season_number} " if season_number is not None else ""
    return f"calendar — {season}{division_name}"


def _notices_index(
    kept: DrawnKept, earlier: tuple[str, ...], notices: tuple[str, ...]
) -> int | None:
    """The index, among a `post_calendar` try's lines, of the one holding the calendar's notices:
    the one an earlier try kept where it kept notices (a picture is drawn on the first try alone),
    else this try's own, which comes first of its lines after those kept from before, and None
    where the picture had no notices."""
    if kept.pictures:
        return kept.linked
    return len(earlier) if notices else None


def _posting_lines(
    ctx: StepContext,
    division_name: str,
    season_number: int | None,
    posting: CalendarPosting,
    *,
    text_stands: bool,
) -> tuple[str, ...]:
    """The `post_calendar` job's lines for what the picture drawn came back with: the notices as
    one line naming the calendar, its season and its division, which is where they reach the log
    channel (the drawing writes none itself), and where the text stands in its place, the line
    saying so."""
    lines: tuple[str, ...] = ()
    if posting.notices:
        lines += (drawn_notices_line(
            ctx.named, ctx.what, _drawn_as(division_name, season_number), posting.notices
        ),)
    if text_stands and posting.problem is not None:
        lines += (_fallen_back_to_text_line(
            ctx, division_name, str(posting.problem), posting.fault_source
        ),)
    return lines


def _not_drawn(
    ctx: StepContext, label: str, posting: CalendarPosting, *, text: TextOutcome,
    line: int | None = None,
) -> PictureMissed:
    """The calendar as a picture that could not be drawn (`CalendarPosting.not_drawn`), *text*
    being what became of the text sent in its place and *line* the index of the line saying it was
    posted as text. Under a season's cancellation nothing puts it right, and the reason stands
    alone."""
    why = why_not_drawn(
        str(posting.problem), posting.fault_source,
        template=None if ctx.kind == SEASON_CANCEL else "calendar",
    )
    return PictureMissed(label=label, why=why, text=text, line=line)


def calendar_steps(seasons: "SeasonService", drawing: ImageDrawing) -> dict[str, Step]:
    """The jobs that post a division's calendar, for a change type's `steps`: `post_calendar`
    and the `delete_replaced` it plans (`standing_posts`).

    The payload is `{"division_id", "division_name"}` and the change's `season_id` and
    `season_number`, each the job's own where it carries one. Optional: `"round_ids"`, rounds
    called off, drawn as cancelled; `"only_if_posted": True`, to post again only a calendar
    already posted; `"commanded": True`, for a posting a member asked for [COR-CAL-017,
    IMG-PST-008]. The division, its rounds and the calendar it replaces are read as the job runs, a
    retry posts the text, and the new id is saved with the job's mark. A try after a save
    that failed removes the copy it sent first. A commanded posting whose picture could not be
    drawn posted nothing, so a try after its save failed gives that refusal again and posts
    nothing either [COR-CAL-017, IMG-PST-008].

    *drawing* is the image module's answer to core's drawing protocol, the one the builder
    attaches to the bot and hands to every change that plans this job: `post_calendar`
    draws through it rather than reaching into the bot, so a stand-in can answer for a test
    without a template or a rasteriser.
    """

    def value_of(ctx: StepContext, key: str) -> Any:
        """The job's own value, else the change's."""
        return ctx.step_payload.get(key, ctx.payload.get(key))

    async def division_of(ctx: StepContext) -> Any:
        wanted = int(value_of(ctx, "division_id"))
        return next(
            (each for each in await seasons.get_divisions(int(value_of(ctx, "season_id")))
             if each.id == wanted),
            None,
        )

    async def still_due(ctx: StepContext) -> bool:
        division = await division_of(ctx)
        if division is None:
            return False
        return not value_of(ctx, "only_if_posted") or bool(division.calendar_message_ids)

    async def post_calendar(ctx: StepContext) -> StepResult:
        # What the picture said when it was drawn, on the first try, is kept with every stop that
        # follows, so that the try which posts hands it back, never lost with a stopped post.
        kept = drawn_kept(ctx.kept)
        earlier = kept.lines
        # A picture no text ever stands for is a commanded posting's refusal, which only the save
        # after it can have failed: given again as it was, never drawn again or posted as text.
        if any(each.text is TextOutcome.NONE for each in kept.missed):
            return StepResult(
                result={k: v for k, v in (ctx.kept or {}).items() if k not in DRAWN_KEYS},
                lines=earlier, linked=kept.linked, drawn=kept,
            )
        try:
            await standing_posts.remove_kept(ctx.bot, ctx.kept)
        except StepFailedOnDiscord as stop:
            raise kept.carried_by(stop) from stop.__cause__
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise GuildUnavailable("the league's server is not in the cache")
        division = await division_of(ctx)
        if division is None:
            raise LookupError(f"division {value_of(ctx, 'division_id')} is no longer there")
        season_number = value_of(ctx, "season_number")
        if not season_number:
            log.warning(
                "calendar: season %s carries no number; the calendar of %s will draw 'SEASON 0'",
                value_of(ctx, "season_id"),
                division.name,
            )
        called_off = {int(each) for each in value_of(ctx, "round_ids") or []}
        rounds = await seasons.get_division_rounds(division.id)
        if called_off:
            rounds = [
                dataclasses.replace(each, status=CANCELLED_STATUS)
                if each.id in called_off else each
                for each in rounds
            ]
        label = _drawn_as(division.name, season_number)

        def said(lines: tuple[str, ...], notices: tuple[str, ...]) -> PictureLines:
            """The job's *lines*, with the pictures an earlier try kept and this try's, drawn
            with *notices*."""
            own = (DrawnNotices(label, notices),) if notices else ()
            return PictureLines(
                lines, kept.pictures + own, _notices_index(kept, earlier, notices), kept.missed
            )

        try:
            posting = await post_division_calendar(
                drawing,
                guild,
                division,
                rounds,
                await tracks_by_name(ctx.db_path),
                season_number=season_number,
                commanded=bool(value_of(ctx, "commanded")),
                as_text=ctx.tries > 0,
            )
        except StepFailedOnDiscord as stop:
            refused: CalendarPosting | None = getattr(stop, POSTING_ATTRIBUTE, None)
            if refused is None:
                # Stopped before the send: what became of an earlier picture's text stands.
                raise said(earlier, ()).carried_by(stop) from stop.__cause__
            lines = earlier + _posting_lines(
                ctx, division.name, season_number, refused, text_stands=True
            )
            pictured = said(lines, tuple(refused.notices))
            cause = stop.__cause__
            assert cause is not None, "a refused send is raised from its fault"
            if refused.sent_picture:
                pictured = pictured.missing(
                    PictureMissed(label=label, why=None, text=TextOutcome.NEXT)
                )
            else:
                if refused.not_drawn:
                    # The line saying it was posted as text is the last of this try's.
                    pictured = pictured.missing(_not_drawn(
                        ctx, label, refused, text=TextOutcome.NEXT, line=len(lines) - 1,
                    ))
                pictured = pictured.text_failed(cause)
            raise pictured.carried_by(stop) from cause
        lines = earlier + _posting_lines(
            ctx, division.name, season_number, posting, text_stands=posting.fell_back
        )
        pictured = said(lines, tuple(posting.notices))
        if posting.message_ids and not posting.sent_picture:
            pictured = pictured.text_now(TextOutcome.SENT)
        if posting.not_drawn:
            # A commanded posting posts nothing, so no text ever stands for the picture.
            pictured = pictured.missing(
                _not_drawn(
                    ctx, label, posting, text=TextOutcome.SENT, line=len(lines) - 1,
                ) if posting.message_ids
                else _not_drawn(ctx, label, posting, text=TextOutcome.NONE)
            )
        return StepResult(
            result={
                "division": division.name,
                "problem": posting.problem,
                "fault_source": posting.fault_source.value,
                RESULT_NOTICES: [
                    *(text for picture in kept.pictures for text in picture.notices),
                    *posting.notices,
                ],
                RESULT_DRAWN: _drawn_as(division.name, season_number),
                "rejected": posting.problem is not None and not posting.message_ids,
                "posted_as_image": posting.posted_as_image,
                "new": posting.message_ids or None,
                "old": division.calendar_message_ids,
                "old_channel_id": division.calendar_message_channel_id,
                "channel_id": posting.channel_id,
            },
            lines=lines,
            linked=pictured.linked,
            drawn=pictured.drawn(),
            # A posting that put nothing up (a commanded render that failed) replaces nothing.
            then=standing_posts.replaced(
                posting.channel_id, division.calendar_message_ids, posting.message_ids,
                what="calendar", division_name=division.name,
                old_channel_id=division.calendar_message_channel_id,
            ) if posting.message_ids else (),
        )

    async def record(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        new = result.result.get("new")
        if new:
            await division_store.record_calendar(
                db, int(value_of(ctx, "division_id")), new, result.result.get("channel_id")
            )

    async def describe(ctx: StepContext) -> str:
        return f"posting the calendar of **{value_of(ctx, 'division_name')}**"

    return {
        POST_CALENDAR: Step(
            POST_CALENDAR, StepKind.ACT, post_calendar, still_due=still_due,
            describe=describe, record=record,
        ),
        standing_posts.DELETE_REPLACED: standing_posts.delete_replaced_step(),
    }


@overload
def sync_refusal(stage: None) -> str: ...
@overload
def sync_refusal(stage: SeasonStage) -> str | None: ...
def sync_refusal(stage: SeasonStage | None) -> str | None:
    """The refusal of `/division calendar-sync` where the live season stands at *stage*
    (`None` where there is none), or `None` where the sync may run.

    The one statement of the stages the sync runs in, which the command and the change's check
    both answer by so that the two cannot disagree. A calendar is first posted when the season's
    placements are confirmed, so a season still in its setup has none to post again and a sync
    would stand in the calendar channel as though it had been approved: refused, saying why and
    naming the stage. From confirmation on, every ongoing stage — a signup window or its
    placements included — runs it, and it is refused again once every division is done. The
    other refusals are the shared ones (`stage_refusal`), word for word. Where there is no season
    (*stage* `None`) the answer is always a refusal, which the first overload says.
    """
    if stage in STAGES_OF_STATUS[SeasonStatus.SETUP]:
        return (
            "❌ A division's calendar is first posted when the season's placements are "
            f"confirmed, so `/{SYNC_COMMAND}` is not available until then. "
            f"The season stands at **{stage_label(stage)}**."
        )
    return stage_refusal(stage, SYNC_COMMAND, stages=ONGOING_STAGES)


def calendar_sync_change(seasons: "SeasonService", drawing: ImageDrawing) -> ChangeType:
    """`/division calendar-sync` carried out on the change queue, whole: it only posts.

    A member's change, acknowledged at once and the acknowledgement updated with the outcome.
    Its check holds the command's gates again as the change runs (core specification [COR-QUE-014]):
    the season's stage, the division still of the season and its
    calendar channel. Repeatable, a repost reading what it posts when it runs. A commanded
    posting: a render that fails posts nothing and the closing job writes the refusal.

    *drawing* is the image module's own answer to core's drawing protocol, handed by the
    builder and passed straight on to `calendar_steps`.
    """

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        season = await seasons.get_setup_or_active_season()
        if season is None:
            return Verdict.refuse(sync_refusal(None))
        refusal = sync_refusal(season.stage)
        if refusal is not None:
            return Verdict.refuse(refusal)
        name = payload["division_name"]
        division = next(
            (each for each in await seasons.get_divisions(season.id)
             if each.id == int(payload["division_id"])),
            None,
        )
        if division is None:
            return Verdict.refuse(f"❌ Division **{name}** not found in the current season.")
        if not division.calendar_channel_id:
            return Verdict.refuse(
                f"❌ **{name}** has no calendar channel configured. "
                f"Set one with `/division calendar-channel` first."
            )
        return Verdict.go()

    def view(ctx: OutcomeContext, name: str) -> StepView | None:
        return next((each for each in reversed(ctx.steps) if each.name == name), None)

    def discarded(each: StepView | None) -> bool:
        return each is not None and "discarded" in (each.result or {})

    def rejection(ctx: OutcomeContext) -> str | None:
        posted = view(ctx, POST_CALENDAR)
        result = (posted.result if posted is not None else None) or {}
        if discarded(posted) or not result.get("rejected"):
            return None
        return (
            f"❌ The calendar for **{ctx.payload['division_name']}** was not posted — "
            f"{result['problem']}\nNothing was deleted; the previous calendar still stands."
        )

    async def close(_db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        posted = view(ctx, POST_CALENDAR)
        result = (posted.result if posted is not None else None) or {}
        if discarded(posted) or not result:
            return StepResult(result={"closed": True})
        rejected = rejection(ctx)
        if rejected is not None:
            return StepResult(
                result={"closed": True},
                lines=(refusal_line(ctx.named, _COMMAND, reply_reason(rejected)),),
            )
        drawn = "image" if result.get("posted_as_image") else "text"
        return StepResult(
            result={"closed": True},
            lines=(
                f"{ctx.named} | /division calendar-sync | Success\n"
                f"  division: {ctx.payload['division_name']}\n"
                f"  posted as: {drawn}",
            ),
        )

    async def describe_close(_ctx: StepContext) -> str:
        return "recording the calendar sync"

    def not_deleted(ctx: OutcomeContext) -> str:
        lines = [standing_posts.not_deleted(each) for each in ctx.steps]
        left = [line for line in lines if line]
        return ("\n\n" + "\n".join(left)) if left else ""

    def outcome(ctx: OutcomeContext) -> str:
        name = ctx.payload["division_name"]
        posted = view(ctx, POST_CALENDAR)
        section = drawn_notices_section(drawn_notices_of(ctx.steps, POST_CALENDAR))
        if discarded(posted):
            told = (
                f"⛔ The calendar for **{name}** was not posted: a league admin discarded it. "
                f"The previous calendar still stands; run `/division calendar-sync` again."
            )
            return f"{told}\n\n{section}" if section else told
        rejected = rejection(ctx)
        if rejected is not None:
            # A refused render can still have noted things, which are in the log all the same.
            return f"{rejected}\n\n{section}" if section else rejected
        result = (posted.result if posted is not None else None) or {}
        drawn = "image" if result.get("posted_as_image") else "text"
        lines = [f"✅ Calendar for **{name}** reposted as {drawn}."]
        if section:
            lines.extend(("", section))
        return "\n".join(lines) + not_deleted(ctx)

    return ChangeType(
        kind=CALENDAR_SYNC,
        opening=(
            PlannedStep(POST_CALENDAR, {"commanded": True}),
            PlannedStep(CLOSE),
        ),
        steps={
            **calendar_steps(seasons, drawing),
            CLOSE: Step(CLOSE, StepKind.SAVE, close, describe=describe_close),
        },
        check=check,
        key=lambda payload: f"{CALENDAR_SYNC}:{payload['division_id']}",
        doing=lambda payload: f"Posting the calendar of **{payload['division_name']}** again",
        outcome=outcome,
        repeatable=True,
    )
