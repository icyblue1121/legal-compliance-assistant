import os
import uuid
import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timezone

from app.db import get_db
from app.core.security import require_super_admin
from app.models.knowledge_file import KnowledgeFile
from app.services.knowledge import index_file_task, delete_file_vectors

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "/app/uploads")
ALLOWED_TYPES = {"application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 "application/msword", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                 "application/vnd.ms-excel"}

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
        if content_type not in ALLOWED_TYPES and suffix not in (".pdf", ".docx", ".doc", ".xlsx", ".xls"):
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

        # 异步建索引
        background_tasks.add_task(index_file_task, str(kf.id))
        results.append({"filename": upload.filename, "id": str(kf.id), "status": "indexing"})

    return results


@router.post("/knowledge/{project_id}/reindex/{file_id}")
async def reindex_file(
    project_id: str,
    file_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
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
        "chunk_count": kf.chunk_count,
        "status": kf.status,
        "error_message": kf.error_message,
        "uploaded_at": kf.uploaded_at.isoformat(),
        "indexed_at": kf.indexed_at.isoformat() if kf.indexed_at else None,
    }
