"""
多 Provider LLM 服务。
支持 openai / anthropic / azure_openai / custom（兼容 OpenAI API 的自定义端点）。
未配置 LLM_API_KEY 时走启发式降级，返回与 LLM 相同 JSON 结构，避免接口 500。
"""
import json
from typing import Optional, TypedDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config_service import get_config

SYSTEM_PROMPT = """你是一位专业的广告合规与游戏运营法律专家，精通《广告法》《网络安全法》《互联网信息服务管理办法》及各大平台审核规则。

你的任务是对用户提交的内容进行合规审核，并输出严格的 JSON 格式结果。

【审核依据】
若【相关规则和案例参考】中包含审核清单/基线（如「必须有的内容」「需要规避的内容」），你必须把它当作权威清单，逐项核对，不得凭印象跳过任何一项：
1. 强制项（"必须有的内容"）：逐条核对待审核内容中该项是否真实存在。**缺失即为违规**，作为一条 violation 输出，severity 标为「强制项缺失」。常见强制项包括但不限于：ICP/公安备案、运营主体信息、版号/审批文号/ISBN、健康游戏忠告、适龄提示标识、防沉迷/家长监护、用户协议/隐私政策/儿童个人信息、付费与概率公示等。
2. 禁止项（"需要规避的内容"）：核对待审核内容是否命中。命中即为违规，severity 标为「禁止项命中」。
3. 不要因为页面"看起来干净/没有明显违法文案"就判定通过——强制项缺失同样是必须命中的问题。

【风险评分标准（0-100）】
- 任一「强制项缺失」或「禁止项命中」：risk_score ≥ 80，risk_level 为「高」。
- 仅存在表述不规范等可优化问题：40-69，risk_level「中」。
- 清单各强制项齐备且无禁止项命中：0-39，risk_level「低」。

**必须严格按照以下 JSON Schema 输出，不得添加任何额外文字：**
{
  "risk_score": <integer 0-100>,
  "risk_level": "<高|中|低>",
  "violations": [
    {
      "description": "<违规描述，含页面位置/证据>",
      "law_ref": "<法条或清单项引用，如《广告法》第9条第3款，或「基线-必须有的内容-适龄提示」>",
      "severity": "<强制项缺失|禁止项命中|高|中|低>"
    }
  ],
  "passed_items": ["<已逐项核对确认齐备的强制项，如「ICP备案：沪ICP备2022033446号」>"],
  "suggestions": ["<整改建议1>", "<整改建议2>"],
  "rag_sources": ["<参考文件名1>"],
  "summary": "<一句话总结>"
}

passed_items 用于回填 Baseline「已通过项」，列出你核对后确认已满足的强制项；没有则给空数组。
summary 必须便于作为历史对话标题：用 15-30 个中文字符说明本次审核对象（具体活动、页面、网站、附件或文案主题）和最关键风险/结论；如果输入包含网页标题、URL 域名、活动名称、产品名或平台名，优先写入 summary。
"""

# 启发式规则：(子串, severity, law_ref, description) — 按序匹配，同一子串只计一次
_HEURISTIC_RULES: list[tuple[str, str, str, str]] = [
    ("百分之百", "高", "《广告法》第二十八条", "含确定性夸大表述，需核实依据，否则可能构成虚假或引人误解的宣传"),
    ("100%", "高", "《广告法》第十一条", "使用数据、统计引用等需标明出处，并确保真实、准确"),
    ("全国第一", "高", "《广告法》第九条第（三）项", "排序类、最高级用语风险高，通常需禁止或提供充分证明"),
    ("全球第一", "高", "《广告法》第九条第（三）项", "排序类、最高级用语风险高"),
    ("史上最低", "高", "《广告法》第九条第（三）项", "绝对化/夸张价格表述，易被认定为误导"),
    ("根治", "高", "《广告法》第十七条", "医疗功效类承诺用语风险极高（如涉及疾病治疗暗示）"),
    ("治愈", "高", "《广告法》第十七条", "疗效承诺类表述在广告中通常受限，需特别谨慎"),
    ("无效退款", "中", "平台审核规则/《广告法》", "效果承诺+退款捆绑表述易引发投诉与审核拦截"),
    ("最好", "中", "《广告法》第九条第（三）项", "可能构成「最佳」类绝对化用语"),
    ("最佳", "中", "《广告法》第九条第（三）项", "可能构成绝对化用语"),
    ("第一", "中", "《广告法》第九条第（三）项", "排序/首位表述需有事实依据，否则风险较高"),
    ("唯一", "中", "《广告法》第九条第（三）项", "独占性表述需可验证，否则易被认定为虚假宣传"),
    ("顶级", "中", "《广告法》第九条第（三）项", "夸张等级用语，常见于绝对化表述风险"),
    ("极致", "中", "《广告法》第九条", "夸张宣传用语，建议弱化或补充限定条件"),
    ("限时", "低", "《广告法》", "促销时限表述需真实，避免虚构「即将结束」等紧迫营销"),
]

