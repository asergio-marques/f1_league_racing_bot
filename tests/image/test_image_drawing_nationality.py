"""The image module's answer to whether a nationality is accepted (#878).

Core asks it through its `ImageDrawing` protocol (`core/services/modules/image_drawing.py`), on the
connection the caller holds, and the image module answers in
`image/services/render/image_drawing.py` from its nationality switch: whatever the image module's
own switch says, and on where the league holds no image configuration at all. Core's side is
tested against a stand-in for this drawing, under `tests/core/`.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.switches import answer_switch

#: Why each test here fails until #878 builds the answer.
NOT_BUILT = "#878: the image drawing does not answer `nationality_accepted_on` yet"


def _drawing(*, images_on: bool):
    """Image's drawing over doubles of its services, the module's switch answering *images_on*.
    The configuration service refuses to be read, as a read on a second connection while the
    caller's is open would be."""
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    modules = MagicMock()
    answer_switch(modules, "images", images_on)
    service = MagicMock()
    service.get_config = AsyncMock(side_effect=AssertionError("read on a second connection"))
    return ImageDrawing(
        modules, service, MagicMock(),
        renderer=MagicMock(), post_log=AsyncMock(), db_path=":memory:",
    )


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "league.db")
    await run_migrations(path)
    return path


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
@pytest.mark.parametrize("images_on", [True, False], ids=["images-on", "images-off"])
@pytest.mark.parametrize("accepted", [True, False], ids=["switch-on", "switch-off"])
async def test_the_drawing_answers_the_stored_switch_whatever_the_module_s_switch(
    db_path, images_on, accepted
):
    """The league's image configuration holds the nationality switch on or off, with the image
    module on or off: asked on the caller's connection, the drawing answers the switch as stored,
    never reading it on a second connection."""
    drawing = _drawing(images_on=images_on)
    async with get_connection(db_path) as db:
        await db.execute("INSERT OR IGNORE INTO image_config (id) VALUES (1)")
        await db.execute(
            "UPDATE image_config SET module_enabled = ?, nationality_accepted = ?",
            (int(images_on), int(accepted)),
        )
        await db.commit()

        assert await drawing.nationality_accepted_on(db) is accepted


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
async def test_the_drawing_answers_on_where_the_league_holds_no_image_configuration(db_path):
    """A league that has never had the image module on holds no image configuration: asked on
    the caller's connection, the drawing answers that a nationality is accepted, the switch's
    default."""
    drawing = _drawing(images_on=False)
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM image_config")
        await db.commit()

        assert await drawing.nationality_accepted_on(db) is True
