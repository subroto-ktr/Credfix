"""Usage ingestion and storage, decoupled from pricing and invoicing.

Events may arrive in any order. Correctness never depends on insertion
order: querying filters by timestamp and aggregation is done with
order-independent sums, so an out-of-order event stream produces the same
invoice as a sorted one.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Iterable

from models import UsageEvent


class UsageStore(ABC):
    """Storage interface for usage events"""

    @abstractmethod
    def record(self, event: UsageEvent) -> None:
        ...

    @abstractmethod
    def query(self, user_id: str, start: datetime, end: datetime) -> list[UsageEvent]:
        """Return this user's events with start <= timestamp < end."""


class InMemoryUsageStore(UsageStore):
    """Process-local usage store. Not persisted"""

    def __init__(self) -> None:
        self._events_by_user: dict[str, list[UsageEvent]] = {}

    def record(self, event: UsageEvent) -> None:
        self._events_by_user.setdefault(event.user_id, []).append(event)

    def record_many(self, events: Iterable[UsageEvent]) -> None:
        for event in events:
            self.record(event)

    def query(self, user_id: str, start: datetime, end: datetime) -> list[UsageEvent]:
        events = self._events_by_user.get(user_id, [])
        return [e for e in events if start <= e.timestamp < end]
