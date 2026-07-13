"""Domain model for the billing system."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class UsageEvent:
    """A single unit of measured usage, scoped to one user and one resource."""

    user_id: str
    resource_id: str
    service_type: str
    quantity: Decimal
    unit: str
    timestamp: datetime
