from renamerr.template_preview import TemplatePreviewWidget


def test_template_preview_widget_displays_sample_render(qtbot):
    widget = TemplatePreviewWidget()
    qtbot.addWidget(widget)
    assert widget.preview_label.text() == "Snowpiercer (2013)"
    widget.template_edit.setText("{Title} - {Year}")
    assert widget.preview_label.text() == "Snowpiercer - 2013"


def test_template_preview_widget_shows_validation_error(qtbot):
    widget = TemplatePreviewWidget()
    qtbot.addWidget(widget)
    widget.template_edit.setText("{Series}")
    assert widget.preview_label.text().startswith("Template error:")


def test_season_preview_uses_season_template(qtbot):
    widget = TemplatePreviewWidget("season")
    qtbot.addWidget(widget)
    assert widget.preview_label.text() == "Season 01 (2026)"
