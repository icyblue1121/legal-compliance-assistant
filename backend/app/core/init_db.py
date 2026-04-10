"""首次启动时创建初始超级管理员账号"""
import asyncio
import os
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db import AsyncSessionLocal
from app.models.admin import Admin
from app.core.security import hash_password


async def create_initial_admin():
    username = os.environ.get("ADMIN_USERNAME", "admin")
    password = os.environ.get("ADMIN_PASSWORD", "changeme")
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Admin).where(Admin.username == username))
        if result.scalar_one_or_none():
            print(f"[init_db] 管理员账号 '{username}' 已存在，跳过创建")
            return
        admin = Admin(
            username=username,
            password_hash=hash_password(password),
            role="super_admin",
        )
        db.add(admin)
        await db.commit()
        print(f"[init_db] 初始管理员账号 '{username}' 创建成功")


if __name__ == "__main__":
    asyncio.run(create_initial_admin())
