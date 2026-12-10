"""Parsers & cleaners for llms.txt, llms-full.txt, sitemap.xml, and HTML/Markdown docs."""

from __future__ import annotations

import hashlib
import html
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

IGNORED_TAGS = {
    "script",
    "style",
    "noscript",
    "svg",
    "nav",
    "footer",
    "aside",
    "form",
    "iframe",
    "template",
}

VOID_HTML_TAGS = {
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

NOISE_CLASS_TOKENS = (
    "cookie",
    "banner",
    "consent",
    "navbar",
    "sidebar",
    "advertisement",
    "ad-slot",
    "promo",
    "popup",
    "modal",
)

BLOCKED_MARKERS = (
    "cf-challenge",
    "challenge-platform",
    "g-recaptcha",
    "h-captcha",
    "cf-turnstile",
    "verify you are human",
    "subscribe to continue reading",
)

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]*)\)")


def detect_blocked_or_paywall(status_code: int, body: str) -> str | None:
    if status_code in (401, 403, 429):
        return f"http_{status_code}"
    lowered = body.lower()
    for marker in BLOCKED_MARKERS:
        if marker in lowered:
            return f"challenge_or_paywall:{marker}"
    return None


def looks_like_html(body: str, content_type: str = "") -> bool:
    ctype = content_type.lower()
    if "text/html" in ctype or "application/xhtml" in ctype:
        return True
    sample = body.lstrip()[:300].lower()
    return sample.startswith(("<!doctype html", "<html"))


def _estimate_tokens(text: str) -> int:
    return max(1, round(len(text) / 4)) if text else 0


