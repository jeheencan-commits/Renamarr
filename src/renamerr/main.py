"""Renamerr desktop application entry point."""

from __future__ import annotations

import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QAction, QIcon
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
from renamerr.credentials import (
    get_hardcover_token,
    get_tmdb_token,
    save_hardcover_token,
    save_tmdb_token,
)
from renamerr.gui.first_run_wizard import FirstRunWizard
from renamerr.match.corrections import CorrectionStore
from renamerr.match.episode import resolve_episode
from renamerr.messages import MESSAGES
from renamerr.metadata import (
    EpisodeDetails,
    EpisodeGroup,
    MediaCandidate,
    MovieDetails,
    SeasonDetails,
    SeasonInfo,
)
from renamerr.models import Confidence, Kind, ParsedName
from renamerr.naming.dates import display_date
from renamerr.parser import ParsedFilename, parse_filename
from renamerr.providers.tmdb import TMDbProvider
from renamerr.scanner import MediaFile, scan_folder
from renamerr.services.video import VideoIdentity
from renamerr.settings import SettingsError, SettingsStore, default_settings
from renamerr.template_preview import TemplatePreviewWidget


def _normalise_episode_title(value: str) -> str:
    """Normalise punctuation and whitespace for episode-title comparison."""
    return " ".join(
        "".join(char.lower() if char.isalnum() else " " for char in value).split()
    )


class SearchSignals(QObject):
    """Signals emitted by a background metadata search."""

    results = Signal(object)
    error = Signal(str)
    finished = Signal()


class TMDbSearchWorker(QRunnable):
    """Run a TMDb search away from the GUI thread."""

    def __init__(
        self, token: str, parsed: ParsedFilename, query_title: str | None = None
    ) -> None:
        super().__init__()
        self.token = token
        self.parsed = parsed
        self.query_title = query_title or parsed.title
        self.signals = SearchSignals()

    def run(self) -> None:
        try:
            with TMDbProvider(self.token) as provider:
                candidates = provider.search(
                    self.parsed.media_type, self.query_title, self.parsed.year
                )
            self.signals.results.emit(candidates)
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class TMDbMovieWorker(QRunnable):
    """Fetch full details for a user-selected movie in the background."""

    def __init__(self, token: str, candidate: MediaCandidate) -> None:
        super().__init__()
        self.token = token
        self.candidate = candidate
        self.signals = SearchSignals()

    def run(self) -> None:
        try:
            with TMDbProvider(self.token) as provider:
                details = provider.get_movie(int(self.candidate.provider_id))
            self.signals.results.emit(details)
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class TMDbSeasonsWorker(QRunnable):
    """Load available seasons after the user has selected a TV series."""

    def __init__(self, token: str, candidate: MediaCandidate) -> None:
        super().__init__()
        self.token = token
        self.candidate = candidate
        self.signals = SearchSignals()

    def run(self) -> None:
        try:
            with TMDbProvider(self.token) as provider:
                seasons = provider.get_seasons(int(self.candidate.provider_id))
            self.signals.results.emit(seasons)
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class TMDbAnimeMappingWorker(QRunnable):
    """Load TMDb seasons and Absolute ordering groups for an anime candidate."""

    def __init__(self, token: str, candidate: MediaCandidate) -> None:
        super().__init__()
        self.token = token
        self.candidate = candidate
        self.signals = SearchSignals()

    def run(self) -> None:
        try:
            with TMDbProvider(self.token) as provider:
                summaries = provider.get_seasons(int(self.candidate.provider_id))
                seasons = [
                    provider.get_season(int(self.candidate.provider_id), item.season_number)
                    for item in summaries
                ]
                groups = provider.get_absolute_episode_groups(int(self.candidate.provider_id))
            self.signals.results.emit((seasons, groups))
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()

