"""Video workflow services: metadata-backed plans and season completeness.

This module is deliberately headless. GUI pages call these services; only the
executor applies the returned plan.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from renamerr.models import FileNode, Finding, Plan
from renamerr.naming.dates import display_date
from renamerr.naming.sanitize import sanitize_component
from renamerr.naming.style import DEFAULT_TEMPLATES, NamingStyle
from renamerr.naming.template import parse_template
from renamerr.plan.planner import build_rename_plan
from renamerr.scanner import VIDEO_EXTENSIONS
from renamerr.tree_builder import TreeUnit

_LANGUAGE_TOKEN = re.compile(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})?", re.IGNORECASE)
_SEASON_FOLDER = re.compile(r"^(?:season[ ._-]*|s)(\d{1,3})(?:\b|$)", re.IGNORECASE)
_SIDECAR_FLAGS = {"forced", "sdh", "hi"}


@dataclass(frozen=True, slots=True)
class VideoIdentity:
    """A user-confirmed movie or episode identity; never inferred from technical data."""

    media_type: str
    title: str
    year: int | None = None
    series: str | None = None
    first_air_year: int | None = None
    season: int | None = None
    episode: int | None = None
    episode_end: int | None = None
    episode_title: str | None = None
    air_date: str | None = None
    season_year: int | None = None
    part_number: int | None = None
    provider: str | None = None
    provider_id: int | str | None = None


@dataclass(frozen=True, slots=True)
class SeasonCompleteness:
    season: int
    aired: tuple[int, ...]
    present: tuple[int, ...]
    missing: tuple[int, ...]

    @property
    def summary(self) -> str:
        return (
            f"Season {self.season:02d}: {len(self.present)} of "
            f"{len(self.aired)} aired episodes found"
        )


def build_completeness_report(
    aired_episode_numbers: Mapping[int, Sequence[int]],
    resolved_episode_numbers: Mapping[int, Sequence[int]],
) -> tuple[SeasonCompleteness, ...]:
    """Compare resolved files only with episodes that have already aired."""
    report = []
    for season in sorted(aired_episode_numbers):
        aired = tuple(sorted(set(aired_episode_numbers[season])))
        present = tuple(sorted(set(resolved_episode_numbers.get(season, ())) & set(aired)))
        missing = tuple(number for number in aired if number not in present)
        report.append(SeasonCompleteness(season, aired, present, missing))
    return tuple(report)


def _render(
    template_key: str,
    template_type: str,
    values: dict[str, object],
    templates: Mapping[str, str],
    style: NamingStyle,
) -> str:
    template = templates.get(template_key, DEFAULT_TEMPLATES[template_key])
    return sanitize_component(
        parse_template(template, template_type).render(values), style=style
    )


def _sidecar_suffix(sidecar: Path, video: Path) -> str | None:
    """Return a recognized language/flag suffix, never an arbitrary prefix match."""
    stem = sidecar.stem
    base = video.stem
    if stem.casefold() == base.casefold():
        return ""
    prefix = base + "."
    if not stem.casefold().startswith(prefix.casefold()):
        return None
    suffix = stem[len(prefix):]
    tokens = suffix.split(".")
    if not tokens or not all(
        token.casefold() in _SIDECAR_FLAGS or _LANGUAGE_TOKEN.fullmatch(token)
        for token in tokens
    ):
        return None
    return stem[len(base):]


def _same_show(entries: Sequence[VideoIdentity]) -> bool:
    return len({
        (item.series.casefold(), item.first_air_year)
        for item in entries if item.series
    }) == 1 and all(item.series for item in entries)


def _all_direct_videos_are(
    directory: Path,
    video_files_by_parent: Mapping[Path, list[FileNode]],
    identities: Mapping[Path, VideoIdentity],
    proposed: Mapping[Path, str],
    media_type: str,
) -> list[VideoIdentity] | None:
    files = video_files_by_parent.get(directory, [])
    if not files:
        return None
    if any(node.path not in identities or node.path not in proposed for node in files):
        return None
    entries = [identities[node.path] for node in files]
    if any(item.media_type != media_type for item in entries):
        return None
    return entries


def _is_season_folder(path: Path) -> bool:
    return _SEASON_FOLDER.match(path.name) is not None


def build_video_rename_plan(
    nodes: Sequence[FileNode],
    identities: Mapping[Path, VideoIdentity],
    *,
    season_year_enabled: bool = True,
    templates: Mapping[str, str] | None = None,
    style: NamingStyle | None = None,
) -> Plan:
    """Build a same-parent video rename plan, including sidecars and safe folder names.

    Only explicitly supplied identities are eligible. Files with unresolved metadata
    are left untouched. This function never changes the filesystem.
    """
    configured = dict(templates or {})
    configured_style = style or NamingStyle.default()
    proposed: dict[Path, str] = {}
    plan = Plan()
    by_path = {node.path: node for node in nodes}
    video_nodes = [
        node for node in nodes
        if not node.is_dir and node.path in identities
        and node.path.suffix.casefold() in VIDEO_EXTENSIONS
    ]
    video_files_by_parent: dict[Path, list[FileNode]] = defaultdict(list)
    movie_groups_by_parent: dict[Path, set[tuple[str, int]]] = defaultdict(set)

    for node in nodes:
        if not node.is_dir and node.path.suffix.casefold() in VIDEO_EXTENSIONS:
            video_files_by_parent[node.path.parent].append(node)

    for node in video_nodes:
        identity = identities[node.path]
        extension = node.path.suffix
        if identity.media_type == "movie":
            if not identity.title or identity.year is None:
                plan.conflicts.append(Finding(
                    "E_METADATA", "error", node.path,
                    "A movie needs a confirmed title and release year before it can be renamed.",
                ))
                continue
            base = _render(
                "movie_file", "movie",
                {"Title": identity.title, "Year": identity.year}, configured, configured_style,
            )
            if identity.part_number is not None:
                if identity.part_number < 1:
                    plan.conflicts.append(Finding(
                        "E_PART", "error", node.path,
                        "A movie part number must be positive.",
                    ))
                    continue
                base += f"  - part{identity.part_number}"
            proposed[node.path] = base + extension
            movie_groups_by_parent[node.path.parent].add(
                (identity.title.casefold(), identity.year)
            )
        elif identity.media_type == "tv":
            if (
                not identity.series or identity.season is None
                or identity.episode is None or not identity.episode_title
            ):
                plan.conflicts.append(Finding(
                    "E_METADATA", "error", node.path,
                    "A TV episode needs a confirmed series, season, episode number "
                    "and episode title.",
                ))
                continue
            if identity.episode_end is not None:
                if identity.episode_end <= identity.episode:
                    plan.conflicts.append(Finding(
                        "E_EPISODE_RANGE", "error", node.path,
                        "The ending episode number must be greater than "
                        "the starting episode number.",
                    ))
                    continue
                key = "multi_episode_file"
                values = {
                    "Series": identity.series,
                    "FirstAirYear": identity.first_air_year,
                    "SS": identity.season,
                    "EE": identity.episode,
                    "EE2": identity.episode_end,
                    "EpisodeTitle": identity.episode_title,
                    "AirDate": display_date(identity.air_date) if identity.air_date else "",
                }
            else:
                key = "episode_file"
                values = {
                    "Series": identity.series,
                    "FirstAirYear": identity.first_air_year,
                    "SS": identity.season,
                    "EE": identity.episode,
                    "EE2": "",
                    "EpisodeTitle": identity.episode_title,
                    "AirDate": display_date(identity.air_date) if identity.air_date else "",
                }
            proposed[node.path] = (
                _render(key, "episode", values, configured, configured_style) + extension
            )
        else:
            plan.conflicts.append(Finding(
                "E_KIND", "error", node.path,
                "Only confirmed movies and TV episodes can be planned by the video workflow.",
            ))

    # Rename movie folders only when every direct video in the folder is a
    # confirmed part of the same movie group.
    for parent, group_keys in movie_groups_by_parent.items():
        entries = _all_direct_videos_are(
            parent, video_files_by_parent, identities, proposed, "movie"
        )
        if len(group_keys) != 1 or not entries or parent not in by_path:
            continue
        identity = entries[0]
        proposed[parent] = _render(
            "movie_folder", "movie",
            {"Title": identity.title, "Year": identity.year}, configured, configured_style,
        )

    # Determine season folders only from an explicit season-folder layout.
    # An ordinary folder holding episodes directly is a series folder, not a season.
    season_directories: dict[Path, list[VideoIdentity]] = {}
    for directory in (node.path for node in nodes if node.is_dir):
        if not _is_season_folder(directory):
            continue
        entries = _all_direct_videos_are(
            directory, video_files_by_parent, identities, proposed, "tv"
        )
        if not entries or not _same_show(entries):
            continue
        season_keys = {
            (item.season, item.season_year if season_year_enabled else None)
            for item in entries
        }
        if len(season_keys) != 1:
            continue
        season_number, season_year = next(iter(season_keys))
        if season_number is None:
            continue
        proposed[directory] = _render(
            "season_folder", "season",
            {
                "SS": season_number,
                "SeasonYear": (
                    season_year
                    if season_year_enabled and season_number != 0
                    else None
                ),
            }, configured, configured_style,
        )
        season_directories[directory] = entries
        if season_year_enabled and season_number != 0 and season_year is None:
            plan.warnings.append(Finding(
                "W_SEASON_YEAR", "warning", directory,
                "The season's first-episode air year is unknown; the folder will use "
                "the plain season number.",
            ))

    # A series folder is either the parent of recognized season folders, or a
    # folder containing episode files directly. Mixed/partial layouts are left alone.
    directories = [node.path for node in nodes if node.is_dir]
    for directory in directories:
        direct_files = video_files_by_parent.get(directory, [])
        child_video_directories = {
            path for path in video_files_by_parent if path.parent == directory
        }
        child_seasons = [
            entries for path, entries in season_directories.items()
            if path.parent == directory
        ]
        if direct_files:
            # A mixed flat/nested layout is ambiguous; do not rename its parent.
            if child_video_directories:
                continue
            entries = _all_direct_videos_are(
                directory, video_files_by_parent, identities, proposed, "tv"
            )
            if (
                not entries or _is_season_folder(directory)
                or not _same_show(entries) or entries[0].first_air_year is None
            ):
                continue
            proposed[directory] = _render(
                "series_folder", "series",
                {
                    "Series": entries[0].series,
                    "FirstAirYear": entries[0].first_air_year,
                },
                configured, configured_style,
            )
            continue

        if not child_seasons or child_video_directories != {
            path for path in season_directories if path.parent == directory
        }:
            continue
        all_entries = [entry for entries in child_seasons for entry in entries]
        if not _same_show(all_entries) or all_entries[0].first_air_year is None:
            continue
        proposed[directory] = _render(
            "series_folder", "series",
            {
                "Series": all_entries[0].series,
                "FirstAirYear": all_entries[0].first_air_year,
            },
            configured, configured_style,
        )

    # Preserve sidecar language/forced/SDH suffixes, and refuse ambiguous matches.
    for sidecar in nodes:
        if sidecar.is_dir or sidecar.path.suffix.casefold() not in {
            ".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup"
        }:
            continue
        matches = [
            video for video in video_nodes
            if video.path in proposed
            and _sidecar_suffix(sidecar.path, video.path) is not None
        ]
        if len(matches) != 1:
            continue
        video = matches[0]
        suffix = _sidecar_suffix(sidecar.path, video.path)
        assert suffix is not None
        proposed[sidecar.path] = (
            Path(proposed[video.path]).stem + suffix + sidecar.path.suffix
        )

    if not proposed:
        return plan
    planned = build_rename_plan(nodes, proposed, group_id="video")
    planned.conflicts[:0] = plan.conflicts
    planned.warnings[:0] = plan.warnings
    return planned


@dataclass(frozen=True, slots=True)
class VideoTreeUnitsResult:
    """Metadata-backed movie and TV-season units ready for the library tree planner."""

    units: tuple[TreeUnit, ...]
    conflicts: tuple[Finding, ...] = ()
    warnings: tuple[Finding, ...] = ()


def build_video_tree_units(
    nodes: Sequence[FileNode],
    identities: Mapping[Path, VideoIdentity],
    *,
    season_year_enabled: bool = True,
    templates: Mapping[str, str] | None = None,
    style: NamingStyle | None = None,
) -> VideoTreeUnitsResult:
    """Create one tree unit per movie group and one per TV season."""
    configured = dict(templates or {})
    configured_style = style or NamingStyle.default()
    rename_plan = build_video_rename_plan(
        nodes,
        identities,
        season_year_enabled=season_year_enabled,
        templates=configured,
        style=configured_style,
    )
    proposed_names = {
        operation.src: operation.dst.name
        for operation in rename_plan.ops
        if operation.op == "rename" and operation.src is not None
        and operation.dst is not None
    }
    video_nodes = [
        node for node in nodes
        if not node.is_dir and node.path in identities
        and node.path.suffix.casefold() in VIDEO_EXTENSIONS
    ]
    movie_groups: dict[tuple[str, int], list[FileNode]] = defaultdict(list)
    season_groups: dict[tuple[str, int, int], list[FileNode]] = defaultdict(list)
    conflicts = list(rename_plan.conflicts)
    warnings = list(rename_plan.warnings)

    for node in video_nodes:
        identity = identities[node.path]
        if identity.media_type == "movie":
            if identity.year is not None:
                movie_groups[(identity.title.casefold(), identity.year)].append(node)
        elif identity.media_type == "tv":
            if (
                identity.series and identity.first_air_year is not None
                and identity.season is not None
            ):
                season_groups[(
                    identity.series.casefold(),
                    identity.first_air_year,
                    identity.season,
                )].append(node)
            else:
                conflicts.append(Finding(
                    "E_TREE_TV_IDENTITY", "error", node.path,
                    "A TV season needs a confirmed series, first-air year and season number.",
                ))

    def sidecars_for(files: Sequence[FileNode]) -> tuple[Path, ...]:
        selected: list[Path] = []
        for node in nodes:
            if node.is_dir or node.path in identities:
                continue
            if node.path not in proposed_names:
                continue
            matches = [
                video for video in files
                if _sidecar_suffix(node.path, video.path) is not None
            ]
            if len(matches) == 1:
                selected.append(node.path)
        return tuple(selected)

    units: list[TreeUnit] = []
    for (title_key, year), files in sorted(movie_groups.items()):
        identity = identities[files[0].path]
        folder_name = _render(
            "movie_folder", "movie",
            {"Title": identity.title, "Year": year},
            configured, configured_style,
        )
        sidecars = sidecars_for(files)
        file_paths = [node.path for node in files]
        units.append(TreeUnit(
            unit_id=f"movie:{title_key}:{year}",
            kind="movie",
            source_files=tuple(file_paths),
            target_folder=Path(folder_name),
            target_names={
                path: proposed_names[path]
                for path in (*file_paths, *sidecars)
                if path in proposed_names
            },
            sidecars=sidecars,
        ))

    for (series_key, first_air_year, season), files in sorted(season_groups.items()):
        entries = [identities[node.path] for node in files]
        season_years = {item.season_year for item in entries}
        if len(season_years) > 1:
            conflicts.append(Finding(
                "E_TREE_SEASON_YEAR", "error", files[0].path,
                "Episodes in one season have conflicting season-year values.",
            ))
            continue
        season_year = next(iter(season_years))
        series_name = entries[0].series
        if not series_name:
            continue
        series_folder = _render(
            "series_folder", "series",
            {"Series": series_name, "FirstAirYear": first_air_year},
            configured, configured_style,
        )
        season_folder = _render(
            "season_folder", "season",
            {
                "SS": season,
                "SeasonYear": (
                    season_year
                    if season_year_enabled and season != 0
                    else None
                ),
            },
            configured, configured_style,
        )
        sidecars = sidecars_for(files)
        file_paths = [node.path for node in files]
        units.append(TreeUnit(
            unit_id=f"tv:{series_key}:{first_air_year}:s{season:02d}",
            kind="tv-season",
            source_files=tuple(file_paths),
            target_folder=Path(series_folder) / season_folder,
            target_names={
                path: proposed_names[path]
                for path in (*file_paths, *sidecars)
                if path in proposed_names
            },
            sidecars=sidecars,
        ))

    return VideoTreeUnitsResult(tuple(units), tuple(conflicts), tuple(warnings))
