"""Every in-memory store of league state is dropped by `clear_in_memory_state` (issue #247).

`/bot pack` and `/bot factory-reset` change the database under a running bot. A store in
memory that survived them would act on a league the database no longer holds, so the clear
has to reach every one: core's own stores it clears itself, and each module's through the hook
the builder signs the module up to (architecture.md, "A hook core declares is a list of
subscribers"). The completeness check below is what keeps that true as stores are added.
"""
from __future__ import annotations

import dataclasses
import pathlib
import re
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
    panel_about,
    run_queue,
    seed_server,
    settle_background,
    updated_reply,
)

SRC = pathlib.Path(__file__).resolve().parents[2] / "src" / "leaguebot"

#: When the built bot's change queue takes "now" to be.
_NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)

#: A mutable container set up empty at module level, or on `self`, typed or not. A
#: function's own locals are indented and carry no `self.`, and die with the call.
_STORE = re.compile(
    r"^(?:\s+self\.)?([A-Za-z_]\w*)\s*(?::\s*[^=\n]+)?="
    r"\s*(?:\{\}|set\(\)|\[\]|dict\(\)|list\(\)|defaultdict\([^)]*\))\s*(?:#.*)?$",
    re.MULTILINE,
)

#: Stores `clear_in_memory_state` clears, itself or through the subscribers the builder signs up
#: to the bot's hook for it, by (file, name).
CLEARED = {
    # The interactions the change queue holds to update each change's reply: a factory reset
    # deletes the changes they belong to (#439), and a pack finds none, being refused while the
    # queue holds a job.
    ("framework/services/queue/change_queue.py", "_held"),
    # What the queue remembers of its stopped jobs: when each stop notice was last tried, each
    # Retry under way, and each stop notice that landed but whose message id is not yet saved.
    # `forget_held` clears them with the interactions above (#439, #554).
    ("framework/services/queue/change_queue.py", "_notice_tried"),
    ("framework/services/queue/change_queue.py", "_retrying"),
    ("framework/services/queue/change_queue.py", "_unsaved_notices"),
    # The penalty review a staging is handed on to its change, by (round, appeals): dropped by
    # results' subscriber to the bot's hook for the clear, so a pack's or a reset's gone round
    # holds no review (#439, 6b, C54; #283 S8a).
    ("results/services/review/review_state.py", "_HELD_REVIEWS"),
    # What became of each standing review's button, by its question's id: the reviews go with the
    # database a pack or a reset replaces, so no mark may outlive them (#439, 6b, C97).
    ("core/services/seasons/season_review_changes.py", "_PRESSES"),
    # The one-decision panel open on each thing, by the round, season or setting it is about: a
    # pack or a reset replaces the league those belong to, and the next league's ids start again
    # from 1, so a panel of the old league may not be closed for the new one's (#922).
    ("framework/services/posting/one_shot_view.py", "_OPEN"),
}

#: Stores the plan deletes, and the commit that deletes them: accounted for while they stand,
#: and not looked for once they are gone, since the build may not change this file (#439).
LEAVING = {
    # The wizards' correction timeouts, cleared through the service's private store until #439
    # 6b's C88 deletes it, a correction's five minutes then being a one-off timer asking the
    # queue (C85, C87) with nothing held in memory.
    ("signup/services/wizard_service.py", "_correction_tasks"): "#439 6b C88",
    # The placements-review button's own report, held by the view until the review is posted
    # on the queue, its question's row then holding every report id (C93). Exempt while it
    # stands: it dies with the view, and once no server is claimed every press on it is refused.
    ("core/cogs/season_cog.py", "_report"): "#439 6b C93",
    # A season review's poster: the messages one review command posted, handed to its button
    # and gone when the command returns (#228), `_report` above being where they then live.
    # Exempt while it stands; it goes with `_ReviewPoster` when the review is posted on the
    # queue (C93).
    ("core/cogs/season_cog.py", "posted"): "#439 6b C93",
}

#: Stores the plan moves with no change, by (file, name): the file each moves to and the commit
#: that moves it. Accounted for at either address, and the clear's test reaches each wherever
#: it stands (#439).
MOVING = {
    # The pending reasons of Reject and Request Changes, cleared by `clear_pending_reasons`,
    # moving with the review's views into signup's services.
    ("signup/cogs/admin_review_cog.py", "_PENDING_REASONS"): (
        "signup/services/signup_views.py", "#439 6b C65a",
    ),
}

