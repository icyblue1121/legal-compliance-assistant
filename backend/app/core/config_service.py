"""
配置服务：从数据库读取配置，优先级高于环境变量。
敏感字段（is_secret=True）存储时加密，读取时解密。
"""
import os
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.system_config import SystemConfig
from app.core.crypto import encrypt, decrypt

# 配置键定义及其是否为敏感字段
CONFIG_SCHEMA: dict[str, dict] = {
    "LLM_PROVIDER":        {"secret": False, "default": "openai"},
    "LLM_API_KEY":         {"secret": True,  "default": ""},
    "LLM_API_BASE_URL":    {"secret": False, "default": ""},
    "LLM_MODEL":           {"secret": False, "default": "claude-3-5-sonnet-20241022"},
    "LLM_MAX_TOKENS":      {"secret": False, "default": "2048"},
    "LLM_TEMPERATURE":     {"secret": False, "default": "0.3"},
    "EMBEDDING_PROVIDER":  {"secret": False, "default": "openai"},
    "EMBEDDING_API_KEY":   {"secret": True,  "default": ""},
    "EMBEDDING_API_BASE_URL": {"secret": False, "default": ""},
    "EMBEDDING_MODEL":     {"secret": False, "default": "text-embedding-3-small"},
    "RAG_TOP_K":           {"secret": False, "default": "5"},
    "RAG_CHUNK_MODE":      {"secret": False, "default": "semantic"},  # semantic | char
    "RAG_CHUNK_SIZE":      {"secret": False, "default": "800"},
    "RAG_CHUNK_OVERLAP":   {"secret": False, "default": "100"},
    "RAG_SEMANTIC_THRESHOLD": {"secret": False, "default": "0.78"},
    "RAG_SEMANTIC_MIN_CHARS": {"secret": False, "default": "300"},
    "RAG_SEMANTIC_MAX_CHARS": {"secret": False, "default": "1200"},
    "RAG_SEMANTIC_OVERLAP_SENTENCES": {"secret": False, "default": "1"},
    "SMTP_HOST":           {"secret": False, "default": ""},
    "SMTP_PORT":           {"secret": False, "default": "465"},
    "SMTP_USERNAME":       {"secret": False, "default": ""},
    "SMTP_PASSWORD":       {"secret": True,  "default": ""},
    "SMTP_FROM_EMAIL":     {"secret": False, "default": ""},
    "ALERT_ENABLED":       {"secret": False, "default": "false"},
    "GLOBAL_ALERT_EMAILS": {"secret": False, "default": ""},  # 逗号/分号分隔的全局告警收件人
    # 管理端对外可访问的根 URL（用于告警邮件中的「查看详情」链接），勿尾斜杠。未配置时告警模块回退 localhost。
    "PUBLIC_ADMIN_BASE_URL": {"secret": False, "default": ""},
    "DEFAULT_RISK_THRESHOLD": {"secret": False, "default": "75"},
    "WEBPAGE_SCREENSHOT_AUDIT": {
        "secret": False,
        "default": "false",
        "type": "boolean",
        "label": "网页栏目分段截图审核",
        "help": "开启后，网页审核会使用浏览器渲染页面，并按栏目分段补充截图证据。",
    },
}

SECRET_KEYS = {k for k, v in CONFIG_SCHEMA.items() if v["secret"]}


async def get_config(db: AsyncSession, key: str) -> Optional[str]:
    """读取配置：数据库 > 环境变量 > 默认值"""
    result = await db.execute(select(SystemConfig).where(SystemConfig.key == key))
    row = result.scalar_one_or_none()
    if row and row.value:
        return decrypt(row.value) if row.is_secret else row.value
    # 回退到环境变量
    return os.environ.get(key, CONFIG_SCHEMA.get(key, {}).get("default", ""))


async def get_all_configs(db: AsyncSession) -> dict[str, str]:
    """获取所有配置，用于后台展示（敏感字段脱敏）"""
    result = await db.execute(select(SystemConfig))
    db_configs = {row.key: row for row in result.scalars().all()}
    out = {}
    for key, schema in CONFIG_SCHEMA.items():
        row = db_configs.get(key)
        if row and row.value:
            raw = decrypt(row.value) if row.is_secret else row.value
        else:
            raw = os.environ.get(key, schema["default"])
        # 脱敏敏感字段
        if schema["secret"] and raw:
            out[key] = raw[:8] + "***" if len(raw) > 8 else "***"
        else:
            out[key] = raw
    return out


async def set_configs(db: AsyncSession, updates: dict[str, str], updated_by: str):
    """批量写入配置"""
    for key, value in updates.items():
        if key not in CONFIG_SCHEMA:
            continue

        is_secret = key in SECRET_KEYS
        value_str = "" if value is None else str(value)

        # 敏感字段保护：空值视为不更新；拦截脱敏占位符回写
        if is_secret and (not value_str.strip() or "***" in value_str):
            continue

        stored_value = encrypt(value_str) if is_secret else value_str
        result = await db.execute(select(SystemConfig).where(SystemConfig.key == key))
        row = result.scalar_one_or_none()
        if row:
            row.value = stored_value
            row.is_secret = is_secret
            row.updated_by = updated_by
        else:
            db.add(SystemConfig(
                key=key, value=stored_value,
                is_secret=is_secret, updated_by=updated_by,
            ))
    await db.commit()
