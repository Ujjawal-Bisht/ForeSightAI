"""Reproducible K-Means experiments for review personas."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

PERSONA_COUNTS = range(3, 16)
KMEANS_INITIALIZATIONS = 10


@dataclass(frozen=True)
class ClusterRun:
    k: int
    inertia: float
    silhouette: float
    labels: NDArray[np.int32]
    centers: NDArray[np.float64]


def sweep_kmeans(vectors: NDArray[np.float64], *, seed: int = 42) -> list[ClusterRun]:
    """Fit feasible configurations and retain metrics for each."""
    max_k = min(len(vectors) - 1, len(np.unique(vectors, axis=0)))
    runs = []
    for k in PERSONA_COUNTS:
        if k > max_k:
            break
        model = KMeans(n_clusters=k, random_state=seed, n_init=KMEANS_INITIALIZATIONS)
        labels = model.fit_predict(vectors)
        if len(np.unique(labels)) != k:
            continue
        runs.append(ClusterRun(
            k=k,
            inertia=float(model.inertia_),
            silhouette=float(silhouette_score(vectors, labels)),
            labels=labels,
            centers=model.cluster_centers_,
        ))
    if not runs:
        raise ValueError("Clustering needs at least four reviews and three distinct vectors.")
    return runs
