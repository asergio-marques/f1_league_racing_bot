"""A division's lineup, asked of the change queue.

A change made outside the queue that moves or sacks a driver (attendance's sanctions) asks the
queue, as the bot's and repeatably, to post each lineup it touched (`lineup.post`): its reply says
what it did, and the post follows. A change on the queue plans the post as a job of its own
(`lineup_step`), as `/driver move`, `release` and `sack` and the season's approval and the
mid-season confirmation of placements do; `/driver assign` and `unassign` plan none, the
placement they write or remove never being confirmed. A lineup Discord refuses stops the queue at
the `post_lineup` job, to be tried again as text [ARC-PST-013] or discarded, instead
of being lost. A division with no lineup channel set stops it too, naming the command that sets
one.

The post and the deletion of the lineup it replaces are two jobs (`standing_posts`): the post job
saves the new id and the audit with its mark, and plans the deletion after it. The same job
(`lineup_step`) posts the lineups of a season's approval; a review's `refresh_lineup` reaches the
same post through the attendance hook.

**`LineupPoster` is the posting itself** (`refresh_lineup`): the picture where the image module's
drawing, handed by the builder, draws it, else the embed. The placement service keeps the seats
and posts nothing; a change that moves a seat names the divisions whose lineup is
owed, and the post job calls the poster.

What a picture said (its notices, why it could not be drawn, what became of its text) goes with
the job's result and with every stop of it (`DrawnKept`), a dropped connection included: a
picture is drawn on the first try alone, so the try that posts hands it back.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    ChangeOrigin,
    GuildUnavailable,
    PlannedStep,
    RESULT_DRAWN,
    RESULT_NOTICES,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
    DrawnKept,
    DrawnNotices,
    PictureMissed,
    TextOutcome,
    drawn_kept,
)
from leaguebot.core.models.fault_source import FaultSource
from leaguebot.core.stores import division_store
from leaguebot.core.services.drivers.division_seating import SeatOccupant, division_seating
from leaguebot.framework.services.queue.change_queue import (
    ChangeQueue,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.audit_service import record_change_on
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.core.services.modules.image_drawing import (
    ImageDrawing, picture_remedy, why_not_drawn,
)
from leaguebot.framework.services.posting.standing_post_handler import post_standing
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS, describe_fault
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import (
    PictureLines,
    drawn_notices_line,
    unposted_picture_lines,
)

log = logging.getLogger(__name__)

POST_LINEUP = "post_lineup"

#: The attribute under which a `StepFailedOnDiscord` a lineup's send raises, the picture's or the
#: text's, holds what the picture drawn before it came back with (the division's name, its render
#: notices and the problem that put the text in place of a picture) and which send it was, for the
#: job to keep on its stop (`carry_lineup_lines`). A stop before any send carries none.
LINEUP_DRAWN_ATTRIBUTE = "lineup_drawn"
LINEUP_POST = "lineup.post"

_LIVE = ("SETUP", "ACTIVE")


@dataclass(frozen=True)
class SeatedDriver:
    """One driver of the textual lineup: the team they race for and the seat's occupant."""

    team_name: str
    is_reserve: bool
    occupant: SeatOccupant


@dataclass
class LineupPosted:
    """A lineup posted: the message sent and the one it replaces, for the jobs after the post.

    *previous* is the division's recorded lineup message as it stood when the post was made,
    *previous_channel* the channel that message was recorded as posted in (None for one posted
    before it was recorded; the division's lineup channel may have moved since), and *form* is
    "image" for a picture and "text" for the embed. *problem* is the image module's words for why
    a picture could not be drawn, carried for the job's own line where the lineup fell back to
    text, or None where nothing went wrong, and *notices* the drawing's words for what a picture
    it drew survived, for the job's own line. Nothing is saved: the post job's
    `record` saves *message_id* and *channel_id* (`lineup_posting.record_lineup_on`) and the job
    after it deletes *previous* from *previous_channel* (`standing_posts.posted_in`).
    """

    message_id: int
    channel_id: int
    previous: int | None
    division_name: str
    form: str
    previous_channel: int | None = None
    problem: str | None = None
    notices: tuple[str, ...] = ()
    #: Whether *problem* was Discord refusing the picture rather than the drawing failing: the
    #: line then says the next change to the drivers posts it again, the template being sound.
    refused: bool = False
    #: Where the fault in the picture lay, for the line to say what puts it right by it.
    fault_source: FaultSource = FaultSource.LEAGUE


