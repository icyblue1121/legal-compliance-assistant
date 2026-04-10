"""Embedding 服务，支持 openai / azure_openai / custom"""
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config_service import get_config


async def get_embeddings(db: AsyncSession, texts: list[str]) -> list[list[float]]:
    provider = (await get_config(db, "EMBEDDING_PROVIDER") or "openai").lower()
    api_key = await get_config(db, "EMBEDDING_API_KEY")
    base_url = await get_config(db, "EMBEDDING_API_BASE_URL") or None
    model = await get_config(db, "EMBEDDING_MODEL") or "text-embedding-3-small"

    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=api_key, base_url=base_url or None)
    resp = await client.embeddings.create(model=model, input=texts)
    return [item.embedding for item in resp.data]


async def get_embedding(db: AsyncSession, text: str) -> list[float]:
    results = await get_embeddings(db, [text])
    return results[0]
