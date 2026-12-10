"""Main execution logic for AI Feed & Web Cleaner Actor."""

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
from urllib.request import Request, urlopen

from .cleaner import clean_html_page, detect_blocked_or_paywall, parse_feed_items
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
    """Fetch a public HTTP/HTTPS resource returning (status_code, content_type, body)."""
    validate_public_url(url, allow_localhost=allow_localhost, resolve_dns=True)
    req = Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml,application/rss+xml,application/atom+xml;q=0.9,*/*;q=0.8",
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


async def run_cleaner(
    raw_input: dict[str, Any] | None,
    *,
    ppe_tracker: LocalPPETracker | ApifySDKPPEAdapter | None = None,
    fetcher: Callable[[str, str, int], tuple[int, str, str]] | None = None,
    push_item: Callable[[dict[str, Any]], Any] | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[str, Any]:
    """Run the AI Feed Cleaner pipeline and return execution summary + extracted items."""
    cfg = validate_actor_input(raw_input)
    tracker = ppe_tracker or LocalPPETracker.from_ppe_file(PPE_CONFIG_PATH)
    now_clock = clock or time.monotonic
    start_ts = now_clock()
    max_headings = 20 if cfg.fast_mode else 40
    max_links = 15 if cfg.fast_mode else 50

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
    extracted_count = 0
    skipped_count = 0
    budget_stopped = False
    fast_timeout_stopped = False

    if start_charge.charged_count == 0 and start_charge.event_charge_limit_reached:
        return {
            "status": "stopped_budget_limit",
            "fastMode": cfg.fast_mode,
            "maxCharsPerItem": cfg.max_chars_per_item,
            "extractedCount": 0,
            "skippedCount": 0,
            "totalChargedUsd": str(tracker.calculate_total_charged_amount()),
            "eventCounts": dict(tracker.event_counts),
            "items": items,
        }

    robots_checker = RobotsComplianceChecker(
        user_agent=cfg.user_agent,
        fetcher=lambda r_url: (_fetch(r_url)[0], _fetch(r_url)[2]),
    )
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    async def _emit(item: dict[str, Any]) -> None:
        items.append(item)
        if push_item is not None:
            res = push_item(item)
            if asyncio.iscoroutine(res):
                await res

    def _has_budget_for_page() -> bool:
        rem = tracker.calculate_max_event_charge_count_within_limit("page-extracted")
        return rem is None or rem >= 1

    def _time_budget_exceeded() -> bool:
        return (now_clock() - start_ts) >= cfg.max_run_secs

    # 1. Process RSS / Atom feeds
    for feed_url in cfg.feed_urls:
        if extracted_count >= cfg.max_pages:
            break
        if _time_budget_exceeded():
            fast_timeout_stopped = True
            break
        if not _has_budget_for_page():
            budget_stopped = True
            break
        if cfg.respect_robots_txt and not robots_checker.is_allowed(feed_url):
            skipped_count += 1
            await _emit({"url": feed_url, "sourceType": "rss_atom", "status": "skipped_robots"})
            continue

        try:
            status_code, _ctype, body = _fetch(feed_url)
        except Exception as exc:
            skipped_count += 1
            await _emit({"url": feed_url, "sourceType": "rss_atom", "status": "error", "error": str(exc)})
            continue

        block_reason = detect_blocked_or_paywall(status_code, body)
        if block_reason:
            skipped_count += 1
            await _emit({"url": feed_url, "sourceType": "rss_atom", "status": "skipped_blocked", "reason": block_reason})
            continue

        remaining_slots = cfg.max_pages - extracted_count
        try:
            parsed_entries = parse_feed_items(
                feed_url=feed_url,
                xml_text=body,
                output_format=cfg.output_format,
                max_chars=cfg.max_chars_per_item,
                include_links=cfg.include_links,
                include_metadata=cfg.include_metadata,
                extracted_at=now_iso,
                max_items=remaining_slots,
                max_headings=max_headings,
                max_links=max_links,
            )
        except Exception as exc:
            skipped_count += 1
            await _emit({"url": feed_url, "sourceType": "rss_atom", "status": "error", "error": str(exc)})
            continue

        for entry in parsed_entries:
            if extracted_count >= cfg.max_pages:
                break
            if not _has_budget_for_page():
                budget_stopped = True
                break
            charge = await tracker.charge("page-extracted", count=1)
            if charge.charged_count == 0 and charge.event_charge_limit_reached:
                budget_stopped = True
                break
            extracted_count += 1
            await _emit(entry)
            if charge.event_charge_limit_reached:
                budget_stopped = True
                break

    # 2. Process HTML pages
    for page_url in cfg.urls:
        if budget_stopped or fast_timeout_stopped or extracted_count >= cfg.max_pages:
            break
        if _time_budget_exceeded():
            fast_timeout_stopped = True
            break
        if not _has_budget_for_page():
            budget_stopped = True
            break
        if cfg.respect_robots_txt and not robots_checker.is_allowed(page_url):
            skipped_count += 1
            await _emit({"url": page_url, "sourceType": "html", "status": "skipped_robots"})
            continue

        try:
            status_code, _ctype, body = _fetch(page_url)
        except Exception as exc:
            skipped_count += 1
            await _emit({"url": page_url, "sourceType": "html", "status": "error", "error": str(exc)})
            continue

        block_reason = detect_blocked_or_paywall(status_code, body)
        if block_reason or status_code >= 400:
            skipped_count += 1
            await _emit(
                {
                    "url": page_url,
                    "sourceType": "html",
                    "status": "skipped_blocked" if block_reason else "error",
                    "reason": block_reason or f"http_{status_code}",
                }
            )
            continue

        cleaned = clean_html_page(
            url=page_url,
            html_text=body,
            output_format=cfg.output_format,
            max_chars=cfg.max_chars_per_item,
            include_links=cfg.include_links,
            include_metadata=cfg.include_metadata,
            extracted_at=now_iso,
            max_headings=max_headings,
            max_links=max_links,
        )
        charge = await tracker.charge("page-extracted", count=1)
        if charge.charged_count == 0 and charge.event_charge_limit_reached:
            budget_stopped = True
            break
        extracted_count += 1
        await _emit(cleaned)
        if charge.event_charge_limit_reached:
            budget_stopped = True
            break

    final_status = "succeeded"
    if budget_stopped:
        final_status = "stopped_budget_limit"
    elif fast_timeout_stopped:
        final_status = "stopped_fast_mode_timeout"

    return {
        "status": final_status,
        "fastMode": cfg.fast_mode,
        "maxCharsPerItem": cfg.max_chars_per_item,
        "extractedCount": extracted_count,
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
                summary = await run_cleaner(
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
        summary = await run_cleaner(raw_input)
        out_dir = Path("storage/datasets/default")
        out_dir.mkdir(parents=True, exist_ok=True)
        for idx, item in enumerate(summary["items"], start=1):
            (out_dir / f"{idx:06d}.json").write_text(json.dumps(item, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
