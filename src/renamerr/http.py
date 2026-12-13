"""Shared HTTP transport with rate limiting, retries and offline cache fallback."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import httpx

from renamerr import __version__
from renamerr.cache import CacheRecord


class ProviderError(RuntimeError):
    """Base class for typed metadata-provider failures."""


class AuthError(ProviderError):
    """The provider rejected or expired its credential."""


class NotFound(ProviderError):
    """The requested provider resource does not exist."""


class RateLimited(ProviderError):
    """The provider continued returning HTTP 429 after retries."""


class QuotaExceeded(ProviderError):
    """The local request quota for a provider has been reached."""


class ProviderDown(ProviderError):
    """The provider or network remained unavailable after retries."""


class CacheBackend(Protocol):
    def get(self, provider: str, key: str) -> CacheRecord | None: ...

    def set(
        self, provider: str, key: str, body: str, ttl: int, *, fetched_at: int | None = None
    ) -> None: ...


class RateLimiter:
    """Thread-safe minimum interval between requests to one provider."""

    def __init__(
        self,
        interval: float,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if interval < 0:
            raise ValueError("Rate-limit interval cannot be negative.")
        self.interval = interval
        self._sleep = sleep
        self._clock = clock
        self._next_allowed = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            delay = max(0.0, self._next_allowed - now)
            self._next_allowed = max(now, self._next_allowed) + self.interval
        if delay:
            self._sleep(delay)


_DEFAULT_INTERVALS = {
    "TMDb": 0.05,
    "Hardcover": 1.0,
    "Open Library": 0.5,
    "Audnexus": 1.0,
    "Libex": 1.0,
    "AniList": 2.0,
}
_RATE_LIMITERS: dict[str, RateLimiter] = {}
_RATE_LIMITERS_LOCK = threading.Lock()


def default_rate_limiter(provider: str) -> RateLimiter:
    with _RATE_LIMITERS_LOCK:
        if provider not in _RATE_LIMITERS:
            _RATE_LIMITERS[provider] = RateLimiter(
                _DEFAULT_INTERVALS.get(provider, 1.0)
            )
        return _RATE_LIMITERS[provider]


def cache_key(
    provider: str,
    method: str,
    url: str,
    params: Mapping[str, object] | None,
    json_body: Mapping[str, object] | None = None,
) -> str:
    """Create a stable key from request identity, never from authentication headers."""
    normalized_params = {
        str(key): str(value)
        for key, value in sorted((params or {}).items(), key=lambda item: str(item[0]))
    }
    identity = json.dumps(
        {
            "provider": provider,
            "method": method.upper(),
            "url": url,
            "params": normalized_params,
            "json_body": json_body,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


class HttpClient:
    """One reusable HTTP client for a provider, with shared safety policies."""

    def __init__(
        self,
        provider: str,
        *,
        client: httpx.Client | None = None,
        timeout: float = 15.0,
        contact_email: str | None = None,
        cache: CacheBackend | None = None,
        rate_limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep,
        retry_delays: tuple[float, ...] = (1.0, 2.0, 4.0, 8.0),
        before_request: Callable[[], None] | None = None,
    ) -> None:
        self.provider = provider
        self._owns_client = client is None
        user_agent = f"renamerr/{__version__}"
        if contact_email and contact_email.strip():
            user_agent += f" ({contact_email.strip()})"
        self._client = client or httpx.Client(timeout=timeout)
        self._default_headers = {"User-Agent": user_agent}
        self.cache = cache
        self.rate_limiter = rate_limiter or default_rate_limiter(provider)
        self._sleep = sleep
        self.retry_delays = retry_delays
        self.before_request = before_request
        self.cache_error: str | None = None
        self.used_stale_cache = False

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def request_json(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
        json_body: Mapping[str, object] | None = None,
        cache_ttl: int | None = None,
        refresh: bool = False,
    ) -> Any:
        self.used_stale_cache = False
        key = cache_key(self.provider, method, url, params, json_body)
        stale_record: CacheRecord | None = None
        if self.cache is not None and cache_ttl is not None and not refresh:
            try:
                stale_record = self.cache.get(self.provider, key)
                if stale_record is not None and stale_record.is_fresh():
                    return json.loads(stale_record.body)
            except Exception as exc:
                self.cache_error = str(exc)
                stale_record = None

        request_headers = dict(self._default_headers)
        request_headers.update(headers or {})
        last_error: Exception | None = None

        for attempt in range(len(self.retry_delays) + 1):
            if self.before_request is not None:
                try:
                    self.before_request()
                except QuotaExceeded as error:
                    return self._stale_or_raise(stale_record, error)
            self.rate_limiter.acquire()
            try:
                response = self._client.request(
                    method,
                    url,
                    params=params,
                    headers=request_headers,
                    json=json_body,
                )
            except httpx.RequestError as exc:
                last_error = exc
                if attempt < len(self.retry_delays):
                    self._sleep(self.retry_delays[attempt])
                    continue
                error = ProviderDown(
                    f"{self.provider} could not be reached after retries."
                )
                return self._stale_or_raise(stale_record, error)

            status = response.status_code
            if status in {429} or status >= 500:
                last_error = httpx.HTTPStatusError(
                    f"{self.provider} returned HTTP {status}.",
                    request=response.request,
                    response=response,
                )
                if attempt < len(self.retry_delays):
                    delay = (
                        _retry_after(response.headers.get("Retry-After"))
                        if status == 429
                        else None
                    )
                    self._sleep(
                        self.retry_delays[attempt] if delay is None else delay
                    )
                    continue
                error_type = RateLimited if status == 429 else ProviderDown
                error = error_type(
                    f"{self.provider} is temporarily unavailable (HTTP {status})."
                )
                return self._stale_or_raise(stale_record, error)

            if status in {401, 403}:
                raise AuthError(
                    f"{self.provider} rejected the access token. Check the token in settings."
                )
            if status == 404:
                raise NotFound(f"{self.provider} resource was not found.")
            if status >= 400:
                raise ProviderError(
                    f"{self.provider} request failed (HTTP {status})."
                )

            try:
                payload: Any = response.json()
            except ValueError:
                error = ProviderDown(f"{self.provider} returned invalid JSON.")
                return self._stale_or_raise(stale_record, error)

            if self.cache is not None and cache_ttl is not None:
                try:
                    self.cache.set(
                        self.provider,
                        key,
                        json.dumps(payload, ensure_ascii=False),
                        cache_ttl,
                    )
                except Exception as exc:
                    self.cache_error = str(exc)
            return payload

        error = ProviderDown(f"{self.provider} request failed after retries.")
        if last_error is not None:
            error.__cause__ = last_error
        return self._stale_or_raise(stale_record, error)

    def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
        cache_ttl: int | None = None,
        refresh: bool = False,
    ) -> Any:
        return self.request_json(
            "GET",
            url,
            params=params,
            headers=headers,
            cache_ttl=cache_ttl,
            refresh=refresh,
        )

    def _stale_or_raise(self, record: CacheRecord | None, error: ProviderError) -> Any:
        if record is not None:
            try:
                payload = json.loads(record.body)
                self.used_stale_cache = True
                return payload
            except ValueError:
                pass
        raise error
