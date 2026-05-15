"""
测试环境：默认使用 PostgreSQL（与生产 ORM 类型一致：UUID/ARRAY/JSONB）。

本地一键测试库示例：
  docker run -d --rm --name lca-test-pg -p 54332:5432 \
    -e POSTGRES_USER=compliance -e POSTGRES_PASSWORD=test -e POSTGRES_DB=compliance_test \
    postgres:16-alpine

  export TEST_DATABASE_URL=postgresql://compliance:test@127.0.0.1:54332/compliance_test
  cd backend && pip install -r requirements.txt -r requirements-dev.txt && pytest -q

说明：当前 models 使用 PostgreSQL 专有类型（如 ARRAY），无法在 SQLite 上 create_all。
"""
from __future__ import annotations

import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# 必须在 import app 之前设置（db engine 在 import 时绑定 URL）
os.environ.setdefault(
    "SECRET_KEY",
    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
)
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://compliance:test@127.0.0.1:54332/compliance_test",
)

from app.main import app  # noqa: E402
from app.db import engine, AsyncSessionLocal, Base  # noqa: E402
from app.models.admin import Admin  # noqa: E402
from app.core.security import hash_password  # noqa: E402


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="session", autouse=True)
def verify_database():
    """仅做 TCP 探测，避免 asyncio.run 与 pytest-asyncio 的事件循环冲突污染全局 engine。"""
    from urllib.parse import urlparse
    import socket

    raw = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    u = urlparse(raw.replace("postgresql+asyncpg://", "postgresql://"))
    db_name = (u.path or "").strip("/")
    if "test" not in db_name.lower() and os.environ.get("ALLOW_NON_TEST_DATABASE") != "1":
        pytest.fail(
            "拒绝在非测试数据库上运行会重置 schema 的测试；"
            "请将 TEST_DATABASE_URL 指向名称包含 test 的数据库，"
            "或显式设置 ALLOW_NON_TEST_DATABASE=1。"
        )
    host = u.hostname or "127.0.0.1"
    port = u.port or 5432
    try:
        with socket.create_connection((host, port), timeout=3):
            pass
    except OSError:
        pytest.skip(
            "无法连接数据库。请启动 PostgreSQL 并设置 TEST_DATABASE_URL，参见 tests/conftest.py 顶部说明。"
        )


@pytest.fixture(autouse=True)
async def reset_schema():
    """每个用例独立 schema（drop+create），避免状态串扰。

    使用 DROP SCHEMA CASCADE 避免 asyncpg + run_sync(drop_all) 的并发冲突。
    """
    await engine.dispose()
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync_conn: Base.metadata.create_all(sync_conn, checkfirst=False)
        )
    yield


async def _create_admin(
    session: AsyncSession,
    *,
    username: str,
    password: str,
    role: str = "super_admin",
    is_active: bool = True,
) -> Admin:
    a = Admin(
        username=username,
        password_hash=hash_password(password),
        role=role,
        is_active=is_active,
    )
    session.add(a)
    await session.commit()
    await session.refresh(a)
    return a


@pytest.fixture
async def http() -> AsyncClient:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
async def super_token(http: AsyncClient) -> str:
    async with AsyncSessionLocal() as db:
        await _create_admin(db, username="root", password="rootpass", role="super_admin")
    r = await http.post(
        "/api/admin/login",
        json={"username": "root", "password": "rootpass"},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture
async def super_headers(super_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {super_token}"}


@pytest.fixture
async def reviewer_token(http: AsyncClient, super_headers: dict[str, str]) -> str:
    r = await http.post(
        "/api/admin/admins",
        headers=super_headers,
        json={"username": "rev1", "password": "revpass", "role": "reviewer"},
    )
    assert r.status_code == 200, r.text
    r2 = await http.post(
        "/api/admin/login",
        json={"username": "rev1", "password": "revpass"},
    )
    assert r2.status_code == 200, r2.text
    return r2.json()["access_token"]
