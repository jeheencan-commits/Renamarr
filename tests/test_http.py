import json
from pathlib import Path

import httpx
import pytest

from renamerr.cache import CacheRecord, SQLiteCache
from renamerr.database import Database
from renamerr.transport import (
    AuthError,
    HttpClient,
    NotFound,
    QuotaExceeded,
    RateLimited,
    RateLimiter,
    cache_key,
)


class MemoryCache:
    def __init__(self, record: CacheRecord | None = None) -> None:
        self.record = record
        self.writes: list[tuple[str, str, int]] = []

    def get(self, _provider: str, _key: str) -> CacheRecord | None:
        return self.record

    def set(self, _provider: str, key: str, body: str, ttl: int, **_kwargs) -> None:
        self.writes.append((key, body, ttl))


def test_cache_key_is_stable_and_does_not_accept_credentials() -> None:
    first = cache_key(
        "TMDb", "GET", "https://api.themoviedb.org/3/search/tv",
        {"query": "Signal", "year": 2016},
    )
    second = cache_key(
        "TMDb", "get", "https://api.themoviedb.org/3/search/tv",
        {"year": 2016, "query": "Signal"},
    )
    assert first == second
    assert "token" not in first


def test_sqlite_cache_freshness_and_upsert(tmp_path: Path) -> None:
    cache = SQLiteCache(Database(tmp_path / "cache.sqlite3"))
    cache.set("TMDb", "search-key", '{"results":[]}', 10, fetched_at=100)
    first = cache.get("TMDb", "search-key")
    assert first is not None
    assert first.is_fresh(now=105)
    assert not first.is_fresh(now=111)

    cache.set("TMDb", "search-key", '{"results":[1]}', 20, fetched_at=200)
    updated = cache.get("TMDb", "search-key")
    assert updated is not None
    assert json.loads(updated.body) == {"results": [1]}
    assert updated.ttl == 20


def test_rate_limiter_enforces_interval_between_requests() -> None:
    current = [0.0]
    waits: list[float] = []

    def sleep(delay: float) -> None:
        waits.append(delay)
        current[0] += delay

    limiter = RateLimiter(0.1, sleep=sleep, clock=lambda: current[0])
    limiter.acquire()
    limiter.acquire()
    limiter.acquire()
    assert waits == [0.1, 0.1]


def test_http_client_honours_retry_after_and_sends_user_agent() -> None:
    attempts = 0
    waits: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        assert request.headers["User-Agent"] == "renamerr/0.1.0 (test@example.com)"
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    transport = HttpClient(
        "TMDb",
        client=client,
        contact_email="test@example.com",
        rate_limiter=RateLimiter(0),
        sleep=waits.append,
        retry_delays=(1, 2),
    )
    assert transport.get_json("https://example.test/resource") == {"ok": True}
    assert attempts == 2
    assert waits == [3]


def test_http_client_retries_server_errors_exponentially() -> None:
    attempts = 0
    waits: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    transport = HttpClient(
        "TMDb",
        client=client,
        rate_limiter=RateLimiter(0),
        sleep=waits.append,
        retry_delays=(1, 2, 4, 8),
    )
    assert transport.get_json("https://example.test/resource") == {"ok": True}
    assert attempts == 2
    assert waits == [1]


def test_http_client_uses_stale_cache_when_provider_is_unavailable() -> None:
    cache = MemoryCache(CacheRecord('{"cached":true}', fetched_at=1, ttl=1))
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(503))
    )
    transport = HttpClient(
        "TMDb",
        client=client,
        cache=cache,
        rate_limiter=RateLimiter(0),
        retry_delays=(),
    )
    assert transport.get_json(
        "https://example.test/resource", cache_ttl=60
    ) == {"cached": True}
    assert transport.used_stale_cache


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, AuthError), (403, AuthError), (404, NotFound), (429, RateLimited)],
)
def test_http_client_raises_typed_provider_errors(status: int, error: type[Exception]) -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status))
    )
    transport = HttpClient(
        "TMDb",
        client=client,
        rate_limiter=RateLimiter(0),
        retry_delays=(),
    )
    with pytest.raises(error):
        transport.get_json("https://example.test/resource")


def test_refresh_bypasses_fresh_cache_and_replaces_it() -> None:
    cache = MemoryCache(CacheRecord('{"old":true}', fetched_at=9999999999, ttl=60))
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"new": True}))
    )
    transport = HttpClient(
        "TMDb",
        client=client,
        cache=cache,
        rate_limiter=RateLimiter(0),
    )

    result = transport.get_json(
        "https://example.test/resource", cache_ttl=60, refresh=True
    )

    assert result == {"new": True}
    assert len(cache.writes) == 1
    assert not transport.used_stale_cache



def test_before_request_hook_runs_only_for_outbound_requests() -> None:
    calls: list[int] = []
    cache = MemoryCache(CacheRecord('{"cached":true}', fetched_at=9999999999, ttl=60))
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"fresh": True}))
    )
    transport = HttpClient(
        "Hardcover",
        client=client,
        cache=cache,
        rate_limiter=RateLimiter(0),
        before_request=lambda: calls.append(1),
    )
    assert transport.get_json(
        "https://example.test/resource", cache_ttl=60
    ) == {"cached": True}
    assert calls == []
    assert transport.get_json(
        "https://example.test/resource", cache_ttl=60, refresh=True
    ) == {"fresh": True}
    assert calls == [1]



def test_quota_exhaustion_uses_stale_cache_when_available() -> None:
    cache = MemoryCache(CacheRecord('{"cached":true}', fetched_at=1, ttl=1))
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"fresh": True}))
    )

    def exhausted() -> None:
        raise QuotaExceeded("quota exhausted")

    transport = HttpClient(
        "Hardcover",
        client=client,
        cache=cache,
        rate_limiter=RateLimiter(0),
        before_request=exhausted,
    )
    assert transport.get_json(
        "https://example.test/resource", cache_ttl=60
    ) == {"cached": True}
    assert transport.used_stale_cache



def test_cache_key_includes_graphql_json_body_but_not_headers():
    first = cache_key(
        "Hardcover", "POST", "https://api.hardcover.app/v1/graphql", None,
        {"query": "search", "variables": {"query": "Dune", "query_type": "book"}},
    )
    same = cache_key(
        "Hardcover", "POST", "https://api.hardcover.app/v1/graphql", None,
        {"variables": {"query_type": "book", "query": "Dune"}, "query": "search"},
    )
    different = cache_key(
        "Hardcover", "POST", "https://api.hardcover.app/v1/graphql", None,
        {"query": "search", "variables": {"query": "Foundation", "query_type": "book"}},
    )
    assert first == same
    assert first != different
