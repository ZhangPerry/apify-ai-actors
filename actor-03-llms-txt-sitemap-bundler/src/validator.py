"""Input validation and SSRF protection for llms.txt & Sitemap Bundler."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

VALID_OUTPUT_MODES = {"per_doc_items", "single_bundle"}


class InputValidationError(ValueError):
    """Raised when Actor input fails schema or safety validation."""


@dataclass(frozen=True)
class BundlerActorInput:
    start_url: str
    include_paths: list[str]
    exclude_paths: list[str]
    prefer_llms_txt: bool
    output_mode: str
    max_docs: int
    fast_mode: bool
    max_chars_per_chunk: int
    max_run_secs: int
    respect_robots_txt: bool
    same_origin_only: bool
    timeout_secs: int
    user_agent: str
    allow_localhost: bool = False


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


def _normalize_prefixes(raw: Any, name: str) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise InputValidationError(f"'{name}' must be an array of path prefix strings.")
    result: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise InputValidationError(f"Each entry in '{name}' must be a non-empty string.")
        prefix = item.strip()
        if not prefix.startswith("/"):
            prefix = f"/{prefix}"
        result.append(prefix)
    return result


def _parse_int_bound(raw: Any, name: str, default: int, minimum: int, maximum: int) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InputValidationError(f"'{name}' must be an integer.")
    if raw < minimum or raw > maximum:
        raise InputValidationError(f"'{name}' must be between {minimum} and {maximum}, got {raw}.")
    return raw


def validate_actor_input(raw_input: dict[str, Any] | None) -> BundlerActorInput:
    """Validate and normalize raw Actor input JSON."""
    if raw_input is None:
        raw_input = {}
    if not isinstance(raw_input, dict):
        raise InputValidationError("Actor input must be a JSON object.")

    allow_localhost = bool(raw_input.get("_allowLocalhostForTest", False))
    start_url = validate_public_url(raw_input.get("startUrl", ""), allow_localhost=allow_localhost)

    include_paths = _normalize_prefixes(raw_input.get("includePaths"), "includePaths")
    exclude_paths = _normalize_prefixes(raw_input.get("excludePaths"), "excludePaths")

    output_mode = raw_input.get("outputMode", "per_doc_items")
    if not isinstance(output_mode, str) or output_mode not in VALID_OUTPUT_MODES:
        raise InputValidationError(
            f"Invalid 'outputMode': {output_mode!r}. Must be one of {sorted(VALID_OUTPUT_MODES)}."
        )

    fast_mode = raw_input.get("fastMode", True)
    prefer_llms_txt = raw_input.get("preferLlmsTxt", True)
    respect_robots_txt = raw_input.get("respectRobotsTxt", True)
    same_origin_only = raw_input.get("sameOriginOnly", True)
    for flag_name, flag_val in (
        ("fastMode", fast_mode),
        ("preferLlmsTxt", prefer_llms_txt),
        ("respectRobotsTxt", respect_robots_txt),
        ("sameOriginOnly", same_origin_only),
    ):
        if not isinstance(flag_val, bool):
            raise InputValidationError(f"'{flag_name}' must be a boolean.")

    max_docs = _parse_int_bound(raw_input.get("maxDocs"), "maxDocs", 30, 1, 200)
    max_chars = _parse_int_bound(
        raw_input.get("maxCharsPerChunk"), "maxCharsPerChunk", 6000 if fast_mode else 12000, 500, 50000
    )
    if fast_mode and max_chars > 16000:
        max_chars = 16000

    max_run_secs = _parse_int_bound(
        raw_input.get("maxRunSecs"), "maxRunSecs", 240 if fast_mode else 1800, 10, 290 if fast_mode else 3600
    )
    timeout_secs = _parse_int_bound(
        raw_input.get("timeoutSecs"), "timeoutSecs", 12 if fast_mode else 15, 3, 60
    )
    if fast_mode and timeout_secs > 15:
        timeout_secs = 15

    user_agent = raw_input.get("userAgent", "Apify-LLMs-Txt-Bundler/1.0 (+https://apify.com)")
    if not isinstance(user_agent, str) or not user_agent.strip():
        raise InputValidationError("'userAgent' must be a non-empty string.")

    return BundlerActorInput(
        start_url=start_url,
        include_paths=include_paths,
        exclude_paths=exclude_paths,
        prefer_llms_txt=prefer_llms_txt,
        output_mode=output_mode,
        max_docs=max_docs,
        fast_mode=fast_mode,
        max_chars_per_chunk=max_chars,
        max_run_secs=max_run_secs,
        respect_robots_txt=respect_robots_txt,
        same_origin_only=same_origin_only,
        timeout_secs=timeout_secs,
        user_agent=user_agent.strip(),
        allow_localhost=allow_localhost,
    )
