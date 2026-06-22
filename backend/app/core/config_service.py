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
    "LLM_PROVIDER": {
        "secret": False,
        "default": "openai",
        "label": "LLM 服务商",
        "help": "生成审核结论时使用的大模型服务商标识；当前代码按 openai/anthropic 兼容接口处理。",
    },
    "LLM_API_KEY": {
        "secret": True,
        "default": "",
        "label": "LLM API Key",
        "help": "调用大模型的密钥。已设置时页面会脱敏展示，留空保存不会覆盖旧值。",
    },
    "LLM_API_BASE_URL": {
        "secret": False,
        "default": "",
        "label": "LLM API 地址",
        "help": "大模型兼容接口根地址；留空时使用 SDK 默认地址。可填写到 /v1 或具体兼容路径。",
    },
    "LLM_MODEL": {
        "secret": False,
        "default": "claude-3-5-sonnet-20241022",
        "label": "LLM 模型",
        "help": "用于生成合规审核结论的模型名称。模型需要支持你要审核的文本/图片能力。",
    },
    "LLM_MAX_TOKENS": {
        "secret": False,
        "default": "2048",
        "label": "LLM 最大输出 Token",
        "help": "限制单次审核回答的最大输出长度；值越大，结论越完整，但成本和耗时可能增加。",
    },
    "LLM_TEMPERATURE": {
        "secret": False,
        "default": "0.3",
        "label": "LLM 温度",
        "help": "控制回答随机性。合规审核建议保持较低值，如 0.1-0.3，以获得更稳定结论。",
    },
    "EMBEDDING_PROVIDER": {
        "secret": False,
        "default": "openai",
        "label": "Embedding 服务商",
        "help": "知识库向量化使用的 embedding 服务商标识。",
    },
    "EMBEDDING_API_KEY": {
        "secret": True,
        "default": "",
        "label": "Embedding API Key",
        "help": "生成知识库向量和检索向量的密钥。通常可与 LLM API Key 相同，也可独立配置。",
    },
    "EMBEDDING_API_BASE_URL": {
        "secret": False,
        "default": "",
        "label": "Embedding API 地址",
        "help": "Embedding 兼容接口根地址；留空时使用 SDK 默认地址。",
    },
    "EMBEDDING_MODEL": {
        "secret": False,
        "default": "text-embedding-3-small",
        "label": "Embedding 模型",
        "help": "用于知识库切片向量化和检索的模型。更强模型通常召回更准，但成本更高。",
    },
    "RAG_TOP_K": {
        "secret": False,
        "default": "5",
        "label": "知识库召回数量",
        "help": "每次审核从知识库取回的最相关片段数量。过小可能漏规则，过大可能稀释重点。",
    },
    "RAG_CHUNK_SIZE": {
        "secret": False,
        "default": "800",
        "label": "固定切片长度",
        "help": "选择“固定长度切片”时，每个片段的目标字符数。",
    },
    "RAG_CHUNK_OVERLAP": {
        "secret": False,
        "default": "100",
        "label": "固定切片重叠长度",
        "help": "选择“固定长度切片”时，相邻片段重复保留的字符数，用于减少上下文断裂。",
    },
    "RAG_SEMANTIC_THRESHOLD": {
        "secret": False,
        "default": "0.78",
        "label": "语义切片相似度阈值",
        "help": "选择“语义切片”时，相邻句子相似度低于该值会倾向切开。值越高，越容易切得更碎。",
    },
    "RAG_SEMANTIC_MIN_CHARS": {
        "secret": False,
        "default": "300",
        "label": "语义切片最小长度",
        "help": "语义/Markdown 切片生成新片段前希望已有的最小字符数，避免片段过短。",
    },
    "RAG_SEMANTIC_MAX_CHARS": {
        "secret": False,
        "default": "1200",
        "label": "语义切片最大长度",
        "help": "语义/Markdown 切片的目标最大字符数，超过后会倾向切开以控制检索上下文大小。",
    },
    "RAG_SEMANTIC_OVERLAP_SENTENCES": {
        "secret": False,
        "default": "1",
        "label": "语义切片重叠句数",
        "help": "语义切片时，相邻片段保留的上一片末尾句子数，用于承接上下文。",
    },
    "SMTP_HOST": {
        "secret": False,
        "default": "",
        "label": "SMTP 主机",
        "help": "发送审核告警邮件使用的 SMTP 服务器地址。",
    },
    "SMTP_PORT": {
        "secret": False,
        "default": "465",
        "label": "SMTP 端口",
        "help": "SMTP 服务端口。常见 SSL 端口为 465，STARTTLS 常见端口为 587。",
    },
    "SMTP_USERNAME": {
        "secret": False,
        "default": "",
        "label": "SMTP 用户名",
        "help": "登录 SMTP 服务使用的账号，通常是邮箱地址或服务商提供的用户名。",
    },
    "SMTP_PASSWORD": {
        "secret": True,
        "default": "",
        "label": "SMTP 密码",
        "help": "登录 SMTP 服务使用的密码或授权码。已设置时留空保存不会覆盖旧值。",
    },
    "SMTP_FROM_EMAIL": {
        "secret": False,
        "default": "",
        "label": "发件邮箱",
        "help": "告警邮件显示的发件人邮箱，需要符合 SMTP 服务商要求。",
    },
    "ALERT_ENABLED": {
        "secret": False,
        "default": "false",
        "label": "启用邮件告警",
        "help": "开启后，达到风险阈值的审核记录会触发邮件告警。",
    },
    "GLOBAL_ALERT_EMAILS": {
        "secret": False,
        "default": "",
        "label": "全局告警收件人",
        "help": "所有项目共用的告警邮箱，多个地址可用逗号或分号分隔。",
    },
    # 管理端对外可访问的根 URL（用于告警邮件中的「查看详情」链接），勿尾斜杠。未配置时告警模块回退 localhost。
    "PUBLIC_ADMIN_BASE_URL": {
        "secret": False,
        "default": "",
        "label": "管理端外部地址",
        "help": "告警邮件中“查看详情”链接使用的管理端根地址；留空时回退到本地地址。",
    },
    "DEFAULT_RISK_THRESHOLD": {
        "secret": False,
        "default": "75",
        "label": "默认风险阈值",
        "help": "新建项目时使用的默认风险分数阈值。达到或超过该分数会标记为需复核。",
    },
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
