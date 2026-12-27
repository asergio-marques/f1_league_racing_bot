"""Every rule of the specifications has one number of its own, and nothing cites a missing one.

Issue #1129. The specifications number their rules, and the rest of the repository cites them by
number alone, thousands of times. A number given to two rules, or withdrawn with a citation left
behind, sends a reader to the wrong rule or to none, and nothing else would notice.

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

#: The documents whose rules are numbered. Another document that numbers its rules in the same form
#: joins them here.
RULE_DOCUMENTS = sorted((ROOT / "docs" / "wip-specs").glob("*.md"))

#: A line that states a rule: a bullet, at any depth, opening with its number. A rule split out of
#: another may carry a letter after its number.
RULE = re.compile(r"\s*- \[([A-Z]{3}-[A-Z]{3}-\d{3}[a-z]?)\] \S")

#: A citation, with any that lean on it, a line break between them or not: "RES-SUB-003 to 005" cites
#: two rules. A number leaning on another opens with its nought, which tells it from a quantity that
#: follows a citation.
CITATION = re.compile(
    r"\b([A-Z]{3}-[A-Z]{3}-)(\d+[a-z]?)\b((?:(?:,\s+|\s+(?:and|or|to)\s+|–)0\d{2}\b)*)"
)


def _rules(text: str) -> list[str]:
    return [match[1] for line in text.splitlines() if (match := RULE.match(line))]


def _unnumbered(text: str) -> list[str]:
    """The lines that are neither blank, a heading, a table's row nor a numbered rule."""
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "|")) and not RULE.match(line)
    ]


def _cited(text: str) -> Iterator[str]:
    for section, number, leaning in CITATION.findall(text):
        yield section + number
        for short in re.findall(r"\d{3}", leaning):
            yield section + short


def _citing_paths() -> list[Path]:
    return sorted({*current_text_paths(), *(ROOT / "tests").rglob("*.py")})


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_no_number_is_given_to_two_rules():
    counts = Counter(rule for path in RULE_DOCUMENTS for rule in _rules(_read(path)))

    assert counts, "no numbered rule was found in the specifications"
    assert sorted(rule for rule, count in counts.items() if count > 1) == []


def test_every_rule_has_a_number():
    unnumbered = [
        f"{path.name}: {line}" for path in RULE_DOCUMENTS for line in _unnumbered(_read(path))
    ]

    assert unnumbered == []


def test_every_number_cited_is_a_rule():
    """In the specifications themselves, the design files, the guides, the README, the manual
    end-to-end specs, the source and the tests."""
    rules = {rule for path in RULE_DOCUMENTS for rule in _rules(_read(path))}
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

    assert _rules(text) == [f"{_SECTION}-001", f"{_SECTION}-001", f"{_SECTION}-002a"]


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
        (f"[{_SECTION}-003 to\n    005]", ["003", "005"]),
        (f"{_SECTION}-07 is too short to be a number", ["07"]),
        (f"by {_SECTION}-003, 200 characters and 100 drivers", ["003"]),
    ],
    ids=["one", "two", "a range", "a list", "a wrapped range", "malformed", "a quantity"],
)
def test_each_number_a_citation_names_is_read(text: str, cited: list[str]):
    assert list(_cited(text)) == [f"{_SECTION}-{number}" for number in cited]
