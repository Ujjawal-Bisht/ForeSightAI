"""Match a proposed change to structured signals in a versioned review cohort."""

from dataclasses import dataclass
from typing import Literal, Mapping

from foresightai.feature_extraction.schema import ReviewFeatureExtraction, Sentiment
from foresightai.personas.report import PersonaConfiguration, PersonaReport
from foresightai.simulation.change_analysis import (
    ASPECT_TERMS,
    RELATED_TERMS,
    ChangeAnalysis,
    contains_term,
)

EVIDENCE_METHOD = "cohort-aspect-terms-v1"


@dataclass(frozen=True)
class AspectMatch:
    proposed_aspect: str
    historical_aspect: str
    sentiment: Sentiment
    strength: Literal["direct", "related"]


@dataclass(frozen=True)
class ReviewEvidence:
    review_id: int
    cluster: int
    matches: tuple[AspectMatch, ...]


@dataclass(frozen=True)
class EvidenceCoverage:
    method: str
    level: Literal["none", "low", "moderate", "high"]
    cohort_size: int
    direct_review_count: int
    related_only_review_count: int
    directly_covered_aspects: tuple[str, ...]
    reviews: tuple[ReviewEvidence, ...]


def match_evidence(
    change: ChangeAnalysis,
    report: PersonaReport,
    configuration: PersonaConfiguration,
    features_by_review: Mapping[int, ReviewFeatureExtraction],
) -> EvidenceCoverage:
    if set(features_by_review) != set(report.review_ids):
        raise ValueError("Historical features must match the persona report cohort.")
    evidence = []
    for review_id, cluster in zip(report.review_ids, configuration.assignments, strict=True):
        matches = []
        for signal in features_by_review[review_id].aspects:
            for aspect in change.affected_aspects:
                if any(contains_term(signal.aspect, term) for term in ASPECT_TERMS[aspect]):
                    matches.append(AspectMatch(aspect, signal.aspect, signal.sentiment, "direct"))
                elif any(contains_term(signal.aspect, term) for term in RELATED_TERMS.get(aspect, ())):
                    matches.append(AspectMatch(aspect, signal.aspect, signal.sentiment, "related"))
        if matches:
            evidence.append(ReviewEvidence(review_id, cluster, tuple(dict.fromkeys(matches))))

    direct_reviews = [
        review for review in evidence if any(match.strength == "direct" for match in review.matches)
    ]
    direct_aspects = {
        match.proposed_aspect for review in direct_reviews
        for match in review.matches if match.strength == "direct"
    }
    direct_clusters = {review.cluster for review in direct_reviews}
    if not direct_reviews:
        level = "none"
    elif len(direct_reviews) < 3 or len(direct_clusters) < 2:
        level = "low"
    elif (
        len(direct_reviews) * 2 >= len(report.review_ids)
        and len(direct_clusters) == configuration.k
        and direct_aspects == set(change.affected_aspects)
    ):
        level = "high"
    else:
        level = "moderate"

    return EvidenceCoverage(
        method=EVIDENCE_METHOD,
        level=level,
        cohort_size=len(report.review_ids),
        direct_review_count=len(direct_reviews),
        related_only_review_count=len(evidence) - len(direct_reviews),
        directly_covered_aspects=tuple(sorted(direct_aspects)),
        reviews=tuple(evidence),
    )
