"""What the type check checks, what pytest puts on the path, and how the bot is started.

Every line of `mypy.ini` is one whose removal a green build would never show: drop `warn_unused_ignores`
and the silences grow back unnoticed; add a section excusing a module an error code, or skipping a library,
and the check stops seeing what it is there to see. No exemption of any kind is allowed.
"""
from __future__ import annotations

import ast
import configparser
import re
import tokenize

from lint.report import check
from lint.source import ENTRY_POINT, PACKAGE, ROOT, all_sources

#: What `[mypy]` in `mypy.ini` says, and why each line is needed.
TYPE_CHECK_SETTINGS = {
    "files": ("src", "the bot is checked whole"),
    "mypy_path": ("src:stubs", "each module is named as the bot imports it, and `stubs/` describes a library with no types"),
    "explicit_package_bases": ("True", "each module is named from `src/`, never through it"),
    "warn_unused_ignores": ("True", "a silence that silences nothing fails the check"),
    "check_untyped_defs": ("True", "the body of a function with no annotations is checked too"),
}
#: The settings that would pass something over for the whole of `src/`.
PASSING_OVER = ("disable_error_code", "ignore_errors", "ignore_missing_imports")


def _read(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    parser.read(ROOT / name, encoding="utf-8")
    return parser


@check("type-check-excuses-nothing")
def the_type_check_excuses_nothing() -> list[str]:
    """`mypy.ini` has no section but `[mypy]`, no setting that passes anything over, and every setting the
    check depends on. A library that ships no types is described in `stubs/`; a module the check cannot
    pass is corrected, not excused."""
    parser = _read("mypy.ini")
    if not parser.has_section("mypy"):
        return ["mypy.ini has no [mypy] section"]
    found = [f"mypy.ini excuses something in [{name}]" for name in parser.sections() if name != "mypy"]
    found += [f"mypy.ini sets {name}, which would reach every module" for name in PASSING_OVER if name in parser["mypy"]]
    return found + [
        f"mypy.ini: {name} is {parser['mypy'].get(name)}, not {wanted}: {reason}"
        for name, (wanted, reason) in TYPE_CHECK_SETTINGS.items()
        if parser["mypy"].get(name) != wanted
    ]


@check("type-ignores")
def nothing_in_src_silences_the_type_check() -> list[str]:
    """No `# type: ignore` anywhere in the bot. A silenced expression is `Any`, and nothing that flows from
    it is checked. Where the check cannot see a truth, the code states it, by a narrowing, a helper with a
    reason or a stub, rather than switching the check off.

    Comments are read as tokens, so prose naming the phrase in a docstring is not mistaken for one."""
    found = []
    for path in sorted(PACKAGE.parent.rglob("*.py")):
        with path.open(encoding="utf-8") as source:
            found += [
                f"{path.relative_to(ROOT).as_posix()}:{token.start[0]}: `{token.string}`"
                for token in tokenize.generate_tokens(source.readline)
                if token.type == tokenize.COMMENT and re.search(r"type:\s*ignore", token.string)
            ]
    return found


@check("one-import-root", "ARC-LAY-001")
def pytest_puts_nothing_on_the_path() -> list[str]:
    """The tests import the bot as the installed package, rather than through a path set for them. A path of
    the tests' own is how an import that works only under test hides one that fails in the bot. ruff
    refuses an import through `src`, and `tests/conftest.py` a run that would test another checkout's bot."""
    parser = _read("pytest.ini")
    if not parser.has_section("pytest"):
        return ["pytest.ini has no [pytest] section"]
    return ["pytest.ini sets pythonpath"] if parser.has_option("pytest", "pythonpath") else []


@check("entry-point-starts-the-bot", "ARC-LAY-001")
def python_m_leaguebot_starts_the_bot() -> list[str]:
    """`python -m leaguebot` runs the package's `__main__.py`, which starts the bot only when it is run that
    way: the tests import the same file, and must not start anything by doing so."""
    last = dict(all_sources())[ENTRY_POINT].body[-1]
    if (
        isinstance(last, ast.If)
        and ast.unparse(last.test) == "__name__ == '__main__'"
        and [ast.unparse(statement) for statement in last.body] == ["asyncio.run(main())"]
    ):
        return []
    return [f"{ENTRY_POINT} does not end by running `main` where it is started, and only there"]
