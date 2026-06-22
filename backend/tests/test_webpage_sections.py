"""Tests for section-aware webpage analysis."""
from __future__ import annotations

import json
import os

import pytest

from app.services import webpage_sections


class TestLoadRiskKeywords:
    """Test risk keyword loading from environment variable."""

    def test_load_default_keywords(self, monkeypatch: pytest.MonkeyPatch):
        """Test loading default keywords when env var is not set."""
        monkeypatch.delenv("WEBPAGE_RISK_KEYWORDS_JSON", raising=False)
        keywords = webpage_sections.load_risk_keywords()
        assert keywords["预约"] == 100
        assert keywords["里程碑"] == 90
        assert keywords["充值"] == 95

    def test_load_custom_keywords_from_env(self, monkeypatch: pytest.MonkeyPatch):
        """Test loading custom keywords from environment variable."""
        custom_keywords = {"自定义": 100, "风险": 80}
        monkeypatch.setenv(
            "WEBPAGE_RISK_KEYWORDS_JSON", json.dumps(custom_keywords)
        )
        keywords = webpage_sections.load_risk_keywords()
        assert keywords["自定义"] == 100
        assert keywords["风险"] == 80

    def test_load_invalid_json_falls_back_to_defaults(self, monkeypatch: pytest.MonkeyPatch):
        """Test that invalid JSON falls back to defaults."""
        monkeypatch.setenv("WEBPAGE_RISK_KEYWORDS_JSON", "{invalid json")
        keywords = webpage_sections.load_risk_keywords()
        assert keywords["预约"] == 100  # Should be defaults

    def test_load_non_dict_json_falls_back_to_defaults(self, monkeypatch: pytest.MonkeyPatch):
        """Test that non-dict JSON falls back to defaults."""
        monkeypatch.setenv("WEBPAGE_RISK_KEYWORDS_JSON", '["not", "a", "dict"]')
        keywords = webpage_sections.load_risk_keywords()
        assert keywords["预约"] == 100  # Should be defaults


class TestScoreSectionRisk:
    """Test section risk scoring."""

    def test_high_risk_keyword_in_section_name(self):
        """Test HIGH risk detection from section name."""
        keywords = {"预约": 100, "里程碑": 90}
        risk = webpage_sections.score_section_risk("预约里程碑", "", keywords)
        assert risk.risk_level == "HIGH"
        assert risk.risk_score == 100

    def test_medium_risk_keyword_in_text(self):
        """Test MEDIUM risk detection from section text."""
        keywords = {"消费": 80}  # 80 is MEDIUM (70-89)
        risk = webpage_sections.score_section_risk("支付", "用户可以消费账户", keywords)
        assert risk.risk_level == "MEDIUM"
        assert risk.risk_score == 80

    def test_low_risk_no_keywords(self):
        """Test LOW risk when no keywords match."""
        keywords = {"预约": 100}
        risk = webpage_sections.score_section_risk("用户评价", "这是一些用户评价", keywords)
        assert risk.risk_level == "LOW"
        assert risk.risk_score == 0

    def test_case_insensitive_matching(self):
        """Test that keyword matching is case-insensitive."""
        keywords = {"预约": 100}
        risk = webpage_sections.score_section_risk("【预约】流程", "", keywords)
        assert risk.risk_level == "HIGH"
        assert risk.risk_score == 100

    def test_highest_score_wins(self):
        """Test that the highest score is used when multiple keywords match."""
        keywords = {"预约": 100, "提现": 100, "消费": 80}
        risk = webpage_sections.score_section_risk("预约提现消费", "", keywords)
        assert risk.risk_score == 100  # Should use the highest


class TestCalculateSectionSliceCount:
    """Test calculation of screenshot count per section."""

    def test_fits_in_single_viewport(self):
        """Test that a small section needs only 1 screenshot."""
        count = webpage_sections.calculate_section_slice_count(600, 768, "HIGH")
        assert count == 1

    def test_high_risk_tall_section(self):
        """Test that HIGH risk tall sections get 2 screenshots."""
        count = webpage_sections.calculate_section_slice_count(1500, 768, "HIGH")
        assert count == 2

    def test_medium_risk_tall_section(self):
        """Test that MEDIUM risk tall sections get 1 screenshot."""
        count = webpage_sections.calculate_section_slice_count(1500, 768, "MEDIUM")
        assert count == 1

    def test_low_risk_tall_section(self):
        """Test that LOW risk tall sections get 1 screenshot."""
        count = webpage_sections.calculate_section_slice_count(1500, 768, "LOW")
        assert count == 1


