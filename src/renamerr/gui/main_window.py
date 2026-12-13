"""Three-step application window that hosts the Add, Review and Apply pages."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import (
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from renamerr.gui.pages import AddPage, ApplyPage, ReviewPage, StepIndicator
from renamerr.gui.review_model import ReviewModel, ReviewNode
from renamerr.main import MainWindow
from renamerr.messages import MESSAGES
from renamerr.parser import parse_filename
from renamerr.scanner import MediaFile, scan_folder
from renamerr.services.video_workflow import VideoWorkflowService


class ScanSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)
    finished = Signal()


class FolderScanWorker(QRunnable):
    """Scan folders away from the GUI thread and return immutable snapshots."""

    def __init__(self, folders: list[Path]) -> None:
        super().__init__()
        self.folders = folders
        self.signals = ScanSignals()

    def run(self) -> None:
        try:
            service = VideoWorkflowService()
            results = []
            for folder in self.folders:
                snapshots = service.scan(folder)
                media = scan_folder(folder)
                results.append((folder, media, snapshots))
            self.signals.completed.emit((service, results))
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class WorkflowMainWindow(MainWindow):
    """Three-step GUI shell, retaining the existing metadata review tools."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Renamerr {self.windowTitle().split()[-1]}")
        self._legacy_central = self.takeCentralWidget()
        self._scan_worker: FolderScanWorker | None = None
        self.workflow_service: VideoWorkflowService | None = None
        self._snapshots = []
        self._files: list[MediaFile] = []
        self._media_roots: list[Path] = []
        self._plan = None
        self._scanned = False

        self.step_indicator = StepIndicator()
        self.add_page = AddPage()
        self.review_page = ReviewPage()
        self.apply_page = ApplyPage()
        self.review_tabs = QTabWidget()
        self.review_tabs.addTab(self.review_page, MESSAGES["rename_preview_tab"])
        self.review_tabs.addTab(self._legacy_central, MESSAGES["metadata_checks_tab"])

        self.pages = QStackedWidget()
        self.pages.addWidget(self.add_page)
        self.pages.addWidget(self.review_tabs)
        self.pages.addWidget(self.apply_page)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.addWidget(self.step_indicator)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)

        self.intro_label.setText(MESSAGES["metadata_tab_intro"])
        self.choose_button.setEnabled(False)
        self.scan_button.setEnabled(False)
        self.step_indicator.stepSelected.connect(self._navigate)
        self.add_page.scanRequested.connect(self._start_scan)
        self.review_page.searchAgainRequested.connect(self._open_metadata_checks)
        self.review_page.stepByStepRequested.connect(self._select_next_review_item)
        self.apply_page.applyRequested.connect(self._apply_approved_plan)
        self.apply_page.undoRequested.connect(self._undo_last_batch)
        self._navigate(0)

    def _navigate(self, step: int) -> None:
        if step == 0:
            self.pages.setCurrentIndex(0)
            self.step_indicator.set_current(0)
        elif step == 1 and self._scanned:
            self.pages.setCurrentIndex(1)
            self.step_indicator.set_current(1)
            self.step_indicator.buttons[2].setEnabled(self._plan is not None)
        elif step == 2 and self._plan is not None:
            self.pages.setCurrentIndex(2)
            self.step_indicator.set_current(2)

    def _start_scan(self, folders: list[Path]) -> None:
        if not folders or self._scan_worker is not None:
            return
        worker = FolderScanWorker(folders)
        self._scan_worker = worker
        worker.signals.completed.connect(self._scan_completed)
        worker.signals.failed.connect(self._scan_failed)
        worker.signals.finished.connect(self._scan_finished)
        self.add_page.scan_button.setEnabled(False)
        self.status_label.setText(MESSAGES["scan_running"])
        self.statusBar().showMessage(MESSAGES["scan_running"])
        QThreadPool.globalInstance().start(worker)

    def _scan_completed(self, result: object) -> None:
        service, results = result
        self.workflow_service = service
        self._scanned = True
        self._snapshots = []
        self._files = []
        self._media_roots = []
        groups: list[ReviewNode] = []
        seen_paths: set[Path] = set()

        for folder, media_files, snapshots in results:
            self._snapshots.extend(
                node for node in snapshots if node.path not in seen_paths
            )
            seen_paths.update(node.path for node in snapshots)
            group = ReviewNode(
                f"Folder: {folder.name}",
                status="Yellow",
                match=f"{len(media_files)} supported media files",
            )
            for media in media_files:
                if media.path in seen_paths and any(
                    item.path == media.path for item in self._files
                ):
                    continue
                self._files.append(media)
                self._media_roots.append(folder)
                status = "Yellow" if media.kind in {"Video", "Subtitle"} else "Grey"
                match = (
                    "Needs identification"
                    if media.kind == "Video"
                    else "Attached subtitle" if media.kind == "Subtitle"
                    else "Not eligible for video renaming"
                )
                group.add_child(
                    ReviewNode(
                        media.path.relative_to(folder).as_posix(),
                        status=status,
                        match=match,
                        path=media.path,
                        tooltip=str(media.path),
                    )
                )
            groups.append(group)

        model = ReviewModel(groups)
        self.review_page.set_model(model)
        self.review_page.tree.expandAll()
        self.review_page.tree.selectionModel().currentChanged.connect(
            self._sync_metadata_selection
        )
        self._populate_metadata_table()
        self.folder_label.setText("; ".join(str(folder) for folder, _, _ in results))
        summary = MESSAGES["scan_summary"].format(count=len(self._files))
        self.status_label.setText(summary)
        self.statusBar().showMessage(summary)
        self.apply_page.set_summary(
            MESSAGES["apply_empty_summary"], 0
        )
        self._plan = None
        self.pages.setCurrentIndex(1)
        self.step_indicator.set_current(1)
        self.step_indicator.buttons[2].setEnabled(False)

    def _populate_metadata_table(self) -> None:
        self._parsed_by_row.clear()
        self.table.setRowCount(len(self._files))
        for row, media in enumerate(self._files):
            root = self._media_roots[row]
            parsed = parse_filename(media.path.name) if media.kind == "Video" else None
            if parsed is not None:
                self._parsed_by_row[row] = parsed
            for column, value in enumerate(self._row_values(media, parsed, root)):
                item = QTableWidgetItem(value)
                if column == 7 and parsed is not None:
                    item.setToolTip(
                        "\n".join(parsed.warnings)
                        if parsed.needs_review else "No parser warnings."
                    )
                if column == 1:
                    item.setToolTip(str(media.path))
                self.table.setItem(row, column, item)
        self._update_search_button()

    def _scan_failed(self, message: str) -> None:
        self.status_label.setText(MESSAGES["scan_failed"])
        self.statusBar().showMessage(MESSAGES["scan_failed"])
        QMessageBox.warning(self, "Unable to scan folders", message)

    def _scan_finished(self) -> None:
        self._scan_worker = None
        self.add_page.scan_button.setEnabled(bool(self.add_page.selected_folders()))

    def _sync_metadata_selection(self, current, _previous) -> None:
        if not current.isValid():
            return
        node = current.internalPointer()
        if node.path is None:
            return
        row = next(
            (index for index, media in enumerate(self._files) if media.path == node.path),
            None,
        )
        if row is not None:
            self.table.selectRow(row)

    def _open_metadata_checks(self) -> None:
        self.pages.setCurrentIndex(1)
        self.review_tabs.setCurrentIndex(1)
        self.step_indicator.set_current(1)

    def _select_next_review_item(self) -> None:
        for row in range(self.review_page.model.rowCount()):
            index = self.review_page.model.index(row, 0)
            if self.review_page.model.rowCount(index):
                self.review_page.tree.setCurrentIndex(
                    self.review_page.model.index(0, 0, index)
                )
                self.review_page.tree.scrollTo(
                    self.review_page.model.index(0, 0, index)
                )
                return

    def _apply_approved_plan(self) -> None:
        if self._plan is None:
            QMessageBox.information(
                self, "No approved plan", MESSAGES["apply_empty_summary"]
            )

    def _undo_last_batch(self) -> None:
        if self.workflow_service is None:
            return
        history = self.workflow_service.history()
        latest = next(
            (batch for batch in history if batch.get("state") in {"applied", "partial"}),
            None,
        )
        if latest is None:
            return
        try:
            self.workflow_service.undo(str(latest["id"]))
        except Exception as exc:
            QMessageBox.warning(self, "Undo could not be completed", str(exc))
        else:
            self.apply_page.set_result(
                [f"Undid batch {latest['id']}."], undo_available=False
            )
