"""Pricing strategy layer.

Each billing type is a class implementing PricingStrategy. Strategies are
registered under a name via `register_strategy` and instantiated at runtime
from external configuration by `build_strategy`. The invoice engine only
ever calls `strategy.calculate(quantity)` -- it has no knowledge of which
concrete strategy it is talking to, so adding a new billing type never
requires touching this dispatch or the invoice code.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable


class PricingStrategy(ABC):
    """Computes the total charge for a total quantity consumed in a period."""

    @abstractmethod
    def calculate(self, quantity: Decimal) -> Decimal:
        ...


class FlatRateStrategy(PricingStrategy):
    """e.g. $0.02 per GB-hour of storage."""

    def __init__(self, rate_per_unit: Decimal) -> None:
        self.rate_per_unit = rate_per_unit

    def calculate(self, quantity: Decimal) -> Decimal:
        return quantity * self.rate_per_unit


@dataclass(frozen=True)
class Tier:
    """A rate band applying to usage up to a cumulative threshold.

    `upto` is the cumulative quantity where this band ends (None for the
    final, uncapped band).
    """

    upto: Decimal | None
    rate: Decimal


class TieredStrategy(PricingStrategy):
    """e.g. first 100 hours at $0.10, next 900 at $0.08, beyond at $0.05."""

    def __init__(self, tiers: list[Tier]) -> None:
        self.tiers = tiers

    def calculate(self, quantity: Decimal) -> Decimal:
        remaining = quantity
        floor = Decimal(0)
        charge = Decimal(0)
        for tier in self.tiers:
            if remaining <= 0:
                break
            band_capacity = tier.upto - floor if tier.upto is not None else remaining
            band_quantity = min(remaining, band_capacity)
            charge += band_quantity * tier.rate
            remaining -= band_quantity
            if tier.upto is not None:
                floor = tier.upto
        return charge


class SubscriptionOverageStrategy(PricingStrategy):
    """e.g. $50/month includes 1,000,000 API calls, then $0.001 each."""

    def __init__(self, base_fee: Decimal, included_quantity: Decimal, overage_rate: Decimal) -> None:
        self.base_fee = base_fee
        self.included_quantity = included_quantity
        self.overage_rate = overage_rate

    def calculate(self, quantity: Decimal) -> Decimal:
        overage = max(Decimal(0), quantity - self.included_quantity)
        return self.base_fee + overage * self.overage_rate


StrategyBuilder = Callable[[dict], PricingStrategy]
_REGISTRY: dict[str, StrategyBuilder] = {}


def register_strategy(name: str) -> Callable[[StrategyBuilder], StrategyBuilder]:
    """Decorator registering a config -> PricingStrategy builder under `name`."""

    def decorator(builder: StrategyBuilder) -> StrategyBuilder:
        if name in _REGISTRY:
            raise ValueError(f"Pricing strategy already registered: {name!r}")
        _REGISTRY[name] = builder
        return builder

    return decorator


def build_strategy(config: dict) -> PricingStrategy:
    """Instantiate the strategy named by config['type'], seeded from config['params']."""
    strategy_type = config["type"]
    try:
        builder = _REGISTRY[strategy_type]
    except KeyError:
        raise ValueError(f"Unknown pricing strategy type: {strategy_type!r}") from None
    return builder(config["params"])


def parse_tiers(raw_tiers: list[dict]) -> list[Tier]:
    """Shared helper for any strategy config that includes a `tiers` list."""
    return [
        Tier(
            upto=Decimal(str(t["upto"])) if t.get("upto") is not None else None,
            rate=Decimal(str(t["rate"])),
        )
        for t in raw_tiers
    ]


@register_strategy("flat")
def _build_flat(params: dict) -> PricingStrategy:
    return FlatRateStrategy(rate_per_unit=Decimal(str(params["rate_per_unit"])))


@register_strategy("tiered")
def _build_tiered(params: dict) -> PricingStrategy:
    return TieredStrategy(tiers=parse_tiers(params["tiers"]))


@register_strategy("subscription_overage")
def _build_subscription_overage(params: dict) -> PricingStrategy:
    return SubscriptionOverageStrategy(
        base_fee=Decimal(str(params["base_fee"])),
        included_quantity=Decimal(str(params["included_quantity"])),
        overage_rate=Decimal(str(params["overage_rate"])),
    )
