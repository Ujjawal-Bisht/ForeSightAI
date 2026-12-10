"""Exercise the K-Means sweep independently of data storage."""

import numpy as np
import pytest
from threadpoolctl import threadpool_limits

from foresightai.personas.clustering import PERSONA_COUNTS, sweep_kmeans


def test_seeded_clustering_repeats_assignments_and_metrics():
    rng = np.random.default_rng(42)
    groups = np.repeat(np.eye(3), 8, axis=0)
    vectors = groups + rng.normal(0, 0.015, groups.shape)

    with threadpool_limits(limits=1):
        first = sweep_kmeans(vectors, seed=7)
        repeated = sweep_kmeans(vectors, seed=7)

    assert [run.k for run in first] == list(PERSONA_COUNTS)
    assert len(repeated) == len(first)
    assert first[0].silhouette > 0.95
    for actual, expected in zip(first, repeated, strict=True):
        np.testing.assert_array_equal(actual.labels, expected.labels)
        np.testing.assert_allclose(actual.centers, expected.centers)
        assert actual.inertia == pytest.approx(expected.inertia)
        assert actual.silhouette == pytest.approx(expected.silhouette)
        assert len(np.unique(actual.labels)) == actual.k


@pytest.mark.parametrize(
    "vectors",
    [np.eye(3), np.repeat(np.eye(2), 3, axis=0)],
    ids=["too-few-reviews", "too-few-distinct-vectors"],
)
def test_clustering_rejects_infeasible_inputs(vectors):
    with pytest.raises(ValueError, match="four reviews and three distinct vectors"):
        sweep_kmeans(vectors)


def test_clustering_caps_the_sweep_to_feasible_counts():
    vectors = np.repeat(np.eye(3), 2, axis=0)
    with threadpool_limits(limits=1):
        runs = sweep_kmeans(vectors)

    assert [run.k for run in runs] == [3]
    assert runs[0].inertia == pytest.approx(0)
    assert runs[0].silhouette == pytest.approx(1)
