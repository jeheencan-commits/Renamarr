"""Read-only discovery of media files; this module never modifies user files."""

from dataclasses import dataclass
from pathlib import Path

VIDEO_EXTENSIONS = frozenset(
    {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".mpg", ".mpeg", ".ts", ".webm"}
)
AUDIO_EXTENSIONS = frozenset(
    {".mp3", ".m4a", ".m4b", ".aac", ".flac", ".ogg", ".opus", ".wav", ".wma"}
)
BOOK_EXTENSIONS = frozenset({".epub", ".mobi", ".azw3", ".pdf"})
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | BOOK_EXTENSIONS


@dataclass(frozen=True, slots=True)
class MediaFile:
    path: Path
    kind: str
    size_bytes: int


def classify_file(path: Path) -> str | None:
    """Classify a supported media path, returning None for other files."""
    suffix = path.suffix.casefold()
    if suffix in VIDEO_EXTENSIONS:
        return "Video"
    if suffix in AUDIO_EXTENSIONS:
        return "Audio"
    if suffix in BOOK_EXTENSIONS:
        return "Book"
    return None


def scan_folder(folder: Path) -> list[MediaFile]:
    """Recursively list supported files without changing the filesystem."""
    root = folder.expanduser()
    if not root.exists():
        raise FileNotFoundError(root)
    if not root.is_dir():
        raise NotADirectoryError(root)

    found: list[MediaFile] = []
    for path in sorted(root.rglob("*"), key=lambda item: str(item).casefold()):
        if not path.is_file():
            continue
        kind = classify_file(path)
        if kind is not None:
            try:
                size = path.stat().st_size
            except OSError:
                continue
            found.append(MediaFile(path=path, kind=kind, size_bytes=size))
    return found
