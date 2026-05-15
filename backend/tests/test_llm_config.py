from __future__ import annotations

import pytest

from app.api import health
from app.services import llm


def test_extract_anthropic_text_skips_thinking_blocks():
    class Block:
        def __init__(self, block_type, text):
            self.type = block_type
            self.text = text

    text = llm._extract_anthropic_text(
        [
            Block("thinking", None),
            Block("text", '{"risk_score":10,"risk_level":"低"}'),
        ]
    )

    assert text == '{"risk_score":10,"risk_level":"低"}'


@pytest.mark.asyncio
async def test_anthropic_provider_passes_configured_base_url(monkeypatch: pytest.MonkeyPatch):
    async def fake_get_config(db, key: str):
        values = {
            "LLM_API_KEY": "test-key",
            "LLM_PROVIDER": "anthropic",
            "LLM_API_BASE_URL": "https://api.minimaxi.com/anthropic",
            "LLM_MODEL": "MiniMax-M2.7",
            "LLM_MAX_TOKENS": "2048",
            "LLM_TEMPERATURE": "0.3",
        }
        return values.get(key)

    captured = {}

    async def fake_call_anthropic(api_key, base_url, model, max_tokens, temperature, prompt, image_payloads):
        captured.update(
            {
                "api_key": api_key,
                "base_url": base_url,
                "model": model,
                "prompt": prompt,
                "image_payloads": image_payloads,
            }
        )
        return {
            "risk_score": 10,
            "risk_level": "低",
            "violations": [],
            "suggestions": [],
            "rag_sources": [],
            "summary": "ok",
        }

    monkeypatch.setattr(llm, "get_config", fake_get_config)
    monkeypatch.setattr(llm, "_call_anthropic", fake_call_anthropic)

    result = await llm.call_llm(object(), "测试文案")

    assert result["summary"] == "ok"
    assert captured["base_url"] == "https://api.minimaxi.com/anthropic"
    assert captured["model"] == "MiniMax-M2.7"


@pytest.mark.asyncio
async def test_health_probe_anthropic_uses_configured_base_url(monkeypatch: pytest.MonkeyPatch):
    async def fake_get_config(db, key: str):
        values = {
            "LLM_API_KEY": "test-key",
            "LLM_PROVIDER": "anthropic",
            "LLM_API_BASE_URL": "https://api.minimaxi.com/anthropic",
        }
        return values.get(key)

    captured = {}

    class FakeResponse:
        status_code = 200
        text = "{}"

    class FakeAsyncClient:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, headers):
            captured["url"] = url
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(health, "get_config", fake_get_config)
    monkeypatch.setattr(health.httpx, "AsyncClient", FakeAsyncClient)

    result = await health._probe_llm(object())

    assert result == {"status": "ok", "detail": None}
    assert captured["url"] == "https://api.minimaxi.com/anthropic/v1/models"
    assert captured["headers"]["x-api-key"] == "test-key"
