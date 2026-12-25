"""Track and delete per-phase forecast messages: the functions that record where a forecast was
posted, post a weather occasion, and plan its deletion.

Feature 007: Forecast Message Cleanup.

Deletes are the inverse of writes: they use the channel and message ids stored when the forecast was
posted, whether it went out as text or as a graphic. A forecast is posted from here
(`post_phase_message`) and deleted from here (`_discord_delete`), each through the standing-post
handler; the notice of a cancellation is posted elsewhere (`cancellation_notice`).

Public API:
  store_forecast_message_on — persist a message ID, on the save the post job's record has
  forget_forecast_on      — drop a message ID once its message is deleted
  post_phase_message      — the send of a forecast, or of a mystery round's notice
  forecast_deletes        — the delete jobs a clean-up or a flush plans, one for each
                            recorded forecast
  held_messages           — the ids of every forecast message recorded, in any season
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Sequence
from datetime import datetime, timezone
from typing import TYPE_CHECKING

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import PlannedStep, StepFailedOnDiscord
from leaguebot.framework.services.posting.standing_post_handler import delete_standing, post_standing
from leaguebot.core.services.seasons.season_service import round_facts_on
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.utils.messages import chunk_message

if TYPE_CHECKING:
    from leaguebot.framework.utils.league_bot import LeagueBot
    from leaguebot.image.services.render.image_drawing import ImageDrawing

log = logging.getLogger(__name__)

#: The name of a forecast's deletion job, which `forecast_changes` gives its step.
DELETE_FORECAST = "delete_forecast"


# ---------------------------------------------------------------------------
# T003 — store_forecast_message
# ---------------------------------------------------------------------------

async def store_forecast_message_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    phase_number: int,
    message_id: int,
    *,
    now: datetime,
    channel_id: int | None = None,
    message_ids: Sequence[int] | None = None,
) -> None:
    """Record *message_id* as the forecast of *phase_number* of *round_id*, on *db*, committing
    nothing: the post job's record writes it in the save that marks the post done.

    *channel_id* is the channel it was posted in, which its deletion goes to even after
    ``/weather channel`` has moved the division's forecasts elsewhere; a row without one is
    deleted from the division's channel as it stands.

    A forecast too long for one message is posted in parts: *message_ids* is every part, in
    order, and *message_id* the last, the one the next phase supersedes. Left out, the forecast
    is the one message.

    Uses ``INSERT OR REPLACE`` so re-running a phase (e.g. after an amendment)
    transparently updates the stored ID without leaving stale rows.
    """
    await db.execute(
        """
        INSERT OR REPLACE INTO forecast_messages
            (round_id, division_id, phase_number, message_id, posted_at, channel_id, message_ids)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (round_id, division_id, phase_number, message_id, now.isoformat(), channel_id,
         json.dumps([int(each) for each in (message_ids or [message_id])])),
    )
    log.debug(
        "Stored forecast message: round=%s div=%s phase=%s msg=%s",
        round_id, division_id, phase_number, message_id,
    )


async def forget_forecast_on(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    phase_number: int,
    message_id: int | None,
    *,
    keep_notice_given: bool = False,
) -> None:
    """Drop the record of the forecast of *phase_number* of *round_id* on *db*, committing
    nothing, once its message is deleted.

    Only the row holding *message_id* goes, so that a newer forecast recorded for the phase is
    never dropped with the one it replaced; with no *message_id* the phase's row goes whatever
    it holds. A mystery round's notice (phase 0) closes the round's notice flag with its record,
    so that a round that is a mystery round again is owed its notice again, unless
    *keep_notice_given*: the clean-up a day after the round, and a division's or a season's
    cancellation, take the notice down and leave the flag set, as they leave `phaseN_done`, so
    that the round is not read as one whose notice was never given.
    """
    if phase_number == 0 and not keep_notice_given:
        await db.execute("UPDATE rounds SET mystery_notice_given = 0 WHERE id = ?", (round_id,))
    if message_id is None:
        await db.execute(
            "DELETE FROM forecast_messages "
            "WHERE round_id = ? AND division_id = ? AND phase_number = ?",
            (round_id, division_id, phase_number),
        )
        return
    await db.execute(
        "DELETE FROM forecast_messages "
        "WHERE round_id = ? AND division_id = ? AND phase_number = ? AND message_id = ?",
        (round_id, division_id, phase_number, message_id),
    )


