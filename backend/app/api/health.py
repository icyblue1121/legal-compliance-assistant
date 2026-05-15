from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.db import get_db
from app.core.config_service import get_config
import os
import asyncio
import httpx

router = APIRouter(tags=["health"])

PROBE_TIMEOUT_SEC = float(os.environ.get("HEALTH_PROBE_TIMEOUT_SEC", "12"))


def _normalize_openai_root(base_url: str | None, default_root: str = "https://api.openai.com/v1") -> str:
    """兼容填法：支持直接填写 /v1、/embeddings、/models、/chat/completions。"""
    root = (base_url or default_root).strip().rstrip("/")
    lower = root.lower()
    for suffix in ("/embeddings", "/models", "/chat/completions"):
        if lower.endswith(suffix):
            root = root[: -len(suffix)].rstrip("/")
            lower = root.lower()
    return root


def _normalize_anthropic_root(base_url: str | None, default_root: str = "https://api.anthropic.com") -> str:
    """兼容填法：支持直接填写根地址、/v1、/v1/models、/v1/messages。"""
    root = (base_url or default_root).strip().rstrip("/")
    lower = root.lower()
    for suffix in ("/v1/models", "/v1/messages"):
        if lower.endswith(suffix):
            root = root[: -len(suffix)].rstrip("/")
            lower = root.lower()
    if lower.endswith("/v1"):
        root = root[:-3].rstrip("/")
    return root


async def _probe_embedding(db: AsyncSession) -> dict:
    api_key = await get_config(db, "EMBEDDING_API_KEY")
    if not api_key:
        return {"status": "not_configured", "detail": "无 EMBEDDING_API_KEY"}
    base_url = (await get_config(db, "EMBEDDING_API_BASE_URL") or "").strip()
    model = await get_config(db, "EMBEDDING_MODEL") or "text-embedding-3-small"
    root = _normalize_openai_root(base_url)
    url = f"{root}/embeddings"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SEC) as client:
            r = await asyncio.wait_for(
                client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={"model": model, "input": "ping"},
                ),
                timeout=PROBE_TIMEOUT_SEC,
            )
        if r.status_code == 200:
            return {"status": "ok", "detail": None}
        return {"status": "error", "detail": f"HTTP {r.status_code}: {r.text[:200]}"}
    except asyncio.TimeoutError:
        return {"status": "timeout", "detail": f">{PROBE_TIMEOUT_SEC}s"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


async def _probe_llm(db: AsyncSession) -> dict:
    provider = (await get_config(db, "LLM_PROVIDER") or "openai").lower()
    api_key = await get_config(db, "LLM_API_KEY")
    if not api_key:
        return {"status": "not_configured", "detail": "无 LLM_API_KEY"}
    base_url = (await get_config(db, "LLM_API_BASE_URL") or "").strip()
    try:
        if provider == "anthropic":
            root = _normalize_anthropic_root(base_url)
            url = f"{root}/v1/models"
            async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SEC) as client:
                r = await asyncio.wait_for(
                    client.get(
                        url,
                        headers={
                            "x-api-key": api_key,
                            "anthropic-version": "2023-06-01",
                        },
                    ),
                    timeout=PROBE_TIMEOUT_SEC,
                )
            if r.status_code == 200:
                return {"status": "ok", "detail": None}
            return {"status": "error", "detail": f"HTTP {r.status_code}: {r.text[:200]}"}

        # openai / azure_openai / custom
        root = _normalize_openai_root(base_url)
        url = f"{root}/models"
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SEC) as client:
            r = await asyncio.wait_for(
                client.get(url, headers={"Authorization": f"Bearer {api_key}"}),
                timeout=PROBE_TIMEOUT_SEC,
            )
        if r.status_code == 200:
            return {"status": "ok", "detail": None}
        return {"status": "error", "detail": f"HTTP {r.status_code}: {r.text[:200]}"}
    except asyncio.TimeoutError:
        return {"status": "timeout", "detail": f">{PROBE_TIMEOUT_SEC}s"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        pass

    chroma_ok = os.path.exists(os.environ.get("CHROMA_PERSIST_DIR", "/app/chromadb"))

    llm_check = await _probe_llm(db) if db_ok else {"status": "skipped", "detail": "database unavailable"}
    emb_check = await _probe_embedding(db) if db_ok else {"status": "skipped", "detail": "database unavailable"}

    degraded = not db_ok or (
        llm_check.get("status") not in ("ok", "not_configured", "skipped")
        or emb_check.get("status") not in ("ok", "not_configured", "skipped")
    )

    return {
        "status": "degraded" if degraded else "ok",
        "database": "ok" if db_ok else "error",
        "chromadb": "ok" if chroma_ok else "not_initialized",
        "llm": llm_check,
        "embedding": emb_check,
    }
