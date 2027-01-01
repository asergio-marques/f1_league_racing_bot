"""At most two pictures are drawn at once, whoever asks for them (#1206).

The drawing program is stood in for by one that waits for the test, so that no Inkscape is needed and
the test sees how many are being drawn.
"""
from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from leaguebot.image.services.render import image_render_service
from leaguebot.image.services.render.image_render_service import (
    POST_IMAGE,
    POST_TEXT_FALLBACK,
    ImageRenderService,
    RasterisationError,
)
from leaguebot.image.utils.svg_fill import FillSpec
from tests.support.queue_jobs import until

#: A template the bot has no checks for, so that only the drawing is at work.
TEMPLATE = "two_at_once_probe"


class _Drawing:
    """The drawing program: each picture waits for `finish`, and the one named *broken* then fails."""

    def __init__(self, broken: str | None) -> None:
        self.broken = broken
        self.begun: list[str] = []
        self.now = self.most = 0
        self.finish = threading.Semaphore(0)
        self._lock = threading.Lock()

    def __call__(self, _svg: bytes, destination: Path, _canvas: Any) -> Path:
        with self._lock:
            self.begun.append(destination.stem)
            self.now += 1
            self.most = max(self.most, self.now)
        self.finish.acquire(timeout=10)
        with self._lock:
            self.now -= 1
        if destination.stem == self.broken:
            raise RasterisationError("the drawing program stopped")
        destination.write_bytes(b"\x89PNG\r\n\x1a\n")
        return destination


@pytest.mark.xfail(
    strict=True, reason="#1206: every picture asked for is drawn at once, however many")
@pytest.mark.parametrize("broken", [
    pytest.param(None, id="all drawn"), pytest.param("post 1", id="one of the first two fails"),
])
async def test_no_more_than_two_pictures_are_drawn_at_once(tmp_path, monkeypatch, broken):
    """Two posts and two previews ask for a picture at the same moment. Two are drawn and the other
    two wait. As one is done, or fails, the next begins, never more than two at a time; in the end
    each has its picture, and the post whose drawing failed goes up as text."""
    template = tmp_path / "probe.svg"
    template.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')

    async def _reports() -> dict[str, Any]:
        return {TEMPLATE: SimpleNamespace(valid=True, resolved_path=str(template), reason=None,
                                          failed_layer=None)}

    drawing = _Drawing(broken)
    monkeypatch.setattr(image_render_service, "converter_available", lambda *_a, **_k: True)
    monkeypatch.setattr(image_render_service, "rasterise", drawing)
    service = ImageRenderService(MagicMock(), SimpleNamespace(template_reports=_reports))

    def _ask(draw: Any, name: str, **more: Any) -> Any:
        return asyncio.ensure_future(draw(
            TEMPLATE, lambda root: FillSpec(root=root, image_type=TEMPLATE),
            output_dir=tmp_path / name, filename_stem=name, **more))

    posts = [_ask(service.render_for_posting, f"post {n}") for n in (1, 2)]
    previews = [_ask(service.render, f"preview {n}", raise_faults=True) for n in (1, 2)]
    try:
        for done in range(3):  # as each is done, the next begins, and no other
            await until(lambda: len(drawing.begun) >= done + 2)
            await asyncio.sleep(0.2)
            assert len(drawing.begun) == min(done + 2, 4)
            drawing.finish.release()
    finally:
        for _ in range(4):
            drawing.finish.release()
        posted = await asyncio.gather(*posts)
        previewed = await asyncio.gather(*previews)

    assert drawing.most == 2
    assert [each.action for each in posted] == [
        POST_TEXT_FALLBACK if broken else POST_IMAGE, POST_IMAGE]
    assert [each.ok for each in previewed] == [True, True]
