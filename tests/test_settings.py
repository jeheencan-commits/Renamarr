"""Tests for validated and private user settings storage."""

import os
from pathlib import Path

import pytest

from renamerr.settings import (
    DATE_FORMAT,
    SettingsError,
    SettingsStore,
    default_settings,
    validate_settings,
)


def test_settings_store_returns_defaults_without_creating_a_file(tmp_path: Path) -> None:
    path = tmp_path / "config" / "settings.json"
    store = SettingsStore(path)

    values = store.load()

    assert values == default_settings()
    assert not path.exists()


def test_settings_store_round_trips_custom_values_and_uses_private_permissions(
    tmp_path: Path,
) -> None:
    path = tmp_path / "config" / "settings.json"
    store = SettingsStore(path)
    values = default_settings()
    values["season_year_enabled"] = False
    values["templates"]["movie_file"] = "{Title} - {Year}"

    saved = store.save(values)
    loaded = store.load()

    assert saved["templates"]["movie_file"] == "{Title} - {Year}"
    assert loaded == saved
    assert loaded["date_format"] == DATE_FORMAT
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600


def test_settings_reject_invalid_template_and_unknown_template_key() -> None:
    values = default_settings()
    values["templates"]["movie_file"] = "{Unknown}"

    with pytest.raises(SettingsError, match="Invalid movie_file template"):
        validate_settings(values)

    values = default_settings()
    values["templates"]["custom"] = "{Title}"

    with pytest.raises(SettingsError, match="Unknown naming template"):
        validate_settings(values)


def test_settings_reject_non_iso_date_format_and_unsafe_replacements() -> None:
    values = default_settings()
    values["date_format"] = "dd/mm/yyyy"
    with pytest.raises(SettingsError, match="yyyy-mm-dd"):
        validate_settings(values)

    values = default_settings()
    values["replacements"]["?"] = "/"
    with pytest.raises(SettingsError, match="cannot introduce an illegal"):
        validate_settings(values)


def test_settings_store_reports_malformed_json(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{broken", encoding="utf-8")

    with pytest.raises(SettingsError, match="Unable to read"):
        SettingsStore(path).load()


def test_settings_reject_invalid_first_run_flag() -> None:
    values = default_settings()
    values["first_run_completed"] = "yes"

    with pytest.raises(SettingsError, match="first-run setting"):
        validate_settings(values)
