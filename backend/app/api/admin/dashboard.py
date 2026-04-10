from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from datetime import datetime, timedelta, timezone

from app.db import get_db
from app.core.security import get_current_admin
from app.models.project import Project
from app.models.query import Query
from app.models.knowledge_file import KnowledgeFile

router = APIRouter(tags=["admin-dashboard"])


@router.get("/dashboard")
async def get_dashboard(
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_admin),
):
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=6)

    # 全局指标
    total_queries = await db.scalar(select(func.count()).select_from(Query))
    total_today = await db.scalar(
        select(func.count()).select_from(Query).where(Query.created_at >= today_start)
    )
    total_pending = await db.scalar(
        select(func.count()).select_from(Query).where(
            Query.requires_review == True, Query.status == "pending"
        )
    )
    high_risk_total = await db.scalar(
        select(func.count()).select_from(Query).where(Query.risk_level == "高")
    )
    high_risk_today = await db.scalar(
        select(func.count()).select_from(Query).where(
            Query.created_at >= today_start,
            Query.risk_level == "高",
        )
    )

    # 近7日趋势
    trend_data = []
    for i in range(6, -1, -1):
        day_start = today_start - timedelta(days=i)
        day_end = day_start + timedelta(days=1)
        cnt = await db.scalar(
            select(func.count()).select_from(Query).where(
                Query.created_at >= day_start, Query.created_at < day_end
            )
        )
        trend_data.append({"date": day_start.strftime("%m-%d"), "count": cnt or 0})

    # 按项目汇总
    projects_result = await db.execute(
        select(Project).where(Project.is_archived == False)
    )
    projects = projects_result.scalars().all()
    project_cards = []
    for p in projects:
        p_today = await db.scalar(
            select(func.count()).select_from(Query).where(
                Query.project_id == p.id, Query.created_at >= today_start
            )
        )
        p_pending = await db.scalar(
            select(func.count()).select_from(Query).where(
                Query.project_id == p.id,
                Query.requires_review == True,
                Query.status == "pending",
            )
        )
        kf_total = await db.scalar(
            select(func.count()).select_from(KnowledgeFile).where(KnowledgeFile.project_id == p.id)
        )
        kf_indexed = await db.scalar(
            select(func.count()).select_from(KnowledgeFile).where(
                KnowledgeFile.project_id == p.id, KnowledgeFile.status == "indexed"
            )
        )
        # 近7日项目趋势
        p_trend = []
        for i in range(6, -1, -1):
            day_start = today_start - timedelta(days=i)
            day_end = day_start + timedelta(days=1)
            cnt = await db.scalar(
                select(func.count()).select_from(Query).where(
                    Query.project_id == p.id,
                    Query.created_at >= day_start,
                    Query.created_at < day_end,
                )
            )
            p_trend.append(cnt or 0)

        project_cards.append({
            "id": str(p.id),
            "name": p.name,
            "description": p.description,
            "today_count": p_today or 0,
            "pending_count": p_pending or 0,
            "knowledge_indexed": kf_indexed or 0,
            "knowledge_total": kf_total or 0,
            "trend": p_trend,
        })

    return {
        "total_queries": total_queries or 0,
        "total_today": total_today or 0,
        "total_pending": total_pending or 0,
        "high_risk_total": high_risk_total or 0,
        "high_risk_today": high_risk_today or 0,
        "trend": trend_data,
        "projects": project_cards,
    }
