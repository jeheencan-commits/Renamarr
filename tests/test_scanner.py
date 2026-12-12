from pathlib import Path

from renamerr.models import Kind
from renamerr.scanner import classify_file, classify_kind, scan_folder, scan_tree


def test_classifies_supported_media_case_insensitively() -> None:
    assert classify_file(Path("Film.MKV")) == "Video"
    assert classify_file(Path("Book.M4B")) == "Audio"
    assert classify_file(Path("Novel.EPUB")) == "Book"
    assert classify_file(Path("notes.txt")) is None


def test_scan_folder_finds_media_recursively(tmp_path: Path) -> None:
    (tmp_path / "Film.mkv").write_bytes(b"video")
    nested = tmp_path / "Author" / "Book"
    nested.mkdir(parents=True)
    (nested / "Part 01.m4b").write_bytes(b"audio")
    (tmp_path / "readme.txt").write_text("not media", encoding="utf-8")

    found = scan_folder(tmp_path)

    assert [item.path.name for item in found] == ["Part 01.m4b", "Film.mkv", "readme.txt"]
    assert [item.kind for item in found] == ["Audio", "Other", "Other"]
    assert [item.size_bytes for item in found] == [5, 5, 9]


def test_scan_does_not_modify_files(tmp_path: Path) -> None:
    source = tmp_path / "Original Name.mkv"
    source.write_bytes(b"keep")
    before = source.read_bytes()

    scan_folder(tmp_path)

    assert source.exists()
    assert source.read_bytes() == before


def test_scanner_records_filesystem_snapshot_fields(tmp_path: Path) -> None:
    source = tmp_path / "Film.mkv"
    source.write_bytes(b"video")
    found = scan_folder(tmp_path)
    item = found[0]
    stat = source.stat()
    assert item.size_bytes == stat.st_size
    assert item.mtime_ns == stat.st_mtime_ns
    assert item.inode == stat.st_ino
    assert item.device == stat.st_dev


def test_scanner_skips_hidden_and_partial_downloads(tmp_path: Path) -> None:
    (tmp_path / "Visible.mkv").write_bytes(b"video")
    (tmp_path / ".hidden.mkv").write_bytes(b"hidden")
    (tmp_path / "partial.mkv.part").write_bytes(b"partial")
    (tmp_path / "download.!qB").write_bytes(b"partial")
    (tmp_path / "download.crdownload").write_bytes(b"partial")
    (tmp_path / "download.tmp").write_bytes(b"partial")
    hidden = tmp_path / ".private"
    hidden.mkdir()
    (hidden / "Secret.mkv").write_bytes(b"hidden")

    assert [item.path.name for item in scan_folder(tmp_path)] == ["Visible.mkv"]


def test_scanner_does_not_follow_symlinks(tmp_path: Path) -> None:
    target = tmp_path / "Real.mkv"
    target.write_bytes(b"video")
    link = tmp_path / "Alias.mkv"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        return
    assert [item.path.name for item in scan_folder(tmp_path)] == ["Real.mkv"]


def test_scanner_attaches_matching_subtitle_sidecars(tmp_path: Path) -> None:
    (tmp_path / "Film (2024).mkv").write_bytes(b"video")
    (tmp_path / "Film (2024).en.forced.srt").write_text("subtitle")
    (tmp_path / "Film (2024).forced.srt").write_text("subtitle")
    (tmp_path / "Film (2024).srt").write_text("subtitle")
    (tmp_path / "Film (2024).idx").write_text("subtitle index")
    (tmp_path / "Unrelated.en.srt").write_text("subtitle")
    found = scan_folder(tmp_path)
    assert [(item.path.name, item.kind) for item in found] == [
        ("Film (2024).en.forced.srt", "Subtitle"),
        ("Film (2024).forced.srt", "Subtitle"),
        ("Film (2024).idx", "Subtitle"),
        ("Film (2024).mkv", "Video"),
        ("Film (2024).srt", "Subtitle"),
        ("Unrelated.en.srt", "Other"),
    ]


def test_scan_tree_includes_directories_and_unsupported_files(tmp_path: Path) -> None:
    folder = tmp_path / "Folder"
    folder.mkdir()
    (folder / "notes.txt").write_text("text")
    nodes = scan_tree(tmp_path)
    assert any(node.path == folder and node.is_dir for node in nodes)
    assert any(node.path == folder / "notes.txt" and not node.is_dir for node in nodes)


def test_extension_and_filename_classifier_uses_only_identity_clues() -> None:
    assert classify_kind(Path("Snowpiercer (2013).mkv")) == Kind.MOVIE
    assert classify_kind(Path("Signal.S01E03.mkv")) == Kind.EPISODE
    assert classify_kind(Path("Signal.E03.mkv")) == Kind.EPISODE
    assert classify_kind(Path("Book.m4b")) == Kind.BOOK_FILE
    assert classify_kind(Path("notes.txt")) == Kind.OTHER
    assert classify_kind(Path("anything.mkv"), "movie") == Kind.MOVIE
    assert classify_kind(Path("anything.mkv"), "tv") == Kind.EPISODE


def test_unresolved_video_is_other_and_explicit_selector_wins(tmp_path: Path) -> None:
    source = tmp_path / "Untitled.mkv"
    source.write_bytes(b"video")
    assert scan_folder(tmp_path)[0].kind == "Other"
    assert classify_kind(source) == Kind.OTHER
    assert classify_kind(source, "movie") == Kind.MOVIE
    assert classify_kind(source, "tv") == Kind.EPISODE
