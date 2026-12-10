"""Robots.txt compliance & Sitemap discovery helper."""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser


def extract_sitemaps_from_robots(robots_body: str, origin: str) -> list[str]:
    """Extract Sitemap URLs declared inside robots.txt."""
    sitemaps: list[str] = []
    seen: set[str] = set()
    for line in robots_body.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("sitemap:"):
            raw_loc = stripped.split(":", 1)[1].strip()
            if raw_loc:
                resolved = urljoin(f"{origin}/", raw_loc)
                if resolved not in seen:
                    seen.add(resolved)
                    sitemaps.append(resolved)
    return sitemaps


class RobotsComplianceChecker:
    """Checks robots.txt permissions and exposes discovered Sitemap URLs."""

    def __init__(
        self,
        *,
        user_agent: str,
        fetcher: Callable[[str], tuple[int, str]] | None = None,
    ) -> None:
        self._user_agent = user_agent
        self._fetcher = fetcher
        self._cache: dict[str, RobotFileParser | None] = {}
        self._sitemaps: dict[str, list[str]] = {}

    def _ensure_loaded(self, origin: str) -> None:
        if origin in self._cache:
            return
        robots_url = f"{origin}/robots.txt"
        if self._fetcher is None:
            self._cache[origin] = None
            self._sitemaps[origin] = []
            return
        try:
            status_code, body = self._fetcher(robots_url)
        except Exception:
            self._cache[origin] = None
            self._sitemaps[origin] = []
            return
        if status_code >= 400 or not body:
            self._cache[origin] = None
            self._sitemaps[origin] = []
            return
        parser = RobotFileParser()
        parser.parse(body.splitlines())
        self._cache[origin] = parser
        self._sitemaps[origin] = extract_sitemaps_from_robots(body, origin)

    def is_allowed(self, target_url: str) -> bool:
        parsed = urlparse(target_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        self._ensure_loaded(origin)
        parser = self._cache[origin]
        if parser is None:
            return True
        return parser.can_fetch(self._user_agent, target_url)

    def get_sitemaps(self, origin: str) -> list[str]:
        self._ensure_loaded(origin)
        return list(self._sitemaps.get(origin, []))
