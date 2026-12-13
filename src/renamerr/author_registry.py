"""Canonical author-name registry shared across book and audiobook workflows."""
from __future__ import annotations

import json
import re
import unicodedata

from renamerr.database import Database


def normalize_author_key(name: str) -> str:
    """Return a comparison key without changing the displayed canonical spelling."""
    value = normalize_author_display(
        unicodedata.normalize("NFKC", name).casefold()
    )
    value = re.sub(r"[.,']", "", value)
    value = re.sub(r"\b([a-z])\s+(?=[a-z]\b)", r"\1", value)
    return " ".join(value.split())


def _display_name(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).split())


def normalize_author_display(name: str) -> str:
    """Convert the common surname-first form to the required First Last display."""
    value = _display_name(name)
    if value.count(",") == 1:
        surname, given = (part.strip() for part in value.split(",", 1))
        if surname and given:
            return f"{given} {surname}"
    return value


class AuthorRegistry:
    """Persist canonical author spellings and aliases in the application database."""

    def __init__(self, database: Database | None = None) -> None:
        self.database = database or Database()
        self.database.initialize()

    def add(self, canonical: str, aliases: tuple[str, ...] | list[str] = ()) -> str:
        name = normalize_author_display(canonical)
        if not name:
            raise ValueError("An author name cannot be empty.")
        alias_values = {_display_name(item) for item in aliases if _display_name(item)}
        alias_values.discard(name)
        with self.database.connection() as connection:
            rows = connection.execute("SELECT canonical, aliases FROM authors").fetchall()
            for row in rows:
                existing = str(row["canonical"])
                if normalize_author_key(existing) == normalize_author_key(name):
                    name = existing
                    alias_values.add(_display_name(canonical))
                    try:
                        alias_values.update(json.loads(row["aliases"]))
                    except (TypeError, ValueError):
                        pass
                    connection.execute(
                        "UPDATE authors SET aliases = ? WHERE canonical = ?",
                        (json.dumps(sorted(alias_values), ensure_ascii=False), existing),
                    )
                    return existing
            connection.execute(
                "INSERT INTO authors(canonical, aliases) VALUES (?, ?)",
                (name, json.dumps(sorted(alias_values), ensure_ascii=False)),
            )
        return name

    def resolve(self, name: str) -> str | None:
        key = normalize_author_key(name)
        if not key:
            return None
        with self.database.connection() as connection:
            rows = connection.execute("SELECT canonical, aliases FROM authors").fetchall()
        for row in rows:
            canonical = str(row["canonical"])
            if normalize_author_key(canonical) == key:
                return canonical
            try:
                aliases = json.loads(row["aliases"])
            except (TypeError, ValueError):
                aliases = []
            if any(normalize_author_key(alias) == key for alias in aliases):
                return canonical
        return None

    def canonicalize_authors(self, names: tuple[str, ...] | list[str]) -> str:
        """Return canonical First Last names joined with the library's ampersand."""
        canonical_names: list[str] = []
        for raw_name in names:
            display = normalize_author_display(raw_name)
            if not display:
                continue
            canonical = self.resolve(display)
            canonical_names.append(canonical or self.add(display))
        return " & ".join(dict.fromkeys(canonical_names))

    def list_authors(self) -> list[tuple[str, tuple[str, ...]]]:
        with self.database.connection() as connection:
            rows = connection.execute(
                "SELECT canonical, aliases FROM authors ORDER BY canonical COLLATE NOCASE"
            ).fetchall()
        result = []
        for row in rows:
            try:
                aliases = tuple(json.loads(row["aliases"]))
            except (TypeError, ValueError):
                aliases = ()
            result.append((str(row["canonical"]), aliases))
        return result
