"""Image notices: what a picture fell back on, as the log and a reply tell it.

The specs give their form and not each line, so this holds them to that form (`00-base`, "Artwork and image
notices"): each picture under its name, only headings that are allowed, counts that add up, and no name in them
that the Fixture does not have. A run carries no league artwork, so the packaged artwork is what every picture
falls back on, on every machine, and nothing else may be reported.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass

from .fake_discord.messages import Message
from .fake_discord.state import State
from .steps import entries_of, in_code

SECTION = "⚠️ **Image notices**"
#: The one kind of notice a run may bring: its other kinds say that a picture was not drawn as it should be.
HEADING = "Artwork not supplied by the league"

_LOGGED = re.compile(r"Image render notices — (.+):")
_TOLD = re.compile(r"\*\*(.+)\*\* \(\[see them in the log\]\((https://discord\.com/channels/\d+/\d+/\d+)\)\)")
_HEADING = re.compile(rf"{HEADING}(?: ×(\d+))?")
_NOTICE = re.compile(
    r"- (?:`(?P<field>[^`]+)` — )?"
    r"(?:no `(?P<class>[a-z_]+)` image is supplied for “(?P<named>[^”]+)”; the directory's fallback was drawn instead\."
    r"|the configured `[a-z_]+` directory has no image for “[^”]+”; "
    r"the bot's own `[a-z0-9_-]+\.svg` was drawn instead\.)"
    r"(?: \(×(?P<times>\d+)\))?"
)


@dataclass(frozen=True)
class Notices:
    """The notices a step's pictures must bring: one block for each of *pictures*, by its name and in order, that
    name nothing but the *known*."""

    pictures: tuple[str, ...]
    known: Collection[str]

    def entry(self, opening: str) -> Callable[[str], list[str]]:
        """A check of a log entry that opens with *opening* and holds every block."""
        return self._logged(opening, self.pictures)

    def entries(self, opening: str) -> list[Callable[[str], list[str]]]:
        """A check of a log entry for each picture, opening alike."""
        return [self._logged(opening, (picture,)) for picture in self.pictures]

    def _logged(self, opening: str, pictures: Sequence[str]) -> Callable[[str], list[str]]:
        def check(entry: str) -> list[str]:
            opens = f"{in_code(opening)} | "
            if not entry.startswith(opens):
                return [f"does not open with {opens!r}"]
            return self._faults(_blocks(entry.removeprefix(opens), _LOGGED), pictures)
        return check

    def after(self, reply: str) -> Callable[[str], list[str]]:
        """A check of a reply that says *reply* and then lists every block, each with its link to the log."""
        def check(came: str) -> list[str]:
            opening = f"{reply}\n\n{SECTION}\n"
            if not came.startswith(opening):
                return [f"does not open with {opening!r}"]
            return self._faults(_blocks(came.removeprefix(opening), _TOLD), self.pictures)
        return check

    def _faults(self, blocks: list[tuple[re.Match[str] | None, list[str]]], pictures: Sequence[str]) -> list[str]:
        named = tuple(heading[1] if heading else "" for heading, _lines in blocks)
        if named != tuple(pictures):
            return [f"has the notices of {list(named)}, not of {list(pictures)}"]
        return [f"{fault}, under {name}" for name, (_heading, lines) in zip(named, blocks, strict=True)
                for fault in self._faults_beneath(lines)]

    def _faults_beneath(self, lines: list[str]) -> list[str]:
        heading = _HEADING.fullmatch(lines[0]) if lines else None
        if heading is None:
            return [f"has the heading {lines[:1]}, where only {HEADING!r} may stand"]
        found, total = [], 0
        for line in lines[1:]:
            notice = _NOTICE.fullmatch(line)
            if notice is None:
                found.append(f"has a notice that no notice reads like: {line!r}")
                continue
            total += int(notice["times"] or 1)
            if (notice["times"] is None) != (notice["field"] is not None) or notice["times"] == "1":
                found.append(f"names neither a field nor a count, or both: {line!r}")
            if notice["named"] is not None and notice["named"] not in self.known:
                found.append(f"names {notice['named']!r}, which the Fixture does not have")
        if total != int(heading[1] or 1) or heading[1] in ("0", "1") or total == 0:
            found.append(f"counts {heading[1] or 1} in its heading and {total} beneath")
        return found


def not_as_logged(state: State, replies: Iterable[Message], log: Iterable[Message]) -> list[str]:
    """What the notices in *replies* say otherwise than the *log*, and which of their links does not lead to the
    message that holds them."""
    logged = list(log)
    in_log = {
        heading[1]: lines for entry in entries_of(logged) for heading, lines in _blocks(entry, _LOGGED) if heading
    }
    links = {
        f"https://discord.com/channels/{state.server.id}/{message.channel_id}/{message.id}": message.content
        for message in logged
    }
    told = "\n".join(message.content for message in replies).partition(f"{SECTION}\n")[2]
    wrong = []
    for heading, lines in _blocks(told, _TOLD):
        if heading is None:
            continue
        name, link = heading[1], heading[2]
        if lines != in_log.get(name):
            wrong.append(f"The reply's notices on {name} are not the log's: {lines}, and in the log {in_log.get(name)}")
        if link not in links:
            wrong.append(f"The link beside {name} leads to no message of this step in the log: {link}")
    return wrong


def _blocks(text: str, heading: re.Pattern[str]) -> list[tuple[re.Match[str] | None, list[str]]]:
    """The blocks of *text*, each a line like *heading* and the lines beneath it."""
    blocks: list[tuple[re.Match[str] | None, list[str]]] = []
    for line in text.split("\n"):
        # The first block of a log entry stands after who and what the entry is about.
        found = heading.fullmatch(line) or heading.fullmatch(line.rpartition(" | ")[2])
        if found or not blocks:
            blocks.append((found, [] if found else [line]))
        else:
            blocks[-1][1].append(line)
    return blocks