class LineupPoster:
    """Posts a division's lineup: the picture where the image module draws it, else the embed.

    The seats are the placement service's. It posts through the guild it is
    given and reads the division, its channel and its committed seats from the database; it draws
    nothing itself, asking the image module's drawing the builder hands it (core's drawing
    protocol, `image_drawing.ImageDrawing`), and is handed no bot. Built by the builder over the
    bot's database and that drawing, and handed to every change that posts a lineup and to
    attendance's hook.
    """

    def __init__(self, db_path: str, *, drawing: ImageDrawing | None = None) -> None:
        self._db_path = db_path
        #: The image module's answers to core's drawing protocol, handed in by the builder. None
        #: in every unit test that posts a lineup alone: the lineup goes out as the embed.
        self._drawing = drawing

    async def refresh_lineup(
        self, guild: discord.Guild, division_id: int, *, as_text: bool = False
    ) -> LineupPosted | None:
        """Post the division's lineup afresh, **raising** where it could not be posted.

        What the post job of a change on the change queue calls: a lineup channel the division was
        given and the guild no longer holds, or a send Discord refuses, raises
        `StepFailedOnDiscord`, for the queue to stop on and try again, as does a send it does not
        answer; so does a division never
        given a lineup channel, the message naming `/division lineup-channel`. A division no longer
        there posts nothing and gives None. The post is all it does: the job's `record` saves the
        new id and a job after it deletes the message replaced.

        *as_text* skips the picture and posts the textual lineup: a job tried again goes as text
        [ARC-PST-013].
        """
        return await self._refresh_lineup_post(
            guild, division_id, as_text=as_text, require_channel=True
        )

    @posts_in_a_job
    async def _refresh_lineup_post(
        self,
        guild: discord.Guild,
        division_id: int,
        *,
        as_text: bool = False,
        require_channel: bool = False,
    ) -> LineupPosted | None:
        """Post the division's lineup: as a graphic where the drawing draws it, else as the
        embed.

        *as_text* skips asking the drawing altogether, whatever it would answer
        ([ARC-PST-013]: a job tried again goes as text). *require_channel* raises for a division
        never given a lineup channel, as the post job of a change must; without it such a
        division posts nothing, since configuring one is optional.

        **The picture is asked of the drawing in front of an untouched body.** Where the drawing
        the builder hands this service (core's drawing protocol) answers that the league
        draws its lineup, it draws the division's picture and this method posts it through the
        standing-post handler with no mentions, then releases the file. A picture that cannot be
        drawn — the drawing raises, or hands back a problem — falls through to the text embed
        below, carrying what went wrong for the job's own line. Where the league does not draw
        its lineup at all, the text embed is the lineup.

        Either way the lineup is posted before the message it replaces is deleted, by a job after
        it [COR-QUE-079, ARC-CHG-020]:
        this method deletes nothing and saves nothing, and a refusal raises
        `StepFailedOnDiscord` for the queue to stop on. A picture Discord refuses stands aside, so
        the text is posted in the same try, carrying Discord's reason as its problem for the job's
        line [COR-LIN-016]; a refused text post stops the lane, and so does a connection that
        drops on either send (`UPLOAD_FAULTS`), no text being tried after one on the picture. A
        stop from a send carries what the try drew and which send it was
        (`LINEUP_DRAWN_ATTRIBUTE`).
        """
        async with get_connection(self._db_path) as db:
            cur = await db.execute(
                "SELECT d.name AS div_name, d.lineup_channel_id, d.lineup_message_id, "
                "d.lineup_message_channel_id "
                "FROM divisions d JOIN seasons s ON s.id = d.season_id WHERE d.id = ?",
                (division_id,),
            )
            div_row = await cur.fetchone()

        if div_row is None:
            return None
        if div_row["lineup_channel_id"] is None:
            if not require_channel:
                return None
            raise StepFailedOnDiscord(
                f"{div_row['div_name'] or division_id} has no lineup channel set: set one with "
                "/division lineup-channel, then press Retry"
            )

        lineup_channel_id: int = div_row["lineup_channel_id"]
        lineup_message_id: int | None = div_row["lineup_message_id"]
        lineup_message_channel_id: int | None = div_row["lineup_message_channel_id"]
        div_name: str = div_row["div_name"] or str(division_id)

        # Resolve the channel. Needed for both forms, read once.
        channel = as_text_channel(guild.get_channel(lineup_channel_id))
        if channel is None:
            try:
                channel = as_text_channel(await guild.fetch_channel(lineup_channel_id))
            except (discord.NotFound, discord.HTTPException) as exc:
                log.error(
                    "_refresh_lineup_post: lineup channel %s not found for division %s",
                    lineup_channel_id, division_id,
                )
                raise StepFailedOnDiscord(
                    f"the lineup channel (id {lineup_channel_id}) is not in the server"
                ) from exc
        if not isinstance(channel, discord.TextChannel):
            raise StepFailedOnDiscord(
                f"the lineup channel (id {lineup_channel_id}) is not a text channel"
            )

        image_path: Path | None = None
        problem: str | None = None
        fault_source = FaultSource.LEAGUE
        refused = False
        notices: tuple[str, ...] = ()
        drawing = self._drawing
        # Asked before the drawing's catch-all: the gate stands aside from its own faults, and a
        # switch nobody signed up for is a fault in the bot's assembly, not a picture not drawn.
        if not as_text and drawing is not None and await drawing.lineup_wanted():
            try:
                picture = await drawing.draw_lineup(guild, division_id)
                notices = tuple(picture.notices)
                if picture.problem is not None:
                    problem = picture.problem
                    fault_source = picture.fault_source
                elif picture.path is not None:
                    image_path = picture.path
            except Exception as exc:  # noqa: BLE001 — never block a placement on this
                log.error("_refresh_lineup_post: image path failed: %s", exc, exc_info=True)
                problem = describe_fault(exc)
                fault_source = FaultSource.BOT

        # The drawn path is released whichever way this ends — posted, refused and fallen
        # back to text, or lost to a Discord fault that stops the queue at the posting — so it
        # is kept apart from *send_as_image*, which only says whether the picture is still the
        # one to try sending.
        drawn_path = image_path
        send_as_image = image_path is not None

        def stopped(exc: BaseException, *, sent_picture: bool) -> StepFailedOnDiscord:
            """The stop for the send that failed with *exc*, carrying what this try drew."""
            failure = StepFailedOnDiscord(
                f"the lineup could not be posted: {str(exc) or type(exc).__name__}"
            )
            setattr(failure, LINEUP_DRAWN_ATTRIBUTE, {
                "division_name": div_name, "notices": list(notices), "problem": problem,
                "refused": refused, "fault_source": fault_source.value,
                "sent_picture": sent_picture,
            })
            return failure

        try:
            if send_as_image:
                assert image_path is not None  # true by construction: send_as_image says so
                attachment = discord.File(str(image_path), filename=image_path.name)
                try:
                    [new_msg_id] = await post_standing(
                        channel, mentions=discord.AllowedMentions.none(), file=attachment
                    )
                except discord.HTTPException as exc:
                    # Discord refused the picture: fall to the text in the same try, its reason
                    # the problem the job's line names.
                    send_as_image = False
                    problem = f"Discord refused the picture ({str(exc) or type(exc).__name__})"
                    refused = True
                except UPLOAD_FAULTS as exc:
                    log.error("_refresh_lineup_post: failed to post the picture: %s", exc)
                    raise stopped(exc, sent_picture=True) from exc
                else:
                    return LineupPosted(
                        new_msg_id, lineup_channel_id, lineup_message_id, div_name, "image",
                        previous_channel=lineup_message_channel_id, notices=notices,
                    )
                finally:
                    attachment.close()

            embed = self._lineup_embed(div_name, await self._lineup_rows(division_id))
            try:
                [new_msg_id] = await post_standing(
                    channel, mentions=discord.AllowedMentions.none(), embed=embed
                )
            except UPLOAD_FAULTS as exc:
                log.error("_refresh_lineup_post: failed to post embed: %s", exc)
                raise stopped(exc, sent_picture=False) from exc

            return LineupPosted(
                new_msg_id, lineup_channel_id, lineup_message_id, div_name, "text",
                previous_channel=lineup_message_channel_id, problem=problem, notices=notices,
                refused=refused, fault_source=fault_source,
            )
        finally:
            if drawing is not None:
                drawing.discard_picture(drawn_path)

    async def _lineup_rows(self, division_id: int) -> list[SeatedDriver]:
        """The division's committed, assigned drivers, for the textual lineup, their teams in the
        order `division_seating` gives them."""
        teams = await division_seating(
            self._db_path, division_id, states=frozenset({"ASSIGNED"})
        )
        return [
            SeatedDriver(team.full_name, team.is_reserve, seat.occupant)
            for team in teams
            for seat in team.seats
            if seat.occupant is not None
        ]

    @staticmethod
    def _lineup_embed(div_name: str, assign_rows: Sequence[SeatedDriver]) -> discord.Embed:
        """The textual lineup embed: regular teams, then reserves after a separator."""
        regular: dict[str, list[str]] = {}
        reserve: dict[str, list[str]] = {}
        for row in assign_rows:
            uid = int(row.occupant.discord_user_id)
            mention = f"<@{uid}>"
            if row.occupant.is_test_driver and row.occupant.test_display_name:
                mention = f"<@{uid}> ({row.occupant.test_display_name})"
            target = reserve if row.is_reserve else regular
            target.setdefault(row.team_name, []).append(mention)

        parts: list[str] = [
            f"**{t}**: {', '.join(labels)}" for t, labels in regular.items()
        ]
        if reserve:
            if parts:
                parts.append("---")
            parts.extend(
                f"**{t}**: {', '.join(labels)}" for t, labels in reserve.items()
            )

        description = "\n".join(parts) if parts else "*(no drivers assigned)*"
        return discord.Embed(
            title=f"\U0001f4cb {div_name} Lineup",
            description=description,
            color=discord.Color.blurple(),
        )


