"""Short graphical first-run guide for Renamerr."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWizard,
    QWizardPage,
)


class FirstRunWizard(QWizard):
    """Explain the safe workflow and optionally collect a TMDb access token."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Welcome to Renamerr")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setMinimumWidth(560)

        welcome = QWizardPage()
        welcome.setTitle("Welcome")
        welcome_layout = QVBoxLayout(welcome)
        welcome_text = QLabel(
            "Renamerr helps organize movie and TV filenames. It scans first, "
            "shows a proposed rename plan, and waits for your approval before "
            "changing anything. Existing files are never overwritten, and each "
            "completed batch can be undone."
        )
        welcome_text.setWordWrap(True)
        welcome_layout.addWidget(welcome_text)
        settings_text = QLabel(
            "You can change naming templates, filename character replacements, "
            "and the season-year option later in Settings."
        )
        settings_text.setWordWrap(True)
        welcome_layout.addWidget(settings_text)
        self.addPage(welcome)

        provider = QWizardPage()
        provider.setTitle("Metadata lookup (optional)")
        provider.setSubTitle(
            "A TMDb access token lets Renamerr verify movie and TV matches."
        )
        provider_layout = QVBoxLayout(provider)
        provider_layout.addWidget(
            QLabel(
                "You can skip this and add a token later from Settings. "
                "Renamerr saves the token in your operating system's credential "
                "store when available."
            )
        )
        self.token_edit = QLineEdit()
        self.token_edit.setObjectName("tmdbTokenInput")
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("Paste TMDb API Read Access Token (optional)")
        provider_layout.addWidget(self.token_edit)
        self.addPage(provider)

    @property
    def token(self) -> str | None:
        value = self.token_edit.text().strip()
        return value or None
