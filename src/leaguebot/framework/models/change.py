"""The plain data of the change queue: no Discord and no database.

`docs/design/architecture.md`, "How a change is carried out", designs the queue. This module holds
the types a change type's steps are written in, which is why they live in a model: another module's
step code imports them from the framework, and the framework's queue
(`framework/services/queue/change_queue.py`) reads them.

A change is a row of `queued_changes` and its steps are the rows of `queued_change_steps`;
`ChangeState` and `ChangeOrigin` are the closed lists of the `CHECK` constraints on the first, tied
to them by `tests/core/test_schema_rules.py`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ChangeState(str, Enum):
    """Where a change stands. It runs QUEUED, RUNNING, DONE, or ends REFUSED, DROPPED or
    DISCARDED. A job that fails stops the queue without changing its change's state."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    REFUSED = "REFUSED"
    DROPPED = "DROPPED"
    DISCARDED = "DISCARDED"


#: The lane of the league's changes, the queue as a league knows it. A conversation's lane is
#: `"channel:<id>"`, keyed by the channel it is held in.
LEAGUE_LANE = "league"

#: Lanes the dispatcher starts a worker for whatever else is running: the league's own changes.
ALWAYS_RUN_LANES = (LEAGUE_LANE,)


class ChangeOrigin(str, Enum):
    """Who asked: a member, through a command, button or form, or the bot itself."""

    MEMBER = "MEMBER"
    BOT = "BOT"


class WorkKind(str, Enum):
    """What kind of job a row of `queued_changes` is, which says how the queue carries it out."""

    #: Checks again and saves, in one transaction.
    SAVE = "SAVE"
    #: Puts a post right.
    POST = "POST"
    #: Gives or takes a role, or makes, locks or deletes a channel.
    DISCORD = "DISCORD"
    #: A change with its chain of steps. Deleted in slice 8 of #1206.
    STEPS = "STEPS"


@dataclass(frozen=True)
class JobColumns:
    """What a row of `queued_changes` holds of the job it is; the defaults are a change with its
    chain of steps. *name* is the job's own name, *holds_up* whether anything waits behind it,
    *due_at*, *place* and *part* a post's order, and *waits_for* the names of the jobs it waits for.
    *needed_by* is the id of the save this work on Discord is done for, None for every other row.
    *about* is what a post is about and *called* what the lines call it, None for every other row.
    The framework reads no meaning into a name [ARC-LAY-006]."""

    work: WorkKind = WorkKind.STEPS
    name: str | None = None
    holds_up: bool = True
    due_at: str | None = None
    place: int = 0
    part: int = 0
    waits_for: tuple[str, ...] = ()
    needed_by: int | None = None
    about: str | None = None
    called: str | None = None


class StepKind(str, Enum):
    """What a step does, which fixes how the worker runs it and how it treats a failure.

    SAVE: the worker opens the save and hands the step its connection. The step writes on it and
    never commits; its mark, audits and lines go in the same save.
    ACT: Discord or legacy work, run with no connection open and marked in a save after it.
    DELETE, EDIT: Discord work for which `NotFound` completes the step, a message already gone.
    """

    SAVE = "SAVE"
    ACT = "ACT"
    DELETE = "DELETE"
    EDIT = "EDIT"


class VerdictKind(str, Enum):
    GO = "GO"
    REFUSE = "REFUSE"
    NOT_DUE = "NOT_DUE"


@dataclass(frozen=True)
class Verdict:
    """What a change type's check finds, as the queue reads it.

    `go()`: carry on. `refuse(reply)`: a member's change is not allowed, `reply` being what the
    member is told and `reason` an optional line written beneath the refusal's line in the log
    channel. `not_due(reason, line=...)`: the bot's change no longer has anything to do; *line*,
    where given, is what the log channel is told of it as it is dropped, for a change whose
    dropping is something a league should read (a carry that leaves its posts where they are).
    """

    kind: VerdictKind
    reply: str = ""
    reason: str = ""
    line: str = ""

    @classmethod
    def go(cls) -> Verdict:
        return cls(VerdictKind.GO)

    @classmethod
    def refuse(cls, reply: str, reason: str = "") -> Verdict:
        return cls(VerdictKind.REFUSE, reply=reply, reason=reason)

    @classmethod
    def not_due(cls, reason: str, *, line: str = "") -> Verdict:
        return cls(VerdictKind.NOT_DUE, reason=reason, line=line)


@dataclass(frozen=True)
class AuditRecord:
    """One audit entry a step writes in its own save; the values are plain data, saved as JSON."""

    change_type: str
    old_value: Any
    new_value: Any
    division_id: int | None = None


