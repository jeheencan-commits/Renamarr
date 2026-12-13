import json

import httpx
import pytest

from renamerr.cache import SQLiteCache
from renamerr.database import Database
from renamerr.http import QuotaExceeded
from renamerr.providers.hardcover import HardcoverProvider
from renamerr.providers.usage import DailyUsageCounter


def test_hardcover_search_maps_series_and_book_fields():
    def handler(request):
        assert request.url.host == "api.hardcover.app"
        assert request.headers["Authorization"] == "Bearer secret-token"
        query = request.url.params["query"]
        variables = json.loads(request.url.params["variables"])
        assert "search(" in query
        assert variables["query"] == "Example Book"
        assert variables["query_type"] == "Book"
        return httpx.Response(200, json={"data": {"search": {"results": [{
            "id": 123, "title": "Example Book", "author_names": ["A Writer"],
            "featured_series": {"name": "Example Series"},
            "featured_series_position": 1.5, "release_year": "2001",
            "isbns": ["9781234567890"], "subtitle": "An example",
        }]}}})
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
        calls.append(request.url.params["variables"])
        return httpx.Response(200, json={"data": {"search": {"results": []}}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    database = Database(tmp_path / "hardcover.sqlite3")
    provider = HardcoverProvider(
        "secret-token",
        client=client,
        cache=SQLiteCache(database),
        usage_counter=DailyUsageCounter(
            "Hardcover", daily_limit=1, database=database
        ),
    )
    try:
        provider.search_book("Example Book")
        assert provider.remaining_requests_today == 0
        provider.search_book("Example Book")
        assert len(calls) == 1
        with pytest.raises(QuotaExceeded):
            provider.search_book("Different Book")
        assert len(calls) == 1
    finally:
        provider.close()
        client.close()
