"""GUI for reviewing and remembering audiobook split/merge decisions."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from renamerr.messages import MESSAGES
from renamerr.scanner import AUDIO_EXTENSIONS, BOOK_EXTENSIONS, scan_tree
from renamerr.services.book_workflow import BookWorkflowService


class GroupingScanSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)
    finished = Signal()


class GroupingScanWorker(QRunnable):
    """Read source folders and compute grouping decisions outside the GUI thread."""

    def __init__(
        self, source: Path, library_root: Path, service: BookWorkflowService
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.source = source
        self.library_root = library_root
        self.service = service
        self.signals = GroupingScanSignals()

    def run(self) -> None:
        try:
            nodes = scan_tree(self.source)
            by_parent: dict[Path, list[Path]] = defaultdict(list)
            supported = AUDIO_EXTENSIONS | BOOK_EXTENSIONS
            for node in nodes:
                if not node.is_dir and node.path.suffix.casefold() in supported:
                    by_parent[node.path.parent].append(node.path)
            result = []
            for directory in sorted(
                by_parent, key=lambda item: str(item).casefold()
            ):
                paths = sorted(
                    by_parent[directory], key=lambda item: item.name.casefold()
                )
                units = self.service.group_directory(
                    paths, library_root=self.library_root
                )
                saved = self.service.grouping_corrections.get(
                    self.library_root, directory
                )
                result.append((directory, paths, units, saved))
            self.signals.completed.emit(result)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class BookGroupingDialog(QDialog):
    """Inspect book groups and persist explicit Split/Merge choices per directory."""

    def __init__(
        self,
        service: BookWorkflowService | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.service = service or BookWorkflowService()
        self._scan_worker: GroupingScanWorker | None = None
        self.setWindowTitle(MESSAGES["book_grouping_dialog_title"])
        self.resize(850, 560)

        layout = QVBoxLayout(self)
        path_layout = QHBoxLayout()
        self.library_root = QLineEdit()
        self.source_folder = QLineEdit()
        self.library_browse = QPushButton(MESSAGES["book_grouping_browse"])
        self.source_browse = QPushButton(MESSAGES["book_grouping_browse"])
        path_layout.addWidget(QLabel(MESSAGES["book_grouping_library_root"]))
        path_layout.addWidget(self.library_root, 1)
        path_layout.addWidget(self.library_browse)
        path_layout.addWidget(QLabel(MESSAGES["book_grouping_source_folder"]))
        path_layout.addWidget(self.source_folder, 1)
        path_layout.addWidget(self.source_browse)
        layout.addLayout(path_layout)

        self.scan_button = QPushButton(MESSAGES["book_grouping_scan"])
        layout.addWidget(self.scan_button)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels([
            MESSAGES["book_grouping_directory"],
            MESSAGES["book_grouping_files"],
            MESSAGES["book_grouping_decision"],
            MESSAGES["book_grouping_confidence"],
        ])
        self.tree.setAlternatingRowColors(True)
        layout.addWidget(self.tree, 1)

        actions = QHBoxLayout()
        self.split_button = QPushButton(MESSAGES["book_grouping_split_button"])
        self.merge_button = QPushButton(MESSAGES["book_grouping_merge_button"])
        self.reset_button = QPushButton(MESSAGES["book_grouping_reset_button"])
        for button in (self.split_button, self.merge_button, self.reset_button):
            button.setEnabled(False)
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.library_browse.clicked.connect(self._browse_library_root)
        self.source_browse.clicked.connect(self._browse_source_folder)
        self.scan_button.clicked.connect(self._scan)
        self.tree.itemSelectionChanged.connect(self._selection_changed)
        self.split_button.clicked.connect(lambda: self._save_decision("split"))
        self.merge_button.clicked.connect(lambda: self._save_decision("merge"))
        self.reset_button.clicked.connect(self._reset_decision)

    def _browse_library_root(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, MESSAGES["book_grouping_library_root"], self.library_root.text()
        )
        if selected:
            self.library_root.setText(selected)

    def _browse_source_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, MESSAGES["book_grouping_source_folder"], self.source_folder.text()
        )
        if selected:
            self.source_folder.setText(selected)

    def _scan(self) -> None:
        root_text = self.library_root.text().strip()
        source_text = self.source_folder.text().strip()
        if not root_text or not source_text:
            QMessageBox.information(
                self, self.windowTitle(), MESSAGES["book_grouping_scan_first"]
            )
            return
        root = Path(root_text).expanduser()
        source = Path(source_text).expanduser()
        if not root.is_dir() or not source.is_dir():
            QMessageBox.warning(
                self, self.windowTitle(), MESSAGES["book_grouping_scan_first"]
            )
            return
        if self._scan_worker is not None:
            return
        worker = GroupingScanWorker(source, root, self.service)
        self._scan_worker = worker
        worker.signals.completed.connect(self._scan_completed)
        worker.signals.failed.connect(self._scan_failed)
        worker.signals.finished.connect(self._scan_finished)
        self.scan_button.setEnabled(False)
        QThreadPool.globalInstance().start(worker)

    def _scan_completed(self, result: object) -> None:
        self.tree.clear()
        for directory, paths, units, saved in result:
            if saved:
                decision = (
                    MESSAGES["book_grouping_manual_split_label"]
                    if saved == "split"
                    else MESSAGES["book_grouping_manual_merge_label"]
                )
            else:
                decision = MESSAGES["book_grouping_auto_label"]
            directory_item = QTreeWidgetItem([
                directory.name, str(len(paths)), decision, ""
            ])
            directory_item.setData(0, Qt.ItemDataRole.UserRole, str(directory))
            directory_item.setToolTip(0, str(directory))
            self.tree.addTopLevelItem(directory_item)
            for unit in units:
                group_label = (
                    MESSAGES["book_grouping_multi_file_label"]
                    if unit.multi_file
                    else MESSAGES["book_grouping_single_file_label"]
                )
                group_item = QTreeWidgetItem([
                    group_label, str(len(unit.files)), decision, unit.confidence.title()
                ])
                group_item.setData(0, Qt.ItemDataRole.UserRole, str(directory))
                if unit.reasons:
                    group_item.setToolTip(0, "\\n".join(unit.reasons))
                directory_item.addChild(group_item)
                for item in unit.files:
                    file_item = QTreeWidgetItem([item.path.name, "", "", ""])
                    file_item.setData(0, Qt.ItemDataRole.UserRole, str(directory))
                    group_item.addChild(file_item)
            directory_item.setExpanded(True)

        if not result:
            self.tree.setToolTip(MESSAGES["book_grouping_no_files"])
        self.tree.resizeColumnToContents(0)
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self._selection_changed()

    def _scan_failed(self, message: str) -> None:
        QMessageBox.warning(self, self.windowTitle(), message)

    def _scan_finished(self) -> None:
        self._scan_worker = None
        self.scan_button.setEnabled(True)

    def _selected_directory(self) -> Path | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        value = item.data(0, Qt.ItemDataRole.UserRole)
        return Path(value) if value else None

    def _selection_changed(self) -> None:
        selected = self._selected_directory() is not None
        self.split_button.setEnabled(selected)
        self.merge_button.setEnabled(selected)
        self.reset_button.setEnabled(selected)

    def _save_decision(self, decision: str) -> None:
        directory = self._selected_directory()
        root = Path(self.library_root.text().strip()).expanduser()
        if directory is None:
            QMessageBox.information(
                self, self.windowTitle(), MESSAGES["book_grouping_select_directory"]
            )
            return
        self.service.save_grouping_correction(root, directory, decision)
        self._scan()
        QMessageBox.information(
            self, self.windowTitle(), MESSAGES["book_grouping_saved"]
        )

    def _reset_decision(self) -> None:
        directory = self._selected_directory()
        root = Path(self.library_root.text().strip()).expanduser()
        if directory is None:
            return
        self.service.reset_grouping_correction(root, directory)
        self._scan()