def _drawn_as(division_name: Any) -> str:
    """What the lineup's log line, and the reply listing its notices, call the picture."""
    return f"lineup — {division_name}"


def posted_result(posted: LineupPosted | None) -> dict[str, Any]:
    """What a lineup post job returns: the new message and the one it replaces, or an empty
    result where nothing was posted (the division is gone, or its picture is not posted by this
    job)."""
    if posted is None:
        return {}
    return {
        "new": posted.message_id, "old": posted.previous, "old_channel_id": posted.previous_channel,
        "channel_id": posted.channel_id, "division_name": posted.division_name,
        "form": posted.form, "problem": posted.problem,
        RESULT_NOTICES: list(posted.notices), RESULT_DRAWN: _drawn_as(posted.division_name),
        "refused": posted.refused, "fault_source": posted.fault_source.value,
    }


#: What posts a lineup's picture again, there being no command that posts a lineup on its own:
#: the next change to the division's drivers. It is what puts right a lineup posted as text
#: because Discord refused its picture, the template not being at fault, and what follows once a
#: fault in the bot is cleared or the converter installed (`picture_remedy`).
_POST_AGAIN = "the picture is posted with the next change to the division's drivers"

#: What puts a lineup fallen back to text right where its template is at fault: correct it, and
#: the picture is posted with the next change to the division's drivers.
_FIX_IT = f"fix the lineup template; {_POST_AGAIN}"


