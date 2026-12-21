"""Join a book's MP3 files into one M4B audiobook with chapters.

- Each included MP3 becomes one chapter, in the order the person confirms.
- Tracks that look like a publisher intro or outro are suggested for skipping;
  the person makes the final choice.
- Nothing is deleted. The original MP3s (skipped ones too) are moved to the
  backup folder in one undoable batch, together with placing the new M4B.

Needs ffmpeg and ffprobe. Linux Mint: ``sudo apt install ffmpeg``.
Windows: ``winget install Gyan.FFmpeg``.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from renamerr import fileops
from renamerr.books import Book, identify
from renamerr.naming import clean_part

CONVERTIBLE = frozenset({".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wma", ".wav"})
COVER_NAMES = ("cover", "folder", "front", "poster")


def ffmpeg_ok() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def natural_key(text: str) -> list[Any]:
    """Sort "Track 2" before "Track 10"."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.casefold()) for t in re.split(r"(\d+)", text)]


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    try:
        return float(json.loads(out.stdout)["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        return 0.0


def chapter_title(path: Path, tag_title: str, book_title: str, number: int) -> str:
    title = tag_title.strip()
    plain = re.sub(r"[\W_]+", "", title.casefold())
    if not title or plain == re.sub(r"[\W_]+", "", book_title.casefold()) or plain.isdigit():
        title = path.stem
    # Drop leading track numbers and the book title from "03 - Book Title - Chapter 2".
    title = re.sub(r"^\s*(?:track\s*)?\d{1,4}\s*[-._)]*\s*", "", title, flags=re.I)
    if book_title:
        title = re.sub(rf"^{re.escape(book_title)}\s*[-:_]+\s*", "", title, flags=re.I)
    title = title.replace("_", " ").strip(" -.")
    return title or f"Chapter {number}"


def looks_like_extra(title: str, filename: str, duration: float, position: str,
                     skip_words: list[str]) -> str:
    """Why a track might be a publisher intro/outro, or '' if it looks like the book."""
    text = f"{title} {filename}".casefold()
    for word in skip_words:
        if re.search(rf"(?<![a-z]){re.escape(word.casefold())}(?![a-z])", text):
            return f"name mentions \u201c{word}\u201d"
    if position in {"first", "last"} and 0 < duration < 45:
        return f"very short {position} track ({int(duration)} s)"
    return ""


def inspect(folder: Path, skip_words: list[str]) -> dict[str, Any]:
    if not folder.is_dir():
        raise ValueError("That folder doesn't exist.")
    files = sorted(
        (p for p in folder.rglob("*") if p.is_file() and p.suffix.casefold() in CONVERTIBLE),
        key=lambda p: natural_key(p.relative_to(folder).as_posix()),
    )
    if not files:
        raise ValueError("No MP3 (or other audio) files in this folder.")
    # Same detective work as the Audiobooks page: tags first, then folder names.
    book = Book(folder, folder.parent, files)
    identify(book)
    book_title = book.title or folder.name
    tracks = []
    for index, path in enumerate(files):
        tag_title = ""
        try:
            import mutagen
            audio = mutagen.File(path, easy=True)
            if audio is not None and audio.tags is not None:
                tag_title = (audio.tags.get("title") or [""])[0]
        except Exception:  # noqa: BLE001
            tag_title = ""
        duration = probe_duration(path) if ffmpeg_ok() else 0.0
        position = "first" if index == 0 else "last" if index == len(files) - 1 else "middle"
        title = chapter_title(path, tag_title, book_title, index + 1)
        why = looks_like_extra(title, path.name, duration, position, skip_words)
        tracks.append({
            "path": str(path), "name": str(path.relative_to(folder)), "title": title,
            "duration": round(duration, 2), "include": not why, "skip_reason": why,
        })
    return {
        "folder": str(folder), "title": book_title,
        "author": book.author, "narrator": book.narrator, "year": book.year,
        "series": book.series, "sequence": book.sequence,
        "tracks": tracks, "ffmpeg": ffmpeg_ok(),
        "output_name": clean_part(book_title) + ".m4b",
    }


def ffmetadata(chapters: list[tuple[str, float]], meta: dict[str, str]) -> str:
    def esc(value: str) -> str:
        return re.sub(r"([=;#\\\n])", r"\\\1", value)

    lines = [";FFMETADATA1"]
    mapping = {
        "title": meta.get("title"), "album": meta.get("title"), "artist": meta.get("author"),
        "album_artist": meta.get("author"), "composer": meta.get("narrator"),
        "date": meta.get("year"), "genre": "Audiobook",
    }
    if meta.get("series"):
        mapping["show"] = meta["series"]
        mapping["grouping"] = (
            f"{meta['series']}, Book {meta['sequence']}" if meta.get("sequence") else meta["series"]
        )
    for key, value in mapping.items():
        if value:
            lines.append(f"{key}={esc(str(value))}")
    start = 0.0
    for title, duration in chapters:
        end = start + duration
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}",
                  f"END={int(end * 1000)}", f"title={esc(title)}"]
        start = end
    return "\n".join(lines) + "\n"


