from pathlib import Path

from renamerr.book_grouping import BookFile
from renamerr.models import FileNode
from renamerr.parse.book import BookMetadata
from renamerr.services.books import BookRenameGroup, build_book_rename_plan


def _node(path):
    return FileNode(path, False, 100, 1, 1, 1)


def _book_file(path, tags=None):
    return BookFile(path, tags or {}, BookMetadata(title=path.stem))


def test_series_book_uses_decimal_series_number_template(tmp_path):
    source = tmp_path / "Some Title.m4b"
    source.touch()
    plan = build_book_rename_plan(
        [_node(source)],
        [BookRenameGroup(
            (_book_file(source),), "Some Title", "A Writer",
            series="A Saga", number="1.5",
        )],
    )
    rename = next(op for op in plan.ops if op.op == "rename")
    assert rename.dst.name == "A Saga - Book 01.5 - Some Title.m4b"
    assert not plan.conflicts


def test_standalone_book_uses_title_only_file_name(tmp_path):
    source = tmp_path / "old name.epub"
    source.touch()
    plan = build_book_rename_plan(
        [_node(source)],
        [BookRenameGroup((_book_file(source),), "New Title", "A Writer")],
    )
    rename = next(op for op in plan.ops if op.op == "rename")
    assert rename.dst.name == "New Title.epub"


def test_24_part_book_gets_consistent_two_digit_chapter_names(tmp_path):
    paths = [tmp_path / f"chapter-{index}.mp3" for index in range(1, 25)]
    nodes = [_node(path) for path in paths]
    files = tuple(_book_file(path) for path in paths)
    plan = build_book_rename_plan(
        nodes,
        [BookRenameGroup(files, "Long Book", "A Writer", multi_file=True)],
    )
    names = {op.dst.name for op in plan.ops if op.op == "rename"}
    assert "Part 01.mp3" in names
    assert "Part 24.mp3" in names
    assert len(names) == 24


def test_multi_disc_book_uses_disc_track_order_and_warns_about_gaps(tmp_path):
    sources = [
        tmp_path / "a.mp3", tmp_path / "b.mp3", tmp_path / "c.mp3",
    ]
    nodes = [_node(path) for path in sources]
    files = (
        _book_file(sources[0], {"discnumber": "2", "tracknumber": "1"}),
        _book_file(sources[1], {"discnumber": "1", "tracknumber": "3"}),
        _book_file(sources[2], {"discnumber": "1", "tracknumber": "1"}),
    )
    plan = build_book_rename_plan(
        nodes,
        [BookRenameGroup(files, "Long Book", "A Writer", multi_file=True)],
    )
    destinations = {op.src.name: op.dst.name for op in plan.ops if op.op == "rename"}
    assert destinations == {
        "c.mp3": "Part 01.mp3",
        "b.mp3": "Part 02.mp3",
        "a.mp3": "Part 03.mp3",
    }
    assert any(item.code == "W_TRACK_GAP" for item in plan.warnings)
