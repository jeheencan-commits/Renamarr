import json
import threading
import urllib.request

import pytest

from renamarr import videos
from renamarr.naming import DEFAULT_TEMPLATES
from renamarr.providers.base import Candidate
from renamarr.server import App, serve
from renamarr.settings import Settings


class FakeTMDb:
    """Stands in for TMDb so tests don't need the internet or a key."""

    name = "TMDb"

    def search_movie(self, title, year=None):
        db = [Candidate("movie", "603", "The Matrix", 1999, original_title="The Matrix", provider="tmdb"),
              Candidate("movie", "604", "The Matrix Reloaded", 2003, provider="tmdb")]
        return [c for c in db if title.lower() in c.title.lower()]

    def search_tv(self, title, year=None):
        db = [Candidate("tv", "70523", "Dark", 2017, original_title="Dark", provider="tmdb"),
              Candidate("tv", "1396", "Breaking Bad", 2008, provider="tmdb")]
        return [c for c in db if title.lower() in c.title.lower()]

    def season_episodes(self, show_id, season):
        if show_id == "70523" and season == 1:
            return {1: "Secrets", 2: "Lies", 3: "Past and Present"}
        if show_id == "1396" and season == 3:
            return {7: "One Minute"}
        return {}


class FakeSources:
    def __init__(self):
        self.tmdb = FakeTMDb()

    def for_kind(self, kind):
        return self.tmdb

    def get(self, service_id):
        return self.tmdb


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "Downloads"
    (root / "Dark.S01.GERMAN.DL.1080p").mkdir(parents=True)
    (root / "Dark.S01.GERMAN.DL.1080p" / "Dark.S01E02.GERMAN.DL.1080p.WEB.x264-GRP.mkv").write_text("v")
    (root / "Dark.S01.GERMAN.DL.1080p" / "Dark.S01E02.GERMAN.DL.1080p.WEB.x264-GRP.en.srt").write_text("s")
    (root / "Dark.S01.GERMAN.DL.1080p" / "dark.s01e03.multi.720p.mkv").write_text("v")
    (root / "The.Matrix.1999.1080p.BluRay.x264-YIFY.mkv").write_text("v")
    (root / "Breaking Bad - 3x07.mkv").write_text("v")
    (root / "Unknown Thing 2020.mkv").write_text("v")
    return root


def test_whole_flow_names(library):
    items = videos.scan(library)
    videos.match_all(items, FakeSources())
    videos.build_names(items, DEFAULT_TEMPLATES, loose_into_folders=True)
    by_name = {i.path.name: i for i in items}
    dark = by_name["Dark.S01E02.GERMAN.DL.1080p.WEB.x264-GRP.mkv"]
    assert dark.status == "ready"
    assert dark.new_rel == "Dark (2017)/Season 01/Dark - S01E02 - Lies.mkv"
    assert "German" not in dark.new_rel
    assert by_name["dark.s01e03.multi.720p.mkv"].new_rel.endswith("Dark - S01E03 - Past and Present.mkv")
    assert by_name["The.Matrix.1999.1080p.BluRay.x264-YIFY.mkv"].new_rel == \
        "The Matrix (1999)/The Matrix (1999).mkv"
    assert by_name["Breaking Bad - 3x07.mkv"].new_rel.endswith("Breaking Bad - S03E07 - One Minute.mkv")
    assert by_name["Unknown Thing 2020.mkv"].status == "problem"
    moves = videos.moves_for(dark, library)
    assert moves[1][1].name == "Dark - S01E02 - Lies.en.srt"


def test_loose_files_only_renamed_by_default(library):
    items = videos.scan(library)
    videos.match_all(items, FakeSources())
    videos.build_names(items, DEFAULT_TEMPLATES)
    by_name = {i.path.name: i for i in items}
    # loose in the opened folder: file name only, stays where it is
    assert by_name["The.Matrix.1999.1080p.BluRay.x264-YIFY.mkv"].new_rel == "The Matrix (1999).mkv"
    assert by_name["Breaking Bad - 3x07.mkv"].new_rel == "Breaking Bad - S03E07 - One Minute.mkv"
    # already in a folder: follows the rule's folders
    assert by_name["Dark.S01E02.GERMAN.DL.1080p.WEB.x264-GRP.mkv"].new_rel == \
        "Dark (2017)/Season 01/Dark - S01E02 - Lies.mkv"


