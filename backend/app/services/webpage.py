"""Fetch public web pages and extract text for compliance review."""
from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Iterable
from urllib.parse import urljoin, urlparse, urlunparse

import httpx


MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 1_000_000
MAX_TEXT_CHARS = 20_000
MAX_IMAGE_BYTES = 5_000_000
DEFAULT_MAX_AUDIT_IMAGES = 5
USER_AGENT = "LegalComplianceAssistant/1.0"
LOCALHOST_NAMES = {"localhost", "127.0.0.1", "::1"}
SUPPORTED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

POSITIVE_IMAGE_TERMS = {
    "ad",
    "advert",
    "banner",
    "campaign",
    "carousel",
    "copy",
    "cover",
    "feature",
    "features",
    "gallery",
    "headline",
    "hero",
    "kv",
    "marketing",
    "poster",
    "promo",
    "showcase",
    "slide",
    "slideshow",
    "slogan",
    "swiper",
    "text",
    "top",
    "visual",
    "主视觉",
    "广告",
    "特色",
    "横幅",
    "海报",
    "活动",
    "焦点",
    "首屏",
    "宣传",
    "文字",
    "文案",
    "标语",
}
NEGATIVE_IMAGE_TERMS = {
    "app-store",
    "arrow",
    "avatar",
    "badge",
    "btn",
    "button",
    "close",
    "decor",
    "decoration",
    "divider",
    "download",
    "dot",
    "footer",
    "header",
    "icon",
    "line",
    "loading",
    "logo",
    "menu",
    "nav",
    "ornament",
    "placeholder",
    "play",
    "qr",
    "qrcode",
    "search",
    "shadow",
    "shape",
    "spinner",
    "sprite",
    "ui",
    "按钮",
    "图标",
    "导航",
    "装饰",
}
FEATURE_SECTION_TERMS = {"feature", "features", "gallery", "showcase", "特色", "游戏特色"}
CAROUSEL_IMAGE_TERMS = {"carousel", "slide", "slideshow", "swiper", "轮播"}
IMAGE_URL_ATTRS = ("src", "data-src", "data-original", "data-lazy-src", "data-url")
SRCSET_ATTRS = ("srcset", "data-srcset")
BACKGROUND_URL_RE = re.compile(r"url\((['\"]?)(.*?)\1\)", re.IGNORECASE)
VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


class WebpageFetchError(ValueError):
    """Raised when a web page cannot be safely fetched or parsed."""


@dataclass(frozen=True)
class WebpageAuditImage:
    url: str
    media_type: str
    content: bytes
    reason: str
    alt: str = ""
    width: int | None = None
    height: int | None = None
    score: int = 0


@dataclass(frozen=True)
class WebpageText:
    url: str
    title: str
    description: str
    text: str
    audit_image: WebpageAuditImage | None = None
    audit_images: tuple[WebpageAuditImage, ...] = ()


@dataclass(frozen=True)
class _ImageCandidate:
    url: str
    source: str
    index: int
    context: str
    alt: str = ""
    width: int | None = None
    height: int | None = None
    score: int = 0
    reason: str = ""


def _node_context(attr_map: dict[str, str]) -> str:
    values = [
        attr_map.get("id", ""),
        attr_map.get("class", ""),
        attr_map.get("title", ""),
        attr_map.get("aria-label", ""),
        attr_map.get("role", ""),
        "aria-hidden" if attr_map.get("aria-hidden", "").lower() == "true" else "",
    ]
    return " ".join(value for value in values if value).lower()


