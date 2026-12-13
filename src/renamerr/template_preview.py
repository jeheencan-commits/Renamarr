"""Small GUI component for previewing a naming template."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QVBoxLayout, QWidget

from renamerr.naming.sanitize import sanitize_component
from renamerr.naming.style import DEFAULT_TEMPLATES, NamingStyle
from renamerr.naming.template import TemplateError, parse_template

SAMPLE_VALUES: dict[str, dict[str, object]] = {
    "movie": {"Title": "Snowpiercer", "Year": 2013},
    "episode": {
        "Series": "Ride or Die", "FirstAirYear": 2026, "SS": 1,
        "EE": 3, "EE2": 4, "EpisodeTitle": "Strangers on a Train",
        "AirDate": "2026-01-03",
    },
    "season": {"SS": 1, "SeasonYear": 2026},
    "series": {"Series": "Example Series", "FirstAirYear": 2020},
    "book": {
        "Author": "First Last", "Series": "Example Series", "NN": 1,
        "Title": "Example Book", "Subtitle": "", "Year": 2026,
    },
    "part": {"NN": 1, "Total": 12},
}


class TemplatePreviewWidget(QWidget):
    """Live preview using representative sample values; it never touches files."""

    def __init__(
        self,
        template_type: str = "movie",
        template: str | None = None,
        parent: QWidget | None = None,
        style: NamingStyle | None = None,
    ) -> None:
        super().__init__(parent)
        if template_type not in SAMPLE_VALUES:
            raise ValueError(f"Unknown template type: {template_type}")
        self.template_type = template_type
        self.style = style or NamingStyle.default()
        self.values = dict(SAMPLE_VALUES[template_type])
        if template is None:
            template = {
                "movie": DEFAULT_TEMPLATES["movie_file"],
                "episode": DEFAULT_TEMPLATES["episode_file"],
                "season": DEFAULT_TEMPLATES["season_folder"],
                "series": DEFAULT_TEMPLATES["series_folder"],
                "book": DEFAULT_TEMPLATES["book_folder"],
                "part": DEFAULT_TEMPLATES["chapter_file"],
            }[template_type]
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Template"))
        self.template_edit = QLineEdit(template)
        self.template_edit.setObjectName("templateInput")
        layout.addWidget(self.template_edit)
        layout.addWidget(QLabel("Preview"))
        self.preview_label = QLabel()
        self.preview_label.setObjectName("templatePreview")
        self.preview_label.setWordWrap(True)
        self.preview_label.setTextInteractionFlags(
            self.preview_label.textInteractionFlags()
            | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self.preview_label)
        self.template_edit.textChanged.connect(self.update_preview)
        self.update_preview()

    def update_preview(self) -> None:
        try:
            rendered = parse_template(
                self.template_edit.text(), self.template_type
            ).render(self.values)
            rendered = (
                sanitize_component(rendered, style=self.style) if rendered else ""
            )
        except (TemplateError, ValueError) as exc:
            self.preview_label.setText(f"Template error: {exc}")
            return
        self.preview_label.setText(rendered or "(empty preview)")
