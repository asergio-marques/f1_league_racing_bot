"""The jobs the results dialogues share (#439, slice 6b): a channel created, a prompt posted.

A round's submission channel, an amendment's channel and the prompts posted in them are made by
jobs of a change, so a refusal stops the queue with Retry and Discard rather than leaving a
manager waiting on a prompt that never came. A dialogue's change plans these jobs and the
queue saves and resumes them.

- **`create_channel_step(record)`** is an `ACT`: it creates a text channel beside the channel its
  payload names (in that channel's category), opened to the roles the payload lists. The
  dialogue hands the *record* that saves the channel's id in the save that marks the job done. A
  channel created whose save then failed is kept on the job, and the next try deletes it before
  it creates another, so a retry leaves no second channel. A creation Discord refuses stops the
  queue, naming the permission the bot lacks. Deleting a dialogue's channel is
  `review_posting.DELETE_CHANNEL`, reused.
- **`post_step(name)`** is an `ACT`: it posts one line in the dialogue's channel, mentioning the
  roles its payload names and nobody else; a refusal stops the queue. A dialogue's opening, its
  acknowledgements and its refusals are posted through it.
- **`take_down_choice_step()`** is an `EDIT`: it edits a points-configuration picker to a closing
  line with no buttons, and its record deletes the picker's row in `config_choices`. A picker or
  channel already gone completes it; an edit Discord refuses stops the lane.
- **`post_prompt_step()`** is an `ACT`: it posts the prompt asking for one session's results, with
  its format hint, in the dialogue's channel; a refusal stops the queue.

**The request to replace a deleted submission channel** (`channel_replacement_request`) is built
here, so that the replacement and the openings that find their channel gone, which the
replacement itself imports, ask it alike.

**Why a record is handed in.** Each dialogue keeps its channel in a row of its own
(`round_submission_channels`, `round_amend_channels`), so the step cannot know which to write:
the dialogue that plans the step says, and `core` keeps no table of a module's rows.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    FollowOn,
    GuildUnavailable,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
)
from leaguebot.core.models.round import RoundFormat
from leaguebot.framework.services.queue.change_types import Step, StepContext
from leaguebot.core.services.seasons import season_service
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.posting.owned_channel_handler import (
    edit_in_owned_channel,
    post_in_owned_channel,
)
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.results.utils.tyre_compound import tyre_compound_list
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.publishing.results_post_service import delete_round_channel
from leaguebot.results.utils import results_formatter

CREATE_CHANNEL = "create_channel"
POST = "post"
POST_PROMPT = "post_prompt"
TAKE_DOWN_CHOICE = "take_down_choice"

#: The change that replaces a round's submission channel deleted by hand (`channel_replacement`).
REPLACE_CHANNEL_KIND = "results.submission.replace_channel"

Record = Callable[[aiosqlite.Connection, StepContext, StepResult], Awaitable[None]]


async def _guild(ctx: StepContext) -> discord.Guild:
    guild = await league_guild(ctx.bot)
    if guild is None:
        raise GuildUnavailable("the league's server is not in the cache")
    return guild


def channel_replacement_request(
    round_id: int, channel_id: int, *, round_number: int, division_name: str,
) -> FollowOn:
    """The request to replace *channel_id*, the deleted submission channel of *round_id*: its
    payload and what the queue calls it. A save returns it as it is; `ask_channel_replacement`
    asks it from outside one."""
    return FollowOn(
        REPLACE_CHANNEL_KIND,
        {
            "round_id": round_id, "channel_id": channel_id,
            "round_number": round_number, "division_name": division_name,
        },
        f"replacing the deleted submission channel of round {round_number} ({division_name})",
    )


def session_prompt(session_type: SessionType, *, is_sprint: bool) -> str:
    """The prompt asking for *session_type*'s results, with its format hint.

    A race's hint says the optional first or last line designates the fastest-lap holder where
    two drivers share the lap time, in every dialogue alike.
    """
    label = results_formatter.format_session_label(session_type, is_sprint=is_sprint)
    if session_type.is_qualifying:
        hint = (
            "Format: `Position, @Driver, Team, Tyre, BestLap, Gap`\n"
            "Team: its shorthand.\n"
            f"Tyre: {tyre_compound_list()} (or blank for none recorded)."
        )
    else:
        hint = (
            "Format: `Position, @Driver, Team, TotalTime, FastestLap, TimePenalties`\n"
            "Team: its shorthand.\n"
            "Optional first or last line: `FL: @Driver` to designate the fastest-lap holder "
            "(use when two drivers share the same lap time)."
        )
    return f"📋 Submit **{label}** results (one driver per line), or type `CANCELLED`.\n{hint}"


def create_channel_step(record: Record) -> Step:
    """The job that creates a dialogue's channel; *record* saves the channel it made.

    The payload is ``name``, ``beside_channel_id`` (the channel whose category the new one joins,
    none if that channel is gone) and, optionally, ``role_ids``: the roles that may read and write
    in it, beside the bot itself. It returns ``{"channel_id": <id>}``.
    """

    @posts_in_a_job
    async def run(ctx: StepContext) -> StepResult:
        guild = await _guild(ctx)
        payload = ctx.step_payload
        kept = (ctx.kept or {}).get("channel_id")
        if kept is not None:
            # A try that created the channel and failed to save its id left it standing.
            earlier = guild.get_channel(int(kept))
            if earlier is not None:
                try:
                    await delete_round_channel(earlier, reason="Replaced by a later try")
                except discord.NotFound:
                    pass
                except discord.HTTPException as error:
                    raise StepFailedOnDiscord(
                        "the channel an earlier try made could not be deleted",
                        result=dict(ctx.kept or {}),
                    ) from error
        beside_id = payload.get("beside_channel_id")
        beside = guild.get_channel(int(beside_id)) if beside_id is not None else None
        overwrites: dict[discord.Role | discord.Member | discord.Object, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
        }
        if guild.me is not None:
            overwrites[guild.me] = discord.PermissionOverwrite(
                read_messages=True, send_messages=True, manage_messages=True
            )
        for role_id in payload.get("role_ids", ()):
            role = guild.get_role(int(role_id))
            if role is not None:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        try:
            made = await guild.create_text_channel(
                name=str(payload["name"]),
                category=getattr(beside, "category", None),
                overwrites=overwrites,
                reason="Results channel created by bot",
            )
        except discord.HTTPException as error:
            raise StepFailedOnDiscord(
                "the channel could not be created",
                notice="the bot needs the Manage Channels permission and room in its category",
            ) from error
        return StepResult(result={"channel_id": made.id})

    async def describe(_ctx: StepContext) -> str:
        return "creating the results channel"

    return Step(CREATE_CHANNEL, StepKind.ACT, run, describe=describe, record=record)


@posts_in_a_job
async def _send(
    channel: discord.TextChannel, text: str, *, mentions: discord.AllowedMentions, refused: str,
    view: discord.ui.View | None = None,
) -> list[int]:
    """The one place a dialogue's line is sent: *text* to *channel*, notifying only what
    *mentions* allows, and the ids of the messages posted, in order: several where *text* needs
    them, the last carrying *view*.

    Both posting steps below send through it, so the module has one posting step to list and
    every post states who it may notify. *view*, where given, is the buttons the line carries.
    Raises `StepFailedOnDiscord` with *refused* where Discord refuses it."""
    try:
        return await post_in_owned_channel(channel, text, mentions=mentions, view=view)
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(refused) from error


def post_step(
    name: str = POST,
    *,
    describing: str = "posting a line in the dialogue's channel",
    record: Record | None = None,
) -> Step:
    """The job that posts one line in a dialogue's channel, named *name* on the queue.

    The payload is ``channel_id``, ``text`` and, optionally, ``mention_role_ids`` and
    ``mention_user_ids``: the only roles and members the line may notify (none where absent). It
    returns ``{"message_id": <id>, "new": [<id>, ...], "channel_id": <id>}``: ``message_id`` is
    the last message's where the text needs several, and ``new`` names every one. It first
    removes what an earlier try left standing: what it posted and could not record, or could not
    take down. *describing* is what a stop or a Discard says the job was doing; *record*, where
    given, is written in the save that marks the job done.
    """

    async def post(ctx: StepContext) -> StepResult:
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        payload = ctx.step_payload
        guild = await _guild(ctx)
        channel = guild.get_channel(int(payload["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            raise StepFailedOnDiscord("the dialogue's channel is not in the server")
        roles = [discord.Object(id=int(each)) for each in payload.get("mention_role_ids", ())]
        members = [discord.Object(id=int(each)) for each in payload.get("mention_user_ids", ())]
        mentions = discord.AllowedMentions(
            everyone=False, users=members or False, roles=roles or False
        )
        ids = await _send(
            channel, str(payload["text"]), mentions=mentions, refused="the line could not be posted"
        )
        return StepResult(result={"message_id": ids[-1], "new": ids, "channel_id": channel.id})

    async def describe(_ctx: StepContext) -> str:
        return describing

    return Step(name, StepKind.ACT, post, describe=describe, record=record)


def post_choice_step(
    name: str, view_for: Callable[[StepContext], Awaitable[discord.ui.View]], *, describing: str,
    record: Record | None = None,
) -> Step:
    """The job that posts a line carrying buttons in a dialogue's channel, named *name*.

    The payload is ``channel_id`` and ``text``; *view_for* builds the buttons from the job's
    context as it runs, and they notify nobody. It returns ``{"message_id": <id>}``. *record*,
    where given, is written in the save that marks the post done.
    """

    async def post(ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        guild = await _guild(ctx)
        channel = guild.get_channel(int(payload["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            raise StepFailedOnDiscord("the dialogue's channel is not in the server")
        ids = await _send(
            channel, str(payload["text"]), mentions=discord.AllowedMentions.none(),
            refused="the choice could not be posted", view=await view_for(ctx),
        )
        return StepResult(result={"message_id": ids[-1]})

    async def describe(_ctx: StepContext) -> str:
        return describing

    return Step(name, StepKind.ACT, post, describe=describe, record=record)


@posts_in_a_job
async def _close_choice(channel: discord.TextChannel, message_id: int, text: str) -> None:
    """The one place a picker is closed: the message *message_id* of *channel* edited to *text* with no buttons. A message
    already gone raises `discord.NotFound` untouched, for the queue to complete the job on; any
    other refusal raises `StepFailedOnDiscord`."""
    try:
        await edit_in_owned_channel(
            channel, [message_id], text, mentions=discord.AllowedMentions.none(), view=None
        )
    except discord.NotFound:
        raise
    except discord.HTTPException as error:
        raise StepFailedOnDiscord("the points-configuration choice could not be closed") from error


async def _forget_choice(db: aiosqlite.Connection, ctx: StepContext, _result: StepResult) -> None:
    await db.execute(
        "DELETE FROM config_choices WHERE message_id = ?", (int(ctx.step_payload["message_id"]),)
    )


async def drop_choices_on(db: aiosqlite.Connection, round_id: int) -> None:
    """Delete every `config_choices` row of *round_id* on *db*, committing nothing: the picker
    rows of a submission that is closed or deleted in the save that calls it, so that none
    outlives its channel. Every save that closes or deletes a round's submission, or points it at
    a replacement channel, calls it, but for results' purge, which deletes the rows with the
    submission's itself."""
    await db.execute("DELETE FROM config_choices WHERE round_id = ?", (round_id,))


