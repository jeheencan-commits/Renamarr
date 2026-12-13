"""SQLite persistence for provider cache, corrections and execution journal."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from renamerr.config import database_file


class Database:
    """Owns schema creation and short-lived SQLite connections."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else database_file()

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS http_cache (
                    provider TEXT NOT NULL,
                    key TEXT NOT NULL,
                    fetched_at INTEGER NOT NULL,
                    ttl INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    PRIMARY KEY (provider, key)
                );
                CREATE TABLE IF NOT EXISTS corrections (
                    id INTEGER PRIMARY KEY,
                    kind TEXT NOT NULL,
                    parsed_key TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS batches (
                    id TEXT PRIMARY KEY,
                    created_at INTEGER NOT NULL,
                    label TEXT NOT NULL,
                    state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ops (
                    batch_id TEXT NOT NULL REFERENCES batches(id),
                    seq INTEGER NOT NULL,
                    op TEXT NOT NULL,
                    src TEXT,
                    dst TEXT,
                    is_dir INTEGER NOT NULL,
                    state TEXT NOT NULL,
                    group_id TEXT NOT NULL DEFAULT '',
                    reasons TEXT NOT NULL DEFAULT '[]',
                    result TEXT NOT NULL DEFAULT '{}',
                    PRIMARY KEY (batch_id, seq)
                );
                CREATE TABLE IF NOT EXISTS authors (
                    canonical TEXT PRIMARY KEY,
                    aliases TEXT NOT NULL DEFAULT '[]'
                );
                CREATE TABLE IF NOT EXISTS provider_usage (
                    provider TEXT NOT NULL,
                    usage_date TEXT NOT NULL,
                    request_count INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (provider, usage_date)
                );
                CREATE TABLE IF NOT EXISTS book_group_corrections (
                    library_root TEXT NOT NULL,
                    source_directory TEXT NOT NULL,
                    decision TEXT NOT NULL CHECK (decision IN ('split', 'merge')),
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (library_root, source_directory)
                );
                CREATE INDEX IF NOT EXISTS idx_ops_paths ON ops(src, dst);
                CREATE INDEX IF NOT EXISTS idx_batches_created ON batches(created_at);
                """
            )
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(ops)")
            }
            if "result" not in columns:
                connection.execute(
                    "ALTER TABLE ops ADD COLUMN result TEXT NOT NULL DEFAULT '{}'"
                )
            connection.execute("PRAGMA user_version = 4")
