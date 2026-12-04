"""The named sets of round states, and the rules each of them encodes.

Three frozensets in `core/models/round.py` carry rules that several modules read rather than
restate: which states hold a round open, which allow it to be cancelled, and which only the
results module can move it out of. Each is pinned here because the cost of getting one wrong
is not a failing test somewhere else — it is a season that cannot be completed.
"""
from __future__ import annotations

import pytest

from leaguebot.core.models.round import (
    ROUND_AWAITING_RESULTS_MODULE,
    ROUND_CANCELLABLE,
    ROUND_TERMINAL,
    RoundStatus,
)


def test_the_terminal_states_are_the_two_that_hold_nothing_open() -> None:
    assert ROUND_TERMINAL == {"FINAL", "CANCELLED"}


def test_a_round_may_only_be_cancelled_before_its_results_are_entered() -> None:
    """Once results are in, the drivers have reports and appeals to lodge."""
    assert ROUND_CANCELLABLE == {"NOT_RUN", "AWAITING_RESULTS"}


def test_the_results_module_owns_the_three_awaiting_states() -> None:
    assert ROUND_AWAITING_RESULTS_MODULE == {
        "AWAITING_RESULTS",
        "AWAITING_REPORT_VERDICTS",
        "AWAITING_APPEAL_VERDICTS",
    }


def test_not_run_is_not_the_results_module_s_to_close() -> None:
    """It waits on the clock, not on results — issue #167.

    The `results.submission.open` change's `start_round` step closes a NOT_RUN round as FINAL
    when its moment arrives with the module off, and the round still has its weather and its
    check-in to run first. Adding NOT_RUN here would have disabling the module end rounds that
    have not been raced.
    """
    assert RoundStatus.NOT_RUN.value not in ROUND_AWAITING_RESULTS_MODULE


def test_a_round_the_results_module_owns_is_never_already_done() -> None:
    """Disabling the module closes these rounds, so it must not reopen a settled one."""
    assert ROUND_AWAITING_RESULTS_MODULE.isdisjoint(ROUND_TERMINAL)


def test_the_three_sets_account_for_every_state_between_them() -> None:
    """A state in none of them is one no rule reaches — worth failing over. And every state
    they name is a real round status."""
    covered = ROUND_TERMINAL | ROUND_CANCELLABLE | ROUND_AWAITING_RESULTS_MODULE
    assert covered == {s.value for s in RoundStatus}


REARM_OWED_NOT_YET = "#718: there is no one judge of what a re-arming owes a round (`rearm_owed`)"


@pytest.mark.xfail(strict=True, reason=REARM_OWED_NOT_YET)
@pytest.mark.parametrize("not_held", [False, True], ids=["held", "not held"])
@pytest.mark.parametrize(("status", "owed"), [
    ("NOT_RUN", "FULL"),
    ("AWAITING_RESULTS", "FULL"),
    ("AWAITING_REPORT_VERDICTS", "CLEAN_UPS"),
    ("AWAITING_APPEAL_VERDICTS", "CLEAN_UPS"),
    ("FINAL", "CLEAN_UPS"),
    ("CANCELLED", None),
])
def test_what_a_re_arming_owes_a_round(status: str, owed: str | None, not_held: bool) -> None:
    """The one judge every re-arming asks, the bot's after a refused cancellation and a
    manager's `/round rearm` alike. A round that may still be cancelled owes its whole timed
    work; one raced (awaiting verdicts, or final) owes its next-day clean-ups alone; one ended
    cancelled for every session being entered as not held keeps its clean-ups, and one called
    off owes nothing. Whether its sessions were held matters only to a cancelled round."""
    from leaguebot.core.models.round import RearmOwed, rearm_owed

    expected = owed or ("CLEAN_UPS" if not_held else "NONE")
    assert rearm_owed(status, not_held) is RearmOwed[expected]
    assert {each.name for each in RearmOwed} == {"FULL", "CLEAN_UPS", "NONE"}
