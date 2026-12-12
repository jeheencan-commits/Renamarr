"""Operating-system-aware paths for Renamerr user data."""

from pathlib import Path

from platformdirs import user_config_path, user_data_path

APP_NAME = "Renamerr"


def config_dir() -> Path:
    """Return the platform-appropriate per-user configuration directory."""
    path = user_config_path(APP_NAME, appauthor=False)
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    """Return the platform-appropriate per-user data directory."""
    path = user_data_path(APP_NAME, appauthor=False)
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_file() -> Path:
    """Return the settings JSON path."""
    return config_dir() / "settings.json"


def database_file() -> Path:
    """Return the application database path."""
    return data_dir() / "renamerr.sqlite3"
