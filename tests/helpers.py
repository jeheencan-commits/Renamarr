import subprocess
from pathlib import Path


def make_mp3(path: Path, seconds: float, title: str = "", album: str = "", artist: str = "",
             extra: dict | None = None) -> Path:
    """A real, tiny MP3 made by ffmpeg, with optional ID3 tags."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
           f"sine=frequency=440:duration={seconds}", "-ac", "1", "-b:a", "32k"]
    for key, value in {"title": title, "album": album, "artist": artist, **(extra or {})}.items():
        if value:
            cmd += ["-metadata", f"{key}={value}"]
    subprocess.run(cmd + [str(path)], check=True)
    return path