_VISION_UNSUPPORTED_MARKERS = (
    "unknown variant `image_url`",
    "expected `text`",
    "image_url",
    "does not support image",
    "doesn't support image",
    "vision",
    "multimodal",
)


class LLMServiceError(RuntimeError):
    """Raised when the configured LLM service cannot complete a text audit."""


class ImageInput(TypedDict):
    base64: str
    media_type: str


def _looks_like_vision_unsupported(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _VISION_UNSUPPORTED_MARKERS)


def _rag_sources_from_chunks(rag_chunks: list[str]) -> list[str]:
    sources: list[str] = []
    for chunk in rag_chunks[:8]:
        if chunk.startswith("[来源：") and "]\n" in chunk:
            src = chunk.split("]\n", 1)[0].replace("[来源：", "").strip()
            if src and src not in sources:
                sources.append(src)
    return sources[:3]


def _heuristic_compliance_result(
    user_content: str,
    *,
    rag_chunks: list[str],
    triggered_keywords: list[str],
    has_image: bool,
) -> dict:
    """无 LLM 时的降级审核结果，字段与 LLM JSON 输出对齐。"""
    text = user_content or ""
    violations: list[dict] = []
    seen_desc: set[str] = set()

    base_score = 28
    score = base_score

    for kw in triggered_keywords:
        if not kw:
            continue
        desc = f"命中项目/全局敏感关键词：「{kw}」"
        if desc not in seen_desc:
            seen_desc.add(desc)
            violations.append(
                {
                    "description": desc,
                    "law_ref": "项目风控关键词",
                    "severity": "高",
                }
            )
            score += 22

    def _subsumed_by_longer(needle: str, matched: set[str]) -> bool:
        return any(needle in m and needle != m for m in matched)

    matched_needles: set[str] = set()
    for needle, severity, law_ref, desc in _HEURISTIC_RULES:
        if needle not in text or needle in matched_needles:
            continue
        if _subsumed_by_longer(needle, matched_needles):
            continue
        matched_needles.add(needle)
        if desc not in seen_desc:
            seen_desc.add(desc)
            violations.append(
                {
                    "description": desc,
                    "law_ref": law_ref,
                    "severity": severity,
                }
            )
        bump = 14 if severity == "高" else 10 if severity == "中" else 6
        score += bump

    if has_image:
        img_desc = "已上传图片：当前未配置 LLM，无法进行 AI 视觉解读，请人工查看图片内容。"
        if img_desc not in seen_desc:
            violations.append(
                {
                    "description": img_desc,
                    "law_ref": "审核说明",
                    "severity": "中",
                }
            )
        score += 12

    score = max(0, min(100, score))

    if score >= 70:
        level = "高"
    elif score >= 45:
        level = "中"
    else:
        level = "低"

    suggestions: list[str] = [
        "当前为无 LLM 的简化规则评估，结果仅供参考；配置 LLM API Key 后可获得更完整的法条分析与改写建议。",
    ]
    if triggered_keywords:
        suggestions.append("建议针对命中关键词逐条替换为可验证、非绝对化的表述，并保留支持材料。")
    if matched_needles:
        suggestions.append("如出现「第一/最佳」等用语，建议改为可验证的事实描述或增加限定范围与依据。")
    if has_image:
        suggestions.append("请人工核对图片中的文字、Logo、对比图及功效暗示是否与文案一致。")

    rag_sources = _rag_sources_from_chunks(rag_chunks)
    summary = (
        f"启发式评估完成（风险分 {score}，级别「{level}」），"
        f"命中规则 {len(matched_needles)} 条、关键词 {len(triggered_keywords)} 个。"
    )

    return {
        "degraded": True,
        "risk_score": score,
        "risk_level": level,
        "violations": violations,
        "passed_items": [],
        "suggestions": suggestions,
        "rag_sources": rag_sources,
        "summary": summary,
    }


