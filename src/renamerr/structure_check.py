"""Read-only book-library Structure Check rules SC001–SC006."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from rapidfuzz.fuzz import ratio

from renamerr.book_grouping import BookUnit, build_chapter_order
from renamerr.messages import MESSAGES
from renamerr.models import FileNode, Finding
from renamerr.parse.book import BookMetadata
from renamerr.scanner import AUDIO_EXTENSIONS


def _folder_key(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value).casefold()
    normalized = "".join(
        char for char in unicodedata.normalize("NFKD", normalized)
        if not unicodedata.combining(char)
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", normalized).split())


def _relative_depth(path: Path, root: Path) -> int | None:
    try:
        return len(path.relative_to(root).parts)
    except ValueError:
        return None


def run_structure_check(
    root: Path,
    nodes: Sequence[FileNode],
    book_units: Sequence[BookUnit],
    *,
    book_identities: Mapping[Path, BookMetadata] | None = None,
) -> list[Finding]:
    """Return read-only findings for the six defined book-library structure rules."""
    library_root = Path(root)
    findings: list[Finding] = []
    identities = book_identities or {}

    # SC001: an audio file is directly inside an author folder.
    for node in nodes:
        if node.is_dir or node.path.suffix.casefold() not in AUDIO_EXTENSIONS:
            continue
        if _relative_depth(node.path.parent, library_root) == 1:
            findings.append(Finding(
                "SC001", "warning", node.path,
                MESSAGES["sc001_author_folder_audio"],
                MESSAGES["sc001_author_folder_audio_suggestion"],
            ))

    # SC002: multiple single-file books share one directory.
    single_file_counts: dict[Path, int] = defaultdict(int)
    for unit in book_units:
        if not unit.multi_file and len(unit.files) == 1:
            single_file_counts[unit.directory] += 1
    for directory, count in single_file_counts.items():
        if count > 1:
            message = MESSAGES["sc002_multiple_single_file_books"].format(
                count=count
            )
            findings.append(Finding(
                "SC002", "warning", directory,
                message, MESSAGES["sc002_multiple_single_file_books_suggestion"],
            ))

    # SC003: a series folder must agree with the series metadata on its books.
    series_by_folder: dict[Path, set[str]] = defaultdict(set)
    for unit in book_units:
        series_names = {
            item.identity.series for item in unit.files if item.identity.series
        }
        identity = identities.get(unit.directory)
        if identity is not None and identity.series:
            series_names.add(identity.series)
        if series_names:
            series_by_folder[unit.directory.parent].update(series_names)
    for series_folder, series_names in series_by_folder.items():
        folder_key = _folder_key(series_folder.name)
        if any(_folder_key(name) != folder_key for name in series_names):
            findings.append(Finding(
                "SC003", "warning", series_folder,
                MESSAGES["sc003_series_folder_mismatch"],
                MESSAGES["sc003_series_folder_mismatch_suggestion"],
            ))

    # SC004: a multi-file book has missing track numbers.
    for unit in book_units:
        if not unit.multi_file:
            continue
        chapter_plan = build_chapter_order(unit.files)
        if chapter_plan.gaps:
            findings.append(Finding(
                "SC004", "warning", unit.directory,
                MESSAGES["sc004_chapter_track_gap"],
                MESSAGES["sc004_chapter_track_gap_suggestion"],
            ))

    # SC005: author folder names have 90% or greater normalized similarity.
    author_dirs = sorted(
        (
            node.path for node in nodes
            if node.is_dir and _relative_depth(node.path, library_root) == 1
        ),
        key=lambda path: path.name.casefold(),
    )
    for index, first in enumerate(author_dirs):
        first_key = _folder_key(first.name)
        if not first_key:
            continue
        for second in author_dirs[index + 1:]:
            second_key = _folder_key(second.name)
            if second_key and ratio(first_key, second_key) >= 90:
                findings.append(Finding(
                    "SC005", "warning", second,
                    MESSAGES["sc005_similar_author_folders"],
                    MESSAGES["sc005_similar_author_folders_suggestion"],
                ))

    # SC006: series books need Author/Series/Book; standalone books need Author/Book.
    checked_book_folders: set[Path] = set()
    for unit in book_units:
        if unit.directory in checked_book_folders:
            continue
        checked_book_folders.add(unit.directory)
        has_series = any(item.identity.series for item in unit.files)
        identity = identities.get(unit.directory)
        if identity is not None and getattr(identity, "series", None):
            has_series = True
        expected_depth = 3 if has_series else 2
        actual_depth = _relative_depth(unit.directory, library_root)
        if actual_depth is not None and actual_depth != expected_depth:
            findings.append(Finding(
                "SC006", "warning", unit.directory,
                MESSAGES["sc006_wrong_book_depth"],
                MESSAGES["sc006_wrong_book_depth_suggestion"],
            ))

    return findings
