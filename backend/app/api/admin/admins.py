from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db import get_db
from app.core.security import require_super_admin, hash_password
from app.models.admin import Admin

router = APIRouter(tags=["admin-accounts"])


@router.get("/admins")
async def list_admins(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(select(Admin))
    admins = result.scalars().all()
    return [_serialize(a) for a in admins]


class AdminCreate(BaseModel):
    username: str
    password: str
    role: str = "reviewer"


@router.post("/admins")
async def create_admin(
    body: AdminCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    if body.role not in ("super_admin", "reviewer"):
        raise HTTPException(status_code=400, detail="无效角色")
    a = Admin(username=body.username, password_hash=hash_password(body.password), role=body.role)
    db.add(a)
    await db.commit()
    await db.refresh(a)
    return _serialize(a)


class AdminUpdate(BaseModel):
    password: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None


@router.put("/admins/{admin_id}")
async def update_admin(
    admin_id: int,
    body: AdminUpdate,
    db: AsyncSession = Depends(get_db),
    admin=Depends(require_super_admin),
):
    result = await db.execute(select(Admin).where(Admin.id == admin_id))
    a = result.scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="账号不存在")
    token_id = admin.get("id")
    if token_id is not None and int(admin_id) == int(token_id) and body.is_active is False:
        raise HTTPException(status_code=400, detail="不可停用当前登录账号")
    if body.password:
        a.password_hash = hash_password(body.password)
    if body.role:
        if body.role not in ("super_admin", "reviewer"):
            raise HTTPException(status_code=400, detail="无效角色")
        a.role = body.role
    if body.is_active is not None:
        a.is_active = body.is_active
    await db.commit()
    return _serialize(a)




@router.delete("/admins/{admin_id}")
async def delete_admin(
    admin_id: int,
    db: AsyncSession = Depends(get_db),
    admin=Depends(require_super_admin),
):
    token_id = admin.get("id")
    if token_id is not None and int(admin_id) == int(token_id):
        raise HTTPException(status_code=400, detail="不可删除当前登录账号")
    result = await db.execute(select(Admin).where(Admin.id == admin_id))
    a = result.scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="账号不存在")
    if a.role == "super_admin":
        cnt = await db.execute(select(Admin).where(Admin.role == "super_admin"))
        super_admins = cnt.scalars().all()
        if len(super_admins) <= 1:
            raise HTTPException(status_code=400, detail="不可删除最后一个超级管理员")
    await db.delete(a)
    await db.commit()
    return {"ok": True}

def _serialize(a: Admin) -> dict:
    return {
        "id": a.id,
        "username": a.username,
        "role": a.role,
        "is_active": a.is_active,
        "last_login_at": a.last_login_at.isoformat() if a.last_login_at else None,
        "created_at": a.created_at.isoformat(),
    }
