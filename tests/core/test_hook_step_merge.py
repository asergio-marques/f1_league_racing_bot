"""The step definitions the modules hand a hook, merged by name (#814, Gate 1).

`steps_of_the_modules` merges the steps each subscriber of a hook hands back, so that a change
type registers steps core does not name. Two parts handing back one name are merged into one
step only where they hand back the same step, as two modules may each hand back the
`delete_replaced` job; where the two steps differ, the merge refuses as the
change types are built at start-up, naming the step, rather than letting the later one silently
run every job of that name under its own rules.
"""
from __future__ import annotations

from typing import Any

import pytest

from leaguebot.core.services.seasons.season_lifecycle_service import steps_of_the_modules
from leaguebot.framework.services.posting.standing_posts import (
    DELETE_REPLACED,
    delete_replaced_step,
)
from leaguebot.framework.services.queue.change_types import Step, StepKind, StepResult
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


@pytest.mark.xfail(strict=True, reason="#814: a step name two parts define differently is not "
                                       "refused; the later silently replaces the earlier")
def test_two_parts_defining_one_step_name_differently_are_refused():
    """Two parts hand back a step named `redraw` that runs differently. The merge refuses with an
    error naming `redraw`, rather than keep the later one."""
    hook = _hook(
        {"redraw": Step("redraw", StepKind.ACT, _post)},
        {"redraw": Step("redraw", StepKind.ACT, _post_differently)},
    )

    with pytest.raises(ValueError, match="redraw"):
        steps_of_the_modules(hook)
