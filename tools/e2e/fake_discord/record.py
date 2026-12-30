"""The run's record: every request, answer, event and fault, one line of JSON each, in order.

The record is what a run is judged from afterwards, so each line is written out at once and survives a run
that is killed. **It never holds a token:** the callers leave out the header and the field that carry one.
"""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class Record:
    """The record at *path*, and the faults it holds. A run with one fault has failed."""

    def __init__(self, path: Path) -> None:
        self._file = path.open("a", encoding="utf-8")
        self.faults: list[str] = []
        #: Set by the first fault, so that whoever waits on the bot need not wait any longer.
        self.faulted = asyncio.Event()

    def write(self, kind: str, **what: Any) -> None:
        """Add a line of *kind*, holding *what*."""
        line = {"at": datetime.now(UTC).isoformat(timespec="milliseconds"), "kind": kind, **what}
        self._file.write(json.dumps(line, ensure_ascii=False) + "\n")
        self._file.flush()

    def fault(self, fault: str, **detail: Any) -> None:
        """Record that the run has failed, and why. *detail* goes to the record alone."""
        self.faults.append(fault)
        self.write("fault", fault=fault, **detail)
        self.faulted.set()

    def close(self) -> None:
        self._file.close()
