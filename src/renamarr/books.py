"""Audiobooks: find each book, read who wrote it, and place it the Audiobookshelf way.

Target layout (https://docs.audiobookshelf.org, "Book Library Structure"):

    Author/Series/1 - Book Title/<audio files>    (book in a series)
    Author/Book Title/<audio files>               (standalone book)

Facts come from the audio tags first, then from the existing folder names.
Every field can be edited on the Audiobooks page before anything moves.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from renamarr.naming import format_sequence, render

AUDIO_EXTENSIONS = frozenset({".mp3", ".m4b", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".wav"})
SINGLE_FILE_BOOK = frozenset({".m4b", ".m4a"})
EXTRA_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".nfo", ".txt", ".pdf", ".cue", ".opf", ".epub"})
_DISC_RE = re.compile(r"(?i)^(?:cd|disc|disk|part|teil)[\s._-]*\d+\b")
_SEQ_PATTERNS = [
    re.compile(r"(?i)\b(?:book|vol\.?|volume|band|tome|part|#)\s*(?P<n>\d+(?:[.,]\d+)?)\b"),
    re.compile(r"^(?P<n>\d{1,3}(?:\.\d+)?)\s*(?:-|\.|\)|_)\s+"),
]


@dataclass
class Book:
    source: Path  # a folder, or a single file
    root: Path
    files: list[Path]
    author: str = ""
    series: str = ""
    sequence: str = ""
    title: str = ""
    year: str = ""
    narrator: str = ""
    found_from: str = ""
    status: str = "problem"
    reason: str = ""
    new_rel: str = ""
    loose: bool = False

    @property
    def single_file(self) -> bool:
        return self.source.is_file()

    def as_dict(self) -> dict[str, Any]:
        audio = [f for f in self.files if f.suffix.casefold() in AUDIO_EXTENSIONS]
        return {
            "id": str(self.source), "current": str(self.source.relative_to(self.root)),
            "author": self.author, "series": self.series, "sequence": self.sequence,
            "title": self.title, "year": self.year, "narrator": self.narrator,
            "found_from": self.found_from, "status": self.status, "reason": self.reason,
            "new": self.new_rel, "audio_count": len(audio),
            "formats": sorted({f.suffix.lower().lstrip(".") for f in audio}),
            "single_file": self.single_file,
        }


def probe_tags(path: Path) -> dict[str, str]:
    """All text tags of one audio file, keys in lower case. Uses ffprobe (part of ffmpeg)."""
    if not shutil.which("ffprobe"):
        return {}
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60, check=False, encoding="utf-8", errors="replace",
        )
        data = json.loads(out.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    tags: dict[str, str] = {}
    for stream in data.get("streams") or []:
        for key, value in (stream.get("tags") or {}).items():
            tags.setdefault(key.casefold(), str(value).strip())
    for key, value in ((data.get("format") or {}).get("tags") or {}).items():
        tags[key.casefold()] = str(value).strip()
    return {k: v for k, v in tags.items() if v}


def read_tags(path: Path) -> dict[str, str]:
    """Author, title, series, sequence, year and narrator from one audio file."""
    tags = probe_tags(path)
    if not tags:
        return {}

    def first(*keys: str) -> str:
        for key in keys:
            if tags.get(key):
                return tags[key]
        return ""

    info = {
        "title": first("album", "title"),
        "author": first("album_artist", "albumartist", "artist", "author"),
        "narrator": first("narrator", "composer", "performer"),
        "year": first("date", "year", "tdrc", "originaldate")[:4],
        "series": first("series", "mvnm", "movementname", "show", "©mvn"),
        "sequence": first("series-part", "series_part", "seriespart", "mvin", "movement", "©mvi"),
    }
    grouping = first("grouping", "tit1", "grp1")
    if not info["series"] and grouping:
        info["series"], info["sequence"] = split_series(grouping)
    if "/" in info["sequence"]:
        info["sequence"] = info["sequence"].split("/")[0]
    if not re.fullmatch(r"\d+(?:[.,]\d+)?", info["sequence"] or "0"):
        info["sequence"] = ""
    if info["narrator"] and info["narrator"] == info["author"]:
        info["narrator"] = ""
    if not info["year"].isdigit():
        info["year"] = ""
    return {k: v for k, v in info.items() if v}


def split_series(text: str) -> tuple[str, str]:
    """'The Expanse, Book 3' -> ('The Expanse', '3')."""
    for pattern in _SEQ_PATTERNS[:1]:
        match = pattern.search(text)
        if match:
            name = text[: match.start()].strip(" ,-–:#(")
            return name, format_sequence(match.group("n"))
    return text.strip(), ""


def split_sequence_from_title(title: str) -> tuple[str, str]:
    """'03 - The Way of Kings' -> ('The Way of Kings', '3'); 'Book 2 - X' -> ('X', '2')."""
    match = _SEQ_PATTERNS[1].match(title)
    if match:
        return title[match.end():].strip(), format_sequence(match.group("n"))
    match = re.match(r"(?i)^(?:book|vol\.?|volume)\s*(\d+(?:\.\d+)?)\s*[-:.]\s*(.+)$", title)
    if match:
        return match.group(2).strip(), format_sequence(match.group(1))
    return title, ""


def _strip_narrator(name: str) -> tuple[str, str]:
    match = re.search(r"\s*\{([^}]+)\}\s*$", name)
    if match:
        return name[: match.start()].strip(), match.group(1).strip()
    return name, ""


def find_books(root: Path) -> list[Book]:
    """Every folder holding audio is a book; loose .m4b files are books on their own."""
    books: list[Book] = []
    handled: set[Path] = set()
    for folder in sorted([root, *[p for p in root.rglob("*") if p.is_dir()]]):
        if any(part.startswith(".") for part in folder.relative_to(root).parts):
            continue
        if folder in handled:
            continue
        audio = sorted(p for p in folder.iterdir()
                       if p.is_file() and p.suffix.casefold() in AUDIO_EXTENSIONS)
        disc_dirs = [d for d in folder.iterdir() if d.is_dir() and _DISC_RE.match(d.name)]
        disc_audio = [p for d in disc_dirs for p in sorted(d.rglob("*"))
                      if p.is_file() and p.suffix.casefold() in AUDIO_EXTENSIONS]
        if not audio and not disc_audio:
            continue
        if _DISC_RE.match(folder.name) and folder != root:
            continue  # handled with its parent
        singles = [p for p in audio if p.suffix.casefold() in SINGLE_FILE_BOOK]
        others = [p for p in audio if p.suffix.casefold() not in SINGLE_FILE_BOOK]
        if folder == root or (len(singles) > 1 and not others and not disc_audio):
            # Loose files in the scanned folder, or several separate .m4b books together.
            for file in singles:
                books.append(Book(file, root, [file]))
            if folder == root and others:
                # Loose MP3s directly in the scanned folder can't be grouped safely.
                books.append(Book(folder, root, others + disc_audio, loose=True))
            continue
        extras = [p for p in folder.iterdir()
                  if p.is_file() and p.suffix.casefold() in EXTRA_EXTENSIONS]
        books.append(Book(folder, root, audio + disc_audio + extras))
        handled.update(disc_dirs)
    return books


def identify(book: Book) -> None:
    audio = [f for f in book.files if f.suffix.casefold() in AUDIO_EXTENSIONS]
    tags = read_tags(audio[0]) if audio else {}
    rel_parts = list(book.source.relative_to(book.root).parts)
    if book.single_file:
        rel_parts[-1] = book.source.stem
    path_info: dict[str, str] = {}
    if rel_parts:
        name, narrator = _strip_narrator(rel_parts[-1])
        name = re.sub(r"\s*[\[(][^\])]*(?:unabridged|abridged|mp3|m4b|kbps)[^\])]*[\])]", "", name, flags=re.I)
        title, seq = split_sequence_from_title(name)
        year_match = re.match(r"^((?:19|20)\d{2})\s*-\s*(.+)$", title)
        if year_match:
            path_info["year"], title = year_match.group(1), year_match.group(2)
            title, seq = split_sequence_from_title(title) if not seq else (title, seq)
        if " - " in title and len(rel_parts) == 1:
            left, right = title.split(" - ", 1)
            path_info["author"], title = left.strip(), right.strip()
        path_info["title"], path_info["sequence"], path_info["narrator"] = title, seq, narrator
        if len(rel_parts) >= 3:
            path_info["author"], path_info["series"] = rel_parts[-3], rel_parts[-2]
        elif len(rel_parts) == 2:
            path_info["author"] = rel_parts[-2]
    for field_name in ("author", "series", "sequence", "title", "year", "narrator"):
        value = tags.get(field_name) or path_info.get(field_name, "")
        setattr(book, field_name, value.strip())
    book.sequence = format_sequence(book.sequence) if book.sequence else ""
    if tags.get("title") and book.sequence:
        # Tag titles often repeat the number: "The Expanse 3: Abaddon's Gate".
        book.title = re.sub(rf"^{re.escape(book.series)}\s*\d*\s*[:,-]\s*", "", book.title, flags=re.I) \
            if book.series else book.title
    book.found_from = "tags" if tags.get("author") and tags.get("title") else "folder names"
    evaluate(book)


def evaluate(book: Book) -> None:
    if book.loose:
        book.status = "problem"
        book.reason = "Loose audio files in the main folder. Put each book in its own folder first."
        return
    if not book.author or not book.title:
        book.status = "problem"
        book.reason = "Author or title is missing. Fill them in."
    elif book.series and not book.sequence:
        book.status = "check"
        book.reason = "Part of a series, but the book number is missing."
    elif book.found_from == "folder names":
        book.status = "check"
        book.reason = "Guessed from folder names. Check author and title."
    else:
        book.status, book.reason = "ready", ""


def build_name(book: Book, templates: dict[str, str]) -> None:
    if book.status == "problem":
        book.new_rel = ""
        return
    values = {
        "author": book.author, "series": book.series, "sequence": format_sequence(book.sequence),
        "title": book.title, "year": book.year, "narrator": book.narrator,
    }
    key = "book_in_series" if book.series else "book_standalone"
    book.new_rel = render(templates[key], values)


def apply_edits(book: Book, edits: dict[str, Any]) -> None:
    for field_name in ("author", "series", "sequence", "title", "year", "narrator"):
        if field_name in edits and isinstance(edits[field_name], str):
            setattr(book, field_name, edits[field_name].strip())
    book.sequence = format_sequence(book.sequence) if book.sequence else ""
    if edits and not book.loose:
        book.found_from = "you"
    evaluate(book)


def _natural(text: str) -> list[Any]:
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.casefold()) for t in re.split(r"(\d+)", text)]


def audio_files(book: Book) -> list[Path]:
    audio = [f for f in book.files if f.suffix.casefold() in AUDIO_EXTENSIONS]
    if book.single_file:
        return audio
    return sorted(audio, key=lambda f: _natural(f.relative_to(book.source).as_posix()))


def rename_moves(book: Book, templates: dict[str, str]) -> list[tuple[Path, Path]]:
    """Action 1: give the audio files clean names. They stay in the folder they are in."""
    if book.status == "problem" or not book.title:
        return []
    values = {"author": book.author, "title": book.title, "series": book.series,
              "sequence": format_sequence(book.sequence), "year": book.year}
    audio = audio_files(book)
    if len(audio) == 1:
        name = render(templates["book_file"], values) or audio[0].stem
        return [(audio[0], audio[0].with_name(name + audio[0].suffix.lower()))]
    pairs = []
    for number, file in enumerate(audio, start=1):
        name = render(templates["book_track"], {**values, "track": number})
        if name:
            pairs.append((file, file.with_name(name + file.suffix.lower())))
    return pairs


def organize_moves(book: Book, dest_root: Path) -> list[tuple[Path, Path]]:
    """Action 2: move the whole book into Author/Series/Book. File names stay as they are."""
    if not book.new_rel:
        return []
    target_dir = dest_root / book.new_rel
    if book.single_file:
        return [(book.source, target_dir / book.source.name)]
    return [(file, target_dir / file.relative_to(book.source)) for file in book.files]


def preview(book: Book, templates: dict[str, str]) -> dict[str, Any]:
    pairs = rename_moves(book, templates)
    return {
        "files_now": [p.name for p in audio_files(book)[:3]],
        "files_new": [b.name for _, b in pairs[:3]],
        "files_total": len(audio_files(book)),
        "files_change": sum(1 for a, b in pairs if a.name != b.name),
    }
