"""Secure storage for external metadata-provider credentials."""
from __future__ import annotations

import keyring

SERVICE_NAME = "Renamerr"
TMDB_USERNAME = "tmdb-access-token"


def get_tmdb_token() -> str | None:
    """Return the saved TMDb token, or None when secure storage is unavailable."""
    try:
        return keyring.get_password(SERVICE_NAME, TMDB_USERNAME)
    except Exception:
        # Some Linux desktop sessions do not expose a Secret Service keyring.
        return None


def save_tmdb_token(token: str) -> bool:
    """Save a token in the OS credential store; never write it to app config files."""
    try:
        keyring.set_password(SERVICE_NAME, TMDB_USERNAME, token)
        return True
    except Exception:
        # The caller may keep the token in memory for this session only.
        return False



HARDCOVER_USERNAME = "hardcover-api-token"


def get_hardcover_token() -> str | None:
    """Return the saved Hardcover token, or None when secure storage is unavailable."""
    try:
        return keyring.get_password(SERVICE_NAME, HARDCOVER_USERNAME)
    except Exception:
        return None


def save_hardcover_token(token: str) -> bool:
    """Save a Hardcover token only in the operating system credential store."""
    try:
        keyring.set_password(SERVICE_NAME, HARDCOVER_USERNAME, token)
        return True
    except Exception:
        return False
