from pathlib import Path

from renamerr.book_grouping import (
    BookFile,
    build_chapter_order,
    chapter_filename,
    group_book_directory,
)
from renamerr.parse.book import BookMetadata


def _file(name, tags):
    path = Path(name)
    return BookFile(path, tags, BookMetadata(title=path.stem))


def test_multi_disc_chapters_sort_disc_then_track_then_natural_name():
    files = [
        _file("Part 10.mp3", {"discnumber": "2", "tracknumber": "1"}),
        _file("Part 2.mp3", {"discnumber": "1", "tracknumber": "2"}),
        _file("Part 1.mp3", {"discnumber": "1", "tracknumber": "1"}),
    ]
    plan = build_chapter_order(files)
    assert [item.path.name for item in plan.ordered] == [
        "Part 1.mp3", "Part 2.mp3", "Part 10.mp3"
    ]
    assert plan.width == 2
    assert not plan.gaps


def test_track_gap_is_reported_per_disc():
    files = [
        _file("a.mp3", {"discnumber": "1", "tracknumber": "1"}),
        _file("b.mp3", {"discnumber": "1", "tracknumber": "3"}),
        _file("c.mp3", {"discnumber": "2", "tracknumber": "1"}),
    ]
    plan = build_chapter_order(files)
    assert plan.gaps[0].disc_number == 1
    assert plan.gaps[0].missing_tracks == (2,)


def test_chapter_names_use_two_digit_minimum_and_widen_for_24_parts():
    assert chapter_filename(1) == "Part 01.mp3"
    assert chapter_filename(24, 2) == "Part 24.mp3"
    assert chapter_filename(100, 3) == "Part 100.mp3"


def test_multiple_m4b_files_are_separate_books_and_yellow(tmp_path):
    paths = [tmp_path / "Book A.m4b", tmp_path / "Book B.m4b"]
    for path in paths:
        path.touch()
    units = group_book_directory(paths)
    assert len(units) == 2
    assert all(not unit.multi_file and unit.confidence == "yellow" for unit in units)


def test_epubs_are_each_individual_books(tmp_path):
    paths = [tmp_path / "Book A.epub", tmp_path / "Book B.epub"]
    for path in paths:
        path.touch()
    units = group_book_directory(paths)
    assert len(units) == 2
    assert all(len(unit.files) == 1 for unit in units)


def test_untagged_mp3_directory_is_not_auto_grouped(tmp_path):
    paths = [tmp_path / "Chapter 1.mp3", tmp_path / "Chapter 2.mp3"]
    for path in paths:
        path.touch()
    units = group_book_directory(paths)
    assert len(units) == 2
    assert all(unit.confidence == "yellow" for unit in units)
    assert all(not unit.multi_file for unit in units)


def test_book_grouping_uses_only_root_relative_author_series_book_folders(tmp_path):
    root = tmp_path / "Books"
    book_dir = root / "Author Name" / "Series Name" / "Book Folder"
    book_dir.mkdir(parents=True)
    source = book_dir / "The Return.m4b"
    source.touch()
    units = group_book_directory([source], root=root)
    assert units[0].files[0].identity.author == "Author Name"
    assert units[0].files[0].identity.series == "Series Name"
    assert units[0].files[0].identity.title == "The Return"


def test_multiple_single_file_audiobooks_are_separate_from_mp3_chapters(tmp_path, monkeypatch):
    import renamerr.book_grouping as grouping

    def fake_tags(path):
        if path.suffix.casefold() == ".mp3":
            number = "1" if path.stem.endswith("1") else "2"
            return {"album": "Chaptered Book", "artist": "A Writer", "tracknumber": number}, []
        return {"title": path.stem, "artist": "A Writer"}, []

    monkeypatch.setattr(grouping, "read_audio_tags", fake_tags)
    paths = [
        tmp_path / "Standalone A.m4b",
        tmp_path / "Standalone B.m4a",
        tmp_path / "Chapter 1.mp3",
        tmp_path / "Chapter 2.mp3",
    ]
    for path in paths:
        path.touch()
    units = group_book_directory(paths)
    assert len(units) == 3
    assert sum(not unit.multi_file for unit in units) == 2
    chapter_group = next(unit for unit in units if unit.multi_file)
    assert {item.path.suffix for item in chapter_group.files} == {".mp3"}
    assert chapter_group.confidence == "green"
