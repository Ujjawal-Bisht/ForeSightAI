import numpy as np

from foresightai.validation.held_out import evaluate_held_out_set


def test_cluster_sweep_evaluates_only_disjoint_held_out_reviews():
    rng = np.random.default_rng(42)
    ratings = [1] * 20 + [3] * 20 + [5] * 20
    embeddings = np.repeat(np.eye(3), 20, axis=0) + rng.normal(0, 0.02, (60, 3))
    result = evaluate_held_out_set(list(range(60)), ratings, embeddings)

    training = set(result["training_review_ids"])
    test = set(result["test_review_ids"])
    assert len(training) == 48
    assert len(test) == 12
    assert not training & test
    assert training | test == set(range(60))
    assert [run["k"] for run in result["runs"]] == list(range(3, 16))
    assert result["runs"][0]["accuracy"] == 1
    assert result["majority_baseline"]["accuracy"] == 1 / 3
    assert all(len(run["predicted"]) == 12 for run in result["runs"])
