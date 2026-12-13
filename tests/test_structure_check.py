from pathlib import Path

from renamerr.book_grouping import BookFile, BookUnit
from renamerr.parse.book import BookMetadata
from renamerr.scanner import scan_tree
from renamerr.structure_check import run_structure_check


def _book_file(path, *, series=None, tags=None):
    return BookFile(path, tags or {}, BookMetadata(title=path.stem, author="A Writer", series=series))


def test_sc001_detects_audio_directly_inside_author_folder(tmp_path):
    root = tmp_path / "Books"
    author = root / "A Writer"
    author.mkdir(parents=True)
    audio = author / "Loose.m4b"
    audio.touch()
    findings = run_structure_check(root, scan_tree(root), [])
    assert any(item.code == "SC001" and item.path == audio for item in findings)


def test_sc002_detects_multiple_single_file_books_in_one_folder(tmp_path):
    root = tmp_path / "Books"
    folder = root / "A Writer"
    folder.mkdir(parents=True)
    paths = [folder / "Book A.m4b", folder / "Book B.m4b"]
    for path in paths:
        path.touch()
    units = [
        BookUnit(folder, (_book_file(path),), False, "yellow")
        for path in paths
    ]
    findings = run_structure_check(root, scan_tree(root), units)
    assert any(item.code == "SC002" for item in findings)


def test_sc003_detects_series_folder_name_mismatch(tmp_path):
    root = tmp_path / "Books"
    folder = root / "A Writer" / "Wrong Series" / "Book 01"
    folder.mkdir(parents=True)
    path = folder / "Book.m4b"
    path.touch()
    unit = BookUnit(folder, (_book_file(path, series="Correct Series"),), False, "green")
    findings = run_structure_check(root, scan_tree(root), [unit])
    assert any(item.code == "SC003" for item in findings)


def test_sc004_detects_missing_chapter_track_numbers(tmp_path):
    root = tmp_path / "Books"
    folder = root / "A Writer" / "Book"
    folder.mkdir(parents=True)
    files = []
    for name, track in (("Part 1.mp3", "1"), ("Part 3.mp3", "3")):
        path = folder / name
        path.touch()
        files.append(_book_file(path, tags={"tracknumber": track}))
    unit = BookUnit(folder, tuple(files), True, "green")
    findings = run_structure_check(root, scan_tree(root), [unit])
    assert any(item.code == "SC004" for item in findings)


def test_sc005_detects_similar_author_folder_names(tmp_path):
    root = tmp_path / "Books"
    (root / "John Smith").mkdir(parents=True)
    (root / "Jon Smith").mkdir()
    findings = run_structure_check(root, scan_tree(root), [])
    assert any(item.code == "SC005" for item in findings)


def test_sc006_detects_wrong_book_folder_depth(tmp_path):
    root = tmp_path / "Books"
    folder = root / "A Writer" / "Book"
    folder.mkdir(parents=True)
    path = folder / "Book.epub"
    path.touch()
    unit = BookUnit(folder, (_book_file(path, series="A Series"),), False, "green")
    findings = run_structure_check(root, scan_tree(root), [unit])
    assert any(item.code == "SC006" for item in findings)


def test_structure_check_is_read_only(tmp_path):
    root = tmp_path / "Books"
    folder = root / "A Writer"
    folder.mkdir(parents=True)
    source = folder / "Loose.mp3"
    source.write_bytes(b"audio")
    before = source.read_bytes()
    run_structure_check(root, scan_tree(root), [])
    assert source.read_bytes() == before