def fallen_back_to_text_line(ctx: StepContext, result: Mapping[str, Any]) -> tuple[str, ...]:
    """The lineup posting job's own lines, as the calendar's are: where the picture drawn came
    back with render notices, one line naming the lineup and the division, which is where they
    reach the log channel (the drawing writes none itself); and where it fell back to text, the
    member and the change it ran for, the division, the problem, and what puts it right: the
    template where that is at fault, that the fault is the bot's or the converter absent where it
    is, or, where Discord refused the picture, nothing but the next change to the drivers. Empty
    where nothing went wrong."""
    lines: tuple[str, ...] = ()
    if result.get("notices"):
        lines += (drawn_notices_line(
            ctx.named, ctx.what, _drawn_as(result.get("division_name")), result["notices"]
        ),)
    problem = result.get("problem")
    if problem is None:
        return lines
    put_right = _POST_AGAIN if result.get("refused") else picture_remedy(
        FaultSource(result.get("fault_source", FaultSource.LEAGUE)),
        template=_FIX_IT, then=_POST_AGAIN,
    )
    return lines + (
        f"{ctx.named} | {ctx.what} | Lineup posted as text\n"
        f"  division: {result.get('division_name')}\n"
        f"  problem: {problem}\n"
        f"  to put it right: {put_right}",
    )


