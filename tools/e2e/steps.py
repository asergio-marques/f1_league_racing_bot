"""A spec's steps: what each does, what it expects, and what came instead.

**Everything a step brings about is judged:** each reply only the tester sees, each post, each line of the log,
each message changed, marked or deleted, each channel made or deleted, word for word and in order. Whatever comes
that the step did not expect is wrong as well, and so is anything the server or the bot's own log complains of
meanwhile. What came in different channels is in no order of itself: a step whose spec gives one says so
(`Step.check_order`).

**A step is over when the bot is done,** and no clock says when that is: nobody waits for an answer, no request
is being answered, the bot's change queue holds nothing more to do, no line of its log is still to be sent and
its process sleeps. The queue and the lines are read from the run's own database, and never written. So a slow
machine takes longer and judges the same. Only a bot that does nothing at all for `SECONDS_STILL` while there is
work left is given up on.

**A wrong text does not end a spec:** it is recorded, and the next step runs. What cannot be done ends it
(`CannotDo`), and the steps it did not reach are named.
"""
from __future__ import annotations

import asyncio
import re
import sqlite3
import time
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import pictures
from .fake_discord import permissions
from .fake_discord.interactions import THINK, Interaction
from .fake_discord.messages import Message, Upload
from .fake_discord.state import (
    DELETED, EDITED, MADE, MARKED, PERMITTED, POSTED, REMOVED, UNMARKED, Channel, Happening, direct_channel,
)
from .run import COMPLAINED, REFUSED, Run
from .tester import CannotDo, Tester, buttons_of, menus_of

#: How long the bot may do nothing at all with work left. It gives one picture two minutes itself.
SECONDS_STILL = 180.0
#: How long a bot that seems done is watched before a step is judged. It need not be long: what a step expects is
#: waited for, and what comes late and unexpected is held against the next step, or against the spec's end.
SECONDS_QUIET = 0.15
#: How long it is watched once the last step is done.
SECONDS_AT_THE_END = 2.0
#: How long a bot that is done must do nothing more before what is wrong with a step is taken as final.
SECONDS_OF_GRACE = 3.0

#: What an expected text may be: the text itself, a pattern of the whole of it, or a check that says what is wrong.
Text = str | re.Pattern[str] | Callable[[str], list[str]]

#: What each entry of the log ends with.
LOG_RULE = re.compile(r"(?:^|\n)―+(?:\n|$)")

#: What a reply's image notices are headed with. It may come after the reply, and stands apart from it: by a blank
#: line where the reply has room left for it, and otherwise in a message of its own.
NOTICES = "⚠️ **Image notices**"
#: How the line opens that says a command's posts are up, which a long reply has in a message of its own.
POSTS_UP = "✅ Saved, and "


#: The permissions a spec speaks of.
_PERMISSIONS = {
    "view": permissions.VIEW_CHANNEL, "send": permissions.SEND_MESSAGES,
    "embed links": permissions.EMBED_LINKS, "use commands": permissions.USE_APPLICATION_COMMANDS,
    "manage messages": permissions.MANAGE_MESSAGES,
    "mention all roles": permissions.MENTION_EVERYONE,
}

#: The part of a picture a line of the log's notices is about, where it names one that was drawn.
_FIELD = re.compile(r"^- `([^`]+)` — (?!its value could not be determined, so it was emptied)", re.MULTILINE)

#: The name of the channel in which the bot writes to the tester alone.
DIRECT = direct_channel("").name

#: What the bot marks a typed message with while it is at work on it.
MARK = "⏳"


#: A check that says what is wrong with a picture.
type Looks = Callable[[pictures.Drawing], list[str]]


@dataclass(frozen=True)
class Picture:
    """A picture as a step expects it: the shipped template it is drawn from, by name, the name of its file, which
    says whose it is, and a check that says what is wrong with what it shows, every word of it, or one of how it *looks*
    alone, which leaves its words to whoever looks at it afterwards. One the spec asks somebody to look at is *to_be_seen*,
    whatever was checked."""

    template: str
    filename: str
    shows: Looks | None = None
    looks: Looks | None = None
    to_be_seen: bool = False