@dataclass(frozen=True)
class PlannedStep:
    """A step a change plans, to be saved in a table with the others in its order."""

    name: str
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FollowOn:
    """A change of its own that a step asks for in its own save, as the bot's, for the member's
    actor: work that must go ahead whatever becomes of the steps after it."""

    kind: str
    payload: dict[str, Any]
    what: str


@dataclass(frozen=True)
class StepResult:
    """What a step returns for the worker to save with the step's mark.

    `result` is kept with the step; `audits` and `lines` are written in the same save; `then` are
    steps inserted after this one; `follow_ons` are changes asked for.

    `linked` is the index in `lines` of the one line a reply may point the member at (the notices
    of a picture the step drew): once the lines are delivered, the change's outcome reads the link
    to the message holding it as `StepView.log_link`. None where no line is named.

    `drawn` is what the step's pictures said, which the queue keeps on the job where the save that
    marks it fails, beside `result`. Its `lines` are the picture's alone: any other line of the
    step's would be written again by the try that posts.
    """

    result: dict[str, Any] = field(default_factory=dict)
    audits: tuple[AuditRecord, ...] = ()
    lines: tuple[str, ...] = ()
    then: tuple[PlannedStep, ...] = ()
    follow_ons: tuple[FollowOn, ...] = ()
    linked: int | None = None
    drawn: DrawnKept | None = None
    #: The queues the step's writes touched, whose posts alone the save compares; empty for none,
    #: None where the step does not say, and every queue is compared.
    touches: tuple[str, ...] | None = None


#: The keys under which a job that drew a picture puts, on its result, the notices the picture came
#: back with and the subject its log line names it by ("calendar — Pro"), for the change's outcome
#: to list in the reply (`drawn_notices_of`).
RESULT_NOTICES = "notices"
RESULT_DRAWN = "drawn"
#: The key under which a job that drew several pictures puts, on its result, one entry apiece
#: ({`RESULT_DRAWN`: the picture's label, `RESULT_NOTICES`: its grouped notices}), in the place of
#: the two keys above, which name one picture alone (`drawn_notices_in` reads both).
RESULT_PICTURES = "pictures"


class NoticeBlock(str):
    """A picture's render notices as one block of lines ("Image render notices — <picture>:" and
    the grouped notices beneath), marked as such, so that the job which drew the picture can tell
    it from the other lines among its own, join its blocks in one line and list its pictures
    (`framed_picture_lines`, `notice_pictures`). Every line of the job is opened with the member
    and the change it ran for, block or not (`job_notice_lines`), so the mark is not needed for
    that. A plain `str` in every other respect, it reads, joins and compares as one.
    The mark does not survive being saved in a step's result: a job frames its blocks before it
    keeps them (`StepFailedOnDiscord.carrying`)."""

    __slots__ = ()


@dataclass(frozen=True)
class DrawnNotices:
    """The render notices of one picture, as a reply lists them: *label* is what the picture's log
    line calls it, *notices* their words, and *link* the link to the log message holding them,
    None where the log channel did not take the line or the reply is no longer fed by memory."""

    label: str
    notices: tuple[str, ...]
    link: str | None = None


#: The keys under which a post job keeps, in the result of the stop it raises, the lines its picture
#: was drawn with, the notices the picture came back with, and the index among those lines of the
#: one that holds the notices, so that the try after it hands them back with its own.
DRAWN_LINES = "drawn_lines"
DRAWN_LINKED = "drawn_linked"
#: The notices of each picture a job drew, each under the label its log line names it by, in the
#: form `RESULT_PICTURES` takes, so that a stop does not lose which picture a notice belongs to.
DRAWN_PICTURES = "drawn_pictures"
#: The pictures a job never posted (`PictureMissed`), one entry apiece.
DRAWN_MISSED = "drawn_missed"
#: The reasons the log channel has been told for a picture never drawn, one [label, why] apiece,
#: which the queue keeps beside the rest, so that a Discard says only what nothing has told.
DRAWN_TOLD = "drawn_told"
#: Every key a post job's stop keeps what its pictures said under, which a job reading its kept
#: result for what else was left (a table posted in part) must not take for that.
DRAWN_KEYS = (DRAWN_LINES, DRAWN_LINKED, DRAWN_PICTURES, DRAWN_MISSED, DRAWN_TOLD)


class TextOutcome(str, Enum):
    """What became of the text standing in for a picture that was never posted.

    SENT: the text went out; where the job's save then fails, it could not be recorded.
    REFUSED: Discord refused it. UNCONFIRMED: the connection dropped, or Discord did not answer,
    as it was sent. NEXT: it is not tried yet, and a further try posts it. REDRAWN: none is to be
    tried, and a further try draws the picture again. NONE: no text ever stands for the picture.
    """

    SENT = "sent"
    REFUSED = "refused"
    UNCONFIRMED = "unconfirmed"
    NEXT = "next"
    REDRAWN = "redrawn"
    NONE = "none"


