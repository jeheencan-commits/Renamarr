"""Three-step application window for the Renamerr workflow."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QDialog,
    QMessageBox,
    QStackedWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from renamerr.credentials import get_tmdb_token
from renamerr.gui.audit_dialog import AuditDialog, AuditWorker
from renamerr.gui.book_grouping_dialog import BookGroupingDialog
from renamerr.gui.library_organizer_dialog import LibraryOrganizerDialog
from renamerr.gui.pages import AddPage, ApplyPage, ReviewPage, StepIndicator
from renamerr.gui.review_model import ReviewModel, ReviewNode
from renamerr.gui.settings_dialog import SettingsDialog
from renamerr.main import MainWindow
from renamerr.messages import MESSAGES
from renamerr.naming.dates import display_date
from renamerr.naming.style import NamingStyle
from renamerr.parser import parse_filename
from renamerr.plan.planner import build_rename_plan
from renamerr.scanner import VIDEO_EXTENSIONS, MediaFile, scan_folder
from renamerr.services.book_workflow import BookWorkflowService
from renamerr.services.video_workflow import VideoWorkflowService
from renamerr.settings import SettingsError, SettingsStore, default_settings


class ScanSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)
    finished = Signal()


class FolderScanWorker(QRunnable):
    """Recover and scan selected folders away from the GUI thread."""

    def __init__(self, folders: list[Path]) -> None:
        super().__init__()
        self.folders = folders
        self.signals = ScanSignals()

    def run(self) -> None:
        try:
            service = VideoWorkflowService()
            service.recover()
            history = service.history()
            results = []
            for folder in self.folders:
                snapshots = service.scan(folder)
                media = scan_folder(folder)
                results.append((folder, media, snapshots))
            self.signals.completed.emit((service, results, history))
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class ApplySignals(QObject):
    completed = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)
    finished = Signal()


class ApplyWorker(QRunnable):
    """Apply an approved plan in a worker and report operation progress."""

    def __init__(self, service, plan, snapshots) -> None:
        super().__init__()
        self.service = service
        self.plan = plan
        self.snapshots = snapshots
        self.signals = ApplySignals()

    def run(self) -> None:
        try:
            result = self.service.apply(
                self.plan,
                self.snapshots,
                label="Renamerr video batch",
                progress=lambda done, total, operation: self.signals.progress.emit(
                    done, total, str(operation.dst or operation.src)
                ),
            )
            self.signals.completed.emit(result)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class UndoSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)
    finished = Signal()


class UndoWorker(QRunnable):
    """Undo a batch and refresh journal history away from the GUI thread."""

    def __init__(self, service: VideoWorkflowService, batch_id: str) -> None:
        super().__init__()
        self.service = service
        self.batch_id = batch_id
        self.signals = UndoSignals()

    def run(self) -> None:
        try:
            self.service.undo(self.batch_id)
            self.signals.completed.emit((self.batch_id, self.service.history()))
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class WorkflowMainWindow(MainWindow):
    """Three-step GUI, retaining the existing TMDb matching and review tools."""

    def __init__(self) -> None:
        super().__init__()
        self.settings_store = SettingsStore()
        try:
            self.app_settings = self.settings_store.load()
        except SettingsError as exc:
            self.app_settings = default_settings()
            QMessageBox.warning(self, "Settings could not be loaded", str(exc))
        settings_action = QAction("Application settings…", self)
        settings_action.triggered.connect(self._open_settings)
        self.settings_menu.addAction(settings_action)
        tools_menu = self.menuBar().addMenu(MESSAGES["audit_tools_menu"])
        audit_action = QAction(MESSAGES["audit_action"], self)
        audit_action.triggered.connect(self._open_audit)
        tools_menu.addAction(audit_action)
        grouping_action = QAction(MESSAGES["book_grouping_action"], self)
        grouping_action.triggered.connect(self._open_book_grouping)
        tools_menu.addAction(grouping_action)
        organizer_action = QAction(MESSAGES["library_organizer_action"], self)
        organizer_action.triggered.connect(self._open_library_organizer)
        tools_menu.addAction(organizer_action)
        self._audit_worker = None
        version = self.windowTitle().removeprefix("Renamerr ")
        self.setWindowTitle(f"Renamerr {version}")
        self._legacy_central = self.takeCentralWidget()
        self._scan_worker: FolderScanWorker | None = None
        self._apply_worker: ApplyWorker | None = None
        self._undo_worker: UndoWorker | None = None
        self.workflow_service: VideoWorkflowService | None = None
        self._snapshots = []
        self._files: list[MediaFile] = []
        self._media_roots: list[Path] = []
        self._plan = None
        self._scanned = False
        self._last_batch_id: str | None = None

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
        self.apply_page.undoRequested.connect(self._undo_selected_batch)
        self._navigate(0)

    def _open_library_organizer(self) -> None:
        if not self._scanned or self.workflow_service is None:
            QMessageBox.information(
                self, MESSAGES["library_organizer_title"],
                MESSAGES["audit_scan_first"],
            )
            return
        dialog = LibraryOrganizerDialog(
            self._snapshots,
            self._confirmed_video_identities,
            self.app_settings,
            self.workflow_service,
            self,
        )
        dialog.exec()

    def _open_book_grouping(self) -> None:
        dialog = BookGroupingDialog(BookWorkflowService(), self)
        dialog.exec()

    def _open_audit(self) -> None:
        if not self._scanned or self.workflow_service is None:
            QMessageBox.information(
                self, MESSAGES["audit_title"], MESSAGES["audit_scan_first"]
            )
            return
        if self._audit_worker is not None:
            return
        worker = AuditWorker(
            self._snapshots,
            self._confirmed_video_identities,
            season_year_enabled=self.app_settings["season_year_enabled"],
            templates=self.app_settings["templates"],
            style=NamingStyle(self.app_settings["replacements"]),
            token=self._tmdb_token or get_tmdb_token(),
        )
        self._audit_worker = worker
        worker.signals.completed.connect(self._audit_completed)
        worker.signals.failed.connect(self._audit_failed)
        worker.signals.finished.connect(self._audit_finished)
        self.statusBar().showMessage(MESSAGES["audit_running"])
        QThreadPool.globalInstance().start(worker)

    def _audit_completed(self, result: object) -> None:
        findings, reports = result
        dialog = AuditDialog(
            findings,
            self._snapshots,
            self._confirmed_video_identities,
            season_year_enabled=self.app_settings["season_year_enabled"],
            templates=self.app_settings["templates"],
            style=NamingStyle(self.app_settings["replacements"]),
            reports=reports,
            parent=self,
        )
        dialog.fixRequested.connect(self._apply_audit_fix)
        dialog.exec()
        self.statusBar().showMessage(
            MESSAGES["audit_complete"].format(count=len(findings))
        )

    def _audit_failed(self, message: str) -> None:
        QMessageBox.warning(self, MESSAGES["audit_title"], message)

    def _audit_finished(self) -> None:
        self._audit_worker = None

    def _apply_audit_fix(self, plan) -> None:
        if self.workflow_service is None or self._apply_worker is not None:
            return
        worker = ApplyWorker(self.workflow_service, plan, self._snapshots)
        self._apply_worker = worker
        worker.signals.progress.connect(self._apply_progress)
        worker.signals.completed.connect(self._apply_completed)
        worker.signals.failed.connect(self._apply_failed)
        worker.signals.finished.connect(self._apply_finished)
        self.apply_page.progress.setRange(0, len(plan.ops))
        self.apply_page.progress.setValue(0)
        self.apply_page.set_summary(
            MESSAGES["audit_fix_running_summary"].format(count=len(plan.ops)),
            len(plan.ops),
        )
        self.apply_page.apply_button.setEnabled(False)
        self.pages.setCurrentIndex(2)
        self.step_indicator.set_current(2)
        self.statusBar().showMessage(MESSAGES["audit_fix_running"])
        QThreadPool.globalInstance().start(worker)

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.app_settings, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            saved = self.settings_store.save(dialog.settings)
        except SettingsError as exc:
            QMessageBox.warning(self, "Settings could not be saved", str(exc))
            return
        self.app_settings = saved
        if self.workflow_service is not None:
            self._refresh_review_model()

    def _navigate(self, step: int) -> None:
        if step == 0:
            self.pages.setCurrentIndex(0)
            self.step_indicator.set_current(0)
        elif step == 1 and self._scanned:
            self.pages.setCurrentIndex(1)
            self.step_indicator.set_current(1)
            self.step_indicator.buttons[2].setEnabled(
                self._plan is not None and bool(self._plan.ops)
            )
        elif step == 2 and self._plan is not None and self._plan.ops:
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
        self.statusBar().showMessage(MESSAGES["scan_running"])
        QThreadPool.globalInstance().start(worker)

    def _scan_completed(self, result: object) -> None:
        service, results, history = result
        self.workflow_service = service
        self._scanned = True
        self._snapshots = []
        self._files = []
        self._media_roots = []
        seen_paths: set[Path] = set()

        for folder, media_files, snapshots in results:
            for node in snapshots:
                if node.path not in seen_paths:
                    self._snapshots.append(node)
                    seen_paths.add(node.path)
            for media in media_files:
                if media.path in {item.path for item in self._files}:
                    continue
                self._files.append(media)
                self._media_roots.append(folder)

        self._last_batch_id = next(
            (
                str(batch["id"])
                for batch in history
                if batch.get("state") in {"applied", "partial"}
            ),
            None,
        )
        self.apply_page.set_history(history)
        self._populate_metadata_table()
        self.folder_label.setText("; ".join(str(folder) for folder, _, _ in results))
        self._refresh_review_model()
        summary = MESSAGES["scan_summary"].format(count=len(self._files))
        self.statusBar().showMessage(summary)
        self.status_label.setText(summary)
        self.pages.setCurrentIndex(1)
        self.step_indicator.set_current(1)
        self.step_indicator.buttons[2].setEnabled(
            self._plan is not None and bool(self._plan.ops)
        )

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

    def _refresh_review_model(self) -> None:
        if self.workflow_service is None:
            return
        self._plan = self.workflow_service.plan(
            self._snapshots,
            self._confirmed_video_identities,
            season_year_enabled=self.app_settings["season_year_enabled"],
            templates=self.app_settings["templates"],
            style=NamingStyle(self.app_settings["replacements"]),
        )
        operations = {
            operation.src: operation
            for operation in self._plan.ops
            if operation.src is not None and operation.dst is not None
        }
        conflicts = {
            finding.path: finding.message
            for finding in self._plan.conflicts
            if finding.path is not None and finding.severity == "error"
        }
        roots = list(dict.fromkeys(self._media_roots))
        groups: list[ReviewNode] = []
        for root in roots:
            children: list[ReviewNode] = []
            for row, media in enumerate(self._files):
                if self._media_roots[row] != root:
                    continue
                identity = self._confirmed_video_identities.get(media.path)
                operation = operations.get(media.path)
                conflict = conflicts.get(media.path)
                if conflict:
                    status = "Red"
                elif operation is not None:
                    status = "Green"
                elif media.kind == "Video":
                    status = "Yellow"
                else:
                    status = "Grey"

                if identity is not None and identity.media_type == "movie":
                    match = f"{identity.title} ({identity.year})"
                elif identity is not None and identity.media_type == "tv":
                    match = (
                        f"{identity.series} S{identity.season:02d}E{identity.episode:02d} "
                        f"— {identity.episode_title}"
                    )
                    if identity.air_date:
                        match += f" · Air date: {display_date(identity.air_date)}"
                elif operation is not None and media.kind == "Subtitle":
                    match = "Attached subtitle"
                elif media.kind == "Video":
                    match = "Needs identification"
                else:
                    match = "Not eligible for video renaming"

                children.append(
                    ReviewNode(
                        media.path.relative_to(root).as_posix(),
                        new_name=operation.dst.name if operation is not None else "",
                        status=status,
                        match=match,
                        path=media.path,
                        checked=status == "Green",
                        tooltip=conflict or str(media.path),
                    )
                )
            group_status = (
                "Green" if children and all(item.status == "Green" for item in children)
                else "Red" if any(item.status == "Red" for item in children)
                else "Yellow"
            )
            group = ReviewNode(
                f"Folder: {root.name}",
                status=group_status,
                match=f"{len(children)} items",
            )
            for child in children:
                group.add_child(child)
            groups.append(group)

        model = ReviewModel(groups)
        self.review_page.set_model(model)
        self.review_page.tree.expandAll()
        self.review_page.tree.selectionModel().currentChanged.connect(
            self._sync_metadata_selection
        )
        blocking = any(
            finding.severity == "error" for finding in self._plan.conflicts
        )
        operation_count = len(self._plan.ops) if not blocking else 0
        summary = (
            MESSAGES["plan_ready"].format(count=operation_count)
            if operation_count
            else MESSAGES["apply_empty_summary"]
        )
        self.apply_page.set_summary(summary, operation_count)
        self.step_indicator.buttons[2].setEnabled(operation_count > 0)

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

    def _scan_failed(self, message: str) -> None:
        self.statusBar().showMessage(MESSAGES["scan_failed"])
        self.status_label.setText(MESSAGES["scan_failed"])
        QMessageBox.warning(self, "Unable to scan folders", message)

    def _scan_finished(self) -> None:
        self._scan_worker = None
        self.add_page.scan_button.setEnabled(bool(self.add_page.selected_folders()))

    def _open_metadata_checks(self) -> None:
        self.pages.setCurrentIndex(1)
        self.review_tabs.setCurrentIndex(1)
        self.step_indicator.set_current(1)

    def _select_next_review_item(self) -> None:
        for row in range(self.review_page.model.rowCount()):
            group_index = self.review_page.model.index(row, 0)
            if self.review_page.model.rowCount(group_index):
                item_index = self.review_page.model.index(0, 0, group_index)
                self.review_page.tree.setCurrentIndex(item_index)
                self.review_page.tree.scrollTo(item_index)
                return

    def _build_approved_plan(self):
        if self._plan is None:
            return None
        selected = set(self.review_page.model.checked_paths())
        if not selected:
            return None
        file_operations = [
            operation for operation in self._plan.ops
            if operation.src is not None and operation.dst is not None
            and not operation.is_dir
        ]
        video_operations = [
            operation for operation in file_operations
            if operation.src is not None
            and operation.src.suffix.casefold() in VIDEO_EXTENSIONS
        ]
        proposed: dict[Path, str] = {}
        for operation in file_operations:
            source = operation.src
            destination = operation.dst
            if source is None or destination is None:
                continue
            if source.suffix.casefold() in VIDEO_EXTENSIONS:
                if source in selected:
                    node = self.review_page.model.find_path(source)
                    proposed[source] = (
                        node.new_name.strip() if node and node.new_name.strip()
                        else destination.name
                    )
                continue
            if source not in selected:
                continue
            associated = [
                video for video in video_operations
                if video.dst is not None
                and (
                    destination.stem.casefold() == video.dst.stem.casefold()
                    or destination.stem.casefold().startswith(
                        video.dst.stem.casefold() + "."
                    )
                )
            ]
            if len(associated) == 1 and associated[0].src in selected:
                proposed[source] = destination.name

        for operation in self._plan.ops:
            if (
                not operation.is_dir or operation.src is None
                or operation.dst is None
            ):
                continue
            descendants = [
                item for item in file_operations
                if item.src is not None and item.src.is_relative_to(operation.src)
            ]
            if descendants and all(item.src in selected for item in descendants):
                proposed[operation.src] = operation.dst.name

        if not proposed:
            return None
        approved = build_rename_plan(self._snapshots, proposed, group_id="video")
        approved.conflicts.extend(self._plan.conflicts)
        approved.warnings.extend(self._plan.warnings)
        return approved

    def _apply_approved_plan(self) -> None:
        if self.workflow_service is None:
            return
        approved = self._build_approved_plan()
        if approved is None or not approved.ops:
            QMessageBox.information(self, "No items selected", MESSAGES["no_checked_items"])
            return
        answer = QMessageBox.question(
            self,
            "Confirm changes",
            MESSAGES["confirm_apply"].format(count=len(approved.ops)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        worker = ApplyWorker(self.workflow_service, approved, self._snapshots)
        self._apply_worker = worker
        worker.signals.progress.connect(self._apply_progress)
        worker.signals.completed.connect(self._apply_completed)
        worker.signals.failed.connect(self._apply_failed)
        worker.signals.finished.connect(self._apply_finished)
        self.apply_page.apply_button.setEnabled(False)
        self.apply_page.progress.setRange(0, len(approved.ops))
        self.apply_page.progress.setValue(0)
        self.statusBar().showMessage("Applying approved changes…")
        QThreadPool.globalInstance().start(worker)

    def _apply_progress(self, completed: int, total: int, destination: str) -> None:
        self.apply_page.progress.setRange(0, total)
        self.apply_page.progress.setValue(completed)
        self.statusBar().showMessage(f"Applied {completed} of {total}: {destination}")

    def _apply_completed(self, result) -> None:
        if result.state in {"applied", "partial"} and result.batch_id:
            self._last_batch_id = result.batch_id
        if self.workflow_service is not None:
            self.apply_page.set_history(self.workflow_service.history())
        if result.state == "applied":
            self.apply_page.progress.setValue(self.apply_page.progress.maximum())
            self.apply_page.set_result(
                [MESSAGES["apply_success"].format(count=result.applied_count)],
                undo_available=self._last_batch_id is not None,
            )
            self.statusBar().showMessage(
                MESSAGES["apply_success"].format(count=result.applied_count)
            )
            self._plan = None
            self._scanned = False
            self.step_indicator.set_current(2)
        else:
            lines = [finding.message for finding in result.findings]
            if not lines:
                lines = [MESSAGES["apply_blocked"]]
            self.apply_page.set_result(
                lines, undo_available=self._last_batch_id is not None
            )
            self.statusBar().showMessage(MESSAGES["apply_blocked"])

    def _apply_failed(self, message: str) -> None:
        self.apply_page.set_result([message], undo_available=self._last_batch_id is not None)
        QMessageBox.warning(self, "Apply could not be completed", message)

    def _apply_finished(self) -> None:
        self._apply_worker = None

    def _undo_selected_batch(self, batch_id: str) -> None:
        self._last_batch_id = batch_id
        self._undo_last_batch()

    def _undo_last_batch(self) -> None:
        if self.workflow_service is None or self._last_batch_id is None:
            return
        worker = UndoWorker(self.workflow_service, self._last_batch_id)
        self._undo_worker = worker
        worker.signals.completed.connect(self._undo_completed)
        worker.signals.failed.connect(self._undo_failed)
        worker.signals.finished.connect(self._undo_finished)
        self.apply_page.undo_button.setEnabled(False)
        self.statusBar().showMessage(MESSAGES["undo_running"])
        QThreadPool.globalInstance().start(worker)

    def _undo_completed(self, result: object) -> None:
        batch_id, history = result
        self._last_batch_id = next(
            (
                str(batch["id"])
                for batch in history
                if batch.get("state") in {"applied", "partial"}
            ),
            None,
        )
        self.apply_page.set_history(history)
        self.apply_page.set_result(
            [MESSAGES["undo_success"]],
            undo_available=self._last_batch_id is not None,
        )
        self.statusBar().showMessage(MESSAGES["undo_success"])
        self._plan = None
        self._scanned = False
        self.pages.setCurrentIndex(0)
        self.step_indicator.set_current(0)

    def _undo_failed(self, message: str) -> None:
        self.apply_page.undo_button.setEnabled(self._last_batch_id is not None)
        QMessageBox.warning(self, "Undo could not be completed", message)

    def _undo_finished(self) -> None:
        self._undo_worker = None
