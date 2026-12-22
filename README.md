# Renamarr

A simple, safe renamer for **movies, TV shows and audiobooks**. Think FileBot, but simpler, with extra help for audiobooks.

- **Movies & TV:** looks every file up on TMDb and renames it, folders included.
  `Breaking Bad (2008)/Season 03/Breaking Bad - S03E07 - One Minute.mkv`
- **Audiobooks:** sorts books into the [Audiobookshelf layout](https://docs.audiobookshelf.org/docs/documentation/libraries/book-library/directory-structure).
  `Author/Series/1 - Title/` or, for a standalone book, `Author/Title/`
- **MP3 → M4B:** joins one book's MP3s into a single M4B. Each MP3 becomes a chapter. Publisher intros and outros are left out for you, and you can change that.
- **Your own names:** fix a match by hand, or type the whole name yourself (handy for non-English titles).
- **Undo:** every change is saved in History, and one click puts the files back.
- **Safe:** nothing happens until you press the button. Existing files are never overwritten. The original MP3s are moved to a backup folder, never deleted.

Renamarr runs on **Linux** (Linux Mint, Ubuntu, Debian) and **Windows 10/11**. It opens in your web browser, but it runs on your own computer, and your files never leave it.

---

## Install on Linux Mint

1. Open **Terminal** (Menu → Terminal).
2. Copy and paste this line, then press Enter:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/jeheencan-commits/Renamarr/main/install.sh | bash
   ```
3. Type your password when asked. Nothing shows while you type; that's normal.
4. Wait for **Done!**. The last line shows `Renamarr 2.0.0`.
5. Open the Menu, search for **Renamarr**, and click it. Your browser opens the app.

## Install on Windows 10 / 11

1. Press the **Start** button, type `PowerShell`, and open **Windows PowerShell**.
2. Copy and paste this line, then press Enter:
   ```powershell
   irm https://raw.githubusercontent.com/jeheencan-commits/Renamarr/main/install-windows.ps1 | iex
   ```
3. If Windows asks "Do you want to allow this app to make changes?", click **Yes**.
4. Wait for **Done!**. The last line shows `Renamarr 2.0.0`.
5. Double-click **Renamarr** on your desktop. A small black window opens (keep it open), and your browser opens the app.

> If step 2 says `winget` is not recognised, install **App Installer** from the Microsoft Store, then try again.

## First start: add a free key for movies

TV shows work right away (TVmaze needs no key). For movies, add a free TMDb key:

1. Make a free account at [themoviedb.org](https://www.themoviedb.org/signup).
2. Open [Settings → API](https://www.themoviedb.org/settings/api) and request a free **Developer** key.
3. TMDb shows an **API Key** (short) and an **API Read Access Token** (long). Either works; the short one is easiest.
4. In Renamarr, open **Settings → Online services**, paste it into the TMDb box, and press **Save**.

The app's **Help** page explains every screen and button step by step.

## Online services

| Service | For | Price | Key |
| --- | --- | --- | --- |
| [TMDb](https://www.themoviedb.org) | Movies, TV | Free | API Key or Read Access Token |
| [TVmaze](https://www.tvmaze.com) | TV | Free | None |
| [OMDb](https://www.omdbapi.com) | Movies, TV | Free key, paid plans | API key |
| [TheTVDB](https://thetvdb.com) | Movies, TV | Paid subscription | API key + subscriber PIN |
| [AniList](https://anilist.co) | Anime shows and films (names only, no episode names) | Free | None |
| [Google Books](https://books.google.com) | Audiobook names | Free | Optional |
| [Open Library](https://openlibrary.org) | Audiobook names | Free | None |

Each is used through its official public API, and only names, years and episode titles are read. You can also add your own book websites (Audible, Goodreads, and so on) under **Settings → Book websites**. Renamarr only opens those pages in your browser.

## How to use it

Every page works the same way:

1. **Choose a folder** (type it, or press **Browse…**).
2. **Check the list.** Green **Ready** rows are ticked for you. Yellow **Check** rows want a quick look. Red **Problem** rows say what's wrong.
3. Press the big button at the bottom: **Rename**, **Move** or **Make M4B**.

Use **Change match** when Renamarr picked the wrong movie or show. On the Audiobooks page, click any field to fix it. Press **Quit** (top right) when you're done.

## Change the naming rules

Open **Settings → Naming rules**. A `/` makes a folder, and words in `{curly brackets}` are filled in. Examples:

| Rule | Default |
| --- | --- |
| Movies | `{title} ({year})/{title} ({year})` |
| TV episodes | `{series} ({year})/Season {season:02}/{series} - S{season:02}E{episode:02} - {episode_title}` |
| Audiobook in a series | `{author}/{series}/{sequence} - {title}` |
| Standalone audiobook | `{author}/{title}` |

## Run it on a home server (optional)

With Docker installed on the server:

1. Download this project: `git clone https://github.com/jeheencan-commits/Renamarr && cd Renamarr`
2. Edit `docker-compose.yml` and change `/srv/media` to your media folder.
3. Start it: `docker compose up -d --build`
4. Open `http://<server-address>:8787` in a browser. Your folders are under `/media`.

Only do this on your home network. Renamarr has no password.

## Update

Run the same install line again (Linux or Windows). Your settings and history are kept.

## Licence

MIT licence, © 2026 JMZ. See [LICENSE](LICENSE). Renamarr is written from scratch. It needs no other Python packages; [FFmpeg](https://ffmpeg.org) runs as a separate program to read tags and make M4B files.

This product uses the TMDB API but is not endorsed or certified by TMDB. TV data from TVmaze (CC BY-SA 4.0). OMDb data is CC BY-NC 4.0. Anime names from AniList, used for free, non-commercial purposes.

---

## For developers

```bash
python -m pip install -e ".[dev]"
pytest        # needs ffmpeg for the audiobook tests
ruff check .
renamarr      # starts the app on http://127.0.0.1:8787
```

Code map (`src/renamarr/`):

| File | Job |
| --- | --- |
| `video_parse.py` | Reads movie and episode file names. Language tags (GERMAN, MULTi…) are never used as titles. |
| `providers/` | TMDb, TVmaze, OMDb, TheTVDB, AniList, Google Books and Open Library clients. |
| `sources.py` | Which services are set up, and which one to ask. |
| `videos.py` | Scans a folder, matches with TMDb, builds new names. |
| `books.py` | Finds audiobooks, reads tags, builds Audiobookshelf folders. |
| `m4b.py` | MP3 → M4B with chapters, intro/outro detection, backup. |
| `naming.py` | Naming rules and safe file names. |
| `fileops.py` | Moves with history and Undo. Never overwrites. |
| `server.py`, `web/index.html` | The local web page and its small API. |

Data (settings, history, MP3 backups) lives in `~/.local/share/renamarr` on Linux and `%USERPROFILE%\.local\share\renamarr` on Windows. Set `RENAMARR_DATA` to move it.
