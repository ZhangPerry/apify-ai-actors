"""Official public GitHub REST API v3 client with rate-limit compliance."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


class GitHubRateLimitError(RuntimeError):
    """Raised when GitHub REST API signals rate-limit exhaustion."""


class GitHubRepoNotFoundError(RuntimeError):
    """Raised when a repository does not exist or is private (404)."""


def default_api_transport(
    url: str,
    headers: dict[str, str],
    timeout_secs: int,
) -> tuple[int, dict[str, str], Any]:
    """Execute HTTP GET against GitHub REST API and return (status, headers, parsed_json)."""
    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=timeout_secs) as resp:
            status = getattr(resp, "status", 200)
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            return status, resp_headers, payload
    except HTTPError as exc:
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        raw = exc.read().decode("utf-8", errors="replace") if exc.fp else "{}"
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"message": raw}
        return exc.code, resp_headers, payload
    except URLError as exc:
        raise RuntimeError(f"Network error calling GitHub API {url}: {exc.reason}") from exc


class PublicGitHubClient:
    """Polite, read-only public GitHub API client."""

    BASE_URL = "https://api.github.com"

    def __init__(
        self,
        *,
        github_token: str = "",
        timeout_secs: int = 15,
        transport: Callable[[str, dict[str, str], int], tuple[int, dict[str, str], Any]] | None = None,
    ) -> None:
        self._token = github_token.strip()
        self._timeout = timeout_secs
        self._transport = transport or default_api_transport

    def _headers(self) -> dict[str, str]:
        headers = {
            "User-Agent": "Apify-GitHub-Velocity-Radar/1.0 (+https://apify.com)",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _get_json(self, path: str) -> Any:
        url = f"{self.BASE_URL}{path}"
        status, resp_headers, payload = self._transport(url, self._headers(), self._timeout)
        remaining = resp_headers.get("x-ratelimit-remaining")
        if status in (403, 429) and (remaining == "0" or "rate limit" in str(payload).lower()):
            raise GitHubRateLimitError("GitHub public API rate limit reached; halting politely.")
        if status == 404:
            raise GitHubRepoNotFoundError(f"Repository resource not found or private: {path}")
        if status >= 400:
            msg = payload.get("message", f"HTTP {status}") if isinstance(payload, dict) else f"HTTP {status}"
            raise RuntimeError(f"GitHub API error ({status}) for {path}: {msg}")
        return payload

    def search_repositories(self, query: str, max_repos: int) -> list[str]:
        encoded = quote(query, safe="")
        data = self._get_json(f"/search/repositories?q={encoded}&sort=stars&order=desc&per_page={max_repos}")
        items = data.get("items", []) if isinstance(data, dict) else []
        return [item["full_name"] for item in items[:max_repos] if isinstance(item, dict) and item.get("full_name")]

    def fetch_repo_bundle(
        self,
        slug: str,
        *,
        max_releases: int,
        max_issues: int,
        include_pain_points: bool,
    ) -> dict[str, Any]:
        repo_meta = self._get_json(f"/repos/{slug}")
        releases = self._get_json(f"/repos/{slug}/releases?per_page={max_releases}")
        issues: list[dict[str, Any]] = []
        if include_pain_points:
            # Fetch extra items so PR filtering still yields enough pure issues.
            fetch_count = min(100, max_issues * 2)
            raw_issues = self._get_json(
                f"/repos/{slug}/issues?state=open&sort=comments&direction=desc&per_page={fetch_count}"
            )
            if isinstance(raw_issues, list):
                issues = [i for i in raw_issues if isinstance(i, dict) and "pull_request" not in i][:max_issues]
        return {
            "repo": repo_meta if isinstance(repo_meta, dict) else {},
            "releases": releases if isinstance(releases, list) else [],
            "issues": issues,
        }
