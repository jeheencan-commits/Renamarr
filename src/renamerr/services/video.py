"""Video workflow services: metadata-backed plans and season completeness.

This module is deliberately headless. GUI pages call these services; only the
executor applies the returned plan.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from renamerr.models import FileNode, Finding, Plan
from renamerr.naming.dates import display_date
from renamerr.naming.sanitize import sanitize_component
from renamerr.naming.style import DEFAULT_TEMPLATES
from renamerr.naming.template import parse_template
from renamerr.plan.planner import build_rename_plan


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


def _year(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).year
    except ValueError:
        return None


def _render(template_key: str, template_type: str, values: dict[str, object],
            templates: Mapping[str, str]) -> str:
    template = templates.get(template_key, DEFAULT_TEMPLATES[template_key])
    return sanitize_component(parse_template(template, template_type).render(values))


def _sidecar_suffix(sidecar: Path, video: Path) -> str | None:
    stem = sidecar.stem
    base = video.stem
    if stem.casefold() == base.casefold():
        return ""
    if stem.casefold().startswith(base.casefold() + "."):
        return stem[len(base):]
    return None


def build_video_rename_plan(
    nodes: Sequence[FileNode],
    identities: Mapping[Path, VideoIdentity],
    *,
    season_year_enabled: bool = True,
    templates: Mapping[str, str] | None = None,
) -> Plan:
    """Build a same-parent video rename plan, including sidecars and safe folder names.

    Only explicitly supplied identities are eligible. Files with unresolved metadata
    are left untouched. This function never changes the filesystem.
    """
    configured = dict(templates or {})
    proposed: dict[Path, str] = {}
    plan = Plan()
    by_path = {node.path: node for node in nodes}
    video_nodes = [node for node in nodes if not node.is_dir and node.path in identities]
    identity_by_parent: dict[Path, list[VideoIdentity]] = defaultdict(list)
    movie_groups_by_parent: dict[Path, set[tuple[str, int | None]]] = defaultdict(set)
    show_groups_by_parent: dict[Path, set[tuple[str, int | None]]] = defaultdict(set)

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
            values = {"Title": identity.title, "Year": identity.year}
            base = _render("movie_file", "movie", values, configured)
            if identity.part_number is not None:
                if identity.part_number < 1:
                    plan.conflicts.append(Finding(
                        "E_PART", "error", node.path, "A movie part number must be positive."
                    ))
                    continue
                base += f"  - part{identity.part_number}"
            proposed[node.path] = base + extension
            identity_by_parent[node.path.parent].append(identity)
            movie_groups_by_parent[node.path.parent].add((identity.title.casefold(), identity.year))
        elif identity.media_type == "tv":
            if (not identity.series or identity.season is None or identity.episode is None
                    or not identity.episode_title):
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
                key, kind = "multi_episode_file", "episode"
                values = {
                    "Series": identity.series, "FirstAirYear": identity.first_air_year,
                    "SS": identity.season, "EE": identity.episode,
                    "EE2": identity.episode_end, "EpisodeTitle": identity.episode_title,
                    "AirDate": display_date(identity.air_date) if identity.air_date else "",
                }
            else:
                key, kind = "episode_file", "episode"
                values = {
                    "Series": identity.series, "FirstAirYear": identity.first_air_year,
                    "SS": identity.season, "EE": identity.episode,
                    "EE2": "", "EpisodeTitle": identity.episode_title,
                    "AirDate": display_date(identity.air_date) if identity.air_date else "",
                }
            proposed[node.path] = _render(key, kind, values, configured) + extension
            identity_by_parent[node.path.parent].append(identity)
            show_groups_by_parent[node.path.parent].add(
                (identity.series.casefold(), identity.first_air_year)
            )
        else:
            plan.conflicts.append(Finding(
                "E_KIND", "error", node.path,
                "Only confirmed movies and TV episodes can be planned by the video workflow.",
            ))

    # Rename matching subtitle sidecars with the video base while preserving language,
    # forced, SDH and other suffixes exactly as supplied.
    for sidecar in nodes:
        if sidecar.is_dir or sidecar.path.suffix.casefold() not in {
            ".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup"
        }:
            continue
        for video in video_nodes:
            suffix = _sidecar_suffix(sidecar.path, video.path)
            if suffix is None or video.path not in proposed:
                continue
            proposed[sidecar.path] = Path(proposed[video.path]).stem + suffix + sidecar.path.suffix
            break

    # Rename a containing movie folder only when every identified video in it
    # belongs to one movie; never infer a folder's identity from a partial group.
    for parent, group_keys in movie_groups_by_parent.items():
        if len(group_keys) != 1 or parent not in by_path:
            continue
        title, year = next(iter(group_keys))
        identity = next(
            item for item in identity_by_parent[parent] if item.media_type == "movie"
        )
        proposed[parent] = _render(
            "movie_folder", "movie", {"Title": identity.title, "Year": identity.year}, configured
        )

    # Season folder names are controlled by one global switch. Only rename a
    # folder when all identified episodes directly inside it agree on season/year.
    for parent, entries in identity_by_parent.items():
        tv_entries = [item for item in entries if item.media_type == "tv"]
        if not tv_entries or parent not in by_path or not by_path[parent].is_dir:
            continue
        season_keys = {(item.season, item.season_year if season_year_enabled else None)
                       for item in tv_entries}
        if len(season_keys) != 1:
            continue
        season_number, season_year = next(iter(season_keys))
        if season_number is None:
            continue
        folder_name = _render(
            "season_folder", "season",
            {"SS": season_number, "SeasonYear": season_year}, configured,
        )
        proposed[parent] = folder_name

    if not proposed:
        return plan
    planned = build_rename_plan(nodes, proposed, group_id="video")
    planned.conflicts[:0] = plan.conflicts
    planned.warnings[:0] = plan.warnings
    return planned
