from __future__ import annotations

import os

import pytest

from renamerr.providers.tmdb import TMDbProvider


@pytest.mark.live
def test_tmdb_live_search_and_movie_details_contract(pytestconfig) -> None:
    if not pytestconfig.getoption("--live"):
        pytest.skip("Pass --live to run the external TMDb contract test.")
    token = os.environ.get("TMDB_READ_ACCESS_TOKEN", "").strip()
    if not token:
        pytest.skip("TMDB_READ_ACCESS_TOKEN is not configured.")

    with TMDbProvider(token) as provider:
        candidates = provider.search("movie", "The Matrix", 1999, refresh=True)
        matrix = next(
            (
                candidate for candidate in candidates
                if candidate.title.casefold() == "the matrix" and candidate.year == 1999
            ),
            None,
        )
        assert matrix is not None, "TMDb search did not return The Matrix (1999)."
        details = provider.get_movie(int(matrix.provider_id), refresh=True)

    assert details.title == "The Matrix"
    assert details.release_date is not None
    assert details.release_date.startswith("1999-")
