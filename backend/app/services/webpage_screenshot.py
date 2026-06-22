"""Optional browser-rendered screenshot evidence for webpage audits."""
from __future__ import annotations

import hashlib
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

# Human-like lazy-load priming defaults.
DEFAULT_SCROLL_MAX_STEPS = 30
DEFAULT_SCROLL_SETTLE_MS = 400

# Mobile emulation: many audited targets (game pre-registration portals) are
# mobile-first and render broken at desktop widths, so default to a phone viewport.
DEFAULT_MOBILE_VIEWPORT_WIDTH = 390
DEFAULT_MOBILE_VIEWPORT_HEIGHT = 844
MOBILE_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)

# Swiper/fullpage navigation: panels are fixed at ~100vh and switch via wheel/touch
# events, so the document never grows and window.scrollBy is a no-op.
DEFAULT_SWIPER_MAX_PANELS = 15
# Some panels absorb several inputs before the swiper actually transitions (inner
# scroll / transition lock), so retry the advance gesture this many times before
# concluding we've reached the end of the deck.
DEFAULT_SWIPER_STUCK_TOLERANCE = 8
SWIPER_CONTAINER_SELECTOR = "[class*='swiper'],[class*='fullpage'],[id*='fullpage']"

# Selectors used to detect and dismiss interstitial popups/modals before auditing.
POPUP_CONTAINER_SELECTORS = (
    "[role='dialog']",
    "[class*='modal']",
    "[class*='popup']",
    "[class*='mask']",
    "[class*='overlay']",
    "[class*='dialog']",
    "[id*='popup']",
    "[id*='modal']",
)
POPUP_CLOSE_SELECTORS = (
    "[aria-label*='关闭']",
    "[aria-label*='close' i]",
    "[title*='关闭']",
    "[class*='close']",
    "[class*='guanbi']",
    ".close",
    ".btn-close",
    ".icon-close",
)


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


def _mobile_emulation_enabled() -> bool:
    # Default on: audited targets are predominantly mobile-first portals.
    raw_value = os.environ.get("WEBPAGE_SCREENSHOT_MOBILE", "on")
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


async def _find_visible_popup(page, viewport_width: int, viewport_height: int):
    """Return the first popup/modal element that visibly covers a meaningful area, else None."""
    viewport_area = max(1, viewport_width * viewport_height)
    for selector in POPUP_CONTAINER_SELECTORS:
        try:
            elements = await page.query_selector_all(selector)
        except Exception:
            continue
        for element in elements:
            try:
                if not await element.is_visible():
                    continue
                box = await element.bounding_box()
            except Exception:
                continue
            if not box:
                continue
            # Treat as a popup only if it covers a sizable chunk of the viewport.
            if (box["width"] * box["height"]) / viewport_area >= 0.12:
                return element
    return None


async def _capture_popup_screenshot(page, viewport_width: int, viewport_height: int) -> Optional[WebpageScreenshot]:
    """Screenshot an on-load popup as evidence before it is dismissed."""
    popup = await _find_visible_popup(page, viewport_width, viewport_height)
    if popup is None:
        return None
    try:
        content = await page.screenshot(type="png", full_page=False)
    except Exception as exc:
        logger.debug(f"Failed to capture popup screenshot: {exc}")
        return None
    return WebpageScreenshot(
        url=page.url,
        media_type="image/png",
        content=content,
        reason=f"加载即弹出的弹窗截图，浏览器渲染视口 {viewport_width}x{viewport_height}",
        label="弹窗截图",
        width=viewport_width,
        height=viewport_height,
        section_name="弹窗",
        risk_level="MEDIUM",
    )


async def _dismiss_popups(page) -> None:
    """Best-effort: close popups/modals and release any scroll lock they imposed."""
    # Try to click the first visible close control.
    for selector in POPUP_CLOSE_SELECTORS:
        try:
            elements = await page.query_selector_all(selector)
        except Exception:
            continue
        for element in elements:
            try:
                if await element.is_visible():
                    await element.click(timeout=1000)
                    await page.wait_for_timeout(150)
            except Exception:
                continue
    # Pressing Escape closes many native/role=dialog popups.
    try:
        await page.keyboard.press("Escape")
    except Exception:
        pass
    # Release scroll lock so subsequent window.scrollTo/scrollBy works.
    try:
        await page.evaluate(
            "() => {"
            "  for (const el of [document.documentElement, document.body]) {"
            "    if (el) { el.style.overflow = 'auto'; el.style.position = 'static'; }"
            "  }"
            "}"
        )
    except Exception as exc:
        logger.debug(f"Failed to release scroll lock: {exc}")


