import httpx
import pytest

from renamerr.providers.openlibrary import OpenLibraryProvider


class NoCache:
    def get(self, provider, key):
        return None

    def set(self, provider, key, body, ttl, *, fetched_at=None):
        pass


def test_openlibrary_search_maps_work_candidates(monkeypatch):
    monkeypatch.setenv("RENAMERR_CONTACT_EMAIL", "renamerr@example.test")

    def handler(request):
        assert request.url.path == "/search.json"
        assert request.headers["User-Agent"].endswith("(renamerr@example.test)")
        return httpx.Response(200, json={"docs": [{
            "key": "/works/OL123W", "title": "Example Book",
            "author_name": ["A. Writer"], "first_publish_year": 2001,
            "isbn": ["9781234567890"],
        }]})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenLibraryProvider(client=client, cache=NoCache(), rate_limiter=None)
    try:
        results = provider.search_book(title="Example Book")
        assert len(results) == 1
        assert results[0].provider_id == "works/OL123W"
        assert results[0].authors == ("A. Writer",)
        assert results[0].year == 2001
        assert results[0].isbn == "9781234567890"
    finally:
        provider.close()
        client.close()


def test_openlibrary_requires_search_term():
    provider = OpenLibraryProvider(
        client=httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"docs": []})
        )),
        cache=NoCache(),
    )
    try:
        with pytest.raises(ValueError):
            provider.search_book()
    finally:
        provider.close()



def test_openlibrary_work_detail_maps_author_isbn_and_year():
    def handler(request):
        if request.url.path == "/works/OL123W.json":
            return httpx.Response(200, json={
                "title": "Example Book",
                "first_publish_date": "January 1, 1999",
                "authors": [{"author": {"key": "/authors/OL456A"}}],
            })
        if request.url.path == "/authors/OL456A.json":
            return httpx.Response(200, json={"name": "A. Writer"})
        return httpx.Response(404, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenLibraryProvider(client=client, cache=NoCache())
    try:
        result = provider.book("works/OL123W")
        assert result.title == "Example Book"
        assert result.authors == ("A. Writer",)
        assert result.year == 1999
    finally:
        provider.close()
        client.close()
