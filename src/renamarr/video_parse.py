"""Read a movie or TV episode file name and pull out what it is.

The parser works in three steps:

1. Split the name into words (dots, underscores and spaces all count as gaps).
2. Find the episode marker (S01E02, 1x02, "Season 1 Episode 2") or a year.
3. Everything before the marker is the title. Everything after it is only
   kept as an episode-title *hint* up to the first "junk" word: a
   resolution, a source, a codec, a release group or a language tag such as
   GERMAN or MULTi. Language tags are never treated as a title.

The real episode title always comes from TMDb later; the hint is only used to
help the person recognise the file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePath

VIDEO_EXTENSIONS = frozenset(
    {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts", ".webm", ".mpg", ".mpeg"}
)
SUBTITLE_EXTENSIONS = frozenset({".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup"})

# Words that mark the end of the useful part of a file name.
_QUALITY = {
    "2160p", "1080p", "1080i", "720p", "576p", "480p", "4k", "uhd", "8k", "hd", "fhd", "sd",
    "webdl", "web", "webrip", "hdtv", "pdtv", "dsr", "bdrip", "brrip", "bluray", "bdremux",
    "remux", "dvdrip", "dvd", "dvdscr", "hdrip", "hdcam", "cam", "ts", "tc", "screener",
    "hdr", "hdr10", "hdr10plus", "dv", "dovi", "sdr", "10bit", "8bit", "12bit",
    "x264", "x265", "h264", "h265", "hevc", "avc", "av1", "xvid", "divx", "vp9",
    "aac", "ac3", "eac3", "dd", "ddp", "dd5", "ddp5", "dts", "dtshd", "truehd", "atmos",
    "flac", "mp3", "opus", "5.1", "7.1", "2.0",
    "proper", "repack", "rerip", "internal", "limited", "extended", "unrated", "uncut",
    "remastered", "directors", "imax", "complete", "readnfo", "nfo",
    "amzn", "nf", "netflix", "dsnp", "hmax", "max", "hulu", "atvp", "pcok", "pmtp", "stan",
    "itunes", "crav", "cbc",
}
# Language and subtitle tags. These caused show names like "German" before.
LANGUAGE_TAGS = {
    "german", "deutsch", "ger", "french", "fre", "fra", "truefrench", "vf", "vff", "vfq",
    "vostfr", "vost", "english", "eng", "spanish", "spa", "esp", "castellano", "latino",
    "italian", "ita", "portuguese", "por", "dutch", "nl", "flemish", "polish", "pl",
    "russian", "rus", "ukrainian", "ukr", "japanese", "jpn", "jap", "korean", "kor",
    "chinese", "chi", "mandarin", "cantonese", "hindi", "hin", "tamil", "telugu", "arabic",
    "turkish", "tur", "swedish", "swe", "norwegian", "nor", "danish", "dan", "finnish",
    "fin", "nordic", "czech", "cze", "hungarian", "hun", "greek", "hebrew", "thai",
    "multi", "multisubs", "multisub", "dual", "dualaudio", "dl", "dubbed", "dub",
    "subbed", "sub", "subs", "hardsub", "softsub", "ac3d", "ld", "md", "line",
}
JUNK_WORDS = _QUALITY | LANGUAGE_TAGS

_SPLIT_RE = re.compile(r"[\s._]+")
_SXXEXX_RE = re.compile(
    r"(?i)\bS(?P<season>\d{1,2})[\s._-]*E(?P<ep>\d{1,3})"
    r"(?:(?:[\s._-]*-?[\s._-]*E|-)(?P<end>\d{1,3}))?\b"
)
_NXNN_RE = re.compile(r"(?i)(?<![\dx])(?P<season>\d{1,2})x(?P<ep>\d{2,3})(?:-(?P<end>\d{2,3}))?\b")
_LONG_RE = re.compile(
    r"(?i)\bseason[\s._-]*(?P<season>\d{1,2})[\s._-]*(?:episode|ep)[\s._-]*(?P<ep>\d{1,3})\b"
)
_EP_ONLY_RE = re.compile(r"(?i)^(?:e|ep|episode)?[\s._-]*(?P<ep>\d{1,3})\b")
# Anime release style: "[Group] Show Name - 05 (1080p) [ABCD1234]". Only used when the
# name starts with a [group] tag, so "Movie - 2049" style names are never mistaken for episodes.
_ANIME_RE = re.compile(
    r"^\s*\[[^\]]+\]\s*(?P<title>.+?)\s+-\s+(?P<ep>\d{1,4})(?:v\d)?(?:-(?P<end>\d{1,4}))?(?=\s*(?:[\[(]|$))"
)
_YEAR_RE = re.compile(r"(?<![\d])(?:19[2-9]\d|20[0-4]\d)(?![\d])")
_SEASON_FOLDER_RE = re.compile(r"(?i)^(?:season|series|staffel|saison|s)[\s._-]*(\d{1,2})$")
_BRACKETS_RE = re.compile(r"\[[^\]]*\]|\{[^}]*\}")
_GROUP_SUFFIX_RE = re.compile(r"-[A-Za-z0-9]{2,12}$")


@dataclass
class ParsedVideo:
    """What a file name says about itself."""

    kind: str  # "movie", "episode" or "unknown"
    title: str
    year: int | None = None
    season: int | None = None
    episodes: list[int] = field(default_factory=list)
    episode_title_hint: str = ""
    notes: list[str] = field(default_factory=list)


def _clean_words(text: str) -> list[str]:
    text = _BRACKETS_RE.sub(" ", text)
    text = re.sub(r"\((?:[^)]*?(?:p|bit|x26\d)[^)]*)\)", " ", text)
    return [w for w in _SPLIT_RE.split(text) if w]


def _is_junk(word: str) -> bool:
    w = word.strip("()[]-").casefold()
    if not w:
        return False
    if w in JUNK_WORDS:
        return True
    w2 = w.replace("-", "").replace("+", "plus")
    if w2 in JUNK_WORDS:
        return True
    # DDP5.1, AAC2.0, H.264 and similar get split at the dot; catch the prefix.
    return bool(re.fullmatch(r"(?:ddp?|aac|ac3|eac3|dts|h)\d*", w))


def _title_from_words(words: list[str]) -> str:
    """Join words until the first junk word."""
    kept: list[str] = []
    for word in words:
        if _is_junk(word):
            break
        kept.append(word)
    text = " ".join(kept)
    text = _GROUP_SUFFIX_RE.sub("", text) if len(kept) > 1 else text
    return tidy_title(text)


def tidy_title(text: str) -> str:
    text = re.sub(r"\s+", " ", text.replace("_", " ").replace(".", " "))
    text = text.strip(" -–—:()[]")
    # "the.office.us" -> "The Office Us" only when the name is all lower-case.
    if text and text == text.lower():
        text = " ".join(w[:1].upper() + w[1:] for w in text.split(" "))
    return text


def _strip_hint(text: str) -> str:
    words = _clean_words(text)
    # A release group often follows a dash at the very end: "...-NTb".
    hint = _title_from_words(words)
    if re.fullmatch(r"(?i)(?:19|20)\d{2}", hint):
        return ""
    return hint


def parse_video_name(filename: str, parent_folders: tuple[str, ...] = ()) -> ParsedVideo:
    """Work out whether a file is a movie or an episode, and what it is called.

    ``parent_folders`` are the folder names above the file, closest first. They
    fill in a missing show name or season ("Show/Season 2/05.mkv").
    """
    stem = PurePath(filename).stem
    for pattern in (_SXXEXX_RE, _NXNN_RE, _LONG_RE):
        match = pattern.search(stem)
        if match:
            return _episode_from_match(stem, match, parent_folders)

    anime = _ANIME_RE.match(stem)
    if anime and not _YEAR_RE.fullmatch(anime.group("ep")):
        show = _title_from_words(_clean_words(anime.group("title")))
        episodes = [int(anime.group("ep"))]
        end = anime.group("end")
        if end and int(end) > episodes[0]:
            episodes = list(range(episodes[0], int(end) + 1))
        folder = _SEASON_FOLDER_RE.match(parent_folders[0].strip()) if parent_folders else None
        season = int(folder.group(1)) if folder else 1
        return ParsedVideo("episode", show, None, season, episodes, "",
                           ["Anime-style name: episode number read from after the ' - '. Season set to "
                            f"{season}; use 'Fix episode' if that's wrong."])

    folder_season = None
    if parent_folders:
        m = _SEASON_FOLDER_RE.match(parent_folders[0].strip())
        if m:
            folder_season = int(m.group(1))
    if folder_season is not None:
        ep = _EP_ONLY_RE.match(stem.strip())
        if ep:
            show = _show_from_folders(parent_folders[1:])
            rest = stem[ep.end():]
            return ParsedVideo(
                "episode", show, None, folder_season, [int(ep.group("ep"))],
                _strip_hint(rest), ["Season taken from the folder name."],
            )

    return _movie(stem, parent_folders)


def _show_from_folders(folders: tuple[str, ...]) -> str:
    for name in folders:
        if _SEASON_FOLDER_RE.match(name.strip()):
            continue
        words = _clean_words(name)
        title = _title_from_words([w for w in words if not _YEAR_RE.fullmatch(w.strip("()"))])
        if title:
            return title
    return ""


def _episode_from_match(stem: str, match: re.Match[str], folders: tuple[str, ...]) -> ParsedVideo:
    before = stem[: match.start()]
    after = stem[match.end():]
    words = _clean_words(before)
    year = None
    title_words: list[str] = []
    for word in words:
        bare = word.strip("()")
        if _YEAR_RE.fullmatch(bare) and title_words:
            year = int(bare)
            continue
        title_words.append(word)
    show = _title_from_words(title_words)
    notes: list[str] = []
    if not show:
        show = _show_from_folders(folders)
        if show:
            notes.append("Show name taken from the folder name.")
    episodes = [int(match.group("ep"))]
    end = match.groupdict().get("end")
    if end and int(end) > episodes[0]:
        episodes = list(range(episodes[0], int(end) + 1))
    return ParsedVideo(
        "episode", show, year, int(match.group("season")), episodes, _strip_hint(after), notes
    )


def _movie(stem: str, folders: tuple[str, ...]) -> ParsedVideo:
    words = _clean_words(stem)
    # The year is the last year-looking word before the junk starts, so
    # "Blade Runner 2049 (2017)" keeps 2049 in the title. A year as the very
    # first word is part of the title ("2001 A Space Odyssey 1968").
    useful: list[str] = []
    for word in words:
        if _is_junk(word):
            break
        useful.append(word)
    year = None
    title_words = useful
    for index in range(len(useful) - 1, 0, -1):
        bare = useful[index].strip("()")
        if _YEAR_RE.fullmatch(bare):
            year = int(bare)
            title_words = useful[:index]
            break
    title = tidy_title(" ".join(title_words))
    notes: list[str] = []
    if year is None and folders:
        folder_words = _clean_words(folders[0])
        for word in folder_words:
            bare = word.strip("()")
            if _YEAR_RE.fullmatch(bare):
                year = int(bare)
                notes.append("Year taken from the folder name.")
                break
    kind = "movie" if title else "unknown"
    if not title:
        notes.append("No title found in the file name.")
    return ParsedVideo(kind, title, year, notes=notes)