def carry_lineup_lines(
    ctx: StepContext, stop: StepFailedOnDiscord, kept: DrawnKept
) -> StepFailedOnDiscord:
    """*stop*, a lineup job's failure, keeping what its picture said beside *kept*, what the tries
    before kept (`drawn_kept`): a picture is drawn on the first try alone, so its lines, its
    notices and what became of it must go with the stop for the try that posts to hand back.

    A stop from a send (`LINEUP_DRAWN_ATTRIBUTE`) says what became of the picture: not taken,
    with its text still to come, where the send was the picture's, else what became of the text.
    A try that stopped before any send keeps *kept* as it was."""
    drawn: Mapping[str, Any] | None = getattr(stop, LINEUP_DRAWN_ATTRIBUTE, None)
    if drawn is None:
        return kept.carried_by(stop)
    pictured = _lineup_pictures(ctx, kept, drawn)
    if drawn["sent_picture"]:
        pictured = pictured.missing(PictureMissed(
            label=_drawn_as(drawn["division_name"]), why=None, text=TextOutcome.NEXT,
        ))
    else:
        cause = stop.__cause__
        assert cause is not None, "a refused send is raised from its fault"
        if drawn["problem"] is not None:
            pictured = pictured.missing(_missed(drawn, line=len(pictured.lines) - 1))
        pictured = pictured.text_failed(cause)
    return pictured.carried_by(stop)


def _lineup_pictures(
    ctx: StepContext, kept: DrawnKept, drawn: Mapping[str, Any]
) -> PictureLines:
    """The lines and pictures *kept* from the tries before with those of this try, *drawn* being
    what it drew (`posted_result`, or what a failed send carries)."""
    notices = tuple(drawn.get(RESULT_NOTICES) or ())
    own = (
        (DrawnNotices(_drawn_as(drawn["division_name"]), notices),) if notices else ()
    )
    return PictureLines(
        kept.lines + fallen_back_to_text_line(ctx, drawn),
        kept.pictures + own,
        _notices_index(kept, notices),
        kept.missed,
    )


def _missed(drawn: Mapping[str, Any], *, line: int) -> PictureMissed:
    """The lineup as a picture never posted whose text was tried in the same try, *line* being the
    index of the line saying it was posted as text. Why it could not be drawn is worded only where
    it could not: a picture Discord refused was drawn."""
    why = None if drawn["refused"] else why_not_drawn(
        str(drawn["problem"]), FaultSource(drawn["fault_source"]), template="lineup"
    )
    return PictureMissed(
        label=_drawn_as(drawn["division_name"]), why=why, text=TextOutcome.SENT, line=line,
    )