@dataclass(frozen=True)
class Said:
    """A message as a step expects it. A text alone stands for one with nothing else to it."""

    text: Text
    buttons: tuple[str, ...] = ()
    #: The menus to pick from: what each reads while it is shut, and its choices.
    menus: tuple[tuple[str, tuple[str, ...]], ...] = ()
    pictures: tuple[Picture, ...] = ()
    #: The roles and members notified of it, by name, or by ID where one is on no account and is only to be.
    pings: tuple[str, ...] = ()
    #: A check of its one embed, as Discord holds it, that says what is wrong with it. Without one it has none.
    embed: Callable[[dict[str, Any]], list[str]] | None = None
    #: Whether it is posted so that nobody's device notifies them of it.
    silent: bool = False
    #: Of a reply, whether everyone in the channel can see it, and not the tester alone.
    public: bool = False
    #: Whether it has been deleted again by the end of the step.
    gone: bool = False
    #: Whether it may be too long for one message, and go on in every one after it. It must be the last expected.
    goes_on: bool = False


Expected = Text | Said


@dataclass
class Seen:
    """What came of a step, for the steps after it to act on."""

    replies: list[Message]
    #: By the channel's name, the log channel's apart.
    posts: dict[str, list[Message]]
    log: list[Message]
    #: The replies that went with a channel deleted in the step.
    vanished: list[Message] = field(default_factory=list)
    #: The channels made, in order.
    channels: list[Channel] = field(default_factory=list)
    #: The channels deleted, in order.
    removed: list[Channel] = field(default_factory=list)


@dataclass(frozen=True)
class Moment:
    """One thing that became of a message or a channel, to say what it came before or after."""

    kind: str
    subject: Message | Channel


def posted(messages: Iterable[Message]) -> list[Moment]:
    return [Moment(POSTED, message) for message in messages]


def edited(messages: Iterable[Message]) -> list[Moment]:
    return [Moment(EDITED, message) for message in messages]


def deleted(messages: Iterable[Message]) -> list[Moment]:
    return [Moment(DELETED, message) for message in messages]


def removed(channel: Channel) -> list[Moment]:
    return [Moment(REMOVED, channel)]


