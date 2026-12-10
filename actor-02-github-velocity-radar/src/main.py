"""Main execution logic for GitHub Velocity & Pain-Point Radar Actor."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .analyzer import analyze_repository
from .github_client import GitHubRateLimitError, GitHubRepoNotFoundError, PublicGitHubClient
from .ppe import ApifySDKPPEAdapter, LocalPPETracker
from .validator import InputValidationError, validate_actor_input

PPE_CONFIG_PATH = Path(__file__).resolve().parent.parent / ".actor" / "pay_per_event.json"


async def run_radar(
    raw_input: dict[str, Any] | None,
    *,
    ppe_tracker: LocalPPETracker | ApifySDKPPEAdapter | None = None,
    github_client: PublicGitHubClient | None = None,
    push_item: Callable[[dict[str, Any]], Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run GitHub Velocity Radar and return summary + analyzed items."""
    cfg = validate_actor_input(raw_input)
    tracker = ppe_tracker or LocalPPETracker.from_ppe_file(PPE_CONFIG_PATH)
    client = github_client or PublicGitHubClient(
        github_token=cfg.github_token,
        timeout_secs=cfg.timeout_secs,
    )

    start_charge = await tracker.charge("actor-start", count=1, idempotency_key="actor-start")
    items: list[dict[str, Any]] = []
    analyzed_count = 0
    skipped_count = 0
    budget_stopped = False
    rate_limit_stopped = False

    if start_charge.charged_count == 0 and start_charge.event_charge_limit_reached:
        return {
            "status": "stopped_budget_limit",
            "analyzedCount": 0,
            "skippedCount": 0,
            "totalChargedUsd": str(tracker.calculate_total_charged_amount()),
            "eventCounts": dict(tracker.event_counts),
            "items": items,
        }

    async def _emit(item: dict[str, Any]) -> None:
        items.append(item)
        if push_item is not None:
            res = push_item(item)
            if asyncio.iscoroutine(res):
                await res

    target_repos = list(cfg.repositories)
    seen_lower = {r.lower() for r in target_repos}

    if cfg.search_query:
        try:
            discovered = client.search_repositories(cfg.search_query, cfg.max_search_repos)
            for slug in discovered:
                if slug.lower() not in seen_lower:
                    seen_lower.add(slug.lower())
                    target_repos.append(slug)
        except GitHubRateLimitError as exc:
            rate_limit_stopped = True
            await _emit({"query": cfg.search_query, "status": "skipped_rate_limited", "error": str(exc)})

    for slug in target_repos:
        if rate_limit_stopped:
            break
        rem = tracker.calculate_max_event_charge_count_within_limit("repo-analyzed")
        if rem is not None and rem < 1:
            budget_stopped = True
            break

        try:
            bundle = client.fetch_repo_bundle(
                slug,
                max_releases=cfg.max_releases_per_repo,
                max_issues=cfg.max_issues_per_repo,
                include_pain_points=cfg.include_pain_points,
            )
        except GitHubRateLimitError as exc:
            rate_limit_stopped = True
            skipped_count += 1
            await _emit({"repository": slug, "status": "skipped_rate_limited", "error": str(exc)})
            break
        except GitHubRepoNotFoundError as exc:
            skipped_count += 1
            await _emit({"repository": slug, "status": "skipped_not_found", "error": str(exc)})
            continue
        except Exception as exc:
            skipped_count += 1
            await _emit({"repository": slug, "status": "error", "error": str(exc)})
            continue

        analyzed = analyze_repository(
            slug,
            bundle,
            lookback_days=cfg.lookback_days,
            include_pain_points=cfg.include_pain_points,
            now=now or datetime.now(timezone.utc),
        )
        charge = await tracker.charge("repo-analyzed", count=1)
        if charge.charged_count == 0 and charge.event_charge_limit_reached:
            budget_stopped = True
            break
        analyzed_count += 1
        await _emit(analyzed)
        if charge.event_charge_limit_reached:
            budget_stopped = True
            break

    final_status = "succeeded"
    if budget_stopped:
        final_status = "stopped_budget_limit"
    elif rate_limit_stopped:
        final_status = "stopped_rate_limit"

    return {
        "status": final_status,
        "analyzedCount": analyzed_count,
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
                summary = await run_radar(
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
        summary = await run_radar(raw_input)
        out_dir = Path("storage/datasets/default")
        out_dir.mkdir(parents=True, exist_ok=True)
        for idx, item in enumerate(summary["items"], start=1):
            (out_dir / f"{idx:06d}.json").write_text(json.dumps(item, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
