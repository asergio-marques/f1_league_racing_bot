"""The kinds of weather's forecast changes, and how a forecast clean-up names what it deletes."""

from __future__ import annotations

from collections.abc import Iterable


#: The kinds of weather's forecast changes. Core names none of them: weather reads what is still
#: unfinished of each for its own steps of `/test-mode advance`, and asks for them itself.
FORECAST = "weather.forecast"
FORECAST_CLEAN_UP = "weather.forecast.clean_up"

#: The names weather's records of posts carry, one a kind of post.
FORECAST_POST = "weather.forecast"
MYSTERY_NOTICE_POST = "weather.mystery_notice"
WITHDRAWN_NOTICE_POST = "weather.withdrawn_notice"
CANCELLATION_NOTE_POST = "weather.cancellation_note"
POST_KINDS = (FORECAST_POST, MYSTERY_NOTICE_POST, WITHDRAWN_NOTICE_POST, CANCELLATION_NOTE_POST)

#: The kind of the save `/test-mode advance` asks for one of weather's steps.
ADVANCE = "weather.advance"

#: The kind under which `forecast_messages` records the notice that a round's forecasts no longer
#: stand, posted when an amendment withdraws them. It is no forecast and no phase.
INVALIDATION_NOTICE = 4

#: The kinds of post a clean-up deletes: whichever of them still stands a day after the race. A
#: mystery round's notice (phase 0) and the invalidation notice (`INVALIDATION_NOTICE`) are no
#: forecasts and are taken down like one. One set, read by the change, the amendment, the recovery
#: and the advance, so that none of them can drift from the others. The reads of
#: `forecast_messages` bind it as five parameters, in a plain string the architecture check on
#: table ownership can scan, so a change to its length changes theirs.
CLEAN_UP_PHASES = (0, 1, 2, 3, INVALIDATION_NOTICE)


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
