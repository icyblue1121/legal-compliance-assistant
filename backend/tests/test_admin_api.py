from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

from app.db import AsyncSessionLocal
from app.models.project import Project
from app.models.query import Query
from app.models.knowledge_file import KnowledgeFile


@pytest.mark.asyncio
async def test_login_success_and_fail(http: AsyncClient, super_headers):
    # super_headers fixture 会创建 root 并登录；此处仅复用库中已存在的 root
    r = await http.post(
        "/api/admin/login", json={"username": "root", "password": "rootpass"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["role"] == "super_admin"
    assert "access_token" in body

    r2 = await http.post(
        "/api/admin/login", json={"username": "root", "password": "wrong"}
    )
    assert r2.status_code == 401


@pytest.mark.asyncio
async def test_projects_crud(http: AsyncClient, super_headers: dict[str, str]):
    name = f"tproj-{uuid.uuid4().hex[:8]}"
    r = await http.post(
        "/api/admin/projects",
        headers=super_headers,
        json={
            "name": name,
            "description": "d",
            "risk_threshold": 80,
            "risk_keywords": ["A", "B"],
            "alert_emails": ["a@example.com"],
        },
    )
    assert r.status_code == 200, r.text
    proj = r.json()
    pid = proj["id"]
    assert proj["name"] == name
    assert proj["risk_threshold"] == 80
    assert proj["risk_keywords"] == ["A", "B"]

    r2 = await http.put(
        f"/api/admin/projects/{pid}",
        headers=super_headers,
        json={"description": "d2", "risk_threshold": 70},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["description"] == "d2"
    assert r2.json()["risk_threshold"] == 70

    r3 = await http.delete(f"/api/admin/projects/{pid}", headers=super_headers)
    assert r3.status_code == 200, r3.text
    assert r3.json() == {"ok": True}

    listed = await http.get("/api/admin/projects", headers=super_headers)
    assert listed.status_code == 200
    ids = {p["id"] for p in listed.json()}
    assert pid not in ids


@pytest.mark.asyncio
async def test_projects_forbidden_for_reviewer(
    http: AsyncClient, reviewer_token: str
):
    h = {"Authorization": f"Bearer {reviewer_token}"}
    r = await http.post(
        "/api/admin/projects",
        headers=h,
        json={"name": "x", "risk_threshold": 75},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_knowledge_upload_accepts_md_txt_and_waits_for_manual_index(
    http: AsyncClient,
    super_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    async def fail_if_indexed(file_id: str) -> None:
        raise AssertionError("upload should not start indexing automatically")

    monkeypatch.setattr("app.api.admin.knowledge.index_file_task", fail_if_indexed)
    monkeypatch.setattr("app.api.admin.knowledge.UPLOAD_DIR", str(tmp_path))

    async with AsyncSessionLocal() as db:
        project = Project(name=f"kb-proj-{uuid.uuid4().hex[:8]}")
        db.add(project)
        await db.commit()
        await db.refresh(project)
        project_id = str(project.id)

    files = [
        ("files", ("rules.md", b"# Rules\n\n## One\ncontent", "text/markdown")),
        ("files", ("notes.txt", b"plain text rules", "text/plain")),
    ]
    r = await http.post(
        f"/api/admin/knowledge/{project_id}/upload",
        headers=super_headers,
        files=files,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert [item["status"] for item in body] == ["pending", "pending"]

    listed = await http.get(f"/api/admin/knowledge/{project_id}", headers=super_headers)
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert {row["file_type"] for row in rows} == {"md", "txt"}
    assert {row["status"] for row in rows} == {"pending"}
    assert {row["chunk_count"] for row in rows} == {0}


@pytest.mark.asyncio
async def test_knowledge_reindex_stores_file_chunk_mode(
    http: AsyncClient, super_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
):
    indexed_ids: list[str] = []

    async def fake_index(file_id: str) -> None:
        indexed_ids.append(file_id)

    monkeypatch.setattr("app.api.admin.knowledge.index_file_task", fake_index)

    async with AsyncSessionLocal() as db:
        project = Project(name=f"kb-proj-{uuid.uuid4().hex[:8]}")
        db.add(project)
        await db.commit()
        await db.refresh(project)
        kf = KnowledgeFile(
            project_id=project.id,
            filename="checklist.md",
            file_type="md",
            file_size=10,
            storage_path="/tmp/checklist.md",
            status="pending",
        )
        db.add(kf)
        await db.commit()
        await db.refresh(kf)
        project_id = str(project.id)
        file_id = str(kf.id)

    r = await http.post(
        f"/api/admin/knowledge/{project_id}/reindex/{file_id}",
        headers=super_headers,
        json={
            "chunk_mode": "markdown",
            "chunk_params": {
                "min_chars": 200,
                "max_chars": 900,
                "chunk_size": 700,
                "chunk_overlap": 80,
                "semantic_threshold": 0.72,
                "overlap_sentences": 2,
            },
        },
    )
    assert r.status_code == 200, r.text
    assert indexed_ids == [file_id]

    async with AsyncSessionLocal() as db:
        refreshed = await db.get(KnowledgeFile, uuid.UUID(file_id))
        assert refreshed.chunk_mode == "markdown"
        assert refreshed.chunk_params == {
            "min_chars": 200,
            "max_chars": 900,
            "chunk_size": 700,
            "chunk_overlap": 80,
            "semantic_threshold": 0.72,
            "overlap_sentences": 2,
        }
        assert refreshed.status == "pending"


@pytest.mark.asyncio
async def test_config_schema_hides_global_chunk_strategy(
    http: AsyncClient, super_headers: dict[str, str]
):
    r = await http.get("/api/admin/config", headers=super_headers)
    assert r.status_code == 200, r.text
    schema = r.json()["schema"]
    assert "RAG_CHUNK_MODE" not in schema
    assert "RAG_SEMANTIC_THRESHOLD" in schema


@pytest.mark.asyncio
async def test_keywords_crud_and_batch(http: AsyncClient, super_headers: dict[str, str]):
    r = await http.post(
        "/api/admin/keywords",
        headers=super_headers,
        json={"keyword": "kw-single", "category": "敏感词"},
    )
    assert r.status_code == 200, r.text
    kid = r.json()["id"]

    r2 = await http.put(
        f"/api/admin/keywords/{kid}",
        headers=super_headers,
        json={"keyword": "kw-single-2", "category": "极限词"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["keyword"] == "kw-single-2"

    batch = await http.post(
        "/api/admin/keywords/batch",
        headers=super_headers,
        json={
            "items": [
                {"keyword": "  dup ", "category": "c1"},
                {"keyword": "new-batch-1", "category": "c1"},
                {"keyword": "kw-single-2"},
                {"keyword": ""},
            ]
        },
    )
    assert batch.status_code == 200, batch.text
    b = batch.json()
    assert b["ok"] is True
    assert b["created"] >= 1
    assert b["skipped"] >= 1

    r3 = await http.delete(f"/api/admin/keywords/{kid}", headers=super_headers)
    assert r3.status_code == 200, r3.text


@pytest.mark.asyncio
async def test_admins_create_update_reset_delete_rules(
    http: AsyncClient, super_headers: dict[str, str]
):
    r = await http.post(
        "/api/admin/admins",
        headers=super_headers,
        json={"username": "u2", "password": "p2", "role": "reviewer"},
    )
    assert r.status_code == 200, r.text
    uid = r.json()["id"]

    r_pw = await http.put(
        f"/api/admin/admins/{uid}",
        headers=super_headers,
        json={"password": "p3"},
    )
    assert r_pw.status_code == 200, r_pw.text

    login_new = await http.post(
        "/api/admin/login", json={"username": "u2", "password": "p3"}
    )
    assert login_new.status_code == 200

    r_role = await http.put(
        f"/api/admin/admins/{uid}",
        headers=super_headers,
        json={"role": "super_admin"},
    )
    assert r_role.status_code == 200
    assert r_role.json()["role"] == "super_admin"

    me = await http.get("/api/admin/admins", headers=super_headers)
    assert me.status_code == 200
    root = next(a for a in me.json() if a["username"] == "root")

    # 不可停用当前登录账号（root）
    r_self_deact = await http.put(
        f"/api/admin/admins/{root['id']}",
        headers=super_headers,
        json={"is_active": False},
    )
    assert r_self_deact.status_code == 400

    # 不可删除当前登录账号
    r_self_del = await http.delete(
        f"/api/admin/admins/{root['id']}", headers=super_headers
    )
    assert r_self_del.status_code == 400

    # 有两个 super 时可删除另一个
    r_del_other = await http.delete(f"/api/admin/admins/{uid}", headers=super_headers)
    assert r_del_other.status_code == 200


@pytest.mark.asyncio
async def test_cannot_delete_last_super_admin(
    http: AsyncClient, super_headers: dict[str, str]
):
    me = await http.get("/api/admin/admins", headers=super_headers)
    root = next(a for a in me.json() if a["username"] == "root")
    r = await http.delete(
        f"/api/admin/admins/{root['id']}", headers=super_headers
    )
    assert r.status_code == 400
    detail = r.json().get("detail", "")
    # 仅一名超级管理员且尝试删除自己时，优先命中「不可删除当前登录账号」
    assert "不可删除" in detail


@pytest.mark.asyncio
async def test_query_archive_flow_and_permanent_delete(
    http: AsyncClient, super_headers: dict[str, str]
):
    async with AsyncSessionLocal() as db:
        project = Project(name=f"archive-proj-{uuid.uuid4().hex[:8]}")
        db.add(project)
        await db.commit()
        await db.refresh(project)

        query = Query(
            project_id=project.id,
            input_text="待归档审核内容",
            ai_response={"summary": "ok"},
            risk_score=20,
            risk_level="低",
            keyword_triggered=False,
            requires_review=False,
            status="reviewed",
        )
        db.add(query)
        await db.commit()
        await db.refresh(query)
        query_id = str(query.id)

    active = await http.get("/api/admin/queries", headers=super_headers)
    assert active.status_code == 200, active.text
    assert active.json()["total"] == 1

    archived = await http.put(f"/api/queries/{query_id}/archive")
    assert archived.status_code == 200, archived.text

    active_after_archive = await http.get("/api/admin/queries", headers=super_headers)
    assert active_after_archive.status_code == 200
    assert active_after_archive.json()["total"] == 0

    archived_list = await http.get(
        "/api/admin/queries",
        headers=super_headers,
        params={"archived": True},
    )
    assert archived_list.status_code == 200, archived_list.text
    body = archived_list.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == query_id
    assert body["items"][0]["is_archived"] is True
    assert body["items"][0]["archived_at"]

    deleted = await http.delete(f"/api/admin/queries/{query_id}", headers=super_headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"ok": True}

    archived_after_delete = await http.get(
        "/api/admin/queries",
        headers=super_headers,
        params={"archived": True},
    )
    assert archived_after_delete.status_code == 200
    assert archived_after_delete.json()["total"] == 0
