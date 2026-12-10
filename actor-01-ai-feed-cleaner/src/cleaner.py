"""HTML and RSS/Atom cleaning into LLM-ready Markdown + structured JSON."""

from __future__ import annotations

import hashlib
import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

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
    "please enable cookies and reload",
    "subscribe to continue reading",
    "members-only story",
)


def detect_blocked_or_paywall(status_code: int, body: str) -> str | None:
    """Return block reason if response is gated by auth, paywall, or anti-bot challenge."""
    if status_code in (401, 403, 429):
        return f"http_{status_code}"
    lowered = body.lower()
    for marker in BLOCKED_MARKERS:
        if marker in lowered:
            return f"challenge_or_paywall:{marker}"
    return None


def _collapse_whitespace(text: str) -> str:
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, round(len(text) / 4))


class _HTMLMarkdownExtractor(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title: str = ""
        self.description: str = ""
        self.canonical_url: str = ""
        self.published_at: str = ""
        self.headings: list[str] = []
        self.links: list[dict[str, str]] = []
        self._seen_links: set[str] = set()

        self._ignore_depth = 0
        self._in_title = False
        self._in_pre = False
        self._in_code = False
        self._active_heading_level: int | None = None
        self._heading_buf: list[str] = []
        self._link_href: str | None = None
        self._link_buf: list[str] = []
        self._chunks: list[str] = []
        self._list_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag == "meta":
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            content = attr_map.get("content", "").strip()
            if content:
                if name in ("description", "twitter:description") or prop == "og:description":
                    if not self.description:
                        self.description = content
                elif prop == "og:title" and not self.title:
                    self.title = content
                elif name in ("date", "pubdate", "publish-date") or prop in (
                    "article:published_time",
                    "og:updated_time",
                ):
                    if not self.published_at:
                        self.published_at = content
            return

        if tag == "link" and attr_map.get("rel", "").lower() == "canonical":
            href = attr_map.get("href", "").strip()
            if href and not self.canonical_url:
                self.canonical_url = urljoin(self.base_url, href)
            return

        if tag == "time" and not self.published_at:
            dt = attr_map.get("datetime", "").strip()
            if dt:
                self.published_at = dt

        if self._ignore_depth > 0:
            if tag not in VOID_HTML_TAGS:
                self._ignore_depth += 1
            return

        if tag in IGNORED_TAGS or self._has_noise_attr(attr_map):
            if tag not in VOID_HTML_TAGS:
                self._ignore_depth = 1
            return

        if tag == "title":
            self._in_title = True
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._active_heading_level = int(tag[1])
            self._heading_buf = []
            self._chunks.append(f"\n\n{'#' * self._active_heading_level} ")
            return

        if tag in ("p", "section", "article", "blockquote", "tr"):
            self._chunks.append("\n\n" if tag != "blockquote" else "\n\n> ")
        elif tag == "br":
            self._chunks.append("\n")
        elif tag in ("ul", "ol"):
            self._list_depth += 1
            self._chunks.append("\n")
        elif tag == "li":
            indent = "  " * max(0, self._list_depth - 1)
            self._chunks.append(f"\n{indent}- ")
        elif tag == "pre":
            self._in_pre = True
            self._chunks.append("\n\n```\n")
        elif tag == "code":
            self._in_code = True
            if not self._in_pre:
                self._chunks.append("`")
        elif tag == "a":
            href = attr_map.get("href", "").strip()
            if href and not href.startswith(("javascript:", "mailto:", "tel:", "#")):
                self._link_href = urljoin(self.base_url, href)
                self._link_buf = []
        elif tag in ("th", "td"):
            self._chunks.append(" | ")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._ignore_depth > 0:
            if tag not in VOID_HTML_TAGS:
                self._ignore_depth = max(0, self._ignore_depth - 1)
            return

        if tag == "title":
            self._in_title = False
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self._active_heading_level is not None:
            heading_text = _collapse_whitespace("".join(self._heading_buf))
            if heading_text:
                self.headings.append(heading_text)
            self._active_heading_level = None
            self._heading_buf = []
            self._chunks.append("\n\n")
            return

        if tag in ("ul", "ol"):
            self._list_depth = max(0, self._list_depth - 1)
            self._chunks.append("\n")
        elif tag == "pre":
            self._in_pre = False
            self._chunks.append("\n```\n\n")
        elif tag == "code":
            if not self._in_pre:
                self._chunks.append("`")
            self._in_code = False
        elif tag == "a" and self._link_href is not None:
            link_text = _collapse_whitespace("".join(self._link_buf)) or self._link_href
            self._chunks.append(f"[{link_text}]({self._link_href})")
            if self._link_href not in self._seen_links:
                self._seen_links.add(self._link_href)
                self.links.append({"text": link_text[:140], "url": self._link_href})
            self._link_href = None
            self._link_buf = []

    def handle_data(self, data: str) -> None:
        if self._ignore_depth > 0:
            return
        if self._in_title:
            cleaned = _collapse_whitespace(data)
            if cleaned:
                self.title = f"{self.title} {cleaned}".strip()
            return
        if self._link_href is not None:
            self._link_buf.append(data)
            return
        if self._active_heading_level is not None:
            self._heading_buf.append(data)
        if self._in_pre:
            self._chunks.append(data)
        else:
            cleaned = re.sub(r"\s+", " ", data)
            if cleaned:
                self._chunks.append(cleaned)

    @staticmethod
    def _has_noise_attr(attrs: dict[str, str]) -> bool:
        combined = f"{attrs.get('class', '')} {attrs.get('id', '')} {attrs.get('role', '')}".lower()
        return any(token in combined for token in NOISE_CLASS_TOKENS)

    def build_markdown(self) -> str:
        raw = "".join(self._chunks)
        lines = [line.rstrip() for line in raw.splitlines()]
        cleaned_lines: list[str] = []
        blank_run = 0
        for line in lines:
            if not line.strip():
                blank_run += 1
                if blank_run <= 1:
                    cleaned_lines.append("")
            else:
                blank_run = 0
                cleaned_lines.append(line.lstrip() if line.startswith(" ") and not self._in_pre else line)
        return "\n".join(cleaned_lines).strip()


def _strip_html_fragment(fragment: str, base_url: str) -> str:
    if "<" not in fragment:
        return _collapse_whitespace(fragment)
    parser = _HTMLMarkdownExtractor(base_url)
    parser.feed(fragment)
    parser.close()
    return parser.build_markdown()


def _truncate_markdown(markdown: str, max_chars: int) -> tuple[str, bool]:
    if len(markdown) <= max_chars:
        return markdown, False
    truncated = markdown[: max(0, max_chars - 16)].rstrip()
    return f"{truncated}\n\n[truncated]", True


def _build_output_item(
    *,
    url: str,
    canonical_url: str,
    source_type: str,
    title: str,
    description: str,
    published_at: str,
    markdown: str,
    headings: list[str],
    links: list[dict[str, str]],
    output_format: str,
    max_chars: int,
    include_links: bool,
    include_metadata: bool,
    extracted_at: str,
    max_headings: int = 40,
    max_links: int = 50,
) -> dict[str, Any]:
    final_md, was_truncated = _truncate_markdown(markdown, max_chars)
    words = len(final_md.split())
    content_hash = hashlib.sha256(final_md.encode("utf-8")).hexdigest()

    item: dict[str, Any] = {
        "url": url,
        "sourceType": source_type,
        "status": "extracted",
        "title": title or url,
    }
    if output_format in ("markdown_and_json", "markdown_only"):
        item["markdown"] = final_md
    if output_format in ("markdown_and_json", "json_only") and include_metadata:
        item.update(
            {
                "canonicalUrl": canonical_url or url,
                "description": description,
                "publishedAt": published_at or None,
                "headings": headings[:max_headings],
                "wordCount": words,
                "estimatedTokens": _estimate_tokens(final_md),
                "truncated": was_truncated,
                "contentHash": content_hash,
                "extractedAt": extracted_at,
            }
        )
    if include_links and output_format != "markdown_only":
        item["links"] = links[:max_links]
    return item


def clean_html_page(
    *,
    url: str,
    html_text: str,
    output_format: str,
    max_chars: int,
    include_links: bool,
    include_metadata: bool,
    extracted_at: str,
    max_headings: int = 40,
    max_links: int = 50,
) -> dict[str, Any]:
    """Extract and clean an HTML webpage into LLM-ready Markdown + JSON."""
    parser = _HTMLMarkdownExtractor(url)
    parser.feed(html_text)
    parser.close()

    markdown = parser.build_markdown()
    if parser.title and not markdown.startswith("# "):
        markdown = f"# {parser.title}\n\n{markdown}".strip()

    return _build_output_item(
        url=url,
        canonical_url=parser.canonical_url or url,
        source_type="html",
        title=parser.title or (parser.headings[0] if parser.headings else url),
        description=parser.description,
        published_at=parser.published_at,
        markdown=markdown,
        headings=parser.headings,
        links=parser.links,
        output_format=output_format,
        max_chars=max_chars,
        include_links=include_links,
        include_metadata=include_metadata,
        extracted_at=extracted_at,
        max_headings=max_headings,
        max_links=max_links,
    )


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower()


def _child_text(elem: ET.Element, names: tuple[str, ...]) -> str:
    for child in elem:
        if _local_tag(child.tag) in names and child.text:
            return child.text.strip()
    return ""


def parse_feed_items(
    *,
    feed_url: str,
    xml_text: str,
    output_format: str,
    max_chars: int,
    include_links: bool,
    include_metadata: bool,
    extracted_at: str,
    max_items: int,
    max_headings: int = 40,
    max_links: int = 50,
) -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML into cleaned LLM-ready dataset items."""
    root = ET.fromstring(xml_text.strip())
    root_name = _local_tag(root.tag)
    results: list[dict[str, Any]] = []

    if root_name == "rss" or root_name == "rdf":
        channel = None
        for child in root:
            if _local_tag(child.tag) == "channel":
                channel = child
                break
        container = channel if channel is not None else root
        raw_entries = [el for el in container if _local_tag(el.tag) == "item"]
    elif root_name == "feed":
        raw_entries = [el for el in root if _local_tag(el.tag) == "entry"]
    else:
        raise ValueError(f"Unsupported XML feed root tag: {root_name}")

    for entry in raw_entries[:max_items]:
        title = _collapse_whitespace(_child_text(entry, ("title",)))
        link = _child_text(entry, ("link",))
        if not link:
            for child in entry:
                if _local_tag(child.tag) == "link":
                    href = child.attrib.get("href", "").strip()
                    rel = child.attrib.get("rel", "alternate").lower()
                    if href and rel in ("alternate", ""):
                        link = href
                        break
        link = urljoin(feed_url, link) if link else feed_url
        published = _child_text(entry, ("pubdate", "published", "updated", "date"))
        raw_body = _child_text(entry, ("encoded", "content", "description", "summary"))
        body_md = _strip_html_fragment(raw_body, link)
        full_md = f"# {title}\n\n{body_md}".strip() if title else body_md
        desc = body_md[:240].replace("\n", " ").strip()
        links = [{"text": title or link, "url": link}]

        results.append(
            _build_output_item(
                url=link,
                canonical_url=link,
                source_type="rss_atom",
                title=title or link,
                description=desc,
                published_at=published,
                markdown=full_md,
                headings=[title] if title else [],
                links=links,
                output_format=output_format,
                max_chars=max_chars,
                include_links=include_links,
                include_metadata=include_metadata,
                extracted_at=extracted_at,
                max_headings=max_headings,
                max_links=max_links,
            )
        )
    return results
