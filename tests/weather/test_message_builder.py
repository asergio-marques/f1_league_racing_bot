"""Unit tests for message_builder slot-simplification helpers.

The forecast's rules are [WTH-PST-011, WTH-PST-012, WTH-PST-013], the log's [WTH-LOG-007]:
  - When all drawn slots for a session are the exact same weather type AND len > 1:
      forecast: single type label (e.g. "Clear")
      log:      "<type> (draws: <slot>, <slot>, ...)"
  - Otherwise: existing arrow-joined format.
  - Single-slot sessions (len == 1) are EXEMPT — no simplification treatment.
"""

import re

import pytest
from leaguebot.weather.utils.message_builder import format_slots_for_forecast, format_slots_for_log


# ---------------------------------------------------------------------------
# format_slots_for_forecast
# ---------------------------------------------------------------------------

class TestFormatSlotsForForecast:

    @pytest.mark.parametrize(
        ("slots", "expected"),
        [
            (["Clear", "Clear", "Clear"], "Clear"),
            (["Light Cloud", "Light Cloud"], "Light Cloud"),
            (["Overcast", "Overcast", "Overcast"], "Overcast"),
            (["Wet", "Wet"], "Wet"),
            (["Very Wet", "Very Wet", "Very Wet", "Very Wet"], "Very Wet"),
        ],
        ids=["clear", "light_cloud", "overcast", "wet", "very_wet"],
    )
    def test_all_same_type(self, slots, expected):
        """All-same multi-slot, for each canonical type: the single type label."""
        assert format_slots_for_forecast(slots) == expected

    @pytest.mark.parametrize(
        ("slots", "expected"),
        [
            (["Clear", "Wet", "Clear"], "*Clear* → *Wet* → *Clear*"),
            (["Clear", "Light Cloud", "Overcast"], "*Clear* → *Light Cloud* → *Overcast*"),
            (["Clear", "Clear", "Wet"], "*Clear* → *Clear* → *Wet*"),
        ],
        ids=["two_types", "all_different", "nearly_same_last_differs"],
    )
    def test_mixed_types(self, slots, expected):
        """Mixed types: no simplification."""
        assert format_slots_for_forecast(slots) == expected

    @pytest.mark.parametrize(
        ("slots", "expected"),
        [(["Clear"], "Clear"), (["Wet"], "Wet"), (["Overcast"], "Overcast")],
        ids=["clear", "wet", "overcast"],
    )
    def test_single_slot_is_exempt(self, slots, expected):
        """A single slot is exempt: a plain label, no italic wrapper, no arrow, no parens."""
        result = format_slots_for_forecast(slots)
        assert result == expected
        assert "draws" not in result
        assert "→" not in result


# ---------------------------------------------------------------------------
# format_slots_for_log
# ---------------------------------------------------------------------------

class TestFormatSlotsForLog:

    @pytest.mark.parametrize(
        ("slots", "expected"),
        [
            (["Clear", "Clear", "Clear"], "Clear (draws: Clear, Clear, Clear)"),
            (["Light Cloud", "Light Cloud"], "Light Cloud (draws: Light Cloud, Light Cloud)"),
            (["Overcast", "Overcast", "Overcast"],
             "Overcast (draws: Overcast, Overcast, Overcast)"),
            (["Wet", "Wet"], "Wet (draws: Wet, Wet)"),
            (["Very Wet", "Very Wet", "Very Wet", "Very Wet"],
             "Very Wet (draws: Very Wet, Very Wet, Very Wet, Very Wet)"),
        ],
        ids=["clear", "light_cloud", "overcast", "wet", "very_wet_four_slots"],
    )
    def test_all_same_type(self, slots, expected):
        """All-same multi-slot: simplified, with the raw draws in parens."""
        assert format_slots_for_log(slots) == expected

    @pytest.mark.parametrize(
        ("slots", "expected"),
        [
            (["Clear", "Wet"], "Clear → Wet"),
            (["Clear", "Light Cloud", "Overcast"], "Clear → Light Cloud → Overcast"),
            (["Wet", "Wet", "Clear"], "Wet → Wet → Clear"),
        ],
        ids=["two_types", "three_types", "nearly_same_last_differs"],
    )
    def test_mixed_types(self, slots, expected):
        """Mixed types: plain arrow-joined, no parens."""
        result = format_slots_for_log(slots)
        assert result == expected
        assert "(draws:" not in result

    @pytest.mark.parametrize(
        ("slots", "expected"),
        [(["Overcast"], "Overcast"), (["Clear"], "Clear")],
        ids=["overcast", "clear"],
    )
    def test_single_slot_is_exempt(self, slots, expected):
        """A single slot is exempt: a plain label, no arrow, no parens."""
        result = format_slots_for_log(slots)
        assert result == expected
        assert "draws" not in result
        assert "→" not in result