class TestCalculateScreenshotOffsets:
    """Test calculation of scroll offsets for section screenshots."""

    def test_single_screenshot_returns_zero_offset(self):
        """Test that a single screenshot uses zero offset."""
        offsets = webpage_sections.calculate_screenshot_offsets(500, 768, 1)
        assert offsets == [0]

    def test_section_smaller_than_viewport(self):
        """Test that sections smaller than viewport use only zero offset."""
        offsets = webpage_sections.calculate_screenshot_offsets(600, 768, 2)
        assert offsets == [0]

    def test_two_screenshots_of_tall_section(self):
        """Test that two screenshots span from top to bottom."""
        offsets = webpage_sections.calculate_screenshot_offsets(1500, 768, 2)
        assert len(offsets) == 2
        assert offsets[0] == 0
        assert offsets[-1] == 732  # 1500 - 768

    def test_deduplication_of_offsets(self):
        """Test that duplicate offsets are removed."""
        # Very small section with 5 requested slices -> should deduplicate
        offsets = webpage_sections.calculate_screenshot_offsets(800, 768, 5)
        assert len(offsets) <= 5
        assert len(offsets) == len(set(offsets))  # All unique

    def test_offsets_within_bounds(self):
        """Test that all offsets are within valid range."""
        offsets = webpage_sections.calculate_screenshot_offsets(2000, 768, 3)
        max_offset = 2000 - 768
        for offset in offsets:
            assert 0 <= offset <= max_offset


class TestPageSection:
    """Test PageSection dataclass."""

    def test_page_section_creation(self):
        """Test creating a PageSection."""
        section = webpage_sections.PageSection(
            name="关键栏目", selector="[data-section='key']", top=100, height=500
        )
        assert section.name == "关键栏目"
        assert section.top == 100
        assert section.height == 500
        assert section.selector == "[data-section='key']"


class TestSectionRisk:
    """Test SectionRisk dataclass."""

    def test_section_risk_creation(self):
        """Test creating a SectionRisk."""
        risk = webpage_sections.SectionRisk(risk_level="HIGH", risk_score=90)
        assert risk.risk_level == "HIGH"
        assert risk.risk_score == 90


class FakeElement:
    def __init__(self, *, class_name: str, text: str, top: int = 0, height: int = 120):
        self._class_name = class_name
        self._text = text
        self._top = top
        self._height = height

    async def get_attribute(self, name: str):
        return self._class_name if name == "class" else None

    async def bounding_box(self):
        return {"x": 0, "y": self._top, "width": 1000, "height": self._height}

    async def text_content(self):
        return self._text


class FakePage:
    def __init__(self, elements_by_selector):
        self._elements_by_selector = elements_by_selector

    async def query_selector_all(self, selector: str):
        return self._elements_by_selector.get(selector, [])


class TestDetectPageSections:
    @pytest.mark.asyncio
    async def test_keeps_footer_when_it_contains_game_compliance_text(self):
        footer = FakeElement(
            class_name="footer-container",
            text=(
                "抵制不良游戏 | 拒绝盗版游戏 | 注意自我保护 | 谨防受骗上当\n"
                "适度游戏益脑 | 沉迷游戏伤身 | 合理安排时间 | 享受健康生活"
            ),
            top=3200,
            height=180,
        )

        sections = await webpage_sections.detect_page_sections(FakePage({"footer": [footer]}))

        assert len(sections) == 1
        assert sections[0].top == 3200
        assert sections[0].is_required is True

    @pytest.mark.asyncio
    async def test_skips_footer_noise_without_compliance_text(self):
        footer = FakeElement(
            class_name="footer-container",
            text="友情链接 | 返回顶部 | 站点地图",
            top=3200,
            height=120,
        )

        sections = await webpage_sections.detect_page_sections(FakePage({"footer": [footer]}))

        assert sections == []
