# Usage-Based Billing System

A small billing engine that records per-user, per-resource usage and turns it
into invoices, with pricing rules that are data-driven and swappable without
touching the calculation code.

## Running it

```bash
cd billing_system
python3 main.py          # driver: 2 users, 3 services, one invoice each
python3 -m unittest test_billing.py -v   # 14 unit tests
```

Requires Python 3.10+ (standard library only, no third-party dependencies).

## Module layout

```
models.py      UsageEvent — the record shape for a single usage measurement
store.py       UsageStore interface + InMemoryUsageStore
pricing.py     PricingStrategy interface, the built-in strategies, and the
               name -> builder registry used to construct them from config
config.py      Loads pricing_config.json
invoice.py     InvoiceGenerator — turns stored usage + pricing config into
               an Invoice (line items, subtotals, total)
money.py       Decimal cent-rounding helper
```

Each layer only depends on the interfaces below it:

```
main.py / extend_demo.py
        |
     invoice.py  -->  pricing.py (PricingStrategy, build_strategy)
        |
     store.py (UsageStore)
```

`invoice.py` never imports a concrete strategy class and never branches on
strategy type — it only calls `build_strategy(config)` and
`strategy.calculate(quantity)`. That's what makes pricing logic replaceable
without changing invoice assembly.

## Pricing models

Configured externally in [`pricing_config.json`](pricing_config.json), not
hardcoded:

- **`flat`** — `charge = quantity * rate_per_unit`
- **`tiered`** — cumulative rate bands (`upto` is the running total where a
  band ends; the last band has `upto: null` for "and beyond")
- **`subscription_overage`** — `base_fee + max(0, quantity - included_quantity) * overage_rate`
