"""The marks `/season status` writes, and the reading of its reply into divisions, rounds and lines,
for the tests that read the status: the command's own and the service's that builds it.

The marks are the reply mock-up the owner accepted (2026-12-15), emoji beside the words, never
instead of them. A reply is read as blocks apart by blank lines: the season's heading, a line per
division, then a block per round, its number, track and date first and its modules' lines beneath.
"""
from __future__ import annotations

from datetime import datetime

from leaguebot.utils.messages import discord_ts

NEXT = "➡️"
CALLED_OFF = "\U0001f6ab"
DONE = "✅"
DUE = "⏳"
PASSED_OVER = "⏭️"
NO_TIMER = "⚠️"
BY_ADVANCE = "\U0001f9ea"
FORECASTS = "\U0001f326️ Forecasts"
CHECK_IN = "\U0001f4cb Check-in"
RESULTS = "\U0001f3c1 Results"
#: The line results hands back for each round while it is off: the round's start alone.
ROUND_START = "\U0001f3c1 Round start"
NOT_CALLED_YET = "\U0001f4a4 not called yet"
OPEN = "\U0001f4ec open"
CLOSED = "\U0001f510 closed"
CLEARED = "\U0001f9f9 cleared"
NOT_OPEN_YET = "\U0001f512 not open yet"
TO_ENTER = "✍️ results to enter"
IN_REPORTS = "\U0001f6a9 in reports"
IN_APPEALS = "⚖️ in appeals"
FINAL = "\U0001f3c6 final"
NOT_HELD = "➖"

#: The closing line outside test mode, as the mock-up gives it.
REARM_REMEDY = (
    f"{NO_TIMER} A step marked *no timer* will not happen by itself. Run `/round rearm` for that "
    "round, or ask a league admin for `/season rearm` to arm every round again."
)


def ts(moment: datetime) -> str:
    """*moment* as the status writes a date: a Discord timestamp."""
    return discord_ts(moment)


def division_line(reply: str, name: str) -> str:
    """The line of the division *name*."""
    [line] = [line for line in reply.splitlines() if line.startswith(f"**{name}**")]
    return line


def round_blocks(reply: str, division: str) -> list[list[str]]:
    """The blocks of *division*'s rounds, in the order the reply lists them, each its lines with
    their indentation stripped."""
    blocks: list[list[str]] = []
    current = None
    for block in reply.split("\n\n"):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if lines[0].startswith("**Round "):
            if current == division:
                blocks.append(lines)
        elif lines[0].startswith("**") and not lines[0].startswith("**Season "):
            current = lines[0][2:].split("**", 1)[0]
    return blocks


def round_block(reply: str, division: str, number: int) -> list[str]:
    """The block of *division*'s round *number*."""
    [block] = [
        b for b in round_blocks(reply, division) if b[0].startswith(f"**Round {number}**")
    ]
    return block


def module_line(block: list[str], heading: str) -> str:
    """The line of *block*'s round headed *heading*."""
    [line] = [line for line in block[1:] if line.startswith(heading)]
    return line