# ---------------------------------------------------------------------------
# The three shared renderings
#
# [IMG-SHW-003] obliges the graphic and the message to draw a shared value from one
# rendering, so each of the three is a function of its own, tested here without composing a
# whole Discord message around it.
# ---------------------------------------------------------------------------

from leaguebot.weather.utils.message_builder import (  # noqa: E402
    PHASE_DESCRIPTIONS,
    format_rain_probability,
    format_session_weather_type,
    format_slot_sequence,
    phase1_message,
    phase2_message,
    phase3_message,
    session_type_label,
)


class TestFormatRainProbability:
    """The likelihood of rain, rounded to the nearest whole number [WTH-PST-008].

    Pinned on its own because a rendering no test asserts on can drift from the weather
    module's rule unseen, in the message and in the pictures alike.
    """

    def test_a_value_that_is_not_a_whole_percentage_rounds_to_the_nearest(self):
        assert format_rain_probability(0.3047) == "30%"
        assert format_rain_probability(0.3062) == "31%"

    def test_it_rounds_half_up_rather_than_to_even(self):
        # Python's round() would give 12 for 12.5 and 14 for 13.5; half-up gives 13 and 14.
        assert format_rain_probability(0.125) == "13%"
        assert format_rain_probability(0.135) == "14%"

    def test_the_bounds_are_whole(self):
        assert format_rain_probability(0.0) == "0%"
        assert format_rain_probability(1.0) == "100%"

    def test_no_decimal_point_survives(self):
        for raw in (0.0001, 0.5555, 0.9999):
            assert "." not in format_rain_probability(raw)

    def test_the_message_and_the_rendering_agree(self):
        rendered = format_rain_probability(0.3047)
        assert rendered in phase1_message(1, "Spa", 0.3047)


class TestFormatSessionWeatherType:
    """The type drawn for a session — one of exactly three [WTH-PST-016]."""

    @pytest.mark.parametrize(
        "raw,expected", [("sunny", "Sunny"), ("mixed", "Mixed"), ("rain", "Rain")]
    )
    def test_the_three_types(self, raw, expected):
        assert format_session_weather_type(raw) == expected


class TestFormatSlotSequence:
    """The sequence as a value, with the channel's emphasis left to the message."""

    def test_a_varying_sequence_carries_no_emphasis(self):
        assert format_slot_sequence(["Clear", "Wet"]) == "Clear → Wet"
        assert "*" not in format_slot_sequence(["Clear", "Light Cloud", "Overcast"])

    def test_the_forecast_message_still_emphasises(self):
        assert format_slots_for_forecast(["Clear", "Wet"]) == "*Clear* → *Wet*"

    def test_the_two_collapse_identically_for_one_weather(self):
        for slots in (["Clear"], ["Wet", "Wet"], ["Very Wet", "Very Wet", "Very Wet"]):
            assert format_slot_sequence(slots) == format_slots_for_forecast(slots)
            assert "*" not in format_slot_sequence(slots)
            assert format_slot_sequence(slots) == slots[0]

    def test_stripping_the_emphasis_is_never_the_graphic_s_job(self):
        """The value comes out unadorned; the message adds markup on top of it."""
        plain = format_slot_sequence(["Clear", "Wet", "Overcast"])
        emphasised = format_slots_for_forecast(["Clear", "Wet", "Overcast"])
        assert emphasised.replace("*", "") == plain


