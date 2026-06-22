from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest
from httpx import AsyncClient

from app.services.webpage_screenshot import WebpageScreenshot
from app.services.webpage import WebpageAuditImage, WebpageText


@pytest.mark.asyncio
async def test_query_image_only_adds_ocr_instruction_to_prompt(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "image_only_proj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    image_content = b"poster-image"

    async def fake_llm(
        db,
        user_content,
        rag_context="",
        image_base64=None,
        image_media_type="image/jpeg",
        **kwargs,
    ):
        assert image_base64 is None
        assert "【上传图片附件】" in user_content
        assert "poster.jpg（image/jpeg）" in user_content
        assert "请先识别图片中的可见文字" in user_content
        assert kwargs["image_inputs"] == [
            {
                "base64": base64.b64encode(image_content).decode(),
                "media_type": "image/jpeg",
            }
        ]
        return {
            "risk_score": 10,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "image only ok",
        }

    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)
    monkeypatch.setattr("app.api.query.UPLOAD_DIR", str(tmp_path))

    r2 = await http.post(
        "/api/query",
        data={"project_id": pid},
        files=[("files", ("poster.jpg", image_content, "image/jpeg"))],
    )
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["summary"] == "image only ok"
    assert body["image_reviews"][0]["review_status"] == "processed"

    detail = await http.get(
        f"/api/admin/queries/{body['query_id']}",
        headers=super_headers,
    )
    assert detail.status_code == 200, detail.text
    assert "【上传图片附件】" in detail.json()["input_text"]


@pytest.mark.asyncio
async def test_query_multi_image_returns_warnings(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "qproj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]

    async def fake_llm(db, user_content, rag_context="", image_base64=None, image_media_type="image/jpeg", **kwargs):
        assert image_base64 is None
        assert len(kwargs["image_inputs"]) == 2
        return {
            "risk_score": 10,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "ok",
        }

    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)
    monkeypatch.setattr("app.api.query.UPLOAD_DIR", str(tmp_path))

    # 最小有效 JPEG（1x1 像素）
    tiny_jpeg = (
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f"
        b"\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c\x1c $.\' \",#\x1c\x1c(7),01444\x1f\'9=82<.342\xff\xc0\x00\x0b\x08\x00\x01"
        b"\x00\x01\x01\x01\x11\x00\xff\xc4\x00\x1f\x00\x00\x01\x05\x01\x01\x01\x01\x01\x01\x00\x00\x00\x00\x00\x00\x00"
        b"\x00\x01\x02\x03\x04\x05\x06\x07\x08\t\x0b\x0c\xff\xc4\x00\xb5\x10\x00\x02\x01\x03\x03\x02\x04\x03\x05\x05\x04"
        b"\x04\x00\x00\x01}\x01\x02\x03\x00\x04\x11\x05\x12!1A\x06\x13Qa\x07\"q\x142\x81\x91\xa1\x08#B\xb1\xc1\x15R"
        b"\xd1\xf0$3br\x82\t\n\x16\x17\x18\x19\x1a%&\'()*456789:CDEFGHIJSTUVWXYZcdefghijstuvwxyz\x83\x84\x85\x86\x87"
        b"\x88\x89\x8a\x92\x93\x94\x95\x96\x97\x98\x99\x9a\xa2\xa3\xa4\xa5\xa6\xa7\xa8\xa9\xaa\xb2\xb3\xb4\xb5\xb6\xb7"
        b"\xb8\xb9\xba\xc2\xc3\xc4\xc5\xc6\xc7\xc8\xc9\xca\xd2\xd3\xd4\xd5\xd6\xd7\xd8\xd9\xda\xe1\xe2\xe3\xe4\xe5\xe6"
        b"\xe7\xe8\xe9\xea\xf1\xf2\xf3\xf4\xf5\xf6\xf7\xf8\xf9\xfa\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xaa\xff\xd9"
    )

    files = [
        ("files", ("a.jpg", tiny_jpeg, "image/jpeg")),
        ("files", ("b.jpg", tiny_jpeg, "image/jpeg")),
    ]
    data = {"project_id": pid}
    r2 = await http.post("/api/query", data=data, files=files)
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert isinstance(body.get("warnings"), list)
    assert len(body["warnings"]) >= 1
    assert "全部图片" in body["warnings"][0]
    reviews = body.get("image_reviews")
    assert [item["review_status"] for item in reviews] == ["processed", "processed"]
    assert [item["source"] for item in reviews] == ["upload", "upload"]


