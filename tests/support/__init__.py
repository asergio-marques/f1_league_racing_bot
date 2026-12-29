"""Shared fixtures for the test suite."""

#: Each `/images test` kind but the verdict banner -> the templates it renders, for the tests
#: that want every kind and its templates. The banner is drawn in tests of its own.
#:
#: The other eight aspects, with weather split into its four kinds: 8 - 1 + 4 = 11. Four kinds
#: cover more than one template.
KIND_TEMPLATES: dict[str, tuple[str, ...]] = {
    "calendar": ("calendar_template",),
    "lineup": ("lineup_template",),
    "results": ("results_qualifying_template", "results_race_template"),
    "standings": ("standings_drivers_template", "standings_constructors_template"),
    "attendance": ("attendance_template",),
    "rsvp": ("rsvp_template",),
    "weather-p1": ("weather_p1_template",),
    "weather-p2": ("weather_p2_template", "weather_p2_sprint_template"),
    "weather-p3": ("weather_p3_template", "weather_p3_sprint_template"),
    "weather-mystery": ("weather_mystery_template",),
    # Singular, as the command is named.
    "verdict": ("verdicts_template",),
}
