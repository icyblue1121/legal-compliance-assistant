from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.core.security import require_super_admin
from app.core.config_service import get_all_configs, set_configs, CONFIG_SCHEMA

router = APIRouter(tags=["admin-config"])


@router.get("/config")
async def get_config(
    db: AsyncSession = Depends(get_db),
    admin=Depends(require_super_admin),
):
    configs = await get_all_configs(db)
    return {"configs": configs, "schema": CONFIG_SCHEMA}


class ConfigUpdate(BaseModel):
    updates: dict[str, str]


@router.put("/config")
async def update_config(
    body: ConfigUpdate,
    db: AsyncSession = Depends(get_db),
    admin=Depends(require_super_admin),
):
    await set_configs(db, body.updates, updated_by=admin["sub"])
    return {"ok": True}
