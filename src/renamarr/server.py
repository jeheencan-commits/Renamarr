"""The local web server behind the Renamarr page.

It only listens on this computer (127.0.0.1) unless started with --host, for
example inside Docker on a home server.
"""

from __future__ import annotations

import json
import os
import string
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from renamarr import __version__, books, fileops, m4b, videos
from renamarr.about import BTC_ADDRESS, DONATE_URL, THANKS
from renamarr.naming import DEFAULT_TEMPLATES, EXAMPLES, TEMPLATE_HELP, render
from renamarr.providers.base import ProviderError
from renamarr.settings import Settings
from renamarr.sources import SERVICES, Sources, build, ready
from renamarr.video_parse import parse_video_name

DRIVES = "::drives"


class UserError(Exception):
    """A problem to show the person in plain words."""


class App:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.lock = threading.Lock()
        self.video_items: dict[str, videos.VideoItem] = {}
        self.video_root: Path | None = None
        self.book_items: dict[str, books.Book] = {}
        self.book_root: Path | None = None
        self.on_quit: Any = None
        self._sources: Sources | None = None

    # ---------- helpers ----------
    def sources(self) -> Sources:
        if self._sources is None:
            self._sources = Sources(self.settings["services"], self.settings["source_choice"])
        return self._sources

    @staticmethod
    def folder(value: Any) -> Path:
        if not isinstance(value, str) or not value.strip():
            raise UserError("Choose a folder first.")
        path = Path(value.strip()).expanduser()
        if not path.is_dir():
            raise UserError(f"Can't find the folder '{value}'.")
        return path.resolve()

    # ---------- general ----------
    def info(self, _: dict[str, Any]) -> dict[str, Any]:
        config = self.settings["services"]
        return {
            "version": __version__, "settings": self.settings.public(),
            "default_templates": DEFAULT_TEMPLATES, "template_help": TEMPLATE_HELP,
            "examples": {k: render(self.settings["templates"][k], v) for k, v in EXAMPLES.items()},
            "services": SERVICES,
            "services_ready": {sid: ready(sid, config) for sid in SERVICES},
            "ffmpeg": m4b.ffmpeg_ok(), "home": str(Path.home()), "windows": os.name == "nt",
            "donate_url": DONATE_URL, "btc_address": BTC_ADDRESS, "thanks": THANKS, "year": time.localtime().tm_year,
        }

    def save_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        changes = dict(body)
        services = changes.get("services")
        if isinstance(services, dict):
            # Only keep fields the person filled in, and check each key before saving it.
            cleaned: dict[str, dict[str, str]] = {}
            for sid, fields in services.items():
                if sid not in SERVICES or not isinstance(fields, dict):
                    continue
                filled = {k: str(v).strip() for k, v in fields.items() if str(v).strip()}
                if filled:
                    cleaned[sid] = filled
            for sid, filled in cleaned.items():
                trial = {**self.settings["services"], sid: {**self.settings.service(sid), **filled}}
                try:
                    if ready(sid, trial):
                        build(sid, trial).check()
                except ProviderError as exc:
                    raise UserError(str(exc)) from exc
            changes["services"] = cleaned
        if isinstance(body.get("forget_service"), str):
            self.settings.values["services"].pop(body["forget_service"], None)
        self.settings.update(changes)
        self._sources = None
        self._rename_all()
        return self.info({})

    def sandbox(self, body: dict[str, Any]) -> dict[str, Any]:
        """Settings 'try it' box: read a messy name and apply the (unsaved) rules to it."""
        name = str(body.get("name") or "").strip()
        if not name:
            raise UserError("Type or paste a file name to try.")
        templates = {**self.settings["templates"], **{k: str(v) for k, v in (body.get("templates") or {}).items()
                                                      if k in DEFAULT_TEMPLATES}}
        folders = tuple(reversed([p for p in name.replace("\\", "/").split("/")[:-1] if p]))
        filename = name.replace("\\", "/").split("/")[-1]
        if "." not in filename[-6:]:
            filename += ".mkv"
        parsed = parse_video_name(filename, folders)
        ext = Path(filename).suffix.lower()
        detected = {"kind": parsed.kind, "title": parsed.title, "year": parsed.year,
                    "season": parsed.season, "episodes": parsed.episodes,
                    "episode_title_hint": parsed.episode_title_hint}
        if parsed.kind == "episode" and parsed.season is not None and parsed.episodes:
            result = render(templates["episode"], {
                "series": parsed.title, "year": parsed.year, "original_title": parsed.title,
                "season": parsed.season, "episode": parsed.episodes[0],
                "episode_title": parsed.episode_title_hint or "Episode Name"}) + ext
        elif parsed.title:
            result = render(templates["movie"], {"title": parsed.title, "year": parsed.year,
                                                 "original_title": parsed.title}) + ext
        else:
            result = ""
        return {"detected": detected, "result": result,
                "note": "Online lookups fill in the official title and episode name when you scan."}

    def examples(self, body: dict[str, Any]) -> dict[str, Any]:
        """Example result of each naming rule, for the rules as typed (not yet saved)."""
        typed = body.get("templates") or {}
        out = {}
        for key, values in EXAMPLES.items():
            template = str(typed.get(key) or self.settings["templates"][key])
            try:
                out[key] = render(template, values)
            except (KeyError, IndexError, ValueError):
                out[key] = "(this rule has a mistake)"
        return {"examples": out}

    def browse(self, body: dict[str, Any]) -> dict[str, Any]:
        raw = str(body.get("path") or "")
        if raw == DRIVES:  # Windows: "This PC", the list of drives
            drives = [f"{letter}:\\" for letter in string.ascii_uppercase
                      if os.path.exists(f"{letter}:\\")]
            return {"path": "This PC", "parent": None,
                    "folders": [{"name": d, "path": d} for d in drives]}
        path = Path(raw or str(Path.home())).expanduser()
        if not path.is_dir():
            path = Path.home()
        path = path.resolve()
        try:
            names = sorted(
                (p.name for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")),
                key=str.casefold,
            )
        except OSError:
            names = []
        if path.parent != path:
            parent: str | None = str(path.parent)
        else:
            parent = DRIVES if os.name == "nt" else None
        return {"path": str(path), "parent": parent,
                "folders": [{"name": n, "path": str(path / n)} for n in names]}

    # ---------- movies & TV ----------
    def video_scan(self, body: dict[str, Any]) -> dict[str, Any]:
        root = self.folder(body.get("folder"))
        items = videos.scan(root)
        if not items:
            raise UserError("No video files found in that folder.")
        try:
            videos.match_all(items, self.sources())
        except ProviderError as exc:
            raise UserError(str(exc)) from exc
        videos.build_names(items, self.settings["templates"], self.settings["loose_into_folders"])
        with self.lock:
            self.video_root = root
            self.video_items = {str(i.path): i for i in items}
        self.settings.update({"last_folders": {"video": str(root)}})
        return self._video_list()

    def _video_list(self) -> dict[str, Any]:
        items = list(self.video_items.values())
        return {"root": str(self.video_root) if self.video_root else "",
                "items": [i.as_dict() for i in items]}

    def video_search(self, body: dict[str, Any]) -> dict[str, Any]:
        query = str(body.get("query") or "").strip()
        if not query:
            raise UserError("Type a name to search for.")
        year = body.get("year")
        year = int(year) if str(year or "").isdigit() else None
        kind = "tv" if body.get("kind") == "tv" else "movie"
        sid = str(body.get("service") or "auto")
        src = self.sources()
        try:
            service = src.get(sid) if sid != "auto" and ready(sid, self.settings["services"]) \
                else src.for_kind(kind)
            if service is None:
                raise UserError("Set up a movie/TV service on the Settings page first.")
            cands = service.search_tv(query, year) if kind == "tv" else service.search_movie(query, year)
        except ProviderError as exc:
            raise UserError(str(exc)) from exc
        return {"results": [c.as_dict() for c in cands], "service": service.name}

    def video_set_match(self, body: dict[str, Any]) -> dict[str, Any]:
        """Use one search result for a file, and for every file of the same show/movie."""
        item = self.video_items.get(str(body.get("id")))
        match = body.get("match")
        if item is None or not isinstance(match, dict):
            raise UserError("That file is no longer in the list. Scan again.")
        try:
            service = self.sources().get(str(match.get("provider") or "tmdb"))
        except ProviderError:
            service = None
        targets = [item]
        if body.get("apply_to_same", True):
            key = (item.title.casefold(), item.year)
            targets = [i for i in self.video_items.values()
                       if (i.title.casefold(), i.year) == key] or [item]
        for target in targets:
            if match.get("kind") == "tv" and target.season is None and target.episodes:
                target.season = 1
            videos.set_match(target, match, service, confident=True)
        videos.build_names(targets, self.settings["templates"], self.settings["loose_into_folders"])
        return self._video_list()

    def video_edit(self, body: dict[str, Any]) -> dict[str, Any]:
        """Season/episode fix, or a name typed by hand (body["override"])."""
        item = self.video_items.get(str(body.get("id")))
        if item is None:
            raise UserError("That file is no longer in the list. Scan again.")
        if "override" in body and isinstance(body["override"], dict):
            videos.set_override(item, body["override"])
        else:
            if "season" in body and str(body["season"]).isdigit():
                item.season = int(body["season"])
            if "episode" in body and str(body["episode"]).isdigit():
                item.episodes = [int(body["episode"])]
            if item.match:
                try:
                    service = self.sources().get(str(item.match.get("provider") or "tmdb"))
                except ProviderError:
                    service = None
                videos.set_match(item, item.match, service, confident=True)
        videos.build_names([item], self.settings["templates"], self.settings["loose_into_folders"])
        return self._video_list()

    def video_accept(self, body: dict[str, Any]) -> dict[str, Any]:
        """The person says a 'Check' match is right as it is."""
        for item_id in body.get("ids") or []:
            item = self.video_items.get(str(item_id))
            if item is not None and item.status == "check" and item.new_rel:
                item.status, item.reason = "ready", "Accepted by you."
        return self._video_list()

    def video_apply(self, body: dict[str, Any]) -> dict[str, Any]:
        ids = body.get("ids") or []
        if self.video_root is None or not ids:
            raise UserError("Tick at least one file to rename.")
        dest = self.folder(body.get("dest") or str(self.video_root))
        pairs: list[tuple[Path, Path]] = []
        for item_id in ids:
            item = self.video_items.get(item_id)
            if item is None or not item.new_rel:
                continue
            pairs += videos.moves_for(item, dest)
        if not pairs:
            raise UserError("None of the ticked files has a new name yet.")
        moves = [fileops.Move(a, b) for a, b in pairs]
        problems = fileops.check_moves(moves)
        if problems:
            raise UserError("Nothing was renamed:\n" + "\n".join(problems[:10]))
        result = fileops.apply_moves(moves, f"Renamed {len(ids)} video file(s)",
                                     cleanup_root=self.video_root)
        for item_id in ids:
            self.video_items.pop(item_id, None)
        return {"result": result, **self._video_list()}

    def _rename_all(self) -> None:
        templates = self.settings["templates"]
        videos.build_names(list(self.video_items.values()), templates, self.settings["loose_into_folders"])
        for book in self.book_items.values():
            books.build_name(book, templates)

    # ---------- audiobooks ----------
    def book_scan(self, body: dict[str, Any]) -> dict[str, Any]:
        root = self.folder(body.get("folder"))
        found = books.find_books(root)
        if not found:
            raise UserError("No audiobooks found in that folder.")
        for book in found:
            books.identify(book)
            books.build_name(book, self.settings["templates"])
        with self.lock:
            self.book_root = root
            self.book_items = {str(b.source): b for b in found}
        self.settings.update({"last_folders": {"books": str(root)}})
        return self._book_list()

    def _book_list(self) -> dict[str, Any]:
        templates = self.settings["templates"]
        items = []
        for b in self.book_items.values():
            row = b.as_dict()
            row.update(books.preview(b, templates))
            items.append(row)
        return {"root": str(self.book_root) if self.book_root else "", "items": items,
                "search_links": self.settings["search_links"]}

    def book_edit(self, body: dict[str, Any]) -> dict[str, Any]:
        book = self.book_items.get(str(body.get("id")))
        if book is None:
            raise UserError("That book is no longer in the list. Scan again.")
        books.apply_edits(book, body.get("fields") or {})
        books.build_name(book, self.settings["templates"])
        return self._book_list()

    def book_lookup(self, body: dict[str, Any]) -> dict[str, Any]:
        title = str(body.get("title") or "").strip()
        if not title:
            raise UserError("Type at least the book title to look it up.")
        sid = str(body.get("service") or "auto")
        src = self.sources()
        try:
            service = src.get(sid) if sid in ("google_books", "openlibrary") else src.for_kind("book")
            hits = service.search(title, str(body.get("author") or "").strip(),
                                  str(body.get("language") or "").strip())
        except ProviderError as exc:
            raise UserError(str(exc)) from exc
        return {"results": [h.as_dict() for h in hits], "service": service.name}

    def book_apply(self, body: dict[str, Any]) -> dict[str, Any]:
        ids = body.get("ids") or []
        action = body.get("action")
        if self.book_root is None or not ids:
            raise UserError("Tick at least one book.")
        if action not in ("rename", "organize"):
            raise UserError("Choose Rename files or Organize folders.")
        templates = self.settings["templates"]
        dest = self.folder(body.get("dest") or str(self.book_root)) if action == "organize" else None
        pairs: list[tuple[Path, Path]] = []
        for item_id in ids:
            book = self.book_items.get(item_id)
            if book is None:
                continue
            if action == "rename":
                pairs += [(a, b) for a, b in books.rename_moves(book, templates) if a != b]
            else:
                pairs += books.organize_moves(book, dest)
        if not pairs:
            raise UserError("Nothing to change for the ticked books.")
        moves = [fileops.Move(a, b) for a, b in pairs]
        problems = fileops.check_moves(moves)
        if problems:
            raise UserError("Nothing was changed:\n" + "\n".join(problems[:10]))
        label = (f"Renamed files of {len(ids)} audiobook(s)" if action == "rename"
                 else f"Organized {len(ids)} audiobook folder(s)")
        result = fileops.apply_moves(moves, label,
                                     cleanup_root=self.book_root if action == "organize" else None)
        # Read the folder again so the list shows the books where they are now.
        root = self.book_root
        listing = self.book_scan({"folder": str(root)}) if any(root.iterdir()) else self._book_list()
        return {"result": result, **listing}

    # ---------- MP3 -> M4B ----------
    def m4b_inspect(self, body: dict[str, Any]) -> dict[str, Any]:
        folder = self.folder(body.get("folder"))
        try:
            data = m4b.inspect(folder, self.settings["skip_words"])
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        self.settings.update({"last_folders": {"m4b": str(folder)}})
        return data

    def m4b_convert(self, body: dict[str, Any]) -> dict[str, Any]:
        folder = self.folder(body.get("folder"))
        tracks = body.get("tracks")
        if not isinstance(tracks, list) or not tracks:
            raise UserError("Open a book folder first.")
        meta = {k: str(body.get(k) or "") for k in
                ("title", "author", "narrator", "year", "series", "sequence")}
        job = m4b.start_conversion(
            folder, tracks, meta, str(body.get("output_name") or meta["title"] or folder.name),
            self.settings.backup_dir(), self.settings["m4b_bitrate"],
        )
        return {"job": job.id}

    def m4b_job(self, body: dict[str, Any]) -> dict[str, Any]:
        job = m4b.JOBS.get(str(body.get("job")))
        if job is None:
            raise UserError("Unknown conversion.")
        return {"state": job.state, "progress": job.progress, "message": job.message,
                "result": job.result}

    def quit(self, _: dict[str, Any]) -> dict[str, Any]:
        """Stop the program (the Quit button), so nothing keeps running in the background."""
        if self.on_quit is not None:
            threading.Timer(0.3, self.on_quit).start()
        return {"ok": True}

    # ---------- history ----------
    def history(self, _: dict[str, Any]) -> dict[str, Any]:
        return {"items": fileops.list_history()}

    def undo(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            result = fileops.undo(str(body.get("id")))
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        return {"result": result, "items": fileops.list_history()}


ROUTES = {
    "/api/info": "info", "/api/settings": "save_settings", "/api/browse": "browse",
    "/api/video/scan": "video_scan", "/api/video/search": "video_search",
    "/api/video/match": "video_set_match", "/api/video/edit": "video_edit",
    "/api/video/apply": "video_apply",
    "/api/books/scan": "book_scan", "/api/books/edit": "book_edit",
    "/api/books/apply": "book_apply", "/api/books/lookup": "book_lookup",
    "/api/sandbox": "sandbox", "/api/examples": "examples",
    "/api/m4b/inspect": "m4b_inspect", "/api/m4b/convert": "m4b_convert",
    "/api/m4b/job": "m4b_job",
    "/api/history": "history", "/api/undo": "undo", "/api/video/accept": "video_accept", "/api/quit": "quit",
}


def make_handler(app: App, token: str) -> type[BaseHTTPRequestHandler]:
    page = resources.files("renamarr").joinpath("web/index.html").read_bytes()
    logo = resources.files("renamarr").joinpath("web/logo.png").read_bytes()
    btc_qr = resources.files("renamarr").joinpath("web/btc-qr.png").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = "Renamarr"

        def log_message(self, fmt: str, *args: Any) -> None:  # keep the terminal quiet
            if os.environ.get("RENAMARR_DEBUG"):
                super().log_message(fmt, *args)

        def _send(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if urlparse(self.path).path in ("/", "/index.html"):
                self._send(200, page.replace(b"__TOKEN__", token.encode()), "text/html; charset=utf-8")
            elif urlparse(self.path).path in ("/logo.png", "/favicon.ico"):
                self._send(200, logo, "image/png")
            elif urlparse(self.path).path == "/btc-qr.png":
                self._send(200, btc_qr, "image/png")
            else:
                self._send(404, b"Not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            name = ROUTES.get(urlparse(self.path).path)
            if name is None:
                self._send(404, b"{}", "application/json")
                return
            # Only our own page may call the API (blocks other websites).
            if self.headers.get("X-Renamarr") != token:
                self._send(403, b'{"error":"Reload the page."}', "application/json")
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}") if length else {}
                result = getattr(app, name)(body if isinstance(body, dict) else {})
                self._send(200, json.dumps(result).encode(), "application/json")
            except UserError as exc:
                self._send(400, json.dumps({"error": str(exc)}).encode(), "application/json")
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                message = f"Something went wrong: {exc}"
                self._send(500, json.dumps({"error": message}).encode(), "application/json")

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8787, app: App | None = None,
          token: str | None = None) -> ThreadingHTTPServer:
    import secrets

    app = app or App()
    token = token or secrets.token_urlsafe(16)
    server = ThreadingHTTPServer((host, port), make_handler(app, token))
    app.on_quit = server.shutdown
    return server
