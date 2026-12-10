"""Apify 2026 Pay-Per-Event (PPE) billing adapter for llms.txt & Sitemap Bundler."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any


@dataclass
class ChargeStatus:
    charged_count: int
    event_charge_limit_reached: bool
    chargeable_within_limit: dict[str, int | None] = field(default_factory=dict)


class LocalPPETracker:
    """Standalone PPE simulator aligned with Apify ChargingManager semantics."""

    def __init__(
        self,
        event_prices: dict[str, Decimal],
        *,
        max_total_charge_usd: Decimal | None = None,
        test_log_dir: Path | None = None,
    ) -> None:
        self._prices = {k: Decimal(str(v)) for k, v in event_prices.items()}
        self._max_budget = max_total_charge_usd
        self._test_log_dir = test_log_dir
        self._total_charged = Decimal("0")
        self.event_counts: dict[str, int] = {k: 0 for k in self._prices}
        self._seen_keys: set[str] = set()

    @classmethod
    def from_ppe_file(cls, ppe_path: Path, *, max_total_charge_usd: Decimal | None = None) -> "LocalPPETracker":
        raw = json.loads(ppe_path.read_text(encoding="utf-8"))
        prices: dict[str, Decimal] = {}
        if isinstance(raw, dict):
            for event_name, cfg in raw.items():
                prices[event_name] = Decimal(str(cfg["eventPriceUsd"]))
        elif isinstance(raw, list):
            for entry in raw:
                for event_name, cfg in entry.items():
                    prices[event_name] = Decimal(str(cfg["eventPriceUsd"]))

        test_mode = os.environ.get("ACTOR_TEST_PAY_PER_EVENT", "").lower() in {"1", "true", "yes"}
        log_dir = Path("storage/datasets/charging-log") if test_mode else None
        if max_total_charge_usd is None and os.environ.get("APIFY_MAX_TOTAL_CHARGE_USD"):
            max_total_charge_usd = Decimal(os.environ["APIFY_MAX_TOTAL_CHARGE_USD"])
        return cls(prices, max_total_charge_usd=max_total_charge_usd, test_log_dir=log_dir)

    def calculate_total_charged_amount(self) -> Decimal:
        return self._total_charged

    def calculate_max_event_charge_count_within_limit(self, event_name: str) -> int | None:
        if self._max_budget is None:
            return None
        price = self._prices.get(event_name, Decimal("0"))
        if price <= 0:
            return None
        remaining = self._max_budget - self._total_charged
        if remaining < price:
            return 0
        return int(remaining // price)

    async def charge(
        self,
        event_name: str,
        *,
        count: int = 1,
        idempotency_key: str | None = None,
    ) -> ChargeStatus:
        if count <= 0:
            return ChargeStatus(charged_count=0, event_charge_limit_reached=False)
        if idempotency_key and idempotency_key in self._seen_keys:
            return ChargeStatus(charged_count=0, event_charge_limit_reached=False)

        price = self._prices.get(event_name, Decimal("0"))
        max_allowed = self.calculate_max_event_charge_count_within_limit(event_name)
        if max_allowed is None:
            actual_count = count
            limit_reached = False
        else:
            actual_count = min(count, max_allowed)
            limit_reached = actual_count < count or (max_allowed - actual_count) == 0

        if actual_count > 0:
            if idempotency_key:
                self._seen_keys.add(idempotency_key)
            self._total_charged += price * actual_count
            self.event_counts[event_name] = self.event_counts.get(event_name, 0) + actual_count
            self._write_test_log(event_name, actual_count, price * actual_count)

        remaining_map = {
            k: self.calculate_max_event_charge_count_within_limit(k) for k in self._prices
        }
        return ChargeStatus(
            charged_count=actual_count,
            event_charge_limit_reached=limit_reached,
            chargeable_within_limit=remaining_map,
        )

    def _write_test_log(self, event_name: str, count: int, amount: Decimal) -> None:
        if self._test_log_dir is None:
            return
        self._test_log_dir.mkdir(parents=True, exist_ok=True)
        idx = sum(self.event_counts.values())
        entry = {
            "eventName": event_name,
            "chargedCount": count,
            "amountUsd": str(amount),
            "totalChargedUsd": str(self._total_charged),
        }
        (self._test_log_dir / f"{idx:06d}.json").write_text(
            json.dumps(entry, indent=2), encoding="utf-8"
        )


class ApifySDKPPEAdapter:
    """Thin defensive wrapper over official apify.Actor charging APIs."""

    def __init__(self, actor_cls: Any) -> None:
        self._actor = actor_cls
        self.event_counts: dict[str, int] = {}

    def calculate_max_event_charge_count_within_limit(self, event_name: str) -> int | None:
        try:
            manager = self._actor.get_charging_manager()
            return manager.calculate_max_event_charge_count_within_limit(event_name)
        except Exception:
            return None

    def calculate_total_charged_amount(self) -> Decimal:
        try:
            manager = self._actor.get_charging_manager()
            return Decimal(str(manager.calculate_total_charged_amount()))
        except Exception:
            return Decimal("0")

    async def charge(
        self,
        event_name: str,
        *,
        count: int = 1,
        idempotency_key: str | None = None,
    ) -> ChargeStatus:
        res = await self._actor.charge(
            event_name=event_name,
            count=count,
            idempotency_key=idempotency_key,
        )
        self.event_counts[event_name] = self.event_counts.get(event_name, 0) + int(res.charged_count)
        return ChargeStatus(
            charged_count=int(res.charged_count),
            event_charge_limit_reached=bool(res.event_charge_limit_reached),
            chargeable_within_limit=dict(getattr(res, "chargeable_within_limit", {}) or {}),
        )
