import json

from renamarr.providers.books import GoogleBooks, OpenLibrary
from renamarr.providers.omdb import OMDb
from renamarr.providers.tmdb import TMDb
from renamarr.providers.tvmaze import TVmaze
from renamarr.settings import Settings
from renamarr.sources import Sources, ready


def fake_get(responses):
    calls = []

    def get(url, params=None, headers=None, cache=True):
        calls.append((url, params or {}, headers or {}))
        for key, value in responses.items():
            if key in url:
                return value
        return None
    return get, calls


def test_tmdb_short_key_and_long_token():
    short = TMDb("a" * 32)
    short.http.get, calls = fake_get({"/search/movie": {"results": [
        {"id": 1, "title": "Amélie", "original_title": "Le Fabuleux Destin d'Amélie Poulain",
         "release_date": "2001-04-25", "poster_path": "/p.jpg"}]}})
    cand = short.search_movie("Amelie", 2001)[0]
    assert (cand.title, cand.year, cand.provider) == ("Amélie", 2001, "tmdb")
    assert cand.original_title.startswith("Le Fabuleux") and cand.poster.endswith("/p.jpg")
    assert calls[0][1]["api_key"] == "a" * 32
    long = TMDb("b" * 200)
    long.http.get, calls = fake_get({"/search/movie": {"results": []}})
    long.search_movie("x")
    assert calls[0][2]["Authorization"] == "Bearer " + "b" * 200


def test_tvmaze_needs_no_key():
    tv = TVmaze()
    tv.http.get, _ = fake_get({
        "/search/shows": [{"show": {"id": 17861, "name": "Dark", "premiered": "2017-12-01",
                                    "summary": "<p>A family saga</p>"}}],
        "/episodes": [{"season": 1, "number": 2, "name": "Lies"}, {"season": 2, "number": 2, "name": "X"}],
    })
    cand = tv.search_tv("Dark")[0]
    assert (cand.id, cand.year, cand.overview) == ("17861", 2017, "A family saga")
    assert tv.season_episodes("17861", 1) == {2: "Lies"}


def test_omdb_parsing():
    om = OMDb("k")
    om.http.get, _ = fake_get({"omdbapi": {"Search": [{"Title": "The Matrix", "Year": "1999",
                                                       "imdbID": "tt0133093", "Poster": "N/A"}]}})
    cand = om.search_movie("Matrix")[0]
    assert (cand.id, cand.year, cand.poster) == ("tt0133093", 1999, "")


def test_book_lookups():
    gb = GoogleBooks()
    gb.http.get, _ = fake_get({"googleapis": {"items": [{"volumeInfo": {
        "title": "Project Hail Mary", "authors": ["Andy Weir"], "publishedDate": "2021-05-04",
        "language": "en"}}]}})
    hit = gb.search("Hail Mary")[0]
    assert (hit.title, hit.author, hit.year) == ("Project Hail Mary", "Andy Weir", "2021")
    ol = OpenLibrary()
    ol.http.get, _ = fake_get({"openlibrary": {"docs": [{"key": "/works/OL1W", "title": "Der Schwarm",
                                                         "author_name": ["Frank Schätzing"],
                                                         "first_publish_year": 2004}]}})
    hit = ol.search("Der Schwarm")[0]
    assert (hit.author, hit.year, hit.link) == ("Frank Schätzing", "2004", "https://openlibrary.org/works/OL1W")


def test_sources_pick_first_ready():
    src = Sources({})
    assert src.for_kind("movie") is None
    assert src.for_kind("tv").name == "TVmaze"  # no key needed
    src = Sources({"tmdb": {"key": "a" * 32}})
    assert src.for_kind("movie").name == "TMDb" and src.for_kind("tv").name == "TMDb"
    src = Sources({"tmdb": {"key": "a" * 32}}, {"tv": "tvmaze"})
    assert src.for_kind("tv").name == "TVmaze"
    assert ready("google_books", {}) and not ready("omdb", {})


def test_old_settings_move_over(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"tmdb_key": "abc", "templates": {"movie": "{title}"}}))
    settings = Settings(path)
    assert settings.service("tmdb") == {"key": "abc"}
    assert settings["templates"]["movie"] == "{title}"
    assert settings["templates"]["book_track"]  # new rules get their defaults
    public = settings.public()
    assert "abc" not in json.dumps(public) and public["services_set"]["tmdb"]["key"] is True


def test_search_links_must_be_https(tmp_path):
    settings = Settings(tmp_path / "s.json")
    settings.update({"search_links": [{"name": "ok", "url": "https://x.org/?q={query}"},
                                      {"name": "bad", "url": "javascript:alert(1)"}]})
    assert [link["name"] for link in settings["search_links"]] == ["ok"]


def test_anilist_needs_no_key_and_prefers_english():
    from renamarr.providers.anilist import AniList

    ani = AniList()
    sent = []

    def fake_post(url, body, headers=None):
        sent.append(body)
        return {"data": {"Page": {"media": [{
            "id": 154587, "title": {"english": "Frieren: Beyond Journey's End", "romaji": "Sousou no Frieren",
                                    "native": "葬送のフリーレン"},
            "startDate": {"year": 2023}, "description": "An <i>elf</i> mage", "coverImage": {"medium": "c.jpg"}}]}}}

    ani.http.post = fake_post
    cand = ani.search_tv("Frieren")[0]
    assert (cand.id, cand.title, cand.original_title, cand.year) == (
        "154587", "Frieren: Beyond Journey's End", "Sousou no Frieren", 2023)
    assert cand.overview == "An elf mage"
    assert "MOVIE" not in sent[0]["variables"]["format"]
    ani.search_movie("Your Name")
    assert sent[1]["variables"]["format"] == ["MOVIE"]
    assert ani.season_episodes("154587", 1) == {}
    src = Sources({}, {"tv": "anilist"})
    assert src.for_kind("tv").name == "AniList"
    assert Sources({}).for_kind("tv").name == "TVmaze"  # AniList is never the automatic first pick
