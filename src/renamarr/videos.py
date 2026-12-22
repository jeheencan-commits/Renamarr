"""Movies and TV: scan a folder, look every file up on TMDb, and propose new names."""

from __future__ import annotations

import difflib
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from renamarr.naming import render
from renamarr.tmdb import TMDb, TMDbError
from renamarr.video_parse import SUBTITLE_EXTENSIONS, VIDEO_EXTENSIONS, parse_video_name

SKIP_DIRS = {"sample", "samples", "extras", "featurettes", "@eadir", ".trash", "lost+found"}


@dataclass
class VideoItem:
    path: Path
    root: Path
    kind: str
    title: str
    year: int | None
    season: int | None
    episodes: list[int]
    hint: str
    notes: list[str] = field(default_factory=list)
    match: dict[str, Any] | None = None
    episode_titles: list[str] = field(default_factory=list)
    status: str = "problem"  # ready / check / problem
    reason: str = ""
    new_rel: str = ""
    subtitles: list[Path] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        new_name = self.new_rel.rsplit("/", 1)[-1] if self.new_rel else ""
        return {
            "id": str(self.path), "current": str(self.path.relative_to(self.root)),
            "kind": self.kind, "title": self.title, "year": self.year,
            "season": self.season, "episodes": self.episodes, "hint": self.hint,
            "match": self.match, "episode_titles": self.episode_titles,
            "status": self.status, "reason": self.reason, "new": self.new_rel,
            "new_name": new_name, "subtitles": [s.name for s in self.subtitles],
            "notes": self.notes,
        }


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.casefold().replace("&", "and")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"^(the|a|an) ", "", text.strip())
    return text.strip()


def similarity(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def pick_best(title: str, year: int | None, candidates: list) -> tuple[Any, float]:
    best, best_score = None, 0.0
    for index, cand in enumerate(candidates):
        score = max(similarity(title, cand.title), similarity(title, cand.original_title or ""))
        if year and cand.year:
            if cand.year == year:
                score += 0.15
            elif abs(cand.year - year) == 1:
                score += 0.05
            else:
                score -= 0.2
        score -= index * 0.01  # TMDb's own ranking breaks ties
        if score > best_score:
            best, best_score = cand, score
    return best, best_score


def find_videos(root: Path) -> list[Path]:
    found = []
    for path in sorted(root.rglob("*")):
        if any(part.casefold() in SKIP_DIRS for part in path.relative_to(root).parts[:-1]):
            continue
        if path.is_file() and path.suffix.casefold() in VIDEO_EXTENSIONS:
            if "sample" in path.stem.casefold() and path.stat().st_size < 300 * 1024 * 1024:
                continue
            found.append(path)
    return found


def _subtitles_for(video: Path) -> list[Path]:
    subs = []
    for sibling in video.parent.iterdir():
        if sibling.suffix.casefold() in SUBTITLE_EXTENSIONS and (
            sibling.stem == video.stem or sibling.stem.startswith(video.stem + ".")
        ):
            subs.append(sibling)
    return sorted(subs)


def scan(root: Path) -> list[VideoItem]:
    items = []
    for path in find_videos(root):
        folders = tuple(reversed(path.relative_to(root).parts[:-1]))
        if not folders and path.parent != root:
            folders = (path.parent.name,)
        parsed = parse_video_name(path.name, folders)
        items.append(VideoItem(
            path, root, parsed.kind, parsed.title, parsed.year, parsed.season,
            parsed.episodes, parsed.episode_title_hint, parsed.notes,
            subtitles=_subtitles_for(path),
        ))
    return items


def match_all(items: list[VideoItem], client: TMDb | None) -> None:
    """Look each distinct movie or show up once, then fill every file."""
    if client is None:
        for item in items:
            item.status, item.reason = "problem", "Add your free TMDb key on the Settings page."
        return
    keys = {(i.kind, _norm(i.title), i.year) for i in items if i.title and i.kind != "unknown"}

    def lookup(key: tuple[str, str, int | None]) -> tuple[Any, Any]:
        kind, _, year = key
        sample = next(i for i in items if (i.kind, _norm(i.title), i.year) == key)
        try:
            if kind == "movie":
                cands = client.search_movie(sample.title, year)
            else:
                cands = client.search_tv(sample.title, year)
        except TMDbError as exc:
            return key, exc
        return key, (cands, pick_best(sample.title, year, cands))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(lookup, keys))

    for item in items:
        if not item.title or item.kind == "unknown":
            item.status, item.reason = "problem", "Couldn't read a title from this file name."
            continue
        found = results.get((item.kind, _norm(item.title), item.year))
        if isinstance(found, Exception):
            item.status, item.reason = "problem", str(found)
            continue
        cands, (best, score) = found
        if best is None:
            item.status = "problem"
            item.reason = "Not found on TMDb. Use 'Change match' to search by hand."
            continue
        set_match(item, best.as_dict(), client, confident=score >= 0.85)


