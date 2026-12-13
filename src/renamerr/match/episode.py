"""Conservative TV episode resolution from seasons and air-date candidates."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import date
from pathlib import Path

from renamerr.metadata import (
    EpisodeDetails,
    EpisodeGroup,
    EpisodeResolution,
    EpisodeResolutionCandidate,
    SeasonInfo,
)
from renamerr.models import Confidence, ParsedName


def _episode_numbers(parsed: ParsedName) -> list[int]:
    if not parsed.episodes:
        return []
    if len(parsed.episodes) >= 2:
        first, last = parsed.episodes[0], parsed.episodes[1]
        if last >= first:
            return list(range(first, last + 1))
    return list(parsed.episodes)


def _candidate(
    season: SeasonInfo, episode_numbers: list[int]
) -> EpisodeResolutionCandidate | None:
    by_number = {episode.episode_number: episode for episode in season.episodes}
    if not episode_numbers or any(number not in by_number for number in episode_numbers):
        return None
    return EpisodeResolutionCandidate(
        season_number=season.season_number,
        episodes=tuple(by_number[number] for number in episode_numbers),
        season_year=season.season_year,
    )


def _parse_air_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _date_matches(
    episode: EpisodeDetails, candidates: list[date]
) -> tuple[bool, bool]:
    air_date = _parse_air_date(episode.air_date)
    if air_date is None:
        return False, False
    exact = air_date in candidates
    near = any(abs((air_date - candidate).days) == 1 for candidate in candidates)
    return exact, near


def _candidate_key(candidate: EpisodeResolutionCandidate) -> tuple[int, tuple[int, ...]]:
    return (
        candidate.season_number,
        tuple(episode.episode_number for episode in candidate.episodes),
    )


def _episode_season_year(
    episode: EpisodeDetails, seasons: list[SeasonInfo]
) -> int | None:
    season = next(
        (item for item in seasons if item.season_number == episode.season_number),
        None,
    )
    if season is not None and season.season_year is not None:
        return season.season_year
    air_date = _parse_air_date(episode.air_date)
    return air_date.year if air_date is not None else None


def _absolute_resolution(
    parsed: ParsedName,
    seasons: list[SeasonInfo],
    episode_groups: list[EpisodeGroup],
    *,
    selected_episode_group: str | None,
    source_path: Path | None,
) -> EpisodeResolution:
    absolute = parsed.absolute
    if absolute is None or absolute < 1:
        return EpisodeResolution(
            source_path, Confidence.RED, (), None,
            ("A positive absolute episode number is required.",),
        )

    absolute_groups: dict[str, list[EpisodeGroup]] = {}
    for group in episode_groups:
        if group.group_type == 2:
            absolute_groups.setdefault(group.group_id, []).append(group)

    if selected_episode_group is not None:
        absolute_groups = {
            key: value for key, value in absolute_groups.items()
            if key == selected_episode_group
        }
        if not absolute_groups:
            return EpisodeResolution(
                source_path, Confidence.RED, (), None,
                ("The selected TMDb Absolute episode group is unavailable.",),
            )

    mapped: dict[
        tuple[int, int, int], tuple[str, EpisodeResolutionCandidate]
    ] = {}
    for group_id, groups in absolute_groups.items():
        if any(
            not isinstance(group.order, int) or isinstance(group.order, bool)
            for group in groups
        ):
            return EpisodeResolution(
                source_path,
                Confidence.RED,
                (),
                None,
                (
                    f"TMDb Absolute group {group_id} has a missing or invalid "
                    "group order; mapping cannot be verified.",
                ),
            )
        ordered_groups = sorted(groups, key=lambda item: item.order)
        group_orders = [group.order for group in ordered_groups]
        if group_orders != list(range(1, len(ordered_groups) + 1)):
            return EpisodeResolution(
                source_path,
                Confidence.RED,
                (),
                None,
                (
                    f"TMDb Absolute group {group_id} has missing or invalid "
                    "group ordering; mapping cannot be verified.",
                ),
            )
        seen_episode_keys: set[tuple[int, int, int]] = set()
        series_ids: set[int] = set()
        for group in ordered_groups:
            if not group.episodes:
                return EpisodeResolution(
                    source_path,
                    Confidence.RED,
                    (),
                    None,
                    (
                        f"TMDb Absolute group {group_id} contains an empty "
                        "group; mapping cannot be verified.",
                    ),
                )
            for episode in group.episodes:
                episode_key = (
                    episode.series_id,
                    episode.season_number,
                    episode.episode_number,
                )
                if (
                    episode.series_id < 1
                    or episode.season_number < 1
                    or episode.episode_number < 1
                    or episode_key in seen_episode_keys
                ):
                    return EpisodeResolution(
                        source_path,
                        Confidence.RED,
                        (),
                        None,
                        (
                            f"TMDb Absolute group {group_id} contains invalid "
                            "or duplicate episode coordinates; mapping cannot "
                            "be verified.",
                        ),
                    )
                seen_episode_keys.add(episode_key)
                series_ids.add(episode.series_id)
        if len(series_ids) != 1:
            return EpisodeResolution(
                source_path,
                Confidence.RED,
                (),
                None,
                (
                    f"TMDb Absolute group {group_id} mixes series identities; "
                    "mapping cannot be verified.",
                ),
            )
        ordered_episodes = [
            episode
            for group in ordered_groups
            for episode in group.episodes
        ]
        if absolute > len(ordered_episodes):
            continue
        episode = ordered_episodes[absolute - 1]
        candidate = EpisodeResolutionCandidate(
            season_number=episode.season_number,
            episodes=(episode,),
            season_year=_episode_season_year(episode, seasons),
        )
        key = (
            episode.series_id,
            episode.season_number,
            episode.episode_number,
        )
        mapped[key] = (group_id, candidate)

    if mapped:
        candidates = tuple(value[1] for value in mapped.values())
        if len(candidates) == 1:
            group_id, selected = next(iter(mapped.values()))
            return EpisodeResolution(
                source_path,
                Confidence.GREEN,
                candidates,
                selected,
                (
                    f"TMDb Absolute episode group {group_id} maps absolute "
                    f"episode {absolute} to S{selected.season_number:02d}"
                    f"E{selected.episodes[0].episode_number:02d}.",
                ),
            )
        return EpisodeResolution(
            source_path,
            Confidence.YELLOW,
            candidates,
            None,
            (
                "TMDb has multiple Absolute episode groups with different "
                "season/episode mappings; choose the correct mapping.",
            ),
        )

    if absolute_groups:
        return EpisodeResolution(
            source_path,
            Confidence.RED,
            (), None,
            ("The absolute episode number is outside the available TMDb Absolute groups.",),
        )

    regular_episodes = [
        episode
        for season in sorted(seasons, key=lambda item: item.season_number)
        if season.season_number > 0
        for episode in sorted(season.episodes, key=lambda item: item.episode_number)
    ]
    if absolute > len(regular_episodes):
        return EpisodeResolution(
            source_path,
            Confidence.RED,
            (), None,
            (
                "The absolute episode number is outside the regular-season episode "
                "count; specials were excluded.",
            ),
        )
    episode = regular_episodes[absolute - 1]
    candidate = EpisodeResolutionCandidate(
        season_number=episode.season_number,
        episodes=(episode,),
        season_year=_episode_season_year(episode, seasons),
    )
    return EpisodeResolution(
        source_path,
        Confidence.YELLOW,
        (candidate,),
        candidate,
        (
            "No TMDb Absolute episode group was available; a provisional mapping "
            "was inferred from regular-season episode order, excluding Specials. "
            "Explicit user confirmation is required.",
        ),
    )


def resolve_episode(
    parsed: ParsedName,
    seasons: Iterable[SeasonInfo],
    *,
    selected_season: int | None = None,
    source_path: Path | None = None,
    episode_groups: Iterable[EpisodeGroup] = (),
    selected_episode_group: str | None = None,
) -> EpisodeResolution:
    """Resolve explicit or seasonless numbering without silently choosing ambiguity."""
    season_list = list(seasons)
    numbers = _episode_numbers(parsed)
    if parsed.absolute is not None:
        return _absolute_resolution(
            parsed,
            season_list,
            list(episode_groups),
            selected_episode_group=selected_episode_group,
            source_path=source_path,
        )
    if not numbers:
        return EpisodeResolution(
            source_path, Confidence.RED, (), None, ("No episode number was parsed.",)
        )

    by_season = {season.season_number: season for season in season_list}
    if parsed.season is not None:
        season = by_season.get(parsed.season)
        if season is None:
            return EpisodeResolution(
                source_path,
                Confidence.RED,
                (),
                None,
                (f"TMDb does not list season {parsed.season:02d}.",),
            )
        selected = _candidate(season, numbers)
        if selected is None:
            return EpisodeResolution(
                source_path,
                Confidence.RED,
                (),
                None,
                ("The requested episode number is not present in the selected season.",),
            )
        if parsed.date_candidates:
            exact_matches = [
                episode for episode in selected.episodes
                if _date_matches(episode, parsed.date_candidates)[0]
            ]
            near_matches = [
                episode for episode in selected.episodes
                if _date_matches(episode, parsed.date_candidates)[1]
            ]
            if exact_matches:
                return EpisodeResolution(
                    source_path,
                    Confidence.GREEN,
                    (selected,),
                    selected,
                    ("Explicit season/episode and an air-date candidate agree.",),
                )
            if near_matches:
                return EpisodeResolution(
                    source_path,
                    Confidence.YELLOW,
                    (selected,),
                    selected,
                    ("The air-date candidate differs by one day.",),
                )
            return EpisodeResolution(
                source_path,
                Confidence.YELLOW,
                (selected,),
                selected,
                ("Explicit numbering is present, but the date token does not confirm it.",),
            )
        return EpisodeResolution(
            source_path,
            Confidence.GREEN,
            (selected,),
            selected,
            ("Explicit season and episode numbers match TMDb.",),
        )

    if selected_season is not None:
        season = by_season.get(selected_season)
        selected = _candidate(season, numbers) if season is not None else None
        if selected is None:
            return EpisodeResolution(
                source_path,
                Confidence.RED,
                (),
                None,
                (f"Selected season {selected_season:02d} does not contain the episode.",),
            )
        return EpisodeResolution(
            source_path,
            Confidence.GREEN,
            (selected,),
            selected,
            ("The user explicitly selected this season.",),
        )

    exact_candidates: dict[
        tuple[int, tuple[int, ...]], EpisodeResolutionCandidate
    ] = {}
    near_candidates: dict[
        tuple[int, tuple[int, ...]], EpisodeResolutionCandidate
    ] = {}
    for season in season_list:
        selected = _candidate(season, numbers)
        if selected is None:
            continue
        exact = any(
            _date_matches(episode, parsed.date_candidates)[0]
            for episode in selected.episodes
        )
        near = any(
            _date_matches(episode, parsed.date_candidates)[1]
            for episode in selected.episodes
        )
        if exact:
            exact_candidates[_candidate_key(selected)] = selected
        elif near:
            near_candidates[_candidate_key(selected)] = selected

    if exact_candidates:
        candidates = tuple(exact_candidates.values())
        if len(candidates) == 1:
            selected = candidates[0]
            return EpisodeResolution(
                source_path,
                Confidence.GREEN,
                candidates,
                selected,
                ("A date candidate uniquely identifies this season and episode.",),
            )
        return EpisodeResolution(
            source_path,
            Confidence.YELLOW,
            candidates,
            None,
            ("Different date interpretations match different episodes; review both.",),
        )

    if near_candidates:
        candidates = tuple(near_candidates.values())
        return EpisodeResolution(
            source_path,
            Confidence.YELLOW,
            candidates,
            candidates[0] if len(candidates) == 1 else None,
            ("An episode air date is within one day of a date candidate.",),
        )

    season_one = by_season.get(1)
    fallback = _candidate(season_one, numbers) if season_one is not None else None
    if fallback is not None:
        reason = (
            "Season 01 contains the episode number; this fallback requires review."
            if parsed.date_candidates
            else "Season 01 contains the seasonless episode number; review is required."
        )
        return EpisodeResolution(
            source_path,
            Confidence.YELLOW,
            (fallback,),
            fallback,
            (reason,),
        )

    return EpisodeResolution(
        source_path,
        Confidence.RED,
        (),
        None,
        ("No season contains the seasonless episode number.",),
    )


def mark_duplicate_episode_resolutions(
    resolutions: Iterable[EpisodeResolution],
) -> list[EpisodeResolution]:
    """Mark every file sharing an episode mapping as RED; never pick a winner."""
    items = list(resolutions)
    owners: dict[tuple[int, int, int], set[int]] = {}
    for index, resolution in enumerate(items):
        if resolution.selected is None:
            continue
        for episode in resolution.selected.episodes:
            key = (
                episode.series_id,
                resolution.selected.season_number,
                episode.episode_number,
            )
            owners.setdefault(key, set()).add(index)

    duplicates: set[int] = set()
    for indexes in owners.values():
        if len(indexes) > 1:
            duplicates.update(indexes)

    result: list[EpisodeResolution] = []
    for index, resolution in enumerate(items):
        if index in duplicates:
            result.append(
                replace(
                    resolution,
                    confidence=Confidence.RED,
                    reasons=resolution.reasons
                    + ("Duplicate episode mapping detected; all conflicting files need review.",),
                    duplicate=True,
                )
            )
        else:
            result.append(resolution)
    return result