def find_cover(folder: Path, first_track: Path, workdir: Path) -> Path | None:
    for path in sorted(folder.iterdir()):
        if path.suffix.casefold() in {".jpg", ".jpeg", ".png"} and \
                path.stem.casefold() in COVER_NAMES:
            return path
    images = [p for p in folder.iterdir() if p.suffix.casefold() in {".jpg", ".jpeg", ".png"}]
    if len(images) == 1:
        return images[0]
    out = workdir / "cover.jpg"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(first_track), "-an", "-frames:v", "1", str(out)],
        capture_output=True, timeout=60, check=False,
    )
    return out if out.exists() and out.stat().st_size > 0 else None


@dataclass
class Job:
    id: str
    state: str = "waiting"  # waiting / converting / checking / done / failed
    progress: float = 0.0
    message: str = ""
    result: dict[str, Any] | None = None


JOBS: dict[str, Job] = {}


def start_conversion(folder: Path, tracks: list[dict[str, Any]], meta: dict[str, str],
                     output_name: str, backup_root: Path, bitrate: str = "64k") -> Job:
    job = Job(uuid.uuid4().hex[:10])
    JOBS[job.id] = job
    thread = threading.Thread(
        target=_run, args=(job, folder, tracks, meta, output_name, backup_root, bitrate), daemon=True
    )
    thread.start()
    return job


def convert(folder: Path, tracks: list[dict[str, Any]], meta: dict[str, str], output_name: str,
            backup_root: Path, bitrate: str = "64k") -> Job:
    """Same as start_conversion, but waits. Used by tests and the command line."""
    job = Job(uuid.uuid4().hex[:10])
    _run(job, folder, tracks, meta, output_name, backup_root, bitrate)
    return job


def _run(job: Job, folder: Path, tracks: list[dict[str, Any]], meta: dict[str, str],
         output_name: str, backup_root: Path, bitrate: str) -> None:
    try:
        _convert(job, folder, tracks, meta, output_name, backup_root, bitrate)
    except Exception as exc:  # noqa: BLE001 - show any failure on the page
        job.state, job.message = "failed", str(exc)


