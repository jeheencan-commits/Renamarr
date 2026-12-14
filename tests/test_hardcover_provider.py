import json

import httpx
import pytest

from renamerr.cache import SQLiteCache
from renamerr.database import Database
from renamerr.transport import QuotaExceeded
from renamerr.providers.hardcover import HardcoverProvider
from renamerr.providers.usage import DailyUsageCounter


def test_hardcover_search_maps_series_and_book_fields():
    def handler(request):
        assert request.method == "POST"
        assert request.url.host == "api.hardcover.app"
        assert request.headers["Authorization"] == "secret-token"
        body = json.loads(request.content)
        if "query Search(" in body["query"]:
            variables = body["variables"]
            assert variables["query"] == "Example Book"
            assert variables["query_type"] == "book"
            return httpx.Response(200, json={"data": {"search": {
                "results": [{
                    "id": 123, "title": "Example Book",
                    "author_names": ["A Writer"], "release_year": 2001,
                    "isbns": ["9781234567890"], "subtitle": "An example",
                }],
                "ids": [123], "query": "Example Book",
                "query_type": "book", "page": 1, "per_page": 20,
            }}})
        if "query BookSeries(" in body["query"]:
            assert body["variables"]["ids"] == [123]
            return httpx.Response(200, json={"data": {"books": [{
                "id": 123,
                "book_series": [{
                    "position": 1.5,
                    "series": {"id": 45, "name": "Example Series"},
                }],
            }]}})
        return httpx.Response(400, json={"errors": [{"message": "Unexpected query"}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = HardcoverProvider("secret-token", client=client)
    try:
        results = provider.search_book("Example Book")
        assert len(results) == 1
        assert results[0].provider_id == "123"
        assert results[0].authors == ("A Writer",)
        assert results[0].series == "Example Series"
        assert results[0].number == "1.5"
        assert results[0].year == 2001
        assert results[0].isbn == "9781234567890"
    finally:
        provider.close()
        client.close()


def test_hardcover_requires_token_and_query():
    with pytest.raises(ValueError):
        HardcoverProvider("")
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"data": {"search": {"results": []}}})
    ))
    provider = HardcoverProvider("token", client=client)
    try:
        with pytest.raises(ValueError):
            provider.search_book(" ")
    finally:
        provider.close()
        client.close()


def test_hardcover_quota_counts_network_requests_not_cache_hits(tmp_path):
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["query"])
        if "query Search(" in calls[-1]:
            return httpx.Response(200, json={"data": {"search": {
                "results": [{"id": 123, "title": "Example Book"}],
                "ids": [123], "query": "Example Book",
                "query_type": "book", "page": 1, "per_page": 20,
            }}})
        return httpx.Response(200, json={"data": {"books": [{
            "id": 123, "book_series": [],
        }]}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    database = Database(tmp_path / "hardcover.sqlite3")
    provider = HardcoverProvider(
        "secret-token",
        client=client,
        cache=SQLiteCache(database),
        usage_counter=DailyUsageCounter(
            "Hardcover", daily_limit=2, database=database
        ),
    )
    try:
        provider.search_book("Example Book")
        assert provider.remaining_requests_today == 0
        provider.search_book("Example Book")
        assert len(calls) == 2
        with pytest.raises(QuotaExceeded):
            provider.search_book("Different Book")
        assert len(calls) == 2
    finally:
        provider.close()
        client.close()
