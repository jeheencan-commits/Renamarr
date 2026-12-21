import pytest


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    """Keep settings and history out of the real home folder."""
    monkeypatch.setenv("RENAMERR_DATA", str(tmp_path / "_data"))
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
