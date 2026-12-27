"""Every rule of the architecture says what holds it, and what it names is there.

Issue #1105. `docs/design/architecture.md` states each binding rule once, as a numbered line, and
beneath it names the test or the import contract that fails where the code breaks the rule, or says
that nothing does. A test renamed or a contract dropped would leave a rule claiming a guard it has
lost, which reads as safer than a rule that admits it has none.

That no number is given twice, and that none cited is missing, is `test_spec_rule_numbers.py`'s,
which reads the architecture's rules with the specifications'.
"""
from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from functools import cache

import pytest

from tests.repository.test_spec_rule_numbers import RULE, WITHDRAWN, _citing_paths
from tests.support.current_documents import ROOT

ARCHITECTURE = ROOT / "docs" / "design" / "architecture.md"

#: What opens the part of a rule that names what holds it.
HELD_BY = "*Held by:*"

#: A test as a rule names it, by its file and its function, or a whole file of tests.
TEST = re.compile(r"`(test_\w+\.py)(?:::(\w+))?`")

#: An import contract, by its name in `.importlinter`.
CONTRACT = re.compile(r"`([a-z]+(?:-[a-z]+)+)`")

#: Another rule of the architecture, whose holder a rule may share.
ANOTHER_RULE = re.compile(r"\[ARC-[A-Z]{3}-\d{3}\]")

#: A section of the architecture cited by its title: `architecture.md, "The database"`, or
#: `architecture.md's "The database"`, a quotation mark escaped inside a string or not.
TITLE = re.compile(r"architecture\.md`?(?:\\?'s|,|:)?\s+\(?\\?\"([^\"\\]+)")

#: What starts a line of a wrapped docstring, comment or string and is no part of its text.
LINE_START = re.compile(r"\s*\n\s*(?:#:?\s+|\* |// |\")?")


def _entries(text: str) -> Iterator[tuple[str, str]]:
    """Each bullet of *text* that states a rule or says what holds one, as its first line and all
    its lines joined: a rule with no number is among them, and prose is not."""
    entry: list[str] = []
    for line in [*text.splitlines(), ""]:
        bullet = re.match(r"\s*- ", line)
        if entry and (bullet or not line.strip()):
            whole = " ".join(part.strip() for part in entry)
            if RULE.match(entry[0]) or HELD_BY in whole:
                yield entry[0], whole
            entry = []
        if bullet or entry:
            entry.append(line)


def _held(text: str) -> Iterator[tuple[str, str]]:
    """The number of each rule of *text* in force, with what its line says holds it."""
    for first, whole in _entries(text):
        rule = RULE.match(first)
        if rule and not WITHDRAWN.fullmatch(rule[2]):
            yield rule[1], whole.partition(HELD_BY)[2].strip()


def _unnumbered(text: str) -> list[str]:
    """The bullets that say what holds them and open with no number."""
    return [first.strip() for first, _whole in _entries(text) if not RULE.match(first)]


def _silent(text: str) -> list[str]:
    """The rules that neither name what holds them nor say that nothing does."""
    return [
        rule
        for rule, held in _held(text)
        if held != "none."
        and not any(form.search(held) for form in (TEST, CONTRACT, ANOTHER_RULE))
    ]


def _missing(text: str, tests: dict[str, frozenset[str]], contracts: frozenset[str]) -> list[str]:
    """Each test and contract a rule names that is neither in *tests* nor in *contracts*."""
    missing = []
    for rule, held in _held(text):
        for file, function in TEST.findall(held):
            if file not in tests or (function and function not in tests[file]):
                missing.append(f"{rule}: {file}{'::' if function else ''}{function}")
        missing += [f"{rule}: {name}" for name in CONTRACT.findall(held) if name not in contracts]
    return missing


def _titles(text: str) -> list[str]:
    """The titles *text* cites sections of the architecture by."""
    return [title.rstrip(" .,") for title in TITLE.findall(LINE_START.sub(" ", text))]


@cache
def _architecture() -> str:
    return ARCHITECTURE.read_text(encoding="utf-8")


