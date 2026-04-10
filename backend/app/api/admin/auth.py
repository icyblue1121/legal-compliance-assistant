from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timezone

from app.db import get_db
from app.models.admin import Admin
from app.core.security import verify_password, create_access_token

router = APIRouter(tags=["admin-auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login")
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Admin).where(Admin.username == body.username, Admin.is_active == True)
    )
    admin = result.scalar_one_or_none()
    if not admin or not verify_password(body.password, admin.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    admin.last_login_at = datetime.now(timezone.utc)
    await db.commit()

    token = create_access_token({"sub": admin.username, "role": admin.role, "id": admin.id})
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": admin.role,
        "username": admin.username,
        "id": admin.id,
    }
