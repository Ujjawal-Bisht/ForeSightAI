"""Verify historical scoring and its input integrity checks."""

import json
from datetime import date

import pytest

from foresightai.validation.evaluator import (
    HistoricalCase,
    evaluate_against_historical_cases,
    find_optimal_k,
    load_historical_cases,
)


def _case(case_id, observed):
    return HistoricalCase(
        case_id=case_id,
        product="Test software",
        announcement_date=date(2025, 1, 1),
        proposal=f"Change {case_id}.",
        observed_sentiment=observed,
        observed_outcome="Synthetic observed reaction.",
        observation_scope="Test fixture",
        sources=["https://example.com/source-1", "https://example.com/source-2"],
    )


def _artifact(case, k, initial, revised):
    def shares(stance):
        result = dict(accept=0.0, neutral=0.0, reject=0.0)
        if stance == "tie":
            result.update(accept=0.5, reject=0.5)
        else:
            result[stance] = 1.0
        return result

    return {
        "case_id": case.case_id,
        "simulation": {
            "simulation_id": f"{case.case_id}-{k}",
            "change_analysis": {"description": case.proposal},
            "persona_configuration": {"k": k},
            "simulation_prediction": {
                "initial": {"stance_shares": shares(initial)},
                "revised": {"stance_shares": shares(revised)},
            },
            "historical_evidence": {"level": "low"},
        },
    }


def test_historical_evaluation_scores_peer_revision_and_preserves_best_ties():
    cases = [_case("positive", "positive"), _case("negative", "negative"), _case("neutral", "neutral")]
    predictions = [
        _artifact(case, k, initial, revised)
        for k in (4, 3, 5)
        for case, initial, revised in (
            (cases[0], "accept", "accept"),
            (cases[1], "neutral", "reject" if k != 5 else "accept"),
            (cases[2], "accept", "tie"),
        )
    ]
    scores = evaluate_against_historical_cases(cases, predictions)

    assert [run["k"] for run in scores] == [3, 4, 5]
    assert scores[0]["initial"]["accuracy"] == pytest.approx(1 / 3)
    assert scores[0]["revised"]["accuracy"] == 1
    assert scores[0]["revised"]["macro_f1"] == 1
    assert scores[0]["revised"]["confusion_matrix"] == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    assert scores[0]["cases"][2]["revised"] == "neutral"
    assert scores[2]["revised"]["accuracy"] == pytest.approx(2 / 3)
    assert find_optimal_k(scores) == [3, 4]


def test_historical_evaluation_rejects_incomplete_and_duplicate_results():
    case = _case("a", "positive")
    artifact = _artifact(case, 3, "accept", "accept")
    with pytest.raises(ValueError, match="missing historical cases"):
        evaluate_against_historical_cases([case, _case("b", "negative")], [artifact])
    with pytest.raises(ValueError, match="Duplicate simulation"):
        evaluate_against_historical_cases([case], [artifact, artifact])


def test_historical_evaluation_rejects_unmatched_proposals_and_invalid_shares():
    case = _case("a", "positive")
    artifact = _artifact(case, 3, "accept", "accept")
    artifact["simulation"]["change_analysis"]["description"] = "Unrelated change"
    with pytest.raises(ValueError, match="does not match historical case"):
        evaluate_against_historical_cases([case], [artifact])

    artifact["simulation"]["change_analysis"]["description"] = case.proposal
    artifact["simulation"]["simulation_prediction"]["revised"]["stance_shares"]["reject"] = 0.5
    with pytest.raises(ValueError, match="shares must sum to one"):
        evaluate_against_historical_cases([case], [artifact])


def test_case_loader_rejects_duplicate_ids(tmp_path):
    case = _case("a", "positive").model_dump(mode="json")
    path = tmp_path / "cases.json"
    path.write_text(json.dumps([case, case]), encoding="utf-8")

    with pytest.raises(ValueError, match="unique case IDs"):
        load_historical_cases(path)
