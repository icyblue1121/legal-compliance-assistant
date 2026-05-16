"""Optional browser-rendered screenshot evidence for webpage audits."""
from __future__ import annotations

import os
from dataclasses import dataclass

from app.services import webpage


DEFAULT_TIMEOUT_SECONDS = 12
DEFAULT_VIEWPORT_WIDTH = 1365
DEFAULT_VIEWPORT_HEIGHT = 768
DEFAULT_MAX_SLICES = 3


@dataclass(frozen=True)
class WebpageScreenshot:
    url: str
    media_type: str
    content: bytes
    reason: str
    label: str
    width: int
    height: int


def screenshot_audit_enabled() -> bool:
    return os.environ.get("WEBPAGE_SCREENSHOT_AUDIT", "").strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, *, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError:
        return default
    return max(minimum, min(value, maximum))


def _screenshot_offsets(page_height: int, viewport_height: int, max_slices: int) -> list[int]:
    if page_height <= viewport_height or max_slices <= 1:
        return [0]

    max_offset = max(0, page_height - viewport_height)
    if max_slices == 2:
        raw_offsets = [0, max_offset]
    else:
        step = max_offset / (max_slices - 1)
        raw_offsets = [round(step * index) for index in range(max_slices)]

    offsets: list[int] = []
    for offset in raw_offsets:
        normalized = max(0, min(int(offset), max_offset))
        if normalized not in offsets:
            offsets.append(normalized)
    return offsets


async def capture_webpage_screenshots(raw_url: str) -> list[WebpageScreenshot]:
    """Render a public webpage and capture viewport-sized PNG evidence slices."""
    navigation_url = await webpage._ensure_public_url(raw_url)
    timeout_ms = _env_int(
        "WEBPAGE_SCREENSHOT_TIMEOUT_SECONDS",
        DEFAULT_TIMEOUT_SECONDS,
        minimum=3,
        maximum=60,
    ) * 1000
    viewport_width = _env_int(
        "WEBPAGE_SCREENSHOT_VIEWPORT_WIDTH",
        DEFAULT_VIEWPORT_WIDTH,
        minimum=360,
        maximum=1920,
    )
    viewport_height = _env_int(
        "WEBPAGE_SCREENSHOT_VIEWPORT_HEIGHT",
        DEFAULT_VIEWPORT_HEIGHT,
        minimum=480,
        maximum=1600,
    )
    max_slices = _env_int("WEBPAGE_SCREENSHOT_MAX_SLICES", DEFAULT_MAX_SLICES, minimum=1, maximum=5)

    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright 未安装，无法生成网页截图证据") from exc

    screenshots: list[WebpageScreenshot] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            page = await browser.new_page(
                viewport={"width": viewport_width, "height": viewport_height},
                device_scale_factor=1,
            )
            await page.goto(navigation_url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                await page.wait_for_load_state("networkidle", timeout=min(3000, timeout_ms))
            except PlaywrightTimeoutError:
                pass

            page_height = await page.evaluate(
                "() => Math.max(document.body.scrollHeight, document.documentElement.scrollHeight, "
                "document.body.offsetHeight, document.documentElement.offsetHeight, "
                "document.body.clientHeight, document.documentElement.clientHeight)"
            )
            offsets = _screenshot_offsets(int(page_height or viewport_height), viewport_height, max_slices)
            for index, offset in enumerate(offsets, start=1):
                await page.evaluate("(y) => window.scrollTo(0, y)", offset)
                await page.wait_for_timeout(150)
                content = await page.screenshot(type="png", full_page=False)
                label = "首屏截图" if index == 1 else f"页面截图切片{index}"
                screenshots.append(
                    WebpageScreenshot(
                        url=navigation_url,
                        media_type="image/png",
                        content=content,
                        reason=f"{label}，浏览器渲染后视口 {viewport_width}x{viewport_height}，滚动位置 {offset}px",
                        label=label,
                        width=viewport_width,
                        height=viewport_height,
                    )
                )
        finally:
            await browser.close()
    return screenshots
