from pathlib import Path

from renamerr.book_grouping import BookFile
from renamerr.database import Database
from renamerr.exec.executor import Executor
from renamerr.exec.journal import Journal
from renamerr.parse.book import BookMetadata
from renamerr.services.book_workflow import BookWorkflowService
from renamerr.services.books import BookRenameGroup


def test_book_workflow_applies_and_undoes_through_shared_journal(tmp_path: Path):
    source = tmp_path / "old-name.epub"
    source.write_bytes(b"ebook")
    journal = Journal(Database(tmp_path / "renamerr.sqlite3"), tmp_path / "batches")
    service = BookWorkflowService(Executor(journal))
    snapshots = service.scan(tmp_path)
    book_file = BookFile(source, {}, BookMetadata(title="New Title"))
    group = BookRenameGroup((book_file,), "New Title", "A Writer")

    plan = service.plan(snapshots, [group])
    result = service.apply(plan, snapshots, label="Book workflow test")

    renamed = tmp_path / "New Title.epub"
    assert result.state == "applied"
    assert renamed.read_bytes() == b"ebook"
    service.undo(result.batch_id)
    assert source.read_bytes() == b"ebook"
    assert not renamed.exists()
    assert journal.get_batch(result.batch_id)["state"] == "undone"



def test_book_workflow_remembers_manual_merge_choice_across_instances(tmp_path):
    library = tmp_path / "Library"
    source_dir = library / "Inbox"
    source_dir.mkdir(parents=True)
    paths = [source_dir / "Book A.m4b", source_dir / "Book B.m4b"]
    for path in paths:
        path.touch()
    database = Database(tmp_path / "renamerr.sqlite3")
    first = BookWorkflowService(Executor(Journal(database)))
    first.save_grouping_correction(library, source_dir, "merge")

    second = BookWorkflowService(Executor(Journal(database)))
    units = second.group_directory(paths, library_root=library)
    assert len(units) == 1
    assert units[0].multi_file
