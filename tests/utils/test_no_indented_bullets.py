"""No list the bot sends is indented (#913).

Discord reads the spaces before a bullet or a number as nesting: it draws each such line a level
deeper than the one before, and draws an indented line after the list inside it. A list is
therefore sent flush left. Where a line has to keep its indent, because `chunk_message` with
*records* divides a long section by it, the line carries no bullet Discord reads as one ("↳").

The check reads each string alone: an indent added by joining two strings, and an indented line
with no bullet sent after a list, are for the tests of the reply itself."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "src" / "leaguebot"

#: A line opening with spaces and then a bullet or a number, as Discord reads a list.
INDENTED_ITEM = re.compile(r"(?:^|\n) +(?:[-*]|\d+[.)]) ")


def _indented_items(source: str) -> list[int]:
    """The lines of *source* holding a string with an indented list item, docstrings aside. A value
    a formatted string fills in is read as a number, so that "  {i}. " counts."""
    tree = ast.parse(source)
    passed_over: set[ast.AST] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            passed_over.add(node.value)
        elif isinstance(node, ast.JoinedStr):
            passed_over.update(node.values)
    found = []
    for node in ast.walk(tree):
        if node in passed_over:
            continue
        if isinstance(node, ast.JoinedStr):
            text = "".join(
                str(part.value) if isinstance(part, ast.Constant) else "0" for part in node.values
            )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        else:
            continue
        if INDENTED_ITEM.search(text):
            found.append(node.lineno)
    return sorted(found)


def test_no_list_the_bot_sends_is_indented():
    """Every string in `src/` that opens a list item opens it at the start of its line."""
    found = [
        f"{path.relative_to(SOURCE)}:{line}"
        for path in sorted(SOURCE.rglob("*.py"))
        for line in _indented_items(path.read_text(encoding="utf-8"))
    ]

    assert not found, "indented list items, which Discord nests:\n" + "\n".join(found)


@pytest.mark.parametrize(
    ("source", "found"),
    [
        pytest.param('x = f"  - {name}"', [1], id="a-bullet"),
        pytest.param('x = "Not done\\n  - " + why', [1], id="a-bullet-after-a-heading"),
        pytest.param('x = f"  {i}. {name}"', [1], id="a-number"),
        pytest.param('x = f"- {name}"', [], id="flush-left"),
        pytest.param('x = f"  ↳ {name}"', [], id="indented-with-no-bullet"),
        pytest.param('def f():\n    """Text.\n\n    - a rule\n    """', [], id="a-docstring"),
    ],
)
def test_the_check_tells_an_indented_item_from_the_rest(source, found):
    assert _indented_items(source) == found
