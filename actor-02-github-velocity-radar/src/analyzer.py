"""Velocity scoring and privacy-safe pain-point clustering for GitHub repositories."""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

PAIN_POINT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("auth_oauth", ("oauth", "auth", "token", "login", "sso", "jwt", "permission", "401", "403")),
    ("rate_limit_network", ("rate limit", "429", "timeout", "proxy", "econnreset", "retry", "dns", "ssl")),
    ("memory_performance", ("memory", "oom", "leak", "slow", "cpu", "hang", "freeze", "latency")),
    ("deployment_docker", ("docker", "kubernetes", "k8s", "helm", "compose", "env", "install", "windows")),
    ("webhooks_integrations", ("webhook", "trigger", "cron", "schedule", "slack", "discord", "mcp", "api")),
    ("docs_onboarding", ("doc", "example", "readme", "migration", "upgrade", "breaking", "confusing")),
    ("ui_ux", ("ui", "ux", "layout", "mobile", "dark mode", "button", "render", "css")),
)


def _redact_pii(text: str) -> str:
    return EMAIL_RE.sub("[redacted-email]", text or "").strip()


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    normalized = ts.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def classify_pain_point(title: str, labels: list[str], body: str) -> str:
    corpus = f"{title} {' '.join(labels)} {body[:400]}".lower()
    for category, keywords in PAIN_POINT_RULES:
        if any(kw in corpus for kw in keywords):
            return category
    return "general_bug"


def analyze_repository(
    slug: str,
    bundle: dict[str, Any],
    *,
    lookback_days: int,
    include_pain_points: bool,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute velocity metrics, release cadence, and clustered pain points for a public repo."""
    ref_now = now or datetime.now(timezone.utc)
    cutoff = ref_now - timedelta(days=lookback_days)

    repo = bundle.get("repo") or {}
    releases = bundle.get("releases") or []
    issues = bundle.get("issues") or []

    stars = int(repo.get("stargazers_count") or 0)
    forks = int(repo.get("forks_count") or 0)
    open_issues = int(repo.get("open_issues_count") or 0)
    pushed_at = repo.get("pushed_at")
    pushed_dt = _parse_iso(pushed_at)
    days_since_push = max(0.0, (ref_now - pushed_dt).total_seconds() / 86400.0) if pushed_dt else 999.0

    recent_releases: list[dict[str, Any]] = []
    latest_release: dict[str, Any] | None = None
    for idx, rel in enumerate(releases):
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        pub_str = rel.get("published_at") or rel.get("created_at")
        pub_dt = _parse_iso(pub_str)
        rel_summary = {
            "tagName": rel.get("tag_name") or "",
            "name": (rel.get("name") or rel.get("tag_name") or "")[:120],
            "publishedAt": pub_str,
            "prerelease": bool(rel.get("prerelease", False)),
            "url": rel.get("html_url") or "",
            "notesExcerpt": _redact_pii((rel.get("body") or "").replace("\r", " ").replace("\n", " ")[:240]),
        }
        if latest_release is None or idx == 0:
            latest_release = rel_summary
        if pub_dt and pub_dt >= cutoff:
            recent_releases.append(rel_summary)

    pain_point_summary: dict[str, Any] | None = None
    hot_issue_count = 0
    if include_pain_points:
        category_counts: Counter[str] = Counter()
        scored_issues: list[dict[str, Any]] = []
        for issue in issues:
            if not isinstance(issue, dict) or "pull_request" in issue:
                continue
            title = _redact_pii(str(issue.get("title") or ""))
            body = _redact_pii(str(issue.get("body") or ""))
            labels = [
                str(lbl.get("name", ""))
                for lbl in (issue.get("labels") or [])
                if isinstance(lbl, dict) and lbl.get("name")
            ]
            comments = int(issue.get("comments") or 0)
            reactions_obj = issue.get("reactions") or {}
            reactions = int(reactions_obj.get("total_count") or 0) if isinstance(reactions_obj, dict) else 0
            heat_score = comments + (reactions * 2)
            if heat_score >= 5:
                hot_issue_count += 1

            category = classify_pain_point(title, labels, body)
            category_counts[category] += 1
            scored_issues.append(
                {
                    "number": issue.get("number"),
                    "title": title[:160],
                    "url": issue.get("html_url") or "",
                    "category": category,
                    "labels": labels[:8],
                    "comments": comments,
                    "reactions": reactions,
                    "heatScore": heat_score,
                    "updatedAt": issue.get("updated_at"),
                }
            )

        scored_issues.sort(key=lambda x: x["heatScore"], reverse=True)
        top_category = category_counts.most_common(1)[0][0] if category_counts else None
        pain_point_summary = {
            "sampledOpenIssues": len(scored_issues),
            "highHeatIssues": hot_issue_count,
            "topCategory": top_category,
            "categoryCounts": dict(category_counts),
            "topIssues": scored_issues[:8],
        }

    # Composite velocity score (0-100): star scale + push recency + release cadence + issue heat.
    star_component = min(40.0, math.log10(max(1, stars)) * 7.5)
    push_component = max(0.0, 25.0 - min(25.0, days_since_push * 1.2))
    release_component = min(20.0, len(recent_releases) * 5.0)
    issue_component = min(15.0, hot_issue_count * 2.5)
    velocity_score = round(min(100.0, star_component + push_component + release_component + issue_component), 2)

    license_obj = repo.get("license")
    license_spdx = license_obj.get("spdx_id") if isinstance(license_obj, dict) else None

    result: dict[str, Any] = {
        "repository": repo.get("full_name") or slug,
        "url": repo.get("html_url") or f"https://github.com/{slug}",
        "status": "analyzed",
        "description": _redact_pii(str(repo.get("description") or ""))[:280],
        "language": repo.get("language"),
        "license": license_spdx,
        "topics": list((repo.get("topics") or [])[:12]),
        "archived": bool(repo.get("archived", False)),
        "stars": stars,
        "forks": forks,
        "openIssuesCount": open_issues,
        "pushedAt": pushed_at,
        "lookbackDays": lookback_days,
        "recentReleasesCount": len(recent_releases),
        "latestRelease": latest_release,
        "velocityScore": velocity_score,
        "analyzedAt": ref_now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if pain_point_summary is not None:
        result["painPointSummary"] = pain_point_summary
    return result
