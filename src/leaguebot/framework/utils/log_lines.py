"""The standard lines a refusal, a cancel and a lapse write to the log channel.

Every command, button and form that changes something, or tries to, records every outcome in
the log channel — a success, a refusal or a failure, whoever used it (the core specification's
[COR-LOG-004]). A failure is `report_failure`'s, in
`framework/utils/interaction_errors.py`. This module holds the other two, and the change queue's
lines, so that each standard line is formed in one place:

- **`refuse`** answers the member, seen by them alone, and writes one line:
  "⛔ {what} refused for {member} — {reason}". The line itself is **`record_refusal`**'s, which
  writes it without answering, for a refusal whose reply is not an interaction's: an answer
  typed into the signup wizard is a message, refused by a public reply in the driver's channel.
- **`record_abandoned`** writes the line for a confirmation cancelled or left to lapse:
  "↩️ {what} cancelled by {member}", or "⌛ {what} lapsed unconfirmed (started by {member})".
  A confirmation another command closes is recorded in one line naming both members:
  **`replaced_line`** where a newer one on the same thing took its place, **`closed_line`** where
  a change to what it was drawn from closed it.

**A member is named by their server display name and their mention**, "`Alex` (<@4242>)": the
name for the person reading the channel, the mention for the account it was. A member no longer
on the server is named by mention alone, and a line with nobody recorded as "a member".

A line a module wrote inside a save, which holds no guild to ask, carries the bare mention, and the change's
closing step names it (`name_mentions`).

**Neither ever raises.** Each runs where the command is already ending, and each half is
attempted on its own: a log channel that cannot be written must not cost the member their
answer, nor a reply that cannot be sent cost the league its record. A failure of either is
logged with its traceback.

**Every line goes through `OutputRouter.post_log`**, which divides a record too long for one
message; a reply too long for one is sent in parts through `chunk_message`, never cut off.

It lives apart from `interaction_errors` because it reaches the guild through `league_guild`,
and `league_server`, which defines that, imports `interaction_errors`. The two helpers that name a
member from what an interaction carries, `member_named` and `interaction_member`, live in
`framework/utils/member_names.py` so that `interaction_errors` can use them too; this module imports
them and so still offers them to its callers.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import discord

from leaguebot.framework.models.fault import FaultKind
from leaguebot.framework.models.change import (
    LEAGUE_LANE,
    RESULT_DRAWN,
    RESULT_NOTICES,
    RESULT_PICTURES,
    DrawnKept,
    DrawnNotices,
    NoticeBlock,
    PictureMissed,
    StepFailedOnDiscord,
    TextOutcome,
    drawn_kept,
    reasons_of,
    reasons_told,
)
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.member_names import interaction_member, member_named  # noqa: F401
from leaguebot.utils.messages import (
    CODE_SPAN,
    ROLE_MENTION,
    USER_MENTION,
    chunk_message,
    fits_one_chunk,
)

log = logging.getLogger(__name__)

#: The marks a reply opens with, which the log line's own mark replaces.
_REPLY_MARKS = ("❌", "⛔", "⚠️", "⚠", "ℹ️", "ℹ", "⏳", "⛓", "⏸️", "⏸")


async def name_of_member(bot: Any, member_id: int | None) -> str:
    """The member *member_id*, named as the log channel names them, found on the league's server.

    For a line written without an interaction — a scheduled lapse. A member who has left the
    server, or who cannot be looked up, is named by mention alone, which still names them; nobody
    recorded is "a member". Never raises, because a line to the log channel must not fail the work
    it records.
    """
    if member_id is None:
        return "a member"
    member = None
    try:
        guild = await league_guild(bot)
        member = guild.get_member(int(member_id)) if guild is not None else None
    except Exception:  # noqa: BLE001 — the mention alone still names them
        log.warning("could not look up member %s on the league's server", member_id, exc_info=True)
    return member_named(getattr(member, "display_name", None), int(member_id))


_USER_MENTION = re.compile(r"<@!?(\d+)>")


async def name_mentions(bot: Any, text: str) -> str:
    """*text* with every user mention in it named as the log channel names a member.

    For a line a module wrote inside a save, which holds no guild to ask: it writes the mention and
    the change's closing step, which has the bot, names it, "`Alex` (<@4242>)" (`name_of_member`). A
    member no longer on the server stays a mention alone. Never raises, as `name_of_member` does not.
    """
    ids = sorted({int(found) for found in _USER_MENTION.findall(text)})
    names = {str(each): await name_of_member(bot, each) for each in ids}
    return _USER_MENTION.sub(lambda found: names[str(int(found[1]))], text)


_MENTION = re.compile(r"<@[!&]?\d+>")


def bare_mentions(text: str) -> str:
    """*text* with every code span that is nothing but a user or role mention left bare.

    A reply quotes a mention in code, as typed; a log line carries it bare, for the log writer to
    put in code. A span that holds more than a mention is kept, a name in code among them: a
    member may be nicknamed `a<@123>b`. The spans are paired left to right, so a mention standing
    bare between two spans is never taken for one.
    """
    return CODE_SPAN.sub(lambda span: span[2] if _MENTION.fullmatch(span[2]) else span[0], text)


def reply_reason(reply: str) -> str:
    """The reply's first line, without the mark it opens with and with a mention it quotes in code
    left bare for the log writer to put in code: a refusal's line gives it as its reason.

    `refuse` takes it by default, and so does the change queue where it refuses a change when it
    runs.
    """
    lines = reply.strip().splitlines()
    first = lines[0].strip() if lines else ""
    for mark in _REPLY_MARKS:
        if first.startswith(mark):
            return bare_mentions(first[len(mark):].lstrip("️").strip())
    return bare_mentions(first)


def reply_reasons(reply: str) -> str:
    """Every line of a multi-line *reply* as its reason, `; ` between them: a refusal that names
    more than one thing (`/bot init`'s two unusable channels, one to a line) is recorded whole,
    where `reply_reason` gives only the first line."""
    return "; ".join(reply_reason(line) for line in reply.splitlines() if line.strip())


async def _named(bot: Any, member: int | discord.abc.User | None) -> str:
    """*member* named as the log channel names them: a member object by the display name it
    carries, an id (or an object with no name) found on the league's server, nobody as "a member"."""
    if member is None or isinstance(member, int):
        return await name_of_member(bot, member)
    if isinstance(getattr(member, "display_name", None), str):
        return member_named(member.display_name, member.id)
    return await name_of_member(bot, member.id)


def refusal_line(named: str, what: str, reason: str, *, detail: str | None = None) -> str:
    """The log channel's line for *what* refused for *named*, because of *reason*.

    *detail*, where given, is written beneath the line on a line of its own: what the reason
    leaves out, for the log channel and not the member's reply.

    The one place a refusal's line is formed: `record_refusal` writes it, and so does the change
    queue where it refuses a change when it runs.
    """
    line = f"⛔ {what} refused for {named} — {reason}"
    return f"{line}\n{detail}" if detail else line


class _Lane:
    """How a line names the lane a change runs on: "the queue" for the league's, and "the turns in
    <#channel>" for a conversation's, with the verbs that follow it in the plural."""

    def __init__(self, lane: str) -> None:
        if lane.startswith("channel:"):
            self.the, self.is_, self.runs, self.stays = (
                f"the turns in <#{lane.split(':', 1)[1]}>", "are", "run", "stay",
            )
        else:
            self.the, self.is_, self.runs, self.stays = "the queue", "is", "runs", "stays"

    @property
    def The(self) -> str:  # noqa: N802 — the same words, capitalised
        return self.the[:1].upper() + self.the[1:]


def lane_name(lane: str) -> str:
    """How a reply names *lane* to a league admin: "the queue" for the league's, "the turns in
    <#channel>" for a conversation's. Never the lane's raw key."""
    return _Lane(lane).the


def _next_try(kind: FaultKind | None, tried_again: bool) -> str:
    """What a stop notice says the bot does next at a job whose last failure was of *kind*,
    *tried_again* being whether a try of the bot's own is still to come (`Tries.next_try`)."""
    if kind is FaultKind.BOT_FAULT:
        if tried_again:
            return ("The bot tries again once more, one minute after the first failure, and after "
                    "that only when it restarts")
        return "The bot tries again only when it restarts"
    if tried_again:
        return "The bot tries again one minute after the first failure and then every five minutes"
    return "The bot makes no further try of its own"


def _cannot_be_discarded(follows_without: str) -> str:
    """What is said of a job that can't be discarded, *follows_without* being what would follow
    without it, empty where that could not be read [COR-QUE-087]."""
    if not follows_without:
        return "This job can't be discarded."
    return f"This job can't be discarded: without it {follows_without}."


def stop_line(
    job_id: int, job: str, request: str, asker: str, fault: str, lane: str = LEAGUE_LANE,
    *, kind: FaultKind | None, tried_again: bool, follows_without: str | None = None,
    admins: int | None = None, discard_warning: str | None = None,
) -> str:
    """The log channel's line for the queue stopping at job *job_id*, *job* being what it does,
    *request* the change it belongs to, *asker* who asked and *fault* the kind of fault and what
    follows it (`stop_fault`). It says what the bot does next, from the *kind* of the failure and
    whether it is *tried_again*. Where the job can't be discarded, *follows_without* is what would
    follow without it, and no Discard is offered; else it is None, and *discard_warning*, where the
    job has one (`Step.discard_warning`), is said after the Discard.

    *lane* is the lane it stopped: "The queue" for the league's, "The turns in <#channel>" for a
    conversation's. *admins*, where given, is the league admins' role, mentioned on a line of its
    own after the line, so that they are notified (the notice's caller says when).

    The change queue's line, formed here with the others.
    """
    who = _Lane(lane)
    line = (
        f"❌ {who.The} {who.is_} stopped at job #{job_id}: {job} for {request} ({asker}) failed "
        f"({fault}). {_next_try(kind, tried_again)}; a league manager or admin may press Retry at "
        f"any time"
    )
    if follows_without is not None:
        line = f"{line}. {_cannot_be_discarded(follows_without)}"
    else:
        line = f"{line}, and a league admin may press Discard to drop it."
        if discard_warning:
            line = f"{line} {discard_warning}"
    return line if admins is None else f"{line}\n<@&{admins}>"


@dataclass(frozen=True)
class StuckJob:
    """A stuck job as its notice names it: its *number*, what it does (*job*), the *request* it
    belongs to, who asked (*asker*), the kind of *fault* and what puts it right (*fix*)."""

    number: int
    job: str
    request: str
    asker: str
    fault: str
    fix: str | None = None


#: The rule the router writes beneath every line of the log channel.
LOG_LINE_RULE = "\n" + "\u2015" * 36


def _listed(names: Sequence[str], most: int, between: str = ", ") -> str:
    """The first *most* of *names* in a row, the rest counted."""
    rest = len(names) - most
    listed = between.join(names[:most])
    return listed if rest <= 0 else f"{listed}{between}and {rest} more"


def _fitting(write: Callable[[int], str], most: int) -> str:
    """The notice *write* gives, naming as many of *most* entries of each of its lists as keeps it
    within one message, and at least one. A notice is brought up to date by editing its one
    message, which Discord refuses past its limit, so a longer one could never be.

    What the router adds is counted in: the rule beneath, and the code marks about each mention."""
    named = max(most, 1)
    while True:
        line = write(named)
        added = " " * (len(LOG_LINE_RULE) + 2 * line.count("<@"))
        if named == 1 or fits_one_chunk(line + added):
            return line
        named -= 1


def _fixes(stuck: Sequence[StuckJob]) -> str:
    """The sentence saying what puts *stuck* right, each thing once; empty where nothing is for
    the league to do."""
    fixes = list(dict.fromkeys(each.fix for each in stuck if each.fix))
    return f" To fix it: {'; '.join(fixes)}." if fixes else ""


def stuck_job_line(
    stuck: StuckJob, *, holds_up: bool, waiting: Sequence[str], kind: FaultKind | None,
    tried_again: bool, follows_without: str | None = None, admins: int | None = None,
    edit: bool = False,
) -> str:
    """The notice of a stuck post, save or piece of work on Discord: what is wrong, what fixes it,
    what is *waiting* behind it and what the bot does next [COR-QUE-072]. *holds_up* is a post that
    holds back the later posts of its queue. Where the job can't be discarded, *follows_without* is
    what would follow without it and no Discard is offered [COR-QUE-087]. An *edit* offers no
    Discard either, and nothing is said of one. *admins*, where given, is the league admins' role,
    mentioned on a line of its own."""

    def write(most: int) -> str:
        held = " and holds up its queue" if holds_up else ""
        line = (
            f"❌ Job #{stuck.number} is stuck{held}: {stuck.job} for {stuck.request} "
            f"({stuck.asker}) failed ({stuck.fault}).{_fixes([stuck])}"
        )
        if waiting:
            line += f" Waiting {'behind' if holds_up else 'for'} it: {_listed(waiting, most)}."
        line += (
            f" {_next_try(kind, tried_again)}; a league manager or admin may press Retry at any "
            f"time"
        )
        if edit:
            line += "."
        elif follows_without is not None:
            line = f"{line}. {_cannot_be_discarded(follows_without)}"
        else:
            line = f"{line}, and a league admin may press Discard to drop it."
        return line if admins is None else f"{line}\n<@&{admins}>"

    return _fitting(write, len(waiting))


def stuck_edits_line(
    channel_id: int, stuck: Sequence[StuckJob], *, waiting: Sequence[str], kind: FaultKind | None,
    tried_again: bool, admins: int | None = None,
) -> str:
    """The one notice of the failed edits of the channel *channel_id*, naming each by its job's
    number. It offers no Discard."""

    def write(most: int) -> str:
        which = "An edit" if len(stuck) == 1 else "Edits"
        are = "is" if len(stuck) == 1 else "are"
        named = _listed([
            f"job #{each.number}, {each.job} for {each.request} ({each.asker}), "
            f"failed ({each.fault})"
            for each in stuck
        ], most, "; ")
        line = f"❌ {which} in <#{channel_id}> {are} stuck: {named}.{_fixes(stuck)}"
        if waiting:
            them = "it" if len(stuck) == 1 else "them"
            line += f" Waiting for {them}: {_listed(waiting, most)}."
        line += (
            f" {_next_try(kind, tried_again)}; a league manager or admin may press Retry at any "
            f"time."
        )
        return line if admins is None else f"{line}\n<@&{admins}>"

    return _fitting(write, max(len(stuck), len(waiting)))


#: What a stop says became of a text sent in a picture's place, by what became of it.
_TEXT_BECAME = {
    TextOutcome.SENT: "and the text sent in its place could not be recorded",
    TextOutcome.REFUSED: "and the text sent in its place was refused too",
    TextOutcome.UNCONFIRMED: "and Discord did not confirm the text sent in its place",
}


def _picture_clause(picture: PictureMissed, named: str) -> str:
    """What a stop says of *picture*, never posted, calling it *named*."""
    if picture.why is not None:
        said = f"{named} could not be drawn ({picture.why})"
    elif picture.text is TextOutcome.NEXT:
        return f"it was posting {named}, and a further try posts the text instead"
    elif picture.text is TextOutcome.REDRAWN:
        return f"it was posting {named}, and a further try draws it again"
    else:
        said = f"Discord did not take {named}"
    became = _TEXT_BECAME.get(picture.text)
    return said if became is None else f"{said}, {became}"


def stop_fault(
    kind: str, missed: Sequence[PictureMissed] = (), notice: str | None = None
) -> str:
    """The fault a stop notice, and the line of a Retry that fails, name in their brackets: the
    *kind* of fault, then what the job's post says of each picture in *missed*, then the job's own
    clause *notice* [COR-QUE-089].

    A picture is "the picture", or by its label where the job missed several, so that two
    standings pictures are told apart by their championship. After a *kind* that is a sentence of
    its own (a reason ending in a full stop, such as one telling the reader to press Retry) each
    clause follows as a sentence too; after any other each follows a semicolon.
    """
    clauses = [
        _picture_clause(each, "the picture" if len(missed) == 1 else f"the {each.label} picture")
        for each in missed
    ]
    if notice is not None:
        clauses.append(notice)
    if kind.endswith("."):
        return " ".join((kind, *(f"{each[:1].upper()}{each[1:]}." for each in clauses)))
    return "; ".join((kind, *clauses))


def held_behind_text(job_id: int, lane: str = LEAGUE_LANE, *, overtaking: bool = False) -> str:
    """What a member's acknowledgement adds where *lane* is stopped at job *job_id*: their request
    runs once that job is cleared, or, where *overtaking* (a setting a league repairs itself with,
    `ChangeType.overtakes_a_stop`), that it runs past the stop instead, which stays as it was. A
    sentence for the end of the acknowledgement, not a log line."""
    who = _Lane(lane)
    if overtaking:
        return (
            f"{who.The} {who.is_} stopped at job #{job_id}, so this request runs at once, past "
            f"the stop; that job stays stopped."
        )
    return (
        f"{who.The} {who.is_} stopped at job #{job_id}, so this request runs once that job is "
        f"cleared."
    )


def went_through_line(
    job_id: int, job: str, lane: str = LEAGUE_LANE, *, holds_up: bool | None = None
) -> str:
    """The log channel's line for a stuck job *job_id* going through, on a try or a Retry.

    *holds_up* is whether a post, a save or work on Discord holds back its queue: where it does,
    its queue runs on, and where it holds nothing, no queue is named. None is a change with steps,
    whose stop is its *lane*'s, which runs on."""
    line = f"✅ Job #{job_id} ({job}) went through."
    if holds_up is None:
        return f"{line} {_Lane(lane).The} {_Lane(lane).runs} on."
    return f"{line} Its queue runs on." if holds_up else line


def cleared_line(
    job_id: int, job: str, why: str, lane: str = LEAGUE_LANE, *, holds_up: bool | None = None
) -> str:
    """The log channel's line for a stuck job *job_id* clearing without going through, *why*
    saying how: it was no longer due and was dropped, or its request was refused at its check.
    *holds_up* and *lane* name the queue as `went_through_line` does."""
    if holds_up is None:
        who = _Lane(lane)
        return (f"ℹ️ Job #{job_id} ({job}) no longer stops {who.the}: {why}. {who.The} {who.runs} "
                f"on.")
    if holds_up:
        return f"ℹ️ Job #{job_id} ({job}) no longer stops its queue: {why}. Its queue runs on."
    return f"ℹ️ Job #{job_id} ({job}) is no longer stuck: {why}."


def conversation_ended_line(job_id: int, job: str) -> str:
    """The log channel's line for job *job_id*, a turn of a conversation, found no longer due
    because the league ended the conversation: it was dropped."""
    return (
        f"ℹ️ Job #{job_id} ({job}) is no longer due: its conversation was ended, so it was "
        f"dropped."
    )


def retried_line(named: str, job_id: int, job: str, request: str) -> str:
    """The log channel's line for *named* pressing Retry on job *job_id*, *job* being what it
    does and *request* the change it belongs to."""
    return f"{named} | Retry job #{job_id} | Retried\n  {job} for {request}"


def retry_failed_line(
    named: str, job_id: int, job: str, fault: str, lane: str = LEAGUE_LANE,
    *, follows_without: str | None = None, holds_up: bool | None = None,
) -> str:
    """The log channel's line for the try *named* asked of job *job_id* failing, *fault* being the
    kind of fault and what follows it (`stop_fault`): the job stays stuck, on the schedule it was
    on. *holds_up* and *lane* name the queue as `went_through_line` does. Where the job can't be
    discarded, *follows_without* is what would follow without it, and the line says so, offering
    Retry alone [COR-QUE-087]."""
    if holds_up is None:
        who = _Lane(lane)
        stays = f"{who.The} {who.stays} stopped."
    else:
        stays = "Its queue stays stopped." if holds_up else "It stays stuck."
    line = f"❌ Retry of job #{job_id} ({job}) by {named} failed ({fault}). {stays}"
    if follows_without is None:
        return line
    return (f"{line} {_cannot_be_discarded(follows_without)} Fix what stopped it and press "
            f"Retry.")


def discarded_line(
    named: str, job_id: int, job: str, request: str, standing: Sequence[str] = (),
    by_hand: str | None = None, may_stand_in: str | None = None,
) -> str:
    """The log channel's line for *named*, a league admin, discarding job *job_id*, *job* being
    what it does and *request* the change it belongs to: what was not done is beneath it, and
    then a link to each message of *standing*, those the job's post left standing, and what is
    left to do *by_hand*, where there is anything; and the channel the post *may_stand_in*
    unrecorded, where the bot did not learn whether Discord took it. Words naming a member or a role are set as code,
    so that they name without notifying and read as written."""
    line = f"{named} | Discard job #{job_id} | Discarded\n  not done: {job} for {request}"
    if standing:
        line += f"\n  left standing, to delete by hand: {', '.join(standing)}"
    if may_stand_in:
        line += (f"\n  may stand in {may_stand_in}, as the bot did not learn whether Discord took "
                 f"it: delete it by hand if it is there")
    if by_hand:
        mentions = re.search(f"{USER_MENTION}|{ROLE_MENTION}", by_hand)
        said = f"`{by_hand}`" if mentions and "`" not in by_hand else by_hand
        line += f"\n  to do by hand: {said}"
    return line


async def record_refusal(
    bot: Any,
    member: int | discord.abc.User | None,
    *,
    what: str,
    reason: str,
    detail: str | None = None,
) -> None:
    """Record that *what* was refused for *member*, because of *reason*, without answering anyone.
    *detail*, where given, goes beneath the line (`refusal_line`).

    `refuse` writes its own through here, the line being formed by `refusal_line`. For a
    refusal whose reply is not an interaction's, and so has no `refuse`; *member* is named as
    `record_abandoned` names its own. Never raises: the refusal is already answered, and a record
    that fails is logged on the host, never answered a second time, because a line to the log
    channel must not fail the work it records.
    """
    try:
        named = await _named(bot, member)
        await bot.output_router.post_log(refusal_line(named, what, reason, detail=detail))
    except Exception:  # noqa: BLE001 — the refusal has already been answered
        log.warning("could not record in the log channel that %s was refused", what, exc_info=True)


async def refuse(
    interaction: discord.Interaction,
    reply: str,
    *,
    what: str,
    reason: str | None = None,
    detail: str | None = None,
) -> None:
    """Answer the member with *reply*, seen by them alone, and record the refusal of *what*.

    *what* names what was refused as the log channel should read it — `describe`'s name of the
    command, or that name with its context ("`/round amend` of round 3"). *reason* is the line's
    detail; it defaults to the reply's first line, and a refusal whose reply is a list (the bad
    lines of a paste) passes the list, joined on new lines. *detail* is written beneath the line,
    apart from the reply.

    The reply goes by `followup.send` once the interaction is answered or deferred, and by
    `response.send_message` otherwise, in as many parts as it needs. Never raises.
    """
    user_id = getattr(interaction.user, "id", None)
    try:
        for part in chunk_message(reply):
            if interaction.response.is_done():
                await interaction.followup.send(part, ephemeral=True)
            else:
                await interaction.response.send_message(part, ephemeral=True)
    except Exception:  # noqa: BLE001 — the refusal is still recorded
        log.warning("could not tell user %s that %s was refused", user_id, what, exc_info=True)

    bot = getattr(interaction, "client", None)
    if getattr(bot, "output_router", None) is None:
        return
    beneath = {"detail": detail} if detail else {}
    await record_refusal(
        bot,
        interaction.user,
        what=what,
        reason=reason if reason is not None else reply_reason(reply),
        **beneath,
    )


def abandoned_line(named: str, what: str, *, lapsed: bool, detail: str | None = None) -> str:
    """The log channel's line for *what* cancelled by *named*, or lapsed unconfirmed having been
    started by them, with *detail* beneath it (`record_abandoned` writes it)."""
    line = (
        f"⌛ {what} lapsed unconfirmed (started by {named})"
        if lapsed
        else f"↩️ {what} cancelled by {named}"
    )
    if detail:
        line += "".join(f"\n  {text}" for text in detail.splitlines())
    return line


def replaced_line(named: str, what: str, *, by: str) -> str:
    """The log channel's line for the confirmation of *what*, opened by *named*, replaced by a
    newer one on the same thing that *by* opened."""
    return (
        f"↪️ {what} started by {named} was replaced by a newer one from {by}\n"
        "  Nothing was done from the older one."
    )


def closed_line(named: str, what: str, *, by: str, because: str, detail: str) -> str:
    """The log channel's line for the confirmation of *what*, opened by *named*, closed by
    *because*, the command *by* ran, with *detail* beneath it."""
    line = f"↪️ {what} started by {named} was closed by {because} from {by}"
    return line + "".join(f"\n  {text}" for text in detail.splitlines())


#: What a setting's line says for a value it never held.
NOT_SET = "not set"


def replaced(value: str, was: str) -> str:
    """A setting's *value*, followed by the value it replaced: "off (was on)".

    The core specification's [COR-LOG-008] asks every line that sets something to
    give the value it replaced, in the words it gives the new one. Every such line forms the
    parenthesis here, so that it reads the same wherever it is written; *was* is `NOT_SET` for a
    value never held. A setting found already holding the value asked for gives *value* alone and
    does not call this.
    """
    return f"{value} (was {was})"


def buttons_not_removed_line(named: str, what: str) -> str:
    """The log channel's line for the confirmation of *what*, opened by *named*, whose buttons
    Discord would not let the bot remove: the outcome stands, and a press of one is refused."""
    return (
        f"{named} | {what} | ⚠️ The confirmation's buttons could not be removed; "
        "a press of one is refused."
    )


def notices_block(drawn: str | None, body: Iterable[str]) -> str:
    """The block a picture's render notices are reported in, wherever they are: "Image render
    notices — *drawn*:" ("Image render notices:" where nothing names what was drawn), then *body*,
    the notices as image hands them back, already grouped by kind."""
    heading = f"Image render notices — {drawn}:" if drawn else "Image render notices:"
    return "\n".join([heading, *body])


def drawn_notices_line(named: str, what: str, drawn: str, body: Iterable[str]) -> str:
    """The line of a job that drew a picture which came back with render notices: the member and
    the change it ran for, as every job line opens, then the `notices_block` for *drawn*, what
    was drawn ("lineup — Pro"), over *body*, the grouped notices. The notices are one line of the
    job, so they reach the log channel once, in one message, never as a second unheaded block."""
    return f"{named} | {what} | " + notices_block(drawn, body)


def job_notice_lines(named: str, what: str, lines: Iterable[str]) -> tuple[str, ...]:
    """A job's *lines*, each opened once with *named* and *what*, the member and the change the job
    ran for, as every line of the log opens (the core specification's "The record of what
    changed"): a notice block the drawing marked (`NoticeBlock`), a line saying why a picture was
    not drawn, every line the job hands back. A line already starting with exactly that opening
    (the verdict's fallback line, opened where it is formed) is left as it is, so opening a job's
    lines twice changes nothing. The change is named as the job names it, a command with its code
    marks ("`/season complete`"). An `/images test` preview, which runs in no job, opens the one
    message holding its notices through it too.

    Two designs were rejected. Marking each line at its origin, as `NoticeBlock` marks a block,
    loses the mark wherever a line is rebuilt, and the framework may not import the modules whose
    drawings form the lines. Opening every line unconditionally under a rule that no caller passes
    a line already opened is a contract nothing enforces, and breaking it writes the opening twice.
    Comparing each line's start with the exact opening needs neither."""
    opening = f"{named} | {what} | "
    return tuple(line if line.startswith(opening) else opening + line for line in lines)


_NOTICES_HEADING = "Image render notices"


def notice_pictures(lines: Iterable[str], *, default: str) -> tuple[DrawnNotices, ...]:
    """The picture each notice block among *lines* (`NoticeBlock`) reports, as a reply lists it: the
    label its heading names ("Image render notices — <label>:", *default* where it names none) and
    the grouped notices beneath. The inverse of `notices_block`."""
    found: list[DrawnNotices] = []
    for line in lines:
        if not isinstance(line, NoticeBlock):
            continue
        heading, *body = str(line).split("\n")
        label = heading.removeprefix(_NOTICES_HEADING).removeprefix(" — ").removesuffix(":")
        found.append(DrawnNotices(label or default, tuple(body)))
    return tuple(found)


def text_outcome_of(error: BaseException) -> TextOutcome:
    """What became of a text whose send failed with *error*: refused by Discord, or else not
    confirmed, the connection having dropped or Discord not having answered."""
    if isinstance(error, discord.HTTPException):
        return TextOutcome.REFUSED
    return TextOutcome.UNCONFIRMED


@dataclass(frozen=True)
class PictureLines:
    """The lines a job that drew pictures hands back (`framed_picture_lines`): *lines*, the
    pictures' notices among them framed and joined in one line; *pictures*, each picture's label
    and notices, for the change's reply; *linked*, the index in *lines* of the line holding
    them, None where no picture had a notice; and *missed*, the pictures never posted."""

    lines: tuple[str, ...]
    pictures: tuple[DrawnNotices, ...] = ()
    linked: int | None = None
    missed: tuple[PictureMissed, ...] = ()

    def plus(self, *lines: str) -> "PictureLines":
        """These lines with *lines* after them, all else as it was."""
        return replace(self, lines=self.lines + tuple(lines))

    def line_ending(self, words: str) -> int | None:
        """The index of the line that ends with *words*, which were opened as a job's lines are
        (`job_notice_lines`), None where none does."""
        return next((n for n, line in enumerate(self.lines) if line.endswith(words)), None)

    def missing(self, picture: PictureMissed) -> "PictureLines":
        """These with *picture*, never posted, after those already missed."""
        return replace(self, missed=(*self.missed, picture))

    def missing_from(
        self, pictures: Iterable[PictureMissed], lines: Sequence[str]
    ) -> "PictureLines":
        """These with *pictures* added (`missing`), each naming its line by its index in *lines*,
        as they were handed to be framed."""
        found = self
        for each in pictures:
            line = None if each.line is None else found.line_ending(lines[each.line])
            found = found.missing(replace(each, line=line))
        return found

    def text_now(self, text: TextOutcome) -> "PictureLines":
        """These with *text* as what has become of the text standing in for each picture never
        posted."""
        return replace(self, missed=tuple(replace(each, text=text) for each in self.missed))

    def text_failed(self, error: BaseException) -> "PictureLines":
        """These where sending the text failed with *error* (`text_outcome_of`)."""
        return self.text_now(text_outcome_of(error))

    def result(self) -> dict[str, Any]:
        """What the job puts on its result for the reply to list its pictures (`RESULT_PICTURES`):
        nothing where no picture had a notice."""
        if not self.pictures:
            return {}
        return {
            RESULT_PICTURES: [
                {RESULT_DRAWN: each.label, RESULT_NOTICES: list(each.notices)}
                for each in self.pictures
            ]
        }

    def drawn(self) -> DrawnKept:
        """These as the queue keeps what a job's pictures said (`StepResult.drawn`)."""
        return DrawnKept(
            self.lines, pictures=self.pictures, linked=self.linked, missed=self.missed
        )

    def carried_by(self, stop: StepFailedOnDiscord) -> StepFailedOnDiscord:
        """*stop*, keeping all of these on the stop it saves, for the try that
        posts to hand back (`StepFailedOnDiscord.carrying`)."""
        return self.drawn().carried_by(stop)


def unposted_picture_lines(
    named: str, what: str, kept: dict[str, Any] | None
) -> PictureLines:
    """What the log is still owed of the pictures of a job that will post nothing more, from what
    it *kept*: each line, but for those on a picture never posted (`PictureMissed.line`), which
    this says nothing was posted in place of, and why each was not drawn where nothing has told it
    (`reasons_told`), in a line opened with *named* and *what* as the job's lines are."""
    earlier = drawn_kept(kept)
    left_out = {each.line for each in earlier.missed if each.line is not None}
    linked = earlier.linked
    if linked is not None:
        linked -= sum(1 for index in left_out if index < linked)
    lines = tuple(line for index, line in enumerate(earlier.lines) if index not in left_out)
    told = reasons_told(kept)
    untold = tuple(
        f"The {label} picture could not be drawn ({why})"
        for label, why in dict.fromkeys(reasons_of(kept)) if (label, why) not in told
    )
    return PictureLines(
        lines + job_notice_lines(named, what, untold), earlier.pictures, linked
    )


def framed_picture_lines(
    named: str,
    what: str,
    lines: Iterable[str],
    *,
    kept: dict[str, Any] | None = None,
    label: str,
) -> PictureLines:
    """What a job that drew pictures writes: the lines an earlier try of it *kept* on its stop, then
    *lines*, those of this try, each opened once with *named* and *what* (`job_notice_lines`), and
    the notice blocks the drawing marked (`NoticeBlock`) joined in a single line, so that all the
    job's notices reach the log in one message, which the reply links to once. A picture
    drawn on an earlier try keeps its own pictures and link; *label* names a block that names no
    picture. Frame the blocks here, before `StepFailedOnDiscord.carrying` keeps them, because the
    mark is lost with the saved result."""
    earlier = drawn_kept(kept)
    new = tuple(lines)
    pictures = earlier.pictures + notice_pictures(new, default=label)
    framed = job_notice_lines(named, what, new)
    blocks = [line for line, each in zip(framed, new) if isinstance(each, NoticeBlock)]
    if blocks:
        first = next(n for n, each in enumerate(new) if isinstance(each, NoticeBlock))
        others = [line for line, each in zip(framed, new) if not isinstance(each, NoticeBlock)]
        framed = (*others[:first], "\n".join(blocks), *others[first:])
    linked = earlier.linked
    if linked is None and blocks:
        linked = len(earlier.lines) + first
    return PictureLines(earlier.lines + tuple(framed), pictures, linked, earlier.missed)


def log_link(url: str) -> str:
    """The words a reply uses to point the member at the log message holding what it summarises,
    "([see them in the log](url))": the one wording for every reply that does, so a manager meets
    it the same wherever a picture was drawn."""
    return f"([see them in the log]({url}))"


def drawn_notices_section(groups: Iterable[DrawnNotices]) -> str:
    """The section a reply ends with for the pictures its work drew with render notices: the
    heading "⚠️ **Image notices**", then each picture under its label, with the `log_link` to the
    log message holding them where there is one, and its grouped notices beneath. A picture's label
    may carry bold of its own (the log line bolds the division's name in it); the section bolds the
    whole label, and a bold inside one would end it early and leave stray asterisks, so the label
    is flattened first and the log line is left as it was. "" where *groups* is empty, so a caller
    adds it and its separating blank line only when there is something to say
    ([IMG-PST-025]: a command's output carries the notices of what it drew). No line is indented:
    Discord would draw an indented label inside the list of the picture before it."""
    lines: list[str] = []
    for group in groups:
        label = group.label.replace("**", "")
        lines.append(f"**{label}**" + (f" {log_link(group.link)}" if group.link else ""))
        lines.extend(group.notices)
    return "\n".join(["⚠️ **Image notices**", *lines]) if lines else ""


async def record_abandoned(
    bot: Any,
    member: int | discord.abc.User | None,
    *,
    what: str,
    lapsed: bool,
    detail: str | None = None,
) -> None:
    """Record that *what* was cancelled by *member*, or lapsed unconfirmed, having been started
    by them.

    *member* is the member who pressed or started it: the interaction's own member where there
    is one, named by the display name it carries, or their id — a scheduled lapse has only
    that — found on the league's server (`name_of_member`). *detail*, where given, goes beneath
    the line: what became of it and what to do next. Never raises.
    """
    try:
        named = await _named(bot, member)
        line = abandoned_line(named, what, lapsed=lapsed, detail=detail)
        await bot.output_router.post_log(line)
    except Exception:  # noqa: BLE001 — the confirmation has already ended
        log.warning("could not record in the log channel that %s ended", what, exc_info=True)


def posted_as_text_line(called: str, reasons: Sequence[str]) -> str:
    """The log channel's line for the post *called* going up as text, its picture not posted for
    *reasons*."""
    why = "; ".join(reason.rstrip(".") for reason in reasons)
    return f"⚠️ The picture of {called} was not posted, so it went up as text: {why}."


def picture_notices_line(named: str, what: str, notices: Sequence[str]) -> str:
    """The one line of a job whose picture was drawn with *notices*, each a `NoticeBlock`: opened
    with *named* and *what*, as every job's is (`job_notice_lines`) [IMG-PST-022]."""
    return "\n".join(job_notice_lines(named, what, notices))


def second_copy_line(called: str, channel: str) -> str:
    """The log channel's line where the bot stopped while posting *called*, was gone too long for
    Discord to know the message again, and posted it in the same channel: it may stand twice in
    *channel*."""
    return (
        f"⚠️ The bot stopped while it was posting {called}, so a second copy may stand in "
        f"{channel}: delete it by hand if there is one."
    )


def unknown_post_line(called: str, channel: str) -> str:
    """The log channel's line where the bot, not knowing whether Discord took *called*, ends its
    job without having got the message back: it may stand in *channel* unrecorded."""
    return (
        f"⚠️ The bot did not learn whether Discord took {called}, so it may stand in {channel} "
        f"with no record of it: delete it by hand if it is there."
    )


def earlier_try_line(called: str, channel: str) -> str:
    """The log channel's line where the bot, not knowing whether Discord took an earlier try of
    *called*, has since posted it in the same channel: a second copy, or part of one, may stand in
    *channel*."""
    return (
        f"⚠️ The bot did not learn whether Discord took an earlier try of {called}, which is now "
        f"up, so a second copy, or part of one, may stand in {channel}: delete it by hand if there "
        f"is one."
    )


def unworked_post_line(called: str) -> str:
    """The log channel's line where a bug stopped the bot working out what *called* should show."""
    return (
        f"⚠️ A fault of the bot's own stopped it working out {called}, so what is up stays as it "
        f"is. The host's log has the details."
    )


def deleted_by_hand_line(called: str, *, rest_up: bool = False) -> str:
    """The log channel's line for the post *called*, found deleted by somebody else; *rest_up*
    where other messages of it still stand."""
    if rest_up:
        return (
            f"⚠️ Somebody deleted part of {called}. The rest stays up, and nothing is put back "
            "until something on it changes."
        )
    return f"⚠️ Somebody deleted {called}, so it stays down until something on it changes."
