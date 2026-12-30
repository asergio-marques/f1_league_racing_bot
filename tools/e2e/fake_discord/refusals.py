"""The two ways a request ends without its answer: Discord refuses it, or this server does not know it."""
from __future__ import annotations

from typing import Any


class Refusal(Exception):
    """Discord's own refusal of a request: its HTTP *status*, its *code* and *message*, and, for a form
    it finds wrong, what is wrong in it."""

    def __init__(self, status: int, code: int, message: str, errors: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.payload = {"message": message, "code": code, **({"errors": errors} if errors else {})}


class Unknown(Exception):
    """The request holds something this server has no answer for."""


def missing_access() -> Refusal:
    return Refusal(403, 50001, "Missing Access")


def missing_permissions() -> Refusal:
    return Refusal(403, 50013, "Missing Permissions")


def unknown_channel() -> Refusal:
    return Refusal(404, 10003, "Unknown Channel")


def unknown_message() -> Refusal:
    return Refusal(404, 10008, "Unknown Message")


class Errors:
    """What is wrong in a form, gathered in the shape Discord says it: a tree of fields."""

    def __init__(self) -> None:
        self.tree: dict[str, Any] = {}

    def add(self, where: tuple[str | int, ...], code: str, message: str) -> None:
        at = self.tree
        for step in where:
            at = at.setdefault(str(step), {})
        at.setdefault("_errors", []).append({"code": code, "message": message})

    def length(self, where: tuple[str | int, ...], text: Any, least: int, most: int) -> None:
        """Say so where *text* is not a text of *least* to *most* characters."""
        if not isinstance(text, str) or not least <= len(text) <= most:
            self.add(where, "BASE_TYPE_BAD_LENGTH", f"Must be between {least} and {most} in length.")

    def raise_any(self) -> None:
        if self.tree:
            raise Refusal(400, 50035, "Invalid Form Body", self.tree)


def only(fields: dict[str, Any], known: set[str], what: str) -> None:
    """Raise `Unknown` where *what* has a field that is not among the *known*."""
    unknown = sorted(set(fields) - known)
    if unknown:
        raise Unknown(f"{what} has fields this server does not know: {', '.join(unknown)}")
