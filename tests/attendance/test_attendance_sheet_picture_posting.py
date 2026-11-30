"""The attendance sheet's posting path (041, US2).

Covers FR-043 and FR-046–FR-048, and the contract in
``specs/041-attendance-image-generation/contracts/attendance-posting.md``.

The two tests that matter most are the last two. **A graphic must never gate a sanction** and
must never gate the posting it rides on (Constitution XIV.7, v4.6.0): the natural way to write
a posting is to build the message and send it whole, which quietly makes a rasteriser the gate
on a league's autoreserve and autosack enforcement.
"""
from __future__ import annotations

import inspect
import os
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest

from pathlib import Path

from leaguebot.attendance.services.sanctions import attendance_sanctions
from leaguebot.attendance.services.sheet import attendance_sheet
from leaguebot.image.services.aspects.image_attendance_post import SheetRender
from tests.support.switches import answer_switch


# ── The render outcome ────────────────────────────────────────────────────


def test_the_sheet_resolves_the_folder_its_marks_are_drawn_from():
    """The mark beneath a total is artwork, so its class must reach the resolver.

    Asserted against the source because ``render_sheet`` builds the pairs inline: a class the
    sheet projects but never resolves draws nothing at all, silently, and no fixture would
    say so.
    """
    from leaguebot.image.services.aspects import image_attendance_post
    from leaguebot.image.services.aspects.image_attendance_service import MARK_ASSET_CLASS

    source = inspect.getsource(image_attendance_post.render_sheet)
    assert f'("{MARK_ASSET_CLASS}", "marker_directory")' in source


def test_a_render_with_no_png_does_not_draw():
    assert SheetRender().draws is False
    assert SheetRender(problem="template is missing a field").draws is False


def test_a_render_with_a_png_draws():
    assert SheetRender(png="x.png").draws is True


# ── The posting lifecycle it inherits ─────────────────────────────────────


def test_the_image_path_has_no_send_site_of_its_own():
    """FR-045: the ordering belongs to ``post_attendance_sheet`` and is inherited.

    A second send here would be a second implementation of produce-before-destroy, and the
    half left deleting first would be the fallback — the path reached because something has
    already gone wrong.
    """
    import leaguebot.image.services.aspects.image_attendance_post as post

    source = inspect.getsource(post)
    assert "channel.send" not in source
    assert ".delete()" not in source


def test_the_sheet_flow_still_has_exactly_one_send_site_and_no_delete_site():
    """The sheet it replaces is deleted by the change queue's job after the post, never by the
    posting itself."""
    source = inspect.getsource(attendance_sheet.post_attendance_sheet)
    assert source.count("post_standing(") == 2  # the file branch and the text branch
    assert ".delete()" not in source


def test_the_graphic_is_rendered_before_anything_is_sent_or_destroyed():
    source = inspect.getsource(attendance_sheet.post_attendance_sheet)
    render_at = source.index("_sheet_attachment(")
    send_at = source.index("post_standing(")
    assert render_at < send_at
    assert ".delete()" not in source


# ── The graphic adds no precondition (XIV.7) ──────────────────────────────


def test_the_attachment_helper_swallows_every_failure():
    """Nothing raised while drawing may reach the posting, still less the sanctions."""
    source = inspect.getsource(attendance_sheet._sheet_attachment)
    assert "except Exception" in source
    assert "return None" in source


_NO_KIND_YET = "#711: the picture is handed the drivers sanctioned upon the posting, not each row's kind"


@pytest.mark.xfail(strict=True, reason=_NO_KIND_YET)
@pytest.mark.asyncio
async def test_a_render_that_raises_yields_no_attachment_rather_than_an_error():
    guild = MagicMock()
    guild.id = 1
    bot = MagicMock()
    answer_switch(bot.module_service, "images", RuntimeError("boom"))

    result = await attendance_sheet._sheet_attachment(
        bot,
        guild,
        "unused.db",
        round_id=1,
        division_id=7,
        sorted_drivers=[],
        cfg_row=None,
    )
    assert result is None


@pytest.mark.xfail(strict=True, reason=_NO_KIND_YET)
@pytest.mark.asyncio
async def test_no_bot_and_no_guild_yield_no_attachment():
    assert (
        await attendance_sheet._sheet_attachment(
            None, None, "unused.db", round_id=1, division_id=7,
            sorted_drivers=[], cfg_row=None,
        )
        is None
    )