@dataclass(frozen=True)
class PictureMissed:
    """A picture a job never posted.

    *label* is what the picture's log line calls it. *why* is why it could not be drawn, in
    finished words, or None where it was drawn and Discord did not take it: the framework may not
    import core, so the job words it. *text* is what became of the text standing in for it.
    *line* is the index, among the lines kept with it (`DrawnKept.lines`), of the one giving the
    reason or saying it was posted as text, which is not written where nothing is to be posted;
    None where there is none.
    """

    label: str
    why: str | None
    text: TextOutcome
    line: int | None = None


@dataclass(frozen=True)
class DrawnKept:
    """What a job's pictures said, which the queue keeps on the job where its post stops it
    (`StepFailedOnDiscord.carrying`, or `StepResult.drawn` where the save fails): the *lines* a
    picture was drawn with, each picture's label and notices as *pictures* (`DrawnNotices`, with
    no link: the reply finds it) and the index in *lines* of the one holding them, None where no
    picture had a notice. *missed* are the pictures never posted."""

    lines: tuple[str, ...] = ()
    linked: int | None = None
    pictures: tuple[DrawnNotices, ...] = ()
    missed: tuple[PictureMissed, ...] = ()

    def saved(self) -> dict[str, Any]:
        """All of this as a job's result keeps it, under `DRAWN_KEYS`, which `drawn_kept` reads
        back. The notices and the link go with the lines, so without lines neither is kept."""
        kept: dict[str, Any] = {}
        if self.lines:
            kept[DRAWN_LINES] = list(self.lines)
            if self.pictures:
                kept[DRAWN_PICTURES] = [
                    {RESULT_DRAWN: each.label, RESULT_NOTICES: list(each.notices)}
                    for each in self.pictures
                ]
            if self.pictures and self.linked is not None:
                kept[DRAWN_LINKED] = self.linked
        if self.missed:
            kept[DRAWN_MISSED] = [
                {"label": each.label, "why": each.why, "text": each.text.value, "line": each.line}
                for each in self.missed
            ]
        return kept

    def carried_by(self, stop: "StepFailedOnDiscord") -> "StepFailedOnDiscord":
        """*stop*, keeping all of this on the stop it saves, as the next stop of a job that has
        kept it must (`StepFailedOnDiscord.carrying`)."""
        return stop.carrying(
            self.lines, pictures=self.pictures, linked=self.linked, missed=self.missed,
        )


def drawn_part(kept: dict[str, Any] | None) -> dict[str, Any]:
    """What of a job's *kept* result is what its pictures said (`DRAWN_KEYS`), for a result a job
    builds in place of its stop's to hold it beside what else it keeps."""
    return {key: value for key, value in (kept or {}).items() if key in DRAWN_KEYS}


def drawn_kept(kept: dict[str, Any] | None) -> DrawnKept:
    """What a post job's earlier try kept on its stop (`StepFailedOnDiscord.carrying`), for the
    try that follows to hand back once its post is made: a picture is drawn on the first try
    alone, and what it had to say, its lines and its notices, must not be lost with a post
    Discord refused."""
    found = kept or {}
    linked = found.get(DRAWN_LINKED)
    return DrawnKept(
        tuple(found.get(DRAWN_LINES) or ()),
        None if linked is None else int(linked),
        tuple(
            DrawnNotices(
                str(each[RESULT_DRAWN]), tuple(str(text) for text in each[RESULT_NOTICES] or ())
            )
            for each in found.get(DRAWN_PICTURES) or ()
        ),
        tuple(
            PictureMissed(
                str(each["label"]),
                None if each["why"] is None else str(each["why"]),
                TextOutcome(each["text"]),
                None if each["line"] is None else int(each["line"]),
            )
            for each in found.get(DRAWN_MISSED) or ()
        ),
    )


def reasons_of(kept: dict[str, Any] | None) -> tuple[tuple[str, str], ...]:
    """Each picture a job's *kept* result holds as never drawn, as (label, why)."""
    return tuple(
        (each.label, each.why) for each in drawn_kept(kept).missed if each.why is not None
    )


def reasons_told(kept: dict[str, Any] | None) -> tuple[tuple[str, str], ...]:
    """The reasons of `reasons_of` that a job's *kept* result marks as told (`DRAWN_TOLD`)."""
    return tuple(
        (str(label), str(why)) for label, why in (kept or {}).get(DRAWN_TOLD) or ()
    )