class TestSessionTypeLabel:
    """A session's name without its length, for the message and the picture [WTH-PST-015]."""

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("SHORT_SPRINT_QUALIFYING", "Sprint Qualifying"),
            ("LONG_SPRINT_RACE", "Sprint Race"),
            ("SHORT_FEATURE_QUALIFYING", "Feature Qualifying"),
            ("LONG_FEATURE_RACE", "Feature Race"),
            ("SHORT_QUALIFYING", "Qualifying"),
            ("LONG_RACE", "Race"),
            ("FULL_QUALIFYING", "Qualifying"),
            ("FULL_RACE", "Race"),
        ],
    )
    def test_the_length_qualifier_is_stripped(self, raw, expected):
        assert session_type_label(raw) == expected


# ---------------------------------------------------------------------------
# How a forecast names itself (issue #112)
#
# The three posts described their own timing in fixed wording — "(5 days out)", "(2 days
# out)", "(2 hours out)" — and pointed forward to fixed ones. None of the builders was given
# the league's configured deadlines, so every league but one left on the defaults was told
# the wrong time. Nothing in the suite asserted on a heading, which is how it sat there.
# ---------------------------------------------------------------------------


def _phase1() -> str:
    return phase1_message(1, "Spa", 0.30)


def _phase2() -> str:
    return phase2_message(1, "Spa", [("Qualifying", "rain"), ("Race", "mixed")])


def _phase3() -> str:
    return phase3_message(
        1, "Spa", [("Qualifying", ["Clear"]), ("Race", ["Wet", "Very Wet"])]
    )


#: Phase → the builder that composes it. Parametrised over the *number* rather than over an
#: already-built message, so that a builder which raises fails the test that exercises it
#: instead of erroring the whole module at collection.
BUILDERS = {1: _phase1, 2: _phase2, 3: _phase3}


class TestAForecastNamesNoHorizon:
    """No forecast describes when it was posted or when the next one arrives (#112)."""

    @pytest.mark.parametrize("phase", [1, 2, 3])
    def test_no_message_names_a_horizon(self, phase):
        """The wording the issue reported, in every form it took."""
        message = BUILDERS[phase]()
        for horizon in ("days out", "hours out", "T−2", "T-2", "T−5", "T-5"):
            assert horizon not in message

    @pytest.mark.parametrize("phase", [1, 2, 3])
    def test_no_message_counts_days_or_hours_at_all(self, phase):
        """A number of days or hours in any phrasing, not just the three literals replaced.

        The fix is that a forecast says nothing about its own timing — a rewording that
        reintroduced "in 5 days" or "2 hours before" would pass the test above and still be
        the defect.
        """
        assert not re.search(r"\d+\s*(day|hour)", BUILDERS[phase](), re.IGNORECASE)

    @pytest.mark.parametrize("phase", [1, 2, 3])
    def test_each_message_is_titled_by_its_phase_description(self, phase):
        heading = BUILDERS[phase]().splitlines()[0]
        assert PHASE_DESCRIPTIONS[phase] in heading

    def test_no_message_names_a_phase_number(self):
        """The heading read "Phase 1", "Phase 2", "Phase 3"; the description replaces it.

        The graphics have never drawn a phase number [WTH-PST-006] and the text no longer
        does either, the two now naming a phase from one constant.
        """
        for message in (_phase1(), _phase2(), _phase3()):
            assert "Phase 1" not in message
            assert "Phase 2" not in message
            assert "Phase 3" not in message

    def test_the_phase_descriptions_are_the_three_the_spec_names(self):
        """One constant names the phase in the message, and in the picture weather hands it
        (#287, W288)."""
        assert PHASE_DESCRIPTIONS == {
            1: "Initial chance of rain",
            2: "Initial session forecast",
            3: "Final session forecast",
        }

    def test_the_earlier_phases_still_promise_a_closer_forecast(self):
        """The weather spec obliges phase 1 to say a more detailed forecast follows [WTH-PST-007].

        Dropping the horizon does not drop the promise — only the hour it named.
        """
        assert "will follow" in _phase1()
        assert "will follow" in _phase2()

    def test_the_final_forecast_promises_nothing_further(self):
        assert "will follow" not in _phase3()

    def test_phase_2_says_the_forecast_to_come_is_the_accurate_one(self):
        """The qualitative statement that replaced the timing (decided 2026-09-20).

        Accuracy is the whole of what phase 2 says about the forecast following it; the
        wording was shortened to one line on 2026-09-20.
        """
        assert "accurate" in _phase2()