#: Stores the plan adds that hold no league state, and the commit that adds each, with why:
#: accounted for once they stand, and not looked for before (#439).
ARRIVING_EXEMPT = {
    # One lock per lane, each lane's worker holding its own while it drains its lane: the
    # queue's wiring, not the league's data (6b L4).
    ("framework/services/queue/change_queue.py", "_working"): "#439 6b L4",
    # The job each lane's worker is trying, keyed by lane, set only while a job runs: a pack is
    # refused while any lane holds a job, and a factory reset empties every lane (6b L5).
    ("framework/services/queue/change_queue.py", "_trying"): "#439 6b L5",
    # Each running lane's worker task, keyed by lane: the queue's own tasks, cancelled by
    # `stop()`, never the league's data (6b L10).
    ("framework/services/queue/change_queue.py", "_workers"): "#439 6b L10",
    # Each round job kind's `/test-mode advance` step, held by the advance steps the builder makes
    # and signs up beside each kind's timer handler: the bot's wiring, not the league's data
    # (#283 S21f2).
    ("core/services/test_mode/test_mode_service.py", "_steps"): "#283 S21f2",
    # Each round job kind's advance phase, held by core's round jobs and signed up by each
    # module's wiring at build: the bot's wiring, not the league's data, as with the advance
    # steps above (#544 S5b).
    ("core/services/rounds/round_jobs.py", "_kinds"): "#544 S5b",
    # The hub's options, held by the hub options the builder makes and signs each module's up on:
    # the bot's wiring, not the league's data. A pack keeps the modules, so it keeps what they
    # offer (#283 S22a).
    ("core/services/modules/hub_service.py", "_options"): "#283 S22a",
    # A hook's subscribers, signed up by the builder before the bot connects: the bot's wiring,
    # not the league's data (#283 S8a).
    ("framework/utils/hooks.py", "_subscribers"): "#283 S8a",
    # The turn channels of the asks waiting out the catch-up after a restart, each dropped once its
    # ask is saved or refused: it dies with the waiting ask, as `_trying`'s entries do with their
    # job, and holds no league state (#440, C4).
    ("framework/services/queue/change_queue.py", "_held_turns"): "#440 C4",
    # The background helper's running tasks, each dropped as it ends: tasks, not league state.
    # A signup reason's lapse it holds is still cancelled by `clear_pending_reasons` (#453).
    ("framework/utils/background.py", "_running"): "#453",
}

#: Stores that hold no league state, and why.
EXEMPT = {
    # The timer kinds' callables the builder registers at start-up: the bot's wiring, not the
    # league's data (#439).
    ("framework/services/jobs/scheduler.py", "_timer_callbacks"),
    # The module switch readers the builder signs up once at start-up: the bot's wiring, not the
    # league's data.
    ("framework/services/switches/module_service.py", "_switch_readers"),
    # The amendment's session chooser: what the member ticked, read once when they press
    # Continue. It dies with the ephemeral view it belongs to (#345).
    ("results/cogs/rounds_commands.py", "selected"),
    # One parsed SVG document's index of its own elements.
    ("image/utils/svg_document.py", "by_id"),
    ("image/utils/svg_document.py", "by_label"),
    # One parsed stylesheet's record of the order its rules were declared in, and what each
    # class combination resolved to under it (#165). Both die with the stylesheet, which
    # lives no longer than the render or check that parsed its template.
    ("image/utils/svg_document.py", "positions"),
    ("image/utils/svg_document.py", "_by_class"),
    # The change types the builder registers at start-up: the bot's wiring, not the league's
    # data (#439).
    ("framework/services/queue/change_queue.py", "_types"),
    # The interactions whose member has been warned that the log channel failed, by id; each
    # lapses with its interaction's 14 minutes (#439).
    ("framework/services/posting/output_router.py", "_warned"),
    # The connections kept idle to be lent again: the bot's wiring, not league data. Each is
    # re-checked against the database file's identity before it is lent, so a factory reset or a
    # restore that replaces the file leaves none serving the old one (#540).
    ("framework/db/database.py", "_idle"),
}


def _stores() -> set[tuple[str, str]]:
    found = set()
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for match in _STORE.finditer(text):
            found.add((path.relative_to(SRC).as_posix(), match.group(1)))
    return found


def _moving() -> set[tuple[str, str]]:
    """Both addresses of every store the plan moves."""
    return set(MOVING) | {(to, name) for (_, name), (to, _commit) in MOVING.items()}


def test_every_store_is_cleared_or_exempt():
    unaccounted = sorted(
        _stores() - CLEARED - EXEMPT - set(LEAVING) - _moving() - set(ARRIVING_EXEMPT)
    )
    assert unaccounted == [], (
        f"clear_in_memory_state does not clear {unaccounted}; clear it there, or through a "
        f"subscriber the builder signs up to the bot's hook for the clear, or exempt it here "
        f"with the reason it holds no league state"
    )


@pytest.mark.xfail(strict=True, reason="#922: the open panels are held in no store")
def test_the_register_names_no_store_that_does_not_exist():
    stores = _stores()
    assert sorted((CLEARED | EXEMPT) - stores) == []
    assert not (set(LEAVING) & (CLEARED | EXEMPT))
    assert not ((_moving() | set(ARRIVING_EXEMPT)) & (CLEARED | EXEMPT | set(LEAVING)))
    stranded = sorted(
        (old, to) for old, (to, _commit) in MOVING.items()
        if old not in stores and (to, old[1]) not in stores
    )
    assert stranded == [], f"a moving store stands at neither address: {stranded}"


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


@pytest.mark.xfail(strict=True, reason="#922: the open panels are held in no store")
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
            lapse_detail="Nothing was changed.", **panel_about("round.cancel:1"),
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
