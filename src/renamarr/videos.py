"""Movies and TV: scan a folder, look every file up online, and propose new names."""

from __future__ import annotations

import difflib
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from renamarr.naming import clean_part, render
from renamarr.providers.base import ProviderError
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
    # What the person typed by hand. Wins over the online match.
    override: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        new_name = self.new_rel.rsplit("/", 1)[-1] if self.new_rel else ""
        return {
            "id": str(self.path), "current": str(self.path.relative_to(self.root)),
            "kind": self.kind, "title": self.title, "year": self.year,
            "season": self.season, "episodes": self.episodes, "hint": self.hint,
            "match": self.match, "episode_titles": self.episode_titles,
            "status": self.status, "reason": self.reason, "new": self.new_rel,
            "new_name": new_name, "subtitles": [s.name for s in self.subtitles],
            "notes": self.notes, "override": self.override,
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
        score -= index * 0.01  # the service's own ranking breaks ties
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


def match_all(items: list[VideoItem], sources: Any) -> None:
    """Look each distinct movie or show up once, then fill every file.

    ``sources`` answers ``for_kind("movie"|"tv")`` with a service, or None.
    """
    keys = {(i.kind, _norm(i.title), i.year) for i in items if i.title and i.kind != "unknown"}

    def lookup(key: tuple[str, str, int | None]) -> tuple[Any, Any]:
        kind, _, year = key
        sample = next(i for i in items if (i.kind, _norm(i.title), i.year) == key)
        service = sources.for_kind("movie" if kind == "movie" else "tv") if sources else None
        if service is None:
            return key, ProviderError("Add a free key for a movie/TV service on the Settings page.")
        try:
            if kind == "movie":
                cands = service.search_movie(sample.title, year)
            else:
                cands = service.search_tv(sample.title, year)
        except ProviderError as exc:
            return key, exc
        return key, (service, cands, pick_best(sample.title, year, cands))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(lookup, keys))

    for item in items:
        if not item.title or item.kind == "unknown":
            item.status = "problem"
            item.reason = "Couldn't read a title from this file name. Use 'Change match' or 'Type name'."
            continue
        found = results.get((item.kind, _norm(item.title), item.year))
        if isinstance(found, Exception):
            item.status, item.reason = "problem", str(found)
            continue
        service, _cands, (best, score) = found
        if best is None:
            item.status = "problem"
            item.reason = f"Not found on {service.name}. Use 'Change match' or 'Type name'."
            continue
        set_match(item, best.as_dict(), service, confident=score >= 0.85)


def set_match(item: VideoItem, match: dict[str, Any], service: Any, confident: bool = True) -> None:
    item.match = match
    item.episode_titles = []
    if match["kind"] == "tv":
        item.kind = "episode"
        if item.season is None or not item.episodes:
            item.status = "problem"
            item.reason = "No season or episode number in the file name. Use 'Fix episode'."
            return
        names: dict[int, str] = {}
        if service is not None:
            try:
                names = service.season_episodes(match["id"], item.season)
            except ProviderError as exc:
                item.status, item.reason = "problem", str(exc)
                return
        missing = [e for e in item.episodes if not names.get(e)]
        item.episode_titles = [names.get(e, "") for e in item.episodes]
        if missing:
            item.status = "check"
            item.reason = (
                f"No name found for episode {missing[0]} of season {item.season}. "
                "It will be named without an episode title, or use 'Type name'."
            )
        else:
            item.status = "ready" if confident else "check"
            item.reason = "" if confident else "Best guess. Check the show is right."
    else:
        item.kind = "movie"
        item.status = "ready" if confident else "check"
        item.reason = "" if confident else "Best guess. Check the movie is right."
        if match.get("year") is None:
            item.status, item.reason = "check", "No release year found for this movie."
    if item.override:
        item.status, item.reason = "ready", "Name set by you."


def set_override(item: VideoItem, values: dict[str, Any]) -> None:
    """Save what the person typed. Empty values mean 'use the online name'."""
    clean: dict[str, Any] = {}
    for key in ("title", "original_title", "episode_title", "custom"):
        text = str(values.get(key) or "").strip()
        if text:
            clean[key] = text
    for key in ("year", "season", "episode"):
        text = str(values.get(key) or "").strip()
        if text.isdigit():
            clean[key] = int(text)
    if values.get("kind") in ("movie", "episode"):
        clean["kind"] = values["kind"]
    item.override = clean
    if "season" in clean:
        item.season = clean["season"]
    if "episode" in clean:
        item.episodes = [clean["episode"]]
    if clean.get("kind"):
        item.kind = clean["kind"]
    if clean:
        item.status, item.reason = "ready", "Name set by you."
    elif not item.match:
        item.status, item.reason = "problem", "Not matched yet."


def _episode_title(titles: list[str]) -> str:
    titles = [t for t in titles if t]
    if not titles:
        return ""
    # "Part 1" / "Part 2" of the same name collapse into one.
    base = {re.sub(r"\s*\(\d+\)$|\s*,?\s*Part \w+$", "", t) for t in titles}
    if len(base) == 1 and len(titles) > 1:
        return base.pop()
    return " & ".join(titles)


def is_loose(item: VideoItem) -> bool:
    """True when the file sits straight in the folder the person picked, not in a subfolder."""
    return item.path.parent == item.root


def build_names(items: list[VideoItem], templates: dict[str, str], loose_into_folders: bool = False) -> None:
    """Work out each file's new place. Loose files only get a new file name unless
    ``loose_into_folders`` is on; files already in a folder follow the naming rule's folders."""
    for item in items:
        item.new_rel = ""
        o = item.override
        ext = item.path.suffix.lower()
        if o.get("custom"):
            parts = [clean_part(p) for p in o["custom"].replace("\\", "/").split("/")]
            rel = "/".join(p for p in parts if p)
            if rel.lower().endswith(ext):
                rel = rel[: -len(ext)]
            item.new_rel = rel + ext if rel else ""
            continue
        match = item.match or {}
        title = o.get("title") or match.get("title")
        if not title or (item.status == "problem" and not o):
            continue
        year = o.get("year") or match.get("year")
        original = o.get("original_title") or match.get("original_title") or ""
        if item.kind == "movie":
            rel = render(templates["movie"], {"title": title, "year": year, "original_title": original})
        else:
            if item.season is None or not item.episodes:
                continue
            episode = item.episodes[0]
            values = {
                "series": title, "year": year, "original_title": original,
                "season": item.season, "episode": episode,
                "episode_title": o.get("episode_title") or _episode_title(item.episode_titles),
            }
            rel = render(templates["episode"], values)
            if len(item.episodes) > 1:
                rel = re.sub(
                    rf"E{episode:02d}(?!\d)", f"E{episode:02d}-E{item.episodes[-1]:02d}", rel, count=1
                )
        if not loose_into_folders and is_loose(item):
            rel = rel.rsplit("/", 1)[-1]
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