def set_match(item: VideoItem, match: dict[str, Any], client: TMDb | None,
              confident: bool = True) -> None:
    item.match = match
    item.episode_titles = []
    if match["kind"] == "tv":
        item.kind = "episode"
        if item.season is None or not item.episodes:
            item.status, item.reason = "problem", "No season or episode number in the file name."
            return
        names: dict[int, str] = {}
        if client is not None:
            try:
                names = client.season_episodes(match["id"], item.season)
            except TMDbError as exc:
                item.status, item.reason = "problem", str(exc)
                return
        missing = [e for e in item.episodes if not names.get(e)]
        item.episode_titles = [names.get(e, "") for e in item.episodes]
        if missing:
            item.status = "check"
            item.reason = (
                f"TMDb has no name for episode {missing[0]} of season {item.season}. "
                "The file will be named without an episode title."
            )
        else:
            item.status = "ready" if confident else "check"
            item.reason = "" if confident else "Best guess. Check the show is right."
    else:
        item.kind = "movie"
        item.status = "ready" if confident else "check"
        item.reason = "" if confident else "Best guess. Check the movie is right."
        if match.get("year") is None:
            item.status, item.reason = "check", "TMDb has no release year for this movie."


def _episode_title(titles: list[str]) -> str:
    titles = [t for t in titles if t]
    if not titles:
        return ""
    # "Part 1" / "Part 2" of the same name collapse into one.
    base = {re.sub(r"\s*\(\d+\)$|\s*,?\s*Part \w+$", "", t) for t in titles}
    if len(base) == 1 and len(titles) > 1:
        return base.pop()
    return " & ".join(titles)


def build_names(items: list[VideoItem], templates: dict[str, str]) -> None:
    for item in items:
        item.new_rel = ""
        if not item.match or item.status == "problem":
            continue
        ext = item.path.suffix.lower()
        if item.kind == "movie":
            rel = render(templates["movie"], {"title": item.match["title"], "year": item.match.get("year")})
        else:
            episode = item.episodes[0]
            values = {
                "series": item.match["title"], "year": item.match.get("year"),
                "season": item.season, "episode": episode,
                "episode_title": _episode_title(item.episode_titles),
            }
            rel = render(templates["episode"], values)
            if len(item.episodes) > 1:
                rel = re.sub(
                    rf"E{episode:02d}(?!\d)", f"E{episode:02d}-E{item.episodes[-1]:02d}", rel, count=1
                )
        item.new_rel = rel + ext


def moves_for(item: VideoItem, dest_root: Path) -> list[tuple[Path, Path]]:
    if not item.new_rel:
        return []
    target = dest_root / item.new_rel
    pairs = [(item.path, target)]
    for sub in item.subtitles:
        if not sub.exists():
            continue
        extra = sub.name[len(item.path.stem):]  # ".en.srt", ".forced.srt" ...
        pairs.append((sub, target.with_name(target.stem + extra)))
    return pairs
