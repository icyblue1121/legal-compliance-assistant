"""Optional browser-rendered screenshot evidence for webpage audits."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Optional

from app.services import webpage

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 12
DEFAULT_VIEWPORT_WIDTH = 1365
DEFAULT_VIEWPORT_HEIGHT = 768
DEFAULT_MAX_SLICES = 3
MAX_SCREENSHOTS_PER_AUDIT = 10
MAX_RENDERED_TEXT_CHARS = 20_000


@dataclass(frozen=True)
class WebpageScreenshot:
    url: str
    media_type: str
    content: bytes
    reason: str
    label: str
    width: int
    height: int
    section_name: Optional[str] = None
    risk_level: Optional[str] = None
    risk_score: Optional[int] = None


@dataclass(frozen=True)
class WebpageRenderEvidence:
    rendered_text: str
    screenshots: list[WebpageScreenshot]


def screenshot_audit_enabled(value: Optional[str] = None) -> bool:
    raw_value = os.environ.get("WEBPAGE_SCREENSHOT_AUDIT", "") if value is None else value
    return str(raw_value).strip().lower() in {"1", "true", "yes", "on"}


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


async def _capture_section_screenshots(
    page,
    section_name: str,
    section_top: int,
    section_height: int,
    slice_count: int,
    viewport_width: int,
    viewport_height: int,
    risk_level: str,
    risk_score: int,
    is_required: bool = False,
) -> list[WebpageScreenshot]:
    """Capture screenshots for a specific section."""
    from app.services import webpage_sections

    screenshots = []
    offsets = webpage_sections.calculate_screenshot_offsets(section_height, viewport_height, slice_count)

    for index, offset in enumerate(offsets, start=1):
        scroll_position = section_top + offset
        await page.evaluate("(y) => window.scrollTo(0, y)", scroll_position)
        await page.wait_for_timeout(150)
        content = await page.screenshot(type="png", full_page=False)

        if is_required:
            label = "页尾合规信息截图" if index == 1 else f"页尾合规信息截图-{index}"
            reason_prefix = "页尾合规信息截图"
        else:
            label = f"{section_name}截图" if index == 1 else f"{section_name}截图-{index}"
            reason_prefix = "栏目截图"
        screenshots.append(
            WebpageScreenshot(
                url=page.url,
                media_type="image/png",
                content=content,
                reason=f"{reason_prefix}，浏览器渲染视口 {viewport_width}x{viewport_height}，滚动位置 {scroll_position}px",
                label=label,
                width=viewport_width,
                height=viewport_height,
                section_name=section_name,
                risk_level=risk_level,
                risk_score=risk_score,
            )
        )
    return screenshots


async def _section_aware_screenshot_strategy(
    page, navigation_url: str, viewport_width: int, viewport_height: int
) -> list[WebpageScreenshot]:
    """Capture screenshots using section-aware strategy."""
    from app.services import webpage_sections

    screenshots: list[WebpageScreenshot] = []

    try:
        # Detect sections
        sections = await webpage_sections.detect_page_sections(page)
        if not sections:
            logger.debug("No sections detected, falling back to legacy strategy")
            return await _legacy_screenshot_strategy(page, navigation_url, viewport_width, viewport_height)

        # Load risk keywords
        risk_keywords = webpage_sections.load_risk_keywords()

        # Score each section and plan screenshots
        section_plans = []
        for section in sections:
            # Get section text content for risk scoring
            section_text = ""
            try:
                section_text = section.text[:1000]
            except Exception as e:
                logger.debug(f"Failed to get text for section {section.name}: {e}")

            # Score risk
            risk = webpage_sections.score_section_risk(section.name, section_text, risk_keywords)

            # Calculate slice count
            slice_count = webpage_sections.calculate_section_slice_count(
                section.height, viewport_height, risk.risk_level
            )

            section_plans.append(
                {
                    "section": section,
                    "risk": risk,
                    "slice_count": slice_count,
                }
            )

        # Limit total screenshots
        total_slices = sum(plan["slice_count"] for plan in section_plans)
        max_total = min(len(section_plans), MAX_SCREENSHOTS_PER_AUDIT)

        if total_slices > max_total:
            logger.debug(f"Total slices {total_slices} > max {max_total}, capping...")
            # Prioritize HIGH risk sections
            section_plans.sort(
                key=lambda x: (
                    x["section"].is_required,
                    x["risk"].risk_level == "HIGH",
                    x["risk"].risk_score,
                ),
                reverse=True,
            )
            accumulated = 0
            for plan in section_plans:
                if accumulated >= max_total:
                    plan["slice_count"] = 0
                else:
                    plan["slice_count"] = min(plan["slice_count"], max_total - accumulated)
                    accumulated += plan["slice_count"]

        # Capture screenshots for each section
        for plan in section_plans:
            if plan["slice_count"] <= 0:
                continue

            try:
                section_screenshots = await _capture_section_screenshots(
                    page,
                    plan["section"].name,
                    plan["section"].top,
                    plan["section"].height,
                    plan["slice_count"],
                    viewport_width,
                    viewport_height,
                    plan["risk"].risk_level,
                    plan["risk"].risk_score,
                    plan["section"].is_required,
                )
                screenshots.extend(section_screenshots)
            except Exception as e:
                logger.warning(f"Failed to capture screenshots for section {plan['section'].name}: {e}")
                continue

        return screenshots if screenshots else await _legacy_screenshot_strategy(
            page, navigation_url, viewport_width, viewport_height
        )

    except Exception as e:
        logger.warning(f"Section-aware strategy failed: {e}, falling back to legacy")
        return await _legacy_screenshot_strategy(page, navigation_url, viewport_width, viewport_height)


async def _legacy_screenshot_strategy(
    page, navigation_url: str, viewport_width: int, viewport_height: int, max_slices: int = DEFAULT_MAX_SLICES
) -> list[WebpageScreenshot]:
    """Legacy screenshot strategy with uniform slices."""
    screenshots: list[WebpageScreenshot] = []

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
    return screenshots


async def capture_webpage_screenshots(raw_url: str) -> list[WebpageScreenshot]:
    """Render a public webpage and capture viewport-sized PNG evidence slices using section-aware strategy."""
    return (await capture_webpage_render_evidence(raw_url)).screenshots


async def capture_webpage_render_evidence(raw_url: str) -> WebpageRenderEvidence:
    """Render a public webpage and capture visible text plus screenshot evidence."""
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

    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright 未安装，无法生成网页截图证据") from exc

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

            rendered_text = await _extract_rendered_text(page)
            screenshots = await _section_aware_screenshot_strategy(page, navigation_url, viewport_width, viewport_height)
            return WebpageRenderEvidence(rendered_text=rendered_text, screenshots=screenshots)
        finally:
            await browser.close()


async def _extract_rendered_text(page) -> str:
    try:
        rendered_text = await page.evaluate("() => document.body ? document.body.innerText : ''")
    except Exception as exc:
        logger.debug(f"Failed to extract rendered page text: {exc}")
        return ""
    return webpage._compact_text(str(rendered_text or "").splitlines())[:MAX_RENDERED_TEXT_CHARS]
