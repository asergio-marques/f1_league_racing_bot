"""Text the bot sends, fitted to what Discord accepts.

A Discord message holds 2,000 characters. A post's text is divided between its pieces
(`messages_of`), so that a line stays whole. The log channel's router splits a record longer than
that, and a reply to a member is split the same way, so a long list — the bad lines of a paste,
a season's refusals — reaches its reader whole and in order rather than cut off or refused. A
fenced listing is split on whole lines, its header on every page, and a moment is written as
Discord's own timestamp, which each reader sees in their own time zone. Discord's mention syntax
sits here too, as pattern text for code that finds a mention inside a longer text, and so does the
code span that shows a text as it was written (`as_written`).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import datetime

#: A user mention, ``<@123>`` or ``<@!123>``, and a role mention, ``<@&123>``, as pattern text
#: for code that finds them inside a longer text. The id is the one group each captures.
USER_MENTION = r"<@!?(\d+)>"
ROLE_MENTION = r"<@&(\d+)>"
#: Where either of them begins, which a line too long for one message is divided before.
_A_MENTION = re.compile(f"{USER_MENTION}|{ROLE_MENTION}")

#: Discord refuses a message body over 2000 characters with a 400.
DISCORD_MESSAGE_LIMIT = 2000
#: What a message of a divided text holds at most.
_DIVIDED_LIMIT = 1990

#: How one line too long for a message is cut into parts of at most the limit.
_Cut = Callable[[str, int], list[str]]

#: A code span in one backtick or, round a text that holds one (`as_written`), in two, the fence
#: its first group and what it holds its second; an escaped backtick opens none, and no span
#: crosses a line.
CODE_SPAN = re.compile(r"(?<![\\`])(`{1,2})(?!`)(.+?)(?<!`)\1(?!`)")


def messages_of(text: str | Sequence[str]) -> list[str]:
    """The messages a post of *text* needs, in order.

    *text* is a list of pieces, or one string, which counts as its lines, each with the lines
    indented beneath it. Pieces are joined by a line break, an empty piece being a blank line.

    A text of up to 2,000 characters is one message, as it is. A longer one is divided between
    pieces, as many to a message as fit in 1,990 characters. Only a piece too long for one
    message is itself divided: between the lines beneath it, and a single line before a mention,
    so that a name written after a mention stays beside it, else at a space, else at the limit.
    """
    whole = text if isinstance(text, str) else "\n".join(text)
    if len(whole) <= DISCORD_MESSAGE_LIMIT:
        return [whole]
    if isinstance(text, str):
        pieces = _entries(text.split("\n"))
    else:
        pieces = [piece.split("\n") for piece in text]
    parts = _pack(pieces, _DIVIDED_LIMIT, "", _cut_between_words)
    return [part.strip("\n") for part in parts if part.strip()]


def fits_one_chunk(content: str) -> bool:
    """Whether `chunk_message` gives *content* back as one message."""
    return len(content) <= _DIVIDED_LIMIT


def chunk_message(
    content: str, limit: int = _DIVIDED_LIMIT, *, records: bool = False
) -> list[str]:
    """Split *content* into chunks that fit within Discord's message limit.

    By default a chunk ends at a line break. With *records* the content is blocks joined by
    blank lines, and a chunk ends only between blocks, so a list whose entries run to several
    lines is never cut through one entry. A single block longer than *limit* is divided between
    its entries, a line with the lines indented beneath it, so an output is never parted from
    the reasons below it; only one line longer than *limit* alone is cut at *limit*.
    """
    if len(content) <= limit:
        return [content]
    if records:
        return _chunk_records(content, limit)
    chunks: list[str] = []
    while content:
        if len(content) <= limit:
            chunks.append(content)
            break
        split_at = content.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(content[:split_at])
        content = content[split_at:].lstrip("\n")
    return chunks


def _chunk_records(content: str, limit: int) -> list[str]:
    """Pack the blank-line-joined blocks of *content* into chunks of at most *limit*."""
    chunks: list[str] = []
    current = ""
    for block in content.split("\n\n"):
        if len(block) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_chunk_entries(block, limit))
        elif not current:
            current = block
        elif len(current) + 2 + len(block) <= limit:
            current = f"{current}\n\n{block}"
        else:
            chunks.append(current)
            current = block
    if current:
        chunks.append(current)
    return chunks


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _entries(lines: list[str]) -> list[list[str]]:
    """Group *lines* into entries: a line, and the lines after it indented more deeply than the
    first of *lines*."""
    level = _indent(lines[0])
    groups: list[list[str]] = []
    for line in lines:
        if groups and _indent(line) > level:
            groups[-1].append(line)
        else:
            groups.append([line])
    return groups


def _chunk_entries(block: str, limit: int) -> list[str]:
    """Divide one block longer than *limit* between its entries, joined by line breaks.

    Whole entries are packed into each part. An entry too long for a part of its own keeps its
    first line on the first of its parts and is divided between its own deeper entries the same
    way, so a heading over outputs divides between the outputs and an output between its
    reasons. Only a single line longer than *limit* is cut, at *limit*, since no message can
    hold it whole.
    """
    return _divide(block.split("\n"), limit, _cut_at_limit)


def _cut_at_limit(line: str, limit: int) -> list[str]:
    return [line[i : i + limit] for i in range(0, len(line), limit)]


def _cut_between_words(line: str, limit: int) -> list[str]:
    """Cut *line* into parts of at most *limit*: before the last mention that leaves one, else at
    the last space, else at the limit."""
    parts: list[str] = []
    while len(line) > limit:
        #: A cut falls after the line's indentation, so that no part is blank.
        first = len(line) - len(line.lstrip(" ")) + 1
        mentions = [m.start() for m in _A_MENTION.finditer(line) if first <= m.start() <= limit]
        at = mentions[-1] if mentions else line.rfind(" ", first, limit + 1)
        if at < 0:
            at = limit
        parts.append(line[:at].rstrip(" "))
        line = line[at:].lstrip(" ")
    if line:
        parts.append(line)
    return parts


def _divide(lines: list[str], limit: int, cut: _Cut) -> list[str]:
    groups = _entries(lines)
    if len(groups) > 1:
        return _pack(groups, limit, "", cut)
    if len(lines) == 1:
        return cut(lines[0], limit)
    head = lines[0]
    if len(head) > limit:
        pieces = _divide([head], limit, cut)
        return [*pieces[:-1], *_pack(_entries(lines[1:]), limit, pieces[-1], cut)]
    return _pack(_entries(lines[1:]), limit, head, cut)


def _pack(groups: list[list[str]], limit: int, current: str, cut: _Cut) -> list[str]:
    """Pack *groups* after *current*, the text already open, into parts of at most *limit*."""
    parts: list[str] = []
    for group in groups:
        text = "\n".join(group)
        if current and len(current) + 1 + len(text) <= limit:
            current = f"{current}\n{text}"
            continue
        if current:
            parts.append(current)
        if len(text) <= limit:
            current = text
        else:
            pieces = _divide(group, limit, cut)
            parts.extend(pieces[:-1])
            current = pieces[-1]
    if current:
        parts.append(current)
    return parts


_BACKTICKS = re.compile(r"`+")
_FORMATTING = re.compile(r"([\\`*_~|])")


def as_written(text: str) -> str:
    """*text*, a member's name or another text a person chose, in a code span, so that Discord
    shows it as it is written: ``_liam_`` keeps its underscores.

    A text holding a backtick takes a fence of two, with a space inside it where the text begins or
    ends on a backtick, which Discord does not show. A text neither fence fits, since it holds a
    run of one and a run of two, has its formatting escaped instead: three backticks would open a
    code block.
    """
    runs = {len(run) for run in _BACKTICKS.findall(text)}
    if not runs:
        return f"`{text}`"
    fence = next((fence for fence in ("``", "`") if len(fence) not in runs), None)
    if fence is None:
        return _FORMATTING.sub(r"\\\1", text)
    before = " " if text.startswith("`") else ""
    after = " " if text.endswith("`") else ""
    return f"{fence}{before}{text}{after}{fence}"


def discord_ts(dt: datetime, fmt: str = "F") -> str:
    """Return a Discord dynamic timestamp string ``<t:UNIX:fmt>``.

    ``dt`` is an aware moment.  ``fmt`` defaults to ``"F"``
    (long date + time, e.g. "Wednesday, 4 April 2026 20:00").
    Common format codes: ``F`` full, ``f`` short, ``R`` relative, ``D`` date.
    """
    return f"<t:{int(dt.timestamp())}:{fmt}>"


def paginate_fenced(
    header: str,
    body_lines: "list[str]",
    footer: str = "",
    limit: int = DISCORD_MESSAGE_LIMIT,
) -> "list[str]":
    """Split a fenced listing into messages that each fit Discord's limit.

    A listing that grows with the league — a roster, a division's drivers — outgrows one
    message eventually, and Discord answers the whole command with a 400 rather than
    truncating, so the manager gets no listing at all. Splitting on whole lines keeps
    each page a valid table: a page break inside a row, or inside the ``` fence, would
    render as garbage.

    *header* is repeated on every page so a page read on its own still says what it is;
    *footer* is placed on the last page only, since it usually explains what to do with
    the whole listing. Both sit outside the fence. A single line too long to fit even
    alone is emitted on its own page rather than dropped — it will be truncated by
    Discord, but one mangled row beats losing the listing.

    Returns at least one page, even for an empty *body_lines*, so a caller can always
    send ``pages[0]``.
    """
    fence_cost = len("```\n\n```")
    pages: list[str] = []
    current: list[str] = []

    def _render(lines: list[str], with_footer: bool) -> str:
        page = f"{header}\n```\n" + "\n".join(lines) + "\n```"
        if with_footer and footer:
            page += f"\n{footer}"
        return page

    # The footer only ever lands on the final page, but its length has to be reserved
    # while filling, or the last page overflows exactly when the footer is added.
    budget = limit - len(header) - fence_cost - 1
    footer_budget = budget - (len(footer) + 1 if footer else 0)

    for line in body_lines:
        candidate = current + [line]
        used = sum(len(item) + 1 for item in candidate)
        if current and used > budget:
            pages.append(_render(current, with_footer=False))
            current = [line]
        else:
            current = candidate

    # Whatever is left is the last page, and it is the one carrying the footer — so it is
    # measured against the tighter budget and split once more if the footer will not fit.
    used = sum(len(item) + 1 for item in current)
    if current and used > footer_budget and len(current) > 1:
        pages.append(_render(current[:-1], with_footer=False))
        current = current[-1:]

    pages.append(_render(current, with_footer=True))
    return pages
