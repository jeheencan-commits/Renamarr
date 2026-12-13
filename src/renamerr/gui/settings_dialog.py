"""Graphical settings editor for naming templates and filename style."""

from __future__ import annotations

from copy import deepcopy

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from renamerr.naming.style import DEFAULT_TEMPLATES, NamingStyle
from renamerr.settings import (
    DATE_FORMAT,
    TEMPLATE_TYPES,
    SettingsError,
    validate_settings,
)
from renamerr.template_preview import SAMPLE_VALUES, TemplatePreviewWidget


class SettingsDialog(QDialog):
    """Edit templates, character replacements and the season-year option."""

    def __init__(
        self, settings: dict, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Renamerr Settings")
        self.resize(760, 620)
        self._settings = deepcopy(settings)
        self._active_template_key: str | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Naming templates"))
        self.template_selector = QComboBox()
        self.template_selector.setObjectName("templateSelector")
        self._template_keys = list(TEMPLATE_TYPES)
        labels = {
            "movie_folder": "Movie folder",
            "movie_file": "Movie file",
            "series_folder": "Series folder",
            "season_folder": "Season folder",
            "episode_file": "Episode file",
            "multi_episode_file": "Multi-episode file",
            "author_folder": "Author folder",
            "book_series_folder": "Book series folder",
            "book_folder": "Book folder",
            "book_file": "Book file",
            "chapter_file": "Chapter file",
            "standalone_book_folder": "Standalone book folder",
            "standalone_book_file": "Standalone book file",
        }
        for key in self._template_keys:
            self.template_selector.addItem(labels[key], key)
        layout.addWidget(self.template_selector)

        self.preview = TemplatePreviewWidget("movie")
        self.preview.setObjectName("templatePreviewWidget")
        layout.addWidget(self.preview)

        layout.addWidget(QLabel("Filename character replacements"))
        self.replacement_table = QTableWidget(0, 2)
        self.replacement_table.setHorizontalHeaderLabels(
            ["Character", "Replace with"]
        )
        self.replacement_table.horizontalHeader().setStretchLastSection(True)
        self.replacement_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        layout.addWidget(self.replacement_table, 1)
        replacement_controls = QHBoxLayout()
        self.add_replacement_button = QPushButton("Add replacement")
        self.remove_replacement_button = QPushButton("Remove selected")
        replacement_controls.addWidget(self.add_replacement_button)
        replacement_controls.addWidget(self.remove_replacement_button)
        replacement_controls.addStretch(1)
        layout.addLayout(replacement_controls)
        self.add_replacement_button.clicked.connect(self._add_replacement)
        self.remove_replacement_button.clicked.connect(self._remove_replacement)
        self._load_replacements()
        self.replacement_table.itemChanged.connect(self._refresh_style_preview)

        self.season_year_checkbox = QCheckBox(
            "Include the first episode's year in season folder names"
        )
        self.season_year_checkbox.setChecked(
            bool(self._settings["season_year_enabled"])
        )
        layout.addWidget(self.season_year_checkbox)

        date_row = QHBoxLayout()
        date_row.addWidget(QLabel("Date display format"))
        date_row.addWidget(QLabel(DATE_FORMAT))
        date_row.addStretch(1)
        layout.addLayout(date_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.template_selector.currentIndexChanged.connect(
            self._template_selected
        )
        self._template_selected(0)

    @property
    def settings(self) -> dict:
        """Return the validated settings after the user saves."""
        return deepcopy(self._settings)

    def _load_replacements(self) -> None:
        replacements = self._settings["replacements"]
        self.replacement_table.setRowCount(len(replacements))
        for row, (source, replacement) in enumerate(replacements.items()):
            self.replacement_table.setItem(row, 0, QTableWidgetItem(source))
            self.replacement_table.setItem(row, 1, QTableWidgetItem(replacement))

    def _template_selected(self, index: int) -> None:
        if index < 0:
            return
        if self._active_template_key is not None:
            self._settings["templates"][self._active_template_key] = (
                self.preview.template_edit.text()
            )
        key = self.template_selector.itemData(index)
        self._active_template_key = key
        template_type = TEMPLATE_TYPES[key]
        self.preview.template_type = template_type
        self.preview.values = dict(SAMPLE_VALUES[template_type])
        self.preview.template_edit.setText(
            self._settings["templates"].get(key, DEFAULT_TEMPLATES[key])
        )
        self._refresh_style_preview()

    def _refresh_style_preview(self) -> None:
        try:
            style = NamingStyle(self._collect_replacements())
        except (SettingsError, ValueError) as exc:
            self.preview.preview_label.setText(f"Style error: {exc}")
            return
        self.preview.style = style
        self.preview.update_preview()

    def _add_replacement(self) -> None:
        row = self.replacement_table.rowCount()
        self.replacement_table.insertRow(row)
        self.replacement_table.setItem(row, 0, QTableWidgetItem(""))
        self.replacement_table.setItem(row, 1, QTableWidgetItem(""))
        self.replacement_table.setCurrentCell(row, 0)

    def _remove_replacement(self) -> None:
        rows = sorted(
            {index.row() for index in self.replacement_table.selectedIndexes()},
            reverse=True,
        )
        for row in rows:
            self.replacement_table.removeRow(row)

    def _collect_replacements(self) -> dict[str, str]:
        replacements: dict[str, str] = {}
        for row in range(self.replacement_table.rowCount()):
            source_item = self.replacement_table.item(row, 0)
            replacement_item = self.replacement_table.item(row, 1)
            source = source_item.text() if source_item is not None else ""
            replacement = (
                replacement_item.text() if replacement_item is not None else ""
            )
            if not source and not replacement:
                continue
            if source in replacements:
                raise SettingsError(f"Duplicate replacement character: {source}.")
            replacements[source] = replacement
        NamingStyle(replacements).validate()
        return replacements

    def _save(self) -> None:
        key = self.template_selector.currentData()
        try:
            self._settings["templates"][key] = self.preview.template_edit.text()
            self._settings["replacements"] = self._collect_replacements()
            self._settings["season_year_enabled"] = (
                self.season_year_checkbox.isChecked()
            )
            self._settings = validate_settings(self._settings)
        except (SettingsError, ValueError) as exc:
            QMessageBox.warning(self, "Invalid settings", str(exc))
            return
        self.accept()
