"""告警服务：邮件通知"""
from __future__ import annotations

import html

from app.core.config_service import get_config

# 未配置 PUBLIC_ADMIN_BASE_URL 时的兜底（本地 Vite 默认端口，生产务必配置真实域名）
_DEFAULT_ADMIN_BASE = "http://127.0.0.1:5173"


def build_admin_record_url(public_admin_base_url: str | None, query_id: str) -> str:
    """生成后台单条审核记录链接，形如 {base}/admin/records/{query_id}。"""
    base = (public_admin_base_url or "").strip().rstrip("/")
    if not base:
        base = _DEFAULT_ADMIN_BASE.rstrip("/")
    return f"{base}/admin/records/{query_id}"


def _parse_global_emails(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts: list[str] = []
    for token in raw.replace(";", ",").replace("\n", ",").split(","):
        t = token.strip()
        if t:
            parts.append(t)
    return parts


def merge_alert_recipients(project_emails: list[str] | None, global_raw: str | None) -> list[str]:
    """合并项目级与全局告警收件人，按邮箱小写去重，保留首次出现的大小写形式。"""
    merged: list[str] = []
    seen: set[str] = set()
    for e in (project_emails or []) + _parse_global_emails(global_raw):
        key = e.strip().lower()
        if key and key not in seen:
            seen.add(key)
            merged.append(e.strip())
    return merged


async def send_high_risk_alert(
    project_name: str,
    query_id: str,
    input_summary: str,
    risk_score: int,
    project_recipient_emails: list[str],
):
    """后台任务：独立数据库会话，避免复用请求生命周期中的 AsyncSession。"""
    from app.db import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        alert_enabled = (await get_config(db, "ALERT_ENABLED") or "false").lower()
        if alert_enabled != "true":
            return

        global_raw = await get_config(db, "GLOBAL_ALERT_EMAILS")
        recipient_emails = merge_alert_recipients(project_recipient_emails, global_raw)
        if not recipient_emails:
            return

        smtp_host = await get_config(db, "SMTP_HOST")
        smtp_port = int(await get_config(db, "SMTP_PORT") or 465)
        smtp_user = await get_config(db, "SMTP_USERNAME")
        smtp_pass = await get_config(db, "SMTP_PASSWORD")
        from_email = await get_config(db, "SMTP_FROM_EMAIL") or smtp_user

        if not smtp_host or not smtp_user:
            return

        public_base = await get_config(db, "PUBLIC_ADMIN_BASE_URL")
        detail_url = build_admin_record_url(public_base, query_id)

        subject = f"[合规审核] 高风险内容告警 - {project_name}"
        plain_summary = input_summary[:200]
        body_plain = f"""检测到高风险内容，请及时处理。

项目：{project_name}
风险评分：{risk_score}/100
内容摘要：{plain_summary}

查看详情（后台记录）：{detail_url}
"""
        safe_project = html.escape(project_name)
        safe_summary = html.escape(plain_summary)
        safe_url_href = html.escape(detail_url, quote=True)
        safe_url_text = html.escape(detail_url, quote=True)
        body_html = f"""<html><body>
<p>检测到<strong>高风险</strong>内容，请及时处理。</p>
<ul>
<li>项目：{safe_project}</li>
<li>风险评分：{risk_score}/100</li>
<li>内容摘要：{safe_summary}</li>
</ul>
<p><a href="{safe_url_href}">查看详情</a></p>
<p style="color:#666;font-size:12px">若链接无法点击，请复制：{safe_url_text}</p>
</body></html>"""
        try:
            import aiosmtplib
            from email.message import EmailMessage
            msg = EmailMessage()
            msg["From"] = from_email
            msg["To"] = ", ".join(recipient_emails)
            msg["Subject"] = subject
            msg.set_content(body_plain)
            msg.add_alternative(body_html, subtype="html")
            await aiosmtplib.send(
                msg,
                hostname=smtp_host,
                port=smtp_port,
                username=smtp_user,
                password=smtp_pass,
                use_tls=(smtp_port == 465),
            )
        except Exception as e:
            # 告警失败不影响主流程
            print(f"[alert] 邮件发送失败: {e}")
