from pathlib import Path

from renamerr.scanner import classify_file, scan_folder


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

    assert [item.path.name for item in found] == ["Film.mkv", "Part 01.m4b"]
    assert [item.kind for item in found] == ["Video", "Audio"]
    assert [item.size_bytes for item in found] == [5, 5]


def test_scan_does_not_modify_files(tmp_path: Path) -> None:
    source = tmp_path / "Original Name.mkv"
    source.write_bytes(b"keep")
    before = source.read_bytes()

    scan_folder(tmp_path)

    assert source.exists()
    assert source.read_bytes() == before
