"""Every rule of the specifications has one number of its own, and nothing cites a missing one.

Issue #1129. The specifications number their rules, and so does the architecture (#1105). The rest
of the repository cites them by number alone, thousands of times. A number given to two rules, or
withdrawn with a citation left behind, sends a reader to the wrong rule or to none, and nothing else
would notice.

What this cannot see is a withdrawn number given to another rule later, since a specification keeps
no list of the numbers it withdrew: `CLAUDE.md`, "Specification rules", forbids it.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.support.current_documents import ROOT, current_text_paths

#: The specifications, whose every line is a rule and carries a number.
SPECIFICATIONS = sorted((ROOT / "docs" / "wip-specs").glob("*.md"))

#: Every document that numbers its rules in this form. One that keeps prose beside its rules joins
#: here and not above, so that its numbers count while its prose needs none. What else the
#: architecture's rules are held to is `test_architecture_rule_numbers.py`'s.
RULE_DOCUMENTS = [*SPECIFICATIONS, ROOT / "docs" / "design" / "architecture.md"]

#: The files outside the documents, the source and the tests that cite a rule: the instructions
#: people and agents work from, and the tools' settings.
INSTRUCTIONS = sorted(
    path
    for pattern in (
        "*.md", ".importlinter", "*.toml", "*.ini", "tools/*.py",
        ".claude/agents/*.md", ".claude/skills/*/*.md", ".claude/workflows/*.js",
    )
    for path in ROOT.glob(pattern)
)

#: A line that states a rule: a bullet, at any depth, opening with its number. Two old rules carry a
#: letter after theirs; a new rule takes a number of its own (`CLAUDE.md`, "Specification rules").
RULE = re.compile(r"\s*- \[([A-Z]{3}-[A-Z]{3}-\d{3}[a-z]?)\] (\S.*)")

#: What the line of a withdrawn rule reads where it is kept, so that its number is not taken again.
WITHDRAWN = re.compile(r"Withdrawn\.?\s*")

#: The square brackets a citation opens. Any other number of three figures in them leans on the
#: citation before it, however the two are joined: "[RES-REV-096 to 132]" cites two rules. An issue's
#: number, as in "#482", does not.
BRACKETS = re.compile(r"\[(?=[A-Z]{3}-[A-Z]{3}-\d)[^\[\]]*\]")
IN_BRACKETS = re.compile(r"\b([A-Z]{3}-[A-Z]{3}-)(\d+[a-z]?)\b|(?<!#)\b(\d{3}[a-z]?)\b")

#: A citation outside brackets, with any that lean on it, a line break between them or not. Here a
#: number leans only where it opens with a nought, which tells it from a quantity: "RES-SUB-003 to
#: 005" cites two rules, and "RES-SUB-003 and 100 drivers" one.
IN_TEXT = re.compile(
    r"\b([A-Z]{3}-[A-Z]{3}-)(\d+[a-z]?)\b"
    r"((?:(?:[\s#:]*(?:,|;|/|–|\.\.)[\s#:]*(?:(?:and|or)[\s#:]+)?|[\s#:]+(?:and|or|to|through)[\s#:]+)"
    r"(?<!#)0\d{2}[a-z]?\b)*)"
)


def _numbers(text: str) -> list[str]:
    """The number of every rule, one withdrawn and kept in its place included."""
    return [match[1] for line in text.splitlines() if (match := RULE.match(line))]


def _rules_in_force(text: str) -> set[str]:
    """The number of every rule a citation may name."""
    matches = (RULE.match(line) for line in text.splitlines())
    return {match[1] for match in matches if match and not WITHDRAWN.fullmatch(match[2])}


def _unnumbered(text: str) -> list[str]:
    """The lines that are neither blank, a heading, a table's row nor a numbered rule."""
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "|")) and not RULE.match(line)
    ]


def _cited(text: str) -> Iterator[str]:
    """The number of every rule *text* cites. The line kept in a withdrawn rule's place holds its
    number and cites nothing."""
    text = "\n".join(
        line
        for line in text.splitlines()
        if not ((rule := RULE.match(line)) and WITHDRAWN.fullmatch(rule[2]))
    )
    for brackets in BRACKETS.findall(text):
        section = ""
        for opening, number, leaning in IN_BRACKETS.findall(brackets):
            section = opening or section
            yield section + (number or leaning)
    for section, number, leaning in IN_TEXT.findall(BRACKETS.sub(" ", text)):
        yield section + number
        for short in re.findall(r"\d{3}[a-z]?", leaning):
            yield section + short


