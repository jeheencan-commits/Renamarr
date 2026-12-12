"""SQLite-backed HTTP response cache."""

from __future__ import annotations

import time
from dataclasses import dataclass

from renamerr.database import Database


@dataclass(frozen=True, slots=True)
class CacheRecord:
    body: str
    fetched_at: int
    ttl: int

    def is_fresh(self, now: int | None = None) -> bool:
        current = int(time.time()) if now is None else now
        return current < self.fetched_at + self.ttl


class SQLiteCache:
    """Stores provider responses without credentials in the cache key."""

    def __init__(self, database: Database | None = None) -> None:
        self.database = database or Database()
        self.database.initialize()

    def get(self, provider: str, key: str) -> CacheRecord | None:
        with self.database.connection() as connection:
            row = connection.execute(
                """
                SELECT body, fetched_at, ttl
                FROM http_cache
                WHERE provider = ? AND key = ?
                """,
                (provider, key),
            ).fetchone()
        if row is None:
            return None
        return CacheRecord(
            body=str(row["body"]),
            fetched_at=int(row["fetched_at"]),
            ttl=int(row["ttl"]),
        )

    def set(
        self,
        provider: str,
        key: str,
        body: str,
        ttl: int,
        *,
        fetched_at: int | None = None,
    ) -> None:
        if ttl <= 0:
            raise ValueError("Cache TTL must be positive.")
        timestamp = int(time.time()) if fetched_at is None else fetched_at
        with self.database.connection() as connection:
            connection.execute(
                """
                INSERT INTO http_cache(provider, key, fetched_at, ttl, body)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(provider, key) DO UPDATE SET
                    fetched_at = excluded.fetched_at,
                    ttl = excluded.ttl,
                    body = excluded.body
                """,
                (provider, key, timestamp, ttl, body),
            )

    def clear(self, provider: str | None = None) -> None:
        with self.database.connection() as connection:
            if provider is None:
                connection.execute("DELETE FROM http_cache")
            else:
                connection.execute(
                    "DELETE FROM http_cache WHERE provider = ?", (provider,)
                )
