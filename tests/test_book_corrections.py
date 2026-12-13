from renamerr.book_corrections import BookGroupingCorrectionStore
from renamerr.book_grouping import group_book_directory
from renamerr.database import Database


def test_saved_merge_overrides_automatic_single_file_book_split(tmp_path):
    root = tmp_path / "Library"
    source = root / "Inbox"
    source.mkdir(parents=True)
    paths = [source / "Book A.m4b", source / "Book B.m4b"]
    for path in paths:
        path.touch()
    store = BookGroupingCorrectionStore(Database(tmp_path / "corrections.sqlite3"))
    store.save(root, source, "merge")

    units = group_book_directory(paths, root=root, correction_store=store)
    assert len(units) == 1
    assert units[0].multi_file
    assert len(units[0].files) == 2
    assert units[0].reasons


def test_saved_split_overrides_automatic_track_tag_grouping(tmp_path, monkeypatch):
    root = tmp_path / "Library"
    source = root / "Inbox"
    source.mkdir(parents=True)
    paths = [source / "Part 1.mp3", source / "Part 2.mp3"]
    for path in paths:
        path.touch()
    import renamerr.book_grouping as grouping

    def fake_tags(path):
        number = "1" if path.stem.endswith("1") else "2"
        return {
            "title": path.stem, "artist": "A Writer",
            "album": "One Book", "tracknumber": number,
        }, []

    monkeypatch.setattr(grouping, "read_audio_tags", fake_tags)
    store = BookGroupingCorrectionStore(Database(tmp_path / "corrections.sqlite3"))
    store.save(root, source, "split")

    units = group_book_directory(paths, root=root, correction_store=store)
    assert len(units) == 2
    assert all(not unit.multi_file for unit in units)


def test_grouping_correction_store_can_be_updated_and_deleted(tmp_path):
    root = tmp_path / "Library"
    source = root / "Inbox"
    store = BookGroupingCorrectionStore(Database(tmp_path / "corrections.sqlite3"))
    store.save(root, source, "split")
    assert store.get(root, source) == "split"
    store.save(root, source, "merge")
    assert store.get(root, source) == "merge"
    assert store.delete(root, source)
    assert store.get(root, source) is None
