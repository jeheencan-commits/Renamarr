from pathlib import Path

from renamerr.book_grouping import BookFile
from renamerr.database import Database
from renamerr.exec.executor import Executor
from renamerr.exec.journal import Journal
from renamerr.parse.book import BookMetadata
from renamerr.scanner import scan_tree
from renamerr.services.book_workflow import BookWorkflowService
from renamerr.services.books import BookRenameGroup


def test_book_workflow_applies_and_undoes_through_shared_journal(tmp_path: Path):
    source = tmp_path / "old-name.epub"
    source.write_bytes(b"ebook")
    journal = Journal(Database(tmp_path / "renamerr.sqlite3"), tmp_path / "batches")
    service = BookWorkflowService(Executor(journal))
    snapshots = scan_tree(tmp_path)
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