def _convert(job: Job, folder: Path, tracks: list[dict[str, Any]], meta: dict[str, str],
             output_name: str, backup_root: Path, bitrate: str) -> None:
    if not ffmpeg_ok():
        raise RuntimeError(
            "ffmpeg is not installed. Linux: sudo apt install ffmpeg. Windows: winget install Gyan.FFmpeg"
        )
    folder = folder.resolve()
    all_paths = [Path(t["path"]).resolve() for t in tracks]
    for path in all_paths:
        if folder not in path.parents or not path.is_file():
            raise ValueError(f"'{path.name}' is not in this book folder any more.")
    included = [(Path(t["path"]).resolve(), (t.get("title") or "").strip()) for t in tracks
                if t.get("include")]
    if not included:
        raise ValueError("Choose at least one track to include.")
    name = clean_part(output_name.removesuffix(".m4b")) or "Audiobook"
    final = folder / f"{name}.m4b"
    if final.exists():
        raise ValueError(f"'{final.name}' already exists in this folder.")
    if not re.fullmatch(r"\d{2,3}k", bitrate):
        bitrate = "64k"

    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = backup_root / f"{clean_part(folder.name)} ({stamp})"
    work = Path(tempfile.mkdtemp(prefix="renamerr-", dir=backup_root))
    job.state, job.message = "converting", "Measuring tracks…"
    durations = [probe_duration(p) for p, _ in included]
    if any(d <= 0 for d in durations):
        bad = included[durations.index(next(d for d in durations if d <= 0))][0]
        raise ValueError(f"Could not read the length of '{bad.name}'. Is it a damaged file?")
    total = sum(durations)
    chapters = [(title or f"Chapter {i + 1}", d) for i, ((_, title), d) in
                enumerate(zip(included, durations, strict=True))]

    listing = work / "tracks.txt"
    listing.write_text(
        "".join("file '" + p.as_posix().replace("'", "'\\''") + "'\n" for p, _ in included), "utf-8"
    )
    meta_file = work / "chapters.txt"
    meta_file.write_text(ffmetadata(chapters, meta), "utf-8")
    cover = find_cover(folder, included[0][0], work)
    out_tmp = work / f"{name}.m4b"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
           "-i", str(meta_file)]
    if cover:
        cmd += ["-i", str(cover)]
    cmd += ["-map", "0:a", "-map_metadata", "1", "-map_chapters", "1"]
    if cover:
        cmd += ["-map", "2:v", "-c:v", "mjpeg" if cover.suffix.casefold() != ".png" else "png",
                "-disposition:v", "attached_pic"]
    cmd += ["-c:a", "aac", "-b:a", bitrate, "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats", "-f", "mp4", str(out_tmp)]
    job.message = f"Joining {len(included)} tracks…"
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.stdout is not None
    for line in proc.stdout:
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            try:
                done = int(line.split("=", 1)[1]) / 1_000_000
                job.progress = min(0.99, done / total) if total else 0.0
            except ValueError:
                pass
    err = proc.stderr.read() if proc.stderr else ""
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed: " + (err.strip().splitlines() or ["unknown error"])[-1])

    job.state, job.message = "checking", "Checking the new file…"
    length = probe_duration(out_tmp)
    if abs(length - total) > max(3.0, total * 0.01):
        raise RuntimeError(
            f"The new file is {int(length)} s long but the tracks add up to {int(total)} s. "
            "Nothing was moved; your MP3s are untouched."
        )
    found = subprocess.run(
        ["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(out_tmp)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    chapter_count = len(json.loads(found.stdout or "{}").get("chapters", []))
    if chapter_count != len(chapters):
        raise RuntimeError("The chapters didn't come out right. Nothing was moved.")

    # One undoable batch: put the new book in place, move every original to the backup.
    moves = [fileops.Move(out_tmp, final)]
    moves += [fileops.Move(p, backup / p.relative_to(folder)) for p in all_paths]
    result = fileops.apply_moves(moves, f"Made '{final.name}' ({len(chapters)} chapters)")
    shutil.rmtree(work, ignore_errors=True)
    job.state, job.progress = "done", 1.0
    job.message = (
        f"Done: {final.name} with {len(chapters)} chapters. "
        f"Original files moved to {backup}."
    )
    job.result = {"file": str(final), "chapters": len(chapters), "backup": str(backup),
                  "batch": result["id"], "errors": result["errors"]}
