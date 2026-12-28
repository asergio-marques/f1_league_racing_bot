"""What a check is, and how it says what it found.

**Where today's code breaks a rule, the breach is listed**, in the `KNOWN_...` table above its check,
with the issue that will fix it. A check fails in two ways: when a breach appears that is not listed,
and when a listed breach has gone but its line is still here. So each list can only get shorter. Fix a
breach and delete (or lower) its line in the same commit.

A breach is counted per function, as ``(file, function): (how many, issue)``. The file is relative to
the package, `src/leaguebot/`, and the function is its dotted name inside the file (``Class.method``,
``outer.inner``), or ``<module>`` for code at the top level of the file.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass

#: A list of today's breaches, as the module's docstring says.
Known = Mapping[tuple[str, str], tuple[int, str]]


@dataclass(frozen=True)
class Check:
    """One check: the *name* it is reported and cited by, the *rules* it holds, by number, and the
    function that gives back a line for each breach, none where the rules are kept."""

    name: str
    rules: tuple[str, ...]
    run: Callable[[], list[str]]


#: Every check of the bot's own, in the order they are declared.
CHECKS: list[Check] = []


def check(name: str, *rules: str) -> Callable[[Callable[[], list[str]]], Callable[[], list[str]]]:
    """Declare the function beneath as the check *name*, holding *rules*."""

    def declare(run: Callable[[], list[str]]) -> Callable[[], list[str]]:
        CHECKS.append(Check(name, rules, run))
        return run

    return declare


def compare(found: Counter[tuple[str, str]], known: Known) -> list[str]:
    """A line for each breach of *found* not in *known*, and for each line of *known* that no longer
    matches."""
    new = [
        f"{file} :: {function}: {count} found, {known.get((file, function), (0, ''))[0]} listed"
        for (file, function), count in sorted(found.items())
        if count > known.get((file, function), (0, ""))[0]
    ]
    gone = [
        f"{file} :: {function}: {found.get((file, function), 0)} found, {listed} listed ({issue}); "
        "fixed, so lower or delete its line"
        for (file, function), (listed, issue) in sorted(known.items())
        if found.get((file, function), 0) < listed
    ]
    return new + gone


def outlived(what: str, named: Collection, present: Collection) -> list[str]:
    """A line for each of *named*, the entries of the list *what*, that is not among *present*, for an
    exception whose function or call has gone would quietly excuse the next one of its name; and, where the
    list gives a reason beside each entry, a line for each that gives none."""
    gone = [f"{what} names {entry}, which the source no longer holds" for entry in sorted(set(named) - set(present))]
    if not isinstance(named, Mapping):
        return gone
    reasons = {entry: value if isinstance(value, str) else value[-1] for entry, value in named.items()}
    return gone + [f"{what} gives no reason for {entry}" for entry, reason in sorted(reasons.items()) if not reason.strip()]