class TMDbEpisodeWorker(QRunnable):
    """Fetch an exact episode in the background after the series is selected."""

    def __init__(
        self, token: str, candidate: MediaCandidate, parsed: ParsedFilename
    ) -> None:
        super().__init__()
        self.token = token
        self.candidate = candidate
        self.parsed = parsed
        self.signals = SearchSignals()

    def run(self) -> None:
        try:
            with TMDbProvider(self.token) as provider:
                details = provider.get_episode(
                    int(self.candidate.provider_id),
                    int(self.parsed.season),
                    int(self.parsed.episode),
                )
            self.signals.results.emit(details)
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
            remembered = (
                " — Remembered choice"
                if "Remembered choice." in candidate.match_reasons
                else ""
            )
            self.list_widget.addItem(
                f"{candidate.title} ({year}) — "
                f"{candidate.match_score}% title/year score{remembered}"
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
        self._confirmed_video_identities: dict[Path, VideoIdentity] = {}
        self._correction_store: CorrectionStore | None = None
        self._tmdb_token: str | None = None
        self._hardcover_token: str | None = get_hardcover_token()
        self._search_worker: TMDbSearchWorker | None = None
        self._episode_worker: TMDbEpisodeWorker | None = None
        self._anime_mapping_worker: TMDbAnimeMappingWorker | None = None
        self._season_worker: TMDbSeasonsWorker | None = None
        self._movie_worker: TMDbMovieWorker | None = None

        settings_menu = self.menuBar().addMenu("Settings")
        self.settings_menu = settings_menu
        token_action = QAction("TMDb access token…", self)
        token_action.triggered.connect(self.configure_tmdb_token)
        settings_menu.addAction(token_action)
        hardcover_action = QAction(MESSAGES["hardcover_token_action"], self)
        hardcover_action.triggered.connect(self.configure_hardcover_token)
        settings_menu.addAction(hardcover_action)

        tools_menu = self.menuBar().addMenu("Tools")
        preview_action = QAction("Naming template preview…", self)
        preview_action.triggered.connect(self.show_template_preview)
        tools_menu.addAction(preview_action)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        self.intro_label = QLabel(
            "Choose a media folder to inspect its contents, review filename guesses, "
            "and search TMDb for possible matches. This version is read-only: it will "
            "not rename or move anything."
        )
        self.intro_label.setWordWrap(True)
        layout.addWidget(self.intro_label)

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
        self.search_again_button = QPushButton("Search again…")
        self.search_again_button.setEnabled(False)
        self.search_again_button.clicked.connect(self.search_again_selected_file)
        controls.addWidget(self.folder_label, 1)
        controls.addWidget(self.choose_button)
        controls.addWidget(self.scan_button)
        controls.addWidget(self.search_button)
        controls.addWidget(self.search_again_button)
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

    def show_template_preview(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Naming template preview")
        dialog_layout = QVBoxLayout(dialog)
        dialog_layout.addWidget(TemplatePreviewWidget(parent=dialog))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        dialog_layout.addWidget(buttons)
        dialog.exec()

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
                MESSAGES["hardcover_token_session_title"],
                MESSAGES["hardcover_token_session"],
            )

    def configure_hardcover_token(self) -> None:
        token, accepted = QInputDialog.getText(
            self,
            MESSAGES["hardcover_token_title"],
            MESSAGES["hardcover_token_prompt"],
            QLineEdit.EchoMode.Password,
        )
        if not accepted or not token.strip():
            return
        token = token.strip()
        if save_hardcover_token(token):
            self._hardcover_token = None
            QMessageBox.information(
                self, MESSAGES["hardcover_token_saved_title"],
                MESSAGES["hardcover_token_saved"],
            )
        else:
            self._hardcover_token = token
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
            and self._movie_worker is None
        )
        self.search_button.setEnabled(enabled)
        self.search_again_button.setEnabled(enabled)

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
        self._start_tmdb_search(parsed, parsed.title)

    def search_again_selected_file(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        parsed = self._parsed_by_row.get(rows[0].row())
        if parsed is None or parsed.media_type not in {"movie", "tv"}:
            return
        query, accepted = QInputDialog.getText(
            self,
            "Search TMDb again",
            "Enter a different title to search for:",
            QLineEdit.EchoMode.Normal,
            parsed.title,
        )
        if accepted and query.strip():
            self._start_tmdb_search(parsed, query.strip())

    def _start_tmdb_search(self, parsed: ParsedFilename, query_title: str) -> None:
        token = self._get_token()
        if not token:
            return
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        media_path = self._files[rows[0].row()].path
        worker = TMDbSearchWorker(token, parsed, query_title)
        self._search_worker = worker
        worker.signals.results.connect(
            lambda candidates, item=parsed, source=media_path:
                self._show_candidates(item, candidates, source)
        )
        worker.signals.error.connect(self._show_search_error)
        worker.signals.finished.connect(self._search_finished)
        self.search_button.setEnabled(False)
        self.search_again_button.setEnabled(False)
        self.status_label.setText(f"Searching TMDb for “{query_title}”…")
        QThreadPool.globalInstance().start(worker)

    def _get_correction_store(self) -> CorrectionStore:
        if self._correction_store is None:
            self._correction_store = CorrectionStore()
        return self._correction_store

    def _show_candidates(
        self,
        parsed: ParsedFilename,
        candidates: list[MediaCandidate],
        media_path: Path,
    ) -> None:
        if not candidates:
            self.status_label.setText("TMDb found no candidates. No files changed.")
            QMessageBox.information(self, "No matches", "TMDb returned no matching titles.")
            return
        correction_kind = "movie" if parsed.media_type == "movie" else "episode"
        try:
            candidates, _ = self._get_correction_store().prioritize(
                candidates, correction_kind, parsed.title, parsed.year
            )
        except Exception as exc:
            self.status_label.setText(
                "Could not load saved metadata corrections. No files changed."
            )
            QMessageBox.warning(self, "Saved corrections", str(exc))
        dialog = CandidateDialog(candidates, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_candidate is not None:
            selected = dialog.selected_candidate
            self._selected_matches[media_path] = selected
            try:
                self._get_correction_store().save(
                    correction_kind, parsed.title, parsed.year,
                    selected.provider, selected.provider_id
                )
            except Exception as exc:
                QMessageBox.warning(
                    self, "Correction not saved",
                    f"The match was selected for this session, but its correction "
                    f"could not be saved: {exc}",
                )
            self.status_label.setText(
                f"Selected TMDb match: {selected.title} ({selected.year or 'year unknown'}). "
                "This is a review choice only; no files changed."
            )
            self._confirmed_video_identities.pop(media_path, None)
            if selected.media_type == "tv":
                self._verify_selected_episode(parsed, selected, media_path)
            elif selected.media_type == "movie":
                self._verify_selected_movie(parsed, selected, media_path)
        else:
            self.status_label.setText(
                f"TMDb returned {len(candidates)} candidate(s). "
                "No match selected; no files changed."
            )

    def _verify_selected_movie(
        self, parsed: ParsedFilename, candidate: MediaCandidate, media_path: Path
    ) -> None:
        token = self._tmdb_token or get_tmdb_token()
        if not token:
            self.status_label.setText(
                "Movie selected, but the TMDb token is unavailable for verification."
            )
            return
        worker = TMDbMovieWorker(token, candidate)
        self._movie_worker = worker
        worker.signals.results.connect(
            lambda details, source=parsed, path=media_path:
                self._show_movie_details(source, details, path)
        )
        worker.signals.error.connect(self._show_movie_error)
        worker.signals.finished.connect(self._movie_finished)
        self.status_label.setText(f"Verifying {candidate.title} on TMDb…")
        self.search_button.setEnabled(False)
        QThreadPool.globalInstance().start(worker)

    def _show_movie_details(
        self, parsed: ParsedFilename, details: MovieDetails,
        media_path: Path | None = None,
    ) -> None:
        issues: list[str] = []
        if _normalise_episode_title(parsed.title) != _normalise_episode_title(
            details.title
        ):
            issues.append(
                f"Filename title '{parsed.title}' differs from TMDb title "
                f"'{details.title}'."
            )

        release_year: int | None = None
        if details.release_date:
            try:
                release_year = date.fromisoformat(details.release_date[:10]).year
            except ValueError:
                issues.append("TMDb supplied an unreadable movie release date.")
        if release_year is None:
            issues.append("TMDb did not supply a usable movie release year.")
        elif parsed.year is not None and parsed.year != release_year:
            issues.append(
                f"Filename year {parsed.year} differs from TMDb release year "
                f"{release_year}."
            )

        for issue in issues:
            self._mark_file_for_review(parsed, issue, media_path)

        title_result = (
            "The detected movie title matches TMDb."
            if not any("differs from TMDb title" in issue for issue in issues)
            else "REVIEW REQUIRED: The filename title differs from the TMDb title."
        )
        year_result = (
            f"TMDb release year: {release_year}."
            if release_year is not None
            else "REVIEW REQUIRED: TMDb release year is unavailable or unreadable."
        )
        if any("differs from TMDb release year" in issue for issue in issues):
            year_result = (
                f"REVIEW REQUIRED: Filename year {parsed.year} differs from "
                f"TMDb release year {release_year}."
            )

        QMessageBox.information(
            self,
            "Movie found on TMDb",
            f"TMDb movie: {details.title}\n"
            f"Filename title: {parsed.title}\n"
            f"Filename year: {parsed.year or 'Not detected'}\n"
            f"{year_result}\n\n{title_result}\n\n"
            f"{details.overview or 'No movie overview supplied.'}\n\n"
            "Review only; no files were changed.",
        )
        row = next(
            (
                index for index, media in enumerate(self._files)
                if media.path == media_path
            ),
            None,
        ) if media_path is not None else next(
            (
                index for index, item in self._parsed_by_row.items()
                if item.original == parsed.original
            ),
            None,
        )
        current = self._parsed_by_row.get(row, parsed) if row is not None else parsed
        review_state = "Review required" if current.needs_review else "No unresolved warnings"
        self.status_label.setText(
            f"TMDb movie details retrieved for {details.title} ({release_year or 'year unknown'}). "
            f"{review_state}; no files changed."
        )
        if media_path is not None:
            if not issues and release_year is not None and not current.needs_review:
                self._confirmed_video_identities[media_path] = VideoIdentity(
                    "movie", details.title, year=release_year
                )
            else:
                self._confirmed_video_identities.pop(media_path, None)
            self._identity_updated(media_path)

    def _show_movie_error(self, message: str) -> None:
        self.status_label.setText(
            "Movie selected, but TMDb could not verify its details. No files changed."
        )
        QMessageBox.warning(self, "Movie verification", message)

    def _movie_finished(self) -> None:
        self._movie_worker = None
        self._update_search_button()

    def _verify_selected_episode(
        self, parsed: ParsedFilename, candidate: MediaCandidate, media_path: Path
    ) -> None:
        if parsed.absolute is not None:
            token = self._tmdb_token or get_tmdb_token()
            if not token:
                self.status_label.setText(
                    "Anime selected, but the TMDb token is unavailable for episode mapping."
                )
                return
            self._load_anime_mapping(token, candidate, parsed, media_path)
            return
        if parsed.episode is None or parsed.episode_end is not None:
            self.status_label.setText(
                "Series selected. Episode verification needs a single, "
                "unambiguous episode number; no files changed."
            )
            return
        token = self._tmdb_token or get_tmdb_token()
        if not token:
            self.status_label.setText(
                "Series selected, but the TMDb token is unavailable for episode verification."
            )
            return
        if parsed.season is None:
            self._load_seasons(token, candidate, parsed, media_path)
            return
        self._start_episode_verification(token, candidate, parsed, parsed.season, media_path)

    def _load_anime_mapping(
        self, token: str, candidate: MediaCandidate,
        parsed: ParsedFilename, media_path: Path,
    ) -> None:
        worker = TMDbAnimeMappingWorker(token, candidate)
        self._anime_mapping_worker = worker
        worker.signals.results.connect(
            lambda result, source=parsed, match=candidate, access=token, path=media_path:
                self._resolve_anime_mapping(source, match, access, result, path)
        )
        worker.signals.error.connect(self._show_episode_error)
        worker.signals.finished.connect(self._anime_mapping_finished)
        self.status_label.setText(
            f"Loading TMDb anime episode order for {candidate.title}…"
        )
        QThreadPool.globalInstance().start(worker)

    def _resolve_anime_mapping(
        self, parsed: ParsedFilename, candidate: MediaCandidate, token: str,
        result: tuple[list[SeasonInfo], list[EpisodeGroup]], media_path: Path,
    ) -> None:
        seasons, groups = result
        normalized = ParsedName(
            kind=Kind.EPISODE, title=parsed.title, series=parsed.title,
            absolute=parsed.absolute, episode_title=parsed.episode_title,
            original=parsed.original,
        )
        resolution = resolve_episode(
            normalized, seasons, episode_groups=groups, source_path=media_path
        )
        fallback_reason = next(
            (
                reason for reason in resolution.reasons
                if reason.startswith(
                    "No TMDb Absolute episode group was available;"
                )
            ),
            None,
        )
        if resolution.selected is not None and fallback_reason:
            season_number = resolution.selected.season_number
            episode_number = resolution.selected.episodes[0].episode_number
            answer = QMessageBox.question(
                self,
                "Confirm provisional anime mapping",
                "TMDb has no Absolute episode group for this series. "
                "Counting episodes across regular seasons suggests "
                f"S{season_number:02d}E{episode_number:02d}. "
                "This is a provisional mapping and may not match this release. "
                "Use it anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.status_label.setText(
                    "Provisional anime mapping was not confirmed. "
                    "The file remains in review; no files changed."
                )
                return
            resolution = replace(
                resolution,
                confidence=Confidence.GREEN,
                reasons=resolution.reasons
                + ("The user explicitly confirmed the provisional episode mapping.",),
            )

        if resolution.selected is None and resolution.candidates:
            # Offer only Absolute groups that actually contain this absolute
            # episode number. A group with fewer episodes cannot be a valid
            # mapping choice for this file.
            groups_by_id: dict[str, list[EpisodeGroup]] = {}
            for group in groups:
                if group.group_type == 2:
                    groups_by_id.setdefault(group.group_id, []).append(group)
            group_labels: dict[str, str] = {}
            for group_id, parts in groups_by_id.items():
                ordered_episodes = [
                    episode
                    for part in sorted(parts, key=lambda item: item.order)
                    for episode in part.episodes
                ]
                if (
                    parsed.absolute is not None
                    and 1 <= parsed.absolute <= len(ordered_episodes)
                ):
                    group_labels[group_id] = parts[0].name
            choices = [
                f"{name} ({group_id})" for group_id, name in group_labels.items()
            ]
            if choices:
                selected_label, accepted = QInputDialog.getItem(
                    self, "Choose anime episode order",
                    "TMDb lists more than one Absolute episode order. Choose the order "
                    "that matches this release group:", choices, 0, False,
                )
                if accepted:
                    selected_group = next((
                        group_id for group_id, name in group_labels.items()
                        if selected_label == f"{name} ({group_id})"
                    ), None)
                    if selected_group is not None:
                        resolution = resolve_episode(
                            normalized, seasons, episode_groups=groups,
                            selected_episode_group=selected_group, source_path=media_path,
                        )
        if (
            resolution.confidence != Confidence.GREEN
            or resolution.selected is None
            or not resolution.selected.episodes
        ):
            reason = " ".join(resolution.reasons)
            self.status_label.setText(
                f"Anime episode mapping needs review: {reason} No files changed."
            )
            QMessageBox.warning(
                self, "Anime episode mapping",
                reason or "TMDb could not map this absolute episode number.",
            )
            return
        selected = resolution.selected
        episode = selected.episodes[0]
        remaining_warnings = tuple(
            warning for warning in parsed.warnings
            if not warning.startswith(
                "Absolute episode number requires a season/episode mapping"
            )
        )
        resolved = replace(
            parsed,
            season=selected.season_number,
            episode=episode.episode_number,
            warnings=remaining_warnings,
            needs_review=bool(remaining_warnings),
        )
        row = next(
            (index for index, media in enumerate(self._files) if media.path == media_path),
            None,
        )
        if row is not None and row < self.table.rowCount():
            self._parsed_by_row[row] = resolved
            self.table.item(row, 5).setText(
                f"S{selected.season_number:02d}E{episode.episode_number:02d}"
            )
            self.table.item(row, 7).setText("Review" if resolved.needs_review else "OK")
            self.table.item(row, 7).setToolTip(
                "\\n".join(resolved.warnings)
                if resolved.warnings else
                "The absolute episode number was mapped to this season and "
                "episode; details are being verified."
            )
        self.status_label.setText(
            f"Absolute episode {parsed.absolute} maps to "
            f"S{selected.season_number:02d}E{episode.episode_number:02d}; "
            "verifying the episode details on TMDb…"
        )
        self._start_episode_verification(
            token, candidate, resolved, selected.season_number, media_path
        )

    def _anime_mapping_finished(self) -> None:
        self._anime_mapping_worker = None

    def _load_seasons(
        self,
        token: str,
        candidate: MediaCandidate,
        parsed: ParsedFilename,
        media_path: Path,
    ) -> None:
        worker = TMDbSeasonsWorker(token, candidate)
        self._season_worker = worker
        worker.signals.results.connect(
            lambda seasons, source=parsed, match=candidate, access=token, path=media_path:
                self._choose_season(source, match, access, seasons, path)
        )
        worker.signals.error.connect(self._show_episode_error)
        worker.signals.finished.connect(self._season_finished)
        self.status_label.setText(
            f"Loading available seasons for {candidate.title} from TMDb…"
        )
        QThreadPool.globalInstance().start(worker)

    def _choose_season(
        self,
        parsed: ParsedFilename,
        candidate: MediaCandidate,
        token: str,
        seasons: list[SeasonDetails],
        media_path: Path,
    ) -> None:
        if not seasons:
            self.status_label.setText(
                "No seasons were returned by TMDb. No season was assumed; no files changed."
            )
            QMessageBox.information(
                self, "No seasons found", "TMDb did not return any seasons for this series."
            )
            return

        labels: list[str] = []
        by_label: dict[str, SeasonDetails] = {}
        for season in seasons:
            year = season.air_date[:4] if season.air_date else "year unknown"
            label = (
                f"Season {season.season_number:02d} — {season.name} "
                f"({year}; {season.episode_count} episodes)"
            )
            labels.append(label)
            by_label[label] = season

        selected_label, accepted = QInputDialog.getItem(
            self,
            "Resolve missing season",
            f"{candidate.title}: this filename has episode E{parsed.episode:02d} "
            "but no season number. Select the correct season; Renamerr will not "
            "guess one.",
            labels,
            0,
            False,
        )
        if not accepted or selected_label not in by_label:
            self.status_label.setText(
                "Season not resolved. Episode verification was cancelled; no files changed."
            )
            return

        season_number = by_label[selected_label].season_number
        resolved = replace(
            parsed,
            season=season_number,
            warnings=tuple(
                warning for warning in parsed.warnings
                if not warning.startswith("Season is missing")
            ),
        )
        resolved = replace(resolved, needs_review=bool(resolved.warnings))
        row = next(
            (index for index, media in enumerate(self._files) if media.path == media_path),
            None,
        )
        if row is not None and row < self.table.rowCount():
            self._parsed_by_row[row] = resolved
            season_text = f"S{season_number:02d}E{resolved.episode:02d}"
            if resolved.episode_end is not None:
                season_text += f"-E{resolved.episode_end:02d}"
            self.table.item(row, 5).setText(season_text)
            self.table.item(row, 7).setText("Review" if resolved.needs_review else "OK")
            self.table.item(row, 7).setToolTip(
                "\n".join(resolved.warnings) if resolved.warnings else
                "Season selected by the user; episode identity still requires review."
            )

        self.status_label.setText(
            f"Season {season_number:02d} selected for {candidate.title}. "
            "Checking the episode; no files changed."
        )
        self._start_episode_verification(token, candidate, resolved, season_number, media_path)

    def _start_episode_verification(
        self,
        token: str,
        candidate: MediaCandidate,
        parsed: ParsedFilename,
        season_number: int,
        media_path: Path,
    ) -> None:
        resolved = replace(parsed, season=season_number)
        worker = TMDbEpisodeWorker(token, candidate, resolved)
        self._episode_worker = worker
        worker.signals.results.connect(
            lambda details, source=resolved, match=candidate, path=media_path:
                self._show_episode_details(source, details, match, path)
        )
        worker.signals.error.connect(self._show_episode_error)
        worker.signals.finished.connect(self._episode_finished)
        self.status_label.setText(
            f"Checking {candidate.title} S{season_number:02d}E{resolved.episode:02d} on TMDb…"
        )
        QThreadPool.globalInstance().start(worker)

    def _season_finished(self) -> None:
        self._season_worker = None

    def _show_episode_details(
        self, parsed: ParsedFilename, details: EpisodeDetails,
        candidate: MediaCandidate | None = None,
        media_path: Path | None = None,
    ) -> None:
        parsed_title = parsed.episode_title or "No episode title detected"
        filename_title = parsed.episode_title
        metadata_title = details.name.strip()
        if not filename_title:
            title_comparison = (
                "REVIEW REQUIRED: The filename contains no episode title to compare "
                "with TMDb."
            )
            title_issue = "Filename episode title is missing."
        elif not metadata_title:
            title_comparison = (
                "REVIEW REQUIRED: TMDb did not supply an episode title, so the "
                "filename title cannot be compared."
            )
            title_issue = "TMDb episode title is unavailable; comparison is unresolved."
        else:
            if _normalise_episode_title(filename_title) == _normalise_episode_title(
                metadata_title
            ):
                title_comparison = "The detected episode title matches TMDb."
                title_issue = ""
            else:
                title_comparison = (
                    "REVIEW REQUIRED: The filename episode title differs from "
                    "the TMDb title. Renamerr will not choose which title is correct."
                )
                title_issue = (
                    f"Filename title '{filename_title}' differs from TMDb title "
                    f"'{metadata_title}'."
                )
        if title_issue:
            self._mark_file_for_review(parsed, title_issue, media_path)
        numeric_issue = ""
        if parsed.episode != details.episode_number:
            numeric_issue = "TMDb episode number does not match the filename episode number."
        elif parsed.season is not None and parsed.season != details.season_number:
            numeric_issue = "TMDb season number does not match the filename season number."
        if numeric_issue:
            self._mark_file_for_review(parsed, numeric_issue, media_path)
        air_date = "Not supplied"
        if details.air_date:
            try:
                air_date = display_date(details.air_date)
            except ValueError:
                air_date = "Invalid date supplied"
                self._mark_file_for_review(
                    parsed, "TMDb supplied an unreadable episode air date.", media_path
                )
        date_check = ""
        date_issue = ""
        if parsed.date_token:
            if details.air_date:
                try:
                    metadata_date = date.fromisoformat(details.air_date[:10])
                except ValueError:
                    date_check = (
                        f"Filename date token: {parsed.date_token} "
                        "(TMDb supplied an unreadable air date; unresolved)."
                    )
                    date_issue = "Date-like filename token could not be validated against TMDb."
                else:
                    matches_air_date = parsed.date_token in {
                        metadata_date.strftime("%y%m%d"),
                        metadata_date.strftime("%d%m%y"),
                        metadata_date.strftime("%Y%m%d"),
                        metadata_date.strftime("%Y.%m.%d"),
                        metadata_date.strftime("%Y-%m-%d"),
                    }
                    verdict = "matches" if matches_air_date else "CONFLICTS with"
                    date_check = (
                        f"Filename date token: {parsed.date_token}; it {verdict} "
                        f"TMDb air date {metadata_date.isoformat()}."
                    )
                    if matches_air_date:
                        self._resolve_review_warning(
                            parsed,
                            "Date-like numeric token follows the episode number",
                            media_path,
                        )
                    else:
                        date_issue = (
                            f"Filename date token {parsed.date_token} conflicts with "
                            f"TMDb air date {metadata_date.isoformat()}."
                        )
            else:
                date_check = (
                    f"Filename date token: {parsed.date_token}; TMDb has no air date "
                    "to validate it against."
                )
                date_issue = (
                    "Date-like filename token remains unresolved; "
                    "TMDb supplied no air date."
                )
        if date_issue:
            self._mark_file_for_review(parsed, date_issue, media_path)
        numeric_check = (
            f"Unresolved numeric suffix: .{parsed.numeric_suffix}. "
            "Renamerr has not assigned it a meaning."
            if parsed.numeric_suffix
            else ""
        )
        review_details = "\n".join(
            item for item in (date_check, numeric_check, numeric_issue) if item
        )
        overview = details.overview or "No episode overview supplied."
        QMessageBox.information(
            self,
            "Episode found on TMDb",
            f"TMDb confirms S{details.season_number:02d}E{details.episode_number:02d}.\n\n"
            f"Detected filename title: {parsed_title}\n"
            f"TMDb episode title: {details.name}\n"
            f"Air date: {air_date}\n\n{title_comparison}\n"
            f"{review_details}\n\n{overview}\n\nNo files were changed.",
        )
        self.status_label.setText(
            f"TMDb confirms {details.name} "
            f"(S{details.season_number:02d}E{details.episode_number:02d}). "
            "Review only; no files changed."
        )
        if media_path is not None and candidate is not None:
            row = next(
                (index for index, media in enumerate(self._files) if media.path == media_path),
                None,
            )
            current = self._parsed_by_row.get(row, parsed) if row is not None else parsed
            season_year = None
            if details.episode_number == 1 and details.air_date:
                try:
                    season_year = date.fromisoformat(details.air_date[:10]).year
                except ValueError:
                    season_year = None
            if (
                not current.needs_review and not title_issue and not date_issue
                and not numeric_issue
                and details.name.strip()
            ):
                self._confirmed_video_identities[media_path] = VideoIdentity(
                    "tv",
                    candidate.title,
                    series=candidate.title,
                    first_air_year=candidate.year,
                    season=details.season_number,
                    episode=details.episode_number,
                    episode_title=details.name.strip(),
                    air_date=details.air_date,
                    season_year=season_year,
                    provider=candidate.provider,
                    provider_id=candidate.provider_id,
                )
            else:
                self._confirmed_video_identities.pop(media_path, None)
            self._identity_updated(media_path)

    def _mark_file_for_review(
        self, parsed: ParsedFilename, warning: str,
        media_path: Path | None = None,
    ) -> None:
        """Keep episode-title uncertainty visible in the corresponding file row."""
        for row, media in enumerate(self._files):
            matches = (
                media.path == media_path
                if media_path is not None
                else media.path.name == parsed.original
            )
            if matches:
                current = self._parsed_by_row.get(row, parsed)
                warnings = current.warnings
                if warning not in warnings:
                    warnings += (warning,)
                updated = replace(current, needs_review=True, warnings=warnings)
                self._parsed_by_row[row] = updated
                review_item = self.table.item(row, 7)
                if review_item is not None:
                    review_item.setText("Review")
                    review_item.setToolTip("\n".join(updated.warnings))
                break

    def _resolve_review_warning(
        self, parsed: ParsedFilename, warning_prefix: str,
        media_path: Path | None = None,
    ) -> None:
        """Remove a parser warning only after metadata has resolved it."""
        for row, media in enumerate(self._files):
            matches = (
                media.path == media_path
                if media_path is not None
                else media.path.name == parsed.original
            )
            if matches:
                current = self._parsed_by_row.get(row, parsed)
                updated = replace(
                    current,
                    warnings=tuple(
                        warning
                        for warning in current.warnings
                        if not warning.startswith(warning_prefix)
                    ),
                )
                updated = replace(updated, needs_review=bool(updated.warnings))
                self._parsed_by_row[row] = updated
                review_item = self.table.item(row, 7)
                if review_item is not None:
                    review_item.setText("Review" if updated.needs_review else "OK")
                    review_item.setToolTip(
                        "\n".join(updated.warnings)
                        if updated.warnings
                        else "Metadata validated the date token against the episode air date."
                    )
                break

    def _identity_updated(self, media_path: Path) -> None:
        refresh = getattr(self, "_refresh_review_model", None)
        if callable(refresh):
            refresh()

    def _show_episode_error(self, message: str) -> None:
        self.status_label.setText(
            "Series selected, but TMDb could not verify the episode. No files changed."
        )
        QMessageBox.warning(self, "Episode verification", message)

    def _episode_finished(self) -> None:
        self._episode_worker = None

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


def app_icon_path() -> Path | None:
    """Find the bundled icon, with a source-checkout fallback for developers."""
    candidates = (
        Path(sys.argv[0]).resolve().parent / "renamerr.png",
        Path(__file__).resolve().parents[2] / "packaging" / "linux" / "renamerr.png",
    )
    return next((path for path in candidates if path.is_file()), None)


def main() -> int:
    app = QApplication(sys.argv)
    icon_path = app_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))
    app.setApplicationName("Renamerr")
    app.setOrganizationName("Renamerr")
    store = SettingsStore()
    try:
        settings = store.load()
    except SettingsError as exc:
        settings = default_settings()
        QMessageBox.warning(None, "Settings could not be loaded", str(exc))

    session_token = None
    if not settings["first_run_completed"]:
        wizard = FirstRunWizard()
        if wizard.exec() == QDialog.DialogCode.Accepted:
            settings["first_run_completed"] = True
            try:
                store.save(settings)
            except SettingsError as exc:
                QMessageBox.warning(None, "Settings could not be saved", str(exc))
            if wizard.token and not save_tmdb_token(wizard.token):
                session_token = wizard.token

    from renamerr.gui.main_window import WorkflowMainWindow

    window = WorkflowMainWindow()
    if session_token:
        window._tmdb_token = session_token
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
