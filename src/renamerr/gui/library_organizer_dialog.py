"""Preview and apply the metadata-backed library folder tree."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from renamerr.messages import MESSAGES
from renamerr.models import FileNode, Finding
from renamerr.naming.style import NamingStyle
from renamerr.scanner import AUDIO_EXTENSIONS, BOOK_EXTENSIONS
from renamerr.services.book_workflow import BookWorkflowService
from renamerr.services.books import build_book_tree_unit
from renamerr.services.tree_workflow import TreeWorkflowService
from renamerr.services.video import VideoIdentity, build_video_tree_units
from renamerr.services.video_workflow import VideoWorkflowService
from renamerr.tree_builder import TreeBuildResult, TreeUnit


class TreeApplySignals(QObject):
    progress = Signal(int, int)
    completed = Signal(object)
    failed = Signal(str)


class TreeApplyWorker(QRunnable):
    """Apply a reviewed tree plan outside the GUI thread."""

    def __init__(
        self,
        service: TreeWorkflowService,
        result: TreeBuildResult,
        snapshots: list[FileNode],
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.service = service
        self.result = result
        self.snapshots = snapshots
        self.signals = TreeApplySignals()

    def run(self) -> None:
        try:
            result = self.service.apply(
                self.result,
                self.snapshots,
                confirm_remove_empty=True,
                label=MESSAGES["library_organizer_batch_label"],
                progress=lambda current, total, _operation: self.signals.progress.emit(
                    current, total
                ),
            )
            self.signals.completed.emit(result)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class LibraryOrganizerDialog(QDialog):
    """Build a preview from confirmed video identities and parsed book metadata."""

    def __init__(
        self,
        snapshots: list[FileNode],
        video_identities: dict[Path, VideoIdentity],
        settings: dict[str, Any],
        video_service: VideoWorkflowService,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.snapshots = list(snapshots)
        self.video_identities = dict(video_identities)
        self.settings = settings
        self.tree_service = TreeWorkflowService(
            video_service.executor, video_service.undo_service
        )
        self.book_service = BookWorkflowService(
            video_service.executor, video_service.undo_service
        )
        self._units: list[TreeUnit] = []
        self._builder_conflicts: list[Finding] = []
        self._builder_warnings: list[Finding] = []
        self._tree_result: TreeBuildResult | None = None
        self._apply_worker: TreeApplyWorker | None = None

        self.setWindowTitle(MESSAGES["library_organizer_title"])
        self.resize(1000, 720)
        layout = QVBoxLayout(self)

        root_row = QHBoxLayout()
        root_row.addWidget(QLabel(MESSAGES["library_organizer_root"]))
        self.library_root = QLineEdit()
        self.browse_button = QPushButton(MESSAGES["library_organizer_browse"])
        root_row.addWidget(self.library_root, 1)
        root_row.addWidget(self.browse_button)
        layout.addLayout(root_row)

        options = QHBoxLayout()
        self.remove_empty = QCheckBox(MESSAGES["library_organizer_remove_empty"])
        self.preview_button = QPushButton(MESSAGES["library_organizer_preview"])
        options.addWidget(self.remove_empty)
        options.addStretch(1)
        options.addWidget(self.preview_button)
        layout.addLayout(options)

        self.plan_tree = QTreeWidget()
        self.plan_tree.setColumnCount(4)
        self.plan_tree.setHeaderLabels([
            MESSAGES["library_organizer_column_operation"],
            MESSAGES["library_organizer_column_source"],
            MESSAGES["library_organizer_column_destination"],
            MESSAGES["library_organizer_column_details"],
        ])
        self.plan_tree.setAlternatingRowColors(True)
        layout.addWidget(self.plan_tree, 1)

        self.extras = QTableWidget(0, 3)
        self.extras.setHorizontalHeaderLabels([
            MESSAGES["library_organizer_extra_file"],
            MESSAGES["library_organizer_extra_owner"],
            MESSAGES["library_organizer_extra_action"],
        ])
        self.extras.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.extras)

        footer = QHBoxLayout()
        self.status = QLabel()
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.apply_button = QPushButton(MESSAGES["library_organizer_apply"])
        self.apply_button.setEnabled(False)
        footer.addWidget(self.status, 1)
        footer.addWidget(self.progress)
        footer.addWidget(self.apply_button)
        layout.addLayout(footer)

        self.browse_button.clicked.connect(self._browse_library_root)
        self.preview_button.clicked.connect(self._build_preview)
        self.apply_button.clicked.connect(self._apply)
        self.library_root.textChanged.connect(self._invalidate_preview)
        self.remove_empty.toggled.connect(self._invalidate_preview)

    def _invalidate_preview(self, *_: object) -> None:
        self._tree_result = None
        self.plan_tree.clear()
        self.apply_button.setEnabled(False)
        if self.status.text():
            self.status.clear()

    def _browse_library_root(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, MESSAGES["library_organizer_root"], self.library_root.text()
        )
        if selected:
            self.library_root.setText(selected)

    def _book_units(self, root: Path) -> list[TreeUnit]:
        by_parent: dict[Path, list[Path]] = defaultdict(list)
        supported = AUDIO_EXTENSIONS | BOOK_EXTENSIONS
        for node in self.snapshots:
            if not node.is_dir and node.path.suffix.casefold() in supported:
                by_parent[node.path.parent].append(node.path)

        result: list[TreeUnit] = []
        for directory, paths in sorted(
            by_parent.items(), key=lambda item: str(item[0]).casefold()
        ):
            book_units = self.book_service.group_directory(
                sorted(paths, key=lambda path: path.name.casefold()),
                library_root=root,
            )
            all_book_paths = {item.path for unit in book_units for item in unit.files}
            for index, book_unit in enumerate(book_units):
                sidecars: list[Path] = []
                sidecar_extensions = {
                    ".jpg", ".jpeg", ".png", ".webp", ".cue", ".opf", ".json",
                }
                candidates = [
                    node.path for node in self.snapshots
                    if not node.is_dir and node.path.parent == directory
                    and node.path not in all_book_paths
                    and node.path.suffix.casefold() in sidecar_extensions
                    and (
                        node.path.suffix.casefold() != ".json"
                        or node.path.name.casefold() == "metadata.json"
                    )
                ]
                if len(book_units) == 1:
                    sidecars = candidates
                else:
                    title_key = book_unit.files[0].identity.title.casefold()
                    sidecars = [
                        path for path in candidates
                        if path.stem.casefold() == title_key
                    ]
                built = build_book_tree_unit(
                    book_unit,
                    unit_id=f"book:{directory.name}:{index}",
                    templates=self.settings["templates"],
                    style=NamingStyle(self.settings["replacements"]),
                    author_registry=self.book_service.author_registry,
                    sidecars=sidecars,
                )
                self._builder_conflicts.extend(built.conflicts)
                self._builder_warnings.extend(built.warnings)
                if built.unit is not None:
                    result.append(built.unit)
        return result

    def _assign_unknown_files(self, units: list[TreeUnit]) -> list[TreeUnit]:
        units_by_parent: dict[Path, set[int]] = defaultdict(set)
        assigned: set[Path] = set()
        for index, unit in enumerate(units):
            for source in (*unit.source_files, *unit.sidecars):
                assigned.add(source)
                units_by_parent[source.parent].add(index)

        updated = list(units)
        for parent, indexes in units_by_parent.items():
            extras = tuple(
                node.path for node in self.snapshots
                if not node.is_dir and node.path.parent == parent
                and node.path not in assigned
            )
            if not extras:
                continue
            if len(indexes) == 1:
                index = next(iter(indexes))
                updated[index] = replace(updated[index], unknown_files=extras)
            else:
                for path in extras:
                    self._builder_warnings.append(Finding(
                        "W_TREE_EXTRA_AMBIGUOUS", "warning", path,
                        MESSAGES["library_organizer_unassigned_extra"],
                    ))
        return updated

    def _collect_extra_choices(self) -> dict[Path, str]:
        choices: dict[Path, str] = {}
        for row in range(self.extras.rowCount()):
            path_item = self.extras.item(row, 0)
            combo = self.extras.cellWidget(row, 2)
            if path_item is None or not isinstance(combo, QComboBox):
                continue
            choice = combo.currentData()
            if choice:
                choices[Path(path_item.text())] = str(choice)
        return choices

    def _build_preview(self) -> None:
        root = Path(self.library_root.text().strip()).expanduser()
        if not root.is_dir():
            self._invalidate_preview()
            QMessageBox.warning(
                self, self.windowTitle(), MESSAGES["library_organizer_choose_root"]
            )
            return
        previous_choices = self._collect_extra_choices()
        self._builder_conflicts = []
        self._builder_warnings = []
        units: list[TreeUnit] = []
        if self.video_identities:
            video_result = build_video_tree_units(
                self.snapshots,
                self.video_identities,
                season_year_enabled=self.settings["season_year_enabled"],
                templates=self.settings["templates"],
                style=NamingStyle(self.settings["replacements"]),
            )
            units.extend(video_result.units)
            self._builder_conflicts.extend(video_result.conflicts)
            self._builder_warnings.extend(video_result.warnings)
        units.extend(self._book_units(root))
        self._units = self._assign_unknown_files(units)

        self.extras.setRowCount(0)
        for unit in self._units:
            for path in unit.unknown_files:
                row = self.extras.rowCount()
                self.extras.insertRow(row)
                self.extras.setItem(row, 0, QTableWidgetItem(str(path)))
                self.extras.setItem(row, 1, QTableWidgetItem(unit.unit_id))
                combo = QComboBox()
                combo.addItem(MESSAGES["library_organizer_choose_action"], None)
                combo.addItem(MESSAGES["library_organizer_move_extra"], "move")
                combo.addItem(MESSAGES["library_organizer_leave_extra"], "leave")
                combo.addItem(MESSAGES["library_organizer_skip_extra"], "skip")
                combo.currentIndexChanged.connect(self._invalidate_preview)
                previous_choice = previous_choices.get(path)
                if previous_choice:
                    index = combo.findData(previous_choice)
                    if index >= 0:
                        combo.setCurrentIndex(index)
                self.extras.setCellWidget(row, 2, combo)

        self._tree_result = self.tree_service.plan(
            root,
            self.snapshots,
            self._units,
            extra_file_choices=self._collect_extra_choices(),
            remove_empty_sources=self.remove_empty.isChecked(),
        )
        self._tree_result.plan.conflicts.extend(self._builder_conflicts)
        self._tree_result.plan.warnings.extend(self._builder_warnings)
        self._render_plan()
        has_conflicts = bool(self._tree_result.plan.conflicts)
        unresolved = self._tree_result.requires_review
        self.apply_button.setEnabled(
            bool(self._tree_result.plan.ops) and not has_conflicts and not unresolved
        )
        if not self._units:
            self.status.setText(MESSAGES["library_organizer_no_units"])
        elif has_conflicts:
            self.status.setText(MESSAGES["library_organizer_conflicts"])
        elif unresolved:
            self.status.setText(MESSAGES["library_organizer_unknown"])
        else:
            self.status.setText(
                MESSAGES["library_organizer_ready"].format(count=len(self._units))
            )

    def _render_plan(self) -> None:
        self.plan_tree.clear()
        if self._tree_result is None:
            return
        parents: dict[str, QTreeWidgetItem] = {}
        for unit in self._units:
            parent = QTreeWidgetItem([
                unit.kind, unit.unit_id, str(unit.target_folder),
                MESSAGES["library_organizer_media_count"].format(
                    count=len(unit.source_files)
                ),
            ])
            self.plan_tree.addTopLevelItem(parent)
            parents[unit.unit_id] = parent
        for operation in self._tree_result.plan.ops:
            if operation.op != "move" or operation.group_id not in parents:
                continue
            child = QTreeWidgetItem([
                "Move", str(operation.src or ""), str(operation.dst or ""), ""
            ])
            parents[operation.group_id].addChild(child)
        for parent in parents.values():
            parent.setExpanded(True)
        for operation in self._tree_result.plan.ops:
            if operation.op == "mkdir":
                self.plan_tree.addTopLevelItem(QTreeWidgetItem([
                    "Create folder", "", str(operation.dst), ""
                ]))
            elif operation.op == "rmdir":
                self.plan_tree.addTopLevelItem(QTreeWidgetItem([
                    "Remove empty folder", str(operation.src), "", "Confirmation required"
                ]))
        for finding in self._tree_result.plan.conflicts:
            self.plan_tree.addTopLevelItem(QTreeWidgetItem([
                finding.code, str(finding.path or ""), "", finding.message
            ]))
        for finding in self._tree_result.plan.warnings:
            self.plan_tree.addTopLevelItem(QTreeWidgetItem([
                finding.code, str(finding.path or ""), "", finding.message
            ]))
        self.plan_tree.resizeColumnToContents(0)
        self.plan_tree.resizeColumnToContents(1)

    def _apply(self) -> None:
        if self._tree_result is None:
            QMessageBox.information(
                self, self.windowTitle(), MESSAGES["library_organizer_preview_first"]
            )
            return
        if self._tree_result.plan.conflicts:
            QMessageBox.warning(
                self, self.windowTitle(), MESSAGES["library_organizer_conflicts"]
            )
            return
        if self._tree_result.requires_review:
            QMessageBox.warning(
                self, self.windowTitle(), MESSAGES["library_organizer_unknown"]
            )
            return
        if self._tree_result.requires_empty_folder_confirmation:
            answer = QMessageBox.question(
                self, self.windowTitle(), MESSAGES["tree_rmdir_confirmation"]
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        worker = TreeApplyWorker(
            self.tree_service, self._tree_result, self.snapshots
        )
        self._apply_worker = worker
        worker.signals.progress.connect(self._apply_progress)
        worker.signals.completed.connect(self._apply_completed)
        worker.signals.failed.connect(self._apply_failed)
        self.apply_button.setEnabled(False)
        self.preview_button.setEnabled(False)
        self.status.setText(MESSAGES["library_organizer_running"])
        QThreadPool.globalInstance().start(worker)

    def _apply_progress(self, current: int, total: int) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(current)

    def _apply_completed(self, result: object) -> None:
        self._apply_worker = None
        self.preview_button.setEnabled(True)
        state = getattr(result, "state", "failed")
        if state == "applied":
            self.status.setText(MESSAGES["library_organizer_applied"])
            QMessageBox.information(
                self, self.windowTitle(), MESSAGES["library_organizer_applied"]
            )
            self.accept()
        else:
            self.status.setText(MESSAGES["library_organizer_failed"])
            QMessageBox.warning(
                self, self.windowTitle(), MESSAGES["library_organizer_failed"]
            )

    def _apply_failed(self, message: str) -> None:
        self._apply_worker = None
        self.preview_button.setEnabled(True)
        self.status.setText(MESSAGES["library_organizer_failed"])
        QMessageBox.warning(self, self.windowTitle(), message)
