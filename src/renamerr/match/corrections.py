"""Persistent user corrections for metadata identity matching."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace

from renamerr.database import Database
from renamerr.match.group import normalize_title
from renamerr.metadata import MediaCandidate


@dataclass(frozen=True, slots=True)
class Correction:
    kind: str
    parsed_key: str
    provider: str
    provider_id: str
    created_at: int


def correction_key(title: str, year: int | None) -> str:
    return f"{normalize_title(title, year)}|{year if year is not None else ''}"


class CorrectionStore:
    """Stores manual provider selections and retrieves them for later scans."""

    def __init__(self, database: Database | None = None) -> None:
        self.database = database or Database()
        self.database.initialize()

    def save(
        self,
        kind: str,
        title: str,
        year: int | None,
        provider: str,
        provider_id: str | int,
    ) -> Correction:
        if not kind.strip() or not provider.strip() or not title.strip():
            raise ValueError("Correction kind, title and provider are required.")
        key = correction_key(title, year)
        created_at = int(time.time())
        with self.database.connection() as connection:
            connection.execute(
                "DELETE FROM corrections WHERE kind = ? AND parsed_key = ?",
                (kind, key),
            )
            connection.execute(
                """
                INSERT INTO corrections(kind, parsed_key, provider, provider_id, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (kind, key, provider, str(provider_id), created_at),
            )
        return Correction(kind, key, provider, str(provider_id), created_at)

    def get(self, kind: str, title: str, year: int | None) -> Correction | None:
        key = correction_key(title, year)
        with self.database.connection() as connection:
            row = connection.execute(
                """
                SELECT kind, parsed_key, provider, provider_id, created_at
                FROM corrections
                WHERE kind = ? AND parsed_key = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (kind, key),
            ).fetchone()
        if row is None:
            return None
        return Correction(
            kind=str(row["kind"]),
            parsed_key=str(row["parsed_key"]),
            provider=str(row["provider"]),
            provider_id=str(row["provider_id"]),
            created_at=int(row["created_at"]),
        )

    def delete(self, kind: str, title: str, year: int | None) -> None:
        with self.database.connection() as connection:
            connection.execute(
                "DELETE FROM corrections WHERE kind = ? AND parsed_key = ?",
                (kind, correction_key(title, year)),
            )

    def prioritize(
        self,
        candidates: list[MediaCandidate],
        kind: str,
        title: str,
        year: int | None,
    ) -> tuple[list[MediaCandidate], Correction | None]:
        correction = self.get(kind, title, year)
        if correction is None:
            return candidates, None
        match = next(
            (
                candidate for candidate in candidates
                if candidate.provider == correction.provider
                and str(candidate.provider_id) == correction.provider_id
            ),
            None,
        )
        if match is None:
            return candidates, correction
        remembered = replace(
            match,
            score=1.0,
            match_score=100,
            match_reasons=tuple(
                reason for reason in match.match_reasons if reason != "Remembered choice."
            ) + ("Remembered choice.",),
        )
        reordered = [remembered] + [
            candidate for candidate in candidates if candidate is not match
        ]
        return reordered, correction
