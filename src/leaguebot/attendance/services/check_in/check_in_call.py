"""A round's check-in call on the change queue: the change `attendance.check_in.call`.

The call is asked by its timer, a restart or `/attendance post-check-in`, and posted and recorded
by its own jobs:

- `give_up` (a save), the change's opening job: the moment is judged here, when the change runs
  and not when it was asked, since a queue stopped for hours can bring a call up to run after its
  deadline. Before the round's check-in deadline it plans the call; at or past it, no call is
  posted (a call nobody could answer would record every driver as not having answered): the
  round's check-in is closed (``checkin_cleared``), any answers left for it and the reserve
  placements made on them are cleared, and the log channel is told, all in the one save
  [ATT-RST-003].
- `post_call`: the call is posted (the graphic on the first try alone, text on every later one
  [ATT-CAL-025, ARC-PST-013]) and recorded with the job's mark: its message and channel, and a
  NO_RSVP row for each of the division's seated drivers. A call refused, a check-in channel unset or
  gone, stops the queue, the notice saying what is left for the round (`left_for_the_queue`). The
  deadline is judged again on every try, since a stop can outlast it: past it the call is given up
  here as `give_up` does, the check-in closed in the save that marks the job done [ATT-CAL-042,
  ATT-CAL-044]. A call that replaces one standing plans a `delete_earlier` job for each of the
  earlier call's messages, after it, so the earlier call comes down only once the new one has
  landed and is recorded.

A round is owed one call: a call asked of a round that has one standing, a cancelled round, a round
whose results are in or whose check-in is over, or with attendance off is dropped, judged when it
is asked and again when it runs. A call is not repeatable.

**A round called off is owed the notice of its cancellation instead** (#757): its kept call timer
fires at the moment the call would have posted, and `give_up` plans the check-in notice
(`NOTIFY_CHECKIN`, mentioning nobody) in place of the call while the check-in deadline is ahead,
or the ask is advance's. Past the deadline nothing is posted and the round's check-in is closed
without a word, the notice being owed to drivers who could still have answered. A notice Discord
refuses can outlast the deadline as a call can, so the notice's own job judges it again on every
try (`until_deadline`) [ATT-CAN-012]. The notice's record closes the check-in, which is what drops
a second ask. A hand post of a call is refused as for any cancelled round. Where the notice found no
channel set, or a league admin discarded it, the change's closing line names it in the log channel,
there being no command to reply to.

A step that `/test-mode advance` asks carries `advanced` in its payload and is judged by no clock:
a past-dated round's call is posted rather than given up. Under test mode a restart posts no call
that fell due while the bot was down (`left_to_advance`).

The call's posts go through core's notice handler (`send_notice`), stating the mentions the post may
notify where it is sent [ARC-PST-001, ARC-PST-009]; the message ids a post returns are saved by the
job's record. What the call, the last notice, the deadline and the clean-up share, the round's row
among it, is in `check_in_changes`; the take-down of a call, which the call's failures and its
replacement use, is in `check_in_clean_up`.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.attendance.models.attendance import CHECK_IN_CALL, AttendanceConfig, SeatKind
from leaguebot.attendance.stores import attendance_record_store, check_in_call_store
from leaguebot.attendance.services.check_in import rsvp_service
from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService
from leaguebot.attendance.services.check_in.check_in_changes import (
    DELETE_EARLIER,
    GIVE_UP,
    POST_CALL,
    CallRow,
    CheckInViewFactory,
    call_row,
    called_off_notice_owed,
    deadline_of,
    left_to_advance,
    round_not_owed,
    scheduled_at_of,
    standing_call_row,
)
from leaguebot.attendance.services.check_in.check_in_clean_up import earlier_posts, forget_vanished_call
from leaguebot.attendance.services.hooks.cancellation_notice import NOTIFY_CHECKIN, notify_checkin_steps
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS
from leaguebot.framework.utils.log_lines import (
    framed_picture_lines,
    unposted_picture_lines,
)
from leaguebot.framework.models.change import (
    ChangeOrigin,
    PictureMissed,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    TextOutcome,
    Verdict,
)
from leaguebot.core.models.cancellation import SCOPE_ROUND
from leaguebot.core.models.fault_source import FaultWords, source_of
from leaguebot.core.models.round import ROUND_CANCELLABLE, RoundFormat
from leaguebot.core.services.cancellations.cancellation_changes import not_notified
from leaguebot.core.services.cancellations.cancellation_notice_service import failure_log_lines
from leaguebot.core.services.modules.image_drawing import why_not_drawn
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.posting.notice_handler import send_notice
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    tell_image_notices,
    with_image_notices,
)
from leaguebot.core.services.seasons import season_service
from leaguebot.framework.utils.channels import as_text_channel

if TYPE_CHECKING:
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.image.services.render.image_drawing import ImageDrawing

log = logging.getLogger(__name__)


def call_what(payload: dict[str, Any]) -> str:
    """The call, as a line names it mid-sentence."""
    return (
        f"posting the check-in call of round {payload.get('round_number', '?')} in "
        f"**{payload.get('division_name', '?')}**"
    )


def _doing(payload: dict[str, Any]) -> str:
    """The call, as the acknowledgement and the repeat refusal open with it: capitalised, as
    every member-facing *doing* is."""
    what = call_what(payload)
    return what[:1].upper() + what[1:]


def _not_due(
    row: CallRow | None, standing: aiosqlite.Row | None, replaces: str | None,
    *, notice_owed: bool = False,
) -> str | None:
    """Why the round is owed no call (or no call more), else None.

    A call standing is left alone, unless it is the very one this call was asked to replace. With
    *notice_owed*, the judgement of a job that may tell a round called off its cancellation instead
    of posting the call (`give_up`, and the change's check): such a round is owed that notice while
    no call stands and its check-in is open. A job that posts the call never asks it."""
    if notice_owed and called_off_notice_owed(row):
        return "a check-in call already stands for the round" if standing is not None else None
    reason = round_not_owed(row)
    if reason is not None:
        return reason
    if standing is not None and (replaces is None or str(standing["message_id"]) != str(replaces)):
        return "a check-in call already stands for the round"
    return None


def _closed_text(row: CallRow, deadline_hours: int) -> str:
    """How the moment a call can no longer be answered is told: the deadline, or with none set
    (zero disables the closing of a check-in, not the race) the round's own start."""
    at = int((scheduled_at_of(row) - timedelta(hours=deadline_hours)).timestamp())
    return f"closed at <t:{at}:F>" if deadline_hours > 0 else f"started at <t:{at}:F>"


def hand_post_refusal(
    row: CallRow,
    standing: aiosqlite.Row | None,
    cfg: AttendanceConfig | None,
    *,
    now: datetime,
) -> str | None:
    """Why `/attendance post-check-in` may not post *row*'s round a call now, in the command's
    words, else None.

    A last resort confined to the window in which a call should stand and does not: not before it
    is due (the scheduled one is still coming), not once its deadline has passed (the buttons
    would lock on arrival), and never over a call standing, which an amendment replaces with the
    answers carried across. *cfg* is attendance's configuration, None where there is none. The
    command asks this before it asks the queue, and the change's check asks it again when the
    change runs.
    """
    name, number = row["division_name"], row["round_number"]
    if row["round_status"] == "CANCELLED":
        return f"⛔ Round {number} of **{name}** is cancelled, so it has no check-in to answer."
    if row["checkin_cleared"]:
        return (
            f"⛔ Round {number} of **{name}** has no check-in left to answer: the round's "
            f"check-in is over. Nothing was posted."
        )
    if standing is not None:
        return (
            f"⛔ A check-in call is already standing for round {number} of **{name}**, so "
            f"nothing was posted. Amend the round if it needs to go out again — that carries "
            f"every answer already given across."
        )
    if cfg is None:
        return "\u274c No attendance configuration found. Enable the module first."
    notice_days, deadline_hours = cfg.rsvp_notice_days, cfg.rsvp_deadline_hours
    due_at = scheduled_at_of(row) - timedelta(days=notice_days)
    if now < due_at:
        return (
            f"⛔ The check-in call for round {number} of **{name}** is not due until "
            f"<t:{int(due_at.timestamp())}:F>, and is still scheduled to post then. Nothing "
            f"was posted."
        )
    if now >= scheduled_at_of(row) - timedelta(hours=deadline_hours):
        return (
            f"⛔ Round {number} of **{name}** {_closed_text(row, deadline_hours)}, so a call "
            f"posted now could not be answered. Nothing was posted."
        )
    return None


async def judge_hand_post(
    db_path: str,
    cfg: AttendanceConfig | None,
    division_id: int,
    division_name: str,
    round_number: int,
    *,
    now: datetime,
) -> tuple[int | None, str | None]:
    """The round *round_number* of a division, and the refusal `/attendance post-check-in`
    answers with if it may not post it a call: (round id, None) to go ahead, (None, the refusal)
    otherwise. *cfg* is attendance's configuration, None where there is none."""
    found = await season_service.round_by_number(db_path, division_id, round_number)
    if found is None:
        return None, f"❌ **{division_name}** has no round {round_number}."
    async with get_connection(db_path) as db:
        row = await call_row(db, found.id)
        standing = await standing_call_row(db, found.id)
    if row is None:
        return None, f"❌ **{division_name}** has no round {round_number}."
    refusal = hand_post_refusal(row, standing, cfg, now=now)
    return (None, refusal) if refusal is not None else (found.id, None)


def given_up_text(row: CallRow) -> str:
    """The log channel's line for a round whose call is given up, as the start-up has always
    worded it."""
    return rsvp_service.call_failure_text(
        division_id=row["division_id"],
        division_name=row["division_name"],
        season_number=row["season_number"],
        round_number=row["round_number"],
        reason="the round's check-in deadline passed before its call could be posted",
        note=(
            "a call posted now could not be answered, so none was posted. No attendance "
            "rows were opened, and this round will count nothing against anyone."
        ),
    ) + "\n  result: the round's check-in is closed and its answers cleared; the round " \
        "counts nothing against anyone."


async def close_check_in_on(db: aiosqlite.Connection, round_id: int) -> bool:
    """Close *round_id*'s check-in as a call given up closes it, on *db* and committing nothing:
    the round marked ``checkin_cleared``, and any answers left for it and the placements made on
    them cleared in the same save, so that the line saying so is true.

    Only a round whose results are not in (its status in `ROUND_CANCELLABLE`) and whose check-in
    is not over is closed: a round further on has had its attendance charged, and a check-in over
    is settled, and clearing either would erase a record a league has acted on. Says whether it
    closed the round; nothing is written for one it left as it stood."""
    if not await check_in_call_store.give_up_check_in(db, round_id, sorted(ROUND_CANCELLABLE)):
        log.info("check-in call give-up: round %d's results are in or its check-in is over — "
                 "nothing given up", round_id)
        return False
    await attendance_record_store.clear_round(db, round_id)
    return True


def check_in_steps(
    service: AttendanceService,
    router: OutputRouter,
    *,
    now: Callable[[], datetime],
    view_of: CheckInViewFactory,
    drawing: ImageDrawing,
    seasons: SeasonService,
    modules: ModuleService,
) -> dict[str, Step]:
    """The jobs of a check-in call, *service* being attendance's, *router* the log channel's
    writer, *now* the queue's clock, *view_of* the way to build the buttons the call carries,
    *drawing* the image module's, which the post job asks for the call's picture, and *seasons*
    and *modules* what the cancellation notice a round called off is told in the call's place
    reads its division and its switch by (`notify_checkin_steps`)."""

    async def still_due(ctx: StepContext, *, notice_owed: bool) -> bool:
        async with get_connection(ctx.db_path) as db:
            row = await call_row(db, int(ctx.payload["round_id"]))
            standing = await standing_call_row(db, int(ctx.payload["round_id"]))
        reason = _not_due(row, standing, ctx.payload.get("replaces"), notice_owed=notice_owed)
        if reason is not None:
            log.info("The check-in call of round %s is no longer owed: %s.",
                     ctx.payload["round_id"], reason)
        return reason is None

    async def call_still_due(ctx: StepContext) -> bool:
        return await still_due(ctx, notice_owed=False)

    async def give_up_still_due(ctx: StepContext) -> bool:
        return await still_due(ctx, notice_owed=True)

    async def tell_called_off(db: aiosqlite.Connection, row: CallRow, *, advanced: bool) -> StepResult:
        """The call of a round called off, falling due: its cancellation notice is planned in the
        call's place while the check-in deadline is ahead (or the ask is advance's); past it the
        round's check-in is closed and nothing is posted, said nowhere. The notice carries
        `until_deadline`, unless the ask is advance's, so that its job judges the deadline again
        on every try."""
        if not advanced and now() >= deadline_of(row):
            await check_in_call_store.close_check_in(db, row["id"])
            log.info("round %d's deadline has passed — its cancellation notice is not posted",
                     row["id"])
            return StepResult(result={"too_late": True})
        notice = {
            "division_id": row["division_id"], "division_name": row["division_name"],
            "season_id": row["season_id"], "round_id": row["id"],
            "round_number": row["round_number"], "track_name": row["track_name"],
            "scope": SCOPE_ROUND, "notice_target": "check-in channel",
            "notice_command": "/attendance channel rsvp", "called_off": True,
            "until_deadline": not advanced,
        }
        return StepResult(result={"notice": True}, then=(PlannedStep(NOTIFY_CHECKIN, notice),))

    async def give_up(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        round_id = int(ctx.payload["round_id"])
        row = await call_row(db, round_id)
        if row is None:
            return StepResult(result={"dropped": True})
        if called_off_notice_owed(row):
            return await tell_called_off(db, row, advanced=bool(ctx.payload.get("advanced")))
        if ctx.payload.get("advanced") or now() < deadline_of(row):
            return StepResult(result={"in_time": True}, then=(PlannedStep(POST_CALL),))
        if not await close_check_in_on(db, round_id):
            return StepResult(result={"dropped": True})
        log.info("round %d's deadline has passed — its check-in call is given up", round_id)
        return StepResult(result={"given_up": True}, lines=(given_up_text(row),))

    async def describe_give_up(ctx: StepContext) -> str:
        return (
            f"judging whether the check-in call of round {ctx.payload.get('round_number', '?')} "
            f"in **{ctx.payload.get('division_name', '?')}** is still in time"
        )

    async def post(ctx: StepContext) -> StepResult:
        """Post the call, or give it up where the round's deadline has passed by this try.

        The deadline is judged here and never in `call_still_due`, which the queue asks again
        before the record is saved: a deadline passing while the call was being sent would drop
        the record and leave a call on Discord that the bot does not know of. It is judged after
        the copy an earlier try left is deleted, so that a call given up leaves none standing. A
        call standing by then, or a round owed nothing any more, is left as it is."""
        # What the call's picture said when it was drawn, on the first try, is kept with every
        # stop that follows, so that the try which posts hands it back, never lost with a refused
        # post.
        picture_lines = framed_picture_lines(
            ctx.named, ctx.what, (), kept=ctx.kept, label="check-in call"
        )
        try:
            await standing_posts.remove_kept(ctx.bot, ctx.kept)
        except StepFailedOnDiscord as stop:
            raise picture_lines.carried_by(stop) from stop.__cause__
        round_id = int(ctx.payload["round_id"])
        async with get_connection(ctx.db_path) as db:
            row = await call_row(db, round_id)
            # The answers already held are drawn on the call, as a press redraws them. No answer can
            # be saved between this read and the new call's record: a press only asks for an answer
            # change, whose save is a job on the league lane, and this post is a job of the change
            # running on that same lane, which nothing overtakes.
            answers = (
                {} if row is None
                else await rsvp_service.recorded_answers_on(db, round_id, row["division_id"])
            )
        if row is None:
            raise LookupError(f"round {round_id} is no longer there")
        division_id: int = row["division_id"]
        division = row["division_name"]
        standing = await service.get_embed_message(round_id, division_id)
        if not ctx.payload.get("advanced") and now() >= deadline_of(row):
            # What the picture said on the first try is handed back all the same, as the try that
            # drew it was refused and no other will [IMG-PST-028], save that nothing was posted
            # and that a reason a stop has given is not given again (`unposted_picture_lines`).
            unposted = unposted_picture_lines(ctx.named, ctx.what, ctx.kept)
            kept = unposted.result()
            drawn = unposted.drawn()
            reason = (
                "a check-in call already stands for the round" if standing is not None
                else round_not_owed(row)
            )
            if reason is not None:
                log.info("check-in call give-up: round %d: %s — nothing given up", round_id, reason)
                return StepResult(result={"left": True, **kept}, lines=unposted.lines,
                                  linked=unposted.linked, drawn=drawn)
            log.info("round %d's deadline has passed — its check-in call is given up", round_id)
            return StepResult(result={"given_up": True, **kept},
                              lines=unposted.plus(given_up_text(row)).lines,
                              linked=unposted.linked, drawn=drawn)
        # An amendment's repost says in its job's payload whether the call it replaces still
        # stands (``replacing``: a discarded take-down left it), and a call it posts again carries
        # the answers given to the one it took down (``repost``).
        replaces = ctx.payload.get("replaces") is not None or bool(ctx.step_payload.get("replacing"))
        earlier = standing if replaces else None
        amending = bool(ctx.step_payload.get("repost"))
        answers_kept = earlier is None and await rsvp_service._answers_kept(ctx.db_path, round_id)

        async def stops(
            reason: str, *, timed_out: bool = False, said: str | None = None
        ) -> StepFailedOnDiscord:
            """The stop this failure makes, saying what it leaves for the round. Where the earlier
            call cannot be seen either, what is left of it is deleted and its record dropped in the
            stop's own save (`StepFailedOnDiscord.record`), a message that cannot be deleted named
            in the log channel for deletion by hand, its answers kept.

            An amendment's call names no command in its job's name, as the call's own change does
            (`describe_post`), so the stop gives it here [ATT-CAL-041, ATT-CHG-024], save where the
            earlier call still stands: the command is refused while one does [ATT-CAL-062]."""
            vanished = earlier is not None and await rsvp_service._call_vanished(ctx.bot, earlier)
            forget: Callable[[aiosqlite.Connection], Awaitable[None]] | None = None
            if vanished:
                forget = await forget_vanished_call(ctx, service, router, row, round_id, division_id)
            left = rsvp_service.left_for_the_queue(
                earlier is not None, answers_kept, vanished, timed_out=timed_out
            )
            if ctx.kind != CHECK_IN_CALL and (earlier is None or vanished):
                by_hand = rsvp_service.posted_by_hand(division, row["round_number"])
                left += f"; once the cause is cleared, {by_hand}"
            return picture_lines.carried_by(StepFailedOnDiscord(
                reason,
                result={"earlier_left": earlier is not None and not vanished,
                        "vanished": vanished},
                notice=left if said is None else f"{left}; Discord said: {said}",
                record=forget,
            ))

        config = await service.get_division_config(division_id)
        if config is None or not config.rsvp_channel_id:
            raise await stops(
                f"**{division}** has no check-in channel set: set one with "
                f"`/attendance channel rsvp`, then press Retry."
            )
        channel = as_text_channel(ctx.bot.get_channel(int(config.rsvp_channel_id)))
        if channel is None:
            raise await stops(
                f"the configured RSVP channel ({config.rsvp_channel_id}) could not be reached"
            )

        roster = await rsvp_service.query_division_roster(ctx.db_path, division_id)
        driver_ids = [d["driver_profile_id"] for team in roster for d in team["drivers"]]
        reserve_ids = [d["driver_profile_id"] for team in roster if team["is_reserve"]
                       for d in team["drivers"]]
        embed = rsvp_service.build_rsvp_embed(
            season_number=row["season_number"],
            round_number=row["round_number"],
            track_name=row["track_name"],
            scheduled_at=scheduled_at_of(row),
            round_format=RoundFormat(row["format"]),
            teams=rsvp_service.roster_embed_teams(roster, answers),
        )
        role = row["mention_role_id"]
        # Named by the season, the division and the round [ATT-CAL-024].
        season = f"Season {row['season_number']} " if row["season_number"] is not None else ""
        label = f"check-in call of round {row['round_number']} in {season}**{division}**"
        # The check-in graphic is drawn once, on the first try [ATT-CAL-025, ARC-PST-013]: a retry
        # posts the text. It is the one generation call of the module [IMG-PST-004].
        attachment = None
        faults: list[str] = []
        drawn_lines: tuple[str, ...] = ()
        if ctx.tries == 0:
            attachment, drawn_lines = await rsvp_service._checkin_attachment(
                drawing,
                service,
                division_id=division_id,
                division_name=division,
                division_tier=row["division_tier"],
                season_number=row["season_number"],
                round_number=row["round_number"],
                round_format=RoundFormat(row["format"]),
                scheduled_at=scheduled_at_of(row),
                track_name=row["track_name"],
                race_name=row["track_gp_name"],
                country_name=row["track_country"],
                faults=faults,
            )
            picture_lines = framed_picture_lines(
                ctx.named, ctx.what,
                tuple(
                    f"{season}**{division}** — check-in call of round {row['round_number']}: "
                    f"{fault}" for fault in faults
                ) + drawn_lines,
                kept=ctx.kept, label="check-in call",
            )
            missed_by = next(
                (each for each in (*faults, *drawn_lines) if isinstance(each, FaultWords)), None
            )
            if missed_by is not None:
                picture_lines = picture_lines.missing(PictureMissed(
                    label=label,
                    why=why_not_drawn(
                        missed_by.reason, source_of(missed_by), template="check-in call"
                    ),
                    text=TextOutcome.NEXT,
                    line=picture_lines.line_ending(missed_by),
                ))
        try:
            parts: dict[str, Any] = {"embed": embed, "view": view_of(round_id)}
            if attachment is not None:
                parts["file"] = attachment
            [message] = await send_notice(
                channel,
                f"<@&{role}>\n" if role else None,
                mentions=discord.AllowedMentions(roles=bool(role)),
                **parts,
            )
            posted_id = message.id
        except UPLOAD_FAULTS as exc:
            # A fault on the connection (a timeout among them) is handled as Discord refusing is.
            if attachment is None:
                picture_lines = picture_lines.text_failed(exc)
            else:
                picture_lines = picture_lines.missing(PictureMissed(
                    label=label,
                    why=None,
                    text=TextOutcome.NEXT,
                ))
            raise await stops(
                f"the call could not be posted: {str(exc) or type(exc).__name__}",
                timed_out=isinstance(exc, TimeoutError),
                said=str(exc) or type(exc).__name__,
            ) from exc
        finally:
            drawing.discard_attachment(attachment)
        picture_lines = picture_lines.text_now(TextOutcome.SENT)

        # The messages of the call this one replaces come down by jobs of their own after it only
        # where the request said so. An amendment's repost, which replaces the call a discarded
        # take-down left standing, plans none: the admin who discarded the take-down was told
        # which messages stand, and the reply names them for deletion by hand.
        then: tuple[PlannedStep, ...] = ()
        if earlier is not None and ctx.payload.get("replaces") is not None:
            # The earlier call is read again now it has been replaced, as it stands just before the
            # new call takes its record: a last notice or announcement posted while the repost was
            # being sent was recorded on it, and comes down with it.
            latest = await service.get_embed_message(round_id, division_id)
            coming_down = (
                latest if latest is not None and latest.message_id == earlier.message_id
                else earlier
            )
            then = tuple(
                step
                for message_ids, channel_id in earlier_posts(coming_down)
                for step in standing_posts.replaced(
                    int(channel_id), message_ids, None, what="check-in call",
                    division_name=division, name=DELETE_EARLIER,
                )
            )
        lines: tuple[str, ...] = picture_lines.lines
        if ctx.actor_id is not None and ctx.kind == CHECK_IN_CALL:
            # Only the call's own change was asked by the command: an amendment that borrows this
            # step to repost the call has its own line, and nobody ran /attendance post-check-in.
            lines += (
                f"{ctx.named} | /attendance post-check-in | Success\n"
                f"  division: {division}\n"
                f"  round: {row['round_number']}",
            )
        if ctx.payload.get("late"):
            lines += (
                f"ATTENDANCE | check-in call | POSTED LATE\n"
                f"  season: {row['season_number']}\n"
                f"  division: {division} (id={division_id})\n"
                f"  round: {row['round_number']}\n"
                f"  reason: the call was not posted when it fell due\n"
                f"  deadline: <t:{int(deadline_of(row).timestamp())}:F>",
            )
        return StepResult(
            result={
                "new": [posted_id], "channel_id": channel.id,
                "round_id": round_id, "division_id": division_id, "driver_ids": driver_ids,
                "reserve_ids": reserve_ids,
                "replacing": earlier is not None or amending,
                **picture_lines.result(),
            },
            then=then,
            lines=lines,
            linked=picture_lines.linked,
            drawn=picture_lines.drawn(),
        )

    async def record_call(db: aiosqlite.Connection, ctx: StepContext, result: StepResult) -> None:
        """The call's record, or the close of a call given up, in the save that marks the job
        done; a call left as it stood is recorded as nothing."""
        saved = result.result
        if saved.get("given_up"):
            await close_check_in_on(db, int(ctx.payload["round_id"]))
            return
        if not saved.get("new"):
            return
        round_id, division_id = int(saved["round_id"]), int(saved["division_id"])
        await check_in_call_store.record_call(
            db, round_id, division_id, str(saved["new"][0]), str(saved["channel_id"]),
            posted_at=now(),
        )
        # Each row opens with the seat its driver holds as the call is posted: the roster's
        # Reserve team is the reserves, every other team full-time. The result carries both lists,
        # so the record needs no read of the seats, and the deadline takes the seat again.
        drivers = [int(each) for each in saved["driver_ids"]]
        reserves = {int(each) for each in saved["reserve_ids"]}
        if drivers:
            await attendance_record_store.open_rows(
                db, round_id, division_id,
                {each: SeatKind.RESERVE if each in reserves else SeatKind.FULL_TIME
                 for each in drivers},
            )
        if saved["replacing"]:
            # The answers carried over are those of drivers the division still holds.
            await attendance_record_store.keep_only(db, round_id, drivers)

    async def describe_post(ctx: StepContext) -> str:
        by_hand = rsvp_service.posted_by_hand(
            ctx.payload.get("division_name", "?"), ctx.payload.get("round_number", "?")
        )
        return f"{call_what(ctx.payload)} ({by_hand})"

    return {
        GIVE_UP: Step(GIVE_UP, StepKind.SAVE, give_up, still_due=give_up_still_due,
                      describe=describe_give_up),
        POST_CALL: Step(POST_CALL, StepKind.ACT, post, still_due=call_still_due,
                        describe=describe_post, record=record_call),
        DELETE_EARLIER: standing_posts.delete_replaced_step(DELETE_EARLIER),
        **notify_checkin_steps(modules=modules, seasons=seasons),
    }


def check_in_call_change(
    service: AttendanceService,
    router: OutputRouter,
    *,
    now: Callable[[], datetime],
    view_of: CheckInViewFactory,
    drawing: ImageDrawing,
    seasons: SeasonService,
    modules: ModuleService,
) -> ChangeType:
    """`attendance.check_in.call`: the bot's change that posts a round's check-in call, or gives
    it up where its deadline has passed, or tells a round called off that it is, in the call's
    place. Not repeatable: a round is owed one call."""

    async def check(ctx: CheckContext) -> Verdict:
        round_id = int(ctx.payload["round_id"])
        async with get_connection(ctx.db_path) as db:
            row = await call_row(db, round_id)
            standing = await standing_call_row(db, round_id)
        if ctx.origin is ChangeOrigin.MEMBER and row is not None:
            # A hand-posted call is judged in the command's own words, as the command judged it
            # when it asked and again here, since a queue stopped for a while can bring it up to
            # run after its deadline or beside a call the timer has posted meanwhile.
            refusal = hand_post_refusal(row, standing, await service.get_config(), now=now())
            if refusal is not None:
                return Verdict.refuse(refusal)
        reason = _not_due(row, standing, ctx.payload.get("replaces"), notice_owed=True)
        if reason is None:
            async with get_connection(ctx.db_path) as db:
                reason = await left_to_advance(db, row, "rsvp_notice", ctx, now=now())
        return Verdict.go() if reason is None else Verdict.not_due(reason)

    def outcome(ctx: OutcomeContext) -> str:
        """What a member who posted the call by hand is told: it was posted, or why it was not,
        and where its picture drew with notices, the section listing them (`with_image_notices`)
        after a blank line. The bot's own request has no outcome to tell; where
        `/test-mode advance` asked it, the command's reply gains the picture's notices
        (`tell_image_notices`)."""
        if ctx.actor_id is None:
            return ""
        return with_image_notices(ctx, _told(ctx))

    def _told(ctx: OutcomeContext) -> str:
        name, number = ctx.payload.get("division_name", "?"), ctx.payload.get("round_number", "?")
        steps = {step.name: step for step in ctx.steps}
        posted = steps.get(POST_CALL)
        if posted is not None and posted.done and (posted.result or {}).get("new"):
            return f"✅ Check-in call posted for round {number} of **{name}**."
        if posted is not None and posted.done and "discarded" in (posted.result or {}):
            return (
                f"⛔ The check-in call for round {number} of **{name}** was not posted: a league "
                f"admin discarded it. Post it with `/attendance post-check-in division: {name} "
                f"round: {number}` once the cause is cleared."
            )
        return (
            f"⛔ The check-in call for round {number} of **{name}** was not posted: it was "
            f"no longer owed when it came to run."
        )

    def notice_not_given_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        """The log channel's line for the cancellation notice of a round called off that found no
        check-in channel set or that a league admin discarded, there being no command to reply
        to; none for a call, or for a notice that was posted."""
        failures = not_notified(ctx)
        if not failures:
            return ()
        return (
            "ATTENDANCE | cancellation notice | NOT POSTED\n"
            f"  division: {ctx.payload.get('division_name', '?')}\n"
            f"  round: {ctx.payload.get('round_number', '?')}"
            + failure_log_lines(failures),
        )

    return ChangeType(
        kind=CHECK_IN_CALL,
        opening=(PlannedStep(GIVE_UP),),
        steps=check_in_steps(
            service, router, now=now, view_of=view_of, drawing=drawing, seasons=seasons,
            modules=modules,
        ),
        check=check,
        key=lambda payload: f"{CHECK_IN_CALL}:{payload['round_id']}",
        doing=_doing,
        outcome=outcome,
        finished_lines=notice_not_given_lines,
        tell_origin=tell_image_notices,
    )


async def ask_check_in_call(
    queue: ChangeQueue,
    db_path: str,
    round_id: int,
    *,
    origin: ChangeOrigin,
    replacing: bool = False,
    late: bool = False,
    interaction: discord.Interaction | None = None,
    refusal_what: str | None = None,
) -> None:
    """Ask the queue to post *round_id*'s check-in call, as its timer does.

    *replacing* asks that a call standing now be replaced: it is taken down by jobs after the new
    one, and only that very call; any other call found standing when the change runs is left
    alone. *late* marks a call asked by a restart for one that fell due while the bot was down:
    the log channel is told it was posted late. A round that is not there asks nothing; the
    change's check drops a request that is no longer owed.

    *interaction*, with a member's *origin*, is the manager who posts the call by hand: they are
    told it is under way, then what became of it, and a refusal is made to them in the command's
    words, recorded as *refusal_what*.
    """
    async with get_connection(db_path) as db:
        row = await call_row(db, round_id)
        standing = await standing_call_row(db, round_id) if replacing else None
    if row is None:
        log.error("Check-in call: round_id=%s not found — nothing asked of the queue.", round_id)
        return
    payload: dict[str, Any] = {
        "round_id": round_id, "division_id": row["division_id"],
        "division_name": row["division_name"], "round_number": row["round_number"],
        "replaces": None if standing is None else str(standing["message_id"]),
        "late": late,
    }
    await queue.ask(
        CHECK_IN_CALL, payload, interaction=interaction, what=call_what(payload),
        refusal_what=refusal_what, origin=origin,
    )
