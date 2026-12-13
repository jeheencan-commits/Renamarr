"""Persistent user decisions for book-file grouping."""
from __future__ import annotations

import time
from pathlib import Path

from renamerr.database import Database


class BookGroupingCorrectionStore:
    """Remember explicit split/merge choices for a directory within a library root."""

    def __init__(self, database: Database | None = None) -> None:
        self.database = database or Database()
        self.database.initialize()

    @staticmethod
    def _key(path: Path) -> str:
        return str(Path(path).expanduser().absolute())

    def get(self, library_root: Path, source_directory: Path) -> str | None:
        with self.database.connection() as connection:
            row = connection.execute(
                """
                SELECT decision FROM book_group_corrections
                WHERE library_root = ? AND source_directory = ?
                """,
                (self._key(library_root), self._key(source_directory)),
            ).fetchone()
        return str(row["decision"]) if row else None

    def save(
        self, library_root: Path, source_directory: Path, decision: str
    ) -> None:
        if decision not in {"split", "merge"}:
            raise ValueError("A book grouping correction must be 'split' or 'merge'.")
        with self.database.connection() as connection:
            connection.execute(
                """
                INSERT INTO book_group_corrections(
                    library_root, source_directory, decision, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(library_root, source_directory) DO UPDATE SET
                    decision = excluded.decision,
                    updated_at = excluded.updated_at
                """,
                (
                    self._key(library_root),
                    self._key(source_directory),
                    decision,
                    int(time.time()),
                ),
            )

    def delete(self, library_root: Path, source_directory: Path) -> bool:
        with self.database.connection() as connection:
            cursor = connection.execute(
                """
                DELETE FROM book_group_corrections
                WHERE library_root = ? AND source_directory = ?
                """,
                (self._key(library_root), self._key(source_directory)),
            )
        return cursor.rowcount > 0
