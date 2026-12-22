"""Naming conventions: turn facts (title, year, episode...) into folder and file names.

Each convention is a template such as ``{series} - S{season:02}E{episode:02} - {episode_title}``.
Slashes in a template create folders. Templates live in the settings file, so
the person can change them on the Settings page.
"""

from __future__ import annotations

import re
import string
from typing import Any

DEFAULT_TEMPLATES: dict[str, str] = {
    # Movies: Movies/The Matrix (1999)/The Matrix (1999).mkv
    "movie": "{title} ({year})/{title} ({year})",
    # TV: Shows/Breaking Bad (2008)/Season 03/Breaking Bad - S03E07 - One Minute.mkv
    "episode": "{series} ({year})/Season {season:02}/{series} - S{season:02}E{episode:02} - {episode_title}",
    # Audiobooks follow Audiobookshelf: Author/Series/1 - Title or Author/Title
    "book_in_series": "{author}/{series}/{sequence} - {title}",
    "book_standalone": "{author}/{title}",
    # File name of a single-file book (an .m4b, or one .mp3) inside its folder.
    "book_file": "{title}",
    # File names of a book made of many files (MP3 parts), in their order.
    "book_track": "{title} - {track:02}",
}

TEMPLATE_HELP: dict[str, str] = {
    "movie": "Fields: {title} {year} {original_title}",
    "episode": "Fields: {series} {year} {original_title} {season} {episode} {episode_title}. "
    "Use {season:02} for 01, 02 ...",
    "book_in_series": "Fields: {author} {series} {sequence} {title} {year} {narrator}",
    "book_standalone": "Fields: {author} {title} {year} {narrator}",
    "book_file": "Fields: {author} {title} {series} {sequence} {year}",
    "book_track": "Fields: {title} {author} {track} (the part number). Use {track:02} for 01, 02 ...",
}

# Sample facts used to show an example of every rule on the Settings page.
EXAMPLES: dict[str, dict[str, Any]] = {
    "movie": {"title": "Amélie", "original_title": "Le Fabuleux Destin d'Amélie Poulain", "year": 2001},
    "episode": {"series": "Dark", "original_title": "Dark", "year": 2017, "season": 1, "episode": 2,
                "episode_title": "Lies"},
    "book_in_series": {"author": "Terry Goodkind", "series": "Sword of Truth", "sequence": "1",
                       "title": "Wizards First Rule", "year": "1994", "narrator": "Sam Tsoutsouvas"},
    "book_standalone": {"author": "Andy Weir", "title": "Project Hail Mary", "year": "2021",
                        "narrator": "Ray Porter"},
    "book_file": {"author": "Andy Weir", "title": "Project Hail Mary", "series": "", "sequence": "",
                  "year": "2021"},
    "book_track": {"author": "Andy Weir", "title": "Project Hail Mary", "track": 3},
}

_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def clean_part(text: str) -> str:
    """Make one folder or file name safe on Linux, Windows and network shares."""
    text = str(text)
    text = text.replace(":", " -").replace("/", "-").replace("\\", "-")
    text = text.replace("?", "").replace("*", "").replace('"', "'")
    text = _ILLEGAL.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?:\s*-\s*)+$", "", text)  # no trailing " -"
    text = text.rstrip(". ")  # Windows dislikes trailing dots and spaces
    return text[:180]


class _Safe(dict):
    def __missing__(self, key: str) -> str:
        return ""


def template_fields(template: str) -> list[str]:
    return [name for _, name, _, _ in string.Formatter().parse(template) if name]


def render(template: str, values: dict[str, Any]) -> str:
    """Fill a template and return a relative path with safe parts.

    Empty fields are dropped neatly: "({year})" disappears when the year is
    unknown and " - {episode_title}" disappears when there is no title.
    """
    prepared: dict[str, Any] = {}
    for key, value in values.items():
        if value is None or value == "":
            prepared[key] = ""
        elif isinstance(value, str):
            prepared[key] = value.replace("/", "-")
        else:
            prepared[key] = value
    parts = []
    for raw in template.split("/"):
        # Remove pieces that wrap an empty field, e.g. " ({year})" or " - {x}".
        piece = raw
        for name in template_fields(raw):
            if prepared.get(name, "") == "":
                piece = re.sub(r"\s*\(\{" + name + r"(?::[^}]*)?\}\)", "", piece)
                piece = re.sub(r"\s*-\s*\{" + name + r"(?::[^}]*)?\}", "", piece)
                piece = re.sub(r"\{" + name + r"(?::[^}]*)?\}\s*-\s*", "", piece)
        try:
            filled = string.Formatter().vformat(piece, (), _Safe(prepared))
        except (ValueError, TypeError):
            filled = piece.format_map(_Safe({k: str(v) for k, v in prepared.items()}))
        cleaned = clean_part(filled)
        if cleaned:
            parts.append(cleaned)
    return "/".join(parts)


def format_sequence(value: str | float | int | None) -> str:
    """Series number for Audiobookshelf: 1, 2, 2.5 (never 1.0)."""
    if value is None or value == "":
        return ""
    try:
        number = float(str(value).replace(",", "."))
    except ValueError:
        return str(value).strip()
    return str(int(number)) if number.is_integer() else f"{number:g}"
