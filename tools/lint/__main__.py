"""Check the rules about the bot's code: `python tools/lint`, from anywhere, and in CI.

The rules are those of `docs/design/architecture.md`, and the few of the specifications that the source
shows. **No test checks them, and the linter has no tests** (decided 2026-12-28, #1157): the tests check how
the bot works. Three things are run, and any breach fails the run:

- **ruff**, over `src/`, for the general rules that `ruff.toml` selects;
- **import-linter**, for which code may import which, by the contracts in `.importlinter`;
- **the bot's own checks**, one file here to a subject, for what neither can see.

It checks the checkout it lies in, whichever checkout the virtualenv was installed from. How a check says
what it found, and how to work with the lists of today's breaches, is in `report.py`. The library stubs
are checked beside mypy, not here.
"""
from __future__ import annotations

import contextlib
import gc
import io
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
#: Run as `python tools/lint`, Python puts this folder itself on the path, where a file of ours could
#: stand in for a library's. The checks are imported as the package `lint`, and the bot from this
#: checkout's `src/`.
sys.path[:] = [str(ROOT / "src"), str(TOOLS), *(p for p in sys.path if Path(p or ".").resolve() != TOOLS / "lint")]

from lint import database, errors, interactions, layout, lookups, messages, posting, settings, stores, timing  # noqa: E402, F401
from lint.report import CHECKS  # noqa: E402


def _ruff() -> str:
    """What ruff found, or nothing. No comment in the code can excuse a line."""
    run = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--ignore-noqa", "--output-format", "concise", "src"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if run.returncode == 0:
        return ""
    return (run.stdout + run.stderr).strip() or f"ruff ended with {run.returncode} and said nothing"


def _import_contracts() -> str:
    """What the import contracts found, or nothing. No cache is written: the check reads `src/` afresh and
    leaves nothing behind. `configure()` is what import-linter's own command does first; without it
    `lint_imports` cannot read the file."""
    from importlinter import configuration
    from importlinter.application.use_cases import lint_imports

    configuration.configure()
    report = io.StringIO()
    with contextlib.redirect_stdout(report):
        kept = lint_imports(config_filename=str(ROOT / ".importlinter"), cache_dir=None, no_logo=True)
    return "" if kept else report.getvalue().strip() or "import-linter failed and said nothing"


def main() -> int:
    """Run everything, print each failure, and give 1 where there is one."""
    # The parsed source is some hundred megabytes that nothing frees before the end, so there is no
    # garbage worth the collector walking it for.
    gc.disable()
    failed = 0
    outcomes = [("ruff", (), _ruff), ("import-contracts", (), _import_contracts)]
    outcomes += [(each.name, each.rules, lambda run=each.run: "\n".join(run())) for each in CHECKS]
    for name, rules, run in outcomes:
        found = run()
        if found:
            failed += 1
            print(f"{name}{' [' + ', '.join(rules) + ']' if rules else ''}")
            print("\n".join(f"  {line}" for line in found.splitlines()) + "\n")
    print(f"{len(outcomes)} checks, {failed} failed. The rules: docs/design/architecture.md")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