class _VisibleTextParser(HTMLParser):
    _SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "canvas"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.description = ""
        self.text_parts: list[str] = []
        self.image_candidates: list[_ImageCandidate] = []
        self._node_index = 0
        self._context_stack: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        self._node_index += 1
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if tag not in VOID_TAGS:
            self._context_stack.append((tag, _node_context(attr_map)))
        if tag == "title":
            self._in_title = True
        if tag == "meta":
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            if name == "description" or prop == "og:description":
                self.description = attr_map.get("content", "").strip()
            if name in {"twitter:image", "twitter:image:src"} or prop in {"og:image", "og:image:url"}:
                self._add_image_candidate(attr_map.get("content", ""), attr_map, "metadata")
        if tag in {"img", "source"}:
            for attr in IMAGE_URL_ATTRS:
                self._add_image_candidate(attr_map.get(attr, ""), attr_map, tag)
            for attr in SRCSET_ATTRS:
                self._add_image_candidate(_best_srcset_url(attr_map.get(attr, "")), attr_map, tag)
        if "style" in attr_map:
            for match in BACKGROUND_URL_RE.finditer(attr_map["style"]):
                self._add_image_candidate(match.group(2), attr_map, "background")

    def _add_image_candidate(self, raw_url: str, attr_map: dict[str, str], source: str) -> None:
        url = (raw_url or "").strip()
        if not url or url.startswith(("data:", "blob:", "cid:")):
            return
        context_values = [
            self._ancestor_context(),
            attr_map.get("id", ""),
            attr_map.get("class", ""),
            attr_map.get("alt", ""),
            attr_map.get("title", ""),
            attr_map.get("aria-label", ""),
            attr_map.get("role", ""),
            "aria-hidden" if attr_map.get("aria-hidden", "").lower() == "true" else "",
            url,
        ]
        candidate = _ImageCandidate(
            url=url,
            source=source,
            index=self._node_index,
            context=" ".join(v for v in context_values if v).lower(),
            alt=attr_map.get("alt", "").strip(),
            width=_parse_dimension(attr_map.get("width", "")),
            height=_parse_dimension(attr_map.get("height", "")),
        )
        self.image_candidates.append(candidate)

    def _ancestor_context(self) -> str:
        return " ".join(value for _, value in self._context_stack[-8:] if value)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self._SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
            return
        if tag == "title":
            self._in_title = False
        self._pop_context(tag)

    def _pop_context(self, tag: str) -> None:
        for index in range(len(self._context_stack) - 1, -1, -1):
            if self._context_stack[index][0] == tag:
                del self._context_stack[index:]
                return

    def handle_data(self, data: str) -> None:
        value = " ".join(data.split())
        if not value:
            return
        if self._in_title:
            self.title_parts.append(value)
        if self._skip_depth:
            return
        self.text_parts.append(value)


def _normalize_url(raw_url: str) -> str:
    value = (raw_url or "").strip()
    if not value:
        raise WebpageFetchError("请输入网页网址")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"}:
        raise WebpageFetchError("仅支持 http 或 https 网页")
    if not parsed.hostname:
        raise WebpageFetchError("网址格式无效")
    return value


def _is_public_ip(ip: str) -> bool:
    try:
        address = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    return not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def _resolve_host(hostname: str, port: int | None) -> Iterable[str]:
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    return {info[4][0] for info in infos}


def _allow_private_fetch() -> bool:
    return os.environ.get("ALLOW_PRIVATE_WEBPAGE_FETCH", "").strip().lower() in {"1", "true", "yes", "on"}


def _rewrite_localhost_url(url: str) -> str:
    replacement_host = os.environ.get("WEBPAGE_LOCALHOST_HOST", "").strip()
    if not replacement_host:
        return url

    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()
    if hostname not in LOCALHOST_NAMES:
        return url

    netloc = replacement_host
    if parsed.port:
        netloc = f"{replacement_host}:{parsed.port}"
    if parsed.username:
        auth = parsed.username
        if parsed.password:
            auth = f"{auth}:{parsed.password}"
        netloc = f"{auth}@{netloc}"
    return urlunparse(parsed._replace(netloc=netloc))


async def _ensure_public_url(url: str) -> str:
    normalized = _normalize_url(url)
    if _allow_private_fetch():
        return _rewrite_localhost_url(normalized)

    parsed = urlparse(normalized)
    try:
        ips = await asyncio.to_thread(_resolve_host, parsed.hostname or "", parsed.port)
    except socket.gaierror as exc:
        raise WebpageFetchError("无法解析该网址域名") from exc
    if not ips or any(not _is_public_ip(ip) for ip in ips):
        raise WebpageFetchError("出于安全原因，不允许抓取内网、本机或保留地址")
    return normalized


async def _fetch_bytes(url: str) -> tuple[str, str, bytes]:
    current = await _ensure_public_url(url)
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1"}

    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            async with client.stream("GET", current, headers=headers) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise WebpageFetchError("网页跳转缺少目标地址")
                    current = await _ensure_public_url(urljoin(current, location))
                    continue
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").lower()
                if content_type and not (
                    "text/html" in content_type
                    or "text/plain" in content_type
                    or "application/xhtml+xml" in content_type
                ):
                    raise WebpageFetchError("该网址不是可审核的文本网页")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise WebpageFetchError("网页内容过大，请粘贴核心文案后提交")
                return current, content_type, bytes(body)

    raise WebpageFetchError("网页跳转次数过多")


def _decode_response(body: bytes, content_type: str) -> str:
    encoding = "utf-8"
    for part in content_type.split(";"):
        part = part.strip()
        if part.lower().startswith("charset="):
            encoding = part.split("=", 1)[1].strip() or encoding
            break
    return body.decode(encoding, errors="replace")


