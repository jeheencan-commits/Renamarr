"""Persistent daily request counters for provider quotas."""
from __future__ import annotations

from datetime import UTC, date, datetime

from renamerr.database import Database
from renamerr.messages import MESSAGES
from renamerr.transport import QuotaExceeded


class DailyUsageCounter:
    """Atomically count provider requests by UTC date."""

    def __init__(
        self,
        provider: str,
        *,
        daily_limit: int,
        database: Database | None = None,
        today: date | None = None,
    ) -> None:
        if daily_limit < 1:
            raise ValueError("A provider daily limit must be positive.")
        self.provider = provider
        self.daily_limit = daily_limit
        self.database = database or Database()
        self.database.initialize()
        self._today = today

    @property
    def usage_date(self) -> str:
        current = self._today or datetime.now(UTC).date()
        return current.isoformat()

    def used_today(self) -> int:
        with self.database.connection() as connection:
            row = connection.execute(
                """
                SELECT request_count FROM provider_usage
                WHERE provider = ? AND usage_date = ?
                """,
                (self.provider, self.usage_date),
            ).fetchone()
        return int(row["request_count"]) if row else 0

    def remaining_today(self) -> int:
        return max(0, self.daily_limit - self.used_today())

    def consume(self) -> int:
        """Record one outbound request or raise before exceeding the daily quota."""
        with self.database.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT request_count FROM provider_usage
                WHERE provider = ? AND usage_date = ?
                """,
                (self.provider, self.usage_date),
            ).fetchone()
            current = int(row["request_count"]) if row else 0
            if current >= self.daily_limit:
                raise QuotaExceeded(
                    MESSAGES["hardcover_quota_exceeded"].format(
                        limit=self.daily_limit
                    )
                )
            next_count = current + 1
            connection.execute(
                """
                INSERT INTO provider_usage(provider, usage_date, request_count)
                VALUES (?, ?, ?)
                ON CONFLICT(provider, usage_date) DO UPDATE SET
                    request_count = excluded.request_count
                """,
                (self.provider, self.usage_date, next_count),
            )
        return next_count
