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
from typing import Any

import discord

from leaguebot.framework.models.change import StepFailedOnDiscord
from leaguebot.framework.services.posting.owned_channel_handler import post_in_owned_channel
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