async def rounds_deleted_on(db: aiosqlite.Connection, round_ids: list[int]) -> None:
    """Delete weather's rows of *round_ids* on *db*, committing nothing: the round's drawn phases
    and the record of each forecast posted for it.

    Core hands it the round ids as it deletes the rounds, in the delete's own save, so that the
    module's rows go with the round or not at all (architecture.md, "The database"). Only the rows
    go: a forecast already posted is not taken down here.
    """
    marks = ",".join("?" * len(round_ids))
    await db.execute(
        f"DELETE FROM forecast_messages WHERE round_id IN ({marks})", round_ids  # noqa: S608
    )
    await db.execute(
        f"DELETE FROM phase_results WHERE round_id IN ({marks})", round_ids  # noqa: S608
    )


async def bot_packed_on(db: aiosqlite.Connection) -> None:
    """Clear weather's rows tied to the server the bot leaves, on *db*, committing nothing: the
    record of each forecast posted, by which it is edited or deleted.

    Core hands it the pack's connection, so that weather's rows go with the rest of the pack or
    not at all (architecture.md, "The database"). Only the rows go: a forecast already posted
    stays where it is, and the drawn phases stay with their rounds.
    """
    await db.execute("DELETE FROM forecast_messages")


# ---------------------------------------------------------------------------
# T010 + T013 — the forecasts a clean-up or a flush deletes, as jobs
# ---------------------------------------------------------------------------

async def forecast_deletes(
    db_path: str,
    *,
    round_id: int | None = None,
    phases: Sequence[int] | None = None,
    clean_up: bool = False,
) -> tuple[PlannedStep, ...]:
    """`forecast_deletes_on`, on a connection of its own opened on *db_path*, for the job that
    plans a clean-up or a flush as it runs."""
    async with get_connection(db_path) as db:
        return await forecast_deletes_on(
            db, round_id=round_id, phases=phases, clean_up=clean_up
        )


async def forecast_deletes_on(
    db: aiosqlite.Connection,
    *,
    round_id: int | None = None,
    phases: Sequence[int] | None = None,
    clean_up: bool = False,
    round_ids: Collection[int] | None = None,
) -> tuple[PlannedStep, ...]:
    """One `delete_forecast` job for each recorded forecast, in round, division, phase order, read
    on *db*, so that a save plans them from what it sees.

    The clean-up a day after a round (T010, SC-005) asks for whichever of Phases 1 to 3, a mystery
    round's notice or an invalidation notice still stands for one round (*round_id* and *phases* given); the flush
    when test mode is switched off (T013, SC-004, FR-015) and the season end's for all of them
    (neither given); a round's cancellation, for every one that round has (*round_id* alone); a
    division's and a season's cancellation, for every one the rounds of a division told have
    (*round_ids*); a module's switch-off, for every one the rounds of *round_ids* (the live
    season's, read through core by the caller) have; none where *round_ids* is empty. Each
    job carries the round (and its
    number), division, phase and message it was planned for, and deletes that message alone: the
    deletion is a job of the change queue, whose refusal stops it, so nothing is deleted here.
    Under *clean_up* each job is marked (``"clean_up": True``), so that a change naming it says it
    is the race's own forecast, deleted a day after the round, not a withdrawn or superseded one.
    """
    where: list[str] = []
    params: list[int] = []
    if round_id is not None:
        where.append("round_id = ?")
        params.append(round_id)
    if phases is not None:
        where.append(f"phase_number IN ({', '.join('?' for _ in phases)})")
        params.extend(phases)
    if round_ids is not None:
        if not round_ids:
            return ()
        where.append(f"round_id IN ({', '.join('?' for _ in round_ids)})")
        params.extend(sorted(round_ids))
    cursor = await db.execute(
        "SELECT round_id, division_id, phase_number, message_id FROM forecast_messages "
        + (f"WHERE {' AND '.join(where)} " if where else "")
        + "ORDER BY round_id, division_id, phase_number",
        params,
    )
    rows = list(await cursor.fetchall())
    # Core's half of what the jobs carry: the round's number, a recorded forecast of a round
    # that is no longer there planning no job.
    numbers: dict[int, int] = {}
    for each in sorted({int(row["round_id"]) for row in rows}):
        facts = await round_facts_on(db, each)
        if facts is not None:
            numbers[each] = facts.round_number
    rows = [row for row in rows if int(row["round_id"]) in numbers]
    return tuple(
        PlannedStep(DELETE_FORECAST, {
            "round_id": row["round_id"], "division_id": row["division_id"],
            "phase": row["phase_number"], "message_id": row["message_id"],
            "round_number": numbers[int(row["round_id"])],
            **({"clean_up": True} if clean_up else {}),
        })
        for row in rows
    )


