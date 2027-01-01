"""The names of the queues that core's own things give the change queue: one for each division.

A module names the queue of what it posts and does for a division through here, so that everything
of one division goes through one queue, whichever module it comes from.
"""
from __future__ import annotations


def division_queue(division_id: int) -> str:
    """The queue of the division *division_id*."""
    return f"division:{division_id}"


def division_of(queue: str) -> int:
    """The division whose queue *queue* is."""
    return int(queue.removeprefix("division:"))
