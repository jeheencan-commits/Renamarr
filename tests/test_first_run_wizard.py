"""Tests for the first-run welcome and optional metadata setup wizard."""

from PySide6.QtWidgets import QLineEdit

from renamerr.gui.first_run_wizard import FirstRunWizard


def test_first_run_wizard_explains_safe_workflow_and_optional_token(qtbot) -> None:
    wizard = FirstRunWizard()
    qtbot.addWidget(wizard)

    assert len(wizard.pageIds()) == 2
    assert wizard.token is None
    assert wizard.token_edit.echoMode() == QLineEdit.EchoMode.Password
    wizard.token_edit.setText("example-token")
    assert wizard.token == "example-token"
    welcome_text = wizard.page(0).layout().itemAt(0).widget().text()
    assert "undone" in welcome_text.lower()
