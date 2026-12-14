from pathlib import Path

from renamerr.main import app_icon_path


def test_source_checkout_finds_packaged_logo() -> None:
    icon = app_icon_path()

    assert icon is not None
    assert icon.name == "renamerr.png"
    assert icon.is_file()
    assert icon.parent.name == "linux"