@dataclass
class Step:
    """One step of a spec, under way."""

    spec: Spec
    number: int
    wrong: list[str] = field(default_factory=list)
    #: What only a person could do or judge, and so was left.
    passed_over: list[str] = field(default_factory=list)
    #: What may go wrong beneath the step, each once.
    allowed: list[str] = field(default_factory=list)
    #: What the bot must warn of in the host log, each once.
    to_be_warned_of: list[str] = field(default_factory=list)
    to_look_at: list[str] = field(default_factory=list)
    #: Those of them whose words the step's own check has read.
    words_checked: list[str] = field(default_factory=list)
    #: Those of them the spec asks somebody to look at.
    to_be_seen: list[str] = field(default_factory=list)
    #: The IDs of what the pictures that came were drawn from.
    drawn: set[str] = field(default_factory=set)

    # ── What the tester does ──────────────────────────────────────────────

    async def command(
        self, line: str, *, picks: Collection[str] = (), typed_out: Collection[str] = (), files: Collection[Upload] = (),
    ) -> Interaction:
        self.spec.run.record.write("tester", step=self.number, does=line)
        return await self.spec.tester.command(line, picks=picks, typed_out=typed_out, files=files)

    async def send(self, channel: str, text: str, *files: Upload) -> Message:
        attached = {"files": [each.filename for each in files]} if files else {}
        self.spec.run.record.write("tester", step=self.number, does=f"send in #{channel}", text=text, **attached)
        return await self.spec.tester.send(channel, text, *files)

    async def pick(self, message: Message, menu: str, *labels: str) -> Interaction:
        self.spec.run.record.write("tester", step=self.number, does=f"pick {', '.join(labels)} from {menu}")
        return await self.spec.tester.pick(message, menu, *labels)

    async def press(self, message: Message, label: str) -> Interaction:
        self.spec.run.record.write("tester", step=self.number, does=f"press {label}")
        return await self.spec.tester.press(message, label)

    async def fill_in(self, asked: Interaction, title: str, answers: dict[str, str]) -> Interaction:
        self.spec.run.record.write("tester", step=self.number, does=f"fill in {title}", answers=answers)
        return await self.spec.tester.fill_in(asked, title, answers)

    async def by_hand(self, does: str, doing: Awaitable[object]) -> None:
        """Have the tester do something outside the bot, *doing*, which the record tells of as *does*."""
        self.spec.run.record.write("tester", step=self.number, does=does)
        await doing

    # ── What the step expects ─────────────────────────────────────────────

    def check(self, right: bool, wrong: str) -> None:
        """Hold *wrong* against the step unless it is *right*."""
        if not right:
            self.wrong.append(wrong)

    def allow_refusal(self, refused: str) -> None:
        """Let Discord refuse the bot the one request *refused*, once, as the run's news has it: one the bot is known to
        make knowing that it may come too late."""
        self.allowed.append(f"{REFUSED}{refused}")

    def expect_warning(self, line: str) -> None:
        """Have the bot warn its host of what the step does, in the one *line*, as the host log has it after the moment."""
        self.to_be_warned_of.append(line)

    def check_thinking(self, asked: Interaction) -> None:
        """Check that Discord first showed the tester that the bot was thinking."""
        self.check(asked.answered == THINK, "The bot did not first show that it was thinking")

    async def expect(
        self, *, replies: Sequence[Expected] = (), posts: Mapping[str, Sequence[Expected]] | None = None,
        log: Sequence[Text] = (), log_in_any_order: bool = False,
        changed: Sequence[tuple[Message, Expected]] = (), deleted: Sequence[Message] = (),
        channels: Sequence[str] = (), marked: Sequence[Message] = (), unmarked: Sequence[Message] = (),
        made: Sequence[str] = (), removed: Sequence[str] = (), within: float = 0.0,
    ) -> Seen:
        """Wait until the bot is done, and hold what came since the step last looked against what it expects.

        *replies* are those the tester sees, as they read in the end; *posts* those in each channel, by its name,
        those only the tester is written among them (`DIRECT`); *log* the entries of the log channel, a long one put
        together again, which come *in any order* only where the step says so. *changed* are messages that were there
        before, and what each says now, and *deleted* those that are gone. *channels* are those whose permissions the
        bot changed, by name, *made* those it made and *removed* those it deleted, with whatever stood in them.
        *marked* are the messages it put its ⏳ on, and *unmarked* those it took it off, which may be the same ones.

        Something the bot does by its own clock is waited for: what is expected may come *within* that many seconds,
        though it does nothing meanwhile.
        """
        posts = posts or {}
        wrong: list[str] = []
        seen = Seen([], {}, [])
        before: tuple[int, int, int] | None = None
        moved_at, began = 0.0, time.monotonic()
        while True:
            worked = await self.spec.settled()
            seen, wrong = self._judge(replies, posts, changed, deleted)
            wrong += self._compare_log(log, seen.log, in_any_order=log_in_any_order)
            wrong += self._judge_channels({PERMITTED: channels, MADE: made, REMOVED: removed})
            wrong += self._judge_marks(marked, unmarked)
            if (at := self.spec.progress()) != before or worked:
                before, moved_at = at, time.monotonic()
            now = time.monotonic()
            if not wrong or (now - moved_at > SECONDS_OF_GRACE and now - began > within):
                break
            await asyncio.sleep(0.1)
        self.wrong += wrong
        self._keep_pictures(replies, posts, changed, seen)
        if self.drawn:
            self.wrong += [
                f"The log has a notice on {named}, which no picture that came has"
                for message in seen.log for named in _FIELD.findall(message.content) if named not in self.drawn
            ]
        self.spec.judged = len(self.spec.run.discord.state.happenings)
        return seen

    def _judge(
        self, replies: Sequence[Expected], posts: Mapping[str, Sequence[Expected]],
        changed: Sequence[tuple[Message, Expected]], deleted: Sequence[Message],
    ) -> tuple[Seen, list[str]]:
        state = self.spec.run.discord.state
        new = self._new()
        names = {channel.id: channel.name for channel in (
            *state.removed.values(), *state.server.channels.values(), *([state.direct] if state.direct else []),
        )}
        answers = {id(message) for each in state.interactions.values() for message in each.replies}
        # A reply goes with the channel it was in: whoever pressed there is left with nothing to read.
        vanished = {
            id(message) for each in state.interactions.values() for message in each.replies
            if message.channel_id in state.removed
        }
        posted = [each.subject for each in new if each.kind == POSTED]
        here = {id(message) for message in posted}

        seen = Seen([message for message in posted if id(message) in answers - vanished], {}, [])
        seen.vanished = [message for message in posted if id(message) in vanished]
        seen.channels = [each.subject for each in new if each.kind == MADE]
        seen.removed = [each.subject for each in new if each.kind == REMOVED]
        for message in posted:
            if id(message) not in answers:
                seen.posts.setdefault(names[message.channel_id], []).append(message)
        seen.log = seen.posts.pop(self.spec.log_channel, [])

        wrong = self._compare("reply", replies, seen.replies)
        public = [isinstance(each, Said) and each.public for each in replies]
        for number, message in enumerate(seen.replies):
            if message.private == (number < len(public) and public[number]):
                who = "the tester alone" if message.private else "everyone"
                wrong.append(f"A reply is there for {who} to see:\n{_block(message.content)}")
        for message in seen.vanished:
            # Nobody could read it in the end, and somebody could until then.
            if not message.private or message.to_notify or not message.content.startswith(MARK):
                wrong.append(
                    "A reply that went with its channel is no private word that the bot is at work:\n"
                    + _block(message.content)
                )
        for channel in dict.fromkeys([*posts, *seen.posts]):
            wrong += self._compare(f"post in #{channel}", posts.get(channel, ()), seen.posts.get(channel, []))

        now = {id(each.subject): each.subject for each in new if each.kind == EDITED and id(each.subject) not in here}
        for message, expected in changed:
            if now.pop(id(message), None) is None:
                wrong.append(f"This message was to be changed, and was not:\n{_block(message.content)}")
            else:
                wrong += self._compare("changed message", [expected], [message])
        gone = {id(each.subject): each.subject for each in new if each.kind == DELETED and id(each.subject) not in here}
        for message in deleted:
            if gone.pop(id(message), None) is None:
                wrong.append(f"This message was to be deleted, and stands:\n{_block(message.content)}")
        for message in now.values():
            if not state.deleted(message):
                wrong.append(f"A message was changed, which the step does not say, to:\n{_block(message.content)}")
        for message in gone.values():
            wrong.append(f"A message was deleted, which the step does not say:\n{_block(message.content)}")
        return seen, wrong

    def _new(self) -> list[Happening]:
        """What has happened since the step last looked."""
        return self.spec.run.discord.state.happenings[self.spec.judged:]

    def _judge_channels(self, expected: Mapping[str, Sequence[str]]) -> list[str]:
        wrong = []
        for kind, names in expected.items():
            came = [each.content for each in self._new() if each.kind == kind]
            # One may be given its permissions in several goes.
            came = list(dict.fromkeys(came)) if kind == PERMITTED else came
            if sorted(came) != sorted(names):
                what = "given other permissions" if kind == PERMITTED else kind
                wrong.append(f"The channels {came} were {what}, not {list(names)}")
        return wrong

    def _judge_marks(self, marked: Sequence[Message], unmarked: Sequence[Message]) -> list[str]:
        """Whether each message was marked, and its mark taken off, once and in that order."""
        came: dict[int, list[tuple[str, str]]] = {}
        subjects = {}
        for each in self._new():
            if each.kind in (MARKED, UNMARKED):
                came.setdefault(id(each.subject), []).append((each.kind, each.content))
                subjects[id(each.subject)] = each.subject
        for message in (*marked, *unmarked):
            came.setdefault(id(message), [])
            subjects[id(message)] = message
        wrong = []
        for key, marks in came.items():
            wanted = [
                (kind, MARK) for kind, messages in ((MARKED, marked), (UNMARKED, unmarked))
                if any(message is subjects[key] for message in messages)
            ]
            if marks != wanted:
                wrong.append(f"This message was {marks or 'left alone'}, not {wanted}:\n{_block(subjects[key].content)}")
        return wrong

    def _compare(self, what: str, expected: Sequence[Expected], came: Sequence[Message]) -> list[str]:
        """What is wrong with the messages that *came*, each being a *what*, against those *expected*."""
        wrong = []
        state = self.spec.run.discord.state
        for number, (each, message) in enumerate(zip(expected, came, strict=False), start=1):
            said = each if isinstance(each, Said) else Said(each)
            where = f"The {what}" if len(expected) == 1 else f"The {what}, number {number},"
            text = message.content
            if said.goes_on:
                if number != len(expected):
                    raise ValueError(f"{where} goes on, and another is expected after it")
                rest, came = came[number:], came[:number]
                text = "".join([text, *(
                    ("\n\n" if each.content.startswith((NOTICES, POSTS_UP)) else "\n") + each.content for each in rest
                )])
                for each in rest:
                    if each.attachments or each.components or each.embeds or each.to_notify or state.deleted(each):
                        wrong.append(f"{where} goes on in a message that is more than text, or is gone")
            wrong += [f"{where} {fault}" for fault in _faults(said.text, text)]
            buttons = tuple(
                button["label"] + (" (cannot be pressed)" if button["disabled"] else "") for button in buttons_of(message)
            )
            if buttons != said.buttons:
                wrong.append(f"{where} has the buttons {list(buttons)}, not {list(said.buttons)}")
            menus = tuple(
                (menu["placeholder"], tuple(option["label"] for option in menu["options"])) for menu in menus_of(message)
            )
            if menus != said.menus:
                wrong.append(f"{where} has the menus {list(menus)}, not {list(said.menus)}")
            files = [attachment.filename for attachment in message.attachments]
            if files != [picture.filename for picture in said.pictures]:
                wrong.append(f"{where} carries {files}, not {[picture.filename for picture in said.pictures]}")
            pings = self._names_of(message.to_notify)
            if pings != said.pings:
                wrong.append(f"{where} is to notify {list(pings)}, not {list(said.pings)}")
            elif message.pings != [each for each in message.to_notify if self._is_here(each)]:
                wrong.append(f"{where} is to notify {list(pings)}, and Discord lets it notify only {list(self._names_of(message.pings))}")
            if message.silent != said.silent:
                wrong.append(f"{where} is {'' if message.silent else 'not '}posted silently")
            wrong += [f"{where} {fault}" for fault in _embed_faults(said.embed, message.embeds)]
            if state.deleted(message) != said.gone:
                wrong.append(f"{where} {'still stands' if said.gone else 'has been deleted'}")
        for each in expected[len(came):]:
            said = each if isinstance(each, Said) else Said(each)
            wrong.append(f"No {what} came where one was expected:\n{_block(_shown(said.text))}")
        for message in came[len(expected):]:
            wrong.append(f"A {what} came that the step does not expect:\n{_block(message.content)}")
        return wrong

    def _is_here(self, id_: str) -> bool:
        """Whether *id_* is of a role or a member of the server, and not of a fake driver."""
        server = self.spec.run.discord.state.server
        return id_ in server.roles or id_ in server.members

    def _names_of(self, ids: Iterable[str]) -> tuple[str, ...]:
        server = self.spec.run.discord.state.server
        return tuple(
            server.roles[each].name if each in server.roles else
            server.members[each].user.username if each in server.members else each for each in ids
        )

    def _compare_log(self, expected: Sequence[Text], came: Sequence[Message], *, in_any_order: bool) -> list[str]:
        """What is wrong with the log: with its entries, and with any that is more than a text that stands."""
        wrong = _compare_entries(expected, came, in_any_order=in_any_order)
        ended = True
        for message in came:
            parts = LOG_RULE.split(message.content)
            if ended and not any(parts):
                wrong.append("A message in the log is nothing but the rule an entry ends with")
            ended = len(parts) > 1 and not parts[-1]
            more = [
                what for what, there in (
                    ("has files", message.attachments), ("has buttons", message.components),
                    ("has an embed", message.embeds),
                    (f"is to notify {list(self._names_of(message.to_notify))}", message.to_notify),
                    ("has been deleted", self.spec.run.discord.state.deleted(message)),
                ) if there
            ]
            wrong += [f"A message in the log {each}:\n{_block(message.content)}" for each in more]
        return wrong

    def check_deleted_after(self, notices: Sequence[Message], posts: Sequence[Message]) -> None:
        """Check that each of the *notices*, all deleted by now, stood until every one of the *posts* was up."""
        self.check_order(posted(posts), deleted(notices))

    def check_order(self, *groups: Sequence[Moment]) -> None:
        """Check that everything in each of the *groups* came before anything in the next. What never came at all is
        for `expect` to tell."""
        order: dict[tuple[str, int], int] = {}
        for at, each in enumerate(self.spec.run.discord.state.happenings):
            order.setdefault((each.kind, id(each.subject)), at)
        last: tuple[int, Moment] | None = None
        for group in groups:
            came = [(order[key], each) for each in group if (key := (each.kind, id(each.subject))) in order]
            if not came:
                continue
            first = min(came, key=lambda each: each[0])
            if last is not None and first[0] < last[0]:
                self.wrong.append(f"{self._named(first[1])} came before {self._named(last[1])}, and was to come after")
            latest = max(came, key=lambda each: each[0])
            last = latest if last is None or latest[0] > last[0] else last

    def _named(self, moment: Moment) -> str:
        """*moment* in words."""
        subject, state = moment.subject, self.spec.run.discord.state
        if isinstance(subject, Channel):
            return f"The channel #{subject.name}, {moment.kind},"
        where = (state.channel(subject.channel_id) or state.removed[subject.channel_id]).name
        what = subject.content.split("\n")[0] or ", ".join(each.filename for each in subject.attachments)
        return f"In #{where} {what!r}, {moment.kind},"

    def check_logged_in_order(self, log: Iterable[Message], *entries: str) -> None:
        """Check that the *log* holds one entry opening with each of *entries*, one after the other, whatever else
        stands between them."""
        came = [entry for _first, entry in entries_of(log)]
        at = [[number for number, entry in enumerate(came) if entry.startswith(in_code(each))] for each in entries]
        self.check(
            all(len(each) == 1 for each in at) and at == sorted(at),
            f"The log does not hold these in this order, but as its entries {at}:\n{_block(chr(10).join(entries))}",
        )

    def check_permissions(self, channel: str, expected: Mapping[str, tuple[Sequence[str], Sequence[str]]]) -> None:
        """Check that *channel* sets the permissions *expected* and no other: by the name of a role or a member, what
        each is allowed and what each is denied."""
        found, bot = self.spec.tester.find_channel(channel), self.spec.run.discord.state.bot.username
        # The bot has a role of its own name, which is another thing than the bot.
        wanted = sorted(
            (permissions.MEMBER if name == bot else permissions.ROLE, name, *(
                sum(_PERMISSIONS[each] for each in side) for side in sides
            )) for name, sides in expected.items()
        )
        came = sorted((each.type, *self._names_of([each.id]), each.allow, each.deny) for each in found.overwrites)
        self.check(came == wanted, f"#{channel} sets the permissions {came}, not {wanted}")

    def _keep_pictures(
        self, replies: Sequence[Expected], posts: Mapping[str, Sequence[Expected]],
        changed: Sequence[tuple[Message, Expected]], seen: Seen,
    ) -> None:
        """Keep every picture that came, and check each that was expected."""
        groups: Iterable[tuple[str, Sequence[Expected], list[Message]]] = (
            ("reply", replies, seen.replies),
            *((channel, posts.get(channel, ()), came) for channel, came in seen.posts.items()),
            ("reply", [expected for _message, expected in changed], [message for message, _expected in changed]),
        )
        for where, expected, came in groups:
            for at, message in enumerate(came):
                said = expected[at] if at < len(expected) else None
                expected_here = said.pictures if isinstance(said, Said) else ()
                for attachment, picture in zip(message.attachments, expected_here, strict=False):
                    if not attachment.data and self.spec.run.after is not None:
                        # It was up before the checkpoint, which keeps no files.
                        continue
                    self.spec.kept += 1
                    name = f"{self.number:02d}-{self.spec.kept:03d}-{where}-{attachment.filename}"
                    path = self.spec.run.folder.pictures / name
                    drawing = pictures.drawing_of(attachment.data, self.spec.run.folder.drawings)
                    canvas = pictures.canvas(self.spec.templates, picture.template)
                    self.wrong += pictures.keep(attachment, path, canvas, drawing)
                    self.drawn |= {*drawing.words, *drawing.images} if drawing else set()
                    if picture.shows is not None and drawing is not None:
                        self.wrong += [f"The picture {name} {fault}" for fault in picture.shows(drawing)]
                        self.words_checked.append(name)
                    if picture.looks is not None and drawing is not None:
                        self.wrong += [f"The picture {name} {fault}" for fault in picture.looks(drawing)]
                    self.to_look_at.append(name)
                    if picture.to_be_seen:
                        self.to_be_seen.append(name)


