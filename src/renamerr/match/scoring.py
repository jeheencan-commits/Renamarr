"""RapidFuzz identity scoring and conservative confidence decisions."""

from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz.fuzz import WRatio

from renamerr.match.group import normalize_title
from renamerr.metadata import MediaCandidate
from renamerr.models import Confidence


@dataclass(frozen=True, slots=True)
class ScoredCandidate:
    candidate: MediaCandidate
    score: float
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MatchResult:
    confidence: Confidence
    ranked: tuple[ScoredCandidate, ...]
    reasons: tuple[str, ...]


def score_candidate(
    parsed_title: str, parsed_year: int | None, candidate: MediaCandidate
) -> ScoredCandidate:
    """Score title and year identity only; technical file properties are excluded."""
    query = normalize_title(parsed_title, parsed_year)
    titles = [candidate.title]
    if candidate.original_title:
        titles.append(candidate.original_title)
    similarities = [
        WRatio(query, normalize_title(title, candidate.year)) / 100.0
        for title in titles
        if normalize_title(title)
    ]
    similarity = max(similarities, default=0.0)
    year_component = 0.0
    reasons: list[str] = [
        f"Title similarity: {similarity:.2f}",
    ]
    if similarity >= 0.98:
        reasons.append("Title is an exact or near-exact match.")
    elif similarity >= 0.75:
        reasons.append("Title is similar.")
    else:
        reasons.append("Title differs; check carefully.")

    if parsed_year is None:
        reasons.append("Filename year is unavailable.")
    elif candidate.year is None:
        reasons.append("Candidate year is unavailable.")
    else:
        difference = abs(parsed_year - candidate.year)
        if difference == 0:
            year_component = 0.2
            reasons.append("Year matches")
        elif difference == 1:
            year_component = 0.1
            reasons.append("Year differs by one")
        else:
            year_component = -0.3
            reasons.append(f"Year differs by {difference}")

    score = max(0.0, min(1.0, 0.8 * similarity + year_component))
    return ScoredCandidate(candidate, round(score, 4), tuple(reasons))


def score_candidates(
    parsed_title: str,
    parsed_year: int | None,
    candidates: list[MediaCandidate],
    *,
    corrected_provider_id: str | int | None = None,
) -> MatchResult:
    """Rank candidates and assign confidence without automatically choosing one."""
    ranked = sorted(
        (
            score_candidate(parsed_title, parsed_year, candidate)
            for candidate in candidates
        ),
        key=lambda item: item.score,
        reverse=True,
    )
    if not ranked:
        return MatchResult(Confidence.RED, (), ("No metadata candidates were found.",))

    if corrected_provider_id is not None:
        correction = next(
            (
                item for item in ranked
                if str(item.candidate.provider_id) == str(corrected_provider_id)
            ),
            None,
        )
        if correction is not None:
            reordered = [correction] + [item for item in ranked if item is not correction]
            corrected = ScoredCandidate(
                correction.candidate,
                max(correction.score, 1.0),
                correction.reasons + ("Remembered choice.",),
            )
            reordered[0] = corrected
            return MatchResult(
                Confidence.GREEN,
                tuple(reordered),
                ("A saved user correction matched this title and year.",),
            )

    top = ranked[0]
    if (
        len(ranked) > 1
        and ranked[0].score - ranked[1].score <= 0.05
        and ranked[0].candidate.year != ranked[1].candidate.year
    ):
        return MatchResult(
            Confidence.YELLOW,
            tuple(ranked),
            ("The top two candidates are close and have different years.",),
        )

    if top.score >= 0.90:
        confidence = Confidence.GREEN
    elif top.score >= 0.70:
        confidence = Confidence.YELLOW
    else:
        confidence = Confidence.RED
    return MatchResult(confidence, tuple(ranked), top.reasons)
