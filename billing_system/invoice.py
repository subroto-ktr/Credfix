"""Invoice assembly: pulls usage from the store and prices it via the
pricing layer, but knows nothing about how quantities are stored or how
any individual strategy computes its charge.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from models import UsageEvent
from money import quantize_money
from pricing import build_strategy
from store import UsageStore


@dataclass(frozen=True)
class LineItem:
    resource_id: str
    service_type: str
    quantity: Decimal
    unit: str
    amount: Decimal


@dataclass(frozen=True)
class ServiceSubtotal:
    service_type: str
    amount: Decimal


@dataclass(frozen=True)
class Invoice:
    user_id: str
    period_start: datetime
    period_end: datetime
    line_items: list[LineItem]
    subtotals: list[ServiceSubtotal]
    total: Decimal


class InvoiceGenerator:
    def __init__(self, store: UsageStore, pricing_config: dict) -> None:
        self._store = store
        self._pricing_config = pricing_config

    def generate(self, user_id: str, start: datetime, end: datetime) -> Invoice:
        events = self._store.query(user_id, start, end)

        events_by_service: dict[str, list[UsageEvent]] = defaultdict(list)
        for event in events:
            events_by_service[event.service_type].append(event)

        line_items: list[LineItem] = []
        subtotals: list[ServiceSubtotal] = []
        total = Decimal(0)

        for service_type, service_events in events_by_service.items():
            if service_type not in self._pricing_config:
                raise ValueError(f"No pricing configuration for service: {service_type!r}")

            strategy = build_strategy(self._pricing_config[service_type])
            service_quantity = sum((e.quantity for e in service_events), Decimal(0))
            service_amount = quantize_money(strategy.calculate(service_quantity))

            line_items.extend(self._allocate_line_items(service_events, service_quantity, service_amount))
            subtotals.append(ServiceSubtotal(service_type=service_type, amount=service_amount))
            total += service_amount

        return Invoice(
            user_id=user_id,
            period_start=start,
            period_end=end,
            line_items=line_items,
            subtotals=subtotals,
            total=total,
        )

    @staticmethod
    def _allocate_line_items(
        events: list[UsageEvent], service_quantity: Decimal, service_amount: Decimal
    ) -> list[LineItem]:
        """Split a service's aggregate charge across the resources that make it up.

        Tiered and subscription pricing apply to a user's total usage of a
        service, not to any one resource (the same way a cloud provider
        aggregates usage across resources before applying tiers), so a
        resource's line-item amount is its proportional share of the
        aggregate charge. The last resource absorbs the rounding remainder
        so line items always sum exactly to the service subtotal.
        """
        events_by_resource: dict[str, list[UsageEvent]] = defaultdict(list)
        for event in events:
            events_by_resource[event.resource_id].append(event)

        resource_ids = list(events_by_resource.keys())
        line_items: list[LineItem] = []
        allocated = Decimal(0)

        for index, resource_id in enumerate(resource_ids):
            resource_events = events_by_resource[resource_id]
            resource_quantity = sum((e.quantity for e in resource_events), Decimal(0))

            is_last = index == len(resource_ids) - 1
            if is_last:
                amount = service_amount - allocated
            else:
                share = (resource_quantity / service_quantity) if service_quantity else Decimal(0)
                amount = quantize_money(service_amount * share)
                allocated += amount

            line_items.append(
                LineItem(
                    resource_id=resource_id,
                    service_type=resource_events[0].service_type,
                    quantity=resource_quantity,
                    unit=resource_events[0].unit,
                    amount=amount,
                )
            )

        return line_items