@dataclass
class Spec:
    """A spec being run by *tester* in *run*: its steps, one after another."""

    name: str
    run: Run
    tester: Tester
    #: The channel the bot's log goes to, by name.
    log_channel: str
    #: The number of its last step.
    last: int
    #: How much of what happened on the server has been held against a step.
    judged: int = 0
    kept: int = 0
    done: list[int] = field(default_factory=list)

    @property
    def templates(self) -> Path:
        return self.run.folder.bot / "resources" / "defaults" / "templates"

    def nothing_more(self) -> None:
        """Hold against the spec whatever the bot did since its last step was judged."""
        state = self.run.discord.state
        for late in state.happenings[self.judged:]:
            what = f"the channel #{late.content} was" if late.of_a_channel else "a message was"
            self.run.wrong.append(f"{self.name}: after its last step, {what} {late.kind}:\n{_block(late.content)}")
        self.judged = len(state.happenings)

    @property
    def reached_its_end(self) -> bool:
        return self.done[-1:] == [self.last]

    @asynccontextmanager
    async def step(self, number: int, called: str = "") -> AsyncIterator[Step]:
        """Step *number*, which must be the next. What is wrong with it is told under its number, or under what it
        is *called* where it is none of the spec's own."""
        if number != (self.done[-1] + 1 if self.done else 1):
            raise ValueError(f"{self.name} goes from step {self.done[-1:]} to step {number}")
        name = called or f"step {number}"
        step = Step(self, number)
        self.run.record.write("step", spec=self.name, step=number, last=self.last)
        try:
            yield step
        except CannotDo as cannot:
            step.wrong.append(f"{cannot}. The spec cannot go on")
            raise
        finally:
            self.done.append(number)
            news = self.run.news()
            for each in step.allowed:
                if each in news:
                    news.remove(each)
            for line in step.to_be_warned_of:
                came = [each for each in news if each.startswith(COMPLAINED) and each.endswith(f" [WARNING] {line}")]
                if came:
                    news.remove(came[0])
                else:
                    step.wrong.append(f"The host log does not warn of: {line}")
            step.wrong += news
            self.run.wrong += [f"{self.name} {name}: {each}" for each in step.wrong]
            self.run.record.write(
                "step done", spec=self.name, step=number, wrong=step.wrong, passed_over=step.passed_over,
                to_look_at=step.to_look_at, words_checked=step.words_checked, to_be_seen=step.to_be_seen,
            )
            print(f"  {name}: {'WRONG' if step.wrong else 'as expected'}", flush=True)

    @asynccontextmanager
    async def going(self) -> AsyncIterator[None]:
        """The spec from its first step to its last, or to the one that cannot be done."""
        try:
            yield
            await asyncio.sleep(SECONDS_AT_THE_END)
            self.nothing_more()
        except CannotDo:
            pass
        except Exception:  # noqa: BLE001 - what went wrong before a mistake in a script is still to be told
            self.run.wrong.append(f"{self.name}: the script itself failed:\n{traceback.format_exc()}")
        if not self.reached_its_end:
            reached = self.done[-1] if self.done else 0
            self.run.wrong.append(f"{self.name}: steps {reached + 1} to {self.last} were not reached")

    async def settled(self) -> bool:
        """Wait until the bot has done everything it was asked for. Returns whether there was anything left to do."""
        worked = False
        quiet_since = moved_at = time.monotonic()
        before = self.progress()
        while True:
            now = time.monotonic()
            at = self.progress()
            if at != before:
                before, quiet_since, moved_at = at, now, now
            left = self._left_to_do()
            if left is None:
                if now - quiet_since >= SECONDS_QUIET:
                    return worked
            else:
                worked = True
                quiet_since = now
                if now - moved_at > SECONDS_STILL:
                    raise CannotDo(f"The bot has done nothing for {SECONDS_STILL:.0f} seconds, and {left}")
            if not self.run.bot.running:
                raise CannotDo("The bot is not running")
            await asyncio.sleep(0.02)

    def progress(self) -> tuple[int, int, int]:
        """What changes whenever the bot does anything that can be seen from outside it, each picture it has drawn
        included: a batch of them is posted only once the last is ready."""
        folder = self.run.folder
        times = folder.inkscape_times
        return folder.record.stat().st_size, self.run.bot.said, times.stat().st_size if times.exists() else 0

    def _left_to_do(self) -> str | None:
        """What the bot has still to do, in words, or None where it is done."""
        if self.run.discord.rest.busy:
            return "a request of its own is being answered"
        waiting = [each for each in self.run.discord.state.interactions.values() if each.waiting]
        if waiting:
            return "the tester still waits for an answer"
        database = f"file:{self.run.folder.bot / 'bot.db'}?mode=ro"
        try:
            with closing(sqlite3.connect(database, uri=True, timeout=0.1)) as db:
                changes = db.execute(
                    "SELECT id, kind FROM queued_changes WHERE state IN ('QUEUED', 'RUNNING') ORDER BY id"
                ).fetchall()
                stopped = db.execute(
                    "SELECT name, last_failure FROM queued_change_steps "
                    "WHERE done_at IS NULL AND failing_since IS NOT NULL"
                ).fetchall()
                lines = db.execute("SELECT failure_reason FROM pending_messages").fetchall()
        except sqlite3.OperationalError as error:
            return f"its database cannot be read: {error}"
        if stopped:
            raise CannotDo(f"The bot's change queue has stopped: {stopped}")
        if changes:
            return f"its change queue holds {changes}"
        # A line that could not be sent is tried again every five minutes, and nothing in a run may stop one.
        if any(reason for (reason,) in lines):
            raise CannotDo(f"The bot could not write to its log channel: {lines}")
        if lines:
            return f"{len(lines)} lines of its log are still to be sent"
        # It may have taken a press or a form without a word, and be at work on it with nothing to show yet.
        return "its process is still at work" if self.run.bot.working else None


