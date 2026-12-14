import httpx
import pytest

from renamerr.transport import ProviderError
from renamerr.providers.anilist import AniListProvider


class NoCache:
    def get(self, provider, key):
        return None

    def set(self, provider, key, body, ttl, *, fetched_at=None):
        pass


def test_anilist_search_maps_and_ranks_anime_candidates():
    def handler(request):
        assert request.method == "POST"
        assert request.url == "https://graphql.anilist.co"
        payload = request.read().decode()
        assert "Frieren" in payload
        return httpx.Response(
            200,
            json={
                "data": {
                    "Page": {
                        "media": [
                            {
                                "id": 123,
                                "title": {
                                    "english": "Frieren: Beyond Journey's End",
                                    "romaji": "Sousou no Frieren",
                                    "native": "葬送のフリーレン",
                                },
                                "startDate": {"year": 2023},
                                "description": "An elf's journey.",
                                "coverImage": {"medium": "https://img.example/frieren.jpg"},
                            }
                        ]
                    }
                }
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = AniListProvider(client=client, cache=NoCache(), rate_limiter=None)
    try:
        results = provider.search_anime("Frieren", 2023)
        assert len(results) == 1
        assert results[0].provider == "AniList"
        assert results[0].provider_id == 123
        assert results[0].media_type == "anime"
        assert results[0].title == "Frieren: Beyond Journey's End"
        assert results[0].year == 2023
        assert results[0].poster_path == "https://img.example/frieren.jpg"
    finally:
        provider.close()
        client.close()


def test_anilist_requires_a_search_title():
    provider = AniListProvider(
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"data": {"Page": {"media": []}}})
            )
        ),
        cache=NoCache(),
        rate_limiter=None,
    )
    try:
        with pytest.raises(ValueError):
            provider.search_anime(" ")
    finally:
        provider.close()


def test_anilist_rejects_unexpected_graphql_response():
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"errors": [{"message": "bad query"}]})
        )
    )
    provider = AniListProvider(client=client, cache=NoCache(), rate_limiter=None)
    try:
        with pytest.raises(ProviderError):
            provider.search_anime("Frieren")
    finally:
        provider.close()
