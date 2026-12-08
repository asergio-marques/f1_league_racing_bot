"""`chunk_message` fitting text to Discord's message limit, by line and by record.

A list whose entries run to several lines each — `/signup unassigned list`, one block per
driver — is read a record at a time, so a part that ended halfway through a driver would hand
the reader half of one driver's details in one message and the rest in the next. Records mode
takes blocks joined by blank lines and splits only between them; a block too long for one
message is divided between its entries, a line with the lines indented beneath it (#802).
"""
from __future__ import annotations

import pytest

from leaguebot.utils.messages import chunk_message


def test_records_are_divided_only_between_records():
    """Twelve four-line records of about 250 characters, about 3,000 characters joined: the
    parts each fit the limit, each holds whole records only, and rejoined they are the text."""
    records = [
        f"**#{n}** **Driver {n}** (`{100000 + n}`)\n"
        f"  Platform: Steam | Type: Full time | Lap total: 1:23.456\n"
        f"  Available: {', '.join(['Saturday 20:00 UTC'] * 5)}\n"
        f"  Teams: Ferrari, McLaren | Teammate: Driver {n + 1}"
        for n in range(1, 13)
    ]
    content = "\n\n".join(records)

    parts = chunk_message(content, records=True)

    assert len(parts) > 1
    assert all(len(part) <= 1990 for part in parts)
    assert all(set(part.split("\n\n")) <= set(records) for part in parts)
    assert "\n\n".join(parts) == content


def _aspect_block() -> str:
    """The Output aspects section as `/images config view` writes it: a heading, then twelve
    outputs at two spaces, each with two `↳` reasons at six, about 2,050 characters."""
    lines = ["**Output aspects**"]
    for n in range(1, 13):
        lines += [
            f"  ⚠️ Output {n:02d}",
            f"      ↳ Reason {n:02d}a: " + "r" * 56,
            f"      ↳ Reason {n:02d}b: " + "s" * 56,
        ]
    return "\n".join(lines)


def _deep_entry_block() -> str:
    """One output at two spaces whose reasons alone pass the limit: fourteen `↳` reasons at six,
    each with two steps at ten beneath it, about 2,500 characters."""
    lines = ["  ⚠️ Output"]
    for n in range(1, 15):
        lines += [
            f"      ↳ Reason {n:02d}",
            f"          Step {n:02d}a: " + "t" * 60,
            f"          Step {n:02d}b: " + "u" * 60,
        ]
    return "\n".join(lines)


def _units(text: str, deep: int) -> list[str]:
    """*text* cut before every line indented less than *deep*: each unit is such a line with the
    lines indented *deep* or more that follow it."""
    units: list[str] = []
    for line in text.split("\n"):
        if units and len(line) - len(line.lstrip(" ")) >= deep:
            units[-1] += "\n" + line
        else:
            units.append(line)
    return units


@pytest.mark.parametrize(
    "block, deep",
    [
        pytest.param(
            _aspect_block(),
            6,
            id="a heading over outputs and their reasons",
        ),
        pytest.param(
            _deep_entry_block(),
            10,
            id="one output whose reasons alone pass the limit",
        ),
    ],
)
def test_a_record_too_long_for_one_message_is_divided_between_its_entries(block, deep):
    """A single record longer than one message, in records mode: it is divided between its
    entries (a line with the lines indented beneath it), never through one; its first line opens
    the first part, every part fits the limit, and the parts rejoined by line are the record."""
    parts = chunk_message(block, records=True)

    assert len(parts) > 1
    assert all(len(part) <= 1990 for part in parts)
    assert parts[0].split("\n")[0] == block.split("\n")[0]
    assert not any(part.startswith(" " * deep) for part in parts), [p[:40] for p in parts]
    assert all(set(_units(part, deep)) <= set(_units(block, deep)) for part in parts)
    assert "\n".join(parts) == block


def _long_reason_block() -> str:
    """A heading, then three outputs at two spaces each with a `↳` reason at six, the middle
    output's reason 2,100 characters on its own."""
    return "\n".join(
        [
            "**Output aspects**",
            "  ⚠️ Output A",
            "      ↳ Reason A: " + "w" * 56,
            "  ⚠️ Output B",
            "      ↳ Reason B: " + "v" * 2082,
            "  ⚠️ Output C",
            "      ↳ Reason C: " + "y" * 56,
        ]
    )


def _long_heading_block() -> str:
    """A heading 2,100 characters on its own, then three outputs at two spaces beneath it, each
    with a `↳` reason at six."""
    return "\n".join(
        [
            "**Output aspects** " + "h" * 2081,
            "  ⚠️ Output A",
            "      ↳ Reason A: " + "w" * 56,
            "  ⚠️ Output B",
            "      ↳ Reason B: " + "x" * 56,
            "  ⚠️ Output C",
            "      ↳ Reason C: " + "y" * 56,
        ]
    )


@pytest.mark.parametrize(
    "block",
    [
        pytest.param(_long_reason_block(), id="a reason too long for one message"),
        pytest.param(_long_heading_block(), id="a first line too long with lines beneath it"),
    ],
)
def test_a_line_too_long_for_one_message_alone_is_the_only_thing_cut(block):
    """One record, in records mode, holding one line longer than a message on its own. Every
    part fits the limit, the record's first line (as much of it as fits) opens the first part,
    every other line arrives whole within one part, and every character of the record arrives
    once, in order: only the over-long line is cut."""
    long_lines = [line for line in block.split("\n") if len(line) > 1990]

    parts = chunk_message(block, records=True)

    assert all(len(part) <= 1990 for part in parts)
    assert parts[0].split("\n")[0] == block.split("\n")[0][:1990]
    for line in block.split("\n"):
        if line not in long_lines:
            assert any(line in part.split("\n") for part in parts), line[:40]
    assert "".join(parts).replace("\n", "") == block.replace("\n", "")
