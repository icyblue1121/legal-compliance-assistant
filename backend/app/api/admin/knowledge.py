import os
import uuid
import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timezone

from app.db import get_db
from app.core.security import require_super_admin
from app.models.knowledge_file import KnowledgeFile
from app.services.knowledge import index_file_task, delete_file_vectors

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "/app/uploads")
ALLOWED_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "text/markdown",
    "text/plain",
}
ALLOWED_SUFFIXES = (".pdf", ".docx", ".doc", ".xlsx", ".xls", ".md", ".txt")
CHUNK_MODES = {"semantic", "char", "markdown"}


class ReindexRequest(BaseModel):
    chunk_mode: str | None = None
    chunk_params: dict | None = None
    full_inject: bool | None = None

router = APIRouter(tags=["admin-knowledge"])


@router.get("/knowledge/{project_id}")
async def list_files(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(
        select(KnowledgeFile).where(KnowledgeFile.project_id == uuid.UUID(project_id))
        .order_by(KnowledgeFile.uploaded_at.desc())
    )
    return [_serialize(kf) for kf in result.scalars().all()]


@router.post("/knowledge/{project_id}/upload")
async def upload_files(
    project_id: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    results = []
    for upload in files[:20]:
        content_type = upload.content_type or ""
        suffix = Path(upload.filename or "").suffix.lower()
        if content_type not in ALLOWED_TYPES and suffix not in ALLOWED_SUFFIXES:
            results.append({"filename": upload.filename, "error": "不支持的文件类型"})
            continue

        content = await upload.read()
        if len(content) > 20 * 1024 * 1024:
            results.append({"filename": upload.filename, "error": "文件过大（最大20MB）"})
            continue

        save_dir = Path(UPLOAD_DIR) / "knowledge" / project_id
        save_dir.mkdir(parents=True, exist_ok=True)
        file_id = str(uuid.uuid4())
        save_path = save_dir / f"{file_id}{suffix}"
        with open(save_path, "wb") as f:
            f.write(content)

        file_type = suffix.lstrip(".")
        kf = KnowledgeFile(
            project_id=uuid.UUID(project_id),
            filename=upload.filename,
            file_type=file_type,
            file_size=len(content),
            storage_path=str(save_path),
        )
        db.add(kf)
        await db.commit()
        await db.refresh(kf)

        results.append({"filename": upload.filename, "id": str(kf.id), "status": "pending"})

    return results


@router.post("/knowledge/{project_id}/reindex/{file_id}")
async def reindex_file(
    project_id: str,
    file_id: str,
    background_tasks: BackgroundTasks,
    body: ReindexRequest | None = None,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(
        select(KnowledgeFile).where(
            KnowledgeFile.id == uuid.UUID(file_id),
            KnowledgeFile.project_id == uuid.UUID(project_id),
        )
    )
    kf = result.scalar_one_or_none()
    if not kf:
        raise HTTPException(status_code=404, detail="文件不存在")
    chunk_mode = (body.chunk_mode if body else None) or kf.chunk_mode
    if chunk_mode:
        chunk_mode = chunk_mode.strip().lower()
        if chunk_mode not in CHUNK_MODES:
            raise HTTPException(status_code=400, detail="不支持的切片方式")
        kf.chunk_mode = chunk_mode
    if body and body.chunk_params is not None:
        kf.chunk_params = _sanitize_chunk_params(body.chunk_params)
    if body and body.full_inject is not None:
        kf.full_inject = body.full_inject
    kf.status = "pending"
    kf.error_message = None
    await db.commit()
    background_tasks.add_task(index_file_task, file_id)
    return {"ok": True}


@router.post("/knowledge/{project_id}/reindex-all")
async def reindex_all_files(
    project_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(
        select(KnowledgeFile.id).where(KnowledgeFile.project_id == uuid.UUID(project_id))
    )
    file_ids = [str(row[0]) for row in result.all()]
    for fid in file_ids:
        background_tasks.add_task(index_file_task, fid)
    return {"ok": True, "queued": len(file_ids)}


@router.delete("/knowledge/{project_id}/{file_id}")
async def delete_file(
    project_id: str,
    file_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(select(KnowledgeFile).where(KnowledgeFile.id == uuid.UUID(file_id)))
    kf = result.scalar_one_or_none()
    if not kf:
        raise HTTPException(status_code=404, detail="文件不存在")

    # 删除向量
    await delete_file_vectors(project_id, file_id)

    # 删除实体文件
    try:
        os.remove(kf.storage_path)
    except Exception:
        pass

    await db.delete(kf)
    await db.commit()
    return {"ok": True}


def _serialize(kf: KnowledgeFile) -> dict:
    return {
        "id": str(kf.id),
        "project_id": str(kf.project_id),
        "filename": kf.filename,
        "file_type": kf.file_type,
        "file_size": kf.file_size,
        "chunk_mode": kf.chunk_mode,
        "chunk_params": kf.chunk_params or {},
        "chunk_count": kf.chunk_count,
        "full_inject": kf.full_inject,
        "status": kf.status,
        "error_message": kf.error_message,
        "uploaded_at": kf.uploaded_at.isoformat(),
        "indexed_at": kf.indexed_at.isoformat() if kf.indexed_at else None,
    }


def _sanitize_chunk_params(raw: dict) -> dict:
    schema = {
        "chunk_size": int,
        "chunk_overlap": int,
        "semantic_threshold": float,
        "min_chars": int,
        "max_chars": int,
        "overlap_sentences": int,
    }
    params = {}
    for key, caster in schema.items():
        if key not in raw or raw[key] in (None, ""):
            continue
        try:
            value = caster(raw[key])
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"切片参数无效: {key}")
        if key == "semantic_threshold":
            if not 0 < value < 1:
                raise HTTPException(status_code=400, detail="语义相似度阈值必须在 0 到 1 之间")
        elif value < 0:
            raise HTTPException(status_code=400, detail=f"切片参数不能为负数: {key}")
        params[key] = value
    if (
        "chunk_size" in params
        and "chunk_overlap" in params
        and params["chunk_overlap"] >= params["chunk_size"]
    ):
        raise HTTPException(status_code=400, detail="固定切片重叠长度必须小于固定切片长度")
    if "min_chars" in params and "max_chars" in params and params["min_chars"] > params["max_chars"]:
        raise HTTPException(status_code=400, detail="最小长度不能大于最大长度")
    return params
