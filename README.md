# Renamerr

Open-source, cross-platform desktop media organiser and renamer.

Renamerr is being built as a graphical desktop application for organising movies, television, anime, books, and audiobooks. The initial development and testing priority is Linux Mint, with a shared codebase intended for Windows and macOS as well.

## Project status

**Early development — not ready for production use.**

The first milestone is a launchable desktop shell with a read-only media-folder scanner. It does not rename, move, delete, or edit media files.

## Development

- Python 3.12+
- PySide6 desktop interface
- SQLite for application-owned data (planned)
- Platform-specific user data paths through Platformdirs
- pytest for automated tests

Create and activate a virtual environment, then install the project with development dependencies:

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1

python -m pip install -e ".[dev]"
renamerr
```

Run the tests:

```bash
pytest
```

## Safety principles

- Scanning is read-only.
- Renaming and moving will require an explicit preview and confirmation.
- Existing files must never be overwritten.
- Operations will be journalled and designed for recovery and undo.
- A single operation will not move files across filesystem/volume boundaries.
- Technical media properties are not used to identify a title or included in output filenames.

## Supported content (planned)

- Movies and television
- Anime
- Books and audiobooks
- Plex, Jellyfin, and Audiobookshelf-friendly naming

## Licensing

The project licence has not yet been selected. No licence is implied by the public repository status.
