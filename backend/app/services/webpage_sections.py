"""Section-aware webpage analysis for targeted compliance audits."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_RISK_KEYWORDS = {
    "预约": 100,
    "里程碑": 90,
    "充值": 95,
    "消费": 80,
    "VIP": 85,
    "订阅": 80,
    "提现": 100,
    "绑定": 75,
    "实名": 85,
    "认证": 70,
    "开卡": 90,
    "激活": 80,
}

SECTION_SELECTORS = {
    "semantic": ["section", "article", "main > *", "footer"],
    "attribute": [
        "[data-section]",
        "[data-block]",
        "[class*='section']",
        "[class*='block']",
        "[class*='container'][id]",
    ],
}

NOISE_FILTERS = {"nav", "header", "footer", "sticky", "fixed", "advertisement", "banner-ad", "floating"}
COMPLIANCE_FOOTER_KEYWORDS = {
    "抵制不良游戏",
    "拒绝盗版游戏",
    "注意自我保护",
    "谨防受骗上当",
    "适度游戏益脑",
    "沉迷游戏伤身",
    "合理安排时间",
    "享受健康生活",
    "ICP备",
    "公安备案",
    "公司地址",
    "客服邮箱",
}

RISK_LEVEL_THRESHOLD = {
    "HIGH": 90,
    "MEDIUM": 70,
    "LOW": 0,
}


@dataclass(frozen=True)
class PageSection:
    name: str
    selector: str
    top: int
    height: int
    text: str = ""
    is_required: bool = False


@dataclass(frozen=True)
class SectionRisk:
    risk_level: str
    risk_score: int


def contains_compliance_footer_text(text: str) -> bool:
    """Return whether text looks like mandatory game/site footer compliance info."""
    normalized = " ".join((text or "").split())
    return any(keyword in normalized for keyword in COMPLIANCE_FOOTER_KEYWORDS)


def load_risk_keywords() -> dict[str, int]:
    """Load risk keywords from environment variable or return defaults."""
    json_str = os.environ.get("WEBPAGE_RISK_KEYWORDS_JSON", "").strip()
    if not json_str:
        return DEFAULT_RISK_KEYWORDS

    try:
        loaded = json.loads(json_str)
        if not isinstance(loaded, dict):
            logger.warning("WEBPAGE_RISK_KEYWORDS_JSON is not a dict, using defaults")
            return DEFAULT_RISK_KEYWORDS
        # Ensure all values are ints
        return {k: int(v) for k, v in loaded.items()}
    except (json.JSONDecodeError, ValueError, TypeError) as e:
        logger.warning(f"Failed to parse WEBPAGE_RISK_KEYWORDS_JSON: {e}, using defaults")
        return DEFAULT_RISK_KEYWORDS


async def detect_page_sections(page) -> list[PageSection]:
    """Detect major sections in the webpage using DOM analysis."""
    sections = []

    selectors = SECTION_SELECTORS["semantic"] + SECTION_SELECTORS["attribute"]

    for selector in selectors:
        try:
            elements = await page.query_selector_all(selector)
            for element in elements:
                class_name = await element.get_attribute("class") or ""
                text_content = (await element.text_content() or "").strip()
                is_required = contains_compliance_footer_text(text_content)

                # Skip generic chrome/noise, but keep mandatory compliance footers.
                noise_context = f"{selector} {class_name}".lower()
                if not is_required and any(noise in noise_context for noise in NOISE_FILTERS):
                    continue

                # Get element position
                box = await element.bounding_box()
                if not box:
                    continue

                # Get element text or name
                section_name = (text_content or "").strip()[:100] if text_content else selector

                sections.append(
                    PageSection(
                        name=section_name or f"section_{len(sections)}",
                        selector=selector,
                        top=int(box["y"]),
                        height=int(box["height"]),
                        text=text_content,
                        is_required=is_required,
                    )
                )
        except Exception as e:
            logger.debug(f"Error querying selector {selector}: {e}")
            continue

    # Deduplicate sections with similar positions
    deduplicated = []
    for section in sorted(sections, key=lambda s: s.top):
        # Skip if too close to previous section
        if deduplicated and abs(section.top - deduplicated[-1].top) < 50:
            continue
        deduplicated.append(section)

    return deduplicated


def score_section_risk(section_name: str, section_text: str, risk_keywords: dict[str, int]) -> SectionRisk:
    """Score a section's risk level based on keywords found in name and text."""
    combined = f"{section_name} {section_text}".lower()

    max_score = 0
    for keyword, score in risk_keywords.items():
        if keyword.lower() in combined:
            max_score = max(max_score, score)

    # Determine risk level from highest to lowest threshold
    if max_score >= RISK_LEVEL_THRESHOLD["HIGH"]:
        risk_level = "HIGH"
    elif max_score >= RISK_LEVEL_THRESHOLD["MEDIUM"]:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    return SectionRisk(risk_level=risk_level, risk_score=max_score)


def calculate_section_slice_count(section_height: int, viewport_height: int, risk_level: str) -> int:
    """Calculate how many screenshots to take for a section based on its risk level."""
    if section_height <= viewport_height:
        # Section fits in one viewport
        return 1

    if risk_level == "HIGH":
        return 2  # First and last
    elif risk_level == "MEDIUM":
        return 1  # Only first
    else:
        return 1  # LOW risk, only first


def calculate_screenshot_offsets(section_height: int, viewport_height: int, slice_count: int) -> list[int]:
    """Calculate scroll offsets for taking multiple screenshots of a section."""
    if slice_count <= 1 or section_height <= viewport_height:
        return [0]

    max_offset = max(0, section_height - viewport_height)
    if slice_count == 2:
        return [0, max_offset]

    step = max_offset / (slice_count - 1)
    offsets = [round(step * i) for i in range(slice_count)]

    # Deduplicate
    seen = set()
    result = []
    for offset in offsets:
        normalized = max(0, min(int(offset), max_offset))
        if normalized not in seen:
            result.append(normalized)
            seen.add(normalized)
    return result
