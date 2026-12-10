"""Main execution logic for llms.txt & Sitemap AI Docs Bundler Actor."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .bundler import (
    clean_doc_content,
    detect_blocked_or_paywall,
    looks_like_html,
    parse_llms_full_txt,
    parse_llms_txt,
    parse_sitemap_xml,
    url_matches_filters,
)
from .ppe import ApifySDKPPEAdapter, LocalPPETracker
from .robots import RobotsComplianceChecker
from .validator import InputValidationError, validate_actor_input, validate_public_url

PPE_CONFIG_PATH = Path(__file__).resolve().parent.parent / ".actor" / "pay_per_event.json"


def default_http_fetch(
    url: str,
    *,
    user_agent: str,
    timeout_secs: int,
    allow_localhost: bool = False,
) -> tuple[int, str, str]:
    validate_public_url(url, allow_localhost=allow_localhost, resolve_dns=True)
    req = Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "text/plain,text/markdown,text/html,application/xml,text/xml;q=0.9,*/*;q=0.8",
        },
    )
    try:
        with urlopen(req, timeout=timeout_secs) as resp:
            status = getattr(resp, "status", 200)
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read()
            encoding = resp.headers.get_content_charset() or "utf-8"
            return status, ctype, raw.decode(encoding, errors="replace")
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        return exc.code, exc.headers.get("Content-Type", "") if exc.headers else "", body
    except URLError as exc:
        raise RuntimeError(f"Network error fetching {url}: {exc.reason}") from exc


async def run_bundler(
    raw_input: dict[str, Any] | None,
    *,
    ppe_tracker: LocalPPETracker | ApifySDKPPEAdapter | None = None,
    fetcher: Callable[[str, str, int], tuple[int, str, str]] | None = None,
    push_item: Callable[[dict[str, Any]], Any] | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[str, Any]:
    cfg = validate_actor_input(raw_input)
    tracker = ppe_tracker or LocalPPETracker.from_ppe_file(PPE_CONFIG_PATH)
    now_clock = clock or time.monotonic
    start_ts = now_clock()

    def _fetch(target_url: str) -> tuple[int, str, str]:
        if fetcher is not None:
            return fetcher(target_url, cfg.user_agent, cfg.timeout_secs)
        return default_http_fetch(
            target_url,
            user_agent=cfg.user_agent,
            timeout_secs=cfg.timeout_secs,
            allow_localhost=cfg.allow_localhost,
        )

    start_charge = await tracker.charge("actor-start", count=1, idempotency_key="actor-start")
    items: list[dict[str, Any]] = []
    bundled_docs: list[dict[str, Any]] = []
    bundled_count = 0
    skipped_count = 0
    budget_stopped = False
    fast_timeout_stopped = False

    if start_charge.charged_count == 0 and start_charge.event_charge_limit_reached:
        return {
            "status": "stopped_budget_limit",
            "bundledCount": 0,
            "skippedCount": 0,
            "totalChargedUsd": str(tracker.calculate_total_charged_amount()),
            "eventCounts": dict(tracker.event_counts),
            "items": items,
        }

    parsed_root = urlparse(cfg.start_url)
    root_origin = f"{parsed_root.scheme}://{parsed_root.netloc}"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    robots_checker = RobotsComplianceChecker(
        user_agent=cfg.user_agent,
        fetcher=lambda r_url: (_fetch(r_url)[0], _fetch(r_url)[2]),
    )

    async def _emit(item: dict[str, Any]) -> None:
        items.append(item)
        if push_item is not None:
            res = push_item(item)
            if asyncio.iscoroutine(res):
                await res

    def _has_budget_for_doc() -> bool:
        rem = tracker.calculate_max_event_charge_count_within_limit("doc-bundled")
        return rem is None or rem >= 1

    def _time_budget_exceeded() -> bool:
        return (now_clock() - start_ts) >= cfg.max_run_secs

    seen_hashes: set[str] = set()

    async def _charge_and_record(doc_item: dict[str, Any]) -> bool:
        nonlocal bundled_count, budget_stopped
        if doc_item["contentHash"] in seen_hashes:
            return True
        if not _has_budget_for_doc():
            budget_stopped = True
            return False
        charge = await tracker.charge("doc-bundled", count=1)
        if charge.charged_count == 0 and charge.event_charge_limit_reached:
            budget_stopped = True
            return False
        seen_hashes.add(doc_item["contentHash"])
        bundled_count += 1
        bundled_docs.append(doc_item)
        if cfg.output_mode == "per_doc_items":
            await _emit(doc_item)
        if charge.event_charge_limit_reached:
            budget_stopped = True
            return False
        return True

    candidate_targets: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    def _add_candidate(url: str, title: str, section: str, discovery: str) -> None:
        if url in seen_urls:
            return
        if not url_matches_filters(
            url,
            root_origin=root_origin,
            same_origin_only=cfg.same_origin_only,
            include_paths=cfg.include_paths,
            exclude_paths=cfg.exclude_paths,
        ):
            return
        seen_urls.add(url)
        candidate_targets.append(
            {"url": url, "title": title, "section": section, "discovery": discovery}
        )

    # 1. Prefer /llms-full.txt and /llms.txt when enabled
    if cfg.prefer_llms_txt:
        llms_full_url = f"{root_origin}/llms-full.txt"
        if (not cfg.respect_robots_txt or robots_checker.is_allowed(llms_full_url)) and not _time_budget_exceeded():
            try:
                st, ctype, body = _fetch(llms_full_url)
                if st < 400 and body.strip() and not looks_like_html(body, ctype):
                    full_chunks = parse_llms_full_txt(
                        text=body,
                        source_url=llms_full_url,
                        max_chars=cfg.max_chars_per_chunk,
                        max_docs=cfg.max_docs,
                        extracted_at=now_iso,
                    )
                    for chunk in full_chunks:
                        if bundled_count >= cfg.max_docs:
                            break
                        if _time_budget_exceeded():
                            fast_timeout_stopped = True
                            break
                        if not await _charge_and_record(chunk):
                            break
            except Exception:
                pass

        if bundled_count < cfg.max_docs and not budget_stopped and not fast_timeout_stopped:
            llms_url = f"{root_origin}/llms.txt"
            if not cfg.respect_robots_txt or robots_checker.is_allowed(llms_url):
                try:
                    st, ctype, body = _fetch(llms_url)
                    if st < 400 and body.strip() and not looks_like_html(body, ctype):
                        for entry in parse_llms_txt(body, llms_url):
                            _add_candidate(entry["url"], entry["title"], entry["section"], "llms_txt")
                except Exception:
                    pass

    # 2. Fallback / supplement via robots.txt Sitemap & /sitemap.xml
    if (
        bundled_count < cfg.max_docs
        and len(candidate_targets) < cfg.max_docs
        and not budget_stopped
        and not fast_timeout_stopped
    ):
        sitemap_queue: list[str] = robots_checker.get_sitemaps(root_origin)
        default_sitemap = f"{root_origin}/sitemap.xml"
        if default_sitemap not in sitemap_queue:
            sitemap_queue.append(default_sitemap)

        visited_sitemaps: set[str] = set()
        while sitemap_queue and len(candidate_targets) < cfg.max_docs * 2 and len(visited_sitemaps) < 6:
            if _time_budget_exceeded():
                fast_timeout_stopped = True
                break
            sm_url = sitemap_queue.pop(0)
            if sm_url in visited_sitemaps:
                continue
            visited_sitemaps.add(sm_url)
            if cfg.respect_robots_txt and not robots_checker.is_allowed(sm_url):
                continue
            try:
                st, _ctype, body = _fetch(sm_url)
                if st >= 400 or not body.strip():
                    continue
                page_urls, child_sitemaps = parse_sitemap_xml(body)
                for p_url in page_urls:
                    _add_candidate(p_url, "", "", "sitemap_xml")
                for child_sm in child_sitemaps[:5]:
                    if child_sm not in visited_sitemaps:
                        sitemap_queue.append(child_sm)
            except Exception:
                continue

    # 3. Last-resort direct startUrl if no discovery links found
    if not candidate_targets and bundled_count == 0 and not budget_stopped and not fast_timeout_stopped:
        _add_candidate(cfg.start_url, "", "", "start_url")

    # 4. Fetch & bundle discovered documentation URLs
    for target in candidate_targets:
        if budget_stopped or fast_timeout_stopped or bundled_count >= cfg.max_docs:
            break
        if _time_budget_exceeded():
            fast_timeout_stopped = True
            break
        if not _has_budget_for_doc():
            budget_stopped = True
            break

        t_url = target["url"]
        if cfg.respect_robots_txt and not robots_checker.is_allowed(t_url):
            skipped_count += 1
            if cfg.output_mode == "per_doc_items":
                await _emit({"url": t_url, "status": "skipped_robots"})
            continue

        try:
            st, ctype, body = _fetch(t_url)
        except Exception as exc:
            skipped_count += 1
            if cfg.output_mode == "per_doc_items":
                await _emit({"url": t_url, "status": "error", "error": str(exc)})
            continue

        block_reason = detect_blocked_or_paywall(st, body)
        if block_reason or st >= 400:
            skipped_count += 1
            if cfg.output_mode == "per_doc_items":
                await _emit(
                    {
                        "url": t_url,
                        "status": "skipped_blocked" if block_reason else "error",
                        "reason": block_reason or f"http_{st}",
                    }
                )
            continue

        doc_item = clean_doc_content(
            url=t_url,
            body=body,
            content_type=ctype,
            source_discovery=target["discovery"],
            max_chars=cfg.max_chars_per_chunk,
            extracted_at=now_iso,
            fallback_title=target["title"],
            section=target["section"],
        )
        if not await _charge_and_record(doc_item):
            break

    if cfg.output_mode == "single_bundle" and bundled_docs:
        total_tokens = sum(d["estimatedTokens"] for d in bundled_docs)
        bundle_md = "\n\n---\n\n".join(
            f"<!-- source: {d['url']} -->\n{d['markdown']}" for d in bundled_docs
        )
        await _emit(
            {
                "startUrl": cfg.start_url,
                "status": "bundled",
                "outputMode": "single_bundle",
                "docCount": len(bundled_docs),
                "totalTokens": total_tokens,
                "bundleMarkdown": bundle_md,
                "docs": [
                    {
                        "url": d["url"],
                        "title": d["title"],
                        "sourceDiscovery": d["sourceDiscovery"],
                        "estimatedTokens": d["estimatedTokens"],
                        "contentHash": d["contentHash"],
                    }
                    for d in bundled_docs
                ],
                "extractedAt": now_iso,
            }
        )

    final_status = "succeeded"
    if budget_stopped:
        final_status = "stopped_budget_limit"
    elif fast_timeout_stopped:
        final_status = "stopped_fast_mode_timeout"

    return {
        "status": final_status,
        "fastMode": cfg.fast_mode,
        "outputMode": cfg.output_mode,
        "bundledCount": bundled_count,
        "skippedCount": skipped_count,
        "totalChargedUsd": str(tracker.calculate_total_charged_amount()),
        "eventCounts": dict(tracker.event_counts),
        "items": items,
    }


async def main() -> None:
    try:
        from apify import Actor  # type: ignore
    except ImportError:
        Actor = None  # type: ignore

    if Actor is not None and os.environ.get("APIFY_IS_AT_HOME"):
        async with Actor:
            raw_input = await Actor.get_input() or {}
            adapter = ApifySDKPPEAdapter(Actor)
            try:
                summary = await run_bundler(
                    raw_input,
                    ppe_tracker=adapter,
                    push_item=Actor.push_data,
                )
            except InputValidationError as exc:
                await Actor.fail(status_message=str(exc))
                return
            await Actor.set_value("SUMMARY", {k: v for k, v in summary.items() if k != "items"})
    else:
        raw_path = os.environ.get("ACTOR_INPUT_PATH")
        raw_input = json.loads(Path(raw_path).read_text(encoding="utf-8")) if raw_path else {}
        summary = await run_bundler(raw_input)
        out_dir = Path("storage/datasets/default")
        out_dir.mkdir(parents=True, exist_ok=True)
        for idx, item in enumerate(summary["items"], start=1):
            (out_dir / f"{idx:06d}.json").write_text(json.dumps(item, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
