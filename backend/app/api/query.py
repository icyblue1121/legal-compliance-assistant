"""前台核心审核接口（无需鉴权）"""
import os
import uuid
import base64
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config_service import get_config
from app.db import get_db
from app.models.project import Project
from app.models.query import Query
from app.services import llm, knowledge, risk, alert, webpage, webpage_screenshot

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "/app/uploads")
ALLOWED_TYPES = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/msword": "doc",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.ms-excel": "xls",
    "text/markdown": "md",
    "text/plain": "txt",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

router = APIRouter(tags=["query"])


def _webpage_audit_images(webpage_result: webpage.WebpageText | None) -> list[webpage.WebpageAuditImage]:
    if not webpage_result:
        return []
    images = list(webpage_result.audit_images or ())
    if not images and webpage_result.audit_image:
        images.append(webpage_result.audit_image)
    return images


@router.get("/projects")
async def list_projects(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Project.id, Project.name).where(Project.is_archived == False)
    )
    rows = result.all()
    return [{"id": str(r.id), "name": r.name} for r in rows]


@router.post("/query")
async def submit_query(
    background_tasks: BackgroundTasks,
    project_id: str = Form(...),
    text: Optional[str] = Form(None),
    url: Optional[str] = Form(None),
    files: list[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db),
):
    # 验证项目存在
    proj_result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id), Project.is_archived == False)
    )
    project = proj_result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    text = (text or "").strip()
    url = (url or "").strip()
    if text and url:
        raise HTTPException(status_code=400, detail="待审核文本与网页网址请二选一填写")
    if not text and not url and not files:
        raise HTTPException(status_code=400, detail="请提供文字内容、网页网址或上传文件")

    # 处理上传文件：图片会全部进入多模态审核；文档解析文字加入 prompt
    saved_paths = []
    input_text_parts = [text] if text else []
    uploaded_image_descriptions: list[str] = []
    image_file_count = 0
    image_reviews: list[dict] = []
    image_inputs: list[dict[str, str]] = []

    for upload in files[:5]:  # 最多5个
        content_type = upload.content_type or ""
        if content_type not in ALLOWED_TYPES:
            raise HTTPException(status_code=400, detail=f"不支持的文件类型: {upload.filename}")

        content = await upload.read()
        if len(content) > 20 * 1024 * 1024:
            raise HTTPException(status_code=400, detail=f"文件过大（最大20MB）: {upload.filename}")

        # 保存文件
        save_dir = Path(UPLOAD_DIR) / project_id
        save_dir.mkdir(parents=True, exist_ok=True)
        file_id = str(uuid.uuid4())
        suffix = Path(upload.filename or "").suffix or f".{ALLOWED_TYPES[content_type]}"
        save_path = save_dir / f"{file_id}{suffix}"
        with open(save_path, "wb") as f:
            f.write(content)
        saved_paths.append(str(save_path))

        if content_type in IMAGE_TYPES:
            image_file_count += 1
            uploaded_image_descriptions.append(
                f"- {upload.filename or save_path.name}（{content_type}）"
            )
            image_inputs.append(
                {
                    "base64": base64.b64encode(content).decode(),
                    "media_type": content_type,
                }
            )
            image_reviews.append(
                {
                    "source": "upload",
                    "filename": upload.filename or save_path.name,
                    "path": str(save_path),
                    "media_type": content_type,
                    "selected_for_review": True,
                    "review_status": "selected",
                    "note": "已作为本次 AI 视觉审核图片",
                }
            )
        else:
            # 文档：解析文字加入 prompt
            from app.services.file_parser import parse_file
            try:
                parsed = parse_file(str(save_path))
                input_text_parts.append(f"【文件：{upload.filename}】\n{parsed[:3000]}")
            except Exception as e:
                input_text_parts.append(f"【文件：{upload.filename} 解析失败: {e}】")

    if uploaded_image_descriptions:
        input_text_parts.append(
            "\n".join(
                [
                    "【上传图片附件】",
                    *uploaded_image_descriptions,
                    "",
                    "请先识别图片中的可见文字、活动规则、价格、功效、排序等宣传信息，"
                    "再结合图片整体视觉进行合规审核；若图片中几乎没有文字，也请审核画面中的宣传元素与风险暗示。",
                ]
            )
        )

    warnings: list[str] = []
    if image_file_count > 1:
        warnings.append(
            f"已上传 {image_file_count} 张图片：系统将尝试对全部图片进行 AI 视觉审核。"
        )

    webpage_result = None
    webpage_audit_images: list[webpage.WebpageAuditImage] = []
    if url:
        try:
            webpage_result = await webpage.fetch_webpage_text(url)
        except webpage.WebpageFetchError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception:
            raise HTTPException(status_code=400, detail="网页内容抓取失败，请稍后重试或粘贴页面文字提交")

        # Preserve the exact URL the user submitted (including #/ fragments and
        # path) as the primary record; show the fetched/redirected URL only when
        # it actually differs. The raw input must never be silently rewritten.
        webpage_parts = [f"【提交网址】{url}"]
        if webpage_result.url and webpage_result.url != url:
            webpage_parts.append(f"【实际抓取地址】{webpage_result.url}")
        if webpage_result.title:
            webpage_parts.append(f"【网页标题】{webpage_result.title}")
        if webpage_result.description:
            webpage_parts.append(f"【网页描述】{webpage_result.description}")
        if webpage_result.text:
            webpage_parts.append(f"【网页可见文字】\n{webpage_result.text}")
        webpage_audit_images = _webpage_audit_images(webpage_result)
        webpage_visual_evidence_count = len(webpage_audit_images)
        if webpage_audit_images:
            image_lines = ["【网页审核图片】"]
            for index, audit_image in enumerate(webpage_audit_images, start=1):
                image_lines.extend(
                    [
                        f"- 图片{index}: {audit_image.url}",
                        f"  抓取依据：{audit_image.reason}",
                    ]
                )
                if audit_image.alt:
                    image_lines.append(f"  图片替代文字：{audit_image.alt}")
            image_lines.append(
                "说明：系统选择主视觉、宣传海报、Banner、轮播图或图像化文字候选，过滤按钮、图标和装饰图。"
            )
            webpage_parts.append(
                "\n".join(image_lines)
            )
            for index, audit_image in enumerate(webpage_audit_images, start=1):
                image_inputs.append(
                    {
                        "base64": base64.b64encode(audit_image.content).decode(),
                        "media_type": audit_image.media_type,
                    }
                )
                image_reviews.append(
                    {
                        "source": "webpage",
                        "evidence_type": "extracted_image",
                        "index": index,
                        "url": audit_image.url,
                        "media_type": audit_image.media_type,
                        "width": audit_image.width,
                        "height": audit_image.height,
                        "reason": audit_image.reason,
                        "selected_for_review": True,
                        "review_status": "selected",
                        "note": "已作为本次 AI 视觉审核图片",
                    }
                )
            if len(webpage_audit_images) > 1:
                warnings.append(
                    f"已抓取 {len(webpage_audit_images)} 张网页主视觉/轮播/海报图片：系统将尝试对全部图片进行 AI 视觉审核。"
                )
        screenshot_audit_config = await get_config(db, "WEBPAGE_SCREENSHOT_AUDIT")
        if webpage_screenshot.screenshot_audit_enabled(screenshot_audit_config):
            try:
                render_evidence = await webpage_screenshot.capture_webpage_render_evidence(webpage_result.url)
                screenshot_images = render_evidence.screenshots
            except Exception as exc:
                warnings.append(f"网页截图证据生成失败，已继续使用网页文字和候选图片审核：{exc}")
                screenshot_images = []
                render_evidence = None
            if render_evidence and render_evidence.rendered_text:
                webpage_parts.append(f"【网页渲染可见文字】\n{render_evidence.rendered_text}")
            if screenshot_images:
                webpage_visual_evidence_count += len(screenshot_images)
                screenshot_lines = ["【网页截图证据】"]
                screenshot_dir = Path(UPLOAD_DIR) / project_id / "screenshots"
                try:
                    screenshot_dir.mkdir(parents=True, exist_ok=True)
                except OSError:
                    screenshot_dir = None
                for index, screenshot in enumerate(screenshot_images, start=1):
                    # Build description with section info if available
                    desc = f"- 截图{index}: {screenshot.reason}"
                    if screenshot.section_name:
                        desc += f" | 栏目: {screenshot.section_name}"
                        if screenshot.risk_level:
                            desc += f" (风险等级: {screenshot.risk_level})"
                    screenshot_lines.append(desc)

                    image_inputs.append(
                        {
                            "base64": base64.b64encode(screenshot.content).decode(),
                            "media_type": screenshot.media_type,
                        }
                    )

                    # Build review record with section metadata
                    review_record = {
                        "source": "webpage",
                        "evidence_type": "screenshot",
                        "index": index,
                        "label": screenshot.label,
                        "url": screenshot.url,
                        "media_type": screenshot.media_type,
                        "width": screenshot.width,
                        "height": screenshot.height,
                        "reason": screenshot.reason,
                        "selected_for_review": True,
                        "review_status": "selected",
                        "note": "已作为本次 AI 视觉审核截图证据",
                    }
                    # Add section metadata if available
                    if screenshot.section_name:
                        review_record["section_name"] = screenshot.section_name
                    if screenshot.risk_level:
                        review_record["risk_level"] = screenshot.risk_level
                    if screenshot.risk_score is not None:
                        review_record["risk_score"] = screenshot.risk_score

                    # Persist the screenshot bytes so the captured frame can be
                    # reproduced in the review UI; otherwise they are only sent to
                    # the LLM transiently and lost.
                    if screenshot_dir is not None:
                        try:
                            shot_name = f"{uuid.uuid4().hex}.png"
                            with open(screenshot_dir / shot_name, "wb") as fh:
                                fh.write(screenshot.content)
                            saved_paths.append(str(screenshot_dir / shot_name))
                            review_record["download_name"] = shot_name
                        except OSError as exc:
                            warnings.append(f"截图证据持久化失败（不影响审核）：{exc}")

                    image_reviews.append(review_record)
                screenshot_lines.append(
                    "说明：截图用于补充页面真实排版、叠加文案、按钮诱导、免责声明位置与页面上下文。"
                )
                webpage_parts.append("\n".join(screenshot_lines))
        if webpage_visual_evidence_count:
            webpage_parts.append(
                "【网页视觉审核要求】请先逐张识别网页图片与截图中的可见文字、活动规则、价格、功效、排序、奖励、按钮引导和免责声明，"
                "再结合网页可见文字与整体版式进行合规审核。"
            )
        input_text_parts.append("\n".join(webpage_parts))

    full_input = "\n\n".join(input_text_parts)

    # RAG 检索：清单/基线类文件整份注入，其余文件走 top-k 检索（排除已整份注入的，避免重复）
    rag_chunks = []
    try:
        inject_chunks, inject_ids = await knowledge.get_full_inject_chunks(db, project_id)
        retrieved = await knowledge.search(
            db, project_id, full_input, exclude_file_ids=inject_ids
        )
        rag_chunks = inject_chunks + retrieved
    except Exception:
        pass
    rag_context = "\n\n".join(rag_chunks)

    # 关键词检测
    kw_triggered, triggered_kws = await risk.check_keywords(db, project_id, full_input)

    # LLM 审核（未配置 API Key 时服务内降级为启发式结果，不抛错）
    try:
        ai_response = await llm.call_llm(
            db,
            full_input,
            rag_context,
            rag_chunks=rag_chunks,
            triggered_keywords=triggered_kws or [],
            image_inputs=image_inputs,
        )
    except llm.LLMServiceError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if ai_response.get("degraded"):
        warnings.append(
            "当前未配置 LLM API Key，已使用关键词与规则引擎进行简化风险评估，结果仅供参考；"
            "配置后可获得完整 AI 审核与视觉解读。"
        )
    if ai_response.get("vision_fallback"):
        warnings.append(
            "当前配置的 AI 模型不支持图片视觉审核，已自动改为纯文本审核；上传图片已保存，请人工查看图片内容。"
        )
    if image_reviews:
        vision_processed = bool(image_inputs) and not ai_response.get("degraded") and not ai_response.get("vision_fallback")
        for item in image_reviews:
            if not item.get("selected_for_review"):
                continue
            item["review_status"] = "processed" if vision_processed else "not_processed"
            item["note"] = (
                "已送入 AI 视觉审核"
                if vision_processed
                else "已选中图片，但当前模型未进行 AI 视觉读取"
            )
        ai_response["image_reviews"] = image_reviews

    # 注入 RAG 来源
    if rag_chunks and not ai_response.get("rag_sources"):
        ai_response["rag_sources"] = [
            chunk.split("]\n")[0].replace("[来源：", "")
            for chunk in rag_chunks[:3]
        ]

    ai_score = ai_response.get("risk_score", 50)
    requires_review, risk_level = await risk.determine_risk(
        db, project_id, ai_score, kw_triggered
    )
    ai_response["risk_level"] = risk_level

    # 写入数据库
    query_record = Query(
        project_id=uuid.UUID(project_id),
        input_text=full_input[:2000],
        file_paths=saved_paths or None,
        ai_response=ai_response,
        risk_score=ai_score,
        risk_level=risk_level,
        keyword_triggered=kw_triggered,
        triggered_keywords=triggered_kws or None,
        requires_review=requires_review,
        status="pending" if requires_review else "reviewed",
    )
    db.add(query_record)
    await db.commit()
    await db.refresh(query_record)

    # 异步发送告警（不阻塞响应）
    if requires_review:
        background_tasks.add_task(
            alert.send_high_risk_alert,
            project.name, str(query_record.id),
            full_input[:100], ai_score,
            project.alert_emails or [],
        )

    _risk_code_map = {"高": "HIGH", "中": "MEDIUM", "低": "LOW"}
    _hit_clauses = []
    for v in ai_response.get("violations") or []:
        if isinstance(v, dict) and v.get("law_ref"):
            ref = str(v["law_ref"]).strip()
            if ref and ref not in _hit_clauses:
                _hit_clauses.append(ref)

    return {
        "query_id": str(query_record.id),
        **ai_response,
        "requires_review": requires_review,
        "keyword_triggered": kw_triggered,
        "triggered_keywords": triggered_kws or [],
        "risk_level_code": _risk_code_map.get(risk_level, risk_level),
        "hit_clauses": _hit_clauses,
        "source_url": webpage_result.url if webpage_result else None,
        "source_image_url": (
            webpage_audit_images[0].url
            if webpage_audit_images
            else None
        ),
        "source_image_urls": [image.url for image in webpage_audit_images],
        "warnings": warnings,
    }


@router.put("/queries/{query_id}/archive")
async def archive_query(
    query_id: str,
    db: AsyncSession = Depends(get_db),
):
    try:
        query_uuid = uuid.UUID(query_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="无效记录 ID") from None

    result = await db.execute(select(Query).where(Query.id == query_uuid))
    q = result.scalar_one_or_none()
    if not q:
        raise HTTPException(status_code=404, detail="记录不存在")

    if not q.is_archived:
        q.is_archived = True
        q.archived_at = datetime.now(timezone.utc)
        await db.commit()

    return {"ok": True, "id": str(q.id)}
