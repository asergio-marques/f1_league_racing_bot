"""Every in-memory store of league state is dropped by `clear_in_memory_state` (issue #247).

`/bot pack` and `/bot factory-reset` change the database under a running bot. A store in
memory that survived them would act on a league the database no longer holds, so the clear
has to reach every one: core's own stores it clears itself, and each module's through the hook
the builder signs the module up to [ARC-MOD-030].
"""
from __future__ import annotations

import dataclasses
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.framework.db.database import run_migrations
from leaguebot.core.services.upkeep.in_memory_state import clear_in_memory_state
from tests.support.change_queue import (
    acknowledgement,
    attach_queue,
    built_bot,
    change_rows,
    league_double,
    member,
    member_interaction,
    run_queue,
    seed_server,
    settle_background,
    updated_reply,
)

#: When the built bot's change queue takes "now" to be.
_NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


def _pending_reasons() -> dict:
    """The pending reasons' store, wherever it stands: in signup's views once C65a moves it
    there, in the review cog until then."""
    import importlib

    for module in (
        "leaguebot.signup.services.signup_views",
        "leaguebot.signup.cogs.admin_review_cog",
    ):
        try:
            found = importlib.import_module(module)
        except ModuleNotFoundError as missing:
            if missing.name != module:
                raise
            continue
        if hasattr(found, "_PENDING_REASONS"):
            return found._PENDING_REASONS
    raise AssertionError("no module holds the pending reasons")


async def test_the_clear_empties_every_store(tmp_path):
    """On the bot the builder makes, an admin's reason is pending; cleared through the bot's hook
    for it, the reason is gone, its five-minute lapse cancelled with it, so none fires after a pack
    or a factory reset (#482)."""
    import asyncio

    bot = await built_bot(tmp_path, now=_NOW)
    lapse = asyncio.get_running_loop().create_future()
    pending = _pending_reasons()
    pending[(1, 2)] = {"action": "x", "lapse": lapse}

    clear_in_memory_state(bot.in_memory_state_cleared, queue=bot.change_queue)

    assert pending == {}
    assert lapse.cancelled()


async def test_clearing_a_leagues_state_drops_the_penalty_reviews_held_for_staging(tmp_path):
    """A review handed on to a staging change is gone after the clear through the hook of the
    bot the builder makes, so a factory reset leaves no review of a round that no longer exists
    (#439, 6b, C54)."""
    from leaguebot.results.services.review.review_state import held_review, hold_review

    review: Any = SimpleNamespace(round_id=7)
    hold_review(review, appeals=False)
    hold_review(review, appeals=True)
    bot = await built_bot(tmp_path, now=_NOW)

    clear_in_memory_state(bot.in_memory_state_cleared, queue=bot.change_queue)

    assert held_review(7, appeals=False) is None
    assert held_review(7, appeals=True) is None


async def test_clearing_a_leagues_state_forgets_what_became_of_a_reviews_button():
    """A review's button was pressed and its press is under way; after the clear, with no module
    signed up to its hook, no review's mark is left, so a review of the same question id in the
    league that follows is untouched."""
    from leaguebot.core.services.seasons.season_review_changes import UNDER_WAY, _PRESSES, mark_press
    from leaguebot.framework.utils.hooks import Hook

    mark_press(999, UNDER_WAY)
    assert _PRESSES == {999: UNDER_WAY}

    clear_in_memory_state(Hook(), queue=MagicMock())

    assert _PRESSES == {}


async def test_clearing_a_leagues_state_forgets_the_panels_left_open():
    """A confirmation is open on round 1 when the league's state is cleared. None is held open
    afterwards, so a confirmation on round 1 of the league that follows closes nothing and logs
    no replacement (#922)."""
    from leaguebot.framework.services.posting.one_shot_view import _OPEN, OneShotView
    from leaguebot.framework.utils.hooks import Hook

    router = MagicMock(post_log=AsyncMock())
    edits = []

    def _open_on_round_1() -> None:
        edits.append(AsyncMock())
        OneShotView(
            change_queue=MagicMock(ask=AsyncMock(return_value=1)), output_router=router,
            member=member(4242, "Admin"), what="`/round cancel`",
            lapse_detail="Nothing was changed.", about="round.cancel:1",
        ).bind(edits[-1])

    _open_on_round_1()
    assert len(_OPEN) == 1
    clear_in_memory_state(Hook(), queue=MagicMock())
    assert _OPEN == {}

    _open_on_round_1()
    await settle_background()
    assert not edits[0].await_args_list
    router.post_log.assert_not_awaited()


async def test_clearing_a_leagues_state_forgets_the_interactions_the_change_queue_holds(tmp_path):
    """A factory reset deletes the changes the queue holds replies for (#439), so the clear, with
    no module signed up to its hook, makes the queue forget them: a change finishing afterwards
    updates no member's reply.

    Without `forget_held` in the clear the reply would still be updated, as
    `test_the_acknowledgement_is_updated_with_the_outcome` shows of a change nobody cleared.
    """
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step
    from leaguebot.framework.utils.hooks import Hook

    db_path = str(tmp_path / "queue.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    bot = league_double(db_path)
    ran: list[str] = []

    async def _go(_ctx):
        return Verdict.go()

    async def _act(_ctx):
        ran.append("a")
        return StepResult()

    # A failure stops the queue rather than ending the change, so a change type has no outcome
    # for a fault; the queue built before that rule still demands one where it declares it.
    withdrawn: dict[str, Any] = (
        {"fault_outcome": lambda _ctx: "Nothing was changed."}
        if "fault_outcome" in {f.name for f in dataclasses.fields(ChangeType)} else {}
    )
    attach_queue(
        bot,
        db_path,
        now=datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc),
        types=[
            ChangeType(
                kind="dummy",
                opening=(PlannedStep("a", {}),),
                steps={"a": Step("a", StepKind.ACT, _act)},
                check=_go,
                key=lambda payload: "dummy",
                doing=lambda _payload: "Doing the dummy thing",
                outcome=lambda _ctx: "✅ Done.",
                **withdrawn,
            )
        ],
    )
    interaction = member_interaction(bot)
    await bot.change_queue.ask("dummy", {}, interaction=interaction, what="`/dummy`",
                               refusal_what="`/dummy`")
    assert acknowledgement(interaction).startswith("⏳ Doing the dummy thing.")

    clear_in_memory_state(Hook(), queue=bot.change_queue)
    await run_queue(bot)

    assert ran == ["a"]
    assert [row["state"] for row in await change_rows(db_path)] == ["DONE"]
    assert updated_reply(interaction) == ""
