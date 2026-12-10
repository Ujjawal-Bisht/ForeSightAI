"""Validated historical cases and reproducible case-level scoring."""

from datetime import date
from pathlib import Path
from typing import Iterable, Literal

from pydantic import BaseModel, Field, HttpUrl, TypeAdapter

from foresightai.validation.held_out import classification_scores

CaseSentiment = Literal["negative", "neutral", "positive"]
_STANCES = {"accept": "positive", "neutral": "neutral", "reject": "negative"}


class HistoricalCase(BaseModel):
    case_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    product: str = Field(min_length=1)
    announcement_date: date
    proposal: str = Field(min_length=1)
    observed_sentiment: CaseSentiment
    observed_outcome: str = Field(min_length=1)
    observation_scope: str = Field(min_length=1)
    sources: list[HttpUrl] = Field(min_length=2)


def load_historical_cases(path: Path) -> list[HistoricalCase]:
    cases = TypeAdapter(list[HistoricalCase]).validate_json(path.read_text(encoding="utf-8-sig"))
    if not cases or len({case.case_id for case in cases}) != len(cases):
        raise ValueError("Supply a non-empty case set with unique case IDs.")
    return cases


def _predict_sentiment(shares: dict[str, float]) -> str:
    if set(shares) != set(_STANCES) or any(not -1e-9 <= share <= 1 + 1e-9 for share in shares.values()):
        raise ValueError("Invalid simulated stance shares.")
    if abs(sum(shares.values()) - 1) > 1e-9:
        raise ValueError("Simulated stance shares must sum to one.")
    highest = max(shares.values())
    leaders = [stance for stance, share in shares.items() if abs(share - highest) <= 1e-9]
    return _STANCES[leaders[0]] if len(leaders) == 1 else "neutral"


def evaluate_against_historical_cases(
    cases: Iterable[HistoricalCase], artifacts: Iterable[dict]
) -> list[dict]:
    """Score initial and revised predictions on the same documented cases."""
    cases_by_id = {case.case_id: case for case in cases}
    groups: dict[int, dict[str, dict]] = {}
    for artifact in artifacts:
        case_id = artifact["case_id"]
        case = cases_by_id[case_id]
        result = artifact["simulation"]
        if case.proposal != result["change_analysis"]["description"]:
            raise ValueError(f"Simulation input does not match historical case {case_id}.")
        k = result["persona_configuration"]["k"]
        cases_by_k = groups.setdefault(k, {})
        if case_id in cases_by_k:
            raise ValueError(f"Duplicate simulation for k={k} and {case_id}.")
        prediction = result["simulation_prediction"]
        cases_by_k[case_id] = {
            "case_id": case_id,
            "observed": case.observed_sentiment,
            "initial": _predict_sentiment(prediction["initial"]["stance_shares"]),
            "revised": _predict_sentiment(prediction["revised"]["stance_shares"]),
            "coverage": result["historical_evidence"]["level"],
            "simulation_id": result["simulation_id"],
        }

    scores = []
    for k, results in sorted(groups.items()):
        if set(results) != set(cases_by_id):
            raise ValueError(f"The k={k} result is missing historical cases.")
        ordered = [results[case_id] for case_id in cases_by_id]
        expected = [row["observed"] for row in ordered]
        scores.append({
            "k": k,
            "case_count": len(ordered),
            "initial": classification_scores(expected, [row["initial"] for row in ordered]),
            "revised": classification_scores(expected, [row["revised"] for row in ordered]),
            "cases": ordered,
        })
    return scores


def find_optimal_k(scores: list[dict]) -> list[int]:
    """Return all best historical accuracy configurations, preserving ties."""
    if not scores:
        return []
    best_accuracy = max(run["revised"]["accuracy"] for run in scores)
    return sorted(run["k"] for run in scores if run["revised"]["accuracy"] == best_accuracy)
