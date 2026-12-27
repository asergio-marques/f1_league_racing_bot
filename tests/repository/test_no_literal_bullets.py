"""A list in the bot's messages is a Discord Markdown list (#642).

A bullet character typed into a message shows as that character; a dash at the head of a line is
rendered by Discord as a bullet point (the core specification's [COR-CHN-025]).
"""
from __future__ import annotations

import ast

from tests.support.source import package_sources

BULLET = chr(0x2022)


def test_no_text_in_the_bot_holds_a_literal_bullet():
    """Read from the parsed tree, so an escaped bullet is found as a typed one is."""
    found = {
        f"{source.path}:{node.lineno}"
        for source in package_sources()
        for node in ast.walk(source.tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and BULLET in node.value
    }
    assert not found, f"open these lists with '- ': {sorted(found)}"
