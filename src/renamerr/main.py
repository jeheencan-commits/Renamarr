"""Renamerr desktop application entry point."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from renamerr import __version__
from renamerr.scanner import MediaFile, scan_folder


class MainWindow(QMainWindow):
    """Main window for the first read-only milestone."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Renamerr {__version__}")
        self.resize(980, 620)
        self._files: list[MediaFile] = []

        central = QWidget(self)
        layout = QVBoxLayout(central)
        intro = QLabel(
            "Choose a media folder to inspect its contents. "
            "This first version is read-only: it will not rename or move anything."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        controls = QHBoxLayout()
        self.folder_label = QLabel("No folder selected")
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.choose_button = QPushButton("Choose folder…")
        self.choose_button.clicked.connect(self.choose_folder)
        self.scan_button = QPushButton("Scan again")
        self.scan_button.setEnabled(False)
        self.scan_button.clicked.connect(self.scan_selected_folder)
        controls.addWidget(self.folder_label, 1)
        controls.addWidget(self.choose_button)
        controls.addWidget(self.scan_button)
        layout.addLayout(controls)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Type", "File name", "Size"])
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(1, self.table.horizontalHeader().ResizeMode.Stretch)
        self.table.setColumnWidth(0, 90)
        self.table.setColumnWidth(2, 120)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("Ready")
        layout.addWidget(self.status_label)
        self.setCentralWidget(central)

    def choose_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Choose media folder")
        if selected:
            self.folder_label.setText(selected)
            self.scan_button.setEnabled(True)
            self.scan_selected_folder()

    def scan_selected_folder(self) -> None:
        folder = Path(self.folder_label.text())
        try:
            self._files = scan_folder(folder)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Unable to scan folder", str(exc))
            return

        self.table.setRowCount(len(self._files))
        for row, media in enumerate(self._files):
            self.table.setItem(row, 0, QTableWidgetItem(media.kind))
            self.table.setItem(row, 1, QTableWidgetItem(str(media.path.relative_to(folder))))
            size_item = QTableWidgetItem(self._format_size(media.size_bytes))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 2, size_item)
        self.status_label.setText(f"Found {len(self._files)} supported media file(s). No files changed.")

    @staticmethod
    def _format_size(size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024 or unit == "TB":
                return f"{value:.1f} {unit}"
            value /= 1024
        return f"{size} B"


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Renamerr")
    app.setOrganizationName("Renamerr")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