async def _choice_still_recorded(ctx: StepContext) -> bool:
    """Whether the picker's row stands: one taken down already, by an earlier job, is not edited
    twice."""
    async with get_connection(ctx.db_path) as db:
        row = await (
            await db.execute(
                "SELECT 1 FROM config_choices WHERE message_id = ?",
                (int(ctx.step_payload["message_id"]),),
            )
        ).fetchone()
    return row is not None


def _choice_gone_line(ctx: StepContext) -> str:
    return (
        "RESULTS | points-configuration choice | CHOICE GONE\n"
        f"  channel: <#{ctx.step_payload['channel_id']}>\n"
        "  note: the choice was deleted before it could be closed; nothing is left to close."
    )


def take_down_choice_step() -> Step:
    """The job that closes a points-configuration picker: its message edited to a closing line
    with its buttons taken off, and its `config_choices` row deleted in the save that marks the
    job done.

    The payload is ``channel_id``, ``message_id`` and ``text``, the line the picker is closed
    with. It is due only while the row stands, so no picker is edited twice. A picker or channel
    already gone completes it, the record run; an edit Discord refuses stops the lane.
    """

    async def run(ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        guild = await _guild(ctx)
        channel = guild.get_channel(int(payload["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            return StepResult(result={"gone": True}, lines=(_choice_gone_line(ctx),))
        await _close_choice(channel, int(payload["message_id"]), str(payload["text"]))
        return StepResult(result={"closed": True})

    async def describe(ctx: StepContext) -> str:
        return f"closing a points-configuration choice in <#{ctx.step_payload['channel_id']}>"

    return Step(
        TAKE_DOWN_CHOICE, StepKind.EDIT, run, still_due=_choice_still_recorded,
        describe=describe, gone_line=_choice_gone_line, record=_forget_choice,
    )


def post_prompt_step() -> Step:
    """The job that posts the prompt for one session in a dialogue's channel.

    The payload is ``channel_id``, ``round_id`` and ``session_type``. It returns
    ``{"message_id": <id>}``.
    """

    async def post(ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        guild = await _guild(ctx)
        channel = guild.get_channel(int(payload["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            raise StepFailedOnDiscord("the dialogue's channel is not in the server")
        async with get_connection(ctx.db_path) as db:
            row = await season_service.round_facts_on(db, int(payload["round_id"]))
        if row is None:
            raise LookupError(f"round {payload['round_id']} is not there to prompt for")
        text = session_prompt(
            SessionType(payload["session_type"]),
            is_sprint=row.format is RoundFormat.SPRINT,
        )
        message_id = await _send(
            channel, text, mentions=discord.AllowedMentions.none(),
            refused="the prompt could not be posted",
        )
        return StepResult(result={"message_id": message_id})

    async def describe(_ctx: StepContext) -> str:
        return "posting the prompt for the next session"

    return Step(POST_PROMPT, StepKind.ACT, post, describe=describe)


__all__ = [
    "CREATE_CHANNEL",
    "POST",
    "POST_PROMPT",
    "REPLACE_CHANNEL_KIND",
    "TAKE_DOWN_CHOICE",
    "channel_replacement_request",
    "create_channel_step",
    "drop_choices_on",
    "post_choice_step",
    "post_prompt_step",
    "post_step",
    "session_prompt",
    "take_down_choice_step",
]
