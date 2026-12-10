"""Input validation for GitHub Velocity & Pain-Point Radar."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class InputValidationError(ValueError):
    """Raised when Actor input fails schema or safety validation."""


@dataclass(frozen=True)
class RadarActorInput:
    repositories: list[str]
    search_query: str
    max_search_repos: int
    lookback_days: int
    max_issues_per_repo: int
    max_releases_per_repo: int
    include_pain_points: bool
    timeout_secs: int
    github_token: str


def normalize_repo_slug(raw_repo: Any) -> str:
    """Normalize 'owner/repo' or 'https://github.com/owner/repo' into 'owner/repo'."""
    if not isinstance(raw_repo, str):
        raise InputValidationError("Each repository entry must be a string.")
    text = raw_repo.strip()
    if not text:
        raise InputValidationError("Repository string cannot be empty.")

    if text.startswith(("http://", "https://")):
        parsed = urlparse(text)
        if parsed.hostname not in {"github.com", "www.github.com"}:
            raise InputValidationError(f"Only github.com URLs are supported, got: {text}")
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) < 2:
            raise InputValidationError(f"Invalid GitHub repository URL: {text}")
        slug = f"{parts[0]}/{parts[1]}"
        if slug.endswith(".git"):
            slug = slug[:-4]
    else:
        slug = text.strip("/")
        if slug.endswith(".git"):
            slug = slug[:-4]

    if not REPO_SLUG_RE.match(slug) or ".." in slug:
        raise InputValidationError(f"Invalid repository format '{raw_repo}'. Expected 'owner/repo'.")
    return slug


def _parse_int_bound(raw: Any, name: str, default: int, minimum: int, maximum: int) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InputValidationError(f"'{name}' must be an integer.")
    if raw < minimum or raw > maximum:
        raise InputValidationError(f"'{name}' must be between {minimum} and {maximum}, got {raw}.")
    return raw


def validate_actor_input(raw_input: dict[str, Any] | None) -> RadarActorInput:
    """Validate and normalize raw GitHub Velocity Radar input."""
    if raw_input is None:
        raw_input = {}
    if not isinstance(raw_input, dict):
        raise InputValidationError("Actor input must be a JSON object.")

    raw_repos = raw_input.get("repositories") or []
    if not isinstance(raw_repos, list):
        raise InputValidationError("'repositories' must be an array of 'owner/repo' strings.")

    repos: list[str] = []
    seen: set[str] = set()
    for item in raw_repos:
        slug = normalize_repo_slug(item)
        key = slug.lower()
        if key not in seen:
            seen.add(key)
            repos.append(slug)

    search_query = raw_input.get("searchQuery", "")
    if not isinstance(search_query, str):
        raise InputValidationError("'searchQuery' must be a string.")
    search_query = search_query.strip()

    if not repos and not search_query:
        raise InputValidationError("Provide at least one repository in 'repositories' or a 'searchQuery'.")

    include_pain_points = raw_input.get("includePainPoints", True)
    if not isinstance(include_pain_points, bool):
        raise InputValidationError("'includePainPoints' must be a boolean.")

    github_token = raw_input.get("githubToken", "")
    if not isinstance(github_token, str):
        raise InputValidationError("'githubToken' must be a string.")

    return RadarActorInput(
        repositories=repos,
        search_query=search_query,
        max_search_repos=_parse_int_bound(raw_input.get("maxSearchRepos"), "maxSearchRepos", 5, 1, 25),
        lookback_days=_parse_int_bound(raw_input.get("lookbackDays"), "lookbackDays", 14, 1, 90),
        max_issues_per_repo=_parse_int_bound(raw_input.get("maxIssuesPerRepo"), "maxIssuesPerRepo", 25, 5, 50),
        max_releases_per_repo=_parse_int_bound(
            raw_input.get("maxReleasesPerRepo"), "maxReleasesPerRepo", 5, 1, 20
        ),
        include_pain_points=include_pain_points,
        timeout_secs=_parse_int_bound(raw_input.get("timeoutSecs"), "timeoutSecs", 15, 3, 30),
        github_token=github_token.strip(),
    )
