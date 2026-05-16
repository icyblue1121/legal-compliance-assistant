from __future__ import annotations

import pytest

from app.services import webpage


@pytest.mark.asyncio
async def test_fetch_webpage_text_selects_main_visual_and_skips_ui_images(monkeypatch: pytest.MonkeyPatch):
    html = """
    <html>
      <head><title>活动页</title></head>
      <body>
        <img src="/search.png" width="32" height="32" alt="search icon">
        <img src="/decor.png" class="decor line" width="1000" height="20" alt="">
        <img src="/hero.jpg" class="hero banner" width="1200" height="600" alt="新品上市 全国第一">
        <p>页面普通文案</p>
      </body>
    </html>
    """

    async def fake_fetch_bytes(raw_url: str):
        assert raw_url == "https://example.com/ad"
        return "https://example.com/ad", "text/html; charset=utf-8", html.encode()

    async def fake_fetch_image_bytes(image_url: str):
        assert image_url == "https://example.com/hero.jpg"
        return image_url, "image/jpeg", b"fake-jpeg"

    monkeypatch.setattr(webpage, "_fetch_bytes", fake_fetch_bytes)
    monkeypatch.setattr(webpage, "_fetch_image_bytes", fake_fetch_image_bytes)

    result = await webpage.fetch_webpage_text("https://example.com/ad")

    assert "页面普通文案" in result.text
    assert result.audit_image is not None
    assert result.audit_image.url == "https://example.com/hero.jpg"
    assert result.audit_image.width == 1200
    assert result.audit_image.height == 600
    assert "主视觉" in result.audit_image.reason or "宣传" in result.audit_image.reason


@pytest.mark.asyncio
async def test_fetch_webpage_text_accepts_image_only_poster_page(monkeypatch: pytest.MonkeyPatch):
    html = """
    <html>
      <body>
        <picture>
          <source srcset="/poster-small.webp 480w, /poster-large.webp 1200w">
          <img src="/poster-small.webp" class="campaign poster" width="1200" height="900" alt="限时活动海报">
        </picture>
      </body>
    </html>
    """

    async def fake_fetch_bytes(raw_url: str):
        return "https://example.com/poster", "text/html; charset=utf-8", html.encode()

    async def fake_fetch_image_bytes(image_url: str):
        assert image_url in {
            "https://example.com/poster-small.webp",
            "https://example.com/poster-large.webp",
        }
        return image_url, "image/webp", b"fake-webp"

    monkeypatch.setattr(webpage, "_fetch_bytes", fake_fetch_bytes)
    monkeypatch.setattr(webpage, "_fetch_image_bytes", fake_fetch_image_bytes)

    result = await webpage.fetch_webpage_text("https://example.com/poster")

    assert result.text == ""
    assert result.audit_image is not None
    assert result.audit_image.url.endswith(".webp")


@pytest.mark.asyncio
async def test_fetch_webpage_text_selects_carousel_image_from_parent_context(monkeypatch: pytest.MonkeyPatch):
    html = """
    <html>
      <body>
        <img src="/logo.png" class="site-logo icon" width="180" height="80" alt="logo">
        <section class="feature_feature-container__abc">
          <div class="feature_title__def">游戏特色</div>
          <div class="swiper feature_banner-swiper__ghi">
            <div class="swiper-wrapper">
              <div class="swiper-slide">
                <div class="feature_swiper-slide__jkl">
                  <img src="//cdn.example.com/storepic/202001/fa-5.jpg">
                </div>
              </div>
            </div>
          </div>
        </section>
      </body>
    </html>
    """

    async def fake_fetch_bytes(raw_url: str):
        return "https://example.com/home", "text/html; charset=utf-8", html.encode()

    async def fake_fetch_image_bytes(image_url: str):
        assert image_url == "https://cdn.example.com/storepic/202001/fa-5.jpg"
        return image_url, "image/jpeg", b"fake-jpeg"

    monkeypatch.setattr(webpage, "_fetch_bytes", fake_fetch_bytes)
    monkeypatch.setattr(webpage, "_fetch_image_bytes", fake_fetch_image_bytes)

    result = await webpage.fetch_webpage_text("https://example.com/home")

    assert result.audit_image is not None
    assert result.audit_image.url == "https://cdn.example.com/storepic/202001/fa-5.jpg"
    assert "主视觉" in result.audit_image.reason or "图像化文字" in result.audit_image.reason


@pytest.mark.asyncio
async def test_fetch_webpage_text_returns_multiple_carousel_images(monkeypatch: pytest.MonkeyPatch):
    html = """
    <html>
      <body>
        <img src="/logo.png" class="site-logo icon" width="180" height="80" alt="logo">
        <section class="hero carousel swiper">
          <div class="swiper-slide"><img src="/hero-1.jpg" width="1200" height="600" alt="开服豪礼"></div>
          <div class="swiper-slide"><img src="/hero-2.jpg" width="1200" height="600" alt="限时返利"></div>
          <div class="swiper-slide"><img src="/hero-3.jpg" width="1200" height="600" alt="累计充值"></div>
        </section>
        <p>活动首页</p>
      </body>
    </html>
    """
    fetched_urls: list[str] = []

    async def fake_fetch_bytes(raw_url: str):
        return "https://example.com/home", "text/html; charset=utf-8", html.encode()

    async def fake_fetch_image_bytes(image_url: str):
        fetched_urls.append(image_url)
        return image_url, "image/jpeg", b"fake-jpeg"

    monkeypatch.setattr(webpage, "_fetch_bytes", fake_fetch_bytes)
    monkeypatch.setattr(webpage, "_fetch_image_bytes", fake_fetch_image_bytes)

    result = await webpage.fetch_webpage_text("https://example.com/home")

    assert [image.url for image in result.audit_images] == [
        "https://example.com/hero-1.jpg",
        "https://example.com/hero-2.jpg",
        "https://example.com/hero-3.jpg",
    ]
    assert result.audit_image == result.audit_images[0]
    assert "https://example.com/logo.png" not in fetched_urls