def test_no_key_explains_what_to_do(library):
    items = videos.scan(library)
    videos.match_all(items, None)
    assert all("Settings page" in i.reason for i in items)


def test_typed_name_wins(library):
    items = videos.scan(library)
    videos.match_all(items, FakeSources())
    matrix = next(i for i in items if i.path.name.startswith("The.Matrix"))
    videos.set_override(matrix, {"title": "The Matrix - Special Edition", "year": "1999"})
    unknown = next(i for i in items if i.path.name.startswith("Unknown"))
    videos.set_override(unknown, {"custom": "My Films/Unknown Thing (2020)"})
    videos.build_names(items, DEFAULT_TEMPLATES)
    assert matrix.new_rel == "The Matrix - Special Edition (1999).mkv"
    assert unknown.status == "ready" and unknown.new_rel == "My Films/Unknown Thing (2020).mkv"


def test_original_title_field(library):
    items = videos.scan(library)
    videos.match_all(items, FakeSources())
    matrix = next(i for i in items if i.path.name.startswith("The.Matrix"))
    videos.set_override(matrix, {"original_title": "Matrix"})
    videos.build_names([matrix], {**DEFAULT_TEMPLATES, "movie": "{title} [{original_title}] ({year})"})
    assert matrix.new_rel == "The Matrix [Matrix] (1999).mkv"


def _post(url, path, token, body):
    req = urllib.request.Request(url + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Renamarr": token})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_server_rename_and_undo(library, tmp_path, monkeypatch):
    app = App(Settings(tmp_path / "s.json"))
    fake = FakeSources()
    monkeypatch.setattr(app, "sources", lambda: fake)
    server = serve("127.0.0.1", 0, app=app, token="t0k")
    url = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        page = urllib.request.urlopen(url + "/").read().decode()
        assert "Renamarr" in page and "t0k" in page
        assert _post(url, "/api/info", "wrong", {})[0] == 403
        code, data = _post(url, "/api/video/scan", "t0k", {"folder": str(library)})
        assert code == 200, data
        ready = [i["id"] for i in data["items"] if i["status"] == "ready"]
        assert len(ready) == 4
        code, data = _post(url, "/api/video/apply", "t0k", {"ids": ready})
        assert code == 200, data
        assert data["result"]["moved"] == 5  # 4 videos + 1 subtitle
        assert (library / "Dark (2017)" / "Season 01" / "Dark - S01E02 - Lies.mkv").exists()
        assert not (library / "Dark.S01.GERMAN.DL.1080p").exists()
        code, hist = _post(url, "/api/history", "t0k", {})
        code, undone = _post(url, "/api/undo", "t0k", {"id": hist["items"][0]["id"]})
        assert undone["result"]["restored"] == 5
        assert (library / "The.Matrix.1999.1080p.BluRay.x264-YIFY.mkv").exists()
        assert not (library / "Dark (2017)").exists()
        code, err = _post(url, "/api/video/scan", "t0k", {"folder": "/no/such/folder"})
        assert code == 400 and "Can't find" in err["error"]
        code, sand = _post(url, "/api/sandbox", "t0k", {"name": "XYZ.S01E02.GERMAN.1080p.mkv"})
        assert sand["result"] == "XYZ/Season 01/XYZ - S01E02 - Episode Name.mkv"
        assert _post(url, "/logo.png", "t0k", {})[0] == 404  # logo is GET only
        assert urllib.request.urlopen(url + "/logo.png").read()[:4] == b"\x89PNG"
    finally:
        server.shutdown()
        server.server_close()


def test_new_launch_leaves_same_version_running():
    import threading

    from renamarr.main import replace_old_copy
    from renamarr.server import serve

    server = serve("127.0.0.1", 0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert replace_old_copy(port) is False  # same version: keep it, just open the page
    finally:
        server.shutdown()
        server.server_close()
    assert replace_old_copy(port) is False  # nothing running there


def test_accept_check_item(tmp_path):
    app = App(Settings(tmp_path / "s.json"))
    item = videos.VideoItem(path=tmp_path / "A.mkv", root=tmp_path, kind="movie", title="A", year=None,
                            season=None, episodes=[], hint="")
    item.status, item.new_rel = "check", "A (2000).mkv"
    app.video_items = {str(item.path): item}
    app.video_root = tmp_path
    out = app.video_accept({"ids": [str(item.path)]})
    assert out["items"][0]["status"] == "ready"
