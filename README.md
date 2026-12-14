# Renamerr

Open-source, cross-platform desktop media organiser and renamer.

Renamerr is a graphical desktop application for organising movies, television, anime, books, and audiobooks. Linux Mint is the first implementation and acceptance target. Windows and macOS are planned targets using the same Python/PySide6 codebase; they are not supported release targets until native packages and acceptance tests pass.

## Project status

**Active development — not yet a production release.**

The project has progressed beyond the initial scanner prototype. The current codebase includes the naming and filesystem safety core, media scanning and parsing, TMDb matching and episode verification, book/audiobook metadata workflows, Library Audit, Folder Tree Builder, Structure Check, and reversible filesystem operations.

### Milestone tracking

This table is a progress summary, not a replacement for the approved developer handover plan. The handover plan remains the authority for requirements, milestone order, and each Definition of Done.

| Milestone | Current status |
| --- | --- |
| M0–M6 | Foundational implementation is present; the current handover progress section does not contain individual M0–M6 sign-offs, so these are not represented as formally verified here |
| M7 — Library Audit | AU001–AU005, fix previews, completeness report, and shared Undo integration implemented; T1 and T5 waived by the project owner |
| M8 — Books and audiobooks | Core implementation and automated book/audiobook tests complete; live ABS checks T2/T3 waived as untestable without an accessible ABS instance. Formats are documented as unverified against a live server. |
| M9 — Folder Tree Builder and Structure Check | Core implementation and automated tree/Undo tests complete. Project owner manually verified that the planned folder-tree layout works with Audiobookshelf; this is owner-verified layout compatibility, not a live server/API test. |
| M10 — Anime | In progress: Anitopy 2.1.1 is integrated; TMDb Absolute mapping and AniList search adapter are present. Provider and resolver fail closed on malformed entries, incomplete or non-contiguous group order, empty groups, duplicate episode coordinates, mixed series IDs, and summary/detail count mismatches. Ambiguous series and episode mappings may be resolved through explicit user selection/confirmation. The former 90% automatic season/episode resolution gate is removed; automation remains the default for clear matches, while manual input is exception-based for ambiguity or provisional mappings. Anime must not delay the core movie/TV workflow. |
| M11 — Packaging and release | In progress: Linux desktop launcher metadata and the owner-supplied PNG icon are in the repository. A Nuitka AppImage workflow now builds on an Ubuntu 22.04 baseline, passes its CI startup smoke test, and publishes a temporary Actions artifact. Clean Linux Mint install/launch acceptance and tagged GitHub release automation remain outstanding. |
| M12 — Tag writing | Optional; outside v1 |

The anime workflow must preserve independent review warnings. Resolving an absolute episode number does not make an item fully verified when, for example, the filename contains no episode title. The user may identify the correct series using provider artwork, title and description, then explicitly select a valid Absolute episode group or confirm a clearly labelled provisional regular-season fallback. Unresolved identity or mapping ambiguity must remain visible and must not be silently approved as a green rename plan.

The 20 movie and 26 TV filenames supplied by the project owner are a fixed regression corpus. Preserve their exact spelling, punctuation, and visible truncation.


## Planned audiobook enhancement

**Manual MP3-to-M4B conversion with editable chapter mapping** is a requested future enhancement, not an implemented feature or v1 release claim. Conversion must never start automatically merely because a book contains multiple MP3 files. The user must explicitly choose conversion and review the proposed source-track order and chapter titles before execution. The review must support reordering tracks, editing chapter titles, and excluding supplementary tracks (for example publisher, author, series, or other introductory material) from the output. The resulting M4B should preserve each included source track as a distinct chapter, with user-confirmed titles and boundaries. Original MP3 files must remain recoverable through the journal/Undo workflow; no source files are deleted before successful output verification and explicit apply.

## Source of truth

The approved, self-contained **Renamerr Final Developer Handover Plan** is authoritative for product requirements, safety invariants, approved decisions, milestone order, and Definitions of Done. This README is only a repository overview and progress summary. If this README or an implementation choice conflicts with an explicit handover-plan requirement, the handover plan takes precedence. Record genuine ambiguities for the project owner rather than silently inventing behavior.

GitHub `main` is the record of implemented code. Milestone completion must be supported by the relevant tests and acceptance checks; a commit alone does not establish that a milestone is complete.

## Linux AppImage testing (pre-release)

The Linux CI workflow builds a self-contained x86_64 AppImage on an Ubuntu 22.04 baseline to improve compatibility with Linux Mint installations based on Ubuntu 22.04 and newer. CI verifies that the image can be extracted, contains its launcher, desktop entry and icon, and keeps the Qt application alive during a short offscreen startup smoke test.

This is a packaging smoke test, not a substitute for launching the application on a real Linux Mint desktop. The AppImage is not yet a public release.

To obtain the current test build:

1. Open the repository's [Actions page](https://github.com/jeheencan-commits/Renamerr/actions).
2. Open the latest successful **Linux AppImage** run on `main`.
3. Under **Artifacts**, download `Renamerr-Linux-x86_64-AppImage` and extract the downloaded ZIP.
4. In the file manager, open the extracted `Renamerr-x86_64.AppImage` file's Properties and enable **Allow executing file as a program** (wording varies by desktop).
5. Double-click the AppImage to launch Renamerr.

If the desktop reports that FUSE is unavailable, the system needs its distribution-provided AppImage/FUSE 2 compatibility package before the image can launch. Do not use `--appimage-extract-and-run` as the normal launch method; the intended user workflow is to run the AppImage directly.

The first owner acceptance pass must confirm that the window opens on Linux Mint, the supplied application icon appears, and the app can be closed and launched again. No real media files should be renamed or moved during this packaging check.

## Development

- Python 3.12+
- Anitopy 2.1.1 for anime filename parsing (MPL-2.0); GuessIt and Aniparse are development-only benchmark dependencies
- PySide6 desktop interface
- SQLite for application-owned cache, corrections, and operation journal
- JSON settings managed by the application
- pytest for automated tests

Create and activate a virtual environment, then install the project with development dependencies:

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell:
# .venv\\Scripts\\Activate.ps1
python -m pip install -e ".[dev]"
```

Run the automated tests:

```bash
pytest
```

The `renamerr` entry point launches the graphical application; it is not a user-facing command-line workflow. Developers may use terminal tools for development and testing. End users must be able to install, launch, configure, operate, and troubleshoot the released application through its GUI.

## Safety principles

- The engine plans the complete set of operations before any filesystem changes.
- The user reviews and approves the proposed operations before applying them.
- Only the executor performs filesystem changes, with a journal for recovery and Undo.
- Existing files are never overwritten.
- A batch never moves files across filesystem/volume boundaries.
- Only green-confidence items are preselected; uncertain matches require review.
- Technical media properties are not identity evidence and are not written into media files or output filenames in v1.
- Normal user workflows never require a terminal, CLI, direct database editing, or manual configuration-file editing.

## Supported content

- Movies and television
- Anime
- Books and audiobooks
- Plex-, Jellyfin-, and Audiobookshelf-friendly naming and organisation

## Licensing

The project licence has not yet been selected. No licence is implied by the public repository status. Select and document the licence before the first public source or binary release.
