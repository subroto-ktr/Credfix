"""Standard-library unit tests covering tier arithmetic, period boundaries,
out-of-order ingestion, and invoice rounding correctness.
"""
from __future__ import annotations

import unittest
from datetime import datetime
from decimal import Decimal

from invoice  import InvoiceGenerator
from models import UsageEvent
from pricing import FlatRateStrategy, SubscriptionOverageStrategy, Tier, TieredStrategy
from store import InMemoryUsageStore


class TestFlatRateStrategy(unittest.TestCase):
    def test_charge_is_quantity_times_rate(self) -> None:
        strategy = FlatRateStrategy(rate_per_unit=Decimal("0.02"))
        self.assertEqual(strategy.calculate(Decimal("500")), Decimal("10.00"))


class TestTieredStrategy(unittest.TestCase):
    def setUp(self) -> None:
        self.strategy = TieredStrategy(
            tiers=[
                Tier(upto=Decimal("100"), rate=Decimal("0.10")),
                Tier(upto=Decimal("1000"), rate=Decimal("0.08")),
                Tier(upto=None, rate=Decimal("0.05")),
            ]
        )

    def test_usage_within_first_tier(self) -> None:
        self.assertEqual(self.strategy.calculate(Decimal("60")), Decimal("6.00"))

    def test_usage_exactly_at_a_tier_boundary(self) -> None:
        # 100 units should be billed entirely at the first tier's rate.
        self.assertEqual(self.strategy.calculate(Decimal("100")), Decimal("10.00"))

    def test_usage_spanning_all_three_tiers(self) -> None:
        # 100 * 0.10 + 900 * 0.08 + 150 * 0.05 = 10 + 72 + 7.5
        self.assertEqual(self.strategy.calculate(Decimal("1150")), Decimal("89.50"))

    def test_zero_usage_is_free(self) -> None:
        self.assertEqual(self.strategy.calculate(Decimal("0")), Decimal("0"))


class TestSubscriptionOverageStrategy(unittest.TestCase):
    def setUp(self) -> None:
        self.strategy = SubscriptionOverageStrategy(
            base_fee=Decimal("50.00"),
            included_quantity=Decimal("1000000"),
            overage_rate=Decimal("0.001"),
        )

    def test_usage_under_the_included_quota_only_pays_base_fee(self) -> None:
        self.assertEqual(self.strategy.calculate(Decimal("400000")), Decimal("50.00"))

    def test_usage_over_quota_is_billed_at_overage_rate(self) -> None:
        self.assertEqual(self.strategy.calculate(Decimal("1200000")), Decimal("250.00"))

    def test_usage_exactly_at_quota_has_no_overage(self) -> None:
        self.assertEqual(self.strategy.calculate(Decimal("1000000")), Decimal("50.00"))


class TestUsageStorePeriodFiltering(unittest.TestCase):
    def test_period_end_is_exclusive_and_start_is_inclusive(self) -> None:
        store = InMemoryUsageStore()
        start = datetime(2026, 6, 1)
        end = datetime(2026, 7, 1)
        # Recorded out of order on purpose.
        store.record_many(
            [
                UsageEvent("alice", "r1", "storage", Decimal("1"), "GB-hour", end),  # excluded: at end
                UsageEvent("alice", "r1", "storage", Decimal("2"), "GB-hour", datetime(2026, 6, 15)),
                UsageEvent("alice", "r1", "storage", Decimal("3"), "GB-hour", start),  # included: at start
                UsageEvent("alice", "r1", "storage", Decimal("4"), "GB-hour", datetime(2026, 5, 31)),  # excluded
            ]
        )
        results = store.query("alice", start, end)
        self.assertEqual(sorted(e.quantity for e in results), [Decimal("2"), Decimal("3")])

    def test_query_does_not_depend_on_insertion_order(self) -> None:
        start = datetime(2026, 6, 1)
        end = datetime(2026, 7, 1)
        events = [
            UsageEvent("alice", "r1", "storage", Decimal("1"), "GB-hour", datetime(2026, 6, 20)),
            UsageEvent("alice", "r1", "storage", Decimal("2"), "GB-hour", datetime(2026, 6, 5)),
            UsageEvent("alice", "r1", "storage", Decimal("3"), "GB-hour", datetime(2026, 6, 10)),
        ]

        forward_store = InMemoryUsageStore()
        forward_store.record_many(events)

        reversed_store = InMemoryUsageStore()
        reversed_store.record_many(reversed(events))

        forward_total = sum((e.quantity for e in forward_store.query("alice", start, end)), Decimal(0))
        reversed_total = sum((e.quantity for e in reversed_store.query("alice", start, end)), Decimal(0))
        self.assertEqual(forward_total, reversed_total)


class TestInvoiceGeneration(unittest.TestCase):
    def setUp(self) -> None:
        self.pricing_config = {
            "storage": {"type": "flat", "params": {"rate_per_unit": "0.02"}},
            "compute": {
                "type": "tiered",
                "params": {
                    "tiers": [
                        {"upto": "100", "rate": "0.10"},
                        {"upto": "1000", "rate": "0.08"},
                        {"upto": None, "rate": "0.05"},
                    ]
                },
            },
            "api-calls": {
                "type": "subscription_overage",
                "params": {"base_fee": "50.00", "included_quantity": "1000000", "overage_rate": "0.001"},
            },
        }
        self.store = InMemoryUsageStore()
        self.store.record_many(
            [
                UsageEvent("alice", "bucket-1", "storage", Decimal("500"), "GB-hour", datetime(2026, 6, 15)),
                UsageEvent("alice", "cluster-A", "compute", Decimal("250"), "hour", datetime(2026, 6, 2)),
                UsageEvent("alice", "cluster-B", "compute", Decimal("900"), "hour", datetime(2026, 6, 10)),
                UsageEvent("alice", "gateway-1", "api-calls", Decimal("1200000"), "call", datetime(2026, 6, 5)),
                UsageEvent("alice", "bucket-1", "storage", Decimal("999"), "GB-hour", datetime(2026, 7, 5)),
            ]
        )
        self.generator = InvoiceGenerator(self.store, self.pricing_config)

    def test_total_matches_sum_of_subtotals(self) -> None:
        invoice = self.generator.generate("alice", datetime(2026, 6, 1), datetime(2026, 7, 1))
        self.assertEqual(invoice.total, sum((s.amount for s in invoice.subtotals), Decimal(0)))

    def test_line_items_for_a_service_sum_to_its_subtotal(self) -> None:
        invoice = self.generator.generate("alice", datetime(2026, 6, 1), datetime(2026, 7, 1))
        compute_subtotal = next(s for s in invoice.subtotals if s.service_type == "compute").amount
        compute_line_total = sum(
            (item.amount for item in invoice.line_items if item.service_type == "compute"), Decimal(0)
        )
        self.assertEqual(compute_subtotal, compute_line_total)

    def test_events_outside_the_period_are_excluded(self) -> None:
        invoice = self.generator.generate("alice", datetime(2026, 6, 1), datetime(2026, 7, 1))
        storage_item = next(item for item in invoice.line_items if item.service_type == "storage")
        self.assertEqual(storage_item.quantity, Decimal("500"))

    def test_expected_total_for_the_seeded_period(self) -> None:
        invoice = self.generator.generate("alice", datetime(2026, 6, 1), datetime(2026, 7, 1))
        # storage 10.00 + compute 89.50 + api-calls 250.00
        self.assertEqual(invoice.total, Decimal("349.50"))


if __name__ == "__main__":
    unittest.main()
