"""Identity-only grouping for parsed media files."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable

from renamerr.models import FileNode, Group, Kind, ParsedName


def normalize_title(value: str, year: int | None = None) -> str:
    """Normalize title identity without using release or technical metadata."""
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFKD", value)
        if not unicodedata.combining(character)
    ).casefold()
    normalized = normalized.replace("&", " and ")
    if year is not None:
        without_year = re.sub(rf"(?<!\d){year}(?!\d)", " ", normalized)
        if without_year.strip(" ()[]"):
            normalized = without_year
    normalized = "".join(
        character if character.isalnum() or character.isspace() else " "
        for character in normalized
    )
    words = normalized.split()
    if words and words[0] in {"the", "a", "an"}:
        words = words[1:]
    return " ".join(words)


def _group_kind(parsed: ParsedName) -> Kind:
    if parsed.kind != Kind.SIDECAR:
        return parsed.kind
    if parsed.season is not None or parsed.episodes or parsed.absolute is not None:
        return Kind.EPISODE
    if parsed.year is not None:
        return Kind.MOVIE
    return Kind.OTHER


def group_parsed_names(
    entries: Iterable[tuple[FileNode, ParsedName]],
) -> list[Group]:
    """Group same-kind files by normalized title and year."""
    buckets: dict[
        tuple[Kind, str, int | None],
        tuple[list[FileNode], list[ParsedName]],
    ] = defaultdict(lambda: ([], []))

    for node, parsed in entries:
        kind = _group_kind(parsed)
        title_key = normalize_title(parsed.title, parsed.year)
        if kind == Kind.OTHER or not title_key:
            continue
        nodes, names = buckets[(kind, title_key, parsed.year)]
        nodes.append(node)
        names.append(parsed)

    groups: list[Group] = []
    for (kind, title_key, year), (nodes, names) in sorted(
        buckets.items(), key=lambda item: (item[0][0].value, item[0][1], item[0][2] or 0)
    ):
        identity = f"{kind.value}|{title_key}|{year if year is not None else ''}"
        group_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
        groups.append(
            Group(
                id=group_id,
                kind=kind,
                nodes=nodes,
                parsed=names,
                reasons=["Same normalized title and year."],
            )
        )
    return groups
