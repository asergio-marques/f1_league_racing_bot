"""How a refusal sets out the mistakes it gives (#975).

One helper, so that an amendment's refusal and the points import's log line read alike, and a long
list divides between two messages only between mistakes, unless one is longer than a message by
itself: a long text is divided at its line breaks.

It lives in the results module's ``utils`` because only results uses it.
"""
from __future__ import annotations

from collections.abc import Sequence


def on_one_line(mistake: str) -> str:
    """*mistake* on one line, a line break inside it becoming a space."""
    return " ".join(mistake.splitlines())


def under_heading(heading: str, mistakes: Sequence[str]) -> str:
    """*mistakes* under *heading*: a single one stays on the heading's line, as it is written;
    several go one per line beneath, each led by ``- `` and on one line."""
    if len(mistakes) == 1:
        return f"{heading} {mistakes[0]}"
    listed = "\n".join(f"- {on_one_line(mistake)}" for mistake in mistakes)
    return f"{heading}\n{listed}"
