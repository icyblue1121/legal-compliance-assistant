"""Fetch public web pages and extract text for compliance review."""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Iterable
from urllib.parse import urljoin, urlparse

import httpx


MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 1_000_000
MAX_TEXT_CHARS = 20_000
USER_AGENT = "LegalComplianceAssistant/1.0"


class WebpageFetchError(ValueError):
    """Raised when a web page cannot be safely fetched or parsed."""


@dataclass(frozen=True)
class WebpageText:
    url: str
    title: str
    description: str
    text: str


class _VisibleTextParser(HTMLParser):
    _SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "canvas"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.description = ""
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if tag == "title":
            self._in_title = True
        if tag == "meta":
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            if name == "description" or prop == "og:description":
                self.description = attr_map.get("content", "").strip()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self._SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
            return
        if tag == "title":
            self._in_title = False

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


async def _ensure_public_url(url: str) -> str:
    normalized = _normalize_url(url)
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


async def fetch_webpage_text(raw_url: str) -> WebpageText:
    final_url, content_type, body = await _fetch_bytes(raw_url)
    decoded = _decode_response(body, content_type)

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

    if not text:
        raise WebpageFetchError("未能从网页中提取到可审核文字")

    return WebpageText(
        url=final_url,
        title=title,
        description=description,
        text=text,
    )
