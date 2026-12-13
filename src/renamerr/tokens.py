"""Filename tokenization shared by the media parsers."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import PurePath

VIDEO_EXTENSIONS = frozenset(
    {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts", ".webm"}
)
SIDECAR_EXTENSIONS = frozenset(
    {".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup"}
)
PLACEHOLDER_SUFFIX_RE = re.compile(
    r"\s*\((?:mkv|mp4|avi|m4v|mov|wmv|ts|m2ts|webm)\)$", re.IGNORECASE
)
SIDECAR_QUALIFIER_RE = re.compile(
    r"(?:[._-](?:forced|sdh|hi|[a-z]{2,3}(?:-[a-z0-9]{2,8})?))+$",
    re.IGNORECASE,
)
YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
DATE_TOKEN_RE = re.compile(
    r"(?<!\d)(?:\d{6}|\d{8}|\d{4}[.-]\d{2}[.-]\d{2})(?!\d)"
)
PART_RE = re.compile(
    r"(?i)(?:^|[ ._-])(?:part|cd|disc)[ ._-]*(?P<number>\d{1,2})(?=$|[ ._-])"
)
RELEASE_RE = re.compile(
    r"(?i)(?:^|[ ._-])(?:"
    r"2160p|1080p|720p|576p|480p|4k|8k|"
    r"web[- .]?dl|web[- .]?rip|hdtv|pdtv|dsr|bdrip|brrip|bluray|blu[- .]?ray|"
    r"remux|dvdrip|dvd|hdr10\+?|hdr|dolby[ ._-]?vision|dv|"
    r"x26[45]|h\.?26[45]|hevc|av1|10bit|8bit|"
    r"proper|repack|internal|limited|extended|unrated|"
    r"amzn|amazon|nf|netflix|dsnp|disney\+?|hmax|hbo|appletv\+?|"
    r"ddp?\d(?:\.\d)?|dd\d(?:\.\d)?|aac(?:\d(?:\.\d)?)?|ac3|dts(?:-hd)?|truehd|"
    r"webrip|"
    r"yify|rarbg|ettv|eztv|flux|ntb|lol|fgt|"
    r"proper|repack"
    r")(?:$|[ ._-])"
)
BRACKET_PREFIX_RE = re.compile(r"^\[(?P<group>[^\]]+)\]\s*(?P<rest>.+)$")
BRACKET_RELEASE_RE = re.compile(
    r"\[(?:2160p|1080p|720p|576p|480p|4k|8k|web[- .]?dl|web[- .]?rip|hdtv|"
    r"bluray|remux|x26[45]|h\.26[45]|hevc|av1|hdr10?\+?|10bit|8bit)\]",
    re.IGNORECASE,
)
PAREN_RELEASE_RE = re.compile(
    r"\((?:2160p|1080p|720p|576p|480p|4k|8k|hdr10?\+?|10bit|8bit)\)",
    re.IGNORECASE,
)
RELEASE_GROUP_RE = re.compile(
    r"(?i)-(?:rumors|with|area11|normal\d+|cmcav|dbtv|group|yify|rarbg|ettv|eztv|flux|ntb|lol|fgt)$"
)


@dataclass(frozen=True, slots=True)
class FilenameTokens:
    original: str
    stem: str
    extension: str
    is_sidecar: bool
    truncated: bool
    release_start: int | None
    release_text: str


def normalise_title(value: str) -> str:
    """Convert common filename separators to spaces without losing Unicode or hyphens."""
    value = value.replace(".", " ").replace("_", " ")
    value = re.sub(r"\s+", " ", value)
    return value.strip(" \t\r\n._-()[]")


def find_release_start(value: str) -> int | None:
    matches = [
        match.start()
        for pattern in (RELEASE_RE, BRACKET_RELEASE_RE, PAREN_RELEASE_RE, RELEASE_GROUP_RE)
        if (match := pattern.search(value)) is not None
    ]
    return min(matches) if matches else None


def _two_digit_year(value: str) -> int:
    year = int(value)
    return year + 2000 if year <= 69 else year + 1900


def parse_date_candidates(value: str) -> list[date]:
    """Return plausible date readings without choosing one from filename evidence."""
    token = value.strip()
    candidates: list[date] = []
    try:
        if re.fullmatch(r"\d{6}", token):
            readings = (
                (_two_digit_year(token[:2]), int(token[2:4]), int(token[4:6])),
                (_two_digit_year(token[4:6]), int(token[2:4]), int(token[:2])),
            )
            for year, month, day in readings:
                try:
                    candidate = date(year, month, day)
                except ValueError:
                    continue
                if candidate not in candidates:
                    candidates.append(candidate)
        elif re.fullmatch(r"\d{8}", token):
            candidates.append(date(int(token[:4]), int(token[4:6]), int(token[6:8])))
        elif re.fullmatch(r"\d{4}[.-]\d{2}[.-]\d{2}", token):
            candidates.append(date.fromisoformat(token.replace(".", "-")))
    except ValueError:
        return []
    return candidates


def parse_date_token(value: str) -> date | None:
    """Return the first date interpretation for legacy display; never confirm it."""
    candidates = parse_date_candidates(value)
    return candidates[0] if candidates else None


def is_date_token(value: str) -> bool:
    return DATE_TOKEN_RE.fullmatch(value.strip()) is not None


def _remove_sidecar_qualifiers(stem: str) -> str:
    return SIDECAR_QUALIFIER_RE.sub("", stem).rstrip(" ._-")


def tokenize_filename(filename: str) -> FilenameTokens:
    """Remove known extensions and return stable filename-level token clues."""
    original = filename
    value = filename.strip()
    suffix = PurePath(value).suffix.casefold()
    is_sidecar = suffix in SIDECAR_EXTENSIONS
    extension = suffix if suffix in VIDEO_EXTENSIONS | SIDECAR_EXTENSIONS else ""
    if extension:
        value = value[: -len(extension)]
    value = PLACEHOLDER_SUFFIX_RE.sub("", value).strip()
    if is_sidecar:
        value = _remove_sidecar_qualifiers(value)

    truncated = value.endswith("...") or value.endswith("…")
    release_start = find_release_start(value)
    release_text = value[release_start:].lstrip(" ._-") if release_start is not None else ""
    return FilenameTokens(
        original=original,
        stem=value,
        extension=extension,
        is_sidecar=is_sidecar,
        truncated=truncated,
        release_start=release_start,
        release_text=release_text,
    )
