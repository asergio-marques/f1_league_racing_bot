"""The code and the tests give their reasons in words, or cite a rule by its number.

Issue #985. The bot was first built from a series of increments, each with documents of its own that
numbered their requirements, tasks and user stories from one. A comment citing such a number could be
followed only by somebody who knew which increment was meant, and by nobody once those documents
were deleted. A specification cited by a line's number goes stale as soon as a line is added above it.

What this cannot see is an increment cited by its bare number, as in "(041)", which nothing tells
from any other number.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.support.current_documents import ROOT

#: The files that hold such a citation as data: this one, and the paths a pull request may change.
EXEMPT = {
    Path(__file__).resolve(),
    ROOT / "tests" / "repository" / "test_check_pr_labels.py",
}

#: A path into the increments' documents, the name of one of those documents, or the number of a
#: requirement, a task or a user story. The specifications' own folder, `docs/wip-specs/`, is not
#: such a path.
SPEC_KIT = re.compile(
    r"(?<![-\w])specs/|\b(?:FR|NFR|SC)-\d+[a-z]?\b|\bT0\d\d\b|\bUS\d\b"
    r"|\bcontracts/|\b(?:quickstart|data-model)\b|\bresearch(?:\.md)? (?:§ ?)?R-?\d"
)

#: A specification named, or "spec" alone, and then a line's number.
LINE_NUMBER = re.compile(
    r"\b(?:core|results|attendance|signup|weather|image|steward|stats|spec|specification)"
    r" :\d{2,4}\b",
    re.IGNORECASE,
)


def _cited(pattern: re.Pattern[str]) -> Iterator[str]:
    for folder in ("src", "tests"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            if path in EXEMPT:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                for match in pattern.finditer(line):
                    yield f"{path.relative_to(ROOT).as_posix()}:{number} cites {match[0]}"


def test_nothing_cites_spec_kit():
    assert list(_cited(SPEC_KIT)) == []


def test_no_specification_is_cited_by_line_number():
    assert list(_cited(LINE_NUMBER)) == []


@pytest.mark.parametrize(
    ("pattern", "text", "seen"),
    [
        (SPEC_KIT, "See specs/040-standings/contracts/posting.md.", True),
        (SPEC_KIT, "validated before it is stored (FR-004a)", True),
        (SPEC_KIT, "no worse informed (SC-006)", True),
        (SPEC_KIT, "Main view (T010, T011)", True),
        (SPEC_KIT, "as a graphic (US2)", True),
        (SPEC_KIT, "what contracts/verification.md forbids", True),
        (SPEC_KIT, "a command can reject on (research R4)", True),
        (SPEC_KIT, "the other half, in quickstart.md", True),
        (SPEC_KIT, "docs/wip-specs/core_specification.md", False),
        (SPEC_KIT, "1, <@100>, T200, N/A, DNS, N/A", False),
        (SPEC_KIT, "2026-02-01T00:00:00+00:00", False),
        (LINE_NUMBER, "the paste is kept (results :261, :358)", True),
        (LINE_NUMBER, "Image :180, a flip resolved when asked", True),
        (LINE_NUMBER, "the results are posted at 12:30", False),
        (LINE_NUMBER, "results: 257 of them", False),
    ],
)
def test_each_form_of_citation_is_seen(pattern, text, seen):
    assert bool(pattern.search(text)) is seen
