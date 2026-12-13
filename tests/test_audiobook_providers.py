import httpx
import pytest

from renamerr.providers.audnexus import AudnexusProvider
from renamerr.providers.libex import LibexProvider


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_audnexus_asin_lookup():
    def handler(request):
        assert request.url.path == "/books/B012345678"
        assert request.url.params["region"] == "ca"
        return httpx.Response(200, json={
            "title": "A Book", "authors": [{"name": "A Writer"}],
            "series": {"name": "A Series", "position": "1.5"},
        })
    client = _client(handler)
    provider = AudnexusProvider(client=client, cache=None)
    try:
        result = provider.search_by_asin("B012345678", region="ca")
        assert result.title == "A Book"
        assert result.authors == ("A Writer",)
        assert result.series == "A Series"
        assert result.number == "1.5"
    finally:
        provider.close()
        client.close()


def test_libex_search_and_asin_lookup():
    def handler(request):
        if request.url.path == "/db/search/books":
            return httpx.Response(200, json={"matches": [{
                "asin": "B012345678", "title": "A Book",
                "authors": [{"name": "A Writer"}],
                "series": [{"name": "A Series", "position": "2"}],
            }]})
        if request.url.path == "/book/B012345678":
            return httpx.Response(200, json={
                "asin": "B012345678", "title": "A Book", "author": "A Writer",
            })
        return httpx.Response(404, json={})
    client = _client(handler)
    provider = LibexProvider(client=client, cache=None, region="ca")
    try:
        results = provider.search_book(title="A Book")
        assert results[0].title == "A Book"
        assert results[0].series == "A Series"
        assert results[0].number == "2"
        assert provider.get_book("B012345678").asin == "B012345678"
    finally:
        provider.close()
        client.close()


def test_libex_requires_title_author_or_asin():
    provider = LibexProvider(client=_client(lambda request: httpx.Response(200, json=[])))
    try:
        with pytest.raises(ValueError):
            provider.search_book()
    finally:
        provider.close()