def with_reasons_told(
    kept: dict[str, Any], reasons: Sequence[tuple[str, str]]
) -> dict[str, Any]:
    """*kept* with *reasons* marked as told, beside those it marks already."""
    told = dict.fromkeys([*reasons_told(kept), *reasons])
    return {**kept, DRAWN_TOLD: [list(each) for each in told]} if told else kept


def drawn_lines_kept(kept: dict[str, Any] | None) -> tuple[str, ...]:
    """The lines alone of what a post job's earlier try kept (`drawn_kept`)."""
    return drawn_kept(kept).lines


class StepFailedOnDiscord(Exception):
    """Raised by step code for a failure Discord caused.

    `result` is plain data the step wants kept on the job that stops the queue, such as the ids of
    what it could not remove, which a Discard then reads. Raised `from` the Discord failure that
    caused it, the stop notice names that failure's type as the kind of fault. A step may also
    raise it wrapping another fault, so that its `result` replaces the one the job kept, as
    `post_opening_standings` does once it has removed the kept tables; the stop then names the
    kind from that cause, as for any other.

    `notice` is a short clause a job adds to its stop notice, saying what its failure leaves: the
    amendment's check-in call says what is left for the round. The stop notice and the line of a
    Retry that fails again carry it after the kind of fault. A step of a setting's change that ends
    on a fault (`Step.on_fault`) has its notice carried by `setting_change` into the failure line,
    beneath it, and into the member's reply.

    `record` is what the failure leaves to be written (it is handed an `aiosqlite.Connection`,
    which a model does not import): the queue runs it on the connection of the
    save that marks the job failed, and commits nothing itself, so that a record dropped because
    of the failure goes with the stop and not apart from it (the amendment's check-in call drops
    the record of an earlier call nobody can see). It runs again with each failed try, so it must
    be safe to run twice.
    """

    def __init__(
        self,
        reason: str,
        *,
        result: dict[str, Any] | None = None,
        notice: str | None = None,
        record: Callable[[Any], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.result = result
        self.notice = notice
        self.record = record

    def carrying(
        self,
        lines: tuple[str, ...],
        *,
        pictures: tuple[DrawnNotices, ...] = (),
        linked: int | None = None,
        missed: tuple[PictureMissed, ...] = (),
    ) -> "StepFailedOnDiscord":
        """Keep *lines*, the lines a picture drawn for the post came back with, in the result the
        stop saves (`DRAWN_LINES`), beside anything it already keeps; *self* is handed back so that
        a step can raise it. Where a picture had notices, each picture's label and notices are
        kept as *pictures* (`DRAWN_PICTURES`) with the index *linked* of the line that holds them
        (`DRAWN_LINKED`), for the reply of the try that posts. *missed* are the pictures never
        posted (`DRAWN_MISSED`). A job whose pictures said nothing keeps nothing more."""
        kept = DrawnKept(lines, linked, pictures, missed).saved()
        if kept:
            self.result = {**(self.result or {}), **kept}
        return self


#: The attribute a failure carries the messages its post left standing under.
_LEFT_STANDING = "_left_standing"


def note_left_standing(error: BaseException, channel_id: int, message_ids: Sequence[int]) -> None:
    """Note on *error* that *message_ids* still stand in *channel_id*: what a post sent before it
    failed and could not take down. The queue keeps them on the job that stops it, for the next
    try to remove and for a Discard to name. Nothing is noted where there are none."""
    if not message_ids:
        return
    ids = [*left_standing(error).get("new", ()), *(int(each) for each in message_ids)]
    setattr(error, _LEFT_STANDING, (int(channel_id), list(dict.fromkeys(ids))))


def left_standing(error: BaseException) -> dict[str, Any]:
    """What was noted on *error* as left standing, as a job keeps it (`new` and `channel_id`), or
    nothing. A step may raise a failure of its own from the one the post raised, so the failures
    *error* was raised from are read too."""
    seen: set[int] = set()
    found: BaseException | None = error
    while found is not None and id(found) not in seen:
        seen.add(id(found))
        noted = getattr(found, _LEFT_STANDING, None)
        if noted is not None:
            channel_id, ids = noted
            return {"new": list(ids), "channel_id": channel_id}
        found = found.__cause__ or found.__context__
    return {}


class GuildUnavailable(Exception):
    """The league's server is not in the bot's cache: a failure on Discord's side, as any other."""


def module_on(module: str) -> str:
    """The kind of the change that turns *module* on, so core's cog names it without importing
    the module."""
    return f"module.on:{module}"


def module_off(module: str) -> str:
    """The kind of the change that turns *module* off, so core's cog names it without importing
    the module."""
    return f"module.off:{module}"