def _compact_text(parts: list[str]) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    for part in parts:
        line = " ".join(part.split())
        if not line or line in seen:
            continue
        seen.add(line)
        lines.append(line)
        if sum(len(x) for x in lines) >= MAX_TEXT_CHARS:
            break
    return "\n".join(lines)[:MAX_TEXT_CHARS].strip()


def _parse_dimension(value: str) -> int | None:
    value = (value or "").strip().lower().replace("px", "")
    if not value or "%" in value:
        return None
    try:
        parsed = int(float(value))
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _best_srcset_url(srcset: str) -> str:
    best_url = ""
    best_weight = -1.0
    for item in (srcset or "").split(","):
        parts = item.strip().split()
        if not parts:
            continue
        url = parts[0]
        weight = 1.0
        if len(parts) > 1:
            descriptor = parts[1].lower()
            try:
                if descriptor.endswith("w"):
                    weight = float(descriptor[:-1])
                elif descriptor.endswith("x"):
                    weight = float(descriptor[:-1]) * 1000
            except ValueError:
                weight = 1.0
        if weight > best_weight:
            best_url = url
            best_weight = weight
    return best_url


def _has_any_term(text: str, terms: set[str]) -> bool:
    for term in terms:
        if any("\u4e00" <= char <= "\u9fff" for char in term):
            if term in text:
                return True
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text):
            return True
    return False


def _score_image_candidate(candidate: _ImageCandidate, page_url: str) -> _ImageCandidate | None:
    absolute_url = urljoin(page_url, candidate.url)
    parsed = urlparse(absolute_url)
    path = parsed.path.lower()
    if path.endswith((".svg", ".gif", ".ico")):
        return None

    context = candidate.context
    positive = _has_any_term(context, POSITIVE_IMAGE_TERMS)
    negative = _has_any_term(context, NEGATIVE_IMAGE_TERMS)
    hidden_or_presentational = "aria-hidden" in context or "presentation" in context
    if hidden_or_presentational:
        return None

    score = 0
    reasons: list[str] = []
    if candidate.source == "metadata":
        score += 50
        reasons.append("社交分享主图")
    elif candidate.source == "background":
        score += 10
        reasons.append("背景图候选")

    if candidate.index <= 8:
        score += 20
        reasons.append("靠近页面首屏")
    elif candidate.index <= 25:
        score += 10

    if positive:
        score += 45
        reasons.append("命中主视觉/宣传/图像化文字语义")
    if _has_any_term(context, FEATURE_SECTION_TERMS):
        score += 25
        reasons.append("位于游戏特色/图集模块")
    if _has_any_term(context, CAROUSEL_IMAGE_TERMS):
        score += 15
        reasons.append("位于轮播组件")
    if negative:
        score -= 45
        reasons.append("疑似按钮、图标或装饰图")

    if candidate.alt:
        score += 8

    if candidate.width and candidate.height:
        width = candidate.width
        height = candidate.height
        area = width * height
        ratio = width / height if height else 0
        if width < 100 or height < 60 or area < 12_000:
            return None
        if ratio > 8 or ratio < 0.18:
            return None
        if area >= 180_000:
            score += 35
            reasons.append("尺寸占比较大")
        elif area >= 60_000:
            score += 22
        elif area >= 30_000:
            score += 10
        if width >= 320 and height >= 120:
            score += 12
    else:
        score += 5

    if negative and not positive and score < 40:
        return None
    if score < 35:
        return None

    return _ImageCandidate(
        url=absolute_url,
        source=candidate.source,
        index=candidate.index,
        context=candidate.context,
        alt=candidate.alt,
        width=candidate.width,
        height=candidate.height,
        score=score,
        reason="、".join(reasons[:4]) or "网页审核图片候选",
    )


def _rank_image_candidates(candidates: list[_ImageCandidate], page_url: str) -> list[_ImageCandidate]:
    seen: set[str] = set()
    ranked: list[_ImageCandidate] = []
    for candidate in candidates:
        scored = _score_image_candidate(candidate, page_url)
        if not scored or scored.url in seen:
            continue
        seen.add(scored.url)
        ranked.append(scored)
    return sorted(ranked, key=lambda item: item.score, reverse=True)


def _normalize_image_media_type(content_type: str) -> str:
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type == "image/jpg":
        return "image/jpeg"
    return media_type


