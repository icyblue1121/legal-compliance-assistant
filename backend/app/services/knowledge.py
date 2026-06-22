"""知识库服务：文件分块、向量化、ChromaDB 存取"""
import os
import re
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timezone

from app.core.config_service import get_config
from app.services.file_parser import parse_file
from app.services.embedding import get_embeddings
from app.models.knowledge_file import KnowledgeFile

CHROMA_PERSIST_DIR = os.environ.get("CHROMA_PERSIST_DIR", "/app/chromadb")


def _get_collection(project_id: str):
    import chromadb
    client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
    return client.get_or_create_collection(f"project_{project_id}")


async def index_file_task(file_id: str) -> None:
    """供 BackgroundTasks 调用：在独立会话中执行索引，避免复用请求期 AsyncSession。"""
    from app.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await index_file(db, file_id)


async def index_file(db: AsyncSession, file_id: str):
    """解析文件、分块、向量化，写入 ChromaDB"""

    result = await db.execute(select(KnowledgeFile).where(KnowledgeFile.id == uuid.UUID(file_id)))
    kf = result.scalar_one_or_none()
    if not kf:
        return

    # 更新状态为 indexing
    kf.status = "indexing"
    await db.commit()

    try:
        text = parse_file(kf.storage_path)
        chunk_mode = _normalize_chunk_mode(kf.chunk_mode, kf.file_type)
        chunk_params = kf.chunk_params or {}
        if chunk_mode == "semantic":
            chunks = await _semantic_split_text(db, text, chunk_params)
        elif chunk_mode == "markdown":
            chunks = await _markdown_split_text(db, text, chunk_params)
        else:
            chunks = await _char_split_text(db, text, chunk_params)
        if not chunks:
            raise ValueError("文件内容为空")

        # 批量 Embedding（每次最多 100 条）
        all_embeddings = []
        for i in range(0, len(chunks), 100):
            batch = chunks[i:i + 100]
            embeddings = await get_embeddings(db, batch)
            all_embeddings.extend(embeddings)

        collection = _get_collection(str(kf.project_id))
        # 删除该文件的旧向量
        try:
            collection.delete(where={"file_id": file_id})
        except Exception:
            pass

        ids = [f"{file_id}_{i}" for i in range(len(chunks))]
        collection.add(
            ids=ids,
            embeddings=all_embeddings,
            documents=chunks,
            metadatas=[{"file_id": file_id, "filename": kf.filename, "chunk_index": i}
                       for i in range(len(chunks))],
        )

        kf.status = "indexed"
        kf.chunk_mode = chunk_mode
        kf.chunk_count = len(chunks)
        kf.indexed_at = datetime.now(timezone.utc)
        await db.commit()

    except Exception as e:
        kf.status = "failed"
        kf.error_message = str(e)
        await db.commit()
        raise


def _normalize_chunk_mode(chunk_mode: str | None, file_type: str | None = None) -> str:
    mode = (chunk_mode or "").strip().lower()
    if mode in {"semantic", "char", "markdown"}:
        return mode
    return "markdown" if (file_type or "").lower() == "md" else "semantic"


def _param_int(params: dict, key: str, fallback: str | int) -> int:
    value = params.get(key)
    return int(value if value not in (None, "") else fallback)


def _param_float(params: dict, key: str, fallback: str | float) -> float:
    value = params.get(key)
    return float(value if value not in (None, "") else fallback)


async def _char_split_text(db: AsyncSession, text: str, params: dict | None = None) -> list[str]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    params = params or {}
    chunk_size = _param_int(params, "chunk_size", await get_config(db, "RAG_CHUNK_SIZE") or 800)
    chunk_overlap = _param_int(params, "chunk_overlap", await get_config(db, "RAG_CHUNK_OVERLAP") or 100)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    return splitter.split_text(text)


async def _markdown_split_text(db: AsyncSession, text: str, params: dict | None = None) -> list[str]:
    params = params or {}
    max_chars = _param_int(params, "max_chars", await get_config(db, "RAG_SEMANTIC_MAX_CHARS") or 1200)
    min_chars = _param_int(params, "min_chars", await get_config(db, "RAG_SEMANTIC_MIN_CHARS") or 300)
    lines = (text or "").replace("\r\n", "\n").splitlines()
    chunks: list[str] = []
    current: list[str] = []

    def flush() -> None:
        nonlocal current
        chunk = "\n".join(current).strip()
        if chunk:
            chunks.append(chunk)
        current = []

    for line in lines:
        heading_match = re.match(r"^(#{1,6})\s+\S", line.strip())
        heading_level = len(heading_match.group(1)) if heading_match else 0
        is_primary_heading = 0 < heading_level <= 2
        if is_primary_heading and current and len("\n".join(current)) >= min_chars:
            flush()
        current.append(line)
        if len("\n".join(current)) > max_chars and not is_primary_heading:
            flush()

    flush()
    if chunks:
        return chunks
    return await _semantic_split_text(db, text, params)


