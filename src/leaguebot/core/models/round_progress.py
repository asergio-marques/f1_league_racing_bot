"""The plain records a module answers the `round_progress_read` hook with, for `/season status`.

A module hands core, for each round it was handed, a `RoundProgress`: its own heading
("Forecasts", "Check-in", "Results"), its own word for where the round stands in it where it has
one, and its steps in order, each named in the module's own words and keyed by the kind of job it
is armed under, so that core names no kind of timer. Core lays the lines out, writes each step's
mark and judges a step with no timer; the module only says where each step stands.

Like `RoundLead`, the records name no module and hold no behaviour.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class StepState(Enum):
    """Where one step of a round stands, as its module reads it from its own state alone.

    *IN_HAND* is a step asked of the change queue and not yet run: it counts as holding its timer,
    so core never reads it as having none."""

    DONE = "done"
    PENDING = "pending"
    PASSED_OVER = "passed over"
    IN_HAND = "in hand"


class SessionState(Enum):
    """Where one session of a round stands in the results: entered, not yet entered, or entered
    as not held."""

    IN = "in"
    PENDING = "pending"
    NOT_HELD = "not held"


@dataclass(frozen=True)
class StepProgress:
    """One step of a round as a module words it: its *label* ("Phase 1", "Call"), the *kind* of
    round job it is armed under and its *state*."""

    label: str
    kind: str
    state: StepState


@dataclass(frozen=True)
class SessionProgress:
    """One session of a round as results words it ("Qualifying", "Sprint Race") and its
    *state*."""

    name: str
    state: SessionState


@dataclass(frozen=True)
class RoundProgress:
    """What a module hands back for one round: its *heading*, its own round-level word *state*
    where it has one (None where it has none), its *steps* in order and, for results alone, the
    round's *sessions*."""

    heading: str
    state: str | None
    steps: tuple[StepProgress, ...]
    sessions: tuple[SessionProgress, ...] = ()
