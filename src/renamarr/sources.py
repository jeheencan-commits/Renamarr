"""Which online services are switched on, and which one to ask for movies, TV or books."""

from __future__ import annotations

from typing import Any

from renamarr.providers.base import ProviderError
from renamarr.providers.books import GoogleBooks, OpenLibrary
from renamarr.providers.omdb import OMDb
from renamarr.providers.tmdb import TMDb
from renamarr.providers.tvdb import TheTVDB
from renamarr.providers.tvmaze import TVmaze

# Shown on the Settings page. "fields" are what the person pastes in.
SERVICES: dict[str, dict[str, Any]] = {
    "tmdb": {
        "name": "TMDb (The Movie Database)", "kinds": ["movie", "tv"], "price": "Free",
        "url": "https://www.themoviedb.org", "key_url": "https://www.themoviedb.org/settings/api",
        "fields": [{"id": "key", "label": "API Key (short, 32 letters/numbers) or API Read Access Token "
                    "(long). Either one works.", "secret": True}],
        "how": "Make a free account, open Settings → API, choose Developer, fill in the short form, "
               "then copy the API Key.",
    },
    "tvmaze": {
        "name": "TVmaze", "kinds": ["tv"], "price": "Free, no key", "url": "https://www.tvmaze.com",
        "key_url": "https://www.tvmaze.com/api", "fields": [],
        "how": "Nothing to set up. Works for TV shows only.",
    },
    "omdb": {
        "name": "OMDb (Open Movie Database)", "kinds": ["movie", "tv"], "price": "Free key, paid plans",
        "url": "https://www.omdbapi.com", "key_url": "https://www.omdbapi.com/apikey.aspx",
        "fields": [{"id": "key", "label": "API key (from the email OMDb sends you)", "secret": True}],
        "how": "Choose the FREE plan, type your email, and click the link in the email they send.",
    },
    "tvdb": {
        "name": "TheTVDB", "kinds": ["movie", "tv"], "price": "Paid subscription",
        "url": "https://thetvdb.com", "key_url": "https://thetvdb.com/api-information",
        "fields": [{"id": "key", "label": "API key", "secret": True},
                   {"id": "pin", "label": "Subscriber PIN (from your TheTVDB account)", "secret": True}],
        "how": "Needs a TheTVDB subscription. Copy the API key and your subscriber PIN.",
    },
    "google_books": {
        "name": "Google Books", "kinds": ["book"], "price": "Free (key optional)",
        "url": "https://books.google.com", "key_url": "https://developers.google.com/books/docs/v1/using#APIKey",
        "fields": [{"id": "key", "label": "API key (optional; avoids 'too many searches' errors)",
                    "secret": True}],
        "how": "Works without a key. A free Google Cloud API key raises the daily limit.",
    },
    "openlibrary": {
        "name": "Open Library", "kinds": ["book"], "price": "Free, no key", "url": "https://openlibrary.org",
        "key_url": "https://openlibrary.org/developers/api", "fields": [],
        "how": "Nothing to set up. Good for books in many languages.",
    },
}

ORDER = {"movie": ["tmdb", "omdb", "tvdb"], "tv": ["tmdb", "tvmaze", "tvdb", "omdb"],
         "book": ["google_books", "openlibrary"]}


def build(service_id: str, config: dict[str, Any]) -> Any:
    keys = config.get(service_id) or {}
    if service_id == "tmdb":
        return TMDb(keys.get("key", ""))
    if service_id == "tvmaze":
        return TVmaze()
    if service_id == "omdb":
        return OMDb(keys.get("key", ""))
    if service_id == "tvdb":
        return TheTVDB(keys.get("key", ""), keys.get("pin", ""))
    if service_id == "google_books":
        return GoogleBooks(keys.get("key", ""))
    if service_id == "openlibrary":
        return OpenLibrary()
    raise ProviderError("Unknown service.")


def ready(service_id: str, config: dict[str, Any]) -> bool:
    """Has the person given what this service needs?"""
    needed = [f["id"] for f in SERVICES[service_id]["fields"] if "optional" not in f["label"]]
    keys = config.get(service_id) or {}
    if service_id == "tvdb":
        needed = ["key"]
    return all(keys.get(field) for field in needed)


class Sources:
    """Gives the first ready service for each kind, or the one the person picked."""

    def __init__(self, config: dict[str, Any], choice: dict[str, str] | None = None) -> None:
        self.config = config
        self.choice = choice or {}
        self._made: dict[str, Any] = {}

    def get(self, service_id: str) -> Any:
        if service_id not in self._made:
            self._made[service_id] = build(service_id, self.config)
        return self._made[service_id]

    def available(self, kind: str) -> list[str]:
        return [s for s in ORDER[kind] if ready(s, self.config)]

    def for_kind(self, kind: str) -> Any:
        picked = self.choice.get(kind)
        if picked and picked != "auto" and ready(picked, self.config):
            return self.get(picked)
        options = self.available(kind)
        return self.get(options[0]) if options else None