@pytest.mark.asyncio
async def test_query_single_image_no_multi_warning(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "qproj2", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]

    async def fake_llm(db, user_content, rag_context="", image_base64=None, image_media_type="image/jpeg", **kwargs):
        return {
            "risk_score": 10,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "ok",
        }

    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)
    monkeypatch.setattr("app.api.query.UPLOAD_DIR", str(tmp_path))

    tiny_jpeg = (
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f"
        b"\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c\x1c $.\' \",#\x1c\x1c(7),01444\x1f\'9=82<.342\xff\xc0\x00\x0b\x08\x00\x01"
        b"\x00\x01\x01\x01\x11\x00\xff\xc4\x00\x1f\x00\x00\x01\x05\x01\x01\x01\x01\x01\x01\x00\x00\x00\x00\x00\x00\x00"
        b"\x00\x01\x02\x03\x04\x05\x06\x07\x08\t\x0b\x0c\xff\xc4\x00\xb5\x10\x00\x02\x01\x03\x03\x02\x04\x03\x05\x05\x04"
        b"\x04\x00\x00\x01}\x01\x02\x03\x00\x04\x11\x05\x12!1A\x06\x13Qa\x07\"q\x142\x81\x91\xa1\x08#B\xb1\xc1\x15R"
        b"\xd1\xf0$3br\x82\t\n\x16\x17\x18\x19\x1a%&\'()*456789:CDEFGHIJSTUVWXYZcdefghijstuvwxyz\x83\x84\x85\x86\x87"
        b"\x88\x89\x8a\x92\x93\x94\x95\x96\x97\x98\x99\x9a\xa2\xa3\xa4\xa5\xa6\xa7\xa8\xa9\xaa\xb2\xb3\xb4\xb5\xb6\xb7"
        b"\xb8\xb9\xba\xc2\xc3\xc4\xc5\xc6\xc7\xc8\xc9\xca\xd2\xd3\xd4\xd5\xd6\xd7\xd8\xd9\xda\xe1\xe2\xe3\xe4\xe5\xe6"
        b"\xe7\xe8\xe9\xea\xf1\xf2\xf3\xf4\xf5\xf6\xf7\xf8\xf9\xfa\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xaa\xff\xd9"
    )

    files = [("files", ("one.jpg", tiny_jpeg, "image/jpeg"))]
    data = {"project_id": pid}
    r2 = await http.post("/api/query", data=data, files=files)
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body.get("warnings") == []
    assert body["image_reviews"][0]["source"] == "upload"
    assert body["image_reviews"][0]["review_status"] == "processed"
    assert body["image_reviews"][0]["filename"] == "one.jpg"


@pytest.mark.asyncio
async def test_query_url_with_image_falls_back_when_model_rejects_vision(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "url_with_image_fallback", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]

    async def fake_fetch_webpage_text(raw_url: str):
        return WebpageText(
            url="https://example.com/ad",
            title="活动页",
            description="",
            text="这是网页中的全国第一宣传文案。",
        )

    async def fake_get_config(db, key: str):
        values = {
            "LLM_API_KEY": "test-key",
            "LLM_PROVIDER": "openai",
            "LLM_MODEL": "text-only-model",
            "LLM_MAX_TOKENS": "2048",
            "LLM_TEMPERATURE": "0.3",
        }
        return values.get(key)

    call_has_image = []

    async def fake_openai(api_key, base_url, model, max_tokens, temperature, prompt, image_payloads):
        call_has_image.append(bool(image_payloads))
        if image_payloads:
            raise RuntimeError("unknown variant `image_url`, expected `text`")
        assert "【网页URL】https://example.com/ad" in prompt
        return {
            "risk_score": 80,
            "risk_level": "高",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "text fallback ok",
        }

    monkeypatch.setattr("app.api.query.webpage.fetch_webpage_text", fake_fetch_webpage_text)
    monkeypatch.setattr("app.api.query.llm.get_config", fake_get_config)
    monkeypatch.setattr("app.api.query.llm._call_openai", fake_openai)
    monkeypatch.setattr("app.api.query.UPLOAD_DIR", str(tmp_path))

    r2 = await http.post(
        "/api/query",
        data={"project_id": pid, "url": "https://example.com/ad"},
        files=[("files", ("poster.jpg", b"fake-jpeg", "image/jpeg"))],
    )
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert call_has_image == [True, False]
    assert body["vision_fallback"] is True
    assert any("不支持图片视觉审核" in w for w in body["warnings"])
    assert body["image_reviews"][0]["source"] == "upload"
    assert body["image_reviews"][0]["review_status"] == "not_processed"


