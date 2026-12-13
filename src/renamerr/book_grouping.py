"""Read-only book grouping, chapter ordering, and completeness checks."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from renamerr.book_corrections import BookGroupingCorrectionStore
from renamerr.messages import MESSAGES
from renamerr.parse.book import BookMetadata, parse_book_name, read_audio_tags
from renamerr.scanner import AUDIO_EXTENSIONS, BOOK_EXTENSIONS

_NATURAL = re.compile(r"(\d+)")


def natural_key(value: str) -> tuple[object, ...]:
    return tuple(int(part) if part.isdigit() else part.casefold()
                 for part in _NATURAL.split(value))


@dataclass(frozen=True, slots=True)
class BookFile:
    path: Path
    tags: dict[str, Any]
    identity: BookMetadata


@dataclass(frozen=True, slots=True)
class BookUnit:
    directory: Path
    files: tuple[BookFile, ...]
    multi_file: bool
    confidence: str
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChapterOrder:
    path: Path
    part_number: int
    disc_number: int | None
    track_number: int | None
    source: str


@dataclass(frozen=True, slots=True)
class TrackGap:
    disc_number: int | None
    missing_tracks: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ChapterPlan:
    ordered: tuple[ChapterOrder, ...]
    gaps: tuple[TrackGap, ...]
    width: int


def _tag_text(tags: dict[str, Any], *keys: str) -> str | None:
    lowered = {str(key).casefold().replace("_", "").replace("-", ""): value
               for key, value in tags.items()}
    for key in keys:
        value = lowered.get(key.casefold().replace("_", "").replace("-", ""))
        if isinstance(value, (list, tuple)):
            value = value[0] if value else None
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def inspect_book_file(
    path: Path, *, parent_parts: tuple[str, ...] | list[str] = ()
) -> BookFile:
    if path.suffix.casefold() in AUDIO_EXTENSIONS:
        tags, warnings = read_audio_tags(path)
    else:
        tags, warnings = {}, []
    identity = parse_book_name(path, tags=tags, parent_parts=parent_parts)
    identity.warnings.extend(warnings)
    return BookFile(path=path, tags=tags, identity=identity)


def group_book_directory(
    paths: Iterable[Path],
    *,
    root: Path | None = None,
    correction_store: BookGroupingCorrectionStore | None = None,
) -> list[BookUnit]:
    """Apply conservative grouping and restore any saved split/merge choice."""
    path_list = [Path(path) for path in paths]
    if len({path.parent for path in path_list}) > 1:
        raise ValueError("Book grouping is evaluated one source directory at a time.")
    if correction_store is not None and root is None:
        raise ValueError("A library root is required to load saved book grouping corrections.")
    files = []
    for path in path_list:
        parent_parts: tuple[str, ...] = ()
        if root is not None:
            try:
                parent_parts = path.parent.relative_to(root).parts
            except ValueError:
                parent_parts = ()
        files.append(inspect_book_file(path, parent_parts=parent_parts))
    if not files:
        return []
    ebooks = [item for item in files if item.path.suffix.casefold() in BOOK_EXTENSIONS]
    audio = [item for item in files if item.path.suffix.casefold() in AUDIO_EXTENSIONS]
    units: list[BookUnit] = [
        BookUnit(item.path.parent, (item,), False, "yellow" if item.identity.warnings else "green",
                 tuple(item.identity.warnings))
        for item in ebooks
    ]
    if not audio:
        return units

    if correction_store is not None and root is not None:
        decision = correction_store.get(root, audio[0].path.parent)
        if decision == "split":
            for item in audio:
                confidence = "yellow" if item.identity.warnings else "green"
                units.append(BookUnit(
                    item.path.parent, (item,), False, confidence,
                    (MESSAGES["book_grouping_manual_split"],),
                ))
            return units
        if decision == "merge":
            confidence = (
                "yellow" if any(item.identity.warnings for item in audio) else "green"
            )
            units.append(BookUnit(
                audio[0].path.parent, tuple(audio), len(audio) > 1, confidence,
                (MESSAGES["book_grouping_manual_merge"],),
            ))
            return units

    single_file_audio = [
        item for item in audio
        if item.path.suffix.casefold() in {".m4b", ".m4a"}
    ]
    chapter_audio = [item for item in audio if item not in single_file_audio]

    if single_file_audio:
        reason = (
            MESSAGES["book_grouping_single_file_review"]
            if len(single_file_audio) > 1 or chapter_audio
            else ""
        )
        for item in single_file_audio:
            units.append(BookUnit(
                item.path.parent, (item,), False,
                "yellow" if reason else ("yellow" if item.identity.warnings else "green"),
                (reason,) if reason else tuple(item.identity.warnings),
            ))

    if not chapter_audio:
        return units

    albums = {_tag_text(item.tags, "album") for item in chapter_audio}
    albums.discard(None)
    tracks = [
        _tag_text(item.tags, "tracknumber", "track") for item in chapter_audio
    ]
    has_track_tags = any(value is not None for value in tracks)
    if len(albums) > 1:
        for item in chapter_audio:
            units.append(BookUnit(
                item.path.parent, (item,), False, "yellow",
                (MESSAGES["book_grouping_distinct_albums"],),
            ))
        return units

    if not has_track_tags and len(chapter_audio) > 1:
        for item in chapter_audio:
            units.append(BookUnit(
                item.path.parent, (item,), False, "yellow",
                (MESSAGES["book_grouping_no_track_tags"],),
            ))
        return units

    complete_track_tags = all(value is not None for value in tracks)
    complete_identity = all(not item.identity.warnings for item in chapter_audio)
    confidence = (
        "green"
        if len(chapter_audio) == 1 or (complete_track_tags and complete_identity)
        else "yellow"
    )
    reasons_list: list[str] = []
    if not complete_track_tags:
        reasons_list.append(MESSAGES["book_grouping_missing_tracks"])
    if not complete_identity:
        reasons_list.append(MESSAGES["book_grouping_missing_identity"])
    reasons = tuple(reasons_list)
    units.append(BookUnit(
        chapter_audio[0].path.parent, tuple(chapter_audio),
        len(chapter_audio) > 1, confidence, reasons,
    ))
    return units


def _positive_number(value: str | None) -> int | None:
    if not value:
        return None
    token = value.split("/", 1)[0].strip()
    match = re.match(r"^\d+", token)
    return int(match.group()) if match else None


def build_chapter_order(files: Iterable[BookFile]) -> ChapterPlan:
    """Order by disc then track; natural filename order is the deterministic fallback."""
    items = list(files)
    def order_key(item: BookFile) -> tuple[object, ...]:
        disc = _positive_number(_tag_text(item.tags, "discnumber", "disc"))
        track = _positive_number(_tag_text(item.tags, "tracknumber", "track"))
        return (disc if disc is not None else 10**9,
                track if track is not None else 10**9,
                natural_key(item.path.name))
    ordered_files = sorted(items, key=order_key)
    result: list[ChapterOrder] = []
    track_map: dict[int | None, set[int]] = {}
    for index, item in enumerate(ordered_files, start=1):
        disc = _positive_number(_tag_text(item.tags, "discnumber", "disc"))
        track = _positive_number(_tag_text(item.tags, "tracknumber", "track"))
        if track is not None:
            track_map.setdefault(disc, set()).add(track)
        source = "tags" if track is not None or disc is not None else "natural filename"
        result.append(ChapterOrder(item.path, index, disc, track, source))
    gaps: list[TrackGap] = []
    sorted_tracks = sorted(
        track_map.items(), key=lambda item: -1 if item[0] is None else item[0]
    )
    for disc, tracks in sorted_tracks:
        if tracks:
            missing = tuple(number for number in range(min(tracks), max(tracks) + 1)
                            if number not in tracks)
            if missing:
                gaps.append(TrackGap(disc, missing))
    width = max(2, len(str(len(result))))
    return ChapterPlan(tuple(result), tuple(gaps), width)


def chapter_filename(part_number: int, width: int = 2, extension: str = ".mp3") -> str:
    if part_number < 1:
        raise ValueError("Part numbers start at 1.")
    if width < 2:
        width = 2
    suffix = extension if extension.startswith(".") else f".{extension}"
    return f"Part {part_number:0{width}d}{suffix}"
