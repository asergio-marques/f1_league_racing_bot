"""Image notices: what a picture fell back on, as the log and a reply tell it.

The specs give their form and not each line, so this holds them to that form (`00-base`, "Artwork and image
notices"): each picture under its name, only headings that are allowed, counts that add up, and just the
artwork the picture draws. A run carries no league artwork, so the packaged artwork is what every picture
falls back on, on every machine, and nothing else may be reported.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .fake_discord.messages import Message
from .fake_discord.state import State
from .steps import NOTICES as SECTION
from .steps import entries_of, in_code

#: The one kind of notice every run brings: its other kinds say that a picture was not drawn as it should be.
HEADING = "Artwork not supplied by the league"
#: What a picture lacks for each field it leaves empty because the league has never given what stands there, such as a
#: driver's nationality. Its notices stand before those of the artwork, under a heading of their own.
EMPTIED = ("emptied", "")

_LOGGED = re.compile(r"Image render notices — (.+):")
_TOLD = re.compile(r"\*\*(.+)\*\* \(\[see them in the log\]\((https://discord\.com/channels/\d+/\d+/\d+)\)\)")
_HEADING = re.compile(rf"{HEADING}(?: ×(\d+))?")
_EMPTY = re.compile(r"Field left empty(?: ×(\d+))?")
_LEFT_EMPTY = re.compile(r"- (?:`[^`]+_flag` — )?its value could not be determined, so it was emptied\.(?: \(×(\d+)\))?")
_NOTICE = re.compile(
    r"- (?:`(?P<field>[^`]+)` — )?"
    r"(?:no `(?P<class>[a-z_]+)` image is supplied for “(?P<named>[^”]+)”; the directory's fallback was drawn instead\."
    r"|the configured `(?P<own_class>[a-z_]+)` directory has no image for “(?P<own_named>[^”]+)”; "
    r"the bot's own `(?P<file>[a-z0-9_]+)\.svg` was drawn instead\.)"
    r"(?: \(×(?P<times>\d+)\))?"
)

#: The artwork the bot has a file of its own for, by class: what a tyre, a weather or a marker can be called.
OWN = {
    "tyre": ("Soft", "Medium", "Hard", "Intermediate", "Wet"),
    "weather": ("Clear", "Light Cloud", "Mixed", "Overcast", "Rain", "Sunny", "Very Wet", "Wet"),
    "marker": (
        "attendance_limit_near", "attendance_limit_reached", "position_change_gained", "position_change_lost",
        "position_change_none", "qualifying_p1", "qualifying_p2", "qualifying_p3", "qualifying_points",
        "race_fastest_lap", "race_p1", "race_p2", "race_p3", "race_points",
    ),
    # A round concealed until it is run.
    "flag": ("Mystery",), "track": ("Mystery",),
}

#: The artwork a picture lacks: how often it draws each thing the league has supplied nothing for, by class and name.
type Lacking = Counter[tuple[str, str]]


def own_told(text: str) -> Counter[str]:
    """How often *text* says that artwork of the bot's own was drawn, by the name of its file."""
    found: Counter[str] = Counter()
    for line in text.split("\n"):
        if (notice := _NOTICE.fullmatch(line)) and notice["own_class"]:
            found[notice["file"]] += int(notice["times"] or 1)
    return found


