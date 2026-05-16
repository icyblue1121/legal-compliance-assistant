import os
import uuid
from pathlib import Path
from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func
from datetime import datetime, timezone

from app.db import get_db
from app.core.security import get_current_admin
from app.models.query import Query

router = APIRouter(tags=["admin-queries"])

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "/app/uploads")

def _safe_attachment_path(query: Query, requested_name: str) -> Optional[Path]:
    """匹配 file_paths 中 basename，且解析路径必须位于 UPLOAD_DIR 下（防目录穿越）。"""
    base_root = Path(UPLOAD_DIR).resolve()
    for fp in query.file_paths or []:
        try:
            cand = Path(fp).resolve()
        except OSError:
            continue
        if cand.name != requested_name:
            continue
        try:
            cand.relative_to(base_root)
        except ValueError:
            continue
        if cand.is_file():
            return cand
    return None


def _delete_query_attachments(query: Query) -> None:
    base_root = Path(UPLOAD_DIR).resolve()
    for fp in query.file_paths or []:
        try:
            cand = Path(fp).resolve()
            cand.relative_to(base_root)
        except (OSError, ValueError):
            continue
        try:
            if cand.is_file():
                cand.unlink()
        except OSError:
            continue


@router.get("/queries/{query_id}/attachments/{filename}")
async def download_query_attachment(
    query_id: str,
    filename: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_admin),
):
    safe_name = Path(unquote(filename)).name
    if not safe_name:
        raise HTTPException(status_code=400, detail="无效文件名")
    result = await db.execute(select(Query).where(Query.id == uuid.UUID(query_id)))
    q = result.scalar_one_or_none()
    if not q:
        raise HTTPException(status_code=404, detail="记录不存在")
    path = _safe_attachment_path(q, safe_name)
    if not path:
        raise HTTPException(status_code=404, detail="附件不存在")
    return FileResponse(path, filename=safe_name)




@router.get("/queries")
async def list_queries(
    project_id: Optional[str] = None,
    risk_level: Optional[str] = None,
    status: Optional[str] = None,
    requires_review: Optional[bool] = None,
    archived: bool = False,
    page: int = 1,
    page_size: int = 20,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_admin),
):
    filters = [Query.is_archived == archived]
    if project_id:
        filters.append(Query.project_id == uuid.UUID(project_id))
    if risk_level:
        filters.append(Query.risk_level == risk_level)
    if status:
        filters.append(Query.status == status)
    if requires_review is not None:
        filters.append(Query.requires_review == requires_review)

    count_stmt = select(func.count()).select_from(Query)
    if filters:
        count_stmt = count_stmt.where(and_(*filters))
    total = (await db.execute(count_stmt)).scalar_one()

    order_by = (
        (Query.archived_at.desc(), Query.created_at.desc())
        if archived
        else (Query.created_at.desc(),)
    )
    stmt = select(Query).order_by(*order_by)
    if filters:
        stmt = stmt.where(and_(*filters))

    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(stmt)
    rows = result.scalars().all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_brief(q) for q in rows],
    }


@router.get("/queries/{query_id}")
async def get_query(
    query_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_admin),
):
    result = await db.execute(select(Query).where(Query.id == uuid.UUID(query_id)))
    q = result.scalar_one_or_none()
    if not q:
        raise HTTPException(status_code=404, detail="记录不存在")
    return _serialize_full(q)


@router.delete("/queries/{query_id}")
async def delete_archived_query(
    query_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_admin),
):
    try:
        query_uuid = uuid.UUID(query_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="无效记录 ID") from None

    result = await db.execute(select(Query).where(Query.id == query_uuid))
    q = result.scalar_one_or_none()
    if not q:
        raise HTTPException(status_code=404, detail="记录不存在")
    if not q.is_archived:
        raise HTTPException(status_code=400, detail="请先归档会话后再删除")

    _delete_query_attachments(q)
    await db.delete(q)
    await db.commit()
    return {"ok": True}


class NoteCreate(BaseModel):
    content: str


@router.post("/queries/{query_id}/notes")
async def add_note(
    query_id: str,
    body: NoteCreate,
    db: AsyncSession = Depends(get_db),
    admin=Depends(get_current_admin),
):
    result = await db.execute(select(Query).where(Query.id == uuid.UUID(query_id)))
    q = result.scalar_one_or_none()
    if not q:
        raise HTTPException(status_code=404, detail="记录不存在")
    notes = list(q.human_notes or [])
    notes.append({
        "author": admin["sub"],
        "content": body.content,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    q.human_notes = notes
    await db.commit()
    return {"ok": True, "notes": notes}


class StatusUpdate(BaseModel):
    status: str  # reviewed / dismissed


@router.put("/queries/{query_id}/status")
async def update_status(
    query_id: str,
    body: StatusUpdate,
    db: AsyncSession = Depends(get_db),
    admin=Depends(get_current_admin),
):
    if body.status not in ("reviewed", "dismissed", "pending"):
        raise HTTPException(status_code=400, detail="无效状态")
    result = await db.execute(select(Query).where(Query.id == uuid.UUID(query_id)))
    q = result.scalar_one_or_none()
    if not q:
        raise HTTPException(status_code=404, detail="记录不存在")
    q.status = body.status
    q.reviewed_by = admin["sub"]
    q.reviewed_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True}


def _serialize_brief(q: Query) -> dict:
    return {
        "id": str(q.id),
        "project_id": str(q.project_id),
        "input_summary": (q.input_text or "")[:50],
        "risk_level": q.risk_level,
        "risk_score": q.risk_score,
        "keyword_triggered": q.keyword_triggered,
        "triggered_keywords": q.triggered_keywords or [],
        "requires_review": q.requires_review,
        "status": q.status,
        "is_archived": q.is_archived,
        "archived_at": q.archived_at.isoformat() if q.archived_at else None,
        "created_at": q.created_at.isoformat(),
    }


def _serialize_full(q: Query) -> dict:
    return {
        **_serialize_brief(q),
        "input_text": q.input_text,
        "file_paths": q.file_paths or [],
        "ai_response": q.ai_response,
        "human_notes": q.human_notes or [],
        "reviewed_by": q.reviewed_by,
        "reviewed_at": q.reviewed_at.isoformat() if q.reviewed_at else None,
    }