async def _human_scroll_to_bottom(page, viewport_height: int, max_steps: int, settle_ms: int) -> None:
    """Incrementally scroll like a human to trigger lazy-loaded content and bottom navigation."""
    last_height = 0
    stable_rounds = 0
    for _ in range(max_steps):
        await page.evaluate("(dy) => window.scrollBy(0, dy)", int(viewport_height * 0.85))
        await page.wait_for_timeout(settle_ms)
        try:
            height = int(await page.evaluate("() => document.documentElement.scrollHeight"))
            at_bottom = bool(
                await page.evaluate(
                    "() => (window.innerHeight + window.scrollY) >= (document.documentElement.scrollHeight - 4)"
                )
            )
        except Exception:
            break
        if height <= last_height:
            stable_rounds += 1
            if at_bottom and stable_rounds >= 2:
                break
        else:
            stable_rounds = 0
        last_height = height
    # Return to top so section-aware capture starts from a known position.
    try:
        await page.evaluate("() => window.scrollTo(0, 0)")
        await page.wait_for_timeout(200)
    except Exception:
        pass


async def _capture_and_dismiss_popups(page, viewport_width: int, viewport_height: int) -> list[WebpageScreenshot]:
    """Capture any on-load popup as evidence, then dismiss it. Returns popup screenshots."""
    popup_screenshots: list[WebpageScreenshot] = []
    popup = await _capture_popup_screenshot(page, viewport_width, viewport_height)
    if popup is not None:
        popup_screenshots.append(popup)
        await _dismiss_popups(page)
    return popup_screenshots


async def _is_fullpage_swiper(page, viewport_height: int) -> bool:
    """Detect fixed-viewport swiper/fullpage sites where native scrolling does nothing."""
    try:
        return bool(
            await page.evaluate(
                "({vh, sel}) => {"
                "  const docH = document.documentElement.scrollHeight;"
                "  const hasSwiper = !!document.querySelector(sel);"
                "  return hasSwiper && docH <= vh * 1.15;"
                "}",
                {"vh": viewport_height, "sel": SWIPER_CONTAINER_SELECTOR},
            )
        )
    except Exception as exc:
        logger.debug(f"Fullpage-swiper detection failed: {exc}")
        return False


async def _advance_swiper_panel(
    page, viewport_width: int, viewport_height: int, before_hash: str, settle_ms: int, max_attempts: int
) -> tuple[str, Optional[bytes]]:
    """Try to move to the next panel. Returns (new_hash, new_png) or (before_hash, None) if stuck.

    Alternates keyboard ArrowDown (swiper keyboard module) and a wheel gesture, retrying
    up to max_attempts because some panels absorb several inputs before transitioning.
    Returns as soon as the frame changes, so panels are never skipped.
    """
    center_x, center_y = viewport_width // 2, viewport_height // 2

    async def _arrow_down() -> None:
        await page.keyboard.press("ArrowDown")

    async def _wheel() -> None:
        await page.mouse.move(center_x, center_y)
        await page.mouse.wheel(0, viewport_height)

    actions = (_arrow_down, _wheel)
    for attempt in range(max_attempts):
        try:
            await actions[attempt % len(actions)]()
        except Exception as exc:
            logger.debug(f"Swiper advance action failed: {exc}")
            continue
        await page.wait_for_timeout(settle_ms)
        content = await page.screenshot(type="png", full_page=False)
        digest = hashlib.md5(content).hexdigest()
        if digest != before_hash:
            return digest, content
    return before_hash, None