async def call_llm(
    db: AsyncSession,
    user_content: str,
    rag_context: str = "",
    image_base64: Optional[str] = None,
    image_media_type: str = "image/jpeg",
    rag_chunks: Optional[list[str]] = None,
    triggered_keywords: Optional[list[str]] = None,
    image_inputs: Optional[list[ImageInput]] = None,
) -> dict:
    triggered_keywords = list(triggered_keywords or [])
    rag_chunks = list(rag_chunks or [])
    normalized_images = _normalize_image_inputs(image_inputs, image_base64, image_media_type)

    api_key = (await get_config(db, "LLM_API_KEY") or "").strip()
    if not api_key:
        return _heuristic_compliance_result(
            user_content,
            rag_chunks=rag_chunks,
            triggered_keywords=triggered_keywords,
            has_image=bool(normalized_images),
        )

    provider = (await get_config(db, "LLM_PROVIDER") or "openai").lower()
    base_url = await get_config(db, "LLM_API_BASE_URL") or None
    model = await get_config(db, "LLM_MODEL") or "claude-3-5-sonnet-20241022"
    max_tokens = int(await get_config(db, "LLM_MAX_TOKENS") or 2048)
    temperature = float(await get_config(db, "LLM_TEMPERATURE") or 0.3)

    full_prompt = user_content
    if rag_context:
        full_prompt = f"【相关规则和案例参考】\n{rag_context}\n\n【待审核内容】\n{user_content}"

    async def _call_provider(image_payloads: list[ImageInput]) -> dict:
        if provider == "anthropic":
            return await _call_anthropic(
                api_key, base_url, model, max_tokens, temperature, full_prompt, image_payloads
            )
        # openai / azure_openai / custom 均走 openai SDK
        return await _call_openai(
            api_key, base_url, model, max_tokens, temperature, full_prompt, image_payloads
        )

    try:
        return await _call_provider(normalized_images)
    except Exception as exc:
        if normalized_images and _looks_like_vision_unsupported(exc):
            try:
                result = await _call_provider([])
            except Exception as retry_exc:
                raise LLMServiceError("AI 审核服务调用失败，请检查模型配置或稍后重试") from retry_exc
            result["vision_fallback"] = True
            return result
        raise LLMServiceError("AI 审核服务调用失败，请检查模型配置或稍后重试") from exc


def _normalize_image_inputs(
    image_inputs: Optional[list[ImageInput]],
    image_base64: Optional[str],
    image_media_type: str,
) -> list[ImageInput]:
    normalized: list[ImageInput] = []
    for item in image_inputs or []:
        data = (item.get("base64") or "").strip()
        if not data:
            continue
        normalized.append(
            {
                "base64": data,
                "media_type": item.get("media_type") or "image/jpeg",
            }
        )
    if not normalized and image_base64:
        normalized.append({"base64": image_base64, "media_type": image_media_type})
    return normalized


async def _call_anthropic(api_key, base_url, model, max_tokens, temperature, prompt, image_payloads):
    import anthropic
    client = anthropic.AsyncAnthropic(api_key=api_key, base_url=base_url or None)
    content: list = []
    for image in image_payloads:
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": image["media_type"],
                "data": image["base64"],
            },
        })
    content.append({"type": "text", "text": prompt})
    msg = await client.messages.create(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": content}],
    )
    return _parse_json(_extract_anthropic_text(msg.content))


def _extract_anthropic_text(content_blocks) -> str:
    for block in content_blocks or []:
        block_type = getattr(block, "type", None)
        text = getattr(block, "text", None)
        if block_type == "text" and text:
            return text
    for block in content_blocks or []:
        text = getattr(block, "text", None)
        if text:
            return text
    return ""


async def _call_openai(api_key, base_url, model, max_tokens, temperature, prompt, image_payloads):
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=api_key, base_url=base_url or None)
    messages_content: list = []
    for image in image_payloads:
        messages_content.append({
            "type": "image_url",
            "image_url": {"url": f"data:{image['media_type']};base64,{image['base64']}"},
        })
    messages_content.append({"type": "text", "text": prompt})
    resp = await client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": messages_content},
        ],
    )
    return _parse_json(resp.choices[0].message.content)


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:-1])
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {
            "risk_score": 50,
            "risk_level": "中",
            "violations": [],
            "passed_items": [],
            "suggestions": ["AI 回复解析失败，请人工复核"],
            "rag_sources": [],
            "summary": "解析失败",
            "raw": text,
        }
