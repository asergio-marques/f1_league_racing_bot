"""review_message_parts.py — A review's prompt, appeals prompt and approval question, posted in as
many messages as their text needs, and the ids of every part kept.

Each of the three carries what a manager has staged and attendance's warning of the sanctions
approving applies, and neither is trimmed to fit: the text is divided through `chunk_message`, the
parts posted one after another, **the buttons on the last part alone**. The submission row keeps
every part's id, in the order posted, as a JSON list (``prompt_message_ids``,
``appeals_prompt_message_ids``, ``approval_message_ids``); the column without the *s* names the part
carrying the buttons, which is what a button's refusal on a replaced message compares. A part that
is no longer needed is deleted with the rest, so a prompt always comes down, is replaced and is
restored whole.
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.models.change import StepFailedOnDiscord
from leaguebot.framework.services.posting.bulk_delete import delete_several
from leaguebot.framework.services.posting.owned_channel_handler import (
    delete_in_owned_channel,
    delete_several_in_owned_channel,
    edit_in_owned_channel,
    post_in_owned_channel,
)
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.utils.messages import chunk_message


@posts_in_a_job
async def post_in_parts(
    channel: Any, content: str, *, view: discord.ui.View, what: str
) -> list[int]:
    """Post *content* in *channel*, notifying nobody, in as many messages as it needs, *view* on
    the last, and give every part's id in the order posted.

    A refusal on a later part raises `StepFailedOnDiscord` keeping the ids of the parts already
    standing (``message_ids``, and ``message_id`` for the last), so that the next try takes them
    down before it posts the whole again. A refusal on the first raises as Discord raised it: no
    part stands.
    """
    chunks = chunk_message(content)
    posted: list[int] = []
    for number, chunk in enumerate(chunks, 1):
        try:
            posted.append(
                await post_in_owned_channel(
                    channel, chunk, mentions=discord.AllowedMentions.none(),
                    view=view if number == len(chunks) else None,
                )
            )
        except discord.DiscordException as failure:
            if not posted:
                raise
            raise StepFailedOnDiscord(
                f"the {what} was refused at part {number} of {len(chunks)}",
                result={"message_ids": list(posted), "message_id": posted[-1]},
            ) from failure
    return posted


@posts_in_a_job
async def delete_parts(
    channel: Any, ids: Iterable[int], *, now: datetime, what: str
) -> None:
    """Delete the messages *ids* from *channel*, a part already gone passed over, every other
    deletion attempted. Parts under fourteen days old at *now*, the job's clock, go in one request
    where the bot may manage messages in the channel (always so in a round's submission channel),
    and the rest one at a time (`bulk_delete.delete_several`). A part Discord refuses to delete
    raises `StepFailedOnDiscord` once the rest are tried, keeping the ids still standing
    (``leftover``) for the next try."""
    left, failures = await delete_several(
        channel, [int(part) for part in ids], now=now,
        one=delete_in_owned_channel, together=delete_several_in_owned_channel,
    )
    if left:
        raise StepFailedOnDiscord(
            f"the {what} could not be taken down", result={"leftover": left}
        ) from failures[0]


@posts_in_a_job
async def redraw_in_parts(
    channel: Any, old: list[int], content: str, *, view: discord.ui.View, what: str
) -> list[int]:
    """Redraw the message *old* (every part, in order) to show *content*, and give the parts that
    now stand, the last carrying *view*.

    Where *content* needs as many messages as stand, each is edited in place. Otherwise the
    whole is posted afresh and *old* is left standing, for the caller to delete in a step after the
    post, so that a failure never leaves the review
    without its prompt. A refusal on a later part of the fresh post raises `StepFailedOnDiscord`
    keeping the parts it posted (``message_ids``), with *old* still standing as it was. A part
    gone from the channel raises `discord.NotFound`, for the caller to pass over.
    """
    chunks = chunk_message(content)
    if len(chunks) == len(old):
        for number, (part, chunk) in enumerate(zip(old, chunks), 1):
            await edit_in_owned_channel(
                await channel.fetch_message(part), mentions=discord.AllowedMentions.none(),
                content=chunk, view=view if number == len(chunks) else None,
            )
        return list(old)
    return await post_in_parts(channel, content, view=view, what=what)


def standing_parts(ids: list[int], last: int | None) -> list[int]:
    """The parts a review keeps for a message: *ids* where it names them, else the one *last* it
    names alone (a state built with only the part carrying the buttons), else none."""
    return list(ids) if ids else ([] if last is None else [last])


def parts_left_by(kept: dict[str, Any] | None) -> list[int]:
    """The parts a failed try of a step left standing, for the next try to take down: those a
    deletion could not take down (``leftover``), else those a post was refused after (the parts
    `parts_of` names)."""
    leftover = (kept or {}).get("leftover")
    return [int(part) for part in leftover] if leftover else parts_of(kept)


def ids_as_text(ids: Iterable[int]) -> str:
    """The parts *ids* as the row keeps them: a JSON list, in the order posted."""
    return json.dumps([int(part) for part in ids])


def ids_from_text(text: str | None) -> list[int]:
    """The parts a row's JSON list names, none where it holds none."""
    return [] if not text else [int(part) for part in json.loads(text)]


def parts_of(result: dict[str, Any] | None) -> list[int]:
    """Every part a step's result, or the partial one a failure kept, names: ``message_ids``,
    else the one ``message_id`` of a result that names no more."""
    result = result or {}
    if result.get("message_ids"):
        return [int(part) for part in result["message_ids"]]
    return [] if result.get("message_id") is None else [int(result["message_id"])]


_PART_COLUMNS = frozenset({"prompt_message_ids", "appeals_prompt_message_ids", "approval_message_ids"})


async def parts_ending_at(
    db: aiosqlite.Connection, round_id: int, column: str, pressed: int | None
) -> list[int]:
    """Every part of the message a button was pressed on, in the order posted, the part carrying
    the buttons (*pressed*) last: none where the press names none.

    A press carries only the part with the buttons, so the earlier parts are read from the
    submission row's *column* (``prompt_message_ids``, ``appeals_prompt_message_ids`` or
    ``approval_message_ids``). Where the row no longer names *pressed* as the last of its parts,
    the message was replaced since the press and *pressed* stands alone.
    """
    if column not in _PART_COLUMNS:
        raise ValueError(f"{column!r} names no message's parts")
    if pressed is None:
        return []
    row = await (
        await db.execute(
            f"SELECT {column} FROM round_submission_channels WHERE round_id = ?", (round_id,)
        )
    ).fetchone()
    parts = [] if row is None else ids_from_text(row[column])
    if int(pressed) in parts:
        return parts[: parts.index(int(pressed)) + 1]
    return [int(pressed)]
