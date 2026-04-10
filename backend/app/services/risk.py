"""风险评判引擎：关键词过滤 + AI 评分双重判断"""
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.global_keyword import GlobalKeyword
from app.models.project import Project
from app.core.config_service import get_config


async def check_keywords(
    db: AsyncSession, project_id: str, text: str
) -> tuple[bool, list[str]]:
    """返回 (是否命中, 命中的关键词列表)"""
    # 全局关键词
    result = await db.execute(select(GlobalKeyword))
    global_kws = [row.keyword for row in result.scalars().all()]

    # 项目级关键词
    proj_result = await db.execute(
        select(Project.risk_keywords).where(Project.id == project_id)
    )
    row = proj_result.scalar_one_or_none()
    project_kws = row or []

    all_keywords = set(global_kws + list(project_kws))
    triggered = [kw for kw in all_keywords if kw and kw in text]
    return bool(triggered), triggered


async def determine_risk(
    db: AsyncSession,
    project_id: str,
    ai_score: int,
    keyword_triggered: bool,
) -> tuple[bool, str]:
    """
    返回 (requires_review, risk_level)
    risk_level: 高/中/低
    """
    # 项目阈值
    proj_result = await db.execute(
        select(Project.risk_threshold).where(Project.id == project_id)
    )
    threshold = proj_result.scalar_one_or_none()
    if threshold is None:
        threshold = int(await get_config(db, "DEFAULT_RISK_THRESHOLD") or 75)

    requires_review = ai_score >= threshold or keyword_triggered

    if ai_score >= threshold or keyword_triggered:
        risk_level = "高"
    elif ai_score >= 50:
        risk_level = "中"
    else:
        risk_level = "低"

    return requires_review, risk_level