# ---------------------------------------------------------------------------
# The forecast's text, built from the recorded draw (#439, slice 6)
#
# A forecast is posted by a job after its draw, and a retry composes the text when it is sent:
# so the text is built from the payload the draw recorded, and must read exactly as the forecast
# built at the draw did.
# ---------------------------------------------------------------------------

from leaguebot.weather.utils.message_builder import mystery_notice_message  # noqa: E402

#: Each phase's recorded payload, as its draw writes it, and the forecast built at the draw.
RECORDED = {
    0: (None, lambda: mystery_notice_message()),
    1: ({"phase": 1, "track": "Spa", "rpc": 0.3}, lambda: phase1_message(801, "Spa", 0.3)),
    2: (
        {"phase": 2, "track": "Spa", "rpc": 0.3, "session_draws": [
            {"session_id": 1, "session_type": "SHORT_QUALIFYING", "slot": "rain"},
            {"session_id": 2, "session_type": "LONG_RACE", "slot": "mixed"},
        ]},
        lambda: phase2_message(801, "Spa", [(session_type_label("SHORT_QUALIFYING"), "rain"),
                                            (session_type_label("LONG_RACE"), "mixed")]),
    ),
    3: (
        {"phase": 3, "track": "Spa", "rpc": 0.3, "session_draws": [
            {"session_id": 1, "session_type": "SHORT_QUALIFYING", "slot_type": "sunny",
             "n_slots": 1, "slots": ["Clear"], "slots_display": "Clear"},
            {"session_id": 2, "session_type": "LONG_RACE", "slot_type": "rain", "n_slots": 2,
             "slots": ["Wet", "Very Wet"], "slots_display": "Wet → Very Wet"},
        ]},
        lambda: phase3_message(801, "Spa", [(session_type_label("SHORT_QUALIFYING"), ["Clear"]),
                                            (session_type_label("LONG_RACE"),
                                             ["Wet", "Very Wet"])]),
    ),
}


@pytest.mark.parametrize("phase", [0, 1, 2, 3])
def test_the_forecast_text_is_built_from_the_recorded_draw(phase):
    from leaguebot.weather.utils.message_builder import forecast_text

    payload, built_at_the_draw = RECORDED[phase]

    assert forecast_text(phase, 801, payload) == built_at_the_draw()


@pytest.mark.parametrize("phase", [1, 2, 3])
def test_a_phase_with_no_recorded_draw_has_no_text_rather_than_the_mystery_notice(phase):
    """A forecast of Phases 1 to 3 is built from the draw its phase recorded. Where none is handed
    over, its text is refused (a ValueError, which stops the queue at the post) rather than the
    mystery round notice being posted as that phase's forecast."""
    from leaguebot.weather.utils.message_builder import forecast_text

    with pytest.raises(ValueError):
        forecast_text(phase, 801, None)


def test_the_calculation_log_shows_its_payload_s_characters_as_written():
    """A manager reads the calculation log in Discord, where an escape such as the arrow's code
    shows as its code: Interlagos and a slot sequence "Clear → Overcast" appear as written, and
    the block still parses back to the payload it was built from (#703)."""
    import json

    from leaguebot.weather.utils.message_builder import phase_log_message

    track = "Autódromo José Carlos Pace"
    payload = {"track": track, "slots_display": "Clear → Overcast"}

    logged = phase_log_message(3, "round 3 in **Pro**", track, payload)

    body = logged.split("```json\n", 1)[1].rsplit("\n```", 1)[0]
    assert f'"track": "{track}"' in body
    assert '"slots_display": "Clear → Overcast"' in body
    assert chr(92) + "u" not in logged
    assert json.loads(body) == payload


@pytest.mark.parametrize("phase", [1, 2, 3])
def test_a_forecast_with_no_division_role_writes_no_mention(phase):
    """A phase's forecast text is composed for a division with no role set: it names the track and
    mentions no role at all, rather than the role `<@&0>`."""
    from leaguebot.weather.utils.message_builder import forecast_text

    text = forecast_text(phase, None, RECORDED[phase][0])

    assert "Spa" in text
    assert "<@&" not in text