async def _fetch_image_bytes(url: str) -> tuple[str, str, bytes]:
    current = await _ensure_public_url(url)
    headers = {"User-Agent": USER_AGENT, "Accept": "image/jpeg,image/png,image/webp;q=0.9,*/*;q=0.1"}

    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            async with client.stream("GET", current, headers=headers) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise WebpageFetchError("图片跳转缺少目标地址")
                    current = await _ensure_public_url(urljoin(current, location))
                    continue
                response.raise_for_status()
                media_type = _normalize_image_media_type(response.headers.get("content-type", ""))
                if media_type not in SUPPORTED_IMAGE_TYPES:
                    raise WebpageFetchError("候选图片格式不支持")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_IMAGE_BYTES:
                        raise WebpageFetchError("候选图片过大")
                return current, media_type, bytes(body)

    raise WebpageFetchError("图片跳转次数过多")


def _image_size(media_type: str, body: bytes) -> tuple[int, int] | None:
    if media_type == "image/png" and body.startswith(b"\x89PNG\r\n\x1a\n") and len(body) >= 24:
        return int.from_bytes(body[16:20], "big"), int.from_bytes(body[20:24], "big")

    if media_type == "image/jpeg" and body.startswith(b"\xff\xd8"):
        i = 2
        while i + 9 < len(body):
            if body[i] != 0xFF:
                i += 1
                continue
            marker = body[i + 1]
            i += 2
            if marker in {0xD8, 0xD9}:
                continue
            if i + 2 > len(body):
                return None
            segment_length = int.from_bytes(body[i:i + 2], "big")
            if segment_length < 2 or i + segment_length > len(body):
                return None
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                height = int.from_bytes(body[i + 3:i + 5], "big")
                width = int.from_bytes(body[i + 5:i + 7], "big")
                return width, height
            i += segment_length

    if media_type == "image/webp" and body.startswith(b"RIFF") and body[8:12] == b"WEBP":
        chunk = body[12:16]
        if chunk == b"VP8X" and len(body) >= 30:
            width = int.from_bytes(body[24:27], "little") + 1
            height = int.from_bytes(body[27:30], "little") + 1
            return width, height
        if chunk == b"VP8 " and len(body) >= 30:
            width = int.from_bytes(body[26:28], "little") & 0x3FFF
            height = int.from_bytes(body[28:30], "little") & 0x3FFF
            return width, height
        if chunk == b"VP8L" and len(body) >= 25:
            bits = int.from_bytes(body[21:25], "little")
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
            return width, height

    return None


def _is_auditable_size(width: int | None, height: int | None) -> bool:
    if not width or not height:
        return True
    area = width * height
    ratio = width / height if height else 0
    return width >= 100 and height >= 60 and area >= 12_000 and 0.18 <= ratio <= 8


def _max_audit_images() -> int:
    try:
        value = int(os.environ.get("WEBPAGE_MAX_AUDIT_IMAGES", str(DEFAULT_MAX_AUDIT_IMAGES)))
    except ValueError:
        return DEFAULT_MAX_AUDIT_IMAGES
    return max(1, min(value, 10))


async def _fetch_audit_images(candidates: list[_ImageCandidate], page_url: str) -> list[WebpageAuditImage]:
    images: list[WebpageAuditImage] = []
    seen_final_urls: set[str] = set()
    max_images = _max_audit_images()
    max_candidates = max(6, max_images * 3)
    for candidate in _rank_image_candidates(candidates, page_url)[:max_candidates]:
        try:
            final_url, media_type, content = await _fetch_image_bytes(candidate.url)
        except Exception:
            continue
        if final_url in seen_final_urls:
            continue
        detected_size = _image_size(media_type, content)
        width = detected_size[0] if detected_size else candidate.width
        height = detected_size[1] if detected_size else candidate.height
        if not _is_auditable_size(width, height):
            continue
        seen_final_urls.add(final_url)
        images.append(
            WebpageAuditImage(
                url=final_url,
                media_type=media_type,
                content=content,
                reason=candidate.reason,
                alt=candidate.alt,
                width=width,
                height=height,
                score=candidate.score,
            )
        )
        if len(images) >= max_images:
            break
    return images


async def fetch_webpage_text(raw_url: str) -> WebpageText:
    final_url, content_type, body = await _fetch_bytes(raw_url)
    decoded = _decode_response(body, content_type)
    audit_images: list[WebpageAuditImage] = []

    if "text/plain" in content_type:
        text = _compact_text(decoded.splitlines())
        title = ""
        description = ""
    else:
        parser = _VisibleTextParser()
        parser.feed(decoded)
        title = _compact_text(parser.title_parts)
        description = parser.description[:1000]
        text = _compact_text(parser.text_parts)
        audit_images = await _fetch_audit_images(parser.image_candidates, final_url)

    if not text and not audit_images:
        raise WebpageFetchError("未能从网页中提取到可审核文字或主视觉图片")

    return WebpageText(
        url=final_url,
        title=title,
        description=description,
        text=text,
        audit_image=audit_images[0] if audit_images else None,
        audit_images=tuple(audit_images),
    )
