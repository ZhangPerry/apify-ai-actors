"""Input validation and SSRF protection for AI Feed Cleaner."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

VALID_OUTPUT_FORMATS = {"markdown_and_json", "markdown_only", "json_only"}


class InputValidationError(ValueError):
    """Raised when Actor input fails schema or safety validation."""


@dataclass(frozen=True)
class CleanActorInput:
    urls: list[str]
    feed_urls: list[str]
    output_format: str
    max_pages: int
    max_chars_per_item: int
    fast_mode: bool
    max_run_secs: int
    respect_robots_txt: bool
    include_links: bool
    include_metadata: bool
    timeout_secs: int
    user_agent: str
    allow_localhost: bool = False

    @property
    def max_chars_per_page(self) -> int:
        return self.max_chars_per_item


BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
}

RFC1918_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _is_ssrf_resolved_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Check true internal SSRF targets while allowing Fake-IP TUN (198.18.0.0/15)."""
    if ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
        return True
    return any(ip_obj in net for net in RFC1918_NETWORKS)


def validate_public_url(
    url: str,
    *,
    allow_localhost: bool = False,
    resolve_dns: bool = False,
) -> str:
    """Validate that a URL is HTTP/HTTPS and does not target private/internal hosts."""
    if not isinstance(url, str):
        raise InputValidationError("URL must be a string.")
    cleaned = url.strip()
    if not cleaned:
        raise InputValidationError("URL cannot be empty.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise InputValidationError(f"Unsupported URL scheme '{parsed.scheme}'. Only http/https are allowed.")
    if not parsed.netloc or not parsed.hostname:
        raise InputValidationError(f"URL is missing a valid hostname: {cleaned}")

    hostname = parsed.hostname.lower()
    if not allow_localhost:
        if hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local") or hostname.endswith(".internal"):
            raise InputValidationError(f"Blocked local hostname: {hostname}")
        ip_obj = None
        try:
            ip_obj = ipaddress.ip_address(hostname)
        except ValueError:
            ip_obj = None

        if ip_obj is not None:
            if _is_blocked_ip(ip_obj):
                raise InputValidationError(f"Blocked non-public IP address: {hostname}")
        elif resolve_dns:
            try:
                infos = socket.getaddrinfo(hostname, None)
            except OSError:
                infos = []
            for info in infos:
                resolved_ip = info[4][0].split("%")[0]
                try:
                    resolved_obj = ipaddress.ip_address(resolved_ip)
                except ValueError:
                    continue
                if _is_ssrf_resolved_ip(resolved_obj):
                    raise InputValidationError(
                        f"Hostname '{hostname}' resolves to non-public IP {resolved_ip}."
                    )

    return cleaned


def _extract_url_list(raw_urls: Any, *, allow_localhost: bool) -> list[str]:
    if raw_urls is None:
        return []
    if not isinstance(raw_urls, list):
        raise InputValidationError("'urls' must be an array.")
    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_urls:
        if isinstance(item, dict):
            candidate = item.get("url", "")
        elif isinstance(item, str):
            candidate = item
        else:
            raise InputValidationError("Each item in 'urls' must be a URL string or {url: ...} object.")
        valid = validate_public_url(candidate, allow_localhost=allow_localhost)
        if valid not in seen:
            seen.add(valid)
            normalized.append(valid)
    return normalized


def _extract_feed_list(raw_feeds: Any, *, allow_localhost: bool) -> list[str]:
    if raw_feeds is None:
        return []
    if not isinstance(raw_feeds, list):
        raise InputValidationError("'feedUrls' must be an array of URL strings.")
    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_feeds:
        valid = validate_public_url(item, allow_localhost=allow_localhost)
        if valid not in seen:
            seen.add(valid)
            normalized.append(valid)
    return normalized


def _parse_int_bound(raw: Any, name: str, default: int, minimum: int, maximum: int) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InputValidationError(f"'{name}' must be an integer.")
    if raw < minimum or raw > maximum:
        raise InputValidationError(f"'{name}' must be between {minimum} and {maximum}, got {raw}.")
    return raw


def validate_actor_input(raw_input: dict[str, Any] | None) -> CleanActorInput:
    """Validate and normalize raw Actor input JSON."""
    if raw_input is None:
        raw_input = {}
    if not isinstance(raw_input, dict):
        raise InputValidationError("Actor input must be a JSON object.")

    allow_localhost = bool(raw_input.get("_allowLocalhostForTest", False))
    urls = _extract_url_list(raw_input.get("urls"), allow_localhost=allow_localhost)
    feed_urls = _extract_feed_list(raw_input.get("feedUrls"), allow_localhost=allow_localhost)

    if not urls and not feed_urls:
        raise InputValidationError("At least one URL in 'urls' or 'feedUrls' must be provided.")

    output_format = raw_input.get("outputFormat", "markdown_and_json")
    if not isinstance(output_format, str) or output_format not in VALID_OUTPUT_FORMATS:
        raise InputValidationError(
            f"Invalid 'outputFormat': {output_format!r}. Must be one of {sorted(VALID_OUTPUT_FORMATS)}."
        )

    fast_mode = raw_input.get("fastMode", True)
    if not isinstance(fast_mode, bool):
        raise InputValidationError("'fastMode' must be a boolean.")

    max_pages = _parse_int_bound(raw_input.get("maxPages"), "maxPages", 25, 1, 500)
    raw_chars = raw_input.get("maxCharsPerItem")
    chars_field = "maxCharsPerItem"
    if raw_chars is None and "maxCharsPerPage" in raw_input:
        raw_chars = raw_input.get("maxCharsPerPage")
        chars_field = "maxCharsPerPage"
    default_chars = 6000 if fast_mode else 12000
    max_chars_per_item = _parse_int_bound(raw_chars, chars_field, default_chars, 500, 100000)
    if fast_mode and max_chars_per_item > 16000:
        max_chars_per_item = 16000

    default_run_secs = 240 if fast_mode else 1800
    max_run_secs = _parse_int_bound(
        raw_input.get("maxRunSecs"),
        "maxRunSecs",
        default_run_secs,
        10,
        290 if fast_mode else 3600,
    )

    timeout_secs = _parse_int_bound(raw_input.get("timeoutSecs"), "timeoutSecs", 12 if fast_mode else 15, 3, 60)
    if fast_mode and timeout_secs > 15:
        timeout_secs = 15

    respect_robots_txt = raw_input.get("respectRobotsTxt", True)
    include_links = raw_input.get("includeLinks", True)
    include_metadata = raw_input.get("includeMetadata", True)
    for flag_name, flag_val in (
        ("respectRobotsTxt", respect_robots_txt),
        ("includeLinks", include_links),
        ("includeMetadata", include_metadata),
    ):
        if not isinstance(flag_val, bool):
            raise InputValidationError(f"'{flag_name}' must be a boolean.")

    user_agent = raw_input.get("userAgent", "Apify-AI-Feed-Cleaner/1.0 (+https://apify.com)")
    if not isinstance(user_agent, str) or not user_agent.strip():
        raise InputValidationError("'userAgent' must be a non-empty string.")

    return CleanActorInput(
        urls=urls,
        feed_urls=feed_urls,
        output_format=output_format,
        max_pages=max_pages,
        max_chars_per_item=max_chars_per_item,
        fast_mode=fast_mode,
        max_run_secs=max_run_secs,
        respect_robots_txt=respect_robots_txt,
        include_links=include_links,
        include_metadata=include_metadata,
        timeout_secs=timeout_secs,
        user_agent=user_agent.strip(),
        allow_localhost=allow_localhost,
    )