def _faults(expected: Text, came: str) -> list[str]:
    """What is wrong with the text that *came*, each fault to follow the name of the message. The empty lines one ends
    with show nowhere, and are not looked at."""
    came = came.rstrip("\n")
    if callable(expected):
        found = expected(came)
        return [f"{fault}, in:\n{_block(came)}" for fault in found]
    right = expected.fullmatch(came) if isinstance(expected, re.Pattern) else came == expected.rstrip("\n")
    return [] if right else [f"reads:\n{_block(came)}\n  and not:\n{_block(_shown(expected))}"]


def _embed_faults(expected: Callable[[dict[str, Any]], list[str]] | None, came: Sequence[dict[str, Any]]) -> list[str]:
    """What is wrong with the embeds that *came* with a message, where it was to have the one *expected*, or none."""
    if expected is None:
        return ["has an embed"] if came else []
    if len(came) != 1:
        return [f"has {len(came)} embeds, not one"]
    return [f"has an embed that {fault}" for fault in expected(came[0])]


def _shown(expected: Text) -> str:
    if isinstance(expected, str):
        return expected
    return expected.pattern if isinstance(expected, re.Pattern) else f"(what {expected.__name__} allows)"


def _block(text: str) -> str:
    return "\n".join(f"    | {line}" for line in text.split("\n"))