@pytest.mark.xfail(strict=True, reason=_NO_KIND_YET)
@pytest.mark.asyncio
async def test_the_picture_draws_each_row_s_sanction(tmp_path, monkeypatch):
    """Division 7's sheet after round 1, the images module on. Its rows are three drivers: 111
    sacked, 222 moved to Reserve and 333 sanctioned by neither, as the sheet's rows say. The
    picture draws "Sacked" on the first row, "Moved to Reserve" on the second and nothing on the
    third, in the order the rows are handed."""
    from types import SimpleNamespace

    from leaguebot.core.services.drivers import driver_names
    from leaguebot.framework.db.database import get_connection, run_migrations

    async def _empty(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(driver_names, "read_driver_nationalities", _empty)
    db_path = str(tmp_path / "picture.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) VALUES (1, '2026-01-01', 'ACTIVE')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id) "
            "VALUES (7, 1, 'Division 1', 3001)"
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at) VALUES (1, 7, 1, 'NORMAL', 'Silverstone Circuit', "
            "'2026-06-07T18:00:00+00:00')"
        )
        await db.commit()
    drawing = SimpleNamespace(
        attendance_wanted=AsyncMock(return_value=True),
        draw_attendance_sheet=AsyncMock(return_value=(None, ())),
        drawing_fault=str,
    )
    rows = [
        {"discord_user_id": "111", "driver_profile_id": 1, "total_points_after": 20,
         "sanction": "AUTOSACK"},
        {"discord_user_id": "222", "driver_profile_id": 2, "total_points_after": 10,
         "sanction": "AUTORESERVE"},
        {"discord_user_id": "333", "driver_profile_id": 3, "total_points_after": 0,
         "sanction": None},
    ]
    faults: list[str] = []

    await attendance_sheet._sheet_attachment(
        MagicMock(), MagicMock(), db_path, round_id=1, division_id=7,
        sorted_drivers=rows, cfg_row=None, faults=faults, drawing=drawing,
    )

    assert faults == []
    [sheet], _asked = drawing.draw_attendance_sheet.await_args
    assert [entry.sanction for entry in sheet.entries] == ["Sacked", "Moved to Reserve", ""]


@pytest.mark.parametrize("name", ["owed_sanctions", "check_sanction", "apply_sanction_on"])
def test_the_sanctions_are_enforced_by_a_flow_the_graphic_cannot_reach(name):
    """Who is owed a sanction, its check and its save import no image module and call none:
    the review's jobs and `/attendance sync`'s change enforce through these three alone.

    XIV.7's precondition clause: the enforcement must complete exactly as it would with the
    images module disabled, and a render that fails must find that work already done.
    """
    source = inspect.getsource(getattr(attendance_sanctions, name))
    for forbidden in ("image_attendance_post", "image_attendance_service", "render_sheet"):
        assert forbidden not in source


def test_the_drawing_helper_contains_no_raise_at_all():
    """Read from the bytecode: the docstring says "raised", which a text match would catch.

    A graphic that could raise would be a graphic that can stop a sheet posting, and through
    it a sanction being announced.
    """
    import dis

    opcodes = {
        instruction.opname
        for instruction in dis.get_instructions(attendance_sheet._sheet_attachment)
    }
    assert "RAISE_VARARGS" not in opcodes


# ── The marks, as pixels ──────────────────────────────────────────────────


def _rendered_sheet(tmp_path):
    """The sample sheet, filled out of the packaged assets and rasterised."""
    from lxml import etree

    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
    from tests.support.image_sample_data import build_attendance_drawing

    from leaguebot.image.services.aspects.image_attendance_service import build_fill_spec
    from leaguebot.image.services.render.image_render_service import rasterise
    from leaguebot.framework.utils.paths import PROJECT_ROOT
    from leaguebot.image.utils.svg_document import canvas_of
    from leaguebot.image.utils.svg_fill import fill as fill_spec_onto

    class _Team:
        def __init__(self, name, reserve=False):
            self.name, self.is_reserve = name, reserve

    packaged = Path(PROJECT_ROOT) / "resources" / "defaults"
    root = etree.parse(
        str(packaged / "templates" / "attendance_template.svg")
    ).getroot()
    drawing = build_attendance_drawing(
        root, [_Team("Alpha"), _Team("Bravo"), _Team("Charlie"), _Team("Reserve", True)]
    )
    spec = build_fill_spec(drawing, root)
    spec.asset_directories = {
        "marker": packaged / "markers",
        "flag": packaged / "flags",
        "team": packaged / "teams",
    }
    result = fill_spec_onto(spec)
    png = rasterise(
        result.svg, tmp_path / "attendance.png", result.canvas or canvas_of(root)
    )
    return root, drawing, png


def _lightness(rgb):
    """CIE L* of an sRGB triple.

    Used here to prove each mark is *present* — a wash over a near-black band raises the
    lightness of the box it fills, and nothing else on the row does. It is deliberately **not**
    what tells the two marks apart: they are drawn at one weight, so their lightness is
    near-identical by design and the hue is what carries the difference.
    """
    def _linear(channel):
        channel /= 255.0
        return (
            channel / 12.92
            if channel <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
        )

    red, green, blue = (_linear(float(c)) for c in rgb)
    y = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return 116 * (y ** (1 / 3)) - 16 if y > 0.008856 else 903.3 * y


@pytest.mark.xfail(strict=True, reason="#711: the attendance sample's sacked driver carries a sanction kind no driver record takes yet")
@pytest.mark.rasteriser
def test_the_two_marks_reach_the_raster_and_are_told_apart_by_hue(tmp_path):
    """Rule XIV.14 — the marks are verified as pixels, never as markup.

    Only the raster proves the mark was drawn *where and how* the artwork says: an href the
    rasteriser cannot follow, a slot authored after its text rather than before it, or a
    `preserveAspectRatio` that letterboxes instead of stretching all leave correct-looking
    markup and a wrong picture.

    Every coordinate is read out of the template rather than assumed, and the samples are
    taken in the corners, well clear of the glyph — whose width depends on which font the
    host resolved.
    """
    from leaguebot.image.utils.svg_document import FieldIndex

    from PIL import Image  # noqa: PLC0415

    root, drawing, png = _rendered_sheet(tmp_path)
    image = Image.open(png).convert("RGB")
    index = FieldIndex(root)

    def corners(ordinal):
        slot = index.resolve(f"row_{ordinal}_points_background")
        left, top = float(slot.get("x")), float(slot.get("y"))
        width, height = float(slot.get("width")), float(slot.get("height"))
        return (
            image.getpixel((int(left + width) - 2, int(top) + 2)),      # opaque corner
            image.getpixel((int(left) + 2, int(top + height) - 2)),     # clear corner
        )

    # The sample is pitched at exactly this: the first row on the limit, the second one point
    # short of it, the third earning nothing.
    marks = [entry.mark for entry in drawing.entries[:3]]
    assert marks == ["attendance_limit_reached", "attendance_limit_near", None]

    reached_top, reached_bottom = corners(1)
    near_top, near_bottom = corners(2)
    bare_top, bare_bottom = corners(3)

    band = _lightness(bare_top)
    assert _lightness(bare_bottom) == pytest.approx(band, abs=1.0), (
        "an unmarked row is not the bare band, so something was drawn into it"
    )

    # Both marks are plainly present against the band.
    for opaque in (near_top, reached_top):
        assert _lightness(opaque) - band > 15

    # **And they are told apart by hue, not by weight.** The two stand at one lightness on
    # purpose: a warning drawn as a fainter sanction reads as a weaker sanction, which is not
    # what it means. Pinned because it is the kind of intent a later eye tidies away — dropping
    # one of them a step would look like an improvement and would silently undo it.
    assert _lightness(reached_top) == pytest.approx(_lightness(near_top), abs=4.0)

    # Amber for the warning, red for the sanction. Both are warm, so red leads in each; what
    # separates them is the green channel, which the amber carries and the red does not.
    for opaque in (near_top, reached_top):
        assert opaque[0] > opaque[2], "a mark that is not warm at all"
    assert near_top[1] > reached_top[1] * 2, (
        f"the near mark {near_top} is not plainly amber beside the reached one {reached_top}"
    )

    # The gradient runs to full transparency in the opposite corner: the bottom-left of a
    # marked cell is the row band again, whichever mark it carries.
    for clear in (reached_bottom, near_bottom):
        assert _lightness(clear) - band < 2