def _citing_paths() -> list[Path]:
    artwork = (ROOT / "resources" / "defaults").rglob("*.svg")
    return sorted(
        {*current_text_paths(), *(ROOT / "tests").rglob("*.py"), *artwork, *INSTRUCTIONS}
    )


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_no_number_is_given_to_two_rules():
    counts = Counter(number for path in RULE_DOCUMENTS for number in _numbers(_read(path)))

    assert counts, "no numbered rule was found"
    assert sorted(number for number, count in counts.items() if count > 1) == []


def test_every_rule_has_a_number():
    unnumbered = [
        f"{path.name}: {line}" for path in SPECIFICATIONS for line in _unnumbered(_read(path))
    ]

    assert unnumbered == []


def test_every_number_cited_is_a_rule_in_force():
    """In the specifications themselves, the design files, the guides, the README, the manual
    end-to-end specs, the source, the tests, the shipped artwork, and the instructions people and
    agents work from."""
    rules = {rule for path in RULE_DOCUMENTS for rule in _rules_in_force(_read(path))}
    missing = sorted(
        {
            f"{path.relative_to(ROOT).as_posix()} cites {rule}"
            for path in _citing_paths()
            for rule in _cited(_read(path))
            if rule not in rules
        }
    )

    assert missing == []


# The numbers below are put together as the tests run, so that the test above does not read this
# file as citing them.
_SECTION = "-".join(("ABC", "XYZ"))


def test_a_number_given_twice_is_seen_at_any_depth():
    text = f"- [{_SECTION}-001] One.\n  - [{_SECTION}-001] Two.\n- [{_SECTION}-002a] Three."

    assert _numbers(text) == [f"{_SECTION}-001", f"{_SECTION}-001", f"{_SECTION}-002a"]


def test_a_withdrawn_rule_keeps_its_number_and_may_not_be_cited():
    text = f"- [{_SECTION}-001] Withdrawn cars shall be listed.\n- [{_SECTION}-002] Withdrawn."

    assert _numbers(text) == [f"{_SECTION}-001", f"{_SECTION}-002"]
    assert _rules_in_force(text) == {f"{_SECTION}-001"}
    assert list(_cited(text)) == [f"{_SECTION}-001"]
    assert list(_cited(f"as [{_SECTION}-002] had it")) == [f"{_SECTION}-002"]


def test_a_line_without_a_number_is_seen():
    """A bullet at any depth and a loose line are; a heading, a table's row and a blank are not."""
    text = f"## Heading\n\n| a | b |\n- [{_SECTION}-001] One.\n  - Two.\nThree.\n- [{_SECTION}-1] Four."

    assert _unnumbered(text) == ["- Two.", "Three.", f"- [{_SECTION}-1] Four."]


@pytest.mark.parametrize(
    ("text", "cited"),
    [
        (f"as [{_SECTION}-001] has it", ["001"]),
        (f"[{_SECTION}-001, {_SECTION}-002a]", ["001", "002a"]),
        (f"[{_SECTION}-003 to 005]", ["003", "005"]),
        (f"[{_SECTION}-003, 004 and 007]", ["003", "004", "007"]),
        (f"[{_SECTION}-003 to\n    #: 005]", ["003", "005"]),
        (f"[{_SECTION}-096..132]", ["096", "132"]),
        (f"[{_SECTION}-003, #482]", ["003"]),
        (f"{_SECTION}-003..005, and 007b", ["003", "005", "007b"]),
        (f"{_SECTION}-003 to\n#: 005", ["003", "005"]),
        (f"{_SECTION}-07 is too short to be a number", ["07"]),
        (f"[{_SECTION}-003], 200 characters", ["003"]),
        (f"by {_SECTION}-003, 200 characters and 100 drivers", ["003"]),
    ],
    ids=[
        "one",
        "two",
        "a range",
        "a list",
        "a range wrapped in a comment",
        "a range past 100",
        "an issue beside a rule",
        "a range and a list outside brackets",
        "a wrapped range outside brackets",
        "malformed",
        "a quantity after brackets",
        "a quantity in the text",
    ],
)
def test_each_number_a_citation_names_is_read(text: str, cited: list[str]):
    assert list(_cited(text)) == [f"{_SECTION}-{number}" for number in cited]
