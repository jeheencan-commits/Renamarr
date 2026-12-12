"""Renamerr desktop application entry point."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from renamerr import __version__
from renamerr.credentials import get_tmdb_token, save_tmdb_token
from renamerr.metadata import MediaCandidate
from renamerr.parser import ParsedFilename, parse_filename
from renamerr.providers.tmdb import TMDbProvider
from renamerr.scanner import MediaFile, scan_folder


class SearchSignals(QObject):
    """Signals emitted by a background metadata search."""

    results = Signal(object)
    error = Signal(str)
    finished = Signal()


class TMDbSearchWorker(QRunnable):
    """Run a TMDb search away from the GUI thread."""

    def __init__(self, token: str, parsed: ParsedFilename) -> None:
        super().__init__()
        self.token = token
        self.parsed = parsed
        self.signals = SearchSignals()

    def run(self) -> None:
        try:
            with TMDbProvider(self.token) as provider:
                candidates = provider.search(
                    self.parsed.media_type, self.parsed.title, self.parsed.year
                )
            self.signals.results.emit(candidates)
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class CandidateDialog(QDialog):
    """Require an explicit user choice among provider candidates."""

    def __init__(self, candidates: list[MediaCandidate], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review TMDb matches")
        self.resize(760, 460)
        self.candidates = candidates
        self.selected_candidate: MediaCandidate | None = None

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Choose the correct title. Renamerr will not accept a match automatically."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.list_widget = QListWidget()
        for candidate in candidates:
            year = str(candidate.year) if candidate.year is not None else "Year unknown"
            self.list_widget.addItem(
                f"{candidate.title} ({year}) — {candidate.match_score}% title/year score"
            )
        layout.addWidget(self.list_widget, 1)

        self.details = QLabel("Select a candidate to inspect its details.")
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.details)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.use_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.use_button.setText("Use this match")
        self.use_button.setEnabled(False)
        self.buttons.accepted.connect(self._accept_selected)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.list_widget.currentRowChanged.connect(self._show_candidate)
        self.list_widget.setCurrentRow(-1)

    def _show_candidate(self, row: int) -> None:
        valid = 0 <= row < len(self.candidates)
        self.use_button.setEnabled(valid)
        if not valid:
            self.details.setText("Select a candidate to inspect its details.")
            return
        candidate = self.candidates[row]
        language = candidate.original_language or "unknown"
        reasons = "; ".join(candidate.match_reasons)
        overview = candidate.overview or "No overview supplied."
        self.details.setText(
            f"Original language: {language}\n"
            f"Match evidence: {reasons}\n\n{overview}"
        )

    def _accept_selected(self) -> None:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self.candidates):
            self.selected_candidate = self.candidates[row]
            self.accept()


class MainWindow(QMainWindow):
    """Main window for read-only scanning and metadata review."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Renamerr {__version__}")
        self.resize(1280, 680)
        self._files: list[MediaFile] = []
        self._parsed_by_row: dict[int, ParsedFilename] = {}
        self._selected_matches: dict[Path, MediaCandidate] = {}
        self._tmdb_token: str | None = None
        self._search_worker: TMDbSearchWorker | None = None

        settings_menu = self.menuBar().addMenu("Settings")
        token_action = QAction("TMDb access token…", self)
        token_action.triggered.connect(self.configure_tmdb_token)
        settings_menu.addAction(token_action)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        intro = QLabel(
            "Choose a media folder to inspect its contents, review filename guesses, "
            "and search TMDb for possible matches. This version is read-only: it will "
            "not rename or move anything."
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
        self.search_button = QPushButton("Search TMDb for selected file")
        self.search_button.setEnabled(False)
        self.search_button.clicked.connect(self.search_selected_file)
        controls.addWidget(self.folder_label, 1)
        controls.addWidget(self.choose_button)
        controls.addWidget(self.scan_button)
        controls.addWidget(self.search_button)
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
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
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
        self.table.itemSelectionChanged.connect(self._update_search_button)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("Ready")
        layout.addWidget(self.status_label)
        self.setCentralWidget(central)

    def configure_tmdb_token(self) -> None:
        token, accepted = QInputDialog.getText(
            self,
            "TMDb access token",
            "Paste your TMDb API Read Access Token. Renamerr stores it in your "
            "operating system's credential store when available.",
            QLineEdit.EchoMode.Password,
        )
        if not accepted or not token.strip():
            return
        token = token.strip()
        if save_tmdb_token(token):
            self._tmdb_token = None
            QMessageBox.information(
                self, "TMDb token saved", "The token was saved in your OS credential store."
            )
        else:
            self._tmdb_token = token
            QMessageBox.information(
                self,
                "Token for this session",
                "Secure credential storage is unavailable. The token will be kept "
                "in memory until Renamerr closes; it was not written to a settings file.",
            )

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

        self._parsed_by_row.clear()
        self.table.setRowCount(len(self._files))
        review_count = 0
        for row, media in enumerate(self._files):
            parsed = parse_filename(media.path.name) if media.kind == "Video" else None
            if parsed is not None:
                self._parsed_by_row[row] = parsed
            values = self._row_values(media, parsed, folder)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 7 and parsed is not None:
                    item.setToolTip(
                        "\n".join(parsed.warnings) if parsed.needs_review else "No parser warnings."
                    )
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
        self._update_search_button()

    def _update_search_button(self) -> None:
        rows = self.table.selectionModel().selectedRows() if self.table.rowCount() else []
        row = rows[0].row() if rows else -1
        parsed = self._parsed_by_row.get(row)
        enabled = (
            parsed is not None
            and parsed.media_type in {"movie", "tv"}
            and bool(parsed.title.strip())
            and self._search_worker is None
        )
        self.search_button.setEnabled(enabled)

    def _get_token(self) -> str | None:
        token = self._tmdb_token or get_tmdb_token()
        if token:
            return token
        self.configure_tmdb_token()
        return self._tmdb_token or get_tmdb_token()

    def search_selected_file(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        parsed = self._parsed_by_row.get(row)
        if parsed is None or parsed.media_type not in {"movie", "tv"}:
            return
        token = self._get_token()
        if not token:
            return

        worker = TMDbSearchWorker(token, parsed)
        self._search_worker = worker
        worker.signals.results.connect(
            lambda candidates, item=parsed: self._show_candidates(item, candidates)
        )
        worker.signals.error.connect(self._show_search_error)
        worker.signals.finished.connect(self._search_finished)
        self.search_button.setEnabled(False)
        self.status_label.setText(f"Searching TMDb for “{parsed.title}”…")
        QThreadPool.globalInstance().start(worker)

    def _show_candidates(
        self, parsed: ParsedFilename, candidates: list[MediaCandidate]
    ) -> None:
        if not candidates:
            self.status_label.setText("TMDb found no candidates. No files changed.")
            QMessageBox.information(self, "No matches", "TMDb returned no matching titles.")
            return
        dialog = CandidateDialog(candidates, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_candidate is not None:
            selected = dialog.selected_candidate
            rows = self.table.selectionModel().selectedRows()
            if rows:
                media = self._files[rows[0].row()]
                self._selected_matches[media.path] = selected
            self.status_label.setText(
                f"Selected TMDb match: {selected.title} ({selected.year or 'year unknown'}). "
                "This is a review choice only; no files changed."
            )
        else:
            self.status_label.setText(
                f"TMDb returned {len(candidates)} candidate(s). "
                "No match selected; no files changed."
            )

    def _show_search_error(self, message: str) -> None:
        self.status_label.setText("TMDb search failed. No files changed.")
        QMessageBox.warning(self, "TMDb search failed", message)

    def _search_finished(self) -> None:
        self._search_worker = None
        self._update_search_button()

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


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Renamerr")
    app.setOrganizationName("Renamerr")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
