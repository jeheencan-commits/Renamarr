from pathlib import Path

from renamerr.database import Database
from renamerr.exec.executor import Executor
from renamerr.exec.journal import Journal
from renamerr.gui import book_grouping_dialog
from renamerr.gui.book_grouping_dialog import BookGroupingDialog
from renamerr.services.book_workflow import BookWorkflowService


def test_book_grouping_dialog_saves_and_resets_manual_merge(tmp_path, qtbot, monkeypatch):
    root = tmp_path / "Library"
    root.mkdir()
    source = tmp_path / "Inbox"
    source.mkdir()
    for name in ("Book A.m4b", "Book B.m4b"):
        (source / name).touch()

    database = Database(tmp_path / "renamerr.sqlite3")
    service = BookWorkflowService(Executor(Journal(database)))
    dialog = BookGroupingDialog(service)
    qtbot.addWidget(dialog)
    dialog.library_root.setText(str(root))
    dialog.source_folder.setText(str(source))
    monkeypatch.setattr(book_grouping_dialog.QMessageBox, "information", lambda *args: None)

    dialog._scan()
    qtbot.waitUntil(lambda: dialog._scan_worker is None)
    assert dialog.tree.topLevelItemCount() == 1
    directory_item = dialog.tree.topLevelItem(0)
    assert directory_item.childCount() == 2
    dialog.tree.setCurrentItem(directory_item)
    assert dialog.merge_button.isEnabled()

    dialog._save_decision("merge")
    qtbot.waitUntil(lambda: dialog._scan_worker is None)
    assert service.grouping_corrections.get(root, source) == "merge"
    directory_item = dialog.tree.topLevelItem(0)
    assert directory_item.text(2) == "Manual merge"
    assert directory_item.childCount() == 1

    dialog._reset_decision()
    qtbot.waitUntil(lambda: dialog._scan_worker is None)
    assert service.grouping_corrections.get(root, source) is None
    dialog.close()
