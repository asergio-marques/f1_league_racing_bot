"""The constitution's principles are cited by their identifiers, and by nothing older.

Issue #987. The constitution once held fourteen principles in Roman figures, most of them the detailed
rules of one module, and the code cited those rules by address some eight hundred times. The rules
live in the specifications and the design files now, and nineteen general principles are left, each
with an identifier that never changes. An old address leads nowhere, and one that names a principle
that does not exist misleads.

What this cannot see is an old rule cited by its number alone, as in "rule 8", a principle by its
Roman figure alone, as in "(IX)", a version alone, or a section by its title: nothing tells them
from what any other document might say.
"""
from __future__ import annotations

import re
from collections import Counter

import pytest

from tests.repository.test_spec_rule_numbers import INSTRUCTIONS
from tests.support.current_documents import ROOT, current_text_paths

CONSTITUTION = ROOT / "docs" / "constitution.md"

#: The heading of a principle: `### [PRI-008] No half-finished changes`.
PRINCIPLE = re.compile(r"### \[(PRI-\d{3})\] \S")

#: Any number written as a principle's, one of the wrong length included.
CITED = re.compile(r"\bPRI-\d+\b")

#: What breaks a citation over two lines of a docstring, a comment or a document.
LINE_BREAK = re.compile(r"\s*\n\s*(?:#:?\s+|\* )?")

#: An address of the constitution's before it was cut down to its principles.
_ROMAN = r"(?:XI?V|XI{1,3}|VI{1,3}|I?X|I{2,3}|IV|V|I)"
OLD_ADDRESS = re.compile(
    rf"\b[Cc]onstitution,? (?:[Pp]rinciple )?{_ROMAN}\b"
    rf"|\bPrinciples? {_ROMAN}\b"
    rf"|\bprinciples? (?!I\b){_ROMAN}\b"
    rf"|\b{_ROMAN}\.\d+\b"
    rf"|\b{_ROMAN},? (?:[Rr]ule |r)\d+\b"
    r"|\bXI(?:V|II)\b"
    r"|\b[Cc]onstitution v\d"
)


def _texts() -> dict[str, str]:
    """Every file that may cite the constitution, by its path, in the folders that are tracked."""
    paths = {
        *current_text_paths(),
        *INSTRUCTIONS,
        *(ROOT / "tests").rglob("*.py"),
        *(ROOT / "resources" / "defaults").rglob("*.svg"),
        *(ROOT / "resources" / "defaults").rglob("*.md"),
        ROOT / "resources" / "README.md",
    }
    return {
        path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in sorted(paths)
    }


def _headings() -> list[str]:
    text = CONSTITUTION.read_text(encoding="utf-8")
    return [line for line in text.splitlines() if line.startswith("### ")]


def test_every_principle_has_an_identifier_of_its_own():
    headings = _headings()
    identifiers = [match[1] for line in headings if (match := PRINCIPLE.match(line))]

    assert headings, "no principle was found"
    assert [line for line in headings if not PRINCIPLE.match(line)] == []
    assert [identifier for identifier, count in Counter(identifiers).items() if count > 1] == []


def test_every_principle_cited_exists():
    principles = {match[1] for line in _headings() if (match := PRINCIPLE.match(line))}
    missing = [
        f"{path} cites {identifier}"
        for path, text in _texts().items()
        for identifier in sorted(set(CITED.findall(text)) - principles)
    ]

    assert missing == []


def test_nothing_cites_a_principle_by_its_old_number():
    found = [
        f"{path} cites {match[0]}"
        for path, text in _texts().items()
        for match in OLD_ADDRESS.finditer(LINE_BREAK.sub(" ", text))
    ]

    assert found == []


# The addresses below are put together as the tests run, so that the test above does not read this
# file as citing them.
_OLD = "XI" + "V"
_TEN = "X"
_THE = "Constitu" + "tion"
_OF = "Princi" + "ple"


@pytest.mark.parametrize(
    ("text", "seen"),
    [
        (f"({_THE} {_OLD}.13)", True),
        (f"({_THE} IX)", True),
        (f"({_THE} {_TEN}, rule 2)", True),
        (f"{_THE} {_OF} V: a line", True),
        (f"({_OF} {_TEN} rule 6)", True),
        (f"signup channel included (constitution, {_OF} {_TEN},\n        rule 3)", True),
        (f"({_OLD}, rule 8)", True),
        (f"({_OLD} r8)", True),
        (f"({_OLD}.4)", True),
        (f"off ({_THE} {_TEN}.3)", True),
        (f"cannot disagree ({_THE}\n    {_OLD}.7).", True),
        (f"#: be drawn ({_THE}\n#: {_OLD}.7).", True),
        (f"at {_THE.lower()} v" + "7.8.0", True),
        ("the constitution holds the principles [PRI-001]", False),
        ("In principle I would", False),
        ("Phase 1, v1.0.0 and IV fluids", False),
        ("a room 5 x 10", False),
    ],
)
def test_each_form_of_the_old_citation_is_seen(text: str, seen: bool):
    assert bool(OLD_ADDRESS.search(LINE_BREAK.sub(" ", text))) is seen
