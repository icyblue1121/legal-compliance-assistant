from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import get_db
from app.core.security import get_current_admin, require_super_admin
from app.models.global_keyword import GlobalKeyword

router = APIRouter(tags=["admin-keywords"])


@router.get("/keywords")
async def list_keywords(
    category: Optional[str] = Query(None, description="按分类筛选"),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_admin),
):
    q = select(GlobalKeyword).order_by(GlobalKeyword.category, GlobalKeyword.keyword)
    if category:
        q = q.where(GlobalKeyword.category == category)
    result = await db.execute(q)
    return [{"id": kw.id, "keyword": kw.keyword, "category": kw.category} for kw in result.scalars().all()]


class KeywordCreate(BaseModel):
    keyword: str
    category: Optional[str] = None


@router.post("/keywords")
async def create_keyword(
    body: KeywordCreate,
    db: AsyncSession = Depends(get_db),
    admin=Depends(require_super_admin),
):
    kw = GlobalKeyword(keyword=body.keyword, category=body.category, created_by=admin["sub"])
    db.add(kw)
    await db.commit()
    await db.refresh(kw)
    return {"id": kw.id, "keyword": kw.keyword, "category": kw.category}


@router.delete("/keywords/{keyword_id}")
async def delete_keyword(
    keyword_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(select(GlobalKeyword).where(GlobalKeyword.id == keyword_id))
    kw = result.scalar_one_or_none()
    if not kw:
        raise HTTPException(status_code=404, detail="关键词不存在")
    await db.delete(kw)
    await db.commit()
    return {"ok": True}


class KeywordUpdate(BaseModel):
    keyword: Optional[str] = None
    category: Optional[str] = None


@router.put("/keywords/{keyword_id}")
async def update_keyword(
    keyword_id: int,
    body: KeywordUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_super_admin),
):
    result = await db.execute(select(GlobalKeyword).where(GlobalKeyword.id == keyword_id))
    kw = result.scalar_one_or_none()
    if not kw:
        raise HTTPException(status_code=404, detail="关键词不存在")
    data = body.model_dump(exclude_none=True)
    if not data:
        return {"id": kw.id, "keyword": kw.keyword, "category": kw.category}
    for k, v in data.items():
        setattr(kw, k, v)
    try:
        await db.commit()
        await db.refresh(kw)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=400, detail="关键词已存在或违反唯一约束")
    return {"id": kw.id, "keyword": kw.keyword, "category": kw.category}


class KeywordBatchItem(BaseModel):
    keyword: str
    category: Optional[str] = None


class KeywordBatchCreate(BaseModel):
    items: list[KeywordBatchItem]


@router.post("/keywords/batch")
async def create_keywords_batch(
    body: KeywordBatchCreate,
    db: AsyncSession = Depends(get_db),
    admin=Depends(require_super_admin),
):
    """批量导入：逐条插入，已存在的关键词跳过。"""
    created = 0
    skipped = 0
    errors: list[str] = []
    for item in body.items:
        raw = (item.keyword or "").strip()
        if not raw:
            skipped += 1
            continue
        dup = await db.execute(select(GlobalKeyword).where(GlobalKeyword.keyword == raw))
        if dup.scalar_one_or_none():
            skipped += 1
            errors.append(f"已存在: {raw}")
            continue
        db.add(GlobalKeyword(keyword=raw, category=item.category, created_by=admin["sub"]))
        created += 1
    await db.commit()
    return {"ok": True, "created": created, "skipped": skipped, "errors": errors[:20]}
