from pathlib import Path

from renamerr.database import Database
from renamerr.exec.executor import Executor
from renamerr.exec.journal import Journal
from renamerr.gui.library_organizer_dialog import LibraryOrganizerDialog
from renamerr.scanner import scan_tree
from renamerr.services.video import VideoIdentity
from renamerr.services.video_workflow import VideoWorkflowService
from renamerr.settings import default_settings


def test_library_organizer_previews_movie_and_preserves_extra_file_choice(tmp_path, qtbot):
    library = tmp_path / "Library"
    source_folder = tmp_path / "Inbox" / "Old Film"
    library.mkdir()
    source_folder.mkdir(parents=True)
    video = source_folder / "film.mkv"
    extra = source_folder / "film.nfo"
    video.write_bytes(b"video")
    extra.write_text("metadata")
    snapshots = scan_tree(tmp_path)

    database = Database(tmp_path / "renamerr.sqlite3")
    service = VideoWorkflowService(Executor(Journal(database)))
    dialog = LibraryOrganizerDialog(
        snapshots,
        {video: VideoIdentity("movie", "The Film", year=2020)},
        default_settings(),
        service,
    )
    qtbot.addWidget(dialog)
    dialog.library_root.setText(str(library))
    dialog._build_preview()

    assert dialog.extras.rowCount() == 1
    combo = dialog.extras.cellWidget(0, 2)
    combo.setCurrentIndex(combo.findData("move"))
    dialog._build_preview()

    assert dialog._tree_result is not None
    assert not dialog._tree_result.requires_review
    assert not dialog._tree_result.plan.conflicts
    assert any(operation.src == video for operation in dialog._tree_result.plan.ops)
    assert any(operation.src == extra for operation in dialog._tree_result.plan.ops)
    assert dialog.apply_button.isEnabled()
    dialog.close()
