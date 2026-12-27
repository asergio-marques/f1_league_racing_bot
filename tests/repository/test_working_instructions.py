"""The instructions people and agents work from say the same thing where they must agree.

Issue #1129. `CLAUDE.md` said that the bot wins over a specification long after the specifications
had been reviewed and held rules the bot was still to follow, and the skills repeated it. What to do
where the two disagree is now written once and repeated word for word, so that nobody corrects a
decided rule because the copy they read had drifted.
"""
from __future__ import annotations

import pytest

from tests.support.current_documents import ROOT

OPENING = "**Where a specification and the bot disagree, neither wins by default.**"
CLOSING = "Never correct either side on your own."


def _instruction(path: str) -> str:
    """What *path* says of a disagreement, whatever its lines are wrapped at."""
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    assert text.count(OPENING) == 1, f"{path} does not say, once, what a disagreement means"
    start = text.index(OPENING)
    return text[start : text.index(CLOSING, start) + len(CLOSING)]


@pytest.mark.parametrize(
    "path",
    [
        ".claude/agents/product-owner.md",
        ".claude/skills/fix-issue/SKILL.md",
        ".claude/skills/fix-issues/SKILL.md",
    ],
)
def test_a_disagreement_is_settled_in_the_same_words_everywhere(path: str):
    assert _instruction(path) == _instruction("CLAUDE.md")