def _truncate_chunk(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return f"{text[: max(0, max_chars - 16)].rstrip()}\n\n[truncated]", True


def build_doc_item(
    *,
    url: str,
    title: str,
    markdown: str,
    source_discovery: str,
    max_chars: int,
    extracted_at: str,
    section: str = "",
) -> dict[str, Any]:
    final_md, truncated = _truncate_chunk(markdown.strip(), max_chars)
    content_hash = hashlib.sha256(final_md.encode("utf-8")).hexdigest()
    return {
        "url": url,
        "status": "bundled",
        "sourceDiscovery": source_discovery,
        "section": section or None,
        "title": title or url,
        "markdown": final_md,
        "wordCount": len(final_md.split()),
        "estimatedTokens": _estimate_tokens(final_md),
        "truncated": truncated,
        "contentHash": content_hash,
        "extractedAt": extracted_at,
    }


def url_matches_filters(
    candidate_url: str,
    *,
    root_origin: str,
    same_origin_only: bool,
    include_paths: list[str],
    exclude_paths: list[str],
) -> bool:
    parsed = urlparse(candidate_url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return False
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if same_origin_only and origin.lower() != root_origin.lower():
        return False
    path = parsed.path or "/"
    if exclude_paths and any(path.startswith(p) for p in exclude_paths):
        return False
    if include_paths and not any(path.startswith(p) for p in include_paths):
        return False
    return True


def parse_llms_txt(text: str, base_url: str) -> list[dict[str, str]]:
    """Extract ordered (title, url, section) targets from an /llms.txt index."""
    entries: list[dict[str, str]] = []
    seen: set[str] = set()
    current_section = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            current_section = line[3:].strip()
            continue
        for match in MD_LINK_RE.finditer(line):
            label, href = match.group(1).strip(), match.group(2).strip()
            resolved = urljoin(base_url, href)
            if resolved not in seen:
                seen.add(resolved)
                entries.append({"title": label, "url": resolved, "section": current_section})
    return entries


def parse_llms_full_txt(
    *,
    text: str,
    source_url: str,
    max_chars: int,
    max_docs: int,
    extracted_at: str,
) -> list[dict[str, Any]]:
    """Split /llms-full.txt into clean bounded Markdown doc items."""
    raw = text.strip()
    if not raw:
        return []

    # Split on top-level H1 headers `# ` at start of line
    sections = re.split(r"(?m)(?=^# )", raw)
    chunks: list[dict[str, Any]] = []
    for idx, sec in enumerate(sections):
        sec_clean = sec.strip()
        if not sec_clean:
            continue
        first_line = sec_clean.splitlines()[0].lstrip("#").strip() if sec_clean.splitlines() else f"Section {idx + 1}"
        # Further split oversized sections cleanly at paragraph boundaries when possible
        if len(sec_clean) <= max_chars:
            chunks.append(
                build_doc_item(
                    url=f"{source_url}#section-{len(chunks) + 1}",
                    title=first_line[:140],
                    markdown=sec_clean,
                    source_discovery="llms_full_txt",
                    max_chars=max_chars,
                    extracted_at=extracted_at,
                    section=first_line[:80],
                )
            )
        else:
            start = 0
            part = 1
            while start < len(sec_clean) and len(chunks) < max_docs:
                slice_end = min(len(sec_clean), start + max_chars - 32)
                sub = sec_clean[start:slice_end].strip()
                if sub:
                    chunks.append(
                        build_doc_item(
                            url=f"{source_url}#section-{idx + 1}-part-{part}",
                            title=f"{first_line[:120]} (part {part})",
                            markdown=sub,
                            source_discovery="llms_full_txt",
                            max_chars=max_chars,
                            extracted_at=extracted_at,
                            section=first_line[:80],
                        )
                    )
                start = slice_end
                part += 1
        if len(chunks) >= max_docs:
            break
    return chunks[:max_docs]


def parse_sitemap_xml(xml_text: str) -> tuple[list[str], list[str]]:
    """Return (page_urls, child_sitemap_urls) from a sitemap XML payload."""
    root = ET.fromstring(xml_text.strip())
    root_name = root.tag.split("}", 1)[-1].lower()
    page_urls: list[str] = []
    child_sitemaps: list[str] = []

    if root_name == "urlset":
        for node in root:
            if node.tag.split("}", 1)[-1].lower() == "url":
                for child in node:
                    if child.tag.split("}", 1)[-1].lower() == "loc" and child.text:
                        page_urls.append(child.text.strip())
    elif root_name == "sitemapindex":
        for node in root:
            if node.tag.split("}", 1)[-1].lower() == "sitemap":
                for child in node:
                    if child.tag.split("}", 1)[-1].lower() == "loc" and child.text:
                        child_sitemaps.append(child.text.strip())
    return page_urls, child_sitemaps


class _HTMLDocExtractor(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title = ""
        self._ignore_depth = 0
        self._in_title = False
        self._in_pre = False
        self._link_href: str | None = None
        self._link_buf: list[str] = []
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if self._ignore_depth > 0:
            if tag not in VOID_HTML_TAGS:
                self._ignore_depth += 1
            return
        if tag in IGNORED_TAGS or any(
            tok in f"{attr_map.get('class', '')} {attr_map.get('id', '')}".lower()
            for tok in NOISE_CLASS_TOKENS
        ):
            if tag not in VOID_HTML_TAGS:
                self._ignore_depth = 1
            return
        if tag == "title":
            self._in_title = True
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._chunks.append(f"\n\n{'#' * int(tag[1])} ")
        elif tag in ("p", "section", "article"):
            self._chunks.append("\n\n")
        elif tag == "li":
            self._chunks.append("\n- ")
        elif tag == "pre":
            self._in_pre = True
            self._chunks.append("\n\n```\n")
        elif tag == "code" and not self._in_pre:
            self._chunks.append("`")
        elif tag == "a":
            href = attr_map.get("href", "").strip()
            if href and not href.startswith(("javascript:", "mailto:", "tel:", "#")):
                self._link_href = urljoin(self.base_url, href)
                self._link_buf = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._ignore_depth > 0:
            if tag not in VOID_HTML_TAGS:
                self._ignore_depth = max(0, self._ignore_depth - 1)
            return
        if tag == "title":
            self._in_title = False
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._chunks.append("\n\n")
        elif tag == "pre":
            self._in_pre = False
            self._chunks.append("\n```\n\n")
        elif tag == "code" and not self._in_pre:
            self._chunks.append("`")
        elif tag == "a" and self._link_href is not None:
            label = html.unescape(re.sub(r"\s+", " ", "".join(self._link_buf))).strip() or self._link_href
            self._chunks.append(f"[{label}]({self._link_href})")
            self._link_href = None
            self._link_buf = []

    def handle_data(self, data: str) -> None:
        if self._ignore_depth > 0:
            return
        if self._in_title:
            self.title = f"{self.title} {data}".strip()
            return
        if self._link_href is not None:
            self._link_buf.append(data)
            return
        self._chunks.append(data if self._in_pre else re.sub(r"\s+", " ", data))

    def to_markdown(self) -> str:
        raw = html.unescape("".join(self._chunks))
        lines = [line.rstrip() for line in raw.splitlines()]
        out: list[str] = []
        blanks = 0
        for line in lines:
            if not line.strip():
                blanks += 1
                if blanks <= 1:
                    out.append("")
            else:
                blanks = 0
                out.append(line.lstrip())
        return "\n".join(out).strip()


def clean_doc_content(
    *,
    url: str,
    body: str,
    content_type: str,
    source_discovery: str,
    max_chars: int,
    extracted_at: str,
    fallback_title: str = "",
    section: str = "",
) -> dict[str, Any]:
    """Convert raw HTML or Markdown doc response into a standardized doc item."""
    if not looks_like_html(body, content_type):
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        inferred_title = lines[0].lstrip("# ").strip() if lines else fallback_title
        return build_doc_item(
            url=url,
            title=fallback_title or inferred_title or url,
            markdown=body,
            source_discovery=source_discovery,
            max_chars=max_chars,
            extracted_at=extracted_at,
            section=section,
        )

    parser = _HTMLDocExtractor(url)
    parser.feed(body)
    parser.close()
    md = parser.to_markdown()
    title = parser.title or fallback_title or url
    if title and not md.startswith("# "):
        md = f"# {title}\n\n{md}".strip()
    return build_doc_item(
        url=url,
        title=title,
        markdown=md,
        source_discovery=source_discovery,
        max_chars=max_chars,
        extracted_at=extracted_at,
        section=section,
    )
