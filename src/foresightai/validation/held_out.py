"""Measure persona sentiment agreement on reviews held out before clustering."""

from collections import Counter
from typing import Sequence

import numpy as np
from numpy.typing import ArrayLike
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, pairwise_distances_argmin
from sklearn.model_selection import train_test_split

from foresightai.personas.clustering import PERSONA_COUNTS, sweep_kmeans

SENTIMENTS = ("negative", "neutral", "positive")


def _most_common(labels: Sequence[str]) -> str:
    counts = Counter(labels)
    return max(SENTIMENTS, key=lambda label: counts[label])


def classification_scores(expected: Sequence[str], predicted: Sequence[str]) -> dict:
    return {
        "accuracy": float(accuracy_score(expected, predicted)),
        "macro_f1": float(f1_score(expected, predicted, labels=SENTIMENTS, average="macro",
                                   zero_division=0)),
        "confusion_matrix": confusion_matrix(expected, predicted, labels=SENTIMENTS).tolist(),
    }


def evaluate_held_out_set(
    review_ids: Sequence[int],
    ratings: Sequence[int],
    embeddings: ArrayLike,
    *,
    seed: int = 42,
) -> dict:
    """Fit clusters on training text embeddings and estimate unseen review sentiment."""
    vectors = np.asarray(embeddings, dtype=np.float64)
    if len(set(review_ids)) != len(review_ids) or len(ratings) != len(review_ids):
        raise ValueError("Supply a unique review ID and rating for every review.")
    if not all(rating in (1, 2, 3, 4, 5) for rating in ratings):
        raise ValueError("Ratings must be between one and five.")
    if vectors.ndim != 2 or vectors.shape[0] != len(review_ids) or not np.isfinite(vectors).all():
        raise ValueError("Supply one finite embedding per review.")

    labels = np.array(["negative" if rating < 3 else "positive" if rating > 3 else "neutral"
                       for rating in ratings])
    counts = Counter(labels)
    if len(review_ids) < 15 or min(counts[label] for label in SENTIMENTS) < 5:
        raise ValueError("Supply at least five reviews in each rating sentiment class.")

    train, test = train_test_split(
        np.arange(len(review_ids)), test_size=0.2, random_state=seed, stratify=labels
    )
    training_labels = labels[train]
    expected = labels[test].tolist()
    baseline_label = _most_common(training_labels)
    experiments = sweep_kmeans(vectors[train], seed=seed)
    runs = []
    for experiment in experiments:
        cluster_labels = [
            _most_common(training_labels[experiment.labels == cluster])
            for cluster in range(experiment.k)
        ]
        nearest = pairwise_distances_argmin(vectors[test], experiment.centers)
        predicted = [cluster_labels[cluster] for cluster in nearest]
        runs.append({
            "k": experiment.k,
            "training_silhouette": experiment.silhouette,
            **classification_scores(expected, predicted),
            "predicted": predicted,
        })

    return {
        "method": "rating-proxy-text-embedding-holdout-v1",
        "seed": seed,
        "split_fraction": 0.2,
        "labels": SENTIMENTS,
        "training_review_ids": [review_ids[index] for index in train],
        "test_review_ids": [review_ids[index] for index in test],
        "expected": expected,
        "majority_baseline": {
            "predicted_label": baseline_label,
            **classification_scores(expected, [baseline_label] * len(test)),
        },
        "skipped_k": sorted(set(PERSONA_COUNTS) - {run["k"] for run in runs}),
        "runs": runs,
    }
