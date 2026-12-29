"""Where the fault in a picture lies, carried with the words that name it.

A picture that falls back to text, or will not draw, says what puts it right by where its fault
lies, and there are three places: the league's own template or artwork (`LEAGUE`), the bot itself
(`BOT`), and the host that has not installed the converter (`HOST`). The pictures, the postings
and the review's results carry the source as a field (job results are persisted).

On the paths that carry only words, the words carry the source with them: `FaultWords` is a
`str` marked with its `FaultSource`, so it reads, joins and compares as any problem does, and
`source_of` reads the mark back, taking an unmarked string as the league's own refusal. The words
also keep in `reason` why the picture was not drawn, bare of whatever a line puts before it, for
what says it again in words of its own.

Plain data: it imports no Discord and no database.
"""

from __future__ import annotations

from enum import Enum


class FaultSource(str, Enum):
    """Where the fault in a picture lies."""

    LEAGUE = "league"
    BOT = "bot"
    HOST = "host"


class FaultWords(str):
    """The words for a picture's fault, marked with where it lies in `source`, *reason* being why
    the picture was not drawn: the words themselves where none is given.

    Formatting or joining one gives a plain string, with the mark gone, which `source_of` then
    reads as the league's: hand the words on whole, or keep the source beside what is built."""

    source: FaultSource
    reason: str

    def __new__(
        cls, words: str, source: FaultSource, *, reason: str | None = None
    ) -> FaultWords:
        marked = super().__new__(cls, words)
        marked.source = source
        marked.reason = str(words if reason is None else reason)
        return marked


def source_of(words: str) -> FaultSource:
    """Where the fault named by *words* lies: its mark, or `LEAGUE` for a plain string."""
    return words.source if isinstance(words, FaultWords) else FaultSource.LEAGUE
