"""The kinds of weather's posts, and how a forecast clean-up names what it deletes."""

from __future__ import annotations

from collections.abc import Iterable


#: The names weather's records of posts carry, one a kind of post.
FORECAST_POST = "weather.forecast"
MYSTERY_NOTICE_POST = "weather.mystery_notice"
WITHDRAWN_NOTICE_POST = "weather.withdrawn_notice"
CANCELLATION_NOTE_POST = "weather.cancellation_note"
POST_KINDS = (FORECAST_POST, MYSTERY_NOTICE_POST, WITHDRAWN_NOTICE_POST, CANCELLATION_NOTE_POST)

#: The records of the note of a cancelled division or season, which is said once.
CANCELLED_SCOPE_NOTE = "weather.cancelled_scope_note"

#: The mark of a round whose posts `/test-mode advance` took down before a day after it: its own
#: kind, so that no other mark of the round, such as a notice given early, reads as this one.
TAKEN_DOWN_EARLY = "weather.taken_down_early"

#: The kind of the save `/test-mode advance` asks for one of weather's steps.
ADVANCE = "weather.advance"

#: The number by which a clean-up's name tells the notice that a round's forecasts no longer
#: stand, posted when an amendment withdraws them. It is no forecast and no phase.
INVALIDATION_NOTICE = 4

def forecasts_named(phases: Iterable[int]) -> str:
    """What a clean-up deletes, named by its phases as every text of the clean-up names them:
    "the Phase 2 forecast", "the Phase 1 and 2 forecasts", or "the forecast" where no phase is
    known. A mystery round's notice (phase 0) is "the mystery round notice" and the invalidation
    notice "the invalidation notice", never a phase, and each stands first beside any forecast:
    "the mystery round notice and the Phase 3 forecast". Here so that weather's changes, its
    restart and its advance step name the clean-up alike, the phase it really deletes and never
    one that is not standing."""
    known = sorted(set(phases))
    named = [
        name
        for kind, name in (
            (0, "the mystery round notice"), (INVALIDATION_NOTICE, "the invalidation notice"),
        )
        if kind in known
    ]
    forecasts = [phase for phase in known if phase not in (0, INVALIDATION_NOTICE)]
    if len(forecasts) == 1:
        named.append(f"the Phase {forecasts[0]} forecast")
    elif forecasts:
        listed = ", ".join(str(phase) for phase in forecasts[:-1])
        named.append(f"the Phase {listed} and {forecasts[-1]} forecasts")
    if not named:
        return "the forecast"
    if len(named) == 1:
        return named[0]
    return f"{', '.join(named[:-1])} and {named[-1]}"