async def held_messages(db_path: str) -> frozenset[int]:
    """The ids of every forecast message weather holds a record of, in any season, whatever the
    module's switch: each forecast's message and every part it was posted in. The messages the
    test-mode purge must leave (it asks each part through `held_messages_read`)."""
    held: set[int] = set()
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT message_id, message_ids FROM forecast_messages")
        for row in await cursor.fetchall():
            if row["message_id"] is not None:
                held.add(int(row["message_id"]))
            held.update(int(item) for item in json.loads(row["message_ids"] or "[]"))
    return frozenset(held)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

@posts_in_a_job
async def _discord_delete(bot: "LeagueBot", channel_id: int, message_id: int) -> None:
    """Delete the message *message_id* in the channel *channel_id*, raising where it cannot.

    What Discord says, in fetching the channel or deleting the message, is raised as it is for the
    delete job to judge, a message already gone included; a channel that is not a text channel
    raises `StepFailedOnDiscord`, keeping the channel and the message in its result.
    """
    channel = bot.get_channel(channel_id)
    if channel is None:
        channel = await bot.fetch_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        raise StepFailedOnDiscord(
            f"channel {channel_id} is not a text channel the forecast can be deleted from",
            result={"channel_id": channel_id, "message_id": message_id},
        )
    await delete_standing(channel.get_partial_message(message_id))


# ---------------------------------------------------------------------------
# 042 — the send of a forecast and of a mystery round's notice
# ---------------------------------------------------------------------------

