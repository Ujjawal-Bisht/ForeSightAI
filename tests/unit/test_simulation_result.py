from foresightai.personas.report import load_persona_report
from foresightai.simulation.agents import Reaction
from foresightai.simulation.change_analysis import analyze_change
from foresightai.simulation.evidence import EvidenceCoverage
from foresightai.simulation.orchestrator import PersonaInteraction
from foresightai.simulation.results import build_simulation_result
from test_persona_report_loader import PILOT_PATH


def test_report_uses_review_shares_and_limits_shipping_with_no_direct_evidence():
    report = load_persona_report(PILOT_PATH)
    configuration = report.configuration()
    change = analyze_change("Reduce application startup time from 8 seconds to 3.")
    accepted = Reaction(
        stance="accept", strength=4, reasoning="Quicker startup could help.",
        benefits=["Faster launch"], concerns=[], evidence_review_ids=[], revision_reason=None,
    )
    revised = accepted.model_copy(update={"revision_reason": "Maintained after reading peers."})
    reactions = [
        PersonaInteraction(
            persona.cluster, persona.review_share, accepted,
            tuple(other.cluster for other in configuration.personas if other.cluster != persona.cluster),
            revised,
        )
        for persona in configuration.personas
    ]

    for level, direct_count, expected in (("none", 0, "Revise"), ("moderate", 5, "Ship")):
        evidence = EvidenceCoverage("cohort-aspect-terms-v1", level, 20, direct_count, 0, (), ())
        result = build_simulation_result(report, configuration, change, evidence, reactions, "test")
        assert result["recommendation"]["decision"] == expected
        assert abs(result["simulation_prediction"]["revised"]["stance_shares"]["accept"] - 1) < 1e-9
        assert result["simulation_prediction"]["weighted_score_change"] == 0
        assert len(result["simulation_prediction"]["personas"]) == 3
        assert result["historical_evidence"]["direct_review_count"] == direct_count
