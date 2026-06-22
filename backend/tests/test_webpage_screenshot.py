"""Tests for human-browsing priming, popup, and swiper/fullpage capture logic.

These use fake page objects (no real browser, no DB) but, like the rest of the
suite, are gated behind the session DB-probe fixture in conftest.
"""
from __future__ import annotations

import pytest

from app.services import webpage_screenshot as W


class FakeElem:
    def __init__(self, box, visible=True):
        self._box, self._visible = box, visible

    async def is_visible(self):
        return self._visible

    async def bounding_box(self):
        return self._box


class FakeScrollPage:
    """Simulates a lazy-loading page whose height grows for the first `grow_steps` scrolls."""

    def __init__(self, vp_h=768, grow_steps=4, growth=2000, base=2000):
        self.vp_h, self.scroll_y = vp_h, 0
        self.height, self.grow_steps, self.growth, self.calls = base, grow_steps, growth, 0

    async def evaluate(self, js, arg=None):
        if "scrollBy" in js:
            self.scroll_y += arg
            if self.calls < self.grow_steps:
                self.height += self.growth
            self.calls += 1
            return None
        if "scrollTo" in js:
            self.scroll_y = 0
            return None
        if "innerHeight" in js:
            return (self.vp_h + self.scroll_y) >= (self.height - 4)
        if "scrollHeight" in js:
            return self.height
        return None

    async def wait_for_timeout(self, ms):
        return None


class PopupQueryPage:
    def __init__(self, box):
        self.box, self.url = box, "http://example.test"

    async def query_selector_all(self, selector):
        return [FakeElem(self.box)] if selector == "[role='dialog']" else []


class FakeSwiperPage:
    """Simulates a swiper deck: each successful advance reveals the next frame.

    A panel may require `stick` advance attempts before it transitions, mirroring
    panels that absorb several inputs.
    """

    def __init__(self, frames, stick=0):
        self.frames = frames  # list of distinct byte payloads
        self.index = 0
        self.stick = stick
        self._pending = 0
        self.url = "http://example.test"

    async def screenshot(self, type="png", full_page=False):
        return self.frames[self.index]

    async def wait_for_timeout(self, ms):
        return None

    class _Mouse:
        def __init__(self, page):
            self.page = page

        async def move(self, x, y):
            return None

        async def wheel(self, dx, dy):
            self.page._advance()

    class _Keyboard:
        def __init__(self, page):
            self.page = page

        async def press(self, key):
            if key == "ArrowDown":
                self.page._advance()

    @property
    def mouse(self):
        return self._Mouse(self)

    @property
    def keyboard(self):
        return self._Keyboard(self)

    def _advance(self):
        if self.index >= len(self.frames) - 1:
            return  # end of deck: inputs do nothing
        self._pending += 1
        if self._pending > self.stick:
            self.index += 1
            self._pending = 0


@pytest.mark.asyncio
async def test_human_scroll_stops_when_height_stabilizes():
    page = FakeScrollPage(grow_steps=4, growth=2000, base=2000)
    await W._human_scroll_to_bottom(page, viewport_height=768, max_steps=50, settle_ms=0)
    assert page.scroll_y == 0  # returned to top
    assert page.calls < 50  # stopped early, not at the cap
    assert page.height == 2000 + 4 * 2000


@pytest.mark.asyncio
async def test_human_scroll_caps_infinite_growth():
    page = FakeScrollPage(grow_steps=999, growth=500, base=2000)
    await W._human_scroll_to_bottom(page, viewport_height=768, max_steps=10, settle_ms=0)
    assert page.calls == 10  # bounded by max_steps, no hang


@pytest.mark.asyncio
async def test_find_visible_popup_respects_area_threshold():
    big = await W._find_visible_popup(PopupQueryPage({"width": 800, "height": 600, "x": 0, "y": 0}), 1365, 768)
    small = await W._find_visible_popup(PopupQueryPage({"width": 80, "height": 40, "x": 0, "y": 0}), 1365, 768)
    assert big is not None
    assert small is None


@pytest.mark.asyncio
async def test_swiper_strategy_walks_all_panels():
    frames = [bytes([i]) * 10 for i in range(5)]
    page = FakeSwiperPage(frames, stick=0)
    shots = await W._swiper_screenshot_strategy(page, "http://example.test", 390, 844)
    assert len(shots) == 5
    assert shots[0].label == "首屏截图"
    assert shots[1].label == "轮播第2屏截图"
    assert [s.content for s in shots] == frames


@pytest.mark.asyncio
async def test_swiper_strategy_handles_sticky_panels(monkeypatch):
    # Panels need 4 attempts each to transition; tolerance of 8 must get through.
    monkeypatch.setenv("WEBPAGE_SWIPER_STUCK_TOLERANCE", "8")
    frames = [bytes([i]) * 10 for i in range(4)]
    page = FakeSwiperPage(frames, stick=4)
    shots = await W._swiper_screenshot_strategy(page, "http://example.test", 390, 844)
    assert len(shots) == 4  # not stalled on the first sticky panel


@pytest.mark.asyncio
async def test_swiper_strategy_stops_on_loop():
    # Deck loops back to frame 0 -> dedup by hash must stop, not spin to the cap.
    frames = [b"a" * 10, b"b" * 10]
    page = FakeSwiperPage(frames, stick=0)

    # Override advance so that after the last frame it cycles back to frame 0.
    def looping_advance():
        page.index = (page.index + 1) % len(frames)

    page._advance = looping_advance
    shots = await W._swiper_screenshot_strategy(page, "http://example.test", 390, 844)
    assert len(shots) == 2  # captured both distinct panels, then detected the loop