@posts_in_a_job
async def post_phase_message(
    bot: "LeagueBot",
    *,
    division_id: int,
    channel_id: int,
    phase_number: int,
    text: str,
    attachment=None,
    attachment_text: str = "",
    mentions: discord.AllowedMentions,
    drawing: ImageDrawing | None = None,
) -> list[int]:
    """Post one weather occasion, and nothing else: the job that calls it records the message and
    deletes the one it supersedes.

    The send for the four occasions the forecast change posts — the three phases and the notice
    of a mystery round — and for both manners in which each may be drawn. The cancellation's note
    is posted by `cancellation_notice`.

    **A transport failure stops the queue at the post job**, whose next try posts the text (XIV.8,
    FR-057): a message Discord refuses, a channel the bot cannot fetch and one that is not a text
    channel raise `StepFailedOnDiscord`, text or graphic alike: a channel Discord reports gone with
    no cause, so that the stop notice says it is gone, and every other failure from the Discord
    fault where there is one. The text is composed again when it is finally sent, never a picture
    kept for later. The post is the only thing that may fail here: the previous forecast stands
    until a job after this one deletes it (Constitution XIV.8, produce before destroy). The stop
    notice says so in plain words (core specification, "How a change is carried out"): that the
    channel is no longer on the server, that Discord refused or failed a request from the bot, or
    that the channel is not a text channel.

    *attachment* is a ``discord.File`` where the league draws a graphic; *attachment_text* is
    the message it rides on, which for a forecast is the division role mention and nothing
    besides, and for a mystery notice is empty. *mentions* is who either may notify, stated by the
    caller and sent with the text or the picture alike: the division's role for a forecast,
    nobody for a mystery notice. *drawing* is the image module's, which a picture is discarded
    through once the post has been sent or has failed: only it draws one, so none is handed where
    there is no picture.

    Both manners go through the standing-post handler (`post_standing`), the text divided by
    `chunk_message` and one post for each part, the graphic as one.

    Returns the id of every message the occasion took, in order: a forecast too long for one
    message is sent in parts, and every part is recorded and deleted with it. A part sent before a
    later one is refused is kept on the exception, for the next try to remove.
    """
    try:
        channel = await _forecast_channel(bot, channel_id)
        if attachment is None:
            return await _post_text_parts(channel, channel_id, text, mentions)
        try:
            return [await post_standing(
                channel, attachment_text, file=attachment, mentions=mentions
            )]
        except discord.HTTPException as exc:
            log.warning(
                "post_phase_message: failed to post phase %s for division %s: %s",
                phase_number, division_id, exc,
            )
            raise StepFailedOnDiscord(
                f"the Phase {phase_number} forecast could not be posted to <#{channel_id}>: {exc}"
            ) from exc
    finally:
        # One `finally` around both manners, discarding the graphic where there is one. Two of
        # its exits abandon the picture *before* the send — an unfetchable channel and one that
        # is not a text channel — and those are the paths a per-send cleanup would miss.
        if attachment is not None and drawing is not None:
            drawing.discard_attachment(attachment)


async def _forecast_channel(bot: "LeagueBot", channel_id: int) -> discord.TextChannel:
    """The text channel *channel_id*, found once for either manner of forecast, or the stop.

    A channel Discord reports not found raises "the forecast channel <#id> is no longer on the
    server", with no cause, so that the stop notice says the channel is gone. Any other failure to
    fetch it raises from Discord's fault, and a channel that is no text channel says so.
    """
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
            log.error(
                "post_phase_message: cannot fetch forecast channel id=%s: %s",
                channel_id, exc,
            )
            if isinstance(exc, discord.NotFound):
                raise StepFailedOnDiscord(
                    f"the forecast channel <#{channel_id}> is no longer on the server"
                ) from None
            raise StepFailedOnDiscord(
                f"the forecast channel <#{channel_id}> could not be reached: {exc}"
            ) from exc
    if not isinstance(channel, discord.TextChannel):
        log.error("post_phase_message: channel id=%s is not a TextChannel", channel_id)
        raise StepFailedOnDiscord(f"<#{channel_id}> is not a text channel")
    return channel


async def _post_text_parts(
    channel: discord.TextChannel, channel_id: int, text: str, mentions: discord.AllowedMentions
) -> list[int]:
    """Send *text* to *channel* in the parts `chunk_message` divides it into, each through the
    standing-post handler, and give the ids sent, in order.

    A part Discord refuses stops the post, raised from Discord's fault and keeping the ids already
    sent (``new``, in ``channel_id``) for the next try to remove before it posts the forecast
    afresh.
    """
    sent: list[int] = []
    for part in chunk_message(text):
        try:
            sent.append(await post_standing(channel, part, mentions=mentions))
        except discord.HTTPException as exc:
            log.error(
                "post_phase_message: HTTP error posting to forecast channel id=%s: %s",
                channel_id, exc,
            )
            raise StepFailedOnDiscord(
                f"the forecast could not be posted to <#{channel_id}>: {exc}",
                result={"new": sent, "channel_id": channel_id} if sent else None,
            ) from exc
    return sent