def _split_sentences(text: str) -> list[str]:
    clean = (text or "").replace("\r\n", "\n").strip()
    if not clean:
        return []
    # 按中文标点和换行切句，保留句内语义连续性。
    pieces = re.split(r"(?<=[。！？；!?;])\s*|\n+", clean)
    return [p.strip() for p in pieces if p and p.strip()]


def _cosine_similarity(v1: list[float], v2: list[float]) -> float:
    n = min(len(v1), len(v2))
    if n == 0:
        return 0.0
    dot = 0.0
    norm1 = 0.0
    norm2 = 0.0
    for i in range(n):
        a = float(v1[i])
        b = float(v2[i])
        dot += a * b
        norm1 += a * a
        norm2 += b * b
    if norm1 <= 0 or norm2 <= 0:
        return 0.0
    return dot / ((norm1 ** 0.5) * (norm2 ** 0.5))


async def _semantic_split_text(db: AsyncSession, text: str, params: dict | None = None) -> list[str]:
    params = params or {}
    threshold = _param_float(params, "semantic_threshold", await get_config(db, "RAG_SEMANTIC_THRESHOLD") or 0.78)
    min_chars = _param_int(params, "min_chars", await get_config(db, "RAG_SEMANTIC_MIN_CHARS") or 300)
    max_chars = _param_int(params, "max_chars", await get_config(db, "RAG_SEMANTIC_MAX_CHARS") or 1200)
    overlap_sentences = _param_int(
        params,
        "overlap_sentences",
        await get_config(db, "RAG_SEMANTIC_OVERLAP_SENTENCES") or 1,
    )

    sentences = _split_sentences(text)
    if not sentences:
        return []
    if len(sentences) == 1:
        return [sentences[0]]

    all_embeddings: list[list[float]] = []
    for i in range(0, len(sentences), 100):
        batch = sentences[i:i + 100]
        batch_embeddings = await get_embeddings(db, batch)
        all_embeddings.extend(batch_embeddings)

    chunks: list[str] = []
    current: list[str] = [sentences[0]]
    current_len = len(sentences[0])

    for i in range(1, len(sentences)):
        sentence = sentences[i]
        similarity = _cosine_similarity(all_embeddings[i - 1], all_embeddings[i])
        next_len = current_len + len(sentence)

        should_split_by_semantic = similarity < threshold and current_len >= min_chars
        should_split_by_size = next_len > max_chars and current_len >= min_chars

        if should_split_by_semantic or should_split_by_size:
            chunks.append("".join(current))
            overlap = current[-overlap_sentences:] if overlap_sentences > 0 else []
            current = overlap + [sentence]
            current_len = sum(len(s) for s in current)
        else:
            current.append(sentence)
            current_len = next_len

    if current:
        chunks.append("".join(current))
    return chunks


async def delete_file_vectors(project_id: str, file_id: str):
    """从 ChromaDB 删除指定文件的所有向量"""
    try:
        collection = _get_collection(project_id)
        collection.delete(where={"file_id": file_id})
    except Exception:
        pass


FULL_INJECT_MAX_CHARS = 16000


async def get_full_inject_chunks(
    db: AsyncSession, project_id: str
) -> tuple[list[str], list[str]]:
    """读取标记为整份注入的知识文件（如审核清单/基线），返回 (带来源前缀的全文片段, 文件ID列表)。

    这类文件不走 top-k 相似度检索，而是整份注入 prompt，确保清单中的强制项不会因检索遗漏。
    """
    result = await db.execute(
        select(KnowledgeFile).where(
            KnowledgeFile.project_id == uuid.UUID(project_id),
            KnowledgeFile.full_inject == True,  # noqa: E712
        )
    )
    files = result.scalars().all()
    chunks: list[str] = []
    file_ids: list[str] = []
    for kf in files:
        file_ids.append(str(kf.id))
        try:
            text = parse_file(kf.storage_path)
        except Exception:
            continue
        text = (text or "").strip()
        if not text:
            continue
        if len(text) > FULL_INJECT_MAX_CHARS:
            text = text[:FULL_INJECT_MAX_CHARS]
        chunks.append(f"[来源：{kf.filename}]\n{text}")
    return chunks, file_ids


async def search(
    db: AsyncSession,
    project_id: str,
    query_text: str,
    exclude_file_ids: list[str] | None = None,
) -> list[str]:
    """RAG 检索，返回最相关的文本片段列表"""
    top_k = int(await get_config(db, "RAG_TOP_K") or 8)
    from app.services.embedding import get_embedding
    query_embedding = await get_embedding(db, query_text)
    collection = _get_collection(project_id)
    where = {"file_id": {"$nin": list(exclude_file_ids)}} if exclude_file_ids else None
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(top_k, collection.count() or 1),
        where=where,
        include=["documents", "metadatas"],
    )
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    # 附加文件名信息
    enriched = []
    for doc, meta in zip(docs, metas):
        filename = meta.get("filename", "")
        enriched.append(f"[来源：{filename}]\n{doc}")
    return enriched
