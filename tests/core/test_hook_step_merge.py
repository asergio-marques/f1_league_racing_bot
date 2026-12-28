"""The step definitions the modules hand a hook, merged by name (#814, Gate 1).

`steps_of_the_modules` merges the steps each subscriber of a hook hands back, so that a change
type registers steps core does not name. Two parts handing back one name are merged into one
step only where they hand back the same step, as two modules may each hand back the
`delete_replaced` job; where the two steps differ, the merge refuses as the
change types are built at start-up, naming the step, rather than letting the later one silently
run every job of that name under its own rules. Each change type that gathers its steps from a hook
refuses the same way.
"""
from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import pytest

from leaguebot.core.services.drivers.driver_changes import driver_reassign_change
from leaguebot.core.services.modules.dated_pictures import dated_pictures_change
from leaguebot.core.services.rounds.round_amend_change import round_amend_change, round_rearm_change
from leaguebot.core.services.seasons.season_approval_change import season_approval_change
from leaguebot.core.services.seasons.season_end_changes import season_complete_change
from leaguebot.core.services.seasons.season_lifecycle_service import steps_of_the_modules
from leaguebot.framework.services.posting.standing_posts import (
    DELETE_REPLACED,
    delete_replaced_step,
)
from leaguebot.framework.services.queue.change_types import ChangeType, Step, StepKind, StepResult
from leaguebot.framework.utils.hooks import Hook


async def _post(_ctx: Any) -> StepResult:
    return StepResult()


async def _post_differently(_ctx: Any) -> StepResult:
    return StepResult()


def _hook(*handed: dict[str, Step]) -> Hook:
    """A hook whose subscribers, in order, hand back each of *handed*."""
    hook = Hook()
    for steps in handed:
        hook.subscribe(lambda steps=steps, **_: steps)
    return hook


def test_the_same_step_handed_back_by_two_parts_is_kept_once():
    """Two modules each hand back the `delete_replaced` job, built alike, beside a step of their
    own (a calendar's post, a sheet's repost). The merge keeps all three, `delete_replaced`
    once."""
    hook = _hook(
        {DELETE_REPLACED: delete_replaced_step(), "post_calendar": Step(
            "post_calendar", StepKind.ACT, _post)},
        {DELETE_REPLACED: delete_replaced_step(), "redraw_sheet": Step(
            "redraw_sheet", StepKind.ACT, _post)},
    )

    steps = steps_of_the_modules(hook)

    assert sorted(steps) == [DELETE_REPLACED, "post_calendar", "redraw_sheet"]
    assert steps[DELETE_REPLACED] == delete_replaced_step()


def test_two_parts_defining_one_step_name_differently_are_refused():
    """Two parts hand back a step named `redraw` that runs differently. The merge refuses with an
    error naming `redraw`, rather than keep the later one."""
    hook = _hook(
        {"redraw": Step("redraw", StepKind.ACT, _post)},
        {"redraw": Step("redraw", StepKind.ACT, _post_differently)},
    )

    with pytest.raises(ValueError, match="redraw"):
        steps_of_the_modules(hook)


#: Change types whose steps core gathers from a hook of the modules' steps, each by its builder and
#: the name of that hook among the builder's arguments.
_GATHERED = [
    pytest.param(round_amend_change, "amendment_steps", id="round-amend"),
    pytest.param(round_rearm_change, "amendment_steps", id="round-rearm"),
    pytest.param(driver_reassign_change, "driver_account_changed_steps", id="driver-reassign"),
    pytest.param(season_complete_change, "season_completed_steps", id="season-complete"),
    pytest.param(season_approval_change, "placements_confirmed_steps", id="season-approval"),
    pytest.param(dated_pictures_change, "picture_dates_restyled_steps", id="dated-pictures"),
]


@pytest.mark.parametrize("build, steps_hook", _GATHERED)
def test_a_change_gathering_two_different_steps_of_one_name_is_refused_as_it_is_built(
    build: Callable[..., ChangeType], steps_hook: str,
):
    """Two modules hand the change's steps hook a step named `redraw` that runs differently. The
    change type refuses to be built, naming `redraw`, so the bot does not start with the later
    module's step run in place of the earlier's. Everything else the builder takes is a stand-in."""
    handed: dict[str, Any] = {name: MagicMock() for name in inspect.signature(build).parameters}
    handed[steps_hook] = _hook(
        {"redraw": Step("redraw", StepKind.ACT, _post)},
        {"redraw": Step("redraw", StepKind.ACT, _post_differently)},
    )

    with pytest.raises(ValueError, match="two parts define the step 'redraw' differently"):
        build(**handed)
