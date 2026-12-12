"""Read-only, symlink-safe filesystem discovery and extension classification."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from renamerr.models import FileNode, Kind

VIDEO_EXTENSIONS = frozenset(
    {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts", ".webm"}
)
AUDIO_EXTENSIONS = frozenset({".m4b", ".m4a", ".mp3", ".flac", ".ogg", ".opus", ".aac"})
BOOK_EXTENSIONS = frozenset({".epub", ".mobi", ".azw3", ".pdf"})
SUBTITLE_EXTENSIONS = frozenset({".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup"})
PARTIAL_SUFFIXES = frozenset(
    {".part", ".!qb", ".crdownload", ".tmp", ".partial", ".download", ".downloading", ".aria2"}
)
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | BOOK_EXTENSIONS
EPISODE_MARKER = re.compile(
    r"(?:S\d{1,3}E\d{1,4}|\b\d{1,2}x\d{1,4}\b|"
    r"(?:^|[._ -])E\d{1,4}(?:[._ -]|$)|\b\d{6}\b|\b\d{8}\b|"
    r"\b\d{4}[.-]\d{2}[.-]\d{2}\b)",
    re.IGNORECASE,
)
YEAR_MARKER = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")


@dataclass(frozen=True, slots=True)
class MediaFile:
    path: Path
    kind: str
    size_bytes: int
    mtime_ns: int = 0
    inode: int = 0
    device: int = 0

    @property
    def node(self) -> FileNode:
        return FileNode(
            path=self.path,
            is_dir=False,
            size=self.size_bytes,
            mtime_ns=self.mtime_ns,
            inode=self.inode,
            dev=self.device,
        )


def classify_file(path: Path) -> str | None:
    """Return the broad extension class, or None for unsupported extensions."""
    suffix = path.suffix.casefold()
    if suffix in VIDEO_EXTENSIONS:
        return "Video"
    if suffix in AUDIO_EXTENSIONS:
        return "Audio"
    if suffix in BOOK_EXTENSIONS:
        return "Book"
    if suffix in SUBTITLE_EXTENSIONS:
        return "Subtitle"
    return None


def classify_kind(path: Path, type_selector: str = "auto") -> Kind:
    """Classify identity kind from an explicit selector or permitted filename clues."""
    selected = type_selector.casefold()
    if selected in {"movie", "episode", "tv", "book_file", "book", "audiobook"}:
        if selected in {"book_file", "book", "audiobook"}:
            return Kind.BOOK_FILE
        return Kind.EPISODE if selected == "tv" else Kind(selected)
    if selected == "other":
        return Kind.OTHER
    if selected != "auto":
        raise ValueError(f"Unknown media type selector: {type_selector}")

    broad = classify_file(path)
    if broad in {"Audio", "Book"}:
        return Kind.BOOK_FILE
    if broad == "Subtitle":
        return Kind.SIDECAR
    if broad != "Video":
        return Kind.OTHER
    if EPISODE_MARKER.search(path.stem):
        return Kind.EPISODE
    if path.stem.startswith("["):
        return Kind.EPISODE
    if YEAR_MARKER.search(path.stem):
        return Kind.MOVIE
    return Kind.OTHER


def scan_tree(folder: Path) -> list[FileNode]:
    """Walk a folder with scandir, skipping hidden/partial entries and all symlinks."""
    root = folder.expanduser()
    if root.is_symlink():
        raise ValueError("The selected folder is a symbolic link; choose its real folder instead.")
    if not root.exists():
        raise FileNotFoundError(root)
    if not root.is_dir():
        raise NotADirectoryError(root)

    found: list[FileNode] = []

    def visit(directory: Path) -> None:
        try:
            with os.scandir(directory) as entries:
                ordered = sorted(entries, key=lambda entry: entry.name.casefold())
                for entry in ordered:
                    if entry.name.startswith(".") or entry.is_symlink():
                        continue
                    if Path(entry.name).suffix.casefold() in PARTIAL_SUFFIXES:
                        continue
                    path = Path(entry.path)
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stat = entry.stat(follow_symlinks=False)
                            found.append(
                                FileNode(
                                    path, True, stat.st_size, stat.st_mtime_ns,
                                    stat.st_ino, stat.st_dev,
                                )
                            )
                            visit(path)
                        elif entry.is_file(follow_symlinks=False):
                            stat = entry.stat(follow_symlinks=False)
                            found.append(
                                FileNode(
                                    path, False, stat.st_size, stat.st_mtime_ns,
                                    stat.st_ino, stat.st_dev,
                                )
                            )
                    except OSError:
                        # An inaccessible or disappearing entry is omitted from this scan.
                        continue
        except OSError:
            raise

    visit(root)
    return sorted(found, key=lambda node: str(node.path).casefold())


def _is_sidecar_for(path: Path, video_stems: set[tuple[Path, str]]) -> bool:
    base = path.stem.casefold()
    parent = path.parent
    for folder, video_stem in video_stems:
        if folder != parent:
            continue
        if base == video_stem:
            return True
        if not base.startswith(video_stem + "."):
            continue
        suffix = base[len(video_stem) + 1 :].split(".")
        if suffix and all(
            token == "forced" or token in {"sdh", "hi"}
            or re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})?", token)
            for token in suffix
        ):
            return True
    return False


def scan_folder(folder: Path) -> list[MediaFile]:
    """Return supported media and subtitle sidecars with scan-time identity metadata."""
    nodes = scan_tree(folder)
    files = [node for node in nodes if not node.is_dir]
    videos = {
        (node.path.parent, node.path.stem.casefold())
        for node in files
        if node.path.suffix.casefold() in VIDEO_EXTENSIONS
    }
    found: list[MediaFile] = []
    for node in files:
        kind = classify_file(node.path)
        if kind == "Video" and classify_kind(node.path) == Kind.OTHER:
            kind = "Other"
        if kind is None or (
            kind == "Subtitle" and not _is_sidecar_for(node.path, videos)
        ):
            kind = "Other"
        found.append(
            MediaFile(
                node.path, kind, node.size, node.mtime_ns, node.inode, node.dev
            )
        )
    return sorted(found, key=lambda item: str(item.path).casefold())
