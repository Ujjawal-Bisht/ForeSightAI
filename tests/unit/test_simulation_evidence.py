from foresightai.feature_extraction.schema import AspectSignal, ReviewFeatureExtraction
from foresightai.personas.report import load_persona_report
from foresightai.simulation.change_analysis import analyze_change
from foresightai.simulation.evidence import match_evidence
from test_persona_report_loader import PILOT_PATH


def test_startup_analysis_keeps_direct_and_related_review_evidence_distinct():
    report = load_persona_report(PILOT_PATH)
    configuration = report.configuration()
    change = analyze_change("Reduce application startup time from 8 seconds to 3.")
    assert change.change_types == ("performance",)
    assert change.affected_aspects == ("startup time",)

    features = {
        review_id: ReviewFeatureExtraction(
            overall_sentiment="neutral", aspects=[], pain_points=[], preferences=[],
            feature_requests=[], behavioral_signals=[],
        )
        for review_id in report.review_ids
    }
    direct, related = report.review_ids[:2]
    features[direct].aspects = [AspectSignal(aspect="Slow launch time", sentiment="negative")]
    features[related].aspects = [AspectSignal(aspect="Overall performance", sentiment="mixed")]
    result = match_evidence(change, report, configuration, features)

    assert result.level == "low"
    assert result.direct_review_count == 1
    assert result.related_only_review_count == 1
    assert result.reviews[0].review_id == direct
    assert result.reviews[0].cluster == configuration.assignments[0]
    assert result.reviews[0].matches[0].strength == "direct"
    assert result.reviews[1].matches[0].strength == "related"

    novel = match_evidence(analyze_change("Add a voice assistant."), report, configuration, features)
    assert novel.level == "none"
    assert novel.reviews == ()
