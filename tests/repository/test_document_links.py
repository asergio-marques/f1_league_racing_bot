"""Every link from one of the repository's documents to another leads somewhere.

Issue #1098. The guides, the README, the design files and the instructions send a reader to each
other by file and by heading. GitHub shows a link to a heading since renamed or moved as any other,
and opens the document at its top, so a broken one is noticed only by the reader it fails.

A link to a file with no heading is held to the file alone.
"""
from __future__ import annotations

import re
from collections import Counter
from functools import cache
from pathlib import Path

import pytest

from tests.support.current_documents import ROOT, current_text_paths

#: `](target)`, a title after the target left out.
LINK = re.compile(r"\]\(([^)\s]+)(?:\s[^)]*)?\)")
FENCED = re.compile(r"^[ \t]*```.*?^[ \t]*```", re.MULTILINE | re.DOTALL)
HEADING = re.compile(r"^#{1,6} +(.+?)\s*$", re.MULTILINE)


def _documents() -> list[Path]:
    """The current documents, and those beside them that a league, a host or an agent reads."""
    beside = [
        ROOT / "CLAUDE.md",
        ROOT / "CONTRIBUTING.md",
        ROOT / "resources" / "README.md",
        ROOT / "resources" / "defaults" / "templates" / "README.md",
        *(ROOT / ".claude" / "agents").glob("*.md"),
        *(ROOT / ".claude" / "skills").glob("*/SKILL.md"),
    ]
    current = [path for path in current_text_paths() if path.suffix == ".md"]
    return sorted({*current, *beside})


@cache
def _prose(path: Path) -> str:
    """The document without its fenced blocks, whose `#` lines and brackets are not markdown."""
    return FENCED.sub("", path.read_text(encoding="utf-8"))


def _slug(heading: str) -> str:
    """The anchor GitHub gives *heading*: its text in lower case, punctuation dropped, each space
    a hyphen."""
    shown = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    return re.sub(r"[^\w\- ]", "", shown.lower()).replace(" ", "-")


@cache
def _anchors(path: Path) -> frozenset[str]:
    """Every heading's anchor, a repeated heading's numbered from its second on."""
    seen: Counter[str] = Counter()
    anchors = set()
    for heading in HEADING.findall(_prose(path)):
        slug = _slug(heading)
        anchors.add(f"{slug}-{seen[slug]}" if seen[slug] else slug)
        seen[slug] += 1
    return frozenset(anchors)


def _broken_links(path: Path) -> list[str]:
    broken = []
    for link in LINK.findall(_prose(path)):
        if re.match(r"[a-z]+:", link):
            continue
        file, _, anchor = link.partition("#")
        target = (path.parent / file).resolve() if file else path
        if not target.exists():
            broken.append(f"{link}: no such file")
        elif anchor and target.suffix == ".md" and anchor not in _anchors(target):
            broken.append(f"{link}: no such heading")
    return broken


@pytest.mark.parametrize("path", _documents(), ids=lambda path: str(path.relative_to(ROOT)))
def test_every_link_leads_to_a_file_and_a_heading_that_exist(path: Path):
    assert _broken_links(path) == []


def test_a_link_to_a_missing_file_or_heading_is_found(tmp_path):
    """A guard on the guard: links it could not read would all pass."""
    (tmp_path / "guide.md").write_text(
        "# `/a b` — Do it\n\n## Twice\n\n## Twice\n\n```\n# not a heading\n```\n", encoding="utf-8"
    )
    page = tmp_path / "page.md"
    page.write_text(
        "[a](guide.md#a-b--do-it) [b](guide.md#twice-1) [c](guide.md) [d](https://x.org/#y)\n"
        "[e](gone.md) [f](guide.md#not-a-heading) [g](#nowhere)\n",
        encoding="utf-8",
    )

    assert _broken_links(page) == [
        "gone.md: no such file",
        "guide.md#not-a-heading: no such heading",
        "#nowhere: no such heading",
    ]
