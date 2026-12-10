"""Summarize review clusters using their observed evidence."""

from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np
from numpy.typing import NDArray

from foresightai.feature_extraction.schema import ReviewFeatureExtraction
from foresightai.personas.clustering import ClusterRun


@dataclass(frozen=True)
class Persona:
    cluster: int
    review_count: int
    review_share: float
    sentiment_counts: dict[str, int]
    top_aspects: list[tuple[str, int]]
    top_pain_points: list[tuple[str, int]]
    top_preferences: list[tuple[str, int]]
    representative_review_ids: list[int]


def _common_signals(reviews: Iterable[Iterable[str]]) -> list[tuple[str, int]]:
    """Count each normalized signal once per review, breaking ties by name."""
    counts = Counter()
    for signals in reviews:
        counts.update({signal.strip().casefold() for signal in signals if signal.strip()})
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:5]


def describe_personas(
    run: ClusterRun,
    vectors: NDArray[np.float64],
    review_ids: Sequence[int],
    features: Sequence[ReviewFeatureExtraction],
) -> list[Persona]:
    """Report observed signals and cite the three reviews closest to each centroid."""
    personas = []
    for cluster in range(run.k):
        members = np.flatnonzero(run.labels == cluster)
        distances = np.linalg.norm(vectors[members] - run.centers[cluster], axis=1)
        ordered = sorted(
            zip(distances, members, strict=True),
            key=lambda item: (item[0], review_ids[item[1]]),
        )
        cluster_features = [features[index] for index in members]
        personas.append(Persona(
            cluster=cluster,
            review_count=len(members),
            review_share=len(members) / len(review_ids),
            sentiment_counts=dict(sorted(Counter(
                feature.overall_sentiment for feature in cluster_features
            ).items())),
            top_aspects=_common_signals(
                (aspect.aspect for aspect in feature.aspects) for feature in cluster_features
            ),
            top_pain_points=_common_signals(feature.pain_points for feature in cluster_features),
            top_preferences=_common_signals(feature.preferences for feature in cluster_features),
            representative_review_ids=[review_ids[index] for _, index in ordered[:3]],
        ))
    return personas
