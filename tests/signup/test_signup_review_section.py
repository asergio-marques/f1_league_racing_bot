"""Signup's section of a season review, handed to core through the review sections hook (#283).

Its words are those the season cog wrote until the section moved into the module. Whether a
nationality is asked is the image module's switch, which signup asks of the drawing its wiring
hands it, through core's reader (#878).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from tests.support.switches import answer_switch

_LINES = [
    "**Signup Config**",
    "  • Channel: <#900>",
    "  • Time type: Time Trial",
    "  • Time image: Required",
    "  • Nationality: Not required",
    "  • Available slots: Sunday 20:00",
    "",
]

def _service(*, configured: bool = True, channel_id: int | None = 900) -> MagicMock:
    service = MagicMock()
    # The league's database, which core's reader opens to ask the drawing on.
    service._db_path = ":memory:"
    service.get_config = AsyncMock(
        return_value=SimpleNamespace(signup_channel_id=channel_id) if configured else None
    )
    service.get_settings = AsyncMock(return_value=SimpleNamespace(
        time_type="TIME_TRIAL", time_image_required=True
    ))
    service.get_slots = AsyncMock(
        return_value=[SimpleNamespace(display_label="Sunday 20:00")]
    )
    return service


def _modules(on: bool) -> MagicMock:
    modules = MagicMock()
    answer_switch(modules, "signup", on)
    return modules


def _drawing(accepted: bool = False) -> MagicMock:
    """The image drawing, answering whether the image module's nationality switch is on."""
    drawing = MagicMock()
    drawing.nationality_accepted_on = AsyncMock(return_value=accepted)
    return drawing


async def _section(service, on: bool, review: str, drawing: MagicMock | None = None):
    from leaguebot.core.services.seasons.review_sections import Review
    from leaguebot.signup.services.signup_module_service import review_section

    return await review_section(service, _modules(on), drawing or _drawing(), review=Review[review],
                                season_id=1, division_ids=[10])


@pytest.mark.parametrize(("review", "note"), [
    pytest.param("PLACEMENTS", "Channel: <#900>"),
    pytest.param("CONFIGURATION", "Channel: <#900>"),
])
async def test_signup_hands_its_section_to_each_review(review, note):
    """Signup on, its channel set, its settings and one slot, the image nationality switch off:
    each review gets the Signup Config section, and the channel to show beside signup's line in
    its Modules section."""
    section = await _section(_service(), True, review)

    assert section.module == "signup"
    assert section.lines == _LINES
    assert section.modules_note == note


async def test_a_placements_review_with_no_signup_configuration_names_no_channel():
    """Signup on and never configured: no channel beside its line in the Modules section, and the
    Signup Config section says the channel is not configured."""
    section = await _section(_service(configured=False), True, "PLACEMENTS")

    assert section.modules_note is None
    assert section.lines[1] == "  • Channel: *(not configured)*"


async def test_a_placements_review_with_no_signup_channel_says_so_beside_its_module():
    """Signup on and configured, but with no channel set: the Modules section shows "Channel:
    *(not configured)*" beside its line, and the Signup Config section says the same."""
    section = await _section(_service(channel_id=None), True, "PLACEMENTS")

    assert section.modules_note == "Channel: *(not configured)*"
    assert section.lines[1] == "  • Channel: *(not configured)*"


@pytest.mark.parametrize("review", [
    pytest.param("PLACEMENTS"),
    pytest.param("CONFIGURATION"),
])
async def test_signup_hands_nothing_while_it_is_off(review):
    """Signup off: no section, and nothing of signup's is read, nor the image switch asked."""
    service, drawing = _service(), _drawing()

    assert await _section(service, False, review, drawing) is None
    service.get_config.assert_not_awaited()
    drawing.nationality_accepted_on.assert_not_awaited()


async def test_the_nationality_line_states_the_image_switch():
    """Signup on and configured, and the image module's nationality switch on: the Signup Config
    section says a nationality is required, as the drawing answers."""
    section = await _section(_service(), True, "CONFIGURATION", _drawing(accepted=True))

    assert section.lines[4] == "  • Nationality: Required"
