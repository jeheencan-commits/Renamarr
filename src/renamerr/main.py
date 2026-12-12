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
from renamerr.parser import ParsedFilename, parse_filename
from renamerr.scanner import MediaFile, scan_folder


class MainWindow(QMainWindow):
    """Main window for read-only scanning and filename interpretation."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Renamerr {__version__}")
        self.resize(1280, 680)
        self._files: list[MediaFile] = []

        central = QWidget(self)
        layout = QVBoxLayout(central)
        intro = QLabel(
            "Choose a media folder to inspect its contents and review Renamerr's "
            "filename guesses. This version is read-only: it will not rename or move anything."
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

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            [
                "File type",
                "File name",
                "Detected type",
                "Proposed title",
                "Year",
                "Season / episode",
                "Episode title",
                "Review",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(
            1, self.table.horizontalHeader().ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            3, self.table.horizontalHeader().ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            6, self.table.horizontalHeader().ResizeMode.Stretch
        )
        self.table.setColumnWidth(0, 85)
        self.table.setColumnWidth(2, 105)
        self.table.setColumnWidth(4, 65)
        self.table.setColumnWidth(5, 120)
        self.table.setColumnWidth(7, 80)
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
        review_count = 0
        for row, media in enumerate(self._files):
            parsed = parse_filename(media.path.name) if media.kind == "Video" else None
            values = self._row_values(media, parsed, folder)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 7 and parsed is not None:
                    if parsed.needs_review:
                        item.setToolTip("\n".join(parsed.warnings))
                    else:
                        item.setToolTip("No parser warnings.")
                if column == 1:
                    item.setToolTip(str(media.path))
                if column in (4, 5):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(row, column, item)
            if parsed is not None and parsed.needs_review:
                review_count += 1

        self.status_label.setText(
            f"Found {len(self._files)} supported media file(s). "
            f"{review_count} video filename(s) need review. No files changed."
        )

    @staticmethod
    def _row_values(
        media: MediaFile, parsed: ParsedFilename | None, folder: Path
    ) -> list[str]:
        if parsed is None:
            detected_type = title = year = season_episode = episode_title = review = "—"
        else:
            detected_type = parsed.media_type.upper()
            title = parsed.title or "—"
            year = str(parsed.year) if parsed.year is not None else "—"
            if parsed.season is None:
                season_episode = f"E{parsed.episode:02d}" if parsed.episode is not None else "—"
            else:
                season_episode = f"S{parsed.season:02d}E{parsed.episode:02d}"
                if parsed.episode_end is not None:
                    season_episode += f"-E{parsed.episode_end:02d}"
            episode_title = parsed.episode_title or "—"
            review = "Review" if parsed.needs_review else "OK"

        return [
            media.kind,
            str(media.path.relative_to(folder)),
            detected_type,
            title,
            year,
            season_episode,
            episode_title,
            review,
        ]

    def closeEvent(self, event: object) -> None:
        """No file operations are pending in this read-only milestone."""
        super().closeEvent(event)  # type: ignore[arg-type]


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Renamerr")
    app.setOrganizationName("Renamerr")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
