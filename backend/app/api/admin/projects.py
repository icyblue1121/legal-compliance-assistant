import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timezone

from app.db import get_db
from app.core.security import get_current_admin, require_super_admin
from app.models.project import Project

router = APIRouter(tags=["admin-projects"])


class ProjectCreate(BaseModel):
    name: str
    description: Optional[str] = None
    risk_threshold: int = 75
    risk_keywords: Optional[list[str]] = None
    alert_emails: Optional[list[str]] = None


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    risk_threshold: Optional[int] = None
    risk_keywords: Optional[list[str]] = None
    alert_emails: Optional[list[str]] = None


@router.get("/projects")
async def list_projects(
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_admin),
):
    result = await db.execute(select(Project).where(Project.is_archived == False))
    projects = result.scalars().all()
    return [_serialize(p) for p in projects]


@router.post("/projects")
async def create_project(
    body: ProjectCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    p = Project(**body.model_dump())
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return _serialize(p)


@router.put("/projects/{project_id}")
async def update_project(
    project_id: str,
    body: ProjectUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(select(Project).where(Project.id == uuid.UUID(project_id)))
    p = result.scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    p.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(p)
    return _serialize(p)


@router.delete("/projects/{project_id}")
async def archive_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(select(Project).where(Project.id == uuid.UUID(project_id)))
    p = result.scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    p.is_archived = True
    await db.commit()
    return {"ok": True}


def _serialize(p: Project) -> dict:
    return {
        "id": str(p.id),
        "name": p.name,
        "description": p.description,
        "risk_threshold": p.risk_threshold,
        "risk_keywords": p.risk_keywords or [],
        "alert_emails": p.alert_emails or [],
        "is_archived": p.is_archived,
        "created_at": p.created_at.isoformat(),
    }
