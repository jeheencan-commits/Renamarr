"""Book and audiobook identity parsing from tags, folders, and filenames.

Parsing is read-only. File-system metadata is never used as identity evidence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_IDENTIFIER = re.compile(r"(?i)(?<![A-Z0-9])(?:ASIN\s*[:_-]?\s*)?([B][0-9A-Z]{9})(?![A-Z0-9])")
_ISBN = re.compile(r"(?i)(?<!\d)(?:ISBN(?:-1[03])?\s*[:_-]?\s*)?((?:\d[- ]?){9}[\dX])(?!\d)")
_YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
_AUTHOR_SUFFIX = re.compile(r"^(?P<title>.+?)\s*\((?P<author>[^()]+)\)$")
_AUTHOR_SERIES_NUMBER = re.compile(
    r"^(?P<author>[^-]+?)\s+-\s+(?P<series>.+?)\s+-\s+"
    r"(?P<number>\d{1,3}(?:\.\d+)?)\s+-\s+(?P<title>.+)$"
)
_SERIES_BOOK_NUMBER = re.compile(
    r"^(?P<series>.+?)\s+(?:Book\s+)?(?P<number>\d{1,3}(?:\.\d+)?)"
    r"\s+-\s+(?P<title>.+)$",
    re.IGNORECASE,
)


@dataclass(slots=True)
class BookMetadata:
    """Parsed book identity and the provenance of each field."""

    title: str
    author: str | None = None
    series: str | None = None
    number: str | None = None
    subtitle: str | None = None
    year: int | None = None
    asin: str | None = None
    isbn: str | None = None
    disc: int | None = None
    track: int | None = None
    kind: str = "book"
    sources: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _first_tag(tags: dict[str, Any], *names: str) -> Any:
    lowered = {str(key).casefold().replace("-", "").replace("_", ""): value
               for key, value in tags.items()}
    for name in names:
        key = name.casefold().replace("-", "").replace("_", "")
        if key in lowered:
            value = lowered[key]
            if isinstance(value, (list, tuple)):
                return value[0] if value else None
            return value
    return None


def read_audio_tags(path: Path) -> tuple[dict[str, Any], list[str]]:
    """Read common audio tags with mutagen; corrupt or unsupported files are warnings."""
    try:
        from mutagen import File as MutagenFile
    except ImportError:
        return {}, ["Audio tag reading is unavailable in this installation."]
    try:
        audio = MutagenFile(path, easy=False)
        if audio is None:
            return {}, ["Audio tags could not be read."]
        raw = audio.tags
        if raw is None:
            return {}, []
        tags: dict[str, Any] = {}
        for key in raw.keys():
            try:
                value = raw[key]
                if hasattr(value, "text"):
                    value = value.text
                if isinstance(value, (list, tuple)):
                    value = [str(item) for item in value]
                else:
                    value = str(value)
                tags[str(key)] = value
            except (TypeError, ValueError):
                continue
        return tags, []
    except Exception as exc:  # Mutagen exposes format-specific parse exceptions.
        return {}, [f"Audio tags could not be read: {type(exc).__name__}."]


def parse_book_name(
    path: str | Path,
    *,
    tags: dict[str, Any] | None = None,
    parent_parts: tuple[str, ...] | list[str] = (),
) -> BookMetadata:
    """Parse a book from embedded tags first, then Author/Series/Book folders, then name."""
    file_path = Path(path)
    stem = file_path.stem if file_path.suffix else file_path.name
    tag_values = tags or {}
    warnings: list[str] = []
    sources: dict[str, str] = {}

    tag_title = _clean(_first_tag(tag_values, "title"))
    tag_author = _clean(_first_tag(tag_values, "artist", "albumartist", "author"))
    tag_series = _clean(_first_tag(tag_values, "series", "series-part"))
    tag_number = _clean(_first_tag(tag_values, "series-part", "seriespart", "movement"))
    tag_album = _clean(_first_tag(tag_values, "album"))
    tag_subtitle = _clean(_first_tag(tag_values, "subtitle"))
    tag_asin = _clean(_first_tag(tag_values, "asin"))
    tag_isbn = _clean(_first_tag(tag_values, "isbn"))
    tag_disc = _clean(_first_tag(tag_values, "discnumber", "disc"))
    tag_track = _clean(_first_tag(tag_values, "tracknumber", "track"))
    tag_date = _clean(_first_tag(tag_values, "date", "year"))

    title = tag_title or stem
    if tag_title:
        sources["title"] = "tags"

    author = tag_author
    if author:
        sources["author"] = "tags"
    series = tag_series
    if series:
        sources["series"] = "tags"
    number = tag_number
    if number:
        sources["number"] = "tags"

    # Folder structure is interpreted only when enough levels are present.
    parts = [part for part in parent_parts if part and part not in {".", ".."}]
    if len(parts) >= 2:
        if author is None:
            author = parts[-2]
            sources["author"] = "folder"
        if series is None and len(parts) >= 3:
            series = parts[-1]
            sources["series"] = "folder"

    # Filename patterns fill only fields not already supplied by higher-priority evidence.
    match = _AUTHOR_SERIES_NUMBER.match(stem)
    if match:
        parsed = match.groupdict()
        if author is None:
            author = parsed["author"].strip()
            sources["author"] = "filename"
        if series is None:
            series = parsed["series"].strip()
            sources["series"] = "filename"
        if number is None:
            number = parsed["number"]
            sources["number"] = "filename"
        if not tag_title:
            title = parsed["title"].strip()
            sources["title"] = "filename"
    else:
        match = _SERIES_BOOK_NUMBER.match(stem)
        if match:
            parsed = match.groupdict()
            if series is None:
                series = parsed["series"].strip()
                sources["series"] = "filename"
            if number is None:
                number = parsed["number"]
                sources["number"] = "filename"
            if not tag_title:
                title = parsed["title"].strip()
                sources["title"] = "filename"
        else:
            match = _AUTHOR_SUFFIX.match(stem)
            if match:
                if author is None:
                    author = match.group("author").strip()
                    sources["author"] = "filename"
                if not tag_title:
                    title = match.group("title").strip()
                    sources["title"] = "filename"

    # Album is a fallback title, not a replacement for a more specific track title.
    if not tag_title and tag_album and title == stem:
        title = tag_album
        sources["title"] = "tags"

    asin_match = _IDENTIFIER.search(" ".join([stem, str(tag_asin or "")]))
    isbn_match = _ISBN.search(" ".join([stem, str(tag_isbn or "")]))
    asin = tag_asin or (asin_match.group(1) if asin_match else None)
    isbn = tag_isbn or (isbn_match.group(1) if isbn_match else None)
    year_match = _YEAR.search(tag_date or stem)
    year = int(year_match.group(1)) if year_match else None

    def positive_int(value: str | None) -> int | None:
        if not value:
            return None
        token = value.split("/", 1)[0].strip()
        try:
            parsed_value = int(token)
        except ValueError:
            return None
        return parsed_value if parsed_value > 0 else None

    if tag_disc:
        sources["disc"] = "tags"
    if tag_track:
        sources["track"] = "tags"
    if year is not None:
        sources["year"] = "tags" if tag_date else "filename"
    if not title:
        warnings.append("A book title could not be identified.")
    if not author:
        warnings.append("An author needs confirmation.")
    return BookMetadata(
        title=title.strip(),
        author=author,
        series=series,
        number=number,
        subtitle=tag_subtitle,
        year=year,
        asin=asin,
        isbn=isbn,
        disc=positive_int(tag_disc),
        track=positive_int(tag_track),
        sources=sources,
        warnings=warnings,
    )
