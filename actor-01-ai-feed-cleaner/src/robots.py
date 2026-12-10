"""Robots.txt compliance checker with per-origin caching."""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser


class RobotsComplianceChecker:
    """Checks robots.txt permissions politely before fetching any target URL."""

    def __init__(
        self,
        *,
        user_agent: str,
        fetcher: Callable[[str], tuple[int, str]] | None = None,
    ) -> None:
        self._user_agent = user_agent
        self._fetcher = fetcher
        self._cache: dict[str, RobotFileParser | None] = {}

    def is_allowed(self, target_url: str) -> bool:
        parsed = urlparse(target_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._cache:
            self._cache[origin] = self._load_parser(f"{origin}/robots.txt")

        parser = self._cache[origin]
        if parser is None:
            # Missing or unreachable robots.txt does not disallow public access.
            return True
        return parser.can_fetch(self._user_agent, target_url)

    def _load_parser(self, robots_url: str) -> RobotFileParser | None:
        if self._fetcher is None:
            return None
        try:
            status_code, body = self._fetcher(robots_url)
        except Exception:
            return None
        if status_code >= 400 or not body:
            return None
        parser = RobotFileParser()
        parser.parse(body.splitlines())
        return parser
