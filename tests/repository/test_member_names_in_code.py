"""A name written before its member's mention is written in code (#901).

`_lewis_ (<@42>)` shows as an italic "lewis", and a manager then searches for the wrong name.
`member_named` forms the pair with the name in code; a pair formed by hand is the way back to the
bare name (the core specification's "The record of what changed").
"""
from __future__ import annotations

import ast
import re

import pytest

from tests.support.source import package_sources

#: What stands between a name and the id of the member's mention: "** (<@", the bold's end or not.
_BEFORE_A_MENTION = re.compile(r"\*{0,2} \(<@!?")


def _bare_names(tree: ast.AST) -> list[int]:
    """The line of each f-string that writes a value, not passed through `as_written`, straight
    before a member's mention."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        for name, between, member in zip(node.values, node.values[1:], node.values[2:]):
            if (
                isinstance(name, ast.FormattedValue)
                and isinstance(member, ast.FormattedValue)
                and isinstance(between, ast.Constant)
                and _BEFORE_A_MENTION.fullmatch(str(between.value))
                and not (
                    isinstance(name.value, ast.Call)
                    and isinstance(name.value.func, ast.Name)
                    and name.value.func.id == "as_written"
                )
            ):
                found.append(node.lineno)
    return found


def test_no_name_in_the_bot_stands_bare_before_its_mention():
    found = {
        f"{source.path}:{line}"
        for source in package_sources()
        for line in _bare_names(source.tree)
    }
    assert not found, f"name these members with `member_named`: {sorted(found)}"


@pytest.mark.parametrize(
    ("text", "bare"),
    [
        pytest.param('f"{name} (<@{uid}>)"', True, id="by hand"),
        pytest.param('f"left: **{name}** (<@{uid}>)"', True, id="by hand, in bold"),
        pytest.param('f"{as_written(name)} (<@{uid}>)"', False, id="in code"),
        pytest.param('f"{role} (<@&{rid}>)"', False, id="a role"),
    ],
)
def test_the_check_tells_a_bare_name_from_one_in_code(text, bare):
    assert bool(_bare_names(ast.parse(text))) is bare
