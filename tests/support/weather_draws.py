"""Weather's draws of a phase, recorded for the tests of a change that brings a phase's moment forward.

An amendment that brings a round forward has each phase now due at once drawn (`draw_phaseN_on`).
`recorded_draws` records each draw, so that a test reads which phases were drawn.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import leaguebot.weather as weather


def recorded_draws(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Record `(phase, round id)` in `ran` for each phase drawn; a phase in `failing` raises its
    fault instead, as a fault of the bot's own.

    Each draw (`draw_phaseN_on`) is recorded and then made as weather makes it, patched in its
    own module and in every other module of weather's that holds the same function.
    """
    for path in sorted((Path(weather.__file__).parent / "services").glob("*.py")):
        importlib.import_module(f"{weather.__name__}.services.{path.stem}")
    holders = [module for name, module in sorted(sys.modules.items())
               if name.startswith(f"{weather.__name__}.")]

    record = SimpleNamespace(ran=[], failing={})
    for number in (1, 2, 3):
        name = f"draw_phase{number}_on"
        drawing = getattr(
            importlib.import_module(f"{weather.__name__}.services.phase{number}_service"), name)

        async def _draw(db: Any, rid: int, *args: Any, _number: int = number,
                        _drawing: Any = drawing, **kwargs: Any) -> Any:
            if _number in record.failing:
                raise record.failing[_number]
            record.ran.append((_number, rid))
            return await _drawing(db, rid, *args, **kwargs)

        for holder in holders:
            if getattr(holder, name, None) is drawing:
                monkeypatch.setattr(holder, name, _draw)
    return record