@pytest.mark.asyncio
async def test_query_without_llm_config_succeeds_with_degraded_warning(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    """未配置 LLM_API_KEY 时 /api/query 应 200，并返回含 warnings 的可展示结果。"""
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "no_llm_proj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]

    r2 = await http.post(
        "/api/query",
        data={
            "project_id": pid,
            "text": "这是测试文案，包含全国第一表述用于触发启发式规则。",
        },
    )
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body.get("query_id")
    assert isinstance(body.get("warnings"), list)
    assert any("LLM" in w or "未配置" in w for w in body["warnings"])
    assert "risk_score" in body
    assert body.get("risk_level") in ("高", "中", "低")
    assert isinstance(body.get("violations"), list)
    assert len(body["violations"]) >= 1
    assert body.get("summary")
    assert body.get("degraded") is True


@pytest.mark.asyncio
async def test_query_url_fetches_webpage_text_for_review(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "url_proj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]

    async def fake_fetch_webpage_text(raw_url: str):
        assert raw_url == "https://example.com/ad"
        return WebpageText(
            url="https://example.com/ad",
            title="活动页",
            description="页面描述",
            text="这是网页中的全国第一宣传文案。",
        )

    async def fake_llm(db, user_content, rag_context="", image_base64=None, image_media_type="image/jpeg", **kwargs):
        assert "【网页URL】https://example.com/ad" in user_content
        assert "【网页标题】活动页" in user_content
        assert "这是网页中的全国第一宣传文案。" in user_content
        return {
            "risk_score": 80,
            "risk_level": "高",
            "violations": [
                {
                    "description": "排序宣传风险",
                    "law_ref": "《广告法》第九条第（三）项",
                    "severity": "高",
                }
            ],
            "suggestions": ["删除或补充依据"],
            "rag_sources": [],
            "summary": "网页文案存在风险",
        }

    monkeypatch.setattr("app.api.query.webpage.fetch_webpage_text", fake_fetch_webpage_text)
    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)

    r2 = await http.post(
        "/api/query",
        data={"project_id": pid, "url": "https://example.com/ad"},
    )
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["source_url"] == "https://example.com/ad"
    assert body["risk_level_code"] == "HIGH"
    assert body["hit_clauses"] == ["《广告法》第九条第（三）项"]


@pytest.mark.asyncio
async def test_query_url_passes_webpage_audit_image_to_llm(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "url_image_proj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    image_content = b"poster-bytes"

    async def fake_fetch_webpage_text(raw_url: str):
        return WebpageText(
            url="https://example.com/ad",
            title="活动页",
            description="页面描述",
            text="页面文字",
            audit_image=WebpageAuditImage(
                url="https://example.com/hero.png",
                media_type="image/png",
                content=image_content,
                reason="靠近页面首屏、命中主视觉/宣传/图像化文字语义",
                width=1200,
                height=600,
                score=100,
            ),
        )

    async def fake_llm(db, user_content, rag_context="", image_base64=None, image_media_type="image/jpeg", **kwargs):
        assert "【网页审核图片】" in user_content
        assert "图片1: https://example.com/hero.png" in user_content
        assert "过滤按钮、图标和装饰图" in user_content
        assert "【网页视觉审核要求】" in user_content
        assert image_base64 is None
        assert kwargs["image_inputs"] == [
            {
                "base64": base64.b64encode(image_content).decode(),
                "media_type": "image/png",
            }
        ]
        return {
            "risk_score": 20,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "ok",
        }

    monkeypatch.setattr("app.api.query.webpage.fetch_webpage_text", fake_fetch_webpage_text)
    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)

    r2 = await http.post(
        "/api/query",
        data={"project_id": pid, "url": "https://example.com/ad"},
    )

    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["source_image_url"] == "https://example.com/hero.png"
    assert body["image_reviews"] == [
        {
            "source": "webpage",
            "evidence_type": "extracted_image",
            "index": 1,
            "url": "https://example.com/hero.png",
            "media_type": "image/png",
            "width": 1200,
            "height": 600,
            "reason": "靠近页面首屏、命中主视觉/宣传/图像化文字语义",
            "selected_for_review": True,
            "review_status": "processed",
            "note": "已送入 AI 视觉审核",
        }
    ]

    detail = await http.get(f"/api/admin/queries/{body['query_id']}", headers=super_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["ai_response"]["image_reviews"][0]["url"] == "https://example.com/hero.png"


@pytest.mark.asyncio
async def test_query_url_passes_multiple_webpage_audit_images_to_llm(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "url_multi_image_proj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    first_image = b"first-webpage-image"
    second_image = b"second-webpage-image"

    async def fake_fetch_webpage_text(raw_url: str):
        images = (
            WebpageAuditImage(
                url="https://example.com/hero.png",
                media_type="image/png",
                content=first_image,
                reason="靠近页面首屏、命中主视觉/宣传/图像化文字语义",
                width=1200,
                height=600,
                score=100,
            ),
            WebpageAuditImage(
                url="https://example.com/slide.png",
                media_type="image/png",
                content=second_image,
                reason="位于轮播组件",
                width=1200,
                height=600,
                score=90,
            ),
        )
        return WebpageText(
            url="https://example.com/ad",
            title="活动页",
            description="",
            text="页面文字",
            audit_image=images[0],
            audit_images=images,
        )

    async def fake_llm(db, user_content, rag_context="", image_base64=None, image_media_type="image/jpeg", **kwargs):
        assert "图片1: https://example.com/hero.png" in user_content
        assert "图片2: https://example.com/slide.png" in user_content
        assert kwargs["image_inputs"] == [
            {"base64": base64.b64encode(first_image).decode(), "media_type": "image/png"},
            {"base64": base64.b64encode(second_image).decode(), "media_type": "image/png"},
        ]
        return {
            "risk_score": 20,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "ok",
        }

    monkeypatch.setattr("app.api.query.webpage.fetch_webpage_text", fake_fetch_webpage_text)
    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)

    r2 = await http.post(
        "/api/query",
        data={"project_id": pid, "url": "https://example.com/ad"},
    )

    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["source_image_url"] == "https://example.com/hero.png"
    assert body["source_image_urls"] == [
        "https://example.com/hero.png",
        "https://example.com/slide.png",
    ]
    assert [item["evidence_type"] for item in body["image_reviews"]] == [
        "extracted_image",
        "extracted_image",
    ]
    assert any("2 张网页主视觉" in warning for warning in body["warnings"])


@pytest.mark.asyncio
async def test_query_url_adds_screenshot_evidence_when_enabled(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "url_screenshot_proj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    first_screenshot = b"first-screenshot"
    second_screenshot = b"second-screenshot"

    async def fake_fetch_webpage_text(raw_url: str):
        return WebpageText(
            url="https://example.com/ad",
            title="活动页",
            description="",
            text="页面文字",
        )

    async def fake_capture_webpage_render_evidence(raw_url: str):
        assert raw_url == "https://example.com/ad"
        return SimpleNamespace(
            rendered_text="",
            screenshots=[
                WebpageScreenshot(
                    url=raw_url,
                    media_type="image/png",
                    content=first_screenshot,
                    reason="首屏截图，浏览器渲染后视口 1365x768，滚动位置 0px",
                    label="首屏截图",
                    width=1365,
                    height=768,
                ),
                WebpageScreenshot(
                    url=raw_url,
                    media_type="image/png",
                    content=second_screenshot,
                    reason="页面截图切片2，浏览器渲染后视口 1365x768，滚动位置 768px",
                    label="页面截图切片2",
                    width=1365,
                    height=768,
                ),
            ],
        )

    async def fake_llm(db, user_content, rag_context="", image_base64=None, image_media_type="image/jpeg", **kwargs):
        assert "【网页截图证据】" in user_content
        assert "首屏截图" in user_content
        assert "【网页视觉审核要求】" in user_content
        assert kwargs["image_inputs"] == [
            {"base64": base64.b64encode(first_screenshot).decode(), "media_type": "image/png"},
            {"base64": base64.b64encode(second_screenshot).decode(), "media_type": "image/png"},
        ]
        return {
            "risk_score": 20,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "ok",
        }

    monkeypatch.setenv("WEBPAGE_SCREENSHOT_AUDIT", "true")
    monkeypatch.setattr("app.api.query.webpage.fetch_webpage_text", fake_fetch_webpage_text)
    monkeypatch.setattr(
        "app.api.query.webpage_screenshot.capture_webpage_render_evidence",
        fake_capture_webpage_render_evidence,
    )
    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)

    r2 = await http.post(
        "/api/query",
        data={"project_id": pid, "url": "https://example.com/ad"},
    )

    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert [item["evidence_type"] for item in body["image_reviews"]] == ["screenshot", "screenshot"]
    assert [item["review_status"] for item in body["image_reviews"]] == ["processed", "processed"]


@pytest.mark.asyncio
async def test_query_url_adds_rendered_footer_text_when_screenshot_audit_enabled(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "url_rendered_footer_proj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    footer_screenshot = b"footer-screenshot"
    footer_text = (
        "抵制不良游戏 | 拒绝盗版游戏 | 注意自我保护 | 谨防受骗上当\n"
        "适度游戏益脑 | 沉迷游戏伤身 | 合理安排时间 | 享受健康生活\n"
        "沪ICP备2022033446号"
    )

    async def fake_fetch_webpage_text(raw_url: str):
        return WebpageText(
            url="https://example.com/spa",
            title="SPA 官网",
            description="",
            text="",
        )

    async def fake_capture_webpage_render_evidence(raw_url: str):
        assert raw_url == "https://example.com/spa"
        return SimpleNamespace(
            rendered_text=footer_text,
            screenshots=[
                WebpageScreenshot(
                    url=raw_url,
                    media_type="image/png",
                    content=footer_screenshot,
                    reason="页尾合规信息截图，浏览器渲染视口 1365x768，滚动位置 3200px",
                    label="页尾合规信息截图",
                    width=1365,
                    height=768,
                    section_name=footer_text,
                    risk_level="LOW",
                    risk_score=0,
                )
            ],
        )

    async def fake_llm(db, user_content, rag_context="", image_base64=None, image_media_type="image/jpeg", **kwargs):
        assert "【网页渲染可见文字】" in user_content
        assert "抵制不良游戏" in user_content
        assert "适度游戏益脑" in user_content
        assert "沪ICP备2022033446号" in user_content
        assert kwargs["image_inputs"] == [
            {"base64": base64.b64encode(footer_screenshot).decode(), "media_type": "image/png"}
        ]
        return {
            "risk_score": 20,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "rendered footer ok",
        }

    monkeypatch.setenv("WEBPAGE_SCREENSHOT_AUDIT", "true")
    monkeypatch.setattr("app.api.query.webpage.fetch_webpage_text", fake_fetch_webpage_text)
    monkeypatch.setattr(
        "app.api.query.webpage_screenshot.capture_webpage_render_evidence",
        fake_capture_webpage_render_evidence,
    )
    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)

    r2 = await http.post(
        "/api/query",
        data={"project_id": pid, "url": "https://example.com/spa"},
    )

    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["summary"] == "rendered footer ok"
    assert body["image_reviews"][0]["label"] == "页尾合规信息截图"


@pytest.mark.asyncio
async def test_query_url_and_upload_images_are_all_sent_to_llm(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "url_upload_images_proj", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    upload_content = b"upload-image"
    webpage_content = b"webpage-image"

    async def fake_fetch_webpage_text(raw_url: str):
        return WebpageText(
            url="https://example.com/ad",
            title="活动页",
            description="",
            text="页面文字",
            audit_image=WebpageAuditImage(
                url="https://example.com/carousel.jpg",
                media_type="image/jpeg",
                content=webpage_content,
                reason="位于游戏特色/图集模块、位于轮播组件",
                width=1280,
                height=720,
                score=90,
            ),
        )

    async def fake_llm(db, user_content, rag_context="", image_base64=None, image_media_type="image/jpeg", **kwargs):
        assert image_base64 is None
        assert kwargs["image_inputs"] == [
            {
                "base64": base64.b64encode(upload_content).decode(),
                "media_type": "image/jpeg",
            },
            {
                "base64": base64.b64encode(webpage_content).decode(),
                "media_type": "image/jpeg",
            },
        ]
        return {
            "risk_score": 20,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "ok",
        }

    monkeypatch.setattr("app.api.query.webpage.fetch_webpage_text", fake_fetch_webpage_text)
    monkeypatch.setattr("app.api.query.llm.call_llm", fake_llm)
    monkeypatch.setattr("app.api.query.UPLOAD_DIR", str(tmp_path))

    r2 = await http.post(
        "/api/query",
        data={"project_id": pid, "url": "https://example.com/ad"},
        files=[("files", ("upload.jpg", upload_content, "image/jpeg"))],
    )

    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert [item["source"] for item in body["image_reviews"]] == ["upload", "webpage"]
    assert [item["review_status"] for item in body["image_reviews"]] == ["processed", "processed"]


@pytest.mark.asyncio
async def test_query_rejects_text_and_url_together(
    http: AsyncClient,
    super_headers: dict[str, str],
):
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={"name": "url_text_exclusive", "risk_threshold": 75},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]

    r2 = await http.post(
        "/api/query",
        data={
            "project_id": pid,
            "text": "手工文案",
            "url": "https://example.com/ad",
        },
    )
    assert r2.status_code == 400
    assert "二选一" in r2.json()["detail"]
