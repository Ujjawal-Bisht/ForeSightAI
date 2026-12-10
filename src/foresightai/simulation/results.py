"""Aggregate the two rounds and make an evidence-aware release recommendation."""

from dataclasses import asdict
from typing import Literal
from uuid import uuid4

from foresightai.personas.report import PersonaConfiguration, PersonaReport
from foresightai.simulation.change_analysis import ChangeAnalysis
from foresightai.simulation.evidence import EvidenceCoverage
from foresightai.simulation.orchestrator import PersonaInteraction

Stage = Literal["initial", "revised"]
RECOMMENDATION_METHOD = "review-share-and-evidence-v1"


def _aggregate(reactions: list[PersonaInteraction], stage: Stage) -> dict:
    shares = {"accept": 0.0, "neutral": 0.0, "reject": 0.0}
    weighted_score = 0.0
    for interaction in reactions:
        reaction = getattr(interaction, stage)
        shares[reaction.stance] += interaction.review_share
        direction = {"accept": 1, "neutral": 0, "reject": -1}[reaction.stance]
        weighted_score += interaction.review_share * direction * reaction.strength / 5
    return {"stance_shares": shares, "weighted_score": weighted_score}


def _recommend(revised: dict, evidence: EvidenceCoverage, reactions: list[PersonaInteraction]) -> dict:
    shares = revised["stance_shares"]
    if shares["reject"] >= 0.5:
        decision = "Hold"
        reasons = ["At least half of the cohort weight rejects the change in the revised round."]
    elif (
        shares["accept"] >= 0.65
        and shares["reject"] <= 0.2
        and revised["weighted_score"] >= 0.3
        and evidence.level in {"moderate", "high"}
    ):
        decision = "Ship"
        reasons = ["The revised reaction meets the acceptance threshold with historical aspect support."]
    else:
        decision = "Revise"
        reasons = ["The revised reaction and evidence together fall short of the Ship criteria."]

    if evidence.level in {"none", "low"}:
        reasons.append("Direct historical aspect coverage is limited, so the prediction is extrapolative.")

    concerns = list(dict.fromkeys(
        concern for interaction in reactions for concern in interaction.revised.concerns
        if concern.strip()
    ))
    return {
        "decision": decision,
        "method": RECOMMENDATION_METHOD,
        "reasons": reasons,
        "concerns": concerns,
    }


def build_simulation_result(
    report: PersonaReport,
    configuration: PersonaConfiguration,
    change: ChangeAnalysis,
    evidence: EvidenceCoverage,
    reactions: list[PersonaInteraction],
    model: str,
) -> dict:
    initial = _aggregate(reactions, "initial")
    revised = _aggregate(reactions, "revised")
    recommendation = _recommend(revised, evidence, reactions)
    return {
        "simulation_id": str(uuid4()),
        "change_analysis": asdict(change),
        "persona_configuration": {
            "k": configuration.k,
            "seed": report.seed,
            "extraction_version": report.extraction_version,
            "embedding_model": report.embedding_model,
            "review_ids": report.review_ids,
        },
        "reaction_model": model,
        "historical_evidence": asdict(evidence),
        "simulation_prediction": {
            "initial": initial,
            "revised": revised,
            "weighted_score_change": revised["weighted_score"] - initial["weighted_score"],
            "personas": [
                {
                    "cluster": row.cluster,
                    "review_share": row.review_share,
                    "initial": row.initial.model_dump(mode="json"),
                    "peers_seen": row.peers_seen,
                    "revised": row.revised.model_dump(mode="json"),
                    "stance_changed": row.initial.stance != row.revised.stance,
                }
                for row in reactions
            ],
        },
        "recommendation": recommendation,
    }
