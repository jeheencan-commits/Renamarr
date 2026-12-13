"""Graphical library audit, fix preview and episode completeness dialogs."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal
from PySide6.QtWidgets import (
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

from renamerr.audit import (
    FIXABLE_AUDIT_CODES,
    audit_video_library,
    build_audit_fix_plan,
)
from renamerr.messages import MESSAGES
from renamerr.models import FileNode, Finding, Plan
from renamerr.naming.style import NamingStyle
from renamerr.providers.tmdb import TMDbProvider
from renamerr.services.video import (
    SeasonCompleteness,
    VideoIdentity,
    build_completeness_report,
)


class AuditSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)
    finished = Signal()


class AuditWorker(QRunnable):
    """Run read-only audit checks and TMDb completeness lookups off the UI thread."""

    def __init__(
        self,
        nodes: list[FileNode],
        identities: dict[Path, VideoIdentity],
        *,
        season_year_enabled: bool,
        templates: dict[str, str],
        style: NamingStyle,
        token: str | None,
    ) -> None:
        super().__init__()
        self.nodes = nodes
        self.identities = identities
        self.season_year_enabled = season_year_enabled
        self.templates = templates
        self.style = style
        self.token = token
        self.signals = AuditSignals()

    def run(self) -> None:
        try:
            findings = list(audit_video_library(
                self.nodes,
                self.identities,
                season_year_enabled=self.season_year_enabled,
                templates=self.templates,
                style=self.style,
            ))
            reports: list[tuple[str, tuple[SeasonCompleteness, ...]]] = []
            shows: dict[tuple[str, int], str] = {}
            for identity in self.identities.values():
                if (
                    identity.media_type != "tv"
                    or not identity.series
                    or (identity.provider and identity.provider.casefold() != "tmdb")
                ):
                    continue
                if identity.provider_id is None:
                    continue
                try:
                    series_id = int(identity.provider_id)
                except (TypeError, ValueError):
                    continue
                shows[(identity.series.casefold(), series_id)] = identity.series

            if self.token and shows:
                with TMDbProvider(self.token) as provider:
                    for (series_key, series_id), series_name in shows.items():
                        try:
                            show = provider.get_show(series_id)
                            aired: dict[int, list[int]] = {}
                            for season_summary in show.seasons:
                                season = provider.get_season(
                                    series_id, season_summary.season_number
                                )
                                aired[season.season_number] = []
                                for episode in season.episodes:
                                    if not episode.air_date:
                                        continue
                                    try:
                                        aired_date = date.fromisoformat(episode.air_date[:10])
                                    except ValueError:
                                        continue
                                    if aired_date <= date.today():
                                        aired[season.season_number].append(
                                            episode.episode_number
                                        )
                            resolved: dict[int, list[int]] = defaultdict(list)
                            for identity in self.identities.values():
                                if (
                                    identity.media_type != "tv"
                                    or not identity.series
                                    or (
                                        identity.provider
                                        and identity.provider.casefold() != "tmdb"
                                    )
                                    or identity.series.casefold() != series_key
                                    or identity.provider_id is None
                                    or str(identity.provider_id) != str(series_id)
                                    or identity.season is None
                                    or identity.episode is None
                                ):
                                    continue
                                end = identity.episode_end or identity.episode
                                resolved[identity.season].extend(
                                    range(identity.episode, end + 1)
                                )
                            report = build_completeness_report(aired, resolved)
                            reports.append((series_name, report))
                            for season_report in report:
                                if not season_report.missing:
                                    continue
                                missing = ", ".join(
                                    f"E{number:02d}" for number in season_report.missing
                                )
                                findings.append(Finding(
                                    "AU003",
                                    "warning",
                                    None,
                                    f"{series_name}: "
                                    + MESSAGES["audit_au003_message"].format(
                                        season=season_report.season,
                                        missing=missing,
                                        present=len(season_report.present),
                                        aired=len(season_report.aired),
                                    ),
                                    MESSAGES["audit_au003_suggestion"],
                                ))
                        except Exception:
                            findings.append(Finding(
                                "AU003",
                                "warning",
                                None,
                                MESSAGES["audit_completeness_unavailable"].format(
                                    show=series_name
                                ),
                                MESSAGES["audit_completeness_suggestion"],
                            ))
            self.signals.completed.emit((tuple(findings), tuple(reports)))
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class CompletenessDialog(QDialog):
    """Show the aired-versus-present episode report for each confirmed show."""

    def __init__(
        self,
        reports: tuple[tuple[str, tuple[SeasonCompleteness, ...]], ...],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(MESSAGES["audit_completeness_title"])
        self.resize(760, 420)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            list(MESSAGES["audit_completeness_headers"])
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        for show, seasons in reports:
            for season in seasons:
                row = self.table.rowCount()
                self.table.insertRow(row)
                missing = (
                    ", ".join(f"E{number:02d}" for number in season.missing)
                    or MESSAGES["audit_none_missing"]
                )
                values = (
                    show,
                    f"Season {season.season:02d}",
                    str(len(season.aired)),
                    str(len(season.present)),
                    missing,
                )
                for column, value in enumerate(values):
                    self.table.setItem(row, column, QTableWidgetItem(value))
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class AuditFixPreviewDialog(QDialog):
    """Preview ordinary rename operations before returning a fix plan to the GUI."""

    def __init__(self, plan: Plan, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(MESSAGES["audit_fix_preview_title"])
        self.resize(760, 420)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([
            MESSAGES["audit_current_name"], MESSAGES["audit_proposed_name"]
        ])
        self.table.horizontalHeader().setStretchLastSection(True)
        for operation in plan.ops:
            if operation.src is None or operation.dst is None:
                continue
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(str(operation.src)))
            self.table.setItem(row, 1, QTableWidgetItem(str(operation.dst)))
        layout.addWidget(self.table)
        if plan.conflicts:
            layout.addWidget(QLabel("\n".join(item.message for item in plan.conflicts)))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Apply).setEnabled(
            bool(plan.ops) and not plan.conflicts
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class AuditDialog(QDialog):
    """Present AU findings and let users preview fixes through the normal planner."""

    fixRequested = Signal(object)

    def __init__(
        self,
        findings: tuple[Finding, ...],
        nodes: list[FileNode],
        identities: dict[Path, VideoIdentity],
        *,
        season_year_enabled: bool,
        templates: dict[str, str],
        style: NamingStyle,
        reports: tuple[tuple[str, tuple[SeasonCompleteness, ...]], ...] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(MESSAGES["audit_title"])
        self.resize(1080, 560)
        self.nodes = nodes
        self.identities = identities
        self.season_year_enabled = season_year_enabled
        self.templates = templates
        self.style = style
        self.reports = reports

        layout = QVBoxLayout(self)
        self.summary = QLabel(
            MESSAGES["audit_summary"].format(count=len(findings))
        )
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(list(MESSAGES["audit_headers"]))
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        for finding in findings:
            row = self.table.rowCount()
            self.table.insertRow(row)
            values = (
                finding.code,
                finding.severity.title(),
                str(finding.path) if finding.path else MESSAGES["audit_library_location"],
                finding.message,
                finding.suggestion or "",
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
            if finding.code in FIXABLE_AUDIT_CODES and finding.path is not None:
                button = QPushButton(MESSAGES["audit_preview_fix_button"])
                button.clicked.connect(
                    lambda _checked=False, current=finding: self._preview_fix(current)
                )
                self.table.setCellWidget(row, 5, button)

        controls = QHBoxLayout()
        self.completeness_button = QPushButton(MESSAGES["audit_completeness_button"])
        self.completeness_button.setEnabled(bool(reports))
        self.completeness_button.clicked.connect(self._show_completeness)
        controls.addWidget(self.completeness_button)
        controls.addStretch(1)
        close = QPushButton(MESSAGES["audit_close"])
        close.clicked.connect(self.accept)
        controls.addWidget(close)
        layout.addLayout(controls)

    def _show_completeness(self) -> None:
        CompletenessDialog(self.reports, self).exec()

    def _preview_fix(self, finding: Finding) -> None:
        plan = build_audit_fix_plan(
            finding,
            self.nodes,
            self.identities,
            season_year_enabled=self.season_year_enabled,
            templates=self.templates,
            style=self.style,
        )
        if plan.conflicts or not plan.ops:
            message = "\n".join(item.message for item in plan.conflicts)
            QMessageBox.information(
                self,
                MESSAGES["audit_no_safe_fix"],
                message or MESSAGES["audit_already_matches"],
            )
            return
        preview = AuditFixPreviewDialog(plan, self)
        if preview.exec() == QDialog.DialogCode.Accepted:
            self.fixRequested.emit(plan)
            self.accept()