def _notices_index(kept: DrawnKept, notices: tuple[str, ...]) -> int | None:
    """The index, among a lineup job's lines, of the one holding the picture's notices: the one an
    earlier try kept where it kept notices (a picture is drawn on the first try alone), else this
    try's own, which comes first of its lines after those kept from before, and None where the
    picture had no notices."""
    if kept.pictures:
        return kept.linked
    return len(kept.lines) if notices else None


def lineup_step_result(
    ctx: StepContext, kept: DrawnKept, result: dict[str, Any], *, then: tuple[PlannedStep, ...],
) -> StepResult:
    """What a job that posted a lineup hands back for *result*, its post (`posted_result`, empty
    where nothing was posted): the lines the tries before kept (*kept*, `drawn_kept`) and this
    one's (`fallen_back_to_text_line`), the index of the one holding the picture's notices, what
    the picture said for a save that fails (`StepResult.drawn`), and *then*, the jobs planned
    after the post. The reply lists the notices of every try, while the log line holds this try's
    alone. Where nothing was posted, the log is handed only what it is still owed of an earlier
    try's picture (`unposted_picture_lines`)."""
    if result.get("new") is None:
        pictured = unposted_picture_lines(ctx.named, ctx.what, ctx.kept)
    else:
        pictured = _lineup_pictures(ctx, kept, result)
        if result.get("problem") is not None:
            pictured = pictured.missing(_missed(result, line=len(pictured.lines) - 1))
        if result.get("form") == "text":
            pictured = pictured.text_now(TextOutcome.SENT)
    drawn = tuple(result.get(RESULT_NOTICES) or ())
    earlier = [text for picture in kept.pictures for text in picture.notices]
    if result or earlier:
        if earlier:
            result = {RESULT_DRAWN: kept.pictures[0].label, **result}
        result = {**result, RESULT_NOTICES: [*earlier, *drawn]}
    return StepResult(
        result=result, lines=pictured.lines, linked=pictured.linked, drawn=pictured.drawn(),
        then=then,
    )


def _then(result: Mapping[str, Any] | None) -> tuple[PlannedStep, ...]:
    """The `delete_replaced` job for the lineup a post replaced, in `result`'s own words."""
    if not result or result.get("new") is None:
        return ()
    return standing_posts.replaced(
        result.get("channel_id"), result.get("old"), result.get("new"),
        what="lineup", division_name=str(result.get("division_name") or "the division"),
        old_channel_id=result.get("old_channel_id"),
    )


async def record_lineup_on(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult, *, now: datetime
) -> None:
    """Save the new lineup message and the channel it was posted in on the division, and the audit
    of the posting, in the save that marks the post job done. Nothing is committed here.

    The audit is the system's (actor 0); a picture says so. It is
    stamped *now*.
    """
    new = result.result.get("new")
    if new is None:
        return
    division_id = int(ctx.step_payload.get("division_id") or ctx.payload["division_id"])
    await division_store.record_lineup(
        db, division_id, int(new), result.result.get("channel_id")
    )
    value: dict[str, Any] = {
        "channel_id": result.result.get("channel_id"),
        "division": result.result.get("division_name"),
    }
    if result.result.get("form") == "image":
        value["form"] = "image"
    await record_change_on(
        db, actor_id=0, actor_name="system", change_type="SIGNUP_LINEUP_POSTED",
        old_value={}, new_value=value, now=now, division_id=division_id,
    )