@dataclass(frozen=True)
class Notices:
    """The notices a step's pictures must bring: one block for each picture, by its name and in order, that reports
    exactly what the picture is *lacking*. The bot's own tyres, weather and markers may be reported besides: how
    many there are follows from what a preview makes up, not from the Fixture."""

    lacking: Mapping[str, Lacking] | Sequence[tuple[str, Lacking]]
    #: What else a picture reports beneath its artwork, line by line, by the picture's name.
    besides: Mapping[str, Sequence[str]] = field(default_factory=dict)
    #: The artwork the league does supply, by class and name, on which no notice may come.
    supplied: frozenset[tuple[str, str]] = frozenset()

    @property
    def blocks(self) -> tuple[tuple[str, Lacking], ...]:
        """Each picture's name and what it lacks. A picture drawn again in the same step is there again."""
        return tuple(self.lacking.items() if isinstance(self.lacking, Mapping) else self.lacking)

    @property
    def pictures(self) -> tuple[str, ...]:
        return tuple(name for name, _lacking in self.blocks)

    def entry(self, opening: str) -> Callable[[str], list[str]]:
        """A check of a log entry that opens with *opening* and holds every block."""
        return self._logged(opening, self.blocks)

    def entries(self, opening: str) -> list[Callable[[str], list[str]]]:
        """A check of a log entry for each picture, opening alike."""
        return [self._logged(opening, (block,)) for block in self.blocks]

    def _logged(self, opening: str, expected: Sequence[tuple[str, Lacking]]) -> Callable[[str], list[str]]:
        def check(entry: str) -> list[str]:
            opens = f"{in_code(opening)} | "
            if not entry.startswith(opens):
                return [f"does not open with {opens!r}"]
            return self._faults(_blocks(entry, _LOGGED, opens), expected, [name for name, _lacking in expected])
        return check

    def after(self, reply: str) -> Callable[[str], list[str]]:
        """A check of a reply that says *reply* and then lists every block, each with its link to the log."""
        def check(came: str) -> list[str]:
            opening = f"{reply}\n\n{SECTION}\n"
            if not came.startswith(opening):
                return [f"does not open with {opening!r}"]
            return self._faults(
                _blocks(came.removeprefix(opening), _TOLD), self.blocks, [_told(each) for each in self.pictures],
            )
        return check

    def _faults(
        self, blocks: list[tuple[re.Match[str] | None, list[str]]], expected: Sequence[tuple[str, Lacking]],
        shown: Sequence[str],
    ) -> list[str]:
        """What is wrong with *blocks*, which are to be those *expected*, each under its name as *shown*."""
        named = [heading[1] if heading else "" for heading, _lines in blocks]
        if named != list(shown):
            return [f"has the notices of {named}, not of {list(shown)}"]
        return [f"{fault}, under {name}" for (name, lacking), (_heading, lines) in zip(expected, blocks, strict=True)
                for fault in self._faults_of(name, lacking, lines)]

    def _faults_of(self, name: str, lacking: Lacking, lines: list[str]) -> list[str]:
        besides = list(self.besides.get(name, ()))
        artwork = lines[:-len(besides)] if besides else lines
        wrong = [] if lines[len(artwork):] == besides else [f"does not end with {besides}"]
        if lacking[EMPTIED]:
            at = next((at for at, line in enumerate(artwork) if _HEADING.fullmatch(line)), len(artwork))
            wrong += _faults_of_the_empty(artwork[:at], lacking[EMPTIED])
            artwork = artwork[at:]
        return wrong + self._faults_beneath(artwork, Counter({each: n for each, n in lacking.items() if each != EMPTIED}))

    def _faults_beneath(self, lines: list[str], lacking: Lacking) -> list[str]:
        heading = _HEADING.fullmatch(lines[0]) if lines else None
        if heading is None:
            return [f"has the heading {lines[:1]}, where only {HEADING!r} may stand"]
        found: list[str] = []
        total = 0
        reported: Lacking = Counter()
        for line in lines[1:]:
            notice = _NOTICE.fullmatch(line)
            if notice is None:
                found.append(f"has a notice that no notice reads like: {line!r}")
                continue
            times = int(notice["times"] or 1)
            total += times
            if (notice["times"] is None) != (notice["field"] is not None) or notice["times"] == "1":
                found.append(f"names neither a field nor a count, or both: {line!r}")
            kind, name = notice["class"] or notice["own_class"], notice["named"] or notice["own_named"]
            if notice["own_class"] and (
                name not in OWN.get(kind, ()) or notice["file"] != name.lower().replace(" ", "_")
            ):
                found.append(f"reports artwork of the bot's own that it does not have: {line!r}")
            if (kind, name) in self.supplied:
                found.append(f"says that there is no {kind} for {name!r}, which the league supplies")
            if notice["class"] or kind in ("flag", "track"):
                reported[kind, name] += times
        if total != int(heading[1] or 1) or heading[1] in ("0", "1") or total == 0:
            found.append(f"counts {heading[1] or 1} in its heading and {total} beneath")
        found += [f"says {times} too few times that there is no {kind} for {name!r}"
                  for (kind, name), times in (lacking - reported).items()]
        found += [f"says {times} too many times that there is no {kind} for {name!r}"
                  for (kind, name), times in (reported - lacking).items()]
        return found


