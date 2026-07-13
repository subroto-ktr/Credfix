"""Monetary rounding helpers. All amounts are decimal.Decimal, never float."""
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def quantize_money(amount: Decimal) -> Decimal:
    """Round a decimal amount to the nearest cent."""
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)
