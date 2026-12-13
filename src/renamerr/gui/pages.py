"""Reusable pages and navigation controls for the Renamerr desktop workflow."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from renamerr.gui.review_model import ReviewModel
from renamerr.messages import MESSAGES
from renamerr.naming.dates import display_date


class StepIndicator(QWidget):
    """Three-step navigation for Add, Review and Apply."""

    stepSelected = Signal(int)

    LABELS = tuple(MESSAGES[key] for key in ("step_add", "step_review", "step_apply"))

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        self.buttons: list[QPushButton] = []
        for index, label in enumerate(self.LABELS):
            button = QPushButton(label)
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, step=index: self.stepSelected.emit(step))
            layout.addWidget(button)
            self.buttons.append(button)
        self.set_current(0)

    def set_current(self, step: int) -> None:
        for index, button in enumerate(self.buttons):
            button.setChecked(index == step)
            button.setEnabled(index <= step)


class AddPage(QWidget):
    """Folder selection and scan setup."""

    scanRequested = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        layout = QVBoxLayout(self)
        title = QLabel(MESSAGES["add_title"])
        title.setStyleSheet("font-weight: 600;")
        layout.addWidget(title)
        self.drop_hint = QLabel(MESSAGES["drop_hint"])
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_hint.setMinimumHeight(72)
        self.drop_hint.setStyleSheet("border: 1px dashed palette(mid); padding: 12px;")
        layout.addWidget(self.drop_hint)
        self.folder_list = QListWidget()
        self.folder_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        layout.addWidget(self.folder_list, 1)

        controls = QHBoxLayout()
        self.type_selector = QComboBox()
        self.type_selector.addItems(MESSAGES["media_types"])
        self.add_button = QPushButton(MESSAGES["add_folder"])
        self.remove_button = QPushButton(MESSAGES["remove_selected"])
        self.scan_button = QPushButton(MESSAGES["scan_folders"])
        self.add_button.clicked.connect(self.choose_folders)
        self.remove_button.clicked.connect(self.remove_selected)
        self.scan_button.clicked.connect(
            lambda: self.scanRequested.emit(self.selected_folders())
        )
        controls.addWidget(QLabel(MESSAGES["type_label"]))
        controls.addWidget(self.type_selector)
        controls.addStretch(1)
        controls.addWidget(self.add_button)
        controls.addWidget(self.remove_button)
        controls.addWidget(self.scan_button)
        layout.addLayout(controls)
        self.remove_button.setEnabled(False)
        self.scan_button.setEnabled(False)
        self.folder_list.itemSelectionChanged.connect(self._selection_changed)

    def choose_folders(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, MESSAGES["folder_dialog"])
        if selected:
            self.add_folder(Path(selected))

    def add_folder(self, path: Path) -> bool:
        folder = Path(path).expanduser()
        if not folder.is_dir() or folder.is_symlink():
            return False
        resolved = folder.resolve()
        if any(Path(self.folder_list.item(i).data(Qt.ItemDataRole.UserRole)) == resolved
               for i in range(self.folder_list.count())):
            return False
        item = QListWidgetItem(str(resolved))
        item.setData(Qt.ItemDataRole.UserRole, str(resolved))
        self.folder_list.addItem(item)
        self.scan_button.setEnabled(True)
        return True

    def selected_folders(self) -> list[Path]:
        return [
            Path(self.folder_list.item(index).data(Qt.ItemDataRole.UserRole))
            for index in range(self.folder_list.count())
        ]

    def remove_selected(self) -> None:
        for item in self.folder_list.selectedItems():
            self.folder_list.takeItem(self.folder_list.row(item))
        self._selection_changed()
        self.scan_button.setEnabled(self.folder_list.count() > 0)

    def _selection_changed(self) -> None:
        self.remove_button.setEnabled(bool(self.folder_list.selectedItems()))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        mime_data: QMimeData = event.mimeData()
        for url in mime_data.urls():
            if url.isLocalFile():
                self.add_folder(Path(url.toLocalFile()))
        event.acceptProposedAction()


class ReviewPage(QWidget):
    """Editable tree review with group/file selection controls."""

    stepByStepRequested = Signal()
    searchAgainRequested = Signal()

    def __init__(
        self, model: ReviewModel | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.model = model or ReviewModel()
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        self.select_all_button = QPushButton(MESSAGES["review_select_all"])
        self.select_none_button = QPushButton(MESSAGES["review_select_none"])
        self.only_green_button = QPushButton(MESSAGES["review_only_green"])
        self.step_button = QPushButton(MESSAGES["review_step_by_step"])
        self.search_again_button = QPushButton(MESSAGES["review_search_again"])
        for button in (
            self.select_all_button,
            self.select_none_button,
            self.only_green_button,
            self.step_button,
            self.search_again_button,
        ):
            toolbar.addWidget(button)
        layout.addLayout(toolbar)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setEditTriggers(
            QTreeView.EditTrigger.DoubleClicked
            | QTreeView.EditTrigger.EditKeyPressed
            | QTreeView.EditTrigger.SelectedClicked
        )
        self.tree.header().setStretchLastSection(True)
        self.tree.setColumnWidth(0, 330)
        self.tree.setColumnWidth(1, 360)
        self.tree.setColumnWidth(2, 110)
        layout.addWidget(self.tree, 1)
        self.details = QLabel(MESSAGES["review_details_hint"])
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        self.select_all_button.clicked.connect(lambda: self._set_all(True))
        self.select_none_button.clicked.connect(lambda: self._set_all(False))
        self.only_green_button.clicked.connect(self._select_green)
        self.step_button.clicked.connect(self.stepByStepRequested.emit)
        self.search_again_button.clicked.connect(self.searchAgainRequested.emit)
        self.tree.selectionModel().currentChanged.connect(self._show_details)

    def set_model(self, model: ReviewModel) -> None:
        self.model = model
        self.tree.setModel(model)
        self.tree.selectionModel().currentChanged.connect(self._show_details)
        self.tree.expandAll()

    def _set_all(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(self.model.rowCount()):
            self.model.setData(
                self.model.index(row, 0), state, Qt.ItemDataRole.CheckStateRole
            )

    def _select_green(self) -> None:
        for node in self.model.iter_nodes():
            if node.path is None or node.children:
                continue
            index = self.model._index_for_node(node)
            state = (
                Qt.CheckState.Checked if node.status == "Green"
                else Qt.CheckState.Unchecked
            )
            self.model.setData(index, state, Qt.ItemDataRole.CheckStateRole)

    def _show_details(self, current, _previous) -> None:
        if not current.isValid():
            self.details.setText(MESSAGES["review_details_hint"])
            return
        node = current.internalPointer()
        self.details.setText(
            f"{node.match or MESSAGES['review_no_match']}\\n"
            f"{node.tooltip or node.current_name}"
        )


class ApplyPage(QWidget):
    """Apply summary, progress, results and Undo entry point."""

    applyRequested = Signal()
    undoRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        title = QLabel(MESSAGES["apply_title"])
        title.setStyleSheet("font-weight: 600;")
        layout.addWidget(title)
        self.summary = QLabel(MESSAGES["apply_empty_summary"])
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.results = QListWidget()
        layout.addWidget(self.results, 1)
        layout.addWidget(QLabel("Undo history"))
        self.history_list = QListWidget()
        self.history_list.setObjectName("undoHistory")
        layout.addWidget(self.history_list)
        controls = QHBoxLayout()
        controls.addStretch(1)
        self.undo_button = QPushButton("Undo Selected Batch")
        self.apply_button = QPushButton(MESSAGES["apply_changes"])
        self.apply_button.clicked.connect(self.applyRequested.emit)
        self.undo_button.clicked.connect(self._request_undo)
        controls.addWidget(self.undo_button)
        controls.addWidget(self.apply_button)
        layout.addLayout(controls)
        self.undo_button.setEnabled(False)
        self.apply_button.setEnabled(False)

    def set_summary(self, text: str, operation_count: int) -> None:
        self.summary.setText(text)
        self.apply_button.setEnabled(operation_count > 0)

    def set_history(self, history: list[dict[str, object]]) -> None:
        self.history_list.clear()
        first_undoable = None
        for batch in history:
            batch_id = str(batch.get("id", ""))
            state = str(batch.get("state", "unknown"))
            label = str(batch.get("label") or "Renamerr batch")
            created_at = batch.get("created_at")
            date_label = ""
            if isinstance(created_at, (int, float)):
                try:
                    created = datetime.fromtimestamp(float(created_at) / 1_000_000_000)
                    date_label = f"{display_date(created)} {created:%H:%M:%S} — "
                except (OverflowError, OSError, ValueError):
                    date_label = ""
            item = QListWidgetItem(f"{date_label}{label} — {state}")
            item.setData(Qt.ItemDataRole.UserRole, batch_id)
            item.setToolTip(f"Batch ID: {batch_id}")
            if state in {"applied", "partial"} and batch_id:
                if first_undoable is None:
                    first_undoable = self.history_list.count()
            else:
                item.setFlags(
                    item.flags()
                    & ~Qt.ItemFlag.ItemIsEnabled
                    & ~Qt.ItemFlag.ItemIsSelectable
                )
            self.history_list.addItem(item)
        if first_undoable is not None:
            self.history_list.setCurrentRow(first_undoable)
        self.undo_button.setEnabled(first_undoable is not None)

    def _request_undo(self) -> None:
        item = self.history_list.currentItem()
        batch_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if batch_id:
            self.undoRequested.emit(str(batch_id))

    def set_result(self, lines: list[str], *, undo_available: bool) -> None:
        self.results.clear()
        self.results.addItems(lines)
        self.undo_button.setEnabled(undo_available)
        self.apply_button.setEnabled(False)
