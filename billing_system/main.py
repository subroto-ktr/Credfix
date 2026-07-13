"""Driver: two users, three services (one per pricing model), one invoice.

Usage events are recorded out of order on purpose to demonstrate that
correctness does not depend on insertion order.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from config import load_pricing_config
from invoice import Invoice, InvoiceGenerator
from models import UsageEvent
from store import InMemoryUsageStore

CONFIG_PATH = "pricing_config.json"


def dt(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def seed_usage(store: InMemoryUsageStore) -> None:
    events = [
        # alice - storage (flat), out of period on purpose (July, excluded below)
        UsageEvent("alice", "bucket-1", "storage", Decimal("100"), "GB-hour", dt("2026-07-01T00:00:00")),
        # alice - storage (flat), in period
        UsageEvent("alice", "bucket-1", "storage", Decimal("500"), "GB-hour", dt("2026-06-15T00:00:00")),
        # alice - compute (tiered), spread across two resources, arriving out of order
        UsageEvent("alice", "cluster-A", "compute", Decimal("200"), "hour", dt("2026-06-20T00:00:00")),
        UsageEvent("alice", "cluster-B", "compute", Decimal("900"), "hour", dt("2026-06-10T00:00:00")),
        UsageEvent("alice", "cluster-A", "compute", Decimal("50"), "hour", dt("2026-06-02T00:00:00")),
        # alice - api-calls (subscription + overage), pushes past the included quota
        UsageEvent("alice", "gateway-1", "api-calls", Decimal("1200000"), "call", dt("2026-06-05T00:00:00")),
        # bob - storage only, same service as alice but priced independently per user
        UsageEvent("bob", "bucket-9", "storage", Decimal("50"), "GB-hour", dt("2026-06-18T00:00:00")),
    ]
    store.record_many(events)


def print_invoice(invoice: Invoice) -> None:
    print(f"Invoice for {invoice.user_id}: period [{invoice.period_start} - {invoice.period_end})")
    print("-" * 64)
    for item in invoice.line_items:
        print(f"  {item.service_type:<14} {item.resource_id:<12} {item.quantity:>10} {item.unit:<8} ${item.amount}")
    print("-" * 64)
    for subtotal in invoice.subtotals:
        print(f"  Subtotal [{subtotal.service_type}]: ${subtotal.amount}")
    print("-" * 64)
    print(f"  TOTAL: ${invoice.total}")
    print()


def main() -> None:
    store = InMemoryUsageStore()
    seed_usage(store)

    pricing_config = load_pricing_config(CONFIG_PATH)
    generator = InvoiceGenerator(store, pricing_config)

    period_start = dt("2026-06-01T00:00:00")
    period_end = dt("2026-07-01T00:00:00")  # exclusive: the July storage event above is excluded

    for user_id in ("alice", "bob"):
        invoice = generator.generate(user_id, period_start, period_end)
        print_invoice(invoice)


if __name__ == "__main__":
    main()
