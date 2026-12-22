"""A member's name put in code, so that Discord shows it as it is written (#901).

`_lewis_` in plain text shows as an italic "lewis", and a manager then searches for the wrong
name. A name may hold a backtick itself, which a fence of one would end at.
"""
from __future__ import annotations

import pytest

from leaguebot.utils.messages import as_written


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        pytest.param("Alex", "`Alex`", id="plain"),
        pytest.param("_lewis_", "`_lewis_`", id="underscores"),
        pytest.param("*max*", "`*max*`", id="stars"),
        pytest.param("a`b", "``a`b``", id="a backtick inside"),
        pytest.param("`ab`", "`` `ab` ``", id="a backtick at each end"),
        pytest.param("a``b", "`a``b`", id="two backticks together"),
        pytest.param("_a`b``c_", r"\_a\`b\`\`c\_", id="no fence fits"),
    ],
)
def test_a_name_in_code_shows_as_it_is_written(name, shown):
    assert as_written(name) == shown