def _faults_of_the_empty(lines: list[str], wanted: int) -> list[str]:
    """What is wrong with *lines*, which are to say that *wanted* fields were left empty."""
    heading = _EMPTY.fullmatch(lines[0]) if lines else None
    notices = [_LEFT_EMPTY.fullmatch(line) for line in lines[1:]]
    if heading is None or None in notices:
        return [f"does not say how many fields it left empty as notices do: {lines}"]
    counts = int(heading[1] or 1), sum(int(notice[1] or 1) for notice in notices if notice)
    return [] if counts == (wanted, wanted) else [f"counts {counts[0]} empty fields and lists {counts[1]}, not {wanted}"]


def in_sections(text: str, groups: Sequence[Notices]) -> Callable[[str], list[str]]:
    """A check of a text that says *text* and then lists the blocks of each of the *groups* under a heading of its
    own."""
    def check(came: str) -> list[str]:
        said, *sections = came.split(f"\n\n{SECTION}\n")
        if said != text or len(sections) != len(groups):
            return [f"has {len(sections)} sections of notices, not {len(groups)}, after:\n{text}"]
        return [
            fault for group, section in zip(groups, sections, strict=True)
            for fault in group.after("")(f"\n\n{SECTION}\n{section}")
        ]
    return check


def all_of(jobs: Iterable[Notices]) -> Notices:
    """The notices of all the *jobs* together, as a reply lists them."""
    each = list(jobs)
    return Notices(
        [block for job in each for block in job.blocks],
        {name: held for job in each for name, held in job.besides.items()},
    )


def _told(name: str) -> str:
    """The name of a picture as a reply gives it, which is all in bold and so has no bold of its own."""
    return name.replace("**", "")


def not_as_logged(
    state: State, replies: Iterable[Message | str], log: Iterable[Message], *, ends: str = "",
) -> list[str]:
    """What the notices in *replies* say otherwise than the *log*, and which of their links does not lead to the entry
    that holds them, which is to the first message of it. *ends* is what a reply says after its notices."""
    in_log = [
        (_told(heading[1]), first, lines) for first, entry in entries_of(log)
        for heading, lines in _blocks(entry, _LOGGED, entry[:entry.rfind(" | ", 0, entry.find("\n")) + 3]) if heading
    ]
    texts = "\n".join(each if isinstance(each, str) else each.content for each in replies)
    told = "\n".join(line for line in texts.partition(f"{SECTION}\n")[2].split("\n") if line not in ("", SECTION, ends.strip()))
    wrong = []
    for heading, lines in _blocks(told, _TOLD):
        if heading is None:
            continue
        name, link = heading[1], heading[2]
        at = next((at for at, (logged_as, _first, _lines) in enumerate(in_log) if logged_as == name), None)
        if at is None:
            wrong.append(f"The log has no notices on {name}")
            continue
        # A picture drawn twice is in both twice, in the same order.
        _name, first, logged = in_log.pop(at)
        if lines != logged:
            wrong.append(f"The reply's notices on {name} are not the log's: {lines}, and in the log {logged}")
        leads_to = f"https://discord.com/channels/{state.server.id}/{first.channel_id}/{first.id}"
        if link != leads_to:
            wrong.append(f"The link beside {name} does not lead to its entry in the log, {leads_to}, but to {link}")
    return wrong


def _blocks(
    text: str, heading: re.Pattern[str], opening: str = "",
) -> list[tuple[re.Match[str] | None, list[str]]]:
    """The blocks of *text*, each a line like *heading* and the lines beneath it. In the log the first heading stands
    after who and what the entry is about, its *opening*, and the others may."""
    blocks: list[tuple[re.Match[str] | None, list[str]]] = []
    for line in text.split("\n"):
        found = heading.fullmatch(line.removeprefix(opening)) if blocks or line.startswith(opening) else None
        if found or not blocks:
            blocks.append((found, [] if found else [line]))
        else:
            blocks[-1][1].append(line)
    return blocks