def _compare_entries(expected: Sequence[Text], came: Sequence[Message], *, in_any_order: bool) -> list[str]:
    """What is wrong with the entries of the log. Where they come *in any order*, each expected is held against the
    first there is that it is right about, and what is left over against what is left."""
    entries = [entry for _first, entry in entries_of(came)]
    if in_any_order:
        left, found = list(entries), {}
        for at, each in enumerate(expected):
            right = [entry for entry in left if not _faults(in_code(each) if isinstance(each, str) else each, entry)]
            if right:
                left.remove(right[0])
                found[at] = right[0]
        expected = [*(expected[at] for at in found), *(each for at, each in enumerate(expected) if at not in found)]
        entries = [*found.values(), *left]
    ended = not came or LOG_RULE.split(came[-1].content)[-1] == ""
    wrong = [] if ended else [f"The last entry of the log does not end with its rule:\n{_block(came[-1].content)}"]
    for number, (each, entry) in enumerate(zip(expected, entries, strict=False), start=1):
        where = "The log entry" if len(expected) == 1 else f"The log entry, number {number},"
        wrong += [f"{where} {fault}" for fault in _faults(in_code(each) if isinstance(each, str) else each, entry)]
    wrong += [f"No log entry came where one was expected:\n{_block(_shown(each))}" for each in expected[len(entries):]]
    wrong += [f"A log entry came that the step does not expect:\n{_block(entry)}" for entry in entries[len(expected):]]
    return wrong


def entries_of(log: Iterable[Message]) -> list[tuple[Message, str]]:
    """The entries of the *log*: the first message of each, and the whole of it without the rule it ends with. A long
    one comes in several messages, and several short ones may come in one."""
    entries: list[tuple[Message, str]] = []
    ended = True
    for message in log:
        for at, part in enumerate(parts := LOG_RULE.split(message.content)):
            # What stands before a rule that opens a message, or after one that ends it, is nothing.
            if not part and len(parts) > 1 and at in (0, len(parts) - 1):
                continue
            if ended or at:
                entries.append((message, part))
            else:
                first, entry = entries[-1]
                entries[-1] = first, f"{entry}\n{part}"
        ended = len(parts) > 1 and not parts[-1]
    return entries


def in_code(text: str) -> str:
    """*text* as the log channel holds it: each mention of a member or a role in code, so that it names and does
    not notify, as `tests/e2e/README.md` says."""
    return re.sub(r"`?(<@[!&]?\d+>)`?", r"`\1`", text)