async def _swiper_screenshot_strategy(
    page, navigation_url: str, viewport_width: int, viewport_height: int
) -> list[WebpageScreenshot]:
    """Drive a swiper/fullpage site panel-by-panel, screenshotting each distinct panel.

    Stops when no gesture changes the panel (end reached) or the panel repeats (loop
    mode), capped by WEBPAGE_SWIPER_MAX_PANELS.
    """
    max_panels = _env_int("WEBPAGE_SWIPER_MAX_PANELS", DEFAULT_SWIPER_MAX_PANELS, minimum=1, maximum=40)
    settle_ms = _env_int("WEBPAGE_SCROLL_SETTLE_MS", DEFAULT_SCROLL_SETTLE_MS, minimum=100, maximum=2000)
    stuck_tolerance = _env_int(
        "WEBPAGE_SWIPER_STUCK_TOLERANCE", DEFAULT_SWIPER_STUCK_TOLERANCE, minimum=1, maximum=20
    )

    screenshots: list[WebpageScreenshot] = []
    seen_hashes: set[str] = set()

    content = await page.screenshot(type="png", full_page=False)
    digest = hashlib.md5(content).hexdigest()

    while len(screenshots) < max_panels:
        if digest in seen_hashes:  # swiper looped back to a panel we've already captured
            break
        seen_hashes.add(digest)

        panel_index = len(screenshots) + 1
        label = "首屏截图" if panel_index == 1 else f"轮播第{panel_index}屏截图"
        screenshots.append(
            WebpageScreenshot(
                url=navigation_url,
                media_type="image/png",
                content=content,
                reason=f"{label}，swiper/fullpage 第 {panel_index} 屏，视口 {viewport_width}x{viewport_height}",
                label=label,
                width=viewport_width,
                height=viewport_height,
                section_name=f"轮播屏{panel_index}",
            )
        )

        digest, content = await _advance_swiper_panel(
            page, viewport_width, viewport_height, digest, settle_ms, stuck_tolerance
        )
        if content is None:  # no gesture moved the panel -> reached the end
            break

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
    mobile = _mobile_emulation_enabled()
    viewport_width = _env_int(
        "WEBPAGE_SCREENSHOT_VIEWPORT_WIDTH",
        DEFAULT_MOBILE_VIEWPORT_WIDTH if mobile else DEFAULT_VIEWPORT_WIDTH,
        minimum=320,
        maximum=1920,
    )
    viewport_height = _env_int(
        "WEBPAGE_SCREENSHOT_VIEWPORT_HEIGHT",
        DEFAULT_MOBILE_VIEWPORT_HEIGHT if mobile else DEFAULT_VIEWPORT_HEIGHT,
        minimum=480,
        maximum=1600,
    )

    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright 未安装，无法生成网页截图证据") from exc

    page_kwargs = {
        "viewport": {"width": viewport_width, "height": viewport_height},
        "device_scale_factor": 2 if mobile else 1,
    }
    if mobile:
        page_kwargs.update(is_mobile=True, has_touch=True, user_agent=MOBILE_USER_AGENT)

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            page = await browser.new_page(**page_kwargs)
            await page.goto(navigation_url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                await page.wait_for_load_state("networkidle", timeout=min(3000, timeout_ms))
            except PlaywrightTimeoutError:
                pass

            # Capture text BEFORE dismissing the popup: on-load popups on these
            # portals often carry compliance-relevant links (《隐私政策》/《用户协议》)
            # that would be lost once the popup is closed.
            pre_dismiss_text = await _extract_rendered_text(page)

            # Simulate human browsing: capture+dismiss any on-load popup first.
            popup_screenshots = await _capture_and_dismiss_popups(page, viewport_width, viewport_height)

            # Fixed-viewport swiper/fullpage sites don't scroll; walk panels via
            # keyboard/wheel gestures instead of the scroll-offset section strategy.
            # Detect before scroll-priming, which would otherwise nudge the swiper
            # into an arbitrary panel.
            if await _is_fullpage_swiper(page, viewport_height):
                screenshots = await _swiper_screenshot_strategy(
                    page, navigation_url, viewport_width, viewport_height
                )
                post_text = await _extract_rendered_text(page)
            else:
                # Scroll so lazy-loaded content (bottom nav, compliance footer) renders
                # before we extract text and detect sections.
                max_steps = _env_int("WEBPAGE_SCROLL_MAX_STEPS", DEFAULT_SCROLL_MAX_STEPS, minimum=1, maximum=100)
                settle_ms = _env_int("WEBPAGE_SCROLL_SETTLE_MS", DEFAULT_SCROLL_SETTLE_MS, minimum=100, maximum=2000)
                await _human_scroll_to_bottom(page, viewport_height, max_steps, settle_ms)
                post_text = await _extract_rendered_text(page)
                screenshots = await _section_aware_screenshot_strategy(
                    page, navigation_url, viewport_width, viewport_height
                )
            rendered_text = _merge_rendered_text(pre_dismiss_text, post_text)
            return WebpageRenderEvidence(
                rendered_text=rendered_text,
                screenshots=popup_screenshots + screenshots,
            )
        finally:
            await browser.close()


def _merge_rendered_text(pre_text: str, post_text: str) -> str:
    """Union the pre-dismiss and post-walk visible text, preserving order, deduped by line.

    Keeps popup-borne text (privacy policy / user agreement links) that the
    post-dismiss snapshot would otherwise drop, while still including content
    that only appears after scrolling/panel-walking.
    """
    seen: set[str] = set()
    lines: list[str] = []
    for source in (pre_text, post_text):
        for line in (source or "").splitlines():
            stripped = line.strip()
            if not stripped or stripped in seen:
                continue
            seen.add(stripped)
            lines.append(stripped)
    return "\n".join(lines)[:MAX_RENDERED_TEXT_CHARS]


async def _extract_rendered_text(page) -> str:
    try:
        rendered_text = await page.evaluate("() => document.body ? document.body.innerText : ''")
    except Exception as exc:
        logger.debug(f"Failed to extract rendered page text: {exc}")
        return ""
    return webpage._compact_text(str(rendered_text or "").splitlines())[:MAX_RENDERED_TEXT_CHARS]