def _tests() -> dict[str, frozenset[str]]:
    """The tests of each file under `tests/`, by the file's name; two files of one name together."""
    found: dict[str, set[str]] = {}
    for path in sorted((ROOT / "tests").rglob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found.setdefault(path.name, set()).update(
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        )
    return {name: frozenset(functions) for name, functions in found.items()}


def _contracts() -> frozenset[str]:
    text = (ROOT / ".importlinter").read_text(encoding="utf-8")
    return frozenset(re.findall(r"^\[importlinter:contract:([^\]]+)\]", text, re.M))


def test_every_rule_of_the_architecture_has_a_number_and_says_what_holds_it():
    assert len(list(_held(_architecture()))) > 200  # the rules are read, and not passed over
    assert _unnumbered(_architecture()) == []
    assert _silent(_architecture()) == []


def test_every_test_and_contract_a_rule_names_exists():
    assert _missing(_architecture(), _tests(), _contracts()) == []


def test_every_section_of_the_architecture_cited_by_its_title_is_there():
    """A rule is cited by its number, and a section by its heading as it stands."""
    headings = set(re.findall(r"^#{2,3} (.+)$", _architecture(), re.M))
    cited = {
        f"{path.relative_to(ROOT).as_posix()}: {title}"
        for path in _citing_paths()
        for title in _titles(path.read_text(encoding="utf-8"))
        if title not in headings
    }

    assert sorted(cited) == []


# The numbers and the file's name below are put together as the tests run, so that neither this file
# nor `test_spec_rule_numbers.py` reads the samples as citations.
_RULE = "-".join(("ARC", "XYZ"))
_NAMED = {"test_a.py": frozenset({"test_one"})}


def test_a_rule_that_does_not_say_what_holds_it_is_seen():
    text = (
        f"- [{_RULE}-001] One.\n  *Held by:* none.\n"
        f"  - [{_RULE}-002] Two,\n    wrapped.\n"
        f"- [{_RULE}-003] Three.\n  *Held by:* the usual tests.\n"
        f"- [{_RULE}-004] Withdrawn.\n\n"
        "- **Prose** beside the rules.\n"
    )

    assert _silent(text) == [f"{_RULE}-002", f"{_RULE}-003"]


def test_a_rule_that_lost_its_number_is_seen():
    text = f"- One shall.\n  *Held by:* none.\n- [{_RULE}-002] Two shall.\n  *Held by:* none.\n- Prose."

    assert _unnumbered(text) == ["- One shall."]


@pytest.mark.parametrize(
    ("held", "missing"),
    [
        ("`test_a.py::test_one`", []),
        ("for a part, `test_a.py`; for the rest, none", []),
        ("in part: `.importlinter`, `utils-imports-nothing`, for `utils`", []),
        ("the test of [{rule}-009]", []),
        ("`test_a.py::test_gone`", ["test_a.py::test_gone"]),
        ("`test_b.py::test_one`", ["test_b.py::test_one"]),
        ("`.importlinter`, `utils-imports-all`", ["utils-imports-all"]),
    ],
    ids=[
        "a test",
        "a file",
        "a contract",
        "another rule's",
        "a test renamed",
        "a file moved",
        "a contract dropped",
    ],
)
def test_a_test_or_contract_that_is_gone_is_seen(held: str, missing: list[str]):
    text = f"- [{_RULE}-001] One.\n  *Held by:* {held.replace('{rule}', _RULE)}."

    assert _missing(text, _NAMED, frozenset({"utils-imports-nothing"})) == [
        f"{_RULE}-001: {name}" for name in missing
    ]


@pytest.mark.parametrize(
    "text",
    [
        'designed there ({file}, "The\n    database").',
        '#: designed there (`docs/design/{file}`, "The\n#: database", step 2).',
        "as `{file}`'s \"The database\" has it",
        '"as designed ({file}, \\"The database\\")"',
        '`{file}` ("The database")',
    ],
    ids=["a docstring", "a comment", "possessive", "escaped in a string", "in brackets"],
)
def test_a_title_is_read_however_it_is_cited(text: str):
    assert _titles(text.format(file=ARCHITECTURE.name)) == ["The database"]