def lineup_step(
    lineups: LineupPoster, *, now: Callable[[], datetime], name: str = POST_LINEUP
) -> Step:
    """The job that posts a division's lineup, the job's own `division_id` or else the change's.

    The first try posts as configured (the picture where the image module has one); a try
    again posts the text. A division with no lineup channel raises, naming the command that sets it. A try after a save
    that failed removes the copy it sent first. The job returns the message posted and the one it
    replaces, saves the new one with its mark (`record_lineup_on`) and plans the deletion of the
    old one (`standing_posts`).
    """

    def value_of(ctx: StepContext, key: str, default: Any = None) -> Any:
        """The job's own value, else the change's."""
        return ctx.step_payload.get(key, ctx.payload.get(key, default))

    async def run(ctx: StepContext) -> StepResult:
        kept = drawn_kept(ctx.kept)
        try:
            await standing_posts.remove_kept(ctx.bot, ctx.kept)
        except StepFailedOnDiscord as stop:
            raise kept.carried_by(stop) from stop.__cause__
        guild = await league_guild(ctx.bot)
        if guild is None:
            raise GuildUnavailable("the league's server is not in the cache")
        try:
            posted = await lineups.refresh_lineup(
                guild, int(value_of(ctx, "division_id")), as_text=ctx.tries > 0
            )
        except StepFailedOnDiscord as stop:
            raise carry_lineup_lines(ctx, stop, kept) from stop.__cause__
        result = posted_result(posted)
        return lineup_step_result(ctx, kept, result, then=_then(result))

    async def describe(ctx: StepContext) -> str:
        return f"posting the lineup of **{value_of(ctx, 'division_name', 'the division')}**"

    async def record(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        await record_lineup_on(db, ctx, result, now=now())

    return Step(name, StepKind.ACT, run, describe=describe, record=record)


def lineup_post_change(lineups: LineupPoster, *, now: Callable[[], datetime]) -> ChangeType:
    """`lineup.post`: the bot's change, repeatable, that posts one division's lineup, its audit
    stamped by *now*, the queue's clock.

    The check drops the request where the division is gone or its season is no longer live, and
    refuses where it has no lineup channel set: the bot's change so refused stops the queue with
    the reason, to be put right and retried.
    """

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            cursor = await db.execute(
                "SELECT d.name, d.lineup_channel_id, s.status FROM divisions d "
                "JOIN seasons s ON s.id = d.season_id WHERE d.id = ?",
                (int(ctx.payload["division_id"]),),
            )
            row = await cursor.fetchone()
        if row is None or row["status"] not in _LIVE:
            return Verdict.not_due("the division is no longer in a live season")
        if row["lineup_channel_id"] is None:
            return Verdict.refuse(
                f"**{row['name']}** has no lineup channel set: set one with "
                f"`/division lineup-channel`, then press Retry."
            )
        return Verdict.go()

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    return ChangeType(
        kind=LINEUP_POST,
        opening=(PlannedStep(POST_LINEUP),),
        steps={
            POST_LINEUP: lineup_step(lineups, now=now),
            standing_posts.DELETE_REPLACED: standing_posts.delete_replaced_step(),
        },
        check=check,
        key=lambda payload: f"{LINEUP_POST}:{payload['division_id']}",
        doing=lambda payload: f"posting the lineup of **{payload.get('division_name', 'the division')}**",
        outcome=outcome,
        repeatable=True,
    )


async def ask_lineup_posts(
    queue: ChangeQueue, db_path: str, division_ids: Sequence[int]
) -> None:
    """Ask the queue to post the lineup of each division in *division_ids*, in the order given and
    each once.

    A change made outside the queue that wants a standing post after it asks the queue for that
    post as a change of the bot's, of a kind that may be repeated; its reply is unchanged and the
    post follows. The names are read here, on a connection of its own.
    """
    wanted = list(dict.fromkeys(int(each) for each in division_ids))
    if not wanted:
        return
    async with get_connection(db_path) as db:
        names: dict[int, str] = {}
        for division_id in wanted:
            cursor = await db.execute("SELECT name FROM divisions WHERE id = ?", (division_id,))
            row = await cursor.fetchone()
            names[division_id] = row["name"] if row is not None else str(division_id)
    for division_id in wanted:
        payload: dict[str, Any] = {"division_id": division_id, "division_name": names[division_id]}
        await queue.ask(
            LINEUP_POST,
            payload,
            what=f"posting the lineup of **{names[division_id]}**",
            origin=ChangeOrigin.BOT,
        )
