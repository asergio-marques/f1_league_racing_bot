"""The one way to find a round's verdict records, by the driver and session each belongs to.

``penalty_records`` and ``appeal_records`` store neither the driver a verdict was given to nor
its session — only a reference to that driver's row in ``race_session_results`` or
``qualifying_session_results``, whichever the session writes to. The driver is read off that
row, and the session through ``session_results``. Every reader of a round's verdicts needs the
same join, and it was written out seven times over before this module (#345): the capture of
superseded announcements, the snapshot and the revert, the rewrite, the hydration of a review,
and the republish. A copy missed by a change to how a verdict maps to its driver split one of
those from the others, so the join lives here and each caller names only its columns and scope.
`verdict_store` deletes by the same scope, and holds the names of the tables and of their links.

Callers pass their own connection, because several read inside a transaction of their own.
"""
from __future__ import annotations

from typing import Iterable

from leaguebot.results.stores.verdict_store import RESULT_LINKS, VERDICT_TABLES, verdict_scope


async def select_verdicts(
    db,
    table: str,
    columns: str,
    *,
    round_id: int | None = None,
    session_types: Iterable | None = None,
    session_result_id: int | None = None,
    where: str = "",
) -> list[dict]:
    """The verdict records of *table* in scope, each joined to its driver's row and its session.

    *columns* may name ``v`` (the verdict), ``r`` (the driver's result row) and ``sr`` (the
    session). The scope is one session, by *session_result_id*, or a round, narrowed to
    *session_types* where given. *where* adds a condition of the caller's own, beginning with
    ``AND``.

    Oldest first within each result table; a caller wanting one order across both sorts on the
    verdict id it selects. *table* and *columns* are the caller's literals, never input.
    """
    if table not in VERDICT_TABLES:
        raise ValueError(f"not a verdict table: {table}")
    clause, params = verdict_scope(round_id, session_types, session_result_id)
    rows: list[dict] = []
    for fk_col, result_table in RESULT_LINKS:
        cursor = await db.execute(
            f"""
            SELECT {columns}
            FROM {table} v
            JOIN {result_table} r ON r.id = v.{fk_col}
            JOIN session_results sr ON sr.id = r.session_result_id
            WHERE {clause}{where}
            ORDER BY v.id
            """,  # noqa: S608 — every name is a constant above or the caller's literal
            params,
        )
        rows.extend(dict(row) for row in await cursor.fetchall())
    return rows
