"""知识库服务：文件分块、向量化、ChromaDB 存取"""
import os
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
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    result = await db.execute(select(KnowledgeFile).where(KnowledgeFile.id == uuid.UUID(file_id)))
    kf = result.scalar_one_or_none()
    if not kf:
        return

    # 更新状态为 indexing
    kf.status = "indexing"
    await db.commit()

    try:
        chunk_size = int(await get_config(db, "RAG_CHUNK_SIZE") or 800)
        chunk_overlap = int(await get_config(db, "RAG_CHUNK_OVERLAP") or 100)

        text = parse_file(kf.storage_path)
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        chunks = splitter.split_text(text)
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
        kf.chunk_count = len(chunks)
        kf.indexed_at = datetime.now(timezone.utc)
        await db.commit()

    except Exception as e:
        kf.status = "failed"
        kf.error_message = str(e)
        await db.commit()
        raise


async def delete_file_vectors(project_id: str, file_id: str):
    """从 ChromaDB 删除指定文件的所有向量"""
    try:
        collection = _get_collection(project_id)
        collection.delete(where={"file_id": file_id})
    except Exception:
        pass


async def search(db: AsyncSession, project_id: str, query_text: str) -> list[str]:
    """RAG 检索，返回最相关的文本片段列表"""
    top_k = int(await get_config(db, "RAG_TOP_K") or 5)
    from app.services.embedding import get_embedding
    query_embedding = await get_embedding(db, query_text)
    collection = _get_collection(project_id)
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(top_k, collection.count() or 1),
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
