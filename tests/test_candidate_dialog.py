from renamerr.main import CandidateDialog
from renamerr.metadata import MediaCandidate


def test_candidate_dialog_requires_an_explicit_selection(qtbot) -> None:
    candidate = MediaCandidate(
        provider="TMDb",
        provider_id=11,
        media_type="movie",
        title="Alfie",
        year=1966,
        overview="A young man lives in London.",
        match_score=100,
        match_reasons=("Title is an exact or near-exact match", "Year matches"),
    )
    dialog = CandidateDialog([candidate])
    qtbot.addWidget(dialog)

    assert dialog.list_widget.currentRow() == -1
    assert not dialog.use_button.isEnabled()
    assert dialog.selected_candidate is None

    dialog.list_widget.setCurrentRow(0)
    assert dialog.use_button.isEnabled()
    assert "Year matches" in dialog.details.text()

    dialog._accept_selected()
    assert dialog.selected_candidate == candidate
    assert dialog.result() == dialog.DialogCode.Accepted
